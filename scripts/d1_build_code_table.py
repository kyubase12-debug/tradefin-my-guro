"""1일차: payment_terms_raw 표기 → 표준 결제조건 코드 7종 매핑표 만들기.

실행: uv run python scripts/d1_build_code_table.py
결과: workbench/day1/outputs/d1_code_table.csv (utf-8-sig)
원본 데이터는 읽기만 한다. 규칙은 '어느 단어가 있으면 어느 코드'로 정하고,
단어만으로 정할 수 없으면 '검토 필요'로 둔다(추측하지 않음).
마지막에 데이터 사전의 기본 코드표(payment_terms_map)와 비교만 출력한다.
"""
import re
import sys

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
SRC = "data/day1/d1_buyers_raw.xlsx"
OUT = "workbench/day1/outputs/d1_code_table.csv"
REVIEW = "검토 필요"

# 영문자에 붙지 않은 약어만 잡는다(예: DAYS 안의 DA는 제외)
def abbr(a, b):
    return re.compile(rf"(?<![A-Z]){a}/?{b}(?![A-Z])")

TT, LC, DP, DA, OA = abbr("T", "T"), abbr("L", "C"), abbr("D", "P"), abbr("D", "A"), abbr("O", "A")
DAYS = re.compile(r"(\d+)\s*(DAYS?|D)\b")


def classify(raw):
    """(코드, 근거, 확신)을 돌려준다. 규칙은 위에서부터 먼저 맞는 것 하나."""
    s = re.sub(r"\s+", " ", raw.strip().upper())

    # 1) 비율(%)이 적힌 표기
    if "%" in s:
        if re.search(r"100% T/T BEFORE SHIPMENT", s):
            return "TT_ADV", "'100%' + 'before shipment' → 전액 선적 전 송금", "높음"
        if re.search(r"30% T/T ADVANCE", s) and re.search(r"70% WITHIN 30 DAYS AFTER B/L", s):
            return "TT_SPLIT_30_70", "'30% T/T advance' + '70% within 30 days after B/L' → 코드 정의와 글자 그대로 일치", "높음"
        return REVIEW, "선수 비율이 30/70이 아님(" + ", ".join(re.findall(r"\d+%", s)) + ") → 7개 코드 중 맞는 것 없음", "낮음"

    # 2) T/T + 30/70 (비율만 있고 잔금 기한은 없음)
    if TT.search(s) and re.search(r"30\s*[/:]\s*70", s):
        sep = re.search(r"30\s*([/:])\s*70", s).group(1)
        return "TT_SPLIT_30_70", f"'T/T' + '30{sep}70' → 30/70 분할 송금. 잔금 기한(30일)은 표기에 없음", "낮음"

    # 3) 선수금
    if TT.search(s) and ("IN ADVANCE" in s or "BEFORE SHIPMENT" in s):
        w = "in advance" if "IN ADVANCE" in s else "before shipment"
        return "TT_ADV", f"'T/T' + '{w}' → 선적 전 송금", "높음"

    # 4) 신용장
    if LC.search(s) or "신용장" in raw:
        word = LC.search(s).group(0) if LC.search(s) else "신용장"
        if "SIGHT" in s or "일람불" in raw:
            w = "at sight" if "SIGHT" in s else "일람불"
            return "LC_SIGHT", f"'{word}' + '{w}' → 일람불 신용장", "높음"
        if "USANCE" in s:
            return "LC_USANCE", f"'usance' + '{word}' → 기한부 신용장", "높음"
        if DAYS.search(s):
            return "LC_USANCE", f"'{word}' + '{DAYS.search(s).group(0).lower()}' → 기한 있는 신용장으로 봄. 'usance' 단어는 없음", "낮음"
        return REVIEW, f"'{word}'만 있고 일람불/기한부 구분 단어 없음", "낮음"

    # 5) 추심
    if DP.search(s) or "DOCUMENTS AGAINST PAYMENT" in s:
        return "DP", f"'{DP.search(s).group(0) if DP.search(s) else 'Documents against payment'}' → 지급인도조건", "높음"
    if DA.search(s) or "DOCUMENTS AGAINST ACCEPTANCE" in s:
        w = DA.search(s).group(0) if DA.search(s) else "Documents against acceptance"
        return "DA", f"'{w}' → 인수인도조건", "높음"

    # 6) 사후송금
    if OA.search(s):
        return "OA", f"'{OA.search(s).group(0)}' → 오픈어카운트(사후송금)", "높음"
    if re.search(r"OPEN (ACCOUNT|ACCT)", s):
        return "OA", f"'{re.search(r'OPEN (ACCOUNT|ACCT)', s).group(0).lower()}' → 오픈어카운트(사후송금)", "높음"
    if re.match(r"NET \d+", s):
        return "OA", f"'{re.match(r'NET \d+', s).group(0).title()}' → 청구 후 N일 지급 = 사후송금", "높음"
    if TT.search(s) and "AFTER B/L" in s:
        return "OA", "'T/T' + 'after B/L' → 선적 후 송금 = 사후송금", "높음"
    if TT.search(s) and DAYS.search(s):
        return "OA", (f"'T/T' + '{DAYS.search(s).group(0).lower()}' → 사전 정의('T/T + 일수 표기는 사후송금')에 따름. "
                      "'after B/L' 같은 기준 단어는 없음"), "낮음"

    # 7) T/T만 있고 시점 단어가 없음
    if TT.search(s):
        return REVIEW, "'T/T'(송금)만 있고 선적 전/후 시점 단어 없음 → 선수금인지 사후송금인지 알 수 없음", "낮음"

    return REVIEW, "규칙에 맞는 단어 없음", "낮음"


df = pd.read_excel(SRC, sheet_name="buyers", dtype=object)
raws = sorted(df.payment_terms_raw.dropna().unique(), key=lambda x: (x.strip().upper(), x))
table = pd.DataFrame([(r, *classify(r)) for r in raws], columns=["원래 표기", "표준 코드", "판단 근거", "확신"])
table.to_csv(OUT, index=False, encoding="utf-8-sig")

print(f"표기 {len(table)}종 → {OUT}")
print(table.groupby(["표준 코드", "확신"]).size().to_string())

# 데이터 사전 기본 코드표와 비교(조회 키 = TRIM · UPPER)
ref = pd.read_excel("data/data_dictionary.xlsx", sheet_name="payment_terms_map", header=2, dtype=object)
ref_map = dict(zip(ref["raw_upper"].str.strip(), ref["payment_method"]))
table["key"] = table["원래 표기"].str.strip().str.upper()
table["사전 코드"] = table["key"].map(ref_map)
print("\n사전 코드표에 없는 표기:", table.loc[table["사전 코드"].isna(), "원래 표기"].map(repr).tolist())
diff = table[table["사전 코드"].notna() & (table["사전 코드"] != table["표준 코드"])]
print("사전과 다른 판단:\n", diff[["원래 표기", "표준 코드", "사전 코드"]].to_string(index=False))
