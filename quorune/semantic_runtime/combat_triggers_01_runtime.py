"""Consolidated P2 Stage B runtime module: combat_triggers_01_runtime.

Bundles: p2_b1_w06_runtime, p2_b3_46_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import copy

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_b1_w06 import (
    BRIMAZ_BLOCK_HANDLER_ID,
    BRIMAZ_BLOCK_OP,
    BRIMAZ_RUNTIME_DEPS,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_by_ref_b9c5f501 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


# === p2_b1_w06_runtime ===
_BRIMAZ_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Cat Soldier",
    "colors": ("W",),
    "power": "1",
    "toughness": "1",
    "keywords": ("Vigilance",),
})


@dataclass(frozen=True, slots=True)
class BrimazBlockTokenIntent:
    actor: str
    stack_ref: str
    blocked_attacker_ref: str | None
    quantity: int
    name: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Brimaz block token intent requires nonempty identities")
        if self.blocked_attacker_ref is not None and (
            type(self.blocked_attacker_ref) is not str or not self.blocked_attacker_ref
        ):
            raise SemanticNodeError("Brimaz blocked_attacker_ref must be a nonempty string or None")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Brimaz token quantity must be a positive integer")


@dataclass(frozen=True, slots=True)
class BrimazBlockTokenHandler:
    operation: str = BRIMAZ_BLOCK_OP
    handler_id: str = BRIMAZ_BLOCK_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "509.1b", "509.4", "603.2")
    capability_dependencies: tuple[str, ...] = BRIMAZ_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Brimaz block token requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Brimaz block token quantity must be a positive integer")
        name = str(effect.get("name") or "Cat Soldier Token")
        blocked_ref = effect.get("_blocked_attacker_ref")
        if blocked_ref is not None and (not isinstance(blocked_ref, str) or not blocked_ref.strip()):
            raise SemanticNodeError("Brimaz blocked attacker reference is malformed")
        chars = effect.get("characteristics")
        frozen_chars = FrozenMap(thaw_value(chars)) if isinstance(chars, Mapping) else _BRIMAZ_TOKEN_CHARACTERISTICS
        intent = BrimazBlockTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            blocked_attacker_ref=blocked_ref.strip() if isinstance(blocked_ref, str) else None,
            quantity=quantity,
            name=name,
            characteristics=frozen_chars,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_brimaz_block_token_intent(sink: Any, intent: BrimazBlockTokenIntent) -> tuple[str, ...]:
    """Create Brimaz's Cat Soldier token(s) and enter blocking the specified attacker."""
    from ..block_transition_engine_adapter import commit_engine_put_blocking
    from ..combat_relationship_state import BlockDeclarationAssignment, current_attacker
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Brimaz block token requires its current resolving stack trigger")

    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        reason=intent.reason,
    )
    if not created_refs or not intent.blocked_attacker_ref:
        return tuple(created_refs)

    attacker = next(
        (card for card in sink.state.cards.values() if card.ref == intent.blocked_attacker_ref),
        None,
    )
    if attacker is None or not current_attacker(sink.state.combat, attacker):
        return tuple(created_refs)

    assignments = []
    for ref in created_refs:
        tok = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if tok is not None and tok.zone == "battlefield" and not tok.phased_out and tok.controller == intent.actor:
            assignments.append(
                BlockDeclarationAssignment(
                    blocker_object_id=tok.object_id,
                    attacker_object_id=attacker.object_id,
                )
            )
    if assignments:
        commit_engine_put_blocking(
            sink,
            controller=intent.actor,
            assignments=tuple(assignments),
        )
    return tuple(created_refs)


@dataclass(frozen=True, slots=True)
class MirkoEndStepReanimateIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("Mirko reanimate intent requires nonempty identities")


def execute_mirko_reanimate_intent(sink: Any, intent: MirkoEndStepReanimateIntent) -> str | None:
    """Move the chosen graveyard creature to the battlefield with a finality counter (CR 122.1h)."""
    from ..entry_counter_model import EffectEntryCounter
    from ..semantic_runtime.intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.owner != intent.actor or card.logical_object_id != intent.expected_logical_object_id:
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


P2_B1_W06_INTENT_TYPES = (BrimazBlockTokenIntent, MirkoEndStepReanimateIntent)


def execute_p2_b1_w06_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BrimazBlockTokenIntent):
        return intent.actor, execute_brimaz_block_token_intent(sink, intent)
    if isinstance(intent, MirkoEndStepReanimateIntent):
        return intent.actor, execute_mirko_reanimate_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_w06 intent {type(intent).__name__}")


