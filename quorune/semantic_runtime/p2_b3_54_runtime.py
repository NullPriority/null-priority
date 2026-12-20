"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-114`` (``p2-b3-54``).

Cards covered:
1. Goblin Archaeologist (``7d61dd63-7c39-4d43-ba8e-a4e1b98c2192``, DST)
   - ``{R}, {T}: Flip a coin. If you win the flip, destroy target artifact and
     untap this creature. If you lose the flip, sacrifice this creature.``

2. Goblin Kaboomist (``5209e1da-aeed-45b3-9640-c2db121d6612``, M15)
   - ``At the beginning of your upkeep, create a colorless artifact token named
     Land Mine with "{R}, Sacrifice this token: This token deals 2 damage to
     target attacking creature without flying." Then flip a coin. If you lose
     the flip, this creature deals 2 damage to itself.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GOBLIN_ARCHAEOLOGIST_ORACLE_ID = "7d61dd63-7c39-4d43-ba8e-a4e1b98c2192"
GOBLIN_ARCHAEOLOGIST_NAME = "Goblin Archaeologist"
GOBLIN_ARCHAEOLOGIST_CAPABILITY = (
    "activation.goblin_archaeologist.coin_flip_destroy_artifact_or_sacrifice"
)
GOBLIN_ARCHAEOLOGIST_TEMPLATE_ID = "p2-b3-54-goblin-archaeologist-activate-v1"
GOBLIN_ARCHAEOLOGIST_OP = "p2_b3_54_goblin_archaeologist_activate"
GOBLIN_ARCHAEOLOGIST_HANDLER_ID = "choice.p2_b3_54.goblin_archaeologist.v1"
GOBLIN_ARCHAEOLOGIST_EVENT = "p2.b3_54.goblin_archaeologist.resolved"

GOBLIN_KABOOMIST_ORACLE_ID = "5209e1da-aeed-45b3-9640-c2db121d6612"
GOBLIN_KABOOMIST_NAME = "Goblin Kaboomist"
GOBLIN_KABOOMIST_CAPABILITY = "trigger.goblin_kaboomist.upkeep_land_mine_coin_flip"
GOBLIN_KABOOMIST_TEMPLATE_ID = "p2-b3-54-goblin-kaboomist-upkeep-v1"
GOBLIN_KABOOMIST_OP = "p2_b3_54_goblin_kaboomist_upkeep"
GOBLIN_KABOOMIST_HANDLER_ID = "choice.p2_b3_54.goblin_kaboomist_upkeep.v1"
GOBLIN_KABOOMIST_EVENT = "p2.b3_54.goblin_kaboomist.upkeep_resolved"

LAND_MINE_ABILITY_TEXT = (
    "{R}, Sacrifice this token: This token deals 2 damage to target attacking "
    "creature without flying."
)

LAND_MINE_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Land Mine",
    "type_line": "Token Artifact",
    "types": ["Artifact"],
    "subtypes": [],
    "supertypes": [],
    "colors": [],
    "power": None,
    "toughness": None,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
    "oracle_text": LAND_MINE_ABILITY_TEXT,
}

P2_B3_54_ORACLE_IDS: dict[str, str] = {
    GOBLIN_ARCHAEOLOGIST_NAME: GOBLIN_ARCHAEOLOGIST_ORACLE_ID,
    GOBLIN_KABOOMIST_NAME: GOBLIN_KABOOMIST_ORACLE_ID,
}

P2_B3_54_OPS: frozenset[str] = frozenset(
    {
        GOBLIN_ARCHAEOLOGIST_OP,
        GOBLIN_KABOOMIST_OP,
    }
)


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


