from __future__ import annotations

"""Typed CR 702.85 Cascade trigger discovery and resolution coordination."""

from dataclasses import dataclass
from math import isfinite
from typing import Any, Callable, Protocol

from .ability_fragments import (
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    canonical_ability_fragments,
    spell_cast_keyword_trigger_specs,
)
from .cast_timing import type_line_has_card_type
from .errors import GameRuleError, StateInvariantError
from .linked_exile_return_model import ExiledObjectIdentity
from .model import CardInstance, StackItem
from .replacement.immutable import FrozenMap, thaw_value
from .selection.model import (
    SelectionContinuation, SelectionContract, decode_selection_continuation,
)
from .selection.exile_cast import (
    EXILE_CAST_PRODUCER_CASCADE,
)
from .rules.cast_cascade_grants import announced_cascade_instances
from .compiled_ability_fragments import compiled_stack_keyword_specs
from .semantic_runtime.battlefield_cascade_grants import (
    CASCADE_GRANT_EVENT, conditional_stack_cascade_programs, first_exile_cascade_specs_after_payment,
    first_controller_cast_cascade_specs_after_payment, first_treasure_cascade_specs_after_payment,
)


CASCADE_SEMANTIC_KEY = "builtin:cascade"


class CascadeHost(Protocol):
    state: Any
    semantics: Any
    permissions: Any
    seats: list[str]
    active_seats: list[str]

    def card_record(self, card: Any) -> Any: ...

    def _effective_card_data(self, card: Any) -> dict[str, Any]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def move_card(self, object_id: str, destination: str, **kwargs: Any) -> CardInstance: ...

    def _one_shot_exile_cast_options(self, **kwargs: Any) -> tuple[dict[str, Any], ...]: ...

    def _begin_one_shot_exile_cast_choice(self, **kwargs: Any) -> None: ...

    def _finish_one_shot_exile_cast_resolution(self, **kwargs: Any) -> None: ...


def compiled_cascade_specs(
    host: CascadeHost,
    card: CardInstance,
) -> tuple[SpellCastKeywordTriggerSpec, ...]:
    """Return every trusted printed Cascade instance on the selected spell face."""

    return compiled_stack_keyword_specs(host, card, SpellCastKeywordTriggerKind.CASCADE)


def cascade_trigger_items(
    host: CascadeHost,
    *,
    spell: StackItem,
    card: CardInstance,
    treasure_spent: int | None = None,
) -> tuple[StackItem, ...]:
    """Materialize one ordinary trigger occurrence per typed Cascade instance."""

    # Discovery is a cast-commit operation. A spell copy added directly to
    # the stack was never cast. A card copy that actually was cast still qualifies.
    if (spell.kind != "spell" or spell.card_object_id != card.object_id
            or card.zone != "stack" or host.state.cards.get(card.object_id) is not card
            or not any(entry is spell for entry in host.state.stack)):
        return ()
    from .semantic_runtime.p2_static_control_01_runtime import (
        consume_bigger_on_the_inside_cascade_specs,
        pending_bigger_on_the_inside_cascade_count,
    )

    specs = compiled_cascade_specs(host, card)
    has_bigger_grants = pending_bigger_on_the_inside_cascade_count(host, spell.controller) > 0
    has_grants = bool(announced_cascade_instances(spell.context)
                      or has_bigger_grants
                      or host.semantics.programs_for_event(CASCADE_GRANT_EVENT)
                      or conditional_stack_cascade_programs(host, card))
    if not specs and not has_grants:
        return ()
    effective = host._effective_card_data(card)
    if has_grants:
        specs += tuple(fragment for fragment in spell_cast_keyword_trigger_specs(
            canonical_ability_fragments(effective.get("ability_fragments", ()))
        ) if fragment.kind is SpellCastKeywordTriggerKind.CASCADE)
        specs += first_exile_cascade_specs_after_payment(host, spell)
        specs += first_treasure_cascade_specs_after_payment(host, spell, treasure_spent=treasure_spent)
        specs += first_controller_cast_cascade_specs_after_payment(host, spell)
        specs += consume_bigger_on_the_inside_cascade_specs(host, spell)
    if not specs:
        return ()
    from .rules.stack_controller_payment_cost import stack_mana_value

    source_mana_value = stack_mana_value(effective.get("mana_cost"), spell.x_value)
    result = []
    for index, spec in enumerate(specs, start=1):
        ref = host._next_ref("S")
        result.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=spell.controller,
                label=f"{spell.label} — Cascade",
                source_object_id=card.object_id,
                semantic_key=CASCADE_SEMANTIC_KEY,
                visibility=list(host.seats),
                context={
                    "event": "spell.cast",
                    "source_logical_object_id": card.logical_object_id,
                    "source_zone": "stack",
                    "source_spell_ref": spell.ref,
                    "source_spell_mana_value": source_mana_value,
                    "cascade_instance": index,
                    "cascade_spec": spec.to_dict(),
                },
            )
        )
    return tuple(result)


