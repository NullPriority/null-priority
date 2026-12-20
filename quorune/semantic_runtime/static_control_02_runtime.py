"""Consolidated P2 Stage B runtime module: static_control_02_runtime.

Bundles: p2_b2_51_runtime, p2_b5_23_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import random

from ..characteristic_evaluation import type_parts
from ..entry_x_amount_model import ENTRY_X_AMOUNT_KIND
from ..ravenous_model import ENTRY_X_FIELD, EntryXInformation
from ..rules.p2_common import apnap_order, non_empty_str
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_in_library_320add69 as _in_library
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_e3629961 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_72afb50a as _is_creature
from .semantic_runtime_helpers_03 import shared_card_keywords_d2a2fa31 as _card_keywords
from .semantic_runtime_helpers_02 import shared_active_players_de2d3fa3 as _active_players
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_card_annotations_dict_904696f3 as _ensure_card_annotations_dict
from .semantic_runtime_helpers_03 import shared_log_event_b593ccdd as _log_event
from .semantic_runtime_helpers_02 import shared_apply_temp_pt_mod_ca767931 as _apply_temp_pt_mod
from .semantic_runtime_helpers_02 import shared_remove_temp_pt_mods_by_tag_ee677077 as _remove_temp_pt_mods_by_tag


# === p2_b2_51_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

RAMIREZ_NAME = "Ghost of Ramirez DePietro"
RAMIREZ_ORACLE_ID = "07fe0fb5-cf34-4ba4-a3f3-ac0cc919bf91"
RAMIREZ_TEMPLATE_ID = "p2-b2-51-ghost-of-ramirez-depietro-trigger-v1"
RAMIREZ_CAPABILITY = "trigger.combat_damage_player.ramirez_return_discarded_or_milled_to_hand"
RAMIREZ_OP = "p2_b2_51_ramirez_return"
RAMIREZ_HANDLER_ID = "choice.p2_b2_51.ramirez_return.v1"
RAMIREZ_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
    "zone.single_owner_move.fixed_destination",
    "zone.change.destination_replacement",
    "damage.result.player_life",
)

CYBER_CONTROLLER_NAME = "The Cyber-Controller"
CYBER_CONTROLLER_ORACLE_ID = "06c25d71-f3f4-4089-b9bc-de96fbad73a5"
CYBER_CONTROLLER_TEMPLATE_ID = "p2-b2-51-the-cyber-controller-etb-v1"
CYBER_CONTROLLER_CAPABILITY = "trigger.etb.cyber_controller_mill_x_cybermen"
CYBER_CONTROLLER_OP = "p2_b2_51_cyber_controller_etb"
CYBER_CONTROLLER_HANDLER_ID = "p2.b2_51.cyber_controller_etb.v1"
CYBER_CONTROLLER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "quantity_expression.source_entry_x",
    "zone.change.destination_replacement",
)

P2_B2_51_CAPABILITIES: tuple[str, ...] = (
    RAMIREZ_CAPABILITY,
    CYBER_CONTROLLER_CAPABILITY,
)

P2_B2_51_ORACLE_IDS: dict[str, str] = {
    RAMIREZ_NAME: RAMIREZ_ORACLE_ID,
    CYBER_CONTROLLER_NAME: CYBER_CONTROLLER_ORACLE_ID,
}

P2_B2_51_OPS: frozenset[str] = frozenset({
    RAMIREZ_OP,
    CYBER_CONTROLLER_OP,
})


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    """Confirm the named resolving triggered ability is on top of the stack."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack trigger")
    return item


# ---------------------------------------------------------------------------
# 1. Ghost of Ramirez DePietro — graveyard return (discarded or library-to-GY)
# ---------------------------------------------------------------------------

def eligible_ramirez_graveyard_incarnations(state: Any) -> frozenset[str]:
    """Return ``logical_object_id`` values discarded or put into a GY from a library this turn.

    Strictly checks ``history.turn_sequence == state.turn_sequence`` (and an
    event's own ``turn_sequence`` if present) so cards from prior turns are
    excluded (Scryfall 2020-11-10 ruling #2474).
    """
    history = getattr(state, "turn_history", None)
    if history is None:
        return frozenset()
    current_turn = state.turn_sequence
    history_turn = getattr(history, "turn_sequence", None)
    if history_turn is not None and history_turn != current_turn:
        return frozenset()
    eligible: set[str] = set()
    for event in getattr(history, "events", ()):
        event_turn = getattr(event, "turn_sequence", None)
        if event_turn is not None and event_turn != current_turn:
            continue
        incarnation = getattr(event, "object_incarnation", None)
        if not isinstance(incarnation, str) or not incarnation:
            continue
        kind = getattr(event, "kind", None)
        if kind == "card_discarded":
            eligible.add(incarnation)
        elif kind == "card_milled_graveyard":
            eligible.add(incarnation)
        elif kind == "card_arrived_graveyard" and getattr(event, "origin", None) == "library":
            eligible.add(incarnation)
    return frozenset(eligible)


