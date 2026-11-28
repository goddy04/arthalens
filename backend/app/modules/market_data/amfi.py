"""Official AMFI NAVAll.txt parser, data gatekeeper, freshness classifier, and batch sync."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.market_data.models import IngestionRun, MutualFundScheme
from app.modules.market_data.seed import ensure_reference_data

AMFI_NAV_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
_CATEGORY_RE = re.compile(r"^(Open Ended|Close Ended|Interval)\s+Schemes\s*\((.+)\)$", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedAmfiRow:
    amfi_scheme_code: str
    isin_growth: str | None
    isin_idcw: str | None
    scheme_name: str
    amc_name: str | None
    sebi_category: str | None
    sebi_sub_category: str | None
    plan_type: str
    option_type: str
    tax_category: str
    latest_nav: Decimal
    latest_nav_date: date


def infer_plan_and_option(scheme_name: str) -> tuple[str, str]:
    lower = scheme_name.lower()
    plan_type = "direct" if "direct" in lower else "regular"
    if "growth" in lower:
        option_type = "growth"
    elif "reinvest" in lower:
        option_type = "idcw_reinvest"
    else:
        option_type = "idcw_payout"
    return plan_type, option_type


def infer_tax_category(sebi_category: str | None, scheme_name: str) -> str:
    combined = f"{sebi_category or ''} {scheme_name}".lower()
    if any(k in combined for k in ("gold", "silver")):
        return "gold_fof"
    if any(k in combined for k in ("overseas", "international", "global", "nasdaq", "s&p 500", "us equity")):
        return "international"
    if any(
        k in combined
        for k in (
            "debt",
            "liquid",
            "overnight",
            "money market",
            "gilt",
            "corporate bond",
            "short duration",
            "ultra short",
            "banking and psu",
            "floater",
            "medium duration",
            "credit risk",
        )
    ):
        return "debt_50aa"
    if "conservative hybrid" in combined or "multi asset" in combined:
        return "hybrid_other"
    if any(
        k in combined
        for k in (
            "equity",
            "elss",
            "index",
            "flexi cap",
            "large cap",
            "mid cap",
            "small cap",
            "aggressive hybrid",
            "arbitrage",
            "balanced advantage",
            "focused",
            "value",
            "contra",
        )
    ):
        return "equity_oriented"
    return "hybrid_other"


def classify_nav_freshness(nav_date: date | None, *, today: date | None = None) -> str:
    """Distinguish current vs delayed vs stale mutual fund NAVs (accounts for weekends)."""
    if nav_date is None:
        return "stale"
    ref = today or date.today()
    age_days = (ref - nav_date).days
    if age_days <= 3:
        return "current"
    if age_days <= 7:
        return "delayed"
    return "stale"


def parse_amfi_nav_text(raw_text: str, *, max_valid_date: date | None = None) -> tuple[list[ParsedAmfiRow], int]:
    """Parse AMFI NAVAll.txt with strict Data Gatekeeper validation.

    Returns `(valid_rows, rejected_count)`. Never silently fabricates NAVs.
    """
    valid: list[ParsedAmfiRow] = []
    rejected = 0
    current_category: str | None = None
    current_sub_category: str | None = None
    current_amc: str | None = None
    cutoff_date = max_valid_date or date.today()

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if ";" not in line:
            cat_match = _CATEGORY_RE.match(line)
            if cat_match:
                inside = cat_match.group(2).strip()
                if " - " in inside:
                    major, sub = inside.split(" - ", 1)
                    current_category = major.strip()
                    current_sub_category = sub.strip()
                else:
                    current_category = inside
                    current_sub_category = inside
            elif not line.lower().startswith("scheme code"):
                current_amc = line
            continue

        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 6 or parts[0].lower() == "scheme code":
            continue

        if len(parts) >= 8:
            scheme_code, isin1, isin2, scheme_name, plan_col, option_col, nav_str, date_str = parts[:8]
            plan_type, option_type = infer_plan_and_option(f"{plan_col} {option_col} {scheme_name}")
        else:
            scheme_code, isin1, isin2, scheme_name, nav_str, date_str = parts[:6]
            plan_type, option_type = infer_plan_and_option(scheme_name)

        if not scheme_code.isdigit() or not scheme_name:
            rejected += 1
            continue

        try:
            nav_val = Decimal(nav_str)
            if not nav_val.is_finite() or nav_val <= Decimal("0"):
                rejected += 1
                continue
        except (InvalidOperation, ValueError):
            rejected += 1
            continue

        try:
            parsed_date = datetime.strptime(date_str, "%d-%b-%Y").date()
        except ValueError:
            rejected += 1
            continue

        # Reject corrupted future dates (> 1 day ahead for IST timezone tolerance)
        if (parsed_date - cutoff_date).days > 1:
            rejected += 1
            continue

        tax_cat = infer_tax_category(current_sub_category or current_category, scheme_name)

        valid.append(
            ParsedAmfiRow(
                amfi_scheme_code=scheme_code,
                isin_growth=isin1 if isin1 and isin1 != "-" else None,
                isin_idcw=isin2 if isin2 and isin2 != "-" else None,
                scheme_name=scheme_name[:300],
                amc_name=current_amc[:160] if current_amc else None,
                sebi_category=current_category[:120] if current_category else None,
                sebi_sub_category=current_sub_category[:120] if current_sub_category else None,
                plan_type=plan_type,
                option_type=option_type,
                tax_category=tax_cat,
                latest_nav=nav_val,
                latest_nav_date=parsed_date,
            )
        )

    return valid, rejected


async def sync_amfi_nav_master(
    session: AsyncSession,
    *,
    raw_text_override: str | None = None,
) -> dict[str, int | str]:
    """Fetch official AMFI NAVAll.txt (or use test override) and batch-upsert schemes."""
    sources = await ensure_reference_data(session)
    amfi_source = sources["amfi_nav"]

    run = IngestionRun(
        source_id=amfi_source.id,
        pipeline_name="amfi_daily_nav",
        status="running",
    )
    session.add(run)
    await session.flush()

    try:
        if raw_text_override is not None:
            raw_text = raw_text_override
        else:
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                resp = await client.get(AMFI_NAV_URL, headers={"User-Agent": "ArthaLens/0.1 (Personal Research)"})
                resp.raise_for_status()
                raw_text = resp.text

        rows, rejected = parse_amfi_nav_text(raw_text)
        now = datetime.now(UTC)

        # Deduplicate by scheme code (keep latest occurrence if AMFI lists duplicates)
        deduped = {r.amfi_scheme_code: r for r in rows}
        values = [
            {
                "amfi_scheme_code": r.amfi_scheme_code,
                "isin_growth": r.isin_growth,
                "isin_idcw": r.isin_idcw,
                "scheme_name": r.scheme_name,
                "amc_name": r.amc_name,
                "sebi_category": r.sebi_category,
                "sebi_sub_category": r.sebi_sub_category,
                "plan_type": r.plan_type,
                "option_type": r.option_type,
                "tax_category": r.tax_category,
                "latest_nav": r.latest_nav,
                "latest_nav_date": r.latest_nav_date,
                "source_id": amfi_source.id,
                "is_active": True,
                "fetched_at": now,
            }
            for r in deduped.values()
        ]

        # Batch upsert 1,000 schemes at a time for fast PostgreSQL performance
        batch_size = 1000
        for i in range(0, len(values), batch_size):
            chunk = values[i : i + batch_size]
            stmt = pg_insert(MutualFundScheme).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[MutualFundScheme.amfi_scheme_code],
                set_={
                    "isin_growth": stmt.excluded.isin_growth,
                    "isin_idcw": stmt.excluded.isin_idcw,
                    "scheme_name": stmt.excluded.scheme_name,
                    "amc_name": stmt.excluded.amc_name,
                    "sebi_category": stmt.excluded.sebi_category,
                    "sebi_sub_category": stmt.excluded.sebi_sub_category,
                    "plan_type": stmt.excluded.plan_type,
                    "option_type": stmt.excluded.option_type,
                    "tax_category": stmt.excluded.tax_category,
                    "latest_nav": stmt.excluded.latest_nav,
                    "latest_nav_date": stmt.excluded.latest_nav_date,
                    "source_id": stmt.excluded.source_id,
                    "is_active": True,
                    "fetched_at": stmt.excluded.fetched_at,
                },
            )
            await session.execute(stmt)

        run.status = "success" if values else "partial"
        run.records_processed = len(values)
        run.records_failed = rejected
        run.completed_at = datetime.now(UTC)
        await session.commit()
        return {
            "status": run.status,
            "schemes_upserted": len(values),
            "rows_rejected": rejected,
        }
    except Exception as exc:
        run.status = "failed"
        run.error_summary = str(exc)[:500]
        run.completed_at = datetime.now(UTC)
        await session.commit()
        raise
