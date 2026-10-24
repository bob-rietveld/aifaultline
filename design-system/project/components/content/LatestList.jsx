import React from 'react';
export function LatestList({ items = [], style }) {
  if (!items.length) return <p style={{ color: 'var(--ink-2)', fontSize: 'var(--fs-14)' }}>Nothing new yet.</p>;
  return <ul style={{ listStyle: 'none', padding: 0, margin: 0, borderTop: '1px solid var(--grid)', ...style }}>
    {items.map((it, i) => <li key={i} style={{ padding: 'var(--sp-12) 0', borderBottom: '1px solid var(--grid)' }}>
      <div style={{ lineHeight: 'var(--lh-heading)' }}>{it.href ? <a href={it.href} style={{ color: 'var(--ink-1)', textDecorationColor: 'var(--grid)' }}>{it.title}</a> : it.title}</div>
      {it.meta && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-3)', marginTop: 'var(--sp-4)' }}>{it.meta}</div>}
    </li>)}
  </ul>;
}
