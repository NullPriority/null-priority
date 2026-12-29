"""Focused tests for neutral source turn-face-up trigger compiler templates.

Verifies the three closed neutral templates in
``quorune.compiler.turned_face_up_effect_templates`` together with the existing
runtime helpers in ``quorune.rules.p2_morph_flip_triggers`` across all evidence
dimensions: positive, negative, interaction, multiplayer, replay, privacy,
mutation, rollback, and property checks.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.turned_face_up_effect_templates import (
    CAPABILITY_COUNTER_EXILE_FREE_CAST,
    CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
    CAPABILITY_RETARGET_SINGLE_TARGET,
    COUNTER_EXILE_FREE_CAST_CAPABILITIES,
    COUNTER_EXILE_FREE_CAST_MECHANIC,
    COUNTER_EXILE_FREE_CAST_TEMPLATE,
    OPTIONAL_CONTROL_EXCHANGE_CAPABILITIES,
    OPTIONAL_CONTROL_EXCHANGE_MECHANIC,
    OPTIONAL_CONTROL_EXCHANGE_TEMPLATE,
    RETARGET_SINGLE_TARGET_CAPABILITIES,
    RETARGET_SINGLE_TARGET_MECHANIC,
    RETARGET_SINGLE_TARGET_TEMPLATE,
    SOURCE_TURNED_FACE_UP_VARIANT,
    SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD,
    SOURCE_TURN_UP_COUNTER_EXILE_FIELD,
    SOURCE_TURN_UP_RETARGET_FIELD,
    TURN_FACE_UP_EVENT,
    binding_kind_for_effect,
    counter_exile_free_cast_effect,
    counter_exile_free_cast_schema,
    optional_control_exchange_effect,
    optional_control_exchange_schema,
    retarget_single_target_effect,
    retarget_single_target_schema,
    source_turn_up_event_condition,
    source_turned_face_up_effect_template,
    source_turned_face_up_node_capabilities,
    source_turned_face_up_runtime_dependencies,
    validate_source_turn_up_effect,
    validate_source_turn_up_runtime_binding,
)
from quorune.errors import GameRuleError
from quorune.impulse_access import current_temporary_play_permission, temporary_play_permission_is_current
from quorune.model import CardInstance, GameState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.replacement.immutable import freeze_value
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
from quorune.rules.p2_morph_flip_triggers import (
    MorphFlipTriggerBinding,
    MorphFlipTriggerKind,
    collect_morph_flip_triggers,
    project_morph_face_down_privacy,
    project_morph_flip_trigger_options,
    resolve_chromeshell_control_exchange,
    resolve_kheru_spellsnatcher,
    resolve_morph_flip_trigger,
    resolve_willbender_retarget,
)


PINNED_DB_DEFAULT = Path(r"F:\NullPriority-development\night-1221\pinned-bulk.sqlite3")
COMPACT_F6_DB_DEFAULT = Path(
    r"F:\NullPriority-development\pr617-integration-evidence\arc29\compact-f6.sqlite3"
)
EXPECTED_PINNED_SHA = "0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813"

TARGET_ORACLE_IDS = (
    "0aae277e-e58e-4115-b5fd-0459451e17ec",
    "8cbac2e8-5755-433b-9f42-7fd5c214aab3",
    "c01411e0-77b2-4e65-a369-5dbe13745769",
)

RETARGET_LINE = (
    "When this creature is turned face up, "
    "change the target of target spell or ability with a single target."
)
EXCHANGE_LINE = (
    "When this creature is turned face up, "
    "you may exchange control of target creature you control "
    "and target creature an opponent controls."
)
COUNTER_EXILE_LINE = (
    "When this creature is turned face up, "
    "counter target spell. If that spell is countered this way, exile it instead of "
    "putting it into its owner's graveyard. You may cast that card without paying "
    "its mana cost for as long as it remains exiled."
)
COUNTER_EXILE_REMINDER_LINE = COUNTER_EXILE_LINE + " (If it has X in its mana cost, X is 0.)"

_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)


def _oracle_source_sha256(path: Path) -> str | None:
    conn = sqlite3.connect(path)
    try:
        row = conn.execute(
            "SELECT value FROM metadata WHERE key = 'oracle_source_sha256'"
        ).fetchone()
    finally:
        conn.close()
    return str(row[0]) if row else None


class _FakeProgram:
    """Minimal immutable program stub for runtime dependency validation tests."""

    def __init__(
        self,
        *,
        event: str = TURN_FACE_UP_EVENT,
        active_zone: str = "battlefield",
        event_condition=None,
        effects=(),
        target_schema=None,
        coverage=(),
        capability_dependencies=(),
        cost_schema=None,
        handlers=(),
        trigger_limit=None,
    ) -> None:
        self.event = event
        self.active_zone = active_zone
        self.event_condition = (
            source_turn_up_event_condition() if event_condition is None else event_condition
        )
        self.effects = tuple(effects)
        self.target_schema = target_schema
        self.coverage = tuple(coverage)
        self.capability_dependencies = tuple(capability_dependencies)
        self.cost_schema = cost_schema
        self.handlers = tuple(handlers)
        self.trigger_limit = trigger_limit


class TurnedFaceUpNeutralTemplateTests(unittest.TestCase):
    """Compiler-layer neutrality, contract, and fail-closed validation tests."""

    def test_tfu_neutral_module_contains_no_card_names_oracle_ids_or_wire_refs(self) -> None:
        source_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "turned_face_up_effect_templates.py"
        )
        text = source_path.read_text(encoding="utf-8")
        lowered = text.casefold()
        for forbidden in (
            "willbender",
            "chromeshell",
            "kheru",
            "spellsnatcher",
            "bane of the living",
            "spelljack",
            "p2_wire_",
            "p2_b",
        ):
            self.assertNotIn(forbidden, lowered, f"Forbidden token {forbidden!r} in neutral compiler module")
        self.assertIsNone(_UUID_RE.search(text), "Neutral compiler module must not embed Oracle IDs")

    def test_tfu_neutral_templates_match_exact_wordings_and_close_capabilities(self) -> None:
        cases = (
            (
                RETARGET_LINE,
                RETARGET_SINGLE_TARGET_TEMPLATE,
                retarget_single_target_effect(),
                retarget_single_target_schema(),
                (RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
                RETARGET_SINGLE_TARGET_CAPABILITIES,
                CAPABILITY_RETARGET_SINGLE_TARGET,
                MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM,
            ),
            (
                EXCHANGE_LINE,
                OPTIONAL_CONTROL_EXCHANGE_TEMPLATE,
                optional_control_exchange_effect(),
                optional_control_exchange_schema(),
                (
                    OPTIONAL_CONTROL_EXCHANGE_MECHANIC,
                    "fixed-optional-effect-choice",
                    "cr-115-targets",
                    "cr-611-continuous-effects",
                ),
                OPTIONAL_CONTROL_EXCHANGE_CAPABILITIES,
                CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
                MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE,
            ),
            (
                COUNTER_EXILE_LINE,
                COUNTER_EXILE_FREE_CAST_TEMPLATE,
                counter_exile_free_cast_effect(),
                counter_exile_free_cast_schema(),
                (COUNTER_EXILE_FREE_CAST_MECHANIC, "counter", "cr-115-targets"),
                COUNTER_EXILE_FREE_CAST_CAPABILITIES,
                CAPABILITY_COUNTER_EXILE_FREE_CAST,
                MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST,
            ),
            (
                COUNTER_EXILE_REMINDER_LINE,
                COUNTER_EXILE_FREE_CAST_TEMPLATE,
                counter_exile_free_cast_effect(),
                counter_exile_free_cast_schema(),
                (COUNTER_EXILE_FREE_CAST_MECHANIC, "counter", "cr-115-targets"),
                COUNTER_EXILE_FREE_CAST_CAPABILITIES,
                CAPABILITY_COUNTER_EXILE_FREE_CAST,
                MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST,
            ),
        )
        for line, exp_tmpl, exp_eff, exp_schema, exp_mechs, exp_caps, exp_cap_id, exp_kind in cases:
            with self.subTest(template=exp_tmpl, reminder="X is 0" in line):
                binding = fixed_counter_trigger_binding(line, card_name="Generic Subject")
                self.assertIsNotNone(binding)
                compiled = source_turned_face_up_effect_template(binding, binding.body)
                self.assertIsNotNone(compiled)
                tmpl, effects, schema, mechanics = compiled
                self.assertEqual(exp_tmpl, tmpl)
                self.assertEqual((exp_eff,), effects)
                self.assertEqual(exp_schema, schema)
                self.assertEqual(exp_mechs, mechanics)
                self.assertEqual(exp_kind, validate_source_turn_up_effect(freeze_value(effects[0])))
                self.assertEqual(exp_kind, binding_kind_for_effect(effects[0]))
                caps = source_turned_face_up_node_capabilities(
                    effects=effects, target_schema=schema, mechanic_ids=mechanics
                )
                self.assertEqual(exp_caps, caps)
                self.assertIn(exp_cap_id, caps)
                program = _FakeProgram(
                    effects=effects,
                    target_schema=schema,
                    coverage=mechanics,
                    capability_dependencies=caps,
                )
                self.assertEqual(exp_caps, source_turned_face_up_runtime_dependencies(program))
                rt_binding = MorphFlipTriggerBinding(
                    kind=exp_kind.value,
                    capability_id=exp_cap_id,
                    controller="A",
                    source_ref="SRC1",
                    source_object_id="OBJ1",
                    source_logical_object_id="LOG1",
                )
                self.assertEqual(exp_kind, validate_source_turn_up_runtime_binding(rt_binding, effects[0]))

    def test_tfu_neutral_rejects_negative_wordings_and_wrong_bindings(self) -> None:
        base = fixed_counter_trigger_binding(RETARGET_LINE, card_name="Generic Subject")
        self.assertIsNotNone(base)
        bad_bodies = (
            "change the target of target spell with a single target.",
            "change the target of target spell or ability with two targets.",
            "you may change the target of target spell or ability with a single target.",
            "exchange control of target creature you control and target creature an opponent controls.",
            "you may exchange control of two target creatures.",
            "you may exchange control of target permanent you control and target permanent an opponent controls.",
            "counter target spell.",
            "counter target spell unless its controller pays {3}.",
            (
                "counter target spell. if that spell is countered this way, exile it instead of "
                "putting it into its owner's graveyard. you may play it without paying its mana cost "
                "for as long as it remains exiled."
            ),
            (
                "counter target spell. if that spell is countered this way, exile it instead of "
                "putting it into its owner's graveyard. you may cast that card without paying its "
                "mana cost until end of turn."
            ),
        )
        for body in bad_bodies:
            with self.subTest(body=body):
                self.assertIsNone(source_turned_face_up_effect_template(base, body))

        wrong_bindings = (
            replace(base, variant="permanent_turned_face_up"),
            SimpleNamespace(
                event=base.event,
                variant=base.variant,
                active_zone="hand",
                event_condition=base.event_condition,
                body=base.body,
            ),
            SimpleNamespace(
                event=base.event,
                variant=base.variant,
                active_zone=base.active_zone,
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                body=base.body,
            ),
        )
        for wrong in wrong_bindings:
            with self.subTest(wrong=wrong):
                self.assertIsNone(source_turned_face_up_effect_template(wrong, base.body))

    def test_tfu_neutral_mutation_and_property_fail_closed_validation(self) -> None:
        # Unrelated node/program return None / ()
        self.assertIsNone(
            source_turned_face_up_node_capabilities(
                effects=({"op": "draw", "player": "$controller", "amount": 1},),
                target_schema=None,
                mechanic_ids=("cr-121-drawing-a-card",),
            )
        )
        self.assertEqual((), source_turned_face_up_runtime_dependencies(_FakeProgram(effects=({"op": "draw"},))))
        self.assertIsNone(binding_kind_for_effect({"op": "draw"}))

        # Mutating allow_land, markers, extra fields, schemas, or cost_schema fails closed
        bad_effects = (
            {**retarget_single_target_effect(), SOURCE_TURN_UP_RETARGET_FIELD: True},
            {**retarget_single_target_effect(), "extra": 1},
            {**counter_exile_free_cast_effect(), "allow_land": True},
            {**counter_exile_free_cast_effect(), "allow_land": 0},
            {**counter_exile_free_cast_effect(), SOURCE_TURN_UP_COUNTER_EXILE_FIELD: 2},
            {**counter_exile_free_cast_effect(), "destination": "hand"},
            {
                "op": "offer_optional_effect",
                "player": "$controller",
                "effects": [
                    {
                        **optional_control_exchange_effect()["effects"][0],
                        "schema_version": True,
                    }
                ],
            },
            {
                "op": "offer_optional_effect",
                "player": "$opponent",
                "effects": optional_control_exchange_effect()["effects"],
            },
            {
                "op": "offer_optional_effect",
                "player": "$controller",
                "effects": [
                    {
                        **optional_control_exchange_effect()["effects"][0],
                        SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD: False,
                    }
                ],
            },
        )
        for mutated in bad_effects:
            with self.subTest(mutated=mutated):
                with self.assertRaises(ValueError):
                    validate_source_turn_up_effect(mutated)

        # Node validator returns () on malformed shapes carrying any marker/mechanic
        self.assertEqual(
            (),
            source_turned_face_up_node_capabilities(
                effects=(retarget_single_target_effect(),),
                target_schema=retarget_single_target_schema(),
                mechanic_ids=(RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
                cost_schema={"mana": "{1}"},
            ),
        )
        self.assertEqual(
            (),
            source_turned_face_up_node_capabilities(
                effects=(retarget_single_target_effect(),),
                target_schema=counter_exile_free_cast_schema(),
                mechanic_ids=(RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
            ),
        )
        self.assertEqual(
            (),
            source_turned_face_up_node_capabilities(
                effects=(counter_exile_free_cast_effect(),),
                target_schema=counter_exile_free_cast_schema(),
                mechanic_ids=("counter", "cr-115-targets"),
            ),
        )
        self.assertEqual(
            (),
            source_turned_face_up_node_capabilities(
                effects=(retarget_single_target_effect(), {"op": "draw"}),
                target_schema=retarget_single_target_schema(),
                mechanic_ids=(RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
            ),
        )

        # Runtime dependency resolver raises on wrong event/zone/condition/handlers/limit
        for bad_program in (
            _FakeProgram(
                event="permanent.enter",
                effects=(retarget_single_target_effect(),),
                target_schema=retarget_single_target_schema(),
                coverage=(RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
            ),
            _FakeProgram(
                active_zone="hand",
                effects=(optional_control_exchange_effect(),),
                target_schema=optional_control_exchange_schema(),
                coverage=(
                    OPTIONAL_CONTROL_EXCHANGE_MECHANIC,
                    "fixed-optional-effect-choice",
                    "cr-115-targets",
                    "cr-611-continuous-effects",
                ),
            ),
            _FakeProgram(
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                effects=(counter_exile_free_cast_effect(),),
                target_schema=counter_exile_free_cast_schema(),
                coverage=(COUNTER_EXILE_FREE_CAST_MECHANIC, "counter", "cr-115-targets"),
            ),
            _FakeProgram(
                trigger_limit={"per_turn": 1},
                effects=(retarget_single_target_effect(),),
                target_schema=retarget_single_target_schema(),
                coverage=(RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
            ),
            _FakeProgram(
                handlers=({"op": "noop"},),
                effects=(retarget_single_target_effect(),),
                target_schema=retarget_single_target_schema(),
                coverage=(RETARGET_SINGLE_TARGET_MECHANIC, "cr-115-targets"),
            ),
        ):
            with self.subTest(bad_event=bad_program.event, bad_zone=bad_program.active_zone):
                with self.assertRaises(ValueError):
                    source_turned_face_up_runtime_dependencies(bad_program)

        # Binding-vs-effect kind mismatch fails closed
        mismatched = MorphFlipTriggerBinding(
            kind=MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM.value,
            capability_id=CAPABILITY_RETARGET_SINGLE_TARGET,
            controller="A",
            source_ref="SRC1",
            source_object_id="OBJ1",
            source_logical_object_id="LOG1",
        )
        with self.assertRaises(ValueError):
            validate_source_turn_up_runtime_binding(mismatched, counter_exile_free_cast_effect())

    def test_tfu_neutral_pinned_bulk_and_compact_f6_route_through_hub_hook(self) -> None:
        pinned_path = Path(os.environ.get("QUORUNE_PINNED_CARD_DB") or PINNED_DB_DEFAULT)
        if not pinned_path.is_file():
            self.skipTest(f"Pinned bulk DB missing: {pinned_path}")
        if pinned_path == PINNED_DB_DEFAULT:
            self.assertEqual(EXPECTED_PINNED_SHA, _oracle_source_sha256(pinned_path))

        from quorune.compiler import bound_trigger_result_templates as btrt
        from quorune.compiler import trigger_result_templates as trt
        from quorune.rules import special_node_shapes as sns

        orig_bound = btrt.bound_trigger_effect_template
        orig_special = sns.special_or_modal_node_capabilities

        def patched_bound(binding, body, *, card_name, effect_template, source_counter_variants):
            if (
                binding.event.value == TURN_FACE_UP_EVENT
                and binding.variant == SOURCE_TURNED_FACE_UP_VARIANT
            ):
                if matched := source_turned_face_up_effect_template(binding, body):
                    return matched, False
            return orig_bound(
                binding,
                body,
                card_name=card_name,
                effect_template=effect_template,
                source_counter_variants=source_counter_variants,
            )

        def patched_special(
            *,
            effects,
            target_schema,
            mechanics,
            mechanic_values,
            cost_schema,
            modal_mechanics,
            modal_resolver,
        ):
            turned_up = source_turned_face_up_node_capabilities(
                effects=effects,
                target_schema=target_schema,
                mechanic_ids=mechanics,
                cost_schema=cost_schema,
            )
            if turned_up is not None:
                return turned_up
            return orig_special(
                effects=effects,
                target_schema=target_schema,
                mechanics=mechanics,
                mechanic_values=mechanic_values,
                cost_schema=cost_schema,
                modal_mechanics=modal_mechanics,
                modal_resolver=modal_resolver,
            )

        expected_templates = {
            TARGET_ORACLE_IDS[0]: RETARGET_SINGLE_TARGET_TEMPLATE,
            TARGET_ORACLE_IDS[1]: OPTIONAL_CONTROL_EXCHANGE_TEMPLATE,
            TARGET_ORACLE_IDS[2]: COUNTER_EXILE_FREE_CAST_TEMPLATE,
        }

        db_paths = [pinned_path]
        if COMPACT_F6_DB_DEFAULT.is_file():
            db_paths.append(COMPACT_F6_DB_DEFAULT)

        with (
            patch.object(btrt, "bound_trigger_effect_template", side_effect=patched_bound),
            patch.object(trt, "bound_trigger_effect_template", side_effect=patched_bound),
            patch.object(sns, "special_or_modal_node_capabilities", side_effect=patched_special),
        ):
            for db_path in db_paths:
                db = CardDatabase(db_path)
                try:
                    for oid in TARGET_ORACLE_IDS:
                        rec = db.by_oracle_id(oid)
                        self.assertIsNotNone(rec, f"Missing {oid} in {db_path}")
                        ir = compile_oracle_card(rec)
                        lines = [line.strip() for line in rec.oracle_text.splitlines() if line.strip()]
                        binding = fixed_counter_trigger_binding(lines[1], card_name=rec.name)
                        self.assertIsNotNone(binding)
                        matched = source_turned_face_up_effect_template(binding, binding.body)
                        self.assertIsNotNone(matched)
                        self.assertEqual(expected_templates[oid], matched[0])
                        # Confirm line 2 moved past "trigger effect has no exact generic template"
                        residuals = [
                            r.reason
                            for face in ir.faces
                            for r in face.residuals
                            if getattr(r.span, "line", None) == 2
                        ]
                        self.assertNotIn(
                            "trigger effect has no exact generic template",
                            residuals,
                            f"{rec.name} in {db_path.name} still lacked generic template: {residuals}",
                        )
                finally:
                    db.close()


class TurnedFaceUpNeutralRuntimeTests(unittest.TestCase):
    """Runtime tests verifying neutral effect bridge + multiplayer/privacy/replay/rollback."""

    @classmethod
    def setUpClass(cls) -> None:
        pinned_path = Path(os.environ.get("QUORUNE_PINNED_CARD_DB") or PINNED_DB_DEFAULT)
        if not pinned_path.is_file():
            raise unittest.SkipTest(f"Pinned bulk DB missing: {pinned_path}")
        if pinned_path == PINNED_DB_DEFAULT:
            actual_sha = _oracle_source_sha256(pinned_path)
            if actual_sha != EXPECTED_PINNED_SHA:
                raise AssertionError(
                    f"Unexpected oracle_source_sha256: {actual_sha!r} != {EXPECTED_PINNED_SHA!r}"
                )
        cls.db = CardDatabase(pinned_path)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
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
        return session

    def place_on_battlefield(
        self,
        session,
        *,
        name: str,
        ref: str,
        owner: str,
        controller: str | None = None,
        face_down: bool = False,
        phased_out: bool = False,
    ) -> CardInstance:
        engine = session.engine
        rec = self.db.lookup(name)
        self.assertIsNotNone(rec, f"Missing card {name!r} in pinned bulk DB")
        ctrl = controller or owner
        annotations = {}
        if face_down:
            annotations[MORPH_FACE_DOWN_ANNOTATION] = dict(face_down_characteristics("morph"))
        card = CardInstance(
            object_id=ref,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            owner=owner,
            controller=ctrl,
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            face_down=face_down,
            phased_out=phased_out,
            known_to=[owner] if face_down else list(engine.seats),
            revealed_to=[] if face_down else list(engine.seats),
            annotations=annotations,
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[ctrl].zones["battlefield"].append(card.object_id)
        return card

    def place_spell_on_stack(
        self,
        session,
        *,
        name: str,
        ref: str,
        controller: str,
        targets: list[str],
        kind: str = "spell",
        uncounterable: bool = False,
    ) -> tuple[CardInstance | None, StackItem]:
        engine = session.engine
        card = None
        card_object_id = None
        if kind == "spell":
            rec = self.db.lookup(name)
            self.assertIsNotNone(rec, f"Missing card {name!r} in pinned bulk DB")
            card = CardInstance(
                object_id=f"CARD-{ref}",
                ref=f"CARD-{ref}",
                oracle_id=rec.oracle_id,
                printed_name=rec.name,
                owner=controller,
                controller=controller,
                zone="stack",
                zone_timestamp=engine._next_zone_timestamp(),
                known_to=list(engine.seats),
                revealed_to=list(engine.seats),
            )
            engine.state.cards[card.object_id] = card
            card_object_id = card.object_id
        context: dict = {"target_groups": {"default": list(targets)}}
        if uncounterable:
            context["cant_be_countered"] = True
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind=kind,
            controller=controller,
            label=name,
            card_object_id=card_object_id,
            targets=list(targets),
            visibility=list(engine.seats),
            context=context,
        )
        engine.state.stack.append(item)
        return card, item

    def _flip_binding(self, session, card: CardInstance, *, seat: str = "A") -> MorphFlipTriggerBinding:
        engine = session.engine
        card.face_down = False
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        descs = collect_morph_flip_triggers(
            engine,
            {
                "event": TURN_FACE_UP_EVENT,
                "object_id": card.object_id,
                "card": card.ref,
                "logical_object_id": card.logical_object_id,
                "controller": seat,
            },
        )
        self.assertEqual(1, len(descs))
        return MorphFlipTriggerBinding.from_dict(descs[0]["binding"])

    def test_tfu_retarget_multiplayer_privacy_and_rollback(self) -> None:
        session = self.session(2801, players=4)
        engine = session.engine
        seats = list(engine.seats)
        source = self.place_on_battlefield(session, name="Willbender", ref="WB-M28", owner="A", face_down=True)
        self.place_on_battlefield(session, name="Grizzly Bears", ref="BEAR-A", owner="A")
        self.place_on_battlefield(session, name="Hill Giant", ref="GIANT-C", owner=seats[2])
        _, spell = self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="BOLT-M28", controller=seats[1], targets=["BEAR-A"]
        )

        # Face-down privacy before turning up
        opp_view = project_morph_face_down_privacy(engine, source, viewer_seat=seats[2])
        self.assertTrue(opp_view["redacted"])
        self.assertEqual("", opp_view["name"])
        ctrl_view = project_morph_face_down_privacy(engine, source, viewer_seat="A")
        self.assertFalse(ctrl_view["redacted"])
        self.assertTrue(ctrl_view["has_morph_flip_trigger"])

        binding = self._flip_binding(session, source)
        self.assertEqual(
            MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM,
            validate_source_turn_up_runtime_binding(binding, retarget_single_target_effect()),
        )

        # Trigger options privacy
        self.assertEqual((spell.ref,), project_morph_flip_trigger_options(engine, binding, viewer_seat="A")["eligible_targets"])
        self.assertFalse(project_morph_flip_trigger_options(engine, binding, viewer_seat=seats[3])["can_choose"])
        self.assertEqual((), project_morph_flip_trigger_options(engine, binding, viewer_seat=seats[3])["eligible_targets"])

        # Rejected retargets leave state untouched (rollback)
        before_hash = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(engine, binding, stack_ref=spell.ref, new_target_ref="BEAR-A")
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(engine, binding, stack_ref=spell.ref, new_target_ref=spell.ref)
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(
                engine, binding, stack_ref=spell.ref, new_target_ref="GIANT-C", legal_new_targets=("BEAR-A",)
            )
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertEqual(["BEAR-A"], spell.targets)

        # Valid retarget across 4-seat table
        res = resolve_morph_flip_trigger(engine, binding, stack_ref=spell.ref, new_target_ref="GIANT-C")
        self.assertEqual(spell.ref, res)
        self.assertEqual(["GIANT-C"], spell.targets)

    def _clone_from_envelope(self, seed: int, env: dict):
        clone = self.session(seed, players=4)
        clone.engine.state = GameState.from_dict(deepcopy(env["state"]))
        return clone

    def test_tfu_retarget_interaction_disappearing_stack_and_replay(self) -> None:
        base = self.session(2802, players=4)
        seats = list(base.engine.seats)
        source = self.place_on_battlefield(base, name="Willbender", ref="WB-R", owner="A", face_down=True)
        self.place_on_battlefield(base, name="Grizzly Bears", ref="B1", owner="A")
        self.place_on_battlefield(base, name="Hill Giant", ref="G1", owner=seats[3])
        _, ability = self.place_spell_on_stack(
            base,
            name="Lightning Bolt",
            ref="AB-R",
            controller=seats[2],
            targets=["B1"],
            kind="activated_ability",
        )
        base_env = checkpoint_envelope(base.engine.state)

        def run_from_checkpoint():
            clone = self._clone_from_envelope(2802, base_env)
            engine = clone.engine
            clone_source = engine.state.cards[source.object_id]
            binding = self._flip_binding(clone, clone_source)
            # Disappeared stack item is a clean no-op
            self.assertEqual("", resolve_willbender_retarget(engine, binding, stack_ref="MISSING", new_target_ref="G1"))
            resolve_willbender_retarget(engine, binding, stack_ref=ability.ref, new_target_ref="G1")
            digest = authoritative_state_hash(engine.state)
            env = checkpoint_envelope(engine.state)
            reloaded = GameState.from_dict(deepcopy(env["state"]))
            self.assertEqual(digest, authoritative_state_hash(reloaded))
            self.assertEqual(digest, env["state_hash"])
            clone_ab = next(item for item in engine.state.stack if item.ref == ability.ref)
            return digest, list(clone_ab.targets)

        h1, t1 = run_from_checkpoint()
        h2, t2 = run_from_checkpoint()
        self.assertEqual(h1, h2)
        self.assertEqual(["G1"], t1)
        self.assertEqual(t1, t2)

    def test_tfu_exchange_multiplayer_decline_and_revalidation_interaction(self) -> None:
        base = self.session(2803, players=4)
        seats = list(base.engine.seats)
        crab = self.place_on_battlefield(base, name="Chromeshell Crab", ref="CC-M28", owner="A", face_down=True)
        own = self.place_on_battlefield(base, name="Grizzly Bears", ref="OWN-B", owner="A")
        opp = self.place_on_battlefield(base, name="Hill Giant", ref="OPP-G", owner=seats[2])
        base_env = checkpoint_envelope(base.engine.state)

        def run_accept():
            clone = self._clone_from_envelope(2803, base_env)
            engine = clone.engine
            clone_crab = engine.state.cards[crab.object_id]
            clone_own = engine.state.cards[own.object_id]
            clone_opp = engine.state.cards[opp.object_id]
            binding = self._flip_binding(clone, clone_crab)
            self.assertEqual(
                MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE,
                validate_source_turn_up_runtime_binding(binding, optional_control_exchange_effect()),
            )
            # Privacy check on options
            self.assertEqual((), project_morph_flip_trigger_options(engine, binding, viewer_seat=seats[1])["eligible_targets"])
            # Non-boolean accept rejected cleanly
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(ValueError):
                resolve_chromeshell_control_exchange(
                    engine, binding, own_creature_ref="OWN-B", opponent_creature_ref="OPP-G", accept="yes"  # type: ignore[arg-type]
                )
            self.assertEqual(before, authoritative_state_hash(engine.state))
            moved = resolve_morph_flip_trigger(
                engine, binding, own_creature_ref="OWN-B", opponent_creature_ref="OPP-G", accept=True
            )
            self.assertEqual(("OWN-B", "OPP-G"), moved)
            self.assertEqual(seats[2], clone_own.controller)
            self.assertEqual("A", clone_opp.controller)
            digest = authoritative_state_hash(engine.state)
            env = checkpoint_envelope(engine.state)
            reloaded = GameState.from_dict(deepcopy(env["state"]))
            self.assertEqual(digest, authoritative_state_hash(reloaded))
            self.assertEqual(digest, env["state_hash"])
            return digest

        self.assertEqual(run_accept(), run_accept())

        # Decline & illegal/stale revalidation leave control untouched
        session = self.session(2804, players=4)
        engine = session.engine
        seats = list(engine.seats)
        crab = self.place_on_battlefield(session, name="Chromeshell Crab", ref="CC-D", owner="A", face_down=True)
        own = self.place_on_battlefield(session, name="Grizzly Bears", ref="OWN-D", owner="A")
        opp = self.place_on_battlefield(session, name="Hill Giant", ref="OPP-D", owner=seats[1])
        binding = self._flip_binding(session, crab)
        self.assertEqual(
            (),
            resolve_chromeshell_control_exchange(
                engine, binding, own_creature_ref="OWN-D", opponent_creature_ref="OPP-D", accept=False
            ),
        )
        self.assertEqual("A", own.controller)
        self.assertEqual(seats[1], opp.controller)
        # Same creature ref is a no-op
        self.assertEqual(
            (),
            resolve_chromeshell_control_exchange(
                engine, binding, own_creature_ref="OWN-D", opponent_creature_ref="OWN-D", accept=True
            ),
        )
        # Phased-out opponent creature cannot be exchanged
        opp.phased_out = True
        self.assertEqual(
            (),
            resolve_chromeshell_control_exchange(
                engine, binding, own_creature_ref="OWN-D", opponent_creature_ref="OPP-D", accept=True
            ),
        )
        self.assertEqual("A", own.controller)
        self.assertEqual(seats[1], opp.controller)

    def test_tfu_counter_exile_free_cast_privacy_replay_and_rollback(self) -> None:
        base = self.session(2805, players=4)
        seats = list(base.engine.seats)
        kheru = self.place_on_battlefield(
            base, name="Kheru Spellsnatcher", ref="KS-M28", owner="A", face_down=True
        )
        card, spell = self.place_spell_on_stack(
            base, name="Lightning Bolt", ref="BOLT-KS", controller=seats[2], targets=["A"]
        )
        _, ability = self.place_spell_on_stack(
            base,
            name="Lightning Bolt",
            ref="AB-KS",
            controller=seats[2],
            targets=["A"],
            kind="activated_ability",
        )
        base_env = checkpoint_envelope(base.engine.state)

        def run_from_checkpoint():
            clone = self._clone_from_envelope(2805, base_env)
            engine = clone.engine
            clone_kheru = engine.state.cards[kheru.object_id]
            clone_card = engine.state.cards[card.object_id]
            opp_view = project_morph_face_down_privacy(engine, clone_kheru, viewer_seat=seats[3])
            self.assertTrue(opp_view["redacted"])
            binding = self._flip_binding(clone, clone_kheru)
            self.assertEqual(
                MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST,
                validate_source_turn_up_runtime_binding(binding, counter_exile_free_cast_effect()),
            )
            # Only spells (never abilities) are eligible
            opts = project_morph_flip_trigger_options(engine, binding, viewer_seat="A")
            self.assertEqual((spell.ref,), opts["eligible_targets"])
            self.assertFalse(project_morph_flip_trigger_options(engine, binding, viewer_seat=seats[2])["can_choose"])

            # Rejected ability target rolls back cleanly
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(GameRuleError):
                resolve_kheru_spellsnatcher(engine, binding, stack_ref=ability.ref)
            self.assertEqual(before, authoritative_state_hash(engine.state))

            # Valid counter-exile-free-cast sets allow_land=False
            result = resolve_morph_flip_trigger(engine, binding, stack_ref=spell.ref)
            self.assertEqual(
                {"countered": True, "exiled": True, "permission_granted": True, "exiled_ref": clone_card.ref},
                result,
            )
            self.assertEqual("exile", clone_card.zone)
            perm = current_temporary_play_permission(engine.state, "A", clone_card)
            self.assertIsNotNone(perm)
            self.assertFalse(perm["allow_land"])
            self.assertTrue(perm["allow_spell"])
            self.assertTrue(perm["without_mana_cost"])
            self.assertTrue(temporary_play_permission_is_current(engine.state, "A", clone_card, perm))
            # Incarnation change invalidates permission
            clone_card.zone = "graveyard"
            self.assertFalse(temporary_play_permission_is_current(engine.state, "A", clone_card, perm))
            clone_card.zone = "exile"
            digest = authoritative_state_hash(engine.state)
            env = checkpoint_envelope(engine.state)
            reloaded = GameState.from_dict(deepcopy(env["state"]))
            self.assertEqual(digest, authoritative_state_hash(reloaded))
            self.assertEqual(digest, env["state_hash"])
            return digest

        self.assertEqual(run_from_checkpoint(), run_from_checkpoint())

    def test_tfu_counter_exile_uncounterable_and_copy_interactions(self) -> None:
        session = self.session(2806, players=4)
        engine = session.engine
        seats = list(engine.seats)
        kheru = self.place_on_battlefield(
            session, name="Kheru Spellsnatcher", ref="KS-I", owner="A", face_down=True
        )
        card, uncounterable = self.place_spell_on_stack(
            session,
            name="Lightning Bolt",
            ref="UNC-KS",
            controller=seats[1],
            targets=["A"],
            uncounterable=True,
        )
        _, spell_copy = self.place_spell_on_stack(
            session,
            name="Lightning Bolt",
            ref="CPY-KS",
            controller=seats[1],
            targets=["A"],
            kind="spell_copy",
        )
        binding = self._flip_binding(session, kheru)

        unc_res = resolve_kheru_spellsnatcher(engine, binding, stack_ref=uncounterable.ref)
        self.assertEqual(
            {"countered": False, "exiled": False, "permission_granted": False, "exiled_ref": None},
            unc_res,
        )
        self.assertEqual("stack", card.zone)
        self.assertIsNone(current_temporary_play_permission(engine.state, "A", card))

        copy_res = resolve_kheru_spellsnatcher(engine, binding, stack_ref=spell_copy.ref)
        self.assertEqual(
            {"countered": True, "exiled": False, "permission_granted": False, "exiled_ref": None},
            copy_res,
        )


if __name__ == "__main__":
    unittest.main()
