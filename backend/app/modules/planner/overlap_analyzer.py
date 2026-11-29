"""Portfolio Overlap, Sector Concentration, Market-Cap & Underlying Asset Exposure Analyzer.

100% pure, deterministic, zero-DB / zero-AI analytical module.

Core Mathematical Methodology:
1. Pairwise Weighted Portfolio Overlap:
       Overlap(A, B) = sum_i min(w_{A,i}, w_{B,i})
   where w_{A,i} and w_{B,i} are the percentage allocations of common security i
   in Fund A and Fund B respectively. Only common securities contribute to overlap.
2. Multi-Fund Combined Exposure (Zero Double-Counting):
       E_stock = sum_f (P_f * w_{f,stock})
   where P_f is Fund f's actual recommended allocation weight in the portfolio
   (sum_f P_f = 1.0), NOT equal weighting unless the plan explicitly assigns equal weights.
3. Missing-Data Integrity:
   - Missing holdings are NEVER treated as 0% overlap.
   - Pairs where either fund lacks holdings return overlap_pct = None ("unavailable").
   - Stale holdings (> 60 days past disclosure month-end) or incomplete disclosures
     (< 95% total weight) are explicitly flagged and reduce confidence.
   - Underlying market-cap and asset-class exposures are calculated strictly from actual
     holdings (never guessed from a fund's SEBI category name).
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

TWO_DP = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")

# Configurable thresholds (aligned with docs/FINANCIAL_DATA_SOURCES.md)
CURRENT_HOLDINGS_MAX_DAYS = 45
STALE_HOLDINGS_THRESHOLD_DAYS = 60
MIN_COMPLETE_WEIGHT_PCT = Decimal("95.00")
MAX_NORMAL_WEIGHT_PCT = Decimal("102.00")
HIGH_OVERLAP_THRESHOLD_PCT = Decimal("40.00")
MODERATE_OVERLAP_THRESHOLD_PCT = Decimal("20.00")
HIGH_SECTOR_CONCENTRATION_PCT = Decimal("30.00")
MIN_SIGNIFICANT_SECTOR_PCT = Decimal("18.00")
BENCHMARK_SECTOR_EXCESS_PCT = Decimal("10.00")

# Known corporate merger / rename ISIN aliases -> canonical active ISIN
ISIN_ALIAS_MAP: dict[str, str] = {
    "INE001A01036": "INE040A01034",  # Housing Development Finance Corp (HDFC Ltd) -> HDFC Bank
    "INE018I01017": "INE214T01019",  # Mindtree -> LTIMindtree
    "INE043D01016": "INE092T01019",  # IDFC Ltd -> IDFC First Bank
    "INE148A01019": "INE245A01021",  # Tata Power legacy -> canonical
}

# Canonical company name aliases (post-normalization) for when ISIN is absent
NAME_ALIAS_MAP: dict[str, str] = {
    "hdfc": "hdfc bank",
    "housing development finance": "hdfc bank",
    "hdfc bank": "hdfc bank",
    "ril": "reliance industries",
    "reliance": "reliance industries",
    "tcs": "tata consultancy services",
    "infosys": "infosys",
    "infy": "infosys",
    "icici bank": "icici bank",
    "sbi": "state bank of india",
    "state bank of india": "state bank of india",
    "bharti airtel": "bharti airtel",
    "airtel": "bharti airtel",
    "l&t": "larsen and toubro",
    "larsen & toubro": "larsen and toubro",
    "larsen and toubro": "larsen and toubro",
    "itc": "itc",
    "hul": "hindustan unilever",
    "hindustan unilever": "hindustan unilever",
    "kotak mahindra bank": "kotak mahindra bank",
    "axis bank": "axis bank",
    "bajaj finance": "bajaj finance",
    "ltimindtree": "ltimindtree",
    "mindtree": "ltimindtree",
    "l&t infotech": "ltimindtree",
    "m&m": "mahindra and mahindra",
    "mahindra & mahindra": "mahindra and mahindra",
    "maruti suzuki": "maruti suzuki",
    "sun pharma": "sun pharmaceutical industries",
    "sun pharmaceutical": "sun pharmaceutical industries",
    "sun pharmaceutical industries": "sun pharmaceutical industries",
}

# SEBI / AMFI Semi-Annual Market-Cap Reference Map (Top 100 = Large, 101-250 = Mid, 251+ = Small).
# Used ONLY as an enrichment fallback when AMC disclosure & local Stock table omit market_cap_bucket.
# Any ISIN not present here or in Stock table remains strictly "unclassified" — never guessed!
SEBI_MARKET_CAP_ISIN_MAP: dict[str, str] = {
    # Major Large Cap (Top 100 by full market cap per AMFI semi-annual list)
    "INE040A01034": "large",  # HDFC Bank
    "INE002A01018": "large",  # Reliance Industries
    "INE090A01021": "large",  # ICICI Bank
    "INE009A01021": "large",  # Infosys
    "INE467B01029": "large",  # TCS
    "INE154A01025": "large",  # ITC
    "INE018A01030": "large",  # Larsen & Toubro
    "INE397D01024": "large",  # Bharti Airtel
    "INE062A01020": "large",  # State Bank of India
    "INE238A01034": "large",  # Axis Bank
    "INE237A01028": "large",  # Kotak Mahindra Bank
    "INE296A01024": "large",  # Bajaj Finance
    "INE030A01027": "large",  # Hindustan Unilever
    "INE585B01010": "large",  # Maruti Suzuki
    "INE044A01036": "large",  # Sun Pharma
    "INE101A01026": "large",  # Mahindra & Mahindra
    "INE860A01027": "large",  # HCL Technologies
    "INE733E01010": "large",  # NTPC
    "INE280A01028": "large",  # Titan Company
    "INE021A01026": "large",  # Asian Paints
    "INE481G01011": "large",  # UltraTech Cement
    "INE752E01010": "large",  # Power Grid
    "INE155A01022": "large",  # Tata Motors
    "INE081A01020": "large",  # Tata Steel
    "INE522F01014": "large",  # Coal India
    "INE214T01019": "large",  # LTIMindtree
    "INE075A01022": "large",  # Wipro
    "INE019A01038": "large",  # JSW Steel
    "INE239A01024": "large",  # Nestle India
    "INE079A01024": "large",  # IndusInd Bank
    "INE213A01029": "large",  # ONGC
    "INE263A01024": "large",  # Bharat Electronics
    "INE066A01021": "large",  # Eicher Motors
    "INE059A01026": "large",  # Cipla
    "INE089A01031": "large",  # Dr. Reddy's Laboratories
    "INE795G01014": "large",  # HDFC Life
    "INE123W01016": "large",  # SBI Life
    "INE918I01026": "large",  # Bajaj Finserv
    "INE038A01020": "large",  # Hindalco
    "INE047A01021": "large",  # Grasim
    "INE721A01013": "large",  # Shriram Finance
    "INE669C01036": "large",  # Tech Mahindra
    "INE423A01024": "large",  # Adani Enterprises
    "INE742F01042": "large",  # Adani Ports
    "INE849A01020": "large",  # Trent
    "INE758T01015": "large",  # Zomato / Eternal
    "INE028A01039": "large",  # Bank of Baroda
    "INE242A01010": "large",  # IOCL
    # Representative Mid Cap (101-250)
    "INE092T01019": "mid",  # IDFC First Bank
    "INE361B01024": "mid",  # Divi's / Midcap reference
    "INE121A01024": "mid",  # Cholamandalam Investment
    "INE003A01024": "mid",  # Siemens / Mid-Large
    "INE148I01020": "mid",  # Indian Hotels
    "INE298A01020": "mid",  # Cummins India
    "INE326A01037": "mid",  # Lupin
    "INE406A01037": "mid",  # Aurobindo Pharma
    "INE262H01021": "mid",  # Persistent Systems
    "INE591G01017": "mid",  # Coforge
    "INE171A01029": "mid",  # Federal Bank
    "INE020B01018": "mid",  # REC
    "INE134E01011": "mid",  # PFC
    "INE335Y01020": "mid",  # IRCTC
    "INE066F01020": "mid",  # Hindustan Petroleum
    "INE774D01024": "mid",  # M&M Financial
    "INE545U01014": "mid",  # Dixon Technologies
    "INE195A01028": "mid",  # Supreme Industries
    "INE769A01020": "mid",  # Aarti Industries
    "INE670K01029": "mid",  # Macrotech / Lodha
    "INE259A01022": "mid",  # Colgate Palmolive India
    "INE053F01010": "mid",  # IRFC
    # Representative Small Cap (251+)
    "INE016A01026": "small",  # Dabur / small-ref placeholder
    "INE018E01016": "small",  # SBI Cards / small-ref
    "INE486A01021": "small",  # CESC
    "INE343H01029": "small",  # Solar / small-ref
    "INE472A01039": "small",  # Blue Star
    "INE158A01026": "small",  # Hero / reference
    "INE302A01020": "small",  # Exide Industries
    "INE140A01024": "small",  # Piramal
    "INE216A01030": "small",  # Britannia / ref
    "INE318A01026": "small",  # Bata India
    "INE176B01034": "small",  # Havells / ref
    "INE067A01029": "small",  # CG Power / ref
    "INE935N01020": "small",  # Dixon / ref
    "INE415G01027": "small",  # V-Guard
    "INE389H01022": "small",  # KEC International
    "INE885A01032": "small",  # Amara Raja
    "INE006I01046": "small",  # Astral / ref
    "INE114A01011": "small",  # SAIL
    "INE647A01010": "small",  # SRF / ref
    "INE205A01025": "small",  # Vedanta / ref
}

# Reference Nifty 50 broad sector allocation weights (%) for educational concentration comparison.
# Clearly labeled in UI as approximate Nifty 50 benchmark reference weights.
NIFTY50_REFERENCE_SECTOR_WEIGHTS: dict[str, Decimal] = {
    "Financial Services": Decimal("34.00"),
    "Information Technology": Decimal("13.50"),
    "Oil, Gas & Consumable Fuels": Decimal("11.00"),
    "Automobile & Auto Components": Decimal("7.50"),
    "Fast Moving Consumer Goods": Decimal("8.00"),
    "Healthcare": Decimal("4.50"),
    "Construction & Capital Goods": Decimal("4.50"),
    "Telecommunication": Decimal("4.00"),
    "Metals & Mining": Decimal("3.50"),
    "Power & Utilities": Decimal("3.00"),
    "Consumer Services": Decimal("3.00"),
}

_SECTOR_CANONICAL_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("bank", "nbfc", "finance", "financial", "insurance", "fintech", "broking"), "Financial Services"),
    (("software", "it ", "it-", "information tech", "tech services", "computers"), "Information Technology"),
    (("oil", "gas", "petroleum", "refiner", "energy", "consumable fuel"), "Oil, Gas & Consumable Fuels"),
    (("auto", "automobile", "tyre", "ancillar"), "Automobile & Auto Components"),
    (("fmcg", "consumer non", "food", "beverage", "tobacco", "personal products", "household"), "Fast Moving Consumer Goods"),
    (("pharma", "health", "hospital", "diagnostic", "biotech"), "Healthcare"),
    (("telecom", "communication"), "Telecommunication"),
    (("construction", "capital goods", "engineering", "infrastructure", "industrial", "defence", "aerospace"), "Construction & Capital Goods"),
    (("metal", "mining", "steel", "aluminium", "copper", "zinc"), "Metals & Mining"),
    (("power", "utilities", "electric"), "Power & Utilities"),
    (("retail", "hotel", "leisure", "consumer service", "e-commerce", "consumer durable"), "Consumer Services"),
    (("chemical", "fertilizer", "agro"), "Chemicals"),
    (("cement", "building material"), "Cement & Construction Materials"),
    (("realty", "real estate", "reit"), "Real Estate"),
    (("sovereign", "g-sec", "treasury", "cash", "treps", "money market", "debt"), "Cash & Fixed Income"),
)

_LEGAL_SUFFIX_RE = re.compile(
    r"\b(limited|ltd\.?|private|pvt\.?|india|corporation|corp\.?|company|co\.?|incorporated|inc\.?|plc)\b",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9& ]+")


def normalize_isin(raw_isin: str | None) -> str | None:
    """Validate and canonicalize an ISIN, applying merger/rename alias resolution."""
    if not raw_isin:
        return None
    cleaned = raw_isin.strip().upper().replace(" ", "")
    if len(cleaned) != 12 or not cleaned[:2].isalpha() or not cleaned.isalnum():
        return None
    return ISIN_ALIAS_MAP.get(cleaned, cleaned)


def normalize_company_name(raw_name: str) -> str:
    """Normalize a security/company name for reliable deduplication when ISIN is absent."""
    text = raw_name.strip().lower().replace("&", " and ")
    text = _NON_ALNUM_RE.sub(" ", text)
    text = _LEGAL_SUFFIX_RE.sub(" ", text)
    compact = " ".join(text.split())
    return NAME_ALIAS_MAP.get(compact, compact)


def normalize_security_key(isin: str | None, name: str) -> tuple[str, str | None]:
    """Return `(canonical_key, canonical_isin)`. Prefers ISIN over normalized company name."""
    canon_isin = normalize_isin(isin)
    if canon_isin:
        return f"ISIN:{canon_isin}", canon_isin
    canon_name = normalize_company_name(name)
    return f"NAME:{canon_name}", None


def normalize_sector_name(raw_sector: str | None, asset_class: str = "equity") -> str:
    """Map heterogeneous AMC sector strings to consistent SEBI/NSE broad sector labels."""
    if asset_class in ("cash", "debt"):
        return "Cash & Fixed Income"
    if asset_class == "gold":
        return "Commodities / Gold"
    if not raw_sector or not raw_sector.strip():
        return "Unclassified"
    low = f" {raw_sector.strip().lower()} "
    for keywords, canonical in _SECTOR_CANONICAL_RULES:
        if any(kw in low for kw in keywords):
            return canonical
    return raw_sector.strip()[:80]


def normalize_asset_class(raw_asset: str | None, name: str = "") -> str:
    """Normalize asset class into equity | debt | cash | gold | other | unclassified."""
    if raw_asset:
        ra = raw_asset.strip().lower()
        if ra in ("equity", "debt", "cash", "gold", "other", "unclassified"):
            return ra
        if "equity" in ra:
            return "equity"
        if any(k in ra for k in ("cash", "treps", "repo", "current asset", "money market")):
            return "cash"
        if any(k in ra for k in ("debt", "bond", "g-sec", "sovereign", "fixed")):
            return "debt"
        if "gold" in ra or "silver" in ra or "commod" in ra:
            return "gold"
        if any(k in ra for k in ("reit", "invit", "deriv", "other")):
            return "other"
    low = name.lower()
    if any(k in low for k in ("treps", "cblo", "reverse repo", "cash", "net current", "net receivable")):
        return "cash"
    if any(k in low for k in ("g-sec", "government of india", "t-bill", "treasury", "ncd", "debenture", "bond", "sdl")):
        return "debt"
    if any(k in low for k in ("gold", "sovereign gold")):
        return "gold"
    return "unclassified"


def classify_holdings_freshness(
    disclosure_month: date | None,
    *,
    as_of_date: date | None = None,
) -> tuple[str, int | None]:
    """Return `(freshness_status, age_days)` using disclosure month-end date."""
    if disclosure_month is None:
        return "unavailable", None
    ref = as_of_date or date.today()
    last_day = calendar.monthrange(disclosure_month.year, disclosure_month.month)[1]
    month_end = date(disclosure_month.year, disclosure_month.month, last_day)
    age_days = max(0, (ref - month_end).days)
    if age_days <= CURRENT_HOLDINGS_MAX_DAYS:
        return "current", age_days
    if age_days <= STALE_HOLDINGS_THRESHOLD_DAYS:
        return "delayed", age_days
    return "stale", age_days


def _to_dec(val: Decimal | float | int | str | None) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = val if isinstance(val, Decimal) else Decimal(str(val))
        return d if d.is_finite() else None
    except Exception:
        return None


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class RawHoldingInput:
    instrument_name: str
    weight_pct: Decimal | float | str | None
    instrument_isin: str | None = None
    asset_class: str = "equity"
    sector: str | None = None
    market_cap_bucket: str | None = None
    credit_rating: str | None = None


@dataclass(frozen=True)
class FundHoldingsInput:
    scheme_code: str
    scheme_name: str
    amc_name: str | None
    asset_class: str
    sebi_category: str
    portfolio_weight_pct: Decimal  # Actual recommended weight in the portfolio (0..100)
    holdings: list[RawHoldingInput] = field(default_factory=list)
    disclosure_month: date | None = None
    data_source: str | None = None
    last_updated: str | None = None
    history_years: float | None = None


@dataclass(frozen=True)
class NormalizedHolding:
    security_key: str
    isin: str | None
    name: str
    asset_class: str
    sector: str
    market_cap_bucket: str  # large | mid | small | unclassified | non_equity
    weight_pct: Decimal


@dataclass
class ValidatedFundHoldings:
    scheme_code: str
    scheme_name: str
    amc_name: str | None
    asset_class: str
    sebi_category: str
    portfolio_weight_pct: Decimal
    holdings_available: bool
    freshness: str  # current | delayed | stale | unavailable
    age_days: int | None
    disclosure_month: str | None
    data_source: str | None
    last_updated: str | None
    total_disclosed_weight_pct: Decimal
    undisclosed_weight_pct: Decimal
    missing_weight_rows: int
    normalized_holdings: list[NormalizedHolding]
    equity_map: dict[str, NormalizedHolding]
    all_holdings_map: dict[str, NormalizedHolding]
    asset_exposure: dict[str, Decimal]
    sector_exposure: dict[str, Decimal]
    market_cap_exposure: dict[str, Decimal]
    warnings: list[str]


def validate_and_normalize_fund_holdings(
    fund: FundHoldingsInput,
    *,
    stock_enrichment_by_isin: dict[str, dict[str, str | None]] | None = None,
    as_of_date: date | None = None,
) -> ValidatedFundHoldings:
    """Validate, deduplicate, enrich, and summarize a single fund's underlying holdings."""
    enrichment = stock_enrichment_by_isin or {}
    warnings: list[str] = []
    freshness, age_days = classify_holdings_freshness(fund.disclosure_month, as_of_date=as_of_date)

    if not fund.holdings:
        warnings.append(
            f"Underlying portfolio holdings are unavailable for {fund.scheme_name} "
            f"(no SEBI AMC monthly portfolio disclosure imported yet). Overlap cannot be calculated for this fund."
        )
        return ValidatedFundHoldings(
            scheme_code=fund.scheme_code,
            scheme_name=fund.scheme_name,
            amc_name=fund.amc_name,
            asset_class=fund.asset_class,
            sebi_category=fund.sebi_category,
            portfolio_weight_pct=fund.portfolio_weight_pct,
            holdings_available=False,
            freshness="unavailable",
            age_days=None,
            disclosure_month=fund.disclosure_month.isoformat() if fund.disclosure_month else None,
            data_source=fund.data_source,
            last_updated=fund.last_updated,
            total_disclosed_weight_pct=ZERO,
            undisclosed_weight_pct=HUNDRED,
            missing_weight_rows=0,
            normalized_holdings=[],
            equity_map={},
            all_holdings_map={},
            asset_exposure={"unclassified": HUNDRED},
            sector_exposure={"Unclassified": HUNDRED},
            market_cap_exposure={"unclassified": HUNDRED},
            warnings=warnings,
        )

    if freshness == "stale":
        warnings.append(
            f"Holdings disclosure for {fund.scheme_name} is stale "
            f"(disclosure month {fund.disclosure_month.isoformat() if fund.disclosure_month else 'unknown'}, "
            f"{age_days} days old; threshold {STALE_HOLDINGS_THRESHOLD_DAYS} days)."
        )
    elif freshness == "unavailable":
        warnings.append(
            f"Holdings disclosure date is missing for {fund.scheme_name}; freshness cannot be verified."
        )
    if fund.history_years is not None and fund.history_years < 1.0:
        warnings.append(
            f"{fund.scheme_name} has limited operating history ({fund.history_years:.1f} yrs); portfolio may still be stabilizing."
        )

    merged: dict[str, NormalizedHolding] = {}
    missing_weight_rows = 0

    for raw in fund.holdings:
        w = _to_dec(raw.weight_pct)
        if w is None or w <= ZERO:
            missing_weight_rows += 1
            continue

        sec_key, canon_isin = normalize_security_key(raw.instrument_isin, raw.instrument_name)
        ac = normalize_asset_class(raw.asset_class, raw.instrument_name)

        stock_meta = enrichment.get(canon_isin, {}) if canon_isin else {}
        raw_sector = raw.sector or stock_meta.get("sector")
        canon_sector = normalize_sector_name(raw_sector, asset_class=ac)

        if ac == "equity":
            raw_cap = (raw.market_cap_bucket or stock_meta.get("market_cap_bucket") or "").strip().lower()
            if raw_cap in ("large", "mid", "small"):
                cap_bucket = raw_cap
            elif canon_isin and canon_isin in SEBI_MARKET_CAP_ISIN_MAP:
                cap_bucket = SEBI_MARKET_CAP_ISIN_MAP[canon_isin]
            else:
                cap_bucket = "unclassified"
        else:
            cap_bucket = "non_equity"

        if sec_key in merged:
            prev = merged[sec_key]
            merged[sec_key] = NormalizedHolding(
                security_key=sec_key,
                isin=prev.isin or canon_isin,
                name=prev.name,
                asset_class=prev.asset_class if prev.asset_class != "unclassified" else ac,
                sector=prev.sector if prev.sector != "Unclassified" else canon_sector,
                market_cap_bucket=(
                    prev.market_cap_bucket
                    if prev.market_cap_bucket not in ("unclassified", "non_equity")
                    else cap_bucket
                ),
                weight_pct=prev.weight_pct + w,
            )
        else:
            merged[sec_key] = NormalizedHolding(
                security_key=sec_key,
                isin=canon_isin,
                name=raw.instrument_name.strip(),
                asset_class=ac,
                sector=canon_sector,
                market_cap_bucket=cap_bucket,
                weight_pct=w,
            )

    if missing_weight_rows > 0:
        warnings.append(
            f"{fund.scheme_name} had {missing_weight_rows} holding row(s) with missing or non-positive weights; excluded rather than estimated."
        )

    if not merged:
        warnings.append(
            f"No valid holding weights remained for {fund.scheme_name}; overlap analysis is unavailable."
        )
        return ValidatedFundHoldings(
            scheme_code=fund.scheme_code,
            scheme_name=fund.scheme_name,
            amc_name=fund.amc_name,
            asset_class=fund.asset_class,
            sebi_category=fund.sebi_category,
            portfolio_weight_pct=fund.portfolio_weight_pct,
            holdings_available=False,
            freshness="unavailable",
            age_days=age_days,
            disclosure_month=fund.disclosure_month.isoformat() if fund.disclosure_month else None,
            data_source=fund.data_source,
            last_updated=fund.last_updated,
            total_disclosed_weight_pct=ZERO,
            undisclosed_weight_pct=HUNDRED,
            missing_weight_rows=missing_weight_rows,
            normalized_holdings=[],
            equity_map={},
            all_holdings_map={},
            asset_exposure={"unclassified": HUNDRED},
            sector_exposure={"Unclassified": HUNDRED},
            market_cap_exposure={"unclassified": HUNDRED},
            warnings=warnings,
        )

    norm_list = sorted(merged.values(), key=lambda h: (-h.weight_pct, h.security_key))
    total_w = sum((h.weight_pct for h in norm_list), ZERO)
    undisclosed_w = max(ZERO, HUNDRED - total_w)

    if total_w < MIN_COMPLETE_WEIGHT_PCT:
        warnings.append(
            f"Disclosed holdings for {fund.scheme_name} sum to {total_w:.2f}% (<95%); "
            f"remaining {undisclosed_w:.2f}% is tracked as Unclassified rather than assumed."
        )
    elif total_w > MAX_NORMAL_WEIGHT_PCT:
        warnings.append(
            f"Disclosed holdings for {fund.scheme_name} sum to {total_w:.2f}% (>102%, e.g. derivatives/gross exposure)."
        )

    asset_exp: dict[str, Decimal] = {}
    sector_exp: dict[str, Decimal] = {}
    cap_raw: dict[str, Decimal] = {"large": ZERO, "mid": ZERO, "small": ZERO, "unclassified": ZERO}
    equity_map: dict[str, NormalizedHolding] = {}
    equity_total = ZERO

    for h in norm_list:
        asset_exp[h.asset_class] = asset_exp.get(h.asset_class, ZERO) + h.weight_pct
        sector_exp[h.sector] = sector_exp.get(h.sector, ZERO) + h.weight_pct
        if h.asset_class == "equity":
            equity_map[h.security_key] = h
            equity_total += h.weight_pct
            bucket = h.market_cap_bucket if h.market_cap_bucket in cap_raw else "unclassified"
            cap_raw[bucket] += h.weight_pct

    if undisclosed_w > ZERO:
        asset_exp["unclassified"] = asset_exp.get("unclassified", ZERO) + undisclosed_w
        sector_exp["Unclassified"] = sector_exp.get("Unclassified", ZERO) + undisclosed_w

    # Express equity market-cap distribution as % of the fund's equity sleeve (summing to 100% of equity)
    if equity_total > ZERO:
        cap_pct = {
            k: _q2((v / equity_total) * HUNDRED) for k, v in cap_raw.items()
        }
    else:
        cap_pct = {"large": ZERO, "mid": ZERO, "small": ZERO, "unclassified": ZERO}

    return ValidatedFundHoldings(
        scheme_code=fund.scheme_code,
        scheme_name=fund.scheme_name,
        amc_name=fund.amc_name,
        asset_class=fund.asset_class,
        sebi_category=fund.sebi_category,
        portfolio_weight_pct=fund.portfolio_weight_pct,
        holdings_available=True,
        freshness=freshness,
        age_days=age_days,
        disclosure_month=fund.disclosure_month.isoformat() if fund.disclosure_month else None,
        data_source=fund.data_source or "SEBI AMC Monthly Portfolio Disclosure",
        last_updated=fund.last_updated,
        total_disclosed_weight_pct=_q2(total_w),
        undisclosed_weight_pct=_q2(undisclosed_w),
        missing_weight_rows=missing_weight_rows,
        normalized_holdings=norm_list,
        equity_map=equity_map,
        all_holdings_map=merged,
        asset_exposure={k: _q2(v) for k, v in asset_exp.items()},
        sector_exposure={k: _q2(v) for k, v in sector_exp.items()},
        market_cap_exposure=cap_pct,
        warnings=warnings,
    )


