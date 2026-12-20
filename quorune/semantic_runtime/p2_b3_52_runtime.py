"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-112`` (``p2-b3-52``).

Cards covered:
1. Zurzoth, Chaos Rider (``a7da9ec5-f82f-4a6d-9737-06a1556e2dd6``)
   - ``Whenever an opponent draws their first card each turn, if it's not their
     turn, you create a 1/1 red Devil creature token with "When this token dies,
     it deals 1 damage to any target."``
   - ``Whenever one or more Devils you control attack one or more players, you
     and those players each draw a card, then discard a card at random.``

2. Crooked Scales (``49c47768-fcc7-4091-b06d-d8a2bd7d1cc9``)
   - ``{4}, {T}: Flip a coin. If you win the flip, destroy target creature an
     opponent controls. If you lose the flip, destroy target creature you control
     unless you pay {3} and repeat this process.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ZURZOTH_ORACLE_ID = "a7da9ec5-f82f-4a6d-9737-06a1556e2dd6"
ZURZOTH_NAME = "Zurzoth, Chaos Rider"
ZURZOTH_DRAW_DEVIL_CAPABILITY = "trigger.zurzoth.opponent_first_off_turn_draw_devil"
ZURZOTH_DEVIL_ATTACK_CAPABILITY = "trigger.zurzoth.devils_attack_players_draw_discard_random"
ZURZOTH_DRAW_DEVIL_TEMPLATE_ID = "p2-b3-52-zurzoth-draw-devil-v1"
ZURZOTH_DEVIL_ATTACK_TEMPLATE_ID = "p2-b3-52-zurzoth-devil-attack-v1"
ZURZOTH_DRAW_DEVIL_OP = "p2_b3_52_zurzoth_draw_devil"
ZURZOTH_DEVIL_ATTACK_OP = "p2_b3_52_zurzoth_devil_attack"
ZURZOTH_DRAW_DEVIL_HANDLER_ID = "choice.p2_b3_52.zurzoth_draw_devil.v1"
ZURZOTH_DEVIL_ATTACK_HANDLER_ID = "choice.p2_b3_52.zurzoth_devil_attack.v1"
ZURZOTH_DRAW_DEVIL_EVENT = "p2.b3_52.zurzoth.devil_token_created"
ZURZOTH_DEVIL_DIES_EVENT = "p2.b3_52.zurzoth.devil_token_dies_damage"
ZURZOTH_DEVIL_ATTACK_EVENT = "p2.b3_52.zurzoth.devil_attack_resolved"
DEVIL_TOKEN_ORACLE_TEXT = "When this token dies, it deals 1 damage to any target."

CROOKED_SCALES_ORACLE_ID = "49c47768-fcc7-4091-b06d-d8a2bd7d1cc9"
CROOKED_SCALES_NAME = "Crooked Scales"
CROOKED_SCALES_CAPABILITY = "activation.crooked_scales.coin_flip_destroy_or_pay_repeat"
CROOKED_SCALES_TEMPLATE_ID = "p2-b3-52-crooked-scales-flip-v1"
CROOKED_SCALES_OP = "p2_b3_52_crooked_scales_flip"
CROOKED_SCALES_HANDLER_ID = "choice.p2_b3_52.crooked_scales_flip.v1"
CROOKED_SCALES_EVENT = "p2.b3_52.crooked_scales.resolved"
CROOKED_SCALES_REPEAT_COST = 3
CROOKED_SCALES_MAX_FLIPS = 64

P2_B3_52_ORACLE_IDS: dict[str, str] = {
    ZURZOTH_NAME: ZURZOTH_ORACLE_ID,
    CROOKED_SCALES_NAME: CROOKED_SCALES_ORACLE_ID,
}

P2_B3_52_OPS: frozenset[str] = frozenset(
    {
        ZURZOTH_DRAW_DEVIL_OP,
        ZURZOTH_DEVIL_ATTACK_OP,
        CROOKED_SCALES_OP,
    }
)

