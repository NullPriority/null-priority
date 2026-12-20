"""Stage B runtime handlers, binders, and intents for P2 Bundles ``p2-b2-41`` & ``p2-b2-42`` (``p2-sb-54``).

Covers 2 cards:
1. Otherworldly Escort (``c0ebc1df-51ea-413b-bb88-7666a53ad783``, ``{3}{W}``)
   - Flash (CR 702.8a).
   - ``When this creature dies, if it's not a Spirit, return it to the battlefield under
     its owner's control with four charge counters on it. It's a Spirit Detective.
     (It's no longer a Human.)``
     (CR 122.1, 205.1a, 205.3m, 603.4, 700.4)
   - ``{1}{W}, {T}, Remove a charge counter from this creature: Destroy target creature
     that dealt damage to you this turn.``
     (CR 122.1, 602.2b, 608.2b, 701.7a)
2. Lunar Hatchling (``cb2c8ea9-c125-4742-a562-b693254152e5``, ``{4}{G}{U}``)
   - Flying, trample (CR 702.9a, 702.19a).
   - ``Basic landcycling {2}`` — discard from hand to search library for a basic land card,
     reveal it, put it into hand, then shuffle (CR 701.23a, 701.24a, 702.29e;
     Scryfall 2023-10-13: does not draw a card; counts as cycling).
   - ``Escape—{4}{G}{U}, Exile a land you control, Exile five other cards from your
     graveyard.`` (CR 118.9, 601.2, 702.138a; Scryfall 2023-10-13: preserves mana value 6,
     returns to owner's graveyard if it dies later).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

ESCORT_NAME = "Otherworldly Escort"
ESCORT_ORACLE_ID = "c0ebc1df-51ea-413b-bb88-7666a53ad783"
ESCORT_DIES_RETURN_OP = "p2_b2_41_otherworldly_escort_dies_return"
ESCORT_DIES_RETURN_HANDLER_ID = "trigger.p2-b2-41.otherworldly-escort-dies-return.v1"
ESCORT_DIES_RETURN_CAPABILITY = "trigger.death.not_spirit_return_charge_spirit_detective"
ESCORT_DIES_RETURN_TEMPLATE_ID = "p2-b2-41-otherworldly-escort-dies-return-v1"
ESCORT_DIES_RETURN_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)

ESCORT_DESTROY_OP = "p2_b2_41_otherworldly_escort_destroy"
ESCORT_DESTROY_HANDLER_ID = "activation.p2-b2-41.otherworldly-escort-destroy.v1"
ESCORT_DESTROY_CAPABILITY = "activation.source_counter_removal.escort_destroy_damaged_you"
ESCORT_DESTROY_TEMPLATE_ID = "p2-b2-41-otherworldly-escort-destroy-v1"
ESCORT_DESTROY_DEPS: tuple[str, ...] = (
    "activation.source_counter_removal.fixed",
    "permanent.destroy.effect",
    "target.permanent.damage_history_predicate",
    "target.revalidate_resolution",
)

LUNAR_NAME = "Lunar Hatchling"
LUNAR_ORACLE_ID = "cb2c8ea9-c125-4742-a562-b693254152e5"
LUNAR_LANDCYCLING_OP = "p2_b2_41_lunar_hatchling_basic_landcycling"
LUNAR_LANDCYCLING_HANDLER_ID = "choice.p2-b2-42.lunar-hatchling-basic-landcycling.v1"
LUNAR_LANDCYCLING_CAPABILITY = "activation.typecycling.lunar_hatchling_basic_land"
LUNAR_LANDCYCLING_TEMPLATE_ID = "p2-b2-42-lunar-hatchling-basic-landcycling-v1"
LUNAR_LANDCYCLING_DEPS: tuple[str, ...] = (
    "activation.typecycling.hand",
    "combat.block.flying",
    "combat.damage.assignment.trample",
)

LUNAR_ESCAPE_OP = "p2_b2_41_lunar_hatchling_escape"
LUNAR_ESCAPE_HANDLER_ID = "casting.p2-b2-42.lunar-hatchling-escape.v1"
LUNAR_ESCAPE_CAPABILITY = "casting.lifecycle.lunar_hatchling_escape"
LUNAR_ESCAPE_TEMPLATE_ID = "p2-b2-42-lunar-hatchling-escape-v1"
LUNAR_ESCAPE_DEPS: tuple[str, ...] = (
    "casting.lifecycle.source_granted_escape",
    "combat.block.flying",
    "combat.damage.assignment.trample",
)

P2_B2_41_OPS: frozenset[str] = frozenset({
    ESCORT_DIES_RETURN_OP,
    ESCORT_DESTROY_OP,
    LUNAR_LANDCYCLING_OP,
    LUNAR_ESCAPE_OP,
})

P2_B2_41_CAPABILITIES: tuple[str, ...] = (
    ESCORT_DIES_RETURN_CAPABILITY,
    ESCORT_DESTROY_CAPABILITY,
    LUNAR_LANDCYCLING_CAPABILITY,
    LUNAR_ESCAPE_CAPABILITY,
)

P2_B2_41_ORACLE_IDS: dict[str, str] = {
    ESCORT_NAME: ESCORT_ORACLE_ID,
    LUNAR_NAME: LUNAR_ORACLE_ID,
}

LUNAR_ESCAPE_MANA_COST: dict[str, int] = {
    "U": 1,
    "G": 1,
}
LUNAR_ESCAPE_GENERIC: int = 4
LUNAR_ESCAPE_GRAVEYARD_EXILE_COUNT: int = 5
_MANA_POOL_KEYS: tuple[str, ...] = ("W", "U", "B", "R", "G", "C")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    for card in sink.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.kind not in allowed_kinds
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Effect requires its current resolving stack item")
    return item


def _subtypes_of_type_line(type_line: str) -> tuple[str, ...]:
    _, subtypes, _ = type_parts(type_line)
    return tuple(sorted(subtypes))


def is_spirit_type_line(type_line: str) -> bool:
    """Return True if ``type_line`` includes the Spirit creature subtype (CR 205.3m)."""
    return any(str(st).casefold() == "spirit" for st in _subtypes_of_type_line(type_line))


def escort_spirit_detective_type_line(type_line: str) -> str:
    """Return ``type_line`` with creature subtypes replaced by Spirit Detective (CR 205.1a)."""
    card_types, _, supertypes = type_parts(type_line)
    left = [*(s.title() for s in sorted(supertypes)), *(t.title() for t in sorted(card_types))]
    if not left:
        left = ["Creature"]
    return f"{' '.join(left)} — Spirit Detective"


def is_basic_land_card(card_type_line: str) -> bool:
    """Return True if ``card_type_line`` is a basic land (CR 205.4a)."""
    card_types, _, supertypes = type_parts(card_type_line)
    return "basic" in {s.casefold() for s in supertypes} and "land" in {t.casefold() for t in card_types}


def is_land_card(card_type_line: str) -> bool:
    """Return True if ``card_type_line`` has the land card type."""
    card_types, _, _ = type_parts(card_type_line)
    return "land" in {t.casefold() for t in card_types}


def _effective_type_line(sink_or_state: Any, card: Any) -> str:
    if hasattr(sink_or_state, "_effective_card_data"):
        try:
            data = sink_or_state._effective_card_data(card)
            if isinstance(data, Mapping) and data.get("type_line"):
                return str(data["type_line"])
        except Exception:
            pass
    return ""


def _unwrap_state(engine_or_state: Any) -> Any:
    return engine_or_state.state if hasattr(engine_or_state, "state") else engine_or_state


def escort_target_dealt_damage_to_player(engine_or_state: Any, card: Any, actor: str) -> bool:
    """Return True if ``card``'s current logical incarnation dealt damage to ``actor`` this turn."""
    from ..target_history import (
        TargetDamageHistoryKind,
        TargetDamageHistorySpec,
        target_damage_history_matches,
    )

    state = _unwrap_state(engine_or_state)
    spec = TargetDamageHistorySpec(TargetDamageHistoryKind.DEALT_DAMAGE_TO_ACTOR)
    return target_damage_history_matches(
        spec,
        history=state.turn_history,
        turn_sequence=state.turn_sequence,
        actor=actor,
        object_incarnation=card.logical_object_id,
    )


