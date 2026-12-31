"""Compose fixed damage with a controller share or a rule for the same targets."""
from dataclasses import dataclass
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate

from ..fixed_dual_damage_model import FixedTargetControllerDamageSpec,FIXED_DUAL_DAMAGE_FIELD,FIXED_DUAL_DAMAGE_MECHANIC
from .damage_templates import FixedDamageEffectTemplate,fixed_damage_effect_template,source_pronoun_damage_effect_template


@dataclass(frozen=True,slots=True)
class FixedDualDamageTemplate:
    target: FixedDamageEffectTemplate | None
    spec: FixedTargetControllerDamageSpec

    def compiled(self):
        if self.spec.damaged_creature_controller:
            return ('damage-fixed-damaged-creature-controller-v1',({'op':'damage_fixed_set','source':'$source',
                'amount':self.spec.total,FIXED_DUAL_DAMAGE_FIELD:self.spec.to_dict()},),
                None,('cr-120-damage',FIXED_DUAL_DAMAGE_MECHANIC))
        return ('damage-fixed-target-controller-v1',({'op':'damage_fixed_set','source':'$source',
            'amount':self.spec.total,FIXED_DUAL_DAMAGE_FIELD:self.spec.to_dict()},),
            self.target.target_schema,(*self.target.mechanics,FIXED_DUAL_DAMAGE_MECHANIC))


@dataclass(frozen=True, slots=True)
class FixedDamageBlockTemplate:
    damage: CompiledEffectTemplate

    def compiled(self):
        from ..fixed_damage_role_model import fixed_damage_role_spec
        from ..rules.fixed_damage_roles import DAMAGE_BLOCK_TEMPLATE
        from .direct_target import DirectPermanentTargetSpec
        from .temporary_declaration_templates import GroupTemporaryDeclarationRestrictionTemplate

        _, effects, schema, mechanics = self.damage
        spec = fixed_damage_role_spec(effects[0])
        restriction = GroupTemporaryDeclarationRestrictionTemplate(
            "cant_block", target_spec=DirectPermanentTargetSpec(types_any=("creature",)),
            minimum_targets=0, maximum_targets=spec.maximums[0],
        )
        _, rules, _, rule_mechanics = restriction.compiled()
        return DAMAGE_BLOCK_TEMPLATE, (*effects, *rules), schema, tuple(dict.fromkeys((*mechanics, *rule_mechanics)))


def fixed_dual_damage_template(text,*,card_name,source_is_permanent):
    normalized = " ".join(text.strip().split())
    if source_is_permanent is False and normalized.casefold().endswith("block this turn."):
        from .fixed_damage_roles import fixed_damage_role_template

        pair = re.fullmatch(
            r"(.+? deals 1 damage to each of up to (?:two|three) target creatures\.) "
            r"Those creatures can['’]t block this turn\.", normalized, re.I,
        )
        if pair is not None:
            damage = fixed_damage_role_template(pair[1], card_name=card_name, source_is_permanent=False)
            return FixedDamageBlockTemplate(damage) if damage is not None else None
    match = re.fullmatch(r'(?P<target>.+? deals [1-9][0-9]* damage to .+?) and '
        r'(?P<controller>[1-9][0-9]*) damage to (?P<recipient>you|its controller|that creature[\'’]s controller)\.',
        normalized,re.I)
    if match is None:return None
    if source_is_permanent is True and match['recipient'].casefold() == 'you':
        event_match = re.fullmatch(
            r'(?:this (?:creature|permanent)|it) deals (?P<amount>[1-9][0-9]*) '
            r'damage to that creature[\'’]s controller',
            match['target'],re.I)
        if event_match is not None:
            return FixedDualDamageTemplate(None,FixedTargetControllerDamageSpec(
                int(event_match['amount']),int(match['controller']),damaged_creature_controller=True))
    targeted = fixed_damage_effect_template(match['target']+'.',card_name=card_name)
    if targeted is None and source_is_permanent is True:
        targeted = source_pronoun_damage_effect_template(match['target']+'.')
    if (not isinstance(targeted,FixedDamageEffectTemplate) or targeted.target_schema is None
            or targeted.effects[0].get('op')!='damage' or targeted.effects[0].get('target')!='$target.0'):
        return None
    if match["recipient"].casefold() == "its controller" and (
        source_is_permanent is not False or targeted.source_kind not in {"named", "spell"}
        or not match["target"].casefold().endswith(" damage to target creature")
    ):
        return None
    target_controller = match['recipient'].casefold() != 'you'
    if target_controller and tuple(targeted.target_schema.get('types_any') or ()) != ('creature',):
        return None
    return FixedDualDamageTemplate(targeted,FixedTargetControllerDamageSpec(
        targeted.amount,int(match['controller']),target_controller=target_controller))
