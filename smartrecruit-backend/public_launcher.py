"""Manual public-mode supervisor. No installation, password reset or automatic startup."""
import argparse
import ctypes as ct
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import httpx
from public_security import ORIGIN,PUBLIC_MAX_SECONDS
from storage import Store

ROOT=Path(__file__).resolve().parent
NO_WINDOW=getattr(subprocess,'CREATE_NO_WINDOW',0)

def write_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    for _ in range(10):
        try:temporary.replace(path);return
        except PermissionError:time.sleep(.05)
    raise RuntimeError('Не удалось обновить файл допуска; доступ будет закрыт автоматически')

def identity(pid):
    if os.name!='nt':return None
    from ctypes import wintypes as w
    kernel=ct.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
    kernel.GetProcessTimes.argtypes=[w.HANDLE,ct.POINTER(w.FILETIME),ct.POINTER(w.FILETIME),ct.POINTER(w.FILETIME),ct.POINTER(w.FILETIME)]
    kernel.QueryFullProcessImageNameW.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,ct.POINTER(w.DWORD)]
    kernel.CloseHandle.argtypes=[w.HANDLE]
    handle=kernel.OpenProcess(0x1000,False,pid)
    if not handle:return None
    try:
        created,exited,kernel_time,user_time=w.FILETIME(),w.FILETIME(),w.FILETIME(),w.FILETIME()
        if not kernel.GetProcessTimes(handle,ct.byref(created),ct.byref(exited),ct.byref(kernel_time),ct.byref(user_time)):return None
        name=ct.create_unicode_buffer(32768);length=w.DWORD(len(name))
        if not kernel.QueryFullProcessImageNameW(handle,0,name,ct.byref(length)):return None
        return {'pid':pid,'created':(created.dwHighDateTime<<32)|created.dwLowDateTime,'exe':name.value.lower()}
    finally:kernel.CloseHandle(handle)

def alive(record):return bool(record and identity(record['pid'])==record)
def terminate_record(record):
    if alive(record):
        import signal
        os.kill(record['pid'],signal.SIGTERM)

def paths(store):
    base=store.directory/'public'
    return base,base/'state.json',base/'admission.json',base/'stop.request'

def revoke(config):
    if config.exists():
        try:data=json.loads(config.read_text(encoding='utf-8'));data['enabled']=False;data['lease_until']=0;write_json(config,data)
        except (OSError,ValueError):config.unlink(missing_ok=True)

def stop(store):
    base,state_file,config,stop_file=paths(store)
    if not state_file.exists():
        revoke(config);print('Управляемый публичный запуск не найден. Допуск закрыт.');return
    # A corrupt state must never prevent admission revocation. The supervisor
    # observes this stop flag even when process identities cannot be recovered.
    stop_file.write_text('stop',encoding='ascii')
    revoke(config)
    try:state=json.loads(state_file.read_text(encoding='utf-8'))
    except (OSError,ValueError):raise RuntimeError('Повреждён файл состояния; допуск отозван, остановка запрошена; чужие процессы не затрагивались')
    if not re.fullmatch('[a-f0-9]{32}',state.get('run_id','')):raise RuntimeError('Некорректный файл состояния; процессы не остановлены')
    revoke(config);stop_file.write_text(state['run_id'],encoding='ascii')
    for _ in range(40):
        if not state_file.exists():print('Публичный доступ выключен.');return
        time.sleep(.25)
    # Only exact PID + creation time + executable identities recorded by this launcher.
    for key in ('tunnel','backend','owner'):terminate_record(state.get(key))
    state_file.unlink(missing_ok=True)
    print('Допуск закрыт; собственные процессы завершены.')

