#!/usr/bin/env python
# -*- coding:utf-8 -*-
"""
Date: 2026/1/12 15:00
Desc: 国证指数
https://www.cnindex.com.cn/index.html
"""

import re
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from itertools import islice

import pandas as pd

from akshare.utils import http
from akshare.utils.params import to_bool


def index_all_cni() -> pd.DataFrame:
    """
    国证指数-最近交易日的所有指数
    https://www.cnindex.com.cn/zh_indices/sese/index.html?act_menu=1&index_type=-1
    :return: 国证指数-所有指数
    :rtype: pandas.DataFrame
    """
    url = "https://www.cnindex.com.cn/index/indexList"
    params = {
        "channelCode": "-1",
        "rows": "2000",
        "pageNum": "1",
    }
    r = http.get(url, params=params)
    data_json = r.json()
    temp_df = pd.DataFrame(data_json["data"]["rows"])
    temp_df = temp_df.rename(
        columns={
            "indexcode": "指数代码",
            "indexname": "指数简称",
            "samplesize": "样本数",
            "closeingPoint": "收盘点位",
            "percent": "涨跌幅",
            "peDynamic": "PE滚动",
            "volume": "成交量",
            "amount": "成交额",
            "totalMarketValue": "总市值",
            "freeMarketValue": "自由流通市值",
        }
    )
    temp_df = temp_df[
        [
            "指数代码",
            "指数简称",
            "样本数",
            "收盘点位",
            "涨跌幅",
            "PE滚动",
            "成交量",
            "成交额",
            "总市值",
            "自由流通市值",
        ]
    ]
    temp_df["成交量"] = temp_df["成交量"] / 100000
    temp_df["成交额"] = temp_df["成交额"] / 100000000
    temp_df["总市值"] = temp_df["总市值"] / 100000000
    temp_df["自由流通市值"] = temp_df["自由流通市值"] / 100000000
    return temp_df


def index_hist_cni(
    symbol: str = "399001", start_date: str = "20230114", end_date: str = "20240114"
) -> pd.DataFrame:
    """
    指数历史行情数据
    http://www.cnindex.com.cn/module/index-detail.html?act_menu=1&indexCode=399001
    :param symbol: 指数代码
    :type symbol: str
    :param start_date: 开始时间
    :type start_date: str
    :param end_date: 结束时间
    :type end_date: str
    :return: 指数历史行情数据
    :rtype: pandas.DataFrame
    """
    start_date = "-".join([start_date[:4], start_date[4:6], start_date[6:]])
    end_date = "-".join([end_date[:4], end_date[4:6], end_date[6:]])
    url = "http://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat"
    params = {
        "indexCode": symbol,
        "startDate": start_date,
        "endDate": end_date,
        "frequency": "day",
    }
    r = http.get(url, params=params)
    data_json = r.json()
    temp_df = pd.DataFrame(data_json["data"]["data"])
    temp_df.columns = [
        "日期",
        "_",
        "最高价",
        "开盘价",
        "最低价",
        "收盘价",
        "_",
        "涨跌幅",
        "成交额",
        "成交量",
        "_",
    ]
    temp_df = temp_df[
        [
            "日期",
            "开盘价",
            "最高价",
            "最低价",
            "收盘价",
            "涨跌幅",
            "成交量",
            "成交额",
        ]
    ]
    temp_df["涨跌幅"] = temp_df["涨跌幅"].str.replace("%", "")
    temp_df["涨跌幅"] = temp_df["涨跌幅"].astype("float")
    temp_df["涨跌幅"] = temp_df["涨跌幅"] / 100
    temp_df = temp_df.sort_values(["日期"], ignore_index=True)
    temp_df["日期"] = pd.to_datetime(temp_df["日期"], errors="coerce").dt.date
    temp_df["开盘价"] = pd.to_numeric(temp_df["开盘价"], errors="coerce")
    temp_df["最高价"] = pd.to_numeric(temp_df["最高价"], errors="coerce")
    temp_df["最低价"] = pd.to_numeric(temp_df["最低价"], errors="coerce")
    temp_df["收盘价"] = pd.to_numeric(temp_df["收盘价"], errors="coerce")
    temp_df["涨跌幅"] = pd.to_numeric(temp_df["涨跌幅"], errors="coerce")
    temp_df["成交量"] = pd.to_numeric(temp_df["成交量"], errors="coerce")
    temp_df["成交额"] = pd.to_numeric(temp_df["成交额"], errors="coerce")
    return temp_df


