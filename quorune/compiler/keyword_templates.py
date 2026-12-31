from __future__ import annotations

from . import regex_working_set as re
from typing import Sequence

from ..commander_pairing import (
    TAGGED_PARTNER_KINDS, pairing_kind_for_material_line,
    partner_with_spec_for_material_line,
)
from ..landwalk import QUALIFIED_LANDWALK_KEYWORDS
from ..cycling_abilities import FIXED_TYPECYCLING_KEYWORD as _TYPECYCLING
from .qualified_hexproof_keywords import qualified_hexproof_keywords
from ..rules.attachment_actions import fixed_equip_ability_spec, fixed_fortify_ability_spec
from ..bloodthirst import BLOODTHIRST_MECHANIC as _BLOODTHIRST_MECHANIC


_RENOWN_MECHANIC = "renown"
_MODULAR_MECHANIC = "modular"
_FIXED_ENTRY_MECHANICS = ("fading", "graft", "vanishing")

_KEYWORD_WITH_VALUE = re.compile(
    rf"^(?P<name>{re.escape(_BLOODTHIRST_MECHANIC)}|{re.escape(_RENOWN_MECHANIC)}|{re.escape(_MODULAR_MECHANIC)}|{'|'.join(map(re.escape, _FIXED_ENTRY_MECHANICS))}|ward|equip|enchant|bushido|rampage|cycling|crew|saddle|dredge|kicker|toxic|"
    r"casualty|champion|cumulative upkeep|echo|evolve|fabricate|persist|undying|riot|tribute|sunburst|unleash|prowess|afterlife|convoke|affinity|morph|megamorph|disguise|bestow|mutate|awaken|evoke|offspring|squad|flashback|harmonize|unearth|embalm|eternalize|blitz|buyback|commander ninjutsu|dash|encore|escape|foretell|freerunning|madness|miracle|mayhem|myriad|ninjutsu|plot|prototype|prowl|sneak|spectacle|surge|warp|web-slinging|suspend|level up|outlast|recover|ripple|reinforce|scavenge|transmute)"
    r"(?:\s+(?P<value>.+))?$",
    re.IGNORECASE,
)
_KNOWN_BARE_KEYWORDS = frozenset(
    "deathtouch|defender|double strike|first strike|flash|flying|haste|"
    "flanking|hexproof|indestructible|infect|lifelink|menace|reach|shadow|shroud|"
    "trample|vigilance|wither|umbra armor|split second|extort|increment|demonstrate|gravestorm|aftermath|start your engines!|bargain".split("|")
) | frozenset(QUALIFIED_LANDWALK_KEYWORDS)


def modular_sunburst_part(part: str) -> bool:
    """The CR 702.44c value is part of one Modular ability."""
    return re.fullmatch(r"Modular\s*—\s*Sunburst\.?", part.strip(), re.IGNORECASE) is not None


def keyword_query_qualifier(text: str) -> tuple[str, str, str] | None:
    """CR 702.1d. Keep the exact term for the shared live object query.

    An unsupported keyword clause must reject the whole subject. None
    means that there was no such clause for this parser to consume.
    """
    from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS

    match = re.fullmatch(
        r"(?P<body>.+?) (?P<relation>with|without|that has|that have) "
        r"(?P<ability>(?:an? .+ ability|[A-Za-z][A-Za-z ]+))",
        text, re.I,
    )
    if match is None:
        return None
    if not match["ability"].isascii():
        raise ValueError("Unsupported keyword ability qualifier")
    ability = " ".join(match["ability"].casefold().split())
    wrapped = re.fullmatch(r"(?:a|an) (?P<label>.+) ability", ability)
    if wrapped:
        ability = wrapped["label"]
    # Match the complete canonical label. Title casing alone can map
    # unrelated Unicode characters onto a supported ASCII keyword.
    canonical = ability.title()
    if canonical not in FIXED_CHARACTERISTIC_KEYWORDS or canonical.casefold() != ability:
        raise ValueError("Unsupported keyword ability qualifier")
    field = "keywords_none" if match["relation"].casefold() == "without" else "keywords_all"
    return match["body"], field, ability


