import copy
import json
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from evaluate import (
    ROOT, actions, evaluate, key, main as evaluate_main, read, summaries,
)

sys.path.insert(0, str(ROOT))
import build_dataset  # noqa: E402
from validate_annotations import validate  # noqa: E402


def _gold_pred_pair():
    """两个行动项的最小合法夹具：一个有绝对日期、一个日期模糊为 null。"""
    m = {"T1": {"meeting_id": "T1", "transcript": [
        {"segment_id": "S001"}, {"segment_id": "S002"},
    ]}}
    gold_items = [
        {"action_id": "A01", "task": "提交报告", "assignee": "甲",
         "deadline_raw": "明天", "deadline_date": "2026-12-08",
         "evidence_segment_ids": ["S001"]},
        {"action_id": "A02", "task": "联系客户", "assignee": "乙",
         "deadline_raw": "下周", "deadline_date": None,
         "evidence_segment_ids": ["S002"]},
    ]
    labels = {"T1": {"action_items": copy.deepcopy(gold_items)}}
    pred_items = [
        {k: v for k, v in item.items() if k != "action_id"} for item in gold_items
    ]
    return m, labels, pred_items


def _pred(items):
    """把参考行动项转成合法预测项（预测不允许携带 action_id 等标签字段）。"""
    return [{k: v for k, v in item.items() if k != "action_id"} for item in items]


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = read(ROOT / "datasets/meetings.jsonl")
        cls.s = read(ROOT / "datasets/summary_labels.jsonl")
        cls.a = read(ROOT / "datasets/action_labels.jsonl")

    def test_counts_and_splits(self):
        self.assertEqual(len(self.m), 40)
        self.assertEqual(len(self.s), 40)
        self.assertEqual(len(self.a), 40)
        self.assertEqual(list(self.m), [f"M{i:03d}" for i in range(1, 41)])
        self.assertEqual(Counter(x["split"] for x in self.m.values()), {"dev": 24, "test": 16})
        self.assertEqual(sum(len(x["transcript"]) for x in self.m.values()), 364)
        self.assertEqual(sum(len(x["key_facts"]) for x in self.s.values()), 221)
        self.assertEqual(sum(len(x["action_items"]) for x in self.a.values()), 95)
        self.assertEqual(sum(len(x["boundary_cases"]) for x in self.a.values()), 54)
        self.assertEqual(
            Counter(x["label"] for r in self.a.values() for x in r["boundary_cases"]),
            {"candidate": 16, "proposal": 11, "conditional": 18, "existing_event": 9},
        )
        self.assertEqual(
            dict(Counter(x["split"] for x in self.m.values())), {"dev": 24, "test": 16}
        )

    def test_datasets_are_aligned(self):
        self.assertEqual(set(self.m), set(self.a))
        self.assertEqual(set(self.m), set(self.s))
        for mid, m in self.m.items():
            self.assertEqual(m["meeting_id"], mid)
            self.assertEqual(m["source"], "synthetic")
            self.assertEqual(m["timezone"], "Asia/Shanghai")
            self.assertIn(m["owner"], m["participants"])
            prev = -1
            for seg in m["transcript"]:
                self.assertIn(seg["speaker"], m["participants"])
                self.assertGreater(seg["start_seconds"], prev)
                self.assertLess(seg["start_seconds"], m["duration_seconds"])
                prev = seg["start_seconds"]

    def test_annotations_pass_validator(self):
        report, errors = validate(ROOT)
        self.assertEqual(errors, [])
        self.assertTrue(report["validation_ok"])
        self.assertEqual(report["counts"]["meetings_without_action_items"], 5)
        self.assertEqual(report["counts"]["actions_with_null_assignee"], 2)
        self.assertEqual(report["label_status"], {"reviewed": 80})
        self.assertEqual(report["meeting_date_range"], ["2026-12-07", "2027-03-19"])

    def test_all_labels_have_review_signoff(self):
        for rows in (self.s, self.a):
            for mid, row in rows.items():
                self.assertEqual(row["review_status"], "reviewed", mid)
                self.assertEqual(row["label_version"], "1.0", mid)
                self.assertEqual(row["reviewed_by"], "BALTI", mid)
                self.assertEqual(row["reviewed_at"], "2026-12-18", mid)

    def test_review_records_are_per_meeting(self):
        # 审核状态来自逐会议记录；未记录的新会议默认 draft，而不是被全局常量一起标 reviewed。
        self.assertEqual(set(build_dataset.REVIEW_RECORDS), set(self.m))
        self.assertEqual(build_dataset.review_fields("M999"), {"review_status": "draft"})
        fields = build_dataset.review_fields("M001")
        self.assertEqual(fields["review_status"], "reviewed")
        fields["review_status"] = "draft"
        self.assertEqual(build_dataset.review_fields("M001")["review_status"], "reviewed")

    def test_dataset_is_reproducible_from_sources(self):
        m, s, a = build_dataset.build()
        def lines(name):
            return [json.loads(x) for x in (ROOT / "datasets" / name).read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertEqual(lines("meetings.jsonl"), m)
        self.assertEqual(lines("summary_labels.jsonl"), s)
        self.assertEqual(lines("action_labels.jsonl"), a)

    def test_added_coverage_on_dates(self):
        dates = {x["meeting_date"] for x in self.m.values()}
        self.assertIn("2026-12-30", dates)
        self.assertIn("2027-01-15", dates)
        self.assertIn("2027-03-11", dates)
        # 跨年、跨月、模糊期限为 null
        all_actions = {x["action_id"] + "@" + mid: x for mid, r in self.a.items() for x in r["action_items"]}
        self.assertEqual(all_actions["A01@M030"]["deadline_date"], "2027-01-04")
        self.assertEqual(all_actions["A05@M036"]["deadline_raw"], "下周")
        self.assertIsNone(all_actions["A05@M036"]["deadline_date"])
        self.assertEqual(all_actions["A02@M033"]["deadline_raw"], "周日晚上")
        self.assertEqual(all_actions["A02@M033"]["deadline_date"], "2027-01-31")
        self.assertEqual(all_actions["A03@M025"]["deadline_raw"], "面试完当天")
        self.assertEqual(all_actions["A03@M025"]["deadline_date"], "2026-12-22")


class ValidatorRobustnessTests(unittest.TestCase):
    def _validate_mutated(self, filename, mutate):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(ROOT / "datasets", root / "datasets")
            path = root / "datasets" / filename
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            mutate(rows)
            path.write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
                encoding="utf-8",
            )
            return validate(root)

    def test_invalid_split_rejected(self):
        report, errors = self._validate_mutated(
            "meetings.jsonl", lambda rows: rows[0].__setitem__("split", "prod")
        )
        self.assertFalse(report["validation_ok"])
        self.assertTrue(any("split" in e for e in errors))

    def test_malformed_nested_values_are_reported_not_raised(self):
        mutations = [
            ("meetings.jsonl", lambda rows: rows[0].__setitem__("participants", 3)),
            ("meetings.jsonl", lambda rows: rows[0].__setitem__("transcript", ["bad"])),
            ("meetings.jsonl", lambda rows: rows[0].__setitem__("meeting_id", ["x"])),
            ("meetings.jsonl", lambda rows: rows[0].__setitem__("split", ["dev"])),
            ("summary_labels.jsonl", lambda rows: rows[0]["key_facts"].__setitem__(0, "bad")),
            ("summary_labels.jsonl", lambda rows: rows[0]["key_facts"][0].__setitem__(
                "evidence_segment_ids", [{"x": 1}])),
            ("summary_labels.jsonl", lambda rows: rows[0].__setitem__("review_status", ["reviewed"])),
            ("action_labels.jsonl", lambda rows: rows[0]["action_items"].__setitem__(0, "bad")),
            ("action_labels.jsonl", lambda rows: next(
                r for r in rows if r.get("boundary_cases"))["boundary_cases"].__setitem__(0, 5)),
        ]
        for filename, mutate in mutations:
            with self.subTest(filename=filename, mutation=repr(mutate)):
                report, errors = self._validate_mutated(filename, mutate)
                self.assertFalse(report["validation_ok"])
                self.assertGreater(len(errors), 0)


class ActionEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = read(ROOT / "datasets/meetings.jsonl")
        cls.a = read(ROOT / "datasets/action_labels.jsonl")
        cls.s = read(ROOT / "datasets/summary_labels.jsonl")

    def test_duplicate_false_positive(self):
        g = self.a["M021"]["action_items"]
        gp = _pred(g)
        p = {"M021": {"action_items": gp + [gp[0]]}}
        r = actions({"M021": self.m["M021"]}, self.a, p)
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (3, 1, 0))
        self.assertEqual(r["f1"], round(6 / 7, 6))
        self.assertEqual(r["schema_valid_rate"], 1.0)

    def test_missing_prediction_row(self):
        r = actions({"M021": self.m["M021"]}, self.a, {})
        n = len(self.a["M021"]["action_items"])
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (0, 0, n))
        self.assertEqual(r["schema_valid_rate"], 0)
        self.assertEqual(r["missing_prediction_meetings"], 1)
        self.assertEqual(r["valid_empty_output_meetings"], 0)
        self.assertEqual(r["precision"], None)
        self.assertEqual(r["schema_error_counts"], {"缺少该会议的预测行": 1})

    def test_empty_action_list_is_schema_valid(self):
        r = actions({"M021": self.m["M021"]}, self.a, {"M021": {"action_items": []}})
        self.assertEqual(r["schema_valid_rate"], 1.0)
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (0, 0, len(self.a["M021"]["action_items"])))
        self.assertEqual(r["missing_prediction_meetings"], 0)
        self.assertEqual(r["valid_empty_output_meetings"], 1)

    def test_wrong_assignee_accuracy(self):
        g = _pred(self.a["M021"]["action_items"])
        n = len(g)
        g[0]["assignee"] = "错误人员"
        r = actions({"M021": self.m["M021"]}, self.a, {"M021": {"action_items": g}})
        self.assertEqual(r["tp"], n)
        self.assertEqual(r["matched_fields"]["assignee"]["accuracy"], round((n - 1) / n, 6))
        self.assertEqual(r["matched_fields"]["deadline_raw"]["accuracy"], 1.0)

    def test_invalid_item_voids_the_whole_action_output(self):
        r = actions({"M021": self.m["M021"]}, self.a,
                    {"M021": {"action_items": [{"task": "bad"}]}})
        # 预测里确实有 1 条（非法）输出：不给 TP，但必须计 1 个 FP。
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (0, 1, len(self.a["M021"]["action_items"])))
        self.assertEqual(r["precision"], 0.0)
        self.assertEqual(r["schema_valid_rate"], 0)
        self.assertGreater(len(r["per_meeting"][0]["schema_errors"]), 0)
        self.assertEqual(r["per_meeting"][0]["predicted_items"], 1)

    def test_invalid_prediction_items_are_counted_as_fp(self):
        # 3 条正确 + 1 条非法污染项：整场结构不合规 -> 无 TP；4 条预测都计 FP，不能少算成 0。
        g = _pred(self.a["M021"]["action_items"])
        n = len(g)
        bad = g + [{"task": "多出来的非法项"}]
        r = actions({"M021": self.m["M021"]}, self.a, {"M021": {"action_items": bad}})
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (0, n + 1, n))
        self.assertEqual((r["precision"], r["recall"], r["f1"]), (0.0, 0.0, 0.0))
        self.assertEqual(r["schema_valid_rate"], 0.0)
        self.assertEqual(r["per_meeting"][0]["predicted_items"], n + 1)

    def test_manual_match(self):
        g = _pred(self.a["M021"]["action_items"])
        n = len(g)
        g[0]["task"] = "修好登录API"
        m = {"M021": self.m["M021"]}
        p = {"M021": {"action_items": g}}
        self.assertEqual(actions(m, self.a, p)["tp"], n - 1)
        pairs = [[item["action_id"], i] for i, item in enumerate(self.a["M021"]["action_items"])]
        ok = actions(m, self.a, p, {"M021": {"action_matches": pairs}})
        self.assertEqual(ok["tp"], n)
        self.assertEqual(ok["f1"], 1.0)
        with self.assertRaises(ValueError):
            actions(m, self.a, p, {"M021": {"action_matches": [["A01", 0], ["A02", 0]]}})
        with self.assertRaises(ValueError):
            actions(m, self.a, p, {"M021": {"action_matches": [["A99", 0]]}})
        with self.assertRaises(ValueError):
            actions(m, self.a, p, {"M021": {"action_matches": [["A01", True]]}})

    def test_schema_validation_rules(self):
        m, labels, pred = _gold_pred_pair()
        good = {"T1": {"action_items": pred}}
        self.assertEqual(actions(m, labels, good)["schema_valid_rate"], 1.0)

        def invalid(mutate):
            row = copy.deepcopy(good)
            mutate(row["T1"]["action_items"][0])
            return actions(m, labels, row)["schema_valid_rate"] == 0

        self.assertTrue(invalid(lambda x: x.update(deadline_date="2026-02-30")))
        self.assertTrue(invalid(lambda x: x.update(deadline_date="2027-1-1")))
        def date_without_raw(x):
            x["deadline_raw"] = None
            x["deadline_date"] = "2026-12-08"
        self.assertTrue(invalid(date_without_raw))
        self.assertTrue(invalid(lambda x: x.update(assignee="")))
        self.assertTrue(invalid(lambda x: x.update(confidence=0.9)))
        self.assertTrue(invalid(lambda x: x.update(evidence_segment_ids=[])))
        self.assertTrue(invalid(lambda x: x.update(evidence_segment_ids=["S999"])))
        self.assertTrue(invalid(lambda x: x.update(evidence_segment_ids=["S001", "S001"])))

        row = copy.deepcopy(good); row["T1"]["reference_answer"] = []
        self.assertEqual(actions(m, labels, row)["schema_valid_rate"], 0)
        row = copy.deepcopy(good); del row["T1"]["action_items"][0]["deadline_raw"]
        self.assertEqual(actions(m, labels, row)["schema_valid_rate"], 0)
        row = copy.deepcopy(good); row["T1"]["action_items"] = "not-a-list"
        self.assertEqual(actions(m, labels, row)["schema_valid_rate"], 0)

    def test_deadline_and_evidence_diagnostics(self):
        m, labels, pred = _gold_pred_pair()
        r = actions(m, labels, {"T1": {"action_items": pred}})
        f = r["matched_fields"]
        self.assertEqual(f["deadline_date"]["accuracy"], 1.0)
        self.assertEqual(f["deadline_date_on_gold_non_null"], {"correct": 1, "total": 1, "accuracy": 1.0})
        self.assertEqual(f["deadline_date_abstention_on_gold_null"], {"correct": 1, "total": 1, "accuracy": 1.0})
        self.assertEqual(f["evidence_exact"]["accuracy"], 1.0)
        self.assertEqual(f["evidence_any_overlap"]["accuracy"], 1.0)

        bad = copy.deepcopy({"T1": {"action_items": pred}})
        bad["T1"]["action_items"][0]["deadline_date"] = "2026-12-09"
        bad["T1"]["action_items"][1]["deadline_date"] = "2026-12-06"
        bad["T1"]["action_items"][1]["evidence_segment_ids"] = ["S001"]
        r2 = actions(m, labels, bad)
        f2 = r2["matched_fields"]
        self.assertEqual(f2["deadline_date_on_gold_non_null"]["accuracy"], 0.0)
        self.assertEqual(f2["deadline_date_abstention_on_gold_null"]["accuracy"], 0.0)
        self.assertEqual(f2["deadline_date"]["accuracy"], 0.0)
        self.assertEqual(f2["evidence_exact"]["accuracy"], 0.5)
        self.assertEqual(f2["evidence_any_overlap"]["accuracy"], 0.5)

    def test_key_normalization(self):
        self.assertEqual(key("修复 登录接口！"), key("修复登录接口"))
        self.assertEqual(key("Fix_Login"), key("fixlogin"))


class SummaryEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = read(ROOT / "datasets/meetings.jsonl")
        cls.s = read(ROOT / "datasets/summary_labels.jsonl")
        cls.a = read(ROOT / "datasets/action_labels.jsonl")

    def test_summary_unreviewed(self):
        r = summaries({"M021": self.m["M021"]}, self.s, {"M021": {"summary": "客户投诉复盘纪要"}}, {})
        self.assertFalse(r["evaluation_complete"])
        self.assertEqual(r["evaluated"], 0)
        self.assertEqual(r["status_counts"]["unreviewed"], 1)
        self.assertEqual(r["summary_schema_valid_rate"], 1.0)
        self.assertIsNone(r["key_fact_coverage_on_reviewed_rows"])
        self.assertEqual(r["key_fact_coverage_on_all_expected_rows"], 0.0)
        self.assertIsNone(r["factual_precision_on_reviewed_claims"])

    def test_summary_missing_output_is_not_complete(self):
        # 回归：无预测时不能把缺失输出当成审核完整或已覆盖。
        r = summaries({"M021": self.m["M021"]}, self.s, {}, {})
        self.assertFalse(r["evaluation_complete"])
        self.assertEqual(r["status_counts"]["missing_output"], 1)
        self.assertEqual(r["status_counts"]["unreviewed"], 0)
        self.assertEqual(r["summary_schema_valid_rate"], 0.0)
        self.assertEqual(r["key_fact_coverage_on_all_expected_rows"], 0.0)
        self.assertIsNone(r["key_fact_coverage_on_reviewed_rows"])

    def test_summary_invalid_output(self):
        for bad in ("   ", "", None, ["列表"]):
            r = summaries({"M021": self.m["M021"]}, self.s, {"M021": {"summary": bad}}, {})
            self.assertEqual(r["status_counts"]["invalid_output"], 1)
            self.assertFalse(r["evaluation_complete"])
            self.assertEqual(r["summary_schema_valid_rate"], 0.0)
        r = summaries({"M021": self.m["M021"]}, self.s,
                      {"M021": {"summary": "ok", "labels": []}}, {})
        self.assertEqual(r["status_counts"]["invalid_output"], 1)

    def test_summary_reviewed(self):
        n = len(self.s["M021"]["key_facts"])
        r = summaries(
            {"M021": self.m["M021"]}, self.s,
            {"M021": {"summary": "客户投诉复盘纪要"}},
            {"M021": {"covered_fact_ids": ["K01", "K02"], "claim_count": 3, "unsupported_claim_count": 1}},
        )
        self.assertTrue(r["evaluation_complete"])
        self.assertEqual(r["evaluated"], 1)
        self.assertEqual(r["key_fact_coverage_on_reviewed_rows"], round(2 / n, 6))
        self.assertEqual(r["key_fact_coverage_on_all_expected_rows"], round(2 / n, 6))
        self.assertEqual(r["factual_precision_on_reviewed_claims"], round(2 / 3, 6))
        self.assertEqual(r["unsupported_claim_rate"], round(1 / 3, 6))

    def test_summary_partial_review_denominators(self):
        mids = ["M021", "M022"]
        meetings = {mid: self.m[mid] for mid in mids}
        preds = {mid: {"summary": "非空纪要"} for mid in mids}
        j = {"M021": {
            "meeting_id": "M021",
            "covered_fact_ids": [f["fact_id"] for f in self.s["M021"]["key_facts"]],
            "claim_count": 3, "unsupported_claim_count": 1,
        }}
        r = summaries(meetings, self.s, preds, j)
        n1 = len(self.s["M021"]["key_facts"])
        n2 = len(self.s["M022"]["key_facts"])
        self.assertFalse(r["evaluation_complete"])
        self.assertEqual(r["evaluated"], 1)
        self.assertEqual(r["status_counts"]["unreviewed"], 1)
        self.assertEqual(r["key_fact_coverage_on_reviewed_rows"], 1.0)
        self.assertEqual(r["key_fact_coverage_on_all_expected_rows"], round(n1 / (n1 + n2), 6))
        self.assertEqual(r["reviewed_gold_facts"], n1)
        self.assertEqual(r["covered_facts"], n1)
        self.assertEqual(r["reviewed_claims"], 3)
        self.assertEqual(r["unsupported_claims"], 1)

    def test_summary_zero_claims_no_zero_division(self):
        r = summaries(
            {"M021": self.m["M021"]}, self.s, {"M021": {"summary": "嗯"}},
            {"M021": {"covered_fact_ids": [], "claim_count": 0, "unsupported_claim_count": 0}},
        )
        self.assertTrue(r["evaluation_complete"])
        self.assertIsNone(r["factual_precision_on_reviewed_claims"])
        self.assertIsNone(r["unsupported_claim_rate"])

    def test_summary_judgment_validation(self):
        m = {"M021": self.m["M021"]}
        pred = {"M021": {"summary": "客户投诉复盘纪要"}}
        cases = [
            {"covered_fact_ids": ["K01"], "claim_count": 1},
            {"covered_fact_ids": ["K99"], "claim_count": 1, "unsupported_claim_count": 0},
            {"covered_fact_ids": ["K01"], "claim_count": 1, "unsupported_claim_count": 2},
            {"covered_fact_ids": ["K01", "K01"], "claim_count": 1, "unsupported_claim_count": 0},
            {"covered_fact_ids": ["K01"], "claim_count": -1, "unsupported_claim_count": 0},
            {"covered_fact_ids": ["K01"], "claim_count": True, "unsupported_claim_count": 0},
            {"covered_fact_ids": ["K01"], "claim_count": 1, "unsupported_claim_count": 0, "foo": 1},
        ]
        for j in cases:
            with self.assertRaises(ValueError):
                summaries(m, self.s, pred, {"M021": j})


