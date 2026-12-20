"""Apply a roller's optional life-paid adjustment after dice retention."""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
import json
from dataclasses import dataclass, replace
from functools import wraps

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_copy import copiable_oracle_id
from ..fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD, fixed_ordinary_token_name
from ..life_state import available_life_for_payment
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import PayLifeIntent
from .die_roll_occurrence import (
    DieModifier, FixedDieRollOccurrence, ModifierDecision, ModifierPlan, plan_fixed_die_roll,
)
from .retained_die_roll import _active_dice_sources, plan_replaced_game_die, publish_replaced_game_die
from quorune.native_rules import translated_wire as _generated_decode



ADJUSTMENT_CAPABILITY = "random.die.pay_life_adjust_one"
TOKEN_CAPABILITY = "trigger.event.controller_final_six"
ADJUSTMENT_EVENT = "random.dice.adjust"
FINAL_SIX_EVENT = "random.dice.final_six"
HANDLER = "random.dice.pay-life-adjust-one.v1"
ADJUSTMENT_FIELD = "life_paid_die_adjustment"
CONTINUATION_CONTEXT = "life_paid_die_adjustment_pending"
_BINDING = "die_adjustment_instruction"
TURN_FIELD = "life_paid_die_adjustment_used"
TOKEN_DEPENDENCIES = (TOKEN_CAPABILITY, "token.creation.fixed_definition", "trigger.placement.apnap")
_CHOICE = ContextVar("life_paid_die_adjustment", default=None)


def adjustment_descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": ADJUSTMENT_EVENT}


def final_six_trigger_condition():
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "result", "op": "eq", "value": 6},
    ]}


def final_six_token_effect():
    return {
        "op": "create_token", "controller": "$controller",
        "name": fixed_ordinary_token_name("Zombie Employee"), "quantity": 1,
        "characteristics": {
            "type_line": "Token Creature — Zombie Employee", TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
            "colors": ["B"], "power": "2", "toughness": "2",
        },
    }


