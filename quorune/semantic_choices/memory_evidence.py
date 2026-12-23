"""A committed combat hit, ordered player mill and a separate evidence payment."""

from dataclasses import dataclass
from ..errors import GameRuleError
from ..reflexive_trigger_model import CollectEvidenceIntent
from ..replacement.immutable import FrozenMap
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion


OPERATION = "memory_vampire_reflexive_cast"
CAPABILITY = "trigger.combat_damage.mill_collect_evidence_9_free_graveyard_cast"
CHILD = "defending_graveyard_cast_version"


def bind_memory_damage(item, effect):
    ctx = item.context
    amount = ctx.get("amount")
    if (type(effect.get("schema_version")) is int and effect["schema_version"] == 2
            and dict(effect) == {"op": OPERATION, "schema_version": 2, "player": item.controller,
                                 "defender": ctx.get("target"), "evidence_amount": 9}
            and item.kind == "triggered_ability" and ctx.get("currently_resolving") is True
            and ctx.get("event") == "damage.dealt" and ctx.get("combat") is True):
        return effect
    if (item.kind != "triggered_ability" or ctx.get("currently_resolving") is not True
            or ctx.get("target_kind") != "player" or ctx.get("combat") is not True
            or type(amount) is not int or amount <= 0 or not ctx.get("target")
            or set(effect) != {"op", "schema_version", "player", "players", "evidence_amount"}
            or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
            or effect["player"] != "$controller" or effect["players"] != "$targets"
            or effect["evidence_amount"] != 9 or type(effect["evidence_amount"]) is not int):
        raise GameRuleError("Expected the original combat damage to a player")
    return {**effect, "amount": amount, "defender": ctx["target"]}


@dataclass(frozen=True, slots=True)
class MemoryEvidenceChoice:
    operation: str = OPERATION
    handler_id: str = "choice.mill.collect-evidence-reflexive.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.12", "608.2b", "701.59")
    capability_dependencies: tuple[str, ...] = (
        CAPABILITY, "zone.mill.fixed", "trigger.reflexive.fixed_action_result",
        "casting.resolution.targeted_graveyard",
    )
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "players", "amount", "evidence_amount", "defender", "_cards", "_parent",
    )
    private_data: tuple[str, ...] = ("controller evidence selection",)
    projected_fields: tuple[str, ...] = ("prompt", "cards", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("CollectEvidenceIntent", "collect_evidence", "enqueue_reflexive_occurrences")
    replay_fixture: str = "memory-evidence-nine"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_p1_29_e2e",)

    def prepare(self, effect, context):
        actor = context.actor
        if (actor != context.stack_controller or effect.get("player") != actor
                or effect.get("op") != self.operation or effect.get("evidence_amount") != 9
                or type(effect.get("schema_version")) is not int or not effect.get("defender")):
            raise SemanticChoiceError("Evidence lost its original controller or damage recipient")
        if effect["schema_version"] == 1:
            seats = tuple(effect["players"])
            amount = effect["amount"]
            if (type(amount) is not int or amount <= 0 or len(set(seats)) != len(seats)
                    or any(seat not in context.query.active_seats for seat in seats)):
                raise SemanticChoiceError("Invalid combat mill recipients")
            mill = tuple(FrozenMap({"op": "mill", "player": seat, "count": amount})
                         for seat in context.query.active_seats if seat in seats)
            payment = FrozenMap({"op": self.operation, "schema_version": 2, "player": actor,
                                 "defender": effect["defender"], "evidence_amount": 9})
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Mill the chosen players before offering evidence.",
                prepend_effects=(*mill, payment),
            )
        if effect["schema_version"] != 2:
            raise SemanticChoiceError("Unknown evidence stage")
        rows = tuple(row for row in context.query.objects(zones=("graveyard",), owner=actor)
                     if row.physical_card and not row.token)
        if sum(row.mana_value for row in rows) < 9:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="There is not enough evidence in the graveyard.",
            )
        choice = ObjectChoice(field_name="cards", legal_refs=tuple(row.ref for row in rows),
                              zones=("graveyard",), minimum=0, maximum=len(rows), optional=True,
                              visibility="actor_private", owner_relation="you")
        request = SemanticChoiceRequest("Collect evidence 9, or choose no cards to decline.", choice,
            public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation,
                "cards": [{"ref": row.ref, "name": row.printed_name} for row in rows]}))
        stored = FrozenMap({**effect, "_parent": context.stack_ref,
                            "_cards": {row.ref: row.logical_object_id for row in rows}})
        return SemanticChoicePreparation(request, stored)

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect["player"]
        refs = response.get("cards")
        if (set(response) - {"action", "action_id", "choice_schema", "cards"}
                or continuation.stack_ref != effect["_parent"] or actor != continuation.semantic_frame.controller
                or effect["schema_version"] != 2 or effect["evidence_amount"] != 9
                or not isinstance(refs, (list, tuple)) or any(type(r) is not str for r in refs)
                or len(refs) != len(set(refs))):
            raise SemanticChoiceError("Invalid evidence selection")
        if not refs:
            return SemanticChoiceCompletion()
        chosen = []
        total = 0
        for ref in refs:
            card = query.object(ref, zones=("graveyard",))
            if (card is None or card.owner != actor or card.token or not card.physical_card
                    or card.logical_object_id != effect["_cards"].get(ref)):
                raise SemanticChoiceError("Evidence selection is stale")
            total += card.mana_value
            chosen.append((ref, card.logical_object_id))
        if total < 9:
            raise SemanticChoiceError("Collect evidence requires mana value nine or more")
        return intent_completion(
            intent=CollectEvidenceIntent(
                actor, continuation.stack_ref, effect["defender"], tuple(chosen)),
        )