def _index_detail_cni_official(symbol: str) -> pd.DataFrame:
    """获取国证指数官网最新交易日样本及官网披露的权重（通常仅前十大）。"""
    import warnings

    warnings.simplefilter(action="ignore", category=UserWarning)
    url = "https://www.cnindex.com.cn/sample-detail/download"
    params = {"indexcode": symbol}
    r = http.get(url, params=params)
    temp_df = pd.read_excel(BytesIO(r.content))
    temp_df["样本代码"] = temp_df["样本代码"].astype(str).str.zfill(6)
    temp_df = temp_df.rename(
        columns={
            "权重（%）": "权重",
        }
    )
    temp_df = temp_df[["日期", "样本代码", "样本简称", "所属行业", "权重"]]
    temp_df["权重"] = pd.to_numeric(temp_df["权重"], errors="coerce")
    return temp_df


def _cni_etf_candidates(symbol: str) -> list:
    """跟踪该指数的 ETF 列表，按规模降序排列，用于估算官网未披露的样本权重。"""
    url = "https://www.cnindex.com.cn/info/fund"
    params = {"indexCode": symbol, "pageNum": "1", "rows": "100"}
    r = http.get(url, params=params)
    rows = (r.json().get("data") or {}).get("rows") or []
    candidates = []
    for row in rows:
        if str(row.get("fundType", "")).upper() != "ETF":
            continue
        try:
            scale = float(row.get("fundScale") or 0)
        except (TypeError, ValueError):
            scale = 0.0
        code = str(row.get("fundCode", "")).strip().zfill(6)
        if code:
            candidates.append((code, scale))
    candidates.sort(key=lambda item: item[1], reverse=True)
    return candidates


def _load_index_detail_estimate_sources(symbol: str) -> tuple:
    """并发拉取估算权重需要的三份慢数据：官网最新样本、历史样本、跟踪 ETF 列表。

    三者互不依赖，串行下载会把接口拖到十几秒；历史样本或 ETF 列表失败时按空值继续，
    只有官网最新样本（主数据）失败才向上抛出。
    """
    with ThreadPoolExecutor(max_workers=3) as executor:
        official_future = executor.submit(_index_detail_cni_official, symbol)
        hist_future = executor.submit(index_detail_hist_cni, symbol)
        etf_future = executor.submit(_cni_etf_candidates, symbol)
        temp_df = official_future.result()
        try:
            hist_df = hist_future.result()
        except Exception:
            hist_df = pd.DataFrame()
        try:
            candidates = etf_future.result()
        except Exception:
            candidates = []
    return temp_df, hist_df, candidates


