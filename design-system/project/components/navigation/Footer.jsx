import React from 'react';
export function Footer({ children, style }) {
  return <footer style={{ margin: 'var(--sp-96) 0 var(--sp-48)', paddingTop: 'var(--sp-24)', borderTop: '1px solid var(--grid)', fontSize: 'var(--fs-14)', color: 'var(--ink-2)', maxWidth: 'var(--measure)', ...style }}>
    {children ?? <>An unofficial field guide to the debate around the <a href="https://wemustactnow.ai">wemustactnow.ai</a> open letter. Data is updated daily by an automated pipeline. Editorial content is AI-written, evidence-cited and labeled. <a href="#">About and methods</a> · <a href="https://github.com/bob-rietveld/wemustactnow">Source and data on GitHub</a></>}
  </footer>;
}
