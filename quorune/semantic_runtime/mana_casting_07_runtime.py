"""Consolidated P2 Stage B runtime module: mana_casting_07_runtime.

Bundles: p2_b2_20_runtime, p2_b5_56_runtime
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .semantic_runtime_helpers_02 import shared_program_has_op_458e1482 as _program_has_op
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record


# === p2_b2_20_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

BILL_POTTS_NAME = "Bill Potts"
BILL_POTTS_ORACLE_ID = "0ebe67ed-8a71-4bbc-8e58-cebbd7b2d83f"
BILL_POTTS_TEMPLATE_ID = "p2-b2-20-bill-potts-copy-spell-or-ability-v1"
BILL_POTTS_CAPABILITY = "trigger.bill_potts.copy_targeted_spell_or_ability"
BILL_POTTS_OP = "p2_b2_20_bill_potts_copy"
BILL_POTTS_HANDLER_ID = "choice.p2_b2_20.bill-potts-copy.v1"
BILL_POTTS_SEMANTIC_KEY = "p2_b2_20:bill_potts_copy:v1"
BILL_POTTS_EVENT = "bill_potts.targets_only"
BILL_POTTS_USAGE_ANNOTATION = "p2_b2_20_bill_potts_triggered_turns"
BILL_POTTS_SNAPSHOT_CONTEXT = "p2_b2_20_bill_potts_snapshot"
BILL_POTTS_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "trigger.usage.once_per_turn",
)

CLARA_OSWALD_NAME = "Clara Oswald"
CLARA_OSWALD_ORACLE_ID = "542eae01-058d-4959-92a8-49d6b1e33ecd"
CLARA_OSWALD_TEMPLATE_ID = "p2-b2-20-clara-oswald-pregame-color-v1"
CLARA_OSWALD_CAPABILITY = "format.commander.pregame_chosen_color"
CLARA_OSWALD_OP = "p2_b2_20_clara_pregame_color"
CLARA_OSWALD_HANDLER_ID = "choice.p2_b2_20.clara-pregame-color.v1"
CLARA_CHOSEN_COLOR_ANNOTATION = "p2_b2_20_chosen_color"
CLARA_OSWALD_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.characteristics.fixed_public_state",
)

IAN_CHESTERTON_NAME = "Ian Chesterton"
IAN_CHESTERTON_ORACLE_ID = "32c9ce8c-a19d-49e4-bc6d-c7182fa00b51"
IAN_CHESTERTON_TEMPLATE_ID = "p2-b2-20-ian-chesterton-saga-replicate-grant-v1"
IAN_CHESTERTON_CAPABILITY = "continuous.grant.saga_spells_replicate_mana_cost"
IAN_CHESTERTON_OP = "p2_b2_20_ian_saga_replicate_grant"
IAN_CHESTERTON_HANDLER_ID = "p2.b2_20.ian-saga-replicate-grant.v1"
IAN_CHESTERTON_RUNTIME_DEPS: tuple[str, ...] = (
    "casting.additional_cost.replicate_fixed_mana",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

VALID_COLORS = ("W", "U", "B", "R", "G")
_VALID_COLOR_SET = frozenset(VALID_COLORS)
_ORDINARY_MANA_KEYS = ("GENERIC", "W", "U", "B", "R", "G", "C")

P2_B2_20_CAPABILITIES: tuple[str, ...] = (
    BILL_POTTS_CAPABILITY,
    CLARA_OSWALD_CAPABILITY,
    IAN_CHESTERTON_CAPABILITY,
)

P2_B2_20_ORACLE_IDS: dict[str, str] = {
    BILL_POTTS_NAME: BILL_POTTS_ORACLE_ID,
    CLARA_OSWALD_NAME: CLARA_OSWALD_ORACLE_ID,
    IAN_CHESTERTON_NAME: IAN_CHESTERTON_ORACLE_ID,
}

P2_B2_20_OPS = frozenset({
    BILL_POTTS_OP,
    CLARA_OSWALD_OP,
    IAN_CHESTERTON_OP,
})

# ---------------------------------------------------------------------------
# Shared helper: detect active runtime grants on battlefield permanents
# ---------------------------------------------------------------------------




def _card_has_battlefield_op(host: Any, card: Any, op: str) -> bool:
    """Return True if ``card`` currently has a live trusted battlefield program carrying ``op``."""
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    if getattr(card, "face_down", False):
        return False
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    effective = getattr(host, "_effective_card_data", None)
    data = effective(card) if callable(effective) else None
    oracle_id = (data or {}).get("oracle_id") or getattr(card, "oracle_id", None)
    # Check copy_overrides if this permanent is a clone/copy of Bill Potts / Ian Chesterton
    copy_overrides = (card.annotations or {}).get("copy_overrides")
    if isinstance(copy_overrides, Mapping) and copy_overrides.get("oracle_id"):
        oracle_id = copy_overrides["oracle_id"]
    if not oracle_id:
        return False
    for program in semantics.programs_for_oracle(str(oracle_id)):
        if (
            getattr(program, "active_zone", None) == "battlefield"
            and _program_has_op(program, op)
            and host.semantic_program_is_current_trusted(program)
        ):
            return True
    return False


def _controlled_battlefield_cards_with_op(host: Any, controller: str, op: str) -> tuple[Any, ...]:
    state = getattr(host, "state", None)
    if state is None:
        return ()
    player = state.players.get(controller)
    if player is None:
        return ()
    found: list[Any] = []
    for obj_id in player.zones.get("battlefield", ()):
        card = state.cards.get(obj_id)
        if card is not None and card.controller == controller and _card_has_battlefield_op(host, card, op):
            found.append(card)
    found.sort(key=lambda c: (str(c.ref), str(c.object_id)))
    return tuple(found)


# ---------------------------------------------------------------------------
# 1. Bill Potts — copy spell or activated ability targeting only Bill Potts
# ---------------------------------------------------------------------------


def _targets_only_source(targets: Sequence[Any], source_ref: str) -> bool:
    """CR 115.6 / Scryfall ruling 4762: at least one target and every target is source_ref."""
    if not targets:
        return False
    return all(str(t) == source_ref for t in targets)


def _bill_potts_turn_key(host: Any, source: Any) -> str:
    turn_seq = int(getattr(host.state, "turn_sequence", 0))
    incarnation = str(getattr(source, "logical_object_id", source.object_id))
    return f"{turn_seq}:{incarnation}"


def _bill_potts_has_triggered_this_turn(host: Any, source: Any) -> bool:
    key = _bill_potts_turn_key(host, source)
    used = source.annotations.get(BILL_POTTS_USAGE_ANNOTATION)
    return isinstance(used, list) and key in used


def _record_bill_potts_triggered_this_turn(host: Any, source: Any) -> None:
    key = _bill_potts_turn_key(host, source)
    raw = source.annotations.get(BILL_POTTS_USAGE_ANNOTATION)
    used = list(raw) if isinstance(raw, list) else []
    if key not in used:
        used.append(key)
    source.annotations[BILL_POTTS_USAGE_ANNOTATION] = used


def _capture_stack_copy_snapshot(host: Any, item: Any, source_program: Any = None) -> dict[str, Any]:
    """Capture an immutable snapshot so Bill Potts still copies if the original leaves the stack."""
    original_card = host.state.cards.get(item.card_object_id or "") if item.card_object_id else None
    copiable: dict[str, Any] = {}
    if item.kind in {"spell", "spell_copy"} and original_card is not None:
        if callable(getattr(host, "_spell_copy_characteristics", None)):
            copiable = copy.deepcopy(dict(host._spell_copy_characteristics(original_card)))
        else:
            copiable = copy.deepcopy(dict(host._copyable_characteristics(original_card)))
    target_schema = None
    if source_program is None and item.semantic_key:
        source_program = host.semantics.get(item.semantic_key)
    if callable(getattr(host, "_stack_target_schema", None)):
        raw_schema = host._stack_target_schema(item, source_program)
        if raw_schema is not None:
            target_schema = copy.deepcopy(dict(raw_schema))
    return {
        "stack_ref": str(item.ref),
        "kind": str(item.kind),
        "label": str(item.label),
        "controller": str(item.controller),
        "card_object_id": str(item.card_object_id) if item.card_object_id else None,
        "source_object_id": str(item.source_object_id) if item.source_object_id else None,
        "semantic_key": str(item.semantic_key) if item.semantic_key else None,
        "targets": [str(t) for t in item.targets],
        "modes": copy.deepcopy(list(item.modes)),
        "x_value": item.x_value,
        "chosen_face": item.chosen_face,
        "notes": item.notes,
        "default_destination": item.default_destination,
        "referred_object_ids": copy.deepcopy(list(item.referred_object_ids)),
        "target_groups": copy.deepcopy(dict(item.context.get("target_groups") or {})),
        "target_snapshots": copy.deepcopy(dict(item.context.get("target_snapshots") or {})),
        "target_schema": target_schema,
        "copiable_characteristics": copiable,
        "context": copy.deepcopy(
            {
                k: v
                for k, v in dict(item.context).items()
                if k not in {"currently_resolving", "event"}
            }
        ),
    }


def _make_bill_potts_trigger_item(host: Any, source: Any, target_item: Any, *, source_program: Any = None) -> Any:
    from ..entity_models import StackItem

    _record_bill_potts_triggered_this_turn(host, source)
    snapshot = _capture_stack_copy_snapshot(host, target_item, source_program=source_program)
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=source.controller,
        label=f"{source.printed_name} — copy {target_item.label}",
        source_object_id=source.object_id,
        semantic_key=BILL_POTTS_SEMANTIC_KEY,
        visibility=list(host.seats),
        context={
            "event": BILL_POTTS_EVENT,
            "source_logical_object_id": source.logical_object_id,
            "source_stack": str(target_item.ref),
            BILL_POTTS_SNAPSHOT_CONTEXT: snapshot,
            "dynamic_effects": [
                {
                    "op": BILL_POTTS_OP,
                    "p2_b2_20_version": 1,
                }
            ],
        },
    )


def bill_potts_cast_trigger_items(host: Any, cast_event: Any, *, spell_item: Any) -> list[Any]:
    """Emit Bill Potts triggers when controller casts an instant/sorcery targeting only Bill Potts."""
    controller = str(getattr(cast_event, "controller", "") or spell_item.controller)
    types = {str(t).casefold() for t in getattr(cast_event, "types", ())}
    if not (types & {"instant", "sorcery"}):
        return []
    targets = tuple(getattr(cast_event, "targets", ()) or spell_item.targets or ())
    if not targets:
        return []
    sources = _controlled_battlefield_cards_with_op(host, controller, BILL_POTTS_OP)
    if not sources:
        return []
    triggers: list[Any] = []
    for source in sources:
        if not _targets_only_source(targets, str(source.ref)):
            continue
        if _bill_potts_has_triggered_this_turn(host, source):
            continue
        triggers.append(_make_bill_potts_trigger_item(host, source, spell_item))
    return triggers


def bill_potts_activation_trigger_items(host: Any, item: Any, ability: Any = None) -> list[Any]:
    """Emit Bill Potts triggers when controller activates a nonmana ability targeting only Bill Potts."""
    if item is None or getattr(item, "kind", None) != "activated_ability":
        return []
    if ability is not None and getattr(ability, "mana_ability", False):
        return []
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        return []
    controller = str(item.controller)
    sources = _controlled_battlefield_cards_with_op(host, controller, BILL_POTTS_OP)
    if not sources:
        return []
    triggers: list[Any] = []
    for source in sources:
        if not _targets_only_source(targets, str(source.ref)):
            continue
        if _bill_potts_has_triggered_this_turn(host, source):
            continue
        triggers.append(_make_bill_potts_trigger_item(host, source, item))
    return triggers


def bind_bill_potts_copy_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Bill Potts's resolving copy trigger to its immutable stack snapshot."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Bill Potts copy trigger requires a resolving triggered ability")
    snapshot = item.context.get(BILL_POTTS_SNAPSHOT_CONTEXT)
    if not isinstance(snapshot, Mapping):
        raise ValueError("Bill Potts copy trigger is missing its stack copy snapshot")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound[BILL_POTTS_SNAPSHOT_CONTEXT] = copy.deepcopy(dict(snapshot))
    return bound


def legal_retarget_candidates_for_snapshot(
    host_or_query: Any,
    snapshot: Mapping[str, Any],
    controller: str,
) -> tuple[str, ...]:
    """Return legal replacement targets for a single-target Bill Potts copy."""
    orig_targets = [str(t) for t in (snapshot.get("targets") or ())]
    if len(orig_targets) != 1:
        return ()
    schema = snapshot.get("target_schema")
    if not isinstance(schema, Mapping):
        return ()
    zones = {str(z) for z in (schema.get("zones") or ("battlefield",))}
    types_all = {str(t).casefold() for t in (schema.get("types_all") or ())}
    types_any = {str(t).casefold() for t in (schema.get("types_any") or ())}
    categories = {str(c).casefold() for c in (schema.get("categories") or ())}
    allow_players = (not categories) or ("player" in categories) or bool(schema.get("players"))
    allow_permanents = (not categories) or ("permanent" in categories) or bool(types_all) or bool(types_any)

    candidates: list[str] = []
    # Support both ReadOnlyChoiceQuery (state rows) and direct engine host.
    if hasattr(host_or_query, "state") and hasattr(host_or_query, "_effective_card_data"):
        state = host_or_query.state
        if allow_players and not types_all and not types_any:
            for seat in getattr(host_or_query, "seats", ()):
                player = state.players.get(seat)
                if player is not None and not getattr(player, "eliminated", False):
                    candidates.append(str(seat))
        if allow_permanents:
            for card in state.cards.values():
                if card.zone not in zones or getattr(card, "phased_out", False):
                    continue
                if schema.get("controller") == "you" and card.controller != controller:
                    continue
                if schema.get("controller") == "opponent" and card.controller == controller:
                    continue
                data = host_or_query._effective_card_data(card)
                c_types, c_subtypes, _ = host_or_query._type_parts(str(data.get("type_line") or ""))
                all_t = c_types | c_subtypes
                if types_all and not (types_all <= all_t):
                    continue
                if types_any and not (types_any & all_t):
                    continue
                candidates.append(str(card.ref))
    elif hasattr(host_or_query, "objects"):
        if allow_players and not types_all and not types_any:
            for seat in getattr(host_or_query, "active_seats", ()):
                candidates.append(str(seat))
        if allow_permanents:
            for row in host_or_query.objects(zones=tuple(sorted(zones))):
                if row.zone not in zones:
                    continue
                if schema.get("controller") == "you" and row.controller != controller:
                    continue
                if schema.get("controller") == "opponent" and row.controller == controller:
                    continue
                all_t = {str(t).casefold() for t in (*getattr(row, "types", ()), *getattr(row, "subtypes", ()))}
                if types_all and not (types_all <= all_t):
                    continue
                if types_any and not (types_any & all_t):
                    continue
                candidates.append(str(row.ref))
    return tuple(sorted(set(candidates)))


@dataclass(frozen=True, slots=True)
class BillPottsCopyIntent:
    actor: str
    stack_ref: str
    snapshot: FrozenMap
    new_targets: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Bill Potts copy intent requires nonempty actor/stack_ref/reason")
        if not isinstance(self.snapshot, Mapping):
            raise SemanticNodeError("Bill Potts copy intent requires a snapshot mapping")


def execute_bill_potts_copy_intent(sink: Any, intent: BillPottsCopyIntent) -> str:
    """Create the spell or activated ability copy on the stack from the live item or snapshot."""
    from .. import spell_copy_engine_adapter as copy_events
    from ..entity_models import StackItem

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Bill Potts copy requires its current resolving stack trigger")

    snap = thaw_value(intent.snapshot)
    orig_targets = [str(t) for t in (snap.get("targets") or ())]
    chosen_targets = list(intent.new_targets) if intent.new_targets else list(orig_targets)
    if intent.new_targets:
        if len(chosen_targets) != len(orig_targets):
            raise SemanticNodeError("Bill Potts copy must preserve target count")
        if len(orig_targets) == 1:
            legal = set(legal_retarget_candidates_for_snapshot(sink, snap, intent.actor))
            if legal and chosen_targets[0] not in legal:
                raise SemanticNodeError(f"Illegal new target {chosen_targets[0]!r} for Bill Potts copy")

    # Build updated target_groups preserving group keys.
    orig_groups = dict(snap.get("target_groups") or {})
    if orig_groups and len(orig_targets) == 1 and len(chosen_targets) == 1:
        new_groups = {
            k: [chosen_targets[0] if str(v) == orig_targets[0] else str(v) for v in vals]
            for k, vals in orig_groups.items()
        }
    else:
        new_groups = copy.deepcopy(orig_groups)

    # Check if the original stack item is still live on the stack.
    source_stack_ref = str(snap.get("stack_ref") or "")
    live_target = next((s for s in sink.state.stack if s.ref == source_stack_ref), None)
    if live_target is not None:
        copied = sink._copy_stack_item(
            controller=intent.actor,
            target=live_target,
            targets=chosen_targets,
            target_groups=new_groups,
            reason=intent.reason,
            copiable_characteristics=snap.get("copiable_characteristics") or None,
        )
        return str(copied.ref)

    # Original left the stack (countered or resolved) — construct copy from snapshot (CR 707.10 / LKI).
    orig_kind = str(snap.get("kind") or "")
    copy_kind = "spell_copy" if orig_kind in {"spell", "spell_copy"} else orig_kind
    copiable = dict(snap.get("copiable_characteristics") or {})
    copy_object = None
    if copy_kind == "spell_copy":
        orig_card = sink.state.cards.get(str(snap.get("card_object_id") or ""))
        copy_object = sink._create_copy_object(
            controller=intent.actor,
            source=orig_card,
            characteristics=copiable or {"name": str(snap.get("label") or "Spell"), "type_line": "Instant"},
            object_kind="spell_copy",
            zone="stack",
        )
    ref = sink._next_ref("S")
    new_context = copy.deepcopy(dict(snap.get("context") or {}))
    new_context["target_groups"] = new_groups
    new_context["target_snapshots"] = {
        str(t): sink._target_snapshot(str(t)) for t in chosen_targets
    }
    new_context["copied_from_stack"] = source_stack_ref
    new_context["targets_revalidated"] = False
    copied = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind=copy_kind,
        controller=intent.actor,
        label=f"{snap.get('label') or 'Spell'} copy",
        card_object_id=copy_object.object_id if copy_object is not None else None,
        source_object_id=snap.get("source_object_id"),
        semantic_key=snap.get("semantic_key"),
        targets=chosen_targets,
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
    if copy_kind == "spell_copy":
        copy_events.dispatch_normalized_spell_copy_event(sink, copied, source_stack_ref)
    sink._log(
        intent.actor,
        "stack.copy",
        f"{intent.actor} copied {source_stack_ref} as {copied.ref}.",
        {
            "source_stack": source_stack_ref,
            "copy_stack": copied.ref,
            "targets": list(copied.targets),
            "reason": intent.reason,
        },
        importance=2,
    )
    return str(copied.ref)


# ---------------------------------------------------------------------------
# 2. Clara Oswald — Impossible Girl (pregame commander color choice)
# ---------------------------------------------------------------------------


def clara_choose_pregame_color(host: Any, card_object_id: str, color: str) -> str:
    """Seal Clara Oswald's pregame commander color choice on the physical commander object.

    Fail-closed checks:
    - ``color`` must be one of ``W``, ``U``, ``B``, ``R``, ``G``.
    - ``card`` must exist, not be a token or spell copy, have no ``copy_overrides``,
      and have ``is_commander is True``.
    - Cannot be changed once sealed.
    """
    if type(color) is not str or color not in _VALID_COLOR_SET:
        raise ValueError(f"Clara Oswald chosen color must be one of {VALID_COLORS}, got {color!r}")
    card = host.state.cards.get(card_object_id)
    if card is None:
        raise ValueError(f"Card {card_object_id!r} not found")
    if getattr(card, "is_token", False) or getattr(card, "is_spell_copy", False):
        raise ValueError("Clara Oswald pregame color requires the real physical card")
    if (card.annotations or {}).get("copy_overrides"):
        raise ValueError("Copied Clara Oswald cannot choose a pregame color")
    if not getattr(card, "is_commander", False):
        raise ValueError("Clara Oswald must be your commander to choose a color before the game begins")
    if CLARA_CHOSEN_COLOR_ANNOTATION in card.annotations:
        raise ValueError("Clara Oswald's pregame color has already been chosen")
    card.annotations[CLARA_CHOSEN_COLOR_ANNOTATION] = color
    host._log(
        card.owner,
        "clara.choose_color",
        f"{card.owner} chose {color} for {card.printed_name}.",
        {"card": card.ref, "object_id": card.object_id, "color": color},
        importance=2,
    )
    return color


def clara_chosen_color_for_card(card: Any) -> str | None:
    """Return the sealed pregame color for a real physical commander card, or None."""
    if card is None:
        return None
    if not getattr(card, "is_commander", False):
        return None
    if getattr(card, "is_token", False) or getattr(card, "is_spell_copy", False):
        return None
    annotations = getattr(card, "annotations", None) or {}
    if annotations.get("copy_overrides"):
        return None
    chosen = annotations.get(CLARA_CHOSEN_COLOR_ANNOTATION)
    if type(chosen) is str and chosen in _VALID_COLOR_SET:
        return chosen
    return None


def clara_effective_commander_identity(state: Any, card_db: Any, seat: str) -> frozenset[str]:
    """Return ``seat``'s commander color identity including any Clara Oswald chosen color."""
    from ..designated_construction import registered_identity

    base = set(registered_identity(state, card_db, seat) or ())
    for card in state.cards.values():
        if card.owner == seat and card.is_commander:
            chosen = clara_chosen_color_for_card(card)
            if chosen is not None:
                base.add(chosen)
    return frozenset(base)


