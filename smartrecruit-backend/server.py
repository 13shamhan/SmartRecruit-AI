"""Stage 1 local application. Legacy Ollama implementation remains in app.py."""
from contextlib import asynccontextmanager
import hashlib
import json
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi import FastAPI, APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from public_security import Policy, Boundary, cookie_name, session_token

import app as legacy
from storage import Store, verify

WEB = Path(__file__).resolve().parent.parent / 'web'

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

class Job(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    title: str = Field(min_length=1, max_length=100)
    skills: str = Field(min_length=1, max_length=2000)
    years: float = Field(ge=0, le=60)
    weight: float = Field(ge=0, le=100)
    @field_validator('title', 'skills')
    @classmethod
    def nonblank(cls, value):
        if not value.strip(): raise ValueError('Blank')
        return value.strip()

class Candidate(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    id: str = Field(min_length=1, max_length=30, pattern=r'^[A-Za-zА-Яа-яЁё0-9_-]+$')
    skills: str = Field(default='', max_length=2000)
    years: float | None = Field(default=None, ge=0, le=60)
    note: str = Field(default='', max_length=10000)

class Login(BaseModel):
    model_config = ConfigDict(extra='forbid')
    password: str = Field(min_length=1, max_length=256)

class Active(BaseModel):
    uid: str

async def authorize(request: Request):
    store = request.app.state.store
    token = request.cookies.get(cookie_name(request), '')
    with store.connect() as db:
        session = db.execute('SELECT * FROM sessions WHERE token=? AND expires>?', (token_hash(session_token(request,token)), time.time())).fetchone()
    if not session: raise HTTPException(401, 'Войдите в демонстрационное пространство')
    if request.method not in ('GET','HEAD','OPTIONS'):
        if not secrets.compare_digest(request.headers.get('x-csrf-token',''), session['csrf']):
            raise HTTPException(403, 'Ошибка CSRF; обновите страницу')
    return {**dict(session),'public':request.scope.get('sr_public',False)}


def create_app(directory=None,policy=None):
    policy=policy or Policy.environment()
    store = Store(directory)
    @asynccontextmanager
    async def lifespan(application):
        store.initialize()
        async with legacy.lifespan(legacy.app):
            yield
    application = FastAPI(title='SmartRecruit AI', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    application.state.store = store
    application.state.security_policy=policy

    @application.middleware('http')
    async def safety(request, call_next):
        if request.method not in ('GET','HEAD','OPTIONS'):
            origin = request.headers.get('origin')
            expected = f'{request.url.scheme}://{request.headers.get("host", "")}'
            if origin and origin != expected:
                return JSONResponse(status_code=403, content={'detail':'Недопустимый Origin'})
            length = request.headers.get('content-length')
            if length and (not length.isdigit() or int(length) > 65536):
                return JSONResponse(status_code=413,content={'detail':'Слишком большой запрос'})
            # Bound streamed bodies too, before parsing JSON.
            data = bytearray()
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data)>65536:
                    return JSONResponse(status_code=413,content={'detail':'Слишком большой запрос'})
            request._body = bytes(data)
        try:
            response = await call_next(request)
        except Exception:
            # Do not log request bodies, credentials or exception representations.
            return JSONResponse(status_code=500,content={'detail':'Внутренняя ошибка; повторите запрос'})
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    @application.exception_handler(RequestValidationError)
    async def validation(request, exc):
        return JSONResponse(status_code=422, content={'detail':'Проверьте поля: типы, длину и допустимые значения'})

    @application.get('/')
    async def index(): return FileResponse(WEB/'index.html')

    for filename in ('style.css','app.js','scoring.js'):
        def asset_handler(name):
            async def asset(): return FileResponse(WEB/name)
            return asset
        application.add_api_route('/'+filename, asset_handler(filename), methods=['GET'])

    @application.post('/api/login')
    def login(body: Login, request: Request):
        now=time.time()
        public=request.scope.get('sr_public',False)
        peer='public-global' if public else (request.client.host if request.client else 'local')
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM attempts WHERE at<?',(now-600,))
            count=db.execute('SELECT count(*) FROM attempts WHERE peer=?',(peer,)).fetchone()[0]
            if count>=5: raise HTTPException(429,'Слишком много попыток; подождите 10 минут')
            config=store.configuration()
            if not config: raise HTTPException(503,'Сначала выполните setup.py в терминале')
            if not verify(body.password,config):
                db.execute('INSERT INTO attempts VALUES (?,?)',(peer,now))
                db.commit()
                raise HTTPException(401,'Неверный пароль')
            if not public:db.execute('DELETE FROM attempts WHERE peer=?',(peer,))
            if public:
                total=db.execute("SELECT count(*) FROM attempts WHERE peer='public-total'").fetchone()[0]
                if total>=20:raise HTTPException(429,'Лимит входов за 10 минут исчерпан')
                db.execute("INSERT INTO attempts VALUES ('public-total',?)",(now,))
            db.execute('DELETE FROM sessions WHERE expires<?',(now,))
            token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
            db.execute('INSERT INTO sessions VALUES (?,?,?)',(token_hash(session_token(request,token)),csrf,now+14400))
        response=JSONResponse({'csrf':csrf})
        response.set_cookie(cookie_name(request),token,httponly=True,samesite='strict',secure=public,max_age=14400,path='/')
        return response

    protected=APIRouter(dependencies=[Depends(authorize)])
    @protected.get('/api/session')
    def session(auth=Depends(authorize)): return {'csrf':auth['csrf']}
    @protected.post('/api/logout')
    def logout(request:Request):
        with store.connect() as db:
            db.execute('DELETE FROM sessions WHERE token=?',(token_hash(session_token(request,request.cookies.get(cookie_name(request),''))),))
        response=JSONResponse({'ok':True}); response.delete_cookie(cookie_name(request),secure=request.scope.get('sr_public',False),httponly=True,samesite='strict'); return response

    def row_data(row):
        return {**json.loads(row['data']), 'uid':row['uid'],'version':row['version']}

    @protected.get('/api/state')
    def state():
        with store.connect() as db:
            rows=db.execute('SELECT * FROM records ORDER BY rowid').fetchall()
            active=db.execute("SELECT value FROM settings WHERE key='active'").fetchone()
        return {'jobs':[row_data(r) for r in rows if r['kind']=='jobs'],
                'candidates':[row_data(r) for r in rows if r['kind']=='candidates'],
                'active':active[0] if active else None}

    @protected.put('/api/active')
    def active(body:Active):
        with store.connect() as db:
            if not db.execute("SELECT 1 FROM records WHERE kind='jobs' AND uid=?",(body.uid,)).fetchone():
                raise HTTPException(404,'Вакансия не найдена')
            db.execute("INSERT INTO settings VALUES ('active',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(body.uid,))
        return {'ok':True}

    def register(kind, model):
        def create(body:dict, request:Request):
            parsed=model.model_validate(body)
            operation=request.headers.get('x-operation-id','')
            import re
            if operation and not re.fullmatch('[a-f0-9]{32}',operation): raise HTTPException(400,'Неверный ID операции')
            uid=operation or secrets.token_hex(16)
            if operation:
                with store.connect() as db:
                    existing=db.execute('SELECT * FROM records WHERE kind=? AND uid=?',(kind,uid)).fetchone()
                    if existing:
                        if json.loads(existing['data'])!=parsed.model_dump(): raise HTTPException(409,'Операция уже использована')
                        return row_data(existing)
            key=parsed.id.casefold() if kind=='candidates' else uid
            try:
                with store.connect() as db:
                    db.execute('INSERT INTO records(kind,uid,key,data) VALUES (?,?,?,?)',(kind,uid,key,parsed.model_dump_json()))
                    if kind=='jobs':
                        db.execute("INSERT INTO settings VALUES ('active',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(uid,))
            except sqlite3.IntegrityError: raise HTTPException(409,'ID уже существует')
            return {**parsed.model_dump(),'uid':uid,'version':1}
        def update(uid:str, body:dict, request:Request):
            parsed=model.model_validate(body)
            version=request.headers.get('if-match','')
            if not version.isdigit(): raise HTTPException(428,'Нужна версия записи')
            try:
                with store.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    if kind=='candidates':
                        previous=db.execute('SELECT data FROM records WHERE kind=? AND uid=?',(kind,uid)).fetchone()
                        if previous and json.loads(previous['data'])['note']!=parsed.note:
                            has_analysis=db.execute('SELECT 1 FROM analyses WHERE candidate=? LIMIT 1',(uid,)).fetchone()
                            if has_analysis:
                                parsed.skills='';parsed.years=None
                            db.execute("UPDATE analyses SET status='stale' WHERE candidate=?",(uid,))
                    result=db.execute('UPDATE records SET data=?, key=?, version=version+1 WHERE kind=? AND uid=? AND version=?',
                        (parsed.model_dump_json(),parsed.id.casefold() if kind=='candidates' else uid,kind,uid,int(version)))
                    if result.rowcount!=1: raise HTTPException(409,'Запись изменена или удалена. Обновите данные')
            except sqlite3.IntegrityError: raise HTTPException(409,'ID уже существует')
            return {**parsed.model_dump(),'uid':uid,'version':int(version)+1}
        def delete(uid:str, request:Request):
            version=request.headers.get('if-match','')
            if not version.isdigit(): raise HTTPException(428,'Нужна версия записи')
            store.backup()
            with store.connect() as db:
                result=db.execute('DELETE FROM records WHERE kind=? AND uid=? AND version=?',(kind,uid,int(version)))
                if result.rowcount!=1: raise HTTPException(409,'Запись изменена или удалена')
                if kind=='jobs':
                    db.execute("DELETE FROM settings WHERE key='active' AND value=?",(uid,))
            return {'ok':True}
        def read(uid:str):
            with store.connect() as db:
                row=db.execute('SELECT * FROM records WHERE kind=? AND uid=?',(kind,uid)).fetchone()
            if not row: raise HTTPException(404,'Запись не найдена')
            return row_data(row)
        protected.add_api_route('/api/'+kind+'/{uid}',read,methods=['GET'])
        protected.add_api_route('/api/'+kind,create,methods=['POST'])
        protected.add_api_route('/api/'+kind+'/{uid}',update,methods=['PUT'])
        protected.add_api_route('/api/'+kind+'/{uid}',delete,methods=['DELETE'])
        @protected.get('/api/'+kind)
        def listing():
            with store.connect() as db:
                return [row_data(row) for row in db.execute('SELECT * FROM records WHERE kind=? ORDER BY rowid',(kind,))]
    register('jobs',Job); register('candidates',Candidate)
    # Service wrapper only: legacy extraction code, models and prompt unchanged.
    from ai_workflow import register as register_ai
    register_ai(protected,application,store,authorize)
    application.include_router(protected)
    application.add_api_route('/health',legacy.health,methods=['GET'],dependencies=[Depends(authorize)])

    from pydantic import ValidationError
    @application.exception_handler(ValidationError)
    async def model_error(request,exc): return JSONResponse(status_code=422,content={'detail':'Проверьте поля записи'})
    @application.get('/internal/public-ready')
    async def public_ready():
        return {'mode':policy.mode,'run_id':policy.run_id,'ready':bool(policy.admission()),
                'secure_cookie':policy.mode=='public','proxy_parser':'disabled-by-launcher'}
    application.add_middleware(Boundary,policy=policy)
    return application

app=create_app()
