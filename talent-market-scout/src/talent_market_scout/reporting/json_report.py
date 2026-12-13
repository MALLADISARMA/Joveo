"""Validated UTF-8 JSON report export."""

import json
from pathlib import Path

from ..schemas.brief import MarketBrief


def render_json(brief: MarketBrief) -> str:
    validated = MarketBrief.model_validate(brief)
    return json.dumps(
        validated.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )


def write_json_report(brief: MarketBrief, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(render_json(brief) + "\n", encoding="utf-8")
    return destination
