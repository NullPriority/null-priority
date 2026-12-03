from __future__ import annotations

"""Complete scalar definitions over already-closed fixed result owners."""

from dataclasses import replace
from copy import deepcopy
import hashlib
from . import regex_working_set as re
from typing import Any, Callable, Mapping

from ..scalar_effect_amount_model import (
    CONTROLLER_EXCESS_DRAWS_FACT, SCALAR_AMOUNT_KIND, SCALAR_AMOUNT_MECHANIC,
    ScalarAmountOrigin, ScalarEffectAmountSpec,
)
from ..query_effect_amount_model import CAST_X_AMOUNT_KIND, CastXAmountSpec, PublicQueryAmountError
from ..rules.source_references import SourceReferenceSpec
from ..counter_names import normalized_counter_name
from ..counter_placement_event_model import COUNTER_PLACEMENT_EVENT, counter_placement_condition_names_kind
from ..creature_subtypes import canonical_creature_subtype_surface
from ..public_history_query_model import TOKEN_CREATION_FACT, PublicHistoryQuerySpec, current_own_graveyard_creature_death_query
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .declared_effect_amounts import declared_effect_amount_template, _result_slot
from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate


_ZONE_EVENTS = {"permanent.enter", "artifact.enter", "creature.enter", "creature.dies",
                "permanent.leave", "permanent.graveyard", "artifact.graveyard"}
_AMOUNT_EVENTS = {
    "life.gained", "damage.dealt", "damage.dealt.self", "combat.damage.player",
    "damage.received", "combat.damage.received", COUNTER_PLACEMENT_EVENT,
}
_HISTORY = {
    "the amount of life you gained this turn": "life_gained",
    "the amount of life you lost this turn": "life_lost",
    "the number of spells you've cast this turn": "spells_cast",
    "the number of spells you cast this turn": "spells_cast",
    "the number of cards you've drawn this turn": "cards_drawn",
    "the number of cards you drew this turn": "cards_drawn",
    "the number of cards you've discarded this turn": "cards_discarded",
    "the number of cards you discarded this turn": "cards_discarded",
    "the number of permanents you've sacrificed this turn": "permanents_sacrificed",
    "the number of creatures that died this turn": "creatures_died",
    "the number of creatures that entered under your control this turn": "creatures_entered",
}
_DRAW_COUNTED_TRAMPLE = re.compile(
    r"Until end of turn, target creature gains trample and gets \+1/\+0 "
    r"for each card you['’]ve drawn this turn\.",
    re.IGNORECASE,
)


def _normalize_draw_counted_trample(text: str) -> str:
    if _DRAW_COUNTED_TRAMPLE.fullmatch(text):
        return (
            "Target creature gets +X/+0 and gains trample until end of turn, "
            "where X is the number of cards you've drawn this turn."
        )
    return text


def _characteristic(value: str, *, source_name: str, body: str, schema: Any,
                    event: str | None, source_event: bool) -> ScalarEffectAmountSpec | None:
    from .public_characteristic_aggregates import public_characteristic_aggregate
    from .target_hand_amount_templates import target_hand_count_producer
    if (hand:=target_hand_count_producer(value,schema)) is not None:return hand
    aggregate=public_characteristic_aggregate(value)
    if aggregate is not None:return aggregate
    counter=re.fullmatch(r'(?:the )?number of (?P<counter>[A-Za-z0-9+/-]+) counters? on (?P<reference>.+)',value,re.I)
    if counter is not None:
        source=rf'(?:this (?:artifact|aura|creature|enchantment|equipment|land|permanent|token)|{SourceReferenceSpec(source_name).regex_pattern})'
        direct=bool(re.fullmatch(source,counter['reference'],re.I))
        pronoun=counter['reference'].casefold() in {'it','him','her'}
        source_subject=bool(re.match(source+r' (?:deals|gets|gains)\b',body,re.I))
        if not direct and not (pronoun and (source_event or source_subject)):return None
        try:return ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE,counter_name=normalized_counter_name(counter['counter']),schema_version=2)
        except ValueError:return None
    if event == "creature.dies" and value.casefold() == "the power of the creature that died":
        return ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_OBJECT, characteristic="power")
    match = re.fullmatch(r"(?P<reference>.+?) (?P<field>power|toughness|mana value)", value, re.I)
    if match is None:
        return None
    reference = match["reference"].casefold()
    field = match["field"].casefold().replace(" ", "_")
    if reference.replace('’',"'")=="that spell's" and field=='mana_value' and event=='spell.cast':
        return ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_MANA_VALUE,characteristic='mana_value',schema_version=8)
    source = rf"(?:this (?:creature|permanent|artifact|land|enchantment)|{SourceReferenceSpec(source_name).regex_pattern})"
    if re.fullmatch(source + "['’]s", match["reference"], re.I):
        origin = ScalarAmountOrigin.SOURCE
    elif reference == "its" and (
        re.match(source + r" (?:gets|deals|gains)\b", body, re.I)
        or source_event and re.match(r"(?:it|him|her) (?:gets|deals|gains)\b", body, re.I)
    ):
        origin = ScalarAmountOrigin.SOURCE
    elif (reference == "its" or re.fullmatch(r"that (?:creature|permanent|artifact|land)['’]s", reference)) and (
        isinstance(schema, Mapping) and schema.get("zones") == ["battlefield"]
        and schema.get("count") == 1 and not schema.get("up_to")
        and len(re.findall(r"\btarget\b", body, re.I)) == 1
    ):
        origin = ScalarAmountOrigin.TARGET
    elif reference in {"its", "that creature's", "that permanent's", "that artifact's", "that land's"} and isinstance(schema, Mapping) and schema.get("zones") == ["battlefield"]:
        return None
    elif reference == "its" and source_event:
        origin = ScalarAmountOrigin.SOURCE
    elif reference in {"its", "that creature's", "that permanent's", "that artifact's", "that land's"} and event in _ZONE_EVENTS:
        origin = ScalarAmountOrigin.EVENT_OBJECT
    else:
        return None
    return ScalarEffectAmountSpec(origin, characteristic=field)


