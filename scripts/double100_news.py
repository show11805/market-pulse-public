"""Enrich the validated snapshot only after the close processing window."""
from double100_fetch import T, TZ, OUT, fetch, quote, parsedate_to_datetime, re, timedelta, json, Path


def enrich(payload):
    S = payload['S']
    assert payload['date'] == str(T) and len({r['k'] for r in S}) == 200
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

    if news_fail == len(S):
        raise RuntimeError('RSS unavailable')
    payload.update(news=news, market_news=market_news, news_status='manual')
    payload['counts']['news_fail'] = news_fail
    return payload


if __name__ == '__main__':
    if OUT.exists():
        data = json.loads(OUT.read_text())
        if data['date'] == str(T):
            Path('tw_double100.json').write_text(json.dumps(enrich(data), ensure_ascii=False, separators=(',', ':'), allow_nan=False))
