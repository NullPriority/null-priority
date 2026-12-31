from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from itertools import product
from unittest.mock import patch
from types import SimpleNamespace
from unittest import TestCase

from common import minimal_card_record
from quorune.compiler.activated_costs import activated_ability_cost, parse_compiled_activation_line
from quorune.compiler.sector_abilities import SECTOR_CAPABILITIES, sector_face_handler
from quorune.damage_source import DamageSourceSnapshot
from quorune.preflight_text import _without_parenthetical_reminder
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.sector_selection import (
    SectorSelectionHandler, resolve_sector_block, sector_program_dependencies, sector_query, validate_sector_decision,
)
from quorune.semantic_runtime.activated_abilities import activated_ability_catalog_descriptor
from quorune.decision_completion import dispatch_completed_decision
from quorune.state_based_replacement_coordination import prepare_state_based_execution_or_choice
from quorune.errors import GameRuleError
from quorune.model import CardInstance, DecisionGroup, StackItem
from quorune.rules.sectors import (
    Sector, SectorInstruction, coordinate_sectors, creatures_in_sector, designation, same_sector, sector_members,
)
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT


class _Table:
    active_seats = ("A", "B", "C", "D")

    def __init__(self):
        self.state = SimpleNamespace(
            cards={}, stack=[], active_player="C", priority_player="D",
            players={key: SimpleNamespace(zones={"battlefield": []}) for key in self.active_seats},
        )
        self.permissions = self
        self.pending = None
        self.events = []
        self.priority = []
        self.data = {}

    def add(self, key, seat, *, sculptor=False, creature=True):
        card = CardInstance(key, key.upper(), "oracle-" + key, "Object", seat, seat, "battlefield")
        self.state.cards[key] = card
        self.state.players[seat].zones["battlefield"].append(key)
        self.data[key] = {"keywords": ["Space Sculptor"] if sculptor else [],
                          "type_line": "Creature" if creature else "Planeswalker"}
        return card

    def apnap_order(self):
        return ("C", "D", "A", "B")

    def _effective_card_data(self, card):
        return self.data[card.object_id]

    def _type_parts(self, text):
        return {text.lower()}, set(), set()

    def issue(self, **kwargs):
        if self.pending is not None:
            raise AssertionError("Duplicate sector request")
        self.pending = DecisionGroup(decision_id="D1", **kwargs)

    def _log(self, actor, kind, message, payload, **kwargs):
        self.events.append((actor, kind, payload))

    def _stabilize(self):
        return coordinate_sectors(self)

    def _grant_priority(self, seat):
        self.priority.append(seat)

    def choose(self, value):
        decision = self.pending
        self.pending = None
        actor, = decision.actors
        decision.responses[actor] = {"action": "choose", "choice": value}
        dispatch_completed_decision(self, decision)


class SectorTests(TestCase):
    def test_four_seats_nonholders_first_reload_and_skip_assigned(self):
        table = _Table()
        for seat in table.active_seats:
            table.add(seat, seat, sculptor=seat in ("C", "A"))
        table.add("extra", "D")
        batch = object()
        detected, execution = prepare_state_based_execution_or_choice(table, SimpleNamespace(batch=batch))
        self.assertIs(detected, batch)
        self.assertIsNone(execution)
        table.choose("alpha")
        replay = deepcopy(table)
        replay.pending = DecisionGroup.from_dict(json.loads(json.dumps(table.pending.to_dict())))
        for host in (table, replay):
            for seat, ref in (("D", "EXTRA"), ("B", "B"), ("C", "C"), ("A", "A")):
                self.assertEqual(host.pending.actors, [seat])
                self.assertEqual(set(host.pending.payload_by_actor), {seat})
                self.assertEqual(host.pending.payload_by_actor[seat]["card"], ref)
                host.choose("beta")
            self.assertEqual(host.priority, ["D"])
            self.assertIsNone(host.pending)
            self.assertFalse(host._stabilize())
            self.assertEqual(designation(host.state.cards["D"]), Sector.ALPHA)
        self.assertEqual(table.events, replay.events)
        self.assertEqual(table.state.cards, replay.state.cards)

    def test_no_sculptor_and_ability_only_never_assign(self):
        table = _Table()
        first = table.add("one", "A")
        second = table.add("two", "D")
        self.assertFalse(table._stabilize())
        self.assertFalse(same_sector(first, second))
        source = table.add("walker", "B", sculptor=True, creature=False)
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        table.choose("gamma")
        self.assertTrue(same_sector(first, second))
        facts = DamageSourceSnapshot(ref=source.ref, object_id=source.object_id,
                                     logical_object_id=source.logical_object_id, controller="B",
                                     owner="B", zone="battlefield", keywords=("space sculptor",))
        item = StackItem("s", "S", "activated_ability", "B", "Ability", source_object_id="walker",
                         context={SOURCE_DAMAGE_CONTEXT: facts.to_dict()})
        table.state.stack.append(item)
        source.zone = "graveyard"
        source.zone_change_counter += 1
        table.data["one"]["type_line"] = "Artifact"
        newcomer = table.add("new", "C")
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(newcomer))
        self.assertTrue(same_sector(first, second))
        table.state.stack.clear()
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(first))
        self.assertIsNone(designation(second))

    def test_copy_reentry_and_filter(self):
        table = _Table()
        table.add("source", "A", sculptor=True, creature=False)
        original = table.add("first", "B")
        table.add("other", "C")
        table.add("lost", "D")
        self.assertTrue(table._stabilize())
        for _ in range(3):
            table.choose("beta")
        table.data["lost"]["type_line"] = "Artifact"
        copy = table.add("copy", "C")
        copy.annotations = deepcopy(original.annotations)
        self.assertIsNone(designation(copy))
        self.assertTrue(table._stabilize())
        table.choose("alpha")
        self.assertEqual(creatures_in_sector(table, "beta"), ("first", "other"))
        self.assertEqual(creatures_in_sector(table, "alpha"), ("copy",))
        self.assertTrue(same_sector(original, table.state.cards["lost"]))
        original.zone_change_counter += 2
        self.assertIsNone(designation(original))
        self.assertTrue(table._stabilize())
        self.assertEqual(table.pending.actors, ["B"])
        with self.assertRaises(GameRuleError):
            creatures_in_sector(table, "unknown")

    def test_reject_stale_and_malformed_before_writing(self):
        table = _Table()
        table.add("source", "C", sculptor=True, creature=False)
        subject = table.add("one", "D")
        self.assertTrue(table._stabilize())
        for value in (None, True, "Beta", "unknown", {}):
            with self.assertRaises(GameRuleError):
                deepcopy(table).choose(value)
        for change in ("controller", "incarnation", "actor", "payload", "source"):
            host = deepcopy(table)
            card = host.state.cards["one"]
            if change == "controller":
                card.controller = "A"
            elif change == "incarnation":
                card.zone_change_counter += 1
            elif change == "actor":
                host.pending.actors = ["A"]
            elif change == "payload":
                host.pending.payload_by_actor["D"]["card"] = "SOURCE"
            else:
                host.data["source"]["keywords"] = []
            with self.assertRaises(GameRuleError):
                host.choose("beta")
            self.assertEqual(card.annotations, {})
            self.assertFalse(host.events)
            self.assertFalse(host.priority)
        self.assertIsNone(designation(subject))

    def test_loss_of_keyword_and_changed_control(self):
        table = _Table()
        walker = table.add("walker", "B", sculptor=True, creature=False)
        subject = table.add("one", "A")
        self.assertTrue(table._stabilize())
        table.choose("gamma")
        subject.controller = "D"
        self.assertFalse(table._stabilize())
        self.assertEqual(designation(subject), Sector.GAMMA)
        table.data[walker.object_id]["keywords"] = []
        self.assertFalse(table._stabilize())
        self.assertIsNone(designation(subject))
        table.data[walker.object_id]["keywords"] = ["Space sculptor"]
        self.assertTrue(table._stabilize())
        self.assertEqual(table.pending.actors, ["D"])