def _counted_history_result(text: str) -> tuple[str, ScalarEffectAmountSpec] | None:
    match = re.fullmatch(
        r"(?:Draw a card|Create (?:a|an|one) (?P<token>[^.]+? token)) for each "
        r"(?P<subject>card you(?:['’]ve)? discarded this turn|creature that died this turn)\.",
        text,
        re.I,
    )
    if match is None:
        return None
    token = match["token"]
    body = f"Create X {token}s." if token else "Draw X cards."
    fact = "cards_discarded" if match["subject"].casefold().startswith("card ") else "creatures_died"
    return body, ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY, history_fact=fact)


def _death_history_count(subject: str) -> ScalarEffectAmountSpec | None:
    if subject.casefold() == "nontoken creature put into your graveyard from the battlefield this turn":
        return ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY_COUNT, schema_version=10,
                                      history_count=current_own_graveyard_creature_death_query())
    match = re.fullmatch(r"(?P<quality>.+?) that died(?P<controlled> under your control)? this turn", subject, re.I)
    if match is None:
        return None
    quality = match["quality"].casefold()
    relation = "controller" if match["controlled"] else "any_player"
    if quality in {"creature", "creatures"}:
        if relation == "any_player":
            return ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY, history_fact="creatures_died")
        query = PublicHistoryQuerySpec("creature_died", relation=relation)
    elif quality in {"nontoken creature", "nontoken creatures"}:
        query = PublicHistoryQuerySpec(
            "permanent_died", relation=relation, types_all=("creature",), schema_version=3, token=False,
        )
    elif (subtype := canonical_creature_subtype_surface(quality)) is not None:
        query = PublicHistoryQuerySpec(
            "permanent_died", relation=relation, schema_version=3, creature_subtype=subtype,
        )
    else:
        return None
    return ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY_COUNT, schema_version=10, history_count=query)


def _counted_death_result(text: str, *, source_event: bool) -> tuple[str, ScalarEffectAmountSpec, int] | None:
    if source_event and (damage := re.fullmatch(
        r"It deals damage to any target equal to the number of (?P<subject>.+?)\.", text, re.I,
    )) is not None:
        producer = _death_history_count(damage["subject"])
        return ("It deals X damage to any target.", producer, 1) if producer is not None else None
    match = re.fullmatch(r"(?P<result>.+?) for each (?P<subject>.+?)\.", text, re.I)
    if match is None or (producer := _death_history_count(match["subject"])) is None:
        return None
    result = match["result"]
    if re.fullmatch(r"Draw a card", result, re.I):
        return "Draw X cards.", producer, 1
    if (token := re.fullmatch(r"Create (?:a|an|one) (?P<definition>.+? token)", result, re.I)) is not None:
        return f"Create X {token['definition']}s.", producer, 1
    if (life := re.fullmatch(r"(?:You )?gain (?P<amount>[12]) life", result, re.I)) is not None:
        return "You gain X life.", producer, int(life["amount"])
    counter = re.fullmatch(
        r"Put (?:a|an|one) (?P<name>[a-z0-9+/-]+) counter on (?P<receiver>.+)", result, re.I,
    )
    if counter is not None:
        return f"Put X {counter['name']} counters on {counter['receiver']}.", producer, 1
    return None


def _target_creature_power_template(text):
    from .direct_target import direct_permanent_target_spec
    from ..rules.target_creature_power_results import target_creature_power_effect

    draw = re.fullmatch(r"Draw cards equal to the power of target creature you control[.]?", text, re.I)
    controller_life = re.fullmatch(r"(?:You )?gain life equal to the power of target creature you control[.]?", text, re.I)
    any_life = re.fullmatch(r"(?:You )?gain life equal to target creature['’]s power[.]?", text, re.I)
    if draw is None and controller_life is None and any_life is None:
        return None
    operation = "draw" if draw else "life"
    schema = direct_permanent_target_spec("target creature" if any_life else "target creature you control").to_target_schema()
    mechanic = "cr-121-drawing-a-card" if draw else "cr-119-life"
    return "fixed-target-creature-power-v16", (target_creature_power_effect(operation),), schema, (
        SCALAR_AMOUNT_MECHANIC, "cr-115-targets", mechanic,
    )