DEVIL_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Devil",
    "type_line": "Token Creature — Devil",
    "types": ["Creature"],
    "subtypes": ["Devil"],
    "supertypes": [],
    "colors": ["R"],
    "power": 1,
    "toughness": 1,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
    "oracle_text": DEVIL_TOKEN_ORACLE_TEXT,
}

_MANA_PAYMENT_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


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
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_on_battlefield(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if zone == "battlefield":
        return True
    controller = getattr(card, "controller", None)
    if controller and controller in sink.state.players:
        bf = sink.state.players[controller].zones.get("battlefield")
        if bf is not None and card.object_id in bf:
            return True
    return False


def is_creature_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_devil_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    _, subtypes, _ = type_parts(tl)
    return "devil" in subtypes


def is_creature_row(row: Any) -> bool:
    tl = getattr(row, "type_line", None)
    if not isinstance(tl, str) or not tl.strip():
        ann = getattr(row, "annotations", None)
        if isinstance(ann, Mapping):
            tl = ann.get("type_line")
    if not isinstance(tl, str) or not tl.strip():
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_indestructible(host: Any, card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("indestructible", False)):
        return True
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            kws = data.get("keywords") or ()
            if any(str(k).strip().casefold() == "indestructible" for k in kws):
                return True
    keywords = getattr(card, "keywords", None) or ()
    return any(str(k).strip().casefold() == "indestructible" for k in keywords)


def _engine_seed(sink: Any) -> int:
    seed = getattr(sink.state, "rng_seed", None)
    if seed is None:
        seed = getattr(sink.state, "seed", None)
    if seed is None:
        config = getattr(sink, "config", None) or getattr(sink.state, "config", None)
        seed = getattr(config, "seed", 0)
    return int(seed or 0)


def _available_generic_mana(player: Any) -> int:
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    return sum(max(0, int(v)) for v in pool.values())


def _spend_generic_mana(player: Any, amount: int) -> bool:
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    if _available_generic_mana(player) < amount:
        return False
    remaining = amount
    for sym in (*_MANA_PAYMENT_ORDER, *sorted(k for k in pool if k not in _MANA_PAYMENT_ORDER)):
        if remaining <= 0:
            break
        have = max(0, int(pool.get(sym, 0)))
        if have <= 0:
            continue
        take = min(have, remaining)
        pool[sym] = have - take
        remaining -= take
    return remaining == 0


def _move_card_to_zone(sink: Any, card: Any, to_zone: str, *, reason: str) -> None:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            move_fn(card.object_id, to_zone, reason=reason)
            return
        except TypeError:
            try:
                move_fn(card.object_id, to_zone)
                return
            except Exception:
                pass
    old_owner = getattr(card, "controller", None) or getattr(card, "owner", None)
    old_zone = getattr(card, "zone", None)
    if old_owner and old_zone and old_owner in sink.state.players:
        src = sink.state.players[old_owner].zones.get(old_zone)
        if isinstance(src, list) and card.object_id in src:
            src.remove(card.object_id)
    dest_owner = getattr(card, "owner", None) or old_owner
    if dest_owner and dest_owner in sink.state.players:
        dst = sink.state.players[dest_owner].zones.get(to_zone)
        if isinstance(dst, list) and card.object_id not in dst:
            dst.append(card.object_id)
    card.zone = to_zone


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            importance=2,
            changed_players=list(changed_players),
        )
        return
    emit = getattr(sink, "_emit", None) or getattr(sink, "emit", None)
    if callable(emit):
        try:
            emit(code, summary, details, changed_players=list(changed_players))
            return
        except TypeError:
            try:
                emit(code, summary, details)
                return
            except TypeError:
                pass
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


