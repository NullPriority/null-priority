"""Stage B real runtime handlers, bindings, and intents for P2 Batch 1 ``p2-sb-08`` (``p2-b1-14``).

Cards covered (``activation.crew`` Vehicles):
1. The Prydwen, Steel Flagship (``f6ea8085-5ba9-43b6-994d-04be35c5793b``, PIP)
   - Node 1: Whenever another nontoken artifact you control enters, create a 2/2 white
     Human Knight creature token with "This token gets +2/+2 as long as an artifact
     entered the battlefield under your control this turn."
2. Foreboding Steamboat (``d97a0e41-9dd7-4466-afb7-3d8bd6cd0eed``, MKC)
   - Node 0: When this Vehicle enters, each player chooses two nontoken, non-Vehicle
     creatures they control. Exile them until this Vehicle leaves the battlefield.
   - Node 1: Whenever this Vehicle attacks, put a card exiled with it into its owner's
     graveyard. If you do, investigate.
3. Cybership (``9c6ac895-0644-47ea-8a40-8f35cbbeba42``, WHO)
   - Node 1: Whenever this Vehicle deals combat damage to a player, put the top two
     cards of that player's library onto the battlefield face down under your control.
     They're 2/2 Cyberman artifact creatures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

PRYDWEN_NAME = "The Prydwen, Steel Flagship"
PRYDWEN_ORACLE_ID = "f6ea8085-5ba9-43b6-994d-04be35c5793b"
PRYDWEN_TEMPLATE_ID = "p2-b1-14-prydwen-artifact-enter-knight-token-v1"
PRYDWEN_CAPABILITY = "trigger.artifact_enter.create_conditional_buff_knight_token"
PRYDWEN_OP = "p2_b1_14_prydwen_knight_token"
PRYDWEN_HANDLER_ID = "p2.b1_14.prydwen-knight-token.v1"
PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY = "p2_b1_14:prydwen_knight_artifact_etb_buff:v1"
PRYDWEN_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "continuous.characteristics.fixed_public_state",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

STEAMBOAT_NAME = "Foreboding Steamboat"
STEAMBOAT_ORACLE_ID = "d97a0e41-9dd7-4466-afb7-3d8bd6cd0eed"
STEAMBOAT_ETB_TEMPLATE_ID = "p2-b1-14-steamboat-etb-exile-two-per-player-v1"
STEAMBOAT_ETB_CAPABILITY = "trigger.etb.each_player_exile_two_nontoken_nonvehicle_until_leaves"
STEAMBOAT_ETB_OP = "p2_b1_14_steamboat_etb_exile"
STEAMBOAT_ETB_HANDLER_ID = "choice.p2_b1_14.steamboat-etb-exile.v1"
STEAMBOAT_ETB_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.exile_until_source_departure.fixed",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

STEAMBOAT_ATTACK_TEMPLATE_ID = "p2-b1-14-steamboat-attack-exiled-to-gy-investigate-v1"
STEAMBOAT_ATTACK_CAPABILITY = "trigger.attack.linked_exile_to_graveyard_investigate"
STEAMBOAT_ATTACK_OP = "p2_b1_14_steamboat_attack_process_exiled"
STEAMBOAT_ATTACK_HANDLER_ID = "choice.p2_b1_14.steamboat-attack-process-exiled.v1"
STEAMBOAT_ATTACK_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.exile_until_source_departure.fixed",
    "keyword_action.investigate.fixed",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

CYBERSHIP_NAME = "Cybership"
CYBERSHIP_ORACLE_ID = "9c6ac895-0644-47ea-8a40-8f35cbbeba42"
CYBERSHIP_TEMPLATE_ID = "p2-b1-14-cybership-combat-damage-cybermen-v1"
CYBERSHIP_CAPABILITY = "trigger.combat_damage_player.top_two_face_down_cybermen"
CYBERSHIP_OP = "p2_b1_14_cybership_combat_damage_cybermen"
CYBERSHIP_HANDLER_ID = "p2.b1_14.cybership-combat-damage-cybermen.v1"
CYBERSHIP_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)
CYBERSHIP_EFFECT_PREFIX = "cybership-cyberman:"

P2_B1_14_CAPABILITIES: tuple[str, ...] = (
    PRYDWEN_CAPABILITY,
    STEAMBOAT_ETB_CAPABILITY,
    STEAMBOAT_ATTACK_CAPABILITY,
    CYBERSHIP_CAPABILITY,
)

P2_B1_14_ORACLE_IDS: dict[str, str] = {
    PRYDWEN_NAME: PRYDWEN_ORACLE_ID,
    STEAMBOAT_NAME: STEAMBOAT_ORACLE_ID,
    CYBERSHIP_NAME: CYBERSHIP_ORACLE_ID,
}

# ---------------------------------------------------------------------------
# 1. The Prydwen, Steel Flagship — Knight token with dynamic +2/+2 static ability
# ---------------------------------------------------------------------------

PRYDWEN_KNIGHT_TEXT = (
    'This token gets +2/+2 as long as an artifact entered the battlefield under your control this turn.'
)


def prydwen_knight_static_program() -> Any:
    """Build the trusted static CardProgram for The Prydwen's Human Knight token.

    Evaluated dynamically in Layer 7c via ``FixedPublicStateCharacteristicsHandler``
    against the token's *current* controller using ``turn_history``
    (``permanent_entered`` with ``"artifact"`` in ``types``).
    """
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
        FixedPublicStateConditionKind,
        FixedPublicStateConditionSpec,
        FixedPublicStateFact,
    )
    from ..semantics import SemanticProgram

    condition = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        amount=1,
        fact=FixedPublicStateFact.CONTROLLER_ARTIFACTS_ENTERED_THIS_TURN,
        schema_version=4,
    ).to_dict()
    handler = {
        "handler_id": FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "source_condition": condition,
        "target": {
            "kind": "source",
            "target_controller": None,
            "predicate": None,
            "exclude_source": False,
            "types_all": [],
        },
        "modifier": {
            "add_abilities": [],
            "power": 2,
            "toughness": 2,
        },
    }
    import hashlib
    from ..rules.capabilities import load_default_capability_registry

    caps = ("continuous.characteristics.fixed_public_state",)
    closure = load_default_capability_registry().closure(caps, profile="commander_review").to_dict()
    oracle_hash = hashlib.sha256(PRYDWEN_KNIGHT_TEXT.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(
        b"2024-03-08: Once an artifact enters the battlefield under your control in a given turn, "
        b"it doesn't matter what happens to it later."
    ).hexdigest()
    return SemanticProgram(
        key=PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY,
        label="Human Knight Token +2/+2 if an artifact entered this turn",
        effects=(),
        destination=None,
        requires_arbiter=False,
        oracle_id="token:p2-b1-14:prydwen-human-knight",
        ability_id="static:prydwen-knight-buff",
        active_zone="battlefield",
        event="characteristics.evaluate",
        handlers=(handler,),
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b1-14",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_08.P2Sb08PrydwenEngineTests.test_prydwen_artifact_etb_creates_buffed_knight_and_persists_after_artifact_leaves",
            "tests.test_p2_sb_08.P2Sb08PrydwenEngineTests.test_prydwen_knight_resets_next_turn_and_tracks_new_controller",
        ),
        coverage=("p2-b1-14", "cr-613-layer-7c", "ability_fragments_v1"),
        capability_dependencies=caps,
        capability_closure=closure,
        trust_level="trusted",
    )


def ensure_prydwen_knight_static_program(semantics: Any) -> str:
    """Idempotently register the Prydwen Knight static CardProgram."""
    if semantics.get(PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY) is None:
        semantics.put(prydwen_knight_static_program())
    return PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY


def _prydwen_token_characteristics() -> dict[str, Any]:
    from ..ability_fragments import StaticComponentSpec, ability_fragment_to_dict

    return {
        "type_line": "Token Creature — Human Knight",
        "colors": ["W"],
        "power": "2",
        "toughness": "2",
        "keywords": [],
        "oracle_text": PRYDWEN_KNIGHT_TEXT,
        "ability_fragments": [
            ability_fragment_to_dict(
                StaticComponentSpec(PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY)
            )
        ],
    }


def bind_prydwen_knight_token(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Prydwen's artifact-entry trigger to its resolving stack trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Prydwen trigger requires a resolving triggered ability")
    if item.context.get("event") != "artifact.enter":
        raise ValueError("The Prydwen trigger requires an artifact.enter occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class PrydwenKnightTokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("The Prydwen Knight token intent requires nonempty identities")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("The Prydwen Knight token quantity must be a positive integer")


@dataclass(frozen=True, slots=True)
class PrydwenKnightTokenHandler:
    operation: str = PRYDWEN_OP
    handler_id: str = PRYDWEN_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "603.2", "613.4c")
    capability_dependencies: tuple[str, ...] = PRYDWEN_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Prydwen Knight token requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("The Prydwen Knight token quantity must be a positive integer")
        name = str(effect.get("name") or "Human Knight Token")
        intent = PrydwenKnightTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_prydwen_knight_token_intent(sink: Any, intent: PrydwenKnightTokenIntent) -> tuple[str, ...]:
    """Create The Prydwen's 2/2 Human Knight token with its dynamic artifact-ETB static ability."""
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("The Prydwen Knight token requires its current resolving stack trigger")

    ensure_prydwen_knight_static_program(sink.semantics)
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=_prydwen_token_characteristics(),
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 2. Foreboding Steamboat — ETB APNAP exile until leaves + Attack GY/investigate
# ---------------------------------------------------------------------------


