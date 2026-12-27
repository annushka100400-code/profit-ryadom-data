#!/usr/bin/env python3
"""Strictly scoped Tuqo project access. Default and schedule are GET-only.
No API response bodies, keys, private files or logs containing credentials are published.
A production patch is opted into separately, after an exact native backup and operator review.
"""
import base64, concurrent.futures, hashlib, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path, PurePosixPath
PROJECT='839d83fe-ba39-4961-a408-096a49c70061'; SITE='fc60896a-19cc-4e13-a564-a898cb44a43b'
API='https://api.tuqo.ru/api/v1'; DOMAIN='https://profit-ryadom.com'; OLD='https://profit-ryadom.tuqo.app'
SITEROOT='/sites/'+SITE; HEX=re.compile(r'^[a-f0-9]{64}$')
SEO_PATHS={'rabota-dlya-priezzhayushchih.html','rabota-permskiy-kray.html','rabota-s-prozhivaniem.html','vahta-pereezd.html'}
CORE={'index.html','sitemap.xml','robots.txt','vacancies.html','hot-news.html','404.html','assets/vasya-player-v2.css','assets/vasya-player-v2.js'}
ALLOWED={'.html','.css','.js','.json','.png','.jpg','.jpeg','.gif','.webp','.svg','.ico','.mp4','.mp3','.wav','.webmanifest','.xml','.txt','.woff','.woff2','.avif'}
SENSITIVE=re.compile(r'(^|/)(?:\.[^/]+|.*(?:credentials?|secret|passwd|password|private.key|api.key|access.token|\.env)(?:[^/]*))($|/)',re.I)
SECRET_PATTERNS=[re.compile(rb'-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----'), re.compile(rb'\b(?:tqk_[a-zA-Z0-9_]{12,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-proj-[A-Za-z0-9_-]{20,})'),re.compile(rb'(?i)\b(?:password|passwd|api[_-]?key|access[_-]?token|bearer)\s*[:=]\s*["\x27][A-Za-z0-9_\-./+=]{18,}["\x27]')]
BADGE_SHA='02416864f70bd93181593d3c4eac211e3208032e2096ab702d8204af76b6b42c'
class Stop(Exception): pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs): return None
opener=urllib.request.build_opener(NoRedirect())
def digest(b):return hashlib.sha256(b).hexdigest()
def safe_path(p):
 if not isinstance(p,str) or not re.fullmatch(r'[A-Za-z0-9_./-]{1,240}',p):return False
 pp=PurePosixPath(p)
 return not pp.is_absolute() and p==pp.as_posix() and not any(x in ('.','..') for x in pp.parts) and not SENSITIVE.search(p) and pp.suffix.lower() in ALLOWED and not re.search(r'(?:tqk_|ghp_|github_pat_|sk-proj-)[A-Za-z0-9_-]+',p)

def api(key,method,endpoint,payload=None):
 # Only a fixed origin and explicitly enumerated API routes; redirects never follow bearer credentials.
 if not re.fullmatch(r'/whoami|/sites/'+SITE+r'(?:/manifest|/deploy-files|/deploys)?|/deploys/[a-f0-9-]{36}(?:/activate)?',endpoint):raise Stop('API endpoint outside scope')
 b=json.dumps(payload,separators=(',',':'),ensure_ascii=False).encode() if payload is not None else None
 if b is not None and len(b)>48_000_000:raise Stop('Payload would exceed safe free-plan limit')
 req=urllib.request.Request(API+endpoint,data=b,method=method,headers={'Authorization':'Bearer '+key,'Accept':'application/json','Content-Type':'application/json','User-Agent':'ProfitRyadomSafeAutomation/1.0'})
 try:
  with opener.open(req,timeout=90 if method=='POST' else 25) as r:
   data=r.read(3_000_001)
   if len(data)>3_000_000:raise Stop('Unexpectedly large API metadata')
   return json.loads(data)
 except urllib.error.HTTPError as ex:raise Stop('Tuqo API '+method+' HTTP '+str(ex.code)) from None
 except (OSError,ValueError) as ex:raise Stop('Tuqo API '+method+' request/response failed; do not retry an uncertain write') from None

def identity(w,write=False):
 if w.get('project_id')!=PROJECT:raise Stop('Key points to a different project')
 a=w.get('access') or {};p=a.get('perms') or {}
 if a.get('legacy') is not False or a.get('sites')!=[SITE]:raise Stop('Key is not limited to this one site; use custom site-scoped access')
 if p.get('create_sites') is not False or p.get('delete_sites') is not False or any(p.get(x)!='none' for x in ('content','leads','visitors','domains','stats')):raise Stop('Key grants unrelated permissions; do not use it')
 if p.get('code') not in ('view','edit') or (write and p['code']!='edit'):raise Stop('Code permission insufficient for requested operation')
 return p['code']

