"""Native rules and existing movement-model host seam for attached graveyard entries."""

from __future__ import annotations

from dataclasses import dataclass

from ..native_rules import native
GraveyardAttachedReturn = native.GraveyardAttachedReturn

from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent


FIELD = "graveyard_attachment_entry"
CAPABILITY = "zone.reanimate.attached_owned_graveyard_set"


@dataclass(frozen=True, slots=True, kw_only=True)
class GraveyardAttachedReturnIntent(MoveObjectsSimultaneouslyIntent):
    stack_ref: str
    recipient_ref: str | None

    def __post_init__(self):
        MoveObjectsSimultaneouslyIntent.__post_init__(self)
        GraveyardAttachedReturn.validate_intent(self)


def attached_graveyard_return_template(binding, body):
    return GraveyardAttachedReturn.compile(binding, body)


def attached_graveyard_return_node_capabilities(effects, target_schema, mechanics):
    return GraveyardAttachedReturn.node(effects, target_schema, mechanics)


def attached_graveyard_return_program_dependencies(program):
    return GraveyardAttachedReturn.runtime(program)


def bind_attached_graveyard_target_schema(host, schema, item, program):
    return GraveyardAttachedReturn.bind(host, schema, item, program)


def attached_graveyard_target_matches(host, binding, card, controller):
    return GraveyardAttachedReturn.candidate(host, binding, card, controller)


def prepare_graveyard_attached_batch(host, intent, cards):
    return GraveyardAttachedReturn.plan(host, intent, cards)


def commit_equipment_entry_attachments(host, snapshots, entry_targets, reason):
    GraveyardAttachedReturn.committed(host, snapshots, entry_targets, reason)


def attached_graveyard_return_compiler_node(**options):
    return GraveyardAttachedReturn.compiler_node(options)
