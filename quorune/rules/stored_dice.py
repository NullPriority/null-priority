"""CR 706.8. Server-side storage commands for already bound linked abilities.

A slot is its zero-based position within one link. A new storage instruction
appends even when another copy of the trigger has already resolved. Only
rerolls replace results. The host owns the surrounding resolution transaction.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from .die_roll_occurrence import FixedDieRollOccurrence, plan_fixed_die_roll
from .random_selection import valid_die_size, publish_resolution_die_roll


RetainedRolls = FixedDieRollOccurrence | tuple[FixedDieRollOccurrence, ...]
_ANNOTATION = "stored_dice_v1"


@dataclass(frozen=True, slots=True)
class StoredResult:
    """Store the final result, which can exceed the die range after CR 706.2 modifiers."""

    sides: int
    value: int

    def __post_init__(self):
        if not valid_die_size(self.sides) or type(self.value) is not int:
            raise ValueError("Expected a numerical die kind and integer result")


def _valid_pair(pair):
    return type(pair) is str and bool(pair) and pair == pair.strip()


@dataclass(frozen=True, slots=True)
class StoredDice:
    source: ContinuousObjectIdentity
    ability_pair: str
    revision: int = 0
    slots: tuple[StoredResult, ...] = ()

    def __post_init__(self):
        if (type(self.source) is not ContinuousObjectIdentity
                or not _valid_pair(self.ability_pair)):
            raise ValueError("Expected a permanent incarnation and exact linked pair")
        if (type(self.revision) is not int or self.revision < 0
                or type(self.slots) is not tuple or bool(self.revision) != bool(self.slots)
                or any(type(row) is not StoredResult for row in self.slots)):
            raise ValueError("Malformed stored dice batch")

    def to_dict(self):
        return {
            "source": self.source.to_dict(),
            "ability_pair": self.ability_pair,
            "revision": self.revision,
            "slots": [{"sides": row.sides, "value": row.value} for row in self.slots],
        }

    @classmethod
    def from_dict(cls, raw):
        if (type(raw) is not dict or set(raw) != {"source", "ability_pair", "revision", "slots"}
                or type(raw["slots"]) is not list
                or any(type(row) is not dict or set(row) != {"sides", "value"} for row in raw["slots"])):
            raise ValueError("Invalid stored dice record")
        return cls(
            ContinuousObjectIdentity.from_dict(raw["source"]), raw["ability_pair"], raw["revision"],
            tuple(StoredResult(**row) for row in raw["slots"]),
        )


def _load(host, empty: StoredDice):
    source = empty.source
    card = host.state.cards.get(source.object_id)
    if (card is None or card.zone != "battlefield" or card.phased_out
            or card.object_id != source.object_id or card.logical_object_id != source.logical_object_id):
        raise ValueError("Stored dice source is no longer present")
    records = card.annotations.get(_ANNOTATION, [])
    if type(records) is not list:
        raise ValueError("Invalid stored dice annotation")
    links = {}
    for raw in records:
        batch = StoredDice.from_dict(raw)
        if not batch.slots or batch.source != source or batch.ability_pair in links:
            raise ValueError("Empty, foreign or duplicate stored dice record")
        links[batch.ability_pair] = batch
    return card, links, links.get(empty.ability_pair, empty)


def read_stored_dice(host, *, source, ability_pair):
    """Resolve only the specified link, including a never-used granted pair."""
    empty = StoredDice(source, ability_pair)
    _, _, current = _load(host, empty)
    return current


def _resolving_trigger(host):
    item = next((entry for entry in reversed(host.state.stack)
                 if entry.context.get("currently_resolving") is True), None)
    if item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        raise ValueError("Stored dice require a resolving trigger")
    source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    return item, source


@dataclass(frozen=True, slots=True)
class StoredDiceInstruction:
    """Capture the authoritative link and controller when resolution reaches the choice.

    Keep this snapshot on the server. Only the selected positions come from
    the responding player. The controller of a stacked trigger need not still
    control the source permanent.
    """

    expected: StoredDice
    controller: str
    stack_ref: str
    instruction_pointer: int

    def __post_init__(self):
        if (type(self.expected) is not StoredDice
                or type(self.controller) is not str or not self.controller
                or type(self.stack_ref) is not str or not self.stack_ref
                or type(self.instruction_pointer) is not int or self.instruction_pointer < 0):
            raise ValueError("Expected a bound stored dice instruction")

    @classmethod
    def bind(cls, host, *, ability_pair: str, instruction_pointer: int):
        """The caller supplies the trusted program's link, never a player choice."""
        item, source = _resolving_trigger(host)
        expected = read_stored_dice(host, source=source, ability_pair=ability_pair)
        return cls(expected, item.controller, item.ref, instruction_pointer)

    def to_dict(self):
        """Private pending-choice checkpoint. The player projection is offer()."""
        return {
            "schema_version": 1,
            "expected": self.expected.to_dict(),
            "controller": self.controller,
            "stack_ref": self.stack_ref,
            "instruction_pointer": self.instruction_pointer,
        }

    @classmethod
    def from_dict(cls, raw):
        keys = {"schema_version", "expected", "controller", "stack_ref", "instruction_pointer"}
        if (type(raw) is not dict or set(raw) != keys
                or type(raw["schema_version"]) is not int or raw["schema_version"] != 1):
            raise ValueError("Invalid stored dice choice checkpoint")
        return cls(
            StoredDice.from_dict(raw["expected"]), raw["controller"], raw["stack_ref"],
            raw["instruction_pointer"],
        )

    def _current(self, host):
        batch = self.expected
        item, source = _resolving_trigger(host)
        if item.ref != self.stack_ref or item.controller != self.controller or source != batch.source:
            raise ValueError("Stored dice choice belongs to another trigger")
        card, links, current = _load(host, StoredDice(batch.source, batch.ability_pair))
        if self.controller not in host.state.players or current != batch:
            raise ValueError("Stale stored dice instruction")
        return card, links

    def offer(self, host, *, viewer: str):
        if type(viewer) is not str or viewer != self.controller:
            return None
        self._current(host)
        return [
            {"slot": index, "sides": row.sides, "value": row.value}
            for index, row in enumerate(self.expected.slots)
        ]

    def _append_plan(self, kinds: tuple[int, ...]):
        if (type(kinds) is not tuple or not kinds
                or any(not valid_die_size(kind) for kind in kinds)):
            raise ValueError("Expected one or more numerical dice")
        start = len(self.expected.slots)
        return tuple(enumerate(kinds, start=start))

    def _replacement_plan(self, actor: str, selected: tuple[int, ...]):
        slots = self.expected.slots
        if (type(actor) is not str or actor != self.controller or type(selected) is not tuple
                or any(type(index) is not int or not 0 <= index < len(slots) for index in selected)
                or len(set(selected)) != len(selected)):
            raise ValueError("Expected the controller to choose distinct stored slots")
        # Client selection order cannot steer which ordinal feeds a given slot.
        return tuple((index, slots[index].sides) for index in sorted(selected))

    def store(self, host, *, kinds: tuple[int, ...]):
        return self._apply(host, self._append_plan(kinds))

    def reroll(self, host, *, actor: str, selected: tuple[int, ...]):
        return self._apply(host, self._replacement_plan(actor, selected))

    def _groups(self, plan):
        by_kind = {}
        for index, sides in plan:
            by_kind.setdefault(sides, []).append(index)
        key = f"{self.stack_ref}|{self.instruction_pointer}"
        # plan_fixed_die_roll seeds by instruction and seat, independent of sides.
        # Keep the existing homogeneous key and separate mixed groups.
        return tuple(
            (sides, tuple(indices), key if len(by_kind) == 1 else f"{key}|kind:{sides}")
            for sides, indices in by_kind.items()
        )

    def _sample_groups(self, host, plan):
        """Private samples only. The host applies effects and publishes retained rolls."""
        self._current(host)
        return tuple(
            plan_fixed_die_roll(
                sides, seed=host.state.config.seed, instruction_key=key,
                seat=self.controller, rolls=len(indices),
            )
            for sides, indices, key in self._groups(plan)
        )

    def plan_store(self, host, *, kinds: tuple[int, ...]):
        return self._sample_groups(host, self._append_plan(kinds))

    def plan_reroll(self, host, *, actor: str, selected: tuple[int, ...]):
        return self._sample_groups(host, self._replacement_plan(actor, selected))

    def store_retained(self, host, *, occurrence: RetainedRolls, kinds: tuple[int, ...]):
        """Consume trusted final groups in order of first kind in the storage plan."""
        return self._apply_retained(host, self._append_plan(kinds), occurrence)

    def reroll_retained(self, host, *, actor: str, selected: tuple[int, ...],
                        occurrence: RetainedRolls):
        plan = self._replacement_plan(actor, selected)
        return self._apply_retained(host, plan, occurrence)

    def _apply_retained(self, host, plan, occurrence, *, groups=None):
        rolls = (occurrence,) if type(occurrence) is FixedDieRollOccurrence else occurrence
        groups = self._groups(plan) if groups is None else groups
        if type(rolls) is not tuple or len(rolls) != len(groups):
            raise ValueError("Expected one retained occurrence per die kind")
        values = {}
        for roll, (sides, indices, key) in zip(rolls, groups):
            if (type(roll) is not FixedDieRollOccurrence or roll.seat != self.controller
                    or roll.instruction_key != key or roll.sides != sides
                    or len(roll.results) != len(indices)):
                raise ValueError("Expected final results for this instruction and roller")
            values.update(zip(indices, roll.results))
        return self._apply(host, plan, tuple(values[index] for index, _ in plan))

    def _apply(self, host, plan, retained=None):
        card, links = self._current(host)
        batch = self.expected
        if not plan:
            return batch
        slots = list(batch.slots)
        for ordinal, (index, sides) in enumerate(plan, start=1):
            face = retained[ordinal - 1] if retained is not None else publish_resolution_die_roll(
                host, controller=self.controller, stack_ref=self.stack_ref,
                instruction_pointer=self.instruction_pointer, sides=sides, roll_ordinal=ordinal,
            )
            slots[index:index + 1] = [StoredResult(sides, face)]
        updated = StoredDice(batch.source, batch.ability_pair, batch.revision + 1, tuple(slots))
        links[batch.ability_pair] = updated
        card.annotations[_ANNOTATION] = [links[key].to_dict() for key in sorted(links)]
        return updated


