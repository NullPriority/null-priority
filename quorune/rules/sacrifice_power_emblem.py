"""Neutral contract, compiler helper, and runtime owner for sacrifice-for-power emblem abilities.

CR 107.1b, 114.1-114.5, 119.4, 119.8, 121.2, 400.7, 602.2, 608.2c, 608.2h, 613.4:
  "{mana}, Sacrifice a creature: You gain X life and draw X cards,
   where X is the sacrificed creature's power."

A command-zone emblem activated ability whose cost pays a fixed ordinary mana
cost and sacrifices one controlled creature. The creature's effective power
(including Layer 7 effects and counters) is captured as last known information
before the sacrifice moves it off the battlefield; negative power clamps to 0.
On resolution, the controller gains X life (honoring life-gain replacements
and triggers) and then draws X cards (honoring draw replacements, triggers,
and private hand visibility).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..abilities import ActivatedAbility, CostChoice
from ..emblem_program_model import EMBLEM_CHILD_COVERAGE, EMBLEM_PROGRAM_CAPABILITY
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector
from .bounce_power_counters import effective_creature_lki_power as _effective_creature_lki_power
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program


CAPABILITY = "object.emblem.sacrifice_power_life_draw"
MECHANIC = "emblem-sacrifice-power-life-draw"
TEMPLATE = "emblem-sacrifice-power-life-draw-v1"
OPERATION = "life"
FIELD = "sacrifice_power_emblem_version"
VERSION = 1
PAID_POWER_CONTEXT = "sacrifice_power_emblem_paid_power"

DEPENDENCIES = (
    CAPABILITY,
    "activation.selected_zone_change.fixed",
    "life.change.effect",
    "zone.draw.library_to_hand",
)

EFFECT_SENTENCE = (
    "You gain X life and draw X cards, where X is the sacrificed creature's power."
)

_MANA_KEYS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_UNBOUND_EFFECT_KEYS = frozenset({"op", FIELD, "controller"})
_BOUND_EFFECT_KEYS = frozenset({
    "op",
    FIELD,
    "controller",
    "lki_power",
    "paid_ref",
    "paid_logical_object_id",
})
_RUNTIME_META_KEYS = frozenset({"_runtime_source", "_replacement_selections", "reason", "source"})
_FACT_KEYS = frozenset({
    "schema_version",
    "semantic_key",
    "source_logical_object_id",
    "paid_ref",
    "paid_logical_object_id",
    "lki_power",
})
_SACRIFICE_POWER_EMBLEM_PATTERN = re.compile(
    r"^(?P<mana>(?:\{[1-9][0-9]*\})?(?:\{[WUBRGC]\})*),\s*"
    r"(?P<sac>Sacrifice a creature):\s*"
    r"(?P<effect>You gain X life and draw X cards, where X is the sacrificed creature's power\.)$"
)
_EXACT_EFFECT_CASEFOLD = EFFECT_SENTENCE.casefold()


def _normalize_line(body: Any) -> str | None:
    if type(body) is not str or not body or "\n" in body or "\r" in body:
        return None
    normalized = " ".join(body.replace("\u2019", "'").split())
    return normalized or None


def _is_exact_int(value: Any) -> bool:
    return type(value) is int


def clamped_amount(power: int) -> int:
    """CR 107.1b: negative effective power produces 0 life gain and 0 draws."""
    if not _is_exact_int(power):
        raise ValueError("Sacrificed creature power must be an exact integer")
    return power if power > 0 else 0


@dataclass(frozen=True, slots=True)
class SacrificePowerEmblemSpec:
    """Closed parsed specification for one sacrifice-for-power emblem ability."""

    mana_text: str
    mana_pairs: tuple[tuple[str, int], ...]
    cost_text: str
    effect_text: str = EFFECT_SENTENCE

    def __post_init__(self) -> None:
        if type(self.mana_text) is not str or not self.mana_text:
            raise ValueError("Sacrifice-power emblem requires a nonempty fixed mana cost")
        if not isinstance(self.mana_pairs, tuple) or not self.mana_pairs:
            raise ValueError("Sacrifice-power emblem requires positive mana cost components")
        previous = ""
        for entry in self.mana_pairs:
            if type(entry) is not tuple or len(entry) != 2:
                raise ValueError("Mana cost pairs must be canonical (symbol, amount) tuples")
            key, amount = entry
            if key not in _MANA_KEYS or not _is_exact_int(amount) or amount <= 0 or key <= previous:
                raise ValueError("Mana cost pairs must be strictly ordered positive canonical entries")
            previous = key
        expected_cost = f"{self.mana_text}, Sacrifice a creature"
        if self.cost_text != expected_cost:
            raise ValueError("Sacrifice-power emblem cost text does not match its closed mana cost")
        if self.effect_text != EFFECT_SENTENCE:
            raise ValueError("Sacrifice-power emblem effect text must match the exact supported wording")

    def mana_bundle(self) -> dict[str, int]:
        pairs = dict(self.mana_pairs)
        return {key: pairs.get(key, 0) for key in _MANA_KEYS}

    def to_activated_ability(
        self,
        *,
        ability_id: str = "ab1",
        line_index: int = 0,
        semantic_key: str | None = None,
    ) -> ActivatedAbility:
        if type(ability_id) is not str or not ability_id:
            raise ValueError("Emblem ability_id must be a nonempty string")
        if not _is_exact_int(line_index) or line_index < 0:
            raise ValueError("Emblem line_index must be a nonnegative integer")
        if semantic_key is not None and (type(semantic_key) is not str or not semantic_key):
            raise ValueError("Emblem semantic_key must be a nonempty string when provided")
        return ActivatedAbility(
            ability_id=ability_id,
            line_index=line_index,
            oracle_line=f"{self.cost_text}: {self.effect_text}",
            cost_text=self.cost_text,
            effect_text=self.effect_text,
            zones=("command",),
            mana=self.mana_bundle(),
            choices=(
                CostChoice(
                    "sacrifice",
                    count=1,
                    zone="battlefield",
                    card_type="creature",
                    another=False,
                ),
            ),
            sorcery_speed=False,
            mana_ability=False,
            builtin_semantic_key=semantic_key,
        )


@dataclass(frozen=True, slots=True)
class PaidSacrificePowerFact:
    """Immutable LKI power snapshot captured before sacrificing the cost creature."""

    semantic_key: str
    source_logical_object_id: str
    paid_ref: str
    paid_logical_object_id: str
    lki_power: int
    schema_version: int = VERSION

    def __post_init__(self) -> None:
        if not _is_exact_int(self.schema_version) or self.schema_version != VERSION:
            raise ValueError("Unsupported sacrifice-power emblem fact version")
        for field_name in (
            "semantic_key",
            "source_logical_object_id",
            "paid_ref",
            "paid_logical_object_id",
        ):
            value = getattr(self, field_name)
            if type(value) is not str or not value or value != value.strip():
                raise ValueError(f"{field_name} must be a canonical nonempty string")
        if not _is_exact_int(self.lki_power):
            raise ValueError("Sacrificed creature LKI power must be an exact integer")

    @property
    def clamped_amount(self) -> int:
        return clamped_amount(self.lki_power)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "semantic_key": self.semantic_key,
            "source_logical_object_id": self.source_logical_object_id,
            "paid_ref": self.paid_ref,
            "paid_logical_object_id": self.paid_logical_object_id,
            "lki_power": self.lki_power,
        }

    @classmethod
    def from_dict(cls, value: Any) -> PaidSacrificePowerFact:
        if not isinstance(value, Mapping):
            raise ValueError("Sacrifice-power emblem fact must be a mapping")
        data = thaw_value(value)
        if not isinstance(data, Mapping) or set(data) != _FACT_KEYS:
            raise ValueError("Sacrifice-power emblem fact has missing or unknown fields")
        return cls(
            schema_version=data["schema_version"],
            semantic_key=data["semantic_key"],
            source_logical_object_id=data["source_logical_object_id"],
            paid_ref=data["paid_ref"],
            paid_logical_object_id=data["paid_logical_object_id"],
            lki_power=data["lki_power"],
        )


def parse_sacrifice_power_emblem_text(body: Any) -> SacrificePowerEmblemSpec | None:
    """Strictly parse a command-zone sacrifice-for-power emblem ability line.

    Returns ``None`` on malformed or nearby unsupported wordings (extra costs,
    non-ordinary mana symbols, modified sacrifice predicates, timing/usage
    restrictions, toughness/mana-value substitutions, optional draws, etc.).
    """
    normalized = _normalize_line(body)
    if normalized is None:
        return None
    colon = normalized.find(":")
    if colon < 0:
        return None
    cost_part = normalized[:colon].strip()
    effect_part = normalized[colon + 1 :].strip()
    if effect_part.casefold() != _EXACT_EFFECT_CASEFOLD:
        return None
    # Reconstruct with canonical effect casing so the regex enforces exact
    # uppercase mana symbols and the exact sacrifice clause.
    candidate = f"{cost_part}: {EFFECT_SENTENCE}"
    match = _SACRIFICE_POWER_EMBLEM_PATTERN.fullmatch(candidate)
    if match is None:
        return None
    mana_text = match["mana"]
    if not mana_text:
        return None
    mana_vector, complex_symbols = mana_cost_to_vector(mana_text)
    if complex_symbols:
        return None
    pairs = tuple(sorted((key, amount) for key, amount in mana_vector.items() if amount > 0))
    if not pairs or any(key not in _MANA_KEYS or amount <= 0 for key, amount in pairs):
        return None
    return SacrificePowerEmblemSpec(
        mana_text=mana_text,
        mana_pairs=pairs,
        cost_text=f"{mana_text}, Sacrifice a creature",
        effect_text=EFFECT_SENTENCE,
    )


def effect_payload() -> dict[str, Any]:
    """Return the canonical unbound resolution effect payload."""
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "controller": "$controller",
    }


def effects() -> tuple[dict[str, Any], ...]:
    """Return the canonical unbound effect tuple."""
    return (effect_payload(),)


def uses_effect(effect: Any) -> bool:
    return isinstance(effect, Mapping) and FIELD in effect


def validate_effect(effect: Any, *, materialized: bool = False) -> dict[str, Any]:
    """Validate the closed unbound or bound effect schema."""
    if not isinstance(effect, Mapping):
        raise ValueError("Sacrifice-power emblem effect must be a mapping")
    data = thaw_value(effect)
    if not isinstance(data, Mapping):
        raise ValueError("Sacrifice-power emblem effect must be a mapping")
    core = {key: value for key, value in data.items() if key not in _RUNTIME_META_KEYS}
    expected_keys = _BOUND_EFFECT_KEYS if materialized else _UNBOUND_EFFECT_KEYS
    if set(core) != expected_keys:
        raise ValueError("Sacrifice-power emblem effect has missing or unknown fields")
    if core["op"] != OPERATION:
        raise ValueError("Sacrifice-power emblem effect has an unexpected operation")
    if not _is_exact_int(core[FIELD]) or core[FIELD] != VERSION:
        raise ValueError("Unsupported sacrifice-power emblem effect version")
    controller = core["controller"]
    if type(controller) is not str or not controller or controller != controller.strip():
        raise ValueError("Sacrifice-power emblem controller must be a canonical nonempty string")
    if not materialized:
        if controller != "$controller":
            raise ValueError("Unbound sacrifice-power emblem effect must target $controller")
        return core
    if controller.startswith("$"):
        raise ValueError("Bound sacrifice-power emblem effect requires a concrete player seat")
    if not _is_exact_int(core["lki_power"]):
        raise ValueError("Bound sacrifice-power emblem effect requires an exact integer lki_power")
    for field_name in ("paid_ref", "paid_logical_object_id"):
        value = core[field_name]
        if type(value) is not str or not value or value != value.strip():
            raise ValueError(f"Bound sacrifice-power emblem effect requires a valid {field_name}")
    return core


def effective_creature_lki_power(host: Any, card: Any) -> int:
    """Evaluate a battlefield creature's current effective power (Layer 7 + counters)."""
    return _effective_creature_lki_power(host, card)


