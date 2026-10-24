window.KIT = {
  claims: [
    { id: 'productivity', q: 'Will AI actually boost productivity and growth?', blurb: 'Experiments show real task-level gains; the dispute is whether they scale.', n: 26, s: [14, 9, 3], theme: 'Productivity & Firms', text: 'AI will substantially raise productivity and economic growth.' },
    { id: 'jobs', q: 'Will AI destroy more jobs than it creates?', blurb: 'Documented positions cluster in the middle: displacement and creation are both real, and the balance is contested.', n: 29, s: [8, 17, 4], theme: 'Labor & Work', text: 'AI will displace more jobs than it creates.' },
    { id: 'inequality', q: 'Will AI widen inequality?', blurb: 'This claim has the broadest documented agreement in our network: automation has driven wage inequality and labor-share decline, and most expect AI to continue the pattern by default.', n: 29, s: [21, 6, 2], theme: 'Inequality & Society', text: 'AI will widen economic inequality.' },
    { id: 'regulation', q: 'Should governments act on AI now?', blurb: "Most documented positions in our network say yes in some form, which is the letter's core ask, but they diverge on what acting means.", n: 26, s: [19, 5, 2], theme: 'Policy & Governance', text: 'Governments should act now to regulate or steer AI.' },
    { id: 'pace', q: 'How fast will the impact arrive?', blurb: 'This is the least settled claim in our network.', n: 16, s: [5, 8, 3], theme: 'Growth & Macro', text: "AI's economic impact will arrive fast." },
  ],
  papers: [
    { title: 'Regulating for an AI Commons: Adopting, sustaining, and defending people-first innovation trajectories', authors: ['Abhineet Nayyar', 'Mallory Knodel', 'Kimberlee Weatherall', 'Gunn Jiravuttipong'], venue: 'arXiv', date: '2026-10-16', theme: 'Policy & Governance', source: 'arXiv', summary: "Argues that openness, interoperability and decentralization are integral to an AI economy accountable to the public, and that Big Tech's control of chips, cloud, models, data and talent limits alternatives." },
    { title: 'Causal Value Attribution of Marketing Labels in LLM-Generated Ads: A Deconfounder Approach', authors: ['Danhong You', 'Wei Jiang', 'Zhiqiang Zheng'], venue: 'arXiv', date: '2026-10-16', theme: 'Labor & Work', source: 'arXiv', summary: 'Studies how to value the upstream expertise that steers LLM generation, using structured expert labels in generative marketing.' },
    { title: 'KiranaBench: Can a Language Model Run a Neighbourhood Shop?', authors: ['Bhuvan Arora', 'Ankita Karmakar', 'Chaitanya Jain', 'Dilesh Churiwal'], venue: 'arXiv', date: '2026-10-16', theme: 'Labor & Work', source: 'arXiv', summary: 'Introduces a multi-agent, Indic-language benchmark for LLM agents running a small retail business.' },
    { title: 'The AI expectations gap', authors: [], venue: 'Anthropic (AI lab research)', date: '2026-10-16', theme: 'Labor & Work', source: 'lab', lab: true, summary: 'Asks what the core source of disagreement is in widely varying forecasts of how AI will reshape the economy.' },
    { title: 'Working at the frontier shapes expectations for the future', authors: [], venue: 'Anthropic (AI lab research)', date: '2026-10-16', theme: 'Labor & Work', source: 'lab', lab: true, summary: 'Finds that Anthropic staff and US workers differ less in their theories of AI and jobs than in their experience of AI capabilities.' },
  ],
  news: [
    { title: 'Local economist says AI could create jobs as well as eliminate them', meta: 'ktnv las vegas · 2026-10-17' },
    { title: 'China economy grows thanks to AI export boom but domestic slump remains a drag', meta: 'cnn · 2026-10-19' },
    { title: 'Anthropic Co-Founder Predicts AI Will Bring US GDP to $44 Trillion', meta: 'pymnts.com · 2026-10-18' },
    { title: "China's economy grew 4.5% as AI chip exports surged and shoppers stayed home", meta: 'startup fortune · 2026-10-19' },
    { title: 'Meta survey: 76% of APAC small business owners say AI lifts productivity', meta: 'ppc land · 2026-10-18' },
  ],
  evidence: [
    { t: 'Experimental Evidence on the Productivity Effects of Generative Artificial Intelligence', a: 'Noy & Zhang', y: 2023, e: 'time -40%; quality +0.8 SD' },
    { t: 'Navigating the Jagged Technological Frontier', a: "Dell'Acqua et al.", y: 2023, e: '+12.2% tasks; +25.1% faster (within frontier); worse outside frontier' },
    { t: 'The Effects of Generative AI on High-Skilled Work: Evidence from Three Field Experiments with Software Developers', a: 'Cui et al.', y: 2024, e: '+26% completed tasks' },
    { t: 'The Impact of AI on Developer Productivity: Evidence from GitHub Copilot', a: 'Peng et al.', y: 2023, e: '55.8% faster' },
  ],
};
