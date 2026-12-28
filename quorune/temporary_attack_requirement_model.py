"""Closed resolved attack-if-able rule on one battlefield incarnation."""
from collections.abc import Mapping
from dataclasses import dataclass
from .continuous_effect_values import ContinuousObjectIdentity
from .declaration_fragments import DeclarationRequirementTemplate

TEMPORARY_ATTACK_REQUIREMENT_KIND = 'attack_each_combat_this_turn'
TEMPORARY_ATTACK_REQUIREMENT_CAPABILITY = 'combat.requirement.resolved_attack_this_turn'
CREATED_TOKEN_COMBAT_ATTACK_FIELD = "created_token_attack_this_combat"
CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY = "token.creation.fixed_attack_this_combat"
CREATED_TOKEN_COMBAT_ATTACK_TEMPLATE = "created-token-haste-and-attack-this-combat-v1"
CREATED_TOKEN_COMBAT_ATTACK_ONLY_VERSION = 2


def normalize_combat_attack_requirements(values):
    if not isinstance(values, (tuple, list)):
        raise ValueError("Combat attack requirements must be an array")
    identities = tuple(value if isinstance(value, ContinuousObjectIdentity)
                       else ContinuousObjectIdentity.from_dict(value) for value in values)
    if any(value.logical_object_id.rpartition("@")[0] != value.object_id for value in identities):
        raise ValueError("Combat attack requirements need each original physical incarnation")
    if len({value.object_id for value in identities}) != len(identities):
        raise ValueError("Combat attack requirements need distinct physical objects")
    return identities


@dataclass(frozen=True, slots=True)
class TemporaryAttackRequirementSpec:
    schema_version: int = 1
    kind: str = TEMPORARY_ATTACK_REQUIREMENT_KIND

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, 4} or self.kind != TEMPORARY_ATTACK_REQUIREMENT_KIND:
            raise ValueError('Resolved attack requirements have one exact version and kind')

    def to_dict(self): return {'schema_version': self.schema_version, 'kind': self.kind}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'kind'}:
            raise ValueError('Resolved attack requirement fields are closed')
        return cls(**value)

    def target_schema(self):
        if self.schema_version == 3:
            return None
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
        if self.schema_version in {2, 4}:
            schema["controller_relation"] = "opponent"
        return schema

    def to_requirement(self, *, defender=None):
        if self.schema_version == 4:
            return DeclarationRequirementTemplate(
                "resolved-attack-specific-player-this-turn-v1", "attack", "attack_specific_player",
                schema_version=3, defender=defender,
            )
        return DeclarationRequirementTemplate('intrinsic-attack-each-combat-if-able-v1', 'attack', 'attack_each_combat')
