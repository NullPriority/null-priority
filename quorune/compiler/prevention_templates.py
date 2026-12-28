from __future__ import annotations

from . import regex_working_set as re
from typing import Any, Mapping

from ..damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from ..object_query import (
    ObjectQuerySpec,
    validate_chosen_damage_source_predicate,
)
from ..rules.source_references import SourceReferenceSpec
from ..rules.capabilities import capability_dependencies_for_node
from ..semantics import SemanticProgram
from .fixed_all_damage_prevention import (
    fixed_all_damage_prevention_scope_descriptor,
    fixed_all_damage_prevention_specs,
    fixed_all_damage_prevention_target_schema,
)


PreventionTemplate = tuple[
    str,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
]
PreventionTriggerTemplate = tuple[
    str,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
    Mapping[str, Any],
]


_DYNAMIC_AMOUNT_TOKEN = chr(120)
_LIFE_CAPTURE = "".join(("li", "fe"))
_SUBJECT_PATTERN = (
    r"any target|target creature(?: you control)?|"
    r"target artifact creature|target legendary creature|"
    r"target player or planeswalker|you"
)
_SOURCE_QUALIFIER_PATTERN = (
    r"white|blue|black|red|green|black or red|artifact|land|creature|"
    r"legendary"
)
_COLOR_CODES = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def _target_schema(phrase: str) -> Mapping[str, Any] | None:
    normalized = phrase.casefold()
    if normalized == "you":
        return None
    if normalized == "any target":
        return {
            "zones": ["player", "battlefield"],
            "categories": ["player", "permanent"],
            "predicate": "damageable",
            "count": 1,
        }
    if normalized == "target player or planeswalker":
        return {
            "zones": ["player", "battlefield"],
            "categories": ["player", "permanent"],
            "predicate": "player_or_planeswalker",
            "count": 1,
        }
    if normalized in {
        "target creature",
        "target creature you control",
        "target artifact creature",
        "target legendary creature",
    }:
        schema: dict[str, Any] = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_all": ["creature"],
            "count": 1,
        }
        if normalized == "target artifact creature":
            schema["types_all"] = ["artifact", "creature"]
        if normalized == "target creature you control":
            schema["controller"] = "you"
        if normalized == "target legendary creature":
            schema["supertypes_any"] = ["legendary"]
        return schema
    return None


def _amount_value(raw: str) -> int | str:
    return "$x" if raw.casefold() == _DYNAMIC_AMOUNT_TOKEN else int(raw)


