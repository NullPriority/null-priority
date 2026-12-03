"""Native loyalty activation, save and replay witnesses for the original Ral."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.impulse_access import current_temporary_play_permission
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.next_spell_costs import matching_next_spell_cost_reductions
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.loyalty_spell_results import CAPABILITY, HAND_COUNT_COUNTERS_CAPABILITY
from scripts.build_test_database import build_fixture_database


NAME = "Ral, Monsoon Mage // Ral, Leyline Prodigy"


class FixedLoyaltySpellResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        directory = ROOT / "tests" / "fixtures"
        sources = [
            directory / "cast-optional-coin-transform-cards.json",
            directory / "bound-effect-program-cards.json",
            directory / "jace-theorist-hand-count-cards.json",
            directory / "colorless-nonland-exile-cast-cards.json",
        ]
        additional = {
            "bounded-hand-cast-cards.json": {
                "Wind Drake", "Cyclonic Rift", "Brazen Borrower // Petty Theft", "Plains",
            },
            "next-personal-turn-protection-cards.json": {"Revitalize", "Lightning Bolt", "Isamaru, Hound of Konda"},
            "cast-spell-mana-value-cards.json": {"Blaze"},
            "void-counter-play-cards.json": {"Bone Splinters"},
            "enchanted-player-static-cards.json": {"Walking Ballista"},
            "ability-source-counter-cards.json": {"Sol Ring"},
            "prototype-cards.json": {"Combat Thresher"},
            "permanent-additional-costs.json": {"Lesser Masticore"},
            "multikicker-entry-counter-cards.json": {"Everflowing Chalice"},
            "all-player-turn-rule-cards.json": {"Pull from Eternity"},
            "ability-label-composition-cards.json": {"Tormod's Crypt"},
        }
        for fixture, names in additional.items():
            data = json.loads((directory / fixture).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", []) if row["oracle_id"] in ids]
            path = scratch / fixture
            path.write_text(json.dumps(data), encoding="utf-8")
            sources.append(path)
        database = scratch / "loyalty.sqlite3"
        build_fixture_database(sources, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Fixed loyalty", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def source(self, game, loyalty):
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, NAME)
        source.active_face = "Ral, Leyline Prodigy"
        source.counters["loyalty"] = loyalty
        self.assert_closed(game, source)
        return source

    def actions(self, game, seat="A"):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def reject(self, game, command, seat="A"):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def activate_index(self, game, source, index, **choices):
        from quorune.semantic_runtime.activated_abilities import activated_abilities_from_descriptors

        programs = game.engine.semantics.runtime_handler_programs_for_oracle(source.oracle_id,
            active_zone="battlefield", event="activate")
        abilities = [ability for program in programs for ability in activated_abilities_from_descriptors(program.handlers)]
        ability, = [ability for ability in abilities if ability.loyalty_delta == index]
        prefix = f"activate:{source.ref}:{ability.ability_id}"
        offered, = [row for row in self.actions(game) if row["id"] == prefix]
        result = game.act("pilot:A", {"action_id": offered["id"], "pay": "auto", **choices})
        self.assertTrue(result.ok, result.summary)
        return offered

    def next_turn(self, game, seat):
        start = game.state.turn_sequence
        for _ in range(len(game.state.players) + 1):
            self.until(game, lambda current: (current.state.turn_sequence > start and current.state.active_player == seat)
                       or current.state.pending_decision.kind == "cleanup.discard")
            if game.state.turn_sequence > start and game.state.active_player == seat:
                return
            principal = game.pending_principals()[0]
            context = game.packet(principal, full=True)["decision"]["ctx"]
            cards = [row["id"] for row in context["hand"][:context["count"]]]
            result = game.act(principal, {"action_id": "discard", "cards": cards})
            self.assertTrue(result.ok, result.summary)
        self.fail(f"The next turn for {seat} did not begin")

    def test_jace_theorist_requires_the_ordered_hand_count_result(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup("The Theorist, Jace Beleren", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report)
        loyalty, = [program for program in semantics.programs_for_oracle(record.oracle_id)
                    if HAND_COUNT_COUNTERS_CAPABILITY in program.capability_dependencies]
        self.assertIsNone(loyalty.target_schema)
        self.assertEqual(-6, loyalty.cost_schema["loyalty_delta"])
        changed = replace(loyalty, effects=tuple(reversed(loyalty.effects)))
        self.assertFalse(bind_semantic_program_runtime(
            changed, capability_registry=self.registry, profile="commander_review",
        )["strict"])

    def test_jace_theorist_full_instruction_is_material_without_the_exact_owner(self):
        record = self.db.lookup("The Theorist, Jace Beleren", fuzzy=False)
        with patch("quorune.compiler.activation_paid_sacrifice_results.fixed_loyalty_spell_result",
                   return_value=None):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertTrue(ir.material_residuals)

    def test_jace_theorist_draws_before_counting_the_actual_private_hand(self):
        for limited in (False, True):
            with self.subTest(limited=limited):
                game = self.session(181010 + limited)
                game.state.config.semantic_policy = "trusted_only"
                jace = self.add(game.engine, "The Theorist, Jace Beleren")
                jace.counters["loyalty"] = 6
                creature = self.add(game.engine, "Grizzly Bears", ref="jace-own-creature")
                creature.counters["+1/+1"] = 1
                borrowed = self.add(game.engine, "Wind Drake", seat="B", ref="jace-borrowed")
                game.engine.change_control(borrowed.object_id, "A", reason="Fixture gives A control before activation")
                other = self.add(game.engine, "Grizzly Bears", seat="D", ref="jace-other-creature")
                artifact = self.add(game.engine, "Sol Ring", ref="jace-noncreature")
                if limited:
                    narset = self.add(game.engine, "Narset, Parter of Veils", seat="B")
                    narset.counters["loyalty"] = 5
                    self.assert_closed(game, narset)
                self.assert_closed(game, jace)
                self.prepare(game)
                self.checkpoint(game)
                before = len(game.state.players["A"].zones["hand"])
                draws = 1 if limited else 3
                top = tuple(game.state.players["A"].zones["library"][-draws:])
                self.activate_index(game, jace, -6)
                self.assertEqual("graveyard", game.state.cards[jace.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                hand = game.state.players["A"].zones["hand"]
                self.assertEqual(before + draws, len(hand))
                self.assertTrue(set(top).issubset(hand))
                self.assertEqual(len(hand) + 1, game.state.cards[creature.object_id].counters["+1/+1"])
                self.assertEqual(len(hand), game.state.cards[borrowed.object_id].counters["+1/+1"])
                for untouched in (other, artifact):
                    self.assertNotIn("+1/+1", game.state.cards[untouched.object_id].counters)
                for audience in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(audience, full=True))
                    self.assertTrue(all(json.dumps(game.state.cards[oid].ref) not in packet for oid in top))
                self.replay(game, load=True)

    def test_positive_cost_persists_after_source_departure_through_an_opponent_turn(self):
        game = self.session(576728011)
        source = self.source(game, 2)
        reply = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        casts = [self.add(game.engine, "Revitalize", zone="hand", ref=f"loyalty-instant-{i}") for i in range(2)]
        creature = self.add(game.engine, "Grizzly Bears", zone="hand")
        for i in range(2):
            self.add(game.engine, "Plains", ref=f"loyalty-plains-{i}")
        self.prepare(game)
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.activate_index(game, source, 1)
        self.cast_for(game, "B", reply, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        first, = [value for value in game.state.continuous_effects if isinstance(value, ResolvedNextSpellCostReduction)]
        self.assertEqual((3, "A"), (first.schema_version, first.expires_on_next_turn_of))
        self.assertEqual((), matching_next_spell_cost_reductions(game.engine, "A", creature))
        self.assertEqual((), matching_next_spell_cost_reductions(game.engine, "B", casts[0]))
        self.cast_for(game, "A", casts[0])
        self.assertIsNone(self.resolve(game))
        self.next_turn(game, "B")
        game = self.replay(game, load=True)
        self.assertEqual((first,), matching_next_spell_cost_reductions(game.engine, "A", casts[1]))
        self.cast_for(game, "A", casts[1])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(46, game.state.players["A"].life)
        self.next_turn(game, "A")
        self.assertNotIn(first, game.state.continuous_effects)
        self.replay(game, load=True)

    def test_damage_retains_announced_shares_and_checks_the_other_blue_permanent_afterward(self):
        for i, mode in enumerate(("split", "no targets left", "source only")):
            with self.subTest(mode=mode):
                game = self.session(576728021 + i)
                source = self.source(game, 5)
                self.add(game.engine, "Wind Drake", seat="C", ref="other-player-blue")
                if mode != "source only":
                    self.add(game.engine, "Wind Drake")
                victim = self.add(game.engine, "Grizzly Bears", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.prepare(game)
                game.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(game)
                before = len(game.state.players["A"].zones["hand"])
                next_draw = game.state.players["A"].zones["library"][-1]
                targets = {"split": [victim.ref, "D"], "no targets left": [victim.ref], "source only": ["D"]}[mode]
                shares = {"split": {victim.ref: 1, "D": 1},
                          "no targets left": {victim.ref: 2}, "source only": {"D": 2}}[mode]
                self.activate_index(game, source, -2, targets=targets, damage_allocation=shares)
                self.assertEqual(list(shares.values()), game.state.stack[-1].context[ANNOUNCED_DAMAGE_CONTEXT]["shares"])
                if mode != "source only":
                    self.cast_for(game, "B", bounce, [victim.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({"split": 39, "no targets left": 40, "source only": 38}[mode], game.state.players["D"].life)
                self.assertEqual(before + (mode == "split"), len(game.state.players["A"].zones["hand"]))
                if mode == "split":
                    self.assertIn(next_draw, game.state.players["A"].zones["hand"])
                    drawn = game.state.cards[next_draw]
                    self.assertNotIn(drawn.ref, json.dumps(game.packet("pilot:C", full=True)))
                self.replay(game, load=True)

    def test_ultimate_uses_exact_top_set_selected_face_normal_timing_and_costs(self):
        game = self.session(576728031)
        source = self.source(game, 9)
        payment = self.add(game.engine, "Grizzly Bears", ref="loyalty-splinters-payment")
        targets = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"loyalty-target-{i}") for i in range(3)]
        names = ("Plains", "Revitalize", "Wind Drake", "Grizzly Bears", "Bone Splinters",
                 "Cyclonic Rift", "Brazen Borrower // Petty Theft", "Blaze")
        below = self.add(game.engine, "Unsummon", zone="library")
        top = [self.add(game.engine, name, zone="library", ref=f"loyalty-top-{i}") for i, name in enumerate(names)]
        self.prepare(game, mana={"C": 8, "R": 1, "U": 2})
        self.checkpoint(game)
        self.activate_index(game, source, -8)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[below.object_id].zone)
        current = {name: game.state.cards[card.object_id] for name, card in zip(names, top, strict=True)}
        self.assertTrue(all(card.zone == "exile" and not card.face_down for card in current.values()))
        rows = self.actions(game)
        self.assertFalse(any(row.get("card") in {current[name].ref for name in names[0:1] + names[2:4]}
                             for row in rows))
        adventure, = [row for row in rows if row.get("card") == current[names[6]].ref]
        self.assertEqual("Petty Theft", adventure["face"])
        def spell(name):
            ref = game.state.cards[current[name].object_id].ref
            row, = [entry for entry in self.actions(game) if entry.get("card") == ref]
            self.assertEqual(["without_mana_cost"], [value["id"] for value in row["cost_options"]])
            return {"action_id": row["id"], "cost_option": "without_mana_cost", "pay": "auto"}
        self.reject(game, {"action_id": f"cast:{current[names[6]].ref}", "face": "Brazen Borrower", "pay": "auto"})
        blaze = {**spell("Blaze"), "targets": ["D"]}
        self.reject(game, {**blaze, "x": 1})
        result = game.act("pilot:A", {**blaze, "x": 0})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["D"].life)
        rift = {**spell("Cyclonic Rift"), "targets": [targets[0].ref]}
        self.reject(game, {**rift, "cost_option": "overload", "targets": []})
        result = game.act("pilot:A", rift)
        self.assertTrue(result.ok, result.summary)
        pending = self.actions(game)
        self.assertFalse(any(row.get("card") == current["Bone Splinters"].ref for row in pending))
        self.assertIsNone(self.resolve(game))
        splinters = {**spell("Bone Splinters"), "targets": [targets[1].ref]}
        self.reject(game, splinters)
        result = game.act("pilot:A", {**splinters, "sacrifice_cards": [payment.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[payment.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[targets[1].object_id].zone)
        grant_incarnation = current[names[6]].logical_object_id
        result = game.act("pilot:A", {"action_id": adventure["id"], "face": "Petty Theft",
                                      "cost_option": "without_mana_cost", "targets": [targets[2].ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        card = game.state.cards[current[names[6]].object_id]
        self.assertNotEqual(grant_incarnation, card.logical_object_id)
        self.assertEqual("hand", game.state.cards[targets[2].object_id].zone)
        self.assertEqual("exile", card.zone)
        self.assertIsNone(current_temporary_play_permission(game.state, "A", card))
        borrowed, = [row for row in self.actions(game) if row.get("card") == card.ref]
        self.assertEqual("Brazen Borrower", borrowed["face"])
        cost, = borrowed["cost_options"]
        self.assertEqual((1, 2), (cost["requirements"]["GENERIC"], cost["requirements"]["U"]))
        game = self.replay(game, load=True)
        spell("Revitalize")
        self.next_turn(game, "B")
        expiring = game.state.cards[current["Revitalize"].object_id]
        self.assertIsNone(current_temporary_play_permission(game.state, "A", expiring))
        self.assertFalse(any(row.get("card") == expiring.ref for row in self.actions(game)))
        self.replay(game, load=True)

    def test_colorless_nonland_search_has_closed_activation_and_search_scope(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.library_search_model import COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY
        from quorune.replacement.immutable import thaw_value
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup("Ugin, Eye of the Storms", fuzzy=False)
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual([1, 2, 3, 4, 5], [node.span.line for node in ir.faces[0].nodes])
        with patch("quorune.compiler.activation_paid_sacrifice_results.fixed_loyalty_spell_result", return_value=None):
            self.assertTrue(compile_oracle_card(record, **args).material_residuals)
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        ultimate, = (program for program in semantics.programs_for_oracle(record.oracle_id)
                     if COLORLESS_NONLAND_EXILE_SEARCH_CAPABILITY in program.capability_dependencies)
        body, = thaw_value(ultimate.effects)
        self.assertIsNone(ultimate.target_schema)
        for changed in (
            replace(ultimate, effects=({**body, "destination": "hand"},)),
            replace(ultimate, effects=({**body, "selector": {"predicate": "colorless"}},)),
            replace(ultimate, effects=({**body, "shuffle_after": False},)),
            replace(ultimate, cost_schema={**ultimate.cost_schema, "loyalty_delta": -10}),
        ):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)

    def _search_ugin(self, game, source):
        self.assertEqual(11, source.counters["loyalty"])
        self.assert_closed(game, source)
        self.checkpoint(game)
        self.activate_index(game, source, -11)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        pending = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
        return game.packet("pilot:A", full=True)["decision"]["ctx"]

    def test_actual_ugin_choosing_zero_still_shuffles_and_replays(self):
        game = self.session(576728102)
        source = self.add(game.engine, "Ugin, Eye of the Storms")
        source.counters["loyalty"] = 11
        card = self.add(game.engine, "Sol Ring", zone="library")
        self.prepare(game)
        self._search_ugin(game, source)
        before = sum(event.code == "library.shuffle" for event in game.state.events)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": []})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before + 1, sum(event.code == "library.shuffle" for event in game.state.events))
        self.assertEqual("library", game.state.cards[card.object_id].zone)
        self.assertIsNone(current_temporary_play_permission(game.state, "A", game.state.cards[card.object_id]))
        self.replay(game, load=True)

    def test_actual_ugin_exile_grants_keep_identity_and_exact_free_price(self):
        game = self.session(576728103)
        source = self.add(game.engine, "Ugin, Eye of the Storms")
        source.counters["loyalty"] = 11
        ballista = self.add(game.engine, "Walking Ballista", zone="library")
        prototype = self.add(game.engine, "Combat Thresher", zone="library")
        chalice = self.add(game.engine, "Everflowing Chalice", zone="library")
        masticore = self.add(game.engine, "Lesser Masticore", zone="library")
        moved_again = self.add(game.engine, "Sol Ring", zone="library", ref="ugin-reexile")
        expires = self.add(game.engine, "Sol Ring", zone="library", ref="ugin-expires")
        other = self.add(game.engine, "Sol Ring", zone="exile", ref="ugin-unrelated-exile")
        colored = self.add(game.engine, "Grizzly Bears", zone="library")
        land = self.add(game.engine, "Generic Bound Plains", zone="library")
        price = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="ugin-discard-price")
        pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
        crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
        chosen = (ballista, prototype, chalice, masticore, moved_again, expires)
        for card in (*chosen, pull, crypt):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 1})
        game.state.players["B"].mana_pool["W"] = 1
        ctx = self._search_ugin(game, source)
        options = {row["id"] for row in ctx["search_cards"]}
        self.assertEqual({card.ref for card in chosen}, options)
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertTrue(all(card.ref not in json.dumps(packet) for card in chosen))
        self.reject(game, {"action_id": "choose", "search_cards": [colored.ref]})
        self.reject(game, {"action_id": "choose", "search_cards": [land.ref]})
        self.reject(game, {"action_id": "choose", "search_cards": [other.ref]})
        self.reject(game, {"action_id": "choose", "search_cards": [ballista.ref]}, seat="B")
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [card.ref for card in chosen]})
        self.assertTrue(result.ok, result.summary)
        for card in chosen:
            actual = game.state.cards[card.object_id]
            self.assertEqual("exile", actual.zone)
            self.assertFalse(actual.face_down)
            grant = current_temporary_play_permission(game.state, "A", actual)
            self.assertTrue(grant["without_mana_cost"])
            self.assertFalse(grant["allow_land"])
            self.assertIsNone(current_temporary_play_permission(game.state, "B", actual))
        self.assertFalse(any(row.get("card") == other.ref for row in self.actions(game)))

        old_identity = game.state.cards[moved_again.object_id].logical_object_id
        self.cast_for(game, "B", pull, [moved_again.ref])
        self.assertFalse(any(row.get("card") == prototype.ref for row in self.actions(game)))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[moved_again.object_id].zone)
        choices = self.actions(game, seat="B")
        activation, = [row for row in choices if row["id"].startswith("activate:" + crypt.ref + ":")]
        result = game.act("pilot:B", {"action_id": activation["id"], "targets": ["A"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        later = game.state.cards[moved_again.object_id]
        self.assertEqual("exile", later.zone)
        self.assertNotEqual(old_identity, later.logical_object_id)
        self.assertIsNone(current_temporary_play_permission(game.state, "A", later))
        self.assertFalse(any(row.get("card") == later.ref for row in self.actions(game)))

        def cast_action(card, *, prototyped=False):
            prefix = "cast-prototype:" if prototyped else "cast:"
            ref = game.state.cards[card.object_id].ref
            row, = [entry for entry in self.actions(game) if entry["id"] == prefix + ref]
            return row, {"action_id": row["id"], "cost_option": "without_mana_cost", "pay": "auto"}

        normal_row, normal_command = cast_action(prototype)
        prototype_row, prototype_command = cast_action(prototype, prototyped=True)
        for row in (normal_row, prototype_row):
            self.assertEqual(["without_mana_cost"], [option["id"] for option in row["cost_options"]])
            self.assertTrue(all(not any(option["requirements"].values()) for option in row["cost_options"]))
        self.reject(game, {**normal_command, "cost_option": "normal"})
        result = game.act("pilot:A", prototype_command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        prototyped = game.engine._effective_card_data(game.state.cards[prototype.object_id])
        self.assertEqual((3, ["W"], "1", "1"),
                         (prototyped["mana_value"], prototyped["colors"], prototyped["power"], prototyped["toughness"]))
        _, x_command = cast_action(ballista)
        self.reject(game, {**x_command, "x": 1})
        result = game.act("pilot:A", {**x_command, "x": 0})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[ballista.object_id].zone)
        _, mandatory = cast_action(masticore)
        self.reject(game, mandatory)
        result = game.act("pilot:A", {**mandatory, "discard_cards": [price.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        kicker_row, kicker_command = cast_action(chalice)
        choice = next(option["id"] for option in kicker_row["cost_options"] if "+multikicker:" in option["id"])
        result = game.act("pilot:A", {**kicker_command, "cost_option": choice, "multikicker_count": 1})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[chalice.object_id].counters["charge"])
        self.next_turn(game, "B")
        self.assertIsNone(current_temporary_play_permission(game.state, "A", game.state.cards[expires.object_id]))
        self.replay(game, load=True)

    def test_loyalty_result_rejects_changed_price_scope_and_an_omitted_compiler_route(self):
        card = self.db.lookup(NAME)
        with patch("quorune.compiler.activation_paid_sacrifice_results.fixed_loyalty_spell_result", return_value=None):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual(3, len(ir.material_residuals))
        source = card.faces[1]
        from quorune.rules.loyalty_spell_results import loyalty_result_cost_is_closed
        from quorune.next_spell_cost_model import next_turn_spell_cost_effect, validate_next_spell_cost_instruction
        with self.assertRaises(ValueError):
            validate_next_spell_cost_instruction({**next_turn_spell_cost_effect(), "amount": 2})
        self.assertFalse(loyalty_result_cost_is_closed({"text": "+2", "loyalty_delta": 1}, 1))
        self.assertIn("until your next turn", source["oracle_text"].casefold())
        self.assertEqual("trusted", next(row["status"] for row in self.registry.capabilities() if row["id"] == CAPABILITY))


class UginLoyaltyResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "ugin-loyalty.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "ugin-spirit-dragon-cards.json"], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Loyalty exile and private entry",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 32)],
            ["Generic Bound Commander"],
        )

    def test_ugin_loyalty_results_require_the_original_prices_order_and_targetless_scope(self):
        from dataclasses import replace

        from quorune.private_hand_entry_model import PrivateHandCollectionSpec
        from quorune.public_zone_moves import ANNOUNCED_MANA_VALUE_MAX_FIELD, PublicZoneMoveSetSpec
        from quorune.rules.loyalty_spell_results import (
            LOYALTY_COLORED_EXILE_CAPABILITY, LOYALTY_HAND_DEPLOYMENT_CAPABILITY,
            loyalty_colored_exile_effect, loyalty_hand_deployment_effects, loyalty_spell_result_capabilities,
        )

        card = self.db.lookup("Ugin, the Spirit Dragon")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        damage, exile, ultimate = ir.faces[0].nodes
        self.assertEqual(3, damage.effects[0]["amount"])
        self.assertIsNotNone(damage.target_schema)
        self.assertEqual((loyalty_colored_exile_effect(),), exile.effects)
        self.assertEqual(loyalty_hand_deployment_effects(), ultimate.effects)
        self.assertIn(LOYALTY_COLORED_EXILE_CAPABILITY, exile.capability_dependencies)
        self.assertIn(LOYALTY_HAND_DEPLOYMENT_CAPABILITY, ultimate.capability_dependencies)
        set_description = {**exile.effects[0]["set"], ANNOUNCED_MANA_VALUE_MAX_FIELD: 27}
        self.assertEqual(27, PublicZoneMoveSetSpec.from_dict(set_description).announced_mana_value_max)
        with self.assertRaises(ValueError):
            PublicZoneMoveSetSpec.from_dict({**set_description, "exclude_source": True})
        choice = ultimate.effects[-1]["selection"]
        self.assertEqual(7, PrivateHandCollectionSpec.from_dict(choice).maximum)
        with self.assertRaises(ValueError):
            PrivateHandCollectionSpec.from_dict({**choice, "schema_version": 1})
        self.assertFalse(loyalty_spell_result_capabilities(
            effects=ultimate.effects[::-1], target_schema=None, active_zone=ultimate.active_zone,
            cost_schema=ultimate.cost, mechanics=ultimate.mechanics,
        ))
        with patch("quorune.compiler.activation_paid_sacrifice_results.fixed_loyalty_spell_result", return_value=None):
            self.assertEqual(2, len(compile_oracle_card(card, **options).material_residuals))
        for changed in ("−X:", "−10:"):
            wrong_price = card.oracle_text.replace(changed, "−4:")
            self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=wrong_price), **options).status)

    def source(self, game, loyalty):
        source = self.add(game.engine, "Ugin, the Spirit Dragon")
        source.counters["loyalty"] = loyalty
        self.assert_closed(game, source)
        return source

    def activation_id(self, game, source, delta=None):
        ability, = (ability for ability in game.engine._activated_abilities(game.state.cards[source.object_id])
                    if (ability.loyalty_x if delta is None else ability.loyalty_delta == delta and not ability.loyalty_x))
        self.priority(game, "A")
        return f"activate:{source.ref}:{ability.ability_id}"

    def choose(self, game, seat, **fields):
        result = game.act(f"pilot:{seat}", {"action_id": "choose", **fields})
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, **command):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_paid_loyalty_x_uses_live_colored_scope_for_all_players_after_source_leaves(self):
        game = self.session(60609301)
        ugin = self.source(game, 2)
        own = self.add(game.engine, "Grizzly Bears")
        colorless = self.add(game.engine, "Bronze Sable", seat="B")
        enters = self.add(game.engine, "Ambush Viper", seat="B", zone="hand")
        too_expensive = self.add(game.engine, "Wind Drake", seat="C")
        zero_value = self.add(game.engine, "Dryad Arbor", seat="D")
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"C": 1, "G": 1})
        self.checkpoint(game)
        self.assertIn(self.activation_id(game, ugin, 2), {
            row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        })
        action_id = self.activation_id(game, ugin)
        self.reject(game, "A", action_id=action_id, x=3, pay="auto")
        result = game.act("pilot:A", {"action_id": action_id, "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.stack[-1].x_value)
        self.assertEqual("graveyard", game.state.cards[ugin.object_id].zone)

        self.cast(game, "B", enters)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[enters.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for permanent in (own, enters, zero_value):
            self.assertEqual("exile", game.state.cards[permanent.object_id].zone)
        for permanent in (colorless, too_expensive):
            self.assertEqual("battlefield", game.state.cards[permanent.object_id].zone)
        self.replay(game, load=True)

    def test_paid_ultimate_draws_before_private_seven_and_commits_one_entry_group(self):
        game = self.session(60609310)
        ugin = self.source(game, 10)
        existing = self.add(game.engine, "Grizzly Bears", seat="B", ref="ugin-existing-creature")
        morph = self.add(game.engine, "Battering Craghorn", zone="hand")
        aura = self.add(game.engine, "Rancor", zone="hand")
        land = self.add(game.engine, "Highland Lake", zone="hand")
        nonpermanent = self.add(game.engine, "Counterspell", zone="hand", ref="ugin-private-instant")
        self.prepare(game)
        self.checkpoint(game)
        before_life = game.state.players["A"].life
        before_library = len(game.state.players["A"].zones["library"])
        before_hand = set(game.state.players["A"].zones["hand"])
        action_id = self.activation_id(game, ugin, -10)
        result = game.act("pilot:A", {"action_id": action_id, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[ugin.object_id].zone)
        events_start = len(game.state.events)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertEqual(before_life + 7, game.state.players["A"].life)
        self.assertEqual(before_library - 7, len(game.state.players["A"].zones["library"]))
        codes = [event.code for event in game.state.events[events_start:]]
        self.assertLess(codes.index("effect.life"), codes.index("card.draw"))
        drawn = sorted(set(game.state.players["A"].zones["hand"]) - before_hand)
        self.assertEqual(7, len(drawn))
        refs = [game.state.cards[object_id].ref for object_id in drawn]
        selection = [aura.ref, morph.ref, land.ref, *refs[:4]]
        self.reject(game, "B", action_id="choose", cards=selection)
        self.reject(game, "A", action_id="choose", cards=[*selection, refs[4]])
        self.reject(game, "A", action_id="choose", cards=[nonpermanent.ref])
        for opponent in ("B", "C", "D"):
            packet = json.dumps(game.packet(f"pilot:{opponent}", full=True))
            self.assertTrue(all(ref not in packet for ref in (aura.ref, morph.ref, nonpermanent.ref, *refs)))

        self.choose(game, "A", cards=selection)
        self.assertEqual("aura.entry", self.resolve(game).kind)
        chosen = [aura.object_id, morph.object_id, land.object_id, *drawn[:4]]
        self.assertTrue(all(game.state.cards[object_id].zone == "hand" for object_id in chosen))
        game = self.replay(game, load=True)
        from quorune.zone_transitions import dispatch_committed_batch_zone_events

        with patch("quorune.zone_transitions.dispatch_committed_batch_zone_events",
                   wraps=dispatch_committed_batch_zone_events) as publish:
            self.choose(game, "A", target=existing.ref)
            self.assertIsNone(self.resolve(game))
        groups = [{card.object_id for card, _ in call.args[1]} for call in publish.call_args_list]
        self.assertEqual([set(chosen)], [group for group in groups if group.intersection(chosen)])
        batch = [game.state.cards[object_id] for object_id in chosen]
        self.assertTrue(all(permanent.zone == "battlefield" and permanent.controller == "A" for permanent in batch))
        entry, = {permanent.zone_timestamp for permanent in batch if permanent.object_id != aura.object_id}
        self.assertGreater(game.state.cards[aura.object_id].zone_timestamp, entry)
        self.assertEqual(existing.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertFalse(game.state.cards[morph.object_id].face_down)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertEqual("hand", game.state.cards[nonpermanent.object_id].zone)
        self.replay(game, load=True)


class ChandraLegacyLoyaltyTests(InheritedNativeFixture, unittest.TestCase):
    from test_next_personal_turn_protection import NextPersonalTurnProtectionTests as _turns

    until_following_turn = _turns.until_following_turn
    reject = _turns.reject

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        plains, = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        synthetic = scratch / "synthetic-basic.json"
        synthetic.write_text(json.dumps({"schema_version": 1, "cards": [plains], "rulings": []}), encoding="utf-8")
        path = scratch / "chandra-legacy-loyalty.sqlite3"
        build_fixture_database([synthetic, fixtures / "chandra-legacy-loyalty-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Chandra's live loyalty", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def world(self, seed):
        game = self.session(seed)
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"][3:]):
                game.engine.move_card(object_id, "library", log=False)
        return game

    def act(self, game, actor, action, **response):
        accepted = game.act("pilot:" + actor, {"action_id": action, **response})
        self.assertTrue(accepted.ok, accepted.summary)

    def activate_chandra(self, game, chandra, delta):
        program, = (program for program in game.engine.semantics.programs_for_oracle(chandra.oracle_id)
                    if program.event == "activate" and program.cost_schema["loyalty_delta"] == delta)
        action = f"activate:{chandra.ref}:{program.ability_id.removeprefix('ability:')}"
        self.act(game, "A", action, pay="auto")
        queued = game.state.stack[-1]
        self.assertEqual(("activated_ability", []), (queued.kind, queued.targets))
        return queued

    def test_actual_zero_commits_selected_loyalty_then_grants_only_original_exiles(self):
        game = self.world(5199001)
        chandra = self.add(game.engine, "Chandra, Legacy of Fire", ref="chandra-counter-source")
        garruk = self.add(game.engine, "Garruk Wildspeaker", ref="chandra-own-walker")
        ring = self.add(game.engine, "Sol Ring", ref="chandra-own-ring")
        signet = self.add(game.engine, "Arcane Signet", ref="chandra-own-signet")
        foreign = self.add(game.engine, "Garruk Wildspeaker", seat="B", ref="chandra-foreign-walker")
        bare = self.add(game.engine, "Forest", ref="chandra-no-counter")
        for card, count in ((chandra, 1), (garruk, 3), (ring, 2), (signet, 1), (foreign, 3)):
            card.counters["loyalty"] = count
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "graveyard", log=False)
        land = self.add(game.engine, "Forest", zone="library", ref="chandra-hidden-land")
        creature = self.add(game.engine, "Llanowar Elves", zone="library", ref="chandra-hidden-creature")
        unused = self.add(game.engine, "Lightning Bolt", zone="library", ref="chandra-hidden-remaining")
        for card in (land, creature, unused):
            card.known_to = []
        self.assert_closed(game, chandra)
        self.prepare(game)
        self.checkpoint(game)
        self.activate_chandra(game, chandra, 0)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        packet = game.packet("pilot:A", full=True)["decision"]["ctx"]
        selected = [chandra.ref, garruk.ref, ring.ref, signet.ref]
        self.assertEqual(set(selected), {row["id"] for row in packet["objects"]})
        for seat in "BCD":
            visible = json.dumps(game.packet("pilot:" + seat, full=True))
            for card in (land, creature, unused):
                self.assertNotIn(card.ref, visible)
        self.reject(game, "B", {"action_id": "choose", "objects": [ring.ref]})
        for invalid in ([foreign.ref], [bare.ref], [ring.ref, ring.ref]):
            self.reject(game, "A", {"action_id": "choose", "objects": invalid})
        self.assertEqual([1, 3, 2, 1], [self.current(game, p).counters["loyalty"]
                                        for p in (chandra, garruk, ring, signet)])
        declined = self.replay(game, load=True)
        self.act(declined, "A", "choose", objects=[])
        self.assertEqual([1, 3, 2, 1], [self.current(declined, p).counters["loyalty"]
                                        for p in (chandra, garruk, ring, signet)])
        self.assertEqual(3, len(declined.state.players["A"].zones["library"]))
        self.replay(declined)

        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.act(game, "A", "choose", objects=list(reversed(selected)))
        journal = list(game.state.events)[start:]
        actual = [event.details.get("total_removed") for event in journal
                  if event.code == "permanent.counters_removed"]
        self.assertEqual([1] * 4, actual)
        self.assertEqual("graveyard", self.current(game, chandra).zone)
        self.assertEqual([2, 1, 0, 3], [self.current(game, p).counters.get("loyalty", 0)
                                       for p in (garruk, ring, signet, foreign)])
        self.assertEqual([], game.state.players["A"].zones["library"])
        for card in (land, creature, unused):
            current = self.current(game, card)
            self.assertEqual("exile", current.zone)
            permit = current_temporary_play_permission(game.state, "A", current)
            self.assertIsNotNone(permit)
            self.assertFalse(permit["without_mana_cost"])
            self.assertIsNone(current_temporary_play_permission(game.state, "B", current))
        revealed = json.dumps(game.packet("pilot:B", full=True))
        self.assertIn(creature.ref, revealed)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn("play-land:" + land.ref, {item["id"] for item in actions})
        self.act(game, "A", "play-land:" + land.ref)
        self.assertEqual("battlefield", self.current(game, land).zone)
        self.cast_for(game, "A", creature)
        self.resolve_top(game)
        self.assertEqual("battlefield", self.current(game, creature).zone)
        self.assertTrue(self.current(game, land).tapped)
        turn = game.state.turn_sequence
        self.until_following_turn(game, turn, "B")
        self.assertEqual("exile", self.current(game, unused).zone)
        self.assertIsNone(current_temporary_play_permission(game.state, "A", self.current(game, unused)))
        self.replay(game, load=True)

    def test_actual_end_step_and_paid_plus_one_read_current_controlled_planeswalkers(self):
        game = self.world(5199002)
        chandra = self.add(game.engine, "Chandra, Legacy of Fire", ref="chandra-damage-source")
        garruk = self.add(game.engine, "Garruk Wildspeaker", ref="planeswalker-leaving-before-red")
        elspeth = self.add(game.engine, "Elspeth, Sun's Champion", ref="planeswalker-staying-to-count")
        foreign = self.add(game.engine, "Garruk Wildspeaker", seat="C", ref="planeswalker-never-counted")
        remove_extra = self.add(game.engine, "Hero's Downfall", seat="B", zone="hand", ref="chandra-remove-extra")
        kill = self.add(game.engine, "Hero's Downfall", seat="B", zone="hand", ref="chandra-remove-source")
        for index in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"chandra-response-swamp-{index}")
        for card, count in ((chandra, 5), (garruk, 2), (elspeth, 4), (foreign, 3)):
            card.counters["loyalty"] = count
        for card in (chandra, remove_extra, kill):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"B": 2, "C": 1})
        self.checkpoint(game)
        self.activate_chandra(game, chandra, 1)
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.priority(game, "B")
        self.act(game, "B", "cast:" + remove_extra.ref, targets=[garruk.ref],
                 pay="manual", payment={"B": 2, "C": 1})
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, garruk).zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].mana_pool["R"])
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.until(game, lambda s: s.state.step == "end_step")
        trigger, = [item for item in game.state.stack if item.source_object_id == chandra.object_id]
        self.assertEqual("A", trigger.controller)
        before_life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast_for(game, "B", kill, [chandra.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, chandra).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before_life["A"], game.state.players["A"].life)
        self.assertEqual([before_life[s] - 1 for s in "BCD"], [game.state.players[s].life for s in "BCD"])
        self.replay(game, load=True)

    def test_actual_exile_replacement_resumes_without_repeating_committed_loyalty(self):
        from dataclasses import replace
        from quorune.semantic_runtime import zone_replacements as replacements

        game = self.world(5199003)
        chandra = self.add(game.engine, "Chandra, Legacy of Fire", ref="replacement-loyalty-source")
        chandra.counters["loyalty"] = 3
        land = self.add(game.engine, "Forest", zone="library", ref="replacement-next-card")
        land.known_to = []
        provider = self.add(game.engine, "Sol Ring", seat="B", ref="replacement-test-provider")
        original = replacements.collect_zone_change_replacement_effects
        handler = replacements.ZoneDestinationReplacementHandler()
        choices = []
        for destination in ("hand", "graveyard"):
            descriptor = {
                "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
                "condition": {"destination": "exile", "object_kind": "card", "owner_relation": "opponent"},
                "destination": destination, "counters": {},
            }
            effect = handler.source_replacement_effect(
                descriptor, source_ref=provider.ref, source_controller="B", component_id=destination,
            )
            choices.append(replace(effect, conditions={**effect.conditions, "object_ref": {"eq": land.ref}}))

        def competing_destinations(host, **scope):
            return (*original(host, **scope), *choices)

        self.prepare(game)
        self.checkpoint(game)
        with patch.object(replacements, "collect_zone_change_replacement_effects", side_effect=competing_destinations):
            self.activate_chandra(game, chandra, 0)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.act(game, "A", "choose", objects=[chandra.ref])
            pending = game.state.pending_decision
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            self.assertEqual(2, self.current(game, chandra).counters["loyalty"])
            self.assertEqual("library", self.current(game, land).zone)
            game = self.replay(game, load=True)
            ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
            chosen = next(row["id"] for row in ctx["options"] if row["id"] == choices[1].effect_id)
            self.act(game, "A", "choose", replacement=chosen)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", self.current(game, land).zone)
            self.assertEqual(2, self.current(game, chandra).counters["loyalty"])
            self.assertIsNone(current_temporary_play_permission(game.state, "A", self.current(game, land)))
            self.replay(game, load=True)

    def test_chandra_zero_requires_exact_owned_batch_and_committed_amount_authority(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.impulse_access_model import loyalty_removal_impulse_effect
        from quorune.rules.loyalty_spell_results import (
            LOYALTY_IMPULSE_CHOICE_CAPABILITY, bind_loyalty_removal_impulse, loyalty_impulse_choice,
        )
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Chandra, Legacy of Fire", fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        report, semantic_registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        original, = [p for p in semantic_registry.programs_for_oracle(card.oracle_id)
                     if LOYALTY_IMPULSE_CHOICE_CAPABILITY in p.capability_dependencies]
        self.assertEqual((loyalty_impulse_choice(),), tuple(original.effects))
        self.assertIsNone(original.target_schema)
        deps = tuple(cap for cap in original.capability_dependencies if cap != LOYALTY_IMPULSE_CHOICE_CAPABILITY)
        removed = replace(original, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        invalid = bind_semantic_program_runtime(removed, profile="commander_review", capability_registry=self.registry)
        self.assertIn("capability:undeclared_runtime_dependency:" + LOYALTY_IMPULSE_CHOICE_CAPABILITY,
                      invalid["blockers"])
        with self.assertRaisesRegex(ValueError, "original resolving loyalty"):
            bind_loyalty_removal_impulse(SimpleNamespace(semantics=semantic_registry),
                                       SimpleNamespace(semantic_key=None), loyalty_removal_impulse_effect(5))
        with patch("quorune.compiler.activation_paid_sacrifice_results.fixed_loyalty_spell_result", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **opts).status)


class WayOfThePyromancerTests(InheritedNativeFixture, unittest.TestCase):
    from test_controlled_planeswalker_loyalty_grants import ControlledPlaneswalkerLoyaltyGrantTests as _loyalty

    abilities = _loyalty.abilities
    action_id = _loyalty.action_id
    actions = _loyalty.actions
    offers = _loyalty.offers
    act = _loyalty.act

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        basic, = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        synthetic = scratch / "synthetic-basic.json"
        synthetic.write_text(json.dumps({"schema_version": 1, "cards": [basic], "rulings": []}), encoding="utf-8")
        db = scratch / "way-of-the-pyromancer.sqlite3"
        build_fixture_database([synthetic, fixtures / "way-of-the-pyromancer-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Way of the Pyromancer", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def jaces(self, game, seat="A"):
        return tuple(card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"
                     and card.controller == seat and "jace" in game.engine._effective_type_parts(card)[1])

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        way = self.add(game.engine, "Way of the Pyromancer", zone="hand")
        self.assert_closed(game, way)
        return game, way

    def test_actual_entry_creates_once_and_stacked_red_loyalty_can_be_countered(self):
        game, way = self.world(182001)
        flicker = self.add(game.engine, "Flicker of Fate", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        walker = self.add(game.engine, "Garruk Wildspeaker", ref="way-controlled-walker")
        foreign = self.add(game.engine, "Garruk Wildspeaker", seat="B", ref="way-foreign-walker")
        walker.counters["loyalty"] = foreign.counters["loyalty"] = 3
        self.prepare(game, mana={"R": 1, "W": 1, "C": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", way, reserve={"W": 1, "C": 1})
        self.assertIsNone(self.resolve(game))
        token, = self.jaces(game)
        self.assertEqual(2, token.counters["loyalty"])
        self.assertEqual([-3, -1, 1], sorted(self.abilities(game, token)))
        self.assertFalse(self.abilities(game, token)[1].mana_ability)
        self.assertTrue(any(a.loyalty_delta == 1 and "Add {R}" in a.effect_text
                            for a in game.engine._activated_abilities(self.current(game, walker))))
        self.assertFalse(any(a.loyalty_delta == 1 and "Add {R}" in a.effect_text
                             for a in game.engine._activated_abilities(self.current(game, foreign))))
        identity = token.logical_object_id
        self.cast_for(game, "A", flicker, [way.ref])
        self.assertIsNone(self.resolve(game))
        still, = self.jaces(game)
        self.assertEqual((identity, 4), (still.logical_object_id, still.counters["loyalty"]))
        self.assertNotIn("cast:" + bolt.ref, {row["id"] for row in self.actions(game)})
        action = self.action_id(game, token, 1)
        self.act(game, "A", {"action_id": action, "pay": "auto"})
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertEqual(5, self.current(game, token).counters["loyalty"])
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        cancelled = self.replay(game, load=True)
        self.cast_for(cancelled, "B", stifle, [cancelled.state.stack[-1].ref])
        self.assertIsNone(self.resolve(cancelled))
        self.assertEqual(0, cancelled.state.players["A"].mana_pool["R"])
        self.assertEqual(5, self.current(cancelled, token).counters["loyalty"])
        self.replay(cancelled)

        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.assertIn("cast:" + bolt.ref, {row["id"] for row in self.actions(game)})
        self.assertFalse(self.offers(game, token))
        self.replay(game, load=True)

    def test_actual_doubled_token_chooses_one_before_sba_and_both_intrinsic_abilities_work(self):
        game, way = self.world(182002)
        doubler = self.add(game.engine, "Doubling Season")
        self.assert_closed(game, doubler)
        top_id = game.state.players["A"].zones["library"][-1]
        private = game.state.cards[top_id]
        self.prepare(game, mana={"C": 1, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", way)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        first, second = self.jaces(game)
        self.assertEqual([0, 0], [card.counters.get("loyalty", 0) for card in (first, second)])
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({first.ref, second.ref}, {row["id"] for row in ctx["objects"]})
        self.act(game, "B", {"action_id": "choose", "objects": [second.ref]}, accepted=False)
        self.act(game, "A", {"action_id": "choose", "objects": []}, accepted=False)
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "objects": [second.ref]})
        only, = self.jaces(game)
        self.assertEqual((second.object_id, 4), (only.object_id, only.counters["loyalty"]))
        self.assertNotIn(first.object_id, game.state.players["A"].zones["battlefield"])

        drawing = self.replay(game, load=True)
        before = set(drawing.state.players["A"].zones["hand"])
        self.act(drawing, "A", {"action_id": self.action_id(drawing, only, -3), "pay": "auto"})
        self.assertIsNone(self.resolve(drawing))
        self.assertEqual({top_id}, set(drawing.state.players["A"].zones["hand"]) - before)
        self.assertEqual(1, self.current(drawing, only).counters["loyalty"])
        self.replay(drawing, load=True)

        self.act(game, "A", {"action_id": self.action_id(game, only, -1), "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for seat in "BCD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "cards": {"top": [], "graveyard": [private.ref]}})
        self.assertEqual("graveyard", self.current(game, private).zone)
        self.assertEqual(3, self.current(game, only).counters["loyalty"])
        self.replay(game, load=True)

    def test_replacement_created_non_jace_token_does_not_receive_loyalty(self):
        import quorune.token_creation as creation
        from quorune.semantic_runtime.token_replacements import (
            GenericAdditionalTokenReplacementHandler, TokenCreationReplacementContext,
        )

        game, way = self.world(182003)
        provider = self.add(game.engine, "Garruk Wildspeaker", ref="way-special-provider")
        provider.counters["loyalty"] = 3
        handler = GenericAdditionalTokenReplacementHandler()
        descriptor = {
            "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
            "condition": {"event_controller": "source_controller", "created_types_all": ["planeswalker"],
                          "created_subtypes_all": ["jace"]},
            "quantity": 1,
            "token": {"name": "Squirrel Token", "type_line": "Token Creature — Squirrel",
                      "colors": ["G"], "power": "1", "toughness": "1", "literal_token_name_version": 1},
        }
        original = creation._token_replacement_effects

        def append_creature(host, controller, types, subtypes, sources):
            prior = original(host, controller, types, subtypes, sources)
            current = host.state.cards[provider.object_id]
            context = TokenCreationReplacementContext(
                source_ref=current.ref, source_controller=current.controller, event_controller=controller,
                created_types=tuple(sorted(types)), created_subtypes=tuple(sorted(subtypes)), component_id="special",
            )
            return (*prior, handler.replacement_effect(descriptor, context))

        self.prepare(game, mana={"C": 1, "R": 1})
        self.checkpoint(game)
        with patch.object(creation, "_token_replacement_effects", side_effect=append_creature):
            self.cast_for(game, "A", way)
            self.assertIsNone(self.resolve(game))
            jace, = self.jaces(game)
            squirrel, = (card for card in game.state.cards.values()
                         if card.zone == "battlefield" and card.printed_name == "Squirrel Token")
            self.assertEqual(2, jace.counters["loyalty"])
            self.assertEqual(0, squirrel.counters.get("loyalty", 0))
            self.assertEqual("A", squirrel.controller)
            self.replay(game, load=True)

    def test_empower_requires_compiled_token_children_and_stops_after_empty_creation(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.granted_activation_model import CONTROLLED_PLANESWALKER_RED_LOYALTY_GRANT_CAPABILITY
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.token_creation_reflexive import (
            EMPOWER_JACE_CAPABILITY, empower_jace_effect, empower_jace_instruction, validate_empower_jace_children,
        )
        from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.token_creation_intents import prepare_empower_jace
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Way of the Pyromancer", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = registry.programs_for_oracle(card.oracle_id)
        outer, = (item for item in programs if item.event == "permanent.enter.self")
        validate_empower_jace_children(outer, registry.get)
        with self.assertRaisesRegex(ValueError, "compiled intrinsic token loyalty"):
            validate_empower_jace_children(outer, lambda _: None)
        static, = (item for item in programs if item.event == "characteristics.evaluate")
        for program, capability in ((outer, EMPOWER_JACE_CAPABILITY),
                                    (static, CONTROLLED_PLANESWALKER_RED_LOYALTY_GRANT_CAPABILITY)):
            deps = tuple(value for value in program.capability_dependencies if value != capability)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            blocked = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                    profile="commander_review")
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, blocked["blockers"])
        token, _, _ = empower_jace_instruction(outer.effects[0])
        query = SnapshotSemanticChoiceQuery(seat_order=("A", "B"), active_order=("A", "B"))
        context = SemanticChoiceContext(actor="A", stack_ref="s", stack_controller="A", stack_label="Empower Jace",
            semantic_program_id=outer.key, semantic_program_version=outer.version, source_ref="way", card_ref=None,
            query=query)
        empty = empower_jace_effect(token["ability_fragments"], player="A", source="way", after_creation=True)
        plan = prepare_empower_jace(FrozenMap(empty), context)
        self.assertIsNone(plan.request)
        self.assertFalse(plan.preparation_intents)
        self.assertIsNotNone(plan.auto_continue)
        for module, method in (("typed_token_ability_nodes", "_empower_jace_token_nodes"),
                               ("composite_grant_nodes", "_compiled_loyalty_quotes")):
            with patch(f"quorune.compiler.{module}.{method}",return_value=None):
                self.assertNotEqual("exact", compile_oracle_card(card, **options).status)


class TurnCreatureCastProtectionTests(InheritedNativeFixture, unittest.TestCase):
    """CR 113.7a, 115, 601, 608.2c, 701.6a, and 514.2."""

    SOURCE = "Estuary Mediator"
    SOURCE_ID = "cbbd0c4f-6af4-4cf7-9aaa-bd0ee228bf7d"
    SOURCE_COST = "{2}{W}{B}"
    BODY = "+1: Add {W} or {B}. This turn, creature spells you cast can't be countered."
    TIMING = "You may activate loyalty abilities of Estuary Mediator on any player's turn any time you could cast an instant."
    TEXT = f"{TIMING}\n{BODY}"
    CAPABILITY = "stack.counter.prohibition.turn_creature_cast"
    PROFILE = "commander_review"

    actions = FixedLoyaltySpellResultTests.actions
    reject = FixedLoyaltySpellResultTests.reject
    activate_index = FixedLoyaltySpellResultTests.activate_index
    next_turn = FixedLoyaltySpellResultTests.next_turn

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixture = scratch / "estuary-witnesses.json"
        defaults = {"layout": "normal", "legalities": {"commander": "legal"}, "mana_cost": "{0}", "cmc": 0}
        cards = [
            {"name": cls.SOURCE, "oracle_id": cls.SOURCE_ID, "mana_cost": cls.SOURCE_COST, "cmc": 4,
             "type_line": "Legendary Planeswalker", "loyalty": "2", "oracle_text": cls.TEXT,
             "colors": ["W", "B"], "color_identity": ["W", "B"]},
            {"name": "Siltline Courier", "oracle_id": "6ade34d6-425a-42cb-87e0-7fa3d5d419dc",
             "type_line": "Creature", "power": "2", "toughness": "3", "oracle_text": "Flash", "keywords": ["Flash"]},
            {"name": "Siltline Pamphlet", "oracle_id": "c1f004b3-ed84-447a-a175-3e5f3a3b9482",
             "type_line": "Instant", "oracle_text": "Draw two cards."},
            {"name": "Estuary Reply", "oracle_id": "47e407b8-a77d-4d1f-b4d5-084be8fb5e93",
             "type_line": "Instant", "oracle_text": "Counter target spell."},
            {"name": "Antechamber Echo", "oracle_id": "5ae11ee8-3db4-486d-83f2-83ba2f89add7",
             "type_line": "Instant", "mana_cost": "{1}{U}", "cmc": 2,
             "oracle_text": "Copy target permanent spell you control.", "colors": ["U"], "color_identity": ["U"]},
            {"name": "Garnet Pressure", "oracle_id": "0836b1dd-44f5-4521-9691-2a984674e8df",
             "type_line": "Instant", "oracle_text": "Garnet Pressure deals 5 damage to any target."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [defaults | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        database = scratch / "estuary.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Estuary contract", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_compiles_only_the_complete_color_choice_and_turn_creature_grant(self):
        from quorune.carddb import CardRecord
        from quorune.errors import GameRuleError
        from quorune.resolution_mana_model import ResolutionManaChoiceSpec
        from quorune.stack_resolution import arbiter_resolution_effects

        source = CardRecord(oracle_id=self.SOURCE_ID, name=self.SOURCE, mana_cost=self.SOURCE_COST, mana_value=4,
                            type_line="Legendary Planeswalker", oracle_text=self.BODY, power=None, toughness=None,
                            loyalty="2", defense=None, colors=("W", "B"), color_identity=("W", "B"),
                            keywords=(), produced_mana=(), layout="normal", released_at=None,
                            legalities={"commander": "legal"}, faces=(), raw={})
        ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("activate", node.event)
        self.assertIsNone(node.target_schema)
        self.assertEqual(1, node.cost["loyalty_delta"])
        mana, protection = node.effects
        self.assertEqual(ResolutionManaChoiceSpec("one_color", 1, ("B", "W")).effect(), mana)
        self.assertEqual({"op": "next_spell_uncounterable", "schema_version": 2, "player": "$controller",
                          "scope": "creature_cast_this_turn"}, protection)
        self.assertIn(self.CAPABILITY, node.capability_dependencies)
        with self.assertRaises(GameRuleError):
            arbiter_resolution_effects([{**protection, "player": "A"}])
        for text in (self.BODY + " Set aside the board.", self.BODY.replace("{B}", "{W}")):
            with self.subTest(text=text):
                altered = compile_oracle_card(replace(source, oracle_text=text), capability_registry=self.registry,
                                              capability_profile=self.PROFILE)
                self.assertTrue(altered.material_residuals)

    def ready(self, game, source):
        source.counters["loyalty"] = 2
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "U": 1})
        self.checkpoint(game)

    def activate_protection(self, game, source):
        self.activate_index(game, source, 1)
        self.assertEqual(3, game.state.cards[source.object_id].counters["loyalty"])
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))

    def color_choice(self, game):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.reject(game, {"action_id": "choose", "choice": "W"}, seat="B")
        self.reject(game, {"action_id": "choose", "choice": "G"})
        activation = game.state.stack[-1].ref
        accepted = game.act("pilot:A", {"action_id": "choose", "choice": "W"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertNotIn(activation, [item.ref for item in game.state.stack])
        self.assertEqual((1, 0), tuple(game.state.players["A"].mana_pool.get(color, 0) for color in ("W", "B")))

    def reply_to(self, game, spell, counter, *, seat="B", protected=False):
        self.cast_for(game, seat, counter, [spell.ref])
        self.resolve_top(game)
        self.assertEqual(protected, any(item.ref == spell.ref for item in game.state.stack))
        failed = [event for event in game.state.events
                  if event.code == "stack.counter.failed" and event.details.get("stack") == spell.ref]
        self.assertEqual(protected, bool(failed))

    def test_authenticated_mana_choice_and_original_cast_scope_survive_source_departure_and_replay(self):
        from quorune.stack_counter import stack_item_can_be_countered

        game = self.session(116422671)
        source = self.add(game.engine, self.SOURCE)
        removal = self.add(game.engine, "Garnet Pressure", seat="B", zone="hand")
        copy = self.add(game.engine, "Antechamber Echo", zone="hand")
        other = self.add(game.engine, "Siltline Courier", seat="B", zone="hand", ref="rival-courier")
        private = self.add(game.engine, "Siltline Pamphlet", seat="C", zone="hand", ref="private-siltline")
        instant = self.add(game.engine, "Siltline Pamphlet", zone="hand", ref="own-siltline")
        creatures = [self.add(game.engine, "Siltline Courier", zone="hand", ref=f"courier-{n}") for n in range(2)]
        replies = [self.add(game.engine, "Estuary Reply", seat="B", zone="hand", ref=f"reply-{n}") for n in range(4)]
        rival_reply = self.add(game.engine, "Estuary Reply", seat="C", zone="hand", ref="rival-reply")
        self.ready(game, source)
        self.cast_for(game, "A", creatures[0])
        original = game.state.stack[-1]
        self.assertTrue(stack_item_can_be_countered(game.engine, original))
        self.activate_protection(game, source)
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
        self.color_choice(game)
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        self.assertFalse(stack_item_can_be_countered(game.engine, original))
        self.assertFalse(stack_item_can_be_countered(game.engine, replace(original, controller="D")))
        self.cast_for(game, "A", copy, [original.ref])
        self.resolve_top(game)
        token_copy = game.state.stack[-1]
        self.assertEqual("spell_copy", token_copy.kind)
        self.assertTrue(stack_item_can_be_countered(game.engine, token_copy))
        legacy = replace(token_copy, context={**token_copy.context, "cant_be_countered": True})
        self.assertFalse(stack_item_can_be_countered(game.engine, legacy))
        self.reply_to(game, token_copy, replies[0])
        self.reply_to(game, original, replies[1], protected=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[creatures[0].object_id].zone)

        self.cast_for(game, "A", creatures[1])
        self.reply_to(game, game.state.stack[-1], replies[2], protected=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[creatures[1].object_id].zone)
        self.cast_for(game, "A", instant)
        self.reply_to(game, game.state.stack[-1], replies[3])
        self.assertEqual("graveyard", game.state.cards[instant.object_id].zone)
        self.cast_for(game, "B", other)
        self.reply_to(game, game.state.stack[-1], rival_reply, seat="C")
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_turn_cleanup_expires_new_scope_and_preserves_old_counter_authority(self):
        game = self.session(116422672)
        source = self.add(game.engine, self.SOURCE)
        creature = self.add(game.engine, "Siltline Courier", zone="hand")
        reply = self.add(game.engine, "Estuary Reply", seat="B", zone="hand")
        self.ready(game, source)
        self.activate_protection(game, source)
        self.color_choice(game)
        self.next_turn(game, "B")
        self.cast_for(game, "A", creature)
        self.reply_to(game, game.state.stack[-1], reply)
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertTrue(any(action["id"].startswith(f"activate:{source.ref}:") for action in self.actions(game)))
        self.replay(game, load=True)

    def test_turn_creature_cast_rejects_omitted_live_counter_verdict(self):
        from types import SimpleNamespace

        import quorune.stack_counter as counter_owner
        from quorune.model import StackItem

        physical = SimpleNamespace(zone="stack", logical_object_id="courier@1", annotations={})
        receipt = SimpleNamespace(kind="spell_cast", actor="A", object_incarnation="courier@1")
        recipient = SimpleNamespace(stats={"turn_creature_cast_protection": {"schema_version": 1, "turn_sequence": 9}})
        history = SimpleNamespace(schema_version=1, turn_sequence=9, events=(receipt,))
        state = SimpleNamespace(turn_sequence=9, turn_history=history, cards={"courier": physical},
                                players={"A": recipient, "B": SimpleNamespace(stats={})})
        host = SimpleNamespace(state=state, _effective_card_data=lambda card: {"type_line": "Creature"},
                               _type_parts=lambda type_line: ({type_line.casefold()}, set(), set()))
        spell = StackItem(stack_id="courier-spell", ref="S1", kind="spell", controller="B",
                          label="Siltline Courier", card_object_id="courier")
        with patch.object(counter_owner, "static_stack_item_uncounterable", return_value=False):
            self.assertFalse(counter_owner.stack_item_can_be_countered(host, spell))
            with patch.object(counter_owner, "_turn_creature_cast_is_protected", return_value=False):
                self.assertTrue(counter_owner.stack_item_can_be_countered(host, spell))
            state.turn_sequence = history.turn_sequence = 10
            self.assertTrue(counter_owner.stack_item_can_be_countered(host, spell))



class FixedAnnouncedLoyaltyResultTests(InheritedNativeFixture, unittest.TestCase):
    damage_source = "Synthetic Gale Surveyor"
    untap_source = "Synthetic Alloy Pilot"
    damage_text = "−X: Synthetic Gale Surveyor deals X damage to each creature."
    untap_text = "−X: Untap X target artifacts."

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        cards = []
        for number, (name, type_line, text, characteristics) in enumerate((
            ("Synthetic Reach Captain", "Legendary Creature — Human", "", {"power": "2", "toughness": "4"}),
            ("Synthetic Reach Country", "Basic Land — Plains", "", {"produced_mana": ["W"]}),
            (cls.damage_source, "Legendary Planeswalker — Surveyor", cls.damage_text, {"loyalty": "3"}),
            (cls.untap_source, "Legendary Planeswalker — Pilot", cls.untap_text, {"loyalty": "4"}),
            ("Synthetic Harbor Runner", "Creature — Otter", "", {"power": "2", "toughness": "5"}),
            ("Synthetic Reed Scout", "Creature — Bird", "", {"power": "1", "toughness": "2"}),
            ("Synthetic Harbor Beacon", "Artifact", "", {}),
        ), 1):
            cards.append({
                "oracle_id": f"e9274d11-b6cb-403e-8daa-986e2b25{number:04d}",
                "name": name, "layout": "normal", "type_line": type_line, "oracle_text": text,
                "mana_cost": "" if "Land" in type_line else "{W}", "cmc": 0 if "Land" in type_line else 1,
                "legalities": {"commander": "legal"}, **characteristics,
            })
        fixture = directory / "loyalty-x-results.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        database = directory / "loyalty-x-results.sqlite3"
        build_fixture_database(fixture, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Original reach loyalty witnesses",
            [DeckEntry("Synthetic Reach Captain", 1, "commander"), DeckEntry("Synthetic Reach Country", 30)],
            ["Synthetic Reach Captain"],
        )

    def _loyalty_source(self, game, name, count):
        source = self.add(game.engine, name)
        source.counters["loyalty"] = count
        self.assert_closed(game, source)
        return source

    def _activation(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        return action["id"]

    def test_loyalty_x_fixed_results_keep_exact_effect_and_price(self):
        from quorune.card_programs.adapters import compile_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.linked_loyalty_exile_model import LOYALTY_X_CAPABILITY

        for name, op, text in (
            (self.damage_source, "damage_fixed_set", self.damage_text.replace("each creature", "each player")),
            (self.untap_source, "untap_targets", self.untap_text.replace("X target", "up to X target")),
        ):
            with self.subTest(name=name):
                source = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                self.assertEqual("exact", compile_oracle_card(source, **options).status)
                unsupported = compile_oracle_card(replace(source, oracle_text=text), **options)
                self.assertNotEqual("exact", unsupported.status)
                program = compile_card_program(self.db, source, trust_level="trusted", **options)
                ability, = (entry for entry in program.abilities if any(effect["op"] == op for effect in entry.effects))
                self.assertIn(LOYALTY_X_CAPABILITY, ability.capability_dependencies)
                self.assertEqual(op, ability.effects[0]["op"])
                self.assertTrue(ability.cost_schema["loyalty_x"])
                altered = replace(ability, cost_schema={**dict(ability.cost_schema), "tap_source": True})
                self.assertFalse(bind_semantic_program_runtime(
                    altered, capability_registry=self.registry, profile="commander_review",
                )["strict"])

    def test_loyalty_x_creature_damage_uses_paid_amount_after_source_leaves_and_replays(self):
        game = self.session(880820601)
        source = self._loyalty_source(game, self.damage_source, 3)
        own = self.add(game.engine, "Synthetic Harbor Runner", ref="all-creature-own")
        other = self.add(game.engine, "Synthetic Harbor Runner", seat="B", ref="all-creature-other")
        scout = self.add(game.engine, "Synthetic Reed Scout", seat="C")
        artifact = self.add(game.engine, "Synthetic Harbor Beacon", seat="D")
        self.prepare(game)
        self.checkpoint(game)
        action = self._activation(game, source)
        result = game.act("pilot:A", {"action_id": action, "x": 3})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(3, game.state.stack[-1].x_value)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([3, 3], [game.state.cards[card.object_id].marked_damage for card in (own, other)])
        self.assertEqual("graveyard", game.state.cards[scout.object_id].zone)
        self.assertEqual(0, game.state.cards[artifact.object_id].marked_damage)
        self.replay(game, load=True)

    def test_loyalty_x_untap_binds_exact_artifact_targets_and_replays(self):
        game = self.session(880820602)
        source = self._loyalty_source(game, self.untap_source, 4)
        first = self.add(game.engine, "Synthetic Harbor Beacon", ref="untap-artifact-first")
        second = self.add(game.engine, "Synthetic Harbor Beacon", seat="B", ref="untap-artifact-second")
        not_selected = self.add(game.engine, "Synthetic Harbor Beacon", seat="C", ref="untap-artifact-not-selected")
        wrong_type = self.add(game.engine, "Synthetic Reed Scout", seat="D")
        self.prepare(game)
        for card in (first, second, not_selected, wrong_type):
            game.state.cards[card.object_id].tapped = True
        self.checkpoint(game)
        action = self._activation(game, source)
        before = authoritative_state_hash(game.state)
        for refs in ([first.ref], [first.ref, wrong_type.ref]):
            rejected = game.act("pilot:A", {"action_id": action, "x": 2, "targets": refs})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": action, "x": 2, "targets": [first.ref, second.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.cards[source.object_id].counters["loyalty"])
        self.assertEqual(2, game.state.stack[-1].x_value)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([False, False, True, True],
                         [game.state.cards[card.object_id].tapped for card in (first, second, not_selected, wrong_type)])
        self.replay(game, load=True)
