"""Trial metrics behind `X-Admin-Token` (`/admin/*`). T25.

Routes carry their full path; main.py includes this router with no prefix.
"""

import secrets
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from pydantic.alias_generators import to_camel
from sqlalchemy import text

from app.config import get_settings
from app.db.session import DbSession
from app.errors import AppError

router = APIRouter()

# Response key -> query on a view from migration 0002, oldest first.
METRIC_QUERIES = {
    "reuseWeekly": "SELECT * FROM metrics_reuse_weekly ORDER BY week",
    "paperBuildTime": "SELECT * FROM metrics_paper_build_time ORDER BY first_export_at",
    "editsBeforeApprove": "SELECT * FROM metrics_edits_before_approve ORDER BY approved_at",
    "activeDaysWeekly": "SELECT * FROM metrics_active_days_weekly ORDER BY week",
    # Prices are settings, so the cost is added here. Cache writes cost 1.25 × input (A20).
    "costDaily": """
        SELECT *,
               round((input_tokens * CAST(:price_input AS numeric)
                      + cache_creation_input_tokens * CAST(:price_input AS numeric) * 1.25
                      + cache_read_input_tokens * CAST(:price_cache_read AS numeric)
                      + output_tokens * CAST(:price_output AS numeric)) / 1000000, 4) AS cost_usd
        FROM metrics_cost_daily
        ORDER BY day
    """,
}


async def require_admin_token(
    x_admin_token: Annotated[str | None, Header()] = None,
) -> None:
    """401 unless `X-Admin-Token` equals `ADMIN_TOKEN` (A11).

    With no `ADMIN_TOKEN` set, nobody gets in.
    """
    expected = get_settings().ADMIN_TOKEN
    if not expected or not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise AppError(401, "bad_admin_token", "A valid X-Admin-Token header is needed.")


def _json_value(value: Any) -> Any:
    # Pydantic would send Decimal as a string; these are measurements, so send numbers.
    return float(value) if isinstance(value, Decimal) else value


@router.get("/admin/metrics", dependencies=[Depends(require_admin_token)])
async def metrics(session: DbSession) -> dict[str, list[dict[str, Any]]]:
    settings = get_settings()
    prices = {
        "price_input": settings.PRICE_INPUT_PER_MTOK,
        "price_output": settings.PRICE_OUTPUT_PER_MTOK,
        "price_cache_read": settings.PRICE_CACHE_READ_PER_MTOK,
    }
    result: dict[str, list[dict[str, Any]]] = {}
    for key, sql in METRIC_QUERIES.items():
        rows = await session.execute(text(sql), prices if key == "costDaily" else {})
        result[key] = [
            {to_camel(column): _json_value(value) for column, value in row.items()}
            for row in rows.mappings()
        ]
    return result
