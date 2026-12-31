from __future__ import annotations

"""A target-pinned cast-or-decline choice during the original resolution."""

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass, replace

from ..cast_timing import type_line_has_card_type
from ..errors import GameRuleError, StateInvariantError
from ..public_quantity_reductions import public_mana_value
from ..public_history_query_model import PublicHistoryQuerySpec, public_history_query_value
from ..rules.temporary_cast_restrictions import apply_temporary_cast_restriction
from ..temporary_cast_rule_model import TemporaryCastRestrictionSpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.casting.face_queries import offered_cast_methods, prospective_cast_card
from ..rules.casting.proposal import build_cast_offer
from ..rules.casting.spell_mana_payments import resolving_graveyard_mana_permission
from ..rules.casting.assist_frame import AssistCastFrame
from ..rules.casting.resolving_assist import decode_resolving_assist_choice, resolving_assist_scope
from ..rules.graveyard_card_targets import targeted_graveyard_cast_runtime_dependencies
from ..rules.resolving_cast_payments import commit_resolving_cast
from ..rules.subtype_graveyard_play import FIELD as SUBTYPE_PLAY, subtype_play_program_dependencies
from ..selection.target_query import target_identity_matches_snapshot
from ..targeted_graveyard_cast_model import (
    GRAVEYARD_CAST_CAPABILITY, GRAVEYARD_CAST_FIELDS, GRAVEYARD_CAST_OPERATION,
    PAID_RELATIVE_CAST, PAID_RELATIVE_CAST_REWARD,
    PAID_RELATIVE_CAST_CAPABILITY, PAID_RELATIVE_CAST_OPERATION,
    GRAVEYARD_CAST_MAXIMUM, PAID_ATTACK_CAST, GraveyardCastIntent, graveyard_cast_options_fingerprint,
    is_bounded_graveyard_cast, validate_graveyard_cast_effect,
    FIRST_PAID_GRAVEYARD_CAST_FIELD, first_paid_graveyard_cast,
    ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD, OWNED_ENTRY_INSTANT_CAST_FIELD, any_type_paid_graveyard_cast,
    OWNED_TRIGGER_CAST_FIELD, EXILE_INSTANT_SORCERY_ONLY, owned_trigger_cast_schema,
)
from .model import (
    CastOrDeclineChoice, SemanticChoiceCompletion, SemanticChoiceError,
)
from .model import automatic_preparation, intent_completion, requested_preparation


from .memory_evidence import CHILD as DEFENDER_CAST

_CONTINUATION_FIELDS = ("_logical_object_id", "_options_fingerprint")


def _instruction(effect):
    return {key: value for key, value in effect.items() if key not in _CONTINUATION_FIELDS}


