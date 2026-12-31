from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
from types import SimpleNamespace
import unittest

from common import DB_PATH
from common import minimal_card_record
from quorune.card_programs import (
    bind_card_program_runtime,
    bind_semantic_program_runtime,
    compute_match_trust_closure,
)
from quorune.card_programs.adapters import compile_card_program
from quorune.compiler.activated_ability_catalog import with_activated_ability_catalog
from quorune.card_programs.commands import runtime_component_status
from quorune.carddb import CardDatabase, CardRecord
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantics import SemanticRegistry
from native_database_fixture import native_database_teardown


def _bolt() -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-00000000b017",
        name="Lightning Bolt",
        mana_cost="{R}",
        mana_value=1.0,
        type_line="Instant",
        oracle_text="Lightning Bolt deals 3 damage to any target.",
        colors=("R",),
        color_identity=("R",),
        released_at="1993-08-05",
    )


class CardProgramFingerprintAuditTests(unittest.TestCase):
    def test_source_fingerprint_audit_reports_all_drift_in_one_snapshot(self):
        from unittest.mock import patch

        from quorune.semantics import SemanticProgram
        from scripts.audit_card_program_fingerprints import audit_snapshot, trusted_program_groups

        alpha = SimpleNamespace(oracle_id="alpha", name="Alpha", oracle_text="Draw a card.")
        beta = SimpleNamespace(oracle_id="beta", name="Beta", oracle_text="Destroy target creature.")
        cards = {record.oracle_id: record for record in (alpha, beta)}

        def program(key, oracle_id, *, provisional=False):
            return SemanticProgram(
                key=key, label=key, oracle_id=oracle_id, ability_id="spell:front",
                trust_level="provisional" if provisional else "trusted",
                provenance={
                    "source_oracle_hash": "0" * 64, "source_rulings_hash": "1" * 64,
                    "authored_by": "fixture", "review_status": "reviewed",
                },
                tests=["audit_fixture"],
            )

        registry = SemanticRegistry(include_builtin_packs=False)
        for candidate in (
            program("alpha:spell", "alpha"), program("alpha:cost", "alpha"),
            program("beta:spell", "beta"), program("missing:spell", "missing"),
            program("draft:spell", "draft", provisional=True),
        ):
            registry.put(candidate)
        groups = trusted_program_groups(registry)
        with patch("scripts.audit_card_program_fingerprints.CardDatabase") as open_database:
            db = open_database.return_value.__enter__.return_value
            db.metadata.return_value = {"snapshot": "fixture"}
            db.by_oracle_id.side_effect = cards.__getitem__
            db.rulings.return_value = []
            report = audit_snapshot("fixture.sqlite3", groups)

        self.assertEqual((3, 4), (report["mismatched_cards"], report["mismatched_programs"]))
        self.assertEqual(["alpha", "beta", "missing"], [row["oracle_id"] for row in report["mismatches"]])
        first, second, missing = report["mismatches"]
        self.assertEqual(["alpha:cost", "alpha:spell"], [row["key"] for row in first["programs"]])
        self.assertEqual(["oracle_hash", "rulings_hash"], second["programs"][0]["fields"])
        self.assertEqual(["missing_card"], missing["programs"][0]["fields"])
        self.assertEqual(3, db.by_oracle_id.call_count)
        self.assertEqual(2, db.rulings.call_count)


    def test_dungeon_fingerprint_accepts_the_reviewed_marker_and_rejects_rules_changes(self):
        import json
        from unittest.mock import patch

        from common import ROOT
        from quorune.card_programs.validation import program_source_is_current
        from scripts.audit_card_program_fingerprints import audit_snapshot

        fixture = json.loads((ROOT / "tests/fixtures/dungeon-cards.json").read_bytes())
        row = next(card for card in fixture["cards"] if card["name"] == "Undercity // The Initiative")
        programs = list(SemanticRegistry().programs_for_oracle(row["oracle_id"]))
        self.assertEqual(9, len(programs))
        original = row["oracle_text"]
        original_reminder = (
            "If you te not, enter Undercity You can take the initiative even if you already"
            + chr(10) + "have it."
        )
        corrected = original.replace(
            original_reminder,
            "If you're not, enter Undercity. You can take the initiative even if you already have it.",
        )
        self.assertNotEqual(original, corrected)
        cases = (
            ("reviewed marker", corrected, 0),
            ("changed room", corrected.replace("Scry 2.", "Scry 1."), 9),
            ("changed Initiative rule", corrected.replace("your upkeep", "your end step"), 9),
        )
        with patch("scripts.audit_card_program_fingerprints.CardDatabase") as open_database:
            db = open_database.return_value.__enter__.return_value
            db.metadata.return_value = {"snapshot": "fixture"}
            db.rulings.return_value = []
            for label, text, expected in cases:
                with self.subTest(label=label):
                    db.by_oracle_id.return_value = SimpleNamespace(
                        oracle_id=row["oracle_id"], name=row["name"], layout=row["layout"], oracle_text=text,
                    )
                    report = audit_snapshot("fixture.sqlite3", {row["oracle_id"]: programs})
                    self.assertEqual(expected, report["mismatched_programs"])
                    self.assertEqual(9 - expected, len(report["approved_equivalences"]))
                    self.assertTrue(all(
                        program_source_is_current(db, program) == (expected == 0) for program in programs
                    ))