def _program_matches_spec(program: Any, ability: ActivatedAbility) -> tuple[bool, SacrificePowerEmblemSpec | None]:
    from ..compiler.activated_costs import activated_ability_cost

    spec = parse_sacrifice_power_emblem_text(ability.oracle_line)
    if spec is None:
        return False, None
    expected_ability = spec.to_activated_ability(
        ability_id=ability.ability_id,
        line_index=ability.line_index,
        semantic_key=program.key,
    )
    if ability != expected_ability:
        return False, None
    if thaw_value(program.cost_schema) != activated_ability_cost(expected_ability):
        return False, None
    return True, spec


def runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled program carrying this mechanic and return its dependencies."""
    marked = (
        MECHANIC in getattr(program, "coverage", ())
        or getattr(program, "provenance", {}).get("template_id") == TEMPLATE
        or contains_nested_key((getattr(program, "effects", ()), getattr(program, "handlers", ())), FIELD)
        or (
            CAPABILITY in getattr(program, "capability_dependencies", ())
            and getattr(program, "active_zone", None) == "command"
        )
    )
    if not marked:
        return ()
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (
        (program.event, program.active_zone) != ("activate", "command")
        or EMBLEM_CHILD_COVERAGE not in program.coverage
        or program.provenance.get("granted_only") is not True
        or program.target_schema is not None
        or program.event_condition is not None
        or program.trigger_limit is not None
        or len(program.effects) != 1
        or len(program.handlers) != 1
    ):
        raise ValueError("Sacrifice-power emblem requires its closed command-zone activation")
    validate_effect(program.effects[0], materialized=False)
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    ok, _ = _program_matches_spec(program, ability)
    if not ok:
        raise ValueError("Sacrifice-power emblem activation catalog does not match its closed cost and wording")
    return DEPENDENCIES


def is_closed(program: Any) -> bool:
    return is_closed_native_program(runtime_dependencies, program)


def child(
    body: str,
    *,
    node_id: str,
    span: Any,
    registry: Any,
    profile: Any,
    semantic_key: str | None = None,
) -> Any | None:
    """Compile one command-zone sacrifice-for-power emblem child OracleNode."""
    spec = parse_sacrifice_power_emblem_text(body)
    if spec is None:
        return None
    from ..compiler.activated_costs import activated_ability_cost
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode
    from ..semantic_runtime.activated_abilities import activated_ability_catalog_descriptor

    gate = explicit_capabilities_gate(
        (*DEPENDENCIES, EMBLEM_PROGRAM_CAPABILITY),
        capability_registry=registry,
        capability_profile=profile,
    )
    if gate.blockers or gate.closure is None:
        return None
    ability = spec.to_activated_ability(ability_id="ab1", line_index=0, semantic_key=semantic_key)
    cost_schema = activated_ability_cost(ability)
    handler = activated_ability_catalog_descriptor(ability, requires_complete_card_program=True)
    return OracleNode(
        node_id=node_id,
        kind="granted_activated_ability",
        text=body,
        span=span,
        active_zone="command",
        event="activate",
        cost=cost_schema,
        lowerable=True,
        exact=True,
        template_id=TEMPLATE,
        effects=effects(),
        handlers=(handler,),
        mechanics=(
            MECHANIC,
            "cr-114-emblems",
            "cr-602-activated-abilities",
            "cr-608-2h-last-known-information",
        ),
        runtime_coverage=(EMBLEM_CHILD_COVERAGE,),
        **gate.node_capabilities(closure_is_not_none=True),
    )


def _selected_sacrifice_creature(host: Any, seat: str, source: Any, ability: ActivatedAbility, response: Mapping[str, Any]) -> Any:
    from .activation_costs import activation_choice_candidates

    if len(ability.choices) != 1:
        raise ValueError("Sacrifice-power emblem requires exactly one creature sacrifice choice")
    choice = ability.choices[0]
    if "cost_cards" in response and "cost_objects" in response:
        raise ValueError("Sacrifice-power emblem creature selection is ambiguous")
    refs = response.get("cost_cards", response.get("cost_objects", ()))
    if not isinstance(refs, (list, tuple)) or len(refs) != 1 or type(refs[0]) is not str:
        raise ValueError("Sacrifice-power emblem requires exactly one sacrificed creature reference")
    candidates = activation_choice_candidates(host, seat, source, choice, ability=ability)
    if refs[0] not in candidates:
        raise ValueError("Selected permanent is not a legal controlled creature to sacrifice")
    card = host._resolve_object(seat, refs[0], zones={"battlefield"})
    if card is None or card.zone != "battlefield" or card.controller != seat or card.phased_out:
        raise ValueError("Selected creature must be on the battlefield under the activator's control")
    return card


def capture_paid_creature_power(
    host: Any,
    proposal: Any,
    source: Any,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
) -> tuple[str, dict[str, Any]] | None:
    """Capture effective LKI power of the sacrificed creature BEFORE paying the sacrifice cost."""
    semantic_key = getattr(proposal, "semantic_key", None)
    program = host.semantics.get(semantic_key) if semantic_key else None
    if program is None or not any(uses_effect(eff) for eff in program.effects):
        return None
    if not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program):
        raise ValueError("Sacrifice-power emblem requires its current trusted command program")
    if (
        getattr(source, "object_kind", None) != "emblem"
        or getattr(source, "zone", None) != "command"
        or getattr(source, "owner", None) != proposal.seat
        or getattr(source, "controller", None) != proposal.seat
        or getattr(source, "phased_out", False)
    ):
        raise ValueError("Sacrifice-power emblem activation requires its owned command-zone emblem")
    ok, _ = _program_matches_spec(program, ability)
    if not ok:
        raise ValueError("Sacrifice-power emblem activation cost changed after compilation")
    card = _selected_sacrifice_creature(host, proposal.seat, source, ability, response)
    lki_power = effective_creature_lki_power(host, card)
    fact = PaidSacrificePowerFact(
        semantic_key=program.key,
        source_logical_object_id=source.logical_object_id,
        paid_ref=card.ref,
        paid_logical_object_id=card.logical_object_id,
        lki_power=lki_power,
    )
    return PAID_POWER_CONTEXT, fact.to_dict()


def bind(host: Any, item: Any, effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind the resolving stack item's retained LKI power snapshot into a materialized effect."""
    validate_effect(effect, materialized=False)
    context = getattr(item, "context", {})
    program = host.semantics.get(item.semantic_key) if getattr(item, "semantic_key", None) else None
    if (
        getattr(item, "kind", None) != "activated_ability"
        or context.get("currently_resolving") is not True
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not runtime_dependencies(program)
        or FrozenMap(program.effects[0]) != FrozenMap(effect_payload())
    ):
        raise ValueError("Sacrifice-power emblem resolution requires its trusted resolving activation")
    fact = PaidSacrificePowerFact.from_dict(context.get(PAID_POWER_CONTEXT))
    if (
        fact.semantic_key != item.semantic_key
        or context.get("source_logical_object_id") != fact.source_logical_object_id
        or list(context.get("cost_objects") or ()) != [fact.paid_ref]
    ):
        raise ValueError("Sacrifice-power emblem LKI snapshot does not match its activation or paid creature")
    controller = item.controller
    if type(controller) is not str or not controller or controller.startswith("$"):
        raise ValueError("Sacrifice-power emblem requires a concrete resolving controller")
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "controller": controller,
        "lki_power": fact.lki_power,
        "paid_ref": fact.paid_ref,
        "paid_logical_object_id": fact.paid_logical_object_id,
    }


