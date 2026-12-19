import React from 'react';
export function Tabs({ tabs = [], active, onChange, style }) {
  return <div role="tablist" style={{ display: 'flex', gap: 'var(--sp-24)', borderBottom: '1px solid var(--grid)', margin: '0 0 var(--sp-24)', ...style }}>
    {tabs.map(t => { const on = t.id === active; return <button key={t.id} role="tab" aria-selected={on} onClick={() => onChange && onChange(t.id)}
      style={{ font: 'inherit', background: 'none', border: 0, cursor: 'pointer', height: 44, padding: 0, fontSize: 'var(--fs-16)', color: on ? 'var(--accent)' : 'var(--ink-2)', fontWeight: 'var(--fw-regular)', boxShadow: on ? 'inset 0 -2px 0 var(--accent)' : 'none' }}>{t.label}</button>; })}
  </div>;
}
