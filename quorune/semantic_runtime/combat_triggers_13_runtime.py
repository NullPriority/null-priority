"""Consolidated P2 Stage B runtime module: combat_triggers_13_runtime.

Bundles: p2_b1_24_runtime, p2_b4_28_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import random
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..errors import GameRuleError
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_f35c3c72 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_02 import shared_on_battlefield_19a2d8a1 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_card_controller_62e1619e as _card_controller
from .semantic_runtime_helpers_02 import shared_card_owner_2134a8d8 as _card_owner
from .semantic_runtime_helpers_03 import shared_log_event_b0ad1a91 as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_8efb1da7 as _ensure_stats_list


# === p2_b1_24_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

LONIS_NAME = "Lonis, Cryptozoologist"
LONIS_ORACLE_ID = "0ee06ed0-717a-4bfa-b634-d00e013c1f16"
LONIS_TEMPLATE_ID = "p2-b1-24-lonis-sac-x-clues-reveal-put-v1"
LONIS_CAPABILITY = "activation.sac_x_clues.reveal_put_nonland_permanent"
LONIS_OP = "p2_b1_24_lonis_sac_x_clues_reveal_put"
LONIS_HANDLER_ID = "choice.p2_b1_24.lonis-reveal-put.v1"
LONIS_RUNTIME_DEPS: tuple[str, ...] = (
    "keyword_action.investigate.fixed",
    "library.shuffle.fixed_controller",
    "target.revalidate_resolution",
)

SERENE_SLEUTH_NAME = "Serene Sleuth"
SERENE_SLEUTH_ORACLE_ID = "b0d639cb-71d4-454f-9dd6-89cd7a59b702"
SERENE_SLEUTH_TEMPLATE_ID = "p2-b1-24-serene-sleuth-combat-investigate-ungoad-v1"
SERENE_SLEUTH_CAPABILITY = "trigger.beginning_combat.investigate_per_goaded_then_ungoad"
SERENE_SLEUTH_OP = "p2_b1_24_serene_sleuth_combat_investigate_ungoad"
SERENE_SLEUTH_HANDLER_ID = "p2.b1_24.serene-sleuth-combat.v1"
SERENE_SLEUTH_RUNTIME_DEPS: tuple[str, ...] = (
    "keyword_action.investigate.fixed",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)

P2_B1_24_CAPABILITIES: tuple[str, ...] = (
    LONIS_CAPABILITY,
    SERENE_SLEUTH_CAPABILITY,
)

P2_B1_24_OPS: frozenset[str] = frozenset({LONIS_OP, SERENE_SLEUTH_OP})

PERMANENT_TYPES: frozenset[str] = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})


# ---------------------------------------------------------------------------
# Shared Clue / permanent helpers
# ---------------------------------------------------------------------------


def _card_types_and_subtypes(engine: Any, card: Any) -> tuple[set[str], set[str]]:
    data = engine._effective_card_data(card)
    types, subtypes, _ = engine._type_parts(str(data.get("type_line") or ""))
    return {t.casefold() for t in types}, {s.casefold() for s in subtypes}


def is_clue_artifact(engine: Any, card: Any) -> bool:
    """Return True iff ``card`` is a Clue artifact permanent (token or nontoken).

    Per Serene Sleuth / Lonis rulings: Clue is strictly an artifact subtype and
    refers to any Clue artifact, not just Clue tokens.
    """
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    types, subtypes = _card_types_and_subtypes(engine, card)
    return "artifact" in types and "clue" in subtypes


def controlled_clue_artifacts(engine: Any, seat: str) -> tuple[Any, ...]:
    """Return all non-phased-out Clue artifact permanents controlled by ``seat``."""
    return tuple(
        card
        for card in engine.state.cards.values()
        if card.controller == seat and is_clue_artifact(engine, card)
    )


def _is_nonland_permanent_types(types: Sequence[str] | set[str] | frozenset[str]) -> bool:
    lowered = {str(t).casefold() for t in types}
    return bool(lowered & PERMANENT_TYPES) and "land" not in lowered


def _active_seat_set(engine: Any) -> set[str]:
    attr = getattr(engine, "active_seats", None)
    if callable(attr):
        return set(attr())
    if attr is not None:
        return set(attr)
    if hasattr(engine, "_active_seats"):
        return set(engine._active_seats())
    return {
        seat
        for seat, player in engine.state.players.items()
        if getattr(player, "in_game", True)
    }


def scoped_lonis_revealed_library(
    host: Any,
    stack_item: Any,
    actor: str,
    choice_effect: Mapping[str, Any],
) -> dict[str, list[str]]:
    """Expose target opponent's library refs strictly during Lonis's resolving choice."""
    if choice_effect.get("op") != LONIS_OP:
        return {}
    if stack_item is None or stack_item.controller != actor:
        return {}
    target_player = choice_effect.get("target_player")
    x_value = choice_effect.get("x_value", 0)
    if (
        type(target_player) is not str
        or target_player == actor
        or target_player not in host.state.players
        or type(x_value) is not int
        or x_value <= 0
    ):
        return {}
    lib = host.state.players[target_player].zones["library"]
    return {
        target_player: [
            host.state.cards[oid].ref
            for oid in lib
            if oid in host.state.cards
        ]
    }


def scoped_lonis_revealed_refs(
    host: Any,
    stack_item: Any,
    actor: str,
    choice_effect: Mapping[str, Any],
) -> tuple[str, ...]:
    """Expose strictly the top X revealed card refs of target opponent's library."""
    if choice_effect.get("op") != LONIS_OP:
        return ()
    if stack_item is None or stack_item.controller != actor:
        return ()
    target_player = choice_effect.get("target_player")
    x_value = choice_effect.get("x_value", 0)
    if (
        type(target_player) is not str
        or target_player == actor
        or target_player not in host.state.players
        or type(x_value) is not int
        or x_value <= 0
    ):
        return ()
    top_ids = host.state.players[target_player].zones["library"][-x_value:]
    return tuple(
        host.state.cards[oid].ref
        for oid in top_ids
        if oid in host.state.cards
    )