def _live_target(host, *, item, actor, effect):
    validate_graveyard_cast_effect(effect, resolved=True)
    ref = effect["card"]
    if (item is None or item.controller != actor or effect["player"] != actor
            or actor not in host.active_seats or not item.context.get("currently_resolving")
            or tuple(item.targets) != (ref,)):
        raise GameRuleError("The graveyard cast lost its resolving target or controller")
    snapshot = item.context.get("target_snapshots", {}).get(ref, {})
    if not isinstance(snapshot, Mapping) or type(snapshot.get("zone_change_counter")) is not int:
        raise GameRuleError("The graveyard cast lacks the announced target incarnation")
    card = host.state.cards.get(snapshot.get("object_id"))
    if (card is None or card.zone != "graveyard" or not card.is_card_object or card.face_down
            or card.owner != snapshot.get("owner") or card.owner not in host.active_seats
            or effect["owner_relation"] == "opponent" and card.owner == actor
            or effect["owner_relation"] == "you" and card.owner != actor
            or not target_identity_matches_snapshot(host, ref, snapshot)):
        raise GameRuleError("The graveyard cast target incarnation changed")
    if DEFENDER_CAST in effect:
        from .memory_evidence import CAPABILITY, OPERATION, child_effect
        ctx = item.context
        parent = host.semantics.get(ctx.get("evidence_parent_key"))
        if (item.kind != "triggered_ability" or ctx.get("event") != "trigger.reflexive"
                or not ctx.get("reflexive_parent") or card.owner != ctx.get("defending_player")
                or parent is None or not host.semantic_program_is_current_trusted(parent)
                or CAPABILITY not in parent.capability_dependencies
                or len(parent.effects) != 1 or parent.effects[0].get("op") != OPERATION
                or ctx.get("dynamic_effects") != [child_effect()]
                or type_line_has_card_type(host._effective_card_data(card)["type_line"], "land")):
            raise GameRuleError("The defending player's graveyard permission is no longer valid")
        return card
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not any(row == {**effect, "card": "$target.0", "player": "$controller"} for row in program.effects)):
        raise GameRuleError("The current program does not authorize this graveyard cast")
    if PAID_RELATIVE_CAST in effect and (
            item.kind != "triggered_ability" or not targeted_graveyard_cast_runtime_dependencies(program)):
        raise GameRuleError("The paid graveyard cast requires its original attack trigger")
    if OWNED_ENTRY_INSTANT_CAST_FIELD in effect and not type_line_has_card_type(
            host._effective_card_data(card)["type_line"], "instant"):
        raise GameRuleError("The original graveyard target must remain an owned instant card")
    if OWNED_TRIGGER_CAST_FIELD in effect:
        schema = owned_trigger_cast_schema(effect[OWNED_TRIGGER_CAST_FIELD])
        live = host._effective_card_data(card)
        if (not any(type_line_has_card_type(live["type_line"], kind) for kind in schema["types_any"])
                or "mana_value_max" in schema and live["mana_value"] > schema["mana_value_max"]):
            raise GameRuleError("The graveyard spell left its original trigger's domain")
    if SUBTYPE_PLAY in effect:
        effective = host._effective_card_data(card)
        if (not subtype_play_program_dependencies(program)
                or effect[SUBTYPE_PLAY] not in host._type_parts(effective["type_line"])[1]):
            raise GameRuleError("The original graveyard card no longer has its required subtype")
    return card


def _instant_or_sorcery(type_line):
    return any(type_line_has_card_type(type_line, card_type) for card_type in ("instant", "sorcery"))


def _requires_payment(effect):
    return (first_paid_graveyard_cast(effect) or any_type_paid_graveyard_cast(effect)
            or PAID_ATTACK_CAST in effect or PAID_RELATIVE_CAST in effect)


def _option_pairs(host, *, actor, card, effect):
    first_paid = first_paid_graveyard_cast(effect)
    any_type = any_type_paid_graveyard_cast(effect)
    paid = _requires_payment(effect)
    if first_paid and public_history_query_value(host.state, actor, PublicHistoryQuerySpec("spell_cast")) != 0:
        return ()
    record = host.card_record(card)
    if record is None:
        return ()
    options = []
    subtype_play = SUBTYPE_PLAY in effect
    if subtype_play:
        from ..rules.land_play_permissions import resolving_land_play_options

        options.extend((option, option) for option in resolving_land_play_options(host, actor, card, origin="graveyard"))
    for face in host._cast_faces(record, required_face=None):
        face_name = face.get("name") if face else None
        type_line = face.get("type_line", "") if face else record.type_line
        if OWNED_ENTRY_INSTANT_CAST_FIELD in effect or OWNED_TRIGGER_CAST_FIELD in effect or DEFENDER_CAST in effect:
            if type_line_has_card_type(type_line, "land"):
                continue
        elif not first_paid and not subtype_play and not _instant_or_sorcery(type_line):
            continue
        with (resolving_assist_scope(host, actor, card) if any_type else nullcontext()), (
            resolving_graveyard_mana_permission(host, actor, card) if any_type else nullcontext()
        ):
            result = build_cast_offer(host, actor, card, face_name=face_name,
                                      resolving_payment="paid" if paid else "free",
                                      resolving_origin="graveyard")
        if result.offer is None:
            continue
        offered = result.offer.to_dict(include_fingerprint=False)
        for price in offered["cost_options"]:
            if any_type and card.owner != actor and price.get("source_zone") == "graveyard":
                # A cast permission does not let another player use costs restricted to their own graveyard.
                continue
            canonical = {**price, "face": offered.get("face")}
            public_id = "graveyard-cast:" + graveyard_cast_options_fingerprint((canonical,))
            options.append(({**canonical, "id": public_id}, canonical))
    return tuple(options)


