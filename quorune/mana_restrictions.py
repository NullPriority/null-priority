from __future__ import annotations

"""Typed production and spending contexts for restricted mana units."""


import json

from .mana_restriction_model import (
    _token, _typed_restriction, canonical_mana_spend_restriction, valid_mana_spend_restriction,
    ROOM_CAST_UNLOCK_MANA_RESTRICTION, ROOM_UNLOCK_MANA_SPEND_CONTEXT, ROOM_UNLOCK_SPEND_KIND,
)
from .mana_spend_rules import decode_mana_spend_rule
from .mana_spending_model import ManaSpendingMode

_CONTEXT_PREFIX = "mana-spend-v1"
_BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX = "mana-spend-battlefield-creature-ability-v1"
_EXILED_SPELL_ANY_TYPE_PREFIX = "mana-spend-exiled-spell-any-type-v1:"
_ACQUIRED_ABILITY_ANY_COLOR_PREFIX = "mana-spend-acquired-ability-any-color-v1:"
_EXILE_PLAY_CASTER_FIELD = ";exile-play-caster="
_EXILE_PLAY_COLOR_CASTER_FIELD = ";exile-play-color-caster="
_SPELL_ORIGIN_FIELD = "cast-origin"
_EXILE_ORIGIN_TAIL = ";" + _SPELL_ORIGIN_FIELD + "=exile"
_LEGACY_RESTRICTION_TAILS = {
    ("spend this mana only to", "cast room spells and unlock doors"): ROOM_CAST_UNLOCK_MANA_RESTRICTION,
    (
        "spend this mana only to",
        "cast artifact spells or activate abilities of artifacts",
    ): "artifact_spell_or_ability",
    (
        "spend this mana only to",
        "cast an artifact spell",
    ): "artifact_spell_only",
    (
        "spend this mana only to",
        "cast a creature spell",
    ): "creature_spell_only",
    (
        "spend this mana only to",
        "cast a spell with devoid",
    ): "devoid_spell_only",
    (
        "spend this mana only to",
        "cast a legendary spell, and that spell can't be countered",
    ): "legendary_spell_uncounterable",
    (
        "spend this mana only to",
        "cast a legendary spell and that spell can't be countered",
    ): "legendary_spell_uncounterable",
    (
        "this mana can't be spent to",
        "cast nonartifact spells",
    ): "nonartifact_spell_prohibited",
    (
        "this mana can't be spent to",
        "cast a nonartifact spell",
    ): "nonartifact_spell_prohibited",
}


def _typed_context(
    kind: str, type_line: str, *, source_zone: str | None = None, source_type_line: str | None = None,
) -> str:
    from .characteristic_evaluation import type_parts

    if kind not in {"spell", "ability"}:
        raise ValueError("mana spend context kind is unsupported")
    types, subtypes, supertypes = type_parts(type_line)
    fields = {
        "kind": kind,
        "types": ",".join(sorted(_token(value) for value in types)),
        "subtypes": ",".join(sorted(_token(value) for value in subtypes)),
        "supertypes": ",".join(sorted(_token(value) for value in supertypes)),
    }
    source_types = types if source_type_line is None else type_parts(source_type_line)[0]
    prefix = (
        _BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX
        if kind == "ability" and source_zone == "battlefield" and "creature" in source_types
        else _CONTEXT_PREFIX
    )
    return prefix + ";" + ";".join(
        f"{field}={fields[field]}"
        for field in ("kind", "types", "subtypes", "supertypes")
    )


def spell_mana_spend_context(type_line: str) -> str:
    """Encode public spell characteristics consumed by restriction predicates."""

    return _typed_context("spell", type_line)


def with_devoid_spell_fact(spend_context: str) -> str:
    if not isinstance(spend_context, str) or not spend_context.startswith(_SPELL_CONTEXT):
        raise ValueError("Devoid mana spending requires an ordinary spell context")
    return spend_context if ";devoid=1" in spend_context.split(";") else spend_context + ";devoid=1"


def _has_devoid_spell_fact(spend_context: str | None) -> bool:
    if not isinstance(spend_context, str):
        return False
    _payer, spend_context = _read_acquired_ability_any_color(spend_context)
    if spend_context and spend_context.startswith(_EXILED_SPELL_ANY_TYPE_PREFIX):
        parts = _read_exiled_spell_spending(spend_context)
        spend_context = parts[1] if parts else None
    if not spend_context:
        return False
    spend_context, _caster, _mode = _split_exile_play_caster(spend_context)
    spend_context, _colors = split_spell_colors(spend_context)
    if not spend_context.startswith(_SPELL_CONTEXT):
        return False
    if "devoid=1" in spend_context.split(";"):
        return True
    if ";cast-flags=" in spend_context:
        _base, _, flags = spend_context.rpartition(";cast-flags=")
        return _valid_cast_flags(flags) and "V" in flags
    return False