def child_effect():
    return {"op": "cast_targeted_graveyard_spell", "player": "$controller", "card": "$target.0",
            "owner_relation": "opponent", "exile_on_graveyard": False, CHILD: 1}


def pay_and_queue(host, intent):
    from ..rules.collect_evidence import collect_evidence, offer_evidence
    from ..rules.memory_vampire import memory_vampire_evidence_cost
    from ..reflexive_trigger_model import ReflexiveTriggerProgram
    from ..rules.reflexive_triggers import _place_reflexive_trigger, _require_resolving_parent

    parent = next((x for x in host.state.stack if x.ref == intent.parent), None)
    _require_resolving_parent(host, parent)
    program = host.semantics.get(parent.semantic_key)
    if (not program or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or len(program.effects) != 1
            or program.effects[0].get("op") != OPERATION or parent.controller != intent.actor
            or parent.context.get("target") != intent.defender):
        raise GameRuleError("Evidence requires the original authorized damage trigger")
    cost = memory_vampire_evidence_cost()
    def eligible(card):
        return card.is_card_object and not card.face_down
    offer = offer_evidence(host, intent.actor, cost, can_exile=eligible)
    if offer is None:
        raise GameRuleError("Cannot pay evidence")
    selected = offer.choose(tuple(ref for ref, _ in intent.cards))
    if {(r.ref, r.logical_object_id) for r in selected.cards} != set(intent.cards):
        raise GameRuleError("The selected evidence changed identity")
    with host.transaction():
        collect_evidence(host, intent.actor, cost, selected, can_exile=eligible)
        if intent.defender not in host.active_seats:
            return None
        schema = {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "opponent",
                  "owner_seat": intent.defender, "types_none": ["land"], "count": 1}
        child = ReflexiveTriggerProgram((child_effect(),), schema, ("targeted-resolving-graveyard-cast",))
        return _place_reflexive_trigger(host, parent, child, source_id=parent.source_object_id,
            source_context={"evidence_parent_key": parent.semantic_key, "defending_player": intent.defender})
