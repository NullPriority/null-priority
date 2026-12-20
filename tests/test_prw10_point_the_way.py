"""PRW10: Point the Way (speed-bounded tapped basic-land search)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.player_speed_model import SPEED_CAPABILITY, SPEED_KEY
from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
CARDS = [
    {
        "oracle_id": "prw10-point-the-way",
        "name": "Point the Way",
        "mana_cost": "{G}",
        "cmc": 1.0,
        "type_line": "Enchantment",
        "oracle_text": (
            "Start your engines! (If you have no speed, it starts at 1. "
            "It increases once on each of your turns when an opponent loses life. Max speed is 4.)\n"
            "{3}{G}, Sacrifice this enchantment: Search your library for up to X basic land cards, "
            "where X is your speed. Put those cards onto the battlefield tapped, then shuffle."
        ),
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": ["Start your engines!"],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw10-forest",
        "name": "PRW10 Basic Forest",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Forest",
        "oracle_text": "({T}: Add {G}.)",
        "colors": [],
        "color_identity": ["G"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
]


class PointTheWayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        tmp = Path(cls.temporary.name)
        fixture_path = tmp / "prw10-point-the-way.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW10 Point the Way", "cards": CARDS}),
            encoding="utf-8",
        )
        db_path = tmp / "prw10-ptw.sqlite3"
        build_fixture_database(
            [fixture_path, ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW10 Point the Way",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def test_prw10_point_the_way_compiles_exact_and_strict_binds(self):
        record = self.db.lookup("Point the Way", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(2, len(programs))
        for program in programs:
            self.assertIn(SPEED_CAPABILITY, program.capability_dependencies)
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(bound["strict"], bound)
        search_program = next(p for p in programs if p.event == "activate")
        bound_spec = ScalarEffectAmountSpec.from_dict(search_program.effects[0]["bound"])
        self.assertIs(bound_spec.origin, ScalarAmountOrigin.CONTROLLER_SPEED)

        # Fail-closed when variant.speed.player is demoted.
        from quorune.rules.capabilities import CapabilityRegistry
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == SPEED_CAPABILITY:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        blocked = compile_oracle_card(record, capability_registry=demoted, capability_profile=PROFILE)
        self.assertNotEqual("exact", blocked.status)

    def test_prw10_point_the_way_searches_up_to_player_speed_tapped_and_replays(self):
        for idx, (preset_speed, expected_max) in enumerate(((None, 1), (4, 4))):
            with self.subTest(preset_speed=preset_speed):
                game = self.session(1001_000 + idx)
                source = self.add(game.engine, "Point the Way")
                forests = [
                    self.add(game.engine, "PRW10 Basic Forest", zone="library", ref=f"prw10-forest-{i}")
                    for i in range(3)
                ]
                self.prepare(game, mana={"C": 3, "G": 1})
                if preset_speed is not None:
                    game.state.players["A"].stats[SPEED_KEY] = preset_speed
                else:
                    # Trigger Start your engines! SBA by running priority checkpoint.
                    self.priority(game, "A")
                self.priority(game, "A")
                self.checkpoint(game)
                self.assertEqual(expected_max, game.state.players["A"].stats.get(SPEED_KEY))
                expected_picked = min(expected_max, len(forests))

                actions = [
                    row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    if row.get("source") == source.ref and row.get("mana_ability") is not True
                ]
                self.assertEqual(1, len(actions), actions)
                result = game.act("pilot:A", {"action_id": actions[0]["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", source.zone)

                # Pass priority to resolve the ability, answering the library search with max allowed forests.
                picked_refs = []
                for _ in range(25):
                    pending = game.engine.state.pending_decision
                    if pending is None or not pending.actors:
                        break
                    actor = pending.actors[0]
                    packet = game.packet(f"pilot:{actor}", full=True)
                    decision = packet.get("decision")
                    if not decision:
                        break
                    kind = decision.get("kind")
                    if kind == "priority":
                        if not game.state.stack:
                            break
                        res = game.act(f"pilot:{actor}", {"action_id": "pass"})
                        self.assertTrue(res.ok, res.summary)
                        continue
                    ctx = decision.get("ctx") or {}
                    schema = (decision.get("legal_actions") or [{}])[0].get("choice_schema") or {}
                    if kind == "semantic.search" and schema.get("field") == "search_cards":
                        self.assertEqual(expected_max, schema["maximum"])
                        self.assertEqual(0, schema["minimum"])
                        picked = [f"prw10-forest-{i}" for i in range(expected_picked)]
                        picked_refs = picked
                        reply = game.act(f"pilot:{actor}", {"action": "choose", "search_cards": picked})
                        self.assertTrue(reply.ok, f"search failed: {reply.summary}")
                        continue
                    raise AssertionError(f"Unexpected decision kind={kind}: {decision}")

                battlefield_forests = [
                    card for card in game.state.cards.values()
                    if card.zone == "battlefield" and card.oracle_id == "prw10-forest"
                ]
                self.assertEqual(expected_picked, len(battlefield_forests), (picked_refs, game.state.stack))
                self.assertTrue(all(card.tapped for card in battlefield_forests))
                self.replay(game, load=True)
