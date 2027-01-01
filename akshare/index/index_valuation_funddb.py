#!/usr/bin/env python
# -*- coding:utf-8 -*-
"""
Date: 2026/12/21 11:50
Desc: 韭圈儿（基金数据库）-指数估值-日频 PE 与 PB
https://www.funddb.cn/
"""

import re
from datetime import date, datetime

import pandas as pd

from akshare.exceptions import APIError, InvalidParameterError
from akshare.utils import http

_BASE_URL = "https://ai2.jiucaishuo.com/api/index-valuation"
_HISTORY_URL = f"{_BASE_URL}/history"
_DETAIL_URL = f"{_BASE_URL}/detail"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.funddb.cn/",
}
_ALL_SUFFIXES = (".SH", ".SZ", ".CSI", ".CNI", ".BJ")
_OUTPUT_COLUMNS = ["日期", "指数代码", "指数名称", "PE", "PB", "收盘价"]
_METRIC_COLUMNS = {"pe": "PE", "pb": "PB"}


def _to_api_date(value: str, name: str) -> date:
    """
    把 YYYYMMDD 或 YYYY-MM-DD 转成日期对象
    :param value: 日期文本
    :type value: str
    :param name: 参数名，用于报错
    :type name: str
    :return: 日期
    :rtype: date
    :raises InvalidParameterError: 日期格式不对
    """
    text = str(value).strip()
    try:
        if len(text) == 8 and text.isdigit():
            return datetime.strptime(text, "%Y%m%d").date()
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise InvalidParameterError(
            f"{name} 日期 {value!r} 格式不对，应为 YYYYMMDD 或 YYYY-MM-DD"
        ) from exc


def _response_message(response) -> str:
    """
    提取错误响应里的说明文字，响应不是 JSON 时退回截断后的文本
    :param response: HTTP 响应
    :type response: requests.Response
    :return: 错误说明
    :rtype: str
    """
    try:
        body = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:200] if text else "未知错误"
    if isinstance(body, dict):
        message = body.get("message") or body.get("msg") or body.get("error") or body
        return str(message)[:200]
    return str(body)[:200]


def _request_json(url: str, params: dict, what: str) -> dict:
    """
    请求韭圈儿接口并解析 JSON
    :param url: 接口地址
    :type url: str
    :param params: 查询参数
    :type params: dict
    :param what: 接口名称，用于报错
    :type what: str
    :return: JSON 对象
    :rtype: dict
    :raises APIError: 请求失败、返回非 JSON 或结构异常
    """
    response = http.get(url, params=params, headers=_HEADERS)
    if not response.ok:
        raise APIError(
            f"韭圈儿{what}接口请求失败：{_response_message(response)}",
            status_code=response.status_code,
        )
    try:
        body = response.json()
    except ValueError as exc:
        raise APIError(
            f"韭圈儿{what}接口返回的不是 JSON", status_code=response.status_code
        ) from exc
    if not isinstance(body, dict):
        raise APIError(
            f"韭圈儿{what}接口返回结构异常", status_code=response.status_code
        )
    return body


def _probe_code(code: str) -> str:
    """
    查询韭圈儿指数详情，返回指数名称；代码不存在时返回空字符串
    :param code: 带后缀的指数代码，如 000300.SH
    :type code: str
    :return: 指数名称，未收录时为空字符串
    :rtype: str
    """
    body = _request_json(_DETAIL_URL, {"code": code}, "指数详情")
    header = body.get("header")
    if not isinstance(header, dict):
        return ""
    name = header.get("name")
    return str(name).strip() if name else ""