def _find_card_by_ref(engine: Any, ref: str) -> Any | None:
    return next((c for c in engine.state.cards.values() if c.ref == ref), None)


def _deterministic_shuffle_key(
    sink: Any,
    *,
    stack_ref: str,
    target_player: str,
    x_value: int,
    bottom_ids: Sequence[str],
) -> int:
    seed_val = getattr(sink.state, "rng_seed", 0)
    turn_seq = getattr(sink.state, "turn_sequence", 0)
    payload = f"p2_b1_24:lonis:{seed_val}:{turn_seq}:{stack_ref}:{target_player}:{x_value}:{','.join(bottom_ids)}"
    digest = sha256(payload.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


# ---------------------------------------------------------------------------
# 1. Lonis, Cryptozoologist — {T}, Sacrifice X Clues activated ability
# ---------------------------------------------------------------------------


def _lonis_semantic_key(engine: Any, lonis_card: Any) -> str:
    record = engine.card_record(lonis_card)
    if record is not None:
        for prog in engine.semantics.programs_for_oracle(record.oracle_id):
            if any(
                (isinstance(e, Mapping) and e.get("op") == LONIS_OP)
                for e in (getattr(prog, "effects", ()) or ())
            ):
                return prog.key
    raise GameRuleError("Lonis, Cryptozoologist activated ability program is not registered")


def activate_lonis_ability(
    engine: Any,
    seat: str,
    lonis_ref: str,
    target_opponent: str,
    clue_refs: Sequence[str] = (),
    *,
    reason: str = LONIS_NAME,
) -> Any:
    """Activate Lonis's ``{T}, Sacrifice X Clues`` ability following CR 602.2 / 601.2.

    Enforces:
    - Actor has priority.
    - Lonis is on the battlefield, controlled by ``seat``, not phased out,
      untapped, and not summoning sick (unless it has haste).
    - Target opponent is an active opponent seat (never ``seat`` itself).
    - All ``clue_refs`` are distinct, non-phased-out Clue artifacts (token or
      nontoken) currently on the battlefield under ``seat``'s control (so a Clue
      already sacrificed to activate its own ability cannot also be sacrificed
      for Lonis — Scryfall ruling 2021-06-18).
    - Pays cost by tapping Lonis and sacrificing all chosen Clues before placing
      the ability on the stack (``X = len(clue_refs)``, allowed to be ``0``).
    """
    from ..entity_models import StackItem
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    engine._check_priority(seat)
    lonis = _find_card_by_ref(engine, lonis_ref)
    if (
        lonis is None
        or lonis.zone != "battlefield"
        or lonis.controller != seat
        or lonis.phased_out
    ):
        raise GameRuleError("Lonis, Cryptozoologist must be on the battlefield under your control")
    if lonis.tapped:
        raise GameRuleError("Lonis, Cryptozoologist is already tapped")
    from ..haste import summoning_sickness_prohibits_tap_or_untap_cost

    types, _ = _card_types_and_subtypes(engine, lonis)
    if (
        "creature" in types
        and summoning_sickness_prohibits_tap_or_untap_cost(
            engine,
            lonis,
            as_though_haste=engine._may_activate_creature_as_haste(seat, lonis),
        )
    ):
        raise GameRuleError("Lonis, Cryptozoologist has summoning sickness")

    active_seats = _active_seat_set(engine)
    if (
        type(target_opponent) is not str
        or not target_opponent
        or target_opponent == seat
        or target_opponent not in active_seats
    ):
        raise GameRuleError("Target must be an active opponent")

    seen_refs: set[str] = set()
    clues_to_sac: list[Any] = []
    for ref in clue_refs:
        if type(ref) is not str or not ref:
            raise GameRuleError("Every Clue reference must be a nonempty string")
        if ref in seen_refs:
            raise GameRuleError(f"Duplicate Clue reference {ref!r} in sacrifice cost")
        seen_refs.add(ref)
        clue = _find_card_by_ref(engine, ref)
        if clue is None or clue.controller != seat or not is_clue_artifact(engine, clue):
            raise GameRuleError(f"Object {ref!r} is not a Clue artifact you control")
        clues_to_sac.append(clue)

    sem_key = _lonis_semantic_key(engine, lonis)

    # Pay costs: tap Lonis and sacrifice the chosen Clue artifacts.
    lonis.tapped = True
    engine._log(
        seat,
        "permanent.tap",
        f"{seat} tapped {lonis.printed_name or LONIS_NAME} as a cost.",
        {"player": seat, "card": lonis.ref, "reason": f"{reason} (activation cost)"},
    )
    owner = ZoneTransitionOwner(engine)
    sacrificed_refs: list[str] = []
    for clue in clues_to_sac:
        owner.move_card(
            clue.object_id,
            "graveyard",
            controller=clue.owner,
            reason=f"{reason} (sacrifice Clue cost)",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sacrificed_refs.append(clue.ref)

    x_value = len(sacrificed_refs)
    stack_ref = engine._next_ref("S")
    stack_id = engine._stable_runtime_id("stack", stack_ref)
    item = StackItem(
        stack_id=stack_id,
        ref=stack_ref,
        kind="activated_ability",
        controller=seat,
        label=f"{LONIS_NAME} (X={x_value})",
        source_object_id=lonis.object_id,
        semantic_key=sem_key,
        targets=[target_opponent],
        x_value=x_value,
        visibility=list(engine.seats),
        context={
            "source_ref": lonis.ref,
            "source_logical_object_id": lonis.logical_object_id,
            "lonis_x": x_value,
            "target_player": target_opponent,
            "sacrificed_clues": tuple(sacrificed_refs),
        },
    )
    engine.state.stack.append(item)
    engine._log(
        seat,
        "ability.activate",
        f"{seat} activated {LONIS_NAME} sacrificing {x_value} Clue(s) targeting {target_opponent}.",
        {
            "player": seat,
            "source": lonis.ref,
            "stack": stack_ref,
            "target_player": target_opponent,
            "x_value": x_value,
            "sacrificed_clues": sacrificed_refs,
        },
    )
    return item


def bind_lonis_reveal_put(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Lonis's activated ability resolution payload and revalidate target opponent (CR 608.2b)."""
    if item.kind != "activated_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Lonis reveal-and-put requires a resolving activated ability")
    if raw_effect.get("p2_b1_24_version") != 1:
        raise ValueError("Lonis effect requires p2_b1_24_version == 1")
    x_value = item.context.get("lonis_x")
    if type(x_value) is not int or x_value < 0:
        raise ValueError("Lonis activation requires nonnegative integer lonis_x")
    target_player = item.context.get("target_player")
    if type(target_player) is not str or not target_player:
        if item.targets and type(item.targets[0]) is str and item.targets[0]:
            target_player = item.targets[0]
        else:
            raise ValueError("Lonis activation requires a target opponent seat")

    active_seats = _active_seat_set(host)
    fizzled = target_player == item.controller or target_player not in active_seats
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["x_value"] = x_value
    bound["target_player"] = target_player
    bound["_fizzled"] = fizzled
    return bound


@dataclass(frozen=True, slots=True)
class LonisRevealPutIntent:
    actor: str
    stack_ref: str
    target_player: str
    x_value: int
    revealed_refs: tuple[str, ...]
    revealed_logical_ids: tuple[str, ...]
    chosen_ref: str | None
    chosen_logical_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_player, self.reason)
        ):
            raise SemanticNodeError("Lonis reveal-put intent requires nonempty identities")
        if type(self.x_value) is not int or self.x_value < 0:
            raise SemanticNodeError("Lonis x_value must be a nonnegative integer")
        if len(self.revealed_refs) != len(self.revealed_logical_ids):
            raise SemanticNodeError("Lonis revealed refs and logical ids must align")
        if (self.chosen_ref is None) != (self.chosen_logical_id is None):
            raise SemanticNodeError("Lonis chosen_ref and chosen_logical_id must both be set or both None")
        if self.chosen_ref is not None and self.chosen_ref not in self.revealed_refs:
            raise SemanticNodeError("Lonis chosen_ref must be one of the revealed cards")


