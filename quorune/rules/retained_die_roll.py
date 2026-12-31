from __future__ import annotations

"""Apply identical keep-highest replacements and publish the retained occurrence."""

from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import wraps

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..entry_copy import copiable_oracle_id
from ..replacement.immutable import FrozenMap
from .die_roll_occurrence import plan_fixed_die_roll
from .random_selection import log_numeric_result, public_roll_batch


REPLACEMENT_CAPABILITY = "random.die.controller_extra_ignore_lowest"
TRIGGER_CAPABILITY = "trigger.event.controller_retained_dice"
REPLACEMENT_EVENT = "random.dice.replace"
RETAINED_EVENT = "random.dice.retained"
ROLL_EVENT = "random.dice.rolled"
TOKEN_TEMPLATE = "controller-retained-dice-fixed-creature-token-v1"
HANDLER = "replacement.random.controller-extra-ignore-lowest.v1"
TRIGGER_TEMPLATE = "controller-retained-dice-source-counter-v1"
CLASS_DICE_TARGET_TEMPLATE = "class-retained-dice-controlled-target-menace-v1"
CLASS_DICE_TARGET_MECHANICS = ("cr-115-targets", "cr-611-continuous-effects", "menace")
SELECTION_FIELD = "retained_die_tie_selection"
_SELECTION = ContextVar("retained_die_tie_response", default=None)


def replacement_descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": REPLACEMENT_EVENT}


def source_counter_condition():
    return {"field": "player", "op": "eq", "value": "$source.controller"}


def source_counter_effect():
    return {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
            "counter": "+1/+1", "amount": 1}


