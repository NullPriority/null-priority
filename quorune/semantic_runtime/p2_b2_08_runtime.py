"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-23`` (``p2-b2-08``).

Cards covered:
1. Warp World (``50a228a2-c8b6-4416-b0ab-417926a9b9b6``)
   - Sorcery: Each player shuffles all permanents they own into their library,
     then reveals that many cards from the top of their library. Each player puts
     all artifact, creature, and land cards revealed this way onto the
     battlefield, then does the same for enchantment cards, then puts all cards
     revealed this way that weren't put onto the battlefield on the bottom of
     their library.
2. Clavileño, First of the Blessed (``2b62a716-7831-4c76-8f2d-b99b04e33350``)
   - Whenever you attack, target attacking Vampire that isn't a Demon becomes a
     Demon in addition to its other types. It gains "When this creature dies,
     draw a card and create a tapped 4/3 white and black Vampire Demon creature
     token with flying."
3. Deeproot Historian (``4b8d82fe-571d-4fd6-8d0c-77b7e5ef3e23``)
   - Merfolk and Druid cards in your graveyard have retrace.
     (Wired through the real ``TurnCastGrantScope.RETRACE_SUBTYPES_ANY_TURN``
     casting pipeline in ``quorune.rules.turn_cast_grant_model`` and
     ``quorune.rules.casting.turn_cast_grants``.)

Choice handlers live in ``quorune.semantic_choices.p2_b2_08_choices`` to avoid
circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

WARP_WORLD_NAME = "Warp World"
WARP_WORLD_ORACLE_ID = "50a228a2-c8b6-4416-b0ab-417926a9b9b6"
WARP_WORLD_TEMPLATE_ID = "p2-b2-08-warp-world-resolve-v1"
WARP_WORLD_CAPABILITY = "spell.warp_world.shuffle_reveal_enter_layered"
WARP_WORLD_OP = "p2_b2_08_warp_world_resolve"
WARP_WORLD_HANDLER_ID = "p2.b2_08.warp-world-resolve.v1"
WARP_WORLD_RUNTIME_DEPS: tuple[str, ...] = (
    "library.shuffle.fixed_controller",
    "zone.return.ordered_enchantment_and_aura_sets",
    "trigger.placement.apnap",
)

CLAVILENO_NAME = "Clavileño, First of the Blessed"
CLAVILENO_ORACLE_ID = "2b62a716-7831-4c76-8f2d-b99b04e33350"
CLAVILENO_ATTACK_TEMPLATE_ID = "p2-b2-08-clavileno-attack-bless-vampire-v1"
CLAVILENO_CAPABILITY = "trigger.attack.target_vampire_becomes_demon_death_token_draw"
CLAVILENO_ATTACK_OP = "p2_b2_08_clavileno_attack_bless"
CLAVILENO_ATTACK_HANDLER_ID = "choice.p2_b2_08.clavileno-attack-bless.v1"
CLAVILENO_DEATH_OP = "p2_b2_08_clavileno_demon_dies"
CLAVILENO_DEATH_HANDLER_ID = "p2.b2_08.clavileno-demon-dies.v1"
CLAVILENO_DEATH_ABILITY_ID = "granted:clavileno-demon-dies"
CLAVILENO_DEATH_SEMANTIC_KEY = "p2_b2_08:clavileno_demon_dies:v1"
CLAVILENO_DEATH_TEXT = (
    "When this creature dies, draw a card and create a tapped 4/3 white and "
    "black Vampire Demon creature token with flying."
)
CLAVILENO_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "token.creation.fixed_definition",
    "zone.draw.library_to_hand",
    "trigger.event.normalized_zone_change",
)
CLAVILENO_DEATH_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "zone.draw.library_to_hand",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

DEEPROOT_HISTORIAN_NAME = "Deeproot Historian"
DEEPROOT_HISTORIAN_ORACLE_ID = "4b8d82fe-571d-4fd6-8d0c-77b7e5ef3e23"
DEEPROOT_HISTORIAN_TEMPLATE_ID = "p2-b2-08-deeproot-historian-retrace-v1"
DEEPROOT_HISTORIAN_CAPABILITY = "casting.permission.source_graveyard_subtype_retrace"
DEEPROOT_HISTORIAN_SUBTYPES: tuple[str, ...] = ("druid", "merfolk")

