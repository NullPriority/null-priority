"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-125`` (``p2-b4-05``).

Cards covered:
1. Sinister Waltz (``36a7d1a6-4eb8-4ddc-942c-00fd2acbf2ee``, SLD/DSC/AFC)
   - ``Choose three target creature cards in your graveyard. Return two of
     them at random to the battlefield and put the other on the bottom of your
     library.``

2. Sudden Salvation (``a5b0f351-5536-41ec-aa09-1e5344a0effb``, VOC)
   - ``Choose up to three target permanent cards in graveyards that were put
     there from the battlefield this turn. Return them to the battlefield
     tapped under their owners' control. You draw a card for each opponent who
     controls one or more of those permanents.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.random_selection import sample_identity_rows
from ..turn_history import current_turn_history_events
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SINISTER_WALTZ_ORACLE_ID = "36a7d1a6-4eb8-4ddc-942c-00fd2acbf2ee"
SINISTER_WALTZ_NAME = "Sinister Waltz"
SINISTER_WALTZ_CAPABILITY = "spell.sinister_waltz.three_targets_random_reanimate_bottom"
SINISTER_WALTZ_TEMPLATE_ID = "p2-b4-05-sinister-waltz-v1"
SINISTER_WALTZ_OP = "p2_b4_05_sinister_waltz"
SINISTER_WALTZ_HANDLER_ID = "choice.p2_b4_05.sinister_waltz.v1"
SINISTER_WALTZ_EVENT = "p2.b4_05.sinister_waltz.resolved"

SUDDEN_SALVATION_ORACLE_ID = "a5b0f351-5536-41ec-aa09-1e5344a0effb"
SUDDEN_SALVATION_NAME = "Sudden Salvation"
SUDDEN_SALVATION_CAPABILITY = (
    "spell.sudden_salvation.return_died_permanents_tapped_draw_per_opponent"
)
SUDDEN_SALVATION_TEMPLATE_ID = "p2-b4-05-sudden-salvation-v1"
SUDDEN_SALVATION_OP = "p2_b4_05_sudden_salvation"
SUDDEN_SALVATION_HANDLER_ID = "choice.p2_b4_05.sudden_salvation.v1"
SUDDEN_SALVATION_EVENT = "p2.b4_05.sudden_salvation.resolved"

PERMANENT_CARD_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)

P2_B4_05_ORACLE_IDS: dict[str, str] = {
    SINISTER_WALTZ_NAME: SINISTER_WALTZ_ORACLE_ID,
    SUDDEN_SALVATION_NAME: SUDDEN_SALVATION_ORACLE_ID,
}

