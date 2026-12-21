"""Wave 13 P1 final spell_effect rows: Chef's Kiss, Murmurs from Beyond, Zoyowa's Justice."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from activated_oracle_fixture import ActivatedOracleFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discover_model import DISCOVER_OPERATION
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.chefs_kiss import (
    CAPABILITY as CK_CAP,
    DEPENDENCIES as CK_DEPS,
)
from quorune.rules.murmurs_from_beyond import (
    CAPABILITY as MFB_CAP,
    DEPENDENCIES as MFB_DEPS,
    effect_spec as mfb_effect_spec,
    reveal_top_cards,
)
from quorune.rules.zoyowas_justice import (
    CAPABILITY as ZJ_CAP,
    DEPENDENCIES as ZJ_DEPS,
    effect_spec as zj_effect_spec,
    execute_zoyowas_justice,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.murmurs_from_beyond import MurmursFromBeyondChoiceHandler
from common import resolve_pinned_card_db


PINNED_DB = resolve_pinned_card_db()


def _extended_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
    existing = {row["id"] for row in raw["capabilities"]}
    for cap_id, rules, deps, mod in (
        (CK_CAP, ["115.9", "707.10c"], CK_DEPS, "quorune.rules.chefs_kiss"),
        (MFB_CAP, ["401.4", "608.2c", "701.16a"], MFB_DEPS, "quorune.rules.murmurs_from_beyond"),
        (ZJ_CAP, ["115.1", "701.55a"], ZJ_DEPS, "quorune.rules.zoyowas_justice"),
    ):
        if cap_id in existing:
            continue
        raw["capabilities"].append({
            "id": cap_id,
            "version": 1,
            "status": "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "replay"],
            "dependencies": [d for d in deps if d != cap_id],
            "official_rules": rules,
            "blockers": [],
            "applicability": {
                "summary": f"Isolated Wave 13 verification capability for {cap_id}.",
                "inputs": ["compiled spell resolution"],
                "outputs": ["closed effect execution"],
                "exclusions": ["uncompiled variants"],
            },
            "implementation_components": [mod],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Fails closed when absent from active registry.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Removing validation alters observed outcomes.",
            "positive_tests": ["test_p1_wave13_final_spells"],
            "negative_tests": ["test_p1_wave13_final_spells"],
            "interaction_tests": ["test_p1_wave13_final_spells"],
            "multiplayer_tests": ["test_p1_wave13_final_spells"],
            "privacy_tests": ["test_p1_wave13_final_spells"],
            "replay_tests": ["test_p1_wave13_final_spells"],
        })
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _cont(handler, eff):
    return SemanticChoiceContinuation(
        handler_id=handler.handler_id,
        handler_version=1,
        stack_ref="S:W13",
        effect=eff,
        remaining=(),
        destination=None,
        note="Wave 13",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="prog:w13",
            semantic_program_version=1,
            stack_object="S:W13",
            instruction_pointer=0,
            controller="A",
        ),
    )


def _ctx(actor: str, query, *, stack_controller: str = "A") -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S:W13",
        stack_controller=stack_controller,
        stack_label="Wave 13 Spell",
        source_ref="C:src",
        card_ref=None,
        semantic_program_id="prog:w13",
        semantic_program_version=1,
        query=query,
    )


class Wave13FinalSpellsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry()
        cls.choice_registry = default_semantic_choice_registry()
        cls.deck = DeckDefinition("Wave13", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 59),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _register_card(self, engine, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        register_generated_programs(
            self.pinned_db,
            engine.semantics,
            (record,),
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return record

    def _place_card(self, engine, name: str, *, seat: str, zone: str, ref: str) -> CardInstance:
        row = self.pinned_db.lookup(name, fuzzy=False)
        card = CardInstance(
            object_id="fixture:" + ref,
            ref=ref,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack") else [seat],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def test_wave13_default_fails_closed_and_extended_compiles_exact(self):
        raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
        excluded = {CK_CAP, MFB_CAP, ZJ_CAP}
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        for name, expected_cap in (
            ("Chef's Kiss", CK_CAP),
            ("Murmurs from Beyond", MFB_CAP),
            ("Zoyowa's Justice", ZJ_CAP),
        ):
            with self.subTest(card=name):
                rec = self.pinned_db.lookup(name, fuzzy=False)
                default_ir = compile_oracle_card(
                    rec, capability_registry=self.default_registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
                denied = compile_oracle_card(
                    rec, capability_registry=stripped, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", denied.status)
                self.assertIn(
                    f"capability:missing:{expected_cap}",
                    [b for r in denied.material_residuals for b in r.blockers],
                )
                exact = compile_oracle_card(
                    rec, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", exact.status, exact.material_residuals)
                self.assertEqual((), exact.material_residuals)

    def cast_common_bond(self, game, card, refs):
        self.priority(game, "A")
        offer = self.action(game, "A", card)
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": refs,
                                      "pay": "manual", "payment": {"C": 1, "G": 1, "W": 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.players["A"].mana_pool["R"])

    def test_e2e_chefs_kiss_steals_copies_and_retargets_excluding_self(self):
        self.registry = self.default_registry
        for mode in ("bolt", "repeat", "retain"):
            with self.subTest(mode=mode):
                game = self.session(20261301)
                kiss = self.add(game.engine, "Chef's Kiss", zone="hand")
                name = {"repeat": "Common Bond", "bolt": "Lightning Bolt", "retain": "Giant Growth"}[mode]
                caster = "A" if mode == "repeat" else "B"
                spell = self.add(game.engine, name, seat=caster, zone="hand")
                bear = self.add(game.engine, "Grizzly Bears")
                if mode != "retain":
                    rival = self.add(game.engine, "Shivan Dragon", seat="C")
                if mode != "repeat":
                    self.add(game.engine, "Mountain" if mode == "bolt" else "Forest", seat="B")
                self.assert_closed(game, kiss)
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 2, "R": 2, "W": 1, "G": 1})
                self.checkpoint(game)
                refs = [bear.ref] * (2 if mode == "repeat" else 1)
                if mode == "repeat":
                    self.cast_common_bond(game, spell, refs)
                else:
                    self.cast_for(game, caster, spell, refs)
                target = game.state.stack[-1].ref
                self.priority(game, "A")
                action = self.action(game, "A", kiss)
                for principal, selected in (("pilot:B", target), ("pilot:A", bear.ref)):
                    before = authoritative_state_hash(game.state)
                    rejected = game.act(principal, {"action_id": action["id"], "targets": [selected], "pay": "auto"})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_for(game, "A", kiss, [target])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                original, copied = game.state.stack
                self.assertEqual((target, "spell", "spell_copy"), (original.ref, original.kind, copied.kind))
                self.assertEqual("A", game.state.cards[spell.object_id].controller)
                for current in (original, copied):
                    self.assertEqual("A", current.controller)
                    self.assertEqual(len(refs), len(current.targets))
                    self.assertEqual(set(current.targets), set(current.context["target_snapshots"]))
                    if mode == "retain":
                        self.assertEqual(refs, current.targets)
                    elif mode == "repeat":
                        self.assertEqual([rival.ref, rival.ref], current.targets)
                    else:
                        self.assertIn(current.targets[0], ("B", "C", "D", rival.ref))
                for principal in ("pilot:C", "spectator"):
                    packet = json.dumps(game.packet(principal, full=True))
                    for oid in game.state.players["A"].zones["hand"]:
                        self.assertNotIn(game.state.cards[oid].ref, packet)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(caster, game.state.cards[spell.object_id].owner)
                if mode == "repeat":
                    self.assertEqual(4, game.state.cards[rival.object_id].counters["+1/+1"])
                elif mode == "retain":
                    self.assertEqual(8, game.engine._numeric_stat(bear.object_id, "power"))
                self.replay(game, load=True)

    def test_chefs_kiss_production_and_multi_subject_rejection(self):
        from dataclasses import replace
        from quorune.preflight import semantic_preflight
        from quorune.rules.chefs_kiss import dependencies
        from quorune.semantics import SemanticRegistry

        self.registry = self.default_registry
        reg = SemanticRegistry()
        name = "Chef's Kiss"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []), registry=reg,
                                  collect_source_diagnostics=True, capability_profile="commander_review")["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]), row)
        program, = reg.programs_for_oracle(self.db.lookup(name).oracle_id)
        self.assertEqual(CK_DEPS, dependencies(program))
        with self.assertRaises(ValueError):
            dependencies(replace(program, target_schema={"zones": ["stack"], "categories": ["spell"], "count": 1}))
        self.assert_shared_capability_required(self.db.lookup(name).oracle_id, "stack.copy.fixed_qualified_target")
        game = self.session(20261311)
        kiss = self.add(game.engine, name, zone="hand")
        bond = self.add(game.engine, "Common Bond", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        first = self.add(game.engine, "Grizzly Bears")
        second = self.add(game.engine, "Goblin Piker", seat="C")
        self.prepare(game, mana={"C": 2, "R": 2, "W": 1, "G": 2})
        self.checkpoint(game)
        self.cast_common_bond(game, bond, [first.ref, second.ref])
        ineligible = game.state.stack[-1].ref
        self.cast_for(game, "A", growth, [second.ref])
        self.priority(game, "A")
        action = self.action(game, "A", kiss)
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:A", {"action_id": action["id"], "targets": [ineligible], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_e2e_murmurs_from_beyond_reveal_pick_and_replay(self):
        game = self.session(20261302)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._register_card(engine, "Murmurs from Beyond")
            self.prepare(game)
            handler = MurmursFromBeyondChoiceHandler()
            self.assertIs(type(self.choice_registry.handler_for_operation(handler.operation)), MurmursFromBeyondChoiceHandler)

            revealed = reveal_top_cards(engine, controller="A", count=3)
            self.assertEqual(3, len(revealed))
            for ref in revealed:
                c = next(x for x in engine.state.cards.values() if x.ref == ref)
                self.assertEqual(sorted(engine.active_seats), sorted(c.known_to))

            query = SimpleNamespace(active_seats=("A", "B", "C", "D"), team_groups=None)
            prep1 = handler.prepare({**mfb_effect_spec(), "player": "A", "controller": "A", "revealed": revealed}, _ctx("A", query))
            self.assertEqual("choose_opponent", prep1.continuation_effect["stage"])
            comp1 = handler.complete(_cont(handler, prep1.continuation_effect), {"opponent": "D"}, query)
            eff_pick, = comp1.prepend_effects
            self.assertEqual("D", eff_pick["player"])

            prep2 = handler.prepare(dict(eff_pick), _ctx("D", query))
            with self.assertRaises(SemanticChoiceError):
                handler.complete(_cont(handler, prep2.continuation_effect), {"card": "NOT_REVEALED"}, query)
            comp2 = handler.complete(_cont(handler, prep2.continuation_effect), {"card": revealed[1]}, query)
            effs = [dict(e) for e in comp2.prepend_effects]
            self.assertEqual(1, sum(1 for e in effs if e["destination"] == "graveyard" and e["card"] == revealed[1]))
            self.assertEqual(2, sum(1 for e in effs if e["destination"] == "hand" and e["private"]))

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db

    def test_e2e_zoyowas_justice_shuffle_and_discover_replay(self):
        game = self.session(20261303)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            zj_rec = self._register_card(engine, "Zoyowa's Justice")
            zj_card = self._place_card(engine, "Zoyowa's Justice", seat="A", zone="stack", ref="ZJ")
            # Owned by B, controlled by C -> owner B shuffles it into B's library and discovers MV 3!
            jace_bear = self._place_card(engine, "Great Unclean One", seat="B", zone="battlefield", ref="B_DEMON")  # MV 5
            jace_bear.controller = "C"
            engine.state.players["B"].zones["battlefield"].remove(jace_bear.object_id)
            engine.state.players["C"].zones["battlefield"].append(jace_bear.object_id)
            lib_before = len(engine.state.players["B"].zones["library"])
            self.prepare(game)

            item = StackItem(
                stack_id="zj-1", ref="S:ZJ", kind="spell",
                controller="A", label="Zoyowa's Justice",
                card_object_id=zj_card.object_id,
                semantic_key=f"{zj_rec.oracle_id}:spell:front:n1",
                targets=[jace_bear.ref],
                context={"currently_resolving": True},
            )
            engine.state.stack.append(item)
            discover_eff = execute_zoyowas_justice(engine, item, zj_effect_spec(), instruction_pointer=0)
            self.assertEqual("library", jace_bear.zone)
            self.assertIn(jace_bear.object_id, engine.state.players["B"].zones["library"])
            self.assertEqual(lib_before + 1, len(engine.state.players["B"].zones["library"]))
            self.assertEqual(
                {"op": DISCOVER_OPERATION, "schema_version": 1, "player": "B", "amount": 5},
                discover_eff,
            )

            engine.state.stack.remove(item)
            zj_card.zone = "graveyard"
            engine.state.players["A"].zones["graveyard"].append(zj_card.object_id)
            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db



class OwnerDiscoverTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "pinned-ci-backfill-part-02-cards.json"
    name = "Zoyowa's Justice"

    def test_owner_discover_preflight(self):
        from quorune.preflight import semantic_preflight

        report = semantic_preflight(self.db, DeckDefinition(self.name, [DeckEntry(self.name, 1)], []))
        row, = report["cards"]
        self.assertTrue(report["card_rules_ready"], report["strict_binding_blockers"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual("exact", row["oracle_ir"]["status"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])

    def test_owner_discovers_after_other_controller_loses_the_target(self):
        for choice in ("cast", "decline"):
            with self.subTest(choice=choice):
                game = self.session(713777)
                source = self.add(game.engine, self.name, zone="hand")
                self.assert_closed(game, source)
                body = self.add(game.engine, "Generic Bound Body", seat="C", ref="borrowed-body")
                body.owner = "B"
                private = self.add(game.engine, "Unsummon", zone="hand", seat="B", ref="private-other")
                self.prepare(game, mana={"C": 1, "R": 1})
                self.checkpoint(game)
                shuffles = {p: game.state.players[p].stats.get("shuffle_count", 0) for p in "ABCD"}
                self.cast_for(game, "A", source, [body.ref])
                decision = self.resolve(game)
                self.assertEqual(["B"], decision.actors)
                for seat in "ABCD":
                    self.assertEqual(shuffles[seat] + (seat == "B"), game.state.players[seat].stats.get("shuffle_count", 0))
                self.assertEqual("exile", game.state.cards[body.object_id].zone)
                for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    public = json.dumps(game.packet(principal, full=True))
                    self.assertNotIn(private.ref, public)
                    self.assertIn(body.ref, public)
                game = self.replay(game, load=True)
                response = {"action_id": "choose", "choice": choice}
                before = authoritative_state_hash(game.state)
                for principal in ("pilot:A", "pilot:C"):
                    self.assertFalse(game.act(principal, response).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:B", response)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[body.object_id]
                self.assertEqual("hand" if choice == "decline" else "battlefield", current.zone)
                self.assertEqual("B", current.owner)
                if choice == "cast":
                    self.assertEqual("B", current.controller)
                self.assertEqual(1, sum(e.code == "library.discover" for e in game.state.events))
                self.replay(game, load=True)

    def test_illegal_target_does_not_shuffle_or_discover(self):
        game = self.session(713778)
        source = self.add(game.engine, self.name, zone="hand")
        target = self.add(game.engine, "Generic Bound Body", seat="B")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        self.prepare(game, mana={"C": 1, "R": 1, "U": 1})
        self.checkpoint(game)
        before = game.state.players["B"].stats.get("shuffle_count", 0)
        self.cast_for(game, "A", source, [target.ref], reserve={"U": 1})
        self.cast_for(game, "A", bounce, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual(before, game.state.players["B"].stats.get("shuffle_count", 0))
        self.assertFalse(any(e.code == "library.discover" for e in game.state.events))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
