from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.destruction_templates import destruction_effect_template
from quorune.compiler.source_self_effect_templates import normalized_source_result_body
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.proposal import build_cast_offer
from quorune.turn_priority_owner import inspection_telemetry_scope
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
    {
        "oracle_id": "cfb756dd-6fe1-430a-8f04-8b10cac62a86",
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
        "oracle_id": "14c8f55d-d177-4c25-a931-ebeb9e6062a0",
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
        "oracle_id": "bc71ebf6-2056-41f7-be35-b2e5c34afa99",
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
    {
        "oracle_id": "1b57e9f8-68af-4f83-9062-6d715857dcef",
        "name": "Rakshasa Gravecaller",
        "mana_cost": "{4}{B}",
        "cmc": 5.0,
        "type_line": "Creature — Demon",
        "oracle_text": (
            "Exploit (When this creature enters, you may sacrifice a creature.)\n"
            "When this creature exploits a creature, create two 2/2 black Zombie creature tokens."
        ),
        "power": "3",
        "toughness": "6",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Exploit"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2015-03-27",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "6755a7af-5b55-4245-a777-27e69979479b",
        "name": "Lattice-Blade Mantis",
        "mana_cost": "{3}{G}",
        "cmc": 4.0,
        "type_line": "Creature — Phyrexian Insect",
        "oracle_text": (
            "This creature enters with two oil counters on it.\n"
            "Whenever this creature attacks, you may remove an oil counter from it. "
            "If you do, untap it and it gets +1/+1 until end of turn."
        ),
        "power": "4",
        "toughness": "3",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2023-02-03",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "e9685c61-e33d-4ae0-9dd3-7fd0df5eb46f",
        "name": "Quintessential Katana",
        "mana_cost": "{W}",
        "cmc": 1.0,
        "type_line": "Artifact — Equipment",
        "oracle_text": (
            'Equipped creature gets +1/+1 and has "Whenever this creature deals combat damage, '
            'untap it and you gain 2 life."\n'
            "Whenever a Ninja you control enters, you may attach this Equipment to it.\n"
            "Equip {2} ({2}: Attach to target creature you control. Equip only as a sorcery.)"
        ),
        "power": None,
        "toughness": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": ["Equip"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "cd170b1c-879b-414e-9f0e-5e7fb099e7bb",
        "name": "Mageta the Lion",
        "mana_cost": "{3}{W}{W}",
        "cmc": 5.0,
        "type_line": "Legendary Creature — Human Spellshaper",
        "oracle_text": (
            "{2}{W}{W}, {T}, Discard two cards: Destroy all creatures except for Mageta. "
            "Those creatures can't be regenerated."
        ),
        "power": "3",
        "toughness": "3",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2000-06-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "89e209f3-c474-453f-9659-ccebfc88bc0f",
        "name": "Ride's End",
        "mana_cost": "{4}{W}",
        "cmc": 5.0,
        "type_line": "Instant",
        "oracle_text": (
            "This spell costs {3} less to cast if it targets a tapped permanent.\n"
            "Exile target creature or Vehicle."
        ),
        "power": None,
        "toughness": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
]


class Batch12Wave1CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "b12-w1-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "b12-w1.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "b12-w1",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 99),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def _assert_matches_pinned_if_available(self, name: str) -> None:
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            return
        with CardDatabase(Path(pinned)) as real_db:
            real = real_db.lookup(name, fuzzy=False)
            local = self.db.lookup(name, fuzzy=False)
            self.assertEqual(real.oracle_id, local.oracle_id)
            self.assertEqual(real.mana_cost, local.mana_cost)
            self.assertEqual(real.type_line, local.type_line)
            self.assertEqual(real.oracle_text, local.oracle_text)

    def _make_game(self, seed: int, *card_names: str):
        session = make_session(self.db, self.deck, self.deck, seed=seed, players=4)
        keep_all(session)
        records = [self.db.lookup(name, fuzzy=False) for name in card_names]
        register_generated_programs(
            self.db,
            session.engine.semantics,
            records,
            trust_level="trusted",
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        engine = session.engine
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.active_player = "A"
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        return session

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str, tapped: bool = False) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"b12w1-{ref}"
        card = CardInstance(
            object_id=oid,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone=zone,
            ref=ref,
            tapped=tapped,
        )
        engine.state.cards[oid] = card
        engine.state.players[owner].zones[zone].append(oid)
        if zone == "battlefield":
            engine._reset_zone_change(card, "battlefield")
        return card

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

    def _drain_stack(self, session) -> None:
        engine = session.engine
        for _ in range(40):
            if not engine.state.stack:
                return
            decision = engine.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

    def test_b12w1_all_five_cards_compile_exact_and_match_pinned(self) -> None:
        for name in (
            "Rakshasa Gravecaller",
            "Lattice-Blade Mantis",
            "Quintessential Katana",
            "Mageta the Lion",
            "Ride's End",
        ):
            with self.subTest(card=name):
                self._assert_matches_pinned_if_available(name)
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)

    def test_b12w1_rakshasa_gravecaller_exploit_creates_two_zombies_and_decline_creates_none(self) -> None:
        session = self._make_game(35501, "Rakshasa Gravecaller")
        engine = session.engine
        bear = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="sac-bear")
        demon = self._put_card(session, "Rakshasa Gravecaller", owner="A", zone="hand", ref="rakshasa-1")
        before_bf = set(engine.state.players["A"].zones["battlefield"])

        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 4}
        engine._cast("A", {"card": demon.ref})
        self._drain_stack(session)

        # Exploit choice opens; sacrifice the bear.
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        res = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self._drain_stack(session)

        self.assertEqual("graveyard", engine.state.cards[bear.object_id].zone)
        new_tokens = [
            engine.state.cards[oid]
            for oid in engine.state.players["A"].zones["battlefield"]
            if oid not in before_bf and engine.state.cards[oid].is_token
        ]
        self.assertEqual(2, len(new_tokens))
        for tok in new_tokens:
            self.assertEqual("Zombie Token", tok.printed_name)
        self._assert_state_roundtrip(session)

        # Negative: declining exploit creates 0 tokens.
        demon2 = self._put_card(session, "Rakshasa Gravecaller", owner="A", zone="hand", ref="rakshasa-2")
        before_tokens = len(new_tokens)
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 4}
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._cast("A", {"card": demon2.ref})
        self._drain_stack(session)
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        res = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": []})
        self._drain_stack(session)
        all_tokens = [
            engine.state.cards[oid]
            for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token
        ]
        self.assertEqual(before_tokens, len(all_tokens))
        self._assert_state_roundtrip(session)

    def test_b12w1_mageta_the_lion_destroys_other_creatures_no_regeneration_and_keeps_self(self) -> None:
        # Negative grammar check: wrong source name must NOT match.
        self.assertIsNone(
            destruction_effect_template(
                "Destroy all creatures except for Other Name. Those creatures can't be regenerated.",
                source_name="Mageta the Lion",
            )
        )

        session = self._make_game(33471, "Mageta the Lion")
        engine = session.engine
        mageta = self._put_card(session, "Mageta the Lion", owner="A", zone="battlefield", ref="mageta-1")
        own_bear = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="own-bear")
        opp_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="opp-bear")
        opp_bear.regeneration_shields = 1
        d1 = self._put_card(session, "Plains", owner="A", zone="hand", ref="disc-1")
        d2 = self._put_card(session, "Plains", owner="A", zone="hand", ref="disc-2")

        ability_id = engine._activated_abilities(mageta)[0].ability_id
        engine.state.players["A"].mana_pool = {"W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2}
        engine._activate(
            "A",
            {"source": mageta.ref, "ability": ability_id, "targets": [], "cost_cards": [d1.ref, d2.ref]},
        )
        self._drain_stack(session)

        self.assertEqual("battlefield", engine.state.cards[mageta.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[own_bear.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[opp_bear.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[d1.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[d2.object_id].zone)
        self._assert_state_roundtrip(session)

    def test_b12w1_rides_end_reduces_cost_only_for_tapped_target_and_exiles(self) -> None:
        session = self._make_game(35981, "Ride's End")
        engine = session.engine
        spell = self._put_card(session, "Ride's End", owner="A", zone="hand", ref="rides-end")
        tapped_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="tapped-b", tapped=True)
        untapped_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="untapped-b", tapped=False)

        # Untapped target must NOT receive the {3} reduction (cannot cast for {1}{W}).
        engine.state.players["A"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1}
        with self.assertRaises(Exception):
            engine._cast("A", {"card": spell.ref, "targets": [untapped_bear.ref]})
        self.assertEqual("hand", engine.state.cards[spell.object_id].zone)
        self.assertEqual("battlefield", engine.state.cards[untapped_bear.object_id].zone)

        # Tapped target DOES receive the {3} reduction (cast for {1}{W} and exiles it!).
        engine.state.players["A"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1}
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._cast("A", {"card": spell.ref, "targets": [tapped_bear.ref]})
        self._drain_stack(session)
        self.assertEqual("exile", engine.state.cards[tapped_bear.object_id].zone)
        self.assertEqual("battlefield", engine.state.cards[untapped_bear.object_id].zone)
        self._assert_state_roundtrip(session)

    def test_b12w1_lattice_blade_mantis_optional_oil_removal_untaps_and_pumps(self) -> None:
        # Negative grammar guard: must NOT rewrite new-object/target "it" clauses.
        self.assertIsNone(normalized_source_result_body("Untap it and destroy target creature."))

        session = self._make_game(33061, "Lattice-Blade Mantis")
        engine = session.engine
        mantis = self._put_card(session, "Lattice-Blade Mantis", owner="A", zone="hand", ref="mantis-1")
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 3}
        engine._cast("A", {"card": mantis.ref})
        self._drain_stack(session)
        self.assertEqual("battlefield", engine.state.cards[mantis.object_id].zone)
        self.assertEqual(2, engine.state.cards[mantis.object_id].counters.get("oil"))

        # Attack with Mantis -> tapped, triggers optional remove oil counter -> untaps & +1/+1 until EOT.
        mantis_live = engine.state.cards[mantis.object_id]
        mantis_live.tapped = True
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": mantis_live.ref, "controller": "A", "defending_player": "B"},
            sources=[mantis_live],
        )
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)

        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        res = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": True})
        self._drain_stack(session)

        self.assertEqual(1, mantis_live.counters.get("oil"))
        self.assertFalse(mantis_live.tapped)
        chars = engine._effective_card_data(mantis_live)
        self.assertEqual(("5", "4"), (str(chars["power"]), str(chars["toughness"])))
        self._assert_state_roundtrip(session)

    def test_b12w1_quintessential_katana_grants_combat_damage_untap_and_gain_2_life(self) -> None:
        session = self._make_game(35381, "Quintessential Katana")
        engine = session.engine
        katana = self._put_card(session, "Quintessential Katana", owner="A", zone="battlefield", ref="katana-1")
        bear = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="equip-bear", tapped=True)
        # Attach Katana to Bear.
        katana.attached_to = bear.object_id
        bear.attachments.append(katana.object_id)

        chars = engine._effective_card_data(bear)
        self.assertEqual(("3", "3"), (str(chars["power"]), str(chars["toughness"])))
        life_a = engine.state.players["A"].life

        # Noncombat damage must NOT trigger.
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="katana-noncombat",
                    actor="A",
                    source_ref=bear.ref,
                    target="B",
                    amount=3,
                    combat=False,
                    reason="noncombat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual([], engine.state.stack)
        self.assertTrue(bear.tapped)
        self.assertEqual(life_a, engine.state.players["A"].life)

        # Combat damage MUST untap Bear and gain A 2 life.
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="katana-combat",
                    actor="A",
                    source_ref=bear.ref,
                    target="B",
                    amount=3,
                    combat=True,
                    reason="combat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)
        self.assertFalse(bear.tapped)
        self.assertEqual(life_a + 2, engine.state.players["A"].life)
        self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
