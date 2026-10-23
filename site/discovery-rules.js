/* Conservative headline grouping; a similarity aid, not an event classifier. */
(function(root){
  const stop=new Set(['the','a','an','to','of','and','in','on','for','as','with','by','at','is','its','will']);
  function words(title){return new Set(String(title).toLowerCase().replace(/(\d),(?=\d)/g,'$1').replace(/[^\p{L}\p{N}\s]/gu,' ').split(/\s+/).filter(w=>w&&!stop.has(w)));}
  function similar(a,b){
    if(!a.date||a.date.slice(0,10)!==b.date.slice(0,10)||a.kind!==b.kind)return false;
    const x=words(a.title),y=words(b.title),shared=[...x].filter(w=>y.has(w)).length;
    const nx=[...x].filter(w=>/^\d+$/.test(w)).sort().join(','),ny=[...y].filter(w=>/^\d+$/.test(w)).sort().join(',');
    return x.values().next().value===y.values().next().value&&nx===ny&&shared>=5&&shared/(x.size+y.size-shared)>=0.65;
  }
  function groupCoverage(records){
    const groups=[];
    records.forEach(r=>{const group=groups.find(g=>similar(g,r));if(group)group.coverage.push(r);else groups.push({...r,coverage:[]});});
    return groups;
  }
  const api={similar,groupCoverage};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.GuideDiscovery=api;
})(typeof window!=='undefined'?window:globalThis);
