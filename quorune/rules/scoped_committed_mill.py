"""Native follow-up receipts dispatched by the existing committed Mill owner."""

from dataclasses import dataclass

from ..native_rules import native
ScopedCommittedMill = native.ScopedCommittedMill

from .milled_permanent_battlefield import MillOnePermanentToBattlefield


OWNED_LAND_CHOICE_FIELD = "owned_land_after_mill_choice"
SCOPED_COMMITTED_MILL_MECHANIC = "scoped-committed-controller-mill"
COMMITTED_MILL_PLAY_KIND = "play_committed_public_milled_cards_this_turn"
COMMITTED_MILL_PLAY_CAPABILITY = "zone.mill.play_committed_public_cards_this_turn"


@dataclass(frozen=True, slots=True)
class ScopedCommittedMillFollowup(MillOnePermanentToBattlefield):
    scope: str
    count: int
    stack_ref: str

    def effect(self):
        return ScopedCommittedMill.effect(self.scope, self.count)

    def from_committed_result(self, host, result):
        return ScopedCommittedMill.commit(host, self, result)


def scoped_committed_mill_effect(scope, count):
    return ScopedCommittedMill.effect(scope, count)


def uses_scoped_committed_mill(effect):
    return ScopedCommittedMill.marks(effect)


def scoped_committed_mill_template(binding, body):
    return ScopedCommittedMill.compile(binding, body)


def scoped_committed_mill_node_capabilities(effects, target_schema, mechanics):
    return ScopedCommittedMill.node(effects, target_schema, mechanics)


def scoped_committed_mill_program_dependencies(program):
    return ScopedCommittedMill.runtime(program)


def lower_scoped_committed_mill(effect, context):
    return ScopedCommittedMill.lower(effect, context)


def committed_milled_play_permission(state, seat, card):
    return ScopedCommittedMill.permission(state, seat, card)


def owned_land_mill_choice_refs(effect, *, actor):
    return ScopedCommittedMill.choose(effect, actor)


def bind_owned_land_mill_choice(host, item, effect, *, resuming_actor=None):
    ScopedCommittedMill.auth_choice(host, item, effect, resuming_actor)


def prepare_owned_land_mill_choice(effect, context):
    return ScopedCommittedMill.prepare_choice(effect, context)


def complete_owned_land_mill_choice(continuation, response, query):
    return ScopedCommittedMill.complete_choice(continuation, response, query)


def scoped_committed_mill_entry_template(body):
    return ScopedCommittedMill.compile_entry(body)
