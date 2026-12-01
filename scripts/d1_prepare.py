"""1일차: 바이어 원본 → 분석용 표 (메모리에서만 만든다. 원본 · 파일은 바꾸지 않는다).

근거: workbench/day1/outputs/d1_quality_report.md (진단) · d1_code_table.csv (결제조건 코드표)
사용: from scripts.d1_prepare import build_analysis_table  →  df = build_analysis_table()
점검: uv run python scripts/d1_prepare.py   (규칙별 처리 건수를 출력)

정리 규칙
  R1 중복      buyer_id 기준 첫 행만 남긴다(153 → 150행). B094 · B114는 첫 행이 정식 이름.
  R2 연체일    '90일' · '381 days'는 단위를 떼고 정수로. '-' · '확인중'은 0이 아니라 결측.
               dpd_status = 연체(>0) / 정상(=0) / 확인 필요(결측). is_overdue는 결측이면 NA.
  R3 결제방식  코드표 '원래 표기' → '표준 코드' 정확히 대응(못 찾으면 앞뒤 공백 제거 후 재시도).
               코드표의 '검토 필요'는 그대로 둔다. 그래도 못 찾으면 '대응 없음'.
  R4 국가      분석에는 country_code를 쓴다(country는 원천 표기 보존).
  R5 금액      'USD 10,070' · '72,360' · '49.2k' · '약 11만9천'을 숫자로. k · '약'은 *_approx=True.
  R6 통화      usd · US$ → USD, € → EUR. ¥는 국가로 판단(JPN → JPY, CHN → CNY, 그 밖은 확인 필요).
  R7 날짜      since_date 4가지 형식을 각각 읽는다. 슬래시형은 일/월로 읽고, 둘 다 ≤12면 since_date_check=True.
  R8 OECD      '-'는 '분류 대상 아님'(0 아님): oecd_crc_num은 결측, oecd_not_rated=True.
"""
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/day1/d1_buyers_raw.xlsx"
CODE_TABLE = ROOT / "workbench/day1/outputs/d1_code_table.csv"

