"""Stage B real runtime handlers, bindings, static hooks, and intents for ``p2-sb-30`` (``p2-b2-15``).

Cards covered:
1. Rassilon, the War President (``ebec9957-b777-42ae-a394-85c7ed84d00a``, WHO)
   - Node 0: At the beginning of your upkeep, you lose 2 life and exile the top card
     of your library. You may play that card for as long as it remains exiled.
     (Scryfall 2023-10-13: normal costs and normal timing rules apply.)
   - Node 1: Each noncreature spell you cast from exile has conspire.
     (CR 702.78a-b; granted via ``rassilon_conspire_specs``.)
2. Renegade Silent (``6b5565a2-be5c-46b1-99df-8094e77446cc``, WHO)
   - Node 0: At the beginning of your end step, goad up to one target creature you
     don't control and put a +1/+1 counter on this creature. This creature phases out.
     (CR 608.2b / 701.15 / 702.26; Scryfall 2023-10-13.)
3. Return the Past (``be2b3954-e4d7-438c-a549-252bd7f4a9bd``, WHO)
   - Node 0: During your turn, each instant and sorcery card in your graveyard has
     flashback. Its flashback cost is equal to its mana cost.
     (CR 702.34; Scryfall 2023-10-13.)
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
