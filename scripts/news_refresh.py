"""Existing news-refresh workflow implementation. No secrets; only public headlines."""
import datetime as dt, email.utils, html, hashlib, json, os, re, tempfile, urllib.parse as up, urllib.request as ur, xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from practical_news import enrich
UTC=dt.timezone.utc
SOURCES=[
 ('Банк России','https://www.cbr.ru/rss/eventrss','cbr.ru'),
 ('Банк России','https://www.cbr.ru/rss/RssPress','cbr.ru'),
 ('Социальный фонд России','https://sfr.gov.ru/rss.xml','sfr.gov.ru'),
 ('Минтруд России','https://mintrud.gov.ru/rss','mintrud.gov.ru'),
 ('ФНС России (Москва)','https://www.nalog.gov.ru/rn77/rss/','nalog.gov.ru'),
 ('ФНС России (Пермский край)','https://www.nalog.gov.ru/rn59/rss/','nalog.gov.ru'),
 ('Коммерсантъ','https://www.kommersant.ru/RSS/news.xml','kommersant.ru'),
 ('Интерфакс','https://www.interfax.ru/rss','interfax.ru'),
 ('РБК','https://rssexport.rbc.ru/rbcnews/news/30/full.rss','rbc.ru')]
OFFICIAL={'cbr.ru','sfr.gov.ru','nalog.gov.ru','government.ru','mintrud.gov.ru','genproc.gov.ru'}
ALLOWED=OFFICIAL|{'kommersant.ru','interfax.ru','rbc.ru'}
TOPICS=[
 ('Пенсии и выплаты',r'пенси|пособи|больничн|страхов.{0,15}стаж|контакт-центр|социальн.{0,30}(?:выплат|поддерж)|материнск.{0,20}капитал|единовременн.{0,20}выплат|детск.{0,20}выплат|индексаци.{0,20}(?:пенси|выплат)',9,30),
 ('Работа и зарплата',r'зарплат|мрот|оплат.{0,15}труд|занятост|рын.{0,10}труд|ваканси|подработ|безработ|трудоустрой|трудов.{0,20}(?:кодекс|прав|договор)',8,21),
 ('Налоги и права',r'налог|ндфл|самозанят|вычет|льгот|потребител.{0,16}прав|закон.{0,35}(?:граждан|физлиц|выплат|семь|пенси|работ|кредит)',8,30),
 ('Банки и сбережения',r'мфо|микрофинанс|долг.{0,15}за[её]мщик|вклад|депозит|ключев.{0,15}ставк|ипотек|кредит|банковск.{0,20}(?:карт|перевод|счет|сч[её]т)|сбережени|цифров.{0,15}рубл|кешб[эе]к|кэшб[эе]к|мошенник|кредитн.{0,20}истори',7,21),
 ('Цены и экономия',r'цен[аыуеой].{0,35}(?:продукт|бензин|жиль|машин|автомобил|товар|услуг)|стоимост.{0,35}(?:машин|автомобил|продукт|проезд|жиль)|инфляц|тариф|жкх|жку|экономи.{0,12}ден|потребительск.{0,15}цен',7,14),
]
PROHIBIT=re.compile(r'оборон|военн|армии|войн|боев|атак|бомб|обстрел|террор|оружи|наркот|убийств|изнасил|порно|алкогол|водк|дивиденд|криптобирж|нба|футбол|хокке|нхл|губернатор.{0,20}следовател|хищени|уехавш.{0,35}академик|дореволюцион|сверхприбыл|нефтяни|геополит|санкци|украин|нато|в германии|в иране|выдач.{0,30}ипотек|соцфонд.{0,20}фамили|страхов.{0,20}взнос.{0,20}работодат|воспитанник|цирков|субсиди.{0,35}работодател|расход.{0,25}компани|кредитовани.{0,20}(?:компани|экономик)|корпоративн.{0,25}кредит|кредит.{0,15}мсп|кредитн.{0,15}рейтинг|делистинг|денежн.{0,15}масс|график периодов усреднени|квалифицированн.{0,25}бюро|прогнозы нейросетей|вечном налоге|макропруденциал',re.I)
ACTION=re.compile(r'с\s+\d|вступ|измен|повыс|сниз|индексац|продлил|увелич|досроч|срок|как получ|решен|утверд|принял закон|компенсац|огранич|предупред|защит|сохранил',re.I)