def with_exile_cast_origin(spend_context: str) -> str:
    if not isinstance(spend_context, str) or not spend_context.startswith(_CONTEXT_PREFIX + ";kind=spell;"):
        raise ValueError("Exile casting requires its ordinary spell context")
    context = spend_context + _EXILE_ORIGIN_TAIL
    if not _context_facts(context)[-1]:
        raise ValueError("Exile origin must be the only new spell context fact")
    return context


def bind_exiled_spell_mana_spending(spend_context: str, *, payer: str) -> str:
    """Carry a validated cast permission through source announcement and payment."""
    if (type(payer) is not str or not payer or type(spend_context) is not str
            or not spend_context.startswith(_CONTEXT_PREFIX + ";kind=spell;")):
        raise ValueError("Exile mana permission requires a spell context and its payer")
    return _EXILED_SPELL_ANY_TYPE_PREFIX + json.dumps([payer, spend_context], separators=(",", ":"))


def _read_exiled_spell_spending(spend_context: str | None) -> tuple[str, str] | None:
    if not isinstance(spend_context, str) or not spend_context.startswith(_EXILED_SPELL_ANY_TYPE_PREFIX):
        return None
    try:
        values = json.loads(spend_context[len(_EXILED_SPELL_ANY_TYPE_PREFIX):])
    except ValueError:
        return None
    if (not isinstance(values, list) or len(values) != 2 or type(values[0]) is not str or not values[0]
            or type(values[1]) is not str or not values[1].startswith(_CONTEXT_PREFIX + ";kind=spell;")):
        return None
    return values[0], values[1]


def exiled_spell_any_type_payer(spend_context: str | None) -> str | None:
    parts = _read_exiled_spell_spending(spend_context)
    return parts[0] if parts and _context_facts(parts[1])[0] == "spell" else None


def granted_spell_mana_spend_context(spend_context: str, caster: str, *, color_only: bool = False) -> str:
    """Scope a payment permission without changing the spell's origin facts."""
    if not caster or not spend_context.startswith(_CONTEXT_PREFIX + ";kind=spell;"):
        raise ValueError("Spell mana permission requires its original caster and spell context")
    field = _EXILE_PLAY_COLOR_CASTER_FIELD if color_only else _EXILE_PLAY_CASTER_FIELD
    return spend_context + field + caster.encode("utf-8").hex()


def exile_play_mana_spend_context(spend_context: str, caster: str, *, color_only: bool = False) -> str:
    return granted_spell_mana_spend_context(spend_context, caster, color_only=color_only)


def _split_exile_play_caster(spend_context: str | None) -> tuple[str | None, str | None, ManaSpendingMode | None]:
    if not spend_context:
        return spend_context, None, None
    color_only = _EXILE_PLAY_COLOR_CASTER_FIELD in spend_context
    field = _EXILE_PLAY_COLOR_CASTER_FIELD if color_only else _EXILE_PLAY_CASTER_FIELD
    context, separator, caster_hex = spend_context.rpartition(field)
    if (not separator or _EXILE_PLAY_CASTER_FIELD in context or _EXILE_PLAY_COLOR_CASTER_FIELD in context
            or not context.startswith(_CONTEXT_PREFIX + ";kind=spell;")):
        return spend_context, None, None
    try:
        caster = bytes.fromhex(caster_hex).decode("utf-8")
    except ValueError:
        return spend_context, None, None
    if not caster or caster.encode("utf-8").hex() != caster_hex:
        return spend_context, None, None
    return context, caster, ManaSpendingMode.ANY_COLOR if color_only else ManaSpendingMode.ANY_TYPE


def exile_play_mana_caster(spend_context: str | None) -> str | None:
    context, caster, _mode = _split_exile_play_caster(spend_context)
    if caster is None or _context_facts(context)[0] != "spell":
        return None
    return caster


def exile_play_mana_mode(spend_context: str | None, caster: str) -> ManaSpendingMode | None:
    context, grantee, mode = _split_exile_play_caster(spend_context)
    return mode if grantee == caster and _context_facts(context)[0] == "spell" else None


