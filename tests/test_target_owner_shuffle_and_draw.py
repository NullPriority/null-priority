"""The original nonland target keeps its owner through shuffle and draw."""

import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.target_controller_information import target_owner_reference
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


ORIGINAL = "Oblation"


class TargetOwnerShuffleAndDrawTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="target-owner-shuffle-and-draw.sqlite3",
        sources=(
            "target-owner-shuffle-and-draw-cards.json",
            "spell-artifact-enchantment-shuffle.json",
        ),
        deck_name="Target owner shuffle and draw",
    )

    def test_complete_original_keeps_exact_nonland_target_and_two_owner_draws(self):
        binding, semantics = register_card(self.db, self.registry, ORIGINAL)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        record = self.db.lookup(ORIGINAL, fuzzy=False)
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual(("resolve", "stack"), (program.event, program.active_zone))
        expected = direct_permanent_target_spec("target nonland permanent").to_target_schema()
        self.assertEqual(expected, program.target_schema)
        shuffle, draw = program.effects
        self.assertEqual({"op": "shuffle_into_library", "card": "$target.0"}, shuffle)
        self.assertEqual(("draw", target_owner_reference(), 2), (draw["op"], draw["player"], draw["count"]))
        self.assertLessEqual({"resolution.target_owner_information", "target.revalidate_resolution",
                              "zone.draw.library_to_hand"}, set(program.capability_dependencies))
        for parts in (
            {"effects": [shuffle, {**draw, "count": 3}]},
            {"effects": [shuffle, {**draw, "player": "$controller"}]},
            {"effects": [shuffle]},
            {"target_schema": direct_permanent_target_spec("target permanent").to_target_schema()},
        ):
            with self.subTest(parts=parts):
                result = bind_semantic_program_runtime(
                    replace(program, **parts), capability_registry=self.registry, profile="commander_review",
                )
                self.assertFalse(result["strict"], result)
        for text in (
            record.oracle_text.replace("owner", "controller"),
            record.oracle_text.replace("nonland permanent", "permanent"),
            record.oracle_text.replace("two cards", "three cards"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(record, oracle_text=text), capability_registry=self.registry,
            ).status)

    def shuffle_count(self, game, seat):
        return game.state.players[seat].stats.get("shuffle_count", 0)

    def test_standalone_shuffle_requires_the_exact_permanent_filter_and_no_draw(self):
        binding, semantics = register_card(self.db, self.registry, "Deglamer")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        card = self.db.lookup("Deglamer", fuzzy=False)
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(["artifact", "enchantment"], list(program.target_schema["types_any"]))
        self.assertEqual([{"op": "shuffle_into_library", "card": "$target.0"}], list(program.effects))
        for change in ({"target_schema": direct_permanent_target_spec("target nonland permanent").to_target_schema()},
                       {"target_schema": {**program.target_schema, "count": True}},
                       {"event": "permanent.enter.self", "active_zone": "battlefield"}):
            result = bind_semantic_program_runtime(replace(program, **change),
                capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        wrong = replace(card, oracle_text=card.oracle_text.replace("Its owner", "Its controller"))
        self.assertNotEqual("exact", compile_oracle_card(wrong, capability_registry=self.registry).status)

    def test_actual_artifact_or_enchantment_shuffles_only_its_owners_library(self):
        for name, subject in (("Deglamer", "Ornithopter"), ("Unravel the Aether", "Fervor")):
            with self.subTest(name=name):
                game = self.session(70124224)
                source = self.add(game.engine, name, zone="hand")
                target = self.add(game.engine, subject, seat="B")
                invalid = self.add(game.engine, "Runeclaw Bear", seat="C")
                game.engine.change_control(target.object_id, "C")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "G": 1})
                offer = self.action(game, "A", source)
                self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
                self.assertNotIn(invalid.ref, offer["target_schema"]["legal_refs"])
                before = authoritative_state_hash(game.state)
                denied = game.act("pilot:A", {"action_id": offer["id"], "targets": [invalid.ref], "pay": "auto"})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_for(game, "A", source, [target.ref])
                game = self.replay(game, load=True)
                shuffles = {seat: self.shuffle_count(game, seat) for seat in "ABC"}
                hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABC"}
                self.assertIsNone(self.resolve(game))
                self.assertIn(target.object_id, game.state.players["B"].zones["library"])
                shuffles["B"] += 1
                self.assertEqual(shuffles, {seat: self.shuffle_count(game, seat) for seat in "ABC"})
                self.assertEqual(hands, {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABC"})
                self.replay(game, load=True)

    def test_actual_aether_illegal_target_prevents_the_shuffle(self):
        game = self.session(70124225)
        source = self.add(game.engine, "Unravel the Aether", zone="hand")
        target = self.add(game.engine, "Ornithopter", seat="B")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(game, mana={"C": 1, "G": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source, [target.ref])
        self.cast_for(game, "B", removal, [target.ref])
        self.resolve_top(game)
        before = self.shuffle_count(game, "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual(before, self.shuffle_count(game, "B"))
        self.replay(game, load=True)

    def test_actual_aether_shuffles_even_when_the_token_ceases_to_exist(self):
        game = self.session(70124226)
        source = self.add(game.engine, "Unravel the Aether", zone="hand")
        producer = self.add(game.engine, "Servo Exhibition", zone="hand")
        scenario.prepare_checkpoint(self, game, producer, mana={"C": 2, "W": 1, "G": 1})
        self.cast_for(game, "A", producer, reserve={"C": 1, "G": 1})
        self.resolve_top(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        before = self.shuffle_count(game, "A")
        self.cast_for(game, "A", source, [tokens[0].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, self.shuffle_count(game, "A"))
        self.assertNotIn(tokens[0].object_id, game.state.players["A"].zones["library"])
        self.assertEqual("battlefield", game.state.cards[tokens[1].object_id].zone)
        self.replay(game, load=True)

    def test_actual_stolen_permanent_is_shuffled_before_its_owner_draws_from_the_short_library(self):
        game = self.session(70124221)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        target = self.add(game.engine, "Runeclaw Bear", seat="B", ref="oblation-stolen-target")
        land = self.add(game.engine, "Island", seat="B", ref="oblation-excluded-land")
        for object_id in tuple(game.state.players["B"].zones["library"][:-1]):
            game.engine.move_card(object_id, "exile", log=False, semantic_events=False)
        for card in (source, steal):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "R": 1, "W": 1})

        self.cast_for(game, "A", steal, [target.ref], reserve={"C": 2, "W": 1})
        self.resolve_top(game)
        live = game.state.cards[target.object_id]
        self.assertEqual(("B", "A"), (live.owner, live.controller))
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.assertNotIn(land.ref, offer["target_schema"]["legal_refs"])
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [land.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        a_hand, b_hand = (len(game.state.players[seat].zones["hand"]) for seat in ("A", "B"))
        a_shuffle, b_shuffle = (self.shuffle_count(game, seat) for seat in ("A", "B"))
        self.assertEqual(1, len(game.state.players["B"].zones["library"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertIn(target.object_id, game.state.players["B"].zones["hand"])
        self.assertEqual((a_hand, b_hand + 2),
                         tuple(len(game.state.players[seat].zones["hand"]) for seat in ("A", "B")))
        self.assertEqual((a_shuffle, b_shuffle + 1), tuple(self.shuffle_count(game, seat) for seat in ("A", "B")))
        self.assertEqual([], game.state.players["B"].zones["library"])
        self.replay(game, load=True)

    def test_actual_commander_replacement_preserves_the_owners_shuffle_and_draw_after_load(self):
        game = self.session(70124222)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        commander_id, = game.state.players["B"].zones["command"]
        commander = game.state.cards[commander_id]
        self.assert_closed(game, source)
        self.prepare(game, active="B", actor="B", mana={"W": 1})
        game.state.players["A"].mana_pool.update({"C": 2, "W": 1})
        self.checkpoint(game)
        self.cast(game, "B", commander)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[commander_id].zone)
        self.cast_for(game, "A", source, [commander.ref])

        before_hand = len(game.state.players["B"].zones["hand"])
        before_library = len(game.state.players["B"].zones["library"])
        before_shuffle = self.shuffle_count(game, "B")
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual(before_shuffle, self.shuffle_count(game, "B"))
        self.assertEqual(before_hand, len(game.state.players["B"].zones["hand"]))
        rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        option, = [row["id"] for row in rows
                    if "commander" in (row["id"] + row.get("label", "")).casefold()
                    and not row["id"].startswith("decline:")]
        command = {"action_id": "choose", "replacement": option}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("command", game.state.cards[commander_id].zone)
        self.assertEqual(before_shuffle + 1, self.shuffle_count(game, "B"))
        self.assertEqual(before_hand + 2, len(game.state.players["B"].zones["hand"]))
        self.assertEqual(before_library - 2, len(game.state.players["B"].zones["library"]))
        self.replay(game, load=True)

    def test_actual_bounce_of_the_only_target_prevents_both_shuffle_and_draw(self):
        game = self.session(70124223)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        target = self.add(game.engine, "Runeclaw Bear", seat="B")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for card in (source, removal):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source, [target.ref])
        self.cast_for(game, "B", removal, [target.ref])
        self.resolve_top(game)

        before = {seat: (tuple(game.state.players[seat].zones["library"]), self.shuffle_count(game, seat),
                         len(game.state.players[seat].zones["hand"])) for seat in ("A", "B")}
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual(before, {seat: (tuple(game.state.players[seat].zones["library"]),
                                       self.shuffle_count(game, seat),
                                       len(game.state.players[seat].zones["hand"])) for seat in ("A", "B")})
        self.replay(game, load=True)


class ActivatedOwnerShuffleTests(InheritedNativeFixture, unittest.TestCase):
    # CR 601.2c, 602.2 and 608.2b. Recheck control on the announced object.
    # The owner still shuffles if a successful move is replaced or a token disappears.
    LIBRARY = "Living Library"
    PAWNSHOP = "Rishadan Pawnshop"
    FIXTURE = {
        "schema_version": 1,
        "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
        "cards": [
            {
                "oracle_id": "81f022a7-fd19-4340-b8a0-6b11ab3e9d91", "name": "Living Library",
                "mana_cost": "{2}", "type_line": "Artifact Creature \u2014 Book Illusion",
                "oracle_text": (
                    "{6}, Sacrifice this creature: Choose target creature or planeswalker an opponent "
                    "controls. Its owner shuffles it into their library."
                ),
                "power": "0", "toughness": "4", "loyalty": None, "defense": None, "layout": "normal",
                "released_at": "2026-10-02", "colors": [], "color_identity": [], "keywords": [],
                "produced_mana": [],
                "legalities": {
                    "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                    "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
                    "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                    "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "legal",
                    "predh": "not_legal", "premodern": "not_legal", "standard": "legal",
                    "standardbrawl": "legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
                },
                "faces": [], "cmc": 2.0,
            },
            {
                "oracle_id": "9eef1d16-4405-40e0-8b8b-008e08aac4ac", "name": "Rishadan Pawnshop",
                "mana_cost": "{2}", "type_line": "Artifact",
                "oracle_text": (
                    "{2}, {T}: Shuffle target nontoken permanent you control into its owner's library."
                ),
                "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
                "released_at": "1999-10-04", "colors": [], "color_identity": [], "keywords": [],
                "produced_mana": [],
                "legalities": {
                    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                    "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                    "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                    "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                    "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                    "pioneer": "not_legal", "predh": "legal", "premodern": "legal", "standard": "not_legal",
                    "standardbrawl": "not_legal", "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
                },
                "faces": [], "cmc": 2.0,
            },
        ],
        "rulings": [],
    }

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        import tempfile
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        originals = folder / "activated-owner-shuffle.json"
        originals.write_text(json.dumps(cls.FIXTURE), encoding="utf-8")
        path = folder / "activated-owner-shuffle.sqlite3"
        build_fixture_database([
            originals,
            write_fixture_card_subset(fixtures, folder, "bound-effect-program-cards.json",
                                      {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body", "Unsummon", "Forest"}),
            write_fixture_card_subset(fixtures, folder, "public-history-query-cards.json",
                                      {"Island", "Plains", "Cloudshift"}),
            write_fixture_card_subset(fixtures, folder, "activation-result-views-cards.json", {"Mountain"}),
            write_fixture_card_subset(fixtures, folder, "spell-artifact-enchantment-shuffle.json", {"Servo Exhibition", "Deglamer", "Ornithopter"}),
            write_fixture_card_subset(fixtures, folder, "target-owner-shuffle-and-draw-cards.json", {ORIGINAL}),
            write_fixture_card_subset(fixtures, folder, "psychic-surgery-cards.json", {"Psychic Surgery"}),
            write_fixture_card_subset(fixtures, folder, "announced-target-creature-control-cards.json",
                                      {"Act of Aggression"}),
            write_fixture_card_subset(fixtures, folder, "public-condition-self-replacement-cards.json",
                                      {"Generic Public Replacement Chandra"}),
        ], path)
        finish_bound_native_database(cls, path, deck_name="Activated owner shuffles")

    def test_exact_targets_prices_and_catalog_are_distinct_from_shuffle_and_draw(self):
        from quorune.rules.target_recipient_results import target_recipient_result_node_capabilities

        bound, cards = register_card(self.db, self.registry, ORIGINAL)
        self.assertTrue(bound["strict_capability_ready"], bound)
        oblation, = cards.programs_for_oracle(self.db.lookup(ORIGINAL).oracle_id)
        card = self.db.lookup(self.LIBRARY, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(card.oracle_text), card.oracle_text), (node.span.start, node.span.end, node.text))
        binding, semantics = register_card(self.db, self.registry, self.LIBRARY)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(("activate", "battlefield"), (program.event, program.active_zone))
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                  "types_any": ["creature", "planeswalker"], "controller_relation": "opponent"}
        self.assertEqual(schema, program.target_schema)
        self.assertEqual({"GENERIC": 6}, {k: v for k, v in program.cost_schema["mana"].items() if v})
        self.assertFalse(program.cost_schema["tap_source"])
        self.assertTrue(program.cost_schema["sacrifice_source"])
        move, = program.effects
        self.assertEqual({"op": "shuffle_into_library", "card": "$target.0"}, move)
        self.assertLessEqual({"zone.single_owner_move.fixed_destination", "target.revalidate_resolution",
                              "activation.source_zone_change.fixed"}, set(program.capability_dependencies))
        self.assertNotIn("zone.draw.library_to_hand", program.capability_dependencies)
        self.assertFalse(target_recipient_result_node_capabilities(
            effects=oblation.effects, target_schema=schema, mechanic_ids=oblation.coverage,
        ))
        self.assertFalse(bind_semantic_program_runtime(
            replace(oblation, target_schema=schema), capability_registry=self.registry, profile="commander_review",
        )["strict"])
        cost = {**program.cost_schema, "mana": {**program.cost_schema["mana"], "GENERIC": 1}}
        for mutation in (
            {"handlers": ()}, {"cost_schema": cost}, {"active_zone": "graveyard"},
            {"effects": [move, oblation.effects[1]]},
            {"target_schema": {**schema, "count": True}},
            {"target_schema": {**schema, "controller_relation": "any"}},
            {"target_schema": direct_permanent_target_spec("target creature").to_target_schema()},
            {"target_schema": direct_permanent_target_spec("target nontoken permanent you control").to_target_schema()},
        ):
            with self.subTest(mutation=mutation):
                rejected = bind_semantic_program_runtime(
                    replace(program, **mutation), capability_registry=self.registry, profile="commander_review",
                )
                self.assertFalse(rejected["strict"], (mutation, rejected))

    def test_raw_activation_requires_each_price_target_and_move_authority_with_recomputed_closure(self):
        profile = "commander_review"
        report, semantics = register_card(self.db, self.registry, self.LIBRARY)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = semantics.programs_for_oracle(report["oracle_id"])
        expected = {
            "activation.source_zone_change.fixed", "target.permanent.characteristic_predicate",
            "target.revalidate_resolution", "zone.single_owner_move.fixed_destination",
        }
        original = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(original["strict"], original["blockers"])
        self.assertEqual(sorted(expected), original["declared_capabilities"])
        self.assertEqual(sorted(expected), original["required_registered_capabilities"])
        for missing in sorted(expected):
            with self.subTest(missing=missing):
                remaining = tuple(cap for cap in program.capability_dependencies if cap != missing)
                closure = self.registry.closure(remaining, profile=profile).to_dict()
                self.assertTrue(closure["trusted"], closure)
                stripped = replace(program, capability_dependencies=remaining, capability_closure=closure)
                rejected = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
                self.assertFalse(rejected["strict"], rejected)
                self.assertEqual(sorted(expected - {missing}), rejected["declared_capabilities"])
                self.assertEqual(sorted(expected), rejected["required_registered_capabilities"])
                self.assertEqual([f"capability:undeclared_runtime_dependency:{missing}"], rejected["blockers"])

    def test_other_recipients_and_imperative_shuffles_do_not_borrow_owner_authority(self):
        card = self.db.lookup(self.LIBRARY)
        for old, new in (
            ("Its owner", "Its controller"),
            ("an opponent controls", "you control"),
            ("target creature or planeswalker", "target permanent"),
        ):
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(ir.material_residuals)
        # A borrowed permanent's library owner need not be the player instructed to shuffle.
        pawnshop = self.db.lookup(self.PAWNSHOP)
        ir = compile_oracle_card(pawnshop, capability_registry=self.registry, capability_profile="commander_review")
        self.assertFalse(any(effect.get("op") == "shuffle_into_library"
                             for node in ir.faces[0].nodes for effect in node.effects))

    def session(self, seed):
        game = super().session(seed)
        self.add(game.engine, "Generic Bound Body", seat="D", zone="hand", ref="shuffle-private-control")
        return game

    def lands(self, game, seat, count, name="Plains"):
        return [self.add(game.engine, name, seat=seat, ref=f"mana-{seat}-{i}") for i in range(count)]

    def offer(self, game, seat, source):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")]
        return row

    def activate(self, game, seat, source, target, *, excluded=()):
        offer = self.offer(game, seat, source)
        legal = offer["target_schema"]["legal_refs"]
        self.assertIn(target.ref, legal)
        command = {"action_id": offer["id"], "pay": "auto", "targets": [target.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {
            **command, "pay": "manual", "payment": {"C": 5},
        })
        for invalid in excluded:
            self.assertNotIn(invalid.ref, legal)
            assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {**command, "targets": [invalid.ref]})
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        item, = game.state.stack
        self.assertEqual([target.ref], item.targets)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)

    def reloaded(self, game):
        expected = authoritative_state_hash(game.state)
        resumed = self.replay(game, load=True)
        self.assertEqual(expected, authoritative_state_hash(resumed.state))
        private = "shuffle-private-control"
        self.assertIn(private, json.dumps(resumed.packet("pilot:D", full=True)))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private, json.dumps(resumed.packet(viewer, full=True)))
        return resumed

    def shuffles(self, game):
        return {seat: game.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}

    def resolve_only_shuffle(self, game, owner):
        expected = self.shuffles(game)
        expected[owner] += 1
        hands = {seat: tuple(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        game = self.reloaded(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(expected, self.shuffles(game))
        self.assertEqual(hands, {seat: tuple(game.state.players[seat].zones["hand"]) for seat in "ABCD"})
        return self.reloaded(game)

    def test_stolen_creatures_and_planeswalkers_move_to_their_physical_owners_library(self):
        for index, subject in enumerate(("Generic Bound Body", "Generic Public Replacement Chandra")):
            with self.subTest(subject=subject):
                game = self.session(70124300 + index)
                source = self.add(game.engine, self.LIBRARY)
                target = self.add(game.engine, subject, seat="B", ref="borrowed")
                if index:
                    target.counters["loyalty"] = 4
                game.engine.change_control(target.object_id, "C", reason="Separate owner from controller")
                invalid = self.add(game.engine, "Plains", seat="B", ref="opposing-land")
                mana = self.lands(game, "A", 6)
                scenario.prepare_checkpoint(self, game, source)
                current = game.state.cards[target.object_id]
                self.assertEqual(("B", "C"), (current.owner, current.controller))
                original = current.logical_object_id
                self.activate(game, "A", source, current, excluded=(invalid, source))
                self.assertTrue(all(game.state.cards[land.object_id].tapped for land in mana))
                game = self.resolve_only_shuffle(game, "B")
                moved = game.state.cards[target.object_id]
                self.assertEqual(("B", "library"), (moved.owner, moved.zone))
                self.assertNotEqual(original, moved.logical_object_id)
                self.assertIn(target.object_id, game.state.players["B"].zones["library"])
                self.assertNotIn(target.object_id, game.state.players["C"].zones["library"])

    def test_psychic_surgery_observes_the_same_owner_for_the_activation_and_deglamer(self):
        for index, name in enumerate((self.LIBRARY, "Deglamer")):
            with self.subTest(name=name):
                game = self.session(70124305 + index)
                observer = self.add(game.engine, "Psychic Surgery")
                target = self.add(game.engine, "Ornithopter", seat="B", ref="borrowed-thopter")
                game.engine.change_control(target.object_id, "C", reason="Separate owner from controller")
                source = self.add(game.engine, name, zone="hand")
                self.lands(game, "A", 8 if name == self.LIBRARY else 2, "Forest")
                scenario.prepare_checkpoint(self, game, observer, source)
                before = self.shuffles(game)
                if name == self.LIBRARY:
                    self.cast_for(game, "A", source)
                    self.resolve_top(game)
                    self.activate(game, "A", game.state.cards[source.object_id], game.state.cards[target.object_id])
                else:
                    self.cast_for(game, "A", source, [target.ref])
                game = self.reloaded(game)
                self.resolve_top(game)
                before["B"] += 1
                self.assertEqual(before, self.shuffles(game))
                self.assertIn(target.object_id, game.state.players["B"].zones["library"])
                trigger, = game.state.stack
                self.assertEqual((observer.object_id, "B", before["B"]),
                                 (trigger.source_object_id, trigger.context["player"], trigger.context["shuffle_count"]))
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                command = {"action_id": "choose", "choice": "decline"}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                game = self.reloaded(game)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertIsNone(self.resolve(game))
                self.reloaded(game)

    def test_opposing_creature_token_disappears_but_its_owner_still_shuffles(self):
        game = self.session(70124311)
        library = self.add(game.engine, self.LIBRARY, seat="B")
        producer = self.add(game.engine, "Servo Exhibition", zone="hand")
        self.lands(game, "A", 2)
        self.lands(game, "B", 6)
        scenario.prepare_checkpoint(self, game, library, producer)
        self.cast_for(game, "A", producer)
        self.assertIsNone(self.resolve(game))
        target, other = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.activate(game, "B", library, target, excluded=(library,))
        game = self.resolve_only_shuffle(game, "A")
        self.assertNotIn(target.object_id, game.state.players["A"].zones["library"])
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)

    def test_departure_reentry_and_control_change_cancel_the_only_target_without_refund(self):
        for index, response in enumerate(("Cloudshift", "Unsummon", "Act of Aggression")):
            with self.subTest(response=response):
                game = self.session(70124320 + index)
                source = self.add(game.engine, self.LIBRARY)
                target = self.add(game.engine, "Generic Bound Body", seat="B")
                theft = response == "Act of Aggression"
                response_seat = "A" if theft else "B"
                reply = self.add(game.engine, response, seat=response_seat, zone="hand")
                self.lands(game, "A", 11 if theft else 6, "Mountain")
                if not theft:
                    self.lands(game, "B", 1, "Island" if response == "Unsummon" else "Plains")
                scenario.prepare_checkpoint(self, game, source, reply)
                original = target.logical_object_id
                self.activate(game, "A", source, target)
                if theft:
                    self.priority(game, "A")
                    action = self.action(game, "A", reply)
                    mana_only, = [option for option in action["cost_options"] if not option.get("additional_life")]
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": action["id"], "targets": [target.ref], "cost_option": mana_only["id"], "pay": "auto",
                    })
                else:
                    self.cast_for(game, response_seat, reply, [target.ref])
                self.resolve_top(game)
                live = game.state.cards[target.object_id]
                if theft:
                    self.assertEqual(("A", original), (live.controller, live.logical_object_id))
                else:
                    self.assertNotEqual(original, live.logical_object_id)
                before = self.shuffles(game)
                game = self.reloaded(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before, self.shuffles(game))
                self.assertEqual("hand" if response == "Unsummon" else "battlefield", game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.reloaded(game)

    def test_commander_replacement_still_shuffles_its_owners_library_once(self):
        game = self.session(70124330)
        source = self.add(game.engine, self.LIBRARY)
        self.lands(game, "A", 6)
        self.lands(game, "B", 1)
        commander_id, = game.state.players["B"].zones["command"]
        scenario.prepare_checkpoint(self, game, source, active="B", actor="B")
        self.cast_for(game, "B", game.state.cards[commander_id])
        self.resolve_top(game)
        self.activate(game, "A", source, game.state.cards[commander_id])
        before = self.shuffles(game)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual(before, self.shuffles(game))
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in options if not row["id"].startswith("decline:")
                     and "commander" in (row["id"] + row.get("label", "")).casefold()]
        command = {"action_id": "choose", "replacement": selected}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        game = self.reloaded(game)
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertIsNone(self.resolve(game))
        before["B"] += 1
        self.assertEqual(before, self.shuffles(game))
        self.assertEqual("command", game.state.cards[commander_id].zone)
        self.reloaded(game)
