// Newsletter link reading (convex/sourceLinks.ts): the editor's links are kept,
// the newsletter's furniture (unsubscribe, share, social, view in browser) is
// dropped before anything is opened, trackers are recognised or unwrapped, and
// confirmation emails are told apart from issues. No network.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const root = path.join(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'convex/sourceLinks.ts'), 'utf8');
const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const m = {};
new Function('require','exports',js)(() => ({}), m);

const html = `<html><head><style>a{color:red}</style></head><body>
<a href="https://example.substack.com/p/issue-12?utm_source=email">View in browser</a>
<h2><a href="https://substack.com/redirect/2/abc123?j=xyz">New NBER paper: Generative AI and the labour market</a></h2>
<p>Read <a href='https://www.nber.org/papers/w31161'>the paper</a> and
<a href="https://www.google.com/url?q=https%3A%2F%2Fwww.ft.com%2Fcontent%2Fai-jobs&sa=D">this FT piece</a>.</p>
<a href="https://www.brookings.edu/articles/ai-and-wages/"><img src="x.png" alt="Brookings on AI and wages"></a>
<a href="https://example.substack.com/p/issue-12/comments">Leave a comment</a>
<a href="https://example.substack.com/action/disable_email?token=1">Unsubscribe</a>
<a href="https://twitter.com/someone">Twitter</a>
<a href="https://example.substack.com/p/issue-12?action=share">Share</a>
<a href="https://example.com/why-ai-will-not-replace-most-jobs-like-economists-think">Why AI won't replace jobs like economists think</a>
<a href="mailto:hi@example.com">Email us</a>
</body></html>`;
const text = 'Plain part: see https://arxiv.org/abs/2303.10130. And https://www.nber.org/papers/w31161';

const links = m.extractLinks(html, text);
const urls = links.map((l) => l.url);
assert.ok(urls.includes('https://www.nber.org/papers/w31161'));
assert.ok(urls.includes('https://arxiv.org/abs/2303.10130'), 'bare URL from the text part');
assert.equal(urls.filter((u) => u === 'https://www.nber.org/papers/w31161').length, 1, 'deduped');
assert.equal(links.find((l) => l.url.includes('brookings')).text, 'Brookings on AI and wages', 'image alt as text');
assert.ok(!urls.some((u) => u.startsWith('mailto:')));

const kept = links.filter((l) => !m.isFurniture(l)).map((l) => l.url);
for (const want of ['https://substack.com/redirect/2/abc123?j=xyz', 'https://www.nber.org/papers/w31161',
  'https://www.brookings.edu/articles/ai-and-wages/', 'https://arxiv.org/abs/2303.10130',
  'https://example.com/why-ai-will-not-replace-most-jobs-like-economists-think']) {
  assert.ok(kept.includes(want), `keeps ${want}`);
}
for (const drop of ['comments', 'disable_email', 'twitter.com', 'action=share', 'utm_source=email']) {
  assert.ok(!kept.some((u) => u.includes(drop)), `drops ${drop}`);
}

assert.equal(m.unwrapParam('https://www.google.com/url?q=https%3A%2F%2Fwww.ft.com%2Fcontent%2Fai-jobs&sa=D'),
  'https://www.ft.com/content/ai-jobs');
assert.equal(m.unwrapParam('https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.imf.org%2Fen%2Fx&data=1'),
  'https://www.imf.org/en/x');
assert.equal(m.unwrapParam('https://www.nber.org/papers/w31161'), 'https://www.nber.org/papers/w31161');

assert.ok(m.isTracker('https://substack.com/redirect/2/abc123?j=xyz'));
assert.ok(m.isTracker('https://link.mail.beehiiv.com/ss/c/abc/def'));
assert.ok(m.isTracker('https://us12.list-manage.com/track/click?u=1&id=2'));
assert.ok(!m.isTracker('https://www.nber.org/papers/w31161'));
assert.ok(!m.isTracker('https://example.substack.com/p/issue-12'));

assert.equal(m.tidy('https://www.ft.com/content/ai-jobs?utm_source=x&mc_cid=1&id=7#top'), 'https://www.ft.com/content/ai-jobs?id=7');

const confHtml = '<p>Please confirm your subscription.</p><a href="https://example.substack.com/subscribe/confirm?token=abc">Confirm subscription</a>' +
  '<a href="https://example.substack.com/action/disable_email">Unsubscribe</a>';
const c = m.confirmation('Confirm your subscription to Example', 'Please confirm your subscription.', m.extractLinks(confHtml, ''));
assert.equal(c.is, true);
assert.deepEqual(c.links, ['https://example.substack.com/subscribe/confirm?token=abc']);
assert.equal(m.confirmation('This week in AI and jobs', 'Five new papers.', links).is, false);

for (const drop of ['https://substackcdn.com/image/fetch/$s_!YzQY!,w_80,h_80/https%3A%2F%2Fx.png',
  'https://mollykinder2.substack.com/survey/2771715', 'https://www.normaltech.ai/', 'https://joshuagans.substack.com/archive']) {
  assert.ok(m.isFurniture({url: drop, text: 'Take Survey'}) || m.isFurniture({url: drop, text: 'x'}), `drops ${drop}`);
}
for (const drop of ['https://substack.com/@noahpinion', 'https://substack.com/profile/495098019-justin-wolfers',
  'https://open.substack.com/pub/aiinvestment', 'https://paulkrugman.substack.com/gift', 'http://masterclass.com/pksubstack',
  'https://www.exponentialview.co/api/v1/poll/vote/email', 'https://www.exponentialview.co/perks',
  'https://sidsaladi.substack.com/?embedding_publication_id=396235']) {
  assert.ok(m.isFurniture({url: drop, text: 'x'}), `drops ${drop}`);
}
assert.ok(!m.isFurniture({url: 'https://www.noahpinion.blog/p/ai-vs-the-railroads', text: 'take longer to materialize'}));
assert.ok(!m.isFurniture({url: 'https://aisnakeoil.substack.com/p/ai-as-normal-technology', text: 'AI as Normal Technology essay here'}));
assert.equal(m.newsletterName('', 'aisnakeoil@substack.com'), 'aisnakeoil');
assert.equal(m.newsletterName('Helen Toner from Rising Tide', 'helentoner@substack.com'), 'Helen Toner from Rising Tide');
assert.equal(m.newsletterName(undefined, 'news@example.org'), 'example.org');

console.log('source links ok');
