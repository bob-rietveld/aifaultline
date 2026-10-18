# Paper assessments — validity & usefulness

_Generated 2026-10-18 by `research/scripts/assess.py` — do not edit by hand._

457 papers assessed; 10 carry an AI appraisal (`research/data/paper_appraisals.jsonl`), the rest are rule-based.
See the model description in `research/PLAN.md` (Decision models).

**Publish gate:** 303 papers published to the site and digests, 154 held back (low priority, or no abstract to assess). Held papers stay in the store and are re-evaluated every run.

## Decisions

| Decision | Papers | Meaning |
|---|---:|---|
| Core evidence | 23 | Strong design and directly useful for the debate — lead with it. |
| Supporting evidence | 84 | Sound enough and relevant — use alongside core studies. |
| Use with caution | 83 | Relevant to the debate, but the design carries limited weight — cite with its caveats. |
| Background | 111 | Solid but only loosely tied to the debate — context, not evidence for a claim. |
| Low priority | 138 | Weak fit and limited design weight — kept in the collection, not surfaced. |
| Needs review | 18 | No abstract in the store — the model has too little to assess. |

## Calibration against the core benchmark

16 hand-picked core papers (`research/references/*.json` marked `"benchmark": "core"`) are always decided core. The model reaches core on its own for **2 of 16**; the rest show where the rubric and the benchmark disagree.

| Paper | Design | Validity | Usefulness | Model decision |
|---|---|---:|---:|---|
| The simple macroeconomics of AI | Simulation, projection or exposure model | 75 | 98 | core |
| Miracle or Myth? Assessing the macroeconomic productivity gains from Artificial Intelligence | Simulation, projection or exposure model | 73 | 80 | core |
| AI and Growth: Where Do We Stand? | Simulation, projection or exposure model | 66 | 88 | supporting |
| The Past, Present and Future of European Productivity | Simulation, projection or exposure model | 66 | 52 | supporting |
| GATE: An Integrated Assessment Model for AI Automation | Simulation, projection or exposure model | 65 | 56 | supporting |
| Macroeconomic productivity gains from Artificial Intelligence in G7 economies | Simulation, projection or exposure model | 62 | 82 | supporting |
| Machines of Mind: The Case for an AI-Powered Productivity Boom | Simulation, projection or exposure model | 52 | 75 | supporting |
| AI and Productivity in Europe | Simulation, projection or exposure model | 52 | 38 | background |
| The Projected Impact of Generative AI on Future Productivity Growth | Simulation, projection or exposure model | 52 | 70 | supporting |
| The impact of artificial intelligence on output and inflation | Commentary / policy discussion | 44 | 40 | needs-review |
| Scenarios for the Transition to AGI | Simulation, projection or exposure model | 41 | 68 | caution |
| The economic impact of AI | Simulation, projection or exposure model | 38 | 32 | low-priority |
| Why I think AI take-off is relatively slow | Simulation, projection or exposure model | 38 | 42 | low-priority |
| The Potentially Large Effects of Artificial Intelligence on Economic Growth | Commentary / policy discussion | 26 | 49 | needs-review |
| The Economic Potential of Generative AI: The Next Productivity Frontier | Commentary / policy discussion | 26 | 45 | needs-review |
| Jack Clark on AI's Uneven Impact (Ep. 242) | Commentary / policy discussion | 26 | 34 | low-priority |

## Study designs

| Design | Papers |
|---|---:|
| Randomized controlled trial | 12 |
| Quasi-experiment (DiD, IV, RDD, natural experiment) | 14 |
| Experiment (randomization not stated) | 31 |
| Meta-analysis / systematic review | 8 |
| Observational study (panel or large-sample data) | 43 |
| Simulation, projection or exposure model | 74 |
| Survey / cross-sectional | 19 |
| Qualitative / case study | 21 |
| Theory / formal model | 26 |
| Narrative review | 10 |
| Dataset, index or tool | 1 |
| Commentary / policy discussion | 198 |

## Held back (top 25 by usefulness)

