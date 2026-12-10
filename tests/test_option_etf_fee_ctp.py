#!/usr/bin/env python
# -*- coding:utf-8
"""
Date: 2026/12/10 10:50
Desc: openctp-ETF期权交易费用与收益的解析测试，用离线页面，不联网
"""

from types import SimpleNamespace

import pytest

import akshare.option.option_etf_fee_ctp as ctp_fee
from akshare.exceptions import DataParsingError

# 2026-12-10 抓到的表头，列顺序即页面顺序
HEADERS = [
    "交易所",
    "合约代码",
    "合约名称",
    "标的合约",
    "标的现价",
    "期权类型",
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
    "到期日",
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
    "交割年月",
    "品种代码",
    "品种名称",
]

# 两行真实数据：深市的认沽与沪市的认沽，前者合约乘数为 10000，后者为 10179
ROWS = [
    [
        "SZSE",
        "90008542",
        "深证100ETF沽12月2450",
        "159901",
        "2.733",
        "认沽",
        "2.45",
        "-10.4",
        "0.0029",
        "0.0029",
        "100.0",
        "13",
        "29",
        "0.11",
        "2.77",
        "1.66",
        "43.35",
        "1744",
        "24500",
        "2026-12-23",
        "12.0",
        "0.0",
        "1.68",
        "1.68",
        "0.0069",
        "0.007",
        "1009",
        "46168",
        "3085",
        "3259",
        "0",
        "10000",
        "0.0001",
        "2026-12",
        "ETF_O",
        "深市ETF",
    ],
    [
        "SSE",
        "10012640",
        "50ETF沽12月2603A",
        "510050",
        "2.898",
        "认沽",
        "2.603",
        "-10.2",
        "0.0003",
        "0.0003",
        "100.0",
        "13",
        "3.05",
        "0.01",
        "0.27",
        "0.16",
        "4.29",
        "1858",
        "26495.94",
        "2026-12-23",
        "12.0",
        "0.0",
        "1.68",
        "1.68",
        "0.0005",
        "0.0005",
        "310",
        "1010.77",
        "20140",
        "0",
        "0",
        "10179",
        "0.0001",
        "2026-12",
        "ETF_O",
        "沪市ETF",
    ],
]

# 期权类型与虚实幅度两列带着涨跌配色，解析时只取文本
STYLES = {5: "background-color:RGB(47, 131, 205); color: white;"}


def _build_html(rows: list, generated_at: str = "2026-12-10 12:15:33") -> str:
    """
    按页面的真实结构拼出页面：h2 标题带日期，表格 id 为 fees_table，
    表格下方是“Generated at ...”一行

    :param rows: 每行一个字符串列表
    :param generated_at: 页面底部的时间戳，传空字符串表示页面上没有这一行
    :return: 页面 HTML
    :rtype: str
    """
    head = "<tr>" + "".join(f"<th>{name}</th>" for name in HEADERS) + "</tr>"
    body = "".join(
        "<tr>"
        + "".join(
            f'<td style="{STYLES[i]}">{cell}</td>'
            if i in STYLES
            else f"<td>{cell}</td>"
            for i, cell in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    stamp = f"<p>Generated at {generated_at}.</p>" if generated_at else ""
    return (
        "<html><body>"
        '<h2 style="text-align: center">ETF期权交易费用与收益 - 20261210</h2>'
        f'<table id="fees_table"><thead>{head}</thead><tbody>{body}</tbody></table>'
        f"<br/>{stamp}"
        "<p>注：此页面数据由程序定时从合作经纪商实盘系统中同步，仅供参考。</p>"
        "</body></html>"
    )


def test_option_etf_fee_ctp(monkeypatch):
    monkeypatch.setattr(
        ctp_fee.http,
        "get",
        lambda url, **kwargs: SimpleNamespace(text=_build_html(ROWS)),
    )
    df = ctp_fee.option_etf_fee_ctp()

    assert list(df.columns) == HEADERS + ["更新时间"]
    # 带配色的单元格只保留文本，代码列是文本而不是整数
    assert df["期权类型"].tolist() == ["认沽", "认沽"]
    assert df["合约代码"].tolist() == ["90008542", "10012640"]
    assert df["合约名称"].tolist() == ["深证100ETF沽12月2450", "50ETF沽12月2603A"]
    # 数值列转成数值类型，日期列保持文本
    assert df["剩余天数"].tolist() == [13, 13]
    assert df["虚实幅度%"].tolist() == [-10.4, -10.2]
    assert df["合约乘数"].tolist() == [10000, 10179]
    assert df["到期日"].tolist() == ["2026-12-23", "2026-12-23"]
    # 页面底部的生成时间写进每一行
    assert df["更新时间"].tolist() == ["2026-12-10 12:15:33", "2026-12-10 12:15:33"]


def test_option_etf_fee_ctp_generated_at_spacing(monkeypatch):
    """时间戳中间被空格对齐时不带出多余的空格"""
    monkeypatch.setattr(
        ctp_fee.http,
        "get",
        lambda url, **kwargs: SimpleNamespace(
            text=_build_html(ROWS, generated_at="2026-12-10  09:31:07")
        ),
    )
    df = ctp_fee.option_etf_fee_ctp()
    assert df["更新时间"].unique().tolist() == ["2026-12-10 09:31:07"]


def test_option_etf_fee_ctp_without_generated_at(monkeypatch):
    """页面上没有生成时间时该列为空，不影响表格解析"""
    monkeypatch.setattr(
        ctp_fee.http,
        "get",
        lambda url, **kwargs: SimpleNamespace(text=_build_html(ROWS, generated_at="")),
    )
    df = ctp_fee.option_etf_fee_ctp()
    assert df["更新时间"].isna().all()
    assert df["合约代码"].tolist() == ["90008542", "10012640"]


def test_option_etf_fee_ctp_column_mismatch(monkeypatch):
    """页面列数少于表头时直接报错，不返回错列的表"""
    monkeypatch.setattr(
        ctp_fee.http,
        "get",
        lambda url, **kwargs: SimpleNamespace(text=_build_html([ROWS[0][:20]])),
    )
    with pytest.raises(DataParsingError, match="列数与表头不一致"):
        ctp_fee.option_etf_fee_ctp()
