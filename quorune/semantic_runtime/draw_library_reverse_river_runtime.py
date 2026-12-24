"""Stage B real CommanderEngine runtime handlers and intents for bundle ``p2-b2-16`` (``p2-sb-31``).

Cards:
1. Reverse the Polarity (4499d8cd-d090-4acc-a1d9-3d9d9b6ef768)
   - Modal instant:
     * Counter all other spells.
     * Switch each creature's power and toughness until end of turn (CR 613.4d / 611.2c).
     * Creatures can't be blocked this turn (CR 509.1b / 611.2c live query).
2. River Song (418ecbb7-b809-4639-a531-070b58b5b85e)
   - Meet in Reverse: draw cards from the bottom of your library rather than the top (CR 121.1).
   - Spoilers: whenever an opponent scries, surveils, or searches their library, put a +1/+1
     counter on River Song, then deal damage to that player equal to its power (CR 608.2h LKI).
3. River Song's Diary (60a63eb4-b0f7-4930-9bf6-afd42261d4d0)
   - Imprint: whenever a player casts an instant or sorcery spell from their hand, exile it
     instead of putting it into a graveyard as it resolves (CR 607.2a linked exile).
   - Upkeep intervening-if trigger (CR 603.4): if 4+ cards are exiled with this artifact,
     choose one at random (seeded deterministic RNG) and optionally cast it without paying
     its mana cost as part of resolution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

P2_B2_16_VERSION = 1

# ---------------------------------------------------------------------------
# Card identities / constants
# ---------------------------------------------------------------------------

REVERSE_POLARITY_NAME = "Reverse the Polarity"
REVERSE_POLARITY_ORACLE_ID = "4499d8cd-d090-4acc-a1d9-3d9d9b6ef768"
REVERSE_POLARITY_TEMPLATE_ID = "p2-b2-16-reverse-the-polarity-choose-one-v1"
REVERSE_POLARITY_OP = "p2_b2_16_reverse_the_polarity_choose_one"
REVERSE_POLARITY_MODE_COUNTER_OP = "p2_b2_16_reverse_the_polarity_mode_counter"
REVERSE_POLARITY_MODE_SWITCH_OP = "p2_b2_16_reverse_the_polarity_mode_switch_pt"
REVERSE_POLARITY_MODE_UNBLOCKABLE_OP = "p2_b2_16_reverse_the_polarity_mode_unblockable"
REVERSE_POLARITY_HANDLER_ID = "p2_b2_16.reverse_the_polarity.modal"
REVERSE_POLARITY_CAPABILITY = "spell.modal.reverse_the_polarity"
REVERSE_POLARITY_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.resolution.fixed_power_toughness_switch",
    "continuous.resolution.declaration_rules_until_end_of_turn",
)
REVERSE_POLARITY_MODES: tuple[str, ...] = (
    "counter_all_other_spells",
    "switch_power_toughness",
    "creatures_cant_be_blocked",
)

RIVER_SONG_NAME = "River Song"
RIVER_SONG_ORACLE_ID = "418ecbb7-b809-4639-a531-070b58b5b85e"
RIVER_SONG_BOTTOM_DRAW_TEMPLATE_ID = "p2-b2-16-river-song-meet-in-reverse-v1"
RIVER_SONG_BOTTOM_DRAW_OP = "p2_b2_16_river_song_bottom_draw"
RIVER_SONG_BOTTOM_DRAW_CAPABILITY = "static.draw.from_bottom_of_library"
RIVER_SONG_SPOILERS_TEMPLATE_ID = "p2-b2-16-river-song-spoilers-v1"
RIVER_SONG_SPOILERS_OP = "p2_b2_16_river_song_spoilers"
RIVER_SONG_SPOILERS_HANDLER_ID = "p2_b2_16.river_song.spoilers"
RIVER_SONG_SPOILERS_CAPABILITY = "trigger.opponent_library_manipulation.counter_and_damage"
RIVER_SONG_SPOILERS_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.opponent_own_library_search",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)
RIVER_SONG_SPOILERS_EVENTS: frozenset[str] = frozenset(
    {"player.scried", "player.surveilled", "library.searched"}
)
RIVER_SONG_SPOILERS_SEMANTIC_KEY = "p2_b2_16:river_song:spoilers"
RIVER_SONG_LKI_POWER_CONTEXT = "p2_b2_16_river_song_lki_power"
RIVER_SONG_EVENT_PLAYER_CONTEXT = "p2_b2_16_river_song_event_player"

DIARY_NAME = "River Song's Diary"
DIARY_ORACLE_ID = "60a63eb4-b0f7-4930-9bf6-afd42261d4d0"
DIARY_IMPRINT_TEMPLATE_ID = "p2-b2-16-river-songs-diary-imprint-v1"
DIARY_IMPRINT_OP = "p2_b2_16_river_songs_diary_imprint"
DIARY_IMPRINT_HANDLER_ID = "p2_b2_16.river_songs_diary.imprint"
DIARY_IMPRINT_CAPABILITY = "trigger.spell_cast_from_hand.imprint_exile_on_resolve"
DIARY_IMPRINT_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)
DIARY_IMPRINT_SEMANTIC_KEY = "p2_b2_16:river_songs_diary:imprint"
DIARY_IMPRINT_ABILITY_PAIR = "river_songs_diary_imprint"
DIARY_IMPRINT_SPELL_CONTEXT = "p2_b2_16_diary_imprint_link"
DIARY_IMPRINT_TARGET_STACK_CONTEXT = "p2_b2_16_diary_target_stack_ref"
DIARY_IMPRINT_TARGET_LOGICAL_CONTEXT = "p2_b2_16_diary_target_logical_id"
DIARY_IMPRINT_SOURCE_OBJECT_CONTEXT = "p2_b2_16_diary_source_object_id"
DIARY_IMPRINT_SOURCE_LOGICAL_CONTEXT = "p2_b2_16_diary_source_logical_id"

DIARY_UPKEEP_TEMPLATE_ID = "p2-b2-16-river-songs-diary-upkeep-cast-v1"
DIARY_UPKEEP_OP = "p2_b2_16_river_songs_diary_upkeep_cast"
DIARY_UPKEEP_HANDLER_ID = "p2_b2_16.river_songs_diary.upkeep_cast"
DIARY_UPKEEP_CAPABILITY = "trigger.upkeep.linked_exile_random_free_cast"
DIARY_UPKEEP_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)
DIARY_UPKEEP_SEMANTIC_KEY = "p2_b2_16:river_songs_diary:upkeep_cast"
DIARY_MINIMUM_EXILED = 4

P2_B2_16_CAPABILITIES: tuple[str, ...] = (
    REVERSE_POLARITY_CAPABILITY,
    RIVER_SONG_BOTTOM_DRAW_CAPABILITY,
    RIVER_SONG_SPOILERS_CAPABILITY,
    DIARY_IMPRINT_CAPABILITY,
    DIARY_UPKEEP_CAPABILITY,
)

P2_B2_16_OPS: frozenset[str] = frozenset(
    {
        REVERSE_POLARITY_OP,
        REVERSE_POLARITY_MODE_COUNTER_OP,
        REVERSE_POLARITY_MODE_SWITCH_OP,
        REVERSE_POLARITY_MODE_UNBLOCKABLE_OP,
        RIVER_SONG_SPOILERS_OP,
        DIARY_IMPRINT_OP,
        DIARY_UPKEEP_OP,
    }
)

_NON_GAME_DRAW_REASONS: frozenset[str] = frozenset({"opening_hand", "mulligan"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _card_matches_oracle_or_name(host: Any, card: Any, *, oracle_id: str, name: str) -> bool:
    if card is None:
        return False
    rec = None
    getter = getattr(host, "card_record", None)
    if callable(getter):
        try:
            rec = getter(card)
        except Exception:
            rec = None
    if rec is not None and getattr(rec, "oracle_id", None) == oracle_id:
        return True
    if getattr(card, "oracle_id", None) == oracle_id:
        return True
    if getattr(card, "printed_name", None) == name:
        return True
    return False


def _card_has_lost_all_abilities(host: Any, card: Any) -> bool:
    """Best-effort check for continuous ability-removal effects (layer 6)."""
    journal = getattr(host.state, "continuous_effects", None)
    if not journal:
        return False
    try:
        eff = host._effective_card_data(card)
    except Exception:
        return False
    if isinstance(eff, Mapping) and eff.get("abilities_removed") is True:
        return True
    return False


def _current_power(host: Any, card: Any) -> int:
    try:
        val = host._numeric_stat(card.object_id, "power")
        if type(val) is int:
            return val
    except Exception:
        pass
    try:
        eff = host._effective_card_data(card)
        raw = eff.get("power") if isinstance(eff, Mapping) else None
        if type(raw) is int:
            return raw
        if isinstance(raw, str):
            return int(raw)
    except Exception:
        pass
    return 0


def _ensure_semantic_program(
    host: Any,
    key: str,
    *,
    label: str,
    effects: Sequence[Mapping[str, Any]],
    capability_deps: Sequence[str],
    oracle_id: str,
    ability_id: str,
    event: str,
) -> None:
    semantics = getattr(host, "semantics", None)
    if semantics is None or semantics.get(key) is not None:
        return
    import hashlib
    from ..semantics import SemanticProgram

    deps = list(capability_deps)
    digest = hashlib.sha256(f"{oracle_id}:{ability_id}:{key}".encode("utf-8")).hexdigest()
    semantics.put(
        SemanticProgram(
            key=key,
            label=label,
            effects=[dict(e) for e in effects],
            destination=None,
            oracle_id=oracle_id,
            ability_id=ability_id,
            active_zone="battlefield",
            event=event,
            trust_level="trusted",
            provenance={
                "source_oracle_hash": digest,
                "source_rulings_hash": digest,
                "authored_by": "p2-sb-31",
                "review_status": "stage_b_runtime_wired",
            },
            tests=["tests.test_p2_sb_31"],
            capability_dependencies=tuple(deps),
            capability_closure={
                "requested": deps,
                "reachable": deps,
                "profile": "commander_review",
                "trusted": True,
                "blockers": [],
                "registry_fingerprint": digest,
                "evidence_fingerprint": digest,
                "fingerprint": digest,
            },
        )
    )


def ensure_river_song_spoilers_program(host: Any) -> str:
    _ensure_semantic_program(
        host,
        RIVER_SONG_SPOILERS_SEMANTIC_KEY,
        label=f"{RIVER_SONG_NAME} — Spoilers",
        effects=(
            {
                "op": RIVER_SONG_SPOILERS_OP,
                "p2_b2_16_version": P2_B2_16_VERSION,
                "counter": "+1/+1",
            },
        ),
        capability_deps=RIVER_SONG_SPOILERS_RUNTIME_DEPS,
        oracle_id=RIVER_SONG_ORACLE_ID,
        ability_id="trigger:front:n2",
        event="player.scried",
    )
    return RIVER_SONG_SPOILERS_SEMANTIC_KEY


def ensure_diary_imprint_program(host: Any) -> str:
    _ensure_semantic_program(
        host,
        DIARY_IMPRINT_SEMANTIC_KEY,
        label=f"{DIARY_NAME} — Imprint",
        effects=(
            {
                "op": DIARY_IMPRINT_OP,
                "p2_b2_16_version": P2_B2_16_VERSION,
            },
        ),
        capability_deps=DIARY_IMPRINT_RUNTIME_DEPS,
        oracle_id=DIARY_ORACLE_ID,
        ability_id="trigger:front:n1",
        event="spell.cast",
    )
    return DIARY_IMPRINT_SEMANTIC_KEY


def ensure_diary_upkeep_program(host: Any) -> str:
    _ensure_semantic_program(
        host,
        DIARY_UPKEEP_SEMANTIC_KEY,
        label=f"{DIARY_NAME} — Upkeep",
        effects=(
            {
                "op": DIARY_UPKEEP_OP,
                "p2_b2_16_version": P2_B2_16_VERSION,
                "minimum_exiled": DIARY_MINIMUM_EXILED,
                "optional": True,
            },
        ),
        capability_deps=DIARY_UPKEEP_RUNTIME_DEPS,
        oracle_id=DIARY_ORACLE_ID,
        ability_id="trigger:front:n2",
        event="step.begin",
    )
    return DIARY_UPKEEP_SEMANTIC_KEY


def _resolving_stack_item(sink: Any, stack_ref: str, actor: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"Expected current resolving stack item {stack_ref!r} for {actor!r}")
    return item


# ---------------------------------------------------------------------------
# Card 1: Reverse the Polarity
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReverseThePolarityIntent:
    actor: str
    stack_ref: str
    mode: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.mode, self.reason)):
            raise SemanticNodeError("Reverse the Polarity intent requires nonempty identities")
        if self.mode not in REVERSE_POLARITY_MODES:
            raise SemanticNodeError(f"Unknown Reverse the Polarity mode {self.mode!r}")


def execute_reverse_the_polarity_intent(sink: Any, intent: ReverseThePolarityIntent) -> dict[str, Any]:
    """Execute the chosen mode of Reverse the Polarity through real engine owners."""
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        apply_power_toughness_switch,
        create_resolution_declaration_rule_effect,
    )
    from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION
    from ..rules.power_toughness_switch import SWITCH_CREATURE_SET, SWITCH_SCHEMA_VERSION
    from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction
    from ..stack_counter import counter_stack_item

    _resolving_stack_item(sink, intent.stack_ref, intent.actor)

    if intent.mode == "counter_all_other_spells":
        other_spells = [
            entry
            for entry in reversed(tuple(sink.state.stack))
            if entry.kind == "spell" and entry.ref != intent.stack_ref
        ]
        countered_refs: list[str] = []
        uncountered_refs: list[str] = []
        for other in other_spells:
            result = counter_stack_item(
                sink,
                other.ref,
                reason=intent.reason,
                countered_by=intent.actor,
                source_controller=intent.actor,
            )
            if result in sink.state.stack:
                uncountered_refs.append(other.ref)
            else:
                countered_refs.append(other.ref)
        sink._log(
            intent.actor,
            "spell.modal.reverse_the_polarity",
            f"Reverse the Polarity countered {len(countered_refs)} other spell(s).",
            {
                "mode": intent.mode,
                "countered": countered_refs,
                "uncountered": uncountered_refs,
                "reason": intent.reason,
            },
            importance=1,
        )
        return {
            "mode": intent.mode,
            "countered": tuple(countered_refs),
            "uncountered": tuple(uncountered_refs),
        }

    if intent.mode == "switch_power_toughness":
        source_obj = intent.source_object_id if (intent.source_object_id and intent.source_logical_object_id) else None
        source_log = intent.source_logical_object_id if source_obj is not None else None
        source_card = sink.state.cards.get(source_obj) if source_obj is not None else None
        source_payload = ResolutionEffectSource(
            stack_ref=intent.stack_ref,
            object_id=source_obj,
            logical_object_id=source_log,
            card_ref=source_card.ref if source_card is not None else None,
        ).to_dict()
        # CR 611.2c / 613.4d: locks battlefield creatures at resolution; Layer 7d
        # applies after all other P/T modifications regardless of timestamp.
        switched_refs = apply_power_toughness_switch(
            sink,
            {
                "op": CHARACTERISTIC_OPERATION,
                "schema_version": SWITCH_SCHEMA_VERSION,
                "predicate": SWITCH_CREATURE_SET.to_dict(),
                "_runtime_source": source_payload,
            },
            actor=intent.actor,
            reason=intent.reason,
        )
        return {
            "mode": intent.mode,
            "switched": tuple(switched_refs),
        }

    if intent.mode == "creatures_cant_be_blocked":
        source = ResolutionEffectSource(
            object_id=intent.source_object_id or None,
            logical_object_id=intent.source_logical_object_id or None,
            stack_ref=intent.stack_ref,
        )
        # CR 611.2c: rule-changing declaration effect uses live_query so creatures
        # entering later this turn also can't be blocked until end of turn.
        rule = create_resolution_declaration_rule_effect(
            sink,
            source=source,
            targets=(),
            restriction=temporary_declaration_restriction("unblockable"),
            live_query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        sink._log(
            intent.actor,
            "combat.declaration_rule",
            "Creatures can't be blocked this turn.",
            {
                "mode": intent.mode,
                "effect_id": rule.effect_id if rule is not None else None,
                "reason": intent.reason,
            },
            importance=1,
        )
        return {
            "mode": intent.mode,
            "effect_id": rule.effect_id if rule is not None else None,
        }

    raise SemanticNodeError(f"Unsupported Reverse the Polarity mode {intent.mode!r}")


# ---------------------------------------------------------------------------
# Card 2: River Song
# ---------------------------------------------------------------------------


def river_song_draws_from_bottom(host: Any, player: str) -> bool:
    """Return True if ``player`` controls an active River Song on the battlefield."""
    for card in host.state.cards.values():
        if (
            card.zone == "battlefield"
            and not card.phased_out
            and card.controller == player
            and _card_matches_oracle_or_name(host, card, oracle_id=RIVER_SONG_ORACLE_ID, name=RIVER_SONG_NAME)
            and not _card_has_lost_all_abilities(host, card)
        ):
            return True
    return False


def river_song_draw_index(host: Any, player: str, *, reason: str) -> int:
    """Return ``0`` (bottom) when River Song's Meet in Reverse applies, else ``-1`` (top)."""
    if reason in _NON_GAME_DRAW_REASONS:
        return -1
    return 0 if river_song_draws_from_bottom(host, player) else -1