def apply(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Execute the bound effect: gain X life, then draw X cards (X = max(0, LKI power))."""
    if operation != OPERATION:
        raise GameRuleError("Sacrifice-power emblem operation mismatch")
    try:
        bound = validate_effect(effect, materialized=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    controller = bound["controller"]
    if controller != actor:
        raise GameRuleError("Sacrifice-power emblem controller does not match the resolving actor")
    if actor not in host.active_seats:
        raise GameRuleError("Sacrifice-power emblem requires an active resolving player")

    lki_power = bound["lki_power"]
    amount = clamped_amount(lki_power)

    # CR 608.2c: gain X life first, honoring life-gain replacements & triggers.
    # CR 107.1b / 119.8: X <= 0 gains 0 life (no life-gain event or trigger).
    if amount > 0:
        from ..effect_runtime.life_effects import _apply_life

        life_effect: dict[str, Any] = {
            "op": "life",
            "player": controller,
            "delta": amount,
            "cause": reason,
        }
        if "source" in effect:
            life_effect["source"] = effect["source"]
        if "_replacement_selections" in effect:
            life_effect["_replacement_selections"] = effect["_replacement_selections"]
        if "_runtime_source" in effect:
            life_effect["_runtime_source"] = effect["_runtime_source"]
        life_after = int(
            _apply_life(host, life_effect, actor=actor, operation="life", reason=reason)
        )
    else:
        life_after = int(host.state.players[controller].life)

    # CR 608.2c: then draw X cards privately, honoring draw replacements & triggers.
    # CR 107.1b / 121.2: X <= 0 draws 0 cards (no draw event or trigger).
    if amount > 0:
        host._begin_draw_sequence(controller, amount, reason=reason, private=True)

    host._log(
        actor,
        "effect.sacrifice_power_emblem",
        f"{controller} gained {amount} life and drew {amount} card(s) from sacrificed creature power {lki_power}.",
        {
            "controller": controller,
            "paid_ref": bound["paid_ref"],
            "lki_power": lki_power,
            "amount": amount,
            "life_after": life_after,
            "drawn_requested": amount,
        },
        importance=2,
        changed_players=[controller] if amount > 0 else [],
    )
    return {
        "controller": controller,
        "lki_power": lki_power,
        "amount": amount,
        "life_after": life_after,
        "drawn_requested": amount,
    }


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "EFFECT_SENTENCE",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PAID_POWER_CONTEXT",
    "TEMPLATE",
    "VERSION",
    "PaidSacrificePowerFact",
    "SacrificePowerEmblemSpec",
    "apply",
    "bind",
    "capture_paid_creature_power",
    "child",
    "clamped_amount",
    "effect_payload",
    "effective_creature_lki_power",
    "effects",
    "is_closed",
    "parse_sacrifice_power_emblem_text",
    "runtime_dependencies",
    "uses_effect",
    "validate_effect",
]
