from __future__ import annotations

"""Closed Oracle grammar for controller-wide static action permissions."""

from . import regex_working_set as re
from .descriptor_template_common import descriptor_envelope
from dataclasses import replace
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..rules.general_object_qualities import CurrentQuality
from ..rules.source_references import SourceReferenceSpec
from ..semantic_runtime.action_permissions import (
    ACTION_PERMISSION_EVENT,
    ARTIFACT_OR_COLORLESS_LIBRARY_SPELL_QUERIES,
    SOURCE_LOYALTY_INSTANT_CAPABILITY,
    SOURCE_LOYALTY_INSTANT_HANDLERS,
    CONTROLLED_LOYALTY_TWICE_CAPABILITY, CONTROLLED_LOYALTY_TWICE_HANDLER_ID,
    EQUIP_ACTION_PERMISSION_HANDLERS,
    ACTIVATE_CONTROLLED_CREATURE_AS_HASTE_HANDLER_ID,
    ADDITIONAL_LAND_PLAY_HANDLER_ID,
    SHARED_ADDITIONAL_LAND_PLAY_CAPABILITY,
    SHARED_ADDITIONAL_LAND_PLAY_HANDLER_ID,
    LIBRARY_TOP_ACTION_HANDLER_ID,
    LIBRARY_TOP_LIFE_ACTION_CAPABILITY,
    LIBRARY_TOP_LIFE_ACTION_HANDLER_ID,
    LIBRARY_TOP_VISIBILITY_HANDLER_ID,
    LAND_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID, FOREST_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID,
    OPENING_HAND_BATTLEFIELD_HANDLER_ID,
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
    OPENING_HAND_LUCK_HANDLER_ID,
    OPENING_HAND_LUCK_CAPABILITY,
    MULLIGAN_REDRAW_HANDLER_ID,
    MULLIGAN_REDRAW_CAPABILITY,
    QUALIFIED_LIBRARY_TOP_HANDLER_ID,
    ActionPermissionKind,
    ActionPermissionScope,
    LibraryTopQualifier,
    LibraryTopVisibility,
    library_top_qualifier_capabilities,
)


ActionPermissionHandlerTemplate = tuple[
    str, Mapping[str, Any] | tuple[Mapping[str, Any], ...], str | tuple[str, ...],
]