def eligible_ramirez_graveyard_cards(state: Any) -> tuple[Any, ...]:
    """Return all current graveyard card objects eligible for Ramirez's trigger."""
    eligible_ids = eligible_ramirez_graveyard_incarnations(state)
    if not eligible_ids:
        return ()
    cards = [
        card
        for card in state.cards.values()
        if card.zone == "graveyard"
        and getattr(card, "is_card_object", True)
        and not getattr(card, "is_token", False)
        and card.logical_object_id in eligible_ids
    ]
    cards.sort(key=lambda c: (c.owner, c.ref))
    return tuple(cards)


@dataclass(frozen=True, slots=True)
class GhostOfRamirezReturnIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    expected_owner: str
    reason: str = "ghost_of_ramirez_depietro_return"

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.card_ref, field="card_ref")
        non_empty_str(self.expected_logical_object_id, field="expected_logical_object_id")
        non_empty_str(self.expected_owner, field="expected_owner")
        non_empty_str(self.reason, field="reason")


def execute_ghost_of_ramirez_return_intent(
    sink: Any,
    intent: GhostOfRamirezReturnIntent,
) -> str | None:
    """Return the chosen eligible graveyard card to its owner's hand (CR 400.7 / 608.2c)."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label=RAMIREZ_NAME)

    card = next(
        (
            c
            for c in sink.state.cards.values()
            if c.ref == intent.card_ref
            and c.zone == "graveyard"
            and c.owner == intent.expected_owner
            and c.logical_object_id == intent.expected_logical_object_id
            and not getattr(c, "is_token", False)
        ),
        None,
    )
    if card is None:
        return None
    if card.logical_object_id not in eligible_ramirez_graveyard_incarnations(sink.state):
        return None

    moved = ZoneTransitionOwner(sink).move_card(
        card.object_id,
        "hand",
        controller=card.owner,
        reason=intent.reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.ORDINARY,
    )
    if moved is None or moved.zone != "hand":
        return None
    sink._log(
        intent.actor,
        "p2_b2_51.ramirez.return_to_hand",
        f"{moved.ref} returned from graveyard to {moved.owner}'s hand.",
        {
            "card": moved.ref,
            "owner": moved.owner,
            "stack": intent.stack_ref,
        },
        importance=1,
    )
    return moved.ref


# ---------------------------------------------------------------------------
# 2. The Cyber-Controller — ETB each opponent mills X, creatures enter face down
# ---------------------------------------------------------------------------

def _card_is_creature(sink: Any, card: Any) -> bool:
    """Determine whether a milled card's front face is a creature (CR 712.8a / Scryfall #2041)."""
    db = getattr(sink, "card_db", None) or getattr(sink, "db", None)
    record = None
    if db is not None and getattr(card, "oracle_id", None):
        try:
            record = db.by_oracle_id(card.oracle_id)
        except Exception:
            record = None
    if record is not None:
        faces = getattr(record, "faces", None)
        type_line = (
            getattr(faces[0], "type_line", "")
            if faces
            else getattr(record, "type_line", "")
        )
        if type_line:
            card_types, _, _ = type_parts(type_line)
            return "creature" in {t.casefold() for t in card_types}
    raw_types = getattr(card, "card_types", ()) or ()
    return "creature" in {str(t).casefold() for t in raw_types}


@dataclass(frozen=True, slots=True)
class CyberControllerEtbIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    mill_count: int
    reason: str = "the_cyber_controller_etb"

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.source_object_id, field="source_object_id")
        if type(self.mill_count) is not int or self.mill_count < 0:
            raise ValueError("Cyber-Controller mill_count must be a nonnegative integer")
        non_empty_str(self.reason, field="reason")