def _apnap_seat_order(host: Any) -> tuple[str, ...]:
    """Return active seats starting with the active player in turn order (CR 101.4)."""
    active = tuple(host.active_seats)
    turn_order = tuple(s for s in host.state.turn_order if s in active)
    if not turn_order:
        return active
    current = host.state.active_player
    if current in turn_order:
        idx = turn_order.index(current)
        return turn_order[idx:] + turn_order[:idx]
    return turn_order


def _source_identity_for_item(host: Any, item: Any) -> tuple[str, str, str]:
    """Resolve (object_id, logical_object_id, card_ref) for a resolving trigger's source."""
    source_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    if type(source_oid) is not str or not source_oid:
        source_ref = item.context.get("source") if isinstance(item.context, Mapping) else None
        if isinstance(source_ref, str) and source_ref:
            found = next((c for c in host.state.cards.values() if c.ref == source_ref), None)
            if found is not None:
                source_oid = found.object_id
    if type(source_oid) is not str or not source_oid:
        raise ValueError("Foreboding Steamboat trigger requires source object identity")
    card = host.state.cards.get(source_oid)
    logical = (
        getattr(item, "source_logical_object_id", None)
        or (item.context.get("source_logical_object_id") if isinstance(item.context, Mapping) else None)
        or (card.logical_object_id if card is not None else None)
    )
    ref = card.ref if card is not None else (item.context.get("source") or source_oid)
    if type(logical) is not str or not logical:
        raise ValueError("Foreboding Steamboat trigger requires source logical identity")
    return source_oid, logical, str(ref)