_PLAY_LANDS_FROM_GRAVEYARD = re.compile(
    r"^You may play lands from your graveyard\.?$",
    re.IGNORECASE,
)
_ACTIVATE_CREATURES_AS_HASTE = re.compile(
    r"^You may activate abilities of creatures you control as though those "
    r"creatures had haste\.?$",
    re.IGNORECASE,
)
_LOOK_AT_LIBRARY_TOP = re.compile(
    r"^You may look at the top card of your library any time\.?$",
    re.IGNORECASE,
)
_REVEAL_OWN_LIBRARY_TOP = re.compile(
    r"^Play with the top card of your library revealed\.?$",
    re.IGNORECASE,
)
_REVEAL_ALL_LIBRARY_TOPS = re.compile(
    r"^Players play with the top card of their libraries revealed\.?$",
    re.IGNORECASE,
)
_ADDITIONAL_LAND_PLAYS = re.compile(
    r"^You may play (?P<count>an|two) additional lands? (?:on|during) each of your turns\.?$",
    re.IGNORECASE,
)
_SHARED_ADDITIONAL_LAND_PLAYS = re.compile(
    r"^Each player may play (?P<count>an|two) additional lands? (?:on|during) each of their turns\.?$",
    re.IGNORECASE,
)
_TOP_LIBRARY_CAST = re.compile(
    r"^You may cast (?P<subject>.+?) spells? from the top of your library\.?$",
    re.IGNORECASE,
)
_TOP_LIBRARY_CAST_KEYWORDS = re.compile(
    r"^You may cast spells with (?P<keywords>flash|flying|flash or flying) "
    r"from the top of your library\.?$",
    re.IGNORECASE,
)
_TOP_LIBRARY_PLAY_ALL = re.compile(
    r"^You may play lands and cast spells from the top of your library\.?$",
    re.IGNORECASE,
)
_TOP_LIBRARY_MANA_VALUE_IN_LIFE = re.compile(
    r"You may play lands and cast spells from the top of your library\. "
    r"If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost\.?",
    re.IGNORECASE,
)
_TOP_LIBRARY_PLAY_LANDS_AND_CAST = re.compile(
    r"^You may play lands and cast (?P<subject>.+?) spells? from the top "
    r"of your library\.?$",
    re.IGNORECASE,
)
_TOP_LIBRARY_PLAY_LANDS = re.compile(
    r"^You may play lands from the top of your library\.?$",
    re.IGNORECASE,
)
_TOP_LIBRARY_PLAY_QUALIFIED = re.compile(
    r"^You may play (?P<quality>snow|historic) lands and cast "
    r"(?P=quality) spells from the top of your library\.?$",
    re.IGNORECASE,
)
_GARRUK_REMINDER = (
    " (Do this only any time you could cast that creature spell. "
    "You still pay the spell's costs.)"
)
_HISTORIC_REMINDER = " (Artifacts, legendaries, and Sagas are historic.)"
_TOP_LAND_REMINDER = " (You can play a land this way only if you have an available land play remaining.)"
_LOOK_AND_PLAY_LIBRARY_TOP = re.compile(
    r"You may look at the top card of your library any time, and you may play lands from the top of your library\.?",
    re.I,
)
_ATTACHED_TOP_ACTION = re.compile(r"As long as (?P<source>.+?) is attached to a creature, (?P<body>you may .+)", re.I)
_COVEN_TOP_ACTION = re.compile(
    r"(?:Coven — )?As long as you control three or more creatures with different powers, (?P<body>you may .+)", re.I,
)
_OPPONENT_MORE_LANDS_TOP_ACTION = re.compile(r"As long as an opponent controls more lands than you, (?P<body>you may .+)", re.I)
_SOURCE_ATTACKED_TOP_ACTION = re.compile(
    r"As long as (?P<source>.+?) attacked this turn, you may play the top card of your library\.?",
    re.I,
)
_CONTROLLER_CAST_TOP_ACTION = re.compile(
    r"As long as you(?: have|'ve|’ve) cast a spell this turn, you may play cards from the top of your library\.?",
    re.I,
)
_CHOSEN_TYPE_TOP_CAST = re.compile(r"You may cast creature spells of the chosen type from the top of your library\.?", re.I)
_MINIMUM_MANA_VALUE_TOP_CAST = re.compile(
    r"You may (?P<lands>play lands and )?cast spells with mana value (?P<amount>[1-9][0-9]?) or greater "
    r"from the top of your library\.?", re.I,
)


def _descriptor(
    *,
    handler_id: str,
    permission: ActionPermissionKind,
) -> dict[str, Any]:
    return descriptor_envelope(handler_id, ACTION_PERMISSION_EVENT, permission=permission.value)


def _query(**kwargs: Any) -> dict[str, Any]:
    return ObjectQuerySpec(**kwargs).to_dict()


def _spell_query(**kwargs: Any) -> dict[str, Any]:
    excluded_types = tuple(kwargs.pop("excluded_types", ()))
    return _query(
        **kwargs,
        excluded_types=tuple(dict.fromkeys((*excluded_types, "land"))),
    )


def _historic_queries(*, land: bool) -> list[dict[str, Any]]:
    required = ("land",) if land else ()
    return [
        replace(
            query,
            types_all=(*required, *query.types_all),
            excluded_types=() if land else ("land",),
        ).to_dict()
        for query in CurrentQuality.HISTORIC.queries
    ]


