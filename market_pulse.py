#!/usr/bin/env python3
"""跨排程市場數據、總經信用、注意處置預警與集保大戶擷取引擎。

設計原則：
1. 零第三方套件依賴（僅使用 Python 3 標準庫 + 系統 curl），可於 Claude 雲端容器或 Windows 本機直接執行。
2. 所有數據皆來自免費公開且免登入的官方或標準行情端點，不進行估算或補齊；抓取失敗欄位一律標註 error/null。
3. 透過 --mode 參數區分各排程所需資料模組，避免浪費時間與網路請求。

用法範例：
  python market_pulse.py --mode morning --out pulse_morning.json
  python market_pulse.py --mode evening --out pulse_evening.json
  python market_pulse.py --mode industry --tdcc --out pulse_industry.json
  python market_pulse.py --mode commodity --out pulse_commodity.json
  python market_pulse.py --mode all --tdcc --sec --out pulse_all.json
"""

import argparse
import csv
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional


# ==============================================================================
# 1. 核心追蹤標的定義（與您目前排程一致，集中管理避免重複）
# ==============================================================================

YAHOO_GROUPS: Dict[str, Dict[str, str]] = {
    "us_indices": {
        "^DJI": "道瓊工業",
        "^GSPC": "標普500",
        "^IXIC": "那斯達克",
        "^SOX": "費城半導體",
    },
    "asia_indices": {
        "^TWII": "台灣加權",
        "^N225": "日經225",
        "^KS11": "韓國綜合",
    },
    "rates_fx": {
        "^TNX": "美國10年債殖利率(%)",
        "^FVX": "美國5年債殖利率(%)",
        "DX-Y.NYB": "美元指數",
        "TWD=X": "美元兌新台幣",
    },
    "us_focus_ai_chips": {
        "TSM": "台積電ADR",
        "NVDA": "輝達",
        "AMD": "超微",
        "AVGO": "博通",
        "MRVL": "邁威爾",
        "MU": "美光",
        "SNDK": "SanDisk",
        "WDC": "威騰",
    },
    "us_focus_cpo_power_space": {
        "LITE": "Lumentum",
        "COHR": "Coherent",
        "CIEN": "Ciena",
        "CRDO": "Credo(AEC反證)",
        "ALAB": "Astera Labs(AEC反證)",
        "ANET": "Arista",
        "VRT": "Vertiv(散熱)",
        "GEV": "GE Vernova(電力)",
        "BE": "Bloom Energy(燃料電池)",
        "RKLB": "Rocket Lab(太空)",
        "ASTS": "AST SpaceMobile(太空)",
    },
    "sp500_sectors": {
        "XLK": "科技",
        "XLE": "能源",
        "XLF": "金融",
        "XLI": "工業",
        "XLY": "非必需消費",
        "XLP": "必需消費",
        "XLV": "醫療",
        "XLU": "公用事業",
        "XLB": "原物料",
        "XLRE": "房地產",
        "XLC": "通訊服務",
    },
    "commodities": {
        "BZ=F": "布蘭特原油",
        "CL=F": "WTI原油",
        "NG=F": "美國天然氣",
        "HG=F": "COMEX銅",
        "GC=F": "黃金",
        "SI=F": "白銀",
        "ALI=F": "鋁期貨",
        "ZS=F": "黃豆",
        "ZC=F": "玉米",
        "ZW=F": "小麥",
    },
}

FRED_SERIES: Dict[str, str] = {
    "BAMLH0A0HYM2": "美國高收益債信用利差(%)",
    "T10Y2Y": "美國10Y-2Y殖利率利差(%)",
    "T5YIE": "美國5年期預期通膨率(%)",
    "PCOPPUSDM": "IMF全球銅均價(月,USD/噸)",
}

