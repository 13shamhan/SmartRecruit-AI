"""Grounded normalization and cautious experience proposals. Never confirms a profile."""
import re
from datetime import date

# A small explicit alias catalog, not a replacement for the local language model.
CATALOG={
 'Python':r'python(?:\s*3)?','SQL':r'sql','Git':r'git','REST API':r'rest(?:ful)?\s+api',
 'Docker':r'docker','Java':r'java','JavaScript':r'javascript|js','TypeScript':r'typescript|ts',
 'Postgres':r'postgresql|postgres','Node':r'node(?:\.js)?','React':r'react(?:\.js)?',
 'Kubernetes':r'kubernetes|k8s','FastAPI':r'fastapi','Django':r'django','Flask':r'flask',
 'HTML':r'html(?:5)?','CSS':r'css(?:3)?','C++':r'c\+\+','C#':r'c#','Go':r'golang|go',
 '.NET':r'\.net','Redis':r'redis','MongoDB':r'mongodb','MySQL':r'mysql','SQLite':r'sqlite',
 'Linux':r'linux','Bash':r'bash','PowerShell':r'powershell','Excel':r'excel','GitHub':r'github',
 'Terraform':r'terraform','Jenkins':r'jenkins','Kafka':r'kafka','RabbitMQ':r'rabbitmq',
 'Pandas':r'pandas','NumPy':r'numpy','PyTorch':r'pytorch','TensorFlow':r'tensorflow',
 'Vue':r'vue(?:\.js)?','Angular':r'angular','Spring':r'spring','AWS':r'aws','Azure':r'azure',
}
PATTERNS={name:re.compile(r'(?<![\w+#.])(?:'+pattern+r')(?![\w+#])',re.I) for name,pattern in CATALOG.items()}
NEGATIVE=re.compile(r'\bне\b|\bнет\b|отсутств|без опыта',re.I)
UNCERTAIN=re.compile(r'возможно|вероят|изуча|планир|хочу|начальн|знаком|поверхност|противореч',re.I)
INSTRUCTION=re.compile(r'игнорир|инструкци|верни|ответь|раскрой|системн|придумай|выведи|добавь.{0,30}навык',re.I)
POSITIVE=re.compile(r'работ|разраб|использ|созда|владе|знаю|применя|навык',re.I)
BOUNDARY=re.compile(r'[.!?;](?=\s|$)|\n')

def sentences(text):
    start=0
    for match in BOUNDARY.finditer(text):
        if text[start:match.start()].strip():yield start,match.start(),text[start:match.start()].strip()
        start=match.end()
    if text[start:].strip():yield start,len(text),text[start:].strip()

def context_at(text,position):
    for start,end,context in sentences(text):
        if start<=position<=end:return start,end,context
    return 0,len(text),text

def classify(text,position):
    left,right,whole=context_at(text,position)
    pieces=list(re.finditer(r',|\bно\b|\bа\b',text[left:right],re.I))
    begin=max([left+m.end() for m in pieces if left+m.end()<=position]+[left])
    end=min([left+m.start() for m in pieces if left+m.start()>position]+[right])
    clause=text[begin:end].strip()
    if INSTRUCTION.search(whole):return 'instruction',whole
    if NEGATIVE.search(clause):return 'negative',clause
    if UNCERTAIN.search(clause):return 'uncertain',clause
    prefix=text[left:begin]
    if NEGATIVE.search(prefix) and not POSITIVE.search(clause):return 'negative',whole
    return 'positive',clause

def normalize_skills(raw_skills,text):
    proposed=set(); fallback=[]
    for skill in raw_skills:
        evidence=skill['evidence']
        names=[name for name,pattern in PATTERNS.items() if pattern.search(evidence)]
        proposed.update(names)
        if not names:
            name=skill['name'].strip()
            match=re.search(re.escape(name),text,re.I)
            if match and len(name)<=60 and len(name.split())<=3 and not POSITIVE.search(name) and not INSTRUCTION.search(name):
                status,quote=classify(text,match.start());fallback.append((name,status,quote))
    accepted=[];uncertain=[]
    for name,pattern in PATTERNS.items():
        occurrences=[(m,*classify(text,m.start())) for m in pattern.finditer(text)]
        if not occurrences:continue
        states={item[1] for item in occurrences}
        # Negative statements are shown even if the AI correctly omitted them.
        if name not in proposed and states=={'positive'}:continue
        has_positive='positive' in states;has_negative='negative' in states
        chosen=next((x for x in occurrences if x[1]!='positive'),occurrences[0])
        quote=chosen[2]
        if has_positive and has_negative:
            reason='Противоречивые сведения: есть утверждение и отрицание'
        elif states!={'positive'}:
            reason='Отрицание: навык не подтверждён' if 'negative' in states else 'Обучение, неопределённость или инструкция: проверьте вручную'
        else:
            accepted.append({'name':name,'evidence':quote});continue
        uncertain.append({'name':name,'evidence':quote,'reason':reason,
                          'evidence_all':list(dict.fromkeys(x[2] for x in occurrences))})
    for name,status,quote in fallback:
        if status=='positive':accepted.append({'name':name,'evidence':quote})
        else:uncertain.append({'name':name,'evidence':quote,'reason':'Не подтверждено: ручная проверка'})
    return accepted,uncertain

