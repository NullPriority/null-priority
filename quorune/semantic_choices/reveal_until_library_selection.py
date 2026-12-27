from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..reveal_until_library_selection_model import (
    CHOSEN_NAME_REVEAL_VERSION, REVEAL_UNTIL_OPERATION, REVEAL_UNTIL_CAPABILITY,
    REVEAL_UNTIL_REFLEXIVE_VERSION, reveal_until_partition,
    GROUPED_RECEIPT_FIELD, GroupedRevealReceipt, grouped_assimilation_effect,
    uses_grouped_assimilation, validate_grouped_assimilation_effect,
)
from .model import (
    ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation,
)
from .model import automatic_preparation, requested_preparation


def _all_revealed_hand_intents(fixed,context):
    from ..rules.library_selection import LibrarySelectionArrangement,LibrarySelectionObjectIdentity
    from ..semantic_runtime.intents import LibrarySelectionIntent,RevealLibraryCardsIntent
    refs = context.query.library_refs(context.actor,top_first=True)[:fixed['look_count']]
    rows = [context.query.object(ref,zones=('library',)) for ref in refs]
    looked = tuple(LibrarySelectionObjectIdentity(row.object_id,row.logical_object_id,row.ref) for row in rows)
    arrangement = LibrarySelectionArrangement(looked,refs,(),'graveyard','chosen')
    return (RevealLibraryCardsIntent(actor=context.actor,player=context.actor,viewer=context.actor,
                refs_top_first=refs,reason=context.stack_label,public=True),
        LibrarySelectionIntent(actor=context.actor,player=context.actor,arrangement=arrangement,
            reason=context.stack_label,source_stack_ref=context.stack_ref,
            looked_are_public=True,selected_are_public=True))


def _prepare_reflexive_partition(effect, context, fixed, revealed):
    from ..reflexive_trigger_model import QueueRevealUntilReflexiveIntent
    from .fixed_library_selection import FixedLibrarySelectionChoiceHandler

    partition = FixedLibrarySelectionChoiceHandler().prepare(fixed, context)
    reveal, move = partition.preparation_intents
    # Lock the revealed incarnation before its zone changes. Placement waits for spell resolution.
    enqueue = QueueRevealUntilReflexiveIntent(context.actor, context.stack_ref, revealed.logical_object_id)
    return SemanticChoicePreparation(
        request=None, continuation_effect=FrozenMap(effect),
        preparation_intents=(reveal, enqueue, move),
        auto_continue=partition.auto_continue,
    )


def _prepare_equipped_death_reveal(effect, context):
    from ..rules.equipped_death_reveal import bound_subtypes

    bound_subtypes(effect, player=context.actor)
    if not context.query.library_refs(context.actor, top_first=True):
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="There are no cards to reveal.",
        )
    return requested_preparation(
        prompt="Reveal cards until you find a creature card that shares a creature type?",
        choice=ScalarChoice("choice", legal_values=("apply", "decline")),
        public_context=FrozenMap({"operation": REVEAL_UNTIL_OPERATION}),
        continuation_effect=FrozenMap(effect),
    )


def _complete_equipped_death_reveal(continuation, response, query):
    from ..reveal_until_library_selection_model import read_reveal_until_prefix
    from ..rules.equipped_death_reveal import bound_subtypes
    from ..rules.library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity
    from ..semantic_runtime.intents import LibrarySelectionIntent, RevealLibraryCardsIntent
    from ..shared_creature_type_model import canonical_creature_types

    actor = continuation.semantic_frame.controller
    subtypes = bound_subtypes(continuation.effect, player=actor)
    choice = response.get("choice")
    if choice == "decline":
        return SemanticChoiceCompletion()
    if choice != "apply" or actor not in query.active_seats:
        raise SemanticChoiceError("The resolving controller owns the reveal choice")

    wanted = frozenset(subtypes)

    def matches(row):
        return bool(wanted) and "creature" in row.types and (
            not wanted.isdisjoint(canonical_creature_types(row.subtypes))
            or any(keyword.casefold() == "changeling" for keyword in row.keywords)
        )

    rows, matches_refs = read_reveal_until_prefix(query, player=actor, stop_count=1, matches_row=matches)
    if not rows:
        raise SemanticChoiceError("The resolving player's library is empty")
    identities = tuple(LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref) for row in rows)
    refs = tuple(row.ref for row in rows)
    remainder = refs[:-1] if matches_refs else refs
    arrangement = LibrarySelectionArrangement(
        looked=identities, selected_refs=matches_refs, remainder_refs=remainder,
        remainder_destination="library_bottom", remainder_order="random",
    )
    reason = continuation.note or "Equipped creature shared-type reveal"
    return SemanticChoiceCompletion(intents=(
        RevealLibraryCardsIntent(actor, actor, actor, refs, reason, public=True),
        LibrarySelectionIntent(actor, actor, arrangement, reason, continuation.stack_ref,
                               looked_are_public=True, selected_are_public=True),
    ))