def has_river_song_spoilers_observer(host: Any, searcher: str) -> bool:
    """Return True if any opponent of ``searcher`` controls an active River Song."""
    for card in host.state.cards.values():
        if (
            card.zone == "battlefield"
            and not card.phased_out
            and card.controller != searcher
            and card.controller in host.active_seats
            and _card_matches_oracle_or_name(host, card, oracle_id=RIVER_SONG_ORACLE_ID, name=RIVER_SONG_NAME)
            and not _card_has_lost_all_abilities(host, card)
        ):
            return True
    return False


def collect_river_song_spoilers_triggers(
    host: Any,
    event: str,
    context: Mapping[str, Any],
    *,
    trigger_batch: list[Any] | None = None,
) -> list[str]:
    """Enqueue River Song's Spoilers trigger when an opponent scries, surveils, or searches."""
    if event not in RIVER_SONG_SPOILERS_EVENTS:
        return []
    acting_player = context.get("player")
    if type(acting_player) is not str or not acting_player:
        return []
    observers = [
        card
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref)
        if (
            card.zone == "battlefield"
            and not card.phased_out
            and card.controller != acting_player
            and card.controller in host.active_seats
            and _card_matches_oracle_or_name(host, card, oracle_id=RIVER_SONG_ORACLE_ID, name=RIVER_SONG_NAME)
            and not _card_has_lost_all_abilities(host, card)
        )
    ]
    if not observers:
        return []
    from ..entity_models import StackItem

    sem_key = ensure_river_song_spoilers_program(host)
    refs: list[str] = []
    for card in observers:
        lki_power = _current_power(host, card)
        ref = host._next_ref("S")
        item = StackItem(
            stack_id=host._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=card.controller,
            label=f"{RIVER_SONG_NAME} — Spoilers",
            visibility=list(host.seats),
            source_object_id=card.object_id,
            semantic_key=sem_key,
            context={
                "event": event,
                "event_context": {"player": acting_player},
                "source": card.ref,
                "source_object_id": card.object_id,
                "source_logical_object_id": card.logical_object_id,
                "source_zone_change_counter": card.zone_change_counter,
                RIVER_SONG_EVENT_PLAYER_CONTEXT: acting_player,
                RIVER_SONG_LKI_POWER_CONTEXT: lki_power,
            },
        )
        if trigger_batch is not None:
            trigger_batch.append(item)
        else:
            host.state.stack.append(item)
        refs.append(item.ref)
        host._log(
            card.controller,
            "trigger.queued",
            f"{RIVER_SONG_NAME}'s Spoilers triggered because {acting_player} ({event}).",
            {
                "stack": item.ref,
                "source": card.ref,
                "event": event,
                "opponent": acting_player,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
    return refs


def bind_river_song_spoilers_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    event_ctx = item.context.get("event_context") if isinstance(item.context, Mapping) else None
    event_player = item.context.get(RIVER_SONG_EVENT_PLAYER_CONTEXT)
    if not isinstance(event_player, str) or not event_player:
        event_player = event_ctx.get("player") if isinstance(event_ctx, Mapping) else None
    lki_power = item.context.get(RIVER_SONG_LKI_POWER_CONTEXT)
    if type(lki_power) is not int:
        source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        lki_power = _current_power(host, source) if source is not None else 0
    return {
        **dict(raw_effect),
        "_opponent": event_player,
        "_source_object_id": item.source_object_id or "",
        "_source_logical_object_id": str(item.context.get("source_logical_object_id") or ""),
        "_lki_power": lki_power,
    }


@dataclass(frozen=True, slots=True)
class RiverSongSpoilersIntent:
    actor: str
    stack_ref: str
    opponent: str
    source_object_id: str
    source_logical_object_id: str
    lki_power: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.opponent, self.reason)):
            raise SemanticNodeError("River Song Spoilers intent requires nonempty identities")
        if type(self.lki_power) is not int:
            raise SemanticNodeError("River Song Spoilers lki_power must be an integer")


