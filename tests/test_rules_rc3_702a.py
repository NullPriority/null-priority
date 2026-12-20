"""Focused Rule-Close-3 tests for CR 702 Batch A fixes and invariants.

Covers:
  - 702.33a (Kicker): Goblin Barrage 'Kicker—Sacrifice an artifact or Goblin.'
    via SacrificePredicateUnion schema_version=4 (type-or-subtype union).
  - 702.21a (Ward): Saruman of Many Colors 'Ward—Discard an enchantment,
    instant, or sorcery card.' (WardSpec schema_version=8) and Alpharael,
    Stonechosen 'Ward—Discard a card at random.' (WardSpec schema_version=9).
  - Verification checks for 702.16i, 702.29a, 702.33h, 702.37a, 702.40a,
    and 702.44a real-card compilation boundaries.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, make_session, prepare_fixture_main_phase, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.keyword_templates import printed_keyword_parts
from quorune.compiler.nonmana_kicker import compile_nonmana_kicker
from quorune.compiler.ward_cost_templates import fixed_ward_spec, is_qualified_ward_clause
from quorune.deck import DeckDefinition, DeckEntry
from quorune.nonmana_kicker import FixedNonmanaKickerSpec, nonmana_kicker_dependencies
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.sacrifice_union_model import (
    SACRIFICE_UNION_CAPABILITY,
    TYPE_OR_SUBTYPE_UNION_VERSION,
    SacrificePredicateUnion,
    controlled_permanent_predicate,
    type_or_subtype_sacrifice,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.ability_fragments import (
    WARD_NONMANA_FRAGMENT_HANDLER_ID,
    WardNonmanaAbilityFragmentHandler,
)
from quorune.trigger_participation import (
    TriggerParticipationError,
    WARD_QUALIFIED_DISCARD_VERSION,
    WARD_RANDOM_DISCARD_VERSION,
    WardSpec,
)
from scripts.build_test_database import build_fixture_database


CI_DB_PATH = resolve_pinned_card_db()


def _ci_db_available() -> bool:
    return CI_DB_PATH.is_file()


class Rc3ModelAndCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls.ci_db = CardDatabase(CI_DB_PATH) if _ci_db_available() else None

    @classmethod
    def tearDownClass(cls):
        if cls.ci_db is not None:
            cls.ci_db.close()

    def test_rc3_702_33a_type_or_subtype_sacrifice_union_model(self):
        union = type_or_subtype_sacrifice("artifact", "goblin")
        self.assertEqual(TYPE_OR_SUBTYPE_UNION_VERSION, union.schema_version)
        self.assertEqual(union, SacrificePredicateUnion.from_dict(union.to_dict()))
        bound = union.bound_predicates("A")
        self.assertEqual(("artifact",), bound[0].types_all)
        self.assertEqual(("goblin",), bound[1].subtypes_all)
        self.assertEqual(("A", "A"), (bound[0].controller, bound[1].controller))

        for bad_type, bad_sub in (
            ("instant", "goblin"),
            ("artifact", "not_a_real_type"),
            ("artifact", "Goblin"),
        ):
            with self.assertRaises(ValueError):
                type_or_subtype_sacrifice(bad_type, bad_sub)

        with self.assertRaises(ValueError):
            SacrificePredicateUnion(
                (
                    controlled_permanent_predicate(types_all=("artifact",)),
                    controlled_permanent_predicate(types_all=("creature",)),
                ),
                TYPE_OR_SUBTYPE_UNION_VERSION,
            )

    def test_rc3_702_33a_goblin_barrage_compiles_exact(self):
        line = "Kicker—Sacrifice an artifact or Goblin."
        spec = compile_nonmana_kicker(line, oracle_line=line, line_index=0)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(spec, FixedNonmanaKickerSpec.from_dict(spec.to_dict()))
        deps = nonmana_kicker_dependencies(spec)
        self.assertIn(SACRIFICE_UNION_CAPABILITY, deps)
        self.assertIn("casting.kicker.fixed_nonmana", deps)
        self.assertEqual(5, spec.to_dict()["additional_costs"][0]["schema_version"])
        self.assertEqual(
            TYPE_OR_SUBTYPE_UNION_VERSION,
            spec.to_dict()["additional_costs"][0]["predicate_union"]["schema_version"],
        )

        # Negative grammar checks
        for bad_line in (
            "Kicker—Sacrifice a artifact or Goblin.",
            "Kicker—Sacrifice an instant or Goblin.",
            "Kicker—Sacrifice an artifact or NotARealSubtype.",
        ):
            self.assertIsNone(compile_nonmana_kicker(bad_line, oracle_line=bad_line, line_index=0), bad_line)

        if self.ci_db is None:
            self.skipTest("ci.sqlite3 unavailable")
        rec = self.ci_db.lookup("Goblin Barrage")
        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

    def test_rc3_702_21a_ward_qualified_and_random_discard_models(self):
        qual_line = "Ward—Discard an enchantment, instant, or sorcery card."
        self.assertTrue(is_qualified_ward_clause(qual_line))
        self.assertEqual((qual_line.rstrip("."),), printed_keyword_parts(qual_line))
        qual = fixed_ward_spec(qual_line)
        self.assertIsNotNone(qual)
        assert qual is not None
        self.assertEqual(WARD_QUALIFIED_DISCARD_VERSION, qual.schema_version)
        self.assertEqual(("enchantment", "instant", "sorcery"), qual.discard_types_any)
        self.assertEqual(1, qual.discard_cards)
        self.assertFalse(qual.discard_random)
        self.assertEqual("discard", qual.payment_kind)
        self.assertEqual("trigger.keyword.ward.fixed_nonmana", qual.capability_id)
        self.assertEqual(qual, WardSpec.from_dict(qual.to_dict()))

        two_type = fixed_ward_spec("Ward—Discard an artifact or creature card.")
        self.assertIsNotNone(two_type)
        assert two_type is not None
        self.assertEqual(("artifact", "creature"), two_type.discard_types_any)

        rand_line = "Ward—Discard a card at random."
        rand = fixed_ward_spec(rand_line)
        self.assertIsNotNone(rand)
        assert rand is not None
        self.assertEqual(WARD_RANDOM_DISCARD_VERSION, rand.schema_version)
        self.assertTrue(rand.discard_random)
        self.assertEqual(1, rand.discard_cards)
        self.assertEqual("discard_random", rand.payment_kind)
        self.assertEqual("trigger.keyword.ward.fixed_nonmana", rand.capability_id)
        self.assertEqual(rand, WardSpec.from_dict(rand.to_dict()))

        handler = WardNonmanaAbilityFragmentHandler()
        for spec in (qual, rand):
            desc = {
                "handler_id": WARD_NONMANA_FRAGMENT_HANDLER_ID,
                "schema_version": 1,
                "event": "continuous",
                "fragment": {"kind": "ward", "value": spec.to_dict()},
            }
            self.assertEqual(spec, handler.validate(desc))

        # Negative grammar checks
        for bad_line in (
            "Ward—Discard a enchantment, instant, or sorcery card.",
            "Ward—Discard an instant, instant, or sorcery card.",
            "Ward—Discard two cards at random.",
            "Ward—Discard a creature card at random.",
        ):
            self.assertIsNone(fixed_ward_spec(bad_line), bad_line)

        # Negative WardSpec schema checks
        for bad_payload in (
            {"schema_version": 8, "discard_cards": 1, "discard_types_any": ["sorcery", "instant"]},
            {"schema_version": 8, "discard_cards": 1, "discard_types_any": []},
            {"schema_version": 8, "discard_cards": 2, "discard_types_any": ["instant"]},
            {"schema_version": 8, "discard_cards": 1, "discard_types_any": ["instant", "instant"]},
            {"schema_version": 9, "discard_cards": 1, "discard_random": False},
            {"schema_version": 9, "discard_cards": 2, "discard_random": True},
        ):
            with self.assertRaises(TriggerParticipationError):
                WardSpec.from_dict(bad_payload)

        with self.assertRaises(TriggerParticipationError):
            WardSpec(schema_version=2, discard_cards=1, discard_random=True)
        with self.assertRaises(TriggerParticipationError):
            WardSpec(schema_version=2, discard_cards=1, discard_types_any=("instant",))

    def test_rc3_702_21a_saruman_and_alpharael_compile_ward_exact(self):
        if self.ci_db is None:
            self.skipTest("ci.sqlite3 unavailable")
        alph_ir = compile_oracle_card(
            self.ci_db.lookup("Alpharael, Stonechosen"),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", alph_ir.status, alph_ir.material_residuals)
        self.assertEqual((), alph_ir.material_residuals)

        saruman_ir = compile_oracle_card(
            self.ci_db.lookup("Saruman of Many Colors"),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        ward_node = next(n for n in saruman_ir.faces[0].nodes if "ward" in n.mechanics)
        self.assertTrue(ward_node.exact, ward_node)
        self.assertTrue(ward_node.lowerable)
        self.assertEqual(
            {"schema_version": 8, "discard_cards": 1, "discard_types_any": ["enchantment", "instant", "sorcery"]},
            ward_node.handlers[0]["fragment"]["value"],
        )

    def test_rc3_702_33h_sticker_kicker_fails_closed(self):
        self.assertIsNone(compile_nonmana_kicker("Sticker kicker {1}{R}.", oracle_line="Sticker kicker {1}{R}.", line_index=0))

    def test_rc3_other_batch_a_real_cards_compile_exact(self):
        if self.ci_db is None:
            self.skipTest("ci.sqlite3 unavailable")
        exact_names = (
            "Commander's Plate",
            "Eldritch Immunity",
            "Igneous Pouncer",
            "Jhessian Zombies",
            "Pale Recluse",
            "Sanctum Plowbeast",
            "Valley Rannet",
            "Clearwater Goblet",
            "Engineered Explosives",
            "Grapeshot",
            "Brain Freeze",
        )
        for name in exact_names:
            rec = self.ci_db.lookup(name)
            ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, (name, ir.material_residuals))


def _export_ci_fixture(names: tuple[str, ...], dest: Path) -> Path:
    import sqlite3

    conn = sqlite3.connect(CI_DB_PATH)
    conn.row_factory = sqlite3.Row
    cards = []
    for name in names:
        row = conn.execute("SELECT * FROM cards WHERE name = ?", (name,)).fetchone()
        if row is None:
            conn.close()
            raise KeyError(f"Missing card in ci.sqlite3: {name}")
        cards.append(
            {
                "oracle_id": row["oracle_id"],
                "name": row["name"],
                "mana_cost": row["mana_cost"],
                "cmc": row["mana_value"],
                "type_line": row["type_line"],
                "oracle_text": row["oracle_text"],
                "power": row["power"],
                "toughness": row["toughness"],
                "loyalty": row["loyalty"],
                "defense": row["defense"],
                "colors": json.loads(row["colors_json"] or "[]"),
                "color_identity": json.loads(row["color_identity_json"] or "[]"),
                "keywords": json.loads(row["keywords_json"] or "[]"),
                "produced_mana": json.loads(row["produced_mana_json"] or "[]"),
                "layout": row["layout"],
                "released_at": row["released_at"],
                "legalities": json.loads(row["legalities_json"] or "{}"),
            }
        )
    conn.close()
    dest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "fixture_kind": "public_exact-list_card_data",
                "source": "ci.sqlite3 subset for RC3 offline tests",
                "cards": cards,
                "rulings": [],
            }
        ),
        encoding="utf-8",
    )
    return dest


class Rc3WardRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not _ci_db_available():
            raise unittest.SkipTest("ci.sqlite3 unavailable")
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "rc3-ward.sqlite3"
        extra_fixture = _export_ci_fixture(
            ("Saruman of Many Colors", "Alpharael, Stonechosen"),
            Path(cls.temporary.name) / "rc3-ward-cards.json",
        )
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "event-player-modifier-cards.json",
                fixtures / "ward-discard-replay-cards.json",
                extra_fixture,
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        ruler = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "RC3 Ward",
            [DeckEntry(ruler, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [ruler],
        )

    def _ward_scene(self, seed: int, ward_card_name: str, hand_cards: tuple[tuple[str, str], ...]):
        game = self.session(seed)
        # Clear seat B hand for deterministic test setup
        for cid in [c.object_id for c in list(game.state.cards.values()) if c.owner == "B" and c.zone == "hand"]:
            game.engine.move_card(cid, "library", log=False)
        ward = self.add(game.engine, ward_card_name, seat="A", zone="battlefield", ref="WARD-PERM")
        spell = self.add(game.engine, "Word of Seizing", seat="B", zone="hand", ref="TARGET-SPELL")
        added_hand = {}
        for ref, card_name in hand_cards:
            added_hand[ref] = self.add(game.engine, card_name, seat="B", zone="hand", ref=ref)
        foreign = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="FOREIGN-CARD")
        self.assert_closed(game, spell)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="B", mana={"C": 3, "R": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", spell, [ward.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        return game, ward, spell, added_hand, foreign

    def test_rc3_702_21a_qualified_discard_filters_pays_rejects_and_replays(self):
        game, ward, spell, hand, foreign = self._ward_scene(
            70221901,
            "Saruman of Many Colors",
            (("HAND-LAND", "Generic Bound Plains"), ("HAND-INSTANT", "Counterspell")),
        )
        decision = game.state.pending_decision
        schema = decision.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(["HAND-INSTANT"], schema["legal_refs"])
        self.assertNotIn("HAND-LAND", schema["legal_refs"])
        self.assertNotIn(foreign.ref, schema["legal_refs"])
        for seat in "ACD":
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn("HAND-INSTANT", json.dumps(packet))

        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": ["HAND-LAND"]}).ok)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": [foreign.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        paid = game.act("pilot:B", {"action_id": "choose", "cards": ["HAND-INSTANT"]})
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual("graveyard", game.state.cards[hand["HAND-INSTANT"].object_id].zone)
        self.assertEqual("hand", game.state.cards[hand["HAND-LAND"].object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[ward.object_id].controller)
        self.replay(game, load=True)

    def test_rc3_702_21a_qualified_discard_unpayable_counters_spell(self):
        game, ward, spell, _, _ = self._ward_scene(
            70221902,
            "Saruman of Many Colors",
            (("HAND-LAND", "Generic Bound Plains"),),
        )
        decision = game.state.pending_decision
        schema = decision.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]
        self.assertEqual([False], schema["legal_values"])
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "pay": True}).ok)
        declined = game.act("pilot:B", {"action_id": "choose", "pay": False})
        self.assertTrue(declined.ok, declined.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[ward.object_id].controller)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)

    def test_rc3_702_21a_random_discard_private_deterministic_and_declinable(self):
        game1, ward1, spell1, hand1, _ = self._ward_scene(
            70221910,
            "Alpharael, Stonechosen",
            (("H1", "Generic Bound Plains"), ("H2", "Counterspell"), ("H3", "Generic Bound Plains")),
        )
        decision = game1.state.pending_decision
        schema = decision.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]
        self.assertEqual([True, False], schema["legal_values"])
        serialized_decision = json.dumps(decision.payload_by_actor["B"])
        for ref in ("H1", "H2", "H3"):
            self.assertNotIn(ref, serialized_decision)

        # Negative: card selection rejected
        before = authoritative_state_hash(game1.state)
        self.assertFalse(game1.act("pilot:B", {"action_id": "choose", "cards": ["H1"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game1.state))

        paid1 = game1.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(paid1.ok, paid1.summary)
        discarded1 = [r for r, c in hand1.items() if game1.state.cards[c.object_id].zone == "graveyard"]
        self.assertEqual(1, len(discarded1))
        self.assertIsNone(self.resolve(game1))
        self.assertEqual("B", game1.state.cards[ward1.object_id].controller)
        self.replay(game1, load=True)

        # Determinism: same seed discards exact same card
        game2, _, _, hand2, _ = self._ward_scene(
            70221910,
            "Alpharael, Stonechosen",
            (("H1", "Generic Bound Plains"), ("H2", "Counterspell"), ("H3", "Generic Bound Plains")),
        )
        paid2 = game2.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(paid2.ok, paid2.summary)
        discarded2 = [r for r, c in hand2.items() if game2.state.cards[c.object_id].zone == "graveyard"]
        self.assertEqual(discarded1, discarded2)

        # Declining counters spell without discarding
        game3, ward3, spell3, hand3, _ = self._ward_scene(
            70221911,
            "Alpharael, Stonechosen",
            (("H1", "Generic Bound Plains"), ("H2", "Counterspell")),
        )
        declined = game3.act("pilot:B", {"action_id": "choose", "pay": False})
        self.assertTrue(declined.ok, declined.summary)
        self.assertTrue(all(game3.state.cards[c.object_id].zone == "hand" for c in hand3.values()))
        self.assertIsNone(self.resolve(game3))
        self.assertEqual("A", game3.state.cards[ward3.object_id].controller)
        self.assertEqual("graveyard", game3.state.cards[spell3.object_id].zone)


class Rc3KickerRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not _ci_db_available():
            raise unittest.SkipTest("ci.sqlite3 unavailable")
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "rc3-kicker.sqlite3"
        extra_fixture = _export_ci_fixture(
            ("Goblin Barrage", "Sol Ring", "Goblin Piker", "Llanowar Elves"),
            Path(cls.temporary.name) / "rc3-kicker-cards.json",
        )
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "bound-effect-program-cards.json",
                ROOT / "tests" / "fixtures" / "event-player-modifier-cards.json",
                ROOT / "tests" / "fixtures" / "nonmana-kicker-cards.json",
                extra_fixture,
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "RC3 Kicker",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_rc3_702_33a_goblin_barrage_kicker_artifact_goblin_and_negative(self):
        modes = ("artifact", "goblin", "invalid_elf", "unkicked")
        for idx, mode in enumerate(modes):
            game = self.session(70233000 + idx)
            barrage = self.add(game.engine, "Goblin Barrage", seat="A", zone="hand", ref="BARRAGE")
            target_creature = self.add(game.engine, "Goblin Piker", seat="B", zone="battlefield", ref="TGT-CREATURE")
            artifact = self.add(game.engine, "Sol Ring", seat="A", zone="battlefield", ref="ART")
            goblin = self.add(game.engine, "Goblin Piker", seat="A", zone="battlefield", ref="GOB")
            elf = self.add(game.engine, "Llanowar Elves", seat="A", zone="battlefield", ref="ELF")
            self.assert_closed(game, barrage)
            self.prepare(game, actor="A", mana={"C": 3, "R": 1})
            self.checkpoint(game)

            if mode == "unkicked":
                cmd = {
                    "action_id": f"cast:{barrage.ref}",
                    "targets": [target_creature.ref],
                    "pay": "auto",
                }
                res = game.act("pilot:A", cmd)
                self.assertTrue(res.ok, res.summary)
                self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[goblin.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[elf.object_id].zone)
                continue

            sac_card = {"artifact": artifact, "goblin": goblin, "invalid_elf": elf}[mode]
            cmd = {
                "action_id": f"cast:{barrage.ref}",
                "targets": [target_creature.ref, "B"],
                "pay": "auto",
                "cost_option": "kicked",
                "sacrifice_cards": [sac_card.ref],
            }
            if mode == "invalid_elf":
                before = authoritative_state_hash(game.state)
                res = game.act("pilot:A", cmd)
                self.assertFalse(res.ok, res.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual("hand", game.state.cards[barrage.object_id].zone)
            else:
                life_before = game.state.players["B"].life
                res = game.act("pilot:A", cmd)
                self.assertTrue(res.ok, res.summary)
                self.assertEqual("graveyard", game.state.cards[sac_card.object_id].zone)
                self.assertEqual("stack", game.state.cards[barrage.object_id].zone)
                other_card = goblin if mode == "artifact" else artifact
                self.assertEqual("battlefield", game.state.cards[other_card.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[elf.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[target_creature.object_id].zone)
                self.assertEqual(life_before - 4, game.state.players["B"].life)
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
