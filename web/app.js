const $=id=>document.getElementById(id); let csrf='', dirty=false, writing=false, aiBusy=false, currentAnalysis=null;
const demo={job:{title:'Python-разработчик',skills:'Python, SQL, Git, Docker',years:2,weight:70},candidates:[{id:'C001',skills:'Python, SQL, Git, Docker',years:3,note:'Учебное резюме. Backend-разработка, REST API и контейнеризация.'},{id:'C002',skills:'Python, SQL, Git',years:2,note:'Учебное резюме. Веб-приложения и работа с базами данных.'},{id:'C003',skills:'Python3, SQL, Docker',years:1,note:'Учебное резюме. Стажировка и несколько самостоятельных проектов.'},{id:'C004',skills:'Python, Git',years:2,note:'Учебное резюме. Автоматизация задач и разработка скриптов.'},{id:'C005',skills:'SQL, Git, Excel',years:null,note:'Учебное резюме. Опыт в годах не указан.'}]};
let state={job:{title:'Новая вакансия',skills:'',years:0,weight:70},jobs:[],candidates:[],active:null},editing=null,selected=null,ranked=[],editingRecord=null;
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const fmt=n=>n.toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});let timer;function toast(msg){$('toast').textContent=msg;$('toast').style.display='block';clearTimeout(timer);timer=setTimeout(()=>$('toast').style.display='none',3500)}
async function api(path,method='GET',data,version){
 if(method!=='GET'&&writing&&!path.endsWith('/analyze'))throw new Error('Дождитесь сохранения');
 const headers={}; if(method==='POST')headers['X-Operation-Id']=crypto.randomUUID().replaceAll('-',''); if(data!==undefined)headers['Content-Type']='application/json';
 if(method!=='GET')headers['X-CSRF-Token']=csrf;
 if(version!==undefined)headers['If-Match']=String(version);
 let response; const locksWrite=method!=='GET'&&!path.endsWith('/analyze'); if(locksWrite)writing=true;
 try{response=await fetch(path,{method,headers,credentials:'same-origin',body:data===undefined?undefined:JSON.stringify(data)});}finally{if(locksWrite)writing=false}
 const result=await response.json();
 if(!response.ok){if(response.status===401)showLogin();throw new Error(typeof result.detail==='string'?result.detail:'Ошибка запроса');}
 return result;
}
function showLogin(){csrf=''; if(!$('loginDialog').open)$('loginDialog').showModal();}
async function load(){
 const data=await api('/api/state'); state={...data,job:data.jobs.find(j=>j.uid===data.active)||data.jobs[0]||{title:'Новая вакансия',skills:'',years:0,weight:70}};
 $('jobSelect').innerHTML='<option value="">Новая вакансия</option>'+data.jobs.map(j=>`<option value="${escape(j.uid)}">${escape(j.title)}</option>`).join('');
 state.ranking=state.job.uid?await api('/api/jobs/'+state.job.uid+'/ranking'):[];
 $('jobSelect').value=state.job.uid||''; fillJob(); render();
}
async function attempt(action){try{await action()}catch(error){toast(error.message)}}
$('loginDialog').addEventListener('cancel',e=>e.preventDefault());
$('loginForm').onsubmit=async e=>{e.preventDefault();$('loginError').textContent='';try{const r=await api('/api/login','POST',{password:$('password').value});csrf=r.csrf;$('password').value='';$('loginDialog').close();await load()}catch(error){$('password').value='';$('loginError').textContent=error.message}};
$('logout').onclick=()=>attempt(async()=>{await api('/api/logout','POST');state={job:{title:'Новая вакансия',skills:'',years:0,weight:70},jobs:[],candidates:[],active:null,ranking:[]};dirty=false;$('jobSelect').innerHTML='';fillJob();render();showLogin()});
$('refresh').onclick=()=>attempt(async()=>{if(!dirty||confirm('Отменить несохранённые правки вакансии?')){dirty=false;await load()}});
$('vacancyForm').addEventListener('input',()=>dirty=true);
$('jobSelect').onchange=()=>attempt(async()=>{const uid=$('jobSelect').value;if(dirty&&!confirm('Отменить несохранённые правки?')){$('jobSelect').value=state.job.uid||'';return}dirty=false;if(uid){await api('/api/active','PUT',{uid});await load()}else{state.job={title:'',skills:'',years:0,weight:70};fillJob();}});
$('deleteJob').onclick=()=>attempt(async()=>{if(state.job.uid&&confirm('Удалить эту вакансию? Кандидаты сохранятся. Перед удалением создаётся резервная копия.')){await api('/api/jobs/'+state.job.uid,'DELETE',undefined,state.job.version);dirty=false;await load()}});
setInterval(()=>{if(csrf&&!writing&&!dirty&&!$('editor').open&&!$('detail').open&&$('jobSelect').value)attempt(load)},5000);