def _cascade_source_mana_value(item: StackItem) -> float:
    raw = item.context.get("source_spell_mana_value")
    if type(raw) not in {int, float} or raw < 0:
        raise StateInvariantError("Cascade trigger mana value is malformed")
    try:
        boundary = float(raw)
    except OverflowError as exc:
        raise StateInvariantError("Cascade trigger mana value is out of range") from exc
    if not isfinite(boundary):
        raise StateInvariantError("Cascade trigger mana value is not finite")
    try:
        spec = SpellCastKeywordTriggerSpec.from_dict(
            item.context.get("cascade_spec") or {}
        )
    except (TypeError, ValueError) as exc:
        raise StateInvariantError("Cascade trigger descriptor is malformed") from exc
    if spec.kind is not SpellCastKeywordTriggerKind.CASCADE:
        raise StateInvariantError("Cascade trigger descriptor changed kind")
    instance = item.context.get("cascade_instance")
    if type(instance) is not int or instance <= 0:
        raise StateInvariantError("Cascade trigger instance is malformed")
    return boundary


_WINDOW = "cascade_action_fingerprint"
_EXILE_RESUME = "cascade_exile_resume_fingerprint"
_ACTION_OPERATION = "selection.nontarget.cascade-action.v1"
_EXILE_OPERATION = "selection.nontarget.cascade-exile-replacement.v1"
_ACTION_KIND = "selection.cascade_action"


@dataclass(frozen=True, slots=True)
class CascadeWindow:
    """CR 702.85b receipt. Only actual exile incarnations in reveal order."""

    controller: str
    trigger_ref: str
    cards: tuple[ExiledObjectIdentity, ...]
    candidate: ExiledObjectIdentity | None

    def __post_init__(self) -> None:
        if self.candidate is not None and (not self.cards or self.cards[-1] != self.candidate):
            raise GameRuleError("Cascade candidate must be the last exile")
        if (len({card.object_id for card in self.cards}) != len(self.cards)
                or len({card.ref for card in self.cards}) != len(self.cards)
                or len({card.logical_object_id for card in self.cards}) != len(self.cards)):
            raise GameRuleError("Cascade window has repeated exile incarnations")

    def current(self, host: CascadeHost, *, strict: bool) -> tuple[list[CardInstance], CardInstance | None]:
        survivors: list[CardInstance] = []
        candidate = None
        for identity in self.cards:
            card = host.state.cards.get(identity.object_id)
            if not identity.matches_exiled_card(card):
                if strict:
                    raise GameRuleError("Cascade exile identity changed")
                continue
            if card.owner != self.controller or not card.is_card_object:
                raise GameRuleError("Cascade exile ownership changed")
            survivors.append(card)
            if identity == self.candidate:
                candidate = card
        return survivors, candidate


@dataclass(frozen=True, slots=True)
class CascadeAction:
    """One fully specified action from a trusted effect, never from a response."""

    effect_key: str
    label: str
    cards: tuple[ExiledObjectIdentity, ...]
    apply: Callable[[CascadeHost, tuple[CardInstance, ...]], None]


