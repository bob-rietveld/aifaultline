import React from 'react';
export function TextInput({ size = 'control', type = 'search', label, style, ...rest }) {
  const big = size === 'large';
  const input = <input type={type} aria-label={rest['aria-label'] || label || rest.placeholder}
    style={{ font: 'inherit', fontSize: big ? 'var(--fs-16)' : 'var(--fs-14)', color: 'var(--ink-1)', background: 'var(--surface-1)', border: '1px solid var(--border-control)', borderRadius: 'var(--radius-sm)', height: big ? 48 : 'var(--control-h)', padding: '0 12px', width: size === 'nav' ? '16em' : '100%', minWidth: 0, ...style }} {...rest} />;
  if (!label) return input;
  return <label style={{ display: 'grid', gap: 4, fontSize: 'var(--fs-14)', color: 'var(--ink-2)', flex: '1 1 240px' }}>{label}{input}</label>;
}
