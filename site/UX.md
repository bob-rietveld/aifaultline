# Shared reading interface

The production generator keeps the public routes and follows the site's design system (tokens in `BASE_CSS`; see the design-system note in `CLAUDE.md`): `ux.css` uses only those tokens and the six type sizes, ghost buttons for secondary actions, ruled sections for charts and lists, and no arrows or shadows. `ux.py` builds source-backed charts and homepage sections. `ux.js` provides homepage search, native dialog reading panels, persistent directory filters, and accessible control labels. Nothing is folded away: no `<details>`, long lists are paged (`LIST_JS` in `build.py`), search shows every result. `ux.css` defines the shared responsive layout.

Pages carry no content payload. Search and the reading panels fetch the published records from the Convex API (`/api/search`, `/api/papers/<id>`, `/api/authors/<id>`, `/api/claims/<id>`; the backend URL is the `data-api` attribute on `#ux-data`, from `CONVEX_SITE_URL` at build time). Those endpoints carry only published records without scores. Calls are marked `src=site` so they count as visitor activity. Without a backend the hero search is hidden and every link stays a plain link to its page.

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
