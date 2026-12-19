function Research() {
  const { PageHeader, PaperItem, FilterBar, TextInput, Select, Checkbox, Button } = NS;
  const [q, setQ] = React.useState(''); const [th, setTh] = React.useState(''); const [src, setSrc] = React.useState('');
  const themes = [...new Set(KIT.papers.map(p => p.theme))];
  const list = KIT.papers.filter(p => (!th || p.theme === th) && (!src || p.source === src) && (!q || (p.title + p.authors.join(' ') + p.venue).toLowerCase().includes(q.toLowerCase())));
  const filtered = q || th || src;
  return <>
    <PageHeader title="Research" sub="Papers on AI's impact on the economy, productivity and policy, collected daily from OpenAlex, arXiv and NBER. Seeded from the signatories' universities and co-authors." />
    <FilterBar count={filtered ? list.length + ' of 309 papers match' : 'Showing 5 of 309 papers'} onReset={filtered ? () => { setQ(''); setTh(''); setSrc(''); } : null}>
      <TextInput placeholder="Search title, author, venue or abstract" value={q} onChange={e => setQ(e.target.value)} style={{ flex: '1 1 260px', width: 'auto' }} />
      <Select label="Theme" value={th} onChange={e => setTh(e.target.value)} options={[{ value: '', label: 'All themes' }, ...themes.map(t => ({ value: t, label: t }))]} />
      <Select label="Source" value={src} onChange={e => setSrc(e.target.value)} options={[{ value: '', label: 'All sources' }, 'arXiv', 'lab', 'OpenAlex', 'NBER']} />
      <Select label="Sort" options={[{ value: 'n', label: 'Newest first' }, { value: 'c', label: 'Most cited' }, { value: 's', label: 'Most relevant' }]} />
      <Checkbox label="Signatory authors only" />
    </FilterBar>
    <div style={{ borderTop: '1px solid var(--grid)' }}>
      {list.map((p, i) => <PaperItem key={i} title={p.title} href="#" authors={p.authors} venue={p.venue} date={p.date} theme={p.theme} source={p.source} peerReviewed={!p.lab} overviewHref="#" summary={p.summary} />)}
      {!list.length && <p style={{ color: 'var(--ink-2)', padding: 'var(--sp-24) 0' }}>No papers match these filters.</p>}
    </div>
    {list.length > 0 && <div style={{ marginTop: 'var(--sp-24)' }}><Button>Show 50 more</Button></div>}
  </>;
}
window.Research = Research;
