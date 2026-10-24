import React from 'react';
export function Checkbox({ label, checked, onChange, style }) {
  return <label style={{ fontSize: 'var(--fs-14)', color: 'var(--ink-1)', display: 'inline-flex', alignItems: 'center', gap: 8, minHeight: 'var(--control-h)', cursor: 'pointer', ...style }}>
    <input type="checkbox" checked={checked} onChange={onChange} style={{ accentColor: 'var(--accent)', width: 18, height: 18, margin: 0 }} />{label}
  </label>;
}