def printed_keyword_parts(material_line: str) -> tuple[str, ...]:
    """Keep commas belonging to a single represented printed keyword."""
    from .ward_cost_templates import is_qualified_ward_clause
    from ..qualified_hexproof import HEXPROOF_TYPES

    # A compact list can sit between sibling abilities. Reuse the complete
    # clause grammars before splitting it into unrelated keyword fragments.
    parts: list[str] = []
    for group in material_line.strip().rstrip(".").split(";"):
        # Normalize repeated source clauses before the shared variant parser.
        group = re.sub(r",\s*(?:and\s+)?from\s+", " and from ", group, flags=re.I)
        fields = re.split(r",(?!\s*(?:and\s+)?from\b)", group, flags=re.I)
        index = 0
        while index < len(fields):
            part = fields[index].strip()
            index += 1
            if part.casefold().startswith("hexproof from "):
                # A valid compact list contains distinct types only.
                stop = min(len(fields), index - 1 + len(HEXPROOF_TYPES))
                for last in range(index + 1, stop):
                    if not fields[last].strip().casefold().startswith("and "):
                        continue
                    candidate = ", ".join(field.strip() for field in fields[index - 1:last + 1])
                    if qualified_hexproof_keywords(candidate):
                        part = candidate
                        index = last + 1
                    break
            elif part.casefold().startswith("ward") and index < len(fields):
                candidate = part + ", " + fields[index].strip()
                if is_qualified_ward_clause(candidate):
                    part = candidate
                    index += 1
                elif index + 1 < len(fields):
                    candidate3 = candidate + ", " + fields[index + 1].strip()
                    if is_qualified_ward_clause(candidate3):
                        part = candidate3
                        index += 2
            parts.append(part)
    return tuple(parts)


def exact_keyword_material(material_line, keywords):
    if "protection" not in {keyword.casefold() for keyword in keywords}:
        return material_line
    from ..ability_fragments import parse_protection_line
    from .oracle_source_text import without_ability_word_label

    unlabeled = without_ability_word_label(material_line)
    if unlabeled is not None and unlabeled != material_line and parse_protection_line(unlabeled):
        return unlabeled
    return material_line


_DASH_KEYWORD_PATTERNS = (
    ("morph", re.compile(r"Morph[—-]", re.I)),
    ("kicker", re.compile(r"Kicker—", re.I)),
    ("squad", re.compile(r"Squad\s*[—–-]", re.I)),
    ("evoke", re.compile(r"Evoke\s*[—–-]", re.I)),
)
_WHOLE_LINE_KEYWORD_PATTERNS = (
    ("enchant", re.compile(r"enchant\s+.+", re.IGNORECASE), True),
    ("flashback", re.compile(r"flashback(?:\s|[—–])", re.IGNORECASE), False),
    ("escape", re.compile(r"escape[—–-]", re.IGNORECASE), False),
    ("buyback", re.compile(r"Buyback[—–-]", re.I), False),
)
_RESOLUTION_ACTION_RE = re.compile(r"(?:support|bolster|amass)\s+.+")
_SUSPEND_VALUE_RE = re.compile(
    r"[1-9][0-9]*[\-\u2013\u2014\ufffd]"
    r"(?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+"
    r"(?:\s+\(.*\))?",
    re.IGNORECASE,
)


def _match_whole_line_keyword(
    text: str,
    material: str,
    known: set[str],
) -> tuple[str, ...] | None:
    if "fortify" in known and fixed_fortify_ability_spec(material) is not None:
        return ("fortify",)
    if fixed_equip_ability_spec(material) is not None:
        return ("equip",)
    for mechanic, pattern in _DASH_KEYWORD_PATTERNS:
        if mechanic in known and pattern.match(material):
            return (mechanic,)
    if "echo" in known:
        if re.match(r"Echo\s*[—–-]", material, re.I):
            return ("echo",)
        from .echo_nodes import parse_variable_echo_cost
        if parse_variable_echo_cost(material) is not None:
            return ("echo",)
    # Apply the same metadata contract to every printed instance, including
    # catalogs listing each specific landcycling keyword separately.
    cycling_parts = [part.strip() for part in material.split(",")]
    if 1 <= len(cycling_parts) <= 4 and all(
        _TYPECYCLING.fullmatch(part)
        and ("typecycling" in known or (
            "cycling" in known and part.split("{", 1)[0].strip().casefold() in known
        ))
        for part in cycling_parts
    ):
        return ("cycling",) * len(cycling_parts)
    # Enchant commas separate target alternatives; Flashback commas/dashes can
    # belong to a nonmana cost; Escape's comma separates mana from exile cost.
    for mechanic, pattern, full in _WHOLE_LINE_KEYWORD_PATTERNS:
        if mechanic in known and (
            pattern.fullmatch(material) if full else pattern.match(material)
        ):
            return (mechanic,)
    if "suspend" in known and re.match(r"Suspend\s+X[\-\u2013\u2014\ufffd]", material, re.I):
        from ..rules.variable_suspend import compile_variable_suspend
        if compile_variable_suspend(material_line=text.strip(), oracle_line=text.strip(), line_index=0) is not None:
            return ("suspend",)
    if (
        "partner with" in known
        and partner_with_spec_for_material_line(material) is not None
    ):
        return ("partner with",)
    return None


