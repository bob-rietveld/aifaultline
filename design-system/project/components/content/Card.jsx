import React from 'react';
export function Card({ title, description, meta, href = '#', onClick, children, style }) {
  const [h, setH] = React.useState(false);
  return <a href={href} onClick={onClick} onMouseEnter={() => setH(true)} onMouseLeave={() => setH(false)}
    style={{ display: 'flex', flexDirection: 'column', gap: 'var(--sp-8)', background: 'var(--surface-1)', border: '1px solid ' + (h ? 'var(--accent)' : 'var(--border)'), borderRadius: 'var(--radius-md)', padding: 'var(--sp-24)', color: 'inherit', textDecoration: 'none', ...style }}>
    <div style={{ fontWeight: 'var(--fw-bold)', fontSize: 'var(--fs-16)', lineHeight: 'var(--lh-heading)', color: h ? 'var(--accent)' : 'var(--ink-1)', textWrap: 'balance' }}>{title}</div>
    {description && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', textWrap: 'pretty' }}>{description}</div>}
    {(children || meta) && <div style={{ marginTop: 'auto', paddingTop: 'var(--sp-8)', display: 'grid', gap: 'var(--sp-8)' }}>
      {children}{meta && <div style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-3)' }}>{meta}</div>}
    </div>}
  </a>;
}
export function CardGrid({ children, min = 280, style }) {
  return <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(min(${min}px, 100%), 1fr))`, gap: 'var(--sp-16)', margin: 'var(--sp-16) 0', ...style }}>{children}</div>;
}
