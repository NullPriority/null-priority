"""Stage B real runtime handlers, binders, intents, and helpers for P2 spoke ``p2-sb-67`` (``p2-b3-07``).

Covers two cards involving Aura attachment and predefined Role tokens:
1. ``Gylwain, Casting Director`` (``e7dfe47f-41fc-4071-9ad3-96cd8d9be52e``)
   - Whenever Gylwain or another nontoken creature you control enters, choose one —
     * Create a Royal Role token attached to that creature.
     * Create a Sorcerer Role token attached to that creature.
     * Create a Monster Role token attached to that creature.
   (CR 111.10 / 303.4g / 603.2 / 700.2a / 704.5z).
2. ``Retether`` (``b693c24f-07d9-40fa-aa4a-8f7ba61f3452``)
   - Return each Aura card from your graveyard to the battlefield. Only creatures
     can be enchanted this way. (Aura cards that can't enchant a creature on the
     battlefield remain in your graveyard.)
   (CR 303.4f / 608.2c / 701.3a).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from ..attachments import attach_objects
from ..characteristic_evaluation import type_parts
from ..compiler.role_token_nodes import ROLE_DEFINITIONS
from ..entity_models import CardInstance, StackItem
from ..rules.p2_common import non_empty_str
from ..trigger_batches import create_pending_trigger_batch
from .context import card_has_semantic_capability, ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, oracle, template, op, handler, and capability constants
# ---------------------------------------------------------------------------

GYLWAIN_NAME = "Gylwain, Casting Director"
GYLWAIN_ORACLE_ID = "e7dfe47f-41fc-4071-9ad3-96cd8d9be52e"
GYLWAIN_TEMPLATE_ID = "p2-b3-07-gylwain-etb-role-v1"
GYLWAIN_ETB_OP = "p2_b3_07_gylwain_etb_role"
GYLWAIN_ETB_HANDLER_ID = "choice.p2-b3-07.gylwain-etb-role.v1"
GYLWAIN_ETB_CAPABILITY = "trigger.etb.gylwain_nontoken_creature_role_modal"
GYLWAIN_ROLE_OPTIONS: tuple[str, ...] = ("Royal", "Sorcerer", "Monster")
GYLWAIN_ETB_DEPS: tuple[str, ...] = (
    "token.creation.predefined_role",
    "attachment.aura.simple_object",
    "state_based.role_attachment.uniqueness",
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

RETETHER_NAME = "Retether"
RETETHER_ORACLE_ID = "b693c24f-07d9-40fa-aa4a-8f7ba61f3452"
RETETHER_TEMPLATE_ID = "p2-b3-07-retether-return-auras-v1"
RETETHER_OP = "p2_b3_07_retether_return_auras"
RETETHER_HANDLER_ID = "choice.p2-b3-07.retether-return-auras.v1"
RETETHER_CAPABILITY = "spell.retether.return_auras_to_creatures"
RETETHER_DEPS: tuple[str, ...] = (
    "attachment.aura.simple_object",
    "zone.change.graveyard_to_battlefield",
)

P2_B3_07_OPS: frozenset[str] = frozenset({
    GYLWAIN_ETB_OP,
    RETETHER_OP,
})

P2_B3_07_CAPABILITIES: tuple[str, ...] = (
    GYLWAIN_ETB_CAPABILITY,
    RETETHER_CAPABILITY,
)

P2_B3_07_ORACLE_IDS: dict[str, str] = {
    GYLWAIN_NAME: GYLWAIN_ORACLE_ID,
    RETETHER_NAME: RETETHER_ORACLE_ID,
}

# ---------------------------------------------------------------------------
# Pure rules helpers
# ---------------------------------------------------------------------------

_ENCHANT_LINE_RE = re.compile(r"^\s*enchant\s+([^\n.(]+)", re.IGNORECASE | re.MULTILINE)


def role_token_characteristics(role_name: str) -> dict[str, Any]:
    """Return canonical CR 111.10 predefined Role token characteristics."""
    if role_name not in GYLWAIN_ROLE_OPTIONS:
        raise ValueError(f"Unsupported Gylwain Role token: {role_name!r}")
    return {
        "type_line": "Token Enchantment — Aura Role",
        "colors": [],
        "role_name": role_name,
        "rules_text": ROLE_DEFINITIONS[role_name],
    }


def _card_type_line(card: Any, card_db: Any = None) -> str:
    ann = getattr(card, "annotations", None) or {}
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    if card_db is not None:
        oid = getattr(card, "oracle_id", None)
        if oid:
            rec = card_db.by_oracle_id(oid)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
    return ""


def _card_oracle_text(card: Any, card_db: Any = None) -> str:
    ann = getattr(card, "annotations", None) or {}
    if isinstance(ann, Mapping) and ann.get("oracle_text"):
        return str(ann["oracle_text"])
    if card_db is not None:
        oid = getattr(card, "oracle_id", None)
        if oid:
            rec = card_db.by_oracle_id(oid)
            if rec is not None and getattr(rec, "oracle_text", None):
                return str(rec.oracle_text)
    return ""


def is_creature_type_line(type_line: str | None) -> bool:
    """Return True iff the type line includes the ``creature`` card type."""
    if not type_line:
        return False
    types, _, _ = type_parts(type_line)
    return "creature" in types


def is_aura_type_line(type_line: str | None) -> bool:
    """Return True iff the type line is an ``Enchantment — Aura``."""
    if not type_line:
        return False
    types, subtypes, _ = type_parts(type_line)
    return "enchantment" in types and "aura" in subtypes


def aura_enchant_clause(oracle_text: str | None) -> str:
    """Extract the normalized ``Enchant ...`` clause from an Aura's oracle text."""
    if not oracle_text:
        return ""
    match = _ENCHANT_LINE_RE.search(oracle_text)
    if match is None:
        return ""
    return " ".join(match.group(1).strip().casefold().split())


