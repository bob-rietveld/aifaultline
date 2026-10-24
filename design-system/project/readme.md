# AI & the Economy — design system

_Palette and surface language: Stripe (via styles.refero.design). Content, components and readability rules: this project._

Design system for **"AI & the Economy — a field guide"**, an unofficial, neutral, evidence-cited learning site about the debate around the **wemustactnow.ai** open letter ("We Must Act Now: A Statement on AI's Transformation of the Economy"). The site maps five debate claims (productivity, jobs, inequality, regulation, pace), a research-paper database, a researcher co-authorship network with coded stances, a news feed and a weekly briefing. Everything is generated daily by data pipelines and published as a static site.

**Goal of this system: maximum usefulness and readability.** The source is already a plain, document-first UI: one system font, one accent, no decoration. Keep it that way.

## Sources
- Repo: https://github.com/bob-rietveld/wemustactnow (branch `main`, commit tree `de7875dd79c9`). All CSS lives in `site/build.py` (`BASE_CSS`, `AUTHORS_CSS`, `NETWORK_CSS`). The comment there says it shares its tokens with `report/index.html`.
- Live site: https://wemustactnow.onrender.com/index.html (also https://bob-rietveld.github.io/wemustactnow/)
- Sample copy: `content/letter.md`, `news/digests/2026-10-19.md`, `research/digests/2026-10-19.md`, `research/paper/evidence_table.csv`

## Index
- `styles.css`: entry point (imports only)
- `tokens/colors.css`: ink/surface/accent/stance palette, light + dark, semantic aliases
- `tokens/typography.css`: font stack, exact size scale, weights
- `tokens/spacing.css`: spacing, radii, layout width
- `tokens/base.css`: body / link / heading defaults
- `guidelines/`: foundation specimen cards (Colors, Type, Spacing, Brand)
- `components/`
  - `labels/`: Badge, StanceBadge, AiChip
  - `forms/`: Button, TextInput, Select, Checkbox, FilterBar, Signup
  - `content/`: Card + CardGrid, Tile + TileRow, KeyFact + KeyFacts, PaperItem, AuthorCard + AuthorGrid, PathStep, LatestList, Note + Blockquote, PageHeader + SectionHeading
  - `data/`: DataTable, StanceBar (new: stacked distribution bar with a labeled legend)
  - `navigation/`: SiteNav, Tabs, Footer
- `ui_kits/site/`: click-through website (Home, The debate, Claim page, Research, Authors)
- `SKILL.md`: Agent Skill entry point

Every component maps to a CSS class in `build.py` (`.card`, `.tile`, `.keyfact`, `.paper`, `.au-card`, `.path-step`, `ul.latest`, `.venue-note`, `.md blockquote`, `.controls`, `.count-line`, `table.db`, `.badge`, `.stance-badge`, `.ai-chip`, `.btn`, `.signup`, `.site-nav`, `.au-tabs`, `footer`).
**Intentional additions:** `PageHeader`/`SectionHeading` (wrap the global `h1` + `.sub` and `h2` rules) and `FilterBar` (wraps `.controls` + `.count-line`). All three exist so pages can be built from components alone.

---

## CONTENT FUNDAMENTALS
- **Voice:** neutral, plain, explanatory. A reference librarian, not an advocate. The site is "neutral on the debate itself — opinionated only about curation." It never says who is right.
- **Questions as headings.** Claims are framed as plain questions: "Will AI destroy more jobs than it creates?", "How fast will the impact arrive?". The h1 on the home page is a question: "What is AI actually doing to the economy?"
- **Sentence case** everywhere: headings, buttons, nav ("The debate", "Show more", "Get the weekly briefing"). Uppercase only for 12px table headers, done with CSS. Sort options read as plain phrases: "Newest first", "Most cited".
- **Person:** "we/our" for the site's own data ("in our network"), "you" only in direct instructions ("Confirm by email; unsubscribe in one click."). No "I".
- **Precision about evidence.** Copy states what is and isn't known: "Uncoded means no documented evidence has been reviewed yet — not agreement, and not neutrality." "This site never infers a person's position from their signature alone." Counts always carry a denominator: "26 of 212", "50 shown of 212 matching (309 total)".
- **Provenance is always labeled.** AI-authored text carries the `AI-written` chip or a sentence like "Claim summaries are AI-written and evidence-cited." The footer repeats it on every page.
- **Lede = 1–3 sentences** under each h1, in ink-2. Card descriptions = one answer sentence.
- **Links say where they go:** "All 309 papers", "3-minute overview". Back links sit above the title as a breadcrumb ("The debate"). Arrows are not needed now that links are underlined.
- **Meta lines** join with middots: "arXiv · 2026", "cnn · 2026-10-19". Dates are ISO (YYYY-MM-DD).
- **Stance vocabulary is fixed:** agrees · leans agree · it's complicated · leans disagree · disagrees · unknown.
- **Emoji:** only ✊ in the wordmark. The source used ⭐ (signatory paper), 🏛 (institution) and ◐ (theme), and revision 2 replaces them with words: a "signatory author" badge, plain text and a "Dark"/"Light" button.
- Em dashes are used freely in source copy; keep them where quoting, but prefer shorter sentences in new copy for readability.

