"""Consolidated P2 Stage B runtime module: mana_casting_06_runtime.

Bundles: p2_b2_15_runtime, p2_b5_54_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_land_64c1fcf1 as _is_land
from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event


# === p2_b2_15_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

RASSILON_NAME = "Rassilon, the War President"
RASSILON_ORACLE_ID = "ebec9957-b777-42ae-a394-85c7ed84d00a"
RASSILON_UPKEEP_TEMPLATE_ID = "p2-b2-15-rassilon-upkeep-life-exile-play-v1"
RASSILON_UPKEEP_CAPABILITY = "trigger.upkeep.lose_life_exile_top_play_while_exiled"
RASSILON_UPKEEP_OP = "p2_b2_15_rassilon_upkeep"
RASSILON_UPKEEP_HANDLER_ID = "p2.b2_15.rassilon-upkeep.v1"
RASSILON_UPKEEP_RUNTIME_DEPS: tuple[str, ...] = ("trigger.placement.apnap",)

RASSILON_CONSPIRE_TEMPLATE_ID = "p2-b2-15-rassilon-exile-noncreature-conspire-v1"
RASSILON_CONSPIRE_CAPABILITY = "static.cast_from_exile.noncreature_spells_have_conspire"
RASSILON_CONSPIRE_RUNTIME_DEPS: tuple[str, ...] = ("casting.additional_cost.conspire_fixed_tap",)

RENEGADE_SILENT_NAME = "Renegade Silent"
RENEGADE_SILENT_ORACLE_ID = "6b5565a2-be5c-46b1-99df-8094e77446cc"
RENEGADE_SILENT_TEMPLATE_ID = "p2-b2-15-renegade-silent-end-step-goad-counter-phase-v1"
RENEGADE_SILENT_CAPABILITY = "trigger.end_step.goad_up_to_one_counter_phase_out"
RENEGADE_SILENT_END_STEP_OP = "p2_b2_15_renegade_silent_end_step"
RENEGADE_SILENT_APPLY_OP = "p2_b2_15_renegade_silent_apply"
RENEGADE_SILENT_CHOICE_HANDLER_ID = "choice.p2_b2_15.renegade-silent-end-step.v1"
RENEGADE_SILENT_APPLY_HANDLER_ID = "p2.b2_15.renegade-silent-apply.v1"
RENEGADE_SILENT_RUNTIME_DEPS: tuple[str, ...] = ("trigger.placement.apnap",)

RETURN_THE_PAST_NAME = "Return the Past"
RETURN_THE_PAST_ORACLE_ID = "be2b3954-e4d7-438c-a549-252bd7f4a9bd"
RETURN_THE_PAST_TEMPLATE_ID = "p2-b2-15-return-the-past-graveyard-flashback-v1"
RETURN_THE_PAST_CAPABILITY = "static.own_turn.graveyard_instants_sorceries_have_flashback"
RETURN_THE_PAST_PROGRAM_KEY = "p2_b2_15:return_the_past_flashback:v1"
RETURN_THE_PAST_RUNTIME_DEPS: tuple[str, ...] = ()

P2_B2_15_CAPABILITIES: tuple[str, ...] = (
    RASSILON_UPKEEP_CAPABILITY,
    RASSILON_CONSPIRE_CAPABILITY,
    RENEGADE_SILENT_CAPABILITY,
    RETURN_THE_PAST_CAPABILITY,
)

P2_B2_15_ORACLE_IDS: dict[str, str] = {
    RASSILON_NAME: RASSILON_ORACLE_ID,
    RENEGADE_SILENT_NAME: RENEGADE_SILENT_ORACLE_ID,
    RETURN_THE_PAST_NAME: RETURN_THE_PAST_ORACLE_ID,
}

_SAFE_INSTANCE_CHARS = re.compile(r"[^A-Za-z0-9_-]")


def _permanent_matches_oracle(host: Any, perm: Any, *, oracle_id: str, name: str) -> bool:
    """True when a live unphased battlefield permanent has the given card's abilities."""
    if perm is None or perm.zone != "battlefield" or perm.phased_out:
        return False
    if host is not None:
        record_fn = getattr(host, "card_record", None)
        if callable(record_fn):
            record = record_fn(perm)
            if record is not None and record.oracle_id == oracle_id:
                overrides = perm.annotations.get("copy_overrides")
                if isinstance(overrides, Mapping):
                    return str(overrides.get("name") or "") == name
                return True
        eff_fn = getattr(host, "_effective_card_data", None)
        if callable(eff_fn):
            eff = eff_fn(perm)
            if isinstance(eff, Mapping) and str(eff.get("name") or "") == name:
                return True
    if getattr(perm, "oracle_id", None) == oracle_id:
        overrides = perm.annotations.get("copy_overrides")
        if isinstance(overrides, Mapping):
            return str(overrides.get("name") or "") == name
        return True
    return str(getattr(perm, "printed_name", "") or "") == name


