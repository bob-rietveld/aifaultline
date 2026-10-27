import React from 'react';
export function Select({ options = [], label, style, ...rest }) {
  const sel = <select aria-label={label} style={{ font: 'inherit', fontSize: 'var(--fs-14)', color: 'var(--ink-1)', background: 'var(--surface-1)', border: '1px solid var(--border-control)', borderRadius: 'var(--radius-sm)', height: 'var(--control-h)', padding: '0 8px', ...style }} {...rest}>
    {options.map(o => typeof o === 'string' ? <option key={o} value={o}>{o}</option> : <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>;
  return sel;
}
