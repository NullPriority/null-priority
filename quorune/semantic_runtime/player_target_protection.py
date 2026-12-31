from __future__ import annotations

"""Current controller player protection evaluated in post-object CR 613.10 timestamp order."""

from dataclasses import dataclass
from enum import StrEnum
import json
from typing import Any, Mapping

from ..ability_fragments import ProtectionQualityKind, ProtectionSpec, StaticComponentSpec, ability_fragment_to_dict
from ..linked_card_type import ANNOTATION, PROTECTION_HANDLER, bound_card_type
from ..all_player_turn_rule_model import AllPlayerTurnRule
from ..qualified_hexproof import HEXPROOF_COLORS, TURN_PLAYER_COLOR_HEXPROOF, color_hexproof_keywords
from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from .component_registry import exact_fields
from .context import SemanticNodeError

PLAYER_TARGET_PROTECTION_HANDLER_ID='ability.static.controller-player-target-protection.v1'
PLAYER_TARGET_PROTECTION_CAPABILITY_ID='target.player.static_hexproof_shroud'
CONTROLLER_TURN_PLAYER_HEXPROOF_HANDLER_ID = "ability.static.controller-turn-player-hexproof.v1"
CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.CONTROLLER_TURN)
TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS = "player_hexproof_from_colors_until_end_timestamps"
PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY = "protection_from_everything_until_next_turn"
PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP = "protection_from_everything_until_next_turn_timestamp"

_SOURCE_ORDER_STAT = 0
_SOURCE_ORDER_JOURNAL = 1
_SOURCE_ORDER_BATTLEFIELD = 2


class PlayerContinuousEffectKind(StrEnum):
    """Kinds of player-affecting continuous effects evaluated under CR 613.10."""

    TARGET_KEYWORD = "target_keyword"
    PROTECTION_FRAGMENT = "protection_fragment"
    TURN_RULE = "turn_rule"
    MATCH_OUTCOME_PROTECTION = "match_outcome_protection"


@dataclass(frozen=True, slots=True)
class PlayerContinuousEffectEntry:
    """One player-affecting continuous effect with deterministic CR 613.10 ordering."""

    timestamp: int
    source_order: int
    effect_id: str
    source_id: str
    player: str
    kind: PlayerContinuousEffectKind
    payload: Any
    sublayer_order: int = 0

    def __post_init__(self) -> None:
        if (
            type(self.timestamp) is not int or self.timestamp < 0
            or type(self.source_order) is not int or self.source_order < 0
            or type(self.effect_id) is not str or not self.effect_id
            or type(self.source_id) is not str or not self.source_id
            or type(self.player) is not str or not self.player
            or not isinstance(self.kind, PlayerContinuousEffectKind)
            or type(self.sublayer_order) is not int or self.sublayer_order < 0
        ):
            raise ValueError("Malformed CR 613.10 player continuous effect entry")

    @property
    def sort_key(self) -> tuple[int, str, str, int, int]:
        return (self.timestamp, self.effect_id, self.source_id, self.source_order, self.sublayer_order)


@dataclass(frozen=True, slots=True)
class PlayerContinuousEffectsSnapshot:
    """Post-object CR 613.10 evaluation result for one player seat."""

    seat: str
    entries: tuple[PlayerContinuousEffectEntry, ...]
    target_keywords: frozenset[str]
    protection_fragments: tuple[dict[str, Any], ...]
    turn_rules: tuple[AllPlayerTurnRule, ...]
    has_match_outcome_protection: bool


def _fragment_timestamp(source, fragment) -> int:
    grant_timestamp = getattr(fragment, "grant_timestamp", None)
    if type(grant_timestamp) is int and grant_timestamp >= 0:
        return grant_timestamp
    zone_timestamp = getattr(source, "zone_timestamp", 0)
    return zone_timestamp if type(zone_timestamp) is int and zone_timestamp >= 0 else 0


def _stat_timestamp(stats: Mapping[str, Any], key: str) -> int:
    value = stats.get(key)
    return value if type(value) is int and value >= 0 else 0


def _color_hexproof_timestamp(stats: Mapping[str, Any], color: str) -> int:
    raw = stats.get(TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS)
    if isinstance(raw, Mapping):
        value = raw.get(color)
        if type(value) is int and value >= 0:
            return value
    return 0


def _canonical_fragment_key(fragment: Mapping[str, Any]) -> str:
    return json.dumps(fragment, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True,slots=True)
