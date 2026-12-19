"""生成 meeting_benchmark 的三个 JSONL 数据集（无第三方依赖）。

数据来源：source/cases_part1.py（M001–M020）与 source/cases_part2.py（M021–M040），
共 40 场合成会议。

在项目根目录运行：
    python build_dataset.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from source.cases_part1 import CASES_PART1  # noqa: E402
from source.cases_part2 import CASES_PART2  # noqa: E402

DATASETS = ROOT / "datasets"
LABEL_VERSION = "1.0"
TIMEZONE = "Asia/Shanghai"
PART1_DATE = "2026-12-07"  # 第一批 20 场会议统一使用的合成日期

# 第一批会议原数据只有日期没有具体时刻，这里为展示补上合成时刻（不参与期限计算）。
PART1_TIMES = [
    "10:00", "14:00", "15:30", "09:30", "11:00",
    "10:30", "14:30", "09:00", "16:00", "10:00",
    "14:00", "09:30", "11:30", "15:00", "10:00",
    "14:30", "11:00", "16:30", "13:30", "17:00",
]

# 逐会议的人工复核记录。没有记录的会议默认是 draft，新增数据不会被自动标为已审核。
REVIEW_RECORDS_PATH = ROOT / "source" / "review_records.json"
REVIEW_FIELDS = ("review_status", "reviewed_by", "reviewed_at")


def load_review_records():
    raw = json.loads(REVIEW_RECORDS_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("source/review_records.json 必须是 meeting_id -> 复核记录的 JSON 对象")
    return raw


REVIEW_RECORDS = load_review_records()


def review_fields(mid):
    """返回该会议的复核字段；没有逐会议记录的会议默认 draft。"""
    record = REVIEW_RECORDS.get(mid)
    if record is None:
        return {"review_status": "draft"}
    if not isinstance(record, dict):
        raise ValueError(f"review_records[{mid}] 必须是 JSON 对象")
    return {k: record[k] for k in REVIEW_FIELDS if k in record}


def seg_ids(nums):
    return [f"S{n:03d}" for n in nums]


def reading_seconds(text):
    """由文本长度估算的合成发言时长；不是音频测量值。"""
    n = len(re.sub(r"\s+", "", text))
    return max(3, round(n / 4.5))


def transcript_for(turns):
    """返回 (transcript, duration_seconds)。

    每段有 start_seconds；段间留 1 秒静默；持续时间包含结尾 1 秒收尾。
    全部为按字数估算的模拟值，不对应真实录音。
    """
    segments = []
    cursor = 0
    for i, (speaker, text) in enumerate(turns, 1):
        seconds = reading_seconds(text)
        segments.append(dict(
            segment_id=f"S{i:03d}",
            start_seconds=cursor,
            speaker=speaker,
            text=text,
        ))
        cursor += seconds + 1
    return segments, cursor


def iter_cases():
    """统一产出 {meeting_id, split, title, date, time, turns, facts, actions, boundaries}。"""
    for i, (title, split, turns, facts, acts, bounds) in enumerate(CASES_PART1, 1):
        yield dict(
            meeting_id=f"M{i:03d}", split=split, title=title,
            meeting_date=PART1_DATE, meeting_time=PART1_TIMES[i - 1],
            turns=turns, facts=facts, actions=acts, boundaries=bounds,
        )
    yield from CASES_PART2


def build():
    meetings, summaries, actions = [], [], []
    seen = set()
    for case in iter_cases():
        mid = case["meeting_id"]
        if mid in seen:
            raise ValueError(f"重复 meeting_id: {mid}")
        seen.add(mid)
        review = review_fields(mid)
        turns = case["turns"]
        participants = list(dict.fromkeys(speaker for speaker, _ in turns))
        segments, duration = transcript_for(turns)
        meetings.append(dict(
            meeting_id=mid,
            split=case["split"],
            source="synthetic",
            title=case["title"],
            meeting_date=case["meeting_date"],
            meeting_time=case["meeting_time"],
            duration_seconds=duration,
            timezone=TIMEZONE,
            owner=participants[0],
            participants=participants,
            transcript=segments,
        ))

        facts = []
        for j, (fact, ev) in enumerate(case["facts"], 1):
            facts.append(dict(
                fact_id=f"K{j:02d}", fact=fact, evidence_segment_ids=seg_ids(ev),
            ))
        summaries.append(dict(
            meeting_id=mid, **review,
            label_version=LABEL_VERSION,
            key_facts=facts,
        ))

        items = []
        for j, (task, assignee, raw, date, ev) in enumerate(case["actions"], 1):
            items.append(dict(
                action_id=f"A{j:02d}", task=task, assignee=assignee,
                deadline_raw=raw, deadline_date=date, evidence_segment_ids=seg_ids(ev),
            ))
        boundaries = []
        for j, (label, desc, ev) in enumerate(case["boundaries"], 1):
            boundaries.append(dict(
                boundary_id=f"B{j:02d}", label=label, description=desc,
                evidence_segment_ids=seg_ids(ev),
            ))
        actions.append(dict(
            meeting_id=mid, **review,
            label_version=LABEL_VERSION,
            action_items=items, boundary_cases=boundaries,
        ))
    return meetings, summaries, actions


def write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main():
    DATASETS.mkdir(exist_ok=True)
    meetings, summaries, actions = build()
    write_jsonl(DATASETS / "meetings.jsonl", meetings)
    write_jsonl(DATASETS / "summary_labels.jsonl", summaries)
    write_jsonl(DATASETS / "action_labels.jsonl", actions)
    print(
        f"wrote {len(meetings)} meetings / "
        f"{sum(len(x['key_facts']) for x in summaries)} facts / "
        f"{sum(len(x['action_items']) for x in actions)} actions / "
        f"{sum(len(x['boundary_cases']) for x in actions)} boundary cases -> {DATASETS}"
    )


if __name__ == "__main__":
    main()
