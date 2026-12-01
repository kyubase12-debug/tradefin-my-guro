"""2일차: 뉴스 채점 결과를 정답 20건과 비교해 MAE · ±2 이내 비율 · 라벨 일치율을 계산하고 eval.md로 쓴다.

실행: uv run python scripts/eval_scores.py
입력: workbench/day2/outputs/news_scored.jsonl (내 채점) · data/checkpoints/d2_news_answer.csv (정답 20건)
      · data/checkpoints/d2_news.csv (원문) — 모두 읽기만 한다.
결과: workbench/day2/outputs/eval.md
계산식 (n = 정답과 news_id가 맞는 건수):
  MAE         = Σ|내 점수 − 정답 점수| / n
  ±2 이내 비율 = (|내 점수 − 정답 점수| ≤ 2 인 건수) / n
  라벨 일치율  = (내 label == label_true 인 건수) / n
차이 큰 순서: |차이| 큰 순 → 같으면 라벨 불일치 먼저 → 같으면 정답 파일 순서.
"""
import csv
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
SCORED = "workbench/day2/outputs/news_scored.jsonl"
ANSWER = "data/checkpoints/d2_news_answer.csv"
SRC = "data/checkpoints/d2_news.csv"
OUT = "workbench/day2/outputs/eval.md"
TOP_N = 2

# 차이가 큰 건의 이유 — 사람이(채점자가) 원문을 보고 적는 한 줄. 계산이 아니다.
REASONS = {
    "N01314": "헤드라인 'loses its largest customer contract'는 규칙상 '주요 고객 이탈'(3–4)인데, "
              "본문 'about 5% of revenue'를 보고 영향이 작다며 5로 낮췄다 — 정답은 사건 유형대로 3.",
    "N01339": "'fall by about 19 points'의 폭이 커서 4로 올렸지만, 규칙의 앵커는 '원가 상승' = 5 — "
              "폭이 아니라 사건 유형으로 매겨야 했다.",
}


def read_csv(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:   # BOM 대비
        return list(csv.DictReader(f))


def main() -> int:
    mine = {}
    with open(SCORED, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                o = json.loads(line)
                mine[o["news_id"]] = o
    answer = read_csv(ANSWER)
    src = {r["news_id"]: r for r in read_csv(SRC)}

    rows, missing = [], []
    for i, a in enumerate(answer):
        nid = a["news_id"]
        if nid not in mine:
            missing.append(nid)
            continue
        m = mine[nid]
        t = int(a["news_sent_0_10_true"])
        rows.append({
            "order": i, "news_id": nid, "pred": m["news_sent_0_10"], "true": t,
            "diff": m["news_sent_0_10"] - t, "label": m["label"], "label_true": a["label_true"],
            "evidence": m["evidence"], "note": a["note_ko"],
        })

    n = len(rows)
    abs_sum = sum(abs(r["diff"]) for r in rows)
    within2 = sum(1 for r in rows if abs(r["diff"]) <= 2)
    lab_ok = sum(1 for r in rows if r["label"] == r["label_true"])
    mae = abs_sum / n

    top = sorted(rows, key=lambda r: (-abs(r["diff"]), r["label"] == r["label_true"], r["order"]))[:TOP_N]

    L = []
    L.append("# 2일차 뉴스 채점 평가 — news_score_v1")
    L.append("")
    L.append(f"- 내 채점: `{SCORED}` (Claude가 news_score_v1 규칙으로 직접 읽고 채점, 100건)")
    L.append(f"- 정답: `{ANSWER}` ({len(answer)}건) — 이 중 news_id가 맞는 {n}건으로 비교"
             + (f", 내 채점에 없는 정답 {len(missing)}건: {', '.join(missing)}" if missing else ""))
    L.append(f"- 계산 코드: `scripts/eval_scores.py` (`uv run python scripts/eval_scores.py`로 다시 만든다)")
    L.append("")
    L.append("## 지표")
    L.append("")
    L.append("| 지표 | 계산식 | 값 |")
    L.append("|---|---|---|")
    L.append(f"| MAE | Σ\\|내 점수 − 정답\\| / n = {abs_sum} / {n} | **{mae:.2f}** |")
    L.append(f"| ±2 이내 비율 | (\\|차이\\| ≤ 2 건수) / n = {within2} / {n} | **{within2 / n:.0%}** |")
    L.append(f"| 라벨 일치율 | (label = label_true 건수) / n = {lab_ok} / {n} | **{lab_ok / n:.0%}** |")
    L.append("")
    L.append("## 차이가 가장 큰 2건")
    L.append("")
    L.append("정렬: |차이| 큰 순 → 같으면 라벨 불일치 먼저 → 같으면 정답 파일 순서.")
    L.append("")
    for k, r in enumerate(top, 1):
        s = src[r["news_id"]]
        L.append(f"### {k}. {r['news_id']} ({s['buyer_id']}, {s['date']}) — 내 점수 {r['pred']} ({r['label']}) "
                 f"vs 정답 {r['true']} ({r['label_true']}), 차이 {r['diff']:+d}")
        L.append("")
        L.append(f"> headline: {s['headline']}  ")
        L.append(f"> body_short: {s['body_short']}")
        L.append("")
        L.append(f"- 이유: {REASONS.get(r['news_id'], '확인 필요 — 이유를 아직 적지 않았다')}")
        L.append("")
    L.append("## 20건 전체")
    L.append("")
    L.append("| news_id | 내 점수 | 정답 | 차이 | 내 label | 정답 label | 일치 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in rows:
        ok = "O" if r["label"] == r["label_true"] else "X"
        L.append(f"| {r['news_id']} | {r['pred']} | {r['true']} | {r['diff']:+d} | {r['label']} | {r['label_true']} | {ok} |")
    L.append("")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"n={n}  MAE={mae:.2f}  ±2={within2}/{n}  label={lab_ok}/{n}")
    print("top:", ", ".join(f"{r['news_id']}({r['diff']:+d})" for r in top))
    print(f"-> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