def _clause_matches_creature(
    clause: str,
    *,
    aura_controller: str,
    creature_controller: str,
    creature_types: frozenset[str],
    creature_subtypes: frozenset[str],
    creature_tapped: bool,
) -> bool:
    c = clause.strip().casefold()
    if c.endswith(" you control"):
        if creature_controller != aura_controller:
            return False
        c = c[: -len(" you control")].strip()
    elif c.endswith(" an opponent controls"):
        if creature_controller == aura_controller:
            return False
        c = c[: -len(" an opponent controls")].strip()
    if c.startswith("tapped "):
        if not creature_tapped:
            return False
        c = c[len("tapped ") :].strip()
    if c.startswith("untapped "):
        if creature_tapped:
            return False
        c = c[len("untapped ") :].strip()
    if c in {"creature", "permanent"}:
        return True
    if c == "nonland permanent":
        return "land" not in creature_types
    if c == "player":
        return False
    if " or " in c:
        return any(
            _clause_matches_creature(
                part,
                aura_controller=aura_controller,
                creature_controller=creature_controller,
                creature_types=creature_types,
                creature_subtypes=creature_subtypes,
                creature_tapped=creature_tapped,
            )
            for part in c.split(" or ")
        )
    if c in {"artifact", "enchantment", "land", "planeswalker", "battle"}:
        return c in creature_types
    if c in creature_subtypes:
        return True
    return False


def retether_can_enchant_creature(
    aura_oracle_text: str | None,
    *,
    aura_controller: str,
    creature_controller: str,
    creature_type_line: str,
    creature_tapped: bool = False,
    creature_phased_out: bool = False,
) -> bool:
    """CR 303.4f + Retether: return True iff an Aura can legally enchant a battlefield creature."""
    if creature_phased_out:
        return False
    types, subtypes, _ = type_parts(creature_type_line)
    if "creature" not in types:
        return False
    clause = aura_enchant_clause(aura_oracle_text)
    if not clause:
        return False
    return _clause_matches_creature(
        clause,
        aura_controller=aura_controller,
        creature_controller=creature_controller,
        creature_types=frozenset(types),
        creature_subtypes=frozenset(subtypes),
        creature_tapped=creature_tapped,
    )


