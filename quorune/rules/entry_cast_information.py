from __future__ import annotations

"""Read a real stack spell's cast receipt from canonical current-turn history.

This query does not assert that a later entry is the spell resolving. The
resolution/zone owner must establish that relationship before attaching it.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Mapping
from dataclasses import dataclass, replace
from ..spell_mana_counts import SpellManaSpentCounts

from ..source_entry_cast_information import (CastSpellReceipt,EntryCastInformation,
    SOURCE_ENTRY_CAST_CONDITION,SOURCE_ENTRY_CAST_INFORMATION_FIELD, PAID_WHITE_ENTRY_TARGET_CAPABILITY,
    SOURCE_ENTRY_ESCAPE_SACRIFICE_CAPABILITY)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..model import StackItem
from ..turn_history import current_turn_history_events


@dataclass(frozen=True, slots=True)
class _ResolvingEntry:
    host: object
    object_id: str
    stack_identity: str
    receipt: CastSpellReceipt | None
    payment: SpellManaSpentCounts | None

    def __post_init__(self):
        if self.receipt is not None and self.receipt.stack_logical_object_id != self.stack_identity:
            raise ValueError("The resolving entry changed its original stack incarnation")
        if self.payment is not None and (self.payment.object_id != self.object_id
                                         or self.payment.logical_object_id != self.stack_identity):
            raise ValueError("The resolving entry changed its original payment incarnation")

    def matches(self, host, card, departure):
        if self.host is not host or self.object_id != card.object_id or departure.origin != "stack":
            return False
        if self.stack_identity != departure.logical_object_id:
            raise ValueError("The resolving entry changed its original stack incarnation")
        return True


_RESOLVING_ENTRY: ContextVar[_ResolvingEntry | None] = ContextVar(
    'resolving_entry_cast_information', default=None,
)


def source_entry_cast_reader_present(host):
    registry=getattr(host,'semantics',None)
    programs=getattr(registry,'programs_for_event',None)
    if not callable(programs):
        return False
    from .entry_and_death_characteristics import NONHAND_ENTRY_PUMP_CAPABILITY
    from .nonhand_cast_entry_haste import CAPABILITY as ENTRY_HASTE_CAPABILITY
    from .unpaid_creature_entry import graveyard_copy_reader_present
    from .noncast_entry_illusion_copy import CAPABILITY as NONCAST_COPY_CAPABILITY
    from ..source_entry_cast_information import PAID_COLOR_SACRIFICE_MECHANIC

    noncast_copy = any(NONCAST_COPY_CAPABILITY in program.capability_dependencies
                       and host.semantic_program_is_current_trusted(program) for program in programs("creature.enter"))
    return noncast_copy or graveyard_copy_reader_present(host) or any(
        (isinstance(getattr(program,'event_condition',None),Mapping) and program.event_condition.get('field')==SOURCE_ENTRY_CAST_CONDITION
         or "trigger.entry.energy_nonland_cast" in program.capability_dependencies
         or PAID_COLOR_SACRIFICE_MECHANIC in getattr(program, "coverage", ()))
        and host.semantic_program_is_current_trusted(program)
        for program in programs('permanent.enter.self')
    ) or any(
        {NONHAND_ENTRY_PUMP_CAPABILITY, ENTRY_HASTE_CAPABILITY}.intersection(program.capability_dependencies)
        and host.semantic_program_is_current_trusted(program)
        for program in programs('permanent.enter')
    )


def escape_entry_reader_present(host):
    programs = getattr(getattr(host, "semantics", None), "programs_for_event", None)
    return callable(programs) and any(
        SOURCE_ENTRY_ESCAPE_SACRIFICE_CAPABILITY in program.capability_dependencies
        and host.semantic_program_is_current_trusted(program)
        for program in programs("permanent.enter.self")
    )


def _entry_reads_escape(host, card):
    if not escape_entry_reader_present(host):
        return False
    from ..trigger_discovery import _event_programs_for_source

    _, _, programs = _event_programs_for_source(
        host, card, "permanent.enter", source_zones=None, source_characteristics=None,
    )
    return any(program.event == "permanent.enter.self"
               and SOURCE_ENTRY_ESCAPE_SACRIFICE_CAPABILITY in program.capability_dependencies
               and host.semantic_program_is_current_trusted(program) for program, _ in programs)


def _uses_payment_information(program):
    from ..source_entry_cast_information import PAID_COLOR_CONDITION_MECHANIC, PAID_COLOR_SACRIFICE_MECHANIC

    return (PAID_WHITE_ENTRY_TARGET_CAPABILITY in program.capability_dependencies
            or PAID_COLOR_CONDITION_MECHANIC in getattr(program, "coverage", ())
            or PAID_COLOR_SACRIFICE_MECHANIC in getattr(program, "coverage", ()))


def _program_reads_white_entry(host, program):
    return (program.event == "permanent.enter.self" and not program.provenance.get("granted_only")
            and _uses_payment_information(program)
            and host.semantic_program_is_current_trusted(program))


def _white_entry_reader_present(host):
    programs = getattr(getattr(host, "semantics", None), "programs_for_event", None)
    return callable(programs) and any(_uses_payment_information(program)
                                      for program in programs("permanent.enter.self"))


def _entry_reads_white_payment(host, card):
    if not _white_entry_reader_present(host):
        return False
    from ..trigger_discovery import _event_programs_for_source

    _, _, programs = _event_programs_for_source(
        host, card, "permanent.enter", source_zones=None, source_characteristics=None,
    )
    return any(_program_reads_white_entry(host, program) for program, _ in programs)


def resolving_spell_payment(card, item):
    """Validate original cast units before either replacement or trigger reads."""

    payment = getattr(item, "mana_spent_counts", None)
    if payment is None or card.zone != "stack":
        return None
    if (not isinstance(payment, SpellManaSpentCounts) or item.kind != "spell"
            or item.card_object_id != card.object_id):
        raise ValueError("Payment requires the original resolving spell")
    total = payment.total_for(card)
    if "mana_spent_total" in item.context:
        declared = item.context["mana_spent_total"]
        if type(declared) is not int or declared != total:
            raise ValueError("Mana total disagrees with original resolving payment")
    return payment


@contextmanager
def resolving_entry_cast_information(host, item):
    from .unpaid_creature_entry import reader_present as unpaid_entry_reader_present

    unpaid_reader = unpaid_entry_reader_present(host)
    cast_reader = source_entry_cast_reader_present(host) or unpaid_reader
    escape_reader = escape_entry_reader_present(host)
    payment_reader = _white_entry_reader_present(host) or unpaid_reader
    if not cast_reader and not escape_reader and not payment_reader:
        yield
        return
    card = host.state.cards.get(item.card_object_id or "")
    receipt = payment = current = None
    # A spell can move itself before generic resolution finishes.
    if card is not None and card.zone == "stack" and item.kind == "spell":
        live = _current_stack_spell(host, card)
        if live is not item:
            raise ValueError("Entry information requires the original resolving stack item")
        if cast_reader or escape_reader:
            receipt = _spell_receipt(host, card, live, include_escape=escape_reader)
        if payment_reader:
            payment = resolving_spell_payment(card, item)
        current = _ResolvingEntry(host, card.object_id, card.logical_object_id, receipt, payment)
    token = _RESOLVING_ENTRY.set(current)
    try:
        yield
    finally:
        _RESOLVING_ENTRY.reset(token)


def direct_token_entry_cast_context(host, card):
    if not source_entry_cast_reader_present(host) and not _entry_reads_escape(host, card):
        return {}
    if card.zone != "battlefield" or not card.is_token:
        raise ValueError("Direct token entry cast context requires the committed token")
    source = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    return {SOURCE_ENTRY_CAST_INFORMATION_FIELD: EntryCastInformation(source, None).to_dict()}


def information_for_committed_entry(host, card, departure):
    if card.zone != "battlefield":
        return None
    from .unpaid_creature_entry import reader_present as unpaid_entry_reader_present

    unpaid_reader = unpaid_entry_reader_present(host)
    cast_reader = source_entry_cast_reader_present(host) or unpaid_reader
    escape_reader = _entry_reads_escape(host, card)
    payment_reader = _entry_reads_white_payment(host, card) or unpaid_reader
    if not cast_reader and not escape_reader and not payment_reader:
        return None
    current = _RESOLVING_ENTRY.get()
    receipt = payment = None
    if current is not None and current.matches(host, card, departure):
        if cast_reader or escape_reader:
            receipt = current.receipt
            if receipt is not None and receipt.escaped and not escape_reader:
                receipt = replace(receipt, schema_version=1, escaped=False)
        if payment_reader:
            payment = current.payment
    source = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    return EntryCastInformation(source, receipt, 2 if payment_reader else 1, payment).to_dict()


def source_entry_cast_value(host,context,*,controller,source,origin=None,any_caster=False,spent_color=None,
                            paid_treasure=False,minimum_other_creatures=None,graveyard_subtype_minimum=None):
    info=EntryCastInformation.from_dict(context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD))
    if controller not in host.state.players or info.cast is not None and (
            info.cast.caster not in host.state.players or info.cast.origin_owner not in host.state.players):
        raise ValueError('Source-entry cast information names an unknown player')
    if any_caster:
        if info.source != source or origin is not None:
            raise ValueError("An any-caster entry requires its exact original cast receipt")
        if paid_treasure:
            if info.cast is None:
                return False
            from ..turn_history import permanent_entry_treasure_mana_spent

            return permanent_entry_treasure_mana_spent(host.state, source.logical_object_id) is not None
        if spent_color is not None:
            return info.was_paid_with(spent_color, source=source)
        return info.cast is not None
    if not info.was_cast_by(controller,source=source,origin=origin):
        return False
    if graveyard_subtype_minimum is not None:
        wanted = frozenset(graveyard_subtype_minimum["subtypes"])
        matched = 0
        for obj_id in host.state.players[controller].zones["graveyard"]:
            card = host.state.cards.get(obj_id)
            if card is None:
                continue
            _, subtypes, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
            if wanted.intersection(subtypes):
                matched += 1
        if matched < graveyard_subtype_minimum["minimum"]:
            return False
    if minimum_other_creatures is None:
        return True
    from ..object_query import query_objects
    from .qualified_destruction import OTHER_CREATURES_SET

    rows = query_objects(host.affected_permanent_object_rows(controller), OTHER_CREATURES_SET.query)
    return sum(row.logical_object_id != source.logical_object_id for row in rows) >= minimum_other_creatures


def nonhand_entrant_was_cast_by(host, context, *, controller):
    if context.get("from") != "stack":
        return False
    information = EntryCastInformation.from_dict(context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD))
    if information.source.logical_object_id != context.get("card_object_identity"):
        raise ValueError("A nonhand cast trigger requires the committed entering incarnation")
    if controller not in host.state.players:
        raise ValueError("A nonhand cast trigger requires the original active controller")
    cast = information.cast
    if cast is None:
        return False
    if cast.caster not in host.state.players or cast.origin_owner not in host.state.players:
        raise ValueError("An original cast entry names an unknown player")
    return cast.caster == controller and (cast.origin != "hand" or cast.origin_owner != controller)


def entry_condition_actual(host, field, condition, *, source, context):
    from ..errors import GameRuleError
    from ..source_entry_cast_information import validate_source_entry_cast_condition
    from .unpaid_creature_entry import CONDITION_FIELD, condition_actual
    from .noncast_entry_illusion_copy import CONDITION_FIELD as NONCAST_ENTRY_COPY, was_not_cast

    from .entry_and_death_characteristics import NONHAND_ENTRY_PUMP_CONDITION
    from .nonhand_cast_entry_haste import CONDITION as ENTRY_HASTE_CONDITION, condition_descriptor, entry_was_not_cast_from_own_hand

    try:
        if field == NONCAST_ENTRY_COPY:
            return was_not_cast(condition, context)
        if field == ENTRY_HASTE_CONDITION:
            if condition != condition_descriptor() or condition["value"] is not True:
                raise ValueError("Expected an original entrant's own-hand cast exclusion")
            return entry_was_not_cast_from_own_hand(host, context, controller=source.controller)
        if field == NONHAND_ENTRY_PUMP_CONDITION:
            if condition != {"field": NONHAND_ENTRY_PUMP_CONDITION, "op": "eq", "value": True}:
                raise ValueError("Expected the original nonhand cast entry predicate")
            return nonhand_entrant_was_cast_by(host, context, controller=source.controller)
        if field == CONDITION_FIELD:
            return condition_actual(condition, context, source)
        validate_source_entry_cast_condition(condition)
        return source_entry_cast_value(host, context, controller=source.controller,
            source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            spent_color=condition.get("spent_color"),
            paid_treasure=condition.get("paid_treasure") is True,
            minimum_other_creatures=condition.get("minimum_other_creatures"),
            graveyard_subtype_minimum=condition.get("graveyard_subtype_minimum"),
            origin=condition.get('origin'), any_caster=condition.get('caster')=='any')
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def stack_spell_used_escape(item: StackItem | None, *, card=None, strict_origin=False) -> bool:
    """Use one physical designation check for counters and cast receipts."""
    from ..cast_lifecycles import (
        FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
        FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
        FixedCastLifecycleKind,
        FixedCastLifecycleSpec,
    )

    if item is None or item.kind != "spell":
        return False
    raw = item.context.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    selected = FixedCastLifecycleSpec.from_dict(raw) if raw is not None else None
    escaped = selected is not None and selected.kind is FixedCastLifecycleKind.ESCAPE
    marker = getattr(card, "annotations", {}).get(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION)
    if marker is not None:
        original = FixedCastLifecycleSpec.from_dict(marker)
        if (escaped or original.kind is FixedCastLifecycleKind.ESCAPE) and original != selected:
            raise ValueError("Escape receipt disagrees with the original cast designation")
    if escaped and item.context.get("cast_origin") != "graveyard":
        if strict_origin:
            raise ValueError("An escaped cast receipt requires graveyard origin")
        return False
    return escaped


def capture_stack_cast_receipt(host,card,*,include_escape=False):
    if card.zone!='stack':return None
    item = _current_stack_spell(host, card)
    if item.kind == "spell_copy":
        return None
    return _spell_receipt(host, card, item, include_escape=include_escape)


def _current_stack_spell(host, card):
    items=tuple(item for item in host.state.stack
        if item.card_object_id==card.object_id and item.kind in {'spell','spell_copy'})
    if len(items)!=1:raise ValueError('Cast information requires one exact current stack spell')
    item=items[0]
    from ..stack_resolution import require_live_resolution_item
    from ..errors import StateInvariantError

    if host.state.cards.get(card.object_id) is not card:
        raise ValueError("Cast history requires the current physical stack card")
    try:
        require_live_resolution_item(host, item)
    except StateInvariantError as exc:
        raise ValueError("Cast history requires an unambiguous stack reference") from exc
    return item


def _spell_receipt(host, card, item, *, include_escape):
    records=tuple(event for event in current_turn_history_events(host.state.turn_history,
        turn_sequence=host.state.turn_sequence,kind='spell_cast')
        if event.object_incarnation==card.logical_object_id)
    if len(records)!=1:raise ValueError('The actual caster is unavailable or ambiguous in cast history')
    event=records[0];origin=item.context.get('cast_origin')
    if event.origin is not None and event.origin!=origin:
        raise ValueError('Cast history and stack origin disagree')
    if event.actor not in host.state.players or card.owner not in host.state.players:
        raise ValueError('A cast receipt cannot name an unknown player')
    escaped = bool(include_escape) and stack_spell_used_escape(item, card=card, strict_origin=True)
    return CastSpellReceipt(event.actor,origin,card.owner,item.ref,card.logical_object_id,
                            schema_version=2 if escaped else 1, escaped=escaped)


def entry_trigger_condition(host, field, condition, *, source, context):
    """Read public entry facts including paid alternative costs and variable kicker."""
    from .noncast_entry_illusion_copy import CONDITION_FIELD as NONCAST_ENTRY_COPY

    if field == NONCAST_ENTRY_COPY:
        return entry_condition_actual(host, field, condition, source=source, context=context)

    from .unpaid_creature_entry import GRAVEYARD_COPY_CONDITION, graveyard_copy_condition_actual
    from .nonhand_cast_entry_haste import CONDITION as ENTRY_HASTE_CONDITION

    if field == GRAVEYARD_COPY_CONDITION:
        return graveyard_copy_condition_actual(condition, context, source)
    if field == "other_creatures_on_battlefield_at_least":
        from .event_subscriptions import other_creatures_on_battlefield_at_least_holds

        return other_creatures_on_battlefield_at_least_holds(host, condition, context, controller=source.controller)
    if field == "first_x_cost_spell_this_turn":
        from .spell_cast_events import first_x_cost_spell_this_turn_holds

        return first_x_cost_spell_this_turn_holds(host, condition, context, source=source)
    from .etb_if_madness_paid_return_gy import (
        ENTRY_CONDITION_FIELD as MADNESS_ENTRY_CONDITION_FIELD,
        madness_entry_condition_holds,
    )
    if field == MADNESS_ENTRY_CONDITION_FIELD:
        return madness_entry_condition_holds(condition, context, source=source)
    from .variable_kicker_effects import (
        VARIABLE_KICKER_CONDITION_FIELD,
        variable_kicker_entry_condition_holds,
    )
    if field == VARIABLE_KICKER_CONDITION_FIELD:
        return variable_kicker_entry_condition_holds(condition, context, source=source)
    if field in {'unpaid_creature_entry_group_has_first_member', 'source_entry_cast_by_controller',
                 'entrant_cast_by_controller_from_nonhand', ENTRY_HASTE_CONDITION}:

        return entry_condition_actual(host, field, condition, source=source, context=context)
    return None