def _resolve_symbol(symbol: str, preferred_suffixes: tuple) -> tuple:
    """
    把用户输入的指数代码解析为韭圈儿使用的带后缀代码与指数名称。
    裸代码按 preferred_suffixes 优先尝试各后缀，如 000922 依次尝试
    000922.SH、000922.CSI 后命中中证红利
    :param symbol: 指数代码，如 "000300"、"sh000300"、"000922.CSI"
    :type symbol: str
    :param preferred_suffixes: 裸代码优先尝试的后缀顺序
    :type preferred_suffixes: tuple
    :return: (带后缀的指数代码，指数名称)
    :rtype: tuple
    :raises InvalidParameterError: 代码为空、格式不对或上游未收录
    """
    text = str(symbol).strip().upper()
    if not text:
        raise InvalidParameterError(f"symbol 不能为空，收到 {symbol!r}")
    suffix_match = re.fullmatch(r"([0-9A-Z]+)\.(SH|SZ|CSI|CNI|BJ)", text)
    if suffix_match:
        code = f"{suffix_match.group(1)}.{suffix_match.group(2)}"
        name = _probe_code(code)
        if not name:
            raise InvalidParameterError(
                f"韭圈儿未收录指数 {symbol!r}，请检查代码与后缀"
            )
        return code, name
    prefix_match = re.fullmatch(r"(SH|SZ|CSI|CNI|BJ)([0-9A-Z]+)", text)
    if prefix_match:
        code = f"{prefix_match.group(2)}.{prefix_match.group(1)}"
        name = _probe_code(code)
        if not name:
            raise InvalidParameterError(
                f"韭圈儿未收录指数 {symbol!r}，请检查代码与前缀"
            )
        return code, name
    if not re.fullmatch(r"[0-9A-Z]+", text):
        raise InvalidParameterError(
            f"symbol 应为指数代码，如 000300，收到 {symbol!r}"
        )
    suffixes = tuple(preferred_suffixes) + tuple(
        suffix for suffix in _ALL_SUFFIXES if suffix not in preferred_suffixes
    )
    for suffix in suffixes:
        code = f"{text}{suffix}"
        name = _probe_code(code)
        if name:
            return code, name
    raise InvalidParameterError(
        f"韭圈儿未收录指数 {symbol!r}，请确认代码是否正确，"
        "也可直接传入带后缀的代码，如 000300.SH、399006.SZ、000922.CSI、980092.CNI、899050.BJ"
    )


def _fetch_metric(code: str, metric: str) -> pd.DataFrame:
    """
    取单个指标（pe 或 pb）的完整日频序列
    :param code: 带后缀的指数代码
    :type code: str
    :param metric: 指标名，pe 或 pb
    :type metric: str
    :return: 日期、指标值与指数收盘价
    :rtype: pandas.DataFrame
    :raises APIError: 返回结构异常
    """
    column = _METRIC_COLUMNS[metric]
    body = _request_json(
        _HISTORY_URL, {"code": code, "metric": metric, "years2": "10"}, "指数估值历史"
    )
    series = body.get("series")
    if not isinstance(series, list):
        raise APIError(f"韭圈儿指数估值历史接口缺少 series 字段：{code} {metric}")
    if not series:
        return pd.DataFrame(columns=["日期", column, "收盘价"])
    series_frame = pd.DataFrame(series)
    if "date" not in series_frame.columns or "value" not in series_frame.columns:
        raise APIError(f"韭圈儿指数估值历史接口缺少 date 或 value 字段：{code} {metric}")
    temp_df = series_frame[["date", "value"]].copy()
    temp_df["日期"] = pd.to_datetime(temp_df["date"], errors="coerce").dt.date
    temp_df[column] = pd.to_numeric(temp_df["value"], errors="coerce").astype("float64")
    # 同一份序列里带指数收盘价，供估值通道等价格轴展示使用
    if "close" in series_frame.columns:
        temp_df["收盘价"] = pd.to_numeric(
            series_frame["close"], errors="coerce"
        ).astype("float64")
    else:
        temp_df["收盘价"] = pd.NA
    temp_df = temp_df.loc[temp_df["日期"].notna(), ["日期", column, "收盘价"]]
    temp_df = temp_df.drop_duplicates(subset="日期", keep="last")
    return temp_df


def _to_dataframe(
    pe_df: pd.DataFrame, pb_df: pd.DataFrame, code: str, name: str, start: date, end: date
) -> pd.DataFrame:
    """
    按日期合并 PE 与 PB 序列，并按日期区间过滤
    :param pe_df: PE 序列
    :type pe_df: pandas.DataFrame
    :param pb_df: PB 序列
    :type pb_df: pandas.DataFrame
    :param code: 带后缀的指数代码
    :type code: str
    :param name: 指数名称
    :type name: str
    :param start: 开始日期
    :type start: date
    :param end: 结束日期
    :type end: date
    :return: 日频 PE、PB 与收盘价数据
    :rtype: pandas.DataFrame
    """
    merged = pd.merge(pe_df, pb_df, on="日期", how="outer", suffixes=("_pe", "_pb"))
    merged = merged.loc[
        merged["日期"].notna()
        & (merged["日期"] >= start)
        & (merged["日期"] <= end)
    ].copy()
    if merged.empty:
        return pd.DataFrame(columns=_OUTPUT_COLUMNS)
    merged["PE"] = pd.to_numeric(merged["PE"], errors="coerce").astype("float64")
    merged["PB"] = pd.to_numeric(merged["PB"], errors="coerce").astype("float64")
    close_pe = merged.get("收盘价_pe")
    close_pb = merged.get("收盘价_pb")
    if close_pe is not None and close_pb is not None:
        merged["收盘价"] = close_pe.combine_first(close_pb)
    elif close_pe is not None:
        merged["收盘价"] = close_pe
    elif close_pb is not None:
        merged["收盘价"] = close_pb
    else:
        merged["收盘价"] = pd.NA
    merged["收盘价"] = pd.to_numeric(merged["收盘价"], errors="coerce").astype("float64")
    merged["指数代码"] = code
    merged["指数名称"] = name
    merged = merged.sort_values("日期", ignore_index=True)
    return merged[_OUTPUT_COLUMNS]


