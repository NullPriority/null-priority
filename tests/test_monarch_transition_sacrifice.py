"""Actual monarch tenure changes feed an ordinary triggered sacrifice."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from native_database_fixture import finish_bound_native_database
from quorune.rules import monarch_conditions as monarch
from scripts.build_test_database import build_fixture_database, export_fixture
from scripts.compact_ci_dependencies import read_card_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
from unittest.mock import patch
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.monarch_transition import MONARCH_BECAME_CAPABILITY, monarch_became_runtime_dependencies
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


PROFILE = "commander_review"


class MonarchTransitionSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    HERB = "Heart-Shaped Herb"
    HERB_ID = "20418984-bc6d-42e5-ada6-30b5281925c0"

    @classmethod
    def setUpClass(cls):
        import json
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from native_database_fixture import finish_native_database
        from scripts.build_test_database import build_fixture_database, export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        selected = folder / "selected.json"
        data = {"schema_version": 1, "cards": [], "rulings": []}
        for name, source in ((cls.HERB, "pinned-ci-backfill-part-01-cards.json"),
                             ("Shock", "static-damage-ability-presence-cards.json"),
                             ("Rest in Peace", "any-number-sacrifice-resolution-cards.json")):
            origin = read_card_fixture(fixtures / source)
            card, = (c for c in origin["cards"] if c["name"] == name)
            rulings = [r for r in origin["rulings"] if r["oracle_id"] == card["oracle_id"]]
            if name == cls.HERB and (pinned := os.environ.get("QUORUNE_PINNED_CARD_DB")):
                exported = folder / "pinned.json"
                export_fixture(Path(pinned), exported, [], [name])
                snapshot = read_card_fixture(exported)
                if snapshot["cards"] != [card] or snapshot["rulings"] != rulings:
                    raise ValueError("The selected artifact or rulings differ between catalogs")
                card, = snapshot["cards"]
                rulings = snapshot["rulings"]
            data["cards"].append(card)
            data["rulings"].extend(rulings)
        selected.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "monarch-transition-sacrifice.sqlite3"
        build_fixture_database([fixtures / "monarch-transition-sacrifice-cards.json", selected], path)
        finish_native_database(cls, path, deck_name="Monarch transition")

    def _offer_return(self, *, stolen=False, token=False, exile=False, empty=False, before_resolution=False):
        game = self.session(76281410 + int(token) + 2 * int(exile))
        herb = self.add(game.engine, self.HERB)
        wrong = self.add(game.engine, "Darksteel Myr", seat="C")
        self.add(game.engine, "Swamp", seat="D", zone="hand", ref="private-forest-reserve")
        body = None if empty else self.add(game.engine, "Grizzly Bears")
        if stolen:
            body.owner = "B"
        if token:
            body.is_token = True
            body.object_kind = "token"
        if exile:
            self.add(game.engine, "Rest in Peace", seat="B")
        game.state.monarch = "C"
        self.start(game, herb, mana={"C": 2})
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (a["id"] for a in offered if a["id"].startswith("activate:" + herb.ref + ":"))
        command = {"action_id": action, "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
            {"action_id": action, "pay": "manual", "payment": {"C": 1}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("exile" if exile else "graveyard", game.state.cards[herb.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual("C", game.state.monarch)
        if before_resolution:
            return game, body
        decision = self.resolve(game)
        if empty:
            self.assertIsNone(decision)
            return game, None
        self.assertEqual(["A"], decision.actors)
        visible = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertIn(body.ref, str(visible))
        self.assertNotIn("private-forest-reserve", str(visible))
        self.assertNotIn("_legal_objects", str(game.packet("pilot:B", full=True)))
        for principal, payload in (("pilot:C", {"cards": [body.ref]}), ("pilot:A", {"cards": [wrong.ref]}),
                ("pilot:A", {"cards": [body.ref, body.ref]}), ("pilot:A", {"cards": [], "pay": True}),
                ("pilot:A", {"cards": [body.ref], "pay": False})):
            assert_rejected_action_preserves_state_hash(self, game, principal, {"action_id": "choose", **payload})
        return self.replay(game, load=True), body

    def _finish_return(self, game, body):
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [body.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.monarch)
        self.assertEqual(1, sum(e.code == "monarch.change" for e in game.state.events))
        self.replay(game, load=True)

    def test_sacrifice_owner_return_public_payment_and_replay(self):
        game, body = self._offer_return(stolen=True)
        before = body.zone_change_counter
        self._finish_return(game, body)
        current = game.state.cards[body.object_id]
        self.assertEqual(("battlefield", "B", before + 2, 3),
            (current.zone, current.controller, current.zone_change_counter, current.counters.get("+1/+1")))

    def test_sacrifice_owner_return_token_designates_without_return(self):
        game, body = self._offer_return(token=True)
        self._finish_return(game, body)
        self.assertFalse(any(c.object_id == body.object_id and c.zone == "battlefield"
                             for c in game.state.cards.values()))

    def test_sacrifice_owner_return_replaced_public_exile(self):
        game, body = self._offer_return(exile=True)
        self._finish_return(game, body)
        current = game.state.cards[body.object_id]
        self.assertEqual(("battlefield", "A", 3), (current.zone, current.controller, current.counters.get("+1/+1")))

    def test_sacrifice_owner_return_decline_and_no_legal_creature(self):
        for empty in (False, True):
            game, body = self._offer_return(empty=empty)
            if not empty:
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": []})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(body.logical_object_id, game.state.cards[body.object_id].logical_object_id)
            self.assertEqual("C", game.state.monarch)
            self.replay(game, load=True)

    def test_sacrifice_owner_return_prevents_opponent_damage_only_while_present(self):
        game = self.session(76281422)
        herb = self.add(game.engine, self.HERB)
        shocks = [self.add(game.engine, "Shock", seat=seat, zone="hand", ref=f"self-damage-{index}")
                  for index, seat in enumerate(("A", "B", "B", "B"))]
        game.state.players["B"].mana_pool["R"] = 3
        self.start(game, herb, mana={"R": 1, "C": 2})
        for index, (seat, life) in enumerate((("A", 38), ("B", 37), ("B", 36), ("B", 34))):
            if index == 3:
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                activation, = (a["id"] for a in actions if a["id"].startswith("activate:" + herb.ref + ":"))
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": activation, "pay": "auto"})
                self.assertIsNone(self.resolve(game))
            self.priority(game, seat)
            scenario.accepted_action(self, game.act, "pilot:" + seat, {
                "action_id": "cast:" + shocks[index].ref, "targets": ["A"], "pay": "manual", "payment": {"R": 1}})
            self.assertIsNone(self.resolve(game))
            self.assertEqual(life, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_sacrifice_owner_return_current_choice_owner(self):
        from quorune.rules.sacrifice_return_monarch import CAPABILITY, OP
        from runtime_assertion_support import assert_current_choice_owner

        assert_current_choice_owner(
            self, self.HERB, "ability:ab2", OP,
            "choice.creature-sacrifice-owner-return-monarch.v1", (CAPABILITY,),
        )

    def test_sacrifice_owner_return_dispatch_and_restore(self):
        from quorune.rules.sacrifice_return_monarch import OP
        from runtime_assertion_support import assert_linked_choice_dispatch

        game, body = self._offer_return(stolen=True, before_resolution=True)
        restored = assert_linked_choice_dispatch(self, game, OP, {"cards": [body.ref]}, {"cards": []})
        self.assertIsNone(self.resolve(restored))
        current = restored.state.cards[body.object_id]
        self.assertEqual(("battlefield", "B", 3, "A"), (
            current.zone, current.controller, current.counters.get("+1/+1"), restored.state.monarch,
        ))
        self.replay(restored, load=True)

    def test_sacrifice_owner_return_binding_withdrawal_and_exact_grammar(self):
        from quorune.rules.sacrifice_return_monarch import DEPS, dependencies
        card = self.db.lookup(self.HERB, fuzzy=False)
        self.assertEqual(self.HERB_ID, card.oracle_id)
        self.assertEqual([], self.db.rulings(card))
        report, semantics = register_card(self.db, self.registry, self.HERB)
        self.assertTrue(report["strict_capability_ready"], report)
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "activate")
        self.assertEqual(DEPS, dependencies(program))
        for key in (*DEPS, "damage.prevention.static_fixed"):
            with self.subTest(key=key):
                self.assert_shared_capability_required(card.oracle_id, key)
        for key in DEPS:
            deps = tuple(k for k in program.capability_dependencies if k != key)
            absent = replace(program, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            self.assertFalse(bind_semantic_program_runtime(absent, capability_registry=self.registry,
                                                          profile=PROFILE)["strict"])
        for old, new in (("three", "four"), ("a creature", "another creature"), ("{2}", "{1}"),
                         ("its owner's", "your"), ("You may", "Each player may")):
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(altered, capability_registry=self.registry,
                                                           capability_profile=PROFILE).status)

    def test_sacrifice_owner_return_stale_public_object_and_entry_mutant(self):
        from quorune.delayed_object_model import SacrificedCardArrival
        from quorune.object_query import ObjectQueryResult
        from quorune.semantic_choices.context import SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.sacrifice_return_monarch import _eligible_arrivals
        from quorune.rules import sacrifice_return_monarch as owner
        row = ObjectQueryResult("c", "one", "Original", "B", None, "graveyard",
                                types=("creature",), logical_object_id="c@3")
        query = SnapshotSemanticChoiceQuery(seat_order=("A", "B"), active_order=("A", "B"), object_rows=(row,))
        stale = SacrificedCardArrival("c", "one", "c@1", "graveyard")
        self.assertEqual([], list(_eligible_arrivals(query, (stale,))))
        self.assertEqual(["one"], list(_eligible_arrivals(query, (replace(stale, logical_object_id="c@3"),))))
        original = owner.prepare_entry

        def omit_counter(*args):
            return {key: (replace(values[0], amount=2),) for key, values in original(*args).items()}

        with patch.object(owner, "prepare_entry", side_effect=omit_counter):
            self.assert_mutation_detected(type(self)("test_sacrifice_owner_return_public_payment_and_replay"))


    def test_sacrifice_owner_return_entry_fault_rolls_back_and_retries(self):
        from quorune.errors import GameRuleError
        from quorune.rules import sacrifice_return_monarch as owner

        game, body = self._offer_return()
        seen = []

        def fail_after_departure(*args):
            seen.append(game.state.cards[body.object_id].zone)
            raise GameRuleError("Injected after creature departure")

        with patch.object(owner, "prepare_entry", side_effect=fail_after_departure):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                {"action_id": "choose", "cards": [body.ref]})
        self.assertEqual(["graveyard"], seen)
        self.assertEqual("C", game.state.monarch)
        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        self._finish_return(self.replay(game, load=True), body)

    def start(self, game, *cards, mana=None):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana=mana)

    def sacrifice(self, game, seat, card):
        choice = self.resolve(game)
        self.assertEqual(("choice.apnap", [seat]), (choice.kind, choice.actors))
        context = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
        self.assertIn(card.ref, context["options"])
        command = {"action_id": "choose", "cards": [card.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)

    def test_actual_lich_entry_changes_monarch_then_chooses_the_ordinary_player_target(self):
        game = self.session(76281201)
        lich = self.add(game.engine, "Custodi Lich", zone="hand")
        bear = self.add(game.engine, "Darksteel Myr", seat="B")
        self.start(game, lich, mana={"B": 2, "C": 3})
        self.assertIsNone(game.state.monarch)
        self.cast(game, "A", lich)
        decision = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("A", game.state.monarch)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        game = self.replay(game, load=True)
        self.target(game, "A", ["B"])
        self.sacrifice(game, "B", bear)

    def test_actual_lich_entry_while_already_monarch_does_not_repeat_the_occurrence(self):
        game = self.session(76281202)
        sentinels = self.add(game.engine, "Palace Sentinels", zone="hand")
        lich = self.add(game.engine, "Custodi Lich", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        for index in (1, 2):
            self.add(game.engine, "Swamp", ref=f"lich-reserved-swamp-{index}")
        self.start(game, sentinels, lich, mana={"W": 1, "C": 6})
        self.cast(game, "A", sentinels)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.monarch)
        self.cast(game, "A", lich)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, sum(event.code == "monarch.change" for event in game.state.events))
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_actual_combat_and_departure_transfers_feed_the_same_non_former_player_target(self):
        for reason in ("combat", "departure"):
            with self.subTest(reason=reason):
                game = self.session(76281210 + len(reason))
                lich = self.add(game.engine, "Custodi Lich")
                bear = self.add(game.engine, "Grizzly Bears")
                chosen = self.add(game.engine, "Darksteel Myr", seat="C")
                bear.acquired_control_turn_count = -1
                game.state.monarch = "B"
                self.start(game, lich)
                if reason == "combat":
                    self.attack(game, [(bear, "B")])
                else:
                    self.priority(game, "B")
                    result = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertTrue(result.ok, result.summary)
                for _ in range(144):
                    decision = game.state.pending_decision
                    if decision is not None and decision.kind == "semantic.target":
                        break
                    self.assertIsNotNone(decision)
                    if decision.kind == "combat.blockers":
                        command = {"action_id": "block", "blocks": []}
                    else:
                        self.assertEqual("priority", decision.kind)
                        command = {"action_id": "pass"}
                    result = scenario.accepted_action(self, game.act, game.pending_principals()[0], command)
                else:
                    self.fail("The real title transfer did not produce its ordinary target")
                self.assertEqual("A", game.state.monarch)
                self.assertEqual(reason == "combat", game.state.players["B"].in_game)
                self.assertEqual(["A"], game.state.pending_decision.actors)
                self.target(game, "A", ["C"])
                self.sacrifice(game, "C", chosen)

    def test_complete_source_preserves_separate_entry_and_new_title_authority(self):
        card = self.db.lookup("Custodi Lich", fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Custodi Lich")
        self.assertTrue(report["strict_capability_ready"], report)
        self.assertEqual("capability_closed", report["trust_basis"])
        all_programs = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(2, len(all_programs))
        program, = (p for p in all_programs if MONARCH_BECAME_CAPABILITY in p.capability_dependencies)
        self.assertIn(MONARCH_BECAME_CAPABILITY, monarch_became_runtime_dependencies(program))
        deps = tuple(cap for cap in program.capability_dependencies if cap != MONARCH_BECAME_CAPABILITY)
        absent = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        binding = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{MONARCH_BECAME_CAPABILITY}",
                      binding["blockers"])
        for old, new in (("you become the monarch, target", "a player becomes the monarch, target"),
                         ("Target player", "Target opponent"),
                         ("of their choice.", "of their choice. Rewrite history.")):
            if old not in card.oracle_text:
                old, new = old.casefold(), new.casefold()
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile_oracle_card(
                    altered, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)
        with patch("quorune.compiler.tap_state_event_bindings.monarch_became_binding_spec", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=PROFILE,
            ).status)


class InterveningMonarchTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "M'Baku, Jabari Chieftain"
    ID = "9e4656ba-c375-4ef8-ba1d-5a7b0833242f"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        work = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        cards = work / "monarch-observers.json"
        original = read_card_fixture(fixtures / "pinned-ci-backfill-part-01-cards.json")
        expected = {key: [row for row in original[key] if row["oracle_id"] == cls.ID]
                    for key in ("cards", "rulings")}
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            export_fixture(Path(pinned), cards, [], [cls.NAME])
            actual = read_card_fixture(cards)
            if any(actual[key] != rows for key, rows in expected.items()):
                raise ValueError("Unexpected monarch observer record or ruling")
        else:
            payload = {**original, **expected}
            cards.write_text(json.dumps(payload), encoding="utf-8")
        support = write_fixture_card_subset(
            fixtures, work, "shared-card-records.json", {"Jace Beleren", "Island", "Vedalken Orrery"}, by_sorted_key=True,
        )
        path = work / "intervening-monarch.sqlite3"
        build_fixture_database([cards, support, fixtures / "bound-effect-program-cards.json",
                                fixtures / "monarch-transition-sacrifice-cards.json"], path)
        finish_bound_native_database(cls, path, deck_name="Intervening monarch")

    def test_monarch_observer_original_and_independent_authority(self):
        card = self.db.lookup(self.NAME, fuzzy=False)
        self.assertEqual(self.ID, card.oracle_id)
        self.assertFalse(card.faces)
        self.assertFalse(list(self.db.rulings(card)))
        self.assertEqual(("{1}{G}{G}", "4", "3"), (card.mana_cost, card.power, card.toughness))
        for dependency in (monarch.END_CAPABILITY, monarch.ATTACK_CAPABILITY, "variant.monarch.designate",
                           "resolution.event_object.attack_characteristics"):
            with self.subTest(dependency=dependency):
                ir = self.assert_shared_capability_required(self.ID, dependency)
                end, attack = ir.faces[0].nodes
                self.assertEqual(("step.begin", "creature.attacks"), (end.event, attack.event))
                self.assertEqual(card.oracle_text.splitlines(),
                                 [card.oracle_text[n.span.start:n.span.end] for n in (end, attack)])
                self.assertEqual("opponent", end.target_schema["player_relation"])
                self.assertEqual("$target.0", end.effects[0]["player"])
                self.assertIsNone(attack.target_schema)
                self.assertEqual("$event.permanent_object", attack.effects[0]["card"])
        for before, after in (("no monarch", "no commander"), ("that player", "another player"),
                              ("gains trample", "gains reach"), ("target opponent", "each opponent")):
            with self.subTest(after=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", result.status)

    def test_monarch_observer_binder_rejects_forged_scope_and_results(self):
        game = self.session(725102)
        source = self.add(game.engine, self.NAME)
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        for capability in (monarch.END_CAPABILITY, monarch.ATTACK_CAPABILITY):
            original, = (program for program in programs if capability in program.capability_dependencies)
            self.assertTrue(bind_semantic_program_runtime(
                original, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
            if capability == monarch.END_CAPABILITY:
                wrong = {"player": "$controller"}
                target = {**original.target_schema, "player_relation": "any"}
            else:
                wrong = {"power": True}
                target = {"zones": ["player"], "categories": ["player"], "count": 1}
            for bad in (replace(original, event_condition=None),
                        replace(original, event="card.drawn"),
                        replace(original, target_schema=target),
                        replace(original, effects=[{**original.effects[0], **wrong}]),
                        *(replace(original, coverage=[c for c in original.coverage if c != item])
                          for item in monarch.COVERAGE)):
                bound = bind_semantic_program_runtime(bad, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(bound["strict"])
                self.assertTrue(any("Monarch trigger lost" in reason for reason in bound["blockers"]),
                                bound["blockers"])

    def _response(self, game):
        self.add(game.engine, "Vedalken Orrery", seat="D")
        return self.add(game.engine, "Palace Sentinels", seat="D", zone="hand", ref="unseen-sentinels")

    def _start(self, game, source, *, answer=False):
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        if answer:
            for i in range(4):
                land = self.add(game.engine, "Plains", seat="D", ref=f"white-{i}")
                land.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)

    def _change(self, game, answer):
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(answer.ref, json.dumps(game.packet(principal, full=True)))
        self.cast(game, "D", answer)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual("D", game.state.monarch)

    def test_unclaimed_end_step_uses_targeted_opponent_and_checks_again(self):
        for answer in (False, True):
            with self.subTest(answer=answer):
                game = self.session(725103 + answer)
                source = self.add(game.engine, self.NAME)
                response = self._response(game) if answer else None
                self._start(game, source, answer=answer)
                self.until(game, lambda s: s.state.pending_decision.kind == "semantic.target")
                self.assertEqual(("A", "end_step"), (game.state.active_player, game.state.step))
                self.assertIsNone(game.state.monarch)
                for invalid in ([], ["A"], ["B", "C"]):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "targets": invalid},
                    )
                game = self.replay(game, load=True)
                self.target(game, "A", ["B"])
                self.assertEqual(["B"], list(game.state.stack[-1].targets))
                if answer:
                    self._change(game, response)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("D" if answer else "B", game.state.monarch)
                self.assertEqual(1, sum(event.code == "monarch.change" for event in game.state.events))
                self.replay(game, load=True)

    def test_end_step_requires_own_turn_and_empty_designation(self):
        for owner, monarch_seat in (("A", "C"), ("C", None)):
            with self.subTest(owner=owner, monarch=monarch_seat):
                game = self.session(725105)
                source = self.add(game.engine, self.NAME, seat=owner)
                game.state.monarch = monarch_seat
                self._start(game, source)
                self.until(game, lambda s: s.state.step == "end_step")
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertEqual(monarch_seat, game.state.monarch)
                self.replay(game)

    def _stats(self, game, card, boosted):
        current = game.state.cards[card.object_id]
        stats = tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))
        self.assertEqual((3, 3) if boosted else (2, 2), stats, "attacker growth")
        self.assertEqual(boosted, "trample" in game.engine._combat_keywords(current))

    def _bears(self, game, count):
        bodies = [self.add(game.engine, "Grizzly Bears", ref=f"body-{i}") for i in range(count)]
        for creature in bodies:
            creature.acquired_control_turn_count = -1
        return bodies

    def test_opposing_monarch_only_direct_attackers_and_cleanup(self):
        for controller in ("A", "C"):
            with self.subTest(controller=controller):
                game = self.session(725107)
                source = self.add(game.engine, self.NAME, seat=controller)
                walker = self.add(game.engine, "Jace Beleren", seat="B")
                walker.counters["loyalty"] = 3
                creatures = self._bears(game, 5)
                game.state.monarch = "B"
                for oid in list(game.state.players["A"].zones["hand"])[4:]:
                    game.engine.move_card(oid, "graveyard", reason="setup")
                self._start(game, source)
                self.attack(game, list(zip(creatures[:4], ("B", "B", walker.ref, "D"), strict=True)))
                self.assertEqual(2, self.trigger_count(game, source))
                self.assertCountEqual([card.ref for card in creatures[:2]],
                                      [item.context["card"] for item in game.state.stack])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                for i, creature in enumerate(creatures):
                    self._stats(game, creature, i < 2)
                self.until(game, lambda s: s.state.active_player != "A")
                for creature in creatures:
                    self._stats(game, creature, False)
                self.replay(game)

    def test_attacking_observer_controller_or_nonmonarch_never_triggers(self):
        for monarch_seat in ("B", "D", None):
            with self.subTest(monarch=monarch_seat):
                game = self.session(725108)
                source = self.add(game.engine, self.NAME, seat="B")
                creature, = self._bears(game, 1)
                game.state.monarch = monarch_seat
                self._start(game, source)
                self.attack(game, [(creature, "B")])
                self.assertEqual(0, self.trigger_count(game, source))
                self._stats(game, creature, False)
                self.replay(game)

    def _changed_monarch(self):
        game = self.session(725109)
        source = self.add(game.engine, self.NAME, seat="C")
        creature, = self._bears(game, 1)
        response = self._response(game)
        game.state.monarch = "B"
        self._start(game, source, answer=True)
        self.attack(game, [(creature, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self._change(game, response)
        self.assertIsNone(self.resolve(game))
        self._stats(game, creature, False)
        self.replay(game, load=True)

    def test_monarch_change_in_response_stops_attack_growth(self):
        self._changed_monarch()
        with patch.object(monarch, "recheck", return_value=True):
            with self.assertRaisesRegex(AssertionError, "attacker growth"):
                self._changed_monarch()

    def test_bounced_attacker_does_not_transfer_its_grant_to_the_observer(self):
        game = self.session(725110)
        source = self.add(game.engine, self.NAME)
        creature, = self._bears(game, 1)
        response = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        game.state.monarch = "B"
        self.assert_closed(game, source)
        self.add(game.engine, "Island", seat="D")
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(creature, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast(game, "D", response, [creature.ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.replay(game, load=True)
