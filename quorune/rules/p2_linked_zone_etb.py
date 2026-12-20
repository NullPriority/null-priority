"""Shared P2 mechanic family ``p2-fly-etb``: ETB/LTB linked zone-change flyers.

Covers the five candidate287 cards sharing linked exile-until-leave and ETB/LTB
zone-change patterns while reusing existing canonical engine owners:

- ``Angel of Serenity`` (#195): optional up-to-3 mixed battlefield/graveyard
  exile linked to LTB return to owners' hands (CR 607.2a, 603.5, 400.7).
- ``Day of the Dragons``: linked exile of all controlled creatures creating
  that many 5/5 red Dragon tokens with flying; LTB sacrifices all controlled
  Dragons then returns surviving linked nontoken cards under your control.
- ``Demanding Dragon``: target opponent punisher (5 damage with LKI source
  preservation unless that opponent sacrifices a creature of their choice).
- ``Malfegor``: mandatory whole-hand discard followed by APNAP opponent choice
  and simultaneous sacrifice of one creature per discarded card.
- ``Opportunistic Dragon``: target opponent Human or artifact lock for as long
  as this creature remains on the battlefield (control + remove all abilities +
  can't attack or block), independent of source controller or abilities and
  independent of later control changes on the kidnapped permanent.

Locked-file wiring notes (not edited by this module):
- ``quorune/oracle_ir.py`` / ``quorune/rules/capability-registry.json`` /
  ``quorune/rules/capability-evidence.json`` / ``quorune/engine.py`` /
  ``quorune/rules/casting/commit.py`` remain untouched.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import active_resolution_effects, commit_continuous_effect
from ..control_effects import (
    characteristic_source_duration_is_current,
    source_continuity_snapshot,
)
from ..damage import DamageBatchResult, DamageSourceSnapshot, damage_proposal, resolve_damage_batch
from ..declaration_rule_effects import ATTACK_BLOCK_PROHIBITION
from ..discard_effect_origin import DiscardEffectOrigin
from ..errors import GameRuleError
from ..linked_ability_exile_state import (
    linked_exile_snapshot,
    record_linked_ability_exile,
    return_linked_ability_exile,
)
from ..linked_exile_return_model import ExiledObjectIdentity, validate_linked_ability_binding
from ..object_predicate import ObjectQuerySpec
from ..source_continuity import SourceContinuitySnapshot
from ..token_creation import create_tokens
from ..zone_transitions import ZoneTransitionOwner
from ..zone_trigger_events import ZoneTransitionKind


FAMILY_ID = "p2-fly-etb"
SCHEMA_VERSION = 1

# Valid 24-hex CR 607 linked-ability binding identifiers.
ANGEL_OF_SERENITY_PAIR = "ability-exile:a05e7e170000000000000195"
DAY_OF_THE_DRAGONS_PAIR = "ability-exile:d0d0d4a60000000000000001"
validate_linked_ability_binding(ANGEL_OF_SERENITY_PAIR)
validate_linked_ability_binding(DAY_OF_THE_DRAGONS_PAIR)

DEMANDING_DRAGON_DAMAGE = 5

OPPORTUNISTIC_DRAGON_LOCK_ANNOTATION = "p2_opportunistic_dragon_locks"

CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN = "zone.linked_exile_return.mixed_other_creatures_to_owner_hand"
CAPABILITY_DAY_CREATURE_DRAGON_SWAP = "zone.linked_exile_return.controlled_creatures_for_tokens_under_control"
CAPABILITY_DEMANDING_PUNISHER_DAMAGE = "damage.opponent_punisher.sacrifice_creature_or_fixed_damage"
CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC = "choice.apnap.hand_discard_count_creature_sacrifice"
CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK = "continuous.source_presence.control_ability_loss_attack_block_lock"

DAY_DRAGON_TOKEN_SPEC: dict[str, Any] = {
    "name": "Dragon",
    "characteristics": {
        "type_line": "Token Creature — Dragon",
        "colors": ["R"],
        "power": "5",
        "toughness": "5",
        "keywords": ["flying"],
    },
}

P2_FLY_ETB_SPEC_TABLE: dict[str, dict[str, Any]] = {
    "Angel of Serenity": {
        "family": FAMILY_ID,
        "issue_ref": "#195",
        "oracle_summary": (
            "Flying; ETB may exile up to 3 other target creatures from battlefield "
            "and/or creature cards from graveyards; LTB return exiled cards to owners' hands."
        ),
        "capability_id": CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN,
        "binding_id": ANGEL_OF_SERENITY_PAIR,
        "reused_owners": (
            "quorune.linked_ability_exile_state.record_linked_ability_exile",
            "quorune.linked_ability_exile_state.return_linked_ability_exile",
            "quorune.zone_transitions.ZoneTransitionOwner.move_cards_simultaneously",
        ),
        "official_rules": ("115.1", "400.7", "603.5", "607.2a", "608.2b"),
    },
    "Day of the Dragons": {
        "family": FAMILY_ID,
        "oracle_summary": (
            "ETB exile all creatures you control, then create that many 5/5 red Dragon "
            "tokens with flying; LTB sacrifice all Dragons you control, then return exiled "
            "cards to the battlefield under your control."
        ),
        "capability_id": CAPABILITY_DAY_CREATURE_DRAGON_SWAP,
        "binding_id": DAY_OF_THE_DRAGONS_PAIR,
        "reused_owners": (
            "quorune.linked_ability_exile_state.record_linked_ability_exile",
            "quorune.linked_ability_exile_state.linked_exile_snapshot",
            "quorune.token_creation.create_tokens",
            "quorune.zone_transitions.ZoneTransitionOwner.move_cards_simultaneously",
        ),
        "official_rules": ("111.6", "111.7", "400.7", "607.2a", "701.17a"),
    },
    "Demanding Dragon": {
        "family": FAMILY_ID,
        "oracle_summary": (
            "Flying; ETB deals 5 damage to target opponent unless that player sacrifices "
            "a creature of their choice."
        ),
        "capability_id": CAPABILITY_DEMANDING_PUNISHER_DAMAGE,
        "reused_owners": (
            "quorune.damage.damage_proposal",
            "quorune.damage.resolve_damage_batch",
            "quorune.zone_transitions.ZoneTransitionOwner.move_cards_simultaneously",
        ),
        "official_rules": ("115.1", "118.12", "120.2b", "608.2b", "608.2d", "608.2h"),
    },
    "Malfegor": {
        "family": FAMILY_ID,
        "oracle_summary": (
            "Flying; ETB discard your hand. Each opponent sacrifices a creature of their "
            "choice for each card discarded this way (simultaneously after APNAP choices)."
        ),
        "capability_id": CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC,
        "reused_owners": (
            "quorune.discard_effect_origin.DiscardEffectOrigin",
            "quorune.zone_transitions.ZoneTransitionOwner.move_cards_simultaneously",
        ),
        "official_rules": ("101.4", "608.2d", "701.8a", "701.17a"),
    },
    "Opportunistic Dragon": {
        "family": FAMILY_ID,
        "oracle_summary": (
            "Flying; ETB choose target Human or artifact an opponent controls. For as long "
            "as this creature remains on the battlefield, gain control of it, it loses all "
            "abilities, and it can't attack or block."
        ),
        "capability_id": CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK,
        "reused_owners": (
            "quorune.continuous_effect_model.ContinuousEffect",
            "quorune.continuous_effect_state.commit_continuous_effect",
            "quorune.control_effects.source_continuity_snapshot",
            "quorune.control_effects.characteristic_source_duration_is_current",
            "quorune.declaration_rule_effects.ATTACK_BLOCK_PROHIBITION",
        ),
        "official_rules": ("115.1", "508.1c", "509.1b", "611.2b", "613.1b", "613.1f"),
    },
}


# ---------------------------------------------------------------------------
# Shared internal helpers
# ---------------------------------------------------------------------------


def _require_seat(host: Any, seat: str, *, active: bool = False) -> None:
    if type(seat) is not str or not seat or seat not in host.state.players:
        raise GameRuleError(f"Unknown seat: {seat!r}")
    if active and seat not in host.apnap_order():
        raise GameRuleError(f"Seat {seat!r} is no longer active in the game")


def _card_types_and_subtypes(host: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    if hasattr(host, "_effective_type_parts"):
        types, subtypes, _supertypes = host._effective_type_parts(card)
        return frozenset(t.casefold() for t in types), frozenset(s.casefold() for s in subtypes)
    data = host._effective_card_data(card)
    types, subtypes, _supertypes = type_parts(data.get("type_line", ""))
    return frozenset(t.casefold() for t in types), frozenset(s.casefold() for s in subtypes)


def _effective_controller(host: Any, card: Any) -> str:
    """Project current Layer 2 resolution control effects over base controller."""
    controller = card.controller
    for effect in sorted(
        active_resolution_effects(host.state, card),
        key=lambda e: (e.layer.value, e.timestamp),
    ):
        if effect.layer is Layer.CONTROL:
            for op in effect.operations:
                if op.op == "set_controller" and type(op.value) is str and op.value:
                    controller = op.value
    return controller


def _is_active_battlefield_creature(host: Any, card: Any, *, controller: str | None = None) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    if controller is not None and _effective_controller(host, card) != controller:
        return False
    types, _ = _card_types_and_subtypes(host, card)
    return "creature" in types


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        raise GameRuleError("Object reference must be a non-empty string")
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _current_source_card(host: Any, source: ContinuousObjectIdentity) -> Any | None:
    card = host.state.cards.get(source.object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != source.logical_object_id
    ):
        return None
    return card


def _record_actual_exile_links(
    host: Any,
    *,
    source: ContinuousObjectIdentity,
    ability_pair: str,
    moved_cards: Sequence[Any],
) -> tuple[ExiledObjectIdentity, ...]:
    """Link only actual nontoken, non-spell-copy objects currently in exile."""
    identities = tuple(
        ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
        for card in moved_cards
        if card.zone == "exile" and not card.is_token and not card.is_spell_copy
    )
    if not identities:
        return ()
    return record_linked_ability_exile(
        host,
        source=source,
        ability_pair=ability_pair,
        objects=identities,
    )


def _apnap_opponents(host: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents in APNAP turn order starting with active player."""
    _require_seat(host, controller)
    return tuple(seat for seat in host.apnap_order() if seat != controller)