DATE_FORMATS = [
    (r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d"),
    (r"^\d{4}\.\d{1,2}\.\d{1,2}$", "%Y.%m.%d"),
    (r"^\d{2}/\d{2}/\d{4}$", "%d/%m/%Y"),
    (r"^[A-Z][a-z]{2} \d{1,2} \d{4}$", "%b %d %Y"),
]
CURRENCY = {"USD": "USD", "US$": "USD", "EUR": "EUR", "€": "EUR", "JPY": "JPY", "CNY": "CNY"}


def parse_dpd(v):
    """R2: 연체일 → 정수 또는 결측."""
    if isinstance(v, (int, float)) and not pd.isna(v):
        return int(v)
    m = re.fullmatch(r"\s*(\d+)\s*(일|days?)?\s*", str(v), flags=re.I)
    return int(m.group(1)) if m else pd.NA  # '-', '확인중' → 결측


def parse_amount(v):
    """R5: 금액 → (숫자, 어림값 여부)."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return pd.NA, False
    if isinstance(v, (int, float)):
        return float(v), False
    s = str(v).strip()
    if s.startswith("약"):  # 한글 어림수: 11만9천 = 11×10,000 + 9×1,000
        total = sum(float(n) * {"만": 1e4, "천": 1e3}[u] for n, u in re.findall(r"([\d.]+)\s*(만|천)", s))
        return (total if total else pd.NA), True
    s = re.sub(r"^[A-Za-z$]+\s*", "", s).replace(",", "")  # 'USD ' 같은 통화 글자 · 쉼표 제거
    if s.lower().endswith("k"):
        return float(s[:-1]) * 1000, True
    return float(s), False


def parse_currency(v, country_code):
    """R6: 통화 표기 → USD · EUR · JPY · CNY (모르면 '확인 필요')."""
    s = str(v).strip()
    if s == "¥":
        return {"JPN": "JPY", "CHN": "CNY"}.get(country_code, "확인 필요")
    return CURRENCY.get(s.upper(), CURRENCY.get(s, "확인 필요"))


def parse_date(v):
    """R7: 날짜 → (Timestamp, 일/월 모호 여부)."""
    s = str(v).strip()
    for pat, fmt in DATE_FORMATS:
        if re.match(pat, s):
            ambiguous = fmt == "%d/%m/%Y" and all(int(x) <= 12 for x in s.split("/")[:2])
            return pd.to_datetime(s, format=fmt), ambiguous
    return pd.NaT, True


def load_code_map():
    ct = pd.read_csv(CODE_TABLE, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    exact = dict(zip(ct["원래 표기"], ct["표준 코드"]))
    stripped = dict(zip(ct["원래 표기"].str.strip(), ct["표준 코드"]))
    return exact, stripped


def build_analysis_table(src=SRC):
    raw = pd.read_excel(src, sheet_name="buyers", dtype=object)  # 원본 그대로(자동 변환 없음)
    df = raw.drop_duplicates("buyer_id", keep="first").reset_index(drop=True)  # R1

    # R2 연체일 · 연체 여부
    df["max_dpd_days_raw"] = df["max_dpd_days"]
    df["max_dpd_days"] = df["max_dpd_days_raw"].map(parse_dpd).astype("Int64")
    df["is_overdue"] = (df["max_dpd_days"] > 0).astype("boolean")  # 결측이면 NA 유지
    df["dpd_status"] = df["is_overdue"].map({True: "연체", False: "정상"}).fillna("확인 필요")

    # R3 결제방식 표준 코드
    exact, stripped = load_code_map()
    df["payment_code"] = [
        exact.get(v, stripped.get(str(v).strip(), "대응 없음")) for v in df["payment_terms_raw"]
    ]

    # R5 금액 · R6 통화
    for c in ["ar_balance", "overdue_amount"]:
        parsed = df[c].map(parse_amount)
        df[f"{c}_raw"] = df[c]
        df[c] = pd.to_numeric(parsed.str[0], errors="coerce")
        df[f"{c}_approx"] = parsed.str[1].astype(bool)
    df["ar_currency_raw"] = df["ar_currency"]
    df["ar_currency"] = [parse_currency(v, cc) for v, cc in zip(df["ar_currency_raw"], df["country_code"])]

    # R7 날짜
    d = df["since_date"].map(parse_date)
    df["since_date_raw"] = df["since_date"]
    df["since_date"] = pd.to_datetime(d.str[0])
    df["since_date_check"] = d.str[1].astype(bool)

    # R8 OECD 등급 · 기타 숫자 열
    df["oecd_not_rated"] = df["oecd_crc"].eq("-")
    df["oecd_crc_num"] = pd.to_numeric(df["oecd_crc"].where(~df["oecd_not_rated"]), errors="coerce").astype("Int64")
    for c in ["pay_score", "revenue_usd_fy2025", "current_ratio_fy2025",
              "debt_to_equity_fy2025", "dso_fy2025", "op_margin_fy2025"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["equity_deficit"] = df["debt_to_equity_fy2025"] < 0  # 음수 D/E = 자본잠식
    return df


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    df = build_analysis_table()
    print(f"행 {len(df)} (원본 153에서 중복 제거)")
    print("연체 상태:", df["dpd_status"].value_counts().to_dict())
    print("연체일 결측:", df.loc[df["max_dpd_days"].isna(), ["buyer_id", "max_dpd_days_raw"]].values.tolist())
    print("결제 코드:", df["payment_code"].value_counts().to_dict())
    print("통화:", df["ar_currency"].value_counts().to_dict())
    print("어림값:", df.loc[df.ar_balance_approx | df.overdue_amount_approx, "buyer_id"].tolist())
    print("ar_balance 결측:", df.loc[df.ar_balance.isna(), "buyer_id"].tolist())
    print("날짜 결측:", int(df.since_date.isna().sum()), "· 일/월 확인:", int(df.since_date_check.sum()))