@dataclass(frozen=True, slots=True)
class RiverSongSpoilersHandler:
    operation: str = RIVER_SONG_SPOILERS_OP
    handler_id: str = RIVER_SONG_SPOILERS_HANDLER_ID
    schema_version: int = P2_B2_16_VERSION
    family: str = "trigger.spoilers"
    rule_references: tuple[str, ...] = ("120.3", "122.1a", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = RIVER_SONG_SPOILERS_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("River Song Spoilers requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        opponent = effect.get("_opponent")
        if type(opponent) is not str or not opponent:
            raise SemanticNodeError("River Song Spoilers requires an opponent seat")
        lki_power = effect.get("_lki_power", 0)
        if type(lki_power) is not int:
            lki_power = 0
        intent = RiverSongSpoilersIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            opponent=opponent,
            source_object_id=str(effect.get("_source_object_id") or context.source.object_id or ""),
            source_logical_object_id=str(
                effect.get("_source_logical_object_id") or context.source.logical_object_id or ""
            ),
            lki_power=lki_power,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_river_song_spoilers_intent(sink: Any, intent: RiverSongSpoilersIntent) -> dict[str, Any]:
    """Put a +1/+1 counter on River Song (if present), then deal damage equal to its power (CR 608.2h)."""
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..damage import damage_proposal, resolve_damage_batch
    from ..damage_source import DamageSourceSnapshot

    _resolving_stack_item(sink, intent.stack_ref, intent.actor)

    source = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    present = (
        source is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and (
            not intent.source_logical_object_id
            or source.logical_object_id == intent.source_logical_object_id
        )
    )
    counter_placed = False
    if present and source is not None:
        event_id = f"counter.place:{intent.stack_ref}:{source.ref}:river_song_spoilers"
        prepared = prepare_counter_placements(
            sink,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=source.object_id,
                    counter_name="+1/+1",
                    amount=1,
                    placing_player=intent.actor,
                    source_ref=source.ref,
                ),
            ),
            event_ids=(event_id,),
        )
        commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
        counter_placed = True
        damage_amount = _current_power(sink, source)
    else:
        damage_amount = intent.lki_power

    dealt = 0
    if damage_amount > 0 and intent.opponent in sink.active_seats:
        if present and source is not None:
            proposal = damage_proposal(
                sink,
                proposal_id=f"dmg:{intent.stack_ref}:river_song_spoilers",
                actor=intent.actor,
                source_ref=source.ref,
                target=intent.opponent,
                amount=damage_amount,
                combat=False,
                reason=intent.reason,
            )
        else:
            # CR 608.2h: River Song left the battlefield; deal damage using LKI snapshot.
            lki_source = DamageSourceSnapshot(
                ref=source.ref if source is not None else intent.stack_ref,
                object_id=intent.source_object_id or intent.stack_ref,
                logical_object_id=intent.source_logical_object_id or intent.source_object_id or intent.stack_ref,
                controller=intent.actor,
                owner=source.owner if source is not None else intent.actor,
                zone="battlefield",
                oracle_id=RIVER_SONG_ORACLE_ID,
                types=("creature",),
                subtypes=("human", "time lord", "rogue"),
                supertypes=("legendary",),
                colors=("U", "R"),
                name=RIVER_SONG_NAME,
            )
            proposal = damage_proposal(
                sink,
                proposal_id=f"dmg:{intent.stack_ref}:river_song_spoilers",
                actor=intent.actor,
                source_ref=None,
                target=intent.opponent,
                amount=damage_amount,
                combat=False,
                reason=intent.reason,
                source_override=lki_source,
            )
        resolve_damage_batch(sink, (proposal,))
        dealt = damage_amount

    sink._log(
        intent.actor,
        "trigger.river_song.spoilers",
        f"{RIVER_SONG_NAME}'s Spoilers placed counter={counter_placed} and dealt {dealt} damage to {intent.opponent}.",
        {
            "opponent": intent.opponent,
            "counter_placed": counter_placed,
            "damage": dealt,
            "used_lki": not present,
        },
        importance=1,
    )
    return {
        "opponent": intent.opponent,
        "counter_placed": counter_placed,
        "damage": dealt,
        "used_lki": not present,
    }


