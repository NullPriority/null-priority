from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import reset_rules_fixture_session_with_empty_stack
from common import DB_PATH, keep_all, load_assets, make_session
from common import minimal_card_record
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.entry_state_templates import static_entry_state_handler
from quorune.engine import GameRuleError
from quorune.entry_counters import capture_prospective_entry_characteristics
from quorune.model import CardInstance
from quorune.oracle_ir import generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement_effects import ReplacementChoiceRequired
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime import prepare_zone_change_replacement
from quorune.semantic_runtime import typed_entry_life_payment_amount
from quorune.targets import TargetGroup
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from engine_advance_support import (
    clear_engine_priority,
    grant_priority_and_reset_checkpoint,
    reset_session_checkpoint_and_logs,
    set_phase_step,
)


def _record(text: str, *, name: str = "Typed Entry Fixture") -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000614012",
        name=name,
        mana_cost="",
        mana_value=0,
        type_line="Land",
        oracle_text=text,
        produced_mana=("G",),
    )


class TypedLandEntryCompilerTests(unittest.TestCase):
    def test_prospective_face_view_selects_the_land_without_mutating_the_card(self):
        from quorune.card_program_faces import prospective_face_view
        record = replace(_record('This land enters tapped.'), layout='modal_dfc',
            faces=({'name':'Front Spell'},{'name':'Back Land'}))
        card = CardInstance(object_id='face-preview',ref='FACE-PREVIEW',oracle_id=record.oracle_id,
            printed_name=record.name,owner='A',controller='A',zone='hand',annotations={'note':'retained'})
        view = prospective_face_view(record,card,'Back Land')
        self.assertEqual('Back Land',view.active_face)
        self.assertIsNone(card.active_face)
        self.assertEqual(card.logical_object_id,view.logical_object_id)
        self.assertIsNot(card.annotations,view.annotations)
        self.assertIs(card,prospective_face_view(record,card,'unknown face'))

    def test_reveal_entry_has_typed_private_hand_query_and_optional_replacement(self):
        from quorune.oracle_ir import compile_oracle_card
        text="As this land enters, you may reveal a Mountain or Forest card from your hand. If you don't, this land enters tapped."
        ir=compile_oracle_card(_record(text),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0];self.assertEqual('replacement_effect',node.kind)
        self.assertEqual(['forest','mountain'],node.handlers[0]['spec']['query']['subtypes_any'])
        self.assertIn('zone.entry.reveal_hand_or_tapped',node.capability_dependencies)

    def test_reveal_entry_contract_rejects_open_queries_and_untrusted_owner(self):
        from quorune.compiler.entry_reveal_templates import entry_reveal_spec
        from quorune.entry_reveal import EntryRevealSpec
        from quorune.semantic_runtime.entry_reveal import EntryRevealHandler
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from common import ROOT
        text="As this land enters, you may reveal a Mountain or Forest card from your hand. If you don't, this land enters tapped."
        spec=entry_reveal_spec(text,source_name='Typed Entry Fixture');self.assertIsNotNone(spec)
        descriptor={'handler_id':'replacement.zone.entry-reveal-hand.v1','schema_version':1,'event':'zone.change','spec':spec.to_dict()}
        self.assertEqual((),EntryRevealHandler().lower(descriptor,object()))
        for body in (text+' Draw a card.',text.replace('Mountain or Forest','blue creature'),text.replace('your hand','a graveyard')):
            self.assertIsNone(entry_reveal_spec(body,source_name='Typed Entry Fixture'))
        malformed=spec.to_dict();malformed['query']['numeric_characteristic']={'characteristic':'power','comparison':'at_least','value':1}
        with self.assertRaises(ValueError):EntryRevealSpec.from_dict(malformed)
        for value in ({**descriptor,'unknown':True},{**descriptor,'schema_version':True}):
            with self.assertRaises(ValueError):EntryRevealHandler().lower(value,object())
        registry_value=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(row for row in registry_value['capabilities'] if row['id']=='zone.entry.reveal_hand_or_tapped').update(status='blocked',blockers=['missing private reveal entry'])
        registry=CapabilityRegistry(registry_value);registry.mark_evidence_verified('0'*64)
        self.assertNotEqual('exact',compile_oracle_card(_record(text),capability_registry=registry).status)

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_closed_entry_state_family_lowers_to_capability_closed_programs(self):
        cases = (
            ("This land enters tapped.", "zone-entry-state-self-tapped-v1"),
            (
                "This land enters tapped unless you have two or more opponents.",
                "zone-entry-state-self-minimum-2-opponents-v1",
            ),
            (
                "This land enters tapped unless you control a Forest or an Island.",
                "zone-entry-state-self-controlled-basic-types-v1",
            ),
            (
                "As this land enters, you may pay 2 life. If you don't, it enters tapped.",
                "zone-entry-state-self-pay-2-life-v1",
            ),
            (
                "Lands you control enter untapped.",
                "zone-entry-state-controlled-lands-untapped-v1",
            ),
        )
        for index, (text, template_id) in enumerate(cases):
            with self.subTest(text=text):
                lowered = static_entry_state_handler(
                    text, source_name="Typed Entry Fixture"
                )
                self.assertIsNotNone(lowered)
                self.assertEqual(template_id, lowered[0])
                self.assertEqual("zone.entry.tapped_state", lowered[2])
                program = compile_card_program(
                    self.db,
                    replace(
                        _record(text),
                        oracle_id=(
                            f"00000000-0000-4000-8000-{614012 + index:012d}"
                        ),
                    ),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(
                    ("zone.entry.tapped_state",),
                    program.capability_dependencies,
                )
                self.assertTrue(program.trust_closure["trusted"])
                self.assertEqual([], program.to_dict()["residuals"])

    def test_entry_state_near_misses_remain_residual(self):
        variants = (
            "This land enters tapped unless you control a Gate.",
            "This land enters tapped unless an opponent has two creatures.",
            "As this land enters, you may pay X life. If you don't, it enters tapped.",
            "Lands your opponents control enter untapped.",
            "This land may enter tapped.",
        )
        for text in variants:
            with self.subTest(text=text):
                self.assertIsNone(
                    static_entry_state_handler(
                        text, source_name="Typed Entry Fixture"
                    )
                )

    def test_entry_state_probe_without_source_identity_fails_closed(self):
        self.assertIsNone(
            static_entry_state_handler(
                "If you would draw a card, draw two cards instead.",
                source_name="",
            )
        )
        self.assertIsNotNone(
            static_entry_state_handler(
                "This land enters tapped.",
                source_name="",
            )
        )

    def test_entry_state_compiler_mutation_is_killed(self):
        record = _record("This land enters tapped.")
        ordinary = compile_card_program(
            self.db,
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertTrue(ordinary.trust_closure["trusted"])
        with patch(
            "quorune.compiler.runtime_templates.static_entry_state_handler",
            return_value=None,
        ):
            mutant = compile_card_program(
                self.db,
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                trust_level="provisional",
            )
        self.assertFalse(mutant.trust_closure["trusted"])
        self.assertTrue(mutant.to_dict()["residuals"])


class TypedLandEntryRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.prepared_rules_by_players.clear()
        cls.db.close()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        return reset_rules_fixture_session_with_empty_stack(session)

    def add_card(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str = "hand",
        register_all: bool = False,
    ) -> CardInstance:
        record = self.db.lookup(name)
        self.assertIsNotNone(record, name)
        card = CardInstance(
            object_id=f"typed-entry:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        if register_all or any(
            static_entry_state_handler(line, source_name=record.name)
            is not None
            for line in record.oracle_text.splitlines()
        ):
            for program in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            ):
                if register_all or any(
                    handler.get("handler_id")
                    == "replacement.zone.entry-state.v1"
                    for handler in program.handlers
                ):
                    engine.semantics.put(program)
        return card

    @staticmethod
    def stage_main(engine, seat: str = "A") -> None:
        set_phase_step(engine, seat)
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine.state.players[seat].land_plays_remaining = 2

    @staticmethod
    def issue_priority(engine, seat: str = "A") -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine._grant_priority(seat)
        engine._issue_priority(seat)

    def legal_actions(self, session, seat: str = "A") -> list[dict]:
        decision = session.packet(f"pilot:{seat}", full=True)["decision"]
        self.assertIsNotNone(decision)
        return list(decision["legal_actions"])

    def existing_creature(self, engine, seat: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and not card.is_commander
            and "creature"
            in str(
                engine._effective_card_data(card).get("type_line") or ""
            ).casefold()
        )

    def test_land_entry_families_use_typed_snapshot_and_canonical_owners(self):
        session = self.session(6140121)
        engine = session.engine
        shock = self.add_card(engine, seat="A", name="Steam Vents", ref="L1")
        bond = self.add_card(engine, seat="A", name="Sea of Clouds", ref="L2")
        check = self.add_card(engine, seat="A", name="Hinterland Harbor", ref="L3")
        forest = self.add_card(engine, seat="A", name="Forest", ref="L4")

        life_before = engine.state.players["A"].life
        engine.move_card(
            shock.object_id,
            "battlefield",
            controller="A",
            entry_pay_life=True,
            log=False,
        )
        self.assertFalse(shock.tapped)
        self.assertEqual(life_before - 2, engine.state.players["A"].life)
        engine.move_card(bond.object_id, "battlefield", controller="A", log=False)
        self.assertFalse(bond.tapped)
        engine.move_card(forest.object_id, "battlefield", controller="A", log=False)
        engine.move_card(check.object_id, "battlefield", controller="A", log=False)
        self.assertFalse(check.tapped)

    def stage_typed_dual(self, record, *, life=40, force_tapped=False):
        from capability_registry_support import add_fixture_card
        from common import register_current_fixture_programs

        session = self.session(305614, players=2)
        engine = session.engine
        source = add_fixture_card(
            self.db, session, self.capabilities, record, seat="A", zone="hand", ref="Dual",
            register_programs=register_current_fixture_programs, card_cls=CardInstance,
        )
        source.known_to = ["A"]
        source.revealed_to = []
        if force_tapped:
            add_fixture_card(
                self.db, session, self.capabilities, self.db.lookup("Root Maze", fuzzy=False),
                seat="B", zone="battlefield", ref="Maze",
                register_programs=register_current_fixture_programs, card_cls=CardInstance,
            )
        registered = engine.semantics.programs_for_oracle(record.oracle_id)
        self.assertCountEqual(["zone.change", "intrinsic_ability", "intrinsic_ability"],
                              [program.event for program in registered])
        engine.state.players["A"].life = life
        self.stage_main(engine)
        self.issue_priority(engine)
        reset_session_checkpoint_and_logs(session, session.state, checkpoint_envelope)
        play, = (a for a in self.legal_actions(session) if a["id"] == f"play-land:{source.ref}")
        return session, source.object_id, play

    def activate_dual_mana(self, session, object_id, colors, subtype):
        from common import assert_fixture_replays

        land = session.state.cards[object_id]
        self.assertFalse(land.tapped)
        offers = [a for a in self.legal_actions(session) if a.get("source") == land.ref]
        self.assertCountEqual([f"intrinsic_{t}" for t in colors], [a["ability"] for a in offers])
        for action in offers:
            self.assertEqual("activate", action["action"])
            self.assertTrue(action["mana_ability"])
        chosen, = (a for a in offers if a["ability"] == f"intrinsic_{subtype}")
        other, = (a for a in offers if a["id"] != chosen["id"])
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        scenario.rejected_action(self, session.act, "pilot:B", {"action_id": chosen["id"]})
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": chosen["id"]})
        self.assertTrue(session.state.cards[object_id].tapped)
        self.assertFalse(session.state.stack)
        pool = session.state.players["A"].mana_pool
        self.assertEqual({colors[subtype]: 1}, {k: v for k, v in pool.items() if v})
        self.assertFalse([a for a in self.legal_actions(session)
                          if a.get("source") == land.ref and a["action"] == "activate"])
        before = authoritative_state_hash(session.state)
        scenario.rejected_action(self, session.act, "pilot:A", {"action_id": other["id"]})
        self.assertEqual(before, authoritative_state_hash(session.state))
        assert_fixture_replays(self, session, self.db, "typed-dual-land")

    def test_typed_dual_lands_enter_tapped_then_activate_each_intrinsic_mana_ability(self):
        from capability_registry_support import add_fixture_card
        from common import add_fixture_permanent, assert_fixture_replays, register_current_fixture_programs
        from runtime_assertion_support import advance_journey_until

        cases = (
            (self.db.lookup("Contaminated Aquifer", fuzzy=False), {"island": "U", "swamp": "B"}),
            (self.db.lookup("Idyllic Beachfront", fuzzy=False), {"plains": "W", "island": "U"}),
            (self.db.lookup("Sunlit Marsh", fuzzy=False), {"plains": "W", "swamp": "B"}),
            (self.db.lookup("Sacred Peaks", fuzzy=False), {"mountain": "R", "plains": "W"}),
            (self.db.lookup("Molten Tributary", fuzzy=False), {"island": "U", "mountain": "R"}),
            (self.db.lookup("Tangled Islet", fuzzy=False), {"forest": "G", "island": "U"}),
            (self.db.lookup("Haunted Mire", fuzzy=False), {"swamp": "B", "forest": "G"}),
            (self.db.lookup("Radiant Grove", fuzzy=False), {"forest": "G", "plains": "W"}),
            (self.db.lookup("Wooded Ridgeline", fuzzy=False), {"mountain": "R", "forest": "G"}),
            (self.db.lookup("Geothermal Bog", fuzzy=False), {"swamp": "B", "mountain": "R"}),
        )
        exercised = set()
        for record, colors in cases:
            for subtype, color in colors.items():
                with self.subTest(card=record.name, subtype=subtype, color=color):
                    session, object_id, play = self.stage_typed_dual(record)
                    self.assertNotIn("pay_life", play.get("choice_schema", {}))
                    self.assertNotIn(play["id"], json.dumps(session.packet("pilot:B", full=True)))
                    scenario.accepted_action(self, session.act, "pilot:A", {"action_id": play["id"]})
                    land = session.state.cards[object_id]
                    self.assertEqual(("battlefield", True), (land.zone, land.tapped))
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertFalse(session.state.stack)
                    types, subtypes, supertypes = session.engine._effective_type_parts(land)
                    self.assertEqual({"land"}, set(types))
                    self.assertEqual(set(colors), set(subtypes))
                    self.assertNotIn("basic", supertypes)
                    self.assertFalse([a for a in self.legal_actions(session)
                                      if a.get("source") == land.ref and a["action"] == "activate"])
                    before = authoritative_state_hash(session.state)
                    scenario.rejected_action(self, session.act, "pilot:A",
                                             {"action_id": f"activate:{land.ref}:intrinsic_{subtype}"})
                    self.assertEqual(before, authoritative_state_hash(session.state))

                    turn = session.state.turn_sequence
                    advance_journey_until(
                        self, session, lambda s: s.state.turn_sequence > turn and s.state.active_player == "A"
                        and s.state.phase == "precombat_main", decision_principal="pilot:A",
                    )
                    self.activate_dual_mana(session, object_id, colors, subtype)
                    exercised.add((record.oracle_id, color))
        self.assertEqual({
            ("c27b771d-b5ec-459a-a101-f078cb8d0184", "U"),
            ("c27b771d-b5ec-459a-a101-f078cb8d0184", "B"),
            ("0aea7e5d-40d7-46c7-a8a6-479cb8061e49", "W"),
            ("0aea7e5d-40d7-46c7-a8a6-479cb8061e49", "U"),
            ("a5e5a259-5fa7-4b01-93cb-a2b4aaf80927", "W"),
            ("a5e5a259-5fa7-4b01-93cb-a2b4aaf80927", "B"),
            ("fb69bc57-f05a-41c2-9b7b-9a9761ef0cd3", "R"),
            ("fb69bc57-f05a-41c2-9b7b-9a9761ef0cd3", "W"),
            ("58c592ed-20fc-481b-909b-2315567e5f20", "U"),
            ("58c592ed-20fc-481b-909b-2315567e5f20", "R"),
            ("4b1f68a2-b606-4c64-bd44-a9714808316d", "G"),
            ("4b1f68a2-b606-4c64-bd44-a9714808316d", "U"),
            ("b0b58a03-462c-4964-97c7-42bc777ec23e", "B"),
            ("b0b58a03-462c-4964-97c7-42bc777ec23e", "G"),
            ("32c91719-f3dd-4cc7-9e32-7d5ccf18f07c", "G"),
            ("32c91719-f3dd-4cc7-9e32-7d5ccf18f07c", "W"),
            ("c2ca3e20-23ca-4d2a-88a1-5e98ff884abb", "R"),
            ("c2ca3e20-23ca-4d2a-88a1-5e98ff884abb", "G"),
            ("e3b67368-1dd6-419b-a95d-7131b1dba23f", "B"),
            ("e3b67368-1dd6-419b-a95d-7131b1dba23f", "R"),
        }, exercised)

        # A basic type qualifies the card for the matching fetch, never for
        # the Basic supertype alone. Check every candidate, including omissions.
        for fetch, eligible in (
            ("Prismatic Vista", set()),
            ("Verdant Catacombs", {"Contaminated Aquifer", "Sunlit Marsh", "Tangled Islet", "Haunted Mire",
                                  "Radiant Grove", "Wooded Ridgeline", "Geothermal Bog"}),
            ("Flooded Strand", {"Contaminated Aquifer", "Idyllic Beachfront", "Sunlit Marsh", "Sacred Peaks",
                                "Molten Tributary", "Tangled Islet", "Radiant Grove"}),
        ):
            with self.subTest(fetch=fetch):
                game = self.session(305615, players=2)
                engine = game.engine
                source = add_fixture_permanent(engine, self.db, seat="A", name=fetch, ref="fetch")
                library = {}
                for index, (record, _) in enumerate((*cases, (self.db.lookup("Forest"), {}))):
                    card = add_fixture_card(
                        self.db, game, self.capabilities, record, seat="A", zone="library",
                        ref=f"private-dual-{index}", register_programs=register_current_fixture_programs,
                        card_cls=CardInstance,
                    )
                    card.known_to = []
                    card.revealed_to = []
                    library[record.name] = card
                self.stage_main(engine)
                self.issue_priority(engine)
                reset_session_checkpoint_and_logs(game, game.state, checkpoint_envelope)
                action, = (a for a in self.legal_actions(game) if a.get("source") == source.ref)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
                advance_journey_until(self, game, lambda s: s.state.pending_decision.kind == "search.fetch")
                choice = game.packet("pilot:A", full=True)["decision"]
                offered = {a["id"] for a in choice["ctx"]["search_cards"]}
                self.assertEqual(eligible, {n for n, c in library.items() if n != "Forest" and c.ref in offered})
                self.assertEqual(fetch != "Flooded Strand", library["Forest"].ref in offered)
                self.assertNotIn("private-dual-", json.dumps(game.packet("pilot:B", full=True)))
                before = authoritative_state_hash(game.state)
                invalid = next(c for c in library.values() if c.ref not in offered)
                scenario.rejected_action(self, game.act, "pilot:A", {"action_id": "choose", "search_card": invalid.ref})
                self.assertEqual(before, authoritative_state_hash(game.state))
                selected = library[sorted(eligible)[0] if eligible else "Forest"]
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "search_card": selected.ref})
                moved = game.state.cards[selected.object_id]
                self.assertEqual(("battlefield", bool(eligible)), (moved.zone, moved.tapped))
                assert_fixture_replays(self, game, self.db, "typed-dual-search")

    def test_typed_shock_lands_payment_tapped_entry_and_intrinsic_mana(self):
        from common import assert_fixture_replays

        cases = (
            (self.db.lookup("Overgrown Tomb", fuzzy=False), {"swamp": "B", "forest": "G"}),
            (self.db.lookup("Sacred Foundry", fuzzy=False), {"mountain": "R", "plains": "W"}),
            (self.db.lookup("Blood Crypt", fuzzy=False), {"swamp": "B", "mountain": "R"}),
            (self.db.lookup("Steam Vents", fuzzy=False), {"island": "U", "mountain": "R"}),
            (self.db.lookup("Hallowed Fountain", fuzzy=False), {"plains": "W", "island": "U"}),
            (self.db.lookup("Watery Grave", fuzzy=False), {"island": "U", "swamp": "B"}),
            (self.db.lookup("Breeding Pool", fuzzy=False), {"forest": "G", "island": "U"}),
            (self.db.lookup("Stomping Ground", fuzzy=False), {"mountain": "R", "forest": "G"}),
            (self.db.lookup("Godless Shrine", fuzzy=False), {"plains": "W", "swamp": "B"}),
            (self.db.lookup("Temple Garden", fuzzy=False), {"forest": "G", "plains": "W"}),
        )
        completed = {}
        for record, colors in cases:
            for branch in (*colors, "decline", "insufficient", "forced"):
                with self.subTest(card=record.name, branch=branch):
                    life = 1 if branch == "insufficient" else 40
                    session, object_id, play = self.stage_typed_dual(
                        record, life=life, force_tapped=branch == "forced",
                    )
                    price = play["choice_schema"]["pay_life"]
                    self.assertEqual(("boolean", False, 2), (price["type"], price["default"], price["life"]))
                    if branch == "insufficient":
                        before = authoritative_state_hash(session.state)
                        refusal = scenario.rejected_action(
                            self, session.act, "pilot:A", {"action_id": play["id"], "pay_life": True},
                        )
                        self.assertIn("Cannot pay more life", refusal.summary)
                        self.assertEqual(before, authoritative_state_hash(session.state))
                    pay = branch in colors or branch == "forced"
                    scenario.accepted_action(self, session.act, "pilot:A",
                                             {"action_id": play["id"], "pay_life": pay})
                    if branch == "forced":
                        self.assertEqual("replacement.order", session.state.pending_decision.kind)
                        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
                        self.assertEqual(("hand", life), (session.state.cards[object_id].zone,
                                                          session.state.players["A"].life))
                        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                        self.assertEqual(2, len(options))
                        payment, = (o for o in options if "pay 2 life" in o["label"].casefold())
                        choose = {"action_id": "choose", "replacement": payment["id"]}
                        before = authoritative_state_hash(session.state)
                        scenario.rejected_action(self, session.act, "pilot:B", choose)
                        self.assertEqual(before, authoritative_state_hash(session.state))
                        scenario.accepted_action(self, session.act, "pilot:A", choose)
                    land = session.state.cards[object_id]
                    self.assertEqual(("battlefield", "A", branch not in colors),
                                     (land.zone, land.controller, land.tapped))
                    self.assertEqual(life - (2 if pay else 0), session.state.players["A"].life)
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertFalse(session.state.stack)
                    types, subtypes, supertypes = session.engine._effective_type_parts(land)
                    self.assertEqual({"land"}, set(types))
                    self.assertEqual(set(colors), set(subtypes))
                    self.assertNotIn("basic", supertypes)
                    if branch in colors:
                        self.activate_dual_mana(session, object_id, colors, branch)
                    else:
                        self.assertFalse([a for a in self.legal_actions(session)
                                          if a.get("source") == land.ref and a["action"] == "activate"])
                        before = authoritative_state_hash(session.state)
                        for subtype in colors:
                            scenario.rejected_action(self, session.act, "pilot:A",
                                                     {"action_id": f"activate:{land.ref}:intrinsic_{subtype}"})
                            self.assertEqual(before, authoritative_state_hash(session.state))
                        assert_fixture_replays(self, session, self.db, "shock-land-entry")
                    completed.setdefault(record.oracle_id, set()).add(colors.get(branch, branch))
        expected = {
            "975ec9a3-6f20-4177-8211-82526e092538": {"B", "G"},
            "45181cb8-2090-4471-ba90-e5a8f04d525f": {"R", "W"},
            "43985bbc-a0f6-4812-984e-392bc8562633": {"B", "R"},
            "17039058-822d-409f-938c-b727a366ba63": {"U", "R"},
            "f1750962-a87c-49f6-b731-02ae971ac6ea": {"W", "U"},
            "fc9ec820-4245-4a96-b009-5308a818ca58": {"U", "B"},
            "20283c4a-f1f0-42f0-bc08-6da87474426b": {"G", "U"},
            "16052b52-ade1-406f-a06b-ce7ea607fb63": {"R", "G"},
            "73864fcc-1bde-4bc0-831e-2b93e546e417": {"W", "B"},
            "f413a83d-a40d-434c-b20a-4c707c0527fa": {"G", "W"},
        }
        self.assertEqual({oid: outputs | {"decline", "insufficient", "forced"}
                          for oid, outputs in expected.items()}, completed)

    def test_bond_land_uses_current_four_player_opponent_count(self):
        four = self.session(6140122, players=4)
        bond = self.add_card(
            four.engine, seat="A", name="Sea of Clouds", ref="L5"
        )
        four.engine.move_card(
            bond.object_id, "battlefield", controller="A", log=False
        )
        self.assertFalse(bond.tapped)

        duel = self.session(6140123, players=2)
        duel_bond = self.add_card(
            duel.engine, seat="A", name="Sea of Clouds", ref="L6"
        )
        duel.engine.move_card(
            duel_bond.object_id, "battlefield", controller="A", log=False
        )
        self.assertTrue(duel_bond.tapped)

    def test_two_simultaneous_shock_lands_reserve_one_combined_price(self):
        from quorune.zone_transitions import ZoneTransitionOwner
        from quorune.land_entry_coordination import preflight_batched_entry_life_payments

        session = self.session(6140122)
        engine = session.engine
        ids = [self.add_card(engine, seat="A", name="Steam Vents", ref=ref).object_id
               for ref in ("L11", "L12")]

        def enter():
            ZoneTransitionOwner(engine).move_cards_simultaneously(
                [(oid, "battlefield") for oid in ids], reason="simultaneous entry",
                destination_controllers=dict.fromkeys(ids, "A"),
                entry_pay_life=dict.fromkeys(ids, True),
            )

        engine.state.players["A"].life = 3
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "no prepared entry"):
            preflight_batched_entry_life_payments(engine, {}, dict.fromkeys(ids, True))
        with self.assertRaisesRegex(GameRuleError, "Cannot pay more life"):
            enter()
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(all(engine.state.cards[oid].zone == "hand" for oid in ids))
        engine.state.players["A"].life = 5
        enter()
        self.assertEqual(1, engine.state.players["A"].life)
        for oid in ids:
            self.assertEqual("battlefield", engine.state.cards[oid].zone)
            self.assertFalse(engine.state.cards[oid].tapped)


    def test_shock_land_payment_is_prepared_before_zone_mutation(self):
        session = self.session(6140124)
        engine = session.engine
        shock = self.add_card(engine, seat="A", name="Steam Vents", ref="L7")
        engine.state.players["A"].life = 1
        before = copy.deepcopy(engine.state)
        with self.assertRaisesRegex(GameRuleError, "Cannot pay more life"):
            engine.move_card(
                shock.object_id,
                "battlefield",
                controller="A",
                entry_pay_life=True,
                log=False,
            )
        self.assertEqual("hand", shock.zone)
        self.assertEqual(before.players["A"].life, engine.state.players["A"].life)
        self.assertIn(shock.object_id, engine.state.players["A"].zones["hand"])

    def test_ambient_untapped_competes_with_intrinsic_tapped_entry(self):
        session = self.session(6140125)
        engine = session.engine
        ambient = self.add_card(
            engine, seat="A", name="Spelunking", ref="E1", zone="battlefield"
        )
        ambient.controller = "A"
        land = self.add_card(
            engine, seat="A", name="Temple of Mystery", ref="L8"
        )
        with self.assertRaises(ReplacementChoiceRequired) as caught:
            engine.move_card(
                land.object_id, "battlefield", controller="A", log=False
            )
        self.assertEqual("hand", land.zone)
        legal = caught.exception.pending.choice.legal_selections
        intrinsic = next(value for value in legal if land.ref in value)
        engine.move_card(
            land.object_id,
            "battlefield",
            controller="A",
            replacement_selections=(intrinsic,),
            log=False,
        )
        self.assertFalse(land.tapped)

    def test_entry_preparation_rejects_stale_face_and_rolls_back(self):
        session = self.session(6140126)
        engine = session.engine
        card = self.add_card(
            engine,
            seat="A",
            name="Barkchannel Pathway // Tidechannel Pathway",
            ref="M1",
        )
        front, _ = capture_prospective_entry_characteristics(
            engine, card=card, enter_face="Barkchannel Pathway"
        )
        prepared = prepare_zone_change_replacement(
            engine,
            card,
            "battlefield",
            destination_controller="A",
            entry_characteristics=front,
            error_type=GameRuleError,
        )
        back, _ = capture_prospective_entry_characteristics(
            engine, card=card, enter_face="Tidechannel Pathway"
        )
        with self.assertRaisesRegex(GameRuleError, "does not match"):
            prepare_zone_change_replacement(
                engine,
                card,
                "battlefield",
                destination_controller="A",
                entry_characteristics=back,
                prepared=prepared,
                error_type=GameRuleError,
            )
        self.assertEqual("hand", card.zone)

    def test_selected_mdfc_face_isolates_entry_program(self):
        session = self.session(61401261)
        engine = session.engine
        record = self.db.lookup(
            "Agadeem's Awakening // Agadeem, the Undercrypt"
        )
        self.assertIsNotNone(record)
        card = CardInstance(
            object_id="typed-entry:mdfc-shock",
            ref="M2",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="hand",
            known_to=["A"],
            revealed_to=[],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players["A"].zones["hand"].append(card.object_id)
        for program in generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        ):
            engine.semantics.put(program)
        self.assertEqual(
            0,
            typed_entry_life_payment_amount(
                engine,
                record,
                card=card,
                prospective_name="Agadeem's Awakening",
            ),
        )
        self.assertEqual(
            3,
            typed_entry_life_payment_amount(
                engine,
                record,
                card=card,
                prospective_name="Agadeem, the Undercrypt",
            ),
        )

    def test_glasswing_faces_compose_aura_attachment_with_tapped_entry(self):
        session = self.session(61401263)
        engine = session.engine
        land = self.add_card(
            engine,
            seat="A",
            name="Glasswing Grace // Age-Graced Chapel",
            ref="G1",
            register_all=True,
        )
        aura = self.add_card(
            engine,
            seat="A",
            name="Glasswing Grace // Age-Graced Chapel",
            ref="G2",
            register_all=True,
        )
        target_ref = engine.create_token(
            "A",
            name="Assurance Creature",
            characteristics={
                "type_line": "Token Creature — Test",
                "colors": ["W"],
                "power": "2",
                "toughness": "2",
                "keywords": [],
            },
        )[0]
        target = engine._resolve_object(
            "A", target_ref, zones={"battlefield"}
        )
        engine.state.players["A"].mana_pool["W"] = 5
        self.stage_main(engine)
        self.issue_priority(engine)

        land_action = next(
            action
            for action in self.legal_actions(session)
            if action["id"] == f"play-land:{land.ref}"
        )
        played = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": land_action["id"]})
        self.assertEqual("battlefield", land.zone)
        self.assertEqual("Age-Graced Chapel", land.active_face)
        self.assertTrue(land.tapped)

        cast_action = next(
            action
            for action in self.legal_actions(session)
            if action["id"] == f"cast:{aura.ref}"
        )
        self.assertIn(target.ref, cast_action["target_schema"]["legal_refs"])
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": cast_action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"W": 5},
            },
        )
        clear_engine_priority(engine)
        engine._prepare_stack_resolution()

        self.assertEqual("battlefield", aura.zone)
        self.assertEqual("Glasswing Grace", aura.active_face)
        self.assertEqual(target.object_id, aura.attached_to)
        characteristics = engine._effective_card_data(target)
        self.assertEqual("4", characteristics["power"])
        self.assertEqual("4", characteristics["toughness"])
        self.assertGreaterEqual(
            {keyword.casefold() for keyword in characteristics["keywords"]},
            {"flying", "lifelink"},
        )

    def test_lotus_field_composes_tapped_entry_with_controller_relative_hexproof(
        self,
    ):
        session = self.session(61401264)
        engine = session.engine
        field = self.add_card(
            engine,
            seat="B",
            name="Lotus Field",
            ref="LF1",
            register_all=True,
        )
        engine.move_card(
            field.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        self.assertTrue(field.tapped)
        field_keywords = {
            keyword.casefold()
            for keyword in engine._effective_card_data(field)["keywords"]
        }
        self.assertIn(
            "hexproof",
            field_keywords,
        )

        group = TargetGroup.from_mapping(
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
            }
        )
        source_a = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
        )
        row_a = next(
            row
            for row in engine._target_candidate_rows("A", group)
            if row["ref"] == field.ref
        )
        self.assertFalse(
            engine._target_row_matches(
                "A", group, row_a, source_ref=source_a.ref, as_target=True
            )
        )
        self.assertTrue(
            engine._target_row_matches(
                "A", group, row_a, source_ref=source_a.ref, as_target=False
            )
        )
        source_b = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B" and card is not field
        )
        row_b = next(
            row
            for row in engine._target_candidate_rows("B", group)
            if row["ref"] == field.ref
        )
        self.assertTrue(
            engine._target_row_matches(
                "B", group, row_b, source_ref=source_b.ref, as_target=True
            )
        )

    def test_ruins_of_oran_rief_composes_tapped_entry_with_characteristic_target(
        self,
    ):
        session = self.session(61401266)
        engine = session.engine
        ruins = self.add_card(
            engine,
            seat="A",
            name="Ruins of Oran-Rief",
            ref="ROR1",
            register_all=True,
        )
        target_ref = engine.create_token(
            "A",
            name="Colorless Entrant",
            characteristics={
                "type_line": "Token Creature — Construct",
                "colors": [],
                "power": "1",
                "toughness": "1",
                "keywords": [],
            },
        )[0]
        target = engine._resolve_object(
            "A", target_ref, zones={"battlefield"}
        )
        self.assertEqual(
            engine.state.turn_sequence,
            target.entered_battlefield_turn_sequence,
        )
        engine.move_card(
            ruins.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.assertTrue(ruins.tapped)

        self.stage_main(engine)
        self.issue_priority(engine)
        action_id = f"activate:{ruins.ref}:ab3"
        self.assertNotIn(
            action_id,
            {action["id"] for action in self.legal_actions(session)},
        )

        ruins.tapped = False
        self.issue_priority(engine)
        action = next(
            action
            for action in self.legal_actions(session)
            if action["id"] == action_id
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": action_id, "targets": [target.ref]},
        )
        self.assertTrue(ruins.tapped)
        for seat in engine.seats:
            passed = scenario.accepted_action(self, session.act, f"pilot:{seat}", {"action_id": "pass"})
        self.assertEqual(1, target.counters.get("+1/+1", 0))

    def test_modal_land_face_entry_still_loses_its_printed_tap_rule_under_blood_moon(self):
        session = self.session(61401268)
        engine = session.engine
        self.add_card(engine,seat='A',name='Blood Moon',ref='FACE-MOON',zone='battlefield',register_all=True)
        land = self.add_card(engine,seat='A',name='Glasswing Grace // Age-Graced Chapel',ref='FACE-LAND',register_all=True)
        self.stage_main(engine);self.issue_priority(engine)
        self.assertIsNone(land.active_face)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'play-land:'+land.ref})
        current=session.state.cards[land.object_id]
        self.assertEqual('Age-Graced Chapel',current.active_face)
        self.assertFalse(current.tapped)
        self.assertIn('mountain',engine._type_parts(engine._effective_card_data(current)['type_line'])[1])
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'modal-land-entry-moon';session.save(path)
            replayed=replay_record(path,self.db,verify=True)
            self.assertTrue(replayed['ok'],replayed)

    def test_fell_faces_compose_target_revalidation_with_tapped_entry(self):
        session = self.session(61401265)
        engine = session.engine
        land = self.add_card(
            engine,
            seat="A",
            name="Fell the Profane // Fell Mire",
            ref="F1",
            register_all=True,
        )
        spell = self.add_card(
            engine,
            seat="A",
            name="Fell the Profane // Fell Mire",
            ref="F2",
            register_all=True,
        )
        target = self.existing_creature(engine, "B")
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        engine.state.players["A"].mana_pool["B"] = 4
        self.stage_main(engine)
        self.issue_priority(engine)

        played = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": f"play-land:{land.ref}"}
        )
        self.assertEqual("Fell Mire", land.active_face)
        self.assertTrue(land.tapped)

        cast_action = next(
            action
            for action in self.legal_actions(session)
            if action["id"] == f"cast:{spell.ref}"
        )
        self.assertIn("target_schema", cast_action, cast_action)
        self.assertIn(target.ref, cast_action["target_schema"]["legal_refs"])
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": cast_action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"B": 4},
            },
        )
        self.assertEqual("stack", spell.zone)
        engine.move_card(target.object_id, "hand", log=False)
        clear_engine_priority(engine)
        engine._prepare_stack_resolution()

        self.assertFalse(engine.state.stack)
        self.assertEqual("graveyard", spell.zone)
        self.assertEqual("hand", target.zone)

    @patch("_quorune_rules_native.AnnouncedManaValueTargetCompiler.distinct", return_value=None)
    def test_agadeem_residual_spell_stays_fail_closed_while_land_entry_executes(
        self, omitted_front_template,
    ):
        session = self.session(61401266)
        engine = session.engine
        card = self.add_card(
            engine,
            seat="A",
            name="Agadeem's Awakening // Agadeem, the Undercrypt",
            ref="A1",
            register_all=True,
        )
        engine.state.config.semantic_policy = "trusted_only"
        engine.state.players["A"].mana_pool["B"] = 3
        self.stage_main(engine)
        self.issue_priority(engine)
        actions = self.legal_actions(session)
        self.assertIn(
            f"play-land:{card.ref}", {action["id"] for action in actions}
        )
        self.assertNotIn(
            f"cast:{card.ref}", {action["id"] for action in actions}
        )

        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A", {"action_id": f"cast:{card.ref}"}
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        played = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": f"play-land:{card.ref}"}
        )
        self.assertEqual("battlefield", card.zone)
        self.assertEqual("Agadeem, the Undercrypt", card.active_face)
        self.assertTrue(card.tapped)

    def test_only_historical_v3_registry_can_use_entry_adapter(self):
        session = self.session(61401262)
        engine = session.engine
        current = self.add_card(
            engine, seat="A", name="Temple of Mystery", ref="H1"
        )
        historical = self.add_card(
            engine, seat="A", name="Temple of Mystery", ref="H2"
        )
        for program in tuple(
            engine.semantics.programs_for_oracle(
                current.oracle_id,
                active_zone="all",
                event="zone.change",
            )
        ):
            if any(
                descriptor.get("handler_id")
                == "replacement.zone.entry-state.v1"
                for descriptor in program.handlers
            ):
                engine.semantics.remove(program.key)
        engine.semantics._runtime_handler_compatibility.pop(
            (current.oracle_id, "all", "zone.change"), None
        )

        engine.move_card(
            current.object_id, "battlefield", controller="A", log=False
        )
        self.assertFalse(current.tapped)

        # Missing compatibility metadata is the historical Game Record v3
        # signal established by SemanticRegistry.load().
        engine.semantics._runtime_handler_compatibility_enabled = True
        engine.move_card(
            historical.object_id, "battlefield", controller="A", log=False
        )
        self.assertTrue(historical.tapped)

    def _low_life_competing_land_entry(self, *, legacy=False):
        session = self.session(6140127)
        engine = session.engine
        ambient = next(
            card for card in engine.state.cards.values()
            if card.owner == "B" and card.printed_name == "Spelunking"
        )
        land = next(
            card for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Steam Vents"
        )
        engine.move_card(ambient.object_id, "battlefield", controller="A", log=False)
        if land.zone != "hand":
            engine.move_card(land.object_id, "hand", log=False)
        self.stage_main(engine)
        engine.state.players["A"].life = 1
        if legacy:
            engine.state.land_entry_affordability_version = None
        grant_priority_and_reset_checkpoint(session, 'A', checkpoint_fn=checkpoint_envelope)
        return session, land

    def test_unaffordable_land_entry_rejects_before_opening_replacement_order(self):
        from quorune.record import authoritative_state_hash

        session, land = self._low_life_competing_land_entry()
        self.assertEqual(1, session.state.land_entry_affordability_version)
        priority = session.engine.permissions.capability_for("pilot:A")
        before = authoritative_state_hash(session.state)
        command = {"action_id": f"play-land:{land.ref}"}
        refused = scenario.rejected_action_without_message(self, session.act, "pilot:A", {**command, "pay_life": True})
        self.assertIn("Cannot pay more life", refused.summary)
        self.assertEqual("priority", session.state.pending_decision.kind)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(priority.token, session.engine.permissions.capability_for("pilot:A").token)

        accepted = scenario.accepted_action(self, session.act, "pilot:A", {**command, "pay_life": False})
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        option = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
        entry = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "replacement": option})
        self.assertEqual("battlefield", session.state.cards[land.object_id].zone)
        self.assertEqual(1, session.state.players["A"].life)
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory) / "corrected-low-life-entry"
            session.save(record)
            result = replay_record(record, self.db, verify=True)
            self.assertTrue(result["ok"], result)

    def test_legacy_unaffordable_pending_land_entry_keeps_its_exact_record(self):
        from quorune import CommanderSession
        from quorune.record import authoritative_state_hash

        session, land = self._low_life_competing_land_entry(legacy=True)
        self.assertNotIn("land_entry_affordability_version", session.state.to_dict())
        result = session.act("pilot:A", {"action_id": f"play-land:{land.ref}", "pay_life": True})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual("hand", session.state.cards[land.object_id].zone)
        unchanged = authoritative_state_hash(session.state)
        from quorune.land_entry_coordination import SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT

        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(1, sum(x["id"] == SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT for x in options))
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        for option in options:
            if option["id"] == SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT:
                continue
            failed = session.act("pilot:A", {"action_id": "choose", "replacement": option["id"]})
            self.assertFalse(failed.ok)
            self.assertIn("Cannot pay more life", failed.summary)
            self.assertEqual(unchanged, authoritative_state_hash(session.state))
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory) / "legacy-low-life-entry"
            session.save(record)
            result = replay_record(record, self.db, verify=True)
            self.assertTrue(result["ok"], result)
            self.assertEqual(unchanged, result["final_state_hash"])
            recovered = CommanderSession.load(self.db, record)
            choose = {"action_id": "choose", "replacement": SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT}
            self.assertFalse(recovered.act("pilot:B", choose).ok)
            accepted = scenario.accepted_action(self, recovered.act, "pilot:A", choose)
            self.assertEqual("replacement.order", recovered.state.pending_decision.kind)
            choices = recovered.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            self.assertNotIn(SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT, [choice["id"] for choice in choices])
            completed = recovered.act("pilot:A", {"action_id": "choose", "replacement": choices[0]["id"]})
            self.assertTrue(completed.ok, completed.summary)
            self.assertEqual("battlefield", recovered.state.cards[land.object_id].zone)
            self.assertEqual(1, recovered.state.players["A"].life)
            finished = Path(directory) / "recovered-entry"
            recovered.save(finished)
            proof = replay_record(finished, self.db, verify=True)
            self.assertTrue(proof["ok"], proof)
            self.assertEqual(authoritative_state_hash(recovered.state), proof["final_state_hash"])

    def test_competing_land_entry_choice_is_private_and_replayable(self):
        session = self.session(6140127)
        engine = session.engine
        ambient = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B" and card.printed_name == "Spelunking"
        )
        land = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Steam Vents"
        )
        engine.move_card(
            ambient.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        if land.zone != "hand":
            engine.move_card(land.object_id, "hand", log=False)
        self.stage_main(engine)
        grant_priority_and_reset_checkpoint(session, 'A', checkpoint_fn=checkpoint_envelope)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        land = engine.state.cards[land.object_id]
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertEqual(["A"], engine.state.pending_decision.actors)
        projector = StateProjector(self.db, engine.state)
        projected_a = projector._decision("pilot:A")
        self.assertIsNotNone(projected_a)
        self.assertIsNone(projector._decision("pilot:B"))
        self.assertNotIn("replacement_batch", json.dumps(projected_a))
        self.assertNotIn("priority_response", json.dumps(projected_a))
        self.assertEqual("hand", land.zone)
        selected = projected_a["ctx"]["options"][0]["id"]
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "replacement": selected},
        )
        land = engine.state.cards[land.object_id]
        self.assertEqual("battlefield", land.zone)
        replay = assert_saved_fixture_replay(self, session, "typed-land-entry-record")
        self.assertEqual(2, replay["commands"])