def _player_turn_order(sink: Any, actor: str) -> list[str]:
    order = getattr(sink.state, "turn_order", None)
    if isinstance(order, (list, tuple)) and order:
        return [str(p) for p in order if p in sink.state.players]
    players = list(sink.state.players.keys())
    if actor in players:
        return players
    return sorted(players)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZurzothDrawDevilIntent:
    actor: str
    source_ref: str
    drawing_player: str
    active_player: str | None = None
    turn_draw_count: int = 1
    reason: str = "Zurzoth, Chaos Rider opponent first off-turn draw trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ZurzothDrawDevilIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("ZurzothDrawDevilIntent requires source_ref")
        if not self.drawing_player or not isinstance(self.drawing_player, str):
            raise SemanticNodeError("ZurzothDrawDevilIntent requires drawing_player")
        if type(self.turn_draw_count) is not int or self.turn_draw_count < 1:
            raise SemanticNodeError(
                f"ZurzothDrawDevilIntent invalid turn_draw_count: {self.turn_draw_count!r}"
            )


@dataclass(frozen=True, slots=True)
class ZurzothDevilTokenDiesIntent:
    actor: str
    source_ref: str
    target_ref: str
    target_kind: str = "auto"  # "player", "permanent", or "auto"
    reason: str = "Devil token dies damage trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ZurzothDevilTokenDiesIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("ZurzothDevilTokenDiesIntent requires source_ref")
        if not self.target_ref or not isinstance(self.target_ref, str):
            raise SemanticNodeError("ZurzothDevilTokenDiesIntent requires target_ref")


@dataclass(frozen=True, slots=True)
class ZurzothDevilAttackIntent:
    actor: str
    source_ref: str
    attacked_players: tuple[str, ...] = ()
    attacking_devil_refs: tuple[str, ...] = ()
    reason: str = "Zurzoth, Chaos Rider Devils attack players trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("ZurzothDevilAttackIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("ZurzothDevilAttackIntent requires source_ref")


