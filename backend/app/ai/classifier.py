"""Hybrid rule- and weighted-lexicon NLP classifier for winter relief requests.

Design goals:
- Deterministic, explainable extraction requiring zero paid external API keys.
- Never invents missing quantities, locations, or facts.
- Flags uncertain or incomplete extractions for human review with explicit reasons.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.schemas.ai_classification import (
    ClassificationResponse,
    ExtractedItem,
    FieldConfidence,
)
from app.schemas.relief_request import ReliefCategory, ReliefPriority

CLASSIFICATION_METHOD = "hybrid_rule_lexicon_v1"
CONFIDENCE_REVIEW_THRESHOLD = 0.75

# Maps fine-grained AI categories to the Part 3 MongoDB ReliefCategory enum.
CATEGORY_TO_DB_MAP: dict[str, ReliefCategory] = {
    "Blankets": ReliefCategory.BLANKETS,
    "Food": ReliefCategory.FOOD,
    "Clothing": ReliefCategory.WINTER_CLOTHING,
    "Medical Supplies": ReliefCategory.MEDICAL_KITS,
    "Drinking Water": ReliefCategory.OTHER,
    "Shelter": ReliefCategory.OTHER,
    "Hygiene Kits": ReliefCategory.OTHER,
    "Other": ReliefCategory.OTHER,
}

PRIORITY_TO_DB_MAP: dict[str, ReliefPriority] = {
    "Critical": ReliefPriority.CRITICAL,
    "High": ReliefPriority.HIGH,
    "Medium": ReliefPriority.MEDIUM,
    "Low": ReliefPriority.LOW,
}


@dataclass(frozen=True)
class _CategoryRule:
    name: str
    phrases: tuple[tuple[str, float], ...]
    default_unit: str


# Ordered consistently for deterministic display formatting.
_CATEGORY_RULES: tuple[_CategoryRule, ...] = (
    _CategoryRule(
        name="Blankets",
        phrases=(
            ("thermal blankets", 1.0),
            ("thermal blanket", 1.0),
            ("wool blankets", 1.0),
            ("wool blanket", 1.0),
            ("sleeping bags", 0.9),
            ("sleeping bag", 0.9),
            ("blankets", 0.95),
            ("blanket", 0.95),
            ("quilts", 0.85),
            ("quilt", 0.85),
            ("duvets", 0.8),
            ("duvet", 0.8),
            ("bedding", 0.75),
        ),
        default_unit="units",
    ),
    _CategoryRule(
        name="Food",
        phrases=(
            ("food packets", 1.0),
            ("food packet", 1.0),
            ("food packs", 1.0),
            ("food pack", 1.0),
            ("food kits", 1.0),
            ("food kit", 1.0),
            ("dry rations", 0.95),
            ("dry ration", 0.95),
            ("ration packs", 0.95),
            ("ration kits", 0.95),
            ("rations", 0.9),
            ("ration", 0.9),
            ("infant formula", 0.9),
            ("baby food", 0.9),
            ("meals", 0.85),
            ("meal", 0.85),
            ("groceries", 0.8),
            ("flour", 0.75),
            ("rice", 0.75),
            ("food", 0.85),
        ),
        default_unit="packets",
    ),
    _CategoryRule(
        name="Drinking Water",
        phrases=(
            ("drinking water", 1.0),
            ("potable water", 1.0),
            ("clean water", 0.95),
            ("bottled water", 0.95),
            ("water bottles", 0.95),
            ("water bottle", 0.95),
            ("water tankers", 0.9),
            ("water tanker", 0.9),
            ("water cans", 0.9),
            ("water", 0.85),
        ),
        default_unit="litres",
    ),
    _CategoryRule(
        name="Medical Supplies",
        phrases=(
            ("medical supplies", 1.0),
            ("medical supply", 1.0),
            ("medical kits", 1.0),
            ("medical kit", 1.0),
            ("first aid kits", 1.0),
            ("first aid kit", 1.0),
            ("first aid", 0.95),
            ("thermal wraps", 0.9),
            ("medicines", 0.9),
            ("medicine", 0.9),
            ("medications", 0.9),
            ("medication", 0.9),
            ("bandages", 0.85),
            ("oxygen cylinders", 0.9),
            ("oxygen", 0.8),
            ("insulin", 0.9),
            ("medical", 0.8),
        ),
        default_unit="kits",
    ),
    _CategoryRule(
        name="Clothing",
        phrases=(
            ("winter clothing", 1.0),
            ("winter clothes", 1.0),
            ("warm clothes", 0.95),
            ("warm clothing", 0.95),
            ("thermal wear", 0.95),
            ("winter jackets", 0.95),
            ("winter jacket", 0.95),
            ("jackets", 0.9),
            ("jacket", 0.9),
            ("coats", 0.85),
            ("coat", 0.85),
            ("sweaters", 0.85),
            ("sweater", 0.85),
            ("gloves", 0.85),
            ("socks", 0.8),
            ("clothing", 0.85),
            ("clothes", 0.85),
        ),
        default_unit="sets",
    ),
    _CategoryRule(
        name="Shelter",
        phrases=(
            ("shelter kits", 1.0),
            ("shelter kit", 1.0),
            ("temporary shelters", 0.95),
            ("tarpaulins", 0.95),
            ("tarpaulin", 0.95),
            ("tarps", 0.9),
            ("tarp", 0.9),
            ("tents", 0.95),
            ("tent", 0.95),
            ("heating fuel", 0.9),
            ("heaters", 0.85),
            ("heater", 0.85),
            ("shelter", 0.8),
        ),
        default_unit="kits",
    ),
    _CategoryRule(
        name="Hygiene Kits",
        phrases=(
            ("hygiene kits", 1.0),
            ("hygiene kit", 1.0),
            ("sanitary pads", 0.95),
            ("sanitary kits", 0.95),
            ("sanitizers", 0.85),
            ("sanitizer", 0.85),
            ("disinfectant", 0.85),
            ("diapers", 0.85),
            ("soap", 0.8),
            ("hygiene", 0.85),
        ),
        default_unit="kits",
    ),
)

_UNIT_WORDS = (
    "litres|liters|litre|liter|l|ml|kg|kilograms|kilogram|"
    "packets|packet|packs|pack|kits|kit|boxes|box|cartons|carton|"
    "bottles|bottle|cans|can|canisters|canister|sets|set|pairs|pair|"
    "units|unit|pieces|piece|bags|bag"
)

_NON_ITEM_NOUNS = {
    "families",
    "family",
    "people",
    "persons",
    "person",
    "children",
    "child",
    "kids",
    "adults",
    "elderly",
    "residents",
    "villagers",
    "households",
    "household",
    "patients",
    "days",
    "day",
    "hours",
    "hour",
    "weeks",
    "week",
    "months",
    "month",
    "years",
    "year",
    "sector",
    "ward",
    "zone",
    "block",
    "phase",
    "degrees",
    "degree",
    "celsius",
}

_NUMBER_WORDS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twelve": 12,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
}

_CRITICAL_INDICATORS: tuple[tuple[str, float], ...] = (
    ("life-threatening", 1.0),
    ("life threatening", 1.0),
    ("life or death", 1.0),
    ("hypothermia", 0.95),
    ("frostbite", 0.95),
    ("freezing to death", 1.0),
    ("stranded in blizzard", 0.95),
    ("medical emergency", 0.95),
    ("critical condition", 0.95),
    ("critical", 0.9),
    ("dying", 0.95),
    ("fatal", 0.95),
    ("unconscious", 0.95),
    ("immediate rescue", 0.95),
    ("collapse", 0.85),
    ("collapsed", 0.85),
    ("starving", 0.9),
)

_HIGH_INDICATORS: tuple[tuple[str, float], ...] = (
    ("urgently", 0.95),
    ("urgent", 0.95),
    ("immediately", 0.95),
    ("immediate", 0.9),
    ("asap", 0.9),
    ("emergency", 0.9),
    ("right away", 0.9),
    ("running out", 0.85),
    ("exhausted", 0.85),
    ("no heat", 0.85),
    ("subzero", 0.85),
    ("below zero", 0.85),
    ("tonight", 0.8),
    ("severe cold", 0.85),
    ("desperately", 0.9),
)

_MEDIUM_INDICATORS: tuple[tuple[str, float], ...] = (
    ("soon", 0.85),
    ("this week", 0.85),
    ("next few days", 0.85),
    ("shortly", 0.8),
    ("upcoming", 0.8),
    ("running low", 0.85),
    ("replenish", 0.8),
    ("needed", 0.7),
    ("need", 0.65),
    ("requesting", 0.7),
    ("require", 0.65),
)

_LOW_INDICATORS: tuple[tuple[str, float], ...] = (
    ("non-urgent", 1.0),
    ("non urgent", 1.0),
    ("not urgent", 0.95),
    ("routine", 0.95),
    ("when possible", 0.9),
    ("no rush", 0.9),
    ("buffer stock", 0.9),
    ("backup", 0.85),
    ("reserve", 0.8),
    ("scheduled", 0.85),
    ("monthly", 0.85),
)

_LOCATION_STOPWORDS = {
    "we",
    "they",
    "them",
    "us",
    "our",
    "the",
    "a",
    "an",
    "this",
    "that",
    "these",
    "those",
    "families",
    "people",
    "residents",
    "children",
    "shelter",
    "camp",
    "center",
    "centre",
    "hospital",
    "clinic",
    "school",
    "urgent",
    "urgently",
    "emergency",
    "critical",
    "immediately",
    "asap",
    "winter",
    "cold",
    "need",
    "needed",
    "please",
    "help",
    "today",
    "tonight",
    "tomorrow",
    "morning",
    "evening",
    "night",
    "blankets",
    "food",
    "water",
    "kits",
    "medical",
    "supplies",
    "clothing",
    "clothes",
}

_GENERIC_FACILITY_PHRASES = {
    "a shelter",
    "the shelter",
    "shelter",
    "a camp",
    "the camp",
    "camp",
    "the center",
    "a center",
    "the hospital",
    "a hospital",
    "the clinic",
    "a clinic",
}

_SHELTER_LOCATION_CONTEXT_RE = re.compile(
    r"\b(?:staying\s+at|at|in|to|from|inside|near)\s+(?:a|the)?\s*shelter\b",
    re.IGNORECASE,
)


def _match_phrase(text_lower: str, phrase: str) -> list[re.Match[str]]:
    pattern = re.compile(rf"\b{re.escape(phrase)}\b", re.IGNORECASE)
    return list(pattern.finditer(text_lower))


def _is_shelter_only_location_context(message: str, matches: list[re.Match[str]]) -> bool:
    """Avoid misclassifying 'staying at a shelter in Ludhiana' as a request for shelter kits."""
    context_spans = [m.span() for m in _SHELTER_LOCATION_CONTEXT_RE.finditer(message)]
    if not context_spans:
        return False

    for match in matches:
        start, end = match.span()
        inside_location_phrase = any(
            ctx_start <= start and end <= ctx_end
            for ctx_start, ctx_end in context_spans
        )
        if not inside_location_phrase:
            return False
    return True


def _detect_categories(message: str) -> tuple[list[str], float, bool]:
    """Identify matching relief categories and return (categories, confidence, is_ambiguous)."""
    text_lower = message.lower()
    matched: list[tuple[str, float]] = []

    for rule in _CATEGORY_RULES:
        best_weight = 0.0
        for phrase, weight in rule.phrases:
            matches = _match_phrase(text_lower, phrase)
            if not matches:
                continue
            if rule.name == "Shelter" and phrase == "shelter":
                if _is_shelter_only_location_context(message, matches):
                    continue
            best_weight = max(best_weight, weight)
        if best_weight > 0:
            matched.append((rule.name, best_weight))

    if not matched:
        return ["Other"], 0.25, True

    categories = [name for name, _ in matched]
    avg_weight = sum(weight for _, weight in matched) / len(matched)
    confidence = round(min(0.98, max(0.55, avg_weight)), 2)
    return categories, confidence, False


def _parse_numeric_token(raw: str) -> Optional[int]:
    cleaned = raw.strip().lower().replace(",", "")
    if cleaned in _NUMBER_WORDS:
        return _NUMBER_WORDS[cleaned]
    if cleaned.isdigit():
        value = int(cleaned)
        return value if value > 0 else None
    return None


def _match_category_for_fragment(fragment: str) -> tuple[Optional[str], str]:
    fragment_lower = fragment.lower()
    for rule in _CATEGORY_RULES:
        for phrase, _ in rule.phrases:
            if phrase == "shelter" and _is_shelter_only_location_context(
                fragment, _match_phrase(fragment_lower, phrase)
            ):
                continue
            if re.search(rf"\b{re.escape(phrase)}\b", fragment_lower):
                return rule.name, rule.default_unit
    return None, "units"


def _normalize_item_label(item_fragment: str, category: str) -> str:
    cleaned = re.sub(r"\s+", " ", item_fragment).strip(" ,.;:-")
    if not cleaned:
        return category
    if cleaned.lower().startswith("of "):
        cleaned = cleaned[3:].strip()
    if not cleaned:
        return category
    return cleaned[0].upper() + cleaned[1:]


def _extract_items_and_quantities(
    message: str, detected_categories: list[str]
) -> tuple[list[ExtractedItem], float, list[str]]:
    """Extract numeric quantities and associated relief items without inventing missing numbers."""
    number_words_alt = "|".join(_NUMBER_WORDS.keys())
    qty_pattern = re.compile(
        rf"\b(?P<qty>\d[\d,]*|{number_words_alt})\s+"
        rf"(?:(?P<unit>{_UNIT_WORDS})\s+(?:of\s+)?)?"
        rf"(?P<noun>[a-zA-Z][a-zA-Z-]*(?:\s+[a-zA-Z][a-zA-Z-]*){{0,2}})",
        re.IGNORECASE,
    )

    extracted: list[ExtractedItem] = []
    seen_keys: set[tuple[str, Optional[int]]] = set()
    conflict_reasons: list[str] = []

    for match in qty_pattern.finditer(message):
        qty_value = _parse_numeric_token(match.group("qty"))
        if qty_value is None:
            continue

        unit_raw = match.group("unit")
        noun_raw = match.group("noun") or ""

        # Trim trailing stop words such as "for", "in", "at", "and", "to".
        noun_tokens = noun_raw.split()
        trimmed_tokens: list[str] = []
        for token in noun_tokens:
            if token.lower() in {"for", "in", "at", "near", "from", "to", "and", "or", "with", "of", "on"}:
                break
            trimmed_tokens.append(token)
        noun_clean = " ".join(trimmed_tokens).strip()
        if not noun_clean:
            continue

        first_word = noun_clean.split()[0].lower()
        if first_word in _NON_ITEM_NOUNS:
            continue

        category, default_unit = _match_category_for_fragment(noun_clean)
        if category is None:
            continue

        unit = unit_raw.lower() if unit_raw else default_unit
        item_name = _normalize_item_label(noun_clean, category)
        dedup_key = (category, qty_value)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        raw_parts = [match.group("qty").strip()]
        if unit_raw:
            raw_parts.append(unit_raw.strip())
            if re.search(rf"\b{re.escape(unit_raw)}\s+of\b", match.group(0), re.IGNORECASE):
                raw_parts.append("of")
        raw_parts.append(noun_clean)

        extracted.append(
            ExtractedItem(
                item_name=item_name,
                category=category,
                quantity=qty_value,
                unit=unit,
                raw_text=" ".join(raw_parts),
                confidence=0.95,
            )
        )

    # Check if categories were detected without any explicit numeric quantity.
    categories_with_qty = {item.category for item in extracted}
    missing_qty_categories = [
        cat
        for cat in detected_categories
        if cat != "Other" and cat not in categories_with_qty
    ]
    for cat in missing_qty_categories:
        extracted.append(
            ExtractedItem(
                item_name=cat,
                category=cat,
                quantity=None,
                unit="units",
                raw_text=cat.lower(),
                confidence=0.4,
            )
        )

    # Detect conflicting quantities for the exact same category when explicitly contradictory.
    qty_by_category: dict[str, set[int]] = {}
    for item in extracted:
        if item.quantity is not None:
            qty_by_category.setdefault(item.category, set()).add(item.quantity)
    for cat, qtys in qty_by_category.items():
        if len(qtys) > 1:
            conflict_reasons.append(
                f"Conflicting quantities detected for {cat}: {sorted(qtys)}."
            )

    if not extracted:
        return [], 0.2, conflict_reasons

    explicit_items = [item for item in extracted if item.quantity is not None]
    if explicit_items and not missing_qty_categories:
        qty_confidence = 0.95 if not conflict_reasons else 0.6
    elif explicit_items and missing_qty_categories:
        qty_confidence = 0.6
    else:
        qty_confidence = 0.2

    return extracted, qty_confidence, conflict_reasons


def _clean_location_candidate(candidate: str) -> Optional[str]:
    text = re.sub(r"\s+", " ", candidate).strip(" ,.;:!?")
    if not text:
        return None

    # Cut off trailing non-location clauses.
    text = re.split(
        r"\b(?:urgently|immediately|asap|right\s+away|because|due\s+to|since|where|who|which|please|today|tonight|this\s+week)\b",
        text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" ,.;:!?")

    if not text or text.lower() in _GENERIC_FACILITY_PHRASES:
        return None

    words = text.split()
    filtered_words = [w for w in words if w.lower() not in _LOCATION_STOPWORDS]
    if not filtered_words:
        return None

    # Require at least one capitalized token or explicit admin keyword (Sector/Ward/District/Valley).
    has_proper_or_admin = any(
        (w[0].isupper() and w.lower() not in _LOCATION_STOPWORDS)
        or w.lower() in {"district", "sector", "ward", "zone", "valley", "block"}
        for w in words
    )
    if not has_proper_or_admin:
        return None

    cleaned = " ".join(words)
    if len(cleaned) < 2:
        return None
    return cleaned


def _extract_location(message: str) -> tuple[Optional[str], float, list[str]]:
    """Extract an explicitly named city, district, locality, or named shelter."""
    # Prefer specific city/district after a generic shelter phrase:
    # e.g. "staying at a shelter in Ludhiana" -> "Ludhiana"
    shelter_city_pattern = re.compile(
        r"\b(?:shelter|camp|center|centre|clinic|hospital)\s+(?:in|at|near)\s+"
        r"(?P<loc>[A-Z][A-Za-z0-9'-]+(?:\s+(?:District|Valley|Basin|City|Town|North|South|East|West|[A-Z][A-Za-z0-9'-]+)){0,3}"
        r"(?:,\s*(?:Sector|Ward|Zone|Block)\s*[A-Za-z0-9-]+)?)",
    )

    general_loc_pattern = re.compile(
        r"\b(?:in|at|near|for|from|around|to)\s+(?:the\s+|a\s+)?"
        r"(?P<loc>[A-Z][A-Za-z0-9'-]+(?:\s+(?:District|Sector|Ward|Zone|Valley|Basin|Shelter|Camp|Center|Centre|Foothills|Pass|Ridge|Hub|[A-Z0-9][A-Za-z0-9'-]*)){0,3}"
        r"(?:,\s*(?:Sector|Ward|Zone|Block)\s*[A-Za-z0-9-]+)?)",
    )

    candidates: list[str] = []
    for match in shelter_city_pattern.finditer(message):
        cleaned = _clean_location_candidate(match.group("loc"))
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)

    if not candidates:
        for match in general_loc_pattern.finditer(message):
            cleaned = _clean_location_candidate(match.group("loc"))
            if cleaned and cleaned not in candidates:
                candidates.append(cleaned)

    if not candidates:
        return None, 0.15, []

    if len(candidates) == 1:
        return candidates[0], 0.92, []

    return (
        candidates[0],
        0.55,
        [f"Multiple possible locations detected ({', '.join(candidates)}). Please verify."],
    )


def _classify_priority(message: str) -> tuple[str, float, list[str]]:
    """Classify urgency using transparent weighted priority indicators."""
    text_lower = message.lower()
    scores: dict[str, float] = {
        "Critical": 0.0,
        "High": 0.0,
        "Medium": 0.0,
        "Low": 0.0,
    }

    indicator_groups = (
        ("Critical", _CRITICAL_INDICATORS),
        ("High", _HIGH_INDICATORS),
        ("Medium", _MEDIUM_INDICATORS),
        ("Low", _LOW_INDICATORS),
    )

    for level, indicators in indicator_groups:
        for phrase, weight in indicators:
            if _match_phrase(text_lower, phrase):
                scores[level] = max(scores[level], weight)

    reasons: list[str] = []
    has_urgent = scores["Critical"] > 0 or scores["High"] > 0
    has_low = scores["Low"] > 0
    if has_urgent and has_low:
        reasons.append("Conflicting urgency indicators (both urgent and non-urgent cues found).")

    # Select highest weighted priority tier; Critical > High > Low > Medium on ties.
    for level in ("Critical", "High", "Low", "Medium"):
        if scores[level] > 0:
            if level == "Medium" and not reasons:
                return "Medium", round(max(0.7, scores[level]), 2), reasons
            if not has_urgent or not has_low:
                return level, round(min(0.96, max(0.72, scores[level])), 2), reasons
            return level, 0.5, reasons

    return "Medium", 0.55, ["No explicit urgency indicator found; defaulted to Medium."]


def _format_category_summary(categories: list[str]) -> str:
    if not categories:
        return "Other"
    if len(categories) == 1:
        return categories[0]
    if len(categories) == 2:
        return f"{categories[0]} and {categories[1]}"
    return f"{', '.join(categories[:-1])}, and {categories[-1]}"


def classify_relief_message(message: str) -> ClassificationResponse:
    """Analyze a natural-language relief request into structured fields with confidence and review flags."""
    original_message = message
    normalized = message.strip()

    categories, category_conf, category_unclear = _detect_categories(normalized)
    items, quantity_conf, quantity_conflicts = _extract_items_and_quantities(
        normalized, categories
    )
    location, location_conf, location_notes = _extract_location(normalized)
    priority, priority_conf, priority_notes = _classify_priority(normalized)

    overall_confidence = round(
        0.30 * category_conf
        + 0.25 * quantity_conf
        + 0.25 * location_conf
        + 0.20 * priority_conf,
        2,
    )

    review_reasons: list[str] = []
    if category_unclear:
        review_reasons.append("Requested supply category could not be reliably identified.")
    if location is None:
        review_reasons.append("Location is missing or could not be reliably identified.")
    review_reasons.extend(location_notes)

    missing_qty_items = [item.item_name for item in items if item.quantity is None]
    if not items:
        review_reasons.append("No item quantity could be extracted from the message.")
    elif missing_qty_items:
        review_reasons.append(
            f"Numeric quantity is missing for: {', '.join(missing_qty_items)}."
        )
    review_reasons.extend(quantity_conflicts)
    review_reasons.extend(priority_notes)

    if overall_confidence < CONFIDENCE_REVIEW_THRESHOLD and not review_reasons:
        review_reasons.append(
            f"Overall classification confidence ({overall_confidence:.2f}) is below review threshold ({CONFIDENCE_REVIEW_THRESHOLD:.2f})."
        )

    # Deduplicate reasons while preserving order.
    deduped_reasons = list(dict.fromkeys(review_reasons))
    needs_review = bool(
        deduped_reasons
        or overall_confidence < CONFIDENCE_REVIEW_THRESHOLD
        or location is None
        or category_unclear
        or not any(item.quantity is not None for item in items)
    )

    primary_category_name = categories[0] if categories else "Other"
    primary_db_category = CATEGORY_TO_DB_MAP.get(
        primary_category_name, ReliefCategory.OTHER
    )
    priority_level = PRIORITY_TO_DB_MAP.get(priority, ReliefPriority.MEDIUM)

    return ClassificationResponse(
        original_message=original_message,
        category=_format_category_summary(categories),
        detected_categories=categories,
        primary_db_category=primary_db_category,
        items=items,
        location=location,
        priority=priority,
        priority_level=priority_level,
        confidence=overall_confidence,
        field_confidence=FieldConfidence(
            category=category_conf,
            quantity=quantity_conf,
            location=location_conf,
            priority=priority_conf,
        ),
        needs_review=needs_review,
        review_reasons=deduped_reasons,
        classification_method=CLASSIFICATION_METHOD,
    )
