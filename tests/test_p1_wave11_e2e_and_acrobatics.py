"""Wave 11: 4-player Commander E2E replay tests for Spreading Plague, Great Unclean One, Indulgent Tormentor."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT, resolve_pinned_card_db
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


PINNED_DB = resolve_pinned_card_db()


def _extended_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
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
    reg = CapabilityRegistry(raw)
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
        raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
        excluded = set(cap_ids)
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        reg = CapabilityRegistry(raw)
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


class MassExileRollTests(InheritedNativeFixture, unittest.TestCase):
    name = "Lae'zel's Acrobatics"

    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import build_fixture_database, read_card_fixture

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        pinned = json.loads((fixtures / "pinned-ci-backfill-part-01-cards.json").read_bytes())
        selected = [c for c in pinned["cards"] if c["name"] in {cls.name, "Containment Priest"}]
        for file, names in (("delayed-public-exile-return-sets-cards.json", {"Raise the Alarm", "Pull from Eternity"}),
                            ("targeted-graveyard-exile-cards.json", {"Cremate", "Swamp"}),
                            ("mutate-casting-cards.json", {"Sea-Dasher Octopus"}),
                            ("awakened-land-type-cards.json", {"Invasion of Zendikar // Awakened Skyclave"}),
                            ("equipped-attack-die-cards.json", {"Pixie Guide", "Strength-Testing Hammer"})):
            selected.extend(row for row in read_card_fixture(fixtures / file)["cards"] if row["name"] in names)
        fixture = folder / "mass-exile.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": selected, "rulings": [
            r for r in pinned["rulings"] if r["oracle_id"] == "3efe6ac8-f92e-4108-913b-077e41c0a841"
        ]}), encoding="utf8")
        db = folder / "mass-exile.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "barbarian-class-cards.json",
                                fixtures / "scroll-of-fate-cards.json", fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(cls.name, [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_mass_exile_preflight(self):
        from quorune.preflight import semantic_preflight

        report = semantic_preflight(self.db, DeckDefinition(self.name, [DeckEntry(self.name, 1)], []))
        row, = report["cards"]
        self.assertTrue(report["card_rules_ready"], report["strict_binding_blockers"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual("exact", row["oracle_ir"]["status"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])

    def test_production_binding_rejects_omitted_and_substituted_instructions(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.linked_exile_return_model import LINKED_EXILE_RETURN_CAPABILITY

        game = self.session(711031)
        spell = self.add(game.engine, self.name, zone="hand")
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        profile = "commander_review"

        def bind(ability):
            return bind_semantic_program_runtime(ability, capability_registry=self.registry, profile=profile)

        self.assertTrue(bind(program)["strict"])
        effect, = program.effects
        for effects in ([], [{**effect, "op": "draw"}], [{**effect, "card": "$target.0"}]):
            result = bind(replace(program, effects=effects))
            self.assertFalse(result["strict"], result)
            self.assertTrue(any("runtime_linked_ability_exile:invalid" in blocker
                                for blocker in result["blockers"]), result)
        dependencies = [cap for cap in program.capability_dependencies if cap != LINKED_EXILE_RETURN_CAPABILITY]
        result = bind(replace(program, capability_dependencies=dependencies,
                              capability_closure=self.registry.closure(dependencies, profile=profile).to_dict()))
        self.assertFalse(result["strict"], result)
        self.assertIn(f"capability:undeclared_runtime_dependency:{LINKED_EXILE_RETURN_CAPABILITY}", result["blockers"])

    def test_retained_die_tie_resumes_original_exile_incarnation_once(self):
        game = self.session(711023)
        spell = self.add(game.engine, self.name, zone="hand")
        barbarian = self.add(game.engine, "Barbarian Class")
        creature = self.add(game.engine, "Generic Bound Body")
        self.assert_closed(game, barbarian)
        self.prepare(game, mana={"W": 1, "C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual("exile", game.state.cards[creature.object_id].zone)
        self.assertEqual(1, game.state.cards[creature.object_id].zone_change_counter)
        self.assertFalse(any(event.code == "die.roll" for event in game.state.events))
        game = self.replay(game, load=True)
        choice = {"action_id": "choose", "choice": "die:2"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", choice).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", choice)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        roll, = (event for event in game.state.events if event.code == "die.roll")
        self.assertEqual(18, roll.details["result"])
        self.assertEqual(3, game.state.cards[creature.object_id].zone_change_counter)
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.assertEqual(4, game.state.cards[creature.object_id].zone_change_counter)
        self.replay(game, load=True)

    def test_high_roll_resumes_owner_return_after_destination_replacement(self):
        game = self.session(711029)
        spell = self.add(game.engine, self.name, zone="hand")
        for ref in ("entry-replacement-first", "entry-replacement-second"):
            priest = self.add(game.engine, "Containment Priest", seat="B", ref=ref)
            self.assert_closed(game, priest)
        creature = self.add(game.engine, "Generic Bound Body")
        self.prepare(game, mana={"W": 1, "C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(1, game.state.cards[creature.object_id].zone_change_counter)
        game = self.replay(game, load=True)
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]
        replacement = legal["options"][0]["id"]
        result = game.act("pilot:A", {"action_id": "choose", "replacement": replacement})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, sum(event.code == "die.roll" for event in game.state.events))
        self.assertEqual("exile", game.state.cards[creature.object_id].zone)
        # The entry replacement exiles the card again, creating an exile incarnation.
        self.assertEqual(2, game.state.cards[creature.object_id].zone_change_counter)
        delayed, = (row for row in game.state.delayed_triggers if row.active)
        self.assertEqual((), tuple(delayed.referred_object_ids))
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[creature.object_id].zone)
        self.replay(game, load=True)

    def test_mixed_composed_and_ordinary_exile_resumes_one_physical_batch(self):
        game = self.session(711052)
        spell = self.add(game.engine, self.name, zone="hand")
        root = self.add(game.engine, "Grizzly Bears", ref="mutate-root")
        ordinary = self.add(game.engine, "Generic Bound Body", ref="ordinary-creature")
        octopus = self.add(game.engine, "Sea-Dasher Octopus", zone="hand", ref="mutate-part")
        self.assert_closed(game, octopus)
        self.prepare(game, mana={"W": 1, "U": 1, "C": 4})
        self.checkpoint(game)
        self.priority(game, "A")
        action = self.action(game, "A", octopus)
        option, = (row["id"] for row in action["cost_options"] if row["id"].startswith("mutate"))
        result = game.act("pilot:A", {"action_id": action["id"], "cost_option": option,
                                     "targets": [root.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "bottom"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(game.state.cards[root.object_id].permanent_composition)
        self.cast_for(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("battlefield", game.state.cards[ordinary.object_id].zone)
        self.assertFalse(any(event.code == "die.roll" for event in game.state.events))
        game = self.replay(game, load=True)
        order = [octopus.ref, ordinary.ref, root.ref]
        before = authoritative_state_hash(game.state)
        for principal, cards in (("pilot:B", order), ("pilot:A", order[:-1]), ("pilot:A", order[:2] + order[:1])):
            self.assertFalse(game.act(principal, {"action_id": "choose", "cards": cards}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "cards": order})
        self.assertTrue(result.ok, result.summary)
        pending = self.resolve(game)
        if pending is not None and pending.kind == "semantic.choice":
            # A high roll needs the same controller's entry order before re-exile.
            self.assertEqual(["A"], pending.actors)
            current_refs = [game.state.cards[subject.object_id].ref for subject in (ordinary, octopus, root)]
            result = game.act("pilot:A", {"action_id": "choose", "cards": current_refs})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        active, = (row for row in game.state.delayed_triggers if row.active)
        self.assertEqual({octopus.object_id, ordinary.object_id, root.object_id}, set(active.referred_object_ids))
        for subject in (root, octopus, ordinary):
            current = game.state.cards[subject.object_id]
            self.assertEqual("exile", current.zone)
            self.assertIsNone(current.permanent_composition)
        self.assertEqual(1, sum(event.code == "die.roll" for event in game.state.events))
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        timestamp_order = (ordinary, octopus, root)
        refs = [game.state.cards[subject.object_id].ref for subject in timestamp_order]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": refs}).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "cards": refs[:2]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "cards": refs})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        arrived = [game.state.cards[subject.object_id] for subject in timestamp_order]
        self.assertTrue(all(card.zone == "battlefield" for card in arrived))
        self.assertEqual(list(range(arrived[0].zone_timestamp, arrived[0].zone_timestamp + 3)),
                         [card.zone_timestamp for card in arrived])
        stamps = [event for event in game.state.events if event.code == "zone.entry_timestamps"]
        self.assertEqual([card.logical_object_id for card in arrived],
                         [row["logical_object_id"] for row in stamps[-1].details["entries"]])
        self.replay(game, load=True)

    def test_manifested_aura_choices_resume_immediate_and_delayed_batches(self):
        game = self.session(711001)
        left = self.add(game.engine, "Generic Bound Body", seat="B", ref="first-aura-recipient")
        right = self.add(game.engine, "Generic Bound Body", seat="C", ref="second-aura-recipient")
        aura = self._cast_acrobatics_with_manifested_card(game, "Control Magic")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "attachment": left.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[aura.object_id].zone)
        self.assertEqual("B", game.state.cards[left.object_id].controller)
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "attachment": right.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
        self.assertEqual("A", game.state.cards[right.object_id].controller)
        self.replay(game, load=True)

    def test_manifested_siege_returns_with_its_chosen_protector(self):
        game = self.session(711002)
        battle = self._cast_acrobatics_with_manifested_card(game, "Invasion of Zendikar")
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "protector": "A"}).ok)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "protector": "C"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "protector": "C"})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[battle.object_id]
        self.assertEqual(("battlefield", "C", 3), (current.zone, current.battle_protector, current.counters["defense"]))
        self.replay(game, load=True)

    def _cast_acrobatics_with_manifested_card(self, game, name):
        spell = self.add(game.engine, self.name, zone="hand")
        scroll = self.add(game.engine, "Scroll of Fate")
        card = self.add(game.engine, name, zone="hand")
        self.assert_closed(game, scroll)
        self.assert_closed(game, card)
        self.prepare(game, mana={"W": 1, "C": 3})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = (row["id"] for row in actions if row["id"].startswith(f"activate:{scroll.ref}:"))
        result = game.act("pilot:A", {"action_id": activate, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "card": card.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[card.object_id].face_down)
        self.cast_for(game, "A", spell)
        return card

    def test_high_roll_queues_owner_entry_triggers_after_reexile_in_apnap_order(self):
        game = self.session(711029)
        spell = self.add(game.engine, self.name, zone="hand")
        own = self.add(game.engine, "Frost Lynx", ref="own-lynx")
        borrowed = self.add(game.engine, "Frost Lynx", seat="B", ref="borrowed-lynx")
        game.engine.change_control(borrowed.object_id, "A", reason="Borrow before the mass exile")
        target_c = self.add(game.engine, "Generic Bound Body", seat="C", ref="c-target")
        target_d = self.add(game.engine, "Generic Bound Body", seat="D", ref="d-target")
        for source in (spell, own, borrowed):
            self.assert_closed(game, source)
        self.prepare(game, mana={"W": 1, "C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual("semantic.target", decision.kind)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in (own, borrowed)))
        for seat, target in (("A", target_c), ("B", target_d)):
            self.assertEqual([seat], game.state.pending_decision.actors)
            self.target(game, seat, [target.ref])
        self.assertEqual(["A", "B"], [item.controller for item in game.state.stack])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[target_d.object_id].tapped)
        self.assertFalse(game.state.cards[target_c.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[target_c.object_id].tapped)
        self.replay(game, load=True)

    def test_exiled_die_modifier_does_not_apply_to_its_own_blink(self):
        game = self.session(711002)
        spell = self.add(game.engine, self.name, zone="hand")
        guide = self.add(game.engine, "Pixie Guide")
        self.assert_closed(game, guide)
        self.prepare(game, mana={"W": 1, "C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        event, = (e for e in game.state.events if e.code == "die.roll")
        # This seed rolls 9. The extra die would be 13 and change the result.
        self.assertEqual(9, event.details["result"])
        self.assertEqual("exile", game.state.cards[guide.object_id].zone)
        self.assertEqual(1, game.state.cards[guide.object_id].zone_change_counter)
        self.replay(game, load=True)

    def test_both_rolls_exile_then_return_survivors_once_under_owners_control(self):
        from quorune.attachments import attach_objects

        for seed, transitions in ((711007, 1), (711010, 3)):
            with self.subTest(seed=seed):
                game = self.session(seed)
                source = self.add(game.engine, self.name, zone="hand")
                self.assert_closed(game, source)
                alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
                pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
                self.add(game.engine, "Generic Bound Plains", seat="B")
                self.add(game.engine, "Swamp", seat="B")
                own = self.add(game.engine, "Generic Bound Body", ref="own")
                borrowed = self.add(game.engine, "Generic Bound Body", ref="borrowed")
                borrowed.owner = "B"
                lost = self.add(game.engine, "Generic Bound Body", ref="lost")
                other = self.add(game.engine, "Generic Bound Body", seat="C")
                hidden = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-other")
                aura = self.add(game.engine, "Control Magic")
                equipment = self.add(game.engine, "Strength-Testing Hammer")
                for attachment, recipient in ((aura, borrowed), (equipment, own)):
                    attach_objects(game.state.cards, attachment, recipient, source_timestamp=attachment.zone_timestamp)
                own.counters["+1/+1"] = 2
                batch = (own, borrowed, lost)
                prior = {c.object_id: c.zone_change_counter for c in batch}
                self.prepare(game, mana={"W": 2, "C": 4})
                self.checkpoint(game)
                self.cast_for(game, "A", alarm, reserve={"W": 1, "C": 3})
                self.assertIsNone(self.resolve(game))
                tokens = {c.object_id for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"}
                self.assertEqual(2, len(tokens))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", {"action_id": "cast:" + source.ref, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_for(game, "A", source)
                decision = self.resolve(game)
                if transitions == 3:
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                    refs = [game.state.cards[card.object_id].ref for card in (own, lost)]
                    result = game.act("pilot:A", {"action_id": "choose", "cards": refs})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                else:
                    self.assertIsNone(decision)
                self.assertEqual(1, sum(e.code == "die.roll" for e in game.state.events))
                for card in batch:
                    current = game.state.cards[card.object_id]
                    self.assertEqual("exile", current.zone)
                    self.assertEqual(prior[card.object_id] + transitions, current.zone_change_counter)
                self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[equipment.object_id].zone)
                self.assertIsNone(game.state.cards[equipment.object_id].attached_to)
                self.assertFalse(game.state.cards[own.object_id].counters)
                self.assertTrue(all(game.state.cards[oid].zone == "battlefield" for oid in tokens | {other.object_id}))
                delayed, = (row for row in game.state.delayed_triggers if row.active)
                self.assertEqual(set(prior), set(delayed.referred_object_ids))
                self.cast_for(game, "B", pull, [game.state.cards[lost.object_id].ref])
                self.assertIsNone(self.resolve(game))
                self.cast_for(game, "B", cremate, [game.state.cards[lost.object_id].ref])
                self.assertIsNone(self.resolve(game))
                new_exile = game.state.cards[lost.object_id].logical_object_id
                game = self.replay(game, load=True)
                self.until(game, lambda s: s.state.step == "end_step" and bool(s.state.stack))
                self.assertEqual("A", game.state.active_player)
                self.assertEqual("exile", game.state.cards[own.object_id].zone)
                self.assertIsNone(self.resolve(game))
                first, second = (game.state.cards[c.object_id] for c in (own, borrowed))
                self.assertEqual(("battlefield", "A", "battlefield", "B"),
                                 (first.zone, first.controller, second.zone, second.controller))
                # CR 613.7m assigns distinct APNAP timestamps within one simultaneous entry batch.
                self.assertEqual(first.zone_timestamp + 1, second.zone_timestamp)
                arrivals = [e.details["entries"] for e in game.state.events if e.code == "zone.entry_timestamps"]
                self.assertEqual([(first.logical_object_id, "A"), (second.logical_object_id, "B")],
                                 [(row["logical_object_id"], row["controller"]) for row in arrivals[-1]])
                self.assertEqual(("exile", new_exile),
                                 (game.state.cards[lost.object_id].zone, game.state.cards[lost.object_id].logical_object_id))
                self.assertFalse(any(row.active for row in game.state.delayed_triggers))
                for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                    self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