def _shield(
    *,
    amount: int | str,
    subject: str,
    aftermath: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    value: dict[str, Any] = {
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "subject": "$controller" if subject == "you" else "$target.0",
        "mode": "amount",
        "amount": amount,
        "duration": "until_end_of_turn",
    }
    if aftermath:
        value["aftermath"] = aftermath
    return value


def _rules(
    target_schema: Mapping[str, Any] | None,
    *extra: str,
) -> tuple[str, ...]:
    return (
        "cr-615-prevention-effects",
        *extra,
        *(("cr-115-targets",) if target_schema is not None else ()),
    )


def _source_predicate(qualifier: str | None) -> ObjectQuerySpec:
    normalized = " ".join(str(qualifier or "").casefold().split())
    if not normalized:
        return validate_chosen_damage_source_predicate(
            ObjectQuerySpec(
                zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
                known_to_actor=True,
            )
        )
    color_words = normalized.split(" or ")
    if all(word in _COLOR_CODES for word in color_words):
        return validate_chosen_damage_source_predicate(
            ObjectQuerySpec(
                zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
                colors_any=tuple(_COLOR_CODES[word] for word in color_words),
                known_to_actor=True,
            )
        )
    return validate_chosen_damage_source_predicate(
        ObjectQuerySpec(
            zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
            types_all=(
                (normalized,)
                if normalized in {"artifact", "land", "creature"}
                else ()
            ),
            supertypes_all=(
                ("legendary",) if normalized == "legendary" else ()
            ),
            known_to_actor=True,
        )
    )


def _chosen_source_effect(
    *,
    shield: Mapping[str, Any],
    qualifier: str | None,
) -> dict[str, Any]:
    return {
        "op": "choose_damage_source",
        "prompt": "Choose the source whose damage will be prevented.",
        "source_predicate": _source_predicate(qualifier).to_dict(),
        "shield": dict(shield),
    }


def _chosen_source_next_instance(
    normalized: str,
) -> PreventionTemplate | None:
    shadow=re.fullmatch(r'the next time a creature of your choice with shadow would deal damage to you '
        r'this turn, prevent that damage\.?',normalized,re.I)
    if shadow is not None:
        effect=_chosen_source_effect(shield={'op':'create_damage_prevention_shield','source':'$source',
            'subject':'$controller','mode':'next_instance','duration':'until_end_of_turn'},qualifier=None)
        effect['source_predicate']=validate_chosen_damage_source_predicate(ObjectQuerySpec(
            zones=REPRESENTED_DAMAGE_SOURCE_ZONES,types_all=('creature',),keywords_all=('shadow',),known_to_actor=True)).to_dict()
        return ('damage-prevention-chosen-shadow-source-v1',(effect,),None,_rules(None))
    designation=re.fullmatch(r'the next time (?P<source>a source of your choice of the chosen color|a creature of the chosen type) '
        r'would deal damage to you this turn, prevent that damage\.?',normalized,re.I)
    if designation is not None:
        from ..designation_prevention import DESIGNATION_PREDICATE_KIND, DESIGNATION_SCOPE_KIND
        kind='color' if 'color' in designation['source'].casefold() else 'creature_type'
        if kind=='creature_type':
            return ('damage-prevention-entry-type-scope-v1',({
                'op':'create_damage_prevention_shield','source':'$source','subject':'$controller',
                'mode':'next_instance','duration':'until_end_of_turn',
                'scope':{'kind':DESIGNATION_SCOPE_KIND,'schema_version':1,'designation':kind},
            },),None,_rules(None))
        return ('damage-prevention-entry-designation-source-v1',({
            'op':'choose_damage_source','prompt':'Choose the source whose damage will be prevented.',
            'source_predicate':{'kind':DESIGNATION_PREDICATE_KIND,'schema_version':1,'designation':kind},
            'shield':{'op':'create_damage_prevention_shield','source':'$source','subject':'$controller',
                'mode':'next_instance','duration':'until_end_of_turn'},
        },),None,_rules(None))
    match = re.fullmatch(
        rf"the next time an? (?:(?P<qualifier>{_SOURCE_QUALIFIER_PATTERN}) )?"
        r"source of your choice would deal damage"
        rf"(?: to (?P<subject>{_SUBJECT_PATTERN}))? this turn, prevent "
        r"(?:that|the) damage\.?",
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return None
    subject = str(match.group("subject") or "").casefold()
    target_schema = _target_schema(subject) if subject else None
    shield = {
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "subject": (
            "$controller"
            if subject == "you"
            else ("$target.0" if subject else "*")
        ),
        "mode": "next_instance",
        "duration": "until_end_of_turn",
    }
    return (
        "damage-prevention-chosen-source-next-instance-v1",
        (
            _chosen_source_effect(
                shield=shield,
                qualifier=match.group("qualifier"),
            ),
        ),
        target_schema,
        _rules(target_schema),
    )


def _reflected_source_prevention(normalized, *, card_name):
    if not card_name or "is prevented this way" not in normalized.casefold():
        return None
    name = SourceReferenceSpec(card_name).regex_pattern
    if re.fullmatch(
        r"Prevent all damage that would be dealt to you and planeswalkers you control this turn "
        r"by sources you don['’]t control\. If damage from a creature source is prevented this way, "
        rf"{name} deals that much damage to that creature\. If damage from a noncreature source "
        rf"is prevented this way, {name} deals that much damage to the source['’]s controller[.]?",
        normalized, re.I,
    ) is None:
        return None
    from ..rules.prevention_component_shapes import reflected_source_prevention_effects

    return "fixed-source-reflection-v2", reflected_source_prevention_effects(), None, _rules(None)


def _chosen_source_damage_aftermath(
    normalized: str,
) -> PreventionTemplate | None:
    if "prevent that damage" not in normalized.casefold():
        return None
    match = re.fullmatch(
        r"the next time a source of your choice would deal damage to you "
        r"this turn, prevent that damage\. if damage is prevented this way, "
        r"(?P<source>[a-z0-9'’, -]+) deals that much damage to that source's "
        r"controller\.?",
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return None
    shield = {
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "subject": "$controller",
        "mode": "next_instance",
        "duration": "until_end_of_turn",
        "aftermath": [
            {
                "kind": "deal_damage",
                "source": "$source",
                "recipient": None,
                "recipient_kind": "prevented_source_controller",
                "per_prevented": 1,
                "fixed_amount": 0,
            }
        ],
    }
    return (
        "damage-prevention-source-controller-aftermath-v1",
        (_chosen_source_effect(shield=shield, qualifier=None),),
        None,
        _rules(None),
    )


def _chosen_source_triggered_damage_and_draw(
    normalized: str,
    *,
    card_name: str | None = None,
) -> PreventionTemplate | None:
    match = re.fullmatch(
        r"the next time a source of your choice would deal damage to you "
        r"this turn, prevent that damage\. when damage is prevented this way, "
        r"(?P<source>[a-z0-9'’, -]+) deals that much damage to that source's "
        r"controller and you draw that many cards?\.?",
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return None
    if card_name is not None and not SourceReferenceSpec(card_name).matches(
        match.group("source")
    ):
        return None
    shield = {
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "subject": "$controller",
        "mode": "next_instance",
        "duration": "until_end_of_turn",
        "triggered_ability": {
            "source": "$source",
            "label": "When damage is prevented this way",
            "target_schema": {},
            "results": [
                {
                    "kind": "deal_damage",
                    "source": "$source",
                    "recipient_kind": "prevented_source_controller",
                    "per_prevented": 1,
                    "fixed_amount": 0,
                },
                {
                    "kind": "draw_cards",
                    "player": "$controller",
                    "per_prevented": 1,
                    "fixed_amount": 0,
                    "private": True,
                },
            ],
        },
    }
    return (
        "damage-prevention-triggered-damage-draw-v1",
        (_chosen_source_effect(shield=shield, qualifier=None),),
        None,
        _rules(None, "cr-120-damage", "cr-121-drawing-a-card"),
    )


def _chosen_source_all_damage(
    normalized: str,
) -> PreventionTemplate | None:
    dealt_to = re.fullmatch(
        rf"prevent all damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) this turn by an? "
        rf"(?:(?P<qualifier>{_SOURCE_QUALIFIER_PATTERN}) )?"
        r"source of your choice\.?",
        normalized,
        re.IGNORECASE,
    )
    source_deals = re.fullmatch(
        rf"prevent all damage an? "
        rf"(?:(?P<qualifier>{_SOURCE_QUALIFIER_PATTERN}) )?"
        r"source of your choice would deal"
        rf"(?: to (?P<subject>{_SUBJECT_PATTERN}))? this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    match = dealt_to or source_deals
    if not match:
        return None
    subject = str(match.group("subject") or "").casefold()
    target_schema = _target_schema(subject) if subject else None
    shield = {
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "subject": (
            "$controller"
            if subject == "you"
            else ("$target.0" if subject else "*")
        ),
        "mode": "all",
        "duration": "until_end_of_turn",
    }
    return (
        "damage-prevention-chosen-source-all-v1",
        (
            _chosen_source_effect(
                shield=shield,
                qualifier=match.group("qualifier"),
            ),
        ),
        target_schema,
        _rules(target_schema),
    )


def _chosen_source_fixed_life(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        rf"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) this turn by a source of your choice\. "
        r"you gain (?P<life>\d+) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        subject = match.group("subject").casefold()
        target_schema = _target_schema(subject)
        shield = _shield(
            amount=_amount_value(match.group("amount")),
            subject=subject,
        )
        return (
            "damage-prevention-chosen-source-fixed-life-v2",
            (
                _chosen_source_effect(shield=shield, qualifier=None),
                {
                    "op": _LIFE_CAPTURE,
                    "player": "$controller",
                    "delta": int(match.group(_LIFE_CAPTURE)),
                    "source": "$source",
                    "cause": "spell_resolution",
                },
            ),
            target_schema,
            _rules(target_schema, "cr-119-life"),
        )
    return None


def _chosen_source_fixed_amount(
    normalized: str,
) -> PreventionTemplate | None:
    match = re.fullmatch(
        rf"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) this turn by an? "
        rf"(?:(?P<qualifier>{_SOURCE_QUALIFIER_PATTERN}) )?"
        r"source of your choice\.?",
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return None
    subject = match.group("subject").casefold()
    target_schema = _target_schema(subject)
    return (
        "damage-prevention-chosen-source-fixed-v1",
        (
            _chosen_source_effect(
                shield=_shield(
                    amount=_amount_value(match.group("amount")),
                    subject=subject,
                ),
                qualifier=match.group("qualifier"),
            ),
        ),
        target_schema,
        _rules(target_schema),
    )


def _scaled_life_aftermath(normalized: str) -> PreventionTemplate | None:
    if re.fullmatch(
        r"Prevent all damage that would be dealt by creatures this turn\. "
        r"You gain life equal to the damage prevented this way\.?", normalized, re.I,
    ):
        from ..rules.prevention_component_shapes import CREATURE_LIFE_TEMPLATE, creature_damage_life_effect

        return CREATURE_LIFE_TEMPLATE, (creature_damage_life_effect(),), None, _rules(None, "cr-119-life")
    match = re.fullmatch(
        rf"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) this turn\. you gain life equal to "
        r"the damage prevented this way\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        subject = match.group("subject").casefold()
        target_schema = _target_schema(subject)
        return (
            "damage-prevention-life-aftermath-v1",
            (
                _shield(
                    amount=_amount_value(match.group("amount")),
                    subject=subject,
                    aftermath=[
                        {
                            "kind": "gain_life",
                            "player": "$controller",
                            "per_prevented": 1,
                            "fixed_amount": 0,
                        }
                    ],
                ),
            ),
            target_schema,
            _rules(target_schema, "cr-119-life"),
        )
    return None


def _full_counter_aftermath(normalized: str) -> PreventionTemplate | None:
    if re.fullmatch(
        r"Choose target creature you control\. If damage would be dealt to that creature this turn, "
        r"prevent that damage and put that many \+1/\+1 counters on it[.]?", normalized, re.I,
    ) is None:
        return None
    from .direct_target import direct_permanent_target_spec
    from ..rules.prevention_component_shapes import TARGET_FULL_COUNTER_TEMPLATE, target_full_counter_aftermath_effect

    schema = direct_permanent_target_spec("target creature you control").to_target_schema()
    return TARGET_FULL_COUNTER_TEMPLATE, (target_full_counter_aftermath_effect(),), schema, _rules(schema, "cr-122-counters")


def _counter_aftermath(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        rf"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        rf"(?P<subject>target creature(?: you control)?) this turn\. for each "
        r"1 damage prevented this way, put a (?P<counter>\+\d+/\+\d+) counter "
        r"on that creature\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        subject = match.group("subject").casefold()
        return (
            "damage-prevention-counter-aftermath-v1",
            (
                _shield(
                    amount=_amount_value(match.group("amount")),
                    subject=subject,
                    aftermath=[
                        {
                            "kind": "place_counters",
                            "subject": "$target.0",
                            "counter_name": match.group("counter"),
                            "placing_player": "$controller",
                            "per_prevented": 1,
                            "fixed_amount": 0,
                        }
                    ],
                ),
            ),
            _target_schema(subject),
            _rules(_target_schema(subject), "cr-122-counters"),
        )
    return None


def _shared_color_creatures(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        r"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        r"target creature and each other creature that shares a color with it "
        r"this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        return (
            "damage-prevention-shared-color-creatures-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "selector": {
                        "kind": "shares_color_with",
                        "anchor": "$target.0",
                        "types_all": ["creature"],
                    },
                    "mode": "amount",
                    "amount": _amount_value(match.group("amount")),
                    "duration": "until_end_of_turn",
                },
            ),
            _target_schema("target creature"),
            ("cr-615-prevention-effects", "cr-115-targets"),
        )
    return None


def _ordinary_shield(normalized: str) -> PreventionTemplate | None:
    recipients = re.fullmatch(
        r'prevent the next (?P<amount>\d+) damage that would be dealt to '
        r'each creature and each player this turn\.?', normalized, re.IGNORECASE,
    )
    if recipients is not None and int(recipients['amount']) > 0:
        from ..prevention_recipient_sets import RECIPIENT_SET_KIND
        return ('damage-prevention-current-recipient-set-v1', ({
            'op': 'create_damage_prevention_shield', 'source': '$source',
            'subject': '*', 'mode': 'amount', 'amount': int(recipients['amount']),
            'duration': 'until_end_of_turn',
            'selector': {'kind': RECIPIENT_SET_KIND, 'schema_version': 1},
        },), None, _rules(None))
    match = re.fullmatch(
        r"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) "
        r"this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        subject = match.group("subject").casefold()
        target_schema = _target_schema(subject)
        return (
            "damage-prevention-fixed-shield-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": (
                        "$controller" if subject == "you" else "$target.0"
                    ),
                    "mode": "amount",
                    "amount": _amount_value(match.group("amount")),
                    "duration": "until_end_of_turn",
                },
            ),
            target_schema,
            _rules(target_schema),
        )
    return None


def _fixed_combat_shield(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        r"prevent the next (?P<amount>\d+|x) combat damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    subject = match.group("subject").casefold()
    target_schema = _target_schema(subject)
    return (
        "damage-prevention-fixed-combat-shield-v1",
        (
            {
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": (
                    "$controller" if subject == "you" else "$target.0"
                ),
                "mode": "amount",
                "amount": _amount_value(match.group("amount")),
                "duration": "until_end_of_turn",
                "damage_kind": "combat",
            },
        ),
        target_schema,
        _rules(target_schema),
    )


def _all_combat_damage(normalized: str) -> PreventionTemplate | None:
    if re.fullmatch(r"Prevent all combat damage that would be dealt by creatures other than target creature this turn\.?", normalized, re.I):
        from ..source_prevention import targeted_source_exclusion_effect

        schema = _target_schema("target creature")
        return ("combat-prevention-exempt-original-target-v1", (targeted_source_exclusion_effect(),), schema, _rules(schema))
    targeted=re.fullmatch(r'prevent all combat damage that would be dealt (?:this turn by creatures '
        r'(?P<first>target player|target opponent) controls|by creatures (?P<last>target player|target opponent) controls this turn)\.?',normalized,re.I)
    if targeted is not None:
        from ..rules.target_controller_prevention import targeted_controller_prevention_effect,player_target_schema,MECHANIC
        phrase=(targeted['first'] or targeted['last']).casefold()
        schema=player_target_schema('opponent' if phrase=='target opponent' else 'any')
        return ('target-player-controller-combat-prevention-v1',(targeted_controller_prevention_effect(),),schema,_rules(schema,MECHANIC))
    if re.fullmatch(
        r"prevent all combat damage that would be dealt this turn\.?",
        normalized,
        re.IGNORECASE,
    ):
        return (
            "damage-prevention-all-combat-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "mode": "all",
                    "duration": "until_end_of_turn",
                    "damage_kind": "combat",
                },
            ),
            None,
            _rules(None),
        )
    if re.fullmatch(
        r"prevent all combat damage that would be dealt to players this turn\.?",
        normalized,
        re.IGNORECASE,
    ):
        return (
            "damage-prevention-all-combat-to-players-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "mode": "all",
                    "duration": "until_end_of_turn",
                    "damage_kind": "combat",
                    "recipient_kind": "player",
                },
            ),
            None,
            _rules(None),
        )
    source_match = re.fullmatch(
        r"prevent all combat damage (?:(?:that would be dealt by )?target "
        r"creature(?: would deal)?) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if source_match is not None:
        target_schema = _target_schema("target creature")
        return (
            "damage-prevention-all-combat-by-target-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "chosen_source": "$target.0",
                    "source_predicate": _source_predicate("creature").to_dict(),
                    "mode": "all",
                    "duration": "until_end_of_turn",
                    "damage_kind": "combat",
                },
            ),
            target_schema,
            _rules(target_schema),
        )
    target_match = re.fullmatch(
        r"prevent all combat damage that would be dealt to target creature "
        r"this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if target_match is not None:
        target_schema = _target_schema("target creature")
        return (
            "damage-prevention-all-combat-to-target-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "$target.0",
                    "mode": "all",
                    "duration": "until_end_of_turn",
                    "damage_kind": "combat",
                },
            ),
            target_schema,
            _rules(target_schema),
        )
    self_match = re.fullmatch(
        r"prevent all combat damage that would be dealt to and dealt by this "
        r"(?:artifact|creature|permanent) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if self_match is None:
        return None
    common = {
        "op": "create_damage_prevention_shield",
        "source": "$source",
        "mode": "all",
        "duration": "until_end_of_turn",
        "damage_kind": "combat",
    }
    return (
        "damage-prevention-all-combat-to-from-self-v1",
        (
            {**common, "subject": "$source"},
            {**common, "subject": "*", "chosen_source": "$source",
             "source_predicate": _source_predicate(None).to_dict()},
        ),
        None,
        _rules(None),
    )


def _ordinary_all_damage(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        rf"prevent all damage that would be dealt to "
        rf"(?P<subject>{_SUBJECT_PATTERN}) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return None
    subject = match.group("subject").casefold()
    target_schema = _target_schema(subject)
    return (
        "damage-prevention-all-shield-v1",
        (
            {
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": (
                    "$controller" if subject == "you" else "$target.0"
                ),
                "mode": "all",
                "duration": "until_end_of_turn",
            },
        ),
        target_schema,
        _rules(target_schema),
    )


def _self_all_damage(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        r"prevent all damage that would be dealt to this "
        r"(?:artifact|creature|permanent) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    return (
        "damage-prevention-all-shield-self-v1",
        (
            {
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source",
                "mode": "all",
                "duration": "until_end_of_turn",
            },
        ),
        None,
        _rules(None),
    )


def _self_shield(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        r"prevent the next (?P<amount>\d+|x) damage that would be dealt to "
        r"(?:it|this (?:artifact|creature|permanent)) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        return (
            "damage-prevention-fixed-shield-self-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "$source",
                    "mode": "amount",
                    "amount": _amount_value(match.group("amount")),
                    "duration": "until_end_of_turn",
                },
            ),
            None,
            ("cr-615-prevention-effects",),
        )
    return None


