"""The actual price, target and persistent copy of an X activation stay coupled."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import SelectedCatalogFixture
from native_database_fixture import native_database_setup
import test_next_player_untap_restrictions as native_turns
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from test_controller_creature_keyword_absence import register_card


GARDENS = "The Mycosynth Gardens"


class AnnouncedArtifactCopyTests(SelectedCatalogFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    setUpClass = native_database_setup(
        filename="announced-artifact-copy.sqlite3",
        sources=("announced-artifact-copy-cards.json",),
        deck_name="Announced artifact copy",
    )

    def offers_with_x(self, game, source):
        self.priority(game, "A")
        prefix = f"activate:{source.ref}:"
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in rows if row["id"].startswith(prefix) and row.get("choice_schema", {}).get("x")]

    def submit(self, game, offer, ref, amount, *, seat="A", accepted=True, **payment):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {
            "action_id": offer["id"], "targets": [ref], "x": amount, "pay": "auto", **payment,
        })
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def data(self, game, card):
        return game.engine._effective_card_data(game.state.cards[card.object_id])

    def test_actual_payable_x_filters_tokens_unpayable_and_foreign_models(self):
        game = self.playing(61127275)
        source = self.add(game.engine, GARDENS)
        other_source = self.add(game.engine, GARDENS, ref="second-priced-copy-source")
        one = self.add(game.engine, "Sol Ring")
        zero = self.add(game.engine, "Ornithopter")
        costly = self.add(game.engine, "Darksteel Forge")
        foreign = self.add(game.engine, "Sol Ring", seat="B", ref="foreign-copy-model")
        hidden = self.add(game.engine, "Sol Ring", seat="C", zone="hand", ref="hidden-copy-model")
        land = self.add(game.engine, "Plains", ref="nonartifact-copy-model")
        rich = self.add(game.engine, "Strike It Rich", zone="hand")
        for card in (source, other_source, one, zero, costly, rich):
            self.assert_closed(game, card)
        source.counters["charge"] = 1
        one.counters["charge"] = 2
        physical = (source.object_id, source.logical_object_id, source.zone_timestamp, source.ref)
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"R": 1, "C": 1})
        self.cast_for(game, "A", rich)
        self.assertIsNone(self.resolve(game))
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        offer, = self.offers_with_x(game, source)
        self.assertEqual({one.ref: {"minimum": 1, "maximum": 1}, zero.ref: {"minimum": 0, "maximum": 0}},
                         offer["target_schema"]["x_bounds_by_ref"])
        self.assertEqual({one.ref, zero.ref}, set(offer["target_schema"]["legal_refs"]))
        self.assertNotIn(hidden.ref, json.dumps(offer))
        for seat, ref, amount in (("A", one.ref, 0), ("A", one.ref, 2), ("A", zero.ref, True),
                                  ("A", token.ref, 0), ("A", land.ref, 0), ("A", costly.ref, 9),
                                  ("A", foreign.ref, 1), ("A", hidden.ref, 1), ("B", one.ref, 1)):
            self.submit(game, offer, ref, amount, seat=seat, accepted=False)

        self.submit(game, offer, one.ref, 1, pay="manual", payment={"C": 1})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, game.state.stack[-1].x_value)
        self.assertEqual(1, game.state.stack[-1].context["target_schema_override"]["mana_value"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(physical, (current.object_id, current.logical_object_id, current.zone_timestamp, current.ref))
        self.assertTrue(current.tapped)
        self.assertEqual({"charge": 1}, current.counters)
        self.assertEqual({"charge": 2}, game.state.cards[one.object_id].counters)
        self.assertEqual("Sol Ring", self.data(game, source)["name"])
        self.assertEqual({"artifact"}, game.engine._type_parts(self.data(game, source)["type_line"])[0])

        free, = self.offers_with_x(game, other_source)
        self.submit(game, free, zero.ref, 0)
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Ornithopter", self.data(game, other_source)["name"])
        turn = game.state.turn_sequence
        self.until(game, lambda item: item.state.turn_sequence > turn)
        self.assertEqual("Sol Ring", self.data(game, source)["name"])
        self.assertEqual("Ornithopter", self.data(game, other_source)["name"])
        self.replay(game, load=True)

    def test_actual_departure_of_the_target_or_source_prevents_the_copy(self):
        for name in ("Disenchant", "Boomerang"):
            with self.subTest(answer=name):
                game = self.playing(61127276 if name == "Disenchant" else 61127277)
                source = self.add(game.engine, GARDENS)
                model = self.add(game.engine, "Sol Ring")
                answer = self.add(game.engine, name, zone="hand", seat="B")
                for card in (source, model, answer):
                    self.assert_closed(game, card)
                self.prepare(game, actor="A", active="A", mana={"C": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "W": 1, "U": 2})
                self.checkpoint(game)
                offer, = self.offers_with_x(game, source)
                self.submit(game, offer, model.ref, 1)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                target = model if name == "Disenchant" else source
                self.cast_for(game, "B", answer, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(GARDENS, self.data(game, source)["name"])
                self.assertEqual("graveyard" if name == "Disenchant" else "hand",
                                 game.state.cards[target.object_id].zone)
                self.replay(game, load=True)

    def test_nonblack_destruction_requires_exact_double_x_price_and_native_scope(self):
        from quorune.rules.announced_mana_value_target import (
            bind_announced_mana_value_limit, exact_artifact_destruction_price,
            exact_nonblack_creature_destruction_price, has_activation_mana_value_equality,
            project_announced_target_program,
        )

        self.use_selected_catalog()
        original = self.db.by_oracle_id("f8cc1dc4-740d-4c5b-ac51-7355730a6595")
        self.assertEqual("Plaguebearer", original.name)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, original.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = [row for row in semantics.programs_for_oracle(original.oracle_id) if row.effects]
        self.assertIn("activation.mana_cost.announced_x", program.capability_dependencies)
        self.assertEqual([{"op": "destroy", "card": "$target.0"}], [dict(row) for row in program.effects])
        price, schema = program.cost_schema, program.target_schema
        self.assertTrue(exact_nonblack_creature_destruction_price(price))
        self.assertFalse(exact_artifact_destruction_price(price))
        self.assertTrue(has_activation_mana_value_equality(schema))
        bound = bind_announced_mana_value_limit(schema, 2, activation=True)
        self.assertEqual(("creature",), tuple(bound["types_any"]))
        self.assertEqual(("B",), tuple(bound["colors_none"]))
        self.assertEqual(2, bound["mana_value"])
        for amount in (True, 2.0, -1):
            with self.subTest(x=amount), self.assertRaises((ValueError, TypeError)):
                bind_announced_mana_value_limit(schema, amount, activation=True)
        for wrong in ({"count": True}, {"count": 1.0}, {"count": 2}, {"colors_none": ["R"]},
                      {"types_any": ["artifact"]}, {"mana_value": 2}):
            with self.subTest(schema=wrong), self.assertRaises(ValueError):
                bind_announced_mana_value_limit({**schema, **wrong}, 2, activation=True)
        with self.assertRaises(ValueError):
            bind_announced_mana_value_limit(schema, 2, activation=False)
        for wrong in ({"text": "{X}{X}{1}"}, {"announced_x_symbols": 2.0}, {"tap_source": 0},
                      {"mana": {**price["mana"], "B": True}}, {"mana": {**price["mana"], "B": 1.0}}):
            with self.subTest(price=wrong):
                self.assertFalse(exact_nonblack_creature_destruction_price({**price, **wrong}))
        with self.assertRaises(ValueError):
            project_announced_target_program(replace(program, effects=({"op": "destroy", "card": "$source"},)))
        for old, new in (("{X}{X}{B}", "{X}{B}"), ("{X}{X}{B}", "{X}{X}{1}"),
                         ("nonblack creature", "creature"), ("nonblack creature", "artifact or creature"),
                         ("mana value X.", "mana value X or less."), ("Destroy", "Exile")):
            with self.subTest(new=new):
                altered = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)

    def test_nonblack_destruction_pays_black_for_zero_and_twice_the_exact_value(self):
        self.use_selected_catalog()
        game = self.playing(61127301)
        source = self.add(game.engine, "Plaguebearer")
        source.tapped = True
        foreign = self.add(game.engine, "Plaguebearer", seat="B", ref="opposing-activation")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        zero = self.add(game.engine, "Memnite", seat="C")
        black = self.add(game.engine, "Rakdos Shred-Freak", seat="D")
        other = self.add(game.engine, "Sol Ring", seat="B")
        expensive = self.add(game.engine, "Darksteel Myr", seat="B")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="private-creature")
        scenario.prepare_checkpoint(self, game, source, actor="A", active="B", mana={"C": 4, "B": 2})
        offer, = self.offers_with_x(game, source)
        self.assertEqual(2, offer["cost_summary"]["announced_x_symbols"])
        self.assertEqual({"B": 1}, offer["cost_summary"]["m"])
        self.assertEqual({zero.ref: {"minimum": 0, "maximum": 0}, bear.ref: {"minimum": 2, "maximum": 2}},
                         offer["target_schema"]["x_bounds_by_ref"])
        self.assertNotIn(hidden.ref, json.dumps(offer))
        for ref, amount in ((bear.ref, 1), (bear.ref, 3), (bear.ref, True), (zero.ref, 1),
                            (black.ref, 2), (foreign.ref, 2), (other.ref, 1), (expensive.ref, 3), (hidden.ref, 2)):
            self.submit(game, offer, ref, amount, accepted=False)
        self.submit(game, offer, bear.ref, 2, seat="B", accepted=False)
        wrong = {**offer, "id": offer["id"].replace("activate:" + source.ref + ":", "activate:" + foreign.ref + ":")}
        self.assertNotEqual(offer["id"], wrong["id"])
        self.submit(game, wrong, bear.ref, 2, accepted=False)
        self.submit(game, offer, bear.ref, 2, accepted=False, pay="manual", payment={"C": 3, "B": 1})
        self.submit(game, offer, zero.ref, 0, accepted=False, pay="manual", payment={"C": 1})
        self.submit(game, offer, bear.ref, 2, pay="manual", payment={"C": 4, "B": 1})
        self.assertEqual(2, game.state.stack[-1].x_value)
        self.assertEqual(2, game.state.stack[-1].context["target_schema_override"]["mana_value"])
        self.assertEqual(1, game.state.players["A"].mana_pool["B"])
        again, = self.offers_with_x(game, source)
        self.assertEqual({zero.ref}, set(again["target_schema"]["legal_refs"]))
        self.submit(game, again, zero.ref, 0, pay="manual", payment={"B": 1})
        self.assertEqual([2, 0], [item.x_value for item in game.state.stack])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[zero.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_nonblack_destruction_rechecks_color_value_and_identity_independently_of_source(self):
        self.use_selected_catalog()
        cases = (("Aphotic Wisps", {"B": 1}), ("Mirrorweave", {"C": 2, "W": 2}),
                 ("Cloudshift", {"W": 1}), ("Boomerang", {"U": 2}))
        for index, (name, price) in enumerate(cases):
            with self.subTest(reply=name):
                game = self.playing(61127302 + index)
                source = self.add(game.engine, "Plaguebearer")
                victim = self.add(game.engine, "Grizzly Bears", seat="B")
                model = self.add(game.engine, "Ornithopter", seat="C")
                reply = self.add(game.engine, name, seat="B", zone="hand")
                game.state.players["B"].mana_pool.update(price)
                scenario.prepare_checkpoint(self, game, source, reply, mana={"C": 4, "B": 1})
                identity = victim.logical_object_id
                offer, = self.offers_with_x(game, source)
                self.submit(game, offer, victim.ref, 2)
                target = {"Mirrorweave": model, "Boomerang": source}.get(name, victim)
                self.cast_for(game, "B", reply, [target.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertEqual(name == "Cloudshift", identity != game.state.cards[victim.object_id].logical_object_id)
                if name == "Aphotic Wisps":
                    self.assertIn("B", self.data(game, victim)["colors"])
                elif name == "Mirrorweave":
                    self.assertEqual(0, self.data(game, victim)["mana_value"])
                    self.assertNotIn("B", self.data(game, victim)["colors"])
                elif name == "Boomerang":
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if name == "Boomerang" else "battlefield",
                                 game.state.cards[victim.object_id].zone)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)

    def test_nonblack_destruction_respects_indestructible_and_shield_replacement(self):
        self.use_selected_catalog()
        game = self.playing(61127306)
        source = self.add(game.engine, "Plaguebearer")
        darksteel = self.add(game.engine, "Darksteel Myr", seat="B")
        bear = self.add(game.engine, "Grizzly Bears", seat="C")
        bear.counters["shield"] = 1
        scenario.prepare_checkpoint(self, game, source, darksteel, mana={"C": 10, "B": 2})
        for card, amount in ((darksteel, 3), (bear, 2)):
            offer, = self.offers_with_x(game, source)
            self.submit(game, offer, card.ref, amount, pay="manual", payment={"C": 2 * amount, "B": 1})
            self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertNotIn("shield", game.state.cards[bear.object_id].counters)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_actual_artifact_destruction_binds_exact_x_and_double_x_price(self):
        game = self.playing(61127280)
        source = self.add(game.engine, "Gorilla Shaman")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        creature = self.add(game.engine, "Ornithopter", seat="B")
        expensive = self.add(game.engine, "Darksteel Forge", seat="C")
        hidden = self.add(game.engine, "Sol Ring", seat="C", zone="hand", ref="hidden-shaman-possible-artifact")
        rich = self.add(game.engine, "Strike It Rich", zone="hand")
        scenario.prepare_checkpoint(self, game, source, actor="A", active="A", mana={"C": 4, "R": 1})
        self.cast_for(game, "A", rich)
        self.assertIsNone(self.resolve(game))
        treasure, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        offer, = self.offers_with_x(game, source)
        self.assertEqual(2, offer["cost_summary"]["announced_x_symbols"])
        self.assertEqual({"GENERIC": 1}, offer["cost_summary"]["m"])
        self.assertEqual({treasure.ref: {"minimum": 0, "maximum": 0}, ring.ref: {"minimum": 1, "maximum": 1}},
                         offer["target_schema"]["x_bounds_by_ref"])
        self.assertNotIn(hidden.ref, json.dumps(offer))
        for seat, ref, amount in (("A", ring.ref, 0), ("A", ring.ref, 2), ("A", ring.ref, True),
                                  ("A", creature.ref, 0), ("A", expensive.ref, 9), ("A", hidden.ref, 1),
                                  ("B", ring.ref, 1)):
            self.submit(game, offer, ref, amount, seat=seat, accepted=False)
        self.submit(game, offer, ring.ref, 1, accepted=False, pay="manual", payment={"C": 2})
        self.submit(game, offer, ring.ref, 1, pay="manual", payment={"C": 3})
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertEqual(1, game.state.stack[-1].x_value)
        self.assertEqual(1, game.state.stack[-1].context["target_schema_override"]["mana_value"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[ring.object_id].zone)

        free_x, = self.offers_with_x(game, source)
        self.submit(game, free_x, treasure.ref, 0, pay="manual", payment={"C": 1})
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(card.object_id == treasure.object_id and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_actual_artifact_destruction_revalidates_value_after_a_copy_response(self):
        game = self.playing(61127281)
        source = self.add(game.engine, "Gorilla Shaman")
        mirror = self.add(game.engine, "Mirage Mirror", seat="B")
        model = self.add(game.engine, "Sol Ring", seat="C")
        self.assert_closed(game, source)
        self.assert_closed(game, mirror)
        self.prepare(game, actor="A", active="A", mana={"C": 7})
        game.state.players["B"].mana_pool["C"] = 2
        self.checkpoint(game)
        offer, = self.offers_with_x(game, source)
        self.assertEqual({"minimum": 3, "maximum": 3}, offer["target_schema"]["x_bounds_by_ref"][mirror.ref])
        self.submit(game, offer, mirror.ref, 3, pay="manual", payment={"C": 7})
        self.priority(game, "B")
        rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        response, = (row for row in rows if row["id"].startswith(f"activate:{mirror.ref}:"))
        accepted = game.act("pilot:B", {"action_id": response["id"], "targets": [model.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve_top(game)
        self.assertEqual("Sol Ring", self.data(game, mirror)["name"])
        self.assertEqual(mirror.logical_object_id, game.state.cards[mirror.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[mirror.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.replay(game, load=True)

    def test_artifact_destruction_requires_its_printed_price_and_exact_target(self):
        original = self.db.lookup("Gorilla Shaman", fuzzy=False)
        report, semantics = register_card(self.db, self.registry, original.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [view for view in semantics.programs_for_oracle(original.oracle_id) if view.effects]
        self.assertEqual(2, program.cost_schema["announced_x_symbols"])
        self.assertEqual("equal", program.target_schema["announced_mana_value_limit"]["comparison"])
        for old, new in (("{X}{X}{1}", "{X}{1}"), ("noncreature artifact", "artifact"),
                         ("mana value X.", "mana value X or less."), ("Destroy", "Exile")):
            with self.subTest(new=new):
                modified = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    modified, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
        with patch("quorune.compiler.announced_mana_value_target.announced_activation_mana_value_target_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                original, capability_registry=self.registry, capability_profile="commander_review",
            ).status)

    def test_full_program_retains_both_mana_abilities_and_fails_closed_without_copy_grammar(self):
        original = self.db.lookup(GARDENS, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "The Mycosynth Gardens")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        views = semantics.programs_for_oracle(original.oracle_id)
        self.assertEqual(3, len(views))
        self.assertEqual(2, sum(view.provenance.get("template_id") == "activated-mana-fixed-output-v1" for view in views))
        for old, new in (("{X}, {T}:", "{X}:"), ("nontoken artifact", "artifact"),
                         ("mana value X.", "mana value X or less.")):
            with self.subTest(new=new):
                modified = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    modified, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
        with patch("quorune.compiler.temporary_self_copy_templates.announced_artifact_self_copy_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                original, capability_registry=self.registry, capability_profile="commander_review",
            ).status)
