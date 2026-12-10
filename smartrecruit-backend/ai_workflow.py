"""Human-reviewed workflow over the single existing Ollama extractor."""
import asyncio
from datetime import datetime, timezone
import json
import re
import secrets
import time
from fastapi import Depends,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field
import app as legacy
from scoring import rank

# Conservative context filter. It deliberately sends borderline statements to human review.
CAUTION=re.compile(r'\bне\b|\bнет\b|отсутств|возможно|вероят|около|примерно|изуча|планир|хочу|начальн|неподтверж|не подтверж|без опыта',re.I)
def guarded(result,text):
    data=result.model_dump()
    data['raw_extraction']=result.model_dump()
    from resume_quality import normalize_skills,experience_proposal
    accepted,uncertain=normalize_skills(data['skills'],text)
    data['skills']=accepted
    data['experience_proposal']=experience_proposal(data['experience'],text)
    allowed={'навык':'Навыки','опыт':'Опыт работы','стаж':'Опыт работы','образован':'Образование','сертифик':'Сертификаты','язык':'Языки'}
    data['unknown']=list(dict.fromkeys(label for item in data['unknown'] for key,label in allowed.items() if key in item.casefold()))
    data['uncertain']=uncertain
    data['review_notice']='Проверьте цитаты, область опыта и исправьте поля. Предложенный стаж не применяется без вашего подтверждения.'
    return data

class Confirmation(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    analysis_uid:str
    skills:str=Field(max_length=2000)
    years:float|None=Field(default=None,ge=0,le=60)

def register(router,application,store,authorize):
    lock=asyncio.Lock();last={}
    application.state.ai_lock=lock
    application.state.ai_last=last
    application.state.ai_timeout=60
    async def extract(text,client,auth):
        now=time.monotonic()
        if lock.locked():raise HTTPException(429,'AI занят. Повторите после завершения текущего анализа')
        key='public-global' if auth.get('public') else auth['token']
        if now-last.get(key,-100)<10:raise HTTPException(429,'Подождите 10 секунд перед следующим анализом')
        # Bound memory for expired session IDs; no text or tokens in logs.
        for k in list(last):
            if now-last[k]>600:del last[k]
        last[key]=now
        async with lock:
            try:
                async with asyncio.timeout(application.state.ai_timeout):
                    result=await legacy.analyze(legacy.AnalyzeRequest(text=text),client)
                return guarded(result,text)
            except TimeoutError:raise HTTPException(504,'AI не успел ответить. Попробуйте ещё раз')
    application.state.extract=extract

    def candidate(db,uid):
        row=db.execute("SELECT * FROM records WHERE kind='candidates' AND uid=?",(uid,)).fetchone()
        if not row:raise HTTPException(404,'Кандидат не найден')
        return row
    def require_version(request,row):
        if request.headers.get('if-match')!=str(row['version']):raise HTTPException(409,'Кандидат изменён. Обновите карточку')

    @router.get('/api/candidates/{uid}/analysis')
    def latest(uid:str):
        with store.connect() as db:
            current=candidate(db,uid)
            row=db.execute('SELECT * FROM analyses WHERE candidate=? ORDER BY rowid DESC LIMIT 1',(uid,)).fetchone()
        if not row:return None
        status='stale' if row['status']=='pending' and row['source_version']!=current['version'] else row['status']
        return {**dict(row),'status':status,'result':json.loads(row['result']),'confirmed':json.loads(row['confirmed']) if row['confirmed'] else None}

    @router.post('/api/candidates/{uid}/analyze')
    async def analyze(uid:str,request:Request,client=Depends(legacy.get_ollama),auth=Depends(authorize)):
        with store.connect() as db:
            row=candidate(db,uid);require_version(request,row)
            text=json.loads(row['data'])['note']; version=row['version']
        if not text.strip():raise HTTPException(422,'Добавьте текст учебного резюме и сохраните кандидата')
        result=await extract(text,client,auth)  # No SQLite transaction during model execution.
        analysis_uid=secrets.token_hex(16)
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            current=candidate(db,uid)
            stale=current['version']!=version
            status='stale' if stale else 'pending'
            db.execute('INSERT INTO analyses(uid,candidate,source,source_version,result,status,created) VALUES (?,?,?,?,?,?,?)',
                (analysis_uid,uid,text,version,json.dumps(result,ensure_ascii=False),status,datetime.now(timezone.utc).isoformat()))
        if stale:raise HTTPException(409,'Кандидат изменён во время анализа. Результат сохранён как устаревший; повторите анализ')
        return {'uid':analysis_uid,'status':status,'result':result}

    @router.post('/api/candidates/{uid}/confirm')
    def confirm(uid:str,body:Confirmation,request:Request):
        with store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=candidate(db,uid);require_version(request,row)
            analysis=db.execute('SELECT * FROM analyses WHERE uid=? AND candidate=?',(body.analysis_uid,uid)).fetchone()
            data=json.loads(row['data'])
            if not analysis or analysis['status']!='pending' or analysis['source']!=data['note'] or analysis['source_version']!=row['version']:
                raise HTTPException(409,'Анализ устарел или уже подтверждён. Повторите анализ')
            data.update(skills=body.skills,years=body.years)
            db.execute("UPDATE records SET data=?,version=version+1 WHERE kind='candidates' AND uid=?",(json.dumps(data,ensure_ascii=False),uid))
            db.execute("UPDATE analyses SET status='confirmed',confirmed=?,confirmed_at=? WHERE uid=?",(body.model_dump_json(),datetime.now(timezone.utc).isoformat(),body.analysis_uid))
        return {'ok':True}

    @router.get('/api/jobs/{uid}/ranking')
    def ranking(uid:str):
        with store.connect() as db:
            row=db.execute("SELECT * FROM records WHERE kind='jobs' AND uid=?",(uid,)).fetchone()
            if not row:raise HTTPException(404,'Вакансия не найдена')
            job=json.loads(row['data'])
            candidates=[{**json.loads(r['data']),'uid':r['uid'],'version':r['version']} for r in db.execute("SELECT * FROM records WHERE kind='candidates' ORDER BY rowid")]
        return rank(candidates,job)

    # Protect historical endpoint with the same concurrency, timeout and frequency limits.
    @router.post('/analyze')
    async def legacy_endpoint(body:legacy.AnalyzeRequest,client=Depends(legacy.get_ollama),auth=Depends(authorize)):
        return await extract(body.text,client,auth)
