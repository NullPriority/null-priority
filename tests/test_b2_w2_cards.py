from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.spell_additional_cost_templates import (
    FixedZoneChangeAdditionalCostTemplate,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import GameRuleError
from quorune.model import CardInstance, GameState
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.activation.availability import activation_availability
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from quorune.zone_object_subtype_grants import (
    LOCKED_CREATURE_SUBTYPE_CAPABILITY,
    targeted_creature_subtype_effect,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card


_FIXTURE_CARDS = [
    {
        "oracle_id": "b2w2-0000-0000-0000-000000000001",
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
        "oracle_id": "3edd6272-20fa-4c3a-bf34-2f253cc8ac9e",
        "name": "Glass-Cast Heart",
        "mana_cost": "{2}{B}",
        "cmc": 3.0,
        "type_line": "Artifact",
        "oracle_text": (
            'Whenever one or more Vampires you control attack, create a Blood token. '
            '(It\'s an artifact with "{1}, {T}, Discard a card, Sacrifice this token: Draw a card.")\n'
            "{B}, {T}, Pay 1 life: Create a 1/1 white and black Vampire creature token with lifelink.\n"
            "{B}{B}, {T}, Sacrifice this artifact and thirteen Blood tokens: Each opponent loses 13 life and you gain 13 life."
        ),
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2021-11-19",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "38c83332-2d21-450c-ae97-34109b565f59",
        "name": "Tyrite Sanctum",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Land",
        "oracle_text": (
            "{T}: Add {C}.\n"
            "{2}, {T}: Target legendary creature becomes a God in addition to its other types. Put a +1/+1 counter on it.\n"
            "{4}, {T}, Sacrifice this land: Put an indestructible counter on target God."
        ),
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": ["C"],
        "layout": "normal",
        "released_at": "2021-02-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w2-0000-0000-0000-000000009001",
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
        "oracle_id": "b2w2-0000-0000-0000-000000009002",
        "name": "Nontoken Blood Fixture",
        "mana_cost": "{1}",
        "cmc": 1.0,
        "type_line": "Artifact — Blood",
        "oracle_text": "",
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w2-0000-0000-0000-000000009003",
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
    is_token: bool = False,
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
        is_token=is_token,
    )
    return place_zone_card(target, card, seat=card.owner, strict=True)


def _create_blood_token(engine, seat: str) -> str:
    return engine.create_token(
        seat,
        name="Blood",
        characteristics={
            "type_line": "Token Artifact — Blood",
            "colors": [],
        },
        reason="Glass-Cast Heart test fixture",
    )[0]


class Batch2Wave2CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls._tmpdir = tempfile.TemporaryDirectory()
        json_path = Path(cls._tmpdir.name) / "b2_w2_cards.json"
        json_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = Path(cls._tmpdir.name) / "b2_w2_cards.sqlite3"
        build_fixture_database([json_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.heart = cls.db.lookup("Glass-Cast Heart")
        cls.sanctum = cls.db.lookup("Tyrite Sanctum")
        cls.isamaru = cls.db.lookup("Isamaru, Hound of Konda")
        cls.bear = cls.db.lookup("Runeclaw Bear Fixture")
        cls.nontoken_blood = cls.db.lookup("Nontoken Blood Fixture")
        cls.deck = DeckDefinition(
            "Batch 2 Wave 2",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def _new_session(self, seed: int = 1) -> CommanderSession:
        session = make_session(self.db, self.deck, self.deck, seed=seed, players=4)
        keep_all(session)
        register_generated_programs(
            self.db,
            session.engine.semantics,
            [self.heart, self.sanctum],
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

    def test_glass_cast_heart_compiles_validates_and_replays(self):
        self._assert_matches_pinned_if_available("Glass-Cast Heart", self.heart)
        ir = compile_oracle_card(
            self.heart,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        drain_node = next(n for n in ir.faces[0].nodes if n.node_id == "front:n3")
        self.assertTrue(drain_node.cost["sacrifice_source"])
        self.assertEqual(len(drain_node.cost["choices"]), 1)
        choice = drain_node.cost["choices"][0]
        self.assertEqual(choice["k"], "sacrifice_one")
        self.assertEqual(choice["n"], 13)
        self.assertEqual(choice["other"], 1)
        self.assertEqual(choice["q"]["subtypes_all"], ["blood"])
        self.assertIs(choice["q"]["token"], True)
        self.assertIn("activation.selected_zone_change.fixed", drain_node.capability_closure)
        self.assertIn("activation.source_zone_change.fixed", drain_node.capability_closure)
        self.assertIn("life.change.effect", drain_node.capability_closure)

        # Fail-closed cardinality bounds.
        blood_q = ObjectQuerySpec(
            zones=("battlefield",),
            controller="$actor",
            known_to_actor=True,
            subtypes_all=("blood",),
            token=True,
        )
        for bad_count in (0, 100):
            with self.assertRaises(ValueError):
                FixedZoneChangeAdditionalCostTemplate("sacrifice_one", blood_q, bad_count, 1)

        session = self._new_session(seed=401)
        engine = session.engine
        seat_a = engine.state.active_player
        opponents = [s for s in engine.state.turn_order if s != seat_a]
        heart = _put_permanent(engine, seat_a, self.heart, oid="glass-cast-heart")
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.permissions.invalidate_current()
        engine._grant_priority(seat_a)
        engine.state.players[seat_a].mana_pool = {
            "B": 2, "C": 0, "U": 0, "W": 0, "R": 0, "G": 0,
        }

        drain_ability = next(
            a for a in engine._activated_abilities(heart)
            if a.sacrifice_source
        )
        # 12 Blood tokens + 1 nontoken Blood artifact must NOT suffice.
        token_refs = [_create_blood_token(engine, seat_a) for _ in range(12)]
        _put_permanent(engine, seat_a, self.nontoken_blood, oid="nontoken-blood")
        status_12, _ = activation_availability(engine, seat_a, heart, drain_ability)
        self.assertEqual(status_12, "unpayable")

        # Add the 13th Blood token -> payable!
        token_refs.append(_create_blood_token(engine, seat_a))
        status_13, _ = activation_availability(engine, seat_a, heart, drain_ability)
        self.assertEqual(status_13, "payable")

        life_before = {s: engine.state.players[s].life for s in engine.state.turn_order}
        engine._activate(
            seat_a,
            {
                "source": heart.ref,
                "ability": drain_ability.ability_id,
                "cost_cards": token_refs,
            },
        )
        engine._issue_priority(seat_a)
        while engine.state.stack:
            pass_current(session)

        self.assertEqual(engine.state.cards[heart.object_id].zone, "graveyard")
        self.assertEqual(engine.state.players[seat_a].life, life_before[seat_a] + 13)
        for opp in opponents:
            self.assertEqual(engine.state.players[opp].life, life_before[opp] - 13)
        self.assertEqual(engine.state.cards["nontoken-blood"].zone, "battlefield")

        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(
            authoritative_state_hash(restored),
            authoritative_state_hash(engine.state),
        )

    def test_tyrite_sanctum_compiles_grants_god_subtype_and_interacts_with_indestructible(self):
        self._assert_matches_pinned_if_available("Tyrite Sanctum", self.sanctum)
        ir = compile_oracle_card(
            self.sanctum,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        god_node = next(n for n in ir.faces[0].nodes if n.node_id == "front:n2")
        self.assertEqual(god_node.effects[0], targeted_creature_subtype_effect("god"))
        self.assertEqual(
            god_node.effects[1],
            {"op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source"},
        )
        self.assertIn(LOCKED_CREATURE_SUBTYPE_CAPABILITY, god_node.capability_closure)
        self.assertIn("counter.producer.fixed_effect", god_node.capability_closure)
        self.assertIn("resolution.effect_sequence.fixed_target", god_node.capability_closure)

        # Invalid subtype must NOT compile exact.
        bad_record = replace(
            self.sanctum,
            oracle_text=self.sanctum.oracle_text.replace("becomes a God", "becomes a NotASubtype"),
        )
        bad_ir = compile_oracle_card(
            bad_record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual(bad_ir.status, "exact")
        self.assertTrue(bad_ir.material_residuals)

        session = self._new_session(seed=402)
        engine = session.engine
        seat_a = engine.state.active_player
        sanctum_1 = _put_permanent(engine, seat_a, self.sanctum, oid="tyrite-sanctum-1")
        sanctum_2 = _put_permanent(engine, seat_a, self.sanctum, oid="tyrite-sanctum-2")
        legend = _put_permanent(engine, seat_a, self.isamaru, oid="isamaru-legend")
        nonlegend = _put_permanent(engine, seat_a, self.bear, oid="bear-nonlegend")

        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.permissions.invalidate_current()
        engine._grant_priority(seat_a)
        engine.state.players[seat_a].mana_pool = {
            "C": 6, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0,
        }

        abilities = engine._activated_abilities(sanctum_1)
        god_ability = next(a for a in abilities if a.line_index == 1)
        indestructible_ability = next(a for a in abilities if a.line_index == 2)

        # Non-legendary creature must be rejected as target for front:n2.
        with self.assertRaisesRegex((GameRuleError, ValueError), r"(?i)target|legendary|creature"):
            engine._activate(
                seat_a,
                {
                    "source": sanctum_1.ref,
                    "ability": god_ability.ability_id,
                    "targets": [nonlegend.ref],
                },
            )

        # Activate front:n2 targeting Isamaru -> gains God subtype + 1 +1/+1 counter.
        engine._activate(
            seat_a,
            {
                "source": sanctum_1.ref,
                "ability": god_ability.ability_id,
                "targets": [legend.ref],
            },
        )
        engine._issue_priority(seat_a)
        while engine.state.stack:
            pass_current(session)

        eff = engine._effective_card_data(legend)
        _, subtypes, _ = engine._type_parts(eff["type_line"])
        self.assertIn("dog", subtypes)
        self.assertIn("god", subtypes)
        self.assertEqual(legend.counters.get("+1/+1", 0), 1)

        # Because Isamaru is now a God, front:n3 on a second Tyrite Sanctum can target it!
        engine.permissions.invalidate_current()
        engine._grant_priority(seat_a)
        engine._activate(
            seat_a,
            {
                "source": sanctum_2.ref,
                "ability": indestructible_ability.ability_id,
                "targets": [legend.ref],
            },
        )
        engine._issue_priority(seat_a)
        while engine.state.stack:
            pass_current(session)

        self.assertEqual(engine.state.cards[sanctum_2.object_id].zone, "graveyard")
        self.assertEqual(legend.counters.get("indestructible", 0), 1)

        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(
            authoritative_state_hash(restored),
            authoritative_state_hash(engine.state),
        )
        self.assertEqual(restored.cards[legend.object_id].counters.get("indestructible", 0), 1)


if __name__ == "__main__":
    unittest.main()
