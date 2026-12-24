from __future__ import annotations

"""Close the native state-based action checkpoints for a nonlethal loop."""

from copy import copy
from dataclasses import dataclass, replace
from typing import Any, TYPE_CHECKING

from .ability_fragments import (
    GrantedTriggeredAbilitySpec, ProtectionSpec, StaticComponentSpec, canonical_ability_fragments,
)
from .characteristic_fragments import (
    CharacteristicQuantityReduction, CharacteristicQuantityScope,
    QueryCharacteristicModifierSpec,
)
from .characteristic_read_frames import characteristic_read_frame
from .declaration_fragments import DeclarationRestrictionTemplate
from .enchant_spec import LinkedGraveyardCreatureEnchantSpec, TypedEnchantSpec
from .engine import CommanderEngine
from .granted_activation_model import GrantedActivatedAbilitySpec
from .loop_zone_closure import _graveyard_view
from .object_predicate import ObjectQuerySpec
from .permissions import CapabilityManager
from .record import authoritative_state_hash
from .trigger_participation import TriggerMultiplierSpec


if TYPE_CHECKING:
    from .loop_resource_plan import NativeLoopResourcePlan


@dataclass(frozen=True, slots=True)
class LoopStateBasedCertificate:
    checked_checkpoints: int


_FIXED_FRAGMENTS = (
    GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec, StaticComponentSpec,
    LinkedGraveyardCreatureEnchantSpec, TypedEnchantSpec, DeclarationRestrictionTemplate, ProtectionSpec,
    # Trigger participation is checked against all occurrences by the observer
    # certificate. It does not modify the source's own power or toughness.
    TriggerMultiplierSpec,
)
_FIXED_GRAVEYARD_QUERY = ObjectQuerySpec(zones=("graveyard",), types_all=("creature",))


def _check_stationary_quantities(host: Any, moving: Any) -> None:
    """Only the moving owner's graveyard can change in this resource program."""
    with characteristic_read_frame(host):
        for permanent in host._semantic_event_sources(zones={"battlefield"}):
            characteristics = host._effective_card_data(permanent)
            for fragment in canonical_ability_fragments(characteristics.get("ability_fragments", ())):
                if isinstance(fragment, _FIXED_FRAGMENTS):
                    continue
                if isinstance(fragment, QueryCharacteristicModifierSpec):
                    quantity = fragment.quantity
                    if (
                        permanent.controller != moving.owner and not fragment.add_abilities
                        and quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
                        and quantity.reduction is CharacteristicQuantityReduction.OBJECT_COUNT
                        and quantity.query == _FIXED_GRAVEYARD_QUERY
                    ):
                        continue
                raise ValueError("A permanent characteristic can depend on a changing loop quantity.")


def _require_native_stability(engine: CommanderEngine, state: Any) -> None:
    # The probe owns its complete detached checkpoint. A changed checkpoint
    # ends the proof immediately, before a sibling view can share its writes.
    engine.state = state
    engine.permissions = CapabilityManager(state)
    before = authoritative_state_hash(engine.state)
    event_sequence = engine.state.event_sequence
    if (engine._stabilize() or engine.state.event_sequence != event_sequence
            or authoritative_state_hash(engine.state) != before):
        raise ValueError("Native state-based actions change an approved loop checkpoint.")


def certify_loop_state_based_actions(host: Any, plan: NativeLoopResourcePlan, moving: Any, feeder: Any,
                                    *, grow_feeder: bool = True) -> LoopStateBasedCertificate:
    """Verify fixed stationary facts and the extrema of the growing/loss axes.

    The companion grant and zone certificates seal nonnumeric characteristic
    providers and the moving card's three phases. The feeder's only change is
    a growing positive counter total and all targeted losses here stay above
    zero. A lethal occurrence is always stabilized by the native engine.
    """
    state = host.state
    life = state.players[plan.target].life
    life_loss = plan.nonlethal_repetitions
    if (
        state.phase == "combat" or state.pending_trigger_batches or state.game_over
        or moving.attacking or moving.blocking or feeder.attacking or feeder.blocking
        or set(feeder.counters) - {"+1/+1"} or not 0 <= life_loss < life
    ):
        raise ValueError("Combat, pending effects or mixed counter/life values leave the proved loop domain.")
    _check_stationary_quantities(host, moving)

    probe = CommanderEngine(host.card_db, state.transaction_snapshot(), host.semantics)
    state = probe.state
    moving = state.cards[moving.object_id]
    feeder = state.cards[feeder.object_id]
    paid = replace(moving, counters={}, keyword_counter_timestamps={})
    paid_state = copy(state)
    paid_state.cards = {**state.cards, moving.object_id: paid}
    grave_host, _ = _graveyard_view(probe, paid)

    last = copy(state)
    last.players = {**state.players, plan.target: replace(state.players[plan.target], life=life - life_loss)}
    last.cards = {
        **state.cards,
        feeder.object_id: (replace(feeder, counters={"+1/+1": feeder.counters.get("+1/+1", 0) + plan.repetitions})
                           if grow_feeder else feeder),
        moving.object_id: replace(moving, zone_change_counter=moving.zone_change_counter + 2 * plan.repetitions),
    }
    checkpoints = [state, paid_state, grave_host.state, last]
    for amount in range(1, getattr(plan, "queued_activations", 1)):
        intermediate = copy(state)
        intermediate.cards = {
            **state.cards,
            moving.object_id: replace(
                moving, counters={"+1/+1": amount},
                keyword_counter_timestamps={k: v for k, v in moving.keyword_counter_timestamps.items() if k == "+1/+1" and amount > 0},
            ),
        }
        checkpoints.append(intermediate)
    for checkpoint in checkpoints:
        _require_native_stability(probe, checkpoint)
    return LoopStateBasedCertificate(len(checkpoints))