# An archive is historical, not a catalogue of active offers. Multi-source events,
# past announcements, price quotes, and unverifiable offers must not be promoted.
HOME_EXCLUDE=re.compile(r'пресс-конференци|вебинар|состоится|мероприятие|подал.{0,30}иск|криминал|колони|суд.{0,15}приговор|наледь|приднестров|узбекистан|асакабанк|бахрейн|япони|в сша|еврозон|китай|париж|openai|старлинк|starlink|рейтинг|поблагодарил|потанин|дореволюцион|предприяти.{0,20}радиоэлектроник|нефтепродукт|бпла|некредитн.{0,20}финансов|лицензи.{0,25}небанков|бюро кредитных историй.{0,30}квалифицирован|ценов.{0,25}ожидани.{0,30}предприяти|фонд.{0,20}капиталу|кредитовани.{0,20}застройщик',re.I)
VOLATILE=re.compile(r'(?:ставк|доходност|услови).{0,45}(?:вклад|депозит)|(?:вклад|депозит).{0,45}(?:ставк|доходност|услови)',re.I)
EVENT_DATE=re.compile(r'(?P<day>\d{1,2})\s+(?P<month>января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+(?P<year>20\d{2}))?',re.I)
MONTH={m:i for i,m in enumerate('января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(),1)}
def date_cutoff(title,date):
 if not re.search(r'состоится|пресс-конференци|вебинар|до\s+\d|не позднее\s+\d|по\s+\d',title,re.I):return None
 m=EVENT_DATE.search(title)
 if not m:return None
 month=MONTH[m['month'].lower()]; year=int(m['year'] or date.year)
 if not m['year'] and month==1 and date.month==12:year+=1
 try:return dt.datetime(year,month,int(m['day']),23,59,59,tzinfo=dt.timezone(dt.timedelta(hours=3))).astimezone(UTC)
 except ValueError:return None

TRACK=re.compile(r'^(utm_|yclid$|fbclid$|gclid$|ysclid$)',re.I)
def stamp(s):
 try: x=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
 except (ValueError,TypeError,AttributeError): x=email.utils.parsedate_to_datetime(s)
 if not x.tzinfo: raise ValueError('date without timezone')
 return x.astimezone(UTC)
def iso(t): return t.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00','Z')
def hostof(url):
 h=up.urlsplit(url).hostname or ''
 return next((x for x in ALLOWED if h==x or h.endswith('.'+x)),None)
def urlkey(url):
 p=up.urlsplit(url)
 if p.scheme!='https' or p.username or p.password or not hostof(url): raise ValueError('unapproved URL')
 # Preserve case-sensitive paths and meaningful query params (e.g. CBR id/file).
 q=[(k,v) for k,v in up.parse_qsl(p.query,keep_blank_values=True) if not TRACK.search(k)]
 host=p.hostname.lower()
 if host.startswith('www.'): host=host[4:]
 return up.urlunsplit(('https',host,p.path.rstrip('/') or '/',up.urlencode(sorted(q)),''))
def clean(s):return ' '.join(html.unescape(re.sub(r'<[^>]+>',' ',s or '')).split())
def normalize(row, now):
 try:
  title=clean(row.get('sourceTitle') or row['title']); link=row['link']; key=urlkey(link); date=stamp(row['published'])
  if not title or len(title)>500 or date>now+dt.timedelta(minutes=5) or PROHIBIT.search(title):return None
  hit=next(((label,weight,days) for label,pat,weight,days in TOPICS if re.search(pat,title,re.I)),None)
  # Do not let RSS category alone make unrelated stories eligible.
  if not hit and row.get('editorialVerified') is True:
   hit=next(((label,weight,days) for label,pat,weight,days in TOPICS if label==row.get('topic')),None)
  if not hit:return None
  topic,importance,days=hit
  official=hostof(link) in OFFICIAL
  active=date+dt.timedelta(days=days if ACTION.search(title) or official else 7)
  if row.get('activeUntil') and row.get('editorialVerified') is True:
   active=stamp(row['activeUntil'])  # only set by explicit reviewed editorial feed
  if 'контакт-центр' in title.lower() and 'новогодние каникулы' in title.lower():
   holiday_year=date.year+int(date.month==12)
   active=min(active,dt.datetime(holiday_year,1,11,0,0,tzinfo=dt.timezone(dt.timedelta(hours=3))).astimezone(UTC))
  cutoff=date_cutoff(title,date)
  if cutoff:active=min(active,cutoff)
  # Bank-specific interest rates are historical quotes, not verified live offers.
  if VOLATILE.search(title) and not official:active=min(active,date+dt.timedelta(hours=24))
  if row.get('reviewedUntil'):active=min(active,stamp(row['reviewedUntil']))
  score=importance+(3 if official else 0)+(3 if ACTION.search(title) else 0)
  if re.search(r'пенси.{0,20}(?:выплат|размер|накоплен)|досроч|мрот|пособи|вычет|сбережени|ставк.{0,20}вклад|социальн.{0,20}выплат',title,re.I):score+=3
  if re.search(r'инфляционн.{0,15}ожидани|денежно-кредитн.{0,15}услови|выразил надежду|опрос|прогноз',title,re.I):score-=4
  label=row.get('dateLabel')
  if not isinstance(label,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',label):
   label=(date+dt.timedelta(hours=3)).date().isoformat()
  out=dict(title=title,sourceTitle=title,source=clean(row.get('source') or hostof(link)),link=link,published=iso(date),dateLabel=label,topic=topic,score=score,activeUntil=iso(active),official=official)
  editorial=enrich(row,title,official);out.update(editorial)
  # Strict practical gate: no newspaper-only reporting, macro indicators or minor regional news.
  out['homeEligible']=bool(editorial) and not HOME_EXCLUDE.search(title) and not (VOLATILE.search(title) and not official) and not (row.get('homeEligible') is False and row.get('reviewReason')) and row.get('sourceStatus') not in ('404','410','unavailable')
  if editorial:out['score']+=10+(8 if editorial['editorialMode']=='reviewed' else 0)+(5 if editorial['practicalKey']=='fraud' else 0)
  if row.get('primarySource'):out['primarySource']=row['primarySource']
  if editorial:out['primarySource']=link
  for field in ('sourceStatus','reviewedUntil','reviewReason'):
   if field in row:out[field]=row[field]
  if row.get('editorialVerified') is True:out['editorialVerified']=True
  return out
 except (KeyError,ValueError,TypeError,AttributeError,OverflowError):return None
def words(t):
 return set(re.findall(r'[а-яёa-z0-9]{3,}',t.lower().replace('ё','е')))-{'россии','россия','году','года','сказал','заявил','сообщил'}
def titlekey(t):return re.sub(r'[^а-яёa-z0-9]','',t.lower().replace('ё','е'))
def event_key(t):
 if re.search(r'цифров.{0,15}рубл',t,re.I) and re.search(r'лимит|пополнен',t,re.I):return 'digital-ruble-limit'
 if re.search(r'ключев.{0,15}ставк',t,re.I) and re.search(r'сохран|снизил|повысил',t,re.I):return 'key-rate-decision'
 return None
def duplicate(a,b):
 if urlkey(a['link'])==urlkey(b['link']):return True
 if abs((stamp(a['published'])-stamp(b['published'])).total_seconds())>3*86400:return False
 if titlekey(a['title'])==titlekey(b['title']):return True
 if event_key(a['title']) and event_key(a['title'])==event_key(b['title']):return True
 if a['topic']!=b['topic']:return False
 A,B=words(a['title']),words(b['title'])
 return len(A&B)>=5 and len(A&B)/max(1,len(A|B))>=.8 and set(re.findall(r'\d+',a['title']))==set(re.findall(r'\d+',b['title']))
def merge_archive(rows, now):
 normalized=[x for r in rows if (x:=normalize(r,now))]
 # For similar news, prefer official and latest correction, then use stable order.
 normalized.sort(key=lambda x:(x.get('editorialVerified',False),x['official'],stamp(x['published']),x['score'],x['link']),reverse=True)
 result=[]; keys=set(); buckets={}
 for x in normalized:
  key=urlkey(x['link'])
  if key in keys:continue
  day=stamp(x['published']).date()
  candidates=[y for offset in range(-3,4) for y in buckets.get((x['topic'],day+dt.timedelta(days=offset)),[])]
  if any(duplicate(x,y) for y in candidates):continue
  keys.add(key);result.append(x);buckets.setdefault((x['topic'],day),[]).append(x)
 return sorted(result,key=lambda x:(x['published'],x['link']),reverse=True)
def active_rows(items,now):
 rows=[x for x in items if x.get('homeEligible',True) and stamp(x['activeUntil'])>=now]
 def value(x):
  age=max(0,(now-stamp(x['published'])).total_seconds()/86400)
  return x['score']+max(0,5-age/2)+(4 if stamp(x['activeUntil'])-now<=dt.timedelta(days=7) else 0)
 rows.sort(key=lambda x:(value(x),x['published']),reverse=True)
 chosen=[]; counts={};seen=set()
 # First cover distinct reader needs. Only then add a second story in a topic.
 for max_per_topic in (1,2,60):
  for x in rows:
   event=x.get('practicalKey')
   if not event or event in seen or counts.get(x['topic'],0)>=max_per_topic:continue
   chosen.append(x);seen.add(event);counts[x['topic']]=counts.get(x['topic'],0)+1
 return chosen[:60]
def fetch(src,now):
 name,url,host=src
 try:
  with ur.urlopen(ur.Request(url,headers={'User-Agent':'Profit-Ryadom/1.0 RSS reader','Accept':'application/rss+xml, application/xml, text/xml, */*'}),timeout=18) as res:
   if hostof(res.geturl())!=host:raise ValueError('redirect outside expected source')
   b=res.read(3000001)
  if len(b)>3000000 or b'<!DOCTYPE' in b.upper():raise ValueError('unsafe XML')
  root=ET.fromstring(b); entries=root.findall('.//item')
  if not entries:raise ValueError('no RSS items')
  rows=[]
  for x in entries:
   link=up.urljoin(url,clean(x.findtext('link')))
   if link.startswith('http://'):link='https://'+link[7:]
   if hostof(link)!=host:continue
   r=dict(title=clean(x.findtext('title')),link=link,source=name,published=clean(x.findtext('pubDate')))
   try:r['dateLabel']=email.utils.parsedate_to_datetime(r['published']).date().isoformat()
   except (ValueError,TypeError,AttributeError):pass
   y=normalize(r,now)
   if y and y.get('editorialReady') and stamp(y['published'])>=now-dt.timedelta(days=30):rows.append(y)
  print(f'{name}: RSS={len(entries)}, approved={len(rows)}',flush=True)
  return True,rows
 except Exception as e:
  print(f'{name}: {type(e).__name__}: {e}',flush=True);return False,[]
def load(path, optional=False):
 if optional and not path.exists():return {'schemaVersion':1,'category':'news','items':[]}
 d=json.loads(path.read_text(encoding='utf-8-sig'))
 if d.get('schemaVersion')!=1 or d.get('category')!='news' or not isinstance(d.get('items'),list):raise ValueError(f'bad schema: {path}')
 return d
def atomic(path,payload):
 raw=(json.dumps(payload,ensure_ascii=False,indent=2)+'\n').encode()
 with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
  f.write(raw);f.flush();os.fsync(f.fileno());tmp=f.name
 os.replace(tmp,path)
# Migration authorized after the legacy n8n news writer was unpublished.
# The historical original is retained in Git history, and the archive is untouched.
LEGACY_OWNER='profit-github-actions-v2'
APPROVED_PREVIOUS_BLOB='01f09481a187625be0d1a7144e9b4167df54ec75'
def update_legacy(path,rows,now):
 if not path.exists():
  print('::warning::Legacy feed missing; refusing unexpected cutover');return False
 raw=path.read_bytes()
 blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
 try:old=load(path)
 except (ValueError,TypeError,AttributeError):print('::warning::Legacy feed malformed; retaining it');return False
 if old.get('writer')!=LEGACY_OWNER and blob!=APPROVED_PREVIOUS_BLOB:
  print('::warning::Unexpected legacy writer or content change; retaining prior feed');return False
 result=[dict(r,title=r.get('displayTitle') or r['title']) for r in rows if r.get('homeEligible') and r.get('editorialReady') and stamp(r['activeUntil'])>=now][:60]
 if old.get('writer')==LEGACY_OWNER and old.get('items')==result:
  print(f'Legacy projection unchanged: {len(result)} practical stories');return True
 # Intentional empty result only when no legitimate stories remain; do not
 # republish expired or misleading advice just to fill the old layout.
 atomic(path,dict(schemaVersion=1,category='news',writer=LEGACY_OWNER,updatedAt=iso(now),items=result))
 print(f'Legacy projection updated: {len(result)} practical stories (real publication dates)')
 return True
def run(root,now,results=None):
 live=root/'news-v2.json';legacy=root/'news.json';archive=root/'news-archive.json';editor=root/'editorial-news.json'
 a,b,c=load(live,True),load(archive,True),load(editor,True)
 pins=[r for r in c['items'] if r.get('legacyBridge') is not True]
 if results is None:
  with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(lambda s:fetch(s,now),SOURCES))
 successes=sum(ok for ok,_ in results)
 if not successes:raise RuntimeError('All RSS sources failed; retaining files')
 fresh=[r for ok,rows in results if ok for r in rows]
 if not fresh:print('No new practical RSS topics; retaining reviewed archive and valid cards')
 # Load archived and current first, official editorial records next; never clear on outage.
 overrides={urlkey(r['link']):r for r in b['items']+c['items'] if (r.get('homeEligible') is False and r.get('reviewReason')) or r.get('sourceStatus') in ('404','410','unavailable') or r.get('reviewedUntil')}
 items=merge_archive(pins+b['items']+a['items']+fresh,now)
 for x in items:
  lock=overrides.get(urlkey(x['link']))
  if lock and not (x.get('editorialVerified') and x.get('editorialReady') and x.get('sourceStatus')=='200'):
   for field in ('homeEligible','sourceStatus','reviewReason','reviewedUntil'):
    if field in lock:x[field]=lock[field]
   if lock.get('reviewedUntil'):x['activeUntil']=iso(min(stamp(x['activeUntil']),stamp(lock['reviewedUntil'])))
 active=active_rows(items,now)
 if not items:raise RuntimeError('No usable archive; retaining files')
 if not active:print('No active practical stories: showing a truthful empty/current status rather than dry filler')
 updated=iso(now) if active!=a['items'] else a.get('updatedAt',iso(now))
 archive_updated=iso(now) if items!=b['items'] else b.get('updatedAt',iso(now))
 atomic(archive,dict(schemaVersion=1,category='news',homePolicyVersion=2,updatedAt=archive_updated,items=items))
 atomic(live,dict(schemaVersion=1,category='news',homePolicyVersion=2,updatedAt=updated,checkedAt=iso(now),items=active))
 # Compatibility bridge for the unchanged Tuqo renderer. Real dates only; it
 # independently accepts stories newer than 48h. The controlled compatibility
 # projection excludes all dry legacy headlines and preserves the original dates.
 # Preserve editorial pins unchanged. New v2 frontend ignores bridge rows as
 # it reads the authoritative, versioned data itself.
 bridge_positive=re.compile(r'зарплат|мрот|пособи|пенси|социальн.{0,30}выплат|налогов.{0,25}вычет|самозанят|трудоустрой|ваканси|рын(?:ок|ке) труда|потребительск.{0,20}цен|цен.{0,25}(продукт|бензин|жильё|жилье|тариф)|тариф.{0,15}жкх|мошенник|вклад|ключев.{0,15}ставк|ипотек|семейн.{0,20}капитал|материнск.{0,20}капитал|банковск.{0,20}(карт|перевод)|минимальн.{0,20}оплат|безработиц',re.I)
 bridge_negative=re.compile(r'дивиденд|акци[ияй]|газпром|нефтяни|сверхприбыл|маховик|литв|белград|нбки|криптобирж|нба|футбол|штрафовал google|тенев.{0,20}доход|наркотик|арест|в германии|в иране|санкци|геополит|ипотек.{0,50}(упал|снизил|выдач)|банков.{0,20}ассоциаци',re.I)
 bridge=[dict(r,title=r.get('displayTitle') or r['title'],legacyBridge=True) for r in active if now-stamp(r['published'])<dt.timedelta(hours=48) and bridge_positive.search(r.get('displayTitle') or r['title']) and not bridge_negative.search(r.get('displayTitle') or r['title'])][:6]
 bridge_payload=dict(schemaVersion=1,category='news',homePolicyVersion=2,updatedAt=iso(now),items=pins+bridge)
 atomic(editor,bridge_payload)
 update_legacy(legacy,active,now)
 print(f'Legacy bridge {len(bridge)} recent headlines')

 print(f'Active={len(active)}, archive={len(items)}, RSS succeeded={successes}/{len(results)}')
if __name__=='__main__':run(Path('.'),dt.datetime.now(UTC))

