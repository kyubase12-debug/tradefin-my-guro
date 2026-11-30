"""1일차: 바이어 원본(d1_buyers_raw.xlsx) 품질 진단 — 읽기만 하고 고치지 않는다.

실행: uv run python scripts/d1_quality_check.py
결과 숫자는 workbench/day1/outputs/d1_quality_report.md 의 근거가 된다.
"""
import re
import sys

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
SRC = "data/day1/d1_buyers_raw.xlsx"
BASE_DATE = pd.Timestamp("2026-09-30")  # readme 기준일

df = pd.read_excel(SRC, sheet_name="buyers", dtype=object)  # 원본 그대로(자동 변환 없음)
print(f"# 행 {len(df)} · 열 {df.shape[1]}\n")

NUM_COLS = ["ar_balance", "max_dpd_days", "overdue_amount", "pay_score", "oecd_crc",
            "revenue_usd_fy2025", "current_ratio_fy2025", "debt_to_equity_fy2025",
            "dso_fy2025", "op_margin_fy2025"]


def is_num(v):
    return isinstance(v, (int, float)) and not pd.isna(v)


# 1) 열별 요약: 파이썬 값 유형 · 결측(NaN) · 앞뒤 공백 · 숫자 열의 글자 값
print("## 1. 열별 요약")
for c in df.columns:
    s = df[c]
    types = s.dropna().map(lambda v: type(v).__name__).value_counts().to_dict()
    na = int(s.isna().sum())
    strs = s[s.map(lambda v: isinstance(v, str))]
    ws = strs[strs != strs.str.strip()]
    line = f"- {c}: 유형 {types} · NaN {na} · 고유 {s.nunique()}"
    if len(ws):
        line += f" · 앞뒤공백 {len(ws)}건 {list(map(repr, ws.head(3)))}"
    if c in NUM_COLS and len(strs):
        line += f" · 글자값 {len(strs)}건 {strs.tolist()}"
    print(line)

# 2) 중복
print("\n## 2. 중복")
print("완전 동일 행:", int(df.duplicated().sum()))
dup = df[df.buyer_id.duplicated(keep=False)].sort_values("buyer_id")
for bid, g in dup.groupby("buyer_id"):
    diff = [c for c in df.columns if g[c].astype(str).nunique() > 1]
    print(f"- {bid}: {len(g)}행 (엑셀 행 {[i + 2 for i in g.index]}) · 다른 열 {diff}")
    for c in diff:
        print(f"    {c}: {g[c].map(repr).tolist()}")
norm = df.buyer_name.str.strip().str.lower().str.replace(r"\s+", " ", regex=True)
nd = df[norm.duplicated(keep=False) & ~df.buyer_id.duplicated(keep=False)]
print("이름만 같은 다른 ID:", nd[["buyer_id", "buyer_name"]].values.tolist())

# 3) 숫자처럼 보이는 글자(숫자 열에 들어간 str)
print("\n## 3. 숫자 열의 글자 값")
for c in NUM_COLS:
    for i, v in df[c].items():
        if isinstance(v, str):
            print(f"- {c} | {df.at[i, 'buyer_id']} | 엑셀 행 {i + 2} | {v!r} | 통화 {df.at[i, 'ar_currency']}")

