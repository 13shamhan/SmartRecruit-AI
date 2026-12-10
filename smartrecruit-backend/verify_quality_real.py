"""Real local Ollama quality evaluation; no mocks and no production database writes."""
import asyncio,json
from pathlib import Path
from time import perf_counter
from datetime import datetime,timezone
import httpx
from fastapi import HTTPException
import app as engine
from ai_workflow import guarded
from quality_cases import CASES

async def main():
 out=Path(__file__).resolve().parent/'quality-results';out.mkdir(exist_ok=True)
 report={'started_at':datetime.now(timezone.utc).isoformat(),'model':engine.MODEL,'mode':'real Ollama through existing engine and quality guard','cases':[]}
 async with httpx.AsyncClient(base_url=engine.OLLAMA_URL,trust_env=False,timeout=httpx.Timeout(120,connect=3)) as client:
  tags=await client.get('/api/tags');tags.raise_for_status()
  if engine.MODEL not in [m['name'] for m in tags.json()['models']]:raise RuntimeError('Required model is unavailable; no other model will be installed')
  for case in CASES:
   timer=perf_counter()
   try:
    async with asyncio.timeout(60):raw=await engine.analyze(engine.AnalyzeRequest(text=case['text']),client)
    result=guarded(raw,case['text']);actual={s['name'] for s in result['skills']};wanted=set(case['skills'])
    uncertain={s['name'] for s in result['uncertain']}
    checks={'skills_exact':actual==wanted,'uncertain_present':set(case.get('uncertain',[]))<=uncertain,'years':result['experience_proposal']['years']==case['years'],'evidence_grounded':all(s['evidence'] in case['text'] for s in result['skills'])}
    row={'id':case['id'],'text':case['text'],'expected':{k:v for k,v in case.items() if k not in ('text','id')},'result':result,'checks':checks,'passed':all(checks.values())}
   except Exception as exc:
    row={'id':case['id'],'passed':False,'error':exc.detail if isinstance(exc,HTTPException) else type(exc).__name__}
   row['seconds']=round(perf_counter()-timer,3);report['cases'].append(row)
   (out/'real-model.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
   print(case['id'],row['passed'],row.get('checks',row.get('error')),flush=True)
 report['passed']=sum(c['passed'] for c in report['cases']);report['total']=len(CASES)
 (out/'real-model.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print('Real model scenarios:',report['passed'],'/',report['total'])
if __name__=='__main__':asyncio.run(main())