def _steamboat_linked_exiled_cards(host: Any, source_oid: str, source_logical: str) -> list[Any]:
    """Return current exiled cards linked to this exact Foreboding Steamboat incarnation."""
    from ..conditional_exile_model import (
        conditional_return_objects,
        source_conditional_bindings,
    )
    from ..continuous_effect_model import ContinuousObjectIdentity

    source = host.state.cards.get(source_oid)
    if source is None or source.logical_object_id != source_logical:
        return []
    identity = ContinuousObjectIdentity(source_oid, source_logical)
    result: list[Any] = []
    seen: set[str] = set()
    for binding in source_conditional_bindings(source):
        if binding.source != identity:
            continue
        for exiled in conditional_return_objects(binding, host.state.cards):
            if exiled.zone == "exile" and exiled.object_id not in seen:
                seen.add(exiled.object_id)
                result.append(exiled)
    return result


def bind_steamboat_etb_exile(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Foreboding Steamboat's ETB trigger to its source incarnation and APNAP turn order."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Foreboding Steamboat ETB trigger requires a resolving triggered ability")
    # Preserve already-bound continuation state when APNAP steps advance via prepend_effects.
    if "_remaining_seats" in raw_effect or "_chosen_so_far" in raw_effect:
        return dict(raw_effect)
    source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
    max_per_player = raw_effect.get("max_per_player", 2)
    if type(max_per_player) is not int or max_per_player < 1:
        raise ValueError("Foreboding Steamboat max_per_player must be a positive integer")
    apnap = _apnap_seat_order(host)
    return {
        "op": STEAMBOAT_ETB_OP,
        "p2_b1_14_version": 1,
        "player": apnap[0] if apnap else item.controller,
        "_controller": item.controller,
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "source_ref": source_ref,
        "stack_ref": item.ref,
        "max_per_player": max_per_player,
        "seat_order": list(apnap),
    }


def bind_steamboat_attack_process_exiled(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Foreboding Steamboat's attack trigger to its currently linked exiled cards."""
    del raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Foreboding Steamboat attack trigger requires a resolving triggered ability")
    source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
    linked = _steamboat_linked_exiled_cards(host, source_oid, source_logical)
    candidates = [
        [card.ref, card.logical_object_id, card.owner]
        for card in sorted(linked, key=lambda c: c.ref)
    ]
    return {
        "op": STEAMBOAT_ATTACK_OP,
        "p2_b1_14_version": 1,
        "player": item.controller,
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "source_ref": source_ref,
        "stack_ref": item.ref,
        "candidates": candidates,
    }


@dataclass(frozen=True, slots=True)
class SteamboatEtbExileIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_entries: tuple[tuple[str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.source_object_id, self.source_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Foreboding Steamboat ETB exile intent requires nonempty identities")
        seen: set[str] = set()
        for entry in self.chosen_entries:
            if (
                not isinstance(entry, tuple)
                or len(entry) != 2
                or any(type(v) is not str or not v for v in entry)
                or entry[0] in seen
            ):
                raise SemanticNodeError("Foreboding Steamboat chosen entries must be distinct (ref, logical_id) pairs")
            seen.add(entry[0])


def execute_steamboat_etb_exile_intent(sink: Any, intent: SteamboatEtbExileIntent) -> tuple[str, ...]:
    """Simultaneously exile all chosen creatures linked to Steamboat (CR 610.3).

    Per Scryfall ruling (2024-02-02): if Foreboding Steamboat leaves the battlefield
    before this ability resolves, the chosen creatures are NOT exiled at all.
    """
    from ..conditional_exile_model import ConditionalExileBinding, conditional_source_remains
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..linked_exile_return_model import ExiledObjectIdentity
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    source_identity = ContinuousObjectIdentity(intent.source_object_id, intent.source_logical_object_id)
    if not conditional_source_remains(source_identity, sink.state.cards):
        return ()

    if not intent.chosen_entries:
        return ()

    to_exile: list[Any] = []
    for ref, expected_logical in intent.chosen_entries:
        card = sink._resolve_object(intent.actor, ref, zones={"battlefield"})
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.logical_object_id != expected_logical
        ):
            continue
        to_exile.append(card)

    if not to_exile:
        return ()

    owner = ZoneTransitionOwner(sink)
    changes = [(card.object_id, "exile") for card in to_exile]
    transition_kinds = {card.object_id: ZoneTransitionKind.ORDINARY for card in to_exile}
    exiling_controllers = {card.object_id: intent.actor for card in to_exile}
    owner.move_cards_simultaneously(
        changes,
        reason=intent.reason,
        transition_kinds=transition_kinds,
        exiling_controllers=exiling_controllers,
    )

    exiled_identities: list[ExiledObjectIdentity] = []
    exiled_refs: list[str] = []
    for card in to_exile:
        current = sink.state.cards.get(card.object_id)
        if current is not None and current.zone == "exile" and not current.is_token:
            exiled_identities.append(
                ExiledObjectIdentity(
                    object_id=current.object_id,
                    ref=current.ref,
                    logical_object_id=current.logical_object_id,
                )
            )
            exiled_refs.append(current.ref)

    if exiled_identities and conditional_source_remains(source_identity, sink.state.cards):
        binding_id = f"{intent.stack_ref}:foreboding-steamboat-exile"
        binding = ConditionalExileBinding(
            binding_id=binding_id,
            source=source_identity,
            objects=tuple(exiled_identities),
            schema_version=1,
        )
        owner.remember_conditional_exile(binding)

    return tuple(exiled_refs)


@dataclass(frozen=True, slots=True)
class SteamboatAttackExileIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    expected_owner: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.expected_owner,
                self.reason,
            )
        ):
            raise SemanticNodeError("Foreboding Steamboat attack exile intent requires nonempty identities")


def execute_steamboat_attack_exile_intent(sink: Any, intent: SteamboatAttackExileIntent) -> dict[str, Any]:
    """Put the chosen card exiled with Steamboat into its owner's graveyard; if done, investigate."""
    from ..fixed_token_production import clue_token_effect
    from ..token_creation import create_tokens
    from .zone_move_intent import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"exile"})
    if (
        card is None
        or card.zone != "exile"
        or card.logical_object_id != intent.expected_logical_object_id
        or card.owner != intent.expected_owner
    ):
        return {"moved_to_graveyard": None, "clues_created": ()}

    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("exile",),
        destination="graveyard",
        reason=intent.reason,
        owned_only=False,
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)

    after = sink.state.cards.get(card.object_id)
    moved_ok = after is not None and after.zone == "graveyard" and after.owner == intent.expected_owner
    if not moved_ok:
        return {"moved_to_graveyard": None, "clues_created": ()}

    clue = clue_token_effect(1)
    clues = create_tokens(
        sink,
        intent.actor,
        name=str(clue["name"]),
        quantity=1,
        tapped=False,
        characteristics=dict(clue["characteristics"]),
        reason=f"{intent.reason} (investigate)",
    )
    return {"moved_to_graveyard": after.ref, "clues_created": tuple(clues)}