@dataclass(frozen=True, slots=True)
class CascadeLandHandler:
    """Closed permission for one land from this trigger's own exiles."""

    handler_id: str = "rule.cascade.land-tapped.v1"
    schema_version: int = 1
    event: str = "cascade.after-exile"
    family: str = "selection.cascade.land_tapped"
    rule_references: tuple[str, ...] = ("702.85b", "611.3b")
    capability_dependencies: tuple[str, ...] = ("selection.cascade.land_tapped", "trigger.keyword.cascade")

    def descriptor(self):
        return {"handler_id": self.handler_id, "event": self.event, "schema_version": self.schema_version,
                "requires_complete_card_program": True}

    def validate(self, descriptor):
        from .semantic_runtime.context import SemanticNodeError

        if (descriptor != self.descriptor() or type(descriptor["schema_version"]) is not int
                or descriptor["requires_complete_card_program"] is not True):
            raise SemanticNodeError("Invalid as-you-cascade land permission")
        return self

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


def _put_land_tapped(host: CascadeHost, selected: tuple[CardInstance, ...]) -> None:
    card, = selected
    host.move_card(card.object_id, "battlefield", controller=card.owner, putting_player=card.owner,
                   tapped=True, semantic_events=True, reason="As you cascade")


def _cascade_land_options(host: CascadeHost, window: CascadeWindow) -> tuple[CascadeAction, ...]:
    from .semantic_runtime.battlefield_cascade_grants import current_battlefield_keyword_grants

    handler = CascadeLandHandler()
    programs = host.semantics.programs_for_event(handler.event)
    if not programs:
        return ()
    grants = tuple(current_battlefield_keyword_grants(host, window.controller, handler, include_copies=True))
    if not grants:
        return ()
    declared = {f"{program.key}:{index}" for program in programs
                if set(handler.capability_dependencies) <= set(program.capability_dependencies)
                for index, descriptor in enumerate(program.handlers)
                if descriptor.get("handler_id") == handler.handler_id}
    if any(component not in declared or permission != handler for _, component, permission in grants):
        raise StateInvariantError("Unbound Cascade land permission")
    current, _ = window.current(host, strict=True)
    lands = tuple(identity for identity, card in zip(window.cards, current, strict=True)
                  if type_line_has_card_type(host._effective_card_data(card).get("type_line") or "", "land"))
    if not lands:
        return ()
    if len(grants) > 1 and len(lands) > 1:
        raise GameRuleError("Multiple independent as-you-cascade land selections are unsupported")
    return tuple(
        CascadeAction(f"{source.logical_object_id}:{component}", "Put this land onto the battlefield tapped",
                      (identity,), _put_land_tapped)
        for source, component, _ in grants for identity in lands
    )


def _actions(host: CascadeHost, window: CascadeWindow) -> tuple[CascadeAction, ...]:
    # No default permission. The effect owner enumerates the legal alternatives
    # without mutation, including any restrictions beyond exile membership.
    provider: Callable[[CascadeHost, CascadeWindow], tuple[CascadeAction, ...]] | None = getattr(
        type(host), "_cascade_action_options", None,
    )
    if not window.cards:
        return ()
    if provider is None:
        provider = _cascade_land_options
    if not callable(provider):
        raise StateInvariantError("Invalid Cascade grant provider")
    options = provider(host, window)
    if type(options) is not tuple:
        raise StateInvariantError("Cascade actions require a deterministic ordered tuple")
    seen = set()
    for option in options:
        if (not isinstance(option, CascadeAction) or not callable(option.apply)
                or type(option.effect_key) is not str or not option.effect_key
                or type(option.label) is not str or not option.label
                or type(option.cards) is not tuple or not option.cards
                or any(card not in window.cards for card in option.cards)
                or len(set(option.cards)) != len(option.cards)
                or (option.effect_key, option.cards) in seen):
            raise StateInvariantError("Invalid as-you-cascade option")
        seen.add((option.effect_key, option.cards))
    return options


def _selection(item: StackItem, window: CascadeWindow, options: tuple[CascadeAction, ...],
               revision: int) -> SelectionContinuation:
    return SelectionContinuation(
        contract=SelectionContract.NONTARGET_CHOICE, operation_id=_ACTION_OPERATION,
        actor=item.controller, stack_ref=item.ref, state_revision=revision,
        payload=FrozenMap({
            "stack_id": item.stack_id,
            "instance": item.context["cascade_instance"],
            "maximum": _cascade_source_mana_value(item),
            "cards": [card.to_dict() for card in window.cards],
            "candidate": window.candidate.ref if window.candidate else None,
            "options": [{"key": opt.effect_key, "label": opt.label,
                         "refs": [card.ref for card in opt.cards]} for opt in options],
        }),
    )


