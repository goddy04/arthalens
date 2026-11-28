"""Idempotent seed data for official data sources and Indian mutual fund tax rules."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.market_data.models import DataSource, TaxRuleConfig

DEFAULT_DATA_SOURCES = [
    {
        "code": "amfi_nav",
        "name": "AMFI India Official Daily NAV (NAVAll.txt)",
        "source_type": "official_primary",
        "license_scope": "personal_non_commercial",
        "expected_refresh_hours": 24,
        "base_url": "https://www.amfiindia.com/spages/NAVAll.txt",
    },
    {
        "code": "mfapi_history",
        "name": "MFapi.in Historical NAV Feed (AMFI Mirror)",
        "source_type": "verified_community",
        "license_scope": "personal_non_commercial",
        "expected_refresh_hours": 24,
        "base_url": "https://api.mfapi.in/mf",
    },
    {
        "code": "amc_disclosure",
        "name": "SEBI-Mandated AMC Monthly Portfolio Disclosure",
        "source_type": "official_primary",
        "license_scope": "open_public",
        "expected_refresh_hours": 720,
        "base_url": "https://www.amfiindia.com",
    },
    {
        "code": "nifty_tri",
        "name": "NSE Indices (Nifty TRI Benchmarks)",
        "source_type": "official_primary",
        "license_scope": "personal_non_commercial",
        "expected_refresh_hours": 168,
        "base_url": "https://www.niftyindices.com",
    },
]

# Post-Budget 2024 / Finance Act rules (configurable rows so future Budgets need only a DB update).
DEFAULT_TAX_RULES = [
    {
        "tax_category": "equity_oriented",
        "effective_from": date(2024, 7, 23),
        "ltcg_holding_months": 12,
        "stcg_rate_pct": Decimal("20.00"),
        "ltcg_rate_pct": Decimal("12.50"),
        "ltcg_annual_exemption_inr": Decimal("125000.00"),
        "taxed_at_slab": False,
        "notes": (
            "Equity-oriented funds (>=65% domestic equity): STCG (<=12m) taxed at 20%; "
            "LTCG (>12m) taxed at 12.5% above ₹1.25 lakh combined annual exemption (FIFO per SIP tranche)."
        ),
    },
    {
        "tax_category": "debt_50aa",
        "effective_from": date(2023, 4, 1),
        "ltcg_holding_months": None,
        "stcg_rate_pct": None,
        "ltcg_rate_pct": None,
        "ltcg_annual_exemption_inr": None,
        "taxed_at_slab": True,
        "notes": (
            "Debt-oriented funds (>65% debt, Section 50AA): Units bought on/after 1 Apr 2023 are "
            "always taxed as STCG at your applicable income tax slab rate regardless of holding period."
        ),
    },
    {
        "tax_category": "gold_fof",
        "effective_from": date(2024, 7, 23),
        "ltcg_holding_months": 24,
        "stcg_rate_pct": None,
        "ltcg_rate_pct": Decimal("12.50"),
        "ltcg_annual_exemption_inr": Decimal("0.00"),
        "taxed_at_slab": False,
        "notes": (
            "Gold Mutual Funds / FoFs (unlisted): Held <=24m taxed at slab rate; "
            "held >24m taxed as LTCG at 12.5% without indexation."
        ),
    },
    {
        "tax_category": "international",
        "effective_from": date(2024, 7, 23),
        "ltcg_holding_months": 24,
        "stcg_rate_pct": None,
        "ltcg_rate_pct": Decimal("12.50"),
        "ltcg_annual_exemption_inr": Decimal("0.00"),
        "taxed_at_slab": False,
        "notes": (
            "International / Overseas Equity FoFs (non-debt): Held <=24m taxed at slab rate; "
            "held >24m taxed as LTCG at 12.5% without indexation (verify fund-specific debt %)."
        ),
    },
    {
        "tax_category": "hybrid_other",
        "effective_from": date(2024, 7, 23),
        "ltcg_holding_months": 24,
        "stcg_rate_pct": None,
        "ltcg_rate_pct": Decimal("12.50"),
        "ltcg_annual_exemption_inr": Decimal("0.00"),
        "taxed_at_slab": False,
        "notes": (
            "Hybrid funds with <65% domestic equity (and <=65% debt): Held <=24m taxed at slab rate; "
            "held >24m taxed at 12.5% without indexation. Verify scheme's exact equity/debt split."
        ),
    },
]


async def ensure_reference_data(session: AsyncSession) -> dict[str, DataSource]:
    """Ensure official DataSource and Indian TaxRuleConfig rows exist (idempotent)."""
    sources_by_code: dict[str, DataSource] = {}
    existing_sources = (await session.execute(select(DataSource))).scalars().all()
    for src in existing_sources:
        sources_by_code[src.code] = src

    for item in DEFAULT_DATA_SOURCES:
        if item["code"] not in sources_by_code:
            src = DataSource(**item)
            session.add(src)
            sources_by_code[item["code"]] = src

    existing_rules = {
        r.tax_category for r in (await session.execute(select(TaxRuleConfig))).scalars().all()
    }
    for rule in DEFAULT_TAX_RULES:
        if rule["tax_category"] not in existing_rules:
            session.add(TaxRuleConfig(**rule))

    await session.flush()
    return sources_by_code
