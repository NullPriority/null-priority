"""Capture each public library top before resolving the shared reveal in APNAP order."""

from ..carddb_characteristics import library_reveal_printed_identity
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from ..rules.revealed_library_top import RevealedMaximumDamage
from ..semantic_runtime import RevealLibraryCardsIntent
from ..semantic_runtime.intents import RevealEachLibraryTopIntent


from ..errors import GameRuleError
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap, thaw_value
from ..stack_target_change_model import GreatestRevealTargetChange, TARGET_CHOICE_EVENT

_REVEAL_RESULT = "committed_target_choice_reveal"


def _reveal_parent(host, item):
    from ..rules.stack_target_change_shapes import is_closed_greatest_reveal_target_change
    from ..stack_resolution import require_live_resolution_item

    if item is None or not item.semantic_key:
        raise GameRuleError("Missing target choice observer")
    require_live_resolution_item(host, item)
    program = host.semantics.get(item.semantic_key)
    frame = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_greatest_reveal_target_change(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets or item.modes or not item.source_object_id
            or frame.get("currently_resolving") is not True or frame.get("event") != TARGET_CHOICE_EVENT
            or frame.get("source_zone") != "battlefield" or item.controller not in host.active_seats
            or frame.get("chooser") not in host.state.players or frame.get("stack_controller") not in host.state.players
            or not all(type(frame.get(k)) is str and frame[k] for k in ("stack", "stack_kind", "stack_id"))
            or frame["stack"] == item.ref):
        raise GameRuleError("A target change needs its live, trusted target-choice trigger")
    return GreatestRevealTargetChange(frame["stack"], program.effects[0]["excluded_name"])


def _affected_stack_item(host, item):
    from ..stack_resolution import require_live_resolution_item

    context = item.context
    target = next((other for other in host.state.stack if other.ref == context["stack"]), None)
    if target is None or target.stack_id != context["stack_id"] or target.kind != context["stack_kind"]:
        return None
    require_live_resolution_item(host, target)
    return target


def prior_target_assignment(target):
    return FrozenMap({
        "controller": target.controller, "targets": tuple(target.targets),
        "target_groups": target.context.get("target_groups") or {},
        "target_snapshots": target.context.get("target_snapshots") or {},
    })


def require_reveal_target_effect(host, item, effect, actor):
    from ..stack_target_change_model import GREATEST_REVEAL_FIELD

    bound = _reveal_parent(host, item)
    if type(effect.get(GREATEST_REVEAL_FIELD)) is not int or effect[GREATEST_REVEAL_FIELD] != 1:
        raise GameRuleError("Wrong target change instruction version")
    if "reveals" not in effect:
        if (_REVEAL_RESULT in item.context or actor != item.controller
                or FrozenMap(effect) != FrozenMap(bound.effect)):
            raise GameRuleError("Wrong original reveal instruction")
        return
    saved = item.context.get(_REVEAL_RESULT)
    public = FrozenMap({k: v for k, v in effect.items() if k not in {"_prior_assignment", "_target_schema"}})
    if (not saved or saved.get("source") != item.stack_id or saved.get("stack") != item.context["stack_id"]
            or public != FrozenMap(saved["effect"]) or actor != public.get("player") or actor not in host.active_seats
            or bound.committed(public["reveals"]).effects != (public,)):
        raise GameRuleError("Wrong committed reveal or responder")
    target = _affected_stack_item(host, item)
    if (target is None or target.controller != saved["controller"]
            or "_prior_assignment" in effect and FrozenMap(effect["_prior_assignment"]) != prior_target_assignment(target)):
        raise GameRuleError("The original target assignment changed")


def require_reveal_target_intent(host, intent, target):
    from ..stack_resolution import live_resolution_item

    parent = live_resolution_item(host, intent.source_stack_ref)
    saved = parent.context.get(_REVEAL_RESULT)
    if (not saved or intent.prior_assignment != prior_target_assignment(target)
            or intent.target_stack_ref != parent.context.get("stack")
            or intent.excluded_name != saved["effect"]["excluded_name"]):
        raise GameRuleError("Unbound target change")
    require_reveal_target_effect(host, parent, saved["effect"], intent.actor)
    from .target_change_reveal import materialize_greatest_reveal_targets

    previous = intent.prior_assignment
    submitted = [
        {"retain": i}
        if ref == previous["targets"][i] and intent.target_snapshots[ref] == previous["target_snapshots"].get(ref)
        else {"ref": ref}
        for i, ref in enumerate(intent.targets)
    ]
    _, results = materialize_greatest_reveal_targets(host, saved["effect"], {"targets": submitted})
    current = results.get(f"{target.controller}:{target.ref}")
    if (not current or tuple(current["targets"]) != intent.targets
            or FrozenMap(current["groups"]) != intent.target_groups
            or FrozenMap(current["snapshots"]) != intent.target_snapshots):
        raise GameRuleError("The target change is no longer authorized")


def reveal_each_library_top(host, intent: RevealEachLibraryTopIntent) -> CommittedQuantityFollowup:
    host._require_seat(intent.actor, in_game=True)

    compare = isinstance(intent.followup, GreatestRevealTargetChange)
    values = []
    if compare:
        resolving = [row for row in host.state.stack if row.context.get("currently_resolving") is True
                     and row.context.get("event") == TARGET_CHOICE_EVENT
                     and row.context.get("stack") == intent.followup.stack]
        if len(resolving) != 1:
            raise GameRuleError("The simultaneous reveal requires one current trigger")
        parent = resolving[0]
        require_reveal_target_effect(host, parent, intent.followup.effect, intent.actor)

    maximum = 0
    reveals = []
    land_count = 0
    for seat in host.apnap_order():
        library = host.state.players[seat].zones["library"]
        if not library:
            continue
        card = host.state.cards[library[-1]]
        record = host.card_db.by_oracle_id(card.oracle_id)
        name, type_line = library_reveal_printed_identity(record)
        if compare:
            try:
                value = public_mana_value(host._effective_card_data(card))
            except (ValueError, TypeError, OverflowError) as exc:
                raise GameRuleError("Invalid revealed card mana value") from exc
            values.append((seat, card.ref, value))
        if isinstance(intent.followup, RevealedMaximumDamage):
            value = host._effective_card_data(card)["mana_value"]
            if type(value) not in (int, float) or value < 0 or value % 1:
                raise ValueError("Invalid revealed card mana value")
            maximum = max(maximum, int(value))
        land_count += "land" in host._type_parts(type_line)[0]
        reveals.append((seat, card.ref, name))

    for seat, ref, name in reveals:
        host.reveal_library_cards_intent(
            RevealLibraryCardsIntent(intent.actor, seat, seat, (ref,), intent.reason, public=True),
            public_top_name=name,
        )
    if compare:
        result = intent.followup.committed(tuple(values))
        target = _affected_stack_item(host, parent)
        if not result.effects or target is None or not target.targets:
            return CommittedQuantityFollowup(())
        parent.context[_REVEAL_RESULT] = {
            "source": parent.stack_id, "stack": target.stack_id, "controller": target.controller,
            "effect": thaw_value(result.effects[0]),
        }
        return result
    if isinstance(intent.followup, RevealedMaximumDamage):
        return intent.followup.committed(maximum)
    return intent.followup.from_revealed_counts(lands=land_count, nonlands=len(reveals) - land_count)