def _source_shield(normalized: str) -> PreventionTemplate | None:
    match = re.fullmatch(
        r"prevent the next (?P<amount>\d+|x) damage that would be dealt by "
        r"this (?:artifact|creature|permanent) this turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        return (
            "damage-prevention-fixed-shield-source-v1",
            (
                {
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "chosen_source": "$source",
                    "mode": "amount",
                    "amount": _amount_value(match.group("amount")),
                    "duration": "until_end_of_turn",
                },
            ),
            None,
            ("cr-615-prevention-effects",),
        )
    return None


_PREVENTION_PRODUCTIONS = (
    _chosen_source_fixed_life,
    _chosen_source_fixed_amount,
    _chosen_source_damage_aftermath,
    _chosen_source_next_instance,
    _chosen_source_all_damage,
    _scaled_life_aftermath,
    _counter_aftermath,
    _full_counter_aftermath,
    _shared_color_creatures,
    _fixed_combat_shield,
    _all_combat_damage,
    _ordinary_shield,
    _ordinary_all_damage,
    _self_all_damage,
    _self_shield,
    _source_shield,
)


def _target_source_next_damage_life_result(text):
    if re.fullmatch(
        r"You gain life equal to target creature['’]s power\. The next time that creature would deal damage "
        r"this turn, prevent that damage[.]?",
        text, re.I,
    ) is None:
        return None
    from .direct_target import direct_permanent_target_spec
    from ..rules.prevention_component_shapes import target_source_next_damage_effects
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

    schema = direct_permanent_target_spec("target creature").to_target_schema()
    return "target-source-next-damage-life-v2", target_source_next_damage_effects(), schema, (
        *_rules(schema), "cr-119-life", SCALAR_AMOUNT_MECHANIC,
    )