def _bind_acquired_ability_any_color(context, payer):
    if type(payer) is not str or not payer:
        raise ValueError("Acquired ability mana permission needs its activating player")
    return _ACQUIRED_ABILITY_ANY_COLOR_PREFIX + json.dumps([payer, context], separators=(",", ":"))


def _read_acquired_ability_any_color(context):
    if not isinstance(context, str) or not context.startswith(_ACQUIRED_ABILITY_ANY_COLOR_PREFIX):
        return None, context
    try:
        values = json.loads(context[len(_ACQUIRED_ABILITY_ANY_COLOR_PREFIX):])
    except ValueError:
        return None, ""
    if (not isinstance(values, list) or len(values) != 2 or type(values[0]) is not str or not values[0]
            or type(values[1]) is not str or not values[1].startswith((
                _CONTEXT_PREFIX + ";kind=ability;", _BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX + ";kind=ability;",
            ))):
        return None, ""
    return values[0], values[1]


def acquired_ability_any_color_payer(context):
    payer, original = _read_acquired_ability_any_color(context)
    return payer if payer is not None and _context_facts(original)[0] == "ability" else None


def ability_mana_spend_context(
    type_line: str, *, source_zone: str | None = None, source_type_line: str | None = None,
    activation_id: str | None = None, payer: str | None = None,
    source_colors=None, has_x: bool = False, has_c: bool = False,
) -> str:
    """Encode the ability's source and any payment permission of its current occurrence."""
    context = _typed_context("ability", type_line, source_zone=source_zone, source_type_line=source_type_line)
    if has_x:
        context += ";has-x=1"
    if has_c:
        context += ";has-c=1"
    if source_colors is not None:
        context += ";ability-colors=" + "".join(color for color in "WUBRG" if color in source_colors)
    if activation_id is not None:
        from .rules.activation.battlefield_grants import is_opponent_acquired_activation

        if is_opponent_acquired_activation(activation_id):
            return _bind_acquired_ability_any_color(context, payer)
    return context


def ability_has_x_if_relevant(host, seat, ability) -> bool:
    """Return True only for X-cost abilities when an x_cost_only restriction is live."""
    if not getattr(ability, "chooses_activation_x", False):
        return False
    from .mana_provenance import mana_provenance_lots

    player = host.state.players.get(seat)
    if player is None:
        return False
    if any(lot.restriction == "x_cost_only" for lot in mana_provenance_lots(player)):
        return True
    return any(
        candidate.mana_spend_restriction == "x_cost_only"
        for oid in player.zones["battlefield"]
        for card in (host.state.cards[oid],)
        if not card.phased_out and card.controller == seat
        for candidate in host._activated_abilities(card)
    )


def ability_has_c_if_relevant(host, seat, ability) -> bool:
    """Return True only for {C}-cost abilities when a colorless_or_c_cost_only restriction is live."""
    mana = getattr(ability, "mana", None) or {}
    if int(mana.get("C", 0)) <= 0:
        return False
    from .mana_provenance import mana_provenance_lots

    player = host.state.players.get(seat)
    if player is None:
        return False
    if any(lot.restriction == "colorless_or_c_cost_only" for lot in mana_provenance_lots(player)):
        return True
    return any(
        candidate.mana_spend_restriction == "colorless_or_c_cost_only"
        for oid in player.zones["battlefield"]
        for card in (host.state.cards[oid],)
        if not card.phased_out and card.controller == seat
        for candidate in host._activated_abilities(card)
    )


def ability_source_colors_if_relevant(host, seat, source):
    """Return source colors only when a colorless-permanent mana restriction is live."""
    from .mana_provenance import mana_provenance_lots

    tracked = ("colorless_eldrazi_spell_or_ability", "colorless_or_c_cost_only")
    player = host.state.players.get(seat)
    if player is None or not hasattr(player, "stats"):
        return None
    if any(lot.restriction in tracked for lot in mana_provenance_lots(player)):
        return tuple(host._effective_card_data(source).get("colors") or ())
    if any(
        ability.mana_spend_restriction in tracked
        for oid in player.zones["battlefield"]
        for card in (host.state.cards[oid],)
        if not card.phased_out and card.controller == seat
        for ability in host._activated_abilities(card)
    ):
        return tuple(host._effective_card_data(source).get("colors") or ())
    return None