_PENDING = "stored_dice_selection_v1"
_STEP = "stored_dice_step"
_ANSWER = "stored_dice_answer"


def linked_instruction(effect):
    """Lower a single printed group without expanding the count until resolution."""
    from .random_selection import RollPlan

    pair = effect.get("ability_pair")
    if not _valid_pair(pair):
        raise ValueError("Missing stored dice link")
    fields = {"op", "ability_pair"}
    if effect["op"] == "reroll_stored_dice" and set(effect) == fields:
        return None
    if effect["op"] == "store_dice" and set(effect) in (
            fields | {"sides", "count"}, fields | {"sides", "count", "adjustment"}):
        return RollPlan(effect["sides"], effect["count"], effect.get("adjustment", 0))
    raise ValueError("Invalid printed dice instruction")


def require_linked_program(host, item, effect):
    """Recheck the original subscription on every scalar or modifier reply."""
    program = host.semantics.get(item.semantic_key)
    card = host.state.cards.get(item.source_object_id)
    if (program is None or program.key != item.semantic_key or program.trust_level != "trusted"
            or program.requires_arbiter or not host.semantic_program_is_current_trusted(program)
            or card is None or not program.oracle_id or card.oracle_id != program.oracle_id
            or not supports_linked_program(program, effect["op"], host)):
        raise ValueError("Missing trusted stored dice pair")
    context = item.context
    if item.targets or item.kind != "triggered_ability" or item.controller not in host.state.players:
        raise ValueError("Expected an untargeted original trigger")
    if program.event == "permanent.enter.self":
        from .entry_type_return import battlefield_entry_observation

        if context.get("event") != "permanent.enter":
            raise ValueError("Missing entry event")
        entrant = battlefield_entry_observation(context["event"], context)
        if (entrant.identity != _resolving_trigger(host)[1] or context.get("card") != card.ref):
            raise ValueError("Wrong stored dice entrant")
    elif (context.get("event") != program.event or context.get("step") != "upkeep"
          or context.get("player") != item.controller):
        raise ValueError("Missing trusted stored dice trigger")
    printed, = program.effects
    received = dict(effect)
    if received["op"] == "reroll_stored_dice":
        received.pop(_STEP, None)
    linked_instruction(received)
    if received != printed:
        raise ValueError("Changed printed dice instruction")


