"""Stage B runtime handlers, binders, and intents for P2 Batch ``p2-b3-02`` (``p2-sb-62``).

Covers 2 single-card bundles:
1. The Sixth Doctor (``49cb8d81-d8a0-4ae7-9750-6788a3e9c81b``, ``{4}{G}{U}``)
   - Time Lord's Prerogative — Whenever you cast a historic spell, copy it, except
     the copy isn't legendary. This ability triggers only once each turn.
     (Artifacts, legendaries, and Sagas are historic. A copy of a permanent spell
     becomes a token.)
   - CR 603.2i (once each turn per permanent object), CR 700.6 (historic),
     CR 707.10 (copying spells including LKI if original left stack),
     CR 707.10f (copy of a permanent spell resolves as a nonlegendary token).
2. The Toymaker's Trap (``8e93ea21-5e3f-448e-a175-96c8438c328e``, ``{2}{B}``)
   - At the beginning of your upkeep, secretly choose a number between 1 and 5
     that hasn't been chosen. If you do, an opponent guesses which number you
     chose, then you reveal the number you chose. If they guessed wrong, they
     lose life equal to the number they guessed and you draw a card. If they
     guessed right, sacrifice this enchantment.
   - Hidden-info invariant: while an opponent is guessing, the chosen secret
     number is strictly withheld from opponent ``StateProjector`` packets,
     decision payloads, and public logs until the reveal step.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

THE_SIXTH_DOCTOR_NAME = "The Sixth Doctor"
THE_SIXTH_DOCTOR_ORACLE_ID = "49cb8d81-d8a0-4ae7-9750-6788a3e9c81b"
THE_SIXTH_DOCTOR_COPY_OP = "p2_b3_02_the_sixth_doctor_copy"
THE_SIXTH_DOCTOR_TEMPLATE_ID = "p2-b3-02-the-sixth-doctor-historic-copy-v1"
THE_SIXTH_DOCTOR_CAPABILITY = "trigger.spell_cast.the_sixth_doctor_historic_copy"
THE_SIXTH_DOCTOR_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "trigger.usage.once_per_turn",
)
THE_SIXTH_DOCTOR_USAGE_ANNOTATION = "sixth_doctor_triggered_turns"
THE_SIXTH_DOCTOR_SNAPSHOT_CONTEXT = "sixth_doctor_spell_snapshot"

THE_TOYMAKERS_TRAP_NAME = "The Toymaker's Trap"
THE_TOYMAKERS_TRAP_ORACLE_ID = "8e93ea21-5e3f-448e-a175-96c8438c328e"
THE_TOYMAKERS_TRAP_UPKEEP_OP = "p2_b3_02_the_toymakers_trap_upkeep"
THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP = "p2_b3_02_the_toymakers_trap_pick_opponent"
THE_TOYMAKERS_TRAP_GUESS_OP = "p2_b3_02_the_toymakers_trap_opponent_guess"
THE_TOYMAKERS_TRAP_TEMPLATE_ID = "p2-b3-02-the-toymakers-trap-upkeep-v1"
THE_TOYMAKERS_TRAP_CAPABILITY = "trigger.upkeep.toymakers_trap_secret_number"
THE_TOYMAKERS_TRAP_DEPS: tuple[str, ...] = (
    "life.change.effect",
    "trigger.placement.apnap",
)
THE_TOYMAKERS_TRAP_SECRET_HANDLER_ID = "choice.p2-b3-02.toymakers-trap-secret.v1"
THE_TOYMAKERS_TRAP_OPPONENT_HANDLER_ID = "choice.p2-b3-02.toymakers-trap-opponent.v1"
THE_TOYMAKERS_TRAP_GUESS_HANDLER_ID = "choice.p2-b3-02.toymakers-trap-guess.v1"
THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION = "toymakers_trap_chosen_numbers"
THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT = "toymakers_trap_pending_secret"
THE_TOYMAKERS_TRAP_OPPONENT_CONTEXT = "toymakers_trap_guessing_opponent"
THE_TOYMAKERS_TRAP_CONTINUATION_CONTEXT = "toymakers_trap_continuation"
THE_TOYMAKERS_TRAP_NUMBERS: tuple[int, ...] = (1, 2, 3, 4, 5)

P2_B3_02_OPS = frozenset({
    THE_SIXTH_DOCTOR_COPY_OP,
    THE_TOYMAKERS_TRAP_UPKEEP_OP,
    THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP,
    THE_TOYMAKERS_TRAP_GUESS_OP,
})

P2_B3_02_CAPABILITIES: tuple[str, ...] = (
    THE_SIXTH_DOCTOR_CAPABILITY,
    THE_TOYMAKERS_TRAP_CAPABILITY,
)

P2_B3_02_ORACLE_IDS: dict[str, str] = {
    THE_SIXTH_DOCTOR_NAME: THE_SIXTH_DOCTOR_ORACLE_ID,
    THE_TOYMAKERS_TRAP_NAME: THE_TOYMAKERS_TRAP_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _current_resolving_item(sink: Any, stack_ref: str, actor: str, allowed_kinds: frozenset[str]) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if (
                item.controller != actor
                or item.kind not in allowed_kinds
                or item.context.get("currently_resolving") is not True
            ):
                raise SemanticNodeError("Stack item is not currently resolving for this actor")
            return item
    raise SemanticNodeError(f"Resolving stack item not found: {stack_ref}")


def _source_identity_for_item(host: Any, item: Any) -> tuple[str, str, str]:
    source_oid = str(item.source_object_id or "")
    source_logical = str(item.context.get("source_logical_object_id") or "")
    source_ref = str(item.context.get("source_ref") or "")
    if source_oid:
        card = host.state.cards.get(source_oid)
        if card is not None:
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
            if not source_ref:
                source_ref = str(card.ref or "")
    return source_oid, source_logical, source_ref


def _living_opponents(host: Any, controller: str) -> tuple[str, ...]:
    active = tuple(getattr(host, "active_seats", None) or ())
    if not active:
        active = tuple(
            seat for seat, p in host.state.players.items()
            if not getattr(p, "eliminated", False) and not getattr(p, "lost", False)
        )
    return tuple(sorted(seat for seat in active if seat != controller))


def is_historic_type_line_p2_b3_02(type_line: str) -> bool:
    """CR 700.6: A card or spell is historic if it's an artifact, legendary, or a Saga."""
    types, subtypes, supertypes = type_parts(str(type_line or ""))
    return bool(
        "artifact" in types
        or "legendary" in supertypes
        or "saga" in subtypes
    )


