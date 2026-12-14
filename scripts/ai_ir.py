"""Public investor relations releases. No portfolio information or full-text storage."""
import datetime as dt
import json, re, time, subprocess, pathlib, unicodedata, concurrent.futures as cf
from urllib.parse import urljoin, urlsplit, unquote
import requests
from bs4 import BeautifulSoup
from dateutil.parser import parse

# ticker, discovery page, historical reference release, publication, reporting month
COMPANIES = [
 [
  "MSFT",
  "https://www.microsoft.com/en-us/investor/default",
  "https://www.microsoft.com/en-us/investor/earnings/fy-2027-q1/press-release-webcast/",
  "2026-10-28",
  "2026-09"
 ],
 [
  "AMZN",
  "https://ir.aboutamazon.com/quarterly-results/default.aspx",
  "https://ir.aboutamazon.com/files/doc_earnings/2026/q3/earnings-result/AMZN-Q3-2026-Earnings-Release.pdf",
  "2026-10-29",
  "2026-09"
 ],
 [
  "GOOGL",
  "https://abc.xyz/investor/news/",
  "https://abc.xyz/investor/news/news-details/2026/Alphabet-Announces-Third-Quarter-2026-Results-2026-FCcqxfIfmh/default.aspx",
  "2026-10-28",
  "2026-09"
 ],
 [
  "META",
  "https://investor.atmeta.com/financials/",
  "https://investor.atmeta.com/investor-news/press-release-details/2026/Meta-Reports-Third-Quarter-2026-Results/default.aspx",
  "2026-10-21",
  "2026-09"
 ],
 [
  "ORCL",
  "https://investor.oracle.com/investor-news/",
  "https://www.oracle.com/news/announcement/q1fy27-earnings-release-2026-09-10/",
  "2026-09-10",
  "2026-08"
 ],
 [
  "D",
  "https://news.dominionenergy.com/press-releases/",
  "https://news.dominionenergy.com/press-releases/press-releases/2026/Dominion-Energy-Announces-Third-Quarter-2026-Results/default.aspx",
  "2026-10-30",
  "2026-09"
 ],
 [
  "DUK",
  "https://news.duke-energy.com/releases",
  "https://news.duke-energy.com/releases/duke-energy-reports-third-quarter-2026-financial-results",
  "2026-11-05",
  "2026-09"
 ],
 [
  "AEP",
  "https://www.aep.com/news/stories/",
  "https://www.aep.com/news/stories/view/12347/",
  "2026-10-28",
  "2026-09"
 ],
 [
  "VST",
  "https://investor.vistracorp.com/news",
  "https://investor.vistracorp.com/2026-11-06-Vistra-Reports-Third-Quarter-2026-Results",
  "2026-11-06",
  "2026-09"
 ],
 [
  "PWR",
  "https://investors.quantaservices.com/news-events/press-releases",
  "https://investors.quantaservices.com/news-events/press-releases/detail/407/quanta-services-reports-third-quarter-2026-results",
  "2026-10-29",
  "2026-09"
 ],
 [
  "EME",
  "https://emcorgroup.com/investor-relations/press-releases",
  "https://emcorgroup.com/application/files/4217/9321/1316/Final_Press_Release_-_09.30.26.pdf",
  "2026-10-29",
  "2026-09"
 ],
 [
  "FIX",
  "https://investors.comfortsystemsusa.com/news-releases",
  "https://investors.comfortsystemsusa.com/news-releases/news-release-details/comfort-systems-usa-reports-third-quarter-2026-results",
  "2026-10-22",
  "2026-09"
 ],
 [
  "VRT",
  "https://investors.vertiv.com/financials/quarterly-results/default.aspx",
  "https://investors.vertiv.com/news/news-details/2026/Vertiv-Reports-Strong-Third-Quarter-2026-with-Net-Sales-Growth-of-61-Organic-Orders-Growth-over-100-and-Diluted-EPS-Growth-of-91-Adjusted-Diluted-EPS-Growth-of-78-Raises-Full-Year-2026-Guidance-Across-All-Key-Metrics/",
  "2026-10-28",
  "2026-09"
 ],
 [
  "ETN",
  "https://www.eaton.com/us/en-us/company/investor-relations.html",
  "https://www.eaton.com/us/en-us/company/news-insights/news-releases/2026/eaton-reports-record-third-quarter-2026-results.html",
  "2026-11-03",
  "2026-09"
 ],
 [
  "DELL",
  "https://investors.delltechnologies.com/financial-information/financial-results",
  "https://www.dell.com/en-us/newsroom/announcements/dell-technologies-delivers-third-quarter-fiscal-2027-financial-results",
  "2026-11-24",
  "2026-10"
 ],
 [
  "HPE",
  "https://investors.hpe.com/financial",
  "https://www.hpe.com/us/en/newsroom/press-release/2026/11/hpe-reports-fiscal-2026-fourth-quarter-results.html",
  "2026-11-23",
  "2026-10"
 ],
 [
  "SMCI",
  "https://ir.supermicro.com/financials/quarterly-results/default.aspx",
  "https://ir.supermicro.com/news/news-details/2026/Supermicro-Announces-First-Quarter-of-Fiscal-Year-2027-Financial-Results/",
  "2026-11-03",
  "2026-09"
 ],
 [
  "NVDA",
  "https://investor.nvidia.com/financial-info/financial-reports/",
  "https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-Third-Quarter-Fiscal-2027/default.aspx",
  "2026-11-17",
  "2026-10"
 ],
 [
  "AMD",
  "https://ir.amd.com/news-events/press-releases",
  "https://ir.amd.com/news-events/press-releases/detail/1303/amd-reports-third-quarter-2026-financial-results",
  "2026-11-03",
  "2026-09"
 ],
 [
  "EQIX",
  "https://investor.equinix.com/financial-information",
  "https://investor.equinix.com/sec-filings/all-sec-filings/content/0001101239-26-000178/a991eqix-q326xpr.htm",
  "2026-10-28",
  "2026-09"
 ],
 [
  "DLR",
  "https://investor.digitalrealty.com/financials/quarterly-results",
  "https://investor.digitalrealty.com/news-releases/news-release-details/digital-realty-reports-third-quarter-2026-results",
  "2026-10-29",
  "2026-09"
 ],
 [
  "CRWV",
  "https://investors.coreweave.com/financials/quarterly-results/",
  "https://investors.coreweave.com/news/news-details/2026/CoreWeave-Reports-Strong-Third-Quarter-2026-Results/",
  "2026-11-10",
  "2026-09"
 ]
]
PATH = pathlib.Path("ai_ir.json")
NOW=dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
TODAY=(NOW+dt.timedelta(hours=8)).date()
STAMP=NOW.isoformat()
HEADERS={'User-Agent':'MarketPulsePublic/1.0 (+https://github.com/show11805/market-pulse-public)'}
RESULT=re.compile(r'\b(?:reports?|reported|reporting|announces?|announced|delivers?|releases?|posts?|results|earnings|financial highlights)\b',re.I)
PREVIEW=re.compile(r'\b(?:to (?:announce|report|release|post|host|discuss|hold)|will (?:announce|report|release|post|host|discuss|hold)|sets? (?:the )?date|schedules?|upcoming|preliminary|notice of|earnings call details|earnings date|announces? (?:the )?date)\b',re.I)
QUARTER=re.compile(r'\b(?:q[1-4]|[1-4]q|first quarter|second quarter|third quarter|fourth quarter|quarterly|year end|full year|fiscal year|quarter|earnings|annual results)\b',re.I)
TOPIC=re.compile(r'data ?cent|artificial intelligence|\bAI\b|capital expenditure|backlog|capacity|new region|gigawatt|GPU|electric load|hyperscal|infrastructure|financing|power supply',re.I)
DATE=re.compile(r'\b(?:20\d{2}[-/]\d{1,2}[-/]\d{1,2}|[01]?\d/[0-3]?\d/20\d\d|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[A-Za-z]*\.?\s+\d{1,2},?\s+20\d\d)\b',re.I)