def supports_linked_program(program, operation, host=None):
    """Construction checks one descriptor. Only a live registry can establish a link."""
    if host is None or not valid_linked_descriptor(program, operation):
        return False
    pair = program.effects[0]["ability_pair"]
    members = {}
    for candidate in host.semantics.programs_for_oracle(program.oracle_id):
        for effect in candidate.effects:
            if effect.get("ability_pair") != pair:
                continue
            op = effect.get("op")
            if (op in members or not valid_linked_descriptor(candidate, op)
                    or not host.semantic_program_is_current_trusted(candidate)):
                return False
            members[op] = candidate
    return (set(members) == {"store_dice", "reroll_stored_dice"}
            and members[operation] == program
            and len({member.ability_id for member in members.values()}) == 2)


def valid_linked_descriptor(program, operation):
    from .cumulative_object_upkeep import CONTROLLER_UPKEEP

    condition = CONTROLLER_UPKEEP if operation == "reroll_stored_dice" else None
    events = {"store_dice": "permanent.enter.self", "reroll_stored_dice": "step.begin"}
    if (program.trust_level != "trusted" or program.requires_arbiter
            or program.trigger_limit is not None or program.event_condition != condition
            or not program.ability_id.startswith("trigger:") or program.destination is not None
            or operation not in events or program.event != events[operation]
            or program.active_zone != "battlefield" or not program.oracle_id
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or len(program.effects) != 1
            or program.effects[0].get("op") != operation):
        return False
    linked_instruction(program.effects[0])
    return True


