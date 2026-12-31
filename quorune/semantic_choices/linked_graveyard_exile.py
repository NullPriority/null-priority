"""APNAP public graveyard selections, followed by the controller's separate option."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap, immutable_fingerprint
from ..rules import linked_graveyard_combat as linked
from .context import require_private_checkpoint, round_answer, round_binding, round_checkpoint
from .model import (
    ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError, automatic_preparation, requested_preparation,
)


def _pair(key, trigger_key):
    try:
        return linked.choice_binding(key, trigger_key)
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError("Invalid linked activation or companion slot") from exc


def _round(query, stack, controller, program, phase, prior, trigger_key):
    key, version = program
    source, bound = round_binding(query, stack, controller, key)
    origin = query.resolution_source
    if (type(key) is not str or type(version) is not int or version < 1
            or source is None or source.kind not in ("activated_ability", "activated_ability_copy")
            or source.targets or origin is None or not origin.object_id or not origin.logical_object_id
            or phase not in ("opponents", "self") or not isinstance(prior, (tuple, list))):
        raise SemanticChoiceError("Graveyard selection requires its original untargeted activation")
    pair = _pair(key, trigger_key)
    cards = tuple(row for row in query.objects(zones=("graveyard",)) if row.physical_card)
    groups = linked.eligible_groups(phase, controller, tuple(query.apnap_order), query.team_groups, cards)
    if not groups and not prior:
        return None
    if len(prior) >= len(groups) or any(pick not in rows for pick, (_, rows) in zip(prior, groups)):
        raise SemanticChoiceError("Invalid or stale prior graveyard selections")
    player, options = groups[len(prior)]
    checkpoint = round_checkpoint({
        **linked.choice_instruction(pair, trigger_key, phase), "player": player, "prior": prior, "groups": groups,
        "stack": stack, "source": bound, "controller": controller,
    }, program)
    optional = phase == "self"
    choice = ObjectChoice("objects", tuple(row["ref"] for row in options), ("graveyard",),
                          minimum=0 if optional else 1, optional=optional, owner_relation="you")
    return checkpoint, choice


def _revalidate(saved, query, stack, controller, program):
    require_private_checkpoint(saved)
    result = _round(query, stack, controller, program, saved.get(linked.FIELD), saved.get("prior"),
                    saved.get(linked.COMPANION))
    if result is None or immutable_fingerprint(result[0]) != immutable_fingerprint(saved):
        raise SemanticChoiceError("Stale graveyard choice, source or responder")
    return result[1]


@dataclass(frozen=True, slots=True)
class LinkedGraveyardExileChoiceHandler:
    operation: str = linked.CHOICE
    handler_id: str = "choice.exile.linked-graveyard.v1"
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "101.4b", "406.1", "607.2a", "608.2c")
    capability_dependencies: tuple[str, ...] = linked.ACTIVATION_DEPS
    continuation_fields: tuple[str, ...] = (
        linked.FIELD, linked.COMPANION, "binding_id", "schema_version", "player", "prior", "groups", "stack", "source",
        "controller", "_checkpoint_version", "_digest",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "previous", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SemanticChoiceCompletion.prepend_effects", "move_if_in_zone")
    replay_fixture: str = "linked-graveyard-apnap-and-controller"
    test_modules: tuple[str, ...] = ("tests.test_linked_exile_activations",)

    def prepare(self, effect, context):
        phase = effect.get(linked.FIELD)
        program = context.semantic_program_id, context.semantic_program_version
        scope = context.query, context.stack_ref, context.stack_controller, program
        if "prior" in effect:
            saved = FrozenMap(effect)
            choice = _revalidate(saved, *scope)
            if context.actor != saved["player"]:
                raise SemanticChoiceError("Wrong graveyard responder")
        else:
            trigger_key = effect.get(linked.COMPANION)
            result = _round(*scope, phase, (), trigger_key)
            pair = _pair(program[0], trigger_key)
            if (type(effect.get("schema_version")) is not int or context.actor != context.stack_controller
                    or FrozenMap(effect) != FrozenMap(linked.choice_instruction(pair, trigger_key, phase))):
                raise SemanticChoiceError("Malformed initial graveyard selection")
            if result is None:
                return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No eligible graveyard cards")
            saved, choice = result
        return requested_preparation(
            prompt=("You may exile a card from your graveyard." if phase == "self"
                    else "Exile a card from your graveyard."),
            choice=choice, continuation_effect=saved,
            public_context=FrozenMap({
                "stack": context.stack_ref, "player": saved["player"], "operation": self.operation,
                "previous": [{"player": row["owner"], "card": row["ref"]} for row in saved["prior"]],
            }),
        )

    def complete(self, continuation, response, query):
        saved, frame = continuation.effect, continuation.semantic_frame
        program = frame.semantic_program_id, frame.semantic_program_version
        choice = _revalidate(saved, query, continuation.stack_ref, frame.controller, program)
        phase, pair = saved[linked.FIELD], saved["binding_id"]
        trigger_key = saved[linked.COMPANION]
        expected = (FrozenMap(linked.choice_instruction(pair, trigger_key, "self")),) if phase == "opponents" else ()
        if (continuation.handler_id != self.handler_id or type(continuation.handler_version) is not int
                or continuation.handler_version != self.schema_version or frame.stack_object != continuation.stack_ref
                or immutable_fingerprint(continuation.remaining) != immutable_fingerprint(expected)
                or query.target_chooser != saved["player"]):
            raise SemanticChoiceError("Wrong linked continuation, phase or responder")
        refs = round_answer(response, choice)
        if (not isinstance(refs, (tuple, list)) or not choice.minimum <= len(refs) <= 1
                or any(type(ref) is not str or ref not in choice.legal_refs for ref in refs)):
            raise SemanticChoiceError("Choose only an offered card from your own graveyard")
        if not refs:
            return SemanticChoiceCompletion()
        prior, groups = saved["prior"], saved["groups"]
        selected = next(row for row in groups[len(prior)][1] if row["ref"] == refs[0])
        picks = (*prior, selected)
        if len(picks) < len(groups):
            next_round, _ = _round(query, continuation.stack_ref, frame.controller, program, phase, picks, trigger_key)
            return SemanticChoiceCompletion(repeat_effect=next_round)
        origin = query.resolution_source
        move = linked.move_instruction(pair, phase, continuation.stack_ref, origin.object_id,
                                       origin.logical_object_id, groups, picks)
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(move),))
