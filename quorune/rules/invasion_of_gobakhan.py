"""Typed rule contracts and taxed-exile permission for Invasion of Gobakhan // Lightshield Array (#121).

Oracle text:
    Front — Invasion of Gobakhan ({1}{W}, Battle — Siege, Defense 3):
        (As a Siege enters, choose an opponent to protect it. You and others can
        attack it. When it's defeated, exile it, then cast it transformed.)
        When this Siege enters, look at target opponent's hand. You may exile a
        nonland card from it. For as long as that card remains exiled, its owner
        may play it. A spell cast this way costs {2} more to cast.

    Back — Lightshield Array (Enchantment):
        At the beginning of your end step, put a +1/+1 counter on each creature
        that attacked this turn.
        Sacrifice this enchantment: Creatures you control gain hexproof and
        indestructible until end of turn.

This module is intentionally isolated (zero locked-file edits). See ``ENGINE_HOOKS``
for the exact 1-2 line hooks needed in unlocked/shared casting and permission layers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..replacement.immutable import FrozenMap

FRONT_NAME = "Invasion of Gobakhan"
BACK_NAME = "Lightshield Array"
FRONT_DEFENSE = 3

ETB_CAPABILITY = "hand.look_and_exile.nonland_owner_play_tax"
END_STEP_CAPABILITY = "trigger.end_step.counters_on_attackers_this_turn"
SAC_PROTECTION_CAPABILITY = "activation.sacrifice_self.team_hexproof_indestructible"

ETB_MECHANIC = "invasion-of-gobakhan-hand-exile-tax"
END_STEP_MECHANIC = "lightshield-array-end-step-attacker-counters"
SAC_PROTECTION_MECHANIC = "lightshield-array-sacrifice-hexproof-indestructible"

ETB_OPERATION = "look_opponent_hand_may_exile_nonland_owner_play_tax"
END_STEP_OPERATION = "put_plus1_plus1_on_creatures_attacked_this_turn"
SAC_PROTECTION_OPERATION = "grant_controlled_creatures_hexproof_indestructible_eot"

PERMISSION_KEY = "gobakhan_taxed_exile_permission"
GENERIC_TAX = 2

ETB_DEPENDENCIES = (
    ETB_CAPABILITY,
    "casting.lifecycle.owner_paid_exile_incarnation",
    "zone.change.destination_replacement",
    "target.revalidate_resolution",
)

END_STEP_DEPENDENCIES = (
    END_STEP_CAPABILITY,
    "trigger.placement.apnap",
)

SAC_PROTECTION_DEPENDENCIES = (
    SAC_PROTECTION_CAPABILITY,
    "activation.cost.sacrifice_source",
)

ETB_PATTERN = re.compile(
    r"When this Siege enters, look at target opponent['’]s hand\. "
    r"You may exile a nonland card from it\. "
    r"For as long as that card remains exiled, its owner may play it\. "
    r"A spell cast this way costs \{2\} more to cast\.?",
    re.IGNORECASE,
)

END_STEP_PATTERN = re.compile(
    r"At the beginning of your end step, put a \+1/\+1 counter on each creature "
    r"that attacked this turn\.?",
    re.IGNORECASE,
)

SAC_PROTECTION_PATTERN = re.compile(
    r"Sacrifice this enchantment:\s*"
    r"Creatures you control gain hexproof and indestructible until end of turn\.?",
    re.IGNORECASE,
)

ENGINE_HOOKS: dict[str, str] = {
    "quorune/rules/zone_action_permissions.py": (
        "In both play/cast permission checks (lines 46 and 98), add "
        "`or gobakhan_exile_play_permission(card, seat) is not None`."
    ),
    "quorune/rules/casting/base_cost_options.py": (
        "Line 69: add `or gobakhan_exile_play_permission(card, seat) is not None`. "
        "Line 150: add `tax += gobakhan_exile_cast_tax(card, seat)`."
    ),
}


@dataclass(frozen=True, slots=True)
class GobakhanTaxedExilePermission:
    """Closed identity record granting an exiled card's owner play permission with {2} spell tax."""

    schema_version: int
    owner: str
    logical_object_id: str
    exiled_by: str
    tax_generic: int = GENERIC_TAX

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("GobakhanTaxedExilePermission requires schema_version == 1")
        if any(
            type(v) is not str or not v
            for v in (self.owner, self.logical_object_id, self.exiled_by)
        ):
            raise ValueError(
                "GobakhanTaxedExilePermission requires owner, logical_object_id, and exiled_by"
            )
        if type(self.tax_generic) is not int or self.tax_generic != GENERIC_TAX:
            raise ValueError(f"GobakhanTaxedExilePermission tax_generic must be {GENERIC_TAX}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "owner": self.owner,
            "logical_object_id": self.logical_object_id,
            "exiled_by": self.exiled_by,
            "tax_generic": self.tax_generic,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> GobakhanTaxedExilePermission:
        expected = {
            "schema_version",
            "owner",
            "logical_object_id",
            "exiled_by",
            "tax_generic",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("GobakhanTaxedExilePermission record has a closed schema")
        return cls(
            schema_version=value["schema_version"],
            owner=value["owner"],
            logical_object_id=value["logical_object_id"],
            exiled_by=value["exiled_by"],
            tax_generic=value["tax_generic"],
        )


def etb_effect() -> dict[str, Any]:
    return {
        "op": ETB_OPERATION,
        "schema_version": 1,
        "target": "$target.0",
        "controller": "$controller",
        "tax_generic": GENERIC_TAX,
        "optional": True,
        "exclude_types": ["land"],
    }


def etb_target_schema() -> dict[str, Any]:
    return {
        "categories": ["player"],
        "relation": "opponent",
        "count": 1,
    }


def end_step_effect() -> dict[str, Any]:
    return {
        "op": END_STEP_OPERATION,
        "schema_version": 1,
        "counter": "+1/+1",
        "amount": 1,
    }


def sac_protection_effect() -> dict[str, Any]:
    return {
        "op": SAC_PROTECTION_OPERATION,
        "schema_version": 1,
        "controller": "$controller",
        "keywords": ["hexproof", "indestructible"],
        "duration": "until_end_of_turn",
    }


def look_at_opponent_hand_exile_tax_template(text: str):
    if not ETB_PATTERN.fullmatch(" ".join(str(text or "").split())):
        return None
    return (
        "invasion-of-gobakhan-etb-v1",
        (etb_effect(),),
        etb_target_schema(),
        (ETB_MECHANIC, "cr-115-targets"),
    )


def lightshield_end_step_counters_template(text: str):
    if not END_STEP_PATTERN.fullmatch(" ".join(str(text or "").split())):
        return None
    return (
        "lightshield-array-end-step-v1",
        (end_step_effect(),),
        None,
        (END_STEP_MECHANIC,),
    )


def lightshield_sacrifice_protection_template(text: str):
    if not SAC_PROTECTION_PATTERN.fullmatch(" ".join(str(text or "").split())):
        return None
    return (
        "lightshield-array-sac-protect-v1",
        (sac_protection_effect(),),
        None,
        (SAC_PROTECTION_MECHANIC,),
    )


def etb_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if (
        ETB_MECHANIC in set(mechanic_ids or ())
        and len(effects) == 1
        and FrozenMap(effects[0]) == FrozenMap(etb_effect())
        and target_schema is not None
        and FrozenMap(target_schema) == FrozenMap(etb_target_schema())
    ):
        return ETB_DEPENDENCIES
    return ()


def end_step_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if (
        target_schema is None
        and END_STEP_MECHANIC in set(mechanic_ids or ())
        and len(effects) == 1
        and FrozenMap(effects[0]) == FrozenMap(end_step_effect())
    ):
        return END_STEP_DEPENDENCIES
    return ()


def sac_protection_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if (
        target_schema is None
        and SAC_PROTECTION_MECHANIC in set(mechanic_ids or ())
        and len(effects) == 1
        and FrozenMap(effects[0]) == FrozenMap(sac_protection_effect())
    ):
        return SAC_PROTECTION_DEPENDENCIES
    return ()


def grant_gobakhan_exile_play(card: Any, *, exiled_by: str) -> GobakhanTaxedExilePermission:
    """Attach a Gobakhan taxed play permission to a face-up exiled card."""
    if card.zone != "exile" or getattr(card, "face_down", False) or not getattr(card, "is_card_object", True):
        raise ValueError("Gobakhan exile permission requires a face-up exiled card")
    permission = GobakhanTaxedExilePermission(
        schema_version=1,
        owner=card.owner,
        logical_object_id=card.logical_object_id,
        exiled_by=exiled_by,
        tax_generic=GENERIC_TAX,
    )
    card.annotations[PERMISSION_KEY] = permission.to_dict()
    return permission


def gobakhan_exile_play_permission(card: Any, seat: str) -> GobakhanTaxedExilePermission | None:
    """Return the active permission if ``seat`` may play ``card`` from exile under Gobakhan."""
    if (
        getattr(card, "zone", None) != "exile"
        or getattr(card, "owner", None) != seat
        or getattr(card, "face_down", False)
        or not getattr(card, "is_card_object", True)
    ):
        return None
    raw = getattr(card, "annotations", {}).get(PERMISSION_KEY)
    if raw is None:
        return None
    try:
        permission = GobakhanTaxedExilePermission.from_dict(dict(raw))
    except (TypeError, ValueError, KeyError):
        return None
    if (permission.owner, permission.logical_object_id) != (seat, card.logical_object_id):
        return None
    return permission


def gobakhan_exile_cast_tax(card: Any, seat: str, *, as_spell: bool = True) -> int:
    """Return the generic mana tax ({2}) for spells cast via Invasion of Gobakhan's exile.

    Unlike Soul Partition, the tax applies to any spell cast this way regardless of
    who exiled it. Land plays are not spells and incur no tax.
    """
    if not as_spell:
        return 0
    permission = gobakhan_exile_play_permission(card, seat)
    if permission is None:
        return 0
    return permission.tax_generic


def compile_invasion_of_gobakhan_faces(
    faces: tuple[Any, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Invasion of Gobakhan front n1 and Lightshield Array back n1 under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name == FRONT_NAME and len(nodes) == 1:
            line0 = " ".join(material_line_for(nodes[0].text).split())
            tpl = look_at_opponent_hand_exile_tax_template(line0)
            if tpl is not None:
                template_id, effects, target_schema, mechanics = tpl
                residuals: list[Any] = []
                gate = explicit_capabilities_gate(
                    ETB_DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
                closure = gate.closure
                span = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
                text = face.oracle_text[span.start:span.end]
                blocked = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason="Invasion of Gobakhan requires hand look/exile with owner play and {2} spell tax.",
                        blockers=gate.blockers,
                    ),
                ) if gate.blockers else ()
                node0 = OracleNode(
                    node_id=nodes[0].node_id,
                    kind="triggered_ability",
                    text=text,
                    span=span,
                    active_zone="battlefield",
                    event="permanent.enter.self",
                    # Hand-exile resolution and taxed play live in dedicated choice/permission hooks.
                    lowerable=False,
                    exact=not blocked,
                    template_id=template_id,
                    effects=tuple(effects),
                    target_schema=target_schema,
                    mechanics=tuple(mechanics),
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
                updated.append(
                    OracleFaceIR(
                        face_id=face.face_id,
                        face_name=face.face_name,
                        oracle_text=face.oracle_text,
                        nodes=(node0,),
                        residuals=tuple(residuals),
                    )
                )
                continue
        if face.face_name == BACK_NAME and len(nodes) == 2 and not nodes[1].residual_ids:
            line0 = " ".join(material_line_for(nodes[0].text).split())
            tpl = lightshield_end_step_counters_template(line0)
            if tpl is not None:
                template_id, effects, target_schema, mechanics = tpl
                residuals = []
                gate = explicit_capabilities_gate(
                    END_STEP_DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
                closure = gate.closure
                span = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
                text = face.oracle_text[span.start:span.end]
                blocked = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason="Lightshield Array requires end-step +1/+1 counter trigger for creatures that attacked this turn.",
                        blockers=gate.blockers,
                    ),
                ) if gate.blockers else ()
                node0 = OracleNode(
                    node_id=nodes[0].node_id,
                    kind="triggered_ability",
                    text=text,
                    span=span,
                    active_zone="battlefield",
                    event="step.begin",
                    # End-step attacker counter resolution lives in dedicated semantic_choices hook.
                    lowerable=False,
                    exact=not blocked,
                    template_id=template_id,
                    effects=tuple(effects),
                    target_schema=target_schema,
                    mechanics=tuple(mechanics),
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
                updated.append(
                    OracleFaceIR(
                        face_id=face.face_id,
                        face_name=face.face_name,
                        oracle_text=face.oracle_text,
                        nodes=(node0, nodes[1]),
                        residuals=tuple(residuals),
                    )
                )
                continue
        updated.append(face)
    return tuple(updated)