def legacy_mana_spend_restriction_for_tail(
    marker: str,
    tail: str,
) -> str | None:
    """Recognize only one completely consumed historical restriction tail."""

    normalized = (
        " ".join(marker.casefold().split()),
        " ".join(tail.casefold().split()).rstrip("."),
    )
    from .native_rules import native

    return _LEGACY_RESTRICTION_TAILS.get(normalized) or native.native_special_mana_restriction(*normalized)


_FIELD = ";spell-colors="
_SPELL_CONTEXT = "mana-spend-v1;kind=spell;"


def add_spell_colors(context, colors):
    if not isinstance(context, str) or not context.startswith(_SPELL_CONTEXT) or _FIELD in context:
        raise ValueError("Spell colors require one current spell payment context")
    return context + _FIELD + "".join(color for color in "WUBRG" if color in colors)


def split_spell_colors(context):
    if not isinstance(context, str) or _FIELD not in context:
        return context, ()
    rest, _, colors = context.partition(_FIELD)
    if not rest.startswith(_SPELL_CONTEXT) or colors != "".join(color for color in "WUBRG" if color in colors):
        return "", ()
    return rest, tuple(colors)


_CAST_FLAG_ORDER = "KDFGVCM"


def _valid_cast_flags(cast_flags: str) -> bool:
    return (
        type(cast_flags) is str
        and cast_flags == "".join(ch for ch in _CAST_FLAG_ORDER if ch in cast_flags)
    )


def with_spell_spend_colors(spend_context, colors, *, face_down=False, cast_flags="", nonhand=False, spell_cost=""):
    """Attach canonical color facts without changing other spending authorities."""
    if not _valid_cast_flags(cast_flags):
        raise ValueError("Unsupported spell payment flags")
    suffix = (";cast-flags=" + cast_flags if cast_flags else "") + (";face-down=1" if face_down else "")
    if nonhand:
        suffix = ";nonhand=1" + suffix
    if spell_cost:
        if spell_cost not in {"4", "5+", "X"}:
            raise ValueError("Unknown spell cost category")
        suffix = ";spell-cost=" + spell_cost + suffix
    exiled = _read_exiled_spell_spending(spend_context)
    if exiled:
        payer, original = exiled
        return bind_exiled_spell_mana_spending(add_spell_colors(original + suffix, colors), payer=payer)
    original, caster, mode = _split_exile_play_caster(spend_context)
    enriched = add_spell_colors(original + suffix, colors)
    return exile_play_mana_spend_context(enriched, caster, color_only=mode is ManaSpendingMode.ANY_COLOR) if caster else enriched


def _spell_context_colors(spend_context):
    exiled = _read_exiled_spell_spending(spend_context)
    original, _, _ = _split_exile_play_caster(exiled[1] if exiled else spend_context)
    _, colors = split_spell_colors(original)
    return colors


_ACTUAL_MANA_COLOR_FIELD = ";actual-payment-color="


def _split_actual_ability_color(context):
    if not isinstance(context, str) or _ACTUAL_MANA_COLOR_FIELD not in context:
        return context, None
    original, _, color = context.partition(_ACTUAL_MANA_COLOR_FIELD)
    if (not original.startswith((_CONTEXT_PREFIX + ";kind=ability;",
                                  _BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX + ";kind=ability;"))
            or color not in tuple("WUBRG")):
        return "", None
    return original, color


def actual_color_ability_spend_context(context, color):
    payer, original = _read_acquired_ability_any_color(context)
    if payer is not None:
        return _bind_acquired_ability_any_color(actual_color_ability_spend_context(original, color), payer)
    enriched = context + _ACTUAL_MANA_COLOR_FIELD + color
    if _split_actual_ability_color(enriched) != (context, color):
        raise ValueError("Actual color payment requires its exact ability context")
    return enriched


def actual_ability_payment_color(context):
    _payer, original = _read_acquired_ability_any_color(context)
    return _split_actual_ability_color(original)[1]


