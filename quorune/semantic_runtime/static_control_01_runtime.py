"""Consolidated P2 Stage B runtime module: static_control_01_runtime.

Bundles: p2_b1_16_runtime, p2_b6_54_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_f2200280 as _card_types
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event


# === p2_b1_16_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

NERD_RAGE_NAME = "Nerd Rage"
NERD_RAGE_ORACLE_ID = "4601e4c7-74bc-44ce-9274-68ba79f8aae1"
NERD_RAGE_TEMPLATE_ID = "p2-b1-16-nerd-rage-granted-abilities-v1"
NERD_RAGE_CAPABILITY = "aura.nerd_rage.grant_no_max_hand_and_attack_buff"
NERD_RAGE_ATTACK_OP = "p2_b1_16_nerd_rage_attack_buff"
NERD_RAGE_ATTACK_HANDLER_ID = "p2.b1_16.nerd-rage-attack-buff.v1"
NERD_RAGE_ATTACK_SEMANTIC_KEY = "p2_b1_16:nerd_rage_attack_buff:v1"
NERD_RAGE_STATIC_SEMANTIC_KEY = f"{NERD_RAGE_ORACLE_ID}:static:front:n3"
NERD_RAGE_RUNTIME_DEPS: tuple[str, ...] = (
    "attachment.aura.simple_object",
    "hand.cleanup.no_maximum",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

OVERENCUMBERED_NAME = "Overencumbered"
OVERENCUMBERED_ORACLE_ID = "54400ec3-f2ab-4cdf-9731-e04281bf7e90"
OVERENCUMBERED_ETB_TEMPLATE_ID = "p2-b1-16-overencumbered-etb-tokens-v1"
OVERENCUMBERED_ETB_CAPABILITY = "aura.overencumbered.etb_clue_food_junk_tokens"
OVERENCUMBERED_ETB_OP = "p2_b1_16_overencumbered_etb_tokens"
OVERENCUMBERED_ETB_HANDLER_ID = "p2.b1_16.overencumbered-etb-tokens.v1"
OVERENCUMBERED_ETB_RUNTIME_DEPS: tuple[str, ...] = (
    "attachment.aura.typed_restriction",
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

OVERENCUMBERED_COMBAT_TEMPLATE_ID = "p2-b1-16-overencumbered-begin-combat-tax-v1"
OVERENCUMBERED_COMBAT_CAPABILITY = "aura.overencumbered.begin_combat_artifact_tax_or_no_attacks"
OVERENCUMBERED_COMBAT_OP = "p2_b1_16_overencumbered_begin_combat_tax"
OVERENCUMBERED_NO_ATTACKS_OP = "p2_b1_16_overencumbered_apply_no_attacks"
OVERENCUMBERED_NO_ATTACKS_HANDLER_ID = "p2.b1_16.overencumbered-apply-no-attacks.v1"
OVERENCUMBERED_COMBAT_HANDLER_ID = "choice.p2_b1_16.overencumbered-begin-combat-tax.v1"
OVERENCUMBERED_COMBAT_RUNTIME_DEPS: tuple[str, ...] = (
    "attachment.aura.typed_restriction",
    "trigger.placement.apnap",
)
OVERENCUMBERED_NO_ATTACKS_STAT = "p2_b1_16_overencumbered_no_attacks"

BIGGER_ON_THE_INSIDE_NAME = "Bigger on the Inside"
BIGGER_ON_THE_INSIDE_ORACLE_ID = "8f351961-69e3-4637-b010-d13f19daca39"
BIGGER_ON_THE_INSIDE_TEMPLATE_ID = "p2-b1-16-bigger-on-the-inside-granted-ability-v1"
BIGGER_ON_THE_INSIDE_CAPABILITY = "aura.bigger_on_the_inside.grant_tap_target_player_mana_and_next_cascade"
BIGGER_ON_THE_INSIDE_OP = "p2_b1_16_bigger_on_the_inside_mana_cascade"
BIGGER_ON_THE_INSIDE_HANDLER_ID = "choice.p2_b1_16.bigger-on-the-inside-color.v1"
BIGGER_ON_THE_INSIDE_ACTIVATED_KEY = "p2_b1_16:bigger_on_the_inside_mana_cascade:v1"
BIGGER_ON_THE_INSIDE_STATIC_SEMANTIC_KEY = f"{BIGGER_ON_THE_INSIDE_ORACLE_ID}:static:front:n2"
BIGGER_ON_THE_INSIDE_ABILITY_PREFIX = "p2_b1_16:bigger_on_the_inside:"
BIGGER_ON_THE_INSIDE_RUNTIME_DEPS: tuple[str, ...] = (
    "attachment.aura.typed_restriction",
    "trigger.keyword.cascade",
    "trigger.placement.apnap",
)
BIGGER_CASCADE_STAT_KEY = "p2_b1_16_next_spell_cascade"
BIGGER_MANA_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")

P2_B1_16_CAPABILITIES: tuple[str, ...] = (
    NERD_RAGE_CAPABILITY,
    OVERENCUMBERED_ETB_CAPABILITY,
    OVERENCUMBERED_COMBAT_CAPABILITY,
    BIGGER_ON_THE_INSIDE_CAPABILITY,
)

P2_B1_16_OPS: frozenset[str] = frozenset({
    NERD_RAGE_ATTACK_OP,
    OVERENCUMBERED_ETB_OP,
    OVERENCUMBERED_COMBAT_OP,
    OVERENCUMBERED_NO_ATTACKS_OP,
    BIGGER_ON_THE_INSIDE_OP,
})

P2_B1_16_ORACLE_IDS: dict[str, str] = {
    NERD_RAGE_NAME: NERD_RAGE_ORACLE_ID,
    OVERENCUMBERED_NAME: OVERENCUMBERED_ORACLE_ID,
    BIGGER_ON_THE_INSIDE_NAME: BIGGER_ON_THE_INSIDE_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Shared helper: verify whether a battlefield Aura has a live trusted program
# ---------------------------------------------------------------------------


def _aura_static_program_is_trusted(host: Any, aura: Any, *, template_id: str, capability: str) -> bool:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    is_trusted = getattr(host, "semantic_program_is_current_trusted", None)
    for program in semantics.programs_for_oracle(aura.oracle_id):
        if program.active_zone != "battlefield" or program.event != "continuous":
            continue
        if capability not in getattr(program, "capability_dependencies", ()):
            continue
        if callable(is_trusted) and not is_trusted(program):
            continue
        return True
    return False


def _live_attached_auras(host: Any, target_card: Any, oracle_id: str, *, template_id: str, capability: str) -> tuple[Any, ...]:
    from ..attachments import current_attached_object_ref

    if target_card is None or target_card.zone != "battlefield" or target_card.phased_out:
        return ()
    cards = host.state.cards
    players = host.state.players
    matched: list[Any] = []
    for aura_id in getattr(target_card, "attachments", ()):
        aura = cards.get(aura_id)
        if aura is None or aura.oracle_id != oracle_id or aura.zone != "battlefield" or aura.phased_out:
            continue
        if current_attached_object_ref(cards, aura, players=players) != target_card.ref:
            continue
        if not _aura_static_program_is_trusted(host, aura, template_id=template_id, capability=capability):
            continue
        matched.append(aura)
    matched.sort(key=lambda c: (c.zone_timestamp, c.ref, c.object_id))
    return tuple(matched)


# ---------------------------------------------------------------------------
# Helper programs for granted abilities (Nerd Rage attack + Bigger activated)
# ---------------------------------------------------------------------------


def _build_closure(caps: tuple[str, ...]) -> dict[str, Any]:
    from ..rules.capabilities import load_default_capability_registry

    reg = load_default_capability_registry()
    available = {row["id"] for row in reg.capabilities()}
    known = tuple(c for c in caps if c in available)
    return reg.closure(known, profile="commander_review").to_dict()


def nerd_rage_attack_program() -> Any:
    from ..semantics import SemanticProgram

    text = 'Whenever this creature attacks, if you have ten or more cards in hand, it gets +10/+10 until end of turn.'
    oracle_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(b"CR 303.4, 603.4, 613.4c").hexdigest()
    caps = NERD_RAGE_RUNTIME_DEPS
    return SemanticProgram(
        key=NERD_RAGE_ATTACK_SEMANTIC_KEY,
        label="Nerd Rage — granted attack trigger (+10/+10 if 10+ cards in hand)",
        effects=({"op": NERD_RAGE_ATTACK_OP, "p2_b1_16_version": 1},),
        destination=None,
        requires_arbiter=False,
        oracle_id=f"granted:{NERD_RAGE_ORACLE_ID}:attack",
        ability_id="triggered:nerd-rage-attack",
        active_zone="battlefield",
        event="creature.attacks",
        handlers=(),
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b1-16",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_11.P2Sb11NerdRageEngineTests.test_nerd_rage_attack_trigger_intervening_if_and_buff",
        ),
        coverage=("p2-b1-16", "cr-603-4-intervening-if", "cr-613-layer-7c"),
        capability_dependencies=caps,
        capability_closure=_build_closure(caps),
        trust_level="trusted",
    )


def bigger_on_the_inside_activated_program() -> Any:
    from ..semantics import SemanticProgram

    text = "{T}: Target player adds two mana of any one color. The next spell they cast this turn has cascade."
    oracle_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(
        b"2023-10-13: As the activated ability resolves, it creates a continuous effect that "
        b"applies to the targeted player's next spell this turn."
    ).hexdigest()
    caps = BIGGER_ON_THE_INSIDE_RUNTIME_DEPS
    return SemanticProgram(
        key=BIGGER_ON_THE_INSIDE_ACTIVATED_KEY,
        label="Bigger on the Inside — granted {T}: target player adds 2 mana & next spell has cascade",
        effects=({"op": BIGGER_ON_THE_INSIDE_OP, "p2_b1_16_version": 1},),
        destination=None,
        requires_arbiter=False,
        oracle_id=f"granted:{BIGGER_ON_THE_INSIDE_ORACLE_ID}:activated",
        ability_id="activated:bigger-on-the-inside",
        active_zone="battlefield",
        event="activate",
        handlers=(),
        target_schema={
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
        },
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b1-16",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_11.P2Sb11BiggerOnTheInsideEngineTests.test_bigger_on_the_inside_mana_and_cascade_resolution",
        ),
        coverage=("p2-b1-16", "cr-605-1a-not-mana-ability", "cr-702-85-cascade"),
        capability_dependencies=caps,
        capability_closure=_build_closure(caps),
        trust_level="trusted",
    )


def nerd_rage_static_program(*, capability_registry: Any | None = None) -> Any:
    """Build the battlefield static SemanticProgram for Nerd Rage (node front:n3)."""
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    reg = capability_registry if capability_registry is not None else load_default_capability_registry()
    text = (
        'Enchanted creature has "You have no maximum hand size" and '
        '"Whenever this creature attacks, if you have ten or more cards in hand, '
        'it gets +10/+10 until end of turn."'
    )
    caps = (NERD_RAGE_CAPABILITY, *NERD_RAGE_RUNTIME_DEPS)
    available = {row["id"] for row in reg.capabilities()}
    closure_caps = caps if all(c in available for c in caps) else NERD_RAGE_RUNTIME_DEPS
    closure = reg.closure(closure_caps, profile="commander_review").to_dict()
    return SemanticProgram(
        key=NERD_RAGE_STATIC_SEMANTIC_KEY,
        label="Nerd Rage — granted no max hand size & intervening-if attack buff",
        effects=(),
        destination=None,
        requires_arbiter=False,
        oracle_id=NERD_RAGE_ORACLE_ID,
        ability_id="front:n3",
        active_zone="battlefield",
        event="continuous",
        handlers=(),
        provenance={
            "source_oracle_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "source_rulings_hash": hashlib.sha256(b"CR 303.4, 109.5, 402.2, 603.4, 613.4c").hexdigest(),
            "authored_by": "p2-b1-16",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_11.P2Sb11NerdRageEngineTests.test_nerd_rage_grants_no_max_hand_size_to_creature_controller",
            "tests.test_p2_sb_11.P2Sb11NerdRageEngineTests.test_nerd_rage_attack_trigger_intervening_if_and_buff",
        ),
        coverage=("p2-b1-16", "cr-303-4-auras", "cr-402-2-maximum-hand-size", "cr-603-4-intervening-if"),
        capability_dependencies=closure_caps,
        capability_closure=closure,
        trust_level="trusted" if closure.get("trusted") else "provisional",
    )


def bigger_on_the_inside_static_program(*, capability_registry: Any | None = None) -> Any:
    """Build the battlefield static SemanticProgram for Bigger on the Inside (node front:n2)."""
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    reg = capability_registry if capability_registry is not None else load_default_capability_registry()
    text = (
        'Enchanted permanent has "{T}: Target player adds two mana of any one color. '
        'The next spell they cast this turn has cascade."'
    )
    caps = (BIGGER_ON_THE_INSIDE_CAPABILITY, *BIGGER_ON_THE_INSIDE_RUNTIME_DEPS)
    available = {row["id"] for row in reg.capabilities()}
    closure_caps = caps if all(c in available for c in caps) else BIGGER_ON_THE_INSIDE_RUNTIME_DEPS
    closure = reg.closure(closure_caps, profile="commander_review").to_dict()
    return SemanticProgram(
        key=BIGGER_ON_THE_INSIDE_STATIC_SEMANTIC_KEY,
        label="Bigger on the Inside — granted {T} mana & next-spell cascade",
        effects=(),
        destination=None,
        requires_arbiter=False,
        oracle_id=BIGGER_ON_THE_INSIDE_ORACLE_ID,
        ability_id="front:n2",
        active_zone="battlefield",
        event="continuous",
        handlers=(),
        provenance={
            "source_oracle_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "source_rulings_hash": hashlib.sha256(
                b"2023-10-13: As the activated ability resolves, it creates a continuous effect "
                b"that applies to the targeted player's next spell this turn."
            ).hexdigest(),
            "authored_by": "p2-b1-16",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_11.P2Sb11BiggerOnTheInsideEngineTests.test_bigger_on_the_inside_mana_and_cascade_resolution",
        ),
        coverage=("p2-b1-16", "cr-303-4-auras", "cr-605-1a-not-mana-ability", "cr-702-85-cascade"),
        capability_dependencies=closure_caps,
        capability_closure=closure,
        trust_level="trusted" if closure.get("trusted") else "provisional",
    )


def ensure_p2_b1_16_programs(semantics: Any, *, capability_registry: Any | None = None) -> None:
    """Idempotently register granted-ability and static Aura SemanticPrograms for p2-b1-16."""
    if semantics.get(NERD_RAGE_ATTACK_SEMANTIC_KEY) is None:
        semantics.put(nerd_rage_attack_program())
    if semantics.get(BIGGER_ON_THE_INSIDE_ACTIVATED_KEY) is None:
        semantics.put(bigger_on_the_inside_activated_program())
    if capability_registry is not None:
        if semantics.get(NERD_RAGE_STATIC_SEMANTIC_KEY) is None:
            semantics.put(nerd_rage_static_program(capability_registry=capability_registry))
        if semantics.get(BIGGER_ON_THE_INSIDE_STATIC_SEMANTIC_KEY) is None:
            semantics.put(bigger_on_the_inside_static_program(capability_registry=capability_registry))


# ---------------------------------------------------------------------------
# 1. Nerd Rage — No maximum hand size + granted intervening-if attack trigger
# ---------------------------------------------------------------------------


def nerd_rage_no_max_hand_size_rules(host: Any, seat: str) -> tuple[tuple[int, Any], ...]:
    """Return ``NoMaximumHandSizeSpec`` rules granted by live Nerd Rage Auras.

    Per CR 303.4 / 109.5, Nerd Rage grants ``"You have no maximum hand size"``
    to the *enchanted creature*, so ``"you"`` refers to that creature's
    current controller (not necessarily Nerd Rage's controller).
    """
    from ..attachments import current_attached_object_ref
    from ..maximum_hand_size import NoMaximumHandSizeSpec

    cards = host.state.cards
    players = host.state.players
    rules: list[tuple[int, Any]] = []
    for aura in cards.values():
        if aura.oracle_id != NERD_RAGE_ORACLE_ID or aura.zone != "battlefield" or aura.phased_out:
            continue
        if not _aura_static_program_is_trusted(
            host,
            aura,
            template_id=NERD_RAGE_TEMPLATE_ID,
            capability=NERD_RAGE_CAPABILITY,
        ):
            continue
        attached_ref = current_attached_object_ref(cards, aura, players=players)
        if not attached_ref:
            continue
        host_card = cards.get(aura.attached_to or "")
        if host_card is None or host_card.zone != "battlefield" or host_card.phased_out:
            continue
        if host_card.controller != seat:
            continue
        data = host._effective_card_data(host_card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        if "creature" not in types:
            continue
        rules.append((max(aura.zone_timestamp, host_card.zone_timestamp), NoMaximumHandSizeSpec()))
    return tuple(rules)


def collect_nerd_rage_attack_triggers(host: Any, event: Any) -> tuple[Any, ...]:
    """Emit Nerd Rage's granted attack trigger for each declared attacker with >= 10 cards in hand.

    Enforces CR 603.4 intervening-if at trigger time, sets ``controller`` and
    ``source_object_id`` to the enchanted creature (CR 303.4 / 109.5), and
    triggers once per attached copy of Nerd Rage.
    """
    from ..model import StackItem

    items: list[StackItem] = []
    cards = host.state.cards
    players = host.state.players
    for participant in getattr(event, "participants", ()):
        attacker = cards.get(participant.object_id)
        if attacker is None or attacker.zone != "battlefield" or attacker.phased_out:
            continue
        auras = _live_attached_auras(
            host,
            attacker,
            NERD_RAGE_ORACLE_ID,
            template_id=NERD_RAGE_TEMPLATE_ID,
            capability=NERD_RAGE_CAPABILITY,
        )
        if not auras:
            continue
        controller = attacker.controller
        player = players.get(controller)
        if player is None or len(player.zones.get("hand", ())) < 10:
            # CR 603.4: intervening-if false on attack -> does not trigger at all.
            continue
        ensure_p2_b1_16_programs(host.semantics)
        for aura in auras:
            ref = host._next_ref("S")
            items.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=controller,
                    label=f"{host.display_name(attacker.object_id)} — Nerd Rage attack trigger",
                    source_object_id=attacker.object_id,
                    semantic_key=NERD_RAGE_ATTACK_SEMANTIC_KEY,
                    visibility=list(host.seats),
                    context={
                        "event": "creature.attacks",
                        "attacker_ref": attacker.ref,
                        "attacker_object_id": attacker.object_id,
                        "attacker_logical_object_id": attacker.logical_object_id,
                        "controller": controller,
                        "aura_object_id": aura.object_id,
                    },
                )
            )
    return tuple(items)


def bind_nerd_rage_attack_buff(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Nerd Rage attack buff requires a resolving triggered ability")
    attacker_ref = item.context.get("attacker_ref")
    attacker_obj = item.context.get("attacker_object_id")
    attacker_logical = item.context.get("attacker_logical_object_id")
    if any(type(v) is not str or not v for v in (attacker_ref, attacker_obj, attacker_logical)):
        raise ValueError("Nerd Rage attack trigger lost its attacker incarnation")
    bound = dict(raw_effect)
    bound["_attacker_ref"] = attacker_ref
    bound["_attacker_object_id"] = attacker_obj
    bound["_attacker_logical_object_id"] = attacker_logical
    bound["_controller"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class NerdRageAttackBuffIntent:
    actor: str
    stack_ref: str
    attacker_ref: str
    attacker_object_id: str
    attacker_logical_object_id: str
    power_delta: int
    toughness_delta: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.attacker_ref,
                self.attacker_object_id,
                self.attacker_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Nerd Rage attack buff intent requires nonempty identities")
        if type(self.power_delta) is not int or type(self.toughness_delta) is not int:
            raise SemanticNodeError("Nerd Rage buff deltas must be integers")


@dataclass(frozen=True, slots=True)
class NerdRageAttackBuffHandler:
    operation: str = NERD_RAGE_ATTACK_OP
    handler_id: str = NERD_RAGE_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.pt_buff"
    rule_references: tuple[str, ...] = ("303.4", "603.4", "613.4c")
    capability_dependencies: tuple[str, ...] = NERD_RAGE_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Nerd Rage attack buff requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        attacker_ref = effect.get("_attacker_ref")
        attacker_obj = effect.get("_attacker_object_id")
        attacker_logical = effect.get("_attacker_logical_object_id")
        if any(type(v) is not str or not v for v in (attacker_ref, attacker_obj, attacker_logical)):
            raise SemanticNodeError("Nerd Rage attack buff requires bound attacker identity")
        intent = NerdRageAttackBuffIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            attacker_ref=attacker_ref,
            attacker_object_id=attacker_obj,
            attacker_logical_object_id=attacker_logical,
            power_delta=10,
            toughness_delta=10,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_nerd_rage_attack_buff_intent(sink: Any, intent: NerdRageAttackBuffIntent) -> bool:
    """Re-check CR 603.4 intervening-if (hand >= 10) and apply +10/+10 until end of turn."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        create_resolution_continuous_effect,
        resolution_effect_source,
    )

    player = sink.state.players.get(intent.actor)
    if player is None or len(player.zones.get("hand", ())) < 10:
        # CR 603.4 / 608.2a: intervening-if no longer true at resolution -> do nothing.
        return False

    attacker = sink.state.cards.get(intent.attacker_object_id)
    if (
        attacker is None
        or attacker.zone != "battlefield"
        or attacker.phased_out
        or attacker.logical_object_id != intent.attacker_logical_object_id
    ):
        return False

    source = resolution_effect_source(sink, {}, fallback_card=attacker)
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=(attacker,),
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        operations=(
            ContinuousOperation(
                "modify_power_toughness",
                [intent.power_delta, intent.toughness_delta],
            ),
        ),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    sink._log(
        intent.actor,
        "continuous.pt_buff",
        f"{sink.display_name(attacker.object_id)} gets +10/+10 until end of turn (Nerd Rage).",
        {"attacker": attacker.ref, "power_delta": 10, "toughness_delta": 10},
        importance=2,
        changed_objects=[attacker.object_id],
    )
    return True


