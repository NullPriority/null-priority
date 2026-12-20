"""Runtime handler for Vault 101: Birthday Party chapters II and III.

Oracle text:
"II, III — You may put an Aura or Equipment card from your hand or graveyard
onto the battlefield. If an Equipment is put onto the battlefield this way,
you may attach it to a creature you control."

Rules (CR 303.4f, 701.3a, 714.2b, 714.3b, Scryfall ruling 2024-03-08):
- Optional: player may decline (put nothing onto the battlefield).
- Only an Aura (Enchantment — Aura) or Equipment (Artifact — Equipment) card
  owned by ``controller`` in ``controller``'s hand or graveyard may be chosen.
- An Aura entering this way does NOT target (bypasses hexproof/shroud), must
  legally attach to a permanent on the battlefield obeying its enchant
  restriction and protection, and CANNOT be chosen if no legal host exists.
- An Equipment entering this way may optionally be attached to a creature
  controlled by ``controller`` (cannot attach to an opponent's creature).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..errors import GameRuleError
from .rdup_2_common import clean_effect

OPERATION = "vault_101_aura_or_equipment_entry"
APPLY_FIELD = "vault_101_apply_entry"
VERSION = 1
CAPABILITY = "saga.chapter.optional_put_aura_or_equipment_from_hand_or_graveyard"
MECHANIC = "vault-101-birthday-party-chapter"
SEARCH_ZONES = ("hand", "graveyard")
DEPENDENCIES = (
    CAPABILITY,
    "attachment.action.controlled_aura_or_equipment",
    "attachment.aura.simple_object",
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)


def chapter_clause_body() -> str:
    return (
        "you may put an aura or equipment card from your hand or graveyard onto the battlefield. "
        "if an equipment is put onto the battlefield this way, you may attach it to a creature you control."
    )


def chapter_effect(player: str = "$controller") -> dict[str, Any]:
    return {"op": OPERATION, "schema_version": VERSION, "player": player}


def matches_chapter_body(body: str) -> bool:
    return " ".join(body.split()).casefold() == chapter_clause_body()


def _is_aura_or_equipment(host: Any, card: Any) -> tuple[bool, bool]:
    data = host._effective_card_data(card)
    types, subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
    return (
        "enchantment" in types and "aura" in subtypes,
        "artifact" in types and "equipment" in subtypes,
    )


def _find_card_by_ref(host: Any, ref: str, *, zones: tuple[str, ...] | None = None) -> Any | None:
    for card in host.state.cards.values():
        if card.ref == ref and (zones is None or card.zone in zones):
            return card
    return None


def _legal_aura_host_refs(host: Any, aura_card: Any, *, controller: str) -> tuple[str, ...]:
    """Return all battlefield permanents ``aura_card`` can legally enchant (no targeting!)."""
    from ..aura import legal_aura_target_refs

    spec = host._compiled_enchant_spec(aura_card)
    if spec is not None:
        return tuple(
            sorted(
                legal_aura_target_refs(
                    host,
                    aura_card,
                    spec,
                    controller=controller,
                    as_target=False,
                )
            )
        )
    data = host._effective_card_data(aura_card)
    # Fallback strictly to non-phased creature check obeying protection (hexproof/shroud ignored).
    refs: list[str] = []
    for perm in host.state.cards.values():
        if perm.zone != "battlefield" or perm.phased_out:
            continue
        perm_data = host._effective_card_data(perm)
        types, _sub, _sup = host._type_parts(str(perm_data.get("type_line") or ""))
        if "creature" not in types:
            continue
        protected = {str(x).casefold() for x in perm_data.get("protection_from", ())}
        aura_colors = {str(x).casefold() for x in data.get("colors", ())}
        color_names = {"w": "white", "u": "blue", "b": "black", "r": "red", "g": "green"}
        expanded = {color_names.get(c, c) for c in aura_colors}
        if "enchantment" in protected or "aura" in protected or (expanded & protected):
            continue
        refs.append(perm.ref)
    return tuple(sorted(refs))


def apply_vault_101_entry(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Commit one Vault 101 chapter II/III Aura or Equipment entry."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..effect_runtime.controlled_attachment_batch import commit_legal_object_attachment

    del operation
    clean = clean_effect(effect)
    allowed = {
        "op",
        APPLY_FIELD,
        "player",
        "card",
        "origin",
        "logical_object_id",
        "attach_to",
    }
    if (
        set(clean) - allowed
        or clean.get("op") != "move"
        or type(clean.get(APPLY_FIELD)) is not int
        or clean.get(APPLY_FIELD) != VERSION
        or clean.get("player") != actor
    ):
        raise GameRuleError("Vault 101 entry instruction is malformed")
    if actor not in host.active_seats:
        raise GameRuleError("Vault 101 requires an active controller")

    card_ref = clean.get("card")
    if card_ref is None:
        return {"put_onto_battlefield": False, "card_ref": None, "attached_to": None, "targeted": False}
    if type(card_ref) is not str or not card_ref:
        raise GameRuleError("Vault 101 chosen card ref must be a non-empty string")
    origin = clean.get("origin")
    if origin not in SEARCH_ZONES:
        raise GameRuleError(f"Vault 101 card must come from hand or graveyard, got {origin!r}")
    attach_to_ref = clean.get("attach_to")
    if attach_to_ref is not None and (type(attach_to_ref) is not str or not attach_to_ref):
        raise GameRuleError("Vault 101 attach_to ref must be a non-empty string or None")

    chosen = _find_card_by_ref(host, card_ref, zones=(origin,))
    if chosen is None or chosen.owner != actor:
        raise GameRuleError(f"Card {card_ref!r} is not in {actor}'s {origin}")
    expected_identity = clean.get("logical_object_id")
    if expected_identity is not None and chosen.logical_object_id != expected_identity:
        raise GameRuleError(f"Card {card_ref!r} changed identity before Vault 101 resolved")

    is_aura, is_equipment = _is_aura_or_equipment(host, chosen)
    if not is_aura and not is_equipment:
        raise GameRuleError(f"Card {card_ref!r} must be an Aura or Equipment card")

    owner_transitions = ZoneTransitionOwner(host)

    if is_aura:
        legal_hosts = _legal_aura_host_refs(host, chosen, controller=actor)
        if not legal_hosts:
            raise GameRuleError(
                f"Aura {card_ref!r} cannot legally be attached to anything on the battlefield; "
                "you cannot choose to put it onto the battlefield"
            )
        if attach_to_ref is None or attach_to_ref not in legal_hosts:
            raise GameRuleError(
                f"Aura {card_ref!r} must be attached to a legal permanent on entry (got {attach_to_ref!r})"
            )
        owner_transitions.move_card(
            chosen.object_id,
            "battlefield",
            controller=actor,
            putting_player=actor,
            aura_target_ref=attach_to_ref,
            reason=reason or "Vault 101: Birthday Party Aura entry",
            semantic_events=True,
        )
        after = host.state.cards.get(chosen.object_id)
        attached_host_ref = None
        if after is not None and after.zone == "battlefield" and after.attached_to:
            host_obj = host.state.cards.get(after.attached_to)
            attached_host_ref = host_obj.ref if host_obj is not None else None
        return {
            "put_onto_battlefield": after is not None and after.zone == "battlefield",
            "card_ref": after.ref if after is not None else None,
            "attached_to": attached_host_ref,
            "from_zone": origin,
            "targeted": False,
            "card_kind": "aura",
        }

    # Equipment branch: validate attach target before moving so invalid requests fail atomically!
    host_creature = None
    if attach_to_ref is not None:
        host_creature = _find_card_by_ref(host, attach_to_ref, zones=("battlefield",))
        if host_creature is None or host_creature.phased_out:
            raise GameRuleError(f"Equipment attach target {attach_to_ref!r} is not on the battlefield")
        if host_creature.controller != actor:
            raise GameRuleError("Vault 101 can only attach an entering Equipment to a creature you control")
        hdata = host._effective_card_data(host_creature)
        htypes, _hsub, _hsup = host._type_parts(str(hdata.get("type_line") or ""))
        if "creature" not in htypes:
            raise GameRuleError("Vault 101 can only attach an entering Equipment to a creature")

    owner_transitions.move_card(
        chosen.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        reason=reason or "Vault 101: Birthday Party Equipment entry",
        semantic_events=True,
    )
    after = host.state.cards.get(chosen.object_id)
    attached_host_ref = None
    if after is not None and after.zone == "battlefield" and host_creature is not None:
        if host_creature.zone == "battlefield" and not host_creature.phased_out and host_creature.controller == actor:
            attached_host_ref = commit_legal_object_attachment(
                host,
                actor,
                after,
                host_creature,
                "equipment",
                reason or "Vault 101: Birthday Party Equipment attach",
                legacy_equipment_shape=True,
            )
    return {
        "put_onto_battlefield": after is not None and after.zone == "battlefield",
        "card_ref": after.ref if after is not None else None,
        "attached_to": attached_host_ref,
        "from_zone": origin,
        "targeted": False,
        "card_kind": "equipment",
    }
