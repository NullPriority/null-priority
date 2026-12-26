"""Version and authority identifiers for the inherent rad ability."""

from collections.abc import Mapping


RAD_COUNTER = "rad"
RADIATION_CAUSE = "radiation"
RAD_VERSION_FIELD = "rad_trigger_version"
RAD_TRIGGER_VERSION = 1
RAD_EFFECT_FIELD = "inherent_rad"
RAD_PRODUCER_FIELD = "rad_producer_version"
RAD_CAPABILITY = "variant.rad.inherent_resolution"
ENTRY_RAD_CHOICE_FIELD = "entry_tapped_rad_choice"
ENTRY_RAD_COUNTER_CHILD = "entry_player_rad_counter"
ENTRY_RAD_CHOICE_HANDLER = "replacement.zone.entry-tapped-rad.v1"
ENTRY_RAD_CHOICE_CAPABILITY = "zone.entry.optional_tapped_rad_counters"
ENTRY_RAD_CHOICE_DEPENDENCIES = (
    ENTRY_RAD_CHOICE_CAPABILITY, "zone.entry.tapped_state", "counter.producer.fixed_player_effect",
    RAD_CAPABILITY, "zone.change.destination_replacement",
)

EQUIPPED_CAST_RAD = "trigger.attack.equipped_defending_player_cast_rad"
ARM_CAST_RAD = "p2_b1_17_nuka_nuke_arm_rad_watch"
GRANT_CAST_RAD = "p2_b1_17_nuka_nuke_grant_rad"
CAST_RAD_DEPENDENCIES = (
    "variant.rad.inherent_resolution",
    "counter.producer.fixed_player_effect",
    "counter.placement.quantity_replacement",
    "trigger.placement.apnap",
    "trigger.event.normalized_public_action",
    "trigger.event.normalized_spell_cast",
    "attachment.reference.current_or_lki",
)


def equipped_attack_defender(host, item):
    """Follow the attacker's own current or last combat edge (CR 508.5, 508.7)."""
    from .attachment_references import AttachmentReferenceKind, SourceAttachmentSnapshot
    from .combat_relationship_state import consistent_attack_recipient, current_attacker, sealed_attack_recipient

    context = item.context
    snapshot = SourceAttachmentSnapshot.from_dict(context.get("source_attachment_snapshot"))
    attacker = snapshot.attached_object
    if (snapshot.relation is not AttachmentReferenceKind.EQUIPPED
            or snapshot.source.object_id != item.source_object_id
            or snapshot.source.logical_object_id != context.get("source_logical_object_id")
            or attacker is None or attacker.reference != context.get("card")):
        raise ValueError("Attack trigger lost its original equipment or attacker identity")
    combat = host.state.combat
    oid = attacker.object_id
    card = host.state.cards.get(oid)
    previous = combat.last_attacks.get(oid)
    if card is not None and card.logical_object_id == attacker.logical_object_id and current_attacker(combat, card):
        edge = combat.attack_target_context.get(oid)
        if not sealed_attack_recipient(host, oid, card.attacking, edge):
            raise ValueError("Current attack recipient is inconsistent")
        player = edge["defending_player"]
    elif previous is not None and previous.get("attacker") == attacker.logical_object_id:
        if not consistent_attack_recipient(oid, previous.get("target"), previous):
            raise ValueError("Last attack recipient is inconsistent")
        player = previous["defending_player"]
    else:
        # Combat may have ended. Never adopt a new incarnation's assignment.
        player = context.get("defending_player")
    if type(player) is not str or player not in host.state.players:
        raise ValueError("Unknown defending player")
    return player



def entry_rad_choice_descriptor():
    return {
        "handler_id": ENTRY_RAD_CHOICE_HANDLER, "schema_version": 1, "event": "zone.change",
        "source_relation": "affected_object", "subject": {"types_all": ["land"]}, "amount": 2,
    }


def rad_trigger_version(value: object) -> int | None:
    if value is not None and (type(value) is not int or value != RAD_TRIGGER_VERSION):
        raise ValueError("Unsupported inherent rad trigger version")
    return value


def read_rad_trigger_version(data: Mapping) -> int | None:
    if RAD_VERSION_FIELD not in data:
        return None
    version = data[RAD_VERSION_FIELD]
    if version is None:
        raise ValueError("Unsupported inherent rad trigger version")
    return rad_trigger_version(version)


def rad_player_counter_effect(effect: Mapping) -> bool:
    name = effect.get("counter")
    return (
        effect.get("op") == "place_player_counters"
        and isinstance(name, str)
        and " ".join(name.casefold().split()) == RAD_COUNTER
    )


def versioned_rad_player_counter_effect(effect: Mapping) -> bool:
    if RAD_PRODUCER_FIELD not in effect:
        return False
    version = effect[RAD_PRODUCER_FIELD]
    if type(version) is not int or version != RAD_TRIGGER_VERSION or not rad_player_counter_effect(effect):
        raise ValueError("A rad producer needs its exact player-counter descriptor")
    return True


def fixed_each_player_rad_batch(effect: Mapping) -> bool:
    return (
        set(effect) == {"op", "subjects", "counter", "amount", "source", RAD_PRODUCER_FIELD}
        and effect["op"] == "place_player_counters" and effect["counter"] == RAD_COUNTER
        and effect["subjects"] == "each-player" and effect["source"] == "$source"
        and type(effect[RAD_PRODUCER_FIELD]) is int and effect[RAD_PRODUCER_FIELD] == RAD_TRIGGER_VERSION
    )