def _target_source_next_damage_life_aftermath(normalized):
    if re.fullmatch(
        r"The next time target creature would deal damage this turn, prevent that damage\. "
        r"You gain life equal to the damage prevented this way[.]?",
        normalized, re.I,
    ) is None:
        return None
    from .direct_target import direct_permanent_target_spec
    from ..rules.prevention_component_shapes import target_source_next_damage_life_aftermath_effect

    schema = direct_permanent_target_spec("target creature").to_target_schema()
    return (
        "target-source-next-damage-life-aftermath-v1",
        (target_source_next_damage_life_aftermath_effect(),),
        schema,
        _rules(schema, "cr-119-life"),
    )


def _target_combat_mana_value_toughness_result(text):
    if re.fullmatch(
        r"Prevent all combat damage that would be dealt by target creature this turn\. "
        r"That creature gets \+0/\+X until end of turn, where X is its mana value[.]?",
        text, re.I,
    ) is None:
        return None
    from .direct_target import direct_permanent_target_spec
    from ..rules.prevention_component_shapes import TARGET_COMBAT_MANA_VALUE_TEMPLATE, target_combat_mana_value_effects
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

    schema = direct_permanent_target_spec("target creature").to_target_schema()
    return TARGET_COMBAT_MANA_VALUE_TEMPLATE, target_combat_mana_value_effects(), schema, (
        *_rules(schema), "cr-611-continuous-effects", SCALAR_AMOUNT_MECHANIC,
    )


