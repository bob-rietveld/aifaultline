import React from 'react';
export function StanceBar({ agree = 0, mixed = 0, disagree = 0, total, legend = true, style }) {
  const coded = agree + mixed + disagree;
  const segs = [['agree', agree, 'var(--agree)', 'agree'], ['mixed', mixed, 'var(--mixed)', "it's complicated"], ['disagree', disagree, 'var(--disagree)', 'disagree']];
  return <div style={{ display: 'grid', gap: 'var(--sp-8)', minWidth: 180, ...style }}>
    <div role="img" aria-label={`${agree} agree, ${mixed} it's complicated, ${disagree} disagree`} style={{ display: 'flex', height: 8, gap: 2 }}>
      {segs.map(([k, n, c]) => n > 0 && <div key={k} style={{ flex: n, background: c, borderRadius: 1 }}></div>)}
    </div>
    {legend && <div style={{ display: 'flex', columnGap: 'var(--sp-12)', rowGap: 0, flexWrap: 'wrap', fontSize: 'var(--fs-14)', lineHeight: 1.5, color: 'var(--ink-2)', fontVariantNumeric: 'tabular-nums' }}>
      {segs.map(([k, n, c, l]) => <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 8, height: 8, background: c, borderRadius: 1 }}></span><strong style={{ color: 'var(--ink-1)', fontWeight: 'var(--fw-bold)' }}>{n}</strong> {l}</span>)}
      {total != null && <span style={{ color: 'var(--ink-3)' }}>of {coded} coded</span>}
    </div>}
  </div>;
}
