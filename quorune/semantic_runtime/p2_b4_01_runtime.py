"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-121`` (``p2-b4-01``).

Cards covered:
1. Smoke Spirits' Aid (``8fef58ff-4743-4065-9df0-c5edf9aa2502``)
   - ``For each of up to X target creatures, create a red Aura enchantment
     token named Smoke Blessing attached to that creature. Those tokens have
     enchant creature and "When enchanted creature dies, it deals 1 damage to
     its controller and you create a Treasure token."``

2. Donal, Herald of Wings (``1c9f2b6e-a0eb-493e-8c43-3a14f6d95a53``)
   - ``Whenever you cast a nonlegendary creature spell with flying, you may
     copy it, except the copy is a 1/1 Spirit in addition to its other types.
     Do this only once each turn. (The copy becomes a token.)``
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SMOKE_SPIRITS_AID_ORACLE_ID = "8fef58ff-4743-4065-9df0-c5edf9aa2502"
SMOKE_SPIRITS_AID_NAME = "Smoke Spirits' Aid"
SMOKE_SPIRITS_AID_CAPABILITY = "spell.smoke_spirits_aid.smoke_blessing_auras"
SMOKE_SPIRITS_AID_TEMPLATE_ID = "p2-b4-01-smoke-spirits-aid-v1"
SMOKE_SPIRITS_AID_OP = "p2_b4_01_smoke_spirits_aid"
SMOKE_SPIRITS_AID_HANDLER_ID = "choice.p2_b4_01.smoke_spirits_aid.v1"
SMOKE_SPIRITS_AID_EVENT = "p2.b4_01.smoke_spirits_aid.resolved"
SMOKE_BLESSING_TOKEN_NAME = "Smoke Blessing"
SMOKE_BLESSING_EFFECT_PREFIX = "p2_b4_01:smoke_blessing:"

SMOKE_BLESSING_DEATH_OP = "p2_b4_01_smoke_blessing_death"
SMOKE_BLESSING_DEATH_HANDLER_ID = "choice.p2_b4_01.smoke_blessing_death.v1"
SMOKE_BLESSING_DEATH_EVENT = "p2.b4_01.smoke_blessing.death_triggered"

DONAL_ORACLE_ID = "1c9f2b6e-a0eb-493e-8c43-3a14f6d95a53"
DONAL_NAME = "Donal, Herald of Wings"
DONAL_CAPABILITY = "trigger.donal_herald_of_wings.copy_flying_creature_spell"
DONAL_TEMPLATE_ID = "p2-b4-01-donal-herald-of-wings-v1"
DONAL_OP = "p2_b4_01_donal_copy"
DONAL_HANDLER_ID = "choice.p2_b4_01.donal_herald_of_wings.v1"
DONAL_EVENT = "p2.b4_01.donal_herald_of_wings.copied"
DONAL_STATS_PREFIX = "donal_copied_turn:"

P2_B4_01_ORACLE_IDS: dict[str, str] = {
    SMOKE_SPIRITS_AID_NAME: SMOKE_SPIRITS_AID_ORACLE_ID,
    DONAL_NAME: DONAL_ORACLE_ID,
}