def bind_clara_pregame_color_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host, item
    return dict(raw_effect)


# ---------------------------------------------------------------------------
# 3. Ian Chesterton — Science Teacher (grant Replicate = mana cost to Sagas)
# ---------------------------------------------------------------------------


def parse_ordinary_mana_cost_requirements(mana_cost: str | None) -> dict[str, int] | None:
    """Parse an ordinary mana cost string into FixedRepeatedManaCostSpec requirements.

    Returns ``None`` if empty, ``{0}``-only, contains ``{X}``, hybrid, Phyrexian,
    or any unsupported symbol so callers fail closed.
    """
    from ..util import parse_mana_symbols

    if not mana_cost or not str(mana_cost).strip():
        return None
    symbols = parse_mana_symbols(str(mana_cost))
    if not symbols:
        return None
    req = {k: 0 for k in _ORDINARY_MANA_KEYS}
    for sym in symbols:
        upper = sym.upper()
        if upper.isdigit():
            req["GENERIC"] += int(upper)
        elif upper in {"W", "U", "B", "R", "G", "C"}:
            req[upper] += 1
        else:
            # Fail closed on X, hybrid, Phyrexian, snow, etc.
            return None
    if not any(req.values()):
        return None
    return req


def _is_saga_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    record = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
    type_line = str(getattr(record, "type_line", None) or "")
    if not type_line and callable(getattr(host, "_effective_card_data", None)):
        type_line = str((host._effective_card_data(card) or {}).get("type_line") or "")
    if not type_line:
        return False
    types, subtypes, _ = host._type_parts(type_line)
    return "saga" in subtypes and "enchantment" in types