def _action_payload(item: StackItem, options: tuple[CascadeAction, ...]) -> dict[str, Any]:
    actions = [
        {"id": f"cascade:{index}", "action": "choose", "choice": f"cascade:{index}",
         "label": option.label, "cards": [card.ref for card in option.cards]}
        for index, option in enumerate(options)
    ]
    actions.append({"id": "decline", "action": "choose", "choice": "decline"})
    return {"stack": item.ref, "prompt": "Take an action as you cascade?", "legal_actions": actions}


def _offer_action(host: CascadeHost, item: StackItem, window: CascadeWindow) -> bool:
    options = _actions(host, window)
    if not options:
        return False
    window.current(host, strict=True)
    selection = _selection(item, window, options, host.state.revision)
    host.permissions.issue(
        kind=_ACTION_KIND, role="pilot", actors=[item.controller], allowed_actions=["choose"],
        payload_by_actor={item.controller: _action_payload(item, options)},
        continuation={"selection": selection.to_dict()},
    )
    # Pin the ordered identities on the resolving trigger independently of the
    # choice. No transient callable or new field enters ordinary Cascade records.
    item.context[_WINDOW] = selection.fingerprint
    return True


def _exile_replacement_selection(
    item: StackItem,
    card: ExiledObjectIdentity,
    exiled: tuple[ExiledObjectIdentity, ...],
    selections: tuple[Any, ...],
    required: Any,
    revision: int,
) -> SelectionContinuation:
    return SelectionContinuation(
        contract=SelectionContract.NONTARGET_CHOICE,
        operation_id=_EXILE_OPERATION,
        actor=required.pending.choice.chooser,
        stack_ref=item.ref,
        state_revision=revision,
        payload=FrozenMap({
            "stack_id": item.stack_id,
            "instance": item.context["cascade_instance"],
            "maximum": _cascade_source_mana_value(item),
            "card": card.to_dict(),
            "exiled": [identity.to_dict() for identity in exiled],
            "replacement_selections": [thaw_value(value) for value in selections],
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [effect.to_dict() for effect in required.effects],
        }),
    )


def _validate_paused_library_card(
    host: CascadeHost,
    controller: str,
    expected: ExiledObjectIdentity,
) -> CardInstance:
    library = host.state.players[controller].zones["library"]
    if not library or library[-1] != expected.object_id:
        raise GameRuleError("Cascade library top changed before replacement resume")
    card = host.state.cards.get(expected.object_id)
    if (card is None or card.zone != "library" or card.owner != controller
            or not card.is_card_object or card.ref != expected.ref
            or card.logical_object_id != expected.logical_object_id):
        raise GameRuleError("Cascade library card identity changed before replacement resume")
    return card


def _offer_exile_replacement(
    host: CascadeHost,
    item: StackItem,
    card: CardInstance,
    exiled: tuple[ExiledObjectIdentity, ...],
    selections: tuple[Any, ...],
    required: Any,
) -> None:
    from .replacement.ordering import replacement_choice_payload

    if _WINDOW in item.context:
        raise GameRuleError("Cascade cannot pause for exile replacement after exile ended")
    chooser = required.pending.choice.chooser
    if chooser not in host.active_seats:
        raise GameRuleError("Cascade replacement chooser is not active")
    paused_card = ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
    selection = _exile_replacement_selection(
        item, paused_card, exiled, selections, required, host.state.revision,
    )
    payload = replacement_choice_payload(required.pending, required.effects)
    host.permissions.issue(
        kind=_ACTION_KIND,
        role="pilot",
        actors=[chooser],
        allowed_actions=["choose"],
        payload_by_actor={chooser: payload},
        continuation={"selection": selection.to_dict()},
    )
    item.context[_EXILE_RESUME] = selection.fingerprint


