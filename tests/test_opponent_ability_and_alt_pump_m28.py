"""Neutral unit, runtime, multiplayer, replay, and rollback tests for:
- Opponent ability sweep ("counter all abilities your opponents control.")
- Alternate P/T pump ("target creature gets +N/-N or -N/+N until end of turn.")
- Shared source_turned_face_up compiler templates & hook routing.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from runtime_assertion_support import make_basic_state

from quorune.carddb import CardDatabase
from quorune.compiler.stack_and_choice_pump_templates import (
    alternate_pt_pump_template,
    bound_source_turned_face_up_stack_or_choice_pump_result,
    opponent_ability_sweep_template,
    turned_face_up_stack_or_choice_pump_template,
)
from quorune.continuous_effect_state import (
    ContinuousEffectDuration,
    expire_end_of_turn_continuous_effects,
)
from quorune.continuous_effects import Layer
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.model import CardInstance, GameConfig, GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.alternate_pt_pump import (
    ALTERNATE_PT_PUMP_CAPABILITY,
    ALTERNATE_PT_PUMP_DEPENDENCIES,
    ALTERNATE_PT_PUMP_MECHANIC,
    ALTERNATE_PT_PUMP_PROMPT,
    ALTERNATE_PT_PUMP_TEMPLATE,
    alternate_pt_pump_effect,
    alternate_pt_pump_node_capabilities,
    alternate_pt_pump_program_dependencies,
    alternate_pt_target_schema,
    resolve_alternate_pt_pump,
    validate_alternate_pt_pump_effect,
)
from quorune.rules.opponent_ability_sweep import (
    OPPONENT_ABILITY_SWEEP_CAPABILITY,
    OPPONENT_ABILITY_SWEEP_DEPENDENCIES,
    OPPONENT_ABILITY_SWEEP_MECHANIC,
    OPPONENT_ABILITY_SWEEP_OPERATION,
    OPPONENT_ABILITY_SWEEP_TEMPLATE,
    apply_counter_opponent_abilities,
    counter_all_opponent_abilities,
    eligible_opponent_ability_items,
    is_mana_ability_stack_item,
    opponent_ability_sweep_effect,
    opponent_ability_sweep_node_capabilities,
    opponent_ability_sweep_program_dependencies,
    validate_opponent_ability_sweep_effect,
)
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_choices.scalar import ChooseOptionHandler
from quorune.semantics import SemanticRegistry
from quorune.stack_counter import counter_stack_item


def _make_engine(
    game_id: str,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    config: GameConfig | None = None,
) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    state = make_basic_state(
        game_id,
        seats=seats,
        active_player=seats[0],
        priority_player=seats[0],
        phase="main1",
        step="main1",
        zones=("battlefield", "hand", "library", "graveyard", "exile", "command"),
        config=config,
    )
    state.continuous_effects = []
    state.timestamp_sequence = 0
    return CommanderEngine(db, state, semantics=SemanticRegistry())


def _add_creature(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    owner: str,
    power: str = "3",
    toughness: str = "3",
    type_line: str = "Creature — Beast",
    zone: str = "battlefield",
    phased_out: bool = False,
) -> CardInstance:
    characteristics: dict = {
        "type_line": type_line,
        "colors": [],
    }
    if "creature" in type_line.casefold():
        characteristics["power"] = power
        characteristics["toughness"] = toughness
    created_refs = engine.create_token(
        owner,
        name=f"Synthetic {ref}",
        quantity=1,
        characteristics=characteristics,
        reason="test fixture",
    )
    created_ref = created_refs[0]
    card = next(c for c in engine.state.cards.values() if c.ref == created_ref)
    if zone != "battlefield":
        engine.state.players[owner].zones["battlefield"].remove(card.object_id)
        engine.state.players[owner].zones[zone].append(card.object_id)
        card.zone = zone
    if phased_out:
        card.phased_out = True
    _ = object_id
    return card


def _push_stack_item(
    engine: CommanderEngine,
    *,
    stack_id: str,
    ref: str,
    kind: str,
    controller: str,
    label: str | None = None,
    context: dict | None = None,
    targets: list | None = None,
) -> StackItem:
    item = StackItem(
        stack_id=stack_id,
        ref=ref,
        kind=kind,
        controller=controller,
        label=label or f"{kind}:{ref}",
        context=dict(context or {}),
        targets=list(targets or []),
    )
    engine.state.stack.append(item)
    return item


def _round_trip_engine(engine: CommanderEngine) -> CommanderEngine:
    restored_state = GameState.from_dict(engine.state.to_dict())
    return CommanderEngine(engine.card_db, restored_state, semantics=engine.semantics)


class OpponentAbilitySweepTests(unittest.TestCase):
    def test_m28_opponent_ability_sweep_template_strict_and_fail_closed(self):
        result = opponent_ability_sweep_template(
            "Counter all abilities your opponents control."
        )
        self.assertIsNotNone(result)
        template_id, effects, target_schema, mechanics = result
        self.assertEqual(OPPONENT_ABILITY_SWEEP_TEMPLATE, template_id)
        self.assertEqual((opponent_ability_sweep_effect(),), effects)
        self.assertIsNone(target_schema)
        self.assertIn(OPPONENT_ABILITY_SWEEP_MECHANIC, mechanics)

        # Case- and whitespace-insensitive exact match.
        self.assertEqual(
            result,
            opponent_ability_sweep_template(
                "  counter   all abilities\nyour opponents control. "
            ),
        )
        self.assertEqual(
            result,
            turned_face_up_stack_or_choice_pump_template(
                "Counter all abilities your opponents control."
            ),
        )

        # Strictly fail closed on every unsupported wording variant.
        for bad in (
            "",
            "Counter all abilities your opponents control",
            "Counter all abilities.",
            "Counter all abilities you control.",
            "Counter all activated abilities your opponents control.",
            "Counter all triggered abilities your opponents control.",
            "Counter all spells and abilities your opponents control.",
            "Counter target ability an opponent controls.",
            "Exile all abilities your opponents control.",
            "You may counter all abilities your opponents control.",
            "Counter all abilities your opponents control unless they pay {1}.",
            "Counter all abilities your opponents control. Draw a card.",
            "Counter all other abilities your opponents control.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(opponent_ability_sweep_template(bad))

    def test_m28_opponent_ability_sweep_capabilities_and_descriptor_fail_closed(self):
        valid = opponent_ability_sweep_effect()
        validate_opponent_ability_sweep_effect(valid)
        self.assertEqual(
            OPPONENT_ABILITY_SWEEP_DEPENDENCIES,
            opponent_ability_sweep_node_capabilities(
                effects=(valid,),
                target_schema=None,
                mechanic_ids={OPPONENT_ABILITY_SWEEP_MECHANIC},
            ),
        )
        self.assertEqual(
            (),
            opponent_ability_sweep_node_capabilities(
                effects=(valid,),
                target_schema={"zones": ["stack"], "count": 1},
                mechanic_ids={OPPONENT_ABILITY_SWEEP_MECHANIC},
            ),
        )
        self.assertEqual(
            (),
            opponent_ability_sweep_node_capabilities(
                effects=(valid,),
                target_schema=None,
                mechanic_ids={"cr-701-counter"},
            ),
        )

        for malformed in (
            {**valid, "schema_version": True},
            {**valid, "schema_version": 2},
            {**valid, "player": "A"},
            {**valid, "op": "counter_stack"},
            {**valid, "extra": 1},
            {"op": OPPONENT_ABILITY_SWEEP_OPERATION, "schema_version": 1},
        ):
            with self.subTest(malformed=malformed):
                with self.assertRaises(ValueError):
                    validate_opponent_ability_sweep_effect(malformed)
                self.assertEqual(
                    (),
                    opponent_ability_sweep_node_capabilities(
                        effects=(malformed,),
                        target_schema=None,
                        mechanic_ids={OPPONENT_ABILITY_SWEEP_MECHANIC},
                    ),
                )

        program = SimpleNamespace(
            effects=(valid,),
            handlers=(),
            target_schema=None,
            trigger_limit=None,
            capability_dependencies=(OPPONENT_ABILITY_SWEEP_CAPABILITY,),
            coverage=(OPPONENT_ABILITY_SWEEP_MECHANIC,),
        )
        self.assertEqual(
            OPPONENT_ABILITY_SWEEP_DEPENDENCIES,
            opponent_ability_sweep_program_dependencies(program),
        )
        with self.assertRaises(ValueError):
            opponent_ability_sweep_program_dependencies(
                replace_ns(program, target_schema={"count": 1})
            )
        with self.assertRaises(ValueError):
            opponent_ability_sweep_program_dependencies(
                replace_ns(program, handlers=({"op": "noop"},))
            )

    def test_m28_opponent_ability_sweep_filters_spells_own_and_mana_abilities(self):
        engine = _make_engine("m28-sweep-filters")
        own_spell = _push_stack_item(engine, stack_id="s1", ref="S1", kind="spell", controller="A")
        opp_spell = _push_stack_item(engine, stack_id="s2", ref="S2", kind="spell", controller="B")
        opp_spell_copy = _push_stack_item(engine, stack_id="s3", ref="S3", kind="spell_copy", controller="C")
        own_act = _push_stack_item(engine, stack_id="s4", ref="S4", kind="activated_ability", controller="A")
        own_trig = _push_stack_item(engine, stack_id="s5", ref="S5", kind="triggered_ability", controller="A")
        opp_mana_kind = _push_stack_item(engine, stack_id="s6", ref="S6", kind="mana_ability", controller="B")
        opp_mana_ctx = _push_stack_item(
            engine,
            stack_id="s7",
            ref="S7",
            kind="activated_ability",
            controller="C",
            context={"mana_ability": True},
        )
        opp_resolving = _push_stack_item(
            engine,
            stack_id="s8",
            ref="S8",
            kind="triggered_ability",
            controller="B",
            context={"currently_resolving": True},
        )
        opp_act = _push_stack_item(engine, stack_id="s9", ref="S9", kind="activated_ability", controller="B")
        opp_act_copy = _push_stack_item(engine, stack_id="s10", ref="S10", kind="activated_ability_copy", controller="C")
        opp_trig = _push_stack_item(engine, stack_id="s11", ref="S11", kind="triggered_ability", controller="D")
        opp_trig_copy = _push_stack_item(engine, stack_id="s12", ref="S12", kind="triggered_ability_copy", controller="B")

        self.assertTrue(is_mana_ability_stack_item(opp_mana_kind))
        self.assertTrue(is_mana_ability_stack_item(opp_mana_ctx))
        self.assertFalse(is_mana_ability_stack_item(opp_act))

        eligible_refs = tuple(i.ref for i in eligible_opponent_ability_items(engine, actor="A"))
        self.assertEqual(("S12", "S11", "S10", "S9"), eligible_refs)

        outcome = counter_all_opponent_abilities(engine, actor="A", reason="sweep test")
        self.assertEqual(
            {
                "countered": ("S12", "S11", "S10", "S9"),
                "uncounterable": (),
                "replaced": (),
            },
            outcome,
        )
        remaining = {item.ref for item in engine.state.stack}
        self.assertEqual(
            {
                own_spell.ref,
                opp_spell.ref,
                opp_spell_copy.ref,
                own_act.ref,
                own_trig.ref,
                opp_mana_kind.ref,
                opp_mana_ctx.ref,
                opp_resolving.ref,
            },
            remaining,
        )

    def test_m28_opponent_ability_sweep_team_isolation_leaves_teammate_untouched(self):
        config = GameConfig(
            format_name="two_headed_giant",
            giant_teams={"A": "team1", "B": "team1", "C": "team2", "D": "team2"},
            starting_life=30,
        )
        engine = _make_engine("m28-sweep-2hg", seats=("A", "B", "C", "D"), config=config)
        _push_stack_item(engine, stack_id="t1", ref="T1", kind="activated_ability", controller="A")
        _push_stack_item(engine, stack_id="t2", ref="T2", kind="triggered_ability", controller="B")
        _push_stack_item(engine, stack_id="t3", ref="T3", kind="activated_ability", controller="C")
        _push_stack_item(engine, stack_id="t4", ref="T4", kind="triggered_ability", controller="D")
        _push_stack_item(engine, stack_id="t5", ref="T5", kind="spell", controller="C")

        outcome = counter_all_opponent_abilities(engine, actor="A", reason="2hg sweep")
        self.assertEqual(("T4", "T3"), outcome["countered"])
        self.assertEqual({"T1", "T2", "T5"}, {item.ref for item in engine.state.stack})

    def test_m28_opponent_ability_sweep_uncounterable_and_replacement_hook(self):
        engine = _make_engine("m28-sweep-hooks")
        _push_stack_item(engine, stack_id="h1", ref="H1", kind="activated_ability", controller="B")
        _push_stack_item(
            engine,
            stack_id="h2",
            ref="H2",
            kind="triggered_ability",
            controller="C",
            context={"cant_be_countered": True},
        )
        _push_stack_item(engine, stack_id="h3", ref="H3", kind="triggered_ability", controller="D")

        redirected: list[str] = []

        def replace_h3(_host, item):
            if item.ref == "H3":
                redirected.append(item.ref)
                return True
            return False

        outcome = counter_all_opponent_abilities(
            engine,
            actor="A",
            reason="hook sweep",
            replacement_hook=replace_h3,
        )
        self.assertEqual(
            {
                "countered": ("H1",),
                "uncounterable": ("H2",),
                "replaced": ("H3",),
            },
            outcome,
        )
        self.assertEqual(["H3"], redirected)
        self.assertEqual({"H2", "H3"}, {item.ref for item in engine.state.stack})
        self.assertTrue(
            any(
                entry.code == "stack.counter.failed"
                and entry.details.get("stack") == "H2"
                for entry in engine.state.events
            )
        )

    def test_m28_opponent_ability_sweep_wrong_actor_rejected_and_preserves_hash(self):
        engine = _make_engine("m28-sweep-auth")
        _push_stack_item(
            engine,
            stack_id="src1",
            ref="SRC1",
            kind="triggered_ability",
            controller="A",
            context={"currently_resolving": True},
        )
        _push_stack_item(engine, stack_id="o1", ref="O1", kind="activated_ability", controller="B")
        before_hash = authoritative_state_hash(engine.state)

        for bad_actor, bad_effect in (
            ("Z", opponent_ability_sweep_effect()),
            ("B", {**opponent_ability_sweep_effect(), "player": "A"}),
            (
                "B",
                {
                    **opponent_ability_sweep_effect(),
                    "_runtime_source": {"stack_ref": "SRC1"},
                },
            ),
            ("A", {**opponent_ability_sweep_effect(), "extra": 1}),
            ("A", {**opponent_ability_sweep_effect(), "schema_version": True}),
        ):
            with self.subTest(bad_actor=bad_actor, bad_effect=bad_effect):
                with self.assertRaises(GameRuleError):
                    apply_counter_opponent_abilities(
                        engine,
                        bad_effect,
                        actor=bad_actor,
                        operation=OPPONENT_ABILITY_SWEEP_OPERATION,
                        reason="auth check",
                    )
                self.assertEqual(before_hash, authoritative_state_hash(engine.state))

        # Transaction rollback on hook exception preserves exact prior state hash.
        def failing_hook(_host, item):
            if item.ref == "O1":
                raise RuntimeError("injected replacement failure")
            return False

        with self.assertRaises(RuntimeError):
            counter_all_opponent_abilities(
                engine,
                actor="A",
                reason="rollback check",
                replacement_hook=failing_hook,
            )
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

    def test_m28_opponent_ability_sweep_replay_load_hash_determinism(self):
        engine_a = _make_engine("m28-sweep-replay")
        for idx, (kind, seat) in enumerate(
            (
                ("spell", "B"),
                ("activated_ability", "A"),
                ("activated_ability", "B"),
                ("triggered_ability", "C"),
                ("triggered_ability", "D"),
            ),
            start=1,
        ):
            _push_stack_item(
                engine_a,
                stack_id=f"r{idx}",
                ref=f"R{idx}",
                kind=kind,
                controller=seat,
            )
        engine_b = _round_trip_engine(engine_a)
        self.assertEqual(
            authoritative_state_hash(engine_a.state),
            authoritative_state_hash(engine_b.state),
        )
        out_a = apply_counter_opponent_abilities(
            engine_a,
            opponent_ability_sweep_effect(),
            actor="A",
            operation=OPPONENT_ABILITY_SWEEP_OPERATION,
            reason="replay sweep",
        )
        out_b = apply_counter_opponent_abilities(
            engine_b,
            opponent_ability_sweep_effect(),
            actor="A",
            operation=OPPONENT_ABILITY_SWEEP_OPERATION,
            reason="replay sweep",
        )
        self.assertEqual(out_a, out_b)
        self.assertEqual(
            authoritative_state_hash(engine_a.state),
            authoritative_state_hash(engine_b.state),
        )
        # Round-trip post-resolution checkpoint preserves hash identically.
        reloaded = _round_trip_engine(engine_a)
        self.assertEqual(
            authoritative_state_hash(engine_a.state),
            authoritative_state_hash(reloaded.state),
        )
        # Ensure direct counter_stack_item import remains verified for non-sweep paths.
        _push_stack_item(reloaded, stack_id="rx", ref="RX", kind="spell", controller="B")
        counter_stack_item(reloaded, "RX", reason="direct", countered_by="A")
        self.assertFalse(any(i.ref == "RX" for i in reloaded.state.stack))


class AlternatePtPumpTests(unittest.TestCase):
    def test_m28_alternate_pt_pump_template_strict_and_fail_closed(self):
        result = alternate_pt_pump_template(
            "Target creature gets +2/-2 or -2/+2 until end of turn."
        )
        self.assertIsNotNone(result)
        template_id, effects, target_schema, mechanics = result
        self.assertEqual(ALTERNATE_PT_PUMP_TEMPLATE, template_id)
        self.assertEqual((alternate_pt_pump_effect(2),), effects)
        self.assertEqual(alternate_pt_target_schema(), target_schema)
        self.assertIn(ALTERNATE_PT_PUMP_MECHANIC, mechanics)

        # Other symmetric positive integers are supported generically.
        for magnitude in (1, 3, 4):
            matched = alternate_pt_pump_template(
                f"target creature gets +{magnitude}/-{magnitude} or -{magnitude}/+{magnitude} until end of turn."
            )
            self.assertIsNotNone(matched)
            self.assertEqual((alternate_pt_pump_effect(magnitude),), matched[1])

        self.assertEqual(
            result,
            turned_face_up_stack_or_choice_pump_template(
                "Target creature gets +2/-2 or -2/+2 until end of turn."
            ),
        )

        # Strictly fail closed on every unsupported wording variant.
        for bad in (
            "",
            "Target creature gets +2/-2 or -2/+2 until end of turn",
            "Target creature gets +2/-1 or -2/+2 until end of turn.",
            "Target creature gets +2/-2 or -3/+3 until end of turn.",
            "Target creature gets +0/-0 or -0/+0 until end of turn.",
            "Target creature gets +2/-2 or +2/+2 until end of turn.",
            "Target creature gets +2/-2 until end of turn.",
            "Target creature you control gets +2/-2 or -2/+2 until end of turn.",
            "Another target creature gets +2/-2 or -2/+2 until end of turn.",
            "Two target creatures get +2/-2 or -2/+2 until end of turn.",
            "You may have target creature get +2/-2 or -2/+2 until end of turn.",
            "Target creature gets +2/-2 or -2/+2 until your next turn.",
            "Target creature gets +2/-2 or -2/+2 until end of turn. Draw a card.",
            "Target creature gets +100/-100 or -100/+100 until end of turn.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(alternate_pt_pump_template(bad))

    def test_m28_alternate_pt_pump_capabilities_and_descriptor_fail_closed(self):
        valid = alternate_pt_pump_effect(2)
        schema = alternate_pt_target_schema()
        self.assertEqual(2, validate_alternate_pt_pump_effect(valid))
        self.assertEqual(
            ALTERNATE_PT_PUMP_DEPENDENCIES,
            alternate_pt_pump_node_capabilities(
                effects=(valid,),
                target_schema=schema,
                mechanic_ids={ALTERNATE_PT_PUMP_MECHANIC},
            ),
        )
        self.assertEqual(
            (),
            alternate_pt_pump_node_capabilities(
                effects=(valid,),
                target_schema={**schema, "count": True},
                mechanic_ids={ALTERNATE_PT_PUMP_MECHANIC},
            ),
        )
        self.assertEqual(
            (),
            alternate_pt_pump_node_capabilities(
                effects=(valid,),
                target_schema=schema,
                mechanic_ids={"cr-611-continuous-effects"},
            ),
        )

        bool_branch = alternate_pt_pump_effect(1)
        bool_branch["then_by_choice"]["+1/-1"][0]["power"] = True
        for malformed in (
            {**valid, "extra": 1},
            {**valid, "player": "A"},
            {**valid, "prompt": "Wrong prompt."},
            {**valid, "options": valid["options"][:1]},
            bool_branch,
        ):
            with self.subTest(malformed=malformed):
                with self.assertRaises(ValueError):
                    validate_alternate_pt_pump_effect(malformed)

        program = SimpleNamespace(
            effects=(valid,),
            handlers=(),
            target_schema=schema,
            trigger_limit=None,
            capability_dependencies=(ALTERNATE_PT_PUMP_CAPABILITY,),
            coverage=(ALTERNATE_PT_PUMP_MECHANIC,),
        )
        self.assertEqual(
            ALTERNATE_PT_PUMP_DEPENDENCIES,
            alternate_pt_pump_program_dependencies(program),
        )
        with self.assertRaises(ValueError):
            alternate_pt_pump_program_dependencies(replace_ns(program, target_schema=None))

    def test_m28_alternate_pt_pump_both_branches_layer7c_and_eot_expiry(self):
        for choice, expected_pt in (("+2/-2", (5, 1)), ("-2/+2", (1, 5))):
            with self.subTest(choice=choice):
                engine = _make_engine(f"m28-pump-{choice}")
                target = _add_creature(engine, object_id="c1", ref="C1", owner="B", power="3", toughness="3")
                delta = resolve_alternate_pt_pump(
                    engine,
                    actor="A",
                    controller="A",
                    target_ref=target.ref,
                    magnitude=2,
                    choice=choice,
                    reason="test alt pump",
                )
                expected_delta = (2, -2) if choice == "+2/-2" else (-2, 2)
                self.assertEqual(expected_delta, delta)
                self.assertEqual(1, len(engine.state.continuous_effects))
                ce = engine.state.continuous_effects[0]
                self.assertEqual(Layer.POWER_TOUGHNESS, ce.layer)
                self.assertEqual("7c", ce.sublayer)
                self.assertEqual(ContinuousEffectDuration.UNTIL_END_OF_TURN, ce.duration)
                self.assertEqual(
                    list(expected_pt),
                    [
                        engine._numeric_stat(target.object_id, "power"),
                        engine._numeric_stat(target.object_id, "toughness"),
                    ],
                )
                # EOT cleanup removes the Layer 7c effect and restores 3/3.
                expired = expire_end_of_turn_continuous_effects(engine.state)
                self.assertEqual(1, expired)
                self.assertEqual([], engine.state.continuous_effects)
                self.assertEqual(
                    [3, 3],
                    [
                        engine._numeric_stat(target.object_id, "power"),
                        engine._numeric_stat(target.object_id, "toughness"),
                    ],
                )

    def test_m28_alternate_pt_pump_no_silent_default_and_wrong_actor_preserves_hash(self):
        engine = _make_engine("m28-pump-auth")
        target = _add_creature(engine, object_id="c1", ref="C1", owner="B", power="3", toughness="3")
        before_hash = authoritative_state_hash(engine.state)

        for bad_actor, bad_choice in (
            ("B", "+2/-2"),
            ("C", "-2/+2"),
            ("Z", "+2/-2"),
            ("A", None),
            ("A", ""),
            ("A", "+2/+2"),
            ("A", "-1/+1"),
            ("A", 1),
        ):
            with self.subTest(bad_actor=bad_actor, bad_choice=bad_choice):
                with self.assertRaises(GameRuleError):
                    resolve_alternate_pt_pump(
                        engine,
                        actor=bad_actor,
                        controller="A",
                        target_ref=target.ref,
                        magnitude=2,
                        choice=bad_choice,
                    )
                self.assertEqual(before_hash, authoritative_state_hash(engine.state))
                self.assertEqual([], engine.state.continuous_effects)

    def test_m28_alternate_pt_pump_fizzles_on_departed_phased_or_noncreature(self):
        for case, kwargs in (
            ("graveyard", {"zone": "graveyard", "phased_out": False, "type_line": "Creature — Beast"}),
            ("phased_out", {"zone": "battlefield", "phased_out": True, "type_line": "Creature — Beast"}),
            ("noncreature", {"zone": "battlefield", "phased_out": False, "type_line": "Artifact"}),
        ):
            with self.subTest(case=case):
                engine = _make_engine(f"m28-pump-fizzle-{case}")
                target = _add_creature(engine, object_id="c1", ref="C1", owner="B", **kwargs)
                result = resolve_alternate_pt_pump(
                    engine,
                    actor="A",
                    controller="A",
                    target_ref=target.ref,
                    magnitude=2,
                    choice="+2/-2",
                )
                self.assertIsNone(result)
                self.assertEqual([], engine.state.continuous_effects)

    def test_m28_alternate_pt_pump_requires_canonical_continuous_effects_ledger(self):
        engine = _make_engine("m28-pump-no-ledger")
        target = _add_creature(engine, object_id="c1", ref="C1", owner="B")
        engine.state.continuous_effects = None
        with self.assertRaises(GameRuleError):
            resolve_alternate_pt_pump(
                engine,
                actor="A",
                controller="A",
                target_ref=target.ref,
                magnitude=2,
                choice="-2/+2",
            )

    def test_m28_alternate_pt_pump_choose_option_handler_integration(self):
        handler = ChooseOptionHandler()
        engine = _make_engine("m28-pump-handler")
        target = _add_creature(engine, object_id="c1", ref="C1", owner="B")
        item = _push_stack_item(
            engine,
            stack_id="st1",
            ref="ST1",
            kind="triggered_ability",
            controller="A",
            targets=[target.ref],
            context={"currently_resolving": True},
        )
        effect = alternate_pt_pump_effect(2, card_ref=target.ref)
        query = engine._semantic_choice_query("A", effect=effect, stack_item=item)
        prep_ctx = SimpleNamespace(
            actor="A",
            stack_ref="ST1",
            stack_controller="A",
            stack_label="alt pump trigger",
            source_ref="SRC1",
            query=query,
        )
        prepared = handler.prepare(FrozenMap(effect), prep_ctx)
        self.assertIsNotNone(prepared.request)
        self.assertEqual(ALTERNATE_PT_PUMP_PROMPT, prepared.request.prompt)
        self.assertEqual(("+2/-2", "-2/+2"), prepared.request.choice.legal_values)

        frame = SemanticChoiceFrame(
            semantic_program_id="trigger:alt-pump",
            semantic_program_version=1,
            stack_object="ST1",
            instruction_pointer=0,
            controller="A",
        )
        continuation = SemanticChoiceContinuation(
            handler_id=handler.handler_id,
            handler_version=handler.schema_version,
            stack_ref="ST1",
            effect=prepared.continuation_effect,
            remaining=(),
            destination=None,
            note="alt pump trigger",
            semantic_frame=frame,
        )
        # Invalid option is rejected cleanly.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"choice": "+2/+2"}, query)

        # Both legal branches prepend the exact Layer 7c modify_stats_until_end_of_turn leaf.
        for chosen, p_delta, t_delta in (("+2/-2", 2, -2), ("-2/+2", -2, 2)):
            completed = handler.complete(continuation, {"choice": chosen}, query)
            self.assertEqual(1, len(completed.prepend_effects))
            self.assertEqual(
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": target.ref,
                    "power": p_delta,
                    "toughness": t_delta,
                },
                dict(completed.prepend_effects[0]),
            )

    def test_m28_alternate_pt_pump_replay_load_and_rollback_hash(self):
        engine_a = _make_engine("m28-pump-replay")
        target_a = _add_creature(engine_a, object_id="c1", ref="C1", owner="C", power="2", toughness="4")
        engine_b = _round_trip_engine(engine_a)
        self.assertEqual(
            authoritative_state_hash(engine_a.state),
            authoritative_state_hash(engine_b.state),
        )
        out_a = resolve_alternate_pt_pump(
            engine_a,
            actor="A",
            controller="A",
            target_ref=target_a.ref,
            magnitude=2,
            choice="+2/-2",
        )
        out_b = resolve_alternate_pt_pump(
            engine_b,
            actor="A",
            controller="A",
            target_ref=target_a.ref,
            magnitude=2,
            choice="+2/-2",
        )
        self.assertEqual((2, -2), out_a)
        self.assertEqual((2, -2), out_b)
        self.assertEqual(
            authoritative_state_hash(engine_a.state),
            authoritative_state_hash(engine_b.state),
        )
        reloaded = _round_trip_engine(engine_a)
        self.assertEqual(
            authoritative_state_hash(engine_a.state),
            authoritative_state_hash(reloaded.state),
        )
        self.assertEqual(
            [4, 2],
            [
                reloaded._numeric_stat(target_a.object_id, "power"),
                reloaded._numeric_stat(target_a.object_id, "toughness"),
            ],
        )


class SourceTurnedFaceUpHookTests(unittest.TestCase):
    def test_m28_bound_source_turned_face_up_hook_routing(self):
        valid_sweep_binding = SimpleNamespace(
            event=SimpleNamespace(value=TURN_FACE_UP_EVENT),
            variant="source_turned_face_up",
            body="Counter all abilities your opponents control.",
        )
        matched_sweep = bound_source_turned_face_up_stack_or_choice_pump_result(
            valid_sweep_binding,
            valid_sweep_binding.body,
        )
        self.assertIsNotNone(matched_sweep)
        self.assertTrue(matched_sweep[1])
        self.assertEqual(OPPONENT_ABILITY_SWEEP_TEMPLATE, matched_sweep[0][0])

        valid_pump_binding = SimpleNamespace(
            event=SimpleNamespace(value=TURN_FACE_UP_EVENT),
            variant="source_turned_face_up",
            body="target creature gets +2/-2 or -2/+2 until end of turn.",
        )
        matched_pump = bound_source_turned_face_up_stack_or_choice_pump_result(
            valid_pump_binding,
            valid_pump_binding.body,
        )
        self.assertIsNotNone(matched_pump)
        self.assertTrue(matched_pump[1])
        self.assertEqual(ALTERNATE_PT_PUMP_TEMPLATE, matched_pump[0][0])

        # Wrong variant, wrong event, or mismatched body must return None.
        for bad_binding in (
            replace_ns(valid_sweep_binding, variant="controlled_permanent_turned_face_up"),
            replace_ns(valid_sweep_binding, event=SimpleNamespace(value="permanent.enter")),
            replace_ns(valid_pump_binding, body="target creature gets +2/-2 until end of turn."),
        ):
            self.assertIsNone(
                bound_source_turned_face_up_stack_or_choice_pump_result(
                    bad_binding,
                    bad_binding.body,
                )
            )
        self.assertIsNone(
            bound_source_turned_face_up_stack_or_choice_pump_result(
                valid_sweep_binding,
                "different body.",
            )
        )


def replace_ns(ns: SimpleNamespace, **kwargs) -> SimpleNamespace:
    data = dict(vars(ns))
    data.update(kwargs)
    return SimpleNamespace(**data)


if __name__ == "__main__":
    unittest.main()