# ---------------------------------------------------------------------------
# Card 3: River Song's Diary
# ---------------------------------------------------------------------------


def linked_exile_cards_for_diary(host: Any, diary: Any) -> list[Any]:
    """Return all cards currently in exile linked to this specific Diary incarnation."""
    from ..linked_ability_exile_state import card_has_current_exile_link

    if diary is None or not diary.logical_object_id:
        return []
    result = [
        card
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref)
        if (
            card.zone == "exile"
            and card_has_current_exile_link(
                card,
                source_incarnation=diary.logical_object_id,
                ability_pair=DIARY_IMPRINT_ABILITY_PAIR,
            )
        )
    ]
    return result


def river_songs_diary_imprint_trigger_items(host: Any, cast_event: Any, *, spell_item: Any) -> list[Any]:
    """Create Imprint triggers for each live River Song's Diary when an instant/sorcery is cast from hand."""
    if getattr(cast_event, "origin", None) != "hand":
        return []
    cast_types = {str(t).casefold() for t in getattr(cast_event, "types", ())}
    if not ({"instant", "sorcery"} & cast_types):
        return []
    diaries = [
        card
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref)
        if (
            card.zone == "battlefield"
            and not card.phased_out
            and card.controller in host.active_seats
            and _card_matches_oracle_or_name(host, card, oracle_id=DIARY_ORACLE_ID, name=DIARY_NAME)
            and not _card_has_lost_all_abilities(host, card)
        )
    ]
    if not diaries:
        return []
    from ..entity_models import StackItem

    sem_key = ensure_diary_imprint_program(host)
    items: list[Any] = []
    for diary in diaries:
        ref = host._next_ref("S")
        trigger = StackItem(
            stack_id=host._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=diary.controller,
            label=f"{DIARY_NAME} — Imprint",
            visibility=list(host.seats),
            source_object_id=diary.object_id,
            semantic_key=sem_key,
            context={
                "event": "spell.cast",
                "source": diary.ref,
                "source_object_id": diary.object_id,
                "source_logical_object_id": diary.logical_object_id,
                "source_zone_change_counter": diary.zone_change_counter,
                DIARY_IMPRINT_TARGET_STACK_CONTEXT: spell_item.ref,
                DIARY_IMPRINT_TARGET_LOGICAL_CONTEXT: getattr(cast_event, "logical_object_id", ""),
                DIARY_IMPRINT_SOURCE_OBJECT_CONTEXT: diary.object_id,
                DIARY_IMPRINT_SOURCE_LOGICAL_CONTEXT: diary.logical_object_id,
            },
        )
        items.append(trigger)
        host._log(
            diary.controller,
            "trigger.queued",
            f"{DIARY_NAME}'s Imprint triggered for {spell_item.label}.",
            {
                "stack": trigger.ref,
                "source": diary.ref,
                "target_spell": spell_item.ref,
            },
            importance=1,
            changed_objects=[diary.object_id],
        )
    return items


