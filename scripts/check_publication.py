"""Audit the exact Git index, without printing secret values or changing files."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
PATTERNS={
    'private_key':r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    'github_token':r'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{50,})',
    'api_key':r'\bsk-[A-Za-z0-9_-]{24,}',
    'aws_key':r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
    'bearer_value':r'Bearer\s+[A-Za-z0-9._~-]{20,}',
    'jwt':r'\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}',
    'email_review':r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',
    'machine_path':r'C:[/\\]Users[/\\]',
}
LITERAL=re.compile(r'''(?i)["']?(?:password|passwd|secret|api_key|csrf|token)["']?\s*[:=]\s*["']([^"'\n]{8,})["']''')
# Reviewed invalid values, used only against randomly generated test passwords.
INVALID_FIXTURES={('smartrecruit-backend/test_public.py','SYNTHETIC-wrong'),('smartrecruit-backend/test_stage1.py','SYNTH_INVALID')}
PROBES=['runtime/smartrecruit.sqlite3','nested/runtime/credentials.json','db/example.db',
    'db/example.sqlite3-wal','db/example.db-shm','db/example.db-journal','credentials.json',
    'cookies.txt','tokens.json','secrets.json','.env','nested/.env.local','backups/copy.sqlite3',
    '.venv/pyvenv.cfg','nested/__pycache__/app.pyc','logs/error.log','result.log',
    'smartrecruit-backend/stage3-results/https.json','smartrecruit-backend/T1206_EVIDENCE/results.json',
    'smartrecruit-backend/MODEL_DEBUG.json','smartrecruit-backend/LIVE_TEST_RESULTS.json',
    'tools/cloudflared.exe','download.exe','download.zip','personal/resume.pdf',
    'private/notes.md','resumes/candidate.txt','.publication/task15/evidence.json']

def git(*args, data=None):
    return subprocess.run(['git',*args],cwd=ROOT,input=data,capture_output=True,check=True).stdout

def forbidden(path):
    parts=Path(path).parts;name=parts[-1].lower();lower=[p.lower() for p in parts]
    dirs={'runtime','backups','.publication','.venv','venv','__pycache__','t1206_evidence','logs','tools','personal','private','resumes','real-resumes'}
    return (any(p in dirs or p.endswith('results') for p in lower[:-1])
        or Path(name).suffix in {'.sqlite','.sqlite3','.db','.log','.exe','.dll','.msi','.pyd','.so','.bin','.whl','.zip','.7z','.gz','.pem','.key','.p12','.pfx'}
        or any(s in name for s in ('.sqlite-','.sqlite3-','.db-'))
        or name.endswith(('-wal','-shm','-journal','.pyc'))
        or name.startswith(('.env','credentials','cookies','tokens','secrets','live_test','model_debug'))
        or name=='unit_test_results.txt')

def audit():
    entries=git('ls-files','--stage','-z').split(b'\0')
    findings=[];reviewed=[];manifest=[]
    for entry in filter(None,entries):
        metadata,raw_path=entry.split(b'\t',1);mode,oid,stage=metadata.decode().split()
        path=raw_path.decode('utf-8')
        if stage!='0' or mode not in ('100644','100755'):
            findings.append({'path':path,'kind':'conflict_or_nonregular_file'});continue
        if forbidden(path):findings.append({'path':path,'kind':'private_or_generated_path'})
        content=git('cat-file','blob',oid)
        manifest.append({'path':path,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),'git_blob':oid})
        try:text=content.decode('utf-8-sig')
        except UnicodeDecodeError:
            findings.append({'path':path,'kind':'unreviewed_binary'});continue
        if b'\x00' in content:findings.append({'path':path,'kind':'binary_content'})
        for number,line in enumerate(text.splitlines(),1):
            for kind,pattern in PATTERNS.items():
                if re.search(pattern,line):findings.append({'path':path,'line':number,'kind':kind})
            for match in LITERAL.finditer(line):
                item={'path':path,'line':number,'kind':'literal_credential'}
                if (path,match.group(1)) in INVALID_FIXTURES:reviewed.append({**item,'reason':'invalid synthetic fixture; real test password is generated'})
                else:findings.append(item)
    ignored=subprocess.run(['git','check-ignore','--no-index','--stdin'],cwd=ROOT,input=('\n'.join(PROBES)+'\n').encode(),capture_output=True)
    if ignored.returncode not in (0,1):raise RuntimeError('git check-ignore failed')
    missing=sorted(set(PROBES)-set(ignored.stdout.decode('utf-8').splitlines()))
    report={'passed':bool(manifest) and not findings and not missing,'files':len(manifest),
        'index_tree':git('write-tree').decode().strip(),'findings':findings,'reviewed_synthetic_fixtures':reviewed,
        'ignore_probes':len(PROBES),'unprotected_probes':missing,'manifest':manifest,
        'scope':'current Git index only; heuristic checks plus reviewed fixture exceptions, not proof against all possible secrets'}
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path);args=parser.parse_args()
    result=audit()
    if args.output:args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='manifest'},ensure_ascii=True))
    if not result['passed']:raise SystemExit(1)
