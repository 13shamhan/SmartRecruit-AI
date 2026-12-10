"""Transparent deterministic scoring: matches the original web/scoring.js formula."""
import math
import sys
from functools import cmp_to_key
ALIASES={'js':'javascript','ts':'typescript','python3':'python','postgresql':'postgres','react.js':'react','node.js':'node'}
def skills(value):
    return list(dict.fromkeys(ALIASES.get(x.strip().lower(),x.strip().lower()) for x in value.split(',') if x.strip()))
def calculate(candidate,job):
    need=skills(job['skills']);have=skills(candidate['skills'])
    matched=[x for x in need if x in have];missing=[x for x in need if x not in have]
    skill=len(matched)/len(need)*job['weight'] if need else 0
    exp=0 if candidate['years'] is None else (1 if job['years']==0 else min(candidate['years']/job['years'],1))*(100-job['weight'])
    score=math.floor((skill+exp)*100+.5)/100
    return {**candidate,'matched':matched,'missing':missing,'skill':skill,'exp':exp,'score':score}
def rank(candidates,job):
    rows=[calculate(c,job) for c in candidates]
    # Windows ships ICU: preserve the Russian localeCompare used by scoring.js.
    compare=lambda a,b:(a>b)-(a<b)
    close=None
    if sys.platform=='win32':
        import ctypes as ct
        lib=ct.WinDLL('icu.dll')
        lib.ucol_open.argtypes=[ct.c_char_p,ct.POINTER(ct.c_int)];lib.ucol_open.restype=ct.c_void_p
        lib.ucol_strcollUTF8.argtypes=[ct.c_void_p,ct.c_char_p,ct.c_int,ct.c_char_p,ct.c_int,ct.POINTER(ct.c_int)]
        lib.ucol_close.argtypes=[ct.c_void_p];lib.ucol_close.restype=None
        error=ct.c_int(0);collator=lib.ucol_open(b'ru',ct.byref(error))
        if not collator or error.value>0:raise RuntimeError('Russian collation unavailable')
        def compare(a,b):
            a=a.encode('utf-8');b=b.encode('utf-8');error=ct.c_int(0)
            result=lib.ucol_strcollUTF8(collator,a,len(a),b,len(b),ct.byref(error))
            if error.value>0:raise RuntimeError('Collation failed')
            return result
        close=lambda:lib.ucol_close(collator)
    try:
        rows.sort(key=cmp_to_key(lambda a,b:compare(a['id'],b['id']) if a['score']==b['score'] else (-1 if a['score']>b['score'] else 1)))
    finally:
        if close:close()

    for i,row in enumerate(rows):row['rank']=rows[i-1]['rank'] if i and row['score']==rows[i-1]['score'] else i+1
    return rows