def escort_legal_destroy_targets(engine_or_state: Any, controller: str) -> list[Any]:
    """Return battlefield creatures that dealt damage to ``controller`` this turn."""
    state = _unwrap_state(engine_or_state)
    legal: list[Any] = []
    for card in state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        card_types, _, _ = type_parts(_effective_type_line(engine_or_state, card))
        if "creature" not in {t.casefold() for t in card_types}:
            continue
        if not escort_target_dealt_damage_to_player(state, card, controller):
            continue
        legal.append(card)
    return sorted(legal, key=lambda c: c.ref)


def lunar_hatchling_can_escape(engine_or_state: Any, card: Any, seat: str) -> bool:
    """Return True if ``seat`` may currently escape ``card`` from ``seat``'s graveyard."""
    state = _unwrap_state(engine_or_state)
    if card is None or card.zone != "graveyard" or card.owner != seat:
        return False
    player = state.players.get(seat)
    if player is None:
        return False
    lands = [
        c for c in state.cards.values()
        if c.zone == "battlefield"
        and c.controller == seat
        and not getattr(c, "phased_out", False)
        and is_land_card(_effective_type_line(engine_or_state, c))
    ]
    if not lands:
        return False
    other_gy = [
        c for c in state.cards.values()
        if c.zone == "graveyard"
        and c.owner == seat
        and c.object_id != card.object_id
    ]
    if len(other_gy) < LUNAR_ESCAPE_GRAVEYARD_EXILE_COUNT:
        return False
    pool = player.mana_pool
    if pool.get("G", 0) < 1 or pool.get("U", 0) < 1:
        return False
    remaining = sum(int(pool.get(k, 0)) for k in _MANA_POOL_KEYS) - 2
    return remaining >= LUNAR_ESCAPE_GENERIC