@dataclass(frozen=True, slots=True)
class CyberControllerEtbHandler:
    operation: str = CYBER_CONTROLLER_OP
    handler_id: str = CYBER_CONTROLLER_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.face_down_entry"
    rule_references: tuple[str, ...] = ("107.3a", "107.3m", "603.2", "701.17a", "708.2a", "708.9")
    capability_dependencies: tuple[str, ...] = CYBER_CONTROLLER_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Cyber-Controller ETB requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_object_id = str(effect.get("_source_object_id") or context.source.object_id or "")
        mill_count = effect.get("mill_count")
        if (
            not source_object_id
            or type(mill_count) is not int
            or mill_count < 0
        ):
            raise SemanticNodeError("The Cyber-Controller ETB effect is malformed")
        intent = CyberControllerEtbIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_object_id,
            mill_count=mill_count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_cyber_controller_etb_intent(
    sink: Any,
    intent: CyberControllerEtbIntent,
) -> tuple[str, ...]:
    """Each opponent mills X cards; milled creature cards enter face down as 2/2 Cybermen."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..manifest import MANIFEST_MARKER
    from ..milling import MillRequest, mill_cards
    from ..object_predicate import ObjectQuerySpec
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    from .bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, label=CYBER_CONTROLLER_NAME)
    if intent.mill_count == 0:
        return ()

    active_seats = tuple(
        seat
        for seat in sink.state.players
        if not getattr(sink.state.players[seat], "lost", False)
        and not getattr(sink.state.players[seat], "conceded", False)
    )
    opponents = tuple(
        seat
        for seat in apnap_order(active_seats, intent.actor)
        if seat != intent.actor
    )
    if not opponents:
        return ()

    milled_creatures: list[tuple[str, str]] = []
    for opp in opponents:
        mill_result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=opp,
                count=intent.mill_count,
                reason=intent.reason,
            ),
        )
        for result in mill_result.cards:
            if result.destination != "graveyard":
                continue
            card = sink.state.cards.get(result.identity.object_id)
            if (
                card is None
                or card.zone != "graveyard"
                or card.logical_object_id != result.destination_logical_object_id
                or not getattr(card, "is_card_object", True)
                or getattr(card, "is_token", False)
            ):
                continue
            if _card_is_creature(sink, card):
                milled_creatures.append((card.object_id, card.logical_object_id))

    if not milled_creatures:
        return ()

    owner = ZoneTransitionOwner(sink)
    entered_refs: list[str] = []
    for oid, expected_logical in milled_creatures:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "graveyard" or card.logical_object_id != expected_logical:
            continue
        moved = owner.move_card(
            card.object_id,
            "battlefield",
            controller=intent.actor,
            tapped=False,
            effect_face_down=True,
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if moved is None or moved.zone != "battlefield":
            continue
        # Not manifested (Scryfall 2023-10-13 #2043-#2045): only controller may look,
        # and turning face up uses morph/disguise or another effect (ending Cyberman).
        moved.annotations.pop(MANIFEST_MARKER, None)
        effect = ContinuousEffect(
            effect_id=f"{CYBERSHIP_EFFECT_PREFIX}{moved.logical_object_id}",
            source_id=item.source_object_id or intent.source_object_id,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Artifact",), field="card_types"),
                ContinuousOperation("add_types", ("Cyberman",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(moved.object_id, moved.logical_object_id),),
        )
        commit_continuous_effect(sink.state, effect)
        entered_refs.append(moved.ref)

    if entered_refs:
        sink._log(
            intent.actor,
            "p2_b2_51.cyber_controller.entered_cybermen",
            f"Put {len(entered_refs)} milled creature card(s) onto the battlefield face down as 2/2 Cyberman artifact creatures.",
            {
                "stack": intent.stack_ref,
                "mill_count": intent.mill_count,
                "entered_count": len(entered_refs),
            },
            importance=1,
        )
    return tuple(entered_refs)


# ---------------------------------------------------------------------------
# Binding & dispatching
# ---------------------------------------------------------------------------

def bind_p2_b2_51_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind ``p2-b2-51`` triggered ability effects to their live resolving trigger context."""
    op = raw_effect.get("op")
    if op not in P2_B2_51_OPS:
        return None
    if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        raise ValueError(f"{op} requires a triggered ability")
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving triggered ability")

    if op == RAMIREZ_OP:
        # Combat damage to a player check (defensive against malformed synthetic events).
        if "combat" in item.context and not item.context.get("combat"):
            return None
        if "target_kind" in item.context and item.context.get("target_kind") != "player":
            return None
        eligible = eligible_ramirez_graveyard_cards(host.state)
        return {
            "op": RAMIREZ_OP,
            "p2_b2_51_version": 1,
            "player": item.controller,
            "_stack_ref": item.ref,
            "_eligible_cards": tuple(
                {
                    "ref": card.ref,
                    "owner": card.owner,
                    "logical_object_id": card.logical_object_id,
                }
                for card in eligible
            ),
        }

    if op == CYBER_CONTROLLER_OP:
        raw_entry_x = item.context.get(ENTRY_X_FIELD)
        if raw_entry_x is not None:
            info = EntryXInformation.from_dict(raw_entry_x)
            if item.source_object_id is not None and info.object_id != item.source_object_id:
                raise ValueError("The Cyber-Controller entry X identity mismatch")
            mill_count = info.amount
        elif type(item.x_value) is int and item.x_value >= 0:
            mill_count = item.x_value
        else:
            raw_mill = raw_effect.get("mill_count")
            if isinstance(raw_mill, int) and not isinstance(raw_mill, bool) and raw_mill >= 0:
                mill_count = raw_mill
            elif isinstance(raw_mill, Mapping) and raw_mill.get("kind") == ENTRY_X_AMOUNT_KIND:
                # Non-cast ETB (CR 107.3m): X is 0.
                mill_count = 0
            else:
                mill_count = 0
        return {
            "op": CYBER_CONTROLLER_OP,
            "p2_b2_51_version": 1,
            "player": item.controller,
            "_stack_ref": item.ref,
            "_source_object_id": item.source_object_id or item.ref,
            "mill_count": mill_count,
        }

    return None


