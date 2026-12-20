"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-105`` (``p2-b3-45``).

Cards covered:
1. Denry Klin, Editor in Chief (``ba477a45-84cc-4a85-98e4-50dca3e58788``, NCC)
   - ``Denry Klin enters with your choice of a +1/+1, first strike, or
     vigilance counter on it.``
   - ``Whenever a nontoken creature you control enters, if Denry Klin has
     counters on it, put the same number of each kind of counter on that
     creature.``

2. Exotic Pets (``497cb281-e057-42fc-937d-512855b74159``, SNC)
   - ``Create two 1/1 blue Fish creature tokens with "This token can't be
     blocked." Then for each kind of counter among creatures you control, put
     a counter of that kind on either of those tokens.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DENRY_KLIN_ORACLE_ID = "ba477a45-84cc-4a85-98e4-50dca3e58788"
DENRY_KLIN_NAME = "Denry Klin, Editor in Chief"
DENRY_KLIN_ENTERS_WITH_CAPABILITY = "replacement.denry_klin.enters_with_counter_choice"
DENRY_KLIN_ETB_TRIGGER_CAPABILITY = "trigger.denry_klin.nontoken_etb_copy_counters"
DENRY_KLIN_ENTERS_WITH_TEMPLATE_ID = "p2-b3-45-denry-klin-enters-with-v1"
DENRY_KLIN_ETB_TRIGGER_TEMPLATE_ID = "p2-b3-45-denry-klin-etb-trigger-v1"
DENRY_KLIN_ENTERS_WITH_OP = "p2_b3_45_denry_klin_enters_with"
DENRY_KLIN_ETB_TRIGGER_OP = "p2_b3_45_denry_klin_etb_trigger"
DENRY_KLIN_ENTERS_WITH_HANDLER_ID = "choice.p2_b3_45.denry_klin_enters_with.v1"
DENRY_KLIN_ETB_TRIGGER_HANDLER_ID = "choice.p2_b3_45.denry_klin_etb_trigger.v1"
DENRY_KLIN_COUNTER_CHOICES: tuple[str, ...] = ("+1/+1", "first strike", "vigilance")
DENRY_KLIN_ENTERS_WITH_EVENT = "p2.b3_45.denry_klin.entered_with_counter"
DENRY_KLIN_COUNTERS_COPIED_EVENT = "p2.b3_45.denry_klin.counters_copied"

EXOTIC_PETS_ORACLE_ID = "497cb281-e057-42fc-937d-512855b74159"
EXOTIC_PETS_NAME = "Exotic Pets"
EXOTIC_PETS_CAPABILITY = "spell.exotic_pets.fish_tokens_and_counters"
EXOTIC_PETS_TEMPLATE_ID = "p2-b3-45-exotic-pets-v1"
EXOTIC_PETS_OP = "p2_b3_45_exotic_pets"
EXOTIC_PETS_HANDLER_ID = "choice.p2_b3_45.exotic_pets.v1"
EXOTIC_PETS_EVENT = "p2.b3_45.exotic_pets.resolved"
EXOTIC_PETS_TOKEN_COUNT = 2

P2_B3_45_ORACLE_IDS: dict[str, str] = {
    DENRY_KLIN_NAME: DENRY_KLIN_ORACLE_ID,
    EXOTIC_PETS_NAME: EXOTIC_PETS_ORACLE_ID,
}

P2_B3_45_OPS: frozenset[str] = frozenset(
    {
        DENRY_KLIN_ENTERS_WITH_OP,
        DENRY_KLIN_ETB_TRIGGER_OP,
        EXOTIC_PETS_OP,
    }
)

FISH_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Fish",
    "type_line": "Token Creature — Fish",
    "types": ["Creature"],
    "subtypes": ["Fish"],
    "supertypes": [],
    "colors": ["U"],
    "power": 1,
    "toughness": 1,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
    "oracle_text": "This token can't be blocked.",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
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