def clean(s): return ' '.join(unicodedata.normalize('NFKC',s).split())
def iso(s):
    try: return parse(s.replace('Sept.','Sep'),fuzzy=False).date()
    except (ValueError,OverflowError): return None
def result_title(s):
    s=clean(re.sub('[-_/]+',' ',s))
    return bool(RESULT.search(s) and QUARTER.search(s) and not PREVIEW.search(s))
def permalink(u): return u.split('#')[0].split('?')[0].rstrip('/').lower()
def allowed(u,hosts):
    p=urlsplit(u)
    return p.scheme=='https' and not p.username and p.hostname and (p.hostname in hosts or p.hostname.endswith('.q4cdn.com') or p.hostname.endswith('.q4inc.com')) and not p.port and len(u)<600
def read(url,hosts):
    for _ in range(5):
        if not allowed(url,hosts): raise ValueError('off-site')
        with requests.get(url,headers=HEADERS,timeout=(6,17),stream=True,allow_redirects=False) as r:
            if r.is_redirect:
                url=urljoin(url,r.headers['Location'])
                continue
            r.raise_for_status()
            b=bytearray()
            for block in r.iter_content(65536):
                b.extend(block)
                if len(b)>16000000: raise ValueError('size')
            return bytes(b)
    raise ValueError('redirect')