# 4) 날짜 형식
print("\n## 4. since_date 형식")
PATTERNS = [
    ("YYYY-MM-DD", r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d"),
    ("YYYY.M.D", r"^\d{4}\.\d{1,2}\.\d{1,2}$", "%Y.%m.%d"),
    ("DD/MM/YYYY", r"^\d{2}/\d{2}/\d{4}$", "%d/%m/%Y"),
    ("Mon D YYYY", r"^[A-Z][a-z]{2} \d{1,2} \d{4}$", "%b %d %Y"),
]
fmt_of = {}
for i, v in df.since_date.items():
    v2 = str(v) if not isinstance(v, pd.Timestamp) else "TIMESTAMP"
    fmt_of[i] = next((n for n, p, _ in PATTERNS if re.match(p, v2)), f"기타:{v2}")
fs = pd.Series(fmt_of)
for n, p, f in PATTERNS:
    sub = df.since_date[fs == n]
    print(f"- {n}: {len(sub)}건 · 예 {sub.head(3).tolist()}")
print("- 기타:", fs[~fs.isin([n for n, _, _ in PATTERNS])].tolist())
# 슬래시형: 앞자리 둘 다 12 이하면 일/월 순서가 모호
sl = df.since_date[fs == "DD/MM/YYYY"].str.split("/")
amb = sl[sl.map(lambda x: int(x[0]) <= 12 and int(x[1]) <= 12)]
print(f"- 슬래시형 중 일·월 모호(둘 다 ≤12): {len(amb)}건 · 예 {df.since_date[amb.index].head(5).tolist()}")
print(f"- 슬래시형 중 앞자리 >12(일/월 확정): {(sl.map(lambda x: int(x[0]) > 12)).sum()}건, "
      f"뒷자리 >12(월/일 의심): {(sl.map(lambda x: int(x[1]) > 12)).sum()}건")
parsed = pd.Series(pd.NaT, index=df.index)
for n, p, f in PATTERNS:
    m = fs == n
    parsed[m] = pd.to_datetime(df.since_date[m], format=f, errors="coerce")
print(f"- 파싱 실패 {int(parsed.isna().sum())} · 범위 {parsed.min().date()} ~ {parsed.max().date()} · "
      f"기준일 이후 {int((parsed > BASE_DATE).sum())}건")

# 5) 표기 흔들림 · 논리 점검
print("\n## 5. 표기 · 논리 점검")
cc = df.groupby("country_code").country.unique()
print("국가코드별 국가명 표기:")
for k, v in cc.items():
    if len(v) > 1:
        print(f"  {k}: {list(v)}")
print("ar_currency:", df.ar_currency.value_counts().to_dict())
print("industry NaN 행:", df[df.industry.isna()][["buyer_id", "segment", "buyer_type"]].values.tolist())
print("segment×buyer_type:\n", pd.crosstab(df.segment, df.buyer_type))
print("industry×segment:\n", pd.crosstab(df.industry.fillna("(NaN)"), df.segment))
print("oecd_crc '-' 국가:", sorted(df[df.oecd_crc == "-"].country_code.unique()))
print("oecd_crc 숫자 국가별:", df[df.oecd_crc != "-"].groupby("country_code").oecd_crc.unique().map(list).to_dict())

pt = df.payment_terms_raw
print(f"payment_terms_raw 고유 {pt.nunique()} · 앞뒤공백 제거+소문자 후 {pt.str.strip().str.lower().nunique()}")
print("  전체 표기:", sorted(pt.unique(), key=str.lower))

num = lambda c: pd.to_numeric(df[c], errors="coerce")
ar, od, dpd = num("ar_balance"), num("overdue_amount"), num("max_dpd_days")
print("ar_balance 숫자 기술통계:", ar.describe().round(0).to_dict())
print("ar_balance 상위 5:", df.loc[ar.nlargest(5).index, ["buyer_id", "ar_balance", "ar_currency"]].values.tolist())
print("overdue > ar_balance:", df.loc[od > ar, ["buyer_id", "ar_balance", "overdue_amount"]].values.tolist())
print("dpd>0 인데 overdue=0:", df.loc[(dpd > 0) & (od == 0), ["buyer_id", "max_dpd_days", "overdue_amount"]].values.tolist())
print("dpd=0 인데 overdue>0:", df.loc[(dpd == 0) & (od > 0), ["buyer_id", "max_dpd_days", "overdue_amount"]].values.tolist())
print("ar_balance=0 인데 overdue>0:", df.loc[(ar == 0) & (od > 0), ["buyer_id", "overdue_amount"]].values.tolist())
print("overdue 소수:", df.loc[od.notna() & (od % 1 != 0), ["buyer_id", "overdue_amount"]].values.tolist())
ps = num("pay_score")
print("pay_score 범위:", ps.min(), ps.max(), "· 60 미만:", df.loc[ps < 60, ["buyer_id", "pay_score", "max_dpd_days"]].values.tolist())
print("pay_score NaN 수:", int(ps.isna().sum()))

# 재무: 요약문이 '미수령'인데 숫자가 있거나, 반대
fin = ["revenue_usd_fy2025", "current_ratio_fy2025", "debt_to_equity_fy2025", "dso_fy2025", "op_margin_fy2025"]
nr = df.fin_summary_text.str.contains("not received", case=False)
print("요약문 '미수령':", int(nr.sum()), "· 그중 숫자 있는 행:",
      df.loc[nr & df[fin].notna().any(axis=1), "buyer_id"].tolist())
print("재무 5열 모두 빈칸:", int(df[fin].isna().all(axis=1).sum()))
print("D/E 음수:", df.loc[num("debt_to_equity_fy2025") < 0, ["buyer_id", "debt_to_equity_fy2025"]].values.tolist())
# 요약문 매출(USD xM)과 revenue 열 비교(±0.1M 반올림 허용)
m = df.fin_summary_text.str.extract(r"USD ([\d.]+)M")[0].astype(float) * 1e6
rv = num("revenue_usd_fy2025")
bad = df.loc[m.notna() & rv.notna() & ((m - rv).abs() > 0.051e6), ["buyer_id", "fin_summary_text", "revenue_usd_fy2025"]]
print("요약문 매출 ≠ revenue 열:", bad.values.tolist())
print("요약문 매출 있는데 revenue 빈칸:", df.loc[m.notna() & rv.isna(), "buyer_id"].tolist())
for c in fin:
    print(f"{c} 범위: {num(c).min()} ~ {num(c).max()}")
