(async function(){
'use strict';
const payload=document.getElementById('ux-data');
if(typeof DecompressionStream==='undefined'){
 const helper=document.getElementById('ux-search-help');if(helper)helper.textContent='Quick search requires a recent browser. Use the navigation search or browse the collections below.';
 return;
}
const bytes=Uint8Array.from(atob(payload.textContent.trim()),c=>c.charCodeAt(0));
const records=JSON.parse(await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text());
const cfg={root:payload.dataset.root};
const base=new URL(cfg.root.replace(/\/$/,'')+'/',location.href);
const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safe=s=>{try{const u=new URL(s,base);return /^https?:$/.test(u.protocol)?u.href:''}catch(_){return ''}};
const path=r=>r.path?new URL(r.path,base).href:safe(r.url);
const norm=s=>String(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const track=(a,f)=>{if(window.__track)window.__track(a,f)};
const index=new Map(),byId=new Map();
records.forEach(r=>{byId.set(r.kind+':'+r.id,r);if(r.path)index.set(path(r),r);if(r.url&&safe(r.url))index.set(safe(r.url),r)});
const dialog=document.createElement('dialog');dialog.className='ux-panel';dialog.setAttribute('aria-labelledby','ux-panel-title');document.body.append(dialog);
let stack=[],opener=null,oldOverflow='';
function sourceButton(s){const u=safe(s.url);return u?'<button class="ux-preview-source" data-source="'+esc(u)+'" data-title="'+esc(s.title)+'">'+esc(s.title)+'<br><small>Read source details →</small></button>':''}
function renderPanel(){
 const r=stack[stack.length-1], labels={agree:'Agrees',lean_agree:'Leans toward agreement',mixed:'Mixed',lean_disagree:'Leans toward disagreement',disagree:'Disagrees',unknown:'Not documented'};
 let content='<div class="ux-eyebrow">'+esc(r.kind==='author'?'Researcher':r.kind==='paper'?'Paper overview':'Source overview')+'</div><h2 id="ux-panel-title" tabindex="-1">'+esc(r.title)+'</h2><p class="small muted">'+esc([r.by,r.date,r.venue].filter(Boolean).join(' · '))+'</p>';
 if(r.summary)content+='<section><h3>'+(r.kind==='author'?'About this researcher':'Summary')+'</h3><p>'+esc(r.summary)+'</p><p class="small muted">AI-written from cited sources.</p></section>';
 if(r.kind==='paper'){
  const ex=r.explainer||{};Object.entries({question:'The question',approach:'How it was studied',findings:'What it finds',limitations:'Limitations'}).forEach(([k,label])=>{if(ex[k])content+='<section><h3>'+label+'</h3><p>'+esc(ex[k])+'</p></section>'});
  if(!r.summary&&!ex.findings)content+='<p class="ux-preview-note">A summary is not available for this record. Read the abstract or original source for its findings.</p>';
  if(r.abstract)content+='<details><summary>Read abstract</summary><p>'+esc(r.abstract)+'</p></details>';
  if(r.authors&&r.authors.length)content+='<section><h3>Authors in this guide</h3>'+r.authors.map(id=>{const a=byId.get('author:'+id);return a?'<button class="ux-author-link" data-author="'+esc(id)+'">'+esc(a.title)+' →</button>':''}).join('')+'</section>';
 }
 if(r.kind==='author'){
  content+='<p class="ux-preview-note">'+(r.positions||[]).filter(s=>s.value!=='unknown').length+' of 5 claims have a documented position. Missing evidence is not agreement or neutrality.</p>';
  (r.positions||[]).forEach(s=>{content+='<section><h3>'+esc(s.question)+'</h3><span class="stance-badge '+esc(s.value)+'">'+esc(labels[s.value]||s.value)+'</span><p>'+esc(s.value==='unknown'?'No documented evidence reviewed.':s.rationale)+'</p>'+(s.sources||[]).map(sourceButton).join('')+'</section>'});
  if(r.sources&&r.sources.length)content+='<section><h3>Profile sources</h3>'+r.sources.map(sourceButton).join('')+'</section>';
 }
 if(r.partial)content+='<p class="ux-preview-note">This work is cited in the guide. A detailed summary is not available in the current collection.</p>';
 if(r.url&&safe(r.url))content+='<p><a class="ux-primary" href="'+esc(safe(r.url))+'" target="_blank" rel="noopener" data-no-preview>Read original source ↗</a></p>';
 if(r.path)content+='<p><a href="'+esc(path(r))+'" data-no-preview>Open full '+(r.kind==='author'?'profile or network view':'overview')+' →</a></p>';
 dialog.innerHTML='<div class="ux-toolbar">'+(stack.length>1?'<button class="ux-back" type="button">← Back</button>':'<span>Reading alongside your page</span>')+'<button class="ux-close" type="button">Close ×</button></div><div class="ux-panel-content">'+content+'</div><div class="ux-panel-footer">Close to return to your place on the page.</div>';
 dialog.scrollTop=0;dialog.querySelector('h2').focus({preventScroll:true});
}
function open(r,trigger){if(!dialog.open){opener=trigger;oldOverflow=document.body.style.overflow;document.body.style.overflow='hidden';stack=[];dialog.showModal()}stack.push(r);renderPanel();track('opened_reading_panel',{kind:r.kind,id:r.id||''})}
function close(){dialog.close();stack=[];document.body.style.overflow=oldOverflow;opener?.focus({preventScroll:true});track('closed_reading_panel',{})}
dialog.addEventListener('cancel',e=>{e.preventDefault();close()});
dialog.addEventListener('click',e=>{if(e.target===dialog){const b=dialog.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right)close()}});
document.addEventListener('click',e=>{
 const target=e.target.closest('a,button');if(!target||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
 if(target.matches('.ux-close'))return close();
 if(target.matches('.ux-back')){stack.pop();return renderPanel()}
 if(target.hasAttribute('data-no-preview'))return;
 if(target.dataset.author){const r=byId.get('author:'+target.dataset.author);if(r){e.preventDefault();open(r,target)}return}
 if(target.dataset.source){e.preventDefault();return open(index.get(target.dataset.source)||{kind:'paper',title:target.dataset.title,url:target.dataset.source,partial:true},target)}
 if(target.matches('a')&&!target.closest('.site-nav,.ux-jumps')&&!target.hasAttribute('download')){
  const r=index.get(target.href);if(r&&['paper','author'].includes(r.kind)){e.preventDefault();open(r,target)}else if(!r&&safe(target.href)&&target.closest('[data-cited-sources],.net-card .ev')){e.preventDefault();open({kind:'paper',title:target.textContent,url:target.href,partial:true},target)}
 }
});
// Label form controls consistently and keep each directory's state in the URL.
const main=document.querySelector('main');
if(main){
 main.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),select').forEach(el=>{if(!el.labels?.length&&!el.hasAttribute('aria-label'))el.setAttribute('aria-label',el.placeholder||({theme:'Filter by theme',source:'Filter by source',sort:'Sort results',region:'Filter by region',topic:'Filter by topic'})[el.id]||el.id||'Filter')});
 main.querySelectorAll('[id*=count]').forEach(el=>el.setAttribute('role','status'));
 const controls=[...main.querySelectorAll('.controls input[id],.controls select[id],.au-search input[id]')];
 const params=new URLSearchParams(location.search);
 controls.forEach(el=>{if(params.has(el.id)){if(el.type==='checkbox')el.checked=params.get(el.id)==='1';else el.value=params.get(el.id);el.dispatchEvent(new Event('input',{bubbles:true}))}});
 controls.forEach(el=>el.addEventListener('input',()=>{const u=new URL(location.href);controls.forEach(c=>{const value=c.type==='checkbox'?(c.checked?'1':''):c.value;if(value)u.searchParams.set(c.id,value);else u.searchParams.delete(c.id)});history.replaceState(null,'',u)}));
 const headings=[...main.querySelectorAll(':scope > h2')];
 if(headings.length>2&&!main.querySelector('.ux-hero')){const nav=document.createElement('nav');nav.className='ux-jumps';nav.setAttribute('aria-label','On this page');headings.forEach((h,i)=>{if(!h.id)h.id='section-'+i;const a=document.createElement('a');a.href='#'+h.id;a.textContent=h.textContent.replace('AI-written','').trim();nav.append(a)});const sub=main.querySelector(':scope > .sub')||main.querySelector('h1');sub?.after(nav)}
}
// Homepage/offline search: deterministic search over the published snapshot.
const form=document.querySelector('.ux-search'), input=document.getElementById('ux-query'), resultBox=document.getElementById('ux-results');
if(form){
 let kind='all',limit=8,query='';const kinds={all:'All',claim:'Debates',paper:'Papers',author:'Researchers',news:'News'};
 const hay=records.map(r=>norm([r.title,r.by,r.summary,r.abstract,r.theme,(r.positions||[]).map(s=>s.value!=='unknown'?s.question:'').join(' ')].join(' ')));
 function render(){query=input.value.trim();resultBox.hidden=!query;if(!query){resultBox.replaceChildren();return}
 const terms=norm(query).split(/\s+/),all=query.length<2?[]:records.filter((r,i)=>terms.every(t=>hay[i].includes(t))),rows=all.filter(r=>kind==='all'||r.kind===kind);
 resultBox.innerHTML='<div class="ux-results-head"><h2 id="ux-results-title" tabindex="-1">'+(query.length<2?'Enter at least two characters':'Results for “'+esc(query)+'”')+'</h2><button class="ux-clear">Clear search</button></div><div class="ux-filters">'+Object.entries(kinds).map(([key,label])=>'<button class="ux-filter" data-kind="'+key+'" aria-pressed="'+(key===kind)+'">'+label+' '+(key==='all'?all.length:all.filter(r=>r.kind===key).length)+'</button>').join('')+'</div><p class="small muted" role="status">'+rows.length+' results'+(rows.length>limit?' · '+limit+' shown':'')+'. Papers and researchers open alongside this page.</p>'+rows.slice(0,limit).map(r=>'<a class="ux-result" href="'+esc(path(r))+'"><small>'+esc(kinds[r.kind])+'</small><strong>'+esc(r.title)+'</strong><p>'+esc(r.by||r.theme||'')+'</p><span class="ux-action">'+(['paper','author'].includes(r.kind)?'Quick read →':'Read more →')+'</span></a>').join('')+(!rows.length&&query.length>=2?'<p>No matches. Try a broader topic or an author’s surname.</p>':'')+(rows.length>limit?'<button class="ux-more">Show more results</button>':'');
 }
 function update(){kind='all';limit=8;render();const u=new URL(location.href);if(input.value)u.searchParams.set('q',input.value);else u.searchParams.delete('q');history.replaceState(null,'',u)}
 input.addEventListener('input',update);
 form.addEventListener('submit',e=>{e.preventDefault();render();resultBox.querySelector('h2')?.focus();track('searched',{query:query.slice(0,200),source:'local_index'})});
 resultBox.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.kind){kind=b.dataset.kind;limit=8;render();resultBox.querySelector('[data-kind="'+kind+'"]').focus()}else if(b.matches('.ux-clear')){input.value='';update();input.focus()}else if(b.matches('.ux-more')){const previous=limit;limit+=8;render();resultBox.querySelectorAll('.ux-result')[previous]?.focus()}});
 document.querySelectorAll('[data-query]').forEach(b=>b.addEventListener('click',()=>{input.value=b.dataset.query;update();input.focus()}));
 input.value=new URLSearchParams(location.search).get('q')||'';render();
 window.addEventListener('popstate',()=>{input.value=new URLSearchParams(location.search).get('q')||'';render()});
}
const workspace=document.getElementById('ux-workspace');
if(workspace){const claims=records.filter(r=>r.kind==='claim');function choose(id){const c=claims.find(r=>r.id===id)||claims[0];workspace.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.claim===c.id)));const pane=workspace.querySelector('article');pane.innerHTML='<div class="ux-eyebrow">'+esc(c.id)+'</div><h2>'+esc(c.title)+'</h2><p>'+esc(c.summary)+'</p><p class="small muted">AI-written summary. Sources are linked in the full debate.</p><p><a class="ux-primary" href="'+esc(path(c))+'">Explore this debate →</a></p>';const u=new URL(location.href);u.searchParams.set('claim',c.id);history.replaceState(null,'',u)}workspace.addEventListener('click',e=>{const b=e.target.closest('[data-claim]');if(b){choose(b.dataset.claim);track('selected_debate',{claim:b.dataset.claim})}});choose(new URLSearchParams(location.search).get('claim')||claims[0].id)}
})();
