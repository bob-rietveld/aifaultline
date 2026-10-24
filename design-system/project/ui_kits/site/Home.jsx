function Home({ go }) {
  const { PageHeader, SectionHeading, Card, CardGrid, LatestList, Signup, StanceBar, TileRow, Tile } = NS;
  const nav = (p, id) => e => { e.preventDefault(); go(p, id); };
  return <>
    <PageHeader title="What is AI actually doing to the economy?" sub="Researchers disagree about productivity, jobs, inequality, regulation, and how fast any of it arrives. This site tracks the evidence on each question, updated daily, and shows where the experts part ways." />
    <TileRow><Tile value="309" label="Papers tracked" context="5 added today" /><Tile value="212" label="Researchers mapped" context="co-authorship network" /><Tile value="126" label="Positions coded" context="with cited evidence" /></TileRow>
    <SectionHeading aside={<a href="#" onClick={nav('debate')}>Compare all five</a>}>Five open questions</SectionHeading>
    <CardGrid>{KIT.claims.map(c => <Card key={c.id} title={c.q} description={c.blurb} onClick={nav('claim', c.id)}>
      <StanceBar agree={c.s[0]} mixed={c.s[1]} disagree={c.s[2]} />
    </Card>)}</CardGrid>
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(320px, 100%), 1fr))', gap: '0 var(--sp-48)' }}>
      <div><SectionHeading aside={<a href="#" onClick={nav('research')}>All 309 papers</a>}>New research</SectionHeading>
        <LatestList items={KIT.papers.map(p => ({ title: p.title, href: '#', meta: p.venue + ' · ' + p.date }))} /></div>
      <div><SectionHeading aside={<a href="#">All news</a>}>In the news</SectionHeading>
        <LatestList items={KIT.news.map(n => ({ ...n, href: '#' }))} /></div>
    </div>
    <Signup />
  </>;
}
window.Home = Home;
