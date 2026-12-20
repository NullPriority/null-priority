"""Memory Vampire: isolated typed combat-damage mill, collect evidence 9, and reflexive free cast.

Oracle text:
    Flying
    Whenever this creature deals combat damage to a player, any number of target
    players each mill that many cards. Then you may collect evidence 9. When you
    do, you may cast target nonland card from defending player's graveyard without
    paying its mana cost.

Printed keyword ("Flying") is already handled by the compiler/engine.
Collect evidence 9 reuses ``quorune.rules.collect_evidence``.

Zero locked-file edits are made by this module. Exact hook required in
``quorune/rules/casting/commit.py`` to mark/validate live free graveyard casts:
    File: quorune/rules/casting/commit.py (after line 1096, inside ``_create_spell_item``)
        from ..memory_vampire import mark_memory_vampire_free_cast
        mark_memory_vampire_free_cast(card, proposal, selected_option)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..zone_transitions import ZoneTransitionOwner
from .collect_evidence import (
    EvidenceCost,
    EvidenceSelection,
    Permission,
    collect_evidence,
    offer_evidence,
)

MEMORY_VAMPIRE_ORACLE_ID = "6031d854-10a8-43da-b5c4-b561194bcd4e"
MEMORY_VAMPIRE_NAME = "Memory Vampire"
MEMORY_VAMPIRE_CAPABILITY = "trigger.combat_damage.mill_collect_evidence_9_free_graveyard_cast"
MEMORY_VAMPIRE_EVIDENCE_AMOUNT = 9
MEMORY_VAMPIRE_EVIDENCE_LINK = "memory-vampire:collect-evidence-9"
MEMORY_VAMPIRE_OPERATION = "memory_vampire_reflexive_cast"
MEMORY_VAMPIRE_OPTION_FIELD = "memory_vampire_free_cast"
MEMORY_VAMPIRE_MARKER_FIELD = "memory_vampire_free_cast_version"

VALID_MEMORY_VAMPIRE_CAST_ACTIONS = frozenset({"cast", "decline"})

DEPENDENCIES = (
    MEMORY_VAMPIRE_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

MEMORY_VAMPIRE_TRIGGER_TEXT = (
    "Whenever this creature deals combat damage to a player, any number of target players "
    "each mill that many cards. Then you may collect evidence 9. When you do, you may cast "
    "target nonland card from defending player's graveyard without paying its mana cost."
)

COMMIT_HOOK_SPEC = {
    "file": "quorune/rules/casting/commit.py",
    "after_line": 1096,
    "lines": (
        "from ..memory_vampire import mark_memory_vampire_free_cast",
        "mark_memory_vampire_free_cast(card, proposal, selected_option)",
    ),
    "combat_damage_hook": (
        "Call collect_memory_vampire_combat_triggers(host, combat_damage_event) "
        "when dispatching combat damage dealt to a player."
    ),
}


def _extract_primary_types(type_line: str) -> frozenset[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _card_type_line(host: Any, card: Any) -> str:
    type_line = getattr(card, "type_line", None)
    if isinstance(type_line, str) and type_line.strip():
        return type_line
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        rec_types = getattr(record, "type_line", None) if record is not None else None
        if isinstance(rec_types, str) and rec_types.strip():
            return rec_types
    return ""


def is_memory_vampire_nonland_card(host: Any, card: Any) -> bool:
    """Return True if a graveyard card is a real nonland card object."""
    if card is None or getattr(card, "is_token", False) or not getattr(card, "is_card_object", True):
        return False
    types = _extract_primary_types(_card_type_line(host, card))
    if not types:
        return False
    return "land" not in types


def memory_vampire_evidence_cost() -> EvidenceCost:
    """Return the exact CR 701.59 collect evidence 9 cost for Memory Vampire."""
    return EvidenceCost(
        minimum=MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
        link=MEMORY_VAMPIRE_EVIDENCE_LINK,
    )


_COMPILED_MEMORY_VAMPIRE_CACHE: dict[tuple[str, str | None], bool] = {}


def _is_memory_vampire_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        declared = annotations.get("semantic_capabilities")
        if isinstance(declared, (tuple, list, set, frozenset)) and MEMORY_VAMPIRE_CAPABILITY in declared:
            return True
    record_fn = getattr(host, "card_record", None)
    record = record_fn(card) if callable(record_fn) else None
    if record is None:
        return False
    from ..oracle_ir import compile_oracle_card
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry()
    oracle_id = getattr(record, "oracle_id", None)
    cache_key = (
        (oracle_id, getattr(registry, "evidence_fingerprint", None))
        if isinstance(oracle_id, str) and oracle_id
        else None
    )
    cached = _COMPILED_MEMORY_VAMPIRE_CACHE.get(cache_key) if cache_key is not None else None
    if cached is not None:
        return cached
    ir = compile_oracle_card(
        record,
        capability_registry=registry,
        capability_profile="commander_review",
    )
    matched = any(
        node.exact
        and any(
            isinstance(effect, Mapping) and effect.get("op") == MEMORY_VAMPIRE_OPERATION
            for effect in node.effects
        )
        for face in ir.faces
        for node in face.nodes
    )
    if cache_key is not None:
        _COMPILED_MEMORY_VAMPIRE_CACHE[cache_key] = matched
    return matched


@dataclass(frozen=True, slots=True)
class MemoryVampireTriggerBinding:
    """Closed binding for one Memory Vampire combat-damage-to-player trigger."""

    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    controller: str
    defending_player: str
    damage_amount: int
    is_combat_damage: bool = True
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise GameRuleError("MemoryVampireTriggerBinding requires schema_version=1")
        for label, value in (
            ("source_object_id", self.source_object_id),
            ("source_ref", self.source_ref),
            ("source_logical_object_id", self.source_logical_object_id),
            ("controller", self.controller),
            ("defending_player", self.defending_player),
        ):
            if type(value) is not str or not value:
                raise GameRuleError(f"MemoryVampireTriggerBinding requires non-empty {label}")
        if self.is_combat_damage is not True:
            raise GameRuleError("Memory Vampire only triggers on combat damage")
        if type(self.damage_amount) is not int or self.damage_amount <= 0:
            raise GameRuleError("Memory Vampire combat damage amount must be a positive integer")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "operation": MEMORY_VAMPIRE_OPERATION,
            "source_object_id": self.source_object_id,
            "source_ref": self.source_ref,
            "source_logical_object_id": self.source_logical_object_id,
            "controller": self.controller,
            "defending_player": self.defending_player,
            "damage_amount": self.damage_amount,
            "is_combat_damage": self.is_combat_damage,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> MemoryVampireTriggerBinding:
        if not isinstance(payload, Mapping) or payload.get("operation") != MEMORY_VAMPIRE_OPERATION:
            raise GameRuleError("Invalid MemoryVampireTriggerBinding payload")
        return cls(
            source_object_id=payload["source_object_id"],
            source_ref=payload["source_ref"],
            source_logical_object_id=payload["source_logical_object_id"],
            controller=payload["controller"],
            defending_player=payload["defending_player"],
            damage_amount=payload["damage_amount"],
            is_combat_damage=payload.get("is_combat_damage", True),
            schema_version=payload.get("schema_version", 1),
        )


@dataclass(frozen=True, slots=True)
class MemoryVampireFreeCastDescriptor:
    """Closed descriptor for casting a nonland card from defending player's graveyard for free."""

    source_ref: str
    source_logical_object_id: str
    controller: str
    defending_player: str
    card_object_id: str
    card_ref: str
    card_logical_object_id: str
    origin: str = "graveyard"
    without_paying_mana_cost: bool = True
    evidence_paid: int = MEMORY_VAMPIRE_EVIDENCE_AMOUNT

    def to_option_payload(self) -> dict[str, Any]:
        return {
            "operation": MEMORY_VAMPIRE_OPERATION,
            "source_ref": self.source_ref,
            "source_logical_object_id": self.source_logical_object_id,
            "controller": self.controller,
            "defending_player": self.defending_player,
            "card_object_id": self.card_object_id,
            "card_ref": self.card_ref,
            "card_logical_object_id": self.card_logical_object_id,
            "origin": self.origin,
            "without_paying_mana_cost": self.without_paying_mana_cost,
            "evidence_paid": self.evidence_paid,
        }


