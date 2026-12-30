"""Neutral owner for opponent-turn hand spell exile-with-suspend replacements.

CR 400.7, 603.2, 614.1, 616.1, 702.62a/b/d:
``Whenever you cast an instant or sorcery spell from your hand during an
opponent's turn, exile that card with <N> time counters on it instead of putting
it into your graveyard as it resolves. Then if the exiled card doesn't have
suspend, it gains suspend.``

Reuses strictly existing trusted capabilities (zero new capabilities):
- ``casting.lifecycle.fixed_zone_cast``
- ``casting.permission.one_shot_exile_without_mana``
- ``counter.placement.quantity_replacement``
- ``counter.producer.fixed_effect``
- ``trigger.effect.fixed_event``
- ``trigger.event.normalized_spell_cast``
- ``trigger.placement.apnap``
- ``zone.change.destination_replacement``
- ``zone.exile.resolving_spell``
- ``zone.move.fixed_public_set``
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .suspend_external import grant_exiled_suspend


OPERATION = "opponent_turn_spell_suspend"
MECHANIC = "opponent-turn-spell-suspend"
TEMPLATE = "opponent-turn-spell-suspend-v1"
VERSION = 1

RESOLVING_SPELL_MARKER = "opponent_turn_spell_suspend_replacement"
EVENT_CODE = "suspend.resolving_spell_replacement"
TRIGGER_SEMANTIC_KEY = "trigger:opponent-turn-spell-suspend"

CORE_MECHANICS: tuple[str, ...] = (
    MECHANIC,
    "cr-603-handling-triggered-abilities",
)

DEPENDENCIES: tuple[str, ...] = (
    "casting.lifecycle.fixed_zone_cast",
    "casting.permission.one_shot_exile_without_mana",
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.exile.resolving_spell",
    "zone.move.fixed_public_set",
)

_ALLOWED_EFFECT_KEYS: frozenset[str] = frozenset(
    {"op", "schema_version", "time_counters", "origin_zone", "turn_relation", "spell_types", "source"}
)


def opponent_turn_spell_suspend_condition() -> dict[str, Any]:
    """Trigger when the controller casts an instant/sorcery from hand on an opponent's turn."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
            {"field": "from", "op": "eq", "value": "hand"},
            {"field": "active_player", "op": "ne", "value": "$source.controller"},
        ]
    }


def opponent_turn_spell_suspend_effect(
    *,
    time_counters: int,
    source: str = "$source",
) -> dict[str, Any]:
    """Build a closed unbound ``opponent_turn_spell_suspend`` effect descriptor."""
    if source != "$source":
        raise ValueError("Unbound opponent_turn_spell_suspend requires source='$source'")
    if type(time_counters) is not int or time_counters <= 0:
        raise ValueError("time_counters must be a positive integer")
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "time_counters": time_counters,
        "origin_zone": "hand",
        "turn_relation": "opponent_turn",
        "spell_types": ["instant", "sorcery"],
        "source": source,
    }