# === p2_b3_46_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FAMILYS_FAVOR_ORACLE_ID = "7f5bebfd-faf3-485f-b906-aa96d621d499"
FAMILYS_FAVOR_NAME = "Family's Favor"
FAMILYS_FAVOR_CAPABILITY = "trigger.familys_favor.attack_shield_and_draw_grant"
FAMILYS_FAVOR_TEMPLATE_ID = "p2-b3-46-familys-favor-attack-v1"
FAMILYS_FAVOR_ATTACK_OP = "p2_b3_46_familys_favor_attack"
FAMILYS_FAVOR_COMBAT_DAMAGE_OP = "p2_b3_46_familys_favor_combat_damage"
FAMILYS_FAVOR_ATTACK_HANDLER_ID = "choice.p2_b3_46.familys_favor_attack.v1"
FAMILYS_FAVOR_GRANTED_KEY = "p2_b3_46_familys_favor_granted"
FAMILYS_FAVOR_STATE_KEY = "p2_b3_46.familys_favor.granted_trigger"
FAMILYS_FAVOR_SHIELD_EVENT = "p2.b3_46.familys_favor.shield_and_grant"
FAMILYS_FAVOR_DRAW_EVENT = "p2.b3_46.familys_favor.combat_damage_draw"
SHIELD_COUNTER_NAME = "shield"

IDENTITY_THIEF_ORACLE_ID = "a200daec-983c-4ea6-ae98-1c963b50fbb1"
IDENTITY_THIEF_NAME = "Identity Thief"
IDENTITY_THIEF_CAPABILITY = "trigger.identity_thief.attack_exile_copy_delayed_return"
IDENTITY_THIEF_TEMPLATE_ID = "p2-b3-46-identity-thief-attack-v1"
IDENTITY_THIEF_ATTACK_OP = "p2_b3_46_identity_thief_attack"
IDENTITY_THIEF_RETURN_OP = "p2_b3_46_identity_thief_return"
IDENTITY_THIEF_ATTACK_HANDLER_ID = "choice.p2_b3_46.identity_thief_attack.v1"
IDENTITY_THIEF_COPY_KEY = "p2_b3_46_identity_thief_copy"
IDENTITY_THIEF_DELAYED_RETURN_KIND = "p2_b3_46.identity_thief.delayed_return"
IDENTITY_THIEF_EXILE_EVENT = "p2.b3_46.identity_thief.exiled_and_copied"
IDENTITY_THIEF_RETURN_EVENT = "p2.b3_46.identity_thief.returned_from_exile"

P2_B3_46_ORACLE_IDS: dict[str, str] = {
    FAMILYS_FAVOR_NAME: FAMILYS_FAVOR_ORACLE_ID,
    IDENTITY_THIEF_NAME: IDENTITY_THIEF_ORACLE_ID,
}

