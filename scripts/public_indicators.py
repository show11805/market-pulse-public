#!/usr/bin/env python3
"""公開市場延伸指標計算引擎（純公開資料，絕不含任何個人持股）：
1. hv_latest.json：所有上市櫃有效股票與熱門 ETF 的 20D / 60D 年化歷史波動率 (HV%)。
2. stock_indicators.json：收盤、漲跌%、5D/20D/60D/240D 均線與乖離%、外資/投信連續買賣超天數與近 5 日累計張數、熱門 ETF 相對 0050 表現。
3. warrants_new.json：公開新上市權證清單（TWSE OpenAPI / 公開端點容錯抓取，失敗不阻斷前兩項）。
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import json
import math
import pathlib
import re
import ssl
import urllib.parse
import urllib.request
from typing import Any

URL_TWSE_CACHE = "https://raw.githubusercontent.com/show11805/tw-stock-breadth/main/data/twse_cache.txt"
URL_TPEX_CACHE = "https://raw.githubusercontent.com/show11805/tw-stock-breadth/main/data/tpex_cache.json.gz"
POPULAR_ETFS = [
    ("0050.TW", "0050", "元大台灣50"),
    ("0056.TW", "0056", "元大高股息"),
    ("00878.TW", "00878", "國泰永續高股息"),
    ("00919.TW", "00919", "群益台灣精選高息"),
    ("00981A.TW", "00981A", "主動統一台股增長"),
    ("006208.TW", "006208", "富邦台50"),
]
TAIPEI_TZ = dt.timezone(dt.timedelta(hours=8))
UA = "MarketPulsePublic/1.0 (+https://github.com/show11805/market-pulse-public)"


def fetch_bytes(url: str, timeout: int = 30, insecure_fallback: bool = False) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except ssl.SSLCertVerificationError:
        if not insecure_fallback:
            raise
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read()
    except urllib.error.URLError as e:
        if insecure_fallback and isinstance(e.reason, ssl.SSLCertVerificationError):
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return resp.read()
        raise


def fetch_json_opt(url: str, timeout: int = 20, insecure_fallback: bool = False) -> Any | None:
    try:
        return json.loads(fetch_bytes(url, timeout=timeout, insecure_fallback=insecure_fallback).decode("utf-8", errors="replace"))
    except Exception:
        return None


def load_twse_cache(raw_bytes: bytes) -> tuple[dict[str, dict[str, list[float]]], dict[str, str], dict[str, dict[str, list[float]]]]:
    b64 = raw_bytes.decode("utf-8", errors="replace").split("\n", 2)[2].strip()
    obj = json.loads(gzip.decompress(base64.b64decode(b64)))
    keys = obj["dates"]
    days: dict[str, dict[str, list[float]]] = {d: {} for d in keys}
    for line in obj["cl"].split("\n"):
        if ":" not in line:
            continue
        c, s = line.split(":", 1)
        x = 0
        for d, t in zip(keys, s.split(",")):
            if t == "":
                continue
            x += int(t)
            days[d][c] = [x / 100.0]
    return days, obj.get("nm") or {}, obj.get("t86") or {}


def calc_hv(closes: list[float], window: int) -> float | None:
    if len(closes) < window + 1:
        return None
    tail = closes[-(window + 1):]
    rets: list[float] = []
    for a, b in zip(tail[:-1], tail[1:]):
        if a > 0 and b > 0:
            rets.append(math.log(b / a))
    if len(rets) < max(5, window - 2):
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / max(1, len(rets) - 1)
    return round(math.sqrt(var) * math.sqrt(252.0) * 100.0, 2)


def calc_ma(closes: list[float], n: int) -> float | None:
    if len(closes) < n:
        return None
    return round(sum(closes[-n:]) / n, 2)


def calc_streak(vals: list[float]) -> int:
    """回傳最新連續買超(+N)或連賣(-N)天數。"""
    if not vals:
        return 0
    last = vals[-1]
    if last == 0:
        return 0
    sign = 1 if last > 0 else -1
    cnt = 0
    for v in reversed(vals):
        if (v > 0 and sign > 0) or (v < 0 and sign < 0):
            cnt += 1
        else:
            break
    return cnt * sign


def fetch_yahoo_closes(symbol: str) -> tuple[list[str], list[float]]:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=1y&interval=1d"
    j = fetch_json_opt(url, timeout=15)
    if not isinstance(j, dict):
        return [], []
    res = ((j.get("chart") or {}).get("result") or [None])[0]
    if not isinstance(res, dict):
        return [], []
    ts_list = res.get("timestamp") or []
    closes_raw = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    dates: list[str] = []
    closes: list[float] = []
    for ts, cl in zip(ts_list, closes_raw):
        if cl is None or cl <= 0:
            continue
        d = dt.datetime.fromtimestamp(ts, tz=TAIPEI_TZ).strftime("%Y%m%d")
        dates.append(d)
        closes.append(float(cl))
    return dates, closes


def fetch_new_warrants() -> dict[str, Any]:
    now_tpe = dt.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S")
    # 從證交所公開 OpenAPI t187ap37_L 抓取上市權證基本資料，篩選最新掛牌日（履約開始日）之新上市權證
    url = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"
    data = fetch_json_opt(url, timeout=25, insecure_fallback=True)
    if not isinstance(data, list) or not data:
        return {
            "updated_taipei": now_tpe,
            "status": "unavailable",
            "source": "TWSE OpenAPI t187ap37_L",
            "total_listed": 0,
            "latest_start_date": "",
            "count": 0,
            "items": [],
        }

    # 以「出表日期」與「履約開始日」找最新掛牌日（僅保留 履約開始日 < 最後交易日，排除歐式到期履約日）
    report_date = str(data[0].get("出表日期") or "").strip()
    valid_starts = sorted({
        str(r.get("履約開始日") or "").strip()
        for r in data
        if re.match(r"^\d{7}$", str(r.get("履約開始日") or "").strip())
        and re.match(r"^\d{7}$", str(r.get("最後交易日") or "").strip())
        and str(r.get("履約開始日") or "").strip() < str(r.get("最後交易日") or "").strip()
        and (not report_date or str(r.get("履約開始日") or "").strip() <= report_date)
    })
    target_starts = set(valid_starts[-2:]) if valid_starts else set()
    latest_start = valid_starts[-1] if valid_starts else ""

    items: list[dict[str, Any]] = []
    for r in data:
        st = str(r.get("履約開始日") or "").strip()
        lt = str(r.get("最後交易日") or "").strip()
        if st not in target_starts or not (st < lt):
            continue
        code = str(r.get("權證代號") or "").strip()
        name = str(r.get("權證簡稱") or "").strip()
        if not code:
            continue
        items.append({
            "code": code,
            "name": name,
            "type": str(r.get("權證類型") or "").strip(),
            "underlying": str(r.get("標的證券/指數") or "").strip(),
            "start_date": st,
            "last_trade_date": str(r.get("最後交易日") or "").strip(),
            "strike": str(r.get("最新履約價格(元)/履約指數") or "").strip(),
            "ratio_per_1k": str(r.get("最新標的履約配發數量(每仟單位權證)") or "").strip(),
            "quote_mode": str(r.get("流動量提供者報價方式") or "").strip(),
        })
    items.sort(key=lambda x: (x["start_date"], x["code"]), reverse=True)
    return {
        "updated_taipei": now_tpe,
        "status": "ok",
        "source": "TWSE OpenAPI t187ap37_L",
        "report_date": report_date,
        "total_listed": len(data),
        "latest_start_date": latest_start,
        "count": len(items),
        "items": items[:150],
    }


def main() -> None:
    now_utc = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    now_tpe = dt.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S")

    tw_days, tw_nm, tw_t86 = load_twse_cache(fetch_bytes(URL_TWSE_CACHE, timeout=35))
    tw_dates = sorted(tw_days.keys())
    tw_latest = tw_dates[-1] if tw_dates else ""

    tp_obj = json.loads(gzip.decompress(fetch_bytes(URL_TPEX_CACHE, timeout=35)))
    tp_days: dict[str, dict[str, list[float]]] = tp_obj.get("days") or {}
    tp_dates = sorted(tp_days.keys())
    tp_latest = tp_dates[-1] if tp_dates else ""
    tp_nm: dict[str, str] = tp_obj.get("names") or {}

    # 整理股票清單
    hv_rows: dict[str, list[float | None]] = {}  # code -> [hv20, hv60]
    ind_rows: dict[str, list[Any]] = {}

    # 上市：t86 欄位為 [外資, 投信, 自營, 合計] (股)
    tw_codes = sorted({c for d in tw_dates[-5:] for c in tw_days.get(d, {}) if re.match(r"^[1-9]\d{3}$", c)})
    t86_dates = sorted(tw_t86.keys())[-20:]
    for c in tw_codes:
        closes = [tw_days[d][c][0] for d in tw_dates if c in tw_days[d] and tw_days[d][c] and tw_days[d][c][0] is not None and tw_days[d][c][0] > 0]
        if len(closes) < 2:
            continue
        last, prev = closes[-1], closes[-2]
        pct = round((last / prev - 1.0) * 100.0, 2)
        hv20 = calc_hv(closes, 20)
        hv60 = calc_hv(closes, 60)
        hv_rows[c] = [hv20, hv60]

        ma5, ma20, ma60, ma240 = calc_ma(closes, 5), calc_ma(closes, 20), calc_ma(closes, 60), calc_ma(closes, 240)
        dev20 = round((last / ma20 - 1.0) * 100.0, 2) if ma20 else None
        dev60 = round((last / ma60 - 1.0) * 100.0, 2) if ma60 else None

        f_series: list[float] = []
        t_series: list[float] = []
        for d in t86_dates:
            rec = tw_t86.get(d, {}).get(c)
            if isinstance(rec, list) and len(rec) >= 2:
                f_series.append(float(rec[0]) / 1000.0)
                t_series.append(float(rec[1]) / 1000.0)
        f_streak = calc_streak(f_series)
        t_streak = calc_streak(t_series)
        f_5d = round(sum(f_series[-5:]), 1) if f_series else None
        t_5d = round(sum(t_series[-5:]), 1) if t_series else None
        f_1d = round(f_series[-1], 1) if f_series else None
        t_1d = round(t_series[-1], 1) if t_series else None

        ind_rows[c] = [
            tw_nm.get(c, ""), "市", round(last, 2), pct,
            ma5, ma20, ma60, ma240, dev20, dev60,
            f_1d, f_streak, f_5d, t_1d, t_streak, t_5d,
        ]

    # 上櫃
    tp_codes = sorted({c for d in tp_dates[-5:] for c in tp_days.get(d, {}) if re.match(r"^[1-9]\d{3}$", c)})
    for c in tp_codes:
        closes = [tp_days[d][c][0] for d in tp_dates if c in tp_days[d] and tp_days[d][c] and tp_days[d][c][0] is not None and tp_days[d][c][0] > 0]
        if len(closes) < 2:
            continue
        last, prev = closes[-1], closes[-2]
        pct = round((last / prev - 1.0) * 100.0, 2)
        hv20 = calc_hv(closes, 20)
        hv60 = calc_hv(closes, 60)
        hv_rows[c] = [hv20, hv60]

        ma5, ma20, ma60, ma240 = calc_ma(closes, 5), calc_ma(closes, 20), calc_ma(closes, 60), calc_ma(closes, 240)
        dev20 = round((last / ma20 - 1.0) * 100.0, 2) if ma20 else None
        dev60 = round((last / ma60 - 1.0) * 100.0, 2) if ma60 else None

        ind_rows[c] = [
            tp_nm.get(c, ""), "櫃", round(last, 2), pct,
            ma5, ma20, ma60, ma240, dev20, dev60,
            None, None, None, None, None, None,
        ]

    # 熱門公開 ETF（透過 Yahoo Finance 補齊均線、乖離、HV 與相對 0050 表現）
    etf_out: dict[str, dict[str, Any]] = {}
    base_ret5: float | None = None
    base_ret20: float | None = None
    etf_raw: list[tuple[str, str, str, list[float]]] = []
    for sym, code, name in POPULAR_ETFS:
        ds, cls = fetch_yahoo_closes(sym)
        if len(cls) >= 2:
            etf_raw.append((code, name, ds[-1], cls))
            if code == "0050":
                if len(cls) >= 6:
                    base_ret5 = (cls[-1] / cls[-6] - 1.0) * 100.0
                if len(cls) >= 21:
                    base_ret20 = (cls[-1] / cls[-21] - 1.0) * 100.0

    for code, name, last_date, cls in etf_raw:
        last, prev = cls[-1], cls[-2]
        pct = round((last / prev - 1.0) * 100.0, 2)
        ma5, ma20, ma60, ma240 = calc_ma(cls, 5), calc_ma(cls, 20), calc_ma(cls, 60), calc_ma(cls, 240)
        hv20, hv60 = calc_hv(cls, 20), calc_hv(cls, 60)
        r5 = (cls[-1] / cls[-6] - 1.0) * 100.0 if len(cls) >= 6 else None
        r20 = (cls[-1] / cls[-21] - 1.0) * 100.0 if len(cls) >= 21 else None
        hv_rows[code] = [hv20, hv60]
        etf_out[code] = {
            "name": name,
            "date": last_date,
            "close": round(last, 2),
            "pct": pct,
            "ma": {"5": ma5, "20": ma20, "60": ma60, "240": ma240},
            "dev20_pct": round((last / ma20 - 1.0) * 100.0, 2) if ma20 else None,
            "dev60_pct": round((last / ma60 - 1.0) * 100.0, 2) if ma60 else None,
            "hv20": hv20,
            "hv60": hv60,
            "ret5_pct": round(r5, 2) if r5 is not None else None,
            "ret20_pct": round(r20, 2) if r20 is not None else None,
            "rel_0050_5d": round(r5 - base_ret5, 2) if (r5 is not None and base_ret5 is not None) else None,
            "rel_0050_20d": round(r20 - base_ret20, 2) if (r20 is not None and base_ret20 is not None) else None,
        }

    # 輸出 hv_latest.json
    hv_doc = {
        "version": 1,
        "generated_utc": now_utc,
        "generated_taipei": now_tpe,
        "twse_latest": tw_latest,
        "tpex_latest": tp_latest,
        "columns": ["hv20_pct", "hv60_pct"],
        "count": len(hv_rows),
        "rows": hv_rows,
    }
    pathlib.Path("hv_latest.json").write_text(json.dumps(hv_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 輸出 stock_indicators.json
    ind_doc = {
        "version": 1,
        "generated_utc": now_utc,
        "generated_taipei": now_tpe,
        "twse_latest": tw_latest,
        "tpex_latest": tp_latest,
        "columns": [
            "name", "mkt", "close", "pct",
            "ma5", "ma20", "ma60", "ma240", "dev20_pct", "dev60_pct",
            "f_1d_lots", "f_streak", "f_5d_lots", "t_1d_lots", "t_streak", "t_5d_lots",
        ],
        "count": len(ind_rows),
        "etfs": etf_out,
        "rows": ind_rows,
    }
    pathlib.Path("stock_indicators.json").write_text(json.dumps(ind_doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 輸出 warrants_new.json
    wn_doc = fetch_new_warrants()
    pathlib.Path("warrants_new.json").write_text(json.dumps(wn_doc, ensure_ascii=False, indent=1), encoding="utf-8")

    print(json.dumps({
        "twse_latest": tw_latest,
        "tpex_latest": tp_latest,
        "hv_count": len(hv_rows),
        "ind_count": len(ind_rows),
        "etf_count": len(etf_out),
        "warrants_new_status": wn_doc["status"],
        "warrants_new_count": wn_doc["count"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
