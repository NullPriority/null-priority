"""Consolidated P2 Stage B runtime module: combat_triggers_10_runtime.

Bundles: p2_b4_01_runtime, p2_b6_06_runtime
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import effective_type_line, type_parts
from .context import (
    SemanticNodeError,
    shared_bind_actor_source,
    shared_require_version_flag,
    shared_resolve_state_cards,
    shared_resolve_state_player,
)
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
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_object_id_or_ref_8f7d3371 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_02 import shared_card_controller_62e1619e as _card_controller
from ..object_query import is_battlefield_creature


# === p2_b4_01_runtime ===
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
    return is_battlefield_creature(host, card, card_data_fn=_card_data)


def _card_by_ref(state: Any, ref: str) -> Any | None:
    if not ref:
        return None
    cards = getattr(state, "cards", None)
    if not cards:
        return None
    for card in cards.values():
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
    from ..entity_models import StackItem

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
    shared_require_version_flag(raw_effect, "p2_b4_01_version", op, prefix="Invalid", op_label="op ", repr_op=True)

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


# === p2_b6_06_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GOMA_FADA_VANGUARD_ORACLE_ID = "74027d31-6efb-471d-9499-cdb1cefc9eae"
GOMA_FADA_VANGUARD_NAME = "Goma Fada Vanguard"
GOMA_FADA_VANGUARD_CAPABILITY = (
    "trigger.attacks.target_opponent_creature_power_le_warriors_cant_block"
)
GOMA_FADA_VANGUARD_TEMPLATE_ID = "p2-b6-06-goma-fada-vanguard-v1"
GOMA_FADA_VANGUARD_OP = "p2_b6_06_goma_fada_vanguard"
GOMA_FADA_VANGUARD_HANDLER_ID = "choice.p2_b6_06.goma_fada_vanguard.v1"
GOMA_FADA_VANGUARD_EVENT = "p2.b6_06.goma_fada_vanguard.cant_block"
GOMA_FADA_VANGUARD_CANT_BLOCK_KEY = "p2_b6_06_cant_block_this_turn"

GRAVE_STRENGTH_ORACLE_ID = "feb2f08e-79c7-4d51-bf55-e649f5ff5e07"
GRAVE_STRENGTH_NAME = "Grave Strength"
GRAVE_STRENGTH_CAPABILITY = (
    "spell.target_creature_mill_three_then_plus_one_per_gy_creature"
)
GRAVE_STRENGTH_TEMPLATE_ID = "p2-b6-06-grave-strength-v1"
GRAVE_STRENGTH_OP = "p2_b6_06_grave_strength"
GRAVE_STRENGTH_HANDLER_ID = "choice.p2_b6_06.grave_strength.v1"
GRAVE_STRENGTH_EVENT = "p2.b6_06.grave_strength.resolved"
GRAVE_STRENGTH_MILL_COUNT = 3

P2_B6_06_ORACLE_IDS: dict[str, str] = {
    GOMA_FADA_VANGUARD_NAME: GOMA_FADA_VANGUARD_ORACLE_ID,
    GRAVE_STRENGTH_NAME: GRAVE_STRENGTH_ORACLE_ID,
}

P2_B6_06_OPS: frozenset[str] = frozenset(
    {
        GOMA_FADA_VANGUARD_OP,
        GRAVE_STRENGTH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------







def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is not None and not getattr(card, "type_line", None):
        face = getattr(card, "current_face", None)
        oid = getattr(card, "oracle_id", None)
        card_db = getattr(host_or_query, "card_db", None)
        if face is not None and oid and card_db is not None and callable(getattr(card_db, "by_oracle_id", None)):
            info = card_db.by_oracle_id(oid)
            for f in getattr(info, "faces", None) or ():
                if getattr(f, "name", None) == face:
                    return str(getattr(f, "type_line", "") or "")
    return effective_type_line(host_or_query, card)


def _card_types_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _supertypes = type_parts(tl)
    return frozenset(types), frozenset(subtypes)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes = _card_types_subtypes(host_or_query, card)
    return "creature" in types


def is_warrior_permanent(host_or_query: Any, card: Any) -> bool:
    _types, subtypes = _card_types_subtypes(host_or_query, card)
    return "warrior" in subtypes




def _card_power(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    def _parse_int(val: Any) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
            return int(s)
        return None
    if host_or_query is not None:
        oid = getattr(card, "object_id", None)
        if oid is not None and callable(fn := getattr(host_or_query, "_numeric_stat", None)):
            try:
                if (v := _parse_int(fn(oid, "power"))) is not None:
                    return v
            except Exception:
                pass
        if callable(fn := getattr(host_or_query, "_effective_card_data", None)):
            try:
                eff = fn(card)
                if isinstance(eff, Mapping) and (v := _parse_int(eff.get("power"))) is not None:
                    return v
            except Exception:
                pass
    base = _parse_int(getattr(card, "power", None))
    if base is None and (db := getattr(host_or_query, "card_db", None)) is not None:
        try:
            key = getattr(card, "oracle_id", None)
            row = db.by_oracle_id(key) if key else None
            base = _parse_int(getattr(row, "power", None)) if row is not None else None
        except Exception:
            pass
    total = 0 if base is None else base
    cmap = getattr(card, "counters", None)
    if isinstance(cmap, Mapping):
        total += (_parse_int(cmap.get("+1/+1")) or 0) - (_parse_int(cmap.get("-1/-1")) or 0)
    return total


def count_warriors_controlled(host_or_query: Any, controller: str) -> int:
    """Return the number of Warrior permanents on the battlefield controlled by ``controller``."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _card_controller(card) != controller:
            continue
        if is_warrior_permanent(host_or_query, card):
            count += 1
    return count


