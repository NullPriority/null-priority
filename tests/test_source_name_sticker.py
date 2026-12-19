"""Paper name-sticker setup and normal Goblin trigger witnesses."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import PropertyMock, patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.name_stickers import (
    ACCESS, Marker, MarkerKind, NameSticker, StickerInstruction, StickerMove, access, choices,
    limited_registration, placement_choices, placements, registration, resolve_sticker, sheet_slots, stickered, unused_slots,
)
from quorune.rules.name_sticker_sheets import NAME_STICKER_SHEETS
from scripts.build_test_database import build_fixture_database

SOURCE = "_____ Goblin"
MYR_SLOT = "43f5ce56-6ad1-4a42-b1d7-26f1c7933693:2"
SIX_SLOT = "065cdf8d-6874-4ab6-a08e-79bd88b245bd:1"
HOT_DOG_SLOT = "481c3bfe-2293-447d-aa03-3ea6ed9321aa:1"


class SourceNameStickerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixture_root = ROOT / "tests/fixtures"
        path = Path(cls.temporary.name) / "name-sticker.sqlite3"
        build_fixture_database([
            fixture_root / "source-name-sticker-cards.json",
            fixture_root / "committed-damage-dealer-optional-draw-cards.json",
            fixture_root / "targeted-opponent-library-top-exile-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = cls.make_deck()

    @staticmethod
    def make_deck(*, sheets=True):
        commander = "Isamaru, Hound of Konda"
        entries = [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)]
        if sheets:
            entries += [DeckEntry(name, 1, "stickers") for name, _words in NAME_STICKER_SHEETS.values()]
        return DeckDefinition("Captured constructed name stickers", entries, [commander])

    def test_revealed_names_and_access_are_stable_and_independent(self):
        from quorune.rules.name_stickers import revealed_sheets

        scene = self.session(74234101)
        player = scene.state.players["A"]
        setup = access(player)
        expected = {key: [NAME_STICKER_SHEETS[sheet][0] for sheet in setup[key]]
                    for key in ("registered", "chosen")}
        event, = (e for e in scene.state.events if e.code == "sticker.sheets" and e.actor == "A")
        self.assertEqual(expected, event.details)
        self.assertEqual(expected, revealed_sheets(player))
        self.assertEqual(setup, registration(self.db, self.deck, seed=74234101, seat="A"))
        self.assertEqual({(sheet, slot) for sheet in setup["chosen"] for slot in range(3)},
                         {(s.sheet, s.slot) for s in choices(scene.state, "A")})
        revealed_sheets(player)["chosen"].clear()
        self.assertEqual(expected, revealed_sheets(player))
        self.assertEqual(setup, access(player))

    def test_slot_identity_is_per_owner_and_never_per_label(self):
        from types import SimpleNamespace
        from quorune.rules.name_stickers import PLACEMENTS, NameStickerPlacement

        setup = registration(self.db, self.deck, seed=13, seat="A")
        state = SimpleNamespace(players={s: SimpleNamespace(stats={ACCESS: setup}) for s in "AB"}, cards={})
        first, second, *rest = choices(state, "A")
        with patch.object(NameSticker, "text", new_callable=PropertyMock, return_value="Same"):
            self.assertEqual(first.text, second.text)
            self.assertNotEqual(first, second)
            row = NameStickerPlacement(first, 0, 1).to_dict()
            card = SimpleNamespace(zone="exile", owner="A", annotations={PLACEMENTS: [row]})
            state.cards["one"] = card
            self.assertEqual((second, *rest), choices(state, "A"))
            self.assertEqual((first, second, *rest), choices(state, "B"))
            state.cards["two"] = SimpleNamespace(zone="battlefield", owner="A", annotations={PLACEMENTS: [row]})
            with self.assertRaises(ValueError):
                choices(state, "A")
            del state.cards["two"]
            card.zone = "hand"
            with self.assertRaises(ValueError):
                choices(state, "A")
            card.zone = "exile"
            other = next(sheet for sheet in setup["registered"] if sheet not in setup["chosen"])
            row["sticker"] = NameSticker(other, 0).key
            with self.assertRaises(ValueError):
                choices(state, "A")

    def test_position_reapplies_after_name_changes_and_ignores_blank_words(self):
        from quorune.rules.name_stickers import name_with_sticker, name_words

        for invalid in (-1, True, 1.5, "0"):
            with self.assertRaises(ValueError):
                name_with_sticker("Wolf", "Myr", invalid)
        name = "Wolf   in _____ Narrow-Minded Clothing!"
        self.assertEqual(["Wolf", "in", "Narrow-Minded", "Clothing!"], name_words(name))
        self.assertEqual("Wolf in Hot Dog Narrow-Minded Clothing!", name_with_sticker(name, "Hot Dog", 2))
        self.assertEqual("Wolf Hot Dog", name_with_sticker("Wolf", "Hot Dog", 2))
        self.assertEqual("Hot Dog", name_with_sticker(None, "Hot Dog", 2))
        self.assertEqual("Hot Myr Dog Wolf", name_with_sticker(name_with_sticker("Wolf", "Hot Dog", 0), "Myr", 1))

    def test_letter_occurrences_and_distinct_vowels_are_separate(self):
        sticker = NameSticker.parse(HOT_DOG_SLOT)
        self.assertEqual(2, sticker.letter_count("oO"))
        self.assertEqual(3, sticker.letter_count("Oh"))
        self.assertEqual(0, sticker.letter_count("Y"))
        self.assertEqual(1, sticker.red_mana)
        for printed, count, vowels in (("AaA", 3, 1), ("YyAa", 2, 2), ("Brr", 0, 0)):
            with patch.object(NameSticker, "text", new_callable=PropertyMock, return_value=printed):
                self.assertEqual((count, vowels), (sticker.letter_count("a"), sticker.red_mana))
        self.assertEqual(1, NameSticker.parse(MYR_SLOT).red_mana)
        self.assertEqual(6, NameSticker.parse(SIX_SLOT).red_mana)
        with self.assertRaises(ValueError):
            sticker.letter_count(" ")

    def test_registration_rejects_incomplete_and_duplicate_sheets_and_samples_three(self):
        scene = self.session(74234101)
        player = scene.state.players["A"]
        access_view = access(player)
        self.assertEqual((10, 3), (len(access_view["registered"]), len(access_view["chosen"])))
        self.assertEqual(3, len(set(access_view["chosen"])))
        self.assertEqual(9, len(choices(scene.state, "A")))
        self.assertEqual(31, self.deck.total_cards())
        self.assertTrue(any(e.code == "sticker.sheets" and e.actor == "A" for e in scene.state.events))
        for entries in (self.deck.entries[:-1], self.deck.entries + [self.deck.entries[-1]]):
            with self.assertRaises(GameRuleError):
                registration(self.db, DeckDefinition(self.deck.name, entries, self.deck.commanders), seed=1, seat="A")
        self.assertIsNone(registration(self.db, self.make_deck(sheets=False), seed=1, seat="A"))
        original = self.deck
        self.deck = DeckDefinition(original.name, [*original.entries, DeckEntry("Ancestral Hot Dog Minotaur", 1)], original.commanders)
        try:
            with self.assertRaisesRegex(GameRuleError, "register separately"):
                self.session(74234105)
        finally:
            self.deck = original
        self.assertEqual((1, 6), (NameSticker.parse(MYR_SLOT).red_mana, NameSticker.parse(SIX_SLOT).red_mana))
        self.assertEqual("Hot Dog", NameSticker.parse(HOT_DOG_SLOT).text)
        with patch.object(NameSticker, "red_mana", new_callable=PropertyMock, return_value=0):
            with self.assertRaises(AssertionError):
                self.assertEqual((1, 6), (NameSticker.parse(MYR_SLOT).red_mana, NameSticker.parse(SIX_SLOT).red_mana))

    def game_with_slot(self, slot, seed):
        for nonce in range(40):
            selected = registration(self.db, self.deck, seed=seed + nonce, seat="A")["chosen"]
            if slot.split(":")[0] in selected:
                return self.session(seed + nonce)
        self.fail("Fixture had no game seed containing the required independent slot")

    def cast_source(self, game):
        source = self.add(game.engine, SOURCE, zone="hand", ref="sticker-goblin")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "R": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        return source

    def choose(self, game, seat, value, *, succeeds=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", "choice": value})
        self.assertEqual(succeeds, result.ok, result.summary)
        if not succeeds:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_actual_y_only_slot_is_used_once_and_adds_exact_red_with_replay(self):
        game = self.game_with_slot(MYR_SLOT, 74234121)
        source = self.cast_source(game)
        pending = self.resolve(game)
        self.assertEqual(("A",), tuple(pending.actors))
        self.choose(game, "B", MYR_SLOT, succeeds=False)
        self.choose(game, "A", "invalid-sheet:0", succeeds=False)
        game = self.replay(game, load=True)
        self.choose(game, "A", MYR_SLOT)
        self.assertEqual(("A",), tuple(game.state.pending_decision.actors))
        before = game.state.players["A"].mana_pool.get("R", 0)
        self.choose(game, "A", "1")
        card = game.state.cards[source.object_id]
        self.assertEqual("Goblin Myr", game.engine._effective_card_data(card)["name"])
        self.assertEqual(before + 1, game.state.players["A"].mana_pool["R"])
        self.assertNotIn(MYR_SLOT, {sticker.key for sticker in choices(game.state, "A")})
        row, = placements(card)
        self.assertEqual((MYR_SLOT, 1), (row.sticker.key, row.position))
        self.replay(game, load=True)

    def test_actual_restored_name_sticker_distinguishes_picker_and_position_controller(self):
        game = self.game_with_slot(SIX_SLOT, 74234141)
        engine = game.engine
        source = self.add(engine, SOURCE, zone="hand", ref="sticker-goblin")
        control = self.add(engine, "Word of Seizing", seat="B", zone="hand")
        for index in range(5):
            self.add(engine, "Mountain", seat="B", ref=f"sticker-mana-{index}")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "R": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.cast_for(game, "B", control, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        pending = self.resolve(game)
        self.assertEqual(("A",), tuple(pending.actors))
        self.choose(game, "A", SIX_SLOT)
        self.assertEqual(("B",), tuple(game.state.pending_decision.actors))
        self.choose(game, "A", "0", succeeds=False)
        game = self.replay(game, load=True)
        before = {seat: game.state.players[seat].mana_pool.get("R", 0) for seat in "AB"}
        self.choose(game, "B", "0")
        self.assertEqual((before["A"] + 6, before["B"]),
                         tuple(game.state.players[seat].mana_pool.get("R", 0) for seat in "AB"))
        current = game.state.cards[source.object_id]
        self.assertEqual("Delusionary Goblin", game.engine._effective_card_data(current)["name"])
        self.replay(game, load=True)

    def test_decline_no_sheet_and_public_to_hidden_continuity(self):
        game = self.game_with_slot(HOT_DOG_SLOT, 74234161)
        source = self.cast_source(game)
        self.resolve(game)
        before = game.state.players["A"].mana_pool.get("R", 0)
        self.choose(game, "A", "decline")
        self.assertEqual(before, game.state.players["A"].mana_pool.get("R", 0))
        self.assertFalse(placements(game.state.cards[source.object_id]))
        self.replay(game, load=True)

        game = self.game_with_slot(HOT_DOG_SLOT, 74234171)
        source = self.cast_source(game)
        self.resolve(game)
        self.choose(game, "A", HOT_DOG_SLOT)
        self.choose(game, "A", "2", succeeds=False)
        self.choose(game, "A", "0")
        current = game.state.cards[source.object_id]
        original, = placements(current)
        self.assertEqual("Hot Dog Goblin", game.engine._effective_card_data(current)["name"])
        game.engine.move_card(current.object_id, "exile", reason="Explicit physical zone witness")
        renewed, = placements(game.state.cards[source.object_id])
        self.assertEqual((original.sticker, original.position), (renewed.sticker, renewed.position))
        self.assertEqual(current.zone_timestamp + 1, renewed.timestamp)
        from quorune.continuous_effect_model import Layer
        current = game.state.cards[source.object_id]
        self.assertEqual("Hot Dog Goblin", game.engine._effective_card_data(current)["name"])
        self.assertEqual(SOURCE, game.engine._effective_card_data(current, maximum_layer=Layer.COPY)["name"])
        game.engine.move_card(current.object_id, "hand", reason="Explicit hidden zone witness")
        self.assertFalse(placements(game.state.cards[source.object_id]))
        self.assertIn(HOT_DOG_SLOT, {sticker.key for sticker in choices(game.state, "A")})

        previous = self.deck
        self.deck = self.make_deck(sheets=False)
        try:
            game = self.session(74234181)
            self.assertNotIn(ACCESS, game.state.players["A"].stats)
            source = self.cast_source(game)
            before = game.state.players["A"].mana_pool.get("R", 0)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(before, game.state.players["A"].mana_pool.get("R", 0))
            self.assertFalse(placements(game.state.cards[source.object_id]))
            self.replay(game, load=True)
        finally:
            self.deck = previous

    def test_ticket_payment_move_and_stale_replay(self):
        game = self.game_with_slot(HOT_DOG_SLOT, 74234201)
        first = self.add(game.engine, SOURCE, ref="first")
        second = self.add(game.engine, SOURCE, ref="second")
        sheet = HOT_DOG_SLOT.split(":")[0]
        flying = Marker(sheet, MarkerKind.ABILITY, 1)
        fresh = StickerInstruction("A", first.object_id, first.logical_object_id, flying)
        game.state.players["A"].counters["ticket"] = 2
        self.assertNotIn(flying, placement_choices(game.state, "A", first))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "Insufficient tickets"):
            resolve_sticker(game.engine, fresh)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.players["A"].counters["ticket"] = 3
        self.assertIn(flying, placement_choices(game.state, "A", game.state.cards[first.object_id]))
        before = authoritative_state_hash(game.state)
        with patch.object(game.engine, "_log", side_effect=RuntimeError("abort")):
            with self.assertRaisesRegex(RuntimeError, "abort"):
                resolve_sticker(game.engine, fresh)
        self.assertEqual(before, authoritative_state_hash(game.state))
        placed = resolve_sticker(game.engine, fresh)
        self.assertNotIn("ticket", game.state.players["A"].counters)
        self.assertNotIn(flying, unused_slots(game.state, "A"))
        self.assertIn("Flying", game.engine._effective_card_data(game.state.cards[first.object_id])["keywords"])
        move = StickerInstruction("A", second.object_id, second.logical_object_id, flying,
                                  StickerMove(first.object_id, first.logical_object_id, placed.timestamp))
        moved = resolve_sticker(game.engine, move)
        self.assertGreater(moved.timestamp, placed.timestamp)
        self.assertFalse(stickered(game.state.cards[first.object_id]))
        self.assertNotIn("Flying", game.engine._effective_card_data(game.state.cards[first.object_id])["keywords"])
        self.assertIn("Flying", game.engine._effective_card_data(game.state.cards[second.object_id])["keywords"])
        self.assertNotIn("ticket", game.state.players["A"].counters)
        self.checkpoint(game)
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        for stale in (fresh, move):
            with self.assertRaises(GameRuleError):
                resolve_sticker(game.engine, stale)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual((moved,), placements(game.state.cards[second.object_id]))
        self.assertEqual("Flying", moved.sticker.keyword)
        game.engine.move_card(second.object_id, "hand", reason="Return paid slot")
        self.assertIn(flying, unused_slots(game.state, "A"))
        with self.assertRaisesRegex(GameRuleError, "Insufficient tickets"):
            resolve_sticker(game.engine, fresh)

    def test_art_owner_only_and_copy_isolation(self):
        from quorune.continuous_effect_model import Layer

        game = self.game_with_slot(HOT_DOG_SLOT, 74234251)
        card = self.add(game.engine, SOURCE, ref="borrowed")
        game.state.players["A"].zones["battlefield"].remove(card.object_id)
        game.state.players["B"].zones["battlefield"].append(card.object_id)
        card.controller = "B"
        baseline = game.engine._effective_card_data(card)
        sheet = HOT_DOG_SLOT.split(":")[0]
        art = Marker(sheet, MarkerKind.ART, 0)
        before = authoritative_state_hash(game.state)
        self.assertIsNone(resolve_sticker(game.engine, StickerInstruction(
            "B", card.object_id, card.logical_object_id, art)))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual((), placement_choices(game.state, "B", card))
        self.assertIn(art, placement_choices(game.state, "A", card))
        resolve_sticker(game.engine, StickerInstruction("A", card.object_id, card.logical_object_id, art))
        self.assertTrue(stickered(card))
        self.assertFalse(card.counters)
        after_art = game.engine._effective_card_data(card)
        for key in ("name", "keywords", "power", "toughness", "type_line", "oracle_text"):
            self.assertEqual(baseline[key], after_art[key])
        game.state.players["A"].counters["ticket"] = 5
        resolve_sticker(game.engine, StickerInstruction(
            "A", card.object_id, card.logical_object_id, Marker(sheet, MarkerKind.STATS, 0)))
        resolve_sticker(game.engine, StickerInstruction(
            "A", card.object_id, card.logical_object_id, Marker(sheet, MarkerKind.ABILITY, 1)))
        resolve_sticker(game.engine, StickerInstruction(
            "A", card.object_id, card.logical_object_id, NameSticker.parse(HOT_DOG_SLOT),
            position=1, announcer="B"))
        self.assertEqual(4, len(placements(card)))
        self.assertFalse(card.counters)
        self.assertNotIn("ticket", game.state.players["A"].counters)
        effective = game.engine._effective_card_data(card)
        self.assertEqual(("Goblin Hot Dog", "1", "4"), tuple(effective[k] for k in ("name", "power", "toughness")))
        self.assertIn("Flying", effective["keywords"])
        copy = game.engine._effective_card_data(card, maximum_layer=Layer.COPY)
        self.assertEqual((SOURCE, "2", "2"), tuple(copy[k] for k in ("name", "power", "toughness")))
        self.assertNotIn("Flying", copy["keywords"])
        self.assertEqual("B", game.state.events[-1].actor)
        self.assertEqual("Goblin Hot Dog", game.state.events[-1].details["name"])

    def test_limited_only_reveals_opened_choices_to_all_seats_after_reload(self):
        with patch.object(self, "deck", self.make_deck(sheets=False)):
            game = self.session(74234311)
        sheets = list(NAME_STICKER_SHEETS)
        selected = [sheets[2], sheets[0]]
        self.assertIsNone(limited_registration(opened=sheets[:4], chosen=[]))
        for invalid in (sheets[:4], [sheets[4]], [sheets[0], sheets[0]]):
            with self.assertRaises(GameRuleError):
                limited_registration(opened=sheets[:4], chosen=invalid)
        data = limited_registration(opened=sheets[:4], chosen=selected)
        self.assertEqual({"schema_version": 2, "registered": selected, "chosen": selected}, data)
        game.state.players["A"].stats[ACCESS] = data
        self.assertEqual(set(selected), {marker.sheet for marker in unused_slots(game.state, "A")})
        expected = [NAME_STICKER_SHEETS[sheet][0] for sheet in selected]
        self.checkpoint(game)
        game = self.replay(game, load=True)
        for seat in "ABCD":
            summary = game.packet("pilot:" + seat, full=True)["state"]["players"]["A"]
            self.assertEqual({"registered": expected, "chosen": expected}, summary["sticker_sheets"])
        self.assertEqual(data, access(game.state.players["A"]))
        game.state.players["A"].stats[ACCESS]["registered"].append(sheets[1])
        with self.assertRaises(ValueError):
            access(game.state.players["A"])

    def test_constructed_more_than_ten_is_not_truncated(self):
        from types import SimpleNamespace

        # Exercise the upper-bound logic with an extra synthetic insert,
        # without registering that insert in the production catalog.
        extra = SimpleNamespace(oracle_id="fixture-11", type_line="Stickers", name="Alpha Beta Gamma")
        entries = [*self.deck.entries, DeckEntry(extra.name, 1, "stickers")]
        deck = DeckDefinition(self.deck.name, entries, self.deck.commanders)
        catalog = SimpleNamespace(lookup=lambda name, fuzzy: extra if name == extra.name
                                  else self.db.lookup(name, fuzzy=fuzzy))
        with patch.dict(NAME_STICKER_SHEETS, {extra.oracle_id: (extra.name, ("Alpha", "Beta", "Gamma"))}):
            result = registration(catalog, deck, seed=731, seat="A")
            self.assertEqual(sorted(NAME_STICKER_SHEETS), result["registered"])
            self.assertEqual(11, len(result["registered"]))
            self.assertEqual(3, len(set(result["chosen"])))
            self.assertTrue(set(result["chosen"]) < set(result["registered"]))
            self.assertEqual(result, registration(catalog, deck, seed=731, seat="A"))
            self.assertEqual(31, deck.total_cards())
            from quorune.rules.name_stickers import revealed_sheets
            exposed = revealed_sheets(SimpleNamespace(stats={ACCESS: result}))
            self.assertEqual(11, len(exposed["registered"]))
            self.assertIn(extra.name, exposed["registered"])
            self.assertEqual(3, len(exposed["chosen"]))

    def test_printed_slot_costs_match_the_catalog_and_equal_pairs_are_independent(self):
        for sheet in NAME_STICKER_SHEETS:
            lines = self.db.by_oracle_id(sheet).oracle_text.splitlines()
            for marker in sheet_slots(sheet):
                if isinstance(marker, NameSticker) or marker.kind is MarkerKind.ART:
                    self.assertEqual(0, marker.tickets)
                    continue
                line = lines[marker.slot + (2 if marker.stats else 0)]
                cost, printed = line.split(" — ", 1)
                self.assertEqual("{TK}" * marker.tickets, cost)
                self.assertEqual(printed, "/".join(map(str, marker.stats)) if marker.stats else marker.keyword)
        with patch.object(self, "deck", self.make_deck(sheets=False)):
            game = self.session(74234331)
        sheets = [HOT_DOG_SLOT.split(":")[0], "6614c21f-080e-441c-9ebb-c7369c1f52e1"]
        game.state.players["A"].stats[ACCESS] = limited_registration(opened=sheets, chosen=sheets)
        game.state.players["A"].counters["ticket"] = 4
        card = self.add(game.engine, SOURCE, ref="same-pair")
        first, second = (Marker(sheet, MarkerKind.STATS, 0) for sheet in sheets)
        self.assertEqual((1, 4), first.stats)
        self.assertEqual(first.stats, second.stats)
        self.assertNotEqual(first.key, second.key)
        for sticker in (first, second):
            self.assertIn(sticker, unused_slots(game.state, "A"))
            resolve_sticker(game.engine, StickerInstruction("A", card.object_id, card.logical_object_id, sticker))
            self.assertNotIn(sticker, unused_slots(game.state, "A"))
        self.assertEqual([first, second], [row.sticker for row in placements(card)])
        self.assertNotIn("ticket", game.state.players["A"].counters)

    def test_suppression_keeps_printed_grant_and_public_rebinds_all_slots(self):
        from quorune.continuous_effect_model import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin, ContinuousObjectIdentity,
            ContinuousOperation, Layer,
        )
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.object_predicate import ObjectQuerySpec

        game = self.game_with_slot(HOT_DOG_SLOT, 74234371)
        card = self.add(game.engine, SOURCE, ref="all-kinds")
        sheet = HOT_DOG_SLOT.split(":")[0]
        game.state.players["A"].counters["ticket"] = 5
        markers = (Marker(sheet, MarkerKind.ART, 0), Marker(sheet, MarkerKind.STATS, 0),
                   Marker(sheet, MarkerKind.ABILITY, 1))
        for marker in markers:
            resolve_sticker(game.engine, StickerInstruction("A", card.object_id, card.logical_object_id, marker))
        resolve_sticker(game.engine, StickerInstruction(
            "A", card.object_id, card.logical_object_id, NameSticker.parse(HOT_DOG_SLOT),
            position=1, announcer="A"))
        expected = placements(card)
        old = card.logical_object_id
        self.assertIn("Flying", game.engine._effective_card_data(card)["keywords"])
        commit_continuous_effect(game.state, ContinuousEffect(
            effect_id="fixture:suppress", source_id="fixture:source", layer=Layer.ABILITY, sublayer="6",
            timestamp=game.engine._next_zone_timestamp(), operations=(ContinuousOperation("remove_all_abilities"),),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(card.object_id, old),),
        ))
        self.assertNotIn("Flying", game.engine._effective_card_data(card)["keywords"])
        art, stats, ability, _name = placements(card)
        self.assertEqual("Flying", ability.sticker.keyword)
        self.assertIsNone(ability.sticker.stats)
        self.assertIsNone(stats.sticker.keyword)
        self.assertIsNone(art.sticker.stats)
        self.assertEqual((1, 4), stats.sticker.stats)
        game.engine.move_card(card.object_id, "graveyard", reason="public successor")
        self.checkpoint(game)
        game = self.replay(game, load=True)
        current = game.state.cards[card.object_id]
        self.assertNotEqual(old, current.logical_object_id)
        self.assertEqual([row.sticker for row in expected], [row.sticker for row in placements(current)])
        self.assertEqual(list(range(current.zone_timestamp + 1, current.zone_timestamp + 5)),
                         [row.timestamp for row in placements(current)])
        values = game.engine._effective_card_data(current)
        self.assertIn("Flying", values["keywords"])
        self.assertEqual(("Goblin Hot Dog", "1", "4"), tuple(values[k] for k in ("name", "power", "toughness")))
        game.engine.move_card(card.object_id, "library", reason="hidden successor")
        self.assertEqual((), placements(game.state.cards[card.object_id]))
        self.assertTrue({row.sticker for row in expected} <= set(unused_slots(game.state, "A")))

    def test_vehicle_stats_use_zone_and_timestamp_not_slot_order(self):
        from quorune.characteristic_evaluation import _card_characteristic_query_context
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
        from quorune.rules.name_stickers import characteristic_effects

        game = self.game_with_slot(HOT_DOG_SLOT, 74234372)
        card = self.add(game.engine, SOURCE, ref="vehicle-stats")
        sheet = HOT_DOG_SLOT.split(":")[0]
        game.state.players["A"].counters["ticket"] = 7
        for index in (1, 0):
            marker = Marker(sheet, MarkerKind.STATS, index)
            resolve_sticker(game.engine, StickerInstruction("A", card.object_id, card.logical_object_id, marker))
        self.assertEqual([(8, 6), (1, 4)], [row.sticker.stats for row in placements(card)])

        def vehicle(current, types):
            base = CharacteristicState("Vehicle", card_types=types, subtypes={"vehicle"}, power=2, toughness=3)
            outcome = evaluate_continuous_effects(
                base, reversed(characteristic_effects(current)), context=_card_characteristic_query_context(current),
            )
            return (outcome.characteristics["power"], outcome.characteristics["toughness"],
                    len(outcome.applied_effects))

        self.assertEqual((2, 3, 0), vehicle(card, {"artifact"}))
        self.assertEqual((1, 4, 2), vehicle(card, {"artifact", "creature"}))
        game.engine.move_card(card.object_id, "graveyard", reason="vehicle in public zone")
        current = game.state.cards[card.object_id]
        self.assertEqual((1, 4, 2), vehicle(current, {"artifact"}))
        self.assertEqual((1, 4, 2), vehicle(current, {"artifact", "creature"}))

    def test_position_survives_shorter_name_public_move_and_reload(self):
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.continuous_effect_model import Layer

        game = self.game_with_slot(HOT_DOG_SLOT, 74234351)
        card = self.add(game.engine, "Isamaru, Hound of Konda", ref="ordinal")
        sticker = NameSticker.parse(HOT_DOG_SLOT)
        command = StickerInstruction("A", card.object_id, card.logical_object_id, sticker,
                                     position=2, announcer="A")
        self.assertEqual("Isamaru, Hound Hot Dog of Konda", resolve_sticker(game.engine, command))
        original, = placements(card)
        self.assertEqual(2, original.position)
        game.engine.move_card(card.object_id, "exile", reason="Remember sticker position")
        self.checkpoint(game)
        game = self.replay(game, load=True)
        current = game.state.cards[card.object_id]
        self.assertEqual(1, len(placements(current)))
        self.assertEqual((original.sticker, original.position),
                         (placements(current)[0].sticker, placements(current)[0].position))
        self.assertGreater(placements(current)[0].timestamp, original.timestamp)
        base = game.engine._effective_card_data(current, maximum_layer=Layer.COPY)
        self.assertEqual("Isamaru, Hound of Konda", base["name"])
        for before, expected in (("Solo", "Solo Hot Dog"), ("", "Hot Dog"),
                                 (base["name"], "Isamaru, Hound Hot Dog of Konda")):
            evaluated = evaluate_card_characteristics(current, {**base, "name": before})
            self.assertEqual(expected, evaluated["name"])
            self.assertEqual(1, len(placements(current)))
        self.assertEqual((original.sticker, original.position),
                         (placements(current)[0].sticker, placements(current)[0].position))
        self.assertGreater(placements(current)[0].timestamp, original.timestamp)
        with self.assertRaises(GameRuleError):
            resolve_sticker(game.engine, command)

    def test_marker_rejects_forged_saved_fields_and_clock_rollback(self):
        from quorune.rules.name_stickers import PLACEMENTS

        game = self.game_with_slot(HOT_DOG_SLOT, 74234401)
        card = self.add(game.engine, SOURCE, ref="corrupt")
        sheet = HOT_DOG_SLOT.split(":")[0]
        art = Marker(sheet, MarkerKind.ART, 0)
        command = StickerInstruction("A", card.object_id, card.logical_object_id, art)
        original = resolve_sticker(game.engine, command)
        for tampering in ({"tickets": 0}, {"timestamp": True}, {"sticker": sheet + ":art:99"},
                          {"sticker": sheet + ":ability:99"}, {"position": 0}):
            card.annotations[PLACEMENTS] = [{**original.to_dict(), **tampering}]
            with self.assertRaises(ValueError):
                unused_slots(game.state, "A")
        card.annotations[PLACEMENTS] = [original.to_dict()]
        game.state.timestamp_sequence = original.timestamp - 1
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "timestamp sequence"):
            resolve_sticker(game.engine, StickerInstruction(
                "A", card.object_id, card.logical_object_id, NameSticker.parse(HOT_DOG_SLOT),
                position=0, announcer="A"))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_suspended_goblin_choice_rechecks_slot_occupied_on_another_object(self):
        game = self.game_with_slot(MYR_SLOT, 74234461)
        other = self.add(game.engine, "Plains", ref="other-source", zone="exile")
        source = self.cast_source(game)
        self.resolve(game)
        self.choose(game, "A", MYR_SLOT)
        self.assertEqual(("A",), tuple(game.state.pending_decision.actors))
        # Model a stale continuation whose original offer predates another
        # placement. Only the first placement may survive the rejected answer.
        resolve_sticker(game.engine, StickerInstruction(
            "A", other.object_id, other.logical_object_id, NameSticker.parse(MYR_SLOT),
            position=0, announcer="A"))
        before = game.state.players["A"].mana_pool.get("R", 0)
        self.choose(game, "A", "1", succeeds=False)
        self.assertEqual(before, game.state.players["A"].mana_pool.get("R", 0))
        self.assertFalse(stickered(game.state.cards[source.object_id]))
        self.assertEqual([MYR_SLOT], [row.sticker.key for row in placements(game.state.cards[other.object_id])])
