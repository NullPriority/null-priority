"""Semantic runtime, intent, and choice handler for Goldwardens' Gambit (ONC).

Oracle text:
    Affinity for Equipment (This spell costs {1} less to cast for each
    Equipment you control.)
    Create five 2/2 red Rebel creature tokens. They gain haste until end of
    turn. For each of those tokens, you may attach an Equipment you control
    to it.

Official ruling (2023-02-04):
    "You choose which Equipment to attach to each token, then attach those
    Equipment all at once. You can't move the same Equipment around to each
    of the tokens as the ability resolves."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..errors import GameRuleError
from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance, Event, StackItem
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence,
)
from .semantic_runtime_helpers_03 import (
    shared_log_event_1bf4bccd as _log_event,
)
from .semantic_runtime_helpers_12 import shared_resolve_state_cards

# ---------------------------------------------------------------------------
# Identifiers & constants
# ---------------------------------------------------------------------------

GOLDWARDENS_GAMBIT_NAME = "Goldwardens' Gambit"
GOLDWARDENS_GAMBIT_CAPABILITY = (
    "spell.goldwardens_gambit.rebel_tokens_haste_attach_equipment"
)
GOLDWARDENS_GAMBIT_TEMPLATE_ID = "goldwardens-gambit-v1"
GOLDWARDENS_GAMBIT_OP = "goldwardens_gambit_create_and_equip"
GOLDWARDENS_GAMBIT_HANDLER_ID = "choice.goldwardens_gambit.v1"
GOLDWARDENS_GAMBIT_EVENT = "goldwardens_gambit.resolved"
GOLDWARDENS_GAMBIT_STATS_KEY = "goldwardens_gambit_records"

REBEL_TOKEN_COUNT = 5
REBEL_TOKEN_NAME = "Rebel"
REBEL_TOKEN_TYPE_LINE = "Creature \u2014 Rebel"
REBEL_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": REBEL_TOKEN_TYPE_LINE,
    "colors": ["R"],
    "power": "2",
    "toughness": "2",
    "oracle_text": "",
    "keywords": [],
}

GOLDWARDENS_GAMBIT_RULE_REFS: tuple[str, ...] = (
    "111.1",
    "301.5",
    "608.2",
    "611.2a",
    "701.3a",
    "702.10",
    "702.41",
)

GOLDWARDENS_GAMBIT_CAPABILITY_DEPS: tuple[str, ...] = (
    GOLDWARDENS_GAMBIT_CAPABILITY,
    "token.creation.fixed_definition",
    "effect.choice.optional_fixed",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_battlefield_equipment(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        return False
    _, subtypes, _ = type_parts(type_line)
    return "equipment" in subtypes


def eligible_equipment_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of Equipment permanents controlled by ``controller``."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in cards.values():
        if _card_controller(card) != controller:
            continue
        if not _is_battlefield_equipment(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if ref:
            refs.append(str(ref))
    return tuple(sorted(refs))


def _normalize_attachment_requests(
    attachments: Mapping[int | str, str | None] | Sequence[tuple[int | str, str | None]] | None,
) -> tuple[tuple[int | str, str], ...]:
    if attachments is None:
        return ()
    items: list[tuple[int | str, str | None]]
    if isinstance(attachments, Mapping):
        items = list(attachments.items())
    elif isinstance(attachments, Sequence) and not isinstance(attachments, (str, bytes)):
        items = []
        for entry in attachments:
            if not isinstance(entry, Sequence) or isinstance(entry, (str, bytes)) or len(entry) != 2:
                raise SemanticNodeError(
                    "Attachment choices must be (token_key, equipment_ref) pairs"
                )
            items.append((entry[0], entry[1]))
    else:
        raise SemanticNodeError(
            "Attachment choices must be a mapping or sequence of pairs"
        )

    normalized: list[tuple[int | str, str]] = []
    for token_key, equipment_ref in items:
        if equipment_ref is None or str(equipment_ref).strip() == "":
            continue
        if isinstance(token_key, bool) or not isinstance(token_key, (int, str)):
            raise SemanticNodeError(
                f"Invalid token key {token_key!r} for Goldwardens' Gambit attachment"
            )
        normalized.append((token_key, str(equipment_ref).strip()))
    return tuple(normalized)


def _resolve_token_card(
    host_or_query: Any,
    token_refs: Sequence[str],
    token_key: int | str,
) -> tuple[str, CardInstance]:
    if isinstance(token_key, int):
        if token_key < 0 or token_key >= len(token_refs):
            raise SemanticNodeError(
                f"Token index {token_key} out of range for {len(token_refs)} created Rebel tokens"
            )
        ref = token_refs[token_key]
    else:
        if token_key not in token_refs:
            raise SemanticNodeError(
                f"Token ref {token_key!r} was not created by this Goldwardens' Gambit resolution"
            )
        ref = token_key
    card = _card_by_ref(host_or_query, ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        raise SemanticNodeError(
            f"Created Rebel token {ref!r} is not on the battlefield"
        )
    return ref, card


def validate_attachment_choices(
    host_or_query: Any,
    controller: str,
    token_refs: Sequence[str],
    attachments: Mapping[int | str, str | None] | Sequence[tuple[int | str, str | None]] | None,
) -> list[tuple[str, CardInstance, str, CardInstance]]:
    """Validate optional Equipment-to-token choices atomically.

    Enforces CR 301.5 / 701.3a and the 2023-02-04 ruling: all chosen Equipment
    attach simultaneously, so the same Equipment cannot be assigned to more
    than one token.
    """
    requests = _normalize_attachment_requests(attachments)
    seen_tokens: set[str] = set()
    seen_equipment: set[str] = set()
    resolved_pairs: list[tuple[str, CardInstance, str, CardInstance]] = []

    for token_key, equipment_ref in requests:
        token_ref, token_card = _resolve_token_card(host_or_query, token_refs, token_key)
        if token_ref in seen_tokens:
            raise SemanticNodeError(
                f"Duplicate attachment choice for Rebel token {token_ref!r}"
            )
        if equipment_ref in seen_equipment:
            raise SemanticNodeError(
                f"Equipment {equipment_ref!r} cannot be attached to multiple tokens "
                "during the same Goldwardens' Gambit resolution"
            )
        eq_card = _card_by_ref(host_or_query, equipment_ref)
        if eq_card is None or not _is_battlefield_equipment(host_or_query, eq_card):
            raise SemanticNodeError(
                f"Object {equipment_ref!r} is not an eligible Equipment on the battlefield"
            )
        if _card_controller(eq_card) != controller:
            raise SemanticNodeError(
                f"Controller {controller!r} does not control Equipment {equipment_ref!r}"
            )
        seen_tokens.add(token_ref)
        seen_equipment.add(equipment_ref)
        resolved_pairs.append((token_ref, token_card, equipment_ref, eq_card))

    return resolved_pairs


def _attach_equipment_simultaneously(
    state: Any,
    pairs: Sequence[tuple[str, CardInstance, str, CardInstance]],
) -> list[dict[str, Any]]:
    """Detach all chosen Equipment from prior hosts, then attach all at once."""
    cards = getattr(state, "cards", None) or {}
    pending: list[tuple[str, CardInstance, str, CardInstance, str | None]] = []
    for token_ref, token_card, equipment_ref, eq_card in pairs:
        prev_host_oid = getattr(eq_card, "attached_to", None)
        pending.append(
            (
                token_ref,
                token_card,
                equipment_ref,
                eq_card,
                str(prev_host_oid) if prev_host_oid else None,
            )
        )

    # Phase 1: detach all chosen Equipment from previous hosts.
    for _, token_card, _, eq_card, prev_host_oid in pending:
        target_oid = str(getattr(token_card, "object_id", "") or "")
        eq_oid = str(getattr(eq_card, "object_id", "") or "")
        if prev_host_oid and prev_host_oid != target_oid:
            prev_host = cards.get(prev_host_oid)
            if prev_host is not None:
                prev_attachments = getattr(prev_host, "attachments", None)
                if isinstance(prev_attachments, list) and eq_oid in prev_attachments:
                    prev_attachments.remove(eq_oid)

    # Phase 2: attach all chosen Equipment simultaneously to their tokens.
    records: list[dict[str, Any]] = []
    for token_ref, token_card, equipment_ref, eq_card, prev_host_oid in pending:
        target_oid = str(getattr(token_card, "object_id", "") or "")
        eq_oid = str(getattr(eq_card, "object_id", "") or "")
        eq_card.attached_to = target_oid
        eq_ann = getattr(eq_card, "annotations", None)
        if not isinstance(eq_ann, dict):
            eq_ann = {}
            eq_card.annotations = eq_ann
        eq_ann["attached_to_ref"] = token_ref

        attachments = getattr(token_card, "attachments", None)
        if isinstance(attachments, list):
            if eq_oid and eq_oid not in attachments:
                attachments.append(eq_oid)
        else:
            token_card.attachments = [eq_oid] if eq_oid else []

        records.append(
            {
                "token_ref": token_ref,
                "equipment_ref": equipment_ref,
                "previous_host_object_id": prev_host_oid,
            }
        )
    return records


def _record_resolution_event(
    host_or_query: Any,
    controller: str,
    details: dict[str, Any],
) -> None:
    _log_event(
        host_or_query,
        controller,
        GOLDWARDENS_GAMBIT_EVENT,
        f"{GOLDWARDENS_GAMBIT_NAME}: created {details['token_count']} Rebel tokens, "
        f"attached {len(details['attached'])} Equipment",
        details,
    )


# ---------------------------------------------------------------------------
# Intent
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GoldwardensGambitIntent:
    controller: str
    source_ref: str
    attachments: tuple[tuple[int | str, str], ...] = ()
    capability: str = GOLDWARDENS_GAMBIT_CAPABILITY


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def execute_goldwardens_gambit(
    host_or_query: Any,
    intent: GoldwardensGambitIntent,
) -> tuple[str, dict[str, Any]]:
    """Create five 2/2 red Rebel tokens with haste until EOT and attach Equipment."""
    from ..token_creation import create_tokens

    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(state)

    # Create five 2/2 red Rebel creature tokens with haste until end of turn.
    token_refs = tuple(
        create_tokens(
            host_or_query,
            intent.controller,
            name=REBEL_TOKEN_NAME,
            quantity=REBEL_TOKEN_COUNT,
            characteristics=dict(REBEL_TOKEN_CHARACTERISTICS),
            temporary_keywords=("haste",),
            reason=GOLDWARDENS_GAMBIT_NAME,
        )
    )

    # Validate all chosen attachments BEFORE mutating any attachment state.
    validated_pairs = validate_attachment_choices(
        host_or_query,
        intent.controller,
        token_refs,
        intent.attachments,
    )

    attached_records = _attach_equipment_simultaneously(state, validated_pairs)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "turn_sequence": tseq,
        "token_count": len(token_refs),
        "token_refs": list(token_refs),
        "haste_until_eot": True,
        "attached": attached_records,
        "capability": intent.capability,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, GOLDWARDENS_GAMBIT_STATS_KEY).append(dict(details))
    _record_resolution_event(host_or_query, intent.controller, details)
    return intent.controller, details


def resolve_goldwardens_gambit(
    host_or_query: Any,
    *,
    controller: str,
    source_ref: str = "",
    attachments: Mapping[int | str, str | None] | Sequence[tuple[int | str, str | None]] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Convenience entry point validating and resolving Goldwardens' Gambit."""
    normalized = _normalize_attachment_requests(attachments)
    intent = GoldwardensGambitIntent(
        controller=controller,
        source_ref=source_ref,
        attachments=normalized,
    )
    return execute_goldwardens_gambit(host_or_query, intent)


