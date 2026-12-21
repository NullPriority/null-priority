"""Hand-cast trigger, linked exile prefix, and optional resolving cast."""

from __future__ import annotations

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
from .p2_common import normalize_types
from .rdup_1_common import (
    GatedNodeSpec,
    card_type_line,
    compile_gated_faces,
    iter_active_battlefield_cards,
)

POSSIBILITY_STORM_ORACLE_ID = "8586169f-cb8c-4424-ba64-a7c1cc00680e"
POSSIBILITY_STORM_NAME = "Possibility Storm"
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
    "trigger.event.normalized_public_action", "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event", "casting.permission.one_shot_exile_without_mana",
    "zone.change.destination_replacement",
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

PRODUCER = "shared_type_hand_cast"
RECEIPT = "shared_type_exile_receipt"
TEMPLATE = "possibility-storm-hand-cast-v1"
OPERATION = POSSIBILITY_STORM_OPERATION


def condition():
    return {"field": "from", "op": "eq", "value": "hand"}


def is_closed(program):
    from ..replacement.immutable import FrozenMap

    return ((program.event, program.active_zone) == ("spell.cast", "battlefield")
            and set(DEPENDENCIES).issubset(program.capability_dependencies)
            and program.provenance.get("template_id") == TEMPLATE and len(program.effects) == 1
            and program.target_schema is None and program.cost_schema is None and not program.handlers
            and program.trigger_limit is None and "identity_pinned_exile_cast_choice" in program.coverage
            and FrozenMap(program.event_condition or {}) == FrozenMap(condition())
            and type(program.effects[0].get("schema_version")) is int
            and FrozenMap(program.effects[0]) == FrozenMap({"op": OPERATION, "schema_version": 1}))


def storm_dependencies(program):
    if POSSIBILITY_STORM_CAPABILITY not in program.capability_dependencies:
        return ()
    if not is_closed(program) or program.requires_arbiter and program.trust_level != "provisional":
        raise ValueError("Requires a registered original hand-cast trigger")
    return DEPENDENCIES


def extract_possibility_storm_card_types(type_line: str | Iterable[str]) -> frozenset[str]:
    """Return canonical primary MTG card types (excluding supertypes and subtypes)."""
    return normalize_types(type_line) & PRIMARY_CARD_TYPES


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
    return tuple(
        PossibilityStormSource(
            source_object_id=card.object_id,
            source_ref=card.ref,
            source_logical_object_id=card.logical_object_id,
            controller=card.controller,
        )
        for card in iter_active_battlefield_cards(host, POSSIBILITY_STORM_ORACLE_ID)
    )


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


def original_binding(host, item):
    from .spell_cast_events import SpellCastEvent

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    ctx = item.context
    if (program is None or not is_closed(program) or not host.semantic_program_is_current_trusted(program)
            or item.kind not in ("triggered_ability", "triggered_ability_copy") or item.targets
            or ctx.get("event") != "spell.cast" or ctx.get("from") != "hand"
            or ctx.get("to") != "stack" or ctx.get("controller") != ctx.get("player")):
        raise GameRuleError("The original hand-cast trigger is no longer authorized")
    cast = SpellCastEvent(card_ref=ctx["card"], object_id=ctx["object_id"],
                          logical_object_id=ctx["logical_object_id"], controller=ctx["controller"],
                          origin=ctx["from"], stack_ref=ctx["stack"], types=tuple(ctx["types"]))
    source = host.state.cards[item.source_object_id]
    return PossibilityStormTriggerBinding(
        PossibilityStormSource(source.object_id, source.ref, ctx["source_logical_object_id"], item.controller),
        cast.controller, host._stable_runtime_id("stack", cast.stack_ref), cast.object_id,
        cast.card_ref, cast.logical_object_id, cast.types,
    )


def _receipt(item, candidate, cards):
    return {"stack": item.stack_id, "cast": item.context["stack"], "candidate": candidate.ref,
            "members": [(c.object_id, c.logical_object_id, c.ref) for c in cards]}


def require_storm_choice(host, item, candidate, cards):
    from ..replacement.immutable import FrozenMap

    binding = original_binding(host, item)
    if (not cards or cards[-1] is not candidate
            or not shares_possibility_storm_card_type(binding.spell_types, _exiled_types(host, candidate))
            or FrozenMap(item.context.get(RECEIPT, {})) != FrozenMap(_receipt(item, candidate, cards))
            or any(c.owner != binding.caster or c.zone != "exile" or c.face_down
                   or not card_has_current_exile_link(c, source_incarnation=binding.source.source_logical_object_id,
                                                      ability_pair=POSSIBILITY_STORM_ABILITY_PAIR) for c in cards)):
        raise GameRuleError("The original exiled card or cleanup group changed")
    return binding.caster


