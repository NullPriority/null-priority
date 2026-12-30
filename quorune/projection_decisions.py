"""Read-only decision and choice-presentation projection helpers."""

from __future__ import annotations

from typing import Any, Mapping

from .choice_forms import build_action_form, optional_draw_presentation, present_exile_options
from .combat_constraints import captured_allows_empty_declaration
from .permissions import CapabilityManager, decision_context_for_capability
from .protocol import detach_projection
from .rules.action_catalog import visible_decision_payload
from .semantic_choices.exile_until_same_name import EXILE_UNTIL_SAME_NAME_OFFER_OPERATION
from .turn_priority_model import manual_main_priority
from .untargeted_untap_model import UNTARGETED_UNTAP_OPERATION


def _search_presentation(effect: Mapping[str, Any], *, choosing: bool) -> dict[str, str]:
    selector = effect.get("selector") or {}
    basic = "basic" in (selector.get("supertypes") or ()) and "land" in (selector.get("types") or ())
    destination = effect.get("destination")
    if isinstance(destination, str) and destination == "battlefield":
        detail = "The selected card enters the battlefield tapped." if effect.get("enters_tapped_override") else "Put the selection onto the battlefield."
        confirm = "Put onto battlefield"
    elif destination == "hand":
        detail = "Put the selection into your hand."
        confirm = "Put into hand"
    elif destination == "exile":
        detail = "Exile the selection."
        confirm = "Exile selected cards"
    else:
        detail = ""
        confirm = "Confirm selection"
    zone = effect.get("zone", "library")
    if (zone == "library" or "library" in zone) and effect.get("shuffle_after", True):
        detail = (detail + " Shuffle the searched library afterward.").strip()
    return {
        "title": ("Choose a basic land" if choosing else "Search for a basic land?") if basic
            else ("Choose cards from the search" if choosing else "Search for cards?"),
        "detail": detail,
        "accept": confirm if choosing else "Search",
    }


def search_preview_cards(projector: Any, rows: Any, *, show_entry_life: bool) -> list[dict[str, Any]]:
    allowed = {
        row["id"]: row["name"] for row in rows
        if isinstance(row, Mapping) and "id" in row and "name" in row
    }
    previews = {}
    entry_costs: dict[str, int] = {}
    for card in projector.state.cards.values():
        if card.zone != "library" or card.ref not in allowed or card.face_down:
            continue
        preview = {"id": card.ref, "n": allowed[card.ref], "cid": card.oracle_id[:8]}
        if card.printing:
            preview["printing"] = card.printing.to_dict()
        if show_entry_life and projector.land_entry_life_resolver:
            amount = entry_costs.get(card.oracle_id)
            if amount is None:
                amount = projector.land_entry_life_resolver(projector.card_db.by_oracle_id(card.oracle_id))
                entry_costs[card.oracle_id] = amount
            if amount:
                preview["entry_life"] = amount
        previews[card.ref] = preview
    return [previews[ref] for ref in allowed if ref in previews]