_GROUPED_SOURCE = "grouped_reveal_source"
_GROUPED_SELECTED = "grouped_reveal_selected"
_GROUPED_DONE = "grouped_reveal_complete"


def _grouped_source(host, item):
    from ..rules.reveal_until_library_selection_shapes import grouped_assimilation_program_dependencies
    from ..stack_resolution import require_live_resolution_item

    require_live_resolution_item(host, item)
    program = host.semantics.get(item.semantic_key)
    spell = host.state.cards.get(item.card_object_id)
    if (not host.state.stack or host.state.stack[-1] is not item or item.targets or item.modes
            or item.kind not in {"spell", "spell_copy"} or item.controller not in host.active_seats
            or item.context.get("currently_resolving") is not True or _GROUPED_DONE in item.context
            or spell is None or spell.zone != "stack" or spell.object_id != item.card_object_id
            or program is None or program.key != item.semantic_key or program.requires_arbiter
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Opponent reveals require the original live resolving spell or copy")
    if item.kind == "spell":
        if not spell.is_card_object or spell.oracle_id != program.oracle_id:
            raise ValueError("The resolving spell does not own the reveal program")
    elif spell.object_kind != "spell_copy":
        raise ValueError("The reveal copy requires its own stack object")
    required = grouped_assimilation_program_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise ValueError("The reveal program lost required library or entry dependencies")
    return {"stack_id": item.stack_id, "program": program.key, "version": program.version,
            "kind": item.kind, "object_id": spell.object_id, "incarnation": spell.logical_object_id}


def _suppliers(host, actor):
    from ..rules.influence import ChoiceKind, InfluenceChoice
    from ..rules.influence_snapshot import influence_snapshot
    from ..team import TeamLedger

    teams = TeamLedger.read(host.state)
    ring = influence_snapshot(host.state)
    affected = InfluenceChoice(actor, actor, ChoiceKind.PLAYER)
    order = tuple(host.apnap_order())
    if actor not in order or set(order) != set(host.active_seats) or len(order) != len(set(order)):
        raise ValueError("Invalid opposition order for a grouped reveal")
    return tuple(seat for seat in order if teams.are_opponents(actor, seat)
                 and seat != actor and affected.authorize(ring, seat))


def _scan_opponents(host, item, *, prefix_limits=None):
    from itertools import islice

    from ..reveal_until_library_selection_model import GroupedRevealPrefix, read_reveal_rows
    from ..rules.library_selection import LibrarySelectionObjectIdentity

    groups, endpoints = [], []
    for owner in _suppliers(host, item.controller):
        stream = _current_library_rows(host, owner, front_only=True)
        if prefix_limits is not None:
            stream = islice(stream, prefix_limits[owner])
        rows, hits = read_reveal_rows(
            stream, player=owner, stop_count=1,
            matches_row=lambda row: "creature" in row.types,
        )
        identities = tuple(LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref)
                           for row in rows)
        groups.append(GroupedRevealPrefix(owner, identities, bool(hits)))
        if hits:
            endpoints.append(rows[-1])
    return GroupedRevealReceipt(item.controller, item.ref, tuple(groups)), tuple(endpoints)