# ---------------------------------------------------------------------------
# 3. Cybership — Put top two cards of damaged player's library face down as 2/2 Cybermen
# ---------------------------------------------------------------------------


def bind_cybership_combat_damage(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Cybership's combat-damage trigger to the damaged player."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Cybership combat-damage trigger requires a resolving triggered ability")
    if item.context.get("target_kind") != "player" or not item.context.get("combat"):
        raise ValueError("Cybership trigger requires combat damage dealt to a player")
    damaged_player = item.context.get("player") or item.context.get("target")
    if type(damaged_player) is not str or not damaged_player:
        raise ValueError("Cybership trigger requires a damaged player seat")
    count = raw_effect.get("count", 2)
    if type(count) is not int or count < 1:
        raise ValueError("Cybership count must be a positive integer")
    bound = dict(raw_effect)
    bound["_damaged_player"] = damaged_player
    bound["count"] = count
    bound["_controller"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class CybershipCybermanIntent:
    actor: str
    stack_ref: str
    damaged_player: str
    count: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.damaged_player, self.reason)
        ):
            raise SemanticNodeError("Cybership Cyberman intent requires nonempty identities")
        if type(self.count) is not int or self.count < 1:
            raise SemanticNodeError("Cybership Cyberman count must be a positive integer")


@dataclass(frozen=True, slots=True)
class CybershipCybermanHandler:
    operation: str = CYBERSHIP_OP
    handler_id: str = CYBERSHIP_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.face_down_entry"
    rule_references: tuple[str, ...] = ("510.1", "603.2", "708.2a", "708.9")
    capability_dependencies: tuple[str, ...] = CYBERSHIP_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Cybership Cyberman entry requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        damaged_player = effect.get("_damaged_player")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticNodeError("Cybership Cyberman entry requires a damaged player")
        count = effect.get("count", 2)
        if type(count) is not int or count < 1:
            raise SemanticNodeError("Cybership Cyberman count must be a positive integer")
        intent = CybershipCybermanIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            damaged_player=damaged_player,
            count=count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def expire_cybership_cyberman_effect(state: Any, card: Any) -> bool:
    """Remove Cybership's Layer 4 Cyberman Artifact effect when ``card`` is turned face up."""
    target_id = f"{CYBERSHIP_EFFECT_PREFIX}{card.logical_object_id}"
    effects = state.continuous_effects
    kept = [eff for eff in effects if getattr(eff, "effect_id", None) != target_id]
    if len(kept) == len(effects):
        return False
    state.continuous_effects[:] = kept
    return True


