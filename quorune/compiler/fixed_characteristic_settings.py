from __future__ import annotations

"""Closed static setting grammar over the existing public and attachment queries."""

from . import regex_working_set as re

from ..characteristic_fragments import CharacteristicQuantityScope
from ..continuous_conditions import FixedPublicStateConditionKind
from ..object_predicate import ObjectQuerySpec
from ..creature_subtypes import CREATURE_SUBTYPES
from .continuous_templates import (
    _CARD_TYPE_WORDS,
    _attached_modifier, _attached_definition, _add_attached_type_phrase, _grant_attached_abilities,
    _attached_ability_capabilities,_attached_abilities,
)
from .descriptor_template_common import descriptor_envelope
from ..creature_subtypes import canonical_creature_subtype_surface
from .public_state_queries import fixed_characteristic_battlefield_query_subject, fixed_public_state_parts
from ..rules.source_references import SourceReferenceSpec


SETTING_HANDLER = "continuous.characteristics.fixed-public-setting.v1"
SETTING_CAPABILITY = "continuous.characteristics.fixed_public_setting"
_COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


def _definition(modifier, text, *, addition):
    singular = text.casefold().removesuffix("s")
    if addition and singular in _CARD_TYPE_WORDS:
        text = singular
    words = text.split()
    normalized = []
    for word in words:
        subtype = canonical_creature_subtype_surface(word)
        normalized.append(subtype.title() if subtype is not None else word)
    if not _attached_definition(modifier, " ".join(normalized), addition=addition):
        return False
    # CR 205.1b: becoming an artifact creature retains other card types.
    if {'artifact', 'creature'} <= {word.casefold() for word in words}:
        modifier['type_operations'] = [
            {**op, 'op': 'add_types'} if op['field'] == 'card_types' and op['op'] == 'set_types' else op
            for op in modifier['type_operations']
        ]
    operations=[]
    for operation in modifier['type_operations']:
        if operation['op']=='set_types' and operation['field']=='subtypes':
            operations.append({'op':'remove_types','field':'subtypes','values':sorted(value.title() for value in CREATURE_SUBTYPES)})
            operations.append({**operation,'op':'add_types'})
        else:
            operations.append(operation)
    modifier['type_operations']=operations
    return not any(op["field"] == "subtypes" and any(v.casefold() in {"plains", "island", "swamp", "mountain", "forest"} for v in op["values"]) for op in modifier["type_operations"])


def _creature_type_bonus_body(modifier, body, condition):
    """Separate the layer-four subtype phrase from its layer-seven stat modifier."""
    match = re.fullmatch(r"(gets [+-]\d+/[+-]\d+) and is (all creature types)", body, re.I)
    if not match:
        return body
    if (condition is None or condition.kind is not FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST
            or condition.quantity is None or condition.quantity.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or condition.quantity.query != ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), token=False)):
        return None
    # Consume the whole phrase before the ordinary definition parser separates card types.
    return match[1] if _add_attached_type_phrase(modifier, match[2], addition=True) else None


