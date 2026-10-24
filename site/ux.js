(function(){
'use strict';
// Small shared behaviours; search itself lives on /search/ and in the header form.
const cfgEl=document.getElementById('ux-data');
const cfg={root:cfgEl.dataset.root,api:(cfgEl.dataset.api||'').replace(/\/$/,'')};
const base=new URL(cfg.root.replace(/\/$/,'')+'/',location.href);
// whether a link points at a paper overview page (research/p/<slug>/)
function isPaper(href){
 return href.startsWith(base.href)&&/^research\/p\/[^/]+\/?$/.test(href.slice(base.href.length).split(/[?#]/)[0]);
}
// A full overview can return to the exact collection URL and position.
try {
 document.addEventListener('click',e=>{
  const link=e.target.closest('a');if(!link||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  if(document.querySelector('.list-controls')&&isPaper(link.href))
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
// A chart wider than a phone opens on its newest (right-hand) end.
document.querySelectorAll('.vp-scroll').forEach(el=>{if(el.scrollWidth>el.clientWidth)el.scrollLeft=el.scrollWidth;});
// Label any unlabelled form control by its placeholder.
const main=document.querySelector('main');
if(main)main.querySelectorAll('input:not([type=hidden]):not([type=checkbox]),select').forEach(el=>{if(!el.labels?.length&&!el.hasAttribute('aria-label'))el.setAttribute('aria-label',el.placeholder||el.id||'Filter')});
})();
