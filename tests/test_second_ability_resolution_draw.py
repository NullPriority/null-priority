import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.ability_resolution_ordinal import (
    ABILITY_RESOLVED_HISTORY, is_second_ability_draw, validate_second_ability_draw,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler import resolution_condition_templates
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_history_model import TurnHistoryEvent
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from tests.engine_card_fixture_support import bind_witness_methods


PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"
HOST = "Harvestrite Host"
VOYAGER = "South Pole Voyager"
TANNUK = "Tannuk, Memorial Ensign"
ORIGINALS = {HOST: "modify_stats_until_end_of_turn", VOYAGER: "life", TANNUK: "damage_each_opponent"}
HISTORY = "condition.history.fixed_public_query"
DRAW = "zone.draw.library_to_hand"
RESONATOR = "Strionic Resonator"
SCYTHECAT = "Scythecat Cub"
ENVOY = "Expedition Envoy"
HOP = "Hop to It"


@bind_witness_methods(OptionalResultFollowupFixture, "finish_turn")
class SecondAbilityResolutionDrawTests(InheritedNativeFixture, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "ability-label-composition-cards.json": {"Island", "Forest", "Unsummon"},
            "ability-source-counter-cards.json": {"Sol Ring"},
            "additional-continuous-carriers-cards.json": {"Walking Corpse"},
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "fixed-qualified-stack-copy-cards.json": {RESONATOR},
            "library-search-rules-cards.json": {"Evolving Wilds"},
            "second-ability-resolution-draw-cards.json": set(ORIGINALS) | {ENVOY, HOP, SCYTHECAT},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        subsets = []
        for filename, names in support.items():
            document = json.loads((FIXTURES / filename).read_bytes())
            document["cards"] = [row for row in document["cards"] if row["name"] in names]
            assert {row["name"] for row in document["cards"]} == names, (filename, names)
            ids = {row["oracle_id"] for row in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            piece = folder / filename
            piece.write_text(json.dumps(document), encoding="utf-8")
            subsets.append(piece)
        path = folder / "second-ability-resolution-draw.sqlite3"
        build_fixture_database(subsets, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Second ability resolution", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _original(self, name):
        card = self.db.lookup(name, fuzzy=False)
        result, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        program, = [value for value in semantics.programs_for_oracle(card.oracle_id)
                    if any(is_second_ability_draw(effect) for effect in value.effects)]
        return card, program

    def test_complete_second_resolution_originals_keep_their_owned_prefix_and_exact_draw(self):
        for name, first_operation in ORIGINALS.items():
            with self.subTest(name=name):
                card, program = self._original(name)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                first, wrapper = thaw_value(program.effects)
                self.assertEqual(first_operation, first["op"])
                self.assertIsNone(wrapper["resolution_ordinal"])
                self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},),
                                 validate_second_ability_draw(wrapper))
                self.assertLessEqual({HISTORY, DRAW, "resolution.effect.public_condition"},
                                     set(program.capability_dependencies))
                self.assertEqual(name == HOST, program.target_schema is not None)

    def test_resolution_ordinal_shapes_and_turn_history_reject_unsealed_values(self):
        _, program = self._original(HOST)
        prefix, wrapper = thaw_value(program.effects)
        for changes in ({"resolution_ordinal": 2}, {"schema_version": 20.0},
                        {"condition": {**wrapper["condition"], "ordinal": 3}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_second_ability_draw({**wrapper, **changes})
        attack = replace(program, event="creature.attacks")
        report = bind_semantic_program_runtime(attack, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(report["strict"], report)
        event = TurnHistoryEvent(ABILITY_RESOLVED_HISTORY, actor="A", object_incarnation="source@1",
                                 target="ability", target_kind="ability_program")
        self.assertEqual(event, TurnHistoryEvent.from_dict(event.to_dict()))
        with self.assertRaises(ValueError):
            replace(event, target_kind="player")

    def _events(self, game, source=None):
        history = game.state.turn_history
        self.assertEqual(game.state.turn_sequence, history.turn_sequence)
        identity = game.state.cards[source.object_id].logical_object_id if source else None
        return [event for event in history.events if event.kind == ABILITY_RESOLVED_HISTORY
                and (identity is None or event.object_incarnation == identity)]

    def _hand(self, game):
        return set(game.state.players["A"].zones["hand"])

    def _assert_private_draw(self, game, before, count):
        after = self._hand(game)
        self.assertLessEqual(before, after)
        new = after - before
        self.assertEqual(count, len(new))
        for oid in new:
            ref = game.state.cards[oid].ref
            self.assertIn(ref, json.dumps(game.packet("pilot:A", full=True)))
            for seat in "BCD":
                self.assertNotIn(ref, json.dumps(game.packet("pilot:" + seat, full=True)))

    def _order(self, game):
        while game.state.pending_decision is not None and game.state.pending_decision.kind == "trigger.order":
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            result = game.act(game.pending_principals()[0], {"action_id": "order", "triggers": refs})
            self.assertTrue(result.ok, result.summary)

    def _activate(self, game, source, targets=()):
        self.priority(game, "A")
        card = game.state.cards[source.object_id]
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [entry for entry in offers if entry["id"].startswith(f"activate:{card.ref}:")]
        result = game.act("pilot:A", {"action_id": offered["id"], "targets": list(targets), "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def test_scythecat_copy_shares_the_original_second_resolution_and_the_third_adds_one(self):
        from quorune.record import authoritative_state_hash

        game = self.session(77152270)
        source = self.add(game.engine, SCYTHECAT)
        resonator = self.add(game.engine, RESONATOR)
        recipient = self.add(game.engine, ENVOY)
        recipient.counters["+1/+1"] = 2
        first_land = self.add(game.engine, "Forest", zone="hand")
        wilds = self.add(game.engine, "Evolving Wilds")
        fetched = self.add(game.engine, "Forest", zone="library", ref="scythecat-third-land")
        for card in (source, resonator, recipient, wilds):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"C": 2})
        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + first_land.ref})
        self.target(game, "A", [recipient.ref])
        original, = game.state.stack
        self._activate(game, resonator, [original.ref])
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "targets": [recipient.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        copied = game.act("pilot:A", {"action_id": "choose", "targets": [recipient.ref]})
        self.assertTrue(copied.ok, copied.summary)
        self.assertEqual(2, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(3, game.state.cards[recipient.object_id].counters["+1/+1"])
        self.assertEqual(1, len(self._events(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, game.state.cards[recipient.object_id].counters["+1/+1"])
        self.assertEqual(2, len(self._events(game, source)))
        self._activate(game, wilds)
        self.assertEqual("search.fetch", self.resolve(game).kind)
        chosen = game.act("pilot:A", {"action_id": "choose", "search_card": fetched.ref})
        self.assertTrue(chosen.ok, chosen.summary)
        self.target(game, "A", [recipient.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(7, game.state.cards[recipient.object_id].counters["+1/+1"])
        self.assertEqual(3, len(self._events(game, source)))
        self.replay(game, load=True)

    def test_scythecat_locks_both_counter_outcomes_to_one_exact_landfall_target(self):
        from quorune.ability_resolution_ordinal import second_ability_counter_replacement
        from quorune.rules.ability_resolution_ordinal_shapes import SECOND_LANDFALL_COUNTER_CAPABILITY

        card = self.db.lookup(SCYTHECAT, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for face in ir.faces for node in face.nodes if node.event == "land.enter")
        self.assertEqual((second_ability_counter_replacement(),), tuple(trigger.effects))
        self.assertIn(SECOND_LANDFALL_COUNTER_CAPABILITY, trigger.capability_dependencies)
        for old, nearby in (("second time", "third time"), ("creature you control", "creature an opponent controls")):
            altered = replace(card, oracle_text=card.oracle_text.replace(old, nearby))
            self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        with patch("quorune.native_rules.native.native_second_landfall_counter_replacement_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def test_actual_voyager_copy_counts_for_its_original_source_separately_from_a_same_named_source(self):
        game = self.session(77151001)
        first = self.add(game.engine, VOYAGER)
        second = self.add(game.engine, VOYAGER, ref="separate-voyager")
        resonator = self.add(game.engine, RESONATOR)
        envoy = self.add(game.engine, ENVOY, zone="hand")
        for card in (first, second, resonator, envoy):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "W": 1})
        self.cast(game, "A", envoy)
        self.resolve_top(game)
        self._order(game)
        copied, = [item for item in game.state.stack if item.source_object_id == first.object_id]
        self.assertEqual(2, len(game.state.stack))
        self._activate(game, resonator, [copied.ref])
        self.resolve_top(game)
        self.assertEqual(3, len(game.state.stack))
        self.assertEqual([], self._events(game))
        before = self._hand(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(43, game.state.players["A"].life)
        self._assert_private_draw(game, before, 1)
        self.assertEqual(2, len(self._events(game, first)))
        self.assertEqual(1, len(self._events(game, second)))
        self.assertEqual({copied.semantic_key}, {event.target for event in self._events(game, first)})
        self.replay(game, load=True)

    def test_actual_harvestrite_excludes_its_illegal_target_and_draws_only_on_the_second_valid_resolution(self):
        game = self.session(77151010)
        host = self.add(game.engine, HOST, zone="hand")
        victim = self.add(game.engine, "Walking Corpse")
        rabbits = self.add(game.engine, HOP, zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for card in (host, victim, rabbits, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "W": 2})
        self.cast(game, "A", host)
        self.resolve_top(game)
        self.target(game, "A", [victim.ref])
        self.cast(game, "B", bounce, [victim.ref])
        self.resolve_top(game)
        before = self._hand(game)
        self.assertIsNone(self.resolve(game))
        self._assert_private_draw(game, before, 0)
        self.assertEqual([], self._events(game, host))
        starting_power = game.engine._numeric_stat(host.object_id, "power")
        self.cast(game, "A", rabbits)
        self.resolve_top(game)
        self._order(game)
        self.assertEqual(3, self.trigger_count(game, host))
        for _ in range(3):
            self.target(game, "A", [host.ref])
        before = self._hand(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._assert_private_draw(game, before, 1)
        self.assertEqual(3, len(self._events(game, host)))
        self.assertEqual(starting_power + 3, game.engine._numeric_stat(host.object_id, "power"))
        self.replay(game, load=True)

    def _fetch(self, game, source, desired):
        self._activate(game, source)
        self.assertEqual("search.fetch", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "search_card": desired.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def test_actual_tannuk_keeps_each_damage_prefix_and_resets_the_ordinal_on_another_turn(self):
        game = self.session(77151020)
        source = self.add(game.engine, TANNUK)
        first_land = self.add(game.engine, "Evolving Wilds", zone="hand")
        spare_land = self.add(game.engine, "Evolving Wilds", ref="wilds-for-next-turn")
        first_basic = self.add(game.engine, "Forest", zone="library", ref="tannuk-first-basic")
        second_basic = self.add(game.engine, "Forest", zone="library", ref="tannuk-next-turn-basic")
        for card in (source, first_land, spare_land):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + first_land.ref})
        before = self._hand(game)
        self.assertIsNone(self.resolve(game))
        self._assert_private_draw(game, before, 0)
        self.assertEqual(1, len(self._events(game, source)))
        self.assertEqual((39, 39, 39), tuple(game.state.players[s].life for s in "BCD"))
        self._fetch(game, first_land, first_basic)
        self._assert_private_draw(game, before, 1)
        self.assertEqual(2, len(self._events(game, source)))
        self.assertEqual((38, 38, 38), tuple(game.state.players[s].life for s in "BCD"))
        self.finish_turn(game)
        self.assertEqual("B", game.state.active_player)
        self.assertEqual([], self._events(game, source))
        self.priority(game, "A")
        before = self._hand(game)
        self._fetch(game, spare_land, second_basic)
        self._assert_private_draw(game, before, 0)
        self.assertEqual(1, len(self._events(game, source)))
        self.assertEqual((37, 37, 37), tuple(game.state.players[s].life for s in "BCD"))
        self.replay(game, load=True)

    def test_omitting_the_second_ability_draw_lowering_restores_the_three_originals(self):
        with patch.object(resolution_condition_templates, "_second_ability_draw_template", return_value=None):
            for name in ORIGINALS:
                result, _ = register_card(self.db, self.registry, name)
                self.assertFalse(result["strict_capability_ready"], result)
            control, _ = register_card(self.db, self.registry, "Sol Ring")
            self.assertTrue(control["strict_capability_ready"], control["blockers"])

    def test_genuine_history_and_draw_authority_withdrawals_deny_the_exact_originals(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for capability in (HISTORY, DRAW):
            with self.subTest(capability=capability):
                document = deepcopy(raw)
                next(row for row in document["capabilities"] if row["id"] == capability).update(
                    status="blocked", blockers=["Scoped ability ordinal or private draw authority withdrawal"])
                registry = build_verified_capability_registry(document, declaration_source=declarations, discovered_test_ids=known)
                closure = registry.closure((capability,), profile=PROFILE)
                self.assertIn("status:" + capability + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
                for name in ORIGINALS:
                    result, _ = register_card(self.db, registry, name)
                    self.assertFalse(result["strict_capability_ready"], result)
                control, _ = register_card(self.db, registry, "Sol Ring")
                self.assertTrue(control["strict_capability_ready"], control["blockers"])


@bind_witness_methods(SecondAbilityResolutionDrawTests, "_events", "_activate", "_fetch", "_hand",
                      "_assert_private_draw", "finish_turn")
class LandfallResolutionTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Jake Sisko, War Correspondent"

    def setUp(self):
        self.use_selected_catalog()

    def clues(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token
                and "Clue" in game.engine._effective_card_data(card)["type_line"]]

    def test_landfall_investigation_requires_its_exact_source_and_both_results(self):
        from quorune.rules import landfall_resolution_ordinal as landfall
        from capability_registry_support import registry_downgrading

        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("f0c1c97f-b8e1-49ec-b369-3d2694c33f29", card.oracle_id)
        options = dict(capability_registry=self.registry, capability_profile=PROFILE)
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[trigger.span.start:trigger.span.end])
        self.assertEqual("land.enter", trigger.event)
        self.assertEqual((landfall.life_investigate_instruction(),), tuple(trigger.effects))
        self.assertEqual(landfall.CONDITION, trigger.event_condition)
        admitted, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        for key in (HISTORY, "life.change.effect", "keyword_action.investigate.fixed"):
            with self.subTest(key=key):
                self.assertIn(key, program.capability_dependencies)
                registry = registry_downgrading(key, verified_fingerprint=self.registry.evidence_fingerprint)
                unavailable = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", unavailable.status)
                remaining = tuple(c for c in program.capability_dependencies if c != key)
                altered = replace(program, capability_dependencies=remaining,
                                  capability_closure=self.registry.closure(remaining, profile=PROFILE).to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    altered, capability_registry=self.registry, profile=PROFILE,
                )["strict"])
        for change in ({"event": "creature.enter"}, {"target_schema": {"count": 1}},
                       {"effects": ({"op": "choose_objects", landfall.FIELD: True},)},
                       {"effects": ({"op": "choose_objects", landfall.FIELD: 3},)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                landfall.program_dependencies(replace(program, **change))
        for old, new in (("second time", "third time"), ("a land you control", "a land an opponent controls"),
                         ("investigate.", "investigate twice.")):
            with self.subTest(new=new):
                other = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(other, **options).status)

    def test_copy_and_play_count_on_resolution_only_then_third_land_and_next_turn(self):
        from quorune.record import authoritative_state_hash

        game = self.session(77152401)
        source = self.add(game.engine, self.name, zone="hand")
        resonator = self.add(game.engine, RESONATOR)
        land = self.add(game.engine, "Evolving Wilds", zone="hand")
        spare = self.add(game.engine, "Evolving Wilds", ref="next-turn-fetch")
        first = self.add(game.engine, "Forest", zone="library", ref="first-search-land")
        later = [self.add(game.engine, "Forest", zone="library", ref=f"later-search-land-{i}")
                 for i in range(2)]
        foreign = self.add(game.engine, "Island", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, source, land, resonator, mana={"C": 5, "G": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        original, = game.state.stack
        self._activate(game, resonator, [original.ref])
        self.resolve_top(game)
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertEqual([], self._events(game))
        self.assertEqual(40, game.state.players["A"].life)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(41, game.state.players["A"].life)
        self.assertEqual(1, len(self._events(game, source)))
        self.assertFalse(self.clues(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(42, game.state.players["A"].life)
        self.assertEqual([original.semantic_key] * 2, [e.target for e in self._events(game, source)])
        clue, = self.clues(game)
        self.assertEqual(("A", "A"), (clue.owner, clue.controller))
        self._fetch(game, land, first)
        self.assertEqual(43, game.state.players["A"].life)
        self.assertEqual(3, len(self._events(game, source)))
        self.assertEqual([clue.object_id], [card.object_id for card in self.clues(game)])
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [r for r in actions if r["id"].startswith("activate:" + clue.ref + ":")]
        command = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:B", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        hand = self._hand(game)
        mana = sum(game.state.players["A"].mana_pool.values())
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(mana - 2, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(self.clues(game))
        self.assertEqual(hand, self._hand(game))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._assert_private_draw(game, hand, 1)
        self.finish_turn(game)
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "play-land:" + foreign.ref})
        self.assertFalse(self.trigger_count(game, source))
        self.assertFalse(self._events(game, source))
        # The Clue could have drawn one of the shuffled Forests.
        remaining = next(card for card in later if game.state.cards[card.object_id].zone == "library")
        self._fetch(game, spare, remaining)
        self.assertEqual(44, game.state.players["A"].life)
        self.assertEqual(1, len(self._events(game, source)))
        self.assertFalse(self.clues(game))
        self.assertEqual([40, 40, 40], [game.state.players[seat].life for seat in "BCD"])
        self.replay(game, load=True)

    def test_denied_landfall_does_not_count_and_departed_source_keeps_pending_resolution(self):
        from quorune.rules.landfall_resolution_ordinal import pending_landfall_ordinal

        game = self.session(77152402)
        source = self.add(game.engine, self.name)
        incarnation = source.logical_object_id
        land = self.add(game.engine, "Evolving Wilds", zone="hand")
        spare = self.add(game.engine, "Evolving Wilds", ref="last-fetch")
        first = self.add(game.engine, "Forest", zone="library", ref="first-land")
        second = self.add(game.engine, "Forest", zone="library", ref="second-land")
        deny = self.add(game.engine, "Stifle", zone="hand", seat="B")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"U": 2})
        self.checkpoint(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        pending, = game.state.stack
        program = game.engine.semantics.get(pending.semantic_key)
        self.assertTrue(pending_landfall_ordinal(pending, program))
        altered = deepcopy(pending)
        altered.context["event"] = "permanent.enter"
        self.assertFalse(pending_landfall_ordinal(altered, program))
        self.assertFalse(pending_landfall_ordinal(pending, replace(program, capability_dependencies=(), capability_closure=None)))
        self.cast_for(game, "B", deny, [pending.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], self._events(game))
        self.assertEqual(40, game.state.players["A"].life)
        self._fetch(game, land, first)
        self.assertEqual(41, game.state.players["A"].life)
        self.assertFalse(self.clues(game))
        self._activate(game, spare)
        self.assertEqual("search.fetch", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "search_card": second.ref})
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(1, len(self._events(game)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(42, game.state.players["A"].life)
        self.assertEqual([incarnation, incarnation], [e.object_incarnation for e in self._events(game)])
        self.assertEqual(1, len(self.clues(game)))
        self.replay(game, load=True)

    def test_type_change_is_not_entry_and_ordered_landfall_sources_keep_separate_counts(self):
        game = self.session(77152403)
        source = self.add(game.engine, self.name)
        sibling = self.add(game.engine, "Omnath, Locus of Creation")
        body = self.add(game.engine, "Grizzly Bears")
        song = self.add(game.engine, "Song of the Dryads", zone="hand")
        land = self.add(game.engine, "Forest", zone="hand")
        scenario.prepare_checkpoint(self, game, source, sibling, song, mana={"C": 2, "G": 1})
        self.cast_for(game, "A", song, [body.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("land", game.engine._effective_type_parts(game.state.cards[body.object_id])[0])
        self.assertEqual([], self._events(game))
        self.assertEqual(40, game.state.players["A"].life)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        triggers = [item for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual({source.object_id, sibling.object_id}, {item.source_object_id for item in triggers})
        by_source = {item.source_object_id: item.ref for item in triggers}
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "order", "order": [by_source[sibling.object_id], by_source[source.object_id]],
        })
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        self.assertFalse(self._events(game))
        self.resolve_top(game)
        self.assertEqual(41, game.state.players["A"].life)
        self.assertEqual(1, len(self._events(game)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(45, game.state.players["A"].life)
        self.assertEqual(1, len(self._events(game, source)))
        self.assertEqual(1, len(self._events(game, sibling)))
        self.assertFalse(self.clues(game))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
