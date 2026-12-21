"""Tests for Noble Quarry (C15 Swell the Host).

Covers:
- Exact oracle IR compilation under default capability registry
- DeclarationRequirementTemplate schema v2 round-trip for scope='self_or_attached'
- Un-bestowed Noble Quarry attacking: all able blockers must block, unable (tapped) exempted
- Bestowed Noble Quarry enchanting another creature: +1/+1 and all able blockers must block it
- Multiplayer isolation, replay determinism, and hidden-hand privacy
"""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
import test_granted_static_characteristics as native
import test_ring_native_actions as turns
from quorune.carddb import CardDatabase
from quorune.compiler.all_blocker_requirements import (
    CAPABILITY,
    static_all_blocker_requirement_handler,
)
from quorune.declaration_fragments import DeclarationRequirementTemplate
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


DEFAULT_CATALOG = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _catalog_path() -> Path:
    env = os.environ.get("QUORUNE_CARD_CATALOG")
    return Path(env) if env else DEFAULT_CATALOG


class NobleQuarryTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = native.GrantedStaticCharacteristicNativeTests.session
    add = native.GrantedStaticCharacteristicNativeTests.add
    prepare = native.GrantedStaticCharacteristicNativeTests.prepare
    cast = native.GrantedStaticCharacteristicNativeTests.cast
    action = native.GrantedStaticCharacteristicNativeTests.action
    priority = native.GrantedStaticCharacteristicNativeTests.priority
    checkpoint = native.GrantedStaticCharacteristicNativeTests.checkpoint
    resolve = native.GrantedStaticCharacteristicNativeTests.resolve
    replay = native.GrantedStaticCharacteristicNativeTests.replay
    assert_closed = native.GrantedStaticCharacteristicNativeTests.assert_closed
    until = turns.RingNativeActionTests.until

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "noble-quarry.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        catalog = _catalog_path()
        catalog_db = CardDatabase(catalog)
        try:
            noble = catalog_db.lookup("Noble Quarry", fuzzy=False)
        finally:
            catalog_db.close()
        noble_fixture = path.parent / "noble-quarry.json"
        noble_fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cards": [
                        {
                            "oracle_id": noble.oracle_id,
                            "name": noble.name,
                            "mana_cost": noble.mana_cost,
                            "type_line": noble.type_line,
                            "oracle_text": noble.oracle_text,
                            "power": noble.power,
                            "toughness": noble.toughness,
                            "colors": list(noble.colors),
                            "color_identity": list(noble.color_identity),
                            "keywords": list(noble.keywords),
                            "layout": noble.layout,
                            "released_at": noble.released_at,
                            "legalities": dict(noble.legalities),
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "all-blocker-requirement-cards.json",
                noble_fixture,
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Noble Quarry test",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _blockers(self, session, attackers):
        self.until(
            session,
            lambda s: (
                s.state.pending_decision is not None
                and s.state.pending_decision.kind == "combat.attackers"
            ),
        )
        result = session.act(
            "pilot:A",
            {"action_id": "attack", "attackers": {card.ref: "B" for card in attackers}},
        )
        self.assertTrue(result.ok, result.summary)
        self.until(
            session,
            lambda s: (
                s.state.pending_decision is not None
                and s.state.pending_decision.kind == "combat.blockers"
                and "B" in s.state.pending_decision.actors
            ),
        )
        return session.state.pending_decision.payload_by_actor["B"][
            "declaration_constraints"
        ]

    def test_noble_quarry_compiles_exact_and_model_round_trips(self) -> None:
        card = self.db.lookup("Noble Quarry", fuzzy=False)
        ir = compile_oracle_card(
            card,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(3, len(face.nodes))
        self.assertEqual("fixed-mana-bestow-alternate-cost-v1", face.nodes[0].template_id)
        self.assertEqual("static-bound-all-blocker-requirement-v2", face.nodes[1].template_id)
        self.assertEqual(
            "continuous-attached-fixed-characteristics-v1", face.nodes[2].template_id
        )
        self.assertIn(CAPABILITY, face.nodes[1].capability_dependencies)
        self.assertEqual(
            "self_or_attached",
            face.nodes[1].handlers[0]["fragment"]["value"]["scope"],
        )

        # Round-trip codec check
        template = DeclarationRequirementTemplate(
            "intrinsic-all-able-blockers-v1",
            "block",
            "all_able_blockers",
            schema_version=2,
            scope="self_or_attached",
            condition=None,
        )
        self.assertEqual(CAPABILITY, template.capability_id)
        self.assertEqual(template, DeclarationRequirementTemplate.from_dict(template.to_dict()))
        for invalid in ({"scope": "global"}, {"scope": "self"}, {"scope": []}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                DeclarationRequirementTemplate.from_dict({**template.to_dict(), **invalid})

        # Compiler rejects unrelated variants
        self.assertIsNotNone(
            static_all_blocker_requirement_handler(
                "All creatures able to block this creature or equipped creature do so.",
                source_name="Noble Quarry",
            )
        )
        self.assertIsNone(
            static_all_blocker_requirement_handler(
                "All green creatures able to block this creature or enchanted creature do so.",
                source_name="Noble Quarry",
            )
        )

        # Fragment declaration exists and references Noble Quarry
        fragment_path = ROOT / "tests/fixtures/cap-fragments/noble_quarry.json"
        fragment = json.loads(fragment_path.read_text(encoding="utf-8"))
        self.assertEqual("Noble Quarry", fragment["cards"][0]["name"])
        self.assertEqual(card.oracle_id, fragment["cards"][0]["oracle_id"])

        # Fails closed when capability is mutated away
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                replace(
                    card,
                    oracle_text=card.oracle_text.replace(
                        "this creature or enchanted creature",
                        "target creature or enchanted creature",
                    ),
                ),
                capability_registry=self.registry,
                capability_profile="commander_review",
            ).status,
        )

    def test_unbestowed_noble_quarry_requires_all_able_blockers_and_exempts_unable(self) -> None:
        session = self.session(509700101)
        quarry = self.add(session.engine, "Noble Quarry", zone="hand", ref="noble-quarry")
        other = self.add(session.engine, "Goblin Piker", ref="other-attacker")
        first = self.add(session.engine, "Goblin Piker", seat="B", ref="first-blocker")
        second = self.add(session.engine, "Hill Giant", seat="B", ref="second-blocker")
        tapped = self.add(session.engine, "Memnite", seat="B", ref="tapped-blocker")
        tapped.tapped = True
        private = self.add(session.engine, "Twiddle", seat="C", zone="hand", ref="private-c")

        other.acquired_control_turn_count = -1
        self.assert_closed(session, quarry)
        self.prepare(session, mana={"C": 2, "G": 1})
        self.checkpoint(session)
        self.cast(session, "A", quarry, [])
        self.assertIsNone(self.resolve(session))

        current_quarry = session.state.cards[quarry.object_id]
        self.assertIsNone(current_quarry.attached_to)
        self.assertIn(
            "creature",
            session.engine._type_parts(
                session.engine._effective_card_data(current_quarry)["type_line"]
            )[0],
        )
        current_quarry.acquired_control_turn_count = -1
        self.checkpoint(session)

        constraints = self._blockers(session, (current_quarry, other))
        self.assertEqual(2, constraints["maximum_requirements"])

        # Privacy check: seat C's hidden card is not leaked to seat B
        self.assertNotIn(private.ref, json.dumps(session.packet("pilot:B", full=True)))

        # Partial block is rejected and does not mutate authoritative state
        before = authoritative_state_hash(session.state)
        denied = session.act(
            "pilot:B",
            {"action_id": "block", "blocks": {first.ref: current_quarry.ref}},
        )
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

        # Full legal block (both able blockers block Quarry; tapped creature exempted) succeeds
        committed = session.act(
            "pilot:B",
            {
                "action_id": "block",
                "blocks": {
                    first.ref: current_quarry.ref,
                    second.ref: current_quarry.ref,
                },
            },
        )
        self.assertTrue(committed.ok, committed.summary)
        self.replay(session, load=True)

    def test_bestowed_noble_quarry_grants_bonus_and_requires_all_able_blockers(self) -> None:
        session = self.session(509700102)
        quarry = self.add(session.engine, "Noble Quarry", zone="hand", ref="noble-quarry-bestow")
        body = self.add(session.engine, "Hill Giant", ref="enchanted-body")
        other = self.add(session.engine, "Goblin Piker", ref="other-attacker")
        first = self.add(session.engine, "Goblin Piker", seat="B", ref="first-blocker")
        second = self.add(session.engine, "Hill Giant", seat="B", ref="second-blocker")
        tapped = self.add(session.engine, "Memnite", seat="B", ref="tapped-blocker")
        tapped.tapped = True
        private = self.add(session.engine, "Twiddle", seat="D", zone="hand", ref="private-d")

        body.acquired_control_turn_count = other.acquired_control_turn_count = -1
        self.assert_closed(session, quarry)
        self.prepare(session, mana={"C": 5, "G": 1})
        self.checkpoint(session)
        self.priority(session, "A")
        offered = self.action(session, "A", session.state.cards[quarry.object_id])
        cast_res = session.act(
            "pilot:A",
            {
                "action_id": offered["id"],
                "cost_option": "bestow",
                "targets": [body.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertIsNone(self.resolve(session))

        current_quarry = session.state.cards[quarry.object_id]
        current_body = session.state.cards[body.object_id]
        self.assertEqual(current_body.object_id, current_quarry.attached_to)
        self.assertNotIn(
            "creature",
            session.engine._type_parts(
                session.engine._effective_card_data(current_quarry)["type_line"]
            )[0],
        )
        body_data = session.engine._effective_card_data(current_body)
        self.assertEqual(("4", "4"), (str(body_data["power"]), str(body_data["toughness"])))

        constraints = self._blockers(session, (current_body, other))
        self.assertEqual(2, constraints["maximum_requirements"])

        # Privacy check: seat D's hidden card is not leaked to seat B
        self.assertNotIn(private.ref, json.dumps(session.packet("pilot:B", full=True)))

        # Partial block is rejected and does not mutate authoritative state
        before = authoritative_state_hash(session.state)
        denied = session.act(
            "pilot:B",
            {"action_id": "block", "blocks": {first.ref: current_body.ref}},
        )
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

        # Full legal block (both able blockers block enchanted creature; tapped exempted) succeeds
        committed = session.act(
            "pilot:B",
            {
                "action_id": "block",
                "blocks": {
                    first.ref: current_body.ref,
                    second.ref: current_body.ref,
                },
            },
        )
        self.assertTrue(committed.ok, committed.summary)
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