def _cni_etf_weight_estimate(
    symbol: str,
    sample_codes: list,
    hist_df: pd.DataFrame = None,
    candidates: list = None,
) -> pd.Series:
    """按跟踪该指数的 ETF 申赎清单篮子市值估算全量样本权重。"""
    from akshare.fund.fund_etf_pcf import fund_etf_hold_pcf

    if candidates is None:
        candidates = _cni_etf_candidates(symbol)
    sample_set = set(sample_codes)

    def fetch_weight_series(etf_code: str):
        try:
            hold_df = fund_etf_hold_pcf(symbol=etf_code)
        except Exception:
            return None
        if hold_df.empty:
            return None
        hold_df["股票代码"] = hold_df["股票代码"].astype(str).str.zfill(6)
        weight_series = pd.to_numeric(
            hold_df.set_index("股票代码")["权重估算"], errors="coerce"
        )
        total = weight_series.sum()
        if not total or total <= 0:
            return None
        weight_series = weight_series / total * 100
        # 深交所 ETF 申赎清单可能只披露部分样本（如 159259 仅覆盖 75/100），
        # 阈值太高会把整只基金丢掉、导致权重全部缺失；覆盖过半即采用，缺口交给历史样本补齐。
        if len(sample_set & set(weight_series.index)) < 0.5 * len(sample_set):
            return None
        return weight_series.reindex(sample_codes)

    frames = {}
    remaining = iter(candidates)
    # 单只 ETF 的 PCF 需要串行请求交易所列表、XML 与腾讯行情，3 只串行超过 6s；
    # 按规模分批并发抓取，结果仍按规模顺序取前 3 只覆盖达标的 ETF。
    while len(frames) < 3:
        batch = list(islice(remaining, 3))
        if not batch:
            break
        with ThreadPoolExecutor(max_workers=len(batch)) as executor:
            series_list = list(
                executor.map(lambda item: fetch_weight_series(item[0]), batch)
            )
        for (etf_code, _), weight_series in zip(batch, series_list):
            if weight_series is not None:
                frames[etf_code] = weight_series
                if len(frames) >= 3:
                    break
    estimate = pd.DataFrame(frames, index=sample_codes).mean(axis=1, skipna=True)
    # 用历史样本（最近一期全量权重）补齐 ETF 篮子未覆盖的样本，并按历史样本的量纲校准，
    # 避免两段权重比例失衡；外层 index_detail_cni 还会把非前十大样本整体校准到剩余权重。
    if hist_df is None:
        try:
            hist_df = index_detail_hist_cni(symbol=symbol)
        except Exception:
            hist_df = pd.DataFrame()
    if not hist_df.empty:
        last_date = hist_df["日期"].max()
        hist_map = hist_df.loc[hist_df["日期"] == last_date].set_index("样本代码")["权重"]
        missing = [code for code in sample_codes if pd.isna(estimate.get(code))]
        present = [code for code in sample_codes if not pd.isna(estimate.get(code))]
        hist_missing = [code for code in missing if code in hist_map.index]
        if hist_missing and len(hist_missing) == len(missing):
            hist_missing_sum = float(hist_map.loc[hist_missing].sum())
            present_sum = float(estimate.loc[present].sum()) if present else 0.0
            if present_sum > 0 and hist_missing_sum < 100:
                estimate.loc[present] = estimate.loc[present] * (100 - hist_missing_sum) / present_sum
            for code in hist_missing:
                estimate.loc[code] = float(hist_map.loc[code])
    if not estimate.notna().any():
        return pd.Series(dtype="float64")
    missing = [code for code in sample_codes if pd.isna(estimate.get(code))]
    if missing:
        try:
            quote_url = "https://qt.gtimg.cn/q=" + ",".join(
                ("sz" if code[0] in "0123" else "sh") + code for code in missing
            )
            # 腾讯行情与全量指数列表互不依赖，并发请求
            with ThreadPoolExecutor(max_workers=2) as executor:
                quote_future = executor.submit(http.get, quote_url)
                index_all_future = executor.submit(index_all_cni)
                quote_resp = quote_future.result()
                index_all_df = index_all_future.result()
            quote_resp.encoding = "gbk"
            float_mv = {}
            for quote_code, payload in re.findall(
                r'v_([A-Za-z0-9_]+)="(.*?)";', quote_resp.text, re.S
            ):
                fields = payload.split("~")
                if len(fields) > 44:
                    try:
                        float_mv[quote_code[2:]] = float(fields[44])
                    except ValueError:
                        continue
            matched = index_all_df.loc[
                index_all_df["指数代码"].astype(str).str.zfill(6) == symbol
            ]
            if not matched.empty:
                total_free_mv = float(matched["自由流通市值"].iloc[0])
                if total_free_mv > 0:
                    for code in missing:
                        if code in float_mv:
                            estimate.loc[code] = float_mv[code] / total_free_mv * 100
        except Exception:
            pass
    return estimate


