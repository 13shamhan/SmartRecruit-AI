import json,os,secrets,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from public_security import Policy
from server import create_app
from storage import Store,password_record

class PublicSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name);self.store=Store(self.path);self.store.initialize()
        self.password=secrets.token_urlsafe(24);(self.path/'credentials.json').write_text(json.dumps(password_record(self.password)))
        self.origin='https://synthetic-demo.trycloudflare.com';self.run_id=secrets.token_hex(16);self.file=self.path/'admission.json'
        self.write_admission();self.policy=Policy('public',self.file,self.run_id)
        self.app=create_app(self.path,policy=self.policy)
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url=self.origin,headers={'x-forwarded-proto':'https','Origin':self.origin})
    def write_admission(self,**updates):
        data={'enabled':True,'run_id':self.run_id,'origin':self.origin,'expires':time.time()+3600,'lease_until':time.time()+20};data.update(updates)
        self.file.write_text(json.dumps(data))
    async def asyncTearDown(self):await self.client.aclose();self.temp.cleanup()
    async def login(self):
        r=await self.client.post('/api/login',json={'password':self.password});self.assertEqual(r.status_code,200)
        self.client.headers['x-csrf-token']=r.json()['csrf'];return r
    async def test_https_cookie_and_logout(self):
        r=await self.login();cookie=r.headers['set-cookie']
        for value in ['__Host-sr_session=','Secure','HttpOnly','SameSite=strict','Path=/']:self.assertIn(value,cookie)
        self.assertNotIn('Domain=',cookie)
        self.assertEqual((await self.client.get('/api/state')).status_code,200)
        self.assertEqual((await self.client.post('/api/logout')).status_code,200)
        self.assertEqual((await self.client.get('/api/state')).status_code,401)
    async def test_csrf_and_origin(self):
        await self.login();body={'title':'Synthetic','skills':'Python','years':0,'weight':70}
        token=self.client.headers.pop('x-csrf-token')
        self.assertEqual((await self.client.post('/api/jobs',json=body)).status_code,403)
        self.client.headers['x-csrf-token']=token
        self.assertEqual((await self.client.post('/api/jobs',json=body,headers={'Origin':'https://other.trycloudflare.com'})).status_code,403)
        origin=self.client.headers.pop('Origin');self.assertEqual((await self.client.post('/api/jobs',json=body)).status_code,403)
        self.client.headers['Origin']=origin
        self.assertEqual((await self.client.post('/api/jobs',json=body)).status_code,200)
    async def test_host_and_proxy_headers(self):
        self.assertEqual((await self.client.get('/')).status_code,200)
        for host in ['other.trycloudflare.com','127.0.0.1:8000','evil.invalid']:
            self.assertEqual((await self.client.get('/',headers={'host':host})).status_code,400)
        for headers in [{'x-forwarded-proto':'http'},{'x-forwarded-proto':'https,http'},{'forwarded':'proto=https'},{'x-forwarded-host':'other.trycloudflare.com'},{'x-forwarded-port':'443'}]:
            self.assertEqual((await self.client.get('/',headers=headers)).status_code,400)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app,client=('203.0.113.50',123)),base_url=self.origin,headers={'x-forwarded-proto':'https'}) as untrusted:
            self.assertEqual((await untrusted.get('/')).status_code,400)
    async def test_local_mode_does_not_trust_forwarded_headers(self):
        app=create_app(self.path,policy=Policy())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as local:
            for header in ['x-forwarded-proto','x-forwarded-for','x-forwarded-host','forwarded']:
                self.assertEqual((await local.get('/',headers={header:'https'})).status_code,400)
    async def test_private_paths_and_unauthorized_data(self):
        for path in ['/api/state','/api/jobs','/api/candidates','/health']:
            self.assertEqual((await self.client.get(path)).status_code,401)
        for path in ['/internal/public-ready','/runtime/credentials.json','/runtime/smartrecruit.sqlite3','/runtime/backups/example.sqlite3','/storage.py','/.env','/openapi.json']:
            self.assertEqual((await self.client.get(path)).status_code,404)
    async def test_admission_fail_closed(self):
        for data in [{'enabled':False},{'lease_until':time.time()-1},{'origin':'https://*.trycloudflare.com'},{'origin':'https://synthetic-demo.trycloudflare.com.evil.invalid'},{'run_id':'wrong'},{'expires':time.time()-1},{'expires':time.time()+10*3600}]:
            self.write_admission(**data);self.assertEqual((await self.client.get('/')).status_code,503)
        self.file.write_text('not json');self.assertEqual((await self.client.get('/')).status_code,503)
        self.file.unlink();self.assertEqual((await self.client.get('/')).status_code,503)
    async def test_shared_login_limit_ignores_forged_ip_and_success(self):
        for i in range(4):
            self.assertEqual((await self.client.post('/api/login',json={'password':'SYNTHETIC-wrong'},headers={'x-forwarded-for':f'192.0.2.{i}'})).status_code,401)
        await self.login()  # Success must not reset public-global failed attempts.
        self.assertEqual((await self.client.post('/api/login',json={'password':'SYNTHETIC-wrong'})).status_code,401)
        self.assertEqual((await self.client.post('/api/login',json={'password':self.password},headers={'x-forwarded-for':'198.51.100.25'})).status_code,429)
    async def test_nine_hour_limit_and_expiry_with_renewed_lease(self):
        started=time.time();deadline=started+32_400
        with patch('public_security.time.time',return_value=started):
            self.write_admission(expires=deadline)
            self.assertEqual((await self.client.get('/')).status_code,200)
            self.write_admission(expires=deadline+1)
            self.assertEqual((await self.client.get('/')).status_code,503)
        # Renewal of the short lease must not extend the absolute deadline.
        for now,expected in [(deadline-1,200),(deadline,503),(deadline+1,503)]:
            with patch('public_security.time.time',return_value=now):
                self.write_admission(expires=deadline)
                self.assertEqual((await self.client.get('/')).status_code,expected)
    async def test_sessions_cannot_cross_origins_or_local_profile(self):
        await self.login();token=self.client.cookies['__Host-sr_session']
        self.origin='https://second-demo.trycloudflare.com';self.write_admission()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url=self.origin,headers={'x-forwarded-proto':'https'},cookies={'__Host-sr_session':token}) as other:
            self.assertEqual((await other.get('/api/state')).status_code,401)
        local=create_app(self.path,policy=Policy())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=local),base_url='http://127.0.0.1',cookies={'sr_session':token}) as c:
            self.assertEqual((await c.get('/api/state')).status_code,401)
    async def test_global_request_rate_limit(self):
        for i in range(300):self.assertEqual((await self.client.get('/missing',headers={'x-forwarded-for':str(i)})).status_code,404)
        self.assertEqual((await self.client.get('/')).status_code,429)
    async def test_ai_cooldown_is_shared_between_sessions(self):
        import app as legacy
        calls=[]
        def model(request):
            calls.append(1)
            return httpx.Response(200,json={'message':{'content':json.dumps({'skills':[],'experience':[],'unknown':['Навыки']})},'model':legacy.MODEL,'done':True})
        async with httpx.AsyncClient(transport=httpx.MockTransport(model),base_url='http://127.0.0.1:11434') as upstream:
            self.app.dependency_overrides[legacy.get_ollama]=lambda:upstream
            await self.login()
            self.assertEqual((await self.client.post('/analyze',json={'text':'Синтетический кандидат. Навыки не указаны.'})).status_code,200)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url=self.origin,headers={'x-forwarded-proto':'https','Origin':self.origin}) as second:
                response=await second.post('/api/login',json={'password':self.password})
                self.assertEqual(response.status_code,200)
                second.headers['x-csrf-token']=response.json()['csrf']
                self.assertEqual((await second.post('/analyze',json={'text':'Второй синтетический кандидат.'})).status_code,429)
            self.assertEqual(len(calls),1)
    async def test_wrong_environment_configuration(self):
        for env in [{'SMARTRECRUIT_MODE':'invalid'},{'SMARTRECRUIT_MODE':'public'},{'SMARTRECRUIT_MODE':'public','SMARTRECRUIT_PUBLIC_RUN':self.run_id,'SMARTRECRUIT_PUBLIC_CONFIG':'relative.json'}]:
            with patch.dict(os.environ,env,clear=True):
                with self.assertRaises(RuntimeError):Policy.environment()
    async def test_bootstrap_internal_readiness_not_public(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://127.0.0.1:8000') as local:
            self.assertEqual((await local.get('/internal/public-ready')).json()['run_id'],self.run_id)
            self.write_admission(enabled=False)
            self.assertFalse((await local.get('/internal/public-ready')).json()['ready'])

if __name__=='__main__':unittest.main()