def _bounded_candidates(host, *, item, actor, effect):
    validate_graveyard_cast_effect(effect, resolved=True)
    if (item is None or item.kind != "triggered_ability" or item.controller != actor
            or effect["player"] != actor or actor not in host.active_seats or item.targets
            or item.context.get("currently_resolving") is not True):
        raise GameRuleError("The bounded graveyard cast lost the original resolving trigger")
    program = host.semantics.get(item.semantic_key)
    original = {key: value for key, value in effect.items() if key != "card"}
    original["player"] = "$controller"
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not targeted_graveyard_cast_runtime_dependencies(program)
            or program.effects[-1] != original):
        raise GameRuleError("The current program does not authorize this bounded graveyard cast")
    return tuple(sorted(
        (card for card in host.state.cards.values()
         if card.zone == "graveyard" and card.is_card_object and not card.face_down and card.owner == actor),
        key=lambda card: card.ref,
    ))


def _bounded_card_options(host, *, card, actor, effect):
    paid = PAID_ATTACK_CAST in effect
    for method, name in offered_cast_methods(host, card):
        if method is not None:
            continue
        view = prospective_cast_card(host, card, name)
        effective = host._effective_card_data(view)
        if paid:
            from ..rules.bilbo_thief_in_the_night import is_bilbo_castable_type

            if not is_bilbo_castable_type(host._type_parts(effective["type_line"])[0]):
                continue
        elif (not _instant_or_sorcery(effective["type_line"])
              or public_mana_value(effective) > effect[GRAVEYARD_CAST_MAXIMUM]):
            continue
        result = build_cast_offer(host, actor, card, face_name=name, resolving_payment="paid" if paid else "free",
                                  resolving_origin="graveyard")
        if result.offer is None:
            continue
        offered = result.offer.to_dict(include_fingerprint=False)
        for price in offered["cost_options"]:
            canonical = {**price, "face": offered.get("face")}
            fingerprint = graveyard_cast_options_fingerprint((
                {"incarnation": card.logical_object_id, "option": canonical},
            ))
            yield ({**canonical, "id": f"graveyard-cast:{fingerprint}", "card": card.ref},
                   canonical, card)


def _opponent_options(host, *, item, actor, effect):
    from ..targeted_graveyard_cast_model import opponent_cast_effect

    validate_graveyard_cast_effect(effect, resolved=True)
    if (item is None or item.kind != "triggered_ability" or item.controller != actor
            or effect["player"] != actor or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True):
        raise GameRuleError("Lost resolving opponent graveyard trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not targeted_graveyard_cast_runtime_dependencies(program)
            or program.effects[0] != opponent_cast_effect()):
        raise GameRuleError("Lost opponent graveyard cast authority")
    # Each successful cast changes incarnation. Only surviving original
    # targets can be selected on the next pass, even if a card returns.
    snapshots = item.context.get("target_snapshots", {})
    for ref in item.targets:
        if not ref:
            continue
        snapshot = snapshots.get(ref, {})
        card = host.state.cards.get(snapshot.get("object_id"))
        if (card is None or card.zone != "graveyard" or not card.is_card_object or card.face_down
                or card.owner != snapshot.get("owner") or card.owner not in host.active_seats
                or card.owner == actor or not target_identity_matches_snapshot(host, ref, snapshot)):
            continue
        for public, option in _option_pairs(host, actor=actor, card=card, effect=effect):
            fingerprint = graveyard_cast_options_fingerprint((
                {"incarnation": card.logical_object_id, "option": option},
            ))
            yield ({**public, "card": card.ref, "id": f"graveyard-cast:{fingerprint}"}, option, card)