def _private_choice_packet(
    *,
    kind: str,
    card_name: str,
    recipient: str,
    controller: str,
    options: Sequence[str],
    count: int,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    packet: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "family": FAMILY_ID,
        "kind": kind,
        "card_name": card_name,
        "visible_to": (recipient,),
        "controller": controller,
        "recipient": recipient,
        "required_count": count,
        "legal_refs": tuple(options),
    }
    if extra:
        packet.update(extra)
    return packet


# ---------------------------------------------------------------------------
# 1. Angel of Serenity (#195)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AngelSerenityTargetBinding:
    """Sealed announcement-time target identity (CR 400.7 incarnation tracking)."""

    object_id: str
    ref: str
    logical_object_id: str
    announced_zone: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.object_id, self.ref, self.logical_object_id)):
            raise ValueError("AngelSerenityTargetBinding requires non-empty object identities")
        if self.announced_zone not in ("battlefield", "graveyard"):
            raise ValueError("Angel of Serenity targets must be on the battlefield or in a graveyard")


@dataclass(frozen=True, slots=True)
class AngelSerenityEtbResult:
    source: ContinuousObjectIdentity
    exiled_chosen: bool
    exiled_refs: tuple[str, ...]
    linked_identities: tuple[ExiledObjectIdentity, ...]
    illegal_target_refs: tuple[str, ...]


