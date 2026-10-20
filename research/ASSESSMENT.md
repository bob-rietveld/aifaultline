# Paper assessments — validity & usefulness

_Generated 2026-10-20 by `research/scripts/assess.py` — do not edit by hand._

471 papers assessed; 20 carry an AI appraisal (`research/data/paper_appraisals.jsonl`), the rest are rule-based.
See the model description in `research/PLAN.md` (Decision models).

**Publish gate:** 194 papers published to the site and digests, 277 held back (low priority, off topic, not yet screened in, or no abstract to assess). Held papers stay in the store and are re-evaluated every run; every paper's in/out call is in `research/data/decisions.csv`.

## Decisions

| Decision | Papers | Meaning |
|---|---:|---|
| Core evidence | 22 | Strong design and directly useful for the debate — lead with it. |
| Supporting evidence | 74 | Sound enough and relevant — use alongside core studies. |
| Use with caution | 70 | Relevant to the debate, but the design carries limited weight — cite with its caveats. |
| Background | 26 | Solid but only loosely tied to the debate — context, not evidence for a claim. |
| Low priority | 142 | Weak fit and limited design weight — kept in the collection, not surfaced. |
| Needs review | 18 | No abstract in the store — the model has too little to assess. |
| Off topic | 119 | The AI relevance screen judged it outside AI and the economy — held. |

## Calibration against the core benchmark

16 hand-picked core papers (`research/references/*.json` marked `"benchmark": "core"`) are always decided core. The model reaches core on its own for **2 of 16**; the rest show where the rubric and the benchmark disagree.

| Paper | Design | Validity | Usefulness | Model decision |
|---|---|---:|---:|---|
| Miracle or Myth? Assessing the macroeconomic productivity gains from Artificial Intelligence | Simulation, projection or exposure model | 76 | 90 | core |
| The simple macroeconomics of AI | Simulation, projection or exposure model | 75 | 98 | core |
| The Past, Present and Future of European Productivity | Simulation, projection or exposure model | 66 | 52 | supporting |
| GATE: An Integrated Assessment Model for AI Automation | Simulation, projection or exposure model | 65 | 56 | supporting |
| Macroeconomic productivity gains from Artificial Intelligence in G7 economies | Simulation, projection or exposure model | 62 | 92 | supporting |
| AI and Growth: Where Do We Stand? | Simulation, projection or exposure model | 59 | 98 | supporting |
| Machines of Mind: The Case for an AI-Powered Productivity Boom | Simulation, projection or exposure model | 52 | 75 | supporting |
| AI and Productivity in Europe | Simulation, projection or exposure model | 52 | 38 | background |
| The Projected Impact of Generative AI on Future Productivity Growth | Simulation, projection or exposure model | 52 | 70 | supporting |
| Scenarios for the Transition to AGI | Theory / formal model | 45 | 90 | supporting |
| The impact of artificial intelligence on output and inflation | Commentary / policy discussion | 44 | 40 | needs-review |
| The economic impact of AI | Simulation, projection or exposure model | 38 | 32 | low-priority |
| Why I think AI take-off is relatively slow | Simulation, projection or exposure model | 38 | 42 | low-priority |
| The Potentially Large Effects of Artificial Intelligence on Economic Growth | Commentary / policy discussion | 26 | 49 | needs-review |
| The Economic Potential of Generative AI: The Next Productivity Frontier | Commentary / policy discussion | 26 | 45 | needs-review |
| Jack Clark on AI's Uneven Impact (Ep. 242) | Commentary / policy discussion | 26 | 34 | low-priority |

## Study designs

| Design | Papers |
|---|---:|
| Randomized controlled trial | 13 |
| Quasi-experiment (DiD, IV, RDD, natural experiment) | 13 |
| Experiment (randomization not stated) | 32 |
| Meta-analysis / systematic review | 8 |
| Observational study (panel or large-sample data) | 44 |
| Simulation, projection or exposure model | 75 |
| Survey / cross-sectional | 21 |
| Qualitative / case study | 23 |
| Theory / formal model | 28 |
| Narrative review | 10 |
| Dataset, index or tool | 2 |
| Commentary / policy discussion | 202 |

## Held back (top 25 by usefulness)