_LINES = (
    "Space sculptor (Space Beleren divides the battlefield into alpha, beta, and gamma sectors. "
    "If a creature isn't assigned to a sector, its controller assigns it to one. Opponents assign first.)",
    "+1: Creatures in each sector can be blocked this turn only by creatures in the same sector.",
    "−1: Put a +1/+1 counter on each creature in the sector of your choice.",
    "−5: Destroy all creatures in the sector of your choice.",
)


class _ResolutionTable(_Table):
    seats = _Table.active_seats

    def __init__(self):
        super().__init__()
        self.state.continuous_effects = []
        self.semantics = {}
        for player in self.state.players.values():
            player.stats = {}

    def _next_ref(self, prefix):
        return prefix + str(self._next_zone_timestamp())

    def _next_zone_timestamp(self):
        return 1 + len(self.state.continuous_effects)

    def _effective_ability_fragments(self, card, *, error_type=None):
        return ()

    def _loyalty_cost_modifier_present(self):
        return False


class SectorLoyaltyTests(TestCase):
    def setUp(self):
        self.host = _ResolutionTable()
        self.walker = self.host.add("walker", "A", sculptor=True, creature=False)
        self.a = self.host.add("a", "B")
        self.b = self.host.add("b", "C")
        self.c = self.host.add("c", "D")
        self.assertTrue(self.host._stabilize())
        for value in ("alpha", "beta", "alpha"):  # C, D, B
            self.host.choose(value)

    @staticmethod
    def _ability(op):
        line = _LINES[list(SectorInstruction).index(op) + 1]
        abilities, _ = parse_compiled_activation_line(line, card_name="Space Beleren", keywords=())
        ability, = abilities
        return replace(ability, builtin_semantic_key=op.value)

    def _stack(self, op, *, actor="A", ref="S"):
        ability = self._ability(op)
        self.host.semantics[op.value] = SimpleNamespace(
            key=op.value, version=1, ability_id=f"ability:{ability.ability_id}",
            handlers=(activated_ability_catalog_descriptor(ability),), event="activate", event_condition=None,
            trigger_limit=None, effects=(op.effect(),), active_zone="battlefield", target_schema=None,
            cost_schema=activated_ability_cost(ability), provenance={}, capability_dependencies=SECTOR_CAPABILITIES,
        )
        item = StackItem(
            "stack-" + ref, ref, "activated_ability", actor, "Loyalty ability", semantic_key=op.value,
            source_object_id=self.walker.object_id,
            context={"currently_resolving": True, "source_logical_object_id": self.walker.logical_object_id},
        )
        self.host.state.stack.append(item)
        return item

    def _request(self, op=SectorInstruction.COUNTER, *, actor="A", ref="S"):
        item = self._stack(op, actor=actor, ref=ref)
        query = sector_query(self.host, actor=actor, stack_item=item, effect=op.effect())
        context = SemanticChoiceContext(
            actor, ref, actor, item.label, self.walker.ref, None, item.semantic_key, 1, query,
            self.walker.logical_object_id, self.walker.object_id,
        )
        handler = SectorSelectionHandler(op)
        prepared = handler.prepare(op.effect(), context)
        continuation = SemanticChoiceContinuation(
            handler.handler_id, 1, ref, prepared.continuation_effect, (), None, "",
            SemanticChoiceFrame(item.semantic_key, 1, ref, 0, actor),
        ).with_pending_choice("decision-" + ref)
        return handler, item, continuation, prepared.request

    def _answer(self, request, choice="alpha", *, actor=None):
        handler, item, continuation, _ = request
        response = {"action": "choose", "choice": choice}
        query = sector_query(self.host, actor=actor or item.controller, stack_item=item,
                             effect=continuation.effect, response=response)
        return handler.complete(continuation, response, query).intents[0]

    def _compile(self, **changes):
        from quorune.oracle_ir import compile_oracle_card

        # Avoid the legacy name-bound helper. Preserve the exact four printed clauses.
        name = "Sector Witness"
        record = minimal_card_record(
            oracle_id="sector-witness", name=name, mana_cost="{2}{W}{U}", mana_value=4,
            type_line="Legendary Planeswalker — Jace",
            oracle_text="\n".join(_LINES).replace("Space Beleren", name),
        )
        face, = compile_oracle_card(record).faces
        binding = sector_face_handler(name)
        original = replace(face, **changes)
        result, = binding.compile_fn(
            (original,), material_line_for=_without_parenthetical_reminder,
            capability_registry=None, capability_profile="traditional",
        )
        return original, result

    @staticmethod
    def _sector_programs():
        from quorune.oracle_ir import generated_programs
        from quorune.rules.capabilities import load_default_capability_registry
        from stub_state_support import NoRulingsDatabase

        record = minimal_card_record(
            oracle_id="sector-program-witness", name="Space Beleren", mana_cost="{2}{W}{U}",
            mana_value=4, type_line="Legendary Planeswalker — Jace", oracle_text="\n".join(_LINES),
        )
        # Exercise both SemanticProgram construction passes with the real compiler.
        # Provisional syntax does not require granting the missing production row.
        programs = generated_programs(
            NoRulingsDatabase(), record, capability_registry=load_default_capability_registry(),
        )
        return {p.ability_id: p for p in programs}

    def test_sector_generated_program_boundary(self):
        from quorune.compiler.nonleaf_effect_closure import direct_effect_program_is_closed

        programs = self._sector_programs()
        self.assertEqual(programs["static:front:n1"].provenance["template_id"], "space-sculptor-v1")
        for line, op in enumerate(SectorInstruction, start=2):
            program = programs[f"ability:ab{line}"]
            self.assertEqual(program.effects, [op.effect()])
            self.assertEqual(sector_program_dependencies(program), SECTOR_CAPABILITIES)
            self.assertTrue(direct_effect_program_is_closed(program))
            building = replace(program, handlers=[])
            self.assertFalse(direct_effect_program_is_closed(building))
            with self.assertRaises(ValueError):
                sector_program_dependencies(building)
            for field_index, mutation in enumerate((
                {"effects": [{**op.effect(), "members": []}]},
                {"effects": [op.effect(), op.effect()]},
                {"effects": [{"op": "sector_unknown"}]},
                {"cost_schema": {**program.cost_schema, "loyalty_delta": True}},
                {"active_zone": "graveyard"}, {"target_schema": {}},
                {"handlers": [], "provenance": {}},
                {"capability_dependencies": [], "capability_closure": None},
            )):
                with self.subTest(op=op, field_index=field_index, fields=tuple(mutation)), self.assertRaises(ValueError):
                    replace(program, **mutation)

    def test_sector_provisional_source_requires_its_front_node(self):
        from quorune.semantic_choices.sector_selection import supports_sector_operation

        programs = self._sector_programs()
        for line, op in enumerate(SectorInstruction, start=2):
            building = replace(programs[f"ability:ab{line}"], handlers=[])
            self.assertTrue(supports_sector_operation(building, op.value))
            for face in (None, "back", "Front", 1, ["front"]):
                candidate = deepcopy(building)
                if face is None:
                    candidate.provenance.pop("face_id")
                else:
                    candidate.provenance["face_id"] = face
                with self.subTest(operation=op, face=face):
                    self.assertFalse(supports_sector_operation(candidate, op.value))
            for key, value in (("template_id", "other"), ("source_span", {"line": line})):
                candidate = deepcopy(building)
                candidate.provenance[key] = value
                with self.subTest(operation=op, field=key):
                    self.assertFalse(supports_sector_operation(candidate, op.value))
            changed = deepcopy(building)
            changed.provenance["source_span"]["line"] = line + 1
            changed.ability_id = f"ability:ab{line + 1}"
            changed.key = f"{changed.oracle_id}:{changed.ability_id}"
            self.assertFalse(supports_sector_operation(changed, op.value))

    def test_sector_generated_stack_routes(self):
        from quorune.rules.sectors import SCULPTOR_LKI, sculptor_departures
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution

        programs = self._sector_programs()
        registry = default_semantic_choice_registry()
        for line, op in enumerate(SectorInstruction, start=2):
            program = programs[f"ability:ab{line}"]
            item = self._stack(op, actor="D", ref=f"COPY{line}")
            item.kind = "activated_ability_copy"
            item.semantic_key = program.key
            self.host.semantics[program.key] = program
            effect, = program.effects
            if op is SectorInstruction.BLOCK:
                self.assertNotIn(op.value, registry.operations)
                with self.assertRaises(SemanticNodeError):
                    prepare_source_bound_resolution(self.host, item, effect, 1)
                self.assertEqual(self.host.state.continuous_effects, [])
                self.assertEqual(prepare_source_bound_resolution(self.host, item, effect, 0), (True, None))
                self.assertEqual(len(self.host.state.continuous_effects), 1)
            else:
                handler = registry.handler_for_operation(op.value)
                self.assertIs(handler.instruction, op)
                query = sector_query(self.host, actor="D", stack_item=item, effect=effect)
                self.assertEqual(query.controller, "D")
                self.assertIsNone(query.selected)
                self.assertEqual(query.members, frozenset())
            if op is SectorInstruction.DESTROY:
                key = (self.walker.object_id, self.walker.logical_object_id)
                updates = sculptor_departures(self.host, [item.to_dict()], {key: self.walker})
                item.context[SCULPTOR_LKI] = updates[item.ref]
                self.walker.zone = "graveyard"
                self.walker.zone_change_counter += 1
                self.assertFalse(self.host._stabilize())
                self.assertEqual(designation(self.a), Sector.ALPHA)
                chosen = sector_query(self.host, actor="D", stack_item=item, effect=query.binding(),
                                      response={"choice": "alpha"})
                self.assertEqual({member[0] for member in chosen.members}, {"a", "b"})
            self.host.state.stack.pop()
        self.assertFalse(self.host._stabilize())
        self.assertIsNone(designation(self.a))

    def test_registered_sector_group_retains_only_the_current_loyalty_form(self):
        from common import register_current_fixture_programs
        from quorune.card_programs.adapters import compile_card_program, retain_card_form_programs
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry
        from quorune.util import stable_json
        from stub_state_support import NoRulingsDatabase

        record = minimal_card_record(
            oracle_id="sector-retention-witness", name="Space Beleren", mana_cost="{2}{W}{U}",
            mana_value=4, type_line="Legendary Planeswalker — Jace", loyalty="3",
            oracle_text="\n".join(_LINES),
        )
        db = NoRulingsDatabase()
        caps = load_default_capability_registry()
        args = dict(capability_registry=caps, capability_profile="commander_review")
        ir = compile_oracle_card(record, **args)
        direct = compile_card_program(db, record, trust_level="trusted", **args)
        form, = (p for p in direct.abilities if p.event == "intrinsic_entry")
        self.assertEqual(form.ability_id, "static:front:intrinsic-entry-loyalty")
        self.assertEqual(form.provenance["card_form_descriptor"]["amount"], 3)
        ordinary = tuple(p for p in direct.abilities if p is not form)
        self.assertEqual(len(ordinary), 4)

        def wire(programs):
            return stable_json({p.key: p.to_dict() for p in programs})

        registry = SemanticRegistry(include_builtin_packs=False)
        for _ in range(2):
            register_current_fixture_programs(db, registry, (record,), capability_registry=caps)
            self.assertEqual(wire(direct.abilities), wire(registry.programs_for_oracle(record.oracle_id)))
        stale = replace(ordinary[0], provenance={**ordinary[0].provenance, "source_rulings_hash": "0" * 64})
        for case, lowered, stored, prior in (
            ("partial lowering", ordinary[:-1], ordinary, ()),
            ("partial registration", ordinary, ordinary[:-1], ()),
            ("partial prior", ordinary, ordinary, ordinary[:-1]),
            ("stale prior", ordinary, ordinary, (stale, *ordinary[1:])),
        ):
            with self.subTest(case=case):
                candidate = SemanticRegistry(include_builtin_packs=False)
                for program in stored:
                    candidate.put(program)
                retain_card_form_programs(db, record, ir, candidate, lowered, existing_programs=prior, **args)
                self.assertEqual(wire(stored), wire(candidate.programs_for_oracle(record.oracle_id)))

    def test_sectors_pinned_face(self):
        _, face = self._compile()
        self.assertEqual(tuple(n.text.replace(face.face_name, "Space Beleren") for n in face.nodes), _LINES)
        self.assertEqual([n.span.line for n in face.nodes], [1, 2, 3, 4])
        self.assertEqual(face.nodes[0].mechanics, ("space sculptor",))
        self.assertEqual([n.cost["loyalty_delta"] for n in face.nodes[1:]], [1, -1, -5])
        self.assertEqual([n.effects for n in face.nodes[1:]], [(op.effect(),) for op in SectorInstruction])

    def test_sectors_neutral_binding(self):
        from quorune.compiler.p2_face_registry import FaceHandler

        binding = sector_face_handler("Sector Witness")
        self.assertIsInstance(binding, FaceHandler)
        self.assertEqual(binding.face_names, {"Sector Witness"})
        self.assertEqual(set(binding.required_capabilities),
                         {*SECTOR_CAPABILITIES, "counter.producer.intrinsic_entry"})
        _, face = self._compile()
        self.assertTrue(all(n.lowerable and n.target_schema is None for n in face.nodes))

    def test_sector_entry_counter_withdrawal_across_profiles(self):
        from capability_registry_support import registry_downgrading
        from quorune.compiler.card_form_rules import compile_card_form_rules
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry

        entry = "counter.producer.intrinsic_entry"
        record = minimal_card_record(
            oracle_id="sector-entry-witness", name="Space Beleren", mana_cost="{2}{W}{U}",
            mana_value=4, type_line="Legendary Planeswalker — Jace", loyalty="3",
            oracle_text="\n".join(_LINES),
        )
        form, = compile_card_form_rules(record, compiled_face_ids=("front",)).nodes
        self.assertEqual(form.capability_dependencies, (entry,))
        self.assertEqual(form.descriptor()["counter_name"], "loyalty")
        original = load_default_capability_registry()
        withdrawn = registry_downgrading(entry)
        denial = f"capability:status:{entry}:implemented"
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                before = compile_oracle_card(record, capability_registry=original, capability_profile=profile)
                after = compile_oracle_card(record, capability_registry=withdrawn, capability_profile=profile)
                self.assertFalse(any(denial in row.blockers for row in before.material_residuals))
                self.assertNotEqual(after.status, "exact")
                affected = [row for row in after.material_residuals if denial in row.blockers]
                self.assertEqual([row.text for row in affected], [record.oracle_text])
                self.assertEqual(len(after.faces[0].nodes), 4)
                for node in after.faces[0].nodes:
                    self.assertEqual(set(node.capability_dependencies), set(SECTOR_CAPABILITIES))
                    self.assertNotIn(entry, node.capability_dependencies)

    def test_sectors_withdrawal(self):
        _, face = self._compile()
        self.assertFalse(face.exact)
        self.assertEqual(len(face.residuals), 4)
        for node, residual in zip(face.nodes, face.residuals, strict=True):
            self.assertFalse(node.exact)
            self.assertEqual(set(residual.blockers), {"capability:" + cap for cap in SECTOR_CAPABILITIES})

    def test_sectors_near_miss(self):
        original, _ = self._compile()
        for source, variant in (("each creature", "target creature"), ("−5:", "−4:"),
                                ("this turn", "until your next turn"), ("Opponents", "You")):
            changed = replace(original, oracle_text=original.oracle_text.replace(source, variant))
            faces = (changed,)
            self.assertIs(sector_face_handler(original.face_name).compile_fn(
                faces, material_line_for=_without_parenthetical_reminder, capability_registry=None,
                capability_profile="traditional"), faces)

    def test_sectors_nonholders_first(self):
        self.assertEqual([event[0] for event in self.host.events], ["C", "D", "B"])
        self.host.add("holder", "A")
        self.host.add("other", "B")
        self.assertTrue(self.host._stabilize())
        self.assertEqual(self.host.pending.actors, ["B"])
        self.host.choose("gamma")
        self.assertEqual(self.host.pending.actors, ["A"])
        self.host.choose("alpha")
        self.assertIsNone(self.host.pending)

    def test_sectors_one_per_creature(self):
        self.assertEqual([row[2]["card"] for row in self.host.events], ["B", "C", "A"])
        self.assertFalse(self.host._stabilize())
        self.assertEqual(len(self.host.events), 3)
        self.assertIsNone(designation(self.walker))

    def test_sectors_late_entry(self):
        new = self.host.add("new", "A")
        self.assertTrue(self.host._stabilize())
        self.assertIsNone(designation(new))
        self.host.choose("gamma")
        self.assertEqual(creatures_in_sector(self.host, "gamma"), ("new",))
        self.assertEqual(creatures_in_sector(self.host, "alpha"), ("a", "b"))

    def test_sectors_control_and_second_source(self):
        self.a.controller = "D"
        self.host.add("second", "B", sculptor=True, creature=False)
        self.walker.phased_out = True
        self.assertFalse(self.host._stabilize())
        self.assertEqual(designation(self.a), Sector.ALPHA)
        self.assertEqual(len(self.host.events), 3)

    def test_sectors_copy_and_blink(self):
        copy = self.host.add("copy", "B")
        copy.annotations = deepcopy(self.a.annotations)
        self.assertIsNone(designation(copy))
        self.a.zone_change_counter += 2
        self.assertIsNone(designation(self.a))
        self.assertTrue(self.host._stabilize())
        self.host.choose("gamma")
        self.host.choose("beta")
        self.assertEqual(designation(self.a), Sector.GAMMA)
        self.assertEqual(designation(copy), Sector.BETA)

    def test_sectors_effective_keyword(self):
        self.host.data["walker"]["keywords"] = []
        self.assertFalse(self.host._stabilize())
        self.assertIsNone(designation(self.a))
        self.host.data["a"]["keywords"] = ["Space Sculptor"]
        self.assertTrue(self.host._stabilize())
        for sector in ("gamma", "alpha", "beta"):
            self.host.choose(sector)
        self.assertEqual(designation(self.a), Sector.BETA)

    def test_sectors_live_types(self):
        self.host.data["a"]["type_line"] = "Artifact"
        self.b.phased_out = True
        self.assertEqual(sector_members(self.host, "alpha"), frozenset())
        self.assertEqual(designation(self.a), Sector.ALPHA)
        self.host.data["a"]["type_line"] = "Creature"
        self.assertEqual(creatures_in_sector(self.host, "alpha"), ("a",))

    def test_sectors_last_source(self):
        self.walker.zone = "graveyard"
        self.assertFalse(self.host._stabilize())
        self.assertTrue(all(designation(card) is None for card in (self.a, self.b, self.c)))
        self.assertFalse(same_sector(self.a, self.b))

    def test_sectors_stack_lki(self):
        from quorune.rules.sectors import SCULPTOR_LKI, sculptor_departures

        item = self._stack(SectorInstruction.DESTROY)
        updates = sculptor_departures(self.host, [item.to_dict()],
                                      {(self.walker.object_id, self.walker.logical_object_id): self.walker})
        item.context[SCULPTOR_LKI] = updates[item.ref]
        self.walker.zone = "graveyard"
        self.walker.zone_change_counter += 1
        late = self.host.add("late", "D")
        self.assertFalse(self.host._stabilize())
        self.assertIsNone(designation(late))
        self.assertEqual(creatures_in_sector(self.host, "alpha"), ("a", "b"))
        self.host.state.stack.clear()
        self.assertFalse(self.host._stabilize())
        self.assertIsNone(designation(self.a))

    def test_sectors_copies(self):
        first = self._request()
        copied = self._request(actor="D", ref="COPY")
        self.assertEqual(copied[2].effect["player"], "D")
        self.assertNotEqual(copied[2].effect["stack_id"], first[2].effect["stack_id"])
        with self.assertRaises(SemanticChoiceError):
            self._answer((first[0], copied[1], first[2], first[3]), actor="D")

    def test_sectors_resolution_only(self):
        op = SectorInstruction.COUNTER
        item = self._stack(op)
        self.assertEqual(op.effect(), {"op": "sector_put_plus_one"})
        item.context["currently_resolving"] = False
        with self.assertRaises(SemanticChoiceError):
            sector_query(self.host, actor="A", stack_item=item, effect=op.effect())
        with self.assertRaises(SemanticChoiceError):
            SectorSelectionHandler(SectorInstruction.BLOCK)

    def test_sectors_countered_stack(self):
        request = self._request(SectorInstruction.DESTROY)
        self.host.state.stack.clear()
        with self.assertRaises(SemanticChoiceError):
            self._answer(request)
        self.assertEqual(creatures_in_sector(self.host, "alpha"), ("a", "b"))

    def test_sectors_changed_membership(self):
        _, item, continuation, _ = self._request()
        self.a.zone_change_counter += 2
        self.host.data["b"]["type_line"] = "Artifact"
        self.assertTrue(self.host._stabilize())
        self.host.choose("beta")
        snapshot = sector_query(self.host, actor="A", stack_item=item, effect=continuation.effect,
                                response={"choice": "beta"})
        self.assertEqual({key for key, _, _ in snapshot.members}, {"a", "c"})

    def test_sectors_privacy(self):
        _, _, continuation, request = self._request()
        self.assertEqual(set(request.payload()), {"stack", "operation", "prompt", "legal_actions"})
        self.assertEqual(request.choice.legal_values, ("alpha", "beta", "gamma"))
        self.assertNotIn("members", continuation.effect)
        self.assertNotIn(self.a.logical_object_id, json.dumps(request.payload()))

    def test_sectors_disconnect(self):
        handler, item, continuation, _ = self._request()
        registry = SemanticChoiceRegistry((handler,)).freeze()
        restored_handler, restored = registry.decode_continuation(json.loads(json.dumps(continuation.to_dict())))
        self.assertEqual((handler, continuation), (restored_handler, restored))
        self.host.active_seats = ("B", "C", "D")
        with self.assertRaises(SemanticChoiceError):
            sector_query(self.host, actor="A", stack_item=item, effect=restored.effect, response={"choice": "alpha"})

    def test_pending_sector_decision_binds_actor_id_domain_and_frame(self):
        handler, item, continuation, request = self._request()
        decision = DecisionGroup(
            "decision-S", "semantic.choice", "pilot", ["A"], ["choose"], {"A": request.payload()},
            responses={"A": {"action": "choose", "choice": "gamma"}}, continuation=continuation.to_dict(),
        )
        validate_sector_decision(decision, continuation)
        forged = deepcopy(decision.payload_by_actor)
        forged["A"]["legal_actions"][0]["choice_schema"]["legal_values"].append("delta")
        for decision_index, change in enumerate(({"decision_id": "previous"}, {"actors": ["C"]}, {"role": "observer"},
                       {"payload_by_actor": forged}, {"simultaneous": True}, {"allowed_actions": ["pass"]})):
            with self.subTest(decision_index=decision_index), self.assertRaises(SemanticChoiceError):
                validate_sector_decision(replace(decision, **change), continuation)
        response = decision.responses["A"]
        query = sector_query(self.host, actor="A", stack_item=item, effect=continuation.effect, response=response)
        for mutation in ({"stack_object": "other"}, {"instruction_pointer": 1}, {"pending_choice_id": None},
                         {"controller": "B"}, {"semantic_program_version": 2}):
            modified = replace(continuation, semantic_frame=replace(continuation.semantic_frame, **mutation))
            with self.subTest(mutation=mutation), self.assertRaises(SemanticChoiceError):
                handler.complete(modified, response, query)
        item.context["source_logical_object_id"] = "different"
        with self.assertRaises(SemanticChoiceError):
            sector_query(self.host, actor="A", stack_item=item, effect=continuation.effect, response=response)

    def test_sectors_reject_response(self):
        _, item, continuation, _ = self._request()
        for answer in ({"choice": "Alpha"}, {"choice": 1}, {"choice": "alpha", "members": []},
                       {"choice": "beta", "action": "pass"}, {"choice": "alpha", "choice_schema": {}}):
            with self.subTest(answer=answer), self.assertRaises(SemanticChoiceError):
                sector_query(self.host, actor="A", stack_item=item, effect=continuation.effect, response=answer)
        with self.assertRaises(SemanticChoiceError):
            sector_query(self.host, actor="B", stack_item=item, effect=continuation.effect, response={"choice": "alpha"})

    def test_sector_activation_rechecks_each_direct_dependency(self):
        op = SectorInstruction.COUNTER
        item = self._stack(op)
        program = self.host.semantics[item.semantic_key]
        for missing in SECTOR_CAPABILITIES:
            program.capability_dependencies = tuple(cap for cap in SECTOR_CAPABILITIES if cap != missing)
            with self.subTest(withdrawn=missing), self.assertRaises(SemanticChoiceError):
                sector_query(self.host, actor="A", stack_item=item, effect=op.effect())

    def test_sectors_mutation(self):
        for op in SectorInstruction:
            item = self._stack(op, ref=op.value)
            program = self.host.semantics[item.semantic_key]
            self.assertEqual(sector_program_dependencies(program), SECTOR_CAPABILITIES)
            for field, replacement in (("cost_schema", {**program.cost_schema, "loyalty_delta": True}),
                                       ("target_schema", {}), ("handlers", ()),
                                       ("effects", ({**op.effect(), "members": []},))):
                with self.subTest(op=op, field=field), self.assertRaises(ValueError):
                    sector_program_dependencies(SimpleNamespace(**{**vars(program), field: replacement}))

    def test_sectors_rollback(self):
        request = self._request()
        before = deepcopy((self.host.events, self.host.state.cards, self.host.state.continuous_effects))
        self.b.ref = self.a.ref
        with self.assertRaises(GameRuleError):
            self._answer(request)
        self.b.ref = before[1]["b"].ref
        self.assertEqual(before, (self.host.events, self.host.state.cards, self.host.state.continuous_effects))

    def test_sectors_replay(self):
        request = self._request()
        restored = deepcopy(self.host)
        saved = SemanticChoiceContinuation.from_dict(json.loads(json.dumps(request[2].to_dict())))
        for table, frame in ((self.host, request[2]), (restored, saved)):
            snapshot = sector_query(table, actor="A", stack_item=table.state.stack[0], effect=frame.effect,
                                    response={"choice": "alpha"})
            self.assertEqual(snapshot.binding(), saved.effect)
            self.assertEqual(snapshot.members, sector_members(self.host, "alpha"))
        self.assertEqual(restored.events, self.host.events)

    def test_sectors_price_matrix(self):
        from quorune.rules.activation.availability import _loyalty_availability
        from quorune.rules.activation.cost_modifiers import loyalty_quote

        state = self.host.state
        state.turn_sequence, state.active_player, state.phase, state.step = 7, "A", "precombat_main", "main"
        for op, delta in zip(SectorInstruction, (1, -1, -5), strict=True):
            ability = self._ability(op)
            self.assertEqual(loyalty_quote(self.host, "A", self.walker, ability).delta, delta)
            if delta < 0:
                for amount in range(7):
                    self.walker.counters["loyalty"] = amount
                    expected = ("unpayable", "insufficient_loyalty") if amount < -delta else None
                    self.assertEqual(_loyalty_availability(self.host, "A", self.walker, ability), expected)

    def test_sectors_timing(self):
        from quorune.cast_timing import ActionWindow
        from quorune.rules.activation.availability import _main_phase_timing

        state = self.host.state
        for phase, seat, busy in product(("precombat_main", "postcombat_main", "combat"), ("A", "B"), (True, False)):
            state.phase, state.step, state.active_player, state.priority_player = phase, "main", seat, "A"
            state.stack = [object()] if busy else []
            expected = not busy and seat == "A" and phase != "combat"
            self.assertEqual(_main_phase_timing(self.host, "A"), expected)
            self.assertEqual(ActionWindow.capture(state, "A").as_sorcery, expected)
            self.assertFalse(ActionWindow.capture(state, "A", during_resolution=True).as_sorcery)

    def test_sectors_cost_survives_counter(self):
        from quorune.loyalty_usage import committed_loyalty_uses
        from quorune.rules.activation.commit import _commit_resource_costs

        self.host.state.turn_sequence = 5
        self.walker.counters["loyalty"] = 3
        proposal = SimpleNamespace(seat="A", details={"loyalty_cost_delta": -1})
        _commit_resource_costs(self.host, proposal, self.walker, self._ability(SectorInstruction.COUNTER), {}, None)
        self._stack(SectorInstruction.COUNTER)
        self.host.state.stack.pop()
        self.assertEqual(self.walker.counters["loyalty"], 2)
        self.assertEqual(self.host.events[-1][1], "cost.loyalty")
        for turn, expected in ((5, 1), (6, 0)):
            self.assertEqual(committed_loyalty_uses(
                self.walker.annotations, logical_object_id=self.walker.logical_object_id, turn_sequence=turn,
            ), expected)
        self.assertFalse(self.a.counters)

    def _resolve_block(self):
        op = SectorInstruction.BLOCK
        item = self._stack(op)
        result = resolve_sector_block(self.host, item, op.effect(), actor="A")
        self.host.state.stack.pop()
        return result

    def test_sectors_pair_matrix(self):
        from quorune.rules.block_prohibitions import block_prohibition_verdict

        self.assertIsNone(block_prohibition_verdict(self.host, self.a, self.c))
        self._resolve_block()
        for first, second in product(Sector, repeat=2):
            self.a.annotations["sector_designation"]["sector"] = first.value
            self.c.annotations["sector_designation"]["sector"] = second.value
            expected = None if first == second else (False, "declaration_restriction:same_sector")
            self.assertEqual(block_prohibition_verdict(self.host, self.a, self.c), expected)

    def test_sectors_turn_and_changes(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        from quorune.rules.block_prohibitions import block_prohibition_verdict

        self._resolve_block()
        late = self.host.add("late", "A")
        self.assertTrue(self.host._stabilize())
        self.host.choose("gamma")
        self.assertEqual(block_prohibition_verdict(self.host, late, self.b)[0], False)
        self.walker.zone = "graveyard"
        self.assertFalse(self.host._stabilize())
        self.assertIsNone(block_prohibition_verdict(self.host, late, self.b))
        self.host.add("other", "D", sculptor=True, creature=False)
        self.assertTrue(self.host._stabilize())
        for value in ("alpha", "gamma", "beta", "gamma"):
            self.host.choose(value)
        self.assertEqual(block_prohibition_verdict(self.host, late, self.b)[0], False)
        self.assertEqual(expire_end_of_turn_continuous_effects(self.host.state), 1)
        self.assertIsNone(block_prohibition_verdict(self.host, late, self.b))

    def test_sectors_offers_and_commands(self):
        from quorune.engine import CommanderEngine
        from quorune.rules.block_declaration import TeamCombat, validate_block_assignments

        self._resolve_block()
        host = self.host
        host.state.combat = SimpleNamespace(attackers={self.a.object_id: "D"})
        sides = SimpleNamespace(
            blockable_attackers=lambda *_: {self.a.object_id}, defense=lambda seat: (seat,),
            controllers=lambda *_: (("D", self.c),), costs=lambda *_: ((), ()),
        )
        host._combat_sides = lambda: sides
        host._current_attacker_cards = lambda: (self.a,)
        host._resolve_object = lambda _, ref, **kw: host.state.cards[ref.lower()]
        host._can_block = lambda a, b: CommanderEngine._can_block(host, a, b)
        host._block_declaration_costs = lambda *_: ()
        host._declaration_restrictions = lambda _, domains: (domains, (), ())
        with (patch.object(TeamCombat, "read", return_value=sides),
              patch("quorune.engine.typed_blocker_requirements", return_value=[]),
              patch("quorune.engine.typed_attacker_block_requirements", return_value=[])):
            problem, *_ = CommanderEngine._block_declaration_components(host, "D")
            self.assertNotIn(self.c.ref, problem.domains)
            with self.assertRaisesRegex(GameRuleError, "same_sector"):
                validate_block_assignments(host, "D", {self.c.ref: self.a.ref})

    def test_sectors_counter_set(self):
        from quorune.semantic_runtime.intents import PlaceCountersOnSetIntent

        request = self._request()
        intent = self._answer(request)
        self.assertIsInstance(intent, PlaceCountersOnSetIntent)
        self.assertEqual((intent.actor, intent.source_ref, intent.counter_name, intent.amount), ("A", "WALKER", "+1/+1", 1))
        self.assertEqual({key for key, _, _ in intent.spec.selected}, {"a", "b"})
        self.assertIsNone(intent.declared_attack_members)
        self.assertIsNone(intent.paired_loyalty_source)
        self.assertEqual(self._answer(request, "gamma").spec.selected, frozenset())

    def test_sectors_destroy_set(self):
        from quorune.semantic_runtime.intents import DestroyPermanentSetIntent

        request = self._request(SectorInstruction.DESTROY)
        self.walker.zone = "graveyard"
        self.walker.zone_change_counter += 1
        intent = self._answer(request, "beta")
        self.assertIsInstance(intent, DestroyPermanentSetIntent)
        self.assertFalse(intent.regeneration_prohibited)
        self.assertIsNone(intent.followup)
        self.assertEqual(intent.spec.selected, frozenset({("c", self.c.logical_object_id, "C")}))
        self.assertEqual(intent.source_ref, self.walker.ref)

    def _replacement_identity(self, op):
        from quorune.semantic_choices.intent_replacement import (
            semantic_intent_identity, validate_semantic_intent_identity,
        )

        request = self._request(op)
        kind, original = semantic_intent_identity(self._answer(request))
        restored = validate_semantic_intent_identity(kind, json.loads(json.dumps(original)))
        self.assertEqual(semantic_intent_identity(self._answer(request)), (kind, restored))
        self.b.zone_change_counter += 2
        self.assertNotEqual(semantic_intent_identity(self._answer(request)), (kind, restored))

    def test_sectors_destroy_replacement(self):
        self._replacement_identity(SectorInstruction.DESTROY)

    def test_sectors_counter_replacements(self):
        self._replacement_identity(SectorInstruction.COUNTER)

    def test_sectors_native_parity(self):
        from quorune import affected_permanents as affected
        from quorune.object_query import ObjectQueryResult

        for i in range(12):
            self.host.add(f"late{i}", "B")
        self.assertTrue(self.host._stabilize())
        for i in range(12):
            self.host.choose("alpha" if i % 2 else "beta")
        spec = self._answer(self._request()).spec
        rows = tuple(ObjectQueryResult(
            card.object_id, card.ref, card.printed_name, card.owner, card.controller, card.zone,
            types=("creature",), logical_object_id=card.logical_object_id,
        ) for card in self.host.state.cards.values() if card is not self.walker)
        args = dict(actor="A", active_seats=self.host.active_seats, apnap_order=self.host.apnap_order())
        outcomes = []
        original = affected._try_native_select_affected

        def observe(*args, **kwargs):
            result = original(*args, **kwargs)
            outcomes.append(result is not None)
            return result

        with patch.object(affected, "_try_native_select_affected", side_effect=observe):
            accelerated = affected.select_affected_permanents(rows, spec, **args)
        with patch.object(affected, "_try_native_select_affected", return_value=None):
            reference = affected.select_affected_permanents(rows, spec, **args)
        self.assertEqual(outcomes, [True])
        self.assertEqual(accelerated, reference)
        self.assertEqual({r.object_id for r in reference}, {"a", "b", *(f"late{i}" for i in range(1, 12, 2))})