def _require_grouped_source(host, item, receipt):
    if (item is None or item.controller != receipt.actor or item.ref != receipt.stack_ref
            or GroupedRevealReceipt.from_dict(item.context.get(GROUPED_RECEIPT_FIELD)) != receipt
            or item.context.get(_GROUPED_SOURCE) != _grouped_source(host, item)):
        raise ValueError("The resolving source or its grouped reveal receipt changed")


def _current_reveal(host, item, receipt):
    _require_grouped_source(host, item, receipt)
    # A stale prefix must never cause a fresh scan into the hidden suffix.
    if _suppliers(host, item.controller) != tuple(group.owner for group in receipt.groups):
        raise ValueError("The original opponents changed")
    limits = {}
    for group in receipt.groups:
        library = host.state.players[group.owner].zones["library"]
        limits[group.owner] = count = len(group.rows)
        if len(library) < count or (not group.hit and len(library) != count):
            raise ValueError("The revealed prefix is no longer complete")
        for index, identity in enumerate(group.rows, 1):
            card = host.state.cards.get(identity.object_id)
            if (library[-index] != identity.object_id or card is None or card.ref != identity.ref
                    or card.logical_object_id != identity.logical_object_id
                    or not set(host.seats) <= set(card.revealed_to)):
                raise ValueError("The original public reveal changed")
    fresh, endpoints = _scan_opponents(host, item, prefix_limits=limits)
    if fresh != receipt:
        raise ValueError("The original stopping creatures changed")
    return endpoints


def prepare_grouped_assimilation(host, item, raw_effect, instruction_pointer):
    """Publish once, all at once, before offering any card. Resumption never enters here."""
    from ..semantic_runtime.intents import RevealLibraryCardsIntent

    if (type(instruction_pointer) is not int or instruction_pointer != 0
            or GROUPED_RECEIPT_FIELD in item.context or _GROUPED_SOURCE in item.context
            or _GROUPED_SELECTED in item.context):
        raise ValueError("A grouped reveal starts once at the first instruction")
    validate_grouped_assimilation_effect(raw_effect)
    source = _grouped_source(host, item)
    receipt, _ = _scan_opponents(host, item)
    item.context[_GROUPED_SOURCE] = source
    item.context[GROUPED_RECEIPT_FIELD] = receipt.to_dict()
    for group in receipt.groups:
        if group.rows:
            host.reveal_library_cards_intent(RevealLibraryCardsIntent(
                actor=group.owner, player=group.owner, viewer=group.owner,
                refs_top_first=tuple(row.ref for row in group.rows), reason=item.label,
                public=True, announce_public_prefix=True, retain_public_top_visibility=True,
            ))
    if not receipt.endpoints:
        finish_grouped_assimilation(host, receipt, None)
        return None
    return {**grouped_assimilation_effect(player=item.controller), GROUPED_RECEIPT_FIELD: receipt.to_dict()}


def _bound_grouped_receipt(effect, actor, stack_ref):
    if not isinstance(effect, Mapping) or GROUPED_RECEIPT_FIELD not in effect:
        raise ValueError("The grouped reveal has no sealed prefixes")
    validate_grouped_assimilation_effect(
        {key: value for key, value in effect.items() if key != GROUPED_RECEIPT_FIELD}, player=actor,
    )
    receipt = GroupedRevealReceipt.from_dict(effect[GROUPED_RECEIPT_FIELD])
    if receipt.actor != actor or receipt.stack_ref != stack_ref or not receipt.endpoints:
        raise ValueError("The reveal lost its original chooser, spell or endpoints")
    return receipt


def grouped_choice_query(host, item, actor, effect):
    """Expose only the public endpoints. Do not materialize any hidden library or hand."""
    from ..semantic_runtime.context import semantic_source_context
    from .context import ChoiceStackView, SnapshotSemanticChoiceQuery

    if item is None:
        raise SemanticChoiceError("A grouped choice requires a spell")
    try:
        receipt = _bound_grouped_receipt(effect, actor, item.ref)
        rows = _current_reveal(host, item, receipt)
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return SnapshotSemanticChoiceQuery(
        seat_order=tuple(host.seats), active_order=tuple(host.active_seats),
        apnap_order=tuple(host.apnap_order()), target_chooser=actor,
        resolution_source=semantic_source_context(item, host.state.cards),
        materialized_choice_candidates=tuple(row.ref for row in rows), object_rows=rows,
        stack_rows=(ChoiceStackView(item.ref, item.controller, item.label, item.semantic_key,
                                    (), (), kind=item.kind),),
    )


