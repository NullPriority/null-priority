from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.rules.p2_selected_sac import (
    GRIMOIRE_BLACK_ZOMBIE_ANNOTATION,
    TARGET_CARDS,
    analyze_card_clauses,
    apply_audacious_reshapers_activation,
    apply_bag_of_devouring_d10_return_activation,
    apply_bag_of_devouring_draw_activation,
    apply_bag_of_devouring_exile_trigger,
    apply_grimoire_reanimate_activation,
    apply_grimoire_study_activation,
    apply_mercurial_damage_activation,
    apply_mercurial_draw_activation,
    apply_titan_hunter_gain_life_activation,
    apply_turntimber_plant_token,
    apply_turntimber_return_land_activation,
    bag_of_devouring_exile_pile_id,
    discarded_card_mana_value,
    should_trigger_turntimber_sower_batch,
)
from scripts.build_test_database import build_fixture_database


_FIXTURE_CARDS = [
    {
        "oracle_id": "525c0e33-f073-4bed-be8a-14e436a0bcf1",
        "name": "Audacious Reshapers",
        "mana_cost": "{2}{R}",
        "cmc": 3.0,
        "type_line": "Creature — Human Artificer",
        "oracle_text": (
            "{T}, Sacrifice an artifact: Reveal cards from the top of your library until you reveal "
            "an artifact card. Put that card onto the battlefield and the rest on the bottom of your "
            "library in a random order. This creature deals damage to you equal to the number of cards "
            "revealed this way."
        ),
        "power": "3",
        "toughness": "3",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2021-04-23",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "922c6e1b-abcf-40e0-847e-9ebb7d0b6fd4",
        "name": "Grimoire of the Dead",
        "mana_cost": "{4}",
        "cmc": 4.0,
        "type_line": "Legendary Artifact — Book",
        "oracle_text": (
            "{1}, {T}, Discard a card: Put a study counter on Grimoire of the Dead.\n"
            "{T}, Remove three study counters from Grimoire of the Dead and sacrifice it: "
            "Put all creature cards from all graveyards onto the battlefield under your control. "
            "They're black Zombies in addition to their other colors and types."
        ),
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2011-09-30",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "4243baf6-9ac2-4f87-988d-3ebf5e177f3b",
        "name": "Mercurial Chemister",
        "mana_cost": "{3}{U}{R}",
        "cmc": 5.0,
        "type_line": "Creature — Human Wizard",
        "oracle_text": (
            "{U}, {T}: Draw two cards.\n"
            "{R}, {T}, Discard a card: This creature deals damage to target creature equal to the "
            "discarded card's mana value."
        ),
        "power": "2",
        "toughness": "3",
        "colors": ["R", "U"],
        "color_identity": ["R", "U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2012-10-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "abd9ed47-e3ef-40f3-9c18-769228e68792",
        "name": "Titan Hunter",
        "mana_cost": "{4}{B}",
        "cmc": 5.0,
        "type_line": "Creature — Human Warrior",
        "oracle_text": (
            "At the beginning of each player's end step, if no creatures died this turn, "
            "this creature deals 4 damage to that player.\n"
            "{1}{B}, Sacrifice a creature: You gain 4 life."
        ),
        "power": "4",
        "toughness": "5",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-04-17",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "23d7d8ba-5237-4ffc-bd5f-b07ff9ec73af",
        "name": "Turntimber Sower",
        "mana_cost": "{2}{G}",
        "cmc": 3.0,
        "type_line": "Creature — Elf Druid",
        "oracle_text": (
            "Whenever one or more land cards are put into your graveyard from anywhere, "
            "create a 0/1 green Plant creature token.\n"
            "{G}, Sacrifice three creatures: Return target land card from your graveyard to your hand."
        ),
        "power": "3",
        "toughness": "3",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2018-08-10",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "4443345d-a292-4394-97dd-0e6f4d9aedf7",
        "name": "Bag of Devouring",
        "mana_cost": "{B}",
        "cmc": 1.0,
        "type_line": "Artifact",
        "oracle_text": (
            "Whenever you sacrifice another nontoken artifact or creature, exile it.\n"
            "{2}, {T}, Sacrifice another artifact or creature: Draw a card.\n"
            "{3}, {T}, Sacrifice this artifact: Roll a d10. Return up to X cards from among "
            "cards exiled with this artifact to their owners' hands, where X is the result."
        ),
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2021-07-23",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000001",
        "name": "Sol Ring",
        "mana_cost": "{1}",
        "cmc": 1.0,
        "type_line": "Artifact",
        "oracle_text": "{T}: Add {C}{C}.",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": ["C"],
        "layout": "normal",
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000002",
        "name": "Ornithopter",
        "mana_cost": "{0}",
        "cmc": 0.0,
        "type_line": "Artifact Creature — Thopter",
        "oracle_text": "Flying",
        "power": "0",
        "toughness": "2",
        "colors": [],
        "color_identity": [],
        "keywords": ["Flying"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1994-03-04",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000003",
        "name": "Grizzly Bears",
        "mana_cost": "{1}{G}",
        "cmc": 2.0,
        "type_line": "Creature — Bear",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000004",
        "name": "Fireball",
        "mana_cost": "{X}{R}",
        "cmc": 1.0,
        "type_line": "Sorcery",
        "oracle_text": "Fireball deals X damage divided evenly among any number of targets.",
        "power": None,
        "toughness": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000005",
        "name": "Hill Giant",
        "mana_cost": "{3}{R}",
        "cmc": 4.0,
        "type_line": "Creature — Giant",
        "oracle_text": "",
        "power": "3",
        "toughness": "3",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000006",
        "name": "Forest",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Forest",
        "oracle_text": "({T}: Add {G}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": ["G"],
        "layout": "normal",
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000007",
        "name": "Isamaru, Hound of Konda",
        "mana_cost": "{W}",
        "cmc": 1.0,
        "type_line": "Legendary Creature — Dog",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2004-10-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "p2ss-0000-0000-0000-000000000008",
        "name": "Plains",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Plains",
        "oracle_text": "({T}: Add {W}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": ["W"],
        "layout": "normal",
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
]


class TestP2SelectedSac(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "p2-sel-sac-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p2_sel_sac.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.deck = DeckDefinition(
            "P2SelSac",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 99),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls._tmpdir.cleanup()

    def _make_game(self, seed: int = 51001):
        session = make_session(self.db, self.deck, self.deck, seed=seed, players=2)
        keep_all(session)
        engine = session.engine
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.active_player = "A"
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        return session

    def _put_card(
        self,
        session,
        name: str,
        *,
        owner: str,
        zone: str,
        ref: str,
        controller: str | None = None,
        is_token: bool = False,
    ) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"p2ss-{ref}"
        card = CardInstance(
            object_id=oid,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=controller or owner,
            zone=zone,
            ref=ref,
            is_token=is_token,
        )
        engine.state.cards[oid] = card
        engine.state.players[owner].zones.setdefault(zone, []).append(oid)
        return card

    def test_clause_matching_all_six_cards(self) -> None:
        expected_counts = {
            "Audacious Reshapers": 1,
            "Grimoire of the Dead": 2,
            "Mercurial Chemister": 2,
            "Titan Hunter": 2,
            "Turntimber Sower": 2,
            "Bag of Devouring": 3,
        }
        self.assertEqual(set(TARGET_CARDS), set(expected_counts))
        for name, expected in expected_counts.items():
            rec = self.db.lookup(name, fuzzy=False)
            matches = analyze_card_clauses(rec.oracle_text, card_name=rec.name)
            self.assertEqual(expected, len(matches), msg=f"Clause mismatch for {name}: {matches}")
        self.assertEqual((), analyze_card_clauses("Flying\nVigilance", card_name="Test Card"))

    def test_audacious_reshapers_reveal_and_damage(self) -> None:
        session = self._make_game(51002)
        engine = session.engine
        reshapers = self._put_card(session, "Audacious Reshapers", owner="A", zone="battlefield", ref="reshapers")
        sac_art = self._put_card(session, "Sol Ring", owner="A", zone="battlefield", ref="sol-sac")
        # Clear library and stack bottom->top: [hit_art, miss_2, miss_1]
        engine.state.players["A"].zones["library"].clear()
        hit = self._put_card(session, "Ornithopter", owner="A", zone="library", ref="hit-art")
        self._put_card(session, "Forest", owner="A", zone="library", ref="miss-2")
        self._put_card(session, "Grizzly Bears", owner="A", zone="library", ref="miss-1")

        life_before = engine.state.players["A"].life
        result = apply_audacious_reshapers_activation(
            engine,
            source_object_id=reshapers.object_id,
            sacrificed_object_id=sac_art.object_id,
            actor="A",
            seed=7,
        )
        self.assertTrue(result["sacrificed"])
        self.assertEqual(3, result["revealed_count"])
        self.assertEqual(hit.ref, result["found_ref"])
        self.assertEqual(3, result["damage_dealt"])
        self.assertEqual("battlefield", hit.zone)
        self.assertEqual("graveyard", sac_art.zone)
        self.assertTrue(reshapers.tapped)
        self.assertEqual(life_before - 3, engine.state.players["A"].life)

    def test_audacious_reshapers_negative_non_artifact_and_tapped(self) -> None:
        session = self._make_game(51003)
        engine = session.engine
        reshapers = self._put_card(session, "Audacious Reshapers", owner="A", zone="battlefield", ref="reshapers-n")
        bear = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="bear-n")
        with self.assertRaises(GameRuleError):
            apply_audacious_reshapers_activation(
                engine,
                source_object_id=reshapers.object_id,
                sacrificed_object_id=bear.object_id,
                actor="A",
            )
        sol = self._put_card(session, "Sol Ring", owner="A", zone="battlefield", ref="sol-n")
        reshapers.tapped = True
        with self.assertRaises(GameRuleError):
            apply_audacious_reshapers_activation(
                engine,
                source_object_id=reshapers.object_id,
                sacrificed_object_id=sol.object_id,
                actor="A",
            )

    def test_grimoire_of_the_dead_study_and_reanimate_multitype(self) -> None:
        session = self._make_game(51004)
        engine = session.engine
        grimoire = self._put_card(session, "Grimoire of the Dead", owner="A", zone="battlefield", ref="grimoire")
        d1 = self._put_card(session, "Forest", owner="A", zone="hand", ref="disc-1")
        d2 = self._put_card(session, "Plains", owner="A", zone="hand", ref="disc-2")
        d3 = self._put_card(session, "Sol Ring", owner="A", zone="hand", ref="disc-3")
        opp_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="graveyard", ref="opp-bear")
        own_thopter = self._put_card(session, "Ornithopter", owner="A", zone="graveyard", ref="own-thopter")

        for i, card in enumerate((d1, d2), start=1):
            grimoire.tapped = False
            res = apply_grimoire_study_activation(
                engine, source_object_id=grimoire.object_id, discarded_object_id=card.object_id, actor="A"
            )
            self.assertEqual(i, res["study_counters"])

        grimoire.tapped = False
        with self.assertRaises(GameRuleError):
            apply_grimoire_reanimate_activation(engine, source_object_id=grimoire.object_id, actor="A")

        apply_grimoire_study_activation(
            engine, source_object_id=grimoire.object_id, discarded_object_id=d3.object_id, actor="A"
        )
        grimoire.tapped = False
        res = apply_grimoire_reanimate_activation(engine, source_object_id=grimoire.object_id, actor="A")
        self.assertTrue(res["sacrificed"])
        self.assertEqual("graveyard", grimoire.zone)
        self.assertEqual({opp_bear.ref, own_thopter.ref}, set(res["reanimated_refs"]))
        for c in (opp_bear, own_thopter):
            self.assertEqual("battlefield", c.zone)
            self.assertEqual("A", c.controller)
            ann = c.annotations[GRIMOIRE_BLACK_ZOMBIE_ANNOTATION]
            self.assertEqual(["B"], ann["add_colors"])
            self.assertEqual(["Zombie"], ann["add_subtypes"])

    def test_mercurial_chemister_draw_and_mana_value_rulings(self) -> None:
        session = self._make_game(51005)
        engine = session.engine
        chem = self._put_card(session, "Mercurial Chemister", owner="A", zone="battlefield", ref="chem")
        target = self._put_card(session, "Hill Giant", owner="B", zone="battlefield", ref="giant")
        land = self._put_card(session, "Forest", owner="A", zone="hand", ref="chem-land")
        x_spell = self._put_card(session, "Fireball", owner="A", zone="hand", ref="chem-x")
        sol = self._put_card(session, "Sol Ring", owner="B", zone="battlefield", ref="non-creat")

        hand_before = len(engine.state.players["A"].zones["hand"])
        apply_mercurial_draw_activation(engine, source_object_id=chem.object_id, actor="A")
        self.assertEqual(hand_before + 2, len(engine.state.players["A"].zones["hand"]))

        self.assertEqual(0, discarded_card_mana_value(engine, land))
        self.assertEqual(1, discarded_card_mana_value(engine, x_spell))

        chem.tapped = False
        r_land = apply_mercurial_damage_activation(
            engine,
            source_object_id=chem.object_id,
            discarded_object_id=land.object_id,
            target_object_id=target.object_id,
            actor="A",
        )
        self.assertEqual(0, r_land["damage_dealt"])

        chem.tapped = False
        r_x = apply_mercurial_damage_activation(
            engine,
            source_object_id=chem.object_id,
            discarded_object_id=x_spell.object_id,
            target_object_id=target.object_id,
            actor="A",
        )
        self.assertEqual(1, r_x["damage_dealt"])

        chem.tapped = False
        with self.assertRaises(GameRuleError):
            apply_mercurial_damage_activation(
                engine,
                source_object_id=chem.object_id,
                discarded_object_id=self._put_card(session, "Sol Ring", owner="A", zone="hand", ref="chem-s").object_id,
                target_object_id=sol.object_id,
                actor="A",
            )

    def test_titan_hunter_self_sacrifice_ruling(self) -> None:
        session = self._make_game(51006)
        engine = session.engine
        hunter = self._put_card(session, "Titan Hunter", owner="A", zone="battlefield", ref="hunter")
        life_before = engine.state.players["A"].life
        res = apply_titan_hunter_gain_life_activation(
            engine,
            source_object_id=hunter.object_id,
            sacrificed_object_id=hunter.object_id,
            actor="A",
        )
        self.assertTrue(res["sacrificed"])
        self.assertEqual(4, res["life_gained"])
        self.assertEqual("graveyard", hunter.zone)
        self.assertEqual(life_before + 4, engine.state.players["A"].life)

    def test_turntimber_sower_batch_token_and_return_land(self) -> None:
        session = self._make_game(51007)
        engine = session.engine
        sower = self._put_card(session, "Turntimber Sower", owner="A", zone="battlefield", ref="sower")
        l1 = self._put_card(session, "Forest", owner="A", zone="graveyard", ref="gy-l1")
        l2 = self._put_card(session, "Plains", owner="A", zone="graveyard", ref="gy-l2")

        self.assertTrue(
            should_trigger_turntimber_sower_batch(
                engine,
                [
                    {"destination": "graveyard", "object_id": l1.object_id, "owner": "A"},
                    {"destination": "graveyard", "object_id": l2.object_id, "owner": "A"},
                ],
                controller="A",
            )
        )
        self.assertFalse(
            should_trigger_turntimber_sower_batch(
                engine,
                [{"destination": "graveyard", "object_id": l1.object_id, "owner": "B"}],
                controller="A",
            )
        )
        created = apply_turntimber_plant_token(engine, source_object_id=sower.object_id, actor="A")
        self.assertEqual(1, len(created))

        c1 = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="sac-c1")
        c2 = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="sac-c2")
        c3 = self._put_card(session, "Ornithopter", owner="A", zone="battlefield", ref="sac-c3")
        with self.assertRaises(GameRuleError):
            apply_turntimber_return_land_activation(
                engine,
                source_object_id=sower.object_id,
                sacrificed_object_ids=[c1.object_id, c2.object_id, c2.object_id],
                target_land_object_id=l1.object_id,
                actor="A",
            )
        res = apply_turntimber_return_land_activation(
            engine,
            source_object_id=sower.object_id,
            sacrificed_object_ids=[c1.object_id, c2.object_id, c3.object_id],
            target_land_object_id=l1.object_id,
            actor="A",
        )
        self.assertEqual(3, res["sacrificed_count"])
        self.assertEqual(l1.ref, res["returned_ref"])
        self.assertEqual("hand", l1.zone)

    def test_bag_of_devouring_exile_draw_and_d10_return(self) -> None:
        session = self._make_game(51008)
        engine = session.engine
        bag = self._put_card(session, "Bag of Devouring", owner="A", zone="battlefield", ref="bag")
        sac_a = self._put_card(session, "Sol Ring", owner="A", zone="battlefield", ref="bag-sol")
        tok = self._put_card(session, "Ornithopter", owner="A", zone="graveyard", ref="bag-tok", is_token=True)
        left_gy = self._put_card(session, "Ornithopter", owner="A", zone="hand", ref="bag-left")
        gy_b = self._put_card(session, "Grizzly Bears", owner="A", zone="graveyard", ref="bag-bear")

        # Cannot sacrifice Bag itself to draw ability.
        with self.assertRaises(GameRuleError):
            apply_bag_of_devouring_draw_activation(
                engine, source_object_id=bag.object_id, sacrificed_object_id=bag.object_id, actor="A"
            )

        hand_before = len(engine.state.players["A"].zones["hand"])
        draw_res = apply_bag_of_devouring_draw_activation(
            engine, source_object_id=bag.object_id, sacrificed_object_id=sac_a.object_id, actor="A"
        )
        self.assertEqual(1, draw_res["drawn"])
        self.assertEqual(hand_before + 1, len(engine.state.players["A"].zones["hand"]))

        # Exile trigger rules: token, self, and card that left graveyard are NOT exiled.
        self.assertFalse(
            apply_bag_of_devouring_exile_trigger(
                engine, source_object_id=bag.object_id, sacrificed_object_id=tok.object_id, actor="A"
            )["exiled"]
        )
        self.assertFalse(
            apply_bag_of_devouring_exile_trigger(
                engine, source_object_id=bag.object_id, sacrificed_object_id=left_gy.object_id, actor="A"
            )["exiled"]
        )
        self.assertFalse(
            apply_bag_of_devouring_exile_trigger(
                engine, source_object_id=bag.object_id, sacrificed_object_id=bag.object_id, actor="A"
            )["exiled"]
        )

        # Positive exile with provenance.
        ex1 = apply_bag_of_devouring_exile_trigger(
            engine, source_object_id=bag.object_id, sacrificed_object_id=sac_a.object_id, actor="A"
        )
        ex2 = apply_bag_of_devouring_exile_trigger(
            engine, source_object_id=bag.object_id, sacrificed_object_id=gy_b.object_id, actor="A"
        )
        self.assertTrue(ex1["exiled"] and ex2["exiled"])
        self.assertEqual(bag_of_devouring_exile_pile_id(bag.logical_object_id), ex1["pile_id"])

        bag.tapped = False
        ret = apply_bag_of_devouring_d10_return_activation(
            engine,
            source_object_id=bag.object_id,
            actor="A",
            roll_result=1,
            selected_object_ids=[sac_a.object_id],
        )
        self.assertTrue(ret["sacrificed"])
        self.assertEqual(1, ret["roll_result"])
        self.assertEqual((sac_a.ref,), ret["returned_refs"])
        self.assertEqual("hand", sac_a.zone)
        self.assertEqual("exile", gy_b.zone)
        self.assertEqual("graveyard", bag.zone)


if __name__ == "__main__":
    unittest.main()
