from __future__ import annotations

"""Closed private hand-to-battlefield choice grammar."""

from dataclasses import dataclass
import hashlib
from . import regex_working_set as re
from typing import Any, Mapping

from ..object_predicate import ObjectQuerySpec
from ..creature_subtypes import canonical_creature_subtype
from ..hand_entry_queries import decode_hand_entry_queries, historic_hand_entry_query_descriptor
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json
from .effect_template_result import EffectTemplate


FIXED_PRIVATE_HAND_ENTRY_CAPABILITY = "zone.move.fixed_private_hand_choice"
FIXED_PRIVATE_HAND_ENTRY_MECHANIC = "fixed-private-hand-entry"

_PERMANENT_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_COLORS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def _hand_entry_query(subject: str) -> ObjectQuerySpec | None:
    from ..native_rules import native
    native_private_hand_entry_permanent_subject = native.native_private_hand_entry_permanent_subject

    normalized = " ".join(subject.casefold().split())
    fields: dict[str, Any] = {"zones": ("hand",)}
    if normalized == "land":
        fields["types_all"] = ("land",)
    elif normalized == "basic land":
        fields.update(
            types_all=("land",),
            supertypes_all=("basic",),
        )
    elif normalized == "creature":
        fields["types_all"] = ("creature",)
    elif normalized == "artifact":
        fields["types_all"] = ("artifact",)
    elif normalized == "equipment":
        fields.update(
            types_all=("artifact",),
            subtypes_all=("equipment",),
        )
    elif normalized == "multicolored creature":
        fields.update(
            types_all=("creature",),
            minimum_color_count=2,
        )
    else:
        colored = re.fullmatch(
            r"(?P<colors>white|blue|black|red|green)"
            r"(?: or (?P<second>white|blue|black|red|green))? creature",
            normalized,
        )
        if colored is not None:
            values = tuple(
                sorted(
                    {
                        _COLORS[colored.group("colors")],
                        *(
                            (_COLORS[colored.group("second")],)
                            if colored.group("second")
                            else ()
                        ),
                    }
                )
            )
            fields.update(types_all=("creature",), colors_any=values)
        elif native_private_hand_entry_permanent_subject(normalized):
            fields["types_any"] = _PERMANENT_TYPES
        elif normalized == "minotaur permanent":
            fields.update(
                types_any=_PERMANENT_TYPES,
                subtypes_all=("minotaur",),
            )
        else:
            mv = re.fullmatch(r"creature with mana value (?P<max>[0-9]+) or less", normalized)
            if mv is not None and 0 <= int(mv["max"]) <= 20:
                fields.update(types_all=("creature",), mana_value_max=int(mv["max"]), token=False)
            else:
                subtype = canonical_creature_subtype(normalized.removesuffix(" creature")) if normalized.endswith(" creature") else None
                if subtype is None:
                    return None
                fields.update(types_all=("creature",), subtypes_all=(subtype,))
    return ObjectQuerySpec(**fields)


@dataclass(frozen=True, slots=True)
class FixedPrivateHandEntryTemplate(EffectTemplate[Mapping[str, Any] | None]):
    query: ObjectQuerySpec | Mapping[str, Any]
    tapped: bool = False

    def __post_init__(self) -> None:
        value = self.query.canonical_dict() if isinstance(self.query, ObjectQuerySpec) else self.query
        if not decode_hand_entry_queries(value):
            raise ValueError("Private hand entry requires a typed hand query")
        if type(self.tapped) is not bool:
            raise ValueError("Private hand entry tapped policy must be boolean")
        if not isinstance(self.query, ObjectQuerySpec):
            object.__setattr__(self, 'query', FrozenMap(value))

    @property
    def template_id(self) -> str:
        identity = {
            "query": self.query.canonical_dict() if isinstance(self.query,ObjectQuerySpec) else thaw_value(self.query),
            "tapped": self.tapped,
        }
        digest = hashlib.sha256(stable_json(identity).encode("utf-8")).hexdigest()
        return f"put-private-hand-card-onto-battlefield-{digest[:16]}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "put_card_from_hand",
                "player": "$controller",
                "query": self.query.canonical_dict() if isinstance(self.query,ObjectQuerySpec) else thaw_value(self.query),
                "tapped": self.tapped,
            },
        )

    @property
    def target_schema(self) -> None:
        return None

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            FIXED_PRIVATE_HAND_ENTRY_MECHANIC,
            "fixed-public-zone-move",
        )


