from contextlib import closing
import asyncio
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
import httpx
from server import create_app
from storage import Store,password_record

class StageOne(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.store=Store(self.temp.name); self.store.initialize()
        self.password=secrets.token_urlsafe(24)
        (self.store.directory/'credentials.json').write_text(json.dumps(password_record(self.password)))
        self.app=create_app(self.temp.name)
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://127.0.0.1')
    async def asyncTearDown(self):
        await self.client.aclose(); self.temp.cleanup()
    async def login(self,client=None):
        client=client or self.client
        r=await client.post('/api/login',json={'password':self.password});self.assertEqual(r.status_code,200)
        client.headers['x-csrf-token']=r.json()['csrf'];return r
    def job(self):return {'title':'Synthetic Python','skills':'Python, SQL','years':2,'weight':70}
    def candidate(self):return {'id':'SYNTH-001','skills':'Python','years':1,'note':'Синтетическое резюме'}
    async def test_static_and_no_private_files(self):
        self.assertIn('SmartRecruit',(await self.client.get('/')).text)
        for path in ['/app.js','/style.css','/scoring.js']:self.assertEqual((await self.client.get(path)).status_code,200)
        for path in ['/runtime/credentials.json','/storage.py','/.env','/openapi.json']:self.assertEqual((await self.client.get(path)).status_code,404)
    async def test_auth_csrf_logout(self):
        for path in ['/api/state','/api/jobs','/api/candidates','/health']:self.assertEqual((await self.client.get(path)).status_code,401)
        self.assertEqual((await self.client.post('/analyze',json={'text':'synthetic'})).status_code,401)
        r=await self.login();self.assertIn('HttpOnly',r.headers['set-cookie']);self.assertIn('SameSite=strict',r.headers['set-cookie'])
        csrf=self.client.headers.pop('x-csrf-token')
        self.assertEqual((await self.client.post('/api/jobs',json=self.job())).status_code,403)
        self.client.headers['x-csrf-token']=csrf
        self.assertEqual((await self.client.post('/api/jobs',json=self.job(),headers={'Origin':'http://evil.invalid'})).status_code,403)
        self.assertEqual((await self.client.post('/api/logout')).status_code,200)
        self.assertEqual((await self.client.get('/api/state')).status_code,401)
    async def test_crud_conflicts_two_sessions_restart_backup(self):
        await self.login()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://127.0.0.1') as other:
            await self.login(other)
            j=(await self.client.post('/api/jobs',json=self.job())).json()
            self.assertEqual((await other.get('/api/state')).json()['jobs'][0]['uid'],j['uid'])
            c=(await self.client.post('/api/candidates',json=self.candidate())).json()
            edited={**self.candidate(),'note':'Обновлённое синтетическое резюме'}
            r=await self.client.put('/api/candidates/'+c['uid'],json=edited,headers={'if-match':'1'});self.assertEqual(r.status_code,200)
            self.assertEqual((await other.put('/api/candidates/'+c['uid'],json=edited,headers={'if-match':'1'})).status_code,409)
            self.assertEqual((await self.client.post('/api/candidates',json=self.candidate())).status_code,409)
            self.assertEqual((await self.client.put('/api/jobs/'+j['uid'],json={**self.job(),'title':'Updated'},headers={'if-match':'1'})).status_code,200)
            self.assertEqual((await self.client.put('/api/active',json={'uid':j['uid']})).status_code,200)
            restarted=create_app(self.temp.name);Store(self.temp.name).initialize()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=restarted),base_url='http://127.0.0.1',cookies=self.client.cookies) as third:
                data=(await third.get('/api/state')).json();self.assertEqual(data['candidates'][0]['note'],edited['note']);self.assertEqual(data['jobs'][0]['title'],'Updated')
            backup=self.store.backup()
            with closing(sqlite3.connect(backup)) as db:self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(db.execute('SELECT count(*) FROM records').fetchone()[0],2)
            self.assertEqual((await self.client.delete('/api/candidates/'+c['uid'],headers={'if-match':'2'})).status_code,200)
            self.assertEqual((await self.client.delete('/api/jobs/'+j['uid'],headers={'if-match':'2'})).status_code,200)
            self.assertEqual((await other.get('/api/state')).json()['candidates'],[])
    async def test_validation_redacted_size_and_throttle(self):
        await self.login()
        for body in [{**self.candidate(),'id':'bad identifier'}, {**self.candidate(),'years':-1}, {**self.candidate(),'note':'x'*10001}]:
            r=await self.client.post('/api/candidates',json=body);self.assertEqual(r.status_code,422);self.assertNotIn('input',r.text)
        r=await self.client.post('/api/jobs',json={**self.job(),'private':'SYNTH_PRIVATE_MARKER'})
        self.assertEqual(r.status_code,422);self.assertNotIn('SYNTH_PRIVATE_MARKER',r.text)
        r=await self.client.post('/api/candidates',content=b'x'*65537);self.assertEqual(r.status_code,413)
        for _ in range(5):self.assertEqual((await self.client.post('/api/login',json={'password':'SYNTH_INVALID'})).status_code,401)
        self.assertEqual((await self.client.post('/api/login',json={'password':self.password})).status_code,429)
    async def test_single_read_and_idempotent_create(self):
        await self.login()
        headers={'x-operation-id':secrets.token_hex(16)}
        first=await self.client.post('/api/jobs',json=self.job(),headers=headers)
        again=await self.client.post('/api/jobs',json=self.job(),headers=headers)
        self.assertEqual(first.json()['uid'],again.json()['uid'])
        self.assertEqual(len((await self.client.get('/api/jobs')).json()),1)
        self.assertEqual((await self.client.get('/api/jobs/'+first.json()['uid'])).status_code,200)
        self.assertEqual((await self.client.get('/api/candidates/missing')).status_code,404)
        self.assertEqual((await self.client.post('/api/jobs',json={**self.job(),'title':'Different'},headers=headers)).status_code,409)

    async def test_expired_session_and_login_redaction(self):
        await self.login()
        with self.store.connect() as db:db.execute('UPDATE sessions SET expires=0')
        self.assertEqual((await self.client.get('/api/state')).status_code,401)
        marker='SYNTH_SECRET_INVALID_TYPE'
        r=await self.client.post('/api/login',json={'password':{'secret':marker}})
        self.assertEqual(r.status_code,422);self.assertNotIn(marker,r.text)

    async def test_schema_future_rejected(self):
        with self.store.connect() as db:db.execute('PRAGMA user_version=999')
        with self.assertRaises(RuntimeError):self.store.initialize()

if __name__=='__main__':unittest.main()
