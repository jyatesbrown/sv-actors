# Store listing (draft, not published)

**Title (Store, 69 chars):** AI Search Visibility Tracker: ChatGPT, Perplexity, Gemini, AI Overview

**Short description:** see `.actor/actor.json` (271 chars).

**SEO title (≤ 60 chars):** AI Search Visibility Tracker: ChatGPT, Perplexity, Gemini

**SEO description (≤ 155 chars):** Is your brand named in ChatGPT, Perplexity, Gemini and Google AI Overview answers?
Mentions, rank vs competitors, citations. $0.003-0.05 per answer.

**Categories:** SEO tools; AI; Marketing. Not Open source.

**Tags / search terms:** ai visibility, ai search visibility, llm visibility, brand mentions chatgpt, chatgpt rank
tracker, perplexity rank tracker, gemini brand mentions, ai overview tracker, generative engine optimization, geo,
aeo, answer engine optimization, share of voice, ai citations, llm seo.

Search-term sources: competitor titles in `../competition_check.md`.

### Suggested saved task

"Monthly AI visibility check" with 20 prompts, 3 competitors, all four engines, repeats 1, scheduled monthly.

### Agent / MCP example

Prompt: "Does ChatGPT or Perplexity recommend us for 'best CRM for small real estate teams', and who do they name
instead?"

Agent call: `{"brand": "...", "brandDomains": ["..."], "prompts": ["best CRM for small real estate teams"],
"engines": ["chatgpt", "perplexity"]}` → one row per engine with `brandMentioned`, `brandMentionRank`,
`mentionedBrands`, `citedDomains`.

### MCP Registry

`server.json` is ready (not submitted). Submit only after the Actor is public.