def execute_lonis_reveal_put_intent(sink: Any, intent: LonisRevealPutIntent) -> dict[str, Any]:
    """Put the chosen nonland permanent (MV <= X) onto the battlefield under actor's control,
    then put the remaining revealed cards on the bottom of target opponent's library in random order.
    """
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Lonis reveal-put requires its current resolving stack item")

    active_seats = _active_seat_set(sink)
    if intent.target_player == intent.actor or intent.target_player not in active_seats:
        sink._log(
            intent.actor,
            "ability.fizzled",
            f"{LONIS_NAME}'s ability fizzled because {intent.target_player} is no longer an active opponent.",
            {"player": intent.actor, "target_player": intent.target_player, "stack": intent.stack_ref},
        )
        return {"fizzled": True, "put_ref": None, "bottom_count": 0}

    expected_by_ref = dict(zip(intent.revealed_refs, intent.revealed_logical_ids))
    put_ref: str | None = None
    put_object_id: str | None = None

    if intent.chosen_ref is not None:
        chosen = _find_card_by_ref(sink, intent.chosen_ref)
        if (
            chosen is not None
            and chosen.zone == "library"
            and chosen.owner == intent.target_player
            and chosen.logical_object_id == intent.chosen_logical_id
        ):
            data = sink._effective_card_data(chosen)
            types, _ = _card_types_and_subtypes(sink, chosen)
            mv_raw = data.get("mana_value", data.get("cmc", 0))
            mv = int(mv_raw) if isinstance(mv_raw, (int, float)) else 0
            if _is_nonland_permanent_types(types) and mv <= intent.x_value:
                from ..zone_transitions import ZoneTransitionOwner
                from ..zone_trigger_events import ZoneTransitionKind
                from .entry_admission import creature_card_entry_is_prohibited

                if not creature_card_entry_is_prohibited(sink, chosen, face_down=False):
                    owner = ZoneTransitionOwner(sink)
                    moved = owner.move_card(
                        chosen.object_id,
                        "battlefield",
                        controller=intent.actor,
                        tapped=False,
                        reason=intent.reason,
                        semantic_events=True,
                        transition_kind=ZoneTransitionKind.ORDINARY,
                    )
                    if moved is not None and moved.zone == "battlefield" and moved.controller == intent.actor:
                        put_ref = moved.ref
                        put_object_id = moved.object_id

    # Gather remaining revealed cards still in target opponent's library.
    player_state = sink.state.players.get(intent.target_player)
    bottom_count = 0
    if player_state is not None:
        library = list(player_state.zones["library"])
        bottom_ids: list[str] = []
        for ref in intent.revealed_refs:
            card = _find_card_by_ref(sink, ref)
            if (
                card is None
                or card.object_id == put_object_id
                or card.zone != "library"
                or card.owner != intent.target_player
                or card.logical_object_id != expected_by_ref[ref]
            ):
                continue
            if card.object_id in library:
                bottom_ids.append(card.object_id)

        if bottom_ids:
            bottom_set = set(bottom_ids)
            remaining = [oid for oid in library if oid not in bottom_set]
            shuffle_seed = _deterministic_shuffle_key(
                sink,
                stack_ref=intent.stack_ref,
                target_player=intent.target_player,
                x_value=intent.x_value,
                bottom_ids=bottom_ids,
            )
            shuffled = list(bottom_ids)
            random.Random(shuffle_seed).shuffle(shuffled)
            # In PlayerState.zones["library"], index 0 is the bottom and index -1 is the top.
            player_state.zones["library"] = [*shuffled, *remaining]
            bottom_count = len(shuffled)

    sink._log(
        intent.actor,
        "lonis.reveal_put",
        f"{intent.target_player} revealed {len(intent.revealed_refs)} card(s) for {LONIS_NAME}; "
        f"{intent.actor} put {put_ref or 'nothing'} onto the battlefield; {bottom_count} bottomed randomly.",
        {
            "player": intent.actor,
            "target_player": intent.target_player,
            "x_value": intent.x_value,
            "revealed_refs": list(intent.revealed_refs),
            "put_ref": put_ref,
            "bottom_count": bottom_count,
        },
    )
    return {
        "fizzled": False,
        "revealed_refs": intent.revealed_refs,
        "put_ref": put_ref,
        "bottom_count": bottom_count,
    }


