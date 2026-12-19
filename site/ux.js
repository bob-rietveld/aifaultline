(function(){
'use strict';
// Search and the reading panel read the published content from
// the Convex API (data-api); without a backend every link stays a plain link.
const cfgEl=document.getElementById('ux-data');
const cfg={root:cfgEl.dataset.root,api:(cfgEl.dataset.api||'').replace(/\/$/,'')};
const base=new URL(cfg.root.replace(/\/$/,'')+'/',location.href);
const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safe=s=>{try{const u=new URL(s,base);return /^https?:$/.test(u.protocol)?u.href:''}catch(_){return ''}};
const norm=s=>String(s||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
const plain=s=>String(s||'').replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/\*\*/g,'');
const track=(a,f)=>{if(window.__track)window.__track(a,f)};
// API urls carry the canonical site address; point them at this deployment
const local=u=>{const m=String(u||'').match(/\/((?:research\/p|authors|debate)\/[^?#]*)/);return m?new URL(m[1],base).href:safe(u)};
const cache=new Map();
function get(path){
 if(!cfg.api)return Promise.resolve(null);
 if(!cache.has(path))cache.set(path,fetch(cfg.api+path+(path.includes('?')?'&':'?')+'src=site').then(r=>r.ok?r.json():null).catch(()=>null).then(d=>{if(!d)cache.delete(path);return d}));
 return cache.get(path);
}
const claimList=()=>get('/api/claims').then(d=>d||[]);
const authorList=()=>get('/api/authors').then(d=>d||[]);
async function sourcesOf(items){
 return (await Promise.all((items||[]).map(async s=>{
  // the sync adds title/url/published to cited paper keys; older records need a lookup
  if(s.paper_key&&s.title)return s.published?{paper:s.paper_key,title:s.title}:safe(s.url)?{url:safe(s.url),title:s.title}:null;
  if(s.paper_key){const p=await get('/api/papers/'+encodeURIComponent(s.paper_key));return p?{paper:p.id,title:p.title}:null}
  return safe(s.url)?{url:safe(s.url),title:s.quote||s.title||'Supporting source'}:null;
 }))).filter(Boolean);
}
async function loadPaper(id){
 const p=await get('/api/papers/'+encodeURIComponent(id));if(!p)return null;
 const names=new Set((p.authors||[]).map(norm));
 const people=(await authorList()).filter(a=>names.has(norm(a.name)));
 return {kind:'paper',id:p.id,title:p.title,path:local(p.url),url:p.source_url,by:(p.authors||[]).join(', '),date:p.year||'',venue:p.venue,lab:p.lab_report,summary:p.summary,abstract:p.abstract,explainer:p.explainer||{},people};
}
async function loadAuthor(id){
 const [a,claims]=await Promise.all([get('/api/authors/'+encodeURIComponent(id)),claimList()]);if(!a)return null;
 const stances=new Map((a.stances||[]).map(s=>[s.claim,s]));
 const positions=await Promise.all(claims.map(async c=>{const s=stances.get(c.id)||{};return {question:c.title,value:s.stance||'unknown',rationale:s.rationale||'',sources:await sourcesOf(s.evidence)}}));
 return {kind:'author',id:a.id,title:a.name,path:local(a.url),by:a.role,summary:plain(a.bio_md),positions,sources:await sourcesOf(a.sources)};
}
const dialog=document.createElement('dialog');dialog.className='ux-panel';dialog.setAttribute('aria-labelledby','ux-panel-title');document.body.append(dialog);
let stack=[],opener=null,oldOverflow='',pending=0;
function sourceButton(s){return s.paper?'<button class="ux-preview-source" data-paper="'+esc(s.paper)+'">'+esc(s.title)+'<br><small>Read paper overview</small></button>':'<button class="ux-preview-source" data-source="'+esc(s.url)+'" data-title="'+esc(s.title)+'">'+esc(s.title)+'<br><small>Read source details</small></button>'}
function shell(content){
 dialog.innerHTML='<div class="ux-toolbar">'+(stack.length>1?'<button class="ux-back" type="button">← Back</button>':'<span>Reading alongside your page</span>')+'<button class="ux-close" type="button">Close ×</button></div><div class="ux-panel-content">'+content+'</div><div class="ux-panel-footer">Close to return to your place on the page.</div>';
 dialog.scrollTop=0;dialog.querySelector('h2').focus({preventScroll:true});
}
function renderPanel(){
 const r=stack[stack.length-1], labels={agree:'Agrees',lean_agree:'Leans toward agreement',mixed:'Mixed',lean_disagree:'Leans toward disagreement',disagree:'Disagrees',unknown:'Not documented'};
 let content='<div class="ux-eyebrow">'+esc(r.kind==='author'?'Researcher':r.kind==='paper'?'Paper overview':'Source overview')+'</div><h2 id="ux-panel-title" tabindex="-1">'+esc(r.title)+'</h2><p class="small muted">'+esc([r.by,r.date,r.venue].filter(Boolean).join(' · '))+'</p>';
 if(r.url&&safe(r.url))content+='<p class="actions"><a class="ux-primary" href="'+esc(safe(r.url))+'" target="_blank" rel="noopener" data-no-preview>Read original source</a>'+(r.path?'<a href="'+esc(r.path)+'" data-no-preview>Full '+(r.kind==='author'?'profile':'overview')+'</a>':'')+'</p>';
 else if(r.path)content+='<p><a href="'+esc(r.path)+'" data-no-preview>Full profile</a></p>';
 if(r.summary)content+='<section><h3>'+(r.kind==='author'?'About this researcher':'Summary')+'</h3><p>'+esc(r.summary)+'</p><p class="small muted">AI-written from cited sources.</p></section>';
 if(r.kind==='paper'&&!r.partial){
  const ex=r.explainer||{};Object.entries({question:'The question',approach:'How it was studied',findings:'What it finds',limitations:'Limitations'}).forEach(([k,label])=>{if(ex[k])content+='<section><h3>'+label+'</h3><p>'+esc(ex[k])+'</p></section>'});
  if(!r.summary&&!ex.findings)content+='<p class="ux-preview-note">A summary is not available for this record. Read the abstract or original source for its findings.</p>';
  if(r.abstract)content+='<section><h3>'+(r.lab?'Source excerpt':'Abstract')+'</h3><p>'+esc(r.abstract)+'</p></section>';
  if(r.people&&r.people.length)content+='<section><h3>Authors in this guide</h3>'+r.people.map(a=>'<button class="ux-author-link" data-author="'+esc(a.id)+'">'+esc(a.name)+'</button>').join('')+'</section>';
 }
 if(r.kind==='author'){
  content+='<p class="ux-preview-note">'+r.positions.filter(s=>s.value!=='unknown').length+' of '+r.positions.length+' claims have a documented position. Missing evidence is not agreement or neutrality.</p>';
  r.positions.forEach(s=>{content+='<section><h3>'+esc(s.question)+'</h3><span class="stance-badge '+esc(s.value)+'">'+esc(labels[s.value]||s.value)+'</span><p>'+esc(s.value==='unknown'?'No documented evidence reviewed.':s.rationale)+'</p>'+s.sources.map(sourceButton).join('')+'</section>'});
  if(r.sources.length)content+='<section><h3>Profile sources</h3>'+r.sources.map(sourceButton).join('')+'</section>';
 }
 if(r.partial)content+='<p class="ux-preview-note">This work is cited in the guide. A detailed summary is not available in the current collection.</p>';
 shell(content);
}
// load(): a promise of a record; fallback: where to go if it can't be loaded
async function open(load,trigger,fallback){
 if(!dialog.open){opener=trigger;oldOverflow=document.body.style.overflow;document.body.style.overflow='hidden';stack=[];dialog.showModal()}
 const ticket=++pending;
 shell('<h2 id="ux-panel-title" tabindex="-1">Loading…</h2>');
 const r=await load;if(ticket!==pending||!dialog.open)return;
 if(!r){if(fallback){location.href=fallback;return}shell('<h2 id="ux-panel-title" tabindex="-1">This could not be loaded</h2><p>Please try again later.</p>');return}
 stack.push(r);renderPanel();track('opened_reading_panel',{kind:r.kind,id:r.id||''});
}
function close(){pending++;dialog.close();stack=[];document.body.style.overflow=oldOverflow;opener?.focus({preventScroll:true});track('closed_reading_panel',{})}
dialog.addEventListener('cancel',e=>{e.preventDefault();close()});
dialog.addEventListener('click',e=>{if(e.target===dialog){const b=dialog.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right)close()}});
// which guide page a link points at: research/p/<slug>/ or authors/<id>/
function target(href){
 if(!href.startsWith(base.href))return null;
 const rest=href.slice(base.href.length).split(/[?#]/)[0];let m;
 if((m=rest.match(/^research\/p\/([^/]+)\/?$/)))return {kind:'paper',id:decodeURIComponent(m[1])};
 if((m=rest.match(/^authors\/([^/]+)\/?$/))&&m[1]!=='network')return {kind:'author',id:decodeURIComponent(m[1])};
 return null;
}
if(cfg.api)document.addEventListener('click',e=>{
 const t=e.target.closest('a,button');if(!t||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
 if(t.matches('.ux-close'))return close();
 if(t.matches('.ux-back')){stack.pop();return renderPanel()}
 if(t.hasAttribute('data-no-preview'))return;
 if(t.dataset.author){e.preventDefault();return open(loadAuthor(t.dataset.author),t)}
 if(t.dataset.paper){e.preventDefault();return open(loadPaper(t.dataset.paper),t)}
 if(t.dataset.source){e.preventDefault();return open(Promise.resolve({kind:'paper',title:t.dataset.title,url:t.dataset.source,partial:true}),t)}
 if(t.matches('a[data-preview]')&&!t.closest('.site-nav,.ux-jumps')&&!t.hasAttribute('download')){
  const page=target(t.href);
  if(page){e.preventDefault();open(page.kind==='paper'?loadPaper(page.id):loadAuthor(page.id),t,t.href)}
  else if(safe(t.href)&&!t.href.startsWith(base.href)&&t.closest('[data-cited-sources],.net-card .ev')){e.preventDefault();open(Promise.resolve({kind:'paper',title:t.textContent,url:t.href,partial:true}),t)}
 }
});
// A full overview can return to the exact collection URL and position.
try {
 document.addEventListener('click',e=>{
  const link=e.target.closest('a');if(!link||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  if(document.querySelector('.discovery-controls')&&target(link.href)?.kind==='paper'&&!link.hasAttribute('data-preview'))
   sessionStorage.setItem('guide-reading-origin',JSON.stringify({url:location.href,scroll:scrollY}));
 });
 const previous=JSON.parse(sessionStorage.getItem('guide-reading-origin')||'null');
 if(previous&&target(location.href)?.kind==='paper'){
  const u=new URL(previous.url);if(u.origin===location.origin&&u.pathname===new URL('research/',base).pathname){
   const back=document.querySelector('.back a');if(back){back.href=u.href;back.textContent='Back to your results';back.addEventListener('click',()=>sessionStorage.setItem('guide-restore-scroll',JSON.stringify(previous)));}
  }
 }
 const restore=JSON.parse(sessionStorage.getItem('guide-restore-scroll')||'null');
 if(restore&&restore.url===location.href){sessionStorage.removeItem('guide-restore-scroll');requestAnimationFrame(()=>scrollTo(0,Math.max(0,Number(restore.scroll)||0)));}
}catch(_) { /* Reading stays available when storage is blocked. */ }
// Label form controls consistently and keep each directory's state in the URL.
const main=document.querySelector('main');
if(main){
 main.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),select').forEach(el=>{if(!el.labels?.length&&!el.hasAttribute('aria-label'))el.setAttribute('aria-label',el.placeholder||({theme:'Filter by theme',source:'Filter by source',sort:'Sort results',region:'Filter by region',topic:'Filter by topic'})[el.id]||el.id||'Filter')});
 main.querySelectorAll('[id*=count]').forEach(el=>el.setAttribute('role','status'));
 const controls=[...main.querySelectorAll('.controls:not(.discovery-controls) input[id],.controls:not(.discovery-controls) select[id]')];
 const params=new URLSearchParams(location.search);
 controls.forEach(el=>{if(params.has(el.id)){if(el.type==='checkbox')el.checked=params.get(el.id)==='1';else el.value=params.get(el.id);el.dispatchEvent(new Event('input',{bubbles:true}))}});
 controls.forEach(el=>el.addEventListener('input',()=>{const u=new URL(location.href);controls.forEach(c=>{const value=c.type==='checkbox'?(c.checked?'1':''):c.value;if(value)u.searchParams.set(c.id,value);else u.searchParams.delete(c.id)});history.replaceState(null,'',u)}));
 const headings=[...main.querySelectorAll(':scope > h2')];
 if(headings.length>2&&!main.querySelector('.ux-hero,[data-no-jumps],.ux-jumps')){
  const nav=document.createElement('nav');
  nav.className='ux-jumps';
  headings.forEach((h,i)=>{
   if(!h.id)h.id='section-'+i;
   const a=document.createElement('a');
   a.href='#'+h.id;
   a.textContent=h.textContent.replace('AI-written','').trim();
   nav.append(a);
  });
  main.prepend(nav);
 }
 const index=main.querySelector('.ux-jumps');
 if(index && index.querySelectorAll('a').length>1) pageIndex(index);
 if(main.querySelector('.question-summary')){
  groupChoices('#why > .wd-crux','Compare assumptions',true);
  groupChoices('#researchers .who-cols > div','Researcher positions');
  groupChoices('#read .ess-grid > div','Reading list');
 }
}

// Keep ordinary fragment links and browser history. The same list acts as a
// margin index on wide screens and a disclosure below the header elsewhere.
function pageIndex(nav){
 const top=document.createElement('a');
 top.href='#main';
 top.textContent='Overview';
 const menu=document.createElement('div');
 menu.id='page-sections';
 menu.append(top,...nav.children);
 const button=document.createElement('button');
 button.type='button';
 button.setAttribute('aria-controls',menu.id);
 button.setAttribute('aria-expanded','false');
 button.innerHTML='On this page <span>Overview</span>';
 nav.className='page-index';
 nav.setAttribute('aria-label','On this page');
 nav.append(button,menu);
 main.before(nav);
 const entries=[...menu.children].map(link=>[link,document.getElementById(link.hash.slice(1))])
  .filter(([,target])=>target);
 const close=()=>button.setAttribute('aria-expanded','false');
 const open=()=>button.getAttribute('aria-expanded')==='true';
 button.addEventListener('click',()=>button.setAttribute('aria-expanded',String(!open())));
 nav.addEventListener('keydown',e=>{
  if(e.key==='Escape' && open()){close();button.focus();}
 });
 document.addEventListener('pointerdown',e=>{if(!nav.contains(e.target))close();});
 document.addEventListener('focusin',e=>{if(open()&&!nav.contains(e.target))close();});
 menu.addEventListener('click',e=>{
  if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  const target=entries.find(([link])=>link===e.target)?.[1];
  if(!target)return;
  close();
  target.tabIndex=-1;
  target.focus({preventScroll:true});
 });
 const header=document.querySelector('.site-nav');
 let current, frame;
 function update(){
  frame=0;
  // A short final section may never reach the sticky header.
  const atEnd=scrollY>0 && scrollY+innerHeight>=document.documentElement.scrollHeight-1;
  const edge=atEnd ? innerHeight : nav.getBoundingClientRect().bottom+36;
  let active=top;
  for(const [link,section] of entries){
   if(!link.hidden && section.getClientRects().length && section.getBoundingClientRect().top<=edge)active=link;
  }
  if(current===active)return;
  current?.removeAttribute('aria-current');
  current=active;
  active.setAttribute('aria-current','location');
  button.querySelector('span').textContent=active.textContent;
 }
 function schedule(){if(!frame)frame=requestAnimationFrame(update);}
 const resize=new ResizeObserver(()=>{
  if(!header.classList.contains('open')){
   document.documentElement.style.setProperty('--site-height',header.offsetHeight+'px');
  }
  schedule();
 });
 resize.observe(header);
 resize.observe(main);
 window.addEventListener('scroll',schedule,{passive:true});
 window.addEventListener('resize',schedule);
 update();
}

// Short, switchable groups with an explicit way to read everything. Keep all
// content in the document for printing, no-JS readers and incoming fragments.
function groupChoices(selector,label,byTopic=false){
 const groups=[...main.querySelectorAll(selector)];
 if(groups.length<2)return;
 const controls=document.createElement('div');
 controls.className='group-choices';
 controls.setAttribute('role','group');
 controls.setAttribute('aria-label',label);
 const titles=groups.map(group=>group.querySelector('h3').textContent.trim());
 const parent=groups[0].parentElement;
 const status=document.createElement('span');
 status.className='group-status';
 status.setAttribute('role','status');
 function choose(selected){
  groups.forEach((group,i)=>group.hidden=selected!==-1 && i!==selected);
  for(const b of controls.querySelectorAll('button')){
   b.setAttribute('aria-pressed',String(Number(b.value)===selected));
  }
  parent.classList.toggle('one-group',selected!==-1);
  status.textContent=selected===-1?'Showing all groups':titles[selected];
 }
 for(let i=0;i<=groups.length;i++){
  const b=document.createElement('button');
  b.type='button';
  b.value=i===groups.length?-1:i;
  b.textContent=i===groups.length?'Show all':groups[i].dataset.topic||titles[i];
  if(byTopic && i<groups.length)b.title=titles[i];
  b.addEventListener('click',()=>choose(Number(b.value)));
  controls.append(b);
 }
 controls.append(status);
 if(byTopic)groups[0].before(controls);
 else parent.before(controls);
 function revealFragment(){
  const target=document.getElementById(location.hash.slice(1));
  const i=groups.findIndex(group=>group.contains(target));
  if(i>=0 && groups[i].hidden){choose(i);target.scrollIntoView();}
 }
 choose(byTopic || matchMedia('(max-width: 720px)').matches ? 0 : -1);
 revealFragment();
 window.addEventListener('hashchange',revealFragment);
}
// Hero search: full-text search through the Convex API.
const form=document.querySelector('.ux-search'), input=document.getElementById('ux-query'), resultBox=document.getElementById('ux-results');
if(form?.hasAttribute('data-canonical')){
 form.addEventListener('submit',e=>{if(form.dataset.ask)return;e.preventDefault();const u=new URL('search/',base);u.searchParams.set('q',input.value.trim());location.href=u.href;});
}else if(form&&!cfg.api){
 form.hidden=true;document.querySelector('.ux-suggestions')?.setAttribute('hidden','');
 const helper=document.getElementById('ux-search-help');if(helper)helper.textContent='Search is not available in this build. Browse the collections below.';
}else if(form){
 let kind='all',query='',all=[],timer=0,ticket=0;
 const kinds={all:'All',claim:'Debates',paper:'Papers',author:'Researchers',news:'News'};
 const toRecord=r=>({kind:r.type,id:r.id,title:r.title,href:r.type==='news'?safe(r.url):local(r.url),
  by:r.type==='paper'?(r.authors||[]).join(', '):r.type==='news'?[r.outlet,r.date].filter(Boolean).join(' · '):r.type==='author'?r.role:r.statement,theme:r.theme});
 function render(status){
  resultBox.hidden=!query;if(!query){resultBox.replaceChildren();return}
  const rows=all.filter(r=>kind==='all'||r.kind===kind),short=query.length<2;
  resultBox.innerHTML='<div class="ux-results-head"><h2 id="ux-results-title" tabindex="-1">'+(short?'Enter at least two characters':'Results for “'+esc(query)+'”')+'</h2><button class="ux-clear">Clear search</button></div>'+
   (short?'':'<div class="ux-filters">'+Object.entries(kinds).map(([key,label])=>'<button class="ux-filter" data-kind="'+key+'" aria-pressed="'+(key===kind)+'">'+label+' '+(key==='all'?all.length:all.filter(r=>r.kind===key).length)+'</button>').join('')+'</div>')+
   '<p class="small muted" role="status">'+(status||(short?'':rows.length+' results. Papers and researchers open alongside this page.'))+'</p>'+
   rows.map(r=>'<a class="ux-result" href="'+esc(r.href)+'"'+(r.kind==='news'?' target="_blank" rel="noopener"':'')+'><small>'+esc(kinds[r.kind])+'</small><strong>'+esc(r.title)+'</strong><p>'+esc(r.by||r.theme||'')+'</p><span class="ux-action">'+(['paper','author'].includes(r.kind)?'Quick read':'Read more')+'</span></a>').join('')+
   (!status&&!rows.length&&!short?'<p>No matches. Try a broader topic or an author’s surname.</p>':'');
 }
 async function run(){
  query=input.value.trim();kind='all';all=[];
  if(query.length<2)return render();
  const mine=++ticket;render('Searching…');
  const d=await get('/api/search?q='+encodeURIComponent(query)+'&limit=50');
  if(mine!==ticket)return;
  if(!d)return render('Search is unavailable right now. Please try again.');
  all=(d.results||[]).map(toRecord).filter(r=>r.href);render();
 }
 function update(){clearTimeout(timer);timer=setTimeout(run,250);const u=new URL(location.href);if(input.value)u.searchParams.set('q',input.value);else u.searchParams.delete('q');history.replaceState(null,'',u)}
 input.addEventListener('input',update);
 form.addEventListener('submit',async e=>{e.preventDefault();clearTimeout(timer);await run();resultBox.querySelector('h2')?.focus();track('searched',{query:query.slice(0,200),source:'site_search'})});
 resultBox.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.kind){kind=b.dataset.kind;render();resultBox.querySelector('[data-kind="'+kind+'"]').focus()}else if(b.matches('.ux-clear')){input.value='';update();input.focus()}});
 document.querySelectorAll('[data-query]').forEach(b=>b.addEventListener('click',()=>{input.value=b.dataset.query;update();input.focus()}));
 input.value=new URLSearchParams(location.search).get('q')||'';run();
 window.addEventListener('popstate',()=>{input.value=new URLSearchParams(location.search).get('q')||'';run()});
}
})();
