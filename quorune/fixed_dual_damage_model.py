"""Closed fixed damage to one target and the resolving controller."""
from collections.abc import Mapping
from dataclasses import dataclass

FIXED_DUAL_DAMAGE_FIELD = 'fixed_target_controller_damage'
FIXED_DUAL_DAMAGE_MECHANIC = 'fixed-target-controller-damage'
FIXED_DUAL_DAMAGE_CAPABILITY = 'damage.batch.fixed_target_and_controller'


@dataclass(frozen=True,slots=True)
class FixedTargetControllerDamageSpec:
    target_amount: int
    controller_amount: int
    target_controller: bool = False
    damaged_creature_controller: bool = False

    def __post_init__(self):
        if any(type(value) is not int or value<=0 for value in (self.target_amount,self.controller_amount)):
            raise ValueError('Fixed target/controller damage requires two positive integer amounts')
        if type(self.target_controller) is not bool:
            raise ValueError('Fixed target/controller damage recipient flag must be a boolean')
        if type(self.damaged_creature_controller) is not bool:
            raise ValueError('Fixed damaged-creature-controller flag must be a boolean')
        if self.target_controller and self.damaged_creature_controller:
            raise ValueError('Fixed target/controller damage recipient modes are mutually exclusive')

    @property
    def total(self):return self.target_amount+self.controller_amount

    def to_dict(self):
        if self.damaged_creature_controller:
            from .damage_recipient_model import DAMAGE_PERMANENT_OBJECT
            return {'schema_version':3,'target_amount':self.target_amount,'controller_amount':self.controller_amount,
                    'recipient':'damaged_creature_controller','damaged_object':DAMAGE_PERMANENT_OBJECT}
        if self.target_controller:
            return {'schema_version':2,'target_amount':self.target_amount,'controller_amount':self.controller_amount,
                    'recipient':'target_controller'}
        return {'schema_version':1,'target_amount':self.target_amount,'controller_amount':self.controller_amount}

    @classmethod
    def from_dict(cls,value,*,bound=False):
        if not isinstance(value,Mapping) or type(value.get('schema_version')) is not int:
            raise ValueError('Fixed target/controller damage has a closed versioned descriptor')
        version = value['schema_version']
        if version == 1:
            fields = {'schema_version','target_amount','controller_amount'}|({'recipients'} if bound else set())
            if set(value)!=fields:
                raise ValueError('Fixed target/controller damage has a closed version-one descriptor')
            return cls(value['target_amount'],value['controller_amount'])
        if version == 2:
            fields = {'schema_version','target_amount','controller_amount','recipient'}|({'recipients'} if bound else set())
            if set(value)!=fields or value['recipient']!='target_controller':
                raise ValueError('Fixed target/controller damage has a closed version-two descriptor')
            return cls(value['target_amount'],value['controller_amount'],target_controller=True)
        if version == 3:
            from .damage_recipient_model import DAMAGE_PERMANENT_OBJECT
            fields = ({'schema_version','target_amount','controller_amount','recipient','damaged_object'}
                      |({'recipients'} if bound else set()))
            if (set(value)!=fields or value['recipient']!='damaged_creature_controller'
                    or value['damaged_object']!=DAMAGE_PERMANENT_OBJECT):
                raise ValueError('Fixed target/controller damage has a closed version-three descriptor')
            return cls(value['target_amount'],value['controller_amount'],damaged_creature_controller=True)
        raise ValueError('Fixed target/controller damage has a closed versioned descriptor')
