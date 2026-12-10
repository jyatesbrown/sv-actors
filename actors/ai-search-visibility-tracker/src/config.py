"""Limits, engines, events and list prices for the AI search visibility tracker."""

from sv_core.limits import Limits

HARD_LIMITS = Limits(max_output_rows=5_000, run_timeout_s=3600, timeout_margin_s=45)
MAX_PROMPTS = 200
MAX_REPEATS = 5
MAX_TASKS = 1_000  # prompts x engines x repeats
MAX_COMPETITORS = 20
MAX_ALIASES = 10
MAX_PROMPT_CHARS = 700  # DataForSEO keyword limit; also plenty for a question

ENGINES = ("chatgpt", "perplexity", "gemini", "google_ai_overview")
ENGINE_LABELS = {
    "chatgpt": "ChatGPT (OpenAI API, web search)",
    "perplexity": "Perplexity (Sonar, Agent API)",
    "gemini": "Gemini (Gemini API, Google Search grounding)",
    "google_ai_overview": "Google AI Overview (Google SERP via DataForSEO)",
}

OPENAI_URL = "https://api.openai.com/v1/responses"
PERPLEXITY_URL = "https://api.perplexity.ai/v1/agent"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DATAFORSEO_URL = "https://api.dataforseo.com/v3/serp/google/organic/live/advanced"

DEFAULT_MODELS = {
    "chatgpt": "gpt-6-luna",
    "perplexity": "perplexity/sonar",
    "gemini": "gemini-3.1-flash-lite",
    "google_ai_overview": "google-serp",
}

# Keys the Actor itself holds (Actor environment variables, marked secret in Console). When set, users who do not
# give their own key for that engine are served with these and charged the engine's per-answer event.
ENV_KEYS = {
    "chatgpt": ("OPENAI_API_KEY",),
    "perplexity": ("PERPLEXITY_API_KEY",),
    "gemini": ("GEMINI_API_KEY",),
    "google_ai_overview": ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"),
}

# Pay-per-event names. Prices are set in Apify Console; LIST_PRICES_USD mirrors pricing.md for docs and tests.
EVENT_BY_ENGINE = {
    "chatgpt": "chatgpt-answer",
    "perplexity": "perplexity-answer",
    "gemini": "gemini-answer",
    "google_ai_overview": "ai-overview-check",
}
EVENT_OWN_KEY = "own-key-answer"
LIST_PRICES_USD = {
    "chatgpt-answer": 0.03,
    "perplexity-answer": 0.02,
    "gemini-answer": 0.05,
    "ai-overview-check": 0.01,
    EVENT_OWN_KEY: 0.003,
}

# Provider list prices used only for the estimatedApiCostUsd field (USD, checked 2026-12-10; see pricing.md).
# Per 1M tokens (input, output) and per-search fees. Unknown models fall back to None.
TOKEN_PRICES = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (0.50, 2.50),
    "gpt-6.1-sol": (2.00, 10.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-3-flash-preview": (0.50, 3.00),
}
OPENAI_SEARCH_CALL_USD = 0.010
GEMINI3_SEARCH_QUERY_USD = 0.014
GEMINI25_GROUNDED_PROMPT_USD = 0.035
DATAFORSEO_LIVE_USD = 0.002
DATAFORSEO_ASYNC_AIO_USD = 0.002

# Parallel requests per engine.
CONCURRENCY_PER_ENGINE = 4
RETRY_PAUSES_S = (2.0, 5.0, 12.0, 25.0)
REQUEST_TIMEOUT_S = 120.0
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_CITATIONS = 30
CONTEXT_CHARS = 280
