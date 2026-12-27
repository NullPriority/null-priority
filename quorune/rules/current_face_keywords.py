from __future__ import annotations

"""Current trusted face keywords, without runtime Oracle interpretation."""

from ..card_program_faces import program_matches_face
from ..day_night_model import (
    DAYBOUND_TEMPLATE_ID,
    NIGHTBOUND_TEMPLATE_ID,
    DayNightBoundMode,
    bound_program_mode,
)
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..landwalk import QUALIFIED_LANDWALK_KEYWORDS
from ..native_rules import native as _native
from ..qualified_hexproof import QUALIFIED_HEXPROOF_KEYWORDS, keyword_type_terms

_KNOWN_PRINTED_KEYWORDS = frozenset(str(value).casefold() for value in FIXED_CHARACTERISTIC_KEYWORDS) | {"protection"}
_BOUND_NAMES = frozenset(mode.value for mode in DayNightBoundMode)
_QUALIFIED_PRINTED_KEYWORDS = frozenset(QUALIFIED_LANDWALK_KEYWORDS) | QUALIFIED_HEXPROOF_KEYWORDS
_CANONICAL_KEYWORDS = {str(value).casefold(): str(value) for value in FIXED_CHARACTERISTIC_KEYWORDS}
_NATIVE_TABLES_CLS = getattr(_native, "PrintedFaceKeywordTables", None)
_NATIVE_TABLES = (
    _NATIVE_TABLES_CLS(
        sorted(_KNOWN_PRINTED_KEYWORDS),
        sorted(_BOUND_NAMES),
        sorted(_QUALIFIED_PRINTED_KEYWORDS),
        sorted(QUALIFIED_HEXPROOF_KEYWORDS),
        _CANONICAL_KEYWORDS,
        DAYBOUND_TEMPLATE_ID,
        DayNightBoundMode.DAYBOUND.value,
        NIGHTBOUND_TEMPLATE_ID,
        DayNightBoundMode.NIGHTBOUND.value,
    )
    if _NATIVE_TABLES_CLS is not None
    else None
)
_conditional_flash_authorship = None


def _get_conditional_flash_authorship():
    global _conditional_flash_authorship
    if _conditional_flash_authorship is None:
        from ..compiled_cast_timing import conditional_flash_authorship
        _conditional_flash_authorship = conditional_flash_authorship
    return _conditional_flash_authorship


def _trusted_printed_face_keywords(host, card, record, *, prospective_name=None):
    return {
        keyword
        for program in host.semantics.programs_for_oracle(record.oracle_id)
        if program.provenance.get("template_id") == "printed-keyword-list-v1"
        and program_matches_face(record, program, card, prospective_name=prospective_name)
        and host.semantic_program_is_current_trusted(program)
        for value in program.coverage
        if (keyword := str(value).casefold()) in _KNOWN_PRINTED_KEYWORDS
    }


def library_card_keyword_abilities(host, card):
    """Read the front-face keyword facts inside the caller's authorized library query."""
    from ..compiled_cast_timing import conditional_flash_authorship, has_owned_off_battlefield_flash
    from .casting.face_queries import prospective_cast_card

    record = host.card_record(card)
    if record is None:
        return frozenset()
    front = str(record.faces[0]["name"]) if record.faces else None
    keywords = _trusted_printed_face_keywords(host, card, record, prospective_name=front)
    _, printed_flash = conditional_flash_authorship(host, card, face_name=front)
    if printed_flash or has_owned_off_battlefield_flash(host, prospective_cast_card(host, card, front)):
        keywords.add("flash")
    return keyword_type_terms(keywords)


