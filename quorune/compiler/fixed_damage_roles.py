"""One simultaneous instruction with independently constrained damage roles."""
from copy import deepcopy
from . import regex_working_set as re

from ..fixed_damage_role_model import FixedDamageRoleSpec,FIXED_DAMAGE_ROLE_FIELD,FIXED_DAMAGE_ROLE_MECHANIC
from .damage_templates import FixedDamageEffectTemplate,fixed_damage_effect_template,source_pronoun_damage_effect_template


def _controlled_creature_roles(source, body, card_name):
    match = re.fullmatch(
        r"(?P<player>[1-9][0-9]*) damage to target player and "
        r"(?P<creatures>[1-9][0-9]*) damage to each creature that player controls", body, re.I,
    )
    if match is None:
        return None
    direct = fixed_damage_effect_template(
        f"{source} deals {match['player']} damage to target player.", card_name=card_name,
    )
    if (not isinstance(direct, FixedDamageEffectTemplate) or direct.target_schema is None
            or direct.source_kind not in {"named", "spell"}):
        return None
    from ..rules.controlled_creature_damage import split_effect

    effect = split_effect(direct.amount, int(match["creatures"]))
    return "damage-target-and-controlled-creatures-v2", (effect,), direct.target_schema, direct.mechanics


def fixed_damage_role_template(text,*,card_name,source_is_permanent):
    material=' '.join(text.strip().split())
    match=re.fullmatch(r'(?P<source>.+?) deals (?P<body>.+)\.',material,re.I)
    if match is None:return None
    if source_is_permanent is False:
        controlled = _controlled_creature_roles(match["source"], match["body"], card_name)
        if controlled is not None:
            return controlled
    parts=re.split(r',\s*(?:and\s+)?(?=[1-9][0-9]* damage to )|\s+and\s+(?=[1-9][0-9]* damage to )',match['body'],flags=re.I)
    # One occurrence of "target" requires distinct choices (CR 115.3).
    pair = re.fullmatch(
        r"(?P<amount>[1-9][0-9]*) damage to each of (?P<optional>one or )?two "
        r"(?P<kind>targets|target creatures)", match["body"], re.I,
    ) if source_is_permanent is False else None
    if pair:
        recipient = "any target" if pair["kind"].casefold() == "targets" else "target creature"
        parts = [f"{pair['amount']} damage to {recipient}"] * 2
    bounded = re.fullmatch(
        r"(?P<amount>[1-9][0-9]*) damage to each of up to (?P<count>two|three|four|five|six) "
        r"(?P<kind>targets|target creatures(?: and/or planeswalkers)?)", match["body"], re.I,
    )
    if bounded:
        from .fixed_numbers import fixed_number

        recipient = {"targets": "any target", "target creatures": "target creature",
                     "target creatures and/or planeswalkers": "target creature or planeswalker"}
        parts = [f"{bounded['amount']} damage to {recipient[bounded['kind'].casefold()]}"]
    elif not 2<=len(parts)<=4:return None
    groups=[];amounts=[];minimums=[];maximums=[];mechanics={FIXED_DAMAGE_ROLE_MECHANIC,'cr-120-damage','cr-115-targets'}
    for index,part in enumerate(parts):
        clause=re.fullmatch(r'(?P<amount>[1-9][0-9]*) damage to (?P<recipient>.+)',part,re.I)
        if clause is None:return None
        recipient=clause['recipient'];distinct=False;minimum=maximum=1
        if bounded:
            minimum, maximum = 0, fixed_number(bounded["count"].casefold())
        if pair and index:
            distinct = True
            minimum = 0 if pair["optional"] else 1
        if (recipient.casefold()=='a third target' and index!=2
                or recipient.casefold()=='a fourth target' and index!=3):return None
        optional=re.fullmatch(r'up to one (?P<other>other )?target (?P<body>.+)',recipient,re.I)
        if optional:
            if not index:return None
            recipient='target '+optional['body'];distinct=bool(optional['other']);minimum=0
        if re.fullmatch(r'each of up to two other targets',recipient,re.I):
            if not index:return None
            recipient='any target';distinct=True;minimum=0;maximum=2
        if recipient.casefold() in {'any other target','another target','a third target','a fourth target'}:
            if not index:return None
            recipient='any target';distinct=True
        elif 'other target' in recipient.casefold():return None
        source=f"{match['source']} deals {clause['amount']} damage to {recipient}."
        child=fixed_damage_effect_template(source,card_name=card_name)
        if child is None and source_is_permanent is True:child=source_pronoun_damage_effect_template(source)
        if (not isinstance(child,FixedDamageEffectTemplate) or child.target_schema is None
                or child.effects[0].get('op')!='damage' or child.effects[0].get('target')!='$target.0'):
            return None
        group=deepcopy(dict(child.target_schema))
        if group.get('count')!=1:return None
        if minimum==0:group.pop('count');group.update(min=minimum,max=maximum)
        group['id']='damage_role_'+str(index)
        if distinct:group['different_from_groups']=[g['id'] for g in groups]
        groups.append(group);amounts.append(child.amount);minimums.append(minimum);maximums.append(maximum);mechanics.update(child.mechanics)
    spec=FixedDamageRoleSpec(tuple(amounts),tuple(minimums),tuple(maximums))
    return ('fixed-target-role-damage-v1',({'op':'damage_fixed_set','source':'$source','amount':spec.total,
        FIXED_DAMAGE_ROLE_FIELD:spec.to_dict()},),{'groups':groups},tuple(sorted(mechanics)))