@dataclass(frozen=True, slots=True)
class CrookedScalesFlipIntent:
    actor: str
    source_ref: str
    opponent_creature_ref: str
    own_creature_ref: str
    pay_repeat: bool = False
    pay_repeat_choices: tuple[bool, ...] = ()
    flip_results: tuple[bool, ...] = ()
    reason: str = "Crooked Scales activated ability"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("CrookedScalesFlipIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("CrookedScalesFlipIntent requires source_ref")
        if not self.opponent_creature_ref or not isinstance(self.opponent_creature_ref, str):
            raise SemanticNodeError("CrookedScalesFlipIntent requires opponent_creature_ref")
        if not self.own_creature_ref or not isinstance(self.own_creature_ref, str):
            raise SemanticNodeError("CrookedScalesFlipIntent requires own_creature_ref")


P2_B3_52_INTENT_TYPES = (
    ZurzothDrawDevilIntent,
    ZurzothDevilTokenDiesIntent,
    ZurzothDevilAttackIntent,
    CrookedScalesFlipIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_52_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ZurzothDrawDevilIntent):
        return intent.actor, _execute_zurzoth_draw_devil(sink, intent)
    if isinstance(intent, ZurzothDevilTokenDiesIntent):
        return intent.actor, _execute_zurzoth_devil_token_dies(sink, intent)
    if isinstance(intent, ZurzothDevilAttackIntent):
        return intent.actor, _execute_zurzoth_devil_attack(sink, intent)
    if isinstance(intent, CrookedScalesFlipIntent):
        return intent.actor, _execute_crooked_scales_flip(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_52 intent: {type(intent).__name__}")


def _create_devil_token(sink: Any, actor: str, reason: str) -> str:
    from ..token_creation import create_tokens

    created_refs = create_tokens(
        sink,
        actor,
        name="Devil Token",
        quantity=1,
        tapped=False,
        characteristics=dict(DEVIL_TOKEN_CHARACTERISTICS),
        reason=reason,
    )
    if not created_refs:
        raise SemanticNodeError("Failed to create Devil token for Zurzoth, Chaos Rider")
    ref = str(created_refs[0])
    tok = _card_by_ref(sink, ref)
    if tok is not None:
        if not isinstance(getattr(tok, "annotations", None), dict):
            tok.annotations = {}
        tok.annotations["oracle_text"] = DEVIL_TOKEN_ORACLE_TEXT
        tok.annotations["death_damage_trigger"] = {"amount": 1, "target": "any_target"}
        tok.annotations["is_token"] = True
    return ref


def _execute_zurzoth_draw_devil(
    sink: Any, intent: ZurzothDrawDevilIntent
) -> dict[str, Any]:
    if intent.drawing_player == intent.actor:
        return {"created": False, "skipped_reason": "not_opponent"}
    if intent.drawing_player not in sink.state.players:
        return {"created": False, "skipped_reason": "unknown_player"}
    active = intent.active_player
    if active is None:
        active = getattr(sink.state, "active_player", None)
    if active == intent.drawing_player:
        return {"created": False, "skipped_reason": "own_turn"}
    if intent.turn_draw_count != 1:
        return {"created": False, "skipped_reason": "not_first_draw"}

    token_ref = _create_devil_token(sink, intent.actor, intent.reason)
    _emit_event(
        sink,
        ZURZOTH_DRAW_DEVIL_EVENT,
        f"{ZURZOTH_NAME} created a 1/1 red Devil creature token.",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "drawing_player": intent.drawing_player,
            "active_player": active,
            "token_ref": token_ref,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "created": True,
        "token_ref": token_ref,
        "drawing_player": intent.drawing_player,
    }


def _execute_zurzoth_devil_token_dies(
    sink: Any, intent: ZurzothDevilTokenDiesIntent
) -> dict[str, Any]:
    if intent.target_ref in sink.state.players and intent.target_kind in ("auto", "player"):
        target_player = sink.state.players[intent.target_ref]
        target_player.life = int(target_player.life) - 1
        _emit_event(
            sink,
            ZURZOTH_DEVIL_DIES_EVENT,
            f"Devil token dealt 1 damage to {intent.target_ref}.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "target_kind": "player",
                "damage": 1,
                "life_after": int(target_player.life),
            },
            changed_players=[intent.target_ref],
            actor=intent.actor,
        )
        return {
            "dealt": True,
            "target_kind": "player",
            "target_ref": intent.target_ref,
            "damage": 1,
            "life_after": int(target_player.life),
        }

    card = _card_by_ref(sink, intent.target_ref)
    if card is None or not _is_on_battlefield(sink, card):
        return {"dealt": False, "skipped_reason": "target_missing", "target_ref": intent.target_ref}

    card.marked_damage = int(getattr(card, "marked_damage", 0)) + 1
    _emit_event(
        sink,
        ZURZOTH_DEVIL_DIES_EVENT,
        f"Devil token dealt 1 damage to {card.printed_name}.",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "target_kind": "permanent",
            "damage": 1,
            "marked_damage_after": int(card.marked_damage),
        },
        changed_players=[getattr(card, "controller", intent.actor)],
        actor=intent.actor,
    )
    return {
        "dealt": True,
        "target_kind": "permanent",
        "target_ref": intent.target_ref,
        "damage": 1,
        "marked_damage_after": int(card.marked_damage),
    }


def _draw_one_card(sink: Any, player_id: str, reason: str) -> str | None:
    player = sink.state.players.get(player_id)
    if player is None:
        return None
    library = player.zones.get("library")
    if not library:
        return None
    oid = library[-1]
    card = sink.state.cards.get(oid)
    if card is None:
        return None
    _move_card_to_zone(sink, card, "hand", reason=reason)
    return str(card.ref)


