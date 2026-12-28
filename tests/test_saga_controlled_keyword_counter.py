"""Ordinary token creation followed by a nontargeted vigilance counter."""

import scenario_protocol_fixture as scenario
import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from common import ROOT
from native_database_fixture import finish_bound_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.rules import saga_chapter_grants as grants
from scripts.build_test_database import build_fixture_database, export_fixture
from scripts.compact_ci_dependencies import read_card_fixture
from test_controller_creature_keyword_absence import register_card
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.permanent_resolution_choices import permanent_resolution_choice_capabilities
from quorune.replacement.immutable import thaw_value


class SagaControlledKeywordCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        parts = [fixtures / name for name in (
            "bound-effect-program-cards.json", "reflexive-payment-cards.json",
            "power-toughness-switch-cards.json", "saga-controlled-keyword-counter-cards.json",
        )]
        for filename, name in (("pinned-ci-backfill-part-01-cards.json", "Age of Ultron"),
                               ("additional-continuous-carriers-cards.json", "Ornithopter"),
                               ("event-player-subject-cards.json", "Generic Event Subject Control")):
            path = folder / filename
            pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
            if name == "Age of Ultron" and pinned:
                export_fixture(Path(pinned), path, deck_paths=[], extra_names=[name])
            else:
                data = read_card_fixture(fixtures / filename)
                row, = (card for card in data["cards"] if card["name"] == name)
                data["cards"] = [row]
                data["rulings"] = [r for r in data["rulings"] if r["oracle_id"] == row["oracle_id"]]
                path.write_text(json.dumps(data), encoding="utf-8")
            parts.append(path)
        db = folder / "saga-controlled-keyword.sqlite3"
        build_fixture_database(parts, db)
        finish_bound_native_database(cls, db, deck_name="Saga counter choice")

    def test_artifact_cohort_current_choice_owner(self):
        from runtime_assertion_support import assert_current_choice_owner

        assert_current_choice_owner(
            self, "Age of Ultron", "trigger:front:n4", "grant_saga_creature_cohort",
            "choice.saga.creature-cohort.v1", ("saga.result.controlled_creature_grant",),
        )
        from quorune.card_programs.runtime_requirements import needs_live_choice_binding

        self.assertFalse(needs_live_choice_binding(grants.saga_cohort_instruction()))

    def test_per_opponent_chapters_require_the_printed_token_and_ordered_cohort(self):
        card = self.db.lookup("Age of Ultron", fuzzy=False)
        self.assertEqual("51042581-4add-4487-a1b6-85446539b975", card.oracle_id)
        self.assertEqual([], self.db.rulings(card))
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        bound, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        programs = {p.event: p for p in registry.programs_for_oracle(card.oracle_id)}
        first, second, third = (programs[f"saga.chapter.{n}"] for n in (1, 2, 3))
        self.assertIn("target.set.one_per_player", first.capability_dependencies)
        self.assertIn("quantity_expression.public_player_count", second.capability_dependencies)
        self.assertIsNone(second.target_schema)
        self.assertIsNone(third.target_schema)
        self.assertEqual(grants.OPPONENT_TOKEN_TEMPLATE, second.provenance["template_id"])
        self.assertEqual(grants.COHORT_OPERATION, third.effects[0]["op"])
        self.assertEqual(2, third.effects[0]["schema_version"])
        self.assertEqual(["Deathtouch"], thaw_value(third.effects[0]["keywords"]))
        self.assertEqual({"+1/+1": 1}, third.effects[0]["counter"])
        for program, changes in (
            (second, {"quantity": 1}), (second, {"controller": "$target.0"}),
            (third, {"keywords": ["Trample"]}), (third, {"counter": {"+1/+1": True}}),
            (third, {"query": grants.saga_cohort_instruction()["query"]}),
        ):
            with self.subTest(changes=changes):
                changed = replace(program, effects=({**program.effects[0], **changes},))
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)
        # A different query or second instruction may have its own generic
        # lowering. Neither may inherit this chapter's captured recipients.
        for chapter, old, new in (
            (2, "For each opponent, you create", "For each creature, you create"),
            (3, "each of them", "each attacking creature"),
        ):
            with self.subTest(chapter=chapter, replacement=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual(card.oracle_text, changed.oracle_text)
                other = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
                altered, = (node for node in other.faces[0].nodes if node.node_id == f"front:n{chapter}")
                self.assertNotIn(grants.ARTIFACT_CHAPTER_CAPABILITY, altered.capability_dependencies)
                self.assertNotEqual(grants.OPPONENT_TOKEN_TEMPLATE, altered.template_id)
                self.assertFalse(any(effect.get("op") == grants.COHORT_OPERATION for effect in altered.effects))
                self.assertNotEqual(thaw_value(programs[f"saga.chapter.{chapter}"].effects), thaw_value(altered.effects))

        # An unrepresented trailing action must still block the whole card.
        malformed = replace(card, oracle_text=card.oracle_text + " Rewrite history.")
        rejected = compile_oracle_card(malformed, capability_registry=self.registry, capability_profile="commander_review")
        self.assertTrue(rejected.material_residuals)

    def test_artifact_chapter_withdrawal_and_compiler_omission(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_saga_chapter_grants import cohort_record

        card = self.db.lookup("Age of Ultron", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        bound, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        programs = {p.event: p for p in registry.programs_for_oracle(card.oracle_id)}
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for chapter, owner in ((2, grants.ARTIFACT_CHAPTER_CAPABILITY),
                               (2, "quantity_expression.public_player_count"),
                               (3, "combat.damage.assignment.deathtouch")):
            with self.subTest(owner=owner):
                program = programs[f"saga.chapter.{chapter}"]
                self.assertIn(owner, program.capability_dependencies)
                retained = tuple(key for key in program.capability_dependencies if key != owner)
                omitted = replace(program, capability_dependencies=retained,
                                  capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
                result = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, result["blockers"])

                changed = deepcopy(raw)
                row, = (entry for entry in changed["capabilities"] if entry["id"] == owner)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withdraw the artifact chapter dependency"])
                denied = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=known)
                refused = compile_oracle_card(card, capability_registry=denied, capability_profile="commander_review")
                failures = {b for r in refused.material_residuals for b in r.blockers}
                self.assertIn(f"capability:status:{owner}:blocked", failures)
                self.assertFalse(any("unverified" in blocker for blocker in failures))
                if owner == grants.ARTIFACT_CHAPTER_CAPABILITY:
                    song, _ = cohort_record()
                    previous = compile_oracle_card(song, capability_registry=denied, capability_profile="commander_review")
                    self.assertEqual("exact", previous.status, previous.material_residuals)

        with patch("quorune.compiler.saga_chapter_grants.saga_chapter_grant", return_value=None):
            omitted = compile_oracle_card(card, **options)
            self.assertFalse(any(effect.get("op") == grants.COHORT_OPERATION
                                 for node in omitted.faces[0].nodes for effect in node.effects))

    def test_artifact_grant_precedes_the_same_creatures_counter_batch(self):
        from types import SimpleNamespace
        from quorune.semantic_runtime.context import SemanticSourceContext
        from quorune.semantic_runtime.intents import DomainEffectIntent, PlaceCountersIntent
        from test_saga_chapter_grants import creature_row

        rows = [replace(creature_row(f"body-{n}"), types=("artifact", "creature")) for n in range(5)]
        rows += [creature_row("plain"), replace(creature_row("rock"), types=("artifact",))]
        source = SemanticSourceContext("chapter", "saga", "saga@1", "saga")
        query = SimpleNamespace(active_seats=("A", "B"), objects=lambda **kwargs: rows, resolution_source=source)
        context = SimpleNamespace(actor="A", stack_controller="A", stack_ref="chapter", query=query,
                                  stack_label="Chapter III", source_ref="saga")
        effect = grants.artifact_creature_grant_instruction("A")
        plan = grants.SagaCreatureCohortHandler().prepare(effect, context)
        grant, placement = plan.preparation_intents
        self.assertIsInstance(grant, DomainEffectIntent)
        self.assertIsInstance(placement, PlaceCountersIntent)
        self.assertEqual(tuple(f"body-{i}" for i in range(5)), placement.object_refs)
        self.assertEqual([f"body-{i}@1" for i in range(5)],
                         [row["logical_object_id"] for row in grant.effect[grants.COHORT_FIELD]["identities"]])
        self.assertFalse(plan.auto_continue.prepend_effects)

    def test_per_opponent_destruction_rechecks_each_original_controller(self):
        game = self.session(714608112)
        saga = self.add(game.engine, "Age of Ultron", zone="hand")
        first, duplicate, second = [self.add(game.engine, "Generic Bound Body", seat=seat, ref=f"body-{i}")
                                    for i, seat in enumerate("BBC")]
        artifact = self.add(game.engine, "Ornithopter", seat="D")
        own = self.add(game.engine, "Generic Bound Body", ref="own")
        steal = self.add(game.engine, "Generic Event Subject Control", seat="D", zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="D")
        scenario.prepare_checkpoint(self, game, saga, steal, mana={"C": 4, "B": 1})
        self.cast(game, "A", saga)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        packet = game.packet("pilot:A", full=True)
        choose, = (row for row in packet["decision"]["legal_actions"] if row["id"] == "choose")
        field = next(field for field in choose["form"]["fields"] if field["control"] == "targets")
        group, = field["schema"]["groups"]
        self.assertEqual(0, group["min"])
        self.assertEqual({first.ref, duplicate.ref, second.ref}, set(group["legal_refs"]))
        for refs in ([first.ref, duplicate.ref], [artifact.ref], [own.ref]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "targets": refs})
        self.target(game, "A", [first.ref, second.ref])
        self.cast_for(game, "D", steal, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("D", game.state.cards[first.object_id].controller)
        self.assertEqual(["battlefield", "battlefield", "graveyard", "battlefield", "battlefield"],
                         [game.state.cards[c.object_id].zone for c in (first, duplicate, second, artifact, own)])
        self.replay(game, load=True)

    def test_opponent_count_and_ordered_artifact_result_follow_live_sets(self):
        # CR 608.2c, 608.2h, 611.2c, 715 and 704.5s. Sample at resolution.
        # The grant precedes the counters and the final sacrifice waits for the ability.
        game = self.session(714608113)
        saga = self.add(game.engine, "Age of Ultron", zone="hand")
        own = self.add(game.engine, "Ornithopter", ref="own-artifact")
        foreign = self.add(game.engine, "Ornithopter", seat="C", ref="foreign-artifact")
        plain = self.add(game.engine, "Generic Bound Body", seat="B", ref="legal-but-skipped")
        idle = self.add(game.engine, "Generic Bound Body", ref="own-nonartifact")
        lore = [self.add(game.engine, "Generic Reflexive Lore", zone="hand", ref=f"lore-{i}") for i in (2, 3)]
        steal = self.add(game.engine, "Generic Event Subject Control", seat="C", zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="C")
        scenario.prepare_checkpoint(self, game, saga, *lore, steal, mana={"C": 4, "B": 1})
        self.cast(game, "A", saga)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.target(game, "A", [])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[plain.object_id].zone)
        self.cast(game, "A", lore[0], [saga.ref])
        self.resolve_top(game)
        self.assertEqual("saga.chapter.2", game.state.stack[-1].context["event"])
        self.priority(game, "D")
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertIsNone(self.resolve(game))
        robots = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(2, len(robots))
        for token in robots:
            values = game.engine._effective_card_data(token)
            self.assertEqual("A", token.controller)
            self.assertFalse(values.get("colors"))
            # The creation descriptor includes Token. The layered object exposes
            # token status separately from its CR 205 types and supertypes.
            self.assertEqual("Token Artifact Creature — Robot Villain",
                             token.annotations["token_characteristics"]["type_line"])
            public = game.engine._public_object_query_result(token)
            self.assertTrue(public.token)
            self.assertEqual(("A", "Robot Villain Token"), (public.owner, public.printed_name))
            self.assertEqual({"artifact", "creature"}, set(public.types))
            self.assertEqual({"robot", "villain"}, set(public.subtypes))
            self.assertFalse(public.supertypes)
            self.assertEqual([2, 2], [game.engine._numeric_stat(token.object_id, key) for key in ("power", "toughness")])
        self.cast(game, "A", lore[1], [saga.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[saga.object_id].zone)
        self.cast_for(game, "C", steal, [robots[0].ref])
        self.resolve_top(game)
        # A final-state comparison misses a reversal. Observe the real objects
        # immediately before the engine submits the simultaneous counter batch.
        def resolve_and_check_order(session):
            original = session.engine.place_counters_intent
            observed = []

            def observe(intent):
                if intent.counter_name == "+1/+1":
                    recipients = [session.state.cards[c.object_id] for c in (own, robots[1])]
                    observed.append((set(intent.object_refs), [
                        ("deathtouch" in session.engine._combat_keywords(c), c.counters.get("+1/+1", 0))
                        for c in recipients
                    ]))
                return original(intent)

            with patch.object(session.engine, "place_counters_intent", side_effect=observe):
                self.assertIsNone(self.resolve(session))
            self.assertEqual(1, len(observed))
            refs, states = observed[0]
            self.assertEqual({own.ref, robots[1].ref}, refs)
            self.assertEqual([(True, 0), (True, 0)], states, "grant deathtouch before counter placement")

        mutant = self.replay(game, load=True)
        prepare = grants.SagaCreatureCohortHandler.prepare
        reversed_batches = []

        def reverse_artifact_order(handler, effect, context):
            plan = prepare(handler, effect, context)
            if effect["schema_version"] != 2:
                return plan
            reversed_batches.append(context.stack_ref)
            return replace(plan, preparation_intents=tuple(reversed(plan.preparation_intents)))

        chapter_ref = mutant.state.stack[-1].ref
        with patch.object(grants.SagaCreatureCohortHandler, "prepare", reverse_artifact_order):
            with self.assertRaisesRegex(AssertionError, "grant deathtouch before counter placement"):
                resolve_and_check_order(mutant)
        self.assertEqual([chapter_ref], reversed_batches)
        game = self.replay(game, load=True)
        for seat in "ABC":
            self.assertNotIn(grants.COHORT_FIELD, json.dumps(game.packet("pilot:" + seat, full=True)))
        resolve_and_check_order(game)
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        for card in (own, robots[1], robots[0], foreign, idle, plain):
            current = game.state.cards[card.object_id]
            expected = card.object_id in {own.object_id, robots[1].object_id}
            self.assertEqual(expected, "deathtouch" in game.engine._combat_keywords(current))
            self.assertEqual(int(expected), current.counters.get("+1/+1", 0))
        self.until(game, lambda g: g.state.active_player == "B")
        for card in (own, robots[1]):
            current = game.state.cards[card.object_id]
            self.assertNotIn("deathtouch", game.engine._combat_keywords(current))
            self.assertEqual(1, current.counters["+1/+1"])
        self.replay(game, load=True)

    def test_malformed_order_and_result_fail_closed(self):
        card = self.db.lookup("Ajani Fells the Godsire", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        chapter = next(node for face in ir.faces for node in face.nodes if node.event == "saga.chapter.2")
        self.assertIsNone(chapter.target_schema)
        token, choice = map(thaw_value, chapter.effects)
        self.assertEqual(("create_token", "choose_objects"), (token["op"], choice["op"]))
        self.assertIn("counter.characteristic.keyword", chapter.capability_dependencies)
        cases = (
            (choice, token),
            (token, {**choice, "minimum": 0}),
            (token, {**choice, "then": [{"op": "add_counter_selected", "counter": "flying", "amount": 1}]}),
        )
        for effects in cases:
            with self.subTest(effects=effects):
                self.assertEqual((), permanent_resolution_choice_capabilities(
                    effects=effects, target_schema=None, mechanics=chapter.mechanics,
                ))

    def test_original_chapters_create_token_before_untargeted_counter_choice_and_replay(self):
        session = self.session(714608111)
        source = self.add(session.engine, "Ajani Fells the Godsire", zone="hand")
        survivor = self.add(session.engine, "Wall of Denial", ref="controlled-shroud-recipient")
        hostile = self.add(session.engine, "Generic Bound Body", seat="B", ref="opponent-eligible-first-chapter")
        hostile.counters["+1/+1"] = 1
        ineligible = self.add(session.engine, "Generic Bound Body", seat="C", ref="opponent-below-three-power")
        second = self.add(session.engine, "Generic Reflexive Lore", zone="hand", ref="second-lore")
        third = self.add(session.engine, "Generic Reflexive Lore", zone="hand", ref="final-lore")
        scenario.prepare_checkpoint(self, session, source, mana={"C": 3, "W": 2})

        self.cast(session, "A", source)
        self.assertEqual("semantic.target", self.resolve(session).kind)
        invalid = {"action_id": "choose", "targets": [ineligible.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.target(session, "A", [hostile.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[hostile.object_id].zone)

        self.cast(session, "A", second, [source.ref])
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertFalse(session.state.stack[-1].targets)
        token, = (c for c in session.state.cards.values() if c.is_token and c.zone == "battlefield")
        self.assertEqual("A", token.controller)
        self.assertEqual((2, 1), tuple(session.engine._numeric_stat(token.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.assertFalse(token.counters.get("vigilance", 0))

        for principal, refs in (
            ("pilot:B", [token.ref]),
            ("pilot:A", [ineligible.ref]),
            ("pilot:A", []),
        ):
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act(principal, {"action_id": "choose", "objects": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        for recipient in (survivor, token):
            with self.subTest(recipient=recipient.ref):
                resumed = self.replay(session, load=True)
                result = resumed.act("pilot:A", {"action_id": "choose", "objects": [recipient.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(resumed))
                chosen = resumed.state.cards[recipient.object_id]
                self.assertEqual(1, chosen.counters["vigilance"])
                if recipient is token:
                    self.assertIn("vigilance", resumed.engine._combat_keywords(chosen))
                self.assertEqual(1, sum(c.is_token and c.zone == "battlefield" for c in resumed.state.cards.values()))
                self.cast(resumed, "A", third, [source.ref])
                self.assertEqual("semantic.target", self.resolve(resumed).kind)
                self.target(resumed, "A", [token.ref])
                self.assertIsNone(self.resolve(resumed))
                self.assertIn("double strike", resumed.engine._combat_keywords(resumed.state.cards[token.object_id]))
                self.assertEqual("graveyard", resumed.state.cards[source.object_id].zone)
                self.replay(resumed)