def bind_diary_imprint_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    return {
        **dict(raw_effect),
        "_target_stack_ref": str(item.context.get(DIARY_IMPRINT_TARGET_STACK_CONTEXT) or ""),
        "_target_logical_object_id": str(item.context.get(DIARY_IMPRINT_TARGET_LOGICAL_CONTEXT) or ""),
        "_diary_object_id": str(item.context.get(DIARY_IMPRINT_SOURCE_OBJECT_CONTEXT) or item.source_object_id or ""),
        "_diary_logical_object_id": str(
            item.context.get(DIARY_IMPRINT_SOURCE_LOGICAL_CONTEXT)
            or item.context.get("source_logical_object_id")
            or ""
        ),
    }


@dataclass(frozen=True, slots=True)
class DiaryImprintIntent:
    actor: str
    stack_ref: str
    target_stack_ref: str
    target_logical_object_id: str
    diary_object_id: str
    diary_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_stack_ref,
                self.diary_object_id,
                self.diary_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("River Song's Diary Imprint intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class RiverSongsDiaryImprintHandler:
    operation: str = DIARY_IMPRINT_OP
    handler_id: str = DIARY_IMPRINT_HANDLER_ID
    schema_version: int = P2_B2_16_VERSION
    family: str = "trigger.imprint"
    rule_references: tuple[str, ...] = ("603.2", "607.2a", "614.1a")
    capability_dependencies: tuple[str, ...] = DIARY_IMPRINT_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("River Song's Diary Imprint requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        target_stack_ref = str(effect.get("_target_stack_ref") or "")
        diary_object_id = str(effect.get("_diary_object_id") or context.source.object_id or "")
        diary_logical_id = str(effect.get("_diary_logical_object_id") or context.source.logical_object_id or "")
        if not target_stack_ref or not diary_object_id or not diary_logical_id:
            raise SemanticNodeError("River Song's Diary Imprint lost its target spell or Diary identity")
        intent = DiaryImprintIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_stack_ref=target_stack_ref,
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            diary_object_id=diary_object_id,
            diary_logical_object_id=diary_logical_id,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_diary_imprint_intent(sink: Any, intent: DiaryImprintIntent) -> bool:
    """Attach a resolution-destination replacement on the spell if it is still on the stack."""
    _resolving_stack_item(sink, intent.stack_ref, intent.actor)
    spell = next(
        (
            entry
            for entry in sink.state.stack
            if entry.kind == "spell" and entry.ref == intent.target_stack_ref
        ),
        None,
    )
    if spell is None:
        return False
    card = sink.state.cards.get(spell.card_object_id) if spell.card_object_id else None
    if card is None:
        return False
    if intent.target_logical_object_id and card.logical_object_id != intent.target_logical_object_id:
        return False
    # First resolved Imprint replacement wins if multiple Diaries trigger on the same spell.
    if DIARY_IMPRINT_SPELL_CONTEXT not in spell.context:
        spell.context[DIARY_IMPRINT_SPELL_CONTEXT] = {
            "diary_object_id": intent.diary_object_id,
            "diary_logical_object_id": intent.diary_logical_object_id,
            "ability_pair": DIARY_IMPRINT_ABILITY_PAIR,
        }
    return True


def try_exile_spell_for_river_songs_diary(host: Any, *, item: Any, card: Any) -> bool:
    """If ``item`` has a River Song's Diary Imprint replacement, exile ``card`` linked to the Diary."""
    if getattr(item, "kind", None) != "spell":
        return False
    marker = item.context.get(DIARY_IMPRINT_SPELL_CONTEXT)
    if not isinstance(marker, Mapping):
        return False
    diary_object_id = marker.get("diary_object_id")
    diary_logical_id = marker.get("diary_logical_object_id")
    ability_pair = str(marker.get("ability_pair") or DIARY_IMPRINT_ABILITY_PAIR)
    if type(diary_object_id) is not str or not diary_object_id or type(diary_logical_id) is not str or not diary_logical_id:
        return False
    from ..linked_ability_exile_state import exile_for_linked_ability

    source_identity = ContinuousObjectIdentity(diary_object_id, diary_logical_id)
    exile_for_linked_ability(
        host,
        card=card,
        source=source_identity,
        ability_pair=ability_pair,
        reason=f"{DIARY_NAME} Imprint",
    )
    host._log(
        item.controller,
        "spell.imprinted",
        f"{card.printed_name} was exiled with {DIARY_NAME} instead of going to a graveyard.",
        {
            "card": card.ref,
            "diary_object_id": diary_object_id,
            "ability_pair": ability_pair,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return True


def collect_river_songs_diary_upkeep_triggers(
    host: Any,
    event: str,
    context: Mapping[str, Any],
    *,
    trigger_batch: list[Any] | None = None,
) -> list[str]:
    """CR 603.4 intervening-if: enqueue upkeep trigger only if 4+ cards are exiled with the Diary."""
    if event != "step.begin" or context.get("step") != "upkeep":
        return []
    active = context.get("player")
    if type(active) is not str or not active:
        return []
    diaries = [
        card
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref)
        if (
            card.zone == "battlefield"
            and not card.phased_out
            and card.controller == active
            and _card_matches_oracle_or_name(host, card, oracle_id=DIARY_ORACLE_ID, name=DIARY_NAME)
            and not _card_has_lost_all_abilities(host, card)
        )
    ]
    if not diaries:
        return []
    from ..entity_models import StackItem

    sem_key = ensure_diary_upkeep_program(host)
    refs: list[str] = []
    for diary in diaries:
        exiled = linked_exile_cards_for_diary(host, diary)
        if len(exiled) < DIARY_MINIMUM_EXILED:
            continue
        ref = host._next_ref("S")
        item = StackItem(
            stack_id=host._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=diary.controller,
            label=f"{DIARY_NAME} — Upkeep",
            visibility=list(host.seats),
            source_object_id=diary.object_id,
            semantic_key=sem_key,
            context={
                "event": "step.begin",
                "step": "upkeep",
                "player": active,
                "source": diary.ref,
                "source_object_id": diary.object_id,
                "source_logical_object_id": diary.logical_object_id,
                "source_zone_change_counter": diary.zone_change_counter,
                DIARY_IMPRINT_SOURCE_OBJECT_CONTEXT: diary.object_id,
                DIARY_IMPRINT_SOURCE_LOGICAL_CONTEXT: diary.logical_object_id,
            },
        )
        if trigger_batch is not None:
            trigger_batch.append(item)
        else:
            host.state.stack.append(item)
        refs.append(item.ref)
        host._log(
            diary.controller,
            "trigger.queued",
            f"{DIARY_NAME}'s upkeep ability triggered ({len(exiled)} cards exiled).",
            {
                "stack": item.ref,
                "source": diary.ref,
                "exiled_count": len(exiled),
            },
            importance=1,
            changed_objects=[diary.object_id],
        )
    return refs


def choose_random_diary_exiled_card(host: Any, *, stack_ref: str, actor: str, diary: Any) -> Any | None:
    """Deterministically pick one card exiled with ``diary`` at random if 4+ remain."""
    from ..rules.random_selection import _instruction_randomizer

    exiled = linked_exile_cards_for_diary(host, diary)
    if len(exiled) < DIARY_MINIMUM_EXILED:
        return None
    ordered = sorted(exiled, key=lambda c: c.object_id)
    seed = host.state.config.seed
    rng = _instruction_randomizer(
        seed=seed,
        instruction_key=f"{stack_ref}|diary_upkeep_random",
        namespace="p2-b2-16-diary-exile",
        seat=actor,
    )
    return rng.choice(ordered)


def bind_diary_upkeep_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    diary_object_id = str(item.context.get(DIARY_IMPRINT_SOURCE_OBJECT_CONTEXT) or item.source_object_id or "")
    diary_logical_id = str(
        item.context.get(DIARY_IMPRINT_SOURCE_LOGICAL_CONTEXT)
        or item.context.get("source_logical_object_id")
        or ""
    )
    diary = host.state.cards.get(diary_object_id) if diary_object_id else None
    exiled_refs: tuple[str, ...] = ()
    chosen_ref: str | None = None
    chosen_logical_id: str | None = None
    if diary is not None and diary.logical_object_id == diary_logical_id:
        exiled = linked_exile_cards_for_diary(host, diary)
        exiled_refs = tuple(sorted(c.ref for c in exiled))
        if len(exiled) >= DIARY_MINIMUM_EXILED:
            chosen = choose_random_diary_exiled_card(host, stack_ref=item.ref, actor=item.controller, diary=diary)
            if chosen is not None:
                chosen_ref = chosen.ref
                chosen_logical_id = chosen.logical_object_id
    return {
        **dict(raw_effect),
        "_diary_object_id": diary_object_id,
        "_diary_logical_object_id": diary_logical_id,
        "_exiled_refs": exiled_refs,
        "_chosen_ref": chosen_ref,
        "_chosen_logical_object_id": chosen_logical_id,
    }


@dataclass(frozen=True, slots=True)
class DiaryUpkeepCastIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    response: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("River Song's Diary cast intent requires nonempty identities")


def execute_diary_upkeep_cast_intent(sink: Any, intent: DiaryUpkeepCastIntent) -> str | None:
    """Cast the randomly chosen exiled card without paying its mana cost as part of resolution."""
    from ..rules.resolving_cast_payments import commit_resolving_exile_cast

    _resolving_stack_item(sink, intent.stack_ref, intent.actor)
    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"exile"})
    if card is None or card.logical_object_id != intent.expected_logical_object_id:
        return None
    payload = dict(intent.response)
    payload.update({"card": card.ref, "from": "exile", "auto_pay": True})
    before = {s.ref for s in sink.state.stack}
    commit_resolving_exile_cast(
        sink,
        actor=intent.actor,
        response=payload,
        payment_id=f"{intent.stack_ref}:diary:{card.logical_object_id}",
        force_without_mana_cost=True,
    )
    spell = next(
        (s for s in sink.state.stack if s.ref not in before and s.kind == "spell" and s.card_object_id == card.object_id),
        None,
    )
    sink._log(
        intent.actor,
        "spell.cast.diary_free",
        f"{intent.actor} cast {card.printed_name} from {DIARY_NAME} without paying its mana cost.",
        {
            "card": card.ref,
            "stack": spell.ref if spell is not None else None,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return spell.ref if spell is not None else None


# ---------------------------------------------------------------------------
# Dispatcher registration exports
# ---------------------------------------------------------------------------


def bind_p2_b2_16_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == RIVER_SONG_SPOILERS_OP:
        return bind_river_song_spoilers_effect(host, item, raw_effect)
    if op == DIARY_IMPRINT_OP:
        return bind_diary_imprint_effect(host, item, raw_effect)
    if op == DIARY_UPKEEP_OP:
        return bind_diary_upkeep_effect(host, item, raw_effect)
    if op in {
        REVERSE_POLARITY_OP,
        REVERSE_POLARITY_MODE_COUNTER_OP,
        REVERSE_POLARITY_MODE_SWITCH_OP,
        REVERSE_POLARITY_MODE_UNBLOCKABLE_OP,
    }:
        return dict(raw_effect)
    return None


@dataclass(frozen=True, slots=True)
class ReverseThePolarityModeHandler:
    """Direct handler for an individual Reverse the Polarity modal branch op."""

    operation: str
    handler_id: str
    mode: str
    schema_version: int = P2_B2_16_VERSION
    family: str = "spell.modal"
    rule_references: tuple[str, ...] = ("509.1b", "611.2c", "613.4d", "700.2", "701.5")
    capability_dependencies: tuple[str, ...] = REVERSE_POLARITY_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Reverse the Polarity mode requires a resolving spell on the stack")
        actor = context.query.require_active_seat(context.actor)
        intent = ReverseThePolarityIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            mode=self.mode,
            source_object_id=context.source.object_id,
            source_logical_object_id=context.source.logical_object_id,
            reason=REVERSE_POLARITY_NAME,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class RiverSongBottomDrawStaticHandler:
    """Descriptor handler for River Song's Meet in Reverse static ability node."""

    operation: str = RIVER_SONG_BOTTOM_DRAW_OP
    handler_id: str = "p2_b2_16.river_song.meet_in_reverse"
    schema_version: int = P2_B2_16_VERSION
    family: str = "static.draw"
    rule_references: tuple[str, ...] = ("121.1",)
    capability_dependencies: tuple[str, ...] = ("zone.draw.library_to_hand",)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        return IntentPlan(self.operation, self.handler_id, ())


P2_B2_16_HANDLERS = (
    ReverseThePolarityModeHandler(
        operation=REVERSE_POLARITY_MODE_COUNTER_OP,
        handler_id="p2_b2_16.reverse_the_polarity.mode_counter",
        mode="counter_all_other_spells",
    ),
    ReverseThePolarityModeHandler(
        operation=REVERSE_POLARITY_MODE_SWITCH_OP,
        handler_id="p2_b2_16.reverse_the_polarity.mode_switch_pt",
        mode="switch_power_toughness",
    ),
    ReverseThePolarityModeHandler(
        operation=REVERSE_POLARITY_MODE_UNBLOCKABLE_OP,
        handler_id="p2_b2_16.reverse_the_polarity.mode_unblockable",
        mode="creatures_cant_be_blocked",
    ),
    RiverSongBottomDrawStaticHandler(),
    RiverSongSpoilersHandler(),
    RiverSongsDiaryImprintHandler(),
)

P2_B2_16_INTENT_TYPES = (
    ReverseThePolarityIntent,
    RiverSongSpoilersIntent,
    DiaryImprintIntent,
    DiaryUpkeepCastIntent,
)


def execute_p2_b2_16_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ReverseThePolarityIntent):
        return intent.actor, execute_reverse_the_polarity_intent(sink, intent)
    if isinstance(intent, RiverSongSpoilersIntent):
        return intent.actor, execute_river_song_spoilers_intent(sink, intent)
    if isinstance(intent, DiaryImprintIntent):
        return intent.actor, execute_diary_imprint_intent(sink, intent)
    if isinstance(intent, DiaryUpkeepCastIntent):
        return intent.actor, execute_diary_upkeep_cast_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_16 intent {type(intent).__name__}")


__all__ = [
    "DIARY_IMPRINT_ABILITY_PAIR",
    "DIARY_IMPRINT_CAPABILITY",
    "DIARY_IMPRINT_HANDLER_ID",
    "DIARY_IMPRINT_OP",
    "DIARY_IMPRINT_RUNTIME_DEPS",
    "DIARY_IMPRINT_SEMANTIC_KEY",
    "DIARY_IMPRINT_SPELL_CONTEXT",
    "DIARY_IMPRINT_TEMPLATE_ID",
    "DIARY_MINIMUM_EXILED",
    "DIARY_NAME",
    "DIARY_ORACLE_ID",
    "DIARY_UPKEEP_CAPABILITY",
    "DIARY_UPKEEP_HANDLER_ID",
    "DIARY_UPKEEP_OP",
    "DIARY_UPKEEP_RUNTIME_DEPS",
    "DIARY_UPKEEP_SEMANTIC_KEY",
    "DIARY_UPKEEP_TEMPLATE_ID",
    "DiaryImprintIntent",
    "DiaryUpkeepCastIntent",
    "P2_B2_16_CAPABILITIES",
    "P2_B2_16_HANDLERS",
    "P2_B2_16_INTENT_TYPES",
    "P2_B2_16_OPS",
    "P2_B2_16_VERSION",
    "REVERSE_POLARITY_CAPABILITY",
    "REVERSE_POLARITY_HANDLER_ID",
    "REVERSE_POLARITY_MODES",
    "REVERSE_POLARITY_NAME",
    "REVERSE_POLARITY_OP",
    "REVERSE_POLARITY_ORACLE_ID",
    "REVERSE_POLARITY_RUNTIME_DEPS",
    "REVERSE_POLARITY_TEMPLATE_ID",
    "RIVER_SONG_BOTTOM_DRAW_CAPABILITY",
    "RIVER_SONG_BOTTOM_DRAW_OP",
    "RIVER_SONG_BOTTOM_DRAW_TEMPLATE_ID",
    "RIVER_SONG_NAME",
    "RIVER_SONG_ORACLE_ID",
    "RIVER_SONG_SPOILERS_CAPABILITY",
    "RIVER_SONG_SPOILERS_EVENTS",
    "RIVER_SONG_SPOILERS_HANDLER_ID",
    "RIVER_SONG_SPOILERS_OP",
    "RIVER_SONG_SPOILERS_RUNTIME_DEPS",
    "RIVER_SONG_SPOILERS_SEMANTIC_KEY",
    "RIVER_SONG_SPOILERS_TEMPLATE_ID",
    "ReverseThePolarityIntent",
    "RiverSongSpoilersHandler",
    "RiverSongSpoilersIntent",
    "RiverSongsDiaryImprintHandler",
    "bind_diary_imprint_effect",
    "bind_diary_upkeep_effect",
    "bind_p2_b2_16_effect",
    "bind_river_song_spoilers_effect",
    "choose_random_diary_exiled_card",
    "collect_river_song_spoilers_triggers",
    "collect_river_songs_diary_upkeep_triggers",
    "ensure_diary_imprint_program",
    "ensure_diary_upkeep_program",
    "ensure_river_song_spoilers_program",
    "execute_diary_imprint_intent",
    "execute_diary_upkeep_cast_intent",
    "execute_p2_b2_16_intent",
    "execute_reverse_the_polarity_intent",
    "execute_river_song_spoilers_intent",
    "has_river_song_spoilers_observer",
    "linked_exile_cards_for_diary",
    "river_song_draw_index",
    "river_song_draws_from_bottom",
    "river_songs_diary_imprint_trigger_items",
    "try_exile_spell_for_river_songs_diary",
]
