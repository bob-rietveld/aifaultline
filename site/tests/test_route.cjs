// The one-box router (convex/route.ts): the rules that decide when Jev is
// slow, down or unsure, and how Jev's answers turn into filters. No network.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, '../../convex/route.ts'), 'utf8');
const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
let answers = null, calls = 0;
class TypeSafeClient { async systemOne() { calls++; if (answers instanceof Error) throw answers; return {answers}; } }
const sdk = {TypeSafeClient, choice:(q,c)=>({type:'choice',instructions:q,criteria:c}), noul:q=>({type:'noul',instructions:q})};
const m = {};
new Function('require','exports',js)(name => name === '@typesafe-ai/sdk' ? sdk : name === 'convex/server' ? {getServiceToken: async()=>'t'} : require(name), m);

const r = (q, ask=true) => m.byRules(q, ask);
assert.equal(r('Acemoglu').route, 'search');
assert.equal(r('Will AI take my job?').route, 'ask');
assert.equal(r('how much will AI add to growth').route, 'ask');
assert.equal(r('Will AI take my job?', false).route, 'search', 'no ask when Ask is off');
assert.deepEqual(r('EU AI Act news').filters, {type:['news'], region:'eu'});
assert.equal(r('EU AI Act news').keywords, 'EU AI Act');
assert.deepEqual(r('podcasts about jobs').filters, {type:['news'], kind:'podcast'});
assert.equal(r('podcasts about jobs').keywords, 'jobs');
assert.deepEqual(r('papers on inequality in Europe').filters, {type:['paper']}, 'region only filters news');
assert.deepEqual(r('research on minimum wage').filters, {}, '"research" alone names no type');
assert.deepEqual(r('what does it mean for us').filters, {}, 'lower-case "us" is a pronoun');
assert.equal(r('US layoffs news').filters.region, 'us');

(async () => {
  const ch = (choice, confidence) => ({type:'choice', choice, confidence, probabilities:{}});
  calls = 0;
  let out = await m.routeQuery('jobs', true);
  assert.equal(calls, 0, 'one or two words never wait for Jev');
  assert.equal(out.by, 'rules');

  const none = ch('none', 0.9);
  answers = {mode: ch('search', 0.9), type: ch('any', 0.9), region: none, podcast: {type:'noul', noul:0.1}, question: ch('jobs', 0.9)};
  out = await m.routeQuery('call center job losses', true);
  assert.equal(out.filters.question, 'jobs');
  answers.question = ch('jobs', 0.8);
  out = await m.routeQuery('call center job losses', true);
  assert.equal(out.filters.question, undefined, 'question filter needs 0.85');
  answers = {mode: ch('search', 0.9), type: ch('author', 0.9), region: none, podcast: {type:'noul', noul:0.1}, question: ch('jobs', 0.95)};
  out = await m.routeQuery('economists who study job loss', true);
  assert.equal(out.filters.question, undefined, 'no question filter on researcher profiles');

  answers = {mode: ch('ask', 0.9), type: ch('any', 0.9), region: ch('none', 0.9), podcast: {type:'noul', noul:0.1}, question: none};
  out = await m.routeQuery('robots and the wage share', true);
  assert.equal(out.route, 'ask'); assert.equal(out.by, 'jev');
  out = await m.routeQuery('robots and the wage share', false);
  assert.equal(out.route, 'search', 'Ask off: always search');

  answers = {mode: ch('search', 0.55), type: ch('news', 0.95), region: ch('eu', 0.6), podcast: {type:'noul', noul:0.2}, question: none};
  out = await m.routeQuery('Will AI take my job?', true);
  assert.equal(out.route, 'ask', 'unsure Jev: the rules decide the mode');
  assert.deepEqual(out.filters, {type:['news']}, 'unsure filters are left off');

  answers = {mode: ch('search', 0.9), type: ch('paper', 0.9), region: ch('none', 0.9), podcast: {type:'noul', noul:0.1}, question: none};
  out = await m.routeQuery('podcasts about automation', true);
  assert.deepEqual(out.filters, {type:['news'], kind:'podcast'}, "the visitor's own words win");

  answers = new Error('timeout');
  out = await m.routeQuery('how will AI change wages', true);
  assert.equal(out.by, 'rules'); assert.equal(out.route, 'ask');
  console.log('Route checks passed: rules, filters, fast path, Jev confidence, fallback.');
})().catch(e => { console.error(e); process.exit(1); });