## DESIGN PRINCIPLES (Dieter Rams, applied)
Revision 2 reworked the source styling against Rams' principles, with readability and usefulness first.
- **Useful:** every element answers a reader question. Home cards show the stance distribution, not just a count. Counts always carry a denominator ("12 of 309 papers match").
- **Understandable:** links are underlined. Stance is always labeled in words, never colour alone. Inputs and buttons have visible 3:1 edges and look like controls.
- **Unobtrusive:** no shadows, gradients, motion or decorative emoji. Lists are ruled rows, not boxes. Cards are kept for destinations only.
- **Honest:** AI-written text is labeled. "Unknown" is drawn as a dashed outline, so it never looks like a position.
- **Thorough:** every text colour passes WCAG AA. Focus is always visible. Controls are 40px tall.
- **As little design as possible:** six type sizes, one accent, one 4px radius, Frost hairlines.

## VISUAL FOUNDATIONS
Revision 3 adopts the **Stripe palette and surface language** (reference: Refero "Stripe design system"), applied to this site's content and readability rules.
- **Overall vibe:** an indigo-ink ledger. White canvas, Midnight Ink type, Frost hairlines, and one Indigo accent that appears only where something can be acted on.
- **Colour (light):** page and cards #ffffff. Band #f8fafd (Mist) for the signup box and notes. `--ink-1` #061b31 Midnight Ink (17.4:1), `--ink-2` #50617a Steel (6.3:1), `--ink-3` #64748d Slate (4.8:1, one-line labels only). `--grid`/`--border` #e5edf5 Frost. `--accent` #533afd Indigo (6.2:1), `--accent-hover` #4330e0, `--accent-soft` #e8e9ff Periwinkle (tag pills), `--border-ghost` #b9b9f9 Lavender (ghost buttons, link underlines). `--border-control` #8792a2 for inputs (3:1).
- **Never used for text:** Smoke #839bc8 and Indigo Hover #7389ff fail AA.
- **Stance scale (data only):** agree #0570de, mixed #c97f00 (navy text on badges), disagree #df1b41. This is the one deliberate exception to Stripe's single-accent rule, because the debate data needs three distinguishable categories. They appear only in StanceBar and StanceBadge.
- **Dark:** page #061b31, surface #0b2440, hairlines #1d3a5c, accent #9a8cff.
- **Type:** `system-ui` stands in for Stripe's licensed sohne-var. Headings and stats are **light (300)**, and tracking tightens with size: h1 32px at -0.02em, h2 22px at -0.01em, stats 48px at -0.025em. Body is 16/1.6 at 400, with prose capped at 68ch. Tabular figures are on everywhere. *Readability exception:* titles at 16px and below (cards, papers, author names) stay at 600 so lists remain scannable.
- **Shape:** 4px radius on cards, inputs and buttons; pill only for tags and badges.
- **Surfaces:** no shadows. Depth comes from tint (white → Mist → Periwinkle) and 1px Frost hairlines. Cards are white with a Frost hairline and act as destinations. Lists are ruled rows.
- **Buttons:** primary is an Indigo fill with white text, 400 weight, 40px high, and darkens on hover. Secondary is a ghost button: transparent, Indigo text, Lavender border that turns Indigo on hover.
- **Navigation:** white, sticky, 72px high, with a Frost bottom rule. The active item is Indigo with a 2px Indigo underline.
- **Links:** Indigo with a Lavender underline that goes full Indigo on hover.
- **Spacing:** 4px grid with a 96px step added. Sections sit 64px apart and the footer has 96px above it.
- **Focus:** a 2px Indigo outline with 2px offset. **Disabled:** 50% opacity.
- **No** gradients, blur, imagery or animation.

## ICONOGRAPHY
- **No icon set, icon font or SVG sprite.** The interface uses words. The only glyphs are ✊ in the wordmark and the middot (·) as the meta separator.
- **No logo file exists.** The wordmark is "✊ AI & the Economy" in system-ui at 600 weight. Don't draw a logo.
- If a design genuinely needs pictograms, prefer words. If icons are unavoidable, use a thin-stroke CDN set (e.g. Lucide) at text size in ink-2. That would be a new addition, so flag it.
