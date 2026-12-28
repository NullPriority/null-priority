from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_bound_native_database
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
import scenario_protocol_fixture as scenario
from unittest import mock

from test_linked_abilities import move_choosing_entry_name
from common import reset_rules_fixture_session
from common import keep_all, load_assets, make_session
from common import minimal_card_record
from quorune.card_programs import compile_card_program
from quorune.carddb import CardRecord
from quorune.compiler.activation_restriction_templates import (
    static_activation_restriction_handler,
)
from quorune.errors import GameRuleError
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.activation_restrictions import (
    ACTIVATION_PERMISSION_EVENT,
    CHOSEN_NAME_NONMANA_PROHIBITION_HANDLER_ID,
    FIXED_PUBLIC_ACTIVATION_PROHIBITION_HANDLER_ID,
    current_activation_prohibitions,
    default_activation_restriction_registry,
)
from quorune.semantic_runtime.context import SemanticNodeError
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from card_setup_support import find_owned_printed_card
from engine_advance_support import (
    clear_engine_priority,
    reset_session_checkpoint_and_logs,
    set_phase_step,
)
from stub_state_support import NoRulingsDatabase


_RESTRICTION_TEXT = (
    "Activated abilities of sources with the chosen name can't be activated "
    "unless they're mana abilities."
)


_NoRulingsDatabase = NoRulingsDatabase


def _permanent(
    text: str,
    *,
    suffix: int,
    name: str = "Activation Restriction Fixture",
    faces: tuple[dict[str, object], ...] = (),
) -> CardRecord:
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{1}",
        mana_value=1.0,
        type_line="Artifact",
        oracle_text=text,
        layout="transform" if faces else "normal",
        faces=faces,
    )


class StaticActivationRestrictionQueryTests(unittest.TestCase):
    def test_permission_preflight_keeps_copied_faces_and_attached_fragments(self):
        from dataclasses import replace
        from types import SimpleNamespace

        from quorune.ability_fragments import (
            ActivationProhibitionSpec, CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec,
        )
        from quorune.copiable_program_source import COPIABLE_ORACLE_FIELD
        from quorune.entry_copy import COPIABLE_FACE_FIELD, copiable_oracle_id
        from quorune.model import CardInstance
        from quorune.semantics import SemanticProgram, SemanticRegistry

        def permanent(ref, seat, oracle):
            return CardInstance(ref, ref, oracle, ref, seat, seat, "battlefield")

        source = permanent("activation-source", "A", "subject-oracle")
        unrelated = permanent("unrelated", "C", "unrelated-oracle")
        attachment = permanent("attached", "B", "custom-token:attached")
        attachment.attached_to = source.object_id
        printed = permanent("printed", "D", "printed-oracle")
        printed.annotations.update(
            chosen_name=source.printed_name,
            copy_overrides={COPIABLE_ORACLE_FIELD: "copiable-oracle", COPIABLE_FACE_FIELD: "Front face"},
        )
        board = [source, unrelated, attachment, printed]
        pinned_oracles = {
            source.oracle_id: SimpleNamespace(oracle_id=source.oracle_id, faces=()),
            unrelated.oracle_id: SimpleNamespace(oracle_id=unrelated.oracle_id, faces=()),
            "copiable-oracle": SimpleNamespace(
                oracle_id="copiable-oracle", faces=({"name": "Front face"}, {"name": "Back face"}),
            ),
        }

        def load_oracle(oracle):
            if oracle not in pinned_oracles:
                raise KeyError(f"Unknown oracle_id: {oracle}")
            return pinned_oracles[oracle]

        def load_record(card):
            oracle = copiable_oracle_id(card)
            return None if oracle.startswith("custom-token:") else load_oracle(oracle)

        _, descriptor, _ = static_activation_restriction_handler(_RESTRICTION_TEXT)
        program = SemanticProgram(
            key="printed-activation-restriction", label="Printed restriction", oracle_id=printed.oracle_id,
            active_zone="battlefield", ability_id="static:printed", event=ACTIVATION_PERMISSION_EVENT,
            provenance={"face_id": "back"}, handlers=[descriptor],
            coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE],
        )
        semantics = SemanticRegistry(include_builtin_packs=False)
        semantics.put(replace(program, key="only-copiable", oracle_id="copiable-oracle"))
        semantics.put(replace(program, key="custom-provider", oracle_id=attachment.oracle_id))
        read_record = mock.Mock(side_effect=load_record)
        require_oracle = mock.Mock(side_effect=load_oracle)

        def current_data(card):
            fragments = (StaticComponentSpec(program.key),) if card is printed and not card.face_down else ()
            return {"name": card.printed_name, "ability_fragments": fragments}

        def current_fragments(card, **_options):
            return (ActivationProhibitionSpec("all", schema_version=2, relation="attached"),) if card is attachment else ()

        host = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            state=SimpleNamespace(active_player="A"),
            semantics=semantics,
            card_db=SimpleNamespace(require_oracle_id=require_oracle),
            card_record=read_record,
            _semantic_event_sources=lambda **_options: board,
            _effective_card_data=current_data,
            _effective_ability_fragments=current_fragments,
            semantic_program_is_current_trusted=lambda _program: True,
        )
        ability = SimpleNamespace(mana_ability=False, loyalty_delta=None)

        def prohibiting_sources():
            return [value.restriction_source_ref for value in current_activation_prohibitions(host, source, ability)]

        self.assertEqual(["attached"], prohibiting_sources())
        read_record.assert_not_called()
        self.assertEqual(
            [mock.call("subject-oracle"), mock.call("unrelated-oracle"), mock.call("copiable-oracle")],
            require_oracle.call_args_list,
        )
        board.append(permanent("missing", "A", "missing-oracle"))
        with self.assertRaisesRegex(KeyError, "Unknown oracle_id: missing-oracle"):
            prohibiting_sources()
        board.pop()

        semantics.put(program)
        self.assertEqual(["attached"], prohibiting_sources())
        read_record.assert_called_once_with(printed)
        read_record.reset_mock()
        printed.annotations["copy_overrides"][COPIABLE_FACE_FIELD] = "Back face"
        self.assertEqual(["attached", "printed"], prohibiting_sources())
        read_record.assert_called_once_with(printed)
        printed.face_down = True
        self.assertEqual(["attached"], prohibiting_sources())


