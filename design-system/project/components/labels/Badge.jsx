import React from 'react';
export function Badge({ variant = 'accent', children, style }) {
  const v = variant === 'gray'
    ? { border: '1px solid var(--border)', color: 'var(--ink-2)' }
    : { border: '1px solid transparent', background: 'var(--accent-soft)', color: 'var(--ink-1)' };
  return <span style={{ display: 'inline-flex', alignItems: 'center', fontSize: 'var(--fs-12)', lineHeight: '20px', padding: '0 8px', borderRadius: 'var(--radius-pill)', whiteSpace: 'nowrap', ...v, ...style }}>{children}</span>;
}
