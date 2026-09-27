#!/usr/bin/env python
# -*- coding:utf-8 -*-
"""
Date: 2025/11/10 15:30
Desc: 新浪财经-基金行情
https://vip.stock.finance.sina.com.cn/fund_center/index.html#jjhqetf
"""

import re

import pandas as pd
import py_mini_racer
import requests

from akshare.fund.fund_etf_em import (
    _FUND_ETF_SPOT_EM_COLUMNS,
    _FUND_ETF_SPOT_EM_NUMERIC_COLUMNS,
)
from akshare.stock.cons import hk_js_decode
from akshare.utils import demjson


def fund_etf_spot_sina() -> pd.DataFrame:
    """
    新浪财经-ETF 实时行情，字段和顺序与 fund_etf_spot_em 一致
    https://vip.stock.finance.sina.com.cn/fund_center/index.html#jjhqetf
    :return: ETF 实时行情；新浪不提供的字段为 NaN
    :rtype: pandas.DataFrame
    """
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        "Market_Center.getHQNodeData"
    )
    params = {"page": 1, "num": 100, "sort": "symbol", "asc": 1, "node": "etf_hq_fund"}
    pages = []
    quotes = {}
    seen_codes = set()
    with requests.Session() as session:
        while True:
            response = session.get(url, params=params, timeout=15)
            response.raise_for_status()
            page = response.json()
            if not isinstance(page, list) or (params["page"] == 1 and not page):
                raise ValueError("新浪财经 ETF 行情列表返回的数据格式异常或为空")
            if not page:
                break
            if any(
                not isinstance(item, dict) or "code" not in item or "symbol" not in item
                for item in page
            ):
                raise ValueError("新浪财经 ETF 行情列表缺少代码字段")
            codes = {item["code"] for item in page}
            if len(codes) != len(page) or seen_codes.intersection(codes):
                raise ValueError("新浪财经 ETF 行情列表分页出现重复代码")
            seen_codes.update(codes)
            pages.extend(page)

            # 行情列表只给出时分秒；批量报价提供每只基金实际的交易日期及五档盘口。
            symbols = ",".join(item["symbol"] for item in page)
            try:
                quote_response = session.get(
                    "https://hq.sinajs.cn/list=" + symbols,
                    headers={"Referer": "https://finance.sina.com.cn/"},
                    timeout=15,
                )
                quote_response.raise_for_status()
                quote_text = quote_response.text
            except requests.RequestException:
                # 补充报价暂不可用时仍返回板块行情，缺失的日期和委比保持 NaN/NaT。
                quote_text = ""
            for symbol, value in re.findall(
                r'var hq_str_([a-z]{2}\d{6})="([^"]*)"', quote_text
            ):
                fields = value.split(",")
                if len(fields) < 32:
                    continue
                bids = pd.to_numeric(
                    [fields[i] for i in (10, 12, 14, 16, 18)], errors="coerce"
                )
                asks = pd.to_numeric(
                    [fields[i] for i in (20, 22, 24, 26, 28)], errors="coerce"
                )
                total = bids.sum() + asks.sum()
                quotes[symbol] = {
                    "数据日期": fields[30],
                    "更新时间": f"{fields[30]} {fields[31]}",
                    "委比": (bids.sum() - asks.sum()) / total * 100
                    if total
                    else float("nan"),
                }

            if len(page) < params["num"]:
                break
            params["page"] += 1

    temp_df = pd.DataFrame(pages)
    temp_df = temp_df.rename(
        columns={
            "code": "代码",
            "name": "名称",
            "trade": "最新价",
            "pricechange": "涨跌额",
            "changepercent": "涨跌幅",
            "volume": "成交量",
            "amount": "成交额",
            "open": "开盘价",
            "high": "最高价",
            "low": "最低价",
            "settlement": "昨收",
            "turnoverratio": "换手率",
            "buy": "买一",
            "sell": "卖一",
            "nmc": "流通市值",
            "mktcap": "总市值",
        }
    )
    for column in (
        "最新价",
        "涨跌额",
        "涨跌幅",
        "成交量",
        "成交额",
        "开盘价",
        "最高价",
        "最低价",
        "昨收",
        "换手率",
        "买一",
        "卖一",
        "流通市值",
        "总市值",
    ):
        temp_df[column] = pd.to_numeric(temp_df[column], errors="coerce")
    # 新浪的成交量为股、流通/总市值为万元；东财分别使用手和元。
    temp_df["成交量"] /= 100
    temp_df[["流通市值", "总市值"]] *= 10000
    temp_df["振幅"] = (temp_df["最高价"] - temp_df["最低价"]).div(
        temp_df["昨收"].where(temp_df["昨收"] > 0)
    ) * 100
    quote_df = pd.DataFrame.from_dict(
        quotes, orient="index", columns=["数据日期", "更新时间", "委比"]
    )
    temp_df = temp_df.join(quote_df, on="symbol")
    temp_df = temp_df.reindex(columns=_FUND_ETF_SPOT_EM_COLUMNS)
    for column in _FUND_ETF_SPOT_EM_NUMERIC_COLUMNS:
        temp_df[column] = pd.to_numeric(temp_df[column], errors="coerce")
    temp_df["数据日期"] = pd.to_datetime(
        temp_df["数据日期"], format="%Y-%m-%d", errors="coerce"
    )
    temp_df["更新时间"] = pd.to_datetime(
        temp_df["更新时间"], format="%Y-%m-%d %H:%M:%S", errors="coerce"
    ).dt.tz_localize("Asia/Shanghai")
    return temp_df.reset_index(drop=True)


