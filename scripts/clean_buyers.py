"""2일차: buyers 시트를 정제규칙(workbench/day2/rules/정제규칙.md 1–7칸)대로 정제한다.

실행: uv run python scripts/clean_buyers.py
입력: data/checkpoints/d2_start.xlsx (buyers · fx_at_ref) · data/checkpoints/fx_krw_daily.csv — 읽기만 한다.
결과: workbench/day2/outputs/d2_buyers_clean.csv (utf-8-sig, 150행)
      workbench/day2/outputs/dq_report.md (전·후 비교)
처리 순서: 2 숫자 변환 → 1 통화 → 7 환산 → 4 단위 의심 → 5 자본잠식 → 3 비율·결측 → 6 국가위험 → 7 환율 변화.
"""
import re
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
SRC = "data/checkpoints/d2_start.xlsx"
FX_DAILY = "data/checkpoints/fx_krw_daily.csv"
OUT = "workbench/day2/outputs/d2_buyers_clean.csv"
REPORT = "workbench/day2/outputs/dq_report.md"
ASOF = date(2026, 8, 31)

AR_COLS = ["ar_balance", "ar_current", "ar_1_30", "ar_31_60", "ar_61_90", "ar_91p"]
FIN5 = ["current_assets", "current_liabilities", "total_liabilities", "equity", "revenue"]
RATIOS = ["current_ratio", "debt_to_equity", "dso_buyer", "op_margin"]
# 규칙 1. 통화 대응표 (map_ccy 시트는 비어 있어 여기 둔다)
CCY_MAP = {"USD": "USD", "US$": "USD", "usd": "USD", "EUR": "EUR", "euro": "EUR",
           "JPY": "JPY", "yen": "JPY", "CNY": "CNY", "RMB": "CNY"}
FX_DAILY_COL = {"USD": "usd_krw", "EUR": "eur_krw", "CNY": "cny_krw", "JPY": "jpy100_krw"}
OUT_COLS = ["buyer_id", "payment_method", "ccy_clean", "amt_num", "ar_balance_usd",
            "pct_current", "pct_ar_31p", "pct_91plus", "max_dpd", "avg_days_late",
            "late_ratio", "dpd_trend", "dispute_ratio", "current_ratio", "debt_to_equity",
            "dso_buyer", "op_margin", "fin_missing", "neg_equity", "country_risk",
            "crc_unclassified", "unit_flag", "fx_chg_30d", "fx_chg_30d_lag30", "late_30d"]


def to_num(v):
    """규칙 2. 공백·콤마·통화 문자 제거, 끝이 k면 ×1,000."""
    if isinstance(v, str):
        s = v.strip()
        k = 1000 if s.lower().endswith("k") else 1
        s = re.sub(r"[^\d.\-]", "", s)
        if s == "":
            raise ValueError(f"숫자로 바꿀 수 없음: {v!r}")
        return float(s) * k
    return float(v)


def safe_div(a, b):
    """분모가 0이거나 빈칸이면 NaN."""
    return a / b.where(b != 0)


def fx_on_or_before(daily, d):
    """그날 값이 없으면 직전 관측일 값(규칙 7)."""
    row = daily[daily["date"] <= pd.Timestamp(d)].iloc[-1]
    return row