def soup(b): return BeautifulSoup(b,'html.parser')
ALTERNATES={
 'FIX':['https://investors.comfortsystemsusa.com/node/18736/pdf','https://investors.comfortsystemsusa.com/static-files/f07e16c4-c593-4a69-bc0e-4b6e68bd05d9'],
 'ETN':['https://www.eaton.com/content/dam/eaton/company/investor-relations/quarterly-earnings/filings/2026/q3/q3-2026-earnings-complete.pdf'],
 'DLR':['https://www.digitalrealty.com/about/newsroom/press-releases/3391849/digital-realty-reports-third-quarter-2026-results','https://investor.digitalrealty.com/node/30866/pdf']
}

def supplemental(base,hosts):
    import xml.etree.ElementTree as ET
    out={}
    for path in ['/sitemap.xml','/rss/PressRelease.aspx?LanguageId=1']:
        try:
            root=ET.fromstring(read(urljoin(base,path),hosts))
            rows=[(e.text or '', '') for e in root.findall('.//{*}loc')]
            rows.extend((e.findtext('link') or '',e.findtext('title') or '') for e in root.iter('item'))
            for u,title in rows:
                label=clean(title or unquote(urlsplit(u).path).replace('-',' '))
                if not allowed(u,hosts) or not result_title(label) or not re.search(r'20(?:2[6-9]|3[0-9])',u+title): continue
                if not re.search('quarter|results|earnings',label,re.I): continue
                out[permalink(u)]=(u,label[:260])
            if out: break
        except Exception: continue
    def rank(pair):
        s=' '.join(pair).lower()
        year=max(re.findall(r'20[23][0-9]',s),default='0000')
        q=max([n for n,w in enumerate(('first','second','third','fourth'),1) if w in s or 'q'+str(n) in s] or [0])
        return year,q
    return dict(sorted(out.items(),key=lambda kv:rank(kv[1]),reverse=True)[:4])

def discover(base,hosts):
    page=soup(read(base,hosts))
    out={}
    for a in page.select('a[href]'):
        u=urljoin(base,a.get('href')).split('#')[0]
        if not allowed(u,hosts) or permalink(u)==permalink(base): continue
        title=clean(a.get_text(' ',strip=True) or a.get('title',''))
        slug=unquote(urlsplit(u).path).replace('-',' ')
        if PREVIEW.search(title+' '+slug): continue
        if not (result_title(title) or result_title(slug) or TOPIC.search(title)): continue
        if len(title)<8 and len(slug)<25: continue
        if not re.search(r'20\d\d|/detail|/view/|/release|/stories|\.pdf|/earnings/|/news/',u,re.I): continue
        out[permalink(u)]=(u,title[:260])
    return out

def published_period(text,published):
    for m in re.finditer(r'(?:quarter|months?|period|year)\s+(?:ended|ending)\s+(?:on )?(.{5,34})',text,re.I):
        z=DATE.search(m[1])
        if z:
            d=iso(z[0])
            if d and 0<=(published-d).days<=115: return d.strftime('%Y-%m')
    return None

