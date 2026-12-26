"""Read-only official-source AI release discovery; no auto advertising/publications."""
from urllib.request import urlopen,Request
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import xml.etree.ElementTree as ET,datetime as dt,json,os,tempfile
PROJECTS={
 'piper':('OHF-Voice/piper1-gpl','Озвучка'),
 'whisper':('ggml-org/whisper.cpp','Распознавание речи'),
 'n8n':('n8n-io/n8n','Автоматизация'),
 'ollama':('ollama/ollama','Локальные языковые модели'),
 'rembg':('danielgatis/rembg','Изображения'),
 'comfyui':('Comfy-Org/ComfyUI','Изображения и видео'),
 'kandinsky':('kandinskylab/kandinsky-5','Видео'),
}
A='{http://www.w3.org/2005/Atom}'
def parse(tool,repo,topic,blob):
 if len(blob)>1500000 or b'<!DOCTYPE' in blob.upper():raise ValueError('invalid Atom')
 root=ET.fromstring(blob);rows=[]
 for entry in root.findall(A+'entry')[:5]:
  title=(entry.findtext(A+'title') or '').strip()
  ident=entry.findtext(A+'id') or ''
  published=entry.findtext(A+'updated') or ''
  link_node=next((x for x in entry.findall(A+'link') if x.attrib.get('rel','alternate')=='alternate'),None)
  link=link_node.get('href','') if link_node is not None else ''
  u=urlsplit(link)
  if u.scheme!='https' or u.hostname!='github.com' or not u.path.lower().startswith('/'+repo.lower()+'/releases/tag/') or not title or not ident:continue
  t=dt.datetime.fromisoformat(published.replace('Z','+00:00'))
  if t>dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5):continue
  rows.append(dict(id=tool+':'+ident,tool=tool,topic=topic,title=title,source=link,updated=published,reviewState='candidate',publishAllowed=False))
 return rows
def fetch(item):
 tool,(repo,topic)=item
 try:
  with urlopen(Request('https://github.com/'+repo+'/releases.atom',headers={'User-Agent':'ProfitRyadomAIResearch/1.0','Accept':'application/atom+xml'}),timeout=15) as r:
   if urlsplit(r.geturl()).hostname!='github.com':raise ValueError('redirect')
   rows=parse(tool,repo,topic,r.read(1500001))
  print(tool,len(rows));return True,rows
 except Exception as e:print(tool,type(e).__name__,str(e));return False,[]
def run(path,results=None):
 old=json.loads(path.read_text()) if path.exists() else {'schemaVersion':1,'items':[]}
 if old.get('schemaVersion')!=1 or not isinstance(old.get('items'),list):raise ValueError('invalid last-good state')
 if results is None:
  with ThreadPoolExecutor(max_workers=7) as ex:results=list(ex.map(fetch,PROJECTS.items()))
 if not any(ok for ok,_ in results):raise RuntimeError('No source response; preserve prior candidates')
 rows={r['id']:r for r in old['items']}
 for ok,new in results:
  for r in new:
   # New release is a research candidate only; don't overwrite editorial decision.
   if r['id'] not in rows:rows[r['id']]=r
 items=sorted(rows.values(),key=lambda x:x['updated'],reverse=True)
 if items==old['items']:return
 out=dict(schemaVersion=1,items=items)
 with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
  f.write((json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode());name=f.name
 os.replace(name,path)
 print('Candidate records',len(items))
if __name__=='__main__':run(Path('ai-review-candidates.json'))