def _complete_cascade_exile_replacement(host: CascadeHost, decision: Any) -> None:
    from .replacement.ordering import next_batch_replacement_choice, replacement_choice_payload
    from .replacement_decisions import _bind_entry_card_name_choice, _replacement_selection
    from .replacement_effects import ReplacementEffect, ReplacementEffectError, ReplacementEventBatch

    if (decision.kind != _ACTION_KIND or decision.role != "pilot" or decision.simultaneous
            or host.state.pending_decision is not None or not host.state.stack):
        raise GameRuleError("Cascade exile replacement is not resolving")
    item = host.state.stack[-1]
    if (item.semantic_key != CASCADE_SEMANTIC_KEY or item.controller not in host.active_seats
            or _EXILE_RESUME not in item.context or _WINDOW in item.context
            or not isinstance(decision.continuation, dict)
            or set(decision.continuation) != {"selection"}
            or type(decision.created_revision) is not int
            or decision.created_revision + 1 != host.state.revision
            or len(decision.actors) != 1):
        raise GameRuleError("Cascade exile replacement trigger or state changed")
    actor = decision.actors[0]
    if actor not in host.active_seats or set(decision.responses) != {actor}:
        raise GameRuleError("Cascade exile replacement actor changed")
    try:
        selection = decode_selection_continuation(
            decision.continuation,
            expected_contract=SelectionContract.NONTARGET_CHOICE,
            expected_operation_id=_EXILE_OPERATION,
        )
        if (selection.fingerprint != item.context[_EXILE_RESUME]
                or selection.actor != actor
                or selection.stack_ref != item.ref
                or selection.state_revision != decision.created_revision):
            raise GameRuleError("Cascade exile replacement receipt changed")
        payload = thaw_value(selection.payload)
        source_mana_value = _cascade_source_mana_value(item)
        if (payload["stack_id"] != item.stack_id
                or payload["instance"] != item.context["cascade_instance"]
                or payload["maximum"] != source_mana_value):
            raise GameRuleError("Cascade exile replacement trigger identity changed")
        paused_card = ExiledObjectIdentity.from_dict(payload["card"])
        exiled = tuple(ExiledObjectIdentity.from_dict(row) for row in payload["exiled"])
        if (len({entry.object_id for entry in exiled}) != len(exiled)
                or len({entry.ref for entry in exiled}) != len(exiled)
                or len({entry.logical_object_id for entry in exiled}) != len(exiled)):
            raise GameRuleError("Cascade exile replacement has duplicate exiled cards")
        prior_raw = payload["replacement_selections"]
        if not isinstance(prior_raw, list):
            raise GameRuleError("Cascade exile replacement selections are malformed")
        prior_selections = tuple(prior_raw)
        batch = ReplacementEventBatch.from_dict(payload["replacement_batch"])
        effects = tuple(ReplacementEffect.from_dict(row) for row in payload["replacement_effects"])
    except (ValueError, KeyError, TypeError, IndexError, ReplacementEffectError) as exc:
        raise GameRuleError("Malformed Cascade exile replacement receipt") from exc
    pending = next_batch_replacement_choice(batch, effects)
    if pending is None or pending.choice.chooser != actor:
        raise GameRuleError("Cascade exile replacement choice is stale")
    expected_payload = replacement_choice_payload(pending, effects)
    if decision.payload_by_actor != {actor: expected_payload}:
        raise GameRuleError("Cascade exile replacement prompt changed")
    response = decision.responses[actor]
    if not isinstance(response, dict) or response.get("action", "choose") != "choose":
        raise GameRuleError("Malformed Cascade exile replacement response")
    selected = _replacement_selection(response, pending, error_type=GameRuleError)
    selected = _bind_entry_card_name_choice(host, effects, response, selected, error_type=GameRuleError)
    _validate_paused_library_card(host, item.controller, paused_card)
    # Prevent nested callbacks from replaying a consumed continuation.
    item.context[_EXILE_RESUME] = "committing"
    _continue_exile_loop(
        host,
        item,
        exiled=list(exiled),
        source_mana_value=source_mana_value,
        pending_card=paused_card,
        pending_selections=(*prior_selections, selected),
    )