def _targeted_damage_source_prevention(normalized):
    if result := (_target_source_next_damage_life_result(normalized)
                  or _target_source_next_damage_life_aftermath(normalized)
                  or _target_combat_mana_value_toughness_result(normalized)):
        return result
    recipient=re.fullmatch(r'prevent all damage that would be dealt to (?P<subject>target .+?) this turn\.?',normalized,re.I)
    if recipient is not None:
        from .direct_target import direct_permanent_target_spec
        target=direct_permanent_target_spec(recipient['subject'])
        if target is not None:
            schema=target.to_target_schema()
            return ('damage-prevention-target-recipient-identity-v1',({'op':'create_damage_prevention_shield',
                'source':'$source','subject':'$target.0','mode':'all','duration':'until_end_of_turn'},),schema,_rules(schema))
    match=re.fullmatch(r'prevent all damage target (?P<kind>creature|spell) would deal this turn\.?',normalized,re.I)
    if match is None:return None
    from .direct_target import direct_permanent_target_spec,stack_target_schema
    schema=(direct_permanent_target_spec('target creature').to_target_schema()
        if match['kind'].casefold()=='creature' else stack_target_schema(categories=('spell',)))
    return ('damage-prevention-target-source-identity-v1',({'op':'create_damage_prevention_shield',
        'source':'$source','subject':'*','chosen_source':'$target.0','mode':'all',
        'duration':'until_end_of_turn','source_predicate':_source_predicate(None).to_dict()},),schema,_rules(schema))