@dataclass(frozen=True, slots=True)
class MemoryVampireReflexiveCastOffer:
    """Server-side offer for Memory Vampire's reflexive trigger after collecting evidence 9."""

    binding: MemoryVampireTriggerBinding
    legal_refs: tuple[str, ...]

    def choice_view(self, viewer: str) -> dict[str, Any]:
        """Privacy-safe choice schema: only Memory Vampire's controller sees the offer."""
        if viewer != self.binding.controller:
            return {}
        return {
            "type": "memory_vampire_reflexive_cast",
            "source_ref": self.binding.source_ref,
            "controller": self.binding.controller,
            "defending_player": self.binding.defending_player,
            "origin": "graveyard",
            "without_paying_mana_cost": True,
            "legal_refs": list(self.legal_refs),
            "actions": ["cast", "decline"],
        }


@dataclass(frozen=True, slots=True)
class MemoryVampireMillResult:
    """Per-player milled card refs from Memory Vampire's combat damage trigger."""

    milled_by_player: dict[str, tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class MemoryVampireEvidenceOutcome:
    """Outcome of offering/resolving the optional collect evidence 9 step."""

    evidence_collected: bool
    exiled_refs: tuple[str, ...]
    reflexive_offer: MemoryVampireReflexiveCastOffer | None


def collect_memory_vampire_combat_triggers(
    host: Any,
    combat_damage_event: Any,
) -> list[dict[str, Any]]:
    """Create trigger descriptors when Memory Vampire deals combat damage to a player."""
    if not getattr(combat_damage_event, "is_combat_damage", False):
        return []
    amount = getattr(combat_damage_event, "amount", 0)
    if type(amount) is not int or amount <= 0:
        return []
    defending_player = getattr(combat_damage_event, "target_player", None)
    if not defending_player or defending_player not in getattr(host.state, "players", ()):
        return []
    if not host.state.players[defending_player].in_game:
        return []
    source_id = getattr(combat_damage_event, "source_object_id", None)
    source = host.state.cards.get(source_id) if source_id else None
    if source is None or source.zone != "battlefield" or source.phased_out:
        return []
    if not _is_memory_vampire_card(host, source):
        return []
    binding = MemoryVampireTriggerBinding(
        source_object_id=source.object_id,
        source_ref=source.ref,
        source_logical_object_id=source.logical_object_id,
        controller=source.controller,
        defending_player=defending_player,
        damage_amount=amount,
        is_combat_damage=True,
    )
    return [
        {
            "kind": "memory_vampire",
            "controller": source.controller,
            "source_ref": source.ref,
            "binding": binding.to_dict(),
        }
    ]


def memory_vampire_combat_trigger_items(
    host: Any,
    events: Iterable[Any],
) -> list[Any]:
    """Emit triggered-ability StackItems for committed combat damage to players."""
    from types import SimpleNamespace

    from ..model import StackItem

    seats = list(getattr(host, "seats", ()))
    items: list[StackItem] = []
    for ev in events:
        if (
            getattr(ev, "combat", False) is not True
            or type(getattr(ev, "dealt_amount", None)) is not int
            or ev.dealt_amount <= 0
            or getattr(ev, "target_kind", None) != "player"
        ):
            continue
        source_id = getattr(ev, "source_object_id", None)
        ev_logical = getattr(ev, "source_logical_object_id", None)
        if ev_logical and source_id:
            source_card = host.state.cards.get(source_id)
            if source_card is None or source_card.logical_object_id != ev_logical:
                continue
        adapted = SimpleNamespace(
            is_combat_damage=True,
            amount=ev.dealt_amount,
            target_player=getattr(ev, "target", None),
            source_object_id=source_id,
        )
        for desc in collect_memory_vampire_combat_triggers(host, adapted):
            binding = desc["binding"]
            ref = host._next_ref("S")
            items.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=desc["controller"],
                    label=(
                        f"{MEMORY_VAMPIRE_NAME} — mill {binding['damage_amount']} "
                        f"and collect evidence {MEMORY_VAMPIRE_EVIDENCE_AMOUNT}"
                    ),
                    source_object_id=binding["source_object_id"],
                    semantic_key=f"{MEMORY_VAMPIRE_OPERATION}:combat_damage",
                    visibility=list(seats),
                    context={
                        "op": MEMORY_VAMPIRE_OPERATION,
                        "source_ref": binding["source_ref"],
                        "source_logical_object_id": binding["source_logical_object_id"],
                        "defending_player": binding["defending_player"],
                        "damage_amount": binding["damage_amount"],
                        "memory_vampire_binding": dict(binding),
                    },
                )
            )
    return items


