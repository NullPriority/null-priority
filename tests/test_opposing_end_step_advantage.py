"""Independent current opposing-end-step creature and land checks with exact replay."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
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
from quorune.engine import TURN_STEPS
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opposing_end_step_advantage import CAPABILITY, opposing_end_step_advantage_condition
from scripts.build_test_database import build_fixture_database

CARD = "Keeper of the Accord"
PROFILE = "commander_review"


class OpponentEndStepLossFreeCounterTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Lantern Finch"
    source_text = ("At the beginning of each opponent's end step, if you didn't lose life this turn, "
                   "you may put a charge counter on this creature.")

    @classmethod
    def setUpClass(cls):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules import capabilities
        from quorune.rules.opponent_end_step_zero_life_counter import CAPABILITY as counter_capability

        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        cards = []
        for number, (name, type_line, cost, text, fields) in enumerate((
            ("Cliff Aviary", "Legendary Creature — Bird", "{W}", "", {"power": "1", "toughness": "4"}),
            ("Windward Moor", "Basic Land — Plains", "", "", {"produced_mana": ["W"]}),
            (cls.source_name, "Creature — Bird", "{W}", cls.source_text, {"power": "1", "toughness": "3"}),
            ("Windburn Notice", "Instant", "{W}", "Target player loses 2 life.", {}),
            ("Moorland Relief", "Instant", "{W}", "Target player gains 2 life.", {}),
            ("Close the Aviary", "Instant", "{W}", "Destroy target creature.", {}),
        ), start=1):
            cards.append({
                "oracle_id": f"b2e594d1-ea63-462e-ad72-d751159e{number:04d}",
                "name": name, "type_line": type_line, "mana_cost": cost, "oracle_text": text,
                "cmc": int(bool(cost)), "layout": "normal", "colors": ["W"] if cost else [],
                "color_identity": ["W"], "legalities": {"commander": "legal"}, **fields,
            })
        fixture = root / "loss-free-end-step.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        db = root / "loss-free-end-step.sqlite3"
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.deck = DeckDefinition("Cliff Aviary", [
            DeckEntry("Cliff Aviary", 1, "commander"), DeckEntry("Windward Moor", 30),
        ], ["Cliff Aviary"])
        default = load_default_capability_registry()
        raw = read_capability_registry_document(capabilities.DEFAULT_CAPABILITY_REGISTRY)
        if default.capability(counter_capability) is not None:
            cls.registry = default
            without = [row for row in raw["capabilities"] if row["id"] != counter_capability]
            cls.withheld = CapabilityRegistry({**raw, "capabilities": without})
            cls.withheld.mark_evidence_verified(default.evidence_fingerprint)
        else:
            cls.withheld = default
            donor = next(row for row in raw["capabilities"] if row["id"] == "counter.producer.optional_controlled_combat_source_quest")
            cls.registry = CapabilityRegistry({
                **raw, "capabilities": [*raw["capabilities"], {
                    **donor, "id": counter_capability, "supported_profiles": [PROFILE],
                }],
            })
            cls.registry.mark_evidence_verified("0" * 64)

    def arrange(self, seed, *, actor="B", supported=True):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        game.state.current_turn = replace(game.state.current_turn, player=actor)
        source = self.add(game.engine, self.source_name)
        if supported:
            self.assert_closed(game, source)
        loss, relief, removal = (self.add(game.engine, name, seat="B", zone="hand") for name in (
            "Windburn Notice", "Moorland Relief", "Close the Aviary",
        ))
        for index in range(3):
            self.add(game.engine, "Windward Moor", seat="B", ref=f"moor-mana-{index}")
        return game, source, loss, relief, removal

    def start(self, game, *, actor="B"):
        OpposingEndStepAdvantageTests.end_step_setup(self, game, active=actor)

    def end_step(self, game):
        OpposingEndStepAdvantageTests.reach_end_step(self, game)

    def play(self, game, card, target):
        self.cast_for(game, "B", card, [target])
        self.resolve_top(game)

    def assert_counter_choice(self, game):
        pending = self.resolve(game)
        self.assertIsNotNone(pending, "a qualifying opponent end step offers the optional counter")
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))

    def test_authored_optional_source_counter_keeps_locked_actor_and_exact_replay(self):
        game, source, loss, _, _ = self.arrange(272501)
        self.start(game)
        self.play(game, loss, "C")
        self.end_step(game)
        item, = game.state.stack
        self.assertEqual(("B", "A", "A", source.logical_object_id), (
            item.context["player"], item.controller, item.context["intervening_condition_controller"],
            item.context["source_logical_object_id"],
        ))
        self.assert_counter_choice(game)
        game = self.replay(game, load=True)
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "choice": "put"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        decline = self.replay(game, load=True)
        self.assertTrue(decline.act("pilot:A", {"action_id": "choose", "choice": "decline"}).ok)
        self.assertEqual(0, decline.state.cards[source.object_id].counters.get("charge", 0))
        self.replay(decline)
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "choice": "put"}).ok)
        self.assertEqual(1, game.state.cards[source.object_id].counters.get("charge", 0))
        self.replay(game)

    def test_committed_turn_loss_and_unavailable_history_suppress_both_checks(self):
        from unittest.mock import patch
        from quorune import trigger_discovery
        from quorune.rules.opponent_end_step_zero_life_counter import CONDITION

        game, source, loss, relief, _ = self.arrange(272502)
        self.start(game)
        initial = game.state.players["A"].life
        self.play(game, loss, "A")
        self.play(game, relief, "A")
        self.assertEqual(initial, game.state.players["A"].life)
        self.end_step(game)
        self.assertEqual(0, self.trigger_count(game, source))

        game, source, loss, _, _ = self.arrange(272503)
        self.start(game)
        self.end_step(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.play(game, loss, "A")
        mutant = self.replay(game, load=True)
        actual = trigger_discovery.public_state_intervening_actual

        def ignore_committed_loss(host, descriptor, **kwargs):
            if descriptor.get("condition") == CONDITION.to_dict():
                return True
            return actual(host, descriptor, **kwargs)

        def assert_finished_without_offer(session):
            self.assertIsNone(self.resolve(session), "committed life loss stops the queued counter")

        with patch.object(trigger_discovery, "public_state_intervening_actual", side_effect=ignore_committed_loss):
            with self.assertRaisesRegex(AssertionError, "committed life loss stops"):
                assert_finished_without_offer(mutant)
        self.assertEqual("semantic.choice", mutant.state.pending_decision.kind)
        assert_finished_without_offer(game)
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        self.replay(game)

        for phase in ("trigger", "resolution"):
            with self.subTest(phase=phase):
                unavailable, source, *_ = self.arrange(272504 + (phase == "resolution"))
                self.start(unavailable)
                if phase == "resolution":
                    self.end_step(unavailable)
                    self.assertEqual(1, self.trigger_count(unavailable, source))
                unavailable.state.turn_history = None
                self.checkpoint(unavailable)
                if phase == "trigger":
                    self.end_step(unavailable)
                    self.assertEqual(0, self.trigger_count(unavailable, source))
                else:
                    assert_finished_without_offer(unavailable)

    def test_scoped_authority_withdrawal_and_stale_source_do_not_offer_or_commit(self):
        from quorune.rules.opponent_end_step_zero_life_counter import CAPABILITY as counter_capability

        own, source, *_ = self.arrange(272506, actor="A")
        self.start(own, actor="A")
        self.end_step(own)
        self.assertEqual(0, self.trigger_count(own, source))

        game, source, _, _, removal = self.arrange(272507)
        self.start(game)
        self.end_step(game)
        item, = game.state.stack
        program = game.engine.semantics.get(item.semantic_key)
        self.assertIn(counter_capability, program.capability_dependencies)
        wrapper, = program.effects
        for changed in (
            replace(program, effects=({**wrapper, "effect": {**wrapper["effect"], "amount": True}},)),
            replace(program, effects=({**wrapper, "effect": {**wrapper["effect"], "card": "$source"}},)),
        ):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)["strict"])
        self.play(game, removal, source.ref)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        self.replay(game)

        self.registry = self.withheld
        withheld, source, *_ = self.arrange(272508, supported=False)
        self.start(withheld)
        self.end_step(withheld)
        self.assertEqual(0, self.trigger_count(withheld, source))


class OpposingEndStepAdvantageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "opposing-end-step.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "opposing-end-step-advantage-cards.json",
            "state-qualified-zone-cards.json", "activated-self-transform-cards.json",
            "ability-source-counter-cards.json", "colorless-nonland-target-cards.json",
            "controller-turn-basic-land-threshold-power-cards.json",
        )], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Opposing end-step comparisons", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_compiles_independent_exact_conditions_and_current_result_bindings(self):
        pinned = self.db.lookup(CARD, fuzzy=False)
        record = replace(query_record(pinned.oracle_text), type_line=pinned.type_line, mana_cost="{3}{W}")
        proof = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", proof.status, proof.material_residuals)
        for node, metric in zip(proof.faces[0].nodes, ("creature_count", "land_count"), strict=True):
            self.assertEqual(node.text, record.oracle_text[node.span.start:node.span.end])
            self.assertEqual(opposing_end_step_advantage_condition(metric), node.event_condition)
            self.assertIn(CAPABILITY, node.capability_dependencies)
            self.assertIn("intervening_condition", node.runtime_coverage)
        for old, new in (("each opponent's end step", "each player's end step"),
                         ("that player controls more", "an opponent controls more"),
                         ("more lands than you", "at least as many lands as you"),
                         ("basic Plains", "Plains"), ("battlefield tapped", "battlefield")):
            with self.subTest(new=new):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                result = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", result.status)

        admitted, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        programs = [value for value in semantics.programs_for_oracle(pinned.oracle_id) if value.event == "step.begin"]
        self.assertEqual(2, len(programs))
        for program in programs:
            dependencies = [value for value in program.capability_dependencies if value != CAPABILITY]
            altered = replace(program, capability_dependencies=dependencies,
                              capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
            self.assertFalse(bind_semantic_program_runtime(altered, capability_registry=self.registry,
                                                           profile=PROFILE)["strict"])

    def end_step_setup(self, game, *, active="B", mana=None):
        self.prepare(game, mana=mana or {}, active=active)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.phase = "postcombat_main"
        game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        game.engine._grant_priority(active)
        game.engine.pump()
        self.checkpoint(game)

    def reach_end_step(self, game):
        for _ in range(8):
            if game.state.step == "end_step":
                return
            result = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Did not reach the end-step occurrence")

    def seed(self, seed, *, b_creatures=2, b_lands=2):
        game = self.session(seed)
        keeper = self.add(game.engine, CARD)
        self.assert_closed(game, keeper)
        creatures = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"b-creature-{i}")
                     for i in range(b_creatures)]
        self.add(game.engine, "Generic Bound Plains", ref="a-land")
        for i in range(b_lands):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"b-land-{i}")
        return game, keeper, creatures

    def order(self, game, *, first):
        pending = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, pending.actors))
        triggers = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        by_kind = {"creature" if "more creatures" in row["label"] else "land": row["id"] for row in triggers}
        other = "land" if first == "creature" else "creature"
        response = game.act("pilot:A", {"action_id": "order", "triggers": [by_kind[other], by_kind[first]]})
        self.assertTrue(response.ok, response.summary)

    def resolve_top_to_choice_or_finish(self, game):
        current = game.state.stack[-1].ref
        for _ in range(12):
            pending = game.state.pending_decision
            if pending is not None and pending.kind != "priority":
                return pending
            if not any(item.ref == current for item in game.state.stack):
                return None
            receipt = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(receipt.ok, receipt.summary)
        self.fail("Top end-step instruction failed to finish")

    def choice(self, game, choices):
        answer = game.act("pilot:A", {"action_id": "choose", **choices})
        self.assertTrue(answer.ok, answer.summary)

    def test_priority_response_removes_only_the_creature_result_then_searches_tapped_plains(self):
        game, keeper, creatures = self.seed(60345131, b_lands=4)
        murder = self.add(game.engine, "Murder", zone="hand")
        nonbasic_plains = self.add(game.engine, "Tundra", zone="library")
        self.assert_closed(game, murder)
        for i in range(2):
            self.add(game.engine, "Swamp", ref=f"a-swamp-{i}")
        self.end_step_setup(game)
        self.reach_end_step(game)
        game = self.replay(game, load=True)
        self.order(game, first="creature")
        self.assertEqual(["A", "A"], [item.controller for item in game.state.stack])
        self.cast_for(game, "A", murder, [creatures[0].ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve_top_to_choice_or_finish(game))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        pending = self.resolve_top_to_choice_or_finish(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.choice(game, {"choice": "apply"})
        game = self.replay(game, load=True)
        self.assertEqual(("semantic.search", ["A"]),
                         (game.state.pending_decision.kind, game.state.pending_decision.actors))
        before = authoritative_state_hash(game.state)
        selected = game.state.cards[game.state.players["A"].zones["library"][-2]]
        args = {"search_cards": [selected.ref]}
        decision = game.packet("pilot:A", full=True)["decision"]
        refs = {row["id"] for row in decision["ctx"]["search_cards"]}
        self.assertIn(selected.ref, refs)
        self.assertNotIn(nonbasic_plains.ref, refs)
        wrong_land = game.act("pilot:A", {"action_id": "choose", "search_cards": [nonbasic_plains.ref]})
        self.assertFalse(wrong_land.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(selected.ref, json.dumps(game.packet("pilot:B", full=True)))
        rejected = game.act("pilot:B", {"action_id": "choose", **args})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        before_shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
        self.choice(game, args)
        entered = game.state.cards[selected.object_id]
        self.assertEqual(("battlefield", "A", True), (entered.zone, entered.controller, entered.tapped))
        self.assertEqual(before_shuffles + 1, game.state.players["A"].stats.get("shuffle_count"))
        self.assertEqual("A", game.state.cards[keeper.object_id].controller)
        self.replay(game, load=True)

    def assert_soldier(self, game, token):
        self.assertEqual("A", token.controller)
        data = game.engine._effective_card_data(token)
        types, subtypes, _ = game.engine._type_parts(data["type_line"])
        self.assertEqual(({"creature"}, {"soldier"}, ["W"]), (set(types), set(subtypes), data["colors"]))
        self.assertEqual(("1", "1"), (str(data["power"]), str(data["toughness"])))

    def test_original_trigger_controller_keeps_the_soldier_after_source_control_changes(self):
        game, keeper, _ = self.seed(60345132, b_lands=1)
        treason = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        timing = self.add(game.engine, "Vedalken Orrery", seat="B")
        self.assert_closed(game, treason)
        self.assert_closed(game, timing)
        for i in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"b-mountain-{i}")
            self.add(game.engine, "Generic Bound Plains", ref=f"additional-a-plains-{i}")
        self.end_step_setup(game)
        self.reach_end_step(game)
        self.assertEqual(1, len(game.state.stack))
        self.cast_for(game, "B", treason, [keeper.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[keeper.object_id].controller)
        self.assertIsNone(self.resolve(game))
        soldier, = [card for card in game.state.cards.values() if card.is_token]
        self.assert_soldier(game, soldier)
        self.replay(game, load=True)

    def test_different_opponent_and_ties_do_not_trigger_and_own_end_step_is_excluded(self):
        for active in ("A", "B"):
            with self.subTest(active=active):
                game, _, _ = self.seed(60345134 + (active == "A"), b_creatures=1, b_lands=1)
                for i in range(3):
                    self.add(game.engine, "Grizzly Bears", seat="C", ref=f"c-creature-{i}")
                    self.add(game.engine, "Generic Bound Plains", seat="C", ref=f"c-land-{i}")
                self.end_step_setup(game, active=active)
                self.reach_end_step(game)
                self.assertFalse(game.state.stack)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.replay(game, load=True)

    def test_land_recheck_fails_when_a_response_ties_land_counts_but_token_is_independent(self):
        game, _, _ = self.seed(60345136)
        self.add(game.engine, "Generic Bound Plains", ref="second-a-land")
        land = self.add(game.engine, "Great Furnace", seat="B")
        disenchant = self.add(game.engine, "Disenchant", zone="hand")
        self.assert_closed(game, disenchant)
        self.end_step_setup(game)
        self.reach_end_step(game)
        self.order(game, first="land")
        self.cast_for(game, "A", disenchant, [land.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        self.assertIsNone(self.resolve_top_to_choice_or_finish(game))
        self.assertEqual(before, game.state.players["A"].stats.get("shuffle_count", 0))
        self.assertIsNone(self.resolve(game))
        token, = [card for card in game.state.cards.values() if card.is_token]
        self.assert_soldier(game, token)
        self.replay(game, load=True)

    def test_declining_skips_search_and_failing_to_find_still_shuffles(self):
        for search in (False, True):
            with self.subTest(search=search):
                game, _, _ = self.seed(60345138 + search, b_creatures=1)
                self.end_step_setup(game)
                self.reach_end_step(game)
                self.assertEqual(1, len(game.state.stack))
                pending = self.resolve_top_to_choice_or_finish(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                before = game.state.players["A"].stats.get("shuffle_count", 0)
                before_lands = tuple(game.state.players["A"].zones["battlefield"])
                self.choice(game, {"choice": "apply" if search else "decline"})
                if search:
                    game = self.replay(game, load=True)
                    pending = game.state.pending_decision
                    self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
                    self.choice(game, {"search_cards": []})
                self.assertEqual(before + int(search), game.state.players["A"].stats.get("shuffle_count", 0))
                self.assertEqual(before_lands, tuple(game.state.players["A"].zones["battlefield"]))
                self.replay(game, load=True)


class ControllerEndStepHandRefillTests(InheritedNativeFixture, unittest.TestCase):
    observer_name = "Duskglass Curator"
    refill_text = "At the beginning of your end step, if you have fewer than six cards in hand, draw cards equal to the difference."
    end_step_setup = OpposingEndStepAdvantageTests.end_step_setup
    reach_end_step = OpposingEndStepAdvantageTests.reach_end_step

    @classmethod
    def setUpClass(cls):
        from quorune.rules import capabilities as capability_owner
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.controller_end_step_hand_refill import CAPABILITY

        cls.temporary = TemporaryDirectory()
        work = Path(cls.temporary.name)
        cards = [
            ("Duskglass Keeper", "Legendary Creature — Bird", "{U}", "", {"power": "1", "toughness": "4"}),
            ("Duskglass Island", "Basic Land — Island", "", "", {"produced_mana": ["U"]}),
            ("Duskglass Mountain", "Basic Land — Mountain", "", "", {"produced_mana": ["R"]}),
            (cls.observer_name, "Creature — Bird", "{2}", cls.refill_text, {"power": "2", "toughness": "2"}),
            ("A Fresh Clue", "Instant", "{U}", "Target player draws a card.", {}),
            ("Borrow the Scout", "Instant", "{R}",
             "Gain control of target creature until end of turn. Untap that creature. It gains haste until end of turn.", {}),
            ("Quiet Portfolio", "Artifact", "{2}", "", {}),
            ("Unseen Correspondence", "Artifact", "{2}", "", {}),
            ("Harbor Pebble", "Artifact", "{1}", "", {}),
        ]
        fixture = work / "duskglass-refill.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            {
                "oracle_id": f"b7135876-d3d8-40d5-b9c8-47b5a18d{index:04d}",
                "name": name, "type_line": kind, "mana_cost": cost, "oracle_text": text,
                "cmc": 2 if cost == "{2}" else int(bool(cost)), "layout": "normal",
                "colors": [cost[1]] if cost in {"{U}", "{R}"} else [],
                "color_identity": ["R"] if "Mountain" in kind or cost == "{R}" else ["U"],
                "legalities": {"commander": "legal"}, **fields,
            }
            for index, (name, kind, cost, text, fields) in enumerate(cards, start=1)
        ]}), encoding="utf-8")
        db = work / "duskglass-refill.sqlite3"
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.default_registry = load_default_capability_registry()
        raw = read_capability_registry_document(capability_owner.DEFAULT_CAPABILITY_REGISTRY)
        if any(row["id"] == CAPABILITY for row in raw["capabilities"]):
            cls.registry = cls.default_registry
            without = [row for row in raw["capabilities"] if row["id"] != CAPABILITY]
            cls.withheld = CapabilityRegistry({**raw, "capabilities": without})
            cls.withheld.mark_evidence_verified(cls.default_registry.evidence_fingerprint)
        else:
            donor = next(row for row in raw["capabilities"] if row["id"] == "trigger.cast.controller_hand_refill")
            cls.registry = CapabilityRegistry({
                **raw, "capabilities": [*raw["capabilities"], {
                    **donor, "id": CAPABILITY, "supported_profiles": [PROFILE],
                }],
            })
            cls.registry.mark_evidence_verified("0" * 64)
            cls.withheld = cls.default_registry
        cls.deck = DeckDefinition("Duskglass port", [
            DeckEntry("Duskglass Keeper", 1, "commander"), DeckEntry("Duskglass Island", 30),
        ], ["Duskglass Keeper"])

    def original(self, seed, hand_count, *, enabled=True):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        for object_id in tuple(game.state.players["A"].zones["hand"])[hand_count:]:
            game.engine.move_card(object_id, "library", log=False)
        self.assertEqual(hand_count, self.hand_count(game))
        observer = self.add(game.engine, self.observer_name)
        if enabled:
            self.assert_closed(game, observer)
        return game, observer

    @staticmethod
    def hand_count(game):
        return len(game.state.players["A"].zones["hand"])

    def response(self, game):
        reply = self.add(game.engine, "A Fresh Clue", seat="B", zone="hand")
        self.add(game.engine, "Duskglass Island", seat="B", ref="duskglass-b-mana")
        self.assert_closed(game, reply)
        return reply

    def test_live_hand_at_own_end_step_drives_one_private_draw_and_replays(self):
        from unittest.mock import patch
        from quorune.rules import controller_end_step_hand_refill as refill

        game, observer = self.original(29176001, 3)
        private = self.add(game.engine, "Quiet Portfolio", zone="library", ref="duskglass-private-refill")
        hidden = self.add(game.engine, "Unseen Correspondence", seat="D", zone="hand", ref="duskglass-foreign-held")
        cover = self.add(game.engine, "Harbor Pebble", zone="library", ref="duskglass-response-draw")
        for card in (private, cover):
            card.known_to = []
            card.revealed_to = []
        reply = self.response(game)
        steal = self.add(game.engine, "Borrow the Scout", seat="C", zone="hand")
        self.add(game.engine, "Duskglass Mountain", seat="C", ref="duskglass-c-mana")
        self.assert_closed(game, steal)
        self.end_step_setup(game, active="A")
        self.reach_end_step(game)
        item, = game.state.stack
        self.assertEqual(("step.begin", "ending", "end_step", "A", "A"), (
            item.context["event"], item.context["phase"], item.context["step"], item.context["player"],
            item.context["intervening_condition_controller"],
        ))
        self.assertEqual(("A", observer.object_id, observer.logical_object_id),
                         (item.controller, item.source_object_id, item.context["source_logical_object_id"]))
        self.assertFalse(item.targets)
        self.cast_for(game, "B", reply, ["A"])
        self.resolve_top(game)
        self.assertEqual(4, self.hand_count(game))
        self.assertIn(cover.object_id, game.state.players["A"].zones["hand"])
        self.cast_for(game, "C", steal, [observer.ref])
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[observer.object_id].controller)
        self.assertEqual("A", game.state.stack[-1].controller)

        mutant = self.replay(game, load=True)
        bind = refill.bind_refill

        def stale_deficit(host, item, raw):
            result = bind(host, item, raw)
            return {**result, "count": 3}

        def assert_filled(game):
            self.assertEqual(6, self.hand_count(game), "refill must use the current deficit")

        with patch.object(refill, "bind_refill", side_effect=stale_deficit):
            self.assertIsNone(self.resolve(mutant))
        self.assertEqual(7, self.hand_count(mutant))
        with self.assertRaisesRegex(AssertionError, "current deficit"):
            assert_filled(mutant)

        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        assert_filled(game)
        draws = [event for event in game.state.events[start:] if event.code == "card.draw.private"]
        self.assertEqual(["A", "A"], [event.actor for event in draws])
        self.assertIn(private.object_id, game.state.players["A"].zones["hand"])
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            visible = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn(private.ref, visible)
            self.assertNotIn(private.printed_name, visible)
        visible = json.dumps(game.packet("pilot:A", full=True))
        self.assertIn(private.printed_name, visible)
        self.assertNotIn(hidden.ref, visible)
        self.replay(game, load=True)

    def test_both_intervening_checks_and_original_controller_are_exact(self):
        for active, starting in (("A", 6), ("B", 3)):
            with self.subTest(active=active, starting=starting):
                game, observer = self.original(29176002 + starting, starting)
                game.state.current_turn = replace(game.state.current_turn, player=active)
                self.end_step_setup(game, active=active)
                self.reach_end_step(game)
                self.assertEqual(0, self.trigger_count(game, observer))
                self.assertEqual(starting, self.hand_count(game))

        game, observer = self.original(29176007, 5)
        reply = self.response(game)
        self.end_step_setup(game, active="A")
        self.reach_end_step(game)
        self.assertEqual(1, self.trigger_count(game, observer))
        self.cast_for(game, "B", reply, ["A"])
        self.resolve_top(game)
        self.assertEqual(6, self.hand_count(game))
        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, self.hand_count(game))
        self.assertFalse(any(event.code == "card.draw.private" for event in game.state.events[start:]))
        self.replay(game, load=True)

    def test_scoped_refill_rejects_missing_lock_copy_and_mismatched_threshold(self):
        from quorune.rules import controller_end_step_hand_refill as refill

        card = self.db.lookup(self.observer_name)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(refill.event_condition(6), node.event_condition)
        self.assertEqual((refill.effect(6),), node.effects)
        self.assertIn(refill.CAPABILITY, node.capability_dependencies)
        for text in (
            self.refill_text.replace("your end step", "your upkeep"),
            self.refill_text.replace("fewer than six", "fewer than 21"),
            self.refill_text.replace("fewer than six", "fewer than zero"),
            self.refill_text.replace("fewer than six", "at least six"),
            self.refill_text.replace("six cards", "one cards"),
            self.refill_text.replace("draw cards equal to the difference", "target player draws cards equal to the difference"),
        ):
            with self.subTest(text=text):
                changed = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                              capability_profile=PROFILE)
                self.assertNotEqual("exact", changed.status)
        singular = replace(card, oracle_text=self.refill_text.replace("six cards", "one card"))
        self.assertEqual("exact", compile_oracle_card(singular, capability_registry=self.registry,
                                                       capability_profile=PROFILE).status)
        withheld = compile_oracle_card(card, capability_registry=self.withheld, capability_profile=PROFILE)
        self.assertNotEqual("exact", withheld.status)
        self.assertIn(refill.CAPABILITY, str(withheld.material_residuals))
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                                                          capability_profile="traditional").status)
        game, observer = self.original(29176008, 3)
        self.end_step_setup(game, active="A")
        self.reach_end_step(game)
        item, = game.state.stack
        program = game.engine.semantics.get(item.semantic_key)
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])
        numeric_truth = refill.event_condition(6)
        numeric_truth["all"][1]["value"] = 1
        numeric_amount = refill.event_condition(6)
        numeric_amount["all"][1]["condition"]["amount"] = 5.0
        for malformed in (
            replace(program, event_condition=numeric_truth),
            replace(program, event_condition=numeric_amount),
            replace(program, destination="exile"),
            replace(program, requires_arbiter=True),
            replace(program, provenance={**program.provenance, "template_id": "wrong"}),
            replace(program, effects=[refill.effect(7)]),
            replace(program, event_condition=refill.event_condition(7)),
            replace(program, effects=[{**refill.effect(6), refill.FIELD: {"schema_version": True, "limit": 6}}]),
        ):
            with self.subTest(malformed=malformed):
                self.assertFalse(bind_semantic_program_runtime(malformed, capability_registry=self.registry,
                                                               profile=PROFILE)["strict"])
        context = {**item.context, "currently_resolving": True}
        resolving = replace(item, context=context)
        self.assertEqual({"op": "draw", "player": "A", "count": 3, "private": True},
                         refill.bind_refill(game.engine, resolving, refill.effect(6)))
        invalid = [
            replace(resolving, kind="triggered_ability_copy"),
            replace(resolving, source_object_id="foreign"),
            replace(resolving, context={**context, "intervening_condition": numeric_truth}),
        ]
        for field in ("player", "intervening_condition_controller", "source_logical_object_id", "step"):
            invalid.append(replace(resolving, context={key: value for key, value in context.items() if key != field}))
        before = authoritative_state_hash(game.state)
        for malformed in invalid:
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                refill.bind_refill(game.engine, malformed, refill.effect(6))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(observer.object_id, item.source_object_id)

        self.registry = self.withheld
        game, observer = self.original(29176009, 3, enabled=False)
        self.end_step_setup(game, active="A")
        self.reach_end_step(game)
        self.assertEqual(0, self.trigger_count(game, observer))
        self.assertEqual(3, self.hand_count(game))
