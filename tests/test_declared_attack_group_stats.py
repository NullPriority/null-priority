"""A declared group remains sealed as participants leave combat or the battlefield."""

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import ROOT
from capability_registry_support import registry_without_cap
from native_database_fixture import finish_native_database
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import declared_attack_stats as stats
from scripts.build_test_database import build_fixture_database, export_fixture
from scripts.compact_ci_dependencies import read_card_fixture
from test_controller_creature_keyword_absence import register_card
import unittest

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import bound_native_database_setup


class DeclaredAttackGroupStatsTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="declared-attack-group-stats.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "declared-attack-group-stats-cards.json",
        ),
        deck_name="Declared group stats",
    )

    def test_champions_keeps_the_declared_cohort_across_removal_and_zone_change(self):
        for declared in (7, 8):
            with self.subTest(declared=declared):
                game = self.session(60367810 + declared)
                source = self.add(game.engine, "Champions from Beyond")
                cohort = [self.add(game.engine, "Grizzly Bears", ref=f"party-{index}") for index in range(declared)]
                for card in cohort:
                    card.acquired_control_turn_count = -1
                idle = self.add(game.engine, "Grizzly Bears", ref="idle-bear")
                bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
                labyrinth = self.add(game.engine, "Labyrinth of Skophos", seat="B")
                self.add(game.engine, "Island", seat="B")
                for index in range(4):
                    self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"labyrinth-payment-{index}")
                for card in (source, labyrinth, bounce):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game)
                hand = len(game.state.players["A"].zones["hand"])
                self.attack(game, [(card, "BCD"[index % 3]) for index, card in enumerate(cohort)])
                self.assertEqual(1 if declared == 7 else 2, self.trigger_count(game, source))
                self.cast_for(game, "B", bounce, [cohort[0].ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[cohort[0].object_id].zone)
                self.priority(game, "B")
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in options if row["id"].startswith(f"activate:{labyrinth.ref}:")
                           and "target_schema" in row)
                result = game.act("pilot:B", {"action_id": action["id"], "targets": [cohort[1].ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                self.assertNotIn(cohort[1].object_id, game.state.combat.attackers)
                self.assertEqual("battlefield", game.state.cards[cohort[1].object_id].zone)

                game = self.replay(game, load=True)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose",
                                             "cards": {"top": schema["legal_refs"], "bottom": []}})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
                expected = 2 if declared == 7 else 6
                for card in cohort[1:]:
                    self.assertEqual((expected, expected), tuple(
                        game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")
                    ))
                self.assertEqual(2, game.engine._numeric_stat(idle.object_id, "power"))
                self.replay(game, load=True)


class HigherLifeAttackTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Namor, Atlantean King"

    def setUp(self):
        self.use_selected_catalog()

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        subset = directory / "attackers.json"
        extra = {
            cls.name: "pinned-ci-backfill-part-01-cards.json",
            "Lightning Bolt": "activation-restriction-material-cards.json",
            "Forest": "ability-label-composition-cards.json",
            "Labyrinth of Skophos": "combat-removal-cards.json",
        }
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if pinned:
            export_fixture(Path(pinned), subset, deck_paths=[], extra_names=list(extra))
        else:
            rows = {"schema_version": 1, "cards": [], "rulings": []}
            for name, filename in extra.items():
                data = read_card_fixture(fixtures / filename)
                row, = (c for c in data["cards"] if c["name"] == name)
                rows["cards"].append(row)
                rows["rulings"].extend(r for r in data.get("rulings", ()) if r["oracle_id"] == row["oracle_id"])
            subset.write_text(json.dumps(rows), encoding="utf-8")
        path = directory / "attackers.sqlite3"
        build_fixture_database([fixtures / "declared-attacker-controller-life-cards.json", subset], path)
        finish_native_database(cls, path, deck_name="Direct player attacks")

    def _source(self, game):
        card = self.add(game.engine, self.name)
        card.acquired_control_turn_count = -1
        self.assert_closed(game, card)
        return card

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def _ready(self, game):
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)

    def test_other_attackers_profile_denials(self):
        self.assert_review_trigger_scope(self.name, {
            "front:n3": "trigger.attack_player_more_life.other_attackers_same_player_plus2_0.at_resolution",
        })

    def test_full_source_and_exact_higher_life_scope(self):
        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("171a0a09-4aee-466c-aebd-3b0d4c1f51b4", card.oracle_id)
        self.assertEqual(("{1}{W}{U}", "Legendary Creature — Mutant Merfolk Noble", "2", "2"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertFalse(self.db.rulings(card))
        lines = [
            "Flying",
            "Whenever you cast a noncreature spell, create a 1/1 blue Merfolk creature token.",
            "Whenever Namor attacks a player who has more life than you, other creatures you control "
            "attacking that player get +2/+0 until end of turn.",
        ]
        self.assertEqual("\n".join(lines), card.oracle_text)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(lines, [card.oracle_text[n.span.start:n.span.end] for n in nodes])
        self.assertTrue(all(n.lowerable for n in nodes))
        self.assertEqual(stats.OTHER_ATTACKERS_TEMPLATE, nodes[-1].template_id)
        bound, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "creature.attacks")
        self.assertEqual(stats.other_attackers_instruction(), dict(program.effects[0]))
        self.assertNotIn("intervening_condition", program.coverage)
        for old, new in (("more life", "less life"), ("that player", "another player"),
                         ("Namor attacks", "another creature attacks"), ("+2/+0", "+3/+0")):
            with self.subTest(change=new):
                altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertTrue(compile_oracle_card(altered, capability_registry=self.registry,
                                                    capability_profile="commander_review").material_residuals)
        effect = stats.other_attackers_instruction()
        for altered in (replace(program, effects=({**effect, "power": 3},)),
                        replace(program, effects=({**effect, "toughness": False},)),
                        replace(program, effects=({**effect, "extra": 1},)),
                        replace(program, event_condition=program.event_condition["all"][0]),
                        replace(program, coverage=(*program.coverage, "intervening_condition")),
                        replace(program, event="creature.unblocked")):
            self.assertFalse(bind_semantic_program_runtime(
                altered, capability_registry=self.registry, profile="commander_review")["strict"])
        cap = stats.OTHER_ATTACKERS_CAPABILITY
        denied = registry_without_cap(ROOT / "quorune/rules/capability-registry.json", cap)
        ir = compile_oracle_card(card, capability_registry=denied, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(all(n.lowerable for n in ir.faces[0].nodes[:2]))
        deps = tuple(d for d in program.capability_dependencies if d != cap)
        omitted = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        rejected = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + cap, rejected["blockers"])

    def test_cast_trigger_token_flying_and_private_hand(self):
        game = self.session(508611201)
        source = self._source(game)
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        hidden = self.add(game.engine, "Unsummon", zone="hand", seat="C", ref="private-response")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand", ref="own-bolt")
        foe = self.add(game.engine, "Lightning Bolt", zone="hand", seat="B", ref="their-bolt")
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="ground")
        other = self.add(game.engine, "Grizzly Bears", ref="ground-attacker")
        other.acquired_control_turn_count = -1
        for name, seat, ref in (("Forest", "A", "green"), ("Plains", "A", "generic"),
                                ("Mountain", "A", "red-a"), ("Mountain", "B", "red-b")):
            self.add(game.engine, name, seat=seat, ref=ref)
        self._ready(game)
        self.cast_for(game, "A", bear, reserve={"R": 1})
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.cast_for(game, "A", bolt, ["D"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "B", foe, ["D"])
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
        effective = game.engine._effective_card_data(token)
        self.assertEqual(("A", (1, 1), ["U"]), (token.controller, self._stats(game, token), effective["colors"]))
        self.assertIn("Merfolk", effective["type_line"])
        self.assertIn("Creature", effective["type_line"])
        self.assertEqual(37, game.state.players["D"].life)
        self.resolve_top(game)
        self.assertEqual(34, game.state.players["D"].life)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, [(source, "B"), (other, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        offer = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertIn(other.ref, offer[ground.ref])
        self.assertNotIn(source.ref, offer[ground.ref])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id":"block", "blocks":{ground.ref:source.ref}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for seat in "ABD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_direct_player_life_threshold_and_current_membership(self):
        for index, (life, destination) in enumerate(((39, "B"), (40, "B"), (41, "walker"),
                                                   (41, "battle"), (41, "B"))):
            with self.subTest(life=life, destination=destination):
                game = self.session(508611210 + index)
                source = self._source(game)
                game.state.players["B"].life = life
                walker = self.add(game.engine, "Jace Beleren", seat="B")
                walker.counters["loyalty"] = 4
                battle = self.add(game.engine, "Invasion of Zendikar", seat="C")
                battle.counters["defense"], battle.battle_protector = 4, "B"
                group = [self.add(game.engine, "Grizzly Bears", ref=f"attacker-{i}") for i in range(5)]
                for card in group:
                    card.acquired_control_turn_count = -1
                triggers = life > 40 and destination == "B"
                if triggers:
                    hidden = self.add(game.engine, "Unsummon", zone="hand", seat="C", ref="private-namor-hand")

                    def assert_private(session):
                        self.assertIn(hidden.ref, json.dumps(session.packet("pilot:C", full=True)))
                        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                            self.assertNotIn(hidden.ref, json.dumps(session.packet(viewer, full=True)))

                burn = self.add(game.engine, "Lightning Bolt", zone="hand", seat="C")
                self.add(game.engine, "Mountain", seat="C")
                self._ready(game)
                receiver = {"B": "B", "walker": walker.ref, "battle": battle.ref}[destination]
                self.attack(game, [(source, receiver), (group[0], "B"), (group[1], "C"),
                                   (group[2], walker.ref), (group[3], battle.ref)])
                self.assertEqual(int(triggers), self.trigger_count(game, source))
                if triggers:
                    assert_private(game)
                    self.cast_for(game, "C", burn, ["B"])
                    self.resolve_top(game)
                    self.assertEqual(38, game.state.players["B"].life)
                    game = self.replay(game, load=True)
                    assert_private(game)
                    self.resolve_top(game)
                    assert_private(game)
                self.assertEqual((2, 2), self._stats(game, source))
                self.assertEqual((4 if triggers else 2, 2), self._stats(game, group[0]))
                self.assertTrue(all(self._stats(game, other) == (2, 2) for other in group[1:]))
                restored = self.replay(game, load=True)
                if triggers:
                    assert_private(restored)

    def test_attacking_tokens_are_selected_only_at_resolution(self):
        for first in ("grant", "tokens"):
            with self.subTest(first=first):
                game = self.session(508611230 + int(first == "grant"))
                source = self._source(game)
                maker = self.add(game.engine, "Adeline, Resplendent Cathar")
                self.assert_closed(game, maker)
                game.state.players["B"].life = 41
                self._ready(game)
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "attack", "attackers": {source.ref: "B"},
                })
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                triggers = {item.source_object_id: item.ref for batch in game.state.pending_trigger_batches
                            for item in batch.items}
                self.assertEqual({source.object_id, maker.object_id}, set(triggers))
                order = [triggers[source.object_id], triggers[maker.object_id]]
                if first == "grant":
                    order.reverse()
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": order})
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                tokens = {target: game.state.cards[oid] for oid, target in game.state.combat.attackers.items()
                          if game.state.cards[oid].is_token}
                self.assertEqual({"B", "C", "D"}, set(tokens))
                self.assertEqual((3 if first == "tokens" else 1, 1), self._stats(game, tokens["B"]))
                for seat in "CD":
                    self.assertEqual((1, 1), self._stats(game, tokens[seat]))
                self.assertEqual((2, 2), self._stats(game, source))
                self.replay(game, load=True)

    def _response_witness(self):
        game = self.session(508611220)
        source = self._source(game)
        game.state.players["B"].life = 41
        first = self.add(game.engine, "Grizzly Bears", ref="attacking")
        removed = self.add(game.engine, "Grizzly Bears", ref="removed")
        for card in (first, removed):
            card.acquired_control_turn_count = -1
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="C")
        self.add(game.engine, "Island", seat="C")
        labyrinth = self.add(game.engine, "Labyrinth of Skophos", seat="B")
        for i in range(4):
            self.add(game.engine, "Plains", seat="B", ref=f"pay-{i}")
        self._ready(game)
        self.attack(game, [(source,"B"), (first,"B"), (removed,"B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in actions if row["id"].startswith("activate:" + labyrinth.ref + ":")
                    and "target_schema" in row)
        command = {"action_id":ability["id"], "targets":[removed.ref], "pay":"auto"}
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.resolve_top(game)
        self.assertNotIn(removed.object_id, game.state.combat.attackers)
        self.cast_for(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((4, 2), self._stats(game, first), "remaining attacker gets the resolved grant")
        self.assertEqual((2, 2), self._stats(game, removed))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual((2, 2), self._stats(game, first))
        self.replay(game, load=True)

    def test_source_departure_removal_from_combat_and_cleanup(self):
        self._response_witness()

    def test_omitted_other_attackers_mutant_is_killed(self):
        with patch.object(stats, "_other_attackers", return_value=()):
            with self.assertRaisesRegex(AssertionError, "remaining attacker gets the resolved grant"):
                self._response_witness()

    def test_other_attackers_verified_dependency_withdrawals(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        profile = "commander_review"
        card = self.db.lookup(self.name, fuzzy=False)
        bound, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.ability_id == "trigger:front:n3")
        expected = {
            stats.OTHER_ATTACKERS_CAPABILITY, "trigger.event.normalized_self_attack",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
        }
        self.assertEqual(expected, set(program.capability_dependencies))
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for owner in sorted(expected):
            with self.subTest(owner=owner):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row, = (r for r in raw["capabilities"] if r["id"] == owner)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Higher-life attack dependency withdrawn"])
                denied = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=known)
                ir = compile_oracle_card(card, capability_registry=denied, capability_profile=profile)
                attack, = (node for node in ir.faces[0].nodes if node.node_id == "front:n3")
                self.assertFalse(attack.exact)
                blockers = {b for r in ir.material_residuals if r.residual_id in attack.residual_ids
                            for b in r.blockers}
                self.assertIn("capability:status:" + owner + ":blocked", blockers)
                self.assertFalse(any("unverified" in b for b in blockers))
                deps = tuple(d for d in program.capability_dependencies if d != owner)
                stripped = replace(program, capability_dependencies=deps,
                                   capability_closure=self.registry.closure(deps, profile=profile).to_dict())
                result = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
                self.assertFalse(result["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, result["blockers"])
