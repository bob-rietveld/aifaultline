import React from 'react';
export function KeyFact({ value, what, source, style }) {
  return <div style={{ borderTop: '1px solid var(--grid)', padding: 'var(--sp-12) 0 0', ...style }}>
    <div style={{ fontSize: 'var(--fs-32)', fontWeight: 'var(--fw-light)', letterSpacing: 'var(--tracking-h1)', lineHeight: 'var(--lh-tight)', fontVariantNumeric: 'tabular-nums' }}>{value}</div>
    <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-4)', textWrap: 'pretty' }}>{what}</div>
    {source && <div style={{ fontSize: 'var(--fs-12)', color: 'var(--ink-3)', marginTop: 'var(--sp-4)' }}>{source}</div>}
  </div>;
}
export function KeyFacts({ children, style }) {
  return <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 'var(--sp-24)', margin: 'var(--sp-16) 0 var(--sp-24)', ...style }}>{children}</div>;
}
