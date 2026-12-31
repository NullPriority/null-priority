from __future__ import annotations
from quorune.carddb import CardDatabase
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT

from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, capability_dependencies_for_node, load_default_capability_registry
from quorune.record import authoritative_state_hash
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from tests.engine_card_fixture_support import bind_witness_methods


def turn_record(text: str, *, type_line: str = "Sorcery") -> CardRecord:
    return CardRecord(oracle_id="fixture-fixed-extra-turn", name="Fixed Extra Turn Witness",
        mana_cost="{2}", mana_value=2, type_line=type_line, oracle_text=text,
        power="2" if "Creature" in type_line else None, toughness="2" if "Creature" in type_line else None,
        loyalty=None, defense=None, colors=(), color_identity=(), keywords=(), produced_mana=(),
        layout="normal", released_at="2026-08-07", legalities={"commander": "legal"}, faces=(), raw={})


class FixedExtraTurnCompilerTests(unittest.TestCase):
    # CR 500.7: represented extra turns are created individually after the
    # current turn, and the most recently created one is taken first. A target
    # remains a normal announced and resolution-revalidated player target.
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, *, type_line="Sorcery"):
        return compile_oracle_card(turn_record(text, type_line=type_line),
            capability_registry=self.registry, capability_profile="commander_review")

    def test_mindslaver_exact_activation_shape_withdrawal_and_mutations(self):
        from quorune.rules.extra_turn_shapes import fixed_next_turn_control_node_capabilities
        from quorune.turn_priority_model import FIXED_NEXT_TURN_CONTROL_CAPABILITY, TURN_CONTROL_LIFETIME_VERSION_FIELD

        prefix = "{4}, {T}, Sacrifice this artifact: "
        clause = "You control target player during that player's next turn."
        text = prefix + clause + " (You see all cards that player could see and make all decisions for them.)"
        ir = self.compile(text, type_line="Artifact")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("activated_ability", node.kind)
        self.assertEqual(text, node.text)
        self.assertEqual("any", node.target_schema["player_relation"])
        self.assertEqual({"op": "control_next_turn", "player": "$target.0", TURN_CONTROL_LIFETIME_VERSION_FIELD: 1},
                         dict(node.effects[0]))
        self.assertIn(FIXED_NEXT_TURN_CONTROL_CAPABILITY, node.capability_dependencies)

        def capabilities(effect, target):
            return fixed_next_turn_control_node_capabilities(
                effects=(effect,), target_schema=target, mechanic_ids=node.mechanics,
            )

        for mutation in ({"player": "$controller"}, {TURN_CONTROL_LIFETIME_VERSION_FIELD: True},
                         {TURN_CONTROL_LIFETIME_VERSION_FIELD: 2}, {"other": "unsupported"}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                capabilities({**node.effects[0], **mutation}, node.target_schema)
        for mutation in ({"count": True}, {"count": 2}, {"player_relation": "opponent"}):
            with self.subTest(target=mutation), self.assertRaises(ValueError):
                capabilities(node.effects[0], {**node.target_schema, **mutation})

        for neighbor in (clause.replace("next turn", "next combat"), clause + " Draw a card."):
            with self.subTest(neighbor=neighbor):
                self.assertTrue(self.compile(prefix + neighbor, type_line="Artifact").material_residuals)

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == FIXED_NEXT_TURN_CONTROL_CAPABILITY).update(
            status="blocked", blockers=["next-turn control unavailable"],
        )
        unavailable = compile_oracle_card(turn_record(text, type_line="Artifact"),
                                          capability_registry=CapabilityRegistry(raw), capability_profile="commander_review")
        self.assertTrue(unavailable.material_residuals)
        with patch("quorune.compiler.extra_turn_templates.fixed_next_turn_control_effect_template", return_value=None):
            self.assertTrue(self.compile(text, type_line="Artifact").material_residuals)

    def test_fixed_extra_turn_controller_and_target_grammar_preserves_recipients(self):
        for text, count, player, relation in (
            ("Take an extra turn after this one.", 1, "$controller", None),
            ("Take two extra turns after this one.", 2, "$controller", None),
            ("Target player takes an extra turn after this one.", 1, "$target.0", "any"),
            ("Target opponent takes an extra turn after this one.", 1, "$target.0", "opponent"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(count, len(node.effects))
                self.assertTrue(all(effect == {"op": "extra_turn", "player": player, "source": "$source"} for effect in node.effects))
                self.assertIn("turn.extra.fixed_after_current", node.capability_dependencies)
                if relation is None:
                    self.assertIsNone(node.target_schema)
                else:
                    self.assertEqual(relation, node.target_schema["player_relation"])
                    self.assertIn("target.revalidate_resolution", node.capability_dependencies)

    def test_fixed_extra_turn_reuses_activation_and_trigger_carriers(self):
        for text, kind in (
            ("{1}, {T}: Take an extra turn after this one.", "activated_ability"),
            ("Whenever you cast a creature spell, take an extra turn after this one.", "triggered_ability"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Artifact")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual(kind, ir.faces[0].nodes[0].kind)

    def test_unrepresented_extra_turn_qualifiers_and_riders_remain_material(self):
        for text in (
            "Take X extra turns after this one.",
            "Take an extra turn after the next turn.",
            "Take an extra turn after this one if you control a Wizard.",
            "Take an extra turn after this one. At the beginning of the next end step, you lose the game.",
            "Each player takes an extra turn after this one.",
            "Take one extra turns after this one.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_extra_turn_shape_dependency_and_compiler_mutants_fail_closed(self):
        from quorune.rules.extra_turn_shapes import fixed_extra_turn_node_capabilities
        text = "Target player takes an extra turn after this one."
        node = self.compile(text).faces[0].nodes[0]
        effect = dict(node.effects[0])
        for change in ({"player": "$source.controller"}, {"player": []}, {"source": "$target.0"}, {"quantity": True}):
            with self.subTest(change=change):
                self.assertEqual((), fixed_extra_turn_node_capabilities(effects=({**effect, **change},),
                    target_schema=node.target_schema, mechanic_ids=node.mechanics))
        schema = {**node.target_schema, "count": True}
        self.assertEqual((), fixed_extra_turn_node_capabilities(effects=node.effects,
            target_schema=schema, mechanic_ids=node.mechanics))
        self.assertEqual((), fixed_extra_turn_node_capabilities(effects=node.effects,
            target_schema=None, mechanic_ids=node.mechanics))
        self.assertNotIn("turn.extra.fixed_after_current", capability_dependencies_for_node(
            effects=({**effect, "quantity": True},), target_schema=node.target_schema, mechanic_ids=node.mechanics))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == "turn.extra.fixed_after_current").update(
            status="blocked", blockers=["extra turn scheduler unavailable"])
        blocked = compile_oracle_card(turn_record(text), capability_registry=CapabilityRegistry(raw), capability_profile="commander_review")
        self.assertNotEqual("exact", blocked.status)
        self.assertTrue(blocked.material_residuals)
        with patch("quorune.compiler.resolution_effect_templates.fixed_extra_turn_effect_template", return_value=None):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)
        self.assertTrue(mutant.material_residuals)


import test_bound_effect_programs as _witnesses
@bind_witness_methods(_witnesses.BoundEffectProgramRuntimeTests, "session", "add", "checkpoint", "resolve", "replay")
class FixedExtraTurnRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "fixed-extra-turns.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/fixed-extra-turn-cards.json"], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Extra turns', land_count=99, db=cls.db)

    tearDownClass = native_database_teardown()

    import test_bound_effect_programs as _witnesses

    def ready(self, session, source, mana):
        from quorune.turn_step_owner import TURN_STEPS
        session.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        return self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, mana)

    def assert_whole_admission(self, session, name):
        try:
            from capability_registry_support import assert_whole_admission as _assert_whole_admission
        except ImportError:
            from tests.capability_registry_support import assert_whole_admission as _assert_whole_admission
        _assert_whole_admission(self, session, self.db.lookup(name))

    def advance_to_scheduled_turn(self, session, turn_id):
        for _ in range(64):
            if session.state.current_turn is not None and session.state.current_turn.turn_id == turn_id:
                self.assertTrue(session.state.current_turn.extra)
                return
            if session.state.pending_decision.kind == "cleanup.discard":
                principal = session.pending_principals()[0]
                context = session.packet(principal, full=True)["decision"]["ctx"]
                cards = [card["id"] for card in context["hand"][:context["count"]]]
                discarded = scenario.accepted_action(self, session.act, principal, {"a": "discard", "cards": cards})
                continue
            self.assertEqual("priority", session.state.pending_decision.kind)
            passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        self.fail("Scheduled extra turn did not begin through ordinary turn progression")

    def test_original_turn_spells_lock_recipients_schedule_lifo_and_replay(self):
        session = self.session(336010)
        first = self.add(session.engine, "Time Warp", zone="hand")
        second = self.add(session.engine, "Time Stretch", zone="hand")
        for card in (first, second):
            self.assert_whole_admission(session, card.printed_name)
        action = self.ready(session, first, {"U": 15})
        self.checkpoint(session)
        for seat in "BCD":
            self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:B", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        malformed = session.act("pilot:A", {"action_id": action["id"], "targets": ["unknown"], "pay": "auto"})
        self.assertFalse(malformed.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        cast = session.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertFalse(session.state.extra_turns)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(["B"], [turn.player for turn in session.state.extra_turns])
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(action for action in actions if action.get("card") == second.ref)
        cast = session.act("pilot:A", {"action_id": action["id"], "targets": ["A"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve(session)
        self.assertEqual(["A", "A", "B"], [turn.player for turn in session.state.extra_turns])
        self.assertEqual(3, len({turn.turn_id for turn in session.state.extra_turns}))
        self.assertEqual(0, session.state.players["A"].mana_pool.get("U", 0))
        self.assertEqual("graveyard", session.state.cards[first.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[second.object_id].zone)
        scheduled = session.state.extra_turns[0].turn_id
        self.advance_to_scheduled_turn(session, scheduled)
        self.assertEqual("A", session.state.active_player)
        self.assertEqual(["A", "B"], [turn.player for turn in session.state.extra_turns])
        self.replay(session, load=True)

    def test_original_scepter_pays_source_counter_price_before_scheduling_and_replays(self):
        session = self.session(336011)
        source = self.add(session.engine, "Magistrate's Scepter")
        source.counters["charge"] = 3
        self.assert_whole_admission(session, source.printed_name)
        action = self.ready(session, source, {})
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:B", {"action_id": action["id"], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        activated = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("charge", 0))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertFalse(session.state.extra_turns)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(["A"], [turn.player for turn in session.state.extra_turns])
        scheduled = session.state.extra_turns[0].turn_id
        self.advance_to_scheduled_turn(session, scheduled)
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("charge", 0))
        self.assertFalse(session.state.extra_turns)
        self.replay(session, load=True)

    def test_original_target_turn_spell_fizzles_after_accepted_target_concession(self):
        session = self.session(336012)
        source = self.add(session.engine, "Time Warp", zone="hand")
        self.assert_whole_admission(session, source.printed_name)
        action = self.ready(session, source, {"U": 5})
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
        self.assertEqual(["pilot:B"], session.pending_principals())
        conceded = session.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(conceded.ok, conceded.summary)
        self.assertFalse(session.state.players["B"].in_game)
        self.resolve(session)
        self.assertFalse(session.state.extra_turns)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("U", 0))
        self.replay(session, load=True)


class ScheduledTurnSkipCompilerTests(unittest.TestCase):
    def test_yosei_closed_player_and_dependent_permanent_envelope(self):
        from quorune.turn_skip_model import TARGET_PLAYER_UNTAP_SKIP_TAP_CAPABILITY, TargetPlayerUntapSkipTapSpec
        from quorune.rules.scheduled_turn_skip_shapes import scheduled_turn_skip_event_dependencies
        from types import SimpleNamespace

        registry = load_default_capability_registry()
        oracle = ("Flying\nWhen this creature dies, target player skips their next untap step. "
                  "Tap up to five target permanents that player controls.")
        card = turn_record(oracle, type_line="Legendary Creature — Dragon Spirit")
        result = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = (node for face in result.faces for node in face.nodes if node.kind == "triggered_ability")
        self.assertEqual(oracle[node.span.start:node.span.end], node.text)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"]
                          if row["id"] == TARGET_PLAYER_UNTAP_SKIP_TAP_CAPABILITY)
        capability.update(status="blocked", blockers=["The related untap skip and tap authority was withheld"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(registry.evidence_fingerprint)
        refused = compile_oracle_card(card, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", refused.status)
        self.assertIn(TARGET_PLAYER_UNTAP_SKIP_TAP_CAPABILITY, str(refused.material_residuals))

        spec = TargetPlayerUntapSkipTapSpec(5)
        self.assertEqual(spec.target_schema(), node.target_schema)
        self.assertEqual(spec.effects(), tuple(node.effects))
        self.assertIn(TARGET_PLAYER_UNTAP_SKIP_TAP_CAPABILITY, node.capability_dependencies)
        program = SimpleNamespace(effects=node.effects, target_schema=node.target_schema, coverage=node.mechanics)
        self.assertIn(TARGET_PLAYER_UNTAP_SKIP_TAP_CAPABILITY, scheduled_turn_skip_event_dependencies(program))
        for schema_index, changed in enumerate((
            {**node.target_schema, "same_player_groups": []},
            {**node.target_schema, "same_player_groups": [["target_1", "target_0"]]},
            {**node.target_schema, "groups": [{**node.target_schema["groups"][0], "count": True},
                                              node.target_schema["groups"][1]]},
        )):
            with self.subTest(schema_index=schema_index), self.assertRaises(ValueError):
                scheduled_turn_skip_event_dependencies(SimpleNamespace(
                    effects=node.effects, target_schema=changed, coverage=node.mechanics,
                ))
        from quorune.errors import GameRuleError
        from quorune.selection.target_validation import validate_grouped_target_assignment
        from quorune.targets import target_plan

        plan = target_plan(spec.target_schema())
        selected = {"target_0": ["B"], "target_1": []}
        self.assertEqual(["B"], validate_grouped_target_assignment(None, plan, selected, selected))
        with patch("quorune.selection.target_validation.optional_player_controlled_target_groups", return_value=()):
            with self.assertRaisesRegex(GameRuleError, "both contain a target"):
                validate_grouped_target_assignment(None, plan, selected, selected)
        for changed in (oracle.replace("five", "seven"), oracle.replace("permanents", "creatures"),
                        oracle.replace("that player controls", "you control")):
            invalid = turn_record(changed, type_line=card.type_line)
            self.assertNotEqual("exact", compile_oracle_card(invalid, capability_registry=registry).status)

    def test_scheduled_skip_templates_require_closed_scope_and_dependencies(self):
        from quorune.compiler.scheduled_turn_skip_templates import scheduled_turn_skip_effect_template
        from quorune.turn_skip_model import TURN_SKIP_CAPABILITY, TurnSkipSpec

        registry = load_default_capability_registry()
        examples = (
            ("You skip your next two turns.", "turn", "next", 2),
            ("Target player skips their next draw step.", "draw", "next", 1),
            ("Each opponent skips their next untap step.", "untap", "next", 1),
            ("Target opponent skips their next combat phase.", "combat", "next", 1),
            ("Target player skips their next combat phase this turn.", "combat", "this_turn", 1),
            ("Target player skips all combat phases of their next turn.", "combat", "all_of_next_turn", 1),
        )
        for text, boundary, scope, count in examples:
            with self.subTest(text=text):
                template = scheduled_turn_skip_effect_template(text)
                self.assertIsNotNone(template)
                spec = TurnSkipSpec.from_dict(template[1][0]["spec"])
                self.assertEqual((boundary, scope, count), (spec.boundary.value, spec.scope.value, spec.count))
                self.assertEqual("exact", compile_oracle_card(turn_record(text), capability_registry=registry).status)
        for text in (
            "You skip your next X turns.", "You skip your next two combat phases.",
            "Target player skips your next draw step.", "You skip the current combat phase.",
            "Target opponent skips their next combat phase if they control a creature.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(scheduled_turn_skip_effect_template(text))

        text = "Target player skips their next draw step."
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == TURN_SKIP_CAPABILITY)
        capability.update(status="blocked", blockers=["withdrawn for the dependency test"])
        self.assertNotEqual("exact", compile_oracle_card(turn_record(text), capability_registry=CapabilityRegistry(raw)).status)
        with patch("quorune.compiler.resolution_effect_templates.scheduled_turn_skip_effect_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(turn_record(text), capability_registry=registry).status)


from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class ScheduledTurnSkipRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    import test_qualified_public_history as _history

    until = _history.QualifiedPublicHistoryNativeTests.until

    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "scheduled-turn-skips.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "fixed-extra-turn-cards.json",
            fixtures / "qualified-attack-cards.json",
            fixtures / "static-step-skip-cards.json",
            fixtures / "scheduled-turn-skip-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Scheduled skips', land_count=32, db=cls.db)

    def start_yosei(self, seed, *, response=None):
        game = self.session(seed)
        source = self.add(game.engine, "Yosei, the Morning Star")
        murder = self.add(game.engine, "Murder", zone="hand")
        living = self.add(game.engine, "Generic Bound Body", seat="B", ref="yosei-eligible-body")
        phased = self.add(game.engine, "Generic Bound Plains", seat="B", ref="yosei-phase-land")
        stolen = self.add(game.engine, "Generic Bound Body", seat="C", ref="yosei-borrowed-body")
        game.engine.change_control(stolen.object_id, "B", reason="Yosei selected controller witness")
        outside = self.add(game.engine, "Generic Bound Plains", seat="C", ref="yosei-foreign-permanent")
        others = [self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"yosei-other-{i}") for i in range(3)]
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="yosei-private")
        cards = {}
        if response == "player":
            cards["orrery"] = self.add(game.engine, "Vedalken Orrery", seat="B")
            cards["response"] = self.add(game.engine, "True Believer", seat="B", zone="hand")
        if response in {"phase", "phase_and_return"}:
            cards["response"] = self.add(game.engine, "Reality Ripple", seat="B", zone="hand")
        if response == "phase_and_return":
            cards["warp"] = self.add(game.engine, "Time Warp", zone="hand")
            cards["return"] = self.add(game.engine, "Homeward Path", seat="C")
        for card in (source, murder, *cards.values()):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1, "W": 2})
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "B": 2, "U": 2})
        self.cast(game, "A", murder, [source.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertNotIn(private.ref, str(game.packet("pilot:A", full=True)))
        return game, living, phased, stolen, outside, others, cards, private

    def yosei_targets(self, player, permanents):
        return [{"group": "target_0", "ref": player},
                *({"group": "target_1", "ref": card.ref} for card in permanents)]

    def reject_yosei_targets(self, game, targets, *, principal="pilot:A"):
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action(self, game.act, principal, {"action_id": "choose", "targets": targets})
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_yosei_related_targets_untap_skip_and_phasing_replay(self):
        game, living, phased, stolen, outside, others, cards, private = self.start_yosei(
            61410101, response="phase_and_return",
        )
        pending = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertIn("same_player_groups", str(pending))
        selection = [living, phased, stolen, *others[:2]]
        self.reject_yosei_targets(game, self.yosei_targets("B", [outside]))
        self.reject_yosei_targets(game, self.yosei_targets("B", [living, living]))
        self.reject_yosei_targets(game, self.yosei_targets("B", [*selection, others[2]]))
        self.reject_yosei_targets(game, self.yosei_targets("B", selection)[1:])
        self.reject_yosei_targets(game, self.yosei_targets("B", selection), principal="pilot:C")
        self.target(game, "A", self.yosei_targets("B", selection))
        self.cast(game, "B", cards["response"], [phased.ref])
        self.resolve_top(game)
        self.priority(game, "C")
        actions = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith("activate:" + cards["return"].ref + ":")
                   and "gains control" in row["label"].casefold())
        result = scenario.accepted_action(self, game.act, "pilot:C", {"action_id": action["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[stolen.object_id].controller)
        self.assertTrue(game.state.cards[phased.object_id].phased_out)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        grant, = game.state.scheduled_turn_skips
        self.assertEqual(("B", "untap"), (grant.player, grant.spec.boundary.value))
        for card in (living, *others[:2]):
            self.assertTrue(game.state.cards[card.object_id].tapped)
        for card in (stolen, phased, outside, others[2]):
            self.assertFalse(game.state.cards[card.object_id].tapped)

        self.cast(game, "A", cards["warp"], ["B"])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda state: state.state.active_player == "B" and state.state.step == "upkeep")
        self.assertTrue(game.state.current_turn.extra)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertTrue(game.state.cards[living.object_id].tapped)
        self.assertTrue(game.state.cards[phased.object_id].phased_out)
        skipped, = (event for event in game.state.events if event.code == "turn.skip.applied")
        self.assertEqual((grant.grant_id, "untap"), (skipped.details["effect"], skipped.details["boundary"]))
        game = self.replay(game, load=True)
        sequence = game.state.turn_sequence
        self.until(game, lambda state: state.state.turn_sequence > sequence and state.state.active_player == "B"
                   and state.state.step == "upkeep")
        self.assertFalse(game.state.current_turn.extra)
        self.assertFalse(game.state.cards[living.object_id].tapped)
        self.assertFalse(game.state.cards[phased.object_id].phased_out)
        self.assertNotIn(private.ref, str(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_yosei_illegal_player_keeps_independent_legal_tap_targets(self):
        game, living, _, _, _, _, cards, _ = self.start_yosei(61410102, response="player")
        self.target(game, "A", self.yosei_targets("B", [living]))
        self.cast(game, "B", cards["response"])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[cards["response"].object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[living.object_id].tapped)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.replay(game, load=True)

    def test_yosei_zero_or_illegal_permanent_targets_keeps_the_player_skip(self):
        for offset, target_lost in enumerate((False, True)):
            with self.subTest(target_lost=target_lost):
                game, living, phased, _, _, _, cards, _ = self.start_yosei(
                    61410103 + offset, response="phase" if target_lost else None,
                )
                self.target(game, "A", self.yosei_targets("B", [phased] if target_lost else []))
                if target_lost:
                    self.cast(game, "B", cards["response"], [phased.ref])
                    self.resolve_top(game)
                    self.assertTrue(game.state.cards[phased.object_id].phased_out)
                self.assertIsNone(self.resolve(game))
                grant, = game.state.scheduled_turn_skips
                self.assertEqual(("B", "untap"), (grant.player, grant.spec.boundary.value))
                self.assertFalse(game.state.cards[living.object_id].tapped)
                self.assertFalse(game.state.cards[phased.object_id].tapped)
                self.replay(game, load=True)

    def test_actual_meditate_draws_and_skips_the_queued_extra_turn(self):
        session = self.session(61410001)
        meditate = self.add(session.engine, "Meditate", zone="hand")
        warp = self.add(session.engine, "Time Warp", zone="hand")
        for source in (meditate, warp):
            self.assert_closed(session, source)
        scenario.prepare_checkpoint(self, session, mana={"C": 5, "U": 3})
        sequence = session.state.turn_sequence
        self.cast(session, "A", meditate)
        hand = len(session.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand + 4, len(session.state.players["A"].zones["hand"]))
        self.cast(session, "A", warp, ["A"])
        self.assertIsNone(self.resolve(session))
        extra, = session.state.extra_turns
        self.assertEqual("A", extra.player)
        self.until(session, lambda game: game.state.active_player == "B")
        self.assertEqual(sequence + 1, session.state.turn_sequence)
        self.assertEqual("B", session.state.current_turn.player)
        self.assertFalse(session.state.current_turn.extra)
        skipped, = [event for event in session.state.events if event.code == "turn.skip.applied"]
        self.assertEqual((extra.turn_id, True), (skipped.details["turn"], skipped.details["extra"]))
        self.assertFalse(session.state.scheduled_turn_skips)
        self.replay(session, load=True)

    def test_actual_stonehorn_skips_only_the_announced_opponents_combat(self):
        session = self.session(61410002)
        source = self.add(session.engine, "Stonehorn Dignitary", zone="hand")
        angel = self.add(session.engine, "Blinding Angel")
        angel.acquired_control_turn_count = -1
        for card in (source, angel):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 3, "W": 1})
        self.cast(session, "A", source)
        self.target(session, "A", ["B"])
        self.assertIsNone(self.resolve(session))
        grant, = session.state.scheduled_turn_skips
        self.assertEqual(("B", "combat"), (grant.player, grant.spec.boundary.value))
        self.attack(session, [(angel, "B")])
        self.until(session, lambda game: len(game.state.scheduled_turn_skips) == 2)
        self.assertEqual(38, session.state.players["B"].life)
        self.assertEqual({"B"}, {skip.player for skip in session.state.scheduled_turn_skips})
        self.until(session, lambda game: game.state.pending_decision.kind == "replacement.order")
        self.assertEqual(["pilot:B"], session.pending_principals())
        result = session.act("pilot:B", {"action_id": "choose", "replacement": grant.grant_id})
        self.assertTrue(result.ok, result.summary)
        self.until(session, lambda game: game.state.active_player == "B" and game.state.phase == "postcombat_main")
        self.assertFalse(any(
            event.code == "step.begin" and event.active_player == "B" and event.phase == "combat"
            for event in session.state.events
        ))
        remaining, = session.state.scheduled_turn_skips
        self.assertNotEqual(grant.grant_id, remaining.grant_id)
        self.until(session, lambda game: game.state.active_player == "C" and game.state.step == "beginning_combat")
        self.assertTrue(any(
            event.code == "step.begin" and event.active_player == "C" and event.step == "beginning_combat"
            for event in session.state.events
        ))
        self.replay(session, load=True)

    def test_actual_static_draw_skip_choice_preserves_the_one_shot_after_load(self):
        session = self.session(61410003)
        fatigue = self.add(session.engine, "Fatigue", zone="hand")
        warp = self.add(session.engine, "Time Warp", zone="hand")
        sovereign = self.add(session.engine, "Infernal Sovereign", seat="B")
        bounce = self.add(session.engine, "Unsummon", zone="hand")
        private = self.add(session.engine, "Unsummon", seat="D", zone="hand", ref="skip-private")
        self.add(session.engine, "Island")
        for source in (fatigue, warp, sovereign, bounce):
            self.assert_closed(session, source)
        scenario.prepare_checkpoint(self, session, mana={"C": 4, "U": 3})
        self.cast(session, "A", fatigue, ["B"])
        self.assertIsNone(self.resolve(session))
        self.cast(session, "A", warp, ["B"])
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "replacement.order")
        self.assertEqual(["pilot:B"], session.pending_principals())
        packet = session.packet("pilot:B", full=True)
        self.assertNotIn(private.ref, json.dumps(packet))
        for seat in "ACD":
            self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
        options = packet["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        static, = [option["id"] for option in options if option["source"] == sovereign.ref]
        before = authoritative_state_hash(session.state)
        command = {"action_id": "choose", "replacement": static}
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(session.act("pilot:B", {**command, "replacement": "unknown"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        accepted = scenario.accepted_action(self, session.act, "pilot:B", command)
        self.assertEqual(1, len(session.state.scheduled_turn_skips))
        self.assertTrue(session.state.current_turn.extra)
        self.cast(session, "A", bounce, [sovereign.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[sovereign.object_id].zone)
        self.until(session, lambda game: game.state.active_player == "B" and not game.state.current_turn.extra
                   and game.state.phase == "precombat_main")
        self.assertFalse(session.state.scheduled_turn_skips)
        self.assertFalse(any(
            event.code == "step.begin" and event.active_player == "B" and event.step == "draw"
            for event in session.state.events
        ))
        self.replay(session, load=True)


class CompensatedTurnControlNativeTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Emrakul, the Promised End"

    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name) / "compensated-turn-control.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/emrakul-promised-end-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Sliver Hivelord"
        cls.deck = DeckDefinition("Compensated turn control", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        pass

    def trim_initial_hands(self, game):
        for player in game.state.players.values():
            for oid in tuple(player.zones["hand"]):
                game.engine.move_card(oid, "library", log=False, semantic_events=False)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, f"pilot:{seat}", command)

    def choose_opponent(self, game, seat, opponent):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.target", [seat]), (decision.kind, decision.actors))
        strangers = "D" if seat != "D" else "C"
        command = {"action_id": "choose", "targets": [opponent]}
        self.reject(game, strangers, command)
        self.reject(game, seat, {**command, "targets": [seat]})
        result = scenario.accepted_action(self, game.act, f"pilot:{seat}", command)

    def assert_private_view(self, game, seat, *, visible=(), hidden=()):
        encoded = json.dumps(game.packet(f"pilot:{seat}", full=True))
        for card in visible:
            self.assertIn(card.ref, encoded)
        for card in hidden:
            self.assertNotIn(card.ref, encoded)

    def test_original_discount_countered_source_skipped_turn_and_native_compensation_replay(self):
        from quorune.compensated_turn_control import PENDING_GRANTS
        from quorune.permissions import current_turn_controller

        game = self.session(1417001)
        self.trim_initial_hands(game)
        source = self.add(game.engine, self.source_name, zone="hand")
        for name in ("Ornithopter", "Grizzly Bears", "Plains", "Tarfire", "Divination", "Chandra Nalaar",
                     "Invasion of Zendikar // Awakened Skyclave"):
            self.add(game.engine, name, zone="graveyard")
        self.add(game.engine, "Pacifism", seat="B", zone="graveyard")
        meditate = self.add(game.engine, "Meditate", seat="B", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        for index in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"emrakul-counter-mana-{index}")
        mana_a = self.add(game.engine, "Plains", ref="emrakul-controlling-seat-mana")
        mana_b = self.add(game.engine, "Plains", seat="B", ref="emrakul-affected-seat-mana")
        borrowed = self.add(game.engine, "Savannah Lions", seat="B", zone="hand", ref="emrakul-compelled-cast")
        library = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="emrakul-deep-unknown")
        for index in range(8):
            self.add(game.engine, "Plains", seat="B", zone="library", ref=f"emrakul-library-filler-{index}")
        library.known_to.clear()
        library.revealed_to.clear()
        secret = self.add(game.engine, "Opt", seat="D", zone="hand", ref="emrakul-other-seat-secret")
        for card in (source, meditate, counter, borrowed):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 5})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 3})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        action = self.action(game, "A", source)
        command = {"action_id": action["id"], "pay": "manual", "payment": {"C": 5}}
        self.reject(game, "A", {**command, "payment": {"C": 4}})
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual(13, game.engine._effective_card_data(game.state.cards[source.object_id])["mana_value"])
        game = self.replay(game, load=True)
        self.choose_opponent(game, "A", "B")
        self.cast(game, "B", meditate)
        self.resolve_top(game)
        self.assertTrue(any(skip.player == "B" for skip in game.state.scheduled_turn_skips))
        spell = next(item for item in game.state.stack if item.card_object_id == source.object_id)
        self.cast(game, "B", game.state.cards[counter.object_id], [spell.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertIn(PENDING_GRANTS, game.state.players["B"].stats)
        self.assertIsNone(current_turn_controller(game.state, "B"))
        self.assert_private_view(game, "A", hidden=(borrowed, secret, library))

        self.until(game, lambda s: any(event.code == "turn.skip.applied" and event.actor == "B"
                                       for event in s.state.events))
        self.assertIn(PENDING_GRANTS, game.state.players["B"].stats)
        self.assertFalse([turn for turn in game.state.extra_turns if turn.player == "B"])
        if game.state.active_player != "D":
            self.until(game, lambda s: s.state.active_player == "D")
        if game.state.active_player != "A":
            self.until(game, lambda s: s.state.active_player == "A")
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertEqual("A", current_turn_controller(game.state, "B"))
        self.assertEqual("B", game.state.current_turn.player)
        self.assertEqual(1, len([turn for turn in game.state.extra_turns if turn.player == "B"]))
        self.assert_private_view(game, "A", visible=(borrowed,), hidden=(secret, library))
        self.assert_private_view(game, "C", hidden=(borrowed, secret, library))
        game = self.replay(game, load=True)
        self.priority(game, "B")
        decision = game.packet("pilot:A", full=True)["decision"]
        offered, = [row for row in decision["ctx"]["legal"]["actions"] if row.get("card") == borrowed.ref]
        command = {"action_id": offered["id"], "pay": "auto"}
        self.reject(game, "B", command)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[mana_b.object_id].tapped)
        self.assertFalse(game.state.cards[mana_a.object_id].tapped)
        self.assertEqual("B", game.state.cards[borrowed.object_id].controller)
        controlled_id = game.state.current_turn.turn_id
        self.until(game, lambda s: s.state.current_turn.turn_id != controlled_id)
        self.assertEqual(("B", True), (game.state.active_player, game.state.current_turn.extra))
        self.assertIsNone(current_turn_controller(game.state, "B"))
        self.assert_private_view(game, "A", hidden=(secret, library))
        self.replay(game, load=True)

    def test_original_overlapping_casts_keep_compensation_and_revoke_departed_controller(self):
        from quorune.compensated_turn_control import PENDING_GRANTS
        from quorune.permissions import current_turn_controller

        game = self.session(1417002)
        self.trim_initial_hands(game)
        one = self.add(game.engine, self.source_name, zone="hand", ref="before-compensation")
        two = self.add(game.engine, self.source_name, seat="C", zone="hand", ref="later-compensation")
        flash = self.add(game.engine, "Vedalken Orrery", seat="C")
        bear = self.add(game.engine, "Grizzly Bears", ref="legal-battlefield-contrast")
        protection_control = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B", ref="overlap-b-blue")
        private = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="overlap-known-only-to-current-controller")
        for source in (one, two, flash):
            self.assert_closed(game, source)
        self.prepare(game, mana={"C": 13})
        game.state.players["C"].mana_pool["C"] = 13
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast(game, "A", one)
        self.choose_opponent(game, "A", "B")
        self.assertIsNone(self.resolve(game))
        self.cast(game, "C", game.state.cards[two.object_id])
        self.choose_opponent(game, "C", "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A", "C"], [row["controller"] for row in game.state.players["B"].stats[PENDING_GRANTS]])
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertEqual("C", current_turn_controller(game.state, "B"))
        self.assertEqual(2, len([turn for turn in game.state.extra_turns if turn.player == "B"]))
        self.assert_private_view(game, "C", visible=(private,))
        self.assert_private_view(game, "A", hidden=(private,))
        self.priority(game, "B")
        packet = game.packet("pilot:C", full=True)["decision"]
        bounce, = [row for row in packet["ctx"]["legal"]["actions"] if row.get("card") == protection_control.ref]
        self.assertIn(bear.ref, bounce["target_schema"]["legal_refs"])
        self.assertNotIn(one.ref, bounce["target_schema"]["legal_refs"])
        self.assertNotIn(two.ref, bounce["target_schema"]["legal_refs"])
        self.reject(game, "C", {"action_id": bounce["id"], "targets": [one.ref], "pay": "auto"})
        game = self.replay(game, load=True)

        self.priority(game, "C")
        concede = {"action_id": "concede", "choices": {"confirm_concede": True}}
        result = scenario.accepted_action(self, game.act, "pilot:C", concede)
        self.assertFalse(game.state.players["C"].in_game)
        self.assertEqual("A", current_turn_controller(game.state, "B"))
        self.assert_private_view(game, "C", hidden=(private,))
        self.assert_private_view(game, "A", visible=(private,))
        self.priority(game, "B")
        self.reject(game, "A", concede)
        result = scenario.accepted_action(self, game.act, "pilot:B", concede)
        self.assertFalse(game.state.players["B"].in_game)
        self.assertIsNone(current_turn_controller(game.state, "B"))
        if game.state.active_player == "B":
            self.until(game, lambda s: s.state.active_player != "B")
        self.assertFalse(any(event.code == "turn.begin" and event.actor == "B" and event.details.get("extra")
                             for event in game.state.events))
        self.replay(game, load=True)

    def test_compensated_source_cast_and_graveyard_metric_reject_unowned_shapes(self):
        from dataclasses import replace
        from quorune.compensated_turn_control import COMPENSATED_CONTROL_CAPABILITY, TurnControlGrant
        from quorune.rules.casting.public_conditions import GRAVEYARD_CARD_TYPE_SELF_COST_CAPABILITY
        from types import SimpleNamespace
        from quorune.rules.extra_turn_shapes import (
            compensated_turn_control_runtime_dependencies, fixed_next_turn_control_node_capabilities,
        )
        from quorune.turn_priority_model import FIXED_NEXT_TURN_CONTROL_MECHANIC

        card = self.db.lookup(self.source_name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(card, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        price, trigger, protection = exact.faces[0].nodes
        self.assertIn(GRAVEYARD_CARD_TYPE_SELF_COST_CAPABILITY, price.capability_dependencies)
        self.assertIn(COMPENSATED_CONTROL_CAPABILITY, trigger.capability_dependencies)
        self.assertIn("protection.typed.debt", protection.capability_dependencies)
        self.assertIn("opponent", trigger.target_schema["player_relation"])
        with patch("quorune.compiler.extra_turn_templates.compensated_source_cast_turn_control_result", return_value=None):
            omitted = compile_oracle_card(card, **options)
        self.assertEqual((trigger.span,), tuple(residual.span for residual in omitted.material_residuals))
        with patch("quorune.compiler.cast_cost_modifier_templates._OWN_GRAVEYARD_TYPE_REDUCTION") as disabled:
            disabled.fullmatch.return_value = None
            omitted = compile_oracle_card(card, **options)
        self.assertEqual((price.span,), tuple(residual.span for residual in omitted.material_residuals))
        with self.assertRaises(ValueError):
            fixed_next_turn_control_node_capabilities(
                effects=trigger.effects, target_schema={**trigger.target_schema, "player_relation": "any"},
                mechanic_ids=(FIXED_NEXT_TURN_CONTROL_MECHANIC,),
            )
        with self.assertRaises(ValueError):
            compensated_turn_control_runtime_dependencies(SimpleNamespace(
                event="resolve", active_zone="stack", effects=trigger.effects,
                capability_dependencies=trigger.capability_dependencies,
            ))
        for forged in ({"schema_version": True}, {"controller": None}, {"compensation_source": "$source"}):
            valid = TurnControlGrant("A", "public-source")
            with self.subTest(forged=forged), self.assertRaises(ValueError):
                TurnControlGrant.from_dict({**valid.to_dict(), **forged})


    def test_cost_query_reaches_nine_types_and_excludes_the_prospective_spell(self):
        from quorune.rules.casting.public_conditions import self_graveyard_card_type_multiplier

        game = self.session(1417003)
        spell = self.add(game.engine, self.source_name, zone="graveyard")
        self.assertEqual(0, self_graveyard_card_type_multiplier(game.engine, "A", spell))
        for name in ("Ornithopter", "Grizzly Bears", "Plains", "Tarfire", "Divination", "Chandra Nalaar",
                     "Invasion of Zendikar // Awakened Skyclave", "Pacifism"):
            self.add(game.engine, name, zone="graveyard")
        self.assertEqual(9, self_graveyard_card_type_multiplier(game.engine, "A", spell))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)


class TurnDirectionTests(InheritedNativeFixture, unittest.TestCase):
    """CR 101.4, 117.3, 500.7, 602.2 and the four 2019-08-23 rulings."""

    name = "Aeon Engine"
    oid = "af471455-6b9f-4c14-bb90-a74a44ecd247"
    clause = "{T}, Exile this artifact: Reverse the game's turn order."
    text = "This artifact enters tapped.\n" + clause + (
        " (For example, if play had proceeded clockwise around the table, it now goes counterclockwise.)"
    )
    capability = "turn_order.reverse.effect"
    instruction = {"op": "reverse_turn_order", "version": 1}
    until = ScheduledTurnSkipRuntimeTests.until
    tearDownClass = native_database_teardown(temporary_attribute=None)

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Turn order",
                               commander="Isamaru, Hound of Konda", land="Plains", land_count=32)

    def _compile(self, card, profile="commander_review"):
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)

    def _game(self, seed, owners="A", *, hand=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        sources = tuple(self.add(game.engine, self.name, seat=seat, ref=f"clock-{i}",
                                 zone="hand" if hand else "battlefield") for i, seat in enumerate(owners))
        for card in sources:
            self.assert_closed(game, card)
        return game, sources

    def _start(self, seed, owners="A", *, active="A"):
        game, sources = self._game(seed, owners)
        game.state.last_normal_turn_player = active
        scenario.prepare_checkpoint(self, game, actor=active, active=active)
        return game, sources

    def _offers(self, game, source):
        seat = game.state.priority_player
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row["id"] for row in actions if row["id"].startswith("activate:" + source.ref + ":")]

    def _activate(self, game, source):
        seat = source.controller
        self.priority(game, seat)
        offer, = self._offers(game, source)
        count = game.state.turn_reversal_count
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": offer, "pay": "auto"})
        self.assertEqual(count, game.state.turn_reversal_count)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        item, = (item for item in game.state.stack if item.source_object_id == source.object_id
                 and item.kind == "activated_ability" and "copied_from_stack" not in item.context)
        self.assertFalse(item.targets)
        return item

    def _reverse(self, game, source):
        state = game.state
        before = (state.turn_sequence, state.active_player, state.phase, state.step, state.last_normal_turn_player,
                  tuple(state.turn_order), list(state.extra_turns), list(state.scheduled_turn_skips))
        count = state.turn_reversal_count
        item = self._activate(game, source)
        self.resolve_top(game)
        state = game.state
        self.assertEqual(count + 1, state.turn_reversal_count)
        self.assertEqual(before, (state.turn_sequence, state.active_player, state.phase, state.step,
                                  state.last_normal_turn_player, tuple(state.turn_order),
                                  state.extra_turns, state.scheduled_turn_skips))
        self.assertEqual([item.ref], [e.details["stack"] for e in state.events
                                     if e.code == "turn.direction" and e.details["stack"] == item.ref])

    def _pass(self, game, seat):
        self.assertEqual(seat, game.state.priority_player)
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "pass"})

    def _deny(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _concede(self, game, seat):
        self.priority(game, seat)
        scenario.accepted_action(self, game.act, "pilot:" + seat,
                                 {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertFalse(game.state.players[seat].in_game)

    def _next(self, game, seat, *, extra=False):
        sequence = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence > sequence)
        self.assertEqual((seat, extra), (game.state.active_player, game.state.current_turn.extra))

    def test_turnorder_pinned_original_and_rulings(self):
        card = self.db.by_oracle_id(self.oid)
        self.assertEqual((self.name, "{5}", "Artifact", self.text),
                         (card.name, card.mana_cost, card.type_line, card.oracle_text))
        rulings = self.db.rulings(card)
        self.assertEqual(4, len(rulings))
        self.assertEqual({("wotc", "2019-08-23")}, {(r.source, r.published_at) for r in rulings})
        self.assertCountEqual([r.comment for r in rulings], [
            "This effect reverses the turn order for players established at the beginning of the game. "
            "While the order is reversed, anything that cares about this order (such as determining "
            "in what order choices are made) will use the new order.",
            "If the turn order is reversed during a two-player game, or during a multiplayer game "
            "that only has two players left, it has no noticeable effect on the game.",
            "If the turn order is reversed during an extra turn, the next non-extra turn will be taken "
            "by the next player in turn order from the last player who took a non-extra turn. "
            "The order of any pending extra turns isn’t affected.",
            "If the game’s turn order is reversed again, it will return to the default order used at "
            "the beginning of the game.",
        ])
        face, = self._compile(card).faces
        self.assertEqual([(1, self.text.splitlines()[0]), (2, self.text.splitlines()[1])],
                         [(n.span.line, n.text) for n in face.nodes])

    def test_turnorder_typed_activation_replaces_wire(self):
        ir = self._compile(self.db.by_oracle_id(self.oid))
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, activation = ir.faces[0].nodes
        self.assertEqual(("replacement_effect", "zone-entry-state-self-tapped-v1"),
                         (entry.kind, entry.template_id))
        self.assertTrue(entry.lowerable and activation.lowerable)
        self.assertEqual(("activated_ability", "activate", "battlefield", "fixed-reverse-turn-order-v1"),
                         (activation.kind, activation.event, activation.active_zone, activation.template_id))
        self.assertEqual([self.instruction], list(activation.effects))
        self.assertIsNone(activation.target_schema)
        self.assertTrue(activation.cost["tap_source"] and activation.cost["exile_source"])
        self.assertFalse(activation.cost["sacrifice_source"])
        self.assertIn(self.capability, activation.capability_dependencies)

    def test_turnorder_grammar_and_sibling_guards(self):
        def compile_line(line, kind="Artifact"):
            return self._compile(turn_record(line, type_line=kind))

        self.assertEqual("exact", compile_line(self.clause).status)
        for variant in (self.clause.replace("{T}, ", ""), self.clause.replace("Exile", "Sacrifice"),
                        "{1}, " + self.clause, self.clause + " Activate only as a sorcery.",
                        self.clause.replace("the game's", "target player's"),
                        self.clause[:-1] + " until end of turn.", self.clause + " Draw a card."):
            with self.subTest(variant=variant):
                self.assertNotEqual("exact", compile_line(variant).status)
        self.assertNotEqual("exact", compile_line(self.clause, "Enchantment").status)
        sibling = "{4}, {T}, Sacrifice this artifact: You control target player during that player's next turn."
        self.assertEqual("exact", compile_line(sibling).status)

    def test_turnorder_default_binding_and_profiles(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.rules.extra_turn_shapes import turn_reversal_runtime_dependencies
        from dataclasses import replace

        from quorune.compiler.nonleaf_effect_closure import direct_effect_program_is_closed
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        game, (source,) = self._game(5007001)
        card = self.db.by_oracle_id(source.oracle_id)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                self.assertEqual("exact", self._compile(card, profile).status)
                # A generated ability's closure is bound to its registration profile.
                registry = game.engine.semantics
                if profile != "commander_review":
                    registry = SemanticRegistry()
                    register_generated_programs(
                        self.db, registry, (card,), trust_level="provisional",
                        capability_registry=self.registry, capability_profile=profile,
                        promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                        promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
                    )
                activation, = (p for p in registry.programs_for_oracle(self.oid) if p.event == "activate")
                self.assertEqual(("trusted", False), (activation.trust_level, activation.requires_arbiter))
                self.assertTrue(direct_effect_program_is_closed(activation))
                program = compile_best_available_card_program(
                    self.db, card, semantic_registry=registry,
                    capability_registry=self.registry, capability_profile=profile,
                )
                report = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
        activation, = (p for p in game.engine.semantics.programs_for_oracle(self.oid) if p.event == "activate")
        self.assertEqual("ab2", activation.handlers[0]["ability"]["ability_id"])
        self.assertIn(self.capability, turn_reversal_runtime_dependencies(activation))
        for activation_index, changed in enumerate(({"effects": []}, {"handlers": []}, {"active_zone": "hand"},
                        {"cost_schema": {**activation.cost_schema, "exile_source": False}})):
            with self.subTest(activation_index=activation_index):
                malformed = replace(activation, **changed)
                self.assertFalse(direct_effect_program_is_closed(malformed))
                with self.assertRaises(ValueError):
                    turn_reversal_runtime_dependencies(malformed)

    def test_turnorder_withdrawal_and_version_controls(self):
        from quorune.rules.extra_turn_shapes import turn_reversal_dependencies

        ir = self.assert_requires_capability(self.oid, self.capability)
        node = ir.faces[0].nodes[-1]
        self.assert_shared_capability_required(self.oid, "activation.source_zone_change.fixed")
        for changes in ({"version": True}, {"version": 1.0}, {"version": 0}, {"version": 2},
                        {"op": "extra_turn"}, {"player": "$controller"}):
            with self.subTest(changes=changes):
                self.assertEqual((), turn_reversal_dependencies(
                    ({**self.instruction, **changes},), None, node.mechanics, node.cost,
                ))
        for cost in (None, {**node.cost, "tap_source": 1}, {**node.cost, "sacrifice_source": True}):
            self.assertEqual((), turn_reversal_dependencies(node.effects, None, node.mechanics, cost))

    def test_turnorder_four_seat_anchor_matrix(self):
        from quorune.turn_direction import decision_order

        game, (source,) = self._start(5007002, active="B")
        self._reverse(game, source)
        self.assertEqual(list("BADC"), game.engine.apnap_order())
        for live in ("ABCD", "ABC", "ACD", "BCD", "ABD"):
            for anchor in "ABCD":
                expected = [s for s in {"A": "ADCB", "B": "BADC", "C": "CBAD", "D": "DCBA"}[anchor] if s in live]
                self.assertEqual(tuple(expected), decision_order(game.state, tuple(live), anchor))

    def test_turnorder_repeat_restores_original(self):
        game, sources = self._start(5007003, "AAA")
        for source, order in zip(sources, ("ADCB", "ABCD", "ADCB"), strict=True):
            self._reverse(game, source)
            self.assertEqual(list(order), game.engine.apnap_order())
        self._next(game, "D")
        self.assertEqual(list("DCBA"), game.engine.apnap_order())

    def test_turnorder_two_player_equivalence(self):
        from quorune.turn_direction import directed_cycle, decision_order

        for count in range(4):
            self.assertEqual(("X", "Y"), directed_cycle(("X", "Y"), count))
        game, (source,) = self._start(5007004)
        for seat in "BD":
            self._concede(game, seat)
        self.assertEqual("C", game.engine._next_active_after("A"))
        self._reverse(game, source)
        self.assertEqual(("A", "C"), decision_order(game.state, ("A", "C"), "A"))
        self.assertEqual("C", game.engine._next_active_after("A"))
        self._next(game, "C")

    def test_turnorder_wrap_and_departures(self):
        from quorune.turn_direction import decision_order
        from quorune.turn_priority_model import upcoming_turn_player

        game, (source,) = self._start(5007005)
        self._reverse(game, source)
        for live, anchor, expected in (("ABCD", "A", "ADCB"), ("AB", "D", "BA"), ("AC", "B", "AC"),
                                       ("B", "A", "B"), ("", "A", "")):
            self.assertEqual(tuple(expected), decision_order(game.state, tuple(live), anchor))
        self._concede(game, "D")
        self._concede(game, "C")
        self.assertEqual("B", upcoming_turn_player(game.state))
        self._concede(game, "B")
        self.assertTrue(game.state.game_over)
        self.assertIsNone(game.state.pending_decision)


    def test_turnorder_cast_and_noncast_entry(self):
        game, (source, direct) = self._game(5007006, "AA", hand=True)
        game.engine.move_card(direct.object_id, "battlefield", controller="A", reason="direct entry")
        self.assertTrue(direct.tapped)
        scenario.prepare_checkpoint(self, game, mana={"C": 5})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual(0, game.state.turn_reversal_count)
        self.replay(game, load=True)
        before = direct.logical_object_id
        game.engine.move_card(direct.object_id, "exile", reason="blink")
        game.engine.move_card(direct.object_id, "battlefield", controller="A", reason="return")
        self.assertNotEqual(before, direct.logical_object_id)
        self.assertTrue(direct.tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual(0, game.state.turn_reversal_count)

    def test_turnorder_competing_entry_and_untap(self):
        game, (source,) = self._game(5007007, hand=True)
        game.engine.move_card(source.object_id, "battlefield", controller="A", tapped=True, reason="enters tapped")
        self.assertTrue(source.tapped)
        scenario.prepare_checkpoint(self, game)
        self.assertFalse(self._offers(game, source))
        game.engine.schedule_extra_turn("A")
        self.checkpoint(game)
        self._next(game, "A", extra=True)
        self.until(game, lambda g: g.state.step == "upkeep")
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, game.state.turn_reversal_count)
        self.replay(game, load=True)

    def test_turnorder_tap_and_exile_price(self):
        game, (source,) = self._game(5007008)
        source.tapped = True
        self.prepare(game)
        self.assertFalse(self._offers(game, source))
        source.tapped = False
        scenario.prepare_checkpoint(self, game)
        with patch.object(game.engine, "move_card", wraps=game.engine.move_card) as move:
            item = self._activate(game, source)
        self.assertEqual(1, sum(call.args[:2] == (source.object_id, "exile") for call in move.call_args_list))
        activation, = (e.details for e in game.state.events if e.code == "stack.activate")
        self.assertEqual((item.ref, source.ref, {}, [], []),
                         tuple(activation[k] for k in ("stack", "source", "payment", "targets", "modes")))
        self.assertFalse(self._offers(game, source))
        self.assertFalse(any(e.code == "turn.direction" for e in game.state.events))
        self.replay(game, load=True)

    def test_turnorder_unavailable_and_changed_source(self):
        game, (source,) = self._start(5007009)
        offer, = self._offers(game, source)
        command = {"action_id": offer, "pay": "auto"}
        self._deny(game, "B", command)
        source = game.state.cards[source.object_id]
        source.phased_out = True
        self._deny(game, "A", command)
        game.state.cards[source.object_id].phased_out = False
        game.engine.move_card(source.object_id, "exile", reason="stale source")
        self._deny(game, "A", command)
        self.assertFalse(game.state.stack)
        self.assertFalse(any(e.code in {"stack.activate", "permanent.sacrifice", "state.creatures_died"}
                             for e in game.state.events))

    def test_turnorder_cost_replacement_and_rollback(self):
        game, (source,) = self._start(5007010)
        offer, = self._offers(game, source)
        command = {"action_id": offer, "pay": "auto"}
        self._deny(game, "A", {**command, "targets": ["D"]})
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self._activate(game, source)
        self._deny(game, "A", command)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(1, sum(e.code == "stack.activate" for e in game.state.events))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.state.turn_reversal_count)

    def test_turnorder_fault_after_payment(self):
        from quorune.errors import GameRuleError

        game, (source,) = self._start(5007011)
        offer, = self._offers(game, source)
        move = game.engine.move_card
        observed = []

        def fault(object_id, destination, **options):
            if object_id == source.object_id and destination == "exile":
                observed.append((game.state.cards[object_id].tapped, game.state.cards[object_id].zone))
                move(object_id, destination, **options)
                raise GameRuleError("Interrupted after payment")
            return move(object_id, destination, **options)

        with patch.object(game.engine, "move_card", fault):
            self._deny(game, "A", {"action_id": offer, "pay": "auto"})
        self.assertEqual([(True, "battlefield")], observed)
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self._reverse(game, source)
        self.assertEqual(1, sum(e.code == "stack.activate" for e in game.state.events))

    def test_turnorder_fault_after_direction_commit(self):
        from quorune.errors import GameRuleError

        game, (source,) = self._start(5007012)
        item = self._activate(game, source)
        for seat in "ABC":
            self._pass(game, seat)
        log = game.engine._log
        seen = []

        def fail_after_log(actor, code, *args, **kwargs):
            result = log(actor, code, *args, **kwargs)
            if code == "turn.direction":
                seen.append(game.state.turn_reversal_count)
                raise GameRuleError("Interrupt direction publication")
            return result

        with patch.object(game.engine, "_log", fail_after_log):
            self._deny(game, "D", {"action_id": "pass"})
        self.assertEqual([1], seen)
        self.assertEqual(0, game.state.turn_reversal_count)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual(item.ref, game.state.stack[-1].ref)
        self.assertNotIn("turn_reversal_committed", game.state.stack[-1].context)
        self._pass(game, "D")
        self.assertEqual(1, game.state.turn_reversal_count)
        self.assertEqual(1, sum(e.code == "turn.direction" for e in game.state.events))
        self.replay(game, load=True)

    def test_turnorder_forged_reversal_and_duplicate(self):
        from dataclasses import replace
        from quorune.errors import GameRuleError
        from quorune.semantic_runtime.turn_direction import commit_turn_reversal
        from quorune.turn_direction import ReverseTurnOrderIntent

        game, (source,) = self._start(5007013)
        item = self._activate(game, source)
        intent = ReverseTurnOrderIntent("A", item.ref, source.object_id, item.context["source_logical_object_id"])
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            commit_turn_reversal(game.engine, intent)
        self.assertEqual(before, authoritative_state_hash(game.state))
        log = game.engine._log
        checked = []

        def verify_once(actor, code, *args, **kwargs):
            if code == "turn.direction":
                for mutation in ({}, {"actor": "B"}, {"stack_ref": "old"}, {"source_id": "invented"}):
                    with self.assertRaises(GameRuleError):
                        commit_turn_reversal(game.engine, replace(intent, **mutation))
                    checked.append(mutation)
            return log(actor, code, *args, **kwargs)

        with patch.object(game.engine, "_log", verify_once):
            self.resolve_top(game)
        self.assertEqual(4, len(checked))
        self.assertEqual(1, game.state.turn_reversal_count)
        with self.assertRaises(GameRuleError):
            commit_turn_reversal(game.engine, intent)

    def _copy(self, seed, *, counter=None, copier="B"):
        game, (source,) = self._game(seed)
        favor = self.add(game.engine, "Return the Favor", seat=copier, zone="hand")
        for i in range(4):
            self.add(game.engine, "Mountain", seat=copier, ref=f"copy-red-{i}")
        if counter:
            stifle = self.add(game.engine, "Stifle", seat="D", zone="hand")
            self.add(game.engine, "Island", seat="D")
        scenario.prepare_checkpoint(self, game, favor)
        parent = self._activate(game, source)
        self.priority(game, copier)
        scenario.accepted_action(self, game.act, "pilot:" + copier, {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [parent.ref], "pay": "auto",
        })
        self.resolve_top(game)
        original, copy = game.state.stack
        self.assertEqual((parent.ref, copier, source.object_id),
                         (copy.context["copied_from_stack"], copy.controller, copy.source_object_id))
        self.assertNotEqual(original.stack_id, copy.stack_id)
        self.assertEqual(1, sum(e.code == "stack.activate" for e in game.state.events))
        if counter:
            self.cast(game, "D", stifle, [parent.ref if counter == "parent" else copy.ref])
            self.resolve_top(game)
        self.assertEqual(0, game.state.turn_reversal_count)
        return game, parent.ref, copy.ref

    def test_turnorder_copied_ability_and_lifo(self):
        for copier in "AB":
            with self.subTest(copier=copier):
                game, original, copy = self._copy(5007014, copier=copier)
                self.resolve_top(game)
                self.assertEqual([original], [i.ref for i in game.state.stack])
                self.assertEqual(list("ADCB"), game.engine.apnap_order())
                self.resolve_top(game)
                self.assertEqual(list("ABCD"), game.engine.apnap_order())
                self.assertEqual([copy, original], [e.details["stack"] for e in game.state.events
                                                    if e.code == "turn.direction"])
                self.replay(game, load=True)

    def test_turnorder_respond_counter_and_independence(self):
        for counter in ("copy", "parent"):
            game, original, copy = self._copy(5007015, counter=counter)
            self.assertEqual(list("ABCD"), game.engine.apnap_order())
            survivor, = game.state.stack
            self.assertEqual(original if counter == "copy" else copy, survivor.ref)
            self.assertEqual("exile", game.state.cards[survivor.source_object_id].zone)
            game = self.replay(game, load=True)
            game.engine.move_card(survivor.source_object_id, "graveyard", reason="new incarnation")
            # This direct zone movement is outside the accepted-command journal.
            self.resolve_top(game)
            self.assertEqual(1, game.state.turn_reversal_count)

    def test_turnorder_controller_departure(self):
        game, _, copy = self._copy(5007016)
        self._concede(game, "A")
        self.assertEqual([copy], [i.ref for i in game.state.stack])
        self.resolve_top(game)
        self.assertEqual(1, game.state.turn_reversal_count)
        self._concede(game, "B")
        self.assertEqual(1, game.state.turn_reversal_count)
        self.assertEqual(list("DC"), game.engine.apnap_order())


    def test_turnorder_normal_successor_and_forecast(self):
        from quorune.turn_priority_model import upcoming_turn_player

        for owner in "AB":
            game, (source,) = self._start(5007017, owner)
            self.assertEqual("B", upcoming_turn_player(game.state))
            self._reverse(game, source)
            before = authoritative_state_hash(game.state)
            self.assertEqual("D", upcoming_turn_player(game.state))
            self.assertEqual("D", game.engine.turn_steps.next_normal_player())
            self.assertEqual(before, authoritative_state_hash(game.state))
            self._next(game, "D")
            self.replay(game, load=True)

    def _extra(self, seed, owners="C", pending=""):
        game, sources = self._start(seed, owners)
        for seat in reversed(pending):
            game.engine.schedule_extra_turn(seat, source="pending-" + seat)
        current = game.engine.schedule_extra_turn("C", source="current")
        self.checkpoint(game)
        self._next(game, "C", extra=True)
        self.assertEqual(current.turn_id, game.state.current_turn.turn_id)
        self.assertEqual("A", game.state.last_normal_turn_player)
        return game, sources

    def test_turnorder_reversal_during_extra_turn(self):
        from quorune.turn_priority_model import upcoming_turn_player

        game, (source,) = self._extra(5007018, pending="BA")
        queue = list(game.state.extra_turns)
        self._reverse(game, source)
        game = self.replay(game, load=True)
        self.assertEqual(queue, game.state.extra_turns)
        for entry in queue:
            self.assertEqual(entry.player, upcoming_turn_player(game.state))
            self._next(game, entry.player, extra=True)
            self.assertEqual(entry.turn_id, game.state.current_turn.turn_id)
            self.assertEqual("A", game.state.last_normal_turn_player)
        self._next(game, "D")
        self.replay(game, load=True)

    def test_turnorder_double_reversal_inside_extras(self):
        game, (first, second) = self._extra(5007019, "CD", pending="D")
        self._reverse(game, first)
        self._next(game, "D", extra=True)
        self.assertEqual("A", game.state.last_normal_turn_player)
        self._reverse(game, second)
        self.assertEqual(2, game.state.turn_reversal_count)
        self.assertEqual("B", game.engine.turn_steps.next_normal_player())
        self._next(game, "B")

    def test_turnorder_nested_new_and_removed_extras(self):
        game, (source,) = self._extra(5007020, pending="BD")
        first = game.engine.schedule_extra_turn("A", source="before")
        self._reverse(game, source)
        second = game.engine.schedule_extra_turn("C", source="after")
        self.assertEqual(["C", "A", "B", "D"], [e.player for e in game.state.extra_turns])
        self._concede(game, "B")
        self.assertEqual([second, first], game.state.extra_turns[:2])
        self._next(game, "C", extra=True)
        self._next(game, "A", extra=True)
        self._next(game, "D", extra=True)
        self._next(game, "D")

    def test_turnorder_mutation_reached_and_restored(self):
        from quorune.turn_priority_model import upcoming_turn_player

        game, (source,) = self._extra(5007021)
        self._reverse(game, source)
        self.assertEqual(("A", "C"), (game.state.last_normal_turn_player, game.state.active_player))
        with patch.object(game.state, "last_normal_turn_player", game.state.active_player):
            self.assertEqual("B", upcoming_turn_player(game.state))
            self.assertNotEqual("D", game.engine.turn_steps.next_normal_player())
        self.assertEqual("D", upcoming_turn_player(game.state))
        self._next(game, "D")
        self.replay(game, load=True)

    def test_turnorder_normal_and_extra_skips(self):
        from quorune.turn_priority_model import upcoming_turn_player
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
        from quorune.turn_skip_replacements import schedule_skip_then_lose_life

        game, (source,) = self._start(5007022)
        queued = game.engine.schedule_extra_turn("B")
        extra = schedule_skip_then_lose_life(game.engine, "B", TurnBoundary.TURN, 3)
        normal = game.engine.turn_steps.schedule_skip("D", TurnSkipSpec(TurnBoundary.TURN))
        self.checkpoint(game)
        self._reverse(game, source)
        self.assertEqual("C", upcoming_turn_player(game.state))
        self.assertEqual("A", game.state.last_normal_turn_player)
        self._next(game, "C")
        skipped = [e for e in game.state.events if e.code == "turn.skip.applied"]
        self.assertEqual([("B", extra.grant_id, True), ("D", normal.grant_id, False)],
                         [(e.actor, e.details["grant"], e.details["extra"]) for e in skipped])
        self.assertEqual(queued.turn_id, skipped[0].details["turn"])
        self.assertEqual(37, game.state.players["B"].life)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.replay(game, load=True)

    def _spinner(self, seed, choice):
        game, sources = self._game(seed, "AD")
        spinner = self.add(game.engine, "Fatespinner")
        scenario.prepare_checkpoint(self, game, spinner)
        self._reverse(game, sources[0])
        self._next(game, "D")
        self.until(game, lambda g: g.state.step == "upkeep" and bool(g.state.stack))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:D"], list(game.pending_principals()))
        command = {"action_id": "choose", "choice": choice}
        self._deny(game, "A", command)
        scenario.accepted_action(self, game.act, "pilot:D", command)
        grant, = game.state.scheduled_turn_skips
        self.assertEqual(("D", choice, game.state.turn_sequence),
                         (grant.player, grant.spec.boundary.value, grant.turn_sequence))
        self._reverse(game, sources[1])
        return game, grant

    def test_turnorder_fatespinner_repeating_choices(self):
        for choice, count in (("draw", 1), ("combat", 1), ("main", 2)):
            game, grant = self._spinner(5007023, choice)
            self.until(game, lambda g: g.state.step == "end_step")
            self.assertEqual([grant.grant_id] * count, [e.details["effect"] for e in game.state.events
                                                       if e.code == "turn.skip.applied"])
            self.assertEqual([grant], game.state.scheduled_turn_skips)
            self._next(game, "A")
            self.assertFalse(game.state.scheduled_turn_skips)
            self.replay(game, load=True)

    def test_turnorder_stale_skip_and_inserted_phases(self):
        from quorune.replacement.replay import ReplacementContinuation
        from quorune.turn_skip_model import TurnBoundary
        from quorune.turn_skip_replacements import resume_turn_boundary_skip, schedule_skip_then_lose_life

        game, recurring = self._spinner(5007024, "draw")
        finite = schedule_skip_then_lose_life(game.engine, "D", TurnBoundary.DRAW, 2)
        game.engine.turn_steps.schedule_beginning_step("D", "draw", controller_only=True)
        self.checkpoint(game)
        self.until(game, lambda g: g.state.pending_decision.kind == "replacement.order")
        first = ReplacementContinuation.from_dict(game.state.pending_decision.continuation)
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "choose", "replacement": recurring.grant_id})
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(ValueError):
            resume_turn_boundary_skip(game.engine, first, finite.grant_id, error_type=ValueError)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "choose", "replacement": finite.grant_id})
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.assertEqual(38, game.state.players["D"].life)
        self.assertEqual([recurring], game.state.scheduled_turn_skips)

    def test_turnorder_turn_history_and_delayed_riders(self):
        from quorune.turn_skip_model import TurnBoundary
        from quorune.turn_skip_replacements import schedule_skip_then_lose_life

        game, (source,) = self._start(5007025)
        grant = schedule_skip_then_lose_life(game.engine, "D", TurnBoundary.UPKEEP, 2)
        turns = {seat: player.turns_begun for seat, player in game.state.players.items()}
        self.checkpoint(game)
        self._reverse(game, source)
        self.assertEqual(turns, {seat: player.turns_begun for seat, player in game.state.players.items()})
        self.assertEqual([grant], game.state.scheduled_turn_skips)
        self.assertEqual(40, game.state.players["D"].life)
        self._next(game, "D")
        self.until(game, lambda g: g.state.phase == "precombat_main")
        self.assertEqual(turns["D"] + 1, game.state.players["D"].turns_begun)
        self.assertEqual(38, game.state.players["D"].life)
        self.assertFalse(game.state.scheduled_turn_skips)
        self.replay(game, load=True)

    def test_turnorder_phasing_and_departed_boundaries(self):
        from quorune.phasing_model import PhasingRecord
        from quorune.model import TurnEntry

        game, (source,) = self._start(5007026)
        self._reverse(game, source)
        self._concede(game, "D")
        self._concede(game, "B")
        owner = game.engine.turn_steps
        held = [self.add(game.engine, "Plains", ref="held-" + s) for s in "BD"]
        for seat, card in zip("BD", held, strict=True):
            card.phased_out = True
            card.phasing_record = PhasingRecord(seat)
        with patch.object(type(owner), "_departure_expiry_players", return_value=frozenset("BD")), \
                patch.object(type(owner), "_visit_departed_turn_boundary", autospec=True) as visit:
            owner._advance_normal_rotation(TurnEntry("X11", "C", extra=True))
            visit.assert_not_called()
            self.assertFalse(any(c.phasing_record.departed_ready for c in held))
            owner._advance_normal_rotation(TurnEntry("N11", "C", extra=False))
            visit.assert_called_once_with(owner, "D")
        self.assertEqual([False, True], [c.phasing_record.departed_ready for c in held])

    def test_turnorder_active_priority_and_passes(self):
        game, (source,) = self._start(5007027, "B")
        self._activate(game, source)
        for seat in "BCDA":
            self._pass(game, seat)
        self.assertEqual("A", game.state.priority_player)
        self.assertFalse(game.state.stack)
        for seat in "ADCB":
            self._pass(game, seat)
        self.assertEqual(("A", "beginning_combat"), (game.state.priority_player, game.state.step))

    def test_turnorder_resumed_and_departed_holder(self):
        game, (source,) = self._start(5007028)
        self._reverse(game, source)
        game = self.replay(game, load=True)
        self._concede(game, "A")
        self.assertEqual("D", game.state.priority_player)
        self.assertEqual("D", game.engine.turn_priority.prepare_priority_grant("A", cleanup_frame=False).seat)
        self._concede(game, "D")
        self.assertEqual("C", game.state.priority_player)
        self.replay(game, load=True)

    def test_turnorder_shortcut_yield_and_stale_plan(self):
        from quorune.errors import StateInvariantError
        from quorune.shortcut_priority import priority_order_from
        from quorune.turn_priority_model import PriorityPassPlan

        game, (source,) = self._start(5007029)
        owner = game.engine.turn_priority
        stale = owner.prepare_priority_pass("A")
        epoch = owner.yield_change_epoch("public")
        self._reverse(game, source)
        self.assertGreater(owner.yield_change_epoch("public"), epoch)
        self.assertEqual(tuple("ADCB"), priority_order_from(game.state, "A"))
        with self.assertRaises(StateInvariantError):
            owner.commit_priority_pass(stale, automatic=True)
        current = owner.prepare_priority_pass("A")
        self.assertEqual(current, PriorityPassPlan.from_dict(current.to_dict()))
        self.assertEqual("D", current.next_seat)
        self._pass(game, "A")
        self.assertEqual(current.next_seat, game.state.priority_player)

    def test_turnorder_direction_distinguishes_loops(self):
        from quorune.mandatory_loop_model import LoopTrace
        from quorune.turn_direction import directed_roster

        game, (source,) = self._start(5007030)
        trace = LoopTrace(independent_actors=("B", "D"))
        order = directed_roster(game.state)
        self.assertEqual("B", trace.adjudicate(turn_order=order, active_player="A").diverging_seat)
        self._reverse(game, source)
        self.assertEqual(order, tuple(game.state.turn_order))
        self.assertEqual("D", trace.adjudicate(turn_order=directed_roster(game.state),
                                              active_player="A").diverging_seat)
        reversed_hash = authoritative_state_hash(game.state)
        with patch.object(game.state, "turn_reversal_count", 0):
            self.assertNotEqual(reversed_hash, authoritative_state_hash(game.state))


    def test_turnorder_activation_and_cost_triggers(self):
        game, (source, response) = self._game(5007031, "AB")
        rings = self.add(game.engine, "Rings of Brighthearth")
        scenario.prepare_checkpoint(self, game, rings, mana={"C": 2})
        item = self._activate(game, source)
        original, observer = game.state.stack
        self.assertEqual((item.ref, rings.object_id), (original.ref, observer.source_object_id))
        self.assertEqual(0, game.state.turn_reversal_count)
        self._reverse(game, response)
        self.assertEqual([original.ref, observer.ref], [s.ref for s in game.state.stack])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.resolve_top(game)
        self.assertEqual(2, game.state.turn_reversal_count)
        self.assertEqual(2, sum(e.code == "stack.activate" for e in game.state.events))
        self.replay(game, load=True)

    def _batch(self, game, label):
        from quorune.trigger_batches import begin_pending_trigger_placement, create_pending_trigger_batch
        from test_trigger_batches import trigger_payload

        order = game.engine.apnap_order()
        items = [trigger_payload(label + seat + suffix, seat) for seat in "DCBA" for suffix in "12"]
        batch = create_pending_trigger_batch(
            batch_id=label, ref=label, items=items, apnap_order=order,
            turn_sequence=game.state.turn_sequence, priority_epoch=game.state.priority_epoch,
        )
        return begin_pending_trigger_placement(batch, apnap_order=order)

    def test_turnorder_fresh_batch_and_local_order(self):
        from quorune.trigger_batches import complete_pending_trigger_group, TriggerBatchError

        game, (source,) = self._start(5007032, "B", active="B")
        self._reverse(game, source)
        batch = self._batch(game, "fresh")
        with self.assertRaises(TriggerBatchError):
            complete_pending_trigger_group(batch, controller="A", refs=["freshA2", "freshA1"])
        stack = []
        for seat in "BADC":
            refs = ["fresh" + seat + suffix for suffix in "21"]
            placed, batch = complete_pending_trigger_group(batch, controller=seat, refs=refs)
            stack.extend(i.ref for i in placed)
        self.assertIsNone(batch)
        self.assertEqual(["fresh" + seat + suffix for seat in "CDAB" for suffix in "12"], stack[::-1])

    def test_turnorder_nested_batches_and_copies(self):
        game, original, copy = self._copy(5007033)
        old = self._batch(game, "initial")
        self.resolve_top(game)
        new = self._batch(game, "second")
        self.assertEqual(tuple("ABCD"), old.apnap_order)
        self.assertEqual(tuple("ADCB"), new.apnap_order)
        self.assertEqual([original], [i.ref for i in game.state.stack])
        self.resolve_top(game)
        self.assertEqual(tuple("ADCB"), new.apnap_order)
        self.assertEqual([copy, original], [e.details["stack"] for e in game.state.events if e.code == "turn.direction"])
        self.assertEqual(1, sum(e.code == "stack.activate" for e in game.state.events))

    def test_turnorder_replacement_and_sealed_rounds(self):
        from quorune.state_based_replacement_coordination import state_based_replacement_frame
        from quorune.turn_priority_model import apnap_participants

        game, sources = self._start(5007034, "BB", active="B")
        prior = state_based_replacement_frame(game.engine)
        self._reverse(game, sources[0])
        after = state_based_replacement_frame(game.engine)
        self.assertEqual(list("ABCD"), prior["turn_order"])
        self.assertEqual(list("ADCB"), after["turn_order"])
        self.assertEqual(tuple("BADC"), apnap_participants(after["turn_order"], after["active_seats"], "B"))
        self._reverse(game, sources[1])
        self.assertEqual(list("ADCB"), after["active_seats"])
        self.assertEqual(list("ABCD"), state_based_replacement_frame(game.engine)["active_seats"])

    def test_turnorder_apnap_choice_matrix(self):
        from quorune.turn_direction import decision_order
        from itertools import combinations

        game, (source,) = self._start(5007035, "B", active="B")
        self._reverse(game, source)
        for n in range(5):
            for seats in combinations("ABCD", n):
                expected = tuple(seat for seat in "BADC" if seat in seats)
                self.assertEqual(expected, decision_order(game.state, seats, "B"))
        for invalid in (tuple("BAD"), tuple("AAC"), tuple("AX")):
            with self.assertRaises(ValueError):
                decision_order(game.state, invalid, "B")
        self._concede(game, "A")
        self.assertEqual(list("BDC"), game.engine.apnap_order())
        self.assertEqual(["pilot:D"], list(game.pending_principals()))
        self._deny(game, "C", {"action_id": "pass"})

    def test_turnorder_public_order_private_choices(self):
        game, (source,) = self._game(5007036)
        private = self.add(game.engine, "Island", seat="C", zone="hand", ref="hidden-clock-hand")
        spinner = self.add(game.engine, "Fatespinner")
        scenario.prepare_checkpoint(self, game, spinner)
        self._reverse(game, source)
        self._next(game, "D")
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.choice")
        for _ in range(2):
            for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                packet = game.packet(principal, full=True)
                self.assertEqual({"version": 1, "reversals": 1}, packet["state"]["turn"]["turn_direction"])
                self.assertNotIn(private.ref, json.dumps(packet))
                if principal != "pilot:D":
                    self.assertIsNone(packet["decision"])
                else:
                    self.assertEqual(["draw", "main", "combat"],
                                     [o["id"] for o in packet["decision"]["ctx"]["options"]])
            game = self.replay(game, load=True)
        self._deny(game, "B", {"action_id": "choose", "choice": "draw"})

    def test_turnorder_right_neighbor_invariance(self):
        from quorune.rules.directional_control import _physical_ring

        game, (source,) = self._start(5007037, "B", active="B")

        def donors():
            seats = _physical_ring(game.state)
            return {s: seats[i - 1] for i, s in enumerate(seats)}

        expected = dict(A="D", B="A", C="B", D="C")
        self.assertEqual(expected, donors())
        self._reverse(game, source)
        self.assertEqual(list("BADC"), game.engine.apnap_order())
        self.assertEqual(expected, donors())
        self._concede(game, "C")
        self.assertEqual(dict(A="D", B="A", D="B"), donors())
        self.assertEqual(list("BAD"), game.engine.apnap_order())

    def test_turnorder_team_and_range_independence(self):
        from quorune.rules.influence_snapshot import InfluenceSnapshot
        from quorune.rules.team_combat import TeamCombat
        from quorune.turn_priority_model import PriorityRotation, upcoming_turn_player
        from quorune.turn_direction import directed_roster
        from types import SimpleNamespace

        physical = tuple("ABCD")
        snapshot = InfluenceSnapshot(physical, (1, 1, 1, 1))
        state = SimpleNamespace(
            config=SimpleNamespace(format_name="two_headed_giant", giant_teams=dict(A="x", B="y", C="y", D="x")),
            players={s: SimpleNamespace(in_game=True) for s in physical}, turn_order=physical,
            scheduled_turn_skips=[], extra_turns=[], last_normal_turn_player="A", turn_reversal_count=1,
        )
        self.assertEqual(tuple("ADBC"), directed_roster(state))
        self.assertEqual(("A", "D"), TeamCombat.turn_members(state, "D"))
        self.assertEqual(("D", "B"), PriorityRotation.read(state, physical, "D").active_seats)
        self.assertEqual("B", upcoming_turn_player(state))
        state.players["B"].in_game = False
        self.assertEqual("C", upcoming_turn_player(state))
        self.assertIs(physical, state.turn_order)
        self.assertTrue(snapshot.reaches("A", "D"))
        self.assertFalse(snapshot.reaches("A", "C"))

    def test_turnorder_legacy_and_malformed_records(self):
        from quorune.model import GameState
        from quorune.turn_direction import direction_fields, read_direction

        game, _ = self._start(5007038)
        legacy = game.state.to_dict()
        self.assertNotIn("turn_direction", legacy)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(GameState.from_dict(legacy)))
        for count in (1, 2, 2**63 - 1):
            self.assertEqual(count, read_direction(direction_fields(count)))
        for mutation in ({"turn_order": list("ABCA")}, {"turn_order": list("ABC")},
                         {"last_normal_turn_player": "missing"}):
            with self.assertRaises(ValueError):
                GameState.from_dict({**legacy, **direction_fields(1), **mutation})
        for bad in (None, [], [1, 1], {}, {"version": 2, "reversals": 1},
                    {"version": True, "reversals": 1}, {"version": 1, "reversals": 1, "anchor": "B"},
                    *({"version": 1, "reversals": n} for n in (0, True, 1.0, "1", -1, 2**63))):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                GameState.from_dict({**legacy, "turn_direction": bad})

    def test_turnorder_pending_and_post_resolution(self):
        game, (source,) = self._start(5007039)
        item = self._activate(game, source)
        game = self.replay(game, load=True)
        self.assertEqual(item.stack_id, game.state.stack[-1].stack_id)
        self.assertNotIn("turn_direction", game.projector._turn_snapshot())
        self.resolve_top(game)
        self._pass(game, "A")
        game = self.replay(game, load=True)
        self.assertEqual(["A"], game.state.priority_passes)
        self.assertEqual("D", game.state.priority_player)
        self.assertEqual({"version": 1, "reversals": 1}, game.projector._turn_snapshot()["turn_direction"])
        self.assertEqual(1, sum(e.code == "turn.direction" for e in game.state.events))

    def test_turnorder_checkpoint_priority_parity(self):
        from quorune.turn_priority_model import PriorityPassPlan

        game, sources = self._start(5007040, "BB", active="B")
        for source, order in zip(sources, ("BADC", "BCDA"), strict=True):
            self._reverse(game, source)
            for index, seat in enumerate(order[:3]):
                plan = game.engine.turn_priority.prepare_priority_pass(seat)
                self.assertEqual(order[index + 1], plan.next_seat)
                self.assertEqual(tuple(order[:index + 1]), plan.passes)
                game = self.replay(game, load=True)
                self.assertEqual(plan, game.engine.turn_priority.prepare_priority_pass(seat))
                self.assertEqual(plan, PriorityPassPlan.from_dict(plan.to_dict()))
                self._pass(game, seat)
            self.assertTrue(game.engine.turn_priority.prepare_priority_pass(order[-1]).round_complete)
            self._pass(game, order[-1])

    def test_turnorder_schedule_and_game_api_parity(self):
        from quorune.turn_priority_model import upcoming_turn_player
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        game, (source,) = self._extra(5007041, pending="BA")
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.TURN))
        self.checkpoint(game)
        self._reverse(game, source)
        for seat, extra in (("A", True), ("D", False)):
            self.assertEqual(seat, upcoming_turn_player(game.state))
            restored = self.replay(game, load=True)
            self._next(game, seat, extra=extra)
            self._next(restored, seat, extra=extra)
            self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
            self.assertEqual(game.pending_principals(), restored.pending_principals())
            self.assertEqual(game.state.current_turn.turn_id, restored.state.current_turn.turn_id)
            self.assertEqual(game.engine.apnap_order(), restored.engine.apnap_order())


if __name__ == "__main__":
    unittest.main()
