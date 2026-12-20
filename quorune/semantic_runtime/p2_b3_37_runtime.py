"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-97`` (``p2-b3-37``).

Cards covered:
1. The Ruinous Powers (``283054ed-5fbd-4202-bc02-294079aaff03``, 40K)
   - ``At the beginning of your upkeep, choose an opponent at random. Exile the
     top card of that player's library. Until end of turn, you may play that
     card and you may spend mana as though it were mana of any color to cast
     it. When you cast a spell this way, its owner loses life equal to its
     mana value.``
   - Chooses an active opponent deterministically at random (seeded from game
     state), exiles the top card of that opponent's library, records an
     end-of-turn play permission annotation granting any-color mana spending
     and flagging the reflexive life-loss trigger when cast as a spell.
   - Reflexive trigger causes the exiled card's owner to lose life equal to
     its mana value.

2. Their Number Is Legion (``8cd45064-2ad9-4247-902e-aefaf3bc1a43``, 40K)
   - ``Create X tapped 2/2 black Necron Warrior artifact creature tokens, then
     you gain life equal to the number of artifacts you control. Exile Their
     Number Is Legion.``
   - ``You may cast this card from your graveyard.``
   - Creates X tapped 2/2 black Necron Warrior artifact creature tokens, counts
     all artifact permanents controlled by the caster (including the newly
     created tokens), gains life equal to that count, and exiles Their Number
     Is Legion.
   - Provides a pure graveyard cast permission helper.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
import re
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_RUINOUS_POWERS_ORACLE_ID = "283054ed-5fbd-4202-bc02-294079aaff03"
THE_RUINOUS_POWERS_NAME = "The Ruinous Powers"
THE_RUINOUS_POWERS_CAPABILITY = "trigger.upkeep.the_ruinous_powers_random_exile_play"
THE_RUINOUS_POWERS_TEMPLATE_ID = "p2-b3-37-the-ruinous-powers-upkeep-v1"
THE_RUINOUS_POWERS_OP = "p2_b3_37_the_ruinous_powers_upkeep"
THE_RUINOUS_POWERS_CAST_TRIGGER_OP = "p2_b3_37_the_ruinous_powers_cast_trigger"
THE_RUINOUS_POWERS_HANDLER_ID = "choice.p2_b3_37.the_ruinous_powers_upkeep.v1"
THE_RUINOUS_POWERS_CAST_TRIGGER_HANDLER_ID = (
    "choice.p2_b3_37.the_ruinous_powers_cast_trigger.v1"
)
THE_RUINOUS_POWERS_PERMISSION_KIND = "p2_b3_37_ruinous_powers_play_permission"
THE_RUINOUS_POWERS_EXILED_EVENT = "p2.b3_37.the_ruinous_powers.exiled"
THE_RUINOUS_POWERS_LIFE_LOSS_EVENT = "p2.b3_37.the_ruinous_powers.cast_life_loss"

THEIR_NUMBER_IS_LEGION_ORACLE_ID = "8cd45064-2ad9-4247-902e-aefaf3bc1a43"
THEIR_NUMBER_IS_LEGION_NAME = "Their Number Is Legion"
THEIR_NUMBER_IS_LEGION_CAPABILITY = "spell.their_number_is_legion.tokens_life_exile"
THEIR_NUMBER_IS_LEGION_TEMPLATE_ID = "p2-b3-37-their-number-is-legion-resolve-v1"
THEIR_NUMBER_IS_LEGION_PERMISSION_TEMPLATE_ID = (
    "p2-b3-37-their-number-is-legion-graveyard-permission-v1"
)
THEIR_NUMBER_IS_LEGION_OP = "p2_b3_37_their_number_is_legion_resolve"
THEIR_NUMBER_IS_LEGION_PERMISSION_OP = (
    "p2_b3_37_their_number_is_legion_graveyard_permission"
)
THEIR_NUMBER_IS_LEGION_HANDLER_ID = "choice.p2_b3_37.their_number_is_legion.v1"
THEIR_NUMBER_IS_LEGION_PERMISSION_HANDLER_ID = (
    "choice.p2_b3_37.their_number_is_legion_permission.v1"
)
THEIR_NUMBER_IS_LEGION_RESOLVED_EVENT = "p2.b3_37.their_number_is_legion.resolved"