def _bounded_options(host, *, item, actor, effect):
    if "per_opponent_cast" in effect:
        return tuple(_opponent_options(host, item=item, actor=actor, effect=effect))
    return tuple(
        choice for card in _bounded_candidates(host, item=item, actor=actor, effect=effect)
        for choice in _bounded_card_options(host, card=card, actor=actor, effect=effect)
    )


def targeted_graveyard_cast_options(host, *, item, actor, effect):
    effect = _instruction(effect)
    if is_bounded_graveyard_cast(effect) or "per_opponent_cast" in effect:
        return tuple(public for public, _, _ in _bounded_options(host, item=item, actor=actor, effect=effect))
    card = _live_target(host, item=item, actor=actor, effect=effect)
    return tuple(public for public, _ in _option_pairs(host, actor=actor, card=card, effect=effect))


def _bounded_cast_after_choice(host, *, item, actor, effect, intent):
    pairs = _bounded_options(host, item=item, actor=actor, effect=effect)
    if graveyard_cast_options_fingerprint(public for public, _, _ in pairs) != intent.options_fingerprint:
        raise GameRuleError("The current bounded graveyard cast options changed")
    selected = tuple((public, option, card) for public, option, card in pairs if public["card"] == effect["card"])
    if not selected:
        raise GameRuleError("The chosen card no longer has a legal bounded cast")
    return selected[0][2], tuple((public, option) for public, option, _ in selected)


def resolving_subtype_land_response(host, actor, intent):
    effect = thaw_value(intent.effect)
    if SUBTYPE_PLAY not in effect:
        raise GameRuleError("The graveyard land play lacks its original subtype authority")
    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    card = _live_target(host, item=item, actor=actor, effect=effect)
    pairs = _option_pairs(host, actor=actor, card=card, effect=effect)
    response = intent.response
    if (card.logical_object_id != intent.logical_object_id
            or graveyard_cast_options_fingerprint(public for public, _ in pairs) != intent.options_fingerprint
            or set(response) - {"action_id", "cost_option", "card", "from", "face", "targets", "modes", "auto_pay", "pay"}
            or response.get("from", "graveyard") != "graveyard" or response.get("card", card.ref) != card.ref
            or response.get("targets") not in (None, (), []) or response.get("modes") not in (None, (), [])
            or response.get("auto_pay") not in (None, True) or response.get("pay") not in (None, "auto")):
        raise GameRuleError("The sealed graveyard land play changed its current target, options or entry response")
    land = next((option for public, option in pairs if option.get("kind") == "land"
                 and public["id"] == response.get("cost_option") and response.get("face") in (None, option["face"])), None)
    if land is None:
        raise GameRuleError("Choose one currently authorized graveyard land face")
    return {"card": card.ref, "from": "graveyard", "face": land["face"], "pay_life": land["pay_life"],
            "_entry_replacement_selections": [thaw_value(value) for value in intent.replacement_selections]}