| Paper | Design | Validity | Usefulness | Basis |
|---|---|---:|---:|---|
| [Israel's Economy Beyond the Startup Hype](https://myweirdprompts.com/episode/israel-economy-sector-breakdown) | Commentary / policy discussion | 42 | 82 | rules+screen |
| [GAGI: A Gini-Adjusted GDP-per-Capita Index for Distribution-Aware Macroeconomic Welfare Monitoring](https://arxiv.org/abs/2606.09944v1) | Theory / formal model | 49 | 72 | rules+screen |
| [Guest editorial: Digital age wisdom in Chinese management: applications and challenges of digital transformation and artificial intelligence](https://doi.org/10.1108/cms-05-2026-0533) | Commentary / policy discussion | 39 | 70 | rules+screen |
| [Neutralizing Structural Inequality in the Nigerian FinTech Sector](https://arxiv.org/abs/2607.10317v1) | Experiment (randomization not stated) | 66 | 70 | rules+screen |
| [Large language models create an uneven informational layer over cities](https://arxiv.org/abs/2607.06260v1) | Simulation, projection or exposure model | 46 | 70 | rules+screen |
| [Peer Review Report For: Estimation of Firm Labour Productivity and Sales Growth from Artificial Intelligence in Sub-Saharan African Countries [version 1; peer review: 1 approved with reservations]](https://doi.org/10.5256/f1000research.198472.r488903) | Observational study (panel or large-sample data) | 41 | 68 | rules+screen |
| [SUSTAINABLE DEVELOPMENT OF AGRO-INDUSTRIAL COMPLEX INCONDITIONS OF PERSONNEL SHORTAGE](https://doi.org/10.31588/2073-0462-2026-21-1-163-172) | Commentary / policy discussion | 39 | 68 | rules+screen |
| [STEP: Career-Path Recommendation via Temporal and Educational Trajectory Modeling](https://arxiv.org/abs/2607.11722v2) | Commentary / policy discussion | 34 | 68 | rules+screen |
| [Creative destruction in economic growth](https://doi.org/10.1111/sjoe.70037) | Commentary / policy discussion | 42 | 66 | rules+screen |
| [Culture and Economic Sociology](https://doi.org/10.1093/9780197852729.003.0150) | Theory / formal model | 34 | 64 | rules+screen |
| [ARTIFICIAL INTELLIGENCE ADOPTION, LABOR MARKET RESTRUCTURING, WORKFORCE SKILL TRANSFORMATION, AND PRODUCTIVITY GROWTH IN THE ERA OF THE GLOBAL DIGITAL ECONOMY](https://doi.org/10.62441/actainnovations.v60i.735) | Commentary / policy discussion | 42 | 62 | rules |
| [Generative AI and Society: What is at Stake?](https://doi.org/10.34669/wi.cp/6) | Commentary / policy discussion | 42 | 62 | rules+screen |
| [MONETARY POLICY MECHANISMS IN THE ERA OF ARTIFICIAL INTELLIGENCE: OPTIMIZING MACRO-FINANCIAL FRAMEWORKS FOR GROWTH](https://doi.org/10.5281/zenodo.20458072) | Simulation, projection or exposure model | 40 | 62 | rules+screen |
| [Digital Innovation in Green Finance and Sustainable Growth](https://doi.org/10.4018/979-8-2600-2850-6.ch004) | Commentary / policy discussion | 22 | 62 | rules+screen |
| [Conclusion and a Future Research Agenda](https://doi.org/10.4324/9781003781127-6) | Commentary / policy discussion | 22 | 62 | rules+screen |
| [Developing a technology-driven simulation model for integrating finance, auditing, accounting, and taxation in emerging economies](https://doi.org/10.1080/20421338.2026.2659633) | Simulation, projection or exposure model | 49 | 62 | rules+screen |
| [Artificial intelligence in sport: applications, political economy and research agendas](https://doi.org/10.1108/sbm-03-2026-0092) | Theory / formal model | 54 | 60 | rules+screen |
| [Transforming Traditional Cost Accounting through Generative AI Integration: A Paradigm Shift for Modern Management Accounting](https://doi.org/10.5281/zenodo.20606019) | Simulation, projection or exposure model | 40 | 60 | rules+screen |
| [Intellectual property as an economic asset in the system of digital transformation](https://doi.org/10.35668/2520-6524-2026-2-05) | Theory / formal model | 55 | 60 | rules+screen |
| [THE LABOR MARKET AND EMERGING PROFESSIONS IN THE CONTEXT OF THE DIGITAL ECONOMY](https://doi.org/10.5281/zenodo.21276749) | Commentary / policy discussion | 30 | 56 | rules+screen |
| [Generative AI Impact on Humanity: 5 Ways It Is Already Changing What It Means to Be Human](https://doi.org/10.5281/zenodo.20743302) | Quasi-experiment (DiD, IV, RDD, natural experiment) | 62 | 56 | rules+screen |
| [Aligning artificial intelligence and electricity systems for sustainable development in Africa](https://doi.org/10.3389/fenrg.2026.1845467) | Commentary / policy discussion | 42 | 56 | rules+screen |
| [Circular Economy Approaches towards Plastic Waste Management](https://doi.org/10.5281/zenodo.20921769) | Commentary / policy discussion | 30 | 56 | rules+screen |
| [Theorist Toolbox: Tools for Agent Based LLM-assisted economic theory Research](https://arxiv.org/abs/2606.22337v2) | Commentary / policy discussion | 34 | 56 | rules+screen |
| [How Do State “Auto-IRA” Policies Affect Household Balance Sheets?](https://www.nber.org/papers/w35373) | Survey / cross-sectional | 53 | 56 | rules+screen |

## Core evidence (top 22)

| Paper | Design | Validity | Usefulness | Basis |
|---|---|---:|---:|---|
| [Generative AI at Work](https://doi.org/10.1093/qje/qjae044) | Quasi-experiment (DiD, IV, RDD, natural experiment) | 86 | 100 | rules+appraisal+screen |
| [The simple macroeconomics of AI](https://doi.org/10.1093/epolic/eiae042) | Simulation, projection or exposure model | 75 | 98 | rules+appraisal+screen+benchmark |
| [AI and Growth: Where Do We Stand?](https://www.frbsf.org/wp-content/uploads/AI-and-Growth-Aghion-Bunel.pdf) | Simulation, projection or exposure model | 59 | 98 | rules+appraisal+screen+benchmark |
| [Experimental evidence on the productivity effects of generative artificial intelligence](https://doi.org/10.1126/science.adh2586) | Randomized controlled trial | 87 | 97 | rules+appraisal+screen |
| [The Productivity J-Curve: How Intangibles Complement General Purpose Technologies](https://doi.org/10.1257/mac.20180386) | Theory / formal model | 75 | 95 | rules+appraisal+screen |
| [Macroeconomic productivity gains from Artificial Intelligence in G7 economies](https://doi.org/10.1787/a5319ab5-en) | Simulation, projection or exposure model | 62 | 92 | rules+appraisal+screen+benchmark |
| [Miracle or Myth? Assessing the macroeconomic productivity gains from Artificial Intelligence](https://doi.org/10.1787/b524a072-en) | Simulation, projection or exposure model | 76 | 90 | rules+appraisal+screen+benchmark |
| [Scenarios for the Transition to AGI](http://arxiv.org/abs/2403.12107) | Theory / formal model | 45 | 90 | rules+appraisal+screen+benchmark |
| [THE ASYMMETRIC IMPACT OF GENERATIVE ARTIFICIAL INTELLIGENCE ON THE RETURNS TO COGNITIVE LABOR: A QUASI-EXPERIMENTAL STUDY OF HIGH-SKILLED FREELANCE MARKETS](https://doi.org/10.34218/ijeco_03_01_003) | Quasi-experiment (DiD, IV, RDD, natural experiment) | 75 | 82 | rules+screen |
| [Machines of Mind: The Case for an AI-Powered Productivity Boom](https://www.brookings.edu/articles/machines-of-mind-the-case-for-an-ai-powered-productivity-boom/) | Simulation, projection or exposure model | 52 | 75 | rules+screen+benchmark |
| [The Impact of Artificial Intelligence as a General-Purpose Technology on Economic Growth and Structural Transformation: An Innovation Ecosystem Perspective](https://doi.org/10.3390/economies14070239) | Meta-analysis / systematic review | 72 | 72 | rules+screen |
| [Artificial Intelligence and Economic Development: A Systematic Review of Patterns and Pathways](https://doi.org/10.1007/s13132-026-03385-w) | Meta-analysis / systematic review | 72 | 72 | rules+screen |
| [The Projected Impact of Generative AI on Future Productivity Growth](https://budgetmodel.wharton.upenn.edu/p/2025-09-08-the-projected-impact-of-generative-ai-on-future-productivity-growth/) | Simulation, projection or exposure model | 52 | 70 | rules+screen+benchmark |
| [GATE: An Integrated Assessment Model for AI Automation](http://arxiv.org/pdf/2503.04941) | Simulation, projection or exposure model | 65 | 56 | rules+screen+benchmark |
| [The Past, Present and Future of European Productivity](https://www.ecb.europa.eu/pub/pdf/sintra/ecb.forumcentbankpub2024_Bergeaud_paper.en.pdf) | Simulation, projection or exposure model | 66 | 52 | rules+screen+benchmark |
| [The Potentially Large Effects of Artificial Intelligence on Economic Growth](https://www.gspublishing.com/content/research/en/reports/2023/03/27/d64e052b-0f6e-45d7-967b-d7be35fabd16.html) | Commentary / policy discussion | 26 | 49 | rules+screen+benchmark |
| [The Economic Potential of Generative AI: The Next Productivity Frontier](https://www.mckinsey.com/capabilities/mckinsey-digital/our-insights/the-economic-potential-of-generative-ai-the-next-productivity-frontier) | Commentary / policy discussion | 26 | 45 | rules+screen+benchmark |
| [Why I think AI take-off is relatively slow](https://marginalrevolution.com/marginalrevolution/2025/02/why-i-think-ai-take-off-is-relatively-slow.html) | Simulation, projection or exposure model | 38 | 42 | rules+screen+benchmark |
| [The impact of artificial intelligence on output and inflation](https://doi.org/10.1016/j.econmod.2026.107858) | Commentary / policy discussion | 44 | 40 | rules+screen+benchmark |
| [AI and Productivity in Europe](https://www.imf.org/en/publications/wp/issues/2025/04/04/ai-and-productivity-in-europe-565924) | Simulation, projection or exposure model | 52 | 38 | rules+screen+benchmark |
| [Jack Clark on AI's Uneven Impact (Ep. 242)](https://conversationswithtyler.com/episodes/jack-clark/) | Commentary / policy discussion | 26 | 34 | rules+screen+benchmark |
| [The economic impact of AI](https://marginalrevolution.com/marginalrevolution/2023/08/the-economic-impact-of-ai.html) | Simulation, projection or exposure model | 38 | 32 | rules+screen+benchmark |

## Use with caution (top 25)

| Paper | Design | Validity | Usefulness | Basis |
|---|---|---:|---:|---|
| [Want Employees to Embrace AI? Stop Selling It as a Productivity Tool](https://hai.stanford.edu/news/want-employees-to-embrace-ai-stop-selling-it-as-a-productivity-tool) | Qualitative / case study | 43 | 82 | rules+screen |
| [Artificial Intelligence in the Construction Industry in India: Opportunities, Challenges Future Prospects](https://doi.org/10.51583/ijltemas.2026.150600046) | Commentary / policy discussion | 42 | 82 | rules+screen |
| [The Last Generation to Learn a Trade: How Artificial Intelligence Is Reshaping the Labor Market at a Speed History Has Never Seen, and Why the Transition Will Spare Almost Nobody](https://doi.org/10.5281/zenodo.20394043) | Commentary / policy discussion | 30 | 82 | rules+screen |
| [The Privilege of Exposure: Caste and Generative AI in India's Graduate Labour Market](https://arxiv.org/abs/2606.13314v2) | Survey / cross-sectional | 43 | 76 | rules+screen |
| [India Country Brief: Anthropic Economic Index](https://www.anthropic.com/research/india-brief-economic-index) | Commentary / policy discussion | 34 | 76 | rules+screen |
| [Dream machine -- the next creative economy](https://doi.org/10.48550/arxiv.2606.26114) | Commentary / policy discussion | 30 | 76 | rules+screen |
| [Global Impacts of Artificial General Intelligence and Artificial Superintelligence](https://doi.org/10.20944/preprints202607.0329.v1) | Narrative review | 40 | 72 | rules+screen |
| [The Positive and Negative Impacts on Employment in the Context of Artificial Intelligence](https://doi.org/10.54254/2753-7048/2026.34013) | Theory / formal model | 39 | 72 | rules+screen |
| [Anthropic Economic Index report: Cadences](https://www.anthropic.com/research/economic-index-june-2026-report) | Survey / cross-sectional | 43 | 70 | rules+screen |
| [Because 8 ≈ e², Anthropic's researcher uplift is plausibly >2x](https://metr.org/notes/2026-07-08-anthropic-researcher-uplift/) | Commentary / policy discussion | 34 | 70 | rules+screen |
| [The Nvidia-sized hole in US GDP statistics](https://epoch.ai/publications/the-nvidia-sized-hole-in-us-gdp-statistics) | Commentary / policy discussion | 34 | 70 | rules+screen |
| [Taxing Artificial Intelligence](https://arxiv.org/abs/2607.02144v1) | Survey / cross-sectional | 43 | 68 | rules+screen |
| [Working at the frontier shapes expectations for the future](https://www.anthropic.com/research/expectations-for-the-future) | Survey / cross-sectional | 43 | 68 | rules+screen |
| [ARTIFICIAL INTELLIGENCE, INEQUALITIES OF KNOWLEDGE AND RESOURCES, AND SOCIO-ECONOMIC SECURITY: GLOBAL EVIDENCE WITH IMPLICATIONS FOR INDIA'S LABOR AND IT WORKFORCE](https://doi.org/10.5281/zenodo.20339287) | Simulation, projection or exposure model | 40 | 68 | rules+screen |
| [Chaining Tasks, Redefining Work: A Theory of AI Automation](https://arxiv.org/abs/2606.15960v1) | Commentary / policy discussion | 34 | 68 | rules+screen |
| [Task Substitution and Uplift](https://metr.org/blog/2026-05-08-task-substitution-and-uplift/) | Commentary / policy discussion | 34 | 68 | rules+screen |
| [Economic Index report: Economic primitives](https://www.anthropic.com/research/anthropic-economic-index-january-2026-report) | Commentary / policy discussion | 34 | 68 | rules+screen |
| [Anthropic Economic Index report: Learning curves](https://www.anthropic.com/research/economic-index-march-2026-report) | Commentary / policy discussion | 34 | 68 | rules+screen |
| [Economic Index: New building blocks for AI use](https://www.anthropic.com/research/economic-index-primitives) | Commentary / policy discussion | 34 | 68 | rules+screen |
| [THE EFFECT OF ARTIFICIAL INTELLIGENCE ON LABOR MARKETS AND EMPLOYMENT](https://doi.org/10.5281/zenodo.20822719) | Commentary / policy discussion | 30 | 68 | rules+screen |
| [ARTIFICIAL INTELLIGENCE AND LABOR MARKET TRANSFORMATION IN DEVELOPING COUNTRIES](https://doi.org/10.5281/zenodo.20476468) | Commentary / policy discussion | 30 | 68 | rules+screen |
| [Artificial Intelligence, Digital Transformation, and Sustainable Economic Growth: A Multidisciplinary Analysis of Business, Commerce, and Financial Systems](https://doi.org/10.5281/zenodo.20443060) | Commentary / policy discussion | 30 | 68 | rules+screen |
| [The Future of Rural Employment in the Age of Artificial Intelligence: Opportunities and Challenges](https://doi.org/10.5281/zenodo.20068256) | Commentary / policy discussion | 30 | 68 | rules+screen |
| [Human-in-the-Loop Automation and the Demand Externality: A Generalized Response to The AI Layoff Trap](https://doi.org/10.5281/zenodo.20633148) | Commentary / policy discussion | 30 | 68 | rules+screen |
| [AI for the informal majority: Designing minimum algorithmic capability infrastructure for Mexico's microenterprise economy](https://doi.org/10.5281/zenodo.21080288) | Commentary / policy discussion | 30 | 68 | rules+screen |
