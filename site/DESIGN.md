# Design notes: lessons from Linear (2026-10-27)

Rev. 6 of the site's design system adapts Linear's principles to this guide.
Bob's Stripe palette and the Rams rules of the 2026-10-24 design brief stay
the base; Linear's look (dark gradients, glow, marketing type) is not copied.
Full write-up: the Claude Doc "What Linear teaches a calm field guide".

| Linear principle | Rule here | Where |
|---|---|---|
| Themes generated from base, accent, contrast in a perceptual space | Every neutral is a step on one OKLCH lightness ladder on the ink's hue; `prefers-contrast: more` widens the ladder. Change a colour in `theme.py`, never in CSS. | `site/theme.py`, `test_theme.py` |
| Neutral, not blue | Dark mode keeps the hue but almost no chroma (#0e1217), off-white text | `theme.py: LADDER["dark"]` |
| Don't compete for attention you haven't earned | Menu links grey, current page ink + tint; links inside prose in ink with a quiet underline; accent for the next step and the one filled button | `BASE_CSS` header and link rules |
| Structure felt, not seen | Hairlines only between rows, inset to the text edges, hidden around a hovered row | `.rows`, `.questions` |
| Type | Two weights, 400 and 510; tracking -0.022em (h1), -0.014em (h2), -0.011em (body) | `BASE_CSS` |
| Numbers | Tabular figures only on meta lines, legends, tables, kbd: never on running text (it widens hyphens) | `BASE_CSS` |
| Motion | Hover appears at 0s, fades out over 0.15s; nothing longer; no animation | `--speed`, `--ease-out` |
| Keyboard-first | `/` or Ctrl/Cmd+K search, `j`/`k` rows, `g` + h/q/r/n/p/a, Esc | `NAV_JS`, About "Keyboard shortcuts" |
| Big targets | Whole rows clickable (stretched title link); 44px taps on mobile | `.rows a.t::after` |
| Consistent headers | back-link, h1, one lead, actions, on every page | page builders |
