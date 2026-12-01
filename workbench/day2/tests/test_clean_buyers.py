"""2일차: 정제 결과(d2_buyers_clean.csv) 검증.

실행: uv run python scripts/clean_buyers.py  →  uv run pytest workbench/day2/tests -q
"""
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
CLEAN = ROOT / "workbench/day2/outputs/d2_buyers_clean.csv"


@pytest.fixture(scope="module")
def df():
    assert CLEAN.exists(), f"{CLEAN} 없음 — 먼저 scripts/clean_buyers.py 실행"
    return pd.read_csv(CLEAN, encoding="utf-8-sig")


def test_row_count(df):
    assert len(df) == 150


def test_buyer_id_unique(df):
    assert df["buyer_id"].notna().all()
    assert df["buyer_id"].is_unique
    assert df.columns[0] == "buyer_id"


def test_currency_four_kinds(df):
    assert set(df["ccy_clean"]) == {"USD", "EUR", "JPY", "CNY"}


@pytest.mark.parametrize("col", ["amt_num", "ar_balance_usd"])
def test_amount_non_negative(df, col):
    assert df[col].notna().all(), f"{col}에 빈칸"
    bad = df.loc[df[col] < 0, "buyer_id"].tolist()
    assert not bad, f"{col} < 0: {bad}"


def test_b072_unit_flag(df):
    row = df.loc[df["buyer_id"] == "B072"].iloc[0]
    assert row["unit_flag"] == 1
    assert row["amt_num"] == pytest.approx(8320)  # 8,320,000 ÷ 1,000 = 구간 합
    # 단위 플래그는 B072 한 건만
    assert df.loc[df["unit_flag"] == 1, "buyer_id"].tolist() == ["B072"]