function fillJob(){$('jobTitle').value=state.job.title;$('jobSkills').value=state.job.skills;$('jobYears').value=state.job.years;$('weight').value=state.job.weight;weights()}function weights(){$('weightLabel').textContent=$('weight').value+'%';$('expWeight').textContent=100-Number($('weight').value)+'%'}$('weight').oninput=weights;
function render(){ranked=state.ranking||[];$('vacancyName').textContent=state.job.title;$('count').textContent=state.candidates.length;$('best').textContent=ranked.length?fmt(ranked[0].score):'—';const q=$('search').value.trim().toLowerCase(),filtered=ranked.filter(c=>(c.id+' '+c.skills).toLowerCase().includes(q));$('rows').innerHTML=filtered.map(c=>`<tr data-id="${escape(c.id)}"><td><span class="rank">${c.rank.toString().padStart(2,'0')}</span><button class="candidate-name">${escape(c.id)}</button><span class="candidate-sub">Учебный кандидат</span></td><td><span class="pill">${c.matched.length} из ${Scoring.skills(state.job.skills).length}</span></td><td>${c.years===null?'<span title="Опыт не указан">Нет данных</span>':c.years+' г.'}</td><td><span class="score">${fmt(c.score)}</span><div class="scorebar"><i style="width:${c.score}%"></i></div></td><td>↗</td></tr>`).join('')||'<tr><td colspan="5" class="empty">'+(q?'Кандидаты не найдены. Измените запрос.':'Пока нет кандидатов. Добавьте первого.')+'</td></tr>';$('shown').textContent=`Показано ${filtered.length} из ${state.candidates.length}`;document.querySelectorAll('[data-id]').forEach(row=>row.onclick=()=>showDetail(row.dataset.id))}
$('search').oninput=render;$('vacancyForm').onsubmit=e=>{e.preventDefault();attempt(async()=>{const job={title:$('jobTitle').value.trim(),skills:$('jobSkills').value,years:Number($('jobYears').value),weight:Number($('weight').value)};if(!Scoring.skills(job.skills).length)throw new Error('Укажите хотя бы один навык');await api('/api/jobs'+(state.job.uid?'/'+state.job.uid:''),state.job.uid?'PUT':'POST',job,state.job.version);dirty=false;await load();toast('Вакансия сохранена, рейтинг пересчитан')})};
function openEditor(id=null){editing=id; editingRecord=state.candidates.find(c=>c.id===id);const c=state.candidates.find(c=>c.id===id);$('editorTitle').textContent=c?'Редактировать кандидата':'Новый кандидат';$('candidateId').value=c?.id||'';$('candidateSkills').value=c?.skills||'';$('candidateYears').value=c?.years??'';$('candidateNote').value=c?.note||'';$('formError').textContent='';$('editor').showModal();currentAnalysis=null;showAnalysis(null);if(c)attempt(async()=>{const uid=c.uid;const analysis=await api('/api/candidates/'+uid+'/analysis');if(editingRecord?.uid===uid)showAnalysis(analysis)})}
async function saveEditor(){
 if(!$('candidateForm').reportValidity())throw new Error('Проверьте поля кандидата');
 const c={id:$('candidateId').value.trim(),skills:$('candidateSkills').value,years:$('candidateYears').value===''?null:Number($('candidateYears').value),note:$('candidateNote').value};
 const saved=await api('/api/candidates'+(editingRecord?'/'+editingRecord.uid:''),editingRecord?'PUT':'POST',c,editingRecord?.version);
 editingRecord=saved;editing=saved.id;$('candidateSkills').value=saved.skills;$('candidateYears').value=saved.years??'';return saved;
}
$('add').onclick=()=>openEditor();$('candidateForm').onsubmit=e=>{e.preventDefault();(async()=>{try{await saveEditor();$('editor').close();await load();toast('Кандидат сохранён')}catch(error){$('formError').textContent=error.message}})()};
function showAnalysis(analysis){
 currentAnalysis=analysis;$('aiResult').hidden=!analysis;$('aiReview').hidden=true;
 if(!analysis){$('aiStatus').textContent='Ожидание: добавьте резюме и запустите анализ.';return}
 const r=analysis.result;
 const proposal=r.experience_proposal;
 const proposed=proposal&&proposal.years!==null&&Number.isFinite(proposal.years)&&['proposed','estimated'].includes(proposal.status);
 $('useProposedYears').hidden=!proposed;
 const scopeLabels={general:'Общий стаж из текста',stated_role:'Опыт указанной роли; общий стаж отдельно не установлен',stated_periods:'По указанным периодам работы'};
 const proposalHtml='<h3>Предложение стажа</h3><p>'+escape(proposed?(proposal.status==='estimated'?'Примерно ':'')+proposal.years.toLocaleString('ru-RU')+' г. — '+(scopeLabels[proposal.scope]||'Проверьте область опыта'):'Не удалось определить: неизвестно')+'</p><p>'+escape(proposal?.explanation||'В старом результате предложение стажа отсутствует.')+'</p>'+(proposal?.evidence||[]).map(q=>'<blockquote>'+escape(q)+'</blockquote>').join('');
 $('aiStatus').textContent=analysis.status==='stale'?'Результат устарел. Сохраните изменения и повторите анализ.':analysis.status==='confirmed'?'Данные подтверждены пользователем.':'Результат готов. Проверьте цитаты и поля ниже.';
 $('aiResult').innerHTML='<h3>Найденные навыки</h3>'+r.skills.map(x=>'<p><b>'+escape(x.name)+'</b></p><blockquote>'+escape(x.evidence)+'</blockquote>').join('')+
 '<h3>Сведения об опыте</h3>'+r.experience.map(x=>'<blockquote>'+escape(x)+'</blockquote>').join('')+
 proposalHtml+'<h3>Не удалось подтвердить</h3><p>'+escape(r.unknown.join(', ')||'Модель не указала неизвестные сведения; полнота не гарантируется.')+'</p>'+
 '<h3>Требует ручной проверки</h3>'+((r.uncertain||[]).map(x=>'<p>'+escape(x.name)+' — '+escape(x.reason)+'</p><blockquote>'+escape(x.evidence)+'</blockquote>').join('')||'<p>Спорные навыки не выделены. Всё равно проверьте исходный текст.</p>')+
 '<p>Модель: '+escape(r.model)+' · '+escape(analysis.created?new Date(analysis.created).toLocaleString('ru-RU'):'')+'</p><p>'+escape(r.review_notice||r.notice)+'</p>';
 if(analysis.status==='pending'){$('aiReview').hidden=false;$('reviewSkills').value=r.skills.map(x=>x.name).join(', ');$('reviewYears').value='';}
}
$('candidateNote').addEventListener('input',()=>{if(currentAnalysis){$('aiStatus').textContent='Текст изменён: при сохранении прежние поля рейтинга будут сброшены. Сохраните, повторите анализ и подтвердите сведения.';$('aiReview').hidden=true;currentAnalysis=null}});
$('analyzeAI').onclick=async()=>{
 if(aiBusy)return;aiBusy=true;$('analyzeAI').disabled=true;$('confirmAI').disabled=true;
 try{const saved=await saveEditor();$('aiStatus').textContent='Анализ выполняется… Другие страницы сайта остаются доступны.';$('aiReview').hidden=true;
 const reply=await api('/api/candidates/'+saved.uid+'/analyze','POST',undefined,saved.version);
 if(editingRecord?.uid===saved.uid&&$('editor').open){
  if($('candidateNote').value!==saved.note){$('aiStatus').textContent='Текст изменён во время анализа. Сохраните его и повторите анализ.';currentAnalysis=null;$('aiReview').hidden=true;}
  else showAnalysis({...reply,created:new Date().toISOString()});
 }
 }catch(error){$('aiStatus').textContent='Ошибка: '+error.message;currentAnalysis=null;$('aiReview').hidden=true;}
 finally{aiBusy=false;$('analyzeAI').disabled=false;$('confirmAI').disabled=false;}
};
$('useProposedYears').onclick=()=>{const proposal=currentAnalysis?.result.experience_proposal;if(proposal&&proposal.years!==null){$('reviewYears').value=proposal.years;$('aiStatus').textContent='Предложение перенесено в поле проверки. Проверьте его и подтвердите — рейтинг пока не изменён.'}};
$('confirmAI').onclick=()=>attempt(async()=>{
 if(!currentAnalysis||!editingRecord)throw new Error('Повторите анализ');
 if(!$('reviewYears').reportValidity())return;
 await api('/api/candidates/'+editingRecord.uid+'/confirm','POST',{analysis_uid:currentAnalysis.uid,skills:$('reviewSkills').value,years:$('reviewYears').value===''?null:Number($('reviewYears').value)},editingRecord.version);
 $('editor').close();await load();toast('Проверенные данные сохранены. Рейтинг пересчитан.');
});