def legal_goma_fada_vanguard_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[tuple[str, ...], int]:
    """Return ``(legal_target_refs, warrior_count)`` for Goma Fada Vanguard."""
    warrior_count = count_warriors_controlled(host_or_query, controller)
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if getattr(card, "zone", None) != "battlefield":
            continue
        card_ctrl = _card_controller(card)
        if not card_ctrl or card_ctrl == controller:
            continue
        if not is_creature_card(host_or_query, card):
            continue
        if _card_power(host_or_query, card) <= warrior_count:
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs), warrior_count


def legal_grave_strength_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return all creature refs on the battlefield (legal targets for Grave Strength)."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not is_creature_card(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if ref:
            refs.append(str(ref))
    return tuple(refs)


def count_creature_cards_in_graveyard(host_or_query: Any, seat: str) -> int:
    """Count creature cards currently in ``seat``'s graveyard."""
    state, player = shared_resolve_state_player(host_or_query, seat, _resolve_state)
    if player is None:
        return 0
    gy_ids = list((getattr(player, "zones", None) or {}).get("graveyard") or ())
    cards = getattr(state, "cards", None) or {}
    count = 0
    for oid in gy_ids:
        card = cards.get(oid)
        if card is not None and is_creature_card(host_or_query, card):
            count += 1
    return count


def cant_block_refs_this_turn(
    host_or_query: Any,
    seat: str,
    turn_sequence: int | None = None,
) -> frozenset[str]:
    """Return card refs controlled by ``seat`` barred from blocking this turn by Goma Fada Vanguard."""
    state, player = shared_resolve_state_player(host_or_query, seat, _resolve_state)
    if player is None:
        return frozenset()
    turn_key = str(_current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence)
    stats = getattr(player, "stats", None) or {}
    by_turn = stats.get(GOMA_FADA_VANGUARD_CANT_BLOCK_KEY)
    if not isinstance(by_turn, Mapping):
        return frozenset()
    refs = by_turn.get(turn_key)
    if not isinstance(refs, (list, tuple, set, frozenset)):
        return frozenset()
    return frozenset(str(r) for r in refs if r)