# ---------------------------------------------------------------------------
# Stack-effect binder
# ---------------------------------------------------------------------------


def bind_p2_b2_41_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B2_41_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")
    bound = dict(raw_effect)
    bound["controller"] = item.controller
    bound["stack_ref"] = item.ref
    if op == ESCORT_DIES_RETURN_OP:
        bound["card_ref"] = str(
            item.context.get("source_ref")
            or raw_effect.get("card_ref")
            or ""
        )
        bound["expected_logical_object_id"] = str(
            item.context.get("source_logical_object_id")
            or raw_effect.get("expected_logical_object_id")
            or ""
        )
        bound["source_was_spirit"] = bool(item.context.get("source_was_spirit", False))
        bound["charge_counters"] = int(raw_effect.get("charge_counters", 4))
    elif op == ESCORT_DESTROY_OP:
        targets = item.targets or ()
        if not bound.get("target_ref") and targets:
            bound["target_ref"] = str(targets[0])
        if not bound.get("expected_logical_object_id") and bound.get("target_ref"):
            target_card = _card_by_ref(host, str(bound["target_ref"]))
            if target_card is not None:
                bound["expected_logical_object_id"] = target_card.logical_object_id
    elif op == LUNAR_LANDCYCLING_OP:
        bound["controller"] = item.controller
    elif op == LUNAR_ESCAPE_OP:
        bound["card_ref"] = str(
            item.context.get("source_ref")
            or raw_effect.get("card_ref")
            or ""
        )
    return bound


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OtherworldlyEscortDiesReturnIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    charge_counters: int = 4
    source_was_spirit: bool = False
    reason: str = ESCORT_NAME

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.card_ref)):
            raise SemanticNodeError("Otherworldly Escort return intent requires nonempty identities")
        if type(self.charge_counters) is not int or self.charge_counters < 0:
            raise SemanticNodeError("Otherworldly Escort charge_counters must be a nonnegative int")


