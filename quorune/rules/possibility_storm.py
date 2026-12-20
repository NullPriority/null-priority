"""Possibility Storm: isolated typed trigger, exile-until-match, free cast, and bottom-randomizer.

Oracle text:
    Whenever a player casts a spell from their hand, that player exiles it,
    then exiles cards from the top of their library until they exile a card
    that shares a card type with it. That player may cast that card without
    paying its mana cost. Then they put all cards exiled with this enchantment
    on the bottom of their library in a random order.

Zero locked-file edits are made by this module. Exact hook required to wire live
spell casts:
    File: quorune/rules/casting/commit.py (after line 1470, before ``enqueue_trigger_batch``)
        from ..possibility_storm import collect_possibility_storm_triggers
        trigger_batch.extend(collect_possibility_storm_triggers(host, cast_event))
"""

from __future__ import annotations

import copy
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_state import (
    card_has_current_exile_link,
    record_linked_ability_exile,
)
from ..linked_exile_return_model import ExiledObjectIdentity
from ..zone_transitions import ZoneTransitionOwner

POSSIBILITY_STORM_ORACLE_ID = "8586169f-cb8c-4424-ba64-a7c1cc00680e"
POSSIBILITY_STORM_NAME = "Possibility Storm"
POSSIBILITY_STORM_TEMPLATE_ID = "possibility-storm-hand-cast-v1"
POSSIBILITY_STORM_ABILITY_PAIR = "possibility-storm:exile-and-bottom"
POSSIBILITY_STORM_CAPABILITY = "trigger.cast.hand_exile_until_shared_type_free_cast_bottom_random"
POSSIBILITY_STORM_OPERATION = "possibility_storm_hand_cast"
POSSIBILITY_STORM_OPTION_FIELD = "possibility_storm_free_cast"

PRIMARY_CARD_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
        "tribal",
    }
)

VALID_POSSIBILITY_STORM_ACTIONS = frozenset({"cast", "decline"})

DEPENDENCIES = (
    POSSIBILITY_STORM_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.exile.linked_ability_pair",
)

POSSIBILITY_STORM_TRIGGER_TEXT = (
    "Whenever a player casts a spell from their hand, that player exiles it, "
    "then exiles cards from the top of their library until they exile a card "
    "that shares a card type with it. That player may cast that card without "
    "paying its mana cost. Then they put all cards exiled with this enchantment "
    "on the bottom of their library in a random order."
)

COMMIT_HOOK_SPEC = {
    "file": "quorune/rules/casting/commit.py",
    "before": "enqueue_trigger_batch(host, trigger_batch)",
    "lines": (
        "from ..possibility_storm import possibility_storm_trigger_items",
        "trigger_batch.extend(possibility_storm_trigger_items(host, cast_event, spell_item=item))",
    ),
}


def extract_possibility_storm_card_types(type_line: str | Iterable[str]) -> frozenset[str]:
    """Return canonical primary MTG card types (excluding supertypes and subtypes)."""
    if isinstance(type_line, str):
        left = type_line.split("—", 1)[0].split("-", 1)[0]
        tokens = (tok.strip().casefold() for tok in left.split())
    else:
        tokens = (
            tok.strip().casefold()
            for tok in type_line
            if isinstance(tok, str) and tok.strip()
        )
    return frozenset(tok for tok in tokens if tok in PRIMARY_CARD_TYPES)


def is_possibility_storm_hand_cast(origin: Any) -> bool:
    """Return True only when a spell was cast from its caster's hand."""
    return type(origin) is str and origin.strip().casefold() == "hand"


def shares_possibility_storm_card_type(
    source_types: Iterable[str],
    candidate_types: Iterable[str],
) -> bool:
    """Return True if two cards share at least one primary card type."""
    return bool(
        extract_possibility_storm_card_types(source_types)
        & extract_possibility_storm_card_types(candidate_types)
    )


def _card_type_line(host: Any, card: Any) -> str:
    type_line = getattr(card, "type_line", None)
    if isinstance(type_line, str) and type_line.strip():
        return type_line
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        rec_types = getattr(record, "type_line", None) if record is not None else None
        if isinstance(rec_types, str) and rec_types.strip():
            return rec_types
    return ""