def _setting_part(modifier, part):
    part = part.strip().removeprefix("and ")
    part = re.sub(r"^(?:have|are|lose|get)\b", lambda m: {"have": "has", "are": "is", "lose": "loses", "get": "gets"}[m[0].casefold()], part, flags=re.I)
    base = re.fullmatch(r"has base power and toughness (-?\d+)/(-?\d+)", part, re.I)
    if base:
        if modifier['base_power'] is not None:
            return False
        modifier.update(base_power=int(base[1]), base_toughness=int(base[2]))
        return True
    delta = re.fullmatch(r"gets ([+-]\d+)/([+-]\d+)", part, re.I)
    if delta:
        modifier['power'] += int(delta[1])
        modifier['toughness'] += int(delta[2])
        return True
    if re.fullmatch(r"loses all(?: other)? abilities", part, re.I):
        if modifier['remove_all_abilities']:
            return False
        modifier["remove_all_abilities"] = True
        return True
    removed=re.fullmatch(r'loses (.+)',part,re.I)
    if removed:
        from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
        abilities=_attached_abilities(removed[1])
        if abilities is None or any(value not in FIXED_CHARACTERISTIC_KEYWORDS for value in abilities):
            return False
        if set(abilities).intersection(modifier['remove_abilities']):
            return False
        modifier['remove_abilities'].extend(abilities)
        return True
    abilities = re.fullmatch(r"has (.+)", part, re.I)
    if abilities:
        return _grant_attached_abilities(modifier, abilities[1])
    definition = re.fullmatch(r"is (?P<value>.+?)(?P<addition> in addition to (?:its|their) other (?P<family>(?:colors and )?types|colors|creature types))?", part, re.I)
    if definition:
        addition = definition['addition'] is not None
        value = definition['value']
        if definition['family'] is not None and definition['family'].casefold()=='creature types':
            subtype=canonical_creature_subtype_surface(re.sub(r'^(?:a|an)\s+','',value,flags=re.I))
            if subtype is None:return False
            modifier['type_operations'].append({'op':'add_types','field':'subtypes','values':[subtype.title()]})
            return True
        if value.casefold()=='all colors':
            if addition:return False
            modifier['color_operations'].append({'op':'set_colors','values':['W','U','B','R','G']});return True
        if value.casefold() == "colorless":
            modifier["color_operations"].append({"op": "remove_all_colors"})
            return True
        if value.casefold() in _COLORS:
            modifier["color_operations"].append({"op": "add_colors" if addition else "set_colors", "values": [_COLORS[value.casefold()]]})
            return True
        base_definition = re.fullmatch(r"(.+?) with base power and toughness (-?\d+)/(-?\d+)", value, re.I)
        if base_definition:
            if modifier['base_power'] is not None:
                return False
            modifier.update(base_power=int(base_definition[2]), base_toughness=int(base_definition[3]))
            value = base_definition[1]
        return _definition(modifier, value, addition=addition)
    return False