# 產業日報核心台股追蹤池（對照 12/02 產業日報）
TW_INDUSTRY_WATCHLIST: Dict[str, Dict[str, str]] = {
    "PCB/載板/玻纖": {
        "3037": "欣興", "8046": "南電", "3189": "景碩", "4958": "臻鼎-KY",
        "2368": "金像電", "2383": "台光電", "6274": "台燿", "6213": "聯茂",
        "3044": "健鼎", "2313": "華通", "2355": "敬鵬", "8358": "金居",
        "1802": "台玻", "1815": "富喬", "5340": "建榮", "8021": "尖點",
        "6672": "騰輝電子-KY",
    },
    "CPO/光通訊": {
        "3081": "聯亞", "4979": "華星光", "3363": "上詮", "6442": "光聖",
        "3163": "波若威", "3450": "聯鈞", "4977": "眾達-KY", "6451": "訊芯-KY",
        "3105": "穩懋", "2345": "智邦", "2455": "全新",
    },
    "散熱/AI電力": {
        "3017": "奇鋐", "3324": "雙鴻", "3653": "健策", "2421": "建準",
        "6230": "尼得科超眾", "3483": "力致", "8996": "高力", "6805": "富世達",
        "2308": "台達電", "8210": "勤誠", "2059": "川湖",
    },
    "太空/低軌衛星": {
        "2313": "華通", "2367": "燿華", "6285": "啟碁", "3491": "昇達科",
        "6271": "同欣電", "7717": "萊德光電-KY", "3105": "穩懋",
    },
}

# SEC EDGAR 關鍵追蹤公司（10 位數 CIK）
SEC_CIK_WATCHLIST: Dict[str, str] = {
    "NVDA": "0001045810",
    "MRVL": "0001835632",
    "AVGO": "0001730168",
    "LITE": "0001633978",
    "COHR": "0000820318",
    "CRDO": "0001807794",
    "ALAB": "0001736297",
    "VRT": "0001674101",
    "BE": "0001664703",
    "RKLB": "0001819994",
    "ASTS": "0001780312",
    "ORCL": "0001341439",
    "MSFT": "0000789019",
    "AMZN": "0001018724",
    "GOOGL": "0001652044",
}


# ==============================================================================
# 2. HTTP 與數學工具函式
# ==============================================================================

def _find_curl() -> str:
    return shutil.which("curl.exe") or shutil.which("curl") or "curl"


CURL_BIN = _find_curl()