@dataclass(frozen=True, slots=True)
class OtherworldlyEscortDestroyIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str = ""
    reason: str = ESCORT_NAME

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.target_ref)):
            raise SemanticNodeError("Otherworldly Escort destroy intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class LunarHatchlingBasicLandcyclingIntent:
    actor: str
    stack_ref: str
    selected_card_ref: str | None = None
    expected_logical_object_id: str = ""
    reason: str = LUNAR_NAME

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref)):
            raise SemanticNodeError("Lunar Hatchling basic landcycling intent requires actor and stack_ref")


@dataclass(frozen=True, slots=True)
class LunarHatchlingEscapeIntent:
    actor: str
    stack_ref: str
    card_ref: str
    land_ref: str
    graveyard_exile_refs: tuple[str, ...]
    reason: str = LUNAR_NAME

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.card_ref, self.land_ref)):
            raise SemanticNodeError("Lunar Hatchling escape intent requires nonempty identities")
        if len(self.graveyard_exile_refs) != LUNAR_ESCAPE_GRAVEYARD_EXILE_COUNT:
            raise SemanticNodeError("Lunar Hatchling escape requires exiling exactly five other graveyard cards")


P2_B2_41_INTENT_TYPES: tuple[type, ...] = (
    OtherworldlyEscortDiesReturnIntent,
    OtherworldlyEscortDestroyIntent,
    LunarHatchlingBasicLandcyclingIntent,
    LunarHatchlingEscapeIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def execute_p2_b2_41_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, OtherworldlyEscortDiesReturnIntent):
        return intent.actor, _execute_escort_dies_return(sink, intent)
    if isinstance(intent, OtherworldlyEscortDestroyIntent):
        return intent.actor, _execute_escort_destroy(sink, intent)
    if isinstance(intent, LunarHatchlingBasicLandcyclingIntent):
        return intent.actor, _execute_lunar_basic_landcycling(sink, intent)
    if isinstance(intent, LunarHatchlingEscapeIntent):
        return intent.actor, _execute_lunar_escape(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_41 intent: {type(intent).__name__}")


def _execute_escort_dies_return(sink: Any, intent: OtherworldlyEscortDiesReturnIntent) -> dict[str, Any]:
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )
    # CR 603.4: intervening-if re-check on resolution.
    if intent.source_was_spirit:
        return {"returned": False, "reason": "was_spirit"}

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or card.zone != "graveyard"
        or (intent.expected_logical_object_id and card.logical_object_id != intent.expected_logical_object_id)
    ):
        return {"returned": False, "reason": "left_graveyard"}

    if is_spirit_type_line(_effective_type_line(sink, card)):
        return {"returned": False, "reason": "is_spirit"}

    owner = card.owner
    moved = sink.move_card(
        card.object_id,
        "battlefield",
        reason=intent.reason,
        log=True,
        semantic_events=True,
        replacement_selections=(),
    )
    returned = moved if moved is not None else card
    returned.controller = owner
    returned.counters["charge"] = int(returned.counters.get("charge", 0)) + intent.charge_counters

    # CR 205.1a / 205.3m: Layer 4 continuous effect sets creature subtypes to Spirit Detective.
    create_resolution_continuous_effect(
        sink,
        source=ResolutionEffectSource(
            object_id=returned.object_id,
            logical_object_id=returned.logical_object_id,
            stack_ref=intent.stack_ref,
        ),
        targets=(ContinuousObjectIdentity(returned.object_id, returned.logical_object_id),),
        layer=Layer.TYPE,
        sublayer="4",
        operations=(ContinuousOperation(op="set_creature_subtypes", value=("detective", "spirit")),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    new_type_line = escort_spirit_detective_type_line(_effective_type_line(sink, returned))

    sink._log(
        owner,
        "otherworldly_escort.returned",
        f"Returned {returned.ref} to the battlefield as a Spirit Detective with {intent.charge_counters} charge counters.",
        {
            "card": returned.ref,
            "owner": owner,
            "charge_counters": intent.charge_counters,
            "type_line": new_type_line,
        },
        importance=1,
        changed_objects=[returned.ref],
    )
    return {
        "returned": True,
        "card": returned.ref,
        "owner": owner,
        "charge_counters": int(returned.counters.get("charge", 0)),
        "type_line": new_type_line,
    }


def _execute_escort_destroy(sink: Any, intent: OtherworldlyEscortDestroyIntent) -> dict[str, Any]:
    from ..destruction import destroy_permanent_refs

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"activated_ability", "activated_ability_copy"}),
    )
    card = _card_by_ref(sink, intent.target_ref)
    if (
        card is None
        or card.zone != "battlefield"
        or getattr(card, "phased_out", False)
        or (intent.expected_logical_object_id and card.logical_object_id != intent.expected_logical_object_id)
    ):
        return {"destroyed": False, "reason": "target_missing"}

    card_types, _, _ = type_parts(_effective_type_line(sink, card))
    if "creature" not in {t.casefold() for t in card_types}:
        return {"destroyed": False, "reason": "not_creature"}

    if not escort_target_dealt_damage_to_player(sink.state, card, intent.actor):
        return {"destroyed": False, "reason": "no_damage_history"}

    result = destroy_permanent_refs(
        sink,
        (card.ref,),
        actor=intent.actor,
        reason=intent.reason,
    )
    destroyed = card.zone != "battlefield"
    sink._log(
        intent.actor,
        "otherworldly_escort.destroy",
        f"Otherworldly Escort targeted {card.ref} for destruction ({'destroyed' if destroyed else 'survived'}).",
        {
            "target": card.ref,
            "destroyed": destroyed,
        },
        importance=1,
        changed_objects=[card.ref] if destroyed else [],
    )
    return {
        "destroyed": destroyed,
        "target": card.ref,
        "result_count": len(getattr(result, "entries", ()) or ()),
    }