class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = read(ROOT / "datasets/meetings.jsonl")
        cls.s = read(ROOT / "datasets/summary_labels.jsonl")
        cls.a = read(ROOT / "datasets/action_labels.jsonl")

    def perfect_outputs(self, split):
        mids = [mid for mid, m in self.m.items() if m["split"] == split]
        preds, judgments = {}, {}
        for mid in mids:
            preds[mid] = {
                "summary": "合成纪要文本",
                "action_items": [
                    {k: v for k, v in item.items() if k != "action_id"}
                    for item in self.a[mid]["action_items"]
                ],
            }
            judgments[mid] = {
                "meeting_id": mid,
                "action_matches": [[item["action_id"], i] for i, item in enumerate(self.a[mid]["action_items"])],
                "covered_fact_ids": [f["fact_id"] for f in self.s[mid]["key_facts"]],
                "claim_count": len(self.s[mid]["key_facts"]),
                "unsupported_claim_count": 0,
            }
        return preds, judgments

    def test_perfect_dev_predictions_score_perfectly(self):
        preds, judgments = self.perfect_outputs("dev")
        report = evaluate(preds, judgments, "dev")
        self.assertEqual(report["evaluator_version"], "1.0")
        self.assertEqual(report["reference_status"], "human_reviewed")
        a = report["action"]
        expected_actions = sum(
            len(self.a[mid]["action_items"]) for mid, x in self.m.items() if x["split"] == "dev"
        )
        self.assertEqual((a["tp"], a["fp"], a["fn"]), (expected_actions, 0, 0))
        self.assertEqual((a["precision"], a["recall"], a["f1"]), (1.0, 1.0, 1.0))
        self.assertEqual(a["schema_valid_rate"], 1.0)
        self.assertEqual(a["schema_error_counts"], {})
        for name, block in a["matched_fields"].items():
            self.assertEqual(block["accuracy"], 1.0, name)
            self.assertGreater(block["total"], 0, name)
        s = report["summary"]
        self.assertTrue(s["evaluation_complete"])
        expected_meetings = sum(1 for x in self.m.values() if x["split"] == "dev")
        self.assertEqual(s["status_counts"]["reviewed"], expected_meetings)
        self.assertEqual(s["key_fact_coverage_on_reviewed_rows"], 1.0)
        self.assertEqual(s["factual_precision_on_reviewed_claims"], 1.0)
        self.assertEqual(s["unsupported_claim_rate"], 0.0)

    def test_unknown_prediction_id_raises(self):
        with self.assertRaises(ValueError):
            evaluate({"NOPE": {"summary": "x", "action_items": []}}, {}, "dev")
        with self.assertRaises(ValueError):
            evaluate({}, {"NOPE": {"action_matches": []}}, "dev")
        with self.assertRaises(ValueError):
            evaluate({}, {"M021": {"action_matches": [["A01", 0]], "foo": 1}}, "dev")

    def test_cli_roundtrip(self):
        preds, judgments = self.perfect_outputs("dev")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pred.jsonl"; j = Path(td) / "judge.jsonl"; out = Path(td) / "report.json"
            p.write_text(
                "\n".join(json.dumps({"meeting_id": mid, **x}, ensure_ascii=False) for mid, x in preds.items()) + "\n",
                encoding="utf-8",
            )
            j.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in judgments.values()) + "\n", encoding="utf-8")
            evaluate_main(["--predictions", str(p), "--judgments", str(j), "--split", "dev", "--output", str(out)])
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["action"]["f1"], 1.0)
            self.assertTrue(report["summary"]["evaluation_complete"])

    def test_read_rejects_bad_json_and_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.jsonl"; p.write_text("{not json}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read(p)
            p.write_text('{"meeting_id":"M021"}\n{"meeting_id":"M021"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                read(p)


if __name__ == "__main__":
    unittest.main()