def angel_of_serenity_target_schema() -> dict[str, Any]:
    return {
        "zones": ["battlefield", "graveyard"],
        "categories": ["permanent", "card"],
        "types_any": ["creature"],
        "up_to": 3,
        "source_exclusion": True,
        "optional_action": True,
        "binding_id": ANGEL_OF_SERENITY_PAIR,
    }


def _is_legal_angel_target(
    host: Any,
    source: ContinuousObjectIdentity,
    card: Any,
    *,
    required_zone: str | None = None,
) -> bool:
    if card is None:
        return False
    zone = card.zone
    if zone not in ("battlefield", "graveyard"):
        return False
    if required_zone is not None and zone != required_zone:
        return False
    if zone == "battlefield":
        if card.phased_out:
            return False
        if card.object_id == source.object_id and card.logical_object_id == source.logical_object_id:
            return False
    types, _ = _card_types_and_subtypes(host, card)
    return "creature" in types


def announce_angel_of_serenity_targets(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    target_refs: Sequence[str],
    actor: str,
) -> tuple[AngelSerenityTargetBinding, ...]:
    """Validate and seal up to 3 distinct other creatures / graveyard creature cards."""
    _require_seat(host, actor, active=True)
    if not isinstance(target_refs, Sequence) or isinstance(target_refs, (str, bytes)):
        raise GameRuleError("Angel of Serenity targets must be a sequence of refs")
    if len(target_refs) > 3:
        raise GameRuleError("Angel of Serenity may target at most three objects")
    if len(set(target_refs)) != len(target_refs):
        raise GameRuleError("Angel of Serenity cannot target the same object twice")
    bindings: list[AngelSerenityTargetBinding] = []
    for ref in target_refs:
        card = _find_card_by_ref(host, ref)
        if not _is_legal_angel_target(host, source_identity, card):
            raise GameRuleError(f"Illegal Angel of Serenity target: {ref!r}")
        bindings.append(
            AngelSerenityTargetBinding(
                object_id=card.object_id,
                ref=card.ref,
                logical_object_id=card.logical_object_id,
                announced_zone=card.zone,
            )
        )
    return tuple(bindings)


