"""Native evidence for a power-bounded trample and combat draw grant."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_provenance import restricted_mana
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.temporary_ability_grant import (
    POWER_BOUNDED_COMBAT_DRAW_CAPABILITY, POWER_BOUNDED_COMBAT_DRAW_TEMPLATE,
)
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


HEIRLOOM = "Herd Heirloom"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class PowerBoundedCombatGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        pieces = [FIXTURES / "power-bounded-combat-grant-cards.json"]
        support = {
            "activation-public-state-cards.json": {"Disfigure"},
            "activation-restriction-material-cards.json": {"Cloudshift"},
            "attacking-creature-next-untap-cards.json": {"Savannah Lions"},
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {
                "Act of Treason", "Disenchant", "Grizzly Bears", "Isamaru, Hound of Konda",
            },
        }
        for name, names in support.items():
            data = json.loads((FIXTURES / name).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in data["cards"]}, name
            identities = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in identities]
            piece = folder / name
            piece.write_text(json.dumps(data), encoding="utf-8")
            pieces.append(piece)
        path = folder / "power-bounded-combat-grant.sqlite3"
        build_fixture_database(pieces, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Power-bounded combat grant", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def compile(self, original, registry=None):
        return compile_oracle_card(original, capability_registry=registry or self.registry, capability_profile=PROFILE)

    def test_heirloom_compiles_two_original_activations_and_independent_combat_draw(self):
        record = self.db.lookup(HEIRLOOM, fuzzy=False)
        compiled = self.compile(record)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        mana, grant, child = compiled.faces[0].nodes
        self.assertEqual(record.oracle_text.splitlines(), [mana.text, grant.text])
        self.assertEqual(POWER_BOUNDED_COMBAT_DRAW_TEMPLATE, grant.template_id)
        self.assertIn(POWER_BOUNDED_COMBAT_DRAW_CAPABILITY, grant.capability_dependencies)
        self.assertEqual(("activate", "damage.dealt.self"), (grant.event, child.event))
        self.assertEqual({"characteristic": "power", "comparison": "at_least", "value": 4},
                         grant.target_schema["numeric_characteristic"])
        self.assertEqual(["Trample"], grant.effects[0]["keywords"])
        self.assertEqual("granted_triggered", grant.effects[0]["ability_fragments"][0]["kind"])

        for before, after in (
            ("you control", "an opponent controls"),
            ("power 4 or greater", "toughness 4 or greater"),
            ("deals combat damage to a player", "deals damage to a player"),
            ("gains trample", "gains lifelink"),
            ("Until end of turn", "Until your next turn"),
        ):
            with self.subTest(after=after):
                mutated = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertNotEqual("exact", self.compile(mutated).status)
        self.assertEqual("exact", self.compile(replace(record, oracle_text=mana.text)).status)

        raw = deepcopy(read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"))
        row = next(row for row in raw["capabilities"] if row["id"] == POWER_BOUNDED_COMBAT_DRAW_CAPABILITY)
        row.update(status="blocked", blockers=["Scoped owner withdrawn"])
        registry = CapabilityRegistry(raw)
        index = build_index(
            registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual("exact", self.compile(record, registry).status)
        with patch("quorune.compiler.temporary_quoted_ability_nodes._POWER_BOUNDED_COMBAT_DRAW") as rule:
            rule.fullmatch.return_value = None
            self.assertNotEqual("exact", self.compile(record).status)

    def actions(self, game, seat):
        self.priority(game, seat)
        return game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def activate_grant(self, game, heirloom, target, *, excluded=()):
        action, = [row for row in self.actions(game, "A") if row["id"].startswith(f"activate:{heirloom.ref}:")
                   and row.get("target_schema")]
        refs = action["target_schema"]["legal_refs"]
        self.assertIn(target.ref, refs)
        for invalid in excluded:
            self.assertNotIn(invalid.ref, refs)
            self.reject(game, "A", {"action_id": action["id"], "targets": [invalid.ref], "pay": "auto"})
        self.submit(game, "A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(game.state.cards[heirloom.object_id].tapped)

    def begin(self, game, heirloom, *, active="A", mana=None):
        self.assert_closed(game, heirloom)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, active=active, mana=mana)

    def submit(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def keywords(self, game, card):
        return game.engine._combat_keywords(game.state.cards[card.object_id])

    def test_heirloom_revalidates_target_power_and_old_incarnation(self):
        for mode in ("reduced power", "returned object"):
            with self.subTest(mode=mode):
                game = self.session(734101 + (mode == "returned object"))
                heirloom = self.add(game.engine, HEIRLOOM)
                target = self.add(game.engine, "Grizzly Bears", ref="heirloom-eligible")
                target.counters["+1/+1"] = 2
                weak = self.add(game.engine, "Grizzly Bears", ref="heirloom-too-small")
                rival = self.add(game.engine, "Grizzly Bears", seat="B", ref="heirloom-wrong-controller")
                rival.counters["+1/+1"] = 2
                original = target.logical_object_id
                announced_ref = target.ref
                change = self.add(game.engine, "Disfigure", seat="B", zone="hand") if mode == "reduced power" else (
                    self.add(game.engine, "Cloudshift", seat="A", zone="hand")
                )
                game.state.players["B"].mana_pool["B"] = 1
                self.begin(game, heirloom, mana={"W": 1})
                self.activate_grant(game, heirloom, target, excluded=(weak, rival))
                self.cast_for(game, change.controller, change, [target.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                old_grant = game.state.stack[-1]
                self.assertEqual([announced_ref], old_grant.targets)
                self.resolve_top(game)
                live = game.state.cards[target.object_id]
                self.assertEqual(mode == "returned object", live.logical_object_id != original)
                self.assertNotIn("trample", self.keywords(game, live))
                self.assertFalse(any(op.op == "add_ability_fragment"
                                     for effect in game.state.continuous_effects for op in effect.operations))
                self.replay(game)

    def test_heirloom_grant_survives_lower_power_and_follows_current_controller_until_cleanup(self):
        game = self.session(734103)
        heirloom = self.add(game.engine, HEIRLOOM)
        target = self.add(game.engine, "Grizzly Bears", ref="heirloom-granted-recipient")
        target.counters["+1/+1"] = 2
        target.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Savannah Lions", seat="C")
        weaken = self.add(game.engine, "Disfigure", seat="C", zone="hand")
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["C"].mana_pool["B"] = 1
        game.state.players["B"].mana_pool.update({"R": 1, "W": 1, "C": 3})
        self.begin(game, heirloom, active="B")
        self.activate_grant(game, heirloom, target)
        self.resolve_top(game)
        self.assertIn("trample", self.keywords(game, target))
        bundle, = game.state.continuous_effects
        self.assertEqual(["add_ability", "add_ability_fragment"], [op.op for op in bundle.operations])
        game = self.replay(game, load=True)

        self.cast_for(game, "C", weaken, [target.ref])
        self.resolve_top(game)
        self.assertEqual(2, game.engine._numeric_stat(target.object_id, "power"))
        self.assertIn("trample", self.keywords(game, target))
        self.cast_for(game, "B", theft, [target.ref], reserve={"W": 1, "C": 1})
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[target.object_id].controller)
        self.cast_for(game, "B", destroy, [heirloom.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[heirloom.object_id].zone)
        self.assertIn("trample", self.keywords(game, target))

        self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
        self.submit(game, "B", {"action_id": "attack", "attackers": {target.ref: "C"}})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self.submit(game, "C", {"action_id": "block", "blocks": {blocker.ref: target.ref}})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.damage")
        self.submit(game, "B", {"action_id": "assign_damage", "assignments": [
            {"source": target.ref, "target": blocker.ref, "amount": 1},
            {"source": target.ref, "target": "C", "amount": 1},
        ]})
        self.until(game, lambda g: self.trigger_count(g, target) == 1)
        trigger, = game.state.stack
        self.assertEqual(("B", target.object_id, "C", 1),
                         (trigger.controller, trigger.source_object_id, trigger.context["target"], trigger.context["amount"]))
        old = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.resolve_top(game)
        current = {seat: set(game.state.players[seat].zones["hand"]) for seat in old}
        drawn, = current["B"] - old["B"]
        self.assertEqual({**old, "B": old["B"] | {drawn}}, current)
        for seat in "ACD":
            view = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(game.state.cards[drawn].ref, view)
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertNotIn("trample", self.keywords(game, target))
        self.assertEqual("A", game.state.cards[target.object_id].controller)
        self.replay(game)

    def test_heirloom_preserves_immediate_restricted_mana_and_replay(self):
        game = self.session(734104)
        heirloom = self.add(game.engine, HEIRLOOM)
        creature = self.add(game.engine, "Savannah Lions", zone="hand")
        instant = self.add(game.engine, "Cloudshift", zone="hand")
        target = self.add(game.engine, "Grizzly Bears")
        self.begin(game, heirloom)
        action, = [row for row in self.actions(game, "A") if row["id"].startswith(f"activate:{heirloom.ref}:")
                   and not row.get("target_schema")]
        self.submit(game, "A", {"action_id": action["id"], "mana_output": {"W": 1}})
        self.assertEqual([], game.state.stack)
        self.assertEqual({"creature_spell_only": {**dict.fromkeys("WUBRGC", 0), "W": 1}},
                         restricted_mana(game.state.players["A"]))
        self.reject(game, "A", {"action_id": "cast:" + instant.ref, "targets": [target.ref], "pay": "auto"})
        game = self.replay(game, load=True)
        self.cast_for(game, "A", creature)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.assertEqual({}, restricted_mana(game.state.players["A"]))
        self.replay(game)