def _turn_damage_recovery_template(text: str, source_name: str):
    match = re.fullmatch(
        r"You gain life equal to the damage dealt to you this turn[.] "
        r"(?P<source>[^.]+?) deals damage to target creature you control "
        r"equal to the damage dealt to you this turn[.]",
        " ".join(text.split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    source = match["source"]
    if source.casefold() != "this spell" and not SourceReferenceSpec(source_name).matches(source):
        return None
    from ..rules.damage_capability_shapes import turn_damage_recovery_shape
    from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

    effects, target = turn_damage_recovery_shape()
    return "turn-damage-recovery-v1", effects, target, (
        SCALAR_AMOUNT_MECHANIC, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
        "cr-119-life", "cr-120-damage", "cr-115-targets",
    )


def _matches_other_cast_mana_damage(quantity: str, body: str, source_name: str) -> bool:
    return (
        quantity.casefold().replace("’", "'") == "the total mana value of other spells you've cast this turn"
        and re.fullmatch(
            rf"{SourceReferenceSpec(source_name).regex_pattern} deals X damage to each creature your opponents control\.?",
            body, re.I,
        ) is not None
    )


def scalar_effect_amount_template(text: str, *, source_name: str, compile_fixed: Callable,
                                 event: str | None = None, source_event: bool = False):
    """Only replace result slots after complete consumption and fixed-shape proof."""
    if event is None and (recovery := _turn_damage_recovery_template(text, source_name)) is not None:
        return recovery
    if target_power := _target_creature_power_template(text.strip()):
        return target_power
    if re.fullmatch(r"(?:Mega Flare — )?This creature deals damage equal to the total mana value of "
                    r"other permanents you control to each opponent\.", " ".join(text.split()), re.I):
        from ..rules.fixed_dual_damage import other_permanent_mana_value_damage_effect

        return ("other-controlled-permanent-mana-value-damage-v1", (other_permanent_mana_value_damage_effect(),),
                None, ("cr-120-damage", SCALAR_AMOUNT_MECHANIC))
    from .commander_cast_quantity_templates import commander_cast_scalar_template
    commander_result = commander_cast_scalar_template(text, source_name=source_name, compile_fixed=compile_fixed)
    if commander_result is not None:
        return commander_result
    from .source_counter_modifiers import source_counter_modifier_template
    counter=source_counter_modifier_template(text,source_name=source_name,compile_fixed=compile_fixed,
        compile_scalar=scalar_effect_amount_template,event=event,source_event=source_event)
    if counter is not None:return counter
    from .created_token_cleanup_templates import scalar_created_token_cleanup_template
    cleanup = scalar_created_token_cleanup_template(text, compile_inner=scalar_effect_amount_template,
        source_name=source_name, compile_fixed=compile_fixed, event=event, source_event=source_event)
    if cleanup is not None:return cleanup
    from .target_hand_amount_templates import normalized_target_hand_damage
    normalized = normalized_target_hand_damage(_normalize_draw_counted_trample(text.strip()), source_name)
    if event == "spell.cast" and (counter_amount := re.fullmatch(
        r"Put a number of (?P<counter>[A-Za-z0-9+/-]+) counters equal to "
        r"(?P<value>that spell['’]s mana value) on (?P<receiver>[^.]+?)\.?",
        normalized, re.I,
    )) is not None:
        normalized = f"Put X {counter_amount['counter']} counters on {counter_amount['receiver']}, where X is {counter_amount['value']}."
    tokens=re.fullmatch(r'Create a number of (?P<definition>[^.]+? tokens?) equal to (?P<value>[^.]+?)\.?',normalized,re.I)
    if tokens is not None:normalized=f"Create X {tokens['definition']}, where X is {tokens['value']}."
    token_counter=re.fullmatch(r'Create (?:a|an|one) (?P<definition>[^.]+? token(?: with [^.]+?)?) for each (?P<value>[^.]+? counters? on [^.]+?)\.',normalized,re.I)
    if token_counter is not None:
        definition=re.sub(r'\btoken\b','tokens',token_counter['definition'],count=1,flags=re.I)
        normalized=f"Create X {definition}, where X is the number of {token_counter['value']}."
    definition = re.fullmatch(r"(?P<body>[^.]+?), where X is (?:equal to )?(?P<value>.+?)\.?", normalized, re.I)
    producer = None
    multiplier = 1
    if definition is not None:
        body, quantity = definition["body"], definition["value"].rstrip(".")
    elif (distinct := re.fullmatch(r'Draw a card for each (?P<value>different .+?)\.', normalized, re.I)) is not None:
        from .public_characteristic_aggregates import public_characteristic_aggregate

        producer = public_characteristic_aggregate(distinct['value'])
        if producer is None:
            return None
        body, quantity = 'Draw X cards.', ''
    elif (counted_history := _counted_history_result(normalized)) is not None:
        body, producer = counted_history
        quantity = ""
    elif (death_result := _counted_death_result(normalized, source_event=source_event)) is not None:
        body, producer, multiplier = death_result
        quantity = ""
    elif (counter_life:=re.fullmatch(rf'(?:You )?(?P<verb>gain|lose) (?P<count>{FIXED_COUNT_PATTERN}) life for each (?P<counter>[A-Za-z0-9+/-]+) counters? on (?P<reference>.+?)\.',normalized,re.I)) is not None:
        multiplier=fixed_number(counter_life['count'])
        if multiplier<=0:return None
        body=f"You {counter_life['verb'].casefold()} X life."
        quantity=f"the number of {counter_life['counter']} counters on {counter_life['reference']}"
    elif (each:=re.fullmatch(r'(?P<head>Draw a card|(?:You |Target player |Target opponent )?gain 1 life|Create (?:a|one) .+? token) for each (?P<counter>[A-Za-z0-9+/-]+) counters? on (?P<reference>.+?)\.',normalized,re.I)) is not None:
        body=re.sub(r'^Draw a card$','Draw X cards',each['head'],flags=re.I)
        body=re.sub(r'\bgain 1 life\b','gain X life',body,flags=re.I)
        body=re.sub(r'^Create (?:a|one) (.+) token$',r'Create X \1 tokens',body,flags=re.I)+'.'
        quantity=f"the number of {each['counter']} counters on {each['reference']}"
    elif event in _AMOUNT_EVENTS and re.search(r"\bthat (?:many|much)\b", normalized, re.I):
        if re.search(r"\b(?:where|if|unless|for each|this way)\b", normalized, re.I):
            return None
        body = re.sub(r"\bthat (?:many|much)\b", "X", normalized, flags=re.I)
        producer = ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)
        quantity = ""
    else:
        match = re.fullmatch(r"(?P<head>.+?) equal to (?P<twice>twice )?(?P<quantity>.+?)(?P<tail> to .+| until end of turn)?\.?", normalized, re.I)
        if match is None:
            return None
        body = match["head"] + " X" + (match["tail"] or "").rstrip('.') + "."
        quantity = match["quantity"].rstrip(".")
        multiplier = 2 if match["twice"] else 1
        body = re.sub(r"\bdraw cards X\b", "Draw X cards", body, flags=re.I)
        body = re.sub(r"\b(mills?) cards X\b", r"\1 X cards", body, flags=re.I)
        body = re.sub(r"\b(deals?) damage X\b", r"\1 X damage", body, flags=re.I)
        body = re.sub(r"\b(deals?) damage to ([^.]+) X\.", r"\1 X damage to \2.", body, flags=re.I)
        body = re.sub(r"\b(gain|gains|lose|loses) life X\b", r"\1 X life", body, flags=re.I)
    def canonical_fixed(text):
        if source_event:
            from .damage_templates import source_pronoun_damage_effect_template
            damage = source_pronoun_damage_effect_template(text)
            if damage is not None:
                return damage.compiled()
            from .source_self_effect_templates import normalized_source_result_body
            text = normalized_source_result_body(text) or text
        result = compile_fixed(text)
        if len(result[1]) == 1 and result[1][0].get("op") == "modify_stats_until_end_of_turn" and result[1][0].get("card") == "$source":
            effect = result[1][0]
            source_result = FixedSourceCharacteristicsTemplate(source_kind="query-stat-modifier",
                power=effect["power"], toughness=effect["toughness"])
            return source_result.compiled()
        return result
    cast_event_counter_targets = event == "spell.cast" and re.fullmatch(r"that spell['’]s mana value", quantity, re.I) is not None
    fixed = declared_effect_amount_template(body, source_name=source_name,
        compile_fixed=canonical_fixed, cast_x_available=True, cast_event_counter_targets=cast_event_counter_targets)
    if fixed is None:
        return None
    if producer is None:
        history_fact = _HISTORY.get(" ".join(quantity.casefold().split()))
        if event is None and multiplier == 1 and _matches_other_cast_mana_damage(quantity, body, source_name):
            from ..other_spell_history_model import OTHER_CAST_MANA_VALUE_FACT

            history_fact = OTHER_CAST_MANA_VALUE_FACT
        if (event == "step.begin"
                and body.casefold() == "put x +1/+1 counters on target creature you control"
                and quantity.casefold().replace("’", "'") == "the number of cards you've drawn this turn minus one"):
            history_fact = CONTROLLER_EXCESS_DRAWS_FACT
        if (event == "step.begin" and fixed[2] is None and len(fixed[1]) == 1
                and fixed[1][0].get("op") == "create_token"
                and " ".join(quantity.casefold().split()) == "the number of tokens you created this turn"):
            history_fact = TOKEN_CREATION_FACT
        if history_fact:
            producer = ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY, history_fact=history_fact)
        elif (death_subject := re.fullmatch(r"the number of (.+)", quantity, re.I)) is not None:
            producer = _death_history_count(death_subject[1])
        if producer is None:
            producer = _characteristic(quantity, source_name=source_name, body=body,
                schema=fixed[2], event=event, source_event=source_event)
    if producer is None:
        if quantity:
            from .public_query_effect_amounts import public_query_effect_amount_template
            return public_query_effect_amount_template(
                normalized, source_name=source_name, compile_fixed=canonical_fixed,
            )
        return None
    identity = "scalar:x:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24] if definition else None
    def project(value):
        if isinstance(value, Mapping):
            if value.get("kind") == CAST_X_AMOUNT_KIND:
                sign = CastXAmountSpec.from_dict(value).coefficient
                return replace(producer, coefficient=sign * multiplier, binding_id=identity).to_dict()
            return {key: project(child) for key, child in value.items()}
        if isinstance(value, (tuple, list)):
            return type(value)(project(child) for child in value)
        return deepcopy(value)
    from ..scalar_effect_amount_model import TARGET_HAND_COUNT_MECHANIC
    additional=(TARGET_HAND_COUNT_MECHANIC,) if producer.origin is ScalarAmountOrigin.TARGET_HAND_COUNT else ()
    if producer.origin is ScalarAmountOrigin.CAST_SPELL_MANA_VALUE:
        from ..cast_event_amounts import CAST_MANA_VALUE_MECHANIC
        additional=(*additional,CAST_MANA_VALUE_MECHANIC)
    return fixed[0], tuple(project(effect) for effect in fixed[1]), fixed[2], tuple(dict.fromkeys((*fixed[3], SCALAR_AMOUNT_MECHANIC,*additional)))


