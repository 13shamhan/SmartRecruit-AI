import unittest,asyncio,json,secrets,tempfile
import httpx
import app as engine
from server import create_app
from storage import Store,password_record

class ProposalFlow(unittest.IsolatedAsyncioTestCase):
 async def test_proposal_is_persisted_but_never_auto_confirmed(self):
  with tempfile.TemporaryDirectory() as directory:
   store=Store(directory);store.initialize();password=secrets.token_urlsafe(24)
   (store.directory/'credentials.json').write_text(json.dumps(password_record(password)))
   app=create_app(directory)
   payload={'skills':[{'name':'Работал с Python и SQL','evidence':'Работал с Python и SQL'}],'experience':['Три года работаю разработчиком'],'unknown':[]}
   def handler(request):return httpx.Response(200,json={'model':engine.MODEL,'done':True,'message':{'content':json.dumps(payload)}})
   async with httpx.AsyncClient(transport=httpx.MockTransport(handler),base_url=engine.OLLAMA_URL) as upstream:
    app.dependency_overrides[engine.get_ollama]=lambda:upstream
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
     r=await client.post('/api/login',json={'password':password});client.headers['x-csrf-token']=r.json()['csrf']
     j=(await client.post('/api/jobs',json={'title':'Synthetic','skills':'Python, SQL','years':3,'weight':70})).json()
     text='Три года работаю разработчиком. Работал с Python и SQL.'
     c=(await client.post('/api/candidates',json={'id':'SYNTH_QUALITY','note':text,'skills':'','years':None})).json()
     r=await client.post('/api/candidates/'+c['uid']+'/analyze',headers={'if-match':'1'});self.assertEqual(r.status_code,200)
     a=r.json();self.assertEqual({s['name'] for s in a['result']['skills']},{'Python','SQL'});self.assertEqual(a['result']['experience_proposal']['years'],3)
     self.assertIsNone((await client.get('/api/candidates/'+c['uid'])).json()['years'])
     self.assertEqual((await client.get('/api/jobs/'+j['uid']+'/ranking')).json()[0]['score'],0)
     a2=(await client.get('/api/candidates/'+c['uid']+'/analysis')).json();self.assertEqual(a2['result']['experience_proposal']['years'],3)
     r=await client.post('/api/candidates/'+c['uid']+'/confirm',json={'analysis_uid':a['uid'],'skills':'Python, SQL','years':2},headers={'if-match':'1'})
     self.assertEqual(r.status_code,200)
     self.assertEqual((await client.get('/api/candidates/'+c['uid'])).json()['years'],2)
     self.assertEqual((await client.get('/api/jobs/'+j['uid']+'/ranking')).json()[0]['score'],90)
if __name__=='__main__':unittest.main()