P2_B3_37_ORACLE_IDS: dict[str, str] = {
    THE_RUINOUS_POWERS_NAME: THE_RUINOUS_POWERS_ORACLE_ID,
    THEIR_NUMBER_IS_LEGION_NAME: THEIR_NUMBER_IS_LEGION_ORACLE_ID,
}

P2_B3_37_OPS: frozenset[str] = frozenset(
    {
        THE_RUINOUS_POWERS_OP,
        THE_RUINOUS_POWERS_CAST_TRIGGER_OP,
        THEIR_NUMBER_IS_LEGION_OP,
        THEIR_NUMBER_IS_LEGION_PERMISSION_OP,
    }
)

NECRON_WARRIOR_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Necron Warrior",
    "type_line": "Token Artifact Creature — Necron Warrior",
    "types": ["Artifact", "Creature"],
    "subtypes": ["Necron", "Warrior"],
    "supertypes": [],
    "colors": ["B"],
    "power": 2,
    "toughness": 2,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
}

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _card_by_object_id(sink: Any, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    return sink.state.cards.get(object_id)


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "printed_name", None):
        lookup_fn = getattr(db, "lookup", None)
        if callable(lookup_fn):
            rec = lookup_fn(card.printed_name)
            if rec is not None and isinstance(getattr(rec, "type_line", None), str):
                return rec.type_line
    return str(getattr(card, "type_line", "") or "")


def _mana_value_from_cost(mana_cost: str | None) -> int:
    if not mana_cost:
        return 0
    total = 0
    for symbol in _MANA_SYMBOL_RE.findall(str(mana_cost)):
        sym = symbol.strip().upper()
        if not sym or sym in {"X", "Y", "Z"}:
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            numeric = next((int(p) for p in parts if p.isdigit()), None)
            total += numeric if numeric is not None else 1
        else:
            total += 1
    return total


def _card_mana_value(host: Any, card: Any) -> int:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            mv = data.get("mana_value")
            if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                return max(0, int(mv))
            cmc = data.get("cmc")
            if isinstance(cmc, (int, float)) and not isinstance(cmc, bool):
                return max(0, int(cmc))
            cost = data.get("mana_cost")
            if isinstance(cost, str) and cost:
                return _mana_value_from_cost(cost)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        mv = ann.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return max(0, int(mv))
        cost = ann.get("mana_cost")
        if isinstance(cost, str) and cost:
            return _mana_value_from_cost(cost)
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "printed_name", None):
        lookup_fn = getattr(db, "lookup", None)
        if callable(lookup_fn):
            rec = lookup_fn(card.printed_name)
            if rec is not None:
                mv = getattr(rec, "mana_value", None)
                if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                    return max(0, int(mv))
                cost = getattr(rec, "mana_cost", None)
                if isinstance(cost, str) and cost:
                    return _mana_value_from_cost(cost)
    return 0


def is_artifact_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    types, _, _ = type_parts(tl)
    return "artifact" in {t.lower() for t in types}


def _active_opponent_order(host: Any, actor: str) -> tuple[str, ...]:
    ordered = apnap_order(tuple(host.state.turn_order), actor)
    return tuple(
        seat
        for seat in ordered
        if seat != actor
        and seat in host.state.players
        and getattr(host.state.players[seat], "in_game", False)
    )


def _library_top_card(sink: Any, player: str) -> Any | None:
    player_obj = sink.state.players.get(player)
    if player_obj is not None and isinstance(getattr(player_obj, "zones", None), Mapping):
        zone_ids = list(player_obj.zones.get("library") or ())
        if zone_ids:
            return sink.state.cards.get(zone_ids[-1])
    return None


def _emit_event(
    sink: Any,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    actor: str,
    changed_players: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            kind,
            message,
            dict(details),
            importance=2,
            changed_players=changed_players or [],
        )