def _nontoken_creature_entry_food_template(text, binding, compile_fixed):
    from ..controller_creature_keyword_absence import is_controller_end_step_schedule
    from ..public_history_query_model import current_nontoken_creature_entry_query

    if (binding.event.value != "step.begin" or binding.active_zone != "battlefield"
            or not is_controller_end_step_schedule(binding.event_condition)
            or re.fullmatch(
                r"Create a number of Food tokens equal to the number of nontoken creatures "
                r"you had enter the battlefield under your control this turn\.",
                " ".join(text.split()), re.I) is None):
        return None
    base, effects, targets, mechanics = compile_fixed("Create a Food token.")
    if base is None or targets is not None or len(effects) != 1 or effects[0].get("op") != "create_token":
        return None
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY_COUNT, schema_version=10,
                                    history_count=current_nontoken_creature_entry_query())
    return ("fixed-food-from-nontoken-creature-entry-history-v1", ({**effects[0], "quantity": amount.to_dict()},),
            None, (*mechanics, SCALAR_AMOUNT_MECHANIC))


def _controller_end_step_cast_count_tokens(text, binding, compile_fixed):
    from ..controller_creature_keyword_absence import is_controller_end_step_schedule

    if (binding.event.value != "step.begin" or binding.active_zone != "battlefield"
            or not is_controller_end_step_schedule(binding.event_condition)):
        return None
    normalized = " ".join(text.split())
    definition = r"(?P<definition>(?:a|an|one) [^.]+?)"
    cast_count = r"for each spell you(?:['\u2019]ve)? cast this turn"
    match = re.fullmatch(rf"Create {definition} {cast_count}[.]", normalized, re.I)
    if match is None:
        match = re.fullmatch(rf"{cast_count}, create {definition}[.]", normalized, re.I)
    if match is None:
        return None
    template, effects, targets, mechanics = compile_fixed(f"Create {match['definition']}.")
    if template is None or targets is not None or len(effects) != 1:
        return None
    effect, = effects
    if (set(effect) != {"op", "controller", "name", "quantity", "characteristics"}
            or effect["op"] != "create_token" or effect["controller"] != "$controller"
            or type(effect["quantity"]) is not int or effect["quantity"] != 1):
        return None
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY, history_fact="spells_cast")
    return template, ({**effect, "quantity": amount.to_dict()},), None, (*mechanics, SCALAR_AMOUNT_MECHANIC)