# ---------------------------------------------------------------------------
# 1a. Rassilon, the War President — Upkeep: lose 2 life, exile top, play while exiled
# ---------------------------------------------------------------------------


def bind_rassilon_upkeep(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Rassilon's upkeep trigger to its resolving stack item."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Rassilon upkeep trigger requires a resolving triggered ability")
    life_loss = raw_effect.get("life_loss", 2)
    count = raw_effect.get("count", 1)
    if type(life_loss) is not int or life_loss < 0:
        raise ValueError("Rassilon life_loss must be a non-negative integer")
    if type(count) is not int or count < 1:
        raise ValueError("Rassilon exile count must be a positive integer")
    return {
        "op": RASSILON_UPKEEP_OP,
        "p2_b2_15_version": 1,
        "life_loss": life_loss,
        "count": count,
        "_controller": item.controller,
    }


@dataclass(frozen=True, slots=True)
class RassilonUpkeepIntent:
    actor: str
    stack_ref: str
    life_loss: int
    count: int
    reason: str
    source_ref: str | None = None

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Rassilon upkeep intent requires nonempty identities")
        if type(self.life_loss) is not int or self.life_loss < 0:
            raise SemanticNodeError("Rassilon life_loss must be a non-negative integer")
        if type(self.count) is not int or self.count < 1:
            raise SemanticNodeError("Rassilon exile count must be a positive integer")


@dataclass(frozen=True, slots=True)
class RassilonUpkeepHandler:
    operation: str = RASSILON_UPKEEP_OP
    handler_id: str = RASSILON_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep"
    rule_references: tuple[str, ...] = ("119.3", "603.2", "701.13")
    capability_dependencies: tuple[str, ...] = RASSILON_UPKEEP_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rassilon upkeep requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        life_loss = effect.get("life_loss", 2)
        count = effect.get("count", 1)
        if type(life_loss) is not int or life_loss < 0:
            raise SemanticNodeError("Rassilon life_loss must be a non-negative integer")
        if type(count) is not int or count < 1:
            raise SemanticNodeError("Rassilon exile count must be a positive integer")
        intent = RassilonUpkeepIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            life_loss=life_loss,
            count=count,
            reason=context.default_reason,
            source_ref=context.source.card_ref,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_rassilon_upkeep_intent(sink: Any, intent: RassilonUpkeepIntent) -> dict[str, Any]:
    """Lose 2 life, exile the top card of library face-up, and grant play permission while exiled."""
    from ..impulse_access_model import ImpulseAccessDuration
    from .intents import LifeChangeIntent
    from .zone_move_intent import ZoneMoveIntent

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Rassilon upkeep requires its current resolving stack trigger")

    if intent.life_loss > 0:
        sink.apply_life_change_intent(
            LifeChangeIntent(
                actor=intent.actor,
                player=intent.actor,
                amount=-intent.life_loss,
                reason=intent.reason,
                source_ref=intent.source_ref,
            )
        )

    player_state = sink.state.players.get(intent.actor)
    if player_state is None or not player_state.in_game:
        return {"life_lost": intent.life_loss, "exiled_refs": ()}

    exiled_refs: list[str] = []
    for _ in range(intent.count):
        library = player_state.zones["library"]
        if not library:
            break
        top_oid = library[-1]
        top_card = sink.state.cards.get(top_oid)
        if top_card is None or top_card.zone != "library":
            break
        zone_intent = ZoneMoveIntent(
            actor=intent.actor,
            object_ref=top_card.ref,
            expected_zones=("library",),
            destination="exile",
            reason=intent.reason,
            optional_if_missing=True,
            expected_zone_change_counter=top_card.zone_change_counter,
        )
        sink.move_object_intent(zone_intent)
        moved = sink.state.cards.get(top_oid)
        if moved is not None and moved.zone == "exile" and not moved.face_down:
            moved.annotations["temporary_play_permission"] = {
                "player": intent.actor,
                "zone": "exile",
                "duration": ImpulseAccessDuration.UNTIL_USED.value,
                "not_before_turn_sequence": sink.state.turn_sequence,
                "linked_play_incarnation": moved.logical_object_id,
                "allow_land": True,
                "allow_spell": True,
                "without_mana_cost": False,
                "source_ref": intent.source_ref,
                "source_stack_ref": intent.stack_ref,
                "reason": intent.reason,
            }
            exiled_refs.append(moved.ref)

    return {"life_lost": intent.life_loss, "exiled_refs": tuple(exiled_refs)}


# ---------------------------------------------------------------------------
# 1b. Rassilon, the War President — Static: noncreature spells cast from exile have conspire
# ---------------------------------------------------------------------------


def rassilon_conspire_specs(
    host: Any,
    seat: str,
    card: Any,
    *,
    origin: str | None = None,
    cast_type_line: str | None = None,
) -> tuple[Any, ...]:
    """Return one ``FixedConspireSpec`` per active unphased Rassilon controlled by ``seat``
    when ``card`` is a noncreature spell being cast from exile."""
    from ..conspire_model import FixedConspireSpec

    effective_origin = origin if origin is not None else getattr(card, "zone", None)
    if effective_origin != "exile":
        return ()
    if seat not in host.state.players or not host.state.players[seat].in_game:
        return ()

    type_line = cast_type_line
    if not type_line:
        type_line = str(host._effective_card_data(card).get("type_line") or "")
    types, _, _ = host._type_parts(type_line)
    if "creature" in types:
        return ()
    # Non-spell lands cannot be cast and must not receive conspire.
    if "land" in types and not ({"instant", "sorcery", "artifact", "enchantment", "planeswalker", "battle"} & types):
        return ()

    battlefield = host.state.players[seat].zones["battlefield"]
    sources: list[Any] = []
    for oid in battlefield:
        perm = host.state.cards.get(oid)
        if _permanent_matches_oracle(host, perm, oracle_id=RASSILON_ORACLE_ID, name=RASSILON_NAME):
            sources.append(perm)
    if not sources:
        return ()

    sources.sort(key=lambda perm: (perm.ref, perm.logical_object_id))
    specs = []
    for perm in sources:
        safe_ref = _SAFE_INSTANCE_CHARS.sub("_", str(perm.ref))
        safe_id = _SAFE_INSTANCE_CHARS.sub("_", str(perm.logical_object_id))
        specs.append(FixedConspireSpec(instance_id=f"rassilon:conspire:{safe_ref}:{safe_id}"))
    return tuple(specs)


# ---------------------------------------------------------------------------
# 2. Renegade Silent — End step: goad up to one opponent creature, +1/+1 counter, phase out
# ---------------------------------------------------------------------------


def bind_renegade_silent_end_step(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Renegade Silent's end-step trigger with source continuity for counter + phase-out."""
    del raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Renegade Silent end-step trigger requires a resolving triggered ability")
    source_oid = item.source_object_id
    source_card = host.state.cards.get(source_oid) if source_oid else None
    source_logical = (
        item.context.get("source_logical_object_id")
        or (source_card.logical_object_id if source_card is not None else None)
    )
    source_ref = source_card.ref if source_card is not None else item.context.get("source_ref")
    return {
        "op": RENEGADE_SILENT_END_STEP_OP,
        "p2_b2_15_version": 1,
        "player": item.controller,
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "source_ref": source_ref,
    }


@dataclass(frozen=True, slots=True)
class RenegadeSilentEndStepIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    source_ref: str | None
    target_ref: str | None
    target_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Renegade Silent intent requires nonempty actor/stack/reason")
        if (self.target_ref is None) != (self.target_logical_object_id is None):
            raise SemanticNodeError("Renegade Silent target_ref and target_logical_object_id must both be set or None")
        if self.target_ref is not None and (type(self.target_ref) is not str or not self.target_ref):
            raise SemanticNodeError("Renegade Silent target_ref must be a nonempty string")
        if self.target_logical_object_id is not None and (
            type(self.target_logical_object_id) is not str or not self.target_logical_object_id
        ):
            raise SemanticNodeError("Renegade Silent target_logical_object_id must be a nonempty string")


@dataclass(frozen=True, slots=True)
class RenegadeSilentEndStepApplyHandler:
    operation: str = RENEGADE_SILENT_APPLY_OP
    handler_id: str = RENEGADE_SILENT_APPLY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.end_step"
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "608.2b", "701.15", "702.26")
    capability_dependencies: tuple[str, ...] = RENEGADE_SILENT_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Renegade Silent end step requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        target_ref = effect.get("target_ref")
        target_logical = effect.get("target_logical_object_id")
        if target_ref is not None and (type(target_ref) is not str or not target_ref):
            raise SemanticNodeError("Renegade Silent target_ref is malformed")
        if target_logical is not None and (type(target_logical) is not str or not target_logical):
            raise SemanticNodeError("Renegade Silent target_logical_object_id is malformed")
        intent = RenegadeSilentEndStepIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=effect.get("source_object_id"),
            source_logical_object_id=effect.get("source_logical_object_id"),
            source_ref=effect.get("source_ref"),
            target_ref=target_ref,
            target_logical_object_id=target_logical,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _is_legal_goad_target(sink: Any, card: Any, actor: str) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out or card.controller == actor:
        return False
    eff = sink._effective_card_data(card)
    types, _, _ = sink._type_parts(str(eff.get("type_line") or ""))
    if "creature" not in types:
        return False
    keywords = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def execute_renegade_silent_end_step_intent(
    sink: Any,
    intent: RenegadeSilentEndStepIntent,
) -> dict[str, Any]:
    """Resolve Renegade Silent's end-step trigger.

    CR 608.2b: If 1 target was chosen and it is illegal on resolution, the entire
    ability fizzles (no +1/+1 counter and no phase out). If 0 targets were chosen,
    there are no targets to become illegal so the counter and phase-out still occur.
    """
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..effect_runtime.state_and_permissions import _apply_goad
    from ..phasing import phase_out_permanent
    from .intents import PlaceCountersIntent

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Renegade Silent requires its current resolving stack trigger")

    goaded_ref: str | None = None
    if intent.target_ref is not None:
        target = next(
            (c for c in sink.state.cards.values() if c.ref == intent.target_ref),
            None,
        )
        if (
            target is None
            or target.logical_object_id != intent.target_logical_object_id
            or not _is_legal_goad_target(sink, target, intent.actor)
        ):
            return {"fizzled": True, "goaded": None, "counter_added": False, "phased_out": False}
        _apply_goad(
            sink,
            {"op": "goad", "card": target.ref},
            actor=intent.actor,
            operation="goad",
            reason=intent.reason,
        )
        goaded_ref = target.ref

    counter_added = False
    phased_out = False
    source_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        source_card is not None
        and source_card.zone == "battlefield"
        and not source_card.phased_out
        and source_card.logical_object_id == intent.source_logical_object_id
    ):
        sink.place_counters_intent(
            PlaceCountersIntent(
                actor=intent.actor,
                object_refs=(source_card.ref,),
                counter_name="+1/+1",
                amount=1,
                reason=intent.reason,
                source_ref=source_card.ref,
            )
        )
        counter_added = True
        if source_card.zone == "battlefield" and not source_card.phased_out:
            result = phase_out_permanent(
                sink,
                ContinuousObjectIdentity(source_card.object_id, source_card.logical_object_id),
                actor=intent.actor,
                reason=intent.reason,
            )
            phased_out = result is not None

    return {
        "fizzled": False,
        "goaded": goaded_ref,
        "counter_added": counter_added,
        "phased_out": phased_out,
    }


