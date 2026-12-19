"""November CR 702.115–135. Exercise current native owners without changing admission."""
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_recovered265_02 import fixture
from quorune.carddb import CardDatabase
from quorune.conditional_copy_model import EMBALMED_DESIGNATION
from quorune.crew import has_crewed_source_this_turn
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class KeywordTransitions(unittest.TestCase):
    def test_empty_library_ingest_does_not_substitute_another_opponent(self):
        import test_fathom_feeder as feeder

        with fixture(feeder.FathomFeederTests) as f:
            game = f.session(268115)
            source = f.add(game.engine, "Fathom Feeder")
            source.acquired_control_turn_count = -1
            for oid in tuple(game.state.players["C"].zones["library"]):
                game.engine.move_card(oid, "outside", log=False)
            f.prepare(game)
            f.checkpoint(game)
            f.attack(game, [(source, "C")])
            f.until(game, lambda g: f.trigger_count(g, source) == 1)
            self.assertEqual(39, game.state.players["C"].life)
            game = f.replay(game, load=True)
            before = {p: list(game.state.players[p].zones["library"]) for p in "ABCD"}
            self.assertFalse(before["C"])
            self.assertTrue(all(before[p] for p in "ABD"))
            f.resolve_top(game)
            self.assertTrue(game.state.players["C"].in_game)
            self.assertEqual(before, {p: game.state.players[p].zones["library"] for p in "ABCD"})
            self.assertFalse(any(event.code == "library.ingest" for event in game.state.events))
            f.replay(game, load=True)

    def test_crew_payment_is_immediate_and_binds_both_incarnations(self):
        import test_ordinary_saddle as saddle
        from quorune.tap_state import set_permanent_tapped

        with fixture(saddle.SaddleNativeTests) as f:
            game = f.session(268122)
            engine = game.engine
            vehicle = f.add(engine, "Mindlink Mech")
            other = f.add(engine, "Mindlink Mech", ref="other-mech")
            payer = f.add(engine, "Hotshot Mechanic")
            idle = f.add(engine, "Giant Ox")
            set_permanent_tapped(engine, idle.ref, actor="A", tapped=True, reason="ordinary tap",
                                 logical_object_id=idle.logical_object_id, log=False)
            f.prepare(game)
            f.checkpoint(game)
            action, = f.offers(game, vehicle)
            command = {"action_id": action["id"], "cost_cards": [payer.ref]}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {**command, "cost_cards": [idle.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertEqual(vehicle.object_id, game.state.stack[-1].source_object_id)
            self.assertTrue(game.state.cards[payer.object_id].tapped)
            original = payer.logical_object_id, vehicle.logical_object_id

            def paid(member, source):
                return has_crewed_source_this_turn(game.state, crew_member=member, source_incarnation=source)

            self.assertTrue(paid(*original))
            self.assertFalse(paid(idle.logical_object_id, original[1]))
            self.assertFalse(paid(original[0], other.logical_object_id))
            game = f.replay(game, load=True)
            game.engine._counter_stack_item(game.state.stack[-1].ref, countered_by="B")
            self.assertTrue(paid(*original))
            for obj in (payer, vehicle):
                game.engine.move_card(obj.object_id, "exile")
                game.engine.move_card(obj.object_id, "battlefield", controller="A")
            returned = tuple(game.state.cards[obj.object_id].logical_object_id for obj in (payer, vehicle))
            for old, new in zip(original, returned):
                self.assertNotEqual(old, new)
            self.assertFalse(paid(returned[0], original[1]))
            self.assertFalse(paid(original[0], returned[1]))
            self.assertFalse(paid(*returned))

    def test_afflict_reaches_planeswalker_controller_without_combat_damage(self):
        import test_granted_keyword_events as granted

        with fixture(granted.GrantedKeywordEventNativeTests) as f:
            game, source, blocker, _, _ = f.afflict_fixture(268130)
            ref = game.engine.create_token("B", name="Afflict recipient",
                                           characteristics={"type_line": "Token Planeswalker — Test",
                                                            "loyalty": "5"})[0]
            walker = game.engine._resolve_object("A", ref, zones={"battlefield"})
            f.prepare(game)
            f.checkpoint(game)
            f.attack(game, source, defender=ref)
            f.block(game, source, blocker)
            f.until(game, lambda g: len(g.state.stack) == 1)
            self.assertEqual("B", game.state.stack[-1].context["defending_player"])
            self.assertEqual(40, game.state.players["B"].life)
            game = f.replay(game, load=True)
            self.assertIsNone(f.resolve(game))
            self.assertEqual([40, 39, 40, 40], [game.state.players[s].life for s in "ABCD"])
            self.assertEqual(5, game.state.cards[walker.object_id].counters["loyalty"])
            self.assertFalse(any(event.code == "combat.damage" for event in game.state.events))
            f.replay(game, load=True)

    def _fabricate_after_departure(self, blink):
        import test_fabricate_compiler as fabricate

        with fixture(fabricate.GeneratedFabricateRuntimeTests) as f:
            game, source, program = f.session(players=4, seed=268123)
            engine = game.engine
            engine.move_card(source.object_id, "battlefield", controller="A", semantic_events=True)
            engine._stabilize()
            self.assertEqual(program.key, game.state.stack[-1].semantic_key)
            original = source.logical_object_id
            engine.move_card(source.object_id, "exile", semantic_events=True)
            if blink:
                # Isolate the first trigger from the new permanent's own ETB.
                engine.move_card(source.object_id, "battlefield", controller="A", semantic_events=False)
                self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
            f.resolve_top(engine)
            self.assertEqual(["pilot:A"], game.pending_principals())
            before = authoritative_state_hash(game.state)
            for actor, value in (("C", "token"), ("A", "counter")):
                result = game.act("pilot:" + actor, {"action_id": "choose", "choice": value})
                self.assertFalse(result.ok, result.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:A", {"action_id": "choose", "choice": "token"})
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertFalse(game.state.cards[source.object_id].counters.get("+1/+1"))
            servo, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
            self.assertEqual("A", servo.controller)
            data = game.engine._effective_card_data(servo)
            kinds, subtypes, _ = game.engine._type_parts(data["type_line"])
            self.assertEqual({"artifact", "creature"}, kinds)
            self.assertIn("servo", subtypes)
            self.assertFalse(data["colors"])
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(servo.object_id, stat)
                                           for stat in ("power", "toughness")))

    def test_departed_fabricate_source_only_creates_a_servo(self):
        self._fabricate_after_departure(False)

    def test_old_fabricate_trigger_cannot_modify_returned_permanent(self):
        self._fabricate_after_departure(True)

    def test_aftermath_replaces_stack_return_to_hand_on_only_one_face(self):
        import test_aftermath_rules as aftermath

        with fixture(aftermath.AftermathRuntimeTests) as f:
            for zone, target_zone, destination in (("hand", "graveyard", "hand"),
                                                    ("graveyard", "battlefield", "exile")):
                with self.subTest(origin=zone):
                    game = f.session(268127)
                    card = f.add(game.engine, "Claim // Fame", zone=zone)
                    target = f.add(game.engine, "Generic Bound Body", zone=target_zone)
                    action = f.ready(game, card, {"B": 1, "R": 1, "C": 1})
                    f.checkpoint(game)
                    result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto",
                                                  "targets": [target.ref]})
                    self.assertTrue(result.ok, result.summary)
                    game = f.replay(game, load=True)
                    game.engine._counter_stack_item(game.state.stack[-1].ref, destination="hand", countered_by="B")
                    self.assertEqual(destination, game.state.cards[card.object_id].zone)
                    self.assertEqual(zone == "hand", card.object_id in game.state.players["A"].zones["hand"])