def _saga_mana_cost(host: Any, card: Any) -> str | None:
    record = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
    if record is not None and getattr(record, "mana_cost", None):
        return str(record.mana_cost)
    if callable(getattr(host, "_effective_card_data", None)):
        raw = (host._effective_card_data(card) or {}).get("mana_cost")
        if raw:
            return str(raw)
    return None


def ian_chesterton_granted_replicate_specs(
    host: Any,
    card: Any,
    *,
    seat: str | None = None,
) -> tuple[Any, ...]:
    """Return granted ``FixedManaReplicateSpec`` instances from live Ian Chestertons.

    CR 702.56a-b: Each Ian Chesterton you control grants an independent replicate
    instance whose cost equals the Saga spell's mana cost.
    """
    from ..replicate_model import FixedManaReplicateSpec

    if card is None or getattr(card, "face_down", False) or getattr(card, "is_spell_copy", False):
        return ()
    if not _is_saga_card(host, card):
        return ()
    caster = seat if seat is not None else (card.controller if card.zone == "stack" else card.owner)
    if not caster:
        return ()
    ians = _controlled_battlefield_cards_with_op(host, str(caster), IAN_CHESTERTON_OP)
    if not ians:
        return ()
    req = parse_ordinary_mana_cost_requirements(_saga_mana_cost(host, card))
    if req is None:
        return ()
    import re

    specs: list[FixedManaReplicateSpec] = []
    for ian in ians:
        safe_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(getattr(ian, "logical_object_id", ian.object_id))).strip("_") or "0"
        instance_id = f"ian_{safe_id}"
        specs.append(FixedManaReplicateSpec(instance_id=instance_id, requirements=FrozenMap(req)))
    return tuple(specs)


