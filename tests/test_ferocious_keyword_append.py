"""Native Temur Battle Rage targets, live Ferocious, and combat replay."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.projection import StateProjector
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.rules.same_target_subtype_bonus import SAME_TARGET_SUBTYPE_BONUS_CAPABILITY, SAME_TARGET_SUBTYPE_BONUS_TEMPLATE
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.ferocious_keyword_append import FEROCIOUS_KEYWORD_CAPABILITY, ferocious_creature_condition
from scripts.build_test_database import build_fixture_database


NAME = "Temur Battle Rage"


class FerociousKeywordAppendTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "ferocious-keyword.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/equipped-color-upkeep-counter-cards.json",
            ROOT / "tests/fixtures/resolution-mana-choice-cards.json",
            ROOT / "tests/fixtures/ferocious-keyword-append-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Native Ferocious", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def setup(self, seed, *, target_seat="A"):
        game = self.session(seed)
        spell = self.add(game.engine, NAME, zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat=target_seat, ref="ferocious-target")
        target.acquired_control_turn_count = -1
        qualifier = self.add(game.engine, "Grizzly Bears", ref="ferocious-power-source")
        qualifier.counters["+1/+1"] = 2
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        return game, spell, target, qualifier, removal

    def keywords(self, game, card):
        return set(game.engine._combat_keywords(game.state.cards[card.object_id]))

    def test_temur_strict_source_and_same_target_bound_shape(self):
        record = self.db.lookup(NAME)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = ir.faces[0].nodes
        self.assertIn(FEROCIOUS_KEYWORD_CAPABILITY, spell.capability_dependencies)
        self.assertEqual(1, spell.target_schema["count"])
        prefix, wrapper = spell.effects
        self.assertEqual(("Double Strike", "$target.0"), (prefix["keyword"], prefix["card"]))
        self.assertEqual(ferocious_creature_condition().to_dict(), wrapper["condition"])
        child, = wrapper["effects"]
        self.assertEqual(("Trample", "$target.0"), (child["keyword"], child["card"]))
        for before, after in (("power 4", "power 3"), ("That creature also", "Another target creature also")):
            variant = replace(record, oracle_text=record.oracle_text.replace(before, after))
            residual = compile_oracle_card(variant, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(residual.material_residuals, after)
        from quorune.compiler import ferocious_keyword_append as lowering

        with patch.object(lowering, "ferocious_keyword_append_template", return_value=None):
            omitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(omitted.material_residuals)
        game = self.session(7021900)
        self.assert_closed(game, self.add(game.engine, NAME, zone="hand"))

    def test_temur_ordinary_double_strike_when_ferocious_is_lost(self):
        game, spell, target, qualifier, removal = self.setup(7021901, target_seat="B")
        self.prepare(game, mana={"C": 1, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, (target.ref,))
        self.cast_for(game, "B", removal, (qualifier.ref,))
        pending = self.replay(game, load=True)
        self.assertIsNone(self.resolve(pending))
        self.assertEqual("hand", pending.state.cards[qualifier.object_id].zone)
        self.assertEqual({"double strike"}, self.keywords(pending, target))
        self.replay(pending, load=True)

    def test_temur_trample_uses_both_damage_steps_and_expires_at_cleanup(self):
        game, spell, target, qualifier, removal = self.setup(7021902)
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="ferocious-blocker")
        self.prepare(game, mana={"C": 1, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, (target.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"double strike", "trample"}, self.keywords(game, target))
        self.cast_for(game, "B", removal, (qualifier.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"double strike", "trample"}, self.keywords(game, target))
        self.attack(game, [(target, "B")])
        self.until(game, lambda match: match.state.pending_decision.kind == "combat.blockers")
        life = game.state.players["B"].life
        result = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: target.ref}})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda match: match.state.pending_decision.kind == "combat.damage")
        game = self.replay(game, load=True)
        first = game.act("pilot:A", {"a": "dmg", "assignments": [
            {"source": target.ref, "target": blocker.ref, "amount": 2},
        ]})
        self.assertTrue(first.ok, first.summary)
        self.assertEqual(life, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.until(game, lambda match: (
            match.state.players["B"].life < life or match.state.pending_decision.kind == "combat.damage"
        ))
        if game.state.players["B"].life == life:
            regular = game.act("pilot:A", {"a": "dmg", "assignments": [
                {"source": target.ref, "target": "B", "amount": 2},
            ]})
            self.assertTrue(regular.ok, regular.summary)
        self.assertEqual(life - 2, game.state.players["B"].life)
        self.until(game, lambda match: (
            match.state.active_player == "B" or match.state.pending_decision.kind == "cleanup.discard"
        ))
        if game.state.active_player == "A":
            cleanup = game.act("pilot:A", {"a": "discard", "cards": [qualifier.ref]})
            self.assertTrue(cleanup.ok, cleanup.summary)
        self.until(game, lambda match: match.state.active_player == "B")
        self.assertFalse(self.keywords(game, target))
        self.replay(game, load=True)

    def test_temur_illegal_only_target_fizzles_both_grants(self):
        game, spell, target, _, removal = self.setup(7021903)
        self.prepare(game, mana={"C": 1, "R": 1})
        self.checkpoint(game)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row["id"] for row in actions if row["id"].startswith(f"cast:{spell.ref}")]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": action, "targets": [target.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, (target.ref,))
        self.cast_for(game, "B", removal, (target.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(self.keywords(game, target))
        self.replay(game, load=True)


class SameTargetSubtypeBonusTests(unittest.TestCase):
    caster_name = "Lantern Course"
    body = (
        "Target creature gains trample until end of turn. "
        "It also gets +2/+0 until end of turn if you control a Golem.\nDraw a card."
    )
    target_name = "Spindle Courier"
    match_name = "Unfading Toolroom"
    draw_name = "Tailwind Seed"
    bounce_name = "Tow the Cargo"
    remove_name = "Crack the Fixture"

    @classmethod
    def setUpClass(cls):
        isolated = tempfile.TemporaryDirectory()
        cls.addClassCleanup(isolated.cleanup)
        cls.folder = Path(isolated.name)
        rows = []
        for index, (name, types, rules) in enumerate((
            (cls.caster_name, "Instant", cls.body),
            (cls.target_name, "Creature — Human Scout", ""),
            (cls.match_name, "Kindred Artifact — Golem", ""),
            (cls.draw_name, "Creature — Elf Druid", ""),
            (cls.bounce_name, "Instant", "Return target creature to its owner's hand."),
            (cls.remove_name, "Instant", "Destroy target artifact."),
        ), 1):
            stats = {"power": "3", "toughness": "4"} if "Creature" in types else {}
            rows.append({"oracle_id": f"a2845b94-726d-45cd-807d-68353521{index:04d}", "name": name,
                         "type_line": types, "oracle_text": rules, "mana_cost": "{0}", "cmc": 0,
                         "layout": "normal", "legalities": {"commander": "legal"},
                         "colors": [], "color_identity": [], "keywords": [], **stats})
        source = cls.folder / "same-target-synthetic.json"
        source.write_text(json.dumps({"schema_version": 1, "cards": rows, "rulings": []}, ensure_ascii=False),
                          encoding="utf-8")
        output = cls.folder / "same-target-synthetic.sqlite3"
        build_fixture_database(source, output)
        cls.db = CardDatabase(output)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()

    def _scene(self, mode, *, tag):
        semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db, semantics,
            tuple(self.db.lookup(name) for name in (self.caster_name, self.bounce_name, self.remove_name)),
            capability_registry=self.registry, capability_profile="commander_review", trust_level="provisional",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        cards = {}
        holder = "C" if mode == "foreign_only" else "A"
        for oid, ref, name, owner, zone in (
            ("spell", "R1", self.caster_name, "A", "hand"),
            ("target", "R2", self.target_name, "B", "battlefield"),
            ("match", "R3", self.match_name, holder, "battlefield"),
            ("draw", "R4", self.draw_name, "A", "library"),
            ("bounce", "R5", self.bounce_name, "B", "hand"),
            ("remove", "R6", self.remove_name, "B", "hand"),
        ):
            printed = self.db.lookup(name)
            cards[oid] = CardInstance(oid, ref, printed.oracle_id, printed.name, owner, owner, zone)
            players[owner].zones[zone].append(oid)
        state = GameState(
            game_id=f"original-same-target-subtype-bonus-{tag}",
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                              review_profile="commander_review"),
            players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=list(players),
            current_turn=TurnEntry("original-turn", "A", False), active_player="A", last_normal_turn_player="A",
            turn_sequence=1, started=True, phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(self.db, state, semantics)
        program, = (row for row in semantics.programs_for_oracle(cards["spell"].oracle_id) if row.event == "resolve")
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"] and engine.semantic_program_is_current_trusted(program), bound)
        engine._grant_priority("A")
        engine.pump()
        return CommanderSession(self.db, engine, StateProjector(self.db, state), initial_checkpoint=checkpoint_envelope(state))

    def _act(self, game, seat, payload):
        result = game.act(f"pilot:{seat}", payload)
        self.assertTrue(result.ok, result.summary)

    def _advance(self, game, until):
        for _ in range(32):
            if until(game.state):
                return
            self.assertEqual("priority", game.state.pending_decision.kind)
            principal, = game.pending_principals()
            self._act(game, principal.rsplit(":", 1)[-1], {"action_id": "pass"})
        self.fail("The expected original target boundary was never reached")

    def _result(self, mode, *, tag=None):
        tag = tag or mode
        game = self._scene(mode, tag=tag)
        self._act(game, "A", {"action_id": "cast:R1", "pay": "auto", "targets": ["R2"]})
        spell_ref = game.state.stack[-1].ref
        before = authoritative_state_hash(game.state)
        pending = self.folder / (tag + "-pending")
        game.save(pending, include_review=False)
        game = CommanderSession.load(self.db, pending, verify_rules=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        if mode in {"lost_subtype", "stale_target"}:
            self._advance(game, lambda state: state.priority_player == "B")
            target = "R3" if mode == "lost_subtype" else "R2"
            response = "R6" if mode == "lost_subtype" else "R5"
            self._act(game, "B", {"action_id": "cast:" + response, "pay": "auto", "targets": [target]})
            response_ref = game.state.stack[-1].ref
            self._advance(game, lambda state: all(row.ref != response_ref for row in state.stack))
        self._advance(game, lambda state: all(row.ref != spell_ref for row in state.stack))
        target = game.state.cards["target"]
        actual_keywords = game.engine._effective_card_data(target)["keywords"]
        if mode == "stale_target":
            self.assertEqual("hand", target.zone)
            self.assertNotIn("Trample", actual_keywords)
            self.assertEqual("library", game.state.cards["draw"].zone)
            self.assertFalse(game.state.continuous_effects)
        else:
            self.assertIn("Trample", actual_keywords)
            expected_power = 5 if mode == "controlled_kindred" else 3
            self.assertEqual(expected_power, game.engine._numeric_stat("target", "power"),
                             "The original subtype bonus must depend on the resolving controller's live subtype.")
            self.assertEqual(4, game.engine._numeric_stat("target", "toughness"))
            self.assertEqual("hand", game.state.cards["draw"].zone)
            self.assertIn(self.draw_name, json.dumps(game.packet("pilot:A", full=True)))
            self.assertNotIn(self.draw_name, json.dumps(game.packet("pilot:B", full=True)))
            self.assertNotIn(self.draw_name, json.dumps(game.packet("pilot:C", full=True)))
        saved = self.folder / tag
        game.save(saved, include_review=False)
        replay = replay_record(saved, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])

    def test_same_target_subtype_bonus_admits_only_the_exact_ordered_whole_spell(self):
        source = self.db.lookup(self.caster_name)
        ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(SAME_TARGET_SUBTYPE_BONUS_TEMPLATE, node.template_id)
        self.assertEqual(self.body, node.text)
        self.assertEqual(len(self.body), node.span.end)
        self.assertIn(SAME_TARGET_SUBTYPE_BONUS_CAPABILITY, node.capability_dependencies)
        prefix, conditional, draw = node.effects
        self.assertEqual((prefix["card"], conditional["effects"][0]["card"]), ("$target.0", "$target.0"))
        self.assertEqual(("draw", "$controller", 1), (draw["op"], draw["player"], draw["count"]))
        game = self._scene("controlled_kindred", tag="authority-withdrawal")
        program, = (item for item in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if item.event == "resolve")
        dependencies = tuple(capability for capability in program.capability_dependencies
                             if capability != SAME_TARGET_SUBTYPE_BONUS_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        denied = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + SAME_TARGET_SUBTYPE_BONUS_CAPABILITY,
                      denied["blockers"])
        for malformed in (
            self.body.replace("a Golem", "a Quasar"),
            self.body.replace("+2/+0", "+2/+1"),
            self.body.replace("It also gets", "Another target creature also gets"),
            self.body.replace("Draw a card.", "Target opponent draws a card."),
        ):
            with self.subTest(malformed=malformed):
                declined = compile_oracle_card(replace(source, oracle_text=malformed),
                    capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotIn(SAME_TARGET_SUBTYPE_BONUS_TEMPLATE,
                                 [other.template_id for other in declined.faces[0].nodes])

    def test_same_target_subtype_bonus_reads_live_controller_and_preserves_private_draw(self):
        with _capability_validation_snapshot():
            for mode in ("controlled_kindred", "foreign_only", "lost_subtype"):
                with self.subTest(mode=mode):
                    self._result(mode)

    def test_same_target_subtype_bonus_illegal_target_prevents_all_results(self):
        with _capability_validation_snapshot():
            self._result("stale_target")

    def test_same_target_subtype_bonus_mutant_without_condition_is_killed(self):
        original = FixedPublicStateConditionSpec.matches

        def always_matching(condition, snapshot):
            if (condition.quantity is not None and condition.quantity.query is not None
                    and condition.quantity.query.subtypes_all == ("golem",)):
                return True
            return original(condition, snapshot)

        with _capability_validation_snapshot(), patch.object(FixedPublicStateConditionSpec, "matches", always_matching):
            with self.assertRaisesRegex(AssertionError, "original subtype bonus must depend"):
                self._result("foreign_only", tag="no-gate-mutation")