class StaticActivationRestrictionCompilerTests(unittest.TestCase):
    def setUp(self):
        self.capabilities = load_default_capability_registry()

    def compile(self, record: CardRecord, *, trust_level: str = "trusted"):
        return compile_card_program(
            _NoRulingsDatabase(),
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level=trust_level,
        )

    def test_closed_restriction_compiles_face_pinned_typed_program(self):
        program = self.compile(
            _permanent(_RESTRICTION_TEXT, suffix=116_400_001)
        )
        self.assertEqual((), program.residuals)
        ability = next(
            ability
            for ability in program.abilities
            if any(
                descriptor.get("handler_id")
                == CHOSEN_NAME_NONMANA_PROHIBITION_HANDLER_ID
                for descriptor in ability.handlers
            )
        )
        self.assertEqual("battlefield", ability.active_zone)
        self.assertEqual(ACTIVATION_PERMISSION_EVENT, ability.event)
        self.assertEqual("front", ability.provenance["face_id"])
        self.assertEqual(1, ability.provenance["source_span"]["line"])
        self.assertIn(
            "activation.restriction.chosen_name_nonmana",
            ability.capability_dependencies,
        )

        two_face = _permanent(
            f"Front text\n//\n{_RESTRICTION_TEXT}",
            suffix=116_400_002,
            name="Restriction Front // Restriction Back",
            faces=(
                {
                    "name": "Restriction Front",
                    "mana_cost": "{1}",
                    "type_line": "Artifact",
                    "oracle_text": "Front text",
                    "keywords": [],
                },
                {
                    "name": "Restriction Back",
                    "mana_cost": "",
                    "type_line": "Artifact",
                    "oracle_text": _RESTRICTION_TEXT,
                    "keywords": [],
                },
            ),
        )
        restriction = next(
            ability
            for ability in self.compile(two_face).abilities
            if any(
                descriptor.get("handler_id")
                == CHOSEN_NAME_NONMANA_PROHIBITION_HANDLER_ID
                for descriptor in ability.handlers
            )
        )
        self.assertEqual(
            "Restriction Back",
            restriction.provenance["face_id"],
        )

        all_abilities = self.compile(
            _permanent(
                "Activated abilities of sources with the chosen name can't "
                "be activated.",
                suffix=116_400_003,
            )
        )
        self.assertEqual((), all_abilities.residuals)
        self.assertTrue(
            any(
                descriptor.get("handler_id")
                == FIXED_PUBLIC_ACTIVATION_PROHIBITION_HANDLER_ID
                for ability in all_abilities.abilities
                for descriptor in ability.handlers
            )
        )

    def test_unsupported_restriction_wording_and_malformed_descriptors_fail_closed(
        self,
    ):
        unsupported = (
            "Triggered abilities of sources with the chosen name can't "
            "trigger.",
            "Activated abilities of artifacts with the chosen name can't be "
            "activated unless they're mana abilities.",
            "Activated abilities of sources with a named card can't be "
            "activated unless they're mana abilities.",
        )
        for index, text in enumerate(unsupported, 1):
            with self.subTest(text=text):
                program = self.compile(
                    _permanent(text, suffix=116_401_000 + index),
                    trust_level="provisional",
                )
                self.assertTrue(program.residuals)
                self.assertFalse(
                    any(
                        ability.event == ACTIVATION_PERMISSION_EVENT
                        for ability in program.abilities
                    )
                )

        compiled = static_activation_restriction_handler(_RESTRICTION_TEXT)
        self.assertIsNotNone(compiled)
        descriptor = compiled[1]
        registry = default_activation_restriction_registry()
        registry.validate(descriptor)
        malformed_values = (
            {**descriptor, "unknown": True},
            {**descriptor, "schema_version": True},
            {**descriptor, "schema_version": 2},
            {**descriptor, "event": "continuous"},
            {**descriptor, "source_name_relation": "printed_name"},
            {**descriptor, "ability_scope": "all"},
        )
        for malformed in malformed_values:
            with self.subTest(malformed=malformed):
                with self.assertRaises(SemanticNodeError):
                    registry.validate(malformed)

    def test_activation_restriction_compiler_mutant_is_killed(self):
        record = _permanent(_RESTRICTION_TEXT, suffix=116_402_001)

        def assert_compiler_boundary() -> None:
            program = self.compile(record, trust_level="provisional")
            self.assertTrue(
                any(
                    ability.event == ACTIVATION_PERMISSION_EVENT
                    for ability in program.abilities
                )
            )

        assert_compiler_boundary()
        with mock.patch(
            "quorune.compiler.runtime_templates."
            "static_activation_restriction_handler",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_compiler_boundary()


class StaticActivationRestrictionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
        )
        keep_all(session)
        return reset_rules_fixture_session(session)

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_owned_printed_card(engine, owner, name)

    @staticmethod
    def prepare_main(session, seat: str) -> None:
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        set_phase_step(engine, seat)
        engine.state.started = True
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def resolve_top(engine) -> None:
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def prepare_named_choice(self, session):
        engine = session.engine
        needle = self.card(engine, "A", "Pithing Needle")
        engine.move_card(needle.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["C"] = 1
        self.prepare_main(session, "A")
        # Direct fixture casts bypass the submitted priority action, so retire
        # that issued decision before resolution creates the scalar choice.
        engine.permissions.invalidate_current()
        engine._cast("A", {"card": needle.ref})
        self.resolve_top(engine)
        self.assertIsNotNone(engine.state.pending_decision)
        return needle

    def test_chosen_name_restriction_is_global_typed_and_mana_exempt(self):
        session = self.session(116_403_001)
        engine = session.engine
        needle = self.card(engine, "A", "Pithing Needle")
        top = self.card(engine, "C", "Sensei's Divining Top")
        sol_ring = self.card(engine, "C", "Sol Ring")
        move_choosing_entry_name(self, engine, needle, top.printed_name)
        engine.move_card(top.object_id, "battlefield", controller="C", log=False)
        engine.move_card(
            sol_ring.object_id,
            "battlefield",
            controller="C",
            log=False,
        )
        engine.state.players["C"].mana_pool["C"] = 1
        self.prepare_main(session, "C")

        needle.annotations["chosen_name"] = "  SENSEI'S divining top  "
        top_ability = next(
            ability
            for ability in engine._activated_abilities(top)
            if not ability.mana_ability
        )
        prohibitions = current_activation_prohibitions(
            engine,
            top,
            top_ability,
        )
        self.assertEqual(
            [needle.ref],
            [value.restriction_source_ref for value in prohibitions],
        )
        self.assertEqual(
            ("unavailable", "named_ability_prohibition"),
            engine._ability_availability("C", top, top_ability),
        )
        before_pool = dict(engine.state.players["C"].mana_pool)
        before_stack = list(engine.state.stack)
        with self.assertRaisesRegex(GameRuleError, "named_ability_prohibition"):
            engine._activate(
                "C",
                {
                    "source": top.ref,
                    "ability": top_ability.ability_id,
                    "pay": "auto",
                },
            )
        self.assertEqual(before_pool, engine.state.players["C"].mana_pool)
        self.assertEqual(before_stack, engine.state.stack)

        needle.annotations["chosen_name"] = "Sol Ring"
        mana_ability = next(
            ability
            for ability in engine._activated_abilities(sol_ring)
            if ability.mana_ability
        )
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("C", sol_ring, mana_ability),
        )

        needle.annotations["chosen_name"] = "Sensei's Divining Top"
        needle.phased_out = True
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("C", top, top_ability),
        )

    def test_raw_oracle_text_without_typed_restriction_fails_closed(self):
        session = self.session(116_403_002)
        engine = session.engine
        needle = self.card(engine, "A", "Pithing Needle")
        top = self.card(engine, "C", "Sensei's Divining Top")
        move_choosing_entry_name(self, engine, needle, top.printed_name)
        engine.move_card(top.object_id, "battlefield", controller="C", log=False)
        needle.annotations["chosen_name"] = "Sensei's Divining Top"
        engine.state.players["C"].mana_pool["C"] = 1
        self.prepare_main(session, "C")
        ability = next(
            ability
            for ability in engine._activated_abilities(top)
            if not ability.mana_ability
        )
        self.assertIn(
            "sources with the chosen name",
            self.db.lookup(needle.printed_name).oracle_text.casefold(),
        )
        programs = tuple(
            engine.semantics.runtime_handler_programs_for_oracle(
                needle.oracle_id,
                active_zone="battlefield",
                event=ACTIVATION_PERMISSION_EVENT,
            )
        )
        self.assertTrue(programs)
        for program in programs:
            engine.semantics.remove(program.key)
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("C", top, ability),
        )

    def test_chosen_name_restriction_choice_is_principal_scoped(self):
        session = self.session(116_403_003)
        self.prepare_named_choice(session)
        self.assertEqual(["pilot:A"], session.pending_principals())

    def test_chosen_name_restriction_replays_exactly(self):
        session = self.session(116_403_004)
        engine = session.engine
        needle = self.prepare_named_choice(session)
        reset_session_checkpoint_and_logs(session, session.state, checkpoint_envelope)

        result = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "card_name": "Sensei's Divining Top",
                "plan": "PIN_ENGINE",
                "reason": "Choose the public activated-ability source.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(
            "Sensei's Divining Top",
            needle.annotations["chosen_name"],
        )

        replay = assert_saved_fixture_replay(self, session, "chosen-name-restriction-replay")


