"""Neutral runtime and validation owner for ETB each-opponent token and party-drain effects.

Covers two generalized CR patterns while reusing existing trusted owners (0 new capabilities):
1. CR 111.1, 508.1d, 509.1b:
   "When this creature enters, each opponent creates a <P>/<T> <color> <Subtype> creature token
   with \"This token can't block\" and \"Creatures you control attack each combat if able.\""
   Reuses ``quorune.token_creation.create_distributed_tokens`` and
   ``DeclarationRestrictionTemplate`` (``intrinsic-block-prohibition-v1``).
2. CR 119.3, 700.8:
   "When this creature enters, each opponent loses X life and you gain X life, where X is
   the number of creatures in your party."
   Reuses ``quorune.self_cast_reductions.PartyRoles`` and
   ``quorune.life_state.commit_life_changes`` with ``TeamLedger``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from ..ability_fragments import ability_fragment_to_dict
from ..combat_constraints import DeclarationRequirement
from ..creature_subtypes import canonical_creature_subtype
from ..declaration_fragments import DeclarationRestrictionTemplate
from ..fixed_token_production import (
    fixed_creature_token_characteristics,
    fixed_ordinary_token_name,
)
from ..life_state import LifeChange, commit_life_changes, plan_life_changes
from ..replacement.immutable import thaw_value
from ..self_cast_reductions import PartyRoles
from ..team import TeamLedger
from .effect_shape_walkers import contains_nested_key


FIELD = "etb_each_opponent_effect_version"
VERSION = 1
SPEC_FIELD = "etb_each_opponent_effect"

OPERATION_OPPONENT_TOKEN = "etb_each_opponent_declaration_token"
OPERATION_PARTY_DRAIN = "etb_each_opponent_party_drain"
OPERATIONS = frozenset({OPERATION_OPPONENT_TOKEN, OPERATION_PARTY_DRAIN})

TEMPLATE_OPPONENT_TOKEN = "etb-each-opponent-declaration-token-v1"
TEMPLATE_PARTY_DRAIN = "etb-each-opponent-party-drain-v1"

OPPONENT_TOKEN_MECHANIC = "etb-each-opponent-declaration-token"
PARTY_DRAIN_MECHANIC = "etb-each-opponent-party-drain"

CONTROLLED_ATTACK_EACH_COMBAT_TEMPLATE_ID = "controlled-creatures-attack-each-combat-v1"
CONTROLLED_ATTACK_EACH_COMBAT_RULE = "controlled_creatures_attack_each_combat"
CONTROLLED_ATTACK_ANNOTATION = "controlled_attack_each_combat"

# Reuses existing trusted capabilities only (0 new capabilities).
OPPONENT_TOKEN_DEPENDENCIES: tuple[str, ...] = (
    "token.creation.fixed_distributed",
    "token.creation.fixed_definition",
    "combat.declaration.typed_components",
)
PARTY_DRAIN_DEPENDENCIES: tuple[str, ...] = (
    "life.change.effect",
)

SELF_BLOCK_PROHIBITION = DeclarationRestrictionTemplate(
    template_id="intrinsic-block-prohibition-v1",
    declarations=("block",),
    scope="self",
)

_COLOR_NAME_TO_CODE = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_VALID_COLOR_CODES = frozenset(_COLOR_NAME_TO_CODE.values())
_ENTRY_WORDS = r"(?:enters|enters the battlefield)"
_OPPONENT_TOKEN_RE = re.compile(
    rf"^When this creature {_ENTRY_WORDS}, each opponent creates "
    r"(?:a|one) (?P<power>\d+)/(?P<toughness>\d+) (?P<color>white|blue|black|red|green) "
    r"(?P<subtype>[A-Z][a-z]+) creature token with "
    r"\"This token can't block\" and "
    r"\"Creatures you control attack each combat if able\.\"\.?$",
    re.IGNORECASE,
)
_PARTY_DRAIN_RE = re.compile(
    rf"^When this creature {_ENTRY_WORDS}, each opponent loses X life and you gain X life, "
    r"where X is the number of creatures in your party\."
    r"(?:\s*\(Your party consists of up to one each of Cleric, Rogue, Warrior, and Wizard\.\))?$",
    re.IGNORECASE,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_TOKEN_SPEC_KEYS = frozenset(
    {"controller", "power", "toughness", "colors", "subtype", "quantity", "cant_block", "controlled_attack_each_combat"}
)
_ALLOWED_DRAIN_SPEC_KEYS = frozenset({"controller", "metric"})


@dataclass(frozen=True, slots=True)
class EtbOpponentDeclarationTokenSpec:
    """Closed spec for creating a cant-block, forced-attack token for each opponent."""

    controller: str = "$controller"
    power: str = "1"
    toughness: str = "1"
    colors: tuple[str, ...] = ("R",)
    subtype: str = "Pirate"
    quantity: int = 1
    cant_block: bool = True
    controlled_attack_each_combat: bool = True

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        if type(self.power) is not str or not self.power.isdigit():
            raise ValueError("power must be a nonnegative digit string")
        if type(self.toughness) is not str or not self.toughness.isdigit():
            raise ValueError("toughness must be a nonnegative digit string")
        if (
            type(self.colors) is not tuple
            or any(type(c) is not str or c not in _VALID_COLOR_CODES for c in self.colors)
            or len(set(self.colors)) != len(self.colors)
        ):
            raise ValueError("colors must be a tuple of distinct WUBRG codes")
        canonical = canonical_creature_subtype(self.subtype)
        if not canonical or canonical != self.subtype.casefold():
            raise ValueError(f"Unsupported creature subtype: {self.subtype!r}")
        if type(self.quantity) is not int or self.quantity < 1:
            raise ValueError("quantity must be an integer >= 1")
        if type(self.cant_block) is not bool or not self.cant_block:
            raise ValueError("cant_block must be True")
        if (
            type(self.controlled_attack_each_combat) is not bool
            or not self.controlled_attack_each_combat
        ):
            raise ValueError("controlled_attack_each_combat must be True")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "power": self.power,
            "toughness": self.toughness,
            "colors": list(self.colors),
            "subtype": self.subtype,
            "quantity": self.quantity,
            "cant_block": self.cant_block,
            "controlled_attack_each_combat": self.controlled_attack_each_combat,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbOpponentDeclarationTokenSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Opponent declaration token spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_TOKEN_SPEC_KEYS:
            raise ValueError("Opponent declaration token spec has invalid keys")
        colors = data["colors"]
        if not isinstance(colors, list):
            raise ValueError("colors must be a list")
        return cls(
            controller=data["controller"],
            power=data["power"],
            toughness=data["toughness"],
            colors=tuple(colors),
            subtype=data["subtype"],
            quantity=data["quantity"],
            cant_block=data["cant_block"],
            controlled_attack_each_combat=data["controlled_attack_each_combat"],
        )


@dataclass(frozen=True, slots=True)
class EtbPartyDrainSpec:
    """Closed spec for draining each opponent and gaining life equal to party size."""

    controller: str = "$controller"
    metric: str = "party_size"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        if self.metric != "party_size":
            raise ValueError(f"Unsupported drain metric: {self.metric!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"controller": self.controller, "metric": self.metric}

    @classmethod
    def from_dict(cls, raw: Any) -> EtbPartyDrainSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Party drain spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_DRAIN_SPEC_KEYS:
            raise ValueError("Party drain spec has invalid keys")
        return cls(controller=data["controller"], metric=data["metric"])


@dataclass(frozen=True, slots=True)
class EtbOpponentTokenResult:
    opponents: tuple[str, ...]
    created_refs: tuple[str, ...]
    subtype: str


@dataclass(frozen=True, slots=True)
class EtbPartyDrainResult:
    party_size: int
    opponents: tuple[str, ...]
    controller_gain: int
    opponent_losses: tuple[tuple[str, int], ...]


def etb_opponent_declaration_token_effect(
    *,
    power: str = "1",
    toughness: str = "1",
    colors: Sequence[str] = ("R",),
    subtype: str = "Pirate",
    quantity: int = 1,
    controller: str = "$controller",
) -> dict[str, Any]:
    spec = EtbOpponentDeclarationTokenSpec(
        controller=controller,
        power=power,
        toughness=toughness,
        colors=tuple(colors),
        subtype=subtype,
        quantity=quantity,
    )
    return {
        "op": OPERATION_OPPONENT_TOKEN,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def etb_party_drain_effect(*, controller: str = "$controller") -> dict[str, Any]:
    spec = EtbPartyDrainSpec(controller=controller)
    return {
        "op": OPERATION_PARTY_DRAIN,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_etb_each_opponent_effect(
    effect: Mapping[str, Any],
) -> tuple[str, EtbOpponentDeclarationTokenSpec | EtbPartyDrainSpec]:
    if not isinstance(effect, Mapping):
        raise ValueError("Effect must be a mapping")
    data = thaw_value(effect)
    if not isinstance(data, Mapping) or set(data) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("Effect has invalid keys")
    if type(data[FIELD]) is not int or data[FIELD] != VERSION:
        raise ValueError(f"Unsupported {FIELD}: {data[FIELD]!r}")
    op = data["op"]
    if op == OPERATION_OPPONENT_TOKEN:
        return op, EtbOpponentDeclarationTokenSpec.from_dict(data[SPEC_FIELD])
    if op == OPERATION_PARTY_DRAIN:
        return op, EtbPartyDrainSpec.from_dict(data[SPEC_FIELD])
    raise ValueError(f"Unsupported operation: {op!r}")


def compile_etb_each_opponent_template(
    text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Compile either closed ETB each-opponent sentence pattern."""
    if not source_is_permanent or type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    tok = _OPPONENT_TOKEN_RE.fullmatch(normalized)
    if tok is not None:
        subtype = tok["subtype"].title()
        canonical = canonical_creature_subtype(subtype)
        if not canonical:
            return None
        color_code = _COLOR_NAME_TO_CODE[tok["color"].casefold()]
        effect = etb_opponent_declaration_token_effect(
            power=tok["power"],
            toughness=tok["toughness"],
            colors=(color_code,),
            subtype=canonical.title(),
        )
        return (
            TEMPLATE_OPPONENT_TOKEN,
            (effect,),
            None,
            (OPPONENT_TOKEN_MECHANIC, "cr-111-tokens", "cr-508-declare-attackers-step", "cr-509-declare-blockers-step"),
        )
    if _PARTY_DRAIN_RE.fullmatch(normalized) is not None:
        return (
            TEMPLATE_PARTY_DRAIN,
            (etb_party_drain_effect(),),
            None,
            (PARTY_DRAIN_MECHANIC, "cr-119-life", "cr-700-8-party"),
        )
    return None


