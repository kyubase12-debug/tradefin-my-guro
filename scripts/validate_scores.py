"""2일차: 뉴스 채점 결과(news_scored.jsonl)를 news_score_v1 규칙의 형식대로 검사한다. 채점은 하지 않는다.

실행: uv run python scripts/validate_scores.py [채점파일] [원문CSV]
기본: workbench/day2/outputs/news_scored.jsonl · data/checkpoints/d2_news.csv — 둘 다 읽기만 한다.
검사:
  1. 줄 수가 100인가
  2. news_sent_0_10이 0–10 정수인가(True/False · 5.0 같은 실수는 위반)
  3. label이 점수 대역과 맞는가 — 0–2 severe · 3–4 high · 5 watch · 6–10 low
  4. evidence가 원문(news_id가 같은 행)의 headline 또는 body_short 안에 글자 그대로 있는가
결과: 위반 행만 출력한다. 위반이 없으면 종료 코드 0, 있으면 1.
"""
import csv
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
SCORED = sys.argv[1] if len(sys.argv) > 1 else "workbench/day2/outputs/news_scored.jsonl"
SRC = sys.argv[2] if len(sys.argv) > 2 else "data/checkpoints/d2_news.csv"
EXPECTED_LINES = 100


def band(score: int) -> str:
    """점수 → label (news_score_v1 규칙 5)."""
    if score <= 2:
        return "severe"
    if score <= 4:
        return "high"
    if score == 5:
        return "watch"
    return "low"


def main() -> int:
    # 원문 CSV는 BOM이 있어 utf-8-sig로 읽는다
    with open(SRC, encoding="utf-8-sig", newline="") as f:
        src = {r["news_id"]: r for r in csv.DictReader(f)}
    with open(SCORED, encoding="utf-8") as f:
        lines = f.read().splitlines()

    problems: list[tuple[int, str, list[str]]] = []  # (줄 번호, news_id, 위반 목록)

    # 1. 줄 수
    if len(lines) != EXPECTED_LINES:
        problems.append((0, "-", [f"줄 수 {len(lines)} (기대 {EXPECTED_LINES})"]))

    for no, line in enumerate(lines, 1):
        try:
            o = json.loads(line)
        except json.JSONDecodeError as e:
            problems.append((no, "?", [f"JSON 아님: {e.msg}"]))
            continue
        nid = o.get("news_id", "?")
        p: list[str] = []

        # 2. 점수: 0–10 정수 (bool은 int의 하위형이라 따로 막는다)
        s = o.get("news_sent_0_10")
        score_ok = isinstance(s, int) and not isinstance(s, bool) and 0 <= s <= 10
        if not score_ok:
            p.append(f"점수가 0–10 정수 아님: {s!r}")

        # 3. label ↔ 점수 대역 (점수가 올바를 때만 대역을 따진다)
        lab = o.get("label")
        if score_ok and lab != band(s):
            p.append(f"label 불일치: {lab!r} (점수 {s} → {band(s)!r})")

        # 4. evidence가 원문에 글자 그대로
        ev = o.get("evidence")
        r = src.get(nid)
        if r is None:
            p.append("원문 CSV에 없는 news_id")
        elif not isinstance(ev, str) or not ev.strip():
            p.append("evidence 비어 있음")
        elif ev not in r["headline"] and ev not in r["body_short"]:
            p.append(f"evidence가 원문에 없음: {ev!r}")

        if p:
            problems.append((no, nid, p))

    print(f"검사: {SCORED} ({len(lines)}줄) ↔ {SRC}")
    if not problems:
        print("위반 0건 — 모두 통과")
        return 0
    print(f"위반 {len(problems)}건")
    print("| 줄 | news_id | 위반 |")
    print("|---|---|---|")
    for no, nid, p in problems:
        print(f"| {no or '-'} | {nid} | {' · '.join(p)} |")
    return 1


if __name__ == "__main__":
    sys.exit(main())
