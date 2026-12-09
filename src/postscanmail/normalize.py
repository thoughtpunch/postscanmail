"""Zero-model deterministic normalization for USPS Pub 28 / JSContact 2.0 addresses, DMM enums, dates, amounts, and canonical senders."""

from __future__ import annotations

import copy
import datetime as dt
import difflib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .schemas import (
    DMM_ENDORSEMENTS,
    DMM_EXTRA_SERVICES,
    DMM_PACKAGING,
    DMM_POSTAGE_PAYMENTS,
    DMM_PROCESSING_CATEGORIES,
    DMM_SERVICE_CLASSES,
)

NORMALIZER_VERSION = "1.0.0"

US_STATES: dict[str, str] = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR", "CALIFORNIA": "CA",
    "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE", "DISTRICT OF COLUMBIA": "DC",
    "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID", "ILLINOIS": "IL",
    "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA",
    "MAINE": "ME", "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN",
    "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR",
    "PENNSYLVANIA": "PA", "PUERTO RICO": "PR", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC",
    "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX", "UTAH": "UT", "VERMONT": "VT",
    "VIRGINIA": "VA", "WASHINGTON": "WA", "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
}
US_STATE_CODES = frozenset(US_STATES.values())

USPS_DIRECTIONALS: dict[str, str] = {
    "N": "N", "NORTH": "N", "S": "S", "SOUTH": "S", "E": "E", "EAST": "E", "W": "W", "WEST": "W",
    "NE": "NE", "NORTHEAST": "NE", "NW": "NW", "NORTHWEST": "NW",
    "SE": "SE", "SOUTHEAST": "SE", "SW": "SW", "SOUTHWEST": "SW",
}

USPS_SUFFIXES: dict[str, str] = {
    "ALLEY": "ALY", "ALY": "ALY", "AVENUE": "AVE", "AVE": "AVE", "BOULEVARD": "BLVD", "BLVD": "BLVD",
    "CIRCLE": "CIR", "CIR": "CIR", "COURT": "CT", "CT": "CT", "DRIVE": "DR", "DR": "DR",
    "EXPRESSWAY": "EXPY", "EXPY": "EXPY", "HIGHWAY": "HWY", "HWY": "HWY", "LANE": "LN", "LN": "LN",
    "PARKWAY": "PKWY", "PKWY": "PKWY", "PLACE": "PL", "PL": "PL", "PLAZA": "PLZ", "PLZ": "PLZ",
    "ROAD": "RD", "RD": "RD", "SQUARE": "SQ", "SQ": "SQ", "STREET": "ST", "ST": "ST",
    "TERRACE": "TER", "TER": "TER", "TRAIL": "TRL", "TRL": "TRL", "WAY": "WAY",
}

USPS_SECONDARY_UNITS: dict[str, str] = {
    "APARTMENT": "APT", "APT": "APT", "BUILDING": "BLDG", "BLDG": "BLDG",
    "DEPARTMENT": "DEPT", "DEPT": "DEPT", "FLOOR": "FL", "FL": "FL",
    "ROOM": "RM", "RM": "RM", "SPACE": "SPC", "SPC": "SPC",
    "SUITE": "STE", "STE": "STE", "UNIT": "UNIT", "#": "UNIT",
}

_DMM_SYNONYMS: dict[str, dict[str, str]] = {
    "processing_category": {
        **{v: v for v in DMM_PROCESSING_CATEGORIES},
        "postcard": "letter",
        "large envelope": "flat",
        "magazine": "flat",
        "parcel": "machinable_parcel",
        "package": "machinable_parcel",
    },
    "service_class": {
        **{v: v for v in DMM_SERVICE_CLASSES},
        "first class": "first_class_mail",
        "first-class": "first_class_mail",
        "first-class mail": "first_class_mail",
        "presorted first-class": "first_class_mail",
        "presorted first class": "first_class_mail",
        "marketing mail": "usps_marketing_mail",
        "presorted standard": "usps_marketing_mail",
        "prsrt std": "usps_marketing_mail",
        "priority": "priority_mail",
        "priority express": "priority_mail_express",
        "ground advantage": "usps_ground_advantage",
    },
    "packaging": {
        **{v: v for v in DMM_PACKAGING},
        "window": "window_envelope",
        "standard envelope": "envelope",
        "flat": "flat_envelope",
    },
    "postage_payment": {
        **{v: v for v in DMM_POSTAGE_PAYMENTS},
        "forever stamp": "stamp",
        "metered": "meter",
        "permit": "permit_imprint",
        "indicia": "permit_imprint",
        "official mail": "penalty_mail",
    },
    "extra_services": {
        **{v: v for v in DMM_EXTRA_SERVICES},
        "certified": "certified_mail",
        "registered": "registered_mail",
        "insured": "insured_mail",
    },
    "endorsements": {
        **{v: v for v in DMM_ENDORSEMENTS},
        "return service requested": "return_service_requested",
        "address service requested": "address_service_requested",
        "forwarding service requested": "forwarding_service_requested",
        "change service requested": "change_service_requested",
        "electronic service requested": "electronic_service_requested",
        "temp-return service requested": "temp_return_service_requested",
    },
}