# ---------------------------------------------------------------------------
# 2. Serene Sleuth — Beginning of combat investigate per goaded, then ungoad
# ---------------------------------------------------------------------------


def bind_serene_sleuth_combat(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Serene Sleuth's beginning-of-combat trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Serene Sleuth trigger requires a resolving triggered ability")
    if raw_effect.get("p2_b1_24_version") != 1:
        raise ValueError("Serene Sleuth effect requires p2_b1_24_version == 1")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class SereneSleuthCombatIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Serene Sleuth combat intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class SereneSleuthCombatHandler:
    operation: str = SERENE_SLEUTH_OP
    handler_id: str = SERENE_SLEUTH_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword_action.investigate"
    rule_references: tuple[str, ...] = ("507.1", "603.2", "701.15", "701.16a")
    capability_dependencies: tuple[str, ...] = SERENE_SLEUTH_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Serene Sleuth combat trigger requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = SereneSleuthCombatIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_serene_sleuth_combat_intent(sink: Any, intent: SereneSleuthCombatIntent) -> dict[str, Any]:
    """Investigate once for each goaded creature ``actor`` controls, then ungoad all creatures ``actor`` controls."""
    from ..effect_runtime.objects_stack_and_tokens import _record_and_dispatch_investigate
    from ..fixed_token_production import clue_token_effect
    from ..token_creation import create_tokens
    from .combat_metadata import active_goading_players

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Serene Sleuth combat trigger requires its current resolving stack item")

    controlled_creatures: list[Any] = []
    goaded_creatures: list[Any] = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        types, _ = _card_types_and_subtypes(sink, card)
        if "creature" not in types:
            continue
        controlled_creatures.append(card)
        if active_goading_players(sink, card):
            goaded_creatures.append(card)

    goaded_count = len(goaded_creatures)
    created_refs: tuple[str, ...] = ()
    if goaded_count > 0:
        clue = clue_token_effect(goaded_count)
        created_refs = tuple(
            create_tokens(
                sink,
                intent.actor,
                name=str(clue["name"]),
                quantity=goaded_count,
                tapped=False,
                characteristics=dict(clue["characteristics"]),
                reason=f"{intent.reason} (investigate)",
            )
        )
        _record_and_dispatch_investigate(
            sink,
            controller=intent.actor,
            count=goaded_count,
            reason=f"{intent.reason} (investigate)",
        )

    # Clear timed goad designations on every creature controlled by intent.actor.
    ungoaded_refs: list[str] = []
    for card in controlled_creatures:
        if card.goaded_by:
            card.goaded_by.clear()
            ungoaded_refs.append(card.ref)
            sink._log(
                intent.actor,
                "permanent.goad.expire",
                f"{card.ref} is no longer goaded ({SERENE_SLEUTH_NAME}).",
                {"player": intent.actor, "card": card.ref, "reason": intent.reason},
            )

    return {
        "goaded_count": goaded_count,
        "clues_created": created_refs,
        "ungoaded_refs": tuple(ungoaded_refs),
    }


# ---------------------------------------------------------------------------
# Dispatcher & binding entrypoints
# ---------------------------------------------------------------------------

P2_B1_24_INTENT_TYPES = (LonisRevealPutIntent, SereneSleuthCombatIntent)


def execute_p2_b1_24_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, LonisRevealPutIntent):
        return intent.actor, execute_lonis_reveal_put_intent(sink, intent)
    if isinstance(intent, SereneSleuthCombatIntent):
        return intent.actor, execute_serene_sleuth_combat_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_24 intent {type(intent).__name__}")