def _context_facts(
    spend_context: str | None,
) -> tuple[str | None, frozenset[str], frozenset[str], frozenset[str], bool, bool]:
    _payer, spend_context = _read_acquired_ability_any_color(spend_context)
    if spend_context and spend_context.startswith(_EXILED_SPELL_ANY_TYPE_PREFIX):
        parts = _read_exiled_spell_spending(spend_context)
        spend_context = parts[1] if parts else None
    if not spend_context:
        return None, frozenset(), frozenset(), frozenset(), False, False
    spend_context, _caster, _mode = _split_exile_play_caster(spend_context)
    spend_context, _colors = split_spell_colors(spend_context)
    if spend_context.startswith(_SPELL_CONTEXT) and not _colors:
        spend_context = spend_context.removesuffix(";face-down=1")
    if spend_context.startswith(_SPELL_CONTEXT) and ";cast-flags=" in spend_context:
        base, _, flags = spend_context.rpartition(";cast-flags=")
        if flags and _valid_cast_flags(flags):
            spend_context = base
    if spend_context.startswith(_SPELL_CONTEXT):
        spend_context = spend_context.removesuffix(";nonhand=1")
        if ";devoid=1" in spend_context:
            parts = spend_context.split(";")
            if parts.count("devoid=1") == 1:
                spend_context = ";".join(part for part in parts if part != "devoid=1")
        base, separator, value = spend_context.rpartition(";spell-cost=")
        if separator and value in {"4", "5+", "X"}:
            spend_context = base
    spend_context, _actual = _split_actual_ability_color(spend_context)
    from .rules.class_level_restricted_mana import CONTEXT as CLASS_LEVEL_SPEND_CONTEXT
    if spend_context == CLASS_LEVEL_SPEND_CONTEXT:
        return 'class_level', frozenset(), frozenset(), frozenset(), False, False
    if spend_context.startswith((_CONTEXT_PREFIX + ";kind=ability;",
                                 _BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX + ";kind=ability;")):
        if ";ability-colors=" in spend_context:
            base, _, raw_colors = spend_context.rpartition(";ability-colors=")
            if raw_colors == "".join(color for color in "WUBRG" if color in raw_colors):
                spend_context = base
        if spend_context.endswith(";has-c=1"):
            spend_context = spend_context.removesuffix(";has-c=1")
        if spend_context.endswith(";has-x=1"):
            spend_context = spend_context.removesuffix(";has-x=1")
        if spend_context.endswith(";power-up=1"):
            spend_context = spend_context.removesuffix(";power-up=1")
        else:
            spend_context = spend_context.removesuffix(";equip=1")
    if spend_context == ROOM_UNLOCK_MANA_SPEND_CONTEXT:
        return ROOM_UNLOCK_SPEND_KIND, frozenset(), frozenset(), frozenset(), False, False
    if spend_context.startswith((_CONTEXT_PREFIX + ";", _BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX + ";")):
        rows = spend_context.split(";")
        battlefield_creature_ability = rows[0] == _BATTLEFIELD_CREATURE_ABILITY_CONTEXT_PREFIX
        pairs = tuple(row.split("=", 1) for row in rows[1:] if "=" in row)
        fields = dict(pairs)
        cast_origin = fields.pop(_SPELL_ORIGIN_FIELD, None)
        if (
            len(pairs) != 4 + int(cast_origin is not None)
            or len(rows) != len(pairs) + 1
            or (cast_origin is not None and (cast_origin != "exile" or fields.get("kind") != "spell"))
            or set(fields) != {"kind", "types", "subtypes", "supertypes"}
            or fields["kind"] not in {"spell", "ability"}
            or (battlefield_creature_ability and fields["kind"] != "ability")
        ):
            return None, frozenset(), frozenset(), frozenset(), False, False
        values = tuple(
            frozenset(value for value in fields[field].split(",") if value)
            for field in ("types", "subtypes", "supertypes")
        )
        return fields["kind"], *values, battlefield_creature_ability, cast_origin == "exile"
    if spend_context in {"ability", "artifact_ability"}:
        return (
            "ability",
            frozenset({"artifact"} if spend_context == "artifact_ability" else ()),
            frozenset(),
            frozenset(),
            False,
            False,
        )
    if "spell" in spend_context:
        tokens = frozenset(spend_context.split("_"))
        return (
            "spell",
            frozenset(
                value
                for value in ("artifact", "creature")
                if value in tokens
            ),
            frozenset(),
            frozenset({"legendary"} if "legendary" in tokens else ()),
            False,
            False,
        )
    return None, frozenset(), frozenset(), frozenset(), False, False


def is_spell_mana_spend_context(spend_context: str | None) -> bool:
    return _context_facts(spend_context)[0] == "spell"


