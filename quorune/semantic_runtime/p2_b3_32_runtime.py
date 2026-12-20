"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-92`` (``p2-b3-32``).

Cards covered:
1. Anrakyr the Traveller (``32476743-c9d4-49ca-bec2-0669c215841b``, 40K)
   - ``Lord of the Pyrrhian Legions — Whenever Anrakyr the Traveller attacks,
     you may cast an artifact spell from your hand or graveyard by paying life
     equal to its mana value rather than paying its mana cost.``
   - 2022-10-07 ruling: only payable by paying life equal to mana value; no
     other alternative costs; if the spell has ``{X}`` in its mana cost, X is 0.
   - CR 119.4: a player cannot pay more life than their current life total.
   - Hand candidates are presented with ``visibility="actor_private"``.

2. Chaos Mutation (``1a240953-26e0-429f-9663-dcfe5bc2c1c7``, 40K)
   - ``Exile any number of target creatures controlled by different players.
     For each creature exiled this way, its controller reveals cards from the
     top of their library until they reveal a creature card, puts that card
     onto the battlefield, then puts the rest on the bottom of their library
     in a random order.``
   - 2022-10-07 ruling: no two targets may be controlled by the same player.
   - CR 608.2b: if zero targets were chosen, resolves doing nothing; if one or
     more targets were chosen and all become illegal before resolution, fizzles.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..life_state import pay_life_cost
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ANRAKYR_ORACLE_ID = "32476743-c9d4-49ca-bec2-0669c215841b"
ANRAKYR_NAME = "Anrakyr the Traveller"
ANRAKYR_CAPABILITY = "trigger.anrakyr_the_traveller.attack_cast_artifact_pay_life"
ANRAKYR_TEMPLATE_ID = "p2-b3-32-anrakyr-the-traveller-attack-v1"
ANRAKYR_OP = "p2_b3_32_anrakyr_the_traveller_attack"
ANRAKYR_HANDLER_ID = "choice.p2_b3_32.anrakyr_the_traveller.v1"
ANRAKYR_EVENT = "p2.b3_32.anrakyr_the_traveller.resolved"

CHAOS_MUTATION_ORACLE_ID = "1a240953-26e0-429f-9663-dcfe5bc2c1c7"
CHAOS_MUTATION_NAME = "Chaos Mutation"
CHAOS_MUTATION_CAPABILITY = "spell.chaos_mutation.exile_creatures_different_controllers_polymorph"
CHAOS_MUTATION_TEMPLATE_ID = "p2-b3-32-chaos-mutation-v1"
CHAOS_MUTATION_OP = "p2_b3_32_chaos_mutation"
CHAOS_MUTATION_HANDLER_ID = "choice.p2_b3_32.chaos_mutation.v1"
CHAOS_MUTATION_EVENT = "p2.b3_32.chaos_mutation.resolved"

P2_B3_32_ORACLE_IDS: dict[str, str] = {
    ANRAKYR_NAME: ANRAKYR_ORACLE_ID,
    CHAOS_MUTATION_NAME: CHAOS_MUTATION_ORACLE_ID,
}

P2_B3_32_OPS: frozenset[str] = frozenset(
    {
        ANRAKYR_OP,
        CHAOS_MUTATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in host.state.cards.values() if card.ref == ref),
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
    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def is_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return "creature" in types
    return False


def is_artifact_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return "artifact" in types
    return False


def is_artifact_row(row: Any) -> bool:
    if row is None:
        return False
    types = {str(t).casefold() for t in (getattr(row, "types", None) or ())}
    if "artifact" in types:
        return True
    tl = str(getattr(row, "type_line", "") or "")
    if tl:
        parsed_types, _, _ = type_parts(tl)
        return "artifact" in parsed_types
    return False


def card_mana_value(host: Any, card: Any) -> int:
    from .p2_b2_13_runtime import _card_mana_value

    return int(_card_mana_value(host, card))


def _row_mana_value(row: Any, host: Any | None = None) -> int:
    mv = getattr(row, "mana_value", None)
    if isinstance(mv, int) and mv >= 0:
        return mv
    if host is not None:
        card = _card_by_ref(host, str(getattr(row, "ref", "")))
        if card is not None:
            return card_mana_value(host, card)
    return 0


def _emit_event(
    sink: Any,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    changed_players: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            kind,
            message,
            dict(details),
            importance=2,
            changed_players=changed_players or [],
        )


def _active_apnap_seats(host: Any, actor: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if actor in seats:
        return tuple(apnap_order(seats, actor))
    return seats


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnrakyrCastArtifactIntent:
    actor: str
    stack_ref: str
    card_ref: str | None
    expected_logical_object_id: str | None
    origin: str | None
    source_ref: str | None = None
    reason: str = ANRAKYR_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Anrakyr intent requires nonempty actor")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Anrakyr intent requires nonempty stack_ref")
        if self.origin is not None and self.origin not in ("hand", "graveyard"):
            raise SemanticNodeError("Anrakyr origin must be 'hand', 'graveyard', or None")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Anrakyr intent requires nonempty reason")


@dataclass(frozen=True, slots=True)
class ChaosMutationIntent:
    actor: str
    targets: tuple[tuple[str, str | None], ...]  # (ref, expected_logical_object_id)
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = CHAOS_MUTATION_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Chaos Mutation intent requires nonempty actor")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Chaos Mutation intent requires nonempty reason")
        for row in self.targets:
            if not isinstance(row, tuple) or len(row) != 2 or type(row[0]) is not str or not row[0]:
                raise SemanticNodeError("Chaos Mutation targets must be (ref, logical_id) tuples")


