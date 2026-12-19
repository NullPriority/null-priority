"""P1-27 tests for all 10 CR 123 Unfinity sticker sheets and all 20 ability sticker grants."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import _parse_activated_line
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    Layer,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.mana_restrictions import (
    ability_mana_spend_context,
    spell_mana_spend_context,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.name_sticker_sheets import NAME_STICKER_SHEETS
from quorune.rules.name_stickers import (
    ACCESS,
    Marker,
    MarkerKind,
    StickerInstruction,
    StickerMove,
    _ABILITIES,
    _GRANTS,
    characteristic_effects,
    limited_registration,
    placement_view,
    placements,
    printed_grants,
    resolve_sticker,
    revealed_sheets,
)
from quorune.rules.sticker_ability_grants import (
    ALL_TEN_STICKER_SHEET_IDS,
    ANCESTRAL_HOT_DOG_MINOTAUR_ID,
    DEEP_FRIED_PLAGUE_MYR_ID,
    ELDRAZI_GUACAMOLE_TIGHTROPE_ID,
    MISUNDERSTOOD_TRAPEZE_ELF_ID,
    PHYREXIAN_MIDWAY_BAMBOOZLE_ID,
    STICKER_ABILITY_GRANTS_CAPABILITY,
    STICKER_CREATURE_MANA_TWO_CAPABILITY,
    STICKER_GENERIC_MANA_PUMP_CAPABILITY,
    UNGLUED_DINOSAUR_SLOT0_NORMALIZED,
    UNGLUED_DINOSAUR_SLOT0_TEXT,
    UNGLUED_PEA_BRAINED_DINOSAUR_ID,
    WIRING_HOOKS,
    StickerAbilityKind,
    active_zones_for_ability_slot,
    build_sticker_ability_continuous_effect,
    evaluate_generic_mana_pump_effect,
    generic_mana_in_mana_cost,
    normalize_sticker_mana_ability_text,
    sticker_ability_grant_capabilities,
    sticker_ability_grants_matrix,
    sticker_ability_slot_spec,
    sticker_mana_allowed_for_spell,
)
from scripts.build_test_database import build_fixture_database

CARD_DB_PATH = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    ),
)


class StickerAbilityGrantUnitTests(unittest.TestCase):
    def test_p1_27_all_ten_sheets_twenty_ability_slots_matrix(self) -> None:
        matrix = sticker_ability_grants_matrix()
        self.assertEqual(len(ALL_TEN_STICKER_SHEET_IDS), 10)
        self.assertEqual(len(matrix), 20)

        counts: dict[StickerAbilityKind, int] = {}
        for spec in matrix:
            counts[spec.kind] = counts.get(spec.kind, 0) + 1
            self.assertEqual(spec.sheet_name, NAME_STICKER_SHEETS[spec.sheet_oracle_id][0])
            expected_cost, expected_text = _ABILITIES[spec.sheet_oracle_id][spec.slot]
            self.assertEqual(spec.ticket_cost, expected_cost)
            self.assertEqual(spec.printed_text, expected_text)
            self.assertIn(STICKER_ABILITY_GRANTS_CAPABILITY, spec.capabilities)
            self.assertEqual(spec.capabilities, sticker_ability_grant_capabilities(spec.sheet_oracle_id, spec.slot))
            self.assertEqual(spec.active_zones, active_zones_for_ability_slot(spec.sheet_oracle_id, spec.slot))
            self.assertEqual(spec.printed_text in _GRANTS, spec.kind is StickerAbilityKind.SIMPLE_KEYWORD)

        self.assertEqual(counts[StickerAbilityKind.SIMPLE_KEYWORD], 5)
        self.assertEqual(counts[StickerAbilityKind.TRIGGERED_KEYWORD], 2)
        self.assertEqual(counts[StickerAbilityKind.COMPILED_ABILITY], 11)
        self.assertEqual(counts[StickerAbilityKind.GENERIC_MANA_CAST_PUMP], 1)
        self.assertEqual(counts[StickerAbilityKind.RESTRICTED_CREATURE_MANA], 1)
        self.assertEqual(set(WIRING_HOOKS), {
            "name_stickers_characteristic_effects",
            "sticker_nodes_coverage",
            "abilities_mana_two_normalization",
        })

    def test_p1_27_generic_mana_in_cost_positive_and_fail_closed(self) -> None:
        self.assertEqual(0, generic_mana_in_mana_cost(""))
        self.assertEqual(0, generic_mana_in_mana_cost("{R}"))
        self.assertEqual(0, generic_mana_in_mana_cost("{C}{C}"))
        self.assertEqual(0, generic_mana_in_mana_cost("{S}{G}"))
        self.assertEqual(0, generic_mana_in_mana_cost("{W/U}{B/P}{B/G/P}"))
        # Monocolored hybrid {2/R} is NOT generic mana (CR 107.4e)
        self.assertEqual(1, generic_mana_in_mana_cost("{2/R}{1}{G}"))
        self.assertEqual(2, generic_mana_in_mana_cost("{2}{G}"))
        self.assertEqual(5, generic_mana_in_mana_cost("{5}"))
        self.assertEqual(3, generic_mana_in_mana_cost("{X}{1}{U}", chosen_x=2))
        self.assertEqual(1, generic_mana_in_mana_cost("{X}{1}{U}", chosen_x=0))
        self.assertEqual(6, generic_mana_in_mana_cost("{X}{X}", chosen_x=3))

        for bad_cost in ("2G", "{2", "{FOO}", "{-1}"):
            with self.subTest(bad_cost=bad_cost):
                with self.assertRaises(ValueError):
                    generic_mana_in_mana_cost(bad_cost)
        for bad_x in (-1, True, 1.5, "2"):
            with self.subTest(bad_x=bad_x):
                with self.assertRaises(ValueError):
                    generic_mana_in_mana_cost("{X}", chosen_x=bad_x)

    def test_p1_27_misunderstood_elf_pump_controller_and_zone_gates(self) -> None:
        self.assertEqual(
            (4, 4),
            evaluate_generic_mana_pump_effect(
                "{X}{2}{U}",
                chosen_x=2,
                spell_controller="A",
                host_controller="A",
                host_zone="battlefield",
            ),
        )
        # Opponent spell does not trigger
        self.assertIsNone(
            evaluate_generic_mana_pump_effect(
                "{3}{G}",
                spell_controller="B",
                host_controller="A",
                host_zone="battlefield",
            )
        )
        # Off-battlefield or phased-out host does not trigger
        self.assertIsNone(
            evaluate_generic_mana_pump_effect(
                "{3}{G}",
                spell_controller="A",
                host_controller="A",
                host_zone="graveyard",
            )
        )
        self.assertIsNone(
            evaluate_generic_mana_pump_effect(
                "{3}{G}",
                spell_controller="A",
                host_controller="A",
                host_zone="battlefield",
                host_phased_out=True,
            )
        )
        spec = sticker_ability_slot_spec(MISUNDERSTOOD_TRAPEZE_ELF_ID, 0)
        assert spec is not None
        self.assertIn(STICKER_GENERIC_MANA_PUMP_CAPABILITY, spec.capabilities)

    def test_p1_27_unglued_dinosaur_mana_normalization_and_restriction(self) -> None:
        self.assertEqual(
            UNGLUED_DINOSAUR_SLOT0_NORMALIZED,
            normalize_sticker_mana_ability_text(UNGLUED_DINOSAUR_SLOT0_TEXT),
        )
        with self.assertRaises(ValueError):
            normalize_sticker_mana_ability_text("{T}: Add {3}. Spend this mana only to cast creature spells.")
        with self.assertRaises(ValueError):
            normalize_sticker_mana_ability_text("{T}: Add {2}.")

        spec = sticker_ability_slot_spec(UNGLUED_PEA_BRAINED_DINOSAUR_ID, 0)
        assert spec is not None
        self.assertIn(STICKER_CREATURE_MANA_TWO_CAPABILITY, spec.capabilities)
        self.assertEqual(spec.mana_production, (("C", 2),))

        # Allowed for creature spells (including multitype creatures)
        self.assertTrue(sticker_mana_allowed_for_spell(spell_mana_spend_context("Creature — Bear")))
        self.assertTrue(sticker_mana_allowed_for_spell(spell_mana_spend_context("Artifact Creature — Construct")))
        self.assertTrue(sticker_mana_allowed_for_spell(spell_mana_spend_context("Legendary Creature — Elf")))
        # Disallowed for noncreature spells and abilities
        self.assertFalse(sticker_mana_allowed_for_spell(spell_mana_spend_context("Instant")))
        self.assertFalse(sticker_mana_allowed_for_spell(spell_mana_spend_context("Sorcery")))
        self.assertFalse(sticker_mana_allowed_for_spell(spell_mana_spend_context("Artifact")))
        self.assertFalse(sticker_mana_allowed_for_spell(spell_mana_spend_context("Enchantment")))
        self.assertFalse(sticker_mana_allowed_for_spell(ability_mana_spend_context("Creature — Bear")))
        self.assertFalse(sticker_mana_allowed_for_spell(None))

    def test_p1_27_continuous_effect_zone_guards_and_fail_closed(self) -> None:
        # Eldrazi Guacamole Tightrope slot 1 functions in battlefield AND graveyard (CR 123.7).
        gy_card = SimpleNamespace(
            object_id="obj-1", logical_object_id="log-1", zone="graveyard", is_card_object=True
        )
        eff_gy = build_sticker_ability_continuous_effect(
            gy_card, ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 1, timestamp=7
        )
        assert eff_gy is not None
        self.assertEqual(eff_gy.layer, Layer.ABILITY)
        self.assertEqual(eff_gy.sublayer, "6")
        self.assertEqual(eff_gy.origin, ContinuousEffectOrigin.RESOLUTION)
        self.assertEqual(eff_gy.duration, ContinuousEffectDuration.ZONE_OBJECT)
        self.assertEqual(eff_gy.timestamp, 7)
        self.assertEqual(eff_gy.applies.zones, ("battlefield", "graveyard"))

        # Inactive in exile for graveyard-cast ability, and inactive in graveyard for battlefield-only slots.
        exile_card = SimpleNamespace(
            object_id="obj-1", logical_object_id="log-1", zone="exile", is_card_object=True
        )
        self.assertIsNone(
            build_sticker_ability_continuous_effect(exile_card, ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 1, timestamp=7)
        )
        self.assertIsNone(
            build_sticker_ability_continuous_effect(gy_card, DEEP_FRIED_PLAGUE_MYR_ID, 0, timestamp=7)
        )
        # Non-card copy off battlefield cannot carry ability sticker effect (CR 123.7).
        non_card_gy = SimpleNamespace(
            object_id="obj-2", logical_object_id="log-2", zone="graveyard", is_card_object=False
        )
        self.assertIsNone(
            build_sticker_ability_continuous_effect(non_card_gy, ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 1, timestamp=7)
        )

        # Afflict 2 and Undying emit Layer 6 add_ability + rules text.
        bf_card = SimpleNamespace(
            object_id="obj-3", logical_object_id="log-3", zone="battlefield", is_card_object=True
        )
        afflict = build_sticker_ability_continuous_effect(bf_card, ANCESTRAL_HOT_DOG_MINOTAUR_ID, 0, timestamp=11)
        assert afflict is not None
        self.assertEqual(afflict.operations[0].op, "add_ability")
        self.assertEqual(afflict.operations[0].value, "Afflict 2")
        undying = build_sticker_ability_continuous_effect(bf_card, PHYREXIAN_MIDWAY_BAMBOOZLE_ID, 1, timestamp=12)
        assert undying is not None
        self.assertEqual(undying.operations[0].op, "add_ability")
        self.assertEqual(undying.operations[0].value, "Undying")

        # Hidden zones fail closed (CR 123.3 / 400.2).
        for hidden_zone in ("hand", "library"):
            hidden = SimpleNamespace(
                object_id="obj-h", logical_object_id="log-h", zone=hidden_zone, is_card_object=True
            )
            with self.assertRaises(GameRuleError):
                build_sticker_ability_continuous_effect(hidden, ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 1, timestamp=5)

        # Invalid slot, sheet, timestamp, and insert ordinal fail closed.
        with self.assertRaises(GameRuleError):
            build_sticker_ability_continuous_effect(bf_card, "unknown-sheet", 0, timestamp=5)
        with self.assertRaises(GameRuleError):
            build_sticker_ability_continuous_effect(bf_card, ANCESTRAL_HOT_DOG_MINOTAUR_ID, 2, timestamp=5)
        with self.assertRaises(GameRuleError):
            build_sticker_ability_continuous_effect(bf_card, ANCESTRAL_HOT_DOG_MINOTAUR_ID, 0, timestamp=0)
        with self.assertRaises(ValueError):
            build_sticker_ability_continuous_effect(bf_card, ANCESTRAL_HOT_DOG_MINOTAUR_ID, 0, timestamp=5, insert=4)
        with self.assertRaises(ValueError):
            sticker_ability_grant_capabilities("unknown-sheet", 0)


@unittest.skipUnless(os.path.exists(CARD_DB_PATH), "Pinned card DB unavailable")
class StickerAbilityGrantCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(CARD_DB_PATH)
        cls.registry = load_default_capability_registry()

    def test_p1_27_compiled_slots_and_keyword_slots_match_default_registry(self) -> None:
        bear = self.db.lookup("Grizzly Bears", fuzzy=False)
        for spec in sticker_ability_grants_matrix():
            if spec.kind is StickerAbilityKind.COMPILED_ABILITY:
                with self.subTest(sheet=spec.sheet_name, slot=spec.slot):
                    host = replace(
                        bear,
                        oracle_id=f"p1-27-host:{spec.sheet_oracle_id}:{spec.slot}",
                        name="P1-27 Sticker Host",
                        oracle_text=spec.printed_text,
                        keywords=(),
                    )
                    ir = compile_oracle_card(
                        host,
                        capability_registry=self.registry,
                        capability_profile="commander_review",
                    )
                    self.assertEqual("exact", ir.status, (spec.sheet_name, spec.slot, ir.material_residuals))
                    self.assertEqual((), ir.material_residuals)
            elif spec.kind is StickerAbilityKind.RESTRICTED_CREATURE_MANA:
                with self.subTest(sheet=spec.sheet_name, slot=spec.slot, normalized=True):
                    host = replace(
                        bear,
                        oracle_id=f"p1-27-host:{spec.sheet_oracle_id}:{spec.slot}",
                        name="P1-27 Sticker Host",
                        oracle_text=spec.normalized_text,
                        keywords=(),
                    )
                    ir = compile_oracle_card(
                        host,
                        capability_registry=self.registry,
                        capability_profile="commander_review",
                    )
                    self.assertEqual("exact", ir.status, (spec.sheet_name, spec.slot, ir.material_residuals))
            elif spec.kind is StickerAbilityKind.TRIGGERED_KEYWORD:
                keyword_name = spec.keywords[0].split()[0]
                self.assertIn(keyword_name, ("Afflict", "Undying"))
                reg_cap = spec.capabilities[1]
                entry = next(
                    (c for c in self.registry.capabilities() if c["id"] == reg_cap),
                    None,
                )
                self.assertIsNotNone(entry, f"Missing capability {reg_cap}")
                self.assertEqual(entry["status"], "trusted")

    def test_p1_27_all_ten_sheets_pinned_catalog_match(self) -> None:
        for sheet_id in ALL_TEN_STICKER_SHEET_IDS:
            name = NAME_STICKER_SHEETS[sheet_id][0]
            with self.subTest(sheet=name):
                rec = self.db.lookup(name, fuzzy=False)
                self.assertEqual(rec.oracle_id, sheet_id)
                self.assertEqual(rec.type_line, "Stickers")
                lines = rec.oracle_text.splitlines()
                for slot in (0, 1):
                    spec = sticker_ability_slot_spec(sheet_id, slot)
                    assert spec is not None
                    expected_line = ("{TK}" * spec.ticket_cost) + " — " + spec.printed_text
                    self.assertEqual(lines[slot], expected_line)


class StickerAbilityGrantLiveRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        fixture_root = ROOT / "tests/fixtures"
        path = Path(cls.temporary.name) / "p1-27-stickers.sqlite3"
        build_fixture_database(
            [
                fixture_root / "source-name-sticker-cards.json",
                fixture_root / "committed-damage-dealer-optional-draw-cards.json",
                fixture_root / "targeted-opponent-library-top-exile-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        entries = [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)]
        entries += [DeckEntry(name, 1, "stickers") for name, _words in NAME_STICKER_SHEETS.values()]
        cls.deck = DeckDefinition("P1-27 10 Sticker Sheets", entries, [commander])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_p1_27_live_ticket_payment_move_privacy_and_replay(self) -> None:
        game = self.session(74270001)
        chosen = list(revealed_sheets(game.state.players["A"])["chosen"])
        self.assertEqual(len(chosen), 3)
        chosen_ids = [
            oid for oid, (name, _) in NAME_STICKER_SHEETS.items() if name == chosen[0]
        ]
        sheet_id = chosen_ids[0]
        marker = Marker(sheet_id, MarkerKind.STATS, 0)
        host = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="p1-27-host")
        second = self.add(game.engine, "Plains", seat="A", ref="p1-27-second")
        opp_host = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="p1-27-opp")
        self.prepare(game, actor="A", active="A")

        # Negative: insufficient {TK} fails closed without mutating state hash.
        game.state.players["A"].counters["ticket"] = marker.tickets - 1
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "Insufficient tickets"):
            resolve_sticker(
                game.engine,
                StickerInstruction("A", host.object_id, host.logical_object_id, marker),
            )
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Positive: pay exact {TK} tickets and attach marker.
        game.state.players["A"].counters["ticket"] = marker.tickets
        placed = resolve_sticker(
            game.engine,
            StickerInstruction("A", host.object_id, host.logical_object_id, marker),
        )
        host_live = game.state.cards[host.object_id]
        self.assertNotIn("ticket", game.state.players["A"].counters)
        self.assertEqual(len(placements(host_live)), 1)
        self.assertEqual(placement_view(host_live), [{"sticker": marker.key}])

        # Non-owner skip (CR 123.3b): targeting B's object as owner A skips cleanly.
        before_opp_hash = authoritative_state_hash(game.state)
        skipped = resolve_sticker(
            game.engine,
            StickerInstruction("A", opp_host.object_id, opp_host.logical_object_id, marker),
        )
        self.assertIsNone(skipped)
        self.assertEqual(before_opp_hash, authoritative_state_hash(game.state))

        # Privacy / multiplayer: B sees public sticker placement key without engine timestamp.
        pkt_b = game.packet("pilot:B", full=True)
        serialized_b = json.dumps(pkt_b)
        self.assertIn(marker.key, serialized_b)
        self.assertNotIn(f'"timestamp": {placed.timestamp}', serialized_b)

        # Move sticker to second owned permanent at 0 ticket cost.
        move = StickerMove(host.object_id, host.logical_object_id, placed.timestamp)
        resolve_sticker(
            game.engine,
            StickerInstruction("A", second.object_id, second.logical_object_id, marker, move=move),
        )
        self.assertEqual(placements(game.state.cards[host.object_id]), ())
        self.assertEqual(len(placements(game.state.cards[second.object_id])), 1)
        self.assertNotIn("ticket", game.state.players["A"].counters)

        # Replay determinism check.
        self.checkpoint(game)
        replayed = self.replay(game, load=True)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(replayed.state),
        )
        # Hidden-zone stripping (CR 123.3 / 400.2): returning bearer to hand strips stickers.
        replayed.engine.move_card(second.object_id, "hand", reason="CR 123.3 hidden zone strip")
        self.assertEqual(placements(replayed.state.cards[second.object_id]), ())

    def test_p1_27_live_characteristic_effects_graveyard_cast_and_mana_parse(self) -> None:
        game = self.session(74270002)
        chosen_sheets = [
            ELDRAZI_GUACAMOLE_TIGHTROPE_ID,
            UNGLUED_PEA_BRAINED_DINOSAUR_ID,
            ANCESTRAL_HOT_DOG_MINOTAUR_ID,
        ]
        game.state.players["A"].stats[ACCESS] = limited_registration(
            opened=chosen_sheets, chosen=chosen_sheets
        )
        host = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="p1-27-e2e")
        self.prepare(game, actor="A", active="A")

        gy_cast_marker = Marker(ELDRAZI_GUACAMOLE_TIGHTROPE_ID, MarkerKind.ABILITY, 1)
        mana_marker = Marker(UNGLUED_PEA_BRAINED_DINOSAUR_ID, MarkerKind.ABILITY, 0)
        afflict_marker = Marker(ANCESTRAL_HOT_DOG_MINOTAUR_ID, MarkerKind.ABILITY, 0)
        self.assertEqual((), printed_grants(gy_cast_marker))
        self.assertEqual((), printed_grants(mana_marker))
        self.assertEqual((), printed_grants(afflict_marker))

        game.state.players["A"].counters["ticket"] = (
            gy_cast_marker.tickets + mana_marker.tickets + afflict_marker.tickets
        )
        for marker in (gy_cast_marker, mana_marker, afflict_marker):
            resolve_sticker(
                game.engine,
                StickerInstruction("A", host.object_id, host.logical_object_id, marker),
            )
        self.assertNotIn("ticket", game.state.players["A"].counters)

        # Battlefield: all 3 wired ability sticker effects fire via name_stickers.characteristic_effects.
        bf_card = game.state.cards[host.object_id]
        bf_effects = characteristic_effects(bf_card)
        bf_ids = {eff.effect_id for eff in bf_effects}
        self.assertEqual(
            bf_ids,
            {
                f"sticker-ability:{ELDRAZI_GUACAMOLE_TIGHTROPE_ID}:1:{host.object_id}",
                f"sticker-ability:{UNGLUED_PEA_BRAINED_DINOSAUR_ID}:0:{host.object_id}",
                f"sticker-ability:{ANCESTRAL_HOT_DOG_MINOTAUR_ID}:0:{host.object_id}",
            },
        )

        # Effective card characteristics receive Afflict 2, normalized mana text, and graveyard-cast text.
        bf_data = game.engine._effective_card_data(bf_card)
        self.assertIn("Afflict 2", bf_data["keywords"])
        self.assertIn(UNGLUED_DINOSAUR_SLOT0_NORMALIZED, bf_data["oracle_text"])
        gy_cast_text = _ABILITIES[ELDRAZI_GUACAMOLE_TIGHTROPE_ID][1][1]
        self.assertIn(gy_cast_text, bf_data["oracle_text"])

        # Hook 3: abilities.py normalizes printed Unglued Pea-Brained Dinosaur slot 0 text.
        parsed_printed = _parse_activated_line(
            UNGLUED_DINOSAUR_SLOT0_TEXT, 0, "Isamaru, Hound of Konda", ()
        )
        self.assertEqual(len(parsed_printed), 1)
        mana_ab = parsed_printed[0]
        self.assertTrue(mana_ab.mana_ability)
        self.assertEqual(
            mana_ab.effect_text,
            UNGLUED_DINOSAUR_SLOT0_NORMALIZED.split(": ", 1)[1],
        )
        self.assertEqual(
            mana_ab.mana_spend_restriction,
            "mana-restriction-v1|spell.types_any=creature",
        )
        parsed_normalized = _parse_activated_line(
            UNGLUED_DINOSAUR_SLOT0_NORMALIZED, 0, "Isamaru, Hound of Konda", ()
        )
        self.assertEqual(len(parsed_normalized), 1)
        self.assertTrue(parsed_normalized[0].mana_ability)
        self.assertEqual(
            parsed_normalized[0].mana_spend_restriction,
            mana_ab.mana_spend_restriction,
        )

        # Checkpoint + replay determinism with non-simple ability stickers attached.
        self.checkpoint(game)
        replayed = self.replay(game, load=True)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(replayed.state),
        )

        # CR 123.7 graveyard transition: only graveyard-cast ability stays active.
        replayed.engine.move_card(host.object_id, "graveyard", reason="CR 123.7 graveyard cast check")
        gy_card = replayed.state.cards[host.object_id]
        gy_effects = characteristic_effects(gy_card)
        self.assertEqual(
            [eff.effect_id for eff in gy_effects],
            [f"sticker-ability:{ELDRAZI_GUACAMOLE_TIGHTROPE_ID}:1:{host.object_id}"],
        )
        gy_data = replayed.engine._effective_card_data(gy_card)
        self.assertIn(gy_cast_text, gy_data["oracle_text"])
        self.assertNotIn(UNGLUED_DINOSAUR_SLOT0_NORMALIZED, gy_data["oracle_text"])
        self.assertNotIn("Afflict 2", gy_data["keywords"])

        # Exile: even graveyard-cast ability is inactive in exile.
        replayed.engine.move_card(host.object_id, "exile", reason="CR 123.7 exile inactive check")
        exile_card = replayed.state.cards[host.object_id]
        self.assertEqual(characteristic_effects(exile_card), ())


if __name__ == "__main__":
    unittest.main()