# ---------------------------------------------------------------------------
# Stack effect binding & Choice Handler
# ---------------------------------------------------------------------------

def bind_goldwardens_gambit_effect(
    item: StackItem,
    descriptor: Mapping[str, Any],
) -> GoldwardensGambitIntent:
    """Bind a stack item and choice descriptor into a ``GoldwardensGambitIntent``."""
    controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError("Goldwardens' Gambit stack item requires a controller")
    source_ref = str(getattr(item, "source_ref", "") or getattr(item, "card_ref", "") or "")
    raw_attachments = descriptor.get("attachments")
    normalized = _normalize_attachment_requests(raw_attachments)
    return GoldwardensGambitIntent(
        controller=controller,
        source_ref=source_ref,
        attachments=normalized,
    )


class GoldwardensGambitChoiceHandler:
    """Runtime choice handler for Goldwardens' Gambit optional distinct attachments."""

    handler_id: str = GOLDWARDENS_GAMBIT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.token_attach"
    event: str = GOLDWARDENS_GAMBIT_EVENT
    rule_references: tuple[str, ...] = GOLDWARDENS_GAMBIT_RULE_REFS
    capability_dependencies: tuple[str, ...] = GOLDWARDENS_GAMBIT_CAPABILITY_DEPS

    def validate(self, descriptor: Mapping[str, Any]) -> tuple[tuple[int | str, str], ...]:
        if not isinstance(descriptor, Mapping):
            raise SemanticNodeError("Goldwardens' Gambit descriptor must be a mapping")
        op = descriptor.get("op")
        if op is not None and op != GOLDWARDENS_GAMBIT_OP:
            raise SemanticNodeError(
                f"Unexpected operation {op!r} for {self.handler_id}"
            )
        return _normalize_attachment_requests(descriptor.get("attachments"))

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: Any,
    ) -> tuple[GoldwardensGambitIntent, ...]:
        attachments = self.validate(descriptor)
        controller = str(
            getattr(context, "controller", "")
            or descriptor.get("controller")
            or ""
        )
        if not controller:
            raise SemanticNodeError("Goldwardens' Gambit lowering requires a controller")
        source_ref = str(
            getattr(context, "source_ref", "")
            or descriptor.get("source_ref")
            or ""
        )
        return (
            GoldwardensGambitIntent(
                controller=controller,
                source_ref=source_ref,
                attachments=attachments,
            ),
        )


