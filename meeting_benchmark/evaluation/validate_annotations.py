"""标注 / 数据集结构与一致性自检（零第三方依赖）。

在项目根目录运行：
    python evaluation/validate_annotations.py
    python evaluation/validate_annotations.py --output validation_report.json

它只检查结构、引用、日期格式和当前标注规范下的可机械化约束；
语义正确性（是否真的算行动项、负责人是否指代正确等）仍必须人工复核。

对畸形数据（字段类型错误、嵌套项不是对象等）返回错误清单而不是抛出异常。
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "datasets"
ALLOWED_SPLITS = ("dev", "test")
ALLOWED_BOUNDARY_LABELS = ("candidate", "proposal", "conditional", "existing_event")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_nonneg_int(x):
    return type(x) is int and x >= 0


def _read(path):
    rows, errors = [], []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            errors.append(f"{Path(path).name}:{n}: 非法 JSON: {e}")
            continue
        if not isinstance(row, dict):
            errors.append(f"{Path(path).name}:{n}: 行不是 JSON 对象")
            continue
        rows.append(row)
    return rows, errors


def _date_ok(s):
    if not isinstance(s, str) or not DATE_RE.match(s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def _evidence_errors(ev, seg_ids):
    """证据数组的类型/存在性/去重校验；不因不可哈希元素等异常退出。"""
    if not isinstance(ev, list) or not ev:
        return ["evidence_segment_ids 必须是非空数组"]
    if any(not isinstance(s, str) for s in ev):
        return ["evidence_segment_ids 只能包含字符串段号"]
    errs = []
    if any(s not in seg_ids for s in ev):
        errs.append("evidence_segment_ids 引用了不存在的段")
    if len(set(ev)) != len(ev):
        errs.append("evidence_segment_ids 不能重复")
    return errs


def _safe_transcript(m):
    """只取 dict 类型的转写段，供下游容错使用（结构错误已另行记录）。"""
    transcript = m.get("transcript")
    if not isinstance(transcript, list):
        return []
    return [s for s in transcript if isinstance(s, dict)]


def _seg_ids(m):
    return {
        s.get("segment_id") for s in _safe_transcript(m)
        if isinstance(s.get("segment_id"), str)
    }


def _evidence_text(ev, seg_map):
    """证据段文本拼接；若证据或文本畸形则返回 None。"""
    if not isinstance(ev, list) or not all(isinstance(x, str) and x in seg_map for x in ev):
        return None
    texts = [seg_map[x].get("text") for x in ev]
    if not all(isinstance(t, str) for t in texts):
        return None
    return "".join(texts)


def _review_errors(row):
    """校验复核状态字段：reviewed 行必须记录审核人与审核日期。"""
    errs = []
    status = row.get("review_status")
    if status not in ("draft", "reviewed"):
        errs.append("review_status 非法")
    elif status == "reviewed":
        by, at = row.get("reviewed_by"), row.get("reviewed_at")
        if not isinstance(by, str) or not by.strip():
            errs.append("reviewed 行必须记录非空字符串 reviewed_by")
        if not _date_ok(at):
            errs.append("reviewed 行 reviewed_at 必须是有效 YYYY-MM-DD")
    else:
        if "reviewed_by" in row or "reviewed_at" in row:
            errs.append("draft 行不应带 reviewed_by/reviewed_at")
    if row.get("label_version") != "1.0":
        errs.append("label_version 应为 1.0")
    return errs


def validate(root=ROOT):
    """返回 (report_dict, errors)。errors 为空代表通过；畸形数据进入 errors 而不是异常。"""
    root = Path(root)
    datasets = root / "datasets"
    errors = []
    meetings, errs = _read(datasets / "meetings.jsonl"); errors += errs
    summaries, errs = _read(datasets / "summary_labels.jsonl"); errors += errs
    actions, errs = _read(datasets / "action_labels.jsonl"); errors += errs

    def unique(rows, name):
        counts = Counter()
        out = {}
        for i, r in enumerate(rows, 1):
            mid = r.get("meeting_id")
            if not isinstance(mid, str) or not mid.strip():
                errors.append(f"{name}: 第 {i} 条 meeting_id 必须是非空字符串")
                continue
            counts[mid] += 1
            out[mid] = r
        for mid, n in counts.items():
            if n > 1:
                errors.append(f"{name}: 重复 meeting_id {mid}")
        return out

    mm, ss, aa = unique(meetings, "meetings"), unique(summaries, "summary_labels"), unique(actions, "action_labels")
    if set(mm) != set(ss):
        errors.append(f"meetings 与 summary_labels ID 不一致: {sorted(set(mm) ^ set(ss))}")
    if set(mm) != set(aa):
        errors.append(f"meetings 与 action_labels ID 不一致: {sorted(set(mm) ^ set(aa))}")

    # ---------------------------------------------------------------- meetings
    for mid, m in mm.items():
        where = f"meetings[{mid}]"
        split = m.get("split")
        if not isinstance(split, str) or split not in ALLOWED_SPLITS:
            errors.append(f"{where}: split 必须是 {'/'.join(ALLOWED_SPLITS)} 之一")
        try:
            date.fromisoformat(m.get("meeting_date", ""))
        except (TypeError, ValueError):
            errors.append(f"{where}: meeting_date 不是有效日期")
        if not isinstance(m.get("meeting_time"), str) or not TIME_RE.match(m.get("meeting_time", "")):
            errors.append(f"{where}: meeting_time 必须是 HH:MM")
        dur = m.get("duration_seconds")
        if not (_is_nonneg_int(dur) and dur > 0):
            errors.append(f"{where}: duration_seconds 必须是正整数")
        raw_participants = m.get("participants")
        participants_ok = (
            isinstance(raw_participants, list) and bool(raw_participants)
            and all(isinstance(x, str) and x.strip() for x in raw_participants)
            and len(set(raw_participants)) == len(raw_participants)
        )
        if not participants_ok:
            errors.append(f"{where}: participants 必须是非空且不重复的字符串数组")
            participants = []
        else:
            participants = raw_participants
        if m.get("owner") not in participants:
            errors.append(f"{where}: owner 必须是 participants 之一")
        if m.get("timezone") != "Asia/Shanghai":
            errors.append(f"{where}: timezone 应为 Asia/Shanghai")
        transcript = m.get("transcript")
        if not isinstance(transcript, list) or not transcript:
            errors.append(f"{where}: transcript 必须是非空数组")
            continue
        prev = -1
        for j, seg in enumerate(transcript, 1):
            expected = f"S{j:03d}"
            if not isinstance(seg, dict):
                errors.append(f"{where}: 第 {j} 段必须是 JSON 对象")
                continue
            if seg.get("segment_id") != expected:
                errors.append(f"{where}: 第 {j} 段 segment_id 应为 {expected}")
            if seg.get("speaker") not in participants:
                errors.append(f"{where}/{expected}: speaker 不在 participants")
            if not isinstance(seg.get("text"), str) or not seg["text"].strip():
                errors.append(f"{where}/{expected}: text 为空或非字符串")
            st = seg.get("start_seconds")
            if not _is_nonneg_int(st):
                errors.append(f"{where}/{expected}: start_seconds 必须是非负整数")
            elif prev >= 0 and st <= prev:
                errors.append(f"{where}/{expected}: start_seconds 必须严格递增")
            elif _is_nonneg_int(dur) and st >= dur:
                errors.append(f"{where}/{expected}: start_seconds 超出 duration_seconds")
            if _is_nonneg_int(st):
                prev = st

    # ------------------------------------------------------------- summary labels
    for mid, row in ss.items():
        if mid not in mm:
            continue
        where = f"summary_labels[{mid}]"
        seg_ids = _seg_ids(mm[mid])
        for e in _review_errors(row):
            errors.append(f"{where}: {e}")
        kf = row.get("key_facts")
        if not isinstance(kf, list) or not kf:
            errors.append(f"{where}: key_facts 必须是非空数组")
            continue
        seen = set()
        for j, k in enumerate(kf, 1):
            if not isinstance(k, dict):
                errors.append(f"{where}: 第 {j} 条 key_fact 必须是 JSON 对象")
                continue
            fid = k.get("fact_id")
            expected = f"K{j:02d}"
            if fid != expected:
                errors.append(f"{where}: 第 {j} 条 fact_id 应为 {expected}")
            if not isinstance(fid, str):
                errors.append(f"{where}: 第 {j} 条 fact_id 必须是字符串")
            else:
                if fid in seen:
                    errors.append(f"{where}: 重复 fact_id {fid}")
                seen.add(fid)
            if not isinstance(k.get("fact"), str) or not k["fact"].strip():
                errors.append(f"{where}/{fid}: fact 必须是非空字符串")
            for e in _evidence_errors(k.get("evidence_segment_ids"), seg_ids):
                errors.append(f"{where}/{fid}: {e}")

    # -------------------------------------------------------------- action labels
    for mid, row in aa.items():
        if mid not in mm:
            continue
        where = f"action_labels[{mid}]"
        m = mm[mid]
        transcript = _safe_transcript(m)
        seg_map = {
            s.get("segment_id"): s for s in transcript
            if isinstance(s.get("segment_id"), str)
        }
        seg_ids = set(seg_map)
        raw_participants = m.get("participants")
        participants = (
            {x for x in raw_participants if isinstance(x, str)}
            if isinstance(raw_participants, list) else set()
        )
        for e in _review_errors(row):
            errors.append(f"{where}: {e}")
        items = row.get("action_items")
        if not isinstance(items, list):
            errors.append(f"{where}: action_items 必须是数组")
            items = []
        seen = set()
        for j, k in enumerate(items, 1):
            label = f"{where}/A{j:02d}"
            if not isinstance(k, dict):
                errors.append(f"{label}: 行动项必须是 JSON 对象")
                continue
            aid = k.get("action_id")
            if aid != f"A{j:02d}":
                errors.append(f"{label}: action_id 应为 A{j:02d}")
            if not isinstance(aid, str):
                errors.append(f"{label}: action_id 必须是字符串")
            else:
                if aid in seen:
                    errors.append(f"{where}: 重复 action_id {aid}")
                seen.add(aid)
            if not isinstance(k.get("task"), str) or not k["task"].strip():
                errors.append(f"{label}: task 必须是非空字符串")
            who = k.get("assignee")
            if who is not None and (not isinstance(who, str) or who not in participants):
                errors.append(f"{label}: assignee 必须是 null 或本会议参与者")
            raw, d = k.get("deadline_raw"), k.get("deadline_date")
            if raw is not None and (not isinstance(raw, str) or not raw.strip()):
                errors.append(f"{label}: deadline_raw 必须是非空字符串或 null")
            if d is not None:
                if not _date_ok(d):
                    errors.append(f"{label}: deadline_date 不是有效 YYYY-MM-DD")
                if not (isinstance(raw, str) and raw.strip()):
                    errors.append(f"{label}: 有 deadline_date 时 deadline_raw 不能为 null")
                if _date_ok(d) and _date_ok(m.get("meeting_date")) and d < m["meeting_date"]:
                    errors.append(f"{label}: deadline_date 早于 meeting_date")
            ev = k.get("evidence_segment_ids")
            for e in _evidence_errors(ev, seg_ids):
                errors.append(f"{label}: {e}")
            if isinstance(raw, str):
                text = _evidence_text(ev, seg_map)
                if text is not None and raw not in text:
                    errors.append(f"{label}: deadline_raw「{raw}」未在引用原文中出现（应保留原文期限）")

        cases = row.get("boundary_cases")
        if not isinstance(cases, list):
            errors.append(f"{where}: boundary_cases 必须是数组")
            cases = []
        seen = set()
        for j, b in enumerate(cases, 1):
            label = f"{where}/B{j:02d}"
            if not isinstance(b, dict):
                errors.append(f"{label}: 边界案例必须是 JSON 对象")
                continue
            bid = b.get("boundary_id")
            if bid != f"B{j:02d}":
                errors.append(f"{label}: boundary_id 应为 B{j:02d}")
            if not isinstance(bid, str):
                errors.append(f"{label}: boundary_id 必须是字符串")
            else:
                if bid in seen:
                    errors.append(f"{where}: 重复 boundary_id {bid}")
                seen.add(bid)
            if not isinstance(b.get("label"), str) or b.get("label") not in ALLOWED_BOUNDARY_LABELS:
                errors.append(f"{label}: label 必须是 {'/'.join(ALLOWED_BOUNDARY_LABELS)}")
            if not isinstance(b.get("description"), str) or not b["description"].strip():
                errors.append(f"{label}: description 必须是非空字符串")
            for e in _evidence_errors(b.get("evidence_segment_ids"), seg_ids):
                errors.append(f"{label}: {e}")

    # ------------------------------------------------------------------ summary
    splits = Counter(
        m.get("split") for m in mm.values() if isinstance(m.get("split"), str)
    )
    labels = Counter()
    label_status = Counter()
    for row in list(ss.values()) + list(aa.values()):
        status = row.get("review_status")
        if isinstance(status, str):
            label_status[status] += 1
    for row in aa.values():
        cases = row.get("boundary_cases")
        if isinstance(cases, list):
            labels.update(
                b.get("label") for b in cases
                if isinstance(b, dict) and isinstance(b.get("label"), str)
            )
    def _dict_entries(row, field):
        value = row.get(field)
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []

    facts = [x for row in ss.values() for x in _dict_entries(row, "key_facts")]
    action_items = [x for row in aa.values() for x in _dict_entries(row, "action_items")]
    boundaries = [x for row in aa.values() for x in _dict_entries(row, "boundary_cases")]
    actions_by_split = Counter()
    for row in aa.values():
        mid = row.get("meeting_id")
        if not isinstance(mid, str) or mid not in mm:
            continue
        split = mm[mid].get("split")
        if isinstance(split, str):
            value = row.get("action_items")
            if isinstance(value, list):
                actions_by_split[split] += len(value)
    speakers = set()
    for m in mm.values():
        raw_participants = m.get("participants")
        if isinstance(raw_participants, list):
            speakers.update(x for x in raw_participants if isinstance(x, str))
    valid_dates = [m["meeting_date"] for m in mm.values() if _date_ok(m.get("meeting_date"))]
    transcripts = [m["transcript"] for m in mm.values() if isinstance(m.get("transcript"), list)]
    report = dict(
        validation_ok=not errors,
        error_count=len(errors),
        errors=errors,
        counts=dict(
            meetings=len(mm),
            transcripts_segments=sum(len(t) for t in transcripts),
            speakers=len(speakers),
            key_facts=len(facts),
            action_items=len(action_items),
            boundary_cases=len(boundaries),
            meetings_without_action_items=sum(
                1 for r in aa.values()
                if not isinstance(r.get("action_items"), list) or not r.get("action_items")
            ),
            actions_with_null_assignee=sum(1 for x in action_items if x.get("assignee") is None),
            actions_with_null_deadline_date=sum(1 for x in action_items if x.get("deadline_date") is None),
            actions_with_null_deadline_raw=sum(1 for x in action_items if x.get("deadline_raw") is None),
        ),
        splits=dict(splits),
        actions_by_split=dict(actions_by_split),
        boundary_labels=dict(sorted(labels.items())),
        label_status=dict(label_status),
        meeting_date_range=[min(valid_dates), max(valid_dates)] if valid_dates else [None, None],
    )
    return report, errors


def main(argv=None):
    p = argparse.ArgumentParser(description="标注数据集自检")
    p.add_argument("--output", help="可选：把审计报告写成 JSON")
    args = p.parse_args(argv)
    report, errors = validate()
    if args.output:
        Path(args.output).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if errors:
        print(f"FAILED: {len(errors)} 个问题", file=sys.stderr)
        for e in errors:
            print(" - " + e, file=sys.stderr)
        raise SystemExit(1)
    print("OK: 数据集结构与引用自检通过")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
