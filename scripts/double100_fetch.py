"""台股漲跌雙百日報：GitHub 雲端資料抓取（只讀公開資料，不含任何私密資料）。

輸出：
  tw_double100.json         當日完整資料（行情、排名、K 線、資金流向、新聞原始標題）
  tw_double100_status.json  每次執行狀態（ok / holiday / weekend / fail＋原因）
快取：.rank-quotes/YYYY-MM-DD.json.gz（與雙週漲跌榜共用同一格式）
"""
import gzip
import json
import os
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Asia/Taipei')
TW = 'https://www.twse.com.tw/rwd/zh/'
OTC = 'https://www.tpex.org.tw/www/zh-tw/'
NOW = datetime.now(TZ)
T = date.fromisoformat(os.environ['TARGET_DATE']) if os.environ.get('TARGET_DATE') else NOW.date()
OUT = Path('tw_double100.json')
STATUS = Path('tw_double100_status.json')
CACHE = Path('.rank-quotes')
CACHE.mkdir(exist_ok=True)
BARS = 370
IND = {'01': '水泥', '02': '食品', '03': '塑膠', '04': '紡織纖維', '05': '電機機械', '06': '電器電纜',
       '08': '玻璃陶瓷', '09': '造紙', '10': '鋼鐵', '11': '橡膠', '12': '汽車', '14': '建材營造',
       '15': '航運', '16': '觀光餐旅', '17': '金融保險', '18': '貿易百貨', '19': '綜合', '20': '其他',
       '21': '化學', '22': '生技醫療', '23': '油電燃氣', '24': '半導體', '25': '電腦及週邊', '26': '光電',
       '27': '通信網路', '28': '電子零組件', '29': '電子通路', '30': '資訊服務', '31': '其他電子',
       '32': '文化創意', '33': '農業科技', '34': '電子商務', '35': '綠能環保', '36': '數位雲端',
       '37': '運動休閒', '38': '居家生活', '80': '管理股票'}
TW_TYPES = ['01', '02', '03', '04', '05', '06', '08', '09', '10', '11', '12', '14', '15', '16', '17', '18',
            '19', '20', '21', '22', '23', '24', '25', '26', '27', '28', '29', '30', '31', '35', '36', '37', '38']
_last = 0.0


def status(state, message='', **extra):
    STATUS.write_text(json.dumps(dict(date=T.isoformat(), state=state, message=message,
                                      generated_at_taipei=datetime.now(TZ).isoformat(timespec='seconds'), **extra),
                                 ensure_ascii=False, indent=1), encoding='utf-8')


def fetch(url, kind='json', gap=2.5, tries=3):
    global _last
    for attempt in range(tries):
        time.sleep(max(0, gap - (time.monotonic() - _last)))
        _last = time.monotonic()
        try:
            req = Request(url, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36',
                                        'Accept': 'application/json, text/xml, */*'})
            with urlopen(req, timeout=25) as r:
                raw = r.read()
            return json.loads(raw) if kind == 'json' else raw.decode('utf-8', 'replace')
        except (OSError, ValueError):
            if attempt == tries - 1:
                raise RuntimeError(f'無法讀取 {url}') from None
            time.sleep(4 * (attempt + 1))


def roc(v):
    y, m, d = map(int, v.strip().replace('年', '/').replace('月', '/').removesuffix('日').split('/'))
    return date(y + 1911 if y < 1911 else y, m, d)


def num(v):
    return float(re.sub('<[^>]*>', '', str(v)).strip().replace(',', '').replace('−', '-'))


def is_stock(code):
    return bool(re.fullmatch(r'[1-9]\d{3}', code)) and not code.startswith('91')


def twse_table(data, key):
    return next((t for t in data.get('tables', []) if key in t.get('title', '')), None)


