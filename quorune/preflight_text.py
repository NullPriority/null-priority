"""Oracle-text parsing, ability/static classification, and land/cost checks for preflight."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .carddb import CardDatabase, CardRecord
from .compiler.chosen_basic_land_entry import basic_land_entry_choice_handler
from .compiler.entry_state_templates import static_entry_state_handler
from .compiler.program_generation import rulings_source_hash
from .mana import extract_mana_modes
from .util import mana_cost_to_vector


_BUILTIN_STATIC_KEYWORDS = {
    # These keywords are consumed authoritatively by timing, attack, target,
    # destruction, or state-based-action code rather than semantic programs.
    "deathtouch",
    "flash",
    "flying",
    "haste",
    "hexproof",
    "indestructible",
    "infect",
    "lifelink",
    "protection",
    "reach",
    "shadow",
    "shroud",
    "toxic",
    "vigilance",
    "wither",
}

_BUILTIN_MATERIAL_KEYWORDS = {
    "affinity",
    "channel",
    "convoke",
    "flash",
    "kicker",
    "metalcraft",
    "overload",
    "storm",
}

_MATERIAL_KEYWORDS = {
    "bestow",
    "craft",
    "crew",
    "cumulative upkeep",
    "cycling",
    "deathtouch",
    "delirium",
    "double strike",
    "dredge",
    "enchant",
    "equip",
    "evoke",
    "explore",
    "fabricate",
    "first strike",
    "flying",
    "haste",
    "hexproof",
    "indestructible",
    "infect",
    "lifelink",
    "menace",
    "populate",
    "protection",
    "reach",
    "shadow",
    "shroud",
    "station",
    "trample",
    "transform",
    "toxic",
    "vigilance",
    "ward",
    "wither",
}


def _without_parenthetical_reminder(text: str, *, preserve_offsets: bool = False) -> str:
    """Remove balanced parenthetical reminder text from Oracle text.

    Reminder text frequently contains colons, trigger words, and token mana
    abilities that are not separate abilities of the printed card. Treating
    those fragments as source abilities makes preflight over-count coverage
    and makes the activated-ability parser expose impossible actions.
    """

    result: list[str] = []
    depth = 0
    for character in text:
        reminder = character == "(" or depth > 0
        if character == "(":
            depth += 1
        elif character == ")" and depth:
            depth -= 1
        if not reminder:
            result.append(character)
        elif preserve_offsets:
            result.append("\n" if character == "\n" else " ")
    return "".join(result)


def _without_quoted_granted_text(text: str) -> str:
    """Remove quoted abilities granted to another object.

    The enclosing static ability remains material. The quoted activated or
    triggered ability is not itself an ability of the source card.
    """

    result: list[str] = []
    quoted = False
    for character in text:
        if character in {'"', "“", "”"}:
            quoted = not quoted
            continue
        if not quoted:
            result.append(character)
    return "".join(result)


def _material_oracle_text(record: CardRecord) -> str:
    # The compact database prefixes each face in its combined display text
    # (``Face Name: Oracle text``).  Those labels are not activated-ability
    # costs.  Inspect the actual face texts so transform/modal cards do not
    # acquire phantom colon abilities during preflight.
    if record.faces:
        return "\n//\n".join(
            _without_parenthetical_reminder(
                str(face.get("oracle_text") or "")
            )
            for face in record.faces
            if str(face.get("oracle_text") or "").strip()
        )
    return _without_parenthetical_reminder(record.oracle_text)


def _printed_activated_abilities(record: CardRecord) -> tuple[Any, ...]:
    from .compiler.activated_ability_catalog import specialize_compiled_activation_costs
    from .compiler.activated_costs import parse_compiled_activated_abilities
    return specialize_compiled_activation_costs(parse_compiled_activated_abilities(
        card_name=record.name,
        oracle_text=_without_quoted_granted_text(
            _material_oracle_text(record)
        ),
        keywords=record.keywords,
    ), source_name=record.name)


def _printed_trigger_lines(record: CardRecord) -> list[str]:
    if not record.is_permanent_spell:
        return []
    return [
        line
        for line in _material_oracle_text(record).splitlines()
        if any(
            marker in line.casefold()
            for marker in ("when ", "whenever ", "at the beginning")
        )
    ]


def _printed_static_lines(record: CardRecord, *, abilities: tuple[Any, ...]) -> list[str]:
    """Return conservative material permanent text not otherwise categorized."""

    if not record.is_permanent_spell:
        return []
    activated_effects = {
        ability.effect_text.casefold().strip().rstrip(".")
        for ability in abilities
    }
    rows: list[str] = []
    for raw_line in _material_oracle_text(record).splitlines():
        line = raw_line.strip()
        lower = line.casefold()
        if not line or line in {"//"} or line.startswith("•"):
            continue
        if any(
            marker in lower
            for marker in ("when ", "whenever ", "at the beginning")
        ):
            continue
        if ":" in line and any(
            effect and effect in lower for effect in activated_effects
        ):
            continue
        # Keyword action/cost lines are accounted for separately.
        if any(
            lower.startswith(prefix)
            for prefix in (
                "affinity ",
                "cycling ",
                "equip ",
                "crew ",
                "station",
                "evoke",
                "bestow ",
                "craft with ",
            )
        ):
            continue
        rows.append(line)
    return rows


def _static_lines_needing_program(record: CardRecord, *, abilities: tuple[Any, ...]) -> list[str]:
    rows: list[str] = []
    for line in _printed_static_lines(record, abilities=abilities):
        lower = line.casefold().strip().rstrip(".")
        if lower in _BUILTIN_STATIC_KEYWORDS:
            continue
        keyword_parts = [
            part.strip() for part in lower.split(",") if part.strip()
        ]
        if keyword_parts and all(
            part in _BUILTIN_STATIC_KEYWORDS
            or (
                part.startswith("protection from ")
                and "protection" in _BUILTIN_STATIC_KEYWORDS
            )
            for part in keyword_parts
        ):
            continue
        if record.is_land and static_entry_state_handler(
            line,
            source_name=record.name,
        ) is not None:
            continue
        rows.append(line)
    return rows


def _mana_ability_requires_semantics(
    record: CardRecord,
    *,
    commander_identity: tuple[str, ...] = (),
    effect_text: str | None = None,
) -> bool:
    """Whether generic mana production would lose a restriction or effect."""

    if effect_text is not None and re.search(
        r"activate only if you control "
        r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten) "
        r"or more (?:artifacts?|creatures?|lands?)",
        effect_text,
        re.IGNORECASE,
    ):
        # The authoritative activation-condition grammar validates this
        # public minimum-permanent predicate before exposing or using the
        # mana ability.
        return False
    if effect_text is not None and re.fullmatch(
        r"add (?:\{[WUBRGC0-9]+\})+(?: or (?:\{[WUBRGC0-9]+\})+)*\.",
        effect_text.strip(),
        re.IGNORECASE,
    ):
        return False
    if (
        "one mana of any color in your commander's color identity"
        in record.oracle_text.casefold()
    ):
        return False
    modes = extract_mana_modes(record, commander_identity)
    return any(
        mode.conditional
        or mode.requires_choice
        or any(
            str(effect.get("op") or "")
            not in {"damage_self", "pay_life"}
            for effect in mode.side_effects
        )
        for mode in modes
    )


def _kernel_compiles_cast_cost(record: CardRecord) -> bool:
    _, complex_symbols = mana_cost_to_vector(record.mana_cost)
    if any(symbol.endswith("/P") for symbol in complex_symbols):
        from .rules.casting.face_queries import printed_phyrexian_cast_options

        return bool(printed_phyrexian_cast_options(record.mana_cost, x_value=0, commander_tax=0))
    for symbol in complex_symbols:
        if symbol == "X":
            continue
        parts = symbol.split("/")
        if len(parts) == 2 and (
            all(part in "WUBRGC" and len(part) == 1 for part in parts)
            or (
                "2" in parts
                and any(
                    part in "WUBRGC" and len(part) == 1
                    for part in parts
                )
            )
        ):
            continue
        return False
    return True


def _generic_land_status(
    record: CardRecord, trusted_programs=(), source_lines=(), *, abilities: tuple[Any, ...],
    bound_composition: tuple[bool, tuple[str, ...]] = (False, ()),
) -> tuple[str, list[str]]:
    from .color_set_mana_abilities import COMMANDER_TYPE_SCRY_MANA_HANDLER_ID

    spends_mana_with_delayed_trigger = any(
        handler.get("handler_id") == COMMANDER_TYPE_SCRY_MANA_HANDLER_ID
        for program in trusted_programs for handler in program.handlers
    )
    bound_choice, bound_grants = bound_composition
    covered_trigger_lines = source_lines if spends_mana_with_delayed_trigger else bound_grants
    oracle = record.oracle_text.casefold()
    compiled_entry = any(
        static_entry_state_handler(line, source_name=record.name) is not None
        for line in _printed_static_lines(record, abilities=abilities)
    ) or any(basic_land_entry_choice_handler(line) is not None for line in source_lines)
    unresolved: list[str] = []
    supported = (
        not oracle
        or "add {" in oracle
        or compiled_entry
        or bound_choice
        or "search your library for a" in oracle
    )
    uncovered_material = "\n".join(
        line.casefold() for line in _material_oracle_text(record).splitlines()
        if line.strip() not in covered_trigger_lines
    )
    if any(marker in uncovered_material for marker in ("when ", "whenever ", "return a land you control")):
        unresolved.append("triggered_ability")
    if "as " in oracle and "enters" in oracle and not supported:
        unresolved.append("replacement_effect")
    return ("trusted_builtin" if supported and not unresolved else "partial"), unresolved


def _card_source_hashes(
    db: CardDatabase,
    record: CardRecord,
) -> tuple[str, str]:
    oracle_hash = hashlib.sha256(record.oracle_text.encode("utf-8")).hexdigest()
    return oracle_hash, rulings_source_hash(db, record)


def _material_effect_categories(record: CardRecord, *, abilities: tuple[Any, ...]) -> list[str]:
    oracle = _material_oracle_text(record).casefold()
    categories: set[str] = set()
    if record.is_instant or record.is_sorcery:
        categories.add("spell_effect")
    if any(ability.mana_ability for ability in abilities):
        categories.add("mana_ability")
    if any(not ability.mana_ability for ability in abilities):
        categories.add("activated_ability")
    if _printed_trigger_lines(record) or (
        record.is_instant or record.is_sorcery
    ) and "storm" in {
        keyword.casefold() for keyword in record.keywords
    }:
        categories.add("triggered_ability")
    if "instead" in oracle:
        categories.add("replacement_effect")
    if any(
        marker in oracle
        for marker in (
            "additional cost",
            "rather than pay",
            "without paying",
            "kicker",
            "overload",
            "convoke",
            "improvise",
            "affinity",
            "{x}",
        )
    ):
        categories.add("cost_option")
    if _printed_static_lines(record, abilities=abilities):
        categories.add("static_ability")
    keywords = {keyword.casefold() for keyword in record.keywords}
    if keywords.intersection(_MATERIAL_KEYWORDS):
        categories.add("combat_or_protection_keyword")
        categories.add("keyword_ability")
    if any(
        marker in oracle
        for marker in (
            "you may cast this card from",
            "you may cast that card",
            "you may play lands from",
            "you may play it this turn",
        )
    ):
        categories.add("zone_permission")
    return sorted(categories)