def resolve_memory_vampire_mill(
    host: Any,
    binding: MemoryVampireTriggerBinding,
    target_players: Sequence[str],
) -> MemoryVampireMillResult:
    """Have any number of unique in-game target players each mill ``binding.damage_amount`` cards."""
    if not isinstance(binding, MemoryVampireTriggerBinding):
        raise GameRuleError("resolve_memory_vampire_mill requires MemoryVampireTriggerBinding")
    if len(set(target_players)) != len(target_players):
        raise GameRuleError("Memory Vampire target players must be unique")
    players = getattr(host.state, "players", {})
    for seat in target_players:
        if seat not in players or not players[seat].in_game:
            raise GameRuleError(f"Invalid Memory Vampire mill target player: {seat!r}")

    milled_by_player: dict[str, tuple[str, ...]] = {}
    for seat in target_players:
        library = players[seat].zones.get("library", [])
        count = min(binding.damage_amount, len(library))
        if count <= 0:
            milled_by_player[seat] = ()
            continue
        top_ids = tuple(library[-count:][::-1])
        changes = tuple((obj_id, "graveyard") for obj_id in top_ids)
        moved = ZoneTransitionOwner(host).move_cards_simultaneously(
            changes,
            reason=f"{MEMORY_VAMPIRE_NAME} mill",
        )
        milled_by_player[seat] = tuple(card.ref for card in moved)
    return MemoryVampireMillResult(milled_by_player=milled_by_player)


