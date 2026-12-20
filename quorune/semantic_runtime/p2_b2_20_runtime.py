"""Stage B live CommanderEngine runtimes, bindings, and intents for P2 ``p2-sb-35`` (``p2-b2-20``).

Covers 3 ``format.commander`` (``Doctor's companion``) cards from WHO:
1. Bill Potts (``0ebe67ed-8a71-4bbc-8e58-cebbd7b2d83f``)
   - Node 0: Whenever you cast an instant or sorcery spell that targets only Bill Potts
     or activate an ability that targets only Bill Potts, copy that spell or ability.
     You may choose new targets for the copy. This ability triggers only once each turn.
     (CR 603.2i, CR 707.10, CR 115.7d; Scryfall 2023-10-13 rulings 4751-4763).
   - Node 1: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
2. Clara Oswald (``542eae01-058d-4959-92a8-49d6b1e33ecd``)
   - Node 0: Impossible Girl — If Clara Oswald is your commander, choose a color before
     the game begins. Clara Oswald is the chosen color.
     (CR 113.6, CR 204.3, CR 613 Layer 5, CR 903.4; Scryfall 2023-10-13 rulings 26871-26877).
   - Node 1: If a triggered ability of a Doctor you control triggers, that ability triggers
     an additional time. (Already exact & trusted via ``trigger.participation.typed_source_event``).
   - Node 2: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
3. Ian Chesterton (``32c9ce8c-a19d-49e4-bc6d-c7182fa00b51``)
   - Node 0: Science Teacher — Each Saga spell you cast has replicate. The replicate cost is
     equal to its mana cost. (Copies of Saga spells become tokens.)
     (CR 702.56a-b, CR 707.10f, CR 714; Scryfall 2023-10-13 rulings 16075-16081).
   - Node 1: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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


def _program_has_op(program: Any, op: str) -> bool:
    if program is None:
        return False
    effects = getattr(program, "effects", ()) or ()
    return any(isinstance(e, Mapping) and e.get("op") == op for e in effects)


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
    from ..model import StackItem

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
    from ..model import StackItem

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