def _attached_recipient_prevention(normalized, source_attachment_relation):
    from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
    from ..attached_prevention_model import BOUND_SUBJECT_VERSION
    finite=re.fullmatch(r'prevent the next (?P<amount>\d+) damage that would be dealt to '
        r'(?P<relation>enchanted|equipped|fortified) creature this turn\.?',normalized,re.I)
    chosen=re.fullmatch(r'the next time a source of your choice would deal damage to '
        r'(?P<relation>enchanted|equipped|fortified) creature this turn, prevent that damage\.?',normalized,re.I)
    match=finite or chosen
    if match is None:return None
    relation={'enchanted':AttachmentReferenceKind.ENCHANTED,'equipped':AttachmentReferenceKind.EQUIPPED,
        'fortified':AttachmentReferenceKind.FORTIFIED}[match['relation'].casefold()]
    if source_attachment_relation is not relation:return None
    if finite is not None and int(finite['amount'])<1:return None
    shield={'op':'create_damage_prevention_shield','source':'$source',
        'subject':AttachmentReferenceSpec(relation,'creature',schema_version=2).to_dict(),BOUND_SUBJECT_VERSION:1,
        'mode':'amount' if finite is not None else 'next_instance','duration':'until_end_of_turn',
        **({'amount':int(finite['amount'])} if finite is not None else {})}
    effect=shield if finite is not None else _chosen_source_effect(shield=shield,qualifier=None)
    return ('damage-prevention-bound-attachment-v1',(effect,),None,_rules(None))


