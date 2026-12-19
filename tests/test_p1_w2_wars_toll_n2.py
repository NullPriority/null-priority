"""P1-22 slice: War's Toll front:n2 opponent conditional all-or-nothing attack rule."""

from __future__ import annotations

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
)
from quorune.compiler.ir_model import SourceSpan
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.wars_toll_attack_rule import (
    ConditionalAllOrNothingAttackGroup,
    WARS_TOLL_ATTACK_CAPABILITY,
    WARS_TOLL_ATTACK_DEPENDENCIES,
    WARS_TOLL_ATTACK_EFFECT,
    WARS_TOLL_ATTACK_EVENT,
    WARS_TOLL_ATTACK_TEMPLATE,
    evaluate_conditional_all_or_nothing_attack,
    matches_wars_toll_attack_line,
    wars_toll_attack_groups,
    wars_toll_attack_node,
)
from quorune.team import TeamLedger


PROFILE = "commander_review"
PINNED_DB = Path(
    os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = ROOT / "scratch" / "P1_22_capabilities.json"
WARS_TOLL_N2_LINE = (
    "If a creature an opponent controls attacks, all creatures that opponent "
    "controls attack if able."
)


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


def _stub_card(ref: str, controller: str, *, zone: str = "battlefield", phased_out: bool = False,
               oracle_id: str | None = None, logical_id: str | None = None):
    return SimpleNamespace(
        ref=ref,
        object_id=f"obj-{ref}",
        logical_object_id=logical_id or f"log-{ref}",
        controller=controller,
        zone=zone,
        phased_out=phased_out,
        oracle_id=oracle_id,
    )


def _stub_host(cards, *, trusted_program_oracle_id: str = "oid-wars-toll", trusted: bool = True,
               ledger: TeamLedger | None = None):
    prog = SimpleNamespace(
        event=WARS_TOLL_ATTACK_EVENT,
        active_zone="battlefield",
        capability_dependencies=(WARS_TOLL_ATTACK_CAPABILITY,),
    )
    state = SimpleNamespace(
        cards={card.object_id: card for card in cards},
        players={seat: SimpleNamespace() for seat in ("A", "A2", "B", "C")},
        config=None,
    )
    host = SimpleNamespace(
        state=state,
        semantics=SimpleNamespace(
            programs_for_oracle=lambda oid: (prog,) if oid == trusted_program_oracle_id else ()
        ),
        semantic_program_is_current_trusted=lambda candidate: bool(trusted and candidate is prog),
    )
    return host, prog, ledger


class P1W2WarsTollN2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.aug_registry = _augmented_registry()
        cls.registry = cls.base_registry
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "P1-22 War's Toll n2",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_p1_w2_wars_toll_n2_parser_rejects_mutations_and_stays_fail_closed(self):
        parsed = parse_declaration_restriction_line(WARS_TOLL_N2_LINE, card_name="War's Toll")
        self.assertTrue(parsed.recognized)
        self.assertFalse(parsed.exact)
        self.assertIsNone(parsed.template)
        self.assertEqual(("attack",), parsed.declarations)
        self.assertEqual("source_opponents", parsed.scope)
        self.assertTrue(parsed.reason)

        # Positive matcher accepts straight and curly apostrophes and extra whitespace.
        self.assertTrue(matches_wars_toll_attack_line(WARS_TOLL_N2_LINE))
        self.assertTrue(matches_wars_toll_attack_line("  " + WARS_TOLL_N2_LINE.lower() + "  "))

        # Negative mutations must not match War's Toll's exact contract.
        mutations = (
            "If a creature you control attacks, all creatures you control attack if able.",
            "If a creature an opponent controls attacks, all creatures that opponent controls attack.",
            "If a creature a player controls attacks, all creatures that player controls attack if able.",
            "If a creature an opponent controls attacks, all creatures attack if able.",
            "If a creature an opponent controls attacks, target creature that opponent controls attacks if able.",
        )
        for mutant in mutations:
            with self.subTest(mutant=mutant):
                self.assertFalse(matches_wars_toll_attack_line(mutant))
                mutant_parse = parse_declaration_restriction_line(mutant, card_name="War's Toll")
                self.assertFalse(mutant_parse.exact)

        # Live Oracle IR preserves front:n1 exact and keeps front:n2 fail-closed until runtime wiring lands.
        card = self.db.lookup("War's Toll", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.base_registry, capability_profile=PROFILE)
        self.assertEqual("partial", ir.status)
        n1, n2 = ir.faces[0].nodes
        self.assertTrue(n1.exact)
        self.assertFalse(n2.exact)
        self.assertEqual("declaration_restriction", ir.material_residuals[0].kind)
        self.assertEqual(("cr-508-declare-attackers-step",), n2.mechanics)

    def test_p1_w2_wars_toll_n2_node_exact_with_augmented_registry(self):
        span = SourceSpan(start=79, end=175, line=2)
        blocked_residuals = []
        blocked_node = wars_toll_attack_node(
            node_id="front:n2",
            line=WARS_TOLL_N2_LINE,
            material_line=WARS_TOLL_N2_LINE,
            span=span,
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
            residuals=blocked_residuals,
        )
        self.assertIsNotNone(blocked_node)
        self.assertFalse(blocked_node.exact)
        self.assertEqual(WARS_TOLL_ATTACK_TEMPLATE, blocked_node.template_id)
        self.assertEqual(1, len(blocked_residuals))

        exact_residuals = []
        exact_node = wars_toll_attack_node(
            node_id="front:n2",
            line=WARS_TOLL_N2_LINE,
            material_line=WARS_TOLL_N2_LINE,
            span=span,
            capability_registry=self.aug_registry,
            capability_profile=PROFILE,
            residuals=exact_residuals,
        )
        self.assertIsNotNone(exact_node)
        self.assertTrue(exact_node.exact)
        self.assertEqual([], exact_residuals)
        self.assertEqual(WARS_TOLL_ATTACK_EVENT, exact_node.event)
        self.assertEqual((WARS_TOLL_ATTACK_EFFECT,), exact_node.effects)
        self.assertEqual(set(WARS_TOLL_ATTACK_DEPENDENCIES), set(exact_node.capability_dependencies))

        self.assertIsNone(
            wars_toll_attack_node(
                node_id="front:n2",
                line="If a creature you control attacks, all creatures you control attack if able.",
                material_line="If a creature you control attacks, all creatures you control attack if able.",
                span=span,
                capability_registry=self.aug_registry,
                capability_profile=PROFILE,
                residuals=[],
            )
        )

    def test_p1_w2_wars_toll_n2_all_or_nothing_positive_and_empty_legal(self):
        source = _stub_card("wt-1", "A", oracle_id="oid-wars-toll")
        b1 = _stub_card("b1", "B")
        b2 = _stub_card("b2", "B")
        b3 = _stub_card("b3", "B")
        host, _, _ = _stub_host((source, b1, b2, b3))
        domains = {"b1": ("A",), "b2": ("A",), "b3": ("A",)}
        groups = wars_toll_attack_groups(host, ("B",), domains=domains, active_seats=("A", "B"))
        self.assertEqual(1, len(groups))
        self.assertEqual(("b1", "b2", "b3"), groups[0].variables)
        problem = DeclarationProblem(domains=domains)

        # Attacking with zero creatures is legal (conditional not triggered).
        self.assertEqual((), evaluate_conditional_all_or_nothing_attack(problem, {}, groups))
        # Partial attacks (1 of 3 or 2 of 3) are rejected.
        self.assertTrue(evaluate_conditional_all_or_nothing_attack(problem, {"b1": "A"}, groups))
        self.assertTrue(evaluate_conditional_all_or_nothing_attack(problem, {"b1": "A", "b2": "A"}, groups))
        # Attacking with all able creatures is legal.
        self.assertEqual(
            (),
            evaluate_conditional_all_or_nothing_attack(problem, {"b1": "A", "b2": "A", "b3": "A"}, groups),
        )
        # Single-creature board cannot produce a partial attack, so no group is needed.
        self.assertEqual((), wars_toll_attack_groups(host, ("B",), domains={"b1": ("A",)}, active_seats=("A", "B")))

    def test_p1_w2_wars_toll_n2_respects_defender_sick_and_tapped(self):
        game = self.session(7122101)
        source = self.add(game.engine, "War's Toll", seat="A", ref="p1-w2-wtn2-src")
        b_ready = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-wtn2-ready")
        b_sick = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-wtn2-sick")
        b_tapped = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-wtn2-tapped")
        b_wall = self.add(game.engine, "Wall of Wood", seat="B", ref="p1-w2-wtn2-wall")
        self.prepare(game, actor="B", active="B")
        turns_b = game.state.players["B"].turns_begun
        game.state.cards[b_ready.object_id].acquired_control_turn_count = -1
        game.state.cards[b_tapped.object_id].acquired_control_turn_count = -1
        game.state.cards[b_tapped.object_id].tapped = True
        game.state.cards[b_wall.object_id].acquired_control_turn_count = -1
        game.state.cards[b_sick.object_id].acquired_control_turn_count = turns_b

        problem, _, _ = game.engine._attack_declaration_components("B")
        # Only b_ready is eligible to attack; sick, tapped, and defender creatures are excluded from domains.
        self.assertEqual({b_ready.ref: ("A", "C", "D")}, dict(problem.domains))

        prog = SimpleNamespace(
            event=WARS_TOLL_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=(WARS_TOLL_ATTACK_CAPABILITY,),
        )
        with (
            patch.object(game.engine.semantics, "programs_for_oracle",
                         side_effect=lambda oid: (prog,) if oid == source.oracle_id else ()),
            patch.object(game.engine, "semantic_program_is_current_trusted",
                         side_effect=lambda candidate: candidate is prog),
        ):
            groups = wars_toll_attack_groups(
                game.engine, ("B",), domains=problem.domains, active_seats=game.engine.active_seats,
            )
        self.assertEqual((), groups)
        self.assertEqual((), evaluate_conditional_all_or_nothing_attack(problem, {b_ready.ref: "A"}, groups))

    def test_p1_w2_wars_toll_n2_respects_optional_attack_costs_cr_508_1d(self):
        source = _stub_card("wt-cost", "A", oracle_id="oid-wars-toll")
        b1 = _stub_card("b1", "B")
        b2 = _stub_card("b2", "B")
        host, _, _ = _stub_host((source, b1, b2))

        # 2-player game with Propaganda on A: paying for b1 does NOT force paying for b2.
        duel_domains = {"b1": ("A",), "b2": ("A",)}
        duel_groups = wars_toll_attack_groups(host, ("B",), domains=duel_domains, active_seats=("A", "B"))
        duel_problem = DeclarationProblem(
            domains=duel_domains,
            costed_options=frozenset({("b1", "A"), ("b2", "A")}),
        )
        self.assertEqual((), evaluate_conditional_all_or_nothing_attack(duel_problem, {"b1": "A"}, duel_groups))
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(duel_problem, {"b1": "A", "b2": "A"}, duel_groups),
        )

        # 3-player game where A has Propaganda but C is free: b2 MUST attack C for free if b1 attacks A!
        mp_domains = {"b1": ("A", "C"), "b2": ("A", "C")}
        mp_groups = wars_toll_attack_groups(host, ("B",), domains=mp_domains, active_seats=("A", "B", "C"))
        mp_problem = DeclarationProblem(
            domains=mp_domains,
            costed_options=frozenset({("b1", "A"), ("b2", "A")}),
        )
        self.assertTrue(evaluate_conditional_all_or_nothing_attack(mp_problem, {"b1": "A"}, mp_groups))
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(mp_problem, {"b1": "A", "b2": "C"}, mp_groups),
        )
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(mp_problem, {"b1": "A", "b2": "A"}, mp_groups),
        )

    def test_p1_w2_wars_toll_n2_respects_restrictions_and_pair_requirements(self):
        source = _stub_card("wt-rst", "A", oracle_id="oid-wars-toll")
        b1 = _stub_card("b1", "B")
        b2 = _stub_card("b2", "B")
        b3 = _stub_card("b3", "B")
        host, _, _ = _stub_host((source, b1, b2, b3))

        # Silent Arbiter (max 1 total attacker): attacking with 1 of 2 is legal.
        arbiter_domains = {"b1": ("A",), "b2": ("A",)}
        arbiter_groups = wars_toll_attack_groups(host, ("B",), domains=arbiter_domains, active_seats=("A", "B"))
        arbiter_problem = DeclarationProblem(
            domains=arbiter_domains,
            restrictions=(DeclarationRestriction("silent-arbiter", "maximum_total_selections", count=1),),
        )
        self.assertEqual((), evaluate_conditional_all_or_nothing_attack(arbiter_problem, {"b1": "A"}, arbiter_groups))

        # Crawlspace (max 2 attacking A): 2 of 3 in 2-player is legal; in 3-player, b3 must attack C.
        crawl_duel = DeclarationProblem(
            domains={"b1": ("A",), "b2": ("A",), "b3": ("A",)},
            restrictions=(DeclarationRestriction("crawlspace", "maximum_option_uses", option="A", count=2),),
        )
        crawl_duel_groups = wars_toll_attack_groups(
            host, ("B",), domains=crawl_duel.domains, active_seats=("A", "B"),
        )
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(crawl_duel, {"b1": "A", "b2": "A"}, crawl_duel_groups),
        )
        crawl_mp = DeclarationProblem(
            domains={"b1": ("A", "C"), "b2": ("A", "C"), "b3": ("A", "C")},
            restrictions=(DeclarationRestriction("crawlspace", "maximum_option_uses", option="A", count=2),),
        )
        crawl_mp_groups = wars_toll_attack_groups(
            host, ("B",), domains=crawl_mp.domains, active_seats=("A", "B", "C"),
        )
        self.assertTrue(
            evaluate_conditional_all_or_nothing_attack(crawl_mp, {"b1": "A", "b2": "A"}, crawl_mp_groups),
        )
        self.assertEqual(
            (),
            evaluate_conditional_all_or_nothing_attack(
                crawl_mp, {"b1": "A", "b2": "A", "b3": "C"}, crawl_mp_groups,
            ),
        )

        # Mutually-dependent "can't attack alone" pair (b2, b3) plus vanilla b1:
        # attacking with b1 alone is illegal because adding BOTH b2 and b3 together satisfies all restrictions.
        pair_domains = {"b1": ("A",), "b2": ("A",), "b3": ("A",)}
        pair_groups = wars_toll_attack_groups(host, ("B",), domains=pair_domains, active_seats=("A", "B"))
        pair_problem = DeclarationProblem(
            domains=pair_domains,
            restrictions=(
                DeclarationRestriction(
                    "b2-needs-b3", "minimum_variable_selections", count=1,
                    trigger_variable="b2", variables=("b3",),
                ),
                DeclarationRestriction(
                    "b3-needs-b2", "minimum_variable_selections", count=1,
                    trigger_variable="b3", variables=("b2",),
                ),
            ),
        )
        self.assertTrue(evaluate_conditional_all_or_nothing_attack(pair_problem, {"b1": "A"}, pair_groups))
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(pair_problem, {"b1": "A", "b2": "A", "b3": "A"}, pair_groups),
        )

    def test_p1_w2_wars_toll_n2_controller_unaffected_and_multi_opponent_independent(self):
        source = _stub_card("wt-mp", "A", oracle_id="oid-wars-toll")
        a1 = _stub_card("a1", "A")
        a2 = _stub_card("a2", "A")
        a2_mate1 = _stub_card("m1", "A2")
        a2_mate2 = _stub_card("m2", "A2")
        b1 = _stub_card("b1", "B")
        b2 = _stub_card("b2", "B")
        c1 = _stub_card("c1", "C")
        c2 = _stub_card("c2", "C")
        host, _, _ = _stub_host((source, a1, a2, a2_mate1, a2_mate2, b1, b2, c1, c2))

        # Controller A is unaffected.
        self.assertEqual(
            (), wars_toll_attack_groups(host, ("A",), domains={"a1": ("B",), "a2": ("B",)}, active_seats=("A", "B")),
        )

        # In 2HG, teammate A2 is not an opponent of A.
        two_hg = TeamLedger(pairs=(("A", "A2"), ("B", "C")))
        with patch("quorune.team.TeamLedger.read", return_value=two_hg):
            self.assertEqual(
                (),
                wars_toll_attack_groups(
                    host, ("A2",), domains={"m1": ("B",), "m2": ("B",)}, active_seats=("A", "A2", "B", "C"),
                ),
            )
            shared_domains = {"b1": ("A",), "b2": ("A",), "c1": ("A",), "c2": ("A",)}
            groups = wars_toll_attack_groups(
                host, ("B", "C"), domains=shared_domains, active_seats=("A", "A2", "B", "C"),
            )
        # B and C get completely independent groups.
        self.assertEqual({"B", "C"}, {group.attacking_player for group in groups})
        shared_problem = DeclarationProblem(domains=shared_domains)
        # B attacks with ALL of B's creatures while C stays home -> LEGAL!
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(shared_problem, {"b1": "A", "b2": "A"}, groups),
        )
        # B attacks with only 1 of B's creatures -> ILLEGAL!
        self.assertTrue(evaluate_conditional_all_or_nothing_attack(shared_problem, {"b1": "A"}, groups))
        # B attacks with all, C attacks with only 1 -> ILLEGAL (C's own group violated)!
        self.assertTrue(
            evaluate_conditional_all_or_nothing_attack(shared_problem, {"b1": "A", "b2": "A", "c1": "A"}, groups),
        )

    def test_p1_w2_wars_toll_n2_interacts_with_goad_requirement(self):
        source = _stub_card("wt-goad", "A", oracle_id="oid-wars-toll")
        b1 = _stub_card("b1", "B")
        b2 = _stub_card("b2", "B")
        host, _, _ = _stub_host((source, b1, b2))
        domains = {"b1": ("A", "C"), "b2": ("A", "C")}
        groups = wars_toll_attack_groups(host, ("B",), domains=domains, active_seats=("A", "B", "C"))
        problem = DeclarationProblem(
            domains=domains,
            requirements=(
                DeclarationRequirement("goad-b1-attack", "choose", variable="b1"),
                DeclarationRequirement("goad-b1-other", "choose_option_in", variable="b1", options=("C",)),
            ),
        )
        # Empty declaration fails goad requirement.
        self.assertFalse(problem.evaluate({}).legal)
        # Attacking with only goaded b1 satisfies goad but fails War's Toll because b2 can also attack!
        self.assertTrue(problem.evaluate({"b1": "C"}).legal)
        self.assertTrue(evaluate_conditional_all_or_nothing_attack(problem, {"b1": "C"}, groups))
        # Attacking with b1 -> C and b2 -> A satisfies both goad and War's Toll.
        self.assertTrue(problem.evaluate({"b1": "C", "b2": "A"}).legal)
        self.assertEqual(
            (), evaluate_conditional_all_or_nothing_attack(problem, {"b1": "C", "b2": "A"}, groups),
        )

    def test_p1_w2_wars_toll_n2_untrusted_phased_or_off_battlefield_ignored(self):
        b1 = _stub_card("b1", "B")
        b2 = _stub_card("b2", "B")
        domains = {"b1": ("A",), "b2": ("A",)}

        for label, src, trusted in (
            ("phased_out", _stub_card("wt-p", "A", phased_out=True, oracle_id="oid-wars-toll"), True),
            ("graveyard", _stub_card("wt-g", "A", zone="graveyard", oracle_id="oid-wars-toll"), True),
            ("untrusted", _stub_card("wt-u", "A", oracle_id="oid-wars-toll"), False),
        ):
            with self.subTest(case=label):
                host, _, _ = _stub_host((src, b1, b2), trusted=trusted)
                self.assertEqual(
                    (), wars_toll_attack_groups(host, ("B",), domains=domains, active_seats=("A", "B")),
                )

        with self.assertRaises(ValueError):
            ConditionalAllOrNothingAttackGroup(
                group_id="bad-same",
                source_logical_object_id="log-wt",
                source_controller="A",
                attacking_player="A",
                variables=("b1", "b2"),
            )

    def test_p1_w2_wars_toll_n2_live_session_and_replay_determinism(self):
        game = self.session(7122999)
        self.add(game.engine, "War's Toll", seat="A", ref="p1-w2-wtn2-rep-src")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-wtn2-rep-b1")
        b2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-wtn2-rep-b2")
        self.prepare(game, actor="B", active="B")
        game.state.cards[b1.object_id].acquired_control_turn_count = -1
        game.state.cards[b2.object_id].acquired_control_turn_count = -1
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        self.replay(game, load=True)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))


if __name__ == "__main__":
    unittest.main()
