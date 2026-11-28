"""Lazy-cached historical NAV backfill via MFapi.in (polite local caching)."""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.market_data.models import MFNavHistory, MutualFundScheme
from app.modules.market_data.seed import ensure_reference_data

MFAPI_BASE_URL = "https://api.mfapi.in/mf"


def parse_mfapi_history_payload(payload: dict) -> list[tuple[date, Decimal]]:
    """Validate and parse MFapi JSON `data` array into sorted `(date, Decimal)` pairs."""
    seen: dict[date, Decimal] = {}
    for entry in payload.get("data", []):
        date_str = str(entry.get("date", "")).strip()
        nav_str = str(entry.get("nav", "")).strip()
        try:
            nav_date = datetime.strptime(date_str, "%d-%m-%Y").date()
            nav_val = Decimal(nav_str)
            if nav_val.is_finite() and nav_val > Decimal("0"):
                seen[nav_date] = nav_val
        except (ValueError, InvalidOperation):
            continue
    return sorted(seen.items(), key=lambda item: item[0])


async def ensure_scheme_nav_history(
    session: AsyncSession,
    scheme: MutualFundScheme,
    *,
    force_refresh: bool = False,
) -> list[tuple[date, Decimal]]:
    """Return cached NAV history from PostgreSQL; fetch from MFapi.in only if missing or stale."""
    count_res = await session.execute(
        select(func.count(MFNavHistory.nav_date), func.max(MFNavHistory.nav_date)).where(
            MFNavHistory.scheme_id == scheme.id
        )
    )
    row_count, latest_cached_date = count_res.one()

    needs_fetch = force_refresh or row_count < 30
    if (
        not needs_fetch
        and latest_cached_date is not None
        and scheme.latest_nav_date is not None
        and (scheme.latest_nav_date - latest_cached_date).days > 5
    ):
        needs_fetch = True

    if needs_fetch:
        sources = await ensure_reference_data(session)
        mfapi_source = sources["mfapi_history"]
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(
                    f"{MFAPI_BASE_URL}/{scheme.amfi_scheme_code}",
                    headers={"User-Agent": "ArthaLens/0.1 (Personal Research)"},
                )
                resp.raise_for_status()
                parsed = parse_mfapi_history_payload(resp.json())

            now = datetime.now(UTC)
            rows = [
                {
                    "scheme_id": scheme.id,
                    "nav_date": d,
                    "nav_value": v,
                    "source_id": mfapi_source.id,
                    "fetched_at": now,
                }
                for d, v in parsed
            ]
            for i in range(0, len(rows), 1000):
                stmt = pg_insert(MFNavHistory).values(rows[i : i + 1000])
                stmt = stmt.on_conflict_do_nothing(
                    index_elements=[MFNavHistory.scheme_id, MFNavHistory.nav_date]
                )
                await session.execute(stmt)
            await session.commit()
        except httpx.HTTPError:
            # Resilient degradation: serve whatever is already cached in PostgreSQL!
            await session.rollback()

    res = await session.execute(
        select(MFNavHistory.nav_date, MFNavHistory.nav_value)
        .where(MFNavHistory.scheme_id == scheme.id)
        .order_by(MFNavHistory.nav_date.asc())
    )
    return [(r[0], r[1]) for r in res.all()]
