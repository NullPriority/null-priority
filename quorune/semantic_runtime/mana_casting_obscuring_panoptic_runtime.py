"""Stage B real runtime handlers, binders, intents, and static hooks for P2 Batch 2 ``p2-sb-21`` (``p2-b2-06``).

Covers 3 face-down creature synergy cards:
1. Obscuring Aether (``70bfb805-2009-44c8-b5bd-2ca281637566``, DTK)
   - Static: Face-down creature spells you cast cost {1} less to cast.
     (No effect on manifest instructions; lost while turned face down.)
   - Activated ({1}{G}): Turn this enchantment face down (becomes a 2/2 creature;
     no morph cost so it cannot turn itself face up).
2. Panoptic Projektor (``1e1a787a-2294-472d-908d-d4d72821a7cc``, MKC)
   - Activated ({T}): The next face-down creature spell you cast this turn costs {3} less to cast.
   - Static: If turning a face-down permanent face up causes a triggered ability of a
     permanent you control to trigger, that ability triggers an additional time.
     (CR 603.2d; N copies => 1 + N triggers; replacement effects unaffected.)
3. Showstopping Surprise (``e16cbcbd-b03a-404c-8d1e-0a05848181d9``, MKC)
   - Instant ({3}{R}{R}): Choose target creature you control. Turn it face up if it's
     face down. Then it deals damage equal to its power to each other creature.
     (If it cannot be turned face up, it stays face down and still deals damage equal
     to its power — typically 2 — to each other creature.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import StaticComponentSpec, canonical_ability_fragments
from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierSpec
from ..face_up_effect_model import TURN_FACE_UP_EVENT
from ..morph import FACE_DOWN_CAST_METHODS
from ..object_predicate import ObjectQuerySpec
from ..trigger_participation import (
    StaticTriggerParticipation,
    TriggerMultiplierPredicate,
    TriggerMultiplierSpec,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

OBSCURING_AETHER_NAME = "Obscuring Aether"
OBSCURING_AETHER_ORACLE_ID = "70bfb805-2009-44c8-b5bd-2ca281637566"
OBSCURING_AETHER_COST_HANDLER_ID = "ability.static.p2-b2-06.face-down-cost-reduction.v1"
OBSCURING_AETHER_COST_CAPABILITY = "casting.cost.static_face_down_creature_reduction"
OBSCURING_AETHER_COST_TEMPLATE_ID = "p2-b2-06-obscuring-aether-face-down-cost-reduction-v1"
OBSCURING_AETHER_FACE_DOWN_OP = "p2_b2_06_turn_source_face_down"
OBSCURING_AETHER_FACE_DOWN_HANDLER_ID = "activation.p2-b2-06.turn-source-face-down.v1"
OBSCURING_AETHER_FACE_DOWN_CAPABILITY = "activation.turn_self_face_down.enchantment"
OBSCURING_AETHER_FACE_DOWN_TEMPLATE_ID = "p2-b2-06-obscuring-aether-turn-self-face-down-v1"
OBSCURING_AETHER_FACE_DOWN_DEPS: tuple[str, ...] = ("permanent.face_up.effect",)

PANOPTIC_PROJEKTOR_NAME = "Panoptic Projektor"
PANOPTIC_PROJEKTOR_ORACLE_ID = "1e1a787a-2294-472d-908d-d4d72821a7cc"
PANOPTIC_PROJEKTOR_COST_OP = "p2_b2_06_next_face_down_cost_reduction"
PANOPTIC_PROJEKTOR_COST_HANDLER_ID = "activation.p2-b2-06.next-face-down-cost-reduction.v1"
PANOPTIC_PROJEKTOR_COST_CAPABILITY = "activation.next_face_down_creature_cost_reduction"
PANOPTIC_PROJEKTOR_COST_TEMPLATE_ID = "p2-b2-06-panoptic-projektor-next-face-down-reduction-v1"
PANOPTIC_PROJEKTOR_COST_DEPS: tuple[str, ...] = ("casting.cost.next_eligible_spell_reduction",)
PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID = "ability.static.p2-b2-06.turn-face-up-trigger-multiplier.v1"
PANOPTIC_PROJEKTOR_MULTIPLIER_CAPABILITY = "trigger.multiplier.turn_face_up_controlled_permanent"
PANOPTIC_PROJEKTOR_MULTIPLIER_TEMPLATE_ID = "p2-b2-06-panoptic-projektor-turn-face-up-multiplier-v1"

SHOWSTOPPING_SURPRISE_NAME = "Showstopping Surprise"
SHOWSTOPPING_SURPRISE_ORACLE_ID = "e16cbcbd-b03a-404c-8d1e-0a05848181d9"
SHOWSTOPPING_SURPRISE_OP = "p2_b2_06_showstopping_surprise"
SHOWSTOPPING_SURPRISE_HANDLER_ID = "spell.p2-b2-06.showstopping-surprise.v1"
SHOWSTOPPING_SURPRISE_CAPABILITY = "spell.turn_face_up_then_power_damage_each_other_creature"
SHOWSTOPPING_SURPRISE_TEMPLATE_ID = "p2-b2-06-showstopping-surprise-v1"
SHOWSTOPPING_SURPRISE_DEPS: tuple[str, ...] = (
    "permanent.face_up.effect",
    "target.revalidate_resolution",
)

NEXT_FACE_DOWN_COST_STATS_KEY = "p2_b2_06_next_face_down_cost_reductions"

P2_B2_06_OPS = frozenset({
    OBSCURING_AETHER_FACE_DOWN_OP,
    PANOPTIC_PROJEKTOR_COST_OP,
    SHOWSTOPPING_SURPRISE_OP,
})

P2_B2_06_CAPABILITIES: tuple[str, ...] = (
    OBSCURING_AETHER_COST_CAPABILITY,
    OBSCURING_AETHER_FACE_DOWN_CAPABILITY,
    PANOPTIC_PROJEKTOR_COST_CAPABILITY,
    PANOPTIC_PROJEKTOR_MULTIPLIER_CAPABILITY,
    SHOWSTOPPING_SURPRISE_CAPABILITY,
)

P2_B2_06_ORACLE_IDS: dict[str, str] = {
    OBSCURING_AETHER_NAME: OBSCURING_AETHER_ORACLE_ID,
    PANOPTIC_PROJEKTOR_NAME: PANOPTIC_PROJEKTOR_ORACLE_ID,
    SHOWSTOPPING_SURPRISE_NAME: SHOWSTOPPING_SURPRISE_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Static ability component handlers (registered in player_ability_fragments)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObscuringAetherCostReductionStaticHandler:
    handler_id: str = OBSCURING_AETHER_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.face_down_cost_reduction"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("601.2f", "708.2", "708.4")
    capability_dependencies: tuple[str, ...] = ("casting.cost.modifier.fixed_query",)

    def validate(self, value: Any) -> bool:
        expected = {
            "handler_id": self.handler_id,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "amount": 1,
        }
        if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int or type(value.get("amount")) is not int or dict(value) != expected:
            raise SemanticNodeError("Obscuring Aether cost reduction requires its exact static descriptor")
        return True

    def lower(self, value: Any, context: Any) -> tuple[Any, ...]:
        del context
        self.validate(value)
        return ()


@dataclass(frozen=True, slots=True)
class PanopticProjektorMultiplierStaticHandler:
    handler_id: str = PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.turn_face_up_trigger_multiplier"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("603.2d", "708.8")
    capability_dependencies: tuple[str, ...] = ("trigger.participation.typed_source_event",)

    def validate(self, value: Any) -> bool:
        expected = {
            "handler_id": self.handler_id,
            "schema_version": 1,
            "event": "characteristics.evaluate",
        }
        if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int or dict(value) != expected:
            raise SemanticNodeError("Panoptic Projektor multiplier requires its exact static descriptor")
        return True

    def lower(self, value: Any, context: Any) -> tuple[Any, ...]:
        del context
        self.validate(value)
        return ()


# ---------------------------------------------------------------------------
# Static ability component counting (Layer 6 / copy / face-down safe)
# ---------------------------------------------------------------------------


def _source_static_handler_entries(
    host: Any,
    card: Any,
    characteristics: Mapping[str, Any] | None,
    handler_id: str,
) -> list[Mapping[str, Any]]:
    """Return all currently active trusted static descriptors matching ``handler_id`` on ``card``."""
    if card.zone != "battlefield" or getattr(card, "phased_out", False) or getattr(card, "face_down", False):
        return []
    semantics = getattr(host, "semantics", None)
    if semantics is None or not callable(getattr(host, "semantic_program_is_current_trusted", None)):
        return []
    data = characteristics if characteristics is not None else host._effective_card_data(card)
    matched: list[Mapping[str, Any]] = []
    seen_keys: set[str] = set()
    for fragment in canonical_ability_fragments(data.get("ability_fragments", ())):
        if not isinstance(fragment, StaticComponentSpec) or fragment.semantic_key in seen_keys:
            continue
        seen_keys.add(fragment.semantic_key)
        program = semantics.get(fragment.semantic_key)
        if program is None or not host.semantic_program_is_current_trusted(program):
            continue
        if program.active_zone != "battlefield":
            continue
        for descriptor in program.handlers:
            if isinstance(descriptor, Mapping) and descriptor.get("handler_id") == handler_id:
                matched.append(descriptor)
    return matched


# ---------------------------------------------------------------------------
# Obscuring Aether + Panoptic Projektor face-down cast cost reductions
# ---------------------------------------------------------------------------


def _active_next_face_down_entries(host: Any, seat: str) -> list[dict[str, Any]]:
    players = getattr(getattr(host, "state", None), "players", None)
    if not players or seat not in players:
        return []
    raw = players[seat].stats.get(NEXT_FACE_DOWN_COST_STATS_KEY)
    if not isinstance(raw, list) or not raw:
        return []
    turn_seq = host.state.turn_sequence
    return [
        entry
        for entry in raw
        if isinstance(entry, Mapping)
        and entry.get("turn_sequence") == turn_seq
        and type(entry.get("amount")) is int
        and entry["amount"] > 0
    ]


def active_p2_b2_06_face_down_cost_reductions(
    host: Any,
    seat: str,
    card: Any,
    *,
    cast_type_line: str | None = None,
    face_down_method: str | None = None,
) -> tuple[PublicCastCostModifierSpec, ...]:
    """Return active generic cost reductions for a face-down creature spell cast by ``seat``.

    - Only applies when casting a spell face down (``face_down_method in FACE_DOWN_CAST_METHODS``).
      Has zero effect on manifest instructions or face-up casts (Scryfall 2015-02-25 ruling).
    - Stacks across multiple Obscuring Aethers, copies, and Panoptic Projektor activations.
    """
    del card
    if face_down_method not in FACE_DOWN_CAST_METHODS:
        return ()
    if cast_type_line is not None:
        type_parts = getattr(host, "_type_parts", None)
        if callable(type_parts):
            primary = type_parts(str(cast_type_line))[0]
            if primary and "creature" not in primary:
                return ()
    state = getattr(host, "state", None)
    players = getattr(state, "players", None)
    if not players or seat not in players:
        return ()

    specs: list[PublicCastCostModifierSpec] = []
    any_spell_query = (ObjectQuerySpec(),)

    # Obscuring Aether static {1} reductions (one per active copy/instance).
    semantics = getattr(host, "semantics", None)
    has_static = False
    if semantics is not None:
        programs_for_handler = getattr(semantics, "programs_for_handler", None)
        if callable(programs_for_handler):
            has_static = bool(programs_for_handler(OBSCURING_AETHER_COST_HANDLER_ID))
        else:
            has_static = True
    if has_static:
        for perm_id in players[seat].zones["battlefield"]:
            permanent = state.cards.get(perm_id)
            if permanent is None or permanent.controller != seat:
                continue
            for desc in _source_static_handler_entries(
                host, permanent, None, OBSCURING_AETHER_COST_HANDLER_ID
            ):
                amount = desc.get("amount", 1)
                if type(amount) is int and amount > 0:
                    specs.append(
                        PublicCastCostModifierSpec(
                            CastCostAffectedController.SOURCE_CONTROLLER,
                            any_spell_query,
                            -amount,
                        )
                    )

    # Panoptic Projektor turn-scoped next-face-down-spell {3} reductions.
    for entry in _active_next_face_down_entries(host, seat):
        specs.append(
            PublicCastCostModifierSpec(
                CastCostAffectedController.SOURCE_CONTROLLER,
                any_spell_query,
                -entry["amount"],
            )
        )

    return tuple(specs)


def consume_p2_b2_06_next_face_down_cost_reductions(
    host: Any,
    proposal: Any,
    *,
    preparing: bool,
) -> int:
    """Consume active Panoptic Projektor reductions when a face-down creature cast commits.

    Never consumes on ``preparing=True`` (cost preview / legal action enumeration),
    and never consumes on face-up spell casts.
    """
    if preparing:
        return 0
    seat = getattr(proposal, "seat", None)
    if type(seat) is not str or not seat:
        return 0
    cast_method = getattr(proposal, "cast_method", None)
    if cast_method is None:
        details = getattr(proposal, "details", None)
        if details is not None:
            if isinstance(details, Mapping):
                cast_method = details.get("cast_method")
            else:
                get_fn = getattr(details, "get", None)
                if callable(get_fn):
                    cast_method = get_fn("cast_method")
                else:
                    from ..rules.action_proposals import thaw_json

                    thawed = thaw_json(details)
                    if isinstance(thawed, Mapping):
                        cast_method = thawed.get("cast_method")
    if cast_method is None:
        cost_opt = getattr(proposal, "cost_option_id", None)
        if cost_opt in FACE_DOWN_CAST_METHODS:
            cast_method = cost_opt
    if cast_method not in FACE_DOWN_CAST_METHODS:
        return 0
    players = getattr(getattr(host, "state", None), "players", None)
    if not players or seat not in players:
        return 0
    stats = players[seat].stats
    raw = stats.get(NEXT_FACE_DOWN_COST_STATS_KEY)
    if not isinstance(raw, list) or not raw:
        return 0
    turn_seq = host.state.turn_sequence
    consumed = 0
    remaining: list[dict[str, Any]] = []
    for entry in raw:
        if isinstance(entry, Mapping) and entry.get("turn_sequence") == turn_seq:
            consumed += 1
        elif isinstance(entry, Mapping) and type(entry.get("turn_sequence")) is int and entry["turn_sequence"] > turn_seq:
            remaining.append(dict(entry))
    if remaining:
        stats[NEXT_FACE_DOWN_COST_STATS_KEY] = remaining
    else:
        stats.pop(NEXT_FACE_DOWN_COST_STATS_KEY, None)
    return consumed


# ---------------------------------------------------------------------------
# Panoptic Projektor static turn-face-up trigger multiplier (CR 603.2d)
# ---------------------------------------------------------------------------


def panoptic_projektor_trigger_participations(
    host: Any,
    *,
    source: Any,
    controller: str,
    event: str,
    candidates: Any,
    source_characteristics: Mapping[str, Any] | None,
    active_zone: str,
    prevention_only: bool,
) -> tuple[StaticTriggerParticipation, ...]:
    """Return one additional trigger participation per active Panoptic Projektor controlled by ``controller``.

    Per Scryfall 2024-02-02 rulings:
    - Affects a permanent's own turn-face-up triggers and other permanents' triggers caused
      by turning a face-down permanent face up.
    - N copies cause 1 + N total triggers (additive, never multiplicative).
    - Replacement effects ("as [this permanent] is turned face up") do not pass through here.
    """
    if prevention_only or active_zone != "battlefield":
        return ()
    if event.removesuffix(".self") != TURN_FACE_UP_EVENT:
        return ()
    if source.controller != controller:
        return ()
    active_seats = getattr(host, "active_seats", None)
    if active_seats is not None and controller not in active_seats:
        return ()
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return ()
    programs_for_handler = getattr(semantics, "programs_for_handler", None)
    if callable(programs_for_handler) and not programs_for_handler(PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID):
        return ()

    spec = TriggerMultiplierSpec(
        TriggerMultiplierPredicate.TYPED_SOURCE_EVENT,
        schema_version=2,
        rule="controlled_permanent_source",
    )
    result: list[StaticTriggerParticipation] = []
    for modifier in candidates:
        if modifier.zone != "battlefield" or modifier.phased_out or modifier.controller != controller:
            continue
        view = (source_characteristics or {}).get(modifier.object_id)
        entries = _source_static_handler_entries(
            host, modifier, view, PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID
        )
        for _ in entries:
            result.append(
                StaticTriggerParticipation(
                    modifier.object_id,
                    modifier.logical_object_id,
                    controller,
                    "battlefield",
                    spec,
                )
            )
    return tuple(result)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_06_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving ``p2-b2-06`` activated/spell stack items to their exact identities."""
    op = raw_effect.get("op")
    if op not in P2_B2_06_OPS:
        return None
    if op == OBSCURING_AETHER_FACE_DOWN_OP:
        if item.kind not in {"activated_ability", "activated_ability_copy"} or item.context.get("currently_resolving") is not True:
            raise ValueError("Obscuring Aether turn-face-down requires a resolving activated ability")
        source_obj_id = item.source_object_id
        source_card = host.state.cards.get(source_obj_id or "") if source_obj_id else None
        bound = dict(raw_effect)
        if source_card is not None:
            bound["_source_object_id"] = source_card.object_id
            bound["_source_logical_object_id"] = source_card.logical_object_id
            bound["_source_ref"] = source_card.ref
        return bound
    if op == PANOPTIC_PROJEKTOR_COST_OP:
        if item.kind not in {"activated_ability", "activated_ability_copy"} or item.context.get("currently_resolving") is not True:
            raise ValueError("Panoptic Projektor cost reduction requires a resolving activated ability")
        bound = dict(raw_effect)
        bound["_controller"] = item.controller
        return bound
    if op == SHOWSTOPPING_SURPRISE_OP:
        if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
            raise ValueError("Showstopping Surprise requires a resolving spell")
        bound = dict(raw_effect)
        bound["_controller"] = item.controller
        return bound
    return None