def index_detail_cni(symbol: str = "399001", estimate: bool = True) -> pd.DataFrame:
    """
    国证指数-样本详情-最新交易日的样本成份
    https://www.cnindex.com.cn/module/index-detail.html?act_menu=1&indexCode=399001
    官网最新样本仅公开前十大样本权重；estimate 为 True 时，其余样本权重按跟踪该指数
    的 ETF 申赎清单篮子占比估算，并校准至前十大样本以外的剩余权重。
    :param symbol: 指数代码
    :type symbol: str
    :param estimate: 是否估算补齐非前十大样本权重，支持布尔值或 "true"/"false" 文本
    :type estimate: bool
    :return: 最新交易日的样本成份
    :rtype: pandas.DataFrame
    """
    estimate = to_bool(estimate, "estimate")
    if estimate:
        # 官网最新样本、历史样本、跟踪 ETF 列表一次并发拉取，避免 3 次串行下载
        temp_df, hist_df, candidates = _load_index_detail_estimate_sources(symbol)
    else:
        temp_df = _index_detail_cni_official(symbol)
        hist_df = pd.DataFrame()
        candidates = []

    temp_df["权重来源"] = temp_df["权重"].notna().map({True: "官网", False: ""})
    if temp_df["权重"].notna().all():
        return temp_df
    if not estimate:
        temp_df.loc[temp_df["权重来源"].eq(""), "权重来源"] = "缺失"
        return temp_df
    if not hist_df.empty:
        latest_date = str(temp_df["日期"].iloc[0])
        hist_date = str(hist_df["日期"].max())
        if latest_date == hist_date:
            hist_map = hist_df.set_index("样本代码")["权重"]
            weights = temp_df["样本代码"].map(hist_map)
            temp_df["权重"] = pd.to_numeric(weights, errors="coerce")
            temp_df["权重来源"] = temp_df["权重"].notna().map(
                {True: "官网", False: "缺失"}
            )
            if temp_df["权重"].notna().all():
                return temp_df
    official_mask = temp_df["权重"].notna()
    sample_codes = temp_df["样本代码"].tolist()
    try:
        est = _cni_etf_weight_estimate(
            symbol, sample_codes, hist_df=hist_df, candidates=candidates
        )
    except Exception:
        est = pd.Series(dtype="float64")
    if est.empty or not est.notna().any():
        temp_df.loc[temp_df["权重来源"].eq(""), "权重来源"] = "缺失"
        return temp_df
    fill_mask = ~official_mask & temp_df["样本代码"].isin(est.dropna().index)
    temp_df.loc[fill_mask, "权重"] = temp_df.loc[fill_mask, "样本代码"].map(est).values
    temp_df.loc[fill_mask, "权重来源"] = "ETF估算"
    temp_df.loc[temp_df["权重来源"].eq(""), "权重来源"] = "缺失"
    if fill_mask.any():
        residual = 100 - temp_df.loc[official_mask, "权重"].sum()
        estimated_sum = temp_df.loc[fill_mask, "权重"].sum()
        if residual > 0 and estimated_sum > 0:
            temp_df.loc[fill_mask, "权重"] = (
                temp_df.loc[fill_mask, "权重"] * residual / estimated_sum
            )
    temp_df["权重"] = pd.to_numeric(temp_df["权重"], errors="coerce").round(4)
    diff = round(100 - temp_df["权重"].sum(), 4)
    if diff != 0 and fill_mask.any():
        idx = temp_df.loc[fill_mask, "权重"].idxmax()
        temp_df.loc[idx, "权重"] = round(temp_df.loc[idx, "权重"] + diff, 4)
    return temp_df


def index_detail_hist_cni(symbol: str = "399001") -> pd.DataFrame:
    """
    国证指数-样本详情-历史样本
    https://www.cnindex.com.cn/module/index-detail.html?act_menu=1&indexCode=399001
    :param symbol: 指数代码；"399001"
    :type symbol: str
    :return: 历史样本
    :rtype: pandas.DataFrame
    """
    url = "https://www.cnindex.com.cn/sample-detail/download-history"
    params = {"indexcode": symbol}
    r = http.get(url, params=params)
    temp_df = pd.read_excel(BytesIO(r.content))
    temp_df["样本代码"] = temp_df["样本代码"].astype(str).str.zfill(6)
    temp_df = temp_df.rename(
        columns={
            "总市值(亿元)": "总市值",
            "权重（%）": "权重",
        }
    )
    temp_df = temp_df[["日期", "样本代码", "样本简称", "所属行业", "总市值", "权重"]]
    temp_df["总市值"] = pd.to_numeric(temp_df["总市值"])
    temp_df["权重"] = pd.to_numeric(temp_df["权重"])
    return temp_df


if __name__ == "__main__":
    index_all_cni_df = index_all_cni()
    print(index_all_cni_df)

    index_hist_cni_df = index_hist_cni(
        symbol="399005", start_date="20230114", end_date="20260328"
    )
    print(index_hist_cni_df)

    index_detail_cni_df = index_detail_cni(symbol="399001")
    print(index_detail_cni_df)

    index_detail_hist_cni_df = index_detail_hist_cni(symbol="399101")
    print(index_detail_hist_cni_df)