def execute_targeted_graveyard_cast(host, intent, *, assist_choice=None, assist_frame=None, assist_preview=False):
    actor = intent.effect["player"]
    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    effect = thaw_value(intent.effect)
    first_paid = first_paid_graveyard_cast(effect)
    any_type = any_type_paid_graveyard_cast(effect)
    paid = _requires_payment(effect)
    if is_bounded_graveyard_cast(effect) or "per_opponent_cast" in effect:
        card, pairs = _bounded_cast_after_choice(host, item=item, actor=actor, effect=effect, intent=intent)
    else:
        card = _live_target(host, item=item, actor=actor, effect=effect)
        pairs = _option_pairs(host, actor=actor, card=card, effect=effect)
        if graveyard_cast_options_fingerprint(public for public, _ in pairs) != intent.options_fingerprint:
            raise GameRuleError("The current graveyard cast options changed")
    if card.logical_object_id != intent.logical_object_id:
        raise GameRuleError("The exact card selected for the graveyard cast changed")
    response = thaw_value(intent.response)
    selected, face = response.get("cost_option"), response.get("face")
    matches = [option for public, option in pairs
               if (selected is None or selected == public["id"]) and (face is None or face == public["face"])]
    if (len(matches) != 1 or response.get("cast_method") is not None
            or response.get("card", card.ref) != card.ref or response.get("from", "graveyard") != "graveyard"
            or "x" in response and (type(response["x"]) is not int or response["x"] < 0
                                    or not paid and response["x"] != 0)):
        raise GameRuleError("Select one current graveyard cast option and a legal X value")
    option = matches[0]
    if SUBTYPE_PLAY in effect and option.get("kind") == "land":
        response.pop("choice_schema", None)
        host._play_land(actor, {}, resolving=replace(intent, response=FrozenMap({**response, "cost_option": option["id"]})))
        return
    response.update(card=card.ref, cost_option=option["id"], auto_pay=True)
    response["from"] = "graveyard"
    if option["face"] is not None:
        response["face"] = option["face"]
    assist_caster_payment = None
    if intent.assist_payment is not None:
        assist_frame = AssistCastFrame.from_dict(intent.assist_payment["frame"])
        assist_caster_payment = intent.assist_payment["caster_payment"]
    if assist_frame is not None:
        assist_choice = assist_frame.resolving_choice
        *_, saved_intent = decode_resolving_assist_choice(host, assist_choice, actor, card.ref)
        if (saved_intent.logical_object_id != intent.logical_object_id or saved_intent.effect != intent.effect
                or saved_intent.options_fingerprint != intent.options_fingerprint or saved_intent.response != intent.response):
            raise GameRuleError("Resolving Assist changed the selected cast")
    with (resolving_assist_scope(host, actor, card, choice=assist_choice) if any_type else nullcontext()), (
        resolving_graveyard_mana_permission(host, actor, card) if any_type else nullcontext()
    ):
        commit_resolving_cast(host, actor=actor, response=response, origin="graveyard",
                              payment_id=f"{item.ref}:targeted-graveyard:{intent.logical_object_id}",
                              replacement_selections=intent.replacement_selections, force_without_mana_cost=not paid,
                              assist_frame=assist_frame, assist_preview=assist_preview,
                              assist_caster_payment=assist_caster_payment)
    spell = host.state.cards[card.object_id]
    if (spell.zone != "stack" or spell.controller != actor or spell.logical_object_id == intent.logical_object_id
            or not any(row.kind == "spell" and row.card_object_id == spell.object_id for row in host.state.stack)):
        raise StateInvariantError("The graveyard cast created no spell")
    if first_paid:
        apply_temporary_cast_restriction(host, actor=actor, restriction=TemporaryCastRestrictionSpec("target"),
                                         target_player=actor, source_id=item.ref)
    elif intent.effect["exile_on_graveyard"]:
        if ((PAID_ATTACK_CAST in intent.effect or intent.effect.get(OWNED_TRIGGER_CAST_FIELD) == EXILE_INSTANT_SORCERY_ONLY)
                and not _instant_or_sorcery(host._effective_card_data(spell)["type_line"])):
            return
        from ..rules.cast_grant_riders import CastGrantRiderBinding
        from ..zone_object_state import mark_cast_grant_rider

        mark_cast_grant_rider(spell, CastGrantRiderBinding(
            "graveyard_exile", spell.logical_object_id, actor, item.ref, owner=spell.owner,
        ))


