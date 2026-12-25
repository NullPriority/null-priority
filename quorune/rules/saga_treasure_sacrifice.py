"""A Treasure-first Saga chapter and its sacrifice-cost follow-up."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..native_rules import native
native_treasure_saga_result = native.native_treasure_saga_result
native_has_four_controlled_treasures = native.native_has_four_controlled_treasures
c10_treasure_saga_dragon = native.c10_treasure_saga_dragon
c10_treasure_saga_effects = native.c10_treasure_saga_effects
c10_treasure_saga_template = native.c10_treasure_saga_template
c10_treasure_saga_node_dependencies = native.c10_treasure_saga_node_dependencies
c10_treasure_saga_carrier_valid = native.c10_treasure_saga_carrier_valid
c10_shrine_reveal_program_required = native.c10_shrine_reveal_program_required
c10_treasure_saga_bind = native.c10_treasure_saga_bind
c10_treasure_saga_enough = native.c10_treasure_saga_enough
c10_saga_intent_init = native.c10_saga_intent_init
c10_saga_intent_identity = native.c10_saga_intent_identity
c10_saga_intent_decode = native.c10_saga_intent_decode
c10_saga_execute_source = native.c10_saga_execute_source
c10_saga_execute_card = native.c10_saga_execute_card
c10_saga_committed_result = native.c10_saga_committed_result
from ..errors import GameRuleError
from ..fixed_token_production import treasure_token_effect
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap,freeze_value
from .committed_quantity_followups import CommittedQuantityFollowup

CAPABILITY='saga.result.treasure_threshold_sacrifice_dragon'
MECHANIC='saga-treasure-threshold-sacrifice-dragon'
OPERATION='saga_treasure_threshold_sacrifice'
DEPENDENCIES=(CAPABILITY,'counter.producer.saga_lore','trigger.placement.apnap',
    'token.creation.fixed_definition','zone.change.destination_replacement','permanent.sacrifice.fixed_source',
    'zone.self_move.activated',*FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES['Flying'])


def dragon():return c10_treasure_saga_dragon()
def effects():return c10_treasure_saga_effects(treasure_token_effect,OPERATION)
def template(text):
    return c10_treasure_saga_template(text,native_treasure_saga_result,effects,MECHANIC)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    return c10_treasure_saga_node_dependencies(effects,target_schema,mechanic_ids,MECHANIC,
        globals()['effects'],FrozenMap,DEPENDENCIES)


def runtime_dependencies(program):
    if not c10_shrine_reveal_program_required(program,CAPABILITY,OPERATION):return ()
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if not c10_treasure_saga_carrier_valid(program,required):
        raise ValueError('Treasure threshold reward needs its original complete Saga chapter')
    return required


def bind(host,item,raw):
    return c10_treasure_saga_bind(host,item,raw,OPERATION,DEPENDENCIES,effects,FrozenMap,runtime_dependencies)


def enough(host,actor):
    return c10_treasure_saga_enough(host,actor,native_has_four_controlled_treasures)


@dataclass(frozen=True,slots=True)
class SagaTreasureSacrificeIntent:
    actor:str
    stack_ref:str
    source_object_id:str
    source_identity:str
    replacement_selections:tuple=()
    def __post_init__(self):
        c10_saga_intent_init(self,freeze_value)
    def identity(self):return c10_saga_intent_identity(self)


def decode_intent(value):
    return c10_saga_intent_decode(value,Mapping,SagaTreasureSacrificeIntent)


def execute(host,intent):
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited
    from ..source_sacrifice_model import FixedSourceSacrificeIntent
    from ..semantic_runtime.source_sacrifice import apply_fixed_source_sacrifice
    c10_saga_execute_source(host,intent,runtime_dependencies,DEPENDENCIES,GameRuleError)
    card=c10_saga_execute_card(host,intent,enough,sacrifice_is_prohibited)
    if card is None:
        return CommittedQuantityFollowup(())
    attempt = apply_fixed_source_sacrifice(host, FixedSourceSacrificeIntent(
        intent.actor, intent.stack_ref, card.object_id, card.logical_object_id,
        card.ref, 'Saga chapter sacrifice', intent.replacement_selections,
    ))
    # CR 118.12 checks that the cost started. A replacement can modify its event.
    return c10_saga_committed_result(attempt,intent,dragon,FrozenMap,CommittedQuantityFollowup)
