import React from 'react';
export function PathStep({ n, title, why, minutes, href, children, style }) {
  return <div style={{ display: 'grid', gridTemplateColumns: '32px 1fr', gap: 'var(--sp-16)', padding: 'var(--sp-16) 0', borderBottom: '1px solid var(--grid)', ...style }}>
    <div style={{ width: 32, height: 32, borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-ghost)', color: 'var(--accent)', fontWeight: 'var(--fw-regular)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-14)', fontVariantNumeric: 'tabular-nums' }}>{n}</div>
    <div style={{ minWidth: 0 }}>
      <div style={{ display: 'flex', gap: 'var(--sp-12)', alignItems: 'baseline', flexWrap: 'wrap' }}>
        <span style={{ fontWeight: 'var(--fw-bold)' }}>{href ? <a href={href}>{title}</a> : title}</span>
        {minutes && <span style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-3)' }}>{minutes} min</span>}
      </div>
      {why && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-4)', maxWidth: 'var(--measure)' }}>{why}</div>}
      {children && <details style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-8)' }}><summary>More</summary>{children}</details>}
    </div>
  </div>;
}
