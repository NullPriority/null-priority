"""Stage B real runtime handlers, activation helper, and intents for P2 Batch 1 ``p2-sb-14`` (``p2-b1-24``).

Cards covered (``keyword_action.investigate``):
1. Lonis, Cryptozoologist (``0ee06ed0-717a-4bfa-b634-d00e013c1f16``, MH2)
   - Node 0: ``Whenever another nontoken creature you control enters, investigate.``
     (already compiled via ``fixed-typed-effect-creature-entry-trigger-v1``).
   - Node 1: ``{T}, Sacrifice X Clues: Target opponent reveals the top X cards of
     their library. You may put a nonland permanent card with mana value X or less
     from among them onto the battlefield under your control. That player puts the
     rest on the bottom of their library in a random order.``
     Wired via ``activate_lonis_ability``, ``bind_lonis_reveal_put``,
     ``LonisRevealPutChoiceHandler`` (in ``p2_b1_24_choices``), and
     ``LonisRevealPutIntent`` / ``execute_lonis_reveal_put_intent``.
2. Serene Sleuth (``b0d639cb-71d4-454f-9dd6-89cd7a59b702``, MKC)
   - Node 0: ``When this creature enters, investigate.``
     (already compiled via ``investigate-fixed-v1``).
   - Node 1: ``At the beginning of combat on your turn, investigate for each
     goaded creature you control. Then each creature you control is no longer
     goaded.``
     Wired via ``bind_serene_sleuth_combat``, ``SereneSleuthCombatHandler``, and
     ``SereneSleuthCombatIntent`` / ``execute_serene_sleuth_combat_intent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import random
from typing import Any, Mapping, Sequence

from ..errors import GameRuleError
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
    from ..model import StackItem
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
