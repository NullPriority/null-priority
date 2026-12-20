"""Consolidated P2 Stage B runtime module: mana_casting_02_runtime.

Bundles: p2_b1_25_runtime, p2_b2_34_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping
import copy
from typing import Any, Mapping, Sequence

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError, StateInvariantError
from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, WinGameIntent
from ..characteristic_evaluation import type_parts
from .intents import IntentPlan


# === p2_b1_25_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

LUCK_BOBBLEHEAD_ORACLE_ID = "d870a93a-8399-4004-9b45-2b49b001f165"
LUCK_BOBBLEHEAD_NAME = "Luck Bobblehead"
LUCK_BOBBLEHEAD_CAPABILITY = "activated.bobblehead.luck_roll_x_treasures_seven_sixes_win"
LUCK_BOBBLEHEAD_OP = "p2_b1_25_luck_bobblehead_roll"
LUCK_BOBBLEHEAD_HANDLER_ID = "p2.b1.25.luck-bobblehead-roll.v1"
LUCK_BOBBLEHEAD_TEMPLATE_ID = "p2-b1-25-luck-bobblehead-roll-v1"
LUCK_BOBBLEHEAD_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "effect.player.game_win",
)

PERCEPTION_BOBBLEHEAD_ORACLE_ID = "f0bcdc43-c43d-4ce7-a283-b8dcab4fc497"
PERCEPTION_BOBBLEHEAD_NAME = "Perception Bobblehead"
PERCEPTION_BOBBLEHEAD_CAPABILITY = "activated.bobblehead.perception_look_x_cast_mv3_bottom_random"
PERCEPTION_BOBBLEHEAD_OP = "p2_b1_25_perception_bobblehead_look_cast"
PERCEPTION_BOBBLEHEAD_HANDLER_ID = "choice.p2_b1_25.perception-bobblehead-look-cast.v1"
PERCEPTION_BOBBLEHEAD_TEMPLATE_ID = "p2-b1-25-perception-bobblehead-look-cast-v1"
PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS: tuple[str, ...] = (
    "library.discover.controller",
)
PERCEPTION_BOBBLEHEAD_MAX_MV = 3
PERCEPTION_OPTION_PREFIX = "p2-b1-25-perception-bobblehead"

P2_B1_25_OPS = frozenset({
    LUCK_BOBBLEHEAD_OP,
    PERCEPTION_BOBBLEHEAD_OP,
})

P2_B1_25_CAPABILITIES: tuple[str, ...] = (
    LUCK_BOBBLEHEAD_CAPABILITY,
    PERCEPTION_BOBBLEHEAD_CAPABILITY,
)


# ---------------------------------------------------------------------------
# Shared Bobblehead counting helper (resolution-time, layer-aware)
# ---------------------------------------------------------------------------

def count_controlled_bobbleheads(host: Any, controller: str) -> int:
    """Count non-phased-out permanents with subtype Bobblehead controlled by ``controller``."""
    count = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != controller:
            continue
        view = host._public_object_query_result(card, _maximum_layer=None)
        if "bobblehead" in {str(s).casefold() for s in view.subtypes}:
            count += 1
    return count


# ---------------------------------------------------------------------------
# Stack-item binding helper (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def _capture_looked_top_entries(host: Any, controller: str, count: int) -> list[list[str]]:
    if count <= 0:
        return []
    player_state = host.state.players.get(controller)
    if player_state is None:
        return []
    library = player_state.zones["library"]
    if not library:
        return []
    top_slice = list(reversed(library[-count:]))
    entries: list[list[str]] = []
    for oid in top_slice:
        card = host.state.cards.get(oid)
        if card is not None and card.zone == "library" and card.owner == controller:
            entries.append([card.object_id, card.ref, card.logical_object_id])
    return entries


def bind_p2_b1_25_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B1_25_OPS:
        return None
    if raw_effect.get("p2_b1_25_version") != 1:
        raise ValueError(f"{op} requires p2_b1_25_version == 1")
    bound = dict(raw_effect)
    if op == LUCK_BOBBLEHEAD_OP:
        return bound
    # PERCEPTION_BOBBLEHEAD_OP: capture X and the top X library cards once as it resolves (ruling 76058).
    if "_looked" not in bound:
        max_mv = bound.get("max_mana_value", PERCEPTION_BOBBLEHEAD_MAX_MV)
        if type(max_mv) is not int or max_mv < 0:
            raise ValueError("Perception Bobblehead max_mana_value must be a nonnegative integer")
        x = count_controlled_bobbleheads(host, item.controller)
        bound["player"] = item.controller
        bound["max_mana_value"] = max_mv
        bound["_looked_x"] = x
        bound["_looked"] = _capture_looked_top_entries(host, item.controller, x)
    return bound


# ---------------------------------------------------------------------------
# 1. Luck Bobblehead runtime
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LuckBobbleheadRollIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Luck Bobblehead intent requires nonempty actor, stack_ref, and reason")


@dataclass(frozen=True, slots=True)
class LuckBobbleheadRollHandler:
    operation: str = LUCK_BOBBLEHEAD_OP
    handler_id: str = LUCK_BOBBLEHEAD_HANDLER_ID
    schema_version: int = 1
    family: str = LUCK_BOBBLEHEAD_CAPABILITY
    rule_references: tuple[str, ...] = ("104.2b", "111.10a", "602.2", "608.2h", "706.2")
    capability_dependencies: tuple[str, ...] = LUCK_BOBBLEHEAD_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "p2_b1_25_version", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or effect.get("p2_b1_25_version") != 1
        ):
            raise SemanticNodeError("Luck Bobblehead effect fields are malformed")
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Luck Bobblehead requires a resolving stack activation")
        actor = context.query.require_active_seat(context.actor)
        intent = LuckBobbleheadRollIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=str(effect.get("reason") or context.default_reason),
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _require_resolving_item(sink: Any, *, actor: str, stack_ref: str, label: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def execute_luck_bobblehead_roll_intent(sink: Any, intent: LuckBobbleheadRollIntent) -> dict[str, Any]:
    """Resolve Luck Bobblehead: count X now, roll X d6, tapped Treasures for evens, exact 7 sixes wins."""
    from ..fixed_token_production import treasure_token_effect
    from ..rules.night_shift_dice import roll_adjusted_game_die
    from ..token_creation import create_tokens

    item = _require_resolving_item(
        sink, actor=intent.actor, stack_ref=intent.stack_ref, label=LUCK_BOBBLEHEAD_NAME,
    )
    # Scryfall 2024-03-08 (68462): X is determined only once, as this ability resolves.
    x = count_controlled_bobbleheads(sink, intent.actor)
    if x <= 0:
        sink._log(
            intent.actor,
            "die.roll.none",
            f"{intent.actor} controls no Bobbleheads; rolls 0 six-sided dice.",
            {"player": intent.actor, "sides": 6, "count": 0, "stack": intent.stack_ref},
            importance=2,
        )
        return {"x": 0, "results": (), "evens": 0, "sixes": 0, "treasures_created": 0, "won": False}

    occurrence = roll_adjusted_game_die(
        sink,
        item,
        sides=6,
        instruction_pointer=0,
        count=x,
    )
    results = tuple(occurrence.results)
    even_count = sum(1 for r in results if r % 2 == 0)
    six_count = sum(1 for r in results if r == 6)

    created: tuple[str, ...] = ()
    if even_count > 0:
        spec = treasure_token_effect(1)
        created = tuple(create_tokens(
            sink,
            intent.actor,
            name=spec["name"],
            quantity=even_count,
            tapped=True,
            characteristics=spec["characteristics"],
            reason=intent.reason,
        ))

    # Scryfall 2024-03-08 (68464): Win ONLY if rolled 6 *exact* seven times in this single resolution.
    won = six_count == 7
    if won:
        sink.player_outcome_intent(WinGameIntent(actor=intent.actor, player=intent.actor))

    return {
        "x": x,
        "results": results,
        "evens": even_count,
        "sixes": six_count,
        "treasures_created": len(created),
        "won": won,
    }


# ---------------------------------------------------------------------------
# 2. Perception Bobblehead runtime
# ---------------------------------------------------------------------------

def _normalize_looked_entries(raw: Any) -> tuple[tuple[str, str, str], ...]:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Perception Bobblehead looked entries must be a sequence")
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for entry in raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise ValueError("Each looked entry must be (object_id, ref, logical_object_id)")
        oid, ref, logical_id = entry
        if any(type(v) is not str or not v for v in (oid, ref, logical_id)):
            raise ValueError("Looked entry identities must be nonempty strings")
        if oid in seen:
            raise ValueError("Duplicate looked entry object_id")
        seen.add(oid)
        out.append((oid, ref, logical_id))
    return tuple(out)


def _qualifies_mana_value(host: Any, card: Any, record: Any, face: str | None, max_mv: int) -> bool:
    from ..rules.casting.face_queries import current_printed_cast_mana_cost, prospective_cast_card
    from ..rules.symbol_mana_value import mana_value_of_cost

    view = prospective_cast_card(host, card, face)
    cost = current_printed_cast_mana_cost(host, view, record)
    # Scryfall 2024-03-08 (76055): X must be 0 when cast without paying its mana cost.
    return mana_value_of_cost(cost, x_value=0) <= max_mv


def perception_bobblehead_option_pairs(
    host: Any,
    *,
    actor: str,
    looked_entries: tuple[tuple[str, str, str], ...],
    max_mv: int = PERCEPTION_BOBBLEHEAD_MAX_MV,
) -> tuple[tuple[dict[str, Any], dict[str, Any], Any], ...]:
    from ..rules.option_pairs_common import fingerprinted_cast_option_pairs

    pairs: list[tuple[dict[str, Any], dict[str, Any], Any]] = []
    for oid, ref, logical_id in looked_entries:
        card = host.state.cards.get(oid)
        if (
            card is None
            or card.zone != "library"
            or card.owner != actor
            or card.ref != ref
            or card.logical_object_id != logical_id
        ):
            continue
        record = host.card_record(card)
        if record is None:
            continue
        pairs.extend(
            fingerprinted_cast_option_pairs(
                host,
                actor,
                card,
                origin="library",
                id_prefix=PERCEPTION_OPTION_PREFIX,
                resolving_payment="free",
                # Scryfall 2024-03-08 (76056): no alternative costs allowed (method is None).
                method_filter=lambda method, face, _c=card, _r=record: (
                    method is None and _qualifies_mana_value(host, _c, _r, face, max_mv)
                ),
                include_card_ref_in_id=True,
                label_from_offer=False,
            )
        )
    return tuple(pairs)


def perception_bobblehead_cast_options(
    host: Any,
    *,
    item: Any,
    actor: str,
    effect: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ...]:
    if item is None or item.controller != actor or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Perception Bobblehead cast options require its resolving activation")
    if "_looked" not in effect:
        return ()
    max_mv = effect.get("max_mana_value", PERCEPTION_BOBBLEHEAD_MAX_MV)
    if type(max_mv) is not int or max_mv < 0:
        raise GameRuleError("Perception Bobblehead max_mana_value must be a nonnegative integer")
    looked_entries = _normalize_looked_entries(effect["_looked"])
    if not looked_entries:
        return ()
    return tuple(
        public
        for public, _, _ in perception_bobblehead_option_pairs(
            host, actor=actor, looked_entries=looked_entries, max_mv=max_mv,
        )
    )


def _move_looked_remaining_to_bottom_random(
    sink: Any,
    *,
    actor: str,
    stack_ref: str,
    looked_entries: tuple[tuple[str, str, str], ...],
    exclude_object_id: str | None = None,
    reason: str,
) -> tuple[str, ...]:
    player_state = sink.state.players.get(actor)
    if player_state is None:
        return ()
    library = player_state.zones["library"]
    bottom: list[str] = []
    for oid, _ref, logical_id in looked_entries:
        if oid == exclude_object_id:
            continue
        card = sink.state.cards.get(oid)
        if (
            card is not None
            and card.zone == "library"
            and card.owner == actor
            and card.logical_object_id == logical_id
            and oid in library
        ):
            bottom.append(oid)
    if not bottom:
        return ()
    seed = sink.state.config.seed
    random.Random(f"{seed}|{PERCEPTION_OPTION_PREFIX}:bottom|{stack_ref}|{actor}").shuffle(bottom)
    bottom_set = set(bottom)
    library[:] = [*bottom, *(oid for oid in library if oid not in bottom_set)]
    sink._log(
        actor,
        "library.bottom.random",
        f"{actor} put {len(bottom)} card(s) on the bottom at random.",
        {"count": len(bottom), "reason": reason},
        importance=2,
        changed_objects=bottom,
        changed_players=[actor],
    )
    return tuple(sink.state.cards[oid].ref for oid in bottom)


@dataclass(frozen=True, slots=True)
class PerceptionBobbleheadFinishIntent:
    actor: str
    stack_ref: str
    looked_entries: tuple[tuple[str, str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Perception Bobblehead finish intent requires nonempty identities")
        _normalize_looked_entries(self.looked_entries)


@dataclass(frozen=True, slots=True)
class PerceptionBobbleheadCastAndBottomIntent:
    actor: str
    stack_ref: str
    looked_entries: tuple[tuple[str, str, str], ...]
    max_mana_value: int
    options_fingerprint: str
    response: FrozenMap
    reason: str
    replacement_selections: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.options_fingerprint, self.reason)
        ):
            raise SemanticNodeError("Perception Bobblehead cast intent requires nonempty identities")
        if type(self.max_mana_value) is not int or self.max_mana_value < 0:
            raise SemanticNodeError("Perception Bobblehead max_mana_value must be a nonnegative integer")
        _normalize_looked_entries(self.looked_entries)


def execute_perception_bobblehead_finish_intent(
    sink: Any,
    intent: PerceptionBobbleheadFinishIntent,
) -> dict[str, Any]:
    _require_resolving_item(
        sink, actor=intent.actor, stack_ref=intent.stack_ref, label=PERCEPTION_BOBBLEHEAD_NAME,
    )
    moved = _move_looked_remaining_to_bottom_random(
        sink,
        actor=intent.actor,
        stack_ref=intent.stack_ref,
        looked_entries=intent.looked_entries,
        reason=intent.reason,
    )
    return {"cast_ref": None, "bottom_count": len(moved)}


def execute_perception_bobblehead_cast_intent(
    sink: Any,
    intent: PerceptionBobbleheadCastAndBottomIntent,
) -> dict[str, Any]:
    item = _require_resolving_item(
        sink, actor=intent.actor, stack_ref=intent.stack_ref, label=PERCEPTION_BOBBLEHEAD_NAME,
    )
    pairs = perception_bobblehead_option_pairs(
        sink,
        actor=intent.actor,
        looked_entries=intent.looked_entries,
        max_mv=intent.max_mana_value,
    )
    if discover_options_fingerprint(tuple(public for public, _, _ in pairs)) != intent.options_fingerprint:
        raise GameRuleError("Perception Bobblehead cast options changed before payment")

    response = thaw_value(intent.response)
    option_id = response.get("cost_option") or response.get("id")
    matches = [
        (option, card)
        for public, option, card in pairs
        if option_id in (None, public["id"])
        and response.get("card", card.ref) == card.ref
        and response.get("face") in (None, option["face"])
        and response.get("cast_method") in (None, option["cast_method"])
    ]
    if len(matches) != 1 or response.get("from", "library") != "library":
        raise GameRuleError("Select one currently issued Perception Bobblehead spell and price")
    option, card = matches[0]
    original_logical = card.logical_object_id
    payload = dict(response)
    payload.pop("id", None)
    payload.update(card=card.ref, cost_option=option["id"], auto_pay=True)
    payload["from"] = "library"
    for field in ("face", "cast_method"):
        if option[field] is not None:
            payload[field] = option[field]

    # Scryfall 2024-03-08 (76055/76056/76057): free cast, X=0, no alt costs,
    # additional/mandatory costs allowed/required, card-type timing ignored.
    from ..rules.resolving_cast_payments import commit_resolving_cast

    commit_resolving_cast(
        sink,
        actor=intent.actor,
        response=payload,
        origin="library",
        payment_id=f"{item.ref}:{PERCEPTION_OPTION_PREFIX}:{original_logical}",
        replacement_selections=intent.replacement_selections,
        force_without_mana_cost=True,
    )

    current = sink.state.cards[card.object_id]
    if (
        current.zone != "stack"
        or current.controller != intent.actor
        or current.logical_object_id == original_logical
        or not any(i.kind == "spell" and i.card_object_id == current.object_id for i in sink.state.stack)
    ):
        raise StateInvariantError("Perception Bobblehead created no spell from the chosen library card")

    moved = _move_looked_remaining_to_bottom_random(
        sink,
        actor=intent.actor,
        stack_ref=intent.stack_ref,
        looked_entries=intent.looked_entries,
        exclude_object_id=card.object_id,
        reason=intent.reason,
    )
    return {"cast_ref": current.ref, "bottom_count": len(moved)}


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B1_25_HANDLERS = (
    LuckBobbleheadRollHandler(),
)

P2_B1_25_INTENT_TYPES = (
    LuckBobbleheadRollIntent,
    PerceptionBobbleheadFinishIntent,
    PerceptionBobbleheadCastAndBottomIntent,
)


def execute_p2_b1_25_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, LuckBobbleheadRollIntent):
        return intent.actor, execute_luck_bobblehead_roll_intent(sink, intent)
    if isinstance(intent, PerceptionBobbleheadFinishIntent):
        return intent.actor, execute_perception_bobblehead_finish_intent(sink, intent)
    if isinstance(intent, PerceptionBobbleheadCastAndBottomIntent):
        return intent.actor, execute_perception_bobblehead_cast_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_25 intent {type(intent).__name__}")


# === p2_b2_34_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

RAMIREZ_NAME = "Ramirez DePietro, Pillager"
RAMIREZ_ORACLE_ID = "a3b8690e-ac47-444f-924e-ab2a12a85431"
RAMIREZ_TEMPLATE_ID = "p2-b2-34-ramirez-pirate-combat-damage-exile-cast-v1"
RAMIREZ_CAPABILITY = "trigger.combat_damage.ramirez_pirates_exile_cast_while_exiled"
RAMIREZ_EXILE_OP = "p2_b2_34_ramirez_pirate_exile_cast"
RAMIREZ_EXILE_HANDLER_ID = "p2.b2_34.ramirez_pirate_exile_cast.v1"
RAMIREZ_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.impulse_access.combat_damage_recipient_cast",
)

EXTERMINATE_NAME = "Exterminate!"
EXTERMINATE_ORACLE_ID = "90b540ab-b05a-4d29-b896-7ff5da0b101d"
EXTERMINATE_TEMPLATE_ID = "p2-b2-34-exterminate-replicate-tap-dalek-v1"
EXTERMINATE_CAPABILITY = "casting.additional_cost.replicate_tap_untapped_dalek"
EXTERMINATE_REPLICATE_OP = "p2_b2_34_exterminate_replicate_trigger"
EXTERMINATE_REPLICATE_HANDLER_ID = "p2.b2_34.exterminate_replicate_trigger.v1"
EXTERMINATE_RETARGET_CHOICE_HANDLER_ID = "choice.p2_b2_34.exterminate_retarget.v1"
EXTERMINATE_REPLICATE_SEMANTIC_KEY = "p2_b2_34:exterminate_replicate:v1"
EXTERMINATE_REPLICATE_FIELD = "p2_b2_34_exterminate_replicate"
EXTERMINATE_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "permanent.destroy.effect",
    "life.change.effect",
)

P2_B2_34_CAPABILITIES: tuple[str, ...] = (
    RAMIREZ_CAPABILITY,
    EXTERMINATE_CAPABILITY,
)

P2_B2_34_ORACLE_IDS: dict[str, str] = {
    RAMIREZ_NAME: RAMIREZ_ORACLE_ID,
    EXTERMINATE_NAME: EXTERMINATE_ORACLE_ID,
}

P2_B2_34_OPS: frozenset[str] = frozenset({
    RAMIREZ_EXILE_OP,
    EXTERMINATE_REPLICATE_OP,
})


# ---------------------------------------------------------------------------
# 1. Ramirez DePietro, Pillager — combat damage to player -> exile & cast
# ---------------------------------------------------------------------------


def _effective_subtypes(host: Any, card: Any) -> frozenset[str]:
    effective = getattr(host, "_effective_card_data", None)
    data = effective(card) if callable(effective) else {}
    type_line = str((data or {}).get("type_line") or "")
    _, subtypes, _ = type_parts(type_line)
    normalized = {str(s).casefold() for s in subtypes}
    if "changeling" in {str(k).casefold() for k in ((data or {}).get("keywords") or ())}:
        normalized.add("pirate")
        normalized.add("dalek")
    return frozenset(normalized)


def _is_legal_creature_target(host: Any, actor: str, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    effective = getattr(host, "_effective_card_data", None)
    data = effective(card) if callable(effective) else {}
    types, _, _ = type_parts(str((data or {}).get("type_line") or ""))
    if "creature" not in {str(t).casefold() for t in types}:
        return False
    keywords = {str(k).casefold() for k in ((data or {}).get("keywords") or ())}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def legal_exterminate_creature_targets(host: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of legal battlefield creature targets for ``actor``."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if _is_legal_creature_target(host, actor, card):
            refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def bind_ramirez_pirate_exile_cast(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Ramirez's combat-damage trigger effect to the damaged player."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Ramirez trigger requires a resolving triggered ability")
    damaged_player = item.context.get("damaged_player") or item.context.get("target")
    if type(damaged_player) is not str or not damaged_player:
        raise ValueError("Ramirez trigger requires a damaged_player seat string")
    return {
        "op": RAMIREZ_EXILE_OP,
        "p2_b2_34_version": 1,
        "damaged_player": damaged_player,
        "_controller": item.controller,
    }


@dataclass(frozen=True, slots=True)
class RamirezPirateExileCastIntent:
    actor: str
    stack_ref: str
    damaged_player: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.damaged_player, self.reason)):
            raise SemanticNodeError(
                "Ramirez exile-cast intent requires nonempty actor, stack_ref, damaged_player, and reason"
            )


@dataclass(frozen=True, slots=True)
class RamirezPirateExileCastHandler:
    operation: str = RAMIREZ_EXILE_OP
    handler_id: str = RAMIREZ_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.impulse_access"
    rule_references: tuple[str, ...] = ("406.3", "510.2", "603.2c", "608.2c")
    capability_dependencies: tuple[str, ...] = RAMIREZ_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Ramirez exile-cast requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        damaged_player = effect.get("damaged_player")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticNodeError("Ramirez exile-cast requires damaged_player")
        intent = RamirezPirateExileCastIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            damaged_player=damaged_player,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_ramirez_pirate_exile_cast_intent(
    sink: Any,
    intent: RamirezPirateExileCastIntent,
) -> dict[str, Any]:
    """Exile the top card of ``damaged_player``'s library face-up with cast-only permission while exiled."""
    from ..impulse_access_model import ImpulseAccessDuration
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Ramirez exile-cast requires its current resolving stack trigger")

    damaged = sink.state.players.get(intent.damaged_player)
    if damaged is None or not damaged.in_game:
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}

    library = damaged.zones.get("library")
    if not library:
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}

    top_oid = library[-1]
    moved = ZoneTransitionOwner(sink).move_cards_simultaneously(
        [(top_oid, "exile")],
        reason=intent.reason,
        log=False,
    )
    if not moved:
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}
    card = moved[0]
    if card.zone != "exile":
        return {"damaged_player": intent.damaged_player, "exiled_ref": None}

    if not card.face_down and card.is_card_object:
        card.annotations["temporary_play_permission"] = {
            "player": intent.actor,
            "zone": "exile",
            "duration": ImpulseAccessDuration.UNTIL_USED.value,
            "not_before_turn_sequence": sink.state.turn_sequence,
            "linked_play_incarnation": card.logical_object_id,
            "allow_land": False,  # WotC ruling 2022-09-09 (#51979): cannot play lands.
            "allow_spell": True,
            "without_mana_cost": False,  # WotC ruling 2022-09-09 (#51980): pay all costs & normal timing.
            "source": RAMIREZ_CAPABILITY,
        }
        sink._log(
            intent.actor,
            "library.impulse_access",
            f"{intent.actor} exiled {card.ref} from {intent.damaged_player}'s library and may cast it as long as it remains exiled.",
            {
                "player": intent.actor,
                "damaged_player": intent.damaged_player,
                "object": card.ref,
                "allow_land": False,
                "allow_spell": True,
                "without_mana_cost": False,
                "duration": ImpulseAccessDuration.UNTIL_USED.value,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[card.object_id],
            changed_players=list(dict.fromkeys([intent.actor, intent.damaged_player])),
        )
    return {
        "damaged_player": intent.damaged_player,
        "exiled_ref": card.ref if not card.face_down else None,
        "exiled_object_id": card.object_id,
        "allow_land": False,
        "allow_spell": True,
    }


def ramirez_can_cast_exiled(
    host: Any,
    card: Any,
    seat: str,
    *,
    is_land_card: bool = False,
) -> bool:
    """Return True iff ``seat`` currently holds Ramirez's valid exile-cast permission for ``card``."""
    from ..impulse_access import temporary_play_permission_is_current

    if card is None or card.zone != "exile" or getattr(card, "face_down", False):
        return False
    perm = (card.annotations or {}).get("temporary_play_permission")
    if not isinstance(perm, Mapping):
        return False
    if perm.get("source") != RAMIREZ_CAPABILITY:
        return False
    if perm.get("player") != seat:
        return False
    if perm.get("allow_land") is not False or perm.get("allow_spell") is not True:
        return False
    if perm.get("without_mana_cost") is not False:
        return False
    if is_land_card:
        return False
    owner_state = host.state.players.get(card.owner)
    if owner_state is None or not owner_state.in_game:
        return False
    return bool(temporary_play_permission_is_current(host.state, seat, card, perm))


def collect_ramirez_combat_damage_triggers(host: Any, events: Sequence[Any]) -> tuple[Any, ...]:
    """Emit one trigger per damaged player per combat-damage batch for each live Ramirez source.

    Enforces CR 603.2c ("one or more Pirates you control deal combat damage to a player"):
    - Only combat damage (``combat=True``) that was actually dealt (``was_dealt=True``, ``dealt_amount > 0``).
    - Only damage to players (``target_kind == "player"``) — includes any active player (not just opponents).
    - Only sources with subtype ``Pirate`` (case-insensitive).
    - Deduplicated per ``(controller, damaged_player)`` within one damage batch.
    """
    from ..entity_models import StackItem

    if not events:
        return ()

    damaged_by_controller: dict[str, list[str]] = {}
    for ev in events:
        if not getattr(ev, "was_dealt", False) or getattr(ev, "dealt_amount", 0) <= 0:
            continue
        if not getattr(ev, "combat", False):
            continue
        if getattr(ev, "target_kind", None) != "player":
            continue
        target = getattr(ev, "target", None)
        ctrl = getattr(ev, "source_controller", None)
        if not isinstance(target, str) or target not in host.active_seats:
            continue
        if not isinstance(ctrl, str) or ctrl not in host.active_seats:
            continue
        subtypes = {str(s).casefold() for s in (getattr(ev, "source_subtypes", ()) or ())}
        if "pirate" not in subtypes:
            continue
        bucket = damaged_by_controller.setdefault(ctrl, [])
        if target not in bucket:
            bucket.append(target)

    if not damaged_by_controller:
        return ()

    items: list[StackItem] = []
    sources = sorted(
        host.state.cards.values(),
        key=lambda c: (str(c.ref), str(c.object_id)),
    )
    for source in sources:
        if source.zone != "battlefield" or getattr(source, "phased_out", False):
            continue
        if getattr(source, "face_down", False):
            continue
        ctrl = source.controller
        damaged_players = damaged_by_controller.get(ctrl)
        if not damaged_players:
            continue
        for program in host.semantics.programs_for_oracle(source.oracle_id):
            if program.active_zone != "battlefield" or program.event != "damage.dealt":
                continue
            if not any(
                isinstance(eff, Mapping) and eff.get("op") == RAMIREZ_EXILE_OP
                for eff in (program.effects or ())
            ):
                continue
            if not host.semantic_program_is_current_trusted(program):
                continue
            source_name = str(
                host._effective_card_data(source).get("name") or source.printed_name or source.ref
            )
            for target_player in damaged_players:
                ref = host._next_ref("S")
                items.append(
                    StackItem(
                        stack_id=host._stable_runtime_id("stack", ref),
                        ref=ref,
                        kind="triggered_ability",
                        controller=ctrl,
                        label=f"{source_name} — exile top card of {target_player}'s library",
                        visibility=list(host.seats),
                        source_object_id=source.object_id,
                        semantic_key=program.key,
                        context={
                            "event": "damage.dealt",
                            "combat": True,
                            "target": target_player,
                            "damaged_player": target_player,
                            "source": source.ref,
                            "source_object_id": source.object_id,
                            "source_logical_object_id": source.logical_object_id,
                        },
                    )
                )
    return tuple(items)


# ---------------------------------------------------------------------------
# 2. Exterminate! — Replicate: Tap an untapped Dalek you control
# ---------------------------------------------------------------------------


def eligible_exterminate_daleks(host: Any, seat: str) -> tuple[Any, ...]:
    """Return sorted untapped, unphased battlefield Daleks controlled by ``seat``.

    CR 302.6: summoning sickness does NOT prevent tapping a creature to pay
    Replicate's nonmana additional cost.
    """
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    eligible: list[Any] = []
    for obj_id in player.zones.get("battlefield", ()):
        card = host.state.cards.get(obj_id)
        if card is None or card.zone != "battlefield":
            continue
        if card.controller != seat:
            continue
        if getattr(card, "phased_out", False) or getattr(card, "face_down", False):
            continue
        if getattr(card, "tapped", False):
            continue
        if "dalek" not in _effective_subtypes(host, card):
            continue
        eligible.append(card)
    eligible.sort(key=lambda c: (str(c.ref), str(c.object_id)))
    return tuple(eligible)


def pay_exterminate_replicate_cost(
    host: Any,
    seat: str,
    dalek_refs: Sequence[str],
) -> dict[str, Any]:
    """Validate and pay Exterminate!'s Replicate cost by tapping distinct untapped Daleks.

    Returns an immutable payment fact mapping recording count and tapped identities.
    Raises ``SemanticNodeError`` if any ref is duplicated, missing, tapped, phased out,
    controlled by another player, or not a Dalek.
    """
    if not isinstance(dalek_refs, (list, tuple)):
        raise SemanticNodeError("Exterminate! replicate dalek_refs must be a sequence")
    seen_refs: set[str] = set()
    eligible_by_ref = {c.ref: c for c in eligible_exterminate_daleks(host, seat)}
    chosen: list[Any] = []
    for ref in dalek_refs:
        if type(ref) is not str or not ref:
            raise SemanticNodeError("Exterminate! replicate Dalek ref must be a nonempty string")
        if ref in seen_refs:
            raise SemanticNodeError(f"Duplicate Dalek ref {ref!r} in Exterminate! replicate payment")
        seen_refs.add(ref)
        card = eligible_by_ref.get(ref)
        if card is None:
            raise SemanticNodeError(f"{ref!r} is not an eligible untapped Dalek controlled by {seat}")
        chosen.append(card)

    tapped_oids: list[str] = []
    tapped_refs: list[str] = []
    tapped_logical_ids: list[str] = []
    for card in chosen:
        card.tapped = True
        tapped_oids.append(card.object_id)
        tapped_refs.append(card.ref)
        tapped_logical_ids.append(card.logical_object_id)
        host._log(
            seat,
            "permanent.tap",
            f"{card.ref} tapped to pay Exterminate! replicate cost.",
            {
                "object": card.ref,
                "player": seat,
                "reason": "replicate_cost",
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "schema_version": 1,
        "kind": "tap_untapped_dalek",
        "count": len(chosen),
        "tapped_object_ids": tuple(tapped_oids),
        "tapped_refs": tuple(tapped_refs),
        "tapped_logical_ids": tuple(tapped_logical_ids),
    }


def validate_exterminate_replicate_fact(fact: Any) -> dict[str, Any]:
    """Validate an Exterminate! replicate payment fact mapping."""
    if not isinstance(fact, Mapping):
        raise ValueError("Exterminate! replicate fact must be a mapping")
    if fact.get("schema_version") != 1 or fact.get("kind") != "tap_untapped_dalek":
        raise ValueError("Exterminate! replicate fact schema or kind mismatch")
    count = fact.get("count")
    if type(count) is not int or count < 0:
        raise ValueError("Exterminate! replicate count must be a non-negative integer")
    tapped_oids = tuple(fact.get("tapped_object_ids") or ())
    tapped_refs = tuple(fact.get("tapped_refs") or ())
    tapped_logical_ids = tuple(fact.get("tapped_logical_ids") or ())
    if (
        len(tapped_oids) != count
        or len(tapped_refs) != count
        or len(tapped_logical_ids) != count
        or len(set(tapped_oids)) != count
    ):
        raise ValueError("Exterminate! replicate tapped identities do not match count")
    return {
        "schema_version": 1,
        "kind": "tap_untapped_dalek",
        "count": count,
        "tapped_object_ids": tapped_oids,
        "tapped_refs": tapped_refs,
        "tapped_logical_ids": tapped_logical_ids,
    }


def exterminate_replicate_trigger_items(
    host: Any,
    *,
    spell: Any,
    card: Any,
    program: Any,
    replicate_fact: Mapping[str, Any],
) -> tuple[Any, ...]:
    """Build the single Replicate cast trigger for Exterminate! when ``count >= 1``.

    The trigger carries an immutable snapshot copy template (CR 707.10) so it still
    creates all ``count`` copies even if the original spell is countered or leaves
    the stack before the trigger resolves.
    """
    from ..entity_models import StackItem
    from ..storm import spell_copy_template

    fact = validate_exterminate_replicate_fact(replicate_fact)
    count = fact["count"]
    if count == 0:
        return ()
    template = spell_copy_template(host, spell, program)
    template["original_card_oracle_id"] = card.oracle_id
    template["original_card_printed_name"] = card.printed_name
    ref = host._next_ref("S")
    item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=spell.controller,
        label=f"{spell.label} — Replicate",
        source_object_id=card.object_id,
        semantic_key=EXTERMINATE_REPLICATE_SEMANTIC_KEY,
        visibility=list(host.seats),
        context={
            "event": "spell.cast",
            "copy_count": count,
            "copy_template": template,
            EXTERMINATE_REPLICATE_FIELD: fact,
            "exterminate_retarget": True,
        },
    )
    return (item,)


def bind_exterminate_replicate_trigger(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Exterminate!'s replicate trigger effect with its locked copy count and template."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Exterminate! replicate requires a resolving triggered ability")
    fact = validate_exterminate_replicate_fact(item.context.get(EXTERMINATE_REPLICATE_FIELD))
    count = fact["count"]
    template = item.context.get("copy_template")
    if count < 1 or not isinstance(template, Mapping):
        raise ValueError("Exterminate! replicate trigger lost its copy template")
    return {
        "op": EXTERMINATE_REPLICATE_OP,
        "p2_b2_34_version": 1,
        "player": item.controller,
        "copy_count": count,
        "original_targets": list(template.get("targets") or ()),
        "subtype": str(raw_effect.get("subtype") or "dalek"),
    }


@dataclass(frozen=True, slots=True)
class ExterminateReplicateCopiesIntent:
    actor: str
    stack_ref: str
    copy_count: int
    chosen_targets: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "Exterminate! replicate intent requires nonempty actor, stack_ref, and reason"
            )
        if type(self.copy_count) is not int or self.copy_count < 1:
            raise SemanticNodeError("Exterminate! replicate copy_count must be a positive integer")
        if len(self.chosen_targets) != self.copy_count:
            raise SemanticNodeError("Exterminate! chosen_targets length must equal copy_count")
        for ref in self.chosen_targets:
            if type(ref) is not str or not ref:
                raise SemanticNodeError("Exterminate! copy target ref must be a nonempty string")


@dataclass(frozen=True, slots=True)
class ExterminateReplicateTriggerHandler:
    operation: str = EXTERMINATE_REPLICATE_OP
    handler_id: str = EXTERMINATE_REPLICATE_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    rule_references: tuple[str, ...] = ("115.7d", "702.56a", "702.56b", "707.10")
    capability_dependencies: tuple[str, ...] = EXTERMINATE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Exterminate! replicate requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        copy_count = effect.get("copy_count")
        chosen_targets = effect.get("chosen_targets")
        if type(copy_count) is not int or copy_count < 1:
            raise SemanticNodeError("Exterminate! replicate requires positive copy_count")
        if not isinstance(chosen_targets, (list, tuple)) or len(chosen_targets) != copy_count:
            raise SemanticNodeError("Exterminate! replicate requires chosen_targets matching copy_count")
        intent = ExterminateReplicateCopiesIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            copy_count=copy_count,
            chosen_targets=tuple(str(t) for t in chosen_targets),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_exterminate_replicate_copies_intent(
    sink: Any,
    intent: ExterminateReplicateCopiesIntent,
) -> tuple[str, ...]:
    """Create ``intent.copy_count`` spell copies of Exterminate! on the stack with chosen targets."""
    from ..designated_construction import IdentitySnapshot
    from ..entity_models import CardInstance, StackItem

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Exterminate! replicate requires its current resolving stack trigger")

    template = item.context.get("copy_template")
    if not isinstance(template, Mapping):
        raise SemanticNodeError("Exterminate! replicate trigger lost its copy_template")

    fact = validate_exterminate_replicate_fact(item.context.get(EXTERMINATE_REPLICATE_FIELD))
    if fact["count"] != intent.copy_count:
        raise SemanticNodeError("Exterminate! replicate copy_count does not match payment fact")

    orig_targets = list(template.get("targets") or ())
    legal_refs = set(legal_exterminate_creature_targets(sink, intent.actor))
    for t_ref in intent.chosen_targets:
        if t_ref not in legal_refs and t_ref not in orig_targets:
            raise SemanticNodeError(f"Illegal target {t_ref!r} for Exterminate! replicate copy")

    orig_card = sink.state.cards.get(template.get("card_object_id"))
    oracle_id = (
        str(template.get("original_card_oracle_id") or "")
        or (orig_card.oracle_id if orig_card is not None else EXTERMINATE_ORACLE_ID)
    )
    printed_name = (
        str(template.get("original_card_printed_name") or "")
        or (orig_card.printed_name if orig_card is not None else EXTERMINATE_NAME)
    )
    rec = sink.card_db.lookup(printed_name) if getattr(sink, "card_db", None) is not None else None

    created_stack_refs: list[str] = []
    # Append copies above the resolving trigger; caller pops resolving trigger afterwards.
    for idx, target_ref in enumerate(intent.chosen_targets, 1):
        copy_card_ref = sink._next_ref("C")
        copy_oid = sink._stable_runtime_id("card", copy_card_ref)
        copy_card = CardInstance(
            object_id=copy_oid,
            ref=copy_card_ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            owner=intent.actor,
            controller=intent.actor,
            zone="stack",
            is_token=False,
            object_kind="spell_copy",
            initial_identity=IdentitySnapshot.capture(rec) if rec is not None else (
                orig_card.initial_identity if orig_card is not None else None
            ),
            zone_timestamp=sink._next_zone_timestamp(),
            known_to=list(sink.seats),
            revealed_to=list(sink.seats),
        )
        sink.state.cards[copy_oid] = copy_card

        target_obj = sink._resolve_object(intent.actor, target_ref, zones={"battlefield"})
        target_snapshots: dict[str, Any] = {}
        if target_obj is not None:
            snapshot_fn = getattr(sink, "_target_snapshot", None)
            if callable(snapshot_fn):
                target_snapshots[target_ref] = snapshot_fn(target_ref)
            else:
                target_snapshots[target_ref] = {
                    "ref": target_obj.ref,
                    "object_id": target_obj.object_id,
                    "logical_object_id": target_obj.logical_object_id,
                    "zone_change_counter": target_obj.zone_change_counter,
                    "zone": target_obj.zone,
                    "controller": target_obj.controller,
                }
        elif isinstance(template.get("target_snapshots"), Mapping):
            target_snapshots = copy.deepcopy(dict(template["target_snapshots"]))

        stack_ref = sink._next_ref("S")
        copy_item = StackItem(
            stack_id=sink._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell_copy",
            controller=intent.actor,
            label=f"{template.get('label') or printed_name} (copy {idx})",
            card_object_id=copy_oid,
            semantic_key=template.get("semantic_key"),
            targets=[target_ref],
            modes=copy.deepcopy(list(template.get("modes") or ())),
            x_value=template.get("x_value"),
            default_destination=template.get("default_destination"),
            visibility=list(sink.seats),
            context={
                "source_spell_ref": template.get("source_spell_ref"),
                "target_groups": {"target_0": [target_ref]},
                "target_snapshots": target_snapshots,
                "targets_revalidated": False,
                "replicate_copy_index": idx,
            },
        )
        sink.state.stack.append(copy_item)
        created_stack_refs.append(stack_ref)
        sink._log(
            intent.actor,
            "stack.copy",
            f"{intent.actor} copied {printed_name} targeting {target_ref}.",
            {
                "stack": stack_ref,
                "source_spell": template.get("source_spell_ref"),
                "target": target_ref,
                "copy_index": idx,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[copy_oid],
        )

    return tuple(created_stack_refs)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_34_HANDLERS: tuple[Any, ...] = (
    RamirezPirateExileCastHandler(),
    ExterminateReplicateTriggerHandler(),
)

P2_B2_34_INTENT_TYPES = (
    RamirezPirateExileCastIntent,
    ExterminateReplicateCopiesIntent,
)


def execute_p2_b2_34_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, RamirezPirateExileCastIntent):
        return intent.actor, execute_ramirez_pirate_exile_cast_intent(sink, intent)
    if isinstance(intent, ExterminateReplicateCopiesIntent):
        return intent.actor, execute_exterminate_replicate_copies_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_34 intent {type(intent).__name__}")


def bind_p2_b2_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == RAMIREZ_EXILE_OP:
        return bind_ramirez_pirate_exile_cast(host, item, raw_effect)
    if op == EXTERMINATE_REPLICATE_OP:
        return bind_exterminate_replicate_trigger(host, item, raw_effect)
    return None


__all__ = [
    "LUCK_BOBBLEHEAD_CAPABILITY",
    "LUCK_BOBBLEHEAD_HANDLER_ID",
    "LUCK_BOBBLEHEAD_NAME",
    "LUCK_BOBBLEHEAD_OP",
    "LUCK_BOBBLEHEAD_ORACLE_ID",
    "LUCK_BOBBLEHEAD_RUNTIME_DEPS",
    "LUCK_BOBBLEHEAD_TEMPLATE_ID",
    "LuckBobbleheadRollHandler",
    "LuckBobbleheadRollIntent",
    "P2_B1_25_CAPABILITIES",
    "P2_B1_25_HANDLERS",
    "P2_B1_25_INTENT_TYPES",
    "P2_B1_25_OPS",
    "PERCEPTION_BOBBLEHEAD_CAPABILITY",
    "PERCEPTION_BOBBLEHEAD_HANDLER_ID",
    "PERCEPTION_BOBBLEHEAD_MAX_MV",
    "PERCEPTION_BOBBLEHEAD_NAME",
    "PERCEPTION_BOBBLEHEAD_OP",
    "PERCEPTION_BOBBLEHEAD_ORACLE_ID",
    "PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS",
    "PERCEPTION_BOBBLEHEAD_TEMPLATE_ID",
    "PERCEPTION_OPTION_PREFIX",
    "PerceptionBobbleheadCastAndBottomIntent",
    "PerceptionBobbleheadFinishIntent",
    "bind_p2_b1_25_effect",
    "count_controlled_bobbleheads",
    "execute_luck_bobblehead_roll_intent",
    "execute_p2_b1_25_intent",
    "execute_perception_bobblehead_cast_intent",
    "execute_perception_bobblehead_finish_intent",
    "perception_bobblehead_cast_options",
    "perception_bobblehead_option_pairs",
    "EXTERMINATE_CAPABILITY",
    "EXTERMINATE_NAME",
    "EXTERMINATE_ORACLE_ID",
    "EXTERMINATE_REPLICATE_FIELD",
    "EXTERMINATE_REPLICATE_HANDLER_ID",
    "EXTERMINATE_REPLICATE_OP",
    "EXTERMINATE_REPLICATE_SEMANTIC_KEY",
    "EXTERMINATE_RETARGET_CHOICE_HANDLER_ID",
    "EXTERMINATE_RUNTIME_DEPS",
    "EXTERMINATE_TEMPLATE_ID",
    "ExterminateReplicateCopiesIntent",
    "ExterminateReplicateTriggerHandler",
    "P2_B2_34_CAPABILITIES",
    "P2_B2_34_HANDLERS",
    "P2_B2_34_INTENT_TYPES",
    "P2_B2_34_OPS",
    "P2_B2_34_ORACLE_IDS",
    "RAMIREZ_CAPABILITY",
    "RAMIREZ_EXILE_HANDLER_ID",
    "RAMIREZ_EXILE_OP",
    "RAMIREZ_NAME",
    "RAMIREZ_ORACLE_ID",
    "RAMIREZ_RUNTIME_DEPS",
    "RAMIREZ_TEMPLATE_ID",
    "RamirezPirateExileCastHandler",
    "RamirezPirateExileCastIntent",
    "bind_exterminate_replicate_trigger",
    "bind_p2_b2_34_effect",
    "bind_ramirez_pirate_exile_cast",
    "collect_ramirez_combat_damage_triggers",
    "eligible_exterminate_daleks",
    "execute_exterminate_replicate_copies_intent",
    "execute_p2_b2_34_intent",
    "execute_ramirez_pirate_exile_cast_intent",
    "exterminate_replicate_trigger_items",
    "legal_exterminate_creature_targets",
    "pay_exterminate_replicate_cost",
    "ramirez_can_cast_exiled",
    "validate_exterminate_replicate_fact",
]