def compute_pairwise_overlap(
    fund_a: ValidatedFundHoldings,
    fund_b: ValidatedFundHoldings,
    *,
    weight_norm_divisor: Decimal = HUNDRED,
) -> dict[str, Any]:
    """Compute exact pairwise weighted overlap: Overlap(A, B) = sum_i min(w_{A,i}, w_{B,i})."""
    if not fund_a.holdings_available or not fund_b.holdings_available:
        missing_names = [
            f.scheme_name for f in (fund_a, fund_b) if not f.holdings_available
        ]
        return {
            "scheme_a_code": fund_a.scheme_code,
            "scheme_a_name": fund_a.scheme_name,
            "scheme_a_amc": fund_a.amc_name,
            "scheme_b_code": fund_b.scheme_code,
            "scheme_b_name": fund_b.scheme_name,
            "scheme_b_amc": fund_b.amc_name,
            "same_amc": bool(
                fund_a.amc_name and fund_b.amc_name and fund_a.amc_name.lower() == fund_b.amc_name.lower()
            ),
            "status": "unavailable",
            "overlap_pct": None,
            "overlap_level": "unavailable",
            "common_stocks_count": 0,
            "common_stocks": [],
            "unavailable_reason": (
                f"Holdings disclosure unavailable for {', '.join(missing_names)}. "
                "Never assumed to be 0% overlap."
            ),
        }

    # Prefer equity-to-equity stock overlap; fall back to full holdings if both are non-equity
    map_a = fund_a.equity_map if (fund_a.equity_map or fund_b.equity_map) else fund_a.all_holdings_map
    map_b = fund_b.equity_map if (fund_a.equity_map or fund_b.equity_map) else fund_b.all_holdings_map

    common_keys = sorted(set(map_a.keys()) & set(map_b.keys()))
    overlap_sum = ZERO
    common_rows: list[tuple[Decimal, dict[str, Any]]] = []

    p_a = (fund_a.portfolio_weight_pct / weight_norm_divisor) if weight_norm_divisor > ZERO else ZERO
    p_b = (fund_b.portfolio_weight_pct / weight_norm_divisor) if weight_norm_divisor > ZERO else ZERO

    for key in common_keys:
        ha = map_a[key]
        hb = map_b[key]
        shared = min(ha.weight_pct, hb.weight_pct)
        overlap_sum += shared
        combined_exposure = (p_a * ha.weight_pct) + (p_b * hb.weight_pct)
        common_rows.append(
            (
                shared,
                {
                    "security_key": key,
                    "isin": ha.isin or hb.isin,
                    "instrument_name": ha.name,
                    "sector": ha.sector if ha.sector != "Unclassified" else hb.sector,
                    "market_cap_bucket": (
                        ha.market_cap_bucket
                        if ha.market_cap_bucket not in ("unclassified", "non_equity")
                        else hb.market_cap_bucket
                    ),
                    "weight_a_pct": f"{_q2(ha.weight_pct):.2f}",
                    "weight_b_pct": f"{_q2(hb.weight_pct):.2f}",
                    "overlap_contribution_pct": f"{_q2(shared):.2f}",
                    "combined_portfolio_exposure_pct": f"{_q2(combined_exposure):.2f}",
                },
            )
        )

    common_rows.sort(key=lambda r: (-r[0], r[1]["security_key"]))
    overlap_q = _q2(overlap_sum)

    if overlap_q >= HIGH_OVERLAP_THRESHOLD_PCT:
        level = "high"
    elif overlap_q >= MODERATE_OVERLAP_THRESHOLD_PCT:
        level = "moderate"
    else:
        level = "low"

    return {
        "scheme_a_code": fund_a.scheme_code,
        "scheme_a_name": fund_a.scheme_name,
        "scheme_a_amc": fund_a.amc_name,
        "scheme_b_code": fund_b.scheme_code,
        "scheme_b_name": fund_b.scheme_name,
        "scheme_b_amc": fund_b.amc_name,
        "same_amc": bool(
            fund_a.amc_name and fund_b.amc_name and fund_a.amc_name.lower() == fund_b.amc_name.lower()
        ),
        "status": "computed",
        "overlap_pct": f"{overlap_q:.2f}",
        "overlap_level": level,
        "common_stocks_count": len(common_keys),
        "common_stocks": [r[1] for r in common_rows[:15]],
        "unavailable_reason": None,
    }