def fund_etf_category_sina(symbol: str = "LOF基金") -> pd.DataFrame:
    """
    新浪财经-基金列表
    https://vip.stock.finance.sina.com.cn/fund_center/index.html#jjhqetf
    :param symbol: choice of {"封闭式基金", "ETF基金", "LOF基金"}
    :type symbol: str
    :return: 指定 symbol 的基金列表
    :rtype: pandas.DataFrame
    """
    fund_map = {
        "封闭式基金": "close_fund",
        "ETF基金": "etf_hq_fund",
        "LOF基金": "lof_hq_fund",
    }
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/jsonp.php/"
        "IO.XSRV2.CallbackList['da_yPT46_Ll7K6WD']/Market_Center.getHQNodeDataSimple"
    )
    params = {
        "page": "1",
        "num": "5000",
        "sort": "symbol",
        "asc": "0",
        "node": fund_map[symbol],
        "[object HTMLDivElement]": "qvvne",
    }
    r = requests.get(url, params=params)
    data_text = r.text
    data_json = demjson.decode(data_text[data_text.find("([") + 1 : -2])
    temp_df = pd.DataFrame(data_json)
    if symbol == "封闭式基金":
        temp_df.columns = [
            "代码",
            "名称",
            "最新价",
            "涨跌额",
            "涨跌幅",
            "买入",
            "卖出",
            "昨收",
            "今开",
            "最高",
            "最低",
            "成交量",
            "成交额",
            "_",
            "_",
        ]
    else:
        temp_df.columns = [
            "代码",
            "名称",
            "最新价",
            "涨跌额",
            "涨跌幅",
            "买入",
            "卖出",
            "昨收",
            "今开",
            "最高",
            "最低",
            "成交量",
            "成交额",
            "_",
            "_",
            "_",
            "_",
        ]
    temp_df = temp_df[
        [
            "代码",
            "名称",
            "最新价",
            "涨跌额",
            "涨跌幅",
            "买入",
            "卖出",
            "昨收",
            "今开",
            "最高",
            "最低",
            "成交量",
            "成交额",
        ]
    ]
    temp_df["最新价"] = pd.to_numeric(temp_df["最新价"], errors="coerce")
    temp_df["涨跌额"] = pd.to_numeric(temp_df["涨跌额"], errors="coerce")
    temp_df["涨跌幅"] = pd.to_numeric(temp_df["涨跌幅"], errors="coerce")
    temp_df["买入"] = pd.to_numeric(temp_df["买入"], errors="coerce")
    temp_df["卖出"] = pd.to_numeric(temp_df["卖出"], errors="coerce")
    temp_df["昨收"] = pd.to_numeric(temp_df["昨收"], errors="coerce")
    temp_df["今开"] = pd.to_numeric(temp_df["今开"], errors="coerce")
    temp_df["最高"] = pd.to_numeric(temp_df["最高"], errors="coerce")
    temp_df["最低"] = pd.to_numeric(temp_df["最低"], errors="coerce")
    temp_df["成交量"] = pd.to_numeric(temp_df["成交量"], errors="coerce")
    temp_df["成交额"] = pd.to_numeric(temp_df["成交额"], errors="coerce")
    return temp_df