def _execute_lunar_basic_landcycling(sink: Any, intent: LunarHatchlingBasicLandcyclingIntent) -> dict[str, Any]:
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"activated_ability", "activated_ability_copy"}),
    )
    player = sink.state.players[intent.actor]
    found_ref: str | None = None
    if intent.selected_card_ref:
        card = _card_by_ref(sink, intent.selected_card_ref)
        if (
            card is not None
            and card.zone == "library"
            and card.owner == intent.actor
            and (not intent.expected_logical_object_id or card.logical_object_id == intent.expected_logical_object_id)
            and is_basic_land_card(_effective_type_line(sink, card))
        ):
            sink.move_card(
                card.object_id,
                "hand",
                reason=intent.reason,
                log=True,
                semantic_events=True,
                replacement_selections=(),
            )
            found_ref = card.ref
            sink._log(
                intent.actor,
                "lunar_hatchling.basic_landcycling.reveal",
                f"Revealed basic land {card.ref} and put it into hand.",
                {"player": intent.actor, "card": card.ref, "cycling": True},
                importance=1,
                changed_objects=[card.ref],
            )
    # CR 701.24a: always shuffle after searching the library.
    library_pile = player.zones.get("library")
    if isinstance(library_pile, list):
        sink._shuffle_private_pile(library_pile, f"basic_landcycling:{intent.actor}:{intent.stack_ref}")
    return {
        "found": found_ref,
        "shuffled": True,
    }