def nonowner_creature_modifier_handler(text):
    match = re.fullmatch(
        r"Each creature you control but don['’]t own (?P<stats>gets [+-]\d+/[+-]\d+), "
        r"(?P<abilities>has [^,]+), and (?P<type>is (?:a|an) .+? in addition to its other (?:creature )?types)\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    from ..semantic_runtime.fixed_characteristic_settings import NonownerCreatureModifierHandler

    modifier = _attached_modifier()
    if not all(_setting_part(modifier, match[key]) for key in ("stats","abilities","type")):
        return None
    handler = NonownerCreatureModifierHandler()
    descriptor = {
        "handler_id":handler.handler_id,"schema_version":handler.schema_version,"event":handler.event,
        "predicate":ObjectQuerySpec(zones=("battlefield",),types_all=("creature",),
                                    controlled_by_nonowner=True).to_dict(),
        "modifier":modifier,
    }
    try:
        required = handler.required_capabilities(descriptor)
    except (TypeError,ValueError):
        return None
    return "static-nonowner-creature-modifier-v1", descriptor, required


def fixed_opponent_base_toughness_handler(text: str):
    match = re.fullmatch(r"Creatures your opponents control have base toughness (-?[0-9]+)\.?", text.strip(), re.I)
    if match is None:
        return None
    from ..semantic_runtime.fixed_characteristic_settings import FixedOpponentBaseToughnessHandler

    owner = FixedOpponentBaseToughnessHandler()
    descriptor = {
        "handler_id": owner.handler_id, "schema_version": owner.schema_version, "event": owner.event,
        "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
        "toughness": int(match[1]),
    }
    owner.validate(descriptor)
    return "static-fixed-opponent-base-toughness-v1", descriptor, owner.capability_dependencies


_AURA_BAND_COUNTS = "one two three four five six seven eight nine ten".split()
_AURA_BAND_NUMBER = "|".join((*_AURA_BAND_COUNTS, r"[1-9][0-9]*"))
_AURA_COUNT_SETTING = re.compile(
    rf"As long as this creature is enchanted by (?:exactly (?P<exact>{_AURA_BAND_NUMBER})"
    rf"|(?P<minimum>{_AURA_BAND_NUMBER}) or more) (?P<auras>Auras?), "
    r"it has base power and toughness (?P<stats>-?[0-9]+/-?[0-9]+)"
    r"(?:(?: and |, )(?P<abilities>.+?))?\.?$",
    re.IGNORECASE,
)


def _source_aura_count_setting(text):
    match = _AURA_COUNT_SETTING.fullmatch(text.strip())
    if match is None:
        return None
    count = (match["exact"] or match["minimum"]).casefold()
    amount = int(count) if count.isdecimal() else _AURA_BAND_COUNTS.index(count) + 1
    if (amount == 1) != (match["auras"].casefold() == "aura"):
        return None
    from ..semantic_runtime.fixed_characteristic_settings import (
        AuraCountCharacteristicSettingsHandler, attached_aura_count_setting_condition,
    )

    modifier = _attached_modifier()
    if not _setting_part(modifier, "has base power and toughness " + match["stats"]):
        return None
    if match["abilities"] and not _grant_attached_abilities(modifier, match["abilities"]):
        return None
    handler = AuraCountCharacteristicSettingsHandler()
    descriptor = {
        "handler_id": handler.handler_id,
        "schema_version": handler.schema_version,
        "event": handler.event,
        "target": {"kind": "source", "controller": None, "exclude_source": False,
                   "predicate": ObjectQuerySpec(zones=("battlefield",)).to_dict()},
        "modifier": modifier,
        "source_condition": attached_aura_count_setting_condition(amount, exact=match["exact"] is not None).to_dict(),
    }
    try:
        handler.validate(descriptor)
    except (TypeError, ValueError):
        return None
    capabilities = {*handler.capability_dependencies, *_attached_ability_capabilities(modifier["add_abilities"])}
    return "static-source-aura-count-setting-v3", descriptor, tuple(sorted(capabilities))


def _controlled_aura_receiver_setting(text):
    match = re.fullmatch(
        r"Other creatures you control that are enchanted by Auras you control have base power and "
        r"toughness (?P<stats>-?[0-9]+/-?[0-9]+) and have (?P<abilities>.+?)\.?$",
        text.strip(), re.IGNORECASE,
    )
    if match is None:
        return None
    from ..semantic_runtime.fixed_characteristic_settings import ControlledAuraRecipientSettingsHandler

    modifier = _attached_modifier()
    if not _setting_part(modifier, "has base power and toughness " + match["stats"]):
        return None
    if not _grant_attached_abilities(modifier, match["abilities"]):
        return None
    handler = ControlledAuraRecipientSettingsHandler()
    descriptor = {
        "handler_id": handler.handler_id,
        "schema_version": handler.schema_version,
        "event": handler.event,
        "target": {
            "kind": "fixed_query", "controller": "source_controller", "exclude_source": True,
            "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
        },
        "modifier": modifier,
    }
    try:
        handler.validate(descriptor)
    except (TypeError, ValueError):
        return None
    capabilities = {*handler.capability_dependencies, *_attached_ability_capabilities(modifier["add_abilities"])}
    return "static-controlled-aura-recipient-setting-v1", descriptor, tuple(sorted(capabilities))


def fixed_characteristic_setting_handler(text: str, *, source_name: str | None = None):
    from ..native_rules import native

    snow_subject = {
        "enchanted land is snow.": "attached",
        "permanents with ice counters on them are snow.": "fixed_query",
    }.get(text.strip().casefold())
    if snow_subject is not None:
        from ..semantic_runtime.fixed_characteristic_settings import snow_supertype_setting_descriptor

        return "static-fixed-characteristic-setting-v1", snow_supertype_setting_descriptor(snow_subject), (SETTING_CAPABILITY,)
    if native.is_slime_counter_creature_settings_text(text):
        from ..semantic_runtime.fixed_characteristic_settings import slime_counter_creature_settings_descriptor

        return "static-slime-counter-creature-settings-v1", slime_counter_creature_settings_descriptor(), (SETTING_CAPABILITY,)
    aura_recipient = _controlled_aura_receiver_setting(text)
    if aura_recipient is not None:
        return aura_recipient
    aura_count = _source_aura_count_setting(text)
    if aura_count is not None:
        return aura_count
    opponent_toughness = fixed_opponent_base_toughness_handler(text)
    if opponent_toughness is not None:
        return opponent_toughness
    from .shared_type_quantities import shared_type_quantity_handler
    shared=shared_type_quantity_handler(text)
    if shared is not None:return shared
    from .recipient_modifiers import recipient_modifier_handler
    recipient=recipient_modifier_handler(text)
    if recipient is not None:return recipient
    from .live_modifier_quantities import quantified_public_modifier_handler
    quantified=quantified_public_modifier_handler(text, source_name=source_name)
    if quantified is not None:return quantified
    from .static_land_animation import static_land_animation_handler
    animation=static_land_animation_handler(text)
    if animation is not None:return animation
    source_condition = None
    if source_name is not None:
        # Source settings already apply only to the source's battlefield incarnation.
        from ..native_rules import native

        if native.is_battlefield_source_additional_land_text(text):
            text = "This creature is a land in addition to its other types."
        parsed = fixed_public_state_parts(text, source_name=source_name)
        if parsed is None:
            unless = re.fullmatch(
                rf"(?P<body>(?:This (?:creature|artifact|enchantment|permanent)|{SourceReferenceSpec(source_name).regex_pattern}) isn['’]t a creature) unless (?P<condition>you control .+ or more permanents you don['’]t own)\.?",
                text.strip(), re.I,
            )
            if unless:
                from dataclasses import replace
                from .public_state_queries import fixed_public_state_condition
                condition = fixed_public_state_condition(unless.group('condition'), source_name=source_name)
                if condition is None or condition.kind is not FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST:
                    return None
                parsed = (replace(condition, kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
                                  amount=condition.amount - 1), unless.group('body'))
        if parsed is not None:
            source_condition, text = parsed
            if re.fullmatch(rf"(?:This (?:creature|artifact|enchantment|permanent)|{SourceReferenceSpec(source_name).regex_pattern}) isn['’]t a creature\.?", text.strip(), re.I):
                from ..semantic_runtime.fixed_characteristic_settings import (
                    ConditionalCreatureTypeRemovalHandler, CREATURE_TYPE_REMOVAL_HANDLER, CREATURE_TYPE_REMOVAL_CAPABILITY,
                )
                descriptor = descriptor_envelope(
                    CREATURE_TYPE_REMOVAL_HANDLER,
                    'characteristics.evaluate',
                    source_condition=source_condition.to_dict(),
                )
                try:
                    ConditionalCreatureTypeRemovalHandler().validate(descriptor)
                except (TypeError, ValueError):
                    return None
                from ..characteristic_fragments import nonowner_control_quantity_capabilities
                return 'static-conditional-creature-type-removal-v1', descriptor, (
                    CREATURE_TYPE_REMOVAL_CAPABILITY,
                    *nonowner_control_quantity_capabilities(source_condition.quantity),
                )
            from ..semantic_runtime.fixed_characteristic_settings import validate_setting_condition
            try:
                validate_setting_condition(source_condition.to_dict())
            except (TypeError, ValueError):
                return None
            text = re.sub(r"^it(?:'s|’s)\b", "This permanent is", text, flags=re.I)
            text = re.sub(r'^it\b', 'This permanent', text, flags=re.I)
            if reordered := native.source_flying_knight_setting_type_first(text):
                text = reordered
    if re.search(r'"|\b(?:chosen|named|equal|each equal|every|land types|until|as long|if|during|goaded)\b', text, re.I):
        return None
    text = re.sub(r'\s+\([^()]*\)\.?$', '', text.strip()).removesuffix(".")
    match = re.fullmatch(r"(?P<subject>.+?) (?P<body>is .+|are .+|has base .+|have base .+|has .+? and is .+|loses .+|lose .+|gets .+|get .+)", text, re.I)
    if match is None:
        return None
    subject, body = match["subject"], match["body"]
    attached = re.fullmatch(r"(?:Enchanted|Equipped) (artifact|battle|creature|enchantment|land|permanent|planeswalker)", subject, re.I)
    turn_vehicle = (
        subject.casefold() == "this vehicle" and body.casefold() == "is an artifact creature"
        and source_condition is not None and source_condition.kind in {
            FixedPublicStateConditionKind.CONTROLLER_TURN, FixedPublicStateConditionKind.OTHER_TURN,
        }
    )
    source = turn_vehicle or source_name is not None and re.fullmatch(
        rf'(?:This (?:creature|artifact|permanent)|{SourceReferenceSpec(source_name).regex_pattern})', subject, re.I
    )
    if source and re.fullmatch(r'is all colors',body,re.I):return None
    if source:
        target = {'kind': 'source', 'controller': None,
                  'predicate': ObjectQuerySpec(zones=('battlefield',)).to_dict(), 'exclude_source': False}
    elif attached:
        kind = attached[1].casefold()
        predicate = ObjectQuerySpec(zones=("battlefield",), types_all=() if kind == "permanent" else (kind,))
        target = {"kind": "attached", "controller": None, "predicate": predicate.to_dict(), "exclude_source": False}
    else:
        distributive=re.fullmatch(r'(?:Each (?P<quality>nonland )?permanent|All (?P<all_quality>nonland )?permanents)(?P<controller> you control| your opponents control)?',subject,re.I)
        query_subject=((distributive['quality'] or distributive['all_quality'] or '')+'permanents'+(distributive['controller'] or '')) if distributive is not None else subject
        parsed = fixed_characteristic_battlefield_query_subject(query_subject)
        if parsed is None:
            return None
        relation, predicate, exclude = parsed
        target = {"kind": "fixed_query", "controller": relation, "predicate": predicate.to_dict(), "exclude_source": exclude}
    # A fixed P/T creature definition is a type change plus layer-7b setting.
    creature_definition = re.fullmatch(r'is (?:a |an )?(-?\d+)/(-?\d+) (.+?)(?: with (.+))?', body, re.I)
    if creature_definition is not None:
        body = (f'is {creature_definition[3]} with base power and toughness '
                f'{creature_definition[1]}/{creature_definition[2]}')
        if creature_definition[4]:
            body += ' and has ' + creature_definition[4]
    modifier = _attached_modifier()
    if source and subject.casefold() == "this creature":
        body = _creature_type_bonus_body(modifier, body, source_condition)
        if body is None:
            return None
    parts = re.split(r",\s*(?:and )?| and (?=(?:are|is|have|has|lose|loses|get|gets)\b)", body, flags=re.I)
    removes=[part for part in parts if re.fullmatch(r'(?:and )?(?:lose|loses) all(?: other)? abilities',part.strip(),re.I)]
    if len(removes)>1 or (removes and re.search(r'\b(?:have|has) (?!base )',body,re.I) and not re.search(r'\b(?:lose|loses) all other abilities\b',body,re.I)):
        return None
    if not all(_setting_part(modifier, part) for part in parts):
        return None
    if attached is None and not any((modifier['type_operations'], modifier['color_operations'],
                                     modifier['base_power'] is not None, modifier['remove_all_abilities'],modifier['remove_abilities'])):
        return None
    version = 2 if source or source_condition else 1
    descriptor={"handler_id":'continuous.characteristics.fixed-public-setting.v2' if version == 2 else SETTING_HANDLER,
        "schema_version":version,
        "event":"characteristics.evaluate","target":target,"modifier":modifier}
    if descriptor['schema_version'] == 2:
        descriptor['source_condition'] = source_condition.to_dict() if source_condition is not None else None
    from ..semantic_runtime.fixed_characteristic_settings import FixedCharacteristicSettingsHandler, ConditionalCharacteristicSettingsHandler
    try:
        (ConditionalCharacteristicSettingsHandler() if version == 2 else FixedCharacteristicSettingsHandler()).validate(descriptor)
    except (TypeError,ValueError):
        return None
    return ("static-fixed-characteristic-setting-v2" if descriptor['schema_version'] == 2 else "static-fixed-characteristic-setting-v1",
        descriptor, tuple(sorted({SETTING_CAPABILITY, *_attached_ability_capabilities((*modifier["add_abilities"],*modifier["remove_abilities"])),
        *(('state_query.commander.designation',) if target['predicate'].get('commander') is True else ()),
        *(('continuous.characteristics.fixed_public_state',) if version == 2 else ())})))
