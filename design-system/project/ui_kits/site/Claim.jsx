function Claim({ id, go }) {
  const { PageHeader, SectionHeading, KeyFact, KeyFacts, PaperItem, StanceBadge, StanceBar, Blockquote, AiChip, Note } = NS;
  const c = KIT.claims.find(x => x.id === id) || KIT.claims[0];
  const back = e => { e.preventDefault(); go('debate'); };
  const who = [['agree', 'Researcher A', 'University'], ['lean_agree', 'Researcher D', 'Business school'], ['mixed', 'Researcher B', 'Institute'], ['disagree', 'Researcher C', 'University']];
  const prose = { maxWidth: 'var(--measure)', margin: '0 0 var(--sp-16)' };
  return <>
    <PageHeader back={<a href="#" onClick={back}>The debate</a>} title={c.q} sub={c.blurb} />
    <Blockquote>The claim, as coded: “{c.text}”</Blockquote>
    <StanceBar agree={c.s[0]} mixed={c.s[1]} disagree={c.s[2]} total style={{ maxWidth: 480, margin: 'var(--sp-24) 0' }} />
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(320px, 100%), 1fr))', gap: '0 var(--sp-48)' }}>
      <div><SectionHeading>The case for</SectionHeading><p style={{ ...prose, color: 'var(--ink-2)' }}>[AI-written claim note: supporting arguments with inline citations.] <AiChip /></p></div>
      <div><SectionHeading>The case against</SectionHeading><p style={{ ...prose, color: 'var(--ink-2)' }}>[AI-written claim note: counter-arguments with inline citations.] <AiChip /></p></div>
    </div>
    {c.id === 'productivity' && <>
      <SectionHeading>What the evidence says</SectionHeading>
      <KeyFacts><KeyFact value="69" what="studies coded in the living paper" /><KeyFact value="17" what="of them are lab or field experiments" /></KeyFacts>
      <DataTable columns={[{ key: 't', label: 'Study' }, { key: 'e', label: 'Reported effect' }]}
        rows={KIT.evidence.map(r => ({ t: <><a href="#">{r.t}</a><div style={{ color: 'var(--ink-3)' }}>{r.a}, {r.y}</div></>, e: r.e }))} />
      <Note><strong style={{ color: 'var(--ink-1)' }}>How to read experiments.</strong> They measure a causal effect in a controlled setting. Ask how far the result generalizes beyond the tasks tested.</Note>
    </>}
    <SectionHeading>Who stands where</SectionHeading>
    <p style={{ ...prose, fontSize: 'var(--fs-14)', color: 'var(--ink-2)' }}>Documented positions only, coded with cited evidence by an AI agent: {c.n} of 212 mapped researchers so far. Everyone else is unknown, which is neither agreement nor neutrality.</p>
    <div style={{ borderTop: '1px solid var(--grid)' }}>{who.map(([s, n, inst]) => <PaperItem key={n} title={<span style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}><a href="#">{n}</a><StanceBadge stance={s} /></span>} venue={inst}>
      <p style={{ fontSize: 'var(--fs-14)', margin: '8px 0 0', maxWidth: 'var(--measure)' }}>[One-sentence rationale for the coded position, citing the evidence.]</p>
    </PaperItem>)}</div>
  </>;
}
window.Claim = Claim;