def execute_cybership_cyberman_intent(sink: Any, intent: CybershipCybermanIntent) -> tuple[str, ...]:
    """Put the top ``count`` cards of ``damaged_player``'s library onto the battlefield face down.

    Each enters under ``intent.actor`` as a face-down 2/2 nameless, colorless Cyberman
    artifact creature:
    - Uses ``manifest_entry=True`` so double-faced cards and replacement effects work,
      and ``projection.py`` grants inspection strictly to ``card.controller`` (NOT owner).
    - Removes ``MANIFEST_MARKER`` so non-morph cards cannot be turned face up for mana cost.
    - Adds a Layer 4 ``ContinuousEffect`` granting ``Artifact`` card type and ``Cyberman``
      subtype (removed by ``expire_cybership_cyberman_effect`` if turned face up).
    """
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..manifest import MANIFEST_MARKER
    from ..object_predicate import ObjectQuerySpec
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Cybership Cyberman entry requires its current resolving stack trigger")

    if intent.damaged_player not in sink.state.players:
        return ()

    player_state = sink.state.players[intent.damaged_player]
    library = list(player_state.zones["library"])
    if not library:
        return ()

    top_ids = list(reversed(library[-intent.count:]))
    owner = ZoneTransitionOwner(sink)
    entered_refs: list[str] = []
    for oid in top_ids:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "library" or card.owner != intent.damaged_player:
            continue
        moved = owner.move_card(
            card.object_id,
            "battlefield",
            controller=intent.actor,
            tapped=False,
            manifest_entry=True,
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if moved is None or moved.zone != "battlefield":
            continue
        # Remove MANIFEST_MARKER: Cybership cards are NOT manifested (Scryfall 2023-10-13).
        # Morph/disguise abilities remain usable if present on the face-up card.
        moved.annotations.pop(MANIFEST_MARKER, None)
        effect = ContinuousEffect(
            effect_id=f"{CYBERSHIP_EFFECT_PREFIX}{moved.logical_object_id}",
            source_id=item.source_object_id or intent.stack_ref,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Artifact",), field="card_types"),
                ContinuousOperation("add_types", ("Cyberman",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(moved.object_id, moved.logical_object_id),),
        )
        commit_continuous_effect(sink.state, effect)
        entered_refs.append(moved.ref)
    return tuple(entered_refs)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B1_14_INTENT_TYPES = (
    PrydwenKnightTokenIntent,
    SteamboatEtbExileIntent,
    SteamboatAttackExileIntent,
    CybershipCybermanIntent,
)


def execute_p2_b1_14_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, PrydwenKnightTokenIntent):
        return intent.actor, execute_prydwen_knight_token_intent(sink, intent)
    if isinstance(intent, SteamboatEtbExileIntent):
        return intent.actor, execute_steamboat_etb_exile_intent(sink, intent)
    if isinstance(intent, SteamboatAttackExileIntent):
        return intent.actor, execute_steamboat_attack_exile_intent(sink, intent)
    if isinstance(intent, CybershipCybermanIntent):
        return intent.actor, execute_cybership_cyberman_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_14 intent {type(intent).__name__}")


__all__ = [
    "CYBERSHIP_CAPABILITY",
    "CYBERSHIP_EFFECT_PREFIX",
    "CYBERSHIP_HANDLER_ID",
    "CYBERSHIP_NAME",
    "CYBERSHIP_OP",
    "CYBERSHIP_ORACLE_ID",
    "CYBERSHIP_RUNTIME_DEPS",
    "CYBERSHIP_TEMPLATE_ID",
    "CybershipCybermanHandler",
    "CybershipCybermanIntent",
    "P2_B1_14_CAPABILITIES",
    "P2_B1_14_INTENT_TYPES",
    "P2_B1_14_ORACLE_IDS",
    "PRYDWEN_CAPABILITY",
    "PRYDWEN_HANDLER_ID",
    "PRYDWEN_KNIGHT_STATIC_SEMANTIC_KEY",
    "PRYDWEN_KNIGHT_TEXT",
    "PRYDWEN_NAME",
    "PRYDWEN_OP",
    "PRYDWEN_ORACLE_ID",
    "PRYDWEN_RUNTIME_DEPS",
    "PRYDWEN_TEMPLATE_ID",
    "PrydwenKnightTokenHandler",
    "PrydwenKnightTokenIntent",
    "STEAMBOAT_ATTACK_CAPABILITY",
    "STEAMBOAT_ATTACK_HANDLER_ID",
    "STEAMBOAT_ATTACK_OP",
    "STEAMBOAT_ATTACK_RUNTIME_DEPS",
    "STEAMBOAT_ATTACK_TEMPLATE_ID",
    "STEAMBOAT_ETB_CAPABILITY",
    "STEAMBOAT_ETB_HANDLER_ID",
    "STEAMBOAT_ETB_OP",
    "STEAMBOAT_ETB_RUNTIME_DEPS",
    "STEAMBOAT_ETB_TEMPLATE_ID",
    "STEAMBOAT_NAME",
    "STEAMBOAT_ORACLE_ID",
    "SteamboatAttackExileIntent",
    "SteamboatEtbExileIntent",
    "bind_cybership_combat_damage",
    "bind_prydwen_knight_token",
    "bind_steamboat_attack_process_exiled",
    "bind_steamboat_etb_exile",
    "ensure_prydwen_knight_static_program",
    "execute_cybership_cyberman_intent",
    "execute_p2_b1_14_intent",
    "execute_prydwen_knight_token_intent",
    "execute_steamboat_attack_exile_intent",
    "execute_steamboat_etb_exile_intent",
    "expire_cybership_cyberman_effect",
    "prydwen_knight_static_program",
]
