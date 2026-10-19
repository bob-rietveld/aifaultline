# Shared reading interface

The production generator keeps the public routes and follows the site's design system (tokens in `BASE_CSS`; see the design-system note in `CLAUDE.md`): `ux.css` uses only those tokens and the six type sizes, ghost buttons for secondary actions, ruled sections for charts and lists, and no arrows or shadows. `ux.py` builds an explicitly whitelisted public collection after publication gates, source-backed charts, and homepage sections. `ux.js` provides local homepage search, native dialog reading panels, debate selection, persistent directory filters, and accessible control labels. `ux.css` defines the shared responsive layout.

The compressed inline collection contains published papers/news and documented researcher positions; it excludes internal assessment scores. Native `DecompressionStream` support is required for enhanced local search and previews. Regular page links and configured backend search remain available without these enhancements. Payload compression keeps full abstracts available without a third-party client dependency.

Position charts distinguish missing evidence from neutrality. Experimental time reductions and economy-wide projections are separate, with units, sources, horizons, and coverage shown. Forecast ranges are scenarios, not confidence intervals.

Render runs `wrap_paper.py` after Quarto so the manuscript retains the shared navigation and reading tools. The wrapper validates the manuscript and keeps embedded figures and bibliography. GitHub Pages configuration is unchanged.

## Validation

```sh
python3 site/build.py
quarto render research/paper/paper.qmd --to html
python3 site/wrap_paper.py
python3 -m unittest discover -s site/tests -v
node --check site/ux.js
```

Set `CONVEX_SITE_URL` when testing the configured backend search/signup. Run the commands above directly for local validation; `render_build.sh` may deploy the backend when production credentials are present.

Browser checks cover desktop/mobile page families, search and filter persistence, paper-to-author reading, Escape/close focus restoration, debate switching, and mobile network details. Automated tests check the shared shell across generated content pages, local link targets, publication boundaries, position denominators, chart content, and manuscript wrapping.

The current manuscript has existing unresolved Quarto references to `tbl-micro` and `tbl-macro`; wrapping preserves the rendered content and does not repair the manuscript's reference definitions.
