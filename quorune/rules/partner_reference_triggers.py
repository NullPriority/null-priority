from __future__ import annotations

"""Neutral rules owner for partner-reference triggered abilities (CR 702.124n).

Covers two reusable triggered-ability shapes:
1. Cast-triggered draw:
   "Whenever you cast a <Subtype> spell or creature spell with <pairing ability>, draw a card."
2. Saga chapter reveal-until-match:
   "<Chapters> — Reveal cards from the top of your library until you reveal a
   <SubtypeA> card, a card with <pairing ability>, or a <SubtypeB> card. Put
   that card into your hand and the rest on the bottom of your library in a
   random order."

Strictly reuses existing trusted capabilities and ``partner_references``
effective-declaration evaluation (never falling back to printed text when an
explicit declaration snapshot is present).
"""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import random
import re
from typing import Any

from ..characteristic_evaluation import type_parts
from ..commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
    CommanderPairingKind,
    PartnerReference,
)
from ..errors import GameRuleError
from ..util import stable_json
from .partner_references import (
    PartnerReferenceSpec,
    live_card_partner_effect_matches,
    parse_partner_reference_phrase,
)


PARTNER_CAST_DRAW_TEMPLATE_ID = "partner-reference-cast-draw-v1"
PARTNER_CAST_DRAW_OPERATION = "draw"
PARTNER_CAST_DRAW_FIELD = "partner_reference_cast_draw"
PARTNER_CAST_DRAW_MECHANIC = "partner-reference-cast-draw"
PARTNER_CAST_DRAW_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "partner-reference",
    PARTNER_CAST_DRAW_MECHANIC,
)
PARTNER_CAST_DRAW_COVERAGE: tuple[str, ...] = (
    "partner_ability_reference",
    "partner_reference_cast_draw",
)

SAGA_REVEAL_PARTNER_TEMPLATE_ID = "saga-reveal-until-partner-reference-v1"
SAGA_REVEAL_PARTNER_OPERATION = "reveal_until_match_to_hand_rest_bottom_random"
SAGA_REVEAL_PARTNER_FIELD = "saga_reveal_until_partner"
SAGA_REVEAL_PARTNER_MECHANIC = "saga-reveal-until-partner-reference"
SAGA_REVEAL_PARTNER_CORE_MECHANICS: tuple[str, ...] = (
    "cr-714-saga-cards",
    "partner-reference",
    SAGA_REVEAL_PARTNER_MECHANIC,
)
SAGA_REVEAL_PARTNER_COVERAGE: tuple[str, ...] = (
    "partner_ability_reference",
    "saga_reveal_until_partner_reference",
)

_ROMAN_CHAPTERS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}
_BASE_CAST_DRAW_CAPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "trigger.effect.fixed_event",
    "zone.draw.library_to_hand",
)
_BASE_SAGA_REVEAL_CAPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "library.select.reveal_until_controller",
    "library.select.fixed_controller",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)
_SUBTYPE_RE = re.compile(r"^[A-Z][A-Za-z-]*$")
_CAST_DRAW_RE = re.compile(
    r"^Whenever you cast a (?P<subtype>[A-Z][A-Za-z-]*) spell or creature spell "
    r"with (?P<partner>[A-Za-z][A-Za-z '\u2018\u2019\u2014-]+), draw a card\.$",
)
_SAGA_REVEAL_RE = re.compile(
    r"^(?P<chapters>(?:I|II|III|IV|V|VI)(?:\s*,\s*(?:I|II|III|IV|V|VI))*)\s*"
    r"[\u2014-]\s*Reveal cards from the top of your library until you reveal "
    r"a (?P<subtype_a>[A-Z][A-Za-z-]*) card, a card with "
    r"(?P<partner>[A-Za-z][A-Za-z '\u2018\u2019\u2014-]+), or a "
    r"(?P<subtype_b>[A-Z][A-Za-z-]*) card\. Put that card into your hand and "
    r"the rest on the bottom of your library in a random order\.$",
)


