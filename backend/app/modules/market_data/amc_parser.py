"""Safe parser for SEBI-mandated AMC monthly portfolio disclosure Excel/CSV files."""

import csv
import io
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB safety cap


@dataclass(frozen=True)
class ParsedHoldingRow:
    instrument_isin: str | None
    instrument_name: str
    sector: str | None
    credit_rating: str | None
    weight_pct: Decimal
    asset_class: str


def _parse_weight(raw: object) -> Decimal | None:
    if raw is None:
        return None
    text = str(raw).strip().replace("%", "").replace(",", "")
    if not text:
        return None
    try:
        val = Decimal(text)
    except InvalidOperation:
        return None
    if not val.is_finite() or val <= Decimal("0") or val > Decimal("100"):
        return None
    # Some AMC Excel sheets store 8.45% as 0.0845 decimal fraction
    return val


def _normalize_weights(rows: list[ParsedHoldingRow]) -> list[ParsedHoldingRow]:
    if not rows:
        return rows
    total = sum((r.weight_pct for r in rows), Decimal("0"))
    # If weights sum to <= 1.2, they were stored as fractions (0.05 = 5%)
    if total <= Decimal("1.20"):
        return [
            ParsedHoldingRow(
                instrument_isin=r.instrument_isin,
                instrument_name=r.instrument_name,
                sector=r.sector,
                credit_rating=r.credit_rating,
                weight_pct=(r.weight_pct * Decimal("100")).quantize(Decimal("0.0001")),
                asset_class=r.asset_class,
            )
            for r in rows
        ]
    return rows


def _detect_columns(header_cells: list[str]) -> dict[str, int] | None:
    cols: dict[str, int] = {}
    for idx, raw in enumerate(header_cells):
        h = raw.strip().lower()
        if not h:
            continue
        if "isin" in h and "isin" not in cols:
            cols["isin"] = idx
        elif any(k in h for k in ("name of the instrument", "instrument", "security", "issuer")) and "name" not in cols:
            cols["name"] = idx
        elif any(k in h for k in ("% to net", "% of nav", "weight", "net assets")) and "weight" not in cols:
            cols["weight"] = idx
        elif any(k in h for k in ("industry", "sector")) and "sector" not in cols:
            cols["sector"] = idx
        elif "rating" in h and "rating" not in cols:
            cols["rating"] = idx
    if "name" in cols and "weight" in cols:
        return cols
    return None


def _extract_from_matrix(matrix: list[list[object]]) -> list[ParsedHoldingRow]:
    col_map: dict[str, int] | None = None
    start_row = 0
    for idx, row in enumerate(matrix[:40]):
        header_strings = [str(c or "") for c in row]
        detected = _detect_columns(header_strings)
        if detected:
            col_map = detected
            start_row = idx + 1
            break

    if col_map is None:
        raise ValueError(
            "Could not detect instrument name and weight (% to Net Assets) columns in this file."
        )

    parsed: list[ParsedHoldingRow] = []
    for row in matrix[start_row:]:
        if len(row) <= max(col_map["name"], col_map["weight"]):
            continue
        name = str(row[col_map["name"]] or "").strip()
        if not name or name.lower().startswith(("total", "sub total", "grand total", "net receivables")):
            continue
        weight = _parse_weight(row[col_map["weight"]])
        if weight is None:
            continue

        isin = (
            str(row[col_map["isin"]] or "").strip().upper()
            if "isin" in col_map and len(row) > col_map["isin"]
            else None
        )
        if isin and (len(isin) != 12 or not isin.startswith("IN")):
            isin = None

        sector = (
            str(row[col_map["sector"]] or "").strip()[:120] or None
            if "sector" in col_map and len(row) > col_map["sector"]
            else None
        )
        rating = (
            str(row[col_map["rating"]] or "").strip()[:40] or None
            if "rating" in col_map and len(row) > col_map["rating"]
            else None
        )
        asset_class = "debt" if rating else "equity"

        parsed.append(
            ParsedHoldingRow(
                instrument_isin=isin,
                instrument_name=name[:220],
                sector=sector,
                credit_rating=rating,
                weight_pct=weight.quantize(Decimal("0.0001")),
                asset_class=asset_class,
            )
        )

    return _normalize_weights(parsed)


def parse_amc_holdings_file(filename: str, content: bytes) -> list[ParsedHoldingRow]:
    """Parse an uploaded AMC monthly portfolio CSV or XLSX file safely."""
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds maximum allowed size of 10 MB.")

    lower_name = filename.lower()
    if lower_name.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        matrix: list[list[object]] = [list(row) for row in csv.reader(io.StringIO(text))]
        return _extract_from_matrix(matrix)

    if lower_name.endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            sheet = wb.active
            matrix = [list(r) for r in sheet.iter_rows(values_only=True)]
        finally:
            wb.close()
        return _extract_from_matrix(matrix)

    raise ValueError("Unsupported file format. Please upload an .xlsx or .csv file.")