class OpponentComparisonTests(InheritedNativeFixture, unittest.TestCase):
    """CR 602.2b and 608.2b, plus the 2009-10-01 activation-only rulings."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = Path(__file__).parent / "fixtures"
        import os
        from scripts.build_test_database import export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture

        originals = {
            "public-activation-condition-cards.json": {
                "Keeper of the Mind", "Keeper of the Dead", "Keeper of the Light", "Keeper of the Beasts",
            },
            "event-player-fixed-damage-cards.json": {"Keeper of the Flame"},
            "recipient-control-cards.json": {"Cloudshift", "Aphotic Wisps", "Raise the Alarm"},
            "activation-restriction-material-cards.json": {"Purify the Grave"},
            "ability-source-counter-cards.json": {"Vedalken Orrery", "Song of the Dryads"},
            "announced-target-creature-control-cards.json": {"Act of Aggression"},
            "event-player-optional-entry-loss-cards.json": {"Leyline of Sanctity"},
        }
        comparisons = folder / "originals.json"
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            export_fixture(Path(pinned), comparisons, [], sorted(set.union(*originals.values())))
        else:
            payload = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                       "source": "Original comparison abilities and responses", "cards": [], "rulings": []}
            for filename, names in originals.items():
                data = read_card_fixture(fixtures / filename)
                cards = [row for row in data["cards"] if row["name"] in names]
                if {card["name"] for card in cards} != names:
                    raise ValueError(f"Missing original in {filename}")
                ids = {row["oracle_id"] for row in cards}
                payload["cards"].extend(cards)
                payload["rulings"].extend(row for row in data["rulings"] if row["oracle_id"] in ids)
            comparisons.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        path = folder / "comparisons.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", comparisons], path)
        finish_bound_native_database(cls, path, deck_name="Opponent comparisons")

    def activation(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"].startswith(f"activate:{source.ref}:")), None)

    def reject(self, game, action, targets, actor="A"):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + actor, {
            "action_id": action["id"], "targets": targets, "pay": "auto",
        })
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_life_lead_only_at_announcement(self):
        game = self.session(6022001)
        source = self.add(game.engine, "Keeper of the Light")
        source.acquired_control_turn_count = -1
        response = self.add(game.engine, "Generic Bound Draw Loss", zone="hand")
        game.state.players["B"].life = 41
        game.state.players["D"].life = 42
        scenario.prepare_checkpoint(self, game, source, mana={"W": 1, "B": 1})
        action = self.activation(game, source)
        self.assertEqual({"B", "D"}, set(action["target_schema"]["legal_refs"]))
        self.reject(game, action, ["C"])
        self.reject(game, action, ["A"])
        self.reject(game, action, ["B"], actor="B")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": ["B"], "pay": "auto",
        })
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["W"])
        self.cast(game, "A", response, ["B"])
        self.resolve_top(game)
        self.assertEqual(39, game.state.players["B"].life)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(43, game.state.players["A"].life)
        self.replay(game)

    def test_distinct_life_target_and_departed_opponent(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game = self.session(6022010 + leaves)
                source = self.add(game.engine, "Keeper of the Flame")
                source.acquired_control_turn_count = -1
                game.state.players["B"].life = 41
                game.state.players["D"].life = 42
                scenario.prepare_checkpoint(self, game, source, mana={"R": 1})
                action = self.activation(game, source)
                self.assertEqual({"B", "D"}, set(action["target_schema"]["legal_refs"]))
                self.reject(game, action, ["C"])
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": action["id"], "targets": ["D"], "pay": "auto",
                })
                if leaves:
                    self.priority(game, "D")
                    scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "concede", "confirm_concede": True})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(41, game.state.players["B"].life)
                self.assertEqual(not leaves, game.state.players["D"].in_game)
                if not leaves:
                    self.assertEqual(40, game.state.players["D"].life)
                self.replay(game)

    def test_hand_threshold_and_private_controller_draw(self):
        game = self.session(6022020)
        source = self.add(game.engine, "Keeper of the Mind")
        source.acquired_control_turn_count = -1
        hidden = [self.add(game.engine, "Generic Bound Body", ref="private-comparison-" + key, seat=seat, zone="hand")
                  for key, seat in (("first", "B"), ("second", "B"), ("short", "C"))]

        def check_privacy(session):
            for principal in ("pilot:A", "pilot:D", "spectator"):
                packet = json.dumps(session.packet(principal, full=True))
                for card in hidden:
                    self.assertNotIn(card.ref, packet)

        scenario.prepare_checkpoint(self, game, source, mana={"U": 1})
        action = self.activation(game, source)
        self.assertEqual(["B"], action["target_schema"]["legal_refs"])
        check_privacy(game)
        self.reject(game, action, ["C"])
        check_privacy(game)
        before = set(game.state.players["A"].zones["hand"])
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": ["B"], "pay": "auto",
        })
        self.assertIsNone(self.resolve(game))
        drawn, = set(game.state.players["A"].zones["hand"]) - before
        for seat in "BCD":
            self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        check_privacy(self.replay(game, load=True))

    def test_creature_lead_includes_source_and_creates_green_beast(self):
        for extra in (False, True):
            with self.subTest(extra=extra):
                game = self.session(6022030 + extra)
                source = self.add(game.engine, "Keeper of the Beasts")
                source.acquired_control_turn_count = -1
                self.add(game.engine, "Generic Bound Body", seat="B")
                self.add(game.engine, "Generic Bound Plains", seat="B")
                if extra:
                    self.add(game.engine, "Generic Bound Body", seat="B", ref="extra")
                scenario.prepare_checkpoint(self, game, source, mana={"G": 1})
                action = self.activation(game, source)
                if not extra:
                    self.assertIsNone(action)
                    continue
                self.assertEqual(["B"], action["target_schema"]["legal_refs"])
                self.reject(game, action, ["D"])
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": action["id"], "targets": ["B"], "pay": "auto",
                })
                self.assertIsNone(self.resolve(game))
                token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                data = game.engine._effective_card_data(token)
                self.assertEqual(("A", "Beast Token", {"G"}), (token.controller, token.printed_name, set(data["colors"])))
                self.assertEqual(("2", "2"), (str(data["power"]), str(data["toughness"])))
                self.replay(game)

    def test_graveyard_comparison_binds_both_required_targets(self):
        game = self.session(6022040)
        source = self.add(game.engine, "Keeper of the Dead")
        source.acquired_control_turn_count = -1
        for ref, seat in (("first", "A"), ("second", "A"), ("short", "C")):
            self.add(game.engine, "Generic Bound Body", ref=ref, seat=seat, zone="graveyard")
        self.add(game.engine, "Generic Bound Plains", seat="B", zone="graveyard")
        black = self.add(game.engine, "Keeper of the Dead", ref="black", seat="B")
        victims = {seat: self.add(game.engine, "Generic Bound Body", ref="victim-" + seat, seat=seat) for seat in "BCD"}
        scenario.prepare_checkpoint(self, game, source, mana={"B": 1})
        action = self.activation(game, source)
        self.assertIsNotNone(action)
        opponent, creature = action["target_schema"]["groups"]
        self.assertEqual({"B", "D"}, set(opponent["legal_refs"]))
        self.assertEqual({victims["B"].ref, victims["D"].ref}, set(creature["legal_refs"]))
        for targets in (["B"], ["B", black.ref], ["B", victims["D"].ref], ["C", victims["C"].ref]):
            self.reject(game, action, targets)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": ["B", victims["B"].ref], "pay": "auto",
        })
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[victims["B"].object_id].zone)
        for card in (black, victims["C"], victims["D"]):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.replay(game)

    def test_fresh_opponent_after_untap_and_original_life_reversal(self):
        game = self.session(6022050)
        source = self.add(game.engine, "Keeper of the Light")
        source.acquired_control_turn_count = -1
        untap = self.add(game.engine, "Generic Bound Growth", zone="hand")
        game.state.players["B"].life = 41
        game.state.players["D"].life = 42
        scenario.prepare_checkpoint(self, game, source, mana={"W": 2, "G": 1})
        for seat in ("B", "D"):
            offer = self.activation(game, source)
            self.assertEqual({"B", "D"}, set(offer["target_schema"]["legal_refs"]))
            scenario.accepted_action(self, game.act, "pilot:A", {
                "action_id": offer["id"], "targets": [seat], "pay": "auto",
            })
            if seat == "B":
                self.cast(game, "A", untap, [source.ref])
                self.resolve_top(game)
                self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual([["B"], ["D"]], [list(item.targets) for item in game.state.stack])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(43, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(46, game.state.players["A"].life)
        self.replay(game)

    def test_commit_rechecks_chosen_opponent_while_another_remains_eligible(self):
        from quorune.rules.activation.commit import commit_activation
        from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
        from quorune.rules.activation.proposal import build_activation_proposal

        game = self.session(6022051)
        source = self.add(game.engine, "Keeper of the Light")
        source.acquired_control_turn_count = -1
        game.state.players["B"].life = 41
        game.state.players["D"].life = 42
        scenario.prepare_checkpoint(self, game, source, mana={"W": 1})
        ability, = game.engine._activated_abilities(source)
        response = {"source": source.ref, "from": "battlefield", "ability": ability.ability_id,
                    "targets": ["B"], "pay": "auto"}
        proposal = build_activation_proposal(game.engine, ActivationProposalRequest.from_submission("A", response))
        # Deliberately inject drift between the two internal transaction boundaries.
        game.state.players["B"].life = 40
        before = authoritative_state_hash(game.state)
        with self.assertRaises(ActivationProposalError) as caught:
            commit_activation(game.engine, proposal, response)
        self.assertEqual("stale_activation_target", caught.exception.reason)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(source.tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual(1, game.state.players["A"].mana_pool["W"])

    def test_commit_refuses_stale_linked_creature_without_charging(self):
        from quorune.rules.activation.commit import commit_activation
        from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
        from quorune.rules.activation.proposal import build_activation_proposal

        game = self.session(6022053)
        source = self.add(game.engine, "Keeper of the Dead")
        source.acquired_control_turn_count = -1
        for n in range(2):
            self.add(game.engine, "Generic Bound Body", zone="graveyard", ref=f"dead-{n}")
        victim = self.add(game.engine, "Generic Bound Body", seat="B", ref="original-creature")
        self.add(game.engine, "Generic Bound Body", seat="D", ref="other-creature")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 1})
        self.assertEqual({"B", "D"}, set(self.activation(game, source)["target_schema"]["groups"][0]["legal_refs"]))
        ability, = game.engine._activated_abilities(source)
        response = {"source": source.ref, "from": "battlefield", "ability": ability.ability_id,
                    "targets": ["B", victim.ref], "pay": "auto"}
        proposal = build_activation_proposal(game.engine, ActivationProposalRequest.from_submission("A", response))
        game.engine.move_card(victim.object_id, "hand", controller="B", semantic_events=False, reason="stale proposal")
        before = authoritative_state_hash(game.state)
        event_count = len(game.state.events)
        with self.assertRaises(ActivationProposalError) as caught:
            commit_activation(game.engine, proposal, response)
        self.assertEqual("stale_activation_target", caught.exception.reason)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(event_count, len(game.state.events))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual(1, game.state.players["A"].mana_pool["B"])

    def test_damage_keeps_departed_source_identity(self):
        game = self.session(6022052)
        source = self.add(game.engine, "Keeper of the Flame")
        source.acquired_control_turn_count = -1
        identity = source.logical_object_id
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        game.state.players["C"].life = 41
        scenario.prepare_checkpoint(self, game, source, mana={"R": 1, "U": 1})
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.activation(game, source)["id"], "targets": ["C"], "pay": "auto",
        })
        self.cast(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertNotEqual(identity, game.state.cards[source.object_id].logical_object_id)
        with mock.patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as emit:
            self.assertIsNone(self.resolve(game))
        hit, = [call.args[1] for call in emit.call_args_list if call.args[0] == "damage.dealt"]
        self.assertEqual((identity, "A", "C", 2),
                         (hit["source_logical_object_id"], hit["source_controller"], hit["target"], hit["amount"]))
        self.assertEqual(39, game.state.players["C"].life)
        self.replay(game)

    def _linked_target_after_response(self, spell, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Keeper of the Dead")
        source.acquired_control_turn_count = -1
        for ref in ("own-first", "own-second"):
            self.add(game.engine, "Generic Bound Body", ref=ref, zone="graveyard")
        victim = self.add(game.engine, "Generic Bound Body", seat="B", ref="linked-victim")
        spare = self.add(game.engine, "Generic Bound Body", seat="B", ref="linked-spare")
        actor = "C" if spell == "Act of Aggression" else "B"
        response = self.add(game.engine, spell, seat=actor, zone="hand")
        if spell == "Song of the Dryads":
            self.add(game.engine, "Vedalken Orrery", seat=actor)
        price = {"Act of Aggression": {"R": 5}, "Cloudshift": {"W": 1}, "Aphotic Wisps": {"B": 1},
                 "Unsummon": {"U": 1}, "Song of the Dryads": {"C": 2, "G": 1}}[spell]
        game.state.players[actor].mana_pool.update(price)
        scenario.prepare_checkpoint(self, game, source, mana={"B": 1})
        offer = self.activation(game, source)
        opponent, creature = offer["target_schema"]["groups"]
        self.assertEqual(["B"], opponent["legal_refs"])
        self.assertEqual({victim.ref, spare.ref}, set(creature["legal_refs"]))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "targets": ["B", victim.ref], "pay": "auto",
        })
        original = game.state.stack[-1].ref
        identity = victim.logical_object_id
        self.priority(game, actor)
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        reply = next(row for row in actions if row["id"] == "cast:" + response.ref)
        command = {"action_id": reply["id"], "targets": [victim.ref], "pay": "auto"}
        if spell == "Act of Aggression":
            mana_only, = (row for row in reply["cost_options"] if not row.get("additional_life"))
            command["cost_option"] = mana_only["id"]
        scenario.accepted_action(self, game.act, "pilot:" + actor, command)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        current = game.state.cards[victim.object_id]
        if spell == "Act of Aggression":
            self.assertEqual("C", current.controller)
        elif spell == "Cloudshift":
            self.assertNotEqual(identity, current.logical_object_id)
        elif spell == "Song of the Dryads":
            types = game.engine._type_parts(game.engine._effective_card_data(current)["type_line"])[0]
            self.assertNotIn("creature", types)
            self.assertIn("land", types)
        elif spell == "Aphotic Wisps":
            self.assertIn("B", game.engine._effective_card_data(current)["colors"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand" if spell == "Unsummon" else "battlefield", game.state.cards[victim.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[spare.object_id].zone)
        events = [e for e in game.state.events if e.details.get("stack") == original]
        self.assertEqual(["creature"], [e.details["group"] for e in events if e.code == "target.illegal"])
        self.assertFalse(any(e.code == "stack.counter" for e in events))
        self.replay(game)

    def test_linked_player_survives_creature_transfer_color_departure_and_blink(self):
        for index, spell in enumerate(("Act of Aggression", "Aphotic Wisps", "Unsummon", "Cloudshift", "Song of the Dryads")):
            with self.subTest(spell=spell):
                self._linked_target_after_response(spell, 6022060 + index)

    def test_colored_price_and_tap_must_both_be_available(self):
        cards = (("Mind", "U"), ("Dead", "B"), ("Light", "W"), ("Beasts", "G"), ("Flame", "R"))
        for index, (title, color) in enumerate(cards):
            for missing in ("color", "untapped", None):
                with self.subTest(title=title, missing=missing):
                    game = self.session(6022100 + index)
                    source = self.add(game.engine, "Keeper of the " + title)
                    source.acquired_control_turn_count = -1
                    source.tapped = missing == "untapped"
                    game.state.players["B"].life = 41
                    for n in range(2):
                        self.add(game.engine, "Generic Bound Body", seat="B", ref=f"lead-{n}", zone="hand")
                        self.add(game.engine, "Generic Bound Body", zone="graveyard", ref=f"grave-{n}")
                        self.add(game.engine, "Generic Bound Body", seat="B", ref=f"body-{n}")
                    pool = {"C": 3} if missing == "color" else {color: 1}
                    scenario.prepare_checkpoint(self, game, source, mana=pool)
                    offer = self.activation(game, source)
                    if missing is not None:
                        self.assertIsNone(offer)
                        continue
                    targets = ["B", "body-0"] if title == "Dead" else ["B"]
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": offer["id"], "targets": targets, "pay": "auto",
                    })
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    self.assertEqual(0, game.state.players["A"].mana_pool[color])
                    self.assertEqual(targets, list(game.state.stack[-1].targets))

    def test_original_zone_comparisons_are_not_resolution_conditions(self):
        cases = (("Mind", "Generic Bound Draw Loss", {"U": 1, "B": 1}),
                 ("Beasts", "Raise the Alarm", {"G": 1, "C": 1, "W": 1}),
                 ("Dead", "Purify the Grave", {"B": 1, "W": 1}))
        for n, (title, spell, mana) in enumerate(cases):
            with self.subTest(title=title):
                game = self.session(6022160 + n)
                source = self.add(game.engine, "Keeper of the " + title)
                source.acquired_control_turn_count = -1
                response = self.add(game.engine, spell, zone="hand")
                if title == "Mind":
                    for index in range(3):
                        self.add(game.engine, "Generic Bound Body", seat="B", zone="hand", ref=f"extra-{index}")
                else:
                    victim = self.add(game.engine, "Generic Bound Body", seat="B", ref="victim")
                    if title == "Beasts":
                        self.add(game.engine, "Generic Bound Body", seat="B", ref="second-creature")
                    else:
                        grave = self.add(game.engine, "Generic Bound Body", zone="graveyard", ref="first-dead")
                        self.add(game.engine, "Generic Bound Body", zone="graveyard", ref="second-dead")
                scenario.prepare_checkpoint(self, game, source, mana=mana)
                targets = ["B", victim.ref] if title == "Dead" else ["B"]
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": self.activation(game, source)["id"], "targets": targets, "pay": "auto",
                })
                reply = ["A"] if title == "Mind" else [grave.ref] if title == "Dead" else []
                self.cast(game, "A", response, reply)
                self.resolve_top(game)
                hand = len(game.state.players["A"].zones["hand"])
                if title == "Mind":
                    self.assertEqual(1, len(game.state.players["B"].zones["hand"]) - hand)
                elif title == "Beasts":
                    self.assertEqual(2, sum(c.is_token and c.controller == "A" and c.zone == "battlefield"
                                            for c in game.state.cards.values()))
                else:
                    self.assertEqual("exile", game.state.cards[grave.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if title == "Mind":
                    self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
                elif title == "Beasts":
                    self.assertEqual(1, sum(c.printed_name == "Beast Token" and c.controller == "A"
                                            and c.zone == "battlefield" for c in game.state.cards.values()))
                else:
                    self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.replay(game)

    def test_linked_pair_all_illegal_after_departure(self):
        game = self.session(6022170)
        source = self.add(game.engine, "Keeper of the Dead")
        source.acquired_control_turn_count = -1
        for n in range(2):
            self.add(game.engine, "Generic Bound Body", zone="graveyard", ref=f"own-dead-{n}")
        victim = self.add(game.engine, "Generic Bound Body", seat="B", ref="linked")
        spare = self.add(game.engine, "Generic Bound Body", seat="D", ref="not-a-substitute")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 1})
        offer = self.activation(game, source)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "targets": ["B", victim.ref], "pay": "auto",
        })
        original = game.state.stack[-1].ref
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "concede", "confirm_concede": True})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[spare.object_id].zone)
        self.assertTrue(any(e.code == "stack.counter" and e.details.get("stack") == original
                            for e in game.state.events))
        self.replay(game)

    def test_linked_creature_survives_illegal_player(self):
        """Only the player gains hexproof. Its original creature is still a legal second target."""
        game = self.session(6022200)
        source = self.add(game.engine, "Keeper of the Dead")
        source.acquired_control_turn_count = -1
        for n in range(2):
            self.add(game.engine, "Generic Bound Body", zone="graveyard", ref=f"grave-{n}")
        victim = self.add(game.engine, "Generic Bound Body", seat="B", ref="original-victim")
        spare = self.add(game.engine, "Generic Bound Body", seat="B", ref="unchosen")
        flash = self.add(game.engine, "Vedalken Orrery", seat="B")
        protection = self.add(game.engine, "Leyline of Sanctity", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"W": 2, "C": 2})
        scenario.prepare_checkpoint(self, game, source, flash, protection, mana={"B": 1})
        action = self.activation(game, source)
        self.assertEqual(["B"], action["target_schema"]["groups"][0]["legal_refs"])
        self.reject(game, action, [victim.ref, "B"])
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": ["B", victim.ref], "pay": "auto",
        })
        activation = game.state.stack[-1].ref
        self.cast(game, "B", protection)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[protection.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        events = [e for e in game.state.events if e.details.get("stack") == activation]
        self.assertEqual(["opponent"], [e.details["group"] for e in events if e.code == "target.illegal"])
        self.assertFalse(any(e.code == "stack.counter" for e in events))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[spare.object_id].zone)
        self.replay(game)

    def test_stolen_source_keeps_first_activator_and_reprices_next(self):
        game = self.session(6022201)
        source = self.add(game.engine, "Keeper of the Light")
        source.acquired_control_turn_count = -1
        theft = self.add(game.engine, "Act of Aggression", seat="C", zone="hand")
        for seat, life in (("B", 41), ("C", 42), ("D", 43)):
            game.state.players[seat].life = life
        # The mana-only option can use three white mana for its generic part.
        game.state.players["C"].mana_pool.update({"R": 5, "W": 4})
        scenario.prepare_checkpoint(self, game, source, theft, mana={"W": 1})
        action = self.activation(game, source)
        self.assertEqual({"B", "C", "D"}, set(action["target_schema"]["legal_refs"]))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": ["B"], "pay": "auto",
        })
        self.priority(game, "C")
        response = self.action(game, "C", theft)
        mana_only, = [cost for cost in response["cost_options"] if not cost.get("additional_life")]
        scenario.accepted_action(self, game.act, "pilot:C", {
            "action_id": response["id"], "cost_option": mana_only["id"], "targets": [source.ref], "pay": "auto",
        })
        self.resolve_top(game)
        self.priority(game, "C")
        current = game.state.cards[source.object_id]
        self.assertEqual(("C", False), (current.controller, current.tapped))
        options = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
        second, = [row for row in options if row["id"].startswith("activate:" + current.ref + ":")]
        self.assertEqual(["D"], second["target_schema"]["legal_refs"])
        self.reject(game, second, ["B"], actor="C")
        before = game.state.players["C"].mana_pool["W"]
        scenario.accepted_action(self, game.act, "pilot:C", {
            "action_id": second["id"], "targets": ["D"], "pay": "auto",
        })
        self.assertEqual(before - 1, game.state.players["C"].mana_pool["W"])
        self.assertEqual([("A", ["B"]), ("C", ["D"])], [(i.controller, list(i.targets)) for i in game.state.stack])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((40, 45), (game.state.players["A"].life, game.state.players["C"].life))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([43, 41, 45, 43], [game.state.players[s].life for s in "ABCD"])
        self.replay(game)

    def test_hidden_hand_identity_independent_offer_and_rejection(self):
        from dataclasses import asdict

        observations = []
        for n, name in enumerate(("Cloudshift", "Aphotic Wisps")):
            with self.subTest(hidden_identity=name):
                game = self.session(6022202)
                source = self.add(game.engine, "Keeper of the Mind")
                source.acquired_control_turn_count = -1
                hidden = self.add(game.engine, name, seat="B", zone="hand", ref=f"private-{n}-unrevealed")
                self.add(game.engine, "Generic Bound Body", seat="B", zone="hand", ref="second-private")
                markers = (hidden.ref, hidden.object_id, hidden.printed_name, hidden.oracle_id[:8])

                def concealed(row):
                    data = json.dumps(row, sort_keys=True)
                    self.assertFalse(any(key in data for key in markers), "Unexpected private hand disclosure")

                def check_packets(current):
                    for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                        concealed(current.packet(principal, full=True))

                scenario.prepare_checkpoint(self, game, source, mana={"U": 1})
                offer = self.activation(game, source)
                self.assertEqual(["B"], offer["target_schema"]["legal_refs"])
                check_packets(game)
                before = authoritative_state_hash(game.state)
                rejected = scenario.rejected_action(self, game.act, "pilot:A", {
                    "action_id": offer["id"], "targets": ["C"], "pay": "auto",
                })
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(rejected.state_changed)
                self.assertFalse(rejected.event_ids)
                concealed(asdict(rejected))
                observations.append((offer["target_schema"], rejected.summary))
                check_packets(game)
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": offer["id"], "targets": ["B"], "pay": "auto",
                })
                game = self.replay(game, load=True)
                check_packets(game)
                self.assertIsNone(self.resolve(game))
                check_packets(self.replay(game, load=True))
        self.assertEqual(2, len(observations))
        self.assertEqual(observations[0], observations[1])

    def test_stale_decision_cannot_reuse_untapped_source(self):
        from quorune.permissions import PermissionDenied

        game = self.session(6022203)
        source = self.add(game.engine, "Keeper of the Light")
        source.acquired_control_turn_count = -1
        change = self.add(game.engine, "Generic Bound Draw Loss", zone="hand")
        game.state.players["B"].life = 41
        game.state.players["D"].life = 42
        scenario.prepare_checkpoint(self, game, source, mana={"W": 1, "B": 1})
        original = self.activation(game, source)
        self.assertEqual({"B", "D"}, set(original["target_schema"]["legal_refs"]))
        stale = game.engine.permissions.capability_for("pilot:A")
        command = {"action_id": original["id"], "targets": ["B"], "pay": "auto"}
        action, payload, _ = game._expand_action_id("pilot:A", command)
        self.cast(game, "A", change, ["B"])
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        current = self.activation(game, source)
        self.assertEqual(["D"], current["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        with self.assertRaises(PermissionDenied):
            game.engine.submit(token=stale.token, principal="pilot:A", action=action, payload=payload)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.reject(game, current, ["B"])
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["W"])
        self.assertFalse(game.state.stack)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": current["id"], "targets": ["D"], "pay": "auto",
        })
        self.assertIsNone(self.resolve(game))
        self.assertEqual(43, game.state.players["A"].life)
        self.replay(game)

    def test_malformed_target_binding_is_refused(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        name = "Keeper of the Dead"
        oracle_id = self.db.lookup(name).oracle_id
        binding, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = [row for row in semantics.programs_for_oracle(oracle_id) if row.event == "activate"]
        catalog, = program.handlers

        def with_catalog_fields(**fields):
            handler = {**catalog, "ability": {**catalog["ability"], **fields}}
            return replace(program, handlers=(handler,))

        for variant, changed in (
            ("catalog_target_schema", with_catalog_fields(target_schema=None)),
            ("catalog_life_payment", with_catalog_fields(life_payment=1)),
            ("catalog_sacrifice_source", with_catalog_fields(sacrifice_source=True)),
            ("same_player_groups", replace(program, target_schema={**program.target_schema, "same_player_groups": []})),
            ("activation_opponent_comparison", replace(program, target_schema={**program.target_schema, "activation_opponent_comparison": "more_life"})),
            ("tap_source", replace(program, cost_schema={**program.cost_schema, "tap_source": False})),
            ("destroy_slot", replace(program, effects=({"op": "destroy", "card": "$target.0"},))),
        ):
            with self.subTest(variant=variant):
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)

    def test_verified_comparison_dependencies_and_per_player_boundary(self):
        from copy import deepcopy
        from common import ROOT
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.per_player_target_sets import per_player_target_runtime_dependencies
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        common = {"activation.condition.public_query", "target.revalidate_resolution"}
        per_player = "target.set.one_per_player"
        expected = {
            "Keeper of the Light": {"life.change.effect"},
            "Keeper of the Flame": {"damage.result.player_life", "damage.source.stack_current_or_lki",
                                    "damage.amount.positive"},
            "Keeper of the Mind": {"zone.draw.library_to_hand"},
            "Keeper of the Beasts": {"token.creation.fixed_definition"},
            "Keeper of the Dead": {"permanent.destroy.effect"},
        }
        originals = {}
        for name, effects in expected.items():
            record = self.db.lookup(name, fuzzy=False)
            self.assertEqual(2, len(list(self.db.rulings(record))))
            binding, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
            program, = semantics.programs_for_oracle(record.oracle_id)
            self.assertEqual(common | effects, set(program.capability_dependencies))
            delegated = per_player_target_runtime_dependencies(program)
            self.assertEqual(common | effects if name == "Keeper of the Dead" else set(), set(delegated))
            originals[name] = (record, program)

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        test_ids = set(discover_tests(ROOT).values())
        inherited = {"state_query.permanent.public_state_predicate"}
        for key in sorted(common.union(inherited, {per_player}, *expected.values())):
            edited = deepcopy(raw)
            row = next(entry for entry in edited["capabilities"] if entry["id"] == key)
            row.update(status="blocked", blockers=["Withdrawn for opponent comparison control"])
            registry = build_verified_capability_registry(
                edited, declaration_source=declarations, discovered_test_ids=test_ids,
            )
            for name, (record, program) in originals.items():
                with self.subTest(name=name, withdrawn=key):
                    affected = key in common | inherited | expected[name]
                    ir = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
                    self.assertEqual(not affected, ir.status == "exact", ir.material_residuals)
                    if affected:
                        blockers = {value for r in ir.material_residuals for value in r.blockers}
                        self.assertTrue({f"status:{key}:blocked", f"capability:status:{key}:blocked"} & blockers, blockers)
                        verdict = bind_semantic_program_runtime(program, capability_registry=registry, profile=profile)
                        self.assertFalse(verdict["strict"], verdict)

    def test_comparison_and_retained_controller_mutants_are_killed(self):
        from quorune.rules.target_player_sequences import OpponentComparison
        from quorune.selection import target_validation

        original = OpponentComparison.qualifies

        def permit_ties(comparison, own, other):
            if comparison is OpponentComparison.MORE_LIFE:
                return other >= own
            return original(comparison, own, other)

        self.test_life_lead_only_at_announcement()
        with mock.patch("quorune.rules.target_player_sequences.filter_compared_opponents", return_value=None):
            self.assert_mutation_detected(type(self)("test_life_lead_only_at_announcement"))

        def reverse_graveyard(comparison, own, other):
            if comparison is OpponentComparison.GRAVEYARD:
                return other - own >= 2
            return original(comparison, own, other)

        with mock.patch.object(OpponentComparison, "qualifies", reverse_graveyard):
            self.assert_mutation_detected(type(self)("test_graveyard_comparison_binds_both_required_targets"))
        with mock.patch.object(OpponentComparison, "qualifies", permit_ties):
            self.assert_mutation_detected(type(self)("test_life_lead_only_at_announcement"))
        self._linked_target_after_response("Act of Aggression", 6022060)
        with mock.patch.object(target_validation, "target_controller_matches_snapshot", return_value=True):
            with self.assertRaisesRegex(AssertionError, "graveyard"):
                self._linked_target_after_response("Act of Aggression", 6022060)

    def test_keeper_destruction_omission_mutant(self):
        from quorune import destruction

        game = self.session(6022211)
        source = self.add(game.engine, "Keeper of the Dead")
        source.acquired_control_turn_count = -1
        for ref in ("first-dead", "second-dead"):
            self.add(game.engine, "Generic Bound Body", ref=ref, zone="graveyard")
        victim = self.add(game.engine, "Generic Bound Body", seat="B", ref="destroy-chosen")
        other = self.add(game.engine, "Generic Bound Body", seat="B", ref="destroy-spare")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 1})
        offer = self.activation(game, source)
        self.assertIsNotNone(offer)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "targets": ["B", victim.ref], "pay": "auto",
        })
        target_ref = victim.ref
        changed = self.replay(game, load=True)

        def witness(session):
            self.assertIsNone(self.resolve(session))
            self.assertFalse(session.state.stack)
            self.assertTrue(session.state.cards[source.object_id].tapped)
            self.assertEqual(0, session.state.players["A"].mana_pool.get("B", 0))
            self.assertEqual("battlefield", session.state.cards[other.object_id].zone)
            self.assertEqual("graveyard", session.state.cards[victim.object_id].zone,
                             "chosen creature escaped destruction")

        witness(game)
        self.replay(game, load=True)
        # Omit only the committed destruction after both targets have passed validation.
        with mock.patch.object(destruction, "destroy_permanent_refs", autospec=True,
                               return_value=destruction.DestructionResult((), (), (), ())) as omitted:
            with self.assertRaisesRegex(AssertionError, "chosen creature escaped destruction"):
                witness(changed)
        omitted.assert_called_once()
        self.assertEqual((target_ref,), omitted.call_args.args[1])
        self.assertEqual("A", omitted.call_args.kwargs["actor"])
        self.assertEqual("battlefield", changed.state.cards[victim.object_id].zone)

    def test_comparison_profiles_require_review_and_preserve_controller_queries(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from test_controller_creature_keyword_absence import register_card

        profiles = ("commander_review", "commander_duel", "traditional")
        for title in ("Light", "Mind", "Beasts", "Dead", "Flame"):
            card = self.db.lookup("Keeper of the " + title, fuzzy=False)
            binding, semantics = register_card(self.db, self.registry, card.name)
            self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
            program, = semantics.programs_for_oracle(card.oracle_id)
            for profile in profiles:
                with self.subTest(title=title, profile=profile):
                    ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
                    closure = self.registry.closure(program.capability_dependencies, profile=profile)
                    scoped = replace(program, capability_closure=closure.to_dict())
                    result = bind_semantic_program_runtime(scoped, capability_registry=self.registry, profile=profile)
                    if profile == "commander_review":
                        self.assertEqual("exact", ir.status, ir.material_residuals)
                        self.assertTrue(result["strict"], result["blockers"])
                        continue
                    blocker = "profile:activation_opponent_comparison:" + profile
                    self.assertNotEqual("exact", ir.status)
                    self.assertIn(blocker, {item for r in ir.material_residuals for item in r.blockers})
                    self.assertFalse(result["strict"])
                    self.assertIn(blocker, result["blockers"])
                    self.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
                    # Omitting a declaration cannot hide an independently identified comparison.
                    reduced = tuple(k for k in program.capability_dependencies if k != "activation.condition.public_query")
                    forged = replace(scoped, capability_dependencies=reduced,
                                     capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
                    denied = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile=profile)
                    self.assertFalse(denied["strict"])
                    self.assertIn(blocker, denied["blockers"])
        ordinary = _permanent("{1}, {T}: Draw a card. Activate only if you have no cards in hand.", suffix=6022204)
        for profile in profiles:
            with self.subTest(title="controller_only", profile=profile):
                ir = compile_oracle_card(ordinary, capability_registry=self.registry, capability_profile=profile)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertIn("activation.condition.public_query", ir.faces[0].nodes[0].capability_dependencies)

    def test_comparison_scope_and_capability_fail_closed(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card

        source = self.db.lookup("Keeper of the Light")
        oracle_id, text = source.oracle_id, source.oracle_text
        self.assert_shared_capability_required(oracle_id, "activation.condition.public_query")
        for variant in (text.replace("more life", "less life"), text.replace("activate", "resolve"),
                        text.replace("3 life", "4 life"), text.replace(", {T}", "")):
            with self.subTest(variant=variant):
                ir = compile_oracle_card(replace(source, oracle_text=variant), capability_registry=self.registry,
                                         capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
