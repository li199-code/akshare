"""QVIX 接口：分时接口需兼容 Excel 错误值，日线接口的短周期缓存需按时过期。"""

from io import BytesIO

import pandas as pd
import pytest

from akshare.index import index_option_qvix

# 2026-11-25 抓到的 vix100.csv 开头几行：第一行的 Max/Min 是 "#NUM!"，
# pandas 3 因此把整列读成文本，往文本列里写数值会抛 TypeError
CSV_WITH_EXCEL_ERROR = (
    "Time,QVIX(100ETF),Pre,Max,Min\n"
    "9:30:00,#NUM!,46.97,#NUM!,#NUM!\n"
    "9:31:24,24.69,,,\n"
    "9:32:28,24.18,,,\n"
).encode("utf-8")

MIN_FUNCTIONS = [
    name
    for name in dir(index_option_qvix)
    if name.startswith("index_option_") and name.endswith("_min_qvix")
]


def test_all_min_functions_are_covered():
    # 3 个股指期权的分时接口在 1.20.70 移除（上游文件里不再有数据）
    assert len(MIN_FUNCTIONS) == 6


@pytest.mark.parametrize("name", MIN_FUNCTIONS)
def test_min_qvix_coerces_excel_error_to_nan(monkeypatch, name):
    monkeypatch.setattr(
        index_option_qvix.http,
        "get_buffer",
        lambda url, **kwargs: BytesIO(CSV_WITH_EXCEL_ERROR),
    )
    df = getattr(index_option_qvix, name)()
    assert list(df.columns) == ["time", "qvix"]
    assert pd.api.types.is_float_dtype(df["qvix"])
    assert pd.isna(df["qvix"].iloc[0])
    assert df["qvix"].iloc[1:].tolist() == [24.69, 24.18]


def test_daily_cache_refreshes_after_ttl(monkeypatch):
    cache_ttl = index_option_qvix._OPTBBS_DAILY_CACHE_TTL
    now = [cache_ttl * 10 + 1]
    close_values = iter([17.0, 17.62])
    read_count = 0

    def mock_read_csv(*args, **kwargs):
        nonlocal read_count
        read_count += 1
        close = next(close_values)
        return pd.DataFrame(
            [["2026-08-19", 16.0, 18.0, 15.0, close]],
        )

    index_option_qvix.__get_optbbs_daily_cached.cache_clear()
    monkeypatch.setattr(index_option_qvix, "monotonic", lambda: now[0])
    monkeypatch.setattr(index_option_qvix.pd, "read_csv", mock_read_csv)

    first_df = index_option_qvix.index_option_50etf_qvix()
    cached_df = index_option_qvix.index_option_50etf_qvix()

    assert read_count == 1
    assert first_df.loc[0, "close"] == 17.0
    assert cached_df.loc[0, "close"] == 17.0

    now[0] += cache_ttl
    refreshed_df = index_option_qvix.index_option_50etf_qvix()

    assert read_count == 2
    assert refreshed_df.loc[0, "close"] == 17.62

    index_option_qvix.__get_optbbs_daily_cached.cache_clear()