def parse_quotes(day, listed, otc_json):
    """回傳 {code: [market, name, o, h, l, c, vol, amt, change]}，與雙週漲跌榜快取相同格式（上市 change 另存）。"""
    lt = twse_table(listed, '每日收盤行情')
    ot = otc_json['tables'][0]
    result, tw_change = {}, {}
    for market, rows, cols in [('TWSE', lt['data'], [5, 6, 7, 8, 2, 4]), ('TPEx', ot['data'], [4, 5, 6, 2, 8, 9])]:
        added = 0
        for row in rows:
            code = row[0].strip()
            if not is_stock(code):
                continue
            try:
                vals = [num(row[c]) for c in cols]
                if vals[3] <= 0 or vals[4] <= 0:
                    continue
                chg = num(row[3]) if market == 'TPEx' else None
            except (ValueError, TypeError):
                continue
            if market == 'TWSE':
                sign = re.sub('<[^>]*>', '', str(row[9])).strip()
                try:
                    mag = num(row[10])
                except (ValueError, TypeError):
                    mag = 0.0
                tw_change[code] = -mag if '-' in sign else (mag if '+' in sign else (0.0 if mag == 0 else None))
            if code in result:
                raise ValueError(f'{day} 代號重複 {code}')
            result[code] = [market, row[1].strip(), *vals, chg]
            added += 1
        if added < 500:
            raise ValueError(f'{day} {market} 行情不完整：只有 {added} 檔')
    return result, tw_change


def quotes(day):
    f = CACHE / f'{day}.json.gz'
    if f.exists():
        with gzip.open(f, 'rt', encoding='utf-8') as s:
            return json.load(s)
    listed = fetch(f'{TW}afterTrading/MI_INDEX?date={day:%Y%m%d}&type=ALLBUT0999&response=json')
    if listed.get('date') != day.strftime('%Y%m%d'):
        raise ValueError(f'證交所回傳日期不符 {day}')
    o = fetch(f'{OTC}afterTrading/dailyQuotes?date={day:%Y%%2F%m%%2F%d}&type=EW&response=json')
    result, _ = parse_quotes(day, listed, o)
    with gzip.open(f, 'wt', encoding='utf-8') as out:
        json.dump(result, out, ensure_ascii=False, separators=(',', ':'))
    return result


def calendar(start, end):
    days = {}
    m = start.replace(day=1)
    while m <= end:
        data = fetch(f'{TW}afterTrading/FMTQIK?date={m:%Y%m%d}&response=json')
        for row in data.get('data', []):
            d = roc(row[0])
            if start <= d <= end:
                days[d] = num(row[4])
        m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    return sorted(days)


def index_history(taiex_row):
    """加權（證交所 MI_5MINS_HIST）與櫃買（櫃買中心 inx）近 14 個月每日開高低收，由舊到新。"""
    out = {'tw': {}, 'tp': {}}
    m = (T.replace(day=1) - timedelta(days=420)).replace(day=1)
    while m <= T:
        try:
            j = fetch(f'{TW}TAIEX/MI_5MINS_HIST?date={m:%Y%m%d}&response=json', gap=1.5)
            for r in j.get('data') or []:
                d = roc(r[0])
                if d <= T:
                    out['tw'][d] = [d, num(r[1]), num(r[2]), num(r[3]), num(r[4])]
        except (RuntimeError, ValueError, IndexError):
            pass
        try:
            j = fetch(f'{OTC}indexInfo/inx?date={m:%Y%%2F%m%%2F%d}&response=json', gap=1.5)
            for r in ((j.get('tables') or [{}])[0].get('data') or []):
                d = date.fromisoformat(r[0].strip().replace('/', '-'))
                if d <= T:
                    out['tp'][d] = [d, num(r[1]), num(r[2]), num(r[3]), num(r[4])]
        except (RuntimeError, ValueError, IndexError):
            pass
        m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    if T not in out['tw'] and taiex_row:
        c = num(taiex_row[1])
        out['tw'][T] = [T, None, None, None, c]
    return {k: [v[d] for d in sorted(v)] for k, v in out.items()}


