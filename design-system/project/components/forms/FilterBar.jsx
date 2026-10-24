import React from 'react';
export function FilterBar({ children, count, onReset, style }) {
  return <div style={{ margin: 'var(--sp-24) 0 var(--sp-16)', ...style }}>
    <div style={{ display: 'flex', gap: 'var(--sp-8)', flexWrap: 'wrap', alignItems: 'center' }}>{children}</div>
    {count != null && <div role="status" style={{ display: 'flex', gap: 'var(--sp-12)', alignItems: 'baseline', fontSize: 'var(--fs-14)', color: 'var(--ink-2)', marginTop: 'var(--sp-12)', fontVariantNumeric: 'tabular-nums' }}>
      <span>{count}</span>{onReset && <a href="#" onClick={e => { e.preventDefault(); onReset(); }}>Clear filters</a>}
    </div>}
  </div>;
}
