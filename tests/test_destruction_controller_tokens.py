"""Committed destruction results for the spell controller or the former controllers."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from collections import Counter
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
from quorune.carddb import CardDatabase
from quorune.compiler import destruction_followup_templates
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import capability_covered_mechanics, load_default_capability_registry
from quorune.rules.destruction_result_model import (
    DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY, DESTRUCTION_RESULT_CAPABILITY,
    DESTRUCTION_RESULT_MECHANIC, DESTRUCTION_TOKEN_COUNTS_FIELD, DestructionFollowup,
)
from quorune.semantic_runtime.distributed_token_creation import _distributed_creators
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


MARCH = "March of Souls"
RAMPAGE = "Rampage of the Clans"
COLLECTIVE = "Join the Collective"
ORIGINALS = (MARCH, RAMPAGE)
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class DestructionControllerTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "pinned-ci-backfill-part-01-cards.json": {COLLECTIVE},
            "creature-destruction-token-size-cards.json": {
                "Drudge Skeletons", "Leyline of the Void", "Perilous Myr", "Raise the Alarm",
            },
            "activation-view-equivalence-cards.json": {"Ornithopter"},
            "attached-object-keyword-cards.json": {"Indestructibility"},
            "fixed-public-zone-move-cards.json": {"Liquimetal Coating"},
            "attached-destruction-set-cards.json": {
                "Darksteel Myr", "Grizzly Bears", "Rest in Peace", "Sol Ring", "Troll Ascetic",
            },
            "announced-target-cardinality-cards.json": {"Darksteel Citadel"},
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Growth", "Frost Lynx"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda", "Act of Treason"},
            "fixed-distributed-token-cards.json": {"Parallel Lives", "Anointed Procession"},
        }
        parts = [FIXTURES / "destruction-controller-tokens-cards.json"]
        for name, names in support.items():
            document = json.loads((FIXTURES / name).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}, name
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [ruling for ruling in document.get("rulings", ()) if ruling["oracle_id"] in ids]
            part = folder / name
            part.write_text(json.dumps(document), encoding="utf-8")
            parts.append(part)
        path = folder / "destruction-controller-tokens.sqlite3"
        build_fixture_database(parts, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Destruction controller tokens", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _lowered(self, name):
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        effect, = [effect for face in ir.faces for node in face.nodes for effect in node.effects]
        return record, ir, thaw_value(effect)

    @staticmethod
    def _tokens(game):
        return [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]

    def _assert_token_batch(self, game, counts, name):
        tokens = self._tokens(game)
        self.assertEqual(counts, Counter(card.controller for card in tokens))
        self.assertTrue(all(card.owner == card.controller and card.printed_name == name for card in tokens))
        self.assertEqual(1, len({card.zone_timestamp for card in tokens}))
        destruction, = [event for event in game.state.events if event.code == "effect.permanent.destroy_set"]
        starts = [event for event in game.state.events if event.code == "token.create"]
        self.assertTrue(starts)
        self.assertTrue(all(game.state.events.index(destruction) < game.state.events.index(entry) for entry in starts))
        return {entry.actor: entry.details["base_quantity"] for entry in starts}

    def test_versioned_scopes_and_runtime_creator_counts_are_closed(self):
        _, _, march = self._lowered(MARCH)
        _, _, rampage = self._lowered(RAMPAGE)
        first = DestructionFollowup.from_destruction_effect(march)
        second = DestructionFollowup.from_destruction_effect(rampage)
        self.assertTrue(first.uses_destroyed_controllers)
        self.assertTrue(second.uses_destroyed_controllers)
        self.assertEqual(2, first.schema_version)
        self.assertEqual(("creature",), first.scope.query.types_all)
        self.assertEqual(("artifact", "enchantment"), second.scope.query.types_any)
        self.assertIs(march["regeneration_prohibited"], True)
        self.assertNotIn("regeneration_prohibited", rampage)
        dependencies = typed_result_amount_runtime_dependencies(rampage)
        self.assertIn(DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY, dependencies)
        self.assertIn(DESTRUCTION_RESULT_MECHANIC, capability_covered_mechanics(dependencies))
        self.assertNotIn(DESTRUCTION_RESULT_CAPABILITY, dependencies)
        self.assertEqual((), first.from_committed_controllers(()).effects)
        prepared, = first.from_committed_controllers(("A", "B", "A")).effects
        self.assertEqual("create_distributed_tokens", prepared["op"])
        self.assertEqual({"A": 2, "B": 1}, dict(prepared[DESTRUCTION_TOKEN_COUNTS_FIELD]))
        self.assertEqual((("B", "A"), (1, 2)), _distributed_creators(prepared, "A", ("B", "C", "D", "A")))
        for bad in ({"B": True}, {"B": 0}, {"untied-seat": 1}, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _distributed_creators({**prepared, DESTRUCTION_TOKEN_COUNTS_FIELD: bad}, "A", ("A", "B"))
        for bad in (
            dict(rampage, set=march["set"]),
            dict(rampage, followup={**rampage["followup"], "schema_version": True}),
            dict(rampage, followup={**rampage["followup"], "effect": {
                "op": "draw", "player": "$controller", "count": 1, "private": True,
            }}),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                DestructionFollowup.from_destruction_effect(bad)

    def test_both_originals_bind_the_complete_program_and_legacy_quantity_retains_v1(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                card, ir, effect = self._lowered(name)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                program, = semantics.programs_for_oracle(card.oracle_id)
                self.assertIsNone(program.target_schema)
                self.assertIn(DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY, program.capability_dependencies)
                self.assertIn("permanent.destroy.fixed_set", program.capability_dependencies)
                self.assertEqual(DestructionFollowup.from_destruction_effect(effect),
                                 DestructionFollowup.from_destruction_effect(program.effects[0]))
        _, ir, effect = self._lowered("Fumigate")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        old = DestructionFollowup.from_destruction_effect(effect)
        self.assertEqual(effect["followup"], old.to_dict())
        self.assertEqual(1, old.schema_version)
        self.assertIn(DESTRUCTION_RESULT_CAPABILITY, old.capability_dependencies)
        self.assertEqual(3, old.from_committed_count(3).effects[0]["delta"])

    def test_paid_march_uses_the_last_controller_and_replays_unequal_token_replacements(self):
        game = self.session(6495210)
        march = self.add(game.engine, MARCH, zone="hand")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", seat="A")
        captured = self.add(game.engine, "Frost Lynx", seat="B")
        troll = self.add(game.engine, "Troll Ascetic", seat="B")
        preserve = self.add(game.engine, "Darksteel Myr", seat="C")
        lives = self.add(game.engine, "Parallel Lives", seat="B")
        procession = self.add(game.engine, "Anointed Procession", seat="B")
        private = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="controller-token-private")
        for card in (theft, troll, lives, procession):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 6, "R": 1, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "G": 1})
        self.checkpoint(game)

        self.cast(game, "A", theft, [captured.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A"), (game.state.cards[captured.object_id].owner,
                                     game.state.cards[captured.object_id].controller))
        self.cast(game, "A", march)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [action for action in actions if action["id"].startswith(f"activate:{troll.ref}:")]
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[troll.object_id].regeneration_shields)

        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (decision.kind, decision.actors))
        for card in (own, captured, troll):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[preserve.object_id].zone)
        self.assertEqual([], self._tokens(game))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        game = self.replay(game, load=True)
        self.assertEqual(["pilot:B"], game.pending_principals())
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertFalse(game.act("pilot:B", {**command, "replacement": "unissued"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        observed = []
        dispatch = game.engine._dispatch_semantic_event

        def observe(event, context, **fields):
            if event == "permanent.enter" and context.get("token"):
                observed.append(Counter(card.controller for card in self._tokens(game)))
            return dispatch(event, context, **fields)

        with patch.object(game.engine, "_dispatch_semantic_event", side_effect=observe):
            chosen = game.act("pilot:B", command)
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"A": 2, "B": 1}, self._assert_token_batch(game, {"A": 2, "B": 4}, "Spirit Token"))
        self.assertEqual([{"A": 2, "B": 4}] * 6, observed)
        for card in self._tokens(game):
            self.assertIn("flying", game.engine._combat_keywords(card))
        self.replay(game, load=True)

    def test_paid_rampage_counts_the_union_once_and_includes_destroyed_exiled_objects(self):
        game = self.session(6495220)
        rampage = self.add(game.engine, RAMPAGE, zone="hand")
        doubler = self.add(game.engine, "Parallel Lives", seat="A")
        redirect = self.add(game.engine, "Rest in Peace", seat="B")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        both = self.add(game.engine, "Hammer of Purphoros", seat="B")
        darksteel = self.add(game.engine, "Darksteel Citadel", seat="C")
        creature = self.add(game.engine, "Grizzly Bears", seat="D")
        for card in (doubler, redirect, both, darksteel):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "G": 1})

        self.cast(game, "A", rampage)
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        for card in (doubler, redirect, ring, both):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        for card in (darksteel, creature):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertEqual({"A": 1, "B": 3}, self._assert_token_batch(game, {"A": 1, "B": 3}, "Centaur Token"))
        for card in self._tokens(game):
            self.assertEqual((3, 3), tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness")))
        self.replay(game, load=True)

    def test_omitting_controller_tokens_restores_each_originals_material_spell_result(self):
        with patch.object(destruction_followup_templates, "_controller_token_followup", side_effect=ValueError):
            for name in ORIGINALS:
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(any("its controller creates" in residual.text for residual in ir.material_residuals))
                report, _ = register_card(self.db, self.registry, name)
                self.assertFalse(report["strict_capability_ready"], report)

    def test_genuine_controller_token_authority_withdrawal_keeps_the_legacy_whole_card(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        document = deepcopy(raw)
        next(row for row in document["capabilities"] if row["id"] == DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY).update(
            status="blocked", blockers=["Scoped committed-controller token withdrawal"])
        registry = build_verified_capability_registry(document, declaration_source=declarations, discovered_test_ids=known)
        closure = registry.closure((DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY,), profile=PROFILE)
        self.assertIn("status:" + DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY + ":blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        for name in ORIGINALS:
            report, _ = register_card(self.db, registry, name)
            self.assertFalse(report["strict_capability_ready"], report)
        legacy, _ = register_card(self.db, registry, "Fumigate")
        self.assertTrue(legacy["strict_capability_ready"], legacy["blockers"])


class CommittedDestructionQuantityTests(InheritedNativeFixture, unittest.TestCase):
    """Count a subset of destroyed objects once, using their pre-destruction types."""

    setUpClass = classmethod(DestructionControllerTokenTests.setUpClass.__func__)

    def _spell(self, game):
        game.state.config.semantic_policy = "trusted_only"
        return self.add(game.engine, COLLECTIVE, zone="hand")

    def _borg(self, game, count):
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(count, len(tokens))
        for card in tokens:
            self.assertEqual(("Borg Token", "A", "A"), (card.printed_name, card.owner, card.controller))
            definition = game.engine._copyable_characteristics(card)
            self.assertEqual("Token Artifact Creature — Borg", definition["type_line"])
            data = game.engine._effective_card_data(card)
            self.assertEqual("Artifact Creature — Borg", data["type_line"])
            self.assertFalse(data["colors"])
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(card.object_id, stat)
                                          for stat in ("power", "toughness")))
        return tokens

    def _check_collective_authorities(self, record, program):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())

        def bind(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=PROFILE)

        baseline = bind(program)
        self.assertTrue(baseline["strict"], baseline["blockers"])
        for owner, independent in (
            ("permanent.destroy.fixed_set", "Raise the Alarm"),
            (DESTRUCTION_RESULT_CAPABILITY, "Raise the Alarm"),
            ("token.creation.fixed_definition", "Fumigate"),
        ):
            with self.subTest(withdrawn=owner):
                self.assertIn(owner, program.capability_dependencies)
                self.assertIn(owner, baseline["required_registered_capabilities"])

                # Recompute the genuine remaining closure. Even a reachable
                # transitive permission cannot stand in for a direct one.
                remaining = [cap for cap in program.capability_dependencies if cap != owner]
                detached = replace(program, capability_dependencies=remaining,
                                   capability_closure=self.registry.closure(remaining, profile=PROFILE).to_dict())
                denial = bind(detached)
                self.assertFalse(denial["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, denial["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", denial["blockers"])

                # Independently withdraw one registry row with a freshly
                # validated index and a spell that can still bind without it.
                document = deepcopy(raw)
                row = next(r for r in document["capabilities"] if r["id"] == owner)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withheld destruction follow-up dependency"])
                withdrawn = build_verified_capability_registry(
                    document, declaration_source=declarations, discovered_test_ids=known,
                )
                closure = withdrawn.closure((owner,), profile=PROFILE)
                blocker = "status:" + owner + ":blocked"
                self.assertIn(blocker, closure.blockers)
                self.assertFalse(any("unverified" in reason for reason in closure.blockers))
                residual = compile_oracle_card(record, capability_registry=withdrawn, capability_profile=PROFILE)
                self.assertNotEqual("exact", residual.status)
                reasons = [b for r in residual.material_residuals for b in r.blockers]
                self.assertTrue({blocker, "capability:" + blocker}.intersection(reasons), reasons)
                self.assertFalse(any("unverified" in reason for reason in reasons), reasons)
                refused, _ = register_card(self.db, withdrawn, COLLECTIVE)
                self.assertFalse(refused["strict_capability_ready"])
                sibling, _ = register_card(self.db, withdrawn, independent)
                self.assertTrue(sibling["strict_capability_ready"], sibling["blockers"])
                self.assertEqual(baseline, bind(program))

        restored, _ = register_card(self.db, self.registry, COLLECTIVE)
        self.assertTrue(restored["strict_capability_ready"], restored["blockers"])


    def test_collective_original(self):
        record = self.db.lookup(COLLECTIVE, fuzzy=False)
        self.assertEqual("b1a6d794-0e48-4bbe-b3a3-d9957ed1bfbf", record.oracle_id)
        self.assertEqual(2, len(self.db.rulings(record)))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
        self.assertEqual("destroy-fixed-set-result-v1", node.template_id)
        report, semantics = register_card(self.db, self.registry, COLLECTIVE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertIsNone(program.target_schema)
        self._check_collective_authorities(record, program)
        effect, = program.effects
        self.assertEqual("destroy_all", effect["op"])
        self.assertEqual(("creature",), tuple(effect["set"]["query"]["types_all"]))
        self.assertFalse(effect["set"]["query"].get("excluded_types"))
        result = DestructionFollowup.from_destruction_effect(effect)
        self.assertEqual(("creature",), result.scope.query.types_all)
        self.assertEqual(("artifact",), result.scope.query.excluded_types)
        self.assertEqual("Token Artifact Creature — Borg", result.effect["characteristics"]["type_line"])
        self.assertFalse(result.uses_destroyed_controllers or result.uses_sized_token)
        self.assertEqual((), result.from_committed_count(0).effects)
        self.assertEqual(3, result.from_committed_count(3).effects[0]["quantity"])
        tapped = {**result.to_dict(), "effect": {**result.effect, "tapped": True}}
        for invalid in (dict(effect, set=result.scope.to_dict()), dict(effect, regeneration_prohibited=True),
                        dict(effect, followup=tapped)):
            with self.assertRaises(ValueError):
                DestructionFollowup.from_destruction_effect(invalid)
        for old, new in (("all creatures", "all creatures you control"),
                         ("nonartifact creatures", "nontoken creatures"),
                         ("destroyed this way", "that died this way"), ("this way.", "this way. Rewrite history.")):
            with self.subTest(unsupported=new):
                other = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    other, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)

    def test_collective_sweep(self):
        game = self.session(70172301)
        spell = self._spell(game)
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        stolen = self.add(game.engine, "Frost Lynx", seat="B")
        changed = self.add(game.engine, "Grizzly Bears", seat="C", ref="changed")
        other = self.add(game.engine, "Grizzly Bears", seat="D", ref="other")
        artifact = self.add(game.engine, "Ornithopter", seat="B")
        coating = self.add(game.engine, "Liquimetal Coating", seat="B")
        land = self.add(game.engine, "Generic Bound Plains", seat="C")
        scenario.prepare_checkpoint(self, game, spell, theft, coating, mana={"C": 7, "W": 2, "R": 1})
        self.cast_for(game, "A", theft, [stolen.ref], reserve={"W": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[stolen.object_id].controller)
        action = self.action(game, "A", spell)["id"]
        for forged in ({"targets": [own.ref]}, {"x": -1}):
            command = {"action_id": action, "pay": "auto", **forged}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

        # The generic cast request accepts a nonnegative X. Its value cannot
        # determine how many nonartifact creatures this spell destroys.
        before_cast = authoritative_state_hash(game.state)
        submitted = self.replay(game, load=True)
        command = {"action_id": action, "pay": "auto", "x": 1}
        assert_rejected_action_preserves_state_hash(self, submitted, "pilot:B", command)
        scenario.accepted_action(self, submitted.act, "pilot:A", command)
        self.assertFalse(submitted.state.stack[-1].targets)
        self.assertFalse(any(submitted.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(submitted))
        # No Coating response in this branch. Four of the five victims are nonartifacts.
        destroyed, = [event for event in submitted.state.events if event.code == "effect.permanent.destroy_set"]
        self.assertEqual(5, destroyed.details["destroyed_count"])
        self._borg(submitted, 4)
        self.replay(submitted)
        self.assertEqual(before_cast, authoritative_state_hash(game.state))

        self.cast_for(game, "A", spell)
        self.assertFalse(game.state.stack[-1].targets)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row["id"] for row in actions if row["id"].startswith(f"activate:{coating.ref}:")]
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": ability, "targets": [changed.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertIn("artifact", game.engine._effective_type_parts(game.state.cards[changed.object_id])[0])
        # Resolve the same issued sweep twice. Remove only the follow-up
        # snapshot's artifact exclusion, leaving destruction and the committed
        # intersection, token definition and replacement system intact.
        from quorune import destruction_sets
        from quorune.rules.destruction_result_model import NONARTIFACT_CREATURES_SCOPE

        snapshot = destruction_sets.snapshot_destruction_set
        omitted = []

        def without_artifact_exclusion(query, *, spec, **kwargs):
            if spec != NONARTIFACT_CREATURES_SCOPE:
                return snapshot(query, spec=spec, **kwargs)
            unrestricted = replace(spec, query=replace(spec.query, excluded_types=()))
            candidates = snapshot(query, spec=unrestricted, **kwargs)
            omitted.append({row.object_id for row in candidates.permanents})
            return candidates

        before = authoritative_state_hash(game.state)
        mutant = self.replay(game, load=True)
        with patch.object(destruction_sets, "snapshot_destruction_set", without_artifact_exclusion):
            self.assertIsNone(self.resolve(mutant))
        self.assertIs(snapshot, destruction_sets.snapshot_destruction_set)
        victims = (own, stolen, changed, other, artifact)
        self.assertTrue(omitted)
        for candidates in omitted:
            self.assertEqual({card.object_id for card in victims}, candidates)
        self.assertTrue(all(mutant.state.cards[card.object_id].zone == "graveyard" for card in victims))
        mutation, = [event for event in mutant.state.events if event.code == "effect.permanent.destroy_set"]
        self.assertEqual(5, mutation.details["destroyed_count"])
        self._borg(mutant, 5)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # With the real filter restored, the printed artifact and the
        # creature turned into an artifact still die and produce no tokens.
        self.assertIsNone(self.resolve(game))
        for victim in victims:
            self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertIn(stolen.object_id, game.state.players["B"].zones["graveyard"])
        for permanent in (coating, land):
            self.assertEqual("battlefield", game.state.cards[permanent.object_id].zone)
        destruction, = [event for event in game.state.events if event.code == "effect.permanent.destroy_set"]
        self.assertEqual(5, destruction.details["destroyed_count"])
        self._borg(game, 3)
        self.replay(game)

    def test_collective_replacements(self):
        game = self.session(70172302)
        spell = self._spell(game)
        skeletons = self.add(game.engine, "Drudge Skeletons", seat="B")
        victim = self.add(game.engine, "Grizzly Bears", seat="C")
        rest = self.add(game.engine, "Rest in Peace")
        leyline = self.add(game.engine, "Leyline of the Void", seat="B")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="collective-private")

        def check_views(current):
            self.assertEqual(["pilot:C"], current.pending_principals())
            self.assertIn(private.ref, json.dumps(current.packet("pilot:C", full=True)))
            for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                packet = current.packet(principal, full=True)
                self.assertIsNone(packet["decision"])
                self.assertNotIn(private.ref, json.dumps(packet))

        game.state.players["B"].mana_pool["B"] = 1
        scenario.prepare_checkpoint(self, game, spell, skeletons, rest, leyline, mana={"C": 5, "W": 2})
        self.cast_for(game, "A", spell)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row["id"] for row in actions if row["id"].startswith(f"activate:{skeletons.ref}:")]
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": ability, "pay": "auto"})
        self.resolve_top(game)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertEqual(1, game.state.cards[skeletons.object_id].regeneration_shields)
        self._borg(game, 0)
        check_views(game)
        game = self.replay(game, load=True)
        check_views(game)
        options = game.packet("pilot:C", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", {**command, "replacement": "unknown"})
        scenario.accepted_action(self, game.act, "pilot:C", command)
        if pending := self.resolve(game):
            self.assertEqual("replacement.order", pending.kind)
            actor, = game.pending_principals()
            options = game.packet(actor, full=True)["decision"]["ctx"]["options"]
            scenario.accepted_action(self, game.act, actor, {"action_id": "choose", "replacement": options[0]["id"]})
            self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[victim.object_id].zone)
        survivor = game.state.cards[skeletons.object_id]
        self.assertEqual(("battlefield", 0), (survivor.zone, survivor.regeneration_shields))
        self._borg(game, 1)
        for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game)

    def test_collective_tokens(self):
        game = self.session(70172303)
        spell = self._spell(game)
        alarm = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        lives = self.add(game.engine, "Parallel Lives")
        death = self.add(game.engine, "Perilous Myr")
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        scenario.prepare_checkpoint(self, game, spell, alarm, lives, death, mana={"C": 5, "W": 2})
        self.cast_for(game, "A", spell)
        self.cast_for(game, "B", alarm)
        self.resolve_top(game)
        soldiers = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(["B", "B"], [card.controller for card in soldiers])
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "semantic.target")
        self.assertEqual("graveyard", game.state.cards[death.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "outside" for card in soldiers))
        # The original Soldiers counted, the Myr did not. Creation doubled before the Myr's trigger.
        tokens = self._borg(game, 4)
        game = self.replay(game, load=True)
        self.target(game, "A", [tokens[0].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("outside", game.state.cards[tokens[0].object_id].zone)
        self._borg(game, 3)
        self.replay(game)

    def test_collective_none(self):
        game = self.session(70172304)
        spell = self._spell(game)
        aura = self.add(game.engine, "Indestructibility", zone="hand")
        protected = self.add(game.engine, "Grizzly Bears")
        shielded = self.add(game.engine, "Grizzly Bears", seat="B", ref="shielded")
        shielded.counters["shield"] = 1
        artifact = self.add(game.engine, "Ornithopter", seat="C")
        scenario.prepare_checkpoint(self, game, spell, aura, mana={"C": 8, "W": 3})
        self.cast_for(game, "A", aura, [protected.ref], reserve={"W": 2})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        for survivor in (protected, shielded):
            self.assertEqual("battlefield", game.state.cards[survivor.object_id].zone)
        self.assertFalse(game.state.cards[shielded.object_id].counters.get("shield"))
        self._borg(game, 0)
        self.assertFalse(any(event.code == "token.create" for event in game.state.events))
        self.replay(game)


if __name__ == "__main__":
    unittest.main()