DISTINCT_EQUIPMENT_COMMIT = "distinct_token_equipment_version"


def _creation_shape(effect, player):
    return (type(effect.get("version")) is int and type(effect.get("token_count")) is int
            and effect.get("haste_until_eot") is True and effect.get("attach_distinct_equipment") is True
            and FrozenMap(effect) == FrozenMap({
                "op": GOLDWARDENS_GAMBIT_OP, "player": player, "version": 1,
                "token_count": REBEL_TOKEN_COUNT, "token_name": REBEL_TOKEN_NAME,
                "token_type_line": REBEL_TOKEN_TYPE_LINE, "token_colors": ["R"],
                "token_power": "2", "token_toughness": "2",
                "haste_until_eot": True, "attach_distinct_equipment": True,
            }))


def is_closed_distinct_equipment_program(program):
    return (len(program.effects) == 1 and program.effects[0].get("op") == GOLDWARDENS_GAMBIT_OP
            and (program.event, program.active_zone) == ("resolve", "stack")
            and not program.handlers and program.target_schema is None and program.cost_schema is None
            and program.event_condition is None and program.ability_id.startswith("spell:")
            and set(GOLDWARDENS_GAMBIT_CAPABILITY_DEPS) <= set(program.capability_dependencies)
            and _creation_shape(program.effects[0], "$controller"))