def prepare_linked_roll(host, item, effect, pointer):
    """Use the scalar handler's controller-only, single-option continuation.

    Collect one position per reply to avoid generating a power set. Keep
    the complete batch server-side. Only finish may enter the roll pipeline.
    """
    import hashlib
    import json

    from .night_shift_dice import _CHOICE, CONTINUATION_CONTEXT
    from .retained_die_roll import _SELECTION

    context = item.context
    op = effect["op"]
    if item is not _resolving_trigger(host)[0]:
        raise ValueError("Foreign stored dice trigger")
    if hasattr(host, "semantics") or "count" in effect or "sides" in effect:
        if not hasattr(host, "semantics"):
            raise ValueError("Printed rolls require a program registry")
        require_linked_program(host, item, effect)
    base = {"op": op, "ability_pair": effect["ability_pair"]}
    if op == "store_dice":
        if _PENDING in context or _ANSWER in context:
            raise ValueError("Cannot replace a pending selection")
        LinkedRollProgram.compile(host, item, effect, pointer).resolve(host)
        return None

    resumed = _CHOICE.get() is not None or _SELECTION.get() is not None
    # Modifier continuations always carry the original finish branch.
    if _STEP not in effect and (resumed or _ANSWER in context):
        raise ValueError("Unexpected stored die answer")
    if _STEP in effect:
        if set(effect) != set(base) | {_STEP} or _PENDING not in context:
            raise ValueError("Unexpected stored die choice")
        pending = context[_PENDING]
        if type(pending) is not dict or set(pending) != {"instruction", "selected"}:
            raise ValueError("Malformed stored die choice")
        command = StoredDiceInstruction.from_dict(pending["instruction"])
        if command.expected.ability_pair != base["ability_pair"] or type(pending["selected"]) is not list:
            raise ValueError("Changed stored die link")
        selected = tuple(pending["selected"])
        command._replacement_plan(command.controller, selected)
        pointer = command.instruction_pointer
    else:
        if dict(effect) != base or _PENDING in context:
            raise ValueError("Invalid or repeated stored die request")
        command = StoredDiceInstruction.bind(host, ability_pair=base["ability_pair"], instruction_pointer=pointer)
        selected = ()

    slots = command.offer(host, viewer=item.controller)
    if slots is None:
        raise ValueError("Changed stored die controller")
    if context.get("stored_dice_completed_v1") == pointer:
        raise ValueError("Stored die request already completed")
    pending = {"instruction": command.to_dict(), "selected": list(selected)}

    def selection_nonce():
        return hashlib.sha256(json.dumps(pending, sort_keys=True).encode()).hexdigest()

    available = {str(row["slot"]): row for row in slots if row["slot"] not in selected}
    step = effect.get(_STEP)
    if _STEP in effect:
        nonce = selection_nonce()
        if type(step) is not str or not step.startswith(nonce + ":"):
            raise ValueError("Stale stored die choice")
        choice = step[len(nonce) + 1:]
        if choice != "finish":
            if choice not in available:
                raise ValueError("Invalid stored die position")
            pending["selected"].append(available[choice]["slot"])
    else:
        choice = "finish" if not slots else None

    if choice != "finish":
        if resumed or CONTINUATION_CONTEXT in context or _ANSWER in context:
            raise ValueError("Cannot reselect during a pending roll")
        nonce = selection_nonce()
        # A refreshed decision must identify the subset without disclosing
        # the trigger link, logical identity or private checkpoint.
        labels = {row["slot"]: f"Die {row['slot'] + 1} (d{row['sides']}): {row['value']}"
                  for row in slots}
        selected_labels = [labels[index] for index in sorted(pending["selected"])]
        options = [{"id": "finish", "label": "Reroll selected dice: " + ", ".join(selected_labels) if selected_labels
                    else "Keep all results"}]
        options.extend({"id": key, "label": labels[row["slot"]]}
                       for key, row in available.items() if key != choice)
        context[_PENDING] = pending
        return {
            "op": "choose_option", "player": command.controller,
            "prompt": "Select another stored result or finish.",
            "options": options,
            "then_by_choice": {option["id"]: [{**base, _STEP: nonce + ":" + option["id"]}]
                               for option in options},
        }
    answer = {**pending, "actor": command.controller}
    if resumed:
        if context.get(_ANSWER) != answer:
            raise ValueError("Changed stored die answer")
    elif _ANSWER in context or CONTINUATION_CONTEXT in context:
        raise ValueError("Unexpected stored die answer")
    else:
        context[_ANSWER] = answer

    LinkedRollProgram.compile(host, item, base, pointer).resolve(host)
    context.pop(_ANSWER)
    context.pop(_PENDING, None)
    context["stored_dice_completed_v1"] = pointer


