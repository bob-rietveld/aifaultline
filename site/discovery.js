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
  let saved = new Set(), storageAvailable = true;
  const compared = new Set();
  try { const value = JSON.parse(localStorage.getItem('guide-saved-papers') || '[]'); saved = new Set(Array.isArray(value) ? value.filter(x=>typeof x==='string') : []); }
  catch (_) { storageAvailable = false; }
  const byId = new Map(rows.map(r => [r.id, r]));
  let page = urlPage(), hits = rows;
  const filterKeys = ['standing','theme','source','region','kind'];
  const standingRank = new Map(rows.map(r => [r.standing, r.standingRank]));
  for (const key of filterKeys) {
    const select = $(key); if (!select) continue;
    const counts = new Map(); rows.forEach(r => { if (r[key]) counts.set(r[key], (counts.get(r[key]) || 0) + 1); });
    const order = key === 'standing' ? ([a],[b]) => standingRank.get(a) - standingRank.get(b) : ([a],[b]) => a.localeCompare(b);
    [...counts].sort(order).forEach(([v,n])=>select.add(new Option(v+' ('+n+')',v)));
  }
  function sortDefault(){return $('sort').dataset.default||'newest';}
  function restore() {
    const params = new URLSearchParams(location.search);
    controls.forEach(c => { if(c.type==='checkbox') c.checked=params.get(c.id)==='1';
      else { c.value=params.get(c.id)||(c.id==='sort'?sortDefault():''); if(c.selectedIndex===-1)c.selectedIndex=0; } });
    page=urlPage(); render();
  }
  function writeURL() {
    const u=new URL(location.href);
    controls.forEach(c=>{const value=c.type==='checkbox'?(c.checked?'1':''):c.value;
      if(value && !(c.id==='sort'&&value===sortDefault()))u.searchParams.set(c.id,value);else u.searchParams.delete(c.id);});
    if(page>1)u.searchParams.set('page',page);else u.searchParams.delete('page');
    history.replaceState(null,'',u);
  }
  function render() {
    const terms=norm($('q').value).trim().split(/\s+/).filter(Boolean), question=$('question').value;
    hits=rows.filter(r=>{
      if(question && !(r.questions||[]).includes(question))return false;
      if($('argument')?.value && !(r.arguments||[]).includes($('argument').value))return false;
      if(isPaper && $('savedonly').checked && !saved.has(r.id))return false;
      for(const key of filterKeys)if($(key)?.value && r[key]!==$(key).value)return false;
      return terms.every(t=>norm([r.title,r.allAuthors||r.authors,r.source,r.summary,r.abstract].join(' ')).includes(t));
    });
    if($('sort').value==='newest')hits.sort((a,b)=>(Date.parse(b.date)||0)-(Date.parse(a.date)||0));
    if($('sort').value==='cites')hits.sort((a,b)=>(b.citations||0)-(a.citations||0));
    if($('sort').value==='standing')hits.sort((a,b)=>(a.standingRank??99)-(b.standingRank??99)||(Date.parse(b.date)||0)-(Date.parse(a.date)||0));
    const matched = hits.length;
    if(!isPaper)hits=GuideDiscovery.groupCoverage(hits);
    page=Math.max(1,Math.min(page,Math.ceil(hits.length/per)||1));
    const active=controls.some(c=>c.id!=='sort'&&(c.type==='checkbox'?c.checked:c.value));
    $('count').innerHTML=(hits.length ? matched+' of '+rows.length+' '+(isPaper?'papers':'items')+(matched!==hits.length?' in '+hits.length+' headline groups':'')+' · showing '+((page-1)*per+1)+'–'+Math.min(page*per,hits.length)
      : (isPaper&&$('savedonly').checked?'No saved papers match. Save a paper from the full collection to find it here.':'No matches. Try a broader keyword or clear your filters.'))
      +(active?' <button type="button" class="ux-clear" id="clear">Clear filters</button>':'');
    const arg=$('argument')?.value;
    $('question-context').hidden=!question&&!arg;
    $('question-context').innerHTML=arg?'Papers that make this argument, each with the sentence from its abstract that makes it. <a href="../debate/'+esc($('argument').selectedOptions[0].dataset.question)+'/#arg-'+esc(arg)+'">See it among the main arguments</a>'
      :question?'<a href="../debate/'+question+'/">Read the '+esc(labels[question])+' overview</a> · These items address the question; they do not necessarily agree with the claim.'
      :'Question filters use documented topic tags; they do not imply agreement with a claim.';
    $('list').innerHTML=hits.slice((page-1)*per,page*per).map(r=>{
      const argq=$('argument')?.value&&(r.argQuotes||{})[$('argument').value];
      let summary=r.summary||r.abstract||'';
      if(argq&&norm(summary).includes(norm(argq).slice(0,80)))summary=r.summary&&!norm(r.summary).includes(norm(argq).slice(0,80))?r.summary:'';
      const src=r.source?(r.sourceSlug?'<a href="../sources/'+esc(r.sourceSlug)+'/">'+esc(r.source)+'</a>':esc(r.source)):'';
      const who=(r.authorLinks||[]).length?r.authorLinks.map(([n,h])=>h?'<a href="../'+esc(h)+'">'+esc(n)+'</a>':esc(n)).join(', '):esc(r.authors);
      const meta=[who,src,esc(fmtDate(r.date)),esc(r.standing||r.publication),esc(r.review)].filter(Boolean);
      return '<article class="paper discovery-result"><h2 class="t"><a data-no-preview href="'+esc(r.href)+'">'+esc(r.title)+'</a></h2>'
        +(argq?'<blockquote class="arg-quote">“'+esc(argq.trim())+'”</blockquote>':'')
        +(summary?'<p class="desc">'+(!r.summary?'<span class="excerpt-label">Source excerpt · </span>':'')+esc(clip(summary))+'</p>':argq?'':'<p class="small muted">A summary is not available. Open the source for its findings.</p>')
        +'<p class="meta">'+meta.join(' · ')+'</p>'
        +'<div class="discovery-actions">'+(r.questions||[]).map(q=>'<a class="question-link" href="../debate/'+q+'/">'+esc(labels[q])+'</a>').join('')
        +(isPaper?'<a class="ux-preview-trigger" data-preview href="'+esc(r.href)+'" aria-label="Quick read: '+esc(r.title)+'">Quick read</a>'
          +'<button class="ux-clear save-paper" data-save="'+esc(r.id)+'" aria-pressed="'+saved.has(r.id)+'" aria-label="'+(saved.has(r.id)?'Unsave: ':'Save: ')+esc(r.title)+'">'+(saved.has(r.id)?'Saved':'Save')+'</button>'
          +'<button class="ux-clear" data-compare="'+esc(r.id)+'" aria-pressed="'+compared.has(r.id)+'" aria-label="Compare: '+esc(r.title)+'">'+(compared.has(r.id)?'Selected':'Compare')+'</button>'
          :'<span class="small muted">'+esc(r.kind)+' · Opens publisher</span>')+'</div>'
        +((r.mentions||[]).length?'<p class="small muted" data-related="news_mentions">Mentions: '+r.mentions.map(m=>'<a href="'+esc(m.href)+'">'+esc(m.t)+'</a>').join(' · ')+'</p>':'')
        +((r.coverage||[]).length?'<div class="related-coverage"><p class="small muted">Similar headlines from other coverage</p><ul>'+r.coverage.map(other=>'<li><a href="'+esc(other.href)+'">'+esc(other.title)+'</a> <span class="small muted">'+esc(other.source)+'</span></li>').join('')+'</ul></div>':'')+'</article>';
    }).join('');
    $('pager').innerHTML=pagerHtml(hits.length,page,per);
    if($('clear'))$('clear').onclick=()=>{controls.forEach(c=>{if(c.type==='checkbox')c.checked=false;else c.value=c.id==='sort'?sortDefault():'';});page=1;writeURL();render();$('q').focus();};
  }
  controls.forEach(c=>c.addEventListener('input',()=>{page=1;writeURL();render();}));
  function comparison() {
    const box=$('comparison');if(!box)return;
    box.hidden=!compared.size;if(box.hidden)return;
    const selected=[...compared].map(id=>byId.get(id));
    const fields=[['Question',r=>r.explainer?.question],['Method',r=>r.explainer?.approach],['Finding',r=>r.explainer?.findings||r.summary],['Limitations',r=>r.explainer?.limitations],['Publication',r=>[r.publication,r.source,fmtDate(r.date),r.review].filter(Boolean).join(' · ')]];
    box.innerHTML='<a class="comparison-jump" href="#comparison" aria-live="polite">Compare '+selected.length+' selected '+(selected.length===1?'paper':'papers')+'</a><h2>Compare your reading</h2><p class="small muted">Choose up to three papers. These summaries do not make different methods or populations directly comparable. Missing information is not evidence of no effect.</p>'
      +'<button type="button" class="ux-clear" id="clear-comparison">Clear comparison</button>'
      +(selected.length<2?'<p role="status">One paper selected. Choose another to compare.</p>':'<div class="table-scroll" tabindex="0" role="region" aria-label="Paper comparison table"><table><thead><tr><th scope="col">Read across</th>'+selected.map(r=>'<th scope="col"><a href="'+esc(r.href)+'">'+esc(r.title)+'</a></th>').join('')+'</tr></thead><tbody>'+fields.map(([label,value])=>'<tr><th scope="row">'+label+'</th>'+selected.map(r=>'<td>'+esc(value(r)||'Not available in this guide')+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>');
    $('clear-comparison').onclick=()=>{compared.clear();comparison();render();$('count').focus();};
  }
  $('list').addEventListener('click',e=>{
    const compare=e.target.closest('[data-compare]');
    if(compare){const id=compare.dataset.compare;if(compared.has(id))compared.delete(id);else if(compared.size<3)compared.add(id);else{$('count').textContent='Three papers selected. Clear the comparison before choosing another.';return;}
      compare.setAttribute('aria-pressed',String(compared.has(id)));compare.textContent=compared.has(id)?'Selected':'Compare';comparison();return;}
    const button=e.target.closest('[data-save]');if(!button||!byId.has(button.dataset.save))return;
    const id=button.dataset.save, pressed=!saved.has(id);pressed?saved.add(id):saved.delete(id);
    try{localStorage.setItem('guide-saved-papers',JSON.stringify([...saved]));}catch(_){storageAvailable=false;}
    button.textContent=pressed?'Saved':'Save';button.setAttribute('aria-pressed',String(pressed));button.setAttribute('aria-label',(pressed?'Unsave: ':'Save: ')+byId.get(id).title);
    if($('savedonly').checked){render();$('count').focus();}
    if(!storageAvailable)$('count').append(' Saving is available for this visit only; browser storage is unavailable.');
  });
  bindPager($('pager'),$('count'),p=>{page=p;writeURL();render();});
  window.addEventListener('popstate',restore);
  window.addEventListener('pageshow',e=>{if(e.persisted)restore();});
  restore();
})();
