import pandas as pd
import pytest
import requests

from akshare.fund import fund_etf_pcf


class FakeResponse:
    def __init__(self, data=None, text=""):
        self.data = data
        self.text = text

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def test_fetch_price_map_falls_back_to_sina(monkeypatch):
    requested_urls = []

    def mock_get(url, params=None, headers=None, timeout=None):
        requested_urls.append(url)
        assert timeout == 15
        if "eastmoney.com" in url:
            raise requests.ConnectionError("quote server unavailable")
        assert url.endswith("list=sz000333,sh600015")
        assert headers["Referer"] == "https://finance.sina.com.cn/"
        return FakeResponse(
            text=(
                'var hq_str_sz000333="美的集团,82.18,82.47,82.65";\n'
                'var hq_str_sh600015="华夏银行,6.23,6.23,6.23";'
            )
        )

    monkeypatch.setattr(fund_etf_pcf.requests, "get", mock_get)

    result = fund_etf_pcf._fetch_price_map(["600015", "000333"])

    assert result == {"000333": 82.65, "600015": 6.23}
    assert requested_urls[-1].startswith("https://hq.sinajs.cn/list=")


def test_fund_etf_hold_pcf_estimates_values_with_fallback_quotes(monkeypatch):
    pcf_content = b"""<?xml version="1.0" encoding="UTF-8"?>
    <PCFFile xmlns="http://ts.szse.cn/Fund">
      <TradingDay>20260924</TradingDay>
      <NAVperCU>564805.39</NAVperCU>
      <Components>
        <Component>
          <UnderlyingSecurityID>000333</UnderlyingSecurityID>
          <UnderlyingSymbol>Midea</UnderlyingSymbol>
          <ComponentShare>200.00</ComponentShare>
          <SubstituteFlag>1</SubstituteFlag>
          <CreationCashSubstitute>0.0000</CreationCashSubstitute>
        </Component>
      </Components>
    </PCFFile>"""
    monkeypatch.setattr(fund_etf_pcf, "_fetch_szse_pcf", lambda symbol: pcf_content)
    monkeypatch.setattr(
        fund_etf_pcf, "_fetch_price_map", lambda symbols: {"000333": 82.65}
    )

    result = fund_etf_pcf.fund_etf_hold_pcf(symbol="159207")

    row = result.iloc[0]
    assert row["估算价格"] == 82.65
    assert row["估算市值"] == 16530
    assert row["权重估算"] == pytest.approx(16530 / 564805.39 * 100)
    assert row["估算来源"] == "行情"
    assert pd.notna(row["权重估算"])
