import React from 'react';
export function Tile({ label, value, context, style }) {
  return <div style={{ borderTop: '1px solid var(--grid)', padding: 'var(--sp-12) 0 0', ...style }}>
    <div style={{ fontSize: 'var(--fs-48)', fontWeight: 'var(--fw-light)', letterSpacing: 'var(--tracking-display)', lineHeight: 'var(--lh-tight)', fontVariantNumeric: 'tabular-nums' }}>{value}</div>
    <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-8)' }}>{label}</div>
    {context && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-3)' }}>{context}</div>}
  </div>;
}
export function TileRow({ children, style }) {
  return <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 'var(--sp-24)', margin: 'var(--sp-24) 0', ...style }}>{children}</div>;
}