def _prepare_bounded_choice(effect, context, options):
    if "card" in effect:
        raise SemanticChoiceError("The bounded graveyard cast must start without a selection")
    return requested_preparation(
        prompt=("Cast an artifact, instant, or sorcery from your graveyard and pay its costs?"
                if PAID_ATTACK_CAST in effect else
                "Cast another targeted opponent's spell for free, or finish?"
                if "per_opponent_cast" in effect else
                "Cast an instant or sorcery from your graveyard without paying its mana cost?"),
        choice=CastOrDeclineChoice(options),
        public_context=FrozenMap({
            "stack": context.stack_ref, "operation": GRAVEYARD_CAST_OPERATION, "cast_options": options,
        }),
        continuation_effect=FrozenMap({**effect, "_options_fingerprint": graveyard_cast_options_fingerprint(options)}),
    )


def _select_bounded_card(effect, options, response, query):
    if "card" in effect:
        raise SemanticChoiceError("The bounded cast continuation already contains a selection")
    matches = [
        row for row in options
        if response.get("cost_option") in (None, row["id"])
        and response.get("card") in (None, row["card"])
        and response.get("face") in (None, row["face"])
    ]
    if len(matches) != 1:
        raise SemanticChoiceError("Select one currently offered card and cost from your graveyard")
    row, = matches
    card = query.object(row["card"], zones=("graveyard",))
    if card is None or not card.logical_object_id:
        raise SemanticChoiceError("The chosen graveyard card changed")
    response.update(cost_option=row["id"], card=card.ref)
    return {**effect, "card": card.ref}, card.logical_object_id