def bind_ian_saga_replicate_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host, item
    return dict(raw_effect)


# ---------------------------------------------------------------------------
# Combined dispatch helpers for minimal hooks
# ---------------------------------------------------------------------------


def bind_p2_b2_20_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == BILL_POTTS_OP:
        return bind_bill_potts_copy_effect(host, item, raw_effect)
    if op == CLARA_OSWALD_OP:
        return bind_clara_pregame_color_effect(host, item, raw_effect)
    if op == IAN_CHESTERTON_OP:
        return bind_ian_saga_replicate_effect(host, item, raw_effect)
    return None


P2_B2_20_INTENT_TYPES: tuple[type, ...] = (BillPottsCopyIntent,)


def execute_p2_b2_20_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, BillPottsCopyIntent):
        return intent.actor, execute_bill_potts_copy_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_20 intent {type(intent).__name__}")


@dataclass(frozen=True, slots=True)
class IanSagaReplicateGrantHandler:
    operation: str = IAN_CHESTERTON_OP
    handler_id: str = IAN_CHESTERTON_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.grant"
    rule_references: tuple[str, ...] = ("702.56a", "702.56b", "707.10f", "714.1")
    capability_dependencies: tuple[str, ...] = IAN_CHESTERTON_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


P2_B2_20_HANDLERS: tuple[Any, ...] = (IanSagaReplicateGrantHandler(),)