def _combat_token_aftermath(normalized):
    match = re.fullmatch(
        r"Prevent all combat damage that would be dealt to you this turn\. "
        r"For each 1 damage prevented this way, (?P<token>create .+ token(?: with [^.]+)?\.)",
        normalized, re.I,
    )
    if match is None:
        return None
    from .token_templates import fixed_token_creation_effect_template
    from ..fixed_token_production import fixed_token_effect_shape_is_closed
    from ..rules.prevention_component_shapes import (
        COMBAT_TOKEN_AFTERMATH_TEMPLATE, combat_token_aftermath_effect, decode_combat_token_aftermath,
    )

    token = fixed_token_creation_effect_template(match["token"])
    if (token is None or token.target_schema is not None or not fixed_token_effect_shape_is_closed(token.effect)
            or token.effect["quantity"] != 1 or "tapped" in token.effect):
        return None
    try:
        recipe = decode_combat_token_aftermath({
            "kind": "create_tokens", "schema_version": 1, "name": token.effect["name"],
            "characteristics": token.effect["characteristics"],
        })
    except (TypeError, ValueError):
        return None
    return (COMBAT_TOKEN_AFTERMATH_TEMPLATE, (combat_token_aftermath_effect(recipe),),
            None, _rules(None, *token.mechanics))