# ---------------------------------------------------------------------------
# 3. Return the Past — Static: during your turn, instants/sorceries in your graveyard have flashback
# ---------------------------------------------------------------------------


def _card_is_instant_or_sorcery(card: Any, host: Any = None) -> bool:
    if host is not None:
        eff_fn = getattr(host, "_effective_card_data", None)
        type_fn = getattr(host, "_type_parts", None)
        if callable(eff_fn) and callable(type_fn):
            types, _, _ = type_fn(str(eff_fn(card).get("type_line") or ""))
            return bool({"instant", "sorcery"} & types)
    from ..characteristic_evaluation import type_parts

    type_line = str(getattr(card, "printed_type_line", "") or "")
    if type_line:
        types, _, _ = type_parts(type_line)
        return bool({"instant", "sorcery"} & types)
    # Without a host or printed_type_line, defer to _flashback_price's authoritative check.
    return True


def return_the_past_flashback_grants(
    state: Any,
    seat: str,
    card: Any,
    *,
    host: Any = None,
) -> tuple[Any, ...]:
    """Return synthetic flashback grants from active unphased ``Return the Past`` permanents."""
    if state.active_player != seat:
        return ()
    player = state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    if card is None or card.zone != "graveyard" or card.owner != seat:
        return ()
    if not _card_is_instant_or_sorcery(card, host=host):
        return ()

    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..continuous_effect_state import ResolutionEffectSource
    from ..temporary_graveyard_escape import ResolvedGraveyardEscape

    grants: list[ResolvedGraveyardEscape] = []
    for oid in player.zones["battlefield"]:
        perm = state.cards.get(oid)
        if not _permanent_matches_oracle(
            host,
            perm,
            oracle_id=RETURN_THE_PAST_ORACLE_ID,
            name=RETURN_THE_PAST_NAME,
        ):
            continue
        source = ResolutionEffectSource(
            stack_ref=f"static:{perm.ref}",
            object_id=perm.object_id,
            logical_object_id=perm.logical_object_id,
            card_ref=perm.ref,
        )
        target = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        grants.append(
            ResolvedGraveyardEscape(
                source=source,
                target=target,
                program_key=RETURN_THE_PAST_PROGRAM_KEY,
                turn_sequence=state.turn_sequence,
            )
        )
    return tuple(grants)


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B2_15_HANDLERS = (
    RassilonUpkeepHandler(),
    RenegadeSilentEndStepApplyHandler(),
)

