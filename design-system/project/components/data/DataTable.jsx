import React from 'react';
export function DataTable({ columns = [], rows = [], caption, style }) {
  const th = { textAlign: 'left', fontSize: 'var(--fs-12)', color: 'var(--ink-3)', textTransform: 'uppercase', letterSpacing: 'var(--tracking-label)', fontWeight: 'var(--fw-bold)', padding: 'var(--sp-8) var(--sp-16) var(--sp-8) 0', borderBottom: '1px solid var(--grid)', whiteSpace: 'nowrap' };
  const td = { padding: 'var(--sp-12) var(--sp-16) var(--sp-12) 0', borderBottom: '1px solid var(--grid)', verticalAlign: 'top' };
  return <div style={{ overflowX: 'auto', ...style }}><table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-14)' }}>
    <thead><tr>{columns.map(c => <th key={c.key} style={{ ...th, ...(c.numeric ? { textAlign: 'right', paddingRight: 0 } : null) }}>{c.label}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{columns.map(c => <td key={c.key} style={{ ...td, ...(c.nowrap ? { whiteSpace: 'nowrap' } : null), ...(c.muted ? { color: 'var(--ink-3)' } : null), ...(c.numeric ? { textAlign: 'right', paddingRight: 0, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' } : null), ...(c.width ? { width: c.width } : null) }}>{r[c.key]}</td>)}</tr>)}</tbody>
  </table>{caption && <p style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-2)', margin: 'var(--sp-12) 0 0', maxWidth: 'var(--measure)' }}>{caption}</p>}</div>;
}
