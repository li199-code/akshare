#!/usr/bin/env python
# -*- coding:utf-8 -*-
"""
Date: 2026/12/21
Desc: 韭圈儿指数日频 PE、PB 接口的离线测试

不联网：打桩 akshare.utils.http.get，检验代码解析、请求参数、返回表结构、日期过滤与错误处理。
"""

import pandas as pd
import pytest

from akshare.exceptions import APIError, InvalidParameterError
from akshare.index import index_valuation_funddb as module
from akshare.index.index_valuation_funddb import (
    index_valuation_csi_funddb,
    index_valuation_guozheng_funddb,
)

SERIES_PE = [
    {"date": "2026-12-17", "value": 13.2123, "close": 4000.0},
    {"date": "2026-12-18", "value": 13.2474, "close": 4010.0},
]
SERIES_PB = [
    {"date": "2026-12-17", "value": 1.3580, "close": 4000.0},
    {"date": "2026-12-18", "value": 1.3626, "close": 4010.0},
]
NAMES = {
    "000300.SH": "沪深300",
    "000922.CSI": "中证红利",
    "399006.SZ": "创业板指",
    "980092.CNI": "自由现金流",
    "931643.CSI": "科创创业50",
    "000016.SH": "上证50",
    "899050.BJ": "北证50",
}


class _Response:
    def __init__(self, body, ok=True, status_code=200):
        self._body = body
        self.ok = ok
        self.status_code = status_code
        self.text = body if isinstance(body, str) else ""

    def json(self):
        if isinstance(self._body, str):
            raise ValueError("not json")
        return self._body


def _install_get(
    monkeypatch,
    calls,
    names=None,
    pe=None,
    pb=None,
    history=None,
):
    names = NAMES if names is None else names
    pe_series = SERIES_PE if pe is None else pe
    pb_series = SERIES_PB if pb is None else pb

    def fake_get(url, params=None, headers=None, **kwargs):
        calls.append({"url": url, "params": params, "headers": headers, **kwargs})
        if url == module._DETAIL_URL:
            return _Response({"header": {"name": names.get(params["code"], "")}})
        if url == module._HISTORY_URL:
            if history is not None:
                return history(params)
            metric = params["metric"]
            return _Response(
                {
                    "code": params["code"],
                    "metric": metric,
                    "series": pe_series if metric == "pe" else pb_series,
                }
            )
        return _Response({"message": "not found"}, ok=False, status_code=404)

    monkeypatch.setattr(module.http, "get", fake_get)