def _opponent_turn_threshold_end_step(text, binding, compile_fixed):
    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("step.begin", "each end step", "battlefield")
            or not re.fullmatch(
                r"Draw a card for each opponent who drew two or more cards this turn, then "
                r"create a Treasure token for each opponent who had two or more lands enter "
                r"the battlefield under their control this turn[.]",
                " ".join(text.split()), re.I,
            )):
        return None

    from ..public_history_query_model import opponent_event_threshold_query
    from ..rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

    effects = []
    mechanics = [SCALAR_AMOUNT_MECHANIC, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC]
    for clause, operation, field, land_entries in (
        ("Draw a card.", "draw", "count", False),
        ("Create a Treasure token.", "create_token", "quantity", True),
    ):
        base, result, targets, leaves = compile_fixed(clause)
        if base is None or targets is not None or len(result) != 1 or result[0].get("op") != operation:
            return None
        amount = ScalarEffectAmountSpec(
            ScalarAmountOrigin.HISTORY_COUNT, schema_version=10,
            history_count=opponent_event_threshold_query(land_entries=land_entries),
        )
        effects.append({**result[0], field: amount.to_dict()})
        mechanics.extend(leaves)
    return "end-step-opponent-draw-and-land-thresholds-v1", tuple(effects), None, tuple(mechanics)


