// Exercise the real query handler against a small fake index; no live writes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../../convex/content.ts'), 'utf8');
const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const exportsObject = {};
new Function('require','exports',js)(name => name === './_generated/server' ? {query:x=>x} : name === './schema' ? {QUESTION_FLAGS:{productivity:'qProductivity',jobs:'qJobs',inequality:'qInequality',regulation:'qRegulation',pace:'qPace'}} : require(name), exportsObject);
function database() {
  const calls=[];
  return {calls, db:{query(table){
    return {withSearchIndex(name, filter){
      const chain={search(field,q){calls.push(['search',table,field,q]);return chain;},eq(field,value){calls.push(['eq',table,field,value]);return chain;}};
      filter(chain);
      const row=table==='papers'?{key:'paper-1',slug:'paper-1',title:'Paper',published:true,data:{summary:'Public summary',score:99}}:
        {key:'news-1',title:'News',published:true,data:{url:'https://example.com',summary:'Public news'}};
      return {async take(n){calls.push(['take',table,n]);return [row];},async paginate(options){calls.push(['paginate',table,options]);return {page:[row],isDone:false,continueCursor:'next-page'};}};
    }};
  }}};
}
(async()=>{
  const single=database();const result=await exportsObject.search.handler(single,{q:'jobs',types:['paper'],cursor:'prior-page',limit:10});
  assert.equal(result.nextCursor,'next-page');
  assert.deepEqual(single.calls.find(c=>c[0]==='paginate'),['paginate','papers',{numItems:10,cursor:'prior-page'}]);
  assert(single.calls.some(c=>c[0]==='eq'&&c[2]==='published'&&c[3]===true));
  assert(!JSON.stringify(result).includes('score'));
  const mixed=database();await exportsObject.search.handler(mixed,{q:'jobs',types:['paper','news'],limit:50});
  assert.equal(mixed.calls.filter(c=>c[0]==='paginate').length,0);
  assert.equal(mixed.calls.filter(c=>c[0]==='take').length,2);
  const byQ=database();await exportsObject.search.handler(byQ,{q:'jobs',types:['paper','news'],question:'jobs',limit:10});
  assert.equal(byQ.calls.filter(c=>c[0]==='eq'&&c[2]==='qJobs'&&c[3]===true).length,2,'question filter on papers and news');
  const badQ=database();await exportsObject.search.handler(badQ,{q:'jobs',types:['paper'],question:'nonsense',limit:10});
  assert(!badQ.calls.some(c=>c[0]==='eq'&&String(c[2]).startsWith('q')),'unknown question is ignored');
  console.log('Search checks passed: cursor continuity, published-only filtering, score exclusion, bounded mixed search.');
})().catch(e=>{console.error(e);process.exit(1);});
