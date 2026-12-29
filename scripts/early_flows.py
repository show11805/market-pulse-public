import json, re, time
from concurrent.futures import ThreadPoolExecutor
from double100_fetch import TW, OTC, T, fetch, Path

def flows(d,m):
    tw=m=='市'
    url=(f'{TW}fund/T86?response=json&date={d:%Y%m%d}&selectType=ALLBUT0999' if tw else
         f'{OTC}insti/dailyTrade?date={d:%Y%%2F%m%%2F%d}&type=Daily&sect=AL&response=json')
    data=fetch(url,tries=2)
    assert data['date']==d.strftime('%Y%m%d') and data['stat'].lower()=='ok'
    t=data if tw else data['tables'][0]
    fields=t['fields']
    if tw:
        assert len(fields)==19 and '外陸資買賣超' in fields[4] and '投信買賣超' in fields[10] and '自營商買賣超' in fields[11]
    else:
        assert len(fields)==24 and all('買賣超股數' in fields[i] for i in [4,13,22,23])
        assert t['date']==f'{d.year-1911}/{d:%m/%d}'
    res={}
    for r in t['data']:
        k=r[0].strip()
        if not re.fullmatch('[0-9]{4}',k):continue
        def val(i):return int(str(r[i]).replace(',','').strip())
        a,b,c,z=(4,10,11,18) if tw else (4,13,22,23)
        assert len(r)==len(fields) and k not in res
        f,p,s,total=map(val,[a,b,c,z])
        assert f==val(2)-val(3) and p==val(b-2)-val(b-1) and f+p+s==total
        res[k]=[f,p,s]
    assert len(res)>500
    return url,res

def update():
    path = Path('tw_early_flows.json')
    cache = json.loads(path.read_text()) if path.exists() else {}
    if cache and max(cache) > str(T):
        return
    current = cache.get(str(T), {})
    def read(m):
        start = time.monotonic()
        try:
            return flows(T, m)[1]
        except Exception as exc:
            print('pending', m, type(exc).__name__)
        finally:
            print('TIMING', m, round(time.monotonic()-start, 2))
    with ThreadPoolExecutor(max_workers=2) as pool:
        work = {m:pool.submit(read,m) for m in ('市','櫃') if m not in current}
        for m, task in work.items():
            rows = task.result()
            if rows:
                current[m] = rows
    if current:
        cache[str(T)] = current
        path.write_text(json.dumps({k:cache[k] for k in sorted(cache)[-5:]}, separators=(',',':'), sort_keys=True))


if __name__ == '__main__':
    update()
