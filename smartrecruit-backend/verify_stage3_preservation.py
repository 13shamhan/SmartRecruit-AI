"""Compare the working database to its pre-change backup without printing records."""
import hashlib
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / 'stage3-results'
before = json.loads((RESULTS / 'before.json').read_text(encoding='utf-8'))
report = {'credentials_unchanged': hashlib.sha256((ROOT / 'runtime/credentials.json').read_bytes()).hexdigest() == before['credentials'], 'tables': {}}
with sqlite3.connect(before['backup']) as old, sqlite3.connect(ROOT / 'runtime/smartrecruit.sqlite3') as current:
    for table in ('records', 'settings', 'analyses', 'sessions', 'attempts'):
        a = old.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()
        b = current.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()
        report['tables'][table] = {'count': len(b), 'unchanged': a == b}
    report['schema_unchanged'] = old.execute('PRAGMA user_version').fetchone() == current.execute('PRAGMA user_version').fetchone()
report['passed'] = report['credentials_unchanged'] and report['schema_unchanged'] and all(t['unchanged'] for t in report['tables'].values())
(RESULTS / 'preservation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report))
if not report['passed']:
    raise SystemExit(1)
