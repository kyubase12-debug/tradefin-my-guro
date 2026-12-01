"""2일차: 정제 결과(실습 A)에 미납 · 누적연체 · 뉴스 30일 피처를 붙여 2일차 최종 피처 표를 만든다.

실행: uv run python scripts/d2_end_features.py
입력 (모두 읽기만 한다):
  workbench/day2/outputs/d2_buyers_clean.csv  — 실습 A 결과(150행 · 25열, buyer_id … fx_chg_30d_lag30 · late_30d)
  data/checkpoints/d2_start.xlsx              — buyer_features_raw(ref_date = 2026-08-31 행만) · fx_at_ref(2026-08-31)
  workbench/day2/outputs/news_scored.jsonl    — 뉴스 채점(news_score_v1)
  data/checkpoints/d2_news.csv                — 뉴스 원문(창 안 기사가 모두 채점됐는지 확인용)
결과: workbench/day2/outputs/d2_end_features.csv (utf-8-sig, 150행 · 32열, buyer_id 첫 열 · late_30d 끝 열)

계산
  기준일 ASOF = 2026-08-31, 뉴스 창 = (2026-08-01, 2026-08-31] — 08-01 제외, 08-31 포함, 기사 date 기준
  news_cnt_30d        = 창 안 기사 수
  news_sent_0_10_30d  = 창 안 news_sent_0_10 평균        (기사 없으면 5)
  news_sent_min_30d   = 창 안 news_sent_0_10 최솟값      (기사 없으면 5 — 평균과 같은 중립값)
  news_risk_30d       = 10 − news_sent_0_10_30d
  no_news_flag        = 창 안 기사가 0건이면 1, 아니면 0
  overdue_usd         = overdue_amount × (overdue_ccy의 KRW 환율 ÷ 단위) ÷ USD/KRW 환율   (fx_at_ref 2026-08-31)
                        JPY는 'KRW per 100 JPY'라 100으로 나눈다
  cum_dpd_days        = buyer_features_raw 그대로
"""
import json
import sys

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
CLEAN = "workbench/day2/outputs/d2_buyers_clean.csv"
START = "data/checkpoints/d2_start.xlsx"
SCORED = "workbench/day2/outputs/news_scored.jsonl"
NEWS_SRC = "data/checkpoints/d2_news.csv"
OUT = "workbench/day2/outputs/d2_end_features.csv"

ASOF = pd.Timestamp("2026-08-31")
WIN_START = pd.Timestamp("2026-08-01")   # 창 시작(제외)
NEUTRAL = 5                              # 뉴스 없을 때 채우는 중립 점수
N_BUYERS = 150

# 통화 → fx_at_ref의 ccy 이름과 단위(KRW per unit)
FX_KEY = {"USD": ("USD", 1), "EUR": ("EUR", 1), "CNY": ("CNY", 1), "JPY": ("JPY100", 100)}
NEW_COLS = ["overdue_usd", "cum_dpd_days", "news_cnt_30d", "news_sent_0_10_30d",
            "news_sent_min_30d", "news_risk_30d", "no_news_flag"]


