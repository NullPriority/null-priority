"""Counted creature reveals after a controlled exile batch."""
from dataclasses import dataclass
from ..native_rules import native
native_reveal_until_count = native.native_reveal_until_count
from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation, select_affected_permanents
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query
from ..errors import GameRuleError
from ..semantic_runtime.intents import RevealLibraryCardsIntent

FIELD = 'exile_count_reveal_v1'
TEMPLATE = 'controlled-exile-delayed-creature-reveal-v1'
TEXT = ('Exile all creatures you control. At the beginning of the next end step, reveal cards from the top '
        'of your library until you reveal that many creature cards, put all creature cards revealed this way '
        'onto the battlefield, then shuffle the rest of the revealed cards into your library.')
DEPS = ('permanent.exile.effect', 'trigger.placement.apnap', 'library.select.reveal_until_controller',
        'library.shuffle.fixed_controller', 'zone.change.destination_replacement', 'zone.single_owner_move.fixed_destination')
EFFECT = {'op':'delayed_trigger', FIELD:'schedule'}
LABEL = 'Reveal creatures for the exiled creatures'
CONTROLLED = AffectedPermanentSetSpec(ObjectQuerySpec(zones=('battlefield',), types_all=('creature',)),
                                      controller_relation=PermanentControllerRelation.ACTOR)
CREATURE = ObjectQuerySpec(zones=('library',), types_any=('creature',))


IMMEDIATE_FIELD = "controlled_exile_creature_reveal"
IMMEDIATE_TEMPLATE = "controlled-exile-immediate-creature-reveal-v1"
IMMEDIATE_TEXT = (
    "Exile all creatures you control, then reveal cards from the top of your library until you reveal "
    "that many creature cards. Put all creature cards revealed this way onto the battlefield, "
    "then shuffle the rest of the revealed cards into your library."
)
IMMEDIATE_CAPABILITY = "spell.polymorph.exile_all_creatures_reveal_same_count_shuffle"
IMMEDIATE_DEPS = (IMMEDIATE_CAPABILITY, *DEPS, "library.select.battlefield_controller",
                  "zone.composition.departure_order")
IMMEDIATE_EFFECT = {"op": "exile_all", IMMEDIATE_FIELD: 1}
ENTRY = "enter_counted_creature_prefix"
_RECEIPT = "controlled_exile_creature_prefix"


def immediate_payload_dependencies(value):
    if type(value.get(IMMEDIATE_FIELD)) is not int or dict(value) != IMMEDIATE_EFFECT:
        raise ValueError("The immediate creature reveal accepts no supplied count, controller or targets")
    return IMMEDIATE_DEPS


def _entry_owner():
    from ..semantic_choices.composition_order import CompositionOrderHandler
    from ..semantic_choices.defaults import default_semantic_choice_registry

    registry = default_semantic_choice_registry()
    order = registry.handler_for_operation("composition_departure_order")
    if (type(order) is not CompositionOrderHandler or type(order.schema_version) is not int
            or order != CompositionOrderHandler()):
        raise ValueError("The physical component ordering handler is unavailable")
    handler = registry.handler_for_operation(ENTRY)
    if (type(handler) is not CountedCreatureEntry or type(handler.schema_version) is not int
            or handler != CountedCreatureEntry()):
        raise ValueError("The counted creature entry handler is unavailable")


def immediate_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    from .spell_closure_common import is_unconditional_direct_spell_program

    provenance = program.provenance
    if (provenance.get("template_id") != IMMEDIATE_TEMPLATE
            and IMMEDIATE_CAPABILITY not in program.capability_dependencies
            and not any(e.get("op") == ENTRY for e in program.effects)
            and not contains_nested_key(program.effects, IMMEDIATE_FIELD)
            and not contains_nested_key(program.handlers, IMMEDIATE_FIELD)):
        return ()
    face = provenance.get("face_id")
    if (provenance.get("template_id") != IMMEDIATE_TEMPLATE or "components" in provenance
            or not isinstance(face, str) or not face or face != face.strip()
            or not isinstance(program.ability_id, str) or program.ability_id.split(":") != ["spell", face]
            or program.key != f"{program.oracle_id}:{program.ability_id}"
            or not is_unconditional_direct_spell_program(program)
            or program.destination != "graveyard" or program.target_schema is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or tuple(program.coverage) != ("generated_oracle_ir", "spell_resolution")):
        raise ValueError("The complete immediate creature reveal must be a single source-bound spell")
    dependencies = immediate_payload_dependencies(program.effects[0])
    _entry_owner()
    return dependencies


