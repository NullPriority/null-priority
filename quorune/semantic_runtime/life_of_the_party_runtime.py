"""Semantic runtime for Life of the Party (NCC).

Oracle text:
    First strike, trample, haste
    Whenever this creature attacks, it gets +X/+0 until end of turn, where X is
    the number of creatures you control.
    When this creature enters, if it's not a token, each opponent creates a token
    that's a copy of it. The tokens are goaded for the rest of the game.

Reuses:
- ``quorune.token_creation.token_copy_snapshot`` and
  ``quorune.token_creation.create_distributed_tokens`` for APNAP-ordered,
  replacement-aware simultaneous token copy creation.
- ``quorune.semantic_runtime.permanent_goad_control._apply_permanent_goad``
  for rest-of-game goad designations (CR 701.38).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..entity_models import CardInstance
from .context import SemanticNodeError
from .permanent_goad_control import _apply_permanent_goad

LIFE_OF_THE_PARTY_ORACLE_ID = "b2d1f87b-a11f-43eb-8b89-b48945320d73"
LIFE_OF_THE_PARTY_NAME = "Life of the Party"
LIFE_OF_THE_PARTY_OP = "life_of_the_party_etb_goad_copies"
LIFE_OF_THE_PARTY_OPS: frozenset[str] = frozenset({LIFE_OF_THE_PARTY_OP})
LIFE_OF_THE_PARTY_HANDLER_ID = "choice.life_of_the_party.etb_goad_copies.v1"
LIFE_OF_THE_PARTY_CAPABILITY = "trigger.etb.nontoken_opponent_goaded_token_copies"
LIFE_OF_THE_PARTY_EVENT = "life_of_the_party.etb_goad_copies"


@dataclass(frozen=True, slots=True)
class LifeOfThePartyEtbIntent:
    """Create a token copy of the source for each opponent and goad it permanently."""

    actor: str
    source_ref: str
    stack_ref: str
    source_is_token: bool | None = None
    reason: str = LIFE_OF_THE_PARTY_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("LifeOfThePartyEtbIntent requires actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("LifeOfThePartyEtbIntent requires source_ref")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("LifeOfThePartyEtbIntent requires stack_ref")
        if self.source_is_token is not None and type(self.source_is_token) is not bool:
            raise SemanticNodeError("LifeOfThePartyEtbIntent source_is_token must be bool or None")


LIFE_OF_THE_PARTY_INTENT_TYPES = (LifeOfThePartyEtbIntent,)


def _find_card_by_ref(sink: Any, ref: str) -> CardInstance | None:
    for card in sink.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _active_opponents_apnap(sink: Any, actor: str) -> tuple[str, ...]:
    apnap_fn = getattr(sink, "apnap_order", None)
    if callable(apnap_fn):
        order = tuple(apnap_fn())
    else:
        order = tuple(sink.state.players.keys())
    eliminated = set(getattr(sink.state, "eliminated_players", ()))
    opponents: list[str] = []
    for seat in order:
        if seat == actor or seat in eliminated:
            continue
        player = sink.state.players.get(seat)
        if player is None:
            continue
        if getattr(player, "lost", False) or getattr(player, "has_lost", False):
            continue
        opponents.append(seat)
    return tuple(opponents)


def _source_copy_snapshot(sink: Any, source: CardInstance) -> Mapping[str, Any]:
    from ..token_creation import token_copy_snapshot

    return token_copy_snapshot(sink, source)


def _token_payload(source: CardInstance, snapshot: Mapping[str, Any]) -> dict[str, Any]:
    chars = snapshot.get("characteristics") if isinstance(snapshot, Mapping) else None
    if not isinstance(chars, Mapping):
        chars = {}
    return {
        "name": str(chars.get("name") or source.printed_name or LIFE_OF_THE_PARTY_NAME),
        "quantity": 1,
        "tapped": False,
        "characteristics": dict(chars),
    }


def bind_life_of_the_party_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in LIFE_OF_THE_PARTY_OPS:
        return None
    if raw_effect.get("version") != 1:
        raise SemanticNodeError(f"Invalid version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    stack_ref = getattr(item, "ref", None) or getattr(item, "stack_ref", None)
    if isinstance(stack_ref, str) and stack_ref and not bound.get("_stack_ref"):
        bound["_stack_ref"] = stack_ref

    if isinstance(source_ref, str) and source_ref and "_source_is_token" not in bound:
        card = _find_card_by_ref(host, source_ref)
        if card is not None:
            bound["_source_is_token"] = bool(card.is_token)

    return bound


def execute_life_of_the_party_intent(
    sink: Any, intent: Any
) -> tuple[str, dict[str, Any]]:
    if not isinstance(intent, LifeOfThePartyEtbIntent):
        raise SemanticNodeError(
            f"Unsupported life_of_the_party intent: {type(intent).__name__}"
        )

    from ..token_creation import create_distributed_tokens

    source = _find_card_by_ref(sink, intent.source_ref)
    if intent.source_is_token is True or (source is not None and source.is_token):
        return intent.actor, {
            "skipped_token": True,
            "created_refs": (),
            "goaded_refs": (),
            "opponents": (),
        }

    if source is None:
        return intent.actor, {
            "skipped_token": False,
            "missing_source": True,
            "created_refs": (),
            "goaded_refs": (),
            "opponents": (),
        }

    opponents = _active_opponents_apnap(sink, intent.actor)
    if not opponents:
        return intent.actor, {
            "skipped_token": False,
            "created_refs": (),
            "goaded_refs": (),
            "opponents": (),
        }

    snapshot = _source_copy_snapshot(sink, source)
    created_refs = tuple(
        create_distributed_tokens(
            sink,
            opponents,
            token=_token_payload(source, snapshot),
            stack_ref=intent.stack_ref,
            reason=intent.reason,
            copy_of=source.ref,
            copy_snapshot=snapshot,
        )
    )

    goaded_refs: list[str] = []
    changed_objects: list[str] = []
    for ref in created_refs:
        token_card = _find_card_by_ref(sink, ref)
        if token_card is None or token_card.zone != "battlefield":
            continue
        changed_objects.append(token_card.object_id)
        if _apply_permanent_goad(
            sink,
            token_card,
            actor=intent.actor,
            reason=intent.reason,
        ):
            goaded_refs.append(token_card.ref)

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            LIFE_OF_THE_PARTY_EVENT,
            (
                f"{LIFE_OF_THE_PARTY_NAME} created {len(created_refs)} token copy(ies) "
                f"and goaded {len(goaded_refs)} for the rest of the game."
            ),
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "opponents": list(opponents),
                "created_refs": list(created_refs),
                "goaded_refs": list(goaded_refs),
            },
            importance=2,
            changed_objects=changed_objects or None,
        )

    return intent.actor, {
        "skipped_token": False,
        "opponents": opponents,
        "created_refs": created_refs,
        "goaded_refs": tuple(goaded_refs),
    }


__all__ = [
    "LIFE_OF_THE_PARTY_CAPABILITY",
    "LIFE_OF_THE_PARTY_EVENT",
    "LIFE_OF_THE_PARTY_HANDLER_ID",
    "LIFE_OF_THE_PARTY_INTENT_TYPES",
    "LIFE_OF_THE_PARTY_NAME",
    "LIFE_OF_THE_PARTY_OP",
    "LIFE_OF_THE_PARTY_OPS",
    "LIFE_OF_THE_PARTY_ORACLE_ID",
    "LifeOfThePartyEtbIntent",
    "bind_life_of_the_party_effect",
    "execute_life_of_the_party_intent",
]
