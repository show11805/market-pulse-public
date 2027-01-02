import json
import re
import time
from unicodedata import normalize
from datetime import datetime, timedelta, date
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen
from scripts.identified_http import identified_request
from scripts.report_calendar import calendar, plan, verify
from zoneinfo import ZoneInfo

now = datetime.now(ZoneInfo('Asia/Taipei'))
friday = now.date() - timedelta(days=(now.weekday() - 4) % 7)
if now.weekday() == 4 and now.hour < 18:
    friday -= timedelta(days=7)
monday = friday - timedelta(days=4)
cal = calendar()
start, dates = plan(monday, friday, cal)
closures = {}
for offset in range(5):
    day = monday + timedelta(days=offset)
    if day not in dates:
        key = str(day)
        closures[key] = (cal.get("causes") or {}).get(key) or ("臨時休市" if key in cal.get("extra", []) else "休市")
if closures:
    print("Confirmed closures:", sorted(closures))
if not dates:
    print("Confirmed closed week: retain last snapshot")
    raise SystemExit(0)
base = 'https://www.twse.com.tw/rwd/zh/'

def fetch(url):
    for attempt in range(3):
        try:
            with urlopen(identified_request(url), timeout=20) as response:
                result = json.load(response)
            if '沒有符合' in str(result.get('stat')) or (result.get('stat') == 'OK' and not result.get('data')):
                raise ValueError(f'TWSE data pending for expected session: {url}')
            if result.get('stat') != 'OK':
                raise ValueError(f'TWSE source error: {url}')
            return result
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))

def number(text):
    return Decimal(text.strip().replace(',', ''))

monthly = {}
for month in sorted({d.replace(day=1) for d in [start, *dates]}):
    url = f'{base}afterTrading/FMTQIK?date={month:%Y%m%d}&response=json'
    payload = fetch(url)
    fields = payload['fields']
    close_col = fields.index('發行量加權股價指數')
    turnover_col = fields.index('成交金額')
    for row in payload['data']:
        year, month_num, day = map(int, row[0].split('/'))
        traded = date(year + 1911, month_num, day)
        if start <= traded <= friday:
            if traded in monthly or traded.month != month.month or traded.year != month.year:
                raise ValueError(f'Duplicate or misplaced session: {traded}')
            monthly[traded] = {'date': traded.isoformat(), 'close': str(number(row[close_col])),
                               'turnover_twd': int(number(row[turnover_col])), 'market_source': url}

verify(monthly, start, dates)
previous = monthly[start]
daily = []
missing = []
for day in dates:
    entry = dict(monthly[day])
    url = f'{base}fund/BFI82U?dayDate={day:%Y%m%d}&type=day&response=json'
    try:
        payload = fetch(url)
        parts = re.search(r'(\d{2,4})年\s*(\d{1,2})月\s*(\d{1,2})日', payload.get('title', ''))
        if not parts:
            raise ValueError('Missing institutional report date')
        year, month_num, day_num = map(int, parts.groups())
        if date(year + 1911 if year < 1911 else year, month_num, day_num) != day:
            raise ValueError('Institutional report date mismatch')
        data = {re.sub(r'\s+', '', normalize('NFKC', row[0])): int(number(row[3])) for row in payload['data']}
        flows = dict(foreign=data['外資及陸資(不含外資自營商)'], trust=data['投信'],
                     dealers=data['自營商(自行買賣)'] + data['自營商(避險)'], total=data['合計'])
        if sum(flows[k] for k in ('foreign', 'trust', 'dealers')) != flows['total']:
            raise ValueError('Institutional total mismatch')
        entry.update(institutional_net_twd=flows, institutional_source=url)
    except (OSError, ValueError, KeyError, ArithmeticError) as exc:
        missing.append({'date': day.isoformat(), 'field': 'institutional_net_twd', 'reason': str(exc)})
    daily.append(entry)

if missing:
    raise ValueError(f'Incomplete institutional data, keeping previous snapshot: {missing}')
close = Decimal(daily[-1]['close'])
baseline = Decimal(previous['close'])
snapshot = dict(generated_at_taipei=now.isoformat(), week_start=monday.isoformat(),
                week_end=friday.isoformat(), last_session=str(dates[-1]), closures=closures, previous_session=previous, sessions=daily,
                weekly_points=str(close - baseline), weekly_percent=str(round((close / baseline - 1) * 100, 4)),
                missing=missing)
if not missing:
    snapshot['weekly_institutional_net_twd'] = {
        key: sum(row['institutional_net_twd'][key] for row in daily)
        for key in ('foreign', 'trust', 'dealers', 'total')}
Path('tw_weekly.json').write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(f'{monday} to {friday}: {len(daily)} trading dates, {len(missing)} missing institutional rows')