def retether_legal_creatures_for_aura(
    state: Any,
    card_db: Any,
    aura_card: Any,
    controller: str,
) -> list[str]:
    """Return sorted battlefield creature object_ids that ``aura_card`` can legally enchant."""
    oracle_text = _card_oracle_text(aura_card, card_db)
    legal: list[str] = []
    for seat in state.turn_order:
        player = state.players.get(seat)
        if player is None:
            continue
        for oid in player.zones.get("battlefield", ()):
            perm = state.cards.get(oid)
            if perm is None:
                continue
            tl = _card_type_line(perm, card_db)
            if retether_can_enchant_creature(
                oracle_text,
                aura_controller=controller,
                creature_controller=perm.controller,
                creature_type_line=tl,
                creature_tapped=bool(getattr(perm, "tapped", False)),
                creature_phased_out=bool(getattr(perm, "phased_out", False)),
            ):
                legal.append(perm.object_id)
    legal.sort()
    return legal


def retether_aura_candidates(
    state: Any,
    card_db: Any,
    controller: str,
) -> list[tuple[str, list[str]]]:
    """Return ``[(aura_ref, legal_creature_refs), ...]`` for Aura cards in ``controller``'s graveyard."""
    player = state.players.get(controller)
    if player is None:
        return []
    candidates: list[tuple[str, list[str]]] = []
    for oid in sorted(player.zones.get("graveyard", ())):
        card = state.cards.get(oid)
        if card is None:
            continue
        if not is_aura_type_line(_card_type_line(card, card_db)):
            continue
        legal = retether_legal_creatures_for_aura(state, card_db, card, controller)
        if legal:
            candidates.append((card.object_id, legal))
    return candidates


def _next_timestamp(sink: Any) -> int:
    if hasattr(sink, "_next_zone_timestamp"):
        return int(sink._next_zone_timestamp())
    state = sink.state
    seq = int(getattr(state, "timestamp_sequence", 0) or 0) + 1
    state.timestamp_sequence = seq
    return seq


def _find_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> StackItem:
    stack = sink.state.stack
    if not stack:
        raise SemanticNodeError(f"{label} requires a resolving stack item")
    item = stack[-1]
    if item.ref != stack_ref or item.controller != actor:
        raise SemanticNodeError(f"{label} stack item {stack_ref!r} does not match resolving item")
    return item


# ---------------------------------------------------------------------------
# Trigger queueing helper for Gylwain, Casting Director
# ---------------------------------------------------------------------------


def queue_gylwain_etb_triggers(
    engine: Any,
    *,
    entering_ref: str,
    entering_controller: str,
    entering_is_token: bool,
    entering_type_line: str,
) -> list[str]:
    """Enqueue Gylwain triggered abilities when Gylwain or another nontoken creature enters."""
    player = engine.state.players.get(entering_controller)
    if player is None:
        return []
    entering_card = engine.state.cards.get(entering_ref)
    entering_logical = (
        str(getattr(entering_card, "logical_object_id", None) or entering_ref)
        if entering_card is not None
        else entering_ref
    )
    enqueued: list[str] = []
    for oid in list(player.zones.get("battlefield", ())):
        perm = engine.state.cards.get(oid)
        if perm is None or getattr(perm, "phased_out", False):
            continue
        if not card_has_semantic_capability(perm, GYLWAIN_ETB_CAPABILITY, host=engine):
            continue
        is_self = perm.object_id == entering_ref
        if not is_self and (entering_is_token or not is_creature_type_line(entering_type_line)):
            continue
        stack_id = engine._next_ref("S") if hasattr(engine, "_next_ref") else f"S{len(engine.state.stack) + len(enqueued) + 1}"
        item = StackItem(
            stack_id=stack_id,
            ref=stack_id,
            controller=entering_controller,
            kind="triggered_ability",
            label=f"{GYLWAIN_NAME} — ETB Role",
            source_object_id=perm.object_id,
            card_object_id=None,
            semantic_key=GYLWAIN_TEMPLATE_ID,
            context={
                "currently_resolving": False,
                "source_logical_object_id": str(getattr(perm, "logical_object_id", None) or perm.object_id),
                "entering_ref": entering_ref,
                "entering_logical_object_id": entering_logical,
                "effects": [{"op": GYLWAIN_ETB_OP, "p2_b3_07_version": 1}],
            },
        )
        batch_ref = f"TB-{len(engine.state.pending_trigger_batches) + 1}-{item.ref}"
        batch = create_pending_trigger_batch(
            batch_id=f"trigger-batch:{batch_ref}",
            ref=batch_ref,
            items=(item.to_dict(),),
            apnap_order=tuple(engine.apnap_order()),
            turn_sequence=engine.state.turn_sequence,
            priority_epoch=engine.state.priority_epoch,
        )
        engine.state.pending_trigger_batches.append(batch)
        enqueued.append(stack_id)
    return enqueued