def present_resolution_choice(projector: Any, decision: Any, context: dict[str, Any], principal: str) -> None:
    """Describe the current effect and the cards offered to this principal."""
    operation = context.get("operation")
    if operation == "offer_optional_mana_payment":
        from .rules.opponent_event_mana_payment import present_automatic_draw_tax_decline

        present_automatic_draw_tax_decline(context, decision, principal, projector.state.stack)
        return
    if decision.kind == "semantic.choice" and (decision.continuation.get("effect") or {}).get("op") == EXILE_UNTIL_SAME_NAME_OFFER_OPERATION:
        context["operation"] = EXILE_UNTIL_SAME_NAME_OFFER_OPERATION
        return
    if decision.kind == "semantic.choice" and operation == UNTARGETED_UNTAP_OPERATION:
        from .choice_forms import present_land_ownership
        present_land_ownership(context, projector.state.cards.values())
        return
    is_search = decision.kind == "semantic.search" and operation == "search"
    is_fetch = decision.kind == "search.fetch"
    if not (is_search or is_fetch) and operation not in {"offer_optional_effect", "offer_draw", "scry"}:
        return
    item = next((row for row in projector.state.stack if row.ref == context.get("stack")), None)
    if item is None:
        return
    source = projector.state.cards.get(item.source_object_id or item.card_object_id)
    if source is not None and projector._card_visible(source, principal):
        source_name = projector._effective(source)["n"]
    else:
        source_name = "Resolving ability"
    presentation = {"source": source_name}
    if operation == "scry":
        presentation.update(title="Scry", detail="Put the card on the top or bottom of your library.")
    elif operation == "offer_draw":
        presentation.update(optional_draw_presentation(context, decision.actors))
    elif is_search or is_fetch:
        effect = (decision.continuation.get("selection") or {}).get("payload", {}).get("effect", {})
        spec = context.get("search_spec") or {}
        if effect and spec:
            presentation.update(_search_presentation(effect, choosing=True))
        if is_fetch:
            # Describe the issued filter, never derive it from hidden
            # results. A land with a matching subtype need not be basic.
            types = [name.capitalize() for name in context.get("search_types", ()) if isinstance(name, str)]
            if not types:
                subject = "a land"
            elif types == ["Basic land"]:
                subject = "a basic land"
            else:
                options = " or ".join(types) if len(types) < 3 else ", ".join(types[:-1]) + ", or " + types[-1]
                article = "an" if options.startswith(("A", "E", "I", "O", "U")) else "a"
                subject = f"{article} {options} card"
            tapped = " tapped" if item.context.get("fetch_entry_tapped") else ""
            presentation.update(
                title=f"Choose {subject}", detail=f"Put it onto the battlefield{tapped}, then shuffle.",
                accept="Choose selected land",
            )
        show_entry_life = is_fetch and not item.context.get("fetch_entry_tapped") and any(
            action.get("choice_schema", {}).get("entry_pay_life") == "boolean"
            for action in context.get("legal_actions", ())
        )
        context["preview_cards"] = projector._search_preview_cards(
            context.get("search_cards") or (), show_entry_life=show_entry_life,
        )
    else:
        effects = (decision.continuation.get("effect") or {}).get("effects") or ()
        if len(effects) != 1:
            return
        effect = effects[0]
        if effect.get("op") == "resolve_targeted_attack_die_copy":
            presentation.update(title="Roll another d20?", accept="Roll again", decline="Stop")
        elif effect.get("op") == "search":
            presentation.update(_search_presentation(effect, choosing=False))
        elif effect.get("op") == "draw" and effect.get("count") == 1:
            presentation.update(title="Draw a card?", accept="Draw")
        else:
            return
    if "title" in presentation:
        context["presentation"] = presentation


def present_trigger_order(projector: Any, decision: Any, context: dict[str, Any], actor: str | None) -> None:
    continuation = decision.continuation
    batch_id = continuation.get("trigger_batch_id") or continuation.get("semantic_trigger_batch_id")
    for batch in projector.state.pending_trigger_batches:
        if batch.batch_id != batch_id or batch.groups[0].controller != actor:
            continue
        offered = {row["id"]: row for row in context.get("triggers", ())}
        previews = []
        for item in batch.groups[0].items:
            option = offered.get(item.ref)
            if option is None:
                continue
            occurrence = item.payload.get("context", {})
            drawer = occurrence.get("player")
            if occurrence.get("event") == "card.drawn" and isinstance(drawer, str) and drawer in projector.state.players:
                option["label"] = f"Seat {drawer} drew a card · {option.get('label') or item.label}"
            card = projector.state.cards.get(item.source_object_id)
            if card is not None and projector._card_visible(card, "spectator"):
                previews.append({"id": item.ref, "n": card.printed_name, "cid": card.oracle_id[:8],
                                 "artwork_seat": card.owner})
        if previews:
            context["preview_cards"] = previews
        items = batch.groups[0].items
        resolver = projector.stack_program_resolver
        if len(previews) == len(offered) == len(items) and len(items) > 1 and resolver and items[0].source_ability_id:
            from .rules.declared_attacks_damage import interchangeable_attack_triggers

            if interchangeable_attack_triggers(items, resolver(items[0].source_ability_id)):
                context["equivalent_order"] = [item.ref for item in items]
        return


