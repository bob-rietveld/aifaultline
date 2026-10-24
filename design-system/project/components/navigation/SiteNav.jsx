import React from 'react';
const ITEMS = [['debate', 'The debate'], ['research', 'Research'], ['authors', 'Authors'], ['news', 'News'], ['about', 'About']];
export function SiteNav({ active, items = ITEMS, onNavigate, search = true, onToggleTheme, theme = 'light', brand = 'AI & the Economy', style }) {
  const go = k => e => { if (onNavigate) { e.preventDefault(); onNavigate(k); } };
  return <nav aria-label="Main" style={{ borderBottom: '1px solid var(--grid)', background: 'var(--page)', position: 'sticky', top: 0, zIndex: 10, ...style }}>
    <div style={{ maxWidth: 'var(--wrap-max)', margin: '0 auto', padding: '0 var(--wrap-gutter)', display: 'flex', alignItems: 'center', gap: 'var(--sp-24)', flexWrap: 'wrap', minHeight: 72 }}>
      <a href="#" onClick={go('home')} style={{ fontWeight: 'var(--fw-bold)', color: 'var(--ink-1)', fontSize: 'var(--fs-16)', textDecoration: 'none', whiteSpace: 'nowrap' }}>✊ {brand}</a>
      <div style={{ display: 'flex', gap: 'var(--sp-24)', flexWrap: 'wrap', alignSelf: 'stretch' }}>
        {items.map(([k, label]) => { const on = k === active; return <a key={k} href="#" onClick={go(k)} aria-current={on ? 'page' : undefined}
          style={{ display: 'flex', alignItems: 'center', color: on ? 'var(--accent)' : 'var(--ink-1)', fontWeight: 'var(--fw-regular)', fontSize: 'var(--fs-14)', textDecoration: 'none', boxShadow: on ? 'inset 0 -2px 0 var(--accent)' : 'none', whiteSpace: 'nowrap' }}>{label}</a>; })}
      </div>
      <div style={{ display: 'flex', gap: 'var(--sp-8)', marginLeft: 'auto', alignItems: 'center' }}>
        {search && <input type="search" placeholder="Search papers, news, authors" aria-label="Search the guide"
          style={{ font: 'inherit', fontSize: 'var(--fs-14)', color: 'var(--ink-1)', background: 'var(--surface-1)', border: '1px solid var(--border-control)', borderRadius: 'var(--radius-sm)', height: 36, padding: '0 12px', width: '15em' }} />}
        <button onClick={onToggleTheme} aria-label="Toggle dark mode" style={{ font: 'inherit', cursor: 'pointer', border: '1px solid var(--border-ghost)', background: 'transparent', color: 'var(--accent)', borderRadius: 'var(--radius-sm)', height: 36, padding: '0 12px', fontSize: 'var(--fs-14)', whiteSpace: 'nowrap' }}>{theme === 'dark' ? 'Light' : 'Dark'}</button>
      </div>
    </div>
  </nav>;
}