def can_creature_block(
    host_or_query: Any,
    card_ref: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return False if ``card_ref`` is prevented from blocking this turn by Goma Fada Vanguard."""
    card = _card_by_object_id_or_ref(host_or_query, card_ref)
    if card is None:
        return True
    seat = _card_controller(card)
    if not seat:
        return True
    return str(getattr(card, "ref", "")) not in cant_block_refs_this_turn(
        host_or_query, seat, turn_sequence=turn_sequence
    )


def _record_cant_block(state: Any, seat: str, turn_sequence: int, card_ref: str) -> None:
    player = state.players[seat]
    by_turn = dict(player.stats.get(GOMA_FADA_VANGUARD_CANT_BLOCK_KEY) or {})
    turn_key = str(turn_sequence)
    existing = list(by_turn.get(turn_key) or ())
    if card_ref not in existing:
        existing.append(card_ref)
    by_turn[turn_key] = existing
    player.stats[GOMA_FADA_VANGUARD_CANT_BLOCK_KEY] = by_turn


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GomaFadaVanguardIntent:
    actor: str
    source_ref: str
    target_ref: str
    warrior_count: int
    turn_sequence: int
    stack_ref: str = ""
    instruction_pointer: int = 0
    reason: str = GOMA_FADA_VANGUARD_EVENT


@dataclass(frozen=True, slots=True)
class GraveStrengthIntent:
    actor: str
    source_ref: str
    target_ref: str
    mill_count: int = GRAVE_STRENGTH_MILL_COUNT
    stack_ref: str = ""
    instruction_pointer: int = 0
    reason: str = GRAVE_STRENGTH_EVENT


P2_B6_06_INTENT_TYPES = (
    GomaFadaVanguardIntent,
    GraveStrengthIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_06_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack-resolution metadata for ``p2_b6_06`` effects."""
    op = raw_effect.get("op")
    if op not in P2_B6_06_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b6_06_version", op)

    actor = str(getattr(item, "controller", None) or raw_effect.get("player") or "")
    source_oid = getattr(item, "source_object_id", None)
    source_card = _card_by_object_id_or_ref(host, str(source_oid)) if source_oid else None
    source_ref = str(getattr(source_card, "ref", None) or source_oid or "")

    bound = shared_bind_actor_source(raw_effect, actor, source_ref)
    bound["_stack_ref"] = str(getattr(item, "ref", "") or "")
    bound["_turn_sequence"] = _current_turn_sequence(host)

    targets = getattr(item, "targets", None) or ()
    if targets and not bound.get("target_ref") and not bound.get("_target_ref"):
        first = targets[0]
        target_val = first.get("ref") if isinstance(first, Mapping) else str(first)
        if target_val:
            bound["_target_ref"] = str(target_val)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_goma_fada_vanguard(
    sink: Any,
    intent: GomaFadaVanguardIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    if not intent.target_ref:
        return intent.actor, {
            "applied": False,
            "reason": "no_legal_target",
            "target_ref": "",
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        return intent.actor, {
            "applied": False,
            "reason": "target_not_on_battlefield",
            "target_ref": intent.target_ref,
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    target_ctrl = _card_controller(target)
    if not target_ctrl or target_ctrl == intent.actor:
        return intent.actor, {
            "applied": False,
            "reason": "target_not_opponent_creature",
            "target_ref": str(target.ref),
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    if not is_creature_card(sink, target):
        return intent.actor, {
            "applied": False,
            "reason": "target_not_creature",
            "target_ref": str(target.ref),
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    # CR 608.2b: re-check legality against current Warrior count and power on resolution
    current_warriors = count_warriors_controlled(sink, intent.actor)
    target_power = _card_power(sink, target)
    if target_power > current_warriors:
        return intent.actor, {
            "applied": False,
            "reason": "target_power_exceeds_warriors",
            "target_ref": str(target.ref),
            "target_power": target_power,
            "warrior_count": current_warriors,
            "turn_sequence": turn_seq,
        }

    target_ref = str(target.ref)
    _record_cant_block(state, target_ctrl, turn_seq, target_ref)
    payload = {
        "applied": True,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_controller": target_ctrl,
        "target_power": target_power,
        "warrior_count": current_warriors,
        "turn_sequence": turn_seq,
    }
    sink._log(
        intent.actor,
        GOMA_FADA_VANGUARD_EVENT,
        f"{GOMA_FADA_VANGUARD_NAME} prevents {target_ref} from blocking this turn.",
        payload,
    )
    return intent.actor, payload


def _mill_top_cards_fallback(sink: Any, seat: str, count: int) -> list[str]:
    """Move up to ``count`` cards from the top of ``seat``'s library to graveyard."""
    state = sink.state
    player = state.players[seat]
    lib = player.zones["library"]
    moved: list[str] = []

    for _ in range(max(0, count)):
        if not lib:
            break
        # Library top in Null Priority is index -1 (matches quorune.milling._mandatory_top)
        oid = lib[-1]
        card = state.cards.get(oid)
        if card is None:
            break
        sink.move_card(oid, "graveyard", controller=seat)
        moved.append(str(card.ref))
    return moved


def _execute_grave_strength(
    sink: Any,
    intent: GraveStrengthIntent,
) -> tuple[str, dict[str, Any]]:
    # CR 608.2b: if the sole target is missing or no longer a creature on the battlefield, fizzle
    if not intent.target_ref:
        return intent.actor, {
            "applied": False,
            "reason": "no_legal_target",
            "target_ref": "",
            "milled_refs": [],
            "creature_cards_in_graveyard": 0,
            "counters_added": 0,
        }

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        return intent.actor, {
            "applied": False,
            "reason": "target_not_on_battlefield",
            "target_ref": intent.target_ref,
            "milled_refs": [],
            "creature_cards_in_graveyard": 0,
            "counters_added": 0,
        }

    if not is_creature_card(sink, target):
        return intent.actor, {
            "applied": False,
            "reason": "target_not_creature",
            "target_ref": str(target.ref),
            "milled_refs": [],
            "creature_cards_in_graveyard": 0,
            "counters_added": 0,
        }

    # Step 1: Mill three cards
    milled_refs: list[str]
    try:
        from ..milling import MillRequest, mill_cards

        mill_result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=intent.actor,
                count=max(0, int(intent.mill_count)),
                reason=GRAVE_STRENGTH_EVENT,
            ),
        )
        milled_refs = [str(r) for r in mill_result.refs]
    except (AttributeError, TypeError):
        milled_refs = _mill_top_cards_fallback(
            sink, intent.actor, max(0, int(intent.mill_count))
        )

    # Step 2: Count creature cards in controller's graveyard AFTER milling
    creature_count = count_creature_cards_in_graveyard(sink, intent.actor)

    # Step 3: Put a +1/+1 counter on that creature for each creature card in graveyard
    target_ref = str(target.ref)
    if creature_count > 0:
        counters = dict(getattr(target, "counters", None) or {})
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + creature_count
        target.counters = counters

    payload = {
        "applied": True,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "milled_refs": milled_refs,
        "creature_cards_in_graveyard": creature_count,
        "counters_added": creature_count,
    }
    sink._log(
        intent.actor,
        GRAVE_STRENGTH_EVENT,
        f"{GRAVE_STRENGTH_NAME} milled {len(milled_refs)} card(s) and put {creature_count} +1/+1 counter(s) on {target_ref}.",
        payload,
    )
    return intent.actor, payload


def execute_p2_b6_06_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GomaFadaVanguardIntent):
        return _execute_goma_fada_vanguard(sink, intent)
    if isinstance(intent, GraveStrengthIntent):
        return _execute_grave_strength(sink, intent)
    raise TypeError(f"Unsupported p2_b6_06 intent type: {type(intent).__name__}")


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
