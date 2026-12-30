"""Neutral rules owner for self-mutation triggers exiling from library top.

Supports two closed trigger shapes on ``event = "permanent.mutated.self"``,
``active_zone = "battlefield"``, ``event_condition = None``, ``target_schema = None``:

1. ``mutate_exile_nonland_permanent_put_or_hand``:
   Exile cards face up from the top of your library until you exile a nonland
   permanent card. Put that card onto the battlefield or into your hand.
   - All exiled cards are revealed face up to all players (even if put in hand).
   - Non-matching cards (lands, instants, sorceries) remain in exile.
   - Controller chooses ``"battlefield"`` or ``"hand"`` after seeing the card.
   - An Aura entering without being cast does not target (ignores hexproof/shroud),
     respects its Enchant restriction, and remains in exile if unattachable (CR 303.4f-g).

2. ``mutate_exile_x_permanents_battlefield``:
   Exile cards face up from the top of your library until you exile X permanent
   cards, where X is the number of times this creature has mutated. Put those
   permanent cards onto the battlefield.
   - X comes from ``permanent_composition.topology.mutation_count`` on the live
     incarnation, or captured LKI if it left the battlefield (CR 608.2h, 702.140).
   - Fewer than X permanent cards exiles the entire library and enters those found.
   - Non-permanent cards and unattachable Auras remain in exile.
   - Entering Auras cannot enchant anything else entering simultaneously.
   - Lands entering this way do not consume ``land_plays_remaining``.

Reuses strictly existing trusted capabilities (0 new capabilities).
Zero card names, set codes, collector numbers, Oracle IDs, or Oracle-text reads.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import effective_type_line, type_parts
from ..errors import GameRuleError
from ..mutate_model import MUTATE_CAPABILITY, MUTATE_EVENT
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.state_access import (
    card_owner as _card_owner,
    is_in_game_player as _is_in_game_player,
    resolve_state as _resolve_state,
)

VERSION = 1
EVENT = f"{MUTATE_EVENT}.self"
ACTIVE_ZONE = "battlefield"
MECHANIC = "mutate-exile-until-permanent"
STATS_KEY = "mutate_exile_until_permanent_records"

NONLAND_PUT_OR_HAND_OP = "mutate_exile_nonland_permanent_put_or_hand"
NONLAND_PUT_OR_HAND_TEMPLATE = "mutate-exile-nonland-permanent-put-or-hand-v1"
NONLAND_PUT_OR_HAND_HANDLER_ID = "choice.mutate.exile_nonland_put_or_hand.v1"
NONLAND_PUT_OR_HAND_EVENT_CODE = "mutate.exile_nonland_put_or_hand"

X_PERMANENTS_BATTLEFIELD_OP = "mutate_exile_x_permanents_battlefield"
X_PERMANENTS_BATTLEFIELD_TEMPLATE = "mutate-exile-x-permanents-battlefield-v1"
X_PERMANENTS_BATTLEFIELD_HANDLER_ID = "choice.mutate.exile_x_permanents_battlefield.v1"
X_PERMANENTS_BATTLEFIELD_EVENT_CODE = "mutate.exile_x_permanents_battlefield"

OPS: frozenset[str] = frozenset({NONLAND_PUT_OR_HAND_OP, X_PERMANENTS_BATTLEFIELD_OP})
CORE_MECHANICS: tuple[str, ...] = ("cr-603-handling-triggered-abilities", MECHANIC)

NONLAND_PUT_OR_HAND_DEPS: tuple[str, ...] = (
    MUTATE_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "library.select.reveal_until_controller",
    "library.select.battlefield_controller",
    "zone.move.fixed_private_hand_choice",
)
X_PERMANENTS_BATTLEFIELD_DEPS: tuple[str, ...] = (
    MUTATE_CAPABILITY,
    "quantity_expression.source_mutation_count",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "library.select.reveal_until_controller",
    "library.select.battlefield_controller",
)
_PERMANENT_TYPES: frozenset[str] = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})


def nonland_put_or_hand_effect() -> dict[str, Any]:
    return {"op": NONLAND_PUT_OR_HAND_OP, "schema_version": VERSION, "player": "$controller", "source": "$source"}


def x_permanents_battlefield_effect() -> dict[str, Any]:
    return {"op": X_PERMANENTS_BATTLEFIELD_OP, "schema_version": VERSION, "player": "$controller", "source": "$source"}


def decode_mutate_exile_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(effect, Mapping):
        raise ValueError("Mutate exile-until-permanent effect must be a mapping")
    raw = thaw_value(effect)
    op = raw.get("op")
    expected = (
        nonland_put_or_hand_effect() if op == NONLAND_PUT_OR_HAND_OP
        else x_permanents_battlefield_effect() if op == X_PERMANENTS_BATTLEFIELD_OP
        else None
    )
    if expected is None or type(raw.get("schema_version")) is not int or raw != expected:
        raise ValueError("Mutate exile-until-permanent instruction has invalid closed schema")
    return dict(raw)


def mutate_exile_until_permanent_node_capabilities(
    *, effects: Sequence[Any], target_schema: Any = None,
    mechanic_ids: Sequence[str] | frozenset[str] | set[str] = (),
    active_zone: str | None = ACTIVE_ZONE, event: str | None = EVENT,
    event_condition: Any = None, cost_schema: Any = None,
) -> tuple[str, ...]:
    del mechanic_ids
    if (active_zone != ACTIVE_ZONE or event != EVENT or event_condition is not None
            or target_schema is not None or cost_schema is not None
            or len(effects) != 1 or not isinstance(effects[0], Mapping)):
        return ()
    try:
        decoded = decode_mutate_exile_effect(effects[0])
    except (TypeError, ValueError):
        return ()
    return NONLAND_PUT_OR_HAND_DEPS if decoded["op"] == NONLAND_PUT_OR_HAND_OP else X_PERMANENTS_BATTLEFIELD_DEPS


def mutate_exile_until_permanent_runtime_dependencies(program: Any) -> tuple[str, ...]:
    effects = tuple(getattr(program, "effects", ()) or ())
    if not any(isinstance(e, Mapping) and e.get("op") in OPS for e in effects):
        return ()
    if getattr(program, "handlers", None) or getattr(program, "trigger_limit", None) is not None:
        raise ValueError("Mutate exile-until-permanent trigger cannot carry extra handlers or limits")
    deps = mutate_exile_until_permanent_node_capabilities(
        effects=effects, target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()), active_zone=getattr(program, "active_zone", None),
        event=getattr(program, "event", None), event_condition=getattr(program, "event_condition", None),
        cost_schema=getattr(program, "cost_schema", None),
    )
    if not deps:
        raise ValueError("Mutate exile-until-permanent program has invalid closed shape")
    return deps


@dataclass(frozen=True, slots=True)
class MutateExileNonlandPutOrHandIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    destination: str
    expected_match_object_id: str = ""
    expected_match_logical_object_id: str = ""
    aura_target_ref: str | None = None


@dataclass(frozen=True, slots=True)
class MutateExileXPermanentsIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    expected_mutation_count: int | None = None
    aura_attachments: tuple[tuple[str, str], ...] = ()


INTENT_TYPES: tuple[type, ...] = (MutateExileNonlandPutOrHandIntent, MutateExileXPermanentsIntent)


def _card_type_line_str(host: Any, card: Any) -> str:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping) and data.get("type_line"):
                return str(data["type_line"])
        except Exception:
            pass
    try:
        eff = effective_type_line(host, card)
        if eff:
            return str(eff)
    except Exception:
        pass
    direct = str(getattr(card, "type_line", "") or "")
    if direct:
        return direct
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    rec_getter = getattr(host, "card_record", None)
    if callable(rec_getter):
        try:
            rec = rec_getter(card)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str]]:
    types, subtypes, _supertypes = type_parts(_card_type_line_str(host, card))
    return {t.casefold() for t in types}, {s.casefold() for s in subtypes}


def _is_permanent_card(host: Any, card: Any) -> bool:
    return bool(_card_type_parts(host, card)[0] & _PERMANENT_TYPES)


def _is_nonland_permanent_card(host: Any, card: Any) -> bool:
    types = _card_type_parts(host, card)[0]
    return bool(types & _PERMANENT_TYPES) and "land" not in types


def _is_aura_card(host: Any, card: Any) -> bool:
    types, subtypes = _card_type_parts(host, card)
    return "enchantment" in types and "aura" in subtypes


def _card_by_id_or_ref(state: Any, key: str) -> Any | None:
    if not key:
        return None
    cards = getattr(state, "cards", None) or {}
    if (direct := cards.get(key)) is not None:
        return direct
    return next((c for c in cards.values() if str(getattr(c, "ref", "") or "") == key), None)


def _all_in_game_players(state: Any) -> tuple[str, ...]:
    return tuple(sorted(seat for seat in (getattr(state, "players", None) or {}) if _is_in_game_player(state, seat)))


def _authoritative_mutation_count(
    state: Any, *, source_object_id: str, source_logical_object_id: str, fallback_count: int | None,
) -> int:
    card = (getattr(state, "cards", None) or {}).get(source_object_id) if source_object_id else None
    if (card is not None and getattr(card, "zone", None) == "battlefield"
            and (not source_logical_object_id or getattr(card, "logical_object_id", None) == source_logical_object_id)):
        comp = getattr(card, "permanent_composition", None)
        count = getattr(getattr(comp, "topology", None), "mutation_count", None) if comp is not None else None
        return count if type(count) is int and count >= 0 else 0
    return fallback_count if type(fallback_count) is int and fallback_count >= 0 else 0


def _legal_aura_targets_non_targeting(
    host: Any, aura: Any, *, controller: str, allowed_object_ids: frozenset[str] | None = None,
) -> tuple[str, ...]:
    state = _resolve_state(host)
    getter = getattr(host, "_compiled_enchant_spec", None)
    spec = None
    if callable(getter):
        try:
            spec = getter(aura)
        except Exception:
            spec = None
    if spec is None:
        return ()
    try:
        from ..aura.runtime import legal_aura_target_refs
        refs = tuple(legal_aura_target_refs(host, aura, spec, controller=controller, as_target=False))
    except Exception:
        return ()
    if allowed_object_ids is None:
        return tuple(sorted(set(refs)))
    players = getattr(state, "players", None) or {}
    return tuple(sorted({
        ref for ref in refs
        if ref in players or (
            (t := _card_by_id_or_ref(state, ref)) is not None
            and getattr(t, "object_id", "") in allowed_object_ids
        )
    }))


def _scan_library_top_until_nonland_permanent(host: Any, state: Any, controller: str) -> tuple[list[Any], Any | None]:
    player = (getattr(state, "players", None) or {}).get(controller)
    library = list(player.zones.get("library", [])) if player is not None else []
    scanned: list[Any] = []
    for oid in reversed(library):  # library[-1] is TOP.
        if (card := _card_by_id_or_ref(state, str(oid))) is None:
            continue
        scanned.append(card)
        if _is_nonland_permanent_card(host, card):
            return scanned, card
    return scanned, None


def _scan_library_top_until_x_permanents(host: Any, state: Any, controller: str, count: int) -> tuple[list[Any], list[Any]]:
    if count <= 0:
        return [], []
    player = (getattr(state, "players", None) or {}).get(controller)
    library = list(player.zones.get("library", [])) if player is not None else []
    scanned: list[Any] = []
    matched: list[Any] = []
    for oid in reversed(library):  # library[-1] is TOP.
        if (card := _card_by_id_or_ref(state, str(oid))) is None:
            continue
        scanned.append(card)
        if _is_permanent_card(host, card):
            matched.append(card)
            if len(matched) >= count:
                break
    return scanned, matched


def _record_outcome(host: Any, state: Any, *, actor: str, code: str, summary: str, details: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    stats = getattr(state, "stats", None)
    if isinstance(stats, dict):
        stats.setdefault(STATS_KEY, []).append(details)
    if callable(logger := getattr(host, "_log", None)):
        logger(actor, code, summary, details, importance=2)
    return code, details


def resolve_mutate_exile_nonland_put_or_hand(
    host: Any, *, actor: str, destination: str, source_ref: str = "", stack_ref: str = "",
    expected_match_object_id: str = "", expected_match_logical_object_id: str = "",
    aura_target_ref: str | None = None,
) -> tuple[str, dict[str, Any]]:
    if destination not in {"battlefield", "hand", "none"}:
        raise GameRuleError(f"Invalid destination choice {destination!r}.")
    if (state := _resolve_state(host)) is None:
        raise GameRuleError("Mutate exile-until-nonland requires an active game state.")
    from ..zone_transitions import ZoneTransitionOwner
    owner_util = ZoneTransitionOwner(host)
    scanned, match = _scan_library_top_until_nonland_permanent(host, state, actor)
    if match is not None and destination == "none":
        raise GameRuleError("A nonland permanent card was found; choose 'battlefield' or 'hand'.")
    if expected_match_object_id and (
        match is None or match.object_id != expected_match_object_id
        or (expected_match_logical_object_id and match.logical_object_id != expected_match_logical_object_id)
    ):
        raise GameRuleError("Library top changed before committing exile-until-nonland choice.")

    match_oid = match.object_id if match is not None else ""
    match_ref = match.ref if match is not None else ""
    chosen_aura_target: str | None = None
    aura_remained_in_exile = False
    if match is not None and destination == "battlefield" and _is_aura_card(host, match):
        legal_aura = _legal_aura_targets_non_targeting(host, match, controller=actor)
        if aura_target_ref is not None:
            if aura_target_ref not in legal_aura:
                raise GameRuleError(f"Illegal non-targeting Aura attachment {aura_target_ref!r}.")
            chosen_aura_target = aura_target_ref
        elif legal_aura:
            chosen_aura_target = legal_aura[0]
        else:
            aura_remained_in_exile = True

    all_players = _all_in_game_players(state)
    exiled_refs: list[str] = []
    for card in scanned:
        owner_util.move_card(card.object_id, "exile", reveal_to=all_players,
                             reason="mutate_exile_until_nonland_permanent", semantic_events=True)
        exiled_refs.append(card.ref)

    put_ref = ""
    final_zone = "exile"
    if match is not None and (exiled_match := _card_by_id_or_ref(state, match_oid)) is not None and exiled_match.zone == "exile":
        if destination == "hand":
            owner_util.move_card(exiled_match.object_id, "hand", controller=_card_owner(exiled_match) or actor,
                                 reveal_to=all_players, reason="mutate_exile_nonland_to_hand", semantic_events=True)
            if (after := _card_by_id_or_ref(state, match_oid)) is not None and after.zone == "hand":
                put_ref, final_zone = after.ref, "hand"
        elif destination == "battlefield" and not aura_remained_in_exile:
            owner_util.move_card(exiled_match.object_id, "battlefield", controller=actor,
                                 aura_target_ref=chosen_aura_target, resolving_as_aura_spell=False,
                                 reason="mutate_exile_nonland_to_battlefield", semantic_events=True)
            if (after := _card_by_id_or_ref(state, match_oid)) is not None and after.zone == "battlefield":
                put_ref, final_zone = after.ref, "battlefield"

    details = {
        "op": NONLAND_PUT_OR_HAND_OP, "actor": actor, "source_ref": source_ref, "stack_ref": stack_ref,
        "exiled_refs": exiled_refs, "matched_ref": match_ref, "destination": destination,
        "put_ref": put_ref, "final_zone": final_zone, "aura_target_ref": chosen_aura_target or "",
        "aura_remained_in_exile": aura_remained_in_exile,
        "remaining_in_exile_refs": [r for r in exiled_refs if r != match_ref or final_zone == "exile"],
        "revealed_to": list(all_players),
    }
    return _record_outcome(host, state, actor=actor, code=NONLAND_PUT_OR_HAND_EVENT_CODE,
                           summary=f"Exiled {len(exiled_refs)} card(s); {match_ref or 'none'} -> {final_zone}.",
                           details=details)


def resolve_mutate_exile_x_permanents_battlefield(
    host: Any, *, actor: str, source_ref: str = "", source_object_id: str = "",
    source_logical_object_id: str = "", stack_ref: str = "",
    expected_mutation_count: int | None = None, aura_attachments: Mapping[str, str] | None = None,
) -> tuple[str, dict[str, Any]]:
    if (state := _resolve_state(host)) is None:
        raise GameRuleError("Mutate exile-X-permanents requires an active game state.")
    count = _authoritative_mutation_count(
        state, source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id, fallback_count=expected_mutation_count,
    )
    if count <= 0:
        return _record_outcome(host, state, actor=actor, code=X_PERMANENTS_BATTLEFIELD_EVENT_CODE,
                               summary="Mutate count was 0; exiled 0 cards.", details={
                                   "op": X_PERMANENTS_BATTLEFIELD_OP, "actor": actor, "source_ref": source_ref,
                                   "stack_ref": stack_ref, "mutation_count": 0, "exiled_refs": [],
                                   "matched_refs": [], "put_onto_battlefield_refs": [], "aura_attachments": {},
                                   "auras_remained_in_exile_refs": [], "remaining_in_exile_refs": [],
                               })

    # Pre-existing battlefield IDs BEFORE any card enters (CR 303.4 simultaneous-entry exclusion).
    preexisting_ids = frozenset(
        oid for oid, c in (getattr(state, "cards", None) or {}).items()
        if getattr(c, "zone", None) == "battlefield" and not getattr(c, "phased_out", False)
    )
    scanned, matched = _scan_library_top_until_x_permanents(host, state, actor, count)
    requested = dict(aura_attachments or {})
    non_aura_oids: list[str] = []
    aura_plans: list[tuple[Any, str | None]] = []
    auras_remained_refs: list[str] = []

    for card in matched:
        if _is_aura_card(host, card):
            legal_pre = _legal_aura_targets_non_targeting(host, card, controller=actor, allowed_object_ids=preexisting_ids)
            chosen = requested.get(card.ref)
            if chosen is not None:
                if chosen not in legal_pre:
                    raise GameRuleError(f"Aura {card.ref!r} cannot enchant {chosen!r} (must be a legal pre-existing permanent).")
                aura_plans.append((card, chosen))
            elif legal_pre:
                aura_plans.append((card, legal_pre[0]))
            else:
                auras_remained_refs.append(card.ref)
        else:
            non_aura_oids.append(card.object_id)

    for extra_ref in set(requested) - {c.ref for c, _ in aura_plans}:
        raise GameRuleError(f"Unexpected Aura attachment selection for {extra_ref!r}.")

    from ..zone_transitions import ZoneTransitionOwner
    owner_util = ZoneTransitionOwner(host)
    all_players = _all_in_game_players(state)
    exiled_refs: list[str] = []
    for card in scanned:
        owner_util.move_card(card.object_id, "exile", reveal_to=all_players,
                             reason="mutate_exile_x_permanents", semantic_events=True)
        exiled_refs.append(card.ref)

    live_non_auras = [oid for oid in non_aura_oids if (c := _card_by_id_or_ref(state, oid)) is not None and c.zone == "exile"]
    if len(live_non_auras) > 1:
        owner_util.move_cards_simultaneously(
            [(oid, "battlefield") for oid in live_non_auras],
            destination_controllers={oid: actor for oid in live_non_auras},
            reason="mutate_exile_x_permanents_entry", log=True,
        )
    elif len(live_non_auras) == 1:
        owner_util.move_card(live_non_auras[0], "battlefield", controller=actor,
                             reason="mutate_exile_x_permanents_entry", semantic_events=True)
    put_refs = [
        entered.ref for oid in live_non_auras
        if (entered := _card_by_id_or_ref(state, oid)) is not None and entered.zone == "battlefield"
    ]

    committed_attachments: dict[str, str] = {}
    for aura_card, target_ref in aura_plans:
        live_aura = _card_by_id_or_ref(state, aura_card.object_id)
        if live_aura is None or live_aura.zone != "exile" or target_ref is None:
            auras_remained_refs.append(aura_card.ref)
            continue
        owner_util.move_card(live_aura.object_id, "battlefield", controller=actor,
                             aura_target_ref=target_ref, resolving_as_aura_spell=False,
                             reason="mutate_exile_x_permanents_aura_entry", semantic_events=True)
        if (entered := _card_by_id_or_ref(state, aura_card.object_id)) is not None and entered.zone == "battlefield":
            put_refs.append(entered.ref)
            committed_attachments[entered.ref] = target_ref
        else:
            auras_remained_refs.append(aura_card.ref)

    put_set = set(put_refs)
    details = {
        "op": X_PERMANENTS_BATTLEFIELD_OP, "actor": actor, "source_ref": source_ref, "stack_ref": stack_ref,
        "mutation_count": count, "exiled_refs": exiled_refs, "matched_refs": [c.ref for c in matched],
        "put_onto_battlefield_refs": put_refs, "aura_attachments": committed_attachments,
        "auras_remained_in_exile_refs": auras_remained_refs,
        "remaining_in_exile_refs": [r for r in exiled_refs if r not in put_set],
        "revealed_to": list(all_players),
    }
    return _record_outcome(host, state, actor=actor, code=X_PERMANENTS_BATTLEFIELD_EVENT_CODE,
                           summary=f"Exiled {len(exiled_refs)} card(s) for X={count}; entered {len(put_refs)} permanent(s).",
                           details=details)


def bind_mutate_exile_until_permanent_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") not in OPS:
        return None
    state = _resolve_state(host)
    source_oid = str(getattr(item, "source_object_id", "") or "")
    source_card = (getattr(state, "cards", None) or {}).get(source_oid) if (state is not None and source_oid) else None
    source_ref = str(getattr(source_card, "ref", "") or "") if source_card is not None else ""
    source_lid = str(getattr(source_card, "logical_object_id", "") or "") if source_card is not None else ""
    bound = {
        **raw_effect, "_source_ref": source_ref, "_source_object_id": source_oid,
        "_source_logical_object_id": source_lid, "_stack_ref": str(getattr(item, "ref", "") or ""),
    }
    if raw_effect.get("op") == X_PERMANENTS_BATTLEFIELD_OP:
        count = (getattr(item, "context", None) or {}).get("mutation_count")
        if type(count) is not int or count < 0:
            count = _authoritative_mutation_count(
                state, source_object_id=source_oid, source_logical_object_id=source_lid, fallback_count=None
            )
        bound["_expected_mutation_count"] = count
    return bound


def execute_mutate_exile_until_permanent_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MutateExileNonlandPutOrHandIntent):
        return resolve_mutate_exile_nonland_put_or_hand(
            sink, actor=intent.actor, destination=intent.destination,
            source_ref=intent.source_ref, stack_ref=intent.stack_ref,
            expected_match_object_id=intent.expected_match_object_id,
            expected_match_logical_object_id=intent.expected_match_logical_object_id,
            aura_target_ref=intent.aura_target_ref,
        )
    if isinstance(intent, MutateExileXPermanentsIntent):
        return resolve_mutate_exile_x_permanents_battlefield(
            sink, actor=intent.actor, source_ref=intent.source_ref,
            source_object_id=intent.source_object_id, source_logical_object_id=intent.source_logical_object_id,
            stack_ref=intent.stack_ref, expected_mutation_count=intent.expected_mutation_count,
            aura_attachments=dict(intent.aura_attachments),
        )
    raise TypeError(f"Unsupported mutate exile intent: {type(intent).__name__}")


def _host_from_context(context: Any) -> Any:
    from ..semantic_choices.context import shared_host_from_context_29cd3880
    from ..semantic_choices.model import SemanticChoiceError
    if (host := shared_host_from_context_29cd3880(context)) is None:
        raise SemanticChoiceError("Mutate exile-until-permanent choice requires a live host context.")
    return host


@dataclass(frozen=True, slots=True)
class MutateExileNonlandPutOrHandChoiceHandler:
    operation: str = NONLAND_PUT_OR_HAND_OP
    handler_id: str = NONLAND_PUT_OR_HAND_HANDLER_ID
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("303.4f", "303.4g", "400.3", "603.2", "701.10a", "702.140")
    capability_dependencies: tuple[str, ...] = NONLAND_PUT_OR_HAND_DEPS

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any):
        from ..semantic_choices.model import ScalarChoice, SemanticChoiceError, automatic_preparation, requested_preparation
        actor = str(getattr(context, "stack_controller", "") or getattr(context, "actor", "") or "")
        if not actor:
            raise SemanticChoiceError("Mutate exile-until-nonland requires stack_controller.")
        scanned, match = _scan_library_top_until_nonland_permanent(host, _resolve_state(host), actor)
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        source_lid = str(effect.get("_source_logical_object_id") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")
        if match is None:
            return automatic_preparation(
                reason="mutate_exile_nonland_library_exhausted", continuation_effect=FrozenMap(effect),
                intent=MutateExileNonlandPutOrHandIntent(
                    actor=actor, stack_ref=stack_ref, source_ref=source_ref,
                    source_object_id=source_oid, source_logical_object_id=source_lid, destination="none",
                ),
            )
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        match_name = str(getattr(match, "printed_name", "") or match.ref)
        match_type = _card_type_line_str(host, match)
        continuation = FrozenMap({
            **clean, "_source_ref": source_ref, "_source_object_id": source_oid,
            "_source_logical_object_id": source_lid, "_stack_ref": stack_ref,
            "_preview_exiled_refs": tuple(c.ref for c in scanned), "_preview_match_ref": match.ref,
            "_preview_match_object_id": match.object_id,
            "_preview_match_logical_object_id": match.logical_object_id,
            "_preview_match_name": match_name, "_preview_match_type_line": match_type,
        })
        return requested_preparation(
            prompt="Put the exiled nonland permanent card onto the battlefield or into your hand.",
            choice=ScalarChoice("destination", ("battlefield", "hand")),
            public_context=FrozenMap({
                "operation": self.operation, "stack": stack_ref,
                "exiled_refs": [c.ref for c in scanned], "matched_ref": match.ref,
                "matched_name": match_name, "matched_type_line": match_type,
                "options": [{"id": "battlefield", "label": "Onto the battlefield"}, {"id": "hand", "label": "Into your hand"}],
            }),
            continuation_effect=continuation,
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any):
        from ..semantic_choices.model import ScalarChoice, SemanticChoiceError, intent_completion
        del host, query
        effect = continuation.effect
        actor = str(continuation.semantic_frame.controller or "")
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Mutate destination response must be a mapping.")
        if set(response) - {"action", "destination", "aura_target_ref", "choice_schema"} or response.get("action", "choose") != "choose":
            raise SemanticChoiceError("Mutate destination response has unexpected fields.")
        dest = response.get("destination")
        if dest not in ("battlefield", "hand"):
            raise SemanticChoiceError("Mutate destination must be 'battlefield' or 'hand'.")
        if "choice_schema" in response:
            expected_schema = FrozenMap(ScalarChoice("destination", ("battlefield", "hand")).choice_schema())
            if not isinstance(response["choice_schema"], Mapping) or FrozenMap(response["choice_schema"]) != expected_schema:
                raise SemanticChoiceError("Mutate destination response changed its issued choice schema.")
        aura_target = response.get("aura_target_ref")
        if aura_target is not None and (type(aura_target) is not str or not aura_target):
            raise SemanticChoiceError("aura_target_ref must be a non-empty object ref string.")
        return intent_completion(intent=MutateExileNonlandPutOrHandIntent(
            actor=actor, stack_ref=str(effect.get("_stack_ref") or continuation.stack_ref or ""),
            source_ref=str(effect.get("_source_ref") or ""), source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""), destination=dest,
            expected_match_object_id=str(effect.get("_preview_match_object_id") or ""),
            expected_match_logical_object_id=str(effect.get("_preview_match_logical_object_id") or ""),
            aura_target_ref=aura_target,
        ))

    def prepare(self, effect: Mapping[str, Any], context: Any):
        return self.prepare_with_host(_host_from_context(context), effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any):
        from ..semantic_choices.model import SemanticChoiceError
        del query
        raise SemanticChoiceError("Mutate destination completion requires host context.")


@dataclass(frozen=True, slots=True)
class MutateExileXPermanentsChoiceHandler:
    operation: str = X_PERMANENTS_BATTLEFIELD_OP
    handler_id: str = X_PERMANENTS_BATTLEFIELD_HANDLER_ID
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("303.4f", "303.4g", "603.2", "608.2h", "701.10a", "702.140", "730.2")
    capability_dependencies: tuple[str, ...] = X_PERMANENTS_BATTLEFIELD_DEPS

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any):
        from ..semantic_choices.model import SemanticChoiceError, automatic_preparation
        actor = str(getattr(context, "stack_controller", "") or getattr(context, "actor", "") or "")
        if not actor:
            raise SemanticChoiceError("Mutate exile-X-permanents requires stack_controller.")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        source_lid = str(effect.get("_source_logical_object_id") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")
        fallback_count = effect.get("_expected_mutation_count")
        count = _authoritative_mutation_count(
            _resolve_state(host), source_object_id=source_oid, source_logical_object_id=source_lid,
            fallback_count=fallback_count if type(fallback_count) is int else None,
        )
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return automatic_preparation(
            reason="mutate_exile_x_permanents_battlefield",
            continuation_effect=FrozenMap({**clean, "_preview_mutation_count": count}),
            intent=MutateExileXPermanentsIntent(
                actor=actor, stack_ref=stack_ref, source_ref=source_ref,
                source_object_id=source_oid, source_logical_object_id=source_lid,
                expected_mutation_count=fallback_count if type(fallback_count) is int else count,
            ),
        )

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any):
        from ..semantic_choices.model import SemanticChoiceError
        del host, continuation, response, query
        raise SemanticChoiceError("Mutate exile-X-permanents resolves automatically with no pending choice.")

    def prepare(self, effect: Mapping[str, Any], context: Any):
        return self.prepare_with_host(_host_from_context(context), effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any):
        from ..semantic_choices.model import SemanticChoiceError
        del continuation, response, query
        raise SemanticChoiceError("Mutate exile-X-permanents resolves automatically with no pending choice.")


CHOICE_HANDLERS: tuple[Any, ...] = (
    MutateExileNonlandPutOrHandChoiceHandler(),
    MutateExileXPermanentsChoiceHandler(),
)

__all__ = (
    "ACTIVE_ZONE", "CHOICE_HANDLERS", "CORE_MECHANICS", "EVENT", "INTENT_TYPES", "MECHANIC",
    "MutateExileNonlandPutOrHandChoiceHandler", "MutateExileNonlandPutOrHandIntent",
    "MutateExileXPermanentsChoiceHandler", "MutateExileXPermanentsIntent",
    "NONLAND_PUT_OR_HAND_DEPS", "NONLAND_PUT_OR_HAND_EVENT_CODE", "NONLAND_PUT_OR_HAND_HANDLER_ID",
    "NONLAND_PUT_OR_HAND_OP", "NONLAND_PUT_OR_HAND_TEMPLATE", "OPS", "STATS_KEY", "VERSION",
    "X_PERMANENTS_BATTLEFIELD_DEPS", "X_PERMANENTS_BATTLEFIELD_EVENT_CODE",
    "X_PERMANENTS_BATTLEFIELD_HANDLER_ID", "X_PERMANENTS_BATTLEFIELD_OP",
    "X_PERMANENTS_BATTLEFIELD_TEMPLATE",
    "bind_mutate_exile_until_permanent_effect", "decode_mutate_exile_effect",
    "execute_mutate_exile_until_permanent_intent", "mutate_exile_until_permanent_node_capabilities",
    "mutate_exile_until_permanent_runtime_dependencies", "nonland_put_or_hand_effect",
    "resolve_mutate_exile_nonland_put_or_hand", "resolve_mutate_exile_x_permanents_battlefield",
    "x_permanents_battlefield_effect",
)
