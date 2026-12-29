"""Focused tests for neutral self-spell creature-type-count cost reduction owner."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from common import resolve_pinned_card_db
from engine_card_fixture_support import attach_engine_record_card
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.creature_type_cost_reduction_templates import (
    compile_creature_type_cost_reduction_nodes,
    creature_type_cost_reduction_template,
    parse_creature_type_cost_reduction,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.record import authoritative_state_hash
from quorune.rules import creature_type_cost_reduction as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner


TARGET_ORACLE_ID = "65d9b8b6-5215-4037-8e50-e0ca80c5dc9e"
EXACT_LINE = (
    "This spell costs {1} less to cast for each creature type among creatures you control. "
    "This effect can't reduce the amount of mana this spell costs by more than {5}."
)
UNCAPPED_LINE = (
    "This spell costs {1} less to cast for each creature type among creatures you control."
)
PRIVATE_SENTINEL_NAME = "Veiled Specimen 9C4D"
PRIVATE_SENTINEL_OID = "99999999-7777-6666-5555-444444444444"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _synthetic_record(
    *,
    oracle_id: str,
    name: str,
    type_line: str = "Creature — Human",
    mana_cost: str = "{1}{W}",
    mana_value: float = 2.0,
    oracle_text: str = "",
    power: str | None = "2",
    toughness: str | None = "2",
    colors: tuple[str, ...] = ("W",),
    keywords: tuple[str, ...] = (),
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=mana_value,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=colors,
        color_identity=colors,
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2022-06-10",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class _TestSemantics:
    """Minimal semantics lookup for exercising the owner before hub wiring."""

    def __init__(self, programs: dict[str, list[SimpleNamespace]]) -> None:
        self._by_oracle = {k: tuple(v) for k, v in programs.items()}

    def runtime_handler_programs_for_oracle(
        self,
        oracle_id: str,
        *,
        active_zone: str,
        event: str,
    ) -> tuple[SimpleNamespace, ...]:
        return tuple(
            program
            for program in self._by_oracle.get(oracle_id, ())
            if program.active_zone == active_zone and program.event == event
        )


class _ReductionHostAdapter:
    """Delegates authoritative state, type parsing, and Layer-4 data to CommanderEngine."""

    def __init__(
        self,
        engine,
        *,
        semantics: _TestSemantics,
        trusted_keys: set[str],
    ) -> None:
        self.engine = engine
        self.state = engine.state
        self.semantics = semantics
        self._trusted_keys = trusted_keys

    def _effective_card_data(self, card):
        return self.engine._effective_card_data(card)

    def _type_parts(self, type_line: str):
        return self.engine._type_parts(type_line)

    def semantic_program_is_current_trusted(self, program) -> bool:
        return getattr(program, "key", None) in self._trusted_keys


class CreatureTypeCostReductionUnitTests(unittest.TestCase):
    def test_template_parses_capped_and_uncapped_and_rejects_near_misses_creature_type_cost_reduction(self) -> None:
        self.assertEqual(parse_creature_type_cost_reduction(EXACT_LINE), (1, 5))
        self.assertEqual(parse_creature_type_cost_reduction(UNCAPPED_LINE), (1, None))

        for per_type, cap in ((1, 5), (2, 6), (3, None), (1, 10)):
            line = (
                f"This spell costs {{{per_type}}} less to cast for each creature type among creatures you control."
                if cap is None
                else f"This spell costs {{{per_type}}} less to cast for each creature type among creatures you control. "
                f"This effect can't reduce the amount of mana this spell costs by more than {{{cap}}}."
            )
            self.assertEqual(parse_creature_type_cost_reduction(line), (per_type, cap))
            compiled = creature_type_cost_reduction_template(line)
            self.assertIsNotNone(compiled)
            template_id, descriptor, deps = compiled
            self.assertEqual(template_id, owner.TEMPLATE_ID)
            self.assertEqual(deps, owner.FULL_DEPENDENCIES)
            self.assertEqual(
                descriptor,
                owner.build_creature_type_cost_reduction_descriptor(
                    generic_per_type=per_type,
                    max_generic_reduction=cap,
                ),
            )

        # Case normalization, curly apostrophe, extra whitespace, optional trailing period
        self.assertEqual(
            parse_creature_type_cost_reduction(
                "  this spell costs {1} less to cast for each creature type among creatures you control. "
                "this effect can\u2019t reduce the amount of mana this spell costs by more than {5}  "
            ),
            (1, 5),
        )
        self.assertEqual(
            parse_creature_type_cost_reduction(
                "This spell costs {1} less to cast for each creature type among creatures you control"
            ),
            (1, None),
        )

        # Near-miss / unsupported wordings fail closed
        for bad in (
            "",
            "This spell costs {0} less to cast for each creature type among creatures you control.",
            "This spell costs {X} less to cast for each creature type among creatures you control.",
            "This spell costs {W} less to cast for each creature type among creatures you control.",
            "This spell costs {1}{W} less to cast for each creature type among creatures you control.",
            "This spell costs {1} less to cast for each creature you control.",
            "This spell costs {1} less to cast for each creature type among permanents you control.",
            "This spell costs {1} less to cast for each creature type among creatures opponents control.",
            "This spell costs {1} less to cast for each creature type among creatures in your graveyard.",
            "This spell costs {1} less to cast for each card type among cards in your graveyard.",
            "This spell costs {1} less to cast for each basic land type among lands you control.",
            "This spell costs {1} less to cast for each creature type among creatures you control. "
            "This effect can't reduce the amount of mana this spell costs by more than {0}.",
            "This spell costs {1} less to cast for each creature type among creatures you control. "
            "This effect can't reduce the amount of mana this spell costs by more than {X}.",
            "This spell costs {1} less to cast for each creature type among creatures you control. "
            "This effect can't reduce the amount of mana this spell costs by more than {W}.",
            f"{EXACT_LINE} Draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_creature_type_cost_reduction(bad))
                self.assertIsNone(creature_type_cost_reduction_template(bad))

    def test_oracle_db_text_matches_template_creature_type_cost_reduction(self) -> None:
        db_path = _active_card_db_path()
        if not db_path.is_file():
            self.skipTest(f"Card DB not available at {db_path}")
        db = CardDatabase(db_path)
        try:
            try:
                record = db.by_oracle_id(TARGET_ORACLE_ID)
            except KeyError:
                self.skipTest(f"Oracle {TARGET_ORACLE_ID} not present in {db_path.name}")
            lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
            self.assertIn(EXACT_LINE, lines)
            compiled = creature_type_cost_reduction_template(EXACT_LINE)
            self.assertIsNotNone(compiled)
            self.assertEqual(compiled[1]["reduction"]["generic_per_type"], 1)
            self.assertEqual(compiled[1]["reduction"]["max_generic_reduction"], 5)
        finally:
            db.close()

    def test_compile_nodes_respects_capability_registry_creature_type_cost_reduction(self) -> None:
        registry = load_default_capability_registry()
        residuals: list = []
        result = compile_creature_type_cost_reduction_nodes(
            node_id="n0",
            line=EXACT_LINE,
            material_line=EXACT_LINE,
            span=SourceSpan(0, len(EXACT_LINE), 0),
            capability_registry=registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        if registry.capability(owner.CAPABILITY_ID) is None:
            self.assertIsNone(result)
        else:
            self.assertIsNotNone(result)
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0].template_id, owner.TEMPLATE_ID)

    def test_spec_descriptor_handler_and_program_mutations_fail_closed_creature_type_cost_reduction(self) -> None:
        valid_desc = owner.build_creature_type_cost_reduction_descriptor(
            generic_per_type=1,
            max_generic_reduction=5,
        )
        handler = owner.CreatureTypeCostReductionStaticHandler()
        spec = handler.validate(valid_desc)
        self.assertEqual(handler.lower(valid_desc, None), (spec,))
        self.assertEqual(spec.reduction_for_type_count(0), 0)
        self.assertEqual(spec.reduction_for_type_count(3), 3)
        self.assertEqual(spec.reduction_for_type_count(5), 5)
        self.assertEqual(spec.reduction_for_type_count(200), 5)

        for bad_per_type in (0, -1, True, False, 1.5, "1", None):
            with self.subTest(bad_per_type=bad_per_type):
                with self.assertRaises(ValueError):
                    owner.CreatureTypeCostReductionSpec(generic_per_type=bad_per_type)

        for bad_cap in (0, -2, True, False, 2.5, "5"):
            with self.subTest(bad_cap=bad_cap):
                with self.assertRaises(ValueError):
                    owner.CreatureTypeCostReductionSpec(
                        generic_per_type=1,
                        max_generic_reduction=bad_cap,
                    )

        for bad_count in (-1, True, "3", None):
            with self.subTest(bad_count=bad_count):
                with self.assertRaises(ValueError):
                    spec.reduction_for_type_count(bad_count)

        for bad_desc in (
            None,
            {},
            {**valid_desc, "extra": 1},
            {k: v for k, v in valid_desc.items() if k != "reduction"},
            {**valid_desc, "handler_id": "other.handler.v1"},
            {**valid_desc, "schema_version": 2},
            {**valid_desc, "schema_version": True},
            {**valid_desc, "event": "characteristics.evaluate"},
            {**valid_desc, "reduction": {"schema_version": 1, "generic_per_type": 0, "max_generic_reduction": 5}},
        ):
            with self.subTest(bad_desc=bad_desc):
                with self.assertRaises(ValueError):
                    handler.validate(bad_desc)

        base_program = {
            "event": owner.EVENT,
            "active_zone": owner.ACTIVE_ZONE,
            "cost_schema": None,
            "target_schema": None,
            "handlers": (valid_desc,),
            "effects": (),
            "capability_dependencies": owner.FULL_DEPENDENCIES,
        }
        self.assertEqual(
            owner.creature_type_cost_reduction_runtime_dependencies(
                SimpleNamespace(**base_program)
            ),
            owner.FULL_DEPENDENCIES,
        )
        for mutation in (
            {"event": "characteristics.evaluate"},
            {"active_zone": "battlefield"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"effects": ({"op": "draw"},)},
            {"handlers": ()},
            {"handlers": (valid_desc, valid_desc)},
            {"handlers": ({**valid_desc, "reduction": {**valid_desc["reduction"], "max_generic_reduction": -1}},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.creature_type_cost_reduction_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )


class CreatureTypeCostReductionEngineTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self._synthetic_records: dict[str, CardRecord] = {}
        self._synthetic_oid_seq = 0
        orig_by_oracle_id = self.db.by_oracle_id
        orig_require_oracle_id = self.db.require_oracle_id

        def _by_oracle_id(oracle_id: str) -> CardRecord:
            record = self._synthetic_records.get(oracle_id)
            if record is not None:
                return record
            return orig_by_oracle_id(oracle_id)

        def _require_oracle_id(oracle_id: str) -> None:
            if oracle_id in self._synthetic_records:
                return
            orig_require_oracle_id(oracle_id)

        for attr, fn in (("by_oracle_id", _by_oracle_id), ("require_oracle_id", _require_oracle_id)):
            patcher = mock.patch.object(self.db, attr, side_effect=fn)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _register_synthetic(self, record: CardRecord) -> CardRecord:
        self._synthetic_records[record.oracle_id] = record
        return record

    def _build_spell_and_program(
        self,
        game,
        *,
        seat: str = "A",
        ref: str = "discount-spell-1",
        per_type: int = 1,
        max_reduction: int | None = 5,
        trusted: bool = True,
        face_id: str = "front",
    ):
        record = self._register_synthetic(
            _synthetic_record(
                oracle_id=TARGET_ORACLE_ID,
                name="Synthetic Self Discount Creature",
                type_line="Creature — Shapeshifter",
                mana_cost="{5}{W}{W}",
                mana_value=7.0,
                oracle_text=f"{EXACT_LINE}\nDouble strike",
                power="3",
                toughness="3",
                colors=("W",),
                keywords=("Double strike",),
            )
        )
        card = attach_engine_record_card(
            game.engine,
            record,
            seat,
            "hand",
            seq_attr="_ctcr_seq",
            id_format="ctcr-obj-{seq:06d}",
            ref=ref,
        )
        key = f"ctcr:{card.object_id}:self-cost:{face_id}"
        program = SimpleNamespace(
            key=key,
            active_zone=owner.ACTIVE_ZONE,
            event=owner.EVENT,
            provenance={"face_id": face_id},
            handlers=(
                owner.build_creature_type_cost_reduction_descriptor(
                    generic_per_type=per_type,
                    max_generic_reduction=max_reduction,
                ),
            ),
        )
        spell_program = SimpleNamespace(
            ability_id="spell:front",
            provenance={"face_id": "front"},
        )
        trusted_keys = {key} if trusted else set()
        return card, program, spell_program, trusted_keys

    def _attach_permanent(
        self,
        game,
        *,
        seat: str = "A",
        ref: str,
        type_line: str,
        name: str = "Synthetic Permanent",
        oracle_id: str | None = None,
        face_down: bool = False,
    ):
        if oracle_id is None:
            self._synthetic_oid_seq += 1
            oracle_id = f"11111111-2222-3333-4444-{self._synthetic_oid_seq:012d}"
        record = self._register_synthetic(
            _synthetic_record(
                oracle_id=oracle_id,
                name=name,
                type_line=type_line,
                mana_cost="{1}{W}",
                mana_value=2.0,
                oracle_text="",
            )
        )
        return attach_engine_record_card(
            game.engine,
            record,
            seat,
            "battlefield",
            seq_attr="_ctcr_seq",
            id_format="ctcr-obj-{seq:06d}",
            ref=ref,
            face_down=face_down,
            face_down_method="morph" if face_down else None,
        )

    def _base_option(self, generic: int = 5, white: int = 2) -> dict:
        return {"requirements": {"GENERIC": generic, "W": white}}

    def test_distinct_counting_cap_and_colored_mana_floor_creature_type_cost_reduction(self) -> None:
        game = self.session(9301001)
        spell, program, spell_program, trusted = self._build_spell_and_program(game)
        host = _ReductionHostAdapter(
            game.engine,
            semantics=_TestSemantics({spell.oracle_id: [program]}),
            trusted_keys=trusted,
        )

        # 0 controlled creatures -> {0} reduction ({5}{W}{W})
        opt0 = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt0, program=spell_program),
            0,
        )
        self.assertEqual(opt0["requirements"], {"GENERIC": 5, "W": 2})

        # 1 Human Soldier -> 2 distinct creature types -> {2} reduction ({3}{W}{W})
        self._attach_permanent(game, seat="A", ref="c-1", type_line="Creature — Human Soldier")
        opt1 = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt1, program=spell_program),
            2,
        )
        self.assertEqual(opt1["requirements"], {"GENERIC": 3, "W": 2})

        # Duplicate Human does not double-count; still 2 distinct types
        self._attach_permanent(game, seat="A", ref="c-2", type_line="Creature — Human")
        opt2 = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt2, program=spell_program),
            2,
        )
        self.assertEqual(opt2["requirements"], {"GENERIC": 3, "W": 2})

        # Add Human Knight -> 3 distinct (human, knight, soldier) -> {3} reduction ({2}{W}{W})
        self._attach_permanent(game, seat="A", ref="c-3", type_line="Creature — Human Knight")
        opt3 = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt3, program=spell_program),
            3,
        )
        self.assertEqual(opt3["requirements"], {"GENERIC": 2, "W": 2})

        # Add 4 more distinct types (total 7) -> capped at {5}; colored {W}{W} preserved
        self._attach_permanent(
            game,
            seat="A",
            ref="c-4",
            type_line="Creature — Elf Wizard Druid Scout",
        )
        self.assertEqual(len(owner.distinct_controlled_creature_types(host, "A")), 7)
        opt_cap = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt_cap, program=spell_program),
            5,
        )
        self.assertEqual(opt_cap["requirements"], {"GENERIC": 0, "W": 2})

        # Tax raises generic to {6}; cap STILL limits this effect to {5} -> {1}{W}{W}
        opt_tax = self._base_option(generic=6, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt_tax, program=spell_program),
            5,
        )
        self.assertEqual(opt_tax["requirements"], {"GENERIC": 1, "W": 2})

    def test_noncreatures_noncreature_subtypes_phasing_and_multiplayer_creature_type_cost_reduction(self) -> None:
        game = self.session(9301002)
        spell, program, spell_program, trusted = self._build_spell_and_program(game)
        host = _ReductionHostAdapter(
            game.engine,
            semantics=_TestSemantics({spell.oracle_id: [program]}),
            trusted_keys=trusted,
        )

        # Non-creature Kindred Artifact with creature subtype does not count
        self._attach_permanent(game, seat="A", ref="kindred-art", type_line="Kindred Artifact — Goblin")
        # Non-creature subtypes on an Artifact Land Creature do not count (only Dryad counts)
        self._attach_permanent(
            game,
            seat="A",
            ref="mixed-subtypes",
            type_line="Artifact Land Creature — Equipment Forest Dryad",
        )
        # Phased-out creature does not count
        phased = self._attach_permanent(game, seat="A", ref="phased-1", type_line="Creature — Angel")
        phased.phased_out = True
        # Face-down creature contributes 0 subtypes
        self._attach_permanent(
            game,
            seat="A",
            ref="fd-1",
            type_line="Creature — Dragon Demon",
            face_down=True,
        )
        # Opponents' creatures across B/C/D never count for A
        self._attach_permanent(game, seat="B", ref="opp-b", type_line="Creature — Vampire")
        self._attach_permanent(game, seat="C", ref="opp-c", type_line="Creature — Zombie")
        self._attach_permanent(game, seat="D", ref="opp-d", type_line="Creature — Merfolk")

        self.assertEqual(owner.distinct_controlled_creature_types(host, "A"), frozenset({"dryad"}))
        opt_a = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(host, "A", spell, opt_a, program=spell_program),
            1,
        )
        self.assertEqual(opt_a["requirements"], {"GENERIC": 4, "W": 2})

        # Unphasing the Angel increases count to 2
        phased.phased_out = False
        self.assertEqual(
            owner.distinct_controlled_creature_types(host, "A"),
            frozenset({"angel", "dryad"}),
        )

        # Face-down casting never receives printed self-cost reduction
        opt_fd = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(
                host,
                "A",
                spell,
                opt_fd,
                program=spell_program,
                face_down_method="morph",
            ),
            0,
        )
        self.assertEqual(opt_fd["requirements"], {"GENERIC": 5, "W": 2})

        # Untrusted program and wrong-face program fail closed
        untrusted_host = _ReductionHostAdapter(
            game.engine,
            semantics=_TestSemantics({spell.oracle_id: [program]}),
            trusted_keys=set(),
        )
        opt_untrusted = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(
                untrusted_host,
                "A",
                spell,
                opt_untrusted,
                program=spell_program,
            ),
            0,
        )
        back_card, back_prog, front_spell_prog, back_trusted = self._build_spell_and_program(
            game,
            ref="wrong-face-spell",
            face_id="back",
        )
        wrong_face_host = _ReductionHostAdapter(
            game.engine,
            semantics=_TestSemantics({back_card.oracle_id: [back_prog]}),
            trusted_keys=back_trusted,
        )
        opt_wrong_face = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(
                wrong_face_host,
                "A",
                back_card,
                opt_wrong_face,
                program=front_spell_prog,
            ),
            0,
        )

        # Real engine without registered capability fails closed
        opt_real = self._base_option(generic=5, white=2)
        self.assertEqual(
            owner.apply_creature_type_cost_reductions(
                game.engine,
                "A",
                spell,
                opt_real,
                program=spell_program,
            ),
            0,
        )

    def test_privacy_rollback_hash_and_replay_load_creature_type_cost_reduction(self) -> None:
        game = self.session(9301003)
        spell, program, spell_program, trusted = self._build_spell_and_program(game)
        host = _ReductionHostAdapter(
            game.engine,
            semantics=_TestSemantics({spell.oracle_id: [program]}),
            trusted_keys=trusted,
        )

        # Hidden face-down permanent must not leak identity to opponents B/C/D
        hidden = self._attach_permanent(
            game,
            seat="A",
            ref="hidden-unit",
            type_line="Creature — Sphinx",
            name=PRIVATE_SENTINEL_NAME,
            oracle_id=PRIVATE_SENTINEL_OID,
            face_down=True,
        )
        self.assertTrue(hidden.face_down)
        for viewer in ("B", "C", "D"):
            pkt = json.dumps(game.packet(f"pilot:{viewer}", full=True))
            self.assertNotIn(PRIVATE_SENTINEL_NAME, pkt)
            self.assertNotIn(PRIVATE_SENTINEL_OID, pkt)

        # Turning the hidden permanent face up updates discount; rollback restores exact hash
        before_hash = authoritative_state_hash(game.state)
        snapshot = copy.deepcopy(game.state)
        self.assertTrue(
            ZoneTransitionOwner(game.engine).turn_face_up(
                hidden,
                viewers=tuple(game.engine.seats),
            )
        )
        self.assertNotEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(owner.distinct_controlled_creature_types(host, "A"), frozenset({"sphinx"}))

        game.engine.state = snapshot
        host.state = game.engine.state
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(owner.distinct_controlled_creature_types(host, "A"), frozenset())

        # Pure read-only evaluation never mutates authoritative state hash
        opt = self._base_option(generic=5, white=2)
        owner.apply_creature_type_cost_reductions(host, "A", spell, opt, program=spell_program)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Checkpoint and Game Record v3 replay(load=True) preserve exact hash
        self.checkpoint(game)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

    def test_live_engine_static_modifiers_wire_creature_type_cost_reduction(self) -> None:
        from quorune.rules.casting.static_modifiers import (
            apply_cast_static_reductions,
            apply_static_reductions,
        )

        game = self.session(9301004)
        engine = game.engine
        spell, program, spell_program, trusted = self._build_spell_and_program(game)

        orig_finder = engine.semantics.runtime_handler_programs_for_oracle
        orig_trusted = engine.semantic_program_is_current_trusted

        def _finder(oracle_id: str, *, active_zone: str, event: str):
            base = list(orig_finder(oracle_id, active_zone=active_zone, event=event))
            if (
                oracle_id == spell.oracle_id
                and active_zone == owner.ACTIVE_ZONE
                and event == owner.EVENT
            ):
                base.append(program)
            return base

        def _is_trusted(candidate) -> bool:
            if getattr(candidate, "key", None) in trusted:
                return True
            return orig_trusted(candidate)

        with (
            mock.patch.object(
                engine.semantics,
                "runtime_handler_programs_for_oracle",
                side_effect=_finder,
            ),
            mock.patch.object(
                engine,
                "semantic_program_is_current_trusted",
                side_effect=_is_trusted,
            ),
        ):
            # 0 controlled creatures -> no reduction through live static_modifiers path.
            opt0 = self._base_option(generic=5, white=2)
            apply_cast_static_reductions(engine, "A", spell, opt0, program=spell_program)
            self.assertEqual(opt0["requirements"], {"GENERIC": 5, "W": 2})

            # 2 distinct creature types -> {2} generic reduction recorded on option.
            self._attach_permanent(game, seat="A", ref="live-c1", type_line="Creature — Human Soldier")
            opt2 = self._base_option(generic=5, white=2)
            apply_cast_static_reductions(engine, "A", spell, opt2, program=spell_program)
            self.assertEqual(opt2["requirements"], {"GENERIC": 3, "W": 2})
            self.assertIn(
                {"kind": "self_creature_type_count", "count": 2, "distinct_types": 2},
                opt2.get("cost_reductions", []),
            )

            # 6 distinct creature types -> capped at {5}; colored {W}{W} preserved.
            self._attach_permanent(
                game,
                seat="A",
                ref="live-c2",
                type_line="Creature — Elf Wizard Druid Scout",
            )
            opt6 = self._base_option(generic=5, white=2)
            apply_cast_static_reductions(engine, "A", spell, opt6, program=spell_program)
            self.assertEqual(opt6["requirements"], {"GENERIC": 0, "W": 2})
            self.assertIn(
                {"kind": "self_creature_type_count", "count": 5, "distinct_types": 6},
                opt6.get("cost_reductions", []),
            )

            # Face-down casting suppresses printed self-cost reduction in live path.
            opt_fd = self._base_option(generic=5, white=2)
            apply_static_reductions(
                engine,
                "A",
                spell,
                opt_fd,
                program=spell_program,
                face_down_method="morph",
            )
            self.assertEqual(opt_fd["requirements"], {"GENERIC": 5, "W": 2})


if __name__ == "__main__":
    unittest.main()