def etb_each_opponent_effect_node_capabilities(
    effects: Sequence[Mapping[str, Any]],
    target_schema: Any,
) -> tuple[str, ...] | None:
    if not any(isinstance(e, Mapping) and (FIELD in e or e.get("op") in OPERATIONS) for e in effects):
        return None
    if target_schema is not None or len(effects) != 1:
        return ()
    try:
        op, _ = parse_etb_each_opponent_effect(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return OPPONENT_TOKEN_DEPENDENCIES if op == OPERATION_OPPONENT_TOKEN else PARTY_DRAIN_DEPENDENCIES


def etb_each_opponent_effect_runtime_dependencies(program: Any) -> tuple[str, ...]:
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id") if isinstance(provenance, Mapping) else None
    effects = getattr(program, "effects", ())
    has_field = contains_nested_key((effects, getattr(program, "handlers", ())), FIELD)
    if not has_field and template_id not in (TEMPLATE_OPPONENT_TOKEN, TEMPLATE_PARTY_DRAIN):
        return ()
    caps = etb_each_opponent_effect_node_capabilities(effects, getattr(program, "target_schema", None))
    return caps or ()


def _active_opponents_apnap(host: Any, actor: str) -> tuple[str, ...]:
    ledger = TeamLedger.read(host.state)
    apnap = tuple(host.apnap_order()) if callable(getattr(host, "apnap_order", None)) else tuple(host.active_seats)
    result: list[str] = []
    for seat in apnap:
        player = host.state.players.get(seat)
        if player is None or not getattr(player, "in_game", True):
            continue
        if ledger.are_opponents(actor, seat):
            result.append(seat)
    return tuple(result)


def resolve_etb_opponent_declaration_token(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_ref: str,
    reason: str = OPERATION_OPPONENT_TOKEN,
    replacement_selections: Sequence[Any] = (),
) -> EtbOpponentTokenResult:
    """Create a cant-block, forced-attack creature token for each active opponent."""
    from ..errors import GameRuleError
    from ..token_creation import create_distributed_tokens

    try:
        op, spec = parse_etb_each_opponent_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if op != OPERATION_OPPONENT_TOKEN or not isinstance(spec, EtbOpponentDeclarationTokenSpec):
        raise GameRuleError("Expected opponent declaration token effect")
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError("Actor must be an active seat")
    if type(stack_ref) is not str or not stack_ref.strip():
        raise GameRuleError("stack_ref must be a nonempty string")

    opponents = _active_opponents_apnap(host, actor)
    if not opponents:
        return EtbOpponentTokenResult(opponents=(), created_refs=(), subtype=spec.subtype)

    characteristics = fixed_creature_token_characteristics(
        ("Creature",),
        spec.subtype,
        list(spec.colors),
        spec.power,
        spec.toughness,
    )
    characteristics["ability_fragments"] = [ability_fragment_to_dict(SELF_BLOCK_PROHIBITION)]
    token_payload = {
        "name": fixed_ordinary_token_name(spec.subtype),
        "quantity": spec.quantity,
        "characteristics": characteristics,
    }
    created_refs = create_distributed_tokens(
        host,
        opponents,
        token=token_payload,
        stack_ref=stack_ref,
        reason=reason,
        replacement_selections=replacement_selections,
    )
    for card in host.state.cards.values():
        if card.ref in created_refs:
            ann = dict(card.annotations) if isinstance(card.annotations, Mapping) else {}
            ann[CONTROLLED_ATTACK_ANNOTATION] = True
            ann["cant_block"] = True
            ann["ability_fragments"] = [ability_fragment_to_dict(SELF_BLOCK_PROHIBITION)]
            card.annotations = ann
    return EtbOpponentTokenResult(
        opponents=opponents,
        created_refs=tuple(created_refs),
        subtype=spec.subtype,
    )


def resolve_etb_party_drain(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_item: Any | None = None,
    reason: str = OPERATION_PARTY_DRAIN,
) -> EtbPartyDrainResult:
    """Resolve CR 700.8 party size at resolution; each opponent loses X and actor gains X."""
    from ..errors import GameRuleError

    try:
        op, spec = parse_etb_each_opponent_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if op != OPERATION_PARTY_DRAIN or not isinstance(spec, EtbPartyDrainSpec):
        raise GameRuleError("Expected party drain effect")
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError("Actor must be an active seat")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    party_size = PartyRoles.for_player(host, actor).size
    opponents = _active_opponents_apnap(host, actor)
    if party_size <= 0:
        host._log(
            actor,
            "effect.life",
            f"{actor} party size is 0; no life changed.",
            {"party_size": 0, "opponents": list(opponents), "reason": reason},
            importance=2,
            changed_players=[],
        )
        return EtbPartyDrainResult(
            party_size=0,
            opponents=opponents,
            controller_gain=0,
            opponent_losses=tuple((opp, 0) for opp in opponents),
        )

    changes = tuple(LifeChange(opp, -party_size) for opp in opponents) + (LifeChange(actor, party_size),)
    before_life = {seat: int(host.state.players[seat].life) for seat in (*opponents, actor)}
    plan = plan_life_changes(host, changes)
    commit_life_changes(host, plan)
    losses = tuple((opp, before_life[opp] - int(host.state.players[opp].life)) for opp in opponents)
    gain = int(host.state.players[actor].life) - before_life[actor]
    host._log(
        actor,
        "effect.life",
        f"{actor} drained {party_size} life from {len(opponents)} opponent(s) (party size {party_size}).",
        {
            "party_size": party_size,
            "opponents": list(opponents),
            "controller_gain": gain,
            "opponent_losses": dict(losses),
            "reason": reason,
        },
        importance=2,
        changed_players=sorted({*opponents, actor}),
    )
    return EtbPartyDrainResult(
        party_size=party_size,
        opponents=opponents,
        controller_gain=gain,
        opponent_losses=losses,
    )


def controlled_attack_each_combat_requirements(
    host: Any,
    attacker: Any,
) -> tuple[DeclarationRequirement, ...]:
    """Emit CR 508.1d attack requirement when attacker's controller controls a forcing permanent."""
    controller = getattr(attacker, "controller", None)
    if type(controller) is not str or not controller:
        return ()
    player = host.state.players.get(controller)
    if player is None:
        return ()
    sources = [
        card
        for oid in player.zones.get("battlefield", ())
        if (card := host.state.cards.get(oid)) is not None
        and card.zone == "battlefield"
        and card.controller == controller
        and not card.phased_out
        and bool(card.annotations.get(CONTROLLED_ATTACK_ANNOTATION))
    ]
    if not sources:
        return ()
    first = sources[0]
    name = host.display_name(attacker.object_id) if callable(getattr(host, "display_name", None)) else attacker.ref
    return (
        DeclarationRequirement(
            requirement_id=f"attack:{attacker.ref}:{CONTROLLED_ATTACK_EACH_COMBAT_RULE}:{first.ref}",
            kind="choose",
            variable=attacker.ref,
            label=f"{name} attacks each combat if able.",
        ),
    )


__all__ = [
    "CONTROLLED_ATTACK_ANNOTATION",
    "CONTROLLED_ATTACK_EACH_COMBAT_RULE",
    "CONTROLLED_ATTACK_EACH_COMBAT_TEMPLATE_ID",
    "EtbOpponentDeclarationTokenSpec",
    "EtbOpponentTokenResult",
    "EtbPartyDrainResult",
    "EtbPartyDrainSpec",
    "FIELD",
    "OPPONENT_TOKEN_DEPENDENCIES",
    "OPPONENT_TOKEN_MECHANIC",
    "OPERATION_OPPONENT_TOKEN",
    "OPERATION_PARTY_DRAIN",
    "OPERATIONS",
    "PARTY_DRAIN_DEPENDENCIES",
    "PARTY_DRAIN_MECHANIC",
    "SELF_BLOCK_PROHIBITION",
    "SPEC_FIELD",
    "TEMPLATE_OPPONENT_TOKEN",
    "TEMPLATE_PARTY_DRAIN",
    "VERSION",
    "compile_etb_each_opponent_template",
    "controlled_attack_each_combat_requirements",
    "etb_each_opponent_effect_node_capabilities",
    "etb_each_opponent_effect_runtime_dependencies",
    "etb_opponent_declaration_token_effect",
    "etb_party_drain_effect",
    "parse_etb_each_opponent_effect",
    "resolve_etb_opponent_declaration_token",
    "resolve_etb_party_drain",
]