if __name__ == "__main__":
    unittest.main()


class RevealEntryRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        from quorune.deck import DeckDefinition,DeckEntry
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'reveal-entry.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/reveal-entry-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Reveal entry',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])
    tearDownClass = native_database_teardown()
    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Witnesses
    session=_Witnesses.session
    add=_Witnesses.add
    checkpoint=_Witnesses.checkpoint
    replay=_Witnesses.replay

    def ready(self,s,source):
        e=s.engine;e.permissions.invalidate_current();e.state.pending_decision=None;e.state.started=True
        set_phase_step(e, 'A')
        e.state.priority_passes = []
        e._grant_priority('A');e.pump()
        return next(row for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if row.get('card')==source.ref)

    def test_original_game_trail_private_choice_selected_reveal_untapped_entry_and_pending_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        s=self.session(360001);e=s.engine;source=self.add(e,'Game Trail',zone='hand')
        forest=self.add(e,'Forest',zone='hand');island=self.add(e,'Island',zone='hand')
        foreign=self.add(e,'Mountain',seat='B',zone='hand')
        p=compile_best_available_card_program(self.db,self.db.lookup('Game Trail'),semantic_registry=e.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(p,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        action=self.ready(s,source);self.checkpoint(s)
        accepted=s.act('pilot:A',{'action_id':action['id']});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('replacement.order',s.state.pending_decision.kind);self.assertEqual('hand',e.state.cards[source.object_id].zone)
        choices=s.packet('pilot:A',full=True)['decision']['ctx']['options']
        self.assertTrue(any(forest.ref in row['id'] for row in choices));self.assertFalse(any(island.ref in row['id'] or foreign.ref in row['id'] for row in choices))
        projection=json.dumps(s.projector._snapshot('pilot:D'),sort_keys=True)
        for card in (forest,island,foreign):self.assertNotIn(card.ref,projection)
        self.assertNotIn('Reveal Forest',json.dumps(s.packet('pilot:D',full=True),sort_keys=True))
        resumed=self.replay(s,load=True);choices=resumed.packet('pilot:A',full=True)['decision']['ctx']['options']
        chosen=next(row['id'] for row in choices if forest.ref in row['id']);before=authoritative_state_hash(resumed.state)
        for principal,value in [('pilot:C',chosen),('pilot:A','unknown-reveal')]:
            denied=resumed.act(principal,{'action_id':'choose','replacement':value});self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(resumed.state))
        accepted=resumed.act('pilot:A',{'action_id':'choose','replacement':chosen});self.assertTrue(accepted.ok,accepted.summary)
        land=resumed.state.cards[source.object_id];self.assertEqual('battlefield',land.zone);self.assertFalse(land.tapped)
        revealed=resumed.state.cards[forest.object_id];self.assertEqual('hand',revealed.zone)
        self.assertEqual(set('ABCD'),set(revealed.known_to));self.assertEqual(['A'],revealed.revealed_to)
        projection=json.dumps(resumed.projector._snapshot('pilot:D'),sort_keys=True);self.assertIn(forest.ref,projection)
        self.assertNotIn(island.ref,projection);self.assertNotIn(foreign.ref,projection);self.replay(resumed,load=True)

    def test_original_flamekin_village_private_entry_then_stale_haste_target_replays(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.record import authoritative_state_hash
        session = self.session(360009)
        engine = session.engine
        source = self.add(engine, 'Flamekin Village', zone='hand')
        elemental = self.add(engine, 'Fire Elemental', zone='hand')
        target = self.add(engine, 'Generic Bound Body', ref='village-haste-target')
        removal = self.add(engine, 'Murder', zone='hand')
        program = compile_best_available_card_program(self.db, self.db.lookup('Flamekin Village'), semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')['strict_capability_ready'])
        action = self.ready(session, source)
        engine.state.players['A'].mana_pool.update({'R': 1, 'B': 2, 'C': 1})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id']}).ok)
        options = session.packet('pilot:A', full=True)['decision']['ctx']['options']
        choice = next(row['id'] for row in options if elemental.ref in row['id'])
        self.assertNotIn(elemental.ref, str(session.packet('pilot:D', full=True)))
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:C', {'action_id': 'choose', 'replacement': choice})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A', {'action_id': 'choose', 'replacement': choice}).ok)
        self.assertFalse(engine.state.cards[source.object_id].tapped)
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'].startswith('activate:' + source.ref + ':') and 'target_schema' in row)
        accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(engine.state.cards[source.object_id].tapped)
        while session.pending_principals()[0] != 'pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row.get('card') == removal.ref)
        accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        BoundEffectProgramRuntimeTests.resolve(self, session)
        self.assertEqual('graveyard', engine.state.cards[target.object_id].zone)
        self.assertFalse(engine.state.cards[target.object_id].annotations.get('keywords'))
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_original_game_trail_decline_and_no_match_enter_tapped_without_reveal(self):
        for matching in (False,True):
            s=self.session(360002+int(matching));e=s.engine;source=self.add(e,'Game Trail',zone='hand')
            card=self.add(e,'Forest' if matching else 'Island',zone='hand')
            action=self.ready(s,source);self.checkpoint(s);accepted=s.act('pilot:A',{'action_id':action['id']});self.assertTrue(accepted.ok,accepted.summary)
            if matching:
                options=s.packet('pilot:A',full=True)['decision']['ctx']['options']
                choice=next(row['id'] for row in options if row['label']=='Enter tapped without revealing a card')
                accepted=s.act('pilot:A',{'action_id':'choose','replacement':choice});self.assertTrue(accepted.ok,accepted.summary)
            current=e.state.cards[source.object_id];self.assertEqual('battlefield',current.zone);self.assertTrue(current.tapped)
            self.assertEqual(['A'],e.state.cards[card.object_id].known_to)
            self.assertNotIn(card.ref,json.dumps(s.projector._snapshot('pilot:D'),sort_keys=True));self.replay(s,load=True)

    def test_original_secluded_glen_matches_kindred_subtype_without_creature_requirement(self):
        s=self.session(360004);e=s.engine;source=self.add(e,'Secluded Glen',zone='hand')
        card=self.add(e,'Bitterblossom',zone='hand');action=self.ready(s,source);self.checkpoint(s)
        accepted=s.act('pilot:A',{'action_id':action['id']});self.assertTrue(accepted.ok,accepted.summary)
        options=s.packet('pilot:A',full=True)['decision']['ctx']['options'];choice=next(row['id'] for row in options if card.ref in row['id'])
        accepted=s.act('pilot:A',{'action_id':'choose','replacement':choice});self.assertTrue(accepted.ok,accepted.summary)
        self.assertFalse(e.state.cards[source.object_id].tapped);self.replay(s,load=True)

    def test_original_copy_land_applies_copied_reveal_choice_to_copier_controller_and_replays(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests
        s=self.session(360005);e=s.engine;source=self.add(e,'Copy Land',zone='hand')
        target=self.add(e,'Game Trail',seat='B');reveal=self.add(e,'Forest',zone='hand')
        e.state.players['A'].mana_pool.update({'U':1,'C':2});self.ready(s,source);self.checkpoint(s)
        action=next(row for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if row.get('card')==source.ref)
        accepted=s.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        BoundEffectProgramRuntimeTests.resolve(self,s);self.assertEqual('replacement.order',s.state.pending_decision.kind)
        options=s.packet('pilot:A',full=True)['decision']['ctx']['options'];copy=next(row['id'] for row in options if target.ref in row['id'])
        accepted=s.act('pilot:A',{'action_id':'choose','replacement':copy});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('replacement.order',s.state.pending_decision.kind);self.replay(s,load=True)
        options=s.packet('pilot:A',full=True)['decision']['ctx']['options'];choice=next(row['id'] for row in options if reveal.ref in row['id'])
        accepted=s.act('pilot:A',{'action_id':'choose','replacement':choice});self.assertTrue(accepted.ok,accepted.summary)
        BoundEffectProgramRuntimeTests.resolve(self,s)
        current=e.state.cards[source.object_id];self.assertEqual('battlefield',current.zone);self.assertFalse(current.tapped)
        self.assertEqual('A',current.controller);self.assertEqual(set('ABCD'),set(e.state.cards[reveal.object_id].known_to))
        self.assertIn('enchantment',e._effective_card_data(current)['type_line'].casefold());self.replay(s,load=True)

    def test_reveal_does_not_override_independent_tapped_entry_and_reuses_same_hand_card(self):
        from quorune.semantic_runtime import prepare_zone_change_replacement_batch
        from quorune.replacement_effects import ReplacementChoiceRequired
        from quorune.entry_reveal import ENTRY_REVEAL_FIELD
        s=self.session(360006);e=s.engine;one=self.add(e,'Game Trail',zone='hand',ref='trail-one')
        two=self.add(e,'Game Trail',zone='hand',ref='trail-two');reveal=self.add(e,'Forest',zone='hand')
        changes=((one.object_id,'battlefield'),(two.object_id,'battlefield'));selections=[]
        for _ in range(6):
            try:
                prepared=prepare_zone_change_replacement_batch(e,changes,destination_controllers={one.object_id:'A',two.object_id:'A'},
                    requested_tapped={one.object_id:True,two.object_id:False},selections=selections)
                break
            except ReplacementChoiceRequired as choice:
                selections.append(next(value for value in choice.pending.choice.legal_selections if reveal.ref in value))
        else:self.fail('Simultaneous reveal choices did not complete')
        self.assertTrue(prepared[one.object_id].entry_tapped);self.assertFalse(prepared[two.object_id].entry_tapped)
        for result in prepared.values():self.assertEqual(reveal.ref,result.event.payload[ENTRY_REVEAL_FIELD]['ref'])
        self.assertEqual(['A'],reveal.known_to)
        e._move_cards_simultaneously(changes,
            replacement_selections=tuple(selections),reason='simultaneous reveal entry witness')
        self.assertEqual('battlefield',e.state.cards[one.object_id].zone)
        self.assertEqual('battlefield',e.state.cards[two.object_id].zone)
        self.assertEqual('hand',e.state.cards[reveal.object_id].zone)
        self.assertEqual(set('ABCD'),set(e.state.cards[reveal.object_id].known_to))

    def test_entering_land_cannot_reveal_itself_and_stale_private_identity_fails_atomically(self):
        from quorune.effect_runtime.hand_inspection import validate_entry_hand_reveal
        from quorune.errors import GameRuleError
        s=self.session(360007);e=s.engine;source=self.add(e,'Murmuring Bosk',zone='hand')
        action=self.ready(s,source);self.checkpoint(s)
        accepted=s.act('pilot:A',{'action_id':action['id']});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('battlefield',e.state.cards[source.object_id].zone);self.assertTrue(e.state.cards[source.object_id].tapped)
        self.replay(s,load=True)
        card=self.add(e,'Forest',zone='hand');selection={'object_id':card.object_id,'logical_object_id':card.logical_object_id,
            'ref':card.ref,'player':'A','oracle_id':card.oracle_id,'name':card.printed_name}
        self.assertIs(card,validate_entry_hand_reveal(e,selection));before=authoritative_state_hash(e.state)
        for wrong in ({**selection,'logical_object_id':'stale'},{**selection,'player':'B'},{**selection,'unknown':True}):
            with self.assertRaises(GameRuleError):validate_entry_hand_reveal(e,wrong)
            self.assertEqual(before,authoritative_state_hash(e.state))

    def test_reveal_entry_producer_omission_mutant_is_killed(self):
        with patch('quorune.semantic_runtime.zone_replacements.entry_reveal_replacement_effects',return_value=()):
            with self.assertRaises(AssertionError):
                self.test_original_game_trail_private_choice_selected_reveal_untapped_entry_and_pending_replay()


class ChosenBasicLandEntryTests(unittest.TestCase):
    setUpClass = classmethod(TypedLandEntryRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(TypedLandEntryRuntimeTests.tearDownClass.__func__)
    session = TypedLandEntryRuntimeTests.session
    add_card = TypedLandEntryRuntimeTests.add_card
    stage_main = staticmethod(TypedLandEntryRuntimeTests.stage_main)
    issue_priority = staticmethod(TypedLandEntryRuntimeTests.issue_priority)
    legal_actions = TypedLandEntryRuntimeTests.legal_actions

    def play(self, session, name, source, *, life=40, seat="A"):
        engine = session.engine
        land = self.add_card(engine, seat=seat, name=name, ref=source, register_all=True)
        engine.state.players[seat].life = life
        self.stage_main(engine, seat)
        self.issue_priority(engine, seat)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        played = scenario.accepted_action(self, session.act, f"pilot:{seat}", {"action_id": f"play-land:{land.ref}"})
        return land.object_id

    def options(self, session, seat="A"):
        decision = StateProjector(self.db, session.state)._decision(f"pilot:{seat}")
        return decision["ctx"]["options"]

    def choose(self, session, selected, seat="A"):
        result = session.act(f"pilot:{seat}", {"action_id": "choose", "replacement": selected})
        self.assertTrue(result.ok, result.summary)

    def pick_type(self, session, subtype, seat="A"):
        option = next(row for row in self.options(session, seat) if f":pay" not in row["id"]
                      and f"basic land type {subtype}" in row["label"])
        self.choose(session, option["id"], seat)

    def replay_entry(self, session):
        result = assert_saved_fixture_replay(self, session, "chosen-basic-land-entry")
        self.assertEqual(len(session.commands), result["commands"])

    def test_actual_basic_land_type_then_pay_and_native_mana_replay(self):
        session = self.session(61401300)
        engine = session.engine
        object_id = self.play(session, "Multiversal Passage", "TYPE-PAID")
        options = self.options(session)
        self.assertEqual(5, len(options))
        self.assertEqual({"plains", "island", "swamp", "mountain", "forest"},
                         {option["label"].rsplit(" ", 1)[1] for option in options})
        projector = StateProjector(self.db, engine.state)
        self.assertIsNone(projector._decision("pilot:B"))
        self.assertNotIn("replacement_batch", json.dumps(projector._decision("pilot:A")))
        before = authoritative_state_hash(engine.state)
        for prefix, choice in (("pilot:B", options[0]["id"]), ("pilot:A", "unknown basic type")):
            rejected = session.act(prefix, {"action_id": "choose", "replacement": choice})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        self.pick_type(session, "island")
        self.assertEqual(("hand", 40), (engine.state.cards[object_id].zone, engine.state.players["A"].life))
        self.replay_entry(session)
        payment = next(row for row in self.options(session) if row["label"] == "Pay 2 life")
        self.choose(session, payment["id"])
        land = engine.state.cards[object_id]
        self.assertEqual(("battlefield", False, 38), (land.zone, land.tapped, engine.state.players["A"].life))
        types, subtypes, supertypes = engine._effective_type_parts(land)
        self.assertEqual({"land"}, set(types))
        self.assertEqual({"island"}, set(subtypes))
        self.assertNotIn("basic", supertypes)
        mana = [row for row in self.legal_actions(session) if row.get("source") == land.ref]
        self.assertEqual(1, len(mana), mana)
        spent = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": mana[0]["id"]})
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        self.assertTrue(engine.state.cards[object_id].tapped)
        self.replay_entry(session)

    def test_decline_low_life_and_new_incarnation_keep_the_exact_type(self):
        for life in (40, 1):
            with self.subTest(life=life):
                session = self.session(61401320 + life)
                engine = session.engine
                object_id = self.play(session, "Multiversal Passage", f"TYPE-TAPPED-{life}", life=life, seat="B")
                self.pick_type(session, "mountain", seat="B")
                if life == 40:
                    self.assertEqual("hand", engine.state.cards[object_id].zone)
                    decline = next(row for row in self.options(session, "B") if row["id"].startswith("decline:"))
                    self.choose(session, decline["id"], seat="B")
                land = engine.state.cards[object_id]
                self.assertEqual(("battlefield", True, life),
                                 (land.zone, land.tapped, engine.state.players["B"].life))
                self.assertEqual({"mountain"}, set(engine._effective_type_parts(land)[1]))
                self.replay_entry(session)
                prior_identity = land.logical_object_id
                engine.move_card(object_id, "hand", log=False)
                land = engine.state.cards[object_id]
                self.assertNotEqual(prior_identity, land.logical_object_id)
                self.assertNotIn("chosen_basic_land_type", land.annotations)
                self.stage_main(engine, "B")
                self.issue_priority(engine, "B")
                reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
                self.assertTrue(session.act("pilot:B", {"action_id": f"play-land:{land.ref}"}).ok)
                self.pick_type(session, "swamp", seat="B")
                if life == 40:
                    decline = next(row for row in self.options(session, "B") if row["id"].startswith("decline:"))
                    self.choose(session, decline["id"], seat="B")
                self.assertEqual({"swamp"}, set(engine._effective_type_parts(engine.state.cards[object_id])[1]))
                self.replay_entry(session)

    def test_ambient_entry_order_and_blood_moon_use_prospective_land(self):
        session = self.session(61401301)
        engine = session.engine
        self.add_card(engine, seat="C", name="Root Maze", ref="TYPE-MAZE", zone="battlefield", register_all=True)
        object_id = self.play(session, "Multiversal Passage", "TYPE-MAZED")
        self.assertGreater(len(self.options(session)), 5)
        self.pick_type(session, "forest")
        options = self.options(session)
        self.assertEqual(2, len(options), options)
        self.choose(session, next(row["id"] for row in options if row["label"] == "Pay 2 life"))
        land = engine.state.cards[object_id]
        self.assertEqual((True, 38), (land.tapped, engine.state.players["A"].life))
        self.assertEqual({"forest"}, set(engine._effective_type_parts(land)[1]))
        self.replay_entry(session)
        session = self.session(61401302)
        engine = session.engine
        self.add_card(engine, seat="C", name="Blood Moon", ref="TYPE-MOON", zone="battlefield", register_all=True)
        object_id = self.play(session, "Multiversal Passage", "TYPE-SUPPRESSED")
        land = engine.state.cards[object_id]
        self.assertEqual(("battlefield", False, 40), (land.zone, land.tapped, engine.state.players["A"].life))
        self.assertNotIn("chosen_basic_land_type", land.annotations)
        self.assertEqual({"mountain"}, set(engine._effective_type_parts(land)[1]))
        self.replay_entry(session)

    def test_copied_land_gets_fresh_type_and_pays_its_own_controller(self):
        session = self.session(61401303)
        engine = session.engine
        original_id = self.play(session, "Multiversal Passage", "TYPE-ORIGINAL")
        self.pick_type(session, "island")
        self.choose(session, next(row["id"] for row in self.options(session) if row["label"] == "Pay 2 life"))
        original = engine.state.cards[original_id]
        copy_id = self.play(session, "Vesuva", "TYPE-COPY", seat="B")
        copy_choice = next(option for option in self.options(session, "B")
                           if "as a copy" in option["label"] and original.ref in option["label"])
        self.choose(session, copy_choice["id"], "B")
        self.pick_type(session, "forest", "B")
        self.choose(session, next(row["id"] for row in self.options(session, "B")
                                  if row["label"] == "Pay 2 life"), "B")
        copied = engine.state.cards[copy_id]
        self.assertEqual(("battlefield", True, "B"), (copied.zone, copied.tapped, copied.controller))
        self.assertEqual({"island"}, set(engine._effective_type_parts(engine.state.cards[original_id])[1]))
        self.assertEqual({"forest"}, set(engine._effective_type_parts(copied)[1]))
        self.assertEqual((38, 38), tuple(engine.state.players[seat].life for seat in ("A", "B")))
        self.replay_entry(session)

    def test_pair_compilation_requires_both_original_source_spans(self):
        from quorune.compiler.chosen_basic_land_entry import basic_land_entry_choice_handler
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantic_runtime.chosen_basic_land_entry import ChosenBasicLandEntryHandler

        text = ("As this land enters, choose a basic land type. Then you may pay 2 life. "
                "If you don't, it enters tapped.\nThis land is the chosen type.")
        first, second = text.splitlines()
        def compile_card(material):
            return compile_oracle_card(_record(material), capability_registry=self.capabilities,
                                       capability_profile="commander_review")
        native = compile_card(text)
        self.assertEqual("exact", native.status, native.material_residuals)
        from quorune.card_programs import bind_card_program_runtime

        card = compile_card_program(
            self.db, self.db.lookup("Multiversal Passage"), capability_registry=self.capabilities,
            capability_profile="commander_review", trust_level="trusted",
        )
        binding = bind_card_program_runtime(card, capability_registry=self.capabilities, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([1, 2], [node.span.line for node in native.faces[0].nodes])
        for incomplete in (first, second, text.replace("basic land", "creature"),
                           text.replace("the chosen type.", "the chosen type during your turn.")):
            self.assertNotEqual("exact", compile_card(incomplete).status, incomplete)
        descriptor = basic_land_entry_choice_handler(first)[1]
        for malformed in ({"life": True}, {"life": 0}, {"requires_complete_card_program": False}):
            with self.assertRaises(ValueError):
                ChosenBasicLandEntryHandler().validate({**descriptor, **malformed})
        with patch("quorune.compiler.entry_designation_templates.basic_land_entry_choice_handler", return_value=None):
            self.assertNotEqual("exact", compile_card(text).status)


    def test_preflight_admits_exact_source_bound_entry_and_type(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        deck = DeckDefinition("Chosen land entry", [DeckEntry("Multiversal Passage", 1)], [])
        row, = semantic_preflight(self.db, deck, capability_profile="commander_review")["cards"]
        self.assertEqual("fully_playable", row["status"], row["unresolved"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertTrue(row["source_hash_match"])
