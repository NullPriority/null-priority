from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
from dataclasses import replace
import json
import tempfile
import unittest
from unittest.mock import patch

from common import (
    ROOT,
    keep_all,
    make_session,
    load_fixture_decks,
)
from common import minimal_card_record
from quorune.carddb import CardDatabase, CardRecord
from quorune.combat_entry_activations import resolve_encore_tokens
from quorune.continuous_effect_state import (
    commit_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, CombatState
from quorune.oracle_ir import (
    compile_oracle_card,
    register_generated_programs,
)
from quorune.projection import StateProjector
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from quorune.semantic_runtime.current_ability_components import (
    program_has_current_ability_fragments,
)
from quorune.semantic_runtime.combat_entry_activations import (
    EncoreTokensEffectHandler,
)
from quorune.semantic_runtime.context import (
    ReadOnlyHandlerContext,
    SemanticSourceContext,
)
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.attacking_tokens import (
    MyriadTokenDestinationChoiceHandler,
)
from quorune.semantic_choices.context import SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceFrame,
)
from quorune.trigger_processing import (
    collect_trigger_items,
    enqueue_trigger_batch,
    schedule_delayed_trigger,
)
from quorune.zone_trigger_events import ZoneTransitionKind
from fixture_db_support import build_fixture_card_database
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from engine_advance_support import (
    clear_engine_priority,
    reset_session_checkpoint_and_logs,
    start_precombat_main,
)
from session_fixture_support import teardown_prepared_rules_cls


FIXTURE_PATH = (
    ROOT
    / "tests"
    / "fixtures"
    / "fixed-combat-entry-keyword-lifecycle-cards.json"
)
HENZIE = 'Henzie "Toolbox" Torre'
EXPECTED_TEMPLATES = {
    "Generic Ninjutsu Adept": "fixed-ninjutsu-activation-v1",
    "Generic Commander Ninjutsu Adept": "fixed-commander-ninjutsu-activation-v1",
    "Generic Sneak Adept": "fixed-sneak-cast-lifecycle-v1",
    "Generic Web-Slinging Adept": "fixed-web-slinging-cast-lifecycle-v1",
    "Generic Encore Adept": "fixed-encore-activation-v1",
    "Generic Blitz Adept": "fixed-blitz-cast-lifecycle-v1",
    "Generic Myriad Adept": "fixed-myriad-trigger-v1",
}


def token_multiplier_record(oracle_text: str, suffix: int) -> CardRecord:
    return minimal_card_record(
        oracle_id=f"26000000-0000-4000-8000-{suffix:012d}",
        name=f"Generic token multiplier {suffix}",
        mana_cost="{3}{G}",
        mana_value=4.0,
        type_line="Enchantment",
        oracle_text=oracle_text,
        colors=("G",),
        color_identity=("G",),
    )


LEADER = "Captain America, Team Leader"
LEADER_TEXT = ("Whenever another Hero you control enters, it gains vigilance and haste until end of turn. "
               "Put a +1/+1 counter on that Hero and a +1/+1 counter on Captain America.")
ENTRY_ABILITIES = {"vigilance", "haste"}


def entry_fixtures(directory):
    from fixture_db_support import write_fixture_card_subset

    leader = write_fixture_card_subset(FIXTURE_PATH.parent, directory,
                                       "pinned-ci-backfill-part-01-cards.json", {LEADER})
    prevention = write_fixture_card_subset(FIXTURE_PATH.parent, directory,
                                           "awaken-cards.json", {"Solemnity"})
    path = Path(directory) / "entry-objects.json"
    variants = [
        ("Hero Recruit", "Creature — Human Hero", "{T}: Add {G}.", []),
        ("Soldier Recruit", "Creature — Soldier", "", []),
        ("Hero Banner", "Kindred Artifact — Hero", "", []),
        ("Veiled Hero", "Creature — Hero", "Shroud", ["Shroud"]),
        ("Changing Recruit", "Creature — Shapeshifter", "Changeling", ["Changeling"]),
        ("Watchful Recruit", "Creature — Hero", "Vigilance", ["Vigilance"]),
        ("Hero Defender", "Creature — Hero", "Defender", ["Defender"]),
        ("Hero Mentor", "Creature — Hero", LEADER_TEXT.replace("Captain America", "Hero Mentor"), []),
    ]
    rows = [
        dict(oracle_id=f"834f0766-1f5f-4d11-a888-{index:012d}", name=name, mana_cost="{1}", cmc=1.0,
             type_line=kind, oracle_text=text, keywords=keywords, layout="normal", colors=[], color_identity=[],
             legalities={"commander": "legal"}, released_at="2026-06-26",
             **({"power": "2", "toughness": "2"} if "Creature" in kind else {}))
        for index, (name, kind, text, keywords) in enumerate(variants)
    ]
    path.write_text(json.dumps({"schema_version": 1, "cards": rows, "rulings": []}), encoding="utf-8")
    return leader, prevention, path


def entry_game(case, *, name="Hero Recruit", seat="A", observers=(), players=2, seed=603612):
    from common import add_fixture_permanent, prepare_fixture_main_phase

    game = case.session(seed, players=players)
    engine = game.engine
    leader = add_fixture_permanent(engine, case.db, seat="A", name=LEADER, ref="leader")
    for index, (owner, observer) in enumerate(observers):
        add_fixture_permanent(engine, case.db, seat=owner, name=observer, ref=f"observer-{index}")
    entrant = add_fixture_permanent(engine, case.db, seat=seat, name=name, ref="entrant")
    engine.move_card(entrant.object_id, "hand", reason="Arrange entrant")
    game.state.players[seat].mana_pool["C"] = 1
    prepare_fixture_main_phase(game, seat)
    game.initial_checkpoint = checkpoint_envelope(game.state)
    pilot = f"pilot:{seat}"
    legal = game.packet(pilot, full=True)["decision"]["ctx"]["legal"]["actions"]
    action = next(row for row in legal if row.get("action") == "cast" and row["card"] == entrant.ref)
    scenario.accepted_action(case, game.act, pilot, {"action_id": action["id"], "pay": "auto"})
    for _ in engine.seats:
        scenario.accepted_action(case, game.act, game.pending_principals()[0], {"action_id": "pass"})
    case.assertEqual("battlefield", game.state.cards[entrant.object_id].zone)
    return game, game.state.cards[leader.object_id], game.state.cards[entrant.object_id]


def focused_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-combat-entry-keyword-lifecycles.sqlite3", ('scryfall-exact-lists.json', 'counter-replacement-cards.json', 'fixed-typed-event-trigger-cards.json', FIXTURE_PATH, *entry_fixtures(directory)))


class FixedCombatEntryKeywordLifecycleCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def test_heroentry_syntax_clause_mutations(self):
        record = minimal_card_record(
            name="First Marshal, Defender", oracle_id="834f0766-1f5f-4d11-a888-000000000100",
            mana_cost="{1}", mana_value=1.0, type_line="Creature — Soldier",
            oracle_text=LEADER_TEXT.replace("Captain America", "First Marshal"),
        )

        def admitted(text):
            ir = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.capabilities,
                                     capability_profile="commander_review")
            return ir.status == "exact" and any(n.lowerable and len(n.effects) == 4 for n in ir.faces[0].nodes)

        text = record.oracle_text
        self.assertTrue(admitted(text))
        first, second = text.split(". ", 1)
        for mutation in (first + ".", second, text + " " + second, text + " Draw a card.",
                         text.replace("another Hero", "another Soldier"), text.replace("another Hero", "a Hero"),
                         text.replace("you control", "an opponent controls"), text.replace("that Hero", "target Hero"),
                         text.replace("that Hero", "that creature"), text.replace("it gains", "it may gain"),
                         text.replace("vigilance and haste", "haste and vigilance"),
                         text.replace("end of turn", "your next turn"), text.replace("a +1/+1", "two +1/+1"),
                         text.replace("First Marshal", "Captain America")):
            with self.subTest(mutation=mutation):
                self.assertFalse(admitted(mutation))

    def test_heroentry_syntax_signature_guards(self):
        record = self.db.lookup(LEADER)
        self.assertEqual(("916cf34a-fd2c-47fe-bebb-f7b52b3dabed", LEADER_TEXT, "{R}{W}{U}",
                          "Legendary Creature — Human Soldier Hero", "3", "3", "normal"),
                         (record.oracle_id, record.oracle_text, record.mana_cost, record.type_line,
                          record.power, record.toughness, record.layout))
        ir = compile_oracle_card(record, capability_registry=self.capabilities, capability_profile="commander_review")
        node, = ir.faces[0].nodes
        self.assertTrue(node.exact and node.lowerable, ir.material_residuals)
        self.assertEqual(("front:n1", 0, 162, 1, "permanent.enter", "battlefield", None, None),
                         (node.node_id, node.span.start, node.span.end, node.span.line, node.event,
                          node.active_zone, node.cost, node.target_schema))
        self.assertEqual(["Vigilance", "Haste"], [e["keyword"] for e in node.effects[:2]])
        self.assertEqual(["$event.entry_object"] * 3 + ["$source.zone_object"], [e["card"] for e in node.effects])
        self.assertEqual([("place_counters", "+1/+1", 1)] * 2,
                         [(e["op"], e["counter"], e["amount"]) for e in node.effects[2:]])

    def test_fixed_combat_entry_keyword_contract_matrix(self):
        for name, template_id in EXPECTED_TEMPLATES.items():
            with self.subTest(name=name):
                ir = compile_oracle_card(
                    self.db.lookup(name),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                node = next(
                    node
                    for node in ir.faces[0].nodes
                    if node.template_id == template_id
                )
                self.assertTrue(node.exact)
                self.assertEqual("exact", ir.status)
                if name == "Generic Encore Adept":
                    self.assertEqual(
                        (
                            {
                                "op": "encore_tokens",
                                "source_zone": "$context.encore_source_zone",
                                "copy_snapshot": (
                                    "$context.encore_copy_snapshot"
                                ),
                                'copy_source_logical_object_id':'$context.encore_copy_source_logical_object_id',
                            },
                        ),
                        node.effects,
                    )

    def test_open_combat_entry_variants_remain_residual(self):
        base = self.db.lookup("Generic Ninjutsu Adept")
        cases = (
            ("Ninjutsu {X}{U}", ("Ninjutsu",)),
            ("Encore {B/P}", ("Encore",)),
            ("Blitz {X}{R}", ("Blitz",)),
            ("Myriad 2", ("Myriad",)),
            ("Sneak—Pay 2 life.", ("Sneak",)),
            ("Web-slinging {G/W}", ("Web-slinging",)),
        )
        for index, (oracle_text, keywords) in enumerate(cases, start=1):
            with self.subTest(oracle_text=oracle_text):
                record = replace(
                    base,
                    oracle_id=f"26000000-0000-4000-8000-000000001{index:03d}",
                    name=f"Unsupported combat entry {index}",
                    oracle_text=oracle_text,
                    keywords=keywords,
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_combat_entry_compiler_mutation_is_killed(self):
        record = self.db.lookup("Generic Myriad Adept")
        with patch(
            "quorune.compiler.casting_keyword_nodes.fixed_myriad_keyword_node",
            return_value=None,
        ):
            mutated = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertNotEqual("exact", mutated.status)
        self.assertTrue(mutated.material_residuals)

    def test_token_multiplier_oracle_grammar_has_strict_compiler_admission(self):
        record = token_multiplier_record(
            "If an effect would create one or more tokens under your "
            "control, it creates twice that many of those tokens instead.",
            1,
        )
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        token_node = ir.faces[0].nodes[0]
        self.assertTrue(token_node.exact)
        self.assertFalse(ir.material_residuals)
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        program = compile_best_available_card_program(
            self.db, record, semantic_registry=SemanticRegistry(),
            capability_registry=self.capabilities, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(
            program, capability_registry=self.capabilities, profile="commander_review",
        )
        self.assertTrue(binding["strict_capability_ready"], binding)

    def test_token_multiplier_oracle_grammar_remains_residual(self):
        ir = compile_oracle_card(
            token_multiplier_record(
                "If an effect would create one or more creature tokens under your "
                "control, it creates twice that many of those tokens instead.",
                2,
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertFalse(ir.faces[0].nodes[0].exact)
        self.assertTrue(ir.material_residuals)

    def test_token_multiplier_rejects_open_or_malformed_forms(self):
        unsupported = (
            "If an effect would create one or more tokens under your control, "
            "it creates three times that many of those tokens instead.",
            "If an effect would create one or more creature tokens under your "
            "control, it creates twice that many of those tokens instead.",
            "If an effect would create one or more tokens under an opponent's "
            "control, it creates twice that many of those tokens instead.",
        )
        for index, text in enumerate(unsupported):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    token_multiplier_record(text, index + 10),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertFalse(ir.faces[0].nodes[0].exact)
                self.assertTrue(ir.material_residuals)


    def test_henzie_blitz_requires_each_grant_authority_and_compiler_route(self):
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, CapabilityRegistry
        from quorune.semantic_runtime.battlefield_blitz import (
            BLITZ_GRANT_CAPABILITY,
            BLITZ_REDUCTION_CAPABILITY,
        )

        grant = "Each creature spell you cast with mana value 4 or greater has blitz."
        reduction = "Blitz costs you pay cost {1} less for each time you've cast your commander"
        source = token_multiplier_record(
            grant + " The blitz cost is equal to its mana cost.\n"
            + reduction + " from the command zone this game.",
            17387,
        )

        def compile_source(registry):
            return compile_oracle_card(
                source, capability_registry=registry, capability_profile="commander_review",
            )

        compiled = compile_source(self.capabilities)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        for capability, prefix in (
            (BLITZ_GRANT_CAPABILITY, grant),
            (BLITZ_REDUCTION_CAPABILITY, reduction),
        ):
            with self.subTest(capability=capability):
                raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
                declaration = next(row for row in raw["capabilities"] if row["id"] == capability)
                declaration.update(status="blocked", blockers=["Test withdraws this casting authority"])
                withdrawn = CapabilityRegistry(raw)
                withdrawn.mark_evidence_verified("0" * 64)
                result = compile_source(withdrawn)
                scope, = (node for node in result.faces[0].nodes if node.text.startswith(prefix))
                self.assertFalse(scope.exact)
                self.assertTrue(result.material_residuals)

        with patch("quorune.compiler.blitz_grant_templates.battlefield_blitz_handler", return_value=None):
            result = compile_source(self.capabilities)
        self.assertNotEqual("exact", result.status)
        self.assertTrue(result.material_residuals)

class FixedCombatEntryKeywordLifecycleRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        teardown_prepared_rules_cls(cls, rules_attr="prepared_rules_by_players", cleanup_temporary=True)

    def session(self, seed: int, *, players: int = 2):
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
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(
        self,
        engine,
        *,
        name: str,
        ref: str,
        seat: str = "A",
        zone: str = "hand",
        is_commander: bool = False,
    ) -> CardInstance:
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            is_commander=is_commander,
            commander_designation_id=(
                f"commander:{seat}:{ref}" if is_commander else None
            ),
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=[seat] if zone in {"hand", "library"} else list(engine.seats),
            revealed_to=[] if zone in {"hand", "library"} else list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
        )
        return card

    def add_token_quantity_multiplier(self, engine, *, ref: str) -> CardInstance:
        source = self.add_card(
            engine,
            name="Generic Token Quantity Multiplier",
            ref=ref,
            zone="battlefield",
        )
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        program = compile_best_available_card_program(
            self.db, self.db.by_oracle_id(source.oracle_id),
            semantic_registry=SemanticRegistry(), capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(
            program, capability_registry=self.capabilities, profile="commander_review",
        )
        self.assertTrue(binding["strict_capability_ready"], binding)
        return source

    @staticmethod
    def resolve_top(engine) -> None:
        clear_engine_priority(engine)
        engine._prepare_stack_resolution()

    def declare_attack(self, session, source: CardInstance, target: str = "B"):
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine._issue_attackers()
        result = scenario.accepted_action(self, session.act,
            "pilot:A", {"a": "attack", "atk": {source.ref: target}}
        )

    @staticmethod
    def prepare_main(session, seat: str = "A") -> None:
        engine = session.engine
        start_precombat_main(engine, seat)
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def cast_action(engine, card: CardInstance, seat: str = "A"):
        return next(
            action
            for action in engine._priority_action_hints(seat)["actions"]
            if action.get("action") == "cast" and action.get("card") == card.ref
        )

    @staticmethod
    def resolve_stack_with_passes(session) -> None:
        for _ in range(16):
            if not session.engine.state.stack:
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Combat-entry lifecycle stack did not resolve")

    def cast_blitz(
        self,
        *,
        seed: int,
        players: int = 2,
    ):
        session = self.session(seed, players=players)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Blitz Adept",
            ref=f"blitz-source-{seed}",
        )
        engine.state.players["A"].mana_pool.update({"C": 1, "R": 1})
        self.prepare_main(session)
        action = self.cast_action(engine, source)
        self.assertIn(
            "blitz", {option["id"] for option in action["cost_options"]}
        )
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "cost_option": "blitz",
                "pay": "auto",
            },
        )
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", source.zone)
        marker = source.annotations.get("fixed_blitz_designation")
        self.assertIsInstance(marker, dict)
        assert isinstance(marker, dict)
        self.assertIsInstance(marker.get("ability_semantic_key"), str, marker)
        self.assertEqual(1, len(engine.state.delayed_triggers))
        return session, source

    def activate_encore(
        self,
        *,
        seed: int,
        players: int = 3,
        is_commander: bool = False,
    ):
        session = self.session(seed, players=players)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Encore Adept",
            ref=f"encore-source-{seed}",
            zone="graveyard",
            is_commander=is_commander,
        )
        engine.state.players["A"].mana_pool.update({"B": 1, "C": 2})
        self.prepare_main(session)
        if (
            is_commander
            and engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "state.commander_zone"
        ):
            remained = scenario.accepted_action(self, session.act,
                "pilot:A",
                {"a": "choose", "choice": "remain"},
            )
            self.prepare_main(session)
        action_id = f"activate:{source.ref}:ab1"
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"][
            "legal"
        ]
        self.assertTrue(
            any(row["id"] == action_id for row in legal["actions"])
        )
        result = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": action_id, "pay": "auto"}
        )
        self.assertTrue(engine.state.stack)
        return session, source

    @staticmethod
    def remove_blitz_abilities(engine, source: CardInstance, *, suffix: str):
        return commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=f"fixture:remove-blitz-abilities:{suffix}",
                source_id=f"fixture:remove-blitz-abilities-source:{suffix}",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        source.object_id,
                        source.logical_object_id,
                    ),
                ),
            ),
        )

    @staticmethod
    def make_blitz_noncreature(engine, source: CardInstance):
        return commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:blitz-noncreature",
                source_id="fixture:blitz-noncreature-source",
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("set_types", ["Artifact"]),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        source.object_id,
                        source.logical_object_id,
                    ),
                ),
            ),
        )

    @staticmethod
    def begin_end_step(engine) -> None:
        items = collect_trigger_items(
            engine,
            "step.begin",
            {"phase": "ending", "step": "end_step", "player": "A"},
        )
        enqueue_trigger_batch(engine, items)
        engine._stabilize()

    @staticmethod
    def blitz_draw_items(engine):
        return [
            item for item in engine.state.stack if item.context.get("blitz") is True
        ]

    def test_heroentry_negative_boundary(self):
        for name, seat in (("Soldier Recruit", "A"), ("Hero Recruit", "B")):
            with self.subTest(name=name, seat=seat):
                game, leader, entrant = entry_game(self, name=name, seat=seat, players=4)
                self.assertFalse(game.state.stack or game.state.pending_trigger_batches)
                self.assertFalse(leader.counters or entrant.counters)
                self.assertTrue(ENTRY_ABILITIES.isdisjoint(game.engine._combat_keywords(entrant)))

    def test_heroentry_subtype_and_changeling(self):
        for name in ("Hero Banner", "Changing Recruit", "Veiled Hero"):
            with self.subTest(name=name):
                game, leader, entrant = entry_game(self, name=name)
                self.assertEqual(1, len(game.state.stack))
                self.resolve_stack_with_passes(game)
                self.assertEqual([{"+1/+1": 1}] * 2, [leader.counters, entrant.counters])
                self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))

    def test_heroentry_stack_interaction(self):
        game, leader, entrant = entry_game(self)
        trigger, = game.state.stack
        self.assertFalse(trigger.targets or trigger.context.get("target_groups"))
        self.assertEqual("priority", game.state.pending_decision.kind)
        game.engine._counter_stack_item(trigger.ref, reason="Counter trigger", countered_by="B")
        self.assertFalse(game.state.stack or leader.counters or entrant.counters)
        self.assertTrue(ENTRY_ABILITIES.isdisjoint(game.engine._combat_keywords(entrant)))

    def test_heroentry_copy_control(self):
        game, leader, entrant = entry_game(self)
        trigger, = game.state.stack
        copy = game.engine._copy_stack_item(controller="B", target=trigger, targets=(), target_groups={},
                                            reason="Copy an untargeted occurrence")
        self.assertEqual("B", copy.controller)
        self.assertEqual(trigger.context["card_object_identity"], copy.context["card_object_identity"])
        self.resolve_top(game.engine)
        self.assertEqual([{"+1/+1": 1}] * 2, [leader.counters, entrant.counters])
        self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))
        self.resolve_top(game.engine)
        self.assertEqual([{"+1/+1": 2}] * 2, [leader.counters, entrant.counters])

    def test_heroentry_controller_and_incarnation(self):
        game, leader, entrant = entry_game(self, players=4)
        game.engine.change_control(leader.object_id, "B")
        game.engine.change_control(entrant.object_id, "C")
        self.remove_blitz_abilities(game.engine, leader, suffix="leader")
        self.assertEqual("A", game.state.stack[-1].controller)
        self.resolve_top(game.engine)
        self.assertEqual([{"+1/+1": 1}] * 2, [leader.counters, entrant.counters])
        self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))

    def _depart_recipients(self, source_leaves, entrant_leaves):
        for mode in ("exile", "blink", "phase"):
            with self.subTest(mode=mode):
                game, leader, entrant = entry_game(self)
                for card, leaves in ((leader, source_leaves), (entrant, entrant_leaves)):
                    if not leaves:
                        continue
                    if mode == "phase":
                        card.phased_out = True
                    else:
                        original = card.logical_object_id
                        game.engine.move_card(card.object_id, "exile", reason="Respond to trigger")
                        if mode == "blink":
                            game.engine.move_card(card.object_id, "battlefield", controller="A", reason="Return")
                            self.assertNotEqual(original, card.logical_object_id)
                self.resolve_top(game.engine)
                self.assertEqual({} if source_leaves else {"+1/+1": 1}, leader.counters)
                self.assertEqual({} if entrant_leaves else {"+1/+1": 1}, entrant.counters)
                if entrant.zone == "battlefield" and not entrant.phased_out:
                    self.assertEqual(not entrant_leaves, ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))

    def test_heroentry_source_departure(self):
        self._depart_recipients(True, False)

    def test_heroentry_entrant_departure(self):
        self._depart_recipients(False, True)

    def test_heroentry_both_departed(self):
        self._depart_recipients(True, True)

    def test_heroentry_original_binding(self):
        game, leader, entrant = entry_game(self)
        replacement = self.add_card(game.engine, name="Hero Recruit", ref="same-name", zone="battlefield")
        game.engine.move_card(entrant.object_id, "exile", reason="Only original may receive effects")
        self.resolve_top(game.engine)
        self.assertEqual({"+1/+1": 1}, leader.counters)
        self.assertFalse(replacement.counters)
        self.assertTrue(ENTRY_ABILITIES.isdisjoint(game.engine._combat_keywords(replacement)))

    def test_heroentry_keyword_layers(self):
        game, _, entrant = entry_game(self)
        self.remove_blitz_abilities(game.engine, entrant, suffix="earlier")
        entrant.tapped = True
        self.resolve_top(game.engine)
        self.assertTrue(entrant.tapped)
        self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))
        self.remove_blitz_abilities(game.engine, entrant, suffix="later")
        self.assertTrue(ENTRY_ABILITIES.isdisjoint(game.engine._combat_keywords(entrant)))

    def test_heroentry_cleanup_and_blink(self):
        for blink in (True, False):
            game, leader, entrant = entry_game(self, name="Watchful Recruit")
            self.resolve_stack_with_passes(game)
            self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))
            if blink:
                original = entrant.logical_object_id
                game.engine.move_card(entrant.object_id, "exile", reason="End old incarnation")
                game.engine.move_card(entrant.object_id, "battlefield", controller="A", semantic_events=True,
                                      reason="New entry has a distinct trigger")
                self.assertNotEqual(original, entrant.logical_object_id)
                self.assertTrue(game.state.pending_trigger_batches or game.state.stack)
            else:
                expire_end_of_turn_continuous_effects(game.state)
            self.assertEqual({"vigilance"}, ENTRY_ABILITIES.intersection(game.engine._combat_keywords(entrant)))
            self.assertEqual({} if blink else {"+1/+1": 1}, entrant.counters)
            self.assertEqual({"+1/+1": 1}, leader.counters)

    def test_heroentry_attack_and_tap(self):
        game, _, attacker = entry_game(self)
        self.resolve_stack_with_passes(game)
        clear_engine_priority(game.engine)
        self.declare_attack(game, attacker)
        self.assertFalse(attacker.tapped)

        game, _, recruit = entry_game(self)
        def tap_actions():
            legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return [row for row in legal if row.get("source") == recruit.ref and row["action"] == "activate"]
        self.assertFalse(tap_actions())
        self.resolve_stack_with_passes(game)
        action, = tap_actions()
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(recruit.tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])

    def test_heroentry_cast_payment_and_timing(self):
        for commander, tax in ((False, 0), (True, 0), (True, 2)):
            with self.subTest(commander=commander, tax=tax):
                game = self.session(603843 + tax + commander)
                card = self.add_card(game.engine, name=LEADER, ref="leader",
                                     zone="command" if commander else "hand", is_commander=commander)
                player = game.state.players["A"]
                if tax:
                    player.commander_casts[card.oracle_id] = 1
                player.mana_pool.update({"R": 1, "U": 1, "W": 1, "C": tax})
                self.prepare_main(game)
                action, options = self.henzie_cast_options(game, card)
                expected = {"R": 1, "U": 1, "W": 1}
                if tax:
                    expected["GENERIC"] = tax
                self.assertEqual(expected, options["normal"])
                command = {"action_id": action["id"], "pay": "auto"}
                scenario.rejected_action(self, game.act, "pilot:B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(0, sum(player.mana_pool.values()))
                scenario.rejected_action(self, game.act, "pilot:A", command)
                if commander and not tax:
                    game.engine._counter_stack_item(game.state.stack[-1].ref, reason="Counter spell", countered_by="B")
                    self.assertNotEqual("battlefield", card.zone)
                else:
                    self.resolve_stack_with_passes(game)
                    self.assertEqual("battlefield", card.zone)
                    self.assertFalse(card.counters or game.state.stack)
        for mana in ({"R": 1, "W": 1}, {"R": 1, "W": 1, "C": 1}):
            game = self.session(603848)
            card = self.add_card(game.engine, name=LEADER, ref="leader")
            game.state.players["A"].mana_pool.update(mana)
            self.prepare_main(game)
            before = authoritative_state_hash(game.state)
            scenario.rejected_action(self, game.act, "pilot:A", {"action_id": f"cast:{card.ref}", "pay": "auto"})
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_heroentry_duplicate_sources(self):
        game, leader, entrant = entry_game(self, observers=(("A", "Hero Mentor"),))
        decision = game.state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        ids = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(2, len(ids))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "order": ids[::-1]})
        self.assertEqual({leader.object_id, "fixture:observer-0"}, {i.source_object_id for i in game.state.stack})
        self.resolve_stack_with_passes(game)
        self.assertEqual({"+1/+1": 2}, entrant.counters)
        for card in (leader, game.state.cards["fixture:observer-0"]):
            self.assertEqual({"+1/+1": 1}, card.counters)

    def test_heroentry_simultaneous_and_apnap(self):
        game = self.session(603849, players=4)
        engine = game.engine
        engine.state.active_player = "A"
        sources = [self.add_card(engine, name=LEADER, ref=f"leader-{seat}", seat=seat) for seat in "AB"]
        entrants = [self.add_card(engine, name="Hero Recruit", ref=f"hero-{seat}", seat=seat) for seat in "AB"]
        engine._move_cards_simultaneously([(card.object_id, "battlefield") for card in (*entrants, *sources)],
                                          reason="Simultaneous controlled arrivals")
        engine._stabilize()
        self.assertEqual(["A", "B"], [i.controller for i in game.state.stack])
        self.assertEqual([e.logical_object_id for e in entrants], [i.context["card_object_identity"]
                                                                  for i in game.state.stack])
        self.resolve_top(engine)
        self.assertFalse(entrants[0].counters or sources[0].counters)
        self.assertEqual({"+1/+1": 1}, entrants[1].counters)
        self.resolve_top(engine)
        self.assertEqual([{"+1/+1": 1}] * 4, [c.counters for c in (*sources, *entrants)])

    def test_heroentry_extra_turn(self):
        game, _, entrant = entry_game(self)
        self.resolve_stack_with_passes(game)
        engine = game.engine
        engine.schedule_extra_turn("A", source="fixture")
        self.assertTrue(ENTRY_ABILITIES <= set(engine._combat_keywords(entrant)))
        original = game.state.turn_sequence
        engine._end_turn_now(actor="A", reason="Proceed to extra turn")
        self.assertGreater(game.state.turn_sequence, original)
        self.assertEqual("A", game.state.active_player)
        self.assertTrue(ENTRY_ABILITIES.isdisjoint(engine._combat_keywords(entrant)))
        self.assertEqual({"+1/+1": 1}, entrant.counters)

    def test_heroentry_forged_occurrences(self):
        game, leader, entrant = entry_game(self)
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        from quorune.rules.counter_placement_capability_shapes import entrant_source_runtime_dependencies
        for field, value in (("card", leader.ref), ("source", entrant.ref), ("player", "B"),
                             ("event", "creature.enter"), ("counter", "shield"), ("paid_x", 2),
                             ("keyword", "Flying"), ("targets", [leader.ref])):
            with self.subTest(field=field):
                before = authoritative_state_hash(game.state)
                forged = ({**program.effects[0], field: value}, *program.effects[1:])
                with self.assertRaises(ValueError):
                    entrant_source_runtime_dependencies(replace(program, effects=forged))
                scenario.rejected_action(self, game.act, "pilot:A", {"action_id": "choose", field: value})
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_heroentry_privacy_rollback_replay(self):
        game, leader, entrant = entry_game(self, players=4)
        private = next(c for c in game.state.cards.values() if c.zone == "hand" and c.owner == "B")
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:D", {"action_id": "pass"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trigger"
            game.save(path)
            loaded = CommanderSession.load(self.db, path)
        self.assertEqual(before, authoritative_state_hash(loaded.state))
        for session in (game, loaded):
            self.resolve_stack_with_passes(session)
            for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                packet = json.dumps(session.packet(principal, full=True))
                self.assertNotIn(private.object_id, packet)
                self.assertIn(leader.ref, packet)
                self.assertIn(entrant.ref, packet)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        replay = assert_saved_fixture_replay(self, game, "hero-entry")
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])

    def test_heroentry_dependency_withdrawal(self):
        from quorune.rules.counter_placement_capability_shapes import (
            ENTRANT_REWARD_MECHANICS, fixed_counter_placement_node_capabilities,
        )

        record = self.db.lookup(LEADER)

        def compile_for(registry, profile="commander_review"):
            return compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
        node, = compile_for(self.capabilities).faces[0].nodes
        self.assertNotEqual("exact", compile_for(None).status)
        with self.assertRaisesRegex(ValueError, "Unknown capability profile"):
            compile_for(self.capabilities, "unsupported")
        for mechanic in ENTRANT_REWARD_MECHANICS:
            self.assertFalse(fixed_counter_placement_node_capabilities(
                effects=node.effects, target_schema=None, mechanic_ids=set(node.mechanics) - {mechanic},
            ))
        for capability in node.capability_dependencies:
            with self.subTest(capability=capability):
                closure = self.capabilities.closure

                def withdraw(requested, *, profile):
                    return closure((*requested, "missing." + capability) if capability in requested else requested,
                                   profile=profile)
                with patch.object(self.capabilities, "closure", withdraw):
                    self.assertNotEqual("exact", compile_for(self.capabilities).status)

    def test_heroentry_positive_resolution(self):
        game, leader, entrant = entry_game(self)
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", "A", leader.object_id, entrant.logical_object_id),
                         (trigger.kind, trigger.controller, trigger.source_object_id, trigger.context["card_object_identity"]))
        self.assertFalse(trigger.targets)
        self.assertFalse(leader.counters or entrant.counters)
        self.assertTrue(ENTRY_ABILITIES.isdisjoint(game.engine._combat_keywords(entrant)))
        self.resolve_stack_with_passes(game)
        self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))
        self.assertTrue(ENTRY_ABILITIES.isdisjoint(game.engine._combat_keywords(leader)))
        from quorune.continuous_effect_state import active_resolution_effects

        effects = active_resolution_effects(game.state, entrant)
        self.assertEqual(2, len(effects))
        for effect in effects:
            self.assertEqual((ContinuousEffectOrigin.RESOLUTION, Layer.ABILITY, "6",
                              ContinuousEffectDuration.UNTIL_END_OF_TURN, leader.object_id),
                             (effect.origin, effect.layer, effect.sublayer, effect.duration, effect.source_id))
            self.assertEqual((ContinuousObjectIdentity(entrant.object_id, entrant.logical_object_id),),
                             effect.locked_objects)
        for card, size in ((leader, 4), (entrant, 3)):
            self.assertEqual({"+1/+1": 1}, card.counters)
            self.assertEqual((size, size), tuple(game.engine._numeric_stat(card.object_id, k)
                                                 for k in ("power", "toughness")))

    def test_silver_fur_ninjutsu_reduction_is_one_exact_static_cost_scope(self):
        from dataclasses import replace
        from quorune.activation_cost_modifiers import ACTIVATION_GENERIC_COST_CAPABILITY, FixedActivationCostModifierSpec
        from quorune.rules.capabilities import CapabilityRegistry

        row = self.db.lookup("Silver-Fur Master", fuzzy=False)
        compiled = compile_oracle_card(row, capability_registry=self.capabilities, capability_profile="commander_review")
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        clause, = (node for face in compiled.faces for node in face.nodes if "less to activate" in node.text)
        self.assertEqual("static_ability", clause.kind)
        descriptor, = clause.handlers
        spec = FixedActivationCostModifierSpec.from_dict(descriptor["modifier"])
        self.assertEqual(("ninjutsu", "source_controller", -1),
                         (spec.ability_scope, spec.controller_relation, spec.generic_adjustment))
        for updates in ({"controller_relation":"any"}, {"minimum_mana":1}, {"generic_adjustment":1}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                FixedActivationCostModifierSpec.from_dict({**spec.to_dict(), **updates})
        raw = read_capability_registry_document(ROOT/"quorune/rules/capability-registry.json")
        next(entry for entry in raw["capabilities"] if entry["id"] == ACTIVATION_GENERIC_COST_CAPABILITY).update(
            status="blocked", blockers=["Flat activation-price authority withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified("0" * 64)
        got = compile_oracle_card(row, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertNotEqual("exact", got.status)
        for quoted in ("more to activate.", "less to activate unless they're mana abilities."):
            edited = replace(row, oracle_text=row.oracle_text.replace("less to activate.",quoted),
                faces=tuple({**face,"oracle_text":face["oracle_text"].replace("less to activate.",quoted)}
                            for face in row.faces))
            self.assertNotEqual("exact",compile_oracle_card(edited, capability_registry=self.capabilities,
                capability_profile="commander_review").status)

    def _silver_fur_price_scenario(self, seed, *, lord_seat="A"):
        session = self.session(seed)
        engine = session.engine
        lord = self.add_card(engine, name="Silver-Fur Master", ref="silver-price-source",
                             seat=lord_seat, zone="battlefield")
        ninja = self.add_card(engine, name="Ninja of the Deep Hours", ref="silver-price-ninja")
        attacker = self.add_card(engine, name="Changeling Outcast", ref="silver-eligible-attacker",
                                 zone="battlefield")
        farmland = self.add_card(engine, name="Irrigated Farmland", ref="silver-offscope-cycling")
        shock = self.add_card(engine, name="Shock", ref="silver-remove-lord", seat="B")
        attacker.attacking = "B"
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers_declared=True, blockers_declared=True, had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            attack_target_context={attacker.object_id: {
                "target":"B", "kind":"player", "defending_player":"B",
            }},
            defending_players=["B"],
        )
        engine.state.players["A"].mana_pool["U"] = 1
        engine.state.players["B"].mana_pool["R"] = 1
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        return session, lord, ninja, attacker, farmland, shock

    def _silver_fur_offer_ids(self, session):
        decision = session.packet("pilot:A",full=True)["decision"]
        return {entry["id"] for entry in decision["ctx"]["legal"]["actions"]}

    def _assert_silver_fur_exact_replay(self, session):
        result = assert_saved_fixture_replay(self, session, "silver-fur-price-proof")
        self.assertEqual(authoritative_state_hash(session.state), result["final_state_hash"])

    def test_actual_silver_fur_price_current_controller_and_ninjutsu_entry_replay(self):
        session, lord, ninja, attacker, farmland, _ = self._silver_fur_price_scenario(260049)
        self.assertEqual(2, session.engine._numeric_stat(lord.object_id,"power"))
        self.assertEqual(2, session.engine._numeric_stat(attacker.object_id,"power"))
        ninja_action = f"activate:{ninja.ref}:ab1"
        cycling, = (ability for ability in session.engine._activated_abilities(farmland)
                    if ability.zones == ("hand",))
        offers = self._silver_fur_offer_ids(session)
        self.assertIn(ninja_action,offers)
        self.assertNotIn(f"activate:{farmland.ref}:{cycling.ability_id}",offers)
        self.assertNotIn(json.dumps(ninja.ref), json.dumps(session.packet("pilot:B",full=True)["state"]))
        before = authoritative_state_hash(session.state)
        command = {"action_id":ninja_action,"cost_objects":[attacker.ref],"pay":"auto"}
        self.assertFalse(session.act("pilot:B",command).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        activated = scenario.accepted_action(self, session.act, "pilot:A",command)
        self.assertEqual("hand", session.state.cards[attacker.object_id].zone)
        self.assertEqual("hand", session.state.cards[ninja.object_id].zone)
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        self.resolve_stack_with_passes(session)
        entered = session.state.cards[ninja.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertTrue(entered.tapped)
        self.assertEqual("B",entered.attacking)
        self._assert_silver_fur_exact_replay(session)

    def test_actual_silver_fur_price_rejects_opponent_source_and_rechecks_departure(self):
        opponent, _, ninja, _, _, _ = self._silver_fur_price_scenario(260050,lord_seat="B")
        self.assertNotIn(f"activate:{ninja.ref}:ab1", self._silver_fur_offer_ids(opponent))
        self._assert_silver_fur_exact_replay(opponent)
        session, lord, ninja, attacker, _, shock = self._silver_fur_price_scenario(260051)
        ninja_action = f"activate:{ninja.ref}:ab1"
        self.assertIn(ninja_action,self._silver_fur_offer_ids(session))
        for seat,command in (("A",{"action_id":"pass"}),
                             ("B",{"action_id":f"cast:{shock.ref}","targets":[lord.ref],"pay":"auto"})):
            accepted = scenario.accepted_action(self, session.act, f"pilot:{seat}",command)
        self.resolve_stack_with_passes(session)
        self.assertEqual("graveyard",session.state.cards[lord.object_id].zone)
        self.assertNotIn(ninja_action,self._silver_fur_offer_ids(session))
        before = authoritative_state_hash(session.state)
        stale = session.act("pilot:A",{"action_id":ninja_action,"cost_objects":[attacker.ref],"pay":"auto"})
        self.assertFalse(stale.ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        self._assert_silver_fur_exact_replay(session)

    def test_silver_fur_missing_price_selector_is_detected_on_a_native_offer(self):
        from unittest.mock import patch
        import quorune.rules.activation.cost_modifiers as owner

        original = owner.activation_matches_cost_scope
        def missing(host,source,ability,scope):
            return scope != "ninjutsu" and original(host,source,ability,scope)

        with patch.object(owner,"activation_matches_cost_scope",side_effect=missing):
            session, _, ninja, _, _, _ = self._silver_fur_price_scenario(260052)
            self.assertNotIn(f"activate:{ninja.ref}:ab1",self._silver_fur_offer_ids(session))

    def test_ninjutsu_offer_and_same_recipient_entry(self):
        session = self.session(260001)
        engine = session.engine
        ninja = self.add_card(
            engine,
            name="Generic Ninjutsu Adept",
            ref="ninjutsu-source",
        )
        attacker = self.add_card(
            engine,
            name="Generic Returning Attacker",
            ref="ninjutsu-returning-attacker",
            zone="battlefield",
        )
        attacker.attacking = "B"
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            attack_target_context={
                attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
        )
        engine.state.players["A"].mana_pool["U"] = 1
        engine.state.players["A"].mana_pool["C"] = 1
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()

        action_id = f"activate:{ninja.ref}:ab1"
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]
        action = next(row for row in legal["actions"] if row["id"] == action_id)
        self.assertIn(
            attacker.ref,
            action["cost_summary"]["choose_cost"][0]["legal_refs"],
        )

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action_id,
                "cost_objects": [attacker.ref],
                "pay": "auto",
            },
        )
        self.assertEqual("hand", attacker.zone)
        self.assertEqual("hand", ninja.zone)
        self.assertEqual(set(engine.seats), set(ninja.revealed_to))
        for _ in range(8):
            if ninja.zone == "battlefield":
                break
            principal = session.pending_principals()[0]
            passed = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.assertEqual("battlefield", ninja.zone)
        self.assertTrue(ninja.tapped)
        self.assertEqual("B", ninja.attacking)

    def test_ninjutsu_reveal_counter_commander_and_unblocked_boundaries(self):
        session = self.session(260007)
        engine = session.engine
        ninja = self.add_card(
            engine,
            name="Generic Ninjutsu Adept",
            ref="countered-ninjutsu",
        )
        attacker = self.add_card(
            engine,
            name="Generic Returning Attacker",
            ref="countered-ninjutsu-return",
            zone="battlefield",
        )
        attacker.attacking = "B"
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            attack_target_context={
                attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
        )
        engine.state.players["A"].mana_pool.update({"C": 1, "U": 1})
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"activate:{ninja.ref}:ab1",
                "cost_objects": [attacker.ref],
                "pay": "auto",
            },
        )
        self.assertEqual(set(engine.seats), set(ninja.revealed_to))
        engine._counter_stack_item(
            engine.state.stack[-1].ref,
            reason="Ninjutsu counter witness",
            countered_by="B",
        )
        self.assertEqual("hand", ninja.zone)
        self.assertEqual([], ninja.revealed_to)

        commander_session = self.session(260008)
        commander_engine = commander_session.engine
        commander = self.add_card(
            commander_engine,
            name="Generic Commander Ninjutsu Adept",
            ref="commander-ninjutsu",
            zone="command",
            is_commander=True,
        )
        commander_attacker = self.add_card(
            commander_engine,
            name="Generic Returning Attacker",
            ref="commander-ninjutsu-return",
            zone="battlefield",
        )
        commander_attacker.attacking = "B"
        commander_engine.state.active_player = "A"
        commander_engine.state.started = True
        commander_engine.state.phase = "combat"
        commander_engine.state.step = "declare_blockers"
        commander_engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={commander_attacker.object_id: "B"},
            attack_target_context={
                commander_attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
        )
        commander_engine.state.players["A"].mana_pool.update(
            {"U": 1, "B": 1}
        )
        commander_engine.permissions.invalidate_current()
        commander_engine._grant_priority("A")
        commander_engine.pump()
        command_action = f"activate:{commander.ref}:ab1"
        legal = commander_session.packet("pilot:A", full=True)["decision"][
            "ctx"
        ]["legal"]
        self.assertTrue(
            any(row["id"] == command_action for row in legal["actions"])
        )
        result = scenario.accepted_action(self, commander_session.act,
            "pilot:A",
            {
                "action_id": command_action,
                "cost_objects": [commander_attacker.ref],
                "pay": "auto",
            },
        )
        self.resolve_stack_with_passes(commander_session)
        self.assertEqual("battlefield", commander.zone)
        self.assertEqual("B", commander.attacking)

        blocked_session = self.session(260009)
        blocked_engine = blocked_session.engine
        blocked_ninja = self.add_card(
            blocked_engine,
            name="Generic Ninjutsu Adept",
            ref="blocked-ninjutsu",
        )
        blocked_attacker = self.add_card(
            blocked_engine,
            name="Generic Returning Attacker",
            ref="blocked-return",
            zone="battlefield",
        )
        blocker = self.add_card(
            blocked_engine,
            name="Generic Returning Attacker",
            ref="ninjutsu-blocker",
            seat="B",
            zone="battlefield",
        )
        blocked_attacker.attacking = "B"
        blocker.blocking = blocked_attacker.object_id
        blocked_engine.state.active_player = "A"
        blocked_engine.state.started = True
        blocked_engine.state.phase = "combat"
        blocked_engine.state.step = "declare_blockers"
        blocked_engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={blocked_attacker.object_id: "B"},
            attack_target_context={
                blocked_attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
            blockers={blocked_attacker.object_id: [blocker.object_id]},
        )
        blocked_engine.state.players["A"].mana_pool.update({"C": 1, "U": 1})
        blocked_engine.permissions.invalidate_current()
        blocked_engine._grant_priority("A")
        blocked_engine.pump()
        blocked_legal = blocked_session.packet("pilot:A", full=True)[
            "decision"
        ]["ctx"]["legal"]
        self.assertFalse(
            any(
                row["id"] == f"activate:{blocked_ninja.ref}:ab1"
                for row in blocked_legal["actions"]
            )
        )

    def test_encore_exiles_source_and_creates_one_haste_copy_per_opponent(self):
        session = self.session(260002, players=3)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Encore Adept",
            ref="encore-source",
            zone="graveyard",
        )
        start_precombat_main(engine)
        engine.state.players["A"].mana_pool["B"] = 1
        engine.state.players["A"].mana_pool["C"] = 2
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()

        action_id = f"activate:{source.ref}:ab1"
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]
        self.assertTrue(any(row["id"] == action_id for row in legal["actions"]))
        result = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": action_id, "pay": "auto"}
        )
        self.assertEqual("exile", source.zone)

        for _ in range(10):
            copies = [
                card
                for card in engine.state.cards.values()
                if card.zone == "battlefield"
                and card.is_token
                and card.oracle_id == source.oracle_id
            ]
            if len(copies) == 2:
                break
            principal = session.pending_principals()[0]
            passed = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.assertEqual(2, len(copies))
        self.assertTrue(all("Haste" in card.temporary_keywords for card in copies))
        self.assertEqual(
            {"B", "C"},
            {
                card.annotations["encore_attack_if_able"]["opponent"]
                for card in copies
            },
        )
        self.assertEqual(1, len(engine.state.delayed_triggers))

    def test_encore_uses_exiled_lki_after_source_departure_and_reentry(self):
        for seed, reenter in ((260033, False), (260034, True)):
            with self.subTest(reenter=reenter):
                session, source = self.activate_encore(
                    seed=seed,
                    players=3,
                )
                engine = session.engine
                self.assertEqual("exile", source.zone)
                exiled_identity = source.logical_object_id
                original_name = source.printed_name
                engine.move_card(
                    source.object_id,
                    "hand",
                    reason="Encore source lifetime witness",
                    semantic_events=True,
                )
                if reenter:
                    engine.move_card(
                        source.object_id,
                        "exile",
                        reason="Encore new-incarnation witness",
                        semantic_events=True,
                    )
                    self.assertNotEqual(
                        exiled_identity,
                        source.logical_object_id,
                    )
                    source.printed_name = "New Encore Incarnation"
                self.resolve_stack_with_passes(session)
                copies = [
                    card
                    for card in engine.state.cards.values()
                    if card.zone == "battlefield"
                    and card.is_token
                    and card.oracle_id == source.oracle_id
                ]
                self.assertEqual(2, len(copies))
                self.assertEqual(
                    {original_name},
                    {card.printed_name for card in copies},
                )

        current_session, current_source = self.activate_encore(
            seed=260036,
            players=3,
        )
        current_engine = current_session.engine
        item=current_engine.state.stack[-1]
        from quorune.target_source import TARGETING_SOURCE_CONTEXT,TargetingSourceBinding,stack_targeting_source
        acting_source=TargetingSourceBinding.from_dict(item.context[TARGETING_SOURCE_CONTEXT])
        self.assertEqual(acting_source.logical_object_id,item.context['source_logical_object_id'])
        self.assertNotEqual(acting_source.logical_object_id,current_source.logical_object_id)
        self.assertEqual(current_source.logical_object_id,item.context['encore_copy_source_logical_object_id'])
        self.assertIn('creature',stack_targeting_source(current_engine,item).card_types)
        current_source.annotations["copy_overrides"] = {
            "power": "7",
            "toughness": "7",
        }
        self.resolve_stack_with_passes(current_session)
        current_copies = [
            card
            for card in current_engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == current_source.oracle_id
        ]
        self.assertEqual(2, len(current_copies))
        self.assertEqual(
            {"7"},
            {
                str(current_engine._effective_card_data(card).get("power"))
                for card in current_copies
            },
        )

    def test_encore_countered_commander_and_legacy_effect_payload(self):
        countered_session, countered_source = self.activate_encore(
            seed=260037,
            players=3,
        )
        countered_engine = countered_session.engine
        countered_engine._counter_stack_item(
            countered_engine.state.stack[-1].ref,
            reason="Encore countered activation witness",
        )
        countered_engine._stabilize()
        self.assertEqual("exile", countered_source.zone)
        self.assertFalse(
            any(
                card.is_token and card.oracle_id == countered_source.oracle_id
                for card in countered_engine.state.cards.values()
            )
        )
        self.assertFalse(countered_engine.state.delayed_triggers)

        commander_session, commander = self.activate_encore(
            seed=260038,
            players=3,
            is_commander=True,
        )
        commander_engine = commander_session.engine
        self.assertIsNotNone(commander_engine.state.pending_decision)
        self.assertEqual(
            "state.commander_zone",
            commander_engine.state.pending_decision.kind,
        )
        replaced = scenario.accepted_action(self, commander_session.act,
            "pilot:A",
            {"a": "choose", "choice": "command"},
        )
        self.assertEqual("command", commander.zone)
        commander_session.initial_checkpoint = checkpoint_envelope(
            commander_engine.state
        )
        commander_session.commands.clear()
        commander_session.decisions.clear()
        self.resolve_stack_with_passes(commander_session)
        commander_copies = [
            card
            for card in commander_engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == commander.oracle_id
        ]
        self.assertEqual(2, len(commander_copies))
        commander_hash = authoritative_state_hash(commander_engine.state)
        replay = assert_saved_fixture_replay(self, commander_session, "encore-commander-replay")
        self.assertEqual(commander_hash, replay["final_state_hash"])

        compatibility_session = self.session(260039, players=3)
        compatibility_engine = compatibility_session.engine
        compatibility_source = self.add_card(
            compatibility_engine,
            name="Generic Encore Adept",
            ref="encore-legacy-source",
            zone="exile",
        )
        handler = EncoreTokensEffectHandler()
        compatibility_plan = handler.lower(
            {"op": "encore_tokens"},
            ReadOnlyHandlerContext.from_sequences(
                actor="A",
                default_reason="Legacy Encore effect payload",
                seats=compatibility_engine.seats,
                active_seats=compatibility_engine.active_seats,
                apnap_order=compatibility_engine.apnap_order(),
                source=SemanticSourceContext(
                    stack_ref="S-legacy-encore-effect",
                    object_id=compatibility_source.object_id,
                    logical_object_id=compatibility_source.logical_object_id,
                    card_ref=compatibility_source.ref,
                ),
            ),
        )
        compatibility_refs = resolve_encore_tokens(
            compatibility_engine,
            compatibility_plan.intents[0],
        )
        self.assertEqual(2, len(compatibility_refs))
        self.assertEqual(
            1,
            len(compatibility_engine.state.delayed_triggers),
        )

    def test_pre_v220_encore_record_is_explicitly_incompatible(self):
        record_dir = (
            ROOT
            / "tests"
            / "fixtures"
            / "records"
            / "encore-v219-5a712f54"
        )
        commands = [
            json.loads(line)
            for line in (record_dir / "commands.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        provenance = json.loads(
            (record_dir / "provenance.json").read_text(encoding="utf-8")
        )
        self.assertEqual("oracle-ir-v219", provenance["compiler_version"])
        self.assertEqual(
            "explicit_runtime_trust_incompatibility",
            provenance["current_runtime_disposition"],
        )
        historical_order = next(
            command
            for command in commands
            if command["action"] == "order"
        )
        self.assertEqual(
            provenance["historical_cleanup_trigger_refs"],
            historical_order["payload"]["triggers"],
        )

        with self.assertRaisesRegex(
            ValueError,
            "Runtime trust provenance mismatch",
        ):
            replay_record(record_dir, self.db, verify=True)

    def test_encore_group_creation_cleanup_and_replay_are_single_events(self):
        session = self.session(260035, players=3)
        engine = session.engine
        observer = self.add_card(
            engine,
            name="Generic Token Entry Life Trigger Fixture",
            ref="encore-group-observer",
            zone="battlefield",
        )
        self.assertEqual("battlefield", observer.zone)
        for index in range(2):
            self.add_token_quantity_multiplier(
                engine,
                ref=f"encore-group-multiplier-{index}",
            )
        source = self.add_card(
            engine,
            name="Generic Encore Adept",
            ref="encore-group-source",
            zone="graveyard",
        )
        engine.state.players["A"].mana_pool.update({"B": 1, "C": 2})
        self.prepare_main(session)
        action_id = f"activate:{source.ref}:ab1"
        activated = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": action_id, "pay": "auto"}
        )
        for _ in range(12):
            decision = engine.state.pending_decision
            if decision is not None and decision.kind == "replacement.order":
                break
            passed = scenario.accepted_action(self, session.act,
                session.pending_principals()[0],
                {"action_id": "pass"},
            )
        self.assertIsNotNone(engine.state.pending_decision)
        self.assertEqual(
            "replacement.order",
            engine.state.pending_decision.kind,
        )
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:A"))
        self.assertIsNone(projector._decision("pilot:B"))
        self.assertIsNone(projector._decision("pilot:C"))
        self.assertFalse(
            any(
                card.is_token and card.oracle_id == source.oracle_id
                for card in engine.state.cards.values()
            )
        )
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        option = engine.state.pending_decision.payload_by_actor["A"][
            "options"
        ][0]["id"]
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "choices": {"replacement": option}},
        )
        self.resolve_stack_with_passes(session)
        copies = [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == source.oracle_id
        ]
        self.assertEqual(8, len(copies))
        self.assertEqual(1, len({card.zone_timestamp for card in copies}))
        self.assertEqual(
            {"B": 4, "C": 4},
            {
                opponent: sum(
                    card.annotations["encore_attack_if_able"]["opponent"]
                    == opponent
                    for card in copies
                )
                for opponent in ("B", "C")
            },
        )
        self.assertEqual(41, engine.state.players["A"].life)
        self.assertEqual(39, engine.state.players["B"].life)
        self.assertEqual(39, engine.state.players["C"].life)
        token_events = [
            event
            for event in engine.state.events
            if event.code == "token.create"
            and any(
                ref == card.ref
                for ref in event.details["objects"]
                for card in copies
            )
        ]
        self.assertEqual(1, len(token_events))
        self.assertEqual(1, len(engine.state.delayed_triggers))
        creation_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "encore-group-creation-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(creation_hash, replay["final_state_hash"])

        stolen = copies[0]
        engine.change_control(
            stolen.object_id,
            "B",
            reason="Encore cleanup controller witness",
        )
        self.begin_end_step(engine)
        self.assertEqual(1, len(engine.state.stack))
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", stolen.zone)
        self.assertEqual("B", stolen.controller)
        self.assertTrue(
            all(card.zone == "outside" for card in copies[1:])
        )
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "encore-group-cleanup-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_encore_cleanup_is_one_simultaneous_sacrifice_event(self):
        session, source = self.activate_encore(
            seed=260040,
            players=3,
        )
        engine = session.engine
        self.resolve_stack_with_passes(session)
        observer = self.add_card(
            engine,
            name="Generic Death Threshold Draw Fixture",
            ref="encore-simultaneous-death-observer",
            zone="battlefield",
        )
        copies = tuple(
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == source.oracle_id
        )
        self.assertEqual(2, len(copies))
        expected_departures = {
            card.logical_object_id for card in copies
        }
        engine.state.turn_history.events.clear()
        library_before = len(engine.state.players["A"].zones["library"])

        self.begin_end_step(engine)
        self.assertEqual(1, len(engine.state.stack))
        self.resolve_top(engine)

        trigger_items = [
            item
            for item in (
                *engine.state.stack,
                *(
                    pending
                    for batch in engine.state.pending_trigger_batches
                    for pending in batch.items
                ),
            )
            if item.source_object_id == observer.object_id
            and (
                item.context
                if hasattr(item, "context")
                else item.event_facts
            ).get("event")
            == "creature.dies"
        ]
        self.assertEqual(2, len(trigger_items))
        self.assertEqual(
            expected_departures,
            {
                (
                    item.context
                    if hasattr(item, "context")
                    else item.event_facts
                )["card_object_identity"]
                for item in trigger_items
            },
        )
        self.assertTrue(all(card.zone == "outside" for card in copies))
        self.assertEqual(
            2,
            sum(
                event.kind == "creature_died" and event.actor == "A"
                for event in engine.state.turn_history.events
            ),
        )

        if (
            engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "trigger.order"
        ):
            ordered = scenario.accepted_action(self, session.act,
                "pilot:A",
                {
                    "action_id": "order",
                    "triggers": [item.ref for item in trigger_items],
                },
            )
        for _ in range(2):
            self.resolve_top(engine)
        self.assertEqual(
            library_before - 2,
            len(engine.state.players["A"].zones["library"]),
        )

    def test_encore_cleanup_filters_each_recorded_incarnation_as_one_group(self):
        session, source = self.activate_encore(
            seed=260041,
            players=4,
        )
        engine = session.engine
        self.add_token_quantity_multiplier(
            engine,
            ref="encore-cleanup-filter-multiplier",
        )
        self.resolve_stack_with_passes(session)
        copies = tuple(
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == source.oracle_id
        )
        self.assertEqual(6, len(copies))
        cleanup = dict(
            engine.state.delayed_triggers[0]
            .stack_template["context"]["dynamic_effects"][0]
        )
        malformed = json.loads(json.dumps(cleanup))
        malformed["cards"][0]["expected_zone_change_counter"] = True
        before_malformed = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine.apply_effect(malformed, actor="A")
        self.assertEqual(
            before_malformed,
            authoritative_state_hash(engine.state),
        )

        stolen, departed, reentered, phased, *eligible = copies
        engine.change_control(
            stolen.object_id,
            "B",
            reason="Encore grouped cleanup stolen witness",
        )
        engine.move_card(
            departed.object_id,
            "graveyard",
            reason="Encore grouped cleanup departed witness",
        )
        engine.move_card(
            reentered.object_id,
            "graveyard",
            reason="Encore grouped cleanup reentry witness",
        )
        engine._remove_from_zone(reentered)
        engine._reset_zone_change(reentered, "battlefield")
        reentered.zone = "battlefield"
        reentered.controller = "A"
        engine.state.players["A"].zones["battlefield"].append(
            reentered.object_id
        )
        phased.phased_out = True

        moved = engine.apply_effect(cleanup, actor="A")

        self.assertEqual(
            {card.ref for card in eligible},
            set(moved),
        )
        self.assertEqual("B", stolen.controller)
        self.assertEqual("battlefield", stolen.zone)
        self.assertEqual("graveyard", departed.zone)
        self.assertEqual("battlefield", reentered.zone)
        self.assertEqual("battlefield", phased.zone)
        self.assertTrue(phased.phased_out)
        self.assertTrue(all(card.zone == "graveyard" for card in eligible))
        self.assertEqual(1, len({card.zone_timestamp for card in eligible}))
        engine._stabilize()
        self.assertTrue(all(card.zone == "outside" for card in eligible))

    def test_encore_group_cleanup_replacement_choice_resumes_atomically(self):
        session = self.session(260042, players=4)
        engine = session.engine
        voidwalker = self.add_card(
            engine,
            name="Dauthi Voidwalker",
            ref="encore-cleanup-voidwalker",
            seat="B",
            zone="battlefield",
        )
        engine.create_token(
            "B",
            name="",
            copy_of=voidwalker.ref,
            reason="Encore grouped cleanup replacement witness",
        )
        victims = tuple(
            self.add_card(
                engine,
                name="Generic Encore Adept",
                ref=f"encore-cleanup-replacement-victim-{index}",
                zone="battlefield",
            )
            for index in range(2)
        )
        cleanup = {
            "op": "move_if_in_zone",
            "cards": [
                {
                    "card": card.ref,
                    "expected_zone_change_counter": card.zone_change_counter,
                    "expected_object_identity": card.logical_object_id,
                }
                for card in victims
            ],
            "from": "battlefield",
            "destination": "graveyard",
            "transition_kind": "sacrifice",
            "required_controller": "A",
        }
        schedule_delayed_trigger(
            engine,
            controller="A",
            label="Encore grouped replacement cleanup",
            event_kind="step.begin",
            condition={"phase": "ending", "step": "end_step"},
            stack_template={
                "label": "Encore — grouped replacement cleanup",
                "context": {"dynamic_effects": [cleanup]},
            },
            referred_object_ids=tuple(card.object_id for card in victims),
            once=True,
        )
        self.begin_end_step(engine)
        engine._grant_priority("A")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        for _ in range(8):
            decision = engine.state.pending_decision
            if decision is not None and decision.kind == "replacement.order":
                break
            principal = session.pending_principals()[0]
            passed = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.assertIsNotNone(engine.state.pending_decision)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertTrue(all(card.zone == "battlefield" for card in victims))

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "encore-group-replacement-resume"
            session.save(record_dir)
            resumed = CommanderSession.load(self.db, record_dir)
            resumed_engine = resumed.engine
            for _ in range(8):
                decision = resumed_engine.state.pending_decision
                if decision is None or decision.kind != "replacement.order":
                    break
                packet = resumed.packet("pilot:A", full=True)["decision"]
                self.assertIsNotNone(packet)
                self.assertIsNone(
                    resumed.packet("pilot:B", full=True)["decision"]
                )
                choices = {
                    "replacement": packet["ctx"]["options"][0]["id"]
                }
                event_options = packet["ctx"].get(
                    "event_order_options"
                ) or []
                if event_options:
                    choices["replacement_event"] = event_options[0]
                selected = scenario.accepted_action(self, resumed.act,
                    "pilot:A",
                    {"action_id": "choose", "choices": choices},
                )
            else:
                self.fail("Encore grouped replacement did not converge")
            resumed_victims = tuple(
                resumed_engine.state.cards[card.object_id]
                for card in victims
            )
            self.assertTrue(
                all(card.zone == "exile" for card in resumed_victims)
            )
            self.assertTrue(
                all(card.counters.get("void") == 1 for card in resumed_victims)
            )
            resumed.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(
            authoritative_state_hash(resumed_engine.state),
            replay["final_state_hash"],
        )

    def test_myriad_uses_per_opponent_optional_destinations_and_delayed_exile(self):
        session = self.session(260003, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Myriad Adept",
            ref="myriad-source",
            zone="battlefield",
        )
        walker_ref = engine.create_token(
            "C",
            name="Myriad planeswalker recipient",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "5",
            },
        )[0]
        self.declare_attack(session, source, target="B")
        self.assertTrue(
            engine.state.stack,
            [
                (item.label, item.semantic_key, item.context)
                for item in engine.state.stack
            ],
        )
        item = next(
            item
            for item in engine.state.stack
            if item.context.get("event") == "creature.attacks"
            and item.source_object_id == source.object_id
        )
        self.assertEqual("creature.attacks", item.context["event"])
        engine.move_card(
            source.object_id,
            "graveyard",
            reason="Myriad last-known copy witness",
            semantic_events=True,
        )
        self.resolve_top(engine)
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    "myriad:C": "create",
                    "myriad:D": "decline",
                },
            },
        )
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {"myriad:C:0": walker_ref},
            },
        )
        copies = [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == source.oracle_id
        ]
        self.assertEqual(1, len(copies))
        copy = copies[0]
        self.assertTrue(copy.tapped)
        self.assertEqual(walker_ref, copy.attacking)
        self.assertEqual(1, len(engine.state.delayed_triggers))

        clear_engine_priority(engine, clear_passes=True)
        engine.state.phase = "combat"
        engine.state.step = "end_combat"
        engine.state.phase_index = 8
        engine._enter_step()
        if (
            engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "trigger.order"
        ):
            refs = [
                row["id"]
                for row in engine.state.pending_decision.payload_by_actor["A"][
                    "triggers"
                ]
            ]
            ordered = scenario.accepted_action(self, session.act,
                "pilot:A", {"action_id": "order", "triggers": refs}
            )
        while engine.state.stack:
            self.resolve_top(engine)
        self.assertEqual("outside", copy.zone)

    def test_historical_myriad_destination_continuation_remains_supported(self):
        handler = MyriadTokenDestinationChoiceHandler()
        continuation = SemanticChoiceContinuation(
            handler_id=handler.handler_id,
            handler_version=handler.schema_version,
            stack_ref="S-historical-myriad",
            effect=FrozenMap(
                {
                    "op": handler.operation,
                    "player": "A",
                    "copy_of": "historical-source",
                    "copy_snapshot": {
                        "oracle_id": "historical-oracle",
                        "printed_name": "Historical Myriad Source",
                        "annotations": {},
                        "characteristics": {
                            "type_line": "Creature — Test",
                            "power": "2",
                            "toughness": "2",
                        },
                    },
                    "defending_player": "B",
                    "_choice_actor": "A",
                    "_opponents": ("C", "D"),
                    "_destinations": {"C": ("C",), "D": ("D",)},
                    "_stack_label": "Historical Myriad",
                }
            ),
            remaining=(),
            destination=None,
            note="",
            semantic_frame=SemanticChoiceFrame(
                semantic_program_id="historical:myriad",
                semantic_program_version=1,
                stack_object="S-historical-myriad",
                instruction_pointer=0,
                controller="A",
            ),
        )
        completion = handler.complete(
            continuation,
            {
                "attacking": {
                    "myriad:C": "C",
                    "myriad:D": "decline",
                }
            },
            SnapshotSemanticChoiceQuery(
                seat_order=("A", "B", "C", "D"),
                active_order=("A", "B", "C", "D"),
            ),
        )
        self.assertEqual(1, len(completion.intents))
        self.assertEqual(("C",), completion.intents[0].attacking_assignments)

    def test_myriad_token_multiplier_expands_per_copy_destination_choices(self):
        session = self.session(260030, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Myriad Adept",
            ref="myriad-multiplied-source",
            zone="battlefield",
        )
        self.add_token_quantity_multiplier(
            engine, ref="myriad-token-multiplier"
        )
        walker_ref = engine.create_token(
            "C",
            name="Myriad multiplied planeswalker recipient",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "5",
            },
        )[0]

        self.declare_attack(session, source, target="B")
        self.resolve_top(engine)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    "myriad:C": "create",
                    "myriad:D": "decline",
                },
            },
        )
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        schema = decision.payload_by_actor["A"]["legal_actions"][0][
            "choice_schema"
        ]
        self.assertEqual(
            {"myriad:C:0", "myriad:C:1"},
            set(schema["legal_refs"]),
        )
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    "myriad:C:0": "C",
                    "myriad:C:1": walker_ref,
                },
            },
        )
        copies = [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == source.oracle_id
        ]
        self.assertEqual(2, len(copies))
        self.assertEqual({"C", walker_ref}, {card.attacking for card in copies})
        self.assertEqual(1, len({card.zone_timestamp for card in copies}))
        # CR 702.116a-b, 603.7e: one delayed trigger exiles the whole Myriad batch.
        self.assertEqual(1, len(engine.state.delayed_triggers))

        clear_engine_priority(engine, clear_passes=True)
        engine.state.phase = "combat"
        engine.state.step = "end_combat"
        engine.state.phase_index = 8
        engine._enter_step()
        if (
            engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "trigger.order"
        ):
            refs = [
                row["id"]
                for row in engine.state.pending_decision.payload_by_actor["A"][
                    "triggers"
                ]
            ]
            ordered = scenario.accepted_action(self, session.act,
                "pilot:A", {"action_id": "order", "triggers": refs}
            )
        while engine.state.stack:
            self.resolve_top(engine)
        self.assertTrue(all(card.zone == "outside" for card in copies))

    def test_token_multiplier_replacement_order_resumes_before_destinations(self):
        session = self.session(260031, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Myriad Adept",
            ref="myriad-ordered-source",
            zone="battlefield",
        )
        for index in range(2):
            self.add_token_quantity_multiplier(
                engine, ref=f"myriad-token-multiplier-{index}"
            )
        walker_ref = engine.create_token(
            "C",
            name="Myriad ordered planeswalker recipient",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "5",
            },
        )[0]
        self.declare_attack(session, source, target="B")
        self.resolve_top(engine)
        optional = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    "myriad:C": "create",
                    "myriad:D": "decline",
                },
            },
        )
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:A"))
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        self.assertNotIn(
            "replacement_batch",
            json.dumps(projector._decision("pilot:A")),
        )
        self.assertFalse(
            any(
                card.is_token and card.oracle_id == source.oracle_id
                for card in engine.state.cards.values()
            )
        )

        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        option = engine.state.pending_decision.payload_by_actor["A"]["options"][0][
            "id"
        ]
        ordered = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choices": {"replacement": option},
            },
        )
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        refs = engine.state.pending_decision.payload_by_actor["A"][
            "legal_actions"
        ][0]["choice_schema"]["legal_refs"]
        self.assertEqual(4, len(refs))
        self.assertFalse(
            any(
                card.is_token and card.oracle_id == source.oracle_id
                for card in engine.state.cards.values()
            )
        )
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    ref: ("C" if index % 2 == 0 else walker_ref)
                    for index, ref in enumerate(refs)
                },
            },
        )
        copies = [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.is_token
            and card.oracle_id == source.oracle_id
        ]
        self.assertEqual(4, len(copies))
        # CR 702.116a-b, 603.7e: one delayed trigger exiles the whole Myriad batch.
        self.assertEqual(1, len(engine.state.delayed_triggers))
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "myriad-multiplier-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_myriad_expanded_destination_stale_recipient_rolls_back(self):
        session = self.session(260032, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Myriad Adept",
            ref="myriad-stale-source",
            zone="battlefield",
        )
        self.add_token_quantity_multiplier(
            engine, ref="myriad-stale-multiplier"
        )
        walker_ref = engine.create_token(
            "C",
            name="Myriad stale planeswalker recipient",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "5",
            },
        )[0]
        walker = engine._resolve_object("C", walker_ref)
        self.declare_attack(session, source, target="B")
        self.resolve_top(engine)
        optional = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    "myriad:C": "create",
                    "myriad:D": "decline",
                },
            },
        )
        engine.move_card(
            walker.object_id,
            "graveyard",
            reason="stale Myriad destination witness",
        )
        before = authoritative_state_hash(engine.state)
        stale = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "attacking": {
                    "myriad:C:0": walker_ref,
                    "myriad:C:1": "C",
                },
            },
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(
            any(
                card.is_token and card.oracle_id == source.oracle_id
                for card in engine.state.cards.values()
            )
        )

    def henzie_cast_options(self, session, card, principal="pilot:A"):
        decision = session.packet(principal, full=True)["decision"]
        action = next(
            row for row in decision["ctx"]["legal"]["actions"]
            if row.get("action") == "cast" and row.get("card") == card.ref
        )
        return action, {
            option["id"]: {symbol: amount for symbol, amount in option["requirements"].items() if amount}
            for option in action["cost_options"]
        }

    def henzie_cast(self, session, card, *, principal="pilot:A", **choices):
        action, _ = self.henzie_cast_options(session, card, principal)
        result = session.act(principal, {"action_id": action["id"], "pay": "auto", **choices})
        self.assertTrue(result.ok, result.summary)

    def henzie_fixture(self, seed, *, mana, players=4):
        session = self.session(seed, players=players)
        engine = session.engine
        henzie = self.add_card(
            engine, name=HENZIE, ref="henzie-commander", zone="command", is_commander=True,
        )
        engine.state.players["A"].mana_pool.update({"B": 1, "R": 1, "G": 1})
        for symbol, amount in mana.items():
            engine.state.players["A"].mana_pool[symbol] += amount
        return session, henzie

    def henzie_cast_commander(self, session, henzie):
        _, options = self.henzie_cast_options(session, henzie)
        self.assertEqual({"normal": {"B": 1, "R": 1, "G": 1}}, options)
        self.henzie_cast(session, henzie)
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", session.state.cards[henzie.object_id].zone)
        self.assertEqual({henzie.oracle_id: 1}, session.state.players["A"].commander_casts)

    def test_actual_henzie_paid_blitz_survives_its_source_and_replays(self):
        from quorune.engine import TURN_STEPS

        session, henzie = self.henzie_fixture(17387012, mana={"C": 5, "R": 2, "U": 1})
        engine = session.engine
        giant = self.add_card(engine, name="Hill Giant", ref="henzie-granted-giant")
        next_giant = self.add_card(engine, name="Hill Giant", ref="henzie-no-longer-granted")
        small = self.add_card(engine, name="Generic Returning Attacker", ref="henzie-low-mv")
        bounce = self.add_card(engine, name="Unsummon", ref="henzie-removal", seat="B")
        murder = self.add_card(engine, name="Murder", ref="henzie-giant-removal", seat="B")
        for index in range(3):
            self.add_card(engine, name="Swamp", ref=f"henzie-response-mana-{index}", seat="B", zone="battlefield")
        engine.state.players["B"].mana_pool["U"] = 1
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        self.prepare_main(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        self.assertEqual({"normal": {"GENERIC": 3, "R": 1}}, self.henzie_cast_options(session, giant)[1])
        self.henzie_cast_commander(session, henzie)

        self.assertEqual({"normal": {"GENERIC": 1, "U": 1}}, self.henzie_cast_options(session, small)[1])
        action, options = self.henzie_cast_options(session, giant)
        self.assertEqual(
            {"normal": {"GENERIC": 3, "R": 1}, "blitz": {"GENERIC": 2, "R": 1}},
            options,
        )
        forged = {"action_id": action["id"], "cost_option": "blitz:forged", "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", forged).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(session.act("pilot:B", {**forged, "cost_option": "blitz"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

        mana_before = sum(session.state.players["A"].mana_pool.values())
        self.henzie_cast(session, giant, cost_option="blitz")
        self.assertEqual(mana_before - 3, sum(session.state.players["A"].mana_pool.values()))
        self.assertEqual("stack", session.state.cards[giant.object_id].zone)
        original_ref = session.state.stack[-1].ref
        if session.pending_principals()[0] == "pilot:A":
            passed = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "pass"})
        self.assertEqual(["pilot:B"], list(session.pending_principals()))
        self.henzie_cast(session, bounce, principal="pilot:B", targets=[henzie.ref])
        for _ in range(10):
            if session.state.pending_decision.kind == "replacement.order":
                break
            passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        choice = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        decline, = (entry for entry in choice if entry.get("decline"))
        selected = session.act("pilot:A", {"action_id": "choose", "replacement": decline["id"]})
        self.assertTrue(selected.ok, selected.summary)
        self.assertEqual("hand", session.state.cards[henzie.object_id].zone)
        self.assertEqual([original_ref], [item.ref for item in session.state.stack])

        self.resolve_stack_with_passes(session)
        giant = session.state.cards[giant.object_id]
        self.assertEqual("battlefield", giant.zone)
        self.assertIn("haste", engine._combat_keywords(giant))
        self.assertFalse(engine.state.delayed_triggers)
        self.assertEqual(
            {"normal": {"GENERIC": 3, "R": 1}}, self.henzie_cast_options(session, next_giant)[1]
        )
        hands_before = {seat: len(player.zones["hand"]) for seat, player in session.state.players.items()}
        for _ in range(40):
            if engine.state.step == "end_step":
                break
            decision = session.state.pending_decision
            if decision.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            else:
                self.assertEqual("priority", decision.kind)
                command = {"action_id": "pass"}
            res = scenario.accepted_action(self, session.act, session.pending_principals()[0], command)
        self.assertEqual("end_step", engine.state.step)
        self.assertFalse(engine.state.stack)
        self.assertEqual("battlefield", session.state.cards[giant.object_id].zone)
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        passed = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "pass"})
        self.assertEqual(["pilot:B"], list(session.pending_principals()))
        self.henzie_cast(session, murder, principal="pilot:B", targets=[giant.ref])
        self.resolve_stack_with_passes(session)
        self.assertEqual("graveyard", session.state.cards[giant.object_id].zone)
        self.assertFalse(engine.state.delayed_triggers)
        hands_before["B"] -= 1
        for seat, hand_before in hands_before.items():
            self.assertEqual(hand_before + (seat == "A"), len(engine.state.players[seat].zones["hand"]))
        drawn = session.state.cards[session.state.players["A"].zones["hand"][-1]]
        for seat in "BCD":
            self.assertNotIn(drawn.ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        replay = assert_saved_fixture_replay(self, session, "henzie-granted-blitz")
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_actual_henzie_separates_printed_and_granted_blitz_prices(self):
        session, henzie = self.henzie_fixture(17387013, mana={"C": 3, "R": 1}, players=2)
        engine = session.engine
        body = self.add_card(engine, name="Generic Blitz Adept", ref="henzie-two-blitz-instances")
        self.prepare_main(session)
        self.henzie_cast_commander(session, henzie)
        self.assertEqual(
            {
                "normal": {"GENERIC": 3, "R": 1},
                "blitz": {"R": 1},
                "blitz-granted": {"GENERIC": 2, "R": 1},
            },
            self.henzie_cast_options(session, body)[1],
        )
        self.henzie_cast(session, body, cost_option="blitz")
        self.assertEqual(3, session.state.players["A"].mana_pool["C"])
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", session.state.cards[body.object_id].zone)
        self.assertEqual(1, len(engine.state.delayed_triggers))
        hand_before = len(session.state.players["A"].zones["hand"])
        self.begin_end_step(engine)
        self.resolve_stack_with_passes(session)
        self.assertEqual("graveyard", session.state.cards[body.object_id].zone)
        self.assertEqual(hand_before + 1, len(session.state.players["A"].zones["hand"]))

    def test_actual_henzie_blitz_uses_walking_ballista_announced_mana_value(self):
        session, henzie = self.henzie_fixture(17387014, mana={"C": 3}, players=2)
        engine = session.engine
        ballista = self.add_card(engine, name="Walking Ballista", ref="henzie-variable-price")
        self.prepare_main(session)
        self.henzie_cast_commander(session, henzie)

        action, options = self.henzie_cast_options(session, ballista)
        self.assertIn("blitz", options)
        command = {"action_id": action["id"], "cost_option": "blitz", "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {**command, "x": 1}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

        result = scenario.accepted_action(self, session.act, "pilot:A", {**command, "x": 2})
        self.assertEqual(0, session.state.players["A"].mana_pool["C"])
        self.resolve_stack_with_passes(session)
        ballista = session.state.cards[ballista.object_id]
        self.assertEqual("battlefield", ballista.zone)
        self.assertEqual({"+1/+1": 2}, ballista.counters)
        self.assertIn("haste", engine._combat_keywords(ballista))
        self.assertEqual(1, len(engine.state.delayed_triggers))
        hand_before = len(session.state.players["A"].zones["hand"])
        self.begin_end_step(engine)
        self.resolve_stack_with_passes(session)
        self.assertEqual("graveyard", session.state.cards[ballista.object_id].zone)
        self.assertEqual(hand_before + 1, len(session.state.players["A"].zones["hand"]))

    def test_blitz_cast_grants_haste_and_graveyard_trigger_draws(self):
        session = self.session(260004)
        engine = session.engine
        source = self.add_card(
            engine,
            name="Generic Blitz Adept",
            ref="blitz-source",
        )
        engine.state.players["A"].mana_pool.update({"C": 1, "R": 1})
        self.prepare_main(session)
        action = self.cast_action(engine, source)
        self.assertIn(
            "blitz", {option["id"] for option in action["cost_options"]}
        )
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "cost_option": "blitz",
                "pay": "auto",
            },
        )
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", source.zone)
        self.assertIn("haste", engine._effective_card_data(source)["keywords"])
        self.assertIn("fixed_blitz_designation", source.annotations)
        self.assertEqual(1, len(engine.state.delayed_triggers))

        engine.change_control(
            source.object_id,
            "B",
            reason="Blitz last-known controller witness",
        )
        hand_before = len(engine.state.players["B"].zones["hand"])
        engine.move_card(
            source.object_id,
            "graveyard",
            reason="Blitz dies trigger witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        engine._stabilize()
        draw_trigger = next(
            item
            for item in engine.state.stack
            if item.context.get("blitz") is True
        )
        self.assertEqual("B", draw_trigger.controller)
        self.resolve_top(engine)
        self.assertEqual(
            hand_before + 1, len(engine.state.players["B"].zones["hand"])
        )

    def test_blitz_draw_is_suppressed_by_departure_lki_ability_removal(self):
        removed_session, removed = self.cast_blitz(seed=260011)
        removed_engine = removed_session.engine
        self.remove_blitz_abilities(
            removed_engine,
            removed,
            suffix="suppressed",
        )
        self.assertEqual(
            [],
            removed_engine._effective_card_data(removed)["ability_fragments"],
        )
        removed_engine.move_card(
            removed.object_id,
            "graveyard",
            reason="removed Blitz ability departure",
            semantic_events=True,
        )
        removed_engine._stabilize()
        self.assertEqual([], self.blitz_draw_items(removed_engine))

    def test_blitz_draw_uses_permanent_graveyard_event_after_type_loss(self):
        noncreature_session, noncreature = self.cast_blitz(seed=260012)
        noncreature_engine = noncreature_session.engine
        self.make_blitz_noncreature(noncreature_engine, noncreature)
        effective = noncreature_engine._effective_card_data(noncreature)
        self.assertNotIn(
            "creature",
            noncreature_engine._type_parts(effective["type_line"])[0],
        )
        hand_before = len(
            noncreature_engine.state.players["A"].zones["hand"]
        )
        noncreature_engine.move_card(
            noncreature.object_id,
            "graveyard",
            reason="noncreature Blitz permanent departure",
            semantic_events=True,
        )
        noncreature_engine._stabilize()
        self.assertEqual(1, len(self.blitz_draw_items(noncreature_engine)))
        self.resolve_top(noncreature_engine)
        self.assertEqual(
            hand_before + 1,
            len(noncreature_engine.state.players["A"].zones["hand"]),
        )

    def test_blitz_draw_ability_restoration_applies_to_later_departure(self):
        restored_session, restored = self.cast_blitz(seed=260013)
        restored_engine = restored_session.engine
        self.remove_blitz_abilities(
            restored_engine,
            restored,
            suffix="restored",
        )
        self.assertEqual(
            1,
            expire_end_of_turn_continuous_effects(restored_engine.state),
        )
        restored_characteristics = restored_engine._effective_card_data(restored)
        marker = restored.annotations["fixed_blitz_designation"]
        program = restored_engine.semantics.get(marker["ability_semantic_key"])
        self.assertIsNotNone(program, marker)
        assert program is not None
        self.assertTrue(
            program_has_current_ability_fragments(
                program,
                restored_characteristics,
            ),
            (program.key, restored_characteristics["ability_fragments"]),
        )
        restored_engine.move_card(
            restored.object_id,
            "graveyard",
            reason="restored Blitz ability departure",
            semantic_events=True,
        )
        restored_engine._stabilize()
        self.assertEqual(1, len(self.blitz_draw_items(restored_engine)))

    def test_blitz_delayed_sacrifice_requires_its_controller(self):
        session, source = self.cast_blitz(seed=260014, players=3)
        engine = session.engine
        engine.change_control(
            source.object_id,
            "B",
            reason="steal Blitz permanent before cleanup",
        )
        self.begin_end_step(engine)
        self.assertTrue(engine.state.stack)
        self.resolve_top(engine)
        self.assertEqual("battlefield", source.zone)
        self.assertEqual("B", source.controller)

        hand_before = len(engine.state.players["B"].zones["hand"])
        engine.move_card(
            source.object_id,
            "graveyard",
            reason="later B-controlled Blitz departure",
            semantic_events=True,
        )
        engine._stabilize()
        draw = self.blitz_draw_items(engine)
        self.assertEqual(1, len(draw))
        self.assertEqual("B", draw[0].controller)
        self.resolve_top(engine)
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["B"].zones["hand"]),
        )

    def test_blitz_normal_delayed_cleanup_sacrifices_and_draws(self):
        session, source = self.cast_blitz(seed=260020)
        engine = session.engine
        hand_before = len(engine.state.players["A"].zones["hand"])
        self.begin_end_step(engine)
        self.resolve_stack_with_passes(session)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["A"].zones["hand"]),
        )

    def test_blitz_cleanup_is_ability_independent_identity_safe_and_replays(self):
        removed_session, removed = self.cast_blitz(seed=260015)
        removed_engine = removed_session.engine
        self.remove_blitz_abilities(
            removed_engine,
            removed,
            suffix="cleanup-independent",
        )
        self.begin_end_step(removed_engine)
        self.resolve_top(removed_engine)
        self.assertEqual("graveyard", removed.zone)
        self.assertEqual([], self.blitz_draw_items(removed_engine))

        stale_session, stale = self.cast_blitz(seed=260016)
        stale_engine = stale_session.engine
        stale_engine.move_card(
            stale.object_id,
            "exile",
            reason="Blitz stale incarnation departure",
            semantic_events=True,
        )
        stale_engine.move_card(
            stale.object_id,
            "battlefield",
            reason="Blitz stale incarnation return",
            semantic_events=True,
        )
        current_identity = stale.logical_object_id
        self.begin_end_step(stale_engine)
        self.resolve_top(stale_engine)
        self.assertEqual("battlefield", stale.zone)
        self.assertEqual(current_identity, stale.logical_object_id)

        replay_session, replay_source = self.cast_blitz(
            seed=260017,
            players=4,
        )
        replay_engine = replay_session.engine
        self.begin_end_step(replay_engine)
        replay_session.initial_checkpoint = checkpoint_envelope(
            replay_engine.state
        )
        replay_session.commands.clear()
        replay_session.decisions.clear()
        before_rejection = authoritative_state_hash(replay_engine.state)
        rejected = scenario.rejected_action_without_message(self, replay_session.act, "pilot:B", {"action_id": "pass"})
        self.assertEqual(
            before_rejection,
            authoritative_state_hash(replay_engine.state),
        )
        self.resolve_stack_with_passes(replay_session)
        self.assertEqual("graveyard", replay_source.zone)
        self.resolve_stack_with_passes(replay_session)
        expected_hash = authoritative_state_hash(replay_engine.state)
        replay = assert_saved_fixture_replay(self, replay_session, "fixed-combat-entry-blitz")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_blitz_v1_runtime_payloads_preserve_historical_semantics(self):
        draw_session, draw_source = self.cast_blitz(seed=260018)
        draw_engine = draw_session.engine
        draw_source.annotations["fixed_blitz_designation"] = {
            "logical_object_id": draw_source.logical_object_id,
            "controller": "A",
        }
        self.remove_blitz_abilities(
            draw_engine,
            draw_source,
            suffix="legacy-v1",
        )
        draw_engine.move_card(
            draw_source.object_id,
            "graveyard",
            reason="historical Blitz v1 departure",
            semantic_events=True,
        )
        draw_engine._stabilize()
        self.assertEqual(1, len(self.blitz_draw_items(draw_engine)))

        delayed_session, delayed_source = self.cast_blitz(seed=260019)
        delayed_engine = delayed_session.engine
        delayed = delayed_engine.state.delayed_triggers[0]
        effect = delayed.stack_template["context"]["dynamic_effects"][0]
        effect.pop("required_controller")
        delayed_engine.change_control(
            delayed_source.object_id,
            "B",
            reason="historical Blitz v1 delayed effect",
        )
        self.begin_end_step(delayed_engine)
        self.resolve_top(delayed_engine)
        self.assertEqual("graveyard", delayed_source.zone)

    def test_web_slinging_and_sneak_pay_typed_return_costs(self):
        web_session = self.session(260005)
        web_engine = web_session.engine
        web = self.add_card(
            web_engine,
            name="Generic Web-Slinging Adept",
            ref="web-source",
        )
        tapped = self.add_card(
            web_engine,
            name="Generic Returning Attacker",
            ref="web-return",
            zone="battlefield",
        )
        tapped.tapped = True
        web_engine.state.players["A"].mana_pool.update({"C": 1, "G": 1})
        self.prepare_main(web_session)
        web_action = self.cast_action(web_engine, web)
        web_cast = scenario.accepted_action(self, web_session.act,
            "pilot:A",
            {
                "action_id": web_action["id"],
                "cost_option": "web-slinging",
                "return_cards": [tapped.ref],
                "pay": "auto",
            },
        )
        self.assertEqual("hand", tapped.zone)
        self.resolve_stack_with_passes(web_session)
        self.assertEqual("battlefield", web.zone)

        sneak_session = self.session(260006)
        sneak_engine = sneak_session.engine
        sneak = self.add_card(
            sneak_engine,
            name="Generic Sneak Adept",
            ref="sneak-source",
        )
        attacker = self.add_card(
            sneak_engine,
            name="Generic Returning Attacker",
            ref="sneak-return",
            zone="battlefield",
        )
        attacker.attacking = "B"
        sneak_engine.state.active_player = "A"
        sneak_engine.state.started = True
        sneak_engine.state.phase = "combat"
        sneak_engine.state.step = "declare_blockers"
        sneak_engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            attack_target_context={
                attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
        )
        sneak_engine.state.players["A"].mana_pool.update({"C": 1, "B": 1})
        sneak_engine.permissions.invalidate_current()
        sneak_engine.state.priority_player = None
        sneak_engine._grant_priority("A")
        sneak_engine.pump()
        sneak_action = self.cast_action(sneak_engine, sneak)
        sneak_cast = scenario.accepted_action(self, sneak_session.act,
            "pilot:A",
            {
                "action_id": sneak_action["id"],
                "cost_option": "sneak",
                "return_cards": [attacker.ref],
                "pay": "auto",
            },
        )
        self.assertEqual("hand", attacker.zone)
        self.resolve_stack_with_passes(sneak_session)
        self.assertEqual("battlefield", sneak.zone)
        self.assertTrue(sneak.tapped)
        self.assertEqual("B", sneak.attacking)

    def test_ninjutsu_recipient_rejects_unpinned_and_mixed_identity(self):
        from quorune.combat_entry_activations import CombatEntryActivationError, NinjutsuEntryIntent

        for target in (
            {"target": "walk", "kind": "planeswalker", "defending_player": "B"},
            {"target": "siege", "kind": "battle", "defending_player": "C", "logical_object_id": ""},
            {"target": "B", "kind": "player", "defending_player": "C"},
            {"target": "B", "kind": "player", "defending_player": "B", "logical_object_id": "walk:1"},
        ):
            with self.subTest(target=target), self.assertRaises(CombatEntryActivationError):
                NinjutsuEntryIntent("A", "stack:1", "object", "ninja", "object:1", target)

    def test_ninjutsu_paid_reveal_cannot_follow_a_new_incarnation(self):
        from quorune.combat_entry_activations import begin_ninjutsu_reveal

        session, ninja, _, _, _, command, _ = self._prepare_permanent_ninjutsu(
            False, "hand", "planeswalker"
        )
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        item = session.state.stack[-1]
        original = item.context["ninjutsu_reveal"]["source_logical_object_id"]
        session.engine.move_card(ninja.object_id, "exile", reason="Move revealed card")
        session.engine.move_card(ninja.object_id, "hand", reason="Return as a new object")
        source = session.state.cards[ninja.object_id]
        self.assertNotEqual(original, source.logical_object_id)
        self.assertEqual([], source.revealed_to)
        # A late callback for the old payment must not reveal the new object.
        begin_ninjutsu_reveal(session.engine, source, item)
        self.assertEqual([], source.revealed_to)
        self.assertEqual(original, item.context["ninjutsu_reveal"]["source_logical_object_id"])
        self.resolve_stack_with_passes(session)
        self.assertEqual("hand", session.state.cards[ninja.object_id].zone)

    def _prepare_permanent_ninjutsu(self, commander, zone, kind, *, funded=True):
        session = self.session(70249051, players=4)
        engine = session.engine
        name = "Generic Commander Ninjutsu Adept" if commander else "Generic Ninjutsu Adept"
        ninja = self.add_card(engine, name=name, ref="recipient-ninja", zone=zone, is_commander=zone == "command")
        attacker = self.add_card(engine, name="Generic Returning Attacker",
                                 ref="recipient-cost", zone="battlefield")
        enemy = self.add_card(engine, name="Generic Returning Attacker",
                              ref="enemy-attacker", seat="D", zone="battlefield")
        attacker.owner = "B"  # Borrowed by A. Its battlefield index follows control.
        hidden = self.add_card(engine, name="Generic Returning Attacker", ref="private-suffix")
        if kind == "battle":
            target, = engine.create_token(
                "D", name="Defended Siege", battle_protector="C",
                characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
            )
        else:
            target, = engine.create_token(
                "C", name="Defended Walker",
                characteristics={"type_line": "Token Planeswalker — Test", "loyalty": "5"},
            )
        recipient = next(card for card in session.state.cards.values() if card.ref == target)
        expected = {"target": target, "kind": kind, "defending_player": "C",
                    "logical_object_id": recipient.logical_object_id}
        attacker.attacking = target
        session.state.active_player = "A"
        session.state.started = True
        session.state.phase = "combat"
        session.state.step = "declare_blockers"
        session.state.combat = CombatState(
            attackers_declared=True, blockers_declared=True, had_attacking_creature=True,
            attackers={attacker.object_id: target},
            attack_target_context={attacker.object_id: dict(expected)},
            defending_players=["B", "C", "D"],
        )
        session.state.players["A"].mana_pool.update({"U": int(funded), "B" if commander else "C": 1})
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        reset_session_checkpoint_and_logs(session, session.state, checkpoint_envelope)

        def known(seat):
            player = session.packet(f"pilot:{seat}", full=True)["state"]["players"]["A"]
            visible = {row["id"] for row in player.get("hand" if seat == "A" else "known_hand", ())}
            self.assertEqual(seat == "A", hidden.ref in visible)
            return ninja.ref in visible

        command = {"action_id": f"activate:{ninja.ref}:ab1", "cost_objects": [attacker.ref], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]
        offers = {row["id"] for row in legal["actions"]}
        if not funded:
            self.assertFalse(session.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertIn(attacker.object_id, session.state.players["A"].zones["battlefield"])
            self.assertEqual([True, False, False, False], [known(seat) for seat in "ABCD"])
            self.assertFalse(session.state.stack)
            return None
        if zone == "graveyard" or (zone == "command" and not commander):
            self.assertNotIn(command["action_id"], offers)
            self.assertFalse(session.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            return None
        self.assertIn(command["action_id"], offers)
        self.assertFalse(session.act("pilot:D", command).ok)
        for illegal in (target, enemy.ref):
            self.assertFalse(session.act("pilot:A", {**command, "cost_objects": [illegal]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(any(known(seat) for seat in "BCD"))
        return session, ninja, attacker, recipient, expected, command, known

    def test_ninjutsu_missing_blue_mana_keeps_borrowed_attacker_and_hand_private(self):
        self.assertIsNone(self._prepare_permanent_ninjutsu(False, "hand", "battle", funded=False))

    def test_ninjutsu_forbidden_source_zones_at_offer_and_commit(self):
        for commander, zone in ((False, "command"), (True, "graveyard")):
            with self.subTest(commander=commander, zone=zone):
                self.assertIsNone(self._prepare_permanent_ninjutsu(commander, zone, "battle"))

    def test_ninjutsu_reveal_rollback_and_counter_privacy(self):
        session, ninja, attacker, _, expected, command, known = self._prepare_permanent_ninjutsu(
            False, "hand", "planeswalker"
        )
        before = authoritative_state_hash(session.state)
        from quorune.rules.activation.model import ActivationProposalError

        incomplete = FrozenMap({key: value for key, value in expected.items()
                                if key != "logical_object_id"})
        with patch("quorune.rules.activation.commit.fixed_combat_return_cost_context",
                   return_value=incomplete) as corrupt:
            self.assertFalse(session.act("pilot:A", command).ok)
            corrupt.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual([True, False, False, False], [known(seat) for seat in "ABCD"])

        def reject_publication(host, proposal, source, ability, item, **kwargs):
            self.assertEqual(set("ABCD"), set(source.revealed_to))
            self.assertIn(attacker.object_id, host.state.players["B"].zones["hand"])
            self.assertEqual(0, sum(host.state.players["A"].mana_pool.values()))
            self.assertEqual(expected, item.context["fixed_combat_return"])
            raise ActivationProposalError("Injected after reveal", reason="test_fault")

        with patch("quorune.rules.activation.commit._publish_activation_stack_placement",
                   side_effect=reject_publication) as fault:
            self.assertFalse(session.act("pilot:A", command).ok)
            fault.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual([True, False, False, False], [known(seat) for seat in "ABCD"])
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertTrue(known("A"))
        passed = scenario.accepted_action(self, session.act, session.pending_principals()[0], {"action_id": "pass"})
        self.assertTrue(all(known(seat) for seat in "ABCD"))
        session.engine._counter_stack_item(session.state.stack[-1].ref, reason="Counter", countered_by="B")
        self.assertEqual("hand", session.state.cards[ninja.object_id].zone)
        self.assertEqual([], session.state.cards[ninja.object_id].revealed_to)
        self.assertEqual([True, False, False, False], [known(seat) for seat in "ABCD"])

    def test_ninjutsu_lost_permanent_is_not_redirected(self):
        for kind in ("planeswalker", "battle"):
            with self.subTest(kind=kind):
                session, ninja, _, recipient, _, command, _ = self._prepare_permanent_ninjutsu(
                    False, "hand", kind
                )
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                session.engine.move_card(recipient.object_id, "exile", reason="Lost defender")
                self.resolve_stack_with_passes(session)
                entered = session.state.cards[ninja.object_id]
                self.assertEqual(("battlefield", True, None), (entered.zone, entered.tapped, entered.attacking))
                self.assertNotIn(entered.object_id, session.state.combat.attackers)

    def test_ninjutsu_permanent_identity_and_commander_source_zones(self):
        for commander, zone in ((False, "hand"), (True, "hand"), (True, "command")):
            for kind in ("planeswalker", "battle"):
                with self.subTest(commander=commander, zone=zone, kind=kind):
                    self._permanent_ninjutsu(commander, zone, kind)

    def _permanent_ninjutsu(self, commander, zone, kind):
        session, ninja, attacker, recipient, expected, command, known = self._prepare_permanent_ninjutsu(
            commander, zone, kind
        )
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        self.assertEqual("hand", session.state.cards[attacker.object_id].zone)
        self.assertIn(attacker.object_id, session.state.players["B"].zones["hand"])
        self.assertNotIn(attacker.object_id, session.state.players["A"].zones["hand"])
        self.assertEqual(zone, session.state.cards[ninja.object_id].zone)
        self.assertEqual(expected, session.state.stack[-1].context["fixed_combat_return"])
        for seat in "BCD":
            self.assertEqual(zone == "hand", known(seat))
        expected_context = {**expected, "battle_controller": recipient.controller} if kind == "battle" else expected
        if kind == "battle":
            with tempfile.TemporaryDirectory() as temporary:
                saved = Path(temporary) / "paid-ninjutsu"
                session.save(saved)
                resumed = CommanderSession.load(self.db, saved, verify_rules=True)
            pending = resumed.state.stack[-1]
            self.assertEqual(expected, pending.context["fixed_combat_return"])
            self.assertEqual(ninja.object_id, pending.context["ninjutsu_reveal"]["source_object_id"])
            self.assertIn(attacker.object_id, resumed.state.players["B"].zones["hand"])
            self.resolve_stack_with_passes(resumed)
            self.assertEqual(expected_context, resumed.state.combat.attack_target_context[ninja.object_id])
        self.resolve_stack_with_passes(session)
        entered = session.state.cards[ninja.object_id]
        self.assertEqual(("battlefield", True, recipient.ref), (entered.zone, entered.tapped, entered.attacking))
        self.assertEqual(expected_context, session.state.combat.attack_target_context[ninja.object_id])
        self.assertNotIn(attacker.object_id, session.state.combat.attackers)
        self.assertNotIn(ninja.object_id, session.state.combat.blockers)
        if kind == "battle":
            self.assertEqual(authoritative_state_hash(resumed.state), authoritative_state_hash(session.state))
        replay = assert_saved_fixture_replay(self, session, "permanent-ninjutsu")
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_ninjutsu_four_player_projection_save_load_and_exact_replay(self):
        session = self.session(260010, players=4)
        engine = session.engine
        ninja = self.add_card(
            engine,
            name="Generic Ninjutsu Adept",
            ref="replay-ninjutsu",
        )
        attacker = self.add_card(
            engine,
            name="Generic Returning Attacker",
            ref="replay-ninjutsu-return",
            zone="battlefield",
        )
        attacker.attacking = "C"
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "C"},
            attack_target_context={
                attacker.object_id: {
                    "target": "C",
                    "kind": "player",
                    "defending_player": "C",
                }
            },
            defending_players=["B", "C", "D"],
        )
        engine.state.players["A"].mana_pool.update({"C": 1, "U": 1})
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"activate:{ninja.ref}:ab1",
                "cost_objects": [attacker.ref],
                "pay": "auto",
            },
        )
        for observer in ("B", "C", "D"):
            self.assertIn(
                "Generic Ninjutsu Adept",
                json.dumps(session.packet(f"pilot:{observer}", full=True)),
            )
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", ninja.zone)
        self.assertEqual("C", ninja.attacking)
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "fixed-combat-entry-ninjutsu")
        self.assertEqual(expected_hash, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