def _current_printed_face_keywords_python(host, card, record, base):
    if card.annotations.get('copy_overrides') is not None or card.is_token or card.object_kind in {'card_copy','spell_copy'}:
        return base.get('keywords',[])
    if record is None:
        return base.get('keywords',[])
    if record.faces and card.zone not in {"stack", "battlefield"} and not card.annotations.get("prospective_cast_face"):
        # Respect the versioned compiled base. Older records use the combined identity.
        if (card.zone not in {"graveyard", "exile", "command"} or record.layout not in {"transform", "modal_dfc"}
                or base.get("name") != record.faces[0].get("name")):
            return base.get("keywords", [])
    current = _trusted_printed_face_keywords(host, card, record)
    if record.faces and any(str(k).casefold() in _BOUND_NAMES for k in base.get("keywords", ())):
        current.update(mode.value for program in host.semantics.programs_for_oracle(record.oracle_id)
                       if (mode := bound_program_mode(program)) is not None
                       and program_matches_face(record, program, card)
                       and host.semantic_program_is_current_trusted(program))
    qualified = current & _QUALIFIED_PRINTED_KEYWORDS
    # The record keyword index combines faces; qualified Protection also needs
    # the current face's trusted printed declaration before retaining its label.
    result = ([keyword for keyword in base.get('keywords',())
        if str(keyword).casefold() in current or (str(keyword).casefold() not in _KNOWN_PRINTED_KEYWORDS
                                                  and str(keyword).casefold() not in _BOUND_NAMES)]
        if record.faces else list(base.get('keywords',())))
    present={str(value).casefold() for value in result}
    if record.faces:
        suppressed = {"protection"}
        if qualified.intersection(QUALIFIED_HEXPROOF_KEYWORDS) and "hexproof" not in current:
            suppressed.add("hexproof")
        for keyword in sorted(current - present - suppressed):
            if keyword in _CANONICAL_KEYWORDS:
                result.append(_CANONICAL_KEYWORDS[keyword])
                present.add(keyword)
    if qualified.intersection(QUALIFIED_HEXPROOF_KEYWORDS) and 'hexproof' not in current:
        result=[value for value in result if str(value).casefold() not in {'hexproof', 'hexproof from'}]
    if 'flash' in present:
        conditional, printed = _get_conditional_flash_authorship()(host, card)
        if conditional and not printed:
            result=[value for value in result if str(value).casefold()!='flash']
    # Pinned indexes can omit Landwalk variants or collapse qualified Hexproof.
    # Exact trusted declarations retain the actual printed keyword values.
    return result + [keyword.title() for keyword in sorted(qualified) if keyword not in present]


def current_printed_face_keywords(host, card, record, base):
    if _NATIVE_TABLES is not None:
        result = _NATIVE_TABLES.resolve(
            host, card, record, base, program_matches_face, _get_conditional_flash_authorship(),
        )
    else:
        result = _current_printed_face_keywords_python(host, card, record, base)
    if (record is not None and not record.faces and not card.is_token
            and card.object_kind not in {"card_copy", "spell_copy"}
            and card.annotations.get("copy_overrides") is None
            and not any(word.casefold() == "space sculptor" for word in result)
            and any(
                program.provenance.get("template_id") == "space-sculptor-v1"
                and program.event == "continuous" and program.active_zone == "battlefield"
                and "state.sector.space_sculptor" in program.capability_dependencies
                and "planeswalker.space_sculptor.sector_abilities" in program.capability_dependencies
                and program_matches_face(record, program, card)
                and host.semantic_program_is_current_trusted(program)
                for program in host.semantics.programs_for_oracle(record.oracle_id)
            )):
        result = [*result, "Space sculptor"]
    if (not result or record is None or record.faces or card.is_token
            or card.annotations.get("copy_overrides") is not None
            or card.object_kind in {"card_copy", "spell_copy"}):
        return result
    # A single-face index also includes abilities written inside conditional
    # grants. Only a separate printed declaration makes those unconditional.
    from ..continuous_conditions import FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID

    granted = {
        keyword.casefold()
        for program in host.semantics.programs_for_oracle(record.oracle_id)
        for descriptor in program.handlers
        if descriptor.get("handler_id") == FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID
        and descriptor.get("target", {}).get("kind") == "source"
        and descriptor.get("source_condition")
        and host.semantic_program_is_current_trusted(program)
        for keyword in descriptor["modifier"].get("add_abilities", ())
    }
    from .p2_sa_12 import FORM_FIELD
    if any(FORM_FIELD in effect and host.semantic_program_is_current_trusted(program)
           for program in host.semantics.programs_for_oracle(record.oracle_id)
           for effect in program.effects):
        granted.add("flying")
    from .combat_keyword_share import CHOICE_CAPABILITY, CHOICE_KEYWORDS
    if any(CHOICE_CAPABILITY in program.capability_dependencies
           and host.semantic_program_is_current_trusted(program)
           for program in host.semantics.programs_for_oracle(record.oracle_id)):
        granted.update(word.casefold() for word in CHOICE_KEYWORDS)
    if not granted:
        return result
    scoped = granted - _trusted_printed_face_keywords(host, card, record)
    return [word for word in result if str(word).casefold() not in scoped]
