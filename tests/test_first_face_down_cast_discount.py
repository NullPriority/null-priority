"""Focused tests for neutral first-face-down-creature-spell-each-turn cost discount owner."""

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
from quorune.compiler.first_face_down_cast_discount_templates import (
    compile_first_face_down_cast_discount_nodes,
    first_face_down_cast_discount_template,
    parse_first_face_down_cast_discount,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.morph import FACE_DOWN_CAST_METHODS
from quorune.record import authoritative_state_hash
from quorune.rules import first_face_down_cast_discount as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner


TARGET_ORACLE_ID = "4da13eb8-ca18-43f1-b54b-d3ddceb980d2"
EXACT_LINE = (
    "The first face-down creature spell you cast each turn costs {3} less to cast."
)
PRIVATE_SENTINEL_NAME = "Arcane Specimen 7F3A"
PRIVATE_SENTINEL_OID = "99999999-8888-7777-6666-555555555555"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _synthetic_record(
    *,
    oracle_id: str,
    name: str,
    type_line: str = "Creature — Wizard",
    mana_cost: str = "{2}{U}",
    mana_value: float = 3.0,
    oracle_text: str = "",
    power: str | None = "2",
    toughness: str | None = "2",
    colors: tuple[str, ...] = ("U",),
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
        released_at="2020-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class _TestSemantics:
    """Minimal semantics lookup for testing the owner prior to hub wiring."""

    def __init__(self, programs: dict[str, SimpleNamespace]) -> None:
        self._programs = dict(programs)

    def get(self, key: str) -> SimpleNamespace | None:
        return self._programs.get(key)

    def programs_for_handler(self, handler_id: str) -> tuple[SimpleNamespace, ...]:
        return tuple(
            program
            for program in self._programs.values()
            if any(
                isinstance(desc, dict) and desc.get("handler_id") == handler_id
                for desc in getattr(program, "handlers", ())
            )
        )


class _DiscountHostAdapter:
    """Delegates game state and type parsing to a real CommanderEngine."""

    def __init__(
        self,
        engine,
        *,
        semantics: _TestSemantics,
        source_keys: dict[str, tuple[str, ...]],
        trusted_keys: set[str],
    ) -> None:
        self.engine = engine
        self.state = engine.state
        self.semantics = semantics
        self._source_keys = source_keys
        self._trusted_keys = trusted_keys

    def _type_parts(self, type_line: str):
        return self.engine._type_parts(type_line)

    def _effective_card_data(self, card):
        return self.engine._effective_card_data(card)

    def _effective_static_component_keys(self, card) -> tuple[str, ...]:
        return self._source_keys.get(card.object_id, ())

    def semantic_program_is_current_trusted(self, program) -> bool:
        return getattr(program, "key", None) in self._trusted_keys


def _apply_generic_reduction(base_generic: int, modifiers) -> int:
    total = sum(mod.generic_reduction for mod in modifiers)
    return max(0, base_generic - total)


def _advance_turn(state, *, active_player: str | None = None) -> None:
    from quorune.turn_history import roll_turn_history

    next_seq = state.turn_sequence + 1
    state.turn_history = roll_turn_history(
        state.turn_history,
        next_turn_sequence=next_seq,
        previous_active_player=state.active_player,
    )
    state.turn_sequence = next_seq
    if active_player is not None:
        state.active_player = active_player


class FirstFaceDownCastDiscountUnitTests(unittest.TestCase):
    def test_template_parses_general_generic_amounts_and_rejects_near_misses(self) -> None:
        for amount in (1, 2, 3, 10):
            line = f"The first face-down creature spell you cast each turn costs {{{amount}}} less to cast."
            self.assertEqual(parse_first_face_down_cast_discount(line), amount)
            compiled = first_face_down_cast_discount_template(line, source_is_permanent=True)
            self.assertIsNotNone(compiled)
            template_id, descriptor, deps = compiled
            self.assertEqual(template_id, owner.TEMPLATE_ID)
            self.assertEqual(deps, owner.FULL_DEPENDENCIES)
            self.assertEqual(
                descriptor,
                owner.build_first_face_down_cast_discount_descriptor(
                    generic_reduction=amount
                ),
            )
            self.assertIsNone(
                first_face_down_cast_discount_template(line, source_is_permanent=False)
            )
            self.assertIsNone(
                first_face_down_cast_discount_template(line, source_is_permanent=None)
            )

        # Case normalization, extra whitespace, optional trailing period
        self.assertEqual(
            parse_first_face_down_cast_discount(
                "  the first face-down creature spell you cast each turn costs {3} less to cast  "
            ),
            3,
        )

        # Near-miss / unsupported wordings fail closed
        for bad in (
            "",
            "Face-down creature spells you cast cost {3} less to cast.",
            "The next face-down creature spell you cast this turn costs {3} less to cast.",
            "The first creature spell you cast each turn costs {3} less to cast.",
            "The first face-down creature spell each player casts each turn costs {3} less to cast.",
            "The first face-down creature spell an opponent casts each turn costs {3} less to cast.",
            "The first face-down spell you cast each turn costs {3} less to cast.",
            "The first face-down creature spell you cast each turn costs {0} less to cast.",
            "The first face-down creature spell you cast each turn costs {X} less to cast.",
            "The first face-down creature spell you cast each turn costs {B} less to cast.",
            "The first face-down creature spell you cast each turn costs {1}{U} less to cast.",
            "The first face-down creature spell you cast on your turn costs {3} less to cast.",
            f"{EXACT_LINE} Draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_first_face_down_cast_discount(bad))
                self.assertIsNone(
                    first_face_down_cast_discount_template(bad, source_is_permanent=True)
                )

    def test_oracle_db_text_matches_template_first_face_down_cast_discount(self) -> None:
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
            compiled = first_face_down_cast_discount_template(
                EXACT_LINE,
                source_is_permanent="Creature" in record.type_line,
            )
            self.assertIsNotNone(compiled)
            self.assertEqual(compiled[1]["generic_reduction"], 3)
        finally:
            db.close()

    def test_compile_nodes_respects_capability_registry(self) -> None:
        registry = load_default_capability_registry()
        residuals: list = []
        result = compile_first_face_down_cast_discount_nodes(
            node_id="n0",
            line=EXACT_LINE,
            material_line=EXACT_LINE,
            span=SourceSpan(0, len(EXACT_LINE), 0),
            capability_registry=registry,
            capability_profile="commander_review",
            residuals=residuals,
            source_is_permanent=True,
        )
        # Before the capability delta is registered, compilation fails closed to None.
        if registry.capability(owner.CAPABILITY_ID) is None:
            self.assertIsNone(result)
        else:
            self.assertIsNotNone(result)
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0].template_id, owner.TEMPLATE_ID)

    def test_spec_descriptor_handler_and_program_mutations_fail_closed(self) -> None:
        valid_desc = owner.build_first_face_down_cast_discount_descriptor(generic_reduction=3)
        handler = owner.FirstFaceDownCastDiscountStaticHandler()
        self.assertTrue(handler.validate(valid_desc))
        self.assertEqual(handler.lower(valid_desc, None), ())

        for bad_amount in (0, -1, True, False, 1.5, "3", None):
            with self.subTest(bad_amount=bad_amount):
                with self.assertRaises(ValueError):
                    owner.FirstFaceDownCastDiscountSpec(generic_reduction=bad_amount)

        for bad_desc in (
            None,
            {},
            {**valid_desc, "extra": 1},
            {k: v for k, v in valid_desc.items() if k != "generic_reduction"},
            {**valid_desc, "handler_id": "other.handler.v1"},
            {**valid_desc, "schema_version": 2},
            {**valid_desc, "schema_version": True},
            {**valid_desc, "event": "spell.cast"},
            {**valid_desc, "generic_reduction": 0},
            {**valid_desc, "generic_reduction": True},
        ):
            with self.subTest(bad_desc=bad_desc):
                with self.assertRaises(ValueError):
                    handler.validate(bad_desc)

        base_program = {
            "event": owner.EVENT,
            "active_zone": "battlefield",
            "cost_schema": None,
            "target_schema": None,
            "handlers": (valid_desc,),
            "effects": (),
            "capability_dependencies": owner.FULL_DEPENDENCIES,
        }
        self.assertEqual(
            owner.first_face_down_cast_discount_runtime_dependencies(
                SimpleNamespace(**base_program)
            ),
            owner.FULL_DEPENDENCIES,
        )
        for mutation in (
            {"event": "spell.cast"},
            {"active_zone": "hand"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"effects": ({"op": "draw"},)},
            {"handlers": ()},
            {"handlers": (valid_desc, valid_desc)},
            {"handlers": ({**valid_desc, "generic_reduction": -2},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.first_face_down_cast_discount_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

    def test_corrupted_turn_counter_fails_closed(self) -> None:
        state = SimpleNamespace(
            turn_sequence=4,
            players={
                "A": SimpleNamespace(
                    stats={
                        owner.FACE_DOWN_CAST_TURN_FIELD: 4,
                        owner.FACE_DOWN_CAST_COUNT_FIELD: "corrupt",
                    },
                    zones={"battlefield": ()},
                )
            },
            cards={},
        )
        host = SimpleNamespace(state=state, semantics=_TestSemantics({}))
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host,
                "A",
                SimpleNamespace(),
                cast_type_line="Creature",
                face_down_method="morph",
            ),
            (),
        )
        with self.assertRaises(ValueError):
            owner.record_face_down_creature_spell_cast(
                state,
                "A",
                cast_method="morph",
                type_line="Creature",
            )


class FirstFaceDownCastDiscountEngineTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self._synthetic_records: dict[str, CardRecord] = {}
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

    def _build_source(
        self,
        game,
        *,
        seat: str = "A",
        ref: str = "discount-src-1",
        amount: int = 3,
        trusted: bool = True,
    ):
        record = self._register_synthetic(
            _synthetic_record(
                oracle_id=TARGET_ORACLE_ID,
                name="Synthetic Discount Source",
                type_line="Legendary Creature — Snake Wizard",
                mana_cost="{1}{B}{G}{U}",
                mana_value=4.0,
                oracle_text=EXACT_LINE,
                power="3",
                toughness="3",
                colors=("B", "G", "U"),
            )
        )
        card = attach_engine_record_card(
            game.engine,
            record,
            seat,
            "battlefield",
            seq_attr="_ffdd_seq",
            id_format="ffdd-obj-{seq:06d}",
            ref=ref,
        )
        key = f"ffdd:{card.object_id}:static"
        program = SimpleNamespace(
            key=key,
            active_zone="battlefield",
            event=owner.EVENT,
            handlers=(
                owner.build_first_face_down_cast_discount_descriptor(
                    generic_reduction=amount
                ),
            ),
            effects=(),
            target_schema=None,
            cost_schema=None,
            capability_dependencies=owner.FULL_DEPENDENCIES,
        )
        trusted_keys = {key} if trusted else set()
        return card, program, trusted_keys

    def _host(self, game, sources: list[tuple]) -> _DiscountHostAdapter:
        programs = {}
        source_keys = {}
        trusted_keys: set[str] = set()
        for card, program, tkeys in sources:
            programs[program.key] = program
            source_keys[card.object_id] = (program.key,)
            trusted_keys.update(tkeys)
        return _DiscountHostAdapter(
            game.engine,
            semantics=_TestSemantics(programs),
            source_keys=source_keys,
            trusted_keys=trusted_keys,
        )

    def _attach_candidate(
        self,
        game,
        *,
        seat: str = "A",
        ref: str = "candidate-1",
        zone: str = "hand",
        name: str = "Synthetic Hidden Specimen",
        oracle_id: str = "11111111-2222-3333-4444-555555555555",
        face_down: bool = False,
        face_down_method: str = "morph",
    ):
        record = self._register_synthetic(
            _synthetic_record(
                oracle_id=oracle_id,
                name=name,
                type_line="Creature — Illusion",
                mana_cost="{2}{U}",
                mana_value=3.0,
                oracle_text="Morph {1}{U}",
                keywords=("Morph",),
            )
        )
        return attach_engine_record_card(
            game.engine,
            record,
            seat,
            zone,
            seq_attr="_ffdd_seq",
            id_format="ffdd-obj-{seq:06d}",
            ref=ref,
            face_down=face_down,
            face_down_method=face_down_method,
        )

    def test_first_discount_applies_to_morph_megamorph_disguise_and_floors_at_zero(self) -> None:
        game = self.session(9201001)
        src_entry = self._build_source(game, seat="A", ref="src-1", amount=3)
        host = self._host(game, [src_entry])
        candidate = self._attach_candidate(game, seat="A", ref="cand-1")

        # All three face-down cast methods receive the full {3} discount ({3} -> {0}).
        for method in FACE_DOWN_CAST_METHODS:
            with self.subTest(method=method):
                mods = owner.active_first_face_down_cast_discounts(
                    host,
                    "A",
                    candidate,
                    cast_type_line="Creature",
                    face_down_method=method,
                )
                self.assertEqual(len(mods), 1)
                self.assertEqual(mods[0].generic_reduction, 3)
                self.assertEqual(_apply_generic_reduction(3, mods), 0)

        # Two copies stack (-6) and floor {3} at {0}.
        src_two = self._build_source(game, seat="A", ref="src-2", amount=3)
        stacked_host = self._host(game, [src_entry, src_two])
        stacked = owner.active_first_face_down_cast_discounts(
            stacked_host,
            "A",
            candidate,
            cast_type_line="Creature",
            face_down_method="morph",
        )
        self.assertEqual(len(stacked), 2)
        self.assertEqual(sum(m.generic_reduction for m in stacked), 6)
        self.assertEqual(_apply_generic_reduction(3, stacked), 0)

    def test_second_cast_blocked_face_up_ignored_and_prior_cast_before_entry_blocks(self) -> None:
        game = self.session(9201002)
        first = self._attach_candidate(game, seat="A", ref="cand-first")
        second = self._attach_candidate(game, seat="A", ref="cand-second")

        # Face-up cast neither receives nor consumes the discount.
        src_entry = self._build_source(game, seat="A", ref="src-1", amount=3)
        host = self._host(game, [src_entry])
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", first, cast_type_line="Creature", face_down_method=None
            ),
            (),
        )
        self.assertIsNone(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method=None, type_line="Creature"
            )
        )
        # Manifest / cloak (non-cast) neither receives nor consumes.
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", first, cast_type_line="Creature", face_down_method="manifest"
            ),
            (),
        )
        self.assertIsNone(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="manifest", type_line="Creature"
            )
        )
        # Explicit non-creature cast_type_line fails closed.
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", first, cast_type_line="Instant", face_down_method="morph"
            ),
            (),
        )
        self.assertIsNone(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="morph", type_line="Instant"
            )
        )
        self.assertEqual(owner.face_down_creature_spells_cast_this_turn(game.state, "A"), 0)

        # First face-down creature spell gets discounted and increments ordinal to 1.
        first_mods = owner.active_first_face_down_cast_discounts(
            host, "A", first, cast_type_line="Creature", face_down_method="morph"
        )
        self.assertEqual(sum(m.generic_reduction for m in first_mods), 3)
        self.assertEqual(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="morph", type_line="Creature"
            ),
            1,
        )

        # Second face-down creature spell same turn gets NO discount.
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", second, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )
        self.assertEqual(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="disguise", type_line="Creature"
            ),
            2,
        )

        # Advance turn: a face-down spell cast BEFORE source enters still uses the turn's slot.
        _advance_turn(game.state, active_player="B")
        self.assertEqual(owner.face_down_creature_spells_cast_this_turn(game.state, "A"), 0)
        game.engine.move_card(src_entry[0].object_id, "graveyard", reason="pre-cast test")
        self.assertEqual(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="megamorph", type_line="Creature"
            ),
            1,
        )
        game.engine.move_card(src_entry[0].object_id, "battlefield", reason="re-enter test")
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", second, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )

    def test_turn_reset_multiplayer_isolation_and_source_invalidation(self) -> None:
        game = self.session(9201003)
        src_entry = self._build_source(game, seat="A", ref="src-1", amount=3)
        src_card = src_entry[0]
        host = self._host(game, [src_entry])
        cand_a = self._attach_candidate(game, seat="A", ref="cand-a")
        cand_b = self._attach_candidate(game, seat="B", ref="cand-b")
        cand_c = self._attach_candidate(game, seat="C", ref="cand-c")

        # Opponents B and C get no discount from A's source, and their casts do not consume A's.
        for opp_seat, opp_card in (("B", cand_b), ("C", cand_c)):
            self.assertEqual(
                owner.active_first_face_down_cast_discounts(
                    host, opp_seat, opp_card, cast_type_line="Creature", face_down_method="morph"
                ),
                (),
            )
            self.assertEqual(
                owner.record_face_down_creature_spell_cast(
                    game.state, opp_seat, cast_method="morph", type_line="Creature"
                ),
                1,
            )
        self.assertEqual(owner.face_down_creature_spells_cast_this_turn(game.state, "A"), 0)
        self.assertEqual(
            sum(
                m.generic_reduction
                for m in owner.active_first_face_down_cast_discounts(
                    host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
                )
            ),
            3,
        )

        # Consume A's slot on turn 1, then advance to opponent's turn -> slot resets.
        self.assertEqual(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="morph", type_line="Creature"
            ),
            1,
        )
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )
        _advance_turn(game.state, active_player="B")
        self.assertEqual(
            sum(
                m.generic_reduction
                for m in owner.active_first_face_down_cast_discounts(
                    host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
                )
            ),
            3,
        )

        # Untrusted program fails closed.
        untrusted_host = self._host(
            game, [(src_card, src_entry[1], set())]
        )
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                untrusted_host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )
        # Real engine without registered capability also fails closed.
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                game.engine, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )

        # Phased out source stops discounting.
        src_card.phased_out = True
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )
        src_card.phased_out = False

        # Turned face down source stops discounting.
        self.assertTrue(ZoneTransitionOwner(game.engine).turn_face_down(src_card))
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )
        self.assertTrue(
            ZoneTransitionOwner(game.engine).turn_face_up(
                src_card, viewers=tuple(game.engine.seats)
            )
        )

        # Source leaving the battlefield immediately stops discounting.
        game.engine.move_card(src_card.object_id, "graveyard", reason="removal test")
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", cand_a, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )

    def test_privacy_rollback_hash_and_replay_load(self) -> None:
        game = self.session(9201004)
        src_entry = self._build_source(game, seat="A", ref="src-priv", amount=3)
        host = self._host(game, [src_entry])
        hidden = self._attach_candidate(
            game,
            seat="A",
            ref="hidden-specimen",
            zone="battlefield",
            name=PRIVATE_SENTINEL_NAME,
            oracle_id=PRIVATE_SENTINEL_OID,
            face_down=True,
            face_down_method="morph",
        )
        self.assertTrue(hidden.face_down)

        # Privacy sentinel: opponents must never see the hidden face-down card identity.
        for viewer in ("B", "C", "D"):
            pkt = json.dumps(game.packet(f"pilot:{viewer}", full=True))
            self.assertNotIn(PRIVATE_SENTINEL_NAME, pkt)
            self.assertNotIn(PRIVATE_SENTINEL_OID, pkt)

        # Transactional rollback restores exact authoritative_state_hash and cast count.
        before_hash = authoritative_state_hash(game.state)
        snapshot = copy.deepcopy(game.state)
        self.assertEqual(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="morph", type_line="Creature"
            ),
            1,
        )
        self.assertNotEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(
            owner.active_first_face_down_cast_discounts(
                host, "A", hidden, cast_type_line="Creature", face_down_method="morph"
            ),
            (),
        )
        game.engine.state = snapshot
        host.state = game.engine.state
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(owner.face_down_creature_spells_cast_this_turn(game.state, "A"), 0)
        self.assertEqual(
            sum(
                m.generic_reduction
                for m in owner.active_first_face_down_cast_discounts(
                    host, "A", hidden, cast_type_line="Creature", face_down_method="morph"
                )
            ),
            3,
        )

        # Record state and verify Game Record v3 replay(load=True) preserves exact hash.
        self.assertEqual(
            owner.record_face_down_creature_spell_cast(
                game.state, "A", cast_method="morph", type_line="Creature"
            ),
            1,
        )
        self.checkpoint(game)
        after_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), after_hash)
        self.assertEqual(
            owner.face_down_creature_spells_cast_this_turn(replayed.state, "A"),
            1,
        )

    def test_live_engine_cost_evaluation_and_morph_commit_wire_first_face_down_discount(self) -> None:
        from quorune.rules.casting.static_modifiers import apply_static_reductions
        from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions

        game = self.session(9201005)
        engine = game.engine
        src_card, src_program, src_trusted = self._build_source(
            game, seat="A", ref="live-src-1", amount=3
        )
        # Attach two synthetic morph creatures so full cast-morph commit runs natively.
        first_morph = self._attach_candidate(
            game, seat="A", ref="live-morph-1", zone="hand"
        )
        second_morph = self._attach_candidate(
            game, seat="A", ref="live-morph-2", zone="hand"
        )
        from common import register_current_fixture_programs

        register_current_fixture_programs(
            self.db,
            engine.semantics,
            [self._synthetic_records[first_morph.oracle_id]],
            capability_registry=self.registry,
        )

        orig_get = engine.semantics.get
        orig_by_handler = engine.semantics.programs_for_handler
        orig_trusted = engine.semantic_program_is_current_trusted
        orig_keys = engine._effective_static_component_keys

        def _get(key: str):
            if key == src_program.key:
                return src_program
            return orig_get(key)

        def _by_handler(handler_id: str):
            base = orig_by_handler(handler_id)
            if handler_id == owner.HANDLER_ID:
                return (*base, src_program)
            return base

        def _is_trusted(program) -> bool:
            if getattr(program, "key", None) in src_trusted:
                return True
            return orig_trusted(program)

        def _static_keys(card):
            if getattr(card, "object_id", None) == src_card.object_id:
                return (src_program.key,)
            return orig_keys(card)

        with (
            mock.patch.object(engine.semantics, "get", side_effect=_get),
            mock.patch.object(engine.semantics, "programs_for_handler", side_effect=_by_handler),
            mock.patch.object(engine, "semantic_program_is_current_trusted", side_effect=_is_trusted),
            mock.patch.object(engine, "_effective_static_component_keys", side_effect=_static_keys),
        ):
            # Face-up evaluation does NOT receive the discount.
            face_up_mods = active_fixed_spell_cost_reductions(
                engine, "A", first_morph, cast_type_line="Creature", face_down_method=None
            )
            self.assertEqual(sum(m.generic_reduction for m in face_up_mods), 0)

            # Face-down evaluation DOES receive the {3} discount via live cast_costs hook.
            fd_mods = active_fixed_spell_cost_reductions(
                engine, "A", first_morph, cast_type_line="Creature", face_down_method="morph"
            )
            self.assertEqual(sum(m.generic_reduction for m in fd_mods), 3)
            opt_first = {"id": "morph", "requirements": {"GENERIC": 3}}
            apply_static_reductions(
                engine,
                "A",
                first_morph,
                opt_first,
                program=None,
                cast_type_line="Creature",
                face_down_method="morph",
            )
            self.assertEqual(opt_first["requirements"]["GENERIC"], 0)

            # Set up A's main phase with 0 mana; the first face-down morph cast must succeed for {0}.
            self.prepare(game, mana={})
            before_hash = authoritative_state_hash(game.state)
            before_snapshot = copy.deepcopy(game.state)

            result = game.act(
                "pilot:A",
                {"action_id": f"cast-morph:{first_morph.ref}", "pay": "auto"},
            )
            self.assertTrue(result.ok, getattr(result, "summary", result))
            self.assertEqual(
                owner.face_down_creature_spells_cast_this_turn(game.state, "A"),
                1,
            )

            # Second face-down spell same turn receives NO discount from live evaluator.
            second_mods = active_fixed_spell_cost_reductions(
                engine, "A", second_morph, cast_type_line="Creature", face_down_method="morph"
            )
            self.assertEqual(sum(m.generic_reduction for m in second_mods), 0)
            opt_second = {"id": "morph", "requirements": {"GENERIC": 3}}
            apply_static_reductions(
                engine,
                "A",
                second_morph,
                opt_second,
                program=None,
                cast_type_line="Creature",
                face_down_method="morph",
            )
            self.assertEqual(opt_second["requirements"]["GENERIC"], 3)
            # Without mana, the second face-down morph cast must be rejected.
            second_result = game.act(
                "pilot:A",
                {"action_id": f"cast-morph:{second_morph.ref}", "pay": "auto"},
            )
            self.assertFalse(second_result.ok)

            # Snapshot rollback restores both the cast counter and exact state hash.
            after_commit_state = copy.deepcopy(game.state)
            engine.state = before_snapshot
            self.assertEqual(authoritative_state_hash(game.state), before_hash)
            self.assertEqual(
                owner.face_down_creature_spells_cast_this_turn(game.state, "A"),
                0,
            )
            restored_mods = active_fixed_spell_cost_reductions(
                engine, "A", first_morph, cast_type_line="Creature", face_down_method="morph"
            )
            self.assertEqual(sum(m.generic_reduction for m in restored_mods), 3)

            # Advancing the turn after the committed cast resets the slot and restores the discount.
            engine.state = after_commit_state
            _advance_turn(game.state, active_player="B")
            self.assertEqual(
                owner.face_down_creature_spells_cast_this_turn(game.state, "A"),
                0,
            )
            next_turn_mods = active_fixed_spell_cost_reductions(
                engine, "A", second_morph, cast_type_line="Creature", face_down_method="morph"
            )
            self.assertEqual(sum(m.generic_reduction for m in next_turn_mods), 3)


if __name__ == "__main__":
    unittest.main()
