/* One collection interaction contract for research and news. */
(function () {
  'use strict';
  const config = JSON.parse(document.getElementById('data').textContent);
  const rows = config.records, isPaper = config.kind === 'paper', per = 15;
  const controls = [...document.querySelectorAll('.discovery-controls input,.discovery-controls select')];
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const labels = {productivity:'Productivity',jobs:'Jobs',inequality:'Inequality',regulation:'Regulation',pace:'Pace'};
  const clip = s => s.length > 260 ? s.slice(0, 257).replace(/\s+\S*$/, '') + '…' : s;
  let page = urlPage(), hits = rows;
  for (const key of ['theme','source','region','kind']) {
    const select = $(key); if (!select) continue;
    const counts = new Map(); rows.forEach(r => { if (r[key]) counts.set(r[key], (counts.get(r[key]) || 0) + 1); });
    [...counts].sort(([a],[b])=>a.localeCompare(b)).forEach(([v,n])=>select.add(new Option(v+' ('+n+')',v)));
  }
  function restore() {
    const params = new URLSearchParams(location.search);
    controls.forEach(c => { if(c.type==='checkbox') c.checked=params.get(c.id)==='1';
      else { c.value=params.get(c.id)||(c.id==='sort'?'newest':''); if(c.selectedIndex===-1)c.selectedIndex=0; } });
    page=urlPage(); render();
  }
  function writeURL() {
    const u=new URL(location.href);
    controls.forEach(c=>{const value=c.type==='checkbox'?(c.checked?'1':''):c.value;
      if(value && !(c.id==='sort'&&value==='newest'))u.searchParams.set(c.id,value);else u.searchParams.delete(c.id);});
    if(page>1)u.searchParams.set('page',page);else u.searchParams.delete('page');
    history.replaceState(null,'',u);
  }
  function render() {
    const terms=norm($('q').value).trim().split(/\s+/).filter(Boolean), question=$('question').value;
    hits=rows.filter(r=>{
      if(question && !(r.questions||[]).includes(question))return false;
      for(const key of ['theme','source','region','kind'])if($(key)?.value && r[key]!==$(key).value)return false;
      return terms.every(t=>norm([r.title,r.authors,r.source,r.summary,r.abstract].join(' ')).includes(t));
    });
    if($('sort').value==='newest')hits.sort((a,b)=>(Date.parse(b.date)||0)-(Date.parse(a.date)||0));
    if($('sort').value==='cites')hits.sort((a,b)=>(b.citations||0)-(a.citations||0));
    const matched = hits.length;
    page=Math.max(1,Math.min(page,Math.ceil(hits.length/per)||1));
    const active=controls.some(c=>c.id!=='sort'&&(c.type==='checkbox'?c.checked:c.value));
    $('count').innerHTML=(hits.length ? matched+' of '+rows.length+' '+(isPaper?'papers':'items')+' · showing '+((page-1)*per+1)+'–'+Math.min(page*per,hits.length)
      : 'No matches. Try a broader keyword or clear your filters.')
      +(active?' <button type="button" class="ux-clear" id="clear">Clear filters</button>':'');
    $('question-context').hidden=!question;
    $('question-context').innerHTML=question?'<a href="../debate/'+question+'/">Read the '+esc(labels[question])+' overview</a> · These items address the question; they do not necessarily agree with the claim.'
      :'Question filters use documented topic tags; they do not imply agreement with a claim.';
    $('list').innerHTML=hits.slice((page-1)*per,page*per).map(r=>{
      const summary=r.summary||r.abstract||'';
      const meta=[r.authors,r.source,fmtDate(r.date),r.publication,r.review].filter(Boolean);
      return '<article class="paper discovery-result"><h2 class="t"><a href="'+esc(r.href)+'">'+esc(r.title)+'</a></h2>'
        +(summary?'<p class="desc">'+(!r.summary?'<span class="excerpt-label">Source excerpt · </span>':'')+esc(clip(summary))+'</p>':'<p class="small muted">A summary is not available. Open the source for its findings.</p>')
        +'<p class="meta">'+meta.map(esc).join(' · ')+'</p>'
        +'<div class="discovery-actions">'+(r.questions||[]).map(q=>'<a class="question-link" href="../debate/'+q+'/">'+esc(labels[q])+'</a>').join('')
        +(isPaper?'':'<span class="small muted">'+esc(r.kind)+' · Opens publisher</span>')+'</div></article>';
    }).join('');
    $('pager').innerHTML=pagerHtml(hits.length,page,per);
    if($('clear'))$('clear').onclick=()=>{controls.forEach(c=>{if(c.type==='checkbox')c.checked=false;else c.value=c.id==='sort'?'newest':'';});page=1;writeURL();render();$('q').focus();};
  }
  controls.forEach(c=>c.addEventListener('input',()=>{page=1;writeURL();render();}));
  bindPager($('pager'),$('count'),p=>{page=p;writeURL();render();});
  window.addEventListener('popstate',restore);
  window.addEventListener('pageshow',e=>{if(e.persisted)restore();});
  restore();
})();