def check_components(store,cloudflared):
    if not store.path.is_file() or not store.configuration():raise RuntimeError('Рабочая база/пароль не настроены. Не выполняйте сброс; проверьте папку данных')
    config=store.configuration()
    if not re.fullmatch('[a-f0-9]{32}',config.get('salt','')) or not re.fullmatch('[a-f0-9]{128}',config.get('hash','')):raise RuntimeError('Некорректный формат конфигурации пароля')
    if not cloudflared.is_file():raise RuntimeError('cloudflared не найден. Используйте официальный Windows-бинарник Cloudflare в tools/cloudflared.exe')
    subprocess.run([str(cloudflared),'--version'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW)
    with httpx.Client(trust_env=False,timeout=5) as client:
        response=client.get('http://127.0.0.1:11434/api/tags');response.raise_for_status()
        from app import MODEL
        if MODEL not in [m['name'] for m in response.json()['models']]:raise RuntimeError('Нужная локальная модель Ollama недоступна')
    table=subprocess.run(['netstat','-ano','-p','tcp'],capture_output=True,text=True,creationflags=NO_WINDOW,check=True).stdout
    listeners=[line.split()[1] for line in table.splitlines() if 'LISTENING' in line and line.split()[1].endswith(':11434')]
    if not listeners or any(address not in ('127.0.0.1:11434','[::1]:11434') for address in listeners):raise RuntimeError('Ollama должна слушать только loopback; запуск отменён')
    with socket.socket() as probe:
        try:probe.bind(('127.0.0.1',8000))
        except OSError:raise RuntimeError('Порт 8000 занят. Остановите свой локальный run.py через Ctrl+C; чужой процесс не будет изменён')
    env={**os.environ,'SMARTRECRUIT_MODE':'local'}
    check=subprocess.run([sys.executable,'-m','unittest','-q','test_public','test_public_launcher'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW,timeout=90)
    if check.returncode:raise RuntimeError('Предпусковые тесты безопасности не прошли; туннель не запущен')
    store.backup()

def start(store,cloudflared):
    base,state_file,config,stop_file=paths(store)
    if state_file.exists():
        state=json.loads(state_file.read_text(encoding='utf-8'))
        if alive(state.get('owner')):raise RuntimeError('Публичный режим уже запущен; используйте stop-public.ps1')
        stop(store)
    print('Проверка компонентов и защиты перед запуском…',flush=True)
    check_components(store,cloudflared)
    base.mkdir(parents=True,exist_ok=True);stop_file.unlink(missing_ok=True)
    run_id=secrets.token_hex(16);expires=time.time()+PUBLIC_MAX_SECONDS
    admission={'enabled':False,'run_id':run_id,'origin':'','expires':expires,'lease_until':0}
    write_json(config,admission)
    state={'run_id':run_id,'owner':identity(os.getpid()),'origin':None,'backend':None,'tunnel':None}
    if not state['owner']:raise RuntimeError('Не удалось подтвердить идентификатор управляющего процесса')
    write_json(state_file,state)
    env={**os.environ,'SMARTRECRUIT_MODE':'public','SMARTRECRUIT_DATA_DIR':str(store.directory),'SMARTRECRUIT_PUBLIC_CONFIG':str(config),'SMARTRECRUIT_PUBLIC_RUN':run_id}
    backend=tunnel=None
    try:
        backend=subprocess.Popen([sys.executable,'run.py'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW)
        state['backend']=identity(backend.pid)
        if not state['backend']:raise RuntimeError('Не удалось подтвердить идентификатор собственного FastAPI')
        write_json(state_file,state)
        with httpx.Client(base_url='http://127.0.0.1:8000',trust_env=False,timeout=3) as client:
            for _ in range(30):
                if backend.poll() is not None:raise RuntimeError('FastAPI не запустился; внешний доступ закрыт')
                try:
                    ready=client.get('/internal/public-ready').json()
                    if ready.get('run_id')==run_id and ready.get('mode')=='public' and not ready['ready']:break
                except (httpx.HTTPError,ValueError):pass
                time.sleep(.2)
            else:raise RuntimeError('Проверка готовности FastAPI не пройдена')
            urls=queue.Queue()
            # Explicit empty private configuration prevents an unrelated named-tunnel config.
            empty_config=base/'quick-empty.yml';empty_config.write_text('{}\n',encoding='utf-8')
            tunnel_env={k:v for k,v in os.environ.items() if not k.upper().startswith(('TUNNEL_','CLOUDFLARE_','CF_'))}
            tunnel=subprocess.Popen([str(cloudflared),'tunnel','--config',str(empty_config),'--no-autoupdate','--url','http://127.0.0.1:8000','--metrics','127.0.0.1:0','--loglevel','info','--management-diagnostics=false'],cwd=ROOT,env=tunnel_env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',creationflags=NO_WINDOW)
            state['tunnel']=identity(tunnel.pid)
            if not state['tunnel']:raise RuntimeError('Не удалось подтвердить идентификатор собственного туннеля')
            write_json(state_file,state)
            def read_tunnel():
                for line in tunnel.stdout:
                    # Do not persist cloudflared output or headers. Only retain the public URL.
                    for url in re.findall(r'https://[a-z0-9-]+\.trycloudflare\.com',line):
                        if ORIGIN.fullmatch(url):urls.put(url)
            threading.Thread(target=read_tunnel,daemon=True).start()
            origin=None
            for _ in range(120):
                if tunnel.poll() is not None:raise RuntimeError('Cloudflare завершил запуск без адреса; проверьте сеть и доступность Quick Tunnel')
                try:origin=urls.get(timeout=.5);break
                except queue.Empty:pass
            if not origin:raise RuntimeError('Cloudflare не предоставил HTTPS-адрес за 60 секунд')
            admission.update(enabled=True,origin=origin,lease_until=time.time()+20);write_json(config,admission)
            headers={'Host':origin[8:],'X-Forwarded-Proto':'https'}
            if client.get('/api/state',headers=headers).status_code!=401:raise RuntimeError('Защита данных не прошла контрольную проверку')
            if client.get('/',headers={**headers,'Host':'other.trycloudflare.com'}).status_code!=400:raise RuntimeError('Host-защита не прошла проверку')
            if client.post('/api/login',headers={**headers,'Origin':'https://evil.invalid'},json={}).status_code!=403:raise RuntimeError('Origin-защита не прошла проверку')
            state['origin']=origin;write_json(state_file,state)
            print('HTTPS: '+origin,flush=True)
            print('Режим активен до закрытия этого терминала, stop-public.ps1 или 9 часов. Ctrl+C выключает доступ.',flush=True)
            while time.time()<expires and not stop_file.exists():
                if backend.poll() is not None or tunnel.poll() is not None:raise RuntimeError('Один из процессов завершился; доступ отозван')
                admission['lease_until']=time.time()+20;write_json(config,admission);time.sleep(2)
    finally:
        revoke(config)
        for process in (tunnel,backend):
            if process and process.poll() is None:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
        if tunnel and tunnel.stdout:tunnel.stdout.close()
        state_file.unlink(missing_ok=True);stop_file.unlink(missing_ok=True)
        print('Публичный доступ закрыт. Ollama и другие приложения не останавливались.',flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['start','stop']);parser.add_argument('--data-dir');parser.add_argument('--cloudflared')
    args=parser.parse_args();store=Store(args.data_dir)
    try:
        if args.action=='stop':stop(store)
        else:
            executable=Path(args.cloudflared or shutil.which('cloudflared') or ROOT.parent/'tools/cloudflared.exe').resolve()
            start(store,executable)
    except KeyboardInterrupt:print('Остановлено пользователем.')
    except Exception as error:
        # No exception reprs containing requests, credentials or model content.
        safe=str(error) if isinstance(error,RuntimeError) else 'Не удалось выполнить операцию. Проверьте компоненты, сеть и локальную конфигурацию.'
        print(safe,file=sys.stderr);sys.exit(1)
if __name__=='__main__':main()