def complete_cascade_action(host: CascadeHost, decision: Any) -> None:
    """Resume a closed decision exactly once, without exiling another card."""

    raw_selection = decision.continuation.get("selection") if isinstance(decision.continuation, dict) else None
    if isinstance(raw_selection, dict) and raw_selection.get("operation_id") == _EXILE_OPERATION:
        _complete_cascade_exile_replacement(host, decision)
        return
    if (decision.kind != _ACTION_KIND or decision.role != "pilot" or decision.simultaneous
            or host.state.pending_decision is not None or not host.state.stack):
        raise GameRuleError("Cascade action is not resolving")
    item = host.state.stack[-1]
    actor = item.controller
    if (item.semantic_key != CASCADE_SEMANTIC_KEY or actor not in host.active_seats
            or decision.actors != [actor] or set(decision.responses) != {actor}
            or _WINDOW not in item.context or not isinstance(decision.continuation, dict)
            or set(decision.continuation) != {"selection"} or type(decision.created_revision) is not int
            or decision.created_revision + 1 != host.state.revision):
        raise GameRuleError("Cascade action trigger or actor changed")
    try:
        selection = decode_selection_continuation(
            decision.continuation,
            expected_contract=SelectionContract.NONTARGET_CHOICE,
            expected_operation_id=_ACTION_OPERATION,
        )
        if selection.fingerprint != item.context[_WINDOW]:
            raise GameRuleError("Cascade action receipt changed")
        payload = thaw_value(selection.payload)
        cards = tuple(ExiledObjectIdentity.from_dict(row) for row in payload["cards"])
        window = CascadeWindow(actor, item.ref, cards, cards[-1] if payload["candidate"] else None)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise GameRuleError("Malformed Cascade action receipt") from exc
    current, _ = window.current(host, strict=True)
    options = _actions(host, window)
    expected = _selection(item, window, options, decision.created_revision)
    public = _action_payload(item, options)
    if (not options or expected.fingerprint != selection.fingerprint
            or decision.payload_by_actor != {actor: public}):
        raise GameRuleError("Cascade action is stale")
    response = decision.responses[actor]
    if not isinstance(response, dict):
        raise GameRuleError("Malformed Cascade action response")
    choice = response.get("choice")
    if response.get("action") != "choose" or type(choice) is not str:
        raise GameRuleError("Malformed Cascade action")
    permitted = public["legal_actions"]
    index = next((i for i, action in enumerate(permitted) if action["choice"] == choice), None)
    if index is None:
        raise GameRuleError("Unknown Cascade action")
    offered = permitted[index]
    if any(key == "id" or key not in offered or value != offered[key] for key, value in response.items()):
        raise GameRuleError("Cascade action selection changed")
    option = None if choice == "decline" else options[index]
    # Prevent even a nested callback from replaying a consumed decision.
    item.context[_WINDOW] = "committing"
    if option is not None:
        by_identity = dict(zip(window.cards, current, strict=True))
        selected = tuple(by_identity[identity] for identity in option.cards)
        if option.apply(host, selected) is not None or host.state.pending_decision is not None:
            raise StateInvariantError("Cascade action must finish before casting")
    del item.context[_WINDOW]
    _finish_window(host, item, window)


def _card_is_cascade_eligible(
    host: CascadeHost,
    card: CardInstance,
    source_mana_value: float,
) -> bool:
    record = host.card_record(card)
    if record is None:
        raise StateInvariantError("Cascade exiled an unregistered card")
    front_type_line = (
        str(record.faces[0].get("type_line") or "")
        if record.faces
        else record.type_line
    )
    return (
        not type_line_has_card_type(front_type_line, "land")
        and float(record.mana_value) < source_mana_value
    )