P2_B2_15_INTENT_TYPES = (
    RassilonUpkeepIntent,
    RenegadeSilentEndStepIntent,
)


def execute_p2_b2_15_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, RassilonUpkeepIntent):
        return intent.actor, execute_rassilon_upkeep_intent(sink, intent)
    if isinstance(intent, RenegadeSilentEndStepIntent):
        return intent.actor, execute_renegade_silent_end_step_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_15 intent {type(intent).__name__}")


# === p2_b5_54_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CRASHING_WAVE_ORACLE_ID = "c8d3936f-4c08-4ffe-83c9-7ed26fb8f9cd"
CRASHING_WAVE_NAME = "Crashing Wave"
CRASHING_WAVE_WATERBEND_CAPABILITY = "casting.additional_cost.waterbend_x"
CRASHING_WAVE_CAPABILITY = "spell.crashing_wave.tap_up_to_x_distribute_stun_counters"
CRASHING_WAVE_WATERBEND_TEMPLATE_ID = "p2-b5-54-crashing-wave-waterbend-v1"
CRASHING_WAVE_TEMPLATE_ID = "p2-b5-54-crashing-wave-v1"
CRASHING_WAVE_WATERBEND_OP = "p2_b5_54_crashing_wave_waterbend"
CRASHING_WAVE_OP = "p2_b5_54_crashing_wave"
CRASHING_WAVE_STUN_OP = "p2_b5_54_crashing_wave_stun"
CRASHING_WAVE_WATERBEND_HANDLER_ID = "choice.p2_b5_54.crashing_wave_waterbend.v1"
CRASHING_WAVE_HANDLER_ID = "choice.p2_b5_54.crashing_wave.v1"
CRASHING_WAVE_STUN_HANDLER_ID = "choice.p2_b5_54.crashing_wave_stun.v1"
CRASHING_WAVE_WATERBEND_EVENT = "p2.b5_54.crashing_wave.waterbend_paid"
CRASHING_WAVE_TAP_EVENT = "p2.b5_54.crashing_wave.creatures_tapped"
CRASHING_WAVE_STUN_EVENT = "p2.b5_54.crashing_wave.stun_distributed"
CRASHING_WAVE_STUN_TOTAL = 3
CRASHING_WAVE_STATS_KEY = "p2_b5_54_crashing_wave_waterbend"
STUN_COUNTER_NAME = "stun"