P2_B3_32_INTENT_TYPES: tuple[type, ...] = (
    AnrakyrCastArtifactIntent,
    ChaosMutationIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_32_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, AnrakyrCastArtifactIntent):
        return intent.actor, _execute_anrakyr_cast_artifact(sink, intent)
    if isinstance(intent, ChaosMutationIntent):
        return intent.actor, _execute_chaos_mutation(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-32 intent: {intent!r}")


def _execute_anrakyr_cast_artifact(
    sink: Any,
    intent: AnrakyrCastArtifactIntent,
) -> dict[str, Any]:
    from ..rules.resolving_cast_payments import commit_resolving_cast
    from .p2_b2_13_runtime import _free_cast_pairs

    actor = intent.actor
    actor_player = sink.state.players.get(actor)
    if actor_player is None or not actor_player.in_game:
        return {"cast": False, "life_paid": 0, "reason": "controller_inactive"}

    if not intent.card_ref or not intent.origin:
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{actor} declined to cast an artifact via {ANRAKYR_NAME}.",
            {
                "controller": actor,
                "cast": False,
                "declined": True,
                "card_ref": None,
                "origin": None,
                "mana_value": 0,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "declined": True, "life_paid": 0}

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or card.zone != intent.origin
        or card.owner != actor
        or (
            intent.expected_logical_object_id is not None
            and card.logical_object_id != intent.expected_logical_object_id
        )
        or not is_artifact_card(sink, card)
    ):
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{ANRAKYR_NAME}: chosen artifact is no longer available to cast.",
            {
                "controller": actor,
                "cast": False,
                "reason": "card_missing_or_invalid",
                "card_ref": intent.card_ref,
                "origin": intent.origin,
                "mana_value": 0,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "reason": "card_missing_or_invalid", "life_paid": 0}

    mana_value = card_mana_value(sink, card)
    if actor_player.life < mana_value:
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{actor} cannot pay {mana_value} life to cast {card.printed_name} via {ANRAKYR_NAME}.",
            {
                "controller": actor,
                "cast": False,
                "reason": "insufficient_life",
                "card_ref": card.ref,
                "card_name": card.printed_name,
                "origin": intent.origin,
                "mana_value": mana_value,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "reason": "insufficient_life", "life_paid": 0}

    pairs = _free_cast_pairs(
        sink,
        actor,
        card,
        origin=intent.origin,
        id_prefix="anrakyr-pay-life",
    )
    if not pairs:
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{card.printed_name} cannot be cast right now via {ANRAKYR_NAME}.",
            {
                "controller": actor,
                "cast": False,
                "reason": "not_castable",
                "card_ref": card.ref,
                "card_name": card.printed_name,
                "origin": intent.origin,
                "mana_value": mana_value,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "reason": "not_castable", "life_paid": 0}

    _public, option, target_card = pairs[0]
    original_logical = target_card.logical_object_id
    card_name = target_card.printed_name
    response: dict[str, Any] = {
        "card": target_card.ref,
        "cost_option": option["id"],
        "auto_pay": True,
        "from": intent.origin,
    }
    for field in ("face", "cast_method"):
        if option.get(field) is not None:
            response[field] = option[field]

    with sink.transaction():
        commit_resolving_cast(
            sink,
            actor=actor,
            response=response,
            origin=intent.origin,
            payment_id=f"{intent.stack_ref}:anrakyr:{original_logical}",
            force_without_mana_cost=True,
        )
        life_paid = 0
        if mana_value > 0:
            pay_life_cost(
                sink,
                actor,
                mana_value,
                source_ref=intent.source_ref,
                recorded_by_caller=True,
            )
            life_paid = mana_value

    _emit_event(
        sink,
        ANRAKYR_EVENT,
        (
            f"{actor} paid {life_paid} life to cast {card_name} "
            f"from {intent.origin} via {ANRAKYR_NAME}."
        ),
        {
            "controller": actor,
            "cast": True,
            "card_ref": intent.card_ref,
            "card_name": card_name,
            "origin": intent.origin,
            "mana_value": mana_value,
            "life_paid": life_paid,
        },
        actor=actor,
        changed_players=[actor],
    )
    return {
        "cast": True,
        "card_ref": intent.card_ref,
        "card_name": card_name,
        "origin": intent.origin,
        "mana_value": mana_value,
        "life_paid": life_paid,
    }