_COMPILED_POSSIBILITY_STORM_CACHE: dict[int, tuple[Any, bool]] = {}


def _record_has_possibility_storm_trigger(record: Any) -> bool:
    cached = _COMPILED_POSSIBILITY_STORM_CACHE.get(id(record))
    if cached is not None and cached[0] == record:
        return cached[1]
    from ..oracle_ir import compile_oracle_card

    try:
        card_ir = compile_oracle_card(record)
    except (AttributeError, TypeError, ValueError):
        return False
    matched = any(
        node.template_id == POSSIBILITY_STORM_TEMPLATE_ID
        or any(
            isinstance(effect, Mapping) and effect.get("op") == POSSIBILITY_STORM_OPERATION
            for effect in node.effects
        )
        for face in card_ir.faces
        for node in face.nodes
    )
    if len(_COMPILED_POSSIBILITY_STORM_CACHE) >= 2048:
        _COMPILED_POSSIBILITY_STORM_CACHE.clear()
    _COMPILED_POSSIBILITY_STORM_CACHE[id(record)] = (record, matched)
    return matched


def _is_possibility_storm_card(host: Any, card: Any) -> bool:
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        if record is not None and _record_has_possibility_storm_trigger(record):
            return True
    return False


@dataclass(frozen=True, slots=True)
class PossibilityStormSource:
    """One live, unphased battlefield Possibility Storm permanent."""

    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    controller: str

    def __post_init__(self) -> None:
        for label, value in (
            ("source_object_id", self.source_object_id),
            ("source_ref", self.source_ref),
            ("source_logical_object_id", self.source_logical_object_id),
            ("controller", self.controller),
        ):
            if type(value) is not str or not value:
                raise GameRuleError(f"PossibilityStormSource requires non-empty {label}")

    def identity(self) -> ContinuousObjectIdentity:
        return ContinuousObjectIdentity(
            object_id=self.source_object_id,
            logical_object_id=self.source_logical_object_id,
        )