def closed(program):
    if program.provenance.get("template_id") == IMMEDIATE_TEMPLATE:
        try:
            return set(immediate_program_dependencies(program)) == set(program.capability_dependencies)
        except (KeyError, TypeError, ValueError):
            return False
    return (tuple(program.effects) == (EFFECT,) and program.provenance.get('template_id') == TEMPLATE
            and (program.event, program.active_zone) == ('resolve','stack')
            and program.target_schema is None and program.cost_schema is None
            and program.event_condition is None and program.trigger_limit is None
            and set(DEPS) <= set(program.capability_dependencies))


def _controlled_creatures(host, actor):
    return select_affected_permanents(
        host.affected_permanent_object_rows(actor), CONTROLLED, actor=actor,
        active_seats=host.affected_permanent_active_seats(), apnap_order=host.affected_permanent_apnap_order(),
    )


def _exile_controlled(host, actor, reason, selections=(), *, ordered=False):
    rows = _controlled_creatures(host, actor)
    if not rows:
        if selections:
            raise GameRuleError("An empty exile cannot consume replacement answers")
        return ()
    identities = {row.object_id: row.logical_object_id for row in rows}
    if ordered and any(host.state.cards[oid].permanent_composition is not None for oid in identities):
        from ..composition_departure_commit import commit_prepared_composition_departures
        from ..composition_ordering import prepare_ordered_exile_batch
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(host)
        batch = prepare_ordered_exile_batch(
            owner, tuple(identities), actor=actor, reason=reason, replacement_selections=selections,
        )
        commit_prepared_composition_departures(owner, batch)
        # CR 713.8e and 731.3. Count committed permanent departures, not card arrivals.
        return tuple((subject.card_state["object_id"], identities[subject.card_state["object_id"]])
                     for subject in batch.request.subjects if subject.destination == "exile")
    moved = host._move_cards_simultaneously(
        [(oid, "exile") for oid in identities], reason=reason, log=True, replacement_selections=selections,
    )
    # A token can be exiled before it ceases to exist. Count the actual
    # departures, never the announced size or objects moved by another event.
    return tuple((card.object_id, identities[card.object_id]) for card in moved
                 if card.zone == "exile" and card.object_id in identities)


def _partition(rows, count):
    if not count:
        return (), ()
    hits, rest = native_reveal_until_count([object_matches_query(row, CREATURE) for row in rows], count)
    return rows[:len(hits) + len(rest)], tuple(rows[i] for i in hits)


def _reveal(host, actor, reason, count, effect):
    from ..semantic_choices.cast_x_reveal_creatures import _snapshot

    if not count:
        return (), ()
    prefix, selected = _partition(_snapshot(host._semantic_choice_query(actor, effect=effect), actor), count)
    if prefix:
        host.reveal_library_cards_intent(RevealLibraryCardsIntent(
            actor, actor, actor, tuple(row.ref for row in prefix), reason,
            public=True, announce_public_prefix=True,
        ))
    return prefix, selected


def apply(host, effect, actor, reason):
    """The historical delayed spell and its actual next-end-step instruction."""
    from ..trigger_processing import schedule_delayed_trigger

    payload = {k:v for k,v in effect.items() if k not in ('_runtime_source','reason')}
    if payload == EFFECT:
        count = len(_exile_controlled(host, actor, reason))
        result = {'op':'delayed_trigger', FIELD:'resolve', 'count':count}
        return schedule_delayed_trigger(host, controller=actor, label=LABEL, event_kind='step.begin',
            condition={'phase':'ending','step':'end_step'}, once=True,
            stack_template={'label':LABEL,'context':{'dynamic_effects':[result]}}).ref
    count = payload.get('count')
    if type(count) is not int or count < 0 or payload != {'op':'delayed_trigger', FIELD:'resolve','count':count}:
        raise GameRuleError('Invalid delayed exile count')
    _, matches = _reveal(host, actor, reason, count, effect)
    if matches:
        changes = [(row.object_id, 'battlefield') for row in matches]
        controllers = {oid:actor for oid,_ in changes}
        host._move_cards_simultaneously(changes,reason=reason,log=True,
            destination_controllers=controllers,putting_players=controllers)
    host.shuffle_library(actor,reason=reason,actor=actor)