def _move_to_zone(
    sink: Any,
    card: Any,
    target_zone: str,
    *,
    exiling_controller: str | None = None,
    reason: str = "",
) -> bool:
    move_fn = getattr(sink, "move_card", None) or getattr(sink, "_move_card", None)
    if callable(move_fn):
        kwargs: dict[str, Any] = {}
        if exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        if reason:
            kwargs["reason"] = reason
        try:
            move_fn(card.object_id, target_zone, **kwargs)
            return True
        except TypeError:
            # Fallback if move_card doesn't accept reason/exiling_controller kwargs
            move_fn(card.object_id, target_zone)
            return True
    return False


def has_ruinous_powers_play_permission(
    state: Any,
    actor: str,
    card_ref: str,
    *,
    turn_number: int | None = None,
) -> dict[str, Any] | None:
    """Return active The Ruinous Powers play permission annotation if valid."""
    current_turn = getattr(state, "turn_sequence", None) if turn_number is None else turn_number
    for ann in getattr(state, "annotations", ()) or ():
        if not isinstance(ann, Mapping):
            continue
        if ann.get("kind") != THE_RUINOUS_POWERS_PERMISSION_KIND:
            continue
        if ann.get("controller") != actor or ann.get("card_ref") != card_ref:
            continue
        if ann.get("consumed"):
            continue
        if current_turn is not None and ann.get("turn_number") != current_turn:
            continue
        return dict(ann)
    return None


