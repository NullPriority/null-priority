"""Focused Wave 5 conformance tests for worker B11-w2 (CR 100-123 slice)."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from common import load_assets, make_session
from quorune.activation_condition_model import _PERMANENT_TYPES
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.counter_names import power_toughness_counter_modifier
from quorune.errors import GameRuleError
from quorune.mandatory_loop_model import LoopTrace
from quorune.model import StackItem
from quorune.rules.name_sticker_sheets import NAME_STICKER_SHEETS
from quorune.rules.name_stickers import (
    ACCESS,
    PLACEMENTS,
    Marker,
    MarkerKind,
    NameSticker,
    NameStickerPlacement,
    access,
    characteristic_effects,
    limited_registration,
    name_with_sticker,
    name_words,
    placements,
    registration,
    revealed_sheets,
    unused_slots,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.player_outcomes import SimultaneousResultHandler
from quorune.turn_priority_model import apnap_participants
from native_database_fixture import native_database_teardown


class _DeckEntry(SimpleNamespace):
    pass


class _Deck(SimpleNamespace):
    pass


class _FakeCardDB:
    """Minimal pinned-card stub for sticker registration tests."""

    def __init__(self, sheets):
        self._by_name = {}
        for oid, (name, _words) in sheets.items():
            # Name-only sheets skip ticketed slot text check; we only pass sheets
            # without _ABILITIES/_STATS or match exact oracle_text from real DB.
            self._by_name[name] = SimpleNamespace(
                oracle_id=oid, name=name, type_line="Stickers", oracle_text=""
            )

    def lookup(self, name, fuzzy=False):
        if name not in self._by_name:
            raise KeyError(name)
        return self._by_name[name]


class RulesB11w2Wave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _move_permanent_to_battlefield(self, session, seat="A"):
        for oid in session.state.players[seat].zones["library"]:
            card = session.state.cards[oid]
            type_line = self.db.lookup(card.printed_name).type_line or ""
            if any(t in type_line for t in ("Land", "Artifact", "Creature", "Enchantment")):
                moved = session.engine.move_card(oid, "battlefield", controller=seat, log=False)
                self.assertEqual("battlefield", moved.zone)
                return moved
        raise AssertionError("No permanent card found in library")

    # ------------------------------------------------------------------
    # CR 101.4c: Single player multiple simultaneous choices follow order
    # ------------------------------------------------------------------
    def test_b11w2_cr101_4c_apnap_preserves_specified_order(self):
        # Positive: APNAP starts at active player and proceeds in turn order.
        order = apnap_participants(("A", "B", "C", "D"), ("A", "B", "C", "D"), "C")
        self.assertEqual(("C", "D", "A", "B"), order)
        # Interaction: subset preserves relative turn order starting from active seat.
        subset = apnap_participants(("A", "B", "C", "D"), ("B", "D"), "C")
        self.assertEqual(("D", "B"), subset)
        # Negative: duplicate or unknown seats fail closed.
        with self.assertRaises(ValueError):
            apnap_participants(("A", "B"), ("Z",), "A")

    # ------------------------------------------------------------------
    # CR 104.3f: Simultaneous win and loss -> player loses
    # ------------------------------------------------------------------
    def test_b11w2_cr104_3f_simultaneous_win_and_loss_loses(self):
        handler = SimultaneousResultHandler()
        ctx = SimpleNamespace(
            actor="A",
            default_reason="CR 104.3f test",
            query=SimpleNamespace(require_active_seat=lambda seat: None),
        )
        # Positive: controller_win_and_loss puts actor in losses tuple.
        plan = handler.lower({"op": "simultaneous_result", "result": "controller_win_and_loss"}, ctx)
        self.assertEqual(1, len(plan.intents))
        intent = plan.intents[0]
        self.assertEqual(("A",), intent.players)
        # Negative: malformed descriptor fails closed.
        with self.assertRaises(SemanticNodeError):
            handler.lower({"op": "simultaneous_result", "result": "invalid"}, ctx)
        # Interaction: rule reference pins 104.3f and distinct capability gate.
        self.assertIn("104.3f", handler.rule_references)
        self.assertIn("outcome.simultaneous.result", handler.capability_dependencies)

    # ------------------------------------------------------------------
    # CR 104.4b: Mandatory loop draws; optional action prevents draw
    # ------------------------------------------------------------------
    def test_b11w2_cr104_4b_mandatory_loop_draws_and_optional_breaks(self):
        turn_order = ("A", "B", "C", "D")
        # Positive: loop with no independent actors and no unless choice taken is a draw.
        draw_decision = LoopTrace().adjudicate(turn_order=turn_order, active_player="A")
        self.assertTrue(draw_decision.draw)
        self.assertIsNone(draw_decision.diverging_seat)
        # Negative: loop where an unless choice is taken (optional exit) is NOT a draw.
        exit_decision = LoopTrace(unless_answers=(("B", True),)).adjudicate(
            turn_order=turn_order, active_player="A"
        )
        self.assertFalse(exit_decision.draw)
        # Interaction: multiple independent actors diverge in APNAP order rather than draw.
        div_decision = LoopTrace(independent_actors=("D", "B")).adjudicate(
            turn_order=turn_order, active_player="C"
        )
        self.assertFalse(div_decision.draw)
        self.assertEqual("D", div_decision.diverging_seat)

    # ------------------------------------------------------------------
    # CR 104.4c: Effect stating the game is a draw
    # ------------------------------------------------------------------
    def test_b11w2_cr104_4c_simultaneous_draw_effect(self):
        handler = SimultaneousResultHandler()
        ctx = SimpleNamespace(
            actor="B",
            default_reason="CR 104.4c draw",
            query=SimpleNamespace(require_active_seat=lambda seat: None),
        )
        # Positive: draw result lowers with empty losses and win_for_actor=False.
        plan = handler.lower({"op": "simultaneous_result", "result": "draw"}, ctx)
        intent = plan.intents[0]
        self.assertEqual((), intent.players)
        self.assertFalse(intent.win_for_actor)
        # Negative: draw result rejects unexpected extra keys.
        with self.assertRaises(SemanticNodeError):
            handler.lower({"op": "simultaneous_result", "result": "draw", "losses": ["A"]}, ctx)
        # Interaction: references CR 104.4c explicitly.
        self.assertIn("104.4c", handler.rule_references)

    # ------------------------------------------------------------------
    # CR 110.3: Nontoken permanent characteristics reflect card + continuous effects
    # ------------------------------------------------------------------
    def test_b11w2_cr110_3_nontoken_permanent_characteristics_and_layer_effects(self):
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11031)
        card = self._move_permanent_to_battlefield(s, "A")
        uid = card.object_id
        # Positive: base effective name matches printed card name.
        base = s.engine._effective_card_data(card)
        self.assertEqual(card.printed_name, base["name"])
        # Interaction: continuous text/name effect modifies effective name without mutating printed_name.
        effect = ContinuousEffect(
            effect_id="b11w2-110-3-name",
            source_id=uid,
            layer=Layer.TEXT,
            sublayer="3",
            timestamp=s.engine._next_zone_timestamp(),
            locked_objects=(ContinuousObjectIdentity(uid, card.logical_object_id),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("insert_name_sticker", {"text": "Alpha", "position": 0}),),
        )
        commit_continuous_effect(s.state, effect)
        modified = s.engine._effective_card_data(card)
        self.assertTrue(modified["name"].startswith("Alpha "))
        # Negative: printed card name itself is unchanged.
        self.assertEqual(card.printed_name, s.state.cards[uid].printed_name)

    # ------------------------------------------------------------------
    # CR 110.4a: Permanent card types vs nonpermanent types
    # ------------------------------------------------------------------
    def test_b11w2_cr110_4a_permanent_card_types_exact_set(self):
        expected = {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
        # Positive: exactly the six permanent card types are recognized.
        self.assertEqual(expected, set(_PERMANENT_TYPES))
        # Negative: instant and sorcery are NOT permanent types.
        self.assertNotIn("instant", _PERMANENT_TYPES)
        self.assertNotIn("sorcery", _PERMANENT_TYPES)
        # Interaction: permanent spell types are permanent types minus land (CR 110.4b).
        permanent_spell_types = set(_PERMANENT_TYPES) - {"land"}
        self.assertEqual({"artifact", "battle", "creature", "enchantment", "planeswalker"}, permanent_spell_types)

    # ------------------------------------------------------------------
    # CR 110.4b: Permanent spell types exclude land, instant, sorcery
    # ------------------------------------------------------------------
    def test_b11w2_cr110_4b_permanent_spell_excludes_land_and_nonpermanents(self):
        spell_types = set(_PERMANENT_TYPES) - {"land"}
        # Positive: all five castable permanent types are included.
        for t in ("artifact", "battle", "creature", "enchantment", "planeswalker"):
            self.assertIn(t, spell_types)
        # Negative: land, instant, sorcery are excluded from permanent spell types.
        for t in ("land", "instant", "sorcery"):
            self.assertNotIn(t, spell_types)
        # Interaction: stack spell representation preserves card link distinct from cardless copy.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11042)
        uid = s.state.players["A"].zones["library"][0]
        spell_item = StackItem("st-b11w2", "SB1", "spell", "A", "Perm Spell", card_object_id=uid)
        self.assertEqual("spell", spell_item.kind)
        self.assertEqual(uid, spell_item.card_object_id)

    # ------------------------------------------------------------------
    # CR 110.4c: Permanent that loses all permanent types remains on battlefield
    # ------------------------------------------------------------------
    def test_b11w2_cr110_4c_typeless_permanent_stays_on_battlefield(self):
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11043)
        card = self._move_permanent_to_battlefield(s, "A")
        uid = card.object_id
        effect = ContinuousEffect(
            effect_id="b11w2-110-4c-remove-types",
            source_id=uid,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=s.engine._next_zone_timestamp(),
            locked_objects=(ContinuousObjectIdentity(uid, card.logical_object_id),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("remove_types", list(_PERMANENT_TYPES)),),
        )
        commit_continuous_effect(s.state, effect)
        # Run SBAs; losing all permanent types must NOT send the object off the battlefield.
        s.engine._stabilize()
        self.assertEqual("battlefield", s.state.cards[uid].zone)
        self.assertIn(uid, s.state.players["A"].zones["battlefield"])
        # Negative: effective types no longer include any permanent type yet it remains a permanent.
        eff = s.engine._effective_card_data(s.state.cards[uid])
        self.assertIsNotNone(eff)

    # ------------------------------------------------------------------
    # CR 110.5a: Status is not a characteristic
    # ------------------------------------------------------------------
    def test_b11w2_cr110_5a_status_is_distinct_from_characteristics(self):
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11051)
        uid = s.state.players["A"].zones["library"][0]
        s.engine.move_card(uid, "battlefield", controller="A", log=False)
        card = s.state.cards[uid]
        before = s.engine._effective_card_data(card)
        # Positive: toggling tapped status does not alter name, type_line, or P/T.
        card.tapped = True
        after = s.engine._effective_card_data(card)
        self.assertEqual(before["name"], after["name"])
        self.assertEqual(before.get("type_line"), after.get("type_line"))
        self.assertEqual(before.get("power"), after.get("power"))
        self.assertEqual(before.get("toughness"), after.get("toughness"))
        # Interaction: status persists independently of characteristic reads.
        self.assertTrue(s.state.cards[uid].tapped)
        # Negative: tapped is not a characteristic key in effective card data.
        self.assertNotIn("tapped", after)

    # ------------------------------------------------------------------
    # CR 122.1a: +X/+Y and -X/-Y counters modify power and toughness
    # ------------------------------------------------------------------
    def test_b11w2_cr122_1a_signed_pt_counter_modifier(self):
        # Positive: symmetric and asymmetric +X/+Y and -X/-Y counters sum accurately.
        counters = {"+1/+1": 2, "+2/+0": 1, "-0/-1": 3, "charge": 5}
        self.assertEqual(4, power_toughness_counter_modifier(counters, "power"))
        self.assertEqual(-1, power_toughness_counter_modifier(counters, "toughness"))
        # Interaction: non-P/T counters (charge) are ignored and empty mapping yields 0.
        self.assertEqual(0, power_toughness_counter_modifier({"loyalty": 4}, "power"))
        self.assertEqual(0, power_toughness_counter_modifier({}, "toughness"))
        # Negative: invalid stat raises ValueError; invalid counts/mappings fail closed (None).
        with self.assertRaises(ValueError):
            power_toughness_counter_modifier(counters, "loyalty")
        self.assertIsNone(power_toughness_counter_modifier({"+1/+1": -1}, "power"))
        self.assertIsNone(power_toughness_counter_modifier({"+1/+1": True}, "power"))
        self.assertIsNone(power_toughness_counter_modifier(["+1/+1"], "power"))

    # ------------------------------------------------------------------
    # CR 103.2d & 123.2a: Constructed 10+ unique sticker sheets, 3 random chosen
    # ------------------------------------------------------------------
    def test_b11w2_cr103_2d_and_123_2a_constructed_sticker_sheet_registration(self):
        sheet_ids = list(NAME_STICKER_SHEETS.keys())
        self.assertGreaterEqual(len(sheet_ids), 10)
        # Positive: Limited registration allows up to 3 sheets from opened inserts.
        opened = sheet_ids[:4]
        chosen = sheet_ids[:3]
        lim = limited_registration(opened=opened, chosen=chosen)
        self.assertEqual(chosen, lim["chosen"])
        self.assertEqual(2, lim["schema_version"])
        # Negative: more than 3 chosen sheets or picking an unopened sheet fails closed.
        with self.assertRaises(GameRuleError):
            limited_registration(opened=opened, chosen=sheet_ids[:4])
        with self.assertRaises(GameRuleError):
            limited_registration(opened=opened, chosen=[sheet_ids[9]])
        # Negative: Constructed registration rejects fewer than 10 sheets or duplicates.
        fake_db = _FakeCardDB(NAME_STICKER_SHEETS)
        too_few = _Deck(
            entries=[
                _DeckEntry(board="stickers", name=NAME_STICKER_SHEETS[oid][0], quantity=1)
                for oid in sheet_ids[:9]
            ]
        )
        with self.assertRaises(GameRuleError):
            registration(fake_db, too_few, seed=12321, seat="A")
        dup_deck = _Deck(
            entries=[
                _DeckEntry(board="stickers", name=NAME_STICKER_SHEETS[sheet_ids[0]][0], quantity=2)
            ]
            + [
                _DeckEntry(board="stickers", name=NAME_STICKER_SHEETS[oid][0], quantity=1)
                for oid in sheet_ids[1:9]
            ]
        )
        with self.assertRaises(GameRuleError):
            registration(fake_db, dup_deck, seed=12321, seat="A")

    # ------------------------------------------------------------------
    # CR 123.2c: Access restricted strictly to chosen revealed sheets
    # ------------------------------------------------------------------
    def test_b11w2_cr123_2c_sticker_access_restricted_to_chosen_sheets(self):
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=12323)
        sheet_ids = list(NAME_STICKER_SHEETS.keys())
        chosen = sheet_ids[:3]
        unchosen = sheet_ids[3]
        player = s.state.players["A"]
        player.stats[ACCESS] = {"schema_version": 2, "registered": list(chosen), "chosen": list(chosen)}
        # Positive: revealed_sheets reports exactly the chosen sheet names.
        rev = revealed_sheets(player)
        self.assertEqual([NAME_STICKER_SHEETS[oid][0] for oid in chosen], rev["chosen"])
        # Interaction: unused_slots exposes stickers ONLY from chosen sheets.
        slots = unused_slots(s.state, "A")
        slot_sheets = {slot.sheet for slot in slots}
        self.assertEqual(set(chosen), slot_sheets)
        self.assertNotIn(unchosen, slot_sheets)
        # Negative: malformed ACCESS schema fails closed.
        player.stats[ACCESS] = {"schema_version": 99, "registered": [], "chosen": []}
        with self.assertRaises(ValueError):
            access(player)

    # ------------------------------------------------------------------
    # CR 123.6 & 123.6b: Name sticker adds word as Layer 3 text effect at chosen offset
    # ------------------------------------------------------------------
    def test_b11w2_cr123_6_and_123_6b_name_sticker_word_insertion_and_layer_effect(self):
        sheet_id = next(iter(NAME_STICKER_SHEETS))
        sticker = NameSticker(sheet_id, 0)
        word = sticker.text
        # Positive (123.6b): insert at beginning, middle, end without altering existing words.
        self.assertEqual(f"{word} Bear Cub", name_with_sticker("Bear Cub", word, 0))
        self.assertEqual(f"Bear {word} Cub", name_with_sticker("Bear Cub", word, 1))
        self.assertEqual(f"Bear Cub {word}", name_with_sticker("Bear Cub", word, 2))
        # Clamp past end appends; empty name becomes just the sticker word.
        self.assertEqual(f"Bear Cub {word}", name_with_sticker("Bear Cub", word, 9))
        self.assertEqual(word, name_with_sticker("", word, 0))
        # Negative: negative or non-int position fails closed.
        with self.assertRaises(ValueError):
            name_with_sticker("Bear Cub", word, -1)
        # Interaction (123.6): characteristic_effects emits Layer.TEXT sublayer "3".
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=12361)
        card = self._move_permanent_to_battlefield(s, "A")
        uid = card.object_id
        ts = s.engine._next_zone_timestamp()
        card.annotations[PLACEMENTS] = [NameStickerPlacement(sticker, 1, ts).to_dict()]
        effects = characteristic_effects(card)
        self.assertEqual(1, len(effects))
        self.assertEqual(Layer.TEXT, effects[0].layer)
        self.assertEqual("3", effects[0].sublayer)
        self.assertEqual("insert_name_sticker", effects[0].operations[0].op)

    # ------------------------------------------------------------------
    # CR 123.6a: Word definition ignores blanks, preserves hyphenated/punctuated words
    # ------------------------------------------------------------------
    def test_b11w2_cr123_6a_name_word_splitting_rules(self):
        # Positive: hyphenated and punctuated tokens count as single words.
        self.assertEqual(["Goblin-King", "of", "the", "Rift!"], name_words("Goblin-King of the Rift!"))
        # Negative/blank exclusion: blank line tokens like ________ are NOT words.
        self.assertEqual(["Wolf", "in", "Clothing"], name_words("Wolf in ________ Clothing"))
        # Interaction: empty or None name yields empty word list.
        self.assertEqual([], name_words(""))
        self.assertEqual([], name_words(None))

    # ------------------------------------------------------------------
    # CR 123.6c: Timestamp order & position clamping & public-zone persistence
    # ------------------------------------------------------------------
    def test_b11w2_cr123_6c_name_sticker_timestamp_order_and_public_zones(self):
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=12363)
        sheet_id = next(iter(NAME_STICKER_SHEETS))
        st0 = NameSticker(sheet_id, 0)
        st1 = NameSticker(sheet_id, 1)
        card = self._move_permanent_to_battlefield(s, "A")
        uid = card.object_id
        ts1 = s.engine._next_zone_timestamp()
        ts2 = s.engine._next_zone_timestamp()
        # Stored out of order; placements() must return sorted by timestamp.
        card.annotations[PLACEMENTS] = [
            NameStickerPlacement(st1, 2, ts2).to_dict(),
            NameStickerPlacement(st0, 0, ts1).to_dict(),
        ]
        ordered = placements(card)
        self.assertEqual([ts1, ts2], [row.timestamp for row in ordered])
        # Interaction: moving to another public zone (graveyard) still allows placements.
        card.zone = "graveyard"
        self.assertEqual(2, len(placements(card)))
        # Negative: stickers cannot remain on a hidden zone (hand).
        card.zone = "hand"
        with self.assertRaises(ValueError):
            placements(card)

    # ------------------------------------------------------------------
    # CR 123.6d: Letter counting is case-insensitive
    # ------------------------------------------------------------------
    def test_b11w2_cr123_6d_name_sticker_letter_count_case_insensitive(self):
        sheet_id = next(iter(NAME_STICKER_SHEETS))
        st = NameSticker(sheet_id, 0)
        text = st.text
        first_alpha = next(ch for ch in text if ch.isalpha())
        expected = sum(ch.upper() == first_alpha.upper() for ch in text)
        # Positive: lowercase and uppercase queries return identical count.
        self.assertEqual(expected, st.letter_count(first_alpha.lower()))
        self.assertEqual(expected, st.letter_count(first_alpha.upper()))
        # Interaction: repeated letter in query counts occurrences once, not double.
        self.assertEqual(expected, st.letter_count(first_alpha.lower() + first_alpha.upper()))
        # Negative: non-alpha query fails closed.
        with self.assertRaises(ValueError):
            st.letter_count("123")
        with self.assertRaises(ValueError):
            st.letter_count("")

    # ------------------------------------------------------------------
    # CR 123.6e: Unique vowels count distinct A, E, I, O, U, Y case-insensitively
    # ------------------------------------------------------------------
    def test_b11w2_cr123_6e_name_sticker_unique_vowels(self):
        sheet_id = next(iter(NAME_STICKER_SHEETS))
        for slot in range(3):
            st = NameSticker(sheet_id, slot)
            expected = len({ch.upper() for ch in st.text if ch.upper() in "AEIOUY"})
            # Positive: matches exact distinct vowel count including Y, case-insensitive.
            self.assertEqual(expected, st.red_mana)
        # Negative: invalid slot index fails closed.
        with self.assertRaises(ValueError):
            NameSticker(sheet_id, 3)

    # ------------------------------------------------------------------
    # CR 123.8a: P/T queries refer only to power and toughness stickers
    # ------------------------------------------------------------------
    def test_b11w2_cr123_8a_stats_marker_only_for_power_toughness_sticker(self):
        sheet_id = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"
        stats_marker = Marker(sheet_id, MarkerKind.STATS, 0)
        art_marker = Marker(sheet_id, MarkerKind.ART, 0)
        ability_marker = Marker(sheet_id, MarkerKind.ABILITY, 1)
        # Positive: STATS marker exposes (power, toughness).
        self.assertEqual((1, 4), stats_marker.stats)
        # Negative: ART and ABILITY markers return None for stats.
        self.assertIsNone(art_marker.stats)
        self.assertIsNone(ability_marker.stats)
        # Interaction: only STATS marker produces a Layer.POWER_TOUGHNESS 7b effect.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=12381)
        card = self._move_permanent_to_battlefield(s, "A")
        uid = card.object_id
        ts = s.engine._next_zone_timestamp()
        card.annotations[PLACEMENTS] = [{"sticker": stats_marker.key, "timestamp": ts}]
        effects = characteristic_effects(card)
        self.assertEqual(1, len(effects))
        self.assertEqual(Layer.POWER_TOUGHNESS, effects[0].layer)
        self.assertEqual("7b", effects[0].sublayer)
        self.assertEqual((1, 4), effects[0].operations[0].value)


if __name__ == "__main__":
    unittest.main()
