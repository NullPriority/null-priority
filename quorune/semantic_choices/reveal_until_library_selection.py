from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..reveal_until_library_selection_model import (
    CHOSEN_NAME_REVEAL_VERSION, REVEAL_UNTIL_OPERATION, REVEAL_UNTIL_CAPABILITY,
    REVEAL_UNTIL_REFLEXIVE_VERSION, reveal_until_partition,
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


@dataclass(frozen=True,slots=True)
class RevealUntilLibrarySelectionHandler:
    operation: str = REVEAL_UNTIL_OPERATION
    handler_id: str = 'choice.library.reveal-until-selection.v1'
    schema_version: int = 1
    rule_references: tuple[str,...] = ('401.4','608.2c','609.3','701.20a','701.20b','701.20d')
    capability_dependencies: tuple[str,...] = (REVEAL_UNTIL_CAPABILITY,'library.select.fixed_controller')
    continuation_fields: tuple[str,...] = ('schema_version','player','stop_count','predicate_groups',
        'selection','selected_destination','entry_tapped','remainder_destination','remainder_order')
    private_data: tuple[str,...] = ('library prefix before the owned public reveal',)
    projected_fields: tuple[str,...] = ()
    mutation_path: tuple[str,...] = ('fixed_library_selection','RevealLibraryCardsIntent','LibrarySelectionIntent')
    replay_fixture: str = 'reveal-until-library-selection'
    test_modules: tuple[str,...] = ('tests.test_reveal_until_library_selection',)

    def prepare(self,effect,context):
        if (effect.get('player')!=context.actor or context.stack_controller!=context.actor
                or context.actor not in context.query.active_seats):
            raise SemanticChoiceError('Reveal-until requires the resolving live controller')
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


def _current_library_rows(host, actor):
    from ..characteristic_evaluation_host import read_library_choice_facts
    from ..object_query import object_query_result
    from ..public_quantity_reductions import public_mana_value

    for oid in reversed(host.state.players[actor].zones["library"]):
        card = host.state.cards.get(oid)
        if (card is None or card.object_id != oid or card.owner != actor
                or card.zone != "library" or card.object_kind != "card"):
            raise ValueError("The original library card is no longer available")
        facts = read_library_choice_facts(host, card, ("type_line", "mana_value"))
        if not facts.get("type_line"):
            raise ValueError("A library reveal requires off-stack types")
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