def http_get(
    url: str,
    user_agent: Optional[str] = None,
    timeout: int = 18,
    retries: int = 2,
) -> str:
    """透過系統 curl 取得文字內容（維持完整 TLS 憑證驗證與指數退避重試）。"""
    cmd = [CURL_BIN, "-sS", "-L", "-m", str(timeout)]
    if user_agent:
        cmd.extend(["-A", user_agent])
    cmd.append(url)
    last_err = ""
    for attempt in range(retries + 1):
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8-sig", errors="replace")
        if res.returncode == 0 and res.stdout:
            return res.stdout.lstrip("\ufeff")
        last_err = f"curl failed ({res.returncode}): {res.stderr.strip()}"
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(last_err)


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).replace(",", "").replace("%", "").strip()
    if not s or s in ("--", "-", "N/A", "."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _round(val: Optional[float], digits: int = 2) -> Optional[float]:
    return None if val is None else round(val, digits)


# ==============================================================================
# 3. Yahoo Finance 與 FRED 模組
# ==============================================================================

def _compute_metrics_from_series(
    symbol: str,
    label: str,
    ts_list: List[int],
    closes_raw: List[Optional[float]],
    meta: Dict[str, Any],
) -> Dict[str, Any]:
    pts = [
        (datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d"), c)
        for t, c in zip(ts_list, closes_raw)
        if c is not None
    ]
    if len(pts) < 2:
        return {"symbol": symbol, "name": label, "error": "insufficient_points"}

    last_date, last_close = pts[-1]
    prev_close = pts[-2][1]
    chg_1d = (last_close / prev_close - 1.0) * 100.0 if prev_close else None
    chg_5d = (last_close / pts[-6][1] - 1.0) * 100.0 if len(pts) >= 6 and pts[-6][1] else None
    ma20 = sum(x[1] for x in pts[-20:]) / 20.0 if len(pts) >= 20 else None
    dev_20ma = (last_close / ma20 - 1.0) * 100.0 if ma20 else None

    return {
        "symbol": symbol,
        "name": label,
        "date": last_date,
        "close": _round(last_close, 4 if last_close < 20 else 2),
        "prev_close": _round(prev_close, 4 if prev_close < 20 else 2),
        "chg_1d_pct": _round(chg_1d, 2),
        "chg_5d_pct": _round(chg_5d, 2),
        "ma20": _round(ma20, 2),
        "dev_20ma_pct": _round(dev_20ma, 2),
        "market_state": meta.get("marketState"),
        "source": "yahoo",
    }


def _fetch_cnyes_us_batch(pairs: List[tuple]) -> Dict[str, Dict[str, Any]]:
    """異質備援 1（免 Key、批次）：從鉅亨網 API 抓美股個股與 ETF 收盤及漲跌幅。"""
    us_pairs = [(s, lbl) for s, lbl in pairs if not s.startswith("^") and "=" not in s]
    if not us_pairs:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    qsyms = ",".join(f"USS:{s}:STOCK" for s, _ in us_pairs)
    url = f"https://ws.api.cnyes.com/ws/api/v1/quote/quotes/{qsyms}"
    try:
        j = json.loads(http_get(url, user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)"))
        label_map = dict(us_pairs)
        for item in (j.get("data") or []):
            raw_sym = str(item.get("0") or "")
            parts = raw_sym.split(":")
            if len(parts) == 3:
                sym = parts[1]
                close = _to_float(item.get("6"))
                prev_close = _to_float(item.get("11"))
                chg_pct = _to_float(item.get("56"))
                if close is not None:
                    out[sym] = {
                        "symbol": sym,
                        "name": label_map.get(sym, sym),
                        "close": _round(close, 2),
                        "prev_close": _round(prev_close, 2),
                        "chg_1d_pct": _round(chg_pct, 2),
                        "source": "cnyes_fallback",
                    }
    except Exception:
        return {}
    return out


def _fetch_nasdaq_quote_fallback(symbol: str, label: str) -> Optional[Dict[str, Any]]:
    """異質備援 2（免 Key、官方）：從 Nasdaq 官方 API 抓個股或 ETF 報價。"""
    if symbol.startswith("^") or "=" in symbol:
        return None
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    for asset_cls in ("stocks", "etf"):
        url = f"https://api.nasdaq.com/api/quote/{symbol}/info?assetclass={asset_cls}"
        try:
            j = json.loads(http_get(url, user_agent=ua, retries=0))
            pd = (j.get("data") or {}).get("primaryData") or {}
            c = _to_float(str(pd.get("lastSalePrice") or "").replace("$", ""))
            chg = _to_float(pd.get("netChange"))
            dp = _to_float(pd.get("percentageChange"))
            if c is not None:
                return {
                    "symbol": symbol,
                    "name": label,
                    "date": pd.get("lastTradeTimestamp"),
                    "close": _round(c, 2),
                    "prev_close": _round(c - chg, 2) if chg is not None else None,
                    "chg_1d_pct": _round(dp, 2),
                    "source": f"nasdaq_{asset_cls}_fallback",
                }
        except Exception:
            continue
    return None


def _fetch_finnhub_quote_fallback(symbol: str, label: str) -> Optional[Dict[str, Any]]:
    """異質備援 3（授權免費 Key）：若設定 FINNHUB_API_KEY 則改取 Finnhub 報價。"""
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key or symbol.startswith("^") or "=" in symbol:
        return None
    from urllib.parse import quote
    url = f"https://finnhub.io/api/v1/quote?symbol={quote(symbol)}&token={quote(api_key)}"
    try:
        j = json.loads(http_get(url, retries=1))
        c = _to_float(j.get("c"))
        pc = _to_float(j.get("pc"))
        dp = _to_float(j.get("dp"))
        if c and pc:
            return {
                "symbol": symbol,
                "name": label,
                "close": _round(c, 2),
                "prev_close": _round(pc, 2),
                "chg_1d_pct": _round(dp, 2),
                "source": "finnhub_fallback",
            }
    except Exception:
        return None
    return None


def fetch_yahoo_symbol(symbol: str, label: str) -> Dict[str, Any]:
    """單檔抓價並自動依序降級至 Nasdaq 官方 API 或 Finnhub。"""
    from urllib.parse import quote
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?range=2mo&interval=1d"
    try:
        if os.environ.get("FORCE_YAHOO_FAIL") == "1":
            raise RuntimeError("simulated_yahoo_outage")
        data = json.loads(http_get(url, user_agent="Mozilla/5.0"))
        result = data["chart"]["result"][0]
        return _compute_metrics_from_series(
            symbol,
            label,
            result.get("timestamp") or [],
            result["indicators"]["quote"][0].get("close") or [],
            result.get("meta") or {},
        )
    except Exception as exc:
        for fn in (_fetch_nasdaq_quote_fallback, _fetch_finnhub_quote_fallback):
            fb = fn(symbol, label)
            if fb:
                return fb
        return {"symbol": symbol, "name": label, "error": str(exc)}


def fetch_yahoo_groups(group_names: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """以 Yahoo v7/finance/spark 批次抓取；若失敗自動切換鉅亨網批次、Nasdaq 與 Finnhub 備援。"""
    from urllib.parse import quote
    flat_pairs: List[tuple] = []
    seen = set()
    for g in group_names:
        for sym, label in YAHOO_GROUPS.get(g, {}).items():
            if sym not in seen:
                seen.add(sym)
                flat_pairs.append((sym, label))

    by_symbol: Dict[str, Dict[str, Any]] = {}
    batch_size = 20
    for i in range(0, len(flat_pairs), batch_size):
        chunk = flat_pairs[i : i + batch_size]
        syms_param = ",".join(quote(s) for s, _ in chunk)
        url = f"https://query1.finance.yahoo.com/v7/finance/spark?symbols={syms_param}&range=2mo&interval=1d"
        try:
            if os.environ.get("FORCE_YAHOO_FAIL") == "1":
                raise RuntimeError("simulated_yahoo_outage")
            raw = http_get(url, user_agent="Mozilla/5.0")
            j = json.loads(raw)
            results = (j.get("spark") or {}).get("result") or []
            label_map = dict(chunk)
            for item in results:
                sym = item.get("symbol")
                resp = (item.get("response") or [{}])[0]
                if sym:
                    by_symbol[sym] = _compute_metrics_from_series(
                        sym,
                        label_map.get(sym, sym),
                        resp.get("timestamp") or [],
                        ((resp.get("indicators") or {}).get("quote") or [{}])[0].get("close") or [],
                        resp.get("meta") or {},
                    )
        except Exception:
            # 批次失敗：優先用鉅亨網一次性批次接手美股與 ETF，剩餘才走單檔備援
            by_symbol.update(_fetch_cnyes_us_batch(chunk))
            for sym, label in chunk:
                if sym not in by_symbol:
                    by_symbol[sym] = fetch_yahoo_symbol(sym, label)
                    time.sleep(0.25)
        if i + batch_size < len(flat_pairs):
            time.sleep(0.4)

    out: Dict[str, List[Dict[str, Any]]] = {}
    for g in group_names:
        items = []
        for sym, label in YAHOO_GROUPS.get(g, {}).items():
            entry = by_symbol.get(sym) or fetch_yahoo_symbol(sym, label)
            items.append(entry)
        out[g] = items
    return out


def fetch_fred_series() -> Dict[str, Any]:
    """從 FRED 公開 CSV 下載信用利差、殖利率利差、通膨預期與銅價。"""
    out: Dict[str, Any] = {}
    for sid, label in FRED_SERIES.items():
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
        try:
            raw = http_get(url)
            rows = []
            for row in csv.reader(io.StringIO(raw)):
                if len(row) == 2 and row[0] != "observation_date":
                    v = _to_float(row[1])
                    if v is not None:
                        rows.append((row[0], v))
            if not rows:
                out[sid] = {"name": label, "error": "no_data"}
                continue
            d0, v0 = rows[-1]
            d1, v1 = rows[-2] if len(rows) >= 2 else (None, None)
            d5, v5 = rows[-6] if len(rows) >= 6 else (None, None)
            out[sid] = {
                "name": label,
                "date": d0,
                "value": _round(v0, 3),
                "chg_prev": _round(v0 - v1, 3) if v1 is not None else None,
                "chg_5obs": _round(v0 - v5, 3) if v5 is not None else None,
            }
        except Exception as exc:
            out[sid] = {"name": label, "error": str(exc)}
    return out


# ==============================================================================
# 4. 期交所 / 證交所 / 櫃買中心 / 集保 官方 OpenAPI 模組
# ==============================================================================

def fetch_taifex_snapshot() -> Dict[str, Any]:
    """從期交所 OpenAPI 抓取一般盤/盤後夜盤、三大法人未平倉、十大交易人。"""
    res: Dict[str, Any] = {}
    # (A) 台指期一般盤與盤後（夜盤）
    try:
        rows = json.loads(http_get("https://openapi.taifex.com.tw/v1/DailyMarketReportFut"))
        tx_rows = [r for r in rows if r.get("Contract") == "TX"]
        by_sess: Dict[str, List[Dict[str, Any]]] = {}
        for r in tx_rows:
            sess = r.get("TradingSession", "")
            by_sess.setdefault(sess, []).append({
                "date": r.get("Date"),
                "month": r.get("ContractMonth(Week)"),
                "open": _to_float(r.get("Open")),
                "high": _to_float(r.get("High")),
                "low": _to_float(r.get("Low")),
                "last": _to_float(r.get("Last")),
                "settlement": _to_float(r.get("SettlementPrice")),
                "change": _to_float(r.get("Change")),
                "pct": r.get("%"),
                "volume": _to_float(r.get("Volume")),
                "oi": _to_float(r.get("OpenInterest")),
            })
        # 取近月合約（第一筆有效價格）
        res["tx_regular"] = (by_sess.get("一般") or [])[:2]
        res["tx_night"] = (by_sess.get("盤後") or [])[:2]
    except Exception as exc:
        res["tx_error"] = str(exc)

    # (B) 三大法人臺股期貨未平倉
    try:
        inst = json.loads(http_get(
            "https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate"
        ))
        tx_inst = [r for r in inst if "臺股期貨" in (r.get("ContractCode") or "")]
        res["tx_institutional_oi"] = [
            {
                "date": r.get("Date"),
                "item": r.get("Item"),
                "trading_net": _to_float(r.get("TradingVolume(Net)")),
                "oi_long": _to_float(r.get("OpenInterest(Long)")),
                "oi_short": _to_float(r.get("OpenInterest(Short)")),
                "oi_net": _to_float(r.get("OpenInterest(Net)")),
            }
            for r in tx_inst
        ]
    except Exception as exc:
        res["tx_institutional_error"] = str(exc)

    # (C) 大額交易人前五/前十大臺股期貨（TypeOfTraders=0 全市場, 1 特定法人; 取近期月+全月份）
    try:
        large = json.loads(http_get("https://openapi.taifex.com.tw/v1/OpenInterestOfLargeTradersFutures"))
        tx_large = [
            r for r in large
            if r.get("Contract") == "TX" and r.get("SettlementMonth") in ("999999", "all") or
               (r.get("Contract") == "TX" and len(str(r.get("SettlementMonth", ""))) == 6)
        ]
        res["tx_large_traders"] = tx_large[:8]
    except Exception as exc:
        res["tx_large_error"] = str(exc)

    # (D) 官方每日參考匯率（作為台幣匯率備援）
    try:
        fx = json.loads(http_get("https://openapi.taifex.com.tw/v1/DailyForeignExchangeRates"))
        if fx:
            res["fx_official_latest"] = fx[-1]
    except Exception as exc:
        res["fx_error"] = str(exc)

    return res


def _all_watch_codes() -> Dict[str, str]:
    merged: Dict[str, str] = {}
    for grp in TW_INDUSTRY_WATCHLIST.values():
        merged.update(grp)
    return merged


def fetch_tw_alerts_and_mops() -> Dict[str, Any]:
    """抓取上市櫃注意股、處置股與重大訊息（只篩選追蹤股池，保持輸出精簡）。"""
    watch = _all_watch_codes()
    out: Dict[str, Any] = {
        "notice": {"twse": [], "tpex": []},
        "punish": {"twse": [], "tpex": []},
        "mops_watchlist": {"twse": [], "tpex": []},
        "all_notice_items": [],
        "all_punish_items": [],
    }

    # 1. 上市櫃注意股 & 處置股
    endpoints = [
        ("notice", "twse", "https://openapi.twse.com.tw/v1/announcement/notice", "Code"),
        ("notice", "tpex", "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information", "SecuritiesCompanyCode"),
        ("punish", "twse", "https://openapi.twse.com.tw/v1/announcement/punish", "Code"),
        ("punish", "tpex", "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information", "SecuritiesCompanyCode"),
    ]
    for kind, mkt, url, code_key in endpoints:
        try:
            rows = json.loads(http_get(url))
            matched = []
            for r in rows:
                c = str(r.get(code_key) or "").strip()
                if len(c) == 4 and c.isdigit() and not c.startswith("0"):
                    if kind == "notice":
                        out["all_notice_items"].append({"code": c, "date": str(r.get("Date") or "").strip()})
                    else:
                        out["all_punish_items"].append({"code": c, "period": str(r.get("DispositionPeriod") or "").strip()})
                if c in watch:
                    matched.append(r)
            out[kind][mkt] = {"total_market_count": len(rows), "watchlist_hits": matched}
        except Exception as exc:
            out[kind][mkt] = {"error": str(exc)}

    # 2. 上市櫃今日重大訊息（對照追蹤股池）
    mops_eps = [
        ("twse", "https://openapi.twse.com.tw/v1/opendata/t187ap04_L", "公司代號"),
        ("tpex", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O", "SecuritiesCompanyCode"),
    ]
    for mkt, url, code_key in mops_eps:
        try:
            rows = json.loads(http_get(url))
            hits = []
            for r in rows:
                c = str(r.get(code_key) or "").strip()
                if c in watch:
                    hits.append(r)
            out["mops_watchlist"][mkt] = {"total_count": len(rows), "watchlist_hits": hits}
        except Exception as exc:
            out["mops_watchlist"][mkt] = {"error": str(exc)}

    return out


def fetch_tdcc_watchlist() -> Dict[str, Any]:
    """從集保開放資料 (id=1-5) 抓取追蹤股池最新一週大戶（>=400張、>=1000張）與散戶（<=10張）比重。"""
    watch = _all_watch_codes()
    url = "https://smart.tdcc.com.tw/opendata/getOD.ashx?id=1-5"
    try:
        raw = http_get(url, timeout=45).lstrip("\ufeff")
        reader = csv.DictReader(io.StringIO(raw))
        # TDCC 持股分級定義：1=1-999股, 2=1-5張, 3=5-10張 (1..3 為 10 張以下)；12..15為400張以上；15為1000張以上；17為合計
        acc: Dict[str, Dict[str, Any]] = {}
        data_date = None
        for r in reader:
            code = (r.get("證券代號") or "").strip()
            if code not in watch:
                continue
            data_date = data_date or (r.get("資料日期") or "").strip()
            lvl = int(_to_float(r.get("持股分級")) or 0)
            pct = _to_float(r.get("占集保庫存數比例%")) or 0.0
            ppl = int(_to_float(r.get("人數")) or 0)
            entry = acc.setdefault(code, {
                "name": watch[code],
                "date": data_date,
                "retail_le10_pct": 0.0,
                "big_ge400_pct": 0.0,
                "giant_ge1000_pct": 0.0,
                "total_holders": 0,
            })
            if 1 <= lvl <= 3:
                entry["retail_le10_pct"] += pct
            if 12 <= lvl <= 15:
                entry["big_ge400_pct"] += pct
            if lvl == 15:
                entry["giant_ge1000_pct"] += pct
            if lvl == 17:
                entry["total_holders"] = ppl
        for v in acc.values():
            v["retail_le10_pct"] = _round(v["retail_le10_pct"], 2)
            v["big_ge400_pct"] = _round(v["big_ge400_pct"], 2)
            v["giant_ge1000_pct"] = _round(v["giant_ge1000_pct"], 2)
        return {"date": data_date, "stocks": acc}
    except Exception as exc:
        return {"error": str(exc)}


# ==============================================================================
# 5. SEC EDGAR 最近 7 日申報巡檢模組
# ==============================================================================

def fetch_sec_recent_filings(days: int = 7) -> Dict[str, Any]:
    """檢查追蹤美股過去 N 天內新發布的 8-K, 10-Q, 10-K, S-1, S-4, 424B4。"""
    cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).strftime("%Y-%m-%d")
    target_forms = {"8-K", "10-Q", "10-K", "10-Q/A", "S-1", "S-4", "424B4", "NT 10-Q", "NT 10-K"}
    out: Dict[str, Any] = {}
    ua = "TaiwanIndustryResearchBot/1.0 (research@example.org)"
    for ticker, cik in SEC_CIK_WATCHLIST.items():
        url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        try:
            j = json.loads(http_get(url, user_agent=ua, timeout=12))
            recent = j.get("filings", {}).get("recent", {})
            forms = recent.get("form", [])
            dates = recent.get("filingDate", [])
            acc_nums = recent.get("accessionNumber", [])
            descs = recent.get("primaryDocDescription", [])
            docs = recent.get("primaryDocument", [])
            hits = []
            for f, d, acc, desc, doc in zip(forms, dates, acc_nums, descs, docs):
                if d < cutoff:
                    break
                if f in target_forms:
                    acc_nodash = acc.replace("-", "")
                    cik_int = str(int(cik))
                    hits.append({
                        "form": f,
                        "filingDate": d,
                        "description": desc,
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}",
                    })
            if hits:
                out[ticker] = hits
            time.sleep(0.15)
        except Exception as exc:
            out[ticker] = {"error": str(exc)}
    return {"cutoff_date": cutoff, "filings": out}


# ==============================================================================
# 6. 主程式入口
# ==============================================================================

def main() -> int:
    parser = argparse.ArgumentParser(description="台股／美股／產業／原物料排程共用數據引擎")
    parser.add_argument("--mode", choices=["morning", "evening", "industry", "commodity", "all"], default="all")
    parser.add_argument("--tdcc", action="store_true", help="同時抓取 TDCC 集保大戶週分散表")
    parser.add_argument("--sec", action="store_true", help="同時巡檢 SEC EDGAR 近 7 日關鍵申報")
    parser.add_argument("--out", default="", help="輸出 JSON 檔案路徑（留空則印至標準輸出）")
    parser.add_argument("--cache-ttl", type=int, default=1800, help="若 --out 檔案在 N 秒內已產生則直接重用（設 0 停用）")
    parser.add_argument("--refresh", action="store_true", help="忽略快取強制重抓")
    args = parser.parse_args()

    if args.out and not args.refresh and args.cache_ttl > 0 and os.path.exists(args.out):
        age = time.time() - os.path.getmtime(args.out)
        if age < args.cache_ttl:
            print(f"CACHE HIT {args.out} (age={int(age)}s < {args.cache_ttl}s)")
            return 0

    now_tp = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")
    payload: Dict[str, Any] = {
        "generated_at_taipei": now_tp,
        "mode": args.mode,
    }

    if args.mode in ("morning", "all"):
        payload["yahoo"] = fetch_yahoo_groups([
            "us_indices", "asia_indices", "rates_fx",
            "us_focus_ai_chips", "us_focus_cpo_power_space",
            "sp500_sectors", "commodities",
        ])
        payload["fred"] = fetch_fred_series()
        payload["taifex"] = fetch_taifex_snapshot()
        payload["tw_alerts_mops"] = fetch_tw_alerts_and_mops()
    elif args.mode == "evening":
        payload["yahoo"] = fetch_yahoo_groups(["us_indices", "asia_indices", "rates_fx", "us_focus_ai_chips"])
        payload["fred"] = fetch_fred_series()
        payload["taifex"] = fetch_taifex_snapshot()
        payload["tw_alerts_mops"] = fetch_tw_alerts_and_mops()
    elif args.mode == "industry":
        payload["yahoo"] = fetch_yahoo_groups(["us_indices", "us_focus_ai_chips", "us_focus_cpo_power_space"])
        payload["fred"] = fetch_fred_series()
        payload["tw_alerts_mops"] = fetch_tw_alerts_and_mops()
    elif args.mode == "commodity":
        payload["yahoo"] = fetch_yahoo_groups(["commodities", "rates_fx", "sp500_sectors"])
        payload["fred"] = fetch_fred_series()

    if args.tdcc:
        payload["tdcc_watchlist"] = fetch_tdcc_watchlist()

    if args.sec:
        payload["sec_recent"] = fetch_sec_recent_filings(days=7)

    txt = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(txt)
        print(f"OK wrote {args.out} ({len(txt)} bytes)")
    else:
        print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