def resolve_angel_of_serenity_etb(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    controller: str,
    target_bindings: Sequence[AngelSerenityTargetBinding],
    exile_choice: bool = True,
    reason: str = "Angel of Serenity ETB exile",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> AngelSerenityEtbResult:
    """Resolve Angel of Serenity's optional ETB exile trigger.

    Per 2012-10-01 ruling: if Angel left the battlefield before this resolves,
    its LTB already fired and did nothing; this still exiles the legal targets
    indefinitely. Per 2013-01-24 ruling: a battlefield target that died before
    resolution has a new graveyard incarnation and is illegal (not exiled).
    """
    _require_seat(host, controller)
    if len(target_bindings) > 3:
        raise GameRuleError("Angel of Serenity accepts at most three target bindings")
    if len({b.object_id for b in target_bindings}) != len(target_bindings):
        raise GameRuleError("Duplicate Angel of Serenity target binding")

    legal_cards: list[Any] = []
    illegal_refs: list[str] = []
    for binding in target_bindings:
        if not isinstance(binding, AngelSerenityTargetBinding):
            raise GameRuleError("Angel of Serenity requires AngelSerenityTargetBinding entries")
        card = host.state.cards.get(binding.object_id)
        same_incarnation = (
            card is not None
            and card.ref == binding.ref
            and card.logical_object_id == binding.logical_object_id
            and card.zone == binding.announced_zone
        )
        if same_incarnation and _is_legal_angel_target(
            host, source_identity, card, required_zone=binding.announced_zone
        ):
            legal_cards.append(card)
        else:
            illegal_refs.append(binding.ref)

    if not exile_choice or not legal_cards:
        return AngelSerenityEtbResult(
            source=source_identity,
            exiled_chosen=bool(exile_choice),
            exiled_refs=(),
            linked_identities=(),
            illegal_target_refs=tuple(illegal_refs),
        )

    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "exile") for card in legal_cards),
        reason=reason,
        replacement_selections=replacement_selections,
        exiling_controllers={card.object_id: controller for card in legal_cards},
    )
    linked = _record_actual_exile_links(
        host,
        source=source_identity,
        ability_pair=ANGEL_OF_SERENITY_PAIR,
        moved_cards=moved,
    )
    exiled_refs = tuple(card.ref for card in moved if card.zone == "exile")
    return AngelSerenityEtbResult(
        source=source_identity,
        exiled_chosen=True,
        exiled_refs=exiled_refs,
        linked_identities=linked,
        illegal_target_refs=tuple(illegal_refs),
    )


def resolve_angel_of_serenity_ltb(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    controller: str,
    reason: str = "Angel of Serenity LTB return to owners' hands",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> tuple[str, ...]:
    """Return surviving linked exile incarnations to their owners' hands."""
    _require_seat(host, controller)
    returned = return_linked_ability_exile(
        host,
        source=source_identity,
        ability_pair=ANGEL_OF_SERENITY_PAIR,
        actor=controller,
        reason=reason,
        replacement_selections=replacement_selections,
        owner_order=host.apnap_order(),
        to_hand=True,
    )
    return tuple(returned)


# ---------------------------------------------------------------------------
# 2. Day of the Dragons
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DayOfTheDragonsEtbResult:
    source: ContinuousObjectIdentity
    exiled_count: int
    exiled_refs: tuple[str, ...]
    linked_identities: tuple[ExiledObjectIdentity, ...]
    created_dragon_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DayOfTheDragonsLtbResult:
    source: ContinuousObjectIdentity
    sacrificed_dragon_refs: tuple[str, ...]
    returned_refs: tuple[str, ...]


def resolve_day_of_the_dragons_etb(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    controller: str,
    reason: str = "Day of the Dragons ETB",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> DayOfTheDragonsEtbResult:
    """Exile all creatures controller controls; create that many 5/5 red Dragons with flying.

    Tokens exiled this way count toward the Dragon token quantity (2017-11-17 ruling)
    and are automatically excluded from linked return identities.
    """
    _require_seat(host, controller, active=True)
    creatures = tuple(
        card for card in host.state.cards.values()
        if _is_active_battlefield_creature(host, card, controller=controller)
    )
    if not creatures:
        return DayOfTheDragonsEtbResult(
            source=source_identity,
            exiled_count=0,
            exiled_refs=(),
            linked_identities=(),
            created_dragon_refs=(),
        )
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "exile") for card in creatures),
        reason=reason,
        replacement_selections=replacement_selections,
        exiling_controllers={card.object_id: controller for card in creatures},
    )
    actually_exiled = tuple(card for card in moved if card.zone == "exile")
    linked = _record_actual_exile_links(
        host,
        source=source_identity,
        ability_pair=DAY_OF_THE_DRAGONS_PAIR,
        moved_cards=moved,
    )
    created: tuple[str, ...] = ()
    if actually_exiled:
        created = tuple(
            create_tokens(
                host,
                controller,
                name=DAY_DRAGON_TOKEN_SPEC["name"],
                quantity=len(actually_exiled),
                characteristics=DAY_DRAGON_TOKEN_SPEC["characteristics"],
                reason=f"{reason} tokens",
            )
        )
    return DayOfTheDragonsEtbResult(
        source=source_identity,
        exiled_count=len(actually_exiled),
        exiled_refs=tuple(card.ref for card in actually_exiled),
        linked_identities=linked,
        created_dragon_refs=created,
    )