def _require_resolving_spell(host, item, actor):
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.targets or not item.context.get("currently_resolving")):
        raise GameRuleError("Equipment choices require the original resolving spell")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_distinct_equipment_program(program)):
        raise GameRuleError("The spell lost its authorized token and Equipment instruction")


def distinct_equipment_candidates(host, item, actor, effect):
    from ..effect_runtime.controlled_attachment_batch import eligible_equipment_for_creature

    _require_resolving_spell(host, item, actor)
    if "cards" not in effect:
        return ()
    cards, index = effect["cards"], effect.get("index")
    if (not isinstance(cards, (tuple, list)) or type(index) is not int or index < 0
            or index > len(cards) or len(set(cards)) != len(cards)):
        raise GameRuleError("The created token sequence changed")
    if index == len(cards):
        return ()
    token, equipment = eligible_equipment_for_creature(host, actor, cards[index])
    if token is None or not token.is_token:
        return ()
    used = {row[2] for row in effect["selected"]}
    return tuple(sorted(set(equipment) - used))


def commit_distinct_equipment(host, effect, *, actor, reason):
    from ..attachments import validate_attachment_sources
    from ..effect_runtime.controlled_attachment_batch import (
        commit_legal_object_attachment, eligible_equipment_for_creature,
    )
    from ..rules.reconfigure import source_has_reconfigure
    from ..unattachment_triggers import dispatch_unattachment, prepare_equipment_unattachment

    item = host.state.stack[-1] if host.state.stack else None
    _require_resolving_spell(host, item, actor)
    if (set(effect) - {"_runtime_source", "reason"} != {"op", DISTINCT_EQUIPMENT_COMMIT, "stack", "selected"}
            or effect["op"] != "attach" or effect["stack"] != item.ref
            or type(effect[DISTINCT_EQUIPMENT_COMMIT]) is not int or effect[DISTINCT_EQUIPMENT_COMMIT] != 1
            or not isinstance(effect["selected"], (tuple, list)) or not effect["selected"]):
        raise GameRuleError("The distinct attachment result lost its original instruction")
    moves, recipients, sources = [], set(), set()
    for pair in effect["selected"]:
        if (not isinstance(pair, (tuple, list)) or len(pair) != 4
                or any(type(value) is not str or not value for value in pair)):
            raise GameRuleError("Each attachment needs two exact object identities")
        ref, identity, equipment, incarnation = pair
        token, legal = eligible_equipment_for_creature(host, actor, ref)
        card = legal.get(equipment)
        if (token is None or not token.is_token or token.logical_object_id != identity
                or card is None or card.logical_object_id != incarnation
                or ref in recipients or equipment in sources):
            raise GameRuleError("The selected Equipment or token is no longer eligible")
        recipients.add(ref)
        sources.add(equipment)
        moves.append((card, token, source_has_reconfigure(host, card)))
    validate_attachment_sources(host.state.cards, host.state.players, tuple(card for card, _, _ in moves))
    former = [prepare_equipment_unattachment(host, card) for card, _, _ in moves]
    for card, token, reconfigure in moves:
        commit_legal_object_attachment(host, actor, card, token, "equipment", reason, known_reconfigure=reconfigure)
    for occurrence in former:
        dispatch_unattachment(host, occurrence)