# ---------------------------------------------------------------------------
# Intent types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GylwainEtbRoleIntent:
    """Create the chosen predefined Role token attached to the entering creature."""

    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    entering_ref: str
    entering_logical_object_id: str
    role_name: str | None
    reason: str

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.entering_ref, field="entering_ref")
        non_empty_str(self.reason, field="reason")
        if self.role_name is not None and self.role_name not in GYLWAIN_ROLE_OPTIONS:
            raise SemanticNodeError(f"Unsupported Gylwain role_name: {self.role_name!r}")


@dataclass(frozen=True, slots=True)
class RetetherReturnAurasIntent:
    """Return legal Aura cards from controller's graveyard attached to chosen creatures."""

    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    assignments: tuple[tuple[str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.reason, field="reason")
        for aura_ref, creature_ref in self.assignments:
            non_empty_str(aura_ref, field="aura_ref")
            non_empty_str(creature_ref, field="creature_ref")


P2_B3_07_INTENT_TYPES = (
    GylwainEtbRoleIntent,
    RetetherReturnAurasIntent,
)

# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_p2_b3_07_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving effects for ``p2-b3-07``."""
    del host
    op = raw_effect.get("op")
    if op not in P2_B3_07_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")
    if op == GYLWAIN_ETB_OP and item.kind != "triggered_ability":
        raise ValueError(f"{op} requires a triggered ability")
    if op == RETETHER_OP and item.kind not in {"spell", "spell_ability"}:
        raise ValueError(f"{op} requires a resolving spell")
    bound = dict(raw_effect)
    bound["controller"] = item.controller
    bound["stack_ref"] = item.ref
    bound["source_object_id"] = str(item.source_object_id or "")
    bound["source_logical_object_id"] = str(item.context.get("source_logical_object_id") or "")
    if op == GYLWAIN_ETB_OP:
        bound["entering_ref"] = str(item.context.get("entering_ref") or "")
        bound["entering_logical_object_id"] = str(item.context.get("entering_logical_object_id") or "")
    return bound


# ---------------------------------------------------------------------------
# Intent execution (live CommanderEngine mutations)
# ---------------------------------------------------------------------------


def execute_p2_b3_07_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    """Execute a ``p2-b3-07`` intent against live ``CommanderEngine``."""
    if isinstance(intent, GylwainEtbRoleIntent):
        _find_resolving_item(sink, intent.stack_ref, intent.actor, label=GYLWAIN_NAME)
        if intent.role_name is None:
            return intent.actor, {"created_token": None, "attached_to": None, "role_name": None}
        target = sink.state.cards.get(intent.entering_ref)
        if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
            # CR 303.4g: if the creature left the battlefield before resolution, no token is created.
            return intent.actor, {"created_token": None, "attached_to": None, "role_name": intent.role_name}
        target_tl = _card_type_line(target, sink.card_db)
        if not is_creature_type_line(target_tl):
            return intent.actor, {"created_token": None, "attached_to": None, "role_name": intent.role_name}

        token_id = sink._next_ref("T") if hasattr(sink, "_next_ref") else f"T{len(sink.state.cards) + 1}"
        ts = _next_timestamp(sink)
        chars = role_token_characteristics(intent.role_name)
        seats = list(sink.state.turn_order)
        token_card = CardInstance(
            object_id=token_id,
            ref=token_id,
            oracle_id=GYLWAIN_ORACLE_ID,
            printed_name=f"{intent.role_name} Role",
            owner=intent.actor,
            controller=intent.actor,
            zone="battlefield",
            is_token=True,
            zone_timestamp=ts,
            entered_battlefield_turn_sequence=sink.state.turn_sequence,
            known_to=seats,
            revealed_to=seats,
            annotations={
                "type_line": "Token Enchantment — Aura Role",
                "colors": [],
                "role_name": intent.role_name,
                "token_characteristics": chars,
                "oracle_text": "Enchant creature\n" + "\n".join(chars["rules_text"]),
            },
        )
        sink.state.cards[token_id] = token_card
        sink.state.players[intent.actor].zones["battlefield"].append(token_id)
        attach_objects(
            sink.state.cards,
            token_card,
            target,
            source_timestamp=ts,
            players=sink.state.players,
        )
        return intent.actor, {
            "created_token": token_id,
            "attached_to": target.object_id,
            "role_name": intent.role_name,
        }

    if isinstance(intent, RetetherReturnAurasIntent):
        _find_resolving_item(sink, intent.stack_ref, intent.actor, label=RETETHER_NAME)
        player = sink.state.players[intent.actor]
        seats = list(sink.state.turn_order)
        returned: list[dict[str, str]] = []
        skipped: list[str] = []
        for aura_ref, creature_ref in intent.assignments:
            aura_card = sink.state.cards.get(aura_ref)
            creature_card = sink.state.cards.get(creature_ref)
            if aura_card is None or aura_ref not in player.zones["graveyard"]:
                skipped.append(aura_ref)
                continue
            if not is_aura_type_line(_card_type_line(aura_card, sink.card_db)):
                skipped.append(aura_ref)
                continue
            if creature_card is None or creature_card.zone != "battlefield":
                skipped.append(aura_ref)
                continue
            if not retether_can_enchant_creature(
                _card_oracle_text(aura_card, sink.card_db),
                aura_controller=intent.actor,
                creature_controller=creature_card.controller,
                creature_type_line=_card_type_line(creature_card, sink.card_db),
                creature_tapped=bool(getattr(creature_card, "tapped", False)),
                creature_phased_out=bool(getattr(creature_card, "phased_out", False)),
            ):
                skipped.append(aura_ref)
                continue
            ts = _next_timestamp(sink)
            player.zones["graveyard"].remove(aura_ref)
            aura_card.zone = "battlefield"
            aura_card.controller = intent.actor
            aura_card.tapped = False
            aura_card.zone_timestamp = ts
            aura_card.entered_battlefield_turn_sequence = sink.state.turn_sequence
            aura_card.known_to = list(seats)
            aura_card.revealed_to = list(seats)
            player.zones["battlefield"].append(aura_ref)
            attach_objects(
                sink.state.cards,
                aura_card,
                creature_card,
                source_timestamp=ts,
                players=sink.state.players,
            )
            returned.append({"aura_ref": aura_ref, "attached_to": creature_ref})
        return intent.actor, {"returned_auras": returned, "skipped_auras": skipped}

    raise SemanticNodeError(f"Unsupported p2-b3-07 intent: {type(intent).__name__}")


P2_B3_07_HANDLERS: tuple[Any, ...] = ()

__all__ = [
    "GYLWAIN_ETB_CAPABILITY",
    "GYLWAIN_ETB_DEPS",
    "GYLWAIN_ETB_HANDLER_ID",
    "GYLWAIN_ETB_OP",
    "GYLWAIN_NAME",
    "GYLWAIN_ORACLE_ID",
    "GYLWAIN_ROLE_OPTIONS",
    "GYLWAIN_TEMPLATE_ID",
    "P2_B3_07_CAPABILITIES",
    "P2_B3_07_HANDLERS",
    "P2_B3_07_INTENT_TYPES",
    "P2_B3_07_OPS",
    "P2_B3_07_ORACLE_IDS",
    "RETETHER_CAPABILITY",
    "RETETHER_DEPS",
    "RETETHER_HANDLER_ID",
    "RETETHER_NAME",
    "RETETHER_OP",
    "RETETHER_TEMPLATE_ID",
    "GylwainEtbRoleIntent",
    "RetetherReturnAurasIntent",
    "aura_enchant_clause",
    "bind_p2_b3_07_effect",
    "execute_p2_b3_07_intent",
    "is_aura_type_line",
    "is_creature_type_line",
    "queue_gylwain_etb_triggers",
    "retether_aura_candidates",
    "retether_can_enchant_creature",
    "retether_legal_creatures_for_aura",
    "role_token_characteristics",
]
