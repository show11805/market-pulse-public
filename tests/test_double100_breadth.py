import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import double100_breadth as br  # noqa: E402


def make_sessions(n):
    d, out = date(2025, 1, 1), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


class TestBreadth(unittest.TestCase):
    def setUp(self):
        self.s = make_sessions(260)
        self.hist = {}
        for j, d in enumerate(self.s):
            day = {
                '1101': ['TWSE', '漲股', 0, 0, 0, 10 + j, 1000, 1e8, 1],      # 一路上漲：全部線上
                '1102': ['TWSE', '跌股', 0, 0, 0, 500 - j, 1000, 1e8, -1],    # 一路下跌：全部線下
                '6101': ['TPEx', '新股', 0, 0, 0, 50.0, 1000, 1e8, 0],        # 平盤：等於均線算線下
            }
            if j < 250:
                del day['6101']
            if j % 7 == 3:
                del day['1101']  # 無成交日沿用前一筆收盤
            self.hist[d] = day

    def test_counts_and_valid_denominators(self):
        res = br.stock_breadth(self.s, self.hist)
        self.assertEqual(len(res['d']), 20)
        self.assertEqual(res['tw']['5'][-1], [1, 2])
        self.assertEqual(res['tw']['240'][-1], [1, 2])
        self.assertEqual(res['tp']['5'][-1], [0, 1])     # 上市第 10 天，5 日線有效、價格不變算線下
        self.assertEqual(res['tp']['20'][-1], [0, 0])    # 未滿 20 日不列入

    def test_quarter_alert_and_regime(self):
        closes = [44000.0] * 60 + [38800.0]
        idx = br.ma_position(closes)
        a = br.quarter_alert(idx)
        self.assertEqual(a['level'], 'warn')
        far = br.quarter_alert(br.ma_position([44000.0] * 60 + [36000.0]))
        self.assertEqual(far['level'], 'danger')
        b = {'tw': {str(n): [[30, 100]] for n in br.MAS}, 'tp': {str(n): [[30, 100]] for n in br.MAS}}
        ew = {'tw': {'chg': 1.0}}
        self.assertEqual(br.regime(b, idx, ew)['kind'], 'weak')

    def test_build(self):
        uni = [dict(k='1101', n='漲股', m='市', c=269.0, pct=0.4), dict(k='1102', n='跌股', m='市', c=241.0, pct=-0.4)]
        ohlc = [[d, 1, 2, 0.5, 100 + j] for j, d in enumerate(self.s)]
        out = br.build(self.s, self.hist, uni, {'tw': ohlc, 'tp': ohlc})
        self.assertEqual(out['kings'][0]['k'], '1101')
        self.assertEqual(out['idx']['tw']['above'], 6)
        self.assertEqual(out['ew']['tw']['up'], 1)
        self.assertEqual(len(out['idx']['tw']['ohlc']), 45)


if __name__ == '__main__':
    unittest.main()