def night_shift_runtime_dependencies(program):
    if program.event == ADJUSTMENT_EVENT or ADJUSTMENT_CAPABILITY in program.capability_dependencies:
        if (program.event != ADJUSTMENT_EVENT or program.active_zone != "battlefield"
                or len(program.handlers) != 1
                or FrozenMap(program.handlers[0]) != FrozenMap(adjustment_descriptor())
                or not program.ability_id.startswith("static:") or program.effects
                or program.event_condition is not None or program.target_schema is not None
                or program.cost_schema is not None or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("The dice adjustment requires its original static source and price")
        return (ADJUSTMENT_CAPABILITY,)
    if program.event != FINAL_SIX_EVENT and TOKEN_CAPABILITY not in program.capability_dependencies:
        return ()
    if (program.event != FINAL_SIX_EVENT or program.active_zone != "battlefield"
            or not program.ability_id.startswith("trigger:") or program.handlers
            or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(final_six_trigger_condition())
            or len(program.effects) != 1 or type(program.effects[0].get("quantity")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(final_six_token_effect())):
        raise ValueError("A final-six trigger requires one exact Zombie Employee token instruction")
    return TOKEN_DEPENDENCIES


@dataclass(frozen=True, slots=True)
class PaidDieAdjustment:
    source: str
    index: int
    delta: int

    def __post_init__(self):
        if (type(self.source) is not str or not self.source or type(self.index) is not int or self.index < 0
                or type(self.delta) is not int or self.delta not in {-1, 1}):
            raise ValueError("An applied die adjustment requires one source, retained index, and signed unit")

    def to_dict(self):
        return {"source": self.source, "index": self.index, "delta": self.delta}

    @classmethod
    def from_dict(cls, data):
        if cls is PaidDieAdjustment:
            native = _generated_decode("decode_paid_die_adjustment", data)
            if native is not None:
                return cls(**native)
        if not isinstance(data, Mapping) or set(data) != {"source", "index", "delta"}:
            raise ValueError("An applied die adjustment has a closed field set")
        return cls(data["source"], data["index"], data["delta"])


@dataclass(frozen=True, slots=True)
class DieAdjustmentSelection:
    stack: str
    pointer: int
    turn: int
    occurrence: FixedDieRollOccurrence
    applied: tuple[PaidDieAdjustment, ...] = ()
    source: str | None = None
    index: int | None = None
    delta: int = 0

    def __post_init__(self):
        if (type(self.stack) is not str or not self.stack
                or type(self.pointer) is not int or self.pointer < 0
                or type(self.turn) is not int or self.turn < 0
                or not isinstance(self.occurrence, FixedDieRollOccurrence)
                or self.occurrence.instruction_key != f"{self.stack}|{self.pointer}"
                or type(self.delta) is not int):
            raise ValueError("Invalid die adjustment instruction identity")
        plan = _night_shift_plan(self.occurrence, self.applied)
        seen_sources = {row.source for row in self.applied}
        if plan.finish().results != self.occurrence.results:
            raise ValueError("The die adjustment ledger does not produce the stored result")
        if self.source is None:
            if self.delta != 0 or self.index is not None:
                raise ValueError("Declining the adjustment cannot modify a die")
        elif (type(self.source) is not str or not self.source or self.source in seen_sources
              or self.delta not in {-1, 1}
              or type(self.index) is not int or not 0 <= self.index < len(self.occurrence.results)):
            raise ValueError("The adjustment must refer to one retained numerical result")

    def to_dict(self):
        occurrence = self.occurrence
        return {
            "schema_version": 1, "stack": self.stack, "pointer": self.pointer, "turn": self.turn,
            "seat": occurrence.seat, "sides": occurrence.sides, "samples": list(occurrence.samples),
            "ignored_indices": list(occurrence.ignored_indices), "results": list(occurrence.results),
            "applied": [entry.to_dict() for entry in self.applied],
            "source": self.source, "index": self.index, "delta": self.delta,
        }

    @classmethod
    def from_dict(cls, data):
        if (not isinstance(data, Mapping) or set(data) != {
            "schema_version", "stack", "pointer", "turn", "seat", "sides", "samples", "ignored_indices",
            "results", "applied", "source", "index", "delta",
        } or type(data["schema_version"]) is not int or data["schema_version"] != 1
                or any(not isinstance(data[key], (list, tuple)) for key in ("samples", "ignored_indices", "results", "applied"))):
            raise ValueError("The die adjustment continuation has an invalid field set")
        occurrence = FixedDieRollOccurrence(
            data["seat"], f"{data['stack']}|{data['pointer']}", data["sides"],
            tuple(data["samples"]), tuple(data["ignored_indices"]), tuple(data["results"]),
        )
        applied = tuple(PaidDieAdjustment.from_dict(entry) for entry in data["applied"])
        return cls(data["stack"], data["pointer"], data["turn"], occurrence, applied,
                   data["source"], data["index"], data["delta"])


def _night_shift_plan(occurrence, applied, *, pending=None):
    """Adapt the existing v1 payment ledger without changing its wire format."""
    if not isinstance(applied, tuple) or any(not isinstance(row, PaidDieAdjustment) for row in applied):
        raise ValueError("The die adjustment ledger must contain immutable payments")
    natural = replace(occurrence, results=occurrence.retained_natural_results)
    effects = tuple(DieModifier(row.source, row.index, row.delta, optional=True, life=1) for row in applied)
    if pending is not None:
        effects += (DieModifier(pending.source, pending.index, pending.delta, optional=True, life=1),)
    # V1 contains only signed changes. No random draws occur during reconstruction.
    return ModifierPlan(natural, effects, seed=None,
                        decisions=tuple(ModifierDecision(row.source, True) for row in applied))


def _valid_modifier_bundle(bundle):
    return isinstance(bundle, Mapping) and all(
        color in set("WUBRGC") and type(amount) is int and amount >= 0
        for color, amount in bundle.items()
    )


def commit_die_modifier(host, plan, actor, decision, *, mana_response=None):
    """Commit one roller decision. The caller owns the authoritative pending plan."""
    effect = plan.validate_choice(actor, decision)

    def committed():
        return replace(plan, decisions=(*plan.decisions, decision))

    if mana_response is not None and not (decision.accept and effect.generic_mana):
        raise ValueError("Unexpected mana for this modifier")
    if not decision.accept or not (effect.generic_mana or effect.life):
        return plan.choose(actor, decision)
    if effect.generic_mana:
        from ..cost_payments import pay_for_cost

        if (not isinstance(mana_response, Mapping)
                or mana_response.get("pay") not in ("manual", "auto")
                or set(mana_response) - {"pay", "mana", "payment"}
                or (mana_response["pay"] == "auto" and len(mana_response) != 1)):
            raise ValueError("Choose how to pay the die modifier")
        if mana_response["pay"] == "manual":
            payment = mana_response.get("payment")
            steps = mana_response.get("mana", ())
            if (not _valid_modifier_bundle(payment)
                    or sum(payment.values()) != effect.generic_mana
                    or not isinstance(steps, (tuple, list))
                    or any(not isinstance(step, Mapping) or type(step.get("source")) is not str
                           or not step["source"]
                           or ("bundle" in step and not _valid_modifier_bundle(step["bundle"]))
                           for step in steps)):
                raise ValueError("Invalid modifier payment declaration")
        # Use the normal mana activation planner, including explicit source
        # selections. Invalid spending rolls back activations and their events.
        with host.transaction():
            pay_for_cost(host, actor, {"GENERIC": effect.generic_mana}, mana_response)
            return committed()
    if effect.life:
        if available_life_for_payment(host, actor) < effect.life:
            raise ValueError("Insufficient life to modify the die")
        # Resolve a possible deterministic reroll before spending life.
        resolved = committed()
        host.pay_life_intent(PayLifeIntent(actor, actor, effect.life, "night_shift_die_adjustment"))
        return resolved


class DieAdjustmentChoiceRequired(Exception):
    def __init__(self, selection, sources):
        self.selection = selection
        self.sources = sources


def _adjustment_offer(selection, sources, original_effect):
    from .retained_die_roll import SELECTION_FIELD

    base_effect = {key: value for key, value in original_effect.items() if key != SELECTION_FIELD}
    options = [{"id": "decline", "label": "Keep the results"}]
    branches = {"decline": [{**base_effect, ADJUSTMENT_FIELD: selection.to_dict()}]}
    for source in sources:
        for index, value in enumerate(selection.occurrence.results):
            for delta in (-1, 1):
                signed = f"{delta:+d}"
                choice = f"{source.ref}:die:{index + 1}:{signed}"
                payment = PaidDieAdjustment(source.logical_object_id, index, delta)
                # Preview the same immutable ledger used to validate a resumed choice.
                preview = _night_shift_plan(selection.occurrence, (*selection.applied, payment)).finish()
                options.append({
                    "id": choice,
                    "label": f"{source.printed_name} ({source.ref}): Pay 1 life to change die {index + 1} from {value} to {preview.results[index]}",
                })
                chosen = replace(selection, source=source.logical_object_id, index=index, delta=delta)
                branches[choice] = [{**base_effect, ADJUSTMENT_FIELD: chosen.to_dict()}]
    values = ", ".join(str(value) for value in selection.occurrence.results)
    return {
        "op": "choose_option", "player": selection.occurrence.seat,
        "prompt": f"Retained die results: {values}. You may pay 1 life to change one result by 1.",
        "options": options, "then_by_choice": branches,
    }


def with_night_shift_die_choice(bind):
    """Resume the original numeric instruction from a sealed post-roll choice."""
    @wraps(bind)
    def wrapped(host, item, raw_effect, *, instruction_pointer=0):
        from ..semantic_runtime.context import SemanticNodeError

        selected = None
        if ADJUSTMENT_FIELD in raw_effect:
            try:
                selected = DieAdjustmentSelection.from_dict(raw_effect[ADJUSTMENT_FIELD])
                if ((selected.stack, selected.occurrence.seat, selected.turn)
                        != (item.ref, item.controller, host.state.turn_sequence)):
                    raise ValueError("The die adjustment belongs to another resolving instruction")
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            instruction_pointer = selected.pointer
            raw_effect = {key: value for key, value in raw_effect.items() if key != ADJUSTMENT_FIELD}
        token = _CHOICE.set(selected)
        try:
            return bind(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except DieAdjustmentChoiceRequired as exc:
            return _adjustment_offer(exc.selection, exc.sources, raw_effect)
        finally:
            _CHOICE.reset(token)
    return wrapped


def _available_adjustments(host, player):
    from ..semantic_runtime.self_entry_counters import program_static_component_is_applicable

    sources = tuple(host._semantic_event_sources(zones={"battlefield"}))
    if not sources or available_life_for_payment(host, player) < 1:
        return ()
    available = []
    turn = host.state.turn_sequence
    for source in sources:
        if source.controller != player or source.zone != "battlefield" or source.phased_out:
            continue
        used = source.annotations.get(TURN_FIELD)
        if used == {"incarnation": source.logical_object_id, "turn": turn}:
            continue
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(source)):
            if (program.event == ADJUSTMENT_EVENT and program.active_zone == "battlefield"
                    and host.semantic_program_is_current_trusted(program)
                    and program_static_component_is_applicable(host, program, source)
                    and night_shift_runtime_dependencies(program)):
                available.append(source)
                break
    return tuple(sorted(available, key=lambda source: (source.zone_timestamp, source.ref)))


def _finish_roll(host, item, occurrence, pointer, ordinal, adjustment, report_modifier, deferred, applied):
    from .retained_die_roll import roll_key

    occurrence = replace(occurrence, instruction_key=roll_key(item, pointer, ordinal),
                         results=tuple(value + adjustment for value in occurrence.results))
    item.context.pop(CONTINUATION_CONTEXT, None)
    item.context.pop(_BINDING, None)
    if deferred is not None:
        deferred.append(DieAdjustmentSelection(item.ref, pointer, host.state.turn_sequence,
                                              occurrence, applied))
        return occurrence
    return _publish_final(host, item, occurrence, pointer, ordinal, report_modifier, applied=applied)


def _publish_final(host, item, occurrence, pointer, ordinal, report_modifier, *, publish_event=True, applied=()):
    publish_replaced_game_die(host, item, occurrence, instruction_pointer=pointer, ordinal=ordinal,
                              report_modifier=report_modifier, publish_event=publish_event,
                              paid_shifts=tuple((row.index, row.delta) for row in applied))
    if 6 not in occurrence.results:
        return occurrence
    observers = tuple(
        source for source in host._semantic_event_sources(zones={"battlefield"})
        if source.controller == occurrence.seat and source.zone == "battlefield" and not source.phased_out
        and any(program.event == FINAL_SIX_EVENT and program.active_zone == "battlefield"
                and host.semantic_program_is_current_trusted(program)
                for program in host.semantics.programs_for_oracle(copiable_oracle_id(source)))
    )
    if observers:
        for index, result in enumerate(occurrence.results):
            if result == 6:
                host._dispatch_semantic_event(FINAL_SIX_EVENT, {
                    "player": occurrence.seat, "stack": item.ref, "instruction_pointer": pointer,
                    "retained_index": index, "result": result,
                }, sources=observers)
    return occurrence


def _validate_pending_roll(host, item, selection, ordinal=1, count=1, sample_key=None):
    pending = item.context.get(CONTINUATION_CONTEXT)
    expected = replace(selection, source=None, index=None, delta=0)
    if (not isinstance(pending, Mapping)
            or DieAdjustmentSelection.from_dict(pending) != expected
            or FrozenMap(pending) != FrozenMap(expected.to_dict())):
        raise ValueError("The selected die does not match the sealed retained roll")
    _validate_samples(host, item, selection, ordinal, count, sample_key)


def _validate_samples(host, item, selection, ordinal, count, sample_key):
    from .retained_die_roll import roll_key
    occurrence = selection.occurrence
    # Reconstruct from trusted sources, never a reply-controlled sample count.
    extra, _ = _active_dice_sources(host, occurrence.seat)
    natural = plan_fixed_die_roll(
        occurrence.sides, seed=host.state.config.seed, instruction_key=sample_key or roll_key(item, selection.pointer, ordinal), rolls=count,
        seat=occurrence.seat, extra_rolls=extra, ignore_lowest=extra,
    )
    # Either tied index may be retained. Compare faces, not tie-break indices.
    if (natural.samples != occurrence.samples
            or sorted(natural.results) != sorted(occurrence.retained_natural_results)):
        raise ValueError("The sealed natural samples do not match their resolving instruction")


def roll_adjusted_game_die(host, item, *, sides, instruction_pointer, ordinal=1, count=1, adjustment=0,
                           agreement=None, report_modifier=False, sample_key=None, _deferred=None):
    from .random_selection import RollPlan
    from .retained_die_roll import roll_key

    instruction = RollPlan(sides, count, adjustment)
    instruction.require_method(host, item.controller, agreement)
    key = roll_key(item, instruction_pointer, ordinal)
    # Legacy single rolls retain their v1 context. Extended instructions
    # also seal their repeat and method, even if sampled faces coincide.
    binding = None
    if type(report_modifier) is not bool:
        raise ValueError("Invalid modifier publication mode")
    if ordinal != 1 or count != 1 or adjustment or agreement is not None or report_modifier:
        method = None if agreement is None else (
            getattr(host.state, "game_id", None), sorted(agreement.approvals),
            agreement.outcomes, agreement.weights,
        )
        binding = json.dumps([key, sides, count, adjustment, method, report_modifier], separators=(",", ":"))
    if sample_key is not None:
        if type(sample_key) is not str or not sample_key:
            raise ValueError("Missing linked sampling key")
        binding = json.dumps([binding, key, sample_key], separators=(",", ":"))
    from .retained_die_roll import _SELECTION
    selected = _CHOICE.get()
    if selected is not None and _SELECTION.get() is not None:
        raise ValueError("Cannot select retained dice during an adjustment")
    applied = ()
    if selected is None:
        if CONTINUATION_CONTEXT in item.context or _BINDING in item.context:
            raise ValueError("A retained die is waiting for its adjustment choice")
        occurrence = plan_replaced_game_die(
            host, item, sides=sides, instruction_pointer=instruction_pointer, ordinal=ordinal, count=count,
            sample_key=sample_key, choice_binding=binding,
        )
        # V1 stores the base pointer. Replay draws from the trusted repeat ordinal.
        occurrence = replace(occurrence, instruction_key=roll_key(item, instruction_pointer, 1))
    else:
        if item.context.get(_BINDING) != binding:
            raise ValueError("Changed die instruction or substitute agreement")
        occurrence = selected.occurrence
        if (selected.pointer, occurrence.sides) != (instruction_pointer, sides):
            raise ValueError("The die adjustment changed its resolving instruction or die")
        _validate_pending_roll(host, item, selected, ordinal, count, sample_key)
        applied = selected.applied
        if selected.source is None:
            return _finish_roll(host, item, occurrence, instruction_pointer, ordinal, adjustment, report_modifier, _deferred, applied)
        eligible = _available_adjustments(host, occurrence.seat)
        source = next((row for row in eligible if row.logical_object_id == selected.source), None)
        if source is None:
            raise ValueError("The chosen life-paid die adjustment is no longer available")
        payment = PaidDieAdjustment(selected.source, selected.index, selected.delta)
        plan = _night_shift_plan(occurrence, selected.applied, pending=payment)
        trusted = replace(plan, original=replace(plan.original, instruction_key=key))
        committed = PendingModifiers(trusted, selected.turn).resume(
            host, item, instruction_pointer, item.controller,
            ModifierDecision(payment.source, True), ordinal=ordinal,
        ).plan
        source.annotations[TURN_FIELD] = {"incarnation": source.logical_object_id, "turn": selected.turn}
        occurrence = replace(committed.finish(), instruction_key=occurrence.instruction_key)
        applied = (*selected.applied, payment)
    sources = _available_adjustments(host, occurrence.seat)
    if sources:
        selection = DieAdjustmentSelection(item.ref, instruction_pointer, host.state.turn_sequence, occurrence, applied)
        if binding is not None:
            item.context[_BINDING] = binding
        item.context[CONTINUATION_CONTEXT] = selection.to_dict()
        raise DieAdjustmentChoiceRequired(selection, sources)
    return _finish_roll(host, item, occurrence, instruction_pointer, ordinal, adjustment, report_modifier, _deferred, applied)


@dataclass(frozen=True, slots=True)
class PendingModifiers:
    """Trusted resolution state. Only the actor, choice and payment are reply data."""

    plan: ModifierPlan
    turn: int

    def resume(self, host, item, pointer, actor, decision, *, ordinal=1, mana_response=None):
        from .retained_die_roll import roll_key

        original = self.plan.original
        if (type(actor) is not str or actor not in host.state.players
                or type(self.turn) is not int or type(host.state.turn_sequence) is not int
                or host.state.turn_sequence != self.turn or actor != item.controller
                or (self.plan.seed is not None and (type(host.state.config.seed) is not int
                                                    or self.plan.seed != host.state.config.seed))
                or original.instruction_key != roll_key(item, pointer, ordinal)):
            raise ValueError("Stale die modifier continuation")
        committed = commit_die_modifier(host, self.plan, actor, decision, mana_response=mana_response)
        return replace(self, plan=committed)
