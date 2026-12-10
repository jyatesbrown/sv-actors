# AI Search Visibility Tracker: ChatGPT, Perplexity, Gemini, AI Overview

Give your brand, your competitors and the questions your buyers ask. The Actor asks every question on **ChatGPT**,
**Perplexity**, **Gemini** and **Google AI Overview**, and tells you, answer by answer, whether your brand was named,
where it ranked against your competitors, its position in any list, the sentence it appeared in, which sources the
answer cited, and whether your own site was one of them. A run summary gives your mention rate per engine, share of
voice against competitors and the domains AI answers cite most.

Answers come from the vendors' **official APIs** (OpenAI Responses API with web search, Perplexity Sonar, Gemini with
Google Search grounding) and from Google results pages for AI Overviews. No browser automation, no logins, no
captchas.

## What it does

- **Mentioned or not**, per answer: brand name, aliases and your domains all count. Matching ignores case and treats
  "Acme Projects", "acme-projects" and "AcmeProjects.io" sensibly; a URL inside a link does not count as a mention.
- **Rank among competitors**: 1 if your brand is the first tracked brand named, 2 if second, and so on.
- **List position**: when the answer is a list ("1. Asana 2. Trello ..."), your position in it.
- **Context**: the sentence where your brand is first named, so you can see how it is described.
- **Citations**: every source the answer cites, in order, with domain, plus whether one is your site and at what
  rank. Gemini's redirect links are resolved to the real page.
- **Google organic rank** next to the AI Overview: from the same results page, so you see both at once.
- **Competitors**: the same fields for up to 20 competitors on every row.
- **Repeats**: AI answers change between runs. Ask each prompt up to 5 times to get a steadier mention rate.
- **Location**: country, region and city for ChatGPT's web search and Google's results.
- **Honest statuses**: bad keys, used-up quotas, provider errors and time limits are reported per row and not charged.

## Input

| Field | Required | Description |
|---|---|---|
| `brand` | yes | Your brand as people write it, e.g. `Acme Projects` |
| `brandDomains` | no | Your domains, e.g. `["acmeprojects.io"]`, to detect citations of your site and Google organic rank |
| `brandAliases` | no | Other names that count as a mention |
| `competitors` | no | Up to 20: `"Name"` or `"Name \| domain.com"` (more `\|` parts for aliases or extra domains) |
| `prompts` | yes | Up to 200 questions, asked as written. For Google, the prompt is the search query |
| `engines` | no | Any of `chatgpt`, `perplexity`, `gemini`, `google_ai_overview` (default: all four) |
| `repeats` | no | 1-5 answers per prompt and engine (default 1) |
| `country`, `region`, `city` | no | Location for ChatGPT web search and Google (default `US`) |
| `language` | no | Google results language (default `en`) |
| `googleLocation` | no | Exact Google location, e.g. `Austin,Texas,United States` |
| `includeAnswerText` | no | Keep the full answer text in each row (default `true`) |
| `openaiApiKey`, `perplexityApiKey`, `geminiApiKey`, `dataforseoLogin` + `dataforseoPassword` | no | Your own keys (see Pricing) |

```json
{
  "brand": "Acme Projects",
  "brandDomains": ["acmeprojects.io"],
  "competitors": ["Asana | asana.com", "Trello | trello.com", "monday.com | monday.com"],
  "prompts": [
    "best project management software for small teams",
    "trello alternatives for agencies"
  ],
  "engines": ["chatgpt", "perplexity", "gemini", "google_ai_overview"],
  "repeats": 1
}
```

Up to 1,000 answers per run (prompts x engines x repeats).

## Output

One dataset row per answer. Example (shortened; from the test data, not a live answer):

