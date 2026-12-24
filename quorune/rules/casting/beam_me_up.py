from __future__ import annotations

"""Closed CR 702.196a / 702.196b Beam me up alternative-cost and exile owner."""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from ...characteristic_evaluation import type_parts
from ...errors import GameRuleError
from ...model import CardInstance, StackItem
from ...util import stable_json


BEAM_ME_UP_OPTION_ID = "beam_me_up"
BEAM_ME_UP_SPEC_FIELD = "beam_me_up_spec"
BEAM_ME_UP_PAYMENT_FIELD = "beam_me_up_payment"
BEAM_ME_UP_GRANT_SOURCE_FIELD = "beam_me_up_grant_source"
BEAM_ME_UP_STACK_CONTEXT_FIELD = "beam_me_up_cast"
BEAM_ME_UP_STACK_ANNOTATION = "beam_me_up_stack"
BEAM_ME_UP_CAPABILITY_ID = "casting.beam_me_up.fixed_mana"
BEAM_ME_UP_TEMPLATE_ID = "beam-me-up-fixed-mana-v1"
CANT_BE_BEAMED_UP_ANNOTATION = "cant_be_beamed_up"
CANT_BE_BEAMED_UP_TEMPLATE_ID = "cant-be-beamed-up-continuous-v1"
SCOTTY_GRANT_TEMPLATE_ID = "beam-me-up-graveyard-grant-v1"
MAROONED_NAME = "Marooned"
SCOTTY_NAME = "Scotty, Miracle Worker"

_LINE = re.compile(
    r"^Beam me up\s+(?P<cost>(?:\{[^{}\s]+\})+)(?:\s*\([^()]*\))?\.?$",
    re.IGNORECASE,
)
_ENCHANTED_CANT_BE_BEAMED = re.compile(
    r"^Enchanted permanent\b.*\bcan't be beamed up\.?$",
    re.IGNORECASE,
)
_SELF_GRANT_CANT_BE_BEAMED = re.compile(
    r"^(?P<subject>.+?)\s+can't be beamed up to cast a spell this way\.?$",
    re.IGNORECASE,
)
_SELF_CANT_BE_BEAMED = re.compile(
    r"^(?:this (?:permanent|creature|artifact|card)|~)\s+can't be beamed up\.?$",
    re.IGNORECASE,
)
_MAIN_PHASE_STEPS = frozenset({("precombat_main", "main"), ("postcombat_main", "main")})
_SYMBOL = re.compile(r"\{([^{}\s]+)\}")
_COLOR_ORDER = ("W", "U", "B", "R", "G", "C")


class BeamMeUpError(GameRuleError):
    """A Beam me up declaration, creature return payment, or receipt is invalid."""


def _parse_fixed_mana_cost(raw: str) -> tuple[dict[str, int], str]:
    symbols = _SYMBOL.findall(raw)
    if not symbols or "".join(f"{{{s}}}" for s in symbols) != raw:
        raise BeamMeUpError("Beam me up requires an ordinary fixed mana cost")
    requirements = {"GENERIC": 0, **{color: 0 for color in _COLOR_ORDER}}
    generic_seen = False
    for symbol in symbols:
        token = symbol.upper()
        if token.isdigit():
            if generic_seen or len(token) > 1 and token.startswith("0"):
                raise BeamMeUpError("Malformed generic mana symbol in Beam me up cost")
            requirements["GENERIC"] += int(token)
            generic_seen = True
        elif token in _COLOR_ORDER:
            requirements[token] += 1
        else:
            raise BeamMeUpError(
                f"Unsupported mana symbol {{{symbol}}} in Beam me up cost"
            )
    parts: list[str] = []
    if requirements["GENERIC"] or all(requirements[c] == 0 for c in _COLOR_ORDER):
        parts.append(f"{{{requirements['GENERIC']}}}")
    for color in _COLOR_ORDER:
        parts.extend([f"{{{color}}}"] * requirements[color])
    return requirements, "".join(parts)