def present_authorized_library_choices(projector: Any, context: dict[str, Any], principal: str) -> None:
    previews = {row["id"]: row for row in (context.get("preview_cards") or ())
                if isinstance(row, dict) and isinstance(row.get("id"), str)}
    named = {row["id"]: row["name"] for row in (context.get("objects") or ())
             if isinstance(row, dict) and isinstance(row.get("id"), str) and isinstance(row.get("name"), str)}
    if not previews and not named:
        return
    cards = {card.ref: card for card in projector.state.cards.values()
             if card.zone == "library" and not card.face_down and (card.ref in previews or card.ref in named)}
    # Use the offered order. The card table can have a different order after reload.
    for ref in dict.fromkeys((*previews, *named)):
        card = cards.get(ref)
        if card is None:
            continue
        preview = previews.get(ref)
        if preview is None and named.get(ref) == card.printed_name:
            preview = projector._obj(card, principal, known_library_top=True)
            previews[ref] = preview
        if preview is not None and preview.get("cid") == card.oracle_id[:8]:
            preview["artwork_seat"] = card.owner
    if previews:
        context["preview_cards"] = list(previews.values())


def _present_library_bounds(decision, actor, form):
    """Annotate the chooser's detached form, never the saved request or hidden zones."""
    effect = decision.continuation.get("effect") or {}
    if (effect.get("op") != "fixed_library_selection" or effect.get("_choice_actor") != actor
            or not {"selection_policy", "_effective_minimum", "_effective_maximum"} <= effect.keys()):
        return
    for field in form["fields"]:
        if field.get("name") != "cards":
            continue
        refs = [option["value"] for option in field.get("options", ())]
        policy = effect.get("selection_policy")
        if policy not in {"fixed_any", "up_to_any"}:
            groups = [[r for r in refs if r in group] for group in effect.get("_eligible_groups", ())]
            field["eligible_slots" if policy == "optional_slots" else "eligible_refs"] = (
                groups if policy == "optional_slots" else (groups[0] if groups else [])
            )
        if effect.get("_looked_mana_values") is not None:
            field["mana_value_budget"] = {
                "maximum": effect["total_mana_value_max"],
                "values": {r: effect["_looked_mana_values"][r] for r in refs},
            }
        if field["control"] == "refs":
            field.setdefault("minimum", effect["_effective_minimum"])
            field.setdefault("maximum", effect["_effective_maximum"])
        partitions = field.get("partitions", {})
        for name in ("hand", "battlefield", "top"):
            if name in partitions:
                partitions[name].setdefault("minimum", effect["_effective_minimum"])
                partitions[name].setdefault("maximum", effect["_effective_maximum"])
                # Frozen maps may present bottom or graveyard before the
                # constrained destination. Present selection before ordering
                # the remainder, without changing the recorded schema.
                field["partitions"] = {name: partitions[name], **partitions}
                break