P2_B3_46_OPS: frozenset[str] = frozenset(
    {
        FAMILYS_FAVOR_ATTACK_OP,
        FAMILYS_FAVOR_COMBAT_DAMAGE_OP,
        IDENTITY_THIEF_ATTACK_OP,
        IDENTITY_THIEF_RETURN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _card_logical_id(card: Any) -> str:
    return str(getattr(card, "logical_object_id", "") or getattr(card, "object_id", "") or "")


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        overrides = ann.get("copy_overrides")
        if isinstance(overrides, Mapping):
            tl = overrides.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    db = getattr(host, "card_db", None) or getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        for method_name in ("lookup_by_oracle_id", "by_oracle_id"):
            fn = getattr(db, method_name, None)
            if callable(fn):
                try:
                    rec = fn(card.oracle_id)
                    if rec is not None and getattr(rec, "type_line", None):
                        return str(rec.type_line)
                except Exception:
                    pass
    printed_name = getattr(card, "printed_name", None)
    if db is not None and printed_name and callable(getattr(db, "lookup", None)):
        try:
            rec = db.lookup(str(printed_name))
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _card_keywords(host: Any, card: Any) -> set[str]:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                kws = data.get("keywords")
                if kws is not None:
                    return {str(k).casefold() for k in kws}
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        overrides = ann.get("copy_overrides")
        if isinstance(overrides, Mapping) and "keywords" in overrides:
            return {str(k).casefold() for k in (overrides.get("keywords") or ())}
    return set()


def _card_is_creature(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in {t.casefold() for t in types}


def _card_is_targetable_by(host: Any, card: Any, actor: str) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    kws = _card_keywords(host, card)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and getattr(card, "controller", None) != actor:
        return False
    return True


def _attacking_object_ids(state: Any) -> set[str]:
    """Return object_ids of creatures currently declared as attackers."""
    ids: set[str] = set()
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            ids.update(str(k) for k in attackers.keys())
        elif attackers is not None:
            for entry in attackers:
                if isinstance(entry, str):
                    ids.add(entry)
                elif hasattr(entry, "object_id"):
                    ids.add(str(entry.object_id))
    for oid, card in state.cards.items():
        if getattr(card, "zone", None) == "battlefield" and getattr(card, "attacking", False):
            ids.add(str(oid))
    return ids


def legal_familys_favor_targets(host: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of legal attacking creatures targetable by ``actor``."""
    attacking_ids = _attacking_object_ids(host.state)
    refs: list[str] = []
    for oid, card in host.state.cards.items():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(oid) not in attacking_ids:
            continue
        if not _card_is_creature(host, card):
            continue
        if not _card_is_targetable_by(host, card, actor):
            continue
        refs.append(str(card.ref))
    return tuple(sorted(refs))


def legal_identity_thief_targets(
    host: Any,
    actor: str,
    source_object_id: str,
) -> tuple[str, ...]:
    """Return sorted refs of other nontoken creatures targetable by ``actor``."""
    refs: list[str] = []
    for oid, card in host.state.cards.items():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(oid) == str(source_object_id):
            continue
        if bool(getattr(card, "is_token", False)):
            continue
        if not _card_is_creature(host, card):
            continue
        if not _card_is_targetable_by(host, card, actor):
            continue
        refs.append(str(card.ref))
    return tuple(sorted(refs))


def _snapshot_copiable_values(host: Any, card: Any) -> dict[str, Any]:
    if hasattr(host, "_copyable_characteristics"):
        try:
            return copy.deepcopy(dict(host._copyable_characteristics(card)))
        except Exception:
            pass
    eff_fn = getattr(host, "_effective_card_data", None)
    eff = dict(eff_fn(card)) if callable(eff_fn) else {}
    if not eff:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and isinstance(ann.get("copy_overrides"), Mapping):
            eff = dict(ann["copy_overrides"])
    name = eff.get("name") or getattr(card, "printed_name", "") or ""
    type_line = eff.get("type_line") or _card_type_line(host, card)
    types, subtypes, supertypes = type_parts(str(type_line or ""))
    power = eff.get("power")
    toughness = eff.get("toughness")
    if power is None or toughness is None:
        db = getattr(host, "card_db", None) or getattr(host, "db", None)
        rec = None
        if db is not None and getattr(card, "oracle_id", None):
            for method_name in ("lookup_by_oracle_id", "by_oracle_id"):
                fn = getattr(db, method_name, None)
                if callable(fn):
                    try:
                        rec = fn(card.oracle_id)
                        if rec is not None:
                            break
                    except Exception:
                        pass
        if rec is not None:
            if power is None:
                power = getattr(rec, "power", None)
            if toughness is None:
                toughness = getattr(rec, "toughness", None)
            if not eff.get("mana_cost"):
                eff["mana_cost"] = getattr(rec, "mana_cost", "") or ""
            if eff.get("mana_value") is None:
                eff["mana_value"] = getattr(rec, "mana_value", 0) or 0
            if not eff.get("colors"):
                eff["colors"] = list(getattr(rec, "colors", ()) or ())
            if not eff.get("keywords"):
                eff["keywords"] = list(getattr(rec, "keywords", ()) or ())
            if not eff.get("oracle_text"):
                eff["oracle_text"] = getattr(rec, "oracle_text", "") or ""
    return {
        "name": str(name),
        "mana_cost": str(eff.get("mana_cost") or ""),
        "mana_value": eff.get("mana_value", 0) or 0,
        "type_line": str(type_line or ""),
        "types": list(eff.get("types") or types),
        "subtypes": list(eff.get("subtypes") or subtypes),
        "supertypes": list(eff.get("supertypes") or supertypes),
        "colors": list(eff.get("colors") or ()),
        "power": str(power) if power is not None else None,
        "toughness": str(toughness) if toughness is not None else None,
        "keywords": list(eff.get("keywords") or ()),
        "oracle_text": str(eff.get("oracle_text") or ""),
    }


def _invalidate_host_cache(host: Any) -> None:
    inv = getattr(host, "_invalidate_characteristic_cache", None)
    if callable(inv):
        inv()
        return
    inv2 = getattr(host, "invalidate_characteristic_cache", None)
    if callable(inv2):
        inv2()




def _place_shield_counter(
    sink: Any,
    *,
    actor: str,
    target: Any,
    reason: str,
    source_ref: str,
) -> int:
    from ..counter_placement import place_counters_on_refs

    place_counters_on_refs(
        sink, actor=actor, object_refs=(target.ref,), counter_name=SHIELD_COUNTER_NAME,
        amount=1, reason=reason, source_ref=source_ref,
    )
    return target.counters.get(SHIELD_COUNTER_NAME, 0)


def _remove_shield_counter(sink: Any, *, actor: str, card: Any, reason: str) -> bool:
    from ..counter_removal import CounterRemoval, commit_counter_removal_effect, plan_counter_removal_effect

    if not card.counters.get(SHIELD_COUNTER_NAME):
        return False
    result = commit_counter_removal_effect(sink, plan_counter_removal_effect(sink, CounterRemoval(
        card.object_id, SHIELD_COUNTER_NAME, 1, expected_zone="battlefield",
        expected_logical_object_id=card.logical_object_id,
    )))
    return result.before > result.after


def collect_favor_damage_triggers(host, events, trigger_batch):
    """Queue one shield removal trigger per current granted ability."""
    from ..entity_models import StackItem

    for event in events:
        if not event.combat or event.target_kind != "player" or event.dealt_amount <= 0:
            continue
        source = host.state.cards.get(event.source_object_id)
        if source is None or source.zone != "battlefield" or source.logical_object_id != event.source_logical_object_id:
            continue
        for grant in source.annotations.get(FAMILYS_FAVOR_GRANTED_KEY, ()):
            if (grant.get("turn_sequence") != host.state.turn_sequence
                    or grant.get("target_logical_object_id") != source.logical_object_id
                    or grant.get("kind") != FAMILYS_FAVOR_STATE_KEY):
                continue
            ref = host._next_ref("S")
            trigger_batch.append(StackItem(
                stack_id=host._stable_runtime_id("stack", ref), ref=ref,
                kind="triggered_ability", controller=event.source_controller,
                source_object_id=source.object_id, visibility=list(host.seats),
                label="Remove a shield counter. If you do, draw a card.",
                context={"event": "damage.dealt.self", "source_ref": source.ref,
                         "source_logical_object_id": source.logical_object_id,
                         "damaged_player": event.target, "grant_turn": grant["turn_sequence"],
                         "dynamic_effects": [{"op": FAMILYS_FAVOR_ATTACK_OP, "p2_b3_46_version": 1,
                                              "stage": "combat_damage"}]},
            ))


def _exile_card(sink: Any, card: Any, *, actor: str, reason: str) -> bool:
    """Move ``card`` to exile with ``exiling_controller=actor`` and confirm destination."""
    moved = False
    zto_cls = None
    try:
        from ..zone_transitions import ZoneTransitionOwner

        zto_cls = ZoneTransitionOwner
    except Exception:
        zto_cls = None
    if zto_cls is not None and hasattr(sink, "state"):
        try:
            owner = zto_cls(sink)
            owner.move_card(
                card.object_id,
                "exile",
                controller=card.owner,
                exiling_controller=actor,
                reason=reason,
            )
            moved = True
        except Exception:
            moved = False
    if not moved and callable(getattr(sink, "move_card", None)):
        try:
            sink.move_card(
                card.object_id,
                "exile",
                controller=card.owner,
                reason=reason,
            )
            moved = True
        except TypeError:
            sink.move_card(card.object_id, "exile", controller=card.owner)
            moved = True
        except Exception:
            moved = False
    if not moved:
        # Minimal fallback for direct unit harness states without move_card.
        src_zone = card.zone
        old_ctrl_player = sink.state.players.get(card.controller)
        if old_ctrl_player is not None and src_zone in old_ctrl_player.zones:
            if card.object_id in old_ctrl_player.zones[src_zone]:
                old_ctrl_player.zones[src_zone].remove(card.object_id)
        owner_player = sink.state.players.get(card.owner)
        if owner_player is not None:
            exile_zone = owner_player.zones.setdefault("exile", [])
            if card.object_id not in exile_zone:
                exile_zone.append(card.object_id)
        card.zone = "exile"
        card.controller = card.owner
        card.tapped = False
        card.attacking = False
        _invalidate_host_cache(sink)
    return getattr(card, "zone", None) == "exile"


def _return_exiled_to_battlefield(sink: Any, card: Any, *, owner: str, reason: str) -> bool:
    moved = False
    if callable(getattr(sink, "move_card", None)):
        try:
            sink.move_card(
                card.object_id,
                "battlefield",
                controller=owner,
                reason=reason,
            )
            moved = True
        except TypeError:
            sink.move_card(card.object_id, "battlefield", controller=owner)
            moved = True
        except Exception:
            moved = False
    if not moved:
        old_owner_player = sink.state.players.get(card.owner)
        if old_owner_player is not None and "exile" in old_owner_player.zones:
            if card.object_id in old_owner_player.zones["exile"]:
                old_owner_player.zones["exile"].remove(card.object_id)
        dest_player = sink.state.players.get(owner)
        if dest_player is not None:
            bf = dest_player.zones.setdefault("battlefield", [])
            if card.object_id not in bf:
                bf.append(card.object_id)
        card.zone = "battlefield"
        card.controller = owner
        card.tapped = False
        card.attacking = False
        card.summoning_sick = True
        if hasattr(sink, "_next_zone_timestamp"):
            card.zone_timestamp = sink._next_zone_timestamp()
        else:
            card.zone_timestamp = int(getattr(card, "zone_timestamp", 0) or 0) + 1
        _invalidate_host_cache(sink)
    return getattr(card, "zone", None) == "battlefield" and getattr(card, "controller", None) == owner


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FamilysFavorAttackIntent:
    actor: str
    target_ref: str
    source_ref: str = ""
    source_object_id: str = ""
    reason: str = FAMILYS_FAVOR_ATTACK_OP


@dataclass(frozen=True, slots=True)
class FamilysFavorCombatDamageIntent:
    actor: str
    creature_ref: str
    damaged_player: str = ""
    grant_turn_sequence: int = 0
    reason: str = FAMILYS_FAVOR_COMBAT_DAMAGE_OP


@dataclass(frozen=True, slots=True)
class IdentityThiefAttackIntent:
    actor: str
    source_object_id: str
    source_logical_object_id: str = ""
    source_ref: str = ""
    target_ref: str = ""
    may_exile: bool = True
    reason: str = IDENTITY_THIEF_ATTACK_OP


@dataclass(frozen=True, slots=True)
class IdentityThiefReturnIntent:
    actor: str
    exiled_object_id: str
    exiled_logical_object_id: str = ""
    owner: str = ""
    source_object_id: str = ""
    reason: str = IDENTITY_THIEF_RETURN_OP


P2_B3_46_INTENT_TYPES: tuple[type, ...] = (
    FamilysFavorAttackIntent,
    FamilysFavorCombatDamageIntent,
    IdentityThiefAttackIntent,
    IdentityThiefReturnIntent,
)


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_familys_favor_attack(
    sink: Any,
    intent: FamilysFavorAttackIntent,
) -> tuple[str, dict[str, Any]]:
    if not intent.target_ref:
        return intent.actor, {"target_ref": None, "shield_after": 0, "granted": False}

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
        return intent.actor, {"target_ref": None, "shield_after": 0, "granted": False}

    attacking_ids = _attacking_object_ids(sink.state)
    if str(target.object_id) not in attacking_ids:
        return intent.actor, {"target_ref": None, "shield_after": 0, "granted": False}
    if not _card_is_creature(sink, target) or not _card_is_targetable_by(sink, target, intent.actor):
        return intent.actor, {"target_ref": None, "shield_after": 0, "granted": False}

    shield_after = _place_shield_counter(
        sink,
        actor=intent.actor,
        target=target,
        reason=intent.reason,
        source_ref=intent.source_ref or intent.source_object_id,
    )

    turn_seq = int(getattr(sink.state, "turn_sequence", 0) or 0)
    grant_record = {
        "kind": FAMILYS_FAVOR_STATE_KEY,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_object_id": str(target.object_id),
        "target_logical_object_id": _card_logical_id(target),
        "target_ref": str(target.ref),
        "controller": str(target.controller),
        "turn_sequence": turn_seq,
    }
    ann = dict(target.annotations or {})
    grants = list(ann.get(FAMILYS_FAVOR_GRANTED_KEY) or [])
    grants.append(grant_record)
    ann[FAMILYS_FAVOR_GRANTED_KEY] = grants
    target.annotations = ann

    if not isinstance(getattr(sink.state, "annotations", None), list):
        sink.state.annotations = list(getattr(sink.state, "annotations", None) or [])
    sink.state.annotations.append(dict(grant_record))

    _log_event(
        sink,
        intent.actor,
        FAMILYS_FAVOR_SHIELD_EVENT,
        f"{FAMILYS_FAVOR_NAME} put a shield counter on {target.ref} and granted the combat-damage draw trigger until end of turn.",
        {
            "source_ref": intent.source_ref,
            "target_ref": str(target.ref),
            "shield_after": shield_after,
            "turn_sequence": turn_seq,
        },
    )
    return intent.actor, {
        "target_ref": str(target.ref),
        "shield_after": shield_after,
        "granted": True,
        "turn_sequence": turn_seq,
    }


def _execute_familys_favor_combat_damage(
    sink: Any,
    intent: FamilysFavorCombatDamageIntent,
) -> tuple[str, dict[str, Any]]:
    card = _card_by_ref(sink, intent.creature_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return intent.actor, {"removed": False, "drew": False, "drawn_ref": None}

    current_turn = int(getattr(sink.state, "turn_sequence", 0) or 0)
    if intent.grant_turn_sequence and intent.grant_turn_sequence != current_turn:
        return intent.actor, {"removed": False, "drew": False, "drawn_ref": None}

    removed = _remove_shield_counter(
        sink,
        actor=intent.actor,
        card=card,
        reason=intent.reason,
    )
    if not removed:
        return intent.actor, {"removed": False, "drew": False, "drawn_ref": None}

    drawn = sink.draw(intent.actor, 1, reason=intent.reason, private=True)
    drawn_ref = drawn[0] if drawn else None
    _log_event(
        sink,
        intent.actor,
        FAMILYS_FAVOR_DRAW_EVENT,
        f"{card.ref} removed a shield counter after dealing combat damage to draw a card.",
        {
            "creature_ref": str(card.ref),
            "damaged_player": intent.damaged_player,
            "removed": True,
            "drew": drawn_ref is not None,
        },
    )
    return intent.actor, {
        "removed": True,
        "drew": drawn_ref is not None,
        "drawn_ref": drawn_ref,
    }


def resolve_familys_favor_combat_damage(
    sink: Any,
    creature_ref: str,
    *,
    damaged_player: str = "",
) -> list[dict[str, Any]]:
    """Resolve all active Family's Favor granted triggers on ``creature_ref``."""
    card = _card_by_ref(sink, creature_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return []
    current_turn = int(getattr(sink.state, "turn_sequence", 0) or 0)
    ann = dict(card.annotations or {})
    grants = list(ann.get(FAMILYS_FAVOR_GRANTED_KEY) or [])
    results: list[dict[str, Any]] = []
    for grant in grants:
        if not isinstance(grant, Mapping):
            continue
        if int(grant.get("turn_sequence", -1)) != current_turn:
            continue
        _, res = _execute_familys_favor_combat_damage(
            sink,
            FamilysFavorCombatDamageIntent(
                actor=str(card.controller),
                creature_ref=str(card.ref),
                damaged_player=damaged_player,
                grant_turn_sequence=current_turn,
            ),
        )
        results.append(res)
    return results


def _execute_identity_thief_attack(
    sink: Any,
    intent: IdentityThiefAttackIntent,
) -> tuple[str, dict[str, Any]]:
    if not intent.may_exile or not intent.target_ref:
        return intent.actor, {
            "exiled": False,
            "became_copy": False,
            "target_ref": None,
            "delayed_return_registered": False,
        }

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        return intent.actor, {
            "exiled": False,
            "became_copy": False,
            "target_ref": None,
            "delayed_return_registered": False,
        }
    if str(target.object_id) == str(intent.source_object_id):
        return intent.actor, {
            "exiled": False,
            "became_copy": False,
            "target_ref": None,
            "delayed_return_registered": False,
        }
    if bool(getattr(target, "is_token", False)):
        return intent.actor, {
            "exiled": False,
            "became_copy": False,
            "target_ref": None,
            "delayed_return_registered": False,
        }
    if not _card_is_creature(sink, target) or not _card_is_targetable_by(sink, target, intent.actor):
        return intent.actor, {
            "exiled": False,
            "became_copy": False,
            "target_ref": None,
            "delayed_return_registered": False,
        }

    # Snapshot copiable values BEFORE exiling the target (CR 707.2 / CR 608.2h).
    overrides = _snapshot_copiable_values(sink, target)
    exiled_oid = str(target.object_id)
    exiled_ref = str(target.ref)
    exiled_owner = str(target.owner)
    turn_seq = int(getattr(sink.state, "turn_sequence", 0) or 0)

    exiled = _exile_card(sink, target, actor=intent.actor, reason=intent.reason)
    if not exiled:
        return intent.actor, {
            "exiled": False,
            "became_copy": False,
            "target_ref": exiled_ref,
            "delayed_return_registered": False,
        }
    # Capture logical_object_id AFTER the move to exile (CR 400.7 creates a new object in exile).
    exiled_card = sink.state.cards.get(exiled_oid, target)
    exiled_lid = _card_logical_id(exiled_card)

    # If Identity Thief is still on the battlefield, become a copy until end of turn.
    became_copy = False
    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        src_card is not None
        and getattr(src_card, "zone", None) == "battlefield"
        and not getattr(src_card, "phased_out", False)
        and (
            not intent.source_logical_object_id
            or _card_logical_id(src_card) == intent.source_logical_object_id
        )
    ):
        src_ann = dict(src_card.annotations or {})
        existing_link = src_ann.get(IDENTITY_THIEF_COPY_KEY)
        if isinstance(existing_link, Mapping):
            prev_copy_overrides = existing_link.get("prev_copy_overrides")
        else:
            prev_copy_overrides = (
                copy.deepcopy(src_ann.get("copy_overrides"))
                if "copy_overrides" in src_ann
                else None
            )
        src_ann[IDENTITY_THIEF_COPY_KEY] = {
            "source_object_id": str(src_card.object_id),
            "source_logical_object_id": _card_logical_id(src_card),
            "copied_object_id": exiled_oid,
            "copied_ref": exiled_ref,
            "turn_sequence": turn_seq,
            "prev_copy_overrides": prev_copy_overrides,
        }
        src_ann["copy_overrides"] = overrides
        src_card.annotations = src_ann
        _invalidate_host_cache(sink)
        became_copy = True

    # Register delayed trigger to return the exiled card at the beginning of the next end step.
    if not isinstance(getattr(sink.state, "annotations", None), list):
        sink.state.annotations = list(getattr(sink.state, "annotations", None) or [])
    sink.state.annotations.append(
        {
            "kind": IDENTITY_THIEF_DELAYED_RETURN_KIND,
            "exiled_object_id": exiled_oid,
            "exiled_logical_object_id": exiled_lid,
            "exiled_ref": exiled_ref,
            "owner": exiled_owner,
            "actor": intent.actor,
            "source_object_id": intent.source_object_id,
            "created_turn_sequence": turn_seq,
        }
    )

    _log_event(
        sink,
        intent.actor,
        IDENTITY_THIEF_EXILE_EVENT,
        f"{IDENTITY_THIEF_NAME} exiled {exiled_ref} and became a copy until end of turn.",
        {
            "source_ref": intent.source_ref,
            "exiled_ref": exiled_ref,
            "owner": exiled_owner,
            "became_copy": became_copy,
            "turn_sequence": turn_seq,
        },
    )
    return intent.actor, {
        "exiled": True,
        "became_copy": became_copy,
        "target_ref": exiled_ref,
        "copied_name": overrides.get("name"),
        "delayed_return_registered": True,
    }


def _execute_identity_thief_return(
    sink: Any,
    intent: IdentityThiefReturnIntent,
) -> tuple[str, dict[str, Any]]:
    card = sink.state.cards.get(intent.exiled_object_id)
    if card is None or getattr(card, "zone", None) != "exile":
        return intent.actor, {"returned": False, "exiled_ref": None}
    if intent.exiled_logical_object_id and _card_logical_id(card) != intent.exiled_logical_object_id:
        return intent.actor, {"returned": False, "exiled_ref": None}

    owner = intent.owner or str(card.owner)
    returned = _return_exiled_to_battlefield(
        sink,
        card,
        owner=owner,
        reason=intent.reason,
    )
    if returned:
        _log_event(
            sink,
            owner,
            IDENTITY_THIEF_RETURN_EVENT,
            f"{card.ref} returned from exile to the battlefield under {owner}'s control.",
            {
                "exiled_ref": str(card.ref),
                "owner": owner,
                "source_object_id": intent.source_object_id,
            },
        )
    return intent.actor, {
        "returned": returned,
        "exiled_ref": str(card.ref),
        "owner": owner,
    }


def trigger_identity_thief_end_step_returns(sink: Any) -> list[dict[str, Any]]:
    """Fire all pending Identity Thief delayed returns at the beginning of the next end step.

    Per the official 2016-07-13 ruling, Identity Thief remains a copy of the
    exiled creature during the end step when the exiled card returns; the copy
    effect ends later during cleanup via ``cleanup_p2_b3_46_end_of_turn``.
    """
    state_ann = getattr(sink.state, "annotations", None)
    if not isinstance(state_ann, list):
        return []
    pending = [
        entry
        for entry in state_ann
        if isinstance(entry, Mapping) and entry.get("kind") == IDENTITY_THIEF_DELAYED_RETURN_KIND
    ]
    if not pending:
        return []
    sink.state.annotations = [
        entry
        for entry in state_ann
        if not (isinstance(entry, Mapping) and entry.get("kind") == IDENTITY_THIEF_DELAYED_RETURN_KIND)
    ]
    results: list[dict[str, Any]] = []
    for entry in pending:
        _, res = _execute_identity_thief_return(
            sink,
            IdentityThiefReturnIntent(
                actor=str(entry.get("actor") or entry.get("owner") or ""),
                exiled_object_id=str(entry.get("exiled_object_id") or ""),
                exiled_logical_object_id=str(entry.get("exiled_logical_object_id") or ""),
                owner=str(entry.get("owner") or ""),
                source_object_id=str(entry.get("source_object_id") or ""),
            ),
        )
        results.append(res)
    return results


def cleanup_p2_b3_46_end_of_turn(state: Any) -> int:
    """Expire Family's Favor granted triggers and Identity Thief copy effects at end of turn."""
    current_turn = int(getattr(state, "turn_sequence", 0) or 0)
    changed = 0

    for card in list(state.cards.values()):
        ann = dict(getattr(card, "annotations", None) or {})
        card_changed = False

        grants = ann.get(FAMILYS_FAVOR_GRANTED_KEY)
        if isinstance(grants, list):
            kept = [
                g
                for g in grants
                if isinstance(g, Mapping) and int(g.get("turn_sequence", -1)) > current_turn
            ]
            if len(kept) != len(grants):
                if kept:
                    ann[FAMILYS_FAVOR_GRANTED_KEY] = kept
                else:
                    ann.pop(FAMILYS_FAVOR_GRANTED_KEY, None)
                card_changed = True

        copy_link = ann.get(IDENTITY_THIEF_COPY_KEY)
        if isinstance(copy_link, Mapping) and int(copy_link.get("turn_sequence", -1)) <= current_turn:
            prev_overrides = copy_link.get("prev_copy_overrides")
            if prev_overrides is not None:
                ann["copy_overrides"] = copy.deepcopy(prev_overrides)
            else:
                ann.pop("copy_overrides", None)
            ann.pop(IDENTITY_THIEF_COPY_KEY, None)
            card_changed = True

        if card_changed:
            card.annotations = ann
            changed += 1

    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        kept_state = [
            entry
            for entry in state_ann
            if not (
                isinstance(entry, Mapping)
                and entry.get("kind") == FAMILYS_FAVOR_STATE_KEY
                and int(entry.get("turn_sequence", -1)) <= current_turn
            )
        ]
        if len(kept_state) != len(state_ann):
            state.annotations = kept_state
            changed += 1

    return changed


def execute_p2_b3_46_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, FamilysFavorAttackIntent):
        return _execute_familys_favor_attack(sink, intent)
    if isinstance(intent, FamilysFavorCombatDamageIntent):
        return _execute_familys_favor_combat_damage(sink, intent)
    if isinstance(intent, IdentityThiefAttackIntent):
        return _execute_identity_thief_attack(sink, intent)
    if isinstance(intent, IdentityThiefReturnIntent):
        return _execute_identity_thief_return(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_46 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_46_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind resolving stack item metadata for ``p2_b3_46`` operations."""
    op = raw_effect.get("op")
    if op not in P2_B3_46_OPS:
        return None
    if raw_effect.get("p2_b3_46_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_46_version for op {op!r}")

    actor = str(getattr(item, "controller", "") or raw_effect.get("_actor") or "")
    ctx = dict(getattr(item, "context", None) or {})
    source_oid = str(getattr(item, "source_object_id", "") or ctx.get("source_object_id") or "")
    source_ref = str(ctx.get("source_ref") or "")
    source_lid = str(ctx.get("source_logical_object_id") or "")
    if source_oid and source_oid in host.state.cards:
        src_card = host.state.cards[source_oid]
        if not source_ref:
            source_ref = str(src_card.ref)
        if not source_lid:
            source_lid = _card_logical_id(src_card)

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_object_id"] = source_oid
    if op == FAMILYS_FAVOR_ATTACK_OP and ctx.get("currently_resolving"):
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise SemanticNodeError("Shield grant requires its resolving trigger")
        if raw_effect.get("stage") == "combat_damage":
            if ctx.get("event") != "damage.dealt.self" or not source_lid or not ctx.get("damaged_player"):
                raise SemanticNodeError("Shield removal lost its damage occurrence")
            bound["_grant_turn"] = ctx["grant_turn"]
            bound["_damaged_player"] = ctx["damaged_player"]
        elif ctx.get("event") == "player.attacks" and len(item.targets) == 1:
            bound["_announced_target"] = item.targets[0]
        else:
            raise SemanticNodeError("Missing declared attacking creature")
    bound["_source_logical_object_id"] = source_lid
    bound["_source_ref"] = source_ref
    return bound


__all__ = [
    "BrimazBlockTokenHandler",
    "BrimazBlockTokenIntent",
    "MirkoEndStepReanimateIntent",
    "P2_B1_W06_INTENT_TYPES",
    "execute_brimaz_block_token_intent",
    "execute_mirko_reanimate_intent",
    "execute_p2_b1_w06_intent",
    "FAMILYS_FAVOR_ATTACK_HANDLER_ID",
    "FAMILYS_FAVOR_ATTACK_OP",
    "FAMILYS_FAVOR_CAPABILITY",
    "FAMILYS_FAVOR_COMBAT_DAMAGE_OP",
    "FAMILYS_FAVOR_DRAW_EVENT",
    "FAMILYS_FAVOR_GRANTED_KEY",
    "FAMILYS_FAVOR_NAME",
    "FAMILYS_FAVOR_ORACLE_ID",
    "FAMILYS_FAVOR_SHIELD_EVENT",
    "FAMILYS_FAVOR_STATE_KEY",
    "FAMILYS_FAVOR_TEMPLATE_ID",
    "IDENTITY_THIEF_ATTACK_HANDLER_ID",
    "IDENTITY_THIEF_ATTACK_OP",
    "IDENTITY_THIEF_CAPABILITY",
    "IDENTITY_THIEF_COPY_KEY",
    "IDENTITY_THIEF_DELAYED_RETURN_KIND",
    "IDENTITY_THIEF_EXILE_EVENT",
    "IDENTITY_THIEF_NAME",
    "IDENTITY_THIEF_ORACLE_ID",
    "IDENTITY_THIEF_RETURN_EVENT",
    "IDENTITY_THIEF_RETURN_OP",
    "IDENTITY_THIEF_TEMPLATE_ID",
    "P2_B3_46_INTENT_TYPES",
    "P2_B3_46_OPS",
    "P2_B3_46_ORACLE_IDS",
    "SHIELD_COUNTER_NAME",
    "FamilysFavorAttackIntent",
    "FamilysFavorCombatDamageIntent",
    "IdentityThiefAttackIntent",
    "IdentityThiefReturnIntent",
    "bind_p2_b3_46_effect",
    "cleanup_p2_b3_46_end_of_turn",
    "execute_p2_b3_46_intent",
    "legal_familys_favor_targets",
    "legal_identity_thief_targets",
    "resolve_familys_favor_combat_damage",
    "trigger_identity_thief_end_step_returns",
]