def bind_p2_b1_24_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == LONIS_OP:
        return bind_lonis_reveal_put(host, item, raw_effect)
    if op == SERENE_SLEUTH_OP:
        return bind_serene_sleuth_combat(host, item, raw_effect)
    return None


# === p2_b4_28_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

EVER_AFTER_ORACLE_ID = "86be501c-6f05-4ce0-adb0-7adb135bfb93"
EVER_AFTER_NAME = "Ever After"
EVER_AFTER_CAPABILITY = "spell.ever_after.return_two_black_zombies_self_bottom"
EVER_AFTER_TEMPLATE_ID = "p2-b4-28-ever-after-v1"
EVER_AFTER_OP = "p2_b4_28_ever_after"
EVER_AFTER_HANDLER_ID = "choice.p2_b4_28.ever_after.v1"
EVER_AFTER_EVENT = "p2.b4_28.ever_after.resolved"
EVER_AFTER_STATS_KEY = "p2_b4_28_ever_after_riders"
EVER_AFTER_ANNOTATION = "p2_b4_28_ever_after"

NASCENT_METAMORPH_ORACLE_ID = "68f34b1c-e06b-4859-b7c0-62148341e38c"
NASCENT_METAMORPH_NAME = "Nascent Metamorph"
NASCENT_METAMORPH_CAPABILITY = (
    "trigger.nascent_metamorph.attack_or_block_reveal_copy_eot"
)
NASCENT_METAMORPH_TEMPLATE_ID = "p2-b4-28-nascent-metamorph-v1"
NASCENT_METAMORPH_OP = "p2_b4_28_nascent_metamorph"
NASCENT_METAMORPH_HANDLER_ID = "choice.p2_b4_28.nascent_metamorph.v1"
NASCENT_METAMORPH_EVENT = "p2.b4_28.nascent_metamorph.resolved"
NASCENT_METAMORPH_STATS_KEY = "p2_b4_28_nascent_metamorph_riders"
NASCENT_METAMORPH_ANNOTATION = "p2_b4_28_nascent_metamorph"

P2_B4_28_ORACLE_IDS: dict[str, str] = {
    EVER_AFTER_NAME: EVER_AFTER_ORACLE_ID,
    NASCENT_METAMORPH_NAME: NASCENT_METAMORPH_ORACLE_ID,
}

