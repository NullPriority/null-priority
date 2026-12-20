"""Stage B live CommanderEngine runtimes, bindings, and intents for ``p2-sb-49`` (``p2-b2-34``).

Cards covered (2, ``life.change``):
1. Ramirez DePietro, Pillager (``a3b8690e-ac47-444f-924e-ab2a12a85431``)
   - Node 0 (ETB): "When Ramirez DePietro enters, you lose 2 life and create two
     Treasure tokens." (Already exact & lowerable via ``bound-effect-program-v1``.)
   - Node 1 (triggered): "Whenever one or more Pirates you control deal combat
     damage to a player, exile the top card of that player's library. You may cast
     that card for as long as it remains exiled."
     - WotC ruling 2022-09-09 (#51979): You may NOT play lands exiled with this ability.
     - WotC ruling 2022-09-09 (#51980): Pay all costs and follow normal timing rules
       (no mana-color laundering).
     - CR 603.2c / 510.2: triggers once per damaged player per combat damage batch.
2. Exterminate! (``90b540ab-b05a-4d29-b896-7ff5da0b101d``)
   - Node 0 (keyword): "Replicate—Tap an untapped Dalek you control. (When you cast
     this spell, copy it for each time you paid its replicate cost. You may choose
     new targets for the copies.)"
     - CR 702.56a-b / 707.10 / 115.7d: nonmana additional cost (summoning sickness
       does NOT prevent tapping a Dalek to pay Replicate, CR 302.6).
   - Node 1 (spell): "Destroy target creature. Its controller loses 3 life."
     (Already exact & lowerable via ``bound-effect-program-v1``.)
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

RAMIREZ_NAME = "Ramirez DePietro, Pillager"
RAMIREZ_ORACLE_ID = "a3b8690e-ac47-444f-924e-ab2a12a85431"
RAMIREZ_TEMPLATE_ID = "p2-b2-34-ramirez-pirate-combat-damage-exile-cast-v1"
RAMIREZ_CAPABILITY = "trigger.combat_damage.ramirez_pirates_exile_cast_while_exiled"
RAMIREZ_EXILE_OP = "p2_b2_34_ramirez_pirate_exile_cast"
RAMIREZ_EXILE_HANDLER_ID = "p2.b2_34.ramirez_pirate_exile_cast.v1"
RAMIREZ_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.impulse_access.combat_damage_recipient_cast",
)

EXTERMINATE_NAME = "Exterminate!"
EXTERMINATE_ORACLE_ID = "90b540ab-b05a-4d29-b896-7ff5da0b101d"
EXTERMINATE_TEMPLATE_ID = "p2-b2-34-exterminate-replicate-tap-dalek-v1"
EXTERMINATE_CAPABILITY = "casting.additional_cost.replicate_tap_untapped_dalek"
EXTERMINATE_REPLICATE_OP = "p2_b2_34_exterminate_replicate_trigger"
EXTERMINATE_REPLICATE_HANDLER_ID = "p2.b2_34.exterminate_replicate_trigger.v1"
EXTERMINATE_RETARGET_CHOICE_HANDLER_ID = "choice.p2_b2_34.exterminate_retarget.v1"
EXTERMINATE_REPLICATE_SEMANTIC_KEY = "p2_b2_34:exterminate_replicate:v1"
EXTERMINATE_REPLICATE_FIELD = "p2_b2_34_exterminate_replicate"
EXTERMINATE_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "permanent.destroy.effect",
    "life.change.effect",
)

P2_B2_34_CAPABILITIES: tuple[str, ...] = (
    RAMIREZ_CAPABILITY,
    EXTERMINATE_CAPABILITY,
)

P2_B2_34_ORACLE_IDS: dict[str, str] = {
    RAMIREZ_NAME: RAMIREZ_ORACLE_ID,
    EXTERMINATE_NAME: EXTERMINATE_ORACLE_ID,
}

P2_B2_34_OPS: frozenset[str] = frozenset({
    RAMIREZ_EXILE_OP,
    EXTERMINATE_REPLICATE_OP,
})


# ---------------------------------------------------------------------------
# 1. Ramirez DePietro, Pillager — combat damage to player -> exile & cast
# ---------------------------------------------------------------------------


def _effective_subtypes(host: Any, card: Any) -> frozenset[str]:
    effective = getattr(host, "_effective_card_data", None)
    data = effective(card) if callable(effective) else {}
    type_line = str((data or {}).get("type_line") or "")
    _, subtypes, _ = type_parts(type_line)
    normalized = {str(s).casefold() for s in subtypes}
    if "changeling" in {str(k).casefold() for k in ((data or {}).get("keywords") or ())}:
        normalized.add("pirate")
        normalized.add("dalek")
    return frozenset(normalized)


def _is_legal_creature_target(host: Any, actor: str, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    effective = getattr(host, "_effective_card_data", None)
    data = effective(card) if callable(effective) else {}
    types, _, _ = type_parts(str((data or {}).get("type_line") or ""))
    if "creature" not in {str(t).casefold() for t in types}:
        return False
    keywords = {str(k).casefold() for k in ((data or {}).get("keywords") or ())}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def legal_exterminate_creature_targets(host: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of legal battlefield creature targets for ``actor``."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if _is_legal_creature_target(host, actor, card):
            refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def bind_ramirez_pirate_exile_cast(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Ramirez's combat-damage trigger effect to the damaged player."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Ramirez trigger requires a resolving triggered ability")
    damaged_player = item.context.get("damaged_player") or item.context.get("target")
    if type(damaged_player) is not str or not damaged_player:
        raise ValueError("Ramirez trigger requires a damaged_player seat string")
    return {
        "op": RAMIREZ_EXILE_OP,
        "p2_b2_34_version": 1,
        "damaged_player": damaged_player,
        "_controller": item.controller,
    }


@dataclass(frozen=True, slots=True)
class RamirezPirateExileCastIntent:
    actor: str
    stack_ref: str
    damaged_player: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.damaged_player, self.reason)):
            raise SemanticNodeError(
                "Ramirez exile-cast intent requires nonempty actor, stack_ref, damaged_player, and reason"
            )


@dataclass(frozen=True, slots=True)
class RamirezPirateExileCastHandler:
    operation: str = RAMIREZ_EXILE_OP
    handler_id: str = RAMIREZ_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.impulse_access"
    rule_references: tuple[str, ...] = ("406.3", "510.2", "603.2c", "608.2c")
    capability_dependencies: tuple[str, ...] = RAMIREZ_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Ramirez exile-cast requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        damaged_player = effect.get("damaged_player")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticNodeError("Ramirez exile-cast requires damaged_player")
        intent = RamirezPirateExileCastIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            damaged_player=damaged_player,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_ramirez_pirate_exile_cast_intent(
    sink: Any,
    intent: RamirezPirateExileCastIntent,
) -> dict[str, Any]:
    """Exile the top card of ``damaged_player``'s library face-up with cast-only permission while exiled."""
    from ..impulse_access_model import ImpulseAccessDuration
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Ramirez exile-cast requires its current resolving stack trigger")

    damaged = sink.state.players.get(intent.damaged_player)
    if damaged is None or not damaged.in_game:
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}

    library = damaged.zones.get("library")
    if not library:
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}

    top_oid = library[-1]
    moved = ZoneTransitionOwner(sink).move_cards_simultaneously(
        [(top_oid, "exile")],
        reason=intent.reason,
        log=False,
    )
    if not moved:
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}
    card = moved[0]
    if card.zone != "exile":
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}

    if not card.face_down and card.is_card_object:
        card.annotations["temporary_play_permission"] = {
            "player": intent.actor,
            "zone": "exile",
            "duration": ImpulseAccessDuration.UNTIL_USED.value,
            "not_before_turn_sequence": sink.state.turn_sequence,
            "linked_play_incarnation": card.logical_object_id,
            "allow_land": False,  # WotC ruling 2022-09-09 (#51979): cannot play lands.
            "allow_spell": True,
            "without_mana_cost": False,  # WotC ruling 2022-09-09 (#51980): pay all costs & normal timing.
            "source": RAMIREZ_CAPABILITY,
        }
        sink._log(
            intent.actor,
            "library.impulse_access",
            f"{intent.actor} exiled {card.ref} from {intent.damaged_player}'s library and may cast it as long as it remains exiled.",
            {
                "player": intent.actor,
                "damaged_player": intent.damaged_player,
                "object": card.ref,
                "allow_land": False,
                "allow_spell": True,
                "without_mana_cost": False,
                "duration": ImpulseAccessDuration.UNTIL_USED.value,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[card.object_id],
            changed_players=list(dict.fromkeys([intent.actor, intent.damaged_player])),
        )
    return {
        "damaged_player": intent.damaged_player,
        "exiled_ref": card.ref if not card.face_down else None,
        "exiled_object_id": card.object_id,
        "allow_land": False,
        "allow_spell": True,
    }


def ramirez_can_cast_exiled(
    host: Any,
    card: Any,
    seat: str,
    *,
    is_land_card: bool = False,
) -> bool:
    """Return True iff ``seat`` currently holds Ramirez's valid exile-cast permission for ``card``."""
    from ..impulse_access import temporary_play_permission_is_current

    if card is None or card.zone != "exile" or getattr(card, "face_down", False):
        return False
    perm = (card.annotations or {}).get("temporary_play_permission")
    if not isinstance(perm, Mapping):
        return False
    if perm.get("source") != RAMIREZ_CAPABILITY:
        return False
    if perm.get("player") != seat:
        return False
    if perm.get("allow_land") is not False or perm.get("allow_spell") is not True:
        return False
    if perm.get("without_mana_cost") is not False:
        return False
    if is_land_card:
        return False
    owner_state = host.state.players.get(card.owner)
    if owner_state is None or not owner_state.in_game:
        return False
    return bool(temporary_play_permission_is_current(host.state, seat, card, perm))


def collect_ramirez_combat_damage_triggers(host: Any, events: Sequence[Any]) -> tuple[Any, ...]:
    """Emit one trigger per damaged player per combat-damage batch for each live Ramirez source.

    Enforces CR 603.2c ("one or more Pirates you control deal combat damage to a player"):
    - Only combat damage (``combat=True``) that was actually dealt (``was_dealt=True``, ``dealt_amount > 0``).
    - Only damage to players (``target_kind == "player"``) — includes any active player (not just opponents).
    - Only sources with subtype ``Pirate`` (case-insensitive).
    - Deduplicated per ``(controller, damaged_player)`` within one damage batch.
    """
    from ..model import StackItem

    if not events:
        return ()

    damaged_by_controller: dict[str, list[str]] = {}
    for ev in events:
        if not getattr(ev, "was_dealt", False) or getattr(ev, "dealt_amount", 0) <= 0:
            continue
        if not getattr(ev, "combat", False):
            continue
        if getattr(ev, "target_kind", None) != "player":
            continue
        target = getattr(ev, "target", None)
        ctrl = getattr(ev, "source_controller", None)
        if not isinstance(target, str) or target not in host.active_seats:
            continue
        if not isinstance(ctrl, str) or ctrl not in host.active_seats:
            continue
        subtypes = {str(s).casefold() for s in (getattr(ev, "source_subtypes", ()) or ())}
        if "pirate" not in subtypes:
            continue
        bucket = damaged_by_controller.setdefault(ctrl, [])
        if target not in bucket:
            bucket.append(target)

    if not damaged_by_controller:
        return ()

    items: list[StackItem] = []
    sources = sorted(
        host.state.cards.values(),
        key=lambda c: (str(c.ref), str(c.object_id)),
    )
    for source in sources:
        if source.zone != "battlefield" or getattr(source, "phased_out", False):
            continue
        if getattr(source, "face_down", False):
            continue
        ctrl = source.controller
        damaged_players = damaged_by_controller.get(ctrl)
        if not damaged_players:
            continue
        for program in host.semantics.programs_for_oracle(source.oracle_id):
            if program.active_zone != "battlefield" or program.event != "damage.dealt":
                continue
            if not any(
                isinstance(eff, Mapping) and eff.get("op") == RAMIREZ_EXILE_OP
                for eff in (program.effects or ())
            ):
                continue
            if not host.semantic_program_is_current_trusted(program):
                continue
            source_name = str(
                host._effective_card_data(source).get("name") or source.printed_name or source.ref
            )
            for target_player in damaged_players:
                ref = host._next_ref("S")
                items.append(
                    StackItem(
                        stack_id=host._stable_runtime_id("stack", ref),
                        ref=ref,
                        kind="triggered_ability",
                        controller=ctrl,
                        label=f"{source_name} — exile top card of {target_player}'s library",
                        visibility=list(host.seats),
                        source_object_id=source.object_id,
                        semantic_key=program.key,
                        context={
                            "event": "damage.dealt",
                            "combat": True,
                            "target": target_player,
                            "damaged_player": target_player,
                            "source": source.ref,
                            "source_object_id": source.object_id,
                            "source_logical_object_id": source.logical_object_id,
                        },
                    )
                )
    return tuple(items)


# ---------------------------------------------------------------------------
# 2. Exterminate! — Replicate: Tap an untapped Dalek you control
# ---------------------------------------------------------------------------


def eligible_exterminate_daleks(host: Any, seat: str) -> tuple[Any, ...]:
    """Return sorted untapped, unphased battlefield Daleks controlled by ``seat``.

    CR 302.6: summoning sickness does NOT prevent tapping a creature to pay
    Replicate's nonmana additional cost.
    """
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    eligible: list[Any] = []
    for obj_id in player.zones.get("battlefield", ()):
        card = host.state.cards.get(obj_id)
        if card is None or card.zone != "battlefield":
            continue
        if card.controller != seat:
            continue
        if getattr(card, "phased_out", False) or getattr(card, "face_down", False):
            continue
        if getattr(card, "tapped", False):
            continue
        if "dalek" not in _effective_subtypes(host, card):
            continue
        eligible.append(card)
    eligible.sort(key=lambda c: (str(c.ref), str(c.object_id)))
    return tuple(eligible)


def pay_exterminate_replicate_cost(
    host: Any,
    seat: str,
    dalek_refs: Sequence[str],
) -> dict[str, Any]:
    """Validate and pay Exterminate!'s Replicate cost by tapping distinct untapped Daleks.

    Returns an immutable payment fact mapping recording count and tapped identities.
    Raises ``SemanticNodeError`` if any ref is duplicated, missing, tapped, phased out,
    controlled by another player, or not a Dalek.
    """
    if not isinstance(dalek_refs, (list, tuple)):
        raise SemanticNodeError("Exterminate! replicate dalek_refs must be a sequence")
    seen_refs: set[str] = set()
    eligible_by_ref = {c.ref: c for c in eligible_exterminate_daleks(host, seat)}
    chosen: list[Any] = []
    for ref in dalek_refs:
        if type(ref) is not str or not ref:
            raise SemanticNodeError("Exterminate! replicate Dalek ref must be a nonempty string")
        if ref in seen_refs:
            raise SemanticNodeError(f"Duplicate Dalek ref {ref!r} in Exterminate! replicate payment")
        seen_refs.add(ref)
        card = eligible_by_ref.get(ref)
        if card is None:
            raise SemanticNodeError(f"{ref!r} is not an eligible untapped Dalek controlled by {seat}")
        chosen.append(card)

    tapped_oids: list[str] = []
    tapped_refs: list[str] = []
    tapped_logical_ids: list[str] = []
    for card in chosen:
        card.tapped = True
        tapped_oids.append(card.object_id)
        tapped_refs.append(card.ref)
        tapped_logical_ids.append(card.logical_object_id)
        host._log(
            seat,
            "permanent.tap",
            f"{card.ref} tapped to pay Exterminate! replicate cost.",
            {
                "object": card.ref,
                "player": seat,
                "reason": "replicate_cost",
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "schema_version": 1,
        "kind": "tap_untapped_dalek",
        "count": len(chosen),
        "tapped_object_ids": tuple(tapped_oids),
        "tapped_refs": tuple(tapped_refs),
        "tapped_logical_ids": tuple(tapped_logical_ids),
    }


def validate_exterminate_replicate_fact(fact: Any) -> dict[str, Any]:
    """Validate an Exterminate! replicate payment fact mapping."""
    if not isinstance(fact, Mapping):
        raise ValueError("Exterminate! replicate fact must be a mapping")
    if fact.get("schema_version") != 1 or fact.get("kind") != "tap_untapped_dalek":
        raise ValueError("Exterminate! replicate fact schema or kind mismatch")
    count = fact.get("count")
    if type(count) is not int or count < 0:
        raise ValueError("Exterminate! replicate count must be a non-negative integer")
    tapped_oids = tuple(fact.get("tapped_object_ids") or ())
    tapped_refs = tuple(fact.get("tapped_refs") or ())
    tapped_logical_ids = tuple(fact.get("tapped_logical_ids") or ())
    if (
        len(tapped_oids) != count
        or len(tapped_refs) != count
        or len(tapped_logical_ids) != count
        or len(set(tapped_oids)) != count
    ):
        raise ValueError("Exterminate! replicate tapped identities do not match count")
    return {
        "schema_version": 1,
        "kind": "tap_untapped_dalek",
        "count": count,
        "tapped_object_ids": tapped_oids,
        "tapped_refs": tapped_refs,
        "tapped_logical_ids": tapped_logical_ids,
    }


def exterminate_replicate_trigger_items(
    host: Any,
    *,
    spell: Any,
    card: Any,
    program: Any,
    replicate_fact: Mapping[str, Any],
) -> tuple[Any, ...]:
    """Build the single Replicate cast trigger for Exterminate! when ``count >= 1``.

    The trigger carries an immutable snapshot copy template (CR 707.10) so it still
    creates all ``count`` copies even if the original spell is countered or leaves
    the stack before the trigger resolves.
    """
    from ..model import StackItem
    from ..storm import spell_copy_template

    fact = validate_exterminate_replicate_fact(replicate_fact)
    count = fact["count"]
    if count == 0:
        return ()
    template = spell_copy_template(host, spell, program)
    template["original_card_oracle_id"] = card.oracle_id
    template["original_card_printed_name"] = card.printed_name
    ref = host._next_ref("S")
    item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=spell.controller,
        label=f"{spell.label} — Replicate",
        source_object_id=card.object_id,
        semantic_key=EXTERMINATE_REPLICATE_SEMANTIC_KEY,
        visibility=list(host.seats),
        context={
            "event": "spell.cast",
            "copy_count": count,
            "copy_template": template,
            EXTERMINATE_REPLICATE_FIELD: fact,
            "exterminate_retarget": True,
        },
    )
    return (item,)


def bind_exterminate_replicate_trigger(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Exterminate!'s replicate trigger effect with its locked copy count and template."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Exterminate! replicate requires a resolving triggered ability")
    fact = validate_exterminate_replicate_fact(item.context.get(EXTERMINATE_REPLICATE_FIELD))
    count = fact["count"]
    template = item.context.get("copy_template")
    if count < 1 or not isinstance(template, Mapping):
        raise ValueError("Exterminate! replicate trigger lost its copy template")
    return {
        "op": EXTERMINATE_REPLICATE_OP,
        "p2_b2_34_version": 1,
        "player": item.controller,
        "copy_count": count,
        "original_targets": list(template.get("targets") or ()),
        "subtype": str(raw_effect.get("subtype") or "dalek"),
    }


@dataclass(frozen=True, slots=True)
class ExterminateReplicateCopiesIntent:
    actor: str
    stack_ref: str
    copy_count: int
    chosen_targets: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "Exterminate! replicate intent requires nonempty actor, stack_ref, and reason"
            )
        if type(self.copy_count) is not int or self.copy_count < 1:
            raise SemanticNodeError("Exterminate! replicate copy_count must be a positive integer")
        if len(self.chosen_targets) != self.copy_count:
            raise SemanticNodeError("Exterminate! chosen_targets length must equal copy_count")
        for ref in self.chosen_targets:
            if type(ref) is not str or not ref:
                raise SemanticNodeError("Exterminate! copy target ref must be a nonempty string")


@dataclass(frozen=True, slots=True)
class ExterminateReplicateTriggerHandler:
    operation: str = EXTERMINATE_REPLICATE_OP
    handler_id: str = EXTERMINATE_REPLICATE_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    rule_references: tuple[str, ...] = ("115.7d", "702.56a", "702.56b", "707.10")
    capability_dependencies: tuple[str, ...] = EXTERMINATE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Exterminate! replicate requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        copy_count = effect.get("copy_count")
        chosen_targets = effect.get("chosen_targets")
        if type(copy_count) is not int or copy_count < 1:
            raise SemanticNodeError("Exterminate! replicate requires positive copy_count")
        if not isinstance(chosen_targets, (list, tuple)) or len(chosen_targets) != copy_count:
            raise SemanticNodeError("Exterminate! replicate requires chosen_targets matching copy_count")
        intent = ExterminateReplicateCopiesIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            copy_count=copy_count,
            chosen_targets=tuple(str(t) for t in chosen_targets),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_exterminate_replicate_copies_intent(
    sink: Any,
    intent: ExterminateReplicateCopiesIntent,
) -> tuple[str, ...]:
    """Create ``intent.copy_count`` spell copies of Exterminate! on the stack with chosen targets."""
    from ..model import CardInstance, IdentitySnapshot, StackItem

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Exterminate! replicate requires its current resolving stack trigger")

    template = item.context.get("copy_template")
    if not isinstance(template, Mapping):
        raise SemanticNodeError("Exterminate! replicate trigger lost its copy_template")

    fact = validate_exterminate_replicate_fact(item.context.get(EXTERMINATE_REPLICATE_FIELD))
    if fact["count"] != intent.copy_count:
        raise SemanticNodeError("Exterminate! replicate copy_count does not match payment fact")

    orig_targets = list(template.get("targets") or ())
    legal_refs = set(legal_exterminate_creature_targets(sink, intent.actor))
    for t_ref in intent.chosen_targets:
        if t_ref not in legal_refs and t_ref not in orig_targets:
            raise SemanticNodeError(f"Illegal target {t_ref!r} for Exterminate! replicate copy")

    orig_card = sink.state.cards.get(template.get("card_object_id"))
    oracle_id = (
        str(template.get("original_card_oracle_id") or "")
        or (orig_card.oracle_id if orig_card is not None else EXTERMINATE_ORACLE_ID)
    )
    printed_name = (
        str(template.get("original_card_printed_name") or "")
        or (orig_card.printed_name if orig_card is not None else EXTERMINATE_NAME)
    )
    rec = sink.card_db.lookup(printed_name) if getattr(sink, "card_db", None) is not None else None

    created_stack_refs: list[str] = []
    # Append copies above the resolving trigger; caller pops resolving trigger afterwards.
    for idx, target_ref in enumerate(intent.chosen_targets, 1):
        copy_card_ref = sink._next_ref("C")
        copy_oid = sink._stable_runtime_id("card", copy_card_ref)
        copy_card = CardInstance(
            object_id=copy_oid,
            ref=copy_card_ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            owner=intent.actor,
            controller=intent.actor,
            zone="stack",
            is_token=False,
            object_kind="spell_copy",
            initial_identity=IdentitySnapshot.capture(rec) if rec is not None else (
                orig_card.initial_identity if orig_card is not None else None
            ),
            zone_timestamp=sink._next_zone_timestamp(),
            known_to=list(sink.seats),
            revealed_to=list(sink.seats),
        )
        sink.state.cards[copy_oid] = copy_card

        target_obj = sink._resolve_object(intent.actor, target_ref, zones={"battlefield"})
        target_snapshots: dict[str, Any] = {}
        if target_obj is not None:
            snapshot_fn = getattr(sink, "_target_snapshot", None)
            if callable(snapshot_fn):
                target_snapshots[target_ref] = snapshot_fn(target_ref)
            else:
                target_snapshots[target_ref] = {
                    "ref": target_obj.ref,
                    "object_id": target_obj.object_id,
                    "logical_object_id": target_obj.logical_object_id,
                    "zone_change_counter": target_obj.zone_change_counter,
                    "zone": target_obj.zone,
                    "controller": target_obj.controller,
                }
        elif isinstance(template.get("target_snapshots"), Mapping):
            target_snapshots = copy.deepcopy(dict(template["target_snapshots"]))

        stack_ref = sink._next_ref("S")
        copy_item = StackItem(
            stack_id=sink._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell_copy",
            controller=intent.actor,
            label=f"{template.get('label') or printed_name} (copy {idx})",
            card_object_id=copy_oid,
            semantic_key=template.get("semantic_key"),
            targets=[target_ref],
            modes=copy.deepcopy(list(template.get("modes") or ())),
            x_value=template.get("x_value"),
            default_destination=template.get("default_destination"),
            visibility=list(sink.seats),
            context={
                "source_spell_ref": template.get("source_spell_ref"),
                "target_groups": {"target_0": [target_ref]},
                "target_snapshots": target_snapshots,
                "targets_revalidated": False,
                "replicate_copy_index": idx,
            },
        )
        sink.state.stack.append(copy_item)
        created_stack_refs.append(stack_ref)
        sink._log(
            intent.actor,
            "stack.copy",
            f"{intent.actor} copied {printed_name} targeting {target_ref}.",
            {
                "stack": stack_ref,
                "source_spell": template.get("source_spell_ref"),
                "target": target_ref,
                "copy_index": idx,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[copy_oid],
        )

    return tuple(created_stack_refs)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_34_HANDLERS: tuple[Any, ...] = (
    RamirezPirateExileCastHandler(),
    ExterminateReplicateTriggerHandler(),
)

P2_B2_34_INTENT_TYPES = (
    RamirezPirateExileCastIntent,
    ExterminateReplicateCopiesIntent,
)


def execute_p2_b2_34_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, RamirezPirateExileCastIntent):
        return intent.actor, execute_ramirez_pirate_exile_cast_intent(sink, intent)
    if isinstance(intent, ExterminateReplicateCopiesIntent):
        return intent.actor, execute_exterminate_replicate_copies_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_34 intent {type(intent).__name__}")


def bind_p2_b2_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == RAMIREZ_EXILE_OP:
        return bind_ramirez_pirate_exile_cast(host, item, raw_effect)
    if op == EXTERMINATE_REPLICATE_OP:
        return bind_exterminate_replicate_trigger(host, item, raw_effect)
    return None


__all__ = [
    "EXTERMINATE_CAPABILITY",
    "EXTERMINATE_NAME",
    "EXTERMINATE_ORACLE_ID",
    "EXTERMINATE_REPLICATE_FIELD",
    "EXTERMINATE_REPLICATE_HANDLER_ID",
    "EXTERMINATE_REPLICATE_OP",
    "EXTERMINATE_REPLICATE_SEMANTIC_KEY",
    "EXTERMINATE_RETARGET_CHOICE_HANDLER_ID",
    "EXTERMINATE_RUNTIME_DEPS",
    "EXTERMINATE_TEMPLATE_ID",
    "ExterminateReplicateCopiesIntent",
    "ExterminateReplicateTriggerHandler",
    "P2_B2_34_CAPABILITIES",
    "P2_B2_34_HANDLERS",
    "P2_B2_34_INTENT_TYPES",
    "P2_B2_34_OPS",
    "P2_B2_34_ORACLE_IDS",
    "RAMIREZ_CAPABILITY",
    "RAMIREZ_EXILE_HANDLER_ID",
    "RAMIREZ_EXILE_OP",
    "RAMIREZ_NAME",
    "RAMIREZ_ORACLE_ID",
    "RAMIREZ_RUNTIME_DEPS",
    "RAMIREZ_TEMPLATE_ID",
    "RamirezPirateExileCastHandler",
    "RamirezPirateExileCastIntent",
    "bind_exterminate_replicate_trigger",
    "bind_p2_b2_34_effect",
    "bind_ramirez_pirate_exile_cast",
    "collect_ramirez_combat_damage_triggers",
    "eligible_exterminate_daleks",
    "execute_exterminate_replicate_copies_intent",
    "execute_p2_b2_34_intent",
    "execute_ramirez_pirate_exile_cast_intent",
    "exterminate_replicate_trigger_items",
    "legal_exterminate_creature_targets",
    "pay_exterminate_replicate_cost",
    "ramirez_can_cast_exiled",
    "validate_exterminate_replicate_fact",
]