def resolve_day_of_the_dragons_ltb(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    controller: str,
    reason: str = "Day of the Dragons LTB",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> DayOfTheDragonsLtbResult:
    """Sacrifice all Dragons controller controls, then return linked exiled cards under controller's control."""
    _require_seat(host, controller)
    zone_owner = ZoneTransitionOwner(host)

    dragons = tuple(
        card for card in host.state.cards.values()
        if card.zone == "battlefield"
        and not card.phased_out
        and _effective_controller(host, card) == controller
        and "dragon" in _card_types_and_subtypes(host, card)[1]
    )
    sacrificed_refs: tuple[str, ...] = ()
    if dragons:
        sacrificed = zone_owner.move_cards_simultaneously(
            tuple((card.object_id, "graveyard") for card in dragons),
            reason=f"{reason} sacrifice Dragons",
            transition_kinds={card.object_id: ZoneTransitionKind.SACRIFICE for card in dragons},
            replacement_selections=replacement_selections,
        )
        sacrificed_refs = tuple(card.ref for card in sacrificed)

    if controller not in host.apnap_order():
        return DayOfTheDragonsLtbResult(
            source=source_identity,
            sacrificed_dragon_refs=sacrificed_refs,
            returned_refs=(),
        )

    snapshot = linked_exile_snapshot(
        host,
        source=source_identity,
        ability_pair=DAY_OF_THE_DRAGONS_PAIR,
    )
    active_seats = set(host.apnap_order())
    to_return = tuple(
        host.state.cards[identity.object_id]
        for identity in snapshot.objects
        if host.state.cards[identity.object_id].owner in active_seats
    )
    if not to_return:
        return DayOfTheDragonsLtbResult(
            source=source_identity,
            sacrificed_dragon_refs=sacrificed_refs,
            returned_refs=(),
        )
    returned = zone_owner.move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in to_return),
        reason=f"{reason} return exiled creatures",
        destination_controllers={card.object_id: controller for card in to_return},
        putting_players={card.object_id: controller for card in to_return},
        replacement_selections=replacement_selections,
    )
    return DayOfTheDragonsLtbResult(
        source=source_identity,
        sacrificed_dragon_refs=sacrificed_refs,
        returned_refs=tuple(card.ref for card in returned if card.zone == "battlefield"),
    )


# ---------------------------------------------------------------------------
# 3. Demanding Dragon
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DemandingDragonEtbResult:
    target_opponent: str
    sacrificed_ref: str | None
    damage_dealt: int
    damage_result: DamageBatchResult | None


def demanding_dragon_target_schema() -> dict[str, Any]:
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


def _controlled_creatures(host: Any, seat: str) -> tuple[Any, ...]:
    return tuple(
        card for card in host.state.cards.values()
        if _is_active_battlefield_creature(host, card, controller=seat)
    )


def build_demanding_dragon_choice_packet(
    host: Any,
    *,
    controller: str,
    target_opponent: str,
) -> dict[str, Any]:
    """Build privacy-scoped sacrifice choice packet visible only to the target opponent."""
    _require_seat(host, controller)
    _require_seat(host, target_opponent, active=True)
    if target_opponent == controller:
        raise GameRuleError("Demanding Dragon must target an opponent")
    legal = tuple(card.ref for card in _controlled_creatures(host, target_opponent))
    return _private_choice_packet(
        kind="punisher_sacrifice_or_damage",
        card_name="Demanding Dragon",
        recipient=target_opponent,
        controller=controller,
        options=legal,
        count=1 if legal else 0,
        extra={"damage_if_declined": DEMANDING_DRAGON_DAMAGE},
    )