def _spell_queries(subject: str) -> list[dict[str, Any]] | None:
    normalized = " ".join(subject.casefold().split())
    if normalized in {"spell", "spells"}:
        return [_spell_query()]
    if normalized.startswith("spells with "):
        keywords = tuple(
            part.strip()
            for part in re.split(
                r"\s+or\s+", normalized.removeprefix("spells with ")
            )
            if part.strip()
        )
        if not keywords or any(
            value not in {"flash", "flying"} for value in keywords
        ):
            return None
        return [
            _spell_query(keywords_all=(keyword,)) for keyword in keywords
        ]
    normalized = " ".join(
        re.sub(r"\bspells?\b", " ", normalized).split()
    )
    if normalized == "instant and sorcery":
        return [_spell_query(types_any=("instant", "sorcery"))]
    if normalized == "artifact and colorless":
        return [query.to_dict() for query in ARTIFACT_OR_COLORLESS_LIBRARY_SPELL_QUERIES]
    if normalized == "historic":
        return _historic_queries(land=False)
    if normalized == "snow":
        return [_spell_query(supertypes_all=("snow",))]
    terms = tuple(
        part.strip()
        for part in re.sub(r",?\s+(?:and|or)\s+", ",", normalized).split(",")
        if part.strip()
    )
    if not terms or len(terms) > 4:
        return None
    queries: list[dict[str, Any]] = []
    for term in terms:
        if term == "noncreature":
            queries.append(_spell_query(excluded_types=("creature",)))
        elif term in {
            "artifact",
            "battle",
            "creature",
            "enchantment",
            "instant",
            "kindred",
            "planeswalker",
            "sorcery",
        }:
            queries.append(_spell_query(types_all=(term,)))
        elif term in {"aura", "equipment"}:
            queries.append(_spell_query(subtypes_all=(term,)))
        else:
            subtype = canonical_creature_subtype(term)
            if subtype is None:
                return None
            queries.append(_spell_query(subtypes_all=(subtype,)))
    return queries


def public_spell_queries(subject: str) -> tuple[dict[str, Any], ...] | None:
    """Return one closed public nonland spell-query union."""

    queries = _spell_queries(subject)
    return None if queries is None else tuple(queries)


def _library_visibility_descriptor(
    visibility: LibraryTopVisibility,
    scope: ActionPermissionScope,
) -> dict[str, Any]:
    return descriptor_envelope(
        LIBRARY_TOP_VISIBILITY_HANDLER_ID, ACTION_PERMISSION_EVENT,
        visibility=visibility.value, scope=scope.value,
    )