@dataclass(frozen=True, slots=True)
class TargetedGraveyardCastChoiceHandler:
    operation: str = GRAVEYARD_CAST_OPERATION
    handler_id: str = "choice.cast.targeted-graveyard.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 601.2", "CR 608.2b", "CR 608.2g")
    capability_dependencies: tuple[str, ...] = (GRAVEYARD_CAST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "card", "owner_relation", "exile_on_graveyard",
                                            GRAVEYARD_CAST_MAXIMUM, FIRST_PAID_GRAVEYARD_CAST_FIELD,
                                            ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD, OWNED_ENTRY_INSTANT_CAST_FIELD,
                                            OWNED_TRIGGER_CAST_FIELD, SUBTYPE_PLAY, "per_opponent_cast",
                                            DEFENDER_CAST, PAID_ATTACK_CAST, *_CONTINUATION_FIELDS)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "card", "cast_options", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("GraveyardCastIntent", "commit_resolving_cast")
    replay_fixture: str = "targeted-graveyard-cast"
    test_modules: tuple[str, ...] = ("tests.test_targeted_graveyard_cast",)

    def prepare(self, effect, context):
        if effect.get("op") != self.operation:
            raise SemanticChoiceError("The graveyard cast operation changed")
        validate_graveyard_cast_effect(effect, resolved=True)
        if effect["player"] != context.actor or context.actor != context.stack_controller:
            raise SemanticChoiceError("The graveyard choice lost its resolving controller")
        options = tuple(context.query.authorized_cast_options())
        if not options:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The graveyard target has no legal cast option",
            )
        if is_bounded_graveyard_cast(effect) or "per_opponent_cast" in effect:
            return _prepare_bounded_choice(effect, context, options)
        card = context.query.object(effect["card"], zones=("graveyard",))
        if card is None or not card.logical_object_id:
            raise SemanticChoiceError("The graveyard choice lost its target")
        return requested_preparation(
            prompt=("Cast the targeted card and pay its costs?" if _requires_payment(effect)
                    else "Play the targeted card without paying its mana cost?" if SUBTYPE_PLAY in effect
                    else "Cast the targeted card without paying its mana cost?"),
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": self.operation, "card": card.ref, "cast_options": options,
            }),
            continuation_effect=FrozenMap({**effect, "_logical_object_id": card.logical_object_id,
                                            "_options_fingerprint": graveyard_cast_options_fingerprint(options)}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if effect.get("op") != self.operation:
            raise SemanticChoiceError("The graveyard cast continuation changed authority")
        bounded = is_bounded_graveyard_cast(effect) or "per_opponent_cast" in effect
        expected = (GRAVEYARD_CAST_FIELDS - {"card"}) | {GRAVEYARD_CAST_MAXIMUM, "_options_fingerprint"} if bounded else (
            GRAVEYARD_CAST_FIELDS | set(_CONTINUATION_FIELDS)
        )
        if "per_opponent_cast" in effect:
            expected = (expected - {GRAVEYARD_CAST_MAXIMUM}) | {"per_opponent_cast"}
        if PAID_ATTACK_CAST in effect:
            expected = (expected - {GRAVEYARD_CAST_MAXIMUM}) | {PAID_ATTACK_CAST}
        if not bounded and PAID_RELATIVE_CAST in effect:
            expected = expected | {PAID_RELATIVE_CAST}
        if not bounded and first_paid_graveyard_cast(effect):
            expected = expected | {FIRST_PAID_GRAVEYARD_CAST_FIELD}
        if not bounded and any_type_paid_graveyard_cast(effect):
            expected = expected | {ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD}
        if not bounded and SUBTYPE_PLAY in effect:
            expected = expected | {SUBTYPE_PLAY}
        if not bounded and OWNED_ENTRY_INSTANT_CAST_FIELD in effect:
            expected = expected | {OWNED_ENTRY_INSTANT_CAST_FIELD}
        if not bounded and DEFENDER_CAST in effect:
            expected = expected | {DEFENDER_CAST}
        if not bounded and OWNED_TRIGGER_CAST_FIELD in effect:
            expected = expected | {OWNED_TRIGGER_CAST_FIELD}
        if set(effect) != expected:
            raise SemanticChoiceError("The graveyard cast continuation fields changed")
        try:
            validate_graveyard_cast_effect(_instruction(effect), resolved=True)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        options = tuple(query.authorized_cast_options())
        if graveyard_cast_options_fingerprint(options) != effect["_options_fingerprint"]:
            raise SemanticChoiceError("The graveyard cast options changed")
        choice = response.get("choice")
        if choice == "decline":
            return SemanticChoiceCompletion()
        cast = response.get("cast", {})
        if choice != "cast" or not options or not isinstance(cast, Mapping):
            raise SemanticChoiceError("Select a current graveyard cast action")
        submitted = {**cast, **{key: value for key, value in response.items() if key not in {"action", "cast", "choice"}}}
        try:
            instruction = _instruction(effect)
            if bounded:
                instruction, logical_id = _select_bounded_card(instruction, options, submitted, query)
            else:
                logical_id = effect["_logical_object_id"]
            intent = GraveyardCastIntent(continuation.stack_ref, FrozenMap(instruction), logical_id,
                                        effect["_options_fingerprint"], FrozenMap(submitted))
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if "per_opponent_cast" in effect:
            return intent_completion(intent=intent, prepend_effects=(FrozenMap(_instruction(effect)),))
        if PAID_RELATIVE_CAST in effect:
            # Queue the counter behind the committed cast and before priority.
            # Resolve the original source incarnation again after paying costs.
            return intent_completion(intent=intent, prepend_effects=(PAID_RELATIVE_CAST_REWARD,))
        return intent_completion(intent=intent)


@dataclass(frozen=True, slots=True)
class PaidRelativeGraveyardCastChoiceHandler(TargetedGraveyardCastChoiceHandler):
    """The self-attack instruction shares execution, but has its own paid authority."""
    operation: str = PAID_RELATIVE_CAST_OPERATION
    handler_id: str = "choice.cast.paid-attack-graveyard.v1"
    capability_dependencies: tuple[str, ...] = (PAID_RELATIVE_CAST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "player", "card", "owner_relation", "exile_on_graveyard", PAID_RELATIVE_CAST, *_CONTINUATION_FIELDS,
    )
    rule_references: tuple[str, ...] = (
        "CR 400.7", "CR 508.3a", "CR 601.2", "CR 608.2b", "CR 608.2g", "CR 614.1a",
    )
