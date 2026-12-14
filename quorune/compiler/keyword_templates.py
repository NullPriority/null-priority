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
from ..rules.attachment_actions import fixed_equip_ability_spec


_BLOODTHIRST_MECHANIC = "bloodthirst"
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


def printed_keyword_parts(material_line: str) -> tuple[str, ...]:
    """Keep commas belonging to a single represented printed keyword."""
    from .ward_cost_templates import is_qualified_ward_clause

    if is_qualified_ward_clause(material_line) or (
        ", " in material_line and qualified_hexproof_keywords(material_line)
    ):
        return (material_line.strip().rstrip("."),)
    return tuple(part.strip() for part in re.split(
        r";|,(?!\s*(?:and\s+)?from\b)", material_line.rstrip("."), flags=re.I))


def exact_keyword_material(material_line, keywords):
    if "protection" not in {keyword.casefold() for keyword in keywords}:
        return material_line
    from ..ability_fragments import parse_protection_line
    from .oracle_source_text import without_ability_word_label

    unlabeled = without_ability_word_label(material_line)
    if unlabeled is not None and unlabeled != material_line and parse_protection_line(unlabeled):
        return unlabeled
    return material_line


def keyword_mechanics(
    text: str,
    card_keywords: Sequence[str],
) -> tuple[str, ...] | None:
    """Recognize a complete Oracle line made only of printed keywords."""

    known = {keyword.casefold() for keyword in card_keywords}
    if "madness" in known and text.casefold().startswith("madness\u2014"):
        from ..madness import life_madness_cost
        if life_madness_cost(text.rstrip(".") + "."):
            return ("madness",)
    if "companion" in known:
        from ..rules.activated_companion import matches_keyword as activated_companion_matches
        if activated_companion_matches(text):
            return ('companion',)
        from ..rules.commander_companion_roles import SINGLETON_COMPANION_CLAUSE

        if " ".join(text.split()).casefold() == SINGLETON_COMPANION_CLAUSE:
            return ("companion",)
    if 'partner' in known:
        pairing_kind = pairing_kind_for_material_line(text.strip())
        if pairing_kind in TAGGED_PARTNER_KINDS:
            return (pairing_kind.value,)
    material = text.rstrip(".").strip()
    if 'recover' in known:
        from .fractional_life_payment_templates import recover_half_life_price_from_line
        if recover_half_life_price_from_line(text.strip()) is not None:return ('recover',)
    if material.casefold().startswith((
        "equip abilities you activate of other equipment ", "ninjutsu abilities you activate ",
    )):
        return None
    if fixed_equip_ability_spec(material) is not None:
        return ("equip",)
    if 'morph' in known and re.match(r'Morph[—-]', material, re.I):
        return ('morph',)
    if 'kicker' in known and re.match(r'Kicker—',material,re.I):
        return ('kicker',)
    if "evoke" in known and re.match(r"Evoke\s*[—–-]", material, re.I):
        return ("evoke",)
    if "echo" in known and re.match(r"Echo\s*[—–-]", material, re.I):
        return ("echo",)
    if _TYPECYCLING.fullmatch(material) and (
        "typecycling" in known or ("cycling" in known and material.split(" {", 1)[0].casefold() in known)
    ):
        return ("cycling",)
    cycling_parts = [part.strip() for part in material.split(",")]
    if (
        "typecycling" in known
        and 2 <= len(cycling_parts) <= 4
        and all(_TYPECYCLING.fullmatch(part) for part in cycling_parts)
    ):
        return ("cycling",) * len(cycling_parts)
    if "enchant" in known and re.fullmatch(
        r"enchant\s+.+",
        material,
        re.IGNORECASE,
    ):
        # Commas inside an Enchant restriction separate target alternatives,
        # not sibling printed keyword abilities. The typed Aura grammar owns
        # the complete restriction after this structural classification.
        return ("enchant",)
    if "flashback" in known and re.match(
        r"flashback(?:\s|[—–])",
        material,
        re.IGNORECASE,
    ):
        # Commas and dashes can be part of a nonmana Flashback cost. Preserve
        # the whole printed ability for the typed Flashback grammar to accept
        # or reject as one source-spanned node.
        return ("flashback",)
    if "escape" in known and re.match(
        r"escape[—–-]",
        material,
        re.IGNORECASE,
    ):
        # Escape's comma separates its alternative mana payment from the
        # fixed other-card exile payment inside one keyword declaration.
        return ("escape",)
    if 'buyback' in known and re.match(r'Buyback[—–-]', material, re.I):
        return ('buyback',)
    if (
        "partner with" in known
        and partner_with_spec_for_material_line(material) is not None
    ):
        return ("partner with",)
    parts = printed_keyword_parts(material)
    if not parts:
        return None
    mechanics: list[str] = []
    for part in parts:
        lower = part.casefold()
        if lower.startswith('hexproof from ') and 'hexproof' in known:
            qualified=qualified_hexproof_keywords(part)
            if qualified is None:return None
            mechanics.extend(qualified);continue
        if lower == "proliferate":
            # Proliferate is a keyword action whose imperative instruction
            # executes during resolution, not a keyword ability carried by
            # the source. Let the closed resolution grammar own it.
            return None
        if lower.startswith("investigate"):
            # Investigate is a resolution-time keyword action. The fixed
            # token-production grammar owns its complete instruction rather
            # than treating it as a printed keyword ability.
            return None
        if lower.startswith(('incubate ','discover ')):
            # This keyword action belongs to the closed resolution grammar.
            return None
        if re.fullmatch(r"support\s+.+", lower):
            # Support is a keyword action whose target set depends on whether
            # the instruction's source is a permanent or an instant/sorcery.
            # Let the source-context-aware resolution grammar own it.
            return None
        if re.fullmatch(r"bolster\s+.+", lower):
            # Bolster is a resolution-time keyword action whose eligible
            # creature set depends on current effective toughness.
            return None
        if re.fullmatch(r"amass\s+.+", lower):
            # Amass is a staged resolution-time keyword action. The closed
            # effect grammar owns its subtype and amount.
            return None
        if lower in _KNOWN_BARE_KEYWORDS or lower in known:
            mechanics.append(lower)
            continue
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
            if mechanic == "suspend" and re.fullmatch(
                r"[1-9][0-9]*[\-\u2013\u2014\ufffd]"
                r"(?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+"
                r"(?:\s+\(.*\))?",
                str(match.group("value") or ""),
                re.IGNORECASE,
            ) is None:
                return None
            mechanics.append(mechanic)
            continue
        if lower.startswith("protection from ") and "protection" in known:
            mechanics.append("protection")
            continue
        return None
    return tuple(mechanics)