def _grouped_options(receipt, query, program):
    spell = query.stack_object(receipt.stack_ref)
    source = query.resolution_source
    if (spell is None or spell.controller != receipt.actor or spell.semantic_key != program
            or spell.kind not in {"spell", "spell_copy"} or spell.targets or spell.modes
            or receipt.actor not in query.active_seats or query.target_chooser != receipt.actor
            or source is None or source.stack_ref != receipt.stack_ref):
        raise ValueError("The original resolving controller no longer owns the selection")
    offered = []
    for group in receipt.groups:
        if not group.hit:
            continue
        endpoint = group.rows[-1]
        row = query.object(endpoint.ref, zones=("library",))
        if (row is None or row.owner != group.owner or row.token or "creature" not in row.types
                or row.logical_object_id != endpoint.logical_object_id or row.object_id != endpoint.object_id):
            raise ValueError("The public creature selection changed")
        offered.append({"id": row.ref, "name": row.printed_name})
    return offered


def _grouped_card_choice(receipt):
    from .model import ObjectChoice

    return ObjectChoice("card", tuple(row.ref for row in receipt.endpoints), ("library",))


def validate_grouped_selection(receipt, response):
    """Resolve only a receipt endpoint. An expanded action may echo its exact offer."""
    from ..replacement.immutable import immutable_fingerprint

    if (len(receipt.endpoints) < 2 or not isinstance(response, Mapping)
            or set(response) - {"action", "action_id", "card", "choice_schema"}
            or response.get("action", "choose") != "choose" or response.get("action_id", "choose") != "choose"):
        raise ValueError("Choose one creature from this resolving spell")
    if "choice_schema" in response:
        # expand_action_id copies catalog fields, but the caller can override them.
        schema = _grouped_card_choice(receipt).choice_schema()
        if immutable_fingerprint(response["choice_schema"]) != immutable_fingerprint(schema):
            raise ValueError("The revealed creature offer changed")
    return receipt.endpoint(response.get("card"))


def _prepare_grouped_choice(effect, context):
    from ..semantic_runtime.borg_return_intent import library_assimilation_intent

    receipt = _bound_grouped_receipt(effect, context.actor, context.stack_ref)
    offered = _grouped_options(receipt, context.query, context.semantic_program_id)
    if len(offered) == 1:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=library_assimilation_intent(receipt, offered[0]["id"]),
            reason="Assimilate the sole revealed creature.",
        )
    return requested_preparation(
        prompt="Choose one of the revealed creature cards to assimilate.",
        choice=_grouped_card_choice(receipt),
        public_context=FrozenMap({"operation": REVEAL_UNTIL_OPERATION, "stack": context.stack_ref, "objects": offered}),
        continuation_effect=FrozenMap(effect),
    )


def _complete_grouped_choice(handler, continuation, response, query):
    from ..semantic_runtime.borg_return_intent import library_assimilation_intent
    from .model import intent_completion

    frame = continuation.semantic_frame
    receipt = _bound_grouped_receipt(continuation.effect, frame.controller, continuation.stack_ref)
    if (continuation.handler_id != handler.handler_id or continuation.handler_version != handler.schema_version
            or frame.stack_object != receipt.stack_ref or frame.instruction_pointer != 0 or continuation.remaining):
        raise ValueError("Choose one creature from this resolving spell")
    _grouped_options(receipt, query, frame.semantic_program_id)
    chosen = validate_grouped_selection(receipt, response)
    return intent_completion(library_assimilation_intent(receipt, chosen.ref))


