import json,random,subprocess
from pathlib import Path
from scoring import rank
rng=random.Random(1205); root=Path(__file__).resolve().parent.parent
cases=[]
for n in range(100):
 j={'skills':rng.choice(['Python, SQL, Git','JS, Python3','Docker','']),'years':rng.choice([0,.5,2,3]),'weight':rng.choice([0,30,70,100])}
 cs=[{'id':f'C{i:03}','skills':rng.choice(['Python3, Git','SQL, Docker','JavaScript','']),'years':rng.choice([None,0,.5,1,3])} for i in range(8)]
 cases.append({'job':j,'candidates':cs})
code="const s=require('./web/scoring.js'); let b='';process.stdin.on('data',d=>b+=d);process.stdin.on('end',()=>process.stdout.write(JSON.stringify(JSON.parse(b).map(x=>s.rank(x.candidates,x.job)))));"
r=subprocess.run(['node','-e',code],input=json.dumps(cases),text=True,encoding='utf-8',capture_output=True,cwd=root,check=True)
expected=json.loads(r.stdout)
for case,js in zip(cases,expected):
 py=rank(case['candidates'],case['job'])
 assert [r['id'] for r in py]==[r['id'] for r in js]
 for a,b in zip(py,js):
  for key in ['skill','exp','score']:assert abs(a[key]-b[key])<1e-9
  for key in ['matched','missing','rank']:assert a[key]==b[key]
ids=['C001','c001','Я01','А01','Ё01','Е01','A1','_01','-01','01','Ж01']
case={'job':{'skills':'Python','years':0,'weight':70},'candidates':[{'id':i,'skills':'Python','years':0} for i in ids]}
r=subprocess.run(['node','-e',code],input=json.dumps([case]),text=True,encoding='utf-8',capture_output=True,cwd=root,check=True)
assert [x['id'] for x in rank(case['candidates'],case['job'])]==[x['id'] for x in json.loads(r.stdout)[0]]
print('101 scoring cases (811 rows) match scoring.js, including Russian locale ties')
(root/'smartrecruit-backend/stage2-results/scoring.json').write_text(json.dumps({'passed':True,'cases':101,'rows':811}),encoding='utf-8')
