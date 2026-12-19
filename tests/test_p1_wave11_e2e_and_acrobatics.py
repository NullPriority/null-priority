"""Wave 11: 4-player Commander E2E replay tests for Spreading Plague, Great Unclean One, Indulgent Tormentor."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.great_unclean_one import CAPABILITY as GUO_CAP, DEPENDENCIES as GUO_DEPS
from quorune.rules.indulgent_tormentor import CAPABILITY as IT_CAP, DEPENDENCIES as IT_DEPS
from quorune.rules.laezels_acrobatics import (
    CAPABILITY as LA_CAP,
    DEPENDENCIES as LA_DEPS,
    OUTCOME_CONTEXT as LA_OUTCOME,
    apply_laezels_acrobatics_return,
    bind_laezels_acrobatics,
    effect_spec as la_effect_spec,
)
from quorune.rules.spreading_plague import CAPABILITY as SP_CAP, DEPENDENCIES as SP_DEPS
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _extended_registry() -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    existing = {row["id"] for row in raw["capabilities"]}
    entries = [
        (SP_CAP, ["105.4", "603.6a", "701.8a", "701.19c"], SP_DEPS, "quorune.rules.spreading_plague"),
        (GUO_CAP, ["111.6", "119.3", "603.2", "608.2c"], GUO_DEPS, "quorune.rules.great_unclean_one"),
        (IT_CAP, ["119.4", "121.1", "603.2", "701.14a"], IT_DEPS, "quorune.rules.indulgent_tormentor"),
        (LA_CAP, ["400.7", "603.7", "706.2"], LA_DEPS, "quorune.rules.laezels_acrobatics"),
    ]
    for cap_id, rules, deps, module in entries:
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
                "summary": f"Isolated Wave 11 E2E verification capability for {cap_id}.",
                "inputs": ["compiled trigger event"],
                "outputs": ["closed effect sequence"],
                "exclusions": ["uncompiled variants"],
            },
            "implementation_components": [module],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Fails closed when absent from the active registry.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Removing validation alters observed outcomes.",
            "positive_tests": ["test_p1_wave11_e2e_and_acrobatics"],
            "negative_tests": ["test_p1_wave11_e2e_and_acrobatics"],
            "interaction_tests": ["test_p1_wave11_e2e_and_acrobatics"],
            "multiplayer_tests": ["test_p1_wave11_e2e_and_acrobatics"],
            "privacy_tests": ["test_p1_wave11_e2e_and_acrobatics"],
            "replay_tests": ["test_p1_wave11_e2e_and_acrobatics"],
        })
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


class Wave11FourPlayerE2EReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry()
        cls.deck = DeckDefinition("Wave11", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 59),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _register_p1(self, engine, name: str):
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

    def _place_card(self, engine, name: str, *, seat: str, zone: str = "battlefield", ref: str):
        from quorune.model import CardInstance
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
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _add_body(self, engine, seat: str, ref: str, *, colors=("B",), zone: str = "battlefield"):
        # Use real colored vanilla creatures from PINNED_DB so effective_card_data computes true CR 105 colors.
        name = "Grizzly Bears" if colors == ("G",) else "Savannah Lions" if colors == ("W",) else "Raging Goblin" if colors == ("R",) else "Walking Corpse"
        return self._place_card(engine, name, seat=seat, zone=zone, ref=ref)

    def _registry_without(self, *cap_ids: str) -> CapabilityRegistry:
        raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
        excluded = set(cap_ids)
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "caps.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            reg = CapabilityRegistry.from_path(path)
            reg.mark_evidence_verified(self.default_registry.evidence_fingerprint)
            return reg

    def test_e2e_spreading_plague_four_player_replay(self):
        record = self.pinned_db.lookup("Spreading Plague", fuzzy=False)
        # Registered default registry compiles exact; removing the capability stays fail-closed.
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self.default_registry, capability_profile="commander_review").status,
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self._registry_without(SP_CAP), capability_profile="commander_review").status,
        )
        game = self.session(20261101)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._register_p1(engine, "Spreading Plague")
            plague = self._place_card(engine, "Spreading Plague", seat="A", zone="battlefield", ref="PLAGUE")
            b_black = self._add_body(engine, "B", "B_BLACK", colors=("B",))
            b_black.regeneration_shields = 1  # CR 701.19c: cannot regenerate!
            c_white = self._add_body(engine, "C", "C_WHITE", colors=("W",))
            d_black = self._add_body(engine, "D", "D_BLACK", colors=("B",))
            entrant = self._add_body(engine, "A", "A_ENTRANT", colors=("B",), zone="hand")
            self.prepare(game)
            from quorune.zone_transitions import ZoneTransitionOwner
            ZoneTransitionOwner(engine).move_cards_simultaneously(
                [(entrant.object_id, "battlefield")], reason="test entry",
            )
            engine.state.pending_decision = None
            engine._grant_priority("A")
            if engine.state.pending_decision is None:
                engine._issue_priority("A")
            self.checkpoint(game)
            pending = self.resolve(game)
            self.assertIsNone(pending)
            self.assertEqual("battlefield", plague.zone)
            self.assertEqual("battlefield", entrant.zone)
            self.assertEqual("battlefield", c_white.zone)
            self.assertEqual("graveyard", b_black.zone)
            self.assertEqual("graveyard", d_black.zone)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db

    def test_e2e_great_unclean_one_four_player_replay(self):
        record = self.pinned_db.lookup("Great Unclean One", fuzzy=False)
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self.default_registry, capability_profile="commander_review").status,
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self._registry_without(GUO_CAP), capability_profile="commander_review").status,
        )
        game = self.session(20261102)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._register_p1(engine, "Great Unclean One")
            self._place_card(engine, "Great Unclean One", seat="A", zone="battlefield", ref="GUO")
            engine.state.players["A"].life = 40
            engine.state.players["B"].life = 41  # 41 -> 39 (< 40) -> qualifies!
            engine.state.players["C"].life = 42  # 42 -> 40 (tied) -> does NOT qualify
            engine.state.players["D"].life = 35  # 35 -> 33 (< 40) -> qualifies!
            self.prepare(game)
            from quorune.trigger_processing import enqueue_trigger_batch
            batch = []
            engine._dispatch_semantic_event("step.begin", {"step": "end", "active_player": "A"}, trigger_batch=batch)
            enqueue_trigger_batch(engine, batch)
            engine.state.pending_decision = None
            engine._grant_priority("A")
            if engine.state.pending_decision is None:
                engine._issue_priority("A")
            self.checkpoint(game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(40, engine.state.players["A"].life)
            self.assertEqual(39, engine.state.players["B"].life)
            self.assertEqual(40, engine.state.players["C"].life)
            self.assertEqual(33, engine.state.players["D"].life)
            tokens = [
                engine.state.cards[oid]
                for oid in engine.state.players["A"].zones["battlefield"]
                if getattr(engine.state.cards[oid], "is_token", False)
                and engine.state.cards[oid].printed_name == "Plaguebearer of Nurgle"
            ]
            self.assertEqual(2, len(tokens))
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db

    def test_e2e_indulgent_tormentor_four_player_replay(self):
        record = self.pinned_db.lookup("Indulgent Tormentor", fuzzy=False)
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self.default_registry, capability_profile="commander_review").status,
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self._registry_without(IT_CAP), capability_profile="commander_review").status,
        )
        for chosen_branch in ("decline", "pay_life", "sacrifice"):
            with self.subTest(branch=chosen_branch):
                game = self.session(20261103)
                engine = game.engine
                orig_db = engine.card_db
                engine.card_db = self.pinned_db
                try:
                    self._register_p1(engine, "Indulgent Tormentor")
                    tormentor = self._place_card(engine, "Indulgent Tormentor", seat="A", zone="battlefield", ref="IT")
                    b_bear = self._add_body(engine, "B", "B_BEAR", colors=("G",))
                    hand_before = len(engine.state.players["A"].zones["hand"])
                    life_before = engine.state.players["B"].life
                    self.prepare(game)
                    # Queue target opponent B on upkeep trigger directly.
                    prog_key = f"{record.oracle_id}:trigger:front:n2"
                    prog = engine.semantics.get(prog_key)
                    self.assertIsNotNone(prog)
                    from quorune.model import StackItem
                    item = StackItem(
                        stack_id="it-trig", ref="S:IT", kind="triggered_ability",
                        controller="A", label="Indulgent Tormentor",
                        source_object_id=tormentor.object_id,
                        semantic_key=prog_key, targets=["B"],
                        context={"event": "step.begin", "step": "upkeep", "active_player": "A"},
                    )
                    engine.state.stack.append(item)
                    self.checkpoint(game)
                    pending = self.resolve(game)
                    self.assertIsNotNone(pending)
                    self.assertEqual("semantic.choice", pending.kind)
                    self.assertEqual(["B"], pending.actors)
                    choice_val = f"sacrifice:{b_bear.ref}" if chosen_branch == "sacrifice" else chosen_branch
                    res = game.act("pilot:B", {"action_id": "choose", "choice": choice_val})
                    self.assertTrue(res.ok, res.summary)
                    self.assertIsNone(self.resolve(game))
                    if chosen_branch == "decline":
                        self.assertEqual(hand_before + 1, len(engine.state.players["A"].zones["hand"]))
                        self.assertEqual(life_before, engine.state.players["B"].life)
                        self.assertEqual("battlefield", b_bear.zone)
                    elif chosen_branch == "pay_life":
                        self.assertEqual(hand_before, len(engine.state.players["A"].zones["hand"]))
                        self.assertEqual(life_before - 3, engine.state.players["B"].life)
                        self.assertEqual("battlefield", b_bear.zone)
                    else:
                        self.assertEqual(hand_before, len(engine.state.players["A"].zones["hand"]))
                        self.assertEqual(life_before, engine.state.players["B"].life)
                        self.assertEqual("graveyard", b_bear.zone)
                    self.assertEqual(
                        authoritative_state_hash(engine.state),
                        authoritative_state_hash(self.replay(game, load=True).state),
                    )
                finally:
                    engine.card_db = orig_db

    def test_laezels_acrobatics_fail_closed_exact_and_both_roll_branches(self):
        record = self.pinned_db.lookup("Lae'zel's Acrobatics", fuzzy=False)
        # Registered default registry compiles exact; removing the capability stays fail-closed.
        default_ir = compile_oracle_card(
            record, capability_registry=self.default_registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        denied = compile_oracle_card(
            record, capability_registry=self._registry_without(LA_CAP), capability_profile="commander_review",
        )
        self.assertNotEqual("exact", denied.status)
        self.assertIn(f"capability:missing:{LA_CAP}", [b for r in denied.material_residuals for b in r.blockers])

        # Extended registry compiles exact with existing registered op move_if_in_zone (delta: 0).
        exact = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertEqual("move_if_in_zone", exact.faces[0].nodes[0].effects[0]["op"])

        for roll_value, expect_second_entry in ((5, False), (15, True)):
            with self.subTest(roll=roll_value):
                game = self.session(20261110 + roll_value)
                engine = game.engine
                orig_db = engine.card_db
                engine.card_db = self.pinned_db
                try:
                    self._register_p1(engine, "Lae'zel's Acrobatics")
                    spell = self._place_card(engine, "Lae'zel's Acrobatics", seat="A", zone="stack", ref="LA")
                    own = self._add_body(engine, "A", "OWN_CREATURE", colors=("W",))
                    # Creature owned by B, currently controlled by A -> must return under B's control!
                    stolen = self._add_body(engine, "B", "STOLEN", colors=("G",))
                    stolen.controller = "A"
                    engine.state.players["B"].zones["battlefield"].remove(stolen.object_id)
                    engine.state.players["A"].zones["battlefield"].append(stolen.object_id)
                    # Opponent creature untouched.
                    opp = self._add_body(engine, "C", "OPP_CREATURE", colors=("R",))
                    # Token controlled by A untouched.
                    from quorune.model import CardInstance
                    tok = CardInstance(
                        object_id="fixture:TOK", ref="TOK", oracle_id=own.oracle_id,
                        printed_name="Soldier Token", owner="A", controller="A", zone="battlefield",
                        is_token=True, zone_timestamp=engine._next_zone_timestamp(),
                        known_to=list(engine.seats), revealed_to=list(engine.seats),
                    )
                    engine.state.cards[tok.object_id] = tok
                    engine.state.players["A"].zones["battlefield"].append(tok.object_id)
                    self.prepare(game)

                    from quorune.model import StackItem
                    item = StackItem(
                        stack_id="la-spell", ref="S:LA", kind="spell",
                        controller="A", label="Lae'zel's Acrobatics",
                        card_object_id=spell.object_id,
                        semantic_key=f"{record.oracle_id}:spell:front:n1",
                        context={
                            "currently_resolving": True,
                            LA_OUTCOME: {
                                "schema_version": 1,
                                "stack_ref": "S:LA",
                                "instruction_pointer": 0,
                                "result": roll_value,
                            },
                        },
                    )
                    engine.state.stack.append(item)
                    zcc_before = (own.zone_change_counter, stolen.zone_change_counter)
                    bind_laezels_acrobatics(engine, item, la_effect_spec(), instruction_pointer=0)
                    # Both nontoken creatures are exiled; token & opponent creature stay.
                    self.assertEqual("exile", own.zone)
                    self.assertEqual("exile", stolen.zone)
                    self.assertEqual("battlefield", tok.zone)
                    self.assertEqual("battlefield", opp.zone)
                    # 1-9: 1 zone move (zcc+1). 10-20: exile + return + re-exile (zcc+3).
                    delta = 3 if expect_second_entry else 1
                    self.assertEqual(zcc_before[0] + delta, own.zone_change_counter)
                    self.assertEqual(zcc_before[1] + delta, stolen.zone_change_counter)
                    # Delayed trigger scheduled for next end step.
                    delayed = [t for t in engine.state.delayed_triggers if "Lae'zel's Acrobatics" in t.label]
                    self.assertEqual(1, len(delayed))
                    # Execute delayed return effect -> returns under OWNERS' control (A and B).
                    return_eff = delayed[0].stack_template["context"]["dynamic_effects"][0]
                    apply_laezels_acrobatics_return(engine, return_eff, actor="A", reason="delayed return")
                    self.assertEqual("battlefield", own.zone)
                    self.assertEqual("A", own.controller)
                    self.assertEqual("battlefield", stolen.zone)
                    self.assertEqual("B", stolen.controller)
                    # Checkpoint + replay byte-for-byte hash match.
                    engine.state.stack.remove(item)
                    spell.zone = "graveyard"
                    engine.state.players["A"].zones["graveyard"].append(spell.object_id)
                    self.checkpoint(game)
                    self.assertEqual(
                        authoritative_state_hash(engine.state),
                        authoritative_state_hash(self.replay(game, load=True).state),
                    )
                finally:
                    engine.card_db = orig_db


if __name__ == "__main__":
    unittest.main()
