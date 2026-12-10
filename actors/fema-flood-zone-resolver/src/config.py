"""Limits, sources, events and prices for the FEMA flood zone resolver."""

from sv_core.limits import Limits

HARD_LIMITS = Limits(max_output_rows=2_000, run_timeout_s=3600, timeout_margin_s=45)
MAX_LOCATIONS = 1000

NFHL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer"
GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
GEOCODER_BENCHMARK = "Public_AR_Current"
MSC_SEARCH = "https://msc.fema.gov/portal/search"

# NFHL layer ids (https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer?f=json).
LAYER_AVAILABILITY = 0
LAYER_LOMR = 1
LAYER_PANELS = 3
LAYER_LIMWA = 19
LAYER_JURISDICTIONS = 22
LAYER_ZONES = 28
LAYER_LOMA = 34
IDENTIFY_LAYERS = (LAYER_ZONES, LAYER_PANELS, LAYER_LOMR, LAYER_JURISDICTIONS, LAYER_AVAILABILITY)

# Distance bands (metres) used to place a location outside the SFHA relative to the nearest SFHA polygon.
SFHA_BANDS_M = (100, 250, 500, 1000)
LOMA_RADIUS_DEFAULT_M = 100
LOMA_RADIUS_MAX_M = 500
LIMWA_RADIUS_M = 150

# Parallel locations per run. FEMA's public server resets bursts of connections, so stay polite.
CONCURRENCY = 4
RETRY_PAUSES_S = (1.0, 3.0, 8.0, 15.0)
REQUEST_TIMEOUT_S = 45.0
MAX_RESPONSE_BYTES = 5 * 1024 * 1024

EVENT_LOCATION = "location-resolved"
