"""PRW10: Gwenom, Remorseless (turn-duration library-top look + play + life-for-mana-value)."""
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
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.library_top_turn_life_play import (
    LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES,
    LIBRARY_TOP_LIFE_PLAY_TURN_STAT,
)
from quorune.semantic_runtime.action_permissions import (
    LibraryTopVisibility,
    controller_has_library_top_land_permission,
    controller_has_library_top_spell_permission,
    controller_life_priced_library_top_permissions,
    library_top_visibility,
)
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
CARDS = [
    {
        "oracle_id": "prw10-gwenom",
        "name": "Gwenom, Remorseless",
        "mana_cost": "{3}{B}{B}",
        "cmc": 5.0,
        "type_line": "Legendary Creature — Symbiote Spider Hero",
        "oracle_text": (
            "Deathtouch, lifelink\n"
            "Whenever Gwenom attacks, until end of turn, you may look at the top card of your library "
            "any time and you may play cards from the top of your library. If you cast a spell this way, "
            "pay life equal to its mana value rather than pay its mana cost."
        ),
        "power": "4",
        "toughness": "4",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Deathtouch", "Lifelink"],
        "layout": "normal",
        "released_at": "2025-09-26",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw10-gwenom-land",
        "name": "PRW10 Test Swamp",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Swamp",
        "oracle_text": "({T}: Add {B}.)",
        "colors": [],
        "color_identity": ["B"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2025-09-26",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw10-gwenom-spell",
        "name": "PRW10 Life Spell",
        "mana_cost": "{2}{B}",
        "cmc": 3.0,
        "type_line": "Artifact",
        "oracle_text": "",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2025-09-26",
        "legalities": {"commander": "legal"},
    },
]


def _put_on_top(engine, seat, card):
    for existing_zone in ("battlefield", "hand", "graveyard", "exile", "command"):
        if card.object_id in engine.state.players[seat].zones.get(existing_zone, ()):
            engine.state.players[seat].zones[existing_zone].remove(card.object_id)
    lib = engine.state.players[seat].zones["library"]
    if card.object_id in lib:
        lib.remove(card.object_id)
    card.zone = "library"
    lib.append(card.object_id)


class GwenomRemorselessTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        tmp = Path(cls.temporary.name)
        fixture_path = tmp / "prw10-gwenom.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW10 Gwenom", "cards": CARDS}),
            encoding="utf-8",
        )
        db_path = tmp / "prw10-gwenom.sqlite3"
        build_fixture_database(
            [fixture_path, ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW10 Gwenom",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def test_prw10_gwenom_compiles_exact_strict_binds_and_gates_capabilities(self):
        record = self.db.lookup("Gwenom, Remorseless", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertTrue(programs)
        for program in programs:
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(bound["strict"], bound)
        trigger = next(p for p in programs if "attack" in p.event)
        for cap in LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES:
            self.assertIn(cap, trigger.capability_dependencies)

        # Fail-closed when library.action.top.mana_value_life is demoted.
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == "library.action.top.mana_value_life":
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        blocked = compile_oracle_card(record, capability_registry=demoted, capability_profile=PROFILE)
        self.assertNotEqual("exact", blocked.status)

    def test_prw10_gwenom_attack_grants_eot_look_land_and_life_priced_cast(self):
        game = self.session(1002_000)
        gwenom = self.add(game.engine, "Gwenom, Remorseless")
        top_spell = self.add(game.engine, "PRW10 Life Spell")
        top_land = self.add(game.engine, "PRW10 Test Swamp")
        _put_on_top(game.engine, "A", top_land)
        _put_on_top(game.engine, "A", top_spell)
        gwenom.tapped = False
        gwenom.entered_battlefield_turn_sequence = 0
        self.prepare(game)
        self.assertIsNone(library_top_visibility(game.engine, "A", "A"))
        self.assertFalse(controller_has_library_top_spell_permission(game.engine, "A", top_spell))
        self.assertFalse(controller_has_library_top_land_permission(game.engine, "A", top_land))

        # Attack with Gwenom and resolve her trigger.
        self.checkpoint(game)
        self.attack(game, [(gwenom, "B")])
        self.resolve(game)

        # Active for rest of turn: controller visibility + land play + life-priced spell cast.
        self.assertIs(LibraryTopVisibility.CONTROLLER, library_top_visibility(game.engine, "A", "A"))
        self.assertIsNone(library_top_visibility(game.engine, "A", "B"))
        self.assertTrue(controller_has_library_top_spell_permission(game.engine, "A", top_spell))
        self.assertTrue(controller_life_priced_library_top_permissions(game.engine, "A", top_spell))

        # Check life-priced cast option exists for top spell (MV 3 = 3 life, no mana needed).
        from quorune.rules.casting.library_top_life import library_top_life_cost_options
        options = library_top_life_cost_options(game.engine, "A", top_spell, {}, face_down=False)
        self.assertEqual(1, len(options), options)
        self.assertEqual(3, options[0]["library_top_life_price"]["life"])

        # Cast the top spell paying 3 life instead of mana!
        self.until(game, lambda current: (current.state.phase, current.state.step) == ("postcombat_main", "main"))
        self.priority(game, "A")
        life_before = game.state.players["A"].life
        cast_actions = [
            row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row.get("source") == top_spell.ref or row.get("card") == top_spell.ref
        ]
        self.assertTrue(cast_actions, game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"])
        life_opt = options[0]["id"]
        cast_res = game.act("pilot:A", {"action_id": cast_actions[0]["id"], "cost_option_id": life_opt})
        if not cast_res.ok:
            cast_res = game.act("pilot:A", {"action_id": cast_actions[0]["id"], "pay": "auto"})
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.resolve(game)
        self.assertEqual("battlefield", top_spell.zone)
        self.assertEqual(life_before - 3, game.state.players["A"].life)

        # Now top of library is PRW10 Test Swamp; land permission must be live!
        self.assertTrue(controller_has_library_top_land_permission(game.engine, "A", top_land))

        # Verify authoritative record replay before testing post-departure and next-turn expiry.
        self.replay(game, load=True)

        # Permissions remain active even after Gwenom leaves the battlefield (CR 611.2a).
        game.engine.state.players["A"].zones["battlefield"].remove(gwenom.object_id)
        game.engine.state.players["A"].zones["graveyard"].append(gwenom.object_id)
        gwenom.zone = "graveyard"
        self.assertTrue(controller_has_library_top_land_permission(game.engine, "A", top_land))

        # Next turn: receipt is expired.
        game.state.turn_sequence += 1
        self.assertFalse(controller_has_library_top_land_permission(game.engine, "A", top_land))
        self.assertIsNone(library_top_visibility(game.engine, "A", "A"))
        self.assertIn(LIBRARY_TOP_LIFE_PLAY_TURN_STAT, game.state.players["A"].stats)
