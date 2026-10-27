function Debate({ go }) {
  const { PageHeader, DataTable, AiChip, StanceBar } = NS;
  const nav = id => e => { e.preventDefault(); go('claim', id); };
  return <>
    <PageHeader title="The debate" sub={<>Five claims recur in the debate about AI and the economy. For each, this section shows the documented positions, the evidence and who stands where. Every position is cited; none is inferred. Claim summaries are <AiChip />.</>} />
    <DataTable columns={[{ key: 'c', label: 'Claim' }, { key: 'p', label: 'Documented positions', width: '42%' }, { key: 'n', label: 'Coded', numeric: true }]}
      rows={KIT.claims.map(c => ({ c: <><a href="#" onClick={nav(c.id)} style={{ fontWeight: 600, fontSize: 'var(--fs-16)' }}>{c.q}</a><div style={{ color: 'var(--ink-2)', marginTop: 4 }}>{c.blurb}</div></>, p: <StanceBar agree={c.s[0]} mixed={c.s[1]} disagree={c.s[2]} />, n: c.n + ' of 212' }))}
      caption={<>"Coded" counts researchers whose published position an AI agent has classified, with cited evidence, out of the 212 researchers in the network around the letter's signatories. Uncoded means no evidence has been reviewed yet. It does not mean agreement or neutrality.</>} />
  </>;
}
window.Debate = Debate;
