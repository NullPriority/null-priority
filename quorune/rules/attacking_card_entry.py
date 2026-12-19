from __future__ import annotations

"""Closed selected-card entry and its independently chosen combat recipient."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from ..errors import GameRuleError


ATTACKING_CARD_ENTRY_CAPABILITY = "combat.entry.selected_card_attacking"
ATTACKING_HAND_ENTRY_VERSION = 3
ATTACKING_HAND_RETURN_VERSION = 6
ATTACKING_HAND_RETURN_DEPENDENCIES = (
    "trigger.delayed.fixed_object_action", "trigger.placement.apnap", "permanent.return.owner_hand",
)
SOURCE_GRAVEYARD_ATTACKING_ENTRY_MECHANIC = "source-graveyard-attacking-entry"
SOURCE_GRAVEYARD_IDENTITY = "$context.source_logical_object_id"
GRANT_VAMPIRE_EXILE_FIELD = "granted_no_legendary_vampire_exile"
_MOVE_FIELDS = {"op", "card", "from", "destination", "controller", "tapped", "attacking_entry"}
_RUNTIME_FIELDS = {"_replacement_selections", "_runtime_source", "_aura_target_ref"}


@dataclass(frozen=True, slots=True)
class AttackingEntryRecipient:
    reference: str
    logical_object_id: str | None

    def __post_init__(self):
        if type(self.reference) is not str or not self.reference:
            raise ValueError("An attacking entry requires a defending recipient reference")
        if self.logical_object_id is not None and (type(self.logical_object_id) is not str or not self.logical_object_id):
            raise ValueError("A permanent defending recipient requires its logical identity")

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"reference", "logical_object_id"}:
            raise ValueError("An attacking entry recipient has closed identity fields")
        return cls(**value)


class DelayedAttackingHandReturn:
    """A delayed return of the committed creature without an entry modifier."""

    __slots__ = ()
    departure = "bounce"
    end_step = "next"

    def to_dict(self):
        return {"departure": self.departure, "end_step": self.end_step}

    @classmethod
    def from_dict(cls, payload):
        result = cls()
        if not isinstance(payload, Mapping) or dict(payload) != result.to_dict():
            raise ValueError("An attacking hand return requires its exact next-end-step bounce")
        return result


def decode_hand_attacking_entry(effect):
    version = effect.get("schema_version")
    valid_versions = (ATTACKING_HAND_ENTRY_VERSION, ATTACKING_HAND_RETURN_VERSION)
    if "attacking_entry" not in effect and version not in valid_versions:
        return False
    if (type(version) is not int or version not in valid_versions
            or effect.get("attacking_entry") is not True or effect.get("tapped") is not True
            or ("followup" in effect) != (version == ATTACKING_HAND_RETURN_VERSION)):
        raise ValueError("An attacking hand entry requires its complete tapped versioned instruction")
    if version == ATTACKING_HAND_RETURN_VERSION:
        DelayedAttackingHandReturn.from_dict(effect["followup"])
    validate_attacking_hand_query(effect.get("query"))
    return True


def validate_attacking_hand_query(query):
    from ..hand_entry_queries import decode_hand_entry_queries

    if not all("creature" in spec.types_all for spec in decode_hand_entry_queries(query)):
        raise ValueError("A private attacking entry must select a creature card")


def merge_attacking_recipients(*instructions, token_refs=False):
    """CR 508.4e. None adds an attack instruction without a restriction."""
    fixed = None
    for recipient in instructions:
        if recipient is None:
            continue
        valid = (type(recipient) is str and bool(recipient) if token_refs
                 else isinstance(recipient, AttackingEntryRecipient))
        if not valid:
            raise ValueError("Expected a typed attacking recipient")
        if fixed is not None and recipient != fixed:
            raise ValueError("Incompatible fixed attack recipients")
        fixed = recipient
    return fixed


def existing_attacker_choice(card, *instructions):
    """Bind a runtime instruction to the current battlefield incarnation."""
    return attacking_entry_choice({"op": "move", "from": "battlefield",
        "destination": "battlefield", "controller": card.controller,
        "card": card.object_id, "existing_identity": card.logical_object_id}, *instructions)


def reselect_attacker_choice(card, *, effect_controller):
    """Runtime-only choice. Bind both the deciding seat and the attacking seat."""
    choice = existing_attacker_choice(card)
    choice["player"] = effect_controller
    choice["attacking_card_entry"]["reselector"] = effect_controller
    validate_attacking_entry_choice(choice, actor=effect_controller)
    return choice


def attacking_entry_choice(move, *instructions):
    prior = move.get("attacking_entry", {"schema_version": 1})
    fixed = merge_attacking_recipients(fixed_attacking_recipient(prior), *instructions)
    entry = {"schema_version": 1}
    if fixed is not None:
        entry["fixed"] = fixed.to_dict()
    return {"op": "choose_option", "player": move["controller"],
        "attacking_card_entry": {**move, "attacking_entry": entry}}


def fixed_attacking_recipient(entry):
    if (not isinstance(entry, Mapping) or set(entry) - {"schema_version", "fixed"}
            or type(entry.get("schema_version")) is not int or entry["schema_version"] != 1):
        raise ValueError("Malformed attacking instruction")
    return AttackingEntryRecipient.from_dict(entry["fixed"]) if "fixed" in entry else None


def _validated_recipient(entry, *, selected, compiled):
    if not selected and not compiled:
        return fixed_attacking_recipient(entry)
    if (not isinstance(entry, Mapping) or set(entry) != ({"schema_version", "recipient"} if selected else {"schema_version"})
        or type(entry["schema_version"]) is not int or entry["schema_version"] != 1):
        raise ValueError("Attacking entry requires its closed version-one destination")
    if selected and entry["recipient"] is not None:
        return AttackingEntryRecipient.from_dict(entry["recipient"])
    return None


def validate_attacking_entry_move(move, *, actor, compiled=False, selected=False):
    if not isinstance(move, Mapping):
        raise ValueError("Attacking entry requires a closed move")
    origin = move.get("from")
    if origin == "battlefield" and not compiled:
        fields = (_MOVE_FIELDS - {"tapped"}) | {"existing_identity"}
        if "reselector" in move:
            fields |= {"reselector"}
            if type(actor) is not str or not actor or move["reselector"] != actor:
                raise ValueError("Attack reselection requires the deciding controller")
            if not selected and fixed_attacking_recipient(move.get("attacking_entry")) is not None:
                raise ValueError("Reselection requires an open choice")
        elif move.get("controller") != actor:
            raise ValueError("An existing creature chooses through its controller")
        allowed = fields | {"_runtime_source"} if selected else fields
        if (not fields <= set(move) <= allowed or move["op"] != "move"
                or move["destination"] != origin
                or any(type(move[key]) is not str or not move[key]
                       for key in ("card", "controller", "existing_identity"))):
            raise ValueError("Existing attacker requires a bound battlefield creature")
        return _validated_recipient(move["attacking_entry"], selected=selected, compiled=compiled)
    source_bound = "source_identity" in move
    fields = _MOVE_FIELDS
    if source_bound:
        fields = fields | {"source_identity"}
        if "entry_counter" in move:
            fields = fields | {"entry_counter", "entry_source"}
    elif not compiled and origin == "hand":
        fields = fields | {"hand_entry_query", "expected_object_identity"}
        if type(move.get("schema_version")) is int and move["schema_version"] == ATTACKING_HAND_RETURN_VERSION:
            fields |= {"schema_version", "followup"}
            DelayedAttackingHandReturn.from_dict(move.get("followup"))
    elif not compiled and origin == "graveyard" and move.get("card") is not None:
        fields = fields | {"target_snapshot"}
    if GRANT_VAMPIRE_EXILE_FIELD in move:
        if origin != "graveyard" or source_bound:
            raise ValueError("Granted exile trigger requires a targeted graveyard attacking entry")
        from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_from_dict
        from ..state_trigger_model import STATE_TRIGGER_EVENT

        grant = ability_fragment_from_dict(move[GRANT_VAMPIRE_EXILE_FIELD])
        if not isinstance(grant, GrantedTriggeredAbilitySpec) or grant.event != STATE_TRIGGER_EVENT:
            raise ValueError("Granted exile trigger requires a public state trigger event")
        fields = fields | {GRANT_VAMPIRE_EXILE_FIELD}
    allowed = fields if compiled or not selected else fields | _RUNTIME_FIELDS
    if (not fields <= set(move) <= allowed or origin not in ("hand", "graveyard")
        or compiled and origin != "graveyard" or move["op"] != "move"
        or move["destination"] != "battlefield" or move["controller"] != actor or move["tapped"] is not True
        or not isinstance(move.get("_replacement_selections", ()), (list, tuple))):
        raise ValueError("Attacking entry requires a tapped own-hand or graveyard battlefield move")
    card = move["card"]
    reference = "$source" if source_bound else "$target.0"
    if (compiled and card != reference or not compiled and card is not None and (type(card) is not str or not card)
        or origin == "hand" and card is None):
        raise ValueError("Attacking entry is missing its selected card")
    if source_bound:
        identity = move["source_identity"]
        if (origin != "graveyard" or type(identity) is not str or not identity
            or compiled and identity != SOURCE_GRAVEYARD_IDENTITY):
            raise ValueError("Attacking graveyard source requires its sealed source identity")
        if "entry_counter" in move and (move["entry_counter"] != "+1/+1"
            or type(move["entry_source"]) is not str or not move["entry_source"]
            or compiled and move["entry_source"] != "$stack"):
            raise ValueError("Attacking graveyard source requires a closed entry counter")
    if not compiled and origin == "hand":
        validate_attacking_hand_query(move["hand_entry_query"])
        if type(move["expected_object_identity"]) is not str or not move["expected_object_identity"]:
            raise ValueError("Attacking hand entry requires its selected hand incarnation")
    if not compiled and not source_bound and origin == "graveyard" and card is not None:
        subject = move["target_snapshot"]
        if (not isinstance(subject, Mapping) or set(subject) != {"ref", "object_id", "zone_change_counter"}
            or subject["ref"] != card or type(subject["object_id"]) is not str or not subject["object_id"]
            or type(subject["zone_change_counter"]) is not int or subject["zone_change_counter"] < 0):
            raise ValueError("Attacking entry requires its declared graveyard incarnation")
    return _validated_recipient(move["attacking_entry"], selected=selected, compiled=compiled)


def validate_attacking_entry_choice(effect, *, actor, compiled=False):
    fields = {"op", "player", "attacking_card_entry"}
    allowed = fields if compiled else fields | {"_replacement_selections"}
    if (not isinstance(effect, Mapping) or not fields <= set(effect) <= allowed
        or effect["op"] != "choose_option" or effect["player"] != actor
        or not isinstance(effect.get("_replacement_selections", ()), (list, tuple))):
        raise ValueError("Attacking entry choice has an invalid player or payload")
    move = effect["attacking_card_entry"]
    validate_attacking_entry_move(move, actor=actor, compiled=compiled)
    if move["from"] == "battlefield" and "_replacement_selections" in effect:
        raise ValueError("Existing attackers have no entry replacements")
    return move


def selected_attacking_entry_card(host, move, *, actor):
    if move["from"] == "battlefield":
        from ..combat_relationship_state import eligible_combat_role, live_reselection_source

        if actor not in host.active_seats or not is_attacking_player(host, move["controller"]):
            return None
        oid = move["card"]
        if "reselector" in move:
            if move["reselector"] != actor:
                return None
            card = live_reselection_source(host, oid, move["existing_identity"])
            return card if card is not None and card.controller == move["controller"] else None
        card = host.state.cards.get(oid)
        if (card is None or card.object_id != oid or card.logical_object_id != move["existing_identity"]
                or card.controller != move["controller"] or not eligible_combat_role(host, card)):
            return None
        return None if oid in host.state.combat.attackers else card
    if move["from"] == "hand":
        from ..hand_entry_move import resolve_selected_hand_entry_card

        # The attacking move validator owns its linked follow-up. The ordinary
        # hand-card lookup needs only the selected movement and its incarnation.
        attacking_fields = {"attacking_entry"}
        if move.get("schema_version") == ATTACKING_HAND_RETURN_VERSION:
            attacking_fields.update(("schema_version", "followup"))
        return resolve_selected_hand_entry_card(host,
            {key: value for key, value in move.items() if key not in attacking_fields}, actor=actor)
    if move["card"] is None:
        return None
    if "source_identity" in move:
        try:
            source = host._resolve_object(actor, move["card"], zones=("graveyard",), owned_only=True)
        except GameRuleError:
            return None
        return source if source.logical_object_id == move["source_identity"] else None
    from .reanimation_followup import current_linked_subject

    return current_linked_subject(host, move["target_snapshot"], zone="graveyard")


def graveyard_attacking_entry_sources(host, actor):
    """Collect the owner's graveyard cards with a registered attack return."""
    oracle_ids = {
        program.oracle_id for program in host.semantics.programs_for_event("creature.attacks")
        if program.active_zone == "graveyard" and SOURCE_GRAVEYARD_ATTACKING_ENTRY_MECHANIC in program.coverage
    }
    if not oracle_ids:
        return ()
    cards = host.state.cards
    return tuple(cards[object_id] for object_id in host.state.players[actor].zones["graveyard"]
        if cards[object_id].oracle_id in oracle_ids)


