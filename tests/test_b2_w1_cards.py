from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.abilities import parse_activated_abilities
from quorune.activation_condition_model import (
    ActivationConditionKind,
    activation_restriction_spec,
)
from quorune.carddb import CardDatabase, CardRecord
from quorune.casting_payment_keywords import compile_affinity
from quorune.continuous_conditions import (
    FixedPublicStateConditionError,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
    FixedPublicStateFact,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import GameRuleError
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rad_counter_model import (
    RAD_CAPABILITY,
    RAD_PRODUCER_FIELD,
    defending_player_rad_effect,
    is_defending_player_rad_effect,
)
from quorune.record import authoritative_state_hash
from quorune.rules.activation.conditions import activation_condition_status
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.proposal import build_cast_offer
from quorune.session import CommanderSession
from quorune.turn_priority_owner import inspection_telemetry_scope
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card


_FIXTURE_CARDS = [
    {
        "oracle_id": "b2w1-0000-0000-0000-000000000001",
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
        "oracle_id": "13d4a70f-c48c-4739-8f3e-5f0302c5484c",
        "name": "Amanda Grayson, Logic's Link",
        "mana_cost": "{3}{G}",
        "cmc": 4.0,
        "type_line": "Legendary Creature — Human Advisor",
        "oracle_text": (
            "Affinity for Vulcans (This spell costs {1} less to cast for each Vulcan you control.)\n"
            "Landfall — Whenever a land you control enters, put two +1/+1 counters on target creature you control."
        ),
        "power": "2",
        "toughness": "3",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": ["Affinity", "Landfall"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000000491",
        "name": "Acquired Mutation",
        "mana_cost": "{1}{G}",
        "cmc": 2.0,
        "type_line": "Enchantment — Aura",
        "oracle_text": (
            "Enchant creature\n"
            "Enchanted creature gets +2/+2 and is goaded. (It attacks each combat if able and attacks a player other than you if able.)\n"
            "Whenever enchanted creature attacks, defending player gets two rad counters."
        ),
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": ["Enchant"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2024-03-08",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000000445",
        "name": "Tectonic Edge",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Land",
        "oracle_text": (
            "{T}: Add {C}.\n"
            "{1}, {T}, Sacrifice this land: Destroy target nonbasic land. "
            "Activate only if an opponent controls four or more lands."
        ),
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": ["C"],
        "layout": "normal",
        "released_at": "2010-02-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000009001",
        "name": "Vulcan Cadet",
        "mana_cost": "{1}{W}",
        "cmc": 2.0,
        "type_line": "Creature — Vulcan",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000009002",
        "name": "Human Cadet",
        "mana_cost": "{1}{W}",
        "cmc": 2.0,
        "type_line": "Creature — Human",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000009003",
        "name": "Runeclaw Bear Fixture",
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
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000009004",
        "name": "Wastes Tower Fixture",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Land",
        "oracle_text": "{T}: Add {C}.",
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": ["C"],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w1-0000-0000-0000-000000009005",
        "name": "Plains",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Plains",
        "oracle_text": "{T}: Add {W}.",
        "colors": [],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": ["W"],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
]


def _lookup_or_fixture(db: CardDatabase, name: str) -> CardRecord:
    pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
    if pinned and os.path.exists(pinned):
        pinned_db = CardDatabase(pinned)
        try:
            found = pinned_db.lookup(name)
            if found is not None:
                return found
        finally:
            pinned_db.close()
    return db.lookup(name)


def _put_permanent(
    engine,
    seat: str,
    record: CardRecord,
    *,
    oid: str,
    tapped: bool = False,
    phased_out: bool = False,
) -> CardInstance:
    target = getattr(engine, "state", engine)
    card = _build_card_instance(
        object_id=oid,
        ref=f"card:{oid}",
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        tapped=tapped,
        phased_out=phased_out,
    )
    return place_zone_card(target, card, seat=card.owner, strict=True)


class Batch2Wave1CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls._tmpdir = tempfile.TemporaryDirectory()
        json_path = Path(cls._tmpdir.name) / "b2_w1_cards.json"
        json_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = Path(cls._tmpdir.name) / "b2_w1_cards.sqlite3"
        build_fixture_database([json_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.amanda = cls.db.lookup("Amanda Grayson, Logic's Link")
        cls.mutation = cls.db.lookup("Acquired Mutation")
        cls.tectonic = cls.db.lookup("Tectonic Edge")
        cls.vulcan = cls.db.lookup("Vulcan Cadet")
        cls.human = cls.db.lookup("Human Cadet")
        cls.bear = cls.db.lookup("Runeclaw Bear Fixture")
        cls.nonbasic = cls.db.lookup("Wastes Tower Fixture")
        cls.plains = cls.db.lookup("Plains")
        cls.deck = DeckDefinition(
            "Batch 2 Wave 1",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def _new_session(self, seed: int = 1) -> CommanderSession:
        session = make_session(self.db, self.deck, self.deck, seed=seed, players=4)
        keep_all(session)
        # Register our 3 cards into the session's trusted semantic registry.
        register_generated_programs(
            self.db,
            session.engine.semantics,
            [self.amanda, self.mutation, self.tectonic],
            trust_level="trusted",
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        return session

    def _assert_matches_pinned_if_available(self, name: str, local_record: CardRecord) -> None:
        pinned_record = _lookup_or_fixture(self.db, name)
        ir = compile_oracle_card(
            pinned_record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", msg=f"{name} pinned residuals={ir.material_residuals}")
        self.assertEqual(ir.material_residuals, ())
        self.assertEqual(pinned_record.oracle_text, local_record.oracle_text)

    def test_amanda_grayson_affinity_for_vulcans_compiles_and_reduces_cost(self):
        self._assert_matches_pinned_if_available("Amanda Grayson, Logic's Link", self.amanda)
        ir = compile_oracle_card(
            self.amanda,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        affinity_nodes = [n for n in ir.faces[0].nodes if n.node_id.endswith(":affinity")]
        self.assertEqual(len(affinity_nodes), 1)
        self.assertIn("casting.payment.affinity", affinity_nodes[0].capability_closure)
        affinity_spec = compile_affinity("Affinity for Vulcans")
        self.assertIsNotNone(affinity_spec)
        self.assertEqual(affinity_spec.to_dict()["queries_any"][0]["subtypes_all"], ["vulcan"])

        session = self._new_session(seed=101)
        engine = session.engine
        seat = engine.state.active_player
        other = next(s for s in engine.state.turn_order if s != seat)
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = seat

        # 2 active controlled Vulcans, 1 phased-out Vulcan, 1 non-Vulcan, 1 opponent Vulcan.
        _put_permanent(engine, seat, self.vulcan, oid="vulcan-1")
        _put_permanent(engine, seat, self.vulcan, oid="vulcan-2")
        _put_permanent(engine, seat, self.vulcan, oid="vulcan-phased", phased_out=True)
        _put_permanent(engine, seat, self.human, oid="human-1")
        _put_permanent(engine, other, self.vulcan, oid="opp-vulcan-1")

        amanda_card = CardInstance(
            object_id="amanda-hand",
            ref="card:amanda-hand",
            oracle_id=self.amanda.oracle_id,
            printed_name=self.amanda.name,
            owner=seat,
            controller=seat,
            zone="hand",
            known_to=[seat],
        )
        engine.state.cards[amanda_card.object_id] = amanda_card
        engine.state.players[seat].zones["hand"].append(amanda_card.object_id)

        engine.state.players[seat].mana_pool = {
            "W": 0,
            "C": 1,
            "U": 0,
            "B": 0,
            "R": 0,
            "G": 1,
        }
        with inspection_telemetry_scope(engine.state):
            offer = build_cast_offer(engine, seat, amanda_card)
        self.assertTrue(offer.cost_options, msg=f"offer={offer!r}")
        option = offer.cost_options[0]
        reqs = option.to_dict()["requirements"]
        self.assertEqual(reqs.get("G", 0), 1)
        self.assertEqual(reqs.get("GENERIC", 0), 1)

        # Zero colorless + 1 green mana should NOT be enough (needs {1}{G}).
        engine.state.players[seat].mana_pool["C"] = 0
        with inspection_telemetry_scope(engine.state):
            underfunded = build_cast_offer(engine, seat, amanda_card)
        self.assertEqual(underfunded.status, "unpayable")
        self.assertEqual(underfunded.cost_options, ())

        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(
            authoritative_state_hash(restored),
            authoritative_state_hash(engine.state),
        )

    def test_acquired_mutation_defending_player_rad_compiles_and_fails_closed(self):
        self._assert_matches_pinned_if_available("Acquired Mutation", self.mutation)
        ir = compile_oracle_card(
            self.mutation,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        attack_node = next(n for n in ir.faces[0].nodes if n.node_id == "front:n3")
        self.assertEqual(attack_node.event, "creature.attacks")
        self.assertEqual(attack_node.effects, (defending_player_rad_effect(2),))
        self.assertIn(RAD_CAPABILITY, attack_node.capability_closure)
        self.assertIn("counter.producer.fixed_player_effect", attack_node.capability_closure)
        self.assertIn("resolution.event_player.fixed_result", attack_node.capability_closure)

        with self.assertRaises(ValueError):
            defending_player_rad_effect(0)
        with self.assertRaises(ValueError):
            defending_player_rad_effect(True)  # type: ignore[arg-type]
        self.assertFalse(is_defending_player_rad_effect(
            {k: v for k, v in defending_player_rad_effect(2).items() if k != RAD_PRODUCER_FIELD}
        ))
        self.assertFalse(is_defending_player_rad_effect(
            {**defending_player_rad_effect(2), RAD_PRODUCER_FIELD: 99}
        ))

        bad_record = replace(
            self.mutation,
            oracle_text=self.mutation.oracle_text.replace("two rad counters.", "two rad counter."),
        )
        bad_ir = compile_oracle_card(
            bad_record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual(bad_ir.status, "exact")
        self.assertTrue(bad_ir.material_residuals)

    def test_acquired_mutation_triggers_only_on_enchanted_creature_attack_and_replays(self):
        session = self._new_session(seed=202)
        engine = session.engine
        seat_a = engine.state.active_player
        opponents = [s for s in engine.state.turn_order if s != seat_a]
        seat_b, seat_c, seat_d = opponents

        enchanted = _put_permanent(engine, seat_a, self.bear, oid="bear-enchanted")
        un_enchanted = _put_permanent(engine, seat_a, self.bear, oid="bear-other")
        aura = _put_permanent(engine, seat_a, self.mutation, oid="acquired-mutation")
        aura.attached_to = enchanted.object_id
        enchanted.attachments.append(aura.object_id)

        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.priority_player = seat_a
        engine.permissions.invalidate_current()
        engine._issue_attackers()
        decision = engine.state.pending_decision
        decision.responses[seat_a] = {
            "attackers": {enchanted.ref: seat_c, un_enchanted.ref: seat_b}
        }
        engine.permissions.invalidate_current()
        engine._complete_attackers(decision)

        rad_triggers = [
            item for item in engine.state.stack
            if item.source_object_id == aura.object_id
        ]
        self.assertEqual(len(rad_triggers), 1)

        engine._grant_priority(seat_a)
        engine._issue_priority(seat_a)
        while engine.state.stack:
            pass_current(session)

        self.assertEqual(engine.state.players[seat_c].counters.get("rad", 0), 2)
        self.assertEqual(engine.state.players[seat_a].counters.get("rad", 0), 0)
        self.assertEqual(engine.state.players[seat_b].counters.get("rad", 0), 0)
        self.assertEqual(engine.state.players[seat_d].counters.get("rad", 0), 0)

        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(
            authoritative_state_hash(restored),
            authoritative_state_hash(engine.state),
        )
        self.assertEqual(restored.players[seat_c].counters.get("rad", 0), 2)

    def test_tectonic_edge_compiles_validates_threshold_and_replays(self):
        self._assert_matches_pinned_if_available("Tectonic Edge", self.tectonic)
        ir = compile_oracle_card(
            self.tectonic,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        destroy_node = next(n for n in ir.faces[0].nodes if n.node_id == "front:n2")
        self.assertIn("activation.condition.fixed_public_state", destroy_node.capability_closure)
        self.assertIn("permanent.destroy.effect", destroy_node.capability_closure)

        for bad_kwargs in (
            {"amount": 0, "schema_version": 4},
            {"amount": 11, "schema_version": 4},
            {"amount": 4, "schema_version": 3},
            {"amount": 4, "schema_version": 4, "fact_parameter": "extra"},
        ):
            with self.assertRaises(FixedPublicStateConditionError):
                FixedPublicStateConditionSpec(
                    FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
                    fact=FixedPublicStateFact.OPPONENT_LAND_COUNT_MAXIMUM,
                    **bad_kwargs,
                )

        spec = activation_restriction_spec("if an opponent controls four or more lands.")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.conditions[0].kind, ActivationConditionKind.FIXED_PUBLIC_STATE)

        session = self._new_session(seed=303)
        engine = session.engine
        seat_a = engine.state.active_player
        opponents = [s for s in engine.state.turn_order if s != seat_a]
        seat_b, seat_c, _ = opponents

        edge = _put_permanent(engine, seat_a, self.tectonic, oid="tectonic-edge")
        for i in range(3):
            _put_permanent(engine, seat_a, self.plains, oid=f"a-plains-{i}")
        for i in range(2):
            _put_permanent(engine, seat_b, self.plains, oid=f"b-plains-{i}")
        b_nonbasic = _put_permanent(engine, seat_b, self.nonbasic, oid="b-nonbasic")
        for i in range(2):
            _put_permanent(engine, seat_c, self.plains, oid=f"c-plains-{i}")

        destroy_ability = parse_activated_abilities(
            card_name=self.tectonic.name,
            oracle_text=self.tectonic.oracle_text,
            keywords=self.tectonic.keywords,
        )[1]
        status_before, _ = activation_condition_status(engine, seat_a, destroy_ability, edge)
        self.assertEqual(status_before, "unavailable")

        _put_permanent(engine, seat_b, self.plains, oid="b-plains-3")
        status_after, _ = activation_condition_status(engine, seat_a, destroy_ability, edge)
        self.assertEqual(status_after, "payable")

        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.permissions.invalidate_current()
        engine._grant_priority(seat_a)
        engine.state.players[seat_a].mana_pool = {
            "C": 1,
            "W": 0,
            "U": 0,
            "B": 0,
            "R": 0,
            "G": 0,
        }
        with self.assertRaisesRegex((GameRuleError, ValueError), r"(?i)target|land|nonbasic|basic"):
            engine._activate(
                seat_a,
                {
                    "source": edge.ref,
                    "ability": destroy_ability.ability_id,
                    "targets": [engine.state.cards["b-plains-0"].ref],
                },
            )

        engine._activate(
            seat_a,
            {
                "source": edge.ref,
                "ability": destroy_ability.ability_id,
                "targets": [b_nonbasic.ref],
            },
        )
        engine._issue_priority(seat_a)
        while engine.state.stack:
            pass_current(session)

        self.assertEqual(engine.state.cards[edge.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[b_nonbasic.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards["b-plains-0"].zone, "battlefield")

        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(
            authoritative_state_hash(restored),
            authoritative_state_hash(engine.state),
        )


if __name__ == "__main__":
    unittest.main()