def _is_rejected_keyword_part(lower: str) -> bool:
    # Resolution-time keyword actions and bare Fortify must not pass through
    # as printed keyword abilities or via metadata fallback.
    if lower == "proliferate" or lower == "fortify":
        return True
    if lower.startswith("investigate") or lower.startswith(("incubate ", "discover ")):
        return True
    return _RESOLUTION_ACTION_RE.fullmatch(lower) is not None


def _keyword_part_mechanics(part: str, known: set[str]) -> tuple[str, ...] | None:
    lower = part.casefold()
    if _MODULAR_MECHANIC in known and modular_sunburst_part(part):
        return (_MODULAR_MECHANIC,)
    if lower.startswith("hexproof from ") and "hexproof" in known:
        qualified = qualified_hexproof_keywords(part)
        return None if qualified is None else tuple(qualified)
    # A bare variable cannot borrow a definition from a sibling
    # ability or pass through the metadata fallback as a fixed cost.
    if re.match(r"ward\b", lower) and "{x}" in lower:
        from .ward_cost_templates import is_qualified_ward_clause
        if not is_qualified_ward_clause(part) or "ward" not in known:
            return None
        return ("ward",)
    if _is_rejected_keyword_part(lower):
        return None
    if lower in _KNOWN_BARE_KEYWORDS or lower in known:
        return (lower,)
    keyword_part = re.sub(
        r"^(Cumulative upkeep)[—–]\s*",
        r"\1 ",
        part,
        flags=re.IGNORECASE,
    )
    keyword_part = re.sub(
        r"^(Ward)[—–-]\s*",
        r"\1 ",
        keyword_part,
        flags=re.IGNORECASE,
    )
    match = _KEYWORD_WITH_VALUE.fullmatch(keyword_part)
    if match and match.group("name").casefold() in known:
        mechanic = match.group("name").casefold()
        if mechanic == "suspend" and _SUSPEND_VALUE_RE.fullmatch(
            str(match.group("value") or "")
        ) is None:
            return None
        return (mechanic,)
    if lower.startswith("protection from ") and "protection" in known:
        return ("protection",)
    return None


def keyword_mechanics(
    text: str,
    card_keywords: Sequence[str],
) -> tuple[str, ...] | None:
    """Recognize a complete Oracle line made only of printed keywords."""

    # This static sentence has no printed Station keyword. Send the exact
    # source to the same gated modifier node used with keyword metadata.
    from ..station import StationModifier
    modifier = StationModifier.bind(text)
    if modifier is not None:
        return (modifier.value,)
    known = {keyword.casefold() for keyword in card_keywords}
    if "unearth" in known:
        from ..unearth import ENERGY_UNEARTH_MATERIAL

        if text == ENERGY_UNEARTH_MATERIAL:
            return ("unearth",)
    if "madness" in known and text.casefold().startswith("madness\u2014"):
        from ..madness import life_madness_cost
        if life_madness_cost(text.rstrip(".") + "."):
            return ("madness",)
    if "companion" in known:
        from ..rules.activated_companion import matches_keyword as activated_companion_matches
        if activated_companion_matches(text):
            return ("companion",)
        from ..rules.commander_companion_roles import SINGLETON_COMPANION_CLAUSE

        if " ".join(text.split()).casefold() == SINGLETON_COMPANION_CLAUSE:
            return ("companion",)
    if "partner" in known:
        pairing_kind = pairing_kind_for_material_line(text.strip())
        if pairing_kind in TAGGED_PARTNER_KINDS:
            return (pairing_kind.value,)
    material = text.rstrip(".").strip()
    if "recover" in known:
        from .fractional_life_payment_templates import recover_half_life_price_from_line
        if recover_half_life_price_from_line(text.strip()) is not None:
            return ("recover",)
    if material.casefold().startswith((
        "equip abilities you activate of other equipment ", "ninjutsu abilities you activate ",
    )):
        return None
    whole_line = _match_whole_line_keyword(text, material, known)
    if whole_line is not None:
        return whole_line
    parts = printed_keyword_parts(material)
    if not parts:
        return None
    mechanics: list[str] = []
    for part in parts:
        parsed = _keyword_part_mechanics(part, known)
        if parsed is None:
            return None
        mechanics.extend(parsed)
    return tuple(mechanics)
