"""P2 auto-discovered compiler wiring for ``quorune/rules/p2_linked_zone_etb.py``.

Wires the five ``p2-fly-etb`` linked zone-change flyer cards into ``compile_oracle_card``
via ``quorune.compiler.p2_face_registry`` (``P2_FACE_HANDLERS``) without editing
``quorune/oracle_ir.py`` or any registry/evidence JSON file.

Cards wired:
- ``Angel of Serenity`` (#195)
- ``Day of the Dragons``
- ``Demanding Dragon``
- ``Malfegor``
- ``Opportunistic Dragon``
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_linked_zone_etb import (
    ANGEL_OF_SERENITY_PAIR,
    CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN,
    CAPABILITY_DAY_CREATURE_DRAGON_SWAP,
    CAPABILITY_DEMANDING_PUNISHER_DAMAGE,
    CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC,
    CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK,
    DAY_OF_THE_DRAGONS_PAIR,
    DEMANDING_DRAGON_DAMAGE,
    FAMILY_ID,
    angel_of_serenity_target_schema,
    demanding_dragon_target_schema,
    opportunistic_dragon_target_schema,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, normalize_line, rewrite_residual_nodes


_SHARED_TRIGGER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

ANGEL_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN,
            "zone.linked_exile_return.batch_ability_pair",
            "zone.change.destination_replacement",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
DAY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_DAY_CREATURE_DRAGON_SWAP,
            "zone.linked_exile_return.batch_ability_pair",
            "zone.change.destination_replacement",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
DEMANDING_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_DEMANDING_PUNISHER_DAMAGE,
            "damage.amount.positive",
            "choice.affected_player.fixed_sacrifice",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
MALFEGOR_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC,
            "choice.affected_player.fixed_controller_discard",
            "choice.affected_player.fixed_sacrifice",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
OPPORTUNISTIC_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK,
            "continuous.control.fixed_resolution",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)


@dataclass(frozen=True, slots=True)
class _WiredTriggerSpec:
    expected_text: str
    event: str
    template_id: str
    effect_spec: Mapping[str, Any]
    mechanics: tuple[str, ...]
    reason: str
    target_schema: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class _WiredCardSpec:
    face_name: str
    expected_node_count: int
    prefix_exact_count: int
    dependencies: tuple[str, ...]
    triggers: tuple[_WiredTriggerSpec, ...]


_CARD_SPECS: dict[str, _WiredCardSpec] = {
    "Angel of Serenity": _WiredCardSpec(
        face_name="Angel of Serenity",
        expected_node_count=3,
        prefix_exact_count=1,
        dependencies=ANGEL_DEPS,
        triggers=(
            _WiredTriggerSpec(
                expected_text=(
                    "When this creature enters, you may exile up to three other target creatures "
                    "from the battlefield and/or creature cards from graveyards."
                ),
                event="permanent.enter.self",
                template_id="p2-angel-of-serenity-etb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.angel_of_serenity_etb",
                    "family": FAMILY_ID,
                    "binding_id": ANGEL_OF_SERENITY_PAIR,
                    "optional": True,
                },
                target_schema=angel_of_serenity_target_schema(),
                mechanics=(
                    FAMILY_ID,
                    "cr-115-targets",
                    "cr-400-7-object-identity",
                    "cr-603-5-optional-trigger",
                    "cr-607-2a-linked-abilities",
                ),
                reason=(
                    "Angel of Serenity requires linked optional exile of up to three other "
                    "creatures and/or graveyard creature cards."
                ),
            ),
            _WiredTriggerSpec(
                expected_text=(
                    "When this creature leaves the battlefield, return the exiled cards to their "
                    "owners' hands."
                ),
                event="permanent.leave.self",
                template_id="p2-angel-of-serenity-ltb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.angel_of_serenity_ltb",
                    "family": FAMILY_ID,
                    "binding_id": ANGEL_OF_SERENITY_PAIR,
                    "destination": "hand",
                },
                mechanics=(
                    FAMILY_ID,
                    "cr-400-7-object-identity",
                    "cr-607-2a-linked-abilities",
                ),
                reason=(
                    "Angel of Serenity requires linked LTB return of surviving exiled cards to "
                    "their owners' hands."
                ),
            ),
        ),
    ),
    "Day of the Dragons": _WiredCardSpec(
        face_name="Day of the Dragons",
        expected_node_count=2,
        prefix_exact_count=0,
        dependencies=DAY_DEPS,
        triggers=(
            _WiredTriggerSpec(
                expected_text=(
                    "When this enchantment enters, exile all creatures you control. Then create "
                    "that many 5/5 red Dragon creature tokens with flying."
                ),
                event="permanent.enter.self",
                template_id="p2-day-of-the-dragons-etb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.day_of_the_dragons_etb",
                    "family": FAMILY_ID,
                    "binding_id": DAY_OF_THE_DRAGONS_PAIR,
                },
                mechanics=(
                    FAMILY_ID,
                    "cr-111-tokens",
                    "cr-607-2a-linked-abilities",
                ),
                reason=(
                    "Day of the Dragons requires linked exile of all controlled creatures and "
                    "creation of that many 5/5 red Dragon tokens with flying."
                ),
            ),
            _WiredTriggerSpec(
                expected_text=(
                    "When this enchantment leaves the battlefield, sacrifice all Dragons you "
                    "control. Then return the exiled cards to the battlefield under your control."
                ),
                event="permanent.leave.self",
                template_id="p2-day-of-the-dragons-ltb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.day_of_the_dragons_ltb",
                    "family": FAMILY_ID,
                    "binding_id": DAY_OF_THE_DRAGONS_PAIR,
                },
                mechanics=(
                    FAMILY_ID,
                    "cr-400-7-object-identity",
                    "cr-607-2a-linked-abilities",
                    "cr-701-17a-sacrifice",
                ),
                reason=(
                    "Day of the Dragons requires LTB Dragon sacrifice followed by linked return "
                    "of exiled nontoken cards under your control."
                ),
            ),
        ),
    ),
    "Demanding Dragon": _WiredCardSpec(
        face_name="Demanding Dragon",
        expected_node_count=2,
        prefix_exact_count=1,
        dependencies=DEMANDING_DEPS,
        triggers=(
            _WiredTriggerSpec(
                expected_text=(
                    "When this creature enters, it deals 5 damage to target opponent unless that "
                    "player sacrifices a creature of their choice."
                ),
                event="permanent.enter.self",
                template_id="p2-demanding-dragon-etb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.demanding_dragon_etb",
                    "family": FAMILY_ID,
                    "damage_amount": DEMANDING_DRAGON_DAMAGE,
                },
                target_schema=demanding_dragon_target_schema(),
                mechanics=(
                    FAMILY_ID,
                    "cr-115-targets",
                    "cr-118-12-unless-punisher",
                    "cr-120-2b-damage",
                    "cr-608-2h-last-known-information",
                ),
                reason=(
                    "Demanding Dragon requires target-opponent punisher handling (sacrifice a "
                    "creature of their choice or take 5 damage with LKI source preservation)."
                ),
            ),
        ),
    ),
    "Malfegor": _WiredCardSpec(
        face_name="Malfegor",
        expected_node_count=2,
        prefix_exact_count=1,
        dependencies=MALFEGOR_DEPS,
        triggers=(
            _WiredTriggerSpec(
                expected_text=(
                    "When Malfegor enters, discard your hand. Each opponent sacrifices a creature "
                    "of their choice for each card discarded this way."
                ),
                event="permanent.enter.self",
                template_id="p2-malfegor-etb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.malfegor_etb",
                    "family": FAMILY_ID,
                },
                mechanics=(
                    FAMILY_ID,
                    "cr-101-4-apnap",
                    "cr-701-8a-discard",
                    "cr-701-17a-sacrifice",
                ),
                reason=(
                    "Malfegor requires mandatory hand discard followed by APNAP opponent choice "
                    "and simultaneous sacrifice of one creature per discarded card."
                ),
            ),
        ),
    ),
    "Opportunistic Dragon": _WiredCardSpec(
        face_name="Opportunistic Dragon",
        expected_node_count=2,
        prefix_exact_count=1,
        dependencies=OPPORTUNISTIC_DEPS,
        triggers=(
            _WiredTriggerSpec(
                expected_text=(
                    "When this creature enters, choose target Human or artifact an opponent "
                    "controls. For as long as this creature remains on the battlefield, gain "
                    "control of that permanent, it loses all abilities, and it can't attack or block."
                ),
                event="permanent.enter.self",
                template_id="p2-opportunistic-dragon-etb-v1",
                effect_spec={
                    "op": "p2_linked_zone_etb.opportunistic_dragon_etb",
                    "family": FAMILY_ID,
                },
                target_schema=opportunistic_dragon_target_schema(),
                mechanics=(
                    FAMILY_ID,
                    "cr-115-targets",
                    "cr-508-1c-cant-attack",
                    "cr-509-1b-cant-block",
                    "cr-611-2b-source-duration",
                    "cr-613-1b-control-layer",
                    "cr-613-1f-ability-layer",
                ),
                reason=(
                    "Opportunistic Dragon requires source-presence-bound control, ability "
                    "removal, and attack/block prohibition on a target opponent Human or artifact."
                ),
            ),
        ),
    ),
}


def _normalize_line(value: str) -> str:
    return normalize_line(value)


def _node_specs_for(spec: _WiredCardSpec) -> tuple[NodeWireSpec, ...]:
    return tuple(
        NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event=trig.event,
            expected_event=trig.event,
            event_condition={"field": "source", "op": "is", "value": "self"},
            template_id=trig.template_id,
            effects=(dict(trig.effect_spec),),
            capability_deps=spec.dependencies,
            reason=trig.reason,
            mechanics=trig.mechanics,
            target_schema=trig.target_schema,
            node_index=spec.prefix_exact_count + offset,
            exact_material=trig.expected_text,
        )
        for offset, trig in enumerate(spec.triggers)
    )


def _compile_spec_faces(
    spec: _WiredCardSpec,
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=spec.face_name,
        node_specs=_node_specs_for(spec),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=spec.expected_node_count,
        require_siblings_exact=True,
    )


def _make_handler(spec: _WiredCardSpec) -> P2FaceHandler:
    return build_face_handler(
        spec.face_name,
        _node_specs_for(spec),
        expected_node_count=spec.expected_node_count,
        require_siblings_exact=True,
        required_capabilities=spec.dependencies,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = tuple(
    _make_handler(_CARD_SPECS[name]) for name in sorted(_CARD_SPECS)
)


__all__ = [
    "ANGEL_DEPS",
    "DAY_DEPS",
    "DEMANDING_DEPS",
    "MALFEGOR_DEPS",
    "OPPORTUNISTIC_DEPS",
    "P2_FACE_HANDLERS",
]
