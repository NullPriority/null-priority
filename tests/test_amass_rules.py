from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.amass import (
    AmassError,
    FixedAmassSpec,
    plural_amass_subtype,
)
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.amass_templates import fixed_amass_effect_template
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.node_capability_shapes import (
    fixed_amass_node_capabilities,
)
from quorune.semantics import SemanticProgram
from tests.common import DB_PATH, keep_all, load_assets, make_session, register_current_fixture_programs


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


@contextmanager
def observe_amass(engine):
    """Trace the real discovery boundary while leaving trigger processing live."""
    seen = []
    dispatch = type(engine)._dispatch_semantic_event

    def observe(host, event, context, **kwargs):
        if event == "player.amasses":
            seen.append((host.state.events[-1].code, dict(context)))
        return dispatch(host, event, context, **kwargs)

    with patch.object(type(engine), "_dispatch_semantic_event", autospec=True, side_effect=observe):
        yield seen


def amass_record(
    text: str,
    *,
    suffix: int,
    type_line: str = "Sorcery",
) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-9001-{suffix:012d}",
        name=f"Generic Amass Fixture {suffix}",
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class AmassCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry_value = read_capability_registry_document(REGISTRY_PATH)
        cls.capabilities = load_default_capability_registry()
        cls.database = CardDatabase(DB_PATH)

    @classmethod
    def tearDownClass(cls):
        cls.database.close()

    def test_amass_subtype_labels_use_closed_ordinary_plurals(self):
        self.assertEqual("Orcs", plural_amass_subtype("Orc"))
        self.assertEqual("Elves", plural_amass_subtype("Elf"))
        self.assertEqual("Dwarves", plural_amass_subtype("Dwarf"))
        self.assertEqual("Wolves", plural_amass_subtype("Wolf"))
        self.assertEqual("Foxes", plural_amass_subtype("Fox"))

    def test_fixed_amass_compiles_in_spell_trigger_and_activated_contexts(
        self,
    ):
        fixtures = (
            (
                amass_record("Amass Orcs 2.", suffix=1),
                "spell_ability",
                "Orc",
                2,
            ),
            (
                amass_record(
                    "When this creature enters, amass Zombies 1.",
                    suffix=2,
                    type_line="Creature — Bird Soldier",
                ),
                "triggered_ability",
                "Zombie",
                1,
            ),
            (
                amass_record(
                    "{2}: Amass Slivers 3.",
                    suffix=3,
                    type_line="Artifact",
                ),
                "activated_ability",
                "Sliver",
                3,
            ),
        )
        for record, expected_kind, subtype, amount in fixtures:
            with self.subTest(kind=expected_kind):
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                template_id = (
                    f"amass-{subtype.casefold()}-fixed-{amount}-v1"
                )
                node = next(
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id == template_id
                )
                self.assertEqual("exact", ir.status)
                self.assertEqual(expected_kind, node.kind)
                self.assertEqual(
                    ({"op": "amass", "subtype": subtype, "amount": amount},),
                    node.effects,
                )
                self.assertIn(
                    "keyword_action.amass.fixed",
                    node.capability_dependencies,
                )
                if expected_kind == "triggered_ability":
                    self.assertIn(
                        "trigger.placement.apnap",
                        node.capability_dependencies,
                    )
                self.assertEqual(
                    record.oracle_text,
                    record.oracle_text[node.span.start : node.span.end],
                )
                program = next(
                    program
                    for program in generated_programs(
                        self.database,
                        record,
                        trust_level="trusted",
                        capability_registry=self.capabilities,
                        capability_profile="commander_review",
                    )
                    if program.provenance.get("template_id") == template_id
                )
                self.assertTrue(program.capability_closure["trusted"])

    def test_unsupported_amass_variants_remain_material_residuals(self):
        composed = "Amass Orcs 1, then amass Zombies 1."
        self.assertIsNone(fixed_amass_effect_template(composed))
        for suffix, text in enumerate(
            (
                "Amass Orcs X.",
                "Amass Orcs 0.",
                "Amass Orcs -1.",
                "Amass 2.",
                "Amass Modified creatures 2.",
                "Amass Orcs 1 twice.",
                "If you control a creature of the chosen type, amass Orcs 2.",
            ),
            start=10,
        ):
            with self.subTest(text=text):
                self.assertIsNone(fixed_amass_effect_template(text))
                ir = compile_oracle_card(
                    amass_record(text, suffix=suffix),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_fixed_public_condition_amass_is_positive_integration(self):
        text = "If you control an Army, amass Orcs 2."
        self.assertIsNone(fixed_amass_effect_template(text))
        ir = compile_oracle_card(amass_record(text, suffix=31),
            capability_registry=self.capabilities, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect = ir.faces[0].nodes[0].effects[0]
        self.assertEqual("apply_if_public_condition", effect["op"])
        self.assertEqual("amass", effect["effects"][0]["op"])

    def test_amass_dependencies_shapes_and_compiler_mutation_fail_closed(self):
        valid = ({"op": "amass", "subtype": "Orc", "amount": 2},)
        mechanics = ("amass", "cr-111-tokens", "cr-122-counters")
        self.assertEqual(
            ("keyword_action.amass.fixed",),
            fixed_amass_node_capabilities(
                effects=valid,
                target_schema=None,
                mechanic_ids=mechanics,
            ),
        )
        for effects, target_schema, mechanic_ids in (
            (({**valid[0], "future": True},), None, mechanics),
            (({**valid[0], "amount": True},), None, mechanics),
            (({**valid[0], "amount": 0},), None, mechanics),
            (({**valid[0], "subtype": "Modified"},), None, mechanics),
            (valid, {"count": 1}, mechanics),
            (valid, None, ("amass", "cr-122-counters")),
        ):
            with self.subTest(effects=effects):
                self.assertEqual(
                    (),
                    fixed_amass_node_capabilities(
                        effects=effects,
                        target_schema=target_schema,
                        mechanic_ids=mechanic_ids,
                    ),
                )
        for amount in (True, 0, -1):
            with self.subTest(amount=amount):
                with self.assertRaises(AmassError):
                    FixedAmassSpec(subtype="Orc", amount=amount)

        record = amass_record("Amass Orcs 2.", suffix=30)

        def assert_exact(registry):
            ir = compile_oracle_card(
                record,
                capability_registry=registry,
                capability_profile="commander_review",
            )
            self.assertEqual("exact", ir.status)

        assert_exact(self.capabilities)
        with patch(
            "quorune.compiler.resolution_effect_templates."
            "fixed_amass_effect_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact(self.capabilities)

        for dependency_id in (
            "token.creation.additional_replacement",
            "counter.placement.quantity_replacement",
        ):
            value = json.loads(json.dumps(self.registry_value))
            dependency = next(
                row
                for row in value["capabilities"]
                if row["id"] == dependency_id
            )
            dependency["status"] = "blocked"
            dependency["blockers"] = ["test mutation"]
            ir = compile_oracle_card(
                record,
                capability_registry=CapabilityRegistry(value),
                capability_profile="commander_review",
            )
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(
                any(
                    dependency_id in blocker
                    for residual in ir.material_residuals
                    for blocker in residual.blockers
                )
            )


class AmassRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.database.close()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.database,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        engine.semantics.put(
            SemanticProgram(
                key="fixture:amass",
                label="Amass fixture",
                effects=[
                    {"op": "amass", "subtype": "Orc", "amount": 2}
                ],
            )
        )
        return session

    def add_permanent(
        self,
        engine,
        *,
        owner: str,
        name: str,
        ref: str,
    ) -> CardInstance:
        record = self.database.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[owner].zones["battlefield"].append(card.object_id)
        return card

    def stack_amass(self, engine, *, actor: str = "A") -> None:
        source = next(
            card
            for card in engine.state.cards.values()
            if card.controller == actor
            and card.zone == "battlefield"
            and "army"
            not in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[1]
        )
        ref = engine._next_ref("S")
        engine.state.stack.append(
            StackItem(
                stack_id=engine._stable_runtime_id("stack", ref),
                ref=ref,
                kind="activated_ability",
                controller=actor,
                label="Amass fixture",
                source_object_id=source.object_id,
                semantic_key="fixture:amass",
                visibility=list(engine.seats),
                context={
                    "source_logical_object_id": source.logical_object_id
                },
            )
        )
        engine._prepare_stack_resolution()

    @staticmethod
    def choose_army(session, seat: str, ref: str):
        return session.act(
            f"pilot:{seat}",
            {
                "action_id": "choose",
                "objects": [ref],
                "plan": "AMASS",
                "reason": "Choose the Army for the fixed Amass instruction.",
            },
        )

    def choose_replacement(self, session, seat: str) -> None:
        packet = StateProjector(
            self.database, session.engine.state
        )._decision(f"pilot:{seat}")
        selected = packet["ctx"]["options"][0]["id"]
        result = session.act(
            f"pilot:{seat}",
            {
                "action_id": "choose",
                "replacement": selected,
                "plan": "ORDER_REPLACEMENTS",
                "reason": "Choose the next applicable replacement effect.",
            },
        )
        self.assertTrue(result.ok, result.summary)

    def effective_subtypes(self, engine, card: CardInstance) -> set[str]:
        return engine._type_parts(
            str(engine._effective_card_data(card).get("type_line") or "")
        )[1]

    def install_generated_tippy_toe(self, engine) -> None:
        record = self.database.lookup("Tippy-Toe, Terrific Partner")
        for program in engine.semantics.programs_for_oracle(record.oracle_id):
            if program.event == "token.create":
                engine.semantics.remove(program.key)
        result = register_generated_programs(
            self.database,
            engine.semantics,
            (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        self.assertEqual(1, result["runtime_handlers_promoted"])

    def test_amass_corrupt_completion_cannot_publish_or_mutate_the_journal(self):
        from dataclasses import replace
        from quorune.errors import GameRuleError
        from quorune.semantic_choices.amass import AmassCompletion

        engine = self.session(7014722).engine
        chosen = self.add_permanent(engine, owner="A", name="Zombie Army", ref="chosen-army")
        record = AmassCompletion(
            "A", "S1", FixedAmassSpec("Orc", 2), chosen.ref, chosen.object_id, chosen.logical_object_id,
        ).record()
        for broken in (
            replace(record, details={**record.details, "army_logical_object_id": None}),
            replace(record, details={**record.details, "amount": True}),
            replace(record, changed_object_refs=("unselected",)),
            replace(record, visibility=("A",)),
        ):
            before = authoritative_state_hash(engine.state)
            with observe_amass(engine) as seen, self.assertRaises(GameRuleError):
                engine.record_choice_intent(broken)
            self.assertEqual([], seen)
            self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_no_created_army_still_commits_one_public_completion(self):
        session = self.session(7014711, players=4)
        engine = session.engine
        self.add_permanent(engine, owner="A", name="Sensei's Divining Top", ref="amass-source")
        start = engine.state.event_sequence
        # Supply an impossible creation outcome at the token boundary.
        # Keep the actual staged resolution, journal and projection intact.
        with patch.object(type(engine), "create_token", autospec=True, return_value=[]) as create:
            with observe_amass(engine) as seen:
                self.stack_amass(engine)
        (journal, facts), = seen
        self.assertEqual("keyword_action.amass.completed", journal)
        self.assertEqual(("A", None, None, None), (
            facts["player"], facts["army"], facts["army_object_id"], facts["army_logical_object_id"],
        ))
        create.assert_called_once()
        self.assertEqual("Orc Army", create.call_args.kwargs["name"])
        self.assertEqual(1, create.call_args.kwargs["quantity"])
        events = [event for event in engine.state.events if event.event_id > start]
        self.assertFalse({"token.create", "counter.add", "permanent.subtype"} & {e.code for e in events})
        completion, = [e for e in events if e.code == "keyword_action.amass.completed"]
        self.assertEqual("A", completion.actor)
        self.assertIsNone(completion.details["army"])
        self.assertEqual(("Orc", 2), (completion.details["subtype"], completion.details["amount"]))
        self.assertFalse(completion.changed_objects)
        projector = StateProjector(self.database, engine.state)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            rows = projector.event_page(viewer, after=start)["events"]
            shown, = [row for row in rows if row["code"] == completion.code]
            self.assertEqual(completion.event_id, shown["id"])
            self.assertEqual("A amassed Orcs 2.", shown["summary"])
            self.assertNotIn("details", shown)

    def test_amass_without_army_creates_then_counters_one_black_army(self):
        session = self.session(7014701)
        engine = session.engine
        self.add_permanent(
            engine,
            owner="A",
            name="Sensei's Divining Top",
            ref="amass-source",
        )

        self.stack_amass(engine)

        armies = [
            card
            for card in engine.state.cards.values()
            if card.controller == "A"
            and card.zone == "battlefield"
            and card.is_token
            and "army" in self.effective_subtypes(engine, card)
        ]
        self.assertEqual(1, len(armies))
        army = armies[0]
        self.assertEqual("Orc Army", army.printed_name)
        self.assertEqual(["B"], engine._effective_card_data(army)["colors"])
        self.assertEqual(2, army.counters["+1/+1"])
        self.assertFalse(engine.state.stack)
        codes = [event.code for event in engine.state.events]
        self.assertLess(codes.index("token.create"), codes.index("counter.add"))
        self.assertEqual(
            "keyword_action.amass.completed",
            next(
                event.code
                for event in reversed(engine.state.events)
                if event.code == "keyword_action.amass.completed"
            ),
        )

    def test_amass_existing_army_uses_counters_before_zone_object_subtype(self):
        session = self.session(7014702)
        engine = session.engine
        self.add_permanent(
            engine,
            owner="A",
            name="Sensei's Divining Top",
            ref="amass-source",
        )
        army = self.add_permanent(
            engine,
            owner="A",
            name="Zombie Army",
            ref="existing-army",
        )

        self.stack_amass(engine)

        self.assertEqual(2, army.counters["+1/+1"])
        self.assertTrue(
            {"army", "zombie", "orc"}.issubset(
                self.effective_subtypes(engine, army)
            )
        )
        codes = [event.code for event in engine.state.events]
        self.assertLess(
            codes.index("counter.add"), codes.index("permanent.subtype")
        )
        subtype_event = next(
            event
            for event in engine.state.events
            if event.code == "permanent.subtype"
        )
        self.assertTrue(subtype_event.details["continuous_effect"])

        previous_identity = army.logical_object_id
        engine.move_card(army.object_id, "graveyard")
        engine.move_card(army.object_id, "battlefield", controller="A")
        self.assertNotEqual(previous_identity, army.logical_object_id)
        self.assertNotIn("orc", self.effective_subtypes(engine, army))
        self.assertTrue(
            {"army", "zombie"}.issubset(self.effective_subtypes(engine, army))
        )
        self.assertNotIn("+1/+1", army.counters)

    def test_multiple_army_choice_is_seat_scoped_and_replays_exactly(self):
        session = self.session(7014703, players=4)
        engine = session.engine
        self.add_permanent(
            engine,
            owner="A",
            name="Sensei's Divining Top",
            ref="amass-source",
        )
        first = self.add_permanent(
            engine, owner="A", name="Zombie Army", ref="first-army"
        )
        second = self.add_permanent(
            engine, owner="A", name="Goblin Army", ref="second-army"
        )
        hidden_ref = engine.state.cards[engine.state.players["A"].zones["hand"][0]].ref
        # An opaque capability may coincidentally contain a card reference.
        # Force that collision while inspecting only the projected choice data.
        with patch("quorune.permissions.secrets.token_urlsafe", return_value="privacy-collision-" + hidden_ref):
            self.stack_amass(engine)

        projector = StateProjector(self.database, engine.state)
        packet = projector._decision("pilot:A")
        self.assertEqual(
            [first.ref, second.ref],
            packet["legal_actions"][0]["choice_schema"]["legal_refs"],
        )
        for seat in "BCD":
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        serialized = json.dumps({key: value for key, value in packet.items() if key != "cap"}, sort_keys=True)
        for seat in engine.seats:
            for object_id in engine.state.players[seat].zones["hand"]:
                self.assertNotIn(engine.state.cards[object_id].ref, serialized)

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = self.choose_army(session, "A", second.ref)
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn("+1/+1", first.counters)
        self.assertEqual(2, second.counters["+1/+1"])
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "amass-choice-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.database, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(1, replay["commands"])
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_amass_stale_army_choice_rolls_back(self):
        session = self.session(7014704)
        engine = session.engine
        self.add_permanent(
            engine,
            owner="A",
            name="Sensei's Divining Top",
            ref="amass-source",
        )
        first = self.add_permanent(
            engine, owner="A", name="Zombie Army", ref="first-army"
        )
        self.add_permanent(
            engine, owner="A", name="Goblin Army", ref="second-army"
        )
        self.stack_amass(engine)
        engine.move_card(first.object_id, "graveyard")
        engine.move_card(first.object_id, "battlefield", controller="A")
        before = authoritative_state_hash(engine.state)

        result = self.choose_army(session, "A", first.ref)

        self.assertFalse(result.ok)
        self.assertIn("identity set changed", result.summary)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertNotIn("+1/+1", first.counters)
        self.assertIsNotNone(engine.state.pending_decision)

    def test_selected_army_survives_interactive_counter_replacement(self):
        session = self.session(7014713, players=4)
        engine = session.engine
        providers = ("Vorinclex, Monstrous Raider", "Doc Samson, Super Psychiatrist")
        register_current_fixture_programs(
            self.database, engine.semantics, tuple(self.database.lookup(name) for name in providers)
        )
        for name, ref in zip(providers, ("double-counters", "add-counters")):
            self.add_permanent(engine, owner="A", name=name, ref=ref)
        first = self.add_permanent(engine, owner="A", name="Zombie Army", ref="first-army")
        chosen = self.add_permanent(engine, owner="A", name="Goblin Army", ref="chosen-army")
        # Keep both 0/0 creatures alive through stabilization.
        for card in (first, chosen):
            card.counters["+1/+1"] = 1
        self.stack_amass(engine)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        with observe_amass(engine) as before_replacement:
            accepted = self.choose_army(session, "A", chosen.ref)
        self.assertEqual([], before_replacement)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        completed = "keyword_action.amass.completed"
        self.assertNotIn(completed, [event.code for event in engine.state.events])
        self.assertEqual(1, engine.state.cards[chosen.object_id].counters["+1/+1"])
        self.assertNotIn("orc", self.effective_subtypes(engine, engine.state.cards[chosen.object_id]))
        projector = StateProjector(self.database, engine.state)
        for seat in "BCD":
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        with observe_amass(engine) as committed:
            self.choose_replacement(session, "A")
        (journal, facts), = committed
        self.assertEqual(completed, journal)
        self.assertEqual(("A", chosen.ref, chosen.object_id, chosen.logical_object_id), (
            facts["player"], facts["army"], facts["army_object_id"], facts["army_logical_object_id"],
        ))
        events = list(engine.state.events)
        completion, = [event for event in events if event.code == completed]
        self.assertEqual(chosen.ref, completion.details["army"])
        self.assertEqual([chosen.object_id], list(completion.changed_objects))
        codes = [event.code for event in events]
        self.assertLess(codes.index("counter.add"), codes.index("permanent.subtype"))
        self.assertLess(codes.index("permanent.subtype"), codes.index(completed))
        first, chosen = (engine.state.cards[card.object_id] for card in (first, chosen))
        self.assertEqual(1, first.counters["+1/+1"])
        self.assertNotIn("orc", self.effective_subtypes(engine, first))
        self.assertEqual(7, chosen.counters["+1/+1"])
        self.assertIn("orc", self.effective_subtypes(engine, chosen))
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "amass-selected-replacement"
            session.save(record_dir)
            replay = replay_record(record_dir, self.database, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(2, replay["commands"])
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_amass_token_and_counter_replacements_suspend_in_rule_order_and_replay(
        self,
    ):
        session = self.session(7014705, players=4)
        engine = session.engine
        self.add_permanent(
            engine,
            owner="A",
            name="Sensei's Divining Top",
            ref="amass-source",
        )
        self.install_generated_tippy_toe(engine)
        # Distinct legendary Food sources coexist. Use a counter-only doubler
        # so the token stage still has exactly the two Food replacements.
        register_current_fixture_programs(self.database, engine.semantics, (
            self.database.lookup("Peregrin Took"), self.database.lookup("Vorinclex, Monstrous Raider"),
            self.database.lookup("Doc Samson, Super Psychiatrist"),
        ))
        for name, ref in (
            ("Tippy-Toe, Terrific Partner", "additional-food-one"),
            ("Peregrin Took", "additional-food-two"),
            ("Vorinclex, Monstrous Raider", "double-counters"),
            ("Doc Samson, Super Psychiatrist", "add-counters"),
        ):
            self.add_permanent(engine, owner="A", name=name, ref=ref)

        tokens_before = {
            card.object_id
            for card in engine.state.cards.values()
            if card.is_token and card.zone == "battlefield"
        }
        self.stack_amass(engine)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        completed = "keyword_action.amass.completed"
        self.assertNotIn(completed, [event.code for event in engine.state.events])
        self.assertEqual(
            tokens_before,
            {
                card.object_id
                for card in engine.state.cards.values()
                if card.is_token and card.zone == "battlefield"
            },
        )
        self.assertIsNone(
            StateProjector(self.database, engine.state)._decision("pilot:B")
        )

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.choose_replacement(session, "A")
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertNotIn(completed, [event.code for event in engine.state.events])
        armies = [
            card
            for card in engine.state.cards.values()
            if card.is_token
            and card.zone == "battlefield"
            and "army" in self.effective_subtypes(engine, card)
        ]
        self.assertEqual(1, len(armies))
        army = armies[0]
        self.assertNotIn("+1/+1", army.counters)
        self.choose_replacement(session, "A")
        self.assertEqual(6, army.counters["+1/+1"])
        self.assertEqual(
            ["Food Token", "Food Token", "Orc Army"],
            sorted(
                card.printed_name
                for card in engine.state.cards.values()
                if card.object_id not in tokens_before
                and card.is_token
                and card.zone == "battlefield"
            ),
        )
        codes = [event.code for event in engine.state.events]
        self.assertLess(codes.index("token.create"), codes.index("counter.add"))
        self.assertEqual(1, codes.count(completed))
        self.assertLess(codes.index("counter.add"), codes.index(completed))
        completion = next(e for e in engine.state.events if e.code == completed)
        self.assertEqual(army.ref, completion.details["army"])
        self.assertEqual(2, completion.details["amount"])
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "amass-replacement-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.database, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(2, replay["commands"])
        self.assertEqual(expected_hash, replay["final_state_hash"])



from inherited_composition_fixture import InheritedNativeFixture


class CommittedCastAmassNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        base = read_card_fixture(original)
        body = next(row for row in base["cards"] if row["name"] == "Generic Bound Body")
        cards = [
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012277", "name": "Fenbridge Plotter",
             "oracle_text": "Whenever you cast a noncreature spell, amass Goblins X, where X is that spell’s mana value."},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012278", "name": "Rations for Tomorrow",
             "type_line": "Instant", "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None,
             "oracle_text": "Draw a card.", "keywords": []},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012279", "name": "Harbor Host",
             "type_line": "Creature — Soldier Army", "power": "2", "toughness": "2", "oracle_text": "", "keywords": []},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012280", "name": "Stocked Cart",
             "type_line": "Artifact", "mana_cost": "{2}", "cmc": 2, "power": None, "toughness": None,
             "oracle_text": "", "keywords": []},
        ]
        fixture = folder / "committed-cast-amass-original.json"
        permissions = read_card_fixture(ROOT / "tests/fixtures/announced-reinforce-cards.json")
        solemnity, = (card for card in permissions["cards"] if card["name"] == "Solemnity")
        cards.append(solemnity)
        definitions = read_card_fixture(ROOT / "tests/fixtures/per-opponent-attacking-token-cards.json")
        visitation, = (card for card in definitions["cards"] if card["name"] == "Divine Visitation")
        cards.append(visitation)
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        db = folder / "committed-cast-amass.sqlite3"
        build_fixture_database([original, fixture, ROOT / "tests/fixtures/lazotep-plating-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original cast amount to Amass", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_replaced_army_creation_amasses_once_without_choosing_the_angel(self):
        game = self.session(7014721)
        game.state.config.semantic_policy = "trusted_only"
        replacement = self.add(game.engine, "Divine Visitation")
        spell = self.add(game.engine, "Lazotep Plating", zone="hand")
        for card in (spell, replacement):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        with observe_amass(game.engine) as seen:
            self.assertIsNone(self.resolve(game))
        (_, facts), = seen
        self.assertIsNone(facts["army"])
        self.assertEqual("A", facts["player"])
        for resolved in (game, self.replay(game, load=True)):
            angel, = [card for card in resolved.state.cards.values()
                      if card.is_token and card.zone == "battlefield"]
            self.assertEqual("Angel Token", angel.printed_name)
            self.assertNotIn("+1/+1", angel.counters)
            types = resolved.engine._effective_card_data(angel)["type_line"].casefold()
            self.assertNotIn("army", types)
            self.assertNotIn("zombie", types)
            events = resolved.state.events
            creation, = [e for e in events if e.code == "token.create"]
            completion, = [e for e in events if e.code == "keyword_action.amass.completed"]
            self.assertLess(creation.event_id, completion.event_id)
            self.assertFalse(completion.changed_objects)
            self.assertIsNone(completion.details["army"])
            self.assertEqual(("A", "Zombie", 1), (
                completion.actor, completion.details["subtype"], completion.details["amount"],
            ))
            self.assertNotIn("counter.add", [e.code for e in events])

    def test_lazotep_amassed_army_is_the_choice_even_when_counters_are_prohibited(self):
        game = self.session(7014712)
        spell = self.add(game.engine, "Lazotep Plating", zone="hand")
        first = self.add(game.engine, "Harbor Host", ref="first-host")
        chosen = self.add(game.engine, "Harbor Host", ref="chosen-host")
        prohibition = self.add(game.engine, "Solemnity", seat="C")
        private = self.add(game.engine, "Harbor Host", zone="hand", ref="concealed-host")
        for card in (spell, prohibition):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertIsNotNone(self.resolve(game))
        completed = "keyword_action.amass.completed"
        self.assertNotIn(completed, [e.code for e in game.state.events])
        projector = StateProjector(self.db, game.state)
        packet = projector._decision("pilot:A")
        self.assertCountEqual([first.ref, chosen.ref], packet["legal_actions"][0]["choice_schema"]["legal_refs"])
        self.assertNotIn(private.ref, json.dumps({k: v for k, v in packet.items() if k != "cap"}))
        for observer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(projector._decision(observer))
        game = self.replay(game, load=True)
        for seat, ref in (("B", first.ref), ("A", private.ref)):
            before = authoritative_state_hash(game.state)
            rejected = AmassRuntimeTests.choose_army(game, seat, ref)
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        with observe_amass(game.engine) as seen:
            result = AmassRuntimeTests.choose_army(game, "A", chosen.ref)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        (_, facts), = seen
        self.assertEqual(chosen.logical_object_id, facts["army_logical_object_id"])
        self.assertNotEqual(first.object_id, facts["army_object_id"])
        for resolved in (game, self.replay(game, load=True)):
            codes = [event.code for event in resolved.state.events]
            self.assertFalse(any(
                event.code == "counter.add" and (
                    event.details.get("placed") != 0
                    or event.details.get("before") != 0
                    or event.details.get("after") != 0
                )
                for event in resolved.state.events
            ))
            self.assertLess(codes.index("permanent.subtype"), codes.index(completed))
            event, = [e for e in resolved.state.events if e.code == completed]
            self.assertEqual(chosen.ref, event.details["army"])
            self.assertEqual([chosen.object_id], list(event.changed_objects))
            self.assertEqual(1, event.details["amount"])
            for original in (first, chosen):
                current = resolved.state.cards[original.object_id]
                self.assertNotIn("+1/+1", current.counters)
                types = resolved.engine._effective_card_data(current)["type_line"].casefold()
                self.assertEqual(original is chosen, "zombie" in types)
                # Plating grants hexproof to all our permanents. Only the
                # selected creature becomes a Zombie and is the amassed Army.
                self.assertIn("hexproof", resolved.engine._combat_keywords(current))
            self.assertNotIn("hexproof", resolved.engine._combat_keywords(resolved.state.cards[prohibition.object_id]))

    def test_original_lazotep_protects_its_caster_and_the_army_amassed_during_resolution(self):
        from quorune.semantic_runtime.player_target_protection import current_player_target_keywords

        game = self.session(70214931)
        spell = self.add(game.engine, "Lazotep Plating", zone="hand")
        permanent = self.add(game.engine, "Generic Bound Plains")
        opponent = self.add(game.engine, "Generic Bound Body", seat="B")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        self.add(game.engine, "Mountain", seat="B")
        self.assert_closed(game, spell)
        self.assert_closed(game, shock)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 1, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        army, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual("A", army.controller)
        self.assertEqual(1, army.counters.get("+1/+1"))
        type_line = game.engine._effective_card_data(army.object_id)["type_line"]
        _, subtypes, _ = game.engine._type_parts(type_line)
        self.assertTrue({"army", "zombie"} <= subtypes)
        self.assertIn("hexproof", current_player_target_keywords(game.engine, "A"))
        self.assertNotIn("hexproof", current_player_target_keywords(game.engine, "B"))
        for protected in (permanent, army):
            self.assertIn("hexproof", game.engine._combat_keywords(game.state.cards[protected.object_id]))
        self.assertNotIn("hexproof", game.engine._combat_keywords(game.state.cards[opponent.object_id]))

        self.priority(game, "B")
        spell_id = "cast:" + shock.ref
        for protected in ("A", army.ref):
            before = authoritative_state_hash(game.state)
            rejected = game.act("pilot:B", {"action_id": spell_id, "targets": [protected], "pay": "auto"})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "B", shock, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["B"].life)
        self.replay(game, load=True)
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn)
        self.assertNotIn("hexproof", current_player_target_keywords(game.engine, "A"))
        self.assertNotIn("hexproof", game.engine._combat_keywords(game.state.cards[army.object_id]))
        self.replay(game, load=True)

    def test_lazotep_whole_spell_binding_requires_amass_before_its_hexproof_grants(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        card = self.db.lookup("Lazotep Plating", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = generated_programs(self.db, card, capability_registry=self.registry,
                                      capability_profile="commander_review")
        self.assertEqual(("amass", "all_player_turn_rule", "modify_all_matching_permanents_until_end_of_turn"),
                         tuple(effect["op"] for effect in program.effects))
        reordered = replace(program, effects=(*program.effects[1:], program.effects[0]))
        result = bind_semantic_program_runtime(reordered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"], result)

    def _cast_amount_game(self, seed, *, army=False, zero=True):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Fenbridge Plotter")
        card = self.add(game.engine, "Rations for Tomorrow" if zero else "Stocked Cart", zone="hand")
        existing = self.add(game.engine, "Harbor Host") if army else None
        self.assert_closed(game, source)
        self.prepare(game, mana={} if zero else {"C": 2})
        self.checkpoint(game)
        self.cast(game, "A", card)
        self.assertEqual(1, self.trigger_count(game, source))
        return game, source, existing

    def test_committed_zero_creates_a_zero_army_and_adds_existing_army_subtype(self):
        for existing in (False, True):
            game, source, army = self._cast_amount_game(122771 + existing, army=existing)
            with observe_amass(game.engine) as seen:
                self.resolve_top(game)
            completion, = [e for e in game.state.events if e.code == "keyword_action.amass.completed"]
            (journal, facts), = seen
            self.assertEqual(completion.code, journal)
            self.assertEqual({"player": "A", **completion.details}, facts)
            self.assertIsNotNone(facts["army_logical_object_id"])
            self.assertEqual(("Goblin", 0), (completion.details["subtype"], completion.details["amount"]))
            self.assertNotIn("counter.add", [e.code for e in game.state.events])
            if existing:
                self.assertEqual(army.ref, completion.details["army"])
                current = game.state.cards[army.object_id]
                self.assertNotIn("+1/+1", current.counters)
                types = game.engine._effective_card_data(current)["type_line"].casefold()
                self.assertTrue(all(name in types for name in ("soldier", "army", "goblin")))
            else:
                codes = [event.code for event in game.state.events]
                self.assertIn("token.create", codes, "Amass zero must still create the absent Army")
                self.assertIn("keyword_action.amass.completed", codes)
                self.assertFalse(any(card.is_token and card.zone == "battlefield" and "Army" in card.printed_name
                                     for card in game.state.cards.values()), "The created zero Army must die at stabilization")
            self.resolve(game)
            self.replay(game, load=True)

    def test_committed_positive_amass_and_forged_cast_receipt_denial(self):
        from copy import deepcopy
        from quorune.errors import GameRuleError
        from quorune.rules.amass_capability_shapes import CAST_AMASS_RECEIPT, bind_cast_amass_amount
        from quorune.stack_resolution import arbiter_resolution_effects

        game, source, _ = self._cast_amount_game(122773, zero=False)
        trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        program = game.engine.semantics.get(trigger.semantic_key)
        forged = deepcopy(trigger)
        forged.context["currently_resolving"] = True
        forged.context["event_context"]["mana_value"] = 7
        with self.assertRaisesRegex(ValueError, "original committed noncreature cast"):
            bind_cast_amass_amount(game.engine, forged, program.effects[0])
        with self.assertRaises(ValueError):
            FixedAmassSpec("Goblin", 0)
        for material in (program.effects[0], {"op": "amass", "subtype": "Goblin", "amount": 0,
                CAST_AMASS_RECEIPT: {"schema_version": 1, "trigger": trigger.ref, "actor": "A",
                    "cast_stack": trigger.context["stack"], "cast_identity": trigger.context["logical_object_id"], "amount": 1}}):
            with self.assertRaises(GameRuleError):
                arbiter_resolution_effects([material])
        self.resolve_top(game)
        army, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(("A", 2), (army.controller, army.counters["+1/+1"]))
        self.resolve(game)
        self.replay(game, load=True)

    def test_ignoring_the_zero_cast_amount_mutation_is_killed(self):
        from quorune.native_rules import native

        self.test_committed_zero_creates_a_zero_army_and_adds_existing_army_subtype()
        original = native.cast_amass_receipt

        def replace_zero_with_one(cast, item):
            actual = original(cast, item)
            return {**actual, "amount": 1} if actual["amount"] == 0 else actual

        with patch.object(native, "cast_amass_receipt", side_effect=replace_zero_with_one):
            with self.assertRaisesRegex(AssertionError, r"\('Goblin', 0\) != \('Goblin', 1\)|zero Army must die"):
                self.test_committed_zero_creates_a_zero_army_and_adds_existing_army_subtype()


if __name__ == "__main__":
    unittest.main()