function showDetail(id){selected=id;const c=ranked.find(c=>c.id===id);$('detailTitle').textContent=c.id;$('detailBody').innerHTML=`<div class="detail-score">${fmt(c.score)} <small>/ 100 баллов · место ${c.rank}</small></div><div class="breakdown"><b>Навыки · ${fmt(c.skill)} из ${state.job.weight}</b><p>${c.matched.length} / ${Scoring.skills(state.job.skills).length} × ${state.job.weight} = ${fmt(c.skill)}</p><p>Совпали: ${escape(c.matched.join(', ')||'нет совпадений')}</p><p>Не подтверждены: ${escape(c.missing.join(', ')||'все требования подтверждены')}</p></div><div class="breakdown"><b>Опыт · ${fmt(c.exp)} из ${100-state.job.weight}</b><p>${c.years===null?'Нет данных об опыте. Баллы за этот критерий не начислены.':state.job.years===0?'Минимальный опыт не требуется.':`min(${c.years} / ${state.job.years}, 1) × ${100-state.job.weight} = ${fmt(c.exp)}`}</p></div><p class="resume">${escape(c.note||'Текст резюме не добавлен.')}</p><p class="note">Рейтинг по формуле использует подтверждённые навыки и опыт, а не неподтверждённое AI-предложение.</p>`;$('detail').showModal()}
$('edit').onclick=()=>{$('detail').close();openEditor(selected)};$('remove').onclick=()=>attempt(async()=>{const candidate=state.candidates.find(c=>c.id===selected);if(candidate&&confirm('Удалить кандидата '+selected+'? Перед удалением создаётся резервная копия.')){await api('/api/candidates/'+candidate.uid,'DELETE',undefined,candidate.version);$('detail').close();await load();toast('Кандидат удалён')}});document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('demo').disabled=true;$('demo').title='Автоматическая замена общего набора отключена';$('clear').hidden=true;
$('export').onclick=()=>{if(!ranked.length){toast('Сначала добавьте кандидатов');return}const cell=v=>'"'+String(v).replace(/^[=+\-@]/,"'$&").replace(/"/g,'""')+'"';const rows=[['Место','ID','Баллы','Совпавшие навыки','Неподтвержденные навыки','Опыт, лет'],...ranked.map(c=>[c.rank,c.id,fmt(c.score),c.matched.join(', '),c.missing.join(', '),c.years??'Нет данных'])];const url=URL.createObjectURL(new Blob(['\uFEFF'+rows.map(r=>r.map(cell).join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='SmartRecruit-rating.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('Таблица CSV подготовлена')};
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{document.querySelectorAll('.view').forEach(s=>s.hidden=s.id!==b.dataset.view);document.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x===b));$('crumb').textContent=b.textContent.trim();window.scrollTo({top:0,behavior:'smooth'})});fillJob();render();(async()=>{try{const session=await api('/api/session');csrf=session.csrf;await load()}catch{showLogin()}})();
