"""Real loopback HTTP, process restart, independent cookies, backup and log check."""
import json
from pathlib import Path
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from time import sleep
import httpx
from storage import Store,password_record

out=Path(__file__).resolve().parent/'stage3-results'/'local';out.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as directory:
    store=Store(directory);store.initialize();password=secrets.token_urlsafe(30)
    (store.directory/'credentials.json').write_text(json.dumps(password_record(password)))
    with socket.socket() as socket_:
        socket_.bind(('127.0.0.1',8011));port=socket_.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env={**os.environ,'SMARTRECRUIT_DATA_DIR':directory}
    logpath=Path(directory)/'server.log'
    def start():
        log=logpath.open('a',encoding='utf-8')
        proc=subprocess.Popen([sys.executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port',str(port),'--no-access-log'],cwd=Path(__file__).resolve().parent,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(20):
                if proc.poll() is not None:raise RuntimeError('Startup failed')
                try:
                    if httpx.get(base,trust_env=False,timeout=3).status_code==200:return proc,log
                except (httpx.ConnectError,httpx.ConnectTimeout):pass
                sleep(.1)
            raise RuntimeError('Startup timeout')
        except Exception:
            if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
            log.close()
            raise
    def stop(proc,log):proc.terminate();proc.wait(timeout=30);log.close()
    proc,log=start()
    try:
        with httpx.Client(base_url=base,trust_env=False,timeout=70) as one,httpx.Client(base_url=base,trust_env=False,timeout=70) as two:
            assert one.get('/api/state').status_code==401
            tokens=[]
            for client in (one,two):
                r=client.post('/api/login',json={'password':password});assert r.status_code==200
                client.headers['x-csrf-token']=r.json()['csrf'];tokens.extend([r.json()['csrf'],client.cookies['sr_session']])
            job=one.post('/api/jobs',json={'title':'SYNTH Live','skills':'Python, SQL','years':2,'weight':70}).json()
            marker='SYNTH_RESUME_'+secrets.token_hex(8)
            candidate=one.post('/api/candidates',json={'id':'SYNTH_LIVE','skills':'','years':None,'note':marker}).json()
            assert two.get('/api/state').json()['candidates'][0]['note']==marker
            invalid=one.post('/api/jobs',json={'private':marker});assert invalid.status_code==422 and marker not in invalid.text
            one.get('/?private='+marker)
            # Real requests to installed Ollama; no mock transports or patched model.
            from time import perf_counter
            results=[]
            samples=[('ordinary','Кандидат 3 года работает с Python, знает SQL. Java не знаю.'),('no_skills','Синтетический кандидат ищет работу. Навыки и опыт не указаны.')]
            for name,text in samples:
                item=one.post('/api/candidates',json={'id':'SYNTH_'+name,'skills':'','years':None,'note':text}).json()
                timer=perf_counter()
                response=one.post('/api/candidates/'+item['uid']+'/analyze',headers={'if-match':str(item['version'])})
                result={'case':name,'status':response.status_code,'wall_seconds':round(perf_counter()-timer,3),'body':response.json()}
                results.append(result)
                assert response.status_code==200,result
                before=one.get('/api/jobs/'+job['uid']+'/ranking').json()
                assert next(r for r in before if r['uid']==item['uid'])['score']==0
                aid=response.json()['uid']
                if name=='ordinary':
                    found=' '.join(s['name'].lower() for s in response.json()['result']['skills'])
                    assert 'python' in found and 'sql' in found
                    assert not any(s['name'].lower()=='java' for s in response.json()['result']['skills'])
                    confirm=one.post('/api/candidates/'+item['uid']+'/confirm',json={'analysis_uid':aid,'skills':'Python, SQL','years':3},headers={'if-match':'1'})
                    assert confirm.status_code==200
                else:
                    assert response.json()['result']['skills']==[]
                # Respect the same production cooldown instead of disabling it.
                remaining=10-(perf_counter()-timer)
                if name!=samples[-1][0] and remaining>0:sleep(remaining+.1)
            (out/'real-ai.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
            stop(proc,log);proc,log=start()
            state=two.get('/api/state');assert state.status_code==200
            assert state.json()['candidates'][0]['note']==marker
            assert state.json()['jobs'][0]['uid']==job['uid']
            assert one.get('/api/candidates/'+item['uid']+'/analysis').json()['uid']==aid
            assert one.get('/api/jobs/'+job['uid']+'/ranking').status_code==200
            backup=store.backup()
            restored=Store(Path(directory)/'restored');restored.directory.mkdir()
            import shutil
            shutil.copy2(backup,restored.path);restored.initialize()
            with restored.connect() as db:
                assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                assert db.execute('SELECT count(*) FROM records').fetchone()[0]==4
            assert two.post('/api/logout').status_code==200
            assert two.get('/api/state').status_code==401
    finally:stop(proc,log)
    logs=logpath.read_text(encoding='utf-8')
    assert all(secret not in logs for secret in [password,marker,*tokens])
    (out/'live-server.log').write_text(logs,encoding='utf-8')
    result={'real_model_requests':2,'passed':True,'real_process_restart':True,'independent_http_sessions':2,'backup_restore':True,'log_markers_absent':True,'static_site':True}
    (out/'stage2-live.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