def _index_valuation_funddb(
    symbol: str, start_date: str, end_date: str, preferred_suffixes: tuple
) -> pd.DataFrame:
    """
    调韭圈儿指数估值接口取日频 PE 与 PB
    :param symbol: 指数代码
    :type symbol: str
    :param start_date: 开始日期
    :type start_date: str
    :param end_date: 结束日期
    :type end_date: str
    :param preferred_suffixes: 裸代码优先尝试的后缀顺序
    :type preferred_suffixes: tuple
    :return: 日频 PE、PB 与收盘价数据
    :rtype: pandas.DataFrame
    :raises InvalidParameterError: 指数代码或日期不合法
    :raises APIError: 韭圈儿接口请求失败或返回异常
    """
    start = _to_api_date(start_date, "start_date")
    end = _to_api_date(end_date, "end_date")
    if start > end:
        raise InvalidParameterError(
            f"start_date {start} 不能晚于 end_date {end}"
        )
    code, name = _resolve_symbol(symbol, preferred_suffixes)
    pe_df = _fetch_metric(code, "pe")
    pb_df = _fetch_metric(code, "pb")
    return _to_dataframe(pe_df, pb_df, code, name, start, end)


def index_valuation_csi_funddb(
    symbol: str = "000300",
    start_date: str = "20240101",
    end_date: str = "20241231",
) -> pd.DataFrame:
    """
    韭圈儿-指数估值-中证系列指数的日频 PE 与 PB
    https://www.funddb.cn/
    :param symbol: 中证系列指数代码，如 "000300"（沪深300）、"000905"（中证500）、"000922"（中证红利）、"931643"（科创创业50）、"899050"（北证50）；可带 .SH/.CSI/.BJ 后缀或 sh/csi/bj 前缀
    :type symbol: str
    :param start_date: 开始日期，格式 YYYYMMDD 或 YYYY-MM-DD
    :type start_date: str
    :param end_date: 结束日期，格式 YYYYMMDD 或 YYYY-MM-DD
    :type end_date: str
    :return: 日期、指数代码、指数名称、PE、PB、收盘价
    :rtype: pandas.DataFrame
    :raises InvalidParameterError: 指数代码为空、上游未收录或日期不合法
    :raises APIError: 韭圈儿接口请求失败或返回异常
    """
    return _index_valuation_funddb(
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
        preferred_suffixes=(".SH", ".CSI", ".BJ"),
    )


def index_valuation_guozheng_funddb(
    symbol: str = "399006",
    start_date: str = "20240101",
    end_date: str = "20241231",
) -> pd.DataFrame:
    """
    韭圈儿-指数估值-国证系列指数的日频 PE 与 PB
    https://www.funddb.cn/
    :param symbol: 国证系列指数代码，如 "399006"（创业板指）、"980092"（自由现金流）、"980081"（价值100）、"980080"（成长100）；可带 .SZ/.CNI 后缀或 sz/cni 前缀，也兼容 .BJ 后缀/bj 前缀
    :type symbol: str
    :param start_date: 开始日期，格式 YYYYMMDD 或 YYYY-MM-DD
    :type start_date: str
    :param end_date: 结束日期，格式 YYYYMMDD 或 YYYY-MM-DD
    :type end_date: str
    :return: 日期、指数代码、指数名称、PE、PB、收盘价
    :rtype: pandas.DataFrame
    :raises InvalidParameterError: 指数代码为空、上游未收录或日期不合法
    :raises APIError: 韭圈儿接口请求失败或返回异常
    """
    return _index_valuation_funddb(
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
        preferred_suffixes=(".SZ", ".CNI"),
    )


if __name__ == "__main__":
    index_valuation_csi_funddb_df = index_valuation_csi_funddb(
        symbol="000300", start_date="20241201", end_date="20241218"
    )
    print(index_valuation_csi_funddb_df)

    index_valuation_guozheng_funddb_df = index_valuation_guozheng_funddb(
        symbol="399006", start_date="20241201", end_date="20241218"
    )
    print(index_valuation_guozheng_funddb_df)
