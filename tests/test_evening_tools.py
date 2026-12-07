import json
import os
import re
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
sys.path.insert(0, SCRIPTS_DIR)

import evening_prep as ep  # noqa: E402
import evening_assemble as ea  # noqa: E402


class TestEveningTools(unittest.TestCase):
    def test_unwrap_and_extract_theme(self):
        wrapped = (
            '<!doctype html><html><head><style>:root{color-scheme:light;}</style></head><body>'
            '<cowritten-artifact-html>'
            '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">'
            '<title>版型參考｜PCB 產業日報（舊版，勿刪）</title>'
            '<style>:root{--bg:#0e1319;--ink:#e7ecf1;}</style></head>'
            '<body><main><h1>測試</h1></main>'
            '<script>const x=1;</script>'
            '<script>document.querySelectorAll(".sizer button").forEach(()=>{});</script>'
            '</body></html>'
            '</cowritten-artifact-html></body></html>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            ref_path = os.path.join(tmp, "ref.html")
            with open(ref_path, "w", encoding="utf-8") as f:
                f.write(wrapped)
            head_p, tail_p = ep.extract_theme_parts(ref_path, tmp)
            with open(head_p, "r", encoding="utf-8") as f:
                head = f.read()
            with open(tail_p, "r", encoding="utf-8") as f:
                tail = f.read()
            self.assertIn("<title>每日財經晚報</title>", head)
            self.assertIn("--bg:#0e1319", head)
            self.assertNotIn("color-scheme:light", head)
            self.assertIn("sizer", tail)

    def test_parse_artifact_summary_and_pools(self):
        sample_html = (
            '<!doctype html><html><head><title>每日財經晚報</title></head><body><main>'
            '<h1>每日財經晚報｜2026年12月07日</h1>'
            '<p class="edition">資料截止：2026-12-06 20:15（台北）</p>'
            '<section id="s-pcb"><h2>PCB 與載板</h2>'
            '<div class="item"><h3>欣興擴產新聞</h3><p>詳細內文...</p></div>'
            '<table><thead><tr><th>代號</th><th>收盤</th></tr></thead>'
            '<tbody><tr><td>3037 欣興</td><td>788</td></tr><tr><td>6274 台燿</td><td>740</td></tr></tbody></table>'
            '</section>'
            '<section id="s-tp"><h2>目標價調整</h2>'
            '<table><tr><td>3037 欣興</td><td>花旗</td><td>980</td></tr></table></section>'
            '<section id="s-heat"><h2>散熱</h2><div class="item">今日無新報導</div></section>'
            '</main></body></html>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            hp = os.path.join(tmp, "prev.html")
            with open(hp, "w", encoding="utf-8") as f:
                f.write(sample_html)
            txt, pools = ep.parse_artifact_summary(hp)
            self.assertIn("資料截止：2026-12-06 20:15", txt)
            self.assertIn("3037", pools.get("s-pcb", []))
            self.assertIn("6274", pools.get("s-pcb", []))
            self.assertNotIn("2026", pools.get("s-pcb", []))
            self.assertIn("今日無新報導", txt)

    def test_compute_stock_metrics_and_divergence(self):
        tw_dates = ["20261201", "20261202", "20261203", "20261204", "20261205", "20261207"]
        tw_days = {
            "20261201": {"3037": [650.0, 1e9]},
            "20261202": {"3037": [660.0, 1e9]},
            "20261203": {"3037": [670.0, 1e9]},
            "20261204": {"3037": [680.0, 1e9]},
            "20261205": {"3037": [700.0, 1e9]},
            "20261207": {"3037": [742.0, 2.5e9]},  # +6.0% 且創近期新高
        }
        tw_t86 = {
            "20261207": {"3037": [-600000.0, 800000.0, 10000.0, 210000.0]}  # 外資賣600張、投信買800張
        }
        m = ep.compute_stock_metrics(
            "3037", tw_days, tw_dates, {"3037": "欣興"}, tw_t86,
            {}, [], {}, {}, {"3037"}, set(),
        )
        self.assertIsNotNone(m)
        assert m is not None
        self.assertEqual(m["close"], 742.0)
        self.assertEqual(m["d1"], 6.0)
        self.assertEqual(m["f1"], -600)
        self.assertEqual(m["t1"], 800)
        self.assertIn("注意", m["tags"])
        self.assertIn("外資賣・投信接", m["tags"])

        tbl = ep.render_pool_table([m])
        self.assertIn("3037", tbl)
        self.assertIn("外資賣・投信接", tbl)

    def test_assemble_html_replaces_placeholders(self):
        full = ea.assemble_html(
            "<title>舊標題</title><style>:root{--bg:#0e1319;}</style>",
            "<main><p>@@CUTOFF@@</p><section id=\"s-pcb\">@@PCB@@</section></main>",
            "<script>/* sizer */</script>",
            tables={"s-pcb": "<table><tr><td>3037</td></tr></table>"},
            cutoff_taipei="2026-12-07 20:35",
        )
        self.assertIn("<title>每日財經晚報</title>", full)
        self.assertIn("2026-12-07 20:35", full)
        self.assertIn("<table><tr><td>3037</td></tr></table>", full)
        self.assertNotIn("@@", full)

    def test_security_no_private_urls_or_keys(self):
        secret_pat = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|ghp_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,}|sk-ant-[0-9A-Za-z\-_]+|claude\.ai/artifact/|claude\.ai/project/)")
        for dirpath, dirnames, filenames in os.walk(ROOT_DIR):
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
            for fn in filenames:
                if fn.endswith((".py", ".yml", ".yaml", ".md", ".txt", ".js")):
                    fp = os.path.join(dirpath, fn)
                    if os.path.abspath(fp) == os.path.abspath(__file__):
                        continue
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        self.assertIsNone(secret_pat.search(f.read()), f"偵測到疑似私密或金鑰字串於 {fp}")


if __name__ == "__main__":
    unittest.main()