def _identity(row):
    return row.object_id, row.logical_object_id, row.ref


def _require_immediate_spell(host, item, program):
    if (not host.state.stack or host.state.stack[-1] is not item or item.kind not in ("spell", "spell_copy")
            or item.context.get("currently_resolving") is not True or item.targets or item.modes
            or item.controller not in host.active_seats or program is None
            or not host.semantic_program_is_current_trusted(program)
            or program.provenance.get("template_id") != IMMEDIATE_TEMPLATE or not closed(program)):
        raise ValueError("A counted reveal needs its own trusted, untargeted resolving spell")


def validate_exile_order(host, item, program, effect, instruction_pointer, request):
    """Only the uncommitted first instruction can request a physical exile order."""
    from ..composition_order_model import ORDERED_EXILE_REQUEST_VERSION

    try:
        _require_immediate_spell(host, item, program)
        raw = dict(effect)
        selections = raw.pop("_replacement_selections", ())
        immediate_payload_dependencies(raw)
        if (request.schema_version != ORDERED_EXILE_REQUEST_VERSION
                or type(instruction_pointer) is not int or instruction_pointer != 0
                or item.context.get(_RECEIPT) is not None or item.semantic_key != program.key
                or item.controller != request.actor or item.label != request.reason
                or not isinstance(selections, (list, tuple))
                or request.batch_request.apnap_order != tuple(host.apnap_order())):
            raise ValueError("The pending exile no longer matches its resolving spell")
        group = tuple(s.card_state["object_id"] for s in request.batch_request.subjects)
        if group != tuple(r.object_id for r in _controlled_creatures(host, item.controller)):
            raise ValueError("The pending controlled creature set changed")
        request.validate_current(host.state)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Invalid physical order for the counted creature exile") from exc


def resume_exile_order(host, item, effect, *, instruction_pointer):
    """Complete the selected departure once, then resume only its committed result."""
    from ..replacement.immutable import FrozenMap
    from ..semantic_choices.revealed_entry_choices import ENTRY_INPUTS, revealed_entry_inputs
    from .committed_quantity_followups import CommittedQuantityFollowup

    result = prepare_immediate(host, item, effect, instruction_pointer=instruction_pointer)
    if result["op"] == ENTRY:
        # The follow-up crosses preparation again. Supply only canonical empty entry inputs,
        # never the physical order, which applied exclusively to exile.
        result = {**result, ENTRY_INPUTS: revealed_entry_inputs(result, result["matches"])}
    return CommittedQuantityFollowup((FrozenMap(result),))


def prepare_immediate(host, item, raw_effect, *, instruction_pointer):
    """Commit the exile once. Only the public prefix can bind the entry continuation."""
    from ..library_order_model import fixed_shuffle_effect
    from ..replacement.immutable import FrozenMap
    from ..semantic_choices.revealed_entry_choices import ENTRY_INPUTS

    _require_immediate_spell(host, item, host.semantics.get(item.semantic_key))
    actor = item.controller
    saved = item.context.get(_RECEIPT)
    if raw_effect.get("op") == ENTRY:
        if (saved is None or ENTRY_INPUTS not in raw_effect
                or FrozenMap({k: v for k, v in raw_effect.items() if k != ENTRY_INPUTS}) != FrozenMap(saved)):
            raise ValueError("The counted entry no longer belongs to the committed reveal")
        return dict(raw_effect)
    data = dict(raw_effect)
    selections = data.pop("_replacement_selections", ())
    if saved is not None or instruction_pointer != 0 or not isinstance(selections, (list, tuple)):
        raise ValueError("A counted reveal must start with one fresh exile instruction")
    immediate_payload_dependencies(data)
    exiled = _exile_controlled(host, actor, item.label, selections, ordered=True)
    prefix, matches = _reveal(host, actor, item.label, len(exiled), data)
    if not matches:
        return fixed_shuffle_effect(actor)
    receipt = {
        "op": ENTRY, "player": actor, "stack_ref": item.ref, "program": item.semantic_key,
        "exiled": [list(pair) for pair in exiled],
        "revealed": [list(_identity(row)) for row in prefix],
        "matches": [row.ref for row in matches],
    }
    item.context[_RECEIPT] = receipt
    return dict(receipt)


