"""Native Adventure cost offers and the exact public outcomes of a linked Mill."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.cast_cost_modifiers import ADVENTURE_PERMANENT_COST_CAPABILITY, PublicCastCostModifierV2Spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_mill_cards import (
    MILL_ADVENTURES_TO_HAND_CAPABILITY,
    PUBLIC_MILLED_CARDS_CAPABILITY,
    MillAdventuresToHand,
)
from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions
from scripts.build_test_database import build_fixture_database


BELUNA = "Beluna Grandsquall // Seek Thrills"
DRAGON = "Emerald Dragon // Dissonant Wave"
ALTAR = "Altar of Bhaal // Bone Offering"
PROFILE = "commander_review"


class CommittedMillAdventuresTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        database = folder / "committed-mill-adventures.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        pieces = [fixtures / "mill-committed-adventure-cards.json"]
        for name, supported in (
            ("ability-source-counter-cards", {DRAGON, ALTAR}),
            ("committed-milled-creature-tokens-cards",
             {"Grizzly Bears", "Isamaru, Hound of Konda", "Leyline of the Void", "Plains", "Rest in Peace"}),
        ):
            data = json.loads((fixtures / (name + ".json")).read_bytes())
            cards = [card for card in data["cards"] if card["name"] in supported]
            assert {card["name"] for card in cards} == supported
            ids = {card["oracle_id"] for card in cards}
            rulings = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            part = folder / (name + ".json")
            part.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": rulings}), encoding="utf-8")
            pieces.append(part)
        build_fixture_database(pieces, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Committed Mill Adventures", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def compile_original(self, card=None):
        return compile_oracle_card(card or self.db.lookup(BELUNA), capability_registry=self.registry,
                                   capability_profile=PROFILE)

    def cast_named_face(self, game, card, face, *, seat="A"):
        self.priority(game, seat)
        rows = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in rows if row.get("card") == card.ref and row.get("face") == face)
        command = {"action_id": offer["id"], "face": face, "pay": "auto"}
        if offer.get("cost_options"):
            command["cost_option"] = offer["cost_options"][0]["id"]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D" if seat != "D" else "pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(face, game.state.stack[-1].chosen_face)

    def test_complete_original_requires_both_closed_results(self):
        ir = self.compile_original()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        cost, = (node for face in ir.faces for node in face.nodes
                 if ADVENTURE_PERMANENT_COST_CAPABILITY in node.capability_dependencies)
        descriptor = cost.handlers[0]["modifier"]
        self.assertEqual(3, descriptor["schema_version"])
        spec = PublicCastCostModifierV2Spec.from_dict(descriptor)
        self.assertEqual(1, spec.generic_reduction)
        with self.assertRaises(ValueError):
            PublicCastCostModifierV2Spec.from_dict({**descriptor, "mana_adjustment": {"GENERIC": -2}})
        result, = (node for face in ir.faces for node in face.nodes
                   if MILL_ADVENTURES_TO_HAND_CAPABILITY in node.capability_dependencies)
        self.assertIn(PUBLIC_MILLED_CARDS_CAPABILITY, result.capability_dependencies)
        self.assertEqual((MillAdventuresToHand().effect(),), result.effects)
        for bad in ({"schema_version": True, "kind": "all_adventure_to_hand"},
                    {"schema_version": 1, "kind": "all_adventure_to_hand", "target": "graveyard"}):
            with self.assertRaises(ValueError):
                MillAdventuresToHand.from_dict(bad)

    def test_permanent_face_pays_one_less_and_other_spell_faces_keep_their_cost(self):
        game = self.session(6859401)
        reducer = self.add(game.engine, BELUNA)
        dragon = self.add(game.engine, DRAGON, zone="hand")
        other_dragon = self.add(game.engine, DRAGON, seat="B", zone="hand", ref="opponents-adventure")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        for card in (reducer, dragon, other_dragon):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 4, "G": 2})
        self.checkpoint(game)
        dragon_type = "Creature — Dragon"
        discounts = lambda seat, card, **kwargs: active_fixed_spell_cost_reductions(game.engine, seat, card, **kwargs)
        self.assertEqual([1], [row.generic_reduction for row in discounts("A", dragon, cast_type_line=dragon_type)])
        self.assertFalse(discounts("A", dragon, cast_type_line="Instant — Adventure"))
        self.assertFalse(discounts("A", dragon, cast_type_line=dragon_type, face_down_method="morph"))
        self.assertFalse(discounts("B", other_dragon, cast_type_line=dragon_type))
        self.assertFalse(discounts("A", bear, cast_type_line="Creature — Bear"))
        self.cast_named_face(game, dragon, "Emerald Dragon")
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[dragon.object_id].zone)
        self.replay(game, load=True)

    def resolve_seek(self, game, caster, *, replacement):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 2, "G": 1, "U": 1, "R": 1})
        self.checkpoint(game)
        self.cast_named_face(game, caster, "Seek Thrills")
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        pending = self.resolve(game)
        if replacement:
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            hidden = tuple(game.state.players["A"].zones["library"])
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                projected = json.dumps(game.packet(viewer, full=True))
                self.assertTrue(all(object_id not in projected for object_id in hidden))
            game = self.replay(game, load=True)
            for _ in range(8):
                if pending is None:
                    break
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                command = {"action_id": "choose", "replacement": options[0]["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                pending = self.resolve(game)
        self.assertIsNone(pending)
        return game

    def test_short_mill_returns_only_its_adventures_from_graveyard_or_public_exile(self):
        for replacement in (False, True):
            with self.subTest(replacement=replacement):
                game = self.session(6859402 + int(replacement))
                for object_id in tuple(game.state.players["A"].zones["library"]):
                    game.engine.move_card(object_id, "hand", reason="Set a short library", log=False)
                caster = self.add(game.engine, BELUNA, zone="hand")
                outside = self.add(game.engine, ALTAR, zone="graveyard", ref="not-from-this-mill")
                plain = self.add(game.engine, "Grizzly Bears", zone="library")
                dragon = self.add(game.engine, DRAGON, zone="library")
                altar = self.add(game.engine, ALTAR, zone="library")
                for card in (plain, dragon, altar):
                    card.known_to = []
                    card.revealed_to = []
                self.assert_closed(game, caster)
                if replacement:
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace", seat="C"))
                    self.assert_closed(game, self.add(game.engine, "Leyline of the Void", seat="D"))
                game = self.resolve_seek(game, caster, replacement=replacement)
                self.assertEqual("exile", game.state.cards[caster.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[outside.object_id].zone)
                expected_mill_zone = "exile" if replacement else "graveyard"
                self.assertEqual(expected_mill_zone, game.state.cards[plain.object_id].zone)
                self.assertEqual(("hand", "hand"), tuple(game.state.cards[card.object_id].zone for card in (dragon, altar)))
                mill, = (event for event in game.state.events if event.code == "card.mill")
                self.assertEqual(3, mill.details["count"])
                self.assertEqual([altar.ref, dragon.ref, plain.ref], mill.details["objects"])
                self.replay(game, load=True)

    def test_hidden_adventure_and_reentered_public_object_cannot_resume(self):
        from quorune.errors import GameRuleError
        from quorune.milling import MillRequest, mill_cards
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.rules.committed_mill_cards import _current_mill_move_cards
        from quorune.semantic_runtime import zone_replacements

        game = self.session(70117481)
        engine = game.engine
        public = self.add(engine, DRAGON, zone="library", ref="public-adventure")
        secret = self.add(engine, ALTAR, zone="library", ref="hidden-adventure")
        for card in (public, secret):
            card.known_to = []
            card.revealed_to = []
        self.prepare(game)
        original = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            effect_id="fixture:hidden-mill", source_id="fixture:hidden-mill",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "graveyard"},
                        "logical_object_id": {"eq": secret.logical_object_id}},
            operations=(SetField("destination", "hand"),),
        )

        def collect(host, **kwargs):
            return (*original(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", collect):
            result = mill_cards(engine, MillRequest("A", "A", 2, "mixed public and private"))
        self.assertEqual(("hand", "graveyard"), tuple(row.destination for row in result.cards))
        event, = (row for row in game.state.events if row.code == "card.mill")
        self.assertEqual([public.ref], event.details["objects"])
        move, = MillAdventuresToHand().from_committed_result(engine, result).effects
        snapshots = move["cards"]
        self.assertEqual((public.object_id,), tuple(row["object_id"] for row in snapshots))
        self.assertEqual((public,), _current_mill_move_cards(engine, snapshots, "A"))
        self.assertEqual((), _current_mill_move_cards(engine, snapshots, "B"))
        # A damaged index and mismatched receipt cannot substitute a
        # different physical card even if the logical identifier matches.
        with patch.object(public, "object_id", secret.object_id):
            forged = [{**snapshots[0], "logical_object_id": public.logical_object_id}]
            self.assertEqual((), _current_mill_move_cards(engine, forged, "A"))
        with patch.object(public, "face_down", True):
            self.assertEqual((), _current_mill_move_cards(engine, snapshots, "A"))
            self.assertEqual((), MillAdventuresToHand().from_committed_result(engine, result).effects)
        for invalid in ([snapshots[0], snapshots[0]], [{**snapshots[0], "zone": "hand"}],
                        [{**snapshots[0], "ref": public.ref}]):
            before = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                _current_mill_move_cards(engine, invalid, "A")
            self.assertEqual(before, authoritative_state_hash(game.state))
        engine.move_card(secret.object_id, "graveyard", log=False)
        engine.move_card(public.object_id, "exile", log=False)
        engine.move_card(public.object_id, "graveyard", log=False)
        self.assertNotEqual(snapshots[0]["logical_object_id"], game.state.cards[public.object_id].logical_object_id)
        self.assertEqual((), _current_mill_move_cards(engine, snapshots, "A"))
        self.assertEqual((), MillAdventuresToHand().from_committed_result(engine, result).effects)

    def test_missing_rule_production_cannot_close_the_printed_spell(self):
        with patch("quorune.compiler.mill_templates.committed_mill_card_template", return_value=None):
            self.assertNotEqual("exact", self.compile_original().status)
        with patch("quorune.compiler.public_cast_cost_modifiers.public_cast_cost_modifier_v2_template", return_value=None):
            self.assertNotEqual("exact", self.compile_original().status)
        original = self.db.lookup(BELUNA)
        alternate = dict(original.faces[1])
        alternate["oracle_text"] = alternate["oracle_text"].replace("Mill seven cards.", "Mill six cards.")
        changed = replace(original, faces=(original.faces[0], alternate))
        self.assertNotEqual("exact", self.compile_original(changed).status)


MANUAL = "Monster Manual // Zoological Study"
BOOK = "Monster Manual"
STUDY = "Zoological Study"


class RequiredCreatureMillAdventureTests(InheritedNativeFixture, unittest.TestCase):
    cast_named_face = CommittedMillAdventuresTests.cast_named_face

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "monster-manual.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/monster-manual-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Monster Manual Adventure", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def top_cards(self, game, names, *, seat="A"):
        cards = tuple(self.add(game.engine, name, seat=seat, zone="library", ref=f"manual-{seat}-library-{index}")
                      for index, name in enumerate(names))
        library = game.state.players[seat].zones["library"]
        for card in cards:
            library.remove(card.object_id)
            card.known_to = []
            card.revealed_to = []
        library.extend(card.object_id for card in reversed(cards))
        return cards

    def start(self, game, source, *, mana, other_mana=None):
        self.assert_closed(game, source)
        self.prepare(game, active="A", actor="A", mana=mana)
        game.state.config.semantic_policy = "trusted_only"
        for seat, colors in (other_mana or {}).items():
            game.state.players[seat].mana_pool.update(colors)
        self.checkpoint(game)

    def pending_mill_choice(self, game, seat, expected):
        choice = self.resolve(game)
        self.assertIsNotNone(choice)
        self.assertEqual(("semantic.choice", [seat]), (choice.kind, choice.actors))
        view = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]
        self.assertEqual(set(expected), {row["id"] for row in view["objects"]})
        for observer in set("ABCD") - {seat}:
            self.assertIsNone(game.packet(f"pilot:{observer}", full=True)["decision"])

    def select_mill(self, game, seat, cards, *, valid=True):
        self.send(game, seat, {"action_id": "choose", "cards": [card.ref for card in cards]}, valid=valid)

    def zone(self, game, card):
        return game.state.cards[card.object_id].zone

    def test_actual_study_recovers_exact_physical_card_and_artifact_chooses_privately_after_removal(self):
        from quorune.adventure import adventure_cast_permission

        game = self.session(1509001)
        source = self.add(game.engine, MANUAL, zone="hand")
        prior = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="manual-prior-bear")
        opponent_graveyard = self.add(game.engine, "Runeclaw Bear", zone="graveyard", ref="manual-foreign-repeat", seat="C")
        hidden = self.add(game.engine, "Memnite", zone="hand", ref="manual-private-creature")
        foreign = self.add(game.engine, "Memnite", zone="hand", seat="D", ref="manual-foreign-hand")
        hand_land = self.add(game.engine, "Plains", zone="hand", ref="manual-private-land")
        removal = self.add(game.engine, "Disenchant", zone="hand", seat="B")
        self.assert_closed(game, removal)
        first, land, artifact, second, last = self.top_cards(
            game, ("Grizzly Bears", "Forest", ALTAR, "Runeclaw Bear", "Plains"),
        )
        self.start(game, source, mana={"C": 6, "G": 3}, other_mana={"B": {"C": 1, "W": 1}})
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertEqual({BOOK, STUDY}, {row["face"] for row in rows if row.get("card") == source.ref})
        self.cast_named_face(game, source, STUDY)
        adventure = game.state.stack[-1]
        self.assertEqual((source.object_id, 3, []),
                         (adventure.card_object_id, game.engine._target_snapshot(adventure.ref)["mana_value"], list(adventure.targets)))
        self.assertEqual({"C": 4, "G": 2}, {color: game.state.players["A"].mana_pool[color] for color in ("C", "G")})
        self.pending_mill_choice(game, "A", (first.ref, second.ref))
        game = self.replay(game, load=True)
        for seat, denied in (("B", [first]), ("A", []), ("A", [first, second]),
                             ("A", [prior]), ("A", [opponent_graveyard]), ("A", [land]), ("A", [artifact])):
            self.select_mill(game, seat, denied, valid=False)
        self.select_mill(game, "A", [first])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["hand", "graveyard", "graveyard", "graveyard", "graveyard"],
                         [self.zone(game, card) for card in (first, land, artifact, second, last)])
        self.assertEqual("graveyard", self.zone(game, prior))
        mill, = [row for row in game.state.events if row.code == "card.mill"]
        self.assertEqual((5, [first.ref, land.ref, artifact.ref, second.ref, last.ref]),
                         (mill.details["count"], mill.details["objects"]))

        physical = game.state.cards[source.object_id]
        self.assertEqual("exile", physical.zone)
        self.assertTrue(adventure_cast_permission(game.engine, "A", physical))
        self.assertFalse(adventure_cast_permission(game.engine, "B", physical))
        game = self.replay(game, load=True)
        self.cast_named_face(game, game.state.cards[source.object_id], BOOK)
        item = game.state.stack[-1]
        self.assertEqual((source.object_id, 4), (item.card_object_id, game.engine._target_snapshot(item.ref)["mana_value"]))
        self.resolve_top(game)
        self.assertEqual("battlefield", self.zone(game, source))
        self.assertFalse(adventure_cast_permission(game.engine, "A", game.state.cards[source.object_id]))
        self.priority(game, "A")
        acts = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in acts if row["id"].startswith(f"activate:{source.ref}:")]
        self.send(game, "D", {"action_id": offer["id"], "pay": "auto"}, valid=False)
        self.send(game, "A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual([], list(game.state.stack[-1].targets))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.zone(game, source))

        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        projected = json.dumps(game.packet("pilot:A", full=True)["decision"])
        self.assertIn(first.ref, projected)
        self.assertIn(hidden.ref, projected)
        self.assertNotIn(hand_land.ref, projected)
        self.assertNotIn(foreign.ref, projected)
        for actor in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            view = game.packet(actor, full=True)
            self.assertIsNone(view["decision"])
            self.assertNotIn(hidden.ref, json.dumps(view))
        game = self.replay(game, load=True)
        self.send(game, "A", {"action_id": "choose", "card": hand_land.ref}, valid=False)
        self.send(game, "D", {"action_id": "choose", "card": hidden.ref}, valid=False)
        declined = self.replay(game, load=True)
        self.send(declined, "A", {"action_id": "choose", "card": ""})
        self.assertEqual("hand", self.zone(declined, hidden))
        self.replay(declined, load=True)
        self.send(game, "A", {"action_id": "choose", "card": hidden.ref})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.zone(game, hidden))
        self.assertEqual("hand", self.zone(game, first))
        self.assertFalse(game.state.cards[hidden.object_id].tapped)
        self.replay(game, load=True)

    def test_doubled_single_mill_sums_and_moves_each_but_offers_one_controller_pick(self):
        from quorune.errors import GameRuleError
        from quorune.milling import MillRequest, mill_cards
        from quorune.rules.committed_mill_cards import (
            MillOneCreatureToHand, MillOneLandToHandWithTownLife, public_milled_mana_value,
        )
        from quorune.rules.milled_creature_land_to_hand import MillRequiredCreatureToHand, mill_hand_choice

        game = self.session(70117482)
        engine = game.engine
        bruvac = self.add(engine, "Bruvac the Grandiloquent", seat="C")
        self.assert_closed(game, bruvac)
        first, second, land = self.top_cards(game, (DRAGON, DRAGON, "Plains"))
        self.prepare(game)
        request = MillRequest("A", "A", 1, "doubled single mill")
        initial = authoritative_state_hash(game.state)
        with patch.object(second, "ref", first.ref):
            with self.assertRaisesRegex(GameRuleError, "unique top snapshot"):
                mill_cards(engine, request)
        self.assertEqual(initial, authoritative_state_hash(game.state))
        result = mill_cards(engine, request)
        self.assertEqual((1, 2), (result.requested_count, result.effective_count))
        self.assertEqual((first.ref, second.ref), result.refs)
        before = authoritative_state_hash(game.state)
        # An ambiguous choice key must never silently overwrite a branch.
        left, right = result.cards
        duplicate = replace(right, identity=replace(right.identity, ref=left.identity.ref))
        with self.assertRaises(GameRuleError):
            replace(result, cards=(left, duplicate))
        self.assertEqual(12, public_milled_mana_value(engine, result, require_record=True))
        move, = MillAdventuresToHand().from_committed_result(engine, result).effects
        self.assertEqual((first.object_id, second.object_id), tuple(row["object_id"] for row in move["cards"]))
        mandatory, = MillRequiredCreatureToHand().from_committed_result(engine, result).effects
        spec, candidates = mill_hand_choice(mandatory, actor="A")
        self.assertEqual((1, 1), (spec.minimum, spec.maximum))
        self.assertEqual(result.refs, tuple(row.ref for row in candidates))
        for other in ("B", "C", "D"):
            with self.assertRaises(ValueError):
                mill_hand_choice(mandatory, actor=other)
        optional, = MillOneCreatureToHand().from_committed_result(engine, result).effects
        branches = optional["then_by_choice"]
        self.assertEqual({"decline", "card:" + first.ref, "card:" + second.ref}, set(branches))
        self.assertFalse(branches["decline"])
        for card in (first, second):
            branch, = branches["card:" + card.ref]
            self.assertEqual((card.ref, card.logical_object_id), (branch["card"], branch["expected_object_identity"]))
        self.assertFalse(MillOneLandToHandWithTownLife().from_committed_result(engine, result).effects)
        self.assertEqual("library", self.zone(game, land))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_optional_hand_choices_respect_type_and_recheck_each_incarnation(self):
        from quorune.milling import MillRequest, mill_cards
        from quorune.rules.committed_mill_cards import (
            MILL_TOWN_HAND_MOVE, MillOneCreatureToHand, MillOneLandToHandWithTownLife,
        )

        game = self.session(70117483)
        engine = game.engine
        creature, land = self.top_cards(game, ("Grizzly Bears", "Plains"))
        self.prepare(game)
        result = mill_cards(engine, MillRequest("A", "A", 2, "mixed cohort"))
        combat = MillOneCreatureToHand()
        town = MillOneLandToHandWithTownLife()
        for spec, eligible in ((combat, creature), (town, land)):
            with self.subTest(card=eligible.ref):
                offer, = spec.from_committed_result(engine, result).effects
                self.assertEqual("A", offer["player"])
                key = "card:" + eligible.ref
                self.assertEqual(("decline", key), tuple(row["id"] for row in offer["options"]))
                branch, = offer["then_by_choice"][key]
                self.assertEqual(eligible.ref, branch["card"])
                self.assertEqual(eligible.logical_object_id, branch["expected_object_identity"])
                self.assertEqual(eligible.zone_change_counter, branch["expected_zone_change_counter"])
                self.assertEqual(spec is town, MILL_TOWN_HAND_MOVE in branch)
        engine.move_card(land.object_id, "hand", log=False)
        engine.move_card(land.object_id, "graveyard", log=False)
        self.assertEqual((), town.from_committed_result(engine, result).effects)
        remaining, = combat.from_committed_result(engine, result).effects
        self.assertEqual({"decline", "card:" + creature.ref}, set(remaining["then_by_choice"]))
        engine.move_card(creature.object_id, "exile", log=False)
        self.assertEqual((), combat.from_committed_result(engine, result).effects)

    def test_actual_short_replaced_mill_can_choose_creature_beyond_original_five_from_public_exile(self):
        game = self.session(1509002)
        for ref in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(ref, "hand", reason="Set short library scenario", log=False)
        source = self.add(game.engine, MANUAL, zone="hand")
        outside = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="public-receipt-outside")
        bruvac = self.add(game.engine, "Bruvac the Grandiloquent", seat="B")
        rest = self.add(game.engine, "Rest in Peace", seat="C")
        cards = self.top_cards(game, ("Grizzly Bears",) * 5 + (DRAGON, "Plains"))
        for control in (bruvac, rest):
            self.assert_closed(game, control)
        self.start(game, source, mana={"C": 2, "G": 1})
        self.cast_named_face(game, source, STUDY)
        for _ in range(9):
            choice = self.resolve(game)
            if choice.kind != "replacement.order":
                break
            chooser, = choice.actors
            options = game.packet(f"pilot:{chooser}", full=True)["decision"]["ctx"]["options"]
            self.send(game, chooser, {"action_id": "choose", "replacement": options[0]["id"]})
        self.pending_mill_choice(game, "A", [card.ref for card in cards[:6]])
        game = self.replay(game, load=True)
        self.assertEqual(["exile"] * 7, [self.zone(game, card) for card in cards])
        self.select_mill(game, "A", [outside], valid=False)
        self.select_mill(game, "A", [cards[6]], valid=False)
        self.select_mill(game, "A", [], valid=False)
        self.select_mill(game, "A", [cards[0], cards[5]], valid=False)
        self.select_mill(game, "B", [cards[0]], valid=False)
        self.select_mill(game, "A", [cards[5]])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["exile"] * 5 + ["hand", "exile"], [self.zone(game, card) for card in cards])
        self.assertEqual("exile", self.zone(game, source))
        self.assertEqual("graveyard", self.zone(game, outside))
        mill, = [event for event in game.state.events if event.code == "card.mill"]
        self.assertEqual(7, mill.details["count"])
        self.replay(game, load=True)

    def test_actual_copied_adventure_uses_its_controller_and_original_countered_has_no_permission(self):
        from quorune.adventure import ADVENTURE_PERMISSION, adventure_cast_permission

        game = self.session(1509003)
        source = self.add(game.engine, MANUAL, zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        copy_spell = self.add(game.engine, "Twincast", seat="C", zone="hand")
        own = self.top_cards(game, ("Grizzly Bears", "Forest", "Forest", "Forest", "Forest"))
        other = self.top_cards(game, ("Runeclaw Bear", "Forest", "Forest", "Forest", "Forest"), seat="C")
        for card in (counter, copy_spell):
            self.assert_closed(game, card)
        self.start(game, source, mana={"C": 2, "G": 1}, other_mana={"B": {"U": 2}, "C": {"U": 2}})
        self.cast_named_face(game, source, STUDY)
        original, = game.state.stack
        self.cast_for(game, "C", copy_spell, [original.ref])
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual(("spell_copy", "C", STUDY), (copied.kind, copied.controller, copied.chosen_face))
        self.pending_mill_choice(game, "C", (other[0].ref,))
        game = self.replay(game, load=True)
        self.select_mill(game, "A", [other[0]], valid=False)
        self.select_mill(game, "C", [other[0]])
        self.assertEqual("hand", self.zone(game, other[0]))
        self.assertEqual([original.ref], [part.ref for part in game.state.stack])
        self.assertEqual("stack", self.zone(game, source))
        self.assertFalse(any(ADVENTURE_PERMISSION in card.annotations for card in game.state.cards.values()))
        self.cast_for(game, "B", counter, [original.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, source))
        self.assertFalse(adventure_cast_permission(game.engine, "A", game.state.cards[source.object_id]))
        self.assertEqual(["library"] * 5, [self.zone(game, card) for card in own])
        mills = [row for row in game.state.events if row.code == "card.mill"]
        self.assertEqual(1, len(mills))
        self.replay(game, load=True)

    def test_actual_study_without_eligible_cards_resolves_intrinsic_adventure(self):
        from quorune.adventure import adventure_cast_permission

        game = self.session(1509004)
        source = self.add(game.engine, MANUAL, zone="hand")
        outside = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        mill = self.top_cards(game, ("Plains",) * 5)
        self.start(game, source, mana={"C": 2, "G": 1})
        self.cast_named_face(game, source, STUDY)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, outside))
        self.assertEqual(["graveyard"] * 5, [self.zone(game, card) for card in mill])
        physical = game.state.cards[source.object_id]
        self.assertEqual("exile", physical.zone)
        self.assertTrue(adventure_cast_permission(game.engine, "A", physical))
        self.replay(game, load=True)

    def test_both_printed_faces_and_required_mill_runtime_dependency_are_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.milled_creature_land_to_hand import (
            MILL_REQUIRED_CREATURE_CAPABILITY, MillRequiredCreatureToHand,
        )
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(MANUAL, fuzzy=False)
        args = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        normal, adventure = ir.faces
        self.assertEqual((BOOK, STUDY), (normal.face_name, adventure.face_name))
        ability, = normal.nodes
        self.assertEqual(("activate", "put_card_from_hand"), (ability.event, ability.effects[0]["op"]))
        effect, = adventure.nodes[0].effects
        self.assertEqual(MillRequiredCreatureToHand().effect(), effect)
        self.assertIn(MILL_REQUIRED_CREATURE_CAPABILITY, adventure.nodes[0].capability_dependencies)
        report, semantics = register_card(self.db, self.registry, MANUAL)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [item for item in semantics.programs_for_oracle(card.oracle_id, event="resolve")
                    if MILL_REQUIRED_CREATURE_CAPABILITY in item.capability_dependencies]
        kept = tuple(cap for cap in program.capability_dependencies if cap != MILL_REQUIRED_CREATURE_CAPABILITY)
        missing = replace(program, capability_dependencies=kept, capability_closure=self.registry.closure(kept, profile=PROFILE).to_dict())
        for wrong in (missing, replace(program, effects=({**effect, "count": 4},)),
                      replace(program, effects=({**effect, "followup": {**effect["followup"], "schema_version": True}},))):
            result = bind_semantic_program_runtime(wrong, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)
        for left, right in (("Mill five", "Mill four"), ("a creature card", "up to one creature card"),
                            ("milled this way", "from your graveyard"), ("your hand", "the battlefield")):
            face = {**card.faces[1], "oracle_text": card.faces[1]["oracle_text"].replace(left, right)}
            self.assertNotEqual("exact", compile_oracle_card(replace(card, faces=(card.faces[0], face)), **args).status)
        with patch("quorune.compiler.mill_templates.committed_mill_card_template", return_value=None):
            self.assertEqual(1, len(compile_oracle_card(card, **args).material_residuals))
