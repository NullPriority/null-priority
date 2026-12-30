"""Narrow combat subscriptions for actual blocker pairs and combat damage scopes."""

_CONTROLLED_CREATURE_PLAYER_TERMS = [
    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
    {"field": "source_zone", "op": "eq", "value": "battlefield"},
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
]
_COMBAT_TRUTHY = {"field": "combat", "op": "truthy", "value": True}
_TARGET_PLAYER = {"field": "target_kind", "op": "eq", "value": "player"}
_TARGET_OPPONENT = {"field": "target", "op": "ne", "value": "$source.controller"}
_SELF_SOURCE_REF = {"field": "source", "op": "eq", "value": "$source.ref"}
_SELF_SOURCE_INCARNATION = {
    "field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id",
}
_TARGET_PLAYER_OR_PLANESWALKER = {
    "any": [
        _TARGET_PLAYER,
        {"all": [
            {"field": "target_kind", "op": "eq", "value": "permanent"},
            {"field": "target_types", "op": "contains_any", "value": ["planeswalker"]},
        ]},
    ],
}


_EQUIPPED_BLOCKED_CONDITION = {
    "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card",
}


def _eligible_combat_trigger(ability):
    from .triggers import _eligible_shell

    return _eligible_shell(ability, allow_intervening=False)


def classify_self_block(ability):
    """Match a single-event self-block trigger (CR 509.3b)."""
    from .triggers import _SOURCE_OBJECT, _exact_clause

    if (
        not _eligible_combat_trigger(ability)
        or ability.event != "creature.blocks"
        or "one_or_more_event_batch" in ability.coverage
        or not _exact_clause(ability.event_condition, _SOURCE_OBJECT)
    ):
        return None
    return {"kind": "block", "subject": "source"}


def classify_controlled_combat_damage_to_player(ability):
    """Match grouped controlled-creature combat damage to a player.

    Returns a dict with ``excluded_subtype`` set to the single excluded
    lowercase ASCII subtype string, or ``None`` for the unrestricted 5-term form.
    """
    from .triggers import _all_exact, _atom, _conjuncts

    if (not _eligible_combat_trigger(ability) or ability.event != "damage.dealt"
            or "one_or_more_event_batch" not in ability.coverage):
        return None
    terms = _conjuncts(ability.event_condition)
    if not isinstance(terms, list) or len(terms) not in {5, 6}:
        return None
    if len(terms) == 5:
        if not _all_exact(terms, _CONTROLLED_CREATURE_PLAYER_TERMS):
            return None
        return {"kind": "controlled_combat_damage_to_player", "excluded_subtype": None}
    negated = [term for term in terms if isinstance(term, dict) and set(term) == {"not"}]
    if len(negated) != 1:
        return None
    excluded = negated[0]
    rest = [term for term in terms if term is not excluded]
    if not _all_exact(rest, _CONTROLLED_CREATURE_PLAYER_TERMS):
        return None
    subtype = excluded["not"]
    if (not _atom(subtype, "source_subtypes", "contains_any")
            or not isinstance(subtype["value"], list) or len(subtype["value"]) != 1):
        return None
    value = subtype["value"][0]
    if (not isinstance(value, str) or not 1 <= len(value) <= 64
            or not all(ch.isascii() and (ch.islower() or ch == "-") for ch in value)):
        return None
    return {"kind": "controlled_combat_damage_to_player", "excluded_subtype": value}


def classify_self_combat_damage(ability):
    """Match per-hit battlefield combat damage dealt by the source creature itself.

    Supports both ``$source.ref`` (player-or-planeswalker / player) and
    ``$source.logical_object_id`` (player / opponent) compiler envelopes.
    """
    from .triggers import _all_exact, _conjuncts, _exact_clause

    if (not _eligible_combat_trigger(ability) or ability.event != "damage.dealt"
            or "one_or_more_event_batch" in ability.coverage):
        return None
    terms = _conjuncts(ability.event_condition)
    if not isinstance(terms, list) or len(terms) < 3:
        return None
    combat_terms = [term for term in terms if _exact_clause(term, _COMBAT_TRUTHY)]
    if len(combat_terms) != 1:
        return None
    rest = [term for term in terms if term is not combat_terms[0]]
    source_terms = [
        term for term in rest
        if _exact_clause(term, _SELF_SOURCE_REF) or _exact_clause(term, _SELF_SOURCE_INCARNATION)
    ]
    if len(source_terms) != 1:
        return None
    rest = [term for term in rest if term is not source_terms[0]]
    if len(rest) == 1 and _exact_clause(rest[0], _TARGET_PLAYER):
        return {"kind": "self_combat_damage", "recipient": "player", "opponents_only": False}
    if _all_exact(rest, (_TARGET_PLAYER, _TARGET_OPPONENT)):
        return {"kind": "self_combat_damage", "recipient": "player", "opponents_only": True}
    if len(rest) == 1 and _exact_clause(rest[0], _TARGET_PLAYER_OR_PLANESWALKER):
        return {
            "kind": "self_combat_damage",
            "recipient": "player_or_planeswalker",
            "opponents_only": False,
        }
    return None


def lower(ability, *, schema_version=6):
    from .triggers import _exact_clause, _subscription

    if not _eligible_combat_trigger(ability):
        return None
    if self_block := classify_self_block(ability):
        return _subscription("battlefield", self_block)
    if schema_version < 6:
        return None
    condition = ability.event_condition
    aggregate = "one_or_more_event_batch" in ability.coverage
    if (ability.event == "creature.becomes_blocked_by" and not aggregate
            and _exact_clause(condition, _EQUIPPED_BLOCKED_CONDITION)):
        return _subscription("battlefield", {"kind": "equipped_blocked_by_creature"})
    if self_damage := classify_self_combat_damage(ability):
        return _subscription("battlefield", self_damage)

    grouped = classify_controlled_combat_damage_to_player(ability)
    if grouped is None:
        return None
    if grouped["excluded_subtype"] is None:
        grouped = {"kind": "controlled_combat_damage_to_player"}
    return _subscription("battlefield", grouped, aggregate=True)
