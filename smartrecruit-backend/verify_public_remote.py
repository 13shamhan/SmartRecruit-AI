"""Real HTTPS checks through the active Quick Tunnel, isolated synthetic data only."""
import json,os
from pathlib import Path
from time import perf_counter
import httpx
ROOT=Path(__file__).resolve().parent
state=json.loads((ROOT/'stage3-results/remote-runtime/public/state.json').read_text(encoding='utf-8'))
origin=state['origin'];password=os.environ['SMARTRECRUIT_TEST_PASSWORD']
report={'origin':origin,'transport':'real HTTPS to Cloudflare; originating from this PC, not a different network','checks':{}}
def check(name,condition):
 report['checks'][name]=bool(condition)
 if not condition:raise RuntimeError('Check failed: '+name)
try:
 with httpx.Client(base_url=origin,trust_env=False,timeout=75,headers={'Origin':origin},follow_redirects=False) as c:
  response=c.get('/');check('site_https',response.status_code==200 and 'SmartRecruit' in response.text)
  for path in ['/api/state','/api/jobs','/api/candidates','/health']:
   check('unauthorized_'+path,c.get(path).status_code==401)
  for path in ['/runtime/credentials.json','/runtime/smartrecruit.sqlite3','/runtime/backups/sample.sqlite3','/internal/public-ready','/.env','/storage.py']:
   check('private_'+path,c.get(path).status_code==404)
  check('wrong_origin',c.post('/api/login',json={'password':password},headers={'Origin':'https://invalid.invalid'}).status_code==403)
  login=c.post('/api/login',json={'password':password});check('login',login.status_code==200)
  header=';'.join(login.headers.get_list('set-cookie'))
  check('cookie_flags',all(s in header for s in ['__Host-sr_session=','Secure','HttpOnly','SameSite=strict','Path=/']))
  csrf=login.json()['csrf'];c.headers['X-CSRF-Token']=csrf
  job=c.post('/api/jobs',json={'title':'SYNTH Public demo','skills':'Python, SQL','years':3,'weight':70});check('create_job',job.status_code==200);j=job.json()
  candidate=c.post('/api/candidates',json={'id':'SYNTH_PUBLIC','skills':'','years':None,'note':'Три года работаю Python-разработчиком. Использую SQL. Java не знаю.'});check('create_candidate',candidate.status_code==200);item=candidate.json()
  no_csrf=c.headers.pop('X-CSRF-Token');check('csrf',c.put('/api/active',json={'uid':j['uid']}).status_code==403);c.headers['X-CSRF-Token']=no_csrf
  check('set_active',c.put('/api/active',json={'uid':j['uid']}).status_code==200)
  timer=perf_counter();analysis=c.post('/api/candidates/'+item['uid']+'/analyze',headers={'If-Match':str(item['version'])});report['ai_seconds']=round(perf_counter()-timer,3)
  check('real_ollama_through_https',analysis.status_code==200)
  result=analysis.json();check('normalized_skills',{s['name'] for s in result['result']['skills']}=={'Python','SQL'})
  check('before_confirmation',c.get('/api/jobs/'+j['uid']+'/ranking').json()[0]['score']==0)
  confirmation=c.post('/api/candidates/'+item['uid']+'/confirm',json={'analysis_uid':result['uid'],'skills':'Python, SQL','years':3},headers={'If-Match':str(item['version'])});check('confirm',confirmation.status_code==200)
  check('rating',c.get('/api/jobs/'+j['uid']+'/ranking').json()[0]['score']==100)
  check('reopen_analysis',c.get('/api/candidates/'+item['uid']+'/analysis').json()['status']=='confirmed')
  check('logout',c.post('/api/logout').status_code==200)
  check('logged_out_denied',c.get('/api/state').status_code==401)
 report['passed']=True
except Exception as error:
 report['passed']=False;report['error']=str(error) if isinstance(error,RuntimeError) else type(error).__name__
finally:
 (ROOT/'stage3-results/https.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report,ensure_ascii=False))
if not report['passed']:raise SystemExit(1)