# ---------------------------------------------------------------------------
# Obscuring Aether activated handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ObscuringAetherFaceDownIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("source_object_id", self.source_object_id),
            ("source_logical_object_id", self.source_logical_object_id),
            ("source_ref", self.source_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Obscuring Aether intent requires nonempty {label}")


@dataclass(frozen=True, slots=True)
class ObscuringAetherFaceDownHandler:
    operation: str = OBSCURING_AETHER_FACE_DOWN_OP
    handler_id: str = OBSCURING_AETHER_FACE_DOWN_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.face_status"
    rule_references: tuple[str, ...] = ("602.2", "708.2", "708.2a")
    capability_dependencies: tuple[str, ...] = OBSCURING_AETHER_FACE_DOWN_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Obscuring Aether turn-face-down requires a resolving ability")
        actor = context.query.require_active_seat(context.actor)
        source_object_id = effect.get("_source_object_id") or context.source.object_id
        source_logical_id = effect.get("_source_logical_object_id") or context.source.logical_object_id
        source_ref = effect.get("_source_ref") or context.source.card_ref
        if any(type(v) is not str or not v for v in (source_object_id, source_logical_id, source_ref)):
            raise SemanticNodeError("Obscuring Aether requires its exact source permanent incarnation")
        intent = ObscuringAetherFaceDownIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_id,
            source_ref=source_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_obscuring_aether_face_down_intent(
    sink: Any,
    intent: ObscuringAetherFaceDownIntent,
) -> bool:
    """Turn the exact Obscuring Aether permanent incarnation face down as a 2/2 creature."""
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Obscuring Aether requires its current resolving activated ability")

    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.face_down
        or card.logical_object_id != intent.source_logical_object_id
        or card.ref != intent.source_ref
    ):
        return False
    turned = ZoneTransitionOwner(sink).turn_face_down(card)
    if turned:
        sink._log(
            intent.actor,
            "permanent.turn_face_down",
            f"{card.ref} was turned face down.",
            {"object": card.ref, "reason": intent.reason},
            changed_objects=[card.object_id],
            importance=1,
        )
    return bool(turned)


