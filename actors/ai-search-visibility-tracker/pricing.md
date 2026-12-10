# Cost table and pricing (proposed, not yet configured on Apify)

## Status

Not pushed to Apify yet, and no live API calls have been made (the build container cannot reach the provider APIs
and holds no keys). Provider costs below are **list prices checked 2026-12-10**; the per-answer token counts are
**estimates**. Replace them with measured runs before publishing:

1. Push privately: `./scripts/push.sh` from this folder.
2. Add the Actor's own keys as secret environment variables (see "Who pays the providers" below).
3. Run `scripts/run_cost_cases.ps1` (1, 10 and 50 prompts x 4 engines at 256 MB). It writes `cost_runs.json` with run
   time, compute units and `usageTotalUsd`; the run summary in each record also has `apiCostUsd` per engine.

## Who pays the providers

Per engine, per run, the Actor picks the key like this:

1. **The user's own key** (`openaiApiKey`, `perplexityApiKey`, `geminiApiKey`, `dataforseoLogin` + `dataforseoPassword`).
   The user pays the provider directly; the Actor charges `own-key-answer`.
2. Else **the Actor's key**, from Actor environment variables `OPENAI_API_KEY`, `PERPLEXITY_API_KEY`, `GEMINI_API_KEY`,
   `DATAFORSEO_LOGIN` + `DATAFORSEO_PASSWORD` (set as secret in Console > Source > Environment variables). The Actor
   pays the provider and charges that engine's per-answer event.
3. Else the engine is **skipped** for the run (listed in the summary as `enginesSkippedNoKey`). If no selected engine
   has a key, the run fails at once with `INVALID_INPUT` and charges nothing.

So the Actor can launch with no provider spend at all (own keys only), and each engine can be switched to "no key
needed" later just by adding its environment variable. Most Store users will not have four API accounts, so the
no-key engines are what will get usage; own keys are for agencies running volume.

Charging happens per answer, right after the row is pushed, because the provider cost is already spent at that point.
Failed answers (bad key, quota, provider error, time limit) are not charged. Before each call the Actor reserves the
event price against the user's maximum charge (answers in flight count), so it never spends provider money it cannot
bill.

## Provider list prices (2026-12-10)

| Engine | API and default model | List price | Est. cost per answer |
|---|---|---|---|
| ChatGPT | OpenAI Responses API, `gpt-6-luna`, `web_search` tool | $10 per 1,000 search calls + search content tokens at model rates; luna $0.10 in / $0.50 out per 1M tokens | ~$0.011-0.013 (1 search, ~10k input tokens, ~700 output) |
| Perplexity | Agent API (`/v1/agent`), `perplexity/sonar` + `web_search` | Sonar $0.25 in / $2.50 out per 1M tokens + $2.50 per 1,000 `web_search` calls. (Sonar chat completions ended 2026-09-27.) | ~$0.004-0.007; the API returns the exact cost per answer |
| Gemini | Gemini API `generateContent`, `gemini-3.1-flash-lite` + `google_search` | $0.25 in / $1.50 out per 1M tokens; grounding $14 per 1,000 search queries after 5,000 free prompts a month (Gemini 3 family) | ~$0.015-0.03 (1-2 queries); ~$0 inside the free 5,000 |
| Google AI Overview | DataForSEO Google Organic SERP, live, `load_async_ai_overview` | $0.002 live SERP + $0.002 async AI Overview (refunded when the overview was not async) | $0.002-0.004; the API returns the exact cost |

Sources: OpenAI pricing and model pages (developers.openai.com/api/docs/pricing, /models/gpt-6-luna), Perplexity pricing
and Agent API docs (docs.perplexity.ai), Gemini API pricing (ai.google.dev/gemini-api/docs/pricing), DataForSEO pricing
(dataforseo.com/pricing/google-serp/google-organic-serp-api).

Gemini 2.5 Flash-Lite is the other cheap option: $35 per 1,000 grounded prompts flat, but 1,500 free per day. If
measured Gemini 3 costs run high, switching the default model is a one-line change (`DEFAULT_MODELS` in
`src/config.py`).

## Proposed events and prices

| Event | When | Price | Est. provider cost | Est. net after 20% (0.8 x price - cost) |
|---|---|---|---|---|
| `chatgpt-answer` | OK ChatGPT answer on the Actor's key | **$0.03** | ~$0.013 | ~+$0.011 |
| `perplexity-answer` | OK Perplexity answer on the Actor's key | **$0.02** | ~$0.007 | ~+$0.009 |
| `gemini-answer` | OK Gemini answer on the Actor's key | **$0.05** | ~$0.03 (2 queries, past the free tier) | ~+$0.01 |
| `ai-overview-check` | Google SERP checked on the Actor's key, AI Overview shown or not | **$0.01** | ~$0.004 | ~+$0.004 |
| `own-key-answer` | OK answer on the user's own key, any engine | **$0.003** | $0 | ~+$0.0024 |

No start fee. Platform compute is small next to these: requests are I/O bound, about 2-15 s each, 4 in parallel per
engine at 256 MB (estimate ~$0.0001 per answer; to be measured).

`ai-overview-check` is charged even when Google shows no AI Overview for the query, because the SERP was paid for and
"no AI Overview" is itself the answer. The row says `answerShown: false` and still reports the brand's organic rank.

### Risk

The thin line is Gemini past its free tier when a prompt triggers 3+ searches (~$0.045). The summary's per-engine
`apiCostUsd` will show this in the cost runs; raise `gemini-answer` to $0.06 or move to Gemini 2.5 Flash-Lite if
needed.

### Store discount tiers (suggested, after measured runs)

| Apify plan | chatgpt | perplexity | gemini | ai-overview | own-key |
|---|---|---|---|---|---|
| Free, Starter | $0.03 | $0.02 | $0.05 | $0.01 | $0.003 |
| Scale | $0.027 | $0.018 | $0.045 | $0.009 | $0.0027 |
| Business and higher | $0.025 | $0.016 | $0.042 | $0.008 | $0.0025 |

## Competitor prices (Store API, 2026-12-10; details in `competition_check.md`)

Analyzed, web-searched answers on the Store cost $0.012-0.13 each (most $0.05-0.09). Raw answer scrapers are cheaper
($0.003-0.01) but give no brand analysis, or charge $0.20 (Apify's own). These prices sit at the low end for analyzed
answers on the vendors' own APIs.

## Commission formula

> "Your profit is calculated from the following formula: `profit = (0.8 * revenue) - platform costs`"
> (see ../netcdf-inspector-converter/pricing.md)

## Events in code

`src/config.py` (`EVENT_BY_ENGINE`, `EVENT_OWN_KEY`, `LIST_PRICES_USD` for docs only; real prices come from Apify) and
`src/main.py` (`Budget` reserves against the maximum charge; `on_row` pushes then charges one event per OK answer).
