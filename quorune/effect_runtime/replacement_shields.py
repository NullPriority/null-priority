"""Runtime execution for turn-scoped replacement, entry-exile, and damage-reflection shields."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..damage_source import DamageSourceSnapshot
from ..damage_values import DamageProposal, DamageRecipientSnapshot
from ..errors import GameRuleError
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import RedirectDamage
from ..rules.capabilities import load_default_capability_registry
from ..rules.combat_damage_reflection import (
    ResolvedNextSourceDamageReflect,
    ResolvedUnblockedAttackerRedirect,
    commit_eye_for_an_eye_shield,
    commit_mirror_strike_shield,
)
from ..rules.noncast_creature_entry_exile import commit_noncast_creature_entry_exile
from ..rules.turn_controlled_graveyard_exile_return import commit_cosmic_intervention_shield


REPLACEMENT_SHIELD_OP_FIELD = "replacement_shield_v1"

_REFLECT_SOURCE_MARKER = "eye_for_an_eye_reflection"


def _find_card_by_ref(host: Any, ref: str):
    return next((card for card in host.state.cards.values() if card.ref == ref), None)


def _is_unblocked_attacker(host: Any, card: Any) -> bool:
    combat = getattr(host.state, "combat", None)
    if combat is None or card.zone != "battlefield" or card.phased_out:
        return False
    attackers = getattr(combat, "attackers", None) or {}
    if card.object_id not in attackers and card.ref not in attackers:
        return False
    blockers = getattr(combat, "blockers", None) or {}
    blocked = blockers.get(card.object_id) or blockers.get(card.ref)
    if blocked:
        return False
    blocked_ids = getattr(combat, "blocked_attackers", None)
    if blocked_ids and (card.object_id in blocked_ids or card.ref in blocked_ids):
        return False
    data = host._effective_card_data(card)
    card_types = host._type_parts(str(data.get("type_line") or ""))[0]
    return "creature" in card_types


def apply_replacement_shield_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
    capability_registry: Any = None,
) -> Any:
    """Execute one closed replacement/reflection shield spell or activated-ability effect."""
    del operation
    spec = effect.get(REPLACEMENT_SHIELD_OP_FIELD)
    if not isinstance(spec, Mapping):
        raise GameRuleError("Replacement shield effect requires a closed mapping payload")
    kind = spec.get("kind")
    source_ref = str(effect.get("source") or spec.get("source_ref") or reason)
    registry = load_default_capability_registry() if capability_registry is None else capability_registry

    if kind == "noncast_creature_entry_exile":
        nontoken_only = spec.get("nontoken_only")
        draw_cards = spec.get("draw_cards", 0)
        if type(nontoken_only) is not bool or type(draw_cards) is not int or draw_cards < 0:
            raise GameRuleError("Non-cast creature entry exile effect payload is closed")
        shield = commit_noncast_creature_entry_exile(
            host,
            source_ref=source_ref,
            nontoken_only=nontoken_only,
            capability_registry=registry,
        )
        if draw_cards:
            host.draw(actor, draw_cards, reason=reason)
        return shield.effect_id

    if kind == "turn_controlled_graveyard_exile_return":
        shield = commit_cosmic_intervention_shield(
            host,
            source_ref=source_ref,
            controller=actor,
            capability_registry=registry,
        )
        return shield.effect_id

    if kind == "next_chosen_source_damage_reflect":
        chosen_oid = spec.get("chosen_source_object_id") or effect.get("chosen_source_object_id")
        chosen_lid = spec.get("chosen_source_logical_object_id") or effect.get("chosen_source_logical_object_id")
        chosen_ref = spec.get("chosen_source") or effect.get("chosen_source")
        if (chosen_oid is None or chosen_lid is None) and isinstance(chosen_ref, str) and chosen_ref:
            card = _find_card_by_ref(host, chosen_ref)
            if card is None:
                raise GameRuleError("Eye for an Eye chosen source does not exist")
            chosen_oid = card.object_id
            chosen_lid = card.logical_object_id
        if any(type(v) is not str or not v for v in (chosen_oid, chosen_lid)):
            raise GameRuleError("Eye for an Eye requires an exact chosen source incarnation")
        shield = commit_eye_for_an_eye_shield(
            host,
            source_ref=source_ref,
            protected_player=actor,
            chosen_source_id=chosen_oid,
            chosen_source_logical_id=chosen_lid,
            capability_registry=registry,
        )
        return shield.effect_id

    if kind == "unblocked_attacker_damage_redirect":
        target_ref = spec.get("target") or effect.get("target") or effect.get("card")
        if type(target_ref) is not str or not target_ref:
            raise GameRuleError("Mirror Strike requires a targeted unblocked attacking creature")
        card = _find_card_by_ref(host, target_ref)
        if card is None or not _is_unblocked_attacker(host, card):
            return None
        shield = commit_mirror_strike_shield(
            host,
            source_ref=source_ref,
            protected_player=actor,
            attacker_object_id=card.object_id,
            attacker_logical_object_id=card.logical_object_id,
            capability_registry=registry,
        )
        return shield.effect_id

    raise GameRuleError(f"Unknown replacement shield effect kind: {kind!r}")


def mirror_strike_replacement_effects(
    host: Any,
    proposals: Sequence[DamageProposal],
) -> tuple[ReplacementEffect, ...]:
    """Emit canonical RedirectDamage replacements for active Mirror Strike shields."""
    shields = [
        eff for eff in (host.state.continuous_effects or ())
        if isinstance(eff, ResolvedUnblockedAttackerRedirect)
    ]
    if not shields or not proposals:
        return ()
    effects: list[ReplacementEffect] = []
    for shield in shields:
        for proposal in proposals:
            if not proposal.combat or proposal.recipient.kind != "player":
                continue
            redirect_to = shield.redirect_target(
                damage_source_id=proposal.source.object_id or "",
                damage_source_logical_id=proposal.source.logical_object_id or "",
                source_controller=proposal.source.controller,
                damaged_player=proposal.recipient.ref,
                is_combat=proposal.combat,
                amount=proposal.amount,
            )
            if redirect_to is None or redirect_to not in host.active_seats:
                continue
            effects.append(
                ReplacementEffect(
                    effect_id=f"{shield.effect_id}:{proposal.proposal_id}",
                    source_id=shield.source_id,
                    event_kind="damage",
                    replacement_class=ReplacementClass.OTHER,
                    conditions={
                        "combat": {"eq": True},
                        "target_kind": {"eq": "player"},
                        "target": {"eq": shield.protected_player},
                        "source_object_id": {"eq": shield.attacker_object_id},
                        "source_logical_object_id": {"eq": shield.attacker_logical_object_id},
                    },
                    operations=(
                        RedirectDamage(
                            target=redirect_to,
                            target_kind="player",
                            target_controller=redirect_to,
                            target_object_id=None,
                            target_logical_object_id=None,
                            target_owner=None,
                            target_types=(),
                            target_subtypes=(),
                            target_scope_facts=(),
                            target_combat_partners=(),
                            target_colors=(),
                            target_supertypes=(),
                        ),
                    ),
                    label=f"Redirect combat damage to {redirect_to}",
                )
            )
    return tuple(sorted(effects, key=lambda item: item.effect_id))


def _reflection_source_snapshot(host: Any, shield: ResolvedNextSourceDamageReflect) -> DamageSourceSnapshot:
    card = _find_card_by_ref(host, shield.source_id)
    if card is not None:
        return DamageSourceSnapshot(
            ref=card.ref,
            controller=shield.protected_player,
            owner=card.owner,
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            zone=card.zone,
            oracle_id=card.oracle_id,
            types=("instant",),
            colors=("W",),
        )
    return DamageSourceSnapshot(
        ref=shield.source_id,
        object_id=f"spell:{shield.source_id}",
        logical_object_id=shield.effect_id,
        controller=shield.protected_player,
        owner=shield.protected_player,
        zone="graveyard",
        types=("instant",),
        colors=("W",),
    )


def apply_eye_for_an_eye_reflections(host: Any, final_events: Sequence[Any]) -> list[Any]:
    """Consume matching Eye for an Eye shields and deal equal reflected damage to source controllers."""
    current = list(host.state.continuous_effects or ())
    if not final_events or not any(
        isinstance(eff, ResolvedNextSourceDamageReflect) and not eff.consumed for eff in current
    ):
        return []

    proposals: list[DamageProposal] = []
    consumed_ids: set[str] = set()
    for final in final_events:
        if (
            final.dealt_amount <= 0
            or final.target_kind != "player"
            or getattr(final, "reason", None) == _REFLECT_SOURCE_MARKER
        ):
            continue
        for idx, eff in enumerate(current):
            if not isinstance(eff, ResolvedNextSourceDamageReflect) or eff.consumed or eff.effect_id in consumed_ids:
                continue
            reflected = eff.reflection_for(
                damage_source_id=final.source_object_id or "",
                damage_source_logical_id=final.source_logical_object_id or "",
                source_controller=final.source_controller,
                damaged_player=final.target,
                amount=final.dealt_amount,
            )
            if reflected is None:
                continue
            target_player, amount = reflected
            if target_player not in host.active_seats:
                continue
            current[idx] = replace(eff, consumed=True)
            consumed_ids.add(eff.effect_id)
            proposals.append(
                DamageProposal(
                    proposal_id=host._next_ref("EFR"),
                    source=_reflection_source_snapshot(host, eff),
                    recipient=DamageRecipientSnapshot(
                        ref=target_player,
                        kind="player",
                        controller=target_player,
                    ),
                    amount=amount,
                    combat=False,
                    reason=_REFLECT_SOURCE_MARKER,
                    effect_controller=eff.protected_player,
                )
            )
            break

    if not proposals:
        return []
    host.state.continuous_effects = current
    from ..damage import resolve_damage_batch

    return [resolve_damage_batch(host, tuple(proposals))]