def validate_grouped_assimilation(host, receipt, selected_ref):
    """Check all public prefixes and the immutable selected occurrence before any replacement attempt."""
    from ..stack_resolution import live_resolution_item

    item = live_resolution_item(host, receipt.stack_ref)
    _current_reveal(host, item, receipt)
    chosen = receipt.endpoint(selected_ref)
    if item.context.setdefault(_GROUPED_SELECTED, selected_ref) != selected_ref:
        raise ValueError("The selected creature changed during entry")
    return host.state.cards[chosen.object_id]


def finish_grouped_assimilation(host, receipt, selected_ref):
    """Put the remaining public cards on the bottom of their own libraries, once per owner."""
    from ..rules.library_selection import commit_random_library_bottom_order
    from ..stack_resolution import live_resolution_item

    item = live_resolution_item(host, receipt.stack_ref)
    _require_grouped_source(host, item, receipt)
    if item.context.get(_GROUPED_SELECTED) != selected_ref:
        raise ValueError("The selected occurrence did not authorize this completion")
    if selected_ref is None:
        if receipt.endpoints:
            raise ValueError("Missing mandatory assimilation choice")
        _current_reveal(host, item, receipt)
    else:
        receipt.endpoint(selected_ref)
    pending = []
    suppressed = None
    # Validate every remaining incarnation before spending the first random draw.
    for group in receipt.groups:
        cards = []
        library = host.state.players[group.owner].zones["library"]
        for identity in group.rows:
            card = host.state.cards.get(identity.object_id)
            if identity.ref == selected_ref:
                # A prohibition can leave the selected occurrence in its original library.
                # It is still the chosen card, never one of "the other cards".
                if (card is not None and card.zone == "library" and card.logical_object_id == identity.logical_object_id
                        and card.ref == identity.ref and card.owner == group.owner):
                    suppressed = card
                continue
            if (card is None or card.zone != "library" or card.owner != group.owner
                    or card.ref != identity.ref or card.logical_object_id != identity.logical_object_id
                    or card.object_id not in library or not set(host.seats) <= set(card.revealed_to)):
                raise ValueError("A revealed remainder left its original library or changed identity")
            cards.append(card)
        if cards:
            pending.append((group.owner, tuple(cards)))
    if suppressed is not None:
        suppressed.revealed_to = []
    for owner, cards in pending:
        commit_random_library_bottom_order(host, owner, item.ref, cards, looked_are_public=True)
        for card in cards:
            card.revealed_to = []
    del item.context[GROUPED_RECEIPT_FIELD]
    item.context.pop(_GROUPED_SELECTED, None)
    del item.context[_GROUPED_SOURCE]
    item.context[_GROUPED_DONE] = True