def strip_legendary_characteristics_p2_b3_02(characteristics: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep copy of ``characteristics`` with the legendary supertype removed."""
    cleaned = copy.deepcopy(dict(characteristics))
    raw_tl = str(cleaned.get("type_line") or "")
    if raw_tl:
        parts = raw_tl.split("—", 1)
        left_tokens = [tok for tok in parts[0].split() if tok.casefold() != "legendary"]
        left = " ".join(left_tokens)
        if len(parts) == 2:
            cleaned["type_line"] = f"{left} — {parts[1].strip()}" if left else parts[1].strip()
        else:
            cleaned["type_line"] = left
    if "supertypes" in cleaned and isinstance(cleaned["supertypes"], (list, tuple, set)):
        cleaned["supertypes"] = [
            s for s in cleaned["supertypes"] if str(s).casefold() != "legendary"
        ]
    return cleaned


def sixth_doctor_turn_key(host: Any, source_oid: str, source_logical: str) -> str:
    current = getattr(host.state, "current_turn", None)
    turn_id = str(getattr(current, "turn_id", "") or "")
    active = str(getattr(current, "player", "") or "")
    return f"{turn_id}:{active}:{source_oid}:{source_logical}"


def sixth_doctor_has_triggered_this_turn(host: Any, source: Any) -> bool:
    key = sixth_doctor_turn_key(host, str(source.object_id), str(source.logical_object_id))
    used = (source.annotations or {}).get(THE_SIXTH_DOCTOR_USAGE_ANNOTATION)
    return isinstance(used, (list, tuple, set)) and key in used


def record_sixth_doctor_triggered_this_turn(host: Any, source: Any) -> None:
    key = sixth_doctor_turn_key(host, str(source.object_id), str(source.logical_object_id))
    used = list((source.annotations or {}).get(THE_SIXTH_DOCTOR_USAGE_ANNOTATION) or ())
    if key not in used:
        used.append(key)
    source.annotations[THE_SIXTH_DOCTOR_USAGE_ANNOTATION] = used


def toymakers_trap_chosen_numbers(card: Any | None) -> tuple[int, ...]:
    """Return sorted ints already chosen (and revealed) for this Toymaker's Trap object."""
    if card is None:
        return ()
    raw = (card.annotations or {}).get(THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION) or ()
    nums: list[int] = []
    for v in raw:
        try:
            iv = int(v)
        except (TypeError, ValueError):
            continue
        if iv in THE_TOYMAKERS_TRAP_NUMBERS and iv not in nums:
            nums.append(iv)
    return tuple(sorted(nums))


def toymakers_trap_available_numbers(card: Any | None) -> tuple[int, ...]:
    chosen = set(toymakers_trap_chosen_numbers(card))
    return tuple(n for n in THE_TOYMAKERS_TRAP_NUMBERS if n not in chosen)


def capture_spell_copy_snapshot_p2_b3_02(host: Any, item: Any) -> dict[str, Any]:
    """Capture an immutable spell snapshot so The Sixth Doctor still copies via LKI."""
    original_card = host.state.cards.get(item.card_object_id or "") if item.card_object_id else None
    copiable: dict[str, Any] = {}
    if original_card is not None:
        if callable(getattr(host, "_spell_copy_characteristics", None)):
            copiable = copy.deepcopy(dict(host._spell_copy_characteristics(original_card)))
        else:
            copiable = copy.deepcopy(dict(host._copyable_characteristics(original_card)))
    return {
        "stack_ref": str(item.ref),
        "kind": str(item.kind),
        "label": str(item.label),
        "controller": str(item.controller),
        "card_object_id": str(item.card_object_id) if item.card_object_id else None,
        "source_object_id": str(item.source_object_id) if item.source_object_id else None,
        "semantic_key": str(item.semantic_key) if item.semantic_key else None,
        "targets": [str(t) for t in (item.targets or ())],
        "modes": copy.deepcopy(list(item.modes or ())),
        "x_value": item.x_value,
        "chosen_face": item.chosen_face,
        "notes": item.notes,
        "default_destination": item.default_destination,
        "referred_object_ids": copy.deepcopy(list(item.referred_object_ids or ())),
        "target_groups": copy.deepcopy(dict(item.context.get("target_groups") or {})),
        "target_snapshots": copy.deepcopy(dict(item.context.get("target_snapshots") or {})),
        "copiable_characteristics": copiable,
        "context": copy.deepcopy(
            {
                k: v
                for k, v in dict(item.context).items()
                if k not in {"currently_resolving", "event"}
            }
        ),
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheSixthDoctorCopyIntent:
    """Copy a historic spell on the stack (or from LKI snapshot), except nonlegendary."""

    actor: str
    stack_ref: str
    source_stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    spell_snapshot: Mapping[str, Any]
    reason: str = THE_SIXTH_DOCTOR_NAME


@dataclass(frozen=True, slots=True)
class ToymakersTrapSecretChosenIntent:
    """Record controller's secret choice privately in the resolving item's context."""

    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    secret_number: int
    available_numbers: tuple[int, ...]
    living_opponents: tuple[str, ...]
    reason: str = THE_TOYMAKERS_TRAP_NAME


@dataclass(frozen=True, slots=True)
class ToymakersTrapOpponentPickedIntent:
    """Record which opponent the controller chose to guess."""

    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_opponent: str
    reason: str = THE_TOYMAKERS_TRAP_NAME


@dataclass(frozen=True, slots=True)
class ToymakersTrapResolveGuessIntent:
    """Reveal the secret number and apply wrong-guess or right-guess outcome."""

    actor: str
    stack_ref: str
    controller: str
    guessing_opponent: str
    source_object_id: str
    source_logical_object_id: str
    guessed_number: int
    reason: str = THE_TOYMAKERS_TRAP_NAME


P2_B3_02_INTENT_TYPES = (
    TheSixthDoctorCopyIntent,
    ToymakersTrapSecretChosenIntent,
    ToymakersTrapOpponentPickedIntent,
    ToymakersTrapResolveGuessIntent,
)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_02_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving ``p2-b3-02`` stack items to committed facts."""
    op = raw_effect.get("op")
    if op not in P2_B3_02_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    if op == THE_SIXTH_DOCTOR_COPY_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("The Sixth Doctor trigger requires a resolving triggered ability")
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        source_stack_ref = str(
            raw_effect.get("source_stack_ref")
            or item.context.get("source_stack")
            or ""
        )
        snapshot = item.context.get(THE_SIXTH_DOCTOR_SNAPSHOT_CONTEXT)
        if not isinstance(snapshot, Mapping):
            target_item = next(
                (s for s in reversed(host.state.stack) if s.ref == source_stack_ref),
                None,
            )
            if target_item is not None and target_item.kind in {"spell", "spell_copy"}:
                snapshot = capture_spell_copy_snapshot_p2_b3_02(host, target_item)
            else:
                snapshot = {}
        return {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_stack_ref": source_stack_ref or str(snapshot.get("stack_ref") or ""),
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
            "spell_snapshot": copy.deepcopy(dict(snapshot)),
        }

    if op == THE_TOYMAKERS_TRAP_UPKEEP_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("The Toymaker's Trap upkeep requires a resolving triggered ability")
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        source_card = host.state.cards.get(source_oid) if source_oid else None
        available = list(toymakers_trap_available_numbers(source_card))
        chosen = list(toymakers_trap_chosen_numbers(source_card))
        opponents = list(_living_opponents(host, item.controller))
        return {
            **dict(raw_effect),
            "controller": item.controller,
            "player": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
            "available_numbers": available,
            "previously_revealed": chosen,
            "living_opponents": opponents,
        }

    if op == THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP:
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        opponents = list(_living_opponents(host, item.controller))
        return {
            **dict(raw_effect),
            "controller": item.controller,
            "player": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
            "living_opponents": opponents,
            "continuation": True,
        }

    if op == THE_TOYMAKERS_TRAP_GUESS_OP:
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        source_card = host.state.cards.get(source_oid) if source_oid else None
        guessing_opponent = str(
            raw_effect.get("guessing_opponent")
            or item.context.get(THE_TOYMAKERS_TRAP_OPPONENT_CONTEXT)
            or ""
        )
        # SECURITY: NEVER bind or include the secret number here!
        # The opponent's choice handler and packet must only see public info.
        return {
            **dict(raw_effect),
            "controller": item.controller,
            "player": guessing_opponent,
            "guessing_opponent": guessing_opponent,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
            "previously_revealed": list(toymakers_trap_chosen_numbers(source_card)),
            "guess_options": list(THE_TOYMAKERS_TRAP_NUMBERS),
            "continuation": True,
        }

    return None


# ---------------------------------------------------------------------------
# Intent executors (invoked from creation_execution.py)
# ---------------------------------------------------------------------------

def execute_p2_b3_02_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TheSixthDoctorCopyIntent):
        return intent.actor, _execute_the_sixth_doctor_copy(sink, intent)
    if isinstance(intent, ToymakersTrapSecretChosenIntent):
        return intent.actor, _execute_toymakers_trap_secret_chosen(sink, intent)
    if isinstance(intent, ToymakersTrapOpponentPickedIntent):
        return intent.actor, _execute_toymakers_trap_opponent_picked(sink, intent)
    if isinstance(intent, ToymakersTrapResolveGuessIntent):
        return intent.actor, _execute_toymakers_trap_resolve_guess(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_02 intent: {type(intent).__name__}")


def _execute_the_sixth_doctor_copy(sink: Any, intent: TheSixthDoctorCopyIntent) -> dict[str, Any]:
    from .. import spell_copy_engine_adapter as copy_events
    from ..entity_models import StackItem

    _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"triggered_ability", "triggered_ability_copy"}))

    snap = dict(intent.spell_snapshot or {})
    source_stack_ref = intent.source_stack_ref or str(snap.get("stack_ref") or "")
    live_target = next(
        (s for s in reversed(sink.state.stack) if s.ref == source_stack_ref and s.kind in {"spell", "spell_copy"}),
        None,
    )

    if live_target is not None:
        original_card = sink.state.cards.get(live_target.card_object_id or "")
        raw_chars = (
            sink._spell_copy_characteristics(original_card)
            if original_card is not None and callable(getattr(sink, "_spell_copy_characteristics", None))
            else sink._copyable_characteristics(original_card)
            if original_card is not None
            else dict(snap.get("copiable_characteristics") or {})
        )
        nonlegendary_chars = strip_legendary_characteristics_p2_b3_02(raw_chars)
        target_groups = copy.deepcopy(dict(live_target.context.get("target_groups") or {}))
        target_snapshots = copy.deepcopy(dict(live_target.context.get("target_snapshots") or {}))
        copied = sink._copy_stack_item(
            controller=intent.actor,
            target=live_target,
            targets=list(live_target.targets or ()),
            target_groups=target_groups,
            reason=intent.reason,
            target_snapshots=target_snapshots,
            copiable_characteristics=nonlegendary_chars,
        )
        sink._log(
            intent.actor,
            "the_sixth_doctor.copy_historic_spell",
            f"The Sixth Doctor copied {live_target.label} as nonlegendary {copied.ref}.",
            {
                "source_stack": live_target.ref,
                "copy_stack": copied.ref,
                "nonlegendary": True,
                "lki": False,
            },
            importance=2,
        )
        return {
            "copied": True,
            "copy_stack_ref": copied.ref,
            "source_stack_ref": live_target.ref,
            "nonlegendary": True,
            "lki": False,
        }

    # CR 707.10: original spell left the stack before resolution — copy from LKI snapshot.
    if not snap:
        return {"copied": False, "reason": "no_snapshot"}

    nonlegendary_chars = strip_legendary_characteristics_p2_b3_02(
        dict(snap.get("copiable_characteristics") or {"name": str(snap.get("label") or "Spell"), "type_line": "Artifact"})
    )
    original_types, _, _ = type_parts(str(nonlegendary_chars.get("type_line") or ""))
    permanent_spell = bool(original_types and not original_types.intersection({"instant", "sorcery"}))
    orig_card = sink.state.cards.get(str(snap.get("card_object_id") or ""))
    copy_object = sink._create_copy_object(
        controller=intent.actor,
        source=orig_card,
        characteristics=nonlegendary_chars,
        object_kind="spell_copy",
        zone="stack",
    )
    ref = sink._next_ref("S")
    new_context = copy.deepcopy(dict(snap.get("context") or {}))
    new_context["copied_from_stack"] = source_stack_ref
    new_context["targets_revalidated"] = False
    new_context["permanent_spell_copy"] = permanent_spell
    copied = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell_copy",
        controller=intent.actor,
        label=f"{snap.get('label') or 'Spell'} copy",
        card_object_id=copy_object.object_id,
        source_object_id=snap.get("source_object_id"),
        semantic_key=snap.get("semantic_key"),
        targets=[str(t) for t in (snap.get("targets") or ())],
        modes=copy.deepcopy(list(snap.get("modes") or ())),
        x_value=snap.get("x_value"),
        chosen_face=snap.get("chosen_face"),
        notes=snap.get("notes"),
        default_destination=snap.get("default_destination"),
        visibility=list(sink.seats),
        referred_object_ids=copy.deepcopy(list(snap.get("referred_object_ids") or ())),
        context=new_context,
    )
    sink.state.stack.append(copied)
    copy_events.dispatch_normalized_spell_copy_event(sink, copied, source_stack_ref)
    sink._log(
        intent.actor,
        "the_sixth_doctor.copy_historic_spell",
        f"The Sixth Doctor copied {snap.get('label') or source_stack_ref} (LKI) as nonlegendary {copied.ref}.",
        {
            "source_stack": source_stack_ref,
            "copy_stack": copied.ref,
            "nonlegendary": True,
            "lki": True,
        },
        importance=2,
    )
    return {
        "copied": True,
        "copy_stack_ref": copied.ref,
        "source_stack_ref": source_stack_ref,
        "nonlegendary": True,
        "lki": True,
    }


def _execute_toymakers_trap_secret_chosen(sink: Any, intent: ToymakersTrapSecretChosenIntent) -> dict[str, Any]:
    item = _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"triggered_ability", "triggered_ability_copy"}))
    if intent.secret_number not in THE_TOYMAKERS_TRAP_NUMBERS:
        raise SemanticNodeError(f"Secret number must be between 1 and 5, got {intent.secret_number}")
    if intent.secret_number not in intent.available_numbers:
        raise SemanticNodeError(f"Secret number {intent.secret_number} has already been chosen")

    # Store privately on the resolving stack item's context (NOT projected to opponents!).
    item.context[THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT] = int(intent.secret_number)

    # Emit a non-leaking log entry that reveals nothing about which number was chosen.
    sink._log(
        intent.actor,
        "the_toymakers_trap.secret_chosen",
        f"{intent.actor} secretly chose a number for {THE_TOYMAKERS_TRAP_NAME}.",
        {"source_object_id": intent.source_object_id},
        importance=1,
    )

    living_opps = list(intent.living_opponents)
    if not living_opps:
        # No living opponent to guess: reveal and record the chosen number, no further effect.
        source_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
        if source_card is not None and str(source_card.logical_object_id) == intent.source_logical_object_id:
            chosen = list(toymakers_trap_chosen_numbers(source_card))
            if intent.secret_number not in chosen:
                chosen.append(int(intent.secret_number))
                chosen.sort()
            source_card.annotations[THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION] = chosen
        item.context.pop(THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT, None)
        return {"secret_recorded": True, "no_opponents": True}

    if len(living_opps) == 1:
        sole_opp = living_opps[0]
        item.context[THE_TOYMAKERS_TRAP_OPPONENT_CONTEXT] = sole_opp
        return {
            "secret_recorded": True,
            "prepend_effects": [
                {
                    "op": THE_TOYMAKERS_TRAP_GUESS_OP,
                    "p2_b3_02_version": 1,
                    "guessing_opponent": sole_opp,
                }
            ],
        }

    # Multiple living opponents: controller chooses which opponent guesses.
    return {
        "secret_recorded": True,
        "prepend_effects": [
            {
                "op": THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP,
                "p2_b3_02_version": 1,
            }
        ],
    }


def _execute_toymakers_trap_opponent_picked(sink: Any, intent: ToymakersTrapOpponentPickedIntent) -> dict[str, Any]:
    item = _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"triggered_ability", "triggered_ability_copy"}))
    living_opps = _living_opponents(sink, intent.actor)
    if intent.chosen_opponent not in living_opps:
        raise SemanticNodeError(f"Chosen opponent {intent.chosen_opponent!r} is not a living opponent")
    item.context[THE_TOYMAKERS_TRAP_OPPONENT_CONTEXT] = intent.chosen_opponent
    return {
        "chosen_opponent": intent.chosen_opponent,
        "prepend_effects": [
            {
                "op": THE_TOYMAKERS_TRAP_GUESS_OP,
                "p2_b3_02_version": 1,
                "guessing_opponent": intent.chosen_opponent,
            }
        ],
    }


def _execute_toymakers_trap_resolve_guess(sink: Any, intent: ToymakersTrapResolveGuessIntent) -> dict[str, Any]:
    item = _current_resolving_item(sink, intent.stack_ref, intent.controller, frozenset({"triggered_ability", "triggered_ability_copy"}))
    if intent.guessed_number not in THE_TOYMAKERS_TRAP_NUMBERS:
        raise SemanticNodeError(f"Guess must be between 1 and 5, got {intent.guessed_number}")
    raw_secret = item.context.pop(THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT, None)
    item.context.pop(THE_TOYMAKERS_TRAP_OPPONENT_CONTEXT, None)
    if raw_secret is None:
        raise SemanticNodeError("No pending secret number found for The Toymaker's Trap")
    secret = int(raw_secret)
    guess = int(intent.guessed_number)

    # Record revealed secret number on the permanent if still the same object.
    source_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    same_object_on_bf = (
        source_card is not None
        and str(source_card.logical_object_id) == intent.source_logical_object_id
        and source_card.zone == "battlefield"
    )
    if source_card is not None and str(source_card.logical_object_id) == intent.source_logical_object_id:
        chosen = list(toymakers_trap_chosen_numbers(source_card))
        if secret not in chosen:
            chosen.append(secret)
            chosen.sort()
        source_card.annotations[THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION] = chosen

    guessed_right = guess == secret
    sink._log(
        intent.controller,
        "the_toymakers_trap.reveal",
        (
            f"{intent.controller} revealed {secret}; {intent.guessing_opponent} guessed {guess} "
            f"({'RIGHT' if guessed_right else 'WRONG'})."
        ),
        {
            "controller": intent.controller,
            "opponent": intent.guessing_opponent,
            "secret": secret,
            "guess": guess,
            "guessed_right": guessed_right,
        },
        importance=2,
    )

    if guessed_right:
        sacrificed = False
        if same_object_on_bf and source_card.controller == intent.controller:
            sink.move_card(
                source_card.object_id,
                "graveyard",
                reason="sacrifice",
            )
            sacrificed = True
        return {
            "revealed": secret,
            "guess": guess,
            "guessed_right": True,
            "sacrificed": sacrificed,
            "life_lost": 0,
            "drew": 0,
        }

    # Wrong guess: opponent loses life equal to the number they GUESSED, controller draws a card.
    if callable(getattr(sink, "_change_life", None)):
        sink._change_life(intent.guessing_opponent, -guess, actor=intent.controller, reason=intent.reason)
    else:
        sink.state.players[intent.guessing_opponent].life -= guess
    sink.draw(intent.controller, 1)
    return {
        "revealed": secret,
        "guess": guess,
        "guessed_right": False,
        "sacrificed": False,
        "life_lost": guess,
        "drew": 1,
    }


P2_B3_02_HANDLERS: tuple[Any, ...] = ()

__all__ = [
    "P2_B3_02_CAPABILITIES",
    "P2_B3_02_HANDLERS",
    "P2_B3_02_INTENT_TYPES",
    "P2_B3_02_OPS",
    "P2_B3_02_ORACLE_IDS",
    "THE_SIXTH_DOCTOR_CAPABILITY",
    "THE_SIXTH_DOCTOR_COPY_OP",
    "THE_SIXTH_DOCTOR_DEPS",
    "THE_SIXTH_DOCTOR_NAME",
    "THE_SIXTH_DOCTOR_ORACLE_ID",
    "THE_SIXTH_DOCTOR_SNAPSHOT_CONTEXT",
    "THE_SIXTH_DOCTOR_TEMPLATE_ID",
    "THE_SIXTH_DOCTOR_USAGE_ANNOTATION",
    "THE_TOYMAKERS_TRAP_CAPABILITY",
    "THE_TOYMAKERS_TRAP_CHOSEN_ANNOTATION",
    "THE_TOYMAKERS_TRAP_CONTINUATION_CONTEXT",
    "THE_TOYMAKERS_TRAP_DEPS",
    "THE_TOYMAKERS_TRAP_GUESS_HANDLER_ID",
    "THE_TOYMAKERS_TRAP_GUESS_OP",
    "THE_TOYMAKERS_TRAP_NAME",
    "THE_TOYMAKERS_TRAP_NUMBERS",
    "THE_TOYMAKERS_TRAP_OPPONENT_CONTEXT",
    "THE_TOYMAKERS_TRAP_OPPONENT_HANDLER_ID",
    "THE_TOYMAKERS_TRAP_ORACLE_ID",
    "THE_TOYMAKERS_TRAP_PENDING_SECRET_CONTEXT",
    "THE_TOYMAKERS_TRAP_PICK_OPPONENT_OP",
    "THE_TOYMAKERS_TRAP_SECRET_HANDLER_ID",
    "THE_TOYMAKERS_TRAP_TEMPLATE_ID",
    "THE_TOYMAKERS_TRAP_UPKEEP_OP",
    "TheSixthDoctorCopyIntent",
    "ToymakersTrapOpponentPickedIntent",
    "ToymakersTrapResolveGuessIntent",
    "ToymakersTrapSecretChosenIntent",
    "bind_p2_b3_02_effect",
    "capture_spell_copy_snapshot_p2_b3_02",
    "execute_p2_b3_02_intent",
    "is_historic_type_line_p2_b3_02",
    "record_sixth_doctor_triggered_this_turn",
    "sixth_doctor_has_triggered_this_turn",
    "sixth_doctor_turn_key",
    "strip_legendary_characteristics_p2_b3_02",
    "toymakers_trap_available_numbers",
    "toymakers_trap_chosen_numbers",
]