@dataclass(frozen=True, slots=True)
class BeamMeUpSpec:
    """Closed schema-1 specification for 'Beam me up [cost]' (CR 702.196a)."""

    cost_text: str
    generic: int
    colored: tuple[tuple[str, int], ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise BeamMeUpError("Unsupported Beam me up spec schema version")
        if type(self.generic) is not int or self.generic < 0:
            raise BeamMeUpError("Beam me up generic cost must be a nonnegative integer")
        seen: set[str] = set()
        for color, count in self.colored:
            if color not in _COLOR_ORDER or color in seen:
                raise BeamMeUpError("Malformed colored mana entry in Beam me up spec")
            if type(count) is not int or count <= 0:
                raise BeamMeUpError("Beam me up colored mana counts must be positive")
            seen.add(color)
        parsed_reqs, canonical = _parse_fixed_mana_cost(self.cost_text)
        expected_colored = tuple(
            (color, parsed_reqs[color])
            for color in _COLOR_ORDER
            if parsed_reqs[color] > 0
        )
        if (
            self.cost_text != canonical
            or self.generic != parsed_reqs["GENERIC"]
            or self.colored != expected_colored
        ):
            raise BeamMeUpError("Beam me up spec fields do not match canonical cost text")

    @property
    def requirements(self) -> dict[str, int]:
        out = {"GENERIC": self.generic, **{color: 0 for color in _COLOR_ORDER}}
        for color, count in self.colored:
            out[color] = count
        return out

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "cost_text": self.cost_text,
            "generic": self.generic,
            "colored": [[color, count] for color, count in self.colored],
        }

    @classmethod
    def from_cost(cls, cost_text: str) -> "BeamMeUpSpec":
        if type(cost_text) is not str:
            raise BeamMeUpError("Beam me up cost must be a string")
        reqs, canonical = _parse_fixed_mana_cost(cost_text.strip())
        colored = tuple(
            (color, reqs[color]) for color in _COLOR_ORDER if reqs[color] > 0
        )
        return cls(cost_text=canonical, generic=reqs["GENERIC"], colored=colored)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "BeamMeUpSpec":
        expected = {"schema_version", "cost_text", "generic", "colored"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise BeamMeUpError("Beam me up spec has a closed field set")
        raw_colored = value["colored"]
        if not isinstance(raw_colored, (list, tuple)):
            raise BeamMeUpError("Beam me up colored cost must be a sequence")
        colored_pairs: list[tuple[str, int]] = []
        for entry in raw_colored:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise BeamMeUpError("Beam me up colored entry must be a [color, count] pair")
            colored_pairs.append((entry[0], entry[1]))
        return cls(
            schema_version=value["schema_version"],
            cost_text=value["cost_text"],
            generic=value["generic"],
            colored=tuple(colored_pairs),
        )


def compile_beam_me_up(material_line: str) -> BeamMeUpSpec | None:
    """Compile one standalone 'Beam me up [cost]' line, or return None if unsupported."""
    if type(material_line) is not str:
        return None
    match = _LINE.fullmatch(material_line.strip())
    if match is None:
        return None
    try:
        return BeamMeUpSpec.from_cost(match.group("cost"))
    except BeamMeUpError:
        return None


def beam_me_up_cast_allowed(type_line: str | None, *, origin: str) -> bool:
    """CR 702.196a: castable from graveyard only if resulting spell is instant or sorcery."""
    if origin != "graveyard":
        return False
    types, _, _ = type_parts(type_line or "")
    return bool({"instant", "sorcery"} & types)


@dataclass(frozen=True, slots=True)
class CantBeBeamedUpEffect:
    """Continuous-effect record for CR 702.196b ('can't be beamed up')."""

    source_object_id: str
    source_logical_object_id: str
    subject_object_id: str
    grant_source: str | None = None
    schema_version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "subject_object_id": self.subject_object_id,
            "grant_source": self.grant_source,
        }


def compile_cant_be_beamed_up_clause(material_line: str) -> dict[str, Any] | None:
    """Compile a continuous 'can't be beamed up' clause (CR 702.196b)."""
    if type(material_line) is not str:
        return None
    cleaned = " ".join(material_line.strip().split())
    if _ENCHANTED_CANT_BE_BEAMED.fullmatch(cleaned):
        return {
            "schema_version": 1,
            "scope": "enchanted_permanent",
            "grant_source": None,
            "restriction": CANT_BE_BEAMED_UP_ANNOTATION,
        }
    grant_match = _SELF_GRANT_CANT_BE_BEAMED.fullmatch(cleaned)
    if grant_match is not None:
        return {
            "schema_version": 1,
            "scope": "self",
            "grant_source": "self_grant",
            "subject": grant_match.group("subject").strip(),
            "restriction": CANT_BE_BEAMED_UP_ANNOTATION,
        }
    if _SELF_CANT_BE_BEAMED.fullmatch(cleaned):
        return {
            "schema_version": 1,
            "scope": "self",
            "grant_source": None,
            "restriction": CANT_BE_BEAMED_UP_ANNOTATION,
        }
    return None


def _card_effective_name(host: Any, card: Any) -> str:
    data = _safe_effective_card_data(host, card)
    return str(data.get("name") or getattr(card, "printed_name", "") or "")


def _safe_effective_card_data(host: Any, card: Any) -> Mapping[str, Any]:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping):
                return data
        except Exception:
            pass
    return {}