def release(url,hosts,hint='',ref=None):
    b=read(url,hosts)
    if b.startswith(b'%PDF'):
        text=clean(subprocess.run(['pdftotext','-f','1','-l','3','-','-'],input=b,capture_output=True,timeout=12,check=True).stdout.decode('utf8','replace'))
        title=hint or text[:150]
        meta=[]
    else:
        doc=soup(b)
        title=clean(' '.join(x.get_text(' ',strip=True) for x in doc.select('h1, title, .module-news-details_headline')))[:280] or hint
        meta=[el.get('content') or el.get('datetime') for el in doc.select('meta[property="article:published_time"],meta[name="date"],time[datetime]')]
        for el in doc.select('nav,footer,script,style,header'): el.decompose()
        text=clean(doc.get_text(' ',strip=True))
    if len(text)<80 or re.search(r'page not found|access denied|just a moment|request rejected|robot check|captcha',title,re.I): raise ValueError('no article')
    if PREVIEW.search(title+' '+hint): raise ValueError('preview')
    pub=None
    for v in [x[:10] for x in meta if x]+DATE.findall(text[:1800]):
        d=iso(v)
        if d and d<=TODAY and d.year>=2025: pub=d;break
    if ref:
        pub=dt.date.fromisoformat(ref[0])
        if not (re.search('earnings|results|revenue|financial|quarter',text+' '+title,re.I) and str(pub.year) in text+title): raise ValueError('unconfirmed')
    if not pub: raise ValueError('undated')
    evidence=bool(re.search(r'revenue|earnings per share|net (?:income|sales)|diluted EPS|operating income|earnings release PDF|net loss',text,re.I))
    is_result=bool(ref or (result_title(title+' '+hint) and evidence))
    period=ref[1] if ref else published_period(text,pub) if is_result else None
    links=[]
    if not b.startswith(b'%PDF'):
        for a in doc.select('a[href]'):
            u=urljoin(url,a['href']).split('#')[0]
            if allowed(u,hosts) and '.pdf' in u.lower() and re.search('earnings|release|financial|results',a.get_text(' ')+' '+u,re.I) and u not in links: links.append(u)
    return dict(title=clean(title or hint)[:220],url=url,published=str(pub),period_month=period,kind='results' if is_result else 'news',period_basis='reviewed_reference' if ref else 'issuer_text' if period else None,documents=links[:3],checked_utc=STAMP)

def compare(period,filing,fact,checked,unknown=False):
    if not period: return 'unverified'
    if not filing or not fact: return 'missing'
    if min(filing,fact)<period: return 'behind'
    if not checked or unknown: return 'unverified'
    return 'matched_observed'

def process(row):
    t,base,seed,when,month=row
    hosts={urlsplit(u).hostname for u in (base,seed)}
    alternates=ALTERNATES.get(t,[])
    hosts.update(urlsplit(u).hostname for u in alternates)
    old=prior.get(t,{})
    records={permalink(x['url']):x for x in old.get('items',[]) if allowed(x['url'],hosts)}
    errors=[]
    try: candidates=discover(base,hosts)
    except Exception as e:
        candidates={}
        errors.append('index:'+type(e).__name__)
    if not any(result_title(u+' '+h) for u,h in candidates.values()):
        candidates={**supplemental(base,hosts),**candidates}
    if t=='DLR':
        try: candidates.update(discover('https://www.digitalrealty.com/about/newsroom/press-releases',hosts))
        except Exception: pass
    live=len(candidates)
    key=permalink(seed)
    recent=[(u,h) for k,(u,h) in candidates.items() if k!=key and not re.search(r'/20(?:0\d|1\d|2[0-4])/',u)]
    ranked=sorted(recent,key=lambda x:result_title(x[1]+' '+x[0]),reverse=True)
    group=[(seed,'')]+ranked[:5]+[x for x in ranked[5:] if TOPIC.search(x[1])][:2]
    for url,hint in group:
        k=permalink(url)
        if k!=key and k in records and records[k].get('checked_utc','')[:10]==STAMP[:10]: continue
        time.sleep(.4)
        try:
            entry=release(url,hosts,hint,(when,month) if k==key else None)
            records[k]=entry
        except Exception as e:
            errors.append(('reference' if k==key else 'item')+':'+type(e).__name__+str(getattr(getattr(e,'response',None),'status_code','')))
    if not records.get(key,{}).get('checked_utc')==STAMP:
        for u in alternates:
            try:
                alt=release(u,hosts,'',(when,month))
                alt['period_basis']='issuer_backup'
                records[permalink(u)]=alt
                break
            except Exception as e: errors.append('backup:'+type(e).__name__)
    items=sorted(records.values(),key=lambda r:r['published'],reverse=True)
    results=[x for x in items if x['kind']=='results' and x.get('period_month')]
    best=max(results,key=lambda x:(x['period_month'],x['published'],x.get('checked_utc','')),default=None)
    if not best or best['period_month']<month:
        best=dict(period_month=month,published=when,url=seed,period_basis='reference_only')
    filing=infra['sources']['filings_'+t]
    fact=infra['sources']['facts_'+t]
    fdata=filing.get('data') or {}
    metrics=(fact.get('data') or {}).get('metrics',{})
    fd=max([x.get('period','')[:7] for x in fdata.get('documents',[]) if x['form'].split('/')[0] in ('10-Q','10-K') and x.get('period')],default=None)
    per={k:max(x['end'][:7] for x in values) for k,values in metrics.items() if values}
    md=max(per.values(),default=None)
    period=best['period_month']
    uncertain=any(x['kind']=='results' and not x.get('period_month') and x['published']>=best['published'] for x in items)
    checked=bool(live and best['period_basis']!='reference_only' and not errors and (TODAY-dt.date.fromisoformat(best['published'])).days<115 and filing['state']=='ok' and fact['state']=='ok')
    if best['period_basis']=='reference_only': checked=False
    status=compare(period,fd,md,checked,uncertain or any(v<period for v in per.values()))
    if best['period_basis']=='reference_only': status='unverified'
    return dict(index=base,index_candidates=live,errors=errors,latest_known=best,latest_filing_month=fd,latest_metric_month=md,metric_months=per,lagging_metrics=[k for k,v in per.items() if v<period],filing_source=filing['state'],fact_source=fact['state'],status=status,needs_review=uncertain or not checked,items=items[:25])

