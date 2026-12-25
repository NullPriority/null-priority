"""Consolidated P2 Stage B runtime module: tokens_counters_04_runtime.

Bundles: p2_b2_03_runtime, p2_b6_51_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError, StateInvariantError
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, ShuffleLibraryIntent, ZoneMoveIntent
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


# === p2_b2_03_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

VAULT_112_ORACLE_ID = "480967df-a967-4093-a999-b71f6ee70688"
VAULT_112_NAME = "Vault 112: Sadistic Simulation"
VAULT_112_CH3_CAPABILITY = "saga.vault_112.pay_energy_shuffle_exile_play_one_free"
VAULT_112_CH3_OP = "p2_b2_03_vault_112_chapter_3"
VAULT_112_CH3_HANDLER_ID = "choice.p2_b2_03.vault-112-chapter-3.v1"
VAULT_112_CH3_TEMPLATE_ID = "p2-b2-03-vault-112-chapter-3-v1"
VAULT_112_CH3_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "library.shuffle.fixed_controller",
    "zone.exile.fixed_top_resolving_play",
    "trigger.placement.apnap",
)
VAULT_112_OPTION_PREFIX = "p2-b2-03-vault-112"

VAULT_11_ORACLE_ID = "e2c00aff-696c-4b20-acd4-95b71b5f8b10"
VAULT_11_NAME = "Vault 11: Voter's Dilemma"
VAULT_11_CH1_CAPABILITY = "saga.vault_11.chapter_one_opponent_soldier_tokens"
VAULT_11_CH1_OP = "p2_b2_03_vault_11_chapter_1"
VAULT_11_CH1_HANDLER_ID = "p2.b2.03.vault-11-chapter-1.v1"
VAULT_11_CH1_TEMPLATE_ID = "p2-b2-03-vault-11-chapter-1-v1"
VAULT_11_CH1_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)
VAULT_11_VOTE_CAPABILITY = "saga.vault_11.secret_vote_creatures_draw_or_destroy"
VAULT_11_VOTE_OP = "p2_b2_03_vault_11_secret_vote"
VAULT_11_VOTE_HANDLER_ID = "choice.p2_b2_03.vault-11-secret-vote.v1"
VAULT_11_VOTE_CH2_TEMPLATE_ID = "p2-b2-03-vault-11-chapter-2-v1"
VAULT_11_VOTE_CH3_TEMPLATE_ID = "p2-b2-03-vault-11-chapter-3-v1"
VAULT_11_VOTE_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "zone.draw.library_to_hand",
    "permanent.destroy.effect",
    "trigger.placement.apnap",
)
VAULT_11_REVEAL_EVENT = "vault11.votes.revealed"
VAULT_11_VOTE_BODY = (
    "Each player secretly votes for up to one creature, then those votes are revealed. "
    "If no creature got votes, each player draws a card. Otherwise, destroy each creature "
    "with the most votes or tied for most votes."
)

COUNTERPOINT_ORACLE_ID = "dad4af15-5b26-417d-a41b-29e671e878f4"
COUNTERPOINT_NAME = "Counterpoint"
COUNTERPOINT_CAPABILITY = "spell.counter_then_free_cast_graveyard_mv_le"
COUNTERPOINT_OP = "p2_b2_03_counterpoint"
COUNTERPOINT_HANDLER_ID = "choice.p2_b2_03.counterpoint.v1"
COUNTERPOINT_TEMPLATE_ID = "p2-b2-03-counterpoint-v1"
COUNTERPOINT_DEPS: tuple[str, ...] = ("stack.counter.effect",)
COUNTERPOINT_OPTION_PREFIX = "p2-b2-03-counterpoint"
COUNTERPOINT_ALLOWED_TYPES = frozenset({"creature", "instant", "sorcery", "planeswalker"})

P2_B2_03_OPS = frozenset({
    VAULT_112_CH3_OP,
    VAULT_11_CH1_OP,
    VAULT_11_VOTE_OP,
    COUNTERPOINT_OP,
})

P2_B2_03_CAPABILITIES: tuple[str, ...] = (
    VAULT_112_CH3_CAPABILITY,
    VAULT_11_CH1_CAPABILITY,
    VAULT_11_VOTE_CAPABILITY,
    COUNTERPOINT_CAPABILITY,
)

_SOLDIER_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Human Soldier",
    "colors": ("W",),
    "power": "1",
    "toughness": "1",
    "keywords": (),
})


def _require_resolving_item(sink: Any, *, actor: str, stack_ref: str, label: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def _normalize_entries(raw: Any, label: str) -> tuple[tuple[str, str, str], ...]:
    if not isinstance(raw, (list, tuple)):
        raise ValueError(f"{label} card entries must be a sequence")
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for entry in raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise ValueError(f"Each {label} entry must be (object_id, ref, logical_object_id)")
        oid, ref, logical_id = entry
        if any(type(v) is not str or not v for v in (oid, ref, logical_id)):
            raise ValueError(f"{label} entry identities must be nonempty strings")
        if oid in seen:
            raise ValueError(f"Duplicate {label} entry object_id")
        seen.add(oid)
        out.append((oid, ref, logical_id))
    return tuple(out)


# ---------------------------------------------------------------------------
# Stack-effect binding hook (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b2_03_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_03_OPS:
        return None
    if raw_effect.get("p2_b2_03_version") != 1:
        raise ValueError(f"{op} requires p2_b2_03_version == 1")
    bound = dict(raw_effect)

    if op == VAULT_11_CH1_OP:
        return bound

    if op == VAULT_112_CH3_OP:
        bound["player"] = item.controller
        bound.setdefault("stage", "pay")
        return bound

    if op == VAULT_11_VOTE_OP:
        bound["player"] = item.controller
        bound["controller"] = item.controller
        return bound

    # COUNTERPOINT_OP
    stage = str(bound.get("stage") or "counter")
    bound["player"] = item.controller
    bound["stage"] = stage
    if stage == "counter":
        if not item.targets:
            return None
        target_ref = item.targets[0]
        target_item = next(
            (s for s in host.state.stack if s.ref == target_ref and s.kind == "spell"),
            None,
        )
        if target_item is None:
            # Target spell is no longer legal; Counterpoint fizzles and nothing happens (ruling 69243).
            return None
        from ..rules.stack_controller_payment_cost import _target_spell_mana_value

        target_mv = _target_spell_mana_value(host, target_item)
        bound["_target_stack_ref"] = target_item.ref
        bound["_target_stack_mv"] = target_mv
    else:
        mv = bound.get("_target_stack_mv")
        if type(mv) is not int or mv < 0:
            raise ValueError("Counterpoint cast stage requires captured target mana value")
    return bound


# ---------------------------------------------------------------------------
# Secret vote helpers (shared by permissions.py and secret_number_choices.py)
# ---------------------------------------------------------------------------

def is_vault11_secret_vote_decision(decision: Any) -> bool:
    if getattr(decision, "kind", None) != "semantic.choice":
        return False
    effect = getattr(decision, "continuation", {}).get("effect")
    return isinstance(effect, Mapping) and effect.get("op") == VAULT_11_VOTE_OP


def parse_vault11_vote_response(payload: Mapping[str, Any], *, legal_refs: frozenset[str] | None = None) -> str | None:
    if not isinstance(payload, Mapping):
        raise ValueError("Vote payload must be a mapping")
    if set(payload) - {"creature", "action", "choice_schema"}:
        raise ValueError("Vote payload contains unexpected fields")
    if payload.get("action", "choose") != "choose":
        raise ValueError("Vote action must be 'choose'")
    raw = payload.get("creature")
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        if len(raw) == 0:
            return None
        if len(raw) != 1 or type(raw[0]) is not str or not raw[0]:
            raise ValueError("Secret vote must select at most one creature ref")
        choice = raw[0]
    elif type(raw) is str:
        choice = raw or None
    else:
        raise ValueError("Secret vote must be a creature ref string, single-element list, or empty")
    if choice is not None and legal_refs is not None and choice not in legal_refs:
        raise ValueError(f"Secret vote target {choice!r} is not a legal creature on the battlefield")
    return choice


def extract_vault11_legal_refs(decision: Any) -> frozenset[str] | None:
    continuation = getattr(decision, "continuation", None) or {}
    effect = continuation.get("effect") or {}
    candidates = effect.get("_candidates")
    if isinstance(candidates, Mapping):
        return frozenset(str(k) for k in candidates.keys())
    return None


# ---------------------------------------------------------------------------
# 1. Vault 112: Sadistic Simulation — Chapter III
# ---------------------------------------------------------------------------

def _land_plays_remaining(host: Any, actor: str) -> int:
    player = host.state.players.get(actor)
    if player is None:
        return 0
    return max(0, int(getattr(player, "land_plays_remaining", 0) or 0))


def _vault112_land_options(host: Any, actor: str, card: Any) -> list[tuple[dict[str, Any], dict[str, Any], Any]]:
    from ..semantic_runtime.entry_admission import creature_card_entry_is_prohibited

    if _land_plays_remaining(host, actor) <= 0:
        return []
    record = host.card_record(card)
    if record is None or creature_card_entry_is_prohibited(host, card):
        return []
    legal_faces = host._land_play_faces(record)
    if not legal_faces:
        return []
    out: list[tuple[dict[str, Any], dict[str, Any], Any]] = []
    for face in legal_faces:
        face_name = str(face.get("name")) if face is not None else None
        base = {
            "kind": "land",
            "card": card.ref,
            "face": face_name,
            "from": "exile",
            "requirements": {},
            "label": f"Play {face_name or card.printed_name}",
            "pay_life": False,
        }
        fp = discover_options_fingerprint((base,))
        opt_id = f"{VAULT_112_OPTION_PREFIX}:land:{card.ref}:{fp}"
        public = {**base, "id": opt_id}
        option = {
            "id": opt_id,
            "kind": "land",
            "card": card.ref,
            "face": face_name,
            "cast_method": None,
            "pay_life": False,
        }
        out.append((public, option, card))
    return out


def vault112_option_pairs(
    host: Any,
    *,
    actor: str,
    exiled_entries: tuple[tuple[str, str, str], ...],
) -> tuple[tuple[dict[str, Any], dict[str, Any], Any], ...]:
    from ..rules.option_pairs_common import fingerprinted_cast_option_pairs

    pairs: list[tuple[dict[str, Any], dict[str, Any], Any]] = []
    for oid, ref, logical_id in exiled_entries:
        card = host.state.cards.get(oid)
        if (
            card is None
            or card.zone != "exile"
            or card.ref != ref
            or card.logical_object_id != logical_id
        ):
            continue
        pairs.extend(_vault112_land_options(host, actor, card))
        pairs.extend(
            fingerprinted_cast_option_pairs(
                host,
                actor,
                card,
                origin="exile",
                id_prefix=VAULT_112_OPTION_PREFIX,
                resolving_payment="free",
                # Without paying mana cost: no alternative costs allowed (method is None).
                method_filter=lambda method, _face: method is None,
                include_card_ref_in_id=True,
                label_from_offer=False,
            )
        )
    return tuple(pairs)


def vault112_play_options(
    host: Any,
    *,
    item: Any,
    actor: str,
    effect: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    if item is None or item.controller != actor or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Vault 112 play options require its resolving chapter trigger")
    if "_exiled" not in effect:
        return ()
    entries = _normalize_entries(effect["_exiled"], VAULT_112_NAME)
    if not entries:
        return ()
    return tuple(public for public, _, _ in vault112_option_pairs(host, actor=actor, exiled_entries=entries))


@dataclass(frozen=True, slots=True)
class Vault112PayShuffleExileIntent:
    actor: str
    stack_ref: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Vault 112 pay/exile intent requires nonempty identities")
        if type(self.amount) is not int or self.amount < 1:
            raise SemanticNodeError("Vault 112 energy payment must be a positive integer")


def execute_vault112_pay_shuffle_exile_intent(
    sink: Any,
    intent: Vault112PayShuffleExileIntent,
) -> CommittedQuantityFollowup:
    """Pay X energy, shuffle library, exile top X cards, and emit stage='play' followup."""
    from ..energy_payment import execute_energy_payment
    from ..semantic_runtime.energy_payment import PayEnergyIntent

    _require_resolving_item(sink, actor=intent.actor, stack_ref=intent.stack_ref, label=VAULT_112_NAME)
    player = sink.state.players.get(intent.actor)
    if player is None or player.energy < intent.amount:
        raise GameRuleError("Cannot pay more energy than you have")

    execute_energy_payment(
        sink,
        PayEnergyIntent(intent.actor, intent.actor, intent.amount, intent.reason),
    )

    sink.shuffle_library_intent(
        ShuffleLibraryIntent(
            actor=intent.actor,
            player=intent.actor,
            reason=intent.reason,
        )
    )

    exiled_entries: list[list[str]] = []
    library = player.zones["library"]
    to_exile = list(reversed(library[-intent.amount:])) if library else []
    for oid in to_exile:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "library" or card.owner != intent.actor:
            continue
        sink.move_object_intent(
            ZoneMoveIntent(
                actor=intent.actor,
                object_ref=card.ref,
                expected_zones=("library",),
                destination="exile",
                reason=intent.reason,
                optional_if_missing=True,
                expected_zone_change_counter=card.zone_change_counter,
            )
        )
        moved = sink.state.cards.get(oid)
        if moved is not None and moved.zone == "exile":
            exiled_entries.append([moved.object_id, moved.ref, moved.logical_object_id])

    sink._log(
        intent.actor,
        "vault112.exiled",
        f"{intent.actor} paid {intent.amount} energy, shuffled, and exiled {len(exiled_entries)} card(s).",
        {
            "player": intent.actor,
            "paid_energy": intent.amount,
            "exiled_count": len(exiled_entries),
            "exiled_refs": [e[1] for e in exiled_entries],
        },
        importance=2,
        changed_players=[intent.actor],
        changed_objects=[e[0] for e in exiled_entries],
    )

    if not exiled_entries:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup(
        (
            FrozenMap({
                "op": VAULT_112_CH3_OP,
                "p2_b2_03_version": 1,
                "player": intent.actor,
                "stage": "play",
                "_paid_energy": intent.amount,
                "_exiled": tuple(tuple(e) for e in exiled_entries),
            }),
        )
    )


@dataclass(frozen=True, slots=True)
class Vault112PlayExiledFreeIntent:
    actor: str
    stack_ref: str
    exiled_entries: tuple[tuple[str, str, str], ...]
    options_fingerprint: str
    response: FrozenMap
    reason: str
    replacement_selections: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.options_fingerprint, self.reason)
        ):
            raise SemanticNodeError("Vault 112 play intent requires nonempty identities")
        _normalize_entries(self.exiled_entries, VAULT_112_NAME)


def _execute_vault112_land_play(sink: Any, actor: str, card: Any, option: Mapping[str, Any]) -> str:
    from ..cast_event_type_model import physical_card_event_context
    from ..rules.event_subscriptions import LAND_PLAY_EVENT
    from ..rules.land_play_permissions import (
        consume_land_play_permission,
        land_play_face_type_line,
        selected_land_play_permission,
    )
    from ..trigger_discovery import dispatch_semantic_event
    from ..turn_history import record_committed_land_play

    if _land_plays_remaining(sink, actor) <= 0:
        raise GameRuleError("No land plays remaining this turn")
    selected_permission = selected_land_play_permission(sink, actor, {})
    record = sink.card_record(card)
    face_name = option.get("face")
    origin = card.zone
    face = None
    if record is not None:
        for cand in sink._land_play_faces(record):
            if cand is not None and (face_name is None or str(cand.get("name")) == face_name):
                face = cand
                break
    sink.move_card(
        card.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        enter_face=(str(face.get("name")) if face is not None else None),
        reason="Vault 112 land play",
        log=False,
        semantic_events=True,
    )
    current = sink.state.cards[card.object_id]
    consume_land_play_permission(
        sink, actor, selected_permission, played_card=current,
        type_line=land_play_face_type_line(record, face),
    )
    record_committed_land_play(sink, actor, current.logical_object_id)
    sink._log(
        actor,
        "land.play",
        f"{actor} played {current.ref} {face_name or current.printed_name} from exile.",
        {"object": current.ref, "tapped": current.tapped, "from": origin, "face": face_name},
        importance=2,
        changed_objects=[current.object_id],
        changed_players=[actor],
    )
    dispatch_semantic_event(sink, LAND_PLAY_EVENT, {
        "player": actor,
        "from": origin,
        **physical_card_event_context(sink.state, current),
    }, played_land_reference=current.ref)
    return current.ref


def execute_vault112_play_exiled_free_intent(
    sink: Any,
    intent: Vault112PlayExiledFreeIntent,
) -> dict[str, Any]:
    item = _require_resolving_item(sink, actor=intent.actor, stack_ref=intent.stack_ref, label=VAULT_112_NAME)
    pairs = vault112_option_pairs(sink, actor=intent.actor, exiled_entries=intent.exiled_entries)
    if discover_options_fingerprint(tuple(public for public, _, _ in pairs)) != intent.options_fingerprint:
        raise GameRuleError("Vault 112 exiled play options changed before selection")

    response = thaw_value(intent.response)
    option_id = response.get("cost_option") or response.get("id")
    matches = [
        (option, card)
        for public, option, card in pairs
        if option_id in (None, public["id"])
        and response.get("card", card.ref) == card.ref
        and response.get("face") in (None, option.get("face"))
        and response.get("cast_method") in (None, option.get("cast_method"))
    ]
    if len(matches) != 1:
        raise GameRuleError("Select one currently issued Vault 112 exiled card to play")
    option, card = matches[0]

    if option.get("kind") == "land":
        played_ref = _execute_vault112_land_play(sink, intent.actor, card, option)
        return {"kind": "land", "played_ref": played_ref}

    original_logical = card.logical_object_id
    payload = dict(response)
    payload.pop("id", None)
    payload.update(card=card.ref, cost_option=option["id"], auto_pay=True, **{"from": "exile"})
    for field in ("face", "cast_method"):
        if option.get(field) is not None:
            payload[field] = option[field]

    from ..rules.resolving_cast_payments import commit_resolving_cast

    commit_resolving_cast(
        sink,
        actor=intent.actor,
        response=payload,
        origin="exile",
        payment_id=f"{item.ref}:{VAULT_112_OPTION_PREFIX}:{original_logical}",
        replacement_selections=intent.replacement_selections,
        force_without_mana_cost=True,
    )
    current = sink.state.cards[card.object_id]
    if (
        current.zone != "stack"
        or current.controller != intent.actor
        or current.logical_object_id == original_logical
        or not any(i.kind == "spell" and i.card_object_id == current.object_id for i in sink.state.stack)
    ):
        raise StateInvariantError("Vault 112 created no spell from the chosen exiled card")
    return {"kind": "spell", "cast_ref": current.ref}


# ---------------------------------------------------------------------------
# 2. Vault 11: Voter's Dilemma — Chapter I & Secret Vote (II, III)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Vault11ChapterOneIntent:
    actor: str
    stack_ref: str
    name: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Vault 11 chapter I intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class Vault11ChapterOneHandler:
    operation: str = VAULT_11_CH1_OP
    handler_id: str = VAULT_11_CH1_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "603.2", "714.2b")
    capability_dependencies: tuple[str, ...] = VAULT_11_CH1_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Vault 11 chapter I requires a resolving Saga trigger")
        actor = context.query.require_active_seat(context.actor)
        name = str(effect.get("name") or "Human Soldier")
        chars = effect.get("characteristics")
        frozen_chars = FrozenMap(thaw_value(chars)) if isinstance(chars, Mapping) else _SOLDIER_TOKEN_CHARACTERISTICS
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                Vault11ChapterOneIntent(
                    actor=actor,
                    stack_ref=context.source.stack_ref,
                    name=name,
                    characteristics=frozen_chars,
                    reason=context.default_reason,
                ),
            ),
        )


def execute_vault11_chapter_one_intent(sink: Any, intent: Vault11ChapterOneIntent) -> tuple[str, ...]:
    from ..token_creation import create_tokens

    _require_resolving_item(sink, actor=intent.actor, stack_ref=intent.stack_ref, label=VAULT_11_NAME)
    opponent_count = sum(1 for seat in sink.active_seats if seat != intent.actor)
    if opponent_count <= 0:
        return ()
    return tuple(
        create_tokens(
            sink,
            intent.actor,
            name=intent.name,
            quantity=opponent_count,
            tapped=False,
            characteristics=thaw_value(intent.characteristics),
            reason=intent.reason,
        )
    )


@dataclass(frozen=True, slots=True)
class Vault11RevealVotesIntent:
    actor: str
    stack_ref: str
    ballots: tuple[tuple[str, str | None], ...]
    winners: tuple[str, ...]
    outcome: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.outcome, self.reason)):
            raise SemanticNodeError("Vault 11 reveal votes intent requires nonempty identities")
        if self.outcome not in {"draw_all", "destroy_winners"}:
            raise SemanticNodeError(f"Unsupported Vault 11 vote outcome {self.outcome!r}")


def execute_vault11_reveal_votes_intent(sink: Any, intent: Vault11RevealVotesIntent) -> dict[str, Any]:
    """Publish all secret ballots simultaneously once every player has voted."""
    tally: dict[str, int] = {}
    for _seat, ref in intent.ballots:
        if ref is not None:
            tally[ref] = tally.get(ref, 0) + 1
    sink._log(
        intent.actor,
        VAULT_11_REVEAL_EVENT,
        f"Vault 11 secret votes revealed ({intent.outcome}).",
        {
            "stack": intent.stack_ref,
            "ballots": [[seat, ref] for seat, ref in intent.ballots],
            "tally": dict(sorted(tally.items())),
            "winners": list(intent.winners),
            "outcome": intent.outcome,
            "voting_finished": True,
        },
        importance=2,
        changed_players=list(sink.active_seats),
    )
    return {
        "ballots": intent.ballots,
        "tally": tally,
        "winners": intent.winners,
        "outcome": intent.outcome,
    }


# ---------------------------------------------------------------------------
# 3. Counterpoint — Graveyard free cast after countering target spell
# ---------------------------------------------------------------------------

def _qualifies_counterpoint_card(host: Any, card: Any, record: Any, face: str | None, max_mv: int) -> bool:
    from ..rules.casting.face_queries import current_printed_cast_mana_cost, prospective_cast_card
    from ..rules.symbol_mana_value import mana_value_of_cost

    view = prospective_cast_card(host, card, face)
    type_line = str(getattr(view, "type_line", "") or getattr(record, "type_line", "") or "")
    left = type_line.split("—", 1)[0].casefold()
    tokens = set(left.split())
    if not (tokens & COUNTERPOINT_ALLOWED_TYPES):
        return False
    cost = current_printed_cast_mana_cost(host, view, record)
    # Scryfall 2024-02-02 (69247): X must be 0 when cast without paying its mana cost.
    return mana_value_of_cost(cost, x_value=0) <= max_mv


def counterpoint_option_pairs(
    host: Any,
    *,
    actor: str,
    max_mv: int,
) -> tuple[tuple[dict[str, Any], dict[str, Any], Any], ...]:
    from ..rules.option_pairs_common import fingerprinted_cast_option_pairs

    player = host.state.players.get(actor)
    if player is None:
        return ()
    pairs: list[tuple[dict[str, Any], dict[str, Any], Any]] = []
    for oid in list(player.zones["graveyard"]):
        card = host.state.cards.get(oid)
        if card is None or card.zone != "graveyard" or card.owner != actor:
            continue
        record = host.card_record(card)
        if record is None:
            continue
        pairs.extend(
            fingerprinted_cast_option_pairs(
                host,
                actor,
                card,
                origin="graveyard",
                id_prefix=COUNTERPOINT_OPTION_PREFIX,
                resolving_payment="free",
                # Scryfall 2024-02-02 (69245): no alternative costs allowed (method is None).
                method_filter=lambda method, face, _c=card, _r=record: (
                    method is None and _qualifies_counterpoint_card(host, _c, _r, face, max_mv)
                ),
                include_card_ref_in_id=True,
                label_from_offer=False,
            )
        )
    return tuple(pairs)


def counterpoint_cast_options(
    host: Any,
    *,
    item: Any,
    actor: str,
    effect: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    if item is None or item.controller != actor or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Counterpoint cast options require its resolving spell")
    max_mv = effect.get("_target_stack_mv")
    if type(max_mv) is not int or max_mv < 0:
        raise GameRuleError("Counterpoint requires captured target spell mana value")
    return tuple(public for public, _, _ in counterpoint_option_pairs(host, actor=actor, max_mv=max_mv))


@dataclass(frozen=True, slots=True)
class CounterpointCastGraveyardFreeIntent:
    actor: str
    stack_ref: str
    max_mana_value: int
    options_fingerprint: str
    response: FrozenMap
    reason: str
    replacement_selections: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.options_fingerprint, self.reason)
        ):
            raise SemanticNodeError("Counterpoint cast intent requires nonempty identities")
        if type(self.max_mana_value) is not int or self.max_mana_value < 0:
            raise SemanticNodeError("Counterpoint max_mana_value must be a nonnegative integer")


def execute_counterpoint_cast_intent(
    sink: Any,
    intent: CounterpointCastGraveyardFreeIntent,
) -> dict[str, Any]:
    item = _require_resolving_item(sink, actor=intent.actor, stack_ref=intent.stack_ref, label=COUNTERPOINT_NAME)
    pairs = counterpoint_option_pairs(sink, actor=intent.actor, max_mv=intent.max_mana_value)
    if discover_options_fingerprint(tuple(public for public, _, _ in pairs)) != intent.options_fingerprint:
        raise GameRuleError("Counterpoint graveyard cast options changed before payment")

    response = thaw_value(intent.response)
    option_id = response.get("cost_option") or response.get("id")
    matches = [
        (option, card)
        for public, option, card in pairs
        if option_id in (None, public["id"])
        and response.get("card", card.ref) == card.ref
        and response.get("face") in (None, option.get("face"))
        and response.get("cast_method") in (None, option.get("cast_method"))
    ]
    if len(matches) != 1 or response.get("from", "graveyard") != "graveyard":
        raise GameRuleError("Select one currently issued Counterpoint graveyard spell and price")
    option, card = matches[0]
    original_logical = card.logical_object_id
    payload = dict(response)
    payload.pop("id", None)
    payload.update(card=card.ref, cost_option=option["id"], auto_pay=True, **{"from": "graveyard"})
    for field in ("face", "cast_method"):
        if option.get(field) is not None:
            payload[field] = option[field]

    # Scryfall 2024-02-02 (69245/69246/69247): free cast, X=0, no alt costs,
    # additional/mandatory costs allowed/required, card-type timing ignored.
    from ..rules.resolving_cast_payments import commit_resolving_cast

    commit_resolving_cast(
        sink,
        actor=intent.actor,
        response=payload,
        origin="graveyard",
        payment_id=f"{item.ref}:{COUNTERPOINT_OPTION_PREFIX}:{original_logical}",
        replacement_selections=intent.replacement_selections,
        force_without_mana_cost=True,
    )
    current = sink.state.cards[card.object_id]
    if (
        current.zone != "stack"
        or current.controller != intent.actor
        or current.logical_object_id == original_logical
        or not any(i.kind == "spell" and i.card_object_id == current.object_id for i in sink.state.stack)
    ):
        raise StateInvariantError("Counterpoint created no spell from the chosen graveyard card")
    return {"cast_ref": current.ref}


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B2_03_HANDLERS = (
    Vault11ChapterOneHandler(),
)

P2_B2_03_INTENT_TYPES = (
    Vault112PayShuffleExileIntent,
    Vault112PlayExiledFreeIntent,
    Vault11ChapterOneIntent,
    Vault11RevealVotesIntent,
    CounterpointCastGraveyardFreeIntent,
)


def execute_p2_b2_03_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, Vault112PayShuffleExileIntent):
        return intent.actor, execute_vault112_pay_shuffle_exile_intent(sink, intent)
    if isinstance(intent, Vault112PlayExiledFreeIntent):
        return intent.actor, execute_vault112_play_exiled_free_intent(sink, intent)
    if isinstance(intent, Vault11ChapterOneIntent):
        return intent.actor, execute_vault11_chapter_one_intent(sink, intent)
    if isinstance(intent, Vault11RevealVotesIntent):
        return intent.actor, execute_vault11_reveal_votes_intent(sink, intent)
    if isinstance(intent, CounterpointCastGraveyardFreeIntent):
        return intent.actor, execute_counterpoint_cast_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_03 intent {type(intent).__name__}")


# === p2_b6_51_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SLAGWURM_ORACLE_ID = "0340cfcb-fc96-40d2-8175-31a0093615bb"
SLAGWURM_NAME = "Engulfing Slagwurm"
SLAGWURM_TEMPLATE_ID = "p2-b6-51-engulfing-slagwurm-v1"
SLAGWURM_OP = "p2_b6_51_engulfing_slagwurm"
SLAGWURM_HANDLER_ID = "choice.p2_b6_51.engulfing_slagwurm.v1"
SLAGWURM_CAPABILITY = (
    "trigger.engulfing_slagwurm.destroy_combat_creature_gain_toughness_life"
)
SLAGWURM_EVENT = "p2.b6_51.engulfing_slagwurm.resolved"

MASTODON_ORACLE_ID = "ae81040b-572d-4906-bacc-e7bae16e1130"
MASTODON_NAME = "Frontier Mastodon"
MASTODON_TEMPLATE_ID = "p2-b6-51-frontier-mastodon-v1"
MASTODON_OP = "p2_b6_51_frontier_mastodon"
MASTODON_HANDLER_ID = "choice.p2_b6_51.frontier_mastodon.v1"
MASTODON_CAPABILITY = (
    "replacement.frontier_mastodon.ferocious_enter_plus_one_counter"
)
MASTODON_EVENT = "p2.b6_51.frontier_mastodon.resolved"

MASTODON_ENTER_WITH_COUNTER = "enter_with_counter"
MASTODON_ENTER_WITHOUT_COUNTER = "enter_without_counter"

P2_B6_51_ORACLE_IDS: dict[str, str] = {
    SLAGWURM_NAME: SLAGWURM_ORACLE_ID,
    MASTODON_NAME: MASTODON_ORACLE_ID,
}

P2_B6_51_OPS: frozenset[str] = frozenset(
    {
        SLAGWURM_OP,
        MASTODON_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if isinstance(oid, str) and oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


from .semantic_runtime_helpers_04 import shared_card_types_via_type_line


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    return shared_card_types_via_type_line(host_or_query, card, type_line_fn=_card_type_line)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including counters and Layer 7c deltas."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        except Exception:
            base = None
    if base is None:
        raw = getattr(card, stat, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str) and raw.lstrip("-").isdigit():
            base = int(raw)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get(delta_key)
            if isinstance(d, int) and not isinstance(d, bool):
                delta += d
    return base + delta




def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)) and callable(
        getattr(sink, "active_seats", None)
    ):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _gain_life(sink: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return 0
    current = int(getattr(pstate, "life", 0) or 0)
    pstate.life = current + amount
    return amount


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_slagwurm_combat_creatures(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures (excluding ``source_ref``)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and str(card.ref) != source_ref
        and str(getattr(card, "object_id", "")) != source_ref
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def qualifying_ferocious_creatures(
    host_or_query: Any,
    controller: str,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures ``controller`` controls with
    effective power 4 or greater (excluding ``exclude_ref`` per CR 614.12).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "controller", None) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        oid = str(getattr(card, "object_id", "") or "")
        if not ref:
            continue
        if exclude_ref and (ref == exclude_ref or oid == exclude_ref):
            continue
        if not _is_battlefield_creature(host_or_query, card):
            continue
        if _effective_int_stat(host_or_query, card, "power") >= 4:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def controller_has_ferocious(
    host_or_query: Any,
    controller: str,
    exclude_ref: str = "",
) -> bool:
    """Return True if ``controller`` controls a creature with power 4 or greater."""
    return bool(qualifying_ferocious_creatures(host_or_query, controller, exclude_ref))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EngulfingSlagwurmIntent:
    controller: str
    source_ref: str
    combat_creature_ref: str
    lki_toughness: int | None = None
    capability: str = SLAGWURM_CAPABILITY


@dataclass(frozen=True)
class FrontierMastodonIntent:
    controller: str
    source_ref: str
    ferocious_met: bool
    capability: str = MASTODON_CAPABILITY


P2_B6_51_INTENT_TYPES = (
    EngulfingSlagwurmIntent,
    FrontierMastodonIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_engulfing_slagwurm(
    sink: Any,
    intent: EngulfingSlagwurmIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.combat_creature_ref)

    destroyed = False
    indestructible = False
    left_battlefield = False
    toughness = 0

    if _is_battlefield_creature(sink, target):
        toughness = _effective_int_stat(sink, target, "toughness")
        if "indestructible" in _card_keywords_lower(sink, target):
            indestructible = True
        else:
            _move_card_to_graveyard(sink, target, actor)
            destroyed = True
    else:
        left_battlefield = True
        if isinstance(intent.lki_toughness, int) and not isinstance(
            intent.lki_toughness, bool
        ):
            toughness = intent.lki_toughness
        elif target is not None:
            toughness = _effective_int_stat(sink, target, "toughness")

    life_gain = _gain_life(sink, actor, max(0, toughness))
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "combat_creature_ref": intent.combat_creature_ref,
        "destroyed": destroyed,
        "indestructible": indestructible,
        "left_battlefield": left_battlefield,
        "toughness": toughness,
        "life_gained": life_gain,
    }
    _log_event(
        sink,
        actor,
        SLAGWURM_EVENT,
        f"{SLAGWURM_NAME}: destroyed={destroyed}, indestructible={indestructible}, life_gained={life_gain}",
        details,
    )
    return actor, details


def _execute_frontier_mastodon(
    sink: Any,
    intent: FrontierMastodonIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.source_ref)
    qualifying = qualifying_ferocious_creatures(
        sink, actor, exclude_ref=intent.source_ref
    )
    ferocious_met = bool(qualifying) if card is not None else bool(intent.ferocious_met)
    counters_added = 0

    if card is not None and ferocious_met:
        counters = getattr(card, "counters", None)
        if counters is None:
            counters = {}
            setattr(card, "counters", counters)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counters_added = 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "ferocious_met": ferocious_met,
        "counters_added": counters_added,
        "qualifying_creatures": list(qualifying),
    }
    _log_event(
        sink,
        actor,
        MASTODON_EVENT,
        f"{MASTODON_NAME}: ferocious={ferocious_met}, counters_added={counters_added}",
        details,
    )
    return actor, details


def execute_p2_b6_51_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EngulfingSlagwurmIntent):
        return _execute_engulfing_slagwurm(sink, intent)
    if isinstance(intent, FrontierMastodonIntent):
        return _execute_frontier_mastodon(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b6-51 intent: {intent!r}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_51_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_51_OPS:
        return None
    controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raw_player = raw_effect.get("player")
        if isinstance(raw_player, str) and not raw_player.startswith("$"):
            controller = raw_player
    source_ref = str(
        getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound: dict[str, Any] = {
        "op": op,
        "p2_b6_51_version": 1,
        "controller": controller,
        "source_ref": source_ref,
    }
    context = getattr(item, "context", None)
    if op == SLAGWURM_OP:
        for key in ("combat_creature_ref", "that_creature_ref", "blocked_creature_ref", "blocking_creature_ref"):
            val = raw_effect.get(key)
            if isinstance(val, str) and val:
                bound["combat_creature_ref"] = val
                break
            if isinstance(context, Mapping):
                cval = context.get(key)
                if isinstance(cval, str) and cval:
                    bound["combat_creature_ref"] = cval
                    break
        lki = raw_effect.get("lki_toughness")
        if not isinstance(lki, int) and isinstance(context, Mapping):
            lki = context.get("lki_toughness")
        if isinstance(lki, int) and not isinstance(lki, bool):
            bound["lki_toughness"] = lki
    return bound


__all__ = [
    "COUNTERPOINT_ALLOWED_TYPES",
    "COUNTERPOINT_CAPABILITY",
    "COUNTERPOINT_DEPS",
    "COUNTERPOINT_HANDLER_ID",
    "COUNTERPOINT_NAME",
    "COUNTERPOINT_OP",
    "COUNTERPOINT_OPTION_PREFIX",
    "COUNTERPOINT_ORACLE_ID",
    "COUNTERPOINT_TEMPLATE_ID",
    "CounterpointCastGraveyardFreeIntent",
    "P2_B2_03_CAPABILITIES",
    "P2_B2_03_HANDLERS",
    "P2_B2_03_INTENT_TYPES",
    "P2_B2_03_OPS",
    "VAULT_112_CH3_CAPABILITY",
    "VAULT_112_CH3_DEPS",
    "VAULT_112_CH3_HANDLER_ID",
    "VAULT_112_CH3_OP",
    "VAULT_112_CH3_TEMPLATE_ID",
    "VAULT_112_NAME",
    "VAULT_112_OPTION_PREFIX",
    "VAULT_112_ORACLE_ID",
    "VAULT_11_CH1_CAPABILITY",
    "VAULT_11_CH1_DEPS",
    "VAULT_11_CH1_HANDLER_ID",
    "VAULT_11_CH1_OP",
    "VAULT_11_CH1_TEMPLATE_ID",
    "VAULT_11_NAME",
    "VAULT_11_ORACLE_ID",
    "VAULT_11_REVEAL_EVENT",
    "VAULT_11_VOTE_BODY",
    "VAULT_11_VOTE_CAPABILITY",
    "VAULT_11_VOTE_CH2_TEMPLATE_ID",
    "VAULT_11_VOTE_CH3_TEMPLATE_ID",
    "VAULT_11_VOTE_DEPS",
    "VAULT_11_VOTE_HANDLER_ID",
    "VAULT_11_VOTE_OP",
    "Vault112PayShuffleExileIntent",
    "Vault112PlayExiledFreeIntent",
    "Vault11ChapterOneHandler",
    "Vault11ChapterOneIntent",
    "Vault11RevealVotesIntent",
    "bind_p2_b2_03_effect",
    "counterpoint_cast_options",
    "counterpoint_option_pairs",
    "execute_counterpoint_cast_intent",
    "execute_p2_b2_03_intent",
    "execute_vault112_pay_shuffle_exile_intent",
    "execute_vault112_play_exiled_free_intent",
    "execute_vault11_chapter_one_intent",
    "execute_vault11_reveal_votes_intent",
    "extract_vault11_legal_refs",
    "is_vault11_secret_vote_decision",
    "parse_vault11_vote_response",
    "vault112_option_pairs",
    "vault112_play_options",
]