_MONTHS: dict[str, int] = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_CSZ_RE = re.compile(
    r"^(?P<city>[A-Za-z][A-Za-z .'-]{0,80}?)[,\s]+(?P<state>[A-Za-z]{2}|[A-Za-z ]{4,20})\s+(?P<zip5>\d{5})(?:-(?P<zip4>\d{4}))?(?:[,\s]+(?:US|USA|UNITED STATES))?$",
    re.IGNORECASE,
)
_PO_BOX_RE = re.compile(r"\bP\.?\s*O\.?\s*BOX\s+([A-Za-z0-9-]+)\b", re.IGNORECASE)
_PMB_RE = re.compile(r"\bPMB\s*#?\s*([A-Za-z0-9-]+)\b", re.IGNORECASE)
_SECONDARY_RE = re.compile(
    r"\b(APARTMENT|APT|BUILDING|BLDG|DEPARTMENT|DEPT|FLOOR|FL|ROOM|RM|SPACE|SPC|SUITE|STE|UNIT)\.?\s*#?\s*([A-Za-z0-9-]+)\b|#\s*([A-Za-z0-9-]+)\b",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$")
_TEXT_DATE_RE = re.compile(r"^\s*([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})\s*$")
_DMY_TEXT_DATE_RE = re.compile(r"^\s*(\d{1,2})\s+([A-Za-z]+)\.?,?\s+(\d{4})\s*$")
_AMBIGUOUS_NUMERIC_RE = re.compile(r"^\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\s*$")
_MONEY_RE = re.compile(r"(?P<curr>USD|EUR|GBP|CAD|AUD|CRC)?\s*(?P<sym>\$|€|£)?\s*(?P<neg>-)?(?P<num>\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)")


def _clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_state(raw: str | None) -> str | None:
    if not raw:
        return None
    up = _clean_space(raw).upper().rstrip(".")
    if up in US_STATE_CODES:
        return up
    return US_STATES.get(up)


def normalize_dmm(field: str, value: str | None) -> str | None:
    if value is None:
        return None
    key = _clean_space(str(value)).lower()
    if not key:
        return None
    table = _DMM_SYNONYMS.get(field, {})
    return table.get(key) or table.get(key.replace(" ", "_").replace("-", "_"))


def parse_us_address(raw: str) -> dict[str, Any] | None:
    """Rule-based USPS Publication 28 parser emitting a strict JSContact 2.0 + sibling usps_pub28 PostalAddress."""
    lines = [_clean_space(ln) for ln in re.split(r"[\r\n]+", raw) if ln.strip()]
    if not lines:
        return None
    # Support single-line comma-separated US addresses like "101 W Main St, PMB 300, Miami, FL 33101-1234"
    if len(lines) == 1 and "," in lines[0]:
        parts = [_clean_space(p) for p in lines[0].split(",") if p.strip()]
        if len(parts) >= 2:
            # Rejoin city + state/zip tail if split by comma
            if re.match(r"^[A-Za-z ]+\s+\d{5}(?:-\d{4})?", parts[-1]) and len(parts) >= 3:
                lines = [*parts[:-2], f"{parts[-2]}, {parts[-1]}"]
            else:
                lines = parts

    csz_match = _CSZ_RE.match(lines[-1])
    if not csz_match:
        return None
    state = normalize_state(csz_match.group("state"))
    if not state:
        return None
    city = csz_match.group("city").strip().upper()
    zip5 = csz_match.group("zip5")
    zip4 = csz_match.group("zip4")
    delivery_lines = lines[:-1]
    delivery = " ".join(delivery_lines)

    pub28: dict[str, Any] = {
        "city": city,
        "state": state,
        "zip5": zip5,
        "zip4": zip4,
        "pmb": None,
        "po_box": None,
        "primary_number": None,
        "predirectional": None,
        "street_name": None,
        "street_suffix": None,
        "postdirectional": None,
        "secondary_unit_designator": None,
        "secondary_unit_number": None,
    }

    pmb_m = _PMB_RE.search(delivery)
    if pmb_m:
        pub28["pmb"] = pmb_m.group(1).upper()
        delivery = _clean_space(_PMB_RE.sub("", delivery))

    po_m = _PO_BOX_RE.search(delivery)
    if po_m:
        pub28["po_box"] = po_m.group(1).upper()
        delivery = _clean_space(_PO_BOX_RE.sub("", delivery))

    sec_m = _SECONDARY_RE.search(delivery)
    if sec_m:
        raw_desig = (sec_m.group(1) or "#").upper().rstrip(".")
        pub28["secondary_unit_designator"] = USPS_SECONDARY_UNITS.get(raw_desig, raw_desig)
        pub28["secondary_unit_number"] = (sec_m.group(2) or sec_m.group(3)).upper()
        delivery = _clean_space(_SECONDARY_RE.sub("", delivery))

    street_tokens = [t.strip(",.") for t in delivery.split() if t.strip(",.")]
    if street_tokens and re.match(r"^\d+[A-Za-z0-9-]*$", street_tokens[0]):
        pub28["primary_number"] = street_tokens.pop(0).upper()
        if street_tokens and street_tokens[0].upper() in USPS_DIRECTIONALS and len(street_tokens) >= 2:
            pub28["predirectional"] = USPS_DIRECTIONALS[street_tokens.pop(0).upper()]
        if street_tokens and street_tokens[-1].upper() in USPS_DIRECTIONALS and len(street_tokens) >= 2:
            pub28["postdirectional"] = USPS_DIRECTIONALS[street_tokens.pop().upper()]
        if street_tokens and street_tokens[-1].upper() in USPS_SUFFIXES and len(street_tokens) >= 2:
            pub28["street_suffix"] = USPS_SUFFIXES[street_tokens.pop().upper()]
        if street_tokens:
            pub28["street_name"] = " ".join(street_tokens).upper()

    components: list[dict[str, str]] = []
    line1_parts: list[str] = []
    if pub28["po_box"]:
        components.append({"kind": "postOfficeBox", "value": f"PO BOX {pub28['po_box']}"})
        line1_parts.append(f"PO BOX {pub28['po_box']}")
    if pub28["primary_number"]:
        components.append({"kind": "number", "value": pub28["primary_number"]})
        line1_parts.append(pub28["primary_number"])
    if pub28["predirectional"]:
        components.append({"kind": "direction", "value": pub28["predirectional"]})
        line1_parts.append(pub28["predirectional"])
    if pub28["street_name"]:
        name_val = pub28["street_name"] + (f" {pub28['street_suffix']}" if pub28["street_suffix"] else "")
        components.append({"kind": "name", "value": name_val})
        line1_parts.append(name_val)
    if pub28["postdirectional"]:
        components.append({"kind": "direction", "value": pub28["postdirectional"]})
        line1_parts.append(pub28["postdirectional"])
    if pub28["secondary_unit_designator"] and pub28["secondary_unit_number"]:
        unit_val = f"{pub28['secondary_unit_designator']} {pub28['secondary_unit_number']}"
        components.append({"kind": "apartment", "value": unit_val})
        line1_parts.append(unit_val)
    if pub28["pmb"]:
        # JSContact has no PMB kind; record under apartment (never postOfficeBox) and preserve pub28.pmb
        components.append({"kind": "apartment", "value": f"PMB {pub28['pmb']}"})
        line1_parts.append(f"PMB {pub28['pmb']}")

    postcode = f"{zip5}-{zip4}" if zip4 else zip5
    components.extend([
        {"kind": "locality", "value": city},
        {"kind": "region", "value": state},
        {"kind": "postcode", "value": postcode},
    ])
    full_parts = [" ".join(line1_parts)] if line1_parts else []
    full_parts.append(f"{city}, {state} {postcode}")

    return {
        "jscontact": {
            "@type": "Address",
            "countryCode": "US",
            "full": ", ".join(full_parts),
            "components": components,
        },
        "usps_pub28": {k: v for k, v in pub28.items() if v is not None},
    }


def normalize_date(raw: str | None, *, reference_date: str | None = None) -> str | None:
    """Parse unambiguous calendar dates into RFC 3339 YYYY-MM-DD; reject ambiguous numeric/unanchored relative dates."""
    if not raw or not isinstance(raw, str):
        return None
    text = _clean_space(raw)
    if not text or _AMBIGUOUS_NUMERIC_RE.match(text):
        return None

    m = _ISO_DATE_RE.match(text)
    if m:
        try:
            d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return d.isoformat()
        except ValueError:
            return None

    m = _TEXT_DATE_RE.match(text)
    if m and m.group(1).lower() in _MONTHS:
        try:
            d = dt.date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
            return d.isoformat()
        except ValueError:
            return None

    m = _DMY_TEXT_DATE_RE.match(text)
    if m and m.group(2).lower() in _MONTHS:
        try:
            d = dt.date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
            return d.isoformat()
        except ValueError:
            return None

    if not reference_date:
        return None
    ref_iso = normalize_date(reference_date)
    if not ref_iso:
        return None
    try:
        import dateparser  # type: ignore[import-untyped]
    except ImportError:
        return None
    base_dt = dt.datetime.fromisoformat(f"{ref_iso}T00:00:00")
    parsed = dateparser.parse(
        text,
        settings={"STRICT_PARSING": True, "RELATIVE_BASE": base_dt, "PREFER_DATES_FROM": "past"},
    )
    return parsed.date().isoformat() if parsed else None


def normalize_amount(raw: str | dict[str, Any]) -> dict[str, Any] | None:
    """Normalize a monetary string or object into {label, amount (decimal string), currency (ISO 4217)}."""
    if isinstance(raw, dict):
        amt_str = str(raw.get("amount", "")).strip()
        curr = str(raw.get("currency", "USD")).strip().upper()
        label = raw.get("label")
    else:
        m = _MONEY_RE.search(str(raw))
        if not m:
            return None
        amt_str = (m.group("neg") or "") + m.group("num").replace(",", "")
        sym_map = {"$": "USD", "€": "EUR", "£": "GBP"}
        curr = (m.group("curr") or sym_map.get(m.group("sym") or "", "USD")).upper()
        label = None
    try:
        val = Decimal(amt_str).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    if not re.fullmatch(r"[A-Z]{3}", curr):
        return None
    out: dict[str, Any] = {"amount": f"{val:.2f}", "currency": curr}
    if label is not None:
        out["label"] = str(label)[:100]
    return out


def _similarity(a: str, b: str) -> float:
    a_norm, b_norm = _clean_space(a).lower(), _clean_space(b).lower()
    if a_norm == b_norm:
        return 1.0
    try:
        from rapidfuzz import fuzz  # type: ignore[import-untyped]

        return float(fuzz.token_sort_ratio(a_norm, b_norm)) / 100.0
    except ImportError:
        a_sorted = " ".join(sorted(a_norm.split()))
        b_sorted = " ".join(sorted(b_norm.split()))
        return difflib.SequenceMatcher(None, a_sorted, b_sorted).ratio()


def resolve_canonical_sender(
    raw_sender: str | None,
    senders_path: Path | None,
    *,
    threshold: float = 0.90,
) -> dict[str, Any]:
    """Match raw_sender against user-owned <data_dir>/senders.json; abstain on ties or scores below threshold."""
    empty = {"sender_id": None, "sender_name": None, "match_score": None, "alias_source": None}
    if not raw_sender or not senders_path or not senders_path.is_file():
        return empty
    catalog = json.loads(senders_path.read_text())
    if not isinstance(catalog, dict):
        return empty

    scored: list[tuple[float, str, str]] = []
    for canonical_name, entry in catalog.items():
        if not isinstance(entry, dict):
            continue
        sender_id = str(entry.get("id") or canonical_name)
        aliases = [canonical_name, *(entry.get("aliases") or [])]
        best_for_entry = max(_similarity(raw_sender, str(alias)) for alias in aliases)
        if best_for_entry >= threshold:
            scored.append((round(best_for_entry, 4), sender_id, str(canonical_name)))
    if not scored:
        return empty
    scored.sort(key=lambda item: item[0], reverse=True)
    if len(scored) >= 2 and scored[0][0] == scored[1][0]:
        return empty
    score, sender_id, canonical_name = scored[0]
    return {
        "sender_id": sender_id,
        "sender_name": canonical_name,
        "match_score": score,
        "alias_source": senders_path.name,
    }


def _normalize_party(party: dict[str, Any] | None) -> dict[str, Any] | None:
    if party is None:
        return None
    out = dict(party)
    addr = out.get("address")
    if isinstance(addr, str):
        parsed = parse_us_address(addr)
        out["address"] = parsed or {"jscontact": {"@type": "Address", "countryCode": None, "full": _clean_space(addr)[:512]}}
    elif isinstance(addr, dict) and isinstance(addr.get("jscontact"), dict):
        jc = dict(addr["jscontact"])
        if jc.get("countryCode") == "US" and jc.get("full") and not addr.get("usps_pub28"):
            reparsed = parse_us_address(jc["full"])
            if reparsed:
                out["address"] = reparsed
    return out


def map_dmm_synonyms(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of payload with DMM synonym values mapped onto canonical schema enums."""
    doc = copy.deepcopy(payload)
    postal = ((doc.get("normalized") or {}).get("postal")) if isinstance(doc.get("normalized"), dict) else None
    if isinstance(postal, dict):
        for scalar_field in ("processing_category", "service_class", "packaging", "postage_payment"):
            if isinstance(postal.get(scalar_field), str):
                mapped = normalize_dmm(scalar_field, postal[scalar_field])
                if mapped is not None:
                    postal[scalar_field] = mapped
        for list_field in ("extra_services", "endorsements"):
            if isinstance(postal.get(list_field), list):
                cleaned: list[str] = []
                for item in postal[list_field]:
                    mapped = normalize_dmm(list_field, item) if isinstance(item, str) else None
                    val = mapped if mapped is not None else item
                    if val not in cleaned:
                        cleaned.append(val)
                postal[list_field] = cleaned
    return doc


def normalize_extraction(
    payload: dict[str, Any],
    *,
    data_dir: Path | None = None,
    reference_date: str | None = None,
    threshold: float = 0.90,
) -> dict[str, Any]:
    """Deterministically normalize a MailExtraction payload (addresses, DMM enums, dates, amounts, canonical sender)."""
    doc = map_dmm_synonyms(payload)
    norm = doc.setdefault("normalized", {"parties": {}, "postal": {}})
    parties = norm.setdefault("parties", {})
    for role in ("sender", "recipient"):
        if role in parties:
            parties[role] = _normalize_party(parties[role])

    postal = norm.setdefault("postal", {})
    if isinstance(postal.get("postmark_date"), str):
        postal["postmark_date"] = normalize_date(postal["postmark_date"], reference_date=reference_date)

    document = doc.setdefault("document", {})
    if isinstance(document.get("printed_date"), str):
        document["printed_date"] = normalize_date(document["printed_date"], reference_date=reference_date)
    if isinstance(document.get("due_dates"), list):
        dates = [normalize_date(d, reference_date=reference_date) for d in document["due_dates"]]
        document["due_dates"] = [d for d in dates if d]
    if isinstance(document.get("amounts"), list):
        amts = [normalize_amount(a) for a in document["amounts"]]
        document["amounts"] = [a for a in amts if a]

    resolved = doc.setdefault("resolved", {"sender_id": None, "sender_name": None, "match_score": None, "alias_source": None})
    if not resolved.get("sender_name"):
        candidate = (
            (parties.get("sender") or {}).get("organization")
            or (parties.get("sender") or {}).get("name")
            or (doc.get("observed") or {}).get("sender_raw")
        )
        senders_path = (data_dir / "senders.json") if data_dir else None
        matched = resolve_canonical_sender(candidate, senders_path, threshold=threshold)
        if matched["sender_name"]:
            doc["resolved"] = matched
            doc.setdefault("field_provenance", {})["resolved.sender_name"] = {
                "source": "alias_table",
                "evidence_ref": matched["alias_source"],
                "confidence": matched["match_score"],
            }
    return doc