def fund_etf_hist_sina(symbol: str = "sh510050") -> pd.DataFrame:
    """
    新浪财经-基金-ETF 基金-日行情数据
    https://finance.sina.com.cn/fund/quotes/159996/bc.shtml
    :param symbol: 基金名称，可以通过 ak.fund_etf_category_sina() 函数获取
    :type symbol: str
    :return: 日行情数据
    :rtype: pandas.DataFrame
    """
    url = (
        f"https://finance.sina.com.cn/realstock/company/{symbol}/hisdata_klc2/klc_kl.js"
    )
    r = requests.get(url)
    js_code = py_mini_racer.MiniRacer()
    js_code.eval(hk_js_decode)
    dict_list = js_code.call(
        "d", r.text.split("=")[1].split(";")[0].replace('"', "")
    )  # 执行js解密代码
    temp_df = pd.DataFrame(dict_list)
    if temp_df.empty:  # 处理获取数据为空的问题
        return pd.DataFrame()
    temp_df["date"] = pd.to_datetime(temp_df["date"], errors="coerce").dt.tz_localize(
        None
    )
    temp_df["open"] = pd.to_numeric(temp_df["open"], errors="coerce")
    temp_df["high"] = pd.to_numeric(temp_df["high"], errors="coerce")
    temp_df["low"] = pd.to_numeric(temp_df["low"], errors="coerce")
    temp_df["close"] = pd.to_numeric(temp_df["close"], errors="coerce")
    temp_df["volume"] = pd.to_numeric(temp_df["volume"], errors="coerce")

    # 转换日期列为日期类型
    temp_df["date"] = temp_df["date"].dt.date
    temp_df = temp_df.sort_values(by="date", ascending=True)
    return temp_df


def fund_etf_dividend_sina(symbol: str = "sh510050") -> pd.DataFrame:
    """
    新浪财经-基金-ETF 基金-累计分红
    https://finance.sina.com.cn/fund/quotes/510050/bc.shtml
    :param symbol: 基金名称，可以通过 ak.fund_etf_category_sina() 函数获取
    :type symbol: str
    :return: 累计分红
    :rtype: pandas.DataFrame
    """
    # 构建复权数据URL
    factor_url = f"https://finance.sina.com.cn/realstock/company/{symbol}/hfq.js"
    r = requests.get(factor_url)
    text = r.text
    if text.startswith("var"):
        json_str = text.split("=")[1].strip().rsplit("}", maxsplit=1)[0].strip()
        data = eval(json_str + "}")  # 这里使用eval而不是json.loads因为数据格式特殊

        if isinstance(data, dict) and "data" in data:
            df = pd.DataFrame(data["data"])
            # 重命名列
            df.columns = ["date", "f", "s", "u"] if len(df.columns) == 4 else df.columns
            # 移除1900-01-01的数据
            df = df[df["date"] != "1900-01-01"]
            # 转换日期
            df["date"] = pd.to_datetime(df["date"])
            # 转换数值类型
            df[["f", "s", "u"]] = df[["f", "s", "u"]].astype(float)
            # 按日期排序
            df = df.sort_values(by="date", ascending=True, ignore_index=True)
            temp_df = df[["date", "u"]].copy()
            temp_df.columns = ["日期", "累计分红"]
            temp_df["日期"] = pd.to_datetime(temp_df["日期"], errors="coerce").dt.date
            return temp_df
        else:
            return pd.DataFrame()
    else:
        return pd.DataFrame()


if __name__ == "__main__":
    fund_etf_category_sina_df = fund_etf_category_sina(symbol="封闭式基金")
    print(fund_etf_category_sina_df)

    fund_etf_category_sina_df = fund_etf_category_sina(symbol="ETF基金")
    print(fund_etf_category_sina_df)

    fund_etf_category_sina_df = fund_etf_category_sina(symbol="LOF基金")
    print(fund_etf_category_sina_df)

    fund_etf_hist_sina_df = fund_etf_hist_sina(symbol="sh510050")
    print(fund_etf_hist_sina_df)

    fund_etf_dividend_sina_df = fund_etf_dividend_sina(symbol="sh510050")
    print(fund_etf_dividend_sina_df)
