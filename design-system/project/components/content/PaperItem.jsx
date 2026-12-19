import React from 'react';
import { Badge } from '../labels/Badge.jsx';
export function PaperItem({ title, href, signatory, authors = [], venue, date, theme, source, peerReviewed = true, citations, overviewHref, summary, children, style }) {
  const meta = [authors.length ? authors.map(a => a.name || a).join(', ') : null, venue, date].filter(Boolean).join(' · ');
  return <article style={{ padding: 'var(--sp-16) 0', borderBottom: '1px solid var(--grid)', ...style }}>
    <h3 style={{ fontWeight: 'var(--fw-bold)', fontSize: 'var(--fs-16)', lineHeight: 'var(--lh-heading)', margin: 0, maxWidth: 'var(--measure)' }}>{href ? <a href={href} style={{ color: 'var(--ink-1)', textDecorationColor: 'var(--grid)' }}>{title}</a> : title}</h3>
    {meta && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-4)', maxWidth: 'var(--measure)' }}>{meta}</div>}
    {(theme || source || signatory || !peerReviewed || citations || overviewHref) && <div style={{ display: 'flex', gap: 'var(--sp-8)', flexWrap: 'wrap', alignItems: 'center', marginTop: 'var(--sp-8)', fontSize: 'var(--fs-14)' }}>
      {theme && <Badge>{theme}</Badge>}{source && <Badge variant="gray">{source}</Badge>}
      {signatory && <Badge variant="gray">signatory author</Badge>}
      {!peerReviewed && <Badge variant="gray">not peer reviewed</Badge>}
      {citations ? <span style={{ color: 'var(--ink-3)' }}>{citations} citation{citations === 1 ? '' : 's'}</span> : null}
      {overviewHref && <a href={overviewHref}>3-minute overview</a>}
    </div>}
    {summary && <details style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-8)', maxWidth: 'var(--measure)' }}><summary style={{ color: 'var(--ink-2)' }}>Summary</summary><p style={{ margin: 'var(--sp-8) 0 0' }}>{summary}</p></details>}
    {children}
  </article>;
}