def _execute_chaos_mutation(
    sink: Any,
    intent: ChaosMutationIntent,
) -> dict[str, Any]:
    had_targets = bool(intent.targets)
    if not had_targets:
        _emit_event(
            sink,
            CHAOS_MUTATION_EVENT,
            f"{CHAOS_MUTATION_NAME} resolved with no targets.",
            {
                "controller": intent.actor,
                "fizzled": False,
                "exiled_refs": (),
                "results": (),
            },
            actor=intent.actor,
            changed_players=[intent.actor],
        )
        return {"fizzled": False, "exiled_refs": (), "results": ()}

    # Revalidate targets on resolution (CR 608.2b) & enforce different controllers.
    legal_targets: list[tuple[str, Any]] = []
    seen_controllers: set[str] = set()
    for ref, expected_logical_id in intent.targets:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or not is_creature_card(sink, card)
            or (
                expected_logical_id is not None
                and card.logical_object_id != expected_logical_id
            )
        ):
            continue
        controller = str(card.controller)
        if controller in seen_controllers:
            raise SemanticNodeError(
                f"{CHAOS_MUTATION_NAME}: targets must be controlled by different players"
            )
        seen_controllers.add(controller)
        legal_targets.append((controller, card))

    if not legal_targets:
        _emit_event(
            sink,
            CHAOS_MUTATION_EVENT,
            f"{CHAOS_MUTATION_NAME} fizzled: all targets are illegal.",
            {
                "controller": intent.actor,
                "fizzled": True,
                "exiled_refs": (),
                "results": (),
            },
            actor=intent.actor,
            changed_players=[intent.actor],
        )
        return {"fizzled": True, "exiled_refs": (), "results": ()}

    # Order legal targets in APNAP order by their controller.
    order_index = {
        seat: idx for idx, seat in enumerate(_active_apnap_seats(sink, intent.actor))
    }
    legal_targets.sort(key=lambda pair: order_index.get(pair[0], len(order_index)))

    # Step 1: Exile all legal target creatures (remembering each controller & logical id).
    exiled_entries: list[tuple[str, str, str]] = []
    exiled_refs: list[str] = []
    for controller, card in legal_targets:
        logical_id = str(card.logical_object_id)
        card_ref = str(card.ref)
        sink.move_card(card.object_id, "exile", reason=intent.reason)
        exiled_entries.append((controller, card_ref, logical_id))
        exiled_refs.append(card_ref)

    # Step 2: For each creature exiled this way, reveal from top of controller's
    # library until a creature card is revealed, put it onto the battlefield,
    # then put the rest on the bottom in a deterministic random order.
    results: list[dict[str, Any]] = []
    changed_players: list[str] = [intent.actor]
    seed = getattr(getattr(sink.state, "config", None), "seed", 0)
    revision = getattr(sink.state, "revision", 0)
    event_seq = getattr(sink.state, "event_sequence", 0)

    for controller, exiled_ref, exiled_logical_id in exiled_entries:
        if controller not in changed_players:
            changed_players.append(controller)
        player_obj = sink.state.players.get(controller)
        if player_obj is None or not player_obj.in_game:
            results.append(
                {
                    "controller": controller,
                    "exiled_ref": exiled_ref,
                    "revealed_refs": (),
                    "put_onto_battlefield_ref": None,
                    "bottomed_refs": (),
                }
            )
            continue

        library_ids = list(player_obj.zones.get("library") or ())
        revealed_cards: list[Any] = []
        non_creature_ids: list[str] = []
        hit_card: Any | None = None
        consumed_count = 0

        # Index -1 is top of library, 0 is bottom.
        for oid in reversed(library_ids):
            consumed_count += 1
            lib_card = sink.state.cards.get(oid)
            if lib_card is None:
                continue
            revealed_cards.append(lib_card)
            if is_creature_card(sink, lib_card):
                hit_card = lib_card
                break
            non_creature_ids.append(oid)

        unrevealed_ids = (
            library_ids[: len(library_ids) - consumed_count]
            if consumed_count < len(library_ids)
            else []
        )

        # Deterministic random shuffle of the non-creature revealed cards.
        rng = Random(
            f"{seed}|p2_b3_32:chaos_mutation:v1|{revision}|{event_seq}|"
            f"{controller}|{exiled_logical_id}"
        )
        shuffled_bottom_ids = list(non_creature_ids)
        rng.shuffle(shuffled_bottom_ids)

        # Update library order: shuffled rest on bottom (index 0..), unrevealed on top.
        player_obj.zones["library"] = shuffled_bottom_ids + unrevealed_ids

        put_ref: str | None = None
        if hit_card is not None:
            # Put hit_card back in library momentarily if move_card expects it in zones["library"].
            player_obj.zones["library"].append(hit_card.object_id)
            moved = sink.move_card(
                hit_card.object_id,
                "battlefield",
                controller=controller,
                reason=intent.reason,
            )
            put_ref = str(getattr(moved, "ref", hit_card.ref))

        revealed_refs = tuple(str(c.ref) for c in revealed_cards)
        bottomed_refs = tuple(
            str(sink.state.cards[oid].ref)
            for oid in shuffled_bottom_ids
            if oid in sink.state.cards
        )
        results.append(
            {
                "controller": controller,
                "exiled_ref": exiled_ref,
                "revealed_refs": revealed_refs,
                "put_onto_battlefield_ref": put_ref,
                "bottomed_refs": bottomed_refs,
            }
        )

    _emit_event(
        sink,
        CHAOS_MUTATION_EVENT,
        (
            f"{CHAOS_MUTATION_NAME} exiled {len(exiled_refs)} creature(s) and "
            f"polymorphed {len(results)} controller(s)."
        ),
        {
            "controller": intent.actor,
            "fizzled": False,
            "exiled_refs": tuple(exiled_refs),
            "results": tuple(results),
        },
        actor=intent.actor,
        changed_players=changed_players,
    )
    return {
        "fizzled": False,
        "exiled_refs": tuple(exiled_refs),
        "results": tuple(results),
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ANRAKYR_OP:
        if raw_effect.get("p2_b3_32_version") != 1:
            raise ValueError("Anrakyr the Traveller effect requires p2_b3_32_version == 1")
        ctx = getattr(item, "context", None) or {}
        source_obj_id = getattr(item, "source_object_id", None)
        source_card = host.state.cards.get(source_obj_id) if source_obj_id else None
        source_ref = ctx.get("source_ref") or (source_card.ref if source_card is not None else None)
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_stack_ref": item.ref,
            "_source_ref": source_ref,
        }

    if op == CHAOS_MUTATION_OP:
        if raw_effect.get("p2_b3_32_version") != 1:
            raise ValueError("Chaos Mutation effect requires p2_b3_32_version == 1")
        raw_targets = raw_effect.get("_targets")
        if raw_targets is None:
            raw_targets = list(getattr(item, "targets", ()) or ())
        seen_controllers: set[str] = set()
        bound_targets: list[tuple[str, str | None]] = []
        for entry in raw_targets:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                ref = str(entry[0])
                logical_id = str(entry[1]) if entry[1] is not None else None
            else:
                ref = str(entry)
                card = _card_by_ref(host, ref)
                logical_id = card.logical_object_id if card is not None else None
            card = _card_by_ref(host, ref)
            if card is not None and card.zone == "battlefield":
                ctrl = str(card.controller)
                if ctrl in seen_controllers:
                    raise ValueError(
                        f"{CHAOS_MUTATION_NAME}: targets must be controlled by different players"
                    )
                seen_controllers.add(ctrl)
            bound_targets.append((ref, logical_id))
        ctx = getattr(item, "context", None) or {}
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_targets": tuple(bound_targets),
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
        }

    return None


__all__ = [
    "ANRAKYR_CAPABILITY",
    "ANRAKYR_EVENT",
    "ANRAKYR_HANDLER_ID",
    "ANRAKYR_NAME",
    "ANRAKYR_OP",
    "ANRAKYR_ORACLE_ID",
    "ANRAKYR_TEMPLATE_ID",
    "AnrakyrCastArtifactIntent",
    "CHAOS_MUTATION_CAPABILITY",
    "CHAOS_MUTATION_EVENT",
    "CHAOS_MUTATION_HANDLER_ID",
    "CHAOS_MUTATION_NAME",
    "CHAOS_MUTATION_OP",
    "CHAOS_MUTATION_ORACLE_ID",
    "CHAOS_MUTATION_TEMPLATE_ID",
    "ChaosMutationIntent",
    "P2_B3_32_INTENT_TYPES",
    "P2_B3_32_OPS",
    "P2_B3_32_ORACLE_IDS",
    "bind_p2_b3_32_effect",
    "card_mana_value",
    "execute_p2_b3_32_intent",
    "is_artifact_card",
    "is_artifact_row",
    "is_creature_card",
]
