"""Which Fluent the shipped defaults address.

``generation.yaml`` carries a placeholder serial. Set ``FLUENTVIBE_INSTRUMENT``
to your instrument's name (``TECAN,FLUENT,<serial>``, as in the file name of its
FluentControl ``.config``) to compile for it without a saved profile.
"""

from __future__ import annotations

import os
from typing import Any

PLACEHOLDER = "TECAN,FLUENT,0000000000"


def configured_instrument() -> str | None:
    return (os.environ.get("FLUENTVIBE_INSTRUMENT") or "").strip() or None


def apply_instrument(config: dict[str, Any]) -> dict[str, Any]:
    """Put the configured instrument into the device ids of a loaded config."""
    instrument = configured_instrument()
    if instrument:
        for key in ("device", "cga_device", "liha_device"):
            section = config.get(key) or {}
            if PLACEHOLDER in str(section.get("available_id")):
                section["available_id"] = section["available_id"].replace(PLACEHOLDER, instrument)
    return config
