import pandas as pd
import pytest
import requests

from akshare.fund import fund_etf_sina
from akshare.fund.fund_etf_em import _FUND_ETF_SPOT_EM_COLUMNS


class FakeResponse:
    def __init__(self, data=None, text=""):
        self.data = data
        self.text = text

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    def __init__(self, pages, quotes):
        self.pages = pages
        self.quotes = quotes
        self.page_requests = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def get(self, url, params=None, headers=None, timeout=None):
        assert timeout == 15
        if "getHQNodeData" in url:
            page = params["page"]
            self.page_requests.append(page)
            return FakeResponse(data=self.pages[page - 1])
        assert "hq.sinajs.cn/list=" in url
        assert headers["Referer"] == "https://finance.sina.com.cn/"
        if self.quotes is None:
            raise requests.ConnectionError("quote server unavailable")
        return FakeResponse(text=self.quotes)


def make_etf(code="510300", symbol="sh510300"):
    return {
        "code": code,
        "symbol": symbol,
        "name": "沪深300ETF",
        "trade": "4.515",
        "pricechange": -0.075,
        "changepercent": -1.634,
        "volume": 710251931,
        "amount": 3220888135,
        "open": "4.578",
        "high": "4.579",
        "low": "4.512",
        "settlement": "4.590",
        "turnoverratio": 3.2,
        "buy": "4.515",
        "sell": "4.516",
        "nmc": 123.45,
        "mktcap": 234.56,
    }


def make_quote(symbol="sh510300"):
    fields = ["0"] * 33
    fields[10:20:2] = ["100", "200", "300", "400", "500"]
    fields[20:30:2] = ["200", "200", "200", "200", "200"]
    fields[30:32] = ["2026-09-24", "15:34:59"]
    return f'var hq_str_{symbol}="{",".join(fields)}";'


def test_fund_etf_spot_sina_schema_units_and_missing_fields(monkeypatch):
    session = FakeSession([[make_etf()]], make_quote())
    monkeypatch.setattr(fund_etf_sina.requests, "Session", lambda: session)

    result = fund_etf_sina.fund_etf_spot_sina()

    assert result.columns.tolist() == _FUND_ETF_SPOT_EM_COLUMNS
    assert result.shape == (1, 37)
    row = result.iloc[0]
    assert row["代码"] == "510300"
    assert row["最新价"] == 4.515
    assert row["成交量"] == 7102519.31
    assert row["成交额"] == 3220888135
    assert row["流通市值"] == pytest.approx(1234500)
    assert row["总市值"] == pytest.approx(2345600)
    assert row["振幅"] == pytest.approx((4.579 - 4.512) / 4.590 * 100)
    assert row["委比"] == pytest.approx(20.0)
    assert row["数据日期"] == pd.Timestamp("2026-09-24")
    assert row["更新时间"] == pd.Timestamp("2026-09-24 15:34:59", tz="Asia/Shanghai")
    for column in ("IOPV实时估值", "基金折价率", "主力净流入-净额", "最新份额"):
        assert pd.isna(row[column])


def test_fund_etf_spot_sina_paginates_and_handles_missing_quotes(monkeypatch):
    first_page = [
        make_etf(f"{510000 + i:06d}", f"sh{510000 + i:06d}") for i in range(100)
    ]
    last_page = [make_etf("159915", "sz159915")]
    session = FakeSession([first_page, last_page], "")
    monkeypatch.setattr(fund_etf_sina.requests, "Session", lambda: session)

    result = fund_etf_sina.fund_etf_spot_sina()

    assert len(result) == 101
    assert session.page_requests == [1, 2]
    assert result.iloc[-1]["代码"] == "159915"
    assert result["数据日期"].isna().all()
    assert result["更新时间"].isna().all()
    assert result["委比"].isna().all()


def test_fund_etf_spot_sina_rejects_invalid_first_page(monkeypatch):
    session = FakeSession([{}], "")
    monkeypatch.setattr(fund_etf_sina.requests, "Session", lambda: session)

    with pytest.raises(ValueError, match="格式异常"):
        fund_etf_sina.fund_etf_spot_sina()


def test_fund_etf_spot_sina_keeps_prices_when_quote_service_fails(monkeypatch):
    session = FakeSession([[make_etf()]], None)
    monkeypatch.setattr(fund_etf_sina.requests, "Session", lambda: session)

    result = fund_etf_sina.fund_etf_spot_sina()

    assert result.iloc[0]["最新价"] == 4.515
    assert pd.isna(result.iloc[0]["更新时间"])


def test_fund_etf_spot_sina_rejects_repeated_page(monkeypatch):
    first_page = [
        make_etf(f"{510000 + i:06d}", f"sh{510000 + i:06d}") for i in range(100)
    ]
    session = FakeSession([first_page, first_page], "")
    monkeypatch.setattr(fund_etf_sina.requests, "Session", lambda: session)

    with pytest.raises(ValueError, match="重复代码"):
        fund_etf_sina.fund_etf_spot_sina()