def class_dice_target_result():
    return (
        {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
         "types_any": ["creature"], "controller_relation": "you"},
        (
            {"op": "modify_stats_until_end_of_turn", "card": "$target.0", "power": 2, "toughness": 0},
            {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Menace"},
        ),
    )


def class_dice_target_dependencies():
    from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
    from .node_capability_shapes import fixed_target_characteristics_node_capabilities

    schema, effects = class_dice_target_result()
    required = fixed_target_characteristics_node_capabilities(
        effects=effects, target_schema=schema, mechanic_ids=CLASS_DICE_TARGET_MECHANICS,
    )
    return (TRIGGER_CAPABILITY, "trigger.placement.apnap", *required,
            *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Menace"])


def retained_token_dependencies(effects, target_schema, mechanics):
    """One fixed creature definition per roll instruction, including nonnumeric rolls."""
    from ..keyword_capability_model import FIXED_KEYWORD_CAPABILITIES
    from ..replacement.immutable import thaw_value
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    if target_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    effect = thaw_value(effects[0])
    if (effect.get("op") != "create_token" or effect.get("controller") != "$controller"
            or type(effect.get("quantity")) is not int or not isinstance(effect.get("characteristics"), Mapping)
            or "Creature" not in str(effect["characteristics"].get("type_line", "")).split()):
        return ()
    required = fixed_token_creation_node_capabilities(
        effects=(effect,), target_schema=None, mechanic_ids=set(mechanics) - {CURRENT_ABILITY_FRAGMENT_COVERAGE},
    )
    if not required:
        return ()
    keywords = effect["characteristics"].get("keywords", ())
    if any(keyword not in FIXED_KEYWORD_CAPABILITIES for keyword in keywords):
        return ()
    intrinsic = (cap for keyword in keywords for cap in FIXED_KEYWORD_CAPABILITIES[keyword])
    return tuple(dict.fromkeys((TRIGGER_CAPABILITY, "trigger.placement.apnap", *required, *intrinsic)))


def retained_dice_runtime_dependencies(program):
    token = program.provenance.get("template_id") == TOKEN_TEMPLATE
    if not token and program.event != RETAINED_EVENT and TRIGGER_CAPABILITY not in program.capability_dependencies:
        return ()
    # CR 706.6–7: the published roll excludes ignored dice and includes planar symbols.
    # Numeric retention may be published separately for each kind in one instruction.
    if (program.event != (ROLL_EVENT if token else RETAINED_EVENT)
            or program.active_zone != "battlefield" or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(source_counter_condition())):
        raise ValueError("The retained dice trigger requires its exact controller and battlefield authority")
    if token:
        required = retained_token_dependencies(program.effects, program.target_schema, program.coverage)
        if not required:
            raise ValueError("The roll instruction requires a fixed controller creature token")
        return required
    if (program.target_schema is None and len(program.effects) == 1
            and FrozenMap(program.effects[0]) == FrozenMap(source_counter_effect())
            and type(program.effects[0]["amount"]) is int):
        return (TRIGGER_CAPABILITY, "counter.producer.fixed_effect", "trigger.placement.apnap")
    schema, effects = class_dice_target_result()
    if (isinstance(program.target_schema, Mapping) and type(program.target_schema.get("count")) is int
            and FrozenMap(program.target_schema) == FrozenMap(schema)
            and tuple(map(FrozenMap, program.effects)) == tuple(map(FrozenMap, effects))
            and type(program.effects[0]["power"]) is int and type(program.effects[0]["toughness"]) is int
            and "permanent.class.fixed_lifecycle" in program.capability_dependencies):
        return class_dice_target_dependencies()
    raise ValueError("The retained dice trigger requires one exact source counter or Class target result")


@dataclass(frozen=True, slots=True)
class DieTieSelection:
    stack: str
    seat: str
    pointer: int
    samples: tuple[int, ...]
    retained_index: int
    key: str | None = None
    sides: int | None = None

    @classmethod
    def read(cls, raw):
        extended = isinstance(raw, Mapping) and raw.get("schema_version") == 3
        fields = {"schema_version", "stack", "seat", "pointer", "samples", "retained_index"}
        if extended:
            fields.update(("key", "sides"))
        if (not isinstance(raw, Mapping) or set(raw) != fields
                or type(raw["schema_version"]) is not int or raw["schema_version"] not in (1, 3)
                or extended and (type(raw["key"]) is not str or not raw["key"]
                                 or type(raw["sides"]) is not int or raw["sides"] < 1)
                or type(raw["pointer"]) is not int or raw["pointer"] < 0
                or type(raw["retained_index"]) is not int
                or any(type(raw[key]) is not str or not raw[key] for key in ("stack", "seat"))
                or not isinstance(raw["samples"], (tuple, list))
                or any(type(value) is not int for value in raw["samples"])):
            raise ValueError("Retained die choice has an invalid identity")
        return cls(raw["stack"], raw["seat"], raw["pointer"], tuple(raw["samples"]), raw["retained_index"],
                   raw.get("key"), raw.get("sides"))

    def to_dict(self):
        row = {"schema_version": 1, "stack": self.stack, "seat": self.seat, "pointer": self.pointer,
               "samples": list(self.samples), "retained_index": self.retained_index}
        if self.key is not None:
            row.update(schema_version=3, key=self.key, sides=self.sides)
        return row


@dataclass(frozen=True, slots=True)
class BoundaryChoice:
    stack: str
    seat: str
    pointer: int
    key: str
    sides: int
    count: int
    samples: tuple[int, ...]
    ignored: tuple[int, ...]

    @classmethod
    def read(cls, raw):
        if (not isinstance(raw, Mapping) or set(raw) != {"schema_version", *cls.__annotations__}
                or raw["schema_version"] != 2
                or type(raw["schema_version"]) is not int
                or any(type(raw[k]) is not str or not raw[k] for k in ("stack", "seat", "key"))
                or any(type(raw[k]) is not int for k in ("pointer", "sides", "count"))
                or any(not isinstance(raw[k], (tuple, list)) or not raw[k]
                       or any(type(i) is not int for i in raw[k]) for k in ("samples", "ignored"))):
            raise ValueError("Invalid multi-die boundary choice")
        return cls(*(raw[k] for k in ("stack", "seat", "pointer", "key", "sides", "count")),
                   tuple(raw["samples"]), tuple(raw["ignored"]))


class BoundaryRequired(ValueError):
    def __init__(self, occurrence, candidates, ignored, *, pointer=None):
        self.pointer = pointer
        super().__init__("Multi-die retention needs an explicit keep-set choice")
        self.roll, self.candidates, self.ignored = occurrence, candidates, ignored

    def offer(self, item, effect, pointer):
        roll = self.roll
        options, branches = [], {}
        for i in self.candidates:
            key = f"die:{i + 1}"
            options.append({"id": key, "label": f"Ignore tied die {i + 1}"})
            sealed = dict(schema_version=2, stack=item.ref, seat=roll.seat, pointer=pointer,
                          key=roll.instruction_key, sides=roll.sides, count=len(roll.results),
                          samples=list(roll.samples), ignored=[*self.ignored, i])
            branches[key] = [{**effect, SELECTION_FIELD: sealed}]
        return dict(op="choose_option", player=roll.seat, options=options,
                    prompt=f"Dice rolled in order {roll.samples}. Choose a tied die to ignore.",
                    then_by_choice=branches)


class RetainedDieChoiceRequired(Exception):
    def __init__(self, occurrence, indices, *, pointer=None):
        self.pointer = pointer
        self.occurrence = occurrence
        self.indices = indices


def _choice_offer(item, effect, pointer, occurrence, indices):
    option_data = []
    branches = {}
    for index in indices:
        key = f"die:{index + 1}"
        ignored = ", ".join(str(other + 1) for other in range(len(occurrence.samples)) if other != index)
        option_data.append({"id": key, "label": f"Keep die {index + 1} and ignore dice {ignored}"})
        sealed = DieTieSelection(item.ref, occurrence.seat, pointer, occurrence.samples, index,
                                 occurrence.instruction_key, occurrence.sides)
        branches[key] = [{**effect, SELECTION_FIELD: sealed.to_dict()}]
    sample_text = ", ".join(str(value) for value in occurrence.samples)
    return {"op": "choose_option", "player": occurrence.seat,
            "prompt": f"Dice rolled in order: {sample_text}. Choose which tied die to retain.",
            "options": option_data, "then_by_choice": branches}


def with_retained_die_choice(bind):
    """Suspend a tied numeric instruction, then return to its original frame."""
    @wraps(bind)
    def wrapped(host, item, raw_effect, *, instruction_pointer=0):
        from ..semantic_runtime.context import SemanticNodeError

        selection = None
        if SELECTION_FIELD in raw_effect:
            try:
                raw = raw_effect[SELECTION_FIELD]
                reader = BoundaryChoice if isinstance(raw, Mapping) and raw.get("schema_version") == 2 else DieTieSelection
                selection = reader.read(raw)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
            if (selection.stack, selection.seat) != (item.ref, item.controller):
                raise SemanticNodeError("Retained die choice belongs to another resolving instruction")
            instruction_pointer = selection.pointer
            raw_effect = {key: value for key, value in raw_effect.items() if key != SELECTION_FIELD}
        token = _SELECTION.set(selection)
        try:
            return bind(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except BoundaryRequired as exc:
            return exc.offer(item, raw_effect, instruction_pointer if exc.pointer is None else exc.pointer)
        except RetainedDieChoiceRequired as exc:
            if selection is not None and selection.key == exc.occurrence.instruction_key:
                raise SemanticNodeError("The selected tied die could not be retained") from exc
            return _choice_offer(item, raw_effect, instruction_pointer if exc.pointer is None else exc.pointer,
                                 exc.occurrence, exc.indices)
        finally:
            _SELECTION.reset(token)
    return wrapped


def _active_dice_sources(host, actor):
    from ..semantic_runtime.retained_die_replacement import default_retained_die_replacement_registry
    from ..semantic_runtime.self_entry_counters import program_static_component_is_applicable

    replacements = 0
    observers = []
    registry = default_retained_die_replacement_registry()
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != actor or source.zone != "battlefield" or source.phased_out:
            continue
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(source)):
            if program.active_zone != "battlefield" or program.event not in (REPLACEMENT_EVENT, RETAINED_EVENT):
                continue
            if not host.semantic_program_is_current_trusted(program):
                continue
            if program.event == RETAINED_EVENT:
                if source not in observers:
                    observers.append(source)
            elif program_static_component_is_applicable(host, program, source):
                for descriptor in program.handlers:
                    if descriptor.get("handler_id") == HANDLER:
                        registry.validate(descriptor)
                        replacements += 1
    return replacements, tuple(observers)


def roll_key(item, pointer, ordinal):
    if type(pointer) is not int or pointer < 0:
        raise ValueError("Expected a nonnegative roll pointer")
    if type(ordinal) is not int or ordinal < 1:
        raise ValueError("Expected a positive roll ordinal")
    return f"{item.ref}|{pointer}" + (f"|roll:{ordinal}" if ordinal > 1 else "")


def plan_replaced_game_die(host, item, *, sides, instruction_pointer, ordinal=1, count=1,
                           sample_key=None, choice_binding=None):
    affected = item.controller
    selection = _SELECTION.get()
    extra, _observers = _active_dice_sources(host, affected)
    if selection is not None and (count > 1 if type(count) is int else False) != isinstance(selection, BoundaryChoice):
        raise ValueError("Wrong die choice mode")
    key = roll_key(item, instruction_pointer, ordinal)
    if sample_key is not None:
        key = sample_key
    choice_key = key
    if choice_binding is not None:
        import hashlib
        choice_key += "|spec:" + hashlib.sha256(choice_binding.encode()).hexdigest()
    if selection is not None:
        # A v1 choice had no repeat identity. Never replay it on a later roll.
        if ((selection.key is None and (ordinal != 1 or choice_binding is not None or sample_key is not None))
                or selection.key is not None and (selection.key, selection.sides) != (choice_key, sides)
                or isinstance(selection, BoundaryChoice) and selection.count != count):
            raise ValueError("Changed die instruction for a retained choice")
    occurrence = plan_fixed_die_roll(
        sides, seed=host.state.config.seed, instruction_key=key,
        seat=affected, rolls=count, extra_rolls=extra, ignore_lowest=extra,
    )
    if count > 1:
        # Only ties across the keep boundary need a choice. Never use
        # sampler order to break such a tie on the roller's behalf.
        cutoff = min(occurrence.results)
        samples = occurrence.samples
        lower = tuple(i for i, v in enumerate(samples) if v < cutoff)
        tied = tuple(i for i, v in enumerate(samples) if v == cutoff)
        needed = extra - len(lower)
        chosen = ()
        if selection is not None:
            chosen = selection.ignored
            if (selection != BoundaryChoice(item.ref, affected, instruction_pointer,
                                            choice_key, sides, count, samples, chosen)
                    or len(chosen) > needed or len(set(chosen)) != len(chosen)
                    or not set(chosen).issubset(tied)):
                raise ValueError("Stale or invalid multi-die selection")
        if len(chosen) < needed:
            raise BoundaryRequired(replace(occurrence, instruction_key=choice_key), tuple(i for i in tied if i not in chosen),
                                   chosen, pointer=instruction_pointer)
        ignored = tuple(sorted(lower + chosen))
        return replace(occurrence, ignored_indices=ignored,
                       results=tuple(v for i, v in enumerate(samples) if i not in ignored))
    ties = tuple(index for index, value in enumerate(occurrence.samples) if value == occurrence.single_result)
    if len(ties) > 1 and selection is None:
        raise RetainedDieChoiceRequired(replace(occurrence, instruction_key=choice_key), ties,
                                        pointer=instruction_pointer)
    if selection is not None:
        if (len(ties) < 2 or selection.samples != occurrence.samples or selection.retained_index not in ties
                or (selection.stack, selection.seat, selection.pointer) != (item.ref, affected, instruction_pointer)):
            raise ValueError("The selected die is no longer one of the tied retained results")
        occurrence = replace(occurrence, ignored_indices=tuple(
            index for index in range(len(occurrence.samples)) if index != selection.retained_index
        ))
    return occurrence


def publish_replaced_game_die(host, item, occurrence, *, instruction_pointer, ordinal=1, report_modifier=False, publish_event=True, paid_shifts=()):
    affected = item.controller
    if (occurrence.seat, occurrence.instruction_key) != (affected, roll_key(item, instruction_pointer, ordinal)):
        raise ValueError("The retained die belongs to a different resolving instruction")
    sides = occurrence.sides
    from .die_roll_occurrence import publish_roll_event

    if publish_event:
        publish_roll_event(host, occurrence)
    batch = public_roll_batch(host, occurrence)
    retained = zip(occurrence.retained_natural_results, occurrence.results, strict=True)
    for index, (natural, result) in enumerate(retained):
        # A paid shift must be readable even for an otherwise numeric-only
        # table roll. Only this retained die's steps belong in its receipt.
        shifts = [delta for position, delta in paid_shifts if position == index]
        if report_modifier or shifts:
            # Keep identities and unretained samples out of the public receipt.
            payment = {"life_paid": len(shifts), "delta": sum(shifts)}
            modifier = result - natural
            host._log(
                affected, "die.roll", f"{affected} rolled {natural} on a d{sides} with a modifier of {modifier}.",
                {"player": affected, "sides": sides, "natural_result": natural, "modifier": modifier,
                 "result": result, "stack": item.ref, **({"batch_v1": batch} if batch else {}),
                 **({"paid_adjustment_v1": payment} if shifts else {})}, importance=2,
            )
            continue
        log_numeric_result(host, controller=affected, stack_ref=item.ref, sides=sides, result=result, batch=batch)
    _extra, observers = _active_dice_sources(host, affected)
    if observers:
        host._dispatch_semantic_event(RETAINED_EVENT, {
            "player": affected, "stack": item.ref, "results": list(occurrence.results),
            "sides": sides, "instruction_pointer": instruction_pointer,
        }, sources=observers)
    return occurrence


def roll_replaced_game_die(host, item, *, sides, instruction_pointer):
    occurrence = plan_replaced_game_die(host, item, sides=sides, instruction_pointer=instruction_pointer)
    return publish_replaced_game_die(host, item, occurrence, instruction_pointer=instruction_pointer)
