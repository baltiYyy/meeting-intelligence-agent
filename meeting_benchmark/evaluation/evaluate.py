"""meeting_benchmark 的离线评测器（零第三方依赖）。

设计要点：
- 行动项与纪要的“结构合规”分开统计，且缺失输出不会被当成已审核。
- 行动项：默认去标点文本精确匹配（临时基线）；有人工 action_matches 时按人工对齐。
- 纪要：不假装字符串匹配能评语义；使用独立的人工审核记录（见 README）。
- 任一输入行非法 JSON、重复 meeting_id、未知会议 ID、非法审核记录都会直接报错，
  不静默给分。

用法：
    python evaluation/evaluate.py --predictions predictions.jsonl \
        --judgments judgments.jsonl --split dev --output report.json
"""
import argparse
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALUATOR_VERSION = "1.0"

ROW_KEYS = {"meeting_id", "summary", "action_items"}
ITEM_KEYS = {"task", "assignee", "deadline_raw", "deadline_date", "evidence_segment_ids"}
JUDGMENT_KEYS = {
    "meeting_id", "action_matches",
    "covered_fact_ids", "claim_count", "unsupported_claim_count",
}
SUMMARY_JUDGMENT_KEYS = ("covered_fact_ids", "claim_count", "unsupported_claim_count")
ACTION_FIELDS = ("assignee", "deadline_raw", "deadline_date")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --------------------------------------------------------------------------- io
def read(path):
    """读 JSONL -> {meeting_id: row}。非法/重复行直接报错，带文件名与行号。"""
    rows = {}
    # utf-8-sig 兼容 Windows 编辑器可能带上的 BOM；纯 UTF-8 无 BOM 同样可读。
    text = Path(path).read_text(encoding="utf-8-sig")
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path}:{n}: 非法 JSON: {e}") from e
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{n}: 每行必须是 JSON 对象")
        mid = row.get("meeting_id")
        if not isinstance(mid, str) or not mid.strip():
            raise ValueError(f"{path}:{n}: 缺少合法的 meeting_id")
        if mid in rows:
            raise ValueError(f"{path}:{n}: 重复 meeting_id {mid}")
        rows[mid] = row
    return rows


def div(a, b):
    """安全除法：分母为 0 时返回 null（None），而不是 0 或异常。"""
    return round(a / b, 6) if b else None


# ------------------------------------------------------------------ schema check
def _is_int(x):
    return type(x) is int  # 排除 bool


