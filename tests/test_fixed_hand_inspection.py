from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import reset_rules_fixture_session
from common import ROOT, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.hand_inspection_templates import (
    FIXED_HAND_INSPECTION_CAPABILITY,
    FIXED_HAND_INSPECTION_MECHANIC,
    fixed_hand_inspection_effect_template,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    load_record_state,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
)
from quorune.rules.hand_inspection_capability_shapes import (
    fixed_hand_inspection_node_capabilities,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from capability_registry_support import load_trusted_registry
from fixture_db_support import attach_fixture_db_deck
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "fixed-hand-inspection-cards.json"


def trusted_registry(value: dict | None = None) -> CapabilityRegistry:
    return load_trusted_registry(value, registry_path=REGISTRY_PATH)


def base_record() -> CardRecord:
    return minimal_card_record(
        oracle_id="fixture:fixed-hand-inspection",
        name="Generic Hand Inspection Fixture",
        mana_cost="{B}",
        mana_value=1.0,
        type_line="Sorcery",
        oracle_text=(
            "Target opponent reveals their hand. You choose a nonland card "
            "from it. That player discards that card."
        ),
        colors=("B",),
        color_identity=("B",),
    )


class FixedHandInspectionCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = trusted_registry()
        cls.base = base_record()

    def compile(self, text: str, *, type_line: str = "Sorcery", registry=None):
        return compile_oracle_card(
            replace(
                self.base,
                oracle_id=(
                    "fixture:hand-inspection:"
                    + hashlib.sha256(
                        f"{type_line}\0{text}".encode("utf-8")
                    ).hexdigest()[:24]
                ),
                oracle_text=text,
                type_line=type_line,
            ),
            capability_registry=registry or self.registry,
            capability_profile="commander_review",
        )

    def test_hand_inspection_compiles_across_contexts_predicates_and_fixed_tails(
        self,
    ):
        bodies = (
            "Look at target player's hand.",
            "Target opponent reveals their hand. You choose a nonland card "
            "from it. That player discards that card.",
            "Target player reveals their hand. You choose a nonland card from "
            "it with mana value 3 or less. That player discards that card.",
            "Target opponent reveals their hand. You choose a green or white "
            "creature card from it and exile that card.",
            "Look at target player's hand and choose a card from it. That "
            "player discards that card.",
            "Target player reveals their hand and discards all Trap cards.",
            "Target opponent reveals their hand. You choose a creature card "
            "from it. That player discards that card. Scry 1.",
            "Target player reveals their hand. You choose a nonland card from "
            "it. That player discards that card. You lose 2 life.",
        )
        fixtures = [
            (body, "Sorcery") for body in bodies
        ] + [
            (
                "When this creature enters, " + bodies[1],
                "Creature — Test",
            ),
            ("{2}, {T}: " + bodies[3], "Artifact Creature — Test"),
            (
                "Choose one —\n• " + bodies[1] + "\n• Draw a card.",
                "Sorcery",
            ),
        ]
        for text, type_line in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                nodes = [node for face in ir.faces for node in face.nodes]
                self.assertTrue(
                    any(
                        FIXED_HAND_INSPECTION_MECHANIC in node.mechanics
                        and FIXED_HAND_INSPECTION_CAPABILITY
                        in node.capability_dependencies
                        for node in nodes
                    )
                )
                for node in nodes:
                    self.assertEqual(
                        node.text,
                        text[node.span.start : node.span.end],
                    )

    def test_unsupported_hand_inspection_grammar_and_shape_mutations_fail_closed(
        self,
    ):
        unsupported = (
            "Target opponent reveals their hand. You may choose a nonland card "
            "from it. If you do, that player discards that card.",
            "Target opponent reveals their hand. You choose a card from their "
            "hand or graveyard and exile it.",
            "Target opponent reveals their hand. You choose two cards from it. "
            "That player discards those cards.",
            "Target opponent discards a card at random.",
            "Choose a nonland card name. Target player reveals their hand and "
            "discards all cards with that name.",
            "Target player reveals their hand. You choose a nonland card from "
            "it [with mana value 2 or less]. That player discards that card.",
            "Target opponent reveals their hand. You choose a nonland card "
            "from it. Exile that card until this creature leaves the battlefield.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(fixed_hand_inspection_effect_template(text))
                ir = self.compile(text)
                if text == "Target opponent discards a card at random.":
                    self.assertEqual("exact",ir.status,ir.material_residuals)
                    self.assertEqual("discard_random_cards",ir.faces[0].nodes[0].effects[0]["op"])
                else:
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)

        template = fixed_hand_inspection_effect_template(self.base.oracle_text)
        self.assertIsNotNone(template)
        assert template is not None
        _template_id, effects, schema, mechanics = template.compiled()
        self.assertIn(
            FIXED_HAND_INSPECTION_CAPABILITY,
            fixed_hand_inspection_node_capabilities(
                effects=effects,
                target_schema=schema,
                mechanic_ids=mechanics,
            ),
        )
        mutations = []
        for field, value in (
            ("inspection", "private_reveal"),
            ("action", "destroy"),
            ("player", "$target.0"),
            ("target", "$controller"),
        ):
            effect = copy.deepcopy(effects[0])
            effect[field] = value
            mutations.append(((effect,), schema, mechanics))
        effect = copy.deepcopy(effects[0])
        effect["predicate"]["query"]["zones"] = ["graveyard"]
        mutations.append(((effect,), schema, mechanics))
        mutations.append((effects, {**schema, "count": 2}, mechanics))
        for mutated_effects, mutated_schema, mutated_mechanics in mutations:
            with self.subTest(effects=mutated_effects):
                self.assertEqual(
                    (),
                    fixed_hand_inspection_node_capabilities(
                        effects=mutated_effects,
                        target_schema=mutated_schema,
                        mechanic_ids=mutated_mechanics,
                    ),
                )

        with patch(
            "quorune.oracle_ir.fixed_hand_inspection_effect_template",
            return_value=None,
        ):
            self.assertNotEqual("exact", self.compile(self.base.oracle_text).status)

    def test_hand_inspection_dependencies_fail_closed(self):
        for dependency_id in (
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        ):
            value = read_capability_registry_document(REGISTRY_PATH)
            dependency = next(
                row
                for row in value["capabilities"]
                if row["id"] == dependency_id
            )
            dependency["status"] = "blocked"
            dependency["blockers"] = ["focused hand-inspection dependency"]
            registry = trusted_registry(value)
            ir = self.compile(self.base.oracle_text, registry=registry)
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(ir.material_residuals)


class FixedHandInspectionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-hand-inspection.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "damage-replacement-cards.json",
                FIXTURE_PATH,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown()

    def session(self, seed: int, card_name: str):
        mishra = copy.deepcopy(self.mishra)
        next(
            entry for entry in mishra.entries if entry.board == "mainboard"
        ).name = card_name
        session = make_session(
            self.db,
            mishra,
            copy.deepcopy(self.zimone),
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return reset_rules_fixture_session(session)

    @staticmethod
    def named_card(engine, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.printed_name == name
            and card.zone != "command"
        )

    def promote(self, engine, *names: str) -> None:
        records = tuple(self.db.lookup(name) for name in names)
        for record in records:
            for program in engine.semantics.programs_for_oracle(record.oracle_id):
                engine.semantics.remove(program.key)
        register_generated_programs(
            self.db,
            engine.semantics,
            records,
            trust_level="trusted",
            capability_registry=trusted_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def ready_spell(self, session, name: str, mana: dict[str, int]):
        engine = session.engine
        source = self.named_card(engine, name)
        engine.move_card(source.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool.update(mana)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(
            row for row in hints["actions"] if row.get("card") == source.ref
        )
        engine._issue_priority("A", hints)
        return source, action

    def hand_pair(self, engine, seat: str):
        owned = [
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.zone not in {"command", "stack"}
        ]
        land = next(
            card
            for card in owned
            if "land"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        nonland = next(
            card
            for card in owned
            if card is not land
            and "land"
            not in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        for card in (land, nonland):
            if card.zone != "hand":
                engine.move_card(card.object_id, "hand", log=False)
        return land, nonland

    def resolve_until_nonpriority(self, session):
        for _ in range(64):
            decision = session.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return decision
            if not session.state.stack:
                return None
            principal = session.pending_principals()[0]
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.fail("Hand-inspection resolution did not stabilize")

    def resolve_all(self, session, *, apply_replacement: bool = True):
        for _ in range(96):
            decision = session.state.pending_decision
            if decision is not None and decision.kind == "replacement.order":
                principal = session.pending_principals()[0]
                projected = StateProjector(self.db, session.state)._decision(
                    principal
                )
                self.assertIsNotNone(projected)
                assert projected is not None
                selected = next(
                    option
                    for option in projected["ctx"]["options"]
                    if bool(option.get("decline")) is (not apply_replacement)
                )
                accepted = scenario.accepted_action(self, session.act,
                    principal,
                    {
                        "action_id": "choose",
                        "replacement": selected["id"],
                    },
                )
                continue
            if decision is not None and decision.kind != "priority":
                return decision
            if not session.state.stack:
                return None
            principal = session.pending_principals()[0]
            accepted = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.fail("Hand-inspection resolution did not complete")

    def assert_replays(self, session, label: str, *, log_codes=(), principal="spectator") -> None:
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            if log_codes:
                def narrative(state):
                    page = StateProjector(self.db, state).event_page(principal, limit=200)
                    return [row for row in page["events"] if row["code"] in log_codes]
                self.assertTrue(narrative(session.state))
                self.assertEqual(narrative(session.state), narrative(load_record_state(record_dir)))
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])

    def test_trusted_cast_reveals_selects_and_discards_through_public_action(self):
        session = self.session(402301, "Generic Hand Discard Fixture")
        engine = session.engine
        self.promote(engine, "Generic Hand Discard Fixture")
        land, selected = self.hand_pair(engine, "B")
        revealed_names = {engine.state.cards[object_id].printed_name for object_id in engine.state.players["B"].zones["hand"]}
        source, action = self.ready_spell(
            session, "Generic Hand Discard Fixture", {"B": 1}
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        decision = self.resolve_until_nonpriority(session)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual("semantic.choice", decision.kind)
        payload = decision.payload_by_actor["A"]
        schema = payload["legal_actions"][0]["choice_schema"]
        self.assertIn(selected.ref, schema["legal_refs"])
        self.assertNotIn(land.ref, schema["legal_refs"])
        for seat in "ABCD":
            rendered = json.dumps(
                StateProjector(self.db, engine.state)._snapshot(f"pilot:{seat}"),
                sort_keys=True,
            )
            self.assertIn(selected.ref, rendered)
            self.assertIn(land.ref, rendered)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "card": selected.ref},
        )
        self.resolve_all(session)
        self.assertEqual("graveyard", selected.zone)
        self.assertEqual("hand", land.zone)
        self.assertEqual("graveyard", source.zone)
        projector = StateProjector(self.db, engine.state)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            page = projector.event_page(principal, limit=200)["events"]
            (reveal,) = [row for row in page if row["code"] == "hand.reveal"]
            (discard,) = [row for row in page if row["code"] == "card.discard"]
            self.assertIn("Seat B revealed their hand", reveal["summary"])
            self.assertIn("because of Generic Hand Discard Fixture controlled by Seat A", reveal["summary"])
            self.assertEqual(revealed_names | {source.printed_name},
                             {card["n"] for card in reveal["cards"]})
            self.assertEqual("B", discard["actor"])
            self.assertIn(f"discarded {selected.printed_name}", discard["summary"])
            self.assertIn("because of Generic Hand Discard Fixture controlled by Seat A", discard["summary"])
        self.assert_replays(session, "trusted-hand-discard", log_codes=("hand.reveal", "card.discard"))

    def test_public_reveal_private_look_projection_and_exact_replay(self):
        session = self.session(402302, "Generic Hand Look Fixture")
        engine = session.engine
        self.promote(engine, "Generic Hand Look Fixture")
        land, nonland = self.hand_pair(engine, "B")
        source, action = self.ready_spell(
            session, "Generic Hand Look Fixture", {"U": 1}
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"U": 1},
            },
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual("graveyard", source.zone)
        authorized = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:A"),
            sort_keys=True,
        )
        unauthorized = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:C"),
            sort_keys=True,
        )
        for card in (land, nonland):
            self.assertIn(card.ref, authorized)
            self.assertNotIn(card.ref, unauthorized)
        projector = StateProjector(self.db, engine.state)
        (look,) = [row for row in projector._events("pilot:A", 0) if row["c"] == "hand.look"]
        self.assertEqual(
            "Seat A looked privately at Seat B’s hand because of Generic Hand Look Fixture controlled by Seat A.",
            look["s"],
        )
        self.assertNotIn("pub", look)
        self.assertNotIn("cards", look)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            page = projector.event_page(principal, limit=200)["events"]
            self.assertFalse(any(row["code"] in {"hand.reveal", "hand.look"} for row in page))
        self.assert_replays(session, "private-target-hand-look", principal="pilot:A", log_codes=("hand.look",))

    def test_illegal_target_and_stale_selection_reject_without_hidden_leak_or_mutation(
        self,
    ):
        illegal = self.session(402303, "Generic Hand Discard Fixture")
        illegal_engine = illegal.engine
        self.promote(illegal_engine, "Generic Hand Discard Fixture")
        _land, hidden = self.hand_pair(illegal_engine, "B")
        source, action = self.ready_spell(
            illegal, "Generic Hand Discard Fixture", {"B": 1}
        )
        cast = scenario.accepted_action(self, illegal.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        illegal_engine.state.players["B"].stats[
            "hexproof_from_colors_until_end"
        ] = ["B"]
        self.assertIsNone(self.resolve_all(illegal))
        self.assertEqual("graveyard", source.zone)
        for seat in "ACD":
            rendered = json.dumps(
                StateProjector(self.db, illegal_engine.state)._snapshot(
                    f"pilot:{seat}"
                ),
                sort_keys=True,
            )
            self.assertNotIn(hidden.ref, rendered)

        stale = self.session(402304, "Generic Hand Discard Fixture")
        stale_engine = stale.engine
        self.promote(stale_engine, "Generic Hand Discard Fixture")
        _land, candidate = self.hand_pair(stale_engine, "B")
        _source, action = self.ready_spell(
            stale, "Generic Hand Discard Fixture", {"B": 1}
        )
        cast = scenario.accepted_action(self, stale.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        self.resolve_until_nonpriority(stale)
        stale_engine.move_card(candidate.object_id, "graveyard", log=False)
        before = authoritative_state_hash(stale_engine.state)
        rejected = scenario.rejected_action_without_message(self, stale.act,
            "pilot:A",
            {"action_id": "choose", "card": candidate.ref},
        )
        self.assertEqual(before, authoritative_state_hash(stale_engine.state))

        malformed = self.session(4023041, "Generic Hand Discard Fixture")
        malformed_engine = malformed.engine
        self.promote(malformed_engine, "Generic Hand Discard Fixture")
        _land, candidate = self.hand_pair(malformed_engine, "B")
        _source, action = self.ready_spell(
            malformed, "Generic Hand Discard Fixture", {"B": 1}
        )
        cast = scenario.accepted_action(self, malformed.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        decision = self.resolve_until_nonpriority(malformed)
        self.assertIsNotNone(decision)
        assert decision is not None
        decision.continuation["effect"]["inspection"] = "private_reveal"
        before = authoritative_state_hash(malformed_engine.state)
        rejected = scenario.rejected_action_without_message(self, malformed.act,
            "pilot:A",
            {"action_id": "choose", "card": candidate.ref},
        )
        self.assertEqual(before, authoritative_state_hash(malformed_engine.state))

    def test_discard_and_exile_use_current_characteristics_replacement_and_resume_once(
        self,
    ):
        session = self.session(402305, "Generic Hand Discard Fixture")
        engine = session.engine
        self.promote(
            engine,
            "Generic Hand Discard Fixture",
            "Dauthi Voidwalker",
        )
        _land, selected = self.hand_pair(engine, "B")
        dauthi_record = self.db.lookup("Dauthi Voidwalker")
        dauthi = CardInstance(
            object_id="fixture:hand-inspection-dauthi",
            ref="hand-inspection-dauthi",
            oracle_id=dauthi_record.oracle_id,
            printed_name=dauthi_record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[dauthi.object_id] = dauthi
        engine.state.players["A"].zones["battlefield"].append(dauthi.object_id)
        _source, action = self.ready_spell(
            session, "Generic Hand Discard Fixture", {"B": 1}
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        self.resolve_until_nonpriority(session)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "card": selected.ref},
        )
        self.assertIsNone(self.resolve_all(session, apply_replacement=True))
        self.assertEqual("exile", selected.zone)
        self.assertEqual(1, selected.counters.get("void"))
        self.assert_replays(session, "hand-discard-replacement")

        current = self.session(402306, "Generic Hand Exile Fixture")
        current_engine = current.engine
        self.promote(current_engine, "Generic Hand Exile Fixture")
        _land, candidate = self.hand_pair(current_engine, "B")
        candidate.annotations["copy_overrides"] = {
            "type_line": "Land",
            "colors": [],
        }
        _source, action = self.ready_spell(
            current, "Generic Hand Exile Fixture", {"B": 1, "C": 1}
        )
        cast = scenario.accepted_action(self, current.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1, "C": 1},
            },
        )
        decision = self.resolve_until_nonpriority(current)
        self.assertIsNotNone(decision)
        assert decision is not None
        legal = decision.payload_by_actor["A"]["legal_actions"][0][
            "choice_schema"
        ]["legal_refs"]
        self.assertNotIn(candidate.ref, legal)

    def test_bulk_discard_preserves_one_committed_batch(self):
        session = self.session(402307, "Generic Hand Bulk Fixture")
        engine = session.engine
        self.promote(engine, "Generic Hand Bulk Fixture")
        land, nonland = self.hand_pair(engine, "B")
        _source, action = self.ready_spell(
            session, "Generic Hand Bulk Fixture", {"B": 1, "C": 2}
        )
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"B": 1, "C": 2},
            },
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual("hand", land.zone)
        self.assertEqual("graveyard", nonland.zone)
        self.assertFalse(
            any(
                card.zone == "hand"
                and "land"
                not in engine._type_parts(
                    str(engine._effective_card_data(card).get("type_line") or "")
                )[0]
                for card in engine.state.cards.values()
                if card.owner == "B"
            )
        )


class NonlandPermanentHandActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'nonland-hand.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/nonland-permanent-hand-cards.json'],path)
        cls.db=CardDatabase(path)
        cls.deck=DeckDefinition('Generic hand review deck',[DeckEntry('Generic Hand Review Commander',1,'commander'),DeckEntry('Generic Hand Review Swamp',15)],['Generic Hand Review Commander'])

    tearDownClass = native_database_teardown()

    def session(self,seed):
        from quorune.model import GameConfig
        from quorune.session import CommanderSession
        from quorune.rules.capabilities import load_default_capability_registry
        session=CommanderSession.create(self.db,{seat:copy.deepcopy(self.deck)for seat in 'ABCD'},first_player='A',seed=seed,config=GameConfig(seed=seed,auto_pass_empty_priority=False))
        keep_all(session);engine=session.engine
        engine.permissions.invalidate_current();engine.state.pending_decision=None;engine.state.priority_player=None;engine.state.priority_passes=[]
        register_generated_programs(self.db,engine.semantics,tuple(self.db.iter_cards()),trust_level='trusted',capability_registry=load_default_capability_registry(),capability_profile='commander_review',promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session

    def add(self,engine,name,seat,ref):
        row=self.db.lookup(name)
        card=CardInstance(object_id='nonland-hand:'+ref,ref=ref,oracle_id=row.oracle_id,printed_name=row.name,owner=seat,controller=seat,zone='hand',zone_timestamp=engine._next_zone_timestamp(),known_to=[seat])
        engine.state.cards[card.object_id]=card;engine.state.players[seat].zones['hand'].append(card.object_id)
        return card

    def cast(self,session,spell):
        engine=session.engine
        programs=engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(programs);self.assertTrue(all(engine.semantic_program_is_current_trusted(p)for p in programs))
        engine.state.active_player='A';engine.state.started=True;engine.state.phase='precombat_main';engine.state.step='main';engine.state.players['A'].mana_pool['B']=1
        engine._grant_priority('A');engine.pump()
        action=next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']if row['id']==f'cast:{spell.ref}')
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        result=session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(result.ok,result.summary)
        for _ in range(8):
            if engine.state.pending_decision and engine.state.pending_decision.kind=='semantic.choice':return
            if not engine.state.stack:return
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.fail('Hand inspection did not resolve')

    def replay(self,session):
        from quorune.session import CommanderSession
        expected=authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory()as directory:
            path=Path(directory)/'nonland-hand-record';session.save(path)
            self.assertEqual(expected,authoritative_state_hash(CommanderSession.load(self.db,path).state))
            result=replay_record(path,self.db,verify=True)
        self.assertTrue(result['ok'],result);self.assertEqual(expected,result['final_state_hash'])

    def test_trusted_nonland_permanent_selection_excludes_all_land_combinations(self):
        session=self.session(240442001);engine=session.engine
        spell=self.add(engine,'Generic Nonland Hand Review Spell','A','HAND-REVIEW-SPELL')
        artifact=self.add(engine,'Generic Hand Review Artifact','B','NONLAND-ARTIFACT')
        artifact_land=self.add(engine,'Generic Hand Review Artifact Land','B','ARTIFACT-LAND')
        enchantment_land=self.add(engine,'Generic Hand Review Enchantment Land','B','ENCHANTMENT-LAND')
        land_creature=self.add(engine,'Generic Hand Review Land Creature','B','LAND-CREATURE')
        instant=self.add(engine,'Generic Hand Review Instant','B','INSTANT')
        self.cast(session,spell)
        refs=session.packet('pilot:A',full=True)['decision']['legal_actions'][0]['choice_schema']['legal_refs']
        self.assertIn(artifact.ref,refs);self.assertNotIn(instant.ref,refs)
        self.assertNotIn(artifact_land.ref,refs)
        self.assertNotIn(enchantment_land.ref,refs)
        self.assertNotIn(land_creature.ref,refs)
        before=authoritative_state_hash(engine.state)
        invalid=session.act('pilot:A',{'action_id':'choose','card':artifact_land.ref})
        self.assertFalse(invalid.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','card':artifact.ref})
        self.assertEqual('graveyard',engine.state.cards[artifact.object_id].zone)
        self.assertEqual('hand',engine.state.cards[artifact_land.object_id].zone)
        self.replay(session)

    def test_hand_predicate_compiler_preserves_positive_and_excluded_types(self):
        from quorune.rules.capabilities import load_default_capability_registry
        registry=load_default_capability_registry()
        for name in ('Generic Nonland Hand Review Spell','Generic Nonland Hand Look Spell','Generic Nonland Hand Exile Spell'):
            with self.subTest(name=name):
                ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.to_dict())
                query=ir.faces[0].nodes[0].effects[0]['predicate']['query']
                self.assertEqual(['artifact','battle','creature','enchantment','planeswalker'],query['types_any'])
                self.assertEqual(['land'],query['excluded_types'])
        control=compile_oracle_card(self.db.lookup('Generic Artifact Hand Selection Spell'),capability_registry=registry,capability_profile='commander_review')
        query=control.faces[0].nodes[0].effects[0]['predicate']['query']
        self.assertEqual(['artifact'],query['types_all']);self.assertEqual([],query['excluded_types'])

    def test_nonland_hand_exclusion_mutant_is_killed(self):
        from quorune.compiler import hand_inspection_templates as owner
        original=owner._quality_predicate
        def omit_exclusion(text):
            spec=original(text)
            if text.casefold()=='a nonland permanent card':
                return replace(spec,query=replace(spec.query,excluded_types=()))
            return spec
        with patch.object(owner,'_quality_predicate',omit_exclusion):
            with self.assertRaises(AssertionError):
                template=owner.fixed_hand_inspection_effect_template(self.db.lookup('Generic Nonland Hand Review Spell').oracle_text)
                self.assertEqual(('land',),template.predicate.query.excluded_types)

    def test_actual_v237_hand_record_rejects_silent_current_reinterpretation(self):
        path=ROOT/'tests/fixtures/records/nonland-hand-v237-2756dd2b'
        provenance=json.loads((path/'provenance.json').read_text(encoding='utf-8'))
        self.assertEqual('oracle-ir-v237',provenance['compiler_version'])
        self.assertEqual('explicit_runtime_trust_incompatibility',provenance['current_runtime_disposition'])
        programs=json.loads((path/'semantics.json').read_text(encoding='utf-8'))['programs'].values()
        program=next(row for row in programs if row['oracle_id']=='00000000-0000-4000-8000-000000000903')
        self.assertEqual([],program['effects'][0]['predicate']['query']['excluded_types'])
        self.assertEqual(6,len((path/'commands.jsonl').read_text(encoding='utf-8').splitlines()))
        with self.assertRaisesRegex(ValueError,'Runtime trust provenance mismatch in record manifest'):
            replay_record(path,self.db,verify=True)

    def test_private_look_public_exile_and_artifact_control_retain_real_action_semantics(self):
        cases=(('Generic Nonland Hand Look Spell','graveyard',False,False),('Generic Nonland Hand Exile Spell','exile',True,False),('Generic Artifact Hand Selection Spell','graveyard',True,True))
        for index,(name,destination,public,artifact_control)in enumerate(cases):
            with self.subTest(name=name):
                session=self.session(240442010+index);engine=session.engine
                spell=self.add(engine,name,'A','INSPECT-SPELL')
                artifact=self.add(engine,'Generic Hand Review Artifact','B','SELECTED-ARTIFACT')
                artifact_land=self.add(engine,'Generic Hand Review Artifact Land','B','CONTROL-ARTIFACT-LAND')
                self.cast(session,spell)
                projected=session.packet('pilot:A',full=True)['decision']
                refs=projected['legal_actions'][0]['choice_schema']['legal_refs']
                self.assertIn(artifact.ref,refs)
                self.assertEqual(artifact_control,artifact_land.ref in refs)
                outsider=json.dumps(StateProjector(self.db,engine.state)._snapshot('pilot:C'),sort_keys=True)
                self.assertEqual(public,artifact.ref in outsider)
                selected=artifact_land if artifact_control else artifact
                result=session.act('pilot:A',{'action_id':'choose','card':selected.ref})
                self.assertTrue(result.ok,result.summary)
                self.assertEqual(destination,engine.state.cards[selected.object_id].zone)
                self.replay(session)

    def test_nonland_permanent_empty_domain_reveals_without_discarding_land(self):
        session=self.session(240442020);engine=session.engine
        spell=self.add(engine,'Generic Nonland Hand Review Spell','A','EMPTY-DOMAIN-SPELL')
        artifact_land=self.add(engine,'Generic Hand Review Artifact Land','B','EMPTY-ARTIFACT-LAND')
        self.cast(session,spell)
        self.assertNotEqual('semantic.choice',engine.state.pending_decision.kind if engine.state.pending_decision else None)
        self.assertEqual('hand',engine.state.cards[artifact_land.object_id].zone)
        self.assertEqual('graveyard',engine.state.cards[spell.object_id].zone)
        self.replay(session)


class OpposingHandLinkedExileNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        rows = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = list(rows["cards"][:2])
        examples = (
            ("Canal Interrogator", "Creature — Wizard", "When this creature enters, each opponent reveals their hand. "
             "For each opponent, exile a creature card they revealed this way until this creature leaves the battlefield."),
            ("Salt Canopy Traveler", "Creature — Scout", ""),
            ("Return to Dock", "Instant", "Return target creature to its owner's hand."),
        )
        for index, (name, type_line, oracle_text) in enumerate(examples, start=92340):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name,
                "type_line": type_line, "oracle_text": oracle_text, "mana_cost": "{0}", "cmc": 0,
                **({"power": "2", "toughness": "2"} if type_line.startswith("Creature") else {}),
                "colors": [], "color_identity": [], "keywords": [], "layout": "normal",
                "released_at": "2026-01-01", "legalities": {"commander": "legal"},
            })
        fixture = folder / "original-public-linked-hand-exile.json"
        fixture.write_text(json.dumps({**rows, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "original-public-linked-hand-exile.sqlite3"
        build_fixture_database([fixture], database)
        attach_fixture_db_deck(cls, database, 'Original linked hand reveal')

    def _scenario(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Canal Interrogator", zone="hand", ref="interrogator")
        bounce = self.add(game.engine, "Return to Dock", seat="C", zone="hand", ref="return-to-dock")
        first = self.add(game.engine, "Salt Canopy Traveler", seat="B", zone="hand", ref="b-traveler-1")
        second = self.add(game.engine, "Salt Canopy Traveler", seat="B", zone="hand", ref="b-traveler-2")
        third = self.add(game.engine, "Salt Canopy Traveler", seat="D", zone="hand", ref="d-traveler")
        scenario.prepare_checkpoint(self, game, source, bounce)
        return game, source, bounce, (first, second, third)

    def test_offer_groups_public_choices_by_opponent_for_both_local_pilots(self):
        # CR 608.2c-d and 701.20a. Two eligible cards from B, none from C,
        # and one from D allow B1+D or B2+D. B1+B2 is not a legal pair.
        from quorune.local_ai import LocalPilot, enrich_observation
        from quorune.local_ai_next import NextPilot
        from quorune.pilot import PilotMemory

        game, source, _, (first, second, third) = self._scenario(9234007)
        self.cast(game, "A", source)
        self.assertNotIn(first.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for pilot in (LocalPilot(), NextPilot()):
            packet = game.packet("pilot:A", full=True)
            enrich_observation(packet, game.card_db, game.engine.semantics)
            request = packet.pop("decision")
            request.pop("cap")
            field, = request["legal_actions"][0]["form"]["fields"]
            self.assertEqual((2, 2), (field["minimum"], field["maximum"]))
            self.assertEqual({(frozenset((first.ref, second.ref)), 1), (frozenset((third.ref,)), 1)}, {
                (frozenset(group["refs"]), group["maximum"]) for group in field.get("subset_maxima", ())
            })
            answer = pilot.decide(packet, request, PilotMemory())
            answer.validate()
            self.assertFalse(answer.automatic_fallback)
            self.assertIn(set(answer.choices["cards"]), ({first.ref, third.ref}, {second.ref, third.ref}))
        result = game.act("pilot:A", {"action_id": answer.action_id, **answer.choices})
        self.assertTrue(result.ok, result.summary)
        self.replay(game, load=True)

    def test_public_reveal_precedes_one_per_opponent_choice_and_owner_return(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
        from quorune.linked_ability_exile_state import current_linked_ability_exile

        game, source, bounce, (first, second, third) = self._scenario(9234001)
        hand_before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "BCD"}
        self.cast(game, "A", source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        reveals = {event.details["player"]: event.details["count"] for event in game.state.events
                   if event.code == "hand.reveal"}
        self.assertEqual(hand_before, reveals)
        for viewer in "BCD":
            view = json.dumps(game.packet("pilot:" + viewer, full=True))
            self.assertIn(first.ref, view)
            self.assertIn(second.ref, view)
            self.assertIn(third.ref, view)
        before = authoritative_state_hash(game.state)
        for seat, cards in (("B", [first.ref, third.ref]), ("A", [first.ref, second.ref]), ("A", [first.ref])):
            result = scenario.rejected_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "cards": cards})
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [second.ref, third.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id]
        identity = ContinuousObjectIdentity(original.object_id, original.logical_object_id)
        links = current_linked_ability_exile(game.engine, source=identity, ability_pair=OPPOSING_HAND_CREATURE_EXILE_PAIR)
        self.assertEqual({second.ref, third.ref}, {row.ref for row in links})
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        self.cast(game, "C", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((), current_linked_ability_exile(game.engine, source=identity,
                                                         ability_pair=OPPOSING_HAND_CREATURE_EXILE_PAIR))
        for original in (second, third):
            restored = game.state.cards[original.object_id]
            self.assertIn(restored.object_id, game.state.players[restored.owner].zones["hand"])
        self.replay(game, load=True)

    def test_source_gone_before_resolution_still_reveals_all_opponents_without_moves(self):
        game, source, bounce, opponents = self._scenario(9234002)
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(set("BCD"), {event.details["player"] for event in game.state.events if event.code == "hand.reveal"})
        self.assertTrue(all(game.state.cards[card.object_id].zone == "hand" for card in opponents))
        self.replay(game, load=True)

    def test_original_scope_and_direction_are_required_for_linked_ability_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.opposing_hand_creature_exile import CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup("Canal Interrogator")
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        (program,) = semantics.programs_for_oracle(record.oracle_id, event="permanent.enter.self")
        dependencies = tuple(value for value in program.capability_dependencies if value != CAPABILITY)
        for mutant in (
            replace(program, event="permanent.enter"),
            replace(program, capability_dependencies=dependencies,
                    capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict()),
        ):
            result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)

    def test_redirected_movement_never_creates_a_link_and_later_exile_is_not_recaptured(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
        from quorune.linked_ability_exile_state import current_linked_ability_exile
        from quorune.rules.opposing_hand_creature_exile import retain_opposing_hand_exile
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, _bounce, (first, _second, third) = self._scenario(9234003)
        zones = ZoneTransitionOwner(game.engine)
        zones.move_cards_simultaneously(((source.object_id, "battlefield"),), reason="Isolated original source")
        original = game.state.cards[source.object_id]
        identity = ContinuousObjectIdentity(original.object_id, original.logical_object_id)
        before = {card.object_id: card.logical_object_id for card in (first, third)}
        committed = zones.move_cards_simultaneously(
            ((first.object_id, "graveyard"), (third.object_id, "exile")), reason="Synthetic committed destinations",
        )
        retain_opposing_hand_exile(game.engine, source=identity, stack_ref="synthetic-resolution", moved=committed, before=before)
        links = current_linked_ability_exile(game.engine, source=identity, ability_pair=OPPOSING_HAND_CREATURE_EXILE_PAIR)
        self.assertEqual([third.ref], [row.ref for row in links])
        zones.move_cards_simultaneously(((third.object_id, "hand"),), reason="Early departure from exile")
        zones.move_cards_simultaneously(((third.object_id, "exile"),), reason="Later unrelated exile")
        self.assertEqual((), current_linked_ability_exile(game.engine, source=identity,
                                                         ability_pair=OPPOSING_HAND_CREATURE_EXILE_PAIR))
        zones.move_cards_simultaneously(((source.object_id, "graveyard"),), reason="Original source leaves")
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        self.assertEqual("exile", game.state.cards[third.object_id].zone)


class TaxedHandExileTests(InheritedNativeFixture, unittest.TestCase):
    """The owner's permission follows the exiled card, independently of the inspecting creature."""

    names = ("Elite Spellbinder", "Zero, Incorporeal Sensate")

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        binder = "8c4d7cbc-9cfc-4f0a-8844-e458ab806056"
        shared = {"layout": "normal", "loyalty": None, "defense": None, "faces": [], "produced_mana": [], "cmc": 3.0}
        legalities = {
            "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal", "duel": "legal",
            "gladiator": "legal", "historic": "legal", "legacy": "legal", "modern": "legal",
            "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal", "paupercommander": "not_legal",
            "penny": "legal", "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
            "timeless": "legal", "tlr": "legal", "vintage": "legal",
        }
        body = (
            "look at target opponent's hand. You may exile a nonland card from it. "
            "For as long as that card remains exiled, its owner may play it. A spell cast this way costs {2} more to cast."
        )
        cards = [
            {
                **shared, "oracle_id": binder, "name": cls.names[0], "mana_cost": "{2}{W}",
                "type_line": "Creature — Human Cleric", "oracle_text": "Flying\nWhen this creature enters, " + body,
                "power": "3", "toughness": "1", "colors": ["W"], "color_identity": ["W"], "keywords": ["Flying"],
                "released_at": "2021-04-23",
                "legalities": {**legalities, "future": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal"},
            },
            {
                **shared, "oracle_id": "746e494e-fdc4-415e-8a82-d35e11ebeccb", "name": cls.names[1],
                "mana_cost": "{1}{W/B}{W/B}", "type_line": "Legendary Artifact Creature — Medusan Scientist",
                "oracle_text": "Lifelink\nWhen Zero enters, " + body,
                "power": "2", "toughness": "2", "colors": ["B", "W"], "color_identity": ["B", "W"],
                "keywords": ["Lifelink"], "released_at": "2026-11-13",
                "legalities": {**legalities, "future": "legal", "standard": "legal", "standardbrawl": "legal"},
            },
        ]
        rulings = [
            {
                "oracle_id": binder, "published_at": "2021-04-16", "source": "wotc",
                "comment": (
                    "If the exiled card is a modal double-faced card and its back face is a land, its owner may play "
                    "it as a land. (Note that if the front face is also a land, you couldn’t have exiled it to begin with.)"
                ),
            },
            {
                "oracle_id": binder, "published_at": "2021-04-16", "source": "wotc",
                "comment": "Playing the exiled card follows all normal timing restrictions.",
            },
        ]
        payload = {
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }
        path = root / "taxed-exile.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        witnesses = [
            write_fixture_card_subset(fixtures, root, filename, names)
            for filename, names in (
                ("recipient-control-cards.json", ["Cloudshift", "Fervor"]),
                ("activation-public-state-cards.json", ["Swamp"]),
                ("fixed-source-characteristic-effects.json", ["Ornithopter"]),
                ("spikefield-hazard-cards.json", ["Spikefield Hazard // Spikefield Cave"]),
                ("commander-land-identity-cards.json", ["Riverglide Pathway // Lavaglide Pathway"]),
            )
        ]
        database = root / "taxed-exile.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", path, *witnesses], database)
        finish_bound_native_database(cls, database, deck_name="Private inspection and taxed exile")

    def test_both_entries_require_the_complete_private_inspection_and_tax_contract(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.invasion_of_gobakhan import (
            ETB_CAPABILITY, ETB_DEPENDENCIES, TAX_FIELD, trigger_dependencies,
        )

        for name in self.names:
            with self.subTest(source=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(card.oracle_id, ETB_CAPABILITY)
                self.assertEqual((), ir.material_residuals)
                keyword, trigger = ir.faces[0].nodes
                self.assertEqual("keyword_ability", keyword.kind)
                self.assertEqual("permanent.enter.self", trigger.event)
                self.assertEqual(card.oracle_text.splitlines()[1], card.oracle_text[trigger.span.start:trigger.span.end])
                self.assertEqual({"zones": ["player"], "categories": ["player"], "player_relation": "opponent",
                                  "count": 1}, trigger.target_schema)
                effect, = trigger.effects
                self.assertEqual(("look", "exile", "$controller", "$target.0", 2), (
                    effect["inspection"], effect["action"], effect["player"], effect["target"], effect[TAX_FIELD],
                ))
                self.assertTrue(set(ETB_DEPENDENCIES) <= set(trigger.capability_dependencies))
                game = self.session(406003)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = game.engine.semantics.programs_for_oracle(card.oracle_id, event=trigger.event)
                self.assertEqual(ETB_DEPENDENCIES, trigger_dependencies(program))
                for malformed in (
                    replace(program, effects=({**effect, TAX_FIELD: 1},)),
                    replace(program, target_schema={**trigger.target_schema, "player_relation": "any"}),
                    replace(program, event="permanent.enter"),
                ):
                    bound = bind_semantic_program_runtime(
                        malformed, capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertFalse(bound["strict"], bound)

    def test_adjacent_subject_duration_and_payment_variants_stay_residual(self):
        card = self.db.lookup(self.names[1], fuzzy=False)
        for original, changed in (
            ("When Zero enters", "When another creature enters"),
            ("target opponent", "target player"), ("a nonland card", "a card"),
            ("its owner may play it", "you may play it"), ("{2} more", "{1} more"),
            ("remains exiled", "is in a graveyard"), ("more to cast.", "more to cast. Draw a card."),
        ):
            with self.subTest(variant=changed):
                other = replace(card, oracle_text=card.oracle_text.replace(original, changed))
                ir = compile_oracle_card(other, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def _inspect(self, seed, name, *, candidate="Murder", swamps=0, blink=False, combat=False):
        game = self.session(seed)
        source = self.add(game.engine, name, zone="hand", ref="inspector")
        selected = self.add(game.engine, candidate, seat="B", zone="hand", ref="selected-nonland")
        spare = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="other-nonland")
        land = self.add(game.engine, "Riverglide Pathway // Lavaglide Pathway", seat="B", zone="hand", ref="land-front")
        victim = self.add(game.engine, "Grizzly Bears", seat="C", ref="third-seat-creature")
        for i in range(swamps):
            self.add(game.engine, "Swamp", seat="B", ref=f"tax-land-{i}")
        if combat:
            self.add(game.engine, "Fervor")
            self.add(game.engine, "Grizzly Bears", seat="B", ref="ground-blocker")
            self.add(game.engine, "Ornithopter", seat="B")
        flicker = self.add(game.engine, "Cloudshift", zone="hand") if blink else None
        lands = [self.add(game.engine, "Generic Bound Plains", ref=f"entry-land-{i}") for i in range(3 + blink)]
        scenario.prepare_checkpoint(self, game, source, selected)
        offer = self.action(game, "A", source)
        command = {"action_id": offer["id"], "pay": "auto"}
        if offer.get("cost_options"):
            price = next(option for option in offer["cost_options"] if not option["requirements"].get("B"))
            command["cost_option"] = price["id"]
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(3, sum(game.state.cards[c.object_id].tapped for c in lands))
        self.assertEqual("semantic.target", self.resolve(game).kind)
        reject_unchanged(self, game, "pilot:A", {"action_id": "choose", "targets": ["A"]})
        self.target(game, "A", ["B"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertIn(land.ref, json.dumps(decision))
        self.assertCountEqual([selected.ref, spare.ref], decision["legal_actions"][0]["choice_schema"]["legal_refs"])
        for principal in ("pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            for hidden in (land, selected, spare):
                self.assertNotIn(hidden.ref, json.dumps(packet))
        for actor, cards in (("B", [selected.ref]), ("A", [land.ref]), ("A", [selected.ref, spare.ref])):
            reject_unchanged(self, game, "pilot:" + actor, {"action_id": "choose", "cards": cards})
        return self.replay(game, load=True), source, selected, victim, flicker

    def _exile(self, game, selected):
        from quorune.rules.invasion_of_gobakhan import gobakhan_exile_play_permission

        old = game.state.cards[selected.object_id].logical_object_id
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [selected.ref]})
        self.assertIsNone(self.resolve(game))
        card = game.state.cards[selected.object_id]
        self.assertEqual(("exile", False), (card.zone, card.face_down))
        self.assertNotEqual(old, card.logical_object_id)
        for seat in "ACD":
            self.assertIsNone(gobakhan_exile_play_permission(card, seat))
        permission = gobakhan_exile_play_permission(card, "B")
        self.assertEqual(("B", card.logical_object_id, 2),
                         (permission.owner, permission.logical_object_id, permission.tax_generic))
        for principal in ("pilot:C", "pilot:D", "spectator"):
            view = json.dumps(game.packet(principal, full=True))
            self.assertIn(card.ref, view)
            self.assertNotIn("other-nonland", view)
            self.assertNotIn("land-front", view)

    def test_decline_keeps_hand_and_each_printed_keyword_works_in_combat(self):
        for index, (name, keyword, damage) in enumerate(zip(self.names, ("flying", "lifelink"), (3, 2), strict=True)):
            with self.subTest(source=name):
                game, source, _, _, _ = self._inspect(406010 + index, name, combat=True)
                before = list(game.state.players["B"].zones["hand"])
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": []})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before, game.state.players["B"].zones["hand"])
                self.assertIn(keyword, game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.attack(game, [(source, "B")])
                if keyword == "flying":
                    self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                    reject_unchanged(self, game, "pilot:B", {
                        "action_id": "block", "blocks": {"ground-blocker": source.ref},
                    })
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual(40 - damage, game.state.players["B"].life)
                self.assertEqual(42 if keyword == "lifelink" else 40, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_owner_cast_costs_two_more_even_after_the_source_blinks(self):
        from quorune.rules.invasion_of_gobakhan import gobakhan_exile_play_permission

        for index, name in enumerate(self.names):
            with self.subTest(source=name):
                game, source, selected, victim, blink = self._inspect(406020 + index, name, swamps=5, blink=True)
                self._exile(game, selected)
                original = game.state.cards[source.object_id].logical_object_id
                self.cast(game, "A", blink, [source.ref])
                self.assertEqual("semantic.target", self.resolve(game).kind)
                self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                self.target(game, "A", ["C"])
                self.assertIsNone(self.resolve(game))  # C holds only basic lands.
                game = self.replay(game, load=True)
                card = game.state.cards[selected.object_id]
                self.assertIsNotNone(gobakhan_exile_play_permission(card, "B"))
                self.cast(game, "B", card, [victim.ref])
                battlefield = game.state.players["B"].zones["battlefield"]
                self.assertEqual(5, sum(game.state.cards[oid].tapped for oid in battlefield))
                self.assertIsNone(gobakhan_exile_play_permission(game.state.cards[card.object_id], "B"))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.replay(game, load=True)

    def test_insufficient_mana_cannot_spend_the_normal_price_from_exile(self):
        game, _, selected, victim, _ = self._inspect(406030, self.names[1], swamps=4)
        self._exile(game, selected)
        self.priority(game, "B")
        reject_unchanged(self, game, "pilot:B", {
            "action_id": "cast:" + selected.ref, "targets": [victim.ref], "pay": "auto",
        })
        self.assertEqual("exile", game.state.cards[selected.object_id].zone)
        self.replay(game, load=True)

    def test_nonland_front_allows_untaxed_land_back_only_during_normal_timing(self):
        from quorune.rules.invasion_of_gobakhan import gobakhan_exile_play_permission

        game, _, card, _, _ = self._inspect(406031, self.names[0], candidate="Spikefield Hazard // Spikefield Cave")
        self._exile(game, card)
        play = {"action_id": "play-land:" + card.ref}
        self.priority(game, "A")
        reject_unchanged(self, game, "pilot:A", play)
        self.priority(game, "B")
        reject_unchanged(self, game, "pilot:B", play)
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        game = self.replay(game, load=True)
        self.assertFalse(game.state.players["B"].zones["battlefield"])
        scenario.accepted_action(self, game.act, "pilot:B", play)
        land = game.state.cards[card.object_id]
        self.assertEqual(("battlefield", "Spikefield Cave", True), (land.zone, land.active_face, land.tapped))
        self.assertIsNone(gobakhan_exile_play_permission(land, "B"))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