P2_B4_28_OPS: frozenset[str] = frozenset(
    {
        EVER_AFTER_OP,
        NASCENT_METAMORPH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _card_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
    if db is not None:
        oracle_id = getattr(card, "oracle_id", None)
        if oracle_id and hasattr(db, "get"):
            try:
                rec = db.get(oracle_id)
                if rec is not None:
                    return {
                        "name": getattr(rec, "name", ""),
                        "oracle_id": getattr(rec, "oracle_id", oracle_id),
                        "type_line": getattr(rec, "type_line", ""),
                        "mana_cost": getattr(rec, "mana_cost", ""),
                        "oracle_text": getattr(rec, "oracle_text", ""),
                        "power": getattr(rec, "power", None),
                        "toughness": getattr(rec, "toughness", None),
                        "colors": tuple(getattr(rec, "colors", ()) or ()),
                    }
            except Exception:
                pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        return ann
    return {}


def _card_type_line(host_or_query: Any, card: Any) -> str:
    data = _card_data(host_or_query, card)
    tl = data.get("type_line")
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    data = _card_data(host_or_query, card)
    raw = data.get("colors")
    if isinstance(raw, (list, tuple, set, frozenset)):
        return tuple(str(c) for c in raw if c)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw = ann.get("colors")
        if isinstance(raw, (list, tuple, set, frozenset)):
            return tuple(str(c) for c in raw if c)
    return ()


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types














def _remove_from_all_zones(state: Any, player_id: str, card: Any) -> None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None) or {}
    obj_id = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    for zlist in zones.values():
        if isinstance(zlist, list):
            for tok in (obj_id, ref):
                while tok and tok in zlist:
                    zlist.remove(tok)


def _move_card_to_battlefield(sink: Any, card: Any, controller: str) -> Any:
    """Move ``card`` from graveyard to battlefield under ``controller``."""
    state = _resolve_state(sink)
    old_ref = str(getattr(card, "ref", "") or "")
    old_obj_id = str(getattr(card, "object_id", "") or "")
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        moved = move_fn(card.object_id, "battlefield", controller=controller)
        if moved is not None and hasattr(moved, "object_id"):
            return moved
        found = _card_by_ref(sink, old_ref) or _card_by_object_id_or_ref(sink, old_obj_id)
        if found is not None:
            return found
        return card
    owner = _card_owner(card)
    _remove_from_all_zones(state, owner, card)
    _remove_from_all_zones(state, controller, card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if card.object_id not in bf:
            bf.append(card.object_id)
    card.zone = "battlefield"
    card.controller = controller
    return card


def _move_card_to_bottom_of_library(sink: Any, card: Any) -> bool:
    """Put ``card`` on the bottom (index -1) of its owner's library."""
    state = _resolve_state(sink)
    owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    owner_state = players.get(owner)
    if owner_state is None:
        return False
    old_ref = str(getattr(card, "ref", "") or "")
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "library", controller=owner)
        moved = _card_by_ref(sink, old_ref) or card
    else:
        _remove_from_all_zones(state, _card_controller(card), card)
        _remove_from_all_zones(state, owner, card)
        card.zone = "library"
        card.controller = owner
        moved = card
    lib = owner_state.zones.setdefault("library", [])
    obj_id = str(getattr(moved, "object_id", "") or "")
    ref = str(getattr(moved, "ref", "") or "")
    # Ensure exact bottom placement (top is index 0, bottom is index -1).
    for tok in (obj_id, ref):
        while tok and tok in lib:
            lib.remove(tok)
    if obj_id:
        lib.append(obj_id)
    elif ref:
        lib.append(ref)
    return True


def _deterministic_seed(state: Any, source_ref: str, target_opponent: str, reveal_count: int) -> int:
    cfg = getattr(state, "config", None)
    base_seed = getattr(cfg, "seed", 0)
    if not isinstance(base_seed, int):
        base_seed = 0
    turn_seq = _current_turn_sequence(state)
    events = getattr(state, "events", None)
    event_len = len(events) if isinstance(events, list) else 0
    # Deterministic integer hash independent of Python's PYTHONHASHSEED.
    acc = (base_seed * 1_000_003 + turn_seq * 97 + event_len * 31 + reveal_count * 17) & 0xFFFFFFFF
    for ch in f"{source_ref}|{target_opponent}":
        acc = ((acc * 131) + ord(ch)) & 0xFFFFFFFF
    return acc


# ---------------------------------------------------------------------------
# Queries: Ever After
# ---------------------------------------------------------------------------

def legal_ever_after_targets(host_or_query: Any, actor: str) -> tuple[Any, ...]:
    """Return creature cards currently in ``actor``'s graveyard."""
    state = _resolve_state(host_or_query)
    targets = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "graveyard"
        and _card_owner(card) == actor
        and _is_creature(host_or_query, card)
    ]
    targets.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(targets)


def ever_after_riders_for_permanent(
    host_or_query: Any,
    card_ref: str,
) -> tuple[dict[str, Any], ...]:
    """Return active Ever After riders for the exact permanent matching
    ``card_ref`` (CR 400.7: matches both ``card_ref`` and ``object_id`` while
    on the battlefield).
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return ()
    obj_id = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)
    active: list[dict[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(EVER_AFTER_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("card_ref") != card.ref:
                continue
            if entry.get("object_id") != obj_id:
                continue
            active.append(dict(entry))
    return tuple(active)


def ever_after_effective_colors(host_or_query: Any, card_ref: str) -> tuple[str, ...]:
    """Return effective colors for ``card_ref`` including Ever After's Layer 5
    black color addition.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return ()
    colors = list(_card_colors(host_or_query, card))
    riders = ever_after_riders_for_permanent(host_or_query, card_ref)
    for rider in riders:
        for c in rider.get("add_colors") or ():
            cs = str(c)
            if cs and cs not in colors:
                colors.append(cs)
    return tuple(colors)