class KeywordComposition(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = ROOT / "tests" / "fixtures"

        def record(file, name):
            data = json.loads((root / (file + "-cards.json")).read_text(encoding="utf-8"))
            return next(row for row in data["cards"] if row.get("name") == name)

        body = record("bound-effect-program", "Generic Bound Body")
        rows = [record("fixed-emerge", "Sphere of Resistance"),
                record("aftermath", "Pearl Medallion"),
                record("battlefield-spell-payment-grant", "Inspiring Statuary")]
        # Start with ordinary, non-Zombie cards. The older Cat fixtures already
        # have token layout, zero mana cost and the resulting color and size.
        for index, (name, text, keywords) in enumerate((
            ("River Embalmer", "Vigilance\nEmbalm {W}", ["Vigilance", "Embalm"]),
            ("River Eternal", "Vigilance\nEternalize {W}", ["Vigilance", "Eternalize"]),
            ("Distinct Afterlives", "Afterlife 1, afterlife 2", ["Afterlife"]),
        )):
            rows.append({**body, "name": name, "oracle_id": f"00000000-0000-4000-8000-00026825000{index}",
                         "mana_cost": "{2}{U}", "cmc": 3, "colors": ["U"], "color_identity": ["W", "U"],
                         "oracle_text": text, "keywords": keywords})
        rows.append({**body, "name": "Crew Threshold Four", "oracle_id": "00000000-0000-4000-8000-000268250004",
                     "type_line": "Artifact — Vehicle", "oracle_text": "Crew 4", "keywords": ["Crew"],
                     "colors": [], "color_identity": [], "mana_cost": "{1}"})
        local = Path(cls.temporary.name) / "compositions.json"
        local.write_text(json.dumps({"schema_version": 1, "fixture_kind": "public_exact-list_card_data", "cards": rows, "rulings": []}), encoding="utf-8")
        path = local.with_suffix(".sqlite3")
        build_fixture_database([root / "bound-effect-program-cards.json", local], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Keyword transitions", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_improvise_uses_only_the_remaining_tax_after_reduction(self):
        from quorune.rules.casting.proposal import build_cast_offer

        for discount in (False, True):
            with self.subTest(discount=discount):
                game = self.session(268126)
                engine = game.engine
                provider = self.add(engine, "Inspiring Statuary")
                tax = self.add(engine, "Sphere of Resistance", seat="B")
                if discount:
                    self.add(engine, "Pearl Medallion")
                spell = self.add(engine, "Generic Bound Body", zone="hand")
                self.prepare(game, mana={"W": 1})
                self.checkpoint(game)
                offer = build_cast_offer(engine, "A", spell)
                self.assertEqual("payable", offer.status)
                option, = offer.cost_options
                schema = option.to_dict()["choice_schema"]["improvise_cards"]
                self.assertEqual(int(not discount), schema["maximum"])
                self.assertIn(provider.ref, schema["legal_refs"])
                self.assertNotIn(tax.ref, schema["legal_refs"])
                before = authoritative_state_hash(game.state)
                command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
                denied = game.act("pilot:A", {**command, "improvise_cards": [provider.ref if discount else tax.ref]})
                self.assertFalse(denied.ok, denied.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if not discount:
                    command["improvise_cards"] = [provider.ref]
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                self.assertEqual(not discount, game.state.cards[provider.object_id].tapped)
                self.assertFalse(game.state.cards[tax.object_id].tapped)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))
                self.replay(game, load=True)

    def test_graveyard_copies_transform_a_normal_blue_human_only_on_resolution(self):
        from quorune.rules.activation.availability import activation_availability
        from quorune.rules.activation.query import activated_abilities

        for name, color, size, embalmed in (("River Embalmer", "W", (2, 6), True),
                                             ("River Eternal", "B", (4, 4), False)):
            with self.subTest(name=name):
                game = self.session(268128)
                engine = game.engine
                source = self.add(engine, name, zone="graveyard")
                hand = self.add(engine, name, zone="hand", ref="second-human")
                self.prepare(game, mana={"W": 1})
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertFalse(any(a["id"].startswith("activate:" + hand.ref + ":") for a in actions))
                action, = (a for a in actions if a["id"].startswith("activate:" + source.ref + ":"))
                ability, = activated_abilities(engine, source)
                game.state.active_player = "D"
                self.assertEqual(("unavailable", "sorcery_timing"),
                                 activation_availability(engine, "A", source, ability))
                game.state.active_player = "A"
                self.checkpoint(game)
                accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual("exile", game.state.cards[source.object_id].zone)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                game = self.replay(game, load=True)
                self.resolve(game)
                token, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
                data = game.engine._effective_card_data(token)
                self.assertEqual((name, [color], "", 0),
                                 (data["name"], data["colors"], data["mana_cost"], data["mana_value"]))
                self.assertEqual({"human", "zombie"}, game.engine._type_parts(data["type_line"])[1])
                self.assertIn("vigilance", game.engine._combat_keywords(token))
                self.assertEqual(size, tuple(game.engine._numeric_stat(token.object_id, key)
                                             for key in ("power", "toughness")))
                self.assertIs(embalmed, token.annotations.get(EMBALMED_DESIGNATION, False))
                self.replay(game, load=True)

    def test_afterlife_exile_and_nonbattlefield_graveyard_moves_never_trigger(self):
        game = self.session(268135)
        source = self.add(game.engine, "Distinct Afterlives")
        self.assert_closed(game, source)
        for destination in ("exile", "graveyard"):
            game.engine.move_card(source.object_id, destination, semantic_events=True)
            game.engine._stabilize()
            self.assertEqual(destination, game.state.cards[source.object_id].zone)
            self.assertFalse(game.state.pending_trigger_batches)
            self.assertFalse(game.state.stack)
            self.assertFalse(any(card.is_token for card in game.state.cards.values()))

    def test_countering_one_afterlife_preserves_just_the_other_amount(self):
        for cancel in (1, 2):
            with self.subTest(countered=cancel):
                game = self.session(268136)
                engine = game.engine
                source = self.add(engine, "Distinct Afterlives", seat="C")
                engine.state.active_player = "A"
                engine.move_card(source.object_id, "graveyard", semantic_events=True)
                engine._grant_priority("A")
                decision = game.state.pending_decision
                self.assertEqual("trigger.order", decision.kind)
                self.assertEqual(["pilot:C"], game.pending_principals())
                refs = [row["id"] for row in decision.payload_by_actor["C"]["triggers"]]
                self.assertEqual(2, len(set(refs)))
                self.checkpoint(game)
                command = {"action_id": "order", "triggers": refs}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:D", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:C", command)
                self.assertTrue(accepted.ok, accepted.summary)
                game = self.replay(game, load=True)
                engine = game.engine
                by_quantity = {engine.semantics.get(item.semantic_key).effects[0]["quantity"]: item.ref
                               for item in game.state.stack}
                self.assertEqual({1, 2}, set(by_quantity))
                engine._counter_stack_item(by_quantity[cancel], countered_by="D")
                self.assertEqual([by_quantity[3 - cancel]], [item.ref for item in game.state.stack])
                self.prepare(game)
                self.checkpoint(game)
                self.resolve(game)
                spirits = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(3 - cancel, len(spirits))
                for card in spirits:
                    self.assertEqual("C", card.controller)
                    data = engine._effective_card_data(card)
                    self.assertEqual({"W", "B"}, set(data["colors"]))
                    kinds, subtypes, _ = engine._type_parts(data["type_line"])
                    self.assertEqual({"creature"}, kinds)
                    self.assertEqual({"spirit"}, subtypes)
                    self.assertIn("flying", engine._combat_keywords(card))
                    self.assertEqual((1, 1), tuple(engine._numeric_stat(card.object_id, key)
                                                   for key in ("power", "toughness")))
                self.replay(game, load=True)

    def test_crew_four_two_payers_and_animation_expires_at_cleanup(self):
        game = self.session(268124)
        vehicle = self.add(game.engine, "Crew Threshold Four")
        payers = [self.add(game.engine, "Generic Bound Body", ref=ref) for ref in ("one", "two")]
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (a for a in actions if a["id"].startswith("activate:" + vehicle.ref + ":"))
        before = authoritative_state_hash(game.state)
        for invalid in ([payers[0].ref], [payers[0].ref, payers[0].ref], [vehicle.ref, payers[1].ref]):
            result = game.act("pilot:A", {"action_id": offer["id"], "cost_cards": invalid})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": offer["id"], "cost_cards": [p.ref for p in payers]})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(all(game.state.cards[p.object_id].tapped for p in payers))

        def types():
            data = game.engine._effective_card_data(game.state.cards[vehicle.object_id])
            return game.engine._type_parts(data["type_line"])[0]

        self.assertEqual({"artifact"}, types())
        self.resolve(game)
        self.assertEqual({"artifact", "creature"}, types())
        game = self.replay(game, load=True)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertEqual({"artifact"}, types())
        self.replay(game, load=True)
