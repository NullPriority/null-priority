"""Incarnation-bound committed death copies and their registered result adapters."""

from ..native_rules import native
LegendaryDeathCopy = native.LegendaryDeathCopy
LinkedDeathCopy = native.LinkedDeathCopy

from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals
from .destroyed_creature_copy import COMMITTED_DEATH_COPY_FIELD


CAPABILITY = "zone.exile.committed_death_linked_token"
EXILE = "exile_death_then_create_linked_copy"
RETURN = "return_linked_death_copy_card"
RETURN_LABEL = "When this token leaves the battlefield, return the exiled card to its owner's graveyard."
TOKEN_LINK = "death_copy_token_exile_link"
RETURN_CONTEXT = "death_copy_exile_return_receipts"
COMMITTED_VERSION = 2
DEATH_EVENT = "creature.dies"
LEAVE_EVENT = "permanent.leave.self"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.qualified_zone_change", "trigger.placement.apnap",
    "token.creation.fixed_copy", "zone.change.destination_replacement",
)
OPTIONAL_COPY_DEPENDENCIES = (*DEPENDENCIES, "effect.choice.optional_fixed")
SOURCE_DEATH_COPY_CAPABILITY = "token.creation.nontoken_source_death_artifact_copy"
SOURCE_DEATH_COPY_EVENT = "creature.dies.self"
SOURCE_DEATH_COPY_TEMPLATE = "nontoken-source-death-artifact-copy-v1"
SOURCE_DEATH_COPY_DEPENDENCIES = (
    SOURCE_DEATH_COPY_CAPABILITY, "token.creation.fixed_copy",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
OTHER_LEGENDARY_DEATH_COPY_CAPABILITY = "token.creation.other_controlled_legendary_death_copy"
OTHER_LEGENDARY_DEATH_COPY_TEMPLATE = "other-controlled-legendary-death-copiable-token-v1"

def source_death_copy_condition():
    return LinkedDeathCopy.condition(True)


def death_copy_condition():
    return LinkedDeathCopy.condition(False)


source_death_copy_effect = LinkedDeathCopy.source_death_copy_effect
source_death_copy_reference = LinkedDeathCopy.source_death_copy_reference
linked_death_copy_effect = LinkedDeathCopy.linked_death_copy_effect
linked_death_return_effect = LinkedDeathCopy.linked_death_return_effect
linked_death_token_copy_program_dependencies = LinkedDeathCopy.linked_death_token_copy_program_dependencies
supports_linked_death_token_copy_operation = LinkedDeathCopy.supports
is_closed_linked_death_copy_program = LinkedDeathCopy.is_closed


def _observes_sacrifice_copy(host):
    from .ashling_the_limitless import CAPABILITY_TRIGGER
    from .event_subscriptions import event_has_capability_subscriber

    return event_has_capability_subscriber(host, "permanent.sacrificed", CAPABILITY_TRIGGER)


def death_copy_dispatch_facts(host, departure, destination, *, transition_kind=None):
    from ..zone_trigger_events import ZoneTransitionKind

    if (
        transition_kind is ZoneTransitionKind.SACRIFICE
        and departure.copy_snapshot is not None
        and _observes_sacrifice_copy(host)
    ):
        return {"origin_copy_snapshot": departure.copy_snapshot}
    return LinkedDeathCopy.dispatch_facts(host, departure, destination)


commit_linked_death_copy = LinkedDeathCopy.commit
is_linked_death_copy_commit = LinkedDeathCopy.is_commit
linked_death_token_creation_controller = LinkedDeathCopy.token_creator
record_created_death_token_links = LinkedDeathCopy.record
linked_death_token_leave_context = LinkedDeathCopy.leave_context
return_linked_death_token_cards = LinkedDeathCopy.return_cards
retains_death_copy_snapshot = LegendaryDeathCopy.can_retain


def retains_death_copy_candidate(host, card, prior):
    from ..zone_trigger_events import type_parts

    if LegendaryDeathCopy.retain_candidate(host, card, prior):
        return True
    if card.zone != "battlefield" or card.is_token:
        return False
    _, subtypes, _ = type_parts(str(prior.get("type_line") or ""))
    return "elemental" in subtypes and _observes_sacrifice_copy(host)


other_legendary_death_copy_condition = LegendaryDeathCopy.condition
other_legendary_death_copy_effect = LegendaryDeathCopy.effect
other_legendary_death_copy_scope = LegendaryDeathCopy.scope
other_legendary_death_copy_reference = LegendaryDeathCopy.reference


def source_death_copy_program_dependencies(program):
    return (LegendaryDeathCopy.dependencies(program)
            or LinkedDeathCopy.source_death_copy_program_dependencies(program))