def _continue_exile_loop(
    host: CascadeHost,
    item: StackItem,
    *,
    exiled: list[ExiledObjectIdentity],
    source_mana_value: float,
    pending_card: ExiledObjectIdentity | None = None,
    pending_selections: tuple[Any, ...] = (),
) -> None:
    from .replacement.ordering import ReplacementChoiceRequired

    library = host.state.players[item.controller].zones["library"]
    eligible: ExiledObjectIdentity | None = None
    resuming = pending_card is not None
    while library:
        if resuming:
            card = _validate_paused_library_card(host, item.controller, pending_card)
            selections = pending_selections
            resuming = False
            pending_card = None
            pending_selections = ()
        else:
            card = host.state.cards[library[-1]]
            if card.owner != item.controller or not card.is_card_object:
                raise StateInvariantError(
                    "Cascade requires an owned physical card in the controller's library"
                )
            selections = ()
        try:
            host.move_card(
                card.object_id,
                "exile",
                reason="Cascade",
                reveal_to=host.seats,
                semantic_events=True,
                replacement_selections=selections,
            )
        except ReplacementChoiceRequired as required:
            _offer_exile_replacement(host, item, card, tuple(exiled), selections, required)
            return
        if card.zone != "exile":
            if library and library[-1] == card.object_id:
                break
            continue
        exiled.append(ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id))
        if _card_is_cascade_eligible(host, card, source_mana_value):
            eligible = exiled[-1]
            break
    item.context.pop(_EXILE_RESUME, None)
    # A replacement may have moved an earlier exile while we continued
    # searching. It was exiled but can no longer be selected or cleaned up.
    live = tuple(identity for identity in exiled
                 if identity.matches_exiled_card(host.state.cards.get(identity.object_id)))
    window = CascadeWindow(item.controller, item.ref, live, eligible)
    if not _offer_action(host, item, window):
        _finish_window(host, item, window)


def begin_cascade_resolution(host: CascadeHost, item: StackItem) -> None:
    """Exile to the first eligible nonland, then cast or random-bottom atomically."""

    if item.semantic_key != CASCADE_SEMANTIC_KEY:
        raise StateInvariantError("Cascade owner received another stack item")
    if (_WINDOW in item.context or _EXILE_RESUME in item.context
            or host.state.pending_decision is not None
            or not host.state.stack or host.state.stack[-1] is not item):
        raise GameRuleError("Cascade trigger is stale or already resolving")
    if item.controller not in host.active_seats:
        host._finish_one_shot_exile_cast_resolution(
            item=item,
            producer=EXILE_CAST_PRODUCER_CASCADE,
            cleanup_cards=(),
            outcome="controller_left_game",
            candidate_ref=None,
        )
        return
    source_mana_value = _cascade_source_mana_value(item)
    _continue_exile_loop(
        host,
        item,
        exiled=[],
        source_mana_value=source_mana_value,
    )


def _finish_window(host: CascadeHost, item: StackItem, window: CascadeWindow) -> None:
    # Revalidate after a granted action, before opening a cast permission
    # or discharging the parent. Neither may run on a different trigger.
    if (not host.state.stack or host.state.stack[-1] is not item
            or window.trigger_ref != item.ref or window.controller != item.controller
            or host.state.pending_decision is not None
            or _WINDOW in item.context or _EXILE_RESUME in item.context):
        raise GameRuleError("Cascade parent changed during resolution")
    # A card moved by an intervening effect is neither a cast candidate nor
    # cleanup material, even if it returned to exile as a new incarnation.
    exiled, candidate = window.current(host, strict=False)
    source_mana_value = _cascade_source_mana_value(item)
    if candidate is not None and host._one_shot_exile_cast_options(
        actor=item.controller,
        card=candidate,
        maximum_mana_value=source_mana_value,
    ):
        host._begin_one_shot_exile_cast_choice(
            item=item,
            card=candidate,
            cleanup_cards=exiled,
            maximum_mana_value=source_mana_value,
            producer=EXILE_CAST_PRODUCER_CASCADE,
        )
        return
    host._finish_one_shot_exile_cast_resolution(
        item=item,
        producer=EXILE_CAST_PRODUCER_CASCADE,
        cleanup_cards=exiled,
        outcome="cast_unavailable" if window.candidate is not None else "no_candidate",
        candidate_ref=window.candidate.ref if window.candidate is not None else None,
    )


__all__ = [
    "CASCADE_SEMANTIC_KEY",
    "CascadeAction",
    "CascadeHost",
    "CascadeWindow",
    "begin_cascade_resolution",
    "cascade_trigger_items",
    "complete_cascade_action",
    "compiled_cascade_specs",
]
