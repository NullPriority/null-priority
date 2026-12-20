"""P1 unlock owner tests for Liliana, Heretical Healer // Liliana, Defiant Necromancer."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.liliana_heretical_healer import (
    LILIANA_EMBLEM_CAPABILITY,
    LILIANA_FRONT_CAPABILITY,
    LILIANA_MINUS_X_CAPABILITY,
    liliana_emblem_child_effect,
    liliana_front_dependencies,
    liliana_front_effects,
    liliana_minus_x_dependencies,
    liliana_minus_x_effect,
    liliana_minus_x_target_schema,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


LILIANA_NAME = "Liliana, Heretical Healer // Liliana, Defiant Necromancer"


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl_blink = next(c for c in raw["capabilities"] if c["id"] == "zone.linked_exile_return.transformed_source")
    tpl_target = next(c for c in raw["capabilities"] if c["id"] == "activation.loyalty.announced_x")
    tpl_ret = next(c for c in raw["capabilities"] if c["id"] == "zone.return.equipped_death_owner_next_end_step")
    drop = {LILIANA_FRONT_CAPABILITY, LILIANA_MINUS_X_CAPABILITY, LILIANA_EMBLEM_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in drop]
    raw["capabilities"].extend([
        {
            **tpl_blink,
            "id": LILIANA_FRONT_CAPABILITY,
            "status": "implemented" if demote == LILIANA_FRONT_CAPABILITY else "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "applicability": {
                "summary": "When another nontoken creature you control dies, exile this source, return it transformed under its owner's control, and if you do create a 2/2 black Zombie creature token.",
                "inputs": ["nontoken creature death event", "source permanent incarnation"],
                "outputs": ["source transformed on battlefield under owner's control", "2/2 black Zombie token", "exact replay"],
                "exclusions": ["self death", "token death", "opponent creature death", "departed source"],
            },
        },
        {
            **tpl_target,
            "id": LILIANA_MINUS_X_CAPABILITY,
            "status": "implemented" if demote == LILIANA_MINUS_X_CAPABILITY else "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "applicability": {
                "summary": "Loyalty -X ability returning target nonlegendary creature card with mana value X from your graveyard to the battlefield.",
                "inputs": ["announced nonnegative loyalty X", "owner graveyard nonlegendary creature card with mana value X"],
                "outputs": ["reanimated creature under controller's control", "exact replay"],
                "exclusions": ["legendary cards", "mana value mismatch", "opponent graveyard"],
            },
        },
        {
            **tpl_ret,
            "id": LILIANA_EMBLEM_CAPABILITY,
            "status": "implemented" if demote == LILIANA_EMBLEM_CAPABILITY else "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "applicability": {
                "summary": "Command-zone emblem returning any creature that dies to the battlefield under the emblem controller's control at the beginning of the next end step.",
                "inputs": ["battlefield creature death occurrence", "command-zone emblem"],
                "outputs": ["delayed end-step battlefield return under emblem controller", "exact replay"],
                "exclusions": ["exile replacements", "tokens", "card leaving graveyard before end step"],
            },
        },
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1LilianaHereticalHealerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-liliana-heretical-healer.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-liliana-heretical-healer.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Liliana fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Swamp", 15), DeckEntry("Plains", 15)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        rec = self.db.lookup(LILIANA_NAME, fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def _advance_to(self, game, predicate, *, limit: int = 400):
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        for _ in range(limit):
            if predicate(game):
                return game
            pending = game.state.pending_decision
            principal = game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"][:ctx["count"]]]
                self.assertTrue(game.act(principal, {"action_id": "discard", "cards": cards}).ok)
                continue
            res = game.act(principal, commands[pending.kind])
            self.assertTrue(res.ok, res.summary)
        self.fail("Did not reach expected game state within step limit")

    def test_fam_p1_liliana_fails_closed_under_default_registry(self):
        rec = self.db.lookup(LILIANA_NAME, fuzzy=False)
        registered_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        drop = {LILIANA_FRONT_CAPABILITY, LILIANA_MINUS_X_CAPABILITY, LILIANA_EMBLEM_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in drop]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertEqual(3, len(ir.material_residuals), ir.material_residuals)

    def test_fam_p1_liliana_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup(LILIANA_NAME, fuzzy=False)
        ir = compile_oracle_card(
            rec, capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=self.extended_registry, profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

        for cid in (LILIANA_FRONT_CAPABILITY, LILIANA_MINUS_X_CAPABILITY, LILIANA_EMBLEM_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_liliana_negative_guards(self):
        self.assertTrue(liliana_front_dependencies(liliana_front_effects(), None))
        self.assertEqual((), liliana_front_dependencies(liliana_front_effects(), {"count": 1}))
        self.assertEqual((), liliana_front_dependencies(liliana_front_effects()[:2], None))
        self.assertTrue(liliana_minus_x_dependencies((liliana_minus_x_effect(),), liliana_minus_x_target_schema()))
        bad_schema = {**liliana_minus_x_target_schema(), "supertypes_none": []}
        self.assertEqual((), liliana_minus_x_dependencies((liliana_minus_x_effect(),), bad_schema))
        self.assertEqual("schedule", liliana_emblem_child_effect()["phase"])

    def test_fam_p1_liliana_transform_token_and_minus_x_reanimate(self):
        game = self._extended_session(71401201)
        liliana = self.add(game.engine, LILIANA_NAME, seat="A", zone="battlefield", ref="liliana")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bears")
        isamaru = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="graveyard", ref="isamaru")
        giant = self.add(game.engine, "Hill Giant", seat="A", zone="graveyard", ref="giant")
        murder = self.add(game.engine, "Murder", seat="A", zone="hand", ref="murder")
        self.prepare(game, actor="A", active="A", mana={"B": 2, "C": 1})
        self.checkpoint(game)

        cast = game.act("pilot:A", {"action_id": f"cast:{murder.ref}", "pay": "auto", "targets": [bears.ref]})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(game))

        lil = game.state.cards[liliana.object_id]
        self.assertEqual("battlefield", lil.zone)
        self.assertEqual("A", lil.controller)
        self.assertEqual("Liliana, Defiant Necromancer", lil.active_face)
        self.assertEqual(3, lil.counters.get("loyalty", 0))
        tokens = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(1, len(tokens))
        eff = game.engine._effective_card_data(tokens[0])
        self.assertIn("Zombie", eff.get("type_line", ""))
        self.assertEqual("2", str(eff.get("power")))
        self.assertEqual("2", str(eff.get("toughness")))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Activate -X with X=2 targeting Grizzly Bears (nonlegendary MV 2 in A's graveyard).
        # Must reject legendary Isamaru (MV 1) and Hill Giant (MV 4) for X=2.
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        lil_actions = [a for a in actions if a.get("id", a.get("action_id", "")).startswith(f"activate:{liliana.ref}:")]
        minus_x_id = next(
            a.get("id", a.get("action_id")) for a in lil_actions
            if "nonlegendary" in json.dumps(a).casefold() or "mana value x" in json.dumps(a).casefold()
            or "reanimate" in json.dumps(a).casefold()
        )
        bad_legend = game.act("pilot:A", {"action_id": minus_x_id, "x": 1, "targets": [isamaru.ref]})
        self.assertFalse(bad_legend.ok)
        bad_mv = game.act("pilot:A", {"action_id": minus_x_id, "x": 2, "targets": [giant.ref]})
        self.assertFalse(bad_mv.ok)
        good = game.act("pilot:A", {"action_id": minus_x_id, "x": 2, "targets": [bears.ref]})
        self.assertTrue(good.ok, good.summary)
        self.assertIsNone(self.resolve(game))

        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)
        self.assertEqual("A", game.state.cards[bears.object_id].controller)
        self.assertEqual(1, game.state.cards[liliana.object_id].counters.get("loyalty", 0))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)

    def test_fam_p1_liliana_emblem_returns_dead_creature_at_end_step(self):
        game = self._extended_session(71401202)
        liliana = self.add(game.engine, LILIANA_NAME, seat="A", zone="battlefield", ref="liliana")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="opp-bears")
        murder = self.add(game.engine, "Murder", seat="A", zone="hand", ref="murder")
        lil = game.state.cards[liliana.object_id]
        lil.active_face = "Liliana, Defiant Necromancer"
        lil.counters["loyalty"] = 8
        self.prepare(game, actor="A", active="A", mana={"B": 2, "C": 1})
        self.checkpoint(game)

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        emblem_action = next(
            a.get("id", a.get("action_id")) for a in actions
            if a.get("id", a.get("action_id", "")).startswith(f"activate:{liliana.ref}:")
            and "emblem" in json.dumps(a).casefold()
        )
        act_res = game.act("pilot:A", {"action_id": emblem_action})
        self.assertTrue(act_res.ok, act_res.summary)
        self.assertIsNone(self.resolve(game))

        emblems = [
            c for c in game.state.cards.values()
            if c.zone == "command" and c.controller == "A" and c.object_kind == "emblem"
        ]
        self.assertEqual(1, len(emblems))

        cast = game.act("pilot:A", {"action_id": f"cast:{murder.ref}", "pay": "auto", "targets": [bears.ref]})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bears.object_id].zone)

        # Advance to start of B's turn so A's end step and delayed return trigger have resolved.
        self._advance_to(
            game,
            lambda g: g.state.active_player == "B" and g.state.step == "main" and not g.state.stack,
        )
        returned = game.state.cards[bears.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual("A", returned.controller)

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