@dataclass(frozen=True, slots=True)
class LinkedRollProgram:
    """Freeze canonical positions before sampling or applying modifiers."""

    command: StoredDiceInstruction
    plan: tuple[tuple[int, int], ...]
    adjustment: int = 0

    @classmethod
    def compile(cls, host, item, effect, pointer):
        if item is not _resolving_trigger(host)[0]:
            raise ValueError("Foreign stored dice trigger")
        command = StoredDiceInstruction.bind(
            host, ability_pair=effect["ability_pair"], instruction_pointer=pointer,
        )
        fields = {"op", "ability_pair"}
        if effect["op"] == "store_dice" and "kinds" not in effect:
            printed = linked_instruction(effect)
            return cls(command, command._append_plan((printed.sides,) * printed.count), printed.adjustment)
        if effect["op"] == "store_dice" and set(effect) == fields | {"kinds"}:
            if type(effect["kinds"]) is not list:
                raise ValueError("Expected die kinds")
            return cls(command, command._append_plan(tuple(effect["kinds"])))
        if effect["op"] != "reroll_stored_dice" or set(effect) != fields:
            raise ValueError("Invalid linked dice operation")
        answer = item.context.get(_ANSWER)
        if (type(answer) is not dict or set(answer) != {"instruction", "actor", "selected"}
                or type(answer["selected"]) is not list
                or StoredDiceInstruction.from_dict(answer["instruction"]) != command):
            raise ValueError("Missing or stale stored dice answer")
        return cls(command, command._replacement_plan(answer["actor"], tuple(answer["selected"])))

    def _check_binding(self, host):
        self.command._current(host)
        # A stored subset can be replaced while an adjustment is pending,
        # even without changing the permanent revision or the kind counts.
        start = len(self.command.expected.slots)
        if not self.plan or self.plan[0][0] < start:
            item, _ = _resolving_trigger(host)
            current = type(self).compile(host, item, {
                "op": "reroll_stored_dice", "ability_pair": self.command.expected.ability_pair,
            }, self.command.instruction_pointer)
            if current != self:
                raise ValueError("Changed stored slot selection")

    def groups(self):
        import hashlib
        import json

        payload = json.dumps([self.command.to_dict(), self.plan], sort_keys=True)
        nonce = hashlib.sha256(payload.encode()).hexdigest()
        return tuple((sides, indices, f"stored:v2:{nonce}:{sides}")
                     for sides, indices, _ in self.command._groups(self.plan))

    def resolve(self, host):
        """Use the resolving trigger's ordinary die pipeline once per kind."""
        from .night_shift_dice import (
            CONTINUATION_CONTEXT, _CHOICE, roll_adjusted_game_die,
        )
        from .retained_die_roll import _SELECTION

        self._check_binding(host)
        item, _ = _resolving_trigger(host)
        groups = self.groups()
        if len(groups) > 1 and hasattr(host, "_semantic_event_sources"):
            return self._resolve_mixed(host, item, groups)
        if "stored_dice_prefix_v1" in item.context:
            raise ValueError("Changed pending mixed instruction")
        if self.adjustment and not hasattr(host, "_semantic_event_sources"):
            raise ValueError("Printed adjustments require the runtime roll pipeline")
        if not groups or not hasattr(host, "_semantic_event_sources"):
            if (_CHOICE.get() is not None or _SELECTION.get() is not None
                    or CONTINUATION_CONTEXT in item.context):
                raise ValueError("Cannot redirect a pending roll to another stored group")
            return self.commit(host, self.sample(host))

        sides, indices, key = groups[0]
        # Keep the subset-bound sampler across both retention and adjustment
        # continuations. The public roll still belongs to the stack instruction.
        roll = roll_adjusted_game_die(
            host, item, sides=sides, count=len(indices), sample_key=key,
            instruction_pointer=self.command.instruction_pointer, adjustment=self.adjustment,
        )
        self._check_binding(host)
        # The normal pipeline already emitted the retained roll and its logs.
        return self.command._apply_retained(
            host, self.plan, (roll,), groups=((sides, indices, roll.instruction_key),),
        )

    def _resolve_mixed(self, host, item, groups):
        """Resume only the open group. Publish the whole instruction once."""
        from dataclasses import replace
        from .night_shift_dice import (
            _CHOICE, _publish_final, _validate_samples, DieAdjustmentChoiceRequired,
            DieAdjustmentSelection, roll_adjusted_game_die,
        )
        from .retained_die_roll import (
            _SELECTION, BoundaryRequired, RetainedDieChoiceRequired,
        )

        field = "stored_dice_prefix_v1"
        pointer = self.command.instruction_pointer
        prefix = item.context.get(field, [])
        if (type(prefix) is not list or len(prefix) >= len(groups)
                or field in item.context and (not prefix or
                    _CHOICE.get() is None and _SELECTION.get() is None)):
            raise ValueError("Invalid pending mixed instruction")
        completed = []
        for row, (sides, indices, key) in zip(prefix, groups):
            if type(row) is not dict or set(row) != {"key", "roll"} or row["key"] != key:
                raise ValueError("Changed pending linked slots")
            entry = DieAdjustmentSelection.from_dict(row["roll"])
            if (entry.source is not None or entry.stack != item.ref or entry.pointer != pointer
                    or entry.turn != host.state.turn_sequence or entry.occurrence.sides != sides
                    or entry.occurrence.seat != item.controller):
                raise ValueError("Changed completed roll identity")
            _validate_samples(host, item, entry, 1, len(indices), key)
            completed.append(entry)

        start = len(completed)
        for i in range(start, len(groups)):
            sides, indices, key = groups[i]
            # A reply applies to just one group, even when multiple kinds tie.
            tokens = [] if i == start else [(var, var.set(None)) for var in (_CHOICE, _SELECTION)]
            try:
                roll_adjusted_game_die(host, item, sides=sides, count=len(indices),
                                       instruction_pointer=pointer, sample_key=key, _deferred=completed)
            except (BoundaryRequired, RetainedDieChoiceRequired, DieAdjustmentChoiceRequired):
                if completed:
                    item.context[field] = [{"key": group[2], "roll": entry.to_dict()}
                                           for group, entry in zip(groups, completed)]
                raise
            finally:
                for var, token in tokens:
                    var.reset(token)
            self._check_binding(host)

        rolls = tuple(replace(entry.occurrence, instruction_key=group[2])
                      for entry, group in zip(completed, groups, strict=True))
        batch = self.command._apply_retained(host, self.plan, rolls, groups=groups)
        item.context.pop(field, None)
        for i, entry in enumerate(completed):
            _publish_final(host, item, entry.occurrence, pointer, 1, False, publish_event=i == 0)
        return batch

    def sample(self, host):
        self._check_binding(host)
        return tuple(plan_fixed_die_roll(
            sides, seed=host.state.config.seed, instruction_key=key,
            seat=self.command.controller, rolls=len(indices),
        ) for sides, indices, key in self.groups())

    def commit(self, host, retained):
        from .random_selection import log_numeric_result

        self._check_binding(host)
        if type(retained) is not tuple:
            raise ValueError("Linked dice require a tuple of retained groups")
        batch = self.command._apply_retained(host, self.plan, retained, groups=self.groups())
        from .die_roll_occurrence import publish_roll_event
        if retained:
            # All kinds belong to one instruction, including a mixed reroll.
            publish_roll_event(host, retained[0])
        for roll in retained:
            for value in roll.results:
                log_numeric_result(host, controller=self.command.controller,
                                   stack_ref=self.command.stack_ref, sides=roll.sides, result=value)
        return batch