def _normalize_line(text: str) -> str:
    cleaned = text.strip().replace("\u2018", "'").replace("\u2019", "'")
    return " ".join(cleaned.split())


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping):
                return type_parts(str(data.get("type_line") or ""))
        except Exception:
            pass
    return type_parts(str(getattr(card, "type_line", "") or ""))


def pairing_capability_for_kind(kind: CommanderPairingKind) -> str:
    """Return the existing trusted commander-pairing capability for ``kind``."""
    cap = PAIRING_CAPABILITY_BY_KIND.get(kind)
    if cap is None:
        raise GameRuleError(f"Unsupported commander pairing kind: {kind!r}")
    return cap


def partner_cast_draw_dependencies(spec: "PartnerCastDrawSpec") -> tuple[str, ...]:
    """Return strictly existing capabilities required for cast-draw triggers."""
    return (pairing_capability_for_kind(spec.partner_kind), *_BASE_CAST_DRAW_CAPS)


def saga_reveal_partner_dependencies(spec: "SagaRevealPartnerSpec") -> tuple[str, ...]:
    """Return strictly existing capabilities required for saga reveal triggers."""
    return (pairing_capability_for_kind(spec.partner_kind), *_BASE_SAGA_REVEAL_CAPS)


@dataclass(frozen=True, slots=True)
class PartnerCastDrawSpec:
    """Closed schema-1 spec for a subtype-or-pairing cast-triggered draw."""

    subtype: str
    partner_kind: CommanderPairingKind
    draw_count: int = 1
    creature_only_for_partner: bool = True
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise GameRuleError("PartnerCastDrawSpec schema_version must be 1")
        if not isinstance(self.subtype, str) or _SUBTYPE_RE.fullmatch(self.subtype) is None:
            raise GameRuleError(f"Invalid subtype in PartnerCastDrawSpec: {self.subtype!r}")
        if not isinstance(self.partner_kind, CommanderPairingKind):
            raise GameRuleError("partner_kind must be a CommanderPairingKind")
        if type(self.draw_count) is not int or self.draw_count != 1:
            raise GameRuleError("draw_count must be exactly 1")
        if type(self.creature_only_for_partner) is not bool:
            raise GameRuleError("creature_only_for_partner must be bool")

    def to_dict(self) -> dict[str, Any]:
        ref_spec = PartnerReferenceSpec(kind=self.partner_kind)
        return {
            "schema_version": self.schema_version,
            "subtype": self.subtype,
            "creature_only_for_partner": self.creature_only_for_partner,
            "draw_count": self.draw_count,
            "partner_reference": ref_spec.to_dict(),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PartnerCastDrawSpec":
        expected = {
            "schema_version",
            "subtype",
            "creature_only_for_partner",
            "draw_count",
            "partner_reference",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise GameRuleError("PartnerCastDrawSpec has a closed field set")
        ref = PartnerReferenceSpec.from_dict(value["partner_reference"])
        if ref.kind is None or ref.partner_name is not None:
            raise GameRuleError("PartnerCastDrawSpec requires a typed pairing kind")
        return cls(
            schema_version=value["schema_version"],
            subtype=value["subtype"],
            partner_kind=ref.kind,
            draw_count=value["draw_count"],
            creature_only_for_partner=value["creature_only_for_partner"],
        )


@dataclass(frozen=True, slots=True)
class SagaRevealPartnerSpec:
    """Closed schema-1 spec for a saga chapter reveal-until-match-rest-bottom-random."""

    chapters: tuple[int, ...]
    subtypes: tuple[str, ...]
    partner_kind: CommanderPairingKind
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise GameRuleError("SagaRevealPartnerSpec schema_version must be 1")
        if not self.chapters or any(type(c) is not int or c < 1 for c in self.chapters):
            raise GameRuleError("SagaRevealPartnerSpec chapters must be positive ints")
        if tuple(sorted(set(self.chapters))) != self.chapters:
            raise GameRuleError("SagaRevealPartnerSpec chapters must be sorted and unique")
        if len(self.subtypes) != 2 or any(
            not isinstance(s, str) or _SUBTYPE_RE.fullmatch(s) is None for s in self.subtypes
        ):
            raise GameRuleError("SagaRevealPartnerSpec requires exactly two valid subtypes")
        if not isinstance(self.partner_kind, CommanderPairingKind):
            raise GameRuleError("partner_kind must be a CommanderPairingKind")

    def to_dict(self) -> dict[str, Any]:
        ref_spec = PartnerReferenceSpec(kind=self.partner_kind)
        return {
            "schema_version": self.schema_version,
            "chapters": list(self.chapters),
            "subtypes": list(self.subtypes),
            "partner_reference": ref_spec.to_dict(),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SagaRevealPartnerSpec":
        expected = {"schema_version", "chapters", "subtypes", "partner_reference"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise GameRuleError("SagaRevealPartnerSpec has a closed field set")
        chapters_raw = value["chapters"]
        subtypes_raw = value["subtypes"]
        if not isinstance(chapters_raw, (list, tuple)) or not isinstance(subtypes_raw, (list, tuple)):
            raise GameRuleError("SagaRevealPartnerSpec chapters/subtypes must be sequences")
        ref = PartnerReferenceSpec.from_dict(value["partner_reference"])
        if ref.kind is None or ref.partner_name is not None:
            raise GameRuleError("SagaRevealPartnerSpec requires a typed pairing kind")
        return cls(
            schema_version=value["schema_version"],
            chapters=tuple(chapters_raw),
            subtypes=tuple(subtypes_raw),
            partner_kind=ref.kind,
        )


def parse_partner_cast_draw_clause(text: str) -> PartnerCastDrawSpec | None:
    """Parse exact cast-triggered draw text referencing a subtype or pairing ability."""
    if type(text) is not str:
        return None
    match = _CAST_DRAW_RE.fullmatch(_normalize_line(text))
    if match is None:
        return None
    ref = parse_partner_reference_phrase(match.group("partner"))
    if ref is None or ref.kind is None or ref.partner_name is not None:
        return None
    return PartnerCastDrawSpec(subtype=match.group("subtype"), partner_kind=ref.kind)


def parse_saga_reveal_partner_clause(text: str) -> SagaRevealPartnerSpec | None:
    """Parse exact saga chapter reveal-until-match text referencing a pairing ability."""
    if type(text) is not str:
        return None
    match = _SAGA_REVEAL_RE.fullmatch(_normalize_line(text))
    if match is None:
        return None
    chapters = tuple(_ROMAN_CHAPTERS[tok.strip()] for tok in match.group("chapters").split(","))
    if tuple(sorted(set(chapters))) != chapters:
        return None
    ref = parse_partner_reference_phrase(match.group("partner"))
    if ref is None or ref.kind is None or ref.partner_name is not None:
        return None
    return SagaRevealPartnerSpec(
        chapters=chapters,
        subtypes=(match.group("subtype_a"), match.group("subtype_b")),
        partner_kind=ref.kind,
    )


def partner_cast_draw_effect(spec: PartnerCastDrawSpec) -> dict[str, Any]:
    """Return the closed descriptor effect for a partner-reference cast draw."""
    return {
        "op": PARTNER_CAST_DRAW_OPERATION,
        "player": "$controller",
        "count": spec.draw_count,
        "private": True,
        PARTNER_CAST_DRAW_FIELD: spec.to_dict(),
    }


def partner_cast_draw_condition(spec: PartnerCastDrawSpec) -> dict[str, Any]:
    """Return the closed event condition for a partner-reference cast trigger."""
    return {
        "op": "subtype_or_creature_with_partner_reference",
        "caster": "$controller",
        "subtype": spec.subtype,
        "creature_only_for_partner": spec.creature_only_for_partner,
        "partner_reference": PartnerReferenceSpec(kind=spec.partner_kind).to_dict(),
    }


def saga_reveal_partner_effect(spec: SagaRevealPartnerSpec) -> dict[str, Any]:
    """Return the closed descriptor effect for a saga reveal-until-partner trigger."""
    return {
        "op": SAGA_REVEAL_PARTNER_OPERATION,
        "player": "$controller",
        SAGA_REVEAL_PARTNER_FIELD: spec.to_dict(),
    }


def partner_cast_draw_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
) -> tuple[str, ...]:
    """Validate shape and return existing trusted capabilities for cast-draw nodes."""
    if target_schema is not None or len(effects) != 1:
        return ()
    if PARTNER_CAST_DRAW_MECHANIC not in mechanic_ids:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or PARTNER_CAST_DRAW_FIELD not in effect:
        return ()
    try:
        spec = PartnerCastDrawSpec.from_dict(effect[PARTNER_CAST_DRAW_FIELD])
    except (GameRuleError, TypeError, ValueError, KeyError):
        return ()
    if effect != partner_cast_draw_effect(spec):
        return ()
    return partner_cast_draw_dependencies(spec)


def saga_reveal_partner_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
) -> tuple[str, ...]:
    """Validate shape and return existing trusted capabilities for saga reveal nodes."""
    if target_schema is not None or len(effects) != 1:
        return ()
    if SAGA_REVEAL_PARTNER_MECHANIC not in mechanic_ids:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or SAGA_REVEAL_PARTNER_FIELD not in effect:
        return ()
    try:
        spec = SagaRevealPartnerSpec.from_dict(effect[SAGA_REVEAL_PARTNER_FIELD])
    except (GameRuleError, TypeError, ValueError, KeyError):
        return ()
    if effect != saga_reveal_partner_effect(spec):
        return ()
    return saga_reveal_partner_dependencies(spec)


def partner_cast_draw_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled CardProgram for partner-reference cast-draw triggers."""
    matched = any(
        isinstance(e, Mapping) and PARTNER_CAST_DRAW_FIELD in e for e in program.effects
    )
    if not matched:
        return ()
    deps = partner_cast_draw_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if not deps or program.event != "spell.cast" or program.active_zone != "battlefield":
        raise GameRuleError("Invalid partner-reference cast-draw CardProgram")
    return deps


def saga_reveal_partner_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled CardProgram for saga reveal-until-partner triggers."""
    matched = any(
        isinstance(e, Mapping) and SAGA_REVEAL_PARTNER_FIELD in e for e in program.effects
    )
    if not matched:
        return ()
    deps = saga_reveal_partner_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if not deps or program.active_zone != "battlefield":
        raise GameRuleError("Invalid saga reveal-until-partner CardProgram")
    spec = SagaRevealPartnerSpec.from_dict(program.effects[0][SAGA_REVEAL_PARTNER_FIELD])
    valid_events = {f"saga.chapter.{chapter}" for chapter in spec.chapters}
    if program.event not in valid_events:
        raise GameRuleError(
            f"Invalid saga reveal-until-partner event {program.event!r}; expected one of {sorted(valid_events)}"
        )
    return deps


def partner_cast_draw_event_condition_matches(
    host: Any,
    condition: Mapping[str, Any],
    *,
    source: Any,
    context: Mapping[str, Any],
) -> bool:
    """Read-only event-condition adapter for ``trigger_discovery.semantic_event_condition_matches``."""
    expected_keys = {
        "op",
        "caster",
        "subtype",
        "creature_only_for_partner",
        "partner_reference",
    }
    if not isinstance(condition, Mapping) or set(condition) != expected_keys:
        return False
    if condition.get("op") != "subtype_or_creature_with_partner_reference":
        return False
    if condition.get("caster") != "$controller":
        return False
    try:
        ref = PartnerReferenceSpec.from_dict(condition["partner_reference"])
        if ref.kind is None or ref.partner_name is not None:
            return False
        spec = PartnerCastDrawSpec(
            subtype=condition["subtype"],
            partner_kind=ref.kind,
            creature_only_for_partner=condition["creature_only_for_partner"],
        )
    except (GameRuleError, TypeError, ValueError, KeyError):
        return False
    caster = context.get("controller") or context.get("caster") or context.get("actor")
    if not isinstance(caster, str) or not caster:
        return False
    spell_card = None
    object_id = context.get("object_id")
    if isinstance(object_id, str) and object_id:
        spell_card = host.state.cards.get(object_id)
    if spell_card is None:
        card_ref = context.get("card")
        if isinstance(card_ref, str) and card_ref:
            for candidate in host.state.cards.values():
                if getattr(candidate, "ref", None) == card_ref:
                    spell_card = candidate
                    break
    if spell_card is None:
        return False
    return partner_cast_draw_matches(
        host,
        spell_card,
        caster=caster,
        source_card=source,
        spec=spec,
    )


def partner_cast_draw_matches(
    host: Any,
    spell_card: Any,
    *,
    caster: str,
    source_card: Any,
    spec: PartnerCastDrawSpec,
) -> bool:
    """Evaluate whether ``spell_card`` triggers a battlefield cast-draw permanent."""
    if (
        getattr(source_card, "zone", None) != "battlefield"
        or getattr(source_card, "phased_out", False)
        or getattr(source_card, "controller", None) != caster
    ):
        return False
    types, subtypes, _ = _card_type_parts(host, spell_card)
    if spec.subtype.casefold() in subtypes:
        return True
    if spec.creature_only_for_partner and "creature" not in types:
        return False
    return live_card_partner_effect_matches(
        host,
        spell_card,
        PartnerReference(kind=spec.partner_kind),
    )


def saga_reveal_partner_card_matches(
    host: Any,
    revealed_card: Any,
    spec: SagaRevealPartnerSpec,
) -> bool:
    """Return True iff ``revealed_card`` matches a subtype or pairing ability in ``spec``."""
    _, subtypes, _ = _card_type_parts(host, revealed_card)
    wanted_subtypes = {s.casefold() for s in spec.subtypes}
    if subtypes & wanted_subtypes:
        return True
    return live_card_partner_effect_matches(
        host,
        revealed_card,
        PartnerReference(kind=spec.partner_kind),
    )


def _deterministic_shuffle(items: list[str], *, seed_material: dict[str, Any]) -> list[str]:
    digest = hashlib.sha256(stable_json(seed_material).encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    out = list(items)
    rng.shuffle(out)
    return out


def resolve_saga_reveal_partner(
    host: Any,
    *,
    actor: str,
    spec: SagaRevealPartnerSpec,
    chapter: int,
    source_ref: str,
) -> dict[str, Any]:
    """Reveal from top of library (``library[-1]``) until a matching card is found.

    Moves the first match into ``hand`` (private) and puts all other revealed
    cards on the bottom of ``library`` (index 0) in a deterministic seeded random
    order. If no card matches, every revealed card goes to the bottom in random
    order and nothing enters ``hand``.
    """
    if chapter not in spec.chapters:
        raise GameRuleError(f"Chapter {chapter} is not valid for {spec.chapters}")
    player = host.state.players.get(actor)
    if player is None:
        raise GameRuleError(f"Unknown seat: {actor!r}")
    library: list[str] = player.zones["library"]
    revealed: list[str] = []
    matched_id: str | None = None
    for oid in reversed(library):
        card = host.state.cards[oid]
        revealed.append(oid)
        if saga_reveal_partner_card_matches(host, card, spec):
            matched_id = oid
            break
    rest = [oid for oid in revealed if oid != matched_id]
    if matched_id is not None:
        seats = tuple(getattr(host, "seats", ()) or ())
        move_kwargs: dict[str, Any] = {
            "reason": f"{SAGA_REVEAL_PARTNER_OPERATION}:chapter_{chapter}:match",
            "semantic_events": True,
        }
        if seats:
            move_kwargs["reveal_to"] = seats
        host.move_card(matched_id, "hand", **move_kwargs)
    seed_val = getattr(host.state, "rng_seed", 0)
    turn_seq = getattr(host.state, "turn_sequence", 0)
    ordered_bottom = _deterministic_shuffle(
        rest,
        seed_material={
            "seed": seed_val,
            "turn": turn_seq,
            "actor": actor,
            "source": source_ref,
            "chapter": chapter,
            "rest": rest,
        },
    )
    for oid in ordered_bottom:
        host.move_card(
            oid,
            "library",
            position="bottom",
            reason=f"{SAGA_REVEAL_PARTNER_OPERATION}:chapter_{chapter}:bottom",
            semantic_events=False,
        )
    return {
        "revealed_count": len(revealed),
        "matched_object_id": matched_id,
        "bottom_count": len(ordered_bottom),
        "chapter": chapter,
    }


def execute_saga_reveal_partner_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Runtime dispatch wrapper for ``damage_life_and_turns`` effect routing."""
    if operation != SAGA_REVEAL_PARTNER_OPERATION:
        raise GameRuleError(f"Unsupported saga reveal operation: {operation!r}")
    if not isinstance(effect, Mapping) or SAGA_REVEAL_PARTNER_FIELD not in effect:
        raise GameRuleError("Missing saga_reveal_until_partner descriptor")
    spec = SagaRevealPartnerSpec.from_dict(effect[SAGA_REVEAL_PARTNER_FIELD])
    chapter_raw = effect.get("chapter")
    stack_item = effect.get("stack_item")
    if chapter_raw is None and stack_item is not None:
        item_ctx = getattr(stack_item, "context", None) or {}
        chapter_raw = item_ctx.get("chapter")
        if chapter_raw is None:
            event_name = str(item_ctx.get("event") or "")
            if event_name.startswith("saga.chapter."):
                suffix = event_name.removeprefix("saga.chapter.")
                if suffix.isdigit():
                    chapter_raw = int(suffix)
    if type(chapter_raw) is not int or chapter_raw not in spec.chapters:
        raise GameRuleError(
            f"Saga reveal-until-partner requires chapter in {spec.chapters}; got {chapter_raw!r}"
        )
    source_ref = str(
        effect.get("source")
        or (getattr(stack_item, "source_ref", None) if stack_item is not None else None)
        or reason
    )
    return resolve_saga_reveal_partner(
        host,
        actor=actor,
        spec=spec,
        chapter=chapter_raw,
        source_ref=source_ref,
    )


__all__ = [
    "PARTNER_CAST_DRAW_CORE_MECHANICS",
    "PARTNER_CAST_DRAW_COVERAGE",
    "PARTNER_CAST_DRAW_FIELD",
    "PARTNER_CAST_DRAW_MECHANIC",
    "PARTNER_CAST_DRAW_OPERATION",
    "PARTNER_CAST_DRAW_TEMPLATE_ID",
    "SAGA_REVEAL_PARTNER_CORE_MECHANICS",
    "SAGA_REVEAL_PARTNER_COVERAGE",
    "SAGA_REVEAL_PARTNER_FIELD",
    "SAGA_REVEAL_PARTNER_MECHANIC",
    "SAGA_REVEAL_PARTNER_OPERATION",
    "SAGA_REVEAL_PARTNER_TEMPLATE_ID",
    "PartnerCastDrawSpec",
    "SagaRevealPartnerSpec",
    "execute_saga_reveal_partner_effect",
    "pairing_capability_for_kind",
    "parse_partner_cast_draw_clause",
    "parse_saga_reveal_partner_clause",
    "partner_cast_draw_condition",
    "partner_cast_draw_dependencies",
    "partner_cast_draw_effect",
    "partner_cast_draw_event_condition_matches",
    "partner_cast_draw_matches",
    "partner_cast_draw_node_capabilities",
    "partner_cast_draw_program_dependencies",
    "resolve_saga_reveal_partner",
    "saga_reveal_partner_card_matches",
    "saga_reveal_partner_dependencies",
    "saga_reveal_partner_effect",
    "saga_reveal_partner_node_capabilities",
    "saga_reveal_partner_program_dependencies",
]
