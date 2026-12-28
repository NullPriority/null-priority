from __future__ import annotations

"""Exact attachment-set destruction grammar through the existing destroy_all."""

from dataclasses import dataclass
from ..attachment_destruction_model import AttachmentDestructionSetSpec, AttachedDestructionScope
from .direct_target import direct_permanent_target_spec

_TEXTS = {
    'destroy all creatures and all permanents attached to creatures.': AttachedDestructionScope.CREATURES_AND_ATTACHED,
    'destroy all auras and equipment attached to target creature.': AttachedDestructionScope.AURAS_EQUIPMENT_ON_CREATURE,
    'destroy all curses attached to you.': AttachedDestructionScope.CURSES_ON_ACTOR,
    'destroy all auras attached to target land.': AttachedDestructionScope.AURAS_ON_LAND,
    'destroy target creature with flying and all equipment attached to that creature.':
        AttachedDestructionScope.FLYING_CREATURE_AND_EQUIPMENT,
}

_TARGETS = {
    AttachedDestructionScope.AURAS_EQUIPMENT_ON_CREATURE: 'target creature',
    AttachedDestructionScope.EQUIPMENT_ON_CREATURE: 'target creature',
    AttachedDestructionScope.AURAS_ON_LAND: 'target land',
    AttachedDestructionScope.FLYING_CREATURE_AND_EQUIPMENT: 'target creature with flying',
}


@dataclass(frozen=True, slots=True)
class AttachedDestructionEffectTemplate:
    spec: AttachmentDestructionSetSpec

    def compiled(self):
        schema = None
        if self.spec.targeted:
            schema = direct_permanent_target_spec(_TARGETS[self.spec.scope]).to_target_schema()
        return ('destroy-attached-set-'+self.spec.scope.value+'-v1',
                ({'op':'destroy_all','source':'$source','set':self.spec.to_dict()},),
                schema, ('destroy','destroy-fixed-set','attached-destruction-set',
                         *(('cr-115-targets',) if schema is not None else ())))


def attached_destruction_set_template(text):
    scope = _TEXTS.get(' '.join(text.casefold().split()))
    if scope is None:
        return None
    spec = AttachmentDestructionSetSpec(scope, '$target.0' if scope in _TARGETS else None)
    return AttachedDestructionEffectTemplate(spec)
