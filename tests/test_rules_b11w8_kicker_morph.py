"""Rules B11-w8 tests for CR 702.33f (paired kicker schema v2) and CR 702.37a (Morph exclusions).

Verifies:
- CR 702.33f: `quorune.compiled_kicker._matches_printed_kicker` and `validate_kicker_commit`
  strictly validate `schema_version == 2` paired mana kicker contracts (equal-price and
  distinct-price) in printed order while rejecting reversed order, duplicate/extra lines,
  sticker kicker, tampered masks/projections, and mismatched incarnations.
- CR 702.33f: equal-price `schema_version == 2` `SpellCastEvent` dispatch, intervening
  recheck, and JSON replay round-trip, plus explicit non-cast `"if it was kicked with its
  [A] kicker"` compiler/handler boundary checks (confirming those remain fail-closed).
- CR 702.37a: `quorune.compiled_morph` strictly excludes multiface layouts, granted Morph
  without printed keyword, merged/composed permanents, face-bound objects, copy overrides
  (on printed lookup), and foreign-oracle trusted programs, while preserving normal-layout
  and explicit `use_copiable_source=True` behavior.
- CR 702.37a: live 4-player CommanderEngine offers Morph for a real admitted Morph card
  (Canyon Lurkers) and fails closed for multiface, granted, merged, face-bound, and
  copy-overridden cards with exact checkpoint hash replay parity.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session, prepare_fixture_main_phase
from quorune.card_programs.admission import CARD_PROGRAM_ADMISSION_FIELD, CompleteCardProgramAdmission
from quorune.compiled_kicker import (
    KickerSource,
    _matches_printed_kicker,
    compiled_kicker_spec,
    validate_kicker_commit,
)
from quorune.compiled_morph import (
    compiled_fixed_mana_face_down_method_spec,
    compiled_fixed_mana_morph_spec,
    printed_face_down_cast_methods,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.paired_kicker_triggers import paired_kicker_trigger_node
from quorune.entry_copy import COPIABLE_ORACLE_FIELD
from quorune.model import CardInstance, GameState
from quorune.morph import (
    MORPH_CAST_METHOD,
    FixedManaFaceDownMethodSpec,
    face_down_method_handler_descriptor,
)
from quorune.oracle_ir import register_generated_programs
from quorune.paired_kicker import (
    PAIRED_KICKER_PAID_FIELD,
    PAID_PAIRED_KICKER_LINKS,
    PAID_PAIRED_KICKER_PRICES,
    PairedKickerPaid,
    PairedManaKickerSpec,
    paired_kicker_descriptor,
    paired_kicker_spec,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.proposal import build_cast_offer
from quorune.rules.event_subscriptions import source_event_intervening_recheck
from quorune.rules.paired_kicker_triggers import (
    CAPABILITY as PAIRED_KICKER_TRIGGER_CAPABILITY,
    paired_kicker_trigger_condition,
    recheck_source_paired_kicker,
)
from quorune.rules.spell_cast_events import SpellCastEvent, SpellCastEventError
from quorune.trigger_discovery import semantic_event_matches
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card


def _add_card(engine, record, *, seat: str, zone: str, ref: str) -> CardInstance:
    timestamp = max(engine.state.timestamp_sequence, engine.state.event_sequence) + 1
    engine.state.timestamp_sequence = timestamp
    card = _build_card_instance(
        object_id=f'b11w8:{ref}',
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        zone=zone,
        owner=seat,
        controller=seat,
        zone_timestamp=timestamp,
        acquired_control_turn_count=-1,
        known_to=[seat] if zone in {'hand', 'library'} else list(engine.seats),
        revealed_to=[] if zone in {'hand', 'library'} else list(engine.seats),
    )
    return place_zone_card(engine.state, card, seat=card.owner, strict=True)


class RulesB11w8Kicker70233fTests(unittest.TestCase):
    """CR 702.33f — schema_version == 2 paired mana kicker & non-cast boundary."""

    def setUp(self) -> None:
        self.card = SimpleNamespace(
            object_id="b11w8-k",
            logical_object_id="b11w8-k@1",
            oracle_id="oracle-b11w8-k",
            owner="A",
            controller="A",
            ref="K1",
            zone="stack",
            annotations={},
        )
        self.record = SimpleNamespace(
            layout="normal",
            faces=(),
            oracle_id="oracle-b11w8-k",
            keywords=("Kicker",),
            oracle_text="Kicker {R} and/or {R}",
        )
        self.host = SimpleNamespace(
            card_record=lambda card: self.record if card is self.card else None,
            state=SimpleNamespace(active_player="A", cards={self.card.object_id: self.card}),
            active_seats=("A", "B", "C", "D"),
        )

    def test_b11w8_702_33f_schema_v2_paired_kicker_printed_line_and_commit_validation(self) -> None:
        equal_v2 = PairedManaKickerSpec(("{R}", "{R}"), schema_version=2)
        distinct_v2 = PairedManaKickerSpec(("{G}", "{U}"), schema_version=2)
        distinct_v1 = PairedManaKickerSpec(("{G}", "{U}"), schema_version=1)

        # Positive: equal-price v2 matches exact printed text, reminder text, period, and lowercase.
        for text in (
            "Kicker {R} and/or {R}",
            "Kicker {R} and/or {R}.",
            "Kicker {r}  and/or  {r} (You may pay an additional {R} as you cast this spell.)",
            "Flying\nKicker {R} and/or {R}\nWhen you cast this spell, draw a card.",
        ):
            with self.subTest(text=text):
                self.record.oracle_text = text
                self.assertTrue(_matches_printed_kicker(self.record, equal_v2))

        # Positive: distinct-price v2 matches exact printed order only; v1 rejects equal prices.
        self.record.oracle_text = "Kicker {G} and/or {U}"
        self.assertTrue(_matches_printed_kicker(self.record, distinct_v2))
        self.assertTrue(_matches_printed_kicker(self.record, distinct_v1))
        self.record.oracle_text = "Kicker {U} and/or {G}"
        self.assertFalse(_matches_printed_kicker(self.record, distinct_v2))
        self.assertFalse(_matches_printed_kicker(self.record, distinct_v1))

        # Negative: wrong price, single kicker, duplicate lines, extra kicker, sticker kicker.
        bad_texts = (
            "Kicker {G} and/or {G}",
            "Kicker {R} and/or {G}",
            "Kicker {R}",
            "Kicker {R} and/or {R}\nKicker {R} and/or {R}",
            "Kicker {R} and/or {R}\nKicker {G}",
            "Kicker {R} and/or {R}\nSticker kicker {1}",
            "Kicker {R} and/or {R} and/or {R}",
        )
        for bad in bad_texts:
            with self.subTest(bad=bad):
                self.record.oracle_text = bad
                self.assertFalse(_matches_printed_kicker(self.record, equal_v2))

        # Negative: sticker kicker keyword also blocks matching.
        self.record.oracle_text = "Kicker {R} and/or {R}"
        self.record.keywords = ("Kicker", "Sticker  Kicker")
        self.assertFalse(_matches_printed_kicker(self.record, equal_v2))
        self.record.keywords = ("Kicker",)

        # Full validate_kicker_commit path (only printed_kicker_spec patched; real compiled_kicker_spec
        # and _matches_printed_kicker execute end to end).
        first, second, both = equal_v2.cast_cost_options()
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=equal_v2):
            self.assertEqual(equal_v2, compiled_kicker_spec(self.host, self.card))
            for option, expected_ordinals in ((first, (1,)), (second, (2,)), (both, (1, 2))):
                receipt = validate_kicker_commit(self.host, self.card, option)
                self.assertEqual(expected_ordinals, receipt.ordinals)
                self.assertEqual(len(expected_ordinals), receipt.count)
                source = KickerSource.current(self.card)
                self.assertEqual(
                    1 in expected_ordinals,
                    receipt.linked_to(source, ability_id="paired-kicker", fingerprint=equal_v2.fingerprint, ordinal=1),
                )
                self.assertEqual(
                    2 in expected_ordinals,
                    receipt.linked_to(source, ability_id="paired-kicker", fingerprint=equal_v2.fingerprint, ordinal=2),
                )
                self.assertFalse(
                    receipt.linked_to(
                        KickerSource("b11w8-k", "b11w8-k@2", "oracle-b11w8-k"),
                        ability_id="paired-kicker",
                        fingerprint=equal_v2.fingerprint,
                        ordinal=expected_ordinals[0],
                    )
                )

            # Reject tampered projections and mismatched mask/fingerprint.
            with self.assertRaises(ValueError):
                validate_kicker_commit(self.host, self.card, {**first, PAID_PAIRED_KICKER_LINKS: [equal_v2.fingerprint + ":2"]})
            with self.assertRaises(ValueError):
                validate_kicker_commit(self.host, self.card, {**first, "id": "paired-kicker:2"})
            with self.assertRaises(ValueError):
                validate_kicker_commit(self.host, self.card, {**first, "kicker_fingerprint": "0" * 64})

            # Order/text drift before commit rolls back cleanly.
            self.record.oracle_text = "Kicker {R} and/or {G}"
            with self.assertRaises(ValueError):
                validate_kicker_commit(self.host, self.card, first)

    def test_b11w8_702_33f_equal_price_ordinal_dispatch_replay_and_noncast_boundary(self) -> None:
        pair = PairedManaKickerSpec(("{G}", "{G}"), schema_version=2)
        programs = [
            SimpleNamespace(
                oracle_id="oracle-b11w8-k",
                event="spell.cast",
                active_zone="stack",
                event_condition=paired_kicker_trigger_condition("{G}", spec=pair, ordinal=ordinal),
                capability_dependencies=(PAIRED_KICKER_TRIGGER_CAPABILITY,),
                effects=(),
                target_schema=None,
                coverage=(),
            )
            for ordinal in (1, 2)
        ]

        # Positive + interaction + JSON replay round-trip for first / second / both.
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=pair):
            for option, expected in zip(pair.cast_cost_options(), ((1,), (2,), (1, 2)), strict=True):
                paid = PairedKickerPaid.from_option(option)
                event = SpellCastEvent(
                    schema_version=9,
                    card_ref="K1",
                    object_id=self.card.object_id,
                    logical_object_id=self.card.logical_object_id,
                    controller="A",
                    origin="hand",
                    stack_ref="S1",
                    types=("creature",),
                    mana_value=2,
                    owner="A",
                    active_player="A",
                    caster_spell_number=1,
                    kicked=True,
                    has_x_cost=False,
                    has_adventure=False,
                    keywords=(),
                    phase="precombat_main",
                    targets=(),
                    creature_target_controllers=(),
                    mana_spent_total=2 + len(paid.selected_ordinals),
                    physical_card=True,
                    paired_kicker_paid=paid,
                )
                encoded = json.dumps(event.to_context(), sort_keys=True)
                restored_ctx = json.loads(encoded)
                self.assertEqual(event, SpellCastEvent.from_context(restored_ctx))
                matched = tuple(
                    ordinal
                    for ordinal, prog in enumerate(programs, 1)
                    if semantic_event_matches(self.host, prog, self.card, "spell.cast", restored_ctx)
                )
                self.assertEqual(expected, matched)
                for ordinal, prog in enumerate(programs, 1):
                    self.assertEqual(
                        ordinal in expected,
                        source_event_intervening_recheck(
                            self.host,
                            prog,
                            context={**restored_ctx, "event": "spell.cast"},
                            source_object_id=self.card.object_id,
                            controller="A",
                        ),
                    )
                # Tampered link projection fails closed.
                tampered = (
                    [pair.fingerprint + ":1"]
                    if expected == (1, 2)
                    else [pair.fingerprint + ":1", pair.fingerprint + ":2"]
                )
                with self.assertRaises(SpellCastEventError):
                    SpellCastEvent.from_context({**restored_ctx, PAID_PAIRED_KICKER_LINKS: tampered})
                # Missing paid receipt with price projection fails closed.
                bad_ctx = {**restored_ctx, "event": "spell.cast"}
                bad_ctx.pop(PAIRED_KICKER_PAID_FIELD)
                with self.assertRaises(ValueError):
                    recheck_source_paired_kicker(
                        self.host,
                        programs[0],
                        bad_ctx,
                        controller="A",
                        source_object_id=self.card.object_id,
                    )
                self.assertIn(PAID_PAIRED_KICKER_PRICES, restored_ctx)

        # Honest fail-closed boundary: schema v2 descriptor/parser and non-cast clauses remain outside v1.
        self.assertIsNone(paired_kicker_spec("Kicker {G} and/or {G}"))
        with self.assertRaises(ValueError):
            PairedManaKickerSpec.from_dict(pair.to_dict())
        with self.assertRaises(ValueError):
            paired_kicker_descriptor(pair)
        capabilities = load_default_capability_registry()
        for non_cast_line in (
            "When this creature enters, if it was kicked with its {G} kicker, return target creature an opponent controls to its owner's hand.",
            "If this spell was kicked with its {G} kicker, exile target artifact or enchantment an opponent controls.",
            "If it was kicked with its {G} kicker, it enters with a +1/+1 counter on it.",
        ):
            with self.subTest(non_cast_line=non_cast_line):
                residuals = []
                node = paired_kicker_trigger_node(
                    node_id="b11w8:nc",
                    line=non_cast_line,
                    material_line=non_cast_line,
                    span=SourceSpan(start=0, end=len(non_cast_line), line=1),
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNone(node)
                self.assertEqual([], residuals)


class RulesB11w8Morph70237aTests(unittest.TestCase):
    """CR 702.37a — multiface, granted, merged, face-bound, copy-override, and foreign-oracle exclusions."""

    def _admitted_morph_program(self, oracle_id: str, cost: str = "{3}{R}"):
        spec = FixedManaFaceDownMethodSpec.from_cost(cost, method=MORPH_CAST_METHOD)
        descriptor = face_down_method_handler_descriptor(spec)
        program = SimpleNamespace(
            oracle_id=oracle_id,
            handlers=(descriptor,),
            provenance={
                CARD_PROGRAM_ADMISSION_FIELD: CompleteCardProgramAdmission("exact", 0).to_dict()
            },
        )
        return spec, program

    def test_b11w8_702_37a_morph_exclusions_multiface_granted_merged_and_foreign_oracle(self) -> None:
        normal_rec = SimpleNamespace(oracle_id="oid-normal", layout="normal", faces=(), keywords=("Morph",))
        spec, program = self._admitted_morph_program("oid-normal")
        card = SimpleNamespace(
            object_id="obj-m",
            oracle_id="oid-normal",
            annotations={},
            permanent_composition=None,
            active_face=None,
        )

        def make_host(record, prog, *, db_record=None):
            return SimpleNamespace(
                card_record=lambda _c: record,
                card_db=SimpleNamespace(by_oracle_id=lambda _oid: db_record or record),
                semantics=SimpleNamespace(runtime_handler_programs_for_oracle=lambda *a, **kw: (prog,)),
                semantic_program_is_current_trusted=lambda p: p is prog,
            )

        # Positive: normal single-face printed Morph with admitted matching-oracle program succeeds.
        self.assertEqual(spec, compiled_fixed_mana_morph_spec(make_host(normal_rec, program), card))

        # Negative: every multiface layout and any non-empty faces tuple fails closed.
        for layout, faces in (
            ("modal_dfc", ({"name": "Front"}, {"name": "Back"})),
            ("transform", ({"name": "Front"}, {"name": "Back"})),
            ("split", ({"name": "Left"}, {"name": "Right"})),
            ("adventure", ({"name": "Creature"}, {"name": "Adventure"})),
            ("flip", ({"name": "Top"}, {"name": "Bottom"})),
            ("meld", ({"name": "Part"}, {"name": "Melded"})),
            ("normal", ({"name": "Extra"},)),
        ):
            with self.subTest(layout=layout):
                mf_rec = SimpleNamespace(oracle_id="oid-normal", layout=layout, faces=faces, keywords=("Morph",))
                self.assertEqual((), printed_face_down_cast_methods(mf_rec))
                self.assertIsNone(compiled_fixed_mana_morph_spec(make_host(mf_rec, program), card))

        # Negative: granted Morph without printed Morph keyword fails closed even with trusted program.
        plain_rec = SimpleNamespace(oracle_id="oid-normal", layout="normal", faces=(), keywords=("Flying",))
        granted_card = SimpleNamespace(
            object_id="obj-g",
            oracle_id="oid-normal",
            annotations={"granted_abilities": ["Morph {3}{R}"], "granted_keywords": ["Morph"]},
            permanent_composition=None,
            active_face=None,
        )
        self.assertEqual((), printed_face_down_cast_methods(plain_rec))
        self.assertIsNone(compiled_fixed_mana_morph_spec(make_host(plain_rec, program), granted_card))

        # Negative: merged/composed, face-bound, and copy-overridden cards fail closed on printed lookup.
        for label, bad_card in (
            ("merged", SimpleNamespace(object_id="obj-c", oracle_id="oid-normal", annotations={}, permanent_composition={"components": ("a", "b")}, active_face=None)),
            ("face_bound", SimpleNamespace(object_id="obj-f", oracle_id="oid-normal", annotations={}, permanent_composition=None, active_face="Front")),
            ("copy_override", SimpleNamespace(object_id="obj-x", oracle_id="oid-normal", annotations={"copy_overrides": {"oracle_id": "oid-other"}}, permanent_composition=None, active_face=None)),
        ):
            with self.subTest(exclusion=label):
                self.assertIsNone(
                    compiled_fixed_mana_face_down_method_spec(
                        make_host(normal_rec, program),
                        bad_card,
                        method=MORPH_CAST_METHOD,
                        use_copiable_source=False,
                    )
                )

        # Positive interaction: explicit use_copiable_source=True still resolves copiable oracle Morph.
        copied_card = SimpleNamespace(
            object_id="obj-copy",
            oracle_id="oid-shell",
            annotations={"copy_overrides": {COPIABLE_ORACLE_FIELD: "oid-normal"}},
            permanent_composition=None,
            active_face=None,
        )
        self.assertEqual(
            spec,
            compiled_fixed_mana_face_down_method_spec(
                make_host(SimpleNamespace(oracle_id="oid-shell", layout="normal", faces=(), keywords=()), program, db_record=normal_rec),
                copied_card,
                method=MORPH_CAST_METHOD,
                use_copiable_source=True,
            ),
        )

        # Negative: foreign-oracle trusted program cannot authorize a different card's Morph.
        _, foreign_program = self._admitted_morph_program("oid-foreign")
        self.assertIsNone(compiled_fixed_mana_morph_spec(make_host(normal_rec, foreign_program), card))

    def test_b11w8_702_37a_live_engine_morph_exclusion_and_replay(self) -> None:
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=110837, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            prepare_fixture_main_phase(session, "A")
            capabilities = load_default_capability_registry()

            morph_record = db.lookup("Canyon Lurkers")
            mdfc_record = db.lookup("Agadeem's Awakening // Agadeem, the Undercrypt")
            transform_record = db.lookup("Ambitious Farmhand // Seasoned Cathar")
            plain_record = db.lookup("Island")
            register_generated_programs(
                db,
                engine.semantics,
                (morph_record,),
                capability_registry=capabilities,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_effect_programs=True,
            )

            lurkers = _add_card(engine, morph_record, seat="A", zone="hand", ref="b11w8-lurkers")
            mdfc = _add_card(engine, mdfc_record, seat="A", zone="hand", ref="b11w8-mdfc")
            transform = _add_card(engine, transform_record, seat="A", zone="hand", ref="b11w8-transform")
            island = _add_card(engine, plain_record, seat="A", zone="hand", ref="b11w8-island")
            state.players["A"].mana_pool.update({"C": 3})

            # Positive: real admitted Morph card offers face-down cast for {3}.
            offer_res = build_cast_offer(engine, "A", lurkers, cast_method=MORPH_CAST_METHOD)
            self.assertEqual("payable", offer_res.status)
            self.assertIsNotNone(offer_res.offer)
            self.assertEqual("{3}", offer_res.offer.to_dict()["cost"])

            # Negative: multiface and unprinted/granted cards never expose a Morph offer.
            for excluded in (mdfc, transform, island):
                with self.subTest(card=excluded.printed_name):
                    denied = build_cast_offer(engine, "A", excluded, cast_method=MORPH_CAST_METHOD)
                    self.assertIsNone(denied.offer)

            # Negative: merged, face-bound, and copy-overridden Canyon Lurkers fail closed without mutating state.
            before_hash = authoritative_state_hash(state)
            lurkers.active_face = "Canyon Lurkers"
            self.assertIsNone(compiled_fixed_mana_morph_spec(engine, lurkers))
            lurkers.active_face = None

            lurkers.permanent_composition = {"components": ("a", "b")}
            self.assertIsNone(compiled_fixed_mana_morph_spec(engine, lurkers))
            lurkers.permanent_composition = None

            lurkers.annotations["copy_overrides"] = {"oracle_id": plain_record.oracle_id}
            self.assertIsNone(compiled_fixed_mana_morph_spec(engine, lurkers))
            lurkers.annotations.pop("copy_overrides", None)

            # Exact checkpoint replay hash parity.
            self.assertEqual(before_hash, authoritative_state_hash(state))
            envelope = json.loads(json.dumps(checkpoint_envelope(state)))
            restored = GameState.from_dict(envelope["state"])
            self.assertEqual(before_hash, authoritative_state_hash(restored))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
