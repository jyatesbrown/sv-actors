# Competition check: AI Search Visibility Tracker

Date: 2026-12-10. Sources: Apify Store search API (`https://api.apify.com/v2/store?search=...`) and the Actor detail
API (`/v2/acts/{username}~{name}`, `publicActorRunStats30Days`). Searches: `ai visibility`, `brand mentions chatgpt`,
`llm visibility`, `generative engine optimization`, `ai search tracker`, `share of voice ai`.

## Two kinds of Actor

**Raw answer scrapers** (no brand analysis) have the users:

| Actor | Price per answer | Users (total / 30 d) | Fail rate 30 d |
|---|---|---|---|
| `apify/chatgpt-search-scraper` | $0.20 | 1,213 / 425 | 8.4% |
| `hyperbach/ai-search-answers` | $0.01 web (queued), $0.017 live, $0.026 API, $0.13 API with search | 1,504 / 392 | 0.4% |
| `apify/perplexity-search-scraper` | $0.20 | 993 / 387 | 0% |
| `apify/google-ai-overviews-scraper` | $0.003 | 1,132 / 280 | 1.9% |
| `apify/gemini-search-scraper` | $0.20 | 585 / 196 | 6.0% |

**Visibility trackers** (brand mention analysis, like this Actor) are many and small:

| Actor | Price | Users (total / 30 d) | Runs 30 d |
|---|---|---|---|
| `santhej/ai-rank-tracker-pro` | $0.05 per query x platform, $0.25 report | 218 / 28 | 91 |
| `khadinakbar/llm-visibility-tracker` | $0.09 ChatGPT/Claude, $0.05 Perplexity/Gemini | 145 / 13 | 183 |
| `doesaiknow/ai-brand-visibility-tracker-...` | $0.30 per query (fanned out) | 140 / 12 | 39 |
| `zaiq/ai-answer-tracker` | $0.06 per answer | 86 / 35 | 121 |
| `khadinakbar/ai-search-visibility-tracker` | $0.08 per check | 77 / 8 | 110 |
| `chazee/ai-visibility-monitor` | $0.05 per row + $0.01 start | 42 / 3 | - |
| `fayoussef/ai-brand-visibility-tracker` | $0.0019 per row | 39 / 10 | 19 |
| `highbrow_fame/ai-search-visibility-tracker` | per citation record | 26 / 5 | - |
| `cheapapi/ai-search-visibility-tracker` | $0.008-0.05 per answer + $0.06 web search | 22 / 10 | 273 |
| `emoubarak/ai-search-visibility-tracker` | $0.012-0.155 per engine sample + $0.003 analysis ($0.001 BYOK) + $0.20 report | 16 / 2 | 3 |
| `touchrock/ai-share-of-voice` | per answer | 11 / 2 | - |

## Read

- Demand is real (raw scrapers: ~1,700 monthly users combined) but trackers split a small pool; none has over 35
  monthly users. Buyers switch fast to cheap new Actors (hyperbach: 392 monthly users within 8 weeks at $0.01).
- Where this Actor can win: lowest price for an analyzed, web-searched answer from the vendors' own APIs ($0.02-0.05
  vs $0.05-0.13), near-zero failures (no browser scraping), own-key mode at $0.003, list position and citation rank
  per brand, organic rank next to the AI Overview, and a run summary with share of voice. No report fee.
- Gap to watch: raw scrapers read the consumer apps; API answers can differ (see README "API answers vs the apps").
  Some buyers will want the consumer view; hyperbach sells both.