def can_cast_their_number_is_legion_from_graveyard(
    state: Any,
    actor: str,
    card: Any,
) -> bool:
    """Static permission: you may cast Their Number Is Legion from your graveyard."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "graveyard":
        return False
    if getattr(card, "owner", None) != actor:
        return False
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    return name == THEIR_NUMBER_IS_LEGION_NAME


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheRuinousPowersUpkeepIntent:
    actor: str
    source_object_id: str | None = None
    source_ref: str | None = None
    reason: str = THE_RUINOUS_POWERS_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("The Ruinous Powers intent requires nonempty actor")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("The Ruinous Powers intent requires nonempty reason")


@dataclass(frozen=True, slots=True)
class TheRuinousPowersCastTriggerIntent:
    actor: str
    owner: str
    card_ref: str
    mana_value: int
    source_ref: str | None = None
    reason: str = THE_RUINOUS_POWERS_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("The Ruinous Powers cast trigger requires nonempty actor")
        if type(self.owner) is not str or not self.owner:
            raise SemanticNodeError("The Ruinous Powers cast trigger requires nonempty owner")
        if type(self.card_ref) is not str or not self.card_ref:
            raise SemanticNodeError("The Ruinous Powers cast trigger requires nonempty card_ref")
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise SemanticNodeError("The Ruinous Powers cast trigger requires non-negative mana_value")


@dataclass(frozen=True, slots=True)
class TheirNumberIsLegionResolveIntent:
    actor: str
    x_value: int
    source_object_id: str | None = None
    source_ref: str | None = None
    reason: str = THEIR_NUMBER_IS_LEGION_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Their Number Is Legion intent requires nonempty actor")
        if type(self.x_value) is not int or self.x_value < 0:
            raise SemanticNodeError("Their Number Is Legion intent requires non-negative x_value")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Their Number Is Legion intent requires nonempty reason")


P2_B3_37_INTENT_TYPES: tuple[type, ...] = (
    TheRuinousPowersUpkeepIntent,
    TheRuinousPowersCastTriggerIntent,
    TheirNumberIsLegionResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_37_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TheRuinousPowersUpkeepIntent):
        return intent.actor, _execute_ruinous_powers_upkeep(sink, intent)
    if isinstance(intent, TheRuinousPowersCastTriggerIntent):
        return intent.actor, _execute_ruinous_powers_cast_trigger(sink, intent)
    if isinstance(intent, TheirNumberIsLegionResolveIntent):
        return intent.actor, _execute_their_number_is_legion_resolve(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-37 intent: {intent!r}")


def _execute_ruinous_powers_upkeep(
    sink: Any,
    intent: TheRuinousPowersUpkeepIntent,
) -> dict[str, Any]:
    opponents = _active_opponent_order(sink, intent.actor)
    if not opponents:
        _emit_event(
            sink,
            THE_RUINOUS_POWERS_EXILED_EVENT,
            f"{THE_RUINOUS_POWERS_NAME}: no active opponent to choose.",
            {
                "controller": intent.actor,
                "chosen_opponent": None,
                "exiled_ref": None,
                "exiled_name": None,
                "owner": None,
                "mana_value": None,
                "spend_mana_as_any_color": False,
                "turn_number": int(getattr(sink.state, "turn_sequence", 0)),
            },
            actor=intent.actor,
            changed_players=[intent.actor],
        )
        return {
            "chosen_opponent": None,
            "exiled_ref": None,
            "owner": None,
            "mana_value": None,
            "permission_granted": False,
        }

    rng = Random(
        f"{sink.state.config.seed}|p2_b3_37:the_ruinous_powers:v1|"
        f"{sink.state.revision}|{sink.state.event_sequence}|{intent.actor}|"
        f"{intent.source_ref or intent.source_object_id or ''}"
    )
    chosen_opponent = rng.choice(opponents)
    top_card = _library_top_card(sink, chosen_opponent)
    turn_number = int(getattr(sink.state, "turn_sequence", 0))

    if top_card is None:
        _emit_event(
            sink,
            THE_RUINOUS_POWERS_EXILED_EVENT,
            f"{THE_RUINOUS_POWERS_NAME}: {chosen_opponent}'s library is empty.",
            {
                "controller": intent.actor,
                "chosen_opponent": chosen_opponent,
                "exiled_ref": None,
                "exiled_name": None,
                "owner": chosen_opponent,
                "mana_value": None,
                "spend_mana_as_any_color": False,
                "turn_number": turn_number,
            },
            actor=intent.actor,
            changed_players=[intent.actor, chosen_opponent],
        )
        return {
            "chosen_opponent": chosen_opponent,
            "exiled_ref": None,
            "owner": chosen_opponent,
            "mana_value": None,
            "permission_granted": False,
        }

    mv = _card_mana_value(sink, top_card)
    exiled_ref = str(top_card.ref)
    exiled_name = str(getattr(top_card, "printed_name", "") or "")
    owner = str(getattr(top_card, "owner", chosen_opponent))
    _move_to_zone(
        sink,
        top_card,
        "exile",
        exiling_controller=intent.actor,
        reason=intent.reason,
    )

    permission: dict[str, Any] = {
        "kind": THE_RUINOUS_POWERS_PERMISSION_KIND,
        "controller": intent.actor,
        "owner": owner,
        "card_ref": exiled_ref,
        "card_object_id": str(top_card.object_id),
        "card_logical_object_id": str(getattr(top_card, "logical_object_id", "") or ""),
        "card_name": exiled_name,
        "mana_value": mv,
        "source_ref": intent.source_ref,
        "turn_number": turn_number,
        "spend_mana_as_any_color": True,
        "life_loss_on_cast": True,
        "consumed": False,
    }
    annotations = getattr(sink.state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(permission)

    _emit_event(
        sink,
        THE_RUINOUS_POWERS_EXILED_EVENT,
        (
            f"{THE_RUINOUS_POWERS_NAME}: chose {chosen_opponent} at random and "
            f"exiled {exiled_name or exiled_ref}; {intent.actor} may play it "
            f"until end of turn."
        ),
        {
            "controller": intent.actor,
            "chosen_opponent": chosen_opponent,
            "exiled_ref": exiled_ref,
            "exiled_name": exiled_name,
            "owner": owner,
            "mana_value": mv,
            "spend_mana_as_any_color": True,
            "turn_number": turn_number,
        },
        actor=intent.actor,
        changed_players=[intent.actor, chosen_opponent],
    )
    return {
        "chosen_opponent": chosen_opponent,
        "exiled_ref": exiled_ref,
        "owner": owner,
        "mana_value": mv,
        "permission_granted": True,
    }


def _execute_ruinous_powers_cast_trigger(
    sink: Any,
    intent: TheRuinousPowersCastTriggerIntent,
) -> dict[str, Any]:
    owner_player = sink.state.players.get(intent.owner)
    life_lost = 0
    if owner_player is not None and getattr(owner_player, "in_game", False) and intent.mana_value > 0:
        owner_player.life -= intent.mana_value
        life_lost = intent.mana_value

    for ann in getattr(sink.state, "annotations", ()) or ():
        if (
            isinstance(ann, dict)
            and ann.get("kind") == THE_RUINOUS_POWERS_PERMISSION_KIND
            and ann.get("controller") == intent.actor
            and ann.get("card_ref") == intent.card_ref
        ):
            ann["consumed"] = True

    changed = [intent.actor]
    if intent.owner not in changed:
        changed.append(intent.owner)
    _emit_event(
        sink,
        THE_RUINOUS_POWERS_LIFE_LOSS_EVENT,
        (
            f"{THE_RUINOUS_POWERS_NAME}: {intent.owner} lost {life_lost} life "
            f"(mana value {intent.mana_value}) after {intent.actor} cast "
            f"{intent.card_ref}."
        ),
        {
            "caster": intent.actor,
            "owner": intent.owner,
            "card_ref": intent.card_ref,
            "mana_value": intent.mana_value,
            "life_lost": life_lost,
        },
        actor=intent.actor,
        changed_players=changed,
    )
    return {
        "caster": intent.actor,
        "owner": intent.owner,
        "card_ref": intent.card_ref,
        "mana_value": intent.mana_value,
        "life_lost": life_lost,
    }


def _execute_their_number_is_legion_resolve(
    sink: Any,
    intent: TheirNumberIsLegionResolveIntent,
) -> dict[str, Any]:
    created_refs: list[str] = []
    if intent.x_value > 0:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.actor,
            name="Necron Warrior",
            quantity=intent.x_value,
            tapped=True,
            characteristics=dict(NECRON_WARRIOR_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        created_refs = [str(r) for r in (refs or ())]

    artifact_count = sum(
        1
        for card in sink.state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == intent.actor
        and not getattr(card, "phased_out", False)
        and is_artifact_card(sink, card)
    )

    life_gained = 0
    actor_player = sink.state.players.get(intent.actor)
    if actor_player is not None and artifact_count > 0:
        actor_player.life += artifact_count
        life_gained = artifact_count

    source_card = _card_by_object_id(sink, intent.source_object_id)
    if source_card is None and intent.source_ref:
        source_card = _card_by_ref(sink, intent.source_ref)
    exiled_self = False
    if source_card is not None and getattr(source_card, "zone", None) != "exile":
        exiled_self = _move_to_zone(
            sink,
            source_card,
            "exile",
            exiling_controller=intent.actor,
            reason=intent.reason,
        )

    _emit_event(
        sink,
        THEIR_NUMBER_IS_LEGION_RESOLVED_EVENT,
        (
            f"{THEIR_NUMBER_IS_LEGION_NAME}: created {len(created_refs)} tapped "
            f"Necron Warrior token(s), gained {life_gained} life "
            f"({artifact_count} artifact(s) controlled), exiled_self={exiled_self}."
        ),
        {
            "controller": intent.actor,
            "x_value": intent.x_value,
            "tokens_created": len(created_refs),
            "created_refs": tuple(created_refs),
            "artifact_count": artifact_count,
            "life_gained": life_gained,
            "exiled_self": exiled_self,
            "source_ref": intent.source_ref,
        },
        actor=intent.actor,
        changed_players=[intent.actor],
    )
    return {
        "x_value": intent.x_value,
        "tokens_created": len(created_refs),
        "created_refs": tuple(created_refs),
        "artifact_count": artifact_count,
        "life_gained": life_gained,
        "exiled_self": exiled_self,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == THE_RUINOUS_POWERS_OP:
        if raw_effect.get("p2_b3_37_version") != 1:
            raise ValueError("The Ruinous Powers effect requires p2_b3_37_version == 1")
        return {
            "op": THE_RUINOUS_POWERS_OP,
            "p2_b3_37_version": 1,
            "player": str(getattr(item, "controller", None) or raw_effect.get("player") or ""),
            "_actor": str(getattr(item, "controller", None) or ""),
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_ref": getattr(item, "source_ref", None) or getattr(item, "ref", None),
        }

    if op == THE_RUINOUS_POWERS_CAST_TRIGGER_OP:
        if raw_effect.get("p2_b3_37_version") != 1:
            raise ValueError(
                "The Ruinous Powers cast trigger requires p2_b3_37_version == 1"
            )
        return {
            "op": THE_RUINOUS_POWERS_CAST_TRIGGER_OP,
            "p2_b3_37_version": 1,
            "_actor": str(getattr(item, "controller", None) or raw_effect.get("player") or ""),
            "owner": str(raw_effect.get("owner") or ""),
            "card_ref": str(raw_effect.get("card_ref") or ""),
            "mana_value": int(raw_effect.get("mana_value", 0)),
            "_source_ref": getattr(item, "source_ref", None) or getattr(item, "ref", None),
        }

    if op == THEIR_NUMBER_IS_LEGION_OP:
        if raw_effect.get("p2_b3_37_version") != 1:
            raise ValueError("Their Number Is Legion effect requires p2_b3_37_version == 1")
        ctx = getattr(item, "context", None) or {}
        x_val = raw_effect.get("x_value")
        if x_val is None:
            x_val = getattr(item, "x_value", None)
        if x_val is None and isinstance(ctx, Mapping):
            x_val = ctx.get("x_value", ctx.get("x"))
        if x_val is None:
            x_val = 0
        return {
            "op": THEIR_NUMBER_IS_LEGION_OP,
            "p2_b3_37_version": 1,
            "player": str(getattr(item, "controller", None) or raw_effect.get("player") or ""),
            "_actor": str(getattr(item, "controller", None) or ""),
            "x_value": max(0, int(x_val)),
            "_source_object_id": getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None),
            "_source_ref": getattr(item, "source_ref", None) or getattr(item, "ref", None),
        }

    if op == THEIR_NUMBER_IS_LEGION_PERMISSION_OP:
        if raw_effect.get("p2_b3_37_version") != 1:
            raise ValueError(
                "Their Number Is Legion permission requires p2_b3_37_version == 1"
            )
        return {
            "op": THEIR_NUMBER_IS_LEGION_PERMISSION_OP,
            "p2_b3_37_version": 1,
            "_actor": str(getattr(item, "controller", None) or raw_effect.get("player") or ""),
        }

    return None


__all__ = [
    "NECRON_WARRIOR_TOKEN_CHARACTERISTICS",
    "P2_B3_37_INTENT_TYPES",
    "P2_B3_37_OPS",
    "P2_B3_37_ORACLE_IDS",
    "THEIR_NUMBER_IS_LEGION_CAPABILITY",
    "THEIR_NUMBER_IS_LEGION_HANDLER_ID",
    "THEIR_NUMBER_IS_LEGION_NAME",
    "THEIR_NUMBER_IS_LEGION_OP",
    "THEIR_NUMBER_IS_LEGION_ORACLE_ID",
    "THEIR_NUMBER_IS_LEGION_PERMISSION_HANDLER_ID",
    "THEIR_NUMBER_IS_LEGION_PERMISSION_OP",
    "THEIR_NUMBER_IS_LEGION_PERMISSION_TEMPLATE_ID",
    "THEIR_NUMBER_IS_LEGION_RESOLVED_EVENT",
    "THEIR_NUMBER_IS_LEGION_TEMPLATE_ID",
    "THE_RUINOUS_POWERS_CAPABILITY",
    "THE_RUINOUS_POWERS_CAST_TRIGGER_HANDLER_ID",
    "THE_RUINOUS_POWERS_CAST_TRIGGER_OP",
    "THE_RUINOUS_POWERS_EXILED_EVENT",
    "THE_RUINOUS_POWERS_HANDLER_ID",
    "THE_RUINOUS_POWERS_LIFE_LOSS_EVENT",
    "THE_RUINOUS_POWERS_NAME",
    "THE_RUINOUS_POWERS_OP",
    "THE_RUINOUS_POWERS_ORACLE_ID",
    "THE_RUINOUS_POWERS_PERMISSION_KIND",
    "THE_RUINOUS_POWERS_TEMPLATE_ID",
    "TheRuinousPowersCastTriggerIntent",
    "TheRuinousPowersUpkeepIntent",
    "TheirNumberIsLegionResolveIntent",
    "bind_p2_b3_37_effect",
    "can_cast_their_number_is_legion_from_graveyard",
    "execute_p2_b3_37_intent",
    "has_ruinous_powers_play_permission",
    "is_artifact_card",
]
