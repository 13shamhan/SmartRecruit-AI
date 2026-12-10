import asyncio
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
import httpx
import app as legacy
from server import create_app
from storage import Store,password_record
from scoring import rank

TEXT='Кандидат 3 года работает с Python, знает SQL. Java не знаю.'
PAYLOAD={'skills':[{'name':'Python','evidence':'Python'},{'name':'SQL','evidence':'SQL'},{'name':'Java','evidence':'Java'}],'experience':['3 года работает с Python'],'unknown':['Образование']}
class StageTwo(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(self.tmp.name);self.store.initialize()
        self.password=secrets.token_urlsafe(24)
        (self.store.directory/'credentials.json').write_text(json.dumps(password_record(self.password)))
        self.app=create_app(self.tmp.name);self.payload=PAYLOAD;self.failure=None;self.bad=False;self.gate=None
        async def handler(request):
            if self.gate:
                self.started.set();await self.gate.wait()
            if self.failure:raise self.failure('synthetic',request=request)
            if self.bad:return httpx.Response(200,json={'message':{'content':'bad-json'},'model':legacy.MODEL,'done':True})
            return httpx.Response(200,json={'message':{'content':json.dumps(self.payload)},'model':legacy.MODEL,'done':True})
        self.upstream=httpx.AsyncClient(transport=httpx.MockTransport(handler),base_url='http://127.0.0.1:11434')
        self.app.dependency_overrides[legacy.get_ollama]=lambda:self.upstream
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://127.0.0.1')
        r=await self.client.post('/api/login',json={'password':self.password});self.client.headers['x-csrf-token']=r.json()['csrf']
        self.c=(await self.client.post('/api/candidates',json={'id':'SYNTH2','note':TEXT,'skills':'','years':None})).json()
        self.j=(await self.client.post('/api/jobs',json={'title':'Synthetic','skills':'Python, SQL','years':3,'weight':70})).json()
    async def asyncTearDown(self):
        await self.client.aclose();await self.upstream.aclose();self.tmp.cleanup()
    async def analyze(self):return await self.client.post('/api/candidates/'+self.c['uid']+'/analyze',headers={'if-match':str(self.c['version'])})
    async def confirmation(self,aid,skills='Python, SQL',years=3):return await self.client.post('/api/candidates/'+self.c['uid']+'/confirm',json={'analysis_uid':aid,'skills':skills,'years':years},headers={'if-match':str(self.c['version'])})
    async def test_complete_review_and_ranking(self):
        r=await self.analyze();self.assertEqual(r.status_code,200)
        a=r.json();self.assertEqual(len(a['result']['skills']),2);self.assertEqual(a['result']['uncertain'][0]['name'],'Java')
        rows=(await self.client.get('/api/jobs/'+self.j['uid']+'/ranking')).json();self.assertEqual(rows[0]['score'],0)
        r=await self.confirmation(a['uid']);self.assertEqual(r.status_code,200)
        rows=(await self.client.get('/api/jobs/'+self.j['uid']+'/ranking')).json();self.assertEqual(rows[0]['score'],100)
        latest=(await self.client.get('/api/candidates/'+self.c['uid']+'/analysis')).json();self.assertEqual(latest['status'],'confirmed');self.assertIsNotNone(latest['confirmed_at'])
        self.assertEqual((await self.confirmation(a['uid'])).status_code,409)
        with self.store.connect() as db:self.assertEqual(db.execute('SELECT source FROM analyses').fetchone()[0],TEXT)
    async def test_unknown_experience_stays_null_and_edit_requirements(self):
        a=(await self.analyze()).json();await self.confirmation(a['uid'],years=None)
        rows=(await self.client.get('/api/jobs/'+self.j['uid']+'/ranking')).json();self.assertEqual(rows[0]['score'],70)
        r=await self.client.put('/api/jobs/'+self.j['uid'],json={'title':'Synthetic','skills':'Rust','years':3,'weight':70},headers={'if-match':'1'});self.assertEqual(r.status_code,200)
        self.assertEqual((await self.client.get('/api/jobs/'+self.j['uid']+'/ranking')).json()[0]['score'],0)
    async def test_resume_change_stales_and_invalidates_confirmation(self):
        a=(await self.analyze()).json();await self.confirmation(a['uid'])
        current=(await self.client.get('/api/candidates/'+self.c['uid'])).json()
        body={k:current[k] for k in ['id','skills','years','note']};body['note']='Новый синтетический текст'
        r=await self.client.put('/api/candidates/'+self.c['uid'],json=body,headers={'if-match':str(current['version'])});self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['skills'],'');self.assertIsNone(r.json()['years'])
        self.assertEqual((await self.client.get('/api/candidates/'+self.c['uid']+'/analysis')).json()['status'],'stale')
        self.assertEqual((await self.confirmation(a['uid'])).status_code,409)
    async def test_change_during_analysis_and_concurrency(self):
        self.gate=asyncio.Event();self.started=asyncio.Event()
        task=asyncio.create_task(self.analyze());await asyncio.wait_for(self.started.wait(),3)
        self.assertEqual((await self.client.get('/api/state')).status_code,200)
        self.assertEqual((await self.analyze()).status_code,429)
        r=await self.client.put('/api/candidates/'+self.c['uid'],json={'id':'SYNTH2','skills':'','years':None,'note':'Другой текст'},headers={'if-match':'1'});self.assertEqual(r.status_code,200)
        self.gate.set();self.assertEqual((await task).status_code,409)
        self.assertEqual((await self.client.get('/api/candidates/'+self.c['uid']+'/analysis')).json()['status'],'stale')
    async def test_errors_and_frequency(self):
        for error,expected in [(httpx.ConnectError,503),(httpx.ReadTimeout,504)]:
            self.app.state.ai_last.clear();self.failure=error;self.assertEqual((await self.analyze()).status_code,expected)
        self.failure=None;self.app.state.ai_last.clear();self.bad=True
        self.assertEqual((await self.analyze()).status_code,502)
        self.assertEqual((await self.analyze()).status_code,429)
    async def test_total_timeout(self):
        self.gate=asyncio.Event();self.started=asyncio.Event();self.app.state.ai_timeout=.02
        self.assertEqual((await self.analyze()).status_code,504);self.assertFalse(self.app.state.ai_lock.locked())
    async def test_auth_csrf_and_legacy_limits(self):
        token=self.client.headers.pop('x-csrf-token')
        self.assertEqual((await self.analyze()).status_code,403)
        self.client.headers['x-csrf-token']=token
        r=await self.client.post('/analyze',json={'text':TEXT});self.assertEqual(r.status_code,200)
        self.assertEqual((await self.analyze()).status_code,429)
        await self.client.post('/api/logout');self.assertEqual((await self.client.get('/api/jobs/'+self.j['uid']+'/ranking')).status_code,401)
    async def test_reopen_restart_and_confirmation_conflict(self):
        a=(await self.analyze()).json()
        other=create_app(self.tmp.name)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=other),base_url='http://127.0.0.1',cookies=self.client.cookies) as c:
            result=(await c.get('/api/candidates/'+self.c['uid']+'/analysis')).json();self.assertEqual(result['uid'],a['uid'])
        self.c['version']=999;self.assertEqual((await self.confirmation(a['uid'])).status_code,409)
    async def test_empty_resume(self):
        r=await self.client.put('/api/candidates/'+self.c['uid'],json={'id':'SYNTH2','note':'','skills':'','years':None},headers={'if-match':'1'})
        self.c=r.json();self.assertEqual((await self.analyze()).status_code,422)
    async def test_migration_preserves_v1_and_backup(self):
        with tempfile.TemporaryDirectory() as path:
            old=Store(path)
            old.directory.mkdir(exist_ok=True)
            with old.connect() as db:
                db.execute('CREATE TABLE records(kind TEXT, uid TEXT, key TEXT, data TEXT, version INTEGER)')
                db.execute("INSERT INTO records VALUES ('candidates','original','original','{}',1)")
                db.execute('PRAGMA user_version=1')
            old.initialize()
            with old.connect() as db:self.assertEqual(db.execute('SELECT uid FROM records').fetchone()[0],'original');self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],2)
            self.assertEqual(len(list((old.directory/'backups').glob('*.sqlite3'))),1)
    async def test_dot_in_technology_name_keeps_negation_context(self):
        from ai_workflow import guarded
        result=legacy.AnalyzeResponse(skills=[legacy.Skill(name='Node',evidence='Node')],experience=[],unknown=[],model=legacy.MODEL,elapsed_seconds=0,notice='synthetic')
        filtered=guarded(result,'Node.js не знаю.')
        self.assertEqual(filtered['skills'],[]);self.assertEqual(len(filtered['uncertain']),1)

    async def test_ties_formula(self):
        rows=rank([{'id':'B','skills':'Python3','years':1},{'id':'A','skills':'Python','years':1},{'id':'C','skills':'','years':None}],{'skills':'Python, SQL','years':2,'weight':70})
        self.assertEqual([r['rank'] for r in rows],[1,1,3]);self.assertEqual(rows[0]['score'],50)

if __name__=='__main__':unittest.main()
