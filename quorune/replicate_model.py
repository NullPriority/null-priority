from __future__ import annotations

"""One fixed-mana Replicate instance and its correlated paid count."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from .repeated_mana_costs import FixedRepeatedManaCostSpec, validate_repeated_mana_payment
from .util import stable_json


REPLICATE_CAPABILITY = 'casting.additional_cost.replicate_fixed_mana'
AURA_REPLICATE_CAPABILITY = 'casting.additional_cost.replicate_fixed_mana_aura'
REPLICATE_HANDLER = 'casting.replicate.fixed-mana.v1'
REPLICATE_FIELD = 'replicate_paid'
REPLICATE_COUNT_FIELD = 'replicate_count'
REPLICATE_SEMANTIC_KEY = 'builtin:replicate'
ARTIFACT_REPLICATE_CAPABILITY = 'continuous.ability.grant_artifact_spells_replicate_2u'
ARTIFACT_REPLICATE_TEMPLATE = 'artifact-spells-granted-replicate-v1'
ARTIFACT_REPLICATE_HANDLER = 'casting.replicate.artifact-grant.v1'


@dataclass(frozen=True, slots=True)
class FixedManaReplicateSpec(FixedRepeatedManaCostSpec):
    """An Aura copy requires both the repeated payment and permanent-copy authority."""

    aura_spell: bool = False

    def __post_init__(self):
        FixedRepeatedManaCostSpec.__post_init__(self)
        if type(self.aura_spell) is not bool:
            raise ValueError("Replicate spell scope must be a boolean")

    @property
    def required_capabilities(self):
        if self.aura_spell:
            return (REPLICATE_CAPABILITY, AURA_REPLICATE_CAPABILITY, "trigger.placement.apnap")
        return (REPLICATE_CAPABILITY,)

    def to_dict(self):
        result = FixedRepeatedManaCostSpec.to_dict(self)
        if self.aura_spell:
            result["aura_spell"] = True
        return result

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("Expected a fixed Replicate cost")
        raw = dict(value)
        aura = "aura_spell" in raw
        if aura and raw.pop("aura_spell") is not True:
            raise ValueError("Invalid Aura Replicate scope")
        base = FixedRepeatedManaCostSpec.from_dict(raw)
        return cls(base.instance_id, base.requirements, base.schema_version, aura_spell=aura)


@dataclass(frozen=True, slots=True)
class ArtifactReplicateGrant:
    """A battlefield declaration. Each granting incarnation owns a separate payment."""

    def instance(self, source, key: str) -> FixedManaReplicateSpec:
        identity = stable_json([source.object_id, source.logical_object_id, key])
        return FixedManaReplicateSpec(
            'artifact_' + sha256(identity.encode()).hexdigest(),
            {'GENERIC': 2, 'U': 1, 'W': 0, 'B': 0, 'R': 0, 'G': 0, 'C': 0},
        )

    def to_dict(self):
        return {'scope': 'artifact_spells_you_cast', 'cost': '{2}{U}'}


def validate_replicate_fact(value):
    return validate_repeated_mana_payment(value)