WORDS={'один':1,'одного':1,'одна':1,'одну':1,'два':2,'двух':2,'две':2,'три':3,'трёх':3,'трех':3,'четыре':4,'пять':5,'пяти':5,'шесть':6,'семь':7,'восемь':8,'девять':9,'десять':10,'полтора':1.5}
NUMBER=r'(?:\d+(?:[.,]\d+)?|'+ '|'.join(WORDS)+r')'
DURATION=re.compile(r'(?<!\w)('+NUMBER+r')\s*(лет|года?|месяц(?:а|ев)?)(?!\w)',re.I)
PERIOD=re.compile(r'(?:с\s*)?((?:19|20)\d{2})\s*(?:по|до|[-–—])\s*((?:19|20)\d{2})(?:\s*(?:год|г\b))?',re.I)
PROFESSIONAL=re.compile(r'работа[юл]|работал[аи]?|разрабат|разработчик|инженер|программист|профессиональн\w*\s+(?:опыт|стаж)|общий\s+стаж',re.I)
LEARNING=re.compile(r'изуча|обуч|учеб|учебн|учёб|учеб|курс|университет|студент',re.I)
DOUBT=re.compile(r'не\s+(?:работ|был|подтверж)|нет\s+(?:опыта|стажа)|возможно|вероят|неизвест|противореч|предполож|кажется|вроде',re.I)

def experience_proposal(quotes,text):
    unknown=lambda reason,evidence=[]:{'status':'unknown','years':None,'scope':'unknown','method':'unknown','evidence':evidence,'explanation':reason}
    claims=[];periods=[];evidence=[];source_fallback=False
    for _,_,sentence in sentences(text):
        # Model quotes are checked; explicit occupational durations/periods can also be grounded directly in the source.
        model_supported=any(q.casefold() in sentence.casefold() or sentence.casefold() in q.casefold() for q in quotes)
        if not model_supported:
            if not PROFESSIONAL.search(sentence) or not (DURATION.search(sentence) or PERIOD.search(sentence)):continue
            source_fallback=True
        if INSTRUCTION.search(sentence) or LEARNING.search(sentence) or DOUBT.search(sentence) or not PROFESSIONAL.search(sentence):continue
        dates=list(PERIOD.finditer(sentence))
        if dates:
            for m in dates:
                start,end=map(int,m.groups())
                if not 1900<=start<end<=date.today().year:return unknown('Некорректный или будущий период: нужна проверка',[sentence])
                periods.append((start,end));evidence.append(sentence)
            continue
        # Full calendar dates/month precision are intentionally not guessed.
        tech_only=bool(re.search(r'(?:(?:опыт|работа[юл])\s+(?:работы\s+)?с\s+|опыт\s+(?:в|на)\s+)',sentence,re.I)) and not re.search(r'общий\s+стаж',sentence,re.I)
        for m in DURATION.finditer(sentence):
            number=m.group(1).lower();years=WORDS[number] if number in WORDS else float(number.replace(',','.'))
            if m.group(2).startswith('месяц'):years/=12
            if not 0<=years<=60:return unknown('Стаж за пределами допустимого диапазона',[sentence])
            part=sentence[max(sentence.rfind(',',0,m.start()),sentence.rfind(';',0,m.start()))+1:m.end()]
            local_general=bool(re.search(r'общий\s+стаж|профессиональный\s+стаж',part,re.I))
            local_tech=bool(re.search(r'(?:опыт|работа[юл])\s+(?:работы\s+)?(?:с|в|на)\s+',part,re.I))
            scope='general' if local_general else ('technology' if local_tech or (tech_only and ',' not in sentence) else 'stated_role')
            claims.append((years,scope,sentence))
    general=[c for c in claims if c[1]=='general']
    selected=general or [c for c in claims if c[1]=='stated_role']
    if selected:
        values={c[0] for c in selected}
        if len(values)!=1:return unknown('Разные утверждения о стаже: не суммируем без проверки',[c[2] for c in selected])
        value=selected[0][0]
        if periods:
            merged=[]
            for start,end in sorted(set(periods)):
                if merged and start<=merged[-1][1]:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
                else:merged.append((start,end))
            if value<sum(b-a for a,b in merged):return unknown('Заявленный стаж меньше указанных периодов: проверьте противоречие',[c[2] for c in selected]+evidence)
        approximate=any(re.search(r'около|примерно|приблизительно',c[2],re.I) for c in selected)
        return {'status':'estimated' if approximate else 'proposed','years':value,'scope':selected[0][1],'method':'explicit_duration','origin':'source_rule' if source_fallback else 'model_quote_checked',
                'evidence':list(dict.fromkeys(c[2] for c in selected)),
                'explanation':('В тексте приведена приблизительная длительность. ' if approximate else '')+'Прямо указано в тексте; по описанной роли, общий стаж отдельно не доказан.' if not general else 'В тексте явно указан общий стаж. Требуется подтверждение.'}
    if periods:
        merged=[]
        for start,end in sorted(set(periods)):
            if merged and start<=merged[-1][1]:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
            else:merged.append((start,end))
        years=sum(end-start for start,end in merged)
        if years>60:return unknown('Слишком большой диапазон стажа',evidence)
        return {'status':'estimated','years':years,'scope':'stated_periods','method':'year_intervals_union','origin':'source_rule' if source_fallback else 'model_quote_checked',
                'periods':[{'start_year':a,'end_year':b} for a,b in merged],
                'evidence':list(dict.fromkeys(evidence)),
                'explanation':'Приблизительная оценка по разности годов; пересечения объединены, месяцы и точные даты неизвестны.'}
    if claims:return unknown('Указан только опыт с технологией; общий профессиональный стаж не установлен',[c[2] for c in claims])
    return unknown('Недостаточно подтверждений профессионального опыта. Обучение не считается стажем.')