def ever_after_effective_subtypes(host_or_query: Any, card_ref: str) -> tuple[str, ...]:
    """Return effective subtypes for ``card_ref`` including Ever After's Layer 4
    Zombie subtype addition.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return ()
    tl = _card_type_line(host_or_query, card)
    _types, subtypes, _supertypes = type_parts(tl) if tl else ((), (), ())
    out = list(subtypes)
    riders = ever_after_riders_for_permanent(host_or_query, card_ref)
    for rider in riders:
        for st in rider.get("add_subtypes") or ():
            st_lower = str(st).strip().lower()
            if st_lower and st_lower not in out:
                out.append(st_lower)
    return tuple(out)


# ---------------------------------------------------------------------------
# Queries: Nascent Metamorph
# ---------------------------------------------------------------------------

def legal_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return in-game opponent seats for ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    opps = [
        str(seat)
        for seat, pstate in players.items()
        if str(seat) != actor and bool(getattr(pstate, "in_game", True))
    ]
    opps.sort()
    return tuple(opps)


def nascent_metamorph_copy_rider(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return the most recent active Nascent Metamorph copy rider on
    ``card_ref`` (CR 400.7: matches both ``source_ref`` and ``object_id`` while
    on the battlefield for the given or current turn sequence).
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return None
    obj_id = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    latest: dict[str, Any] | None = None
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(NASCENT_METAMORPH_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("source_ref") != card.ref:
                continue
            if entry.get("object_id") != obj_id:
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            latest = dict(entry)
    return latest


def clear_expired_nascent_metamorph_riders(
    state: Any,
    *,
    current_turn_sequence: int,
) -> int:
    """Remove Nascent Metamorph copy riders from earlier turns across all players."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(NASCENT_METAMORPH_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept = [
            e
            for e in entries
            if isinstance(e, Mapping) and e.get("turn_sequence") == current_turn_sequence
        ]
        removed += len(entries) - len(kept)
        stats[NASCENT_METAMORPH_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EverAfterIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class NascentMetamorphIntent:
    actor: str
    source_ref: str
    target_opponent: str
    turn_sequence: int


P2_B4_28_INTENT_TYPES: tuple[type, ...] = (
    EverAfterIntent,
    NascentMetamorphIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_28_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_28_OPS:
        return None
    if raw_effect.get("p2_b4_28_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_28_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    ctx = getattr(item, "context", None) or {}
    if op == EVER_AFTER_OP:
        if "target_refs" not in bound and "target_refs" in ctx:
            bound["target_refs"] = tuple(str(r) for r in ctx["target_refs"])
    elif op == NASCENT_METAMORPH_OP:
        if "target_opponent" not in bound and "target_opponent" in ctx:
            bound["target_opponent"] = str(ctx["target_opponent"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_ever_after(
    sink: Any,
    intent: EverAfterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    returned_cards: list[Any] = []
    seen_refs: set[str] = set()

    for ref in intent.target_refs[:2]:
        if not ref or ref in seen_refs:
            continue
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "graveyard":
            continue
        if _card_owner(card) != intent.actor:
            continue
        if not _is_creature(sink, card):
            continue
        seen_refs.add(ref)
        moved = _move_card_to_battlefield(sink, card, intent.actor)
        returned_cards.append(moved)

    returned_refs = tuple(str(c.ref) for c in returned_cards)

    # Apply Layer 4 (Zombie subtype) and Layer 5 (black color) continuous effects
    # on full hosts when available.
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if returned_cards and source_card is not None:
        try:
            from ..continuous_effect_state import create_resolution_continuous_effect

            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=returned_cards,
                layer=Layer.TYPE,
                sublayer="4",
                operations=(
                    ContinuousOperation(op="add_subtype", value="Zombie"),
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=returned_cards,
                layer=Layer.COLOR,
                sublayer="5",
                operations=(
                    ContinuousOperation(op="add_color", value="B"),
                ),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
        except Exception:
            # CR 400.7-aware riders below remain authoritative even on minimal hosts.
            pass

    annotations = _ensure_annotations_list(state)
    players = getattr(state, "players", None) or {}
    actor_state = players.get(intent.actor)
    for card in returned_cards:
        rider = {
            "source_ref": intent.source_ref,
            "card_ref": str(card.ref),
            "object_id": str(getattr(card, "object_id", "") or ""),
            "controller": _card_controller(card) or intent.actor,
            "granted_by": intent.actor,
            "add_colors": ["B"],
            "add_subtypes": ["Zombie"],
            "in_addition_to_other_colors_and_types": True,
            "turn_sequence": intent.turn_sequence,
        }
        if actor_state is not None:
            entries = _ensure_stats_list(actor_state, EVER_AFTER_STATS_KEY)
            entries.append(rider)
        annotations.append({"kind": EVER_AFTER_ANNOTATION, **rider})

    # Put Ever After on the bottom of its owner's library.
    put_on_bottom = False
    if source_card is not None:
        put_on_bottom = _move_card_to_bottom_of_library(sink, source_card)

    details = {
        "source_ref": intent.source_ref,
        "target_refs": intent.target_refs,
        "returned_refs": returned_refs,
        "put_on_bottom": put_on_bottom,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        EVER_AFTER_EVENT,
        f"{EVER_AFTER_NAME}: returned {len(returned_refs)} creature(s) as black Zombies; put on bottom={put_on_bottom}",
        details,
    )
    return intent.actor, details


def _execute_nascent_metamorph(
    sink: Any,
    intent: NascentMetamorphIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    opp_state = players.get(intent.target_opponent)
    revealed_cards: list[Any] = []
    copied_card: Any | None = None

    if opp_state is not None and bool(getattr(opp_state, "in_game", True)):
        lib = opp_state.zones.setdefault("library", [])
        revealed_tokens: list[str] = []
        # Reveal from the top (index 0) until a creature card is revealed.
        while lib:
            top_tok = lib.pop(0)
            revealed_tokens.append(top_tok)
            card = _card_by_object_id_or_ref(sink, str(top_tok))
            if card is None:
                continue
            revealed_cards.append(card)
            if _is_creature(sink, card):
                copied_card = card
                break

        # Put all revealed cards on the bottom of that player's library in a random order.
        if revealed_tokens:
            seed = _deterministic_seed(
                state,
                intent.source_ref,
                intent.target_opponent,
                len(revealed_tokens),
            )
            rng = random.Random(seed)
            shuffled = list(revealed_tokens)
            rng.shuffle(shuffled)
            lib.extend(shuffled)

    revealed_refs = tuple(str(c.ref) for c in revealed_cards)
    copied_ref = str(copied_card.ref) if copied_card is not None else ""
    copied_data = _card_data(sink, copied_card) if copied_card is not None else {}

    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if (
        copied_card is not None
        and source_card is not None
        and _on_battlefield(source_card)
    ):
        # Attempt Layer 1 copy effect on full hosts when available.
        try:
            from ..continuous_effect_state import create_resolution_continuous_effect

            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=(source_card,),
                layer=Layer.COPY,
                sublayer="1a",
                operations=(
                    ContinuousOperation(
                        op="copy_characteristics",
                        value=copied_ref,
                    ),
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        except Exception:
            pass

        rider = {
            "source_ref": str(source_card.ref),
            "object_id": str(getattr(source_card, "object_id", "") or ""),
            "controller": _card_controller(source_card) or intent.actor,
            "target_opponent": intent.target_opponent,
            "copied_ref": copied_ref,
            "copied_name": str(
                copied_data.get("name")
                or getattr(copied_card, "printed_name", "")
                or ""
            ),
            "copied_oracle_id": str(
                copied_data.get("oracle_id")
                or getattr(copied_card, "oracle_id", "")
                or ""
            ),
            "copied_type_line": _card_type_line(sink, copied_card),
            "copied_mana_cost": str(copied_data.get("mana_cost") or ""),
            "copied_power": copied_data.get("power"),
            "copied_toughness": copied_data.get("toughness"),
            "copied_colors": list(_card_colors(sink, copied_card)),
            "copied_oracle_text": str(copied_data.get("oracle_text") or ""),
            "until_end_of_turn": True,
            "turn_sequence": intent.turn_sequence,
        }
        actor_state = players.get(intent.actor)
        if actor_state is not None:
            entries = _ensure_stats_list(actor_state, NASCENT_METAMORPH_STATS_KEY)
            entries.append(rider)
        annotations = _ensure_annotations_list(state)
        annotations.append({"kind": NASCENT_METAMORPH_ANNOTATION, **rider})

    details = {
        "source_ref": intent.source_ref,
        "target_opponent": intent.target_opponent,
        "revealed_refs": revealed_refs,
        "revealed_count": len(revealed_refs),
        "copied_ref": copied_ref,
        "copied_name": str(copied_data.get("name") or ""),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        NASCENT_METAMORPH_EVENT,
        f"{NASCENT_METAMORPH_NAME}: revealed {len(revealed_refs)} card(s) from {intent.target_opponent}; copied={copied_ref or 'none'}",
        details,
    )
    return intent.actor, details


def execute_p2_b4_28_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EverAfterIntent):
        return _execute_ever_after(sink, intent)
    if isinstance(intent, NascentMetamorphIntent):
        return _execute_nascent_metamorph(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_28 intent: {type(intent).__name__}")


__all__ = [
    "LONIS_CAPABILITY",
    "LONIS_HANDLER_ID",
    "LONIS_NAME",
    "LONIS_OP",
    "LONIS_ORACLE_ID",
    "LONIS_RUNTIME_DEPS",
    "LONIS_TEMPLATE_ID",
    "P2_B1_24_CAPABILITIES",
    "P2_B1_24_INTENT_TYPES",
    "P2_B1_24_OPS",
    "SERENE_SLEUTH_CAPABILITY",
    "SERENE_SLEUTH_HANDLER_ID",
    "SERENE_SLEUTH_NAME",
    "SERENE_SLEUTH_OP",
    "SERENE_SLEUTH_ORACLE_ID",
    "SERENE_SLEUTH_RUNTIME_DEPS",
    "SERENE_SLEUTH_TEMPLATE_ID",
    "LonisRevealPutIntent",
    "SereneSleuthCombatHandler",
    "SereneSleuthCombatIntent",
    "activate_lonis_ability",
    "bind_lonis_reveal_put",
    "bind_p2_b1_24_effect",
    "bind_serene_sleuth_combat",
    "controlled_clue_artifacts",
    "execute_lonis_reveal_put_intent",
    "execute_p2_b1_24_intent",
    "execute_serene_sleuth_combat_intent",
    "is_clue_artifact",
    "scoped_lonis_revealed_library",
    "scoped_lonis_revealed_refs",
]
