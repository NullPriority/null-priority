from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.commander_cast_counts import controller_commander_cast_count
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.preflight import semantic_preflight
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.commander_return_choice import COMMANDER_RETURN_CAPABILITY, commander_return_effect
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
import test_reflexive_payments as witnesses
from native_database_fixture import native_database_teardown


PRINTED = "{T}, Sacrifice this land: Put your commander into your hand from the command zone."
PARTNERS = ("Beacon Partner Alpha", "Beacon Partner Beta")
PROFILE = "commander_review"


class CommanderSelectionTests(unittest.TestCase):
    def test_either_current_commander_and_stale_offers_across_effects(self):
        from types import SimpleNamespace
        from quorune.object_query import ObjectQueryResult
        from quorune.rules.commander_return_choice import commander_battlefield_entry_effect
        from quorune.rules.owned_commander_amount import owned_commander_amount_effect
        from quorune.semantic_choices.commander_return import prepare_commander_return, complete_commander_return
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.owned_commander_amount import (
            CANDIDATES_FIELD, prepare_owned_commander_amount, complete_owned_commander_amount,
        )

        pair = tuple(ObjectQueryResult(
            object_id=ref, ref=ref, logical_object_id="current-" + ref, printed_name="Same name",
            commander=True, owner="A", controller="A", zone="command", mana_value=value,
        ) for ref, value in (("a", 1), ("b", 4)))
        rows = list(pair)
        query = SimpleNamespace(active_seats=("A", "B"), rules_profile="commander_duel",
                                objects=lambda **kwargs: tuple(rows))
        context = SimpleNamespace(query=query, actor="A", stack_controller="A",
                                  stack_ref="stack", stack_label="current")
        for effect, prepare, complete in (
            (commander_return_effect, prepare_commander_return, complete_commander_return),
            (commander_battlefield_entry_effect, prepare_commander_return, complete_commander_return),
            (owned_commander_amount_effect, prepare_owned_commander_amount, complete_owned_commander_amount),
        ):
            with self.subTest(effect=effect.__name__):
                rows[:] = pair
                offered = prepare(effect("A"), context)
                self.assertEqual(("a", "b"), offered.request.choice.legal_refs)
                pending = SimpleNamespace(effect=offered.continuation_effect,
                                          semantic_frame=SimpleNamespace(controller="A"))
                for ref in ("a", "b"):
                    result = complete(pending, {"objects": [ref]}, query)
                    if effect is commander_return_effect:
                        self.assertEqual((ref,), result.intents[0].object_refs)
                    elif effect is owned_commander_amount_effect:
                        self.assertEqual(1 if ref == "a" else 4, result.prepend_effects[0]["count"])
                    else:
                        entry = result.prepend_effects[0]
                        self.assertEqual(ref, entry["card"])
                        self.assertEqual("current-" + ref, entry["selected_commander_battlefield_entry"]["logical_object_id"])
                for rejected in (["a", "b"], ["copy"], [1]):
                    with self.assertRaises(SemanticChoiceError):
                        complete(pending, {"objects": rejected}, query)
                rows[0] = replace(pair[0], logical_object_id="reentered")
                with self.assertRaises(SemanticChoiceError):
                    complete(pending, {"objects": ["b"]}, query)
                rows[0] = replace(pair[0], logical_object_id=pair[1].logical_object_id)
                with self.assertRaises(SemanticChoiceError):
                    prepare(effect("A"), context)
                if effect is owned_commander_amount_effect:
                    rows[0] = replace(pair[0], mana_value=2)
                    with self.assertRaises(SemanticChoiceError):
                        complete(pending, {"objects": ["b"]}, query)
                    rows[:] = pair
                    pending.effect = {**pending.effect, CANDIDATES_FIELD:
                                      (("a", "current-a", True), ("b", "current-b", 4))}
                    with self.assertRaises(SemanticChoiceError):
                        complete(pending, {"objects": ["b"]}, query)


class CommandZoneReturnCompilerTests(unittest.TestCase):
    def test_compiler_requires_the_complete_paid_nontargeted_commander_return(self):
        registry = load_default_capability_registry()
        card = replace(record(PRINTED), type_line="Land", mana_cost="", mana_value=0.0)
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        self.assertEqual((commander_return_effect(),), node.effects)
        self.assertIn(COMMANDER_RETURN_CAPABILITY, node.capability_dependencies)
        for changed in (
            PRINTED.replace("{T}, Sacrifice this land", "{T}"),
            PRINTED.replace("your commander", "target commander"),
            PRINTED.replace("your commander", "an opponent's commander"),
            PRINTED.replace("from the command zone", "from your graveyard"),
            PRINTED + " Draw a card.",
        ):
            with self.subTest(text=changed):
                ir = compile_oracle_card(replace(card, oracle_text=changed), capability_registry=registry)
                self.assertFalse(any(COMMANDER_RETURN_CAPABILITY in item.capability_dependencies
                                     for face in ir.faces for item in face.nodes))


class CommandZoneReturnGameplayTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    helper = witnesses.ReflexivePaymentRuntimeTests
    session = helper.session
    add = helper.add
    prepare = helper.prepare
    checkpoint = helper.checkpoint
    resolve = helper.resolve
    resolve_top = helper.resolve_top
    choose = helper.choose
    replay = helper.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "command-return.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "command-zone-commander-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Command Beacon partner witness", [
            *(DeckEntry(name, 1, "commander") for name in PARTNERS),
            DeckEntry("Generic Bound Plains", 30),
        ], list(PARTNERS))

    tearDownClass = native_database_teardown()

    def scene(self, seed):
        game = self.session(seed)
        land = self.add(game.engine, "Command Beacon")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        commanders = tuple(game.state.cards[key] for key in game.state.players["A"].zones["command"])
        self.assertEqual(2, len(commanders))
        self.assertTrue(all(card.is_commander and card.commander_designation_id for card in commanders))
        self.prepare(game, mana={"C": 2})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        return game, land, commanders, counter

    def actions(self, game, actor):
        return game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]

    def beacon_offer(self, game, land):
        return next(row for row in self.actions(game, "A") if row.get("source") == land.ref
                    and row.get("ability") == "ab2")

    def activate(self, game, land):
        action = self.beacon_offer(game, land)
        self.assertEqual((1, 1), (action["cost_summary"]["tap"], action["cost_summary"]["sac_self"]))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual([], game.state.stack[-1].targets)

    def cast(self, game, actor, card, targets=()):
        offer = next(row for row in self.actions(game, actor) if row.get("card") == card.ref)
        payload = {"action_id": offer["id"], "pay": "auto"}
        if targets:
            payload["targets"] = list(targets)
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, payload)

    def reach_priority(self, game, seat):
        for _ in range(8):
            self.assertEqual("priority", game.state.pending_decision.kind)
            principal, = game.pending_principals()
            if principal == "pilot:" + seat:
                return
            self.assertTrue(game.act(principal, {"action_id":"pass"}).ok)
        self.fail("Expected actor did not receive priority")

    def choose_for_hand(self, game):
        decision = game.state.pending_decision
        if decision is None or decision.kind != "replacement.order":
            return
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        decline, = (row["id"] for row in ctx["options"] if row["id"].startswith("decline:"))
        self.choose(game, replacement=decline)

    def test_countered_partner_alone_costs_two_more_in_either_order(self):
        for index in (0, 1):
            with self.subTest(first=index):
                game, _, pair, counter = self.scene(6130143)
                first, other = pair[index], pair[1 - index]
                self.assertNotEqual(first.oracle_id, other.oracle_id)
                game.state.players["A"].mana_pool["C"] = 5
                self.checkpoint(game)

                def check(remaining, first_count, other_count):
                    player = game.state.players["A"]
                    self.assertEqual(remaining, player.mana_pool.get("C", 0))
                    self.assertEqual(first_count, player.commander_casts.get(first.oracle_id, 0))
                    self.assertEqual(other_count, player.commander_casts.get(other.oracle_id, 0))

                check(5, 0, 0)
                self.cast(game, "A", first)
                check(4, 1, 0)
                target = game.state.stack[-1].ref
                self.reach_priority(game, "B")
                self.cast(game, "B", counter, [target])
                self.resolve_top(game)
                self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
                self.assertEqual("command", game.state.cards[first.object_id].zone)
                check(4, 1, 0)

                # The other partner's first cast must leave exactly enough to recast.
                for card, expected in ((other, (3, 1, 1)), (first, (0, 2, 1))):
                    self.reach_priority(game, "A")
                    live = game.state.cards[card.object_id]
                    self.assertEqual("command", live.zone)
                    self.cast(game, "A", live)
                    check(*expected)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_same_owner_partners_track_combat_damage_separately(self):
        from tests.test_commander_damage_identity import CommanderDamageIdentityTests as Damage

        game, _, pair, _ = self.scene(6130144)
        engine = game.engine
        first, second = pair
        self.assertEqual(("A", "A"), (first.owner, second.owner))
        self.assertNotEqual(first.commander_designation_id, second.commander_designation_id)
        for card in pair:
            Damage.put_on_battlefield(engine, card)
        Damage.deal_combat_damage(engine, first, "B", 10, suffix="first")
        Damage.deal_combat_damage(engine, second, "B", 11, suffix="second")
        player = game.state.players["B"]
        self.assertEqual({first.commander_designation_id: 10, second.commander_designation_id: 11},
                         player.commander_damage_received)
        engine._stabilize()
        self.assertTrue(player.in_game)
        Damage.deal_combat_damage(engine, first, "B", 11, suffix="first-again")
        engine._stabilize()
        self.assertFalse(player.in_game)
        self.assertTrue(all(game.state.players[seat].in_game for seat in "ACD"))

    def test_partner_choice_is_private_to_the_actor_and_moves_one_public_commander(self):
        game, land, commanders, counter = self.scene(6130141)
        self.activate(game, land)
        self.assertEqual(["command", "command"], [game.state.cards[card.object_id].zone for card in commanders])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        actor = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({card.ref for card in commanders}, {row["id"] for row in actor["objects"]})
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        for seat in ("A", "C", "D"):
            self.assertNotIn(counter.ref, str(game.packet("pilot:" + seat, full=True)))
        rival = game.state.cards[game.state.players["B"].zones["command"][0]].ref
        before = authoritative_state_hash(game.state)
        for seat, refs in (("B", [commanders[0].ref]), ("A", []),
                           ("A", [rival]), ("A", [card.ref for card in commanders])):
            result = scenario.rejected_action(self, game.act, "pilot:" + seat, {"action_id":"choose", "objects":refs})
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, objects=[commanders[1].ref])
        self.choose_for_hand(game)
        self.assertEqual(["command","hand"], [game.state.cards[card.object_id].zone for card in commanders])
        self.assertEqual(0, controller_commander_cast_count(game.state, "A"))
        self.replay(game)

    def test_resolving_return_excludes_a_commander_cast_while_the_ability_waits(self):
        game, land, commanders, _ = self.scene(6130142)
        self.activate(game, land)
        self.cast(game, "A", commanders[0])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[commanders[0].object_id].zone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.choose_for_hand(game)
        self.assertEqual(["battlefield","hand"], [game.state.cards[card.object_id].zone for card in commanders])
        self.assertEqual(1, controller_commander_cast_count(game.state, "A"))
        self.replay(game)

    def test_empty_current_command_zone_resolves_without_a_choice(self):
        game, land, commanders, _ = self.scene(6130148)
        self.activate(game, land)
        for card in commanders:
            self.cast(game, "A", card)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["battlefield", "battlefield"],
                         [game.state.cards[card.object_id].zone for card in commanders])
        self.assertEqual(2, controller_commander_cast_count(game.state, "A"))
        self.replay(game)

    def test_a_commander_returning_during_the_wait_is_offered_in_its_new_incarnation(self):
        game, land, commanders, counter = self.scene(6130143)
        original = commanders[0].logical_object_id
        self.activate(game, land)
        self.cast(game, "A", commanders[0])
        cast_ref = game.state.stack[-1].ref
        self.reach_priority(game, "B")
        self.cast(game, "B", counter, [cast_ref])
        self.resolve_top(game)
        self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id":"command"})
        self.assertNotEqual(original, game.state.cards[commanders[0].object_id].logical_object_id)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        actor = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({card.ref for card in commanders}, {row["id"] for row in actor["objects"]})
        game = self.replay(game, load=True)
        self.choose(game, objects=[commanders[0].ref])
        self.choose_for_hand(game)
        self.assertEqual("hand", game.state.cards[commanders[0].object_id].zone)
        self.assertEqual(1, controller_commander_cast_count(game.state, "A"))
        self.replay(game)

    def test_failed_actual_payment_restores_untapped_source_and_original_priority(self):
        game, land, _, _ = self.scene(6130144)
        offer = self.beacon_offer(game, land)
        before = authoritative_state_hash(game.state)
        original = game.engine.move_card

        def fault(object_id, destination, **kwargs):
            if object_id == land.object_id and destination == "graveyard":
                self.assertTrue(game.state.cards[land.object_id].tapped)
                raise GameRuleError("Injected activation payment failure")
            return original(object_id, destination, **kwargs)

        with patch.object(game.engine, "move_card", side_effect=fault):
            result = scenario.rejected_action(self, game.act, "pilot:A", {"action_id":offer["id"], "pay":"auto"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.cards[land.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.activate(game, land)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.replay(game, load=True)

    def test_native_admission_and_price_binding_reject_unpaid_or_retargeted_carriers(self):
        game, land, _, _ = self.scene(6130145)
        report = semantic_preflight(self.db, DeckDefinition("Command Beacon", [DeckEntry("Command Beacon")], []))
        row, = report["cards"]
        self.assertEqual("fully_playable", row["status"], row["unresolved"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        program, = [entry for entry in game.engine.semantics.programs_for_oracle(land.oracle_id)
                    if COMMANDER_RETURN_CAPABILITY in entry.capability_dependencies]
        changes = (
            {"cost_schema": {**program.cost_schema, "sacrifice_source": False}},
            {"effects": (commander_return_effect("$opponent"),)},
            {"target_schema": {"zones": ["command"], "count": 1}},
        )
        for change in changes:
            with self.subTest(change=change):
                bad = replace(program, **change)
                bound = bind_semantic_program_runtime(bad, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(bound["strict"])

    def test_native_choice_witness_kills_using_an_empty_candidate_set(self):
        def witness(seed):
            game, land, _, _ = self.scene(seed)
            self.activate(game, land)
            self.assertIsNotNone(self.resolve(game))

        witness(6130146)
        with patch("quorune.semantic_choices.commander_return._eligible_commanders", return_value=()):
            with self.assertRaisesRegex(AssertionError, "unexpectedly None"):
                witness(6130147)


STUDY = "Stinging Study"
STUDY_PARTNERS = ("Study Partner One", "Study Partner Two")
STUDY_TEXT = ("You draw X cards and you lose X life, where X is the mana value of "
              "a commander you own on the battlefield or in the command zone.")


class OwnedCommanderAmountGameplayTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    helper = CommandZoneReturnGameplayTests
    session = helper.session
    add = helper.add
    prepare = helper.prepare
    checkpoint = helper.checkpoint
    actions = helper.actions
    cast = helper.cast
    resolve = helper.resolve
    choose = helper.choose
    replay = helper.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "owned-commander-amount.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "command-zone-commander-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Owned commander amount witness", [
            *(DeckEntry(name, 1, "commander") for name in STUDY_PARTNERS),
            DeckEntry("Generic Bound Plains", 30),
        ], list(STUDY_PARTNERS))

    tearDownClass = native_database_teardown()

    def scene(self, seed, *, move_first=None, move_second=None):
        game = self.session(seed)
        spell = self.add(game.engine, STUDY, zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        partners = {game.state.cards[key].printed_name: game.state.cards[key]
                    for key in game.state.players["A"].zones["command"]}
        owned = tuple(partners[name] for name in STUDY_PARTNERS)
        if move_first is not None:
            controller = "B" if move_first == "battlefield" else None
            game.engine.move_card(owned[0].object_id, move_first, controller=controller, log=False)
        if move_second is not None:
            game.engine.move_card(owned[1].object_id, move_second, log=False)
        self.prepare(game, mana={"B": 1, "C": 4})
        for zone in (move_first, move_second):
            if zone in {"graveyard", "exile"}:
                self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "remain"})
        self.checkpoint(game)
        return game, spell, owned, counter

    def test_owned_commander_amount_compiles_only_the_closed_spell(self):
        from quorune.rules.owned_commander_amount import (
            OWNED_COMMANDER_AMOUNT_CAPABILITY, owned_commander_amount_effect,
        )
        card = self.db.lookup(STUDY)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((owned_commander_amount_effect(),), node.effects)
        self.assertIsNone(node.target_schema)
        self.assertIn(OWNED_COMMANDER_AMOUNT_CAPABILITY, node.capability_dependencies)
        for text in (
            STUDY_TEXT.replace("you own", "you control"),
            STUDY_TEXT.replace("on the battlefield", "in your graveyard"),
            STUDY_TEXT.replace("you lose X life", "target player loses X life"),
            STUDY_TEXT.replace("you lose X life", "you gain X life"),
        ):
            ir = compile_oracle_card(
                replace(card, oracle_text=text), capability_registry=self.registry, capability_profile=PROFILE,
            )
            self.assertFalse(any(OWNED_COMMANDER_AMOUNT_CAPABILITY in row.capability_dependencies
                                 for face in ir.faces for row in face.nodes), text)
        game, spell, _, _ = self.scene(6132030)
        program, = (entry for entry in game.engine.semantics.programs_for_oracle(spell.oracle_id)
                    if OWNED_COMMANDER_AMOUNT_CAPABILITY in entry.capability_dependencies)
        for changed in (
            replace(program, effects=(owned_commander_amount_effect("$opponent"),)),
            replace(program, effects=({**owned_commander_amount_effect(), "owned_commander_mana_value": True},)),
            replace(program, target_schema={"zones": ["battlefield"], "count": 1}),
            replace(program, effects=(owned_commander_amount_effect(), {"op": "draw", "count": 1})),
        ):
            binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(binding["strict"])

    def test_owned_commander_amount_partner_choice_private_draw_and_replay(self):
        game, spell, owned, counter = self.scene(6132031, move_first="battlefield")
        self.assertEqual("B", game.state.cards[owned[0].object_id].controller)
        self.assertEqual("A", game.state.cards[owned[0].object_id].owner)
        self.cast(game, "A", spell)
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({item.ref for item in owned}, {row["id"] for row in choices})
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        self.assertNotIn(counter.ref, str(game.packet("pilot:A", full=True)))
        rival = game.state.cards[game.state.players["B"].zones["command"][0]]
        before_hash = authoritative_state_hash(game.state)
        for seat, selection in (("B", [owned[0].ref]), ("A", [rival.ref]), ("A", [])):
            rejected = game.act("pilot:" + seat, {"action_id": "choose", "objects": selection})
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertEqual(before_hash, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        life = game.state.players["A"].life
        hand = set(game.state.players["A"].zones["hand"])
        self.choose(game, objects=[owned[0].ref])
        self.assertEqual(life - 3, game.state.players["A"].life)
        drawn = set(game.state.players["A"].zones["hand"]) - hand
        self.assertEqual(3, len(drawn))
        for object_id in drawn:
            ref = game.state.cards[object_id].ref
            for seat in "BCD":
                self.assertNotIn(ref, str(game.packet("pilot:" + seat, full=True)))
        self.replay(game)

    def test_owned_commander_amount_zero_and_single_current_candidates(self):
        for first_zone, second_zone, amount in (("exile", "graveyard", 0), ("exile", None, 5)):
            with self.subTest(amount=amount):
                game, spell, _, _ = self.scene(6132032 + amount, move_first=first_zone, move_second=second_zone)
                self.cast(game, "A", spell)
                before = game.state.players["A"].life
                hand = len(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual((before - amount, hand + amount),
                                 (game.state.players["A"].life, len(game.state.players["A"].zones["hand"])))
                self.replay(game)

    def test_owned_commander_amount_draw_only_mutation_is_detected(self):
        from quorune.semantic_choices.owned_commander_amount import _ordered_results
        with patch("quorune.semantic_choices.owned_commander_amount._ordered_results",
                   side_effect=lambda player, count: _ordered_results(player, count)[:1]):
            with self.assertRaisesRegex(AssertionError, '37 != 40'):
                self.test_owned_commander_amount_partner_choice_private_draw_and_replay()


class CommandZoneUpkeepTriggerTests(InheritedNativeFixture, unittest.TestCase):
    name = "Oloro, Ageless Ascetic"
    oid = "620ff5f2-7d3f-467f-943d-3b62c2135023"

    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        paths = [fixtures / "bound-effect-program-cards.json", fixtures / "command-zone-commander-return-cards.json"]
        for filename, names in {
            "public-state-trigger-cards.json": {"Stifle", "Plains", "Island", "Mountain", "Swamp", "Isamaru, Hound of Konda"},
            "additional-conditional-modifier-cards.json": {"Revitalize"},
            "opponent-life-gain-to-loss-cards.json": {"Skullcrack"},
            "mana-discard-payment-cards.json": {"Thrill of Possibility"},
            "public-life-gain-scopes-cards.json": {"Rhox Faithmender"},
            "additional-beginning-originals-cards.json": {"Sphinx of the Second Sun"},
            "damage-result-cards.json": {"Healer's Hawk"},
        }.items():
            doc = read_card_fixture(fixtures / filename)
            doc["cards"] = [row for row in doc["cards"] if row["name"] in names]
            assert {row["name"] for row in doc["cards"]} == names, filename
            ids = {row["oracle_id"] for row in doc["cards"]}
            doc["rulings"] = [r for r in doc.get("rulings", []) if r["oracle_id"] in ids]
            part = folder / filename
            part.write_text(json.dumps(doc), encoding="utf-8")
            paths.append(part)
        database = folder / "command-upkeep.sqlite3"
        build_fixture_database(paths, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = cls._deck("Isamaru, Hound of Konda")

    @staticmethod
    def _deck(name):
        return DeckDefinition("Command upkeep", [
            DeckEntry(name, 1, "commander"), DeckEntry("Plains", 30),
        ], [name])

    def _start(self, seed, *, observers="A", before_first=False):
        from common import keep_all
        from quorune.model import GameConfig
        from quorune.session import CommanderSession

        decks = {s: self._deck(self.name if s in observers else "Isamaru, Hound of Konda") for s in "ABCD"}
        game = CommanderSession.create(self.db, decks, first_player="A", seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False))
        if before_first:
            self.assertEqual("mulligan.declare", game.state.pending_decision.kind)
            game = self.replay(game, load=True)
        keep_all(game)
        self.until(game, lambda s: s.state.step == "upkeep" and s.state.pending_decision.kind == "priority")
        source, = [game.state.cards[oid] for oid in game.state.players["A"].zones["command"]]
        self.assertTrue(source.is_commander)
        self.assertEqual(self.oid, source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    def _queued(self, game, source, line):
        item, = [row for row in game.state.stack if row.source_object_id == source.object_id]
        self.assertEqual(("triggered_ability", source.controller, f"{self.oid}:trigger:front:n{line}"),
                         (item.kind, item.controller, item.semantic_key))
        return item

    def _check_command(self, game, source):
        item = self._queued(game, source, 3)
        self.assertEqual(("command", "upkeep", source.controller, source.controller, source.logical_object_id),
                         tuple(item.context[key] for key in ("source_zone", "step", "player",
                               "intervening_condition_controller", "source_logical_object_id")))
        self.assertEqual([], item.targets)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual(1, self.trigger_count(game, source))
        return item

    def _opened(self, seed, *, observers="A"):
        game, source = self._start(seed, observers=observers)
        self._check_command(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(42, game.state.players["A"].life)
        return game, source

    def _upkeep(self, game, seat="A"):
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, seat)
        self.assertEqual(seat, game.state.active_player)

    def _deny(self, game, seat, response):
        before = authoritative_state_hash(game.state)
        history = tuple(e.event_id for e in game.state.events)
        scenario.rejected_action(self, game.act, "pilot:" + seat, response)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(history, tuple(e.event_id for e in game.state.events))

    def _choose(self, game, **response):
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", **response})

    def _beacon_to_hand(self, game, land):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row.get("source") == land.ref and row.get("ability") == "ab2"]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        # Do not pass through the original triggered ability while resolving the response.
        reply = game.state.stack[-1].ref
        self.until(game, lambda s: s.state.pending_decision.kind != "priority" or
                   all(row.ref != reply for row in s.state.stack))
        if game.state.pending_decision.kind == "semantic.choice":
            commander, = game.state.players["A"].zones["command"]
            self._choose(game, objects=[game.state.cards[commander].ref])
        if game.state.pending_decision.kind == "replacement.order":
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            decline, = [row["id"] for row in options if row["id"].startswith("decline:")]
            self._choose(game, replacement=decline)

    def test_command_upkeep_command_first_upkeep(self):
        game, source = self._start(60304101, observers="AB")
        other, = [game.state.cards[oid] for oid in game.state.players["B"].zones["command"]]
        self.assertEqual({"A": 40, "B": 40}, {s: game.state.players[s].life for s in "AB"})
        self.assertEqual((1, "A"), (game.state.turn_sequence, game.state.active_player))
        first = self._check_command(game, source)
        self.assertEqual(0, self.trigger_count(game, other))
        self.assertEqual(1, len(game.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((42, 40), tuple(game.state.players[s].life for s in "AB"))
        self.replay(game, load=True)

        sphinx = self.add(game.engine, "Sphinx of the Second Sun")
        scenario.prepare_checkpoint(self, game, sphinx)
        self.until(game, lambda s: s.state.phase == "postcombat_main" and s.state.stack)
        self.assertEqual(1, self.trigger_count(game, sphinx))
        self.assertIsNone(self.resolve(game))
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.step == "upkeep" and s.state.stack)
        self.assertEqual(turn, game.state.turn_sequence)
        self.assertNotEqual(first.ref, self._check_command(game, source).ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(44, game.state.players["A"].life)
        self.replay(game, load=True)
        self._upkeep(game, "B")
        self.assertEqual(0, self.trigger_count(game, source))
        self._check_command(game, other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((44, 42), tuple(game.state.players[s].life for s in "AB"))
        self.replay(game, load=True)

    def test_command_upkeep_command_incarnation(self):
        for n, response in enumerate(("hand", "return", "counter")):
            with self.subTest(response=response):
                game, source = self._opened(60304110 + n, observers="AB")
                land = self.add(game.engine, "Command Beacon")
                discard = self.add(game.engine, "Thrill of Possibility", zone="hand")
                counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
                self.add(game.engine, "Plains")
                self.add(game.engine, "Mountain")
                self.add(game.engine, "Island", seat="B")
                self._upkeep(game)
                parent = self._check_command(game, source)
                identity = source.logical_object_id
                if response == "counter":
                    self.cast_for(game, "B", counter, [parent.ref])
                else:
                    self._beacon_to_hand(game, land)
                    moved = game.state.cards[source.object_id]
                    self.assertEqual("hand", moved.zone)
                    self.assertNotEqual(identity, moved.logical_object_id)
                    if response == "return":
                        self.priority(game, "A")
                        action = self.action(game, "A", discard)
                        scenario.accepted_action(self, game.act, "pilot:A", {
                            "action_id": action["id"], "pay": "auto", "discard_cards": [moved.ref],
                        })
                        self.assertEqual("state.commander_zone", self.resolve(game).kind)
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
                        current = game.state.cards[source.object_id]
                        self.assertEqual("command", current.zone)
                        self.assertNotEqual(identity, current.logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(42, game.state.players["A"].life)
                event_code = "stack.counter" if response == "counter" else "stack.trigger.removed"
                self.assertTrue(any(e.code == event_code and e.details.get("stack") == parent.ref
                                    for e in game.state.events))
                self.replay(game, load=True)
                if response == "return":
                    self._upkeep(game)
                    self._check_command(game, game.state.cards[source.object_id])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(44, game.state.players["A"].life)
                    self.replay(game, load=True)


    def test_command_upkeep_battlefield_isolation(self):
        from quorune.entry_copy import copiable_oracle_id
        from quorune.rules.composition_capture import projected_copy_values

        game, source = self._opened(60304120)
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        for index in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"response-{index}")
        scenario.prepare_checkpoint(self, game, removal, mana={"C": 3, "W": 1, "U": 1, "B": 1})
        self.cast_for(game, "A", source)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        source = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", 1), (source.zone, controller_commander_cast_count(game.state, "A")))
        self.replay(game, load=True)
        self._upkeep(game)
        ordinary = self._queued(game, source, 1)
        self.assertEqual("battlefield", ordinary.context["source_zone"])
        self.assertEqual(1, len(game.state.stack))
        self.cast_for(game, "B", removal, [source.ref])
        self.assertEqual("state.commander_zone", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
        self.assertEqual("command", game.state.cards[source.object_id].zone)
        self.assertEqual([ordinary.ref], [i.ref for i in game.state.stack])
        game = self.replay(game, load=True)
        # The ordinary battlefield trigger has no intervening condition.
        self.assertIsNone(self.resolve(game))
        self.assertEqual(44, game.state.players["A"].life)
        self.replay(game, load=True)
        self._upkeep(game)
        self._check_command(game, game.state.cards[source.object_id])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(46, game.state.players["A"].life)
        self.replay(game, load=True)

        game = self.session(60304121)
        original = self.add(game.engine, self.name, seat="B")
        observer = self.add(game.engine, "Grizzly Bears", ref="upkeep-copy")
        self.assert_closed(game, original)
        observer.annotations["copy_overrides"] = projected_copy_values(game.engine, original)
        self.assertNotEqual(original.oracle_id, observer.oracle_id)
        self.assertEqual(self.oid, copiable_oracle_id(observer))
        self._upkeep(game)
        self.assertFalse(observer.is_commander)
        self._queued(game, observer, 1)
        self.assertEqual(0, self.trigger_count(game, original))
        self.resolve_top(game)
        self.assertEqual(42, game.state.players["A"].life)
        following = self._queued(game, observer, 2)
        self.assertEqual(("A", 2), (following.context["player"], following.context["amount"]))
        resumed = self.replay(game, load=True)
        copied = resumed.state.cards[observer.object_id]
        self.assertEqual(self.oid, copiable_oracle_id(copied))
        self.assertEqual(following.ref, self._queued(resumed, copied, 2).ref)

    def _payment(self, seed, *, mana=1, team=False, borrowed=False, counter=False):
        from quorune.rules.variant_spec import Variant, VariantSpec

        game = self.session(seed)
        if team:
            order = tuple(game.state.turn_order)
            self.assertEqual(("A", "B", "C", "D"), order)
            variant = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, order,
                                          teams=("red", "blue", "red", "blue"), radius=None)
            roster = variant.turn_start(order)
            self.assertEqual({"B", "D"}, set(roster.opponents("A")))
            self.assertEqual(("A",), roster.team_access("C")["discussion"])
            self.assertNotIn("A", roster.team_access("C")["inspect_hands"])
            game.state.config.multiplayer = variant
            game.state.influence_snapshot = roster.influence
        source = self.add(game.engine, self.name, ref="life-source")
        if borrowed:
            source.owner = "C"
        gain = self.add(game.engine, "Revitalize", zone="hand")
        secret = self.add(game.engine, "Grizzly Bears", zone="library", ref="paid-private-draw")
        first = self.add(game.engine, "Plains", zone="library", ref="ordinary-private-draw")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, source, gain, mana={"C": 1 + mana, "W": 1})
        self.cast_for(game, "A", gain, reserve={"C": 1} if mana else {})
        self.resolve_top(game)
        item = self._queued(game, source, 2)
        self.assertEqual(("A", 3), (item.context["player"], item.context["amount"]))
        self.assertEqual(43, game.state.players["A"].life)
        self.assertEqual(mana, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        self.assertEqual("library", game.state.cards[secret.object_id].zone)
        if counter:
            self.cast_for(game, "B", stifle, [item.ref])
            self.assertIsNone(self.resolve(game))
        else:
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(["A"], game.state.pending_decision.actors)
            self.assertEqual(mana, game.state.players["A"].mana_pool.get("C", 0))
            for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                self.assertIsNone(game.packet(principal, full=True)["decision"])
        return game, secret

    def _settled(self, game, secret, *, paid, remaining, team=False):
        self.assertIsNone(self.resolve(game))
        self.assertEqual(remaining, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual("hand" if paid else "library", game.state.cards[secret.object_id].zone)
        for seat in "BCD":
            loses = paid and (not team or seat != "C")
            self.assertEqual(40 - int(loses), game.state.players[seat].life)
        losses = [e for e in game.state.events if e.code == "effect.life" and "opponents" in e.details]
        self.assertEqual(int(paid), len(losses))
        if paid:
            self.assertCountEqual(["B", "D"] if team else list("BCD"), losses[0].details["opponents"])
            self.assertIn(secret.ref, str(game.packet("pilot:A", full=True)["state"]))
            self.assertTrue(any(e.code == "card.draw.private" and secret.object_id in e.changed_objects
                                for e in game.state.events[:game.state.events.index(losses[0])]))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(secret.ref, str(game.packet(principal, full=True)))

    def test_command_upkeep_payment_and_privacy(self):
        for n, case in enumerate(("paid", "decline", "insufficient", "counter", "team", "borrowed")):
            with self.subTest(case=case):
                mana = int(case != "insufficient")
                game, secret = self._payment(60304130 + n, mana=mana, team=case == "team",
                                             borrowed=case == "borrowed", counter=case == "counter")
                paid = case in ("paid", "team", "borrowed")
                if case == "insufficient":
                    self._deny(game, "A", {"action_id": "choose", "pay": True})
                if case != "counter":
                    self._choose(game, pay=paid)
                self._settled(game, secret, paid=paid, remaining=mana - int(paid), team=case == "team")
                self.replay(game, load=True)

    def test_command_upkeep_life_event_cardinality(self):
        from quorune.damage import damage_proposal, resolve_damage_batch

        # The normal gain event must report the replaced amount once.
        game, source = self._start(60304140)
        self.assertIsNone(self.resolve(game))
        multiplier = self.add(game.engine, "Rhox Faithmender")
        self.assert_closed(game, multiplier)
        self._upkeep(game)
        self._check_command(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(46, game.state.players["A"].life)
        life = [event for event in game.state.events if event.code == "effect.life"]
        self.assertEqual((2, 4), (life[-1].details["requested_delta"], life[-1].details["delta"]))
        self.replay(game, load=True)

        game = self.session(60304141)
        observer = self.add(game.engine, self.name)
        prohibit = self.add(game.engine, "Skullcrack", zone="hand")
        gain = self.add(game.engine, "Revitalize", zone="hand")
        scenario.prepare_checkpoint(self, game, observer, prohibit, gain, mana={"C": 2, "W": 1, "R": 1})
        self.cast_for(game, "A", prohibit, ["B"], reserve={"C": 1, "W": 1})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", gain)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(0, self.trigger_count(game, observer))
        self.replay(game, load=True)

        # Run the normal damage transaction with actual printed lifelink and
        # inspect the queued source occurrences before APNAP placement.
        game = self.session(60304142)
        observer = self.add(game.engine, self.name)
        first, second = (self.add(game.engine, "Healer's Hawk", ref=f"link-{index}") for index in range(2))
        enemy = self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, observer, first, second)
        proposals = tuple(damage_proposal(game.engine, proposal_id=f"life-group-{i}", actor=dealer.controller,
                          source_ref=dealer.ref, target=seat, amount=amount, combat=True, reason="Life grouping")
                          for i, (dealer, seat, amount) in enumerate((
                              (first, "B", 1), (first, "C", 1), (second, "C", 1), (enemy, "A", 4))))
        batch = resolve_damage_batch(game.engine, proposals)
        self.assertCountEqual([(first.ref, 2), (second.ref, 1)], [(g.source, g.amount) for g in batch.lifelink_gains])
        self.assertEqual(39, game.state.players["A"].life)
        queued = [item for pending in game.state.pending_trigger_batches
                  for item in pending.items if item["source_object_id"] == observer.object_id]
        self.assertCountEqual([("A", 2), ("A", 1)],
                              [(i["context"]["player"], i["context"]["amount"]) for i in queued])

        game = self.session(60304143)
        observer = self.add(game.engine, self.name)
        gain = self.add(game.engine, "Revitalize", seat="C", zone="hand")
        game.state.config.format_name = "two_headed_giant"
        game.state.config.giant_teams = dict(zip("ABCD", "xyxy"))
        game.state.players["C"].mana_pool.update({"C": 1, "W": 1})
        scenario.prepare_checkpoint(self, game, observer, gain, actor="C", active="C")
        # Both teammates receive priority. C casts from C's own offer.
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertCountEqual(("A", "C"), game.state.pending_decision.actors)
        offered = self.action(game, "C", gain)
        scenario.accepted_action(self, game.act, "pilot:C", {
            "action_id": offered["id"], "targets": [], "pay": "auto", "reserve": {},
        })
        spell, = game.state.stack
        self.assertEqual(("C", gain.object_id), (spell.controller, spell.card_object_id))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((43, 43), tuple(game.state.players[s].life for s in "AC"))
        self.assertEqual(0, self.trigger_count(game, observer))

    def test_command_upkeep_source_closure(self):
        from hashlib import sha256
        from quorune.card_programs.validation import rulings_source_hash
        from test_controller_creature_keyword_absence import register_card

        source = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual((self.oid, "{3}{W}{U}{B}", "4", "5", "normal", "legal", "restricted"),
                         (source.oracle_id, source.mana_cost, source.power, source.toughness, source.layout,
                          source.legalities["commander"], source.legalities["duel"]))
        self.assertEqual(["Legendary Creature", "Giant Soldier"], source.type_line.split(" \u2014 "))
        lines = [
            "At the beginning of your upkeep, you gain 2 life.",
            "Whenever you gain life, you may pay {1}. If you do, draw a card and each opponent loses 1 life.",
            "At the beginning of your upkeep, if Oloro is in the command zone, you gain 2 life.",
        ]
        self.assertEqual(lines, source.oracle_text.splitlines())
        self.assertEqual("d2b44adff085a62a717b205dbaf8ea09079c7f53c252760378e80e16cc19f521",
                         sha256(source.oracle_text.encode("utf-8")).hexdigest())
        self.assertEqual(8, len(self.db.rulings(source)))
        self.assertEqual("8c129ffb585aaefbad280d9b21d3125599bfe3d317782bfdb553d37accf28c4f",
                         rulings_source_hash(self.db, source))
        ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        self.assertEqual(lines, [source.oracle_text[n.span.start:n.span.end] for n in face.nodes])
        report, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = sorted(semantics.programs_for_oracle(self.oid), key=lambda p: p.ability_id)
        self.assertEqual([
            ("trigger:front:n1", "step.begin", "battlefield"),
            ("trigger:front:n2", "life.gained", "battlefield"),
            ("trigger:front:n3", "step.begin", "command"),
        ], [(p.ability_id, p.event, p.active_zone) for p in programs])
        for index, program in enumerate(programs, start=1):
            self.assertEqual(index, program.provenance["source_span"]["line"])
            self.assertFalse(program.handlers)
            binding = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(binding["strict"], binding["blockers"])
        ordinary, optional, command = programs
        self.assertEqual([{"op": "life", "player": "$controller", "delta": 2}], list(ordinary.effects))
        self.assertEqual(ordinary.effects, command.effects)
        self.assertEqual(ordinary.event_condition, command.event_condition["all"][0])
        condition = command.event_condition["all"][1]["condition"]
        self.assertEqual("source_matches_query", condition["kind"])
        self.assertEqual(["command"], list(condition["predicate"]["zones"]))
        offer, = optional.effects
        self.assertEqual(("offer_optional_mana_payment", "$controller", 1),
                         (offer["op"], offer["player"], offer["cost"]["GENERIC"]))
        self.assertEqual([{"op": "draw", "count": 1, "player": "$controller", "private": True},
                          {"op": "lose_life_each_opponent", "amount": 1}], list(offer["effects"]))
        preflight = semantic_preflight(self.db, DeckDefinition(self.name, [DeckEntry(self.name)], []))
        row, = preflight["cards"]
        self.assertEqual("fully_playable", row["status"], row["unresolved"])
        self.assertTrue(row["card_program_strict_capability_ready"])

    def test_command_upkeep_fragment_scope(self):
        from types import SimpleNamespace
        from quorune import compiled_ability_fragments as owner
        from quorune.ability_fragments import StaticComponentSpec

        game, source = self._start(60304150)
        item = self._check_command(game, source)
        component = StaticComponentSpec(item.semantic_key)

        def selected():
            return owner.compiled_static_ability_fragments(game.engine, source)

        self.assertEqual(1, selected().count(component))
        with patch.object(owner, "_NATIVE_STATIC_ORACLE_MERGE", None):
            self.assertEqual(1, selected().count(component))
        with patch.object(game.engine, "semantic_program_is_current_trusted", return_value=False):
            self.assertNotIn(component, selected())
        with patch.object(owner, "printed_face_id", return_value="back"):
            self.assertNotIn(component, selected())
        scopes = owner._fragment_program_scopes
        handlers, abilities, marker, arrival = scopes(source)
        self.assertNotIn("command", handlers)
        self.assertIn("command", abilities)
        with patch.object(owner, "_fragment_program_scopes",
                          return_value=(handlers, abilities - {"command"}, marker, arrival)):
            self.assertNotIn(component, selected())
        self.assertEqual(1, selected().count(component))
        for zone, hidden, kind in (
            ("command", True, "card"), ("command", False, "emblem"), ("command", False, "supplement"),
            ("exile", True, "card"), ("exile", False, "card"), ("hand", False, "card"),
            ("library", False, "card"), ("stack", False, "card"), ("graveyard", False, "card"),
            ("battlefield", False, "card"),
        ):
            with self.subTest(zone=zone, hidden=hidden, kind=kind):
                card = SimpleNamespace(zone=zone, face_down=hidden, object_kind=kind)
                handlers, abilities, _, _ = scopes(card)
                self.assertNotIn("command", handlers | abilities)
                if zone in {"stack", "graveyard", "battlefield"}:
                    self.assertIn(zone, abilities)
        game = self.session(60304151)
        others = [self.add(game.engine, self.name, zone=zone, ref="absent-" + zone)
                  for zone in ("hand", "library", "exile", "graveyard")]
        self._upkeep(game)
        self.assertEqual([0] * 4, [self.trigger_count(game, card) for card in others])
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_command_upkeep_malformed_and_withdrawal(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.command_source_triggers import UPKEEP_CAPABILITY, UPKEEP_COVERAGE, UPKEEP_DEPENDENCIES
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        source = self.db.lookup(self.name, fuzzy=False)

        def compile_with(registry, card=source):
            return compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)

        def check_gap(ir):
            self.assertNotEqual("exact", ir.status)
            self.assertEqual({3}, {r.span.line for r in ir.material_residuals})
            self.assertEqual([1, 2], [node.span.line for node in ir.faces[0].nodes if node.exact])

        good, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(good["strict_capability_ready"], good["blockers"])
        program, = [p for p in semantics.programs_for_oracle(self.oid) if p.active_zone == "command"]
        self.assertEqual({"trigger.condition.command_source_upkeep_life", "trigger.condition.fixed_public_state",
                          "trigger.effect.fixed_event", "trigger.placement.apnap", "life.change.effect"},
                         set(program.capability_dependencies))
        self.assertEqual(set(UPKEEP_DEPENDENCIES), set(program.capability_dependencies))
        schedule, guard = program.event_condition["all"]
        player, step = schedule["all"]
        gain, = program.effects
        changes = [
            {"event": "life.gained"}, {"active_zone": "battlefield"},
            {"event_condition": schedule},
            {"event_condition": {"any": [schedule, guard]}},
            {"event_condition": {"all": [{"all": [dict(player, value="$opponent"), step]}, guard]}},
            {"event_condition": {"all": [{"all": [player, dict(step, value="draw")]}, guard]}},
            {"event_condition": {"all": [schedule, dict(guard,
                condition=dict(guard["condition"], kind="attached_matches_query"))]}},
            {"event_condition": {"all": [schedule, dict(guard,
                condition=dict(guard["condition"], predicate=dict(guard["condition"]["predicate"], zones=["hand"])))]}},
            {"effects": [dict(gain, delta=True)]}, {"effects": [dict(gain, delta=3)]},
            {"effects": [dict(gain, player="$opponent")]}, {"effects": [gain, gain]},
            {"target_schema": {"zones": ["command"], "count": 1}},
            {"cost_schema": {"mana": {"GENERIC": 1}}},
            {"provenance": dict(program.provenance, template_id="fixed-typed-effect-step-trigger-v1")},
            {"provenance": dict(program.provenance, granted_only=True)},
        ]
        for marker in UPKEEP_COVERAGE:
            changes.append({"coverage": [word for word in program.coverage if word != marker]})
        for change in changes:
            with self.subTest(change=change):
                binding = bind_semantic_program_runtime(replace(program, **change),
                                                        capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"])
                self.assertTrue(any("runtime_event_subscriptions:invalid:" in b for b in binding["blockers"]),
                                binding["blockers"])
        for missing in UPKEEP_DEPENDENCIES:
            with self.subTest(missing=missing):
                deps = [cap for cap in program.capability_dependencies if cap != missing]
                altered = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + missing, binding["blockers"])
        for match, change in (
            ("if Oloro", "if Isamaru"), ("if Oloro", "if a commander"),
            ("command zone,", "command zone or on the battlefield,"), ("zone, you gain 2", "zone, you gain 3"),
        ):
            with self.subTest(change=change):
                altered = replace(source, oracle_text=source.oracle_text.replace(match, change))
                self.assertNotEqual(source.oracle_text, altered.oracle_text)
                check_gap(compile_with(self.registry, altered))

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row, = [r for r in raw["capabilities"] if r["id"] == UPKEEP_CAPABILITY]
        row.update(status="blocked", blockers=["Withdraw the command source trigger"])
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        blocked = build_verified_capability_registry(raw, declaration_source=declarations,
                                                     discovered_test_ids=set(discover_tests(ROOT).values()))
        self.assertIn("status:" + UPKEEP_CAPABILITY + ":blocked",
                      blocked.closure((UPKEEP_CAPABILITY,), profile=PROFILE).blockers)
        check_gap(compile_with(blocked))
        denied, _ = register_card(self.db, blocked, self.name)
        self.assertFalse(denied["strict_capability_ready"])
        with patch("quorune.compiler.command_source_triggers.command_source_upkeep_node", return_value=None) as missing:
            check_gap(compile_with(self.registry))
            self.assertTrue(missing.called)
        restored = compile_with(self.registry)
        self.assertEqual(("exact", ()), (restored.status, restored.material_residuals))

    def test_command_upkeep_replay_and_rollback(self):
        game, source = self._start(60304160, before_first=True)
        item = self._check_command(game, source)
        game = self.replay(game, load=True)
        self.assertEqual(item.ref, self._check_command(game, game.state.cards[source.object_id]).ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(42, game.state.players["A"].life)
        self.replay(game, load=True)

        game = self.session(60304161)
        source = self.add(game.engine, self.name)
        self._upkeep(game)
        self._queued(game, source, 1)
        self.resolve_top(game)
        self.assertEqual(42, game.state.players["A"].life)
        following = self._queued(game, source, 2)
        self.assertEqual(2, following.context["amount"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._choose(game, pay=False)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        game, secret = self._payment(60304162)
        game = self.replay(game, load=True)
        claim = {"action_id": "choose", "pay": True}
        self._deny(game, "B", claim)
        self._deny(game, "A", {"action_id": "choose", "pay": "invalid"})
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertEqual("library", game.state.cards[secret.object_id].zone)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self._choose(game, pay=True)
        self._settled(game, secret, paid=True, remaining=0)
        self._deny(game, "A", claim)
        self.replay(game, load=True)
