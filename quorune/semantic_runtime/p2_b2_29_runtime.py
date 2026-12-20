"""Stage B real runtime handlers, intents, and stack binders for P2 Bundle ``p2-b2-29`` (``p2-sb-44``).

Covers 2 ``activation.loyalty`` planeswalkers:
1. Tezzeret, Betrayer of Flesh (``5dedd5a9-bc5d-47bb-9ae1-7d683843d041``, ``{2}{U}{U}``, loyalty 4)
   - Static: "The first activated ability of an artifact you activate each turn costs {2} less to activate."
     - Wired via ``TezzeretArtifactDiscountHandler`` + turn-scoped activation counter
       ``record_artifact_ability_activation`` / ``tezzeret_artifact_activation_generic_discount``
       (mana abilities DO count as the first activated ability of an artifact per Scryfall ruling;
       multiple Tezzerets stack; only reduces generic mana down to 0).
   - ``+1``: natively compiled as ``draw-then-alternative-quality-discard-v1`` (``exact=True``
     with trusted mechanics).
   - ``-2``: "Target artifact becomes an artifact creature. If it isn't a Vehicle, it has base
     power and toughness 4/4."
     - Wired via ``TezzeretAnimateArtifactHandler`` / ``execute_tezzeret_animate_artifact_intent``
       (Layers 4 and conditionally 7b, ``ContinuousEffectDuration.ZONE_OBJECT``; checks Vehicle
       subtype at resolution; does NOT count as crewing).
   - ``-6``: natively compiled as ``create-compiled-emblem-v1`` with child
     ``fixed-typed-effect-tap-state-trigger-v1`` (``exact=True``).
2. Sorin, Lord of Innistrad (``5c780dda-ee76-482a-a610-53c321c4fdec``, ``{2}{W}{B}``, loyalty 3)
   - ``+1``: natively compiled as ``create-fixed-creature-token-v2`` (``exact=True``).
   - ``-2``: natively compiled as ``create-compiled-emblem-v1`` with child
     ``continuous-fixed-query-anthem-v2`` (``exact=True``).
   - ``-6``: "Destroy up to three target creatures and/or other planeswalkers. Return each card
     put into a graveyard this way to the battlefield under your control."
     - Wired via ``SorinDestroyReturnHandler`` / ``execute_sorin_destroy_return_intent``
       (revalidates targets per CR 608.2b, destroys via ``destroy_permanent_refs`` respecting
       indestructible and replacement effects, returns only nontoken cards that actually entered
       a graveyard from that destruction to the battlefield under Sorin's controller's control).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

TEZZERET_NAME = "Tezzeret, Betrayer of Flesh"
TEZZERET_ORACLE_ID = "5dedd5a9-bc5d-47bb-9ae1-7d683843d041"

TEZZERET_DISCOUNT_CAPABILITY = "planeswalker.tezzeret_betrayer_of_flesh.artifact_activation_discount"
TEZZERET_DISCOUNT_OP = "p2_b2_29_tezzeret_artifact_discount"
TEZZERET_DISCOUNT_HANDLER_ID = "p2.b2.29.tezzeret-artifact-discount.v1"
TEZZERET_DISCOUNT_TEMPLATE_ID = "p2-b2-29-tezzeret-artifact-activation-discount-v1"
TEZZERET_DISCOUNT_EVENT = "activation.mana_cost.modify"
TEZZERET_DISCOUNT_PROGRAM_KEY = f"{TEZZERET_ORACLE_ID}:static:front:n1"
TEZZERET_DISCOUNT_RUNTIME_DEPS: tuple[str, ...] = (
    "activation.mana_cost.static_generic",
    "activation.loyalty.committed_usage",
)

TEZZERET_ANIMATE_CAPABILITY = "planeswalker.tezzeret_betrayer_of_flesh.animate_artifact"
TEZZERET_ANIMATE_OP = "p2_b2_29_tezzeret_animate_artifact"
TEZZERET_ANIMATE_HANDLER_ID = "p2.b2.29.tezzeret-animate-artifact.v1"
TEZZERET_ANIMATE_TEMPLATE_ID = "p2-b2-29-tezzeret-animate-artifact-v1"
TEZZERET_ANIMATE_EFFECT_PREFIX = "p2-b2-29-tezzeret-animate:"
TEZZERET_ANIMATE_RUNTIME_DEPS: tuple[str, ...] = (
    "activation.loyalty.committed_usage",
    "continuous.characteristics.fixed_public_state",
    "target.revalidate_resolution",
    "target.permanent.characteristic_predicate",
)

SORIN_NAME = "Sorin, Lord of Innistrad"
SORIN_ORACLE_ID = "5c780dda-ee76-482a-a610-53c321c4fdec"

SORIN_ULTIMATE_CAPABILITY = "planeswalker.sorin_lord_of_innistrad.destroy_and_return"
SORIN_ULTIMATE_OP = "p2_b2_29_sorin_destroy_return"
SORIN_ULTIMATE_HANDLER_ID = "p2.b2.29.sorin-destroy-return.v1"
SORIN_ULTIMATE_TEMPLATE_ID = "p2-b2-29-sorin-destroy-return-v1"
SORIN_ULTIMATE_RUNTIME_DEPS: tuple[str, ...] = (
    "activation.loyalty.committed_usage",
    "target.revalidate_resolution",
    "target.permanent.characteristic_predicate",
    "zone.change.destination_replacement",
)

ARTIFACT_ACTIVATIONS_TURN_STATS_KEY = "p2_b2_29_artifact_activations_by_turn"

P2_B2_29_CAPABILITIES: tuple[str, ...] = (
    TEZZERET_DISCOUNT_CAPABILITY,
    TEZZERET_ANIMATE_CAPABILITY,
    SORIN_ULTIMATE_CAPABILITY,
)

P2_B2_29_OPS: frozenset[str] = frozenset({
    TEZZERET_DISCOUNT_OP,
    TEZZERET_ANIMATE_OP,
    SORIN_ULTIMATE_OP,
})

P2_B2_29_ORACLE_IDS: dict[str, str] = {
    TEZZERET_NAME: TEZZERET_ORACLE_ID,
    SORIN_NAME: SORIN_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _card_type_parts(host: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    eff_fn = getattr(host, "_effective_type_parts", None)
    if callable(eff_fn):
        primary, subtypes, supertypes = eff_fn(card)
        return (
            frozenset(str(x).casefold() for x in primary),
            frozenset(str(x).casefold() for x in subtypes),
            frozenset(str(x).casefold() for x in supertypes),
        )
    data_fn = getattr(host, "_effective_card_data", None)
    type_line = str((data_fn(card) or {}).get("type_line") or "") if callable(data_fn) else ""
    primary, subtypes, supertypes = type_parts(type_line)
    return (
        frozenset(str(x).casefold() for x in primary),
        frozenset(str(x).casefold() for x in subtypes),
        frozenset(str(x).casefold() for x in supertypes),
    )


def _is_artifact_permanent(host: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    primary, _, _ = _card_type_parts(host, card)
    return "artifact" in primary


def _is_vehicle_permanent(host: Any, card: Any) -> bool:
    _, subtypes, _ = _card_type_parts(host, card)
    return "vehicle" in subtypes


def _find_battlefield_card_by_ref(host: Any, ref: str) -> Any | None:
    for card in host.state.cards.values():
        if getattr(card, "ref", None) == ref:
            if card.zone == "battlefield" and not getattr(card, "phased_out", False):
                return card
            return None
    return None


def _require_current_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    stack = getattr(sink.state, "stack", None) or ()
    for item in reversed(stack):
        if item.ref == stack_ref:
            if item.controller != actor or item.context.get("currently_resolving") is not True:
                raise SemanticNodeError(f"{label} requires its current resolving stack ability")
            return item
    raise SemanticNodeError(f"{label} requires its current resolving stack ability")


# ---------------------------------------------------------------------------
# 1. Tezzeret, Betrayer of Flesh — Static artifact activation cost discount
# ---------------------------------------------------------------------------

def tezzeret_discount_descriptor() -> dict[str, Any]:
    return {
        "handler_id": TEZZERET_DISCOUNT_HANDLER_ID,
        "schema_version": 1,
        "event": TEZZERET_DISCOUNT_EVENT,
    }


@dataclass(frozen=True, slots=True)
class TezzeretArtifactDiscountHandler:
    handler_id: str = TEZZERET_DISCOUNT_HANDLER_ID
    schema_version: int = 1
    family: str = "planeswalker.tezzeret_betrayer_of_flesh.artifact_activation_discount"
    event: str = TEZZERET_DISCOUNT_EVENT
    rule_references: tuple[str, ...] = ("601.2f", "602.2b", "604.1")
    capability_dependencies: tuple[str, ...] = TEZZERET_DISCOUNT_RUNTIME_DEPS

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if (
            not isinstance(descriptor, Mapping)
            or type(descriptor.get("schema_version")) is not int
            or FrozenMap(descriptor) != FrozenMap(tezzeret_discount_descriptor())
        ):
            raise SemanticNodeError("Tezzeret artifact activation discount descriptor is malformed")

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[Any, ...]:
        del context
        from ..activation_cost_modifiers import FixedActivationCostModifierSpec

        self.validate(descriptor)
        return (
            FixedActivationCostModifierSpec(
                generic_adjustment=-2,
                predicate=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",)),
                subject_relation="query",
                controller_relation="source_controller",
                ability_scope="all",
                minimum_mana=0,
            ),
        )


def ensure_tezzeret_discount_program(
    semantics: Any,
    record: Any = None,
    *,
    trust_level: str = "provisional",
) -> Any:
    """Register Tezzeret's static artifact activation cost reduction ``SemanticProgram``.

    ``program_composition`` currently emits ``SemanticProgram`` objects only for
    registered component handlers; this helper registers the typed static program
    for ``TEZZERET_DISCOUNT_EVENT`` without touching generic compiler modules.
    """
    from ..semantics import SemanticProgram
    from hashlib import sha256

    existing = semantics.get(TEZZERET_DISCOUNT_PROGRAM_KEY)
    if existing is not None:
        return existing
    oracle_text = str(getattr(record, "oracle_text", "") or "") if record is not None else ""
    oracle_hash = sha256(oracle_text.encode("utf-8")).hexdigest() if oracle_text else "p2-b2-29-oracle"
    rulings_hash = sha256(b"p2-b2-29-tezzeret-rulings-v1").hexdigest()
    trusted = trust_level == "trusted"
    program = SemanticProgram(
        key=TEZZERET_DISCOUNT_PROGRAM_KEY,
        label="Tezzeret, Betrayer of Flesh: first artifact ability costs {2} less",
        oracle_id=TEZZERET_ORACLE_ID,
        ability_id="front:n1",
        active_zone="battlefield",
        event=TEZZERET_DISCOUNT_EVENT,
        effects=[],
        handlers=[],
        trust_level=trust_level,
        requires_arbiter=not trusted,
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-sb-44",
            "review_status": "trusted" if trusted else "provisional",
            "oracle_id": TEZZERET_ORACLE_ID,
        },
        tests=[
            "tests.test_p2_sb_44.P2Sb44TezzeretBetrayerOfFleshTests.test_static_discount_first_artifact_per_turn_mana_ability_counts_and_stacks_p2_sb_44",
        ],
        capability_dependencies=[],
        capability_closure=None,
    )
    semantics.put(program)
    return program


def _source_has_trusted_tezzeret_discount(host: Any, permanent: Any) -> bool:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    trust_fn = getattr(host, "semantic_program_is_current_trusted", None)
    programs_for_oracle = getattr(semantics, "programs_for_oracle", None)
    candidates: list[Any] = []
    if callable(programs_for_oracle):
        candidates.extend(programs_for_oracle(permanent.oracle_id))
    programs_for_handler = getattr(semantics, "programs_for_handler", None)
    if callable(programs_for_handler):
        candidates.extend(programs_for_handler(TEZZERET_DISCOUNT_HANDLER_ID))
    for program in candidates:
        if callable(trust_fn) and not trust_fn(program):
            continue
        if (
            program.active_zone != "battlefield"
            or program.event != TEZZERET_DISCOUNT_EVENT
        ):
            continue
        prov = getattr(program, "provenance", None) or {}
        prog_oid = prov.get("oracle_id")
        if prog_oid and prog_oid != permanent.oracle_id:
            continue
        if program.key == TEZZERET_DISCOUNT_PROGRAM_KEY:
            return True
        if any(
            isinstance(e, Mapping) and e.get("op") == TEZZERET_DISCOUNT_OP
            for e in (getattr(program, "effects", ()) or ())
        ):
            return True
        if any(
            isinstance(desc, Mapping) and desc.get("handler_id") == TEZZERET_DISCOUNT_HANDLER_ID
            for desc in (getattr(program, "handlers", ()) or ())
        ):
            return True
    return False


def active_tezzeret_discount_sources(host: Any, seat: str) -> tuple[Any, ...]:
    """Return active, non-phased-out battlefield Tezzeret permanents controlled by ``seat``."""
    state = getattr(host, "state", None)
    players = getattr(state, "players", None)
    if not players or seat not in players:
        return ()
    sources: list[Any] = []
    for object_id in players[seat].zones["battlefield"]:
        permanent = state.cards.get(object_id)
        if permanent is None or permanent.controller != seat or getattr(permanent, "phased_out", False):
            continue
        if permanent.oracle_id == TEZZERET_ORACLE_ID and _source_has_trusted_tezzeret_discount(host, permanent):
            sources.append(permanent)
    return tuple(sources)


def artifact_activations_this_turn(state: Any, seat: str) -> int:
    """Return how many activated abilities of artifacts ``seat`` has activated this turn."""
    player = state.players.get(seat)
    if player is None:
        return 0
    tracker = player.stats.get(ARTIFACT_ACTIVATIONS_TURN_STATS_KEY)
    if not isinstance(tracker, Mapping):
        return 0
    raw = tracker.get(str(state.turn_sequence), 0)
    return raw if type(raw) is int and raw >= 0 else 0


def record_artifact_ability_activation(
    host: Any,
    seat: str,
    source_card: Any,
    *,
    is_mana_ability: bool = False,
) -> int:
    """Record that ``seat`` began activating an activated ability of an artifact this turn.

    Per Scryfall rulings for Tezzeret, Betrayer of Flesh:
    - Mana abilities DO count as the first activated ability of an artifact activated each turn.
    - Activations that happened before Tezzeret entered the battlefield still count.
    Returns the 1-based activation count for this turn (or 0 if ``source_card`` is not an artifact).
    """
    del is_mana_ability
    if not _is_artifact_permanent(host, source_card):
        return 0
    state = host.state
    player = state.players.get(seat)
    if player is None:
        raise SemanticNodeError(f"Unknown seat {seat!r} for artifact activation tracking")
    turn_key = str(state.turn_sequence)
    tracker = player.stats.get(ARTIFACT_ACTIVATIONS_TURN_STATS_KEY)
    if not isinstance(tracker, dict):
        tracker = {}
        player.stats[ARTIFACT_ACTIVATIONS_TURN_STATS_KEY] = tracker
    new_count = (tracker.get(turn_key, 0) if type(tracker.get(turn_key, 0)) is int else 0) + 1
    tracker[turn_key] = new_count
    return new_count


def tezzeret_artifact_activation_generic_discount(
    host: Any,
    seat: str,
    source_card: Any,
    *,
    is_mana_ability: bool = False,
    already_recorded: bool = False,
) -> int:
    """Return the total generic mana discount (2 per active Tezzeret) if this is ``seat``'s
    first activated ability of an artifact this turn; otherwise return 0.

    Fail-closed: requires ``source_card`` to be a non-phased-out artifact on the battlefield
    and requires each counting Tezzeret permanent to carry a current, trusted
    ``TEZZERET_DISCOUNT_HANDLER_ID`` program.
    """
    del is_mana_ability
    if not _is_artifact_permanent(host, source_card):
        return 0
    sources = active_tezzeret_discount_sources(host, seat)
    if not sources:
        return 0
    count = artifact_activations_this_turn(host.state, seat)
    is_first = (count == 1) if already_recorded else (count == 0)
    if not is_first:
        return 0
    return 2 * len(sources)


def apply_tezzeret_generic_reduction(
    mana_requirements: Mapping[str, int],
    discount: int,
) -> dict[str, int]:
    """Reduce ONLY the ``GENERIC`` component of ``mana_requirements`` by ``discount`` (floor 0)."""
    if type(discount) is not int or discount < 0:
        raise SemanticNodeError("Tezzeret generic discount must be a non-negative integer")
    result = dict(mana_requirements)
    generic = result.get("GENERIC", 0)
    if type(generic) is not int or generic < 0:
        raise SemanticNodeError("GENERIC mana requirement must be a non-negative integer")
    result["GENERIC"] = max(0, generic - discount)
    return result


# ---------------------------------------------------------------------------
# 2. Tezzeret, Betrayer of Flesh — -2: Animate target artifact (non-Vehicle 4/4)
# ---------------------------------------------------------------------------

def bind_tezzeret_animate_artifact(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    if raw_effect.get("p2_b2_29_version") != 1:
        raise ValueError("Tezzeret animate artifact effect requires p2_b2_29_version == 1")
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        return None
    target_ref = targets[0]
    if type(target_ref) is not str or not target_ref:
        raise ValueError("Tezzeret animate artifact target must be a card ref")
    card = _find_battlefield_card_by_ref(host, target_ref)
    if card is None or not _is_artifact_permanent(host, card):
        return None
    return {
        **dict(raw_effect),
        "target": card.ref,
        "_expected_logical_object_id": card.logical_object_id,
        "_is_vehicle": _is_vehicle_permanent(host, card),
        "_source_object_id": str(getattr(item, "source_object_id", "") or ""),
        "_stack_ref": str(getattr(item, "ref", "") or ""),
    }


@dataclass(frozen=True, slots=True)
class TezzeretAnimateArtifactIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    target_ref: str
    expected_logical_object_id: str
    is_vehicle: bool
    reason: str

    def __post_init__(self) -> None:
        for val in (
            self.actor,
            self.stack_ref,
            self.target_ref,
            self.expected_logical_object_id,
            self.reason,
        ):
            if type(val) is not str or not val:
                raise SemanticNodeError("Tezzeret animate artifact intent requires nonempty identities")
        if type(self.source_object_id) is not str:
            raise SemanticNodeError("Tezzeret animate artifact source_object_id must be a string")
        if type(self.is_vehicle) is not bool:
            raise SemanticNodeError("Tezzeret animate artifact is_vehicle must be a boolean")


@dataclass(frozen=True, slots=True)
class TezzeretAnimateArtifactHandler:
    operation: str = TEZZERET_ANIMATE_OP
    handler_id: str = TEZZERET_ANIMATE_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.animate_artifact"
    rule_references: tuple[str, ...] = ("606.2", "608.2b", "611.2a", "613.1d", "613.4b")
    capability_dependencies: tuple[str, ...] = TEZZERET_ANIMATE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Tezzeret animate artifact requires a resolving stack ability")
        actor = context.query.require_active_seat(context.actor)
        target_ref = effect.get("target")
        expected_logical = effect.get("_expected_logical_object_id")
        is_vehicle = effect.get("_is_vehicle")
        if type(target_ref) is not str or not target_ref:
            raise SemanticNodeError("Tezzeret animate artifact requires a bound target ref")
        if type(expected_logical) is not str or not expected_logical:
            raise SemanticNodeError("Tezzeret animate artifact requires expected logical_object_id")
        if type(is_vehicle) is not bool:
            raise SemanticNodeError("Tezzeret animate artifact requires resolved is_vehicle boolean")
        source_object_id = str(effect.get("_source_object_id") or context.source.source_object_id or "")
        intent = TezzeretAnimateArtifactIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            source_object_id=source_object_id,
            target_ref=target_ref,
            expected_logical_object_id=expected_logical,
            is_vehicle=is_vehicle,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_tezzeret_animate_artifact_intent(
    sink: Any,
    intent: TezzeretAnimateArtifactIntent,
) -> dict[str, Any] | None:
    """Make target artifact an artifact creature (and base P/T 4/4 if not a Vehicle).

    Uses ``ContinuousEffectDuration.ZONE_OBJECT`` so the effect persists across turns until
    the permanent leaves the battlefield. Does NOT emit a crew event.
    """
    from ..continuous_effect_state import commit_continuous_effect

    _require_current_resolving_item(sink, intent.stack_ref, intent.actor, "Tezzeret -2")
    target = _find_battlefield_card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or target.logical_object_id != intent.expected_logical_object_id
        or not _is_artifact_permanent(sink, target)
    ):
        return None

    # Re-check Vehicle status at resolution time per CR 608.2h / Scryfall rulings.
    is_vehicle_now = _is_vehicle_permanent(sink, target)
    ts = sink._next_zone_timestamp()
    identity = ContinuousObjectIdentity(target.object_id, target.logical_object_id)
    applies = ObjectQuerySpec(zones=("battlefield",))
    effect_stem = f"{TEZZERET_ANIMATE_EFFECT_PREFIX}{intent.stack_ref}:{target.logical_object_id}"
    source_id = intent.source_object_id or target.object_id

    layer4 = ContinuousEffect(
        effect_id=f"{effect_stem}:4",
        source_id=source_id,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=ts,
        operations=(
            ContinuousOperation("add_types", ("Artifact", "Creature"), field="card_types"),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=applies,
        locked_objects=(identity,),
    )
    commit_continuous_effect(sink.state, layer4)

    applied_pt = False
    if not is_vehicle_now:
        layer7b = ContinuousEffect(
            effect_id=f"{effect_stem}:7b",
            source_id=source_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7b",
            timestamp=ts,
            operations=(
                ContinuousOperation("set_power_toughness", (4, 4)),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=applies,
            locked_objects=(identity,),
        )
        commit_continuous_effect(sink.state, layer7b)
        applied_pt = True

    sink._log(
        intent.actor,
        "p2.b2.29.tezzeret_animate_artifact",
        (
            f"{target.printed_name} became an artifact creature"
            + (" (Vehicle: base P/T unchanged)." if is_vehicle_now else " with base power and toughness 4/4.")
        ),
        {
            "target": target.ref,
            "is_vehicle": is_vehicle_now,
            "set_base_pt": [4, 4] if applied_pt else None,
            "reason": intent.reason,
        },
        importance=2,
        changed_objects=[target.object_id],
        changed_players=[target.controller],
    )
    return {
        "target": target.ref,
        "is_vehicle": is_vehicle_now,
        "base_pt_set": applied_pt,
    }


# ---------------------------------------------------------------------------
# 3. Sorin, Lord of Innistrad — -6: Destroy up to 3 creatures/other planeswalkers,
#    return each card put into a graveyard this way under your control
# ---------------------------------------------------------------------------

def _is_legal_sorin_target(host: Any, card: Any, source_object_id: str) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    primary, _, _ = _card_type_parts(host, card)
    if "creature" in primary:
        return True
    if "planeswalker" in primary and card.object_id != source_object_id:
        return True
    return False


def bind_sorin_destroy_return(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    if raw_effect.get("p2_b2_29_version") != 1:
        raise ValueError("Sorin destroy-and-return effect requires p2_b2_29_version == 1")
    source_object_id = str(getattr(item, "source_object_id", "") or "")
    raw_targets = tuple(getattr(item, "targets", ()) or ())
    if len(raw_targets) > 3:
        raise ValueError("Sorin -6 accepts at most 3 targets")
    legal_entries: list[dict[str, str]] = []
    seen_refs: set[str] = set()
    for ref in raw_targets:
        if type(ref) is not str or not ref:
            raise ValueError("Sorin -6 targets must be permanent refs")
        if ref in seen_refs:
            continue
        seen_refs.add(ref)
        card = _find_battlefield_card_by_ref(host, ref)
        if card is not None and _is_legal_sorin_target(host, card, source_object_id):
            legal_entries.append({
                "ref": card.ref,
                "object_id": card.object_id,
                "logical_object_id": card.logical_object_id,
            })
    return {
        **dict(raw_effect),
        "targets": tuple(FrozenMap(entry) for entry in legal_entries),
        "_source_object_id": source_object_id,
        "_stack_ref": str(getattr(item, "ref", "") or ""),
    }


@dataclass(frozen=True, slots=True)
class SorinDestroyReturnIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    target_entries: tuple[tuple[str, str, str], ...]  # (ref, object_id, logical_object_id)
    reason: str

    def __post_init__(self) -> None:
        for val in (self.actor, self.stack_ref, self.reason):
            if type(val) is not str or not val:
                raise SemanticNodeError("Sorin destroy-and-return intent requires nonempty identities")
        if type(self.source_object_id) is not str:
            raise SemanticNodeError("Sorin destroy-and-return source_object_id must be a string")
        if len(self.target_entries) > 3:
            raise SemanticNodeError("Sorin destroy-and-return accepts at most 3 targets")


@dataclass(frozen=True, slots=True)
class SorinDestroyReturnHandler:
    operation: str = SORIN_ULTIMATE_OP
    handler_id: str = SORIN_ULTIMATE_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.destroy_and_return_under_control"
    rule_references: tuple[str, ...] = ("400.7", "606.2", "608.2b", "608.2c", "614.1a", "701.7")
    capability_dependencies: tuple[str, ...] = SORIN_ULTIMATE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Sorin -6 requires a resolving stack ability")
        actor = context.query.require_active_seat(context.actor)
        raw_entries = effect.get("targets", ()) or ()
        entries: list[tuple[str, str, str]] = []
        for entry in raw_entries:
            if not isinstance(entry, Mapping):
                raise SemanticNodeError("Sorin -6 target entry must be a mapping")
            ref = entry.get("ref")
            oid = entry.get("object_id")
            lid = entry.get("logical_object_id")
            if any(type(v) is not str or not v for v in (ref, oid, lid)):
                raise SemanticNodeError("Sorin -6 target entry requires ref, object_id, logical_object_id")
            entries.append((ref, oid, lid))
        intent = SorinDestroyReturnIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            source_object_id=str(effect.get("_source_object_id") or context.source.source_object_id or ""),
            target_entries=tuple(entries),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_sorin_destroy_return_intent(
    sink: Any,
    intent: SorinDestroyReturnIntent,
) -> dict[str, Any]:
    """Destroy still-legal targets; return each nontoken card put into a graveyard this way
    to the battlefield under ``intent.actor``'s control.
    """
    from ..destruction import destroy_permanent_refs
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    _require_current_resolving_item(sink, intent.stack_ref, intent.actor, "Sorin -6")
    if not intent.target_entries:
        return {"destroyed_refs": [], "returned_refs": []}

    live_refs: list[str] = []
    # Map target object_id -> (is_token, owner) before destruction
    pre_info: dict[str, tuple[bool, str]] = {}
    for ref, oid, expected_lid in intent.target_entries:
        card = sink.state.cards.get(oid)
        if (
            card is None
            or card.logical_object_id != expected_lid
            or not _is_legal_sorin_target(sink, card, intent.source_object_id)
        ):
            continue
        live_refs.append(card.ref)
        pre_info[card.object_id] = (bool(getattr(card, "is_token", False)), card.owner)

    if not live_refs:
        return {"destroyed_refs": [], "returned_refs": []}

    result = destroy_permanent_refs(
        sink,
        live_refs,
        actor=intent.actor,
        reason=intent.reason,
        record_graveyard_outcomes=True,
    )

    to_return: list[Any] = []
    for died_oid in result.died_object_ids:
        is_token, _owner = pre_info.get(died_oid, (True, ""))
        if is_token:
            # Scryfall ruling: tokens are not cards and cannot return to the battlefield.
            continue
        card = sink.state.cards.get(died_oid)
        if card is None or getattr(card, "object_kind", "card") != "card":
            continue
        # Only return cards that actually ended up in a graveyard (not exiled by replacement effects).
        if card.zone != "graveyard":
            continue
        to_return.append(card)

    returned_refs: list[str] = []
    if to_return:
        owner = ZoneTransitionOwner(sink)
        owner.move_cards_simultaneously(
            [(card.object_id, "battlefield") for card in to_return],
            reason=intent.reason,
            destination_controllers={card.object_id: intent.actor for card in to_return},
            transition_kinds={card.object_id: ZoneTransitionKind.ORDINARY for card in to_return},
        )
        returned_refs = [card.ref for card in to_return if card.zone == "battlefield"]

    sink._log(
        intent.actor,
        "p2.b2.29.sorin_destroy_return",
        f"Sorin -6 destroyed {len(result.destroyed_object_ids)} permanent(s) and returned {len(returned_refs)} card(s).",
        {
            "destroyed": list(result.destroyed_object_ids),
            "died": list(result.died_object_ids),
            "indestructible": list(result.indestructible_object_ids),
            "returned": returned_refs,
            "reason": intent.reason,
        },
        importance=3,
        changed_objects=[c.object_id for c in to_return],
        changed_players=[intent.actor],
    )
    return {
        "destroyed_object_ids": list(result.destroyed_object_ids),
        "died_object_ids": list(result.died_object_ids),
        "indestructible_object_ids": list(result.indestructible_object_ids),
        "returned_refs": returned_refs,
    }


# ---------------------------------------------------------------------------
# Stack binder & registries
# ---------------------------------------------------------------------------

def bind_p2_b2_29_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == TEZZERET_ANIMATE_OP:
        return bind_tezzeret_animate_artifact(host, item, raw_effect)
    if op == SORIN_ULTIMATE_OP:
        return bind_sorin_destroy_return(host, item, raw_effect)
    return None


P2_B2_29_HANDLERS: tuple[Any, ...] = (
    TezzeretAnimateArtifactHandler(),
    SorinDestroyReturnHandler(),
)

P2_B2_29_INTENT_TYPES = (
    TezzeretAnimateArtifactIntent,
    SorinDestroyReturnIntent,
)


def execute_p2_b2_29_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TezzeretAnimateArtifactIntent):
        return intent.actor, execute_tezzeret_animate_artifact_intent(sink, intent)
    if isinstance(intent, SorinDestroyReturnIntent):
        return intent.actor, execute_sorin_destroy_return_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_29 intent {type(intent).__name__}")


__all__ = [
    "ARTIFACT_ACTIVATIONS_TURN_STATS_KEY",
    "P2_B2_29_CAPABILITIES",
    "P2_B2_29_HANDLERS",
    "P2_B2_29_INTENT_TYPES",
    "P2_B2_29_OPS",
    "P2_B2_29_ORACLE_IDS",
    "SORIN_NAME",
    "SORIN_ORACLE_ID",
    "SORIN_ULTIMATE_CAPABILITY",
    "SORIN_ULTIMATE_HANDLER_ID",
    "SORIN_ULTIMATE_OP",
    "SORIN_ULTIMATE_RUNTIME_DEPS",
    "SORIN_ULTIMATE_TEMPLATE_ID",
    "TEZZERET_ANIMATE_CAPABILITY",
    "TEZZERET_ANIMATE_EFFECT_PREFIX",
    "TEZZERET_ANIMATE_HANDLER_ID",
    "TEZZERET_ANIMATE_OP",
    "TEZZERET_ANIMATE_RUNTIME_DEPS",
    "TEZZERET_ANIMATE_TEMPLATE_ID",
    "TEZZERET_DISCOUNT_CAPABILITY",
    "TEZZERET_DISCOUNT_EVENT",
    "TEZZERET_DISCOUNT_HANDLER_ID",
    "TEZZERET_DISCOUNT_OP",
    "TEZZERET_DISCOUNT_PROGRAM_KEY",
    "TEZZERET_DISCOUNT_RUNTIME_DEPS",
    "TEZZERET_DISCOUNT_TEMPLATE_ID",
    "TEZZERET_NAME",
    "TEZZERET_ORACLE_ID",
    "SorinDestroyReturnHandler",
    "SorinDestroyReturnIntent",
    "TezzeretAnimateArtifactHandler",
    "TezzeretAnimateArtifactIntent",
    "TezzeretArtifactDiscountHandler",
    "active_tezzeret_discount_sources",
    "apply_tezzeret_generic_reduction",
    "artifact_activations_this_turn",
    "bind_p2_b2_29_effect",
    "bind_sorin_destroy_return",
    "bind_tezzeret_animate_artifact",
    "ensure_tezzeret_discount_program",
    "execute_p2_b2_29_intent",
    "execute_sorin_destroy_return_intent",
    "execute_tezzeret_animate_artifact_intent",
    "record_artifact_ability_activation",
    "tezzeret_artifact_activation_generic_discount",
    "tezzeret_discount_descriptor",
]