def main():
    raw = pd.read_excel(SRC, sheet_name="buyers")
    fx_ref = pd.read_excel(SRC, sheet_name="fx_at_ref")
    daily = pd.read_csv(FX_DAILY, parse_dates=["date"]).sort_values("date")
    df = raw.copy()
    notes = []

    # --- 규칙 2. 숫자 변환
    str_cells = {c: df.loc[df[c].map(lambda v: isinstance(v, str)), ["buyer_id", c]].values.tolist()
                 for c in AR_COLS}
    for c in AR_COLS:
        df[c] = df[c].map(to_num)
    # 잔액 문자열 안의 통화 문자가 currency 열과 맞는지 확인만
    for bid, v in str_cells["ar_balance"]:
        m = re.search(r"[A-Za-z]{3}", v)
        if m:
            cur = CCY_MAP.get(raw.loc[raw.buyer_id == bid, "currency"].iloc[0])
            if m.group(0).upper() != cur:
                notes.append(f"{bid}: 잔액 표기 통화 {m.group(0)} ≠ currency {cur} — 확인 필요")

    # --- 규칙 1. 통화
    unknown = sorted(set(df["currency"]) - set(CCY_MAP))
    if unknown:
        raise SystemExit(f"대응표에 없는 통화 표기: {unknown} — 확인 필요")
    df["ccy_clean"] = df["currency"].map(CCY_MAP)

    # --- 규칙 7-①. 기준일 환율로 USD 환산 계수
    ref = fx_ref[pd.to_datetime(fx_ref["ref_date"]).dt.date == ASOF].set_index("ccy")
    usd_krw = ref.loc["USD", "krw_close"]
    to_usd = {"USD": 1.0,
              "EUR": ref.loc["EUR", "krw_close"] / usd_krw,
              "CNY": ref.loc["CNY", "krw_close"] / usd_krw,
              "JPY": ref.loc["JPY100", "krw_close"] / 100 / usd_krw}
    rate = df["ccy_clean"].map(to_usd)

    # --- 규칙 4. 단위 의심 (환산 뒤 비교)
    df["amt_num"] = df["ar_balance"]
    usd_before = df["amt_num"] * rate
    df["unit_flag"] = (usd_before > df["credit_limit_usd"] * 10).astype(int)
    df.loc[df["unit_flag"] == 1, "amt_num"] = df["amt_num"] / 1000
    df["ar_balance_usd"] = df["amt_num"] * rate

    # --- 잔액 구성 비율 (분모 = 구간 합)
    bucket_sum = df[AR_COLS[1:]].sum(axis=1)
    overdue31 = df[["ar_31_60", "ar_61_90", "ar_91p"]].sum(axis=1)
    zero_bal = bucket_sum == 0
    df["pct_current"] = np.where(zero_bal, 1.0, df["ar_current"] / bucket_sum.where(~zero_bal))
    df["pct_ar_31p"] = np.where(zero_bal, 0.0, overdue31 / bucket_sum.where(~zero_bal))
    df["pct_91plus"] = np.where(zero_bal, 0.0, df["ar_91p"] / bucket_sum.where(~zero_bal))

    # --- 거래 행태
    no_inv = df["invoices_12m"] == 0
    df["avg_days_late"] = df["avg_days_late_12m"].fillna(0.0)
    df["late_ratio"] = safe_div(df["late_invoices_12m"], df["invoices_12m"]).fillna(0.0)
    df["dispute_ratio"] = safe_div(df["dispute_cnt_12m"], df["invoices_12m"]).fillna(0.0)
    trend_na = df["avg_dpd_last3m"].isna() | df["avg_dpd_prev3m"].isna()
    df["dpd_trend"] = (df["avg_dpd_last3m"] - df["avg_dpd_prev3m"]).fillna(0.0)

    # --- 규칙 3-①. 결측 플래그 (채우기 전에)
    df["fin_missing"] = df[FIN5].isna().any(axis=1).astype(int)

    # --- 규칙 5. 자본잠식
    df["neg_equity"] = (df["equity"] <= 0).astype(int)

    # --- 규칙 3-②. 비율 계산 → 비율 열의 빈칸을 중위수로
    df["current_ratio"] = safe_div(df["current_assets"], df["current_liabilities"])
    df["debt_to_equity"] = safe_div(df["total_liabilities"], df["equity"])
    df.loc[df["neg_equity"] == 1, "debt_to_equity"] = np.nan
    df["dso_buyer"] = safe_div(df["accounts_receivable"], df["revenue"]) * 365
    df["op_margin"] = safe_div(df["operating_income"], df["revenue"])
    medians, filled = {}, {}
    for c in RATIOS:
        medians[c] = df[c].median()  # 대체 전 150행 중 값이 있는 칸
        target = df[c].isna()
        if c == "debt_to_equity":
            target &= df["neg_equity"] == 0  # 규칙 3-③ 자본잠식 빈칸은 그대로
        filled[c] = int(target.sum())
        df.loc[target, c] = medians[c]

    # --- 규칙 6. 국가위험
    crc_dash = df["oecd_crc"].astype(str).str.strip() == "-"
    df["crc_unclassified"] = crc_dash.astype(int)
    df["country_risk"] = np.where(crc_dash, 0, pd.to_numeric(df["oecd_crc"], errors="coerce")).astype(int)

    # --- 규칙 7-②③. 환율 변화
    chg30 = {"USD": ref.loc["USD", "chg_30d"], "EUR": ref.loc["EUR", "chg_30d"],
             "CNY": ref.loc["CNY", "chg_30d"], "JPY": ref.loc["JPY100", "chg_30d"]}
    df["fx_chg_30d"] = df["ccy_clean"].map(chg30)
    r30 = fx_on_or_before(daily, ASOF - timedelta(days=30))
    r60 = fx_on_or_before(daily, ASOF - timedelta(days=60))
    lag30 = {k: r30[col] / r60[col] - 1 for k, col in FX_DAILY_COL.items()}
    df["fx_chg_30d_lag30"] = df["ccy_clean"].map(lag30)

    out = df[OUT_COLS]
    assert len(out) == 150 and out.columns[0] == "buyer_id" and out.columns[-1] == "late_30d"
    assert out["buyer_id"].is_unique
    out.to_csv(OUT, index=False, encoding="utf-8-sig")

    write_report(raw, out, df, str_cells, to_usd, usd_krw, ref, chg30, lag30, r30, r60,
                 medians, filled, zero_bal, no_inv, trend_na, bucket_sum, notes)
    print(f"저장: {OUT} ({out.shape[0]}행 × {out.shape[1]}열)")
    print(f"저장: {REPORT}")
    print("남은 빈칸:", {c: int(v) for c, v in out.isna().sum().items() if v})
    for n in notes:
        print("주의:", n)


