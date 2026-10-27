import React from 'react';
export function Note({ children, style }) {
  return <aside style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', background: 'var(--band)', border: '1px solid var(--border)', borderRadius: 'var(--radius-md)', padding: 'var(--sp-16)', margin: 'var(--sp-16) 0', maxWidth: 'var(--measure)', ...style }}>{children}</aside>;
}
export function Blockquote({ children, style }) {
  return <blockquote style={{ margin: 'var(--sp-16) 0', padding: '0 0 0 var(--sp-16)', borderLeft: '2px solid var(--accent)', color: 'var(--ink-1)', fontSize: 'var(--fs-16)', maxWidth: 'var(--measure)', ...style }}>{children}</blockquote>;
}