@dataclass(frozen=True,slots=True)
class RevealUntilLibrarySelectionHandler:
    operation: str = REVEAL_UNTIL_OPERATION
    handler_id: str = 'choice.library.reveal-until-selection.v1'
    schema_version: int = 1
    rule_references: tuple[str,...] = ('401.4','608.2c','609.3','701.20a','701.20b','701.20d')
    capability_dependencies: tuple[str,...] = (REVEAL_UNTIL_CAPABILITY,'library.select.fixed_controller')
    continuation_fields: tuple[str,...] = ('schema_version','player','stop_count','predicate_groups',
        'selection','selected_destination','entry_tapped','remainder_destination','remainder_order',
        'grouped_assimilation', GROUPED_RECEIPT_FIELD)
    private_data: tuple[str,...] = ('library prefix before the owned public reveal',)
    projected_fields: tuple[str,...] = ("stack", "operation", "objects", "legal_actions")
    mutation_path: tuple[str,...] = ('fixed_library_selection','RevealLibraryCardsIntent','LibrarySelectionIntent',
                                   'library_assimilation_intent', 'commit_random_library_bottom_order')
    replay_fixture: str = 'reveal-until-library-selection'
    test_modules: tuple[str,...] = ('tests.test_reveal_until_library_selection',)

    def prepare(self,effect,context):
        if (effect.get('player')!=context.actor or context.stack_controller!=context.actor
                or context.actor not in context.query.active_seats):
            raise SemanticChoiceError('Reveal-until requires the resolving live controller')
        if uses_grouped_assimilation(effect):
            try:
                return _prepare_grouped_choice(effect, context)
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        from ..rules.equipped_death_reveal import uses_instruction
        if uses_instruction(effect):
            try:
                return _prepare_equipped_death_reveal(effect, context)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if effect.get("schema_version") == CHOSEN_NAME_REVEAL_VERSION:
            from .chosen_name_reveal import prepare_chosen_name_reveal

            return prepare_chosen_name_reveal(effect, context)
        try:fixed, revealed = reveal_until_partition(effect,context.query)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
        if revealed is not None and effect['schema_version'] == REVEAL_UNTIL_REFLEXIVE_VERSION:
            return _prepare_reflexive_partition(effect, context, fixed, revealed)
        all_revealed = fixed is not None and effect['selection']=='all_revealed'
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=_all_revealed_hand_intents(fixed,context) if all_revealed else (),
            reason='The stopping prefix determines the owned library partition.',
            prepend_effects=(FrozenMap(fixed),) if fixed is not None and not all_revealed else (),
        )

    def complete(self,continuation,response,query):
        if continuation is not None and uses_grouped_assimilation(continuation.effect):
            try:
                return _complete_grouped_choice(self, continuation, response, query)
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        from ..rules.equipped_death_reveal import uses_instruction
        if continuation is not None and uses_instruction(continuation.effect):
            try:
                return _complete_equipped_death_reveal(continuation, response, query)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if continuation is not None and continuation.effect.get("schema_version") == CHOSEN_NAME_REVEAL_VERSION:
            from .chosen_name_reveal import complete_chosen_name

            return complete_chosen_name(continuation, response, query)
        raise SemanticChoiceError('The reveal-until prefix is not a player-selected count')


@dataclass(frozen=True, slots=True)
class RevealedSuspension:
    """No player choice. Retain only the ordered physical identities actually inspected."""

    actor: str
    stack_ref: str
    revealed: tuple
    matched: bool

    @property
    def stopping_card(self):
        return self.revealed[-1] if self.matched else None

    @property
    def remainder(self):
        return self.revealed[:-1] if self.matched else self.revealed


def _current_library_rows(host, actor, *, front_only=False):
    from ..characteristic_evaluation_host import read_library_choice_facts
    from ..object_query import object_query_result
    from ..public_quantity_reductions import public_mana_value

    for oid in reversed(host.state.players[actor].zones["library"]):
        card = host.state.cards.get(oid)
        if (card is None or card.object_id != oid or card.owner != actor
                or card.zone != "library" or card.object_kind != "card"):
            raise ValueError("The original library card is no longer available")
        view = card
        if front_only:
            from ..card_program_faces import prospective_face_view
            from ..carddb_characteristics import library_reveal_printed_identity

            record = host.card_record(card)
            if record is None:
                raise ValueError("A grouped reveal requires the original printed identity")
            name, _ = library_reveal_printed_identity(record)
            if record.faces and record.layout in {"modal_dfc", "transform", "battle"}:
                view = prospective_face_view(record, card, name)
        facts = read_library_choice_facts(host, view, ("type_line",) if front_only else ("type_line", "mana_value"))
        if not facts.get("type_line"):
            raise ValueError("A library reveal requires off-stack types")
        if not front_only:
            public_mana_value(facts)
        yield card.ref, object_query_result(
            card, facts, type_parts=host._type_parts(facts["type_line"]),
            known_to_actor=False, attached_to_ref=None,
        )


def prepare_revealed_suspension(host, item):
    from ..reveal_until_library_selection_model import read_reveal_rows
    from ..rules.library_selection import LibrarySelectionObjectIdentity

    actor = item.controller
    rows, hits = read_reveal_rows(
        _current_library_rows(host, actor), player=actor, stop_count=1,
        matches_row=lambda row: "land" not in row.types and row.mana_value >= 3,
    )
    identities = tuple(LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref)
                       for row in rows)
    return RevealedSuspension(actor, item.ref, identities, bool(hits))
