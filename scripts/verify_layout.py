#!/usr/bin/env python3
"""每日財經晚報版面自動檢查腳本：同時驗證 390px / 1280px 與標準 / 特大字級（跳過 sr-only 等隱藏元素以免誤報）。"""
from __future__ import annotations

import argparse
import os
import sys

CHECK_JS = """() => {
  const vw = window.innerWidth;
  const bodyBg = getComputedStyle(document.body).backgroundColor;
  const bodyInk = getComputedStyle(document.body).color;
  const parseRgb = (s) => (s.match(/\\d+/g) || [0,0,0]).slice(0,3).map(Number);
  const lum = (s) => {
    const [r,g,b] = parseRgb(s).map(v => v / 255);
    return 0.2126*r + 0.7152*g + 0.0722*b;
  };
  const bgLum = lum(bodyBg);
  const inkLum = lum(bodyInk);
  const docOverflow = document.documentElement.scrollWidth > vw + 1;
  const badNodes = [];
  for (const el of document.querySelectorAll('h1,h2,h3,p,a,button,li,section,.stat,.item,.tbl-wrap,.tblwrap,table,pre,code,img,svg')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
    if (cs.clip === 'rect(0px, 0px, 0px, 0px)' || el.classList.contains('sr-only')) continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 2 || r.height <= 2) continue;
    const tblBox = el.closest('.tbl-wrap, .tblwrap');
    if (tblBox && tblBox !== el && getComputedStyle(tblBox).overflowX === 'auto') continue;  // 可橫向捲動表格內部不計入全頁溢出
    if (r.right > vw + 2 || r.left < -2) {
      badNodes.push(el.tagName + (el.className ? '.' + String(el.className).trim().split(/\\s+/)[0] : '') + ':' + (el.textContent || '').trim().slice(0, 20) + `(right=${Math.round(r.right)}>vw=${vw})`);
    }
  }
  return { vw, bgLum: +bgLum.toFixed(3), inkLum: +inkLum.toFixed(3), docOverflow, badCount: badNodes.length, badNodes: badNodes.slice(0, 5) };
}"""


def verify(html_path: str) -> list[str]:
    from playwright.sync_api import sync_playwright  # type: ignore

    url = "file://" + os.path.abspath(html_path)
    issues: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for label, width, height in (("mobile", 390, 844), ("desktop", 1280, 800)):
                page = browser.new_page(viewport={"width": width, "height": height})
                page.goto(url, wait_until="domcontentloaded")
                for scale in ("1", "1.3"):
                    page.evaluate(f"document.documentElement.style.setProperty('--scale', '{scale}')")
                    res = page.evaluate(CHECK_JS)
                    if res["bgLum"] > 0.25 or res["inkLum"] < 0.45:
                        issues.append(f"{label} scale={scale} 非深色底淺色字 (bg={res['bgLum']}, ink={res['inkLum']})")
                    if res["docOverflow"] or res["badCount"] > 0:
                        issues.append(f"{label} scale={scale} 版面溢出: overflow={res['docOverflow']} nodes={res['badNodes']}")
                page.close()
        finally:
            browser.close()
    return issues


def main() -> None:
    ap = argparse.ArgumentParser(description="檢查晚報 HTML 排版與深色主題是否正確")
    ap.add_argument("html", help="待檢查之 index.html 路徑")
    args = ap.parse_args()
    issues = verify(args.html)
    if issues:
        for it in issues:
            print("FAIL:", it)
        sys.exit(2)
    print("LAYOUT_OK")


if __name__ == "__main__":
    main()