def _is_on_battlefield(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if zone == "battlefield":
        return True
    controller = getattr(card, "controller", None)
    if controller and controller in sink.state.players:
        bf = sink.state.players[controller].zones.get("battlefield")
        if bf is not None and card.object_id in bf:
            return True
    return False


def is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_creature_row(row: Any) -> bool:
    tl = getattr(row, "type_line", None)
    if not isinstance(tl, str) or not tl.strip():
        ann = getattr(row, "annotations", None)
        if isinstance(ann, Mapping):
            tl = ann.get("type_line")
    if not isinstance(tl, str) or not tl.strip():
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_token_card(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    if getattr(card, "token_definition", None) is not None:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("is_token", False)):
        return True
    return False


def _positive_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return {}
    result: dict[str, int] = {}
    for kind, count in counters.items():
        val = int(count)
        if val > 0:
            result[str(kind)] = val
    return dict(sorted(result.items()))


def collect_counter_kinds_among_creatures(query: Any, actor: str) -> tuple[str, ...]:
    """Return sorted distinct counter kinds with count > 0 among creatures controlled by ``actor``."""
    kinds: set[str] = set()
    rows = query.objects(zones=("battlefield",), controller=actor)
    for row in rows:
        if getattr(row, "controller", None) != actor:
            continue
        if not is_creature_row(row):
            continue
        counters = getattr(row, "counters", None)
        if not isinstance(counters, Mapping):
            continue
        for kind, count in counters.items():
            if int(count) > 0:
                kinds.add(str(kind))
    return tuple(sorted(kinds))


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DenryKlinEntersWithIntent:
    actor: str
    source_ref: str
    counter_kind: str
    reason: str = "Denry Klin, Editor in Chief enters-with counter choice"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("DenryKlinEntersWithIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("DenryKlinEntersWithIntent requires source_ref")
        if self.counter_kind not in DENRY_KLIN_COUNTER_CHOICES:
            raise SemanticNodeError(
                f"DenryKlinEntersWithIntent invalid counter_kind: {self.counter_kind!r}"
            )


@dataclass(frozen=True, slots=True)
class DenryKlinEtbTriggerIntent:
    actor: str
    source_ref: str
    target_creature_ref: str
    lki_counters: tuple[tuple[str, int], ...] = ()
    reason: str = "Denry Klin, Editor in Chief ETB counter copy trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("DenryKlinEtbTriggerIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("DenryKlinEtbTriggerIntent requires source_ref")
        if not self.target_creature_ref or not isinstance(self.target_creature_ref, str):
            raise SemanticNodeError("DenryKlinEtbTriggerIntent requires target_creature_ref")
        for kind, count in self.lki_counters:
            if not isinstance(kind, str) or not kind or int(count) <= 0:
                raise SemanticNodeError(
                    f"DenryKlinEtbTriggerIntent invalid lki_counters entry: {(kind, count)!r}"
                )


@dataclass(frozen=True, slots=True)
class ExoticPetsIntent:
    actor: str
    token_refs: tuple[str, ...] = ()
    counter_assignments: tuple[tuple[str, str], ...] = ()
    reason: str = "Exotic Pets resolution"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ExoticPetsIntent requires actor")
        for kind, ref in self.counter_assignments:
            if not isinstance(kind, str) or not kind:
                raise SemanticNodeError(f"ExoticPetsIntent invalid counter kind: {kind!r}")
            if not isinstance(ref, str) or not ref:
                raise SemanticNodeError(f"ExoticPetsIntent invalid target token ref: {ref!r}")


P2_B3_45_INTENT_TYPES = (
    DenryKlinEntersWithIntent,
    DenryKlinEtbTriggerIntent,
    ExoticPetsIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_45_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, DenryKlinEntersWithIntent):
        return intent.actor, _execute_denry_klin_enters_with(sink, intent)
    if isinstance(intent, DenryKlinEtbTriggerIntent):
        return intent.actor, _execute_denry_klin_etb_trigger(sink, intent)
    if isinstance(intent, ExoticPetsIntent):
        return intent.actor, _execute_exotic_pets(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_45 intent: {type(intent).__name__}")


def _execute_denry_klin_enters_with(
    sink: Any, intent: DenryKlinEntersWithIntent
) -> dict[str, Any]:
    card = _card_by_ref(sink, intent.source_ref)
    if card is None:
        _emit_event(
            sink,
            DENRY_KLIN_ENTERS_WITH_EVENT,
            f"{DENRY_KLIN_NAME} not found for enters-with counter.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "counter_kind": intent.counter_kind,
                "placed": False,
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {"placed": False, "source_ref": intent.source_ref, "counter_kind": intent.counter_kind}

    card.counters[intent.counter_kind] = int(card.counters.get(intent.counter_kind, 0)) + 1
    _emit_event(
        sink,
        DENRY_KLIN_ENTERS_WITH_EVENT,
        f"{DENRY_KLIN_NAME} enters with a {intent.counter_kind} counter.",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "counter_kind": intent.counter_kind,
            "placed": True,
            "total": int(card.counters[intent.counter_kind]),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "placed": True,
        "source_ref": intent.source_ref,
        "counter_kind": intent.counter_kind,
        "total": int(card.counters[intent.counter_kind]),
    }


def _execute_denry_klin_etb_trigger(
    sink: Any, intent: DenryKlinEtbTriggerIntent
) -> dict[str, Any]:
    if intent.target_creature_ref == intent.source_ref:
        return {"copied": {}, "skipped_reason": "self"}

    target = _card_by_ref(sink, intent.target_creature_ref)
    if target is None or not _is_on_battlefield(sink, target):
        _emit_event(
            sink,
            DENRY_KLIN_COUNTERS_COPIED_EVENT,
            f"{DENRY_KLIN_NAME} trigger had no entering creature on battlefield.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_creature_ref,
                "copied": {},
                "skipped_reason": "target_missing",
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {"copied": {}, "skipped_reason": "target_missing"}

    if getattr(target, "controller", None) != intent.actor:
        return {"copied": {}, "skipped_reason": "wrong_controller"}
    if is_token_card(target):
        return {"copied": {}, "skipped_reason": "is_token"}
    if not is_creature_card(sink, target):
        return {"copied": {}, "skipped_reason": "not_creature"}

    source = _card_by_ref(sink, intent.source_ref)
    if source is not None and _is_on_battlefield(sink, source):
        source_counters = _positive_counters(source)
    else:
        source_counters = {k: int(v) for k, v in intent.lki_counters if int(v) > 0}

    if not source_counters:
        _emit_event(
            sink,
            DENRY_KLIN_COUNTERS_COPIED_EVENT,
            f"{DENRY_KLIN_NAME} had no counters to copy.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_creature_ref,
                "copied": {},
                "skipped_reason": "no_counters",
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {"copied": {}, "skipped_reason": "no_counters"}

    copied: dict[str, int] = {}
    for kind, amount in sorted(source_counters.items()):
        target.counters[kind] = int(target.counters.get(kind, 0)) + amount
        copied[kind] = amount

    _emit_event(
        sink,
        DENRY_KLIN_COUNTERS_COPIED_EVENT,
        f"{DENRY_KLIN_NAME} put {copied} on {target.printed_name}.",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_creature_ref,
            "copied": dict(copied),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "copied": dict(copied),
        "source_ref": intent.source_ref,
        "target_ref": intent.target_creature_ref,
    }


def _create_fish_tokens(sink: Any, actor: str, reason: str) -> tuple[str, ...]:
    from ..token_creation import create_tokens

    created_refs = create_tokens(
        sink,
        actor,
        name="Fish Token",
        quantity=EXOTIC_PETS_TOKEN_COUNT,
        tapped=False,
        characteristics=dict(FISH_TOKEN_CHARACTERISTICS),
        reason=reason,
    )
    for ref in created_refs:
        tok = _card_by_ref(sink, ref)
        if tok is not None:
            if not isinstance(getattr(tok, "annotations", None), dict):
                tok.annotations = {}
            tok.annotations["cant_be_blocked"] = True
            tok.annotations["oracle_text"] = "This token can't be blocked."
    return tuple(str(r) for r in created_refs)


def _execute_exotic_pets(sink: Any, intent: ExoticPetsIntent) -> dict[str, Any]:
    if intent.token_refs:
        token_refs = tuple(intent.token_refs)
    else:
        token_refs = _create_fish_tokens(sink, intent.actor, intent.reason)

    allowed_refs = set(token_refs)
    slot_map: dict[str, str] = {}
    if len(token_refs) >= 1:
        slot_map["fish_1"] = token_refs[0]
    if len(token_refs) >= 2:
        slot_map["fish_2"] = token_refs[1]
    placed: list[dict[str, str]] = []
    for counter_kind, target_ref in intent.counter_assignments:
        resolved_ref = slot_map.get(target_ref, target_ref)
        if resolved_ref not in allowed_refs:
            continue
        tok = _card_by_ref(sink, resolved_ref)
        if tok is None or not _is_on_battlefield(sink, tok):
            continue
        tok.counters[counter_kind] = int(tok.counters.get(counter_kind, 0)) + 1
        placed.append({"counter_kind": counter_kind, "token_ref": resolved_ref})

    _emit_event(
        sink,
        EXOTIC_PETS_EVENT,
        (
            f"{EXOTIC_PETS_NAME} created {len(token_refs)} Fish token(s) "
            f"and placed {len(placed)} counter(s)."
        ),
        {
            "controller": intent.actor,
            "token_refs": token_refs,
            "counters_placed": tuple(placed),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "token_refs": token_refs,
        "counters_placed": tuple(placed),
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_45_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_45_OPS:
        return None
    if raw_effect.get("p2_b3_45_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_45_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op == DENRY_KLIN_ETB_TRIGGER_OP:
        details = getattr(item, "event_details", None) or getattr(item, "details", None)
        if isinstance(details, Mapping):
            target_ref = details.get("card_ref") or details.get("card") or details.get("entered_ref")
            if isinstance(target_ref, str) and target_ref:
                bound["_target_creature_ref"] = target_ref

    return bound