# === p2_b5_56_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RUINOUS_WATERBENDING_ORACLE_ID = "7d3a0216-871b-4c1b-adb1-de99b832f577"
RUINOUS_WATERBENDING_NAME = "Ruinous Waterbending"
RUINOUS_WATERBENDING_ADDITIONAL_COST_CAPABILITY = "casting.additional_cost.optional_waterbend_4"
RUINOUS_WATERBENDING_CAPABILITY = (
    "spell.ruinous_waterbending.all_creatures_minus_2_minus_2_conditional_dies_gain_life"
)
RUINOUS_WATERBENDING_ADDITIONAL_COST_TEMPLATE_ID = (
    "p2-b5-56-ruinous-waterbending-additional-cost-v1"
)
RUINOUS_WATERBENDING_TEMPLATE_ID = "p2-b5-56-ruinous-waterbending-v1"
RUINOUS_WATERBENDING_ADDITIONAL_COST_OP = "p2_b5_56_ruinous_waterbending_additional_cost"
RUINOUS_WATERBENDING_OP = "p2_b5_56_ruinous_waterbending"
RUINOUS_WATERBENDING_ADDITIONAL_COST_HANDLER_ID = (
    "choice.p2_b5_56.ruinous_waterbending_additional_cost.v1"
)
RUINOUS_WATERBENDING_HANDLER_ID = "choice.p2_b5_56.ruinous_waterbending.v1"
RUINOUS_WATERBENDING_ADDITIONAL_COST_EVENT = "p2.b5_56.ruinous_waterbending.additional_cost"
RUINOUS_WATERBENDING_EVENT = "p2.b5_56.ruinous_waterbending.resolved"
RUINOUS_WATERBENDING_DIES_LIFE_EVENT = "p2.b5_56.ruinous_waterbending.dies_life_gained"
RUINOUS_WATERBENDING_WATERBEND_GENERIC = 4
RUINOUS_WATERBENDING_POWER_DELTA = -2
RUINOUS_WATERBENDING_TOUGHNESS_DELTA = -2
RUINOUS_WATERBENDING_LIFE_GAIN = 1
RUINOUS_WATERBENDING_STATS_KEY = "p2_b5_56_ruinous_waterbending_additional_cost_paid"
RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY = "p2_b5_56_ruinous_waterbending_dies_riders"
RUINOUS_WATERBENDING_DEBUFF_ANNOTATION = "p2_b5_56_ruinous_waterbending_debuff"
RUINOUS_WATERBENDING_OPTION_DECLINE = "decline"
RUINOUS_WATERBENDING_OPTION_PAY = "pay"