class PlayerTargetProtectionHandler:
    handler_id: str=PLAYER_TARGET_PROTECTION_HANDLER_ID
    schema_version: int=1
    family: str='ability.static.player_target_protection'
    event: str='characteristics.evaluate'
    rule_references: tuple[str,...]=('702.11c','702.18a','611.3a','611.3b','608.2b')
    capability_dependencies: tuple[str,...]=(PLAYER_TARGET_PROTECTION_CAPABILITY_ID,)

    def validate(self,descriptor):
        if not isinstance(descriptor,Mapping):raise SemanticNodeError('Player target protection requires a descriptor')
        exact_fields(descriptor,{'handler_id','schema_version','event','keyword'},field='player target protection')
        return self._validate_keyword(descriptor)

    def _validate_keyword(self, descriptor):
        if descriptor['handler_id']!=self.handler_id or type(descriptor['schema_version']) is not int or descriptor['schema_version']!=1 or descriptor['event']!=self.event:
            raise SemanticNodeError('Player target protection identity is malformed')
        if type(descriptor['keyword']) is not str or descriptor['keyword'] not in {'hexproof','shroud'}:raise SemanticNodeError('Player target protection keyword is unsupported')
        return descriptor['keyword']

    def lower(self,descriptor,context):
        self.validate(descriptor)
        return ()


@dataclass(frozen=True, slots=True)
class ControllerTurnPlayerHexproofHandler(PlayerTargetProtectionHandler):
    """Derive player Hexproof only during the current source controller's turn."""

    handler_id: str = CONTROLLER_TURN_PLAYER_HEXPROOF_HANDLER_ID
    family: str = "ability.static.controller_turn_player_hexproof"
    rule_references: tuple[str, ...] = ("109.5", "611.3a", "702.11c", "608.2b")
    capability_dependencies: tuple[str, ...] = (
        PLAYER_TARGET_PROTECTION_CAPABILITY_ID, "continuous.characteristics.fixed_public_state",
    )

    def validate(self, descriptor):
        if not isinstance(descriptor, Mapping):
            raise SemanticNodeError("Turn-scoped player Hexproof requires a descriptor")
        exact_fields(
            descriptor, {"handler_id", "schema_version", "event", "keyword", "source_condition"},
            field="turn-scoped player Hexproof",
        )
        keyword = self._validate_keyword(descriptor)
        condition = FixedPublicStateConditionSpec.from_dict(descriptor["source_condition"])
        if keyword != "hexproof" or condition != CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION:
            raise SemanticNodeError("Turn-scoped player Hexproof requires the current controller's turn")
        return keyword

    def applies_to_turn(self, source_controller: str, active_player: str | None) -> bool:
        return source_controller == active_player


def _collect_player_stat_effects(
    player: Any,
    seat: str,
    *,
    include_keywords: bool,
    include_protection: bool,
) -> list[PlayerContinuousEffectEntry]:
    entries: list[PlayerContinuousEffectEntry] = []
    stats = getattr(player, "stats", {}) or {}
    if include_keywords:
        for index, keyword in enumerate(color_hexproof_keywords(stats.get(TURN_PLAYER_COLOR_HEXPROOF, ()))):
            color = HEXPROOF_COLORS[keyword.removeprefix("hexproof from ")]
            entries.append(PlayerContinuousEffectEntry(
                timestamp=_color_hexproof_timestamp(stats, color),
                source_order=_SOURCE_ORDER_STAT,
                effect_id=f"stat:{seat}:{TURN_PLAYER_COLOR_HEXPROOF}:{keyword}",
                source_id=f"player:{seat}",
                player=seat,
                kind=PlayerContinuousEffectKind.TARGET_KEYWORD,
                payload=keyword,
                sublayer_order=index,
            ))
    if include_protection and stats.get(PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY):
        entries.append(PlayerContinuousEffectEntry(
            timestamp=_stat_timestamp(stats, PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP),
            source_order=_SOURCE_ORDER_STAT,
            effect_id=f"stat:{seat}:{PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY}",
            source_id=f"player:{seat}",
            player=seat,
            kind=PlayerContinuousEffectKind.PROTECTION_FRAGMENT,
            payload=ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.EVERYTHING)),
        ))
    return entries


