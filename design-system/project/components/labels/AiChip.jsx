import React from 'react';
export function AiChip({ href = '#', children = 'AI-written', style }) {
  return <a href={href} title="Written by an AI agent, evidence-cited. See about & methods."
    style={{ display: 'inline-flex', alignItems: 'center', fontSize: 'var(--fs-12)', lineHeight: '20px', padding: '0 8px', borderRadius: 'var(--radius-pill)', border: '1px dashed var(--border-control)', color: 'var(--ink-2)', whiteSpace: 'nowrap', textDecoration: 'none', verticalAlign: 'baseline', ...style }}>{children}</a>;
}
