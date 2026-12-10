"""台股漲跌雙百日報：均線多空廣度統計（併入 tw_double100.json 的 B 欄位）。

計算規則沿用「台股均線多空廣度」頁：
- 均線＝收盤價簡單移動平均（未還原除權息）；收盤價高於均線才算「線上」，等於均線算線下。
- 當日無成交的個股沿用前一筆收盤價；掛牌未滿 N 個交易日者不列入 N 日線統計（各均線分母不同）。
- 季線乖離率＝（加權指數收盤 − 60 日線）÷ 60 日線；≤ -10% 第一階警戒、≤ -17% 極端門檻。
- 等權重當日漲跌＝上市、上櫃普通股當日漲跌幅的簡單算術平均。
本模組只做計算，不連網；抓資料由 double100_fetch.py 負責。
"""
MAS = (5, 10, 20, 60, 120, 240)
QWARN = -10.0
QALERT = -17.0


def _ma(series, n):
    return sum(series[-n:]) / n if len(series) >= n else None


def stock_breadth(sessions, hist, days=20, stale=20):
    """sessions：由舊到新的交易日；hist[d]＝{code: [market, name, o, h, l, c, vol, amt, chg]}。
    回傳最近 days 個交易日、上市（tw）與上櫃（tp）各均線的 [線上家數, 有效家數]。"""
    n_s = len(sessions)
    first, market, closes = {}, {}, {}
    for j, d in enumerate(sessions):
        for code, r in hist[d].items():
            if code not in first:
                first[code] = j
                closes[code] = [None] * n_s
            closes[code][j] = r[5]
            market[code] = r[0]
    prefix = {}
    for code, arr in closes.items():
        last = None
        acc = [0.0]
        for j in range(n_s):
            if arr[j] is not None:
                last = arr[j]
            elif last is not None:
                arr[j] = last
            acc.append(acc[-1] + (arr[j] if arr[j] is not None else 0.0))
        prefix[code] = acc
    out_days = list(range(max(0, n_s - days), n_s))
    res = {'d': [sessions[j].strftime('%m/%d') for j in out_days], 'tw': {str(n): [] for n in MAS},
           'tp': {str(n): [] for n in MAS}}
    for j in out_days:
        cnt = {'tw': {n: [0, 0] for n in MAS}, 'tp': {n: [0, 0] for n in MAS}}
        for code, arr in closes.items():
            f = first[code]
            if f > j:
                continue
            # 最近 stale 個交易日內都沒有成交（多半已下市或長期停牌）就不列入
            seen_j = max((k for k in range(max(f, j - stale + 1), j + 1) if hist[sessions[k]].get(code)), default=None)
            if seen_j is None:
                continue
            mk = 'tw' if market[code] == 'TWSE' else 'tp'
            c = arr[j]
            age = j - f + 1
            for n in MAS:
                if age < n:
                    continue
                acc = prefix[code]
                ma = (acc[j + 1] - acc[j + 1 - n]) / n
                cnt[mk][n][1] += 1
                if c > ma + 1e-9:
                    cnt[mk][n][0] += 1
        for mk in ('tw', 'tp'):
            for n in MAS:
                res[mk][str(n)].append(cnt[mk][n])
    return res


def equal_weight(universe):
    out = {}
    for key, m in (('tw', '市'), ('tp', '櫃')):
        xs = [u['pct'] for u in universe if u['m'] == m]
        out[key] = dict(chg=round(sum(xs) / len(xs), 2) if xs else None, n=len(xs),
                        up=sum(x > 0 for x in xs), dn=sum(x < 0 for x in xs))
    return out


def ma_position(closes):
    """closes：由舊到新的收盤序列（最後一筆＝當日）。回傳各均線值、乖離與站上條數。"""
    c = closes[-1]
    ma, dev = {}, {}
    above = 0
    for n in MAS:
        v = _ma(closes, n)
        ma[str(n)] = round(v, 2) if v is not None else None
        dev[str(n)] = round((c / v - 1) * 100, 2) if v else None
        if v is not None and c > v + 1e-9:
            above += 1
    return dict(close=c, prev=closes[-2] if len(closes) > 1 else None, ma=ma, dev=dev, above=above)


def range_position(closes, n=240):
    xs = closes[-n:]
    hi, lo = max(xs), min(xs)
    return dict(hi=hi, lo=lo, pos=round((closes[-1] - lo) / (hi - lo) * 100, 1) if hi > lo else None, n=len(xs))


