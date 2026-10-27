import React from 'react';
const LABELS = { agree: 'agrees', lean_agree: 'leans agree', mixed: "it's complicated", lean_disagree: 'leans disagree', disagree: 'disagrees', unknown: 'unknown' };
const COLOR = { agree: 'var(--agree)', lean_agree: 'var(--agree)', mixed: 'var(--mixed)', lean_disagree: 'var(--disagree)', disagree: 'var(--disagree)' };
export function StanceBadge({ stance = 'unknown', children, style }) {
  const c = COLOR[stance];
  const lean = stance.startsWith('lean_');
  const v = !c ? { border: '1px dashed var(--unknown)', color: 'var(--ink-2)' }
    : lean ? { border: '1px solid ' + c, color: c }
    : { border: '1px solid ' + c, background: c, color: stance === 'mixed' ? 'var(--on-mixed)' : 'var(--on-stance)' };
  return <span style={{ display: 'inline-flex', alignItems: 'center', fontSize: 'var(--fs-12)', fontWeight: 'var(--fw-bold)', lineHeight: '20px', padding: '0 8px', borderRadius: 'var(--radius-pill)', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums', ...v, ...style }}>{children ?? LABELS[stance]}</span>;
}
