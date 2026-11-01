// The lookup normaliser (convex/lookup.ts: normLink) must read every link the
// way scripts/lookup.py: norm_link does, since the sync writes the Python form
// and /api/lookup looks up the TypeScript form. No network.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const ts = require('typescript');
const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'convex/lookup.ts'), 'utf8');
const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const m = {};
const stub = {v:{string:()=>null}, query:(x)=>x, paperOut:()=>null, articleOut:()=>null};
new Function('require','exports',js)(() => stub, m);

const cases = {
  'https://institute.deepmind.com/essays/economic-policy-for-agi/': 'institute.deepmind.com/essays/economic-policy-for-agi',
  'http://www.institute.deepmind.com/essays/economic-policy-for-agi?utm_source=x&fbclid=1#top': 'institute.deepmind.com/essays/economic-policy-for-agi',
  'institute.deepmind.com/essays/economic-policy-for-agi': 'institute.deepmind.com/essays/economic-policy-for-agi',
  'https://doi.org/10.3386/W31161': 'doi:10.3386/w31161',
  'doi:10.1093/qje/qjae044': 'doi:10.1093/qje/qjae044',
  '10.1093/qje/qjae044.': 'doi:10.1093/qje/qjae044',
  'https://arxiv.org/pdf/2303.10130v5.pdf': 'arxiv:2303.10130',
  'https://arxiv.org/abs/2303.10130': 'arxiv:2303.10130',
  '2303.10130v2': 'arxiv:2303.10130',
  'https://www.nber.org/papers/w31161?b=2&a=1 x': 'nber.org/papers/w31161?a=1+x&b=2',
  'https://example.com/Path/To/Page/?id=A%20B': 'example.com/path/to/page?id=A+B',
  'Generative AI at Work': null,
  '': null,
};
const py = JSON.parse(execFileSync('python3', ['-c',
  'import json,sys; sys.path.insert(0, "scripts"); import lookup; ' +
  'print(json.dumps({k: lookup.norm_link(k) for k in json.loads(sys.argv[1])}))',
  JSON.stringify(Object.keys(cases))], {cwd: root, env: {...process.env, STORE_DIR: '/nonexistent'}}).toString());
for (const [input, want] of Object.entries(cases)) {
  assert.equal(m.normLink(input), want, `ts: ${input}`);
  assert.equal(py[input], want, `py: ${input}`);
}
assert.equal(m.normTitle('Economic Policy for AGI!'), 'economic policy for agi');
console.log('lookup ok');
