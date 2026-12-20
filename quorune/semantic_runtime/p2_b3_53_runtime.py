"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-113`` (``p2-b3-53``).

Cards covered:
1. Fiery Gambit (``78497c54-7179-41b7-9454-7b915fd96cd5``)
   - ``Flip a coin until you lose a flip or choose to stop flipping. If you lose
     a flip, Fiery Gambit has no effect. If you win one or more flips, Fiery
     Gambit deals 3 damage to target creature. If you win two or more flips,
     Fiery Gambit deals 6 damage to each opponent. If you win three or more
     flips, draw nine cards and untap all lands you control.``

2. Frenetic Sliver (``b1af4207-e546-4bde-950b-3234dfffe278``)
   - ``All Slivers have "{0}: If this permanent is on the battlefield, flip a
     coin. If you win the flip, exile this permanent and return it to the
     battlefield under its owner's control at the beginning of the next end
     step. If you lose the flip, sacrifice it."``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FIERY_GAMBIT_ORACLE_ID = "78497c54-7179-41b7-9454-7b915fd96cd5"
FIERY_GAMBIT_NAME = "Fiery Gambit"
FIERY_GAMBIT_CAPABILITY = "spell.fiery_gambit.coin_flip_chain"
FIERY_GAMBIT_TEMPLATE_ID = "p2-b3-53-fiery-gambit-v1"
FIERY_GAMBIT_OP = "p2_b3_53_fiery_gambit"
FIERY_GAMBIT_HANDLER_ID = "choice.p2_b3_53.fiery_gambit.v1"
FIERY_GAMBIT_EVENT = "p2.b3_53.fiery_gambit.resolved"
FIERY_GAMBIT_DECISIONS: tuple[str, ...] = ("stop", "flip")
FIERY_GAMBIT_CREATURE_DAMAGE = 3
FIERY_GAMBIT_OPPONENT_DAMAGE = 6
FIERY_GAMBIT_DRAW_COUNT = 9

FRENETIC_SLIVER_ORACLE_ID = "b1af4207-e546-4bde-950b-3234dfffe278"
FRENETIC_SLIVER_NAME = "Frenetic Sliver"
FRENETIC_SLIVER_CAPABILITY = "static.frenetic_sliver.grant_coin_flip_flicker_or_sac"
FRENETIC_SLIVER_GRANT_TEMPLATE_ID = "p2-b3-53-frenetic-sliver-grant-v1"
FRENETIC_SLIVER_GRANT_OP = "p2_b3_53_frenetic_sliver_grant"
FRENETIC_SLIVER_ACTIVATE_OP = "p2_b3_53_frenetic_sliver_activate"
FRENETIC_SLIVER_GRANT_HANDLER_ID = "choice.p2_b3_53.frenetic_sliver_grant.v1"
FRENETIC_SLIVER_ACTIVATE_HANDLER_ID = "choice.p2_b3_53.frenetic_sliver_activate.v1"
FRENETIC_SLIVER_GRANT_EVENT = "p2.b3_53.frenetic_sliver.granted"
FRENETIC_SLIVER_RESOLVED_EVENT = "p2.b3_53.frenetic_sliver.resolved"
FRENETIC_SLIVER_RETURNED_EVENT = "p2.b3_53.frenetic_sliver.returned"
FRENETIC_SLIVER_GRANT_TEXT = (
    '{0}: If this permanent is on the battlefield, flip a coin. '
    'If you win the flip, exile this permanent and return it to the battlefield '
    "under its owner's control at the beginning of the next end step. "
    'If you lose the flip, sacrifice it.'
)
FRENETIC_SLIVER_DELAYED_RETURN_KEY = "frenetic_sliver_delayed_return"

P2_B3_53_ORACLE_IDS: dict[str, str] = {
    FIERY_GAMBIT_NAME: FIERY_GAMBIT_ORACLE_ID,
    FRENETIC_SLIVER_NAME: FRENETIC_SLIVER_ORACLE_ID,
}

