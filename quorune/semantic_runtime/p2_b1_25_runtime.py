"""Stage B real runtime handlers and intents for P2 Batch 1 ``p2-sb-15`` (``p2-b1-25``).

1. Luck Bobblehead (``d870a93a-8399-4004-9b45-2b49b001f165``, PIP)
   - ``{1}, {T}: Roll X six-sided dice, where X is the number of Bobbleheads you control.
     Create a tapped Treasure token for each even result. If you rolled 6 exactly seven
     times, you win the game.``
   - Official Scryfall rulings (2024-03-08):
     * 68462: X is determined only once, as the ability resolves.
     * 68464: Win only if you rolled 6 **exactly** seven times during this single resolution;
       previous die rolls don't count.

2. Perception Bobblehead (``f0bcdc43-c43d-4ce7-a283-b8dcab4fc497``, PIP)
   - ``{3}, {T}: Look at the top X cards of your library, where X is the number of
     Bobbleheads you control. You may cast a spell with mana value 3 or less from among
     them without paying its mana cost. Put the rest on the bottom of your library in a
     random order.``
   - Official Scryfall rulings (2024-03-08):
     * 76055: If a spell cast has {X} in its mana cost, X must be 0.
     * 76056: No alternative costs allowed; optional/mandatory additional costs may/must be paid.
     * 76057: Choice is made during resolution; timing restrictions based on card types are ignored.
     * 76058: X is determined only once, as the ability resolves.

Choice handler for Perception Bobblehead lives in
``quorune.semantic_choices.p2_b1_25_choices`` to avoid circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError, StateInvariantError
from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, WinGameIntent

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
]
