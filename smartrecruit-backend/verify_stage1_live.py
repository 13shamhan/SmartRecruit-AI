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

out=Path(__file__).resolve().parent/'stage1-results';out.mkdir(exist_ok=True)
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
        with httpx.Client(base_url=base,trust_env=False) as one,httpx.Client(base_url=base,trust_env=False) as two:
            assert one.get('/api/state').status_code==401
            tokens=[]
            for client in (one,two):
                r=client.post('/api/login',json={'password':password});assert r.status_code==200
                client.headers['x-csrf-token']=r.json()['csrf'];tokens.extend([r.json()['csrf'],client.cookies['sr_session']])
            job=one.post('/api/jobs',json={'title':'SYNTH Live','skills':'Python, SQL','years':2,'weight':70}).json()
            marker='SYNTH_RESUME_'+secrets.token_hex(8)
            candidate=one.post('/api/candidates',json={'id':'SYNTH_LIVE','skills':'Python','years':1,'note':marker}).json()
            assert two.get('/api/state').json()['candidates'][0]['note']==marker
            invalid=one.post('/api/jobs',json={'private':marker});assert invalid.status_code==422 and marker not in invalid.text
            one.get('/?private='+marker)
            stop(proc,log);proc,log=start()
            state=two.get('/api/state');assert state.status_code==200
            assert state.json()['candidates'][0]['note']==marker
            assert state.json()['jobs'][0]['uid']==job['uid']
            backup=store.backup()
            restored=Store(Path(directory)/'restored');restored.directory.mkdir()
            import shutil
            shutil.copy2(backup,restored.path);restored.initialize()
            with restored.connect() as db:
                assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
                assert db.execute('SELECT count(*) FROM records').fetchone()[0]==2
            assert two.post('/api/logout').status_code==200
            assert two.get('/api/state').status_code==401
    finally:stop(proc,log)
    logs=logpath.read_text(encoding='utf-8')
    assert all(secret not in logs for secret in [password,marker,*tokens])
    (out/'live-server.log').write_text(logs,encoding='utf-8')
    result={'passed':True,'real_process_restart':True,'independent_http_sessions':2,'backup_restore':True,'log_markers_absent':True,'static_site':True}
    (out/'live.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
