#!/usr/bin/env python3
"""每日財經晚報靜態組裝工具：合併 theme_head.txt + body.html + tables.json + theme_tail.txt 成完整深色 HTML。"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re

from evening_prep import DEFAULT_THEME_HEAD, DEFAULT_THEME_TAIL

TAIPEI_TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Taipei")

ALIAS_MAP = {
    "@@PCB@@": "s-pcb",
    "@@HEAT@@": "s-heat",
    "@@CPO@@": "s-cpo",
    "@@SRV@@": "s-srv",
    "@@CHIP@@": "s-chip",
    "@@SPACE@@": "s-space",
}


def assemble_html(
    theme_head: str,
    body_html: str,
    theme_tail: str,
    tables: dict[str, str] | None = None,
    cutoff_taipei: str = "",
) -> str:
    """組合完整 HTML 並自動帶入資料截止時間與表格佔位符。"""
    cutoff = cutoff_taipei or dt.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")
    body = body_html.strip()
    body = body.replace("@@CUTOFF@@", cutoff)
    tbl = tables or {}
    for k, html_tbl in tbl.items():
        body = body.replace(f"@@{k}@@", html_tbl)
    for alias, real_key in ALIAS_MAP.items():
        if alias in body and real_key in tbl:
            body = body.replace(alias, tbl[real_key])

    leftover = re.findall(r"@@[A-Za-z0-9_\-]+@@", body)
    if leftover:
        raise ValueError(f"尚有未替換佔位符：{leftover}")

    head = theme_head.strip()
    head = re.sub(r"<title[^>]*>.*?</title>", "<title>每日財經晚報</title>", head, flags=re.S | re.I)
    if "<title>" not in head.lower():
        head = "<title>每日財經晚報</title>\n" + head

    tail = theme_tail.strip()
    if "<body" in body.lower():
        # 若 body_html 已含 <body>...</body>，插入字級 script 至 </body> 前
        if tail and tail not in body:
            body = re.sub(r"</body>", f"{tail}\n</body>", body, count=1, flags=re.I)
        return f"<!doctype html>\n<html lang=\"zh-Hant\">\n<head>\n{head}\n</head>\n{body}\n</html>\n"

    return (
        "<!doctype html>\n<html lang=\"zh-Hant\">\n"
        f"<head>\n{head}\n</head>\n"
        f"<body>\n{body}\n{tail}\n</body>\n</html>\n"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="組裝每日財經晚報完整 HTML")
    ap.add_argument("--work-dir", default="ev_work")
    ap.add_argument("--body", default="body.html")
    ap.add_argument("--out", default="index.html")
    ap.add_argument("--cutoff", default="")
    args = ap.parse_args()

    head_p = os.path.join(args.work_dir, "theme_head.txt")
    tail_p = os.path.join(args.work_dir, "theme_tail.txt")
    tables_p = os.path.join(args.work_dir, "tables.json")

    if os.path.exists(head_p):
        with open(head_p, "r", encoding="utf-8") as f:
            head = f.read().strip() or DEFAULT_THEME_HEAD
    else:
        head = DEFAULT_THEME_HEAD
    if os.path.exists(tail_p):
        with open(tail_p, "r", encoding="utf-8") as f:
            tail = f.read().strip() or DEFAULT_THEME_TAIL
    else:
        tail = DEFAULT_THEME_TAIL
    with open(args.body, "r", encoding="utf-8") as f:
        body = f.read()
    tables = {}
    if os.path.exists(tables_p):
        with open(tables_p, "r", encoding="utf-8") as f:
            tables = json.load(f)

    full = assemble_html(head, body, tail, tables=tables, cutoff_taipei=args.cutoff)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(full)
    print(json.dumps({"out": args.out, "bytes": len(full.encode("utf-8")), "chars": len(full)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