def defending_player_rad_effect(count: int) -> dict[str, object]:
    if type(count) is not int or count <= 0:
        raise ValueError("Defending-player rad counter amount must be a positive integer")
    return {
        "op": "place_player_counters",
        "subjects": "target",
        "counter": RAD_COUNTER,
        "amount": count,
        "source": "$source",
        "target": "$context.defending_player",
        RAD_PRODUCER_FIELD: RAD_TRIGGER_VERSION,
    }


def is_defending_player_rad_effect(effect: Mapping) -> bool:
    amount = effect.get("amount")
    return (
        type(amount) is int and amount > 0
        and dict(effect) == defending_player_rad_effect(amount)
    )


TOTAL_RAD_COUNTERS_FIELD = "total_rad_counters_version"
TOTAL_RAD_COUNTERS_VERSION = 1
TOTAL_RAD_COUNTERS_CAPABILITY = "saga.chapter.tokens_equal_total_player_rad_counters"
ZOMBIE_MUTANT_TOKEN_NAME = "Zombie Mutant"


def total_rad_counters_for_state(state: object) -> int:
    """Count total rad counters among all players still in the game (CR 107.1b, 729.1)."""
    players = getattr(state, "players", {})
    total = 0
    for player in players.values():
        if not getattr(player, "in_game", True) or getattr(player, "eliminated", False):
            continue
        counters = getattr(player, "counters", None)
        if isinstance(counters, Mapping):
            amount = counters.get(RAD_COUNTER, 0)
            if type(amount) is int and amount > 0:
                total += amount
    return total


def vault_12_chapter_2_token_effect(*, controller: str = "$controller") -> dict[str, object]:
    """Return the canonical dynamic create_token effect for Vault 12 chapter II."""
    return {
        "op": "create_token",
        "controller": controller,
        "quantity": 0,
        "name": ZOMBIE_MUTANT_TOKEN_NAME,
        "characteristics": {
            "type_line": "Token Creature — Zombie Mutant",
            "colors": ["B"],
            "power": "2",
            "toughness": "2",
            "keywords": [],
        },
        TOTAL_RAD_COUNTERS_FIELD: TOTAL_RAD_COUNTERS_VERSION,
    }


def validate_vault_12_chapter_2_token_effect(effect: Mapping, *, actor: str = "$controller") -> None:
    """Validate the closed versioned Vault 12 chapter II token effect shape."""
    version = effect.get(TOTAL_RAD_COUNTERS_FIELD)
    if type(version) is not int or version != TOTAL_RAD_COUNTERS_VERSION:
        raise ValueError("Unsupported total rad counter token version")
    material = {
        key: value
        for key, value in effect.items()
        if key not in {"_runtime_source", "_replacement_selections", "reason"}
    }
    expected = vault_12_chapter_2_token_effect(controller=actor)
    if material != expected:
        raise ValueError("Total rad counter token effect requires the exact Zombie Mutant definition")


RAD_TWO_OR_PROLIFERATE_OP = "rad_two_or_proliferate"
RAD_TWO_OR_PROLIFERATE_FIELD = "rad_or_proliferate_version"
RAD_TWO_OR_PROLIFERATE_VERSION = 1
RAD_TWO_OR_PROLIFERATE_CAPABILITY = "trigger.combat_damage.player_rad_two_or_proliferate"


def rad_two_or_proliferate_effect(*, player: str = "$context.player", amount: int = 2) -> dict[str, object]:
    """Return the canonical conditional rad-or-proliferate effect (Vexing Radgull)."""
    if type(amount) is not int or amount <= 0:
        raise ValueError("Rad counter amount must be a positive integer")
    if type(player) is not str or not player:
        raise ValueError("Rad-or-proliferate player reference must be a non-empty string")
    return {
        "op": RAD_TWO_OR_PROLIFERATE_OP,
        "player": player,
        "amount": amount,
        RAD_TWO_OR_PROLIFERATE_FIELD: RAD_TWO_OR_PROLIFERATE_VERSION,
    }


def validate_rad_two_or_proliferate_effect(
    effect: Mapping,
    *,
    resolved_player: str | None = None,
) -> tuple[str, int]:
    """Validate the closed versioned rad-or-proliferate effect descriptor."""
    expected_keys = {"op", "player", "amount", RAD_TWO_OR_PROLIFERATE_FIELD}
    material = {
        key: value
        for key, value in effect.items()
        if key not in {"_runtime_source", "_replacement_selections", "reason"}
    }
    if set(material) != expected_keys:
        raise ValueError("rad_two_or_proliferate has a closed field set")
    if material["op"] != RAD_TWO_OR_PROLIFERATE_OP:
        raise ValueError("Unexpected op for rad_two_or_proliferate")
    version = material[RAD_TWO_OR_PROLIFERATE_FIELD]
    if type(version) is not int or version != RAD_TWO_OR_PROLIFERATE_VERSION:
        raise ValueError("Unsupported rad_two_or_proliferate version")
    amount = material["amount"]
    if type(amount) is not int or amount <= 0:
        raise ValueError("rad_two_or_proliferate amount must be a positive integer")
    player = material["player"]
    if type(player) is not str or not player:
        raise ValueError("rad_two_or_proliferate player must be a non-empty string")
    if resolved_player is not None and player != resolved_player:
        raise ValueError("rad_two_or_proliferate player mismatch")
    return player, amount