def _execute_lunar_escape(sink: Any, intent: LunarHatchlingEscapeIntent) -> dict[str, Any]:
    player = sink.state.players[intent.actor]
    card = _card_by_ref(sink, intent.card_ref)
    if card is None or card.zone != "graveyard" or card.owner != intent.actor:
        return {"escaped": False, "reason": "not_in_graveyard"}
    land = _card_by_ref(sink, intent.land_ref)
    if (
        land is None
        or land.zone != "battlefield"
        or land.controller != intent.actor
        or not is_land_card(_effective_type_line(sink, land))
    ):
        return {"escaped": False, "reason": "illegal_land"}
    exile_cards = []
    seen_ids: set[str] = {card.object_id}
    for ref in intent.graveyard_exile_refs:
        gc = _card_by_ref(sink, ref)
        if gc is None or gc.zone != "graveyard" or gc.owner != intent.actor or gc.object_id in seen_ids:
            return {"escaped": False, "reason": "illegal_graveyard_exile"}
        seen_ids.add(gc.object_id)
        exile_cards.append(gc)

    # Pay {4}{G}{U} using only W/U/B/R/G/C mana pool keys.
    pool = player.mana_pool
    if pool.get("G", 0) < 1 or pool.get("U", 0) < 1:
        return {"escaped": False, "reason": "insufficient_mana"}
    total_after_colored = sum(int(pool.get(k, 0)) for k in _MANA_POOL_KEYS) - 2
    if total_after_colored < LUNAR_ESCAPE_GENERIC:
        return {"escaped": False, "reason": "insufficient_mana"}
    pool["G"] = int(pool.get("G", 0)) - 1
    pool["U"] = int(pool.get("U", 0)) - 1
    generic_left = LUNAR_ESCAPE_GENERIC
    for color in ("C", "W", "B", "R", "U", "G"):
        if generic_left <= 0:
            break
        avail = int(pool.get(color, 0))
        take = min(avail, generic_left)
        if take > 0:
            pool[color] = avail - take
            generic_left -= take

    # Exile a land you control and five other cards from your graveyard.
    sink.move_card(
        land.object_id,
        "exile",
        reason=f"{intent.reason} escape cost",
        log=True,
        semantic_events=True,
        replacement_selections=(),
    )
    for gc in exile_cards:
        sink.move_card(
            gc.object_id,
            "exile",
            reason=f"{intent.reason} escape cost",
            log=True,
            semantic_events=True,
            replacement_selections=(),
        )

    # Move card to battlefield as escaped permanent (simplified cast completion hook)
    # while recording mana value 6 unchanged (Scryfall ruling 2023-10-13).
    sink.move_card(
        card.object_id,
        "battlefield",
        reason=f"{intent.reason} escaped",
        log=True,
        semantic_events=True,
        replacement_selections=(),
    )
    card.controller = intent.actor
    sink._log(
        intent.actor,
        "lunar_hatchling.escaped",
        f"Escaped {card.ref} from graveyard.",
        {
            "card": card.ref,
            "exiled_land": land.ref,
            "exiled_graveyard": [gc.ref for gc in exile_cards],
            "mana_value": 6,
            "escaped": True,
        },
        importance=1,
        changed_objects=[card.ref, land.ref, *(gc.ref for gc in exile_cards)],
    )
    return {
        "escaped": True,
        "card": card.ref,
        "mana_value": 6,
        "exiled_land": land.ref,
        "exiled_graveyard": tuple(gc.ref for gc in exile_cards),
    }