def offer_memory_vampire_evidence(
    host: Any,
    binding: MemoryVampireTriggerBinding,
    *,
    can_exile: Permission = lambda _card: True,
) -> EvidenceSelection | None:
    """Build the optional CR 701.59 collect evidence 9 offer for Memory Vampire's controller."""
    if not isinstance(binding, MemoryVampireTriggerBinding):
        raise GameRuleError("offer_memory_vampire_evidence requires MemoryVampireTriggerBinding")
    return offer_evidence(
        host,
        binding.controller,
        memory_vampire_evidence_cost(),
        can_exile=can_exile,
    )


def build_memory_vampire_reflexive_offer(
    host: Any,
    binding: MemoryVampireTriggerBinding,
) -> MemoryVampireReflexiveCastOffer | None:
    """Collect legal nonland targets in defending player's graveyard for the reflexive trigger."""
    defender = host.state.players.get(binding.defending_player)
    if defender is None:
        return None
    legal_refs: list[str] = []
    for object_id in defender.zones.get("graveyard", ()):
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "graveyard" or card.owner != binding.defending_player:
            continue
        if is_memory_vampire_nonland_card(host, card):
            legal_refs.append(card.ref)
    if not legal_refs:
        return None
    return MemoryVampireReflexiveCastOffer(binding=binding, legal_refs=tuple(legal_refs))


def resolve_memory_vampire_evidence_step(
    host: Any,
    binding: MemoryVampireTriggerBinding,
    *,
    selected_evidence_refs: Iterable[str] | None,
    can_exile: Permission = lambda _card: True,
) -> MemoryVampireEvidenceOutcome:
    """Resolve optional collect evidence 9; only create the reflexive offer when paid."""
    if selected_evidence_refs is None:
        return MemoryVampireEvidenceOutcome(
            evidence_collected=False,
            exiled_refs=(),
            reflexive_offer=None,
        )
    refs_tuple = tuple(selected_evidence_refs)
    offer = offer_memory_vampire_evidence(host, binding, can_exile=can_exile)
    if offer is None:
        raise GameRuleError("Cannot collect evidence 9 with current graveyard")
    chosen = offer.choose(refs_tuple)
    collect_evidence(
        host,
        binding.controller,
        memory_vampire_evidence_cost(),
        chosen,
        can_exile=can_exile,
    )
    reflexive_offer = build_memory_vampire_reflexive_offer(host, binding)
    return MemoryVampireEvidenceOutcome(
        evidence_collected=True,
        exiled_refs=refs_tuple,
        reflexive_offer=reflexive_offer,
    )