def _discard_one_random_card(
    sink: Any, player_id: str, rng: random.Random, reason: str
) -> str | None:
    player = sink.state.players.get(player_id)
    if player is None:
        return None
    hand = player.zones.get("hand")
    if not hand:
        return None
    oid = rng.choice(list(hand))
    card = sink.state.cards.get(oid)
    if card is None:
        return None
    _move_card_to_zone(sink, card, "graveyard", reason=reason)
    return str(card.ref)


def _execute_zurzoth_devil_attack(
    sink: Any, intent: ZurzothDevilAttackIntent
) -> dict[str, Any]:
    if intent.attacking_devil_refs:
        valid_devil = False
        for ref in intent.attacking_devil_refs:
            card = _card_by_ref(sink, ref)
            if (
                card is not None
                and _is_on_battlefield(sink, card)
                and getattr(card, "controller", None) == intent.actor
                and is_devil_card(sink, card)
            ):
                valid_devil = True
                break
        if not valid_devil:
            return {"affected_players": (), "skipped_reason": "no_devils_attacking"}

    attacked_players = [
        p for p in dict.fromkeys(intent.attacked_players)
        if isinstance(p, str) and p in sink.state.players and p != intent.actor
    ]
    if not attacked_players:
        _emit_event(
            sink,
            ZURZOTH_DEVIL_ATTACK_EVENT,
            f"{ZURZOTH_NAME} attack trigger did not apply; no players were attacked by Devils.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "affected_players": (),
                "skipped_reason": "no_players_attacked_by_devils",
            },
            changed_players=[],
            actor=intent.actor,
        )
        return {"affected_players": (), "skipped_reason": "no_players_attacked_by_devils"}

    turn_order = _player_turn_order(sink, intent.actor)
    active = getattr(sink.state, "active_player", None) or intent.actor
    ordered = apnap_order(turn_order, active)
    affected_set = {intent.actor, *attacked_players}
    affected_players = tuple(p for p in ordered if p in affected_set)

    drawn: dict[str, str | None] = {}
    for pid in affected_players:
        drawn[pid] = _draw_one_card(sink, pid, intent.reason)

    seed = _engine_seed(sink)
    turn_seq = getattr(sink.state, "turn_sequence", 0)
    discarded: dict[str, str | None] = {}
    for pid in affected_players:
        rng = random.Random(
            f"{seed}|p2_b3_52:zurzoth_discard|{turn_seq}|{intent.source_ref}|{pid}"
        )
        discarded[pid] = _discard_one_random_card(sink, pid, rng, intent.reason)

    _emit_event(
        sink,
        ZURZOTH_DEVIL_ATTACK_EVENT,
        f"{ZURZOTH_NAME}: {len(affected_players)} player(s) each drew a card and discarded at random.",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "affected_players": affected_players,
            "drawn": dict(drawn),
            "discarded": dict(discarded),
        },
        changed_players=list(affected_players),
        actor=intent.actor,
    )
    return {
        "affected_players": affected_players,
        "drawn": dict(drawn),
        "discarded": dict(discarded),
    }