def _library_action_descriptor(
    *,
    land_queries: tuple[dict[str, Any], ...] = (),
    spell_queries: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    return descriptor_envelope(
        LIBRARY_TOP_ACTION_HANDLER_ID, ACTION_PERMISSION_EVENT,
        land_queries=list(land_queries), spell_queries=list(spell_queries),
    )


def opening_hand_battlefield_permission_handler(text: str, *, source_name: str | None = None):
    """Lower one source-local opening action without widening controller rules."""
    normalized=text.strip()
    if not normalized.casefold().startswith('if '):return None
    source_reference='this card' if not source_name else rf'(?:this card|{SourceReferenceSpec(source_name).regex_pattern})'
    enter_reference = "it" if not source_name else rf"(?:it|{SourceReferenceSpec(source_name).regex_pattern})"
    luck_entry = (
        rf"If {source_reference} is in your opening hand and you['’]re not the starting player, "
        rf"you may begin the game with {enter_reference} on the battlefield with a luck counter on it\. "
        r"If you do, exile a card from your hand\."
    )
    if re.fullmatch(luck_entry, normalized, re.I):
        return ("opening-hand-luck-permission-v1", {
            **_descriptor(handler_id=OPENING_HAND_LUCK_HANDLER_ID, permission=ActionPermissionKind.OPENING_HAND_LUCK),
            "requires_complete_card_program": True,
        }, OPENING_HAND_LUCK_CAPABILITY)
    if re.fullmatch(rf'If {source_reference} is in your opening hand, you may begin the game with (?:it|him|her|them) on the battlefield\.?',
            normalized,re.IGNORECASE) is not None:
        return ('opening-hand-battlefield-permission-v1',{**_descriptor(
            handler_id=OPENING_HAND_BATTLEFIELD_HANDLER_ID,
            permission=ActionPermissionKind.OPENING_HAND_BATTLEFIELD),
            'requires_complete_card_program':True},OPENING_HAND_BATTLEFIELD_CAPABILITY)
    return None


def mulligan_redraw_permission_handler(text: str, *, source_name: str | None = None):
    normalized = " ".join(text.strip().split())
    if not normalized.casefold().startswith("any time you could mulligan "):
        return None
    source = "this card"
    if source_name:
        source = rf"(?:this card|{SourceReferenceSpec(source_name).regex_pattern})"
    clause = (
        rf"Any time you could mulligan and {source} is in your hand, "
        r"you may exile all the cards from your hand, then draw that many cards\."
        r"(?: \(You can do this in addition to taking mulligans\.\))?"
    )
    if re.fullmatch(clause, normalized, re.I) is None:
        return None
    return ("mulligan-redraw-permission-v1", {
        **_descriptor(handler_id=MULLIGAN_REDRAW_HANDLER_ID, permission=ActionPermissionKind.MULLIGAN_REDRAW),
        "requires_complete_card_program": True,
    }, MULLIGAN_REDRAW_CAPABILITY)


def _static_hand_visibility_handler(normalized: str) -> ActionPermissionHandlerTemplate | None:
    from ..semantic_runtime.hand_visibility import HAND_VISIBILITY_CAPABILITY, HAND_VISIBILITY_HANDLER
    scopes = {'players play with their hands revealed': 'all_players',
              'your opponents play with their hands revealed': 'source_opponents'}
    scope=scopes.get(' '.join(normalized.casefold().split()).removesuffix('.'))
    if scope is None:return None
    return ('public-hand-visibility-v1',descriptor_envelope(HAND_VISIBILITY_HANDLER,ACTION_PERMISSION_EVENT,scope=scope),HAND_VISIBILITY_CAPABILITY)


def _tap_mana_production_handler(normalized: str) -> ActionPermissionHandlerTemplate | None:
    from ..native_rules import native
    from ..semantic_runtime.mana_spending import (
        LAND_MANA_REPLACEMENT_HANDLER, TAP_MANA_PRODUCTION_MULTIPLIER_CAPABILITY, TAP_MANA_PRODUCTION_MULTIPLIERS,
    )

    if native.is_land_mana_replacement(" ".join(normalized.strip().split())):
        return ("land-tap-mana-replacement-v1",
                _descriptor(handler_id=LAND_MANA_REPLACEMENT_HANDLER, permission=ActionPermissionKind.LAND_MANA_REPLACEMENT),
                TAP_MANA_PRODUCTION_MULTIPLIER_CAPABILITY)
    clauses = {
        "if you tap a permanent for mana, it produces twice as much of that mana instead.": ActionPermissionKind.DOUBLE_TAP_MANA,
        "if you tap a permanent for mana, it produces three times as much of that mana instead.": ActionPermissionKind.TRIPLE_TAP_MANA,
        "if you tap a basic land for mana, it produces three times as much of that mana instead.": ActionPermissionKind.TRIPLE_BASIC_LAND_TAP_MANA,
    }
    kind = clauses.get(" ".join(normalized.casefold().split()))
    if kind is None:
        return None
    return ("tap-for-mana-production-multiplier-v1",
            _descriptor(handler_id=TAP_MANA_PRODUCTION_MULTIPLIERS[kind][0], permission=kind),
            TAP_MANA_PRODUCTION_MULTIPLIER_CAPABILITY)


def _static_mana_spending_handler(normalized: str) -> ActionPermissionHandlerTemplate | None:
    from ..semantic_runtime.mana_spending import (
        MANA_SPENDING_CAPABILITY, MANA_SPENDING_HANDLERS, shared_mana_spending_handler,
    )

    clause = " ".join(normalized.casefold().split()).removesuffix(".")
    if clause == "players may spend mana as though it were mana of any color":
        owner = shared_mana_spending_handler()
        return ("all-player-any-color-spending-v1", _descriptor(handler_id=owner.handler_id,
                permission=owner.permission), owner.capability_dependencies[0])
    spending = {'you may spend white mana as though it were red mana': 0,
                'you may spend mana as though it were mana of any color': 1,
                'you can spend mana of any type to cast creature spells': 2}
    if (index := spending.get(clause)) is None:
        return None
    handler,kind=MANA_SPENDING_HANDLERS[index]
    return ('static-mana-spending-v1',_descriptor(handler_id=handler,permission=kind),MANA_SPENDING_CAPABILITY)


_SELF_LOYALTY_INSTANT = re.compile(
    r"You may activate loyalty abilities of (?P<source>.+?) on any player['’]s turn "
    r"any time you could cast an instant[.]?",
    re.I,
)
_ENTERED_SELF_LOYALTY_INSTANT = re.compile(
    r"As long as (?P<source>.+?) entered this turn, you may activate (?:its|her|his) loyalty abilities "
    r"any time you could cast an instant[.]?",
    re.I,
)


def _self_loyalty_instant_handler(text, *, source_name):
    if not source_name:
        return None
    match = _SELF_LOYALTY_INSTANT.fullmatch(text)
    permission = ActionPermissionKind.ACTIVATE_SOURCE_LOYALTY_AT_INSTANT
    if match is None:
        match = _ENTERED_SELF_LOYALTY_INSTANT.fullmatch(text)
        permission = ActionPermissionKind.ACTIVATE_ENTERED_SOURCE_LOYALTY_AT_INSTANT
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    return (
        "self-loyalty-instant-permission-v1",
        _descriptor(handler_id=SOURCE_LOYALTY_INSTANT_HANDLERS[permission], permission=permission),
        SOURCE_LOYALTY_INSTANT_CAPABILITY,
    )


def static_action_permission_handler(
    text: str,
    *,
    source_name: str | None = None,
) -> ActionPermissionHandlerTemplate | None:
    """Lower one closed controller/public action-permission sentence."""

    from ..native_rules import native

    normalized = text.strip()
    equip_kind = native.ActivationPriceCompiler.equip_permission_text(normalized)
    if equip_kind is not None:
        equip = ActionPermissionKind(equip_kind)
        handler, capability, _rules = EQUIP_ACTION_PERMISSION_HANDLERS[equip]
        return equip.value.replace("_", "-") + "-v1", _descriptor(handler_id=handler, permission=equip), capability
    if loyalty := _self_loyalty_instant_handler(normalized, source_name=source_name):
        return loyalty
    if " ".join(normalized.casefold().split()).removesuffix(".") == (
        "you may activate the loyalty abilities of planeswalkers you control twice each turn rather than only once"
    ):
        return (
            "controlled-planeswalker-loyalty-twice-v1",
            _descriptor(handler_id=CONTROLLED_LOYALTY_TWICE_HANDLER_ID,
                        permission=ActionPermissionKind.ACTIVATE_CONTROLLED_LOYALTY_TWICE),
            CONTROLLED_LOYALTY_TWICE_CAPABILITY,
        )
    if mana_rule := (_tap_mana_production_handler(normalized) or _static_mana_spending_handler(normalized)):
        return mana_rule
    if (hand := _static_hand_visibility_handler(normalized)) is not None:
        return hand
    if _PLAY_LANDS_FROM_GRAVEYARD.fullmatch(normalized) is not None:
        return (
            "land-play-from-own-graveyard-permission-v1",
            _descriptor(
                handler_id=LAND_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID,
                permission=ActionPermissionKind.LAND_PLAY_FROM_OWN_GRAVEYARD,
            ),
            "land.play.from_own_graveyard",
        )
    if native.OutcomeTemplates.forest_play_from_own_graveyard_text(" ".join(normalized.split())):
        return (
            "forest-play-from-own-graveyard-permission-v1",
            _descriptor(handler_id=FOREST_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID,
                        permission=ActionPermissionKind.FOREST_PLAY_FROM_OWN_GRAVEYARD),
            "land.play.from_own_graveyard",
        )
    if _ACTIVATE_CREATURES_AS_HASTE.fullmatch(normalized) is not None:
        return (
            "activate-controlled-creature-as-haste-permission-v1",
            _descriptor(
                handler_id=ACTIVATE_CONTROLLED_CREATURE_AS_HASTE_HANDLER_ID,
                permission=(
                    ActionPermissionKind.ACTIVATE_CONTROLLED_CREATURE_AS_HASTE
                ),
            ),
            "activation.permission.controlled_creature_as_haste",
        )
    if _LOOK_AT_LIBRARY_TOP.fullmatch(normalized) is not None:
        return (
            "look-at-own-library-top-v1",
            _library_visibility_descriptor(
                LibraryTopVisibility.CONTROLLER,
                ActionPermissionScope.CONTROLLER,
            ),
            "library.visibility.top.static",
        )
    if _REVEAL_OWN_LIBRARY_TOP.fullmatch(normalized) is not None:
        return (
            "reveal-own-library-top-v1",
            _library_visibility_descriptor(
                LibraryTopVisibility.PUBLIC,
                ActionPermissionScope.CONTROLLER,
            ),
            "library.visibility.top.static",
        )
    if _REVEAL_ALL_LIBRARY_TOPS.fullmatch(normalized) is not None:
        return (
            "reveal-all-library-tops-v1",
            _library_visibility_descriptor(
                LibraryTopVisibility.PUBLIC,
                ActionPermissionScope.ALL_PLAYERS,
            ),
            "library.visibility.top.static",
        )
    land_match = _ADDITIONAL_LAND_PLAYS.fullmatch(normalized)
    if land_match is not None:
        return (
            "additional-land-plays-v1",
            descriptor_envelope(
                ADDITIONAL_LAND_PLAY_HANDLER_ID, ACTION_PERMISSION_EVENT,
                amount=1 if land_match.group("count").casefold() == "an" else 2,
            ),
            "land.play.additional.static",
        )
    shared_land_match = _SHARED_ADDITIONAL_LAND_PLAYS.fullmatch(normalized)
    if shared_land_match is not None:
        return (
            "shared-additional-land-plays-v1",
            descriptor_envelope(
                SHARED_ADDITIONAL_LAND_PLAY_HANDLER_ID, ACTION_PERMISSION_EVENT,
                amount=1 if shared_land_match.group("count").casefold() == "an" else 2,
            ),
            SHARED_ADDITIONAL_LAND_PLAY_CAPABILITY,
        )
    if _LOOK_AND_PLAY_LIBRARY_TOP.fullmatch(normalized) is not None:
        return ('look-and-play-library-top-v1', (
            _library_visibility_descriptor(LibraryTopVisibility.CONTROLLER, ActionPermissionScope.CONTROLLER),
            _library_action_descriptor(land_queries=(_query(types_all=('land',)),)),
        ), ('library.visibility.top.static', 'library.action.top.static'))
    return (
        _history_library_top_action_handler(normalized, source_name)
        or _qualified_library_top_action_handler(normalized, source_name)
        or _library_top_action_handler(normalized)
    )


def _history_library_top_action_handler(text: str, source_name: str | None):
    if _CONTROLLER_CAST_TOP_ACTION.fullmatch(text) is not None:
        qualifier = LibraryTopQualifier.CONTROLLER_CAST_THIS_TURN
    elif (attacked := _SOURCE_ATTACKED_TOP_ACTION.fullmatch(text)) is not None:
        source = attacked['source']
        if not (source.casefold() in {'this creature', 'this vehicle', 'this permanent'}
                or source_name and SourceReferenceSpec(source_name).matches(source)):
            return None
        qualifier = LibraryTopQualifier.SOURCE_ATTACKED_THIS_TURN
    else:
        return None
    descriptor = _library_action_descriptor(
        land_queries=(_query(types_all=('land',)),), spell_queries=(_spell_query(),),
    )
    return ('turn-history-library-top-action-v2', {**descriptor, 'handler_id': QUALIFIED_LIBRARY_TOP_HANDLER_ID,
        'schema_version': 2, 'qualifier': qualifier.value},
        ('library.action.top.static', *library_top_qualifier_capabilities(qualifier)))


def _qualified_library_top_action_handler(normalized: str, source_name: str | None):
    text = normalized.removesuffix(_TOP_LAND_REMINDER)
    if text.casefold() == (
        "you may cast creature spells with power 4 or greater from the top of your library. "
        "if you cast a creature spell this way, it gains haste until end of turn."
    ):
        qualifier = LibraryTopQualifier.POWER_FOUR_HASTE
        descriptor = _library_action_descriptor(spell_queries=(_spell_query(types_all=("creature",)),))
        return ("library-top-power-four-haste-v2",
                {**descriptor, "handler_id": QUALIFIED_LIBRARY_TOP_HANDLER_ID,
                 "schema_version": 2, "qualifier": qualifier.value},
                ("library.action.top.static", *library_top_qualifier_capabilities(qualifier)))
    if (numeric := _MINIMUM_MANA_VALUE_TOP_CAST.fullmatch(text)) is not None:
        qualifier = LibraryTopQualifier.MINIMUM_SPELL_MANA_VALUE
        descriptor = _library_action_descriptor(
            land_queries=(_query(types_all=('land',)),) if numeric['lands'] else (),
            spell_queries=(_spell_query(),),
        )
        return ('mana-value-library-top-action-v2', {**descriptor, 'handler_id': QUALIFIED_LIBRARY_TOP_HANDLER_ID,
            'schema_version': 2, 'qualifier': qualifier.value,
            'minimum_spell_mana_value': int(numeric['amount'])},
            ('library.action.top.static', *library_top_qualifier_capabilities(qualifier)))
    attached = _ATTACHED_TOP_ACTION.fullmatch(text)
    if attached is not None:
        source = attached['source']
        if not (re.fullmatch(r'this (?:equipment|artifact|enchantment|creature|permanent)', source, re.I)
                or source_name and SourceReferenceSpec(source_name).matches(source)):
            return None
        qualifier, body = LibraryTopQualifier.ATTACHED_TO_CREATURE, attached['body']
    elif (coven := _COVEN_TOP_ACTION.fullmatch(text)) is not None:
        qualifier, body = LibraryTopQualifier.DISTINCT_CREATURE_POWERS, coven['body']
    elif (lands := _OPPONENT_MORE_LANDS_TOP_ACTION.fullmatch(text)) is not None:
        qualifier, body = LibraryTopQualifier.OPPONENT_MORE_LANDS, lands['body']
    elif _CHOSEN_TYPE_TOP_CAST.fullmatch(text) is not None:
        qualifier = LibraryTopQualifier.CHOSEN_CREATURE_TYPE
        body = 'You may cast creature spells from the top of your library.'
    else:
        return None
    compiled = _library_top_action_handler(body)
    if compiled is None:
        return None
    _template, descriptor, capability = compiled
    return ('qualified-library-top-action-v2', {**descriptor, 'handler_id': QUALIFIED_LIBRARY_TOP_HANDLER_ID,
            'schema_version': 2, 'qualifier': qualifier.value},
            (capability, *library_top_qualifier_capabilities(qualifier)))


def _library_top_action_handler(normalized: str):
    if normalized.endswith(_GARRUK_REMINDER):
        normalized = normalized[: -len(_GARRUK_REMINDER)]
    if normalized.endswith(_HISTORIC_REMINDER):
        normalized = normalized[: -len(_HISTORIC_REMINDER)]
    if _TOP_LIBRARY_MANA_VALUE_IN_LIFE.fullmatch(normalized) is not None:
        descriptor = _library_action_descriptor(
            land_queries=(_query(types_all=("land",)),), spell_queries=(_spell_query(),),
        )
        return (
            "library-top-mana-value-life-v1",
            {**descriptor, "handler_id": LIBRARY_TOP_LIFE_ACTION_HANDLER_ID},
            ("library.action.top.static", LIBRARY_TOP_LIFE_ACTION_CAPABILITY),
        )
    if _TOP_LIBRARY_PLAY_ALL.fullmatch(normalized) is not None:
        return (
            "play-and-cast-library-top-v1",
            _library_action_descriptor(
                land_queries=(_query(types_all=("land",)),),
                spell_queries=(_query(excluded_types=("land",)),),
            ),
            "library.action.top.static",
        )
    lands_and_cast = _TOP_LIBRARY_PLAY_LANDS_AND_CAST.fullmatch(normalized)
    if lands_and_cast is not None:
        queries = _spell_queries(lands_and_cast.group("subject"))
        if queries is not None:
            return (
                "play-land-and-cast-library-top-public-query-v1",
                _library_action_descriptor(
                    land_queries=(_query(types_all=("land",)),),
                    spell_queries=tuple(queries),
                ),
                "library.action.top.static",
            )
    if _TOP_LIBRARY_PLAY_LANDS.fullmatch(normalized) is not None:
        return (
            "play-land-library-top-v1",
            _library_action_descriptor(
                land_queries=(_query(types_all=("land",)),),
            ),
            "library.action.top.static",
        )
    qualified = _TOP_LIBRARY_PLAY_QUALIFIED.fullmatch(normalized)
    if qualified is not None:
        quality = qualified.group("quality").casefold()
        land_queries = (
            _historic_queries(land=True)
            if quality == "historic"
            else (_query(types_all=("land",), supertypes_all=("snow",)),)
        )
        spell_queries = (
            _historic_queries(land=False)
            if quality == "historic"
            else (_spell_query(supertypes_all=("snow",)),)
        )
        return (
            f"play-and-cast-{quality}-library-top-v1",
            _library_action_descriptor(
                land_queries=tuple(land_queries),
                spell_queries=tuple(spell_queries),
            ),
            "library.action.top.static",
        )
    keyword_cast = _TOP_LIBRARY_CAST_KEYWORDS.fullmatch(normalized)
    if keyword_cast is not None:
        keywords = tuple(
            value.strip()
            for value in keyword_cast.group("keywords").casefold().split(" or ")
        )
        return (
            "cast-library-top-keyword-query-v1",
            _library_action_descriptor(
                spell_queries=tuple(
                    _spell_query(keywords_all=(keyword,))
                    for keyword in keywords
                )
            ),
            "library.action.top.static",
        )
    cast_match = _TOP_LIBRARY_CAST.fullmatch(normalized)
    if cast_match is not None:
        queries = _spell_queries(cast_match.group("subject"))
        if queries == [query.to_dict() for query in ARTIFACT_OR_COLORLESS_LIBRARY_SPELL_QUERIES]:
            qualifier = LibraryTopQualifier.ARTIFACT_OR_COLORLESS_SPELL
            descriptor = _library_action_descriptor(spell_queries=tuple(queries))
            return (
                'artifact-or-colorless-library-top-action-v2',
                {**descriptor, 'handler_id': QUALIFIED_LIBRARY_TOP_HANDLER_ID,
                 'schema_version': 2, 'qualifier': qualifier.value},
                ('library.action.top.static', *library_top_qualifier_capabilities(qualifier)),
            )
        if queries is not None:
            return (
                "cast-library-top-public-query-v1",
                _library_action_descriptor(spell_queries=tuple(queries)),
                "library.action.top.static",
            )
    return None


__all__ = [
    "ActionPermissionHandlerTemplate",
    "public_spell_queries",
    "static_action_permission_handler",
]