P2_B4_01_OPS: frozenset[str] = frozenset(
    {
        SMOKE_SPIRITS_AID_OP,
        SMOKE_BLESSING_DEATH_OP,
        DONAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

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
    if actor and hasattr(sink.state, "annotations") and isinstance(sink.state.annotations, list):
        sink.state.annotations.append({"code": code, "actor": actor, **details})


def _card_data(host: Any, card: Any) -> dict[str, Any]:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                return dict(data)
        except Exception:
            pass
    out: dict[str, Any] = {}
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("type_line", "keywords", "oracle_text", "name", "colors", "power", "toughness"):
            if key in ann:
                out[key] = ann[key]
    if "type_line" not in out:
        tl = getattr(card, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            out["type_line"] = tl
    db = getattr(host, "card_db", None) or getattr(host, "db", None)
    oid = getattr(card, "oracle_id", None)
    if db is not None and oid:
        try:
            rec = db.by_oracle_id(oid)
            if rec is not None:
                if not out.get("type_line") and getattr(rec, "type_line", None):
                    out["type_line"] = str(rec.type_line)
                if not out.get("keywords") and getattr(rec, "keywords", None):
                    out["keywords"] = list(rec.keywords)
                if not out.get("oracle_text") and getattr(rec, "oracle_text", None):
                    out["oracle_text"] = str(rec.oracle_text)
                if not out.get("name") and getattr(rec, "name", None):
                    out["name"] = str(rec.name)
                if "power" not in out and getattr(rec, "power", None) is not None:
                    out["power"] = rec.power
                if "toughness" not in out and getattr(rec, "toughness", None) is not None:
                    out["toughness"] = rec.toughness
        except Exception:
            pass
    return out


def _is_battlefield_creature(host: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    data = _card_data(host, card)
    tl = str(data.get("type_line") or "")
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _card_by_ref(state: Any, ref: str) -> Any | None:
    if not ref:
        return None
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _card_keywords_lower(data: Mapping[str, Any]) -> set[str]:
    raw_kw = data.get("keywords") or ()
    result = {str(k).strip().lower() for k in raw_kw if str(k).strip()}
    oracle_text = str(data.get("oracle_text") or "").lower()
    if oracle_text:
        for line in oracle_text.splitlines():
            parts = [p.strip().rstrip(".") for p in line.split(",")]
            if "flying" in parts:
                result.add("flying")
    return result


def is_eligible_donal_spell(
    host: Any,
    controller: str,
    item: Any,
    *,
    source_object_id: str = "",
) -> bool:
    """Return True if ``item`` is a nonlegendary creature spell with flying
    cast by ``controller`` and Donal has not already copied a spell this turn."""
    if item is None:
        return False
    if getattr(item, "controller", None) != controller:
        return False
    if getattr(item, "kind", None) != "spell":
        return False

    state = getattr(host, "state", None)
    if state is not None:
        player = state.players.get(controller)
        if player is not None and source_object_id:
            turn_seq = int(getattr(state, "turn_sequence", 0) or 0)
            last_turn = player.stats.get(f"{DONAL_STATS_PREFIX}{source_object_id}")
            if last_turn is not None and int(last_turn) == turn_seq:
                return False

    card = None
    card_oid = getattr(item, "card_object_id", None)
    if state is not None and card_oid:
        card = state.cards.get(card_oid)

    if card is not None:
        data = _card_data(host, card)
    else:
        ctx = getattr(item, "context", None) or {}
        data = dict(ctx.get("copiable_characteristics") or {})

    tl = str(data.get("type_line") or "")
    if not tl:
        return False
    types, _, supertypes = type_parts(tl)
    if "creature" not in types:
        return False
    if "legendary" in supertypes:
        return False
    keywords = _card_keywords_lower(data)
    return "flying" in keywords


def _donal_characteristics(raw_chars: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of ``raw_chars`` modified to be a 1/1 Spirit in addition
    to its other types (preserving all other copiable characteristics)."""
    chars = copy.deepcopy(dict(raw_chars))
    chars["power"] = "1"
    chars["toughness"] = "1"

    tl = str(chars.get("type_line") or "Creature")
    if "—" in tl:
        left, right = tl.split("—", 1)
        subtypes = [tok for tok in right.strip().split() if tok]
        if not any(tok.lower() == "spirit" for tok in subtypes):
            subtypes.append("Spirit")
        chars["type_line"] = f"{left.strip()} — {' '.join(subtypes)}"
    else:
        chars["type_line"] = f"{tl.strip()} — Spirit"

    raw_subtypes = chars.get("subtypes")
    if isinstance(raw_subtypes, (list, tuple)):
        subs = [str(s) for s in raw_subtypes]
        if not any(s.lower() == "spirit" for s in subs):
            subs.append("Spirit")
        chars["subtypes"] = subs

    return chars


def _capture_spell_snapshot(host: Any, item: Any) -> dict[str, Any]:
    """Capture an immutable spell snapshot for CR 707.10 LKI copy fallback."""
    card = host.state.cards.get(item.card_object_id or "") if getattr(item, "card_object_id", None) else None
    copiable: dict[str, Any] = {}
    if card is not None:
        if callable(getattr(host, "_spell_copy_characteristics", None)):
            copiable = copy.deepcopy(dict(host._spell_copy_characteristics(card)))
        elif callable(getattr(host, "_copyable_characteristics", None)):
            copiable = copy.deepcopy(dict(host._copyable_characteristics(card)))
        else:
            copiable = _card_data(host, card)
    return {
        "stack_ref": str(getattr(item, "ref", "") or ""),
        "kind": str(getattr(item, "kind", "spell") or "spell"),
        "label": str(getattr(item, "label", "Spell") or "Spell"),
        "controller": str(getattr(item, "controller", "") or ""),
        "card_object_id": str(item.card_object_id) if getattr(item, "card_object_id", None) else None,
        "source_object_id": getattr(item, "source_object_id", None),
        "semantic_key": getattr(item, "semantic_key", None),
        "targets": [str(t) for t in (getattr(item, "targets", None) or ())],
        "modes": copy.deepcopy(list(getattr(item, "modes", None) or ())),
        "x_value": getattr(item, "x_value", None),
        "chosen_face": getattr(item, "chosen_face", None),
        "notes": getattr(item, "notes", None),
        "default_destination": getattr(item, "default_destination", None),
        "referred_object_ids": copy.deepcopy(list(getattr(item, "referred_object_ids", None) or ())),
        "target_groups": copy.deepcopy(dict((getattr(item, "context", None) or {}).get("target_groups") or {})),
        "target_snapshots": copy.deepcopy(dict((getattr(item, "context", None) or {}).get("target_snapshots") or {})),
        "copiable_characteristics": copiable,
        "context": copy.deepcopy(
            {
                k: v
                for k, v in dict(getattr(item, "context", None) or {}).items()
                if k not in {"currently_resolving", "event"}
            }
        ),
    }


def _donal_turn_stat_key(source_object_id: str) -> str:
    return f"{DONAL_STATS_PREFIX}{source_object_id or 'donal'}"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SmokeSpiritsAidIntent:
    """Create a red Smoke Blessing Aura token attached to each legal target creature."""

    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    target_logical_ids: tuple[str, ...]
    x_value: int
    reason: str = SMOKE_SPIRITS_AID_NAME


@dataclass(frozen=True, slots=True)
class SmokeBlessingDeathIntent:
    """Execute the Smoke Blessing death trigger: 1 damage to enchanted creature's
    controller and create a Treasure token for the Aura's controller."""

    actor: str
    aura_ref: str
    enchanted_ref: str
    enchanted_controller: str
    reason: str = SMOKE_BLESSING_TOKEN_NAME


@dataclass(frozen=True, slots=True)
class DonalHeraldOfWingsCopyIntent:
    """Copy a qualifying flying nonlegendary creature spell as a 1/1 Spirit token copy."""

    actor: str
    source_object_id: str
    source_stack_ref: str
    copy_chosen: bool
    spell_snapshot: Mapping[str, Any]
    reason: str = DONAL_NAME


P2_B4_01_INTENT_TYPES = (
    SmokeSpiritsAidIntent,
    SmokeBlessingDeathIntent,
    DonalHeraldOfWingsCopyIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b4_01_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SmokeSpiritsAidIntent):
        return intent.actor, _execute_smoke_spirits_aid(sink, intent)
    if isinstance(intent, SmokeBlessingDeathIntent):
        return intent.actor, _execute_smoke_blessing_death(sink, intent)
    if isinstance(intent, DonalHeraldOfWingsCopyIntent):
        return intent.actor, _execute_donal_copy(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_01 intent type: {type(intent).__name__}")


def _execute_smoke_spirits_aid(sink: Any, intent: SmokeSpiritsAidIntent) -> dict[str, Any]:
    from ..continuous_effects import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..object_predicate import ObjectQuerySpec
    from ..token_creation import create_tokens

    actor = intent.actor
    state = sink.state
    if actor not in getattr(sink, "active_seats", state.players):
        return {"created_tokens": (), "reason": "controller_inactive"}

    max_targets = max(0, int(intent.x_value))
    chosen_refs = list(intent.target_refs)[:max_targets]
    expected_loids = list(intent.target_logical_ids)[:max_targets]
    if len(expected_loids) < len(chosen_refs):
        expected_loids.extend([""] * (len(chosen_refs) - len(expected_loids)))

    aura_characteristics: dict[str, Any] = {
        "type_line": "Enchantment",
        "colors": ["R"],
        "oracle_text": (
            'Enchant creature\n'
            'When enchanted creature dies, it deals 1 damage to its controller '
            'and you create a Treasure token.'
        ),
        "keywords": ["Enchant"],
    }

    created_refs: list[str] = []
    attached_targets: list[str] = []

    for target_ref, expected_loid in zip(chosen_refs, expected_loids):
        target = _card_by_ref(state, target_ref)
        if target is None or not _is_battlefield_creature(sink, target):
            continue
        if expected_loid and getattr(target, "logical_object_id", "") != expected_loid:
            continue

        refs = create_tokens(
            sink,
            actor,
            name=SMOKE_BLESSING_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=dict(aura_characteristics),
            reason=intent.reason or SMOKE_SPIRITS_AID_NAME,
        )
        if not refs:
            continue

        token_ref = refs[0]
        token_card = _card_by_ref(state, token_ref)
        if token_card is None:
            continue

        token_card.attached_to = target.object_id

        # Grant Aura subtype via Layer 4 continuous effect while attached.
        type_effect = ContinuousEffect(
            effect_id=f"{SMOKE_BLESSING_EFFECT_PREFIX}type:{token_card.object_id}",
            source_id=token_card.object_id,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Aura",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(
                ContinuousObjectIdentity(token_card.object_id, token_card.logical_object_id),
            ),
        )
        commit_continuous_effect(state, type_effect)

        # Record death-trigger attachment metadata in state annotations.
        if hasattr(state, "annotations") and isinstance(state.annotations, list):
            state.annotations.append(
                {
                    "kind": "smoke_blessing_aura",
                    "aura_object_id": token_card.object_id,
                    "aura_ref": token_ref,
                    "aura_controller": actor,
                    "enchanted_object_id": target.object_id,
                    "enchanted_ref": target.ref,
                    "enchanted_logical_object_id": getattr(target, "logical_object_id", ""),
                    "enchanted_controller": getattr(target, "controller", ""),
                    "source_ref": intent.source_ref,
                }
            )

        created_refs.append(token_ref)
        attached_targets.append(target.ref)

    _emit_event(
        sink,
        SMOKE_SPIRITS_AID_EVENT,
        f"{SMOKE_SPIRITS_AID_NAME}: created {len(created_refs)} {SMOKE_BLESSING_TOKEN_NAME} Aura token(s).",
        {
            "controller": actor,
            "source_ref": intent.source_ref,
            "x_value": max_targets,
            "created_tokens": tuple(created_refs),
            "attached_targets": tuple(attached_targets),
        },
        changed_players=[actor],
        actor=actor,
    )
    return {
        "created_tokens": tuple(created_refs),
        "attached_targets": tuple(attached_targets),
        "x_value": max_targets,
    }


def _execute_smoke_blessing_death(sink: Any, intent: SmokeBlessingDeathIntent) -> dict[str, Any]:
    from ..token_creation import create_tokens

    state = sink.state
    actor = intent.actor
    victim = intent.enchanted_controller

    damage_dealt = False
    if victim in state.players:
        deal_damage = getattr(sink, "deal_damage", None)
        if callable(deal_damage):
            try:
                deal_damage(
                    source=intent.enchanted_ref or intent.aura_ref,
                    target=victim,
                    amount=1,
                    combat=False,
                    reason=f"{SMOKE_BLESSING_TOKEN_NAME} death trigger",
                )
                damage_dealt = True
            except Exception:
                damage_dealt = False
        if not damage_dealt:
            state.players[victim].life -= 1
            damage_dealt = True

    treasure_refs: list[str] = []
    if actor in state.players:
        treasure_chars: dict[str, Any] = {
            "type_line": "Artifact — Treasure",
            "colors": [],
            "oracle_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
        }
        refs = create_tokens(
            sink,
            actor,
            name="Treasure",
            quantity=1,
            tapped=False,
            characteristics=treasure_chars,
            reason=f"{SMOKE_BLESSING_TOKEN_NAME} death trigger",
        )
        treasure_refs = list(refs or ())

    changed = [p for p in dict.fromkeys([actor, victim]) if p in state.players]
    _emit_event(
        sink,
        SMOKE_BLESSING_DEATH_EVENT,
        (
            f"{SMOKE_BLESSING_TOKEN_NAME}: dealt 1 damage to {victim} "
            f"and {actor} created {len(treasure_refs)} Treasure token(s)."
        ),
        {
            "aura_ref": intent.aura_ref,
            "aura_controller": actor,
            "enchanted_ref": intent.enchanted_ref,
            "enchanted_controller": victim,
            "damage_dealt": 1 if damage_dealt else 0,
            "treasure_tokens": tuple(treasure_refs),
        },
        changed_players=changed,
        actor=actor,
    )
    return {
        "damage_dealt": 1 if damage_dealt else 0,
        "treasure_tokens": tuple(treasure_refs),
    }


def _execute_donal_copy(sink: Any, intent: DonalHeraldOfWingsCopyIntent) -> dict[str, Any]:
    from .. import spell_copy_engine_adapter as copy_events
    from ..model import StackItem

    state = sink.state
    actor = intent.actor
    if not intent.copy_chosen:
        return {"copied": False, "reason": "declined"}

    turn_seq = int(getattr(state, "turn_sequence", 0) or 0)
    stat_key = _donal_turn_stat_key(intent.source_object_id)
    player = state.players.get(actor)
    if player is not None:
        last_turn = player.stats.get(stat_key)
        if last_turn is not None and int(last_turn) == turn_seq:
            return {"copied": False, "reason": "once_per_turn_limit"}

    snap = dict(intent.spell_snapshot or {})
    source_stack_ref = intent.source_stack_ref or str(snap.get("stack_ref") or "")
    live_target = next(
        (s for s in reversed(state.stack) if s.ref == source_stack_ref and s.kind == "spell"),
        None,
    )

    copied = None
    lki = False
    if live_target is not None:
        orig_card = state.cards.get(live_target.card_object_id or "") if live_target.card_object_id else None
        if orig_card is not None and callable(getattr(sink, "_spell_copy_characteristics", None)):
            raw_chars = sink._spell_copy_characteristics(orig_card)
        elif orig_card is not None and callable(getattr(sink, "_copyable_characteristics", None)):
            raw_chars = sink._copyable_characteristics(orig_card)
        else:
            raw_chars = dict(snap.get("copiable_characteristics") or {"name": live_target.label, "type_line": "Creature"})
        donal_chars = _donal_characteristics(raw_chars)
        target_groups = copy.deepcopy(dict((getattr(live_target, "context", None) or {}).get("target_groups") or {}))
        target_snapshots = copy.deepcopy(dict((getattr(live_target, "context", None) or {}).get("target_snapshots") or {}))
        copied = sink._copy_stack_item(
            controller=actor,
            target=live_target,
            targets=list(getattr(live_target, "targets", None) or ()),
            target_groups=target_groups,
            reason=intent.reason or DONAL_NAME,
            target_snapshots=target_snapshots,
            copiable_characteristics=donal_chars,
        )
    else:
        # CR 707.10: original spell left the stack before resolution — copy from LKI snapshot.
        lki = True
        raw_chars = dict(
            snap.get("copiable_characteristics")
            or {"name": str(snap.get("label") or "Creature"), "type_line": "Creature"}
        )
        donal_chars = _donal_characteristics(raw_chars)
        orig_card = state.cards.get(str(snap.get("card_object_id") or ""))
        copy_object = sink._create_copy_object(
            controller=actor,
            source=orig_card,
            characteristics=donal_chars,
            object_kind="spell_copy",
            zone="stack",
        )
        ref = sink._next_ref("S")
        new_context = copy.deepcopy(dict(snap.get("context") or {}))
        new_context["copied_from_stack"] = source_stack_ref
        new_context["targets_revalidated"] = False
        new_context["permanent_spell_copy"] = True
        new_context["donal_spirit_1_1"] = True
        copied = StackItem(
            stack_id=sink._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell_copy",
            controller=actor,
            label=f"{snap.get('label') or 'Creature'} copy",
            card_object_id=copy_object.object_id,
            source_object_id=snap.get("source_object_id"),
            semantic_key=snap.get("semantic_key"),
            targets=[str(t) for t in (snap.get("targets") or ())],
            modes=copy.deepcopy(list(snap.get("modes") or ())),
            x_value=snap.get("x_value"),
            chosen_face=snap.get("chosen_face"),
            notes=snap.get("notes"),
            default_destination=snap.get("default_destination"),
            visibility=list(getattr(sink, "seats", state.players.keys())),
            referred_object_ids=copy.deepcopy(list(snap.get("referred_object_ids") or ())),
            context=new_context,
        )
        state.stack.append(copied)
        copy_events.dispatch_normalized_spell_copy_event(sink, copied, source_stack_ref)

    if player is not None:
        player.stats[stat_key] = turn_seq

    _emit_event(
        sink,
        DONAL_EVENT,
        f"{DONAL_NAME}: copied {source_stack_ref} as 1/1 Spirit {copied.ref}{' (LKI)' if lki else ''}.",
        {
            "controller": actor,
            "source_stack_ref": source_stack_ref,
            "copy_stack_ref": copied.ref,
            "power": 1,
            "toughness": 1,
            "added_subtype": "Spirit",
            "lki": lki,
            "turn_sequence": turn_seq,
        },
        changed_players=[actor],
        actor=actor,
    )
    return {
        "copied": True,
        "source_stack_ref": source_stack_ref,
        "copy_stack_ref": copied.ref,
        "power": 1,
        "toughness": 1,
        "added_subtype": "Spirit",
        "lki": lki,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_01_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_01_OPS:
        return None
    if raw_effect.get("p2_b4_01_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_01_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op == SMOKE_SPIRITS_AID_OP:
        x_val = getattr(item, "x_value", None)
        if x_val is None:
            x_val = bound.get("x_value", 0)
        bound["_x_value"] = max(0, int(x_val or 0))
        if "_target_refs" not in bound:
            raw_targets = list(getattr(item, "targets", None) or ())
            state = getattr(host, "state", None)
            t_refs: list[str] = []
            t_loids: list[str] = []
            for t in raw_targets:
                if not isinstance(t, str):
                    continue
                t_refs.append(t)
                card = _card_by_ref(state, t) if state is not None else None
                t_loids.append(str(getattr(card, "logical_object_id", "") or ""))
            bound["_target_refs"] = tuple(t_refs)
            bound["_target_logical_ids"] = tuple(t_loids)

    elif op == DONAL_OP:
        source_oid = str(getattr(item, "source_object_id", None) or bound.get("_source_object_id") or "")
        bound["_source_object_id"] = source_oid
        ctx = getattr(item, "context", None) or {}
        if "_source_stack_ref" not in bound:
            bound["_source_stack_ref"] = str(ctx.get("spell_stack_ref") or ctx.get("source_stack_ref") or "")
        if "_spell_snapshot" not in bound:
            snap = ctx.get("spell_snapshot")
            if isinstance(snap, Mapping):
                bound["_spell_snapshot"] = dict(snap)
            elif bound["_source_stack_ref"] and getattr(host, "state", None) is not None:
                target_item = next(
                    (s for s in reversed(host.state.stack) if s.ref == bound["_source_stack_ref"]),
                    None,
                )
                if target_item is not None:
                    bound["_spell_snapshot"] = _capture_spell_snapshot(host, target_item)

    return bound


__all__ = [
    "DONAL_CAPABILITY",
    "DONAL_EVENT",
    "DONAL_HANDLER_ID",
    "DONAL_NAME",
    "DONAL_OP",
    "DONAL_ORACLE_ID",
    "DONAL_STATS_PREFIX",
    "DONAL_TEMPLATE_ID",
    "DonalHeraldOfWingsCopyIntent",
    "P2_B4_01_INTENT_TYPES",
    "P2_B4_01_OPS",
    "P2_B4_01_ORACLE_IDS",
    "SMOKE_BLESSING_DEATH_EVENT",
    "SMOKE_BLESSING_DEATH_HANDLER_ID",
    "SMOKE_BLESSING_DEATH_OP",
    "SMOKE_BLESSING_EFFECT_PREFIX",
    "SMOKE_BLESSING_TOKEN_NAME",
    "SMOKE_SPIRITS_AID_CAPABILITY",
    "SMOKE_SPIRITS_AID_EVENT",
    "SMOKE_SPIRITS_AID_HANDLER_ID",
    "SMOKE_SPIRITS_AID_NAME",
    "SMOKE_SPIRITS_AID_OP",
    "SMOKE_SPIRITS_AID_ORACLE_ID",
    "SMOKE_SPIRITS_AID_TEMPLATE_ID",
    "SmokeBlessingDeathIntent",
    "SmokeSpiritsAidIntent",
    "bind_p2_b4_01_effect",
    "execute_p2_b4_01_intent",
    "is_eligible_donal_spell",
]
