from __future__ import annotations

"""Focused conformance tests for CR 702.44 (Sunburst), CR 702.33 (Kicker), and CR 702.62 (Suspend)."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, load_fixture_decks, make_session, prepare_fixture_main_phase, register_current_fixture_programs
from quorune.carddb import CardDatabase
from quorune.compiled_kicker import KickerReceipt, KickerSource
from quorune.errors import GameRuleError
from quorune.kicker import compile_fixed_mana_kicker
from quorune.model import CardInstance, StackItem
from quorune.multikicker_model import FixedManaMultikickerSpec
from quorune.oracle_ir import generated_programs
from quorune.paired_kicker import PAIRED_KICKER_PAID_FIELD, PairedKickerPaid, PairedManaKickerSpec
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.sunburst import (
    SUNBURST_CREATURE_COUNTER,
    SUNBURST_NONCREATURE_COUNTER,
    SunburstEntryCounterHandler,
    SunburstSpec,
    spent_color_count,
)
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.suspend import (
    SUSPEND_EXILE_CAST_PRODUCER,
    build_suspend_offer,
    commit_suspend,
    record_cast_suspension,
    suspended_card_spec,
)
from quorune.zone_trigger_events import ZoneTransitionKind
from scripts.build_test_database import build_fixture_database


def _b1f4_database(directory: str) -> CardDatabase:
    dual_fixture = Path(directory) / "b1f4-dual-sunburst.json"
    dual_fixture.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "fixture_kind": "public_sunburst_card_data",
                "source": "Synthetic dual-instance Sunburst fixture for B1-f4",
                "cards": [
                    {
                        "oracle_id": "b1f40000-0000-4000-8000-000000000001",
                        "name": "Dual Sunburst Creature",
                        "mana_cost": "{5}",
                        "cmc": 5.0,
                        "type_line": "Artifact Creature — Construct",
                        "oracle_text": "Sunburst, Sunburst",
                        "power": "0",
                        "toughness": "0",
                        "loyalty": None,
                        "defense": None,
                        "colors": [],
                        "color_identity": [],
                        "keywords": ["Sunburst"],
                        "produced_mana": [],
                        "layout": "normal",
                        "released_at": "2026-01-01",
                        "legalities": {"commander": "legal"},
                    },
                    {
                        "oracle_id": "b1f40000-0000-4000-8000-000000000002",
                        "name": "Dual Sunburst Prism",
                        "mana_cost": "{2}",
                        "cmc": 2.0,
                        "type_line": "Artifact",
                        "oracle_text": "Sunburst, Sunburst",
                        "power": None,
                        "toughness": None,
                        "loyalty": None,
                        "defense": None,
                        "colors": [],
                        "color_identity": [],
                        "keywords": ["Sunburst"],
                        "produced_mana": [],
                        "layout": "normal",
                        "released_at": "2026-01-01",
                        "legalities": {"commander": "legal"},
                    },
                ],
                "rulings": [],
            }
        ),
        encoding="utf-8",
    )
    database = Path(directory) / "b1f4.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT / "tests" / "fixtures" / "sunburst-cards.json",
            ROOT / "tests" / "fixtures" / "suspend-cards.json",
            ROOT / "tests" / "fixtures" / "static-player-restriction-cards.json",
            ROOT / "tests" / "fixtures" / "baleful-mastery-cards.json",
            ROOT / "tests" / "fixtures" / "kicker-rules-cards.json",
            dual_fixture,
        ],
        database,
    )
    return CardDatabase(database)


class B1F4SunburstRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _b1f4_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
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
        return session

    def _add_card(self, engine, *, seat: str, name: str, ref: str, zone: str) -> CardInstance:
        record = self.db.lookup(name)
        register_current_fixture_programs(
            self.db,
            engine.semantics,
            (record,),
            profile=engine.state.config.review_profile,
        )
        public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
        card = CardInstance(
            object_id=f"b1f4:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _register_sunburst_programs(self, engine, card: CardInstance, *, oracle_text: str | None = None):
        base_record = self.db.by_oracle_id(card.oracle_id)
        record = base_record if oracle_text is None else replace(
            base_record, oracle_text=oracle_text, keywords=("Sunburst",),
        )
        programs = [
            program
            for program in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            if program.provenance.get("template_id") == "sunburst-cast-entry-counter-v1"
        ]
        for program in programs:
            engine.semantics.put(program)
        return programs

    def test_b1f4_702_44b_nonstack_origins_countered_redirect_and_zero_colors_add_no_counters(self) -> None:
        handler = SunburstEntryCounterHandler()
        base = ZoneChangeSubjectSnapshot(
            object_id="object:sb",
            object_ref="SB1",
            logical_object_id="object:sb@1",
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id="front",
            object_types=("artifact", "creature"),
            is_card_object=True,
            mana_colors_spent=("W", "U"),
        )
        self.assertEqual(2, spent_color_count(base))
        contraries = (
            replace(base, origin="hand"),
            replace(base, origin="exile"),
            replace(base, origin="graveyard"),
            replace(base, origin="library"),
            replace(base, origin="command"),
            replace(base, destination="graveyard"),
            replace(base, transition_kind=ZoneTransitionKind.COUNTERED_SPELL),
            replace(base, mana_colors_spent=()),
        )
        for counter_name in (SUNBURST_CREATURE_COUNTER, SUNBURST_NONCREATURE_COUNTER):
            descriptor = SunburstSpec(counter_name).handler_descriptor()
            positive = handler.subject_replacement_effect(
                descriptor, subject=base, component_id="b1f4:sb:0",
            )
            self.assertIsNotNone(positive)
            self.assertEqual(2, positive.operations[0].amount)
            self.assertEqual(counter_name, positive.operations[0].counter_name)
            for contrary in contraries:
                with self.subTest(counter_name=counter_name, origin=contrary.origin,
                                  dest=contrary.destination, kind=contrary.transition_kind,
                                  colors=contrary.mana_colors_spent):
                    self.assertEqual(0, spent_color_count(contrary))
                    self.assertIsNone(
                        handler.subject_replacement_effect(
                            descriptor, subject=contrary, component_id="b1f4:sb:0",
                        )
                    )

    def test_b1f4_702_44b_live_repeated_colors_and_tax_count_distinct_paid_colors(self) -> None:
        session = self._session(7024491, players=4)
        engine = session.engine
        manta = self._add_card(engine, seat="C", name="Skyreach Manta", ref="sb-tax", zone="hand")
        self._add_card(engine, seat="B", name="Sphere of Resistance", ref="tax-src", zone="battlefield")
        pool = engine.state.players["C"].mana_pool
        for key in tuple(pool):
            pool[key] = 0
        # Skyreach Manta costs {5}; Sphere of Resistance adds {1} additional cost -> {6}.
        # Spending W,W,W,U,U,R yields exactly 3 distinct colors.
        pool.update({"W": 3, "U": 2, "R": 1})
        prepare_fixture_main_phase(session, "C")
        engine.permissions.invalidate_current()
        engine._cast("C", {"card": manta.ref, "pay": "auto"})
        item = engine.state.stack[-1]
        self.assertEqual(("W", "U", "R"), item.mana_colors_spent)
        engine._continue_resolution(
            stack_ref=item.ref,
            effects=[],
            destination=None,
            note="B1f4 702.44b tax color receipt check",
        )
        self.assertEqual("battlefield", manta.zone)
        self.assertEqual(3, manta.counters.get("+1/+1"))

    def test_b1f4_702_44d_live_multiple_sunburst_creature_and_noncreature_apply_separately(self) -> None:
        cases = (
            ("Dual Sunburst Creature", "+1/+1", {"W": 1, "U": 1, "C": 3}, ("W", "U"), 4),
            ("Dual Sunburst Prism", "charge", {"W": 1, "U": 1}, ("W", "U"), 4),
            ("Dual Sunburst Prism", "charge", {"C": 2}, (), 0),
        )
        for index, (name, counter, pool_update, expected_colors, expected_total) in enumerate(cases):
            with self.subTest(name=name, pool=pool_update):
                session = self._session(7024495 + index, players=4)
                engine = session.engine
                card = self._add_card(engine, seat="C", name=name, ref=f"multi-sb-{index}", zone="hand")
                programs = [
                    p
                    for p in engine.semantics.programs_for_oracle(card.oracle_id)
                    if p.provenance.get("template_id") == "sunburst-cast-entry-counter-v1"
                ]
                self.assertEqual(2, len(programs))
                self.assertEqual(2, len({p.key for p in programs}))
                pool = engine.state.players["C"].mana_pool
                for key in tuple(pool):
                    pool[key] = 0
                pool.update(pool_update)
                prepare_fixture_main_phase(session, "C")
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()
                result = session.act("pilot:C", {"action_id": f"cast:{card.ref}", "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(expected_colors, engine.state.stack[-1].mana_colors_spent)
                for _ in range(16):
                    if card.zone == "battlefield" and engine.state.pending_decision is None:
                        break
                    pending = engine.state.pending_decision
                    if pending is not None and pending.kind == "replacement.order":
                        options = pending.payload_by_actor["C"]["options"]
                        choice = session.act("pilot:C", {"action_id": "choose", "choices": {"replacement": options[0]["id"]}})
                        self.assertTrue(choice.ok, choice.summary)
                    else:
                        seat = engine.state.priority_player
                        if seat is None:
                            break
                        passed = session.act(f"pilot:{seat}", {"action_id": "pass"})
                        self.assertTrue(passed.ok, passed.summary)
                self.assertEqual("battlefield", card.zone)
                self.assertEqual(expected_total, card.counters.get(counter, 0))
                if index == 1:
                    expected_hash = authoritative_state_hash(engine.state)
                    with tempfile.TemporaryDirectory() as tmp:
                        directory = Path(tmp) / "b1f4-multi-sunburst"
                        session.save(directory)
                        replay = replay_record(directory, self.db, verify=True)
                    self.assertTrue(replay["ok"], replay)
                    self.assertEqual(expected_hash, replay["final_state_hash"])


class B1F4KickerLinkingTests(unittest.TestCase):
    def test_b1f4_702_33e_linked_kicker_receipt_enforces_source_incarnation_and_ability(self) -> None:
        fixed = compile_fixed_mana_kicker(
            material_line="Kicker {2}{G}",
            oracle_line="Kicker {2}{G}",
            line_index=0,
        )
        assert fixed is not None
        source = KickerSource("card-1", "card-1@1", "oracle-k")
        receipt = KickerReceipt(source, fixed.ability_id, fixed.fingerprint, (1,))
        self.assertTrue(
            receipt.linked_to(source, ability_id=fixed.ability_id, fingerprint=fixed.fingerprint, ordinal=1)
        )
        for bad_source in (
            KickerSource("card-2", "card-2@1", "oracle-k"),
            KickerSource("card-1", "card-1@2", "oracle-k"),
            KickerSource("card-1", "card-1@1", "oracle-other"),
        ):
            self.assertFalse(
                receipt.linked_to(bad_source, ability_id=fixed.ability_id, fingerprint=fixed.fingerprint, ordinal=1)
            )
        self.assertFalse(
            receipt.linked_to(source, ability_id="ab2", fingerprint=fixed.fingerprint, ordinal=1)
        )
        self.assertFalse(
            receipt.linked_to(source, ability_id=fixed.ability_id, fingerprint="0" * 64, ordinal=1)
        )
        self.assertFalse(
            receipt.linked_to(source, ability_id=fixed.ability_id, fingerprint=fixed.fingerprint, ordinal=2)
        )
        self.assertFalse(
            receipt.linked_to(source, ability_id=fixed.ability_id, fingerprint=fixed.fingerprint, ordinal=True)
        )

        # Paired receipt stays bound to its own descriptor and exact paid ordinals.
        pair = PairedManaKickerSpec(("{U}", "{R}"))
        paid_first = PairedKickerPaid(pair.fingerprint, pair.prices, 1, 1)
        pair_receipt = KickerReceipt.from_pair(source, pair, paid_first)
        self.assertTrue(
            pair_receipt.linked_to(source, ability_id="paired-kicker", fingerprint=pair.fingerprint, ordinal=1)
        )
        self.assertFalse(
            pair_receipt.linked_to(source, ability_id="paired-kicker", fingerprint=pair.fingerprint, ordinal=2)
        )

        # Multikicker receipt counts repetitions without inventing new ordinals.
        multi = FixedManaMultikickerSpec("ab1", {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0})
        multi_receipt = KickerReceipt(source, "ab1", multi.fingerprint, (1,), repetitions=3)
        self.assertEqual(3, multi_receipt.count)
        self.assertFalse(
            multi_receipt.linked_to(source, ability_id="ab1", fingerprint=multi.fingerprint, ordinal=2)
        )

        # KickerSource.from_cast rejects mismatched source/controller/incarnation/schema mixing.
        card_obj = SimpleNamespace(object_id="card-1", logical_object_id="card-1@1", oracle_id="oracle-k")
        host = SimpleNamespace(state=SimpleNamespace(cards={"card-1": card_obj}))
        program = SimpleNamespace(oracle_id="oracle-k")
        good_ctx = {
            "event": "spell.cast",
            "object_id": "card-1",
            "logical_object_id": "card-1@1",
            "source_logical_object_id": "card-1@1",
            "controller": "A",
            "stack": "S1",
            "kicked": True,
            "schema_version": 9,
            PAIRED_KICKER_PAID_FIELD: paid_first.to_dict(),
        }
        self.assertEqual(
            source,
            KickerSource.from_cast(host, program, good_ctx, controller="A", source_object_id="card-1"),
        )
        for bad_ctx in (
            {**good_ctx, "event": "permanent.enter"},
            {**good_ctx, "controller": "B"},
            {**good_ctx, "stack": ""},
            {**good_ctx, "source_logical_object_id": "card-1@9"},
            {**good_ctx, "kicked": False},
            {**good_ctx, "schema_version": 10, "kicker_fingerprint": "a" * 64},
        ):
            with self.subTest(bad_ctx=bad_ctx), self.assertRaises(ValueError):
                KickerSource.from_cast(host, program, bad_ctx, controller="A", source_object_id="card-1")


class B1F4SuspendRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _b1f4_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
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
        return session

    def _add_card(self, session, *, name: str, ref: str, seat: str = "A", zone: str = "hand") -> CardInstance:
        from quorune.oracle_ir import register_generated_programs

        engine = session.engine
        record = self.db.lookup(name)
        public = zone in {"battlefield", "graveyard", "exile", "command"}
        card = CardInstance(
            object_id=f"b1f4-susp:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return card

    def test_b1f4_702_62b_suspended_predicate_requires_exile_ability_and_positive_time(self) -> None:
        session = self._session(7026291)
        engine = session.engine
        card = self._add_card(session, name="Suspend Creature Fixture", ref="pred", zone="exile")
        card.counters["time"] = 1
        self.assertIsNotNone(suspended_card_spec(engine, card))

        # Must have a positive integer time counter (unrelated counters do not qualify).
        for bad_counters in ({}, {"time": 0}, {"time": -1}, {"time": True}, {"charge": 3}, {"stun": 1}):
            with self.subTest(counters=bad_counters):
                card.counters = dict(bad_counters)
                self.assertIsNone(suspended_card_spec(engine, card))
        card.counters = {"time": 2}
        self.assertIsNotNone(suspended_card_spec(engine, card))

        # Must be a face-up card in exile.
        for bad_zone in ("hand", "library", "graveyard", "battlefield", "stack"):
            with self.subTest(zone=bad_zone):
                card.zone = bad_zone
                self.assertIsNone(suspended_card_spec(engine, card))
        card.zone = "exile"
        card.face_down = True
        self.assertIsNone(suspended_card_spec(engine, card))
        card.face_down = False
        card.object_kind = "spell_copy"
        self.assertIsNone(suspended_card_spec(engine, card))
        card.object_kind = "card"
        self.assertIsNotNone(suspended_card_spec(engine, card))

        # Granted suspend in exile qualifies only with positive time counter and current exile incarnation.
        plain = self._add_card(session, name="Island", ref="plain-ex", zone="exile")
        plain.counters["time"] = 1
        self.assertIsNone(suspended_card_spec(engine, plain))
        record_cast_suspension(engine, plain)
        self.assertIsNotNone(suspended_card_spec(engine, plain))
        plain.counters["time"] = 0
        self.assertIsNone(suspended_card_spec(engine, plain))

    def test_b1f4_702_62c_special_action_enforces_priority_owner_hand_and_nonland_gate(self) -> None:
        session = self._session(7026292, players=4)
        engine = session.engine
        bloom = self._add_card(session, name="Lotus Bloom", ref="bloom", seat="A", zone="hand")
        prepare_fixture_main_phase(session, "A")
        self.assertIsNotNone(build_suspend_offer(engine, "A", bloom))

        # Other seats cannot suspend A's card.
        for seat in ("B", "C", "D"):
            self.assertIsNone(build_suspend_offer(engine, seat, bloom))

        # Card outside hand cannot be offered for the Suspend special action.
        for bad_zone in ("exile", "graveyard", "library", "battlefield"):
            with self.subTest(zone=bad_zone):
                bloom.zone = bad_zone
                self.assertIsNone(build_suspend_offer(engine, "A", bloom))
        bloom.zone = "hand"

        # Prospective land type blocks Suspend even before targets or printed cost.
        with patch(
            "quorune.rules.cross_zone_characteristics.prospective_cross_zone_spell_type_line",
            return_value="Artifact Land",
        ):
            self.assertIsNone(build_suspend_offer(engine, "A", bloom))

        # Missing priority rejects commit_suspend without mutating state.
        before = authoritative_state_hash(engine.state)
        offer = build_suspend_offer(engine, "A", bloom)
        self.assertIsNotNone(offer)
        ability_id = offer.to_dict()["ability"]
        with self.assertRaises(GameRuleError):
            commit_suspend(engine, seat="B", response={"card": bloom.ref, "ability": ability_id})
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Legal special action bypasses the stack even with no printed mana cost.
        stack_before = tuple(engine.state.stack)
        result = session.act("pilot:A", {"action_id": offer.action_id, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", bloom.zone)
        self.assertEqual(3, bloom.counters.get("time"))
        self.assertEqual(stack_before, tuple(engine.state.stack))

    def test_b1f4_702_62d_without_mana_cost_option_respects_prohibition_and_tax(self) -> None:
        session = self._session(7026293, players=4)
        engine = session.engine
        bloom = self._add_card(session, name="Lotus Bloom", ref="free-bloom", seat="A", zone="exile")
        self._add_card(session, name="Sphere of Resistance", ref="tax", seat="B", zone="battlefield")
        engine.state.active_player = "B"
        engine.state.phase = "beginning"
        engine.state.step = "upkeep"
        # Cannot pay the mandatory {1} tax yet.
        self.assertEqual(
            (),
            engine._one_shot_exile_cast_options(
                actor="A",
                card=bloom,
                maximum_mana_value=None,
                producer=SUSPEND_EXILE_CAST_PRODUCER,
            ),
        )
        engine.state.players["A"].mana_pool["C"] = 1
        options = engine._one_shot_exile_cast_options(
            actor="A",
            card=bloom,
            maximum_mana_value=None,
            producer=SUSPEND_EXILE_CAST_PRODUCER,
        )
        self.assertEqual(1, len(options))
        self.assertEqual("without_mana_cost", options[0]["id"])
        self.assertEqual(1, options[0]["requirements"]["GENERIC"])

        # Casting prohibition still blocks even though normal timing is ignored.
        self._add_card(session, name="Grand Abolisher", ref="abolisher", seat="B", zone="battlefield")
        self.assertEqual(
            (),
            engine._one_shot_exile_cast_options(
                actor="A",
                card=bloom,
                maximum_mana_value=None,
                producer=SUSPEND_EXILE_CAST_PRODUCER,
            ),
        )


if __name__ == "__main__":
    unittest.main()