P2_B2_51_HANDLERS: tuple[Any, ...] = (
    CyberControllerEtbHandler(),
)

P2_B2_51_INTENT_TYPES: tuple[type, ...] = (
    GhostOfRamirezReturnIntent,
    CyberControllerEtbIntent,
)


def execute_p2_b2_51_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GhostOfRamirezReturnIntent):
        return intent.actor, execute_ghost_of_ramirez_return_intent(sink, intent)
    if isinstance(intent, CyberControllerEtbIntent):
        return intent.actor, execute_cyber_controller_etb_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-51 intent: {type(intent).__name__}")


# === p2_b5_23_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RESTORATIVE_ORACLE_ID = "f7b2606c-42b8-46d6-bcaa-8d4506b348eb"
RESTORATIVE_NAME = "Restorative Technique"
RESTORATIVE_CAPABILITY = (
    "spell.restorative_technique.gain_life_ramp_basic_tapped_counter"
)
RESTORATIVE_TEMPLATE_ID = "p2-b5-23-restorative-technique-v1"
RESTORATIVE_OP = "p2_b5_23_restorative_technique"
RESTORATIVE_HANDLER_ID = "choice.p2_b5_23.restorative_technique.v1"
RESTORATIVE_EVENT = "p2.b5_23.restorative_technique.resolved"

TEAM_UP_ORACLE_ID = "431c5b04-7387-4724-adfa-d1eb7874e79e"
TEAM_UP_NAME = "Terrific Team-Up"
TEAM_UP_CAPABILITY = "spell.terrific_team_up.pump_one_or_two_bite_target"
TEAM_UP_COST_CAPABILITY = "casting.cost.terrific_team_up_mv4_reduction"
TEAM_UP_TEMPLATE_ID = "p2-b5-23-terrific-team-up-v1"
TEAM_UP_COST_TEMPLATE_ID = "p2-b5-23-terrific-team-up-cost-reduction-v1"
TEAM_UP_OP = "p2_b5_23_terrific_team_up"
TEAM_UP_COST_OP = "p2_b5_23_terrific_team_up_cost_reduction"
TEAM_UP_HANDLER_ID = "choice.p2_b5_23.terrific_team_up.v1"
TEAM_UP_EVENT = "p2.b5_23.terrific_team_up.resolved"
TEAM_UP_EOT_STATS_KEY = "p2_b5_23_terrific_team_up_pt_modifiers"
TEAM_UP_SOURCE_TAG = "p2_b5_23_terrific_team_up"

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"creature", "artifact", "enchantment", "planeswalker", "battle", "land"}
)