```json
{
  "prompt": "best project management software for small teams",
  "engine": "chatgpt",
  "model": "gpt-6-luna",
  "keySource": "actor",
  "status": "OK",
  "chargedEvent": "chatgpt-answer",
  "answerShown": true,
  "brand": "Acme Projects",
  "brandMentioned": true,
  "brandMentionCount": 1,
  "brandMentionRank": 3,
  "brandListPosition": 3,
  "brandCited": true,
  "brandCitationRank": 2,
  "brandContext": "**Acme Projects** - a newer option with built-in time tracking and client portals.",
  "mentionedBrands": ["Asana", "Trello", "Acme Projects"],
  "competitors": [
    {"name": "Asana", "mentioned": true, "mentionCount": 1, "mentionRank": 1, "listPosition": 1, "cited": true,
     "citationRank": 1, "organicRank": null, "context": "**Asana** - flexible boards and timelines, free for up to 10 users."}
  ],
  "citations": [
    {"rank": 1, "url": "https://asana.com/pricing", "title": "Asana pricing", "domain": "asana.com"},
    {"rank": 2, "url": "https://www.acmeprojects.io/features", "title": "Acme Projects features", "domain": "acmeprojects.io"}
  ],
  "citedDomains": ["asana.com", "acmeprojects.io", "zapier.com"],
  "searchQueries": ["best project management software small teams 2026"],
  "answerText": "Here are strong picks for small teams: ...",
  "apiCostUsd": 0.011, "apiCostIsEstimate": true,
  "retrievedAt": "2026-12-10T18:00:00Z"
}
```

The run summary (key-value store record `OUTPUT`) has, per engine, `brandMentionRate`, `brandCitationRate`,
`brandAvgMentionRank`, `brandAvgListPosition` and `mentionRateByBrand`; plus overall `shareOfVoice`,
`topCitedDomains`, `brandByPrompt` (which engines named you for each prompt), statuses and charged events.

| Status | Meaning | Charged |
|---|---|---|
| `OK` | Answer received and analyzed (for Google: results page checked, with or without an AI Overview) | yes |
| `KEY_INVALID` | The provider refused the key; the rest of that engine's answers are not attempted | no |
| `QUOTA_EXCEEDED` | The key's credit or quota is used up | no |
| `ENGINE_ERROR` | The provider failed after retries, or gave no answer | no |
| `SKIPPED_TIMEOUT` | The run's time limit came first | no |
| `SKIPPED_CHARGE_LIMIT` | Your maximum charge for the run came first | no |

## API answers vs the apps

The ChatGPT, Perplexity and Gemini rows are answers from each vendor's API with web search on, not screenshots of
the consumer apps. The apps add personalization, memory and their own system prompts, so an app user can see a
different answer, and every engine varies from one ask to the next. Use the numbers as a consistent, repeatable
measure over time (same prompts, same settings, monthly), and use `repeats` to smooth out variation.

Google AI Overview rows are read from real Google results pages for the prompt as a search query, through DataForSEO.

## Pricing

Pay per answer. Nothing is charged for failed answers, and there is no start fee.

| Event | Price |
|---|---|
| ChatGPT answer (no key needed) | $0.03 |
| Perplexity answer (no key needed) | $0.02 |
| Gemini answer (no key needed) | $0.05 |
| Google AI Overview check (no key needed) | $0.01 |
| Any answer with **your own API key** | $0.003 |

**Bring your own keys** to pay OpenAI, Perplexity, Google or DataForSEO directly at their API prices; the Actor then
charges only $0.003 per answer for the analysis. Keys are stored encrypted by Apify, used only for that run's
requests, and never written to the output or logs. You can mix: your own OpenAI key, and the Actor's keys for the
rest. Engines without a key on either side are skipped and listed in the summary.

Example: 20 prompts x 4 engines with no keys = 20 x ($0.03 + $0.02 + $0.05 + $0.01) = $2.20.

Your run's maximum charge is respected: the Actor stops asking before it would go over, and rows it did not ask are
marked `SKIPPED_CHARGE_LIMIT`.

## Tips

- Write prompts the way buyers ask, not the way you would search for yourself: "best CRM for a 5 person real estate
  team" rather than "Acme CRM".
- Track the same prompt set monthly with a saved task and compare the summaries.
- Add your domains: citation of your own pages is often the earliest sign that AI answers are picking you up.
- Set `country`/`region`/`city` for local businesses; ChatGPT's web search and Google both localize.

## Limits

- Up to 200 prompts, 20 competitors and 1,000 answers per run.
- Brand detection is text matching: a brand with a very common name ("Notion", "Apple") can match unrelated uses.
  Use a more specific alias and your domain when that happens.
- Gemini is not location-targeted through its API.