# ---------------------------------------------------------------------------
# 2. Overencumbered — ETB tokens + beginning-of-combat artifact tax
# ---------------------------------------------------------------------------


def _resolve_enchanted_opponent_seat(host: Any, item: Any) -> str | None:
    from ..attachments import attached_player_seat, current_attached_player_seat

    source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    if source is not None and source.zone == "battlefield" and not source.phased_out:
        seat = current_attached_player_seat(source, host.state.players, cards=host.state.cards)
        if seat and seat in host.active_seats:
            return seat
    ctx_seat = item.context.get("source_attached_player")
    if type(ctx_seat) is str and ctx_seat in host.active_seats:
        return ctx_seat
    if source is not None:
        lki_seat = attached_player_seat(source)
        if lki_seat and lki_seat in host.active_seats:
            return lki_seat
    return None


def bind_overencumbered_etb_tokens(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Overencumbered ETB trigger requires a resolving triggered ability")
    enchanted_seat = _resolve_enchanted_opponent_seat(host, item)
    bound = dict(raw_effect)
    bound["_enchanted_player"] = enchanted_seat
    return bound


@dataclass(frozen=True, slots=True)
class OverencumberedEtbTokensIntent:
    actor: str
    stack_ref: str
    enchanted_player: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Overencumbered ETB tokens intent requires nonempty identities")
        if self.enchanted_player is not None and (type(self.enchanted_player) is not str or not self.enchanted_player):
            raise SemanticNodeError("Overencumbered enchanted_player must be a nonempty seat or None")


@dataclass(frozen=True, slots=True)
class OverencumberedEtbTokensHandler:
    operation: str = OVERENCUMBERED_ETB_OP
    handler_id: str = OVERENCUMBERED_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.10b", "111.10f", "111.10p", "303.4", "603.2")
    capability_dependencies: tuple[str, ...] = OVERENCUMBERED_ETB_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Overencumbered ETB tokens require a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        enchanted = effect.get("_enchanted_player")
        if enchanted is not None and (type(enchanted) is not str or not enchanted):
            raise SemanticNodeError("Overencumbered enchanted player reference is malformed")
        intent = OverencumberedEtbTokensIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            enchanted_player=enchanted,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_overencumbered_etb_tokens_intent(sink: Any, intent: OverencumberedEtbTokensIntent) -> tuple[str, ...]:
    """Create a Clue token, a Food token, and a Junk token under the enchanted opponent's control."""
    from ..fixed_token_production import PREDEFINED_TOKENS, predefined_token_identity
    from ..token_creation import create_tokens

    target_seat = intent.enchanted_player
    if not target_seat or target_seat not in sink.active_seats:
        return ()

    created: list[str] = []
    for key in ("clue token", "food token", "junk token"):
        token_def = PREDEFINED_TOKENS[key]
        name, chars = predefined_token_identity(token_def.name, token_def.characteristics)
        refs = create_tokens(
            sink,
            target_seat,
            name=name,
            quantity=1,
            tapped=False,
            characteristics=chars,
            reason=intent.reason,
        )
        created.extend(refs)
    return tuple(created)


def count_player_artifacts(host: Any, seat: str) -> int:
    """Count unphased battlefield artifacts controlled by ``seat``."""
    player = host.state.players.get(seat)
    if player is None:
        return 0
    total = 0
    for object_id in player.zones.get("battlefield", ()):
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.phased_out or card.controller != seat:
            continue
        data = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        if "artifact" in types:
            total += 1
    return total


def bind_overencumbered_begin_combat_tax(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    from ..util import spendable_total

    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Overencumbered combat tax requires a resolving triggered ability")
    enchanted_seat = _resolve_enchanted_opponent_seat(host, item)
    if not enchanted_seat:
        raise ValueError("Overencumbered combat tax has no active enchanted opponent")
    artifact_count = count_player_artifacts(host, enchanted_seat)
    player_state = host.state.players.get(enchanted_seat)
    can_pay = (artifact_count == 0) or (
        player_state is not None and spendable_total(player_state.mana_pool) >= artifact_count
    )
    bound = dict(raw_effect)
    bound["player"] = enchanted_seat
    bound["artifact_count"] = artifact_count
    bound["can_pay"] = bool(can_pay)
    return bound


@dataclass(frozen=True, slots=True)
class OverencumberedNoAttacksHandler:
    operation: str = OVERENCUMBERED_NO_ATTACKS_OP
    handler_id: str = OVERENCUMBERED_NO_ATTACKS_HANDLER_ID
    schema_version: int = 1
    family: str = "combat.attack_restriction"
    rule_references: tuple[str, ...] = ("507", "508.1c", "603.2", "608.2g")
    capability_dependencies: tuple[str, ...] = OVERENCUMBERED_COMBAT_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Overencumbered no-attacks lock requires a resolving stack trigger")
        player = effect.get("player")
        artifact_count = effect.get("artifact_count", 0)
        if (
            type(player) is not str
            or player not in context.query.active_seats
            or type(artifact_count) is not int
            or artifact_count < 0
        ):
            raise SemanticNodeError("Overencumbered no-attacks effect is malformed")
        intent = OverencumberedCombatTaxIntent(
            actor=player,
            stack_ref=context.source.stack_ref,
            paid=False,
            artifact_count=artifact_count,
            reason="Overencumbered",
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class OverencumberedCombatTaxIntent:
    actor: str
    stack_ref: str
    paid: bool
    artifact_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Overencumbered combat tax intent requires nonempty identities")
        if type(self.paid) is not bool or type(self.artifact_count) is not int or self.artifact_count < 0:
            raise SemanticNodeError("Overencumbered combat tax intent fields are invalid")


def _spend_generic_mana_for_tax(sink: Any, seat: str, amount: int) -> bool:
    """Pay ``amount`` generic mana from ``seat``'s mana pool if possible."""
    from ..mana_provenance import ManaProvenanceError, spend_mana
    from ..util import normalize_mana_bundle, pay_mana_from_pool, spendable_total

    if amount <= 0:
        return True
    player = sink.state.players.get(seat)
    if player is None:
        return False
    pool = normalize_mana_bundle(player.mana_pool)
    if spendable_total(pool) < amount:
        return False
    remaining, spent = pay_mana_from_pool(pool, {"GENERIC": amount})
    try:
        spend_mana(
            player,
            spent,
            snow_payment=None,
            restriction_allows=lambda _origin, _ctx: True,
            spend_context="overencumbered_tax",
        )
    except ManaProvenanceError:
        player.mana_pool = remaining
    return True


def execute_overencumbered_combat_tax_intent(sink: Any, intent: OverencumberedCombatTaxIntent) -> bool:
    """Resolve Overencumbered's combat tax: pay {N}, or creatures can't attack this combat."""
    if intent.paid and _spend_generic_mana_for_tax(sink, intent.actor, intent.artifact_count):
        sink._log(
            intent.actor,
            "combat.tax_paid",
            f"{intent.actor} paid {{{intent.artifact_count}}} for Overencumbered.",
            {"player": intent.actor, "amount": intent.artifact_count, "paid": True},
            importance=2,
        )
        return True

    active = sink.state.active_player
    stats = sink.state.players[active].stats
    stats[OVERENCUMBERED_NO_ATTACKS_STAT] = {
        "turn_sequence": sink.state.turn_sequence,
        "combat_active": True,
    }
    sink._log(
        intent.actor,
        "combat.attacks_prevented",
        f"{intent.actor} did not pay {{{intent.artifact_count}}} for Overencumbered; creatures can't attack this combat.",
        {"player": intent.actor, "amount": intent.artifact_count, "paid": False},
        importance=2,
    )
    return False


def overencumbered_blocks_combat_attacks(state: Any) -> bool:
    """Return True if Overencumbered prevents creatures from attacking in the current combat."""
    active = state.active_player
    player = state.players.get(active)
    if player is None:
        return False
    marker = player.stats.get(OVERENCUMBERED_NO_ATTACKS_STAT)
    if not isinstance(marker, Mapping):
        return False
    return marker.get("combat_active") is True and marker.get("turn_sequence") == state.turn_sequence


def clear_overencumbered_combat_lock(state: Any) -> None:
    """Clear Overencumbered's 'this combat' attack lock at the CR 511.3 boundary."""
    for player in state.players.values():
        player.stats.pop(OVERENCUMBERED_NO_ATTACKS_STAT, None)


# ---------------------------------------------------------------------------
# 3. Bigger on the Inside — Granted {T} ability + next-spell cascade grant
# ---------------------------------------------------------------------------


def bigger_on_the_inside_granted_abilities(host: Any, card: Any) -> tuple[Any, ...]:
    """Return activated abilities granted by live Bigger on the Inside Auras attached to ``card``.

    CR 605.1a: Because this ability has a target ("Target player"), it is NOT
    a mana ability — it uses the stack and checks target legality on resolution.
    """
    from ..abilities import ActivatedAbility

    auras = _live_attached_auras(
        host,
        card,
        BIGGER_ON_THE_INSIDE_ORACLE_ID,
        template_id=BIGGER_ON_THE_INSIDE_TEMPLATE_ID,
        capability=BIGGER_ON_THE_INSIDE_CAPABILITY,
    )
    if not auras:
        return ()
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if "artifact" not in types and "land" not in types:
        return ()
    ensure_p2_b1_16_programs(host.semantics)
    result: list[ActivatedAbility] = []
    for index, aura in enumerate(auras):
        result.append(
            ActivatedAbility(
                ability_id=f"{BIGGER_ON_THE_INSIDE_ABILITY_PREFIX}{aura.ref}",
                line_index=90 + index,
                oracle_line="{T}: Target player adds two mana of any one color. The next spell they cast this turn has cascade.",
                cost_text="{T}",
                effect_text="Target player adds two mana of any one color. The next spell they cast this turn has cascade.",
                zones=("battlefield",),
                mana={},
                tap_source=True,
                mana_ability=False,
                builtin_semantic_key=BIGGER_ON_THE_INSIDE_ACTIVATED_KEY,
                target_schema=FrozenMap({
                    "zones": ("player",),
                    "categories": ("player",),
                    "count": 1,
                }),
            )
        )
    return tuple(result)


def bind_bigger_on_the_inside_activated(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if item.kind != "activated_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Bigger on the Inside ability requires a resolving activated ability")
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError("Bigger on the Inside ability requires a target player")
    target_player = str(targets[0])
    if target_player not in host.active_seats:
        raise ValueError(f"Target player {target_player!r} is no longer an active player")
    bound = dict(raw_effect)
    bound["player"] = target_player
    return bound


@dataclass(frozen=True, slots=True)
class BiggerOnTheInsideResolveIntent:
    actor: str
    stack_ref: str
    color: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Bigger on the Inside intent requires nonempty identities")
        if self.color not in BIGGER_MANA_COLORS:
            raise SemanticNodeError(f"Bigger on the Inside requires one of WUBRG, got {self.color!r}")
        if type(self.amount) is not int or self.amount != 2:
            raise SemanticNodeError("Bigger on the Inside adds exactly two mana of one color")


def execute_bigger_on_the_inside_intent(sink: Any, intent: BiggerOnTheInsideResolveIntent) -> dict[str, Any]:
    """Add two mana of the chosen color to ``intent.actor`` and grant cascade to their next spell."""
    from ..util import normalize_mana_bundle

    player = sink.state.players.get(intent.actor)
    if player is None or intent.actor not in sink.active_seats:
        return {"resolved": False}

    pool = normalize_mana_bundle(player.mana_pool)
    pool[intent.color] += intent.amount
    player.mana_pool = pool

    turn_seq = sink.state.turn_sequence
    raw = player.stats.get(BIGGER_CASCADE_STAT_KEY)
    if isinstance(raw, Mapping) and raw.get("turn_sequence") == turn_seq:
        current = int(raw.get("count", 0))
    else:
        current = 0
    player.stats[BIGGER_CASCADE_STAT_KEY] = {
        "turn_sequence": turn_seq,
        "count": current + 1,
    }
    sink._log(
        intent.actor,
        "mana.added_with_cascade_grant",
        f"{intent.actor} added 2 {{{intent.color}}}; their next spell this turn has cascade.",
        {"player": intent.actor, "color": intent.color, "amount": intent.amount, "pending_cascade": current + 1},
        importance=2,
    )
    return {"resolved": True, "color": intent.color, "amount": intent.amount, "pending_cascade": current + 1}


def pending_bigger_on_the_inside_cascade_count(host: Any, seat: str) -> int:
    """Return pending next-spell cascade grant count for ``seat`` on the current turn."""
    player = host.state.players.get(seat)
    if player is None:
        return 0
    raw = player.stats.get(BIGGER_CASCADE_STAT_KEY)
    if not isinstance(raw, Mapping) or raw.get("turn_sequence") != host.state.turn_sequence:
        return 0
    count = raw.get("count", 0)
    return count if type(count) is int and count > 0 else 0


def consume_bigger_on_the_inside_cascade_specs(host: Any, spell: Any) -> tuple[Any, ...]:
    """Consume all pending Bigger on the Inside cascade grants for ``spell.controller``."""
    from ..ability_fragments import SpellCastKeywordTriggerKind, SpellCastKeywordTriggerSpec

    count = pending_bigger_on_the_inside_cascade_count(host, spell.controller)
    if count <= 0:
        return ()
    host.state.players[spell.controller].stats.pop(BIGGER_CASCADE_STAT_KEY, None)
    return (SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.CASCADE),) * count


def expire_bigger_on_the_inside_cascade_grants(stats: dict[str, Any]) -> None:
    """Expire unused Bigger on the Inside next-spell cascade grants at cleanup."""
    stats.pop(BIGGER_CASCADE_STAT_KEY, None)


# ---------------------------------------------------------------------------
# Unified dispatch & binder exports
# ---------------------------------------------------------------------------


def bind_p2_b1_16_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == NERD_RAGE_ATTACK_OP:
        return bind_nerd_rage_attack_buff(host, item, raw_effect)
    if op == OVERENCUMBERED_ETB_OP:
        return bind_overencumbered_etb_tokens(host, item, raw_effect)
    if op == OVERENCUMBERED_COMBAT_OP:
        return bind_overencumbered_begin_combat_tax(host, item, raw_effect)
    if op == BIGGER_ON_THE_INSIDE_OP:
        return bind_bigger_on_the_inside_activated(host, item, raw_effect)
    return None


P2_B1_16_HANDLERS = (
    NerdRageAttackBuffHandler(),
    OverencumberedEtbTokensHandler(),
    OverencumberedNoAttacksHandler(),
)

P2_B1_16_INTENT_TYPES = (
    NerdRageAttackBuffIntent,
    OverencumberedEtbTokensIntent,
    OverencumberedCombatTaxIntent,
    BiggerOnTheInsideResolveIntent,
)


def execute_p2_b1_16_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, NerdRageAttackBuffIntent):
        return intent.actor, execute_nerd_rage_attack_buff_intent(sink, intent)
    if isinstance(intent, OverencumberedEtbTokensIntent):
        return intent.actor, execute_overencumbered_etb_tokens_intent(sink, intent)
    if isinstance(intent, OverencumberedCombatTaxIntent):
        return intent.actor, execute_overencumbered_combat_tax_intent(sink, intent)
    if isinstance(intent, BiggerOnTheInsideResolveIntent):
        return intent.actor, execute_bigger_on_the_inside_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_16 intent {type(intent).__name__}")


# === p2_b6_54_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRISKAIDEKAPHOBIA_NAME = "Triskaidekaphobia"
TRISKAIDEKAPHOBIA_TEMPLATE_ID = "p2-b6-54-triskaidekaphobia-v1"
TRISKAIDEKAPHOBIA_OP = "p2_b6_54_triskaidekaphobia"
TRISKAIDEKAPHOBIA_HANDLER_ID = "choice.p2_b6_54.triskaidekaphobia.v1"
TRISKAIDEKAPHOBIA_CAPABILITY = "trigger.triskaidekaphobia.upkeep_modal_thirteen_life"
TRISKAIDEKAPHOBIA_EVENT = "p2.b6_54.triskaidekaphobia.resolved"
TRISKAIDEKAPHOBIA_STATS_KEY = "p2_b6_54_triskaidekaphobia_records"
TRISKAIDEKAPHOBIA_MODES: tuple[str, ...] = ("gain_1", "lose_1")

TAWNOSS_NAME = "Tawnos's Tinkering"
TAWNOSS_TEMPLATE_ID = "p2-b6-54-tawnoss-tinkering-v1"
TAWNOSS_OP = "p2_b6_54_tawnoss_tinkering"
TAWNOSS_HANDLER_ID = "choice.p2_b6_54.tawnoss_tinkering.v1"
TAWNOSS_CAPABILITY = "spell.tawnoss_tinkering.counters_untap_animate"
TAWNOSS_EVENT = "p2.b6_54.tawnoss_tinkering.resolved"
TAWNOSS_STATS_KEY = "p2_b6_54_tawnoss_tinkering_records"
TAWNOSS_ANIMATION_ANNOTATION = "p2_b6_54_tawnoss_tinkering_animation"
_TAWNOSS_TARGET_TYPES: frozenset[str] = frozenset({"artifact", "creature", "land"})

P2_B6_54_OPS: frozenset[str] = frozenset(
    {
        TRISKAIDEKAPHOBIA_OP,
        TAWNOSS_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _is_controlled_tawnos_target(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and str(getattr(card, "controller", "") or "") == controller
        and bool(_card_types(host_or_query, card) & _TAWNOSS_TARGET_TYPES)
    )






def _ordered_seats(state: Any, active_seat: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if not turn_order:
        return tuple(players.keys())
    if active_seat in turn_order:
        return apnap_order(turn_order, active_seat)
    return turn_order


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_tawnoss_tinkering_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_controlled_tawnos_target(host_or_query, card, controller)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TriskaidekaphobiaIntent:
    controller: str
    source_ref: str
    mode: str
    capability: str = TRISKAIDEKAPHOBIA_CAPABILITY


@dataclass(frozen=True)
class TawnossTinkeringIntent:
    controller: str
    source_ref: str
    target_ref: str
    counters: int = 2
    capability: str = TAWNOSS_CAPABILITY


P2_B6_54_INTENT_TYPES = (
    TriskaidekaphobiaIntent,
    TawnossTinkeringIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_triskaidekaphobia(
    sink: Any,
    intent: TriskaidekaphobiaIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.mode not in TRISKAIDEKAPHOBIA_MODES:
        raise SemanticNodeError(
            f"Unsupported mode for {TRISKAIDEKAPHOBIA_NAME}: {intent.mode!r}"
        )
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    active_seat = str(getattr(state, "active_player", intent.controller) or intent.controller)
    order = _ordered_seats(state, active_seat)

    eliminated: list[str] = []
    for seat in order:
        pstate = players.get(seat)
        if pstate is None or not getattr(pstate, "in_game", False):
            continue
        if int(getattr(pstate, "life", 0)) == 13:
            pstate.in_game = False
            eliminated.append(seat)

    delta = 1 if intent.mode == "gain_1" else -1
    life_changes: dict[str, int] = {}
    for seat in order:
        pstate = players.get(seat)
        if pstate is None or not getattr(pstate, "in_game", False):
            continue
        pstate.life = int(getattr(pstate, "life", 0)) + delta
        life_changes[seat] = delta

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "delta": delta,
        "eliminated_seats": eliminated,
        "life_changes": life_changes,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, TRISKAIDEKAPHOBIA_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TRISKAIDEKAPHOBIA_EVENT,
        f"{TRISKAIDEKAPHOBIA_NAME}: mode={intent.mode}, eliminated={eliminated}",
        details,
    )
    return intent.controller, details


def _execute_tawnoss_tinkering(
    sink: Any,
    intent: TawnossTinkeringIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "resolved": False,
        "counters_added": 0,
        "untapped": False,
        "was_creature": False,
        "animated": False,
        "base_power": None,
        "base_toughness": None,
        "reason": "",
    }
    if not _is_controlled_tawnos_target(sink, card, intent.controller):
        details["reason"] = "target_no_longer_legal"
    else:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = dict(counters) if isinstance(counters, Mapping) else {}
            card.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + int(intent.counters)
        details["counters_added"] = int(intent.counters)

        was_tapped = bool(getattr(card, "tapped", False))
        card.tapped = False
        details["untapped"] = was_tapped

        was_creature = "creature" in _card_types(sink, card)
        details["was_creature"] = was_creature
        if not was_creature:
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                card.annotations = ann
            added_types = ann.get("added_types")
            if not isinstance(added_types, list):
                added_types = list(added_types) if isinstance(added_types, (tuple, set, frozenset)) else []
                ann["added_types"] = added_types
            if "creature" not in [str(t).strip().lower() for t in added_types]:
                added_types.append("creature")
            ann["base_power"] = 0
            ann["base_toughness"] = 0
            ann[TAWNOSS_ANIMATION_ANNOTATION] = {
                "source_ref": intent.source_ref,
                "base_power": 0,
                "base_toughness": 0,
                "in_addition": True,
                "duration": "indefinite",
            }
            details["animated"] = True
            details["base_power"] = 0
            details["base_toughness"] = 0
            details["reason"] = "counters_untapped_and_animated"
        else:
            details["reason"] = "counters_untapped_already_creature"
        details["resolved"] = True

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, TAWNOSS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        TAWNOSS_EVENT,
        f"{TAWNOSS_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b6_54_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TriskaidekaphobiaIntent):
        return _execute_triskaidekaphobia(sink, intent)
    if isinstance(intent, TawnossTinkeringIntent):
        return _execute_tawnoss_tinkering(sink, intent)
    raise TypeError(f"Unsupported p2_b6_54 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_54_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_54_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


__all__ = [
    "BIGGER_CASCADE_STAT_KEY",
    "BIGGER_MANA_COLORS",
    "BIGGER_ON_THE_INSIDE_ABILITY_PREFIX",
    "BIGGER_ON_THE_INSIDE_ACTIVATED_KEY",
    "BIGGER_ON_THE_INSIDE_CAPABILITY",
    "BIGGER_ON_THE_INSIDE_HANDLER_ID",
    "BIGGER_ON_THE_INSIDE_NAME",
    "BIGGER_ON_THE_INSIDE_OP",
    "BIGGER_ON_THE_INSIDE_ORACLE_ID",
    "BIGGER_ON_THE_INSIDE_RUNTIME_DEPS",
    "BIGGER_ON_THE_INSIDE_STATIC_SEMANTIC_KEY",
    "BIGGER_ON_THE_INSIDE_TEMPLATE_ID",
    "BiggerOnTheInsideResolveIntent",
    "NERD_RAGE_ATTACK_HANDLER_ID",
    "NERD_RAGE_ATTACK_OP",
    "NERD_RAGE_ATTACK_SEMANTIC_KEY",
    "NERD_RAGE_CAPABILITY",
    "NERD_RAGE_NAME",
    "NERD_RAGE_ORACLE_ID",
    "NERD_RAGE_RUNTIME_DEPS",
    "NERD_RAGE_STATIC_SEMANTIC_KEY",
    "NERD_RAGE_TEMPLATE_ID",
    "NerdRageAttackBuffHandler",
    "NerdRageAttackBuffIntent",
    "OVERENCUMBERED_COMBAT_CAPABILITY",
    "OVERENCUMBERED_COMBAT_HANDLER_ID",
    "OVERENCUMBERED_COMBAT_OP",
    "OVERENCUMBERED_COMBAT_RUNTIME_DEPS",
    "OVERENCUMBERED_COMBAT_TEMPLATE_ID",
    "OVERENCUMBERED_ETB_CAPABILITY",
    "OVERENCUMBERED_ETB_HANDLER_ID",
    "OVERENCUMBERED_ETB_OP",
    "OVERENCUMBERED_ETB_RUNTIME_DEPS",
    "OVERENCUMBERED_ETB_TEMPLATE_ID",
    "OVERENCUMBERED_NAME",
    "OVERENCUMBERED_NO_ATTACKS_HANDLER_ID",
    "OVERENCUMBERED_NO_ATTACKS_OP",
    "OVERENCUMBERED_NO_ATTACKS_STAT",
    "OVERENCUMBERED_ORACLE_ID",
    "OverencumberedCombatTaxIntent",
    "OverencumberedEtbTokensHandler",
    "OverencumberedEtbTokensIntent",
    "OverencumberedNoAttacksHandler",
    "P2_B1_16_CAPABILITIES",
    "P2_B1_16_HANDLERS",
    "P2_B1_16_INTENT_TYPES",
    "P2_B1_16_OPS",
    "P2_B1_16_ORACLE_IDS",
    "bigger_on_the_inside_activated_program",
    "bigger_on_the_inside_granted_abilities",
    "bigger_on_the_inside_static_program",
    "bind_bigger_on_the_inside_activated",
    "bind_nerd_rage_attack_buff",
    "bind_overencumbered_begin_combat_tax",
    "bind_overencumbered_etb_tokens",
    "bind_p2_b1_16_effect",
    "clear_overencumbered_combat_lock",
    "collect_nerd_rage_attack_triggers",
    "consume_bigger_on_the_inside_cascade_specs",
    "count_player_artifacts",
    "ensure_p2_b1_16_programs",
    "execute_bigger_on_the_inside_intent",
    "execute_nerd_rage_attack_buff_intent",
    "execute_overencumbered_combat_tax_intent",
    "execute_overencumbered_etb_tokens_intent",
    "execute_p2_b1_16_intent",
    "expire_bigger_on_the_inside_cascade_grants",
    "nerd_rage_attack_program",
    "nerd_rage_no_max_hand_size_rules",
    "nerd_rage_static_program",
    "overencumbered_blocks_combat_attacks",
    "pending_bigger_on_the_inside_cascade_count",
]
