from __future__ import annotations

"""Source-spanned all-zone type and color definitions."""

from . import regex_working_set as re
from ..all_colors import ALL_COLORS_CAPABILITY,ALL_COLORS_HANDLER,AllColorsCharacteristicDefinitionSpec
from ..ability_fragments import ability_fragment_to_dict
from ..rules.source_references import SourceReferenceSpec


def all_colors_definition_handler(text,*,source_name):
    subject=SourceReferenceSpec(source_name).regex_pattern
    if re.fullmatch(
        rf"(?:This creature|This permanent|{subject}) is all colors"
        r"(?:\. This ability doesn['’]t affect its color identity)?\.?",
        text.strip(), re.I,
    ) is None:
        return None
    descriptor={'handler_id':ALL_COLORS_HANDLER,'schema_version':1,'event':'continuous',
        'fragment':ability_fragment_to_dict(AllColorsCharacteristicDefinitionSpec())}
    return 'source-all-colors-characteristic-definition-v1',descriptor,(ALL_COLORS_CAPABILITY,)


def all_nonbasic_land_types_handler(text):
    from ..basic_land_types import (
        ALL_NONBASIC_LAND_TYPES_CAPABILITY, ALL_NONBASIC_LAND_TYPES_HANDLER, AllNonbasicLandTypesDefinitionSpec,
    )

    if text.strip().casefold() != "this land is every nonbasic land type.":
        return None
    descriptor = {"handler_id": ALL_NONBASIC_LAND_TYPES_HANDLER, "schema_version": 1, "event": "continuous",
                  "fragment": ability_fragment_to_dict(AllNonbasicLandTypesDefinitionSpec())}
    return "source-all-nonbasic-land-types-v1", descriptor, (ALL_NONBASIC_LAND_TYPES_CAPABILITY,)


def fixed_creature_subtypes_definition_handler(text: str, *, source_name: str):
    from ..characteristic_fragments import (
        FIXED_CREATURE_SUBTYPES_CAPABILITY, FIXED_CREATURE_SUBTYPES_HANDLER,
        CharacteristicFragmentError, FixedCreatureSubtypeDefinitionSpec,
    )
    from ..creature_subtypes import canonical_creature_subtype

    subject = SourceReferenceSpec(source_name).regex_pattern
    match = re.fullmatch(
        rf"(?:This creature|{subject}) is also (?:a|an) (?P<subtypes>[^.]+)\.",
        text.strip(),
        re.I,
    )
    if match is None or not re.search(r"\s+and\s+", match["subtypes"], re.I):
        return None
    terms = re.split(r",\s*(?:and\s+)?|\s+and\s+", match["subtypes"], flags=re.I)
    subtypes = [canonical_creature_subtype(term) for term in terms]
    if None in subtypes:
        return None
    values = tuple(sorted(subtypes))
    try:
        spec = FixedCreatureSubtypeDefinitionSpec(values)
    except CharacteristicFragmentError:
        return None
    descriptor = {
        "handler_id": FIXED_CREATURE_SUBTYPES_HANDLER,
        "schema_version": 1,
        "event": "continuous",
        "fragment": ability_fragment_to_dict(spec),
    }
    return "source-fixed-creature-subtypes-definition-v1", descriptor, (FIXED_CREATURE_SUBTYPES_CAPABILITY,)