def _oracle_text_for_card(host: Any, card: Any) -> str:
    data = _safe_effective_card_data(host, card)
    oracle = data.get("oracle_text")
    if isinstance(oracle, str) and oracle:
        return oracle
    record_getter = getattr(host, "card_record", None)
    if callable(record_getter):
        try:
            rec = record_getter(card)
            if rec is not None and isinstance(getattr(rec, "oracle_text", None), str):
                return rec.oracle_text
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and isinstance(ann.get("oracle_text"), str):
        return ann["oracle_text"]
    return ""


def _attached_target_object_id(host: Any, aura: Any) -> str | None:
    attached = getattr(aura, "attached_to", None)
    if not attached:
        return None
    if attached in host.state.cards:
        return attached
    for oid, candidate in host.state.cards.items():
        if getattr(candidate, "ref", None) == attached:
            return oid
    return None


def _card_has_enchanted_cant_be_beamed_up(host: Any, aura: Any) -> bool:
    ann = getattr(aura, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("grants_cant_be_beamed_up_to_enchanted"):
        return True
    name = _card_effective_name(host, aura)
    if name == MAROONED_NAME:
        oracle = _oracle_text_for_card(host, aura)
        if not oracle:
            return True
    for raw_line in _oracle_text_for_card(host, aura).splitlines():
        clause = compile_cant_be_beamed_up_clause(raw_line)
        if clause is not None and clause["scope"] == "enchanted_permanent":
            return True
    return False


def _card_is_scotty_source(host: Any, card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("grants_beam_me_up_to_graveyard"):
        return True
    name = _card_effective_name(host, card)
    if name == SCOTTY_NAME:
        return True
    return False


def active_cant_be_beamed_up_effects(
    host: Any,
    creature: Any,
) -> tuple[CantBeBeamedUpEffect, ...]:
    """Enumerate active CR 702.196b continuous effects restricting creature."""
    if host is None or creature is None:
        return ()
    effects: list[CantBeBeamedUpEffect] = []
    creature_oid = getattr(creature, "object_id", None)
    if not creature_oid:
        return ()
    ann = getattr(creature, "annotations", None)
    if isinstance(ann, Mapping) and ann.get(CANT_BE_BEAMED_UP_ANNOTATION):
        effects.append(
            CantBeBeamedUpEffect(
                source_object_id=creature_oid,
                source_logical_object_id=str(getattr(creature, "logical_object_id", "")),
                subject_object_id=creature_oid,
                grant_source=None,
            )
        )
    cards = getattr(getattr(host, "state", None), "cards", None)
    if not isinstance(cards, Mapping):
        return tuple(effects)
    for other in cards.values():
        if getattr(other, "zone", None) != "battlefield" or getattr(other, "phased_out", False):
            continue
        target_oid = _attached_target_object_id(host, other)
        if target_oid == creature_oid and _card_has_enchanted_cant_be_beamed_up(host, other):
            effects.append(
                CantBeBeamedUpEffect(
                    source_object_id=other.object_id,
                    source_logical_object_id=str(getattr(other, "logical_object_id", "")),
                    subject_object_id=creature_oid,
                    grant_source=None,
                )
            )
        if other.object_id == creature_oid and _card_is_scotty_source(host, other):
            effects.append(
                CantBeBeamedUpEffect(
                    source_object_id=other.object_id,
                    source_logical_object_id=str(getattr(other, "logical_object_id", "")),
                    subject_object_id=creature_oid,
                    grant_source=str(getattr(other, "logical_object_id", "")),
                )
            )
    return tuple(effects)


def scotty_granted_beam_me_up_spec(
    host: Any,
    seat: str,
    card: Any,
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, str] | None:
    """Return (BeamMeUpSpec, scotty_logical_id) if Scotty grants Beam me up now.

    CR 702.196a + Scotty, Miracle Worker (2026-10-07 ruling):
    - Only during controller's main phase.
    - Only for instant/sorcery cards in controller's graveyard.
    - Cost equals the card's printed fixed mana cost.
    - Returned grant_source prevents that Scotty incarnation from being beamed up
      to pay this granted cost (while leaving printed Beam me up costs open).
    """
    state = getattr(host, "state", None)
    if state is None or getattr(card, "zone", None) != "graveyard":
        return None
    if getattr(card, "owner", None) != seat:
        return None
    if getattr(state, "active_player", None) != seat:
        return None
    if (getattr(state, "phase", None), getattr(state, "step", None)) not in _MAIN_PHASE_STEPS:
        return None
    data = _safe_effective_card_data(host, card)
    type_line = resulting_type_line if resulting_type_line is not None else str(data.get("type_line") or "")
    if not beam_me_up_cast_allowed(type_line, origin="graveyard"):
        return None
    mana_cost = str(data.get("mana_cost") or "").strip()
    if not mana_cost:
        record_getter = getattr(host, "card_record", None)
        if callable(record_getter):
            rec = record_getter(card)
            mana_cost = str(getattr(rec, "mana_cost", "") or "").strip() if rec is not None else ""
    if not mana_cost:
        return None
    try:
        spec = BeamMeUpSpec.from_cost(mana_cost)
    except BeamMeUpError:
        return None
    scotty_cards = sorted(
        (
            c
            for c in state.cards.values()
            if getattr(c, "zone", None) == "battlefield"
            and getattr(c, "controller", None) == seat
            and not getattr(c, "phased_out", False)
            and _card_is_scotty_source(host, c)
        ),
        key=lambda c: (str(getattr(c, "ref", "")), str(getattr(c, "object_id", ""))),
    )
    if not scotty_cards:
        return None
    return spec, str(scotty_cards[0].logical_object_id)


def creature_can_be_beamed_up(
    card: Any,
    *,
    host: Any = None,
    grant_source: str | None = None,
) -> bool:
    """CR 702.196b: return False when the creature cannot be beamed up."""
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get(CANT_BE_BEAMED_UP_ANNOTATION):
        return False
    if host is not None:
        for effect in active_cant_be_beamed_up_effects(host, card):
            if effect.grant_source is None:
                return False
            if grant_source is not None and effect.grant_source == grant_source:
                return False
    return True


def _is_eligible_return_creature(
    host: Any,
    seat: str,
    card: Any,
    *,
    grant_source: str | None = None,
) -> bool:
    if (
        card is None
        or getattr(card, "zone", None) != "battlefield"
        or getattr(card, "controller", None) != seat
        or getattr(card, "phased_out", False)
    ):
        return False
    types, _, _ = type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "creature" not in types:
        return False
    return creature_can_be_beamed_up(card, host=host, grant_source=grant_source)


def eligible_beam_me_up_creatures(
    host: Any,
    seat: str,
    *,
    grant_source: str | None = None,
) -> tuple[Any, ...]:
    """Return battlefield creatures controlled by seat that can be beamed up (CR 702.196a/b)."""
    return tuple(
        sorted(
            (
                card
                for card in host.state.cards.values()
                if _is_eligible_return_creature(host, seat, card, grant_source=grant_source)
            ),
            key=lambda c: (str(getattr(c, "ref", "")), str(getattr(c, "object_id", ""))),
        )
    )


def build_beam_me_up_option(
    host: Any,
    seat: str,
    card: Any,
    spec: BeamMeUpSpec,
    *,
    return_creature_id: str,
    resulting_type_line: str | None = None,
    grant_source: str | None = None,
) -> dict[str, Any]:
    """Build a closed, bound Beam me up alternative-cost cast option (CR 702.196a/b)."""
    if not isinstance(spec, BeamMeUpSpec):
        raise BeamMeUpError("Beam me up option requires a typed BeamMeUpSpec")
    effective_type = (
        resulting_type_line
        if resulting_type_line is not None
        else str(host._effective_card_data(card).get("type_line") or "")
    )
    if not beam_me_up_cast_allowed(effective_type, origin=getattr(card, "zone", "")):
        raise BeamMeUpError(
            "Beam me up can only cast an instant or sorcery spell from your graveyard"
        )
    creature = host.state.cards.get(return_creature_id)
    if creature is None or not _is_eligible_return_creature(
        host, seat, creature, grant_source=grant_source
    ):
        raise BeamMeUpError(
            "Selected creature cannot be returned to pay the Beam me up cost"
        )
    payment = {
        "schema_version": 1,
        "spec_fingerprint": spec.fingerprint,
        "object_id": creature.object_id,
        "object_ref": creature.ref,
        "logical_object_id": creature.logical_object_id,
    }
    option: dict[str, Any] = {
        "id": BEAM_ME_UP_OPTION_ID,
        "kind": "alternate",
        "source_zone": "graveyard",
        "label": f"Beam me up {spec.cost_text}",
        "requirements": spec.requirements,
        BEAM_ME_UP_SPEC_FIELD: spec.to_dict(),
        "beam_me_up_fingerprint": spec.fingerprint,
        BEAM_ME_UP_PAYMENT_FIELD: payment,
    }
    if grant_source is not None:
        option[BEAM_ME_UP_GRANT_SOURCE_FIELD] = str(grant_source)
    return option


def is_admitted_beam_me_up_option(value: Any) -> bool:
    """Return True iff value is a closed, schema-1, fingerprint-verified Beam me up option.

    Unbound dicts like ``{"id": "cast+beam_me_up"}`` or ``{"payment": "beam_me_up_return"}``
    MUST always return False so ``reject_unbound_cast_declarations`` remains fail-closed.
    """
    if not isinstance(value, Mapping):
        return False
    allowed_keys = {
        "id",
        "kind",
        "source_zone",
        "label",
        "requirements",
        BEAM_ME_UP_SPEC_FIELD,
        "beam_me_up_fingerprint",
        BEAM_ME_UP_PAYMENT_FIELD,
        BEAM_ME_UP_GRANT_SOURCE_FIELD,
    }
    required_keys = {
        "id",
        "kind",
        "source_zone",
        BEAM_ME_UP_SPEC_FIELD,
        "beam_me_up_fingerprint",
    }
    if not required_keys.issubset(value) or not set(value).issubset(allowed_keys):
        return False
    if (
        value.get("id") != BEAM_ME_UP_OPTION_ID
        or value.get("kind") != "alternate"
        or value.get("source_zone") != "graveyard"
    ):
        return False
    try:
        spec = BeamMeUpSpec.from_dict(value[BEAM_ME_UP_SPEC_FIELD])
    except (BeamMeUpError, TypeError, ValueError):
        return False
    if value.get("beam_me_up_fingerprint") != spec.fingerprint:
        return False
    if "requirements" in value and value["requirements"] != spec.requirements:
        return False
    if BEAM_ME_UP_GRANT_SOURCE_FIELD in value:
        gs = value[BEAM_ME_UP_GRANT_SOURCE_FIELD]
        if gs is not None and (type(gs) is not str or not gs.strip()):
            return False
    if BEAM_ME_UP_PAYMENT_FIELD in value:
        payment = value[BEAM_ME_UP_PAYMENT_FIELD]
        expected_payment = {
            "schema_version",
            "spec_fingerprint",
            "object_id",
            "object_ref",
            "logical_object_id",
        }
        if (
            not isinstance(payment, Mapping)
            or set(payment) != expected_payment
            or type(payment["schema_version"]) is not int
            or payment["schema_version"] != 1
            or payment["spec_fingerprint"] != spec.fingerprint
            or any(
                type(payment[k]) is not str or not payment[k].strip()
                for k in ("object_id", "object_ref", "logical_object_id")
            )
        ):
            return False
    return True


def validate_beam_me_up_commit(
    host: Any,
    seat: str,
    card: Any,
    spec: BeamMeUpSpec,
    option: Mapping[str, Any],
    *,
    resulting_type_line: str | None = None,
    grant_source: str | None = None,
) -> Any:
    """Revalidate a bound Beam me up cast option and return the live creature to bounce."""
    if not isinstance(spec, BeamMeUpSpec) or not isinstance(option, Mapping):
        raise BeamMeUpError("Malformed Beam me up cast option")
    if (
        option.get("id") != BEAM_ME_UP_OPTION_ID
        or option.get("source_zone") != "graveyard"
        or option.get("beam_me_up_fingerprint") != spec.fingerprint
    ):
        raise BeamMeUpError("Beam me up cast contract changed or is unbound")
    resolved_grant = (
        grant_source
        if grant_source is not None
        else option.get(BEAM_ME_UP_GRANT_SOURCE_FIELD)
    )
    effective_type = (
        resulting_type_line
        if resulting_type_line is not None
        else str(host._effective_card_data(card).get("type_line") or "")
    )
    if not beam_me_up_cast_allowed(effective_type, origin=getattr(card, "zone", "")):
        raise BeamMeUpError(
            "Beam me up can only cast an instant or sorcery spell from your graveyard"
        )
    payment = option.get(BEAM_ME_UP_PAYMENT_FIELD)
    expected_keys = {
        "schema_version",
        "spec_fingerprint",
        "object_id",
        "object_ref",
        "logical_object_id",
    }
    if (
        not isinstance(payment, Mapping)
        or set(payment) != expected_keys
        or type(payment["schema_version"]) is not int
        or payment["schema_version"] != 1
        or payment["spec_fingerprint"] != spec.fingerprint
    ):
        raise BeamMeUpError("Beam me up return payment receipt is malformed")
    creature = host.state.cards.get(payment["object_id"])
    if (
        creature is None
        or creature.ref != payment["object_ref"]
        or creature.logical_object_id != payment["logical_object_id"]
    ):
        raise BeamMeUpError("Beam me up creature changed before commit")
    if not creature_can_be_beamed_up(creature, host=host, grant_source=resolved_grant):
        raise BeamMeUpError("This creature can't be beamed up")
    if not _is_eligible_return_creature(host, seat, creature, grant_source=resolved_grant):
        raise BeamMeUpError(
            "Selected creature is no longer a controlled battlefield creature"
        )
    return creature


def commit_beam_me_up_return(
    host: Any,
    seat: str,
    creature: Any,
    *,
    grant_source: str | None = None,
) -> Any:
    """Pay the return-a-creature portion of Beam me up (to its owner's hand, CR 702.196a)."""
    if not _is_eligible_return_creature(host, seat, creature, grant_source=grant_source):
        if creature is not None and not creature_can_be_beamed_up(
            creature, host=host, grant_source=grant_source
        ):
            raise BeamMeUpError("This creature can't be beamed up")
        raise BeamMeUpError(
            "Beam me up requires returning a creature you control to its owner's hand"
        )
    return host.move_card(
        creature.object_id,
        "hand",
        reason="beam_me_up_cost",
        semantic_events=True,
    )


def mark_beam_me_up_stack_item(
    item: StackItem,
    spec: BeamMeUpSpec,
    *,
    grant_source: str | None = None,
    card: CardInstance | None = None,
) -> None:
    """Record on a stack item (and optionally card) that its Beam me up cost was paid."""
    if not isinstance(spec, BeamMeUpSpec):
        raise BeamMeUpError("Beam me up stack marker requires a typed BeamMeUpSpec")
    payload: dict[str, Any] = {
        "schema_version": 1,
        "spec_fingerprint": spec.fingerprint,
        "cost_text": spec.cost_text,
    }
    if grant_source is not None:
        payload["grant_source"] = str(grant_source)
    item.context[BEAM_ME_UP_STACK_CONTEXT_FIELD] = payload
    if isinstance(card, CardInstance):
        card.annotations[BEAM_ME_UP_STACK_ANNOTATION] = dict(payload)


def is_beam_me_up_stack_item(item: StackItem) -> bool:
    raw = item.context.get(BEAM_ME_UP_STACK_CONTEXT_FIELD)
    if not isinstance(raw, Mapping):
        return False
    allowed = {"schema_version", "spec_fingerprint", "cost_text", "grant_source"}
    required = {"schema_version", "spec_fingerprint", "cost_text"}
    if not required.issubset(raw) or not set(raw).issubset(allowed):
        return False
    if "grant_source" in raw and raw["grant_source"] is not None:
        if type(raw["grant_source"]) is not str or not raw["grant_source"].strip():
            return False
    return (
        type(raw["schema_version"]) is int
        and raw["schema_version"] == 1
        and isinstance(raw["spec_fingerprint"], str)
        and bool(raw["spec_fingerprint"])
        and isinstance(raw["cost_text"], str)
        and bool(raw["cost_text"])
    )


def beam_me_up_leave_stack_destination(
    item: StackItem,
    destination: str | None,
) -> str | None:
    """CR 702.196a: exile instead of putting anywhere else when leaving the stack."""
    if is_beam_me_up_stack_item(item):
        return "exile"
    return destination


def beam_me_up_stack_replacement(card: CardInstance | None) -> Any:
    """Return the CR 702.196a self-replacement effect for a Beam me up spell on the stack."""
    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != "card"
    ):
        return None
    raw = card.annotations.get(BEAM_ME_UP_STACK_ANNOTATION)
    if not isinstance(raw, Mapping) or raw.get("schema_version") != 1:
        return None
    from ...replacement.model import ReplacementClass, ReplacementEffect
    from ...replacement.operations import SetField

    return ReplacementEffect(
        effect_id=f"rule:beam_me_up:{card.logical_object_id}",
        source_id=card.ref,
        event_kind="zone.change",
        replacement_class=ReplacementClass.SELF_REPLACEMENT,
        conditions={
            "origin": {"eq": "stack"},
            "destination": {"not_in": ["exile"]},
            "object_ref": {"eq": card.ref},
            "logical_object_id": {"eq": card.logical_object_id},
        },
        operations=(SetField("destination", "exile"),),
        label=f"{card.ref}: exile the Beam me up spell instead of leaving the stack elsewhere",
    )


def redirect_beam_me_up_stack_departure(
    host: Any,
    item: StackItem,
    destination: str,
    *,
    reason: str = "leave_stack",
    **move_kwargs: Any,
) -> tuple[str, Any]:
    """Redirect any non-counter, non-resolution stack departure to exile (CR 702.196a)."""
    redirected = beam_me_up_leave_stack_destination(item, destination) or destination
    effective_kwargs = dict(move_kwargs)
    if redirected == "exile" and destination != "exile":
        effective_kwargs.pop("position", None)
        effective_kwargs.pop("prepared_replacement", None)
    card = host.state.cards.get(item.card_object_id or "")
    if card is None or card.zone != "stack":
        return redirected, None
    moved = host.move_card(
        card.object_id,
        redirected,
        reason=reason,
        **effective_kwargs,
    )
    return moved.zone, moved


def remove_and_move_stack_item(
    host: Any,
    item: StackItem,
    destination: str,
    *,
    reason: str = "leave_stack",
    **move_kwargs: Any,
) -> tuple[str, Any]:
    """Remove a spell from the stack and move its card with Beam me up exile redirect."""
    if item in host.state.stack:
        host.state.stack.remove(item)
    return redirect_beam_me_up_stack_departure(
        host,
        item,
        destination,
        reason=reason,
        **move_kwargs,
    )


_remove_and_move_stack_item_hook: Any = None


def register_remove_and_move_stack_item_hook(hook: Any) -> None:
    """Register an application-layer hook for remove_and_move_stack_item."""
    global _remove_and_move_stack_item_hook
    _remove_and_move_stack_item_hook = hook


def dispatch_remove_and_move_stack_item(
    host: Any,
    item: StackItem,
    destination: str,
    *,
    reason: str = "leave_stack",
    **move_kwargs: Any,
) -> tuple[str, Any]:
    hook = _remove_and_move_stack_item_hook
    if hook is not None:
        return hook(host, item, destination, reason=reason, **move_kwargs)
    return remove_and_move_stack_item(
        host,
        item,
        destination,
        reason=reason,
        **move_kwargs,
    )


def compiled_beam_me_up_spec(
    host: Any,
    seat: str,
    card: Any,
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, str | None] | None:
    """Return (BeamMeUpSpec, grant_source) from printed text or Scotty graveyard grant."""
    if getattr(card, "zone", None) != "graveyard" or getattr(card, "owner", None) != seat:
        return None
    record_getter = getattr(host, "card_record", None)
    record = record_getter(card) if callable(record_getter) else None
    oracle_text = getattr(record, "oracle_text", "") if record is not None else ""
    if isinstance(oracle_text, str) and oracle_text:
        for raw_line in oracle_text.splitlines():
            spec = compile_beam_me_up(raw_line)
            if spec is not None:
                return spec, None
    granted = scotty_granted_beam_me_up_spec(
        host,
        seat,
        card,
        resulting_type_line=resulting_type_line,
    )
    if granted is not None:
        return granted
    return None


def _effective_type_line(host: Any, card: Any) -> str:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping) and data.get("type_line"):
                return str(data["type_line"])
        except Exception:
            pass
    record_getter = getattr(host, "card_record", None)
    record = record_getter(card) if callable(record_getter) else None
    return str(getattr(record, "type_line", "") or "")


