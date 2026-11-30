"""Native MDFC support, committed graveyard identity and the Lantern payer."""

from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_event_card_return as prior_returns
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.repeated_apnap_payment import TARGETED_MIXED_CAPABILITY
from quorune.rules.sacrifice_battlefield_return import GRAVEYARD_ARRIVALS, GRAVEYARD_CAPABILITY
from scripts.build_test_database import build_fixture_database


FRONT = "Tergrid, God of Fright"
BACK = "Tergrid's Lantern"
CARD = FRONT + " // " + BACK


class TergridTests(InheritedNativeFixture, unittest.TestCase):
    start = prior_returns.OpponentSacrificeReturnTests.start
    submit = prior_returns.OpponentSacrificeReturnTests.submit
    rites = prior_returns.OpponentSacrificeReturnTests.rites

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixture = ROOT / "tests/fixtures"
        database = Path(cls.temporary.name) / "opponent-graveyard-option.sqlite3"
        build_fixture_database([fixture / "opponent-sacrifice-return-cards.json",
                                fixture / "opponent-graveyard-option-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Tergrid different faces", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 32),
        ], [commander])

    def source(self, game, *, zone="battlefield"):
        source = self.add(game.engine, CARD, ref="tergrid-source", zone=zone)
        if zone == "battlefield":
            source.active_face = FRONT
        self.assert_closed(game, source)
        return source

    def cast_face(self, game, card, face):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [action for action in actions if action.get("card") == card.ref and action.get("face") == face]
        self.submit(game, "A", {"action_id": offered["id"], "pay": "auto", "face": face})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(face, game.state.cards[card.object_id].active_face)

    def watches(self, game, source):
        return [item for item in game.state.stack if item.source_object_id == source.object_id
                and item.kind == "triggered_ability"]

    def move_state(self, game, card):
        current = game.state.cards[card.object_id]
        return current.zone, current.owner, current.controller

    def test_native_front_can_apply_or_decline_a_borrowed_sacrifice_before_the_spell(self):
        for accept in (True, False):
            with self.subTest(accept=accept):
                game = self.session(148_603_021 + accept)
                source = self.source(game, zone="hand")
                paid = self.add(game.engine, "Grizzly Bears", seat="C")
                game.engine.change_control(paid.object_id, "B", reason="Initial borrowed creature")
                spell = self.add(game.engine, "Village Rites", seat="B", zone="hand")
                self.add(game.engine, "Swamp", seat="B")
                self.start(game, mana={"B": 2, "C": 3})
                self.cast_face(game, source, FRONT)
                self.assertIn("menace", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.rites(game, spell, paid)
                trigger, = self.watches(game, source)
                self.assertEqual((trigger.ref, spell.object_id), (game.state.stack[-1].ref, game.state.stack[-2].card_object_id))
                self.assertEqual(("C", "B"), (trigger.context["owner"], trigger.context["previous_controller"]))
                self.assertFalse(trigger.targets)
                pending = self.resolve(game)
                self.assertIsNotNone(pending, "The available graveyard card must be offered before the paid spell")
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                choice = {"action_id": "choose", "choice": "apply" if accept else "decline"}
                self.submit(game, "B", choice, accepted=False)
                game = self.replay(game, load=True)
                self.submit(game, "A", choice)
                self.assertEqual(spell.object_id, game.state.stack[-1].card_object_id)
                self.assertEqual(("battlefield", "C", "A") if accept else ("graveyard", "C", "C"),
                                 self.move_state(game, paid))
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_opponent_discard_uses_front_permanent_type_and_untargeted_aura_entry(self):
        game = self.session(148_603_031)
        source = self.source(game)
        draw = self.add(game.engine, "Mind Rot", zone="hand")
        aura = self.add(game.engine, "Pacifism", seat="B", zone="hand")
        instant = self.add(game.engine, "Dark Ritual", seat="B", zone="hand")
        hidden = self.add(game.engine, "Plains", seat="B", zone="hand", ref="still-private-keep")
        bogle = self.add(game.engine, "Slippery Bogle", seat="C")
        self.start(game, mana={"C": 2, "B": 1})
        self.cast_for(game, "A", draw, ["B"])
        pending = self.resolve(game)
        self.assertEqual(("choice.apnap", ["B"]), (pending.kind, pending.actors))
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
        self.submit(game, "C", {"action_id": "choose", "cards": [aura.ref, instant.ref]}, accepted=False)
        self.submit(game, "B", {"action_id": "choose", "cards": [aura.ref, instant.ref]})
        trigger, = self.watches(game, source)
        self.assertEqual("card.discarded", trigger.context["event"])
        arrival, = trigger.context[GRAVEYARD_ARRIVALS]
        self.assertEqual(aura.object_id, arrival["object_id"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.submit(game, "A", {"action_id": "choose", "choice": "apply"})
        pending = game.state.pending_decision
        self.assertEqual(("aura.entry", ["A"]), (pending.kind, pending.actors))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertIn(bogle.ref, schema["legal_refs"])
        game = self.replay(game, load=True)
        self.submit(game, "A", {"action_id": "choose", "aura_target": bogle.ref})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "B", "A"), self.move_state(game, aura))
        self.assertEqual(bogle.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual("graveyard", self.move_state(game, instant)[0])
        self.replay(game, load=True)

    def test_exile_and_reentered_graveyard_do_not_recreate_the_link(self):
        for index, mode in enumerate(("redirected", "again")):
            with self.subTest(mode=mode):
                game = self.session(148_603_041 + index)
                source = self.source(game)
                paid = self.add(game.engine, "Grizzly Bears", seat="B")
                rites = self.add(game.engine, "Village Rites", seat="B", zone="hand")
                if mode == "redirected":
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace", seat="C"))
                else:
                    cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
                    pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                self.start(game, actor="B", active="B", mana={"B": 2, "W": 1})
                self.rites(game, rites, paid)
                trigger, = self.watches(game, source)
                arrivals = trigger.context[GRAVEYARD_ARRIVALS]
                if mode == "redirected":
                    self.assertEqual([], list(arrivals))
                    self.assertEqual("exile", self.move_state(game, paid)[0])
                else:
                    arrival, = arrivals
                    self.cast_for(game, "B", cremate, [paid.ref])
                    self.resolve_top(game)
                    self.cast_for(game, "B", pull, [paid.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", self.move_state(game, paid)[0])
                    self.assertNotEqual(arrival["logical_object_id"], game.state.cards[paid.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if mode == "redirected" else "graveyard", self.move_state(game, paid)[0])
                self.replay(game, load=True)

    def test_own_sacrifice_and_opponent_token_do_not_trigger(self):
        for index, actor in enumerate("AB"):
            with self.subTest(actor=actor):
                game = self.session(148_603_051 + index)
                source = self.source(game)
                rites = self.add(game.engine, "Village Rites", seat=actor, zone="hand")
                if actor == "B":
                    game.engine.create_token(actor, name="Saproling Token", characteristics={
                        "type_line": "Token Creature — Saproling", "power": "1", "toughness": "1", "colors": ["G"],
                    })
                    paid, = [card for card in game.state.cards.values() if card.is_token]
                else:
                    paid = self.add(game.engine, "Grizzly Bears")
                self.start(game, actor=actor, active=actor, mana={"B": 1})
                self.rites(game, rites, paid, seat=actor)
                self.assertFalse(self.watches(game, source))
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_commander_departure_after_sacrifice_removes_the_live_graveyard_choice(self):
        game = self.session(148_603_055)
        source = self.source(game)
        commander_id, = game.state.players["B"].zones["command"]
        game.engine.move_card(commander_id, "battlefield", reason="Fixture starting commander")
        commander = game.state.cards[commander_id]
        spell = self.add(game.engine, "Village Rites", seat="B", zone="hand")
        self.start(game, actor="B", active="B", mana={"B": 1})
        self.rites(game, spell, commander)
        pending = game.state.pending_decision
        self.assertEqual(("state.commander_zone", ["B"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        self.submit(game, "B", {"action_id": "command"})
        trigger, = self.watches(game, source)
        self.assertEqual("graveyard", trigger.context[GRAVEYARD_ARRIVALS][0]["zone"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("command", game.state.cards[commander_id].zone)
        self.replay(game, load=True)

    def activation(self, game, source, *, payer=None):
        self.priority(game, "A")
        actor = game.state.cards[source.object_id]
        abilities = game.engine._activated_abilities(actor)
        ability, = [entry for entry in abilities if entry.tap_source == (payer is not None)]
        action = {"action_id": f"activate:{actor.ref}:{ability.ability_id}", "pay": "auto"}
        if payer is not None:
            action["targets"] = [payer]
        self.submit(game, "A", action)

    def test_native_lantern_untaps_and_target_controls_three_independent_payment_outcomes(self):
        game = self.session(148_603_061)
        source = self.source(game, zone="hand")
        sacrificed = self.add(game.engine, "Sol Ring", seat="B")
        discarded = self.add(game.engine, "Plains", seat="C", zone="hand", ref="lantern-private-discard")
        protected = self.add(game.engine, "Grizzly Bears", seat="D")
        self.add(game.engine, "Plains", seat="D", zone="hand", ref="declined-available")
        self.start(game, mana={"C": 9, "B": 3})
        self.cast_face(game, source, BACK)
        self.assertTrue(game.engine._type_parts(game.engine._effective_card_data(game.state.cards[source.object_id])["type_line"])[0] == {"artifact"})
        for seat, refs in (("B", [sacrificed.ref]), ("C", [discarded.ref]), ("D", [])):
            self.activation(game, source, payer=seat)
            pending = self.resolve(game)
            self.assertEqual(("choice.apnap", [seat]), (pending.kind, pending.actors))
            if seat == "B":
                self.assertFalse(discarded.ref in json.dumps(game.packet("pilot:B", full=True)))
            elif seat == "C":
                for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    self.assertNotIn(discarded.ref, json.dumps(game.packet(viewer, full=True)))
                game = self.replay(game, load=True)
            if seat == "D":
                values = game.packet("pilot:D", full=True)["decision"]["ctx"]
                self.assertIn(protected.ref, values["sacrifice_options"])
                self.assertTrue(values["private_discard_options"])
            self.submit(game, "A", {"action_id": "choose", "cards": refs}, accepted=False)
            self.submit(game, seat, {"action_id": "choose", "cards": refs})
            self.assertIsNone(self.resolve(game))
            if seat != "D":
                self.activation(game, source)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(["graveyard", "graveyard", "battlefield"],
                         [self.move_state(game, card)[0] for card in (sacrificed, discarded, protected)])
        self.assertEqual([40, 40, 40, 37], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_countering_the_lantern_ability_offers_no_payment_or_life_change(self):
        game = self.session(148_603_065)
        source = self.source(game, zone="hand")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.start(game, mana={"C": 3, "B": 1})
        self.cast_face(game, source, BACK)
        self.activation(game, source, payer="C")
        ability, = game.state.stack
        self.cast_for(game, "B", counter, [ability.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["C"].life)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

    def test_apnap_revealed_discard_qualifies_only_the_opponent_permanent(self):
        game = self.session(701_900_021)
        source = self.source(game)
        spell = self.add(game.engine, "Delirium Skeins", zone="hand")
        selections = {}
        for seat, names in {
            "A": ("Blightsteel Colossus", "Dark Ritual", "Stifle"),
            "B": ("Darksteel Colossus", "Nexus of Fate", "Dark Ritual"),
            "C": ("Mind Rot", "Dark Ritual", "Stifle"),
            "D": ("Mind Rot", "Dark Ritual", "Stifle"),
        }.items():
            selections[seat] = [
                self.add(game.engine, name, seat=seat, zone="hand", ref=f"redirect-keep-{seat}-{index}")
                for index, name in enumerate(names)
            ]
        self.start(game, mana={"B": 1, "C": 2})
        self.cast_for(game, "A", spell)
        self.resolve(game)
        for seat, selected in selections.items():
            pending = game.state.pending_decision
            self.assertEqual(("choice.apnap", [seat]), (pending.kind, pending.actors))
            if seat == "B":
                for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    self.assertFalse(selected[0].ref in json.dumps(game.packet(viewer, full=True)))
                game = self.replay(game, load=True)
            self.submit(game, seat, {"action_id": "choose", "cards": [card.ref for card in selected]})
        colossus, nexus, _ = selections["B"]
        trigger, = self.watches(game, source)
        self.assertEqual(("card.discarded", "B", colossus.ref),
                         (trigger.context["event"], trigger.context["previous_controller"], trigger.context["card"]))
        self.assertFalse(trigger.context[GRAVEYARD_ARRIVALS])
        self.assertEqual("library", self.move_state(game, colossus)[0])
        self.assertEqual("library", self.move_state(game, nexus)[0])
        self.assertEqual("library", self.move_state(game, selections["A"][0])[0])
        self.assertFalse(game.state.cards[colossus.object_id].logical_object_id in json.dumps(trigger.context))
        self.assertFalse(game.state.cards[nexus.object_id].logical_object_id in json.dumps(trigger.context))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_authenticated_reveal_on_a_native_discard_cost_precedes_the_spell(self):
        game = self.session(701_900_022)
        source = self.source(game)
        cost = self.add(game.engine, "Darksteel Colossus", seat="B", zone="hand")
        spell = self.add(game.engine, "Thrill of Possibility", seat="B", zone="hand")
        self.start(game, actor="B", active="B", mana={"C": 1, "R": 1})
        self.submit(game, "B", {"action_id": "cast:" + spell.ref, "discard_cards": [cost.ref], "pay": "auto"})
        spell_item, trigger = game.state.stack
        self.assertEqual(spell.object_id, spell_item.card_object_id)
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertEqual("B", trigger.context["previous_controller"])
        self.assertFalse(trigger.context[GRAVEYARD_ARRIVALS])
        self.assertEqual("library", self.move_state(game, cost)[0])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(spell.object_id, game.state.stack[-1].card_object_id)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_hidden_redirect_requires_an_authenticated_reveal_and_permanent_type(self):
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.sacrifice_battlefield_return import DISCARD_PERMANENT, capture_discard_graveyard_arrival
        from quorune.zone_trigger_events import ZoneChangeOccurrence, ZoneTransitionKind

        game = self.session(701_900_023)
        self.source(game)
        hidden = self.add(game.engine, "Darksteel Colossus", seat="B", zone="library")
        observation = ZoneChangeOccurrence(
            object_id=hidden.object_id, card_ref=hidden.ref, owner="B", origin="hand", destination="library",
            previous_controller="B", current_controller="B", previous_logical_object_id="prior-hand-incarnation",
            current_logical_object_id=hidden.logical_object_id, zone_change_counter=1, token=False, card_object=True,
            previous_characteristics=FrozenMap({"type_line":"Artifact Creature — Golem"}),
            current_characteristics=FrozenMap({}), transition_kind=ZoneTransitionKind.DISCARD,
        )
        for revealed, types, known in ((True,["artifact","creature"],True),
                                      (False,["artifact","creature"],False),
                                      (True,["instant"],False)):
            with self.subTest(revealed=revealed,types=types):
                occurrence = replace(observation, discard_was_revealed=revealed)
                facts = capture_discard_graveyard_arrival(
                    game.engine, hidden, {"types":types}, occurrence,
                )
                self.assertEqual(known, facts[DISCARD_PERMANENT])
                self.assertFalse(facts[GRAVEYARD_ARRIVALS])
                self.assertFalse(hidden.logical_object_id in json.dumps(facts))

    def test_runtime_requires_exact_front_and_back_authority(self):
        game = self.session(148_603_071)
        source = self.source(game)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        for capability in (GRAVEYARD_CAPABILITY, TARGETED_MIXED_CAPABILITY):
            program, = [view for view in programs if capability in view.capability_dependencies]
            deps = tuple(value for value in program.capability_dependencies if value != capability)
            replaced = replace(program, capability_dependencies=deps,
                               capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            proof = bind_semantic_program_runtime(replaced, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(proof["strict"], proof)

    def test_disabling_live_arrival_choice_is_killed_by_native_cost_ordering(self):
        with patch("quorune.rules.sacrifice_battlefield_return.graveyard_effect_available", return_value=False), \
                patch.object(self, "subTest", side_effect=lambda **_: nullcontext()):
            with self.assertRaises(AssertionError):
                self.test_native_front_can_apply_or_decline_a_borrowed_sacrifice_before_the_spell()

    def test_wrong_targeted_payment_seat_is_killed_by_native_lantern(self):
        from quorune.selection import repeated_apnap_payment as owner
        original = owner._order

        def wrong_seat(host, item, effect):
            return ["D"] if owner._targeted_mixed(effect) else original(host, item, effect)

        with patch.object(owner, "_order", side_effect=wrong_seat):
            with self.assertRaises(AssertionError):
                self.test_native_lantern_untaps_and_target_controls_three_independent_payment_outcomes()