def main():
    global infra,prior
    infra=json.loads(pathlib.Path('ai_infrastructure.json').read_text())
    prior=json.loads(PATH.read_text())['issuers'] if PATH.exists() else {}
    symbols=[x[0] for x in COMPANIES]
    assert len(set(symbols))==len(symbols)==22 and set(symbols)==set(' '.join(infra['segments'].values()).split())
    assert compare('2026-09','2026-06','2026-09',True)=='behind'
    assert compare('2026-09','2026-09','2026-09',False)=='unverified'
    assert compare('2026-09','2026-09',None,True)=='missing'
    assert compare('2026-09','2026-09','2026-09',True)=='matched_observed'
    assert not result_title('ABC to announce third quarter earnings') and result_title('ABC reports third quarter results')
    assert published_period('quarter ended September 30, 2026',dt.date(2026,10,25))=='2026-09'
    with cf.ThreadPoolExecutor(5) as pool: data=dict(zip(symbols,pool.map(process,COMPANIES)))
    terms={'behind':'已公告未完整入庫','missing':'缺申報或財務資料','unverified':'待核實','matched_observed':'已觀測期別一致'}
    lines=['# AI 資料中心｜企業財報新鮮度','',f'檢查時間（台灣）{NOW.astimezone(dt.timezone(dt.timedelta(hours=8))):%Y-%m-%d %H:%M}　｜　財務快照（UTC）{infra["collected_utc"]}','','以公司公告的報表截止月份比對申報和財務指標。僅比較現有資料，單一指標已到期不代表全部已到期。','歷史基準連結供核對，無法即時讀取時不視為本次下載成功。','','| 公司 | 已知公告日 | 財報年月 | 申報年月 | 數值年月 | 比對結果 | 官網取得 |','|---|---|---|---|---|---|---|']
    for t,v in data.items():
        a=v['latest_known']
        read=sum(x['checked_utc']==STAMP for x in v['items'])
        origin='僅歷史基準' if a['period_basis']=='reference_only' else '上次紀錄' if a.get('checked_utc')!=STAMP else '官網備援' if a['period_basis']=='issuer_backup' else '官網原文'
        print(t,v['status'],v['index_candidates'],read,v['errors'],flush=True)
        lines.append(f"| [{t}]({v['index']}) | [原文 {a['published']}]({a['url']}) | {a['period_month']} | {v['latest_filing_month'] or '缺'} | {v['latest_metric_month'] or '缺'} | {terms[v['status']]} | {origin} · {read} 筆 · {'需補查' if v['needs_review'] else '已掃描'} |")
    out=dict(version=1,checked_utc=STAMP,financial_snapshot_utc=infra['collected_utc'],issuers=data)
    assert all(len({permalink(x['url']) for x in v['items']})==len(v['items']) for v in data.values())
    if not any(x['checked_utc']==STAMP for v in data.values() for x in v['items']): raise SystemExit('No IR data read, keep prior file')
    PATH.write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n')
    pathlib.Path('AI_IR.md').write_text('\n'.join(lines)+'\n')
    for status in terms:
        tickers=[t for t,v in data.items() if v['status']==status]
        if tickers and status!='matched_observed':print('::warning::'+terms[status]+' '+','.join(tickers))
if __name__=='__main__': main()