def _valid_date(s):
    if not isinstance(s, str) or not DATE_RE.match(s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def item_errors(p, segment_ids):
    """校验单个预测行动项；返回错误列表，空列表代表合法。"""
    if not isinstance(p, dict):
        return ["行动项必须是 JSON 对象"]
    errs = []
    missing = ITEM_KEYS - set(p)
    if missing:
        errs.append("缺少字段: " + ",".join(sorted(missing)))
    extra = set(p) - ITEM_KEYS
    if extra:
        errs.append("多余字段: " + ",".join(sorted(extra)))

    task = p.get("task")
    if not isinstance(task, str) or not task.strip():
        errs.append("task 必须是非空字符串")

    assignee = p.get("assignee")
    if assignee is not None and (not isinstance(assignee, str) or not assignee.strip()):
        errs.append("assignee 必须是非空字符串或 null")

    raw = p.get("deadline_raw")
    if raw is not None and (not isinstance(raw, str) or not raw.strip()):
        errs.append("deadline_raw 必须是非空字符串或 null")

    d = p.get("deadline_date")
    if d is not None and not _valid_date(d):
        errs.append("deadline_date 必须是 YYYY-MM-DD 的有效日期或 null")
    if d is not None and not (isinstance(raw, str) and raw.strip()):
        errs.append("有 deadline_date 时 deadline_raw 不能为 null")

    ev = p.get("evidence_segment_ids")
    if not isinstance(ev, list) or not ev:
        errs.append("evidence_segment_ids 必须是非空数组")
    elif any(not isinstance(s, str) or s not in segment_ids for s in ev):
        errs.append("evidence_segment_ids 含本会议不存在的段号")
    elif len(set(ev)) != len(ev):
        errs.append("evidence_segment_ids 不能重复")
    return errs


def action_schema_errors(row, segment_ids):
    """校验一行的行动项部分。返回错误列表；空列表=结构合规。"""
    if row is None:
        return ["缺少该会议的预测行"]
    if not isinstance(row, dict):
        return ["预测行必须是 JSON 对象"]
    errs = []
    extra = set(row) - ROW_KEYS
    if extra:
        errs.append("预测行含多余字段: " + ",".join(sorted(extra)))
    if "action_items" not in row:
        errs.append("缺少 action_items")
        return errs
    items = row["action_items"]
    if not isinstance(items, list):
        errs.append("action_items 必须是数组")
        return errs
    for i, p in enumerate(items):
        for msg in item_errors(p, segment_ids):
            errs.append(f"action_items[{i}]: {msg}")
    return errs


def summary_schema_errors(row):
    """校验一行的纪要文字部分。返回错误列表；空列表=结构合规。"""
    if row is None:
        return ["缺少该会议的预测行"]
    if not isinstance(row, dict):
        return ["预测行必须是 JSON 对象"]
    errs = []
    extra = set(row) - ROW_KEYS
    if extra:
        errs.append("预测行含多余字段: " + ",".join(sorted(extra)))
    s = row.get("summary")
    if not isinstance(s, str) or not s.strip():
        errs.append("summary 必须是非空字符串")
    return errs


def _validate_judgment_record(mid, j):
    """校验审核记录的字段形状（不依赖 gold/pred）。非法直接抛 ValueError。"""
    if not isinstance(j, dict):
        raise ValueError(f"非法审核记录 {mid}: 必须是 JSON 对象")
    unknown = set(j) - JUDGMENT_KEYS
    if unknown:
        raise ValueError(f"非法审核记录 {mid}: 未知字段 {','.join(sorted(unknown))}")
    if "meeting_id" in j and j["meeting_id"] != mid:
        raise ValueError(f"非法审核记录 {mid}: meeting_id 不一致")
    if "action_matches" in j:
        pairs = j["action_matches"]
        if not isinstance(pairs, list):
            raise ValueError(f"非法审核记录 {mid}: action_matches 必须是数组")
        for pair in pairs:
            if (not isinstance(pair, list) or len(pair) != 2
                    or not isinstance(pair[0], str) or not _is_int(pair[1])):
                raise ValueError(
                    f"非法审核记录 {mid}: action_matches 每项必须是 [参考任务ID字符串, 预测零基索引整数]"
                )
    present = [k for k in SUMMARY_JUDGMENT_KEYS if k in j]
    if present and len(present) != len(SUMMARY_JUDGMENT_KEYS):
        raise ValueError(
            f"非法审核记录 {mid}: 纪要审核字段必须同时提供 "
            + ",".join(SUMMARY_JUDGMENT_KEYS)
        )
    if present:
        covered = j["covered_fact_ids"]
        if not isinstance(covered, list) or any(not isinstance(x, str) for x in covered):
            raise ValueError(f"非法审核记录 {mid}: covered_fact_ids 必须是字符串数组")
        if len(set(covered)) != len(covered):
            raise ValueError(f"非法审核记录 {mid}: covered_fact_ids 不能重复")
        nc, nu = j["claim_count"], j["unsupported_claim_count"]
        if not _is_int(nc) or nc < 0:
            raise ValueError(f"非法审核记录 {mid}: claim_count 必须是非负整数")
        if not _is_int(nu) or not 0 <= nu <= nc:
            raise ValueError(f"非法审核记录 {mid}: unsupported_claim_count 必须在 0..claim_count 之间")


# --------------------------------------------------------------------- matching
def key(t):
    """去标点/空白并 casefold；仅作为无人工对齐时的可复现临时基线。"""
    return re.sub(r"[\W_]+", "", t.casefold())


def match(gold, pred, pairs=None):
    """参考行动项与预测行动项的一对一匹配。

    pairs=None: 去标点文本完全相等的贪婪顺序匹配（临时基线，同义改写会低估）。
    pairs 给定: 人工语义对齐，[参考action_id, 预测数组零基索引]。
    """
    if pairs is not None:
        gi = {g["action_id"]: i for i, g in enumerate(gold)}
        seen_g, seen_p, out = set(), set(), []
        for pair in pairs:
            g, p = pair
            if g not in gi or type(p) is not int or not 0 <= p < len(pred) or g in seen_g or p in seen_p:
                raise ValueError("人工匹配必须一对一、ID有效，预测索引从0开始")
            seen_g.add(g)
            seen_p.add(p)
            out.append((gold[gi[g]], pred[p]))
        return out
    remaining = list(pred)
    out = []
    for g in gold:
        for i, p in enumerate(remaining):
            if key(g["task"]) == key(p["task"]):
                out.append((g, remaining.pop(i)))
                break
    return out


def _stripped(v):
    return v.strip() if isinstance(v, str) else v


def _ratio_block(correct, total):
    return {"correct": correct, "total": total, "accuracy": div(correct, total)}


def actions(meetings, labels, predictions, judgments=None):
    """行动项评测。meetings/labels/predictions 为 {meeting_id: row} 字典。"""
    judgments = judgments or {}
    for mid, j in judgments.items():
        _validate_judgment_record(mid, j)
    tp = fp = fn = valid = 0
    missing_prediction_meetings = valid_empty_output_meetings = 0
    fields = {k: [0, 0] for k in (
        "assignee", "deadline_raw", "deadline_date",
        "evidence_exact", "evidence_any_overlap",
        "deadline_date_on_gold_non_null", "deadline_date_abstention_on_gold_null",
    )}
    per = []
    for mid, m in meetings.items():
        gold = labels[mid]["action_items"]
        row = predictions.get(mid)
        if row is None:
            missing_prediction_meetings += 1
        seg_ids = {s["segment_id"] for s in m["transcript"]}
        errors = action_schema_errors(row, seg_ids)
        ok = not errors
        valid += int(ok)
        if ok:
            pred = row["action_items"]
            if not pred:
                valid_empty_output_meetings += 1
            # 行内多余字段等会在 action_schema_errors 中报错；否则只能取合法数组
            pairs = judgments.get(mid, {}).get("action_matches")
            matched = match(gold, pred, pairs)
        else:
            # 整场结构不合规时不给 TP；但数组里每条预测（含非法项）都必须计 FP，
            # 不能因结构错误把非空输出当成空输出、从而少算 FP、虚高 precision。
            raw_items = row.get("action_items") if isinstance(row, dict) else None
            pred = raw_items if isinstance(raw_items, list) else []
            matched = []

        t = len(matched)
        f = len(pred) - t
        n = len(gold) - t
        tp += t
        fp += f
        fn += n
        for g, p in matched:
            for field in ("assignee", "deadline_raw", "deadline_date"):
                fields[field][1] += 1
                fields[field][0] += (_stripped(g[field]) == _stripped(p[field]))
            ge, pe = set(g["evidence_segment_ids"]), set(p["evidence_segment_ids"])
            fields["evidence_exact"][1] += 1
            fields["evidence_exact"][0] += (ge == pe)
            fields["evidence_any_overlap"][1] += 1
            fields["evidence_any_overlap"][0] += bool(ge & pe)
            if g["deadline_date"] is not None:
                fields["deadline_date_on_gold_non_null"][1] += 1
                fields["deadline_date_on_gold_non_null"][0] += (g["deadline_date"] == p["deadline_date"])
            else:
                fields["deadline_date_abstention_on_gold_null"][1] += 1
                fields["deadline_date_abstention_on_gold_null"][0] += (p["deadline_date"] is None)
        per.append(dict(
            meeting_id=mid, valid_output=ok, schema_errors=errors,
            tp=t, fp=f, fn=n, predicted_items=len(pred),
        ))

    error_counts = Counter()
    for x in per:
        for msg in x["schema_errors"]:
            # 去掉具体下标，聚合为错误类别
            error_counts[re.sub(r"\[\d+\]", "[*]", msg)] += 1
    return dict(
        tp=tp, fp=fp, fn=fn,
        precision=div(tp, tp + fp), recall=div(tp, tp + fn), f1=div(2 * tp, 2 * tp + fp + fn),
        schema_valid_meetings=valid,
        expected_meetings=len(meetings),
        schema_valid_rate=div(valid, len(meetings)),
        missing_prediction_meetings=missing_prediction_meetings,
        valid_empty_output_meetings=valid_empty_output_meetings,
        schema_error_counts=dict(sorted(error_counts.items())),
        matched_fields={k: _ratio_block(v[0], v[1]) for k, v in fields.items()},
        per_meeting=per,
    )


# ---------------------------------------------------------------------- summary
def summaries(meetings, labels, predictions, judgments=None):
    """纪要评测。需要独立的后评测人工语义审核。

    每场会议状态：
      reviewed        有合法 summary + 完整人工审核字段（计入指标）
      unreviewed      有合法 summary，但未提供纪要审核字段（评测不完整）
      missing_output  没有该会议的预测行
      invalid_output  summary 缺失/为空/类型错误/预测行带多余字段
    """
    judgments = judgments or {}
    covered_total = reviewed_fact_total = claims_total = unsupported_total = 0
    all_fact_total = sum(len(labels[mid]["key_facts"]) for mid in meetings)
    counts = Counter()
    per = []
    for mid, _m in meetings.items():
        gold = labels[mid]["key_facts"]
        fs = {f["fact_id"] for f in gold}
        row = predictions.get(mid)
        errors = summary_schema_errors(row)
        if errors:
            status = "missing_output" if row is None else "invalid_output"
            counts[status] += 1
            per.append(dict(
                meeting_id=mid, status=status, schema_valid=False,
                schema_errors=errors, gold_facts=len(fs),
            ))
            continue
        j = judgments.get(mid)
        if j is not None:
            _validate_judgment_record(mid, j)
        if j is None or not any(k in j for k in SUMMARY_JUDGMENT_KEYS):
            counts["unreviewed"] += 1
            per.append(dict(
                meeting_id=mid, status="unreviewed", schema_valid=True,
                gold_facts=len(fs),
            ))
            continue
        _validate_judgment_record(mid, j)
        c = set(j["covered_fact_ids"])
        if not c <= fs:
            raise ValueError(f"非法审核记录 {mid}: covered_fact_ids 不是参考 fact_id 的子集")
        nc, nu = j["claim_count"], j["unsupported_claim_count"]
        reviewed_fact_total += len(fs)
        covered_total += len(c)
        claims_total += nc
        unsupported_total += nu
        counts["reviewed"] += 1
        per.append(dict(
            meeting_id=mid, status="reviewed", schema_valid=True,
            covered=len(c), gold_facts=len(fs),
            claim_count=nc, unsupported_claim_count=nu,
        ))
    expected = len(meetings)
    return dict(
        expected_meetings=expected,
        evaluated=counts["reviewed"],
        status_counts={k: counts[k] for k in ("reviewed", "unreviewed", "missing_output", "invalid_output")},
        evaluation_complete=(expected > 0 and counts["reviewed"] == expected),
        summary_schema_valid_rate=div(
            counts["reviewed"] + counts["unreviewed"], expected
        ),
        reviewed_claims=claims_total,
        reviewed_gold_facts=reviewed_fact_total,
        covered_facts=covered_total,
        unsupported_claims=unsupported_total,
        key_fact_coverage_on_reviewed_rows=div(covered_total, reviewed_fact_total),
        # 未审核/缺失输出都按未覆盖计；evaluation_complete 为 false 时只是下界。
        key_fact_coverage_on_all_expected_rows=div(covered_total, all_fact_total),
        factual_precision_on_reviewed_claims=div(claims_total - unsupported_total, claims_total),
        unsupported_claim_rate=div(unsupported_total, claims_total),
        per_meeting=per,
    )


# -------------------------------------------------------------------------- cli
def load_split(split):
    all_m = read(ROOT / "datasets/meetings.jsonl")
    selected = {k: v for k, v in all_m.items() if split == "all" or v["split"] == split}
    a = read(ROOT / "datasets/action_labels.jsonl")
    s = read(ROOT / "datasets/summary_labels.jsonl")
    if set(all_m) != set(a) or set(all_m) != set(s):
        raise ValueError("数据集三个文件的 meeting_id 不一致")
    return all_m, selected, a, s


def evaluate(predictions, judgments, split):
    all_m, m, a, s = load_split(split)
    if set(predictions) - set(all_m):
        raise ValueError("预测存在未知会议ID: " + ",".join(sorted(set(predictions) - set(all_m))))
    if set(judgments) - set(all_m):
        raise ValueError("审核存在未知会议ID: " + ",".join(sorted(set(judgments) - set(all_m))))
    for mid, j in judgments.items():
        if j.get("meeting_id") not in (None, mid):
            raise ValueError(f"非法审核记录 {mid}: meeting_id 不一致")
        _validate_judgment_record(mid, j)
    statuses = {a[mid]["review_status"] for mid in m} | {s[mid]["review_status"] for mid in m}
    reference_status = "human_reviewed" if m and statuses == {"reviewed"} else "draft_until_human_review"
    report = dict(
        evaluator_version=EVALUATOR_VERSION,
        split=split,
        reference_status=reference_status,
        action=actions(m, a, predictions, judgments),
        summary=summaries(m, s, predictions, judgments),
    )
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description="meeting_benchmark 离线评测器")
    p.add_argument("--predictions", required=True)
    p.add_argument("--judgments")
    p.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    p.add_argument("--output")
    args = p.parse_args(argv)
    try:
        pred = read(args.predictions)
        j = read(args.judgments) if args.judgments else {}
        report = evaluate(pred, j, args.split)
    except (ValueError, OSError) as e:
        p.error(str(e))
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
    else:
        print(out)


if __name__ == "__main__":
    main()