class CardProgramTrustTests(unittest.TestCase):
    def test_profile_scoped_recognition_keeps_unexecuted_attack_and_cast_effects_visible(self):
        from quorune.compiler.p2_face_registry import lookup_spec_capabilities
        from quorune.card_programs.adapters import deferred_effect_residuals
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.oracle_ir import compile_oracle_card
        from quorune.preflight import semantic_preflight
        from quorune.semantic_runtime.context import card_has_semantic_capability
        from server.deck_readiness import programs_ready

        subjects = (
            (self.db.lookup("Crystal, Inhuman Princess", fuzzy=False), (
                ("front:n2", "p2-sa-19-crystal-noncreature-damage-v1",
                 "trigger.cast.noncreature_damage_each_opponent_spell_colors", ".current_or_last_known"),
            )),
            (self.db.lookup("Killmonger, Ruthless Usurper", fuzzy=False), (
                ("front:n2", "p2-sa-23-killmonger-attack-v1",
                 "trigger.attack.self_power_per_defending_artifact", ".at_resolution"),
                ("front:n3", "p2-sa-23-killmonger-combat-damage-v1",
                 "trigger.combat_damage.player_sacrifice_artifact_treasure", ".ordered"),
            )),
            (self.db.lookup("Namor, Atlantean King", fuzzy=False), (
                ("front:n3", "p2-sa-26-namor-attack-more-life-pump-v1",
                 "trigger.attack_player_more_life.other_attackers_same_player_plus2_0", ".at_resolution"),
            )),
        )
        for card, specs in subjects:
            for profile in ("traditional", "commander_duel"):
                with self.subTest(name=card.name, profile=profile):
                    ir = compile_oracle_card(card, capability_registry=self.capabilities, capability_profile=profile)
                    self.assertEqual("exact", ir.status)
                    self.assertFalse(ir.material_residuals)
                    nodes = {n.node_id: n for n in ir.faces[0].nodes}
                    self.assertEqual({"front:n1", "front:n2", "front:n3"}, set(nodes))
                    gaps = {row.residual_id: row for _, row in deferred_effect_residuals(ir)}
                    self.assertEqual({"unlowered:" + item[0] for item in specs}, set(gaps))
                    semantics = SemanticRegistry()
                    report = semantic_preflight(
                        self.db, DeckDefinition("Profile coverage", [DeckEntry(card.name)], []),
                        registry=semantics, capability_profile=profile,
                    )
                    row, = report["cards"]
                    self.assertIn("program_lowering", row["unresolved"])
                    self.assertFalse(programs_ready(report))
                    self.assertFalse(row["card_program_strict_capability_ready"])
                    self.assertFalse(report["card_rules_ready"])
                    self.assertFalse(report["trusted_only_ready"])
                    programs = semantics.programs_for_oracle(card.oracle_id)
                    for node_id, template, old, suffix in specs:
                        node = nodes[node_id]
                        self.assertTrue(node.exact)
                        self.assertFalse(node.lowerable)
                        self.assertEqual(template, node.template_id)
                        self.assertIn("requires_effect_lowering", node.runtime_coverage)
                        self.assertIn(old, node.capability_dependencies)
                        self.assertNotIn(old + suffix, node.capability_dependencies)
                        gap = gaps["unlowered:" + node_id]
                        self.assertTrue(gap.material)
                        self.assertEqual(("program_lowering", node.span, (template,)),
                                         (gap.kind, gap.span, gap.blockers))
                        self.assertNotIn("trigger:" + node_id, [p.ability_id for p in programs])
                        self.assertFalse({old, old + suffix} & lookup_spec_capabilities(card.name))
                        self.assertFalse(card_has_semantic_capability(
                            SimpleNamespace(printed_name=card.name), (old, old + suffix),
                        ))
                        self.assertFalse(self.capabilities.closure([old + suffix], profile=profile).trusted)
                    for other in nodes.keys() - {item[0] for item in specs}:
                        self.assertTrue(nodes[other].exact and nodes[other].lowerable)

            # A missing registry cannot select a legacy descriptor during review.
            unverified = compile_oracle_card(card, capability_registry=None, capability_profile="commander_review")
            for node_id, template, old, suffix in specs:
                node, = [n for n in unverified.faces[0].nodes if n.node_id == node_id]
                self.assertNotEqual(template, node.template_id)
                self.assertFalse(node.exact)
                self.assertIn("capability:" + old + suffix, {
                    b for r in unverified.material_residuals if r.residual_id in node.residual_ids for b in r.blockers
                })

    def test_recognition_without_execution_cannot_hide_behind_a_working_sibling(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.compiler import p2_wire_helpers
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from server.deck_readiness import programs_ready

        deck = DeckDefinition("Trigger coverage", [DeckEntry("Jean-Luc Picard, Luminary")], [])
        original = p2_wire_helpers._build_wired_node
        for omitted in (0, 1, 2):
            with self.subTest(omitted=omitted):
                def lower(face, node, *, spec, **kwargs):
                    if spec.node_index < omitted:
                        spec = replace(spec, lowerable=False)
                    return original(face, node, spec=spec, **kwargs)

                with patch.object(p2_wire_helpers, "_build_wired_node", side_effect=lower):
                    report = semantic_preflight(self.db, deck)
                row, = report["cards"]
                self.assertEqual("exact", row["oracle_ir"]["status"])
                self.assertEqual(0, row["oracle_ir"]["material_residual_count"])
                self.assertEqual(2 - omitted, len(row["programs"]))
                self.assertEqual(omitted == 0, row["card_program_strict_capability_ready"])
                self.assertEqual(omitted == 0, programs_ready(report))
                self.assertEqual(omitted > 0, "program_lowering" in row["unresolved"])

    def test_unregistered_saga_ward_token_stays_a_material_gap_during_deck_preflight(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.oracle_ir import compile_oracle_card
        from quorune.preflight import semantic_preflight
        from quorune.semantic_runtime.components import validate_runtime_handler_descriptors
        from quorune.semantic_runtime.context import SemanticNodeError
        from server.deck_readiness import programs_ready

        # WHO 103, chapter I. Recognizing a ward fragment cannot execute the
        # two-token chapter. Deck analysis must retain the actual source gap.
        card = self.db.by_oracle_id("cacda1c2-2fe8-40a3-89f3-38a835f10af3")
        self.assertEqual("Fugitive of the Judoon", card.name)
        ir = compile_oracle_card(card, capability_registry=self.capabilities, capability_profile="commander_review")
        chapter, = [node for face in ir.faces for node in face.nodes
                    if node.template_id == "kw2-judoon-chapter-one-ward-token-v1"]
        self.assertEqual("I — Create a 1/1 white Human creature token with ward {2} "
                         "and a 4/4 white Alien Rhino creature token.", chapter.text)
        self.assertFalse(chapter.lowerable)
        self.assertIn("requires_effect_lowering", chapter.runtime_coverage)
        handler, = chapter.handlers
        self.assertEqual("token.creation.saga-chapter-ward.v1", handler["handler_id"])
        with self.assertRaisesRegex(SemanticNodeError, "Unknown runtime handler ID"):
            validate_runtime_handler_descriptors(chapter.handlers)

        blocker = "capability:missing:token.creation.saga_human_with_ward"
        gap, = [residual for residual in ir.material_residuals if residual.residual_id in chapter.residual_ids]
        self.assertEqual(("dependency_contract", chapter.span), (gap.kind, gap.span))
        self.assertIn(blocker, gap.blockers)
        deck = DeckDefinition("Saga chapter coverage", [DeckEntry(card.name)], [])
        report = semantic_preflight(self.db, deck, capability_profile="commander_review")
        row, = report["cards"]
        self.assertEqual(card.oracle_id, row["oracle_id"])
        self.assertTrue(any(item["source_line"] == chapter.span.line and blocker in item["blockers"]
                            for item in row["oracle_ir"]["material_residuals"]))
        self.assertIn("triggered_ability", row["unresolved"])
        self.assertFalse(row["card_program_strict_capability_ready"])
        self.assertFalse(programs_ready(report))

    def test_deck_component_binding_snapshot_has_isolated_inputs_and_results(self):
        from dataclasses import replace
        from unittest.mock import Mock, patch
        from quorune.card_programs import binding as owner
        from quorune.oracle_ir import generated_programs
        from quorune.semantic_runtime import SemanticHandlerRegistry
        from quorune.semantic_runtime.generic import DrawHandler

        profile = "commander_review"
        record = self.db.lookup("Stridehangar Automaton")
        program = next(program for program in generated_programs(
            self.db, record, trust_level="trusted",
            capability_registry=self.capabilities, capability_profile=profile,
        ) if program.handlers and program.capability_dependencies)

        def bind(current=program):
            return owner.bind_semantic_program_runtime(
                current, capability_registry=self.capabilities, profile=profile,
            )

        expected = bind()
        self.assertTrue(expected["strict"], expected["blockers"])
        replacement = SemanticHandlerRegistry().freeze()
        replacement_hash = replacement.fingerprint
        handler_fingerprint = Mock(side_effect=SemanticHandlerRegistry.fingerprint.fget)
        with (
            patch.object(owner, "runtime_component_inventory", wraps=owner.runtime_component_inventory) as inventory,
            patch.object(owner, "runtime_component_registry_fingerprint",
                         wraps=owner.runtime_component_registry_fingerprint) as fingerprint,
            patch.object(SemanticHandlerRegistry, "fingerprint", property(handler_fingerprint)),
        ):
            with owner.deck_component_binding_snapshot():
                result = bind()
                self.assertEqual(expected, result)
                result["runtime_components"][0]["handler_id"] = "external mutation"
                self.assertEqual(expected, bind())
                stale = replace(program, capability_closure={
                    **program.capability_closure, "fingerprint": "0" * 64,
                })
                self.assertIn("capability:closure_binding_mismatch", bind(stale)["blockers"])
                self.assertEqual((1, 1), (inventory.call_count, fingerprint.call_count))
                self.assertIn("inventory", fingerprint.call_args.kwargs)
                self.assertEqual(1, handler_fingerprint.call_count)
            self.assertEqual(expected, bind())
            self.assertEqual((2, 2), (inventory.call_count, fingerprint.call_count))
            self.assertEqual(2, handler_fingerprint.call_count)
            with self.assertRaisesRegex(RuntimeError, "review interrupted"):
                with owner.deck_component_binding_snapshot():
                    self.assertEqual(expected, bind())
                    self.assertEqual((3, 3), (inventory.call_count, fingerprint.call_count))
                    self.assertEqual(3, handler_fingerprint.call_count)
                    with patch.object(owner, "default_semantic_handler_registry", return_value=replacement):
                        changed = bind()
                    self.assertEqual(replacement_hash, changed["semantic_handler_registry_fingerprint"])
                    self.assertNotEqual(expected["fingerprint"], changed["fingerprint"])
                    self.assertEqual(4, handler_fingerprint.call_count)
                    raise RuntimeError("review interrupted")
            self.assertEqual(expected, bind())
            self.assertEqual(5, handler_fingerprint.call_count)

        mutable_registry = SemanticHandlerRegistry()
        with (
            patch.object(owner, "default_semantic_handler_registry", return_value=mutable_registry),
            owner.deck_component_binding_snapshot(),
        ):
            old = bind()["semantic_handler_registry_fingerprint"]
            mutable_registry.register(DrawHandler())
            self.assertNotEqual(old, bind()["semantic_handler_registry_fingerprint"])

    def test_execution_binding_reuses_exact_inputs_with_detached_provenance(self):
        from unittest.mock import patch
        from quorune.card_programs import binding as owner
        from quorune.semantics import SemanticProgram

        program = SemanticProgram(key="execution-cache-probe", label="Probe", effects=[{"op": "draw", "count": 1}])

        def provenance():
            return owner.semantic_program_execution_provenance(
                program, None, capability_registry=self.capabilities, profile="commander_review",
            )

        with patch.object(owner, "bind_semantic_program_runtime", wraps=owner.bind_semantic_program_runtime) as bind:
            with owner.deck_component_binding_snapshot():
                expected = provenance()
                detached = provenance()
                self.assertEqual(expected, detached)
                detached["semantic_handler_ids"].append("external mutation")
                self.assertEqual(expected, provenance())
                self.assertEqual(1, bind.call_count)
                program.effects[0]["count"] = 2
                changed = provenance()
                self.assertEqual(2, bind.call_count)
            self.assertEqual(changed, provenance())
            self.assertEqual(3, bind.call_count)

    def test_deck_review_requirements_cache_preserves_mutable_program_authority(self):
        from unittest.mock import patch
        from quorune.card_programs import runtime_requirements as owner
        from quorune.semantics import SemanticProgram

        program = SemanticProgram(key="deck-cache-probe", label="Probe", effects=[{"op": "draw", "count": 1}])

        def requirements(current):
            return {str(current.effects[0]["count"])}, set()

        with patch.object(owner, "_collect_dynamic_runtime_requirements", side_effect=requirements) as collect:
            with owner.deck_requirement_snapshot():
                required, blockers = owner.program_dynamic_runtime_requirements(program)
                self.assertEqual({"1"}, required)
                required.add("external mutation")
                blockers.add("external mutation")
                self.assertEqual(({"1"}, set()), owner.program_dynamic_runtime_requirements(program))
                self.assertEqual(1, collect.call_count)
                program.effects[0]["count"] = 2
                self.assertEqual(({"2"}, set()), owner.program_dynamic_runtime_requirements(program))
                self.assertEqual(2, collect.call_count)
            self.assertEqual(({"2"}, set()), owner.program_dynamic_runtime_requirements(program))
            self.assertEqual(3, collect.call_count)

    def test_decoded_effect_shapes_preserve_order_keys_and_scope(self):
        from quorune.rules.effect_shape_walkers import contains_nested_key, decoded_effect_shapes, nested_effects

        child = {"op": "draw", "count": 1}
        parent = {"op": "sequence", "otherwise": [child, {"op": "gain_life", "side": "own"}]}
        effects = [parent, child]
        expected = tuple(nested_effects(effects))
        with decoded_effect_shapes():
            self.assertEqual(expected, tuple(nested_effects(effects)))
            self.assertIs(child, tuple(nested_effects(effects))[-1])
            self.assertTrue(contains_nested_key(effects, "side"))
            self.assertTrue(contains_nested_key(child, "count"))
            self.assertFalse(contains_nested_key(child, "side"))
        parent["otherwise"].pop()
        child["op"] = "scry"
        with decoded_effect_shapes():
            self.assertEqual(["sequence", "scry", "scry"], [effect["op"] for effect in nested_effects(effects)])
            self.assertFalse(contains_nested_key(effects, "side"))
        self.assertFalse(contains_nested_key(effects, "side"))

    def test_decoded_shapes_reuse_only_the_same_ordered_group_within_the_scope(self):
        from quorune.rules import effect_shape_walkers as shapes

        draw = {"op": "draw", "count": 1}
        scry = {"op": "scry", "seen": True}
        parts = [[draw], [scry]]
        with shapes.decoded_effect_shapes():
            cache = shapes._DECODED_SHAPES.get()
            first = shapes._read_shape(tuple(parts), cache)
            self.assertIs(first, shapes._read_shape(tuple(parts), cache))
            self.assertEqual((scry, draw), tuple(shapes.nested_effects(tuple(reversed(parts)))))
            self.assertEqual((draw, draw), tuple(shapes.nested_effects((parts[0], parts[0]))))
            self.assertTrue(shapes.contains_nested_key(tuple(parts), "seen"))
            deferred = shapes.nested_effects(tuple(parts))

        parts[0].clear()
        with shapes.decoded_effect_shapes():
            self.assertEqual((scry,), tuple(shapes.nested_effects(tuple(parts))))
            self.assertFalse(shapes.contains_nested_key(tuple(parts), "count"))
        self.assertEqual((scry,), tuple(deferred))

    def test_effect_shape_search_keeps_custom_hooks_and_short_circuit_order(self):
        from collections import UserDict
        from unittest.mock import patch

        from quorune.rules import effect_shape_walkers as shapes

        class Untouched(UserDict):
            def get(self, key, default=None):
                raise AssertionError("later mapping was inspected")

            def __contains__(self, key):
                raise AssertionError("later mapping was inspected")

        self.assertTrue(shapes.contains_nested_key([{"target": None}, Untouched()], "target"))
        self.assertTrue(shapes.contains_aftermath_kind([{"kind": "draw"}, Untouched()], "draw"))

        keys = []

        class CustomKey(str):
            __hash__ = str.__hash__

            def __eq__(self, other):
                keys.append(other)
                return super().__eq__(other)

        self.assertTrue(shapes.contains_nested_key({CustomKey("target"): None}, "target"))
        self.assertEqual(["target"], keys)

        comparisons = []

        class CustomKind:
            def __eq__(self, other):
                comparisons.append(other)
                return other == "draw"

        self.assertTrue(shapes.contains_aftermath_kind([{"kind": CustomKind()}, Untouched()], "draw"))
        self.assertEqual(["draw"], comparisons)
        with patch.object(shapes, "Mapping", type("AlternateMapping", (), {})):
            self.assertFalse(shapes.contains_nested_key({"target": None}, "target"))
            self.assertFalse(shapes.contains_aftermath_kind({"kind": "draw"}, "draw"))

    def test_effect_shape_cycles_use_reference_errors_and_lazy_iteration_stays_live(self):
        from unittest.mock import patch

        from quorune.rules import effect_shape_walkers as shapes

        cycle = []
        cycle.append(cycle)
        self.assertTrue(shapes.contains_nested_key([{"target": None}, cycle], "target"))
        self.assertTrue(shapes.contains_aftermath_kind([{"kind": "draw"}, cycle], "draw"))
        with self.assertRaises(RecursionError):
            shapes.contains_nested_key(cycle, "target")
        with self.assertRaises(RecursionError):
            shapes.contains_aftermath_kind(cycle, "draw")
        with shapes.decoded_effect_shapes(), self.assertRaises(RecursionError):
            tuple(shapes.nested_effects(cycle))

        parent, child = {"op": "sequence"}, {"op": "draw"}
        deferred = shapes.nested_effects(parent)
        self.assertIs(parent, next(deferred))
        parent["effects"] = [child]
        self.assertEqual((child,), tuple(deferred))

        deep = child
        for _ in range(96):
            deep = [deep]
        self.assertTrue(shapes.contains_nested_key(deep, "op"))
        with shapes.decoded_effect_shapes():
            self.assertEqual((child,), tuple(shapes.nested_effects(deep)))
        with (
            patch.object(shapes, "_EffectShape", wraps=shapes._EffectShape) as factory,
            patch.object(shapes, "_NATIVE_READ_SHAPE", wraps=shapes._NATIVE_READ_SHAPE) as native_read,
        ):
            with shapes.decoded_effect_shapes():
                self.assertEqual((child,), tuple(shapes.nested_effects(child)))
            native_read.assert_called_once()
            factory.assert_not_called()

    def test_corrected_bare_subtype_anthem_supersedes_only_matching_reviewed_source(self):
        from dataclasses import replace
        from quorune.oracle_ir import generated_programs
        from quorune.card_programs.reviewed_overlay import shadowed_reviewed_program_keys

        record = self.db.lookup("Stridehangar Automaton")
        generated = tuple(generated_programs(self.db, record, trust_level="trusted",
            capability_registry=self.capabilities, capability_profile="commander_review"))
        reviewed = SemanticRegistry().programs_for_oracle(record.oracle_id)
        old = next(program for program in reviewed if any(
            handler.get("handler_id") == "continuous.anthem.power_toughness.v1"
            for handler in program.handlers))
        self.assertEqual({program.key for program in reviewed}, shadowed_reviewed_program_keys(record, generated, reviewed))
        self.assertEqual(set(), shadowed_reviewed_program_keys(record, generated, (
            replace(old, provenance={**old.provenance, "source_oracle_hash": "0" * 64}),)))
        changed = copy.deepcopy(old.handlers)
        changed[0]["modifier"]["power"] = 2
        self.assertEqual(set(), shadowed_reviewed_program_keys(record, generated, (
            replace(old, handlers=changed),)))
        current = next(program for program in generated if any(
            handler.get("handler_id") == "continuous.anthem.fixed-query.v2"
            for handler in program.handlers))
        changed_controller = copy.deepcopy(current.handlers)
        changed_controller[0]["condition"]["target_controller"] = "any"
        self.assertEqual(set(), shadowed_reviewed_program_keys(record, (
            replace(current, handlers=changed_controller),), reviewed))
        excluded = copy.deepcopy(current.handlers)
        excluded[0]["condition"]["exclude_source"] = True
        self.assertEqual(set(), shadowed_reviewed_program_keys(record, (
            replace(current, handlers=excluded),), reviewed))
        self.assertEqual(set(), shadowed_reviewed_program_keys(record, generated, (
            replace(old, provenance={**old.provenance, "authored_by": current.provenance["authored_by"]}),)))
        provisional = tuple(replace(program, trust_level="provisional") for program in generated)
        self.assertEqual(set(), shadowed_reviewed_program_keys(record, provisional, reviewed))

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()
        cls.bolt = compile_card_program(
            cls.db,
            _bolt(),
            capability_registry=cls.capabilities,
            capability_profile="commander_duel",
            trust_level="trusted",
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_compilation_reads_one_fresh_rulings_digest_per_call(self):
        from dataclasses import asdict
        import hashlib
        import json
        from unittest.mock import patch
        from quorune.carddb import Ruling

        record = _bolt()
        rows = [Ruling(record.oracle_id, "2026-01-02", "test", "Updated — café"),
                Ruling(record.oracle_id, "2026-01-01", "test", "Earlier")]
        with patch.object(self.db, "rulings", side_effect=[[], rows]) as read:
            for expected in ([], [asdict(row) for row in reversed(rows)]):
                program = compile_card_program(
                    self.db, record, capability_registry=self.capabilities,
                    capability_profile="commander_duel", trust_level="trusted",
                )
                encoded = json.dumps(expected, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                self.assertEqual(hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
                                 program.rulings_source_hash)
        self.assertEqual(2, read.call_count)

    def test_registration_parses_once_for_default_trust_promotion(self):
        from unittest.mock import patch
        from quorune import oracle_ir

        record = _bolt()
        registry = SemanticRegistry()
        with patch.object(
            oracle_ir, "compile_oracle_card", wraps=oracle_ir.compile_oracle_card,
        ) as compiler:
            report = oracle_ir.register_generated_programs(
                self.db,
                registry,
                (record,),
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                promote_exact_effect_programs=True,
            )
        self.assertEqual(1, report["exact_effect_programs_promoted"])
        self.assertEqual(1, compiler.call_count)

    def test_generated_program_exposes_capability_closed_intrinsic_basis(self):
        trust = self.bolt.trust_closure
        self.assertEqual("capability_closed", trust["trust_basis"])
        self.assertTrue(trust["strict_capability_ready"])
        self.assertTrue(trust["closure_layers"]["intrinsic"]["trusted"])
        self.assertEqual(
            "unbound", trust["closure_layers"]["match"]["status"]
        )
        self.assertTrue(trust["evidence_fingerprints"])
        binding = bind_card_program_runtime(
            self.bolt,
            capability_registry=self.capabilities,
            profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"])
        self.assertFalse(binding["blockers"])

    def test_intrinsic_classification_retains_descriptor_admission_blockers(self):
        from dataclasses import replace
        from unittest.mock import patch
        import quorune.card_programs.adapters as adapters
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.commands import _CardProgramCoverageCollector
        from quorune.oracle_ir import compile_oracle_card
        collector = _CardProgramCoverageCollector(self.capabilities, 'commander_review')
        for text, kind, expected_capability in (
                ('Target creature loses shadow until end of turn.\nDraw a card.', 'Instant',
                 'continuous.resolution.fixed_keyword_removal'),
                ('You may exert this creature as it attacks. When you do, target creature gets +X/+X until end of turn, where X is the number of counters on permanents you control.',
                 'Creature — Human', 'quantity_expression.public_counter_total')):
            with self.subTest(text=text):
                record = replace(_bolt(), name='Generic Admission Witness', type_line=kind,
                                 oracle_text=text, power='2' if kind.startswith('Creature') else None,
                                 toughness='2' if kind.startswith('Creature') else None)
                ir = compile_oracle_card(record, capability_registry=self.capabilities,
                                         capability_profile='commander_review')
                self.assertEqual('exact', ir.status)
                program = compile_best_available_card_program(self.db, record,
                    semantic_registry=SemanticRegistry(), capability_registry=self.capabilities,
                    capability_profile='commander_review')
                trust = program.trust_closure
                binding = bind_card_program_runtime(program, capability_registry=self.capabilities,
                                                    profile='commander_review')
                self.assertEqual('capability_closed', trust['trust_basis'])
                self.assertTrue(trust['strict_capability_ready'])
                self.assertTrue(binding['strict_capability_ready'])
                self.assertFalse(trust['blockers'], trust)
                self.assertTrue(any(expected_capability in row['declared_capabilities']
                                    for row in binding['ability_bindings']), binding)
                collector.observe(record, program)
                if kind == 'Instant':
                    # The composition is supported. A producer that omits its
                    # keyword-removal authority must still fail runtime admission
                    # even though the independently compiled Oracle IR is exact.
                    generate = adapters._generated_programs_and_rulings_from_ir
                    def omit_keyword_owner(*args, **kwargs):
                        abilities, digest = generate(*args, **kwargs)
                        changed = []
                        for ability in abilities:
                            if expected_capability in ability.capability_dependencies:
                                deps = [cap for cap in ability.capability_dependencies if cap != expected_capability]
                                ability = replace(ability, capability_dependencies=deps,
                                    capability_closure=self.capabilities.closure(deps, profile='commander_review').to_dict())
                            changed.append(ability)
                        return changed, digest
                    with patch.object(adapters, '_generated_programs_and_rulings_from_ir', side_effect=omit_keyword_owner):
                        blocked = compile_best_available_card_program(self.db, record,
                            semantic_registry=SemanticRegistry(), capability_registry=self.capabilities,
                            capability_profile='commander_review')
                    self.assertEqual('unresolved', blocked.trust_closure['trust_basis'])
                    self.assertTrue(any('runtime_temporary_keyword_removal:invalid:' in value
                        for value in blocked.trust_closure['blockers']), blocked.trust_closure)
                    self.assertFalse(bind_card_program_runtime(blocked, capability_registry=self.capabilities,
                        profile='commander_review')['strict_capability_ready'])
                    collector.observe(record, blocked)
        self.assertEqual({'unresolved': 1, 'capability_closed': 2}, dict(collector.trust_bases))
        self.assertEqual({'untrusted': 1, 'trusted': 2}, dict(collector.statuses))

    def test_reviewed_pack_is_compatibility_not_capability_closed(self):
        program = SemanticRegistry().card_program_for_oracle(
            "9070c98b-fd01-4eeb-a4ec-fc464946c7c0"
        )
        self.assertIsNotNone(program)
        trust = program.trust_closure
        self.assertEqual("legacy_reviewed", trust["trust_basis"])
        self.assertTrue(trust["trusted"])
        self.assertFalse(trust["strict_capability_ready"])
        self.assertTrue(trust["compatibility_provenance"])
        self.assertTrue(
            all(
                row["removal_condition"]
                for row in trust["compatibility_provenance"]
            )
        )
        binding = bind_card_program_runtime(
            program,
            capability_registry=self.capabilities,
            profile="commander_review",
        )
        self.assertFalse(binding["strict_capability_ready"])
        self.assertTrue(binding["compatible_ready"])
        self.assertTrue(
            any(
                "legacy_runtime_dependencies_unbound" in blocker
                for blocker in binding["blockers"]
            )
        )

    def test_stored_program_cannot_drop_intrinsic_dependencies_before_match(self):
        from quorune.card_programs.model import CardProgram, CardProgramError

        record = self.bolt.to_dict()
        self.assertTrue(record["capability_dependencies"])
        self.assertEqual(self.bolt.fingerprint, CardProgram.from_dict(record).fingerprint)
        record["capability_dependencies"] = []
        with self.assertRaisesRegex(CardProgramError, "capability_dependencies do not match"):
            CardProgram.from_dict(record)

    def test_partial_format_inventory_cannot_promote_a_trusted_match(self):
        from unittest.mock import patch
        from quorune.card_programs import trust

        profile = "commander_duel"
        roots = ("zone.draw.library_to_hand", "trigger.placement.apnap")

        def evaluate(declaration):
            with patch.dict(trust.FORMAT_PROFILE_CAPABILITIES, {profile: declaration}):
                return compute_match_trust_closure(
                    [self.bolt], registry=self.capabilities, profile=profile
                )

        for malformed in (roots[0], (None,), (" ",), ([],)):
            with self.subTest(malformed=malformed):
                invalid = evaluate(malformed)
                self.assertFalse(invalid["compatible_ready"])
                self.assertIn(f"format_profile:invalid_inventory:{profile}", invalid["blockers"])
        partial = evaluate(roots[:1])
        self.assertTrue(partial["compatible_ready"])
        self.assertFalse(partial["strict_capability_ready"])
        incomplete = f"format_profile:capability_inventory_incomplete:{profile}"
        self.assertIn(incomplete, partial["blockers"])
        # Synthetic review pin exercises the positive branch without certifying
        # any shipped profile. Direct root order is immaterial.
        with patch.dict(trust.FORMAT_INVENTORY_PINS, {profile: trust._hash(sorted(roots))}):
            complete = evaluate(roots)
            self.assertTrue(complete["strict_capability_ready"], complete["blockers"])
            self.assertEqual(complete, evaluate(roots[::-1]))
            for changed in ((), roots[:1], roots + roots, roots + ("missing.root",)):
                with self.subTest(changed=changed):
                    rejected = evaluate(changed)
                    self.assertIn(incomplete, rejected["blockers"])
                    self.assertFalse(rejected["strict_capability_ready"])
            self.assertFalse(evaluate(roots + ("missing.root",))["compatible_ready"])

        missing = ("missing.root",)
        with patch.dict(trust.FORMAT_INVENTORY_PINS, {profile: trust._hash(list(missing))}):
            withdrawn = evaluate(missing)
            self.assertNotIn(incomplete, withdrawn["blockers"])
            self.assertIn("missing:missing.root", withdrawn["blockers"])
            self.assertFalse(withdrawn["strict_capability_ready"])
            self.assertFalse(withdrawn["compatible_ready"])

    def test_match_closure_is_conservative_and_dynamic_fail_closed(self):
        match = compute_match_trust_closure(
            [self.bolt],
            registry=self.capabilities,
            profile="commander_duel",
        )
        self.assertFalse(match["strict_capability_ready"])
        self.assertTrue(match["compatible_ready"])
        self.assertIn(
            "format_profile:capability_inventory_incomplete:commander_duel",
            match["blockers"],
        )
        self.assertNotIn(
            "damage.result.infect",
            match["match_closure"]["reachable"],
        )
        # Preserve fail-closed dynamic blocking against a cloned registry where
        # damage.combat.excess is blocked (the shipped registry promotes it).
        from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
        raw_registry = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        for row in raw_registry["capabilities"]:
            if row["id"] == "damage.combat.excess":
                row["status"] = "blocked"
                row["blockers"] = ["Fixture blocked capability"]
        blocked_registry = CapabilityRegistry(raw_registry)
        blocked = compute_match_trust_closure(
            [self.bolt],
            registry=blocked_registry,
            profile="commander_duel",
            dynamic_capabilities=["damage.combat.excess"],
        )
        self.assertFalse(blocked["strict_capability_ready"])
        self.assertTrue(
            any(
                "damage.combat.excess" in blocker
                for blocker in blocked["blockers"]
            )
        )

    def test_runtime_component_description_keeps_defensive_lists(self):
        from unittest.mock import patch
        from quorune.semantic_runtime.components import runtime_component_registries

        registry = runtime_component_registries()[0]
        inventory = registry.inventory()
        expected = inventory[0]
        expected_fingerprint = registry.fingerprint
        handler_id = expected["handler_id"]
        with patch.object(registry, "inventory", side_effect=AssertionError("Full inventory was built")):
            description = registry.describe(handler_id)
            self.assertEqual(expected, description)
            description["rule_references"].append("fixture")
            description["capability_dependencies"].clear()
            self.assertEqual(expected, registry.describe(handler_id))
            self.assertIsNone(registry.describe("fixture.missing.handler"))
        self.assertEqual(inventory, registry.inventory())
        self.assertEqual(expected_fingerprint, registry.fingerprint)


    def test_deck_preflight_registers_and_reloads_complete_basic_land_mana(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        commander = "Mishra, Eminent One"
        deck = DeckDefinition("Basic-land admission witness",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Mountain", 49), DeckEntry("Swamp", 50)],
            [commander])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            registry = SemanticRegistry(path)
            report = semantic_preflight(self.db, deck, registry=registry)
            rows = {row["name"]: row for row in report["cards"]}
            reopened = SemanticRegistry(path)
            for name in ("Mountain", "Swamp"):
                with self.subTest(name=name):
                    row = rows[name]
                    self.assertTrue(row["card_program_strict_capability_ready"], row["unresolved"])
                    self.assertEqual("capability_closed", row["card_program_trust_basis"])
                    oid = self.db.lookup(name, fuzzy=False).oracle_id
                    program = reopened.card_program_for_oracle(oid)
                    self.assertIsNotNone(program)
                    self.assertEqual(row["card_program_fingerprint"], program.fingerprint)
                    self.assertEqual(["intrinsic_ability"], [ability.event for ability in program.abilities])

    def test_mixed_land_registration_retains_intrinsic_mana_with_entry(self):
        from dataclasses import replace
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from capability_registry_support import registry_without_cap_transitive
        from common import register_current_fixture_programs
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY

        cases = (
            (self.db.lookup("Contaminated Aquifer", fuzzy=False), {"island": "U", "swamp": "B"}),
            (self.db.lookup("Idyllic Beachfront", fuzzy=False), {"plains": "W", "island": "U"}),
            (self.db.lookup("Sunlit Marsh", fuzzy=False), {"plains": "W", "swamp": "B"}),
        )
        deck = DeckDefinition("Intrinsic mana and tapped entry",
                              [DeckEntry("Contaminated Aquifer"), DeckEntry("Idyllic Beachfront"),
                               DeckEntry("Sunlit Marsh")], [])
        without_mana = registry_without_cap_transitive(
            DEFAULT_CAPABILITY_REGISTRY, "mana.intrinsic.basic_land_type",
        )
        exercised = set()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            registry = SemanticRegistry(path)
            report = semantic_preflight(self.db, deck, registry=registry)
            before = path.read_bytes()
            reopened = SemanticRegistry(path)
            repeated = semantic_preflight(self.db, deck, registry=reopened)
            self.assertEqual(before, path.read_bytes())
            rows = {row["name"]: row for row in report["cards"]}
            repeated_rows = {row["name"]: row for row in repeated["cards"]}
            for record, expected in cases:
                with self.subTest(card=record.name):
                    row = rows[record.name]
                    self.assertEqual("fully_playable", row["status"], row["unresolved"])
                    self.assertTrue(row["source_hash_match"])
                    self.assertEqual("capability_closed", row["card_program_trust_basis"])
                    program = reopened.card_program_for_oracle(record.oracle_id)
                    self.assertEqual(row["card_program_fingerprint"], program.fingerprint)
                    self.assertEqual(repeated_rows[record.name]["card_program_fingerprint"], program.fingerprint)
                    binding = row["card_program_runtime_binding"]
                    self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                    self.assertCountEqual(
                        ["static:front:n2", *(f"static:front:intrinsic-mana-{t}" for t in expected)],
                        [item["ability_id"] for item in binding["ability_bindings"]],
                    )
                    entry, = (p for p in program.abilities if p.event == "zone.change")
                    self.assertEqual("zone-entry-state-self-tapped-v1", entry.provenance["template_id"])
                    self.assertEqual("replacement.zone.entry-state.v1", entry.handlers[0]["handler_id"])
                    self.assertTrue(entry.handlers[0]["instruction"]["tapped"])
                    forms = [p.provenance for p in program.abilities if p.event == "intrinsic_ability"]
                    self.assertCountEqual(
                        [("front", "type_line", subtype, symbol) for subtype, symbol in expected.items()],
                        [(p["face_id"], p["source_kind"], p["card_form_descriptor"]["basic_land_type"],
                          p["card_form_descriptor"]["mana_symbol"]) for p in forms],
                    )
                    # Upgrade a previously saved entry-only registry, but never
                    # use an override or stale source as the missing sibling's proof.
                    stale = replace(entry, provenance={**entry.provenance, "source_oracle_hash": "0" * 64})
                    overlay = replace(entry, provenance={**entry.provenance, "authored_by": "reviewed-entry-fixture"})
                    for stored, count in ((entry, 3), (stale, 1), (overlay, 1)):
                        prior = SemanticRegistry()
                        prior.put(stored)
                        register_current_fixture_programs(self.db, prior, (record,))
                        self.assertEqual(stored.to_dict(), prior.get(entry.key).to_dict())
                        self.assertEqual(count, len(prior.programs_for_oracle(record.oracle_id)))
                    blocked = SemanticRegistry()
                    register_current_fixture_programs(self.db, blocked, (record,), capability_registry=without_mana)
                    self.assertFalse(any(p.event == "intrinsic_ability"
                                         for p in blocked.programs_for_oracle(record.oracle_id)))
                    exercised.add(record.oracle_id)
        self.assertEqual({"c27b771d-b5ec-459a-a101-f078cb8d0184", "0aea7e5d-40d7-46c7-a8a6-479cb8061e49",
                          "a5e5a259-5fa7-4b01-93cb-a2b4aaf80927"}, exercised)

    def test_mixed_land_registration_requires_complete_current_ordinary_programs(self):
        from dataclasses import replace

        from common import register_current_fixture_programs
        from quorune.card_programs.adapters import retain_card_form_programs
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticProgram
        from quorune.util import stable_json

        record = self.db.lookup("Xander's Lounge", fuzzy=False)
        arguments = {"capability_registry": self.capabilities, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **arguments)
        compiled = compile_card_program(self.db, record, trust_level="trusted", **arguments)
        self.assertEqual("capability_closed", compiled.trust_closure["trust_basis"])
        programs = {p.ability_id: p for p in compiled.abilities}
        self.assertEqual({
            "ability:ab3", "ability:catalog:front:ab3", "static:front:n2",
            "static:front:intrinsic-mana-island", "static:front:intrinsic-mana-swamp",
            "static:front:intrinsic-mana-mountain",
        }, set(programs))
        entry = programs["static:front:n2"]
        cycling = programs["ability:ab3"]
        catalog = programs["ability:catalog:front:ab3"]
        self.assertEqual("provisional", catalog.trust_level)
        ordinary = (entry, cycling, catalog)
        registry = SemanticRegistry()
        register_current_fixture_programs(self.db, registry, (record,))
        self.assertEqual(programs, {p.ability_id: p for p in registry.programs_for_oracle(record.oracle_id)})

        # Both the lowered candidates and the actual registry must independently
        # equal the original declarations. Matching just keys, counts or source
        # spans would admit the changed siblings below.
        altered = replace(cycling, provenance={**cycling.provenance, "source_rulings_hash": "0" * 64})
        changed_catalog = replace(catalog, label="different discovery carrier")
        partial = programs["static:front:intrinsic-mana-island"]
        wire = copy.deepcopy(entry.to_dict())
        self.assertIs(type(wire["provenance"]["source_span"]["line"]), int)
        self.assertEqual(2, wire["provenance"]["source_span"]["line"])
        wire["provenance"]["source_span"]["line"] = 2.0
        changed_span = SemanticProgram.from_dict(json.loads(json.dumps(wire)))
        self.assertIs(type(changed_span.provenance["source_span"]["line"]), float)
        self.assertNotEqual(stable_json(entry.to_dict()), stable_json(changed_span.to_dict()))
        for case, lowered, stored in (
            ("absent trigger or activation", (entry, catalog), (entry, catalog)),
            ("absent catalog", (entry, cycling), (entry, cycling)),
            ("duplicate key", (entry, cycling, cycling), ordinary),
            ("source drift", (entry, altered, catalog), (entry, altered, catalog)),
            ("reviewed overlay", ordinary, (entry, altered, catalog)),
            ("changed carrier", ordinary, (entry, cycling, changed_catalog)),
            ("stored floating line", ordinary, (changed_span, cycling, catalog)),
            ("lowered floating line", (changed_span, cycling, catalog), ordinary),
            ("extra form", ordinary, (*ordinary, partial)),
        ):
            with self.subTest(case=case):
                candidate = SemanticRegistry(include_builtin_packs=False)
                for program in stored:
                    candidate.put(program)
                before = stable_json({p.key: p.to_dict() for p in stored})
                retain_card_form_programs(self.db, record, ir, candidate, lowered, **arguments)
                after = candidate.programs_for_oracle(record.oracle_id)
                self.assertEqual(before, stable_json({p.key: p.to_dict() for p in after}))

    def test_mixed_land_preflight_preserves_partial_and_reviewed_registry_gaps(self):
        from dataclasses import replace
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.util import stable_json
        from scripts.deck_clause_audit import inspect_card

        record = self.db.lookup("Xander's Lounge", fuzzy=False)
        deck = DeckDefinition("Typed cycling land", [DeckEntry("Xander's Lounge")], [])
        compiled = compile_card_program(self.db, record, capability_registry=self.capabilities,
                                        capability_profile="commander_review", trust_level="trusted")
        programs = {p.ability_id: p for p in compiled.abilities}
        entry = programs["static:front:n2"]
        cycling = programs["ability:ab3"]
        catalog = programs["ability:catalog:front:ab3"]
        island = programs["static:front:intrinsic-mana-island"]
        ordinary = (entry, cycling, catalog)
        partial = (*ordinary, island)
        changed = (entry, cycling, replace(catalog, label="different discovery carrier"))
        override = replace(entry, provenance={**entry.provenance, "authored_by": "reviewed-entry-fixture"})
        reviewed = (override, cycling, catalog)
        for case, seed, expected in (
            ("cold", (), compiled.abilities),
            ("ordinary only", ordinary, compiled.abilities),
            ("partial", partial, partial),
            ("missing cycling with partial forms", (entry, catalog, island), partial),
            ("changed catalog", changed, changed),
            ("reviewed entry", reviewed, reviewed),
        ):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                path = Path(directory) / "registry.json"
                registry = SemanticRegistry(path)
                expected_wire = stable_json({p.key: p.to_dict() for p in expected})
                for program in seed:
                    registry.put(program)
                first, = semantic_preflight(self.db, deck, registry=registry)["cards"]
                saved = path.read_bytes()
                reopened = SemanticRegistry(path)
                repeated, = semantic_preflight(self.db, deck, registry=reopened)["cards"]
                self.assertEqual(saved, path.read_bytes())
                for candidate, row in ((registry, first), (reopened, repeated)):
                    actual = candidate.card_program_for_oracle(record.oracle_id)
                    self.assertEqual(first["card_program_fingerprint"], actual.fingerprint)
                    self.assertEqual(row["card_program_fingerprint"], actual.fingerprint)
                    self.assertEqual(expected_wire, stable_json({p.key: p.to_dict() for p in actual.abilities}))
                    self.assertEqual(["ability:catalog:front:ab3"],
                                     [p.ability_id for p in actual.abilities if p.trust_level == "provisional"])
                    issue = inspect_card(self.db, record, row, actual, self.capabilities)
                    if expected is compiled.abilities:
                        self.assertIsNone(issue)
                        bound = row["card_program_runtime_binding"]
                        self.assertTrue(bound["strict_capability_ready"])
                        self.assertEqual(6, len(bound["ability_bindings"]))
                        self.assertCountEqual(programs, [b["ability_id"] for b in bound["ability_bindings"]])
                    else:
                        self.assertIsNotNone(issue)
                        self.assertIn(["front", "front:n1", "intrinsic-basic-land-mana-reminder-v1"],
                                      issue["unmatched"])

    def test_vanilla_preflight_reloads_empty_current_card_program(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        deck = DeckDefinition("Vanilla retention", [DeckEntry("Grizzly Bears")], [])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            row, = semantic_preflight(self.db, deck, registry=SemanticRegistry(path))["cards"]
            program = SemanticRegistry(path).card_program_for_oracle(row["oracle_id"])
            self.assertEqual(row["card_program_fingerprint"], program.fingerprint)
            self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
            self.assertFalse(program.abilities)
            self.assertFalse(program.residuals)

    def test_retained_dryad_form_recompiles_identically_after_preflight_and_reload(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        dryad = self.db.lookup("Dryad Arbor", fuzzy=False)
        deck = DeckDefinition("Dryad Arbor form witness", [DeckEntry(dryad.name)], [])
        arguments = {
            "capability_registry": self.capabilities,
            "capability_profile": "commander_review",
        }
        empty = SemanticRegistry()
        expected = compile_best_available_card_program(self.db, dryad, semantic_registry=empty, **arguments)
        expected_provisional = compile_card_program(self.db, dryad, semantic_registry=empty, **arguments)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            registry = SemanticRegistry(path)
            first, = semantic_preflight(self.db, deck, registry=registry)["cards"]
            self.assertTrue(first["card_program_strict_capability_ready"], first["unresolved"])
            self.assertEqual("fully_playable", first["status"])
            before = path.read_bytes()

            for candidate in (registry, SemanticRegistry(path)):
                with self.subTest(reopened=candidate is not registry):
                    stored, = candidate.programs_for_oracle(dryad.oracle_id)
                    self.assertEqual("intrinsic_ability", stored.event)
                    self.assertIn("generated_card_form_rule", stored.coverage)
                    repeated = compile_best_available_card_program(
                        self.db, dryad, semantic_registry=candidate, **arguments,
                    )
                    self.assertEqual(expected.to_dict(), repeated.to_dict())
                    provisional = compile_card_program(
                        self.db, dryad, semantic_registry=candidate, **arguments,
                    )
                    self.assertEqual(expected_provisional.to_dict(), provisional.to_dict())
                    again, = semantic_preflight(self.db, deck, registry=candidate)["cards"]
                    self.assertEqual(first["card_program_fingerprint"], again["card_program_fingerprint"])
            self.assertEqual(before, path.read_bytes())

    def test_retained_card_form_conflicts_and_source_drift_still_fail_compilation(self):
        from dataclasses import replace

        from quorune.card_programs import CardProgramError
        from quorune.card_programs.adapters import compile_best_available_card_program

        dryad = self.db.lookup("Dryad Arbor", fuzzy=False)
        arguments = {
            "capability_registry": self.capabilities,
            "capability_profile": "commander_review",
        }
        registry = SemanticRegistry(include_builtin_packs=False)
        current = compile_best_available_card_program(self.db, dryad, semantic_registry=registry, **arguments)
        intrinsic, = current.abilities
        for changed in (
            replace(intrinsic, provenance={**intrinsic.provenance, "source_oracle_hash": "0" * 64}),
            replace(intrinsic, provenance={**intrinsic.provenance, "source_rulings_hash": "0" * 64}),
            replace(intrinsic, effects=[{"op": "draw", "player": "$controller", "count": 1}]),
        ):
            with self.subTest(changed=changed), self.assertRaisesRegex(CardProgramError, "Retained card-form ability.*conflicts"):
                registry.put(changed)
                compile_best_available_card_program(self.db, dryad, semantic_registry=registry, **arguments)

    def test_global_handler_and_component_inventory_is_capability_bound(self):
        status = runtime_component_status("commander_review")
        self.assertEqual(
            default_semantic_handler_registry().inventory(),
            [
                {
                    key: value
                    for key, value in row.items()
                    if key != "capability_closure"
                }
                for row in status["semantic_handlers"]
            ],
        )
        self.assertIn(
            "generic.fixed-player-counter-placement.v1",
            {
                row["handler_id"]
                for row in status["semantic_handlers"]
            },
        )
        self.assertIn(
            "generic.fixed-counter-placement-set.v1",
            {
                row["handler_id"]
                for row in status["semantic_handlers"]
            },
        )
        runtime_component_ids = [
            row["handler_id"] for row in status["runtime_components"]
        ]
        self.assertEqual(
            len(runtime_component_ids), len(set(runtime_component_ids))
        )
        self.assertIn(
            "replacement.zone.conditional-self-entry-counter.v1",
            runtime_component_ids,
        )
        component_families = {(row["handler_id"], row["family"]) for row in status["runtime_components"]}
        replicate, = (row for row in status["runtime_components"]
                      if row["handler_id"] == "casting.replicate.artifact-grant.v1")
        self.assertEqual("continuous.ability.grant_artifact_spells_replicate_2u", replicate["family"])
        self.assertCountEqual(
            ("casting.additional_cost.replicate_fixed_mana", replicate["family"]),
            replicate["capability_dependencies"],
        )
        self.assertIn(
            ("modification.cast-cost.untapped-mana-floor.v1", "casting.cost.minimum_mana.untapped_source"),
            component_families,
        )
        self.assertIn(
            ("participation.untap-step.choose-type.v1", "participation.untap_step.choose_type"),
            component_families,
        )
        self.assertIn(
            ("replacement.zone.linked-entry-pair.v4", "replacement.zone.linked_entry_player_pair"),
            component_families,
        )
        self.assertIn(("prevention.damage.half_rounded_up.v1", "prevention.damage.fixed"), component_families)
        self.assertIn(
            ("continuous.characteristics.linked-exile-modifier.v1", "continuous.characteristics.linked_exile_modifier"),
            component_families,
        )
        self.assertIn(
            ("participation.draw-step.command-emblem.v1", "participation.draw_step.command_emblem"),
            component_families,
        )
        self.assertIn(
            "replacement.counter.quantity.v2",
            {
                row["handler_id"]
                for row in status["runtime_components"]
            },
        )
        reviewed_components = {
            "ability.static.first-face-down-cast-discount.v1": (
                "ability.static.first_face_down_cast_discount",
                ("casting.cost.static_face_down_creature_reduction", "casting.cost.modifier.fixed_query"),
            ),
            "activation.price.zero-cycling-alt-cost.v1": (
                "activation.cycling.hand",
                ("activation.cycling.hand", "continuous.characteristics.fixed_public_state"),
            ),
            "casting.kicker.variable-mana.v1": (
                "casting.kicker.variable_mana",
                ("casting.kicker.fixed_mana", "casting.kicker.positive_generic_x"),
            ),
            "modification.cast-cost.self-creature-type-count.v1": (
                "casting.cost.modifier.self_creature_type_count",
                ("casting.cost.self_public_reduction",),
            ),
            "permission.cast.tap-permanents-flash.v1": (
                "permission.cast.tap_permanents_flash",
                ("timing.cast.tap_permanents_flash", "timing.cast.printed_flash", "casting.additional_cost.fixed_tap"),
            ),
            "continuous.ability.hand-zone-cycling-grant.v1": (
                "continuous.ability.hand_zone_cycling_grant",
                ("continuous.ability.hand_zone_cycling_grant", "activation.cycling.hand",
                 "zone.draw.library_to_hand", "continuous.characteristics.fixed_public_state"),
            ),
            "replacement.zone.static-source-damage-death-exile.v1": (
                "replacement.zone.static_source_damage_death_exile",
                ("zone.change.static_source_damage_death_exile", "zone.change.destination_replacement",
                 "trigger.event.source_damage_death_history"),
            ),
            "replacement.zone.entry-linked-life.v1": (
                "replacement.zone.entry_linked_life",
                ("artifact.etb_pay_any_life_linked_token_factory", "life.change.effect",
                 "token.creation.fixed_definition"),
            ),
            "replacement.draw.result.opponent_top_face_down_linked_play.v1": (
                "replacement.draw.opponent_top_face_down_linked_play",
                ("replacement.draw.exile_opponent_top_face_down_linked_play",
                 "zone.draw.result_generated_ordering", "zone.exile.linked_ability_pair",
                 "zone.exile.linked_landfall_play", "zone.change.destination_replacement"),
            ),
            "rule.spell.demonstrate.battlefield-grant.v1": (
                "static.spell_grant.controlled_creatures_demonstrate",
                ("static.spell_grant.controlled_creatures_demonstrate", "keyword.demonstrate.intrinsic",
                 "stack.copy.cast_event_spell", "trigger.event.normalized_spell_cast",
                 "trigger.effect.fixed_event", "trigger.placement.apnap"),
            ),
        }
        by_handler = {row["handler_id"]: row for row in status["runtime_components"]}
        for handler, (family, dependencies) in reviewed_components.items():
            with self.subTest(handler=handler):
                row = by_handler[handler]
                self.assertEqual(family, row["family"])
                self.assertCountEqual(dependencies, row["capability_dependencies"])
                self.assertTrue(row["capability_closure"]["trusted"])
        self.assertEqual(
            {
                *(family for family, _ in reviewed_components.values()),
                "ability.static.controlled_creature_damaged_trigger_multiplier",
                "ability.static.face_down_cost_reduction",
                "ability.static.turn_face_up_trigger_multiplier",
                "casting.disguise.variable_x",
                "casting.megamorph.variable_x",
                "casting.morph.variable_x",
                "casting.permission.source_graveyard_subtype_retrace",
                "continuous.ability.graveyard_encore_mv_grant",
                "continuous.anthem.cards_drawn_this_turn",
                "continuous.subtype_goad_anthem",
                "replacement.explore.quantity",
                "replacement.life.radiation_loss_to_gain",
                "activation.cost.modifier.fixed_generic",
                "selection.cascade.land_tapped",
                "random.die.pay_life_adjust_one",
                "zone.draw.replacement.controller_library_choice",
                "ability.activated.catalog",
                "ability.static.cant_crew_vehicles",
                "deck.construction.designated",
                "ability.activated.class-level",
                "ability.activated.mana.artifact-hand-reveal",
                "ability.activated.mana.color-set",
                "ability.activated.mana.linked-hand-colors",
                "ability.activated.mana.linked-graveyard-colors",
                "ability.activated.mana.exert-source",
                "ability.activated.mana.forage-combination",
                "casting.flashback.owned_commander_reduction",
                "ability.activated.mana.whole-hand-sacrifice",
                "ability.activated.mana.commander-entry-counters",
                "ability.activated.mana.commander-identity",
                "ability.activated.mana.commander-spend-scry",
                "mana.activated.storage_split",
                "ability.activated.mana.commander-type-scry",
                "ability.activated.mana.fixed-output",
                "ability.activated.mana.land-potential",
                "ability.activated.mana.luck-counter-color",
                "ability.activated.mana.public-quantity",
                "ability.activated.mana.source-chosen-color",
                "ability.activated.mana.land-play-output",
                "mana.production.token_tap_life_combination",
                "mana.production.exile_controlled_creature_value_plus_one",
                "ability.activated.fixed-counter-keyword",
                "ability.activated.cycling",
                "ability.activated.crew",
                "ability.activated.encore",
                "ability.activated.ninjutsu",
                "ability.activated.station",
                "ability.activated.self_zone_move",
                "ability.activated.unearth",
                "continuous.ability.battlefield_creature_activation_grant",
                "continuous.ability.controller_graveyard_artifact_activation_grant",
                "continuous.ability.graveyard_creature_activation_grant",
                "continuous.ability.opponent_creature_activation_grant",
                "continuous.ability.graveyard_unearth_grant",
                "continuous.ability.hand_ninjutsu_grant",
                "ability.enchant.linked_graveyard_creature",
                "ability.static.enchant",
                "ability.static.enchant.typed",
                "ability.static.flash",
                "ability.static.conditional_flash",
                "ability.static.self_cast_restriction",
                "ability.static.declare_attackers_cast_restriction",
                "ability.static.all_creature_types_characteristic_definition",
                "ability.static.all_colors_characteristic_definition",
                "continuous.characteristics.off_battlefield_self_creature",
                "continuous.characteristics.all_nonbasic_land_types",
                "continuous.characteristics.fixed_creature_subtypes_definition",
                "ability.static.ascend",
                "ability.static.colorless_characteristic_definition",
                "ability.static.counter_maximum",
                "ability.static.legend_rule_exemption",
                "ability.static.conditional_keyword",
                "ability.static.declaration_cost",
                "ability.static.declaration_requirement",
                "ability.static.attached_untap_restraint",
                "ability.static.crew_power_bonus",
                "ability.static.crew_and_saddle_power_bonus",
                "ability.static.crew_toughness_contribution",
                "ability.static.enchanted_player_attack_requirement",
                "ability.static.bound_declaration_rules",
                "ability.static.attached_activation_rule",
                "ability.static.declaration_restriction",
                "ability.static.declaration_restriction_component",
                "ability.static.landwalk_block_permission",
                "ability.static.bounded_block_as_though",
                "ability.static.counter_prohibition",
                "ability.static.defender_permission",
                "combat.attack.permission.enchanted_creature_as_haste",
                "ability.static.block_capacity",
                "ability.static.as_unblocked_assignment",
                "ability.static.toughness_assignment",
                "ability.static.attached_goad",
                "deck.construction.copy_limit",
                "ability.static.dynamic_power_toughness",
                "ability.static.component_scope",
                "ability.static.protection",
                "ability.static.player_target_protection",
                "ability.static.controller_turn_player_hexproof",
                "ability.static.controller_opponent_protection",
                "ability.static.triggered_token_movement_prohibition",
                "ability.static.enduring_story_subtype_multiplier",
                "ability.static.storied",
                "ability.static.venture_limit",
                "ability.static.start_your_engines",
                "ability.static.prototype",
                "ability.static.mutate",
                "ability.static.fuse",
                "ability.static.enlist",
                "ability.static.exert_attack",
                "ability.activated.graveyard_copy_keyword",
                "ability.static.partner_with",
                "ability.static.query_characteristic_modifier",
                "ability.static.query_power_toughness_definition",
                "ability.static.toxic",
                "ability.static.umbra_armor",
                "ability.static.trigger_multiplier",
                "ability.static.trigger_participation",
                "ability.static.trigger_prohibition",
                "ability.trigger.bushido",
                "ability.trigger.rampage",
                "ability.trigger.battle_cry",
                "ability.trigger.cascade",
                "ability.trigger.dethrone",
                "ability.trigger.exalted",
                "ability.trigger.flanking",
                "ability.trigger.melee",
                "ability.trigger.mentor",
                "ability.trigger.prowess",
                "ability.trigger.renown",
                "ability.trigger.storm",
                "ability.trigger.commander_cast_copy",
                "ability.trigger.training",
                "ability.trigger.decayed",
                "ability.trigger.ward",
                "casting.alternative-cost.fixed-public",
                "casting.alternative-cost.fixed-battlefield-grant",
                "casting.additional.paid_entry_copy",
                "casting.bestow.fixed_mana",
                "casting.impending.fixed_mana",
                "casting.cost.blitz_commander_history_reduction",
                "casting.cost.minimum_mana.untapped_source",
                "casting.cost.modifier.fixed_query",
                "casting.cost.command_or_battlefield_other_subtype",
                "cost.modification.controller_plot_generic",
                "casting.cost.optional_life_colored_reduction",
                "casting.permission.source_once_per_turn",
                "casting.permission.source_graveyard_exile",
                "casting.permission.source_graveyard_permanent_types",
                "casting.permission.own_turn_creature_graveyard_three_other_exile",
                "casting.permission.source_graveyard_retrace",
                "casting.permission.source_tapped_entry",
                "casting.permission.command_owned_graveyard",
                "casting.permission.source_current_mill",
                "casting.permission.source_library_arrival_shared_turn",
                "casting.permission.source_nonbattlefield_arrival",
                "casting.cost.targeted_fixed_generic",
                "casting.cost.modifier.self_public",
                "casting.disguise.fixed_mana",
                "casting.evoke.fixed_mana",
                "casting.evoke.fixed_hand_exile",
                "casting.flashback.fixed_mana",
                "casting.harmonize.fixed_announced_x",
                "casting.harmonize.fixed_mana",
                "casting.flashback.fixed_creature_sacrifice",
                "casting.kicker.fixed_mana",
                "casting.kicker.fixed_nonmana",
                "casting.multikicker.fixed_mana",
                "casting.additional_cost.replicate_fixed_mana",
                "casting.cost.splice",
                "casting.additional_cost.conspire_fixed_tap",
                "casting.additional_cost.casualty_fixed",
                "casting.additional_cost.bargain",
                "casting.additional_cost.per_target_fixed_mana",
                "casting.alternative_cost.emerge_fixed_mana",
                "casting.additional_cost.offering",
                "casting.evoke.granted_from_hand_type_filter",
                "casting.lifecycle.battlefield_blitz_grant",
                "casting.lifecycle.disturb_fixed_mana",
                "casting.lifecycle.more_than_meets_the_eye_fixed_mana",
                "casting.lifecycle.source_granted_escape",
                "zone.change.self_graveyard_exile",
                "replacement.zone.self-graveyard-library-shuffle",
                "casting.lifecycle.fixed_public",
                "casting.lifecycle.cipher",
                "casting.lifecycle.paradigm",
                "continuous.ability.cipher_encoding",
                "continuous.ability.grant_artifact_spells_replicate_2u",
                "casting.madness.trigger",
                "casting.megamorph.fixed_mana",
                "casting.morph.fixed_mana",
                "casting.morph.fixed_nonmana",
                "casting.payment.affinity",
                "casting.payment.affinity_artifacts",
                "casting.payment.convoke",
                "casting.payment.assist",
                "casting.payment.delve",
                "casting.payment.improvise",
                "combat.block.self-counter-prohibition",
                "combat.defender_permission.current_attachment",
                "combat.defender_permission.current_numeric",
                "continuous.fixed_query_ability_grant",
                "continuous.fixed_query_characteristic_grant",
                "continuous.fixed_query_keyword_grant",
                "continuous.counter_placement_keyword_grant",
                "continuous.ability.commander_permanent_keywords",
                "continuous.opponent_keyword_prohibition",
                "continuous.attached.fixed_characteristics",
                "continuous.attached.combat_counterpart_first_strike",
                "continuous.attached.planeswalker_combat_loyalty",
                "continuous.attached.qualified_characteristics",
                "continuous.attached.source_chosen_color_protection",
                "continuous.attached.commander_complement_protection",
                "continuous.soulbond.paired_grant",
                "continuous.characteristics.fixed_public_state",
                "continuous.characteristics.conditional_creature_type_removal",
                "continuous.characteristics.graveyard_public_state",
                "continuous.ability.graveyard_query_grant",
                "continuous.ability.combat_counterpart_lifelink",
                "continuous.ability.fixed_composite_grant",
                "continuous.characteristics.fixed_type_replacement",
                "continuous.characteristics.cross_zone_chosen_creature_type",
                "continuous.characteristics.cross_zone_type_addition",
                "continuous.color.all_cards_spells_permanents_colorless",
                "continuous.characteristics.self_chosen_creature_type_addition",
                "continuous.characteristics.controlled_chosen_creature_subtype",
                "continuous.ability.fixed_subtype_composite_grant",
                "continuous.ability.graveyard_conditional_grant",
                "continuous.characteristics.fixed_public_setting",
                "continuous.characteristics.controlled_enchantment_animation",
                "continuous.characteristics.fixed_nonowner_creature_modifier",
                "continuous.characteristics.fixed_opponent_base_toughness",
                "continuous.resolution.land_animation_granted_live_base_stats",
                "continuous.characteristics.enchanted_player_query",
                "continuous.ability.disjoint_negative_keyword_grant",
                "continuous.control.attached_source",
                "continuous.ability.fixed_public_state_grant",
                "continuous.ability.spell_payment_grant",
                "continuous.ability.battlefield_cascade_grant",
                "continuous.ability.battlefield_ripple_grant",
                "continuous.ability.nontoken_riot_grant",
                "continuous.ability.other_spider_riot_grant",
                "continuous.ability.conditional_stack_cascade",
                "continuous.command_spell_storm",
                "continuous.ability.conditional_flash",
                "continuous.ability.owned_off_battlefield_flash",
                "continuous.ability.public_state_color_grant",
                "continuous.declaration.public_state",
                "continuous.defender_permission.public_state",
                "continuous.as_unblocked_assignment.public_state",
                "continuous.block_capacity.public_state",
                "continuous.characteristics.chosen_designation",
                "continuous.characteristics.conditional_chosen_designation",
                "continuous.characteristics.linked_color_protection",
                "continuous.characteristics.linked_exile_creature",
                "continuous.characteristics.linked_exile_modifier",
                "continuous.ability.linked_exile_activations",
                "continuous.ability.linked_self_exile_activations",
                "continuous.characteristics.linked_card_type_protection",
                "continuous.characteristics.linked_player_protection",
                "continuous.characteristics.leveler_bands",
                "continuous.characteristics.station_symbols",
                "continuous.fixed_query_power_toughness_anthem",
                "continuous.quantified_query_power_toughness_anthem",
                "continuous.recipient_quantity_power_toughness_anthem",
                "continuous.recipient_shared_type_power_toughness_anthem",
                "continuous.recipient_shared_name_power_toughness_anthem",
                "continuous.fixed_power_toughness_anthem",
                "continuous.basic_land_type.add_all_lands",
                "continuous.basic_land_type.fixed_addition",
                "continuous.basic_land_type.fixed_setting",
                "action.draw.reveal_first",
                "action.draw.miracle_reveal",
                "casting.miracle.trigger",
                "modification.activation.loyalty-cost",
                "prevention.damage.all",
                "prevention.damage.controller-twice-mill",
                "prevention.damage.static-self-triggered-reflection",
                "prevention.damage.static-source-incarnation-counter",
                "prevention.damage.other-controlled-creature-counters",
                "prevention.damage.fixed",
                "prevention.damage.fixed_self_counter",
                "prohibition.combat.goad",
                "participation.draw_step.command_emblem",
                "participation.untap_step.static",
                "participation.turn_step.skip",
                "untap.phasing.keyword",
                "participation.untap_step.choose_type",
                "participation.untap_step.fixed_selection_limit",
                "permission.action.static",
                "permission.action.library-search-control",
                "permission.action.library-search-rule",
                "permission.cast.self-zone",
                "permission.cast.classic_flash_cleanup",
                "timing.cast.commander_target_flash",
                "permission.cast.mana_surcharge_flash",
                "state_query.devotion.fixed_increase",
                "replacement.counter.quantity",
                "replacement.damage.quantity",
                "replacement.mill.amount.v1",
                "replacement.damage.redirection.static",
                "replacement.damage.result.life_floor",
                "replacement.draw.dredge",
                "replacement.zone.kicked_entry",
                "replacement.multikicker.named_entry_counters",
                "replacement.zone.madness_discard",
                "replacement.draw.instruction_quantity",
                "replacement.draw.result_quantity",
                "replacement.draw.result_recipient",
                "replacement.draw.discard_result",
                "replacement.draw.exile_turn_play_result",
                "replacement.draw.win_empty_library_result",
                "replacement.fixed_additional_token",
                "replacement.token_quantity",
                "replacement.token.creature_definition",
                "token.creation.choose_creature_definition_replacement",
                "replacement.token.predefined_artifact_set",
                "replacement.life.gain.addition",
                "replacement.life.gain.to_loss",
                "replacement.life.gain.multiplier",
                "replacement.life.loss.multiplier",
                "replacement.random.controller_extra_ignore_lowest",
                "life.gain.prohibition",
                "life.total.prohibition",
                "damage.prevention.prohibition",
                "replacement.zone.destination",
                "replacement.zone.entry_state",
                "replacement.zone.external_entry_counter",
                "replacement.zone.entry_designation",
                "zone.entry.linked_basic_land_type",
                "replacement.zone.entry_card_name",
                "replacement.zone.entry_control_opponent",
                "replacement.zone.linked_entry_opponent",
                "replacement.zone.linked_entry_player",
                "replacement.zone.linked_entry_player_pair",
                "replacement.zone.counted_entry_opponent",
                "replacement.zone.entry_color_exclusion",
                "replacement.zone.entry_copy",
                "replacement.zone.linked-graveyard-exile",
                "replacement.zone.entry_reveal_hand",
                "replacement.zone.entry_tapped_rad_choice",
                "replacement.zone.entry_land_discard",
                "replacement.stack.spell-copy",
                "replacement.zone.amplify",
                "replacement.zone.conditional-self-entry-counter",
                "replacement.zone.dynamic-self-entry-counter",
                "replacement.zone.entry-counter-transfer",
                "zone.change.opponent_discard_to_battlefield",
                "replacement.zone.read-ahead-entry-choice",
                "replacement.zone.riot-entry-choice",
                "replacement.zone.tribute-entry",
                "replacement.zone.devour",
                "replacement.zone.prepared_entry",
                "ability.static.target_prohibition",
                "ability.static.target_requirement",
                "replacement.zone.keyword-counter-entry-choice",
                "replacement.zone.self-entry-counter",
                "replacement.zone.sunburst",
                "rule.cast.static",
                "rule.zone.battlefield-entry-prohibition",
                "rule.attachment.face-up-prohibition",
                "rule.player.static_match_outcome_restriction",
                "rule.stack.split_second",
                "rule.cleanup.no_maximum_hand_size",
                "rule.mana.step_color_retention",
                "permanent.transform.opponent_designation",
                "rule.cleanup.fixed_hand_size_adjustment",
                "rule.cleanup.fixed_hand_size_setting",
                "continuous.characteristics.controller_experience_stats",
                "continuous.ability.chosen_name_land_mana",
                "restriction.activation.chosen_name_nonmana",
                "restriction.activation.fixed_public",
                "permission.activation.boast_twice",
                "restriction.draw.maximum_per_turn",
                "casting.bestow.variable_mana",
                "casting.cost.modifier.chosen_name_generic_increase",
                "casting.permission.source_once_graveyard_mv3_death_exile_life",
                "continuous.ability.artifact_equipment_conversion_grant",
                "continuous.ability.hand_warp_grant",
                "mana.payment.black_to_phyrexian_life",
                "prevention.damage.source-controller-opponents-mill",
                "replacement.damage.self_combat_counters_mill",
                "replacement.draw.linked_exile_turn_play_result",
                "replacement.zone.effect_discard_library_top",
                "replacement.zone.entry_basic_land_sacrifice",
                "replacement.zone.noncast_creature_entry_exile",
                "replacement.zone.self-death-owner-library",
            },
            {row["family"] for row in status["runtime_components"]},
        )
        self.assertTrue(status["strict_capability_ready"])
        # Preserve fail-closed assertion when any component dependency is blocked.
        from unittest.mock import patch
        from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
        dep_id = status["runtime_components"][0]["capability_dependencies"][0]
        raw_registry = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        by_id = {row["id"]: row for row in raw_registry["capabilities"]}
        blocked_ids = {dep_id}
        changed = True
        while changed:
            changed = False
            for row in raw_registry["capabilities"]:
                if row["id"] not in blocked_ids and blocked_ids.intersection(row.get("dependencies", ())):
                    blocked_ids.add(row["id"])
                    changed = True
        for cid in blocked_ids:
            by_id[cid]["status"] = "blocked"
            by_id[cid]["blockers"] = ["Fixture blocked capability"]
        with patch("quorune.card_programs.commands.load_default_capability_registry",
                   return_value=CapabilityRegistry(raw_registry)):
            blocked_status = runtime_component_status("commander_review")
        self.assertFalse(blocked_status["strict_capability_ready"])
        self.assertTrue(
            all(
                row["capability_closure"]["registry_fingerprint"]
                == status["capability_registry_fingerprint"]
                for row in [
                    *status["semantic_handlers"],
                    *status["runtime_components"],
                ]
            )
        )

    def test_runtime_binding_fails_closed_on_stale_closure(self):
        ability = copy.deepcopy(self.bolt.abilities[0])
        ability.capability_closure["fingerprint"] = "0" * 64
        binding = bind_semantic_program_runtime(
            ability,
            capability_registry=self.capabilities,
            profile="commander_duel",
        )
        self.assertIn(
            "capability:closure_binding_mismatch",
            binding["blockers"],
        )
        self.assertFalse(binding["strict"])
        self.assertEqual(
            self.capabilities.evidence_fingerprint,
            binding["capability_evidence_fingerprint"],
        )

    def test_registered_handler_dependency_cannot_hide_in_legacy_program(self):
        program = next(
            value
            for value in SemanticRegistry().programs()
            if any(effect.get("op") == "draw" for effect in value.effects)
        )
        binding = bind_semantic_program_runtime(
            program,
            capability_registry=self.capabilities,
            profile="commander_review",
        )
        self.assertIn(
            "capability:undeclared_runtime_dependency:zone.draw.library_to_hand",
            binding["blockers"],
        )
        self.assertIn(
            "capability:legacy_runtime_dependencies_unbound",
            binding["blockers"],
        )

    def test_structural_catalog_binding_validates_metadata_without_excusing_rules(self):
        from dataclasses import fields, replace

        record = replace(
            _bolt(), type_line="Land", oracle_text=(
                "{T}, Pay 1 life, Sacrifice this land: Search your library for "
                "a Plains or Island card, put it onto the battlefield, then shuffle."
            ),
        )
        catalog = with_activated_ability_catalog(
            record, (), carrier_provenance={
                "source_oracle_hash": "a" * 64,
                "source_rulings_hash": "b" * 64,
                "authored_by": "fixture-compiler",
                "review_status": "generated_review_required",
            },
        )[0]
        binding = bind_semantic_program_runtime(
            catalog, capability_registry=self.capabilities,
            profile="commander_review",
        )
        self.assertTrue(binding["strict"], binding["blockers"])
        self.assertFalse(binding["compatibility_path"])
        self.assertEqual([], binding["required_registered_capabilities"])

        # Use untrusted input objects so the binding boundary itself is tested,
        # rather than relying on SemanticProgram's earlier descriptor check.
        catalog_fields = {field.name: getattr(catalog, field.name) for field in fields(catalog)}
        descriptor = copy.deepcopy(dict(catalog.handlers[0]))
        for change in (
            {"schema_version": 999},
            {"event": "resolve"},
            {"ability": {**descriptor["ability"], "unknown": True}},
        ):
            with self.subTest(change=change):
                malformed = SimpleNamespace(**{
                    **catalog_fields,
                    "handlers": ({**descriptor, **change},),
                })
                rejected = bind_semantic_program_runtime(
                    malformed, capability_registry=self.capabilities,
                    profile="commander_review",
                )
                self.assertFalse(rejected["strict"])
                self.assertTrue(rejected["blockers"])

        for change in (
            {"ability_id": "ability:ab1"},
            {"effects": ({"op": "draw", "count": 1},)},
        ):
            with self.subTest(change=change):
                behavioral = SimpleNamespace(**{
                    **catalog_fields, **change,
                })
                rejected = bind_semantic_program_runtime(
                    behavioral, capability_registry=self.capabilities,
                    profile="commander_review",
                )
                self.assertFalse(rejected["strict"])
                if "effects" in change:
                    self.assertIn(
                        "capability:undeclared_runtime_dependency:zone.draw.library_to_hand",
                        rejected["blockers"],
                    )


if __name__ == "__main__":
    unittest.main()
