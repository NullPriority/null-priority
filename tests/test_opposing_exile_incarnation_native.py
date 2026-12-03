from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.impulse_access_model import ImpulseAccessDuration
from quorune.mana_restrictions import (
    exile_play_mana_mode, exile_play_mana_spend_context, mana_restriction_allows, spell_mana_spend_context,
)
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy
from quorune.opponent_library_exile_model import each_opponent_top_exile_effect, validate_each_opponent_top_exile
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OpposingExileIncarnationNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "opposing-exile-incarnation.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json",
            "graveyard-mana-value-reanimation-cards.json",
            "activation-paid-creature-subtype-cards.json",
            "cast-target-copy-cards.json",
            "fixed-resolution-mana-cards.json",
            "defending-player-top-library-exile-cards.json",
            "controller-life-loss-draw-cards.json",
            "madcap-jester-cards.json",
            "opposing-exile-incarnation-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        Deck = DeckDefinition
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Opposing exile witness", [
            DeckEntry(commander, 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], [commander])
        cls.registry = load_default_capability_registry()

    def top(self, game, name, seat, ref):
        card = self.add(game.engine, name, zone="library", seat=seat, ref=ref)
        card.known_to.clear()
        card.revealed_to.clear()
        self.assertEqual(card.object_id, game.state.players[seat].zones["library"][-1])
        return card

    def actions(self, game, seat):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def action_ids(self, game, seat):
        return {row["id"] for row in self.actions(game, seat)}

    def command(self, game, seat, response):
        result = game.act("pilot:" + seat, response)
        self.assertTrue(result.ok, result.summary)
        return result

    def tap(self, game, card, seat="A"):
        prefix = "activate:" + card.ref + ":"
        action, = [key for key in self.action_ids(game, seat) if key.startswith(prefix)]
        self.command(game, seat, {"action_id": action})

    def order_pending_triggers(self, game, seat):
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
        self.command(game, seat, {"action_id": "order", "triggers": refs})

    def next_main(self, game, turn, seat):
        def main_reached(current):
            decision = current.state.pending_decision
            return (decision is not None and decision.kind == "priority" and current.state.turn_sequence > turn
                    and current.state.active_player == seat and current.state.phase == "precombat_main")

        def discard_reached(current):
            decision = current.state.pending_decision
            return decision is not None and decision.kind == "cleanup.discard"

        for _ in range(12):
            if main_reached(game):
                return
            current_turn = game.state.turn_sequence
            self.until(game, lambda current: main_reached(current) or discard_reached(current)
                       or current.state.turn_sequence > current_turn)
            if main_reached(game):
                return
            if not discard_reached(game):
                continue
            principal = game.pending_principals()[0]
            context = game.packet(principal, full=True)["decision"]["ctx"]
            cards = [row["id"] for row in context["hand"][:context["count"]]]
            result = game.act(principal, {"action_id": "discard", "cards": cards})
            self.assertTrue(result.ok, result.summary)
        self.fail("The next main phase was not reached")

    def test_printed_scopes_and_malformed_play_instruction(self):
        original = self.db.lookup("Brainstealer Dragon")
        registry = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        accepted = compile_oracle_card(original, **registry)
        self.assertEqual("exact", accepted.status, accepted.material_residuals)
        for current, drift in (
            ("your end step", "each end step"),
            ("any color to cast", "any type to cast"),
            ("nonland permanent", "creature"),
            ("under your control", "under its owner's control"),
            ("they lose life", "you lose life"),
        ):
            with self.subTest(drift=drift):
                self.assertIn(current, original.oracle_text)
                card = replace(original, oracle_text=original.oracle_text.replace(current, drift))
                result = compile_oracle_card(card, **registry)
                if drift == "you lose life":
                    self.assertEqual("exact", result.status)
                    entry, = [node for face in result.faces for node in face.nodes if node.event == "permanent.enter"]
                    self.assertEqual("$controller", entry.effects[0]["player"])
                    self.assertNotIn("life.loss.opposing_owner_entry_mana_value", entry.capability_dependencies)
                else:
                    self.assertNotEqual("exact", result.status)
        descriptor = each_opponent_top_exile_effect(grant_incarnation_play=True)
        self.assertTrue(validate_each_opponent_top_exile(descriptor))
        for drift in ({"schema_version": True}, {"schema_version": -1}, {"controller": "B"}, {"exile_face_down": True}):
            with self.subTest(drift=drift), self.assertRaises(ValueError):
                validate_each_opponent_top_exile({**descriptor, **drift})

    def test_color_policy_is_caster_scoped_and_preserves_restrictions(self):
        spell = spell_mana_spend_context("Instant")
        color_context = exile_play_mana_spend_context(spell, "A", color_only=True)
        type_context = exile_play_mana_spend_context(spell, "A")
        self.assertIsNone(exile_play_mana_mode(spell, "A"))
        self.assertIsNone(exile_play_mana_mode(color_context, "B"))
        self.assertIs(exile_play_mana_mode(color_context, "A"), ManaSpendingMode.ANY_COLOR)
        self.assertIs(exile_play_mana_mode(type_context, "A"), ManaSpendingMode.ANY_TYPE)
        self.assertIsNone(exile_play_mana_mode(color_context + ";exile-play-caster=42", "A"))
        self.assertFalse(mana_restriction_allows("creature_spell_only", color_context))
        creature = exile_play_mana_spend_context(spell_mana_spend_context("Creature — Cat"), "A", color_only=True)
        self.assertTrue(mana_restriction_allows("creature_spell_only", creature))
        policy = ManaSpendingPolicy(frozenset({exile_play_mana_mode(color_context, "A")}))
        self.assertIsNone(policy.allocate({"W": 2}, {"C": 1, "GENERIC": 1}))
        self.assertEqual(2, policy.allocate({"W": 2}, {"U": 1, "GENERIC": 1})["W"])

    def test_actual_end_step_grant_outlives_source_and_finite_any_type_grant(self):
        game = self.session(607222101)
        dragon = self.add(game.engine, "Brainstealer Dragon")
        jester = self.add(game.engine, "The Madcap Jester")
        plains = [self.add(game.engine, "Plains", ref=f"exile-scope-plains-{i}") for i in range(2)]
        spare_plains = self.add(game.engine, "Plains", ref="exile-scope-spare-plains")
        swords = self.add(game.engine, "Swords to Plowshares", zone="hand")
        island = self.add(game.engine, "Island", seat="B")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        bear = self.top(game, "Grizzly Bears", "B", "exile-scope-bear")
        colorless = self.top(game, "Spatial Contortion", "D", "exile-scope-colorless")
        for object_id in tuple(game.state.players["C"].zones["library"]):
            game.engine.move_card(object_id, "graveyard", reason="Prepare empty opposing library")
        for card in (dragon, jester, bounce, bear, colorless, swords):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)

        self.until(game, lambda s: s.state.step == "end_step" and self.trigger_count(s, dragon) == 1)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.tap(game, island, "B")
        self.cast_for(game, "B", bounce, [dragon.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[dragon.object_id].zone)
        for seat in "ABCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True), sort_keys=True)
            for card in (bear, colorless):
                self.assertNotIn(card.ref, packet)
                self.assertNotIn(card.object_id, packet)

        self.resolve_top(game)
        current_bear = game.state.cards[bear.object_id]
        original_exile_incarnation = current_bear.logical_object_id
        current_colorless = game.state.cards[colorless.object_id]
        self.assertEqual([("exile", "B", False), ("exile", "D", False)], [
            (card.zone, card.owner, card.face_down) for card in (current_bear, current_colorless)
        ])
        for seat in "ABCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True), sort_keys=True)
            self.assertIn(bear.ref, packet)
            self.assertIn(colorless.ref, packet)
        self.assertFalse(game.state.players["C"].zones["exile"])
        permission = game.engine._temporary_play_permission("A", current_bear)
        self.assertEqual("while_exiled", permission["duration"])
        self.assertIsNone(game.engine._temporary_play_permission("B", current_bear))

        self.order_pending_triggers(game, "A")
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        initial = game.state.turn_sequence
        self.next_main(game, initial, "A")
        for land in plains:
            self.tap(game, land)
        self.assertEqual(2, game.state.players["A"].mana_pool["W"])
        self.assertIn("cast:" + colorless.ref, self.action_ids(game, "A"))
        grant = game.engine._temporary_play_permission("A", game.state.cards[colorless.object_id])
        self.assertEqual(ImpulseAccessDuration.END_OF_NEXT_TURN.value, grant["duration"])

        self.next_main(game, game.state.turn_sequence, "A")
        for land in plains:
            self.tap(game, land)
        self.assertEqual(2, game.state.players["A"].mana_pool["W"])
        current_colorless = game.state.cards[colorless.object_id]
        grant = game.engine._temporary_play_permission("A", current_colorless)
        self.assertEqual("while_exiled", grant["duration"])
        self.assertNotIn("cast:" + colorless.ref, self.action_ids(game, "A"))
        rejected = {
            "action_id": "cast:" + colorless.ref, "targets": [jester.ref],
            "pay": "manual", "payment": {"W": 2},
        }
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", rejected).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIn("cast:" + bear.ref, self.action_ids(game, "A"))
        self.command(game, "A", {"action_id": "cast:" + bear.ref, "pay": "manual", "payment": {"W": 2}})
        item = game.state.stack[-1]
        self.assertEqual(("W",), tuple(item.mana_colors_spent))
        self.assertIsNone(self.resolve(game))
        current_bear = game.state.cards[bear.object_id]
        self.assertEqual(("battlefield", "B", "A"), (current_bear.zone, current_bear.owner, current_bear.controller))
        self.assertIsNone(game.engine._temporary_play_permission("A", current_bear))
        self.tap(game, spare_plains)
        self.cast_for(game, "A", swords, [current_bear.ref])
        self.resolve_top(game)
        later_exile = game.state.cards[bear.object_id]
        self.assertEqual("exile", later_exile.zone)
        self.assertNotEqual(original_exile_incarnation, later_exile.logical_object_id)
        self.assertIsNone(game.engine._temporary_play_permission("A", later_exile))
        self.assertNotIn("cast:" + bear.ref, self.action_ids(game, "A"))
        self.assertNotIn("cast:" + colorless.ref, self.action_ids(game, "D"))
        self.replay(game, load=True)

    def test_actual_opposing_entry_retains_owner_and_latest_departing_copy_mana_value(self):
        game = self.session(607222102)
        dragon = self.add(game.engine, "Brainstealer Dragon")
        owner_bear = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B")
        own_bear = self.add(game.engine, "Grizzly Bears", zone="hand", ref="our-entry")
        hill = self.add(game.engine, "Hill Giant", seat="C")
        land = self.add(game.engine, "Dryad Arbor", zone="graveyard", seat="D")
        land_raise = self.add(game.engine, "Reanimate", zone="hand", ref="reanimate-land")
        raise_bear = self.add(game.engine, "Reanimate", zone="hand", ref="reanimate-foreign-bear")
        copy = self.add(game.engine, "Cytoshape", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        blink_mana = self.add(game.engine, "Plains", ref="blink-plain")
        opponent_blink = self.add(game.engine, "Cloudshift", zone="hand", seat="B", ref="their-own-blink")
        opponent_creature = self.add(game.engine, "Hill Giant", seat="B", ref="their-own-creature")
        for card in (dragon, owner_bear, own_bear, hill, land, land_raise, raise_bear, copy, blink, opponent_blink):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["W"] = 1
        self.prepare(game, mana={"B": 2, "W": 1, "G": 2, "U": 1, "C": 2})
        self.checkpoint(game)

        self.cast_for(game, "B", opponent_blink, [opponent_creature.ref])
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, dragon))

        self.cast_for(game, "A", own_bear)
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, dragon))
        self.cast_for(game, "A", land_raise, [land.ref])
        self.resolve_top(game)
        current_land = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", "D", "A"), (current_land.zone, current_land.owner, current_land.controller))
        self.assertEqual(0, self.trigger_count(game, dragon))

        self.cast_for(game, "A", raise_bear, [owner_bear.ref])
        self.resolve_top(game)
        entrant = game.state.cards[owner_bear.object_id]
        self.assertEqual(("battlefield", "B", "A"), (entrant.zone, entrant.owner, entrant.controller))
        self.assertEqual(1, self.trigger_count(game, dragon))
        first = game.state.stack[-1]
        self.assertEqual(("A", "B", 2), (first.controller, first.context["owner"], first.context["mana_value"]))

        self.cast_for(game, "A", copy, [entrant.ref])
        decision = self.resolve(game)
        self.assertEqual(["A"], decision.actors)
        self.command(game, "A", {"action_id": "choose", "card": hill.ref})
        self.assertEqual(4, game.engine._effective_card_data(entrant)["mana_value"])
        self.tap(game, blink_mana)
        self.cast_for(game, "A", blink, [entrant.ref])
        self.resolve_top(game)
        returned = game.state.cards[entrant.object_id]
        self.assertNotEqual(first.context["card_object_identity"], returned.logical_object_id)
        self.assertEqual(2, game.engine._effective_card_data(returned)["mana_value"])
        self.assertEqual(2, self.trigger_count(game, dragon))
        self.assertEqual(40, game.state.players["B"].life)
        game = self.replay(game, load=True)

        self.resolve_top(game)
        self.assertEqual(38, game.state.players["B"].life)
        self.resolve_top(game)
        self.assertEqual({"A": 38, "B": 34, "C": 40, "D": 40},
                         {seat: player.life for seat, player in game.state.players.items()})
        self.replay(game, load=True)


class TargetedOpponentTopBatchPlayTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False
    profile = "commander_review"
    captain = "Quartz Field Steward"
    land = "Quartz Approach"
    front = "Quartz Market Survey"
    back = "Quartz Turnpike"
    source = front + " // " + back
    caster_test = "Quartz Counterweight"
    spare = "Quartz Watch Keeper"
    response = "Quartz Quarantine"
    front_cost = "This spell costs {1} less to cast for each 1 life your opponents have lost this turn."
    other_colorless = "Quartz Plain Prism"
    foreign_land = "Quartz Far Mesa"
    hidden_marker = "Quartz Map Ward"
    capability = "zone.exile.target_opponent_bounded_top_play"
    front_result = (
        "Target opponent exiles the top 3 cards of their library. "
        "You may play those cards until the end of your next turn. "
        "You may spend mana of any type to cast spells this way."
    )
    actions = OpposingExileIncarnationNativeTests.actions
    action_ids = OpposingExileIncarnationNativeTests.action_ids
    command = OpposingExileIncarnationNativeTests.command
    top = OpposingExileIncarnationNativeTests.top
    next_main = OpposingExileIncarnationNativeTests.next_main
    tap = OpposingExileIncarnationNativeTests.tap

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        definitions = (
            (cls.captain, "Legendary Creature — Advisor", "{1}", "", "2", "3"),
            (cls.land, "Basic Land — Plains", "", "", None, None),
            (cls.caster_test, "Artifact Creature — Construct", "{C}", "", "2", "4"),
            (cls.spare, "Creature — Scout", "{1}", "", "3", "1"),
            (cls.response, "Instant", "{1}", "", None, None),
            (cls.other_colorless, "Artifact", "{C}", "", None, None),
            (cls.foreign_land, "Land — Forest", "", "", None, None),
            (cls.hidden_marker, "Creature — Citizen", "{1}", "", "1", "3"),
        )
        cards = [{
            "oracle_id": f"4a30fe7d-b63a-4cd3-86ba-26619f3d225{index}",
            "name": name, "type_line": kind, "mana_cost": cost, "oracle_text": rules,
            "cmc": 0 if not cost else 1, "layout": "normal", "colors": [],
            "color_identity": ["W"], "legalities": {"commander": "legal"},
            **({"power": power, "toughness": toughness} if power is not None else {}),
        } for index, (name, kind, cost, rules, power, toughness) in enumerate(definitions)]
        cards.append({
            "oracle_id": "4a30fe7d-b63a-4cd3-86ba-26619f3d2259",
            "name": cls.source, "layout": "modal_dfc", "cmc": 2, "mana_cost": "{2}",
            "type_line": "Sorcery // Land", "colors": [], "color_identity": ["G"],
            "legalities": {"commander": "legal"},
            "card_faces": [
                {"name": cls.front, "type_line": "Sorcery", "mana_cost": "{2}", "colors": [],
                 "oracle_text": cls.front_cost + "\n" + cls.front_result},
                {"name": cls.back, "type_line": "Land", "mana_cost": "", "colors": [],
                 "oracle_text": "This land enters tapped.\n{T}: Add {G}."},
            ],
        })
        fixture = folder / "quartz-opponent-library.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        database = folder / "quartz-opponent-library.sqlite3"
        build_fixture_database(fixture, database)
        cls.db = CardDatabase(database)
        from quorune.rules.capabilities import CapabilityRegistry

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == "zone.exile.fixed_target_opponent_top")
            raw["capabilities"].append({**donor, "id": cls.capability})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition("Synthetic Quartz", [
            DeckEntry(cls.captain, 1, "commander"), DeckEntry(cls.land, 30),
        ], [cls.captain])

    def _accept_front(self, game, source, targets=()):
        actions = self.actions(game, "A")
        front, = [action for action in actions if action.get("card") == source.ref
                  and action.get("face") == self.front and action["id"].startswith("cast:")]
        self.command(game, "A", {"action_id": front["id"], "targets": list(targets), "pay": "auto"})

    def _play_back(self, game, source):
        actions = self.actions(game, "A")
        back, = [action for action in actions if action.get("card") == source.ref
                 and action.get("face") == self.back and action["id"].startswith("play-land:")]
        self.command(game, "A", {"action_id": back["id"]})
        self.assertEqual(("battlefield", self.back, True),
                         (game.state.cards[source.object_id].zone, game.state.cards[source.object_id].active_face,
                          game.state.cards[source.object_id].tapped))

    def _reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _not_projected(self, game, cards):
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            encoded = json.dumps(game.packet(principal, full=True))
            for card in cards:
                self.assertTrue(card.ref not in encoded and card.printed_name not in encoded,
                                "hidden library identity was projected")

    def _program(self, game=None):
        from test_controller_creature_keyword_absence import register_card

        binding, semantics = register_card(self.db, self.registry, self.source)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        card = self.db.lookup(self.source, fuzzy=False)
        programs = semantics.programs_for_oracle(card.oracle_id)
        main, = [program for program in programs if self.capability in program.capability_dependencies]
        if game is not None:
            for program in programs:
                game.engine.semantics.put(program)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        return main

    def _physical(self, game, card):
        return game.state.cards[card.object_id]

    def _grant(self, game, card, actor="A"):
        return game.engine._temporary_play_permission(actor, self._physical(game, card))

    def _verify_grant(self, game, card, turns):
        receipt = self._grant(game, card)
        self.assertEqual("A", receipt["player"])
        self.assertEqual(ImpulseAccessDuration.END_OF_NEXT_TURN.value, receipt["duration"])
        self.assertEqual(turns + 1, receipt["expires_at_turns_begun"])
        self.assertTrue(receipt["allow_land"] and receipt["allow_spell"])
        self.assertFalse(receipt.get("color_only"))
        for other in "BCD":
            self.assertIsNone(self._grant(game, card, other))

    def _prepare_quarantine(self, game):
        from quorune.semantics import SemanticProgram

        record = self.db.lookup(self.response, fuzzy=False)
        game.engine.semantics.put(SemanticProgram(
            key=f"{record.oracle_id}:spell:front", label="Synthetic Quartz Quarantine",
            oracle_id=record.oracle_id, ability_id="spell:front",
            target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
            effects=[{"op": "exile", "card": "$target.0"}],
        ))

    def _selected_targets(self, game, source):
        offer, = [action for action in self.actions(game, "A") if action.get("card") == source.ref
                  and action.get("face") == self.front and action["id"].startswith("cast:")]
        self.assertEqual({"B", "C", "D"}, set(offer["target_schema"]["legal_refs"]))
        action = {"action_id": offer["id"], "pay": "auto"}
        self._reject(game, "B", {**action, "targets": ["B"]})
        self._reject(game, "A", {**action, "targets": ["A"]})
        self.command(game, "A", {**action, "targets": ["B"]})

    def test_targeted_top_batch_grants_only_committed_incarnations_and_any_type_payment(self):
        from quorune.replacement_effects import ReplacementClass, ReplacementEffect
        from quorune.semantic_runtime import zone_replacements

        game = self.session(22052601)
        source = self.add(game.engine, self.source, zone="hand", ref="quartz-paid-front")
        mana = self.add(game.engine, self.land, ref="quartz-white-provider")
        unrelated = self.add(game.engine, self.other_colorless, zone="hand")
        reply = self.add(game.engine, self.response, seat="C", zone="hand")
        deeper = self.top(game, self.hidden_marker, "B", "quartz-unseen-b")
        land = self.top(game, self.foreign_land, "B", "quartz-exiled-land")
        colorless = self.top(game, self.caster_test, "B", "quartz-exiled-colorless")
        redirected = self.top(game, self.spare, "B", "quartz-redirected")
        other_library = self.top(game, self.hidden_marker, "C", "quartz-unseen-c")
        self._program(game)
        self._prepare_quarantine(game)
        self.prepare(game, mana={"C": 2})
        game.state.players["C"].mana_pool["C"] = 1
        self.checkpoint(game)
        self._not_projected(game, [deeper, land, colorless, redirected, other_library])

        replacements = tuple(ReplacementEffect(
            f"fixture:quartz-batch-to-{destination}", f"fixture:quartz-{destination}",
            "zone.change", ReplacementClass.OTHER,
            conditions={"object_ref": {"eq": redirected.ref}, "origin": {"eq": "library"},
                        "destination": {"eq": "exile"}},
            operations=({"op": "set", "field": "destination", "value": destination},),
        ) for destination in ("graveyard", "battlefield"))
        collect = zone_replacements.collect_zone_change_replacement_effects

        def redirect_one(host, **options):
            return (*collect(host, **options), *replacements)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=redirect_one):
            self._selected_targets(game, source)
            pending = self.resolve(game)
            self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
            self.assertEqual("library", self._physical(game, redirected).zone)
            self.assertEqual("library", self._physical(game, colorless).zone)
            for observer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                self.assertIsNone(game.packet(observer, full=True)["decision"])
            self._not_projected(game, [deeper, land, colorless, redirected, other_library])
            chooser = game.packet("pilot:B", full=True)["decision"]["ctx"]
            self.assertEqual({effect.effect_id for effect in replacements}, {row["id"] for row in chooser["options"]})
            answer = {"action_id": "choose", "replacement": replacements[0].effect_id}
            self._reject(game, "A", answer)
            self._reject(game, "B", {**answer, "replacement": "unavailable"})
            game = self.replay(game, load=True)
            self.assertEqual(("replacement.order", ["B"]),
                             (game.state.pending_decision.kind, game.state.pending_decision.actors))

            from quorune import opponent_library_exile as grant_owner

            grant = grant_owner.grant_bounded_opponent_play

            def wrong_color_policy(host, card, actor):
                return grant(host, card, actor, color_only=True)

            mutant = self.replay(game, load=True)
            with patch.object(grant_owner, "grant_bounded_opponent_play", side_effect=wrong_color_policy):
                self.command(mutant, "B", answer)
                self.assertIsNone(self.resolve(mutant))
            self.assertEqual("exile", self._physical(mutant, colorless).zone)
            self.assertTrue(self._grant(mutant, colorless)["color_only"])
            self.tap(mutant, mana)
            self.assertNotIn("cast:" + colorless.ref, self.action_ids(mutant, "A"))

            self.command(game, "B", answer)
            self.assertIsNone(self.resolve(game))
            self._reject(game, "B", answer)
            for card in (land, colorless):
                current = self._physical(game, card)
                self.assertEqual(("exile", "B", False), (current.zone, current.owner, current.face_down))
                self._verify_grant(game, card, game.state.players["A"].turns_begun)
            self.assertEqual("graveyard", self._physical(game, redirected).zone)
            self.assertIsNone(self._grant(game, redirected))
            self.assertEqual("library", self._physical(game, deeper).zone)
            self.assertEqual("library", self._physical(game, other_library).zone)
            self._not_projected(game, [deeper, other_library])
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                encoded = json.dumps(game.packet(viewer, full=True))
                self.assertTrue(land.ref in encoded and colorless.ref in encoded,
                                "committed face-up exile not projected")

            self.tap(game, mana)
            self.assertEqual(1, game.state.players["A"].mana_pool.get("W", 0))
            self.assertFalse(game.state.players["A"].mana_pool.get("C", 0))
            self.assertNotIn("cast:" + unrelated.ref, self.action_ids(game, "A"))
            self.assertIn("cast:" + colorless.ref, self.action_ids(game, "A"))
            payment = {"action_id": "cast:" + colorless.ref, "pay": "manual", "payment": {"W": 1}}
            original_exile = self._physical(game, colorless).logical_object_id
            self._reject(game, "B", payment)
            self.command(game, "A", payment)
            stack, = game.state.stack
            self.assertEqual(("A", ("W",)), (stack.controller, tuple(stack.mana_colors_spent)))
            self.assertFalse(game.state.players["A"].mana_pool.get("W", 0))
            self.resolve_top(game)
            self.assertEqual(("battlefield", "A", "B"),
                             (self._physical(game, colorless).zone, self._physical(game, colorless).controller,
                              self._physical(game, colorless).owner))
            self.cast(game, "C", reply, [colorless.ref])
            self.resolve_top(game)
            fresh = self._physical(game, colorless)
            self.assertEqual("exile", fresh.zone)
            self.assertNotEqual(original_exile, fresh.logical_object_id)
            self.assertIsNone(self._grant(game, colorless))
            self.replay(game, load=True)

    def test_short_library_permission_uses_beneficiary_next_turn_and_normal_actions(self):
        game = self.session(22052602)
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(object_id, "outside", log=False, semantic_events=False)
        source = self.add(game.engine, self.source, zone="hand", ref="quartz-short-front")
        back = self.add(game.engine, self.source, zone="hand", ref="quartz-original-tapped-back")
        engine = game.engine
        for object_id in tuple(game.state.players["B"].zones["library"]):
            engine.move_card(object_id, "outside", log=False, semantic_events=False)
        # A third B-owned card remains in hand, rather than filling the short library.
        self.add(engine, self.hidden_marker, seat="B", zone="hand", ref="quartz-owner-hand")
        land = self.top(game, self.foreign_land, "B", "quartz-short-land")
        spell = self.top(game, self.caster_test, "B", "quartz-short-spell")
        self._program(game)
        self.prepare(game, mana={"C": 2})
        opening_turn = game.state.turn_sequence
        actor_turns = game.state.players["A"].turns_begun
        owner_turns = game.state.players["B"].turns_begun
        self.assertNotEqual(actor_turns, owner_turns)
        # A stays next in the turn order even though the short supplier would fail their draw.
        game.engine.schedule_extra_turn("A")
        self.checkpoint(game)

        self._play_back(game, back)
        self._selected_targets(game, source)
        self.resolve_top(game)
        self.assertEqual([], game.state.players["B"].zones["library"])
        for card in (land, spell):
            self._verify_grant(game, card, actor_turns)
        self.assertNotIn("play-land:" + land.ref, self.action_ids(game, "A"))
        self.assertTrue(self._physical(game, back).tapped)
        game = self.replay(game, load=True)

        self.next_main(game, opening_turn, "A")
        self.assertEqual(actor_turns + 1, game.state.players["A"].turns_begun)
        self.assertFalse(self._physical(game, back).tapped)
        self._verify_grant(game, spell, actor_turns)
        self.tap(game, back)
        self.assertEqual(1, game.state.players["A"].mana_pool.get("G", 0))
        self.assertIn("cast:" + spell.ref, self.action_ids(game, "A"))
        self.command(game, "A", {"action_id": "play-land:" + land.ref})
        self.assertEqual(("battlefield", "A", "B"),
                         (self._physical(game, land).zone, self._physical(game, land).controller,
                          self._physical(game, land).owner))
        next_turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > next_turn)
        self.assertEqual("exile", self._physical(game, spell).zone)
        self.assertIsNone(self._grant(game, spell))
        self.replay(game, load=True)

    def test_scope_and_sibling_face_contract_are_independent(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value

        program = self._program()
        record = self.db.lookup(self.source, fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.profile)
        self.assertEqual("exact", compiled.status)
        front, back = compiled.faces
        self.assertEqual((self.front, self.back), (front.face_name, back.face_name))
        self.assertTrue(front.exact and back.exact)
        self.assertTrue(any(self.capability not in node.capability_dependencies for node in front.nodes))
        self.assertTrue(all(self.capability not in node.capability_dependencies for node in back.nodes))
        result, = thaw_value(program.effects)
        self.assertEqual("opponent", program.target_schema["player_relation"])
        for changed in (
            replace(program, event="activate"),
            replace(program, target_schema={**thaw_value(program.target_schema), "player_relation": "any"}),
            replace(program, effects=[result, result]),
            replace(program, effects=[{**result, "unexpected": True}]),
        ):
            with self.subTest(event=changed.event, count=len(changed.effects)):
                binding = bind_semantic_program_runtime(
                    changed, capability_registry=self.registry, profile=self.profile,
                )
                self.assertFalse(binding["strict"])



if __name__ == "__main__":
    unittest.main()