def _collect_player_journal_effects(host: Any, seat: str) -> list[PlayerContinuousEffectEntry]:
    from ..maximum_hand_size import collect_game_rule_effects

    entries: list[PlayerContinuousEffectEntry] = []
    for rule_entry in collect_game_rule_effects(getattr(host.state, "continuous_effects", None) or ()):
        if rule_entry.kind == "player_turn_rule":
            effect = rule_entry.spec
            if effect.player is None or effect.player == seat:
                entries.append(PlayerContinuousEffectEntry(
                    timestamp=rule_entry.timestamp,
                    source_order=_SOURCE_ORDER_JOURNAL,
                    effect_id=effect.effect_id,
                    source_id=effect.source_id,
                    player=seat,
                    kind=PlayerContinuousEffectKind.TURN_RULE,
                    payload=effect.rule,
                ))
        elif rule_entry.kind == "turn_match_outcome_protection":
            effect = rule_entry.spec
            if effect.controller == seat:
                entries.append(PlayerContinuousEffectEntry(
                    timestamp=rule_entry.timestamp,
                    source_order=_SOURCE_ORDER_JOURNAL,
                    effect_id=effect.effect_id,
                    source_id=effect.source_id,
                    player=seat,
                    kind=PlayerContinuousEffectKind.MATCH_OUTCOME_PROTECTION,
                    payload=effect.to_dict(),
                ))
    return entries


def _collect_player_battlefield_effects(
    host: Any,
    player: Any,
    seat: str,
    *,
    include_keywords: bool,
    include_protection: bool,
) -> list[PlayerContinuousEffectEntry]:
    keyword_handler = PlayerTargetProtectionHandler()
    controller_turn_handler = ControllerTurnPlayerHexproofHandler()
    linked_handler = None
    linked_card_type_protection_fragment = None
    if include_protection:
        from .chosen_characteristics import (
            LinkedCardTypeProtectionHandler,
            linked_card_type_protection_fragment as _linked_fragment,
        )

        linked_handler = LinkedCardTypeProtectionHandler()
        linked_card_type_protection_fragment = _linked_fragment
    active_player = getattr(host.state, "active_player", None)
    entries: list[PlayerContinuousEffectEntry] = []
    for object_id in player.zones.get("battlefield", ()):
        source = host.state.cards[object_id]
        if source.controller != seat or source.phased_out:
            continue
        has_linked_annotation = ANNOTATION in getattr(source, "annotations", ())
        for fragment in host._effective_ability_fragments(source):
            if not isinstance(fragment, StaticComponentSpec):
                continue
            program = host.semantics.get(fragment.semantic_key)
            if program is None or not host.semantic_program_is_current_trusted(program):
                continue
            timestamp = _fragment_timestamp(source, fragment)
            for handler_index, descriptor in enumerate(program.handlers):
                handler_id = descriptor.get("handler_id")
                effect_id = f"battlefield:{source.object_id}:{fragment.semantic_key}:{handler_index}"
                if include_keywords and handler_id == keyword_handler.handler_id:
                    entries.append(PlayerContinuousEffectEntry(
                        timestamp=timestamp,
                        source_order=_SOURCE_ORDER_BATTLEFIELD,
                        effect_id=effect_id,
                        source_id=source.object_id,
                        player=seat,
                        kind=PlayerContinuousEffectKind.TARGET_KEYWORD,
                        payload=keyword_handler.validate(descriptor),
                        sublayer_order=handler_index,
                    ))
                elif (
                    include_keywords
                    and handler_id == controller_turn_handler.handler_id
                    and controller_turn_handler.applies_to_turn(source.controller, active_player)
                ):
                    entries.append(PlayerContinuousEffectEntry(
                        timestamp=timestamp,
                        source_order=_SOURCE_ORDER_BATTLEFIELD,
                        effect_id=effect_id,
                        source_id=source.object_id,
                        player=seat,
                        kind=PlayerContinuousEffectKind.TARGET_KEYWORD,
                        payload=controller_turn_handler.validate(descriptor),
                        sublayer_order=handler_index,
                    ))
                elif include_protection and has_linked_annotation and handler_id == PROTECTION_HANDLER:
                    assert linked_handler is not None and linked_card_type_protection_fragment is not None
                    linked_handler.validate(descriptor)
                    card_type = bound_card_type(source, program.key)
                    if card_type is not None:
                        value = linked_card_type_protection_fragment(card_type)
                        entries.append(PlayerContinuousEffectEntry(
                            timestamp=timestamp,
                            source_order=_SOURCE_ORDER_BATTLEFIELD,
                            effect_id=effect_id,
                            source_id=source.object_id,
                            player=seat,
                            kind=PlayerContinuousEffectKind.PROTECTION_FRAGMENT,
                            payload=ability_fragment_to_dict(value),
                            sublayer_order=handler_index,
                        ))
    return entries