def resolve_memory_vampire_reflexive_cast(
    host: Any,
    offer: MemoryVampireReflexiveCastOffer,
    *,
    actor: str,
    action: str,
    target_ref: str | None = None,
) -> MemoryVampireFreeCastDescriptor | None:
    """Validate and resolve Memory Vampire's reflexive free graveyard cast choice."""
    if not isinstance(offer, MemoryVampireReflexiveCastOffer):
        raise GameRuleError("Invalid MemoryVampireReflexiveCastOffer")
    if actor != offer.binding.controller:
        raise GameRuleError("Only Memory Vampire's controller may resolve the reflexive cast")
    if action not in VALID_MEMORY_VAMPIRE_CAST_ACTIONS:
        raise GameRuleError(f"Invalid Memory Vampire cast action: {action!r}")
    if action == "decline":
        return None
    if target_ref is None or target_ref not in offer.legal_refs:
        raise GameRuleError("Target card is not a legal nonland card in defending player's graveyard")
    defender = host.state.players.get(offer.binding.defending_player)
    if defender is None:
        raise GameRuleError("Defending player no longer exists")
    target_card = next(
        (
            host.state.cards[obj_id]
            for obj_id in defender.zones.get("graveyard", ())
            if obj_id in host.state.cards and host.state.cards[obj_id].ref == target_ref
        ),
        None,
    )
    if target_card is None or not is_memory_vampire_nonland_card(host, target_card):
        raise GameRuleError("Target card is no longer a legal nonland card in defending player's graveyard")
    return MemoryVampireFreeCastDescriptor(
        source_ref=offer.binding.source_ref,
        source_logical_object_id=offer.binding.source_logical_object_id,
        controller=offer.binding.controller,
        defending_player=offer.binding.defending_player,
        card_object_id=target_card.object_id,
        card_ref=target_card.ref,
        card_logical_object_id=target_card.logical_object_id,
        origin="graveyard",
        without_paying_mana_cost=True,
        evidence_paid=MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
    )


def mark_memory_vampire_free_cast(
    card: Any,
    proposal: Any,
    selected_option: Mapping[str, Any] | None,
) -> bool:
    """Minimal hook target for ``quorune/rules/casting/commit.py`` inside ``_create_spell_item``."""
    if not isinstance(selected_option, Mapping):
        return False
    raw = selected_option.get(MEMORY_VAMPIRE_OPTION_FIELD)
    if not isinstance(raw, Mapping):
        return False
    if raw.get("operation") != MEMORY_VAMPIRE_OPERATION:
        raise GameRuleError("Invalid Memory Vampire cast option operation")
    if getattr(proposal, "origin", None) != "graveyard":
        raise GameRuleError("Memory Vampire free cast must originate from graveyard")
    if raw.get("card_logical_object_id") != getattr(card, "logical_object_id", None):
        raise GameRuleError("Memory Vampire free cast option does not match card incarnation")
    if raw.get("evidence_paid") != MEMORY_VAMPIRE_EVIDENCE_AMOUNT:
        raise GameRuleError("Memory Vampire free cast requires evidence 9 payment")
    card.annotations[MEMORY_VAMPIRE_MARKER_FIELD] = {
        "schema_version": 1,
        "source_ref": raw.get("source_ref"),
        "source_logical_object_id": raw.get("source_logical_object_id"),
        "defending_player": raw.get("defending_player"),
        "evidence_paid": MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
    }
    return True


def compile_memory_vampire_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Memory Vampire's combat-damage trigger node under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != MEMORY_VAMPIRE_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        trigger_line = " ".join(material_line_for(nodes[1].text).split())
        if trigger_line.casefold() != MEMORY_VAMPIRE_TRIGGER_TEXT.casefold():
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=(
                    "Memory Vampire requires combat-damage mill, collect evidence 9, "
                    "and reflexive free graveyard cast authority."
                ),
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="damage.dealt.self",
            # Dedicated combat-damage StackItem emitter & commit hook; op is not a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id="memory-vampire-combat-damage-v1",
            effects=(
                {
                    "op": MEMORY_VAMPIRE_OPERATION,
                    "schema_version": 1,
                    "evidence_amount": MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
                },
            ),
            mechanics=(
                "memory-vampire-combat-damage",
                "cr-701-59-collect-evidence",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