def manifest(obj):
 rows=obj.get('manifest') if isinstance(obj,dict) else None
 if not isinstance(rows,list) or not CORE or not 50<=len(rows)<=2000:raise Stop('Empty/incomplete active manifest: no changes')
 m={}
 for x in rows:
  if not isinstance(x,dict):raise Stop('Invalid manifest row')
  p,h=x.get('path'),x.get('sha256');
  if not safe_path(p):raise Stop('Manifest includes an unverified or non-public path; no names disclosed')
  if not isinstance(h,str) or not HEX.fullmatch(h) or p in m:raise Stop('Invalid or duplicate manifest hash/path')
  m[p]=h
 if not CORE<=m.keys():raise Stop('Manifest missing protected files')
 return m

def fingerprint(m):return digest(json.dumps(m,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode())

def source_bytes(path,raw,h):
 if digest(raw)==h:b=raw
 elif path.endswith('.html'):
  start=raw.rfind(b'<style>\n.tqf.tqf{');end=raw.lower().rfind(b'</body>')
  if end<0:end=len(raw)
  if start<0 or end<=start or digest(raw[start:end])!=BADGE_SHA:raise Stop('Native HTML bytes cannot be reconstructed')
  b=raw[:start]+raw[end:]
  if digest(b)!=h:raise Stop('Native HTML hash mismatch')
 else:raise Stop('Native file hash mismatch')
 if path.endswith(('.html','.js','.css','.txt','.json','.xml','.webmanifest')) and any(x.search(b) for x in SECRET_PATTERNS):raise Stop('Potential sensitive content; no publication or public backup')
 return b

def get_public(path,h):
 if not safe_path(path):raise Stop('Unsafe path')
 suffix='' if path=='index.html' else '/'+urllib.parse.quote(path,safe='/.-_')
 try:
  req=urllib.request.Request(DOMAIN+'/'+suffix.lstrip('/'),headers={'User-Agent':'ProfitRyadomNativeBackup/1.0','Cache-Control':'no-cache','Accept-Encoding':'identity'})
  with opener.open(req,timeout=30) as r:
   raw=r.read(50_000_001)
   if r.status!=200 or len(raw)>50_000_000 or (not path.endswith('.html') and 'text/html' in r.headers.get('Content-Type','')):raise Stop('Unexpected public file response')
  return source_bytes(path,raw,h)
 except (urllib.error.HTTPError,OSError) as exc:raise Stop('Public file not retrievable') from None

def all_sources(m):
 with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
  jobs={pool.submit(get_public,p,h):p for p,h in m.items()};b={}
  for f in concurrent.futures.as_completed(jobs):
   try:b[jobs[f]]=f.result()
   except Stop:raise Stop('Native backup verification incomplete; no write') from None
 if sum(map(len,b.values()))>34_000_000:raise Stop('Rollback full content could exceed free-plan API body limit')
 return b

def seo_change(path,b):
 if path not in SEO_PATHS:raise Stop('Unexpected SEO target')
 # Change exactly the canonical URL, nothing else; tolerate attribute order.
 try:s=b.decode('utf-8')
 except UnicodeError:raise Stop('Target is not UTF-8')
 tags=re.findall(r'<link\b[^>]*>',s,flags=re.I)
 canon=[t for t in tags if re.search(r'\brel\s*=\s*["\x27]canonical["\x27]',t,re.I)]
 if len(canon)!=1 or s.count(canon[0])!=1:raise Stop('Missing/duplicate canonical')
 tag=canon[0];old=OLD+'/'+path;new=DOMAIN+'/'+path
 if re.search(r'\bhref\s*=\s*["\x27]'+re.escape(new)+r'["\x27]',tag,re.I):return b
 if not re.search(r'\bhref\s*=\s*["\x27]'+re.escape(old)+r'["\x27]',tag,re.I) or tag.count(old)!=1:raise Stop('Unexpected canonical; no changes')
 return s.replace(tag,tag.replace(old,new),1).encode('utf-8')

def plan(m,sources):
 target=dict(m);changed={}
 for p in sorted(SEO_PATHS):
  if p not in sources:raise Stop('Expected SEO path absent')
  b=seo_change(p,sources[p]);h=digest(b)
  if h!=m[p]:changed[p]=b;target[p]=h
 return target,changed

def payload(m,changes):
 return {'files':[{'path':p,'content':base64.b64encode(changes[p]).decode(),'encoding':'base64'} if p in changes else {'path':p,'sha256':h} for p,h in sorted(m.items())],'activate':True}

def budget(w):
 d=w.get('deploys') or {};a,l=d.get('used_24h'),d.get('daily_limit')
 if not isinstance(a,int) or not isinstance(l,int) or l-a<2:raise Stop('Need two included free deployments including rollback; no paid pack')

def active(api_call):
 site=api_call('GET',SITEROOT)
 if site.get('id')!=SITE:raise Stop('Unexpected site identity')
 x=site.get('active_deploy_id')
 if not isinstance(x,str) or not re.fullmatch(r'[a-f0-9-]{36}',x):raise Stop('No validated current active deploy ID')
 return x

def wait(api_call,d):
 i=d.get('id')
 if d.get('site_id')!=SITE or not isinstance(i,str) or not re.fullmatch(r'[a-f0-9-]{36}',i):raise Stop('Unexpected deploy identity; inspect before retry')
 if d.get('from_pack'):raise Stop('Unexpected paid-pack use; stop')
 for _ in range(32):
  r=api_call('GET','/deploys/'+i)
  if r.get('site_id')!=SITE or r.get('id')!=i:raise Stop('Unexpected deploy status identity')
  s=r.get('status')
  if s=='active':return i
  if s in ('failed','skipped','superseded','ready'):raise Stop('Deploy did not become active; inspect current site, no retry')
  time.sleep(3)
 raise Stop('Deploy outcome uncertain; inspect current site, no retry')

def run(key,request,known):
 if not key:print('TUQO_API_KEY is not configured in this repository; no external request or deployment.');return
 mode=request.get('mode','probe');assert mode in ('probe','plan','apply-seo')
 ac=lambda method,path,data=None:api(key,method,path,data)
 auth=ac('GET','/whoami');code=identity(auth,mode=='apply-seo');m=manifest(ac('GET',SITEROOT+'/manifest'))
 print('Scoped code permission:',code,'Native count:',len(m),'Manifest fingerprint:',fingerprint(m))
 # Known paths come from the already verified public backup; never print an unverified unknown path.
 path_ids={digest(p.encode()):p for p in m}
 if not isinstance(known,list) or any(not isinstance(x,str) or not HEX.fullmatch(x) for x in known) or not set(known)<=path_ids.keys():raise Stop('Previously verified public path missing; no rollout')
 # Known public verification filenames may themselves be keys; use a stable path digest for them.
 for p,h in sorted(m.items()):
  pid=digest(p.encode());is_new=pid not in known
  if is_new:get_public(p,h)
  if re.fullmatch(r'[A-Fa-f0-9]{16,}\.txt|yandex_[A-Za-z0-9]+\.html|google[A-Za-z0-9]+\.html',p):print('Public-proof-path-id',pid,h)
  else:print('Verified-public-path' if is_new else 'Known-public-path',p,h)
 if mode=='probe':return
 src=all_sources(m);target,changed=plan(m,src)
 print('Native source bytes verified:',len(src),'Target fingerprint:',fingerprint(target),'Changed count:',len(changed))
 for p,b in sorted(changed.items()):print('Canonical patch:',p,digest(b))
 if mode=='plan' or not changed:return
 # The operator must have verified the independent private Library ZIP before requesting apply.
 if request.get('approved') is not True or request.get('legacy_conflict_cleared') is not True or request.get('backup_manifest_fingerprint')!=fingerprint(m) or request.get('target_fingerprint')!=fingerprint(target) or not HEX.fullmatch(str(request.get('private_backup_sha256',''))):raise Stop('No exact reviewed release / verified private backup / writer-clear receipt')
 budget(ac('GET','/whoami'));before_id=active(ac)
 if manifest(ac('GET',SITEROOT+'/manifest'))!=m:raise Stop('Active manifest changed concurrently; no deployment')
 deploy=ac('POST',SITEROOT+'/deploy-files',payload(m,changed));new_id=wait(ac,deploy)
 if active(ac)!=new_id:raise Stop('Another deployment became active; do not overwrite')
 try:
  if manifest(ac('GET',SITEROOT+'/manifest'))!=target:raise Stop('Unexpected active manifest')
  for p in sorted(CORE|set(changed)):get_public(p,target[p])
 except Stop:
  if active(ac)!=new_id:raise Stop('Another writer changed the site; no automatic rollback')
  budget_left=ac('GET','/whoami').get('deploys') or {}
  if not isinstance(budget_left.get('used_24h'),int) or not isinstance(budget_left.get('daily_limit'),int) or budget_left['daily_limit']-budget_left['used_24h']<1:raise Stop('No included rollback budget; inspect immediately')
  rb=ac('POST',SITEROOT+'/deploy-files',payload(m,src));rid=wait(ac,rb)
  if active(ac)!=rid or manifest(ac('GET',SITEROOT+'/manifest'))!=m:raise Stop('Rollback not verified; inspect immediately')
  print('Original native manifest restored after validation failure');return
 print('Active SEO patch verified; all other manifest hashes preserved.')

def main():
 try:
  base=Path(__file__).resolve().parents[1];rpath=base/'tuqo-ops/request.json';kpath=base/'tuqo-ops/known-public-paths.json';known=json.loads(kpath.read_text())
  r=json.loads(rpath.read_text())
  event=os.environ.get('GITHUB_EVENT_NAME','')
  if event!='push':r={'mode':'probe'}
  elif r.get('mode')=='apply-seo':
   changed_paths=subprocess.run(['git','diff','--name-only','HEAD^','HEAD'],cwd=base,check=True,capture_output=True,text=True).stdout.splitlines()
   if 'tuqo-ops/request.json' not in changed_paths or os.environ.get('GITHUB_RUN_ATTEMPT')!='1':raise Stop('Production write needs a fresh explicit request commit; no replay')
  run(os.environ.get('TUQO_API_KEY',''),r,known)
 except Stop as e:print('STOP:',str(e));sys.exit(1)
 except Exception:print('STOP: unexpected input or runtime error; no secret disclosed.');sys.exit(1)
if __name__=='__main__':main()
