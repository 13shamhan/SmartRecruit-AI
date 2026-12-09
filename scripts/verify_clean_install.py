"""Real local smoke test, synthetic temporary data, no Ollama calls or public tunnel."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]
BACKEND=ROOT/'smartrecruit-backend'

def verify():
    checks={};started=time.perf_counter()
    def check(name,value):
        checks[name]=bool(value)
        if not value:raise RuntimeError('Check failed: '+name)
    with tempfile.TemporaryDirectory(prefix='smartrecruit-clean-') as temporary:
        directory=Path(temporary);data=directory/'data';logpath=directory/'server.log'
        password=secrets.token_urlsafe(24);marker='SYNTH_CLEAN_'+secrets.token_hex(8);sensitive=[password,marker]
        env={k:v for k,v in os.environ.items() if not k.startswith('SMARTRECRUIT_')}
        env.update(SMARTRECRUIT_DATA_DIR=str(data),SMARTRECRUIT_MODE='local',PYTHONIOENCODING='utf-8',PYTHONNOUSERSITE='1')
        # Exercise the actual interactive setup entry point, replacing only getpass.
        setup="import sys,runpy;from unittest.mock import patch;p=sys.stdin.read();\nwith patch('getpass.getpass',side_effect=[p,p]):runpy.run_path('setup.py',run_name='__main__')"
        result=subprocess.run([sys.executable,'-c',setup],cwd=BACKEND,env=env,input=password,text=True,capture_output=True,timeout=30)
        check('initial_setup',result.returncode==0 and (data/'smartrecruit.sqlite3').exists() and (data/'credentials.json').exists())
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1',0));port=reservation.getsockname()[1]
        base=f'http://127.0.0.1:{port}'
        process=log=None
        def start():
            nonlocal process,log
            log=logpath.open('a',encoding='utf-8')
            process=subprocess.Popen([sys.executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port',str(port),'--no-access-log','--no-proxy-headers'],cwd=BACKEND,env=env,stdout=log,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                if process.poll() is not None:raise RuntimeError('Smoke server failed to start')
                try:
                    if httpx.get(base,trust_env=False,timeout=2).status_code==200:return
                except httpx.HTTPError:pass
                time.sleep(.1)
            raise RuntimeError('Smoke server startup timed out')
        def stop():
            if process and process.poll() is None:
                process.terminate();process.wait(timeout=10)
            if log:log.close()
        try:
            start()
            with httpx.Client(base_url=base,trust_env=False,timeout=10) as first,httpx.Client(base_url=base,trust_env=False,timeout=10) as second:
                check('site_and_assets',all(first.get(p).status_code==200 for p in ['/','/style.css','/app.js','/scoring.js']))
                check('unauthorized_data_closed',first.get('/api/state').status_code==401)
                check('private_paths_closed',all(first.get(p).status_code==404 for p in ['/runtime/credentials.json','/runtime/smartrecruit.sqlite3','/storage.py']))
                for client in [first,second]:
                    response=client.post('/api/login',json={'password':password})
                    check('login',response.status_code==200)
                    client.headers['X-CSRF-Token']=response.json()['csrf']
                    sensitive.extend([response.json()['csrf'],client.cookies['sr_session']])
                check('new_space_empty',first.get('/api/state').json()['candidates']==[] and first.get('/api/state').json()['jobs']==[])
                job_response=first.post('/api/jobs',json={'title':'SYNTH clean install','skills':'Python, SQL','years':3,'weight':70})
                check('create_job',job_response.status_code==200);job=job_response.json()
                response=first.post('/api/candidates',json={'id':'SYNTH_CLEAN','skills':'Python','years':None,'note':marker})
                check('create_candidate',response.status_code==200);candidate=response.json()
                csrf=first.headers.pop('X-CSRF-Token')
                check('csrf_enforced',first.put('/api/active',json={'uid':job['uid']}).status_code==403)
                first.headers['X-CSRF-Token']=csrf
                response=first.put('/api/jobs/'+job['uid'],headers={'If-Match':'1'},json={'title':'SYNTH edited vacancy','skills':'Python, SQL','years':3,'weight':70})
                check('edit_job',response.status_code==200)
                response=first.put('/api/candidates/'+candidate['uid'],headers={'If-Match':'1'},json={'id':'SYNTH_CLEAN','skills':'Python, SQL','years':3,'note':marker})
                check('edit_candidate',response.status_code==200)
                check('second_session_sees_changes',second.get('/api/candidates/'+candidate['uid']).json()['years']==3)
                check('ranking',first.get('/api/jobs/'+job['uid']+'/ranking').json()[0]['score']==100)
                stop();start()
                check('restart_persistence',second.get('/api/candidates/'+candidate['uid']).json()['note']==marker and second.get('/api/jobs/'+job['uid']).json()['title']=='SYNTH edited vacancy')
                sys.path.insert(0,str(BACKEND))
                from storage import Store
                store=Store(data);backup=store.backup();restored=Store(directory/'restore');restored.directory.mkdir();shutil.copy2(backup,restored.path);restored.initialize()
                with restored.connect() as db:
                    check('backup_restore',db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and db.execute('SELECT count(*) FROM records').fetchone()[0]==2)
                check('logout',first.post('/api/logout').status_code==200 and first.get('/api/state').status_code==401)
        finally:stop()
        logs=logpath.read_text(encoding='utf-8')
        check('sensitive_markers_absent_from_logs',all(value not in logs for value in sensitive))
    return {'passed':all(checks.values()),'checks':checks,'seconds':round(time.perf_counter()-started,3),'temporary_data_removed':not directory.exists(),'real_ai_requests':0,'public_tunnel_started':False}

if __name__=='__main__':
    try:result=verify()
    except Exception as error:
        # Never print exception reprs that could contain requests or credentials.
        print(json.dumps({'passed':False,'error':str(error) if isinstance(error,RuntimeError) else type(error).__name__}));raise SystemExit(1)
    print(json.dumps(result))
