"""First Exert of an incarnation, current untap group and exact combat replay."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from test_qualified_zone_event_queries import query_record
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.exert_model import EXERT_FIRST_THIS_TURN_CAPABILITY, ExertAttackSpec
from quorune.extra_combat_model import EXTRA_COMBAT_OTHER_CREATURES_CAPABILITY, ExtraCombatUntap, decode_extra_combat_effect
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_history import incarnation_exerted_this_turn
from quorune.turn_history_model import EXERTED_PERMANENT_EVENT, TurnHistory, TurnHistoryEvent
from scripts.build_test_database import build_fixture_database


CARD = "Combat Celebrant"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class GuardedExertCombatTests(InheritedNativeFixture, unittest.TestCase):
    def test_anzrag_is_required_to_be_blocked_in_the_extra_combat_it_creates(self):
        game = self.session(906070)
        anzrag = self.add(game.engine, "Anzrag, the Quake-Mole")
        anzrag.acquired_control_turn_count = -1
        friend = self.add(game.engine, "Grizzly Bears", ref="anzrag-other-untapped")
        friend.tapped = True
        blocker_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="anzrag-first-blocker")
        blocker_c = self.add(game.engine, "Grizzly Bears", seat="C", ref="anzrag-extra-blocker")
        self.assert_closed(game, anzrag)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 3, "R": 2, "G": 2})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith(f"activate:{anzrag.ref}:"))
        activated = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

        def require_real_block(seat, blocker):
            self.until(game, lambda g: g.state.pending_decision is not None and g.state.pending_decision.kind == "combat.blockers")
            before = authoritative_state_hash(game.state)
            omitted = game.act("pilot:" + seat, {"action_id": "block", "blocks": {}})
            self.assertFalse(omitted.ok, omitted.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:" + seat, {"action_id": "block", "blocks": {blocker.ref: anzrag.ref}})
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertEqual(1, self.trigger_count(game, anzrag))

        self.attack(game, [(anzrag, "B")])
        require_real_block("B", blocker_b)
        self.resolve_top(game)
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertFalse(game.state.cards[anzrag.object_id].tapped)
        self.assertFalse(game.state.cards[friend.object_id].tapped)
        self.until(game, lambda g: g.state.pending_decision is not None and g.state.pending_decision.kind == "combat.attackers")
        self.attack(game, [(anzrag, "C")])
        game = self.replay(game, load=True)
        require_real_block("C", blocker_c)
        self.replay(game, load=True)

    def test_exert_in_a_tap_price_is_paid_before_the_independent_effect(self):
        from quorune.exert_model import EXERT_PLAYER_ANNOTATION
        from quorune.record import authoritative_state_hash

        for index, (name, price, output) in enumerate((
            ("Pride Sovereign", {"W": 1}, "two cats"),
            ("Basri, Tomorrow's Champion", {"W": 1}, "one cat"),
            ("Steward of Solidarity", {}, "warrior"),
            ("Fervent Paincaster", {}, "damage"),
            ("Hope Tender", {"C": 1}, "lands"),
            ("Angel of Condemnation", {"C": 2, "W": 1}, "exile"),
        )):
            with self.subTest(name=name):
                game = self.session(4462110+index)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                victim = self.add(game.engine, "Grizzly Bears", seat="B")
                lands = [self.add(game.engine, "Generic Bound Plains", ref=f"tapped-land-{n}") for n in range(2)]
                for land in lands:
                    land.tapped = True
                self.prepare(game, mana=price)
                self.checkpoint(game)
                ability, = (a for a in game.engine._activated_abilities(source) if a.exert_source)
                with self.assertRaises(ValueError):
                    replace(ability, tap_source=False)
                with self.assertRaises(ValueError):
                    replace(ability, sacrifice_source=True)
                action_id = "activate:" + source.ref + ":" + ability.ability_id
                offer = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                             if row["id"] == action_id)
                self.assertIs(offer["cost_summary"]["exert_source"], True)
                command = {"action_id": action_id, "pay": "auto"}
                if output in ("damage", "exile"):
                    command["targets"] = [victim.ref]
                if output == "lands":
                    command["targets"] = [land.ref for land in lands]
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:C", command).ok)
                if command.get("targets"):
                    self.assertFalse(game.act("pilot:A", {**command, "targets": ["B"]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                paid = game.act("pilot:A", command)
                self.assertTrue(paid.ok, paid.summary)
                current = game.state.cards[source.object_id]
                self.assertTrue(current.tapped)
                self.assertEqual(["A"], current.annotations[EXERT_PLAYER_ANNOTATION])
                self.assertTrue(incarnation_exerted_this_turn(game.state, current.logical_object_id))
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertEqual(1, sum(e.code == "permanent.exerted" for e in game.state.events))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if output == "damage":
                    self.assertEqual(1, game.state.cards[victim.object_id].marked_damage)
                elif output == "lands":
                    self.assertTrue(all(not game.state.cards[land.object_id].tapped for land in lands))
                elif output == "exile":
                    self.assertEqual("exile", game.state.cards[victim.object_id].zone)
                else:
                    tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                    self.assertEqual(2 if output == "two cats" else 1, len(tokens))
                    keyword = "vigilance" if output == "warrior" else "lifelink"
                    self.assertTrue(all(keyword in game.engine._combat_keywords(c) for c in tokens))
                self.replay(game, load=True)

    def test_anzrag_compiles_distinct_source_block_and_paid_turn_requirement(self):
        from unittest.mock import patch
        from quorune.compiler import source_blocked_combat
        from quorune.rules.source_blocked_combat import (
            MUST_BLOCK_SOURCE_CAPABILITY, blocked_extra_combat_effect, must_block_source_effect,
        )

        record = self.db.lookup("Anzrag, the Quake-Mole", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        triggered, activated = ir.faces[0].nodes
        self.assertEqual("creature.becomes_blocked", triggered.event)
        self.assertEqual((blocked_extra_combat_effect(),), tuple(triggered.effects))
        self.assertEqual((must_block_source_effect(),), tuple(activated.effects))
        self.assertIn(MUST_BLOCK_SOURCE_CAPABILITY, activated.capability_dependencies)
        altered = replace(record, oracle_text=record.oracle_text.replace("{3}{R}{R}{G}{G}", "{4}{R}{R}{G}{G}"))
        self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        with patch.object(source_blocked_combat, "native") as grammar:
            grammar.source_blocked_extra_combat_subject.return_value = None
            grammar.must_be_blocked_each_combat_subject.return_value = None
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "guarded-exert-combat.sqlite3"
        build_fixture_database([FIXTURES / name for name in (
            "guarded-exert-combat-cards.json", "exert-cards.json", "empty-permanent-cards.json",
            "activation-result-views-cards.json", "bound-effect-program-cards.json", "anzrag-extra-combat-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Guarded Exert and combat phases", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_guard_and_other_creature_result_bind_independently(self):
        card = self.db.lookup(CARD, fuzzy=False)
        synthetic = query_record(card.oracle_text)
        ir = compile_oracle_card(synthetic, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        offer, result = ir.faces[0].nodes
        self.assertEqual((offer.span, offer.text), (result.span, result.text))
        self.assertEqual((0, len(card.oracle_text)), (offer.span.start, offer.span.end))
        self.assertIn(EXERT_FIRST_THIS_TURN_CAPABILITY, offer.capability_dependencies)
        spec = ExertAttackSpec.from_dict(offer.handlers[0]["fragment"]["value"])
        self.assertTrue(spec.requires_unexerted_this_turn)
        self.assertIs(ExtraCombatUntap.OTHER_CONTROLLED_CREATURES, decode_extra_combat_effect(result.effects[0]))
        self.assertIn(EXTRA_COMBAT_OTHER_CREATURES_CAPABILITY, result.capability_dependencies)
        for a, b in (
            ("as it attacks", "as it blocks"),
            ("been exerted this turn", "been exerted this game"),
            ("all other creatures you control", "all other creatures they control"),
            ("additional combat phase", "additional main phase"),
        ):
            with self.subTest(wording=b):
                neighbor = replace(synthetic, oracle_text=synthetic.oracle_text.replace(a, b, 1))
                self.assertNotEqual("exact", compile_oracle_card(neighbor, capability_registry=self.registry,
                                                                capability_profile=PROFILE).status)
        admitted, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        programs = semantics.programs_for_oracle(card.oracle_id)
        for capability in (EXERT_FIRST_THIS_TURN_CAPABILITY, EXTRA_COMBAT_OTHER_CREATURES_CAPABILITY):
            program, = [p for p in programs if capability in p.capability_dependencies]
            dependencies = [key for key in program.capability_dependencies if key != capability]
            changed = replace(program, capability_dependencies=dependencies,
                              capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                           profile=PROFILE)["strict"])

    def test_versioned_history_excludes_presentation_and_unqualified_historical_frames(self):
        missing = TurnHistory(turn_sequence=1)
        self.assertNotIn("exert_occurrence_history_version", missing.to_dict())
        event = TurnHistoryEvent(EXERTED_PERMANENT_EVENT, actor="B", object_incarnation="source@1")
        with self.assertRaises(ValueError):
            TurnHistory(turn_sequence=1, events=[event])
        with self.assertRaises(ValueError):
            TurnHistory.from_dict({**missing.to_dict(), "exert_occurrence_history_version": True})
        with self.assertRaises(ValueError):
            TurnHistoryEvent(EXERTED_PERMANENT_EVENT, actor="B", object_incarnation="source@1", target="C")
        current = TurnHistory(turn_sequence=1, exert_occurrence_history_version=1, events=[event])
        self.assertEqual(current.to_dict(), TurnHistory.from_dict(current.to_dict()).to_dict())
        from types import SimpleNamespace

        state = SimpleNamespace(turn_history=missing, turn_sequence=1)
        self.assertIsNone(incarnation_exerted_this_turn(state, "source@1"))
        state.turn_history = current
        self.assertTrue(incarnation_exerted_this_turn(state, "source@1"))
        self.assertFalse(incarnation_exerted_this_turn(state, "source@2"))
        from quorune.turn_history import reset_turn_history

        state.turn_history = reset_turn_history(current, 2)
        state.turn_sequence = 2
        self.assertFalse(incarnation_exerted_this_turn(state, "source@1"))

    def attacker(self, game, name, ref, *, seat="A", tapped=False):
        card = self.add(game.engine, name, seat=seat, ref=ref)
        card.acquired_control_turn_count = -1
        card.tapped = tapped
        return card

    def offer(self, game):
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")

    def keys(self, game):
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        return {row["value"]: row["options"][0]["value"] for row in ctx.get("exert", [])}

    def declare(self, game, actors, exert=()):
        choices = self.keys(game)
        command = {"action_id": "attack", "attackers": {card.ref: "B" for card in actors},
                   "exert": {card.ref: [choices[card.ref]] for card in exert}}
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_native_extra_combat_untaps_other_creatures_and_refuses_repeat_after_untap(self):
        game = self.session(701435001)
        source = self.attacker(game, CARD, "first-exert")
        attacker = self.attacker(game, "Grizzly Bears", "attacking-other")
        bench = self.attacker(game, "Grizzly Bears", "nonattacking-other", tapped=True)
        opponent = self.attacker(game, "Grizzly Bears", "unrelated-foreign", seat="C", tapped=True)
        untap = self.add(game.engine, "Vitalize", zone="hand")
        self.add(game.engine, "Forest")
        for card in (source, untap):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.offer(game)
        offered = self.keys(game)
        self.assertIn(source.ref, offered)
        private = game.state.cards[game.state.players["A"].zones["hand"][0]]
        self.assertNotIn(private.ref, str(game.packet("pilot:C", full=True)))
        self.declare(game, (source, attacker), (source,))
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(0, game.state.extra_combat_phases)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIn(attacker.object_id, game.state.combat.attackers)
        self.assertFalse(game.state.cards[attacker.object_id].tapped)
        self.assertFalse(game.state.cards[bench.object_id].tapped)
        self.assertTrue(game.state.cards[opponent.object_id].tapped)
        self.cast(game, "A", untap)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.offer(game)
        self.assertNotIn(source.ref, self.keys(game))
        self.assertEqual(0, game.state.extra_combat_phases)
        command = {"action_id": "attack", "attackers": {source.ref: "B"}, "exert": {source.ref: [offered[source.ref]]}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.declare(game, (source,))
        self.assertEqual(0, self.trigger_count(game, source))
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        phases = [event.phase for event in game.state.events if event.turn_sequence == turn
                  and event.code == "step.begin" and event.step in ("beginning_combat", "main")]
        self.assertEqual(["combat", "postcombat_main"], phases[-2:])
        self.replay(game, load=True)

    def test_two_paid_linked_results_schedule_separate_combats_after_source_departure(self):
        game = self.session(701435002)
        first = self.attacker(game, CARD, "first-extra-combat")
        second = self.attacker(game, CARD, "second-extra-combat")
        bench = self.attacker(game, "Grizzly Bears", "second-exert-bench", tapped=True)
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for card in (first, second, bounce):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.offer(game)
        self.declare(game, (first, second), (first, second))
        self.until(game, lambda g: g.state.pending_decision.kind == "priority" and len(g.state.stack) == 2)
        self.cast(game, "B", bounce, [first.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.extra_combat_phases)
        self.assertFalse(game.state.cards[bench.object_id].tapped)
        turn = game.state.turn_sequence
        prior_starts = sum(event.code == "step.begin" and event.step == "beginning_combat"
                           and event.turn_sequence == turn for event in game.state.events)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        combats = [event for event in game.state.events if event.turn_sequence == turn
                   and event.code == "step.begin" and event.step == "beginning_combat"]
        self.assertEqual(prior_starts + 2, len(combats))
        self.assertEqual(0, game.state.extra_combat_phases)
        self.replay(game, load=True)


class FirstSourceAttackExtraCombatTests(InheritedNativeFixture, unittest.TestCase):
    name = "Aurelia, the Warleader"

    @classmethod
    def setUpClass(cls):
        import json

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = []
        for filename, names in (
            ("guarded-exert-combat-cards.json", {cls.name}),
            ("bound-effect-program-cards.json", {"Generic Bound Plains", "Grizzly Bears", "Forest", "Unsummon"}),
            ("declared-attacker-controller-life-cards.json", {"Revenge of Ravens", "Island"}),
            ("attacking-card-entry-cards.json", {"Yore-Tiller Nephilim", "Isamaru, Hound of Konda"}),
            ("creature-target-controller-controls-island-cards.json", {"Vitalize"}),
        ):
            data = json.loads((FIXTURES / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            data["rulings"] = []
            piece = folder / filename
            piece.write_text(json.dumps(data), encoding="utf-8")
            fixtures.append(piece)
        db = folder / "first-source-attack-extra-combat.sqlite3"
        build_fixture_database(fixtures, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("First source attack", [DeckEntry(commander, 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_aurelia_untaps_current_creatures_and_replays_the_grant_after_departure(self):
        game = self.session(50835011)
        engine = game.engine
        source = self.add(engine, self.name)
        source.acquired_control_turn_count = -1
        own = self.add(engine, "Grizzly Bears", ref="aurelia-current-creature")
        foreign = self.add(engine, "Grizzly Bears", seat="B", ref="noncontroller-creature")
        own.tapped = foreign.tapped = True
        observer = self.add(engine, "Revenge of Ravens", seat="B")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        self.add(engine, "Island", seat="B")
        for card in (source, bounce, observer):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.assertEqual([source.object_id, observer.object_id], [item.source_object_id for item in game.state.stack])
        self.assertTrue({"flying", "vigilance", "haste"} <= set(engine._combat_keywords(source)))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertTrue(game.state.cards[own.object_id].tapped)
        self.assertEqual(0, game.state.extra_combat_phases)
        self.resolve_top(game)
        self.assertEqual((39, 41), (game.state.players["A"].life, game.state.players["B"].life))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[own.object_id].tapped)
        self.assertTrue(game.state.cards[foreign.object_id].tapped)
        self.assertEqual(1, game.state.extra_combat_phases)
        game = self.replay(game, load=True)
        same_turn = game.state.turn_sequence
        prior_events = len(game.state.events)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self.assertEqual((same_turn, "combat", 0), (game.state.turn_sequence, game.state.phase, game.state.extra_combat_phases))
        self.assertFalse(any("main/main" in event.summary for event in game.state.events[prior_events:]))
        self.replay(game, load=True)

    def test_aurelia_entering_attacking_does_not_consume_the_new_incarnations_first_attack(self):
        from quorune.turn_history import current_turn_history_events, record_creature_attack_history
        from quorune.turn_step_owner import TURN_STEPS

        game = self.session(50835012)
        engine = game.engine
        source = self.add(engine, self.name)
        previous_incarnation = source.logical_object_id
        record_creature_attack_history(engine, source, {"target": "B", "kind": "player"})
        engine.move_card(source.object_id, "graveyard", log=False)
        entry = self.add(engine, "Yore-Tiller Nephilim")
        entry.acquired_control_turn_count = -1
        untap = self.add(engine, "Vitalize", zone="hand")
        self.add(engine, "Forest")
        for card in (source, entry, untap):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        engine._enter_step()
        engine.pump()
        engine.turn_steps.schedule_extra_combat("A", source="fixture:earlier combat grant")
        self.checkpoint(game)

        def attacks_in_turn(current, identity):
            return sum(event.object_incarnation == identity for event in current_turn_history_events(
                current.state.turn_history, turn_sequence=current.state.turn_sequence, kind="creature_attacked",
            ))

        self.attack(game, [(entry, "B")])
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        result = game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "B"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", "B", True), (current.zone, game.state.combat.attackers[current.object_id], current.tapped))
        self.assertNotEqual(previous_incarnation, current.logical_object_id)
        self.assertEqual((1, 0), (attacks_in_turn(game, previous_incarnation), attacks_in_turn(game, current.logical_object_id)))
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(1, game.state.extra_combat_phases)
        self.cast_for(game, "A", untap)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)

        self.attack(game, [(current, "B")])
        self.assertEqual((1, 1), (attacks_in_turn(game, current.logical_object_id), self.trigger_count(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.extra_combat_phases)
        game = self.replay(game, load=True)
        self.attack(game, [(game.state.cards[source.object_id], "B")])
        self.assertEqual((2, 0, 0), (attacks_in_turn(game, current.logical_object_id), self.trigger_count(game, source),
                                      game.state.extra_combat_phases))
        self.replay(game, load=True)

    def test_first_source_attack_extra_combat_rejects_other_events_and_incomplete_shapes(self):
        from quorune.rules.qualified_attacks import (
            FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY, first_source_attack_condition,
        )

        text = ("Whenever this creature attacks for the first time each turn, untap all creatures you control. "
                "After this phase, there is an additional combat phase.")
        synthetic = query_record(text)
        ir = compile_oracle_card(synthetic, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual(first_source_attack_condition(), trigger.event_condition)
        self.assertNotIn("intervening_condition", trigger.runtime_coverage)
        self.assertIs(ExtraCombatUntap.CONTROLLED_CREATURES, decode_extra_combat_effect(trigger.effects[0]))
        self.assertIn(FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY, trigger.capability_dependencies)
        for altered in (
            text.replace("this creature attacks", "a creature you control attacks"),
            text.replace("first time each turn", "second time each turn"),
            text.replace("untap all creatures you control", "untap all attacking creatures"),
            text.replace("combat phase", "main phase"),
        ):
            result = compile_oracle_card(replace(synthetic, oracle_text=altered), capability_registry=self.registry)
            self.assertTrue(result.material_residuals, altered)

        admitted, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        actual = self.db.lookup(self.name)
        program, = (item for item in semantics.programs_for_oracle(actual.oracle_id) if item.event == "creature.attacks")
        for forged in (
            replace(program, event_condition={"field": "card", "op": "eq", "value": "$source.ref"}),
            replace(program, event="creature.becomes_blocked"),
            replace(program, coverage=(*program.coverage, "intervening_condition")),
        ):
            result = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)


class ScourgeMostLifeAttackTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = ROOT / "tests" / "fixtures"
        fixtures = [source / "guarded-exert-combat-cards.json"]
        support = {
            "ability-label-composition-cards.json": {"Forest", "Plains"},
            "ability-source-counter-cards.json": {"Grizzly Bears"},
            "activation-paid-creature-subtype-cards.json": {"Isamaru, Hound of Konda"},
            "activated-self-transform-cards.json": {"Mountain", "Word of Seizing"},
            "additional-combat-and-main-cards.json": {"Relentless Assault"},
            "additional-conditional-modifier-cards.json": {"Revitalize"},
            "combat-surveil-land-return-cards.json": {"Invasion of Zendikar // Awakened Skyclave"},
            "self-loyalty-instant-permission-cards.json": {"The Wandering Emperor"},
        }
        for file, names in support.items():
            document = json.loads((source / file).read_bytes())
            rows = [card for card in document["cards"] if card["name"] in names]
            assert {card["name"] for card in rows} == names, file
            ids = {card["oracle_id"] for card in rows}
            document["cards"] = rows
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / file
            piece.write_text(json.dumps(document), encoding="utf-8")
            fixtures.append(piece)
        path = folder / "scourge-most-life-attack.sqlite3"
        build_fixture_database(fixtures, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Scourge", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_scourge_whole_card_and_exact_first_attack_life_contract(self):
        from copy import deepcopy
        from dataclasses import replace
        import json
        from unittest.mock import patch

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.extra_combat_model import (
            MOST_LIFE_ATTACK_COMBAT_CAPABILITY, ExtraCombatUntap, extra_combat_effect,
        )
        from quorune.rules.attacked_player_life import MOST_LIFE_ATTACK_COVERAGE, first_most_life_attack_condition
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests
        from test_controller_creature_keyword_absence import register_card

        name = "Scourge of the Throne"
        card = self.db.lookup(name, fuzzy=False)
        profile = "commander_review"
        expected = extra_combat_effect(ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual({1, 2, 3}, {node.span.line for node in ir.faces[0].nodes})
        trigger, = [node for node in ir.faces[0].nodes if node.event == "creature.attacks"]
        self.assertEqual(card.oracle_text.splitlines()[2], trigger.text)
        self.assertEqual(first_most_life_attack_condition(), trigger.event_condition)
        self.assertEqual((expected,), trigger.effects)
        self.assertIn(MOST_LIFE_ATTACK_COMBAT_CAPABILITY, trigger.capability_dependencies)
        self.assertIn("counter.producer.dethrone", ir.faces[0].nodes[1].capability_dependencies)

        binding, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = [p for p in semantics.programs_for_oracle(card.oracle_id)
                    if MOST_LIFE_ATTACK_COVERAGE in p.coverage]
        for changed in (replace(program, event_condition=None),
                        replace(program, coverage=tuple(tag for tag in program.coverage if tag != "intervening_condition")),
                        replace(program, effects=(extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES),))):
            rejected = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=profile)
            self.assertFalse(rejected["strict"], rejected)
        for before, after in (("for the first time each turn", "during the first combat phase"),
                              ("with the most life", "with the least life"),
                              ("untap all attacking creatures", "untap each untapped creature you control")):
            with self.subTest(after=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=profile)
                self.assertNotEqual("exact", result.status)
        raw = deepcopy(read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"))
        authority = next(row for row in raw["capabilities"] if row["id"] == MOST_LIFE_ATTACK_COMBAT_CAPABILITY)
        authority.update(status="blocked", blockers=["Withhold the first-attack most-life extra combat owner"])
        registry = CapabilityRegistry(raw)
        evidence = build_index(
            registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry, capability_profile=profile).status)
        with patch("quorune.compiler.public_trigger_conditions._first_most_life_attack_binding", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile).status)

    def scourge_scene(self, seed):
        game = self.session(seed)
        scourge = self.add(game.engine, "Scourge of the Throne")
        scourge.acquired_control_turn_count = -1
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, scourge)
        return game, scourge

    def test_scourge_first_declaration_can_be_later_and_stunned_untap_still_queues_combat(self):
        game, scourge = self.scourge_scene(906001)
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        other.counters["stun"] = 1
        idle = self.add(game.engine, "Grizzly Bears", ref="scourge-idle-tapped-creature")
        idle.tapped = True
        assault = self.add(game.engine, "Relentless Assault", zone="hand")
        self.assert_closed(game, assault)
        for index, name in enumerate(("Mountain", "Mountain", "Forest", "Forest")):
            self.add(game.engine, name, ref=f"scourge-assault-land-{index}")
        game.state.players["B"].life = game.state.players["D"].life = 54
        self.prepare(game)
        self.checkpoint(game)

        self.until(game, lambda current: current.state.step == "beginning_combat")
        first_combat = game.state.combat.damage_sequence_id
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertFalse([
            row for row in game.state.turn_history.events if row.kind == "creature_attacked"
        ])
        self.cast_for(game, "A", assault)
        self.resolve_top(game)
        self.attack(game, [(scourge, "B"), (other, "B")])
        second_combat = game.state.combat.damage_sequence_id
        self.assertNotEqual(first_combat, second_combat)
        self.assertEqual(2, self.trigger_count(game, scourge))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        live = game.state.cards[scourge.object_id]
        companion = game.state.cards[other.object_id]
        self.assertEqual((False, "B"), (live.tapped, live.attacking))
        self.assertEqual((True, "B", 0), (companion.tapped, companion.attacking, companion.counters.get("stun", 0)))
        self.assertTrue(game.state.cards[idle.object_id].tapped)
        self.assertEqual(1, game.state.extra_combat_phases)

        self.attack(game, [(live, "D")])
        self.assertNotEqual(second_combat, game.state.combat.damage_sequence_id)
        self.assertEqual(1, self.trigger_count(game, scourge))
        self.resolve_top(game)
        self.assertEqual(0, game.state.extra_combat_phases)
        self.assertEqual(2, game.state.cards[scourge.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_scourge_rechecks_life_and_combat_while_dethrone_keeps_its_declaration(self):
        for change in ("life", "control"):
            with self.subTest(change=change):
                game, scourge = self.scourge_scene(906010 + (change == "control"))
                another = self.add(game.engine, "Grizzly Bears")
                another.acquired_control_turn_count = -1
                response = self.add(game.engine, "Revitalize" if change == "life" else "Word of Seizing",
                                    zone="hand", seat="C")
                self.assert_closed(game, response)
                land_names = ("Plains", "Plains") if change == "life" else ("Mountain",) * 5
                for index, land in enumerate(land_names):
                    self.add(game.engine, land, seat="C", ref=f"scourge-response-land-{index}")
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(scourge, "B"), (another, "D")])
                self.assertEqual(2, self.trigger_count(game, scourge))
                self.cast_for(game, "C", response, [scourge.ref] if change == "control" else [])
                self.resolve_top(game)
                if change == "life":
                    self.assertEqual(43, game.state.players["C"].life)
                else:
                    live = game.state.cards[scourge.object_id]
                    self.assertEqual(("C", None), (live.controller, live.attacking))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.resolve_top(game)
                self.assertEqual(0, game.state.extra_combat_phases)
                self.assertTrue(game.state.cards[another.object_id].tapped)
                self.assertEqual(1, game.state.cards[scourge.object_id].counters["+1/+1"])
                self.replay(game, load=True)

    def test_scourge_excludes_a_lower_life_player_and_permanent_attack_receivers(self):
        for recipient in ("player", "planeswalker", "battle"):
            with self.subTest(recipient=recipient):
                game, scourge = self.scourge_scene(906020 + len(recipient))
                game.state.players["B"].life = 50
                target = "B"
                if recipient == "player":
                    game.state.players["A"].life = 55
                elif recipient == "planeswalker":
                    walker = self.add(game.engine, "The Wandering Emperor", seat="B")
                    walker.counters["loyalty"] = 4
                    target = walker.ref
                else:
                    battle = self.add(game.engine, "Invasion of Zendikar", seat="C")
                    battle.battle_protector = "B"
                    battle.counters["defense"] = 6
                    target = battle.ref
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(scourge, target)])
                self.assertEqual(0, self.trigger_count(game, scourge))
                self.assertEqual(0, game.state.extra_combat_phases)
                self.replay(game, load=True)