def _is_on_battlefield(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    return True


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


def _is_artifact(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "Artifact" in types


def _is_indestructible(host: Any, card: Any) -> bool:
    kw_fn = getattr(host, "_effective_keywords", None)
    if callable(kw_fn):
        try:
            kws = kw_fn(card)
            if kws and any(str(k).lower() == "indestructible" for k in kws):
                return True
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
        if ann.get("indestructible") is True:
            return True
    return False


def _resolve_seed(sink: Any) -> Any:
    seed = getattr(sink.state, "rng_seed", None)
    if seed is None:
        seed = getattr(sink.state, "seed", None)
    if seed is None:
        config = getattr(sink, "config", None) or getattr(sink.state, "config", None)
        seed = getattr(config, "seed", 0)
    return seed


def _move_to_graveyard(sink: Any, card: Any, *, actor: str, reason: str) -> None:
    move_card = getattr(sink, "move_card", None)
    if callable(move_card):
        move_card(
            card.object_id,
            "graveyard",
            actor=actor,
            reason=reason,
        )
        return
    owner = getattr(card, "owner", None) or getattr(card, "controller", None) or actor
    prev_zone = getattr(card, "zone", None)
    if prev_zone:
        prev_player = sink.state.players.get(getattr(card, "controller", owner))
        if prev_player is not None and prev_zone in prev_player.zones:
            if card.object_id in prev_player.zones[prev_zone]:
                prev_player.zones[prev_zone].remove(card.object_id)
    owner_player = sink.state.players.get(owner)
    if owner_player is not None and "graveyard" in owner_player.zones:
        owner_player.zones["graveyard"].append(card.object_id)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False
    card.zone_change_counter = int(getattr(card, "zone_change_counter", 0)) + 1


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_players: list[str] | tuple[str, ...] = (),
    actor: str | None = None,
) -> None:
    if actor is None:
        actor = str(details.get("controller") or details.get("player") or "")
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    record = getattr(sink, "record_event", None)
    if callable(record):
        record(code, summary, details, changed_players=list(changed_players))


def legal_artifact_target_refs(host: Any) -> tuple[str, ...]:
    """Return refs of all legal artifact permanents on the battlefield."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for card in state.cards.values():
        if _is_on_battlefield(host, card) and _is_artifact(host, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GoblinArchaeologistIntent:
    actor: str
    source_ref: str
    target_ref: str
    stack_ref: str = ""
    reason: str = GOBLIN_ARCHAEOLOGIST_NAME


@dataclass(frozen=True, slots=True)
class GoblinKaboomistUpkeepIntent:
    actor: str
    source_ref: str
    stack_ref: str = ""
    reason: str = GOBLIN_KABOOMIST_NAME


P2_B3_54_INTENT_TYPES: tuple[type[Any], ...] = (
    GoblinArchaeologistIntent,
    GoblinKaboomistUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_54_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GoblinArchaeologistIntent):
        return intent.actor, _execute_goblin_archaeologist(sink, intent)
    if isinstance(intent, GoblinKaboomistUpkeepIntent):
        return intent.actor, _execute_goblin_kaboomist_upkeep(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_54 intent: {type(intent).__name__}")


def _execute_goblin_archaeologist(
    sink: Any, intent: GoblinArchaeologistIntent
) -> dict[str, Any]:
    """Resolve Goblin Archaeologist's activated ability (CR 602.1, 608.2b, 701.7, 701.17, 705.1).

    - If the target artifact is no longer on the battlefield or no longer an
      artifact at resolution, the ability fizzles and NO coin is flipped.
    - Otherwise, flip a coin deterministically:
      * Win: destroy target artifact (if not indestructible) and untap Goblin
        Archaeologist (if still on the battlefield).
      * Loss: sacrifice Goblin Archaeologist (if still on the battlefield and
        controlled by ``intent.actor``).
    """
    from ..rules.random_selection import flip_fixed_coin

    target = _card_by_ref(sink, intent.target_ref)
    target_legal = (
        target is not None
        and _is_on_battlefield(sink, target)
        and _is_artifact(sink, target)
    )
    if not target_legal:
        _emit_event(
            sink,
            "ability.fizzle",
            (
                f"{GOBLIN_ARCHAEOLOGIST_NAME}'s ability does not resolve; "
                "target is no longer a legal artifact."
            ),
            {
                "player": intent.actor,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "stack": intent.stack_ref,
                "flipped": False,
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {"fizzled": True, "flipped": False, "outcome": "fizzled"}

    seed = _resolve_seed(sink)
    key_token = intent.stack_ref or f"rev:{getattr(sink.state, 'revision', 0)}"
    won = flip_fixed_coin(
        seed=seed,
        instruction_key=f"p2_b3_54:goblin_archaeologist:{key_token}:{intent.source_ref}:{target.ref}",
        seat=intent.actor,
    )
    _emit_event(
        sink,
        "coin.flip",
        (
            f"{intent.actor} flipped a coin for {GOBLIN_ARCHAEOLOGIST_NAME} "
            f"and {'won' if won else 'lost'}."
        ),
        {
            "player": intent.actor,
            "won": won,
            "source_ref": intent.source_ref,
            "target_ref": target.ref,
            "stack": intent.stack_ref,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )

    source = _card_by_ref(sink, intent.source_ref)
    destroyed = False
    untapped = False
    sacrificed = False

    if won:
        if not _is_indestructible(sink, target):
            _move_to_graveyard(
                sink, target, actor=intent.actor, reason=f"{intent.reason}:destroy"
            )
            destroyed = True
        if source is not None and _is_on_battlefield(sink, source):
            if getattr(source, "tapped", False):
                source.tapped = False
            untapped = True
        outcome = "won"
    else:
        if (
            source is not None
            and _is_on_battlefield(sink, source)
            and getattr(source, "controller", None) == intent.actor
        ):
            _move_to_graveyard(
                sink, source, actor=intent.actor, reason=f"{intent.reason}:sacrifice"
            )
            sacrificed = True
        outcome = "lost"

    result = {
        "fizzled": False,
        "flipped": True,
        "won": won,
        "outcome": outcome,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "destroyed": destroyed,
        "untapped": untapped,
        "sacrificed": sacrificed,
    }
    _emit_event(
        sink,
        GOBLIN_ARCHAEOLOGIST_EVENT,
        f"{GOBLIN_ARCHAEOLOGIST_NAME} coin flip {outcome}.",
        {"controller": intent.actor, **result},
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return result


def _create_land_mine_token(sink: Any, actor: str, reason: str) -> str:
    from ..token_creation import create_tokens

    created_refs = create_tokens(
        sink,
        actor,
        name="Land Mine",
        quantity=1,
        tapped=False,
        characteristics=dict(LAND_MINE_TOKEN_CHARACTERISTICS),
        reason=reason,
    )
    ref = str(created_refs[0])
    tok = _card_by_ref(sink, ref)
    if tok is not None:
        if not isinstance(getattr(tok, "annotations", None), dict):
            tok.annotations = {}
        tok.annotations["oracle_text"] = LAND_MINE_ABILITY_TEXT
        tok.annotations["land_mine_token"] = True
        tok.annotations["type_line"] = "Token Artifact"
        tok.annotations["colors"] = []
    return ref


def _execute_goblin_kaboomist_upkeep(
    sink: Any, intent: GoblinKaboomistUpkeepIntent
) -> dict[str, Any]:
    """Resolve Goblin Kaboomist's upkeep trigger (CR 111.1, 120.1, 603.2, 705.1).

    1. Create a colorless artifact token named Land Mine with
       ``{R}, Sacrifice this token: This token deals 2 damage to target
       attacking creature without flying.``
    2. Flip a coin deterministically.
    3. If lost and Goblin Kaboomist is still on the battlefield, Goblin
       Kaboomist deals 2 damage to itself.
    """
    from ..damage import damage_proposal, resolve_damage_batch
    from ..rules.random_selection import flip_fixed_coin

    token_ref = _create_land_mine_token(sink, intent.actor, intent.reason)

    seed = _resolve_seed(sink)
    key_token = intent.stack_ref or f"rev:{getattr(sink.state, 'revision', 0)}"
    won = flip_fixed_coin(
        seed=seed,
        instruction_key=f"p2_b3_54:goblin_kaboomist:{key_token}:{intent.source_ref}",
        seat=intent.actor,
    )
    _emit_event(
        sink,
        "coin.flip",
        (
            f"{intent.actor} flipped a coin for {GOBLIN_KABOOMIST_NAME} "
            f"and {'won' if won else 'lost'}."
        ),
        {
            "player": intent.actor,
            "won": won,
            "source_ref": intent.source_ref,
            "token_ref": token_ref,
            "stack": intent.stack_ref,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )

    self_damage = 0
    if not won:
        source = _card_by_ref(sink, intent.source_ref)
        if source is not None and _is_on_battlefield(sink, source):
            rev = int(getattr(sink.state, "revision", 0))
            ev_seq = int(getattr(sink.state, "event_sequence", 0))
            proposal = damage_proposal(
                sink,
                proposal_id=f"damage.goblin_kaboomist:{rev}:{ev_seq + 1}:0",
                actor=intent.actor,
                source_ref=source.ref,
                target=source.ref,
                amount=2,
                combat=False,
                reason=f"{intent.reason}:self_damage",
            )
            resolve_damage_batch(sink, (proposal,))
            self_damage = 2

    result = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "token_ref": token_ref,
        "flipped": True,
        "won": won,
        "self_damage": self_damage,
    }
    _emit_event(
        sink,
        GOBLIN_KABOOMIST_EVENT,
        (
            f"{GOBLIN_KABOOMIST_NAME} created Land Mine ({token_ref}); "
            f"coin flip {'won' if won else 'lost'}"
            + (f", dealt {self_damage} damage to itself." if self_damage else ".")
        ),
        result,
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return result


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_54_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_54_OPS:
        return None
    if raw_effect.get("p2_b3_54_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_54_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    stack_ref = getattr(item, "ref", None)
    if isinstance(stack_ref, str) and stack_ref and not bound.get("_stack_ref"):
        bound["_stack_ref"] = stack_ref

    if op == GOBLIN_ARCHAEOLOGIST_OP:
        details = getattr(item, "event_details", None) or getattr(item, "details", None)
        if isinstance(details, Mapping) and not bound.get("_target_ref"):
            target_ref = details.get("target_ref") or details.get("target")
            if isinstance(target_ref, str) and target_ref:
                bound["_target_ref"] = target_ref

    return bound
