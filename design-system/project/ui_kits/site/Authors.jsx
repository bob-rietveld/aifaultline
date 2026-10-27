function Authors() {
  const { PageHeader, Tabs, AuthorCard, AuthorGrid, StanceBadge, TextInput, Checkbox, Button, Badge } = NS;
  const [tab, setTab] = React.useState('dir');
  const people = [['Researcher A', 'Professor of Economics · University', true, 'agree'], ['Researcher B', 'Senior Fellow · Institute', false, 'mixed'], ['Researcher C', 'Associate Professor · University', true, 'disagree'], ['Researcher D', 'Research Scientist · AI lab', false, null], ['Researcher E', 'Professor · School of Management', true, 'lean_agree'], ['Researcher F', 'Economist · Central bank', false, 'mixed']];
  return <>
    <PageHeader title="Authors" sub="The researchers in the co-authorship network around the letter's signatories, with their documented positions on the five claims." />
    <Tabs tabs={[{ id: 'dir', label: 'Directory' }, { id: 'map', label: 'Network map' }]} active={tab} onChange={setTab} />
    {tab === 'dir' ? <>
      <div style={{ display: 'flex', gap: 'var(--sp-16)', flexWrap: 'wrap', alignItems: 'center', marginBottom: 'var(--sp-12)' }}>
        <TextInput size="large" placeholder="Search by name, institution or topic" style={{ flex: '1 1 320px', width: 'auto' }} />
        <Checkbox label="Full profile only" /><Checkbox label="Signatories only" />
      </div>
      <p role="status" style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', margin: '0 0 var(--sp-12)' }}>Showing 6 of 212 researchers</p>
      <AuthorGrid>{people.map(([n, r, sig, st]) => <AuthorCard key={n} name={n} role={r}>{st ? <StanceBadge stance={st} /> : <StanceBadge stance="unknown" />}{sig && <Badge variant="gray">signatory</Badge>}</AuthorCard>)}</AuthorGrid>
      <Button>Show all 212</Button>
    </> : <div style={{ border: '1px dashed var(--border-control)', borderRadius: 'var(--radius-md)', padding: 'var(--sp-48)', textAlign: 'center', color: 'var(--ink-2)', fontSize: 'var(--fs-14)' }}>Co-authorship network map (interactive canvas). Not recreated in this kit.</div>}
  </>;
}
window.Authors = Authors;
