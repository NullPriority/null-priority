"""B3 Wave 3 live audit tests for non-B13 CR 702 small review files.

Covers newly-implemented rules promoted in scratch/B3w3_promotions.json:
- CR 702.103c: bestowed Aura spell copies (positive, negative, interaction, replay)
- CR 702.103g: bestow phase-out/phase-in attachment restoration (positive, negative, replay)
- CR 702.100b: evolve derived `creature.evolved` event (positive, negative, interaction)

And pins current fail-closed leftovers so promotions never overclaim:
- CR 702.44c / 702.43a: `counter.producer.modular_sunburst` promoted to trusted (and fails closed when stripped/demoted)
- CR 702.123b: multiple Fabricate instances in one clause remain unlowered
- CR 702.103a: nonordinary Bestow costs remain outside the closed grammar (while variable-mana Bestow compiles exact)
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.bestow import (
    BESTOW_CAST_OPTION_ID,
    VARIABLE_BESTOW_CAPABILITY_ID,
    bestow_copy_fields,
    stack_spell_is_bestowed,
)
from quorune.carddb import CardDatabase
from quorune.compiler.bestow_nodes import fixed_mana_bestow_keyword_node
from quorune.compiler.ir_model import SourceSpan
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import StateInvariantError
from quorune.evolve import EVOLVED_EVENT
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from scripts.build_test_database import build_fixture_database


def _bestow_db(directory: str) -> CardDatabase:
    path = Path(directory) / "b3w3-bestow.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "bestow-cards.json",
        ],
        path,
    )
    return CardDatabase(path)


def _nyxborn_hydra_db(directory: str) -> CardDatabase:
    path = Path(directory) / "b3w3-nyxborn-hydra.sqlite3"
    build_fixture_database(
        [ROOT / "tests" / "fixtures" / "fam-p1-nyxborn-hydra.json"],
        path,
    )
    return CardDatabase(path)


def _evolve_db(directory: str) -> CardDatabase:
    path = Path(directory) / "b3w3-evolve.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT / "tests" / "fixtures" / "evolve-cards.json",
        ],
        path,
    )
    return CardDatabase(path)


def _modular_db(directory: str) -> CardDatabase:
    path = Path(directory) / "b3w3-modular.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "modular-cards.json",
        ],
        path,
    )
    return CardDatabase(path)


class B3W3BestowCopyAndPhasingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _bestow_db(cls.temporary.name)
        cls.hydra_db = _nyxborn_hydra_db(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.hydra_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        for name in ("Leafcrown Dryad",):
            record = self.db.lookup(name)
            register_generated_programs(
                self.db,
                engine.semantics,
                (record,),
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                trust_level="trusted",
            )
        return session

    @staticmethod
    def _add_card(engine, name: str, *, owner: str = "B", zone: str = "hand") -> CardInstance:
        record = engine.card_db.lookup(name)
        card = CardInstance(
            object_id=f"b3w3-bestow-{len(engine.state.cards) + 1}",
            ref=f"B3W3B-{len(engine.state.cards) + 1}",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=[owner] if zone == "hand" else list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[owner].zones[zone].append(card.object_id)
        return card

    @staticmethod
    def _add_creature(engine, owner: str = "B", *, name: str = "Target Bear") -> CardInstance:
        ref = engine.create_token(
            owner,
            name=name,
            characteristics={
                "type_line": "Token Creature — Bear",
                "power": "1",
                "toughness": "1",
            },
        )[0]
        return engine._resolve_object(owner, ref, zones={"battlefield"})

    @staticmethod
    def _prepare_main(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "B"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_player = "B"

    @staticmethod
    def _resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def _cast_bestow(self, engine, card: CardInstance, target: CardInstance) -> None:
        self._prepare_main(engine)
        engine.state.players["B"].mana_pool.update({"C": 3, "G": 1})
        engine._cast(
            "B",
            {
                "card": card.ref,
                "cost_option": BESTOW_CAST_OPTION_ID,
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 3, "G": 1},
            },
        )

    def _assert_replay(self, session, tracked_card: CardInstance) -> None:
        engine = session.engine
        for seat in engine.seats:
            rendered = str(session.projector._snapshot("pilot:" + seat))
            self.assertNotIn(tracked_card.object_id, rendered)
            self.assertNotIn("pending_aura_target", rendered)
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.started = True
        engine._grant_priority("B")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:B",
            {
                "action_id": "concede",
                "choices": {"confirm_concede": True},
                "plan": "REPLAY_B3W3_BESTOW",
                "reason": "Verify B3W3 bestow state replay.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "bestow-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_702_103c_bestow_copy_fields_reject_tampered_context_and_copy_resolves_independently(self) -> None:
        session = self._session(70210391)
        engine = session.engine
        spell = self._add_card(engine, "Leafcrown Dryad")
        first = self._add_creature(engine, name="First Host")
        second = self._add_creature(engine, name="Second Host")
        self._cast_bestow(engine, spell, first)
        original = engine.state.stack[-1]

        # Negative: tampered resolution schema on bestow context fails closed.
        with self.assertRaises(StateInvariantError):
            bestow_copy_fields({"cost_option": BESTOW_CAST_OPTION_ID, "cast_option_effects": []})

        # Positive: stack_spell_is_bestowed recognizes both original and spell copy.
        groups = {
            key: [second.ref if ref == first.ref else ref for ref in refs]
            for key, refs in original.context["target_groups"].items()
        }
        copy_item = engine._copy_stack_item(
            controller="A",
            target=original,
            targets=[second.ref],
            target_groups=groups,
            reason="b3w3 bestowed copy test",
        )
        self.assertTrue(stack_spell_is_bestowed(engine.state.cards[original.card_object_id], engine.state.stack))
        self.assertTrue(stack_spell_is_bestowed(engine.state.cards[copy_item.card_object_id], engine.state.stack))

        # Interaction: copy resolves attached to second host; original still attached to first.
        self._resolve_top(engine)
        token = engine.state.cards[copy_item.card_object_id]
        self.assertEqual(("battlefield", "A", second.object_id), (token.zone, token.controller, token.attached_to))
        self.assertIs(True, token.annotations.get("bestowed"))
        self.assertEqual(3, engine._numeric_stat(second.object_id, "power"))

        self._resolve_top(engine)
        self.assertEqual(("battlefield", "B", first.object_id), (spell.zone, spell.controller, spell.attached_to))
        self.assertIs(True, spell.annotations.get("bestowed"))
        self.assertEqual(3, engine._numeric_stat(first.object_id, "power"))

        # Replay stability.
        self._assert_replay(session, token)

    def test_702_103g_direct_phase_in_with_missing_host_reverts_and_replay_is_exact(self) -> None:
        session = self._session(70210392)
        engine = session.engine
        aura = self._add_card(engine, "Leafcrown Dryad")
        host = self._add_creature(engine, name="Phasing Host")
        self._cast_bestow(engine, aura, host)
        self._resolve_top(engine)
        aura_id = ContinuousObjectIdentity(aura.object_id, aura.logical_object_id)

        phase_out_permanent(engine, aura_id, actor="B", reason="direct phase-out")
        self.assertTrue(aura.phased_out)
        self.assertIs(True, aura.annotations.get("bestowed"))

        # Host departs while Aura is phased out -> Aura phases back in unattached as a creature.
        engine.move_card(host.object_id, "graveyard")
        plan = plan_untap_phasing(engine, "B")
        commit_untap_phasing(engine, plan)
        self.assertFalse(aura.phased_out)
        self.assertIsNone(aura.attached_to)
        self.assertNotIn("bestowed", aura.annotations)
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(aura)["type_line"])
        self.assertIn("creature", types)
        self.assertNotIn("aura", subtypes)

        self._assert_replay(session, aura)

    def test_702_103a_variable_bestow_is_trusted_while_nonordinary_cost_remains_residual(self) -> None:
        self.assertEqual("trusted", self.capabilities.capability(VARIABLE_BESTOW_CAPABILITY_ID)["status"])
        hydra = self.hydra_db.lookup("Nyxborn Hydra")
        ir = compile_oracle_card(
            hydra,
            capability_registry=self.capabilities,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)

        residuals = []
        node = fixed_mana_bestow_keyword_node(
            node_id="front:n1",
            line="Bestow {G/W}{1}",
            material_line="Bestow {G/W}{1}",
            span=SourceSpan(start=0, end=len("Bestow {G/W}{1}"), line=1),
            mechanics=("bestow",),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertFalse(node.lowerable)
        self.assertTrue(residuals)


class B3W3EvolveEventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _evolve_db(cls.temporary.name)
        cls.decks = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_702_100b_creature_evolved_event_emits_only_for_placed_evolve_counter(self) -> None:
        session = make_session(
            self.db,
            self.decks[0],
            self.decks[1],
            players=2,
            seed=70210091,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        raptor_rec = self.db.lookup("Cloudfin Raptor")
        register_generated_programs(
            self.db,
            engine.semantics,
            (raptor_rec,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        source = CardInstance(
            object_id="b3w3-evolve-src",
            ref="B3W3E-1",
            oracle_id=raptor_rec.oracle_id,
            printed_name=raptor_rec.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["battlefield"].append(source.object_id)

        beast_rec = self.db.lookup("Evolve Test Beast")
        entrant = CardInstance(
            object_id="b3w3-evolve-ent",
            ref="B3W3E-2",
            oracle_id=beast_rec.oracle_id,
            printed_name=beast_rec.name,
            owner="A",
            controller="A",
            zone="hand",
            zone_timestamp=engine.state.event_sequence + 2,
            known_to=["A"],
        )
        engine.state.cards[entrant.object_id] = entrant
        engine.state.players["A"].zones["hand"].append(entrant.object_id)

        observed: list[dict] = []
        engine_type = type(engine)
        orig_dispatch = engine_type._dispatch_semantic_event

        def capture(host, event, context, **kwargs):
            if event == EVOLVED_EVENT:
                observed.append(dict(context))
            return orig_dispatch(host, event, context, **kwargs)

        with patch.object(engine_type, "_dispatch_semantic_event", capture):
            engine.move_card(entrant.object_id, "battlefield", controller="A", semantic_events=True)
            engine._stabilize()
            self.assertEqual(1, len(engine.state.stack))
            self.assertEqual(
                raptor_rec.oracle_id,
                engine.semantics.get(engine.state.stack[-1].semantic_key).oracle_id,
            )
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine._prepare_stack_resolution()

        self.assertEqual(1, source.counters["+1/+1"])
        self.assertEqual(1, len(observed))
        self.assertEqual(source.ref, observed[0]["card"])
        self.assertEqual("A", observed[0]["controller"])
        self.assertEqual(1, observed[0]["amount"])


class B3W3LeftoverPinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _modular_db(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_702_44c_modular_sunburst_capability_still_unregistered_and_untrusted(self) -> None:
        # Promoted to trusted in shard-01.json; keep fail-closed check against stripped/demoted registry.
        cap_id = "counter.producer.modular_sunburst"
        entry = self.capabilities.capability(cap_id)
        self.assertIsNotNone(entry)
        assert entry is not None
        self.assertEqual("trusted", entry["status"])

        record = replace(
            self.db.lookup("Arcbound Worker"),
            oracle_text="Modular — Sunburst",
            keywords=("Modular",),
        )
        exact_ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", exact_ir.status, exact_ir.material_residuals)
        self.assertEqual((), exact_ir.material_residuals)
        self.assertTrue(
            any(cap_id in node.capability_dependencies for node in exact_ir.faces[0].nodes)
        )

        raw_missing = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        caps_missing = list(raw_missing["capabilities"])
        to_remove = {cap_id}
        queue = [cap_id]
        while queue:
            cur = queue.pop()
            for row in caps_missing:
                row_id = row["id"]
                if row_id not in to_remove and cur in row.get("dependencies", ()):
                    to_remove.add(row_id)
                    queue.append(row_id)
        raw_missing["capabilities"] = [row for row in caps_missing if row["id"] not in to_remove]
        missing_reg = CapabilityRegistry(raw_missing, _owns_document=True)
        missing_reg.mark_evidence_verified(self.capabilities.evidence_fingerprint)
        missing_ir = compile_oracle_card(
            record,
            capability_registry=missing_reg,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", missing_ir.status)
        self.assertTrue(missing_ir.material_residuals)

        raw_demoted = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw_demoted["capabilities"]:
            if row["id"] == cap_id:
                row["status"] = "implemented"
        demoted_reg = CapabilityRegistry(raw_demoted, _owns_document=True)
        demoted_reg.mark_evidence_verified(self.capabilities.evidence_fingerprint)
        demoted_ir = compile_oracle_card(
            record,
            capability_registry=demoted_reg,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", demoted_ir.status)
        self.assertTrue(demoted_ir.material_residuals)

    def test_702_123b_multiple_fabricate_instances_in_one_clause_fail_closed(self) -> None:
        from quorune.compiler.keyword_nodes import fabricate_keyword_node
        from quorune.compiler.dependency_gate import explicit_capability_gate

        gate = explicit_capability_gate(
            "counter.producer.fabricate",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        node = fabricate_keyword_node(
            node_id="front:n1",
            line="Fabricate 1, fabricate 2",
            material_line="Fabricate 1, fabricate 2",
            span=SourceSpan(start=0, end=len("Fabricate 1, fabricate 2"), line=1),
            mechanics=("fabricate",),
            gate=gate,
            residual_ids=(),
        )
        self.assertIsNone(node)


if __name__ == "__main__":
    unittest.main()