@dataclass(frozen=True, slots=True)
class PossibilityStormTriggerBinding:
    """Closed, replayable binding for one Possibility Storm hand-cast trigger."""

    source: PossibilityStormSource
    caster: str
    spell_stack_id: str
    spell_object_id: str
    spell_ref: str
    spell_logical_object_id: str
    spell_types: tuple[str, ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise GameRuleError("PossibilityStormTriggerBinding requires schema_version=1")
        if not isinstance(self.source, PossibilityStormSource):
            raise GameRuleError("PossibilityStormTriggerBinding requires PossibilityStormSource")
        for label, value in (
            ("caster", self.caster),
            ("spell_stack_id", self.spell_stack_id),
            ("spell_object_id", self.spell_object_id),
            ("spell_ref", self.spell_ref),
            ("spell_logical_object_id", self.spell_logical_object_id),
        ):
            if type(value) is not str or not value:
                raise GameRuleError(f"PossibilityStormTriggerBinding requires non-empty {label}")
        normalized = tuple(sorted(extract_possibility_storm_card_types(self.spell_types)))
        if not normalized:
            raise GameRuleError("PossibilityStormTriggerBinding requires at least one card type")
        object.__setattr__(self, "spell_types", normalized)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "operation": POSSIBILITY_STORM_OPERATION,
            "source_object_id": self.source.source_object_id,
            "source_ref": self.source.source_ref,
            "source_logical_object_id": self.source.source_logical_object_id,
            "source_controller": self.source.controller,
            "caster": self.caster,
            "spell_stack_id": self.spell_stack_id,
            "spell_object_id": self.spell_object_id,
            "spell_ref": self.spell_ref,
            "spell_logical_object_id": self.spell_logical_object_id,
            "spell_types": list(self.spell_types),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> PossibilityStormTriggerBinding:
        if not isinstance(payload, Mapping) or payload.get("operation") != POSSIBILITY_STORM_OPERATION:
            raise GameRuleError("Invalid PossibilityStormTriggerBinding payload")
        source = PossibilityStormSource(
            source_object_id=payload["source_object_id"],
            source_ref=payload["source_ref"],
            source_logical_object_id=payload["source_logical_object_id"],
            controller=payload["source_controller"],
        )
        return cls(
            source=source,
            caster=payload["caster"],
            spell_stack_id=payload["spell_stack_id"],
            spell_object_id=payload["spell_object_id"],
            spell_ref=payload["spell_ref"],
            spell_logical_object_id=payload["spell_logical_object_id"],
            spell_types=tuple(payload["spell_types"]),
            schema_version=payload.get("schema_version", 1),
        )


@dataclass(frozen=True, slots=True)
class PossibilityStormFreeCastOffer:
    """Server-side offer allowing the caster to freely cast the matched exiled card."""

    source: PossibilityStormSource
    caster: str
    card_object_id: str
    card_ref: str
    card_logical_object_id: str
    card_types: tuple[str, ...]
    exiled_refs: tuple[str, ...]
    origin: str = "exile"
    without_paying_mana_cost: bool = True

    def choice_view(self, viewer: str) -> dict[str, Any]:
        """Privacy-safe choice schema: only the caster sees the free-cast offer."""
        if viewer != self.caster:
            return {}
        return {
            "type": "possibility_storm_free_cast",
            "source_ref": self.source.source_ref,
            "caster": self.caster,
            "origin": self.origin,
            "without_paying_mana_cost": self.without_paying_mana_cost,
            "candidate_ref": self.card_ref,
            "candidate_types": list(self.card_types),
            "actions": ["cast", "decline"],
        }


@dataclass(frozen=True, slots=True)
class PossibilityStormFreeCastDescriptor:
    """Validated descriptor for casting the matched card from exile without paying mana."""

    source_ref: str
    source_logical_object_id: str
    caster: str
    card_object_id: str
    card_ref: str
    card_logical_object_id: str
    origin: str = "exile"
    without_paying_mana_cost: bool = True
    triggers_possibility_storm: bool = False

    def to_option_payload(self) -> dict[str, Any]:
        return {
            "operation": POSSIBILITY_STORM_OPERATION,
            "source_ref": self.source_ref,
            "source_logical_object_id": self.source_logical_object_id,
            "caster": self.caster,
            "card_object_id": self.card_object_id,
            "card_ref": self.card_ref,
            "card_logical_object_id": self.card_logical_object_id,
            "origin": self.origin,
            "without_paying_mana_cost": self.without_paying_mana_cost,
            "triggers_possibility_storm": self.triggers_possibility_storm,
        }


@dataclass(frozen=True, slots=True)
class PossibilityStormResolution:
    """Immutable result of resolving one Possibility Storm trigger."""

    caster: str
    source_ref: str
    spell_exiled: bool
    exiled_spell_ref: str | None
    matched_card_ref: str | None
    cast_descriptor: PossibilityStormFreeCastDescriptor | None
    returned_to_bottom_refs: tuple[str, ...]
    rng_seed: int | str | None


def find_active_possibility_storm_sources(host: Any) -> tuple[PossibilityStormSource, ...]:
    """Return every live, non-phased-out battlefield Possibility Storm source."""
    sources: list[PossibilityStormSource] = []
    for seat in getattr(host.state, "players", ()):
        player = host.state.players[seat]
        if not player.in_game:
            continue
        for object_id in player.zones.get("battlefield", ()):
            card = host.state.cards.get(object_id)
            if card is None or card.zone != "battlefield" or card.phased_out:
                continue
            if not _is_possibility_storm_card(host, card):
                continue
            sources.append(
                PossibilityStormSource(
                    source_object_id=card.object_id,
                    source_ref=card.ref,
                    source_logical_object_id=card.logical_object_id,
                    controller=card.controller,
                )
            )
    return tuple(sources)


def collect_possibility_storm_triggers(
    host: Any,
    cast_event: Any,
    *,
    spell_stack_id: str | None = None,
) -> list[dict[str, Any]]:
    """Build trigger descriptors for Possibility Storm when a spell is cast from hand."""
    origin = getattr(cast_event, "origin", None)
    if not is_possibility_storm_hand_cast(origin):
        return []
    caster = (
        getattr(cast_event, "actor", None)
        or getattr(cast_event, "caster", None)
        or getattr(cast_event, "controller", None)
    )
    resolved_stack_id = (
        spell_stack_id
        or getattr(cast_event, "stack_id", None)
        or getattr(cast_event, "stack_ref", None)
    )
    spell_object_id = (
        getattr(cast_event, "card_object_id", None)
        or getattr(cast_event, "object_id", None)
    )
    spell_ref = getattr(cast_event, "card_ref", None)
    spell_logical_object_id = (
        getattr(cast_event, "object_incarnation", None)
        or getattr(cast_event, "logical_object_id", None)
    )
    raw_types = getattr(cast_event, "types", ())
    spell_types = extract_possibility_storm_card_types(raw_types)
    if (
        not caster
        or not resolved_stack_id
        or not spell_object_id
        or not spell_ref
        or not spell_logical_object_id
        or not spell_types
    ):
        return []
    sources = find_active_possibility_storm_sources(host)
    triggers: list[dict[str, Any]] = []
    for source in sources:
        binding = PossibilityStormTriggerBinding(
            source=source,
            caster=caster,
            spell_stack_id=resolved_stack_id,
            spell_object_id=spell_object_id,
            spell_ref=spell_ref,
            spell_logical_object_id=spell_logical_object_id,
            spell_types=tuple(sorted(spell_types)),
        )
        triggers.append(
            {
                "kind": "possibility_storm",
                "controller": source.controller,
                "source_ref": source.source_ref,
                "binding": binding.to_dict(),
            }
        )
    return triggers


def possibility_storm_trigger_items(
    host: Any,
    cast_event: Any,
    *,
    spell_item: Any | None = None,
) -> list[Any]:
    """Build triggered-ability StackItems for active Possibility Storm sources."""
    from ..model import StackItem

    descriptors = collect_possibility_storm_triggers(
        host,
        cast_event,
        spell_stack_id=(
            getattr(spell_item, "stack_id", None) if spell_item is not None else None
        ),
    )
    if not descriptors:
        return []
    seats = list(getattr(host, "seats", ()))
    items: list[StackItem] = []
    for desc in descriptors:
        binding = desc["binding"]
        ref = host._next_ref("S")
        spell_label = getattr(spell_item, "label", None) if spell_item is not None else None
        label = (
            f"{POSSIBILITY_STORM_NAME} — {spell_label}"
            if spell_label
            else f"{POSSIBILITY_STORM_NAME} — exile and cast"
        )
        stack_ref = (
            getattr(spell_item, "ref", None)
            if spell_item is not None
            else getattr(cast_event, "stack_ref", None)
        )
        context: dict[str, Any] = {
            "op": POSSIBILITY_STORM_OPERATION,
            "source_ref": binding["source_ref"],
            "source_logical_object_id": binding["source_logical_object_id"],
            "possibility_storm_binding": copy.deepcopy(binding),
        }
        if stack_ref:
            context["stack"] = stack_ref
        items.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=desc["controller"],
                label=label,
                source_object_id=binding["source_object_id"],
                semantic_key=f"{POSSIBILITY_STORM_OPERATION}:hand_cast",
                visibility=seats,
                context=context,
            )
        )
    return items


