"""Wave 12 P1 heavyweights: Slaughter the Strong, Command the Dreadhorde, Hostile Negotiations."""

from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.command_the_dreadhorde import (
    CAPABILITY as CTD_CAP,
    DEPENDENCIES as CTD_DEPS,
    effect_spec as ctd_effect_spec,
    execute_command_the_dreadhorde,
)
from quorune.rules.hostile_negotiations import (
    CAPABILITY as HN_CAP,
    DEPENDENCIES as HN_DEPS,
    effect_spec as hn_effect_spec,
    resolve_hostile_negotiations_exile,
)
from quorune.rules.slaughter_the_strong import (
    CAPABILITY as STS_CAP,
    DEPENDENCIES as STS_DEPS,
    validate_keep_selection,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.hostile_negotiations import HostileNegotiationsChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.slaughter_the_strong import SlaughterTheStrongChoiceHandler
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown


PINNED_DB = resolve_pinned_card_db()


def _extended_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
    existing = {row["id"] for row in raw["capabilities"]}
    for cap_id, rules, deps, mod in (
        (STS_CAP, ["101.4", "608.2c", "701.14a"], STS_DEPS, "quorune.rules.slaughter_the_strong"),
        (CTD_CAP, ["115.6", "120.3a", "400.7", "608.2b"], CTD_DEPS, "quorune.rules.command_the_dreadhorde"),
        (HN_CAP, ["119.3", "406.3", "608.2c", "708.5"], HN_DEPS, "quorune.rules.hostile_negotiations"),
    ):
        if cap_id in existing:
            continue
        raw["capabilities"].append({
            "id": cap_id,
            "version": 1,
            "status": "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "dependencies": [d for d in deps if d != cap_id],
            "official_rules": rules,
            "blockers": [],
            "applicability": {
                "summary": f"Isolated Wave 12 verification capability for {cap_id}.",
                "inputs": ["compiled spell resolution"],
                "outputs": ["closed effect execution"],
                "exclusions": ["uncompiled variants"],
            },
            "implementation_components": [mod],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Fails closed when absent from active registry.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Removing validation alters observed outcomes.",
            "positive_tests": ["test_p1_wave12_heavyweights"],
            "negative_tests": ["test_p1_wave12_heavyweights"],
            "interaction_tests": ["test_p1_wave12_heavyweights"],
            "multiplayer_tests": ["test_p1_wave12_heavyweights"],
            "privacy_tests": ["test_p1_wave12_heavyweights"],
            "replay_tests": ["test_p1_wave12_heavyweights"],
        })
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _cont(handler, eff, actor="A"):
    return SemanticChoiceContinuation(
        handler_id=handler.handler_id,
        handler_version=1,
        stack_ref="S:W12",
        effect=eff,
        remaining=(),
        destination=None,
        note="Wave 12",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="prog:w12",
            semantic_program_version=1,
            stack_object="S:W12",
            instruction_pointer=0,
            controller="A",
        ),
    )


def _ctx(actor: str, query, *, stack_controller: str = "A") -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S:W12",
        stack_controller=stack_controller,
        stack_label="Wave 12 Spell",
        source_ref="C:src",
        card_ref=None,
        semantic_program_id="prog:w12",
        semantic_program_version=1,
        query=query,
    )


class MassReturnNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mass return", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_production_authority_and_exact_target_guard(self):
        from dataclasses import replace
        from quorune.preflight import semantic_preflight
        from quorune.rules.command_the_dreadhorde import mass_return_dependencies, target_schema
        from quorune.semantics import SemanticRegistry

        reg = SemanticRegistry()
        name = "Command the Dreadhorde"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []),
                                  registry=reg, collect_source_diagnostics=True,
                                  capability_profile="commander_review")["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]), row)
        program, = reg.programs_for_oracle(self.db.lookup(name).oracle_id)
        self.assertEqual(CTD_DEPS, mass_return_dependencies(program))
        for changes in ({"target_schema": {**target_schema(), "zones": ["exile"]}},
                        {"target_schema": {**target_schema(), "types_any": ["artifact"]}},
                        {"effects": ()}, {"event": "activate"}):
            with self.assertRaises(ValueError):
                mass_return_dependencies(replace(program, **changes))
        self.assert_shared_capability_required(self.db.lookup(name).oracle_id, "target.cardinality.any_number")

    def test_legal_zero_mixed_and_partial_returns(self):
        # CR 608.2b and 202.3e. X in the graveyard is zero and departed targets contribute nothing.
        for mode in ("zero", "mixed", "removed"):
            with self.subTest(mode=mode):
                game = self.session(6082198)
                spell = self.add(game.engine, "Command the Dreadhorde", zone="hand")
                bear = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                walker = self.add(game.engine, "Jace Beleren", seat="B", zone="graveyard")
                hydra = self.add(game.engine, "Endless One", seat="D", zone="graveyard")
                bad = self.add(game.engine, "Lightning Bolt", seat="C", zone="graveyard")
                if mode == "removed":
                    answer = self.add(game.engine, "Cremate", seat="C", zone="hand")
                    self.add(game.engine, "Swamp", seat="C")
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 4, "B": 2})
                self.priority(game, "A")
                action = self.action(game, "A", spell)
                for targets in ([bear.ref, bear.ref], [bad.ref]):
                    before = authoritative_state_hash(game.state)
                    result = game.act("pilot:A", {"action_id": action["id"], "targets": targets, "pay": "auto"})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                life = game.state.players["A"].life
                self.cast_for(game, "A", spell, [] if mode == "zero" else [bear.ref, walker.ref, hydra.ref])
                game = self.replay(game, load=True)
                if mode == "removed":
                    self.cast_for(game, "C", answer, [walker.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(life - {"zero": 0, "mixed": 5, "removed": 2}[mode], game.state.players["A"].life)
                self.assertEqual("graveyard" if mode == "zero" else "battlefield", game.state.cards[bear.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[hydra.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[bad.object_id].zone)
                current = game.state.cards[walker.object_id]
                self.assertEqual({"zero": "graveyard", "removed": "exile", "mixed": "battlefield"}[mode], current.zone)
                if mode == "mixed":
                    self.assertEqual(("B", "A", 3), (current.owner, current.controller, current.counters["loyalty"]))
                for principal in ("pilot:B", "spectator"):
                    packet = json.dumps(game.packet(principal, full=True))
                    for oid in game.state.players["C"].zones["hand"]:
                        self.assertNotIn(game.state.cards[oid].ref, packet)
                self.replay(game, load=True)


class Wave12HeavyweightsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry()
        cls.choice_registry = default_semantic_choice_registry()
        cls.deck = DeckDefinition("Wave12", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 59),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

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
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard") else [seat],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def test_default_fails_closed_and_extended_compiles_exact(self):
        raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
        excluded = {STS_CAP, CTD_CAP, HN_CAP}
        while True:
            added = {
                row["id"]
                for row in raw["capabilities"]
                if row["id"] not in excluded and excluded.intersection(row.get("dependencies", ()))
            }
            if not added:
                break
            excluded |= added
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        for name, expected_cap in (
            ("Slaughter the Strong", STS_CAP),
            ("Command the Dreadhorde", CTD_CAP),
            ("Hostile Negotiations", HN_CAP),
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

    def test_slaughter_the_strong_validation_apnap_and_replay(self):
        # Negative power offsets a 5-power creature: -1 + 5 = 4 <= 4 is legal!
        powers = {"C:neg": -1, "C:big": 5, "C:two": 2, "C:three": 3}
        self.assertEqual(("C:neg", "C:big"), validate_keep_selection(["C:neg", "C:big"], creature_powers=powers, power_limit=4))
        self.assertEqual(("C:two",), validate_keep_selection(["C:two"], creature_powers=powers, power_limit=4))
        for bad in (["C:big"], ["C:two", "C:three"], ["C:two", "C:two"], ["C:foreign"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_keep_selection(bad, creature_powers=powers, power_limit=4)

        handler = SlaughterTheStrongChoiceHandler()
        self.assertIs(type(self.choice_registry.handler_for_operation(handler.operation)), SlaughterTheStrongChoiceHandler)

        objs_by_seat = {
            "A": (
                SimpleNamespace(ref="A:c1", types=("creature",), effective_power=2),
                SimpleNamespace(ref="A:c2", types=("creature",), effective_power=3),
            ),
            "B": (),
            "C": (
                SimpleNamespace(ref="C:big", types=("creature",), effective_power=5),
            ),
            "D": (),
        }
        for seat, rows in objs_by_seat.items():
            for row in rows:
                row.controller = seat
                row.logical_object_id = row.ref + "-1"
                row.phased_out = row.sacrifice_prohibited = False
        query = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
            objects=lambda zones=(), controller=None: objs_by_seat.get(controller, ()),
        )
        # Seat A chooses first (B has no creatures -> skipped -> next is C).
        effect = {"op": handler.operation, "schema_version": 1, "power_limit": 4, "player": "A"}
        redirect = handler.prepare({**effect, "player": "C"}, _ctx("C", query, stack_controller="C"))
        self.assertEqual("A", redirect.auto_continue.prepend_effects[0]["player"])
        prep_a = handler.prepare(effect, _ctx("A", query))
        self.assertIsNotNone(prep_a.request)
        from quorune.choice_forms import build_action_form
        payload = prep_a.request.payload()
        field, = build_action_form(payload["legal_actions"][0], decision_kind="semantic.choice", context=payload)["fields"]
        self.assertEqual(("refs", 0, 2), (field["control"], field["minimum"], field["maximum"]))
        self.assertEqual(["A:c1", "A:c2"], [row["value"] for row in field["options"]])
        comp_a = handler.complete(_cont(handler, prep_a.continuation_effect, "A"), {field["name"]: ["A:c1"]}, query)
        # Not sacrificed yet! Next effect advances to C (skipping B!).
        next_eff, = comp_a.prepend_effects
        self.assertEqual("C", next_eff["player"])
        self.assertEqual((("A:c1",),), next_eff["chosen"])

        prep_c = handler.prepare(dict(next_eff), _ctx("C", query))
        self.assertIsNotNone(prep_c.request)
        # C cannot keep 5-power creature -> keeps [] -> sacrifices BOTH A:c2 and C:big together!
        comp_c = handler.complete(_cont(handler, prep_c.continuation_effect, "C"), {"keep": []}, query)
        commit, = comp_c.prepend_effects
        self.assertEqual("commit_apnap_object_choices", commit["op"])
        self.assertEqual(("A:c2", "C:big"), commit["object_refs"])
        objs_by_seat["A"][0].logical_object_id = "new-incarnation"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(_cont(handler, prep_c.continuation_effect, "C"), {"keep": []}, query)

    def test_slaughter_the_strong_production_cast_and_apnap_batch(self):
        from quorune.preflight import semantic_preflight

        self.registry = self.default_registry
        name = "Slaughter the Strong"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        game = self.session(20261207)
        spell = self.add(game.engine, name, zone="hand")
        self.assert_closed(game, spell)
        armies = {
            seat: [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"bear-{seat}-{i}") for i in range(3)]
            for seat in "ABCD"
        }
        scenario.prepare_checkpoint(self, game, mana={"W": 2, "C": 1})
        self.cast(game, "A", spell)
        prior = []
        sacrificed = set()
        for seat in "ABCD":
            decision = self.resolve(game)
            self.assertEqual(("semantic.choice", [seat]), (decision.kind, decision.actors))
            ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
            self.assertEqual(prior, ctx["prior_public_choices"])
            refs = [card.ref for card in armies[seat]]
            self.assertEqual(dict.fromkeys(refs, 2), ctx["creature_powers"])
            self.assertTrue(all(game.state.cards[card.object_id].zone == "battlefield"
                                for army in armies.values() for card in army))
            before = authoritative_state_hash(game.state)
            other = "B" if seat == "A" else "A"
            for chooser, invalid in ((other, []), (seat, refs), (seat, [refs[0], refs[0]]),
                                     (seat, [armies[other][0].ref])):
                rejected = game.act("pilot:" + chooser, {"action_id": "choose", "keep": invalid})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            if seat == "C":
                game = self.replay(game, load=True)
            keep = [] if seat == "D" else refs[:2]
            result = scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "keep": keep})
            prior.append({"player": seat, "keep": keep})
            sacrificed.update(set(refs) - set(keep))
        self.assertIsNone(self.resolve(game))
        commit, = (event for event in game.state.events if event.code == "choice.sacrifice")
        self.assertEqual(sacrificed, set(commit.details["objects"]))
        for army in armies.values():
            for card in army:
                self.assertEqual("graveyard" if card.ref in sacrificed else "battlefield",
                                 game.state.cards[card.object_id].zone)
        self.replay(game, load=True)

    def test_e2e_command_the_dreadhorde_four_player_replay(self):
        game = self.session(20261201)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            rec = self._register_card(engine, "Command the Dreadhorde")
            spell = self._place_card(engine, "Command the Dreadhorde", seat="A", zone="stack", ref="CTD")
            own_bear = self._place_card(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="G_BEAR")   # MV 2
            opp_walker = self._place_card(engine, "Jace Beleren", seat="B", zone="graveyard", ref="G_JACE")   # MV 3
            opp_spell = self._place_card(engine, "Lightning Bolt", seat="C", zone="graveyard", ref="G_BOLT")  # non-creature/PW (ignored!)
            life_before = engine.state.players["A"].life
            self.prepare(game)

            item = StackItem(
                stack_id="ctd-spell", ref="S:CTD", kind="spell",
                controller="A", label="Command the Dreadhorde",
                card_object_id=spell.object_id,
                semantic_key=f"{rec.oracle_id}:spell:front:n1",
                targets=[own_bear.ref, opp_walker.ref, opp_spell.ref, "MISSING_REF"],
                context={"currently_resolving": True},
            )
            engine.state.stack.append(item)
            execute_command_the_dreadhorde(engine, item, ctd_effect_spec(), instruction_pointer=0)

            # Damage = MV(Grizzly Bears=2) + MV(Jace Beleren=3) = 5.
            self.assertEqual(life_before - 5, engine.state.players["A"].life)
            # Both creature and planeswalker enter under A's control; instant stays in graveyard.
            self.assertEqual("battlefield", own_bear.zone)
            self.assertEqual("A", own_bear.controller)
            self.assertEqual("battlefield", opp_walker.zone)
            self.assertEqual("A", opp_walker.controller)
            self.assertEqual("graveyard", opp_spell.zone)

            # Zero targets deals 0 damage and moves nothing.
            zero_item = StackItem(
                stack_id="ctd-zero", ref="S:CTD0", kind="spell",
                controller="A", label="Command the Dreadhorde",
                card_object_id=spell.object_id,
                semantic_key=f"{rec.oracle_id}:spell:front:n1",
                targets=[],
                context={"currently_resolving": True},
            )
            execute_command_the_dreadhorde(engine, zero_item, ctd_effect_spec(), instruction_pointer=0)
            self.assertEqual(life_before - 5, engine.state.players["A"].life)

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

    def test_e2e_hostile_negotiations_privacy_and_replay(self):
        game = self.session(20261202)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._register_card(engine, "Hostile Negotiations")
            self.prepare(game)
            handler = HostileNegotiationsChoiceHandler()
            self.assertIs(type(self.choice_registry.handler_for_operation(handler.operation)), HostileNegotiationsChoiceHandler)

            p1, p2 = resolve_hostile_negotiations_exile(engine, controller="A", pile_size=3)
            self.assertEqual(3, len(p1))
            self.assertEqual(3, len(p2))
            # All 6 exiled cards start strictly face-down and private to controller A!
            for ref in (*p1, *p2):
                c = next(x for x in engine.state.cards.values() if x.ref == ref)
                self.assertTrue(c.face_down)
                self.assertEqual(["A"], c.known_to)

            query = SimpleNamespace(active_seats=("A", "B", "C", "D"), team_groups=None)
            # Stage 1: controller A picks pile_1 to turn face up.
            eff_start = {**hn_effect_spec(), "player": "A", "controller": "A", "pile_1": p1, "pile_2": p2}
            prep1 = handler.prepare(eff_start, _ctx("A", query))
            self.assertNotIn("pile_1", prep1.request.public_context)
            self.assertNotIn("pile_2", prep1.request.public_context)
            comp1 = handler.complete(_cont(handler, prep1.continuation_effect, "A"), {"choice": "pile_1"}, query)
            eff_choose_opp, = comp1.prepend_effects
            self.assertEqual("choose_opponent", eff_choose_opp["stage"])

            # Stage 2: controller A picks opponent C.
            prep2 = handler.prepare(dict(eff_choose_opp), _ctx("A", query))
            comp2 = handler.complete(_cont(handler, prep2.continuation_effect, "A"), {"opponent": "C"}, query)
            eff_opp_pick, = comp2.prepend_effects
            self.assertEqual("opponent_pick", eff_opp_pick["stage"])
            self.assertEqual("C", eff_opp_pick["player"])

            # Stage 3: opponent C sees ONLY face-up pile_1 cards — NEVER pile_2 refs!
            prep3 = handler.prepare(dict(eff_opp_pick), _ctx("C", query))
            pub3 = dict(prep3.request.public_context)
            self.assertEqual(p1, tuple(pub3["face_up_cards"]))
            for hidden_ref in p2:
                self.assertNotIn(hidden_ref, json.dumps(pub3))

            # C rejects invalid choice, then picks face-down pile_2 for A's hand.
            with self.assertRaises(SemanticChoiceError):
                handler.complete(_cont(handler, prep3.continuation_effect, "C"), {"choice": "pile_3"}, query)
            comp3 = handler.complete(_cont(handler, prep3.continuation_effect, "C"), {"choice": "pile_2"}, query)
            effs = [dict(e) for e in comp3.prepend_effects]
            hand, graveyard = [handler.prepare(e, _ctx("A", query)) for e in effs[:2]]
            self.assertIsNone(hand.request)
            self.assertIsNone(graveyard.request)
            hand_move, = hand.preparation_intents
            grave_move, = graveyard.preparation_intents
            self.assertEqual(("hand", p2, True), (hand_move.destination, hand_move.object_refs, hand_move.owned_only))
            self.assertEqual(("graveyard", p1, True),
                             (grave_move.destination, grave_move.object_refs, grave_move.owned_only))
            self.assertIn({"op": "life", "player": "A", "delta": -3}, effs)

            # Checkpoint + replay byte-for-byte hash match.
            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db



class OpponentLibrarySplitTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Split", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _start(self, name, mana, count):
        from quorune.preflight import semantic_preflight

        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        game = self.session(20261210 + count)
        spell = self.add(game.engine, name, zone="hand")
        self.assert_closed(game, spell)
        zones = game.state.players["A"].zones
        for oid in zones["library"]:
            card = game.state.cards[oid]
            card.zone = "graveyard"
            card.known_to = list(game.engine.seats)
            card.revealed_to = list(game.engine.seats)
            zones["graveyard"].append(oid)
        zones["library"].clear()
        names = ("Mountain", "Island", "Forest", "Swamp", "Grizzly Bears", "Walking Corpse", "Plains")
        top = []
        for i in reversed(range(count)):
            card = self.add(game.engine, names[i], zone="library", ref=f"split-private-{i}")
            card.known_to = []
            card.revealed_to = []
            top.insert(0, card)
        scenario.prepare_checkpoint(self, game, mana=mana)
        self.cast(game, "A", spell)
        return game, spell, top

    def _choice(self, game, seat, stage):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (decision.kind, decision.actors))
        ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
        self.assertEqual(stage, ctx["stage"])
        return ctx

    def _act(self, game, seat, *, reject=False, **payload):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", **payload})
        self.assertEqual(not reject, result.ok, result.summary)
        if reject:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def _private(self, game, hidden):
        for viewer in ("pilot:B", "pilot:C", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            for card in hidden:
                for secret in (card.ref, card.object_id, card.oracle_id, card.printed_name):
                    self.assertNotIn(secret, packet, (viewer, secret))

    def test_murmurs_public_reveal_opponent_pick(self):
        game, spell, top = self._start("Murmurs from Beyond", {"U": 1, "C": 2}, 4)
        refs = [c.ref for c in top[:3]]
        ctx = self._choice(game, "A", "choose_opponent")
        self.assertEqual(refs, ctx["revealed"])
        for card in top[:3]:
            self.assertCountEqual(game.engine.active_seats, card.revealed_to)
        for viewer in ("pilot:B", "pilot:C", "pilot:D"):
            player = game.packet(viewer, full=True)["state"]["players"]["A"]
            self.assertEqual(refs, [row["id"] for row in player["known_top"]])
        self._private(game, top[3:])
        self._act(game, "A", opponent="A", reject=True)
        self._act(game, "A", opponent="D")
        self.assertEqual(refs, self._choice(game, "D", "opponent_pick")["revealed"])
        self._act(game, "B", card=refs[0], reject=True)
        self._act(game, "D", card=top[3].ref, reject=True)
        game = self.replay(game, load=True)
        self._act(game, "D", card=refs[1])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["hand", "graveyard", "hand", "library", "graveyard"],
                         [game.state.cards[c.object_id].zone for c in (*top, spell)])
        self._private(game, top[3:])
        self.replay(game, load=True)

    def test_murmurs_uses_only_available_cards(self):
        for count in (0, 2):
            with self.subTest(count=count):
                game, spell, top = self._start("Murmurs from Beyond", {"U": 1, "C": 2}, count)
                if count:
                    self._choice(game, "A", "choose_opponent")
                    self._act(game, "A", opponent="B")
                    ctx = self._choice(game, "B", "opponent_pick")
                    self.assertEqual([c.ref for c in top], ctx["revealed"])
                    self._act(game, "B", card=top[0].ref)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(["graveyard", "hand"][:count], [game.state.cards[c.object_id].zone for c in top])
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def _order(self, game, arrivals):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        refs = [c.ref for c in arrivals]
        self._act(game, "C", cards=refs, reject=True)
        self._act(game, "A", cards=refs[:-1], reject=True)
        self._act(game, "A", cards=[refs[0]] * len(refs), reject=True)
        self._act(game, "A", cards=list(reversed(refs)))

    def test_hostile_negotiations_private_piles(self):
        game, spell, top = self._start("Hostile Negotiations", {"B": 1, "C": 3}, 7)
        life = game.state.players["A"].life
        self._choice(game, "A", "reveal")
        rows = game.packet("pilot:A", full=True)["state"]["players"]["A"]["exile_piles"]
        self.assertEqual({"pile_1": [c.ref for c in top[:3]], "pile_2": [c.ref for c in top[3:6]]},
                         {r["pile_id"]: r["visible_face_down_cards"] for r in rows})
        self._private(game, top[:6])
        self._act(game, "A", choice="pile_3", reject=True)
        self._act(game, "A", choice="pile_2")
        self._choice(game, "A", "choose_opponent")
        self._act(game, "A", opponent="A", reject=True)
        self._act(game, "A", opponent="C")
        ctx = self._choice(game, "C", "opponent_pick")
        self.assertEqual([c.ref for c in top[3:6]], ctx["face_up_cards"])
        self.assertEqual([True] * 3 + [False] * 3,
                         [game.state.cards[c.object_id].face_down for c in top[:6]])
        self._private(game, top[:3])
        self._act(game, "B", choice="pile_1", reject=True)
        self._act(game, "C", choice="pile_3", reject=True)
        game = self.replay(game, load=True)
        self._private(game, top[:3])
        self._act(game, "C", choice="pile_1")
        self._order(game, top[3:6])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([c.object_id for c in reversed(top[3:6])],
                         game.state.players["A"].zones["graveyard"][-4:-1])
        self.assertEqual(["hand"] * 3 + ["graveyard"] * 3 + ["library", "graveyard"],
                         [game.state.cards[c.object_id].zone for c in (*top, spell)])
        self.assertEqual(life - 3, game.state.players["A"].life)
        self._private(game, top[:3])
        self.replay(game, load=True)

    def test_hostile_negotiations_short_second_pile(self):
        ruling, = self.db.rulings(self.db.lookup("Hostile Negotiations"))
        self.assertEqual("2022-10-14", ruling.published_at)
        self.assertIn("turn the empty pile face up", ruling.comment)
        for count in (2, 4):
            with self.subTest(count=count):
                game, spell, top = self._start("Hostile Negotiations", {"B": 1, "C": 3}, count)
                life = game.state.players["A"].life
                ctx = self._choice(game, "A", "reveal")
                self.assertEqual((min(3, count), max(0, count - 3)), (ctx["pile_1_count"], ctx["pile_2_count"]))
                self._act(game, "A", choice="pile_2")
                self._choice(game, "A", "choose_opponent")
                self._act(game, "A", opponent="B")
                ctx = self._choice(game, "B", "opponent_pick")
                self.assertEqual([c.ref for c in top[3:]], ctx["face_up_cards"])
                self._private(game, top[:3])
                self._act(game, "B", choice="pile_2")
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self._private(game, top[:3])
                game = self.replay(game, load=True)
                self._order(game, top[:3])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(["graveyard"] * min(count, 3) + ["hand"] * max(0, count - 3),
                                 [game.state.cards[c.object_id].zone for c in top])
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(life - 3, game.state.players["A"].life)
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