# ---------------------------------------------------------------------------
# Semantic runtime handlers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OtherworldlyEscortDiesReturnHandler:
    operation: str = ESCORT_DIES_RETURN_OP
    handler_id: str = ESCORT_DIES_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.death.not_spirit_return_charge_spirit_detective"
    rule_references: tuple[str, ...] = ("122.1", "205.1a", "205.3m", "603.4", "700.4")
    capability_dependencies: tuple[str, ...] = ESCORT_DIES_RETURN_DEPS
    mutation_path: tuple[str, ...] = ("OtherworldlyEscortDiesReturnIntent",)
    replay_fixture: str = "otherworldly-escort-dies-return"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_54",)

    def plan(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        actor = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        card_ref = str(effect.get("card_ref") or "")
        expected_logical = str(effect.get("expected_logical_object_id") or "")
        charge_counters = int(effect.get("charge_counters", 4))
        source_was_spirit = bool(effect.get("source_was_spirit", False))
        if not card_ref:
            return IntentPlan(intents=())
        return IntentPlan(
            intents=(
                OtherworldlyEscortDiesReturnIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    card_ref=card_ref,
                    expected_logical_object_id=expected_logical,
                    charge_counters=charge_counters,
                    source_was_spirit=source_was_spirit,
                    reason=ESCORT_NAME,
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class OtherworldlyEscortDestroyHandler:
    operation: str = ESCORT_DESTROY_OP
    handler_id: str = ESCORT_DESTROY_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.source_counter_removal.destroy_damaged_you"
    rule_references: tuple[str, ...] = ("122.1", "602.2b", "608.2b", "701.7a")
    capability_dependencies: tuple[str, ...] = ESCORT_DESTROY_DEPS
    mutation_path: tuple[str, ...] = ("OtherworldlyEscortDestroyIntent",)
    replay_fixture: str = "otherworldly-escort-destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_54",)

    def plan(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        actor = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        target_ref = str(effect.get("target_ref") or "")
        expected_logical = str(effect.get("expected_logical_object_id") or "")
        if not target_ref:
            return IntentPlan(intents=())
        return IntentPlan(
            intents=(
                OtherworldlyEscortDestroyIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    target_ref=target_ref,
                    expected_logical_object_id=expected_logical,
                    reason=ESCORT_NAME,
                ),
            )
        )


P2_B2_41_HANDLERS: tuple[Any, ...] = (
    OtherworldlyEscortDiesReturnHandler(),
    OtherworldlyEscortDestroyHandler(),
)

__all__ = [
    "ESCORT_DESTROY_CAPABILITY",
    "ESCORT_DESTROY_DEPS",
    "ESCORT_DESTROY_HANDLER_ID",
    "ESCORT_DESTROY_OP",
    "ESCORT_DESTROY_TEMPLATE_ID",
    "ESCORT_DIES_RETURN_CAPABILITY",
    "ESCORT_DIES_RETURN_DEPS",
    "ESCORT_DIES_RETURN_HANDLER_ID",
    "ESCORT_DIES_RETURN_OP",
    "ESCORT_DIES_RETURN_TEMPLATE_ID",
    "ESCORT_NAME",
    "ESCORT_ORACLE_ID",
    "LUNAR_ESCAPE_CAPABILITY",
    "LUNAR_ESCAPE_DEPS",
    "LUNAR_ESCAPE_GENERIC",
    "LUNAR_ESCAPE_GRAVEYARD_EXILE_COUNT",
    "LUNAR_ESCAPE_HANDLER_ID",
    "LUNAR_ESCAPE_MANA_COST",
    "LUNAR_ESCAPE_OP",
    "LUNAR_ESCAPE_TEMPLATE_ID",
    "LUNAR_LANDCYCLING_CAPABILITY",
    "LUNAR_LANDCYCLING_DEPS",
    "LUNAR_LANDCYCLING_HANDLER_ID",
    "LUNAR_LANDCYCLING_OP",
    "LUNAR_LANDCYCLING_TEMPLATE_ID",
    "LUNAR_NAME",
    "LUNAR_ORACLE_ID",
    "LunarHatchlingBasicLandcyclingIntent",
    "LunarHatchlingEscapeIntent",
    "OtherworldlyEscortDestroyHandler",
    "OtherworldlyEscortDestroyIntent",
    "OtherworldlyEscortDiesReturnHandler",
    "OtherworldlyEscortDiesReturnIntent",
    "P2_B2_41_CAPABILITIES",
    "P2_B2_41_HANDLERS",
    "P2_B2_41_INTENT_TYPES",
    "P2_B2_41_OPS",
    "P2_B2_41_ORACLE_IDS",
    "bind_p2_b2_41_effect",
    "escort_legal_destroy_targets",
    "escort_spirit_detective_type_line",
    "escort_target_dealt_damage_to_player",
    "execute_p2_b2_41_intent",
    "is_basic_land_card",
    "is_land_card",
    "is_spirit_type_line",
    "lunar_hatchling_can_escape",
]