def _record_exile_link(host: Any, source: PossibilityStormSource, card: Any) -> None:
    if card.zone != "exile" or card.face_down:
        return
    identity = ExiledObjectIdentity(
        object_id=card.object_id,
        ref=card.ref,
        logical_object_id=card.logical_object_id,
    )
    record_linked_ability_exile(
        host,
        source=source.identity(),
        ability_pair=POSSIBILITY_STORM_ABILITY_PAIR,
        objects=(identity,),
    )


def _move_to_exile(host: Any, card: Any, *, reason: str) -> Any:
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        ((card.object_id, "exile"),),
        reason=reason,
    )
    return moved[0] if moved else card


def _move_to_library_bottom_in_order(host: Any, cards: Sequence[Any], *, reason: str) -> tuple[str, ...]:
    if not cards:
        return ()
    returned_refs: list[str] = []
    for card in cards:
        owner = host.state.players[card.owner]
        if card.zone == "exile" and card.object_id in owner.zones.get("exile", ()):
            moved = ZoneTransitionOwner(host).move_cards_simultaneously(
                ((card.object_id, "library"),),
                reason=reason,
            )
            moved_card = moved[0] if moved else card
            library = owner.zones["library"]
            if moved_card.object_id in library:
                # Place deterministically at the bottom (index 0) while appending in shuffled order.
                library.remove(moved_card.object_id)
                library.insert(0, moved_card.object_id)
            returned_refs.append(moved_card.ref)
    return tuple(returned_refs)


