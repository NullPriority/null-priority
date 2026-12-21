from __future__ import annotations

"""Source-bound public exile, a shared play quota and the resulting refill trigger."""

from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_ability_exile_state import (
    card_has_current_exile_link,
    record_linked_ability_exile,
)
from ..linked_exile_return_model import ExiledObjectIdentity, LINKED_ABILITY_BINDING_PREFIX
from ..mana_restrictions import granted_spell_mana_spend_context
from ..zone_transitions import ZoneTransitionOwner
from .rdup_1_common import GatedNodeSpec, compile_gated_faces


SHARE_THE_SPOILS_ORACLE_ID = "d39af66c-4997-48b8-a704-f21d93247d7d"
SHARE_THE_SPOILS_NAME = "Share the Spoils"

SHARE_THE_SPOILS_ABILITY_PAIR = LINKED_ABILITY_BINDING_PREFIX + sha256(b"shared-turn-exile-and-refill-v1").hexdigest()[:24]
INITIAL = "share-the-spoils-exile-each-v1"
REFILL = "shared-exile-turn-refill-v1"
PLAY_EVENT = "shared_exile.played"
LOSS_FIELD = "opponent_lost_while_source_present"
EXILE_FIELD = "shared_turn_exile"
USE_FIELD = "shared_exile_plays_v1"
SHARE_THE_SPOILS_CAPABILITY = "zone.exile.shared_play_any_color_with_refill"
SHARE_THE_SPOILS_HANDLER_ID = "permission.action.share-the-spoils.v1"
SHARE_THE_SPOILS_TEMPLATE_ID = "enchantment-share-the-spoils-v1"
SHARE_THE_SPOILS_TRIGGER_TEXT = (
    "When this enchantment enters and whenever an opponent loses the game, "
    "exile the top card of each player's library."
)
SHARE_THE_SPOILS_STATIC_TEXT = (
    "During each player's turn, that player may play a land or cast a spell "
    "from among cards exiled with this enchantment, and they may spend mana "
    "as though it were mana of any color to cast that spell. When they do, "
    "exile the top card of their library."
)
DEPENDENCIES = (
    SHARE_THE_SPOILS_CAPABILITY,
    "zone.exile.linked_ability_pair",
    "trigger.event.normalized_zone_change",
    "trigger.event.normalized_public_action",
    "trigger.subscription.fixed_multi_event",
    "zone.change.destination_replacement",
    "zone.exile.linked_landfall_play",
    "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class ShareTheSpoilsSource:
    """One live, unphased battlefield Share the Spoils permanent."""

    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    controller: str

    def identity(self) -> ContinuousObjectIdentity:
        return ContinuousObjectIdentity(
            object_id=self.source_object_id,
            logical_object_id=self.source_logical_object_id,
        )


@dataclass(frozen=True, slots=True)
class ShareTheSpoilsExileGrant:
    """Immutable CR 607 play/cast grant with color-only mana spending waiver."""

    source: ShareTheSpoilsSource
    seat: str
    card_object_id: str
    card_ref: str
    card_logical_object_id: str
    color_only_mana_waiver: bool = True

    def commit(self, host):
        commit_play(host, self)


def find_active_share_the_spoils_sources(host: Any) -> tuple[ShareTheSpoilsSource, ...]:
    """Return every live, non-phased-out battlefield Share the Spoils source."""
    sources = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        for program in host.semantics.programs_for_oracle(card.oracle_id or ""):
            if (program.event == "action.permission" and SHARE_THE_SPOILS_CAPABILITY in program.capability_dependencies
                    and host.semantic_program_is_current_trusted(program)
                    and program.key in host._effective_static_component_keys(card)):
                sources.append(ShareTheSpoilsSource(card.object_id, card.ref, card.logical_object_id, card.controller))
                break
    return tuple(sorted(sources, key=lambda source: source.source_ref))


def _used(state, seat, incarnation):
    usage = state.players[seat].stats.get(USE_FIELD, {})
    return usage.get("turn") == state.turn_sequence and incarnation in usage.get("sources", ())


def _exile_identities(moved: tuple[Any, ...]) -> tuple[ExiledObjectIdentity, ...]:
    return tuple(
        ExiledObjectIdentity(
            object_id=card.object_id,
            ref=card.ref,
            logical_object_id=card.logical_object_id,
        )
        for card in moved
        if card.zone == "exile" and not card.face_down
    )


def _exile_and_link_changes(
    host: Any,
    source: ShareTheSpoilsSource,
    changes: list[tuple[str, str]],
    reason: str,
) -> tuple[Any, ...]:
    moved = tuple(ZoneTransitionOwner(host).move_cards_simultaneously(changes, reason=reason))
    arrivals = _exile_identities(moved)
    if arrivals:
        record_linked_ability_exile(
            host,
            source=source.identity(),
            ability_pair=SHARE_THE_SPOILS_ABILITY_PAIR,
            objects=arrivals,
        )
    return tuple(card for card in moved if card.zone == "exile")


def exile_top_of_each_players_library(
    host: Any,
    *,
    source: ShareTheSpoilsSource,
    reason: str = SHARE_THE_SPOILS_NAME,
) -> tuple[Any, ...]:
    """Exile the top card of each in-game player's library simultaneously and link them."""
    changes: list[tuple[str, str]] = []
    for seat in host.state.players:
        player = host.state.players[seat]
        if not player.in_game:
            continue
        library = player.zones.get("library", ())
        if library:
            changes.append((library[-1], "exile"))
    if not changes:
        return ()
    return _exile_and_link_changes(host, source, changes, reason)


def exile_top_of_player_library(
    host: Any,
    *,
    source: ShareTheSpoilsSource,
    seat: str,
    reason: str = SHARE_THE_SPOILS_NAME,
) -> Any | None:
    """Refill trigger: exile the top card of ``seat``'s library and link it to ``source``."""
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return None
    library = player.zones.get("library", ())
    if not library:
        return None
    exiled = _exile_and_link_changes(host, source, [(library[-1], "exile")], reason)
    return exiled[0] if exiled else None


def share_the_spoils_play_grants(
    host: Any,
    seat: str,
    card: Any,
) -> tuple[ShareTheSpoilsExileGrant, ...]:
    """Return active grants letting ``seat`` play/cast ``card`` during their turn."""
    player = host.state.players.get(seat)
    if (
        player is None
        or not player.in_game
        or host.state.active_player != seat
        or card is None
        or card.zone != "exile"
        or card.face_down
        or not card.is_card_object
    ):
        return ()
    grants: list[ShareTheSpoilsExileGrant] = []
    from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
    if not card.annotations.get(LINKED_ABILITY_EXILE_ANNOTATION):
        return ()
    for source in find_active_share_the_spoils_sources(host):
        if _used(host.state, seat, source.source_logical_object_id):
            continue
        if card_has_current_exile_link(
            card,
            source_incarnation=source.source_logical_object_id,
            ability_pair=SHARE_THE_SPOILS_ABILITY_PAIR,
        ):
            grants.append(
                ShareTheSpoilsExileGrant(
                    source=source,
                    seat=seat,
                    card_object_id=card.object_id,
                    card_ref=card.ref,
                    card_logical_object_id=card.logical_object_id,
                )
            )
    return tuple(grants)


def has_share_the_spoils_play_permission(host: Any, seat: str, card: Any) -> bool:
    """True if ``seat`` may play/cast ``card`` via an active Share the Spoils link."""
    return bool(share_the_spoils_play_grants(host, seat, card))


def share_the_spoils_spend_context(
    host: Any,
    seat: str,
    card: Any,
    spend_context: str,
) -> str:
    """Apply color-only mana waiver when casting a card via Share the Spoils."""
    if not has_share_the_spoils_play_permission(host, seat, card):
        return spend_context
    return granted_spell_mana_spend_context(spend_context, seat, color_only=True)


def share_the_spoils_hook_spec() -> dict[str, str]:
    """Describe the owners used by the shared turn permission."""
    return {
        "quorune/rules/zone_action_permissions.py": "Current linked land and spell permissions",
        "quorune/rules/casting/spell_mana_payments.py": "Color-only payment waiver",
        "quorune/rules/casting/commit.py": "Commit the reserved use and enqueue its refill",
        "quorune/permissions.py": "Normal priority land and casting actions",
    }


def compile_share_the_spoils_faces(
    faces: tuple[Any, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Share the Spoils nodes under strict capability gating."""
    lowered = compile_gated_faces(
        faces,
        face_name=SHARE_THE_SPOILS_NAME,
        expected_node_count=2,
        dependencies=DEPENDENCIES,
        node_specs=(
            GatedNodeSpec(
                index=0,
                match_text=SHARE_THE_SPOILS_TRIGGER_TEXT,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter",
                event_condition=entry_or_loss(),
                lowerable=True,
                template_id=INITIAL,
                effects=(shared_effect("each"),),
                mechanics=("share-the-spoils-exile", "cr-607-linked-abilities", "cr-603-handling-triggered-abilities"),
                blocked_reason="Share the Spoils requires shared linked-exile play/cast and refill authority.",
            ),
            GatedNodeSpec(
                index=1,
                match_text=SHARE_THE_SPOILS_STATIC_TEXT,
                kind="static_ability",
                active_zone="battlefield",
                event="action.permission",
                lowerable=True,
                template_id=SHARE_THE_SPOILS_TEMPLATE_ID,
                effects=(),
                mechanics=("share-the-spoils-shared-play", "cr-607-linked-abilities"),
                blocked_reason="Share the Spoils requires shared linked-exile play/cast with any-color mana and refill authority.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )

    return tuple(_bind_faces(face, capability_registry, capability_profile) for face in lowered)


def entry_or_loss():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
    return fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", {"field": "card", "op": "eq", "value": "$source.ref"}),
        FixedEventSubscription("player.lost_game", {"field": LOSS_FIELD, "op": "eq", "value": True}),
    ))


def shared_effect(mode):
    return {"op": "exile_top_library_card", EXILE_FIELD: mode, "schema_version": 1,
            "binding_id": SHARE_THE_SPOILS_ABILITY_PAIR}


def permission_descriptor():
    from .linked_exile_play import LinkedExilePlaySpec
    return LinkedExilePlaySpec(SHARE_THE_SPOILS_ABILITY_PAIR, own_turn_only=True).descriptor()


def _bind_faces(face, registry, profile):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    if tuple(node.template_id for node in face.nodes) != (INITIAL, SHARE_THE_SPOILS_TEMPLATE_ID):
        return face
    entry, static = face.nodes
    presence = (CURRENT_ABILITY_FRAGMENT_COVERAGE,)
    entry = replace(entry, runtime_coverage=(*presence, "fixed_multi_event_subscription"))
    static = replace(static, handlers=(permission_descriptor(),), runtime_coverage=presence)
    reflexive = replace(static, node_id=static.node_id + ":refill", kind="triggered_ability",
                        event=PLAY_EVENT + ".self", template_id=REFILL, handlers=(),
                        effects=(shared_effect("refill"),), mechanics=("cr-603-handling-triggered-abilities",))
    from ..compiler.dependency_gate import explicit_capabilities_gate
    gate = explicit_capabilities_gate(trigger_dependencies(), capability_registry=registry, capability_profile=profile)
    closure = gate.closure
    def as_trigger(node):
        return replace(node, capability_dependencies=gate.capabilities,
                       capability_closure=closure.reachable if closure else (),
                       capability_profile=closure.profile if closure else None,
                       capability_fingerprint=closure.fingerprint if closure else None)
    return replace(face, nodes=(as_trigger(entry), static, as_trigger(reflexive)))


def trigger_dependencies():
    return tuple(dep for dep in DEPENDENCIES if dep != "zone.exile.linked_landfall_play")


def runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import thaw_value
    template = program.provenance.get("template_id")
    if (template not in (INITIAL, SHARE_THE_SPOILS_TEMPLATE_ID, REFILL)
            and SHARE_THE_SPOILS_CAPABILITY not in program.capability_dependencies
            and not any(EXILE_FIELD in e for e in program.effects)
            and not any(h.get("ability_pair") == SHARE_THE_SPOILS_ABILITY_PAIR for h in program.handlers)):
        return ()
    static = template == SHARE_THE_SPOILS_TEMPLATE_ID
    initial = template == INITIAL
    if (template not in (INITIAL, SHARE_THE_SPOILS_TEMPLATE_ID, REFILL)
            or program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.event != ("action.permission" if static else "permanent.enter" if initial else PLAY_EVENT + ".self")
            or thaw_value(program.event_condition) != (entry_or_loss() if initial else None)
            or thaw_value(program.handlers) != ([permission_descriptor()] if static else [])
            or thaw_value(program.effects) != ([] if static else [shared_effect("each" if initial else "refill")])
            or not static and type(program.effects[0].get("schema_version")) is not int
            or initial and "fixed_multi_event_subscription" not in program.coverage):
        raise ValueError("Shared exile requires its original producer, permission or refill declaration")
    return DEPENDENCIES if static else trigger_dependencies()


def source_survives_opponent_loss(host, source, context):
    from ..team import TeamLedger
    current = host.state.cards.get(source.object_id)
    player = context.get("player")
    return bool(current is not None and current.zone == "battlefield" and not current.phased_out
                and current.logical_object_id == source.logical_object_id and player in host.state.players
                and TeamLedger.read(host.state).are_opponents(source.controller, player))


def capture_play(host, seat, card):
    if card.zone != "exile":
        return None
    grants = share_the_spoils_play_grants(host, seat, card)
    return grants[0] if grants else None


def commit_play(host, grant):
    if grant is None:
        return
    from ..errors import GameRuleError
    state, seat = host.state, grant.seat
    source = grant.source
    if _used(state, seat, source.source_logical_object_id) or state.active_player != seat:
        raise GameRuleError("The shared exile permission has expired")
    stats = state.players[seat].stats
    previous = stats.get(USE_FIELD, {})
    sources = previous["sources"] if previous.get("turn") == state.turn_sequence else []
    stats[USE_FIELD] = {"turn": state.turn_sequence, "sources": [*sources, source.source_logical_object_id]}
    host._dispatch_semantic_event(PLAY_EVENT, {"card": source.source_ref, "player": seat,
        "permission_source": source.source_logical_object_id, "played_incarnation": grant.card_logical_object_id})


def resolve_shared_exile(host, effect, *, actor, reason):
    from ..errors import GameRuleError
    from ..continuous_effect_state import ResolutionEffectSource
    frame = ResolutionEffectSource.from_effect(effect)
    item = next((s for s in host.state.stack if s.ref == frame.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    raw = {key: val for key, val in effect.items() if key not in {"reason", "_runtime_source"}}
    if (program is None or item.controller != actor or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.targets
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or len(program.effects) != 1 or raw != program.effects[0] or type(raw.get("schema_version")) is not int):
        raise GameRuleError("Shared exile requires the original resolving trigger")
    source = ShareTheSpoilsSource(item.source_object_id, item.context.get("card", item.ref),
                                  item.context["source_logical_object_id"], actor)
    if raw[EXILE_FIELD] == "each" and item.context.get("event") in ("permanent.enter", "player.lost_game"):
        return tuple(c.ref for c in exile_top_of_each_players_library(host, source=source, reason=reason))
    if (raw[EXILE_FIELD] != "refill" or item.context.get("event") != PLAY_EVENT
            or item.context.get("permission_source") != source.source_logical_object_id):
        raise GameRuleError("The shared exile trigger lost its permission source")
    card = exile_top_of_player_library(host, source=source, seat=item.context["player"], reason=reason)
    return card.ref if card else None


__all__ = [
    "DEPENDENCIES",
    "SHARE_THE_SPOILS_ABILITY_PAIR",
    "SHARE_THE_SPOILS_CAPABILITY",
    "SHARE_THE_SPOILS_HANDLER_ID",
    "SHARE_THE_SPOILS_NAME",
    "SHARE_THE_SPOILS_ORACLE_ID",
    "SHARE_THE_SPOILS_TEMPLATE_ID",
    "ShareTheSpoilsExileGrant",
    "ShareTheSpoilsSource",
    "compile_share_the_spoils_faces",
    "exile_top_of_each_players_library",
    "exile_top_of_player_library",
    "find_active_share_the_spoils_sources",
    "has_share_the_spoils_play_permission",
    "share_the_spoils_hook_spec",
    "share_the_spoils_play_grants",
    "share_the_spoils_spend_context",
]
