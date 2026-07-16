# AI & Economy research database

Daily-updated collection of academic papers on the impact of AI on the
**economy, productivity, and policy**, seeded from the universities and
researchers who signed [wemustactnow.ai](https://wemustactnow.ai)
(see [`seeds.json`](seeds.json)).

**360 papers** · sources: arxiv (145), nber (14), openalex (201) · 10 by signatory authors

| Theme | Papers |
|---|---|
| Productivity & Firms | 99 |
| Labor & Work | 116 |
| Growth & Macro | 31 |
| Policy & Governance | 83 |
| Inequality & Society | 13 |
| Other | 18 |

## Recent digests

- [2026-07-16](digests/2026-07-16.md)

## Top papers by signatory authors

#### [The Jagged Global Economy: Frontier AI Unevenly Exposes National Economies](https://arxiv.org/abs/2607.05404)
Arul Murugan, Tomás Aguirre, **Abhishek Nagaraj**, Rishi Bommasani · *arXiv (Cornell University)* · 2026-06-08 · 🏛 University Of California

> The authors build a national AI exposure metric spanning 141 countries by combining occupation-level exposure scores with international employment data, finding high-income countries far more exposed than low-income ones (Europe/Central Asia 50% more exposed than Sub-Saharan Africa) and women more exposed than men in 91% of countries due to concentration in white-collar and sales work. They also introduce an indirect-exposure channel via remittances — Tajikistan's below-average direct exposure becomes above-average once its 37%-of-GDP dependence on Russian remittances is accounted for. This matters because it shows AI labor-market policy calibrated to US/European evidence will misfire elsewhere, and it validates the metric against Anthropic, Microsoft, and OpenAI adoption data.

#### [AI Adoption in S&P 500 Firms](https://arxiv.org/abs/2607.08920v1)
Yang Yu, Martin Fleming, Lucy Hampton, Christophe Combemale, **Neil Thompson** · *arXiv* · 2026-07-09

> Using SEC 10-K filings — where misleading statements are legally prohibited — as a hype-resistant measure, the authors find 11% of S&P 500 firms had AI deeply integrated into business processes in 2025 (plus 10% using it in production/delivery), up more than fourfold from 5% in 2022, with tech firms accounting for two-thirds of deep adoption. Profitability follows a J-curve across adoption stages, but capex and productivity show no differences, feeding directly into the Solow-paradox debate: even among bellwether firms, deep AI integration has yet to show up in measured productivity.

#### [Data-Driven Automation](https://www.nber.org/papers/w35320)
**Maryam Farboodi**, Andrew J. Koh, Anchi Xia · *NBER Working Papers* · June 2026

> This NBER paper builds a dynamic model of automation where task-specific data accumulates endogenously as a byproduct of economic activity and generates cross-task spillovers that raise productivity elsewhere. It matters as a theoretical foundation for treating data — rather than just compute or algorithms — as the accumulable capital driving automation dynamics, with implications for how automation propagates unevenly across tasks and for data policy.

#### [The Shift to Agentic AI: Evidence from Codex](https://arxiv.org/abs/2606.26959v1)
Drew Johnston, David Holtz, Alex Martin Richmond, Christopher Ong, **Prasanna Tambe**, Aaron Chatterji · *arXiv* · 2026-06-25

> Analyzing OpenAI Codex telemetry across personal, organizational, and internal-OpenAI users, the authors document active users growing more than fivefold in the first half of 2026 (fastest outside software developers), over 10% of users managing 3+ concurrent agents weekly, 26.6% using shareable skills, and a near-tenfold rise in the share of users submitting tasks estimated at 8+ human-hours. Inside OpenAI, Codex has largely displaced business ChatGPT use, offering an early look at what near-frontier agentic adoption implies for workflow restructuring — though external organizational uptake remains far more uneven, underscoring the diffusion gap central to AI-productivity forecasts.

#### [But I Like Doing This! Enjoyable Tasks, Contracting, and Automation](https://www.nber.org/papers/w35309)
Joshua S. Gans · *NBER Working Papers* · June 2026

> Gans builds a contracting model of "O-ring" jobs where workers intrinsically enjoy certain tasks and voluntarily contribute unpaid hours, comparing complete task-bundle pricing against paid task floors that let workers top up their own time. The framework shows how automation interacts with task enjoyment in determining which contract form minimizes the wage bill and which tasks firms should automate. It matters for the AI debate because it formalizes a neglected margin: when AI automates tasks workers actually like, firms lose a source of free effort, so the labor-market effects of automation depend on task-level preferences, not just marginal products.

#### [U.S. Policies Unintentionally Accelerated China's Open AI Ecosystems](https://arxiv.org/abs/2606.15999v1)
**Wang Jin**, Nadav Kunievsky, Bowen Lou, Tianshu Sun, James Evans · *arXiv* · 2026-06-14

> Wang, Kunievsky, Lou, Sun, and Evans document that after U.S. export controls on advanced chips, China pivoted open-source AI into national strategy and Chinese developers increased engagement with open LLM repositories substantially more than U.S. developers, with Chinese-origin open models then diffusing widely through research communities — including into U.S. open-access commercial research, even while absent from U.S. patent disclosures. The finding matters for the AI-policy debate because it suggests technological containment can backfire, accelerating a rival's open innovation ecosystem and leaving its contribution to U.S. commercial activity systematically undermeasured.

#### [Endogenous Task Bundling, Skills and Automation](https://www.nber.org/papers/w35211)
Joshua S. Gans · *NBER Working Papers* · May 2026

> Gans (NBER) argues that standard estimates of AI's wage effects err by holding workers' task bundles fixed at their pre-AI shape: when automation breaks a job apart, firms endogenously choose how to rebundle the surviving tasks, and that rebundling margin drives much of the wage outcome. This theoretical point cuts at the foundation of the widely used exposure-index literature, suggesting measured wage effects conflate automation with firms' organizational responses and that job redesign, not task displacement alone, determines who gains or loses from AI.

#### [Task-Specific Technical Change and Comparative Advantage](https://www.nber.org/papers/w35353)
**Lukas Althoff**, Hugo Reichardt · *NBER Working Papers* · June 2026

#### [Automation and Repression](https://www.nber.org/papers/w35336)
**Daron Acemoglu**, A. Arda Gitmez, Mehdi Shadmehr · *NBER Working Papers* · June 2026

#### [Leveraging Artificial Intelligence and Field Experiments to Explore Novel Features of Parental Speech and Foster Child Development](https://www.nber.org/papers/w35302)
Julie Pernaudet, John A. List, Arnoldo Müller-Molina, Majid Ahmadi, Imrul Huda, Ajay Sailopal, et al. · *NBER Working Papers* · June 2026

## How it works

See [PLAN.md](PLAN.md). Pipeline: `scripts/collect.py` pulls from
OpenAlex, arXiv, and NBER daily; an AI agent summarizes the top new
papers; `scripts/digest.py` writes the daily digest and this index.
The database lives in [`data/papers.jsonl`](data/papers.jsonl)
(append-only, deduped by DOI/title).