def _find_live_stack_spell(host: Any, binding: PossibilityStormTriggerBinding) -> tuple[Any, Any] | None:
    matching = [
        item
        for item in getattr(host.state, "stack", ())
        if item.kind == "spell"
        and item.stack_id == binding.spell_stack_id
        and item.card_object_id == binding.spell_object_id
    ]
    if len(matching) != 1:
        return None
    item = matching[0]
    card = host.state.cards.get(item.card_object_id)
    if (
        card is None
        or card.zone != "stack"
        or card.logical_object_id != binding.spell_logical_object_id
    ):
        return None
    return item, card


def resolve_possibility_storm_trigger(
    host: Any,
    binding: PossibilityStormTriggerBinding,
    *,
    choose_cast: bool = False,
    rng_seed: int | str | None = None,
) -> PossibilityStormResolution:
    """Resolve Possibility Storm: exile spell, exile until shared type, optional free cast, bottom random.

    If the triggering spell already left the stack (e.g., countered or exiled by another
    Possibility Storm), nothing is exiled and no library cards are touched.
    """
    if not isinstance(binding, PossibilityStormTriggerBinding):
        raise GameRuleError("resolve_possibility_storm_trigger requires PossibilityStormTriggerBinding")
    live = _find_live_stack_spell(host, binding)
    if live is None:
        return PossibilityStormResolution(
            caster=binding.caster,
            source_ref=binding.source.source_ref,
            spell_exiled=False,
            exiled_spell_ref=None,
            matched_card_ref=None,
            cast_descriptor=None,
            returned_to_bottom_refs=(),
            rng_seed=rng_seed,
        )

    item, spell_card = live
    # Step 1: Exile the triggering spell from the stack via canonical Beam me up redirect.
    from .casting.beam_me_up import dispatch_remove_and_move_stack_item

    _, exiled_spell = dispatch_remove_and_move_stack_item(
        host,
        item,
        "exile",
        reason=POSSIBILITY_STORM_NAME,
    )
    if exiled_spell is None:
        exiled_spell = _move_to_exile(host, spell_card, reason=POSSIBILITY_STORM_NAME)
    exiled_cards: list[Any] = []
    if exiled_spell.zone == "exile":
        _record_exile_link(host, binding.source, exiled_spell)
        exiled_cards.append(exiled_spell)

    # Step 2: Exile cards from the top of the caster's library until one shares a card type.
    player = host.state.players[binding.caster]
    matched_card: Any | None = None
    while player.zones.get("library"):
        top_id = player.zones["library"][-1]
        top_card = host.state.cards.get(top_id)
        if top_card is None:
            player.zones["library"].pop()
            continue
        moved = _move_to_exile(host, top_card, reason=POSSIBILITY_STORM_NAME)
        if moved.zone == "exile":
            _record_exile_link(host, binding.source, moved)
            exiled_cards.append(moved)
        card_types = extract_possibility_storm_card_types(_card_type_line(host, moved))
        if shares_possibility_storm_card_type(binding.spell_types, card_types):
            matched_card = moved
            break

    # Step 3: Optional free cast of the matched card (never cast a land).
    cast_descriptor: PossibilityStormFreeCastDescriptor | None = None
    if matched_card is not None and matched_card.zone == "exile":
        matched_types = extract_possibility_storm_card_types(_card_type_line(host, matched_card))
        can_cast_free = (
            "land" not in matched_types
            and card_has_current_exile_link(
                matched_card,
                source_incarnation=binding.source.source_logical_object_id,
                ability_pair=POSSIBILITY_STORM_ABILITY_PAIR,
            )
        )
        if choose_cast and can_cast_free:
            cast_descriptor = PossibilityStormFreeCastDescriptor(
                source_ref=binding.source.source_ref,
                source_logical_object_id=binding.source.source_logical_object_id,
                caster=binding.caster,
                card_object_id=matched_card.object_id,
                card_ref=matched_card.ref,
                card_logical_object_id=matched_card.logical_object_id,
                origin="exile",
                without_paying_mana_cost=True,
                triggers_possibility_storm=False,
            )
            exiled_cards = [c for c in exiled_cards if c.object_id != matched_card.object_id]

    # Step 4: Put all remaining cards exiled with this enchantment on the bottom in a random order.
    shuffled = list(exiled_cards)
    rng = random.Random(rng_seed)
    rng.shuffle(shuffled)
    returned_refs = _move_to_library_bottom_in_order(
        host,
        shuffled,
        reason=f"{POSSIBILITY_STORM_NAME} bottom library",
    )

    return PossibilityStormResolution(
        caster=binding.caster,
        source_ref=binding.source.source_ref,
        spell_exiled=exiled_spell.zone in {"exile", "library"},
        exiled_spell_ref=exiled_spell.ref if exiled_spell is not None else None,
        matched_card_ref=matched_card.ref if matched_card is not None else None,
        cast_descriptor=cast_descriptor,
        returned_to_bottom_refs=returned_refs,
        rng_seed=rng_seed,
    )