def _entry_refs(effect, query, actor, stack, program, *, pending):
    from ..semantic_choices.cast_x_reveal_creatures import _snapshot
    from ..semantic_choices.model import SemanticChoiceError
    from ..semantic_choices.revealed_entry_choices import ENTRY_INPUTS, PENDING_ENTRY_CHOICE

    allowed = {"op", "player", "stack_ref", "program", "exiled", "revealed", "matches"}
    if (set(effect) - {ENTRY_INPUTS, PENDING_ENTRY_CHOICE} != allowed or effect["op"] != ENTRY
            or effect["player"] != actor or actor not in query.active_seats or effect["stack_ref"] != stack
            or effect["program"] != program or not program
            or (PENDING_ENTRY_CHOICE in effect) != pending):
        raise SemanticChoiceError("The counted entry lost its original actor or spell")
    exiled = effect["exiled"]
    if (not isinstance(exiled, (tuple, list)) or not exiled
            or any(not isinstance(row, (tuple, list)) or len(row) != 2
                   or any(type(v) is not str or not v for v in row) for row in exiled)
            or len({row[0] for row in exiled}) != len(exiled)):
        raise SemanticChoiceError("Invalid committed exile identities")
    prefix, matches = _partition(_snapshot(query, actor), len(exiled))
    selected = tuple(row.ref for row in matches)
    if (not selected or tuple(tuple(row) for row in effect["revealed"]) != tuple(map(_identity, prefix))
            or tuple(effect["matches"]) != selected):
        raise SemanticChoiceError("The original revealed creature set changed")
    return selected


@dataclass(frozen=True, slots=True)
class CountedCreatureEntry:
    """Mandatory entry. The chooser can only resolve an actual entry instruction."""
    operation: str = ENTRY
    handler_id: str = "choice.library.counted-creature-entry.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "608.2h", "613.7m", "614.12", "701.20a", "701.24")
    capability_dependencies: tuple[str, ...] = IMMEDIATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "player", "stack_ref", "program", "exiled", "revealed", "matches",
        "revealed_entry_inputs", "revealed_pending_entry_choice",
    )
    private_data: tuple[str, ...] = ("entry ordering response",)
    projected_fields: tuple[str, ...] = ("prompt", "stack", "operation", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("RevealedBattlefieldMoveIntent", "ShuffleLibraryIntent")
    replay_fixture: str = "counted-creature-entry"
    test_modules: tuple[str, ...] = ("tests.test_exile_count_reveal",)

    def prepare(self, effect, context):
        from ..library_order_model import fixed_shuffle_effect
        from ..replacement.immutable import FrozenMap
        from ..semantic_choices.model import automatic_preparation
        from ..semantic_choices.revealed_entry_choices import shared_revealed_library_entry_intent

        selected = _entry_refs(effect, context.query, context.stack_controller, context.stack_ref,
                               context.semantic_program_id, pending=False)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=shared_revealed_library_entry_intent(effect, context.stack_controller, selected, context.stack_label),
            reason="Put the complete revealed creature set onto the battlefield together.",
            prepend_effects=(FrozenMap(fixed_shuffle_effect(context.stack_controller)),),
        )

    def complete(self, continuation, response, query):
        from ..semantic_choices.revealed_entry_choices import complete_revealed_entry_choice

        frame = continuation.semantic_frame
        selected = _entry_refs(continuation.effect, query, frame.controller, continuation.stack_ref,
                               frame.semantic_program_id, pending=True)
        return complete_revealed_entry_choice(continuation, response, query, selected)