TUI_AND_LA_ORACLE_ID = "781c9391-0322-40ad-8050-07151e2e6fc7"
TUI_AND_LA_NAME = "Tui and La, Moon and Ocean"
TUI_AND_LA_TAPPED_CAPABILITY = "trigger.tui_and_la.becomes_tapped_draw"
TUI_AND_LA_UNTAPPED_CAPABILITY = "trigger.tui_and_la.becomes_untapped_plus_one_counter"
TUI_AND_LA_TAPPED_TEMPLATE_ID = "p2-b5-56-tui-and-la-tapped-v1"
TUI_AND_LA_UNTAPPED_TEMPLATE_ID = "p2-b5-56-tui-and-la-untapped-v1"
TUI_AND_LA_TAPPED_OP = "p2_b5_56_tui_and_la_tapped"
TUI_AND_LA_UNTAPPED_OP = "p2_b5_56_tui_and_la_untapped"
TUI_AND_LA_TAPPED_HANDLER_ID = "choice.p2_b5_56.tui_and_la_tapped.v1"
TUI_AND_LA_UNTAPPED_HANDLER_ID = "choice.p2_b5_56.tui_and_la_untapped.v1"
TUI_AND_LA_TAPPED_EVENT = "p2.b5_56.tui_and_la.tapped_draw"
TUI_AND_LA_UNTAPPED_EVENT = "p2.b5_56.tui_and_la.untapped_counter"
TUI_AND_LA_DRAW_COUNT = 1
TUI_AND_LA_COUNTER_COUNT = 1

P2_B5_56_ORACLE_IDS: dict[str, str] = {
    RUINOUS_WATERBENDING_NAME: RUINOUS_WATERBENDING_ORACLE_ID,
    TUI_AND_LA_NAME: TUI_AND_LA_ORACLE_ID,
}