def begin_storm(host, item):
    binding = original_binding(host, item)
    if RECEIPT in item.context:
        raise GameRuleError("The hand-cast prefix can resolve only once")
    cards, _, candidate = _exile_prefix(host, binding) if binding.caster in host.active_seats else ([], None, None)
    if candidate and host._one_shot_exile_cast_options(actor=binding.caster, card=candidate,
                                                       maximum_mana_value=None, producer=PRODUCER):
        item.context[RECEIPT] = _receipt(item, candidate, cards)
        host._begin_one_shot_exile_cast_choice(item=item, card=candidate, cleanup_cards=cards,
                                              maximum_mana_value=None, producer=PRODUCER)
        return
    host._finish_one_shot_exile_cast_resolution(item=item, producer=PRODUCER, cleanup_cards=cards,
        candidate_ref=candidate.ref if candidate else None,
        outcome="cast_unavailable" if candidate else "no_candidate")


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
        or card.zone != "stack" or card.ref != binding.spell_ref
        or card.logical_object_id != binding.spell_logical_object_id
    ):
        return None
    return item, card


def _exiled_types(host, card):
    record = host.card_record(card)
    if record and record.faces:
        faces = record.faces if record.layout == "split" else record.faces[:1]
        return frozenset().union(*(extract_possibility_storm_card_types(face.get("type_line", "")) for face in faces))
    return extract_possibility_storm_card_types(card_type_line(host, card))


def _exile_prefix(host, binding):
    from .casting.beam_me_up import dispatch_remove_and_move_stack_item

    cards = []
    original = None
    live = _find_live_stack_spell(host, binding)
    if live:
        _, moved = dispatch_remove_and_move_stack_item(host, live[0], "exile", reason=POSSIBILITY_STORM_NAME)
        if moved and moved.zone == "exile" and moved.is_card_object:
            original = moved
            _record_exile_link(host, binding.source, original)
            cards.append(original)
    # CR 608.2h: even if the original spell is gone, use its recorded types.
    library = host.state.players[binding.caster].zones["library"]
    while library:
        card = host.state.cards[library[-1]]
        if card.owner != binding.caster or not card.is_card_object:
            raise GameRuleError("The library prefix requires the caster's own cards")
        host.move_card(card.object_id, "exile", reason=POSSIBILITY_STORM_NAME, reveal_to=host.seats, semantic_events=True)
        if card.zone == "library":
            break
        if card.zone != "exile" or card.face_down:
            continue
        _record_exile_link(host, binding.source, card)
        cards.append(card)
        if shares_possibility_storm_card_type(binding.spell_types, _exiled_types(host, card)):
            return cards, original, card
    return cards, original, None


def resolve_possibility_storm_trigger(
    host: Any,
    binding: PossibilityStormTriggerBinding,
    *,
    choose_cast: bool = False,
    rng_seed: int | str | None = None,
) -> PossibilityStormResolution:
    """Exercise the same exile prefix and cleanup as the registered choice owner."""
    if not isinstance(binding, PossibilityStormTriggerBinding):
        raise GameRuleError("Resolution requires the original trigger binding")
    exiled_cards, exiled_spell, matched_card = _exile_prefix(host, binding)
    # Step 3: Optional free cast of the matched card (never cast a land).
    cast_descriptor: PossibilityStormFreeCastDescriptor | None = None
    if matched_card is not None and matched_card.zone == "exile":
        matched_types = _exiled_types(host, matched_card)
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

    moved = ZoneTransitionOwner(host).move_exiled_cards_to_library_bottom_random(
        [card.object_id for card in exiled_cards], owner=binding.caster,
        randomization_key=str(rng_seed) if rng_seed is not None else binding.spell_stack_id,
        reason=POSSIBILITY_STORM_NAME,
    )
    returned_refs = tuple(card.ref for card in moved)
    return PossibilityStormResolution(
        caster=binding.caster,
        source_ref=binding.source.source_ref,
        spell_exiled=exiled_spell is not None,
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
    card_types = _exiled_types(host, matched_card)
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
    return compile_gated_faces(
        faces,
        face_name=POSSIBILITY_STORM_NAME,
        expected_node_count=1,
        dependencies=DEPENDENCIES,
        node_specs=(
            GatedNodeSpec(
                index=0,
                match_text=POSSIBILITY_STORM_TRIGGER_TEXT,
                kind="triggered_ability",
                active_zone="battlefield",
                event="spell.cast",
                event_condition=condition(),
                lowerable=True,
                template_id=TEMPLATE,
                effects=({"op": POSSIBILITY_STORM_OPERATION, "schema_version": 1},),
                mechanics=(
                    "possibility-storm-hand-cast", "identity_pinned_exile_cast_choice",
                    "cr-607-linked-abilities",
                    "cr-603-handling-triggered-abilities",
                ),
                blocked_reason=(
                    "Possibility Storm requires hand-cast exile-until-shared-type, "
                    "free cast offer, and randomized bottom-of-library return authority."
                ),
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