def fixed_prevention_effect_template(
    text: str,
    *,
    card_name: str | None = None,
    source_attachment_relation=None,
) -> PreventionTemplate | None:
    """Lower one closed finite CR 615 sentence through ordered productions."""

    normalized = " ".join(text.strip().split())
    if normalized.casefold() == (
        "prevent all combat damage that would be dealt to you and planeswalkers you control this turn. "
        "untap all attacking creatures and goad them. after this phase, there is an additional combat phase."
    ):
        from ..extra_combat_model import EXTRA_COMBAT_MECHANIC, protected_goad_combat_effects
        from ..goad_instruction import GOAD_MECHANIC

        return ("protected-attacker-goad-combat-v1", protected_goad_combat_effects(), None,
                (*_rules(None), EXTRA_COMBAT_MECHANIC, GOAD_MECHANIC))
    if token_aftermath := _combat_token_aftermath(normalized):
        return token_aftermath
    targeted_source=_targeted_damage_source_prevention(normalized)
    if targeted_source is not None:return targeted_source
    attached=_attached_recipient_prevention(normalized,source_attachment_relation)
    if attached is not None:return attached
    triggered = _chosen_source_triggered_damage_and_draw(
        normalized,
        card_name=card_name,
    )
    if triggered is not None:
        return triggered
    if reflected := _reflected_source_prevention(normalized, card_name=card_name):
        return reflected
    for production in _PREVENTION_PRODUCTIONS:
        result = production(normalized)
        if result is not None:
            return result
    if card_name:
        specs = fixed_all_damage_prevention_specs(
            normalized,
            card_name=card_name,
        )
        if specs is not None and all(
            spec.duration == "until_end_of_turn"
            and not spec.source_controller_turn_only
            and not spec.source.attached_identity
            and not spec.recipient.attached_identity
            for spec in specs
        ):
            target_schema = fixed_all_damage_prevention_target_schema(specs)
            return (
                "damage-prevention-fixed-all-scopes-v1",
                tuple(
                    {
                        "op": "create_damage_prevention_shield",
                        "source": "$source",
                        "subject": "*",
                        "mode": "all",
                        "duration": "until_end_of_turn",
                        "damage_kind": spec.damage_kind,
                        "scope": fixed_all_damage_prevention_scope_descriptor(
                            spec
                        ),
                        **(
                            {"application_group_id": "$stack"}
                            if spec.application_group is not None
                            else {}
                        ),
                    }
                    for spec in specs
                ),
                target_schema,
                _rules(target_schema),
            )
    return None


def prevention_trigger_effect_template(
    text: str,
    *,
    card_name: str | None = None,
) -> PreventionTriggerTemplate | None:
    """Lower closed CR 615.13 battlefield trigger wording."""

    normalized = " ".join(text.strip().split())
    if "is prevented" not in normalized.casefold():
        return None
    source_reference = (
        rf"(?:this (?:artifact|creature|enchantment|permanent)|"
        rf"{SourceReferenceSpec(card_name).regex_pattern})"
        if card_name
        else r"this (?:artifact|creature|enchantment|permanent)"
    )
    match = re.fullmatch(
        r"whenever damage that would be dealt to you is prevented, put that "
        rf"many (?P<counter>\+\d+/\+\d+) counters? on {source_reference}\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    return (
        "damage-prevented-self-counter-trigger-v1",
        (
            {
                "op": "counter",
                "card": "$source",
                "counter": match.group("counter"),
                "delta": "$context.prevented_amount",
                "source": "$source",
            },
        ),
        None,
        ("cr-615-prevention-effects", "cr-122-counters"),
        {
            "field": "affected_players",
            "op": "contains_any",
            "value": ["$source.controller"],
        },
    )


def is_closed_fixed_prevention_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one compiler-owned fixed damage-prevention instruction."""

    if "cr-615-prevention-effects" not in program.coverage:
        return False
    required = set(
        capability_dependencies_for_node(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
            cost_schema=program.cost_schema,
        )
    )
    return (
        "damage.prevention.persistent_amount" in required
        and required.issubset(program.capability_dependencies)
    )


__all__ = [
    "fixed_prevention_effect_template",
    "is_closed_fixed_prevention_program",
    "prevention_trigger_effect_template",
]
