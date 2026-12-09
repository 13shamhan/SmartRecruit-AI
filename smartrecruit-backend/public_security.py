"""Explicit local/public trust boundary. Uvicorn proxy-header parsing must be disabled."""
from collections import deque
from dataclasses import dataclass
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from starlette.responses import JSONResponse

ORIGIN=re.compile(r'https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com\Z')
PUBLIC_MAX_SECONDS=32_400  # Nine hours, shared with the launcher.
@dataclass(frozen=True)
class Policy:
    mode:str='local'
    config:Path|None=None
    run_id:str=''
    @classmethod
    def environment(cls):
        mode=os.environ.get('SMARTRECRUIT_MODE','local')
        if mode not in ('local','public'):raise RuntimeError('Invalid application mode')
        if mode=='local':return cls()
        run_id=os.environ.get('SMARTRECRUIT_PUBLIC_RUN','')
        config=os.environ.get('SMARTRECRUIT_PUBLIC_CONFIG','')
        if not re.fullmatch('[a-f0-9]{32}',run_id) or not config or not Path(config).is_absolute():
            raise RuntimeError('Public mode requires explicit run ID and absolute admission file')
        return cls(mode,Path(config),run_id)
    def admission(self):
        if self.mode!='public':return None
        try:
            if self.config.stat().st_size>4096:return None
            data=json.loads(self.config.read_text(encoding='utf-8'))
            if data.get('run_id')!=self.run_id or data.get('enabled') is not True:return None
            if not ORIGIN.fullmatch(data.get('origin','')):return None
            lease=data.get('lease_until',0)
            if not isinstance(lease,(int,float)) or not math.isfinite(lease) or not time.time()<lease<=time.time()+30:return None
            expires=data.get('expires',0)
            if not isinstance(expires,(int,float)) or not math.isfinite(expires) or not time.time()<expires<=time.time()+PUBLIC_MAX_SECONDS:return None
            return data['origin']
        except (OSError,ValueError,TypeError,AttributeError):return None

class Boundary:
    def __init__(self,app,policy):
        self.app=app;self.policy=policy;self.requests=deque();self.lock=threading.Lock()
    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        async def reject(code,message):
            await JSONResponse({'detail':message},status_code=code,headers={'Cache-Control':'no-store'})(scope,receive,send)
        headers={}
        for k,v in scope.get('headers',[]):headers.setdefault(k.lower(),[]).append(v.decode('latin-1'))
        if len(headers.get(b'host',[]))!=1:return await reject(400,'Недопустимый Host')
        host=headers[b'host'][0].lower()
        local=bool(re.fullmatch(r'(?:127\.0\.0\.1|localhost|test)(?::[0-9]{1,5})?',host))
        proxy=any(k in headers for k in (b'x-forwarded-proto',b'x-forwarded-host',b'x-forwarded-for',b'forwarded',b'x-forwarded-port'))
        scope['sr_public']=False
        if self.policy.mode=='local':
            if not local:return await reject(400,'Недопустимый Host')
            if proxy:return await reject(400,'Proxy-заголовки запрещены в локальном режиме')
        else:
            try:loopback=ipaddress.ip_address(scope.get('client',('',0))[0]).is_loopback
            except ValueError:loopback=False
            # This endpoint is only for the local launcher, never through the public host.
            if scope['path']=='/internal/public-ready' and local and not proxy and loopback:
                return await self.app(scope,receive,send)
            origin=self.policy.admission()
            if not origin:return await reject(503,'Публичный доступ выключен')
            if not loopback:return await reject(400,'Недоверенный обратный прокси')
            if host!=origin[8:]:return await reject(400,'Недопустимый Host')
            if headers.get(b'x-forwarded-proto')!=['https']:return await reject(400,'Требуется HTTPS через доверенный локальный туннель')
            if any(k in headers for k in (b'forwarded',b'x-forwarded-host',b'x-forwarded-port')):
                return await reject(400,'Неоднозначные proxy-заголовки')
            scope['scheme']='https';scope['sr_public']=True;scope['sr_origin']=origin
            if scope['path'].startswith('/internal/'):return await reject(404,'Не найдено')
            # Ignore claimed visitor IPs. A shared limit remains effective with spoofed XFF.
            now=time.monotonic()
            with self.lock:
                while self.requests and self.requests[0]<=now-60:self.requests.popleft()
                limited=len(self.requests)>=300
                if not limited:self.requests.append(now)
            if limited:return await reject(429,'Слишком много запросов; повторите позже')
            if scope['method'] not in ('GET','HEAD','OPTIONS') and headers.get(b'origin')!=[origin]:
                return await reject(403,'Требуется Origin текущего HTTPS-сайта')
        if len(headers.get(b'origin',[]))>1:return await reject(403,'Неоднозначный Origin')
        await self.app(scope,receive,send)

def cookie_name(request):return '__Host-sr_session' if request.scope.get('sr_public') else 'sr_session'
def session_token(request,token):
    return 'public:'+request.scope['sr_origin']+':'+token if request.scope.get('sr_public') else token