def resolve_demanding_dragon_etb(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    controller: str,
    target_opponent: str,
    sacrifice_ref: str | None = None,
    source_lki: DamageSourceSnapshot | None = None,
    reason: str = "Demanding Dragon ETB",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> DemandingDragonEtbResult:
    """Resolve Demanding Dragon's ETB punisher trigger.

    If ``sacrifice_ref`` is provided, it must be a creature currently controlled by
    ``target_opponent``; sacrificing it prevents the 5 damage. Otherwise, deals 5
    damage from Demanding Dragon (preserving ``source_lki`` if it left play).
    """
    _require_seat(host, controller)
    if target_opponent == controller or target_opponent not in host.apnap_order():
        return DemandingDragonEtbResult(
            target_opponent=target_opponent,
            sacrificed_ref=None,
            damage_dealt=0,
            damage_result=None,
        )

    if sacrifice_ref is not None:
        card = _find_card_by_ref(host, sacrifice_ref)
        if not _is_active_battlefield_creature(host, card, controller=target_opponent):
            raise GameRuleError(
                f"Demanding Dragon sacrifice choice {sacrifice_ref!r} must be a creature controlled by {target_opponent}"
            )
        moved = ZoneTransitionOwner(host).move_cards_simultaneously(
            ((card.object_id, "graveyard"),),
            reason=f"{reason} sacrifice",
            transition_kinds={card.object_id: ZoneTransitionKind.SACRIFICE},
            replacement_selections=replacement_selections,
        )
        return DemandingDragonEtbResult(
            target_opponent=target_opponent,
            sacrificed_ref=moved[0].ref if moved else card.ref,
            damage_dealt=0,
            damage_result=None,
        )

    source_card = _current_source_card(host, source_identity)
    source_ref = source_card.ref if source_card is not None else None
    if source_ref is None and source_lki is None:
        # Preserve LKI from the physical card object if still registered.
        stored = host.state.cards.get(source_identity.object_id)
        if stored is not None:
            data = host._effective_card_data(stored)
            colors = tuple(data.get("colors", ()))
            types, subtypes = _card_types_and_subtypes(host, stored)
            source_lki = DamageSourceSnapshot(
                ref=stored.ref,
                object_id=stored.object_id,
                logical_object_id=source_identity.logical_object_id,
                controller=controller,
                owner=stored.owner,
                zone="battlefield",
                oracle_id=stored.oracle_id,
                types=tuple(sorted(types)),
                subtypes=tuple(sorted(subtypes)),
                colors=colors,
                keywords=tuple(data.get("keywords", ())),
                name=data.get("name", "Demanding Dragon"),
            )
    proposal = damage_proposal(
        host,
        proposal_id=host._next_ref("DMG") if hasattr(host, "_next_ref") else "DMG-DEMANDING-1",
        actor=controller,
        source_ref=source_ref,
        target=target_opponent,
        amount=DEMANDING_DRAGON_DAMAGE,
        combat=False,
        reason=reason,
        source_override=source_lki if source_ref is None else None,
    )
    batch = resolve_damage_batch(host, (proposal,), replacement_selections=replacement_selections)
    dealt = sum(event.dealt_amount for event in batch.events if event.target == target_opponent)
    return DemandingDragonEtbResult(
        target_opponent=target_opponent,
        sacrificed_ref=None,
        damage_dealt=dealt,
        damage_result=batch,
    )


# ---------------------------------------------------------------------------
# 4. Malfegor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MalfegorEtbResult:
    discarded_count: int
    discarded_refs: tuple[str, ...]
    opponent_order: tuple[str, ...]
    sacrificed_by_opponent: dict[str, tuple[str, ...]]


def malfegor_apnap_opponents(host: Any, controller: str) -> tuple[str, ...]:
    """Return opponents in turn order starting with the active player (2017-11-17 ruling)."""
    return _apnap_opponents(host, controller)


def build_malfegor_choice_packets(
    host: Any,
    *,
    controller: str,
    discarded_count: int,
) -> tuple[dict[str, Any], ...]:
    """Build per-opponent APNAP sacrifice choice packets."""
    if type(discarded_count) is not int or discarded_count < 0:
        raise GameRuleError("Malfegor discarded_count must be a non-negative integer")
    packets: list[dict[str, Any]] = []
    for opponent in malfegor_apnap_opponents(host, controller):
        legal = tuple(card.ref for card in _controlled_creatures(host, opponent))
        required = min(discarded_count, len(legal))
        packets.append(
            _private_choice_packet(
                kind="malfegor_opponent_sacrifice",
                card_name="Malfegor",
                recipient=opponent,
                controller=controller,
                options=legal,
                count=required,
                extra={"discarded_count": discarded_count},
            )
        )
    return tuple(packets)


def resolve_malfegor_etb(
    host: Any,
    *,
    controller: str,
    opponent_sacrifice_choices: Mapping[str, Sequence[str]],
    reason: str = "Malfegor ETB",
    discard_effect_origin: DiscardEffectOrigin | None = None,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> MalfegorEtbResult:
    """Discard controller's entire hand, then APNAP-choose and simultaneously sacrifice creatures.

    Mandatory even when opponents control no creatures or fewer creatures than discarded cards.
    """
    _require_seat(host, controller)
    zone_owner = ZoneTransitionOwner(host)

    hand_cards = tuple(
        card for card in host.state.cards.values()
        if card.zone == "hand" and card.owner == controller
    )
    discarded_refs: tuple[str, ...] = ()
    if hand_cards:
        moved_discard = zone_owner.move_cards_simultaneously(
            tuple((card.object_id, "graveyard") for card in hand_cards),
            reason=f"{reason} discard hand",
            transition_kinds={card.object_id: ZoneTransitionKind.DISCARD for card in hand_cards},
            discard_effect_origin=discard_effect_origin,
            replacement_selections=replacement_selections,
        )
        discarded_refs = tuple(card.ref for card in moved_discard)

    discarded_count = len(discarded_refs)
    opponents = malfegor_apnap_opponents(host, controller)
    if discarded_count == 0 or not opponents:
        return MalfegorEtbResult(
            discarded_count=discarded_count,
            discarded_refs=discarded_refs,
            opponent_order=opponents,
            sacrificed_by_opponent={opp: () for opp in opponents},
        )

    to_sacrifice: list[tuple[str, Any]] = []
    for opponent in opponents:
        controlled = _controlled_creatures(host, opponent)
        required = min(discarded_count, len(controlled))
        chosen_refs = opponent_sacrifice_choices.get(opponent, ())
        if isinstance(chosen_refs, (str, bytes)) or not isinstance(chosen_refs, Sequence):
            raise GameRuleError(f"Malfegor choices for {opponent} must be a sequence of refs")
        if len(chosen_refs) != required:
            raise GameRuleError(
                f"Malfegor requires {opponent} to choose exactly {required} creature(s), got {len(chosen_refs)}"
            )
        if len(set(chosen_refs)) != len(chosen_refs):
            raise GameRuleError(f"Malfegor sacrifice choices for {opponent} must be distinct")
        controlled_by_ref = {card.ref: card for card in controlled}
        for ref in chosen_refs:
            card = controlled_by_ref.get(ref)
            if card is None:
                raise GameRuleError(
                    f"Malfegor sacrifice choice {ref!r} is not a creature controlled by {opponent}"
                )
            to_sacrifice.append((opponent, card))

    if not to_sacrifice:
        return MalfegorEtbResult(
            discarded_count=discarded_count,
            discarded_refs=discarded_refs,
            opponent_order=opponents,
            sacrificed_by_opponent={opp: () for opp in opponents},
        )

    owner_by_oid = {card.object_id: opp for opp, card in to_sacrifice}
    sacrificed = zone_owner.move_cards_simultaneously(
        tuple((card.object_id, "graveyard") for _, card in to_sacrifice),
        reason=f"{reason} simultaneous sacrifice",
        transition_kinds={card.object_id: ZoneTransitionKind.SACRIFICE for _, card in to_sacrifice},
        replacement_selections=replacement_selections,
    )
    by_opp: dict[str, list[str]] = {opp: [] for opp in opponents}
    for card in sacrificed:
        opp = owner_by_oid.get(card.object_id)
        if opp is not None:
            by_opp[opp].append(card.ref)
    return MalfegorEtbResult(
        discarded_count=discarded_count,
        discarded_refs=discarded_refs,
        opponent_order=opponents,
        sacrificed_by_opponent={opp: tuple(refs) for opp, refs in by_opp.items()},
    )


# ---------------------------------------------------------------------------
# 5. Opportunistic Dragon
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OpportunisticDragonLock:
    """Sealed lock bound solely to Dragon remaining on the battlefield (UNTIL_SOURCE_LEAVES)."""

    source: ContinuousObjectIdentity
    source_history: SourceContinuitySnapshot
    target: ContinuousObjectIdentity
    controller: str
    control_effect_id: str
    ability_effect_id: str
    restriction_template_id: str = ATTACK_BLOCK_PROHIBITION.template_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "source": self.source.to_dict(),
            "source_history": self.source_history.to_dict(),
            "target": self.target.to_dict(),
            "controller": self.controller,
            "control_effect_id": self.control_effect_id,
            "ability_effect_id": self.ability_effect_id,
            "restriction_template_id": self.restriction_template_id,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "OpportunisticDragonLock":
        expected = {
            "schema_version",
            "source",
            "source_history",
            "target",
            "controller",
            "control_effect_id",
            "ability_effect_id",
            "restriction_template_id",
        }
        if not isinstance(raw, Mapping) or set(raw) != expected or raw["schema_version"] != SCHEMA_VERSION:
            raise GameRuleError("OpportunisticDragonLock has a malformed schema")
        return cls(
            source=ContinuousObjectIdentity.from_dict(raw["source"]),
            source_history=SourceContinuitySnapshot.from_dict(raw["source_history"]),
            target=ContinuousObjectIdentity.from_dict(raw["target"]),
            controller=raw["controller"],
            control_effect_id=raw["control_effect_id"],
            ability_effect_id=raw["ability_effect_id"],
            restriction_template_id=raw["restriction_template_id"],
        )


def opportunistic_dragon_target_schema() -> dict[str, Any]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "controller_relation": "opponent",
        "types_or_subtypes_any": {"types": ["artifact"], "subtypes": ["human"]},
        "count": 1,
    }


def is_legal_opportunistic_target(host: Any, card: Any, *, controller: str) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    current_controller = _effective_controller(host, card)
    if current_controller == controller or current_controller not in host.apnap_order():
        return False
    types, subtypes = _card_types_and_subtypes(host, card)
    return "artifact" in types or "human" in subtypes


def is_opportunistic_lock_active(host: Any, lock: OpportunisticDragonLock) -> bool:
    """True iff Opportunistic Dragon remains on the battlefield (same incarnation/phase continuity).

    Per 2019-10-04 rulings: does NOT expire when Dragon changes controller, loses
    all abilities, or when another player gains control of the kidnapped permanent.
    """
    target_card = host.state.cards.get(lock.target.object_id)
    if (
        target_card is None
        or target_card.zone != "battlefield"
        or target_card.logical_object_id != lock.target.logical_object_id
    ):
        return False
    return characteristic_source_duration_is_current(
        host.state,
        lock.source,
        lock.source_history,
        ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
    )


def resolve_opportunistic_dragon_etb(
    host: Any,
    *,
    source_identity: ContinuousObjectIdentity,
    controller: str,
    target_ref: str,
    reason: str = "Opportunistic Dragon ETB",
) -> OpportunisticDragonLock | None:
    """Resolve Opportunistic Dragon's ETB trigger using UNTIL_SOURCE_LEAVES continuous effects.

    Per 2019-10-04 ruling: if Opportunistic Dragon left the battlefield before
    this ability resolves, do nothing at all.
    """
    _require_seat(host, controller, active=True)
    source_card = _current_source_card(host, source_identity)
    if source_card is None:
        return None
    target_card = _find_card_by_ref(host, target_ref)
    if not is_legal_opportunistic_target(host, target_card, controller=controller):
        return None

    history = source_continuity_snapshot(source_card)
    target_identity = ContinuousObjectIdentity(target_card.object_id, target_card.logical_object_id)
    applies = ObjectQuerySpec(zones=("battlefield",))

    control_effect = ContinuousEffect(
        effect_id=host._next_ref("CE"),
        source_id=source_identity.object_id,
        layer=Layer.CONTROL,
        sublayer="2",
        timestamp=host._next_zone_timestamp(),
        operations=(ContinuousOperation(op="set_controller", value=controller),),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
        applies=applies,
        locked_objects=(target_identity,),
        duration_source=source_identity,
        duration_history=history,
    )
    ability_effect = ContinuousEffect(
        effect_id=host._next_ref("CE"),
        source_id=source_identity.object_id,
        layer=Layer.ABILITY,
        sublayer="6",
        timestamp=host._next_zone_timestamp(),
        operations=(ContinuousOperation(op="remove_all_abilities", value=None),),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
        applies=applies,
        locked_objects=(target_identity,),
        duration_source=source_identity,
        duration_history=history,
    )
    committed_control = commit_continuous_effect(host.state, control_effect)
    committed_ability = commit_continuous_effect(host.state, ability_effect)

    lock = OpportunisticDragonLock(
        source=source_identity,
        source_history=history,
        target=target_identity,
        controller=controller,
        control_effect_id=committed_control.effect_id,
        ability_effect_id=committed_ability.effect_id,
    )
    existing = list(target_card.annotations.get(OPPORTUNISTIC_DRAGON_LOCK_ANNOTATION, []))
    existing.append(lock.to_dict())
    target_card.annotations[OPPORTUNISTIC_DRAGON_LOCK_ANNOTATION] = existing
    return lock


def active_opportunistic_locks(host: Any, card: Any) -> tuple[OpportunisticDragonLock, ...]:
    """Return currently active Opportunistic Dragon locks on ``card``."""
    raw = card.annotations.get(OPPORTUNISTIC_DRAGON_LOCK_ANNOTATION, ())
    if not raw:
        return ()
    if not isinstance(raw, list):
        raise GameRuleError("Opportunistic Dragon lock annotation must be a list")
    active: list[OpportunisticDragonLock] = []
    for entry in raw:
        lock = OpportunisticDragonLock.from_dict(entry)
        if is_opportunistic_lock_active(host, lock):
            active.append(lock)
    return tuple(active)


def opportunistic_blocks_attack_or_block(host: Any, card: Any) -> bool:
    """True if any active Opportunistic Dragon lock forbids ``card`` from attacking or blocking."""
    return bool(active_opportunistic_locks(host, card))
