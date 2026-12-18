#!/usr/bin/env python3
"""每日財經晚報前置引擎（算力瘦身版）：
1. 以純 Python 解析前一期晚報／早報／產業日報／廣度頁／期貨頁／版型參考頁之 HTML（無需 LLM Read 大型 HTML，消滅上萬 Tokens 浪費）。
2. 自動從公開 GitHub 倉庫 show11805/tw-stock-breadth 讀取上市與上櫃完整盤後快取（twse_cache.txt / tpex_cache.json.gz / index_ohlc.json），
   再搭配 market-pulse-public（注意／處置名單）與輕量上櫃三大法人＋大盤總額，一次算好各追蹤族群個股與市場數據，產出精簡文字摘要與 HTML 表格片段。
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import html as html_mod
import json
import os
import re
import subprocess
import urllib.request
from html.parser import HTMLParser
from typing import Any

URL_TWSE_CACHE = "https://raw.githubusercontent.com/show11805/tw-stock-breadth/main/data/twse_cache.txt"
URL_TPEX_CACHE = "https://raw.githubusercontent.com/show11805/tw-stock-breadth/main/data/tpex_cache.json.gz"
URL_INDEX_OHLC = "https://raw.githubusercontent.com/show11805/tw-stock-breadth/main/data/index_ohlc.json"
URL_PULSE_PUBLIC = "https://raw.githubusercontent.com/show11805/market-pulse-public/main/pulse_latest.json"
URL_GLOBAL_NEWS = "https://raw.githubusercontent.com/show11805/market-pulse-public/main/global_news.json"
URL_INDUSTRY_PRIMARY = "https://raw.githubusercontent.com/show11805/market-pulse-public/main/industry_primary.json"
URL_CORP_RADAR = "https://raw.githubusercontent.com/show11805/tw-corp-radar/main/data/radar_latest.json"
URL_AI_IR = "https://raw.githubusercontent.com/show11805/market-pulse-public/main/ai_ir.json"

PAT_CODE = re.compile(r"(?<![0-9A-Za-z])([1-9]\d{3})(?![0-9A-Za-z])")
TAIPEI_TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Taipei")

DEFAULT_THEME_HEAD = """<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>每日財經晚報</title>
<style>
:root{--bg:#0e1319;--card:#151c24;--line:#24303d;--ink:#e7ecf1;--muted:#98a6b5;--up:#f87171;--down:#4ade80;--flat:#94a3b8;--accent:#38bdf8;--scale:1;}
*{box-sizing:border-box;}
html{font-size:calc(16px * var(--scale,1));-webkit-text-size-adjust:100%;}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif;line-height:1.68;overflow-wrap:anywhere;}
.wrap,main{max-width:1040px;margin:0 auto;padding:18px 16px 48px;}
h1{font-size:1.55rem;line-height:1.3;margin:0 0 8px;}
h2{font-size:1.22rem;line-height:1.35;margin:24px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line);color:#f1f5f9;}
h3{font-size:1.04rem;margin:0 0 6px;color:#f8fafc;}
p{margin:6px 0;}
a{color:var(--accent);text-decoration:none;}
.edition,.scope,.lead{color:var(--muted);font-size:0.9rem;}
.sizer{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 14px;}
.sizer button{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer;font-size:0.86rem;}
.sizer button[aria-pressed="true"]{border-color:var(--accent);color:var(--accent);}
.toc{display:flex;flex-wrap:wrap;gap:6px 10px;margin:10px 0 18px;padding:10px 12px;background:var(--card);border:1px solid var(--line);border-radius:10px;font-size:0.88rem;}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px;margin:12px 0;}
.stat,.item,.callout{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:10px 0;}
.callout{border-left:3px solid var(--accent);}
.tag,.dchip{display:inline-block;padding:2px 7px;border-radius:999px;font-size:0.78rem;background:#1e293b;color:#cbd5e1;border:1px solid var(--line);margin-right:4px;white-space:nowrap;}
.tbl-wrap,.tblwrap{background:var(--card);overflow-x:auto;max-width:100%;margin:10px 0;border:1px solid var(--line);border-radius:8px;}
table{width:100%;border-collapse:collapse;font-size:0.9rem;}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;}
th{background:#111820;color:#cbd5e1;font-weight:600;white-space:nowrap;}
.r,.num{text-align:right;font-variant-numeric:tabular-nums;}
.m{color:var(--muted);font-size:0.82rem;}
.up{color:var(--up);font-weight:600;}
.down{color:var(--down);font-weight:600;}
.flat{color:var(--flat);}
.cb-empty{color:var(--muted);font-style:italic;}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0;}
@media (max-width:640px){
  .wrap,main{padding:14px 12px 36px;}
  .stats{grid-template-columns:1fr;}
  .tbl-wrap,.tblwrap{background:transparent;border:0;border-radius:0;overflow:visible;}
  .tbl-wrap table,.tbl-wrap tbody,.tbl-wrap tr,.tbl-wrap td,.tblwrap table,.tblwrap tbody,.tblwrap tr,.tblwrap td{display:block;width:auto;min-width:0;}
  .tbl-wrap thead,.tblwrap thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;}
  .tbl-wrap tbody,.tblwrap tbody{display:flex;flex-direction:column;gap:0.7rem;}
  .tbl-wrap tr,.tblwrap tr{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:0.4rem 0.9rem;}
  .tbl-wrap td,.tblwrap td{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 0.8rem;text-align:right;padding:0.35rem 0;}
  .tbl-wrap td::before,.tblwrap td::before{content:attr(data-label);color:var(--muted);font-size:0.84rem;text-align:left;flex-shrink:0;}
  .tbl-wrap td:first-child,.tblwrap td:first-child{display:block;text-align:left;font-weight:700;}
  .tbl-wrap td:first-child::before,.tblwrap td:first-child::before{content:none;}
}
</style>"""

DEFAULT_THEME_TAIL = """<script>
(function(){
  document.querySelectorAll('.tbl-wrap table,.tblwrap table').forEach(function(t){
    var h=Array.prototype.map.call(t.querySelectorAll('thead th'),function(th){return th.textContent.trim();});
    t.querySelectorAll('tbody tr').forEach(function(tr){
      Array.prototype.forEach.call(tr.children,function(td,i){if(h[i])td.setAttribute('data-label',h[i]);});
    });
  });
  document.querySelectorAll('.sizer button').forEach(function(b){
    b.addEventListener('click',function(){
      document.documentElement.style.setProperty('--scale',b.dataset.scale||'1');
      document.querySelectorAll('.sizer button').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false');});
    });
  });
})();
</script>"""

ROLE_SUMMARY_CFG: dict[str, dict[str, int]] = {
    "prev": {"items": 3, "key_items": 7, "char_limit": 85, "key_char_limit": 135, "max_secs": 18, "max_rows": 12, "row_chars": 130},
    "morning": {"items": 3, "key_items": 8, "char_limit": 85, "key_char_limit": 140, "max_secs": 14, "max_rows": 8, "row_chars": 125},
    "industry": {"items": 3, "key_items": 5, "char_limit": 80, "key_char_limit": 115, "max_secs": 9, "max_rows": 8, "row_chars": 115},
    "breadth": {"items": 4, "key_items": 5, "char_limit": 95, "key_char_limit": 110, "max_secs": 3, "max_rows": 6, "row_chars": 115},
    "taifex": {"items": 4, "key_items": 5, "char_limit": 95, "key_char_limit": 110, "max_secs": 2, "max_rows": 6, "row_chars": 115},
    "generic": {"items": 12, "key_items": 12, "char_limit": 180, "key_char_limit": 180, "max_secs": 50, "max_rows": 12, "row_chars": 160},
}


def fetch_bytes(url: str, timeout: int = 30, tries: int = 3) -> bytes:
    """下載二進位／文字內容（優先 urllib，異常時以系統 curl 備援）。"""
    last_err: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_err = exc
        try:
            res = subprocess.run(
                ["curl", "-fsSL", "--max-time", str(timeout), url],
                capture_output=True,
                check=True,
            )
            if res.stdout:
                return res.stdout
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"下載失敗 {url}: {last_err}")


def fetch_json_opt(url: str, timeout: int = 15) -> Any | None:
    try:
        return json.loads(fetch_bytes(url, timeout=timeout, tries=2).decode("utf-8", errors="replace"))
    except Exception:
        return None


def to_float(v: Any) -> float | None:
    if v is None:
        return None
    s = str(v).replace(",", "").replace("%", "").strip()
    if not s or s in ("--", "-", "—", "除權息", "無"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def unwrap_artifact_html(raw: str) -> str:
    """剝除 Claude Artifact read 外層的 <cowritten-artifact-html> 預覽外殼，還原純淨 HTML。"""
    m = re.search(r"<cowritten-artifact-html[^>]*>(.*)</cowritten-artifact-html>", raw, re.S | re.I)
    if m:
        return m.group(1).strip()
    idx = raw.find("<!doctype", 20)
    if idx == -1:
        idx = raw.find("<!DOCTYPE", 20)
    if idx != -1:
        return raw[idx:].strip()
    return raw.strip()


def _write_theme_files(head_inner: str, tail_js: str, out_dir: str) -> tuple[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    head_path = os.path.join(out_dir, "theme_head.txt")
    tail_path = os.path.join(out_dir, "theme_tail.txt")
    with open(head_path, "w", encoding="utf-8") as f:
        f.write(head_inner.strip() + "\n")
    with open(tail_path, "w", encoding="utf-8") as f:
        f.write(tail_js.strip() + "\n")
    return head_path, tail_path


def _has_dark_theme(head_inner: str) -> bool:
    low = head_inner.lower()
    return "<style" in low and ("--bg" in low or "#0" in low or "#1" in low or "background" in low)


def extract_theme_parts(theme_html_path: str, out_dir: str) -> tuple[str, str]:
    """從版型參考頁或舊版晚報抽取 <head>/<style> 與字級切換 <script> 模板（不塞入 LLM 上下文）。"""
    with open(theme_html_path, "r", encoding="utf-8", errors="replace") as f:
        doc = unwrap_artifact_html(f.read())
    head_m = re.search(r"<head[^>]*>(.*?)</head>", doc, re.S | re.I)
    head_inner = head_m.group(1).strip() if head_m else ""
    if not head_inner:
        links = "\n".join(re.findall(r"<link\b[^>]*>", doc, re.I))
        styles = "\n".join(re.findall(r"<style\b[^>]*>.*?</style>", doc, re.S | re.I))
        head_inner = f"<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">\n<title>每日財經晚報</title>\n{links}\n{styles}"
    else:
        # 確保 <title> 固定為「每日財經晚報」，並保留原樣式
        head_inner = re.sub(r"<title[^>]*>.*?</title>", "<title>每日財經晚報</title>", head_inner, flags=re.S | re.I)

    scripts = re.findall(r"<script\b[^>]*>.*?</script>", doc, re.S | re.I)
    scale_scripts = [s for s in scripts if "scale" in s or "sizer" in s or "data-scale" in s]
    tail_js = "\n".join(scale_scripts[-1:]) if scale_scripts else DEFAULT_THEME_TAIL
    return _write_theme_files(head_inner, tail_js, out_dir)


def ensure_theme_parts(out_dir: str, theme_ref: str = "", prev_report: str = "") -> str:
    """依序從版型參考頁、前一期晚報或內建深色模板確保產出 theme_head.txt 與 theme_tail.txt。"""
    for src_name, fp in (("theme_ref", theme_ref), ("prev_report", prev_report)):
        if fp and os.path.exists(fp):
            head_p, _ = extract_theme_parts(fp, out_dir)
            with open(head_p, "r", encoding="utf-8", errors="replace") as f:
                if _has_dark_theme(f.read()):
                    return src_name
    _write_theme_files(DEFAULT_THEME_HEAD, DEFAULT_THEME_TAIL, out_dir)
    return "builtin"


class _DocParser(HTMLParser):
    """輕量標準庫 HTML 結構抽取器，提取標題、段落與各 section 清單與表格文字。"""

    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.h1 = ""
        self.edition_lines: list[str] = []
        self.sections: list[dict[str, Any]] = []
        self._cur_sec: dict[str, Any] | None = None
        self._tag_stack: list[str] = []
        self._capture_tag: str | None = None
        self._buf: list[str] = []
        self._in_tr = False
        self._cur_row: list[str] = []
        self._in_cell = False
        self._cell_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        d = dict(attrs)
        self._tag_stack.append(t)
        if t in ("script", "style", "svg"):
            return
        if t == "section":
            self._cur_sec = {"id": str(d.get("id") or ""), "heading": "", "items": [], "rows": [], "notes": []}
            self.sections.append(self._cur_sec)
        elif t in ("title", "h1", "h2", "li"):
            self._capture_tag = t
            self._buf = []
        elif t == "p" and str(d.get("class") or "") in ("edition", "scope", "lead"):
            self._capture_tag = "p_meta"
            self._buf = []
        elif t == "div" and any(k in str(d.get("class") or "") for k in ("item", "stat", "callout")):
            self._capture_tag = "block"
            self._buf = []
        elif t == "tr":
            self._in_tr = True
            self._cur_row = []
        elif t in ("th", "td") and self._in_tr:
            self._in_cell = True
            self._cell_buf = []
        if self._capture_tag and t in ("code", "strong") and self._buf and not self._buf[-1].endswith((" ", "\n")):
            self._buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._tag_stack:
            self._tag_stack.pop()
        if self._capture_tag and t in ("code", "strong") and self._buf and not self._buf[-1].endswith((" ", "\n")):
            self._buf.append(" ")
        if t == self._capture_tag or (self._capture_tag == "p_meta" and t == "p") or (self._capture_tag == "block" and t == "div"):
            text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if text:
                if self._capture_tag == "title":
                    self.title = text
                elif self._capture_tag == "h1":
                    self.h1 = text
                elif self._capture_tag == "p_meta":
                    self.edition_lines.append(text)
                elif self._capture_tag == "h2" and self._cur_sec is not None:
                    self._cur_sec["heading"] = text
                elif self._cur_sec is not None:
                    self._cur_sec["items"].append(text)
            self._capture_tag = None
            self._buf = []
        elif t in ("th", "td") and self._in_cell:
            cell = re.sub(r"\s+", " ", "".join(self._cell_buf)).strip()
            self._cur_row.append(cell)
            self._in_cell = False
            self._cell_buf = []
        elif t == "tr" and self._in_tr:
            if any(self._cur_row) and self._cur_sec is not None:
                self._cur_sec["rows"].append(self._cur_row)
            self._in_tr = False
            self._cur_row = []

    def handle_data(self, data: str) -> None:
        if any(x in self._tag_stack for x in ("script", "style", "svg")):
            return
        if self._in_cell:
            self._cell_buf.append(data)
        if self._capture_tag:
            self._buf.append(data)


def parse_artifact_summary(
    html_path: str,
    max_items_per_sec: int = 12,
    role: str = "generic",
) -> tuple[str, dict[str, list[str]]]:
    """抽取單份大型 HTML 報表之極精簡純文字摘要，並回傳各區塊出現之 4 碼股票代號池。"""
    with open(html_path, "r", encoding="utf-8", errors="replace") as f:
        doc = unwrap_artifact_html(f.read())
    p = _DocParser()
    p.feed(doc)
    lines = [f"Title: {p.title} | H1: {p.h1}"]
    for ed in p.edition_lines[:3]:
        lines.append(f"  Meta: {ed[:180]}")

    cfg = dict(ROLE_SUMMARY_CFG.get(role, ROLE_SUMMARY_CFG["generic"]))
    if role == "generic":
        cfg["items"] = max_items_per_sec
        cfg["key_items"] = max_items_per_sec

    pools: dict[str, list[str]] = {}
    for idx, sec in enumerate(p.sections):
        sid = sec["id"] or "sec"
        hd = sec["heading"] or sid
        codes: list[str] = []
        seen_c: set[str] = set()
        for row in sec["rows"]:
            row_txt = " ".join(row)
            for m in PAT_CODE.finditer(row_txt):
                c = m.group(1)
                if not (2020 <= int(c) <= 2030) and c not in seen_c:
                    seen_c.add(c)
                    codes.append(c)
        if codes:
            pools[sid] = codes

        if idx >= cfg["max_secs"]:
            continue
        is_key = any(k in hd for k in ("目標價", "早報", "觀察", "重點", "結論", "補列", "看什麼"))
        item_lim = cfg["key_items"] if is_key else cfg["items"]
        char_lim = cfg["key_char_limit"] if is_key else cfg["char_limit"]

        sec_lines = [f"[{sid}] {hd}"]
        for raw_item in sec["items"][:item_lim]:
            item = raw_item if len(raw_item) <= char_lim else raw_item[: char_lim - 3] + "..."
            sec_lines.append(f"  - {item}")
        # 目標價、早報觀察或小型總覽表保留關鍵列，其餘個股大表僅摘要筆數（完整數據已在 tables.json）
        show_rows = is_key or (role == "generic" and len(sec["rows"]) <= 6) or (role == "breadth" and len(sec["rows"]) <= 12)
        if show_rows and sec["rows"]:
            for row in sec["rows"][:cfg["max_rows"]]:
                sec_lines.append("  | " + " / ".join(row)[:cfg["row_chars"]])
        elif codes:
            suffix = f"，代號: {','.join(codes)}" if role == "generic" else ""
            sec_lines.append(f"  | 表格共 {max(0, len(sec['rows']) - 1)} 檔{suffix}")
        lines.extend(sec_lines)
    return "\n".join(lines), pools


def load_twse_cache_bytes(raw_bytes: bytes) -> tuple[dict[str, dict[str, list[float]]], dict[str, float], dict[str, str], dict[str, dict[str, list[float]]]]:
    """相容 tw-stock-breadth/code/cache_io.py 格式解碼 twse_cache.txt。"""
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
            days[d][c] = [x / 100.0, obj.get("amt", {}).get(d, {}).get(c, 0.0)]
    return days, obj.get("taiex") or {}, obj.get("nm") or {}, obj.get("t86") or {}


def fetch_tpex_insti_days(dates: list[str]) -> dict[str, dict[str, list[float]]]:
    """僅抓上櫃三大法人每日買賣超（每次 ~140KB），回傳 {date: {code: [外資, 投信, 自營, 合計]}}（股）。"""
    out: dict[str, dict[str, list[float]]] = {}
    for d in dates:
        url = f"https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={d[:4]}%2F{d[4:6]}%2F{d[6:]}&response=json"
        j = fetch_json_opt(url, timeout=15)
        rows = ((j or {}).get("tables") or [{}])[0].get("data") or []
        day_map: dict[str, list[float]] = {}
        for r in rows:
            c = str(r[0]).strip()
            if re.match(r"^[1-9]\d{3}$", c):
                day_map[c] = [
                    to_float(r[10]) or 0.0,
                    to_float(r[13]) or 0.0,
                    to_float(r[22]) or 0.0,
                    to_float(r[23]) or 0.0,
                ]
        if day_map:
            out[d] = day_map
    return out


def compute_stock_metrics(
    code: str,
    tw_days: dict[str, dict[str, list[float]]],
    tw_dates: list[str],
    tw_nm: dict[str, str],
    tw_t86: dict[str, dict[str, list[float]]],
    tp_days: dict[str, dict[str, list[float]]],
    tp_dates: list[str],
    tp_nm: dict[str, str],
    tp_insti: dict[str, dict[str, list[float]]],
    notice_set: set[str],
    punish_set: set[str],
) -> dict[str, Any] | None:
    """從公開快取精確計算個股今日/前日/5日漲跌%、近20日新高與三大法人張數與背離標籤。"""
    if code in tw_nm or (tw_dates and code in tw_days.get(tw_dates[-1], {})):
        mkt = "上市"
        name = tw_nm.get(code, code)
        d_list = tw_dates
        d_map = tw_days
        i_map = tw_t86
    elif code in tp_nm or (tp_dates and code in tp_days.get(tp_dates[-1], {})):
        mkt = "上櫃"
        name = tp_nm.get(code, code)
        d_list = tp_dates
        d_map = tp_days
        i_map = tp_insti
    else:
        return None

    series: list[tuple[str, float, float]] = []
    for d in d_list[-25:]:
        rec = d_map.get(d, {}).get(code)
        if rec and rec[0]:
            series.append((d, float(rec[0]), float(rec[1] or 0.0)))
    if not series:
        return None

    d_last, cl0, amt0 = series[-1]
    cl1 = series[-2][1] if len(series) >= 2 else None
    cl2 = series[-3][1] if len(series) >= 3 else None
    cl5 = series[-6][1] if len(series) >= 6 else (series[0][1] if len(series) >= 2 else None)

    d1_pct = round((cl0 / cl1 - 1) * 100, 2) if cl1 else None
    prev1d_pct = round((cl1 / cl2 - 1) * 100, 2) if (cl1 and cl2) else None
    d5_pct = round((cl0 / cl5 - 1) * 100, 2) if cl5 else None

    recent20 = [x[1] for x in series[-20:]]
    is_hi20 = bool(recent20 and cl0 >= max(recent20) - 1e-9 and len(recent20) >= 5)

    # 法人買賣超換算為「張」(原始為股 ÷ 1000)
    inst1_raw = (i_map.get(d_last) or {}).get(code)
    f1 = round(inst1_raw[0] / 1000.0) if inst1_raw else None
    t1 = round(inst1_raw[1] / 1000.0) if inst1_raw else None
    s1 = round(inst1_raw[2] / 1000.0) if inst1_raw else None
    tot1 = round(inst1_raw[3] / 1000.0) if inst1_raw else None

    last5_dates = [x[0] for x in series[-5:]]
    f5 = t5 = s5 = tot5 = 0.0
    have5 = 0
    for dt_k in last5_dates:
        ir = (i_map.get(dt_k) or {}).get(code)
        if ir:
            f5 += ir[0]
            t5 += ir[1]
            s5 += ir[2]
            tot5 += ir[3]
            have5 += 1

    tags: list[str] = []
    if code in punish_set:
        tags.append("處置")
    elif code in notice_set:
        tags.append("注意")
    if d1_pct is not None and d1_pct >= 9.5:
        tags.append("漲停")
    elif d1_pct is not None and d1_pct <= -9.5:
        tags.append("跌停")

    div_tag = ""
    if f1 is not None and t1 is not None:
        strong_up = (d1_pct is not None and d1_pct >= 5.0) or is_hi20
        if strong_up and f1 < 0 and t1 > 0:
            div_tag = "外資賣・投信接"
        elif (f1 < -50 and t1 > 50) or (f1 > 50 and t1 < -50):
            div_tag = "土洋對作"
    if div_tag:
        tags.append(div_tag)

    return {
        "code": code,
        "name": name,
        "mkt": mkt,
        "date": d_last,
        "close": round(cl0, 2),
        "amt_yi": round(amt0 / 1e8, 2),
        "d1": d1_pct,
        "dprev": prev1d_pct,
        "d5": d5_pct,
        "hi20": is_hi20,
        "f1": f1,
        "t1": t1,
        "s1": s1,
        "i1": tot1,
        "f5": round(f5 / 1000.0) if have5 else None,
        "t5": round(t5 / 1000.0) if have5 else None,
        "i5": round(tot5 / 1000.0) if have5 else None,
        "inst5_days": have5,
        "tags": tags,
    }


def _cls_num(v: float | None) -> str:
    if v is None:
        return "flat"
    return "up" if v > 0 else ("down" if v < 0 else "flat")


def _fmt_pct(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:+.2f}%"


def _fmt_int(v: int | float | None) -> str:
    if v is None:
        return "—"
    iv = int(round(v))
    return f"{iv:+,}" if iv != 0 else "0"


def render_pool_table(rows: list[dict[str, Any]]) -> str:
    """渲染與 PCB 晚報視覺一致之個股收盤與三大法人HTML表格。"""
    if not rows:
        return '<p class="cb-empty">本期無表格資料。</p>'
    parts = [
        '<div class="tbl-wrap"><table><thead><tr>',
        '<th>代號／名稱</th><th class="r">收盤</th><th class="r">今日%</th><th class="r">前日%</th>',
        '<th class="r">近5日%</th><th class="r">外資(張)</th><th class="r">投信(張)</th><th class="r">三大法人(張)</th><th>標註</th>',
        '</tr></thead><tbody>',
    ]
    for r in rows:
        bdg = "".join(f'<span class="tag">{html_mod.escape(t)}</span>' for t in r["tags"]) or "—"
        parts.append(
            "<tr>"
            f"<td><code>{r['code']}</code> {html_mod.escape(r['name'])} <span class=\"m\">{r['mkt']}</span></td>"
            f"<td class=\"r num\">{r['close']:.2f}</td>"
            f"<td class=\"r num {_cls_num(r['d1'])}\">{_fmt_pct(r['d1'])}</td>"
            f"<td class=\"r num {_cls_num(r['dprev'])}\">{_fmt_pct(r['dprev'])}</td>"
            f"<td class=\"r num {_cls_num(r['d5'])}\">{_fmt_pct(r['d5'])}</td>"
            f"<td class=\"r num {_cls_num(r['f1'])}\">{_fmt_int(r['f1'])}</td>"
            f"<td class=\"r num {_cls_num(r['t1'])}\">{_fmt_int(r['t1'])}</td>"
            f"<td class=\"r num {_cls_num(r['i1'])}\">{_fmt_int(r['i1'])}</td>"
            f"<td class=\"note\">{bdg}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></div>")
    return "".join(parts)


def build_news_digest(out_dir: str, hours: int = 40, max_news: int = 40) -> dict[str, Any]:
    """從公開 GitHub 快照前置篩選高訊號消息，產出精簡 news_digest.json（容錯不阻斷主流程）。"""
    now_utc = dt.datetime.now(dt.timezone.utc)
    cutoff = now_utc - dt.timedelta(hours=hours)
    result: dict[str, Any] = {
        "generated_taipei": dt.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M"),
        "window_hours": hours,
        "global_news": {"collected_utc": None, "selected": 0, "items": []},
        "industry_primary": {"collected_utc": None, "selected": 0, "items": []},
        "corp_radar": {"news_date": None, "insider_date": None, "summary": {}},
        "ai_ir": {"checked_utc": None, "status_counts": {}},
        "errors": [],
    }

    def _parse_iso(val: Any) -> dt.datetime | None:
        if not val or not isinstance(val, str):
            return None
        try:
            d = dt.datetime.fromisoformat(val.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            return None

    # 1. global_news.json（優先保留有 summary 摘錄的新聞）
    try:
        gn = fetch_json_opt(URL_GLOBAL_NEWS, timeout=20)
        if isinstance(gn, dict):
            result["global_news"]["collected_utc"] = gn.get("collected_utc")
            fresh: list[dict[str, Any]] = []
            for it in (gn.get("items") or []):
                pub = _parse_iso(it.get("published"))
                if not pub or pub < cutoff or pub > now_utc + dt.timedelta(hours=2):
                    continue
                fresh.append(it)
            fresh.sort(
                key=lambda x: (
                    bool(x.get("summary")),
                    x.get("kind") == "publisher",
                    x.get("published") or "",
                ),
                reverse=True,
            )
            picked = [
                {
                    "region": x.get("region"),
                    "published": x.get("published"),
                    "source": x.get("source"),
                    "tags": x.get("tags"),
                    "title": x.get("title"),
                    "summary": x.get("summary"),
                    "evidence_type": x.get("evidence_type"),
                    "url": x.get("url"),
                }
                for x in fresh[:max_news]
            ]
            result["global_news"]["selected"] = len(picked)
            result["global_news"]["items"] = picked
            result["global_news"]["window_total"] = len(fresh)
    except Exception as exc:
        result["errors"].append(f"global_news:{type(exc).__name__}")

    # 2. industry_primary.json
    try:
        ip = fetch_json_opt(URL_INDUSTRY_PRIMARY, timeout=20)
        if isinstance(ip, dict):
            result["industry_primary"]["collected_utc"] = ip.get("collected_utc")
            ip_items = []
            for it in (ip.get("items") or []):
                d_str = str(it.get("published") or it.get("date") or "")[:10]
                if not d_str:
                    continue
                ip_items.append({
                    "source": it.get("source"),
                    "region": it.get("region"),
                    "company": it.get("company") or it.get("name"),
                    "date": d_str,
                    "title": it.get("title"),
                    "signals": it.get("signals"),
                    "url": it.get("url"),
                })
            ip_items.sort(key=lambda x: x.get("date") or "", reverse=True)
            result["industry_primary"]["selected"] = min(25, len(ip_items))
            result["industry_primary"]["items"] = ip_items[:25]
    except Exception as exc:
        result["errors"].append(f"industry_primary:{type(exc).__name__}")

    # 3. tw-corp-radar radar_latest.json
    try:
        cr = fetch_json_opt(URL_CORP_RADAR, timeout=20)
        if isinstance(cr, dict):
            result["corp_radar"]["news_date"] = cr.get("news_date")
            result["corp_radar"]["insider_date"] = cr.get("insider_date")
            for k in ("total_news", "high_signal_count", "self_eps_count", "risk_alert_count", "insider_count", "insider_a_count"):
                if k in cr:
                    result["corp_radar"]["summary"][k] = cr.get(k)
            if isinstance(cr.get("stats"), dict):
                result["corp_radar"]["summary"].update(cr["stats"])
    except Exception as exc:
        result["errors"].append(f"corp_radar:{type(exc).__name__}")

    # 4. ai_ir.json 狀態統計
    try:
        ir = fetch_json_opt(URL_AI_IR, timeout=20)
        if isinstance(ir, dict):
            result["ai_ir"]["checked_utc"] = ir.get("checked_utc")
            counts: dict[str, int] = {}
            for iss in (ir.get("issuers") or {}).values():
                if isinstance(iss, dict):
                    st = str(iss.get("status") or "unknown")
                    counts[st] = counts.get(st, 0) + 1
            result["ai_ir"]["status_counts"] = counts
    except Exception as exc:
        result["errors"].append(f"ai_ir:{type(exc).__name__}")

    out_path = os.path.join(out_dir, "news_digest.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return result


def is_alert_stock(row: dict[str, Any]) -> bool:
    """異動／有消息才列：單日漲跌逾 ±4%、土洋對作、外資賣投信接、注意或處置。"""
    d1 = row.get("d1")
    if d1 is not None and abs(d1) >= 4.0:
        return True
    tags = set(row.get("tags") or [])
    alert_tags = {"注意", "處置", "外資賣・投信接", "土洋對作"}
    return bool(tags & alert_tags)


def main() -> None:
    ap = argparse.ArgumentParser(description="每日財經晚報前置摘要與盤後快取計算工具")
    ap.add_argument("--out-dir", default="ev_work")
    ap.add_argument("--theme-ref", default="", help="版型參考 HTML 檔案路徑")
    ap.add_argument("--prev-report", default="", help="前一期晚報 HTML 檔案路徑（嚴禁大模型直接 Read）")
    ap.add_argument("--morning", default="", help="台股美股早報 HTML 檔案路徑")
    ap.add_argument("--industry", default="", help="PCB×CPO×散熱 產業日報 HTML 檔案路徑")
    ap.add_argument("--breadth", default="", help="台股均線多空廣度 HTML 檔案路徑")
    ap.add_argument("--taifex", default="", help="每日外資期貨未平倉 HTML 檔案路徑")
    ap.add_argument("--pulse-json", default="", help="本地 pulse_latest.json 路徑（選填，預設抓公開端點）")
    ap.add_argument("--pools-json", default="", help="選填：自訂 {pool_id: [codes]} JSON 檔")
    ap.add_argument("--skip-network", action="store_true", help="測試用：略過外部抓取，僅跑 HTML 抽取")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    digest_parts: list[str] = []
    extracted_pools: dict[str, list[str]] = {}

    theme_source = ensure_theme_parts(args.out_dir, args.theme_ref, args.prev_report)

    for role, label, fp in (
        ("prev", "前一期晚報摘要（供去重與補漏）", args.prev_report),
        ("morning", "今日台股美股早報（供早報回看）", args.morning),
        ("industry", "PCB×CPO×散熱 產業日報（供去重）", args.industry),
        ("breadth", "台股均線多空廣度（引用指標）", args.breadth),
        ("taifex", "每日外資期貨未平倉（引用指標）", args.taifex),
    ):
        if fp and os.path.exists(fp):
            txt, pools = parse_artifact_summary(fp, role=role)
            digest_parts.append(f"=== {label} ===\n{txt}")
            if role == "prev":
                extracted_pools.update(pools)
        elif fp:
            digest_parts.append(f"=== {label} ===\n未提供或檔案不存在：{fp}")

    if args.pools_json and os.path.exists(args.pools_json):
        with open(args.pools_json, "r", encoding="utf-8-sig") as f:
            extracted_pools.update(json.load(f))

    # 確保 3037 欣興與提示詞散熱／太空核心池即使初次沒舊表也能被算到
    extracted_pools.setdefault("s-pcb", ["3037"])
    if "3037" not in extracted_pools["s-pcb"]:
        extracted_pools["s-pcb"].insert(0, "3037")

    with open(os.path.join(args.out_dir, "digest.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(digest_parts) + "\n")

    if args.skip_network:
        print(json.dumps({"digest_bytes": len("\n\n".join(digest_parts).encode("utf-8")), "theme_source": theme_source, "pools": {k: len(v) for k, v in extracted_pools.items()}}, ensure_ascii=False))
        return

    # 下載公開底座資料（全部免權杖、高可靠 CDN）
    tw_bytes = fetch_bytes(URL_TWSE_CACHE, timeout=35)
    tw_days, tw_taiex, tw_nm, tw_t86 = load_twse_cache_bytes(tw_bytes)
    tw_dates = sorted(tw_days.keys())
    tw_latest = tw_dates[-1] if tw_dates else ""

    tp_obj = json.loads(gzip.decompress(fetch_bytes(URL_TPEX_CACHE, timeout=35)))
    tp_days_raw: dict[str, dict[str, list[float]]] = tp_obj.get("days") or {}
    tp_dates = sorted(tp_days_raw.keys())
    tp_nm: dict[str, str] = tp_obj.get("names") or {}
    # 抓最近 5 天上櫃三大法人
    tp_insti = fetch_tpex_insti_days(tp_dates[-5:])

    idx_ohlc = fetch_json_opt(URL_INDEX_OHLC, timeout=20) or {}
    if args.pulse_json and os.path.exists(args.pulse_json):
        with open(args.pulse_json, "r", encoding="utf-8-sig") as f:
            pulse = json.load(f)
    else:
        pulse = fetch_json_opt(URL_PULSE_PUBLIC, timeout=20) or {}

    alerts_mops = pulse.get("tw_alerts_mops") or {}
    notice_set = set(alerts_mops.get("notice") or [])
    punish_set = set(alerts_mops.get("punish") or [])

    # 僅抓輕量 1.7KB 大盤三大法人合計金額 (BFI82U) 與 0.9KB 大盤總成交額 (FMTQIK)
    bfi = fetch_json_opt(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&dayDate={tw_latest}&type=day", timeout=10) if tw_latest else None
    fmtq = fetch_json_opt(f"https://www.twse.com.tw/exchangeReport/FMTQIK?response=json&date={tw_latest}", timeout=10) if tw_latest else None

    pool_metrics: dict[str, list[dict[str, Any]]] = {}
    pool_summaries: dict[str, dict[str, Any]] = {}
    tables_html: dict[str, str] = {}

    for pid, codes in extracted_pools.items():
        rows = []
        for c in codes:
            m = compute_stock_metrics(
                c, tw_days, tw_dates, tw_nm, tw_t86,
                tp_days_raw, tp_dates, tp_nm, tp_insti,
                notice_set, punish_set,
            )
            if m:
                rows.append(m)
        pool_metrics[pid] = rows
        chgs = [r["d1"] for r in rows if r["d1"] is not None]
        pool_summaries[pid] = {
            "count": len(rows),
            "avg_d1": round(sum(chgs) / len(chgs), 2) if chgs else None,
            "up": sum(1 for x in chgs if x > 0),
            "down": sum(1 for x in chgs if x < 0),
        }
        tables_html[pid] = render_pool_table(rows)

    # 指數最新變化
    taiex_now = tw_taiex.get(tw_latest)
    taiex_prev = tw_taiex.get(tw_dates[-2]) if len(tw_dates) >= 2 else None
    otc_items = sorted((idx_ohlc.get("otc") or {}).items())
    otc_now = otc_items[-1][1][3] if otc_items else None
    otc_prev = otc_items[-2][1][3] if len(otc_items) >= 2 else None

    # 異動股精簡清單（對齊「異動／有消息才列」原則）
    alert_pool_items: dict[str, list[dict[str, Any]]] = {
        pid: [r for r in rows if is_alert_stock(r)]
        for pid, rows in pool_metrics.items()
    }
    news_digest = build_news_digest(args.out_dir)

    market_digest = {
        "generated_taipei": dt.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M"),
        "twse_latest": tw_latest,
        "tpex_latest": tp_dates[-1] if tp_dates else "",
        "pulse_generated": pulse.get("generated_at_taipei"),
        "taiex": {
            "close": taiex_now,
            "chg": round(taiex_now - taiex_prev, 2) if (taiex_now and taiex_prev) else None,
            "pct": round((taiex_now / taiex_prev - 1) * 100, 2) if (taiex_now and taiex_prev) else None,
        },
        "otc": {
            "close": otc_now,
            "chg": round(otc_now - otc_prev, 2) if (otc_now and otc_prev) else None,
            "pct": round((otc_now / otc_prev - 1) * 100, 2) if (otc_now and otc_prev) else None,
        },
        "bfi82u_data": (bfi or {}).get("data") if isinstance(bfi, dict) else None,
        "fmtqik_last": ((fmtq or {}).get("data") or [None])[-1] if isinstance(fmtq, dict) else None,
        "taifex": pulse.get("taifex"),
        "tw_alerts_mops_summary": {
            "notice_count": len(notice_set),
            "punish_count": len(punish_set),
            "mops_watchlist": alerts_mops.get("mops_watchlist"),
        },
        "pool_summaries": pool_summaries,
        "alert_pool_items": alert_pool_items,
        "pools": pool_metrics,
        "news_digest_summary": {
            "global_news_selected": news_digest["global_news"]["selected"],
            "industry_primary_selected": news_digest["industry_primary"]["selected"],
            "corp_radar_news_date": news_digest["corp_radar"]["news_date"],
            "errors": news_digest["errors"],
        },
    }
    with open(os.path.join(args.out_dir, "market_digest.json"), "w", encoding="utf-8") as f:
        json.dump(market_digest, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.out_dir, "tables.json"), "w", encoding="utf-8") as f:
        json.dump(tables_html, f, ensure_ascii=False)

    print(json.dumps({
        "twse_latest": tw_latest,
        "tpex_latest": tp_dates[-1] if tp_dates else "",
        "digest_bytes": os.path.getsize(os.path.join(args.out_dir, "digest.txt")),
        "theme_source": theme_source,
        "pool_summaries": pool_summaries,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