P2_B4_05_OPS: frozenset[str] = frozenset(
    {
        SINISTER_WALTZ_OP,
        SUDDEN_SALVATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_physical_card(card: Any) -> bool:
    return (
        card is not None
        and bool(getattr(card, "is_card_object", True))
        and not bool(getattr(card, "is_token", False))
    )


def is_creature_card(host: Any, card: Any) -> bool:
    if not _is_physical_card(card):
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_permanent_card(host: Any, card: Any) -> bool:
    if not _is_physical_card(card):
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return bool(PERMANENT_CARD_TYPES.intersection(types))


def _card_owner(card: Any) -> str | None:
    owner = getattr(card, "owner", None)
    if isinstance(owner, str) and owner:
        return owner
    controller = getattr(card, "controller", None)
    if isinstance(controller, str) and controller:
        return controller
    return None


def _game_seed(host: Any) -> Any:
    config = getattr(host, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    state = getattr(host, "state", None)
    if state is not None:
        cfg = getattr(state, "config", None)
        if cfg is not None and getattr(cfg, "seed", None) is not None:
            return cfg.seed
        seed = getattr(state, "seed", None)
        if seed is not None:
            return seed
    return 0


def _turn_sequence(host: Any) -> int:
    state = getattr(host, "state", None)
    return int(getattr(state, "turn_sequence", 0) or 0)


def _emit_log(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _record_annotation(sink: Any, entry: dict[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is not None and isinstance(getattr(state, "annotations", None), list):
        state.annotations.append(entry)


def _logical_incarnation(card: Any) -> str:
    lid = getattr(card, "logical_object_id", None)
    if isinstance(lid, str) and lid:
        return lid
    oid = getattr(card, "object_id", None)
    return str(oid) if oid is not None else ""


def _graveyard_from_battlefield_incarnations_this_turn(host: Any) -> frozenset[str]:
    state = getattr(host, "state", None)
    if state is None:
        return frozenset()
    history = getattr(state, "turn_history", None)
    if history is None:
        return frozenset()
    turn_seq = _turn_sequence(host)
    eligible: set[str] = set()
    try:
        events = current_turn_history_events(
            history,
            turn_sequence=turn_seq,
            kind="card_arrived_graveyard",
        )
    except Exception:
        events = ()
    for event in events:
        event_turn = getattr(event, "turn_sequence", None)
        if event_turn is not None and event_turn != turn_seq:
            continue
        if getattr(event, "origin", None) != "battlefield":
            continue
        inc = getattr(event, "object_incarnation", None)
        if isinstance(inc, str) and inc:
            eligible.add(inc)
    return frozenset(eligible)


def sinister_waltz_legal_refs(host: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creature cards in ``controller``'s graveyard."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for card in state.cards.values():
        if (
            getattr(card, "zone", None) == "graveyard"
            and _card_owner(card) == controller
            and is_creature_card(host, card)
            and isinstance(getattr(card, "ref", None), str)
            and card.ref
        ):
            refs.append(card.ref)
    return tuple(sorted(refs))


def sudden_salvation_legal_refs(host: Any) -> tuple[str, ...]:
    """Return refs of permanent cards in any graveyard put there from the battlefield this turn."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    eligible_incarnations = _graveyard_from_battlefield_incarnations_this_turn(host)
    if not eligible_incarnations:
        return ()
    refs: list[str] = []
    for card in state.cards.values():
        if (
            getattr(card, "zone", None) == "graveyard"
            and is_permanent_card(host, card)
            and _logical_incarnation(card) in eligible_incarnations
            and isinstance(getattr(card, "ref", None), str)
            and card.ref
        ):
            refs.append(card.ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SinisterWaltzIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    reason: str = "sinister_waltz"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("SinisterWaltzIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("SinisterWaltzIntent requires a valid source_ref")
        if (
            type(self.target_refs) is not tuple
            or len(self.target_refs) > 3
            or len(set(self.target_refs)) != len(self.target_refs)
            or any(type(r) is not str or not r for r in self.target_refs)
        ):
            raise SemanticNodeError(
                "SinisterWaltzIntent requires up to three distinct target refs"
            )


@dataclass(frozen=True, slots=True)
class SuddenSalvationIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    reason: str = "sudden_salvation"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("SuddenSalvationIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("SuddenSalvationIntent requires a valid source_ref")
        if (
            type(self.target_refs) is not tuple
            or len(self.target_refs) > 3
            or len(set(self.target_refs)) != len(self.target_refs)
            or any(type(r) is not str or not r for r in self.target_refs)
        ):
            raise SemanticNodeError(
                "SuddenSalvationIntent requires up to three distinct target refs"
            )


P2_B4_05_INTENT_TYPES = (
    SinisterWaltzIntent,
    SuddenSalvationIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_sinister_waltz_intent(
    sink: Any, intent: SinisterWaltzIntent
) -> tuple[str, dict[str, Any]]:
    turn_seq = _turn_sequence(sink)
    legal_cards: list[Any] = []
    for ref in intent.target_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "graveyard"
            and _card_owner(card) == intent.actor
            and is_creature_card(sink, card)
        ):
            legal_cards.append(card)

    returned_refs: list[str] = []
    bottom_ref: str | None = None

    if legal_cards:
        rows = [
            {
                "object_id": str(card.object_id),
                "ref": str(card.ref),
            }
            for card in legal_cards
        ]
        chosen_rows = sample_identity_rows(
            rows,
            2,
            seed=_game_seed(sink),
            instruction_key=f"{intent.source_ref}|sinister_waltz|{turn_seq}",
            namespace="sinister-waltz",
            seat=intent.actor,
        )
        chosen_ids = {row["object_id"] for row in chosen_rows}
        cards_by_oid = {str(card.object_id): card for card in legal_cards}

        for row in chosen_rows:
            card = cards_by_oid[row["object_id"]]
            moved = sink.move_card(
                card.object_id,
                "battlefield",
                controller=intent.actor,
                reason="sinister_waltz",
            )
            moved_ref = getattr(moved, "ref", None) or row["ref"]
            returned_refs.append(str(moved_ref))

        remaining = [card for card in legal_cards if str(card.object_id) not in chosen_ids]
        if remaining:
            other = remaining[0]
            moved_other = sink.move_card(
                other.object_id,
                "library",
                position="bottom",
                reason="sinister_waltz",
            )
            bottom_ref = str(getattr(moved_other, "ref", None) or other.ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "target_refs": list(intent.target_refs),
        "legal_target_count": len(legal_cards),
        "returned_to_battlefield": returned_refs,
        "put_on_bottom": bottom_ref,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_05_sinister_waltz",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        SINISTER_WALTZ_EVENT,
        (
            f"{SINISTER_WALTZ_NAME}: returned {len(returned_refs)} creature(s) to the "
            f"battlefield and put {1 if bottom_ref else 0} on the bottom of library."
        ),
        details,
    )
    return intent.actor, details


def execute_sudden_salvation_intent(
    sink: Any, intent: SuddenSalvationIntent
) -> tuple[str, dict[str, Any]]:
    turn_seq = _turn_sequence(sink)
    eligible_incarnations = _graveyard_from_battlefield_incarnations_this_turn(sink)

    returned_refs: list[str] = []
    opponent_controllers: set[str] = set()

    for ref in intent.target_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "graveyard"
            or not is_permanent_card(sink, card)
            or _logical_incarnation(card) not in eligible_incarnations
        ):
            continue
        owner = _card_owner(card) or intent.actor
        moved = sink.move_card(
            card.object_id,
            "battlefield",
            controller=owner,
            tapped=True,
            reason="sudden_salvation",
        )
        moved_card = moved if moved is not None else card
        returned_refs.append(str(getattr(moved_card, "ref", None) or ref))
        final_zone = getattr(moved_card, "zone", None)
        final_controller = getattr(moved_card, "controller", None) or owner
        if final_zone == "battlefield" and final_controller != intent.actor:
            opponent_controllers.add(str(final_controller))

    draw_count = len(opponent_controllers)
    if draw_count > 0:
        sink.draw(intent.actor, draw_count, reason="sudden_salvation")

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "target_refs": list(intent.target_refs),
        "returned_to_battlefield": returned_refs,
        "opponents_controlling_returned": sorted(opponent_controllers),
        "cards_drawn": draw_count,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_05_sudden_salvation",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        SUDDEN_SALVATION_EVENT,
        (
            f"{SUDDEN_SALVATION_NAME}: returned {len(returned_refs)} permanent(s) tapped "
            f"under owners' control; {intent.actor} drew {draw_count} card(s)."
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b4_05_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SinisterWaltzIntent):
        return execute_sinister_waltz_intent(sink, intent)
    if isinstance(intent, SuddenSalvationIntent):
        return execute_sudden_salvation_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_05 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_05_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_05_OPS:
        return None
    if raw_effect.get("p2_b4_05_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_05_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound
