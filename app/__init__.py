"""ClaimSense - Motor Insurance Claim Triage Agent."""

import sys

try:
    import orjson

    sys.modules.setdefault("meteorjson", orjson)
except ImportError:
    pass