FATAL_FISSURE_ORACLE_ID = "202e45d6-8c7a-46db-85fb-634aa77b4097"
FATAL_FISSURE_NAME = "Fatal Fissure"
FATAL_FISSURE_CAPABILITY = "spell.fatal_fissure.delayed_trigger_dies_earthbend_4"
FATAL_FISSURE_TEMPLATE_ID = "p2-b5-54-fatal-fissure-v1"
FATAL_FISSURE_OP = "p2_b5_54_fatal_fissure"
FATAL_FISSURE_EARTHBEND_OP = "p2_b5_54_fatal_fissure_earthbend"
FATAL_FISSURE_HANDLER_ID = "choice.p2_b5_54.fatal_fissure.v1"
FATAL_FISSURE_EARTHBEND_HANDLER_ID = "choice.p2_b5_54.fatal_fissure_earthbend.v1"
FATAL_FISSURE_EVENT = "p2.b5_54.fatal_fissure.delayed_trigger_registered"
FATAL_FISSURE_EARTHBEND_EVENT = "p2.b5_54.fatal_fissure.earthbend_applied"
FATAL_FISSURE_EARTHBEND_RETURN_EVENT = "p2.b5_54.fatal_fissure.earthbent_land_returned"
FATAL_FISSURE_EARTHBEND_AMOUNT = 4
FATAL_FISSURE_DELAYED_STATS_KEY = "p2_b5_54_fatal_fissure_delayed_triggers"
FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY = "p2_b5_54_earthbend_return_riders"

P2_B5_54_ORACLE_IDS: dict[str, str] = {
    CRASHING_WAVE_NAME: CRASHING_WAVE_ORACLE_ID,
    FATAL_FISSURE_NAME: FATAL_FISSURE_ORACLE_ID,
}