def _advance_equipment(effect, stack, selected):
    index = effect["index"] + 1
    if index < len(effect["cards"]):
        return (FrozenMap({"op": GOLDWARDENS_GAMBIT_OP, "player": effect["player"], "cards": effect["cards"],
                           "index": index, "selected": selected}),)
    if not selected:
        return ()
    return (FrozenMap({"op": "attach", DISTINCT_EQUIPMENT_COMMIT: 1, "stack": stack, "selected": selected}),)


@dataclass(frozen=True, slots=True)
class DistinctEquipmentChoiceHandler:
    operation: str = GOLDWARDENS_GAMBIT_OP
    handler_id: str = GOLDWARDENS_GAMBIT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = GOLDWARDENS_GAMBIT_RULE_REFS
    capability_dependencies: tuple[str, ...] = GOLDWARDENS_GAMBIT_CAPABILITY_DEPS
    continuation_fields: tuple[str, ...] = (
        "player", "version", "token_count", "token_name", "token_type_line", "token_colors", "token_power",
        "token_toughness", "haste_until_eot", "attach_distinct_equipment", "cards", "index", "selected",
        "recipient_identity", "candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("recipient", "legal_actions.choice_schema", "prompt")
    mutation_path: tuple[str, ...] = ("CreateTokenIntent", "commit_distinct_equipment")
    replay_fixture: str = "distinct-token-equipment"
    test_modules: tuple[str, ...] = ("tests.test_goldwardens_gambit",)

    def prepare(self, effect, context):
        from ..semantic_choices.model import (
            AutoContinue, IntentResultObjects, ObjectChoice, SemanticChoiceError,
            SemanticChoicePreparation, SemanticChoiceRequest,
        )
        from .token_creation_intent import CreateTokenIntent

        actor = context.actor
        if actor != context.stack_controller or actor != effect.get("player"):
            raise SemanticChoiceError("The resolving controller changed")
        if "cards" not in effect:
            if not _creation_shape(effect, actor):
                raise SemanticChoiceError("Token creation requires its complete printed instruction")
            creation = CreateTokenIntent(
                actor=actor, controller=actor, name=REBEL_TOKEN_NAME, quantity=REBEL_TOKEN_COUNT,
                characteristics=FrozenMap(REBEL_TOKEN_CHARACTERISTICS), temporary_keywords=("Haste",),
                reason=context.stack_label,
            )
            follow = FrozenMap({"op": self.operation, "player": actor, "cards": [], "index": 0, "selected": []})
            return SemanticChoicePreparation(None, FrozenMap(effect), preparation_intents=(creation,),
                auto_continue=AutoContinue("Choose Equipment for the created tokens.",
                                           prepend_effects=(follow,), objects_from_result=IntentResultObjects(0, 0)))
        if set(effect) != {"op", "player", "cards", "index", "selected"}:
            raise SemanticChoiceError("Unexpected attachment choice fields")
        if not effect["cards"] or not context.query.choice_candidate_refs():
            return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=AutoContinue(
                "No legal Equipment for this token.",
                prepend_effects=_advance_equipment(effect, context.stack_ref, effect["selected"]),
            ))
        ref = effect["cards"][effect["index"]]
        token = context.query.object(ref, zones=("battlefield",))
        candidates = {key: context.query.object(key, zones=("battlefield",)).logical_object_id
                      for key in context.query.choice_candidate_refs()}
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose up to one Equipment to attach to this token.",
                choice=ObjectChoice("cards", tuple(candidates), ("battlefield",), minimum=0, maximum=1, optional=True),
                public_context=FrozenMap({"recipient": ref, "stack": context.stack_ref, "operation": self.operation}),
            ),
            continuation_effect=FrozenMap({**effect, "recipient_identity": token.logical_object_id,
                                           "candidates": candidates}),
        )

    def complete(self, continuation, response, query):
        from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError

        effect = continuation.effect
        selected = tuple(effect["selected"])
        refs = response.get("cards", ())
        if not isinstance(refs, (tuple, list)) or len(refs) > 1:
            raise SemanticChoiceError("Choose at most one Equipment per token")
        if refs:
            ref, = refs
            token_ref = effect["cards"][effect["index"]]
            token = query.object(token_ref, zones=("battlefield",))
            if (type(ref) is not str or ref not in effect["candidates"] or ref not in query.choice_candidate_refs()
                    or token is None or token.logical_object_id != effect["recipient_identity"]
                    or query.object(ref, zones=("battlefield",)).logical_object_id != effect["candidates"][ref]):
                raise SemanticChoiceError("Choose a current unused Equipment for the original token")
            selected += ((token_ref, token.logical_object_id, ref, effect["candidates"][ref]),)
        return SemanticChoiceCompletion(prepend_effects=_advance_equipment(effect, continuation.stack_ref, selected))


