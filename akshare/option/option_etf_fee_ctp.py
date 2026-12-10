#!/usr/bin/env python
# -*- coding:utf-8
"""
Date: 2026/12/10 10:50
Desc: openctp-ETF期权交易费用与收益
http://www.openctp.cn/etfoptfees.html
"""

import re

import pandas as pd
from bs4 import BeautifulSoup

from akshare.exceptions import DataParsingError
from akshare.utils import http

# 上游页面的数值列，其余列（交易所、合约代码、期权类型、日期等）保持文本
_NUMERIC_COLUMNS = [
    "标的现价",
    "行权价",
    "虚实幅度%",
    "期权价",
    "时间价值",
    "时间占比%",
    "剩余天数",
    "期权费",
    "收益%",
    "收益年化%",
    "杠杆收益%",
    "杠杆年化%",
    "保证金",
    "行权市值",
    "保证金率%",
    "开仓费用",
    "平仓费用",
    "平今费用",
    "昨收",
    "昨结",
    "成交量",
    "成交金额",
    "持仓量",
    "昨持仓量",
    "今结",
    "合约乘数",
    "最小跳动",
]


def _parse_generated_at(soup: BeautifulSoup) -> str | None:
    """
    取页面底部“Generated at 2026-12-10 10:45:22.”一行里的数据生成时间
    :param soup: 页面的解析结果
    :type soup: bs4.BeautifulSoup
    :return: 形如“2026-12-10 10:45:22”的时间戳，页面上没有这一行时为 None
    :rtype: str | None
    """
    for item in soup.find_all(name="p"):
        match = re.search(
            r"Generated at\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})",
            item.get_text(),
        )
        if match:
            # 上游用空格对齐时时间戳中间可能不止一个空格，统一成标准写法
            stamp = pd.to_datetime(match.group(1), errors="coerce")
            return None if pd.isna(stamp) else stamp.strftime("%Y-%m-%d %H:%M:%S")
    return None


def option_etf_fee_ctp() -> pd.DataFrame:
    """
    openctp-ETF期权交易费用与收益
    http://www.openctp.cn/etfoptfees.html
    :return: 沪深 ETF 期权的实时行情、时间价值、保证金、交易费用与到期收益
    :rtype: pandas.DataFrame
    """
    url = "http://www.openctp.cn/etfoptfees.html"
    r = http.get(url)
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, features="lxml")

    # 表格结构为单一 thead 加 tbody 中的逐行 td，单元格内没有嵌套标签，
    # 期权类型和虚实幅度的涨跌配色写在 style 属性上，取文本即可
    table = soup.find(name="table", attrs={"id": "fees_table"})
    if table is None:
        raise DataParsingError("openctp 页面结构变化，未找到 id 为 fees_table 的表格")
    column_list = [
        cell.get_text(strip=True)
        for cell in table.find(name="thead").find_all(name="th")
    ]
    row_list = [
        [cell.get_text(strip=True) for cell in tr.find_all(name="td")]
        for tr in table.find(name="tbody").find_all(name="tr")
    ]
    if any(len(row) != len(column_list) for row in row_list):
        raise DataParsingError(
            f"openctp 页面的列数与表头不一致，表头 {len(column_list)} 列"
        )
    missing = [name for name in _NUMERIC_COLUMNS if name not in column_list]
    if missing:
        raise DataParsingError(f"openctp 页面的表头缺少数值列：{missing}")
    temp_df = pd.DataFrame(row_list, columns=column_list)

    # 空单元格与上游的占位符统一转为缺失值，数值列再转成对应的数值类型
    temp_df = temp_df.replace({"": pd.NA, "-": pd.NA, "--": pd.NA})
    temp_df[_NUMERIC_COLUMNS] = temp_df[_NUMERIC_COLUMNS].apply(
        pd.to_numeric, errors="coerce"
    )

    # 页面底部有“Generated at 2026-12-10 10:45:22.”一行，标明这批数据的生成时间
    temp_df["更新时间"] = _parse_generated_at(soup)
    return temp_df


if __name__ == "__main__":
    option_etf_fee_ctp_df = option_etf_fee_ctp()
    print(option_etf_fee_ctp_df)