# ---------------------------------------------------------------------------
# Panoptic Projektor activated handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PanopticProjektorCostReductionIntent:
    actor: str
    stack_ref: str
    source_ref: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("source_ref", self.source_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Panoptic Projektor intent requires nonempty {label}")
        if type(self.amount) is not int or self.amount <= 0:
            raise SemanticNodeError("Panoptic Projektor reduction amount must be a positive integer")


@dataclass(frozen=True, slots=True)
class PanopticProjektorCostReductionHandler:
    operation: str = PANOPTIC_PROJEKTOR_COST_OP
    handler_id: str = PANOPTIC_PROJEKTOR_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.cost_reduction"
    rule_references: tuple[str, ...] = ("601.2f", "602.2", "611.2a")
    capability_dependencies: tuple[str, ...] = PANOPTIC_PROJEKTOR_COST_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Panoptic Projektor requires a resolving activated ability")
        actor = context.query.require_active_seat(context.actor)
        amount = effect.get("amount", 3)
        if type(amount) is not int or amount <= 0:
            raise SemanticNodeError("Panoptic Projektor reduction amount must be a positive integer")
        source_ref = context.source.card_ref or context.source.stack_ref
        intent = PanopticProjektorCostReductionIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            amount=amount,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_panoptic_projektor_cost_reduction_intent(
    sink: Any,
    intent: PanopticProjektorCostReductionIntent,
) -> str:
    """Record a one-shot turn-scoped face-down creature spell cost reduction for ``intent.actor``."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Panoptic Projektor requires its current resolving activated ability")

    stats = sink.state.players[intent.actor].stats
    current_turn = sink.state.turn_sequence
    raw = stats.get(NEXT_FACE_DOWN_COST_STATS_KEY)
    entries = [
        dict(e)
        for e in (raw if isinstance(raw, list) else ())
        if isinstance(e, Mapping) and e.get("turn_sequence") == current_turn
    ]
    effect_id = sink._next_ref("PF")
    entries.append({
        "effect_id": effect_id,
        "source_ref": intent.source_ref,
        "amount": intent.amount,
        "turn_sequence": current_turn,
    })
    stats[NEXT_FACE_DOWN_COST_STATS_KEY] = entries
    sink._log(
        intent.actor,
        "casting.next_face_down_cost.created",
        f"The next face-down creature spell {intent.actor} casts this turn costs {{{intent.amount}}} less to cast.",
        {
            "effect_id": effect_id,
            "source": intent.source_ref,
            "amount": intent.amount,
            "turn_sequence": current_turn,
        },
        changed_players=[intent.actor],
        importance=1,
    )
    return effect_id


# ---------------------------------------------------------------------------
# Showstopping Surprise spell handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShowstoppingSurpriseIntent:
    actor: str
    stack_ref: str
    target_ref: str
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("target_ref", self.target_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Showstopping Surprise intent requires nonempty {label}")


@dataclass(frozen=True, slots=True)
class ShowstoppingSurpriseHandler:
    operation: str = SHOWSTOPPING_SURPRISE_OP
    handler_id: str = SHOWSTOPPING_SURPRISE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.face_up_and_damage"
    rule_references: tuple[str, ...] = ("115.1a", "120.1", "608.2b", "708.8")
    capability_dependencies: tuple[str, ...] = SHOWSTOPPING_SURPRISE_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Showstopping Surprise requires a resolving spell")
        actor = context.query.require_active_seat(context.actor)
        target_ref = effect.get("target")
        if type(target_ref) is not str or not target_ref.strip():
            raise SemanticNodeError("Showstopping Surprise requires a resolved target creature reference")
        intent = ShowstoppingSurpriseIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_ref=target_ref.strip(),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_showstopping_surprise_intent(
    sink: Any,
    intent: ShowstoppingSurpriseIntent,
) -> dict[str, Any]:
    """Turn target creature you control face up if face down, then it deals damage equal to its power to each other creature.

    Per Scryfall 2024-02-02 ruling: if the target is a face-down creature that cannot be
    turned face up for any reason, it remains face down and still deals damage equal to its
    power (typically 2) to each other creature.
    """
    from ..damage import damage_proposal, resolve_damage_batch, source_snapshot
    from ..errors import GameRuleError
    from ..rules.morph_actions import dispatch_permanent_turn_face_up
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Showstopping Surprise requires its current resolving spell")

    try:
        target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    except GameRuleError:
        return {"turned_face_up": False, "damage_amount": 0, "targets": ()}

    if target.phased_out or target.controller != intent.actor:
        return {"turned_face_up": False, "damage_amount": 0, "targets": ()}
    target_types = sink._type_parts(str(sink._effective_card_data(target).get("type_line") or ""))[0]
    if "creature" not in target_types:
        return {"turned_face_up": False, "damage_amount": 0, "targets": ()}

    turned_face_up = False
    if target.face_down:
        turned_face_up = bool(
            ZoneTransitionOwner(sink).turn_face_up(target, viewers=tuple(sink.seats))
        )
        if turned_face_up:
            sink._log(
                intent.actor,
                "permanent.turn_face_up",
                f"{target.ref} was turned face up.",
                {
                    "object": target.ref,
                    "actor": intent.actor,
                    "controller": target.controller,
                    "reason": intent.reason,
                },
                changed_objects=[target.object_id],
                changed_players=[target.controller],
                importance=1,
            )
            dispatch_permanent_turn_face_up(sink, target, intent.actor)

    if target.zone != "battlefield" or target.phased_out:
        return {"turned_face_up": turned_face_up, "damage_amount": 0, "targets": ()}

    power = sink._numeric_stat(target.object_id, "power")
    if type(power) is not int or power <= 0:
        return {"turned_face_up": turned_face_up, "damage_amount": 0, "targets": ()}

    other_creatures = sorted(
        (
            card
            for card in sink.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.object_id != target.object_id
            and "creature" in sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))[0]
        ),
        key=lambda c: c.ref,
    )
    if not other_creatures:
        return {"turned_face_up": turned_face_up, "damage_amount": power, "targets": ()}

    source_snap = source_snapshot(
        sink,
        target.ref,
        controller=target.controller,
        source_card=target,
        combat=False,
    )
    proposals = [
        damage_proposal(
            sink,
            proposal_id=f"showstopping:{intent.stack_ref}:{target.ref}:{other.ref}",
            actor=intent.actor,
            source_ref=target.ref,
            target=other.ref,
            amount=power,
            combat=False,
            reason=intent.reason,
            source_override=source_snap,
        )
        for other in other_creatures
    ]
    resolve_damage_batch(sink, proposals)
    return {
        "turned_face_up": turned_face_up,
        "damage_amount": power,
        "targets": tuple(other.ref for other in other_creatures),
    }


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B2_06_HANDLERS = (
    ObscuringAetherFaceDownHandler(),
    PanopticProjektorCostReductionHandler(),
    ShowstoppingSurpriseHandler(),
)

P2_B2_06_INTENT_TYPES = (
    ObscuringAetherFaceDownIntent,
    PanopticProjektorCostReductionIntent,
    ShowstoppingSurpriseIntent,
)


def execute_p2_b2_06_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ObscuringAetherFaceDownIntent):
        return intent.actor, execute_obscuring_aether_face_down_intent(sink, intent)
    if isinstance(intent, PanopticProjektorCostReductionIntent):
        return intent.actor, execute_panoptic_projektor_cost_reduction_intent(sink, intent)
    if isinstance(intent, ShowstoppingSurpriseIntent):
        return intent.actor, execute_showstopping_surprise_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_06 intent {type(intent).__name__}")


__all__ = [
    "NEXT_FACE_DOWN_COST_STATS_KEY",
    "OBSCURING_AETHER_COST_CAPABILITY",
    "OBSCURING_AETHER_COST_HANDLER_ID",
    "OBSCURING_AETHER_COST_TEMPLATE_ID",
    "OBSCURING_AETHER_FACE_DOWN_CAPABILITY",
    "OBSCURING_AETHER_FACE_DOWN_DEPS",
    "OBSCURING_AETHER_FACE_DOWN_HANDLER_ID",
    "OBSCURING_AETHER_FACE_DOWN_OP",
    "OBSCURING_AETHER_FACE_DOWN_TEMPLATE_ID",
    "OBSCURING_AETHER_NAME",
    "OBSCURING_AETHER_ORACLE_ID",
    "ObscuringAetherCostReductionStaticHandler",
    "ObscuringAetherFaceDownHandler",
    "ObscuringAetherFaceDownIntent",
    "P2_B2_06_CAPABILITIES",
    "P2_B2_06_HANDLERS",
    "P2_B2_06_INTENT_TYPES",
    "P2_B2_06_OPS",
    "P2_B2_06_ORACLE_IDS",
    "PANOPTIC_PROJEKTOR_COST_CAPABILITY",
    "PANOPTIC_PROJEKTOR_COST_DEPS",
    "PANOPTIC_PROJEKTOR_COST_HANDLER_ID",
    "PANOPTIC_PROJEKTOR_COST_OP",
    "PANOPTIC_PROJEKTOR_COST_TEMPLATE_ID",
    "PANOPTIC_PROJEKTOR_MULTIPLIER_CAPABILITY",
    "PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID",
    "PANOPTIC_PROJEKTOR_MULTIPLIER_TEMPLATE_ID",
    "PANOPTIC_PROJEKTOR_NAME",
    "PANOPTIC_PROJEKTOR_ORACLE_ID",
    "PanopticProjektorCostReductionHandler",
    "PanopticProjektorCostReductionIntent",
    "PanopticProjektorMultiplierStaticHandler",
    "SHOWSTOPPING_SURPRISE_CAPABILITY",
    "SHOWSTOPPING_SURPRISE_DEPS",
    "SHOWSTOPPING_SURPRISE_HANDLER_ID",
    "SHOWSTOPPING_SURPRISE_NAME",
    "SHOWSTOPPING_SURPRISE_OP",
    "SHOWSTOPPING_SURPRISE_ORACLE_ID",
    "SHOWSTOPPING_SURPRISE_TEMPLATE_ID",
    "ShowstoppingSurpriseHandler",
    "ShowstoppingSurpriseIntent",
    "active_p2_b2_06_face_down_cost_reductions",
    "bind_p2_b2_06_effect",
    "consume_p2_b2_06_next_face_down_cost_reductions",
    "execute_obscuring_aether_face_down_intent",
    "execute_p2_b2_06_intent",
    "execute_panoptic_projektor_cost_reduction_intent",
    "execute_showstopping_surprise_intent",
    "panoptic_projektor_trigger_participations",
]