P2_B5_23_ORACLE_IDS: dict[str, str] = {
    RESTORATIVE_NAME: RESTORATIVE_ORACLE_ID,
    TEAM_UP_NAME: TEAM_UP_ORACLE_ID,
}

P2_B5_23_OPS: frozenset[str] = frozenset(
    {
        RESTORATIVE_OP,
        TEAM_UP_OP,
        TEAM_UP_COST_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

























def _is_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if types & PERMANENT_TYPES:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("is_permanent") is True:
        return True
    return False


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_basic_land") is True:
            return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> float:
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return float(mv)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_mv = ann.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return float(ann_mv)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return float(rec_mv)
    return 0.0




def _is_targetable_by_green_spell(
    host_or_query: Any,
    card: Any,
    actor: str,
    *,
    spell_type: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    type_plural = "sorceries" if spell_type == "sorcery" else "instants"
    if (
        "protection from green" in kws
        or f"protection from {type_plural}" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", spell_type, type_plural, "everything"}:
                return False
    return True


def _is_player_targetable_by_green_spell(
    host_or_query: Any,
    seat: str,
    actor: str,
    *,
    spell_type: str,
) -> bool:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return False
    stats = getattr(pstate, "stats", None) or {}
    type_plural = "sorceries" if spell_type == "sorcery" else "instants"
    if isinstance(stats, Mapping):
        if stats.get("shroud") is True:
            return False
        if seat != actor and stats.get("hexproof") is True:
            return False
        prot = stats.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", spell_type, type_plural, "everything"}:
                return False
    return True










def _move_card_safely(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            kwargs: dict[str, Any] = {}
            if controller is not None:
                kwargs["controller"] = controller
            if tapped is not None:
                kwargs["tapped"] = tapped
            move_fn(object_id, dest, **kwargs)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    engine = getattr(sink, "engine", None)
    if engine is not None and callable(getattr(engine, "move_card", None)):
        try:
            kwargs = {}
            if controller is not None:
                kwargs["controller"] = controller
            if tapped is not None:
                kwargs["tapped"] = tapped
            engine.move_card(object_id, dest, **kwargs)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    # Fallback zone list manipulation for lightweight state tests
    players = getattr(state, "players", None) or {}
    card_owner = _card_owner(card)
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            old_list = zones.get(prev_zone)
            if isinstance(old_list, list) and object_id in old_list:
                old_list.remove(object_id)
            dest_list = zones.get(dest.lower())
            if isinstance(dest_list, list) and object_id not in dest_list:
                dest_list.append(object_id)
    card.zone = dest.lower()
    if controller is not None:
        card.controller = controller
    if tapped is not None:
        card.tapped = bool(tapped)
    return True


def _shuffle_library(sink: Any, seat: str) -> bool:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return False
    lib = zones.get("library")
    if not isinstance(lib, list):
        return False
    if len(lib) > 1:
        rng = getattr(state, "rng", None)
        if isinstance(rng, random.Random):
            rng.shuffle(lib)
        elif hasattr(sink, "shuffle_library") and callable(
            getattr(sink, "shuffle_library")
        ):
            sink.shuffle_library(seat)
        else:
            seed = int(getattr(state, "seed", 0) or 0) + _current_turn_sequence(sink)
            random.Random(seed).shuffle(lib)
    return True






def _creature_effective_power(host_or_query: Any, card: Any) -> int:
    """Compute a creature's effective power including Layer 7c modifiers."""
    if hasattr(card, "object_id"):
        for owner in (host_or_query, getattr(host_or_query, "engine", None)):
            ep_fn = getattr(owner, "effective_power", None) if owner is not None else None
            if callable(ep_fn):
                try:
                    val = ep_fn(card.object_id, _maximum_layer=None)
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
                except Exception:
                    pass
    base = 0
    ann = getattr(card, "annotations", None) or {}
    raw_p = getattr(card, "power", None)
    if raw_p is None and isinstance(ann, Mapping):
        raw_p = ann.get("power")
    if isinstance(raw_p, int) and not isinstance(raw_p, bool):
        base = raw_p
    elif isinstance(raw_p, str) and raw_p.strip().lstrip("-").isdigit():
        base = int(raw_p.strip())
    else:
        rec = _lookup_card_record(host_or_query, card)
        rec_p = getattr(rec, "power", None) if rec is not None else None
        if isinstance(rec_p, int) and not isinstance(rec_p, bool):
            base = rec_p
        elif isinstance(rec_p, str) and rec_p.strip().lstrip("-").isdigit():
            base = int(rec_p.strip())
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0) if isinstance(counters, Mapping) else 0
    minus = int(counters.get("-1/-1", 0) or 0) if isinstance(counters, Mapping) else 0
    mod = int(ann.get("power_mod", 0) or 0) if isinstance(ann, Mapping) else 0
    return base + plus - minus + mod


def _gain_life(sink: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return 0
    stats = getattr(pstate, "stats", None) or {}
    if isinstance(stats, Mapping) and stats.get("cant_gain_life") is True:
        return 0
    pstate.life = int(getattr(pstate, "life", 0) or 0) + amount
    return amount


# ---------------------------------------------------------------------------
# Legal query helpers & cost reduction
# ---------------------------------------------------------------------------

def legal_restorative_player_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return active player seats targetable by Restorative Technique."""
    return tuple(
        seat
        for seat in _active_players(host_or_query, actor)
        if _is_player_targetable_by_green_spell(
            host_or_query, seat, actor, spell_type="sorcery"
        )
    )


def legal_restorative_creature_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures targetable by Restorative Technique."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_green_spell(
            host_or_query, card, actor, spell_type="sorcery"
        ):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_restorative_basic_lands_in_library(
    host_or_query: Any,
    target_player: str,
) -> tuple[str, ...]:
    """Return refs of basic land cards in ``target_player``'s library."""
    if not target_player:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if _card_owner(card) != target_player:
            continue
        if not _in_library(card):
            continue
        if not _is_basic_land(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def compute_terrific_team_up_cast_cost(
    host_or_query: Any,
    actor: str,
    *,
    base_generic: int = 3,
    base_colored: str = "{G}",
) -> dict[str, Any]:
    """Compute Terrific Team-Up's cost reduction (CR 601.2f, 202.3).

    Costs {2} less if ``actor`` controls a permanent on the battlefield with
    mana value 4 or greater. Never reduces colored mana or changes mana value 4.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    qualifying_refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not _is_permanent(host_or_query, card):
            continue
        if _card_mana_value(host_or_query, card) >= 4.0:
            ref = str(getattr(card, "ref", "") or oid)
            qualifying_refs.append(ref)
    reduction = 2 if qualifying_refs else 0
    effective_generic = max(0, base_generic - reduction)
    effective_cost = (
        f"{{{effective_generic}}}{base_colored}"
        if effective_generic > 0
        else base_colored
    )
    return {
        "generic_reduction": reduction,
        "effective_generic": effective_generic,
        "effective_cost": effective_cost,
        "mana_value": 4,
        "qualifying_refs": tuple(qualifying_refs),
    }


def legal_team_up_attacker_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures ``actor`` controls targetable by Terrific Team-Up."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_green_spell(
            host_or_query, card, actor, spell_type="instant"
        ):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_team_up_defender_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures opponents control targetable by Terrific Team-Up."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_green_spell(
            host_or_query, card, actor, spell_type="instant"
        ):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RestorativeTechniqueIntent:
    actor: str
    source_ref: str = ""
    target_player: str = ""
    target_creature_ref: str = ""
    chosen_land_ref: str = ""
    fail_to_find: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True)
class TerrificTeamUpIntent:
    actor: str
    source_ref: str = ""
    attacker_refs: tuple[str, ...] = ()
    defender_ref: str = ""
    turn_sequence: int = 0


P2_B5_23_INTENT_TYPES = (
    RestorativeTechniqueIntent,
    TerrificTeamUpIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_23_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_23_OPS:
        return None
    if raw_effect.get("p2_b5_23_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_23_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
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
    if op == RESTORATIVE_OP and isinstance(item_ctx, Mapping):
        for key in (
            "target_player",
            "target_creature_ref",
            "chosen_land_ref",
            "fail_to_find",
        ):
            if key not in bound and item_ctx.get(key) is not None:
                bound[key] = item_ctx[key]
    elif op == TEAM_UP_OP and isinstance(item_ctx, Mapping):
        if "attacker_refs" not in bound and item_ctx.get("attacker_refs") is not None:
            raw_refs = item_ctx["attacker_refs"]
            if isinstance(raw_refs, (list, tuple)):
                bound["attacker_refs"] = tuple(str(r) for r in raw_refs if r)
        if "defender_ref" not in bound and item_ctx.get("defender_ref") is not None:
            bound["defender_ref"] = str(item_ctx["defender_ref"] or "")

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_restorative_technique(
    sink: Any,
    intent: RestorativeTechniqueIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = (
        str(getattr(source, "object_id", "") or "") if source is not None else ""
    )
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_player = intent.target_player
    player_legal = bool(
        target_player
        and _is_player_targetable_by_green_spell(
            sink, target_player, actor, spell_type="sorcery"
        )
    )

    target_creature_ref = intent.target_creature_ref
    creature_card = (
        _card_by_ref(sink, target_creature_ref) if target_creature_ref else None
    )
    creature_legal = bool(
        creature_card is not None
        and _on_battlefield(creature_card)
        and _is_creature(sink, creature_card)
        and _is_targetable_by_green_spell(
            sink, creature_card, actor, spell_type="sorcery"
        )
    )

    if not player_legal and not creature_legal:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_player": target_player,
            "target_creature_ref": target_creature_ref,
            "resolved": False,
            "reason": "all_targets_illegal",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            RESTORATIVE_EVENT,
            f"{RESTORATIVE_NAME} fizzled (no legal targets)",
            details,
        )
        return RESTORATIVE_EVENT, details

    life_gained = 0
    searched = False
    found_land_ref = ""
    found_land_oid = ""
    shuffled = False
    if player_legal:
        life_gained = _gain_life(sink, target_player, 2)
        searched = True
        if intent.chosen_land_ref and not intent.fail_to_find:
            land_card = _card_by_ref(sink, intent.chosen_land_ref)
            if (
                land_card is not None
                and _card_owner(land_card) == target_player
                and _in_library(land_card)
                and _is_basic_land(sink, land_card)
            ):
                moved = _move_card_safely(
                    sink,
                    str(land_card.object_id),
                    "battlefield",
                    controller=target_player,
                    tapped=True,
                )
                if moved:
                    found_land_ref = str(getattr(land_card, "ref", "") or "")
                    found_land_oid = str(getattr(land_card, "object_id", "") or "")
        shuffled = _shuffle_library(sink, target_player)

    counter_added_ref = ""
    if creature_legal and creature_card is not None:
        counters = getattr(creature_card, "counters", None)
        if not isinstance(counters, dict):
            counters = dict(counters) if isinstance(counters, Mapping) else {}
            creature_card.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counter_added_ref = str(getattr(creature_card, "ref", "") or "")

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_player": target_player,
        "player_legal": player_legal,
        "life_gained": life_gained,
        "searched": searched,
        "found_land_ref": found_land_ref,
        "found_land_object_id": found_land_oid,
        "fail_to_find": bool(intent.fail_to_find or (searched and not found_land_ref)),
        "shuffled": shuffled,
        "target_creature_ref": target_creature_ref,
        "creature_legal": creature_legal,
        "counter_added_ref": counter_added_ref,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        RESTORATIVE_EVENT,
        f"{RESTORATIVE_NAME} resolved",
        details,
    )
    return RESTORATIVE_EVENT, details


def _execute_terrific_team_up(
    sink: Any,
    intent: TerrificTeamUpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = (
        str(getattr(source, "object_id", "") or "") if source is not None else ""
    )
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    # Deduplicate preserving order
    seen: set[str] = set()
    legal_attackers: list[Any] = []
    for ref in intent.attacker_refs:
        if not ref or ref in seen:
            continue
        seen.add(ref)
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and _on_battlefield(card)
            and _card_controller(card) == actor
            and _is_creature(sink, card)
            and _is_targetable_by_green_spell(
                sink, card, actor, spell_type="instant"
            )
        ):
            legal_attackers.append(card)

    defender_card = (
        _card_by_ref(sink, intent.defender_ref) if intent.defender_ref else None
    )
    defender_legal = bool(
        defender_card is not None
        and _on_battlefield(defender_card)
        and _card_controller(defender_card) != actor
        and _is_creature(sink, defender_card)
        and _is_targetable_by_green_spell(
            sink, defender_card, actor, spell_type="instant"
        )
    )

    if not legal_attackers and not defender_legal:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "attacker_refs": tuple(intent.attacker_refs),
            "defender_ref": intent.defender_ref,
            "resolved": False,
            "reason": "all_targets_illegal",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            TEAM_UP_EVENT,
            f"{TEAM_UP_NAME} fizzled (no legal targets)",
            details,
        )
        return TEAM_UP_EVENT, details

    pumped_refs: list[str] = []
    damage_dealt: list[dict[str, Any]] = []
    total_damage = 0

    for attacker in legal_attackers:
        _apply_temp_pt_mod(attacker, 1, 0, TEAM_UP_SOURCE_TAG, turn_seq)
        pumped_refs.append(str(getattr(attacker, "ref", "") or ""))
        if actor_pstate is not None:
            riders = _ensure_stats_list(actor_pstate, TEAM_UP_EOT_STATS_KEY)
            riders.append(
                {
                    "object_id": str(getattr(attacker, "object_id", "") or ""),
                    "ref": str(getattr(attacker, "ref", "") or ""),
                    "turn_sequence": turn_seq,
                    "source_tag": TEAM_UP_SOURCE_TAG,
                }
            )

    if defender_legal and defender_card is not None:
        defender_anns = _ensure_card_annotations_dict(defender_card)
        for attacker in legal_attackers:
            dmg = max(0, _creature_effective_power(sink, attacker))
            if dmg <= 0:
                continue
            defender_card.marked_damage = (
                int(getattr(defender_card, "marked_damage", 0) or 0) + dmg
            )
            total_damage += dmg
            kws = _card_keywords(sink, attacker)
            if "deathtouch" in kws:
                defender_anns["deathtouch_damage"] = True
            lifelink_gained = 0
            if "lifelink" in kws:
                lifelink_gained = _gain_life(sink, actor, dmg)
            damage_dealt.append(
                {
                    "source_ref": str(getattr(attacker, "ref", "") or ""),
                    "target_ref": str(getattr(defender_card, "ref", "") or ""),
                    "amount": dmg,
                    "deathtouch": "deathtouch" in kws,
                    "lifelink_gained": lifelink_gained,
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "pumped_refs": tuple(pumped_refs),
        "defender_ref": intent.defender_ref,
        "defender_legal": defender_legal,
        "total_damage": total_damage,
        "damage_dealt": tuple(damage_dealt),
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        TEAM_UP_EVENT,
        f"{TEAM_UP_NAME} resolved",
        details,
    )
    return TEAM_UP_EVENT, details


def cleanup_terrific_team_up_eot(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove ``+1/+0 until end of turn`` modifiers applied by Terrific Team-Up."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    removed_count = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(TEAM_UP_EOT_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                kept.append(dict(entry))
                continue
            oid = str(entry.get("object_id") or "")
            card = cards.get(oid) if oid else None
            if card is not None:
                removed_count += _remove_temp_pt_mods_by_tag(
                    card, TEAM_UP_SOURCE_TAG
                )
        stats[TEAM_UP_EOT_STATS_KEY] = kept
    return removed_count


def execute_p2_b5_23_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RestorativeTechniqueIntent):
        return _execute_restorative_technique(sink, intent)
    if isinstance(intent, TerrificTeamUpIntent):
        return _execute_terrific_team_up(sink, intent)
    raise SemanticNodeError(
        f"Unsupported p2_b5_23 intent type: {type(intent).__name__}"
    )


__all__ = [
    "CYBER_CONTROLLER_CAPABILITY",
    "CYBER_CONTROLLER_DEPS",
    "CYBER_CONTROLLER_HANDLER_ID",
    "CYBER_CONTROLLER_NAME",
    "CYBER_CONTROLLER_OP",
    "CYBER_CONTROLLER_ORACLE_ID",
    "CYBER_CONTROLLER_TEMPLATE_ID",
    "CyberControllerEtbHandler",
    "CyberControllerEtbIntent",
    "GhostOfRamirezReturnIntent",
    "P2_B2_51_CAPABILITIES",
    "P2_B2_51_HANDLERS",
    "P2_B2_51_INTENT_TYPES",
    "P2_B2_51_OPS",
    "P2_B2_51_ORACLE_IDS",
    "RAMIREZ_CAPABILITY",
    "RAMIREZ_DEPS",
    "RAMIREZ_HANDLER_ID",
    "RAMIREZ_NAME",
    "RAMIREZ_OP",
    "RAMIREZ_ORACLE_ID",
    "RAMIREZ_TEMPLATE_ID",
    "bind_p2_b2_51_effect",
    "eligible_ramirez_graveyard_cards",
    "eligible_ramirez_graveyard_incarnations",
    "execute_cyber_controller_etb_intent",
    "execute_ghost_of_ramirez_return_intent",
    "execute_p2_b2_51_intent",
]