P2_B3_53_OPS: frozenset[str] = frozenset(
    {
        FIERY_GAMBIT_OP,
        FRENETIC_SLIVER_GRANT_OP,
        FRENETIC_SLIVER_ACTIVATE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if getattr(card, "ref", None) == ref),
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


def _is_on_battlefield(card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and not getattr(card, "phased_out", False)
    )


def _is_sliver(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        _types, subtypes, _supertypes = type_parts(tl)
        if any(s.lower() == "sliver" for s in subtypes):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_all_creature_types") is True:
            return True
        sub = ann.get("subtypes")
        if isinstance(sub, (list, tuple, set)) and any(str(s).lower() == "sliver" for s in sub):
            return True
    return False


def _is_land(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if any(t.lower() == "land" for t in types):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tlist = ann.get("types")
        if isinstance(tlist, (list, tuple, set)) and any(str(t).lower() == "land" for t in tlist):
            return True
    return False


def _resolve_seed(host_or_context: Any, fallback: int = 0) -> int:
    for obj in (host_or_context, getattr(host_or_context, "state", None)):
        if obj is None:
            continue
        for attr in ("rng_seed", "seed"):
            val = getattr(obj, attr, None)
            if isinstance(val, int):
                return val
        cfg = getattr(obj, "config", None)
        if cfg is not None:
            val = getattr(cfg, "seed", None)
            if isinstance(val, int):
                return val
    return int(fallback)


def fiery_gambit_flip(
    *,
    seed: int,
    actor: str,
    source_ref: str,
    flip_index: int,
) -> bool:
    """Perform one deterministic coin flip for Fiery Gambit (CR 705.1)."""
    return flip_fixed_coin(
        seed=seed,
        instruction_key=f"p2_b3_53:fiery_gambit:{source_ref}:{flip_index}",
        seat=actor,
    )


def frenetic_sliver_flip(
    *,
    seed: int,
    actor: str,
    source_ref: str,
    activation_key: str,
) -> bool:
    """Perform one deterministic coin flip for Frenetic Sliver's ability (CR 705.1)."""
    return flip_fixed_coin(
        seed=seed,
        instruction_key=f"p2_b3_53:frenetic_sliver:{source_ref}:{activation_key}",
        seat=actor,
    )


def is_frenetic_sliver_ability_available(host: Any, card: Any) -> bool:
    """True when an unphased Frenetic Sliver is on the battlefield and ``card`` is a Sliver."""
    if not _is_on_battlefield(card) or not _is_sliver(host, card):
        return False
    state = getattr(host, "state", None)
    if state is None:
        return False
    for perm in state.cards.values():
        if not _is_on_battlefield(perm):
            continue
        if (
            getattr(perm, "oracle_id", None) == FRENETIC_SLIVER_ORACLE_ID
            or getattr(perm, "printed_name", None) == FRENETIC_SLIVER_NAME
        ):
            return True
    return False


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    actor: str,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = getattr(sink, "state", None)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from types import SimpleNamespace

        events.append(
            SimpleNamespace(
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_safely(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
) -> Any:
    """Move ``card`` using the canonical engine/owner API when available."""
    move_fn = getattr(sink, "move_card", None)
    if destination == "exile" and exiling_controller is not None:
        zto = getattr(sink, "_zone_transition_owner", None)
        if zto is not None and callable(getattr(zto, "move_card", None)):
            return zto.move_card(
                card.object_id,
                destination,
                controller=controller,
                exiling_controller=exiling_controller,
                reason=reason,
            )
    if callable(move_fn):
        kwargs: dict[str, Any] = {"reason": reason}
        if controller is not None:
            kwargs["controller"] = controller
        return move_fn(card.object_id, destination, **kwargs)

    # Fallback for minimal stub sinks in unit tests.
    old_ctrl = getattr(card, "controller", None) or getattr(card, "owner", None)
    old_zone = getattr(card, "zone", None)
    if old_ctrl in sink.state.players and old_zone in sink.state.players[old_ctrl].zones:
        zlist = sink.state.players[old_ctrl].zones[old_zone]
        if card.object_id in zlist:
            zlist.remove(card.object_id)
    new_ctrl = controller if controller is not None else getattr(card, "owner", old_ctrl)
    if destination == "battlefield":
        card.controller = new_ctrl
        target_player = new_ctrl
    else:
        target_player = getattr(card, "owner", new_ctrl)
    card.zone = destination
    sink.state.players[target_player].zones.setdefault(destination, []).append(card.object_id)
    return card


def _deal_creature_damage(sink: Any, actor: str, source_ref: str, target: Any, amount: int) -> int:
    if amount <= 0 or not _is_on_battlefield(target):
        return 0
    try:
        from ..damage import damage_proposal, resolve_damage_batch

        proposal = damage_proposal(
            sink,
            proposal_id=(
                f"damage.fiery_gambit:{getattr(sink.state, 'revision', 0)}:"
                f"{getattr(sink.state, 'event_sequence', 0) + 1}:creature"
            ),
            actor=actor,
            source_ref=source_ref,
            target=target.ref,
            amount=amount,
            combat=False,
            reason=FIERY_GAMBIT_NAME,
        )
        resolve_damage_batch(sink, (proposal,))
        return amount
    except Exception:
        target.marked_damage = int(getattr(target, "marked_damage", 0)) + amount
        return amount


def _deal_opponent_damage(
    sink: Any, actor: str, source_ref: str, opponents: list[str], amount: int
) -> dict[str, int]:
    dealt: dict[str, int] = {}
    if amount <= 0 or not opponents:
        return dealt
    try:
        from ..damage import damage_proposal, resolve_damage_batch

        rev = getattr(sink.state, "revision", 0)
        seq = getattr(sink.state, "event_sequence", 0) + 1
        proposals = tuple(
            damage_proposal(
                sink,
                proposal_id=f"damage.fiery_gambit:{rev}:{seq}:{idx}:{opp}",
                actor=actor,
                source_ref=source_ref,
                target=opp,
                amount=amount,
                combat=False,
                reason=FIERY_GAMBIT_NAME,
            )
            for idx, opp in enumerate(opponents)
        )
        resolve_damage_batch(sink, proposals)
        for opp in opponents:
            dealt[opp] = amount
        return dealt
    except Exception:
        for opp in opponents:
            player = sink.state.players.get(opp)
            if player is None:
                continue
            player.life = int(getattr(player, "life", 0)) - amount
            dealt[opp] = amount
        return dealt


def _draw_cards(sink: Any, actor: str, count: int) -> int:
    if count <= 0:
        return 0
    player = sink.state.players.get(actor)
    if player is None:
        return 0
    drawn = 0
    for _ in range(count):
        lib = player.zones.get("library")
        if not lib:
            break
        top_oid = lib[0]
        card = sink.state.cards.get(top_oid)
        if card is None:
            lib.pop(0)
            continue
        _move_card_safely(sink, card, "hand", controller=actor, reason=FIERY_GAMBIT_NAME)
        drawn += 1
    return drawn


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryGambitIntent:
    actor: str
    source_ref: str
    target_creature_ref: str | None = None
    wins: int = 0
    lost: bool = False
    flips: tuple[bool, ...] = ()
    reason: str = FIERY_GAMBIT_NAME

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("FieryGambitIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("FieryGambitIntent requires source_ref")
        if not isinstance(self.wins, int) or self.wins < 0:
            raise SemanticNodeError(f"FieryGambitIntent invalid wins: {self.wins!r}")


@dataclass(frozen=True, slots=True)
class FreneticSliverGrantIntent:
    actor: str
    source_ref: str
    reason: str = FRENETIC_SLIVER_NAME

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("FreneticSliverGrantIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("FreneticSliverGrantIntent requires source_ref")


@dataclass(frozen=True, slots=True)
class FreneticSliverActivateIntent:
    actor: str
    source_ref: str
    activation_key: str = "0"
    seed: int | None = None
    reason: str = FRENETIC_SLIVER_NAME

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("FreneticSliverActivateIntent requires actor")
        if not self.source_ref or not isinstance(self.source_ref, str):
            raise SemanticNodeError("FreneticSliverActivateIntent requires source_ref")


P2_B3_53_INTENT_TYPES = (
    FieryGambitIntent,
    FreneticSliverGrantIntent,
    FreneticSliverActivateIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_53_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, FieryGambitIntent):
        return intent.actor, _execute_fiery_gambit(sink, intent)
    if isinstance(intent, FreneticSliverGrantIntent):
        return intent.actor, _execute_frenetic_sliver_grant(sink, intent)
    if isinstance(intent, FreneticSliverActivateIntent):
        return intent.actor, _execute_frenetic_sliver_activate(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_53 intent: {type(intent).__name__}")


def _execute_fiery_gambit(sink: Any, intent: FieryGambitIntent) -> dict[str, Any]:
    if intent.lost or intent.wins <= 0:
        result = {
            "lost": bool(intent.lost),
            "wins": 0,
            "flips": intent.flips,
            "effect_applied": False,
            "creature_damage": 0,
            "opponent_damage": {},
            "cards_drawn": 0,
            "lands_untapped": 0,
        }
        _emit_event(
            sink,
            FIERY_GAMBIT_EVENT,
            f"{FIERY_GAMBIT_NAME} has no effect ({'lost a flip' if intent.lost else 'no wins'}).",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                **result,
            },
            actor=intent.actor,
        )
        return result

    creature_damage = 0
    opponent_damage: dict[str, int] = {}
    cards_drawn = 0
    lands_untapped = 0

    if intent.wins >= 1 and intent.target_creature_ref:
        target = _card_by_ref(sink, intent.target_creature_ref)
        if _is_on_battlefield(target):
            creature_damage = _deal_creature_damage(
                sink,
                intent.actor,
                intent.source_ref,
                target,
                FIERY_GAMBIT_CREATURE_DAMAGE,
            )

    if intent.wins >= 2:
        opponents = [pid for pid in sink.state.players.keys() if pid != intent.actor]
        opponent_damage = _deal_opponent_damage(
            sink,
            intent.actor,
            intent.source_ref,
            opponents,
            FIERY_GAMBIT_OPPONENT_DAMAGE,
        )

    if intent.wins >= 3:
        cards_drawn = _draw_cards(sink, intent.actor, FIERY_GAMBIT_DRAW_COUNT)
        for card in list(sink.state.cards.values()):
            if (
                _is_on_battlefield(card)
                and getattr(card, "controller", None) == intent.actor
                and _is_land(sink, card)
                and getattr(card, "tapped", False)
            ):
                card.tapped = False
                lands_untapped += 1

    result = {
        "lost": False,
        "wins": intent.wins,
        "flips": intent.flips,
        "effect_applied": True,
        "creature_damage": creature_damage,
        "opponent_damage": opponent_damage,
        "cards_drawn": cards_drawn,
        "lands_untapped": lands_untapped,
    }
    _emit_event(
        sink,
        FIERY_GAMBIT_EVENT,
        (
            f"{FIERY_GAMBIT_NAME} resolved with {intent.wins} win(s): "
            f"{creature_damage} creature damage, "
            f"{len(opponent_damage)} opponent(s) hit for {FIERY_GAMBIT_OPPONENT_DAMAGE if opponent_damage else 0}, "
            f"{cards_drawn} card(s) drawn, {lands_untapped} land(s) untapped."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "target_creature_ref": intent.target_creature_ref,
            **result,
        },
        actor=intent.actor,
    )
    return result


def _execute_frenetic_sliver_grant(
    sink: Any, intent: FreneticSliverGrantIntent
) -> dict[str, Any]:
    granted_refs: list[str] = []
    source = _card_by_ref(sink, intent.source_ref)
    if _is_on_battlefield(source):
        for card in sink.state.cards.values():
            if not _is_on_battlefield(card) or not _is_sliver(sink, card):
                continue
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = {}
                card.annotations = ann
            abilities = ann.get("granted_activated_abilities")
            if not isinstance(abilities, list):
                abilities = []
                ann["granted_activated_abilities"] = abilities
            if FRENETIC_SLIVER_GRANT_TEXT not in abilities:
                abilities.append(FRENETIC_SLIVER_GRANT_TEXT)
            granted_refs.append(card.ref)

    _emit_event(
        sink,
        FRENETIC_SLIVER_GRANT_EVENT,
        f"{FRENETIC_SLIVER_NAME} grants its coin-flip ability to {len(granted_refs)} Sliver(s).",
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "granted_refs": tuple(granted_refs),
        },
        actor=intent.actor,
    )
    return {
        "source_ref": intent.source_ref,
        "granted_refs": tuple(granted_refs),
    }


def _execute_frenetic_sliver_activate(
    sink: Any, intent: FreneticSliverActivateIntent
) -> dict[str, Any]:
    card = _card_by_ref(sink, intent.source_ref)
    if not _is_on_battlefield(card):
        result = {
            "source_ref": intent.source_ref,
            "on_battlefield": False,
            "flipped": False,
            "won": None,
            "outcome": "not_on_battlefield",
        }
        _emit_event(
            sink,
            FRENETIC_SLIVER_RESOLVED_EVENT,
            f"{FRENETIC_SLIVER_NAME} ability did nothing; permanent is no longer on the battlefield.",
            {"controller": intent.actor, **result},
            actor=intent.actor,
        )
        return result

    seed = intent.seed if intent.seed is not None else _resolve_seed(sink)
    won = frenetic_sliver_flip(
        seed=seed,
        actor=intent.actor,
        source_ref=intent.source_ref,
        activation_key=intent.activation_key,
    )
    if won:
        owner = getattr(card, "owner", None) or intent.actor
        moved = _move_card_safely(
            sink,
            card,
            "exile",
            exiling_controller=intent.actor,
            reason=intent.reason,
        )
        exiled_card = moved if moved is not None else card
        if not isinstance(getattr(sink.state, "annotations", None), list):
            sink.state.annotations = []
        sink.state.annotations.append(
            {
                "kind": FRENETIC_SLIVER_DELAYED_RETURN_KEY,
                "object_id": getattr(exiled_card, "object_id", card.object_id),
                "ref": getattr(exiled_card, "ref", card.ref),
                "logical_object_id": getattr(exiled_card, "logical_object_id", None),
                "owner": owner,
                "actor": intent.actor,
                "turn_sequence": getattr(sink.state, "turn_sequence", 0),
                "resolved": False,
            }
        )
        result = {
            "source_ref": intent.source_ref,
            "on_battlefield": True,
            "flipped": True,
            "won": True,
            "outcome": "exiled_pending_return",
            "owner": owner,
        }
    else:
        _move_card_safely(
            sink,
            card,
            "graveyard",
            reason=intent.reason,
        )
        result = {
            "source_ref": intent.source_ref,
            "on_battlefield": True,
            "flipped": True,
            "won": False,
            "outcome": "sacrificed",
        }

    _emit_event(
        sink,
        FRENETIC_SLIVER_RESOLVED_EVENT,
        (
            f"{intent.actor} flipped a coin for {card.printed_name} and "
            f"{'won (exiled, returns at next end step)' if won else 'lost (sacrificed)'}."
        ),
        {"controller": intent.actor, **result},
        actor=intent.actor,
    )
    return result


def resolve_frenetic_sliver_end_step_returns(
    sink: Any, *, actor: str | None = None
) -> list[dict[str, Any]]:
    """Resolve pending Frenetic Sliver delayed triggers at the beginning of the next end step."""
    anns = getattr(sink.state, "annotations", None)
    if not isinstance(anns, list):
        return []
    returned: list[dict[str, Any]] = []
    for entry in anns:
        if (
            not isinstance(entry, dict)
            or entry.get("kind") != FRENETIC_SLIVER_DELAYED_RETURN_KEY
            or entry.get("resolved") is True
        ):
            continue
        card = sink.state.cards.get(entry.get("object_id")) or _card_by_ref(sink, entry.get("ref"))
        entry["resolved"] = True
        if card is None or getattr(card, "zone", None) != "exile":
            continue
        expected_lid = entry.get("logical_object_id")
        if expected_lid is not None and getattr(card, "logical_object_id", None) != expected_lid:
            continue
        owner = entry.get("owner") or getattr(card, "owner", None) or actor or entry.get("actor")
        _move_card_safely(
            sink,
            card,
            "battlefield",
            controller=owner,
            reason=FRENETIC_SLIVER_NAME,
        )
        rec = {
            "object_id": card.object_id,
            "ref": card.ref,
            "owner": owner,
            "returned": True,
        }
        returned.append(rec)
        _emit_event(
            sink,
            FRENETIC_SLIVER_RETURNED_EVENT,
            f"{card.printed_name} returned to the battlefield under {owner}'s control.",
            rec,
            actor=owner,
        )
    return returned


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_53_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_53_OPS:
        return None
    if raw_effect.get("p2_b3_53_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_53_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op == FIERY_GAMBIT_OP:
        targets = getattr(item, "targets", None) or ()
        if targets and not bound.get("_target_creature_ref"):
            first_target = targets[0]
            if isinstance(first_target, str) and first_target:
                bound["_target_creature_ref"] = first_target
        if "_seed" not in bound:
            bound["_seed"] = _resolve_seed(host)
    elif op == FRENETIC_SLIVER_ACTIVATE_OP:
        if "_seed" not in bound:
            bound["_seed"] = _resolve_seed(host)
        stack_id = getattr(item, "stack_id", None)
        if isinstance(stack_id, str) and stack_id and not bound.get("_activation_key"):
            bound["_activation_key"] = stack_id

    return bound


__all__ = [
    "FIERY_GAMBIT_CAPABILITY",
    "FIERY_GAMBIT_CREATURE_DAMAGE",
    "FIERY_GAMBIT_DECISIONS",
    "FIERY_GAMBIT_DRAW_COUNT",
    "FIERY_GAMBIT_EVENT",
    "FIERY_GAMBIT_HANDLER_ID",
    "FIERY_GAMBIT_NAME",
    "FIERY_GAMBIT_OP",
    "FIERY_GAMBIT_OPPONENT_DAMAGE",
    "FIERY_GAMBIT_ORACLE_ID",
    "FIERY_GAMBIT_TEMPLATE_ID",
    "FRENETIC_SLIVER_ACTIVATE_HANDLER_ID",
    "FRENETIC_SLIVER_ACTIVATE_OP",
    "FRENETIC_SLIVER_CAPABILITY",
    "FRENETIC_SLIVER_DELAYED_RETURN_KEY",
    "FRENETIC_SLIVER_GRANT_EVENT",
    "FRENETIC_SLIVER_GRANT_HANDLER_ID",
    "FRENETIC_SLIVER_GRANT_OP",
    "FRENETIC_SLIVER_GRANT_TEMPLATE_ID",
    "FRENETIC_SLIVER_GRANT_TEXT",
    "FRENETIC_SLIVER_NAME",
    "FRENETIC_SLIVER_ORACLE_ID",
    "FRENETIC_SLIVER_RESOLVED_EVENT",
    "FRENETIC_SLIVER_RETURNED_EVENT",
    "P2_B3_53_INTENT_TYPES",
    "P2_B3_53_OPS",
    "P2_B3_53_ORACLE_IDS",
    "FieryGambitIntent",
    "FreneticSliverActivateIntent",
    "FreneticSliverGrantIntent",
    "bind_p2_b3_53_effect",
    "execute_p2_b3_53_intent",
    "fiery_gambit_flip",
    "frenetic_sliver_flip",
    "is_frenetic_sliver_ability_available",
    "resolve_frenetic_sliver_end_step_returns",
]