| Paper | Design | Validity | Usefulness | Basis |
|---|---|---:|---:|---|
| [ARTIFICIAL INTELLIGENCE ADOPTION, LABOR MARKET RESTRUCTURING, WORKFORCE SKILL TRANSFORMATION, AND PRODUCTIVITY GROWTH IN THE ERA OF THE GLOBAL DIGITAL ECONOMY](https://doi.org/10.62441/actainnovations.v60i.735) | Commentary / policy discussion | 42 | 62 | rules |
| [Designing marketing strategies based on a dual-method analysis of consumer attitudes toward generative AI](https://doi.org/10.1007/s44163-026-01382-1) | Observational study (panel or large-sample data) | 42 | 44 | rules+appraisal |
| [CentaurBench: Benchmarking LLM Capabilities on Augmenting vs. Automating Real-World Work Tasks](https://www.nber.org/papers/w35663) | Commentary / policy discussion | 44 | 42 | rules |
| [Economic Incentives, Artificial Intelligence, and Labor Productivity](https://doi.org/10.1257/rct.18654) | Commentary / policy discussion | 22 | 40 | rules |
| [Enhancing Soil Productivity and Health and Crop Yield with Artificial Intelligence](https://doi.org/10.1201/9781003715726-3) | Commentary / policy discussion | 22 | 40 | rules |
| [Diffusion-Adjusted Economic Triage of Artificial Intelligence Research for Emerging-Market Productivity](https://doi.org/10.5281/zenodo.21135804) | Commentary / policy discussion | 30 | 40 | rules |
| [Artificial Intelligence Effects on Transforming Labor Markets and Employment Opportunities study Egypt case](https://doi.org/10.21608/ijosei.2026.515230) | Commentary / policy discussion | 39 | 40 | rules |
| [ARTIFICIAL INTELLIGENCE AND HUMAN ETHICS: PROBLEMS OF DIGITAL SOCIETY](https://doi.org/10.5281/zenodo.20560296) | Commentary / policy discussion | 30 | 40 | rules |
| [Disruption of Economic Theories in the Era of Generative AI: Performance, Accountability, and Reward](https://doi.org/10.5281/zenodo.20815056) | Commentary / policy discussion | 30 | 40 | rules |
| [The Humanities in the Age of Generative AI](https://doi.org/10.22554/26yk4973) | Commentary / policy discussion | 42 | 40 | rules |
| [Signal Inflation: Generative AI and the Devaluation of Professional Signaling](https://doi.org/10.5281/zenodo.20263919) | Commentary / policy discussion | 30 | 40 | rules |
| [Beyond technical necessity: rethinking the copyright puzzle of generative AI](https://doi.org/10.1093/jiplp/jpag073) | Commentary / policy discussion | 39 | 40 | rules |
| [Beyond Individualistic Creativity: A Multi-Relational Evaluation Framework for Generative AI Across Scales](https://doi.org/10.1145/3803784.3816834) | Commentary / policy discussion | 25 | 40 | rules |
| [Towards Praxis GenAI: Exploring Generative AI Tools for Huayao Embroidery Craft Practice](https://doi.org/10.1145/3803784.3807557) | Commentary / policy discussion | 25 | 40 | rules |
| [Leveraging generative AI for financial fraud detection in the platform economy: a GAN-based data augmentation method](https://doi.org/10.1057/s41599-026-07552-x) | Commentary / policy discussion | 42 | 40 | rules |
| [What is artificial intelligence doing to emergency medicine? From hype to real‐world impact](https://doi.org/10.1002/hkj2.70102) | Commentary / policy discussion | 42 | 40 | rules |
| [The role of Artificial Intelligence in Startup Eco system](https://doi.org/10.5281/zenodo.20807357) | Commentary / policy discussion | 30 | 40 | rules |
| [Artificial Intelligence Investment, Green Innovation, Trade Openness, and Sustainable Economic Growth in China and the United States under Trump Tariff 2.0: Evidence from ARDL Analysis (2015–2025)](https://doi.org/10.1016/j.indic.2026.101417) | Commentary / policy discussion | 42 | 40 | rules |
| [Exploring the Challenges and Opportunities of Artificial Intelligence and Its Future Impact on Society](https://www.neliti.com/publications/738957/exploring-the-challenges-and-opportunities-of-artificial-intelligence-and-its-fu) | Commentary / policy discussion | 39 | 40 | rules |
| [Distributed Artificial Intelligence and Health Governance: A Multidimensional Analysis of the Tensions Between Rules, Ethics and Innovation](https://doi.org/10.5281/zenodo.21245259) | Simulation, projection or exposure model | 40 | 40 | rules |
| [Empowering Emerging Economies through Predictive Intelligence: A Strategic Framework for Overcoming AI Challenges in Sustainable Talent Management](https://doi.org/10.1201/9781042005550-56) | Commentary / policy discussion | 22 | 40 | rules |
| [Hyper-S Civilization and the Loss of Life AI Optimization, Generative Resonance, and the Collapse of Living Formation](https://doi.org/10.5281/zenodo.20697735) | Commentary / policy discussion | 30 | 40 | rules |
| [Doom Researching: A Conceptual Framework for Repetitive AI-Assisted Information Seeking, Cognitive Offloading, and the Illusion of Knowing](https://arxiv.org/abs/2607.02723v1) | Commentary / policy discussion | 34 | 40 | rules |
| [Towards an Agent-First Web: Redesigning the Web for AI Agents](https://arxiv.org/abs/2606.19116v1) | Commentary / policy discussion | 34 | 40 | rules |
| [Writing Code vs. Shipping Code: Productivity Effects Across Generations of AI Coding Tools](https://www.nber.org/papers/w35275) | Commentary / policy discussion | 44 | 40 | rules |

## Core evidence (top 23)

| Paper | Design | Validity | Usefulness | Basis |
|---|---|---:|---:|---|
| [Generative AI at Work](https://doi.org/10.1093/qje/qjae044) | Quasi-experiment (DiD, IV, RDD, natural experiment) | 86 | 100 | rules+appraisal |
| [The simple macroeconomics of AI](https://doi.org/10.1093/epolic/eiae042) | Simulation, projection or exposure model | 75 | 98 | rules+appraisal+benchmark |
| [Experimental evidence on the productivity effects of generative artificial intelligence](https://doi.org/10.1126/science.adh2586) | Randomized controlled trial | 87 | 97 | rules+appraisal |
| [The Productivity J-Curve: How Intangibles Complement General Purpose Technologies](https://doi.org/10.1257/mac.20180386) | Theory / formal model | 75 | 95 | rules+appraisal |
| [AI and Growth: Where Do We Stand?](https://www.frbsf.org/wp-content/uploads/AI-and-Growth-Aghion-Bunel.pdf) | Simulation, projection or exposure model | 66 | 88 | rules+benchmark |
| [The Shift to Agentic AI: Evidence from Codex](https://arxiv.org/abs/2606.26959v1) | Quasi-experiment (DiD, IV, RDD, natural experiment) | 71 | 84 | rules |
| [THE ASYMMETRIC IMPACT OF GENERATIVE ARTIFICIAL INTELLIGENCE ON THE RETURNS TO COGNITIVE LABOR: A QUASI-EXPERIMENTAL STUDY OF HIGH-SKILLED FREELANCE MARKETS](https://doi.org/10.34218/ijeco_03_01_003) | Quasi-experiment (DiD, IV, RDD, natural experiment) | 75 | 82 | rules |
| [Macroeconomic productivity gains from Artificial Intelligence in G7 economies](https://doi.org/10.1787/a5319ab5-en) | Simulation, projection or exposure model | 62 | 82 | rules+appraisal+benchmark |
| [Miracle or Myth? Assessing the macroeconomic productivity gains from Artificial Intelligence](https://doi.org/10.1787/b524a072-en) | Simulation, projection or exposure model | 73 | 80 | rules+benchmark |
| [Machines of Mind: The Case for an AI-Powered Productivity Boom](https://www.brookings.edu/articles/machines-of-mind-the-case-for-an-ai-powered-productivity-boom/) | Simulation, projection or exposure model | 52 | 75 | rules+benchmark |
| [The Impact of Artificial Intelligence as a General-Purpose Technology on Economic Growth and Structural Transformation: An Innovation Ecosystem Perspective](https://doi.org/10.3390/economies14070239) | Meta-analysis / systematic review | 72 | 72 | rules |
| [Artificial Intelligence and Economic Development: A Systematic Review of Patterns and Pathways](https://doi.org/10.1007/s13132-026-03385-w) | Meta-analysis / systematic review | 72 | 72 | rules |
| [The Projected Impact of Generative AI on Future Productivity Growth](https://budgetmodel.wharton.upenn.edu/p/2025-09-08-the-projected-impact-of-generative-ai-on-future-productivity-growth/) | Simulation, projection or exposure model | 52 | 70 | rules+benchmark |
| [Scenarios for the Transition to AGI](http://arxiv.org/abs/2403.12107) | Simulation, projection or exposure model | 41 | 68 | rules+benchmark |
| [GATE: An Integrated Assessment Model for AI Automation](http://arxiv.org/pdf/2503.04941) | Simulation, projection or exposure model | 65 | 56 | rules+benchmark |
| [The Past, Present and Future of European Productivity](https://www.ecb.europa.eu/pub/pdf/sintra/ecb.forumcentbankpub2024_Bergeaud_paper.en.pdf) | Simulation, projection or exposure model | 66 | 52 | rules+benchmark |
| [The Potentially Large Effects of Artificial Intelligence on Economic Growth](https://www.gspublishing.com/content/research/en/reports/2023/03/27/d64e052b-0f6e-45d7-967b-d7be35fabd16.html) | Commentary / policy discussion | 26 | 49 | rules+benchmark |
| [The Economic Potential of Generative AI: The Next Productivity Frontier](https://www.mckinsey.com/capabilities/mckinsey-digital/our-insights/the-economic-potential-of-generative-ai-the-next-productivity-frontier) | Commentary / policy discussion | 26 | 45 | rules+benchmark |
| [Why I think AI take-off is relatively slow](https://marginalrevolution.com/marginalrevolution/2025/02/why-i-think-ai-take-off-is-relatively-slow.html) | Simulation, projection or exposure model | 38 | 42 | rules+benchmark |
| [The impact of artificial intelligence on output and inflation](https://doi.org/10.1016/j.econmod.2026.107858) | Commentary / policy discussion | 44 | 40 | rules+benchmark |
| [AI and Productivity in Europe](https://www.imf.org/en/publications/wp/issues/2025/04/04/ai-and-productivity-in-europe-565924) | Simulation, projection or exposure model | 52 | 38 | rules+benchmark |
| [Jack Clark on AI's Uneven Impact (Ep. 242)](https://conversationswithtyler.com/episodes/jack-clark/) | Commentary / policy discussion | 26 | 34 | rules+benchmark |
| [The economic impact of AI](https://marginalrevolution.com/marginalrevolution/2023/08/the-economic-impact-of-ai.html) | Simulation, projection or exposure model | 38 | 32 | rules+benchmark |

## Use with caution (top 25)

| Paper | Design | Validity | Usefulness | Basis |
|---|---|---:|---:|---|
| [Israel's Economy Beyond the Startup Hype](https://myweirdprompts.com/episode/israel-economy-sector-breakdown) | Commentary / policy discussion | 42 | 82 | rules |
| [Artificial Intelligence in the Construction Industry in India: Opportunities, Challenges Future Prospects](https://doi.org/10.51583/ijltemas.2026.150600046) | Commentary / policy discussion | 42 | 82 | rules |
| [The Last Generation to Learn a Trade: How Artificial Intelligence Is Reshaping the Labor Market at a Speed History Has Never Seen, and Why the Transition Will Spare Almost Nobody](https://doi.org/10.5281/zenodo.20394043) | Commentary / policy discussion | 30 | 82 | rules |
| [The Privilege of Exposure: Caste and Generative AI in India's Graduate Labour Market](https://arxiv.org/abs/2606.13314v2) | Survey / cross-sectional | 43 | 76 | rules |
| [India Country Brief: Anthropic Economic Index](https://www.anthropic.com/research/india-brief-economic-index) | Commentary / policy discussion | 34 | 76 | rules |
| [Dream machine -- the next creative economy](https://doi.org/10.48550/arxiv.2606.26114) | Commentary / policy discussion | 30 | 76 | rules |
| [Global Impacts of Artificial General Intelligence and Artificial Superintelligence](https://doi.org/10.20944/preprints202607.0329.v1) | Narrative review | 40 | 72 | rules |
| [The Positive and Negative Impacts on Employment in the Context of Artificial Intelligence](https://doi.org/10.54254/2753-7048/2026.34013) | Theory / formal model | 39 | 72 | rules |
| [Anthropic Economic Index report: Cadences](https://www.anthropic.com/research/economic-index-june-2026-report) | Survey / cross-sectional | 43 | 70 | rules |
| [Guest editorial: Digital age wisdom in Chinese management: applications and challenges of digital transformation and artificial intelligence](https://doi.org/10.1108/cms-05-2026-0533) | Commentary / policy discussion | 39 | 70 | rules |
| [Because 8 ≈ e², Anthropic's researcher uplift is plausibly >2x](https://metr.org/notes/2026-07-08-anthropic-researcher-uplift/) | Commentary / policy discussion | 34 | 70 | rules |
| [The Nvidia-sized hole in US GDP statistics](https://epoch.ai/publications/the-nvidia-sized-hole-in-us-gdp-statistics) | Commentary / policy discussion | 34 | 70 | rules |
| [Taxing Artificial Intelligence](https://arxiv.org/abs/2607.02144v1) | Survey / cross-sectional | 43 | 68 | rules |
| [Peer Review Report For: Estimation of Firm Labour Productivity and Sales Growth from Artificial Intelligence in Sub-Saharan African Countries [version 1; peer review: 1 approved with reservations]](https://doi.org/10.5256/f1000research.198472.r488903) | Observational study (panel or large-sample data) | 41 | 68 | rules |
| [ARTIFICIAL INTELLIGENCE, INEQUALITIES OF KNOWLEDGE AND RESOURCES, AND SOCIO-ECONOMIC SECURITY: GLOBAL EVIDENCE WITH IMPLICATIONS FOR INDIA'S LABOR AND IT WORKFORCE](https://doi.org/10.5281/zenodo.20339287) | Simulation, projection or exposure model | 40 | 68 | rules |
| [SUSTAINABLE DEVELOPMENT OF AGRO-INDUSTRIAL COMPLEX INCONDITIONS OF PERSONNEL SHORTAGE](https://doi.org/10.31588/2073-0462-2026-21-1-163-172) | Commentary / policy discussion | 39 | 68 | rules |
| [Chaining Tasks, Redefining Work: A Theory of AI Automation](https://arxiv.org/abs/2606.15960v1) | Commentary / policy discussion | 34 | 68 | rules |
| [STEP: Career-Path Recommendation via Temporal and Educational Trajectory Modeling](https://arxiv.org/abs/2607.11722v2) | Commentary / policy discussion | 34 | 68 | rules |
| [Task Substitution and Uplift](https://metr.org/blog/2026-05-08-task-substitution-and-uplift/) | Commentary / policy discussion | 34 | 68 | rules |
| [Economic Index report: Economic primitives](https://www.anthropic.com/research/anthropic-economic-index-january-2026-report) | Commentary / policy discussion | 34 | 68 | rules |
| [Anthropic Economic Index report: Learning curves](https://www.anthropic.com/research/economic-index-march-2026-report) | Commentary / policy discussion | 34 | 68 | rules |
| [Economic Index: New building blocks for AI use](https://www.anthropic.com/research/economic-index-primitives) | Commentary / policy discussion | 34 | 68 | rules |
| [THE EFFECT OF ARTIFICIAL INTELLIGENCE ON LABOR MARKETS AND EMPLOYMENT](https://doi.org/10.5281/zenodo.20822719) | Commentary / policy discussion | 30 | 68 | rules |
| [ARTIFICIAL INTELLIGENCE AND LABOR MARKET TRANSFORMATION IN DEVELOPING COUNTRIES](https://doi.org/10.5281/zenodo.20476468) | Commentary / policy discussion | 30 | 68 | rules |
| [Artificial Intelligence, Digital Transformation, and Sustainable Economic Growth: A Multidisciplinary Analysis of Business, Commerce, and Financial Systems](https://doi.org/10.5281/zenodo.20443060) | Commentary / policy discussion | 30 | 68 | rules |