def attacking_entry_counters(move, actor):
    if "entry_counter" not in move:
        return ()
    from ..entry_counter_model import EffectEntryCounter

    return (EffectEntryCounter(move["entry_counter"], 1, actor, move["entry_source"], "122.6a"),)


def _entry_side(host, actor):
    from .team_combat import TeamCombat

    if actor not in host.active_seats or host.state.phase != "combat" or host.state.combat is None:
        return None
    sides = TeamCombat.read(host)
    return sides if actor in sides.attacking else None


def is_attacking_player(host, actor):
    return _entry_side(host, actor) is not None


def attacking_card_entry_choice_facts(host, actor, effect):
    if "attacking_card_entry" not in effect:
        return {}
    from ..combat_relationship_state import eligible_combat_types
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..semantic_runtime.zone_replacements import prepare_zone_change_replacement

    try:
        move = validate_attacking_entry_choice(effect, actor=actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    card = selected_attacking_entry_card(host, move, actor=actor)
    if card is None:
        return {"attacking_card_entry_status": "missing"}
    if not is_attacking_player(host, move["controller"]):
        return {"attacking_card_entry_status": "ordinary"}
    if move["from"] == "battlefield":
        return {"attacking_card_entry_status": "attacking"}
    characteristics, type_line = capture_prospective_entry_characteristics(host, card=card, enter_face=None)
    preview = prepare_zone_change_replacement(host, card, "battlefield", destination_controller=actor,
        entry_characteristics=characteristics, requested_tapped=True, error_type=GameRuleError,
        selections=tuple(effect.get("_replacement_selections", ())),
        effect_entry_counters=attacking_entry_counters(move, actor))
    copied = preview.event.payload.get("entry_copy") or {}
    current_type = str(copied.get("type_line", type_line))
    can_attack = (preview.destination == "battlefield" and preview.destination_controller == actor
        and eligible_combat_types(host, current_type))
    return {"attacking_card_entry_status": "attacking" if can_attack else "ordinary"}


def apply_attacking_entry_move(host, effect, *, actor, reason):
    from ..zone_transitions import ZoneTransitionOwner

    try:
        recipient = validate_attacking_entry_move(effect, actor=actor, selected=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    card = selected_attacking_entry_card(host, effect, actor=actor)
    if card is None:
        return None
    if effect["from"] == "battlefield":
        # Use the same recipient recheck as zone and token publication.
        # No zone change, tapping, declaration or attack event occurs here.
        if recipient is not None:
            if "reselector" in effect:
                from ..combat_relationship_state import CombatRelationshipStateError, reselect_attack

                assignment = _live_assignment(host, card, recipient)
                if assignment is None:
                    raise GameRuleError("Attack reselection destination is no longer legal")
                try:
                    reselect_attack(host, assignment, actor=actor, effect_controller=effect["reselector"],
                                    attacker_logical_id=effect["existing_identity"])
                except CombatRelationshipStateError as exc:
                    raise GameRuleError(str(exc)) from exc
            else:
                commit_attacking_entry(host, card, recipient)
        return card
    attacking_entries = {card.object_id: recipient} if recipient is not None else None
    counters = attacking_entry_counters(effect, actor)
    return_subject = card.zone_change_counter if effect.get("schema_version") == ATTACKING_HAND_RETURN_VERSION else None
    grant_vampire_exile = effect.get(GRANT_VAMPIRE_EXILE_FIELD)
    if return_subject is not None or grant_vampire_exile is not None:
        from ..continuous_effect_state import ResolutionEffectSource

        try:
            return_source = ResolutionEffectSource.from_effect(effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    ZoneTransitionOwner(host).move_cards_simultaneously(((card.object_id, "battlefield"),),
        reason=reason, log=True, tapped=True, destination_controllers={card.object_id: actor},
        putting_players={card.object_id: actor},
        aura_target_refs={card.object_id: effect["_aura_target_ref"]} if effect.get("_aura_target_ref") is not None else None,
        replacement_selections=tuple(effect.get("_replacement_selections", ())), attacking_entries=attacking_entries,
        effect_entry_counters={card.object_id: counters} if counters else None)
    if grant_vampire_exile is not None:
        entered = host.state.cards.get(card.object_id)
        if entered is not None and entered.zone == "battlefield":
            from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
            from ..continuous_effect_state import (
                ResolutionContinuousComponent, create_resolution_continuous_effect_components,
            )

            create_resolution_continuous_effect_components(
                host,
                source=return_source,
                targets=(entered,),
                components=(ResolutionContinuousComponent(
                    Layer.ABILITY,
                    "6",
                    (ContinuousOperation("add_ability_fragment", dict(grant_vampire_exile)),),
                ),),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
    if return_subject is not None:
        from .reanimation_followup import commit_battlefield_entry_followup

        commit_battlefield_entry_followup(
            host, host.state.cards.get(card.object_id), actor=actor, source=return_source,
            previous_zone_counter=return_subject, followup=DelayedAttackingHandReturn(),
        )
    return card


def _current_destination(host, controller, defenders, recipient):
    target = host._attack_target_details(controller, recipient.reference)
    if (target is not None and target.get("defending_player") in defenders
            and target.get("logical_object_id") == recipient.logical_object_id):
        return target
    return None


def attacking_choice_candidates(host, actor, effect, rows):
    """Freeze only live recipients for this attacker, independent of declaration costs."""
    try:
        move = validate_attacking_entry_choice(effect, actor=actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    controller = move["controller"]
    sides = _entry_side(host, controller)
    if sides is None or fixed_attacking_recipient(move["attacking_entry"]) is not None:
        return ()
    # Reuse publication legality, including battle precedence for dual types.
    # The choosing seat need not be on the attacker's team.
    defenders = sides.reachable_defenders(host, controller)
    permanents = sorted(
        row.ref for row in rows
        if row.zone == "battlefield" and ("planeswalker" in row.types or "battle" in row.types)
        and _current_destination(host, controller, defenders,
                                 AttackingEntryRecipient(row.ref, row.logical_object_id)) is not None
    )
    return (*defenders, *permanents)


def _live_assignment(host, card, recipient):
    from ..combat_relationship_state import (
        AttackDeclarationAssignment, eligible_combat_role,
    )

    controller = card.controller
    sides = _entry_side(host, controller)
    if (sides is None or host.state.cards.get(card.object_id) is not card
            or not eligible_combat_role(host, card)):
        return
    target = _current_destination(host, controller, sides.reachable_defenders(host, controller), recipient)
    if target is None:
        return
    return AttackDeclarationAssignment(attacker_object_id=card.object_id, target=target["target"],
        target_kind=target["kind"], defending_player=target["defending_player"],
        target_logical_object_id=recipient.logical_object_id)


def commit_attacking_entry(host, card, recipient):
    from ..combat_relationship_state import commit_attack_declaration

    assignment = _live_assignment(host, card, recipient)
    if assignment is None:
        return
    commit_attack_declaration(host.state.combat, host.state.cards, controller=card.controller,
        assignments=(assignment,), preserve_bands=True)
