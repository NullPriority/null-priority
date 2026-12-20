from __future__ import annotations

"""Isolated typed helpers for Share the Spoils (#73).

Oracle text:
    When this enchantment enters and whenever an opponent loses the game,
    exile the top card of each player's library.
    During each player's turn, that player may play a land or cast a spell
    from among cards exiled with this enchantment, and they may spend mana
    as though it were mana of any color to cast that spell. When they do,
    exile the top card of their library.

This module makes zero edits to locked files and is ready to wire via the
minimal 1-2 line hooks documented in ``share_the_spoils_hook_spec()``.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_ability_exile_state import (
    card_has_current_exile_link,
    record_linked_ability_exile,
)
from ..linked_exile_return_model import ExiledObjectIdentity
from ..mana_restrictions import granted_spell_mana_spend_context
from ..zone_transitions import ZoneTransitionOwner


SHARE_THE_SPOILS_ORACLE_ID = "d39af66c-4997-48b8-a704-f21d93247d7d"
SHARE_THE_SPOILS_NAME = "Share the Spoils"
SHARE_THE_SPOILS_ABILITY_PAIR = "share-the-spoils:exile-and-play"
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


_COMPILED_SPOILS_CACHE: dict[tuple[str, str | None], bool] = {}


def _is_share_the_spoils_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        declared = annotations.get("semantic_capabilities")
        if isinstance(declared, (tuple, list, set, frozenset)) and SHARE_THE_SPOILS_CAPABILITY in declared:
            return True
    record_fn = getattr(host, "card_record", None)
    record = record_fn(card) if callable(record_fn) else None
    if record is None:
        return False
    from ..oracle_ir import compile_oracle_card
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry()
    oracle_id = getattr(record, "oracle_id", None)
    cache_key = (
        (oracle_id, getattr(registry, "evidence_fingerprint", None))
        if isinstance(oracle_id, str) and oracle_id
        else None
    )
    cached = _COMPILED_SPOILS_CACHE.get(cache_key) if cache_key is not None else None
    if cached is not None:
        return cached
    ir = compile_oracle_card(
        record,
        capability_registry=registry,
        capability_profile="commander_review",
    )
    matched = any(
        node.exact and node.template_id == SHARE_THE_SPOILS_TEMPLATE_ID
        for face in ir.faces
        for node in face.nodes
    )
    if cache_key is not None:
        _COMPILED_SPOILS_CACHE[cache_key] = matched
    return matched


def find_active_share_the_spoils_sources(host: Any) -> tuple[ShareTheSpoilsSource, ...]:
    """Return every live, non-phased-out battlefield Share the Spoils source."""
    sources: list[ShareTheSpoilsSource] = []
    for seat in getattr(host.state, "players", ()):
        player = host.state.players[seat]
        if not player.in_game:
            continue
        for object_id in player.zones.get("battlefield", ()):
            card = host.state.cards.get(object_id)
            if card is None or card.zone != "battlefield" or card.phased_out:
                continue
            if not _is_share_the_spoils_card(host, card):
                continue
            sources.append(
                ShareTheSpoilsSource(
                    source_object_id=card.object_id,
                    source_ref=card.ref,
                    source_logical_object_id=card.logical_object_id,
                    controller=card.controller,
                )
            )
    return tuple(sources)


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
    moved = tuple(
        ZoneTransitionOwner(host).move_cards_simultaneously([(library[-1], "exile")], reason=reason)
    )
    arrivals = _exile_identities(moved)
    if arrivals:
        record_linked_ability_exile(
            host,
            source=source.identity(),
            ability_pair=SHARE_THE_SPOILS_ABILITY_PAIR,
            objects=arrivals,
        )
    exiled = [card for card in moved if card.zone == "exile"]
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
    for source in find_active_share_the_spoils_sources(host):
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
    """Exact minimal hooks needed to wire Share the Spoils into core files."""
    return {
        "quorune/rules/zone_action_permissions.py": (
            "In compiled_land_play_permission & compiled_zone_cast_permission: "
            "if has_share_the_spoils_play_permission(host, seat, card): return True"
        ),
        "quorune/rules/casting/spell_mana_payments.py": (
            "In cast_mana_spend_context (card.zone == 'exile'): "
            "context = share_the_spoils_spend_context(host, seat, card, context)"
        ),
        "quorune/rules/casting/commit.py": (
            "After casting/playing a Share the Spoils card, invoke "
            "exile_top_of_player_library(host, source=grant.source, seat=seat) "
            "via a triggered ability on the stack."
        ),
        "quorune/permissions.py": (
            "No delegation change needed; existing _DELEGATED_PRIORITY already "
            "includes 'play_land' and 'cast'."
        ),
    }


def compile_share_the_spoils_faces(
    faces: tuple[Any, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Share the Spoils nodes under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != SHARE_THE_SPOILS_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        line0 = " ".join(material_line_for(nodes[0].text).split())
        line1 = " ".join(material_line_for(nodes[1].text).split())
        if (
            line0.casefold() != SHARE_THE_SPOILS_TRIGGER_TEXT.casefold()
            or line1.casefold() != SHARE_THE_SPOILS_STATIC_TEXT.casefold()
        ):
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span0 = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text0 = face.oracle_text[span0.start:span0.end]
        blocked0 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text0,
                span=span0,
                reason="Share the Spoils requires shared linked-exile play/cast and refill authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        span1 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text1 = face.oracle_text[span1.start:span1.end]
        blocked1 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text1,
                span=span1,
                reason="Share the Spoils requires shared linked-exile play/cast with any-color mana and refill authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        node0 = OracleNode(
            node_id=nodes[0].node_id,
            kind="triggered_ability",
            text=text0,
            span=span0,
            active_zone="battlefield",
            event="permanent.enter.self_or_opponent_loses",
            # Runtime op is not registered as a generic SemanticProgram handler.
            lowerable=False,
            exact=not blocked0,
            template_id="share-the-spoils-exile-each-v1",
            effects=({"op": "share_the_spoils_exile_each_top", "schema_version": 1},),
            mechanics=("share-the-spoils-exile", "cr-607-linked-abilities", "cr-603-handling-triggered-abilities"),
            residual_ids=blocked0,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        node1 = OracleNode(
            node_id=nodes[1].node_id,
            kind="static_ability",
            text=text1,
            span=span1,
            active_zone="battlefield",
            event="action.permission",
            # Runtime permission/refill lives in dedicated rule helpers, not SemanticProgram effect lowering.
            lowerable=False,
            exact=not blocked1,
            template_id=SHARE_THE_SPOILS_TEMPLATE_ID,
            effects=({"op": "share_the_spoils_shared_play_and_refill", "schema_version": 1},),
            mechanics=("share-the-spoils-shared-play", "cr-607-linked-abilities"),
            residual_ids=blocked1,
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
                nodes=(node0, node1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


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