def decode_opponent_turn_spell_suspend(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``opponent_turn_spell_suspend`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("opponent_turn_spell_suspend effect must be a mapping")
    if set(effect) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("opponent_turn_spell_suspend effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or type(effect.get("time_counters")) is not int
        or effect["time_counters"] <= 0
        or effect.get("origin_zone") != "hand"
        or effect.get("turn_relation") != "opponent_turn"
        or list(effect.get("spell_types") or ()) != ["instant", "sorcery"]
        or effect.get("source") != "$source"
    ):
        raise ValueError("opponent_turn_spell_suspend contains invalid field values")
    return {
        **dict(effect),
        "spell_types": list(effect["spell_types"]),
    }


def opponent_turn_spell_suspend_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    if cost_schema is not None or target_schema is not None:
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    if not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    try:
        decode_opponent_turn_spell_suspend(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def opponent_turn_spell_suspend_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a compiled trigger program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects):
        return ()
    if getattr(program, "handlers", ()) or getattr(program, "cost_schema", None) is not None:
        raise ValueError("opponent_turn_spell_suspend does not support handlers or cost schemas")
    if getattr(program, "event", None) != "spell.cast" or getattr(program, "active_zone", None) != "battlefield":
        raise ValueError("opponent_turn_spell_suspend event or active_zone mismatch")
    actual_cond = thaw_value(getattr(program, "event_condition", None))
    if FrozenMap(actual_cond or {}) != FrozenMap(opponent_turn_spell_suspend_condition()):
        raise ValueError("opponent_turn_spell_suspend event_condition mismatch")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = opponent_turn_spell_suspend_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
    )
    if not required:
        raise ValueError("opponent_turn_spell_suspend program has an invalid shape")
    return required


def is_opponent_turn_spell_suspend_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed opponent-turn spell-suspend trigger."""
    try:
        return bool(opponent_turn_spell_suspend_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def opponent_turn_spell_matches(
    host: Any,
    *,
    actor: str,
    active_player: str,
    origin_zone: str,
    type_line: str,
    item_kind: str = "spell",
) -> bool:
    """Return True iff a cast spell qualifies for the opponent-turn hand trigger."""
    if item_kind != "spell":
        return False
    if type(actor) is not str or type(active_player) is not str:
        return False
    if not actor or not active_player or actor == active_player:
        return False
    if origin_zone != "hand":
        return False
    card_types, _, _ = host._type_parts(str(type_line or ""))
    return bool({"instant", "sorcery"}.intersection(card_types))


def mark_resolving_spell_for_suspend(
    host: Any,
    *,
    item: Any,
    time_counters: int,
    controller: str,
    source_ref: str,
    expected_logical_object_id: str | None = None,
) -> dict[str, Any]:
    """Attach a one-shot resolution-replacement marker to a physical spell on the stack."""
    if type(controller) is not str or controller not in host.active_seats:
        raise GameRuleError(f"Controller {controller!r} is not an active seat")
    if type(time_counters) is not int or time_counters <= 0:
        raise GameRuleError("time_counters must be a positive integer")
    if getattr(item, "kind", None) != "spell":
        raise GameRuleError("Only physical spells can be marked to exile with suspend on resolution")
    card_id = getattr(item, "card_object_id", None)
    card = host.state.cards.get(card_id) if type(card_id) is str else None
    if card is None or card.zone != "stack" or card.object_kind != "card":
        raise GameRuleError("Marked spell must currently be a physical card on the stack")
    if expected_logical_object_id is not None and card.logical_object_id != expected_logical_object_id:
        raise GameRuleError("Marked spell incarnation no longer matches")
    marker = {
        "time_counters": time_counters,
        "controller": controller,
        "source_ref": source_ref,
        "spell_object_id": card.object_id,
        "spell_logical_object_id": card.logical_object_id,
    }
    item.context[RESOLVING_SPELL_MARKER] = marker
    return dict(marker)


def mark_resolving_spell_from_effect(host: Any, effect: Mapping[str, Any], *, actor: str) -> None:
    """Resolve one bound ``opponent_turn_spell_suspend`` trigger effect on the stack."""
    stack_ref = effect.get("spell_stack_ref")
    spell_item = next((s for s in host.state.stack if s.ref == stack_ref), None)
    if spell_item is None:
        return None
    expected_obj = effect.get("spell_object_id")
    if expected_obj and spell_item.card_object_id != expected_obj:
        return None
    mark_resolving_spell_for_suspend(
        host,
        item=spell_item,
        time_counters=int(effect["time_counters"]),
        controller=actor,
        source_ref=str(effect.get("source_ref") or ""),
        expected_logical_object_id=effect.get("spell_logical_object_id"),
    )
    return None


def try_exile_resolving_spell_with_suspend(
    host: Any,
    *,
    item: Any,
    card: Any,
    replacement_selections: Sequence[Any] = (),
) -> bool:
    """Replace a resolving spell's move to graveyard with exile + time counters + suspend.

    Intended to run inside ``stack_resolution._complete_card_spell_resolution``
    strictly when ``final_destination == "graveyard"``.
    """
    if getattr(item, "kind", None) != "spell":
        return False
    marker = item.context.get(RESOLVING_SPELL_MARKER)
    if not isinstance(marker, Mapping):
        return False
    if card.object_kind != "card" or card.zone != "stack":
        return False
    if marker.get("spell_object_id") != card.object_id:
        return False
    if marker.get("spell_logical_object_id") != card.logical_object_id:
        return False
    time_counters = marker.get("time_counters")
    controller = marker.get("controller")
    source_ref = str(marker.get("source_ref") or item.ref)
    if type(time_counters) is not int or time_counters <= 0:
        return False
    if type(controller) is not str or controller not in host.active_seats:
        return False

    item.context.pop(RESOLVING_SPELL_MARKER, None)
    expected_identity = card.logical_object_id
    host.move_card(
        card.object_id,
        "exile",
        reason=f"{OPERATION}:replace_graveyard",
        semantic_events=True,
        replacement_selections=tuple(replacement_selections),
    )
    if (
        card.zone != "exile"
        or card.object_kind != "card"
        or card.face_down
        or card.logical_object_id == expected_identity
    ):
        return True
    placed = grant_exiled_suspend(
        host,
        card,
        time_counters=time_counters,
        placing_player=controller,
        source_ref=source_ref,
        reason=f"{OPERATION}:grant_suspend",
    )
    host._log(
        controller,
        EVENT_CODE,
        f"{card.printed_name} was exiled with {placed} time counter(s) instead of going to a graveyard.",
        {
            "card": card.ref,
            "time_counters": placed,
            "source_ref": source_ref,
            "stack_ref": item.ref,
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[controller],
    )
    return True


def opponent_turn_spell_suspend_trigger_items(
    host: Any,
    cast_event: Mapping[str, Any],
    *,
    spell_item: Any,
) -> tuple[Any, ...]:
    """Collect opponent-turn hand spell-suspend trigger items for matching battlefield sources."""
    from ..model import StackItem

    actor = getattr(spell_item, "controller", None)
    active = getattr(host.state, "active_player", None)
    origin_zone = str(
        (cast_event.get("from") or cast_event.get("origin"))
        if isinstance(cast_event, Mapping)
        else getattr(cast_event, "origin", "")
    )
    card_id = getattr(spell_item, "card_object_id", None)
    card = host.state.cards.get(card_id) if type(card_id) is str else None
    if card is None or card.object_kind != "card":
        return ()
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    if not opponent_turn_spell_matches(
        host,
        actor=str(actor or ""),
        active_player=str(active or ""),
        origin_zone=origin_zone,
        type_line=type_line,
        item_kind=str(getattr(spell_item, "kind", "")),
    ):
        return ()

    items: list[Any] = []
    for source in sorted(host.state.cards.values(), key=lambda c: c.ref):
        if source.zone != "battlefield" or source.phased_out or source.controller != actor:
            continue
        record = host.card_record(source)
        if record is None:
            continue
        programs = host.semantics.programs_for_oracle(
            record.oracle_id, active_zone="battlefield", event="spell.cast"
        )
        for program in programs:
            if not host.semantic_program_is_current_trusted(program):
                continue
            if not is_opponent_turn_spell_suspend_program(program):
                continue
            effect = program.effects[0]
            ref = host._next_ref("S")
            items.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=source.controller,
                    label=f"{source.printed_name} — exile resolving spell with suspend",
                    source_object_id=source.object_id,
                    semantic_key=TRIGGER_SEMANTIC_KEY,
                    visibility=list(host.seats),
                    context={
                        "event": "spell.cast",
                        "source_logical_object_id": source.logical_object_id,
                        "spell_stack_ref": spell_item.ref,
                        "spell_object_id": card.object_id,
                        "spell_logical_object_id": card.logical_object_id,
                        "time_counters": int(effect["time_counters"]),
                    },
                )
            )
    return tuple(items)


__all__ = [
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT_CODE",
    "MECHANIC",
    "OPERATION",
    "RESOLVING_SPELL_MARKER",
    "TEMPLATE",
    "TRIGGER_SEMANTIC_KEY",
    "VERSION",
    "decode_opponent_turn_spell_suspend",
    "is_opponent_turn_spell_suspend_program",
    "mark_resolving_spell_for_suspend",
    "opponent_turn_spell_matches",
    "opponent_turn_spell_suspend_condition",
    "opponent_turn_spell_suspend_effect",
    "opponent_turn_spell_suspend_node_capabilities",
    "opponent_turn_spell_suspend_runtime_dependencies",
    "opponent_turn_spell_suspend_trigger_items",
    "try_exile_resolving_spell_with_suspend",
]
