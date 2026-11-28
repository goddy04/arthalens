"""Official NSE Corporate Announcements RSS parser (XXE-safe via defusedxml)."""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx
from defusedxml import ElementTree as SafeET
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.market_data.models import DataSource
from app.modules.stock_intelligence.models import CorporateAnnouncement

NSE_ANNOUNCEMENTS_RSS = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"

_CORP_ACTION_KEYWORDS = (
    "split",
    "sub-division",
    "subdivision",
    "bonus",
    "demerger",
    "dividend",
    "buyback",
    "rights issue",
    "amalgamation",
    "merger",
)
_SYMBOL_PREFIX_RE = re.compile(r"^([A-Z0-9&-]{2,20})\s*[-:|]")


@dataclass(frozen=True)
class ParsedAnnouncement:
    nse_symbol: str | None
    headline: str
    category: str | None
    published_at: datetime
    attachment_url: str | None
    is_corporate_action: bool
    external_guid: str


def is_corporate_action_text(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in _CORP_ACTION_KEYWORDS)


def parse_nse_rss_xml(xml_text: str) -> list[ParsedAnnouncement]:
    """Safely parse NSE Online Announcements RSS XML into structured announcements."""
    root = SafeET.fromstring(xml_text)
    items: list[ParsedAnnouncement] = []

    for node in root.findall(".//item"):
        title = (node.findtext("title") or "").strip()
        desc = (node.findtext("description") or "").strip()
        link = (node.findtext("link") or "").strip() or None
        pub_raw = (node.findtext("pubDate") or "").strip()
        guid_raw = (node.findtext("guid") or "").strip()

        headline = title or desc
        if not headline:
            continue

        try:
            pub_dt = parsedate_to_datetime(pub_raw) if pub_raw else datetime.now(UTC)
            if pub_dt.tzinfo is None:
                pub_dt = pub_dt.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            pub_dt = datetime.now(UTC)

        sym_match = _SYMBOL_PREFIX_RE.match(headline)
        nse_symbol = sym_match.group(1) if sym_match else None
        combined = f"{title} {desc}"
        corp_action = is_corporate_action_text(combined)
        guid = guid_raw or hashlib.sha256(f"{headline}|{pub_raw}|{link}".encode()).hexdigest()

        items.append(
            ParsedAnnouncement(
                nse_symbol=nse_symbol,
                headline=headline[:500],
                category="Corporate Action" if corp_action else "General Filing",
                published_at=pub_dt,
                attachment_url=link,
                is_corporate_action=corp_action,
                external_guid=guid[:256],
            )
        )
    return items


async def sync_nse_announcements(
    session: AsyncSession,
    *,
    xml_override: str | None = None,
) -> dict[str, int]:
    """Fetch Official NSE RSS feed and upsert corporate announcements idempotently."""
    from sqlalchemy import select

    src_res = await session.execute(select(DataSource).where(DataSource.code == "nse_rss"))
    src = src_res.scalar_one_or_none()
    if src is None:
        src = DataSource(
            code="nse_rss",
            name="NSE India Official Corporate Announcements RSS",
            source_type="official_primary",
            license_scope="open_public",
            expected_refresh_hours=6,
            base_url=NSE_ANNOUNCEMENTS_RSS,
        )
        session.add(src)
        await session.flush()

    if xml_override is not None:
        xml_text = xml_override
    else:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(
                NSE_ANNOUNCEMENTS_RSS,
                headers={"User-Agent": "Mozilla/5.0 (compatible; ArthaLens/0.1; Personal Research)"},
            )
            resp.raise_for_status()
            xml_text = resp.text

    parsed = parse_nse_rss_xml(xml_text)
    if parsed:
        values = [
            {
                "nse_symbol": p.nse_symbol,
                "exchange": "NSE",
                "headline": p.headline,
                "category": p.category,
                "published_at": p.published_at,
                "attachment_url": p.attachment_url,
                "is_corporate_action": p.is_corporate_action,
                "external_guid": p.external_guid,
                "source_id": src.id,
            }
            for p in parsed
        ]
        stmt = pg_insert(CorporateAnnouncement).values(values)
        stmt = stmt.on_conflict_do_nothing(index_elements=[CorporateAnnouncement.external_guid])
        await session.execute(stmt)
    await session.commit()
    return {"announcements_parsed": len(parsed)}
