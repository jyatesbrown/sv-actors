"""Limits and defaults for this Actor. Values chosen from the cost measurements in docs/cost_table.md."""

from sv_core.limits import GB, Limits

HARD_LIMITS = Limits(
    max_input_bytes=2 * GB,
    max_output_rows=5_000_000,
    run_timeout_s=900,
    timeout_margin_s=45,
)
DEFAULT_MAX_ROWS = 1_000_000
# Rows written to the dataset as a preview unless writeAllRowsToDataset is on.
PREVIEW_ROWS = 100
SUGGEST_TARGET_ROWS = 100_000
# Upper bound on elements read into memory at once (one block of one variable).
BLOCK_ELEMENTS = 2_000_000
# Upper bound on elements of an auxiliary coordinate (e.g. 2D lat/lon) loaded to build a mask.
MAX_AUX_ELEMENTS = 50_000_000
MAX_ATTR_CHARS = 500
MAX_GLOBAL_ATTRS = 100

EVENT_INSPECT = "file-inspected"
EVENT_CONVERTED = "file-converted"
EVENT_ROWS = "rows-converted"
EVENT_STATS = "stats-computed"
EVENT_DATASET_ROWS = "dataset-rows-written"
DATASET_PUSH_ROWS = 10_000
ROWS_PER_UNIT = 1000
