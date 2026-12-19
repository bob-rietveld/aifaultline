import React from 'react';
export function Button({ variant = 'secondary', disabled, children, style, ...rest }) {
  const [h, setH] = React.useState(false);
  const on = h && !disabled;
  const v = variant === 'primary'
    ? { border: '1px solid transparent', background: on ? 'var(--accent-hover)' : 'var(--accent)', color: 'var(--on-accent)' }
    : { border: '1px solid ' + (on ? 'var(--accent)' : 'var(--border-ghost)'), background: 'transparent', color: 'var(--accent)' };
  return <button disabled={disabled} onMouseEnter={() => setH(true)} onMouseLeave={() => setH(false)}
    style={{ font: 'inherit', fontSize: 'var(--fs-14)', fontWeight: 'var(--fw-regular)', height: 'var(--control-h)', padding: '0 16px', borderRadius: 'var(--radius-sm)', cursor: disabled ? 'not-allowed' : 'pointer', opacity: disabled ? 0.5 : 1, whiteSpace: 'nowrap', ...v, ...style }} {...rest}>{children}</button>;
}