def _cast_color_count_source_counter(text, binding, compile_fixed):
    from ..cast_event_amounts import (
        CAST_COLOR_COUNT_CONDITION, CAST_COLOR_COUNT_MECHANIC, cast_color_count_amount_dependencies,
    )

    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("spell.cast", "source_controller:any_spell", "battlefield")
        or binding.event_condition != CAST_COLOR_COUNT_CONDITION or text != binding.body
    ):
        return None
    match = re.fullmatch(
        r"(?P<fixed>Put (?:a|one) [^.]+? counter on [^.]+?) for each of that spell['’]s colors?\.?",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    template, effects, targets, mechanics = compile_fixed(match["fixed"] + ".")
    if template is None or len(effects) != 1 or targets is not None:
        return None
    effect, = effects
    if type(effect.get("amount")) is not int or effect["amount"] != 1:
        return None
    result = ({**effect, "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_COLOR_COUNT).to_dict()},)
    dependencies = (*mechanics, SCALAR_AMOUNT_MECHANIC, CAST_COLOR_COUNT_MECHANIC)
    try:
        cast_color_count_amount_dependencies(result, dependencies)
    except (TypeError, ValueError):
        return None
    return "cast-spell-color-count-source-counter-v1", result, None, dependencies


_CAST_MANA_VALUE_HASTE = "committed-cast-mana-value:created-token-haste"
_CONTROLLER_NONCREATURE_CAST = {"all": [
    {"field": "controller", "op": "eq", "value": "$source.controller"},
    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
]}


def cast_mana_value_haste_amount():
    return ScalarEffectAmountSpec(
        ScalarAmountOrigin.CAST_SPELL_MANA_VALUE, characteristic="mana_value",
        schema_version=8, binding_id=_CAST_MANA_VALUE_HASTE,
    ).to_dict()


def is_scoped_cast_mana_value_haste_amount(value, *, face_id=None):
    if not isinstance(value, Mapping) or type(value.get("binding_id")) is not str:
        return False
    from ..scalar_effect_amount_model import scope_scalar_amount_bindings

    # scope_declared_card_faces emits face_id:node_id, where node_id is face_id:n<ordinal>.
    scope, separator, marker = value["binding_id"].rpartition(":" + _CAST_MANA_VALUE_HASTE)
    if not separator or marker:
        return False
    match = re.fullmatch(r"(?P<face>.+):(?P=face):n[1-9][0-9]*", scope)
    if match is None or face_id is not None and face_id != match["face"]:
        return False
    expected = scope_scalar_amount_bindings(cast_mana_value_haste_amount(), scope)
    try:
        return ScalarEffectAmountSpec.from_dict(value) == ScalarEffectAmountSpec.from_dict(expected)
    except (TypeError, ValueError):
        return False


def _cast_mana_value_haste_tokens(text, binding, source_name, compile_fixed):
    if ((binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
            or binding.event_condition != _CONTROLLER_NONCREATURE_CAST):
        return None
    match = re.fullmatch(
        r"(?P<creation>Create X [^.]+ creature tokens(?: with [^.]+)?), where X is "
        r"(?:(?:(?:that|the) spell['’]s|its) mana value|the mana value of that spell)\. "
        r"(?:They|Those tokens) gain haste until end of turn\.?",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    from ..cast_event_amounts import CAST_MANA_VALUE_MECHANIC
    from ..fixed_token_production import CREATED_TOKEN_HASTE_FIELD

    projected = declared_effect_amount_template(
        match["creation"] + ". They gain haste until end of turn.",
        source_name=source_name, compile_fixed=compile_fixed, cast_x_available=True,
    )
    if projected is None or projected[2] is not None or len(projected[1]) != 1:
        return None
    result, = projected[1]
    amount = result.get("quantity")
    if (result.get("op") != "create_token" or result.get(CREATED_TOKEN_HASTE_FIELD) != 1
            or not isinstance(amount, Mapping) or amount.get("kind") != CAST_X_AMOUNT_KIND):
        return None
    return (
        "cast-mana-value-created-token-haste-v1",
        ({**result, "quantity": cast_mana_value_haste_amount()},), None,
        (*projected[3], SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC),
    )


def trigger_scalar_effect_amount_template(text: str, *, binding, source_name: str, compile_fixed: Callable):
    """Bind the scalar result to the quantities supplied by this subscription."""
    if colors := _cast_color_count_source_counter(text, binding, compile_fixed):
        return colors
    if cast_tokens := _cast_mana_value_haste_tokens(text, binding, source_name, compile_fixed):
        return cast_tokens
    if thresholds := _opponent_turn_threshold_end_step(text, binding, compile_fixed):
        return thresholds
    from .mana_value_destruction import cast_mana_value_destruction_template

    if destruction := cast_mana_value_destruction_template(binding, text):
        return destruction
    if food := _nontoken_creature_entry_food_template(text, binding, compile_fixed):
        return food
    if cast_tokens := _controller_end_step_cast_count_tokens(text, binding, compile_fixed):
        return cast_tokens
    from ..counter_placement_sets import (
        SOURCE_POWER_COMBAT_COUNTER_CONDITION, SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC,
        source_power_combat_counter_effect, source_power_combat_counter_target_schema,
        source_power_combat_target_counter_effect, source_power_combat_target_haste_effect,
    )

    if ((binding.event.value, binding.variant) == ("step.begin", "combat on your turn")
            and getattr(binding, "active_zone", None) == "battlefield"
            and binding.event_condition == SOURCE_POWER_COMBAT_COUNTER_CONDITION):
        if re.fullmatch(
            r"Another target creature you control gains haste and gets \+X/\+X until end of turn, "
            r"where X is that creature['’]s power\.", text.strip(), re.I,
        ):
            from ..rules.target_creature_power_results import (
                TARGET_POWER_HASTE_TEMPLATE, target_power_haste_effect, target_power_haste_schema,
            )

            return (TARGET_POWER_HASTE_TEMPLATE, (target_power_haste_effect(),), target_power_haste_schema(),
                    (SCALAR_AMOUNT_MECHANIC, "declared-effect-amount", "cr-115-targets",
                     "cr-611-continuous-effects", "haste"))
        mechanics = ("cr-122-counters", "declared-effect-amount", SCALAR_AMOUNT_MECHANIC)
        if re.fullmatch(r"Put X \+1/\+1 counters on each creature you control, "
                        r"where X is this creature['’]s power\.?", text.strip(), re.I):
            return ("source-power-combat-creature-counter-set-v1", (source_power_combat_counter_effect(),),
                    None, mechanics)
        if re.fullmatch(
            rf"Put X \+1/\+1 counters on another target creature you control, "
            rf"where X is (?:this creature|{SourceReferenceSpec(source_name).regex_pattern})['’]s power\. "
            rf"That creature gains haste until end of turn\.", text.strip(), re.I,
        ):
            return ("source-power-combat-target-counters-and-haste-v1",
                    (source_power_combat_target_counter_effect(), source_power_combat_target_haste_effect()),
                    source_power_combat_counter_target_schema(), (*mechanics, "cr-115-targets",
                        SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC, "cr-611-continuous-effects", "haste"))
        if re.fullmatch(
            rf"Put a number of \+1/\+1 counters equal to "
            rf"(?:this creature|{SourceReferenceSpec(source_name).regex_pattern})['’]s power "
            rf"on another target creature you control\.?", text.strip(), re.I,
        ):
            return ("source-power-combat-creature-target-counters-v1",
                    (source_power_combat_target_counter_effect(),), source_power_combat_counter_target_schema(),
                    (*mechanics, "cr-115-targets", SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC))
    from .life_gain_counted_results import life_gain_counted_counter_result, life_gain_counted_self_growth_result
    counted = life_gain_counted_counter_result(text, binding=binding) or life_gain_counted_self_growth_result(text, binding=binding)
    if counted is not None:
        text = counted
    event = binding.event.value
    if (event == "damage.dealt.self" and binding.variant == "source_combat_damage_player"
            and binding.active_zone == "battlefield" and text == binding.body
            and re.fullmatch(r"Draw a card for each kind of counter on it\.?", text.strip(), re.I)):
        from ..rules.source_counter_kind_draw import (
            source_combat_damage_to_player_condition_is_exact, source_counter_kind_draw_effect,
        )
        if source_combat_damage_to_player_condition_is_exact(binding.event_condition):
            return ("source-combat-counter-kind-draw-v1", (source_counter_kind_draw_effect(),), None,
                    (SCALAR_AMOUNT_MECHANIC, "cr-121-drawing-a-card"))
    if (event == "damage.dealt.self" and binding.variant == "source_combat_damage_player"
            and text == binding.body and re.fullmatch(r"You get that many \{E\}\s*\.?", text.strip(), re.I)):
        from ..rules.event_player_result_shapes import combat_damage_energy_effect

        return ("combat-damage-controller-energy-v1", (combat_damage_energy_effect(),), None,
                ("cr-122-counters", SCALAR_AMOUNT_MECHANIC))
    if (event == "damage.dealt.self" and binding.variant == "source_combat_damage_player"
            and text == binding.body and re.fullmatch(r"They get that many poison counters\.", text.strip(), re.I)):
        from ..rules.event_player_result_shapes import combat_damage_poison_effect

        return ("combat-damage-recipient-poison-v1", (combat_damage_poison_effect(),), None,
                ("cr-122-counters", SCALAR_AMOUNT_MECHANIC))
    if event == "spell.cast" and re.fullmatch(r"You (?:gain|lose) life equal to its mana value\.?", text.strip(), re.I):
        text = re.sub(r"\bits mana value\b", "that spell's mana value", text, flags=re.I)
    if event == COUNTER_PLACEMENT_EVENT and not counter_placement_condition_names_kind(binding.event_condition):
        event = None
    return scalar_effect_amount_template(
        text, source_name=source_name, compile_fixed=compile_fixed, event=event,
        source_event=binding.variant.startswith("source_"),
    )


def source_scalar_effect_amount_template(text,*,source_name,event,compile_fixed):
    """Bind source information before wrapping an optional atomic result."""
    def scalar(body):
        return scalar_effect_amount_template(body,source_name=source_name,event=event,
            source_event=True,compile_fixed=compile_fixed)
    result=scalar(text)
    if result is not None:return result
    from .optional_effect_templates import fixed_optional_effect_template
    optional=fixed_optional_effect_template(text,
        compile_effect=lambda body:scalar(body) or (None,(),None,()))
    return optional.compiled() if optional is not None else None


def _graveyard_target_life_slot(operation, path, effects):
    if (operation, path) == ("life", ("delta",)):
        return True
    return (
        (operation, path) == ("lose_life", ("amount",)) and len(effects) == 2
        and dict(effects[0]) == {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False}
        and set(effects[1]) == {"op", "player", "amount"} and effects[1]["op"] == "lose_life"
        and effects[1]["player"] == "$controller"
    )


def _shared_counter_token_projection(effect, effects):
    from ..fixed_token_production import distributed_source_counter_token_amount
    from ..fixed_damage_set_model import PlayerDamageGroup, PlayerDamageRelation

    try:
        amount = distributed_source_counter_token_amount(effect)
    except (TypeError, ValueError) as exc:
        raise PublicQueryAmountError(str(exc)) from exc
    if amount is None:
        return None
    if len(effects) != 3 or effect is not effects[1]:
        raise PublicQueryAmountError("Shared counter results require their ordered placement and damage")
    placement, _, damage = effects
    groups = damage.get("groups")
    if (placement.get("op") != "place_counters" or placement.get("card") != "$source.zone_object"
            or placement.get("counter") != amount.counter_name
            or damage.get("op") != "damage_fixed_set" or damage.get("source") != "$source"
            or not isinstance(groups, (list, tuple))
            or tuple(groups) != (PlayerDamageGroup(PlayerDamageRelation.ALL).to_dict(),)
            or damage.get("amount") != effect["token"]["quantity"]):
        raise PublicQueryAmountError("Token creation and damage must share their original source counter count")
    return {**effect, "token": {**effect["token"], "quantity": 2}}


def scalar_amount_shape_context(effects, mechanics):
    """Project only validated result slots, retaining the original fixed owner."""
    from ..scalar_effect_amount_model import PAID_SACRIFICE_MANA_VALUE_MECHANIC
    from ..rules.source_death_legendary_counters import MECHANIC as DEATH_COUNTER_SET_MECHANIC, source_death_legendary_counter_projection

    if DEATH_COUNTER_SET_MECHANIC in mechanics:
        fixed = source_death_legendary_counter_projection(effects[0]) if len(effects) == 1 else None
        return ((fixed,), set(mechanics) - {SCALAR_AMOUNT_MECHANIC, "declared-effect-amount"}) if fixed is not None else None

    from ..counter_placement_sets import (
        source_power_combat_counter_sequence_projection, uses_source_power_combat_counter_set,
    )

    if any(uses_source_power_combat_counter_set(effect) for effect in effects):
        try:
            fixed = source_power_combat_counter_sequence_projection(effects)
        except (TypeError, ValueError):
            return None
        return fixed, set(mechanics) - {SCALAR_AMOUNT_MECHANIC, "declared-effect-amount"}
    if len(effects) == 1 and effects[0].get("op") == "place_player_counters":
        from ..rules.event_player_result_shapes import combat_damage_energy_fixed_projection

        try:
            fixed_energy = combat_damage_energy_fixed_projection(effects[0])
        except ValueError:
            return None
        if fixed_energy is not None:
            return (fixed_energy,), set(mechanics) - {SCALAR_AMOUNT_MECHANIC}

    count = 0
    def project(value, operation, path):
        nonlocal count
        if not path and operation == "create_distributed_tokens":
            projected = _shared_counter_token_projection(value, effects)
            if projected is not None:
                count += 1
                return projected
        if isinstance(value, Mapping) and value.get('op') == 'mana' and isinstance(value.get('amount'), Mapping):
            if set(value) != {'op', 'player', 'color', 'amount', 'source'}:
                raise PublicQueryAmountError('A scalar mana result requires an unrestricted single color')
        if isinstance(value,Mapping) and value.get('op')=='offer_optional_effect':
            children=value.get('effects')
            if set(value)!={'op','player','effects'} or value.get('player')!='$controller' or not isinstance(children,(list,tuple)) or len(children)!=1 or not isinstance(children[0],Mapping):
                raise PublicQueryAmountError('Scalar optional results require one closed controller child')
            return {**value,'effects':type(children)(project(child,str(child.get('op') or ''),()) for child in children)}
        if isinstance(value, Mapping) and value.get("kind") == SCALAR_AMOUNT_KIND:
            spec = ScalarEffectAmountSpec.from_dict(value)
            if spec.origin is ScalarAmountOrigin.UPKEEP_HAND_DIFFERENCE:
                from ..rules.scheduled_player_shapes import SCHEDULED_PLAYER_MECHANIC
                amount_slots = {("damage", ("amount",)), ("life", ("delta",))}
                if SCHEDULED_PLAYER_MECHANIC not in mechanics or (operation, path) not in amount_slots:
                    raise PublicQueryAmountError("Upkeep hand difference requires its scheduled damage or life slot")
            elif spec.origin is ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE:
                if not _graveyard_target_life_slot(operation, path, effects):
                    raise PublicQueryAmountError("Graveyard-target mana value requires its exact life-result slot")
            elif spec.origin is ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE:
                if PAID_SACRIFICE_MANA_VALUE_MECHANIC not in mechanics or (operation, path) not in {
                    ('draw', ('count',)), ('life', ('delta',)),
                    ('place_counters', ('amount',)), ('mana', ('amount',)),
                    ('apply_source_characteristics_until_end_of_turn', ('power',)),
                }:
                    raise PublicQueryAmountError('Paid sacrifice mana value is outside its closed result slots')
            elif spec.aggregate is not None and spec.aggregate.schema_version == 3:
                if ((operation, path) != ("damage_each_opponent", ("amount",))
                        or "cr-120-damage" not in mechanics):
                    raise PublicQueryAmountError("Other permanent mana value requires the complete opponent damage slot")
            elif not _result_slot(operation, path,
                                  cast_event_counter_targets=spec.origin is ScalarAmountOrigin.CAST_SPELL_MANA_VALUE):
                raise PublicQueryAmountError("Scalar amount is outside a result slot")
            count += 1
            fixed = 2 * spec.coefficient
            return str(fixed) if path in {("characteristics", "power"), ("characteristics", "toughness")} else fixed
        if isinstance(value, Mapping):
            return {key: project(child, operation, (*path, key)) for key, child in value.items()}
        if isinstance(value, (tuple, list)):
            return type(value)(project(child, operation, path) for child in value)
        return deepcopy(value)
    try:
        fixed = tuple(project(effect, str(effect.get("op") or ""), ()) for effect in effects)
    except PublicQueryAmountError:
        return None
    if not count:
        return None
    from ..scalar_effect_amount_model import PAID_SACRIFICE_STAT_MECHANIC, TARGET_HAND_COUNT_MECHANIC
    from ..activation_paid_characteristic_model import ACTIVATION_PAID_STAT_MECHANIC
    from ..multikicker_result_amounts import MULTIKICKER_AMOUNT_MECHANIC
    from ..mana_spent_amounts import MANA_COLOR_AMOUNT_MECHANIC
    from ..cast_event_amounts import CAST_COLOR_COUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC
    return fixed, set(mechanics) - {
        SCALAR_AMOUNT_MECHANIC, "declared-effect-amount", TARGET_HAND_COUNT_MECHANIC,
        MULTIKICKER_AMOUNT_MECHANIC, MANA_COLOR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC, CAST_COLOR_COUNT_MECHANIC,
        PAID_SACRIFICE_STAT_MECHANIC, PAID_SACRIFICE_MANA_VALUE_MECHANIC,
        ACTIVATION_PAID_STAT_MECHANIC,
    }
