"""Shared StackItem fixture builders for test modules."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from quorune.model import CardInstance, StackItem

if TYPE_CHECKING:
    from quorune.engine import CommanderEngine

_UNSET: Any = object()


def make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    kind: str = "spell",
    source_object_id: str | None = _UNSET,
    card_object_id: str | None = _UNSET,
    semantic_key: str | None = _UNSET,
    targets: Iterable[str] = _UNSET,
    modes: list[int] = _UNSET,
    x_value: int | None = _UNSET,
    visibility: list[str] = _UNSET,
    default_destination: str | None = _UNSET,
    context: dict[str, Any] | None = _UNSET,
    mana_spent_counts: dict[str, int] | None = _UNSET,
) -> StackItem:
    """Construct a StackItem preserving exact field presence and types."""
    kwargs: dict[str, Any] = {
        "stack_id": stack_id,
        "ref": ref,
        "kind": kind,
        "controller": controller,
        "label": label,
    }
    if source_object_id is not _UNSET:
        kwargs["source_object_id"] = source_object_id
    if card_object_id is not _UNSET:
        kwargs["card_object_id"] = card_object_id
    if semantic_key is not _UNSET:
        kwargs["semantic_key"] = semantic_key
    if targets is not _UNSET:
        kwargs["targets"] = targets
    if modes is not _UNSET:
        kwargs["modes"] = modes
    if x_value is not _UNSET:
        kwargs["x_value"] = x_value
    if visibility is not _UNSET:
        kwargs["visibility"] = visibility
    if default_destination is not _UNSET:
        kwargs["default_destination"] = default_destination
    if context is not _UNSET:
        kwargs["context"] = context if context is not None else {}
    if mana_spent_counts is not _UNSET:
        kwargs["mana_spent_counts"] = mana_spent_counts
    return StackItem(**kwargs)


def make_effect_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    kind: str = "spell",
    source_object_id: str | None = _UNSET,
    card_object_id: str | None = _UNSET,
    non_card_kind: str | None = None,
    x_value: int | None = _UNSET,
    effects: list[dict[str, Any]] | None = None,
    effect: Mapping[str, Any] | None = None,
    copy_effect: bool = False,
    op: str | None = None,
    effect_fields: Mapping[str, Any] | None = None,
    extra_effect: Mapping[str, Any] | None = None,
    base_context: Mapping[str, Any] | None = None,
    extra_context: Mapping[str, Any] | None = None,
    merge_extra_into_effect: bool = False,
) -> StackItem:
    """Construct a StackItem with a context['effects'] payload."""
    if effects is not None:
        effect_list: list[Any] = effects
    elif effect is not None:
        effect_list = [dict(effect) if copy_effect else effect]
    elif op is not None:
        built: dict[str, Any] = {"op": op}
        if effect_fields:
            built.update(effect_fields)
        if extra_effect:
            built.update(extra_effect)
        if merge_extra_into_effect and extra_context:
            built.update(extra_context)
        effect_list = [built]
    else:
        effect_list = []

    ctx: dict[str, Any] = dict(base_context) if base_context is not None else {}
    ctx["effects"] = effect_list
    if extra_context:
        ctx.update(extra_context)

    resolved_card_oid = card_object_id
    if non_card_kind is not None:
        src = None if source_object_id is _UNSET else source_object_id
        resolved_card_oid = None if kind == non_card_kind else src

    return make_stack_item(
        stack_id=stack_id,
        ref=ref,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=resolved_card_oid,
        x_value=x_value,
        context=ctx,
    )


def make_engine_stack_item(
    engine: CommanderEngine,
    *,
    controller: str,
    label: str,
    kind: str = "triggered_ability",
    ref: str | None = None,
    targets: Iterable[str] = _UNSET,
    source_object_id: str | None = _UNSET,
    source: CardInstance | None = _UNSET,
    card_object_id: str | None = _UNSET,
    semantic_key: str | None = _UNSET,
    include_visibility: bool = True,
    default_destination: str | None = _UNSET,
    context: dict[str, Any] | None = _UNSET,
    append_to_stack: bool = False,
) -> StackItem:
    """Construct a StackItem backed by an engine's ref generator and seats."""
    item_ref = engine._next_ref("S") if ref is None else ref
    resolved_source_oid = source_object_id
    if source is not _UNSET:
        resolved_source_oid = source.object_id if source is not None else None
    item = make_stack_item(
        stack_id=engine._stable_runtime_id("stack", item_ref),
        ref=item_ref,
        kind=kind,
        controller=controller,
        label=label,
        semantic_key=semantic_key,
        visibility=list(engine.seats) if include_visibility else _UNSET,
        targets=targets,
        source_object_id=resolved_source_oid,
        card_object_id=card_object_id,
        default_destination=default_destination,
        context=context,
    )
    if append_to_stack:
        engine.state.stack.append(item)
    return item