P2_B5_54_OPS: frozenset[str] = frozenset(
    {
        CRASHING_WAVE_WATERBEND_OP,
        CRASHING_WAVE_OP,
        CRASHING_WAVE_STUN_OP,
        FATAL_FISSURE_OP,
        FATAL_FISSURE_EARTHBEND_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------















def _is_tapped(card: Any) -> bool:
    return bool(getattr(card, "tapped", False))








def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
        added = annotations.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            if any(str(t).lower() == "creature" for t in added):
                return True
    return False


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "artifact" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_artifact") is True:
        return True
    return False






def _player_stats_dict(host_or_query: Any, seat: str) -> dict[str, Any] | None:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    return stats


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_waterbend_helpers(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Sorted refs of untapped artifacts and creatures controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_tapped(card):
            continue
        if _is_artifact(host_or_query, card) or _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def crashing_wave_recorded_x(
    host_or_query: Any,
    actor: str,
    source_ref: str,
) -> int:
    """Read the waterbend {X} value recorded on PlayerState.stats."""
    if not source_ref:
        return 0
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        waterbend_map = stats.get(CRASHING_WAVE_STATS_KEY)
        if isinstance(waterbend_map, Mapping):
            entry = waterbend_map.get(source_ref)
            if isinstance(entry, Mapping):
                x_val = entry.get("x_value", 0)
                if isinstance(x_val, int) and not isinstance(x_val, bool):
                    return max(0, x_val)
            elif isinstance(entry, int) and not isinstance(entry, bool):
                return max(0, entry)
    return 0


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_tapped_opponent_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Sorted refs of tapped creatures on the battlefield controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == seat:
            continue
        if not _is_tapped(card):
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_controlled_lands(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Sorted refs of lands on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def trigger_fatal_fissure_if_died(
    host_or_query: Any,
    actor: str,
    died_identifier: str,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Check and mark matching Fatal Fissure delayed triggers for ``died_identifier``.

    Returns followup effect dicts for ``p2_b5_54_fatal_fissure_earthbend`` for each
    untriggered delayed trigger matching the dying creature during the same turn.
    """
    state = _resolve_state(host_or_query)
    current_turn = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    died_card = _card_by_object_id_or_ref(state, died_identifier)
    died_ref = str(getattr(died_card, "ref", "") or died_identifier)
    died_oid = str(getattr(died_card, "object_id", "") or died_identifier)

    stats = _player_stats_dict(state, actor)
    if stats is None:
        return []
    riders = stats.get(FATAL_FISSURE_DELAYED_STATS_KEY)
    if not isinstance(riders, list):
        return []

    followups: list[dict[str, Any]] = []
    for entry in riders:
        if not isinstance(entry, dict):
            continue
        if entry.get("triggered"):
            continue
        if int(entry.get("turn_sequence", -1)) != current_turn:
            continue
        entry_ref = str(entry.get("target_ref") or "")
        entry_oid = str(entry.get("target_object_id") or "")
        if died_ref in (entry_ref, entry_oid) or died_oid in (entry_ref, entry_oid):
            entry["triggered"] = True
            followups.append(
                {
                    "op": FATAL_FISSURE_EARTHBEND_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": str(entry.get("source_ref") or ""),
                    "earthbend_amount": int(
                        entry.get("earthbend_amount", FATAL_FISSURE_EARTHBEND_AMOUNT)
                    ),
                }
            )
    return followups


def return_earthbent_land_if_departed(
    sink: Any,
    actor: str,
    card_identifier: str,
) -> bool:
    """If an earthbent land with a rider died or was exiled, return it tapped."""
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(state, card_identifier)
    if card is None:
        return False
    zone = str(getattr(card, "zone", "") or "").lower()
    if zone not in ("graveyard", "exile"):
        return False

    stats = _player_stats_dict(state, actor)
    if stats is None:
        return False
    riders = stats.get(FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY)
    if not isinstance(riders, list):
        return False

    card_ref = str(getattr(card, "ref", "") or "")
    card_oid = str(getattr(card, "object_id", "") or "")
    matched: dict[str, Any] | None = None
    for entry in riders:
        if not isinstance(entry, dict) or entry.get("consumed"):
            continue
        if card_ref in (entry.get("land_ref"), entry.get("land_object_id")) or card_oid in (
            entry.get("land_ref"),
            entry.get("land_object_id"),
        ):
            matched = entry
            break
    if matched is None:
        return False

    matched["consumed"] = True
    owner = _card_owner(card) or actor
    moved = False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        zto = ZoneTransitionOwner(sink)
        zto.move_card(card_oid, "battlefield", controller=owner, tapped=True)
        moved = True
    except Exception:
        pass

    if not moved:
        players = getattr(state, "players", None) or {}
        for seat in dict.fromkeys((_card_controller(card), owner)):
            pstate = players.get(seat)
            if pstate is None:
                continue
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                src_list = zones.get(zone)
                if isinstance(src_list, list):
                    src_list[:] = [x for x in src_list if x not in (card_oid, card_ref)]
        dst_pstate = players.get(owner)
        if dst_pstate is not None:
            zones = getattr(dst_pstate, "zones", None)
            if isinstance(zones, dict):
                bf_list = zones.setdefault("battlefield", [])
                if isinstance(bf_list, list) and card_oid not in bf_list:
                    bf_list.append(card_oid)
        card.zone = "battlefield"
        card.controller = owner
        card.tapped = True

    _log_event(
        sink,
        actor,
        FATAL_FISSURE_EARTHBEND_RETURN_EVENT,
        f"{FATAL_FISSURE_NAME}: returned earthbent land {card_ref} to the battlefield tapped",
        {
            "source_ref": str(matched.get("source_ref") or ""),
            "land_ref": card_ref,
            "land_object_id": card_oid,
            "from_zone": zone,
            "owner": owner,
            "tapped": True,
        },
    )
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrashingWaveWaterbendIntent:
    actor: str
    source_ref: str
    x_value: int
    tapped_refs: tuple[str, ...]
    mana_paid: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CrashingWaveTapIntent:
    actor: str
    source_ref: str
    x_value: int
    target_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CrashingWaveStunIntent:
    actor: str
    source_ref: str
    distribution: tuple[tuple[str, int], ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FatalFissureIntent:
    actor: str
    source_ref: str
    target_ref: str
    earthbend_amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FatalFissureEarthbendIntent:
    actor: str
    source_ref: str
    land_ref: str
    amount: int
    turn_sequence: int


P2_B5_54_INTENT_TYPES = (
    CrashingWaveWaterbendIntent,
    CrashingWaveTapIntent,
    CrashingWaveStunIntent,
    FatalFissureIntent,
    FatalFissureEarthbendIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_54_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_54_OPS:
        return None
    if raw_effect.get("p2_b5_54_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_54_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == CRASHING_WAVE_WATERBEND_OP:
            for key in ("x_value", "tapped_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == CRASHING_WAVE_OP:
            for key in ("x_value", "target_refs", "stun_distribution", "stun_target_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == CRASHING_WAVE_STUN_OP:
            for key in ("stun_distribution", "target_refs", "target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == FATAL_FISSURE_OP:
            for key in ("target_ref", "earthbend_amount"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == FATAL_FISSURE_EARTHBEND_OP:
            for key in ("land_ref", "target_ref", "earthbend_amount"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_crashing_wave_waterbend(
    sink: Any,
    intent: CrashingWaveWaterbendIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    tapped: list[str] = []

    for ref in intent.tapped_refs:
        if len(tapped) >= intent.x_value:
            break
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card):
            continue
        if _card_controller(card) != actor or _is_tapped(card):
            continue
        if _is_artifact(sink, card) or _is_creature(sink, card):
            card.tapped = True
            tapped.append(str(getattr(card, "ref", ref)))

    mana_paid = max(0, intent.x_value - len(tapped))
    stats = _player_stats_dict(state, actor)
    if stats is not None and intent.source_ref:
        wb_map = stats.setdefault(CRASHING_WAVE_STATS_KEY, {})
        if isinstance(wb_map, dict):
            wb_map[intent.source_ref] = {
                "x_value": intent.x_value,
                "tapped_refs": list(tapped),
                "mana_paid": mana_paid,
                "turn_sequence": intent.turn_sequence,
            }

    details = {
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "tapped_refs": list(tapped),
        "mana_paid": mana_paid,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRASHING_WAVE_WATERBEND_EVENT,
        f"{CRASHING_WAVE_NAME}: waterbent {{{intent.x_value}}} (tapped {len(tapped)}, mana {mana_paid})",
        details,
    )
    return actor, details


def _execute_crashing_wave_tap(
    sink: Any,
    intent: CrashingWaveTapIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    tapped: list[str] = []

    seen: set[str] = set()
    for ref in intent.target_refs:
        if len(tapped) >= intent.x_value:
            break
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card):
            continue
        if not _is_creature(sink, card):
            continue
        cref = str(getattr(card, "ref", ref))
        if cref in seen:
            continue
        seen.add(cref)
        card.tapped = True
        tapped.append(cref)

    details = {
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "tapped_refs": list(tapped),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRASHING_WAVE_TAP_EVENT,
        f"{CRASHING_WAVE_NAME}: tapped {len(tapped)} creature(s) (X={intent.x_value})",
        details,
    )
    return actor, details


def _execute_crashing_wave_stun(
    sink: Any,
    intent: CrashingWaveStunIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    applied: dict[str, int] = {}

    for ref, count in intent.distribution:
        if count <= 0:
            continue
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == actor:
            continue
        if not _is_tapped(card) or not _is_creature(sink, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            counters[STUN_COUNTER_NAME] = int(counters.get(STUN_COUNTER_NAME, 0) or 0) + count
        else:
            card.counters = {STUN_COUNTER_NAME: count}
        cref = str(getattr(card, "ref", ref))
        applied[cref] = applied.get(cref, 0) + count

    total_placed = sum(applied.values())
    details = {
        "source_ref": intent.source_ref,
        "distribution": dict(applied),
        "total_stun_counters": total_placed,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRASHING_WAVE_STUN_EVENT,
        f"{CRASHING_WAVE_NAME}: placed {total_placed} stun counter(s)",
        details,
    )
    return actor, details


def _execute_fatal_fissure(
    sink: Any,
    intent: FatalFissureIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    registered = False
    target_ref = intent.target_ref
    target_oid = ""

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card) and _is_creature(sink, card):
            target_ref = str(getattr(card, "ref", target_ref))
            target_oid = str(getattr(card, "object_id", "") or "")
            stats = _player_stats_dict(state, actor)
            if stats is not None:
                riders = stats.setdefault(FATAL_FISSURE_DELAYED_STATS_KEY, [])
                if isinstance(riders, list):
                    riders.append(
                        {
                            "source_ref": intent.source_ref,
                            "target_ref": target_ref,
                            "target_object_id": target_oid,
                            "controller": actor,
                            "earthbend_amount": intent.earthbend_amount,
                            "turn_sequence": intent.turn_sequence,
                            "triggered": False,
                        }
                    )
                    registered = True

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_object_id": target_oid,
        "earthbend_amount": intent.earthbend_amount,
        "delayed_trigger_registered": registered,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{FATAL_FISSURE_NAME}: armed delayed earthbend {intent.earthbend_amount} trigger on {target_ref}"
        if registered
        else f"{FATAL_FISSURE_NAME}: target {target_ref} no longer legal"
    )
    _log_event(sink, actor, FATAL_FISSURE_EVENT, summary, details)
    return actor, details


def _execute_fatal_fissure_earthbend(
    sink: Any,
    intent: FatalFissureEarthbendIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    applied = False
    land_ref = intent.land_ref
    land_oid = ""

    if land_ref:
        card = _card_by_object_id_or_ref(state, land_ref)
        if (
            card is not None
            and _on_battlefield(card)
            and _card_controller(card) == actor
            and _is_land(sink, card)
        ):
            land_ref = str(getattr(card, "ref", land_ref))
            land_oid = str(getattr(card, "object_id", "") or "")

            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                card.annotations = ann
            ann["earthbent"] = True
            ann["is_creature"] = True
            ann["is_land"] = True
            ann["base_power"] = 0
            ann["base_toughness"] = 0
            added_types = ann.get("added_types")
            if isinstance(added_types, list):
                if "Creature" not in added_types:
                    added_types.append("Creature")
            else:
                ann["added_types"] = ["Creature"]
            kws = ann.get("keywords")
            if isinstance(kws, list):
                if "Haste" not in kws:
                    kws.append("Haste")
            else:
                ann["keywords"] = ["Haste"]

            counters = getattr(card, "counters", None)
            if isinstance(counters, dict):
                counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + intent.amount
            else:
                card.counters = {"+1/+1": intent.amount}

            stats = _player_stats_dict(state, actor)
            if stats is not None:
                riders = stats.setdefault(FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY, [])
                if isinstance(riders, list):
                    riders.append(
                        {
                            "source_ref": intent.source_ref,
                            "land_ref": land_ref,
                            "land_object_id": land_oid,
                            "controller": actor,
                            "consumed": False,
                            "turn_sequence": intent.turn_sequence,
                        }
                    )
            applied = True

    details = {
        "source_ref": intent.source_ref,
        "land_ref": land_ref,
        "land_object_id": land_oid,
        "amount": intent.amount if applied else 0,
        "applied": applied,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{FATAL_FISSURE_NAME}: earthbent {land_ref} with {intent.amount} +1/+1 counters"
        if applied
        else f"{FATAL_FISSURE_NAME}: land {land_ref} no longer legal for earthbend"
    )
    _log_event(sink, actor, FATAL_FISSURE_EARTHBEND_EVENT, summary, details)
    return actor, details


def execute_p2_b5_54_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CrashingWaveWaterbendIntent):
        return _execute_crashing_wave_waterbend(sink, intent)
    if isinstance(intent, CrashingWaveTapIntent):
        return _execute_crashing_wave_tap(sink, intent)
    if isinstance(intent, CrashingWaveStunIntent):
        return _execute_crashing_wave_stun(sink, intent)
    if isinstance(intent, FatalFissureIntent):
        return _execute_fatal_fissure(sink, intent)
    if isinstance(intent, FatalFissureEarthbendIntent):
        return _execute_fatal_fissure_earthbend(sink, intent)
    raise TypeError(f"Unsupported p2_b5_54 intent type: {type(intent).__name__}")


__all__ = [
    "P2_B2_15_CAPABILITIES",
    "P2_B2_15_HANDLERS",
    "P2_B2_15_INTENT_TYPES",
    "P2_B2_15_ORACLE_IDS",
    "RASSILON_CONSPIRE_CAPABILITY",
    "RASSILON_CONSPIRE_RUNTIME_DEPS",
    "RASSILON_CONSPIRE_TEMPLATE_ID",
    "RASSILON_NAME",
    "RASSILON_ORACLE_ID",
    "RASSILON_UPKEEP_CAPABILITY",
    "RASSILON_UPKEEP_HANDLER_ID",
    "RASSILON_UPKEEP_OP",
    "RASSILON_UPKEEP_RUNTIME_DEPS",
    "RASSILON_UPKEEP_TEMPLATE_ID",
    "RENEGADE_SILENT_APPLY_HANDLER_ID",
    "RENEGADE_SILENT_APPLY_OP",
    "RENEGADE_SILENT_CAPABILITY",
    "RENEGADE_SILENT_CHOICE_HANDLER_ID",
    "RENEGADE_SILENT_END_STEP_OP",
    "RENEGADE_SILENT_NAME",
    "RENEGADE_SILENT_ORACLE_ID",
    "RENEGADE_SILENT_RUNTIME_DEPS",
    "RENEGADE_SILENT_TEMPLATE_ID",
    "RETURN_THE_PAST_CAPABILITY",
    "RETURN_THE_PAST_NAME",
    "RETURN_THE_PAST_ORACLE_ID",
    "RETURN_THE_PAST_PROGRAM_KEY",
    "RETURN_THE_PAST_RUNTIME_DEPS",
    "RETURN_THE_PAST_TEMPLATE_ID",
    "RassilonUpkeepHandler",
    "RassilonUpkeepIntent",
    "RenegadeSilentEndStepApplyHandler",
    "RenegadeSilentEndStepIntent",
    "bind_rassilon_upkeep",
    "bind_renegade_silent_end_step",
    "execute_p2_b2_15_intent",
    "execute_rassilon_upkeep_intent",
    "execute_renegade_silent_end_step_intent",
    "rassilon_conspire_specs",
    "return_the_past_flashback_grants",
]