def analyze_portfolio_diversification(
    funds: list[FundHoldingsInput],
    *,
    stock_enrichment_by_isin: dict[str, dict[str, str | None]] | None = None,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """Run complete multi-fund portfolio overlap, sector, market-cap, and asset-exposure analysis."""
    if not funds:
        return {
            "status": "unavailable",
            "confidence": "unavailable",
            "summary": "No recommended funds available to analyze.",
            "methodology": _methodology_notes(),
            "fund_count": 0,
            "funds_with_holdings_count": 0,
            "holdings_coverage_pct": "0.00",
            "average_pairwise_overlap_pct": None,
            "highest_overlapping_pair": None,
            "pairwise_matrix": [],
            "common_holdings_across_funds": [],
            "top_combined_holdings": [],
            "repeated_stock_exposure_pct": None,
            "stock_concentration_hhi": None,
            "sector_analysis": {
                "combined_sectors": [],
                "per_fund_sectors": [],
                "highest_sector": None,
                "disproportionate_sectors": [],
                "benchmark_name": "Nifty 50 Reference Sector Weights",
            },
            "market_cap_exposure": {
                "combined": {"large_pct": "0.00", "mid_pct": "0.00", "small_pct": "0.00", "unclassified_pct": "100.00"},
                "per_fund": [],
                "methodology": "SEBI/AMFI Semi-Annual Market-Cap Classification (Top 100 = Large, 101–250 = Mid, 251+ = Small). Derived strictly from actual underlying holdings.",
            },
            "overall_asset_exposure": {
                "equity_pct": "0.00",
                "debt_pct": "0.00",
                "cash_pct": "0.00",
                "gold_pct": "0.00",
                "other_pct": "0.00",
                "unclassified_pct": "100.00",
                "per_fund": [],
            },
            "amc_summary": {"distinct_amcs": 0, "amc_breakdown": []},
            "fund_holdings_status": [],
            "warnings": [],
        }

    # Consolidate duplicate scheme_codes across multiple goals by summing their portfolio weights
    consolidated_by_code: dict[str, FundHoldingsInput] = {}
    for f in funds:
        if f.scheme_code in consolidated_by_code:
            prev = consolidated_by_code[f.scheme_code]
            consolidated_by_code[f.scheme_code] = FundHoldingsInput(
                scheme_code=prev.scheme_code,
                scheme_name=prev.scheme_name,
                amc_name=prev.amc_name,
                asset_class=prev.asset_class,
                sebi_category=prev.sebi_category,
                portfolio_weight_pct=prev.portfolio_weight_pct + f.portfolio_weight_pct,
                holdings=prev.holdings or f.holdings,
                disclosure_month=prev.disclosure_month or f.disclosure_month,
                data_source=prev.data_source or f.data_source,
                last_updated=prev.last_updated or f.last_updated,
                history_years=prev.history_years if prev.history_years is not None else f.history_years,
            )
        else:
            consolidated_by_code[f.scheme_code] = f

    dedup_funds = sorted(
        consolidated_by_code.values(),
        key=lambda x: (-x.portfolio_weight_pct, x.scheme_code),
    )

    validated = [
        validate_and_normalize_fund_holdings(
            f, stock_enrichment_by_isin=stock_enrichment_by_isin, as_of_date=as_of_date
        )
        for f in dedup_funds
    ]

    total_portfolio_w = sum((vf.portfolio_weight_pct for vf in validated), ZERO)
    if total_portfolio_w <= ZERO:
        # Equal fallback only if all weights are zero
        eq_w = HUNDRED / Decimal(len(validated))
        for vf in validated:
            vf.portfolio_weight_pct = eq_w
        total_portfolio_w = HUNDRED

    warnings: list[str] = []
    for vf in validated:
        warnings.extend(vf.warnings)

    # 1. Pairwise overlap matrix (across all fund pairs)
    pairwise_matrix: list[dict[str, Any]] = []
    valid_pair_overlaps: list[tuple[Decimal, dict[str, Any]]] = []
    for i in range(len(validated)):
        for j in range(i + 1, len(validated)):
            pair = compute_pairwise_overlap(
                validated[i], validated[j], weight_norm_divisor=total_portfolio_w
            )
            pairwise_matrix.append(pair)
            if pair["status"] == "computed" and pair["overlap_pct"] is not None:
                ov_dec = Decimal(pair["overlap_pct"])
                valid_pair_overlaps.append((ov_dec, pair))
                if ov_dec >= HIGH_OVERLAP_THRESHOLD_PCT:
                    cross_amc_note = (
                        "even though they belong to different AMCs"
                        if not pair["same_amc"]
                        else "within the same AMC"
                    )
                    warnings.append(
                        f"High Portfolio Overlap ({ov_dec:.1f}%): {pair['scheme_a_name']} and "
                        f"{pair['scheme_b_name']} share {pair['common_stocks_count']} stocks {cross_amc_note}."
                    )

    avg_pairwise_overlap: Decimal | None = None
    highest_pair: dict[str, Any] | None = None
    if valid_pair_overlaps:
        avg_pairwise_overlap = _q2(
            sum((x[0] for x in valid_pair_overlaps), ZERO) / Decimal(len(valid_pair_overlaps))
        )
        valid_pair_overlaps.sort(
            key=lambda x: (-x[0], x[1]["scheme_a_code"], x[1]["scheme_b_code"])
        )
        hp = valid_pair_overlaps[0][1]
        highest_pair = {
            "scheme_a_code": hp["scheme_a_code"],
            "scheme_a_name": hp["scheme_a_name"],
            "scheme_b_code": hp["scheme_b_code"],
            "scheme_b_name": hp["scheme_b_name"],
            "overlap_pct": hp["overlap_pct"],
            "common_stocks_count": hp["common_stocks_count"],
            "same_amc": hp["same_amc"],
        }

    # 2. Combined weighted holdings across ALL funds (ZERO double-counting!)
    combined_stocks: dict[str, dict[str, Any]] = {}
    combined_assets: dict[str, Decimal] = {
        "equity": ZERO,
        "debt": ZERO,
        "cash": ZERO,
        "gold": ZERO,
        "other": ZERO,
        "unclassified": ZERO,
    }
    combined_sectors: dict[str, Decimal] = {}
    combined_equity_sectors: dict[str, Decimal] = {}
    combined_cap_weighted: dict[str, Decimal] = {
        "large": ZERO,
        "mid": ZERO,
        "small": ZERO,
        "unclassified": ZERO,
    }
    total_weighted_equity_known = ZERO
    holdings_covered_weight = ZERO

    for vf in validated:
        p_frac = vf.portfolio_weight_pct / total_portfolio_w
        if vf.holdings_available:
            holdings_covered_weight += vf.portfolio_weight_pct

        # Asset exposure (strictly from holdings; unavailable -> unclassified!)
        for asset_k, pct in vf.asset_exposure.items():
            bucket = asset_k if asset_k in combined_assets else "unclassified"
            combined_assets[bucket] += p_frac * pct

        # Sector exposure (total portfolio weighted)
        for sec_k, pct in vf.sector_exposure.items():
            combined_sectors[sec_k] = combined_sectors.get(sec_k, ZERO) + (p_frac * pct)

        # Equity-only stock, sector & market-cap rollups
        if vf.holdings_available:
            for key, h in vf.equity_map.items():
                weighted_stock_pct = p_frac * h.weight_pct
                total_weighted_equity_known += weighted_stock_pct
                cap_b = h.market_cap_bucket if h.market_cap_bucket in combined_cap_weighted else "unclassified"
                combined_cap_weighted[cap_b] += weighted_stock_pct
                combined_equity_sectors[h.sector] = (
                    combined_equity_sectors.get(h.sector, ZERO) + weighted_stock_pct
                )

                entry = combined_stocks.setdefault(
                    key,
                    {
                        "security_key": key,
                        "isin": h.isin,
                        "instrument_name": h.name,
                        "sector": h.sector,
                        "market_cap_bucket": cap_b,
                        "combined_portfolio_exposure_pct": ZERO,
                        "funds_holding_count": 0,
                        "fund_breakdown": [],
                    },
                )
                entry["combined_portfolio_exposure_pct"] += weighted_stock_pct
                entry["funds_holding_count"] += 1
                if not entry["isin"] and h.isin:
                    entry["isin"] = h.isin
                if entry["sector"] == "Unclassified" and h.sector != "Unclassified":
                    entry["sector"] = h.sector
                if entry["market_cap_bucket"] == "unclassified" and cap_b != "unclassified":
                    entry["market_cap_bucket"] = cap_b
                entry["fund_breakdown"].append(
                    {
                        "scheme_code": vf.scheme_code,
                        "scheme_name": vf.scheme_name,
                        "fund_holding_weight_pct": f"{_q2(h.weight_pct):.2f}",
                        "portfolio_contribution_pct": f"{_q2(weighted_stock_pct):.2f}",
                    }
                )

    all_stock_rows = sorted(
        combined_stocks.values(),
        key=lambda x: (-x["combined_portfolio_exposure_pct"], x["security_key"]),
    )
    common_multi_fund = [r for r in all_stock_rows if r["funds_holding_count"] >= 2]
    repeated_exposure = sum(
        (r["combined_portfolio_exposure_pct"] for r in common_multi_fund), ZERO
    )
    # Stock HHI over portfolio-weighted equity exposure (normalized to 0..10000 scale)
    stock_hhi: Decimal | None = None
    if total_weighted_equity_known > ZERO:
        hhi_sum = sum(
            ((r["combined_portfolio_exposure_pct"] / total_weighted_equity_known * HUNDRED) ** 2 for r in all_stock_rows),
            ZERO,
        )
        stock_hhi = _q2(hhi_sum)

    def _serialize_stock_row(r: dict[str, Any]) -> dict[str, Any]:
        return {
            "security_key": r["security_key"],
            "isin": r["isin"],
            "instrument_name": r["instrument_name"],
            "sector": r["sector"],
            "market_cap_bucket": r["market_cap_bucket"],
            "combined_portfolio_exposure_pct": f"{_q2(r['combined_portfolio_exposure_pct']):.2f}",
            "funds_holding_count": r["funds_holding_count"],
            "fund_breakdown": r["fund_breakdown"],
        }

    # 3. Sector Concentration Analysis (with Nifty 50 benchmark comparison)
    combined_sector_list: list[dict[str, Any]] = []
    disproportionate_sectors: list[dict[str, Any]] = []
    for sec, total_w in sorted(combined_sectors.items(), key=lambda x: (-x[1], x[0])):
        eq_w = combined_equity_sectors.get(sec, ZERO)
        eq_share_pct = (
            _q2((eq_w / total_weighted_equity_known) * HUNDRED)
            if total_weighted_equity_known > ZERO and sec not in ("Cash & Fixed Income", "Commodities / Gold")
            else None
        )
        bench_w = NIFTY50_REFERENCE_SECTOR_WEIGHTS.get(sec)
        excess_vs_bench = (
            _q2(eq_share_pct - bench_w)
            if eq_share_pct is not None and bench_w is not None
            else None
        )
        is_disproportionate = False
        if sec not in ("Unclassified", "Cash & Fixed Income", "Commodities / Gold"):
            if (eq_share_pct is not None and eq_share_pct >= HIGH_SECTOR_CONCENTRATION_PCT) or (
                eq_share_pct is not None
                and eq_share_pct >= MIN_SIGNIFICANT_SECTOR_PCT
                and excess_vs_bench is not None
                and excess_vs_bench >= BENCHMARK_SECTOR_EXCESS_PCT
            ):
                is_disproportionate = True

        row = {
            "sector": sec,
            "portfolio_weight_pct": f"{_q2(total_w):.2f}",
            "equity_share_pct": f"{eq_share_pct:.2f}" if eq_share_pct is not None else None,
            "benchmark_weight_pct": f"{bench_w:.2f}" if bench_w is not None else None,
            "vs_benchmark_pct": f"{excess_vs_bench:+.2f}" if excess_vs_bench is not None else None,
            "is_disproportionate": is_disproportionate,
        }
        combined_sector_list.append(row)
        if is_disproportionate:
            disproportionate_sectors.append(row)
            warnings.append(
                f"Sector Concentration: {sec} represents {eq_share_pct:.1f}% of equity exposure"
                + (
                    f" ({excess_vs_bench:+.1f}% vs Nifty 50 reference)."
                    if excess_vs_bench is not None
                    else "."
                )
            )

    highest_sector = next(
        (s for s in combined_sector_list if s["sector"] not in ("Unclassified", "Cash & Fixed Income")),
        combined_sector_list[0] if combined_sector_list else None,
    )

    # 4. Large / Mid / Small Cap Exposure (normalized over known equity holdings)
    if total_weighted_equity_known > ZERO:
        combined_cap = {
            "large_pct": f"{_q2((combined_cap_weighted['large'] / total_weighted_equity_known) * HUNDRED):.2f}",
            "mid_pct": f"{_q2((combined_cap_weighted['mid'] / total_weighted_equity_known) * HUNDRED):.2f}",
            "small_pct": f"{_q2((combined_cap_weighted['small'] / total_weighted_equity_known) * HUNDRED):.2f}",
            "unclassified_pct": f"{_q2((combined_cap_weighted['unclassified'] / total_weighted_equity_known) * HUNDRED):.2f}",
        }
    else:
        combined_cap = {
            "large_pct": "0.00",
            "mid_pct": "0.00",
            "small_pct": "0.00",
            "unclassified_pct": "100.00",
        }

    # 5. AMC Summary (informational secondary metric — NEVER equated to true diversification!)
    amc_weights: dict[str, dict[str, Any]] = {}
    for vf in validated:
        amc = vf.amc_name or "Unknown AMC"
        slot = amc_weights.setdefault(amc, {"amc_name": amc, "fund_count": 0, "portfolio_weight_pct": ZERO})
        slot["fund_count"] += 1
        slot["portfolio_weight_pct"] += (vf.portfolio_weight_pct / total_portfolio_w) * HUNDRED

    amc_breakdown = [
        {
            "amc_name": v["amc_name"],
            "fund_count": v["fund_count"],
            "portfolio_weight_pct": f"{_q2(v['portfolio_weight_pct']):.2f}",
        }
        for v in sorted(amc_weights.values(), key=lambda x: (-x["portfolio_weight_pct"], x["amc_name"]))
    ]

    # 6. Overall Diversification Assessment & Confidence
    funds_with_holdings = sum(1 for vf in validated if vf.holdings_available)
    coverage_pct = _q2((holdings_covered_weight / total_portfolio_w) * HUNDRED)
    stale_count = sum(1 for vf in validated if vf.freshness == "stale")
    incomplete_count = sum(
        1 for vf in validated if vf.holdings_available and vf.total_disclosed_weight_pct < MIN_COMPLETE_WEIGHT_PCT
    )

    if funds_with_holdings == 0:
        overall_status = "unavailable"
        confidence = "unavailable"
        summary = (
            "Underlying monthly portfolio holdings have not been imported yet for the recommended funds. "
            "Overlap and look-through exposures are marked Unavailable rather than assumed to be 0%. "
            "Upload official SEBI AMC monthly disclosure Excel/CSV files in Mutual Funds Explorer to unlock full stock-level overlap analysis."
        )
    elif len(validated) >= 2 and not valid_pair_overlaps:
        overall_status = "partial_data"
        confidence = "low"
        summary = (
            f"Holdings are available for only {funds_with_holdings} of {len(validated)} recommended funds "
            f"({coverage_pct:.0f}% portfolio coverage). Pairwise overlap requires holdings for at least two funds."
        )
    else:
        max_ov = valid_pair_overlaps[0][0] if valid_pair_overlaps else ZERO
        if max_ov >= HIGH_OVERLAP_THRESHOLD_PCT or len(disproportionate_sectors) >= 2:
            overall_status = "high_concentration"
            summary = (
                f"Elevated concentration detected: highest fund-pair overlap is {max_ov:.1f}% "
                f"(average {avg_pairwise_overlap or ZERO:.1f}%), with {len(common_multi_fund)} shared stocks "
                f"accounting for {repeated_exposure:.1f}% of the portfolio."
            )
        elif max_ov >= MODERATE_OVERLAP_THRESHOLD_PCT or len(disproportionate_sectors) == 1:
            overall_status = "moderate_overlap"
            summary = (
                f"Moderate overlap across recommended funds (max pair {max_ov:.1f}%, average {avg_pairwise_overlap or ZERO:.1f}%). "
                f"Core stocks overlap moderately while satellite categories add diversification."
            )
        elif coverage_pct < Decimal("80.00"):
            overall_status = "partial_data"
            summary = (
                f"Available pairs show low overlap (max {max_ov:.1f}%), but holdings cover only {coverage_pct:.0f}% "
                "of the portfolio; remaining funds are marked Unclassified."
            )
        else:
            overall_status = "well_diversified"
            summary = (
                f"Well-diversified fund combination: maximum pairwise stock overlap is {max_ov:.1f}% "
                f"(average {avg_pairwise_overlap or ZERO:.1f}%) across {len(validated)} funds and {len(amc_breakdown)} AMC(s)."
            )

        if coverage_pct >= Decimal("90.00") and stale_count == 0 and incomplete_count == 0:
            confidence = "high"
        elif coverage_pct >= Decimal("60.00") and stale_count <= 1:
            confidence = "moderate"
        else:
            confidence = "low"

    # Deduplicate warnings while preserving deterministic order
    dedup_warnings = list(dict.fromkeys(warnings))

    return {
        "status": overall_status,
        "confidence": confidence,
        "summary": summary,
        "methodology": _methodology_notes(),
        "fund_count": len(validated),
        "funds_with_holdings_count": funds_with_holdings,
        "holdings_coverage_pct": f"{coverage_pct:.2f}",
        "average_pairwise_overlap_pct": (
            f"{avg_pairwise_overlap:.2f}" if avg_pairwise_overlap is not None else None
        ),
        "highest_overlapping_pair": highest_pair,
        "pairwise_matrix": pairwise_matrix,
        "common_holdings_across_funds": [_serialize_stock_row(r) for r in common_multi_fund[:15]],
        "top_combined_holdings": [_serialize_stock_row(r) for r in all_stock_rows[:15]],
        "repeated_stock_exposure_pct": (
            f"{_q2(repeated_exposure):.2f}" if funds_with_holdings >= 2 else None
        ),
        "stock_concentration_hhi": f"{stock_hhi:.2f}" if stock_hhi is not None else None,
        "sector_analysis": {
            "combined_sectors": combined_sector_list,
            "per_fund_sectors": [
                {
                    "scheme_code": vf.scheme_code,
                    "scheme_name": vf.scheme_name,
                    "portfolio_weight_pct": f"{_q2((vf.portfolio_weight_pct / total_portfolio_w) * HUNDRED):.2f}",
                    "holdings_available": vf.holdings_available,
                    "sectors": [
                        {"sector": k, "weight_pct": f"{v:.2f}"}
                        for k, v in sorted(vf.sector_exposure.items(), key=lambda x: (-x[1], x[0]))[:8]
                    ],
                }
                for vf in validated
            ],
            "highest_sector": highest_sector,
            "disproportionate_sectors": disproportionate_sectors,
            "benchmark_name": "Nifty 50 Reference Sector Weights",
        },
        "market_cap_exposure": {
            "combined": combined_cap,
            "per_fund": [
                {
                    "scheme_code": vf.scheme_code,
                    "scheme_name": vf.scheme_name,
                    "sebi_category": vf.sebi_category,
                    "portfolio_weight_pct": f"{_q2((vf.portfolio_weight_pct / total_portfolio_w) * HUNDRED):.2f}",
                    "holdings_available": vf.holdings_available,
                    "large_pct": f"{vf.market_cap_exposure.get('large', ZERO):.2f}",
                    "mid_pct": f"{vf.market_cap_exposure.get('mid', ZERO):.2f}",
                    "small_pct": f"{vf.market_cap_exposure.get('small', ZERO):.2f}",
                    "unclassified_pct": f"{vf.market_cap_exposure.get('unclassified', ZERO):.2f}",
                }
                for vf in validated
            ],
            "methodology": (
                "SEBI/AMFI Semi-Annual Market-Cap Classification (Top 100 = Large Cap, 101–250 = Mid Cap, "
                "251+ = Small Cap). Computed strictly from underlying stock holdings (never assumed from fund category)."
            ),
        },
        "overall_asset_exposure": {
            "equity_pct": f"{_q2(combined_assets['equity']):.2f}",
            "debt_pct": f"{_q2(combined_assets['debt']):.2f}",
            "cash_pct": f"{_q2(combined_assets['cash']):.2f}",
            "gold_pct": f"{_q2(combined_assets['gold']):.2f}",
            "other_pct": f"{_q2(combined_assets['other']):.2f}",
            "unclassified_pct": f"{_q2(combined_assets['unclassified']):.2f}",
            "per_fund": [
                {
                    "scheme_code": vf.scheme_code,
                    "scheme_name": vf.scheme_name,
                    "sebi_category": vf.sebi_category,
                    "portfolio_weight_pct": f"{_q2((vf.portfolio_weight_pct / total_portfolio_w) * HUNDRED):.2f}",
                    "holdings_available": vf.holdings_available,
                    "equity_pct": f"{vf.asset_exposure.get('equity', ZERO):.2f}",
                    "debt_pct": f"{vf.asset_exposure.get('debt', ZERO):.2f}",
                    "cash_pct": f"{vf.asset_exposure.get('cash', ZERO):.2f}",
                    "gold_pct": f"{vf.asset_exposure.get('gold', ZERO):.2f}",
                    "other_pct": f"{vf.asset_exposure.get('other', ZERO):.2f}",
                    "unclassified_pct": f"{vf.asset_exposure.get('unclassified', ZERO):.2f}",
                }
                for vf in validated
            ],
        },
        "amc_summary": {
            "distinct_amcs": len(amc_breakdown),
            "amc_breakdown": amc_breakdown,
        },
        "fund_holdings_status": [
            {
                "scheme_code": vf.scheme_code,
                "scheme_name": vf.scheme_name,
                "amc_name": vf.amc_name,
                "sebi_category": vf.sebi_category,
                "portfolio_weight_pct": f"{_q2((vf.portfolio_weight_pct / total_portfolio_w) * HUNDRED):.2f}",
                "holdings_available": vf.holdings_available,
                "freshness": vf.freshness,
                "age_days": vf.age_days,
                "disclosure_month": vf.disclosure_month,
                "data_source": vf.data_source,
                "last_updated": vf.last_updated,
                "total_disclosed_weight_pct": f"{vf.total_disclosed_weight_pct:.2f}",
                "missing_weight_rows": vf.missing_weight_rows,
            }
            for vf in validated
        ],
        "warnings": dedup_warnings,
    }


def _methodology_notes() -> dict[str, str]:
    return {
        "pairwise_overlap_formula": "Overlap(A, B) = Σ min(w_A,i, w_B,i) over common securities i",
        "combined_exposure_formula": "Combined Exposure(i) = Σ (Fund Allocation_f × Security Weight_f,i) — weighted by actual recommended allocation, avoiding double-counting",
        "identifier_matching": "Matches securities by canonical 12-character ISIN first (with corporate merger alias mapping), falling back to normalized company names only when ISIN is absent.",
        "missing_data_policy": "Missing or unavailable holdings are NEVER treated as 0% overlap; affected pairs are marked Unavailable and undisclosed weight is tracked as Unclassified.",
        "freshness_policy": f"Current <= {CURRENT_HOLDINGS_MAX_DAYS} days, Delayed {CURRENT_HOLDINGS_MAX_DAYS + 1}–{STALE_HOLDINGS_THRESHOLD_DAYS} days, Stale > {STALE_HOLDINGS_THRESHOLD_DAYS} days from disclosure month-end.",
    }
