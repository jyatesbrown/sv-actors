# Discovery baseline (before listing)

Date: 2026-12-10. Store searches where this Actor should appear once public, with today's top 5 (Store search API,
`/v2/store?search=...&limit=5`):

| Query | Top 5 today |
|---|---|
| ai visibility | `trakk/ahrefs-seo-scraper`, `pro100chok/ahrefs-seo-tools`, `radeance/ahrefs-scraper`, `trakk/similarweb-scraper`, `hyperbach/ai-search-answers` |
| llm visibility | `trakk/ahrefs-seo-scraper`, `pro100chok/ahrefs-seo-tools`, `hyperbach/ai-search-answers`, `radeance/ahrefs-scraper`, `apify/chatgpt-search-scraper` |
| ai search tracker | `doesaiknow/ai-brand-visibility-tracker-chatgpt-perplexity-gemini`, `santhej/ai-rank-tracker-pro`, `piotrv1001/aliexpress-listings-scraper`, `zaiq/ai-answer-tracker`, `memo23/apify-linkedin-search-results-scraper` |
| brand mentions chatgpt | `scraper_one/facebook-posts-search`, `clearpath/reddit-search-scraper`, `harshmaur/reddit-scraper-pro`, `hyperbach/ai-search-answers`, `scraper_one/x-posts-search` |
| generative engine optimization | `lofomachines/microsoft-copilot-responses-scraper`, `chazee/ai-visibility-monitor`, `fayoussef/seo-geo-aeo-audit`, `lofomachines/geo-technical-audit`, `scrape.badger/google-ai-mode-scraper` |
| ai overview tracker | `apify/google-search-scraper`, `scrape.badger/google-search-scraper`, `apify/google-ai-overviews-scraper`, `hyperbach/ai-search-answers`, `santhej/ai-rank-tracker-pro` |

Store search ranks by popularity more than by title match, so a new Actor starts low; dedicated trackers rank below
big SEO scrapers even for "ai visibility". Re-run the same searches 7 and 30 days after listing and record the rank of
`ai-search-visibility-tracker`.