def main() -> int:
    # ---------- 실습 A 결과
    clean = pd.read_csv(CLEAN, encoding="utf-8-sig")
    base_cols = [c for c in clean.columns if c != "late_30d"]          # buyer_id … fx_chg_30d_lag30
    assert base_cols[0] == "buyer_id" and base_cols[-1] == "fx_chg_30d_lag30", base_cols
    assert len(clean) == N_BUYERS and clean["buyer_id"].is_unique, "정제 결과가 150행 · ID 유일이 아니다"

    # ---------- buyer_features_raw (기준일 08-31) → overdue_usd · cum_dpd_days
    raw = pd.read_excel(START, sheet_name="buyer_features_raw")
    raw = raw[pd.to_datetime(raw["ref_date"]) == ASOF]
    assert len(raw) == N_BUYERS and raw["buyer_id"].is_unique, "buyer_features_raw 08-31 행이 150 · 유일이 아니다"

    fx = pd.read_excel(START, sheet_name="fx_at_ref")
    fx = fx[pd.to_datetime(fx["ref_date"]) == ASOF].set_index("ccy")["krw_close"]
    usd_krw = fx["USD"]

    unknown = set(raw["overdue_ccy"]) - set(FX_KEY)
    assert not unknown, f"환율이 없는 통화: {unknown}"
    krw_per_unit = raw["overdue_ccy"].map(lambda c: fx[FX_KEY[c][0]] / FX_KEY[c][1])
    raw = raw.assign(overdue_usd=(raw["overdue_amount"] * krw_per_unit / usd_krw).round(2))
    print("환율(2026-08-31, KRW): " + " · ".join(f"{k} {v}" for k, v in fx.items()))

    # ---------- 뉴스 30일 창
    scored = pd.DataFrame([json.loads(l) for l in open(SCORED, encoding="utf-8") if l.strip()])
    scored["date"] = pd.to_datetime(scored["date"])
    src = pd.read_csv(NEWS_SRC, encoding="utf-8-sig", parse_dates=["date"])

    def in_win(d: pd.Series) -> pd.Series:
        return (d > WIN_START) & (d <= ASOF)

    win = scored[in_win(scored["date"])]
    # 검사: 창 안에 9월 기사 0건 · 기준일 이후 기사 0건
    assert (win["date"].dt.month == 9).sum() == 0, "창 안에 9월 기사가 있다"
    assert (win["date"] > ASOF).sum() == 0, "창 안에 기준일 이후 기사가 있다"
    # 검사: 원문에서 창 안 기사가 모두 채점됐다
    src_win = set(src.loc[in_win(src["date"]), "news_id"])
    unscored = src_win - set(win["news_id"])
    assert not unscored, f"창 안 기사 중 채점되지 않은 것: {sorted(unscored)}"
    print(f"뉴스 창 {WIN_START.date()} 초과 ~ {ASOF.date()} 이하: 기사 {len(win)}건 · 바이어 {win['buyer_id'].nunique()}곳 "
          f"(9월 기사 0건 · 미채점 0건)")

    agg = win.groupby("buyer_id")["news_sent_0_10"].agg(
        news_cnt_30d="count", news_sent_0_10_30d="mean", news_sent_min_30d="min").reset_index()

    # ---------- LEFT JOIN (buyer_id)
    out = (clean[base_cols]
           .merge(raw[["buyer_id", "overdue_usd", "cum_dpd_days"]], on="buyer_id", how="left", validate="1:1")
           .merge(agg, on="buyer_id", how="left", validate="1:1"))
    out["no_news_flag"] = out["news_cnt_30d"].isna().astype(int)
    out["news_cnt_30d"] = out["news_cnt_30d"].fillna(0).astype(int)
    out["news_sent_0_10_30d"] = out["news_sent_0_10_30d"].fillna(NEUTRAL).round(4)
    out["news_sent_min_30d"] = out["news_sent_min_30d"].fillna(NEUTRAL).astype(int)
    out["news_risk_30d"] = (10 - out["news_sent_0_10_30d"]).round(4)
    out = out.merge(clean[["buyer_id", "late_30d"]], on="buyer_id", how="left", validate="1:1")
    out = out[base_cols + NEW_COLS + ["late_30d"]]

    # ---------- 검사
    assert len(out) == N_BUYERS, f"행 수 {len(out)} ≠ 150"
    assert out["buyer_id"].is_unique, "buyer_id 중복"
    assert out.shape[1] == 32, f"열 수 {out.shape[1]} ≠ 32"
    assert out.columns[0] == "buyer_id" and out.columns[-1] == "late_30d"
    assert out[NEW_COLS].notna().all().all(), "새 열에 빈칸이 있다"
    assert ((out["no_news_flag"] == 1) == (out["news_cnt_30d"] == 0)).all()
    assert out["news_sent_0_10_30d"].between(0, 10).all()
    assert (out["news_sent_min_30d"] <= out["news_sent_0_10_30d"] + 1e-9).all()
    assert out["news_cnt_30d"].sum() == len(win)
    # 실습 A의 late_30d와 buyer_features_raw(08-31)의 late_30d가 같아야 한다(같은 기준일 라벨)
    chk = out[["buyer_id", "late_30d"]].merge(raw[["buyer_id", "late_30d"]], on="buyer_id", suffixes=("", "_raw"))
    assert (chk["late_30d"] == chk["late_30d_raw"]).all(), "late_30d가 원본과 다르다"

    out.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"검사 통과: {len(out)}행 · {out.shape[1]}열 · buyer_id 중복 0 · 9월 기사 0건")
    print(f"뉴스 있는 바이어 {int((out['no_news_flag'] == 0).sum())} · 없는 바이어 {int(out['no_news_flag'].sum())} · "
          f"overdue_usd > 0: {int((out['overdue_usd'] > 0).sum())}곳, 합계 {out['overdue_usd'].sum():,.2f} USD")
    print(f"-> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
