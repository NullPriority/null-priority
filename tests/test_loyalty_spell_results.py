"""Native loyalty activation, save and replay witnesses for the original Ral."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT
from quorune.impulse_access import current_temporary_play_permission
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.next_spell_costs import matching_next_spell_cost_reductions
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.loyalty_spell_results import CAPABILITY, HAND_COUNT_COUNTERS_CAPABILITY
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck, write_fixture_card_subset
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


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
        sources.append(write_fixture_card_subset(
            directory, scratch, "shared-card-records.json",
            {"Doubling Season", "Stifle", "Counterspell", "Notion Thief", "Memnite", "Parallel Lives"},
            by_sorted_key=True,
        ))
        additional = {
            "pinned-ci-backfill-part-01-cards.json": {"Fatehold Charm", "Plan for All Outcomes"},
            "counter-replacement-cards.json": {"Vorinclex, Monstrous Raider"},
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
        native_fixture.finish_native_database(cls, database, deck_name='Fixed loyalty', land='Generic Bound Plains')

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
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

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
            result = scenario.accepted_action(self, game.act, principal, {"action_id": "discard", "cards": cards})
        self.fail(f"The next turn for {seat} did not begin")

    from test_controlled_planeswalker_loyalty_grants import ControlledPlaneswalkerLoyaltyGrantTests as _grant

    abilities = _grant.abilities
    action_id = _grant.action_id
    offers = _grant.offers

    def _ordinal_world(self, seed, *, source_zone="battlefield", actor="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Plan for All Outcomes", seat=actor, zone=source_zone)
        self.assert_closed(game, source)
        spell = self.add(game.engine, "Tormod's Crypt", zone="hand", seat=actor, ref="zero-price")
        return game, source, spell

    def _ordinal_cast(self, game, source, spell, *, seat="A", active="A"):
        self.prepare(game, actor=seat, active=active)
        self.checkpoint(game)
        self.cast_for(game, seat, spell)
        self.assertEqual(1, self.trigger_count(game, source))
        trigger = game.state.stack[-1]
        self.assertEqual((seat, "spell.cast", [], source.object_id),
                         (trigger.controller, trigger.context["event"], trigger.targets, trigger.source_object_id))
        return trigger

    def _ordinal_jaces(self, game, seat="A"):
        return WayOfThePyromancerTests.jaces(self, game, seat)

    def _ordinal_token(self, seed):
        game, source, spell = self._ordinal_world(seed)
        self._ordinal_cast(game, source, spell)
        self.assertIsNone(self.resolve(game))
        token, = self._ordinal_jaces(game)
        self.assertEqual(1, token.counters["loyalty"])
        return game, token

    def test_ordinalempower_before_spell_and_countered_spell(self):
        game, source, spell = self._ordinal_world(184581)
        response = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        original, trigger = game.state.stack
        self.assertEqual((source.object_id, []), (trigger.source_object_id, trigger.targets))
        self.assertEqual(original.card_object_id, spell.object_id)
        self.assertFalse(self._ordinal_jaces(game))
        from quorune.rules.token_creation_reflexive import bind_empower_jace

        # A fabricated parent reference must not turn the original into a copy.
        program = game.engine.semantics.get(trigger.semantic_key)
        effect, = program.effects
        ctx = {**trigger.context, "currently_resolving": True}
        self.assertEqual(effect, bind_empower_jace(game.engine, replace(trigger, context=ctx), effect))
        before = authoritative_state_hash(game.state)
        for forged in (replace(trigger, context={**ctx, "copied_from_stack": original.ref}),
                       replace(trigger, controller="C", context={**ctx, "copied_from_stack": "unknown-parent"})):
            with self.assertRaisesRegex(ValueError, "live trigger or copy identity"):
                bind_empower_jace(game.engine, forged, effect)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "B", response, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        token, = self._ordinal_jaces(game)
        self.assertEqual(1, token.counters["loyalty"])
        self.replay(game)

    def test_ordinalempower_cast_self_consumes_first(self):
        game, source, later = self._ordinal_world(184582, source_zone="hand")
        self.prepare(game, mana={"U": 1, "C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertEqual(1, len(game.state.stack))
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.target(game, "A", [])
        entry, = game.state.stack
        self.assertEqual((source.object_id, []), (entry.source_object_id, entry.targets))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast_for(game, "A", later)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._ordinal_jaces(game))
        self.replay(game)

    def test_ordinalempower_caster_and_turn_reset(self):
        game, source, _ = self._ordinal_world(184583)
        other = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="foreign-bolt")
        own = self.add(game.engine, "Lightning Bolt", zone="hand", ref="own-bolt")
        later = self.add(game.engine, "Lightning Bolt", zone="hand", ref="later-bolt")
        self.prepare(game, actor="B", active="B", mana={"R": 1})
        game.state.players["A"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "B", other, ["D"])
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "A", own, ["D"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        token, = self._ordinal_jaces(game)
        self.next_turn(game, "C")
        self.prepare(game, actor="A", active="C", mana={"R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", later, ["D"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[token.object_id].counters["loyalty"])
        self.replay(game)

    def test_ordinalempower_earlier_spell_before_entry(self):
        game, source, first = self._ordinal_world(184584, source_zone="exile")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        later = self.add(game.engine, "Tormod's Crypt", zone="hand", ref="second")
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast_for(game, "A", first)
        self.cast_for(game, "B", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        game.engine.move_card(source.object_id, "battlefield", controller="A")
        self.assertIsNone(self.resolve(game))
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "A", later)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._ordinal_jaces(game))
        self.replay(game)

    def test_ordinalempower_matching_prefix_and_free_cast(self):
        game, source, free = self._ordinal_world(184585)
        creature = self.add(game.engine, "Memnite", zone="hand")
        second = self.add(game.engine, "Tormod's Crypt", zone="hand", ref="another")
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "A", creature)
        self.assertFalse(self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        before = dict(game.state.players["A"].mana_pool)
        self.cast_for(game, "A", free)
        self.assertEqual(before, game.state.players["A"].mana_pool)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", second)
        self.assertFalse(self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        token, = self._ordinal_jaces(game)
        self.assertEqual(1, token.counters["loyalty"])
        self.replay(game)

    def test_ordinalempower_source_departure_and_countered_trigger(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel):
                game, source, spell = self._ordinal_world(184586 + cancel)
                response = self.add(game.engine, "Stifle" if cancel else "Cyclonic Rift", seat="B", zone="hand")
                self.prepare(game)
                game.state.players["B"].mana_pool.update(U=1, C=1)
                self.checkpoint(game)
                self.cast_for(game, "A", spell)
                trigger = game.state.stack[-1]
                self.cast_for(game, "B", response, [trigger.ref if cancel else source.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                self.assertEqual("battlefield" if cancel else "hand", game.state.cards[source.object_id].zone)
                self.assertEqual(0 if cancel else 1, len(self._ordinal_jaces(game)))
                self.replay(game)

    def test_ordinalempower_spell_target_and_independent_entry(self):
        game, source, _ = self._ordinal_world(184588)
        creature = self.add(game.engine, "Wind Drake", seat="C")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(game, mana={"R": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", bolt, [creature.ref])
        self.assertEqual([], game.state.stack[-1].targets)
        self.cast_for(game, "B", reply, [creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertEqual(1, len(self._ordinal_jaces(game)))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game)

    def test_ordinalempower_simultaneous_observers(self):
        game, source, spell = self._ordinal_world(184589)
        other = self.add(game.engine, "Plan for All Outcomes", ref="independent")
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        if game.state.pending_decision.kind == "trigger.order":
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
            self.assertEqual(2, len(rows))
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order",
                                      "triggers": [row["id"] for row in reversed(rows)]})
        self.assertEqual([1, 1], [self.trigger_count(game, card) for card in (source, other)])
        self.assertIsNone(self.resolve(game))
        token, = self._ordinal_jaces(game)
        self.assertEqual(2, token.counters["loyalty"])
        self.replay(game)

    def test_ordinalempower_transfer_and_reentry(self):
        for transfer in (True, False):
            with self.subTest(transfer=transfer):
                game, source, first = self._ordinal_world(184590 + transfer)
                later = self.add(game.engine, "Tormod's Crypt", zone="hand", ref="later")
                if transfer:
                    game.engine.change_control(source.object_id, "B")
                self.prepare(game)
                self.checkpoint(game)
                self.cast_for(game, "A", first)
                self.assertEqual(int(not transfer), self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                if transfer:
                    game.engine.change_control(source.object_id, "A")
                else:
                    game.engine.move_card(source.object_id, "exile")
                    game.engine.move_card(source.object_id, "battlefield", controller="A")
                self.prepare(game)
                self.checkpoint(game)
                self.cast_for(game, "A", later)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(int(not transfer), len(self._ordinal_jaces(game)))
                self.replay(game)

    def test_ordinalempower_create_jace_before_state_actions(self):
        game, source, spell = self._ordinal_world(184592)
        self._ordinal_cast(game, source, spell)
        self.resolve_top(game)
        token, = self._ordinal_jaces(game)
        self.assertEqual(("battlefield", 1, "A", "A"),
                         (token.zone, token.counters["loyalty"], token.owner, token.controller))
        self.assertEqual(spell.object_id, game.state.stack[-1].card_object_id)
        self.assertEqual({-1, -3}, set(self.abilities(game, token)))
        self.assertEqual({"U"}, set(game.engine._effective_card_data(token)["colors"]))
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_ordinalempower_exact_token_and_amount(self):
        from quorune.rules.token_creation_reflexive import empower_jace_instruction
        record = self.db.lookup("Plan for All Outcomes")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, trigger, minus_one, minus_three = ir.faces[0].nodes
        self.assertEqual(("permanent.enter.self", "spell.cast"), (entry.event, trigger.event))
        action = empower_jace_instruction(trigger.effects[0])
        self.assertEqual(1, action.amount)
        self.assertEqual(("Token Planeswalker — Jace", "0", ("U",)),
                         (action.token["type_line"], action.token["loyalty"], tuple(action.token["colors"])))
        self.assertEqual([(-1, "surveil"), (-3, "draw")],
                         [(c.cost["loyalty_delta"], c.effects[0]["op"]) for c in (minus_one, minus_three)])
        self.assertTrue(minus_three.effects[0]["private"])

    def test_ordinalempower_empty_creation_control(self):
        from quorune.engine import CommanderEngine
        game, source, spell = self._ordinal_world(184593)
        self._ordinal_cast(game, source, spell)
        with patch.object(CommanderEngine, "create_token", return_value=()) as prevented:
            self.assertIsNone(self.resolve(game))
            prevented.assert_called_once()
        self.assertFalse(self._ordinal_jaces(game))
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)

    def _ordinal_copy(self, game, physical, seat):
        ref, = game.engine.create_token(seat, name="", copy_of=physical.ref)
        copy = game.engine._resolve_object(seat, ref, zones={"battlefield"})
        copy.counters["loyalty"] = 3
        return copy

    def test_ordinalempower_one_existing_and_nontoken(self):
        game, source, spell = self._ordinal_world(184594)
        physical = self.add(game.engine, "The Theorist, Jace Beleren")
        physical.counters["loyalty"] = 5
        foreign = self._ordinal_copy(game, physical, "B")
        self._ordinal_cast(game, source, spell)
        self.assertIsNone(self.resolve(game))
        current, = self._ordinal_jaces(game)
        self.assertEqual(1, current.counters["loyalty"])
        self.assertEqual(5, game.state.cards[physical.object_id].counters["loyalty"])
        self.assertEqual(3, game.state.cards[foreign.object_id].counters["loyalty"])
        self.replay(game)

    def test_ordinalempower_copied_or_changed_jace(self):
        game, source, spell = self._ordinal_world(184595)
        physical = self.add(game.engine, "The Theorist, Jace Beleren", seat="C")
        physical.counters["loyalty"] = 5
        copy = self._ordinal_copy(game, physical, "A")
        self._ordinal_cast(game, source, spell)
        game.engine.change_control(source.object_id, "C")
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        current, = self._ordinal_jaces(game)
        self.assertEqual((copy.logical_object_id, 4), (current.logical_object_id, current.counters["loyalty"]))
        self.assertFalse(self._ordinal_jaces(game, "C"))
        self.replay(game)

    def _ordinal_doubled(self, seed):
        game, source, spell = self._ordinal_world(seed)
        self.add(game.engine, "Doubling Season")
        self._ordinal_cast(game, source, spell)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        first, other = self._ordinal_jaces(game)
        self.assertEqual([0, 0], [t.counters.get("loyalty", 0) for t in (first, other)])
        return game, first, other

    def test_ordinalempower_multiple_mandatory_identity(self):
        game, first, other = self._ordinal_doubled(184596)
        for seat, refs in (("B", [first.ref]), ("A", []), ("A", [first.ref, other.ref]),
                           ("A", [other.ref, other.ref]), ("A", ["not-a-token"])):
            self.reject(game, {"action_id": "choose", "objects": refs}, seat=seat)
        command = {"action_id": "choose", "objects": [other.ref]}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.reject(game, command)
        token, = self._ordinal_jaces(game)
        self.assertEqual(other.object_id, token.object_id)
        self.replay(game)

    def test_ordinalempower_creation_and_counter_replacements(self):
        game, first, other = self._ordinal_doubled(184597)
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [first.ref]})
        token, = self._ordinal_jaces(game)
        self.assertEqual((first.object_id, 2), (token.object_id, token.counters["loyalty"]))
        self.assertNotIn(other.object_id, game.state.players["A"].zones["battlefield"])
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_ordinalempower_prevented_loyalty_and_state_actions(self):
        game, source, spell = self._ordinal_world(184598)
        # The opposing replacement halves one counter, rounded down.
        # Solemnity alone would not prohibit loyalty on a planeswalker.
        self.add(game.engine, "Vorinclex, Monstrous Raider", seat="B")
        self._ordinal_cast(game, source, spell)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._ordinal_jaces(game))
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game)

    def test_ordinalempower_replacement_order_recovery(self):
        game, source, spell = self._ordinal_world(184599)
        self.add(game.engine, "Doubling Season")
        self.add(game.engine, "Parallel Lives")
        self._ordinal_cast(game, source, spell)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        for index in (0, 1):
            branch = self.replay(game, load=True)
            options = branch.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            self.assertEqual(2, len(options))
            scenario.accepted_action(self, branch.act, "pilot:A",
                                     {"action_id": "choose", "replacement": options[index]["id"]})
            self.assertEqual("semantic.choice", self.resolve(branch).kind)
            tokens = self._ordinal_jaces(branch)
            self.assertEqual(4, len(tokens))
            chosen = tokens[index]
            branch = self.replay(branch, load=True)
            scenario.accepted_action(self, branch.act, "pilot:A", {"action_id": "choose", "objects": [chosen.ref]})
            survivor, = self._ordinal_jaces(branch)
            self.assertEqual((chosen.logical_object_id, 2), (survivor.logical_object_id, survivor.counters["loyalty"]))
            self.replay(branch)

    def test_ordinalempower_minus_one_private_surveil(self):
        for mill in (False, True):
            with self.subTest(mill=mill):
                game, token = self._ordinal_token(184600 + mill)
                top = game.state.players["A"].zones["library"][-1]
                private = game.state.cards[top].ref
                self.assertEqual({-1}, self.offers(game, token))
                command = {"action_id": self.action_id(game, token, -1), "pay": "auto"}
                self.reject(game, command, seat="D")
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertIn(private, json.dumps(game.packet("pilot:A", full=True)["decision"]))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(json.dumps(private), json.dumps(game.packet(viewer, full=True)))
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": {
                    "top": [] if mill else [private], "graveyard": [private] if mill else [],
                }})
                self.assertEqual("graveyard" if mill else "library", game.state.cards[top].zone)
                self.replay(game)

    def test_ordinalempower_minus_three_private_draw(self):
        game, token = self._ordinal_token(184602)
        token.counters["loyalty"] = 3
        response = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        top = game.state.players["A"].zones["library"][-1]
        command = {"action_id": self.action_id(game, token, -3), "pay": "auto"}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        countered = self.replay(game, load=True)
        self.cast_for(countered, "B", response, [countered.state.stack[-1].ref])
        self.assertIsNone(self.resolve(countered))
        self.assertEqual(top, countered.state.players["A"].zones["library"][-1])
        self.assertIsNone(self.resolve(game))
        self.assertIn(top, game.state.players["A"].zones["hand"])
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(json.dumps(game.state.cards[top].ref), json.dumps(game.packet(viewer, full=True)))
        self.replay(game)
        self.replay(countered)
        for empty in (False, True):
            other, walker = self._ordinal_token(184610 + empty)
            walker.counters["loyalty"] = 3
            if empty:
                for object_id in tuple(other.state.players["A"].zones["library"]):
                    other.engine.move_card(object_id, "graveyard", log=False)
            else:
                self.add(other.engine, "Notion Thief", seat="B")
                previous = other.state.players["B"].zones["library"][-1]
            self.prepare(other)
            self.checkpoint(other)
            scenario.accepted_action(self, other.act, "pilot:A",
                                     {"action_id": self.action_id(other, walker, -3), "pay": "auto"})
            self.resolve(other)
            if empty:
                self.assertNotIn("A", other.engine.active_seats)
            else:
                self.assertIn(previous, other.state.players["B"].zones["hand"])
            self.replay(other)

    def test_ordinalempower_loyalty_timing_and_zero(self):
        game, token = self._ordinal_token(184603)
        self.reject(game, {"action_id": self.action_id(game, token, -3), "pay": "auto"})
        token = game.state.cards[token.object_id]
        token.counters["loyalty"] = 3
        self.prepare(game, actor="A", active="B")
        self.checkpoint(game)
        self.assertFalse(self.offers(game, token))
        self.reject(game, {"action_id": self.action_id(game, token, -1), "pay": "auto"})
        self.prepare(game)
        self.checkpoint(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": self.action_id(game, token, -1), "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        top = game.state.cards[game.state.players["A"].zones["library"][-1]].ref
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": "choose", "cards": {"top": [top], "graveyard": []}})
        self.assertEqual(2, game.state.cards[token.object_id].counters["loyalty"])
        self.assertFalse(self.offers(game, token))
        self.replay(game)

    def _ordinal_program(self):
        from test_controller_creature_keyword_absence import register_card
        record = self.db.lookup("Plan for All Outcomes")
        report, registered = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        cast, = [p for p in registered.programs_for_oracle(record.oracle_id) if p.event == "spell.cast"]
        return record, registered, cast

    def test_ordinalempower_source_and_dependency_controls(self):
        from quorune.rules.capabilities import (
            CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document,
        )
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.token_creation_reflexive import ordinal_empower_dependencies

        record, _, parent = self._ordinal_program()
        profile = "commander_review"
        self.assertTrue(set(ordinal_empower_dependencies()) <= set(parent.capability_dependencies))
        closure = self.registry.closure(parent.capability_dependencies, profile=profile)
        self.assertTrue(closure.trusted)
        for identifier in sorted(closure.reachable):
            with self.subTest(missing=identifier):
                # Withdraw one authority without breaking unrelated aggregates that name it.
                raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
                # Use independent copies of the same rows that supplied the positive binding.
                raw["capabilities"] = self.registry.capabilities()
                row, = (r for r in raw["capabilities"] if r["id"] == identifier)
                self.assertEqual("trusted", row["status"])
                row["status"] = "implemented"
                denied = CapabilityRegistry(raw)
                denied.mark_evidence_verified(self.registry.evidence_fingerprint)
                blocked = denied.closure(parent.capability_dependencies, profile=profile)
                self.assertFalse(blocked.trusted)
                self.assertIn(f"status:{identifier}:implemented", blocked.blockers)
                ir = compile_oracle_card(record, capability_registry=denied, capability_profile=profile)
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(any(n.event == "spell.cast" and n.lowerable and n.exact
                                     for f in ir.faces for n in f.nodes))
        for identifier in ordinal_empower_dependencies():
            deps = tuple(d for d in parent.capability_dependencies if d != identifier)
            mutated = replace(parent, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile=profile).to_dict())
            self.assertFalse(bind_semantic_program_runtime(
                mutated, capability_registry=self.registry, profile=profile)["strict"], identifier)
        self.assertTrue(bind_semantic_program_runtime(
            parent, capability_registry=self.registry, profile=profile)["strict"])

    def test_ordinalempower_ordinal_and_amount_mutants(self):
        from copy import deepcopy
        from quorune.rules import token_creation_reflexive as owner

        _, _, program = self._ordinal_program()
        self.assertTrue(owner.is_closed_empower_jace_program(program))
        for borrowed in (owner.EMPOWER_JACE_CAPABILITY, owner.DRAW_EMPOWER_MODAL_CAPABILITY):
            dependencies = (*program.capability_dependencies, borrowed)
            mixed = replace(program, capability_dependencies=dependencies,
                            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
            self.assertFalse(owner.is_closed_empower_jace_program(mixed))
        for field, value in (("schema_version", True), ("after_creation", 0), ("after_creation", True)):
            effects = deepcopy(list(program.effects))
            effects[0]["empower_jace"][field] = value
            self.assertFalse(owner.is_closed_empower_jace_program(replace(program, effects=effects)))
        for amount in (2, 0, 3, True, "1", 1.0):
            effects = deepcopy(list(program.effects))
            effects[0]["empower_jace"]["amount"] = amount
            self.assertFalse(owner.is_closed_empower_jace_program(replace(program, effects=effects)))
        for number in (2, True, 1.0):
            condition = deepcopy(program.event_condition)
            condition["all"][-1]["value"] = number
            self.assertFalse(owner.is_closed_empower_jace_program(replace(program, event_condition=condition)))
        for wrong in (None, {"all": program.event_condition["all"][:-1]},
                      {"all": program.event_condition["all"][1:]}):
            self.assertFalse(owner.is_closed_empower_jace_program(replace(program, event_condition=wrong)))
        self.assertFalse(owner.is_closed_empower_jace_program(
            replace(program, event="permanent.enter.self", event_condition=None)))
        # Exercise the consuming decoder with a real altered amount, then restore it.
        original = owner.empower_jace_instruction
        def altered(*args, **kwargs):
            return replace(original(*args, **kwargs), amount=2)
        with patch.object(owner, "empower_jace_instruction", side_effect=altered) as changed:
            self.assertFalse(owner.is_closed_empower_jace_program(program))
            changed.assert_called()
        self.assertTrue(owner.is_closed_empower_jace_program(program))

    def test_ordinalempower_child_withdrawal_and_siblings(self):
        from copy import deepcopy
        from quorune.rules.token_creation_reflexive import (
            empower_jace_instruction, is_closed_empower_jace_program, validate_empower_jace_children,
        )

        record, registered, program = self._ordinal_program()
        validate_empower_jace_children(program, registered.get)
        action = empower_jace_instruction(program.effects[0])
        for child in action.abilities:
            with self.assertRaises(ValueError):
                validate_empower_jace_children(
                    program, lambda key: None if key == child.semantic_key else registered.get(key))
        effects = deepcopy(list(program.effects))
        slots = effects[0]["empower_jace"]["characteristics"]["ability_fragments"]
        slots.reverse()
        self.assertFalse(is_closed_empower_jace_program(replace(program, effects=effects)))
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        with patch("quorune.compiler.typed_token_ability_nodes.empower_jace_children", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        self.assertEqual("exact", compile_oracle_card(self.db.lookup("Fatehold Charm"), **options).status)
        for altered in ("your second", "their first"):
            changed = replace(record, oracle_text=record.oracle_text.replace("your first", altered))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        self.replay(self._ordinal_token(184605)[0])

    def _empower_spell(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Fatehold Charm", zone="hand")
        self.assert_closed(game, source)
        return game, source

    def _resolve_empower(self, game, source):
        self.prepare(game, mana={"W": 1, "U": 1})
        self.checkpoint(game)
        option = self.action(game, "A", source)
        scenario.accepted_action(self, game.act, "pilot:A",
            {"action_id": option["id"], "modes": ["mode_1"], "pay": "auto"})
        return self.resolve(game)

    def test_fatehold_create_before_state_actions(self):
        game, source = self._empower_spell(182101)
        physical = self.add(game.engine, "The Theorist, Jace Beleren")
        physical.counters["loyalty"] = 4
        self.assertIsNone(self._resolve_empower(game, source))
        token, = WayOfThePyromancerTests.jaces(self, game)
        self.assertEqual(2, token.counters["loyalty"])
        self.assertEqual(4, game.state.cards[physical.object_id].counters["loyalty"])
        self.assertEqual({-1, -3}, set(self.abilities(game, token)))
        self.assertEqual({"U"}, set(game.engine._effective_card_data(token)["colors"]))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game)

    def test_fatehold_creation_and_counter_replacements(self):
        from quorune.engine import CommanderEngine

        game, source = self._empower_spell(182102)
        self.add(game.engine, "Doubling Season")
        self.assertEqual("semantic.choice", self._resolve_empower(game, source).kind)
        first, second = WayOfThePyromancerTests.jaces(self, game)
        self.assertEqual([0, 0], [card.counters.get("loyalty", 0) for card in (first, second)])
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [second.ref]})
        survivor, = WayOfThePyromancerTests.jaces(self, game)
        self.assertEqual((second.object_id, 4), (survivor.object_id, survivor.counters["loyalty"]))
        self.assertNotIn(first.object_id, game.state.players["A"].zones["battlefield"])
        self.replay(game)

        game, source = self._empower_spell(182103)
        top = game.state.players["A"].zones["library"][-1]
        with patch.object(CommanderEngine, "create_token", return_value=()) as prevented:
            self.assertIsNone(self._resolve_empower(game, source))
            prevented.assert_called_once()
        self.assertIn(top, game.state.players["A"].zones["hand"])
        self.assertFalse(WayOfThePyromancerTests.jaces(self, game))
        self.assertFalse(game.state.stack)

    def test_fatehold_existing_and_copied_tokens(self):
        game, source = self._empower_spell(182104)
        physical = self.add(game.engine, "The Theorist, Jace Beleren", seat="B")
        physical.counters["loyalty"] = 5
        ref, = game.engine.create_token("A", name="", copy_of=physical.ref)
        copy = game.engine._resolve_object("A", ref, zones={"battlefield"})
        copy.counters["loyalty"] = 3
        self.assertIsNone(self._resolve_empower(game, source))
        survivor, = WayOfThePyromancerTests.jaces(self, game)
        self.assertEqual((copy.logical_object_id, 5), (survivor.logical_object_id, survivor.counters["loyalty"]))
        self.assertEqual(5, game.state.cards[physical.object_id].counters["loyalty"])
        self.replay(game)

    def test_fatehold_mandatory_choice_and_identity(self):
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
        from quorune.semantic_choices.public_selection import PublicObjectChoiceHandler
        from quorune.semantic_choices.context import ChoiceStackView
        from quorune.semantic_runtime.context import SemanticSourceContext

        game, source = self._empower_spell(182105)
        self.add(game.engine, "Doubling Season")
        self.assertEqual("semantic.choice", self._resolve_empower(game, source).kind)
        first, second = WayOfThePyromancerTests.jaces(self, game)
        for actor, ids in (("D", [first.ref]), ("A", [second.ref, second.ref]), ("A", [first.ref, second.ref]),
                           ("A", []), ("A", [source.ref])):
            self.reject(game, {"action_id": "choose", "objects": ids}, seat=actor)
        command = {"action_id": "choose", "objects": [first.ref]}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.reject(game, command)
        self.replay(game)

        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "resolve"]
        effect = FrozenMap({**program.target_schema["modes"]["mode_1"]["effects"][1],
                            "player": "A", "source": source.ref})
        one = ChoiceObjectView("one", "j1", "Jace", "A", "A", "battlefield", token=True,
                               types=("planeswalker",), subtypes=("jace",), logical_object_id="one:1")
        two = replace(one, object_id="two", ref="j2", logical_object_id="two:1")
        stack = ChoiceStackView("stack-1", "A", "Empower", program.key, (), ("mode_1",), kind="spell")
        query = SnapshotSemanticChoiceQuery(seat_order=tuple("ABCD"), active_order=tuple("ABCD"),
            stack_rows=(stack,), object_rows=(one, two), resolution_source=SemanticSourceContext("stack-1"))
        context = SemanticChoiceContext(actor="A", stack_ref="stack-1", stack_controller="A", stack_label="Empower",
            semantic_program_id=program.key, semantic_program_version=program.version, source_ref=source.ref,
            card_ref=source.ref, query=query)
        handler = PublicObjectChoiceHandler()
        plan = handler.prepare(effect, context)
        self.assertEqual(("j1", "j2"), plan.request.choice.legal_refs)
        self.assertFalse(plan.preparation_intents)
        frame = SemanticChoiceFrame(program.key, program.version, "stack-1", 1, "A")
        pending = SemanticChoiceContinuation(handler.handler_id, handler.schema_version, "stack-1",
            plan.continuation_effect, (), None, "", frame).with_pending_choice("one-choice")
        answer = {"objects": ["j2"]}
        for changed in (replace(two, logical_object_id="two:2"), replace(two, controller="D"),
                        replace(two, phased_out=True), replace(two, token=False), replace(two, types=("creature",))):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(pending, answer, replace(query, object_rows=(one, changed)))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, answer, replace(query, resolution_source=SemanticSourceContext("stack-2")))
        for stale in ((), (replace(stack, controller="B"),), (replace(stack, modes=("mode_3",)),),
                      (replace(stack, semantic_key="other"),), (stack, stack)):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(pending, answer, replace(query, stack_rows=stale))
        placement, = handler.complete(pending, answer, query).intents
        self.assertEqual((("j2",), 2), (placement.object_refs, placement.amount))

    def test_fatehold_surveil_and_loyalty_costs(self):
        for mill in (False, True):
            with self.subTest(mill=mill):
                game, source = self._empower_spell(182106 + mill)
                self.assertIsNone(self._resolve_empower(game, source))
                token, = WayOfThePyromancerTests.jaces(self, game)
                top_id = game.state.players["A"].zones["library"][-1]
                private = game.state.cards[top_id]
                self.assertEqual({-1}, self.offers(game, token))
                self.reject(game, {"action_id": self.action_id(game, token, -3), "pay": "auto"})
                command = {"action_id": self.action_id(game, token, -1), "pay": "auto"}
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(1, game.state.cards[token.object_id].counters["loyalty"])
                self.assertEqual("activated_ability", game.state.stack[-1].kind)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertIn(private.ref, json.dumps(game.packet("pilot:A", full=True)["decision"]))
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(json.dumps(private.ref), json.dumps(game.packet(principal, full=True)))
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose",
                    "cards": {"top": [] if mill else [private.ref], "graveyard": [private.ref] if mill else []}})
                self.assertEqual("graveyard" if mill else "library", game.state.cards[top_id].zone)
                self.assertFalse(self.offers(game, token))
                self.reject(game, command)
                self.replay(game)

        game, source = self._empower_spell(182108)
        self.prepare(game, actor="A", active="B", mana={"W": 1, "U": 1})
        self.checkpoint(game)
        scenario.accepted_action(self, game.act, "pilot:A",
            {"action_id": self.action(game, "A", source)["id"], "modes": ["mode_1"], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        token, = WayOfThePyromancerTests.jaces(self, game)
        self.assertFalse(self.offers(game, token))
        self.reject(game, {"action_id": self.action_id(game, token, -1), "pay": "auto"})
        self.replay(game)

    def test_fatehold_draw_at_zero_and_countered_activation(self):
        game, source = self._empower_spell(182109)
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.assertIsNone(self._resolve_empower(game, source))
        token, = WayOfThePyromancerTests.jaces(self, game)
        token.counters["loyalty"] = 3
        game.state.players["B"].mana_pool.update(U=1)
        self.prepare(game)
        self.checkpoint(game)
        self.assertIn(-3, self.offers(game, token))
        top_id = game.state.players["A"].zones["library"][-1]
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": self.action_id(game, token, -3), "pay": "auto"})
        activation = game.state.stack[-1]
        self.assertEqual("activated_ability", activation.kind)
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        cancelled = self.replay(game, load=True)
        self.cast_for(cancelled, "B", stifle, [activation.ref])
        self.assertIsNone(self.resolve(cancelled))
        self.assertEqual(top_id, cancelled.state.players["A"].zones["library"][-1])
        self.assertNotIn(token.object_id, cancelled.state.players["A"].zones["battlefield"])
        self.replay(cancelled)
        self.assertIsNone(self.resolve(game))
        self.assertIn(top_id, game.state.players["A"].zones["hand"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(json.dumps(game.state.cards[top_id].ref), json.dumps(game.packet(principal, full=True)))
        self.replay(game)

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
                scenario.prepare_checkpoint(self, game, jace)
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
        scenario.prepare_checkpoint(self, game, mana={"C": 8, "R": 1, "U": 2})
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
        result = scenario.accepted_action(self, game.act, "pilot:A", {**blaze, "x": 0})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["D"].life)
        rift = {**spell("Cyclonic Rift"), "targets": [targets[0].ref]}
        self.reject(game, {**rift, "cost_option": "overload", "targets": []})
        result = scenario.accepted_action(self, game.act, "pilot:A", rift)
        pending = self.actions(game)
        self.assertFalse(any(row.get("card") == current["Bone Splinters"].ref for row in pending))
        self.assertIsNone(self.resolve(game))
        splinters = {**spell("Bone Splinters"), "targets": [targets[1].ref]}
        self.reject(game, splinters)
        result = scenario.accepted_action(self, game.act, "pilot:A", {**splinters, "sacrifice_cards": [payment.ref]})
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
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "search_cards": []})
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
        result = scenario.accepted_action(self, game.act, "pilot:A", prototype_command)
        self.assertIsNone(self.resolve(game))
        prototyped = game.engine._effective_card_data(game.state.cards[prototype.object_id])
        self.assertEqual((3, ["W"], "1", "1"),
                         (prototyped["mana_value"], prototyped["colors"], prototyped["power"], prototyped["toughness"]))
        _, x_command = cast_action(ballista)
        self.reject(game, {**x_command, "x": 1})
        result = scenario.accepted_action(self, game.act, "pilot:A", {**x_command, "x": 0})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[ballista.object_id].zone)
        _, mandatory = cast_action(masticore)
        self.reject(game, mandatory)
        result = scenario.accepted_action(self, game.act, "pilot:A", {**mandatory, "discard_cards": [price.ref]})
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
    setUpClass = native_fixture.bound_native_database_setup(
        filename="ugin-loyalty.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "ugin-spirit-dragon-cards.json",
        ),
        deck_name="Loyalty exile and private entry",
        land_count=32,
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
        result = scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": "choose", **fields})

    def reject(self, game, seat, **command):
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action_without_message(self, game.act, f"pilot:{seat}", command)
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
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action_id, "x": 2, "pay": "auto"})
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
        scenario.prepare_checkpoint(self, game)
        before_life = game.state.players["A"].life
        before_library = len(game.state.players["A"].zones["library"])
        before_hand = set(game.state.players["A"].zones["hand"])
        action_id = self.activation_id(game, ugin, -10)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action_id, "pay": "auto"})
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
        attach_fixture_db_deck(
            cls,
            path,
            "Chandra's live loyalty",
            commander='Isamaru, Hound of Konda',
        )

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def world(self, seed):
        game = self.session(seed)
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"][3:]):
                game.engine.move_card(object_id, "library", log=False)
        return game

    def act(self, game, actor, action, **response):
        accepted = scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": action, **response})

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
        # Leave the exiled land as the unique green source for the later cast.
        bare.tapped = signet.tapped = True
        for card, count in ((chandra, 1), (garruk, 3), (ring, 2), (signet, 1), (foreign, 3)):
            card.counters["loyalty"] = count
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "graveyard", log=False)
        land = self.add(game.engine, "Forest", zone="library", ref="chandra-hidden-land")
        creature = self.add(game.engine, "Llanowar Elves", zone="library", ref="chandra-hidden-creature")
        unused = self.add(game.engine, "Lightning Bolt", zone="library", ref="chandra-hidden-remaining")
        for card in (land, creature, unused):
            card.known_to = []
        scenario.prepare_checkpoint(self, game, chandra)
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

        scenario.prepare_checkpoint(self, game)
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
        native_fixture.finish_native_database(cls, db, deck_name='Way of the Pyromancer', land='Generic Bound Plains')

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

    def _empower_program(self):
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Way of the Pyromancer", fuzzy=False)
        report, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = registry.programs_for_oracle(card.oracle_id)
        outer, = (program for program in programs if program.event == "permanent.enter.self")
        return outer

    def test_empower_three_preserves_the_amount_across_creation_and_choice(self):
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.token_creation_reflexive import empower_jace_effect, empower_jace_instruction
        from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
        from quorune.semantic_choices.public_selection import PublicObjectChoiceHandler

        handler = PublicObjectChoiceHandler()
        outer = self._empower_program()
        fragments = empower_jace_instruction(outer.effects[0]).token["ability_fragments"]
        effect = FrozenMap(empower_jace_effect(fragments, player="A", source="way", amount=3))
        first = ChoiceObjectView("one", "j1", "Jace", "A", "A", "battlefield", token=True,
                                 types=("planeswalker",), subtypes=("jace",), logical_object_id="one:1")
        second = replace(first, object_id="two", ref="j2", logical_object_id="two:1")
        seats = tuple("ABCD")
        query = SnapshotSemanticChoiceQuery(seat_order=seats, active_order=seats, object_rows=(
            replace(first, token=False), replace(second, controller="B"),
        ))
        context = SemanticChoiceContext(actor="A", stack_ref="s", stack_controller="A", stack_label="Empower Jace",
            semantic_program_id=outer.key, semantic_program_version=outer.version, source_ref="way", card_ref=None,
            query=query)
        plan = handler.prepare(effect, context)
        creation, = plan.preparation_intents
        self.assertEqual(("A", 1), (creation.controller, creation.quantity))
        token = creation.characteristics
        self.assertEqual(("Token Planeswalker — Jace", ("U",), "0"),
                         (token["type_line"], token["colors"], token["loyalty"]))
        self.assertEqual(fragments, token["ability_fragments"])
        after, = plan.auto_continue.prepend_effects
        action = empower_jace_instruction(after, runtime=True)
        self.assertTrue(action.after_creation)
        self.assertEqual(3, action.amount)
        self.assertEqual([-3, -1], sorted(child.loyalty_delta for child in action.abilities))
        bound = FrozenMap({**after, "player": "A", "source": "way"})
        self.assertFalse(handler.prepare(bound, context).preparation_intents)

        single = replace(context, query=replace(query, object_rows=(first,)))
        for stage in (effect, bound):
            placement, = handler.prepare(stage, single).preparation_intents
            self.assertEqual((("j1",), "loyalty", 3, "way"),
                             (placement.object_refs, placement.counter_name, placement.amount, placement.source_ref))
        doubled = replace(query, object_rows=(second, first))
        offer = handler.prepare(bound, replace(context, query=doubled))
        self.assertEqual(("j1", "j2"), offer.request.choice.legal_refs)
        self.assertFalse(offer.preparation_intents)
        frame = SemanticChoiceFrame(outer.key, outer.version, "s", 0, "A")
        pending = SemanticChoiceContinuation(
            handler.handler_id, handler.schema_version, "s", offer.continuation_effect, (), None, "", frame,
        ).with_pending_choice("decision-3")
        continuation = SemanticChoiceContinuation.from_dict(json.loads(json.dumps(pending.to_dict())))
        self.assertEqual(pending, continuation)
        response = {"objects": ["j2"]}
        for invalid in (replace(second, logical_object_id="two:2"), replace(second, controller="D"),
                        replace(second, phased_out=True), replace(second, token=False),
                        replace(second, types=("creature",)), replace(second, subtypes=("other",))):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, response, replace(query, object_rows=(invalid, first)))
        for invalid_refs in ([], ["j3"], ["j1", "j2"], ["j2", "j2"]):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, {"objects": invalid_refs}, doubled)
        self.assertEqual(offer.continuation_effect, continuation.effect)
        chosen, = handler.complete(continuation, response, doubled).intents
        self.assertEqual((("j2",), 3), (chosen.object_refs, chosen.amount))
        zero = FrozenMap(empower_jace_effect(fragments, player="A", source="way", amount=0))
        self.assertFalse(handler.prepare(zero, single).preparation_intents)
        self.assertEqual(1, len(handler.prepare(zero, context).preparation_intents))
        zero_offer = handler.prepare(zero, replace(context, query=doubled))
        self.assertEqual(("j1", "j2"), zero_offer.request.choice.legal_refs)
        zero_pending = replace(continuation, effect=zero_offer.continuation_effect)
        self.assertFalse(handler.complete(zero_pending, response, doubled).intents)

    def test_empower_amount_rejects_schema_drift_and_legacy_authority(self):
        from types import SimpleNamespace
        from quorune.replacement.immutable import FrozenMap, thaw_value
        from quorune.rules.token_creation_reflexive import (
            EMPOWER_JACE_AMOUNT_CAPABILITY, EMPOWER_JACE_FIELD, bind_empower_jace, empower_jace_effect,
            empower_jace_instruction, empower_jace_runtime_dependencies, is_closed_empower_jace_program,
        )

        outer = self._empower_program()
        legacy = empower_jace_instruction(outer.effects[0])
        self.assertEqual(2, legacy.amount)
        self.assertNotIn("amount", outer.effects[0][EMPOWER_JACE_FIELD])
        explicit = FrozenMap(empower_jace_effect(legacy.token["ability_fragments"], amount=3))
        changed = replace(outer, effects=[thaw_value(explicit)])
        self.assertIn(EMPOWER_JACE_AMOUNT_CAPABILITY, empower_jace_runtime_dependencies(changed))
        self.assertFalse(is_closed_empower_jace_program(changed))
        host = SimpleNamespace(semantics={outer.key: outer}, semantic_program_is_current_trusted=lambda p: p is outer)
        item = SimpleNamespace(semantic_key=outer.key, context={"currently_resolving": True})
        with self.assertRaisesRegex(ValueError, "amount"):
            bind_empower_jace(host, item, explicit)
        for value in (None, -1, True, 3.0, "3", 2):
            drift = thaw_value(explicit)
            drift[EMPOWER_JACE_FIELD]["amount"] = value
            with self.assertRaises(ValueError):
                empower_jace_instruction(drift)
        for version in (1, 3, True):
            drift = thaw_value(explicit)
            drift[EMPOWER_JACE_FIELD]["schema_version"] = version
            with self.assertRaises(ValueError):
                empower_jace_instruction(drift)
        drift = thaw_value(explicit)
        del drift[EMPOWER_JACE_FIELD]["amount"]
        with self.assertRaises(ValueError):
            empower_jace_instruction(drift)

    def test_empower_compiler_never_borrows_two_counter_permission(self):
        from quorune.rules import token_creation_reflexive as owner

        card = self.db.lookup("Way of the Pyromancer", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for amount in ("3", "0", "12", "03", "-1", "X", "3.5"):
            text = f"When Way of the Pyromancer enters, empower Jace {amount}."
            with self.subTest(amount=amount), patch.object(
                owner, "empower_jace_dependencies", wraps=owner.empower_jace_dependencies
            ) as dependencies:
                ir = compile_oracle_card(replace(card, oracle_text=text), **options)
                if amount in ("3", "0", "12"):
                    dependencies.assert_any_call(int(amount))
                else:
                    dependencies.assert_not_called()
                self.assertNotEqual("exact", ir.status)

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
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
        self.cast_for(game, "A", way)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        first, second = self.jaces(game)
        self.assertEqual([0, 0], [card.counters.get("loyalty", 0) for card in (first, second)])
        def projections(session):
            views = []
            for seat in "ABCD":
                packet = session.packet("pilot:" + seat, full=True)
                self.assertNotIn(private.ref, json.dumps(packet))
                self.assertNotIn("_empower_jace_candidates", json.dumps(packet))
                decision = packet.get("decision") or {}
                choices = (decision.get("ctx") or {}).get("objects") or ()
                views.append((decision.get("kind"), tuple(row["id"] for row in choices)))
            return views

        offered = projections(game)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({first.ref, second.ref}, {row["id"] for row in ctx["objects"]})
        self.act(game, "B", {"action_id": "choose", "objects": [second.ref]}, accepted=False)
        self.act(game, "A", {"action_id": "choose", "objects": []}, accepted=False)
        game = self.replay(game, load=True)
        self.assertEqual(offered, projections(game))
        self.act(game, "A", {"action_id": "choose", "objects": [second.ref]})
        only, = self.jaces(game)
        self.assertEqual((second.object_id, 4), (only.object_id, only.counters["loyalty"]))
        self.assertNotIn(first.object_id, game.state.players["A"].zones["battlefield"])

        self.act(game, "A", {"action_id": "choose", "objects": [second.ref]}, accepted=False)
        committed = projections(game)
        drawing = self.replay(game, load=True)
        self.assertEqual(committed, projections(drawing))
        self.assertEqual(4, self.current(drawing, only).counters["loyalty"])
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

        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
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
        token = empower_jace_instruction(outer.effects[0]).token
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
        attach_fixture_db_deck(
            cls,
            database,
            'Original reach loyalty witnesses',
            commander='Synthetic Reach Captain',
            land='Synthetic Reach Country',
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
        scenario.prepare_checkpoint(self, game)
        action = self._activation(game, source)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "x": 3})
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


CHANDRA_AWAKENED_INFERNO = "Chandra, Awakened Inferno"


class LoyaltyDeathExileTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='loyalty.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'inherited-rule-composition-cards.json',
            'frenzied-baloth-cards.json',
            'pinned-ci-backfill-part-01-cards.json',
        ),
        deck_name='Loyalty',
    )

    def source(self, game, zone="battlefield"):
        source = self.add(game.engine, CHANDRA_AWAKENED_INFERNO, zone=zone)
        if zone == "battlefield":
            source.counters["loyalty"] = 6
            source.annotations["loyalty_initialized"] = True
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        return source

    def reject(self, game, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_counterspell_still_draws_privately_then_sweep_excludes_elementals(self):
        game = self.session(38933)
        source = self.source(game, "hand")
        dismiss = self.add(game.engine, "Dismiss", seat="B", zone="hand")
        secret = self.add(game.engine, "Plains", seat="B", zone="library", ref="secret-dismiss-result")
        bear = self.add(game.engine, "Grizzly Bears", seat="C")
        air = self.add(game.engine, "Air Elemental", seat="B")
        self.prepare(game, mana={"C": 4, "R": 2})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.cast_for(game, "B", dismiss, [game.state.stack[-1].ref])
        self.resolve_top(game)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual("hand", game.state.cards[secret.object_id].zone)
        self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:C", full=True)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        response = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"activate:{source.ref}:ab3"})
        self.assertEqual(3, game.state.cards[source.object_id].counters["loyalty"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual(0, game.state.cards[air.object_id].marked_damage)
        self.replay(game, load=True)

    def test_each_opponent_owns_an_independent_upkeep_emblem(self):
        game = self.session(38938)
        source = self.source(game)
        scenario.prepare_checkpoint(self, game)
        action = {"action_id": f"activate:{source.ref}:ab2"}
        result = scenario.accepted_action(self, game.act, "pilot:A", action)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(8, game.state.cards[source.object_id].counters["loyalty"])
        self.reject(game, action)
        for seat in "ABCD":
            emblems = [game.state.cards[key] for key in game.state.players[seat].zones["command"]
                       if game.state.cards[key].oracle_id.startswith("custom-emblem:")]
            self.assertEqual([] if seat == "A" else [seat], [card.owner for card in emblems])
        game = self.replay(game, load=True)
        self.until(game, lambda session: session.state.active_player == "B" and bool(session.state.stack))
        self.assertEqual(["B"], [item.controller for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 39, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_actual_damage_marks_only_that_permanent_even_if_destroyed_later(self):
        for amount in (0, 1, 6):
            with self.subTest(amount=amount):
                game = self.session(38940 + amount)
                source = self.source(game)
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                murder = self.add(game.engine, "Murder", zone="hand")
                scenario.prepare_checkpoint(self, game, mana={"C": 1, "B": 2})
                command = {"action_id": f"activate:{source.ref}:ab4", "x": amount, "targets": [bear.ref]}
                self.reject(game, {**command, "x": 7})
                self.reject(game, {**command, "targets": ["B"]})
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(amount, game.state.stack[-1].x_value)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if amount < 2:
                    self.assertEqual(amount, game.state.cards[bear.object_id].marked_damage)
                    self.cast_for(game, "A", murder, [bear.ref])
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if amount else "graveyard", game.state.cards[bear.object_id].zone)
                self.replay(game, load=True)