def test_csi_bare_code_resolves_sh_and_merges_pe_pb(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_csi_funddb(
        symbol="000300", start_date="20261217", end_date="2026-12-18"
    )

    assert [call["url"] for call in calls] == [
        module._DETAIL_URL,
        module._HISTORY_URL,
        module._HISTORY_URL,
    ]
    assert calls[0]["params"] == {"code": "000300.SH"}
    assert calls[1]["params"] == {
        "code": "000300.SH",
        "metric": "pe",
        "years2": "10",
    }
    assert calls[2]["params"] == {
        "code": "000300.SH",
        "metric": "pb",
        "years2": "10",
    }
    assert calls[0]["headers"]["Referer"] == "https://www.funddb.cn/"
    assert df.columns.tolist() == ["日期", "指数代码", "指数名称", "PE", "PB", "收盘价"]
    assert df["日期"].tolist() == [
        pd.Timestamp("2026-12-17").date(),
        pd.Timestamp("2026-12-18").date(),
    ]
    assert df["指数代码"].tolist() == ["000300.SH", "000300.SH"]
    assert df["指数名称"].tolist() == ["沪深300", "沪深300"]
    assert df["PE"].tolist() == pytest.approx([13.2123, 13.2474])
    assert df["PB"].tolist() == pytest.approx([1.3580, 1.3626])
    assert df["收盘价"].tolist() == pytest.approx([4000.0, 4010.0])
    assert str(df["PE"].dtype) == "float64"
    assert str(df["PB"].dtype) == "float64"
    assert str(df["收盘价"].dtype) == "float64"


def test_csi_bare_code_falls_back_from_sh_to_csi(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_csi_funddb(
        symbol="000922", start_date="20261217", end_date="20261218"
    )
    assert [call["params"]["code"] for call in calls[:2]] == [
        "000922.SH",
        "000922.CSI",
    ]
    assert calls[2]["params"]["code"] == "000922.CSI"
    assert df["指数代码"].tolist() == ["000922.CSI", "000922.CSI"]
    assert df["指数名称"].tolist() == ["中证红利", "中证红利"]


def test_csi_bare_code_resolves_bj_for_bse_index(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_csi_funddb(
        symbol="899050", start_date="20261217", end_date="20261218"
    )
    assert [call["params"]["code"] for call in calls[:4]] == [
        "899050.SH",
        "899050.CSI",
        "899050.BJ",
        "899050.BJ",
    ]
    assert df["指数代码"].tolist() == ["899050.BJ", "899050.BJ"]
    assert df["指数名称"].tolist() == ["北证50", "北证50"]


def test_guozheng_bare_code_resolves_sz_and_cni(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_guozheng_funddb(
        symbol="399006", start_date="20261217", end_date="20261218"
    )
    assert calls[0]["params"] == {"code": "399006.SZ"}
    assert df["指数代码"].tolist() == ["399006.SZ", "399006.SZ"]

    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_guozheng_funddb(
        symbol="980092", start_date="20261217", end_date="20261218"
    )
    assert [call["params"]["code"] for call in calls[:2]] == [
        "980092.SZ",
        "980092.CNI",
    ]
    assert df["指数代码"].tolist() == ["980092.CNI", "980092.CNI"]
    assert df["指数名称"].tolist() == ["自由现金流", "自由现金流"]


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("000922.CSI", "000922.CSI"),
        ("sh000016", "000016.SH"),
        ("CSI931643", "931643.CSI"),
        ("980092.cni", "980092.CNI"),
        ("899050.BJ", "899050.BJ"),
        ("bj899050", "899050.BJ"),
    ],
)
def test_explicit_suffix_or_prefix_is_normalized(monkeypatch, symbol, expected):
    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_guozheng_funddb(
        symbol=symbol, start_date="20261217", end_date="20261218"
    )
    assert calls[0]["params"] == {"code": expected}
    assert len(calls) == 3
    assert df["指数代码"].tolist() == [expected, expected]


@pytest.mark.parametrize("symbol", ["", "  ", "沪深300", "000300..SH"])
def test_invalid_symbol_is_rejected_before_http(monkeypatch, symbol):
    calls = []
    _install_get(monkeypatch, calls)
    with pytest.raises(InvalidParameterError):
        index_valuation_csi_funddb(
            symbol=symbol, start_date="20261217", end_date="20261218"
        )
    assert calls == []


def test_unknown_code_raises_invalid_parameter_error(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls, names={})
    with pytest.raises(InvalidParameterError, match="未收录"):
        index_valuation_guozheng_funddb(
            symbol="999999", start_date="20261217", end_date="20261218"
        )
    # 裸代码依次尝试五个后缀，未命中时不请求历史序列
    assert [call["params"]["code"] for call in calls] == [
        "999999.SZ",
        "999999.CNI",
        "999999.SH",
        "999999.CSI",
        "999999.BJ",
    ]
    assert all(call["url"] == module._DETAIL_URL for call in calls)


def test_unknown_explicit_suffix_raises_invalid_parameter_error(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls, names={})
    with pytest.raises(InvalidParameterError, match="未收录"):
        index_valuation_csi_funddb(
            symbol="000300.CSI", start_date="20261217", end_date="20261218"
        )
    assert len(calls) == 1
    assert calls[0]["url"] == module._DETAIL_URL


@pytest.mark.parametrize("start_date", ["2024121", "2024/12/17", "20241301", "abc"])
def test_invalid_date_is_rejected_before_http(monkeypatch, start_date):
    calls = []
    _install_get(monkeypatch, calls)
    with pytest.raises(InvalidParameterError):
        index_valuation_csi_funddb(
            symbol="000300", start_date=start_date, end_date="20261218"
        )
    assert calls == []


def test_reversed_date_range_is_rejected_before_http(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls)
    with pytest.raises(InvalidParameterError):
        index_valuation_csi_funddb(
            symbol="000300", start_date="20261218", end_date="20261217"
        )
    assert calls == []


def test_outer_join_keeps_rows_missing_one_metric(monkeypatch):
    calls = []
    pe = [
        {"date": "2026-12-16", "value": 13.10},
        {"date": "2026-12-17", "value": 13.21},
        {"date": "2026-12-18", "value": 13.25},
    ]
    pb = [{"date": "2026-12-17", "value": 1.35}]
    _install_get(monkeypatch, calls, pe=pe, pb=pb)
    df = index_valuation_csi_funddb(
        symbol="000300", start_date="20261217", end_date="20261218"
    )
    assert df["日期"].tolist() == [
        pd.Timestamp("2026-12-17").date(),
        pd.Timestamp("2026-12-18").date(),
    ]
    assert df["PE"].tolist() == pytest.approx([13.21, 13.25])
    assert df["PB"].iloc[0] == pytest.approx(1.35)
    assert pd.isna(df["PB"].iloc[1])
    assert str(df["PB"].dtype) == "float64"


def test_output_is_sorted_and_duplicated_dates_keep_last(monkeypatch):
    calls = []
    pe = [
        {"date": "2026-12-18", "value": 13.25},
        {"date": "2026-12-17", "value": 13.00},
        {"date": "2026-12-17", "value": 13.21},
        {"date": None, "value": 99.0},
        {"date": "2026-12-16", "value": None},
    ]
    pb = [
        {"date": "2026-12-18", "value": 1.36},
        {"date": "2026-12-17", "value": 1.35},
    ]
    _install_get(monkeypatch, calls, pe=pe, pb=pb)
    df = index_valuation_csi_funddb(
        symbol="000300", start_date="20261216", end_date="20261218"
    )
    assert df["日期"].tolist() == [
        pd.Timestamp("2026-12-16").date(),
        pd.Timestamp("2026-12-17").date(),
        pd.Timestamp("2026-12-18").date(),
    ]
    assert pd.isna(df["PE"].iloc[0])
    assert df["PE"].iloc[1] == pytest.approx(13.21)
    assert df["PB"].iloc[1] == pytest.approx(1.35)


def test_empty_series_returns_empty_frame_with_columns(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls, pe=[], pb=[])
    df = index_valuation_csi_funddb(
        symbol="000300", start_date="20261217", end_date="20261218"
    )
    assert df.empty
    assert df.columns.tolist() == ["日期", "指数代码", "指数名称", "PE", "PB", "收盘价"]


def test_range_with_no_intersecting_dates_returns_empty_frame(monkeypatch):
    calls = []
    _install_get(monkeypatch, calls)
    df = index_valuation_guozheng_funddb(
        symbol="399006", start_date="20250101", end_date="20250131"
    )
    assert df.empty
    assert df.columns.tolist() == ["日期", "指数代码", "指数名称", "PE", "PB", "收盘价"]


def test_upstream_http_error_raises_api_error(monkeypatch):
    calls = []
    _install_get(
        monkeypatch,
        calls,
        history=lambda params: _Response(
            {"message": "too many requests"}, ok=False, status_code=429
        ),
    )
    with pytest.raises(APIError, match="too many requests"):
        index_valuation_csi_funddb(
            symbol="000300", start_date="20261217", end_date="20261218"
        )


def test_http_error_with_plain_text_body_raises_api_error(monkeypatch):
    calls = []
    _install_get(
        monkeypatch,
        calls,
        history=lambda params: _Response("service unavailable", ok=False, status_code=503),
    )
    with pytest.raises(APIError, match="service unavailable"):
        index_valuation_csi_funddb(
            symbol="000300", start_date="20261217", end_date="20261218"
        )


def test_non_json_response_raises_api_error(monkeypatch):
    calls = []
    _install_get(
        monkeypatch,
        calls,
        history=lambda params: _Response("<html>gateway</html>"),
    )
    with pytest.raises(APIError, match="JSON"):
        index_valuation_csi_funddb(
            symbol="000300", start_date="20261217", end_date="20261218"
        )


@pytest.mark.parametrize(
    "body",
    [
        ["not", "a", "dict"],
        {"code": "000300.SH", "metric": "pe"},
        {"code": "000300.SH", "series": [{"date": "2026-12-18"}]},
        {"code": "000300.SH", "series": [{"value": 1.0}]},
    ],
)
def test_abnormal_history_payload_raises_api_error(monkeypatch, body):
    calls = []
    _install_get(
        monkeypatch, calls, history=lambda params: _Response(body)
    )
    with pytest.raises(APIError):
        index_valuation_csi_funddb(
            symbol="000300", start_date="20261217", end_date="20261218"
        )