def quarter_alert(idx):
    qd = idx['dev'].get('60')
    if qd is None:
        return None
    ma60 = idx['ma']['60']
    if qd <= QALERT:
        return dict(level='danger', qdev=qd, ma60=ma60,
                    text=f'加權指數季線乖離 {qd:+.2f}%，已達 {QALERT:.0f}% 極端警示門檻，留意國安基金是否進場')
    if qd <= QWARN:
        dist = idx['close'] - ma60 * (1 + QALERT / 100)
        return dict(level='warn', qdev=qd, ma60=ma60, trigger=round(ma60 * (1 + QALERT / 100), 2), dist=round(dist, 2),
                    text=f'加權指數季線乖離 {qd:+.2f}%，已進入 {QWARN:.0f}% 修正警戒帶（距 {QALERT:.0f}% 門檻尚有約 {dist:,.0f} 點）')
    return dict(level=None, qdev=qd, ma60=ma60, warn_at=round(ma60 * (1 + QWARN / 100), 2),
                trigger=round(ma60 * (1 + QALERT / 100), 2), text='')


def regime(br, ti, ew):
    """與「台股均線多空廣度」頁相同的市場體制判讀。"""
    def pct(mk, n):
        a, v = br[mk][str(n)][-1]
        return a / v * 100 if v else 0.0
    tw20, tp20, tw5 = pct('tw', 20), pct('tp', 20), pct('tw', 5)
    ti_above20 = bool(ti['ma']['20'] and ti['close'] > ti['ma']['20'])
    ti_pct = (ti['close'] / ti['prev'] - 1) * 100 if ti.get('prev') else 0.0
    ew_tw = ew['tw']['chg']
    qd = ti['dev'].get('60')
    if tw20 >= 60 and tp20 >= 60:
        return dict(kind='spread', label='多頭全面擴散', desc='上市與上櫃站上月線皆逾 6 成，廣度共振偏多')
    if ti_above20 and (tw20 < 45 or (ew_tw is not None and (ti_pct - ew_tw) >= 0.8)):
        if ew_tw is not None and ti_pct < ew_tw - 0.5:
            return dict(kind='weak', label='權值領跌、廣度偏弱', desc='加權雖仍在月線之上，但當日權值跌幅深於等權且多數個股處於月線下')
        return dict(kind='narrow', label='拉權值撐盤（防分化）', desc='加權站在月線上但多數個股未跟上或等權大幅落後指數')
    if (qd is not None and qd <= QWARN) or (tw20 < 20 and tp20 < 20):
        return dict(kind='weak', label='修正趕底／偏弱警戒', desc='個股月線廣度偏低或季線負乖離擴大，留意止跌訊號')
    if (not ti_above20) and tw5 >= 50:
        return dict(kind='rebound', label='短線跌深轉強', desc='加權尚未站回月線，但過半上市個股已率先站上 5 日線')
    return dict(kind='neutral', label='震盪整理（多空拉鋸）', desc='指數與廣度位於中性區間，觀察主流資金延續性')


def stock_closes(sessions, hist, code):
    arr, last = [], None
    for d in sessions:
        r = hist[d].get(code)
        if r:
            last = r[5]
        if last is not None:
            arr.append(last)
    return arr


def build(sessions, hist, universe, index_ohlc, inst=None):
    """index_ohlc＝{'tw': [[date, o, h, l, c], ...], 'tp': [...]}（由舊到新，最後一筆＝當日）。"""
    br = stock_breadth(sessions, hist)
    ew = equal_weight(universe)
    idx = {}
    for mk, name in (('tw', '發行量加權股價指數'), ('tp', '櫃買指數')):
        rows = index_ohlc.get(mk) or []
        if len(rows) < 61:
            idx[mk] = None
            continue
        pos = ma_position([r[4] for r in rows])
        pos.update(name=name, ohlc=[[r[0].strftime('%y%m%d'), r[1], r[2], r[3], r[4]] for r in rows[-45:]])
        idx[mk] = pos
    alert = quarter_alert(idx['tw']) if idx.get('tw') else None
    reg = regime(br, idx['tw'], ew) if idx.get('tw') else None
    tsmc = None
    tc = stock_closes(sessions, hist, '2330')
    if len(tc) > 1:
        tsmc = ma_position(tc)
        tsmc.update(range_position(tc))
    by_close = sorted(universe, key=lambda u: -u['c'])[:2]
    kings = []
    for u in by_close:
        p = ma_position(stock_closes(sessions, hist, u['k']))
        p.update(k=u['k'], n=u['n'], m=u['m'], pct=u['pct'])
        kings.append(p)
    return dict(br=br, ew=ew, idx=idx, alert=alert, regime=reg, tsmc=tsmc, kings=kings, inst=inst,
                rules=dict(mas=list(MAS), qwarn=QWARN, qalert=QALERT))