P2_B5_56_OPS: frozenset[str] = frozenset(
    {
        RUINOUS_WATERBENDING_ADDITIONAL_COST_OP,
        RUINOUS_WATERBENDING_OP,
        TUI_AND_LA_TAPPED_OP,
        TUI_AND_LA_UNTAPPED_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

















def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "artifact" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_artifact") is True:
        return True
    return False


def _log_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    if hasattr(sink, "log_event"):
        sink.log_event(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=f"evt_{len(events) + 1}",
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main") or "main"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def legal_waterbend_tap_candidates(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return sorted refs of untapped artifacts and creatures ``actor`` controls."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if not (_is_artifact(host_or_query, card) or _is_creature(host_or_query, card)):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def ruinous_waterbending_additional_cost_was_paid(
    host_or_query: Any,
    actor: str,
    source_ref: str,
) -> bool:
    """Read whether Ruinous Waterbending's optional waterbend {4} cost was paid."""
    if not source_ref:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        paid_map = stats.get(RUINOUS_WATERBENDING_STATS_KEY)
        if isinstance(paid_map, Mapping):
            return bool(paid_map.get(source_ref, False))
    return False


def _draw_one_card(sink: Any, actor: str) -> tuple[str | None, bool]:
    """Draw one card from ``actor``'s library to their hand (CR 121.1)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return None, True
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None, True
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return None, True

    top_id = library[-1]
    card = _card_by_object_id_or_ref(state, str(top_id))
    object_id = str(getattr(card, "object_id", top_id)) if card is not None else str(top_id)
    card_ref = str(getattr(card, "ref", object_id)) if card is not None else object_id

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "hand", controller=actor)
        return card_ref, False
    except Exception:
        pass

    library.pop()
    hand = zones.setdefault("hand", [])
    if isinstance(hand, list) and object_id not in hand:
        hand.append(object_id)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
        card.tapped = False
    return card_ref, False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RuinousWaterbendingAdditionalCostIntent:
    actor: str
    source_ref: str
    tap_refs: tuple[str, ...]
    mana_paid: int
    generic_cost: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class RuinousWaterbendingIntent:
    actor: str
    source_ref: str
    power_delta: int
    toughness_delta: int
    life_gain: int
    additional_cost_paid: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TuiAndLaTappedIntent:
    actor: str
    source_ref: str
    draw_count: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TuiAndLaUntappedIntent:
    actor: str
    source_ref: str
    counter_count: int
    turn_sequence: int


P2_B5_56_INTENT_TYPES: tuple[type[Any], ...] = (
    RuinousWaterbendingAdditionalCostIntent,
    RuinousWaterbendingIntent,
    TuiAndLaTappedIntent,
    TuiAndLaUntappedIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_56_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_56_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"{op} requires controller")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound: dict[str, Any] = dict(raw_effect)
    bound["controller"] = controller
    bound["player"] = controller
    bound["source_ref"] = source_ref
    bound["turn_sequence"] = int(
        raw_effect.get("turn_sequence")
        if isinstance(raw_effect.get("turn_sequence"), int)
        else _current_turn_sequence(host)
    )

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == RUINOUS_WATERBENDING_ADDITIONAL_COST_OP:
            for key in ("tap_refs", "mana_paid", "mode"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == RUINOUS_WATERBENDING_OP:
            if "additional_cost_paid" not in bound and "additional_cost_paid" in item_ctx:
                bound["additional_cost_paid"] = bool(item_ctx["additional_cost_paid"])
    return bound


# ---------------------------------------------------------------------------
# Delayed-trigger helper for Ruinous Waterbending
# ---------------------------------------------------------------------------

def resolve_ruinous_waterbending_dies_trigger(
    sink: Any,
    *,
    dying_ref: str,
    dying_is_creature: bool = True,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Fire any active Ruinous Waterbending delayed dies triggers for this turn."""
    if not dying_is_creature:
        return []
    state = _resolve_state(sink)
    current_turn = (
        int(turn_sequence)
        if isinstance(turn_sequence, int) and not isinstance(turn_sequence, bool)
        else _current_turn_sequence(state)
    )
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(getattr(state, "active_player", "") or "")

    from ..rules.p2_common import apnap_order

    ordered_seats = apnap_order(turn_order, active_seat) if active_seat in turn_order else turn_order
    fired: list[dict[str, Any]] = []

    for seat in ordered_seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, Mapping):
                continue
            if int(rider.get("turn_sequence", -1)) != current_turn:
                continue
            gain = int(rider.get("life_gain", RUINOUS_WATERBENDING_LIFE_GAIN))
            if gain <= 0:
                continue
            pstate.life = int(getattr(pstate, "life", 0)) + gain
            details = {
                "source_ref": str(rider.get("source_ref", "")),
                "dying_ref": dying_ref,
                "life_gained": gain,
                "turn_sequence": current_turn,
            }
            _log_event(
                sink,
                str(seat),
                RUINOUS_WATERBENDING_DIES_LIFE_EVENT,
                f"{RUINOUS_WATERBENDING_NAME}: gained {gain} life when {dying_ref} died",
                details,
            )
            fired.append({"actor": str(seat), **details})
    return fired


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_ruinous_waterbending_additional_cost(
    sink: Any,
    intent: RuinousWaterbendingAdditionalCostIntent,
) -> tuple[str, dict[str, Any]]:
    from ..waterbend import FixedWaterbendCost

    state = _resolve_state(sink)
    actor = intent.actor
    cost = FixedWaterbendCost(generic=max(0, int(intent.generic_cost)))
    tapped_refs: list[str] = []
    seen: set[str] = set()
    valid_selection = True

    for ref in intent.tap_refs:
        if not ref or ref in seen:
            valid_selection = False
            break
        seen.add(ref)
        card = _card_by_object_id_or_ref(state, ref)
        if (
            card is None
            or not _on_battlefield(card)
            or _card_controller(card) != actor
            or bool(getattr(card, "tapped", False))
            or not (_is_artifact(sink, card) or _is_creature(sink, card))
        ):
            valid_selection = False
            break
        tapped_refs.append(ref)

    mana_paid = max(0, int(intent.mana_paid))
    paid = valid_selection and (len(tapped_refs) + mana_paid) >= cost.generic and (
        len(tapped_refs) > 0 or mana_paid > 0 or cost.generic == 0
    )

    if paid:
        for ref in tapped_refs:
            card = _card_by_object_id_or_ref(state, ref)
            if card is not None:
                card.tapped = True

    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None and intent.source_ref:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        paid_map = stats.setdefault(RUINOUS_WATERBENDING_STATS_KEY, {})
        if isinstance(paid_map, dict):
            paid_map[intent.source_ref] = paid

    details = {
        "source_ref": intent.source_ref,
        "generic_cost": cost.generic,
        "tapped_refs": list(tapped_refs) if paid else [],
        "mana_paid": mana_paid if paid else 0,
        "additional_cost_paid": paid,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{RUINOUS_WATERBENDING_NAME}: waterbent {{{cost.generic}}} "
        f"(tapped={len(tapped_refs)}, mana={mana_paid})"
        if paid
        else f"{RUINOUS_WATERBENDING_NAME}: declined optional waterbend {{{cost.generic}}}"
    )
    _log_event(sink, actor, RUINOUS_WATERBENDING_ADDITIONAL_COST_EVENT, summary, details)
    return actor, details


def _execute_ruinous_waterbending(
    sink: Any,
    intent: RuinousWaterbendingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    cards = getattr(state, "cards", None) or {}
    affected_refs: list[str] = []

    entry = {
        "source_ref": intent.source_ref,
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }

    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature(sink, card):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann
        bucket = ann.get(RUINOUS_WATERBENDING_DEBUFF_ANNOTATION)
        if not isinstance(bucket, list):
            bucket = []
            ann[RUINOUS_WATERBENDING_DEBUFF_ANNOTATION] = bucket
        bucket.append(dict(entry))
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
        if ref:
            affected_refs.append(ref)

    paid = intent.additional_cost_paid or ruinous_waterbending_additional_cost_was_paid(
        state, actor, intent.source_ref
    )
    delayed_registered = False
    if paid:
        players = getattr(state, "players", None) or {}
        pstate = players.get(actor)
        if pstate is not None:
            stats = getattr(pstate, "stats", None)
            if not isinstance(stats, dict):
                stats = {}
                pstate.stats = stats
            riders = stats.setdefault(RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY, [])
            if isinstance(riders, list):
                riders.append(
                    {
                        "source_ref": intent.source_ref,
                        "life_gain": int(intent.life_gain),
                        "turn_sequence": intent.turn_sequence,
                    }
                )
                delayed_registered = True

    details = {
        "source_ref": intent.source_ref,
        "affected_refs": sorted(affected_refs),
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "additional_cost_paid": paid,
        "delayed_trigger_registered": delayed_registered,
        "life_gain_per_death": int(intent.life_gain) if delayed_registered else 0,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{RUINOUS_WATERBENDING_NAME}: gave {len(affected_refs)} creature(s) "
        f"{intent.power_delta:+d}/{intent.toughness_delta:+d} until end of turn"
        + ("; dies-gain-1-life rider active" if delayed_registered else "")
    )
    _log_event(sink, actor, RUINOUS_WATERBENDING_EVENT, summary, details)
    return actor, details


def _execute_tui_and_la_tapped(
    sink: Any,
    intent: TuiAndLaTappedIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    drawn_refs: list[str] = []
    empty_library = False
    count = max(0, int(intent.draw_count))

    for _ in range(count):
        drawn_ref, was_empty = _draw_one_card(sink, actor)
        if was_empty or drawn_ref is None:
            empty_library = True
            break
        drawn_refs.append(drawn_ref)

    details = {
        "source_ref": intent.source_ref,
        "drawn_refs": drawn_refs,
        "draw_count": len(drawn_refs),
        "empty_library": empty_library,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TUI_AND_LA_NAME}: drew {len(drawn_refs)} card(s)"
        if drawn_refs
        else f"{TUI_AND_LA_NAME}: library empty, could not draw"
    )
    _log_event(sink, actor, TUI_AND_LA_TAPPED_EVENT, summary, details)
    return actor, details


def _execute_tui_and_la_untapped(
    sink: Any,
    intent: TuiAndLaUntappedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(state, intent.source_ref)
    applied = False
    new_total = 0
    amount = max(0, int(intent.counter_count))

    if card is not None and _on_battlefield(card) and amount > 0:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount
            new_total = counters["+1/+1"]
        else:
            card.counters = {"+1/+1": amount}
            new_total = amount
        applied = True

    details = {
        "source_ref": intent.source_ref,
        "counter_type": "+1/+1",
        "amount": amount if applied else 0,
        "new_total": new_total,
        "applied": applied,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TUI_AND_LA_NAME}: put {amount} +1/+1 counter(s) on {intent.source_ref} "
        f"(total={new_total})"
        if applied
        else f"{TUI_AND_LA_NAME}: source {intent.source_ref} not on battlefield"
    )
    _log_event(sink, actor, TUI_AND_LA_UNTAPPED_EVENT, summary, details)
    return actor, details


def execute_p2_b5_56_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RuinousWaterbendingAdditionalCostIntent):
        return _execute_ruinous_waterbending_additional_cost(sink, intent)
    if isinstance(intent, RuinousWaterbendingIntent):
        return _execute_ruinous_waterbending(sink, intent)
    if isinstance(intent, TuiAndLaTappedIntent):
        return _execute_tui_and_la_tapped(sink, intent)
    if isinstance(intent, TuiAndLaUntappedIntent):
        return _execute_tui_and_la_untapped(sink, intent)
    raise TypeError(f"Unsupported p2_b5_56 intent type: {type(intent).__name__}")


__all__ = [
    "BILL_POTTS_CAPABILITY",
    "BILL_POTTS_EVENT",
    "BILL_POTTS_HANDLER_ID",
    "BILL_POTTS_NAME",
    "BILL_POTTS_OP",
    "BILL_POTTS_ORACLE_ID",
    "BILL_POTTS_RUNTIME_DEPS",
    "BILL_POTTS_SEMANTIC_KEY",
    "BILL_POTTS_SNAPSHOT_CONTEXT",
    "BILL_POTTS_TEMPLATE_ID",
    "BILL_POTTS_USAGE_ANNOTATION",
    "BillPottsCopyIntent",
    "CLARA_CHOSEN_COLOR_ANNOTATION",
    "CLARA_OSWALD_CAPABILITY",
    "CLARA_OSWALD_HANDLER_ID",
    "CLARA_OSWALD_NAME",
    "CLARA_OSWALD_OP",
    "CLARA_OSWALD_ORACLE_ID",
    "CLARA_OSWALD_RUNTIME_DEPS",
    "CLARA_OSWALD_TEMPLATE_ID",
    "IAN_CHESTERTON_CAPABILITY",
    "IAN_CHESTERTON_HANDLER_ID",
    "IAN_CHESTERTON_NAME",
    "IAN_CHESTERTON_OP",
    "IAN_CHESTERTON_ORACLE_ID",
    "IAN_CHESTERTON_RUNTIME_DEPS",
    "IAN_CHESTERTON_TEMPLATE_ID",
    "P2_B2_20_CAPABILITIES",
    "P2_B2_20_HANDLERS",
    "P2_B2_20_INTENT_TYPES",
    "P2_B2_20_OPS",
    "P2_B2_20_ORACLE_IDS",
    "VALID_COLORS",
    "bill_potts_activation_trigger_items",
    "bill_potts_cast_trigger_items",
    "bind_bill_potts_copy_effect",
    "bind_clara_pregame_color_effect",
    "bind_ian_saga_replicate_effect",
    "bind_p2_b2_20_effect",
    "clara_choose_pregame_color",
    "clara_chosen_color_for_card",
    "clara_effective_commander_identity",
    "execute_bill_potts_copy_intent",
    "execute_p2_b2_20_intent",
    "ian_chesterton_granted_replicate_specs",
    "legal_retarget_candidates_for_snapshot",
    "parse_ordinary_mana_cost_requirements",
]
