# AI & Economy research database

Daily-updated collection of academic papers on the impact of AI on the
**economy, productivity, and policy**, seeded from the universities and
researchers who signed [wemustactnow.ai](https://wemustactnow.ai)
(see [`seeds.json`](seeds.json)).

**370 papers** · sources: arxiv (145), manual (2), nber (14), openalex (209) · 20 by tracked authors

| Theme | Papers |
|---|---|
| Productivity & Firms | 104 |
| Labor & Work | 120 |
| Growth & Macro | 32 |
| Policy & Governance | 83 |
| Inequality & Society | 13 |
| Other | 18 |

## Recent digests

- [2026-07-17](digests/2026-07-17.md)
- [2026-07-16](digests/2026-07-16.md)

## Top papers by tracked authors

#### [The Effects of Generative AI on High Skilled Work: Evidence from Three Field Experiments with Software Developers](https://doi.org/10.2139/ssrn.4945566)
**Zheyuan Cui**, **Mert Demirer**, **Sonia Jaffe**, **Leon Musolff**, **Sida Peng**, **Tobias Salz** · *SSRN Electronic Journal* · 2024-01-01 · 🏛 Massachusetts Institute Of Technology, Princeton University, University Of Pennsylvania

#### [GPTs are GPTs: An Early Look at the Labor Market Impact Potential of Large Language Models](http://arxiv.org/abs/2303.10130)
**Tyna Eloundou**, **Sam Manning**, **Pamela Mishkin**, Daniel L. Rock · *arXiv (Cornell University)* · 2023-03-17

#### [Navigating the Jagged Technological Frontier: Field Experimental Evidence of the Effects of AI on Knowledge Worker Productivity and Quality](https://doi.org/10.2139/ssrn.4573321)
Fabrizio Dell’Acqua, **Edward McFowland**, **Ethan Mollick**, Hila Lifshitz‐Assaf, Katherine C. Kellogg, Saran Rajendran, et al. · *SSRN Electronic Journal* · 2023-01-01 · 🏛 Harvard University, Massachusetts Institute Of Technology, University Of Pennsylvania

#### [Generative AI at Work](https://doi.org/10.1093/qje/qjae044)
**Erik Brynjolfsson**, **Danielle Li**, **Lindsey Raymond** · *The Quarterly Journal of Economics* · 2025-02-04 · 🏛 Massachusetts Institute Of Technology, Stanford, Stanford University

#### [The Impact of AI on Developer Productivity: Evidence from GitHub Copilot](http://arxiv.org/abs/2302.06590)
**Sida Peng**, **Eirini Kalliamvakou**, **Peter Cihon**, **Mert Demirer** · *arXiv (Cornell University)* · 2023-02-13

#### [The Productivity J-Curve: How Intangibles Complement General Purpose Technologies](https://doi.org/10.1257/mac.20180386)
**Erik Brynjolfsson**, **Daniel Rock**, **Chad Syverson** · *American Economic Journal Macroeconomics* · 2020-12-30 · 🏛 Stanford, Stanford University, University Of Chicago

#### [Experimental evidence on the productivity effects of generative artificial intelligence](https://doi.org/10.1126/science.adh2586)
**Shakked Noy**, **Whitney Zhang** · *Science* · 2023-07-13 · 🏛 Massachusetts Institute Of Technology

#### [The simple macroeconomics of AI](https://doi.org/10.1093/epolic/eiae042)
Daron Acemoğlu · *Economic Policy* · 2024-08-06 · 🏛 Massachusetts Institute Of Technology

#### [The Jagged Global Economy: Frontier AI Unevenly Exposes National Economies](https://arxiv.org/abs/2607.05404)
Arul Murugan, Tomás Aguirre, **Abhishek Nagaraj**, Rishi Bommasani · *arXiv (Cornell University)* · 2026-06-08 · 🏛 University Of California

> The authors build a national AI exposure metric spanning 141 countries by combining occupation-level exposure scores with international employment data, finding high-income countries far more exposed than low-income ones (Europe/Central Asia 50% more exposed than Sub-Saharan Africa) and women more exposed than men in 91% of countries due to concentration in white-collar and sales work. They also introduce an indirect-exposure channel via remittances — Tajikistan's below-average direct exposure becomes above-average once its 37%-of-GDP dependence on Russian remittances is accounted for. This matters because it shows AI labor-market policy calibrated to US/European evidence will misfire elsewhere, and it validates the metric against Anthropic, Microsoft, and OpenAI adoption data.

#### [AI Adoption in S&P 500 Firms](https://arxiv.org/abs/2607.08920v1)
Yang Yu, Martin Fleming, Lucy Hampton, Christophe Combemale, **Neil Thompson** · *arXiv* · 2026-07-09

> Using SEC 10-K filings — where misleading statements are legally prohibited — as a hype-resistant measure, the authors find 11% of S&P 500 firms had AI deeply integrated into business processes in 2025 (plus 10% using it in production/delivery), up more than fourfold from 5% in 2022, with tech firms accounting for two-thirds of deep adoption. Profitability follows a J-curve across adoption stages, but capex and productivity show no differences, feeding directly into the Solow-paradox debate: even among bellwether firms, deep AI integration has yet to show up in measured productivity.

## How it works

See [PLAN.md](PLAN.md). Pipeline: `scripts/collect.py` pulls from
OpenAlex, arXiv, and NBER daily; an AI agent summarizes the top new
papers; `scripts/digest.py` writes the daily digest and this index.
The database lives in [`data/papers.jsonl`](data/papers.jsonl)
(append-only, deduped by DOI/title).
