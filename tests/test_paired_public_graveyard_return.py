"""One public creature choice per owner precedes the optional simultaneous return."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_query import ObjectQueryResult
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import PublicBattlefieldController
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_return_choices import paired_graveyard_return_effect
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


_TRAWLER_HORN = (
    "Starting with the active player, each player chooses a creature card from their own graveyard. "
    "Put the chosen cards onto the battlefield under their owners' control."
)


class EachOwnerCreatureReturnModelTests(unittest.TestCase):
    def test_apnap_creature_return_is_untargeted_and_closed(self):
        from quorune.oracle_ir import _contextual_effect_templates
        from quorune.rules.apnap_type_return import apnap_own_creature_return_effect, type_return_node_capabilities

        compile_spell, _ = _contextual_effect_templates(False, ("sorcery",), None)
        template, effects, schema, mechanics = compile_spell(_TRAWLER_HORN, card_name="Trawler Horn")
        self.assertEqual("apnap-own-creature-graveyard-return-v1", template)
        self.assertIsNone(schema)
        self.assertEqual((apnap_own_creature_return_effect(),), effects)
        effect, = effects
        self.assertEqual({"op": "choose_option", "apnap_own_creature_return_version": 1}, effect)
        self.assertEqual({"zone.reanimate.apnap_owned_creature_choice", "zone.move.fixed_public_set",
                          "trigger.placement.apnap", "zone.change.destination_replacement"},
                         set(type_return_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=mechanics)))
        for malformed, target in (
            ({**effect, "apnap_own_creature_return_version": True}, None),
            ({**effect, "player": "$controller"}, None),
            (effect, {"zones": ["graveyard"], "count": 1}),
        ):
            with self.subTest(malformed=malformed, target=target):
                self.assertEqual((), type_return_node_capabilities(
                    effects=(malformed,), target_schema=target, mechanic_ids=mechanics,
                ))
        for text in (
            _TRAWLER_HORN.replace("each player chooses", "each player may choose"),
            _TRAWLER_HORN.replace("their own graveyard", "another player's graveyard"),
            _TRAWLER_HORN.replace("their owners' control", "your control"),
            _TRAWLER_HORN + " Draw a card.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual(template, compile_spell(text, card_name="Trawler Horn")[0])
        compile_permanent, _ = _contextual_effect_templates(True, ("creature",), None)
        self.assertNotEqual(template, compile_permanent(_TRAWLER_HORN, card_name="Trawler Honker")[0])

    @staticmethod
    def _public_card(seat, label, *, types=("creature",), zone="graveyard", face_down=False):
        ref = f"{seat}-{label}"
        return ObjectQueryResult(object_id=f"id-{ref}", logical_object_id=f"id-{ref}@1", ref=ref, printed_name=label,
                                 owner=seat, controller=seat, zone=zone, types=types, face_down=face_down)

    @staticmethod
    def _query(order, rows):
        return SimpleNamespace(apnap_order=tuple(order), active_seats=tuple(order),
                               objects=lambda *, zones: tuple(row for row in rows if row.zone in zones))

    @staticmethod
    def _prepare(effect, query):
        from quorune.semantic_choices.apnap_type_return import prepare_apnap_own_creature_return

        return prepare_apnap_own_creature_return(effect, SimpleNamespace(actor=effect["player"], query=query, stack_ref="S1"))

    @staticmethod
    def _complete(prepared, ref, query):
        from quorune.semantic_choices.apnap_type_return import complete_apnap_own_creature_return

        frame = SimpleNamespace(effect=prepared.continuation_effect, stack_ref="S1",
                                semantic_frame=SimpleNamespace(controller="D"))
        return complete_apnap_own_creature_return(frame, {"action_id": "choose", "card": ref}, query)

    def test_apnap_creature_return_selection_properties(self):
        from quorune.rules.apnap_type_return import apnap_own_creature_return_effect
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_runtime.zone_move_intent import MultiownerFrontFaceGraveyardReturnIntent

        seats = ("A", "B", "C", "D")
        selected = {seat: self._public_card(seat, "chosen") for seat in seats}
        for offset in range(len(seats)):
            order = seats[offset:] + seats[:offset]
            for mask in range(1 << len(seats)):
                with self.subTest(order=order, mask=mask):
                    eligible = tuple(seat for seat in order if mask & (1 << seats.index(seat)))
                    creatures = tuple(row for seat in eligible for row in
                                      (selected[seat], self._public_card(seat, "alternate")))
                    distractors = tuple(row for seat in seats for row in (
                        self._public_card(seat, "artifact", types=("artifact",)),
                        self._public_card(seat, "private", zone="hand"),
                        self._public_card(seat, "concealed", face_down=True),
                    ))
                    query = self._query(order, (*creatures, *distractors))
                    effect = {**apnap_own_creature_return_effect(), "player": order[0]}
                    prepared = self._prepare(effect, query)
                    if not eligible:
                        self.assertIsNone(prepared.request)
                        self.assertEqual((), prepared.auto_continue.prepend_effects)
                        continue
                    if eligible[0] != order[0]:
                        self.assertIsNone(prepared.request)
                        effect, = prepared.auto_continue.prepend_effects
                        prepared = self._prepare(effect, query)
                    prior = []
                    for seat in eligible:
                        request = prepared.request
                        self.assertEqual((1, 1, "actor"), (request.choice.minimum, request.choice.maximum,
                                                           request.choice.owner_relation))
                        self.assertEqual({row.ref for row in creatures if row.owner == seat}, set(request.choice.legal_refs))
                        self.assertEqual(prior, [dict(row) for row in request.public_context["previous_choices"]])
                        outcome = self._complete(prepared, selected[seat].ref, query)
                        prior.append({"player": seat, "card": selected[seat].ref})
                        moves = [intent for intent in outcome.intents if isinstance(intent, MultiownerFrontFaceGraveyardReturnIntent)]
                        if seat != eligible[-1]:
                            self.assertEqual([], moves)
                            prepared = self._prepare(outcome.repeat_effect, query)
                        else:
                            move, = moves
                            self.assertEqual(("D", PublicBattlefieldController.OWNER), (move.actor, move.battlefield_controller))
                            self.assertEqual(tuple(selected[owner].ref for owner in eligible), move.object_refs)

        rows = (selected["A"], selected["D"])
        original = self._query(seats, rows)
        effect = {**apnap_own_creature_return_effect(), "player": "A"}
        first = self._prepare(effect, original)
        staged = self._complete(first, selected["A"].ref, original).repeat_effect
        for changed in (
            self._query(("A", "C", "B", "D"), rows),
            self._query(seats, (replace(selected["A"], logical_object_id="new-incarnation"), selected["D"])),
        ):
            with self.assertRaises(SemanticChoiceError):
                self._prepare(staged, changed)

    def test_apnap_creature_return_rejects_wrong_owner_mutation(self):
        from quorune.rules.apnap_type_return import apnap_own_creature_return_effect
        from quorune.semantic_choices import apnap_type_return
        from quorune.semantic_choices.model import SemanticChoiceError

        first = self._public_card("A", "first")
        wrong = self._public_card("B", "wrong-owner")
        query = self._query(("A", "B"), (first, wrong))
        effect = {**apnap_own_creature_return_effect(), "player": "A"}

        def guard():
            prepared = self._prepare(effect, query)
            self.assertEqual((first.ref,), prepared.request.choice.legal_refs)
            with self.assertRaises(SemanticChoiceError):
                self._complete(prepared, wrong.ref, query)

        guard()
        original = apnap_type_return._is_owned_graveyard_creature
        with patch.object(apnap_type_return, "_is_owned_graveyard_creature", side_effect=lambda row, _seat: original(row, row.owner)):
            mutated = self._prepare(effect, query)
            self.assertIn(wrong.ref, mutated.request.choice.legal_refs)
            completion = self._complete(mutated, wrong.ref, query)
            self.assertIsNotNone(completion.repeat_effect)
            with self.assertRaises(AssertionError):
                guard()


class EachOwnerCreatureReturnNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "trawler-horn-originals.json"
        cards = []
        for index, name, kind, mana, value, colors, text, power, toughness in (
            (3235, "Trawler Horn", "Sorcery", "{2}{B}", 3, ["B"], _TRAWLER_HORN, None, None),
            (3236, "Sinkchime Gecko", "Creature — Lizard", "{1}{G}", 2, ["G"], "", "2", "3"),
            (3237, "Murkbed Roamer", "Creature — Human Scout", "{2}{R}", 3, ["R"], "This creature enters tapped.", "3", "2"),
            (3238, "Counterweight Plume", "Artifact", "{1}", 1, [], "", None, None),
        ):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name, "type_line": kind,
                "mana_cost": mana, "cmc": value, "colors": colors, "color_identity": colors,
                "oracle_text": text, "power": power, "toughness": toughness, "layout": "normal",
                "released_at": "2024-01-01", "legalities": {"commander": "legal"},
            })
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = directory / "trawler-horn.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Trawler horn", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_apnap_creature_return_keeps_prior_choices_and_replays_one_arrival_batch(self):
        game = self.session(3235101)
        spell = self.add(game.engine, "Trawler Horn", zone="hand")
        selected = {seat: self.add(game.engine, "Murkbed Roamer" if seat == "D" else "Sinkchime Gecko",
                                  seat=seat, zone="graveyard", ref=f"trawler-chosen-{seat}") for seat in "ABD"}
        alternate = {seat: self.add(game.engine, "Sinkchime Gecko", seat=seat, zone="graveyard",
                                   ref=f"trawler-alternative-{seat}") for seat in "ABD"}
        noncreature = self.add(game.engine, "Counterweight Plume", seat="C", zone="graveyard")
        hidden = self.add(game.engine, "Sinkchime Gecko", seat="C", zone="hand", ref="trawler-hidden-hand")
        for card in (spell, selected["D"]):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 2, "B": 1})
        self.checkpoint(game)
        self.assertIsNone(self.action(game, "A", spell).get("target_schema"))
        self.cast(game, "A", spell)
        prior = []
        for seat in "ABD":
            pending = self.resolve(game)
            self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
            decision = game.packet("pilot:" + seat, full=True)["decision"]
            schema = decision["legal_actions"][0]["choice_schema"]
            self.assertEqual("card", schema["field"])
            self.assertEqual({selected[seat].ref, alternate[seat].ref}, set(schema["legal_refs"]))
            self.assertEqual(prior, decision["ctx"]["previous_choices"])
            for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
            before = authoritative_state_hash(game.state)
            foreign = next(card for owner, card in selected.items() if owner != seat)
            for principal, card in (("C", selected[seat].ref), (seat, foreign.ref), (seat, noncreature.ref),
                                    (seat, hidden.ref), (seat, "decline")):
                rejected = game.act("pilot:" + principal, {"action_id": "choose", "card": card})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            if seat == "B":
                game = self.replay(game, load=True)
                restored = game.packet("pilot:B", full=True)["decision"]
                self.assertEqual(prior, restored["ctx"]["previous_choices"])
            committed = game.act("pilot:" + seat, {"action_id": "choose", "card": selected[seat].ref})
            self.assertTrue(committed.ok, committed.summary)
            prior.append({"player": seat, "card": selected[seat].ref})
            if seat != "D":
                self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in selected.values()))
        self.assertIsNone(self.resolve(game))
        returned = {seat: game.state.cards[card.object_id] for seat, card in selected.items()}
        self.assertEqual({seat: ("battlefield", seat) for seat in selected},
                         {seat: (card.zone, card.controller) for seat, card in returned.items()})
        self.assertEqual(1, len({card.zone_timestamp for card in returned.values()}))
        self.assertEqual((False, False, True), tuple(returned[seat].tapped for seat in "ABD"))
        for card in (*alternate.values(), noncreature):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)


class PairedPublicGraveyardReturnTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "paired-public-graveyard-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/paired-public-graveyard-return-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Public paired owner return", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_original_retains_flying_and_the_controller_end_step_choice(self):
        admitted, semantics = register_card(self.db, self.registry, "Dawnbreak Reclaimer")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        card = self.db.lookup("Dawnbreak Reclaimer", fuzzy=False)
        programs = semantics.programs_for_oracle(card.oracle_id)
        trigger, = (program for program in programs if program.event == "step.begin")
        self.assertIsNone(trigger.target_schema)
        self.assertEqual([paired_graveyard_return_effect()], trigger.effects)
        forged = {**trigger.effects[0], "player": "$active"}
        self.assertFalse(bind_semantic_program_runtime(
            replace(trigger, effects=[forged]), capability_registry=self.registry, profile="commander_review",
        )["strict"])
        changed = replace(card, oracle_text=card.oracle_text.replace("that player chooses", "you choose"))
        self.assertNotEqual("exact", compile_oracle_card(
            changed, capability_registry=self.registry, capability_profile="commander_review",
        ).status)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def end_step_trigger(self, game, source):
        self.until(game, lambda current: current.state.active_player == "A" and current.state.step == "end_step"
                   and any(item.source_object_id == source.object_id for item in current.state.stack))
        item, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual("A", item.controller)

    def option_ids(self, game, seat):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        packet = game.packet("pilot:" + seat, full=True)["decision"]
        return {row["id"] for row in packet["ctx"]["options"]}

    def choose(self, game, seat, selected, *, allowed=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", "choice": selected})
        self.assertEqual(allowed, result.ok, result.summary)
        if not allowed:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_actual_opponent_card_is_mandatory_and_the_correct_opponent_makes_the_second_choice(self):
        game = self.playing(60825001)
        source = self.add(game.engine, "Dawnbreak Reclaimer", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="dawn-opponent-b")
        other = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="dawn-opponent-c")
        own = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="dawn-own-return")
        untouched = self.add(game.engine, "Savannah Lions", zone="graveyard", ref="dawn-own-unselected")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(self.current(game, source)))
        self.end_step_trigger(game, source)
        self.assertEqual({first.ref, other.ref}, self.option_ids(game, "A"))
        self.choose(game, "A", "D", allowed=False)
        self.choose(game, "A", first.ref)
        self.assertEqual({own.ref, untouched.ref}, self.option_ids(game, "B"))
        self.choose(game, "A", own.ref, allowed=False)
        self.choose(game, "C", own.ref, allowed=False)
        self.choose(game, "B", first.ref, allowed=False)
        game = self.replay(game, load=True)
        self.choose(game, "B", own.ref)
        self.assertEqual({"return", "decline"}, self.option_ids(game, "A"))
        self.assertEqual(["graveyard"] * 4,
                         [self.current(game, card).zone for card in (first, other, own, untouched)])
        decline = self.replay(game, load=True)
        self.choose(decline, "A", "decline")
        self.assertIsNone(self.resolve(decline))
        self.assertEqual(["graveyard", "graveyard"], [self.current(decline, card).zone for card in (first, own)])
        self.replay(decline, load=True)

        self.choose(game, "A", "return")
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("battlefield", "B"), ("battlefield", "A")],
                         [(self.current(game, card).zone, self.current(game, card).controller) for card in (first, own)])
        self.assertEqual(self.current(game, first).zone_timestamp, self.current(game, own).zone_timestamp)
        self.assertEqual(["graveyard", "graveyard"], [self.current(game, card).zone for card in (other, untouched)])
        self.replay(game, load=True)

    def test_actual_empty_opponent_creature_sets_let_the_controller_choose_the_other_chooser(self):
        game = self.playing(60825002)
        source = self.add(game.engine, "Dawnbreak Reclaimer")
        own = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        noncreature = self.add(game.engine, "Sol Ring", seat="B", zone="graveyard")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.end_step_trigger(game, source)
        self.assertEqual({"B", "C", "D"}, self.option_ids(game, "A"))
        self.choose(game, "A", noncreature.ref, allowed=False)
        self.choose(game, "A", "D")
        self.assertEqual({own.ref}, self.option_ids(game, "D"))
        self.choose(game, "B", own.ref, allowed=False)
        self.choose(game, "D", own.ref)
        self.assertEqual({"return", "decline"}, self.option_ids(game, "A"))
        self.choose(game, "A", "return")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "A"), (self.current(game, own).zone, self.current(game, own).controller))
        self.assertEqual("graveyard", self.current(game, noncreature).zone)
        self.replay(game, load=True)

    def test_actual_source_departure_still_allows_returning_only_the_opponents_chosen_creature(self):
        game = self.playing(60825003)
        source = self.add(game.engine, "Dawnbreak Reclaimer")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        their = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.prepare(game)
        self.checkpoint(game)
        self.end_step_trigger(game, source)
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", self.current(game, source).zone)
        self.assertEqual({their.ref}, self.option_ids(game, "A"))
        self.choose(game, "A", their.ref)
        self.assertEqual({"return", "decline"}, self.option_ids(game, "A"))
        self.choose(game, "A", "return")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "B"), (self.current(game, their).zone, self.current(game, their).controller))
        self.replay(game, load=True)