def push_resolving_stack_item(
    engine: CommanderEngine,
    *,
    stack_id: str,
    ref: str,
    kind: str,
    controller: str,
    label: str,
    card_object_id: str | None = _UNSET,
    source_object_id: str | None = _UNSET,
    targets: Iterable[str] = _UNSET,
    context: Mapping[str, Any] | None = None,
    extra_context: Mapping[str, Any] | None = None,
) -> StackItem:
    """Build a currently_resolving StackItem, append it to engine.state.stack, and return it."""
    ctx: dict[str, Any] = {"currently_resolving": True}
    if context:
        ctx.update(context)
    if extra_context:
        ctx.update(extra_context)
    item = make_stack_item(
        stack_id=stack_id,
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=card_object_id,
        source_object_id=source_object_id,
        targets=targets,
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


def push_engine_spell(
    engine: CommanderEngine,
    *,
    controller: str,
    label: str,
    card_object_id: str,
    source_object_id: str | None = _UNSET,
    semantic_key: str | None = _UNSET,
    default_destination: str | None = _UNSET,
    context: Mapping[str, Any] | None = None,
    close_decision: bool = False,
) -> StackItem:
    """Build a spell StackItem with engine ref/visibility, optionally close decision, and append."""
    stack_ref = engine._next_ref("S")
    item = make_stack_item(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=controller,
        label=label,
        source_object_id=source_object_id,
        card_object_id=card_object_id,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        default_destination=default_destination,
        context=dict(context or {}),
    )
    if close_decision:
        engine.permissions.close_decision()
    engine.state.stack.append(item)
    return item


def make_semantic_choice_continuation(
    *,
    handler_id: str,
    stack_ref: str,
    effect: Any,
    semantic_frame: Any = None,
    semantic_program_id: str | None = None,
    controller: str | None = None,
    handler_version: int = 1,
    semantic_program_version: int = 1,
    instruction_pointer: int = 0,
    remaining: tuple[Any, ...] = (),
    destination: str | None = None,
    note: str = "",
    freeze_effect: bool = False,
) -> Any:
    """Construct a SemanticChoiceContinuation (and optional frame) with exact defaults."""
    from quorune.replacement.immutable import FrozenMap
    from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame

    frame = semantic_frame
    if frame is None:
        if semantic_program_id is None or controller is None:
            raise ValueError("semantic_program_id and controller are required when semantic_frame is omitted")
        frame = SemanticChoiceFrame(
            semantic_program_id=semantic_program_id,
            semantic_program_version=semantic_program_version,
            stack_object=stack_ref,
            instruction_pointer=instruction_pointer,
            controller=controller,
        )
    return SemanticChoiceContinuation(
        handler_id=handler_id,
        handler_version=handler_version,
        stack_ref=stack_ref,
        effect=FrozenMap(effect) if freeze_effect else effect,
        remaining=remaining,
        destination=destination,
        note=note,
        semantic_frame=frame,
    )


def put_spell_card_on_stack(
    fixture: Any,
    engine: CommanderEngine,
    owner: str,
    name: str,
    *,
    ref: str,
    is_permanent_spell: bool,
    card: CardInstance,
) -> StackItem:
    """Move a pre-resolved fixture card to the stack and append a matching spell StackItem."""
    del fixture
    engine._remove_from_zone(card)
    engine._reset_zone_change(card, "stack")
    card.zone = "stack"
    card.controller = owner
    card.known_to = list(engine.seats)
    card.revealed_to = list(engine.seats)
    item = make_stack_item(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell",
        controller=owner,
        label=name,
        card_object_id=card.object_id,
        default_destination="battlefield" if is_permanent_spell else "graveyard",
        visibility=list(engine.seats),
        context={"dynamic_effects": []},
    )
    engine.state.stack.append(item)
    return item


def put_battlefield_creature_from_deck(
    engine: CommanderEngine,
    owner: str,
    *,
    ref: str,
) -> CardInstance:
    """Move the first non-commander off-battlefield creature owned by owner onto the battlefield."""
    for card in engine.state.cards.values():
        if (
            card.owner == owner
            and not card.is_commander
            and card.zone != "battlefield"
            and "creature" in str(engine._effective_card_data(card).get("type_line") or "").casefold()
        ):
            engine._remove_from_zone(card)
            engine._reset_zone_change(card, "battlefield")
            card.zone = "battlefield"
            card.controller = owner
            card.ref = ref
            card.known_to = list(engine.seats)
            card.revealed_to = list(engine.seats)
            engine.state.players[owner].zones["battlefield"].append(card.object_id)
            return card
    raise AssertionError(f"No creature found for seat {owner}")


def make_rules_fixture_session(
    db: Any,
    deck_a: Any,
    deck_b: Any,
    *,
    players: int,
    seed: int,
    auto_pass_empty: bool = False,
    reset_mode: str = "none",
    priority_player: str | None = _UNSET,
    clear_passes: bool = False,
    clear_logs: bool = False,
    precombat_main: bool = False,
    combat_step: str | None = None,
    combat_phase_index: int | None = None,
    include_combat_state: bool = False,
    card_override: str | None = None,
) -> Any:
    """Build a rules test session, keep all hands, and apply the requested fixture reset."""
    import copy

    from common import (
        keep_all,
        make_session,
        reset_rules_fixture_session,
        reset_rules_fixture_session_with_empty_stack,
        reset_rules_fixture_session_with_empty_triggers,
    )

    first_deck = deck_a
    if card_override is not None:
        first_deck = copy.deepcopy(deck_a)
        next(
            entry for entry in first_deck.entries if entry.board == "mainboard"
        ).name = card_override

    session = make_session(
        db,
        first_deck,
        deck_b,
        players=players,
        seed=seed,
        auto_pass_empty=auto_pass_empty,
    )
    keep_all(session)
    if reset_mode == "base":
        return reset_rules_fixture_session(session)
    if reset_mode == "empty_stack":
        return reset_rules_fixture_session_with_empty_stack(session)
    if reset_mode == "empty_triggers":
        return reset_rules_fixture_session_with_empty_triggers(session)

    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    if precombat_main:
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
    if priority_player is not _UNSET:
        engine.state.priority_player = priority_player
    if clear_passes:
        engine.state.priority_passes = []
    if combat_step is not None:
        engine.state.phase = "combat"
        engine.state.step = combat_step
        if combat_phase_index is not None:
            engine.state.phase_index = combat_phase_index
    if include_combat_state:
        from quorune.model import CombatState

        engine.state.combat = CombatState()
    if clear_logs:
        session.commands.clear()
        session.decisions.clear()
    return session


def pass_session_until(
    session: Any,
    predicate: Any,
    *,
    limit: int = 24,
    timeout_message: str = "Resolution did not reach the expected state",
) -> None:
    """Pass priority for the first pending principal until predicate() returns truthy."""
    for _ in range(limit):
        if predicate():
            return
        principals = session.pending_principals()
        if not principals:
            raise AssertionError("Resolution stopped without a decision")
        result = session.act(principals[0], {"action_id": "pass"})
        if not result.ok:
            raise AssertionError(result.summary)
    raise AssertionError(timeout_message)


def prepare_session_main_priority(session: Any, seat: str = "A") -> None:
    """Set precombat main with an empty stack, grant priority to seat, and pump."""
    engine = session.engine
    engine.state.active_player = seat
    engine.state.started = True
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine.state.stack.clear()
    engine.state.priority_passes = []
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.permissions.invalidate_current()
    engine._grant_priority(seat)
    engine.pump()


def stage_spell(
    session: Any,
    source: CardInstance,
    program: Any,
    *,
    targets: Iterable[str] = (),
    checkpoint_fn: Any,
) -> None:
    """Move a spell card onto the stack with its semantic program and grant priority to seat A."""
    try:
        from engine_advance_support import (
            grant_priority_and_reset_checkpoint,
            start_precombat_main,
        )
    except ImportError:
        from tests.engine_advance_support import (
            grant_priority_and_reset_checkpoint,
            start_precombat_main,
        )

    engine = session.engine
    engine._remove_from_zone(source)
    engine._reset_zone_change(source, "stack")
    source.zone = "stack"
    source.controller = "A"
    engine.state.stack.append(
        StackItem(
            stack_id=f"stack:{source.ref}",
            ref=f"S-{source.ref}",
            kind="spell",
            controller="A",
            label=source.printed_name,
            card_object_id=source.object_id,
            source_object_id=source.object_id,
            semantic_key=program.key,
            targets=list(targets),
            default_destination="graveyard",
            visibility=list(engine.seats),
            context={"targets_chosen_at_creation": True},
        )
    )
    start_precombat_main(engine)
    grant_priority_and_reset_checkpoint(session, "A", checkpoint_fn=checkpoint_fn)