P2_B2_08_CAPABILITIES: tuple[str, ...] = (
    WARP_WORLD_CAPABILITY,
    CLAVILENO_CAPABILITY,
    DEEPROOT_HISTORIAN_CAPABILITY,
)

P2_B2_08_ORACLE_IDS: dict[str, str] = {
    WARP_WORLD_NAME: WARP_WORLD_ORACLE_ID,
    CLAVILENO_NAME: CLAVILENO_ORACLE_ID,
    DEEPROOT_HISTORIAN_NAME: DEEPROOT_HISTORIAN_ORACLE_ID,
}

_CLAVILENO_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Vampire Demon",
    "colors": ("W", "B"),
    "power": "4",
    "toughness": "3",
    "keywords": ("Flying",),
})
_CLAVILENO_TOKEN_CHARACTERISTICS_DICT: dict[str, Any] = {
    "type_line": "Token Creature — Vampire Demon",
    "colors": ["W", "B"],
    "power": "4",
    "toughness": "3",
    "keywords": ["Flying"],
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _apnap_seats(sink: Any) -> tuple[str, ...]:
    """Return active seats in APNAP turn order starting with the active player."""
    order = [str(s) for s in getattr(sink, "active_seats", ())]
    if not order:
        order = [s for s, p in sink.state.players.items() if p.in_game]
    active = getattr(sink.state, "active_player", None)
    if active in order:
        idx = order.index(active)
        return tuple(order[idx:] + order[:idx])
    return tuple(order)


def _card_type_line(sink: Any, card: Any) -> str:
    """Resolve effective or printed type line for a card in any zone."""
    if card.zone == "battlefield":
        eff = sink._effective_card_data(card)
        line = eff.get("type_line")
        if line:
            return str(line)
    record = sink.card_record(card)
    if record is not None:
        if card.active_face and getattr(record, "faces", None):
            for face in record.faces:
                if face.get("name") == card.active_face and face.get("type_line"):
                    return str(face["type_line"])
        if record.type_line:
            return str(record.type_line)
    return str(getattr(card, "type_line", "") or "")


def _card_type_parts(sink: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    from ..characteristic_evaluation import type_parts

    return type_parts(_card_type_line(sink, card))


def _detach_card(sink: Any, card: Any) -> None:
    """Clear attachment links in both directions when a permanent leaves the battlefield."""
    old_parent_id = getattr(card, "attached_to", None)
    if old_parent_id:
        old_parent = sink.state.cards.get(old_parent_id)
        if old_parent is not None and card.object_id in old_parent.attachments:
            old_parent.attachments.remove(card.object_id)
        card.attached_to = None
    for child_id in list(getattr(card, "attachments", ())):
        child = sink.state.cards.get(child_id)
        if child is not None and child.attached_to == card.object_id:
            child.attached_to = None
    if hasattr(card, "attachments") and isinstance(card.attachments, list):
        card.attachments.clear()
    if isinstance(getattr(card, "annotations", None), dict):
        card.annotations.pop("attached_to", None)


def _attach_aura_to_target(aura: Any, target: Any) -> None:
    """Attach an Aura entering the battlefield to a legal permanent target."""
    aura.attached_to = target.object_id
    if aura.object_id not in target.attachments:
        target.attachments.append(aura.object_id)


def _remove_from_all_zone_lists(sink: Any, object_id: str, zone: str) -> None:
    for player in sink.state.players.values():
        zlist = player.zones.get(zone)
        if zlist is not None and object_id in zlist:
            zlist.remove(object_id)


def _remove_card_from_combat(sink: Any, card: Any) -> None:
    remover = getattr(sink, "_remove_object_from_combat", None)
    if callable(remover):
        remover(card, reason="warp_world")


def _clear_zone_object_effects(sink: Any, card: Any) -> None:
    """Expire ZONE_OBJECT continuous effects bound to a departing permanent (CR 400.7)."""
    effects = getattr(sink.state, "continuous_effects", None)
    if not isinstance(effects, list) or not effects:
        return
    kept = []
    for effect in effects:
        locked = getattr(effect, "locked_objects", ())
        duration = str(getattr(effect, "duration", ""))
        if (
            "zone_object" in duration.casefold()
            and locked
            and all(getattr(item, "object_id", None) == card.object_id for item in locked)
        ):
            continue
        kept.append(effect)
    if len(kept) != len(effects):
        sink.state.continuous_effects[:] = kept


def _card_enchant_restriction(sink: Any, aura: Any) -> str:
    record = sink.card_record(aura)
    oracle = str(getattr(record, "oracle_text", "") if record is not None else "")
    for line in oracle.splitlines():
        stripped = line.strip().casefold()
        if stripped.startswith("enchant "):
            return stripped[8:].strip()
    return "creature"


def _aura_has_legal_player_target(sink: Any, aura: Any, seat: str) -> bool:
    """Return True if ``seat`` is a legal player for an ``Enchant player`` Aura (CR 303.4f)."""
    del aura
    player = sink.state.players.get(seat)
    return player is not None and player.in_game


def _select_legal_aura_target(
    sink: Any,
    aura: Any,
    *,
    eligible_permanent_ids: set[str],
    apnap_seats: tuple[str, ...],
) -> tuple[str, str] | None:
    """Pick a legal Aura attachment target among pre-Stage-2 permanents (CR 303.4f).

    Per Scryfall 2009-10-01 ruling for Warp World: an Aura put onto the
    battlefield in Stage 2 can enchant an artifact, land, or creature already
    on the battlefield (including Stage 1 entries), but CANNOT enchant an
    enchantment being put onto the battlefield at the same time in Stage 2.
    Hexproof/shroud are ignored because Warp World does not target; protection
    is enforced via ``can_aura_legally_attach``.

    Returns ``("permanent", object_id)`` or ``("player", seat)`` or ``None``.
    """
    from ..rules.p2_aura_flicker import _has_protection_from

    restriction = _card_enchant_restriction(sink, aura)
    if restriction == "player":
        for seat in apnap_seats:
            if _aura_has_legal_player_target(sink, aura, seat):
                return ("player", seat)
        return None
    if restriction == "opponent":
        for seat in apnap_seats:
            if seat != aura.owner and _aura_has_legal_player_target(sink, aura, seat):
                return ("player", seat)
        return None

    candidates = [
        sink.state.cards[oid]
        for oid in eligible_permanent_ids
        if oid in sink.state.cards
    ]
    candidates.sort(key=lambda c: (c.controller, c.logical_object_id, c.object_id))
    for target in candidates:
        if target.object_id == aura.object_id:
            continue
        if target.zone != "battlefield" or target.phased_out:
            continue
        if _has_protection_from(sink, target, aura):
            continue
        target_types, target_subtypes, _ = _card_type_parts(sink, target)
        if restriction in ("permanent", "any permanent"):
            return ("permanent", target.object_id)
        if restriction == "creature" and "creature" in target_types:
            return ("permanent", target.object_id)
        if restriction == "artifact" and "artifact" in target_types:
            return ("permanent", target.object_id)
        if restriction == "enchantment" and "enchantment" in target_types:
            return ("permanent", target.object_id)
        if restriction == "land" and "land" in target_types:
            return ("permanent", target.object_id)
        if restriction == "planeswalker" and "planeswalker" in target_types:
            return ("permanent", target.object_id)
        if restriction == "nonland permanent" and "land" not in target_types:
            return ("permanent", target.object_id)
        if restriction == "creature or planeswalker" and ("creature" in target_types or "planeswalker" in target_types):
            return ("permanent", target.object_id)
        if restriction == "artifact or creature" and ("artifact" in target_types or "creature" in target_types):
            return ("permanent", target.object_id)
        if restriction == "artifact or enchantment" and ("artifact" in target_types or "enchantment" in target_types):
            return ("permanent", target.object_id)
        if restriction in target_types or restriction in target_subtypes:
            return ("permanent", target.object_id)
    return None


def _emit_enter_events(sink: Any, entered: list[Any], *, reason: str) -> None:
    """Dispatch normalized battlefield entry semantic events for newly entered permanents."""
    if not entered:
        return
    for card in entered:
        card_types, _, _ = _card_type_parts(sink, card)
        payload = {
            "card": card.ref,
            "object_id": card.object_id,
            "logical_object_id": card.logical_object_id,
            "controller": card.controller,
            "owner": card.owner,
            "from_zone": "library",
            "to_zone": "battlefield",
            "reason": reason,
        }
        sink._dispatch_semantic_event("permanent.enter", payload)
        if "artifact" in card_types:
            sink._dispatch_semantic_event("artifact.enter", payload)
        if "creature" in card_types:
            sink._dispatch_semantic_event("creature.enter", payload)
        if "land" in card_types:
            sink._dispatch_semantic_event("land.enter", payload)
        if "enchantment" in card_types:
            sink._dispatch_semantic_event("enchantment.enter", payload)


def _record_event_safe(sink: Any, event_type: str, payload: Mapping[str, Any]) -> None:
    recorder = getattr(sink, "_record_event", None)
    if callable(recorder):
        recorder(event_type, dict(payload))


def _next_zone_timestamp(sink: Any) -> int:
    next_ts = getattr(sink, "_next_zone_timestamp", None)
    if callable(next_ts):
        return int(next_ts())
    seq = int(getattr(sink.state, "timestamp_sequence", 0)) + 1
    setattr(sink.state, "timestamp_sequence", seq)
    return seq


def _place_permanent_on_battlefield(sink: Any, card: Any) -> None:
    """Move a revealed library card onto the battlefield under its owner's control."""
    owner = card.owner
    _remove_from_all_zone_lists(sink, card.object_id, card.zone)
    bf = sink.state.players[owner].zones.setdefault("battlefield", [])
    if card.object_id not in bf:
        bf.append(card.object_id)
    card.zone = "battlefield"
    card.controller = owner
    card.tapped = False
    card.face_down = False
    card.phased_out = False
    card.zone_change_counter += 1
    card.zone_timestamp = _next_zone_timestamp(sink)
    if hasattr(card, "summoning_sick"):
        card.summoning_sick = True


def _place_card_on_library_bottom(sink: Any, card: Any) -> None:
    """Put a revealed library card onto the bottom (index 0) of its owner's library."""
    owner = card.owner
    _remove_from_all_zone_lists(sink, card.object_id, card.zone)
    lib = sink.state.players[owner].zones.setdefault("library", [])
    lib.insert(0, card.object_id)
    card.zone = "library"
    card.controller = owner
    card.tapped = False
    card.zone_change_counter += 1
    card.zone_timestamp = _next_zone_timestamp(sink)


# ---------------------------------------------------------------------------
# 1. Warp World
# ---------------------------------------------------------------------------


def bind_warp_world_resolve(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Warp World's resolution to the resolving sorcery stack item."""
    del host
    if item.context.get("currently_resolving") is not True:
        raise ValueError("Warp World requires its current resolving spell")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class WarpWorldResolveIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Warp World intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class WarpWorldResolveHandler:
    operation: str = WARP_WORLD_OP
    handler_id: str = WARP_WORLD_HANDLER_ID
    schema_version: int = 1
    family: str = "library.shuffle_reveal_enter"
    rule_references: tuple[str, ...] = ("111.7", "303.4f", "608.2c", "701.20a", "701.20b", "903.9b")
    capability_dependencies: tuple[str, ...] = WARP_WORLD_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Warp World requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        intent = WarpWorldResolveIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_warp_world_intent(sink: Any, intent: WarpWorldResolveIntent) -> dict[str, Any]:
    """Resolve Warp World per Oracle text and Scryfall rulings (2006-10-15, 2009-10-01, 2019-05-03).

    Steps:
    1. Count all unphased battlefield permanents owned by each active player
       (tokens and commanders count; stolen permanents count for their owner).
    2. Remove owned tokens (they cease to exist and are never shuffled into libraries)
       and move owned nontoken permanents into their owners' libraries.
    3. Shuffle each active player's library via ``sink.shuffle_library`` (CR 701.20b).
    4. Each active player reveals top ``N`` cards from their library (capped by library size).
    5. Stage 1 (simultaneous): put all revealed artifact, creature, and land cards onto
       the battlefield under their owners' control.
    6. Stage 2 (simultaneous): snapshot pre-Stage-2 battlefield permanent IDs, then put all
       revealed non-Aura enchantment cards onto the battlefield under their owners' control.
       Then, in APNAP order, put each revealed Aura onto the battlefield attached to a legal
       pre-Stage-2 permanent (or player for ``Enchant player``); Auras that cannot legally
       enchant anything remain unentered and go to the bottom in step 7.
    7. Stage 3: put all remaining revealed cards (instants, sorceries, planeswalkers,
       battles, and unattachable Auras) on the bottom of their owners' libraries.
    8. Emit normalized ETB events (buffered by the engine until Warp World finishes
       resolving so triggers stack in APNAP order).
    """
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Warp World requires its current resolving stack spell")

    seats = _apnap_seats(sink)

    # 1. Count owned unphased battlefield permanents per seat (including tokens & stolen permanents).
    counts: dict[str, int] = {seat: 0 for seat in seats}
    owned_permanents: dict[str, list[Any]] = {seat: [] for seat in seats}
    for card in sorted(
        sink.state.cards.values(),
        key=lambda c: (c.owner, c.logical_object_id, c.object_id),
    ):
        if card.zone == "battlefield" and not card.phased_out and card.owner in counts:
            counts[card.owner] += 1
            owned_permanents[card.owner].append(card)

    # 2. Detach/clear combat & move permanents off battlefield (tokens vanish; cards go to owner's library).
    tokens_removed: dict[str, list[str]] = {seat: [] for seat in seats}
    shuffled_cards: dict[str, list[str]] = {seat: [] for seat in seats}
    for seat in seats:
        for card in owned_permanents[seat]:
            _detach_card(sink, card)
            _remove_card_from_combat(sink, card)
            _clear_zone_object_effects(sink, card)
            _remove_from_all_zone_lists(sink, card.object_id, "battlefield")
            if getattr(card, "is_token", False) or getattr(card, "object_kind", "card") == "token":
                card.zone = "removed"
                card.controller = card.owner
                card.zone_change_counter += 1
                card.zone_timestamp = _next_zone_timestamp(sink)
                tokens_removed[seat].append(card.ref)
            else:
                lib = sink.state.players[seat].zones.setdefault("library", [])
                lib.append(card.object_id)
                card.zone = "library"
                card.controller = seat
                card.tapped = False
                card.face_down = False
                card.zone_change_counter += 1
                card.zone_timestamp = _next_zone_timestamp(sink)
                shuffled_cards[seat].append(card.ref)

    # 3. Shuffle each active player's library (even if 0 permanents were shuffled in, CR 701.20b).
    for seat in seats:
        sink.shuffle_library(seat, reason=intent.reason, actor=intent.actor, shuffling_player=seat)

    # 4. Reveal top N cards from each active player's library (top is library[-1]).
    revealed_by_seat: dict[str, list[Any]] = {seat: [] for seat in seats}
    for seat in seats:
        lib = sink.state.players[seat].zones.get("library", [])
        n = min(counts[seat], len(lib))
        if n > 0:
            # Slice top-first order: lib[-1], lib[-2], ..., lib[-n]
            top_ids = [lib[-1 - i] for i in range(n)]
            for oid in top_ids:
                lib.remove(oid)
                card = sink.state.cards[oid]
                revealed_by_seat[seat].append(card)

    # 5. Partition revealed cards into Stage 1, Stage 2 (non-Aura / Aura), and Stage 3 (bottom).
    stage1_cards: list[Any] = []
    stage2_non_aura: list[Any] = []
    stage2_auras: list[Any] = []
    stage3_bottom: list[Any] = []

    for seat in seats:
        for card in revealed_by_seat[seat]:
            card_types, subtypes, _ = _card_type_parts(sink, card)
            if card_types & {"artifact", "creature", "land"}:
                stage1_cards.append(card)
            elif "enchantment" in card_types:
                if "aura" in subtypes:
                    stage2_auras.append(card)
                else:
                    stage2_non_aura.append(card)
            else:
                stage3_bottom.append(card)

    # Enter all Stage 1 cards simultaneously.
    for card in stage1_cards:
        _place_permanent_on_battlefield(sink, card)

    # Snapshot eligible permanent IDs BEFORE Stage 2 enchantments enter (Scryfall 2009-10-01).
    pre_stage2_permanent_ids: set[str] = {
        c.object_id
        for c in sink.state.cards.values()
        if c.zone == "battlefield" and not c.phased_out
    }

    # Enter all Stage 2 non-Aura enchantments simultaneously.
    for card in stage2_non_aura:
        _place_permanent_on_battlefield(sink, card)

    # Enter Stage 2 Auras that have a legal pre-Stage-2 attachment target.
    entered_auras: list[Any] = []
    aura_attachments: list[dict[str, str]] = []
    for aura in stage2_auras:
        choice = _select_legal_aura_target(
            sink,
            aura,
            eligible_permanent_ids=pre_stage2_permanent_ids,
            apnap_seats=seats,
        )
        if choice is None:
            stage3_bottom.append(aura)
            continue
        target_kind, target_id = choice
        _place_permanent_on_battlefield(sink, aura)
        if target_kind == "permanent":
            _attach_aura_to_target(aura, sink.state.cards[target_id])
            target_ref = sink.state.cards[target_id].ref
        else:
            aura.annotations["enchanted_player"] = target_id
            target_ref = target_id
        entered_auras.append(aura)
        aura_attachments.append({
            "aura_ref": aura.ref,
            "target_kind": target_kind,
            "target_ref": target_ref,
        })

    # 7. Put all remaining revealed cards on the bottom of their owners' libraries.
    for card in stage3_bottom:
        _place_card_on_library_bottom(sink, card)

    # 8. Emit entry events for all newly entered permanents.
    all_entered = [*stage1_cards, *stage2_non_aura, *entered_auras]
    _emit_enter_events(sink, all_entered, reason=intent.reason)

    summary = {
        "counts": dict(counts),
        "tokens_removed": {s: tuple(tokens_removed[s]) for s in seats},
        "shuffled_refs": {s: tuple(shuffled_cards[s]) for s in seats},
        "revealed_refs": {s: tuple(c.ref for c in revealed_by_seat[s]) for s in seats},
        "stage1_entered": tuple(c.ref for c in stage1_cards),
        "stage2_entered": tuple(c.ref for c in [*stage2_non_aura, *entered_auras]),
        "aura_attachments": tuple(aura_attachments),
        "bottom_refs": tuple(c.ref for c in stage3_bottom),
    }
    _record_event_safe(sink, "warp_world_resolved", summary)
    return summary


# ---------------------------------------------------------------------------
# 2. Clavileño, First of the Blessed
# ---------------------------------------------------------------------------


def clavileno_demon_dies_program() -> Any:
    """Build the trusted granted_only ``SemanticProgram`` for Clavileño's death trigger."""
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    closure = (
        load_default_capability_registry()
        .closure(CLAVILENO_DEATH_RUNTIME_DEPS, profile="commander_review")
        .to_dict()
    )
    oracle_hash = hashlib.sha256(CLAVILENO_DEATH_TEXT.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(b"").hexdigest()
    return SemanticProgram(
        key=CLAVILENO_DEATH_SEMANTIC_KEY,
        label="Clavileño Demon death trigger: draw and create 4/3 Vampire Demon",
        effects=(
            {
                "op": CLAVILENO_DEATH_OP,
                "p2_b2_08_version": 1,
                "draw": 1,
                "quantity": 1,
                "name": "Vampire Demon Token",
                "tapped": True,
                "characteristics": dict(_CLAVILENO_TOKEN_CHARACTERISTICS_DICT),
            },
        ),
        destination=None,
        requires_arbiter=False,
        oracle_id=CLAVILENO_ORACLE_ID,
        ability_id=CLAVILENO_DEATH_ABILITY_ID,
        active_zone="battlefield",
        event="creature.dies",
        event_condition={
            "field": "card",
            "op": "eq",
            "value": "$source.ref",
        },
        provenance={
            "granted_only": True,
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-08",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_23.P2Sb23ClavilenoEngineTests.test_clavileno_attack_blesses_vampire_and_death_draws_and_creates_token",
        ),
        coverage=("p2-b2-08", "cr-603-handling-triggered-abilities", "ability_fragments_v1"),
        capability_dependencies=CLAVILENO_DEATH_RUNTIME_DEPS,
        capability_closure=closure,
        trust_level="trusted",
    )


def ensure_clavileno_demon_dies_program(semantics: Any) -> str:
    """Idempotently register Clavileño's granted death-trigger ``SemanticProgram``."""
    if semantics.get(CLAVILENO_DEATH_SEMANTIC_KEY) is None:
        semantics.put(clavileno_demon_dies_program())
    return CLAVILENO_DEATH_SEMANTIC_KEY


def bind_clavileno_attack(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Clavileño's ``Whenever you attack`` trigger to the attacking Vampires that aren't Demons."""
    del raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Clavileño attack trigger requires a resolving triggered ability")
    if item.context.get("event") != "player.attacks":
        raise ValueError("Clavileño attack trigger requires a player.attacks occurrence")
    attacker_refs = item.context.get("attacker_refs")
    if attacker_refs is None:
        from ..combat_relationship_state import current_attacker

        refs = [
            card.ref
            for card in host.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == item.controller
            and current_attacker(host.state.combat, card)
        ]
    else:
        refs = [str(ref) for ref in attacker_refs if isinstance(ref, str) and ref.strip()]
    return {
        "op": CLAVILENO_ATTACK_OP,
        "p2_b2_08_version": 1,
        "player": item.controller,
        "attacker_refs": sorted(set(refs)),
    }


@dataclass(frozen=True, slots=True)
class ClavilenoGrantIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Clavileño grant intent requires nonempty identities")


def _next_effect_timestamp(sink: Any) -> int:
    seq = int(getattr(sink.state, "continuous_effect_sequence", 0)) + 1
    setattr(sink.state, "continuous_effect_sequence", seq)
    return seq


def execute_clavileno_grant_intent(sink: Any, intent: ClavilenoGrantIntent) -> str | None:
    """Grant Demon subtype (Layer 4) and death trigger (Layer 6) to the chosen Vampire (CR 613.1d/f)."""
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..object_predicate import ObjectQuerySpec
    from ..rules.entry_subtype_grants import commit_entry_effects, entry_clock

    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.phased_out
        or target.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    card_types, subtypes, _ = _card_type_parts(sink, target)
    if "creature" not in card_types or "vampire" not in subtypes or "demon" in subtypes:
        # Target became illegal before resolution (CR 608.2b).
        return None

    semantic_key = ensure_clavileno_demon_dies_program(sink.semantics)
    ts = entry_clock(sink, target) + 1
    locked = (ContinuousObjectIdentity(target.object_id, target.logical_object_id),)
    grant_spec = GrantedTriggeredAbilitySpec(
        ability_id=CLAVILENO_DEATH_ABILITY_ID,
        semantic_key=semantic_key,
        event="creature.dies",
        label=CLAVILENO_DEATH_TEXT,
    )
    layer4_effect = ContinuousEffect(
        effect_id=f"clavileno:demon-type:{intent.stack_ref}:{target.logical_object_id}:{ts}",
        source_id=intent.stack_ref,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=ts,
        operations=(ContinuousOperation("add_types", ("Demon",), field="subtypes"),),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=locked,
    )
    layer6_effect = ContinuousEffect(
        effect_id=f"clavileno:death-trigger:{intent.stack_ref}:{target.logical_object_id}:{ts + 1}",
        source_id=intent.stack_ref,
        layer=Layer.ABILITY,
        sublayer="6",
        timestamp=ts + 1,
        operations=(
            ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(grant_spec)),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=locked,
    )
    commit_entry_effects(sink, (layer4_effect, layer6_effect))
    return target.ref


@dataclass(frozen=True, slots=True)
class ClavilenoDemonDiesIntent:
    actor: str
    stack_ref: str
    draw: int
    quantity: int
    name: str
    tapped: bool
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Clavileño death intent requires nonempty identities")
        if type(self.draw) is not int or self.draw < 0:
            raise SemanticNodeError("Clavileño draw count must be a non-negative integer")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Clavileño token quantity must be a positive integer")


@dataclass(frozen=True, slots=True)
class ClavilenoDemonDiesHandler:
    operation: str = CLAVILENO_DEATH_OP
    handler_id: str = CLAVILENO_DEATH_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "603.2", "700.4")
    capability_dependencies: tuple[str, ...] = CLAVILENO_DEATH_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Clavileño death trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        draw = effect.get("draw", 1)
        quantity = effect.get("quantity", 1)
        if type(draw) is not int or draw < 0:
            raise SemanticNodeError("Clavileño draw count must be a non-negative integer")
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Clavileño token quantity must be a positive integer")
        name = str(effect.get("name") or "Vampire Demon Token")
        tapped = bool(effect.get("tapped", True))
        raw_chars = effect.get("characteristics")
        chars = (
            FrozenMap(dict(raw_chars))
            if isinstance(raw_chars, Mapping)
            else _CLAVILENO_TOKEN_CHARACTERISTICS
        )
        intent = ClavilenoDemonDiesIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            draw=draw,
            quantity=quantity,
            name=name,
            tapped=tapped,
            characteristics=chars,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_clavileno_demon_dies_intent(
    sink: Any,
    intent: ClavilenoDemonDiesIntent,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Draw a card and create a tapped 4/3 white and black Vampire Demon creature token with flying."""
    from ..replacement.immutable import thaw_value
    from ..token_creation import create_tokens

    drawn: list[str] = []
    if intent.draw > 0:
        drawn = list(sink.draw(intent.actor, intent.draw, reason=intent.reason))
    created = tuple(
        create_tokens(
            sink,
            intent.actor,
            name=intent.name,
            quantity=intent.quantity,
            tapped=intent.tapped,
            characteristics=thaw_value(intent.characteristics),
            reason=intent.reason,
        )
    )
    return tuple(drawn), created


# ---------------------------------------------------------------------------
# 3. Deeproot Historian helper
# ---------------------------------------------------------------------------


def deeproot_historian_retrace_grant() -> Any:
    """Return the canonical ``TurnCastGrantSpec`` for Deeproot Historian."""
    from ..rules.turn_cast_grant_model import subtype_graveyard_retrace_grant

    return subtype_graveyard_retrace_grant(DEEPROOT_HISTORIAN_SUBTYPES)


# ---------------------------------------------------------------------------
# Unified intent dispatch & binder exports
# ---------------------------------------------------------------------------

P2_B2_08_OPS = frozenset({WARP_WORLD_OP, CLAVILENO_ATTACK_OP})
P2_B2_08_HANDLERS = (WarpWorldResolveHandler(), ClavilenoDemonDiesHandler())
P2_B2_08_INTENT_TYPES = (
    WarpWorldResolveIntent,
    ClavilenoGrantIntent,
    ClavilenoDemonDiesIntent,
)


def bind_p2_b2_08_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == WARP_WORLD_OP:
        return bind_warp_world_resolve(host, item, raw_effect)
    if op == CLAVILENO_ATTACK_OP:
        return bind_clavileno_attack(host, item, raw_effect)
    return None


def execute_p2_b2_08_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, WarpWorldResolveIntent):
        return intent.actor, execute_warp_world_intent(sink, intent)
    if isinstance(intent, ClavilenoGrantIntent):
        return intent.actor, execute_clavileno_grant_intent(sink, intent)
    if isinstance(intent, ClavilenoDemonDiesIntent):
        return intent.actor, execute_clavileno_demon_dies_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_08 intent {type(intent).__name__}")


__all__ = [
    "CLAVILENO_ATTACK_HANDLER_ID",
    "CLAVILENO_ATTACK_OP",
    "CLAVILENO_ATTACK_TEMPLATE_ID",
    "CLAVILENO_CAPABILITY",
    "CLAVILENO_DEATH_ABILITY_ID",
    "CLAVILENO_DEATH_HANDLER_ID",
    "CLAVILENO_DEATH_OP",
    "CLAVILENO_DEATH_RUNTIME_DEPS",
    "CLAVILENO_DEATH_SEMANTIC_KEY",
    "CLAVILENO_DEATH_TEXT",
    "CLAVILENO_NAME",
    "CLAVILENO_ORACLE_ID",
    "CLAVILENO_RUNTIME_DEPS",
    "ClavilenoDemonDiesHandler",
    "ClavilenoDemonDiesIntent",
    "ClavilenoGrantIntent",
    "DEEPROOT_HISTORIAN_CAPABILITY",
    "DEEPROOT_HISTORIAN_NAME",
    "DEEPROOT_HISTORIAN_ORACLE_ID",
    "DEEPROOT_HISTORIAN_SUBTYPES",
    "DEEPROOT_HISTORIAN_TEMPLATE_ID",
    "P2_B2_08_CAPABILITIES",
    "P2_B2_08_HANDLERS",
    "P2_B2_08_INTENT_TYPES",
    "P2_B2_08_OPS",
    "P2_B2_08_ORACLE_IDS",
    "WARP_WORLD_CAPABILITY",
    "WARP_WORLD_HANDLER_ID",
    "WARP_WORLD_NAME",
    "WARP_WORLD_OP",
    "WARP_WORLD_ORACLE_ID",
    "WARP_WORLD_RUNTIME_DEPS",
    "WARP_WORLD_TEMPLATE_ID",
    "WarpWorldResolveHandler",
    "WarpWorldResolveIntent",
    "bind_clavileno_attack",
    "bind_p2_b2_08_effect",
    "bind_warp_world_resolve",
    "clavileno_demon_dies_program",
    "deeproot_historian_retrace_grant",
    "ensure_clavileno_demon_dies_program",
    "execute_clavileno_demon_dies_intent",
    "execute_clavileno_grant_intent",
    "execute_p2_b2_08_intent",
    "execute_warp_world_intent",
]
