"""Limits, events and prices for the gridded point extractor."""

from sv_core.limits import GB, Limits

HARD_LIMITS = Limits(
    max_input_bytes=2 * GB,
    max_output_rows=500_000,
    run_timeout_s=900,
    timeout_margin_s=45,
    small_result_rows=500_000,
)
MAX_POINTS = 500
MAX_TIMESTAMPS = 1000
# Upper bound on grid values fetched in one run (all subset requests together).
MAX_FETCH_ELEMENTS = 25_000_000
# Cells per tile edge: points whose cells fall in the same tile share one subset request.
TILE = 16
# Two time runs of one tile are merged when the skipped steps would cost fewer values than this.
MERGE_ELEMENTS = 20_000
# Parallel subset requests per run (polite to public ERDDAP / THREDDS servers).
CONCURRENCY = 4
MAX_RESPONSE_BYTES = 256 * 1024 * 1024
PUSH_BATCH = 5000

METHODS = ("nearest", "bilinear")
FORMATS = ("json", "csv")

EVENT_POINTS = "points-extracted"
EVENT_RUN = "run-completed"
VALUES_PER_UNIT = 10
