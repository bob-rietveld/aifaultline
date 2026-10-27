import React from 'react';
export function AuthorCard({ name, role, href = '#', children, style }) {
  const [h, setH] = React.useState(false);
  return <a href={href} onMouseEnter={() => setH(true)} onMouseLeave={() => setH(false)}
    style={{ display: 'grid', gap: 'var(--sp-4)', alignContent: 'start', background: 'var(--surface-1)', border: '1px solid ' + (h ? 'var(--accent)' : 'var(--border)'), borderRadius: 'var(--radius-md)', padding: 'var(--sp-16)', color: 'var(--ink-1)', textDecoration: 'none', ...style }}>
    <div style={{ fontWeight: 'var(--fw-bold)', fontSize: 'var(--fs-16)', color: h ? 'var(--accent)' : 'var(--ink-1)' }}>{name}</div>
    {role && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)' }}>{role}</div>}
    {children && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-3)', display: 'flex', gap: 'var(--sp-8)', flexWrap: 'wrap', alignItems: 'center', marginTop: 'var(--sp-4)' }}>{children}</div>}
  </a>;
}
export function AuthorGrid({ children, style }) {
  return <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(260px, 100%), 1fr))', gap: 'var(--sp-12)', margin: 'var(--sp-8) 0 var(--sp-16)', ...style }}>{children}</div>;
}
