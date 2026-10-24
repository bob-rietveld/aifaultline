import React from 'react';
export function PageHeader({ title, sub, back, style }) {
  return <header style={{ margin: 'var(--sp-48) 0 var(--sp-32)', ...style }}>
    {back && <div style={{ fontSize: 'var(--fs-14)', marginBottom: 'var(--sp-12)' }}>{back}</div>}
    <h1 style={{ fontSize: 'var(--fs-32)', fontWeight: 'var(--fw-light)', letterSpacing: 'var(--tracking-h1)', margin: 0, lineHeight: 'var(--lh-heading)', maxWidth: '24em', textWrap: 'balance' }}>{title}</h1>
    {sub && <p style={{ color: 'var(--ink-2)', margin: 'var(--sp-12) 0 0', fontSize: 'var(--fs-16)', maxWidth: 'var(--measure)', textWrap: 'pretty' }}>{sub}</p>}
  </header>;
}
export function SectionHeading({ children, aside, style }) {
  return <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 'var(--sp-16)', flexWrap: 'wrap', margin: 'var(--sp-64) 0 var(--sp-16)', ...style }}>
    <h2 style={{ fontSize: 'var(--fs-22)', fontWeight: 'var(--fw-light)', letterSpacing: 'var(--tracking-h2)', margin: 0, lineHeight: 'var(--lh-heading)' }}>{children}</h2>
    {aside && <div style={{ fontSize: 'var(--fs-14)' }}>{aside}</div>}
  </div>;
}