def fixed_private_hand_entry_effect_template(
    text: str,
) -> FixedPrivateHandEntryTemplate | None:
    match = re.fullmatch(
        r"You may put (?:a|an) (?P<subject>.+?) card(?P<mv> with mana value [0-9]+ or less)? from your hand onto "
        r"the battlefield(?P<tapped> tapped)?\.?",
        " ".join(text.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    subject_text = match.group("subject") + (match.group("mv") or "")
    query = (
        historic_hand_entry_query_descriptor()
        if subject_text.casefold() == 'historic permanent'
        else _hand_entry_query(subject_text)
    )
    if query is None:
        from ..rules.permanent_subtype_hand_queries import permanent_subtype_hand_descriptor
        query=permanent_subtype_hand_descriptor(subject_text)
    return (
        FixedPrivateHandEntryTemplate(
            query=query,
            tapped=bool(match.group("tapped")),
        )
        if query is not None
        else None
    )


def conditional_enchantment_hand_entry_result(binding, body, *, card_name):
    from ..hand_entry_queries import creature_or_land_hand_entry_query_descriptor
    from ..native_rules import native
    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
    from .public_state_queries import fixed_public_state_condition

    if (binding.variant != "constellation_controlled_enchantment"
            or (binding.event.value, binding.active_zone) != ("permanent.enter", "battlefield")
            or body != binding.body or not native.OutcomeTemplates.enchantment_count_hand_entry_text(body)):
        return None
    condition = fixed_public_state_condition("you control six or more enchantments", source_name=card_name)
    if condition is None:
        return None
    land = FixedPrivateHandEntryTemplate(ObjectQuerySpec(zones=("hand",), types_all=("land",)), tapped=True)
    either = FixedPrivateHandEntryTemplate(creature_or_land_hand_entry_query_descriptor(), tapped=True)
    effect = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 3, "player": "$controller",
        "condition": condition.to_dict(), "effects": list(either.effects), "mechanic_ids": list(either.mechanics),
        "otherwise_effects": list(land.effects), "otherwise_mechanic_ids": list(land.mechanics),
        "prefix_mechanic_ids": [],
    }
    return "conditional-enchantment-count-hand-entry-v1", (effect,), None, (
        RESOLUTION_CONDITION_MECHANIC, *land.mechanics,
    )


def _hand_entry_subtype_life_effect(entry, tail: str):
    from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
    from ..rules.hand_entry_followup import (
        HAND_ENTRY_SUBTYPE_LIFE_VERSION, HandEntrySubtypeLife, decode_hand_entry_followup,
    )

    match = re.fullmatch(
        rf"If you put a Cave onto the battlefield this way, you gain (?P<amount>{FIXED_COUNT_PATTERN}) life",
        tail, re.IGNORECASE,
    )
    if match is None:
        return None
    try:
        followup = HandEntrySubtypeLife("cave", fixed_number(match["amount"]))
        effect = {
            **entry.effects[0], "schema_version": HAND_ENTRY_SUBTYPE_LIFE_VERSION,
            "followup": followup.to_dict(),
        }
        decode_hand_entry_followup(effect)
    except ValueError:
        return None
    return effect


def fixed_draw_then_hand_entry_template(text: str, *, entry_collection: bool = False):
    from .draw_templates import fixed_draw_effect_template

    if entry_collection:
        from ..rules.private_hand_entry_shapes import DRAW_THEN_LAND_ENTRY_TEMPLATE
        from .hand_entry_collection_templates import private_hand_collection_template

        prefix, _, remainder = " ".join(text.split()).partition(". ")
        if prefix.casefold() != "draw three cards":
            return None
        draw = fixed_draw_effect_template(prefix + ".")
        collection = private_hand_collection_template(remainder, after_draw_three=True)
        if draw is None or collection is None:
            return None
        # The versioned collection owns this complete self-entry draw and land choice.
        return (DRAW_THEN_LAND_ENTRY_TEMPLATE, (*draw[1], *collection[1]), None,
                (*draw[3], *collection[3]))

    added_life = re.fullmatch(
        r"You gain 3 life and (?P<body>draw a card, then you may put a land card "
        r"from your hand onto the battlefield\.)",
        text.strip(), re.I,
    )
    if added_life is not None:
        text = added_life["body"]
    match = re.fullmatch(
        r'(?P<draw>(?:You )?draw [^.]+?)(?:, then|\.)(?: then)? '
        r'(?P<entry>you may put .+)\.', text.strip(), re.IGNORECASE,
    )
    if match is None:
        return None
    draw = fixed_draw_effect_template(match['draw'] + '.')
    entry_text, separator, tail = match["entry"].partition(". ")
    entry = fixed_private_hand_entry_effect_template(entry_text + ".")
    if (
        draw is None or entry is None or draw[2] is not None
        or len(draw[1]) != 1 or draw[1][0].get('op') != 'draw'
    ):
        return None
    mechanics = tuple(dict.fromkeys(("closed-effect-program", *draw[3], *entry.mechanics)))
    if separator:
        conditional_entry = _hand_entry_subtype_life_effect(entry, tail)
        if conditional_entry is None:
            return None
        return ("fixed-draw-then-private-hand-entry-subtype-life-v1",
                (*draw[1], conditional_entry), None, mechanics)
    if added_life is not None:
        life = {"op": "life", "player": "$controller", "delta": 3}
        return ("fixed-life-draw-then-private-land-entry-v1", (life, *draw[1], *entry.effects),
                None, (*mechanics, "cr-119-life"))
    return ("fixed-draw-then-private-hand-entry-v1", (*draw[1], *entry.effects), None, mechanics)


def cast_x_draw_then_hand_entry_spell_compiler(fallback):
    from ..hand_entry_queries import cast_x_permanent_hand_query
    from ..query_effect_amount_model import CastXAmountSpec

    pattern = re.compile(
        r"Draw X cards\. Then you may put a permanent card with mana value X or less "
        r"from your hand onto the battlefield tapped\.",
        re.IGNORECASE,
    )

    def compile_spell(text, **context):
        if pattern.fullmatch(" ".join(text.split())) is not None:
            effects = (
                {"op": "draw", "player": "$controller", "count": CastXAmountSpec().to_dict(), "private": True},
                {"op": "put_card_from_hand", "player": "$controller",
                 "query": cast_x_permanent_hand_query(), "tapped": True},
            )
            mechanics = (
                "closed-effect-program",
                "declared-effect-amount",
                "cr-121-drawing-a-card",
                FIXED_PRIVATE_HAND_ENTRY_MECHANIC,
                "fixed-public-zone-move",
            )
            return ("cast-x-draw-then-bounded-hand-entry-v1", effects, None, mechanics)
        return fallback(text, **context)

    return compile_spell


def source_departure_land_bounded_hand_node(*, node_id, line, material_line, span, card_name,
                                            capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.hand_entry_followup import (
        DEPARTURE_DRAW_LAND_BOUNDED_HAND_TEMPLATE, departure_draw_land_bounded_hand_effects,
    )
    from ..rules.source_references import SourceReferenceSpec
    from .dependency_gate import dependency_gate
    from .ir_model import OracleNode

    match = re.fullmatch(
        r"When (?P<source>.+?) leaves the battlefield, draw a card, then you may put a permanent card "
        r"with mana value less than or equal to the number of lands you control from your hand "
        r"onto the battlefield tapped[.]",
        material_line, re.I,
    )
    if match is None or (match["source"].casefold() not in {"this creature", "this permanent"}
                         and not SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    effects = departure_draw_land_bounded_hand_effects()
    mechanics = ("closed-effect-program", "cr-121-drawing-a-card", FIXED_PRIVATE_HAND_ENTRY_MECHANIC,
                 "fixed-public-zone-move", "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change")
    gate = dependency_gate(mechanics=mechanics, effects=effects, target_schema=None, trusted_mechanics=frozenset(),
                          capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = gate.blocked_residuals(residuals, text=line, span=span,
        reason="Departure draw and private hand entry require their live land count and ordered choice",)
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.leave.self", effects=effects, mechanics=mechanics, lowerable=True, exact=not blocked,
        template_id=DEPARTURE_DRAW_LAND_BOUNDED_HAND_TEMPLATE, residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        **gate.node_capabilities(),
    )


def landfall_hand_entry_node(*, node_id, line, material_line, span, capability_registry,
                             capability_profile, residuals):
    from ..rules.hand_entry_followup import LANDFALL_HAND_ENTRY_VERSION, decode_hand_entry_followup
    from ..rules.landfall_plains_return import LAND_CONDITION
    from ..rules.reanimation_followup import (
        LANDFALL_ENTRY_TEMPLATE, LandfallHandEntry, landfall_entry_dependencies,
    )
    from .gated_node import build_gated_triggered_node

    text = " ".join(material_line.split()).casefold()
    text = text.removeprefix("landfall — ").removeprefix("landfall - ")
    prefix = "whenever a land you control enters, "
    if not text.startswith(prefix):
        return None
    entry_text, separator, tail = text[len(prefix):].partition(". ")
    if (not separator or entry_text != "you may put a creature card from your hand onto the battlefield"
            or tail != ("that creature gains haste. at the beginning of the next end step, "
                        "put it on the bottom of your library. when you do, draw a card.")):
        return None
    entry = fixed_private_hand_entry_effect_template(entry_text + ".")
    if entry is None:
        return None
    effect = {**entry.effects[0], "schema_version": LANDFALL_HAND_ENTRY_VERSION,
              "followup": LandfallHandEntry().to_dict()}
    decode_hand_entry_followup(effect)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, event="land.enter", event_condition=thaw_value(LAND_CONDITION),
        effects=(effect,), template_id=LANDFALL_ENTRY_TEMPLATE,
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change", *entry.mechanics),
        dependencies=landfall_entry_dependencies(), capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        reason="Landfall requires a private creature entry, linked haste, delayed return and reflexive draw",
    )


def fixed_private_hand_entry_followup_template(text):
    from ..rules.hand_entry_followup import HAND_ENTRY_FOLLOWUP_VERSION, decode_hand_entry_followup
    from .reanimation_followup_templates import fixed_battlefield_entry_followup

    entry_text, separator, tail = text.strip().partition(". ")
    if not separator or "haste" not in tail.casefold():
        return None
    entry = fixed_private_hand_entry_effect_template(entry_text)
    if entry is None:
        return None
    queries = decode_hand_entry_queries(entry.effects[0]["query"])
    receiver_types = set(queries[0].types_all).intersection(*(query.types_all for query in queries[1:]))
    followup = fixed_battlefield_entry_followup(tail, receiver_types=receiver_types)
    if followup is None:
        return None
    effect = {**entry.effects[0], "schema_version": HAND_ENTRY_FOLLOWUP_VERSION, "followup": followup.to_dict()}
    try:
        decode_hand_entry_followup(effect)
    except ValueError:
        return None
    template = entry.template_id.removesuffix("-v1") + f"-{followup.haste_duration}-sacrifice-v2"
    return (template, (effect,), None, entry.mechanics)


__all__ = [
    "FIXED_PRIVATE_HAND_ENTRY_CAPABILITY",
    "FIXED_PRIVATE_HAND_ENTRY_MECHANIC",
    "FixedPrivateHandEntryTemplate",
    "fixed_private_hand_entry_effect_template",
]