def _collect_opponent_protection_effects(host: Any, seat: str) -> list[PlayerContinuousEffectEntry]:
    from ..rules.opponent_player_protection import opponent_protection_entries

    entries: list[PlayerContinuousEffectEntry] = []
    for opp_entry in opponent_protection_entries(host, seat):
        for idx, fragment_dict in enumerate(opp_entry.fragments):
            entries.append(PlayerContinuousEffectEntry(
                timestamp=opp_entry.timestamp,
                source_order=_SOURCE_ORDER_BATTLEFIELD,
                effect_id=f"battlefield:{opp_entry.object_id}:{opp_entry.semantic_key}:opponent:{idx}",
                source_id=opp_entry.object_id,
                player=seat,
                kind=PlayerContinuousEffectKind.PROTECTION_FRAGMENT,
                payload=fragment_dict,
                sublayer_order=idx,
            ))
    return entries


def _reduce_player_continuous_entries(
    seat: str,
    entries: list[PlayerContinuousEffectEntry],
) -> PlayerContinuousEffectsSnapshot:
    keywords: set[str] = set()
    fragments: list[dict[str, Any]] = []
    seen_fragments: set[str] = set()
    turn_rules: list[AllPlayerTurnRule] = []
    has_match_outcome_protection = False

    for entry in entries:
        if entry.kind is PlayerContinuousEffectKind.TARGET_KEYWORD:
            keywords.add(entry.payload)
        elif entry.kind is PlayerContinuousEffectKind.TURN_RULE:
            turn_rules.append(entry.payload)
            if entry.payload is AllPlayerTurnRule.HEXPROOF:
                keywords.add("hexproof")
        elif entry.kind is PlayerContinuousEffectKind.PROTECTION_FRAGMENT:
            key = _canonical_fragment_key(entry.payload)
            if key not in seen_fragments:
                seen_fragments.add(key)
                fragments.append(entry.payload)
        elif entry.kind is PlayerContinuousEffectKind.MATCH_OUTCOME_PROTECTION:
            has_match_outcome_protection = True

    return PlayerContinuousEffectsSnapshot(
        seat=seat,
        entries=tuple(entries),
        target_keywords=frozenset(keywords),
        protection_fragments=tuple(fragments),
        turn_rules=tuple(turn_rules),
        has_match_outcome_protection=has_match_outcome_protection,
    )


def evaluate_player_continuous_effects(
    host,
    seat: str,
    *,
    include_keywords: bool = True,
    include_protection: bool = True,
    include_journal: bool = True,
) -> PlayerContinuousEffectsSnapshot:
    """Evaluate one player's continuous effects in post-object CR 613.10 timestamp order."""
    player = host.state.players.get(seat)
    if player is None:
        return PlayerContinuousEffectsSnapshot(
            seat=seat,
            entries=(),
            target_keywords=frozenset(),
            protection_fragments=(),
            turn_rules=(),
            has_match_outcome_protection=False,
        )

    entries = _collect_player_stat_effects(
        player, seat, include_keywords=include_keywords, include_protection=include_protection
    )
    if include_journal:
        entries.extend(_collect_player_journal_effects(host, seat))
    if include_keywords or include_protection:
        entries.extend(_collect_player_battlefield_effects(
            host, player, seat, include_keywords=include_keywords, include_protection=include_protection
        ))
    if include_protection:
        entries.extend(_collect_opponent_protection_effects(host, seat))

    entries.sort(key=lambda entry: entry.sort_key)
    return _reduce_player_continuous_entries(seat, entries)


def current_player_target_keywords(host, seat):
    """Combine resolved player grants with current trusted battlefield sources in CR 613.10 order."""
    return evaluate_player_continuous_effects(host, seat, include_protection=False).target_keywords


def current_player_protection_characteristics(host, seat):
    """Resolve live typed Protection in post-object CR 613.10 timestamp order."""
    snapshot = evaluate_player_continuous_effects(host, seat, include_keywords=False)
    return {"ability_fragments": list(snapshot.protection_fragments)}


def player_protection_verdict_for_damage(host, seat, source):
    """Use the current protected player's typed qualities for one damage source."""
    from ..protection import ProtectionVerdict, protection_verdict_for_damage
    from ..rules.extra_turn_player_protection import protection_from_player_damage_verdict_for_player

    characteristics = current_player_protection_characteristics(host, seat)
    verdict = ProtectionVerdict.ALLOWED
    if characteristics["ability_fragments"]:
        verdict = protection_verdict_for_damage(characteristics, source)
        if verdict is ProtectionVerdict.BLOCKED:
            return verdict

    extra = protection_from_player_damage_verdict_for_player(host, seat, source)
    if extra is ProtectionVerdict.BLOCKED or (
        extra is ProtectionVerdict.UNRESOLVED and verdict is ProtectionVerdict.ALLOWED
    ):
        return extra
    return verdict
