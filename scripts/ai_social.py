"""Approved AI articles into existing social publisher queues only; no network or sends."""
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urlsplit
import json,re
def approved(path=Path('ai-useful.json'),now=None):
 if not path.is_file():return []
 now=now or datetime.now(timezone.utc)
 d=json.loads(path.read_text())
 if d.get('schemaVersion')!=1 or d.get('category')!='ai-useful':return []
 rows=[];seen=set()
 for x in d.get('items',[]):
  try:
   if x.get('siteApproved') is not True or x.get('socialApproved') is not True or x.get('advertising') is not False:continue
   if x['route']!='/earn-with-ai.html' or datetime.fromisoformat(x['validUntil'].replace('Z','+00:00'))<=now:continue
   if not re.fullmatch(r'ai-[a-z0-9-]{1,60}',x['id']) or x['id'] in seen:continue
   if not x['sources'] or any(urlsplit(s['url']).scheme!='https' or urlsplit(s['url']).hostname not in {'github.com','developer.mozilla.org','docs.n8n.io','docs.github.com','huggingface.co'} for s in x['sources']):continue
   if not all(isinstance(x[k],str) and 0<len(x[k])<950 for k in ['title','social','kicker','short','note','icon']):continue
   if x['icon'] not in {'headset','documents','laptop'} or len(x['colors'])!=4 or any(not re.fullmatch(r'#[A-Fa-f0-9]{6}',c) for c in x['colors']):continue
   seen.add(x['id']);rows.append(x)
  except (KeyError,ValueError,TypeError,AttributeError):continue
 return rows
def vk_rows(rows):
 return [(x['id'],x['kicker'],x['short'],x['note'],x['social'],x['route'],'Читать «ИИ с пользой»',x['icon'],*x['colors']) for x in rows]
def telegram_rows(rows):
 return [(x['id'],x['title']+'\n\n'+x['social']) for x in rows]