def mana_restriction_allows(
    restriction: str,
    spend_context: str | None,
) -> bool:
    """Return whether one typed restricted unit may pay in this context."""
    from .mana_spend_rules import decode_source_bound_cast_mana

    if decode_source_bound_cast_mana(restriction) is not None:
        return True

    kind, types, subtypes, supertypes, battlefield_creature_ability, spell_from_exile = _context_facts(spend_context)
    from .rules.class_level_restricted_mana import RESTRICTION as CLASS_LEVEL_RESTRICTION,native_sorcerer_mana_allowed
    if restriction in {"turn_face_up_only", "equipment_spell_or_equip", "power_up_only",
                       "colorless_spell_only", "colorless_spell_or_ability", "colorless_eldrazi_spell_or_ability",
                       "face_down_or_turn_creature_up",
                       "kicked_spell_only", "nonowned_spell_only", "instant_sorcery_or_kicked",
                       "instant_sorcery_or_disturb", "prohibit_spell_from_hand", "nonhand_spell_only",
                       "graveyard_spell_only", "commander_spell_only", "colorless_or_c_cost_only",
                       "spell_five_or_x", "creature_four_or_x", "x_cost_only"}:
        from .native_rules import native

        _, original = _read_acquired_ability_any_color(spend_context)
        if kind == "spell":
            exiled = _read_exiled_spell_spending(original)
            original, _, _ = _split_exile_play_caster(exiled[1] if exiled else original)
            if not original.startswith(_SPELL_CONTEXT):
                return False
        original, _ = _split_actual_ability_color(original or "")
        return native.native_special_mana_allowed(restriction, original, kind or "", sorted(subtypes), sorted(types))
    if restriction==CLASS_LEVEL_RESTRICTION:return native_sorcerer_mana_allowed(kind or '',sorted(types))
    rule = decode_mana_spend_rule(restriction)
    if rule is not None:
        from .mana_spend_rules import ManaSpendRuleKind

        colors = _spell_context_colors(spend_context) if rule.kind in {
            ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL, ManaSpendRuleKind.MULTICOLORED_SPELL,
        } else ()
        return rule.allows(kind, types, subtypes, supertypes,
                           battlefield_creature_ability=battlefield_creature_ability, colors=colors,
                           spell_from_exile=spell_from_exile)
    is_spell = kind == "spell"
    is_artifact = "artifact" in types
    is_creature = "creature" in types
    is_legendary = "legendary" in supertypes
    if restriction == "artifact_spell_or_ability":
        return (
            (is_spell and is_artifact)
            or (kind == "ability" and is_artifact)
        )
    if restriction == "artifact_spell_only":
        return is_spell and is_artifact
    if restriction == "creature_spell_only":
        return is_spell and is_creature
    if restriction == "devoid_spell_only":
        return is_spell and _has_devoid_spell_fact(spend_context)
    if restriction == "nonartifact_spell_prohibited":
        return not (is_spell and not is_artifact)
    if restriction == "legendary_spell_uncounterable":
        return is_spell and is_legendary
    clauses = _typed_restriction(restriction)
    if clauses is None:
        return False
    for clause_kind, axis, values in clauses:
        if clause_kind != kind:
            continue
        if axis == "any":
            return True
        if axis in {"creature_subtypes_any", "planeswalker_subtypes_any"}:
            if axis.removesuffix("_subtypes_any") in types and subtypes.intersection(values):
                return True
            continue
        observed = {
            "types_any": types,
            "types_none": types,
            "subtypes_any": subtypes,
            "supertypes_any": supertypes,
        }[axis]
        if axis == "types_none":
            if not observed.intersection(values):
                return True
        elif observed.intersection(values):
            return True
    return False


def mana_spend_protects_spell(restriction: str, spend_context: str | None) -> bool:
    rule = decode_mana_spend_rule(restriction)
    kind, types, subtypes, supertypes, _battlefield_creature_ability, _spell_from_exile = _context_facts(spend_context)
    return rule is not None and rule.protects(kind, types, subtypes, supertypes)


def mana_spend_haste_lifetime(restriction: str, spend_context: str | None):
    rule = decode_mana_spend_rule(restriction)
    if rule is None:
        return None
    kind, types, subtypes, _supertypes, _battlefield_creature_ability, _spell_from_exile = _context_facts(spend_context)
    return rule.haste_lifetime(kind, types, subtypes)


__all__ = [
    "ability_mana_spend_context",
    "bind_exiled_spell_mana_spending",
    "canonical_mana_spend_restriction",
    "exiled_spell_any_type_payer",
    "legacy_mana_spend_restriction_for_tail",
    "mana_restriction_allows",
    "spell_mana_spend_context",
    "valid_mana_spend_restriction",
]
