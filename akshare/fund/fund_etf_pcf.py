#!/usr/bin/env python
# -*- coding:utf-8 -*-
"""
Date: 2026/10/29
Desc: 沪深交易所 ETF 申购赎回清单与证券篮子市值占比
https://www.sse.com.cn/disclosure/fund/etflist/
https://www.szse.cn/disclosure/fund/currency/index.html
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from xml.etree import ElementTree

import pandas as pd

from akshare.exceptions import DataParsingError, InvalidParameterError
from akshare.utils import http


def _parse_pcf(content: bytes, symbol: str, szse: bool) -> pd.DataFrame:
    """统一沪深 XML 字段，并保留证券代码的前导零。"""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("gb18030")
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as err:
        raise DataParsingError("申购赎回清单应为 XML 文件") from err
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    if root.findtext("SecurityID" if szse else "FundInstrumentID") != symbol:
        raise DataParsingError("申购赎回清单基金代码与请求代码不符")
    fields = {
        "证券代码": "UnderlyingSecurityID" if szse else "InstrumentID",
        "证券简称": "UnderlyingSymbol" if szse else "InstrumentName",
        "市场代码": "UnderlyingSecurityIDSource" if szse else "UnderlyingSecurityID",
        "证券数量": "ComponentShare" if szse else "Quantity",
        "现金替代标志": "SubstituteFlag" if szse else "SubstitutionFlag",
        "申购溢价比例": "PremiumRatio" if szse else "CreationPremiumRate",
        "赎回折价比例": "DiscountRatio" if szse else "RedemptionDiscountRate",
        "申购替代金额": "CreationCashSubstitute" if szse else "SubstitutionCashAmount",
        "赎回替代金额": "RedemptionCashSubstitute"
        if szse
        else "SubstitutionCashAmount",
    }
    path = "./Components/Component" if szse else "./ComponentList/Component"
    temp_df = pd.DataFrame(
        [
            {key: row.findtext(tag, "").strip() for key, tag in fields.items()}
            for row in root.findall(path)
        ],
        columns=list(fields),
    )
    if temp_df.empty or temp_df["证券代码"].eq("").any():
        raise DataParsingError("申购赎回清单证券明细缺失")
    for column in [
        "证券数量",
        "申购溢价比例",
        "赎回折价比例",
        "申购替代金额",
        "赎回替代金额",
    ]:
        temp_df[column] = pd.to_numeric(temp_df[column], errors="coerce").astype(float)
    if (
        temp_df["证券数量"].isna()
        | temp_df["证券数量"].lt(0)
        | temp_df["证券数量"].eq(float("inf"))
    ).any():
        raise DataParsingError("证券数量应为非负数")
    metadata = {
        "基金代码": symbol,
        "申赎单位": root.findtext("CreationRedemptionUnit"),
        "申赎单位净值": root.findtext("NAVperCU"),
        "现金差额": root.findtext("CashComponent" if szse else "PreCashComponent"),
        "预估现金差额": root.findtext(
            "EstimateCashComponent" if szse else "EstimatedCashComponent"
        ),
    }
    for key, value in reversed(list(metadata.items())):
        temp_df.insert(
            0,
            key,
            # 统一为浮点数：沪市清单写作 900000，深市写作 1000000.00，否则两市类型不一致
            value
            if key == "基金代码"
            else float(pd.to_numeric(value, errors="coerce")),
        )
    trading_day = pd.to_datetime(
        root.findtext("TradingDay", ""), format="%Y%m%d", errors="coerce"
    )
    if pd.isna(trading_day):
        raise DataParsingError("申购赎回清单交易日期缺失或格式错误")
    temp_df.insert(1, "交易日期", trading_day.date())
    temp_df["申赎现金"] = szse & temp_df["证券代码"].eq("159900")
    return temp_df


def fund_etf_pcf(symbol: str = "510300") -> pd.DataFrame:
    """
    沪深交易所 ETF 最新每日申购赎回清单（PCF）
    https://www.sse.com.cn/disclosure/fund/etflist/
    https://www.szse.cn/disclosure/fund/currency/index.html
    :param symbol: 六位 ETF 代码，如 "510300"、"159502"
    :type symbol: str
    :return: 每个最小申赎单位的证券明细及现金项目，金额单位为人民币元
    :rtype: pandas.DataFrame
    """
    if re.fullmatch(r"(?:5\d{5}|15\d{4})", symbol) is None:
        raise InvalidParameterError("请输入沪市 5 开头或深市 15 开头的六位 ETF 代码")
    szse = symbol.startswith("15")
    if szse:
        today = datetime.now(timezone(timedelta(hours=8))).date()
        r = http.get(
            "https://www.szse.cn/api/report/ShowReport/data",
            params={
                "SHOWTYPE": "JSON",
                "CATALOGID": "sgshqd",
                "TABKEY": "tab1",
                "txtJCorDH": symbol,
                "txtStart": (today - timedelta(days=365)).isoformat(),
                "txtEnd": today.isoformat(),
            },
            headers={"Referer": "https://www.szse.cn/"},
        )
        r.raise_for_status()
        # 公告索引覆盖休市日，选择最近公布的清单。
        dates = re.findall(rf"pcf_{symbol}_(\d{{8}})", str(r.json()))
        if not dates:
            raise DataParsingError(f"{symbol} 申购赎回清单公告缺失")
        r = http.get(
            f"https://reportdocs.static.szse.cn/files/text/ETFDown/pcf_{symbol}_{max(dates)}.xml",
        )
    else:
        r = http.get(
            "https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do",
            params={"fundCode": symbol},
            headers={"Referer": "https://www.sse.com.cn/"},
        )
    r.raise_for_status()
    return _parse_pcf(r.content, symbol, szse)


def _quote_prices(symbols: list) -> pd.Series:
    """分批请求腾讯行情，返回行情标识到最新价的映射。"""
    prices = {}
    symbols = list(dict.fromkeys(symbols))
    for offset in range(0, len(symbols), 50):
        r = http.get(
            "https://qt.gtimg.cn/q=" + ",".join(symbols[offset : offset + 50]),
        )
        r.raise_for_status()
        r.encoding = "gbk"
        for symbol, payload in re.findall(r'v_([A-Za-z0-9_]+)="(.*?)";', r.text, re.S):
            fields = payload.split("~")
            if len(fields) > 3:
                prices[symbol] = fields[3]
    return pd.to_numeric(pd.Series(prices, dtype="str"), errors="coerce").replace(
        [float("inf"), -float("inf")], float("nan")
    )


def fund_etf_holdings_tx(symbol: str = "510300") -> pd.DataFrame:
    """
    交易所 ETF 申赎篮子证券市值占比，使用腾讯最新价和人民币汇率估算
    https://www.sse.com.cn/disclosure/fund/etflist/
    https://gu.qq.com/
    :param symbol: 六位 ETF 代码，如 "510300"、"159502"
    :type symbol: str
    :return: 按市值占比降序排列的完整证券篮子，市值单位为人民币元，占比单位为 %
    :rtype: pandas.DataFrame
    """
    pcf = fund_etf_pcf(symbol)
    temp_df = pcf.loc[
        ~pcf["申赎现金"], ["证券代码", "证券简称", "市场代码", "证券数量"]
    ].copy()
    fixed = pcf.loc[temp_df.index, "现金替代标志"].eq("2")
    cash = pcf.loc[temp_df.index, "申购替代金额"].where(fixed)
    if (fixed & (cash.isna() | cash.lt(0) | cash.eq(float("inf")))).any():
        raise DataParsingError("必须现金替代证券的申购替代金额缺失或为负数")
    markets = {
        "101": "sh",
        "102": "sz",
        "103": "hk",
        "104": "bj",
        "106": "bj",
        "9999": "us",
    }
    prefixes = temp_df["市场代码"].map(markets)
    if prefixes.isna().any():
        raise DataParsingError("证券市场代码缺少对应的腾讯行情来源")
    if (
        prefixes.eq("us") & ~temp_df["证券代码"].str.fullmatch(r"[A-Z][A-Z0-9.]*")
    ).any():
        raise DataParsingError("境外证券代码需要对应的行情来源")
    codes = [
        code.replace(".", "_")
        if prefix == "us"
        else code.zfill(5 if prefix == "hk" else 6)
        for code, prefix in zip(temp_df["证券代码"], prefixes)
    ]
    quote_symbols = prefixes + codes
    temp_df["币种"] = prefixes.map(
        {"sh": "CNY", "sz": "CNY", "bj": "CNY", "hk": "HKD", "us": "USD"}
    )
    # 固定现金替代金额已为人民币，仅对按行情估值的证券请求汇率。
    quoted = ~fixed & temp_df["证券数量"].gt(0)
    prices = _quote_prices(quote_symbols.loc[quoted].tolist())
    temp_df["最新价"] = quote_symbols.map(prices).astype(float)
    if (quoted & (temp_df["最新价"].isna() | temp_df["最新价"].le(0))).any():
        missing = quote_symbols.loc[
            quoted & (temp_df["最新价"].isna() | temp_df["最新价"].le(0))
        ]
        raise DataParsingError(f"证券最新行情缺失：{', '.join(missing)}")
    currencies = sorted(set(temp_df.loc[quoted, "币种"]) - {"CNY"})
    fx = _quote_prices([f"wh{currency}CNY" for currency in currencies])
    rates = {"CNY": 1.0}
    for currency in currencies:
        rate = fx.get(f"wh{currency}CNY", float("nan"))
        if pd.isna(rate) or rate <= 0:
            raise DataParsingError(f"{currency}/CNY 汇率缺失")
        rates[currency] = rate
    temp_df["人民币汇率"] = temp_df["币种"].map(rates).astype(float)
    temp_df["市值"] = (
        temp_df["证券数量"]
        * temp_df["最新价"].fillna(0)
        * temp_df["人民币汇率"].fillna(1)
    ).where(~fixed, cash)
    temp_df["估值方式"] = fixed.map({True: "现金替代", False: "行情"})
    total = temp_df["市值"].sum()
    if total <= 0:
        raise DataParsingError("证券篮子总市值应大于零")
    temp_df["市值占比"] = temp_df["市值"] / total * 100
    return temp_df.sort_values("市值占比", ascending=False, kind="stable").reset_index(
        drop=True
    )


def _to_float(value: Any) -> float:
    """
    转换为浮点数
    """
    try:
        if value is None or value == "":
            return float("nan")
        return float(str(value).replace(",", ""))
    except ValueError:
        return float("nan")


def _tag_name(tag: str) -> str:
    """
    移除 XML 命名空间
    """
    return tag.rsplit("}", 1)[-1]


def _get_child_text(node: ElementTree.Element, tag: str) -> str:
    """
    获取子节点文本
    """
    for child in node:
        if _tag_name(child.tag) == tag:
            return (child.text or "").strip()
    return ""


def _find_text(root: ElementTree.Element, tag: str) -> str:
    """
    获取首个指定标签文本
    """
    for item in root.iter():
        if _tag_name(item.tag) == tag:
            return (item.text or "").strip()
    return ""


def _findall(root: ElementTree.Element, tag: str) -> list[ElementTree.Element]:
    """
    获取所有指定标签节点
    """
    return [item for item in root.iter() if _tag_name(item.tag) == tag]


def _stock_market(symbol: str) -> int:
    """
    东方财富市场标识: 1-上海; 0-深圳/北京
    """
    if symbol.startswith(("5", "6", "7", "9")):
        return 1
    return 0


def _fetch_sina_price_map(symbols: list[str]) -> dict[str, float]:
    """
    新浪财经批量行情
    """
    if not symbols:
        return {}
    url = "https://hq.sinajs.cn/list={symbols}"
    headers = {
        "Referer": "https://finance.sina.com.cn/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/88.0.4324.150 Safari/537.36"
        ),
    }
    price_map: dict[str, float] = {}
    unique_symbols = sorted(set(symbols))
    for i in range(0, len(unique_symbols), 80):
        temp_symbols = unique_symbols[i : i + 80]
        quote_symbols = ",".join(
            [
                f"{'sh' if _stock_market(item) == 1 else 'sz'}{item}"
                for item in temp_symbols
            ]
        )
        try:
            r = http.get(
                url.format(symbols=quote_symbols), headers=headers
            )
            r.raise_for_status()
        except Exception:
            continue
        for line in r.text.splitlines():
            if "=" not in line:
                continue
            quote_symbol = line.split("=", 1)[0].rsplit("_", 1)[-1]
            fields = line.split('"', 2)[1].split(",") if '"' in line else []
            price = _to_float(fields[3]) if len(fields) > 3 else float("nan")
            if pd.notna(price) and price > 0:
                price_map[quote_symbol[2:]] = price
    return price_map


def _fetch_price_map(symbols: list[str]) -> dict[str, float]:
    """
    批量行情，东方财富不可用或数据缺失时通过新浪财经补齐
    """
    if not symbols:
        return {}
    urls = [
        "https://push2.eastmoney.com/api/qt/ulist.np/get",
        "https://88.push2.eastmoney.com/api/qt/ulist.np/get",
        "https://push2delay.eastmoney.com/api/qt/ulist.np/get",
    ]
    headers = {
        "Referer": "https://quote.eastmoney.com/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/88.0.4324.150 Safari/537.36"
        ),
    }
    price_map: dict[str, float] = {}
    unique_symbols = sorted(set(symbols))
    for i in range(0, len(unique_symbols), 80):
        temp_symbols = unique_symbols[i : i + 80]
        secids = ",".join([f"{_stock_market(item)}.{item}" for item in temp_symbols])
        params = {
            "fltt": "2",
            "invt": "2",
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fields": "f12,f2",
            "secids": secids,
        }
        for url in urls:
            try:
                r = http.get(url, params=params, headers=headers)
                r.raise_for_status()
                data_json = r.json()
            except Exception:
                continue
            data = data_json.get("data") or {}
            diff_list = data.get("diff", [])
            if not diff_list:
                continue
            for item in diff_list:
                price = _to_float(item.get("f2"))
                if pd.notna(price) and price > 0:
                    price_map[item.get("f12")] = price
            break
    missing_symbols = [item for item in unique_symbols if item not in price_map]
    price_map.update(_fetch_sina_price_map(symbols=missing_symbols))
    return price_map


def _fetch_sse_pcf(symbol: str) -> bytes:
    """
    获取上交所最新 ETF PCF XML
    """
    url = "https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do"
    params = {"fundCode": symbol}
    headers = {
        "Referer": "https://www.sse.com.cn/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/88.0.4324.150 Safari/537.36"
        ),
    }
    r = http.get(url, params=params, headers=headers)
    r.raise_for_status()
    return r.content


def _fetch_szse_pcf(symbol: str) -> bytes:
    """
    获取深交所最新 ETF PCF XML
    """
    url = "https://reportdocs.static.szse.cn/files/text/ETFDown/pcf_{symbol}_{date}.xml"
    headers = {
        "Referer": "https://www.szse.cn/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/88.0.4324.150 Safari/537.36"
        ),
    }
    today = datetime.now().date()
    for i in range(60):
        date_str = (today - timedelta(days=i)).strftime("%Y%m%d")
        r = http.get(url.format(symbol=symbol, date=date_str), headers=headers)
        if r.status_code == 200 and b"<PCFFile" in r.content:
            return r.content
    raise ValueError(f"未获取到 {symbol} 的深交所 ETF PCF 文件")


def _parse_sse_pcf(symbol: str, content: bytes) -> tuple[pd.DataFrame, float]:
    """
    解析上交所 PCF XML
    """
    root = ElementTree.fromstring(content)
    trading_day = _find_text(root, "TradingDay")
    nav_per_cu = _to_float(_find_text(root, "NAVperCU"))
    records = []
    for component in _findall(root, "Component"):
        stock_code = _get_child_text(component, "InstrumentID")
        share = _to_float(_get_child_text(component, "Quantity"))
        cash_amount = _to_float(_get_child_text(component, "SubstitutionCashAmount"))
        if pd.isna(share) or share <= 0:
            continue
        records.append(
            {
                "ETF代码": symbol,
                "交易所": "上交所",
                "交易日": trading_day,
                "股票代码": stock_code,
                "股票简称": _get_child_text(component, "InstrumentName"),
                "持仓数量": share,
                "现金替代金额": cash_amount,
                "现金替代标志": _get_child_text(component, "SubstitutionFlag"),
            }
        )
    return pd.DataFrame(records), nav_per_cu


def _parse_szse_pcf(symbol: str, content: bytes) -> tuple[pd.DataFrame, float]:
    """
    解析深交所 PCF XML
    """
    root = ElementTree.fromstring(content)
    trading_day = _find_text(root, "TradingDay")
    nav_per_cu = _to_float(_find_text(root, "NAVperCU"))
    records = []
    for component in _findall(root, "Component"):
        stock_code = _get_child_text(component, "UnderlyingSecurityID")
        share = _to_float(_get_child_text(component, "ComponentShare"))
        cash_amount = _to_float(_get_child_text(component, "CreationCashSubstitute"))
        if pd.isna(share) or share <= 0:
            continue
        records.append(
            {
                "ETF代码": symbol,
                "交易所": "深交所",
                "交易日": trading_day,
                "股票代码": stock_code,
                "股票简称": _get_child_text(component, "UnderlyingSymbol"),
                "持仓数量": share,
                "现金替代金额": cash_amount,
                "现金替代标志": _get_child_text(component, "SubstituteFlag"),
            }
        )
    return pd.DataFrame(records), nav_per_cu


def fund_etf_hold_pcf(symbol: str = "510300") -> pd.DataFrame:
    """
    交易所 ETF PCF 文件解析-持仓成分股权重估算
    上交所: https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do?fundCode=510300
    深交所: https://reportdocs.static.szse.cn/files/text/ETFDown/pcf_159026_20260626.xml
    :param symbol: ETF 代码
    :type symbol: str
    :return: ETF 持仓成分股权重估算
    :rtype: pandas.DataFrame
    """
    symbol = symbol.strip().lower().replace("sh", "").replace("sz", "")
    if symbol.startswith("5"):
        content = _fetch_sse_pcf(symbol=symbol)
        temp_df, nav_per_cu = _parse_sse_pcf(symbol=symbol, content=content)
    elif symbol.startswith("1"):
        content = _fetch_szse_pcf(symbol=symbol)
        temp_df, nav_per_cu = _parse_szse_pcf(symbol=symbol, content=content)
    else:
        raise ValueError("仅支持上交所和深交所 ETF 代码")

    if temp_df.empty:
        return temp_df

    price_map = _fetch_price_map(temp_df["股票代码"].tolist())
    temp_df["估算价格"] = temp_df["股票代码"].map(price_map)
    temp_df["估算市值"] = temp_df["持仓数量"] * temp_df["估算价格"]
    temp_df["估算来源"] = "行情"

    mask = temp_df["估算市值"].isna() & temp_df["现金替代金额"].notna()
    mask = mask & (temp_df["现金替代金额"] > 0)
    temp_df.loc[mask, "估算市值"] = temp_df.loc[mask, "现金替代金额"]
    temp_df.loc[mask, "估算价格"] = (
        temp_df.loc[mask, "现金替代金额"] / temp_df.loc[mask, "持仓数量"]
    )
    temp_df.loc[mask, "估算来源"] = "现金替代金额"

    temp_df["权重估算"] = temp_df["估算市值"] / nav_per_cu * 100
    temp_df["交易日"] = pd.to_datetime(temp_df["交易日"], format="%Y%m%d").dt.date
    temp_df = temp_df[
        [
            "ETF代码",
            "交易所",
            "交易日",
            "股票代码",
            "股票简称",
            "持仓数量",
            "估算价格",
            "估算市值",
            "权重估算",
            "估算来源",
            "现金替代金额",
            "现金替代标志",
        ]
    ]
    temp_df["持仓数量"] = pd.to_numeric(temp_df["持仓数量"], errors="coerce")
    temp_df["估算价格"] = pd.to_numeric(temp_df["估算价格"], errors="coerce")
    temp_df["估算市值"] = pd.to_numeric(temp_df["估算市值"], errors="coerce")
    temp_df["权重估算"] = pd.to_numeric(temp_df["权重估算"], errors="coerce")
    temp_df["现金替代金额"] = pd.to_numeric(temp_df["现金替代金额"], errors="coerce")
    temp_df.sort_values(
        by="权重估算", ascending=False, na_position="last", inplace=True
    )
    temp_df.reset_index(drop=True, inplace=True)
    return temp_df


if __name__ == "__main__":
    print(fund_etf_pcf(symbol="510300"))
    print(fund_etf_holdings_tx(symbol="510300"))
    print(fund_etf_hold_pcf(symbol="510300"))
