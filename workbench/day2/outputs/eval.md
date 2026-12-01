# 2일차 뉴스 채점 평가 — news_score_v1

- 내 채점: `workbench/day2/outputs/news_scored.jsonl` (Claude가 news_score_v1 규칙으로 직접 읽고 채점, 100건)
- 정답: `data/checkpoints/d2_news_answer.csv` (20건) — 이 중 news_id가 맞는 20건으로 비교
- 계산 코드: `scripts/eval_scores.py` (`uv run python scripts/eval_scores.py`로 다시 만든다)

## 지표

| 지표 | 계산식 | 값 |
|---|---|---|
| MAE | Σ\|내 점수 − 정답\| / n = 9 / 20 | **0.45** |
| ±2 이내 비율 | (\|차이\| ≤ 2 건수) / n = 20 / 20 | **100%** |
| 라벨 일치율 | (label = label_true 건수) / n = 18 / 20 | **90%** |

## 차이가 가장 큰 2건

정렬: |차이| 큰 순 → 같으면 라벨 불일치 먼저 → 같으면 정답 파일 순서.

### 1. N01314 (B088, 2026-08-03) — 내 점수 5 (watch) vs 정답 3 (high), 차이 +2

> headline: Tareon Contracting LLC loses its largest customer contract  
> body_short: The contract accounted for about 5% of revenue.

- 이유: 헤드라인 'loses its largest customer contract'는 규칙상 '주요 고객 이탈'(3–4)인데, 본문 'about 5% of revenue'를 보고 영향이 작다며 5로 낮췄다 — 정답은 사건 유형대로 3.

### 2. N01339 (B032, 2026-08-15) — 내 점수 4 (high) vs 정답 5 (watch), 차이 -1

> headline: Nilora Water & Wastewater Authority warns margins will narrow on higher input costs  
> body_short: Management expects operating margin to fall by about 19 points this year.

- 이유: 'fall by about 19 points'의 폭이 커서 4로 올렸지만, 규칙의 앵커는 '원가 상승' = 5 — 폭이 아니라 사건 유형으로 매겨야 했다.

## 20건 전체

| news_id | 내 점수 | 정답 | 차이 | 내 label | 정답 label | 일치 |
|---|---|---|---|---|---|---|
| N01383 | 7 | 7 | +0 | low | low | O |
| N01381 | 9 | 9 | +0 | low | low | O |
| N01374 | 2 | 2 | +0 | severe | severe | O |
| N01371 | 4 | 3 | +1 | high | high | O |
| N01361 | 7 | 8 | -1 | low | low | O |
| N01360 | 8 | 9 | -1 | low | low | O |
| N01357 | 7 | 7 | +0 | low | low | O |
| N01356 | 7 | 8 | -1 | low | low | O |
| N01354 | 0 | 0 | +0 | severe | severe | O |
| N01351 | 9 | 9 | +0 | low | low | O |
| N01347 | 9 | 10 | -1 | low | low | O |
| N01343 | 5 | 5 | +0 | watch | watch | O |
| N01339 | 4 | 5 | -1 | high | watch | X |
| N01334 | 5 | 5 | +0 | watch | watch | O |
| N01327 | 7 | 7 | +0 | low | low | O |
| N01321 | 7 | 8 | -1 | low | low | O |
| N01311 | 0 | 0 | +0 | severe | severe | O |
| N01312 | 7 | 7 | +0 | low | low | O |
| N01314 | 5 | 3 | +2 | watch | high | X |
| N01295 | 7 | 7 | +0 | low | low | O |
