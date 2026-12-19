"""P1-22 end-to-end wiring tests for War's Toll front:n2 conditional all-or-nothing attack."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.combat_constraints import (
    DeclarationProblem,
    DeclarationRequirement,
    DeclarationRestriction,
    captured_allows_empty_declaration,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.opponent_must_attack_requirement import opponent_must_attack_player_requirements
from quorune.rules.wars_toll_attack_rule import (
    ConditionalAllOrNothingAttackGroup,
    WARS_TOLL_ATTACK_CAPABILITY,
    WARS_TOLL_ATTACK_DEPENDENCIES,
    WARS_TOLL_ATTACK_EFFECT,
    WARS_TOLL_ATTACK_EVENT,
    WARS_TOLL_ATTACK_TEMPLATE,
)
from quorune.semantics import SemanticProgram


PROFILE = "commander_review"
PINNED_DB = Path(
    os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = ROOT / "scratch" / "P1_22_capabilities.json"


def _augmented_registry() -> CapabilityRegistry:
    raw = json.loads((ROOT / "quorune" / "rules" / "capability-registry.json").read_text(encoding="utf-8"))
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    raw["registry_version"] = int(raw["registry_version"]) + 1
    existing_ids = {entry["id"] for entry in raw["capabilities"]}
    for entry in fragment["capabilities"]:
        if entry["id"] not in existing_ids:
            promoted = dict(entry)
            promoted["status"] = "trusted"
            promoted["blockers"] = []
            raw["capabilities"].append(promoted)
    raw["capabilities"] = sorted(raw["capabilities"], key=lambda item: item["id"])
    registry = CapabilityRegistry(raw)
    base = load_default_capability_registry()
    registry.mark_evidence_verified(base.evidence_fingerprint or ("0" * 64))
    return registry


def _wars_toll_program(
    registry: CapabilityRegistry,
    oracle_id: str = "",
    *,
    source_oracle_hash: str = "test-oracle-hash",
    source_rulings_hash: str = "test-rulings-hash",
) -> SemanticProgram:
    closure = registry.closure(WARS_TOLL_ATTACK_DEPENDENCIES, profile=PROFILE)
    return SemanticProgram(
        key="wars-toll:front:n2",
        label="War's Toll front:n2",
        oracle_id=oracle_id or None,
        ability_id="front:n2",
        active_zone="battlefield",
        event=WARS_TOLL_ATTACK_EVENT,
        trust_level="trusted",
        provenance={
            "source_oracle_hash": source_oracle_hash,
            "source_rulings_hash": source_rulings_hash,
            "authored_by": "test_p1_w2_wars_toll_wire",
            "review_status": "verified",
        },
        tests=["test_wt_wire_live_combat_rejects_partial_and_allows_empty_or_all_with_replay"],
        capability_dependencies=list(WARS_TOLL_ATTACK_DEPENDENCIES),
        capability_closure=closure.to_dict(),
    )


def _trusted_wars_toll_patch(game, registry: CapabilityRegistry, oracle_id: str):
    existing = game.engine.semantics.programs_for_oracle(oracle_id)
    oracle_hash = (
        existing[0].provenance["source_oracle_hash"]
        if existing
        else "test-oracle-hash"
    )
    rulings_hash = (
        existing[0].provenance["source_rulings_hash"]
        if existing
        else "test-rulings-hash"
    )
    prog = _wars_toll_program(
        registry,
        oracle_id,
        source_oracle_hash=oracle_hash,
        source_rulings_hash=rulings_hash,
    )
    game.engine.semantics.put(prog)
    orig_trusted = game.engine.semantic_program_is_current_trusted
    return patch.object(
        game.engine,
        "semantic_program_is_current_trusted",
        side_effect=lambda candidate: True if candidate is prog else orig_trusted(candidate),
    )


class P1W2WarsTollWireTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.aug_registry = _augmented_registry()
        cls.registry = cls.aug_registry
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "P1-22 War's Toll wired",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _ready_attackers(self, game, *, attacker_seat="B", creatures=()):
        self.prepare(game, actor=attacker_seat, active=attacker_seat)
        for card in creatures:
            game.state.cards[card.object_id].acquired_control_turn_count = -1
        game.state.step = "declare_attackers"
        game.state.pending_decision = None
        game.engine._issue_attackers()
        self.checkpoint(game)

    def _act(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        return result

    def _reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, f"Expected rejection for {command}")
        self.assertEqual(before, authoritative_state_hash(game.state))
        return result

    def test_wt_wire_compiler_exact_with_augmented_registry_and_fail_closed_by_default(self):
        card = self.db.lookup("War's Toll", fuzzy=False)

        # Default registry: emitted by wars_toll_attack_node but fail-closed via dependency_contract.
        base_ir = compile_oracle_card(card, capability_registry=self.base_registry, capability_profile=PROFILE)
        self.assertEqual("partial", base_ir.status)
        n1_base, n2_base = base_ir.faces[0].nodes
        self.assertTrue(n1_base.exact)
        self.assertFalse(n2_base.exact)
        self.assertEqual(WARS_TOLL_ATTACK_TEMPLATE, n2_base.template_id)
        self.assertEqual(WARS_TOLL_ATTACK_EVENT, n2_base.event)
        self.assertEqual(1, len(base_ir.material_residuals))
        self.assertEqual("dependency_contract", base_ir.material_residuals[0].kind)
        self.assertIn(f"capability:missing:{WARS_TOLL_ATTACK_CAPABILITY}", base_ir.material_residuals[0].blockers)

        # Augmented registry: both front:n1 and front:n2 compile exact with zero residuals.
        aug_ir = compile_oracle_card(card, capability_registry=self.aug_registry, capability_profile=PROFILE)
        self.assertEqual("exact", aug_ir.status, aug_ir.faces[0].residuals)
        self.assertEqual(0, len(aug_ir.material_residuals))
        n1_aug, n2_aug = aug_ir.faces[0].nodes
        self.assertTrue(n1_aug.exact)
        self.assertTrue(n2_aug.exact)
        self.assertEqual(WARS_TOLL_ATTACK_TEMPLATE, n2_aug.template_id)
        self.assertEqual(WARS_TOLL_ATTACK_EVENT, n2_aug.event)
        self.assertEqual((WARS_TOLL_ATTACK_EFFECT,), n2_aug.effects)
        self.assertEqual(set(WARS_TOLL_ATTACK_DEPENDENCIES), set(n2_aug.capability_dependencies))

        # Mutated Oracle text must not emit the War's Toll template.
        mutated = replace(
            card,
            oracle_text=card.oracle_text.replace("an opponent controls", "you control"),
        )
        mutated_ir = compile_oracle_card(mutated, capability_registry=self.aug_registry, capability_profile=PROFILE)
        self.assertFalse(any(node.template_id == WARS_TOLL_ATTACK_TEMPLATE for node in mutated_ir.faces[0].nodes))

    def test_wt_wire_live_combat_rejects_partial_and_allows_empty_or_all_with_replay(self):
        # Subcase 1: Empty declaration ({}) is legal and allows_empty_attack is True.
        game_empty = self.session(7122201)
        src_empty = self.add(game_empty.engine, "War's Toll", seat="A", ref="wt-wire-empty-src")
        b1_empty = self.add(game_empty.engine, "Grizzly Bears", seat="B", ref="wt-wire-empty-b1")
        b2_empty = self.add(game_empty.engine, "Grizzly Bears", seat="B", ref="wt-wire-empty-b2")
        with _trusted_wars_toll_patch(game_empty, self.aug_registry, src_empty.oracle_id):
            self._ready_attackers(game_empty, attacker_seat="B", creatures=(b1_empty, b2_empty))
            pkt = game_empty.packet("pilot:B", full=True)
            ctx = pkt["decision"]["ctx"]
            constraints = ctx["declaration_constraints"]
            self.assertEqual([], constraints["restrictions"])
            self.assertEqual(0, constraints["maximum_requirements"])
            self.assertTrue(captured_allows_empty_declaration(constraints))
            self.assertTrue(ctx["allows_empty_attack"])
            self.assertEqual(1, len(constraints["conditional_attack_groups"]))
            self.assertEqual(
                {b1_empty.ref, b2_empty.ref},
                set(constraints["conditional_attack_groups"][0]["variables"]),
            )
            # Partial attack (1 of 2) is rejected without mutating state.
            self._reject(game_empty, "B", {"action_id": "attack", "attackers": {b1_empty.ref: "A"}})
            # Zero attackers is legal.
            self._act(game_empty, "B", {"action_id": "attack", "attackers": {}})
            self.assertEqual({}, game_empty.state.combat.attackers)
            before_empty_hash = authoritative_state_hash(game_empty.state)
            self.replay(game_empty, load=True)
            self.assertEqual(before_empty_hash, authoritative_state_hash(game_empty.state))

        # Subcase 2: Declaring all eligible creatures succeeds and replays deterministically.
        game_all = self.session(7122202)
        src_all = self.add(game_all.engine, "War's Toll", seat="A", ref="wt-wire-all-src")
        b1_all = self.add(game_all.engine, "Grizzly Bears", seat="B", ref="wt-wire-all-b1")
        b2_all = self.add(game_all.engine, "Grizzly Bears", seat="B", ref="wt-wire-all-b2")
        with _trusted_wars_toll_patch(game_all, self.aug_registry, src_all.oracle_id):
            self._ready_attackers(game_all, attacker_seat="B", creatures=(b1_all, b2_all))
            self._reject(game_all, "B", {"action_id": "attack", "attackers": {b1_all.ref: "A"}})
            self._act(
                game_all,
                "B",
                {"action_id": "attack", "attackers": {b1_all.ref: "A", b2_all.ref: "A"}},
            )
            self.assertEqual(
                {b1_all.object_id, b2_all.object_id},
                set(game_all.state.combat.attackers),
            )
            before_all_hash = authoritative_state_hash(game_all.state)
            self.replay(game_all, load=True)
            self.assertEqual(before_all_hash, authoritative_state_hash(game_all.state))

    def test_wt_wire_live_combat_respects_optional_propaganda_cost(self):
        # Multiplayer: A has War's Toll + Propaganda; C and D are free targets.
        # Paying to attack A with b1 STILL requires b2 to attack a free seat (C or D).
        game = self.session(7122203)
        src = self.add(game.engine, "War's Toll", seat="A", ref="wt-wire-cost-src")
        self.add(game.engine, "Propaganda", seat="A", ref="wt-wire-cost-prop")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="wt-wire-cost-b1")
        b2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="wt-wire-cost-b2")
        self.add(game.engine, "Plains", seat="B", ref="wt-wire-cost-p1")
        self.add(game.engine, "Plains", seat="B", ref="wt-wire-cost-p2")
        with _trusted_wars_toll_patch(game, self.aug_registry, src.oracle_id):
            self._ready_attackers(game, attacker_seat="B", creatures=(b1, b2))
            self._reject(game, "B", {"action_id": "attack", "attackers": {b1.ref: "A"}})
            self._act(game, "B", {"action_id": "attack", "attackers": {b1.ref: "A", b2.ref: "C"}})
            self.assertEqual({b1.object_id, b2.object_id}, set(game.state.combat.attackers))
            before_hash = authoritative_state_hash(game.state)
            self.replay(game, load=True)
            self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # 2-player duel cost check: when every remaining option is costed, paying for b1 does NOT force paying for b2.
        duel_group = ConditionalAllOrNothingAttackGroup(
            group_id="wt:duel:B",
            source_logical_object_id="log-wt",
            source_controller="A",
            attacking_player="B",
            variables=("b1", "b2"),
        )
        duel_problem = DeclarationProblem(
            domains={"b1": ("A",), "b2": ("A",)},
            costed_options=frozenset({("b1", "A"), ("b2", "A")}),
            conditional_attack_groups=(duel_group,),
        )
        self.assertTrue(duel_problem.evaluate({}).legal)
        self.assertTrue(duel_problem.evaluate({"b1": "A"}).legal)
        self.assertTrue(duel_problem.evaluate({"b1": "A", "b2": "A"}).legal)
        self.assertEqual([], duel_problem.projection()["restrictions"])

    def test_wt_wire_declaration_problem_carrier_and_explicit_api(self):
        wt_card = SimpleNamespace(
            ref="wt-1",
            object_id="obj-wt",
            logical_object_id="log-wt",
            controller="A",
            zone="battlefield",
            phased_out=False,
            oracle_id="oid-wt",
        )
        b1 = SimpleNamespace(
            ref="b1", object_id="obj-b1", logical_object_id="log-b1",
            controller="B", zone="battlefield", phased_out=False, oracle_id=None,
        )
        b2 = SimpleNamespace(
            ref="b2", object_id="obj-b2", logical_object_id="log-b2",
            controller="B", zone="battlefield", phased_out=False, oracle_id=None,
        )
        prog = _wars_toll_program(self.aug_registry, "oid-wt")
        host = SimpleNamespace(
            state=SimpleNamespace(
                cards={c.object_id: c for c in (wt_card, b1, b2)},
                players={"A": SimpleNamespace(), "B": SimpleNamespace()},
                config=None,
            ),
            semantics=SimpleNamespace(programs_for_oracle=lambda oid: (prog,) if oid == "oid-wt" else ()),
            semantic_program_is_current_trusted=lambda candidate: candidate is prog,
        )
        domains = {"b1": ("A",), "b2": ("A",)}
        carried = opponent_must_attack_player_requirements(
            host, ("B",), domains=domains, active_seats=("A", "B"),
        )
        problem = DeclarationProblem(domains=domains, requirements=carried)
        # Group is moved out of requirements and kept out of restrictions.
        self.assertEqual((), problem.requirements)
        self.assertEqual((), problem.restrictions)
        self.assertEqual(1, len(problem.conditional_attack_groups))
        proj = problem.projection()
        self.assertEqual([], proj["requirements"])
        self.assertEqual([], proj["restrictions"])
        self.assertEqual(0, proj["maximum_requirements"])
        self.assertEqual(1, len(proj["conditional_attack_groups"]))
        self.assertTrue(captured_allows_empty_declaration(proj))
        self.assertTrue(problem.evaluate({}).legal)
        self.assertFalse(problem.evaluate({"b1": "A"}).legal)
        self.assertTrue(problem.evaluate({"b1": "A", "b2": "A"}).legal)

        # Validation: duplicate group_id rejected; wrong types rejected.
        dup = problem.conditional_attack_groups[0]
        with self.assertRaises(ValueError):
            DeclarationProblem(domains=domains, requirements=(dup,), conditional_attack_groups=(dup,))
        with self.assertRaises(TypeError):
            DeclarationProblem(domains=domains, requirements=("not-a-req",))  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            DeclarationProblem(
                domains=domains,
                conditional_attack_groups=(DeclarationRequirement("r1", "choose", variable="b1"),),
            )
        # Hard restrictions still remain inviolable alongside conditional groups.
        arbiter = DeclarationProblem(
            domains=domains,
            restrictions=(DeclarationRestriction("arbiter", "maximum_total_selections", count=1),),
            conditional_attack_groups=(dup,),
        )
        self.assertTrue(arbiter.evaluate({"b1": "A"}).legal)
        self.assertFalse(arbiter.evaluate({"b1": "A", "b2": "A"}).legal)


if __name__ == "__main__":
    unittest.main()
