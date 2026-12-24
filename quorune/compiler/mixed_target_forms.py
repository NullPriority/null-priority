from __future__ import annotations

"""Closed mixed type/subtype leaves for the existing target-form model."""

from dataclasses import fields
from . import regex_working_set as re

from ..target_forms import TargetCharacteristicForm
from ..creature_subtypes import canonical_creature_subtype


# Here flying qualifies only the creature alternative, never the preceding types.
FLYING_CREATURE_ALTERNATIVES = {
    ", ".join((*types, "or creature with flying")): tuple(
        TargetCharacteristicForm(types_all=(kind,), keywords_all=("flying",) if kind == "creature" else ())
        for kind in sorted((*types, "creature"))
    )
    for types in (("artifact", "enchantment"), ("artifact", "battle", "enchantment"))
}


COLOR_CREATURE_ALTERNATIVES = {
    "land or nonblack creature": (
        TargetCharacteristicForm(types_all=("creature",), black=False),
        TargetCharacteristicForm(types_all=("land",)),
    ),
    "artifact creature or black creature": (
        TargetCharacteristicForm(types_all=("artifact", "creature")),
        TargetCharacteristicForm(types_all=("creature",), black=True),
    ),
}


def _leaf(term,card_types,noncreature_subtypes):
    if term == "nonbasic land":
        return TargetCharacteristicForm(types_all=("land",), supertypes_none=("basic",))
    if term in card_types:return TargetCharacteristicForm(types_all=(term,))
    if term in noncreature_subtypes or canonical_creature_subtype(term)==term:
        return TargetCharacteristicForm(subtypes_any=(term,))
    raise ValueError('Mixed target alternatives require known permanent types or subtypes')


def _ordered(forms):
    return tuple(sorted(forms, key=lambda form: (
        not bool(form.types_all), form.types_all or form.subtypes_any, form.supertypes_none, form.keywords_all,
    )))


def mixed_target_form_slug(form):
    if form.black is not None:
        return "black-creature" if form.black else "nonblack-creature"
    if len(form.types_all) > 1:
        return "-".join(form.types_all)
    if form.numeric_characteristic:
        return f"creature-with-power-at-least-{form.numeric_characteristic.value}"
    if form.keywords_all:
        return "creature-with-flying"
    if form.supertypes_none:
        return "nonbasic-land"
    return (form.types_all or form.subtypes_any)[0]


def _has_mixed_qualifications(forms):
    return any(form.types_all for form in forms) and any(form.subtypes_any or form.supertypes_none for form in forms)


def mixed_permanent_target_fields(phrase,*,card_types,noncreature_subtypes):
    if phrase in COLOR_CREATURE_ALTERNATIVES:
        return {"characteristic_forms_any": COLOR_CREATURE_ALTERNATIVES[phrase]}
    if phrase in FLYING_CREATURE_ALTERNATIVES:
        return {"characteristic_forms_any": FLYING_CREATURE_ALTERNATIVES[phrase]}
    term = r"(?:nonbasic land|[a-z][a-z'-]*)"
    if re.fullmatch(rf"{term}(?:, {term})*(?:,? or {term})", phrase) is None:
        return None
    terms=tuple(re.split(r', (?:or )?| or ',phrase))
    if not 2<=len(terms)<=4 or len(set(terms))!=len(terms):return None
    try:forms=tuple(_leaf(term,card_types,noncreature_subtypes) for term in terms)
    except ValueError:return None
    if not _has_mixed_qualifications(forms):
        return None
    return {'characteristic_forms_any':_ordered(forms)}


def canonicalize_mixed_direct_forms(spec,*,card_types,noncreature_subtypes):
    forms=spec.characteristic_forms_any
    if not forms:
        if type(forms) is not tuple:raise ValueError('Empty mixed target alternatives must be an immutable tuple')
        return
    if not isinstance(forms,(tuple,list)) or not 2<=len(forms)<=4:
        raise ValueError('Mixed target alternatives require two through four typed leaves')
    for form in forms:
        if not isinstance(form,TargetCharacteristicForm):raise ValueError('Mixed target leaves must be typed characteristic forms')
        if (form.keywords_all or form.numeric_characteristic or form.black is not None
                or form == COLOR_CREATURE_ALTERNATIVES["artifact creature or black creature"][0]):
            continue
        values=(*form.types_all,*form.subtypes_any,*form.supertypes_any)
        if len(values) != 1:
            raise ValueError("Mixed target leaves require one closed characteristic")
        term = "nonbasic land" if form.supertypes_none else values[0]
        if form != _leaf(term, card_types, noncreature_subtypes):
            raise ValueError("Mixed target leaf is outside the closed characteristic family")
    ordered = _ordered(forms)
    if any(form.black is not None or len(form.types_all) > 1 for form in forms):
        if ordered not in COLOR_CREATURE_ALTERNATIVES.values():
            raise ValueError("A color-qualified creature requires its exact printed alternative")
    elif any(form.numeric_characteristic for form in forms):
        if (tuple(form.types_all for form in ordered) != (("artifact",), ("creature",), ("enchantment",))
                or ordered[1].numeric_characteristic is None):
            raise ValueError("Only the creature alternative can carry a power requirement")
    elif any(form.keywords_all for form in forms):
        if ordered not in FLYING_CREATURE_ALTERNATIVES.values():
            raise ValueError("A Flying alternative requires the original artifact and enchantment alternatives")
    elif len(set(forms)) != len(forms) or not _has_mixed_qualifications(forms):
        raise ValueError("Mixed target alternatives require distinct typed leaves")
    shared={'characteristic_forms_any','controller_relation','source_exclusion'}
    if any(getattr(spec,item.name)!=item.default for item in fields(spec) if item.name not in shared):
        raise ValueError('Mixed target alternatives only share controller and source-exclusion scope')
    object.__setattr__(spec,'characteristic_forms_any',ordered)