def inst_totals():
    """上市三大法人買賣超（證交所 BFI82U，億元）。"""
    inst = None
    try:
        j = fetch(f'{TW}fund/BFI82U?dayDate={T:%Y%m%d}&type=day&response=json')
        rows = {r[0].strip(): num(r[3]) / 1e8 for r in j.get('data') or []}
        if rows:
            dealer = sum(v for k, v in rows.items() if k.startswith('自營商'))
            foreign = sum(v for k, v in rows.items() if k.startswith('外資及陸資'))
            trust = next((v for k, v in rows.items() if k.startswith('投信')), 0.0)
            total = next((v for k, v in rows.items() if k.startswith('合計')), foreign + trust + dealer)
            inst = dict(date=T.isoformat(), scope='上市', foreign=round(foreign, 2), trust=round(trust, 2),
                        dealer=round(dealer, 2), total=round(total, 2))
    except (RuntimeError, ValueError, IndexError, TypeError):
        pass
    return inst


def breadth_block(sessions, hist, uni, taiex_row):
    import double100_breadth as br
    idx = index_history(taiex_row)
    return br.build(sessions, hist, uni, idx, inst=inst_totals())


def main():
    if T.weekday() >= 5:
        status('weekend', '週末不出刊')
        return 0
    # 1. 當日上市行情（休市判斷）
    listed = fetch(f'{TW}afterTrading/MI_INDEX?date={T:%Y%m%d}&type=ALLBUT0999&response=json')
    lt = twse_table(listed, '每日收盤行情')
    if listed.get('stat') != 'OK' or not lt or not lt.get('data'):
        sched = {}
        try:
            sched = fetch(f'{TW}holidaySchedule/holidaySchedule?response=json')
        except RuntimeError:
            pass
        status('holiday', '證交所當日無收盤行情（休市或尚未公布）', twse_stat=listed.get('stat'),
               holiday_hit=[r for r in sched.get('data', []) if T.strftime('%Y-%m-%d') in str(r) or
                            f'{T.year-1911}{T:%m%d}' in str(r)])
        return 0
    # 2. 當日上櫃行情（最多等 40 分鐘）
    #    連不上或回應異常時也進入等待重試，不直接失敗
    otc_err = ''
    for i in range(9):
        try:
            otc_json = fetch(f'{OTC}afterTrading/dailyQuotes?date={T:%Y%%2F%m%%2F%d}&type=EW&response=json')
        except RuntimeError as e:
            otc_json, otc_err = {}, str(e)
            print(f'[第 {i + 1}/9 次] {otc_err}，5 分鐘後重試', flush=True)
        if otc_json.get('tables') and len(otc_json['tables'][0].get('data') or []) > 500:
            break
        if i == 8:
            raise RuntimeError(otc_err or '櫃買中心當日行情 40 分鐘內仍未公布')
        time.sleep(300)
    today, tw_change = parse_quotes(T, listed, otc_json)
    with gzip.open(CACHE / f'{T}.json.gz', 'wt', encoding='utf-8') as out:
        json.dump(today, out, ensure_ascii=False, separators=(',', ':'))

    # 3. 大盤數字（原始表格保留給雲端驗證）
    idx_tbl = next((t for t in listed['tables'] if any(r and '發行量加權股價指數' in str(r[0]) for r in t.get('data') or [])), None)
    taiex_row = next((r for r in idx_tbl['data'] if '發行量加權股價指數' in str(r[0])), None) if idx_tbl else None
    breadth_tbl = next((t for t in listed['tables'] if '漲跌證券數' in t.get('title', '')), None)
    stat_tbl = next((t for t in listed['tables'] if '大盤統計' in t.get('title', '')), None)
    market = dict(twse_index_row=taiex_row, twse_breadth=breadth_tbl, twse_stats=stat_tbl)
    for key, url in [('tpex_highlight', f'{OTC}afterTrading/highlight?date={T:%Y%%2F%m%%2F%d}&response=json'),
                     ('tpex_index_month', f'{OTC}indexInfo/inx?date={T:%Y%%2F%m%%2F%d}&response=json')]:
        try:
            market[key] = fetch(url)
        except RuntimeError as e:
            market[key] = {'error': str(e)}

    # 4. 產業對照
    industry = {}
    for t in TW_TYPES:
        d = fetch(f'{TW}afterTrading/MI_INDEX?date={T:%Y%m%d}&type={t}&response=json', gap=0.9)
        for tb in d.get('tables', []):
            if tb.get('fields') and tb['fields'][0] == '證券代號':
                for r in tb.get('data', []):
                    industry[r[0].strip()] = IND[t]
    try:
        for r in fetch('https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O'):
            c = str(r.get('SecuritiesCompanyCode', '')).strip()
            ic = str(r.get('SecuritiesIndustryCode', '')).strip().zfill(2)
            if c and ic in IND:
                industry.setdefault(c, IND[ic])
    except RuntimeError:
        pass

    # 5. 交易日與歷史行情（快取）
    sessions = calendar(T - timedelta(days=620), T)
    if not sessions or sessions[-1] != T:
        sessions = [d for d in sessions if d < T] + [T]
    sessions = sessions[-(BARS + 12):]
    hist = {}
    for d in sessions:
        hist[d] = today if d == T else quotes(d)
    chart_days = sessions[-BARS:]

    # 6. 當日樣本與排名
    uni = []
    for code, r in today.items():
        mkt, name, o, h, l, c, vol, amt, chg = r
        chg = tw_change.get(code) if mkt == 'TWSE' else chg
        if chg is None or name.endswith('-DR'):
            continue
        prev = c - chg
        if prev <= 0:
            continue
        uni.append(dict(k=code, n=name, m='市' if mkt == 'TWSE' else '櫃', i=industry.get(code, '其他'),
                        o=o, h=h, l=l, c=c, chg=round(chg, 4), pct=round(chg / prev * 100, 2),
                        vol=round(vol / 1000), amt=round(amt / 1e8, 2), amt_raw=amt))
    if sum(u['m'] == '市' for u in uni) < 800 or sum(u['m'] == '櫃' for u in uni) < 600:
        raise ValueError(f'樣本不足：{len(uni)}')
    up = sorted(uni, key=lambda u: (-u['pct'], u['k']))[:100]
    dn = sorted(uni, key=lambda u: (u['pct'], u['k']))[:100]
    picks = [('up', i + 1, u) for i, u in enumerate(up)] + [('dn', i + 1, u) for i, u in enumerate(dn)]

    # 7. 資金流向 F
    rows = {}
    for u in uni:
        g = rows.setdefault(u['i'], [0.0, 0.0, 0.0, 0, 0, 0])
        k = 0 if u['pct'] > 0 else (1 if u['pct'] < 0 else 2)
        g[k] += u['amt_raw'] / 1e8
        g[3 + k] += 1
    tot = round(sum(u['amt_raw'] for u in uni) / 1e8, 1)
    frows = sorted([[n, round(a, 2), round(b, 2), round(c, 2), x, y, z] for n, (a, b, c, x, y, z) in rows.items()],
                   key=lambda r: -(r[1] - r[2]))
    hdays = sessions[-11:]
    ind_hist = {}
    for j, d in enumerate(hdays):
        prevd = sessions[sessions.index(d) - 1]
        net = {}
        for code, r in hist[d].items():
            c = r[5]
            if d == T:
                ch = tw_change.get(code) if r[0] == 'TWSE' else r[8]
            elif r[0] == 'TPEx' and r[8] is not None:
                ch = r[8]
            else:
                p = hist[prevd].get(code)
                ch = (c - p[5]) if p else None
            if ch is None:
                continue
            name = industry.get(code)
            if not name:
                continue
            v = r[7] / 1e8 * (1 if ch > 0 else (-1 if ch < 0 else 0))
            net[name] = net.get(name, 0.0) + v
        for name in set(list(net) + list(ind_hist)):
            ind_hist.setdefault(name, [0.0] * len(hdays))[j] = round(net.get(name, 0.0), 2)
    F = dict(tot=tot, rows=frows, hist=dict(d=[d.strftime('%m/%d') for d in hdays], ind=ind_hist),
             hist_note='當日以交易所漲跌判斷；先前上市日以前一交易日收盤比較（除權息日可能有微小誤差）')

    # 8. 200 檔 K 線、均線、創高
    D = [d.strftime('%y%m%d') for d in chart_days]
    pos = {d: i for i, d in enumerate(chart_days)}
    CH, S = {}, []
    near3 = T - timedelta(days=92)
    for side, rank, u in picks:
        code = u['k']
        bars = [(d, hist[d][code]) for d in chart_days if code in hist[d]]
        idxs = [pos[d] for d, _ in bars]
        contiguous = idxs == list(range(idxs[0], idxs[0] + len(idxs)))
        CH[code] = dict(s=idxs[0], g=None if contiguous else idxs,
                        o=[b[2] for _, b in bars], h=[b[3] for _, b in bars], l=[b[4] for _, b in bars],
                        c=[b[5] for _, b in bars], v=[round(b[6] / 1000) for _, b in bars])
        closes = CH[code]['c']
        ma = [round(sum(closes[-n:]) / n, 2) if len(closes) >= n else None for n in (5, 10, 20, 60, 240)]
        bull = int(all(x is not None for x in ma[:4]) and ma[0] > ma[1] > ma[2] > ma[3])
        bear = int(all(x is not None for x in ma[:4]) and ma[0] < ma[1] < ma[2] < ma[3])
        direction = 1 if u['chg'] > 0 else (-1 if u['chg'] < 0 else 0)
        streak = direction if direction else 1
        if direction:
            for i in range(len(closes) - 2, 0, -1):
                step = closes[i] - closes[i - 1]
                if (direction > 0 and step > 0) or (direction < 0 and step < 0):
                    streak += direction
                else:
                    break
        r20 = round((closes[-1] / closes[-21] - 1) * 100, 2) if len(closes) > 20 else None
        r60 = round((closes[-1] / closes[-61] - 1) * 100, 2) if len(closes) > 60 else None
        S.append(dict(side=side, rank=rank, k=code, n=u['n'], m=u['m'], i=u['i'], c=u['c'], chg=u['chg'],
                      pct=u['pct'], vol=u['vol'], amt=u['amt'], streak=streak, ma=ma, bull=bull, bear=bear,
                      r20=r20, r60=r60, limit=int(abs(u['pct']) >= 9.5),
                      prev_close_exchange=round(u['c'] - u['chg'], 4),
                      prev_close_chart=closes[-2] if len(closes) > 1 else None))

    # 8.5 均線多空廣度、等權重、大盤與台積電、股王股后、法人一行（失敗不影響雙百本體）
    try:
        B = breadth_block(sessions, hist, uni, taiex_row)
    except Exception as e:
        traceback.print_exc()
        B = dict(error=f'{type(e).__name__}: {e}')

    # 9. 上市以來最高價（證交所／櫃買歷年最高價；雅虎月線備援；都失敗才只用 370 日內最高並標註）
    def yearly_highs(code, listed_tw):
        highs, srcs = [], []
        if listed_tw:
            try:
                j = fetch(f'{TW}afterTrading/FMNPTK?stockNo={code}&response=json')
                rows = (j.get('tables') or [{}])[0].get('data') or j.get('data') or []
                hv = [num(r[4]) for r in rows if len(r) > 4 and str(r[4]).strip() not in ('', '--')]
                if hv:
                    highs.append(max(hv)); srcs.append('證交所')
            except Exception:
                pass
        try:
            j = fetch(f'{OTC}statistics/yearlyStock?code={code}&response=json')
            rows = (j.get('tables') or [{}])[0].get('data') or []
            hv = [num(r[5]) for r in rows if len(r) > 5 and str(r[5]).strip() not in ('', '--')]
            if hv:
                highs.append(max(hv)); srcs.append('櫃買')
        except Exception:
            pass
        if not highs:
            try:
                sfx = '.TW' if listed_tw else '.TWO'
                j = fetch(f'https://query1.finance.yahoo.com/v8/finance/chart/{code}{sfx}?range=max&interval=1mo', gap=0.35, tries=2)
                hv = [x for x in j['chart']['result'][0]['indicators']['quote'][0]['high'] if x is not None]
                if hv:
                    highs.append(max(hv)); srcs.append('雅虎月線')
            except Exception:
                pass
        return (max(highs) if highs else None), '、'.join(srcs)

    for s in S:
        code = s['k']
        monthly, src = yearly_highs(code, s['m'] == '市')
        ch = CH[code]
        dates = [chart_days[i] for i in (ch['g'] or range(ch['s'], ch['s'] + len(ch['c'])))]
        daily_high = max(ch['h'])
        all_high = max(daily_high, monthly or 0)
        recent = [(h, d) for h, d in zip(ch['h'], dates) if d >= near3]
        rh, rd = max(recent) if recent else (0, None)
        ath = int(bool(recent) and rh >= all_high * 0.999)
        s.update(ath=ath, ath_date=rd.isoformat() if ath else '', ath_price=rh if ath else 0,
                 off_high=round((s['c'] / all_high - 1) * 100, 2), all_high=all_high,
                 high_basis=(src + '歷年最高＋日線') if monthly else '僅近 370 個交易日（歷年最高價未取得）')

    # 10. 新聞（谷歌新聞 RSS 原始標題，雲端再判讀）
    def rss(q):
        url = f'https://news.google.com/rss/search?q={quote(q)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant'
        try:
            xml = fetch(url, kind='text', gap=0.4, tries=2)
        except RuntimeError:
            return None
        items = []
        for it in re.findall(r'<item>(.*?)</item>', xml, re.S):
            title = re.search(r'<title>(.*?)</title>', it, re.S)
            pub = re.search(r'<pubDate>(.*?)</pubDate>', it, re.S)
            src = re.search(r'<source[^>]*>(.*?)</source>', it, re.S)
            link = re.search(r'<link>(.*?)</link>', it, re.S)
            try:
                pd = parsedate_to_datetime(pub.group(1)).astimezone(TZ)
            except Exception:
                continue
            if pd.date() < T - timedelta(days=8):
                continue
            t = re.sub(r'<!\[CDATA\[|\]\]>', '', title.group(1)).strip() if title else ''
            t = t.replace('&amp;', '&').replace('&quot;', '"').replace('&#39;', "'")
            items.append(dict(t=t, src=(src.group(1).strip() if src else ''), at=pd.isoformat(timespec='minutes'),
                              url=(link.group(1).strip() if link else '')))
        items.sort(key=lambda x: x['at'], reverse=True)
        return items[:10]

    news, news_fail = {}, 0
    for s in S:
        q = re.sub(r'-KY|-創|\*', '', s['n']).strip() + ' ' + s['k']
        got = rss(q)
        if got is None:
            news_fail += 1
            got = []
        news[s['k']] = got
    md = f'{T.month}月{T.day}日'
    market_news = {q: rss(q) or [] for q in [f'台股 {md} 收盤', f'台股 今日 {md}', f'櫃買 {md} 收盤', '台股 盤後 族群']}

    payload = dict(generated_at_taipei=datetime.now(TZ).isoformat(timespec='seconds'), date=T.isoformat(),
                   market=market, S=S, D=D, CH=CH, F=F, B=B, news=news, market_news=market_news,
                   universe=[{k: v for k, v in u.items() if k != 'amt_raw'} for u in uni],
                   counts=dict(twse=sum(u['m'] == '市' for u in uni), tpex=sum(u['m'] == '櫃' for u in uni),
                               news_fail=news_fail, high_full_history=sum(not s['high_basis'].startswith('僅') for s in S)))
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    status('ok', '資料完整', **payload['counts'])
    print(json.dumps(payload['counts'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        traceback.print_exc()
        status('fail', f'{type(e).__name__}: {e}')
        sys.exit(1)
