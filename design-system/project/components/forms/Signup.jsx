import React from 'react';
import { Button } from './Button.jsx';
import { TextInput } from './TextInput.jsx';
export function Signup({ heading = 'Get the weekly briefing', description = 'One email a week: the new research, news and coded positions, with a short AI-written overview. Confirm by email; unsubscribe in one click.', onSubmit, message, style }) {
  const [msg, setMsg] = React.useState(message || '');
  const submit = e => { e.preventDefault(); onSubmit ? onSubmit(e) : setMsg('Check your inbox for a confirmation link.'); };
  return <section style={{ margin: 'var(--sp-64) 0 0', padding: 'var(--sp-24)', background: 'var(--band)', border: '1px solid var(--border)', borderRadius: 'var(--radius-md)', ...style }}>
    <h2 style={{ margin: '0 0 var(--sp-8)', fontSize: 'var(--fs-22)', fontWeight: 'var(--fw-light)', letterSpacing: 'var(--tracking-h2)' }}>{heading}</h2>
    <p style={{ fontSize: 'var(--fs-16)', color: 'var(--ink-2)', margin: '0 0 var(--sp-16)', maxWidth: 'var(--measure)' }}>{description}</p>
    <form onSubmit={submit} style={{ display: 'flex', gap: 'var(--sp-8)', flexWrap: 'wrap', alignItems: 'center' }}>
      <TextInput type="email" required placeholder="you@example.org" aria-label="Email address" style={{ flex: '1 1 16em', maxWidth: '24em', width: 'auto' }} />
      <Button variant="primary" type="submit">Subscribe</Button>
      {msg && <span role="status" style={{ color: 'var(--ink-2)', flexBasis: '100%', fontSize: 'var(--fs-14)' }}>{msg}</span>}
    </form>
  </section>;
}