def project_decision(projector: Any, principal: str) -> dict[str, Any] | None:
    decision = projector.state.pending_decision
    if decision is None:
        return None
    capability = CapabilityManager(projector.state).capability_for(principal)
    if capability is None:
        return None
    actor_key = capability.actor or principal
    context = detach_projection(decision_context_for_capability(decision, capability))
    if decision.kind == "combat.attackers" and "attack" in capability.allowed_actions:
        context["allows_empty_attack"] = captured_allows_empty_declaration(
            context.get("declaration_constraints"),
        )
    projector._present_resolution_choice(decision, context, principal)
    from .match_artwork_subject import present_attacker_previews
    present_attacker_previews(context, decision, capability.actor, projector.state.cards.values(),
                              projector._event_card_public, lambda card: projector._card_visible(card, principal))
    if decision.kind == "trigger.order":
        projector._present_trigger_order(decision, context, capability.actor)
    from .rules.mana_pool_payment import mana_pool_choice_context

    context = mana_pool_choice_context(projector.state, capability.actor, decision.kind, context)
    from .land_entry_coordination import offer_land_entry_payment_recovery
    offer_land_entry_payment_recovery(projector.state, decision, capability.actor, context)
    if principal not in {"analyst", "admin"}:
        context = visible_decision_payload(projector.state, actor_key, context)
    if principal == f"pilot:{capability.actor}":
        projector._present_authorized_library_choices(context, principal)
    if projector.unblockable_attackers_resolver and decision.kind in {"combat.attackers", "combat.blockers"}:
        attackers = (
            (context.get("declaration_constraints") or {}).get("domains")
            if decision.kind == "combat.attackers"
            else context.get("attackers")
        )
        if attackers and (unblockable := projector.unblockable_attackers_resolver(attackers)):
            context["unblockable_attackers"] = list(unblockable)
    if decision.kind == "replacement.order":
        from .commander_zones import present_commander_replacement_options

        present_commander_replacement_options(context, decision.continuation)
        if capability.actor and principal == f"pilot:{capability.actor}":
            from .choice_forms import present_pilot_replacement_options
            present_pilot_replacement_options(
                context, decision.continuation, state=projector.state, card_db=projector.card_db,
                actor=capability.actor, public_source=projector._event_public_source,
            )
    if decision.kind in {"search.exile_replacement", "exile.pile_choice"}:
        present_exile_options(context, decision.kind, projector.state.cards.values(), projector._event_card_public, projector._effective)
    labels: dict[str, str] = {}
    if decision.kind == "state.commander_zone" and context.get("origin") in {"graveyard", "exile"}:
        origin = context["origin"]
        commander = next((card for card in projector.state.cards.values()
                          if card.ref == context.get("commander")), None)
        name = (
            commander.printed_name if commander is not None and projector._card_visible(commander, principal)
            else "your commander"
        )
        context["prompt"] = f"Move {name} to the command zone?"
        labels = {"command": "Move to command zone", "remain": f"Leave in {'the ' if origin == 'graveyard' else ''}{origin}"}
    raw_actions = list(
        (context.get("legal") or {}).get("actions")
        or context.get("legal_actions")
        or (
            {"id": action, "action": action}
            for action in capability.allowed_actions
        )
    )
    legal_actions: list[dict[str, Any]] = []
    for raw_action in raw_actions:
        if not isinstance(raw_action, Mapping):
            continue
        action = detach_projection(dict(raw_action))
        action_id = action.get("id")
        if isinstance(action_id, str) and action_id in labels:
            action["label"] = labels[action_id]
        form = build_action_form(
            action,
            decision_kind=decision.kind,
            context=context,
        )
        if form is not None:
            if (decision.kind == "semantic.choice" and context.get("operation") == "fixed_library_selection"
                    and capability.actor and principal == f"pilot:{capability.actor}"):
                _present_library_bounds(decision, capability.actor, form)
            action["form"] = form
        legal_actions.append(action)
    if (decision.kind == "combat.damage" and capability.actor and principal == f"pilot:{capability.actor}"
            and projector.damage_offer_presenter is not None):
        projector.damage_offer_presenter(capability.actor, legal_actions)
    if decision.kind == "priority" and capability.actor and principal == f"pilot:{capability.actor}":
        if projector.priority_offer_presenter is not None:
            projector.priority_offer_presenter(capability.actor, legal_actions)
        from .mana_undo import project_mana_undo_state

        mana_undo = project_mana_undo_state(projector.state, capability.actor, legal_actions)
        if mana_undo is not None:
            context["mana_undo"] = mana_undo
    if (decision.kind == "priority" and "pass" in capability.allowed_actions
            and manual_main_priority(projector.state, capability.actor)):
        context["manual_main_priority"] = True
    if decision.kind == "priority" and principal.startswith("pilot:") and projector.counterable_stack_resolver:
        context.update(projector.counterable_stack_resolver(legal_actions))
    return {
        "cap": capability.token,
        "id": decision.decision_id,
        "kind": decision.kind,
        "actor": capability.actor,
        "allow": list(capability.allowed_actions),
        "legal_actions": legal_actions,
        "sim": 1 if decision.simultaneous else 0,
        "ctx": context,
    }


__all__ = [
    "_search_presentation",
    "present_authorized_library_choices",
    "present_resolution_choice",
    "present_trigger_order",
    "project_decision",
    "search_preview_cards",
]