def describe_resolution_event(details: Mapping[str, Any]) -> Event:
    """Construct a typed ``Event`` model from resolution details."""
    tseq = int(details.get("turn_sequence") or 0)
    actor = str(details.get("controller") or "")
    return Event(
        event_id=str(details.get("event_id") or f"{GOLDWARDENS_GAMBIT_EVENT}:{tseq}"),
        revision=int(details.get("revision") or 0),
        turn_sequence=tseq,
        active_player=str(details.get("active_player") or actor),
        phase=str(details.get("phase") or "main"),
        step=str(details.get("step") or "main1"),
        actor=actor,
        code=GOLDWARDENS_GAMBIT_EVENT,
        summary=f"{GOLDWARDENS_GAMBIT_NAME}: created {details.get('token_count', 0)} Rebel tokens",
        details=dict(details),
    )


__all__ = [
    "GOLDWARDENS_GAMBIT_CAPABILITY",
    "GOLDWARDENS_GAMBIT_CAPABILITY_DEPS",
    "GOLDWARDENS_GAMBIT_EVENT",
    "GOLDWARDENS_GAMBIT_HANDLER_ID",
    "GOLDWARDENS_GAMBIT_NAME",
    "GOLDWARDENS_GAMBIT_OP",
    "GOLDWARDENS_GAMBIT_RULE_REFS",
    "GOLDWARDENS_GAMBIT_STATS_KEY",
    "GOLDWARDENS_GAMBIT_TEMPLATE_ID",
    "GoldwardensGambitChoiceHandler",
    "GoldwardensGambitIntent",
    "REBEL_TOKEN_CHARACTERISTICS",
    "REBEL_TOKEN_COUNT",
    "REBEL_TOKEN_NAME",
    "REBEL_TOKEN_TYPE_LINE",
    "bind_goldwardens_gambit_effect",
    "describe_resolution_event",
    "eligible_equipment_refs",
    "execute_goldwardens_gambit",
    "resolve_goldwardens_gambit",
    "validate_attachment_choices",
]