def build_possibility_storm_free_cast_offer(
    host: Any,
    binding: PossibilityStormTriggerBinding,
    matched_card: Any,
    exiled_refs: Sequence[str],
) -> PossibilityStormFreeCastOffer | None:
    """Create a privacy-safe free-cast offer for the matched exiled card."""
    if matched_card is None or matched_card.zone != "exile":
        return None
    card_types = extract_possibility_storm_card_types(_card_type_line(host, matched_card))
    if "land" in card_types or not card_types:
        return None
    if not card_has_current_exile_link(
        matched_card,
        source_incarnation=binding.source.source_logical_object_id,
        ability_pair=POSSIBILITY_STORM_ABILITY_PAIR,
    ):
        return None
    return PossibilityStormFreeCastOffer(
        source=binding.source,
        caster=binding.caster,
        card_object_id=matched_card.object_id,
        card_ref=matched_card.ref,
        card_logical_object_id=matched_card.logical_object_id,
        card_types=tuple(sorted(card_types)),
        exiled_refs=tuple(exiled_refs),
    )


def resolve_possibility_storm_choice_response(
    offer: PossibilityStormFreeCastOffer,
    *,
    actor: str,
    action: str,
) -> PossibilityStormFreeCastDescriptor | None:
    """Validate and resolve a player's choice on a Possibility Storm free-cast offer."""
    if not isinstance(offer, PossibilityStormFreeCastOffer):
        raise GameRuleError("Invalid PossibilityStormFreeCastOffer")
    if actor != offer.caster:
        raise GameRuleError("Only the casting player may respond to Possibility Storm")
    if action not in VALID_POSSIBILITY_STORM_ACTIONS:
        raise GameRuleError(f"Invalid Possibility Storm action: {action!r}")
    if action == "decline":
        return None
    return PossibilityStormFreeCastDescriptor(
        source_ref=offer.source.source_ref,
        source_logical_object_id=offer.source.source_logical_object_id,
        caster=offer.caster,
        card_object_id=offer.card_object_id,
        card_ref=offer.card_ref,
        card_logical_object_id=offer.card_logical_object_id,
        origin="exile",
        without_paying_mana_cost=True,
        triggers_possibility_storm=False,
    )


def compile_possibility_storm_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Possibility Storm's hand-cast trigger node under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != POSSIBILITY_STORM_NAME or len(nodes) != 1:
            updated.append(face)
            continue
        trigger_line = " ".join(material_line_for(nodes[0].text).split())
        if trigger_line.casefold() != POSSIBILITY_STORM_TRIGGER_TEXT.casefold():
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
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
                reason=(
                    "Possibility Storm requires hand-cast exile-until-shared-type, "
                    "free cast offer, and randomized bottom-of-library return authority."
                ),
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        node0 = OracleNode(
            node_id=nodes[0].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="spell.cast",
            # Dedicated commit.py StackItem emitter; op is not registered as a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id=POSSIBILITY_STORM_TEMPLATE_ID,
            effects=({"op": POSSIBILITY_STORM_OPERATION, "schema_version": 1},),
            mechanics=(
                "possibility-storm-hand-cast",
                "cr-607-linked-abilities",
                "cr-603-handling-triggered-abilities",
            ),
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
    return tuple(updated)
