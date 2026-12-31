from __future__ import annotations

"""Complete fixed resolution-payment clauses over existing typed result leaves."""

from copy import deepcopy
from dataclasses import replace
import hashlib
from . import regex_working_set as re
from typing import Any, Callable, Mapping

from ..native_rules import native
FixedPaymentShapes = native.FixedPaymentShapes

from ..fixed_effect_payment import (
    FIXED_EFFECT_PAYMENT_MECHANIC, MANDATORY_ARTIFACT_SACRIFICE_PAYMENT_VERSION, MANDATORY_DISCARD_PAYMENT_VERSION,
    mandatory_artifact_sacrifice_predicate, mandatory_artifact_sacrifice_result_parts,
    RETURN_PAYMENT_KIND, RETURN_PAYMENT_VERSION, FixedEffectPaymentSpec, creature_or_vehicle_sacrifice_predicate,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.blight_model import BLIGHT_PAYMENT_VERSION, blight_creature_predicate
from ..util import mana_cost_to_vector, stable_json
from .blight_templates import fixed_blight_effect_template
from .controlled_return_templates import controlled_return_scope
from .optional_payment_templates import OPTIONAL_MANA_PAYMENT_OPERATION
from .spell_additional_cost_templates import (
    fixed_sacrifice_additional_cost_template, fixed_zone_change_additional_cost_template,
)


_PAYMENT = re.compile(r"You may (?P<cost>.+?)\. If you do, (?P<body>.+)", re.I)
_DECLINED_PAYMENT = re.compile(r"You may (?P<cost>.+?)\. If you don['’]t, (?P<body>.+)", re.I)
_MANDATORY_DISCARD = re.compile(r"Discard (?:a|one) card\. If you do, (?P<body>[^.\n]+\.?)", re.I)
_MANDATORY_ARTIFACT = re.compile(
    r"Sacrifice an artifact\. If you do, (?P<body>put two \+1/\+1 counters on this creature\.)", re.I,
)
_OPEN = re.compile(r"\b(?:if|unless|may|when|where|random|repeat|this way|that much|equal to|for each)\b", re.I)
Compiled = tuple[str | None, tuple[Mapping[str, Any], ...], Mapping[str, Any] | None, tuple[str, ...]]


def is_optional_resolution_payment(text: str) -> bool:
    """Keep cost/if-paid clauses whole before optional-result interpretation."""
    return _PAYMENT.fullmatch(text.strip()) is not None or _DECLINED_PAYMENT.fullmatch(text.strip()) is not None


def fixed_effect_payment_spec(text: str, *, allow_source_sacrifice: bool = False,
                              allow_hybrid_mana: bool = False) -> FixedEffectPaymentSpec | None:
    value=text.strip()
    blight = fixed_blight_effect_template(value)
    if blight is not None:
        return FixedEffectPaymentSpec("blight", schema_version=BLIGHT_PAYMENT_VERSION,
            amount=blight[1][0]["amount"], predicate=blight_creature_predicate("$controller"))
    if allow_source_sacrifice and re.fullmatch(r'sacrifice this (?:artifact|aura|battle|creature|enchantment|equipment|land|permanent|planeswalker|token|vehicle)',value,re.I):
        return FixedEffectPaymentSpec('source_sacrifice',schema_version=7,source_ref='$source.zone_object')
    compound=re.fullmatch(r'pay (?P<mana>(?:\{(?:[0-9]+|[WUBRGC])\})+) and discard a card',value,re.I)
    if compound is not None:
        requirements,complex_symbols=mana_cost_to_vector(compound['mana'])
        if complex_symbols or not any(requirements.values()):return None
        return FixedEffectPaymentSpec('mana_discard',schema_version=5,requirements=FrozenMap(requirements),
            predicate=ObjectQuerySpec(zones=('hand',),owner='$controller'))
    exile = _owned_graveyard_exile_payment(value)
    if exile is not None:return exile
    tap = _fixed_untapped_permanent_payment(value)
    if tap is not None:return tap
    counter = _fixed_source_counter_payment(value)
    if counter is not None:return counter
    energy=re.fullmatch(r'pay (?P<symbols>(?:\{E\})+)',value,re.I)
    if energy is not None:return FixedEffectPaymentSpec('energy',amount=len(energy['symbols'])//3)
    mana=re.fullmatch(r"pay (?P<cost>(?:\{(?:[0-9]+|[WUBRGC])\})+)",value,re.I)
    if mana is not None:
        requirements,symbols=mana_cost_to_vector(mana['cost'])
        if symbols or not any(requirements.values()):return None
        return FixedEffectPaymentSpec('mana',requirements=FrozenMap(requirements))
    if allow_hybrid_mana:
        hybrid = re.fullmatch(r"pay (?P<cost>(?:\{(?:[0-9]+|[WUBRGC]|(?:[WUBRG]|2)/[WUBRG])\})+)", value, re.I)
        if hybrid is not None:
            from ..rules.hybrid_resolution_payment import HYBRID_RESOLUTION_PAYMENT_KIND, HYBRID_RESOLUTION_PAYMENT_VERSION

            requirements, symbols = mana_cost_to_vector(hybrid["cost"])
            try:
                return FixedEffectPaymentSpec(HYBRID_RESOLUTION_PAYMENT_KIND, requirements=FrozenMap(requirements),
                    hybrid_symbols=tuple(symbols), schema_version=HYBRID_RESOLUTION_PAYMENT_VERSION)
            except ValueError:
                return None
    life=re.fullmatch(r"pay (?P<amount>[1-9][0-9]*) life",value,re.I)
    if life is not None:return FixedEffectPaymentSpec('life',amount=int(life['amount']))
    clause='As an additional cost to cast this spell, '+value+'.'
    if value.casefold().startswith('discard '):
        if value.casefold()=='discard two cards':
            return FixedEffectPaymentSpec('discard',amount=2,predicate=ObjectQuerySpec(zones=('hand',),owner='$controller',known_to_actor=True))
        parsed=fixed_zone_change_additional_cost_template(clause)
        if parsed is None or parsed.operation!='discard_one':return None
        return FixedEffectPaymentSpec('discard',predicate=replace(parsed.predicate,owner='$controller'))
    if value.casefold() == "sacrifice a non-demon creature":
        return FixedEffectPaymentSpec("sacrifice", predicate=ObjectQuerySpec(
            zones=("battlefield",), controller="$controller", types_all=("creature",),
            excluded_subtypes=("demon",)))
    if value.casefold() == "sacrifice a creature or vehicle":
        return FixedEffectPaymentSpec("sacrifice", predicate=creature_or_vehicle_sacrifice_predicate("$controller"))
    if value.casefold().startswith('sacrifice '):
        another = re.fullmatch(r'sacrifice another (?P<subject>.+)', value, re.I)
        if another:
            subject = another['subject']
            article = 'an' if subject[0].casefold() in 'aeiou' else 'a'
            clause = f'As an additional cost to cast this spell, sacrifice {article} {subject}.'
        parsed=fixed_sacrifice_additional_cost_template(clause)
        count=1
        if parsed is not None:predicate=ObjectQuerySpec.from_dict(parsed.descriptor['predicate'])
        else:
            zone_cost=fixed_zone_change_additional_cost_template(clause,allow_counted=not another)
            if zone_cost is None or zone_cost.operation!='sacrifice_one':return None
            predicate=zone_cost.predicate
            count=zone_cost.count
        return FixedEffectPaymentSpec('sacrifice',amount=count,schema_version=6 if another else 2,
            predicate=replace(predicate,controller='$controller',exclude_ref='$source.zone_object' if another else None))
    return None


def _fixed_source_counter_payment(value):
    from ..abilities import _source_counter_removal_cost
    from ..rules.source_references import source_self_permanent_type
    if source_self_permanent_type(value.rsplit(' from ',1)[-1]) is None:return None
    parsed=_source_counter_removal_cost(value,card_name='source')
    if parsed is None:return None
    return FixedEffectPaymentSpec('remove_source_counter',schema_version=4,amount=parsed.amount,
        counter_name=parsed.counter_name,source_ref='$source.zone_object')


def _fixed_untapped_permanent_payment(value):
    from .activated_tap_costs import fixed_tap_activation_cost_choice
    normalized=value.casefold()
    surface,nonhuman=re.subn(r'\bnon-human (?=creatures?\b)','',normalized,count=1)
    choice=fixed_tap_activation_cost_choice(surface)
    if choice is None:return None
    predicate=ObjectQuerySpec.from_dict(choice.predicate)
    if nonhuman and predicate.types_all!=('creature',):return None
    predicate=replace(predicate,controller='$controller',
        exclude_ref='$source.zone_object' if choice.another else None,
        excluded_subtypes=('human',) if nonhuman else ())
    try:return FixedEffectPaymentSpec('tap',amount=choice.count,predicate=predicate,schema_version=3)
    except (TypeError,ValueError):return None


def _owned_graveyard_exile_payment(value):
    match=re.fullmatch(r'exile (?P<count>a|an|one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) (?P<cards>.+?) from your graveyard',value,re.I)
    if match is None:return None
    from .fixed_numbers import fixed_number
    from .cast_cost_modifier_templates import fixed_spell_predicate
    amount=1 if match['count'].casefold() in {'a','an'} else fixed_number(match['count'])
    noun='card' if amount==1 else 'cards'
    cards=match['cards'].casefold()
    if cards==noun:predicate=ObjectQuerySpec()
    elif cards.endswith(' '+noun):predicate=fixed_spell_predicate(cards[:-len(noun)].strip()+' spells you cast')
    else:return None
    if predicate is None:return None
    try:
        return FixedEffectPaymentSpec('exile',amount=amount,schema_version=3,
            predicate=replace(predicate,zones=('graveyard',),owner='$controller',token=False,known_to_actor=True))
    except (TypeError,ValueError):return None


def fixed_effect_payment_template(
    text: str, *, compile_effect: Callable[[str], Compiled], source_is_permanent: bool | None = None,
) -> Compiled | None:
    from ..rules.mandatory_sacrifice_reanimation import mandatory_sacrifice_reanimation_template
    from ..rules.artifact_search_exchange import artifact_search_exchange_template

    if source_is_permanent is not True and (exchange := artifact_search_exchange_template(text)):
        return exchange
    if reanimation := mandatory_sacrifice_reanimation_template(text, source_is_permanent=source_is_permanent):
        return reanimation
    artifact = _MANDATORY_ARTIFACT.fullmatch(text.strip())
    match = artifact or _MANDATORY_DISCARD.fullmatch(text.strip())
    declined = False
    mandatory_token = re.fullmatch(
        r"Sacrifice a non-Demon creature\. If you do, (?P<body>create a 4/3 white and black Vampire Demon creature token with flying\.)",
        text.strip(), re.I)
    if mandatory_token is not None:
        match = mandatory_token
        cost = replace(fixed_effect_payment_spec("sacrifice a non-Demon creature"), schema_version=22)
    elif artifact is not None:
        if source_is_permanent is not True:
            return None
        cost = FixedEffectPaymentSpec(
            "sacrifice", schema_version=MANDATORY_ARTIFACT_SACRIFICE_PAYMENT_VERSION,
            predicate=mandatory_artifact_sacrifice_predicate("$controller"),
        )
    elif match is not None:
        cost = FixedEffectPaymentSpec(
            "discard", schema_version=MANDATORY_DISCARD_PAYMENT_VERSION,
            predicate=ObjectQuerySpec(zones=("hand",), owner="$controller", known_to_actor=True),
        )
    else:
        match = _PAYMENT.fullmatch(text.strip())
        if match is None:
            match = _DECLINED_PAYMENT.fullmatch(text.strip())
            if match is None:
                return None
            declined = True
        cost = fixed_effect_payment_spec(match["cost"], allow_source_sacrifice=True, allow_hybrid_mana=not declined)
        if (cost is None and not declined and source_is_permanent is True
                and re.fullmatch(r"remove (?:a|an) .+? counter from it", match["cost"], re.I)):
            from .source_self_effect_templates import normalized_source_result_body
            normalized_body = normalized_source_result_body(match["body"].strip())
            if normalized_body is not None:
                cost = fixed_effect_payment_spec(
                    re.sub(r" from it$", " from this creature", match["cost"], flags=re.I),
                    allow_source_sacrifice=True,
                )
                if cost is not None:
                    match = re.fullmatch(
                        _PAYMENT, f"You may {match['cost']}. If you do, {normalized_body}",
                    ) or match
        if cost is None and not declined:
            from ..native_rules import native
            FixedEffectPaymentModel = native.FixedEffectPaymentModel

            mixed = FixedEffectPaymentModel.optional_mixed_price(match["cost"], match["body"])
            if mixed is not None:
                requirements, _ = mana_cost_to_vector(mixed)
                cost = FixedEffectPaymentSpec("mana_life", schema_version=21, requirements=FrozenMap(requirements))
        if cost is None and not declined:
            returned = controlled_return_scope(match["cost"], source_is_permanent=source_is_permanent)
            if returned is not None and (returned.minimum, returned.maximum) == (1, 1):
                cost = FixedEffectPaymentSpec(
                    RETURN_PAYMENT_KIND, predicate=returned.predicate, schema_version=RETURN_PAYMENT_VERSION,
                )
    body = match["body"].strip()
    if cost is None or '"' in body:
        return None
    chosen_impulse = None
    if not declined and cost.kind == "discard" and cost.amount == 1:
        from .discover_templates import _chosen_impulse_template

        chosen_impulse = _chosen_impulse_template(body)
    random_energy_decline = declined and cost.kind == "energy"
    if chosen_impulse is None and _OPEN.search(body) and not random_energy_decline:
        return None
    template, effects, schema, mechanics = chosen_impulse or compile_effect(body)
    if len(effects)==1 and effects[0].get('op')=='modify_stats_until_end_of_turn' and effects[0].get('card')=='$source':
        from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
        source_result=FixedSourceCharacteristicsTemplate(source_kind='permanent',power=effects[0]['power'],toughness=effects[0]['toughness'])
        template,effects,schema,mechanics=source_result.compiled()
    if cost.kind == RETURN_PAYMENT_KIND and source_is_permanent is True:
        from .source_self_effect_templates import pin_source_result_incarnation

        template, effects, schema, mechanics = pin_source_result_incarnation((template, effects, schema, mechanics))
    return _fixed_payment_result(cost, (template, effects, schema, mechanics),
                                 declined=declined, mandatory_artifact=artifact is not None)


def bound_cast_copy_payment(text: str, *, compile_effect: Callable[[str], Compiled]) -> Compiled | None:
    """Retargeting belongs to the bound spell copy, never a second optional result."""
    match = _PAYMENT.fullmatch(text.strip())
    if match is None or not re.fullmatch(
        r"copy that spell(?:\. | and )you may choose new targets for the copy\.", match["body"], re.I,
    ):
        return None
    from .fixed_numbers import FIXED_COUNT_PATTERN

    if not re.fullmatch(
        rf"tap (?:an|{FIXED_COUNT_PATTERN}) untapped creatures? you control|sacrifice an artifact",
        match["cost"], re.I,
    ):
        return None
    cost = fixed_effect_payment_spec(match["cost"])
    if cost is None or (cost.kind, cost.schema_version) not in {("tap", 3), ("sacrifice", 2)}:
        return None
    from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC, event_spell_copy_effect

    result = compile_effect("Copy that spell. You may choose new targets for the copy.")
    if result[1:] != ((event_spell_copy_effect(),), None, (EVENT_SPELL_COPY_MECHANIC,)):
        return None
    return _fixed_payment_result(cost, result)


def _fixed_payment_result(cost: FixedEffectPaymentSpec, result: Compiled, *,
                          declined: bool = False, mandatory_artifact: bool = False) -> Compiled | None:
    template, effects, schema, mechanics = result
    if template is None or not 1<=len(effects)<=4 or not mechanics or any(
        effect.get('op') in {'offer_optional_effect',OPTIONAL_MANA_PAYMENT_OPERATION} for effect in effects
    ) or FIXED_EFFECT_PAYMENT_MECHANIC in mechanics:return None
    if declined and (schema is not None or not FixedPaymentShapes.decline_branch_is_closed(cost.kind, (), effects)):
        return None
    from ..rules.fixed_effect_payment_shapes import fixed_payment_result_capabilities
    if not fixed_payment_result_capabilities(effects=effects,target_schema=schema,mechanic_ids=mechanics):
        return None
    value={'op':OPTIONAL_MANA_PAYMENT_OPERATION,'schema_version':2,'player':'$controller',
           'payment':cost.to_dict(),'effects':[] if declined else deepcopy(list(effects))}
    if declined:
        value["declined_effects"] = deepcopy(list(effects))
    if cost.kind=='mana':value['cost']=dict(cost.requirements)
    if mandatory_artifact:
        try:
            mandatory_artifact_sacrifice_result_parts(value)
        except (TypeError, ValueError):
            return None
    identity=hashlib.sha256(stable_json(value).encode('utf-8')).hexdigest()[:16]
    return ('fixed-resolution-payment-'+identity+'-v2',(value,),schema,
            tuple(dict.fromkeys((FIXED_EFFECT_PAYMENT_MECHANIC,*mechanics))))


def target_value_energy_template(text: str, *, source_is_permanent: bool | None) -> Compiled | None:
    """One announcement, an independent energy gain, then a priced result."""
    if source_is_permanent or not text.casefold().startswith("choose "):
        return None
    from ..semantic_choices.target_value_energy import CONTROL, RETURN, spell_parts

    line = " ".join(text.casefold().replace("’", "'").split())
    # The material pass may already have removed the parenthetical reminder.
    line = line.replace("{e} ,", "{e},").replace("{e} .", "{e}.")
    if line in (
        "choose target artifact or creature. you get {e}{e}{e}{e}" + reminder
        + ", then you may pay an amount of {e} equal to that permanent's mana value. "
        "if you do, gain control of it."
        for reminder in ("", " (four energy counters)")
    ):
        kind = CONTROL
    elif line in (
        "choose up to one target artifact or creature card in your graveyard. you get {e}{e}" + reminder
        + ". then you may pay an amount of {e} equal to that card's mana value. "
        "if you do, return it from your graveyard to the battlefield."
        for reminder in ("", " (two energy counters)")
    ):
        kind = RETURN
    else:
        return None
    return spell_parts(kind)[0]


def fixed_effect_payment_with_mandatory_prefix(
    text: str, *, compile_effect: Callable[[str], Compiled], source_is_permanent: bool | None = None,
) -> Compiled | None:
    """One independently typed mandatory clause stays outside payment scope."""
    energy_sequence = FixedPaymentShapes.normalize_draw_then_energy_decline(text)
    normalized = energy_sequence or text.strip()
    match=re.fullmatch(r"(?P<first>.+?\.) (?:Then )?(?P<payment>You may .+)",normalized,re.I)
    if match is None or _OPEN.search(match['first']):return None
    first=compile_effect(match['first'])
    paid=fixed_effect_payment_template(match['payment'],compile_effect=compile_effect,
        source_is_permanent=source_is_permanent)
    if first[0] is None or len(first[1])!=1 or paid is None or first[2] is not None and paid[2] is not None:return None
    if (source_is_permanent is False and first[0] == "damage-any-target-v1"
            and paid[0] is not None and len(paid[1]) == 1 and first[2] is not None and paid[2] is None
            and match["payment"].casefold() == "you may discard a card. if you do, draw a card."):
        from .fixed_effect_clause_sequences import (
            FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, FixedEffectClauseSequenceTemplate,
        )

        # Only damage owns a target. The payment and its conditional draw form one instruction.
        return FixedEffectClauseSequenceTemplate(
            component_template_ids=(first[0], paid[0]),
            _effects=(first[1][0], paid[1][0]),
            _target_schema=first[2],
            mechanic_ids=tuple(dict.fromkeys((FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, *first[3], *paid[3]))),
        ).compiled()
    from ..rules.fixed_effect_payment_shapes import FIXED_PAYMENT_MANDATORY_PREFIX_TEMPLATE
    identity = "fixed-effect-clause-sequence-v1" if energy_sequence else FIXED_PAYMENT_MANDATORY_PREFIX_TEMPLATE
    return (identity, (*first[1], *paid[1]), first[2] or paid[2],
            tuple(dict.fromkeys(('fixed-effect-clause-sequence',*first[3],*paid[3]))))


def is_closed_fixed_effect_payment_program(program: Any) -> bool:
    from ..rules.fixed_effect_clause_shapes import fixed_optional_mana_payment_node_capabilities
    from ..rules.fixed_effect_payment_shapes import (
        fixed_payment_event_player_runtime_dependencies,
        is_fixed_payment_mandatory_prefix_spell,
    )

    try:
        required = set(fixed_payment_event_player_runtime_dependencies(program))
    except (TypeError, ValueError):
        return False
    if not is_fixed_payment_mandatory_prefix_spell(program):
        required = set(fixed_optional_mana_payment_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        ))
    return bool(required) and required <= set(program.capability_dependencies)
