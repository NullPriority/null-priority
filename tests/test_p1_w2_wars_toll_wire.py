"""P1-22 end-to-end wiring tests for War's Toll front:n2 conditional all-or-nothing attack."""

from __future__ import annotations
import scenario_protocol_fixture as scenario

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from common import ROOT, resolve_pinned_card_db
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
    WARS_TOLL_ATTACK_EVENT,
    WARS_TOLL_ATTACK_TEMPLATE,
)
from quorune.semantics import SemanticProgram
from native_database_fixture import native_database_teardown
from capability_registry_support import registry_excluding_caps


PROFILE = "commander_review"
PINNED_DB = resolve_pinned_card_db()
def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    return registry_excluding_caps(*cap_ids, registry_path=ROOT / "quorune" / "rules" / "capability-registry.json", use_default_fingerprint=True, fallback_fingerprint=True)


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


class P1W2WarsTollWireTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.aug_registry = cls.base_registry
        cls.registry = cls.base_registry
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "P1-22 War's Toll wired",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _ready_attackers(self, game, *, attacker_seat="B", creatures=()):
        self.prepare(game, actor=attacker_seat, active=attacker_seat)
        for card in creatures:
            game.state.cards[card.object_id].acquired_control_turn_count = -1
        game.state.step = "declare_attackers"
        game.state.pending_decision = None
        game.engine._issue_attackers()
        self.checkpoint(game)

    def _act(self, game, seat, command):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        return result

    def _reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, f"Expected rejection for {command}")
        self.assertEqual(before, authoritative_state_hash(game.state))
        return result

    def test_wt_wire_compiler_exact_with_augmented_registry_and_fail_closed_by_default(self):
        card = self.db.lookup("War's Toll", fuzzy=False)

        # Withdrawing this requirement must preserve the independent mana trigger.
        base_ir = compile_oracle_card(
            card,
            capability_registry=_registry_without(WARS_TOLL_ATTACK_CAPABILITY),
            capability_profile=PROFILE,
        )
        self.assertEqual("partial", base_ir.status)
        n1_base, n2_base = base_ir.faces[0].nodes
        self.assertTrue(n1_base.exact)
        self.assertFalse(n2_base.exact)
        self.assertEqual(WARS_TOLL_ATTACK_TEMPLATE, n2_base.template_id)
        self.assertEqual(WARS_TOLL_ATTACK_EVENT, n2_base.event)
        self.assertEqual(1, len(base_ir.material_residuals))
        self.assertEqual("dependency_contract", base_ir.material_residuals[0].kind)
        self.assertIn(f"capability:missing:{WARS_TOLL_ATTACK_CAPABILITY}", base_ir.material_residuals[0].blockers)

        # Production registration must bind both source clauses.
        aug_ir = compile_oracle_card(card, capability_registry=self.aug_registry, capability_profile=PROFILE)
        self.assertEqual("exact", aug_ir.status, aug_ir.faces[0].residuals)
        self.assertEqual(0, len(aug_ir.material_residuals))
        n1_aug, n2_aug = aug_ir.faces[0].nodes
        self.assertTrue(n1_aug.exact)
        self.assertTrue(n2_aug.exact)
        self.assertEqual(WARS_TOLL_ATTACK_TEMPLATE, n2_aug.template_id)
        self.assertEqual(WARS_TOLL_ATTACK_EVENT, n2_aug.event)
        self.assertFalse(n2_aug.effects)
        self.assertIn("combat.requirement.opponent_all_or_nothing_attack.v1", n2_aug.runtime_coverage)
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
            _effective_static_component_keys=lambda card: (prog.key,),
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


    def test_real_enchantments_bind_both_clauses_and_reject_malformed_static(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.preflight import semantic_preflight
        for name in ("War's Toll", "Trove of Temptation"):
            with self.subTest(name=name):
                row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []))["cards"]
                self.assertEqual(("fully_playable", "trusted", True),
                                 (row["status"], row["trust_level"], row["source_hash_match"]))
                game = self.session(7122204)
                source = self.add(game.engine, name, zone="hand", ref="enchantment")
                self.assert_closed(game, source)
                programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertEqual(2, len(programs))
                static, = [p for p in programs if p.event == WARS_TOLL_ATTACK_EVENT]
                self.assertIn("static_declaration", static.coverage)
                for malformed in (replace(static, active_zone="graveyard"),
                                  replace(static, coverage=["static_declaration"])):
                    bound = bind_semantic_program_runtime(malformed, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(bound["strict"], bound)

    def test_trove_treasure_and_attack_single_opponent_or_walker(self):
        for destination in ("player", "walker", "cost"):
            with self.subTest(destination=destination):
                game = self.session(7122205)
                engine = game.engine
                source = self.add(engine, "Trove of Temptation", zone="hand", ref="trove")
                first = self.add(engine, "Grizzly Bears", seat="B", ref="attacker")
                self.add(engine, "Memnite", seat="B", ref="optional")
                hidden = self.add(engine, "Island", seat="C", zone="hand", ref="unseen")
                if destination == "walker":
                    walker = self.add(engine, "Jace Beleren", ref="walker")
                    walker.counters["loyalty"] = 3
                if destination == "cost":
                    self.add(engine, "Propaganda", ref="tax")
                scenario.prepare_checkpoint(self, game, mana={"R": 4})
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda s: s.state.active_player == "B" and s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "combat.attackers")
                tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual([("A", "Treasure Token")], [(c.controller, c.printed_name) for c in tokens])
                packet = game.packet("pilot:B", full=True)
                self.assertNotIn(hidden.ref, json.dumps(packet))
                constraints = packet["decision"]["ctx"]["declaration_constraints"]
                self.assertEqual(0 if destination == "cost" else 1, constraints["maximum_requirements"])
                if destination == "cost":
                    self._act(game, "B", {"action_id": "attack", "attackers": {}})
                else:
                    for bad in ({}, {first.ref: "C"}):
                        self._reject(game, "B", {"action_id": "attack", "attackers": bad})
                    target = "A" if destination == "player" else walker.ref
                    self._act(game, "B", {"action_id": "attack", "attackers": {first.ref: target}})
                self.replay(game, load=True)

    def test_combined_live_requirements_and_departure(self):
        game = self.session(7122206)
        engine = game.engine
        toll = self.add(engine, "War's Toll", zone="hand", ref="toll")
        trove = self.add(engine, "Trove of Temptation", zone="hand", ref="trove")
        first = self.add(engine, "Memnite", seat="B", ref="first")
        other = self.add(engine, "Grizzly Bears", seat="B", ref="other")
        hidden = self.add(engine, "Forest", seat="D", zone="hand", ref="private-forest")
        scenario.prepare_checkpoint(self, game, mana={"R": 8})
        for source in (toll, trove):
            self.cast(game, "A", source)
            self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        self.assertNotIn(hidden.ref, json.dumps(game.packet("spectator", full=True)))
        for bad in ({}, {first.ref: "A"}, {first.ref: "C", other.ref: "D"}):
            self._reject(game, "B", {"action_id": "attack", "attackers": bad})
        self._act(game, "B", {"action_id": "attack", "attackers": {first.ref: "A", other.ref: "C"}})
        self.replay(game)
        for source in (toll, trove):
            engine.move_card(source.object_id, "graveyard", reason="Remove attack rule")
        problem = engine._attack_declaration_problem("B")
        self.assertFalse(problem.requirements)
        self.assertFalse(problem.conditional_attack_groups)

    def test_any_defender_requirement_has_its_own_exact_live_declaration(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.preflight import semantic_preflight
        from quorune.rules import opponent_must_attack_requirement as minimum

        self.assertTrue(self.db.path.samefile(resolve_pinned_card_db()))
        record = self.db.lookup("Seeker of Slaanesh", fuzzy=False)
        self.assertEqual("47af21d3-b43f-4101-81cf-ca44db1a2706", record.oracle_id)
        row, = semantic_preflight(self.db, DeckDefinition(record.name, [DeckEntry(record.name)], []))["cards"]
        self.assertEqual(("fully_playable", "trusted", True),
                         (row["status"], row["trust_level"], row["source_hash_match"]))
        ir = self.assert_shared_capability_required(record.oracle_id, "combat.declaration.typed_components")
        haste, static = ir.faces[0].nodes
        self.assertTrue(haste.exact)
        self.assertEqual("Haste", haste.text)
        self.assertEqual(record.oracle_text.splitlines()[1], record.oracle_text[static.span.start:static.span.end])
        self.assertEqual(minimum.ANY_DEFENDER_TEMPLATE, static.template_id)
        self.assertNotIn(minimum.CAPABILITY, static.capability_dependencies)
        for old, new in (("Each opponent", "Each player"), ("one creature", "two creatures"),
                         ("each combat", "this turn"), ("Allure of Slaanesh", "Unless you pay")):
            altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
            denied = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertFalse(any(n.template_id == static.template_id for n in denied.faces[0].nodes))
        game = self.session(7122210)
        source = self.add(game.engine, record.name, zone="hand")
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(record.oracle_id)
                    if p.event == minimum.EVENT)
        self.assertIn("combat.requirement.opponent_must_attack_any_defender.v1", program.coverage)
        for malformed in (replace(program, active_zone="graveyard"),
                          replace(program, provenance={**program.provenance, "template_id": minimum.TEMPLATE})):
            bound = bind_semantic_program_runtime(malformed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(bound["strict"], bound)

    def test_haste_allows_immediate_attack_but_controller_has_no_minimum(self):
        game = self.session(7122211)
        self.assertIs(game.engine.card_db, self.db)
        source = self.add(game.engine, "Seeker of Slaanesh", zone="hand")
        slow = self.add(game.engine, "Memnite", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, mana={"R": 4})
        self._reject(game, "A", {"action_id": "attack", "attackers": {source.ref: "C"}})
        for card in (slow, source):
            self.cast(game, "A", card)
            self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        self.assertEqual("A", game.state.active_player)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertTrue(ctx["allows_empty_attack"])
        self.assertEqual(0, ctx["declaration_constraints"]["maximum_requirements"])
        self._reject(game, "A", {"action_id": "attack", "attackers": {slow.ref: "C"}})
        self._act(game, "A", {"action_id": "attack", "attackers": {source.ref: "C"}})
        self.assertEqual({source.object_id}, set(game.state.combat.attackers))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        restored = self.replay(game, load=True)
        self.assertIs(restored.engine.card_db, self.db)

    def test_every_opponent_can_meet_the_minimum_with_one_legal_attacker(self):
        for index, seat in enumerate("BCD"):
            with self.subTest(seat=seat):
                game = self.session(7122212 + index)
                engine = game.engine
                source = self.add(engine, "Seeker of Slaanesh")
                source.tapped = True
                self.assert_closed(game, source)
                first = self.add(engine, "Grizzly Bears", seat=seat)
                other = self.add(engine, "Memnite", seat=seat)
                hidden = self.add(engine, "Island", zone="hand", ref="private-island")
                self.add(engine, "Propaganda", seat="A")
                target = "C" if seat == "B" else "B"
                if seat == "D":
                    walker = self.add(engine, "Jace Beleren", seat=target, ref="public-walker")
                    walker.counters["loyalty"] = 3
                    target = walker.ref
                game.state.config.semantic_policy = "trusted_only"
                self._ready_attackers(game, attacker_seat=seat, creatures=(first, other))
                packet = game.packet("pilot:" + seat, full=True)
                self.assertNotIn(hidden.ref, json.dumps(packet))
                self.assertNotIn(hidden.ref, json.dumps(game.packet("spectator", full=True)))
                ctx = packet["decision"]["ctx"]
                self.assertFalse(ctx["allows_empty_attack"])
                self.assertEqual(1, ctx["declaration_constraints"]["maximum_requirements"])
                command = {"action_id": "attack", "attackers": {first.ref: target}}
                self._reject(game, "A", command)
                for illegal in ({}, {first.ref: "A"}, {first.ref: seat}):
                    self._reject(game, seat, {"action_id": "attack", "attackers": illegal})
                self._act(game, seat, command)
                self.assertEqual({first.object_id}, set(game.state.combat.attackers))
                self.replay(game, load=True)

    def test_minimum_never_forces_payment_or_an_ineligible_creature(self):
        game = self.session(7122215)
        engine = game.engine
        source = self.add(engine, "Seeker of Slaanesh")
        self.assert_closed(game, source)
        ready = self.add(engine, "Grizzly Bears", seat="B")
        sick = self.add(engine, "Memnite", seat="B")
        sick.acquired_control_turn_count = game.state.players["B"].turns_begun
        tapped = self.add(engine, "Savannah Lions", seat="B")
        tapped.tapped = True
        for seat in "ACD":
            self.add(engine, "Propaganda", seat=seat, ref="tax-" + seat)
        for index in range(2):
            self.add(engine, "Plains", seat="B", ref=f"funds-{index}")
        self._ready_attackers(game, creatures=(ready, tapped))
        problem = engine._attack_declaration_problem("B")
        self.assertEqual({ready.ref}, set(problem.domains))
        self.assertTrue(problem.evaluate({}).legal)
        self.assertTrue(game.packet("pilot:B", full=True)["decision"]["ctx"]["allows_empty_attack"])
        for card in (sick, tapped):
            self._reject(game, "B", {"action_id": "attack", "attackers": {card.ref: "A"}})
        self._act(game, "B", {"action_id": "attack", "attackers": {}})
        self.replay(game, load=True)
        game.state.cards[ready.object_id].tapped = True
        self.assertFalse(engine._attack_declaration_problem("B").requirements)

    def test_minimum_rechecks_live_controller_and_coexists_with_directed_attack(self):
        game = self.session(7122216)
        engine = game.engine
        source = self.add(engine, "Seeker of Slaanesh")
        other = self.add(engine, "Trove of Temptation")
        body = self.add(engine, "Grizzly Bears", seat="B")
        self._ready_attackers(game, creatures=(body,))
        problem = engine._attack_declaration_problem("B")
        self.assertEqual(2, len(problem.requirements))
        self.assertFalse(problem.evaluate({body.ref: "C"}).legal)
        self.assertTrue(problem.evaluate({body.ref: "A"}).legal)
        self._reject(game, "B", {"action_id": "attack", "attackers": {body.ref: "C"}})
        self._act(game, "B", {"action_id": "attack", "attackers": {body.ref: "A"}})
        self.replay(game, load=True)
        engine.move_card(other.object_id, "graveyard", reason="End directed requirement")
        game.state.cards[body.object_id].tapped = False
        self.assertFalse(engine._attack_declaration_problem("B").evaluate({}).legal)
        self.assertTrue(engine._attack_declaration_problem("B").evaluate({body.ref: "C"}).legal)
        engine.change_control(source.object_id, "B")
        self.assertTrue(engine._attack_declaration_problem("B").evaluate({}).legal)
        engine.change_control(source.object_id, "A")
        self.assertFalse(engine._attack_declaration_problem("B").evaluate({}).legal)
        engine.move_card(source.object_id, "graveyard", reason="End opponent minimum")
        self.assertTrue(engine._attack_declaration_problem("B").evaluate({}).legal)


if __name__ == "__main__":
    unittest.main()