def md_table(rows, header):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(lines)


def write_report(raw, out, df, str_cells, to_usd, usd_krw, ref, chg30, lag30, r30, r60,
                 medians, filled, zero_bal, no_inv, trend_na, bucket_sum, notes):
    L = ["# 데이터 품질 보고서 — buyers 정제 전·후 (2일차)", "",
         "- 입력: `data/checkpoints/d2_start.xlsx`(buyers) · 결과: `workbench/day2/outputs/d2_buyers_clean.csv`",
         "- 코드: `scripts/clean_buyers.py` · 규칙: `workbench/day2/rules/정제규칙.md` 1–7칸",
         f"- 행 수: 전 {len(raw)} → 후 {len(out)} · 열 수: 전 {raw.shape[1]} → 후 {out.shape[1]}", ""]

    L += ["## 1. 통화", md_table(
        [[k, int((raw.currency == k).sum()), v] for k, v in CCY_MAP.items()], ["원래 표기", "건수", "ccy_clean"]),
        "", f"표기 {raw.currency.nunique()}종 → {out.ccy_clean.nunique()}종: "
        + " · ".join(f"{k} {v}" for k, v in out.ccy_clean.value_counts().items()), ""]

    rows = []
    for c, cells in str_cells.items():
        for bid, v in cells:
            rows.append([c, bid, f"`{v!r}`", f"{df.loc[df.buyer_id == bid, c].iloc[0]:,.2f}"])
    L += ["## 2. 숫자 변환 (문자였던 칸)", md_table(rows, ["열", "buyer_id", "원문", "변환값"]), "",
          f"문자 칸 {len(rows)}개 → 0개. 소수점 값 B029(60,187.68 · 21,007.68)는 그대로 뒀다.", ""]

    L += ["## 3. 결측", f"- `fin_missing = 1`: {int(out.fin_missing.sum())}행 (5개 열 중 하나라도 빈칸)",
          "- 비율 열 빈칸 채우기(중위수 = 대체 전 150행 중 값이 있는 칸):", "",
          md_table([[c, filled[c] + int(out[c].isna().sum()), filled[c], f"{medians[c]:.4f}",
                     int(out[c].isna().sum())] for c in RATIOS],["열", "채우기 전 빈칸", "채운 칸", "중위수", "남은 빈칸"]), "",
          "- 남은 빈칸은 debt_to_equity의 자본잠식 행뿐이다(규칙 3-③).", ""]

    u = df[df.unit_flag == 1]
    L += ["## 4. 단위 의심", md_table(
        [[r.buyer_id, r.ccy_clean, f"{r.ar_balance:,.0f}", f"{r.amt_num:,.0f}", f"{r.ar_balance_usd:,.2f}",
          f"{r.credit_limit_usd:,}"] for r in u.itertuples()],
        ["buyer_id", "통화", "원래 잔액", "÷1,000 후", "USD", "한도(USD)"]), "",
        f"환산 뒤 비교라서 {len(u)}건만 걸렸다. 구간 합과 다른 잔액: "
        + (", ".join(f"{b} (잔액 {a:,.0f} vs 구간 합 {s:,.0f})" for b, a, s in
                     zip(df.buyer_id, df.amt_num, bucket_sum) if abs(a - s) > 0.5) or "없음"), ""]

    n = df[df.neg_equity == 1]
    L += ["## 5. 자본잠식", md_table([[r.buyer_id, f"{r.equity:,.0f}", "빈칸"] for r in n.itertuples()],
                                  ["buyer_id", "자기자본", "debt_to_equity"]), ""]

    L += ["## 6. 국가위험", f"- `-` {int(out.crc_unclassified.sum())}행 → country_risk 0 · crc_unclassified 1",
          "- 분포: " + " · ".join(f"{k}: {v}" for k, v in out.country_risk.value_counts().sort_index().items()), ""]

    L += ["## 7. 환율 (기준일 2026-08-31)", md_table(
        [[k, f"{to_usd[k]:.6f}", f"{chg30[k]:+.4f}", f"{lag30[k]:+.4f}"] for k in ["USD", "EUR", "CNY", "JPY"]],
        ["통화", "USD 환산 계수", "fx_chg_30d", "fx_chg_30d_lag30"]), "",
        f"- 환산 계수 = 통화 krw_close ÷ USD krw_close({usd_krw}) · 엔화는 100엔 값 ÷ 100",
        f"- lag30 = {r30['date'].date()} 값 ÷ {r60['date'].date()} 값 − 1 (기준일 −30일 · −60일, 없으면 직전 관측일)", ""]

    L += ["## 8. 규칙 밖 결정 — 확인 필요 (정제규칙.md에 아직 없음)", md_table([
        ["pct_current · pct_ar_31p · pct_91plus", "구간 ÷ 구간 합(ar_current~ar_91p). 31p = 31_60+61_90+91p",
         f"잔액 0인 {int(zero_bal.sum())}행은 1 · 0 · 0"],
        ["avg_days_late", "avg_days_late_12m", f"인보이스 0건 {int(no_inv.sum())}행의 빈칸 → 0"],
        ["late_ratio · dispute_ratio", "연체·분쟁 건수 ÷ invoices_12m", f"인보이스 0건 {int(no_inv.sum())}행 → 0"],
        ["dpd_trend", "avg_dpd_last3m − avg_dpd_prev3m (+면 악화)", f"한쪽이라도 빈칸인 {int(trend_na.sum())}행 → 0"],
        ["amt_num", "원통화 잔액 숫자(단위 보정 후)", "B141 `47.0k` = 47,000 (구간 합 47,030)"],
    ], ["열", "정의", "빈칸·0 처리"]), ""]
    if notes:
        L += ["## 주의"] + [f"- {x}" for x in notes] + [""]
    L += ["## 결과 열 빈칸", md_table([[c, int(v)] for c, v in out.isna().sum().items() if v] or [["없음", 0]],
                                   ["열", "빈칸"])]
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
