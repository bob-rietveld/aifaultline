(function(){
'use strict';
// Search reads the published content from the Convex API (data-api);
// without a backend every link stays a plain link.
const cfgEl=document.getElementById('ux-data');
const cfg={root:cfgEl.dataset.root,api:(cfgEl.dataset.api||'').replace(/\/$/,'')};
const base=new URL(cfg.root.replace(/\/$/,'')+'/',location.href);
const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safe=s=>{try{const u=new URL(s,base);return /^https?:$/.test(u.protocol)?u.href:''}catch(_){return ''}};
const track=(a,f)=>{if(window.__track)window.__track(a,f)};
// API urls carry the canonical site address; point them at this deployment
const local=u=>{const m=String(u||'').match(/\/((?:research\/p|authors|debate)\/[^?#]*)/);return m?new URL(m[1],base).href:safe(u)};
const cache=new Map();
function get(path){
 if(!cfg.api)return Promise.resolve(null);
 if(!cache.has(path))cache.set(path,fetch(cfg.api+path+(path.includes('?')?'&':'?')+'src=site').then(r=>r.ok?r.json():null).catch(()=>null).then(d=>{if(!d)cache.delete(path);return d}));
 return cache.get(path);
}
// whether a link points at a paper overview page (research/p/<slug>/)
function isPaper(href){
 return href.startsWith(base.href)&&/^research\/p\/[^/]+\/?$/.test(href.slice(base.href.length).split(/[?#]/)[0]);
}
// A full overview can return to the exact collection URL and position.
try {
 document.addEventListener('click',e=>{
  const link=e.target.closest('a');if(!link||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  if(document.querySelector('.discovery-controls')&&isPaper(link.href))
   sessionStorage.setItem('guide-reading-origin',JSON.stringify({url:location.href,scroll:scrollY}));
 });
 const previous=JSON.parse(sessionStorage.getItem('guide-reading-origin')||'null');
 if(previous&&isPaper(location.href)){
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
 if(headings.length>2&&!main.querySelector('.ux-hero')){const nav=document.createElement('nav');nav.className='ux-jumps';nav.setAttribute('aria-label','On this page');headings.forEach((h,i)=>{if(!h.id)h.id='section-'+i;const a=document.createElement('a');a.href='#'+h.id;a.textContent=h.textContent.replace('AI-written','').trim();nav.append(a)});const sub=main.querySelector(':scope > .sub')||main.querySelector('h1');sub?.after(nav)}
}
// Hero search: full-text search through the Convex API.
const form=document.querySelector('.ux-search'), input=document.getElementById('ux-query'), resultBox=document.getElementById('ux-results');
if(form?.hasAttribute('data-canonical')){
 form.addEventListener('submit',e=>{e.preventDefault();const u=new URL('search/',base);u.searchParams.set('q',input.value.trim());location.href=u.href;});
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
   '<p class="small muted" role="status">'+(status||(short?'':rows.length+' results.'))+'</p>'+
   rows.map(r=>'<a class="ux-result" href="'+esc(r.href)+'"'+(r.kind==='news'?' target="_blank" rel="noopener"':'')+'><small>'+esc(kinds[r.kind])+'</small><strong>'+esc(r.title)+'</strong><p>'+esc(r.by||r.theme||'')+'</p><span class="ux-action">Read more</span></a>').join('')+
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