def beam_me_up_base_options(
    host: Any,
    seat: str,
    card: Any,
    *,
    cast_without_mana: bool = False,
    force_without_mana_cost: bool = False,
    suppress_source_costs: bool = False,
    return_creature_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return admitted Beam me up alternative-cost options for a graveyard instant/sorcery."""
    if suppress_source_costs or force_without_mana_cost or cast_without_mana:
        return []
    if getattr(card, "zone", None) != "graveyard" or getattr(card, "owner", None) != seat:
        return []
    type_line = _effective_type_line(host, card)
    if not beam_me_up_cast_allowed(type_line, origin="graveyard"):
        return []
    resolved = compiled_beam_me_up_spec(host, seat, card, resulting_type_line=type_line)
    if resolved is None:
        return []
    spec, grant_source = resolved
    eligible = eligible_beam_me_up_creatures(host, seat, grant_source=grant_source)
    if not eligible:
        return []
    if return_creature_id is not None:
        chosen_id = return_creature_id
    else:
        chosen_id = eligible[0].object_id
    try:
        option = build_beam_me_up_option(
            host,
            seat,
            card,
            spec,
            return_creature_id=chosen_id,
            resulting_type_line=type_line,
            grant_source=grant_source,
        )
    except BeamMeUpError:
        return []
    return [option]


def is_beam_me_up_option(option: Any) -> bool:
    return isinstance(option, Mapping) and option.get("id") == BEAM_ME_UP_OPTION_ID


def validate_beam_me_up_proposal(
    host: Any,
    seat: str,
    card: Any,
    selected_option: Mapping[str, Any],
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, Any, str | None] | None:
    """Revalidate an admitted Beam me up option against current live board & card state."""
    if not is_beam_me_up_option(selected_option):
        return None
    if not is_admitted_beam_me_up_option(selected_option):
        raise BeamMeUpError("Beam me up requires an admitted alternative price")
    type_line = (
        resulting_type_line
        if resulting_type_line is not None
        else _effective_type_line(host, card)
    )
    resolved = compiled_beam_me_up_spec(host, seat, card, resulting_type_line=type_line)
    if resolved is None:
        raise BeamMeUpError("Beam me up ability is no longer active for this card")
    spec, grant_source = resolved
    proposed_grant = selected_option.get(BEAM_ME_UP_GRANT_SOURCE_FIELD)
    if proposed_grant != grant_source:
        raise BeamMeUpError("Beam me up grant source changed before commit")
    creature = validate_beam_me_up_commit(
        host,
        seat,
        card,
        spec,
        selected_option,
        resulting_type_line=type_line,
        grant_source=grant_source,
    )
    return spec, creature, grant_source


def commit_beam_me_up_cast_payment(
    host: Any,
    seat: str,
    card: Any,
    selected_option: Mapping[str, Any],
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, Any, str | None] | None:
    """Revalidate and pay the return-a-creature cost for a Beam me up cast."""
    validated = validate_beam_me_up_proposal(
        host,
        seat,
        card,
        selected_option,
        resulting_type_line=resulting_type_line,
    )
    if validated is None:
        return None
    spec, creature, grant_source = validated
    commit_beam_me_up_return(host, seat, creature, grant_source=grant_source)
    return spec, creature, grant_source


def beam_me_up_stack_context(selected_option: Mapping[str, Any]) -> dict[str, Any]:
    """Return immutable stack context marking a spell cast via Beam me up (CR 702.196a)."""
    if not is_beam_me_up_option(selected_option) or not is_admitted_beam_me_up_option(
        selected_option
    ):
        return {}
    spec = BeamMeUpSpec.from_dict(selected_option[BEAM_ME_UP_SPEC_FIELD])
    payload: dict[str, Any] = {
        "schema_version": 1,
        "spec_fingerprint": spec.fingerprint,
        "cost_text": spec.cost_text,
    }
    grant_source = selected_option.get(BEAM_ME_UP_GRANT_SOURCE_FIELD)
    if grant_source is not None:
        payload["grant_source"] = str(grant_source)
    return {BEAM_ME_UP_STACK_CONTEXT_FIELD: payload}


def mark_card_beamed_up(card: CardInstance, selected_option: Mapping[str, Any]) -> None:
    """Annotate a stack card incarnation so replacement effects exile it on departure."""
    ctx = beam_me_up_stack_context(selected_option)
    if ctx:
        card.annotations[BEAM_ME_UP_STACK_ANNOTATION] = dict(
            ctx[BEAM_ME_UP_STACK_CONTEXT_FIELD]
        )


__all__ = [
    "BEAM_ME_UP_CAPABILITY_ID",
    "BEAM_ME_UP_GRANT_SOURCE_FIELD",
    "BEAM_ME_UP_OPTION_ID",
    "BEAM_ME_UP_PAYMENT_FIELD",
    "BEAM_ME_UP_SPEC_FIELD",
    "BEAM_ME_UP_STACK_ANNOTATION",
    "BEAM_ME_UP_STACK_CONTEXT_FIELD",
    "BEAM_ME_UP_TEMPLATE_ID",
    "BeamMeUpError",
    "BeamMeUpSpec",
    "CANT_BE_BEAMED_UP_ANNOTATION",
    "CANT_BE_BEAMED_UP_TEMPLATE_ID",
    "CantBeBeamedUpEffect",
    "MAROONED_NAME",
    "SCOTTY_GRANT_TEMPLATE_ID",
    "SCOTTY_NAME",
    "active_cant_be_beamed_up_effects",
    "beam_me_up_base_options",
    "beam_me_up_cast_allowed",
    "beam_me_up_leave_stack_destination",
    "beam_me_up_stack_context",
    "beam_me_up_stack_replacement",
    "build_beam_me_up_option",
    "commit_beam_me_up_cast_payment",
    "commit_beam_me_up_return",
    "compile_beam_me_up",
    "compile_cant_be_beamed_up_clause",
    "compiled_beam_me_up_spec",
    "creature_can_be_beamed_up",
    "dispatch_remove_and_move_stack_item",
    "eligible_beam_me_up_creatures",
    "is_admitted_beam_me_up_option",
    "is_beam_me_up_option",
    "is_beam_me_up_stack_item",
    "mark_beam_me_up_stack_item",
    "mark_card_beamed_up",
    "redirect_beam_me_up_stack_departure",
    "register_remove_and_move_stack_item_hook",
    "remove_and_move_stack_item",
    "scotty_granted_beam_me_up_spec",
    "validate_beam_me_up_commit",
    "validate_beam_me_up_proposal",
]