def _execute_crooked_scales_flip(
    sink: Any, intent: CrookedScalesFlipIntent
) -> dict[str, Any]:
    opp_card = _card_by_ref(sink, intent.opponent_creature_ref)
    own_card = _card_by_ref(sink, intent.own_creature_ref)
    if opp_card is None or own_card is None:
        raise SemanticNodeError("Crooked Scales requires both target creatures")
    if getattr(opp_card, "controller", None) == intent.actor:
        raise SemanticNodeError("Crooked Scales opponent target must be controlled by an opponent")
    if getattr(own_card, "controller", None) != intent.actor:
        raise SemanticNodeError("Crooked Scales own target must be controlled by its controller")

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None:
        raise SemanticNodeError(f"Crooked Scales unknown actor: {intent.actor!r}")

    seed = _engine_seed(sink)
    flips: list[bool] = []
    mana_paid = 0
    loss_index = 0
    destroyed_ref: str | None = None
    outcome = "loss"

    for flip_index in range(CROOKED_SCALES_MAX_FLIPS):
        if flip_index < len(intent.flip_results):
            won = bool(intent.flip_results[flip_index])
        else:
            won = flip_fixed_coin(
                seed=seed,
                instruction_key=(
                    f"p2_b3_52:crooked_scales:{intent.source_ref}:{flip_index}:"
                    f"{intent.opponent_creature_ref}:{intent.own_creature_ref}"
                ),
                seat=intent.actor,
            )
        flips.append(won)

        if won:
            outcome = "win"
            if _is_on_battlefield(sink, opp_card) and not _is_indestructible(sink, opp_card):
                _move_card_to_zone(sink, opp_card, "graveyard", reason=intent.reason)
                destroyed_ref = str(opp_card.ref)
            break

        # Lost the flip — check if player pays {3} and repeats with the SAME targets.
        wants_repeat = False
        if loss_index < len(intent.pay_repeat_choices):
            wants_repeat = bool(intent.pay_repeat_choices[loss_index])
        elif loss_index == 0:
            wants_repeat = bool(intent.pay_repeat)
        loss_index += 1

        if wants_repeat and _spend_generic_mana(actor_player, CROOKED_SCALES_REPEAT_COST):
            mana_paid += CROOKED_SCALES_REPEAT_COST
            continue

        outcome = "loss"
        if _is_on_battlefield(sink, own_card) and not _is_indestructible(sink, own_card):
            _move_card_to_zone(sink, own_card, "graveyard", reason=intent.reason)
            destroyed_ref = str(own_card.ref)
        break

    changed = [intent.actor]
    opp_ctrl = getattr(opp_card, "controller", None)
    if opp_ctrl and opp_ctrl not in changed:
        changed.append(opp_ctrl)

    _emit_event(
        sink,
        CROOKED_SCALES_EVENT,
        f"{CROOKED_SCALES_NAME}: {outcome} after {len(flips)} flip(s) (paid {{{mana_paid}}}).",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "opponent_creature_ref": intent.opponent_creature_ref,
            "own_creature_ref": intent.own_creature_ref,
            "outcome": outcome,
            "flips": tuple(flips),
            "mana_paid": mana_paid,
            "destroyed_ref": destroyed_ref,
        },
        changed_players=changed,
        actor=intent.actor,
    )
    return {
        "outcome": outcome,
        "flips": tuple(flips),
        "mana_paid": mana_paid,
        "destroyed_ref": destroyed_ref,
        "opponent_creature_ref": intent.opponent_creature_ref,
        "own_creature_ref": intent.own_creature_ref,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_52_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_52_OPS:
        return None
    if raw_effect.get("p2_b3_52_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_52_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    details = getattr(item, "event_details", None) or getattr(item, "details", None)
    if isinstance(details, Mapping):
        if op == ZURZOTH_DRAW_DEVIL_OP:
            dp = details.get("player") or details.get("drawing_player")
            if isinstance(dp, str) and dp:
                bound["_drawing_player"] = dp
            if "turn_draw_count" in details:
                bound["_turn_draw_count"] = int(details["turn_draw_count"])
        elif op == ZURZOTH_DEVIL_ATTACK_OP:
            attacked = details.get("attacked_players")
            if isinstance(attacked, (list, tuple)):
                bound["_attacked_players"] = tuple(str(p) for p in attacked)
            devils = details.get("attacking_devil_refs")
            if isinstance(devils, (list, tuple)):
                bound["_attacking_devil_refs"] = tuple(str(r) for r in devils)
        elif op == CROOKED_SCALES_OP:
            opp_ref = details.get("opponent_creature_ref")
            own_ref = details.get("own_creature_ref")
            if isinstance(opp_ref, str) and opp_ref:
                bound["_opponent_creature_ref"] = opp_ref
            if isinstance(own_ref, str) and own_ref:
                bound["_own_creature_ref"] = own_ref

    return bound
