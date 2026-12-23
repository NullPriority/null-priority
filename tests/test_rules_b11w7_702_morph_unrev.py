"""Rules B11-w7 live verification tests for CR 702.1a/b/c, CR 702.37c/e, and guards for 702.174b/196a/196b.

Covers:
- CR 702.1a: variable-only keyword cost extraction across fixed-activation
  keywords including Outlast ({T}), Ninjutsu, and Commander ninjutsu (with
  curly and straight apostrophes), plus live owner parity.
- CR 702.1b: live uncached reevaluation of granted keyword variables across
  granted Flashback (Fire // Ice), variable Echo, and experience-based Ward
  with CR 400.7 incarnation invalidation and checkpoint hash round-trip.
- CR 702.1c: 'The same is true for' variant/variable propagation over printed
  labels and keyword counters, plus live combat keyword share parity.
- CR 702.37c: live 4-player face-down Morph cast of variable-{X} Warbreak
  Trumpeter for {3}, stack/battlefield anonymity (CR 708.5), rollback on stale
  or untrusted contract, checkpoint round-trip, and CR 400.7 zone reset.
- CR 702.37e: live 4-player stackless turn-face-up special action (no stack
  object, priority retained, no ETB event, privacy lifted, exact X payment,
  opponent/phased-out/copy/missing-X/tampered-X fail-closed, checkpoint replay).
- Honest fail-closed guard checks for unpromoted CR 702.174b, 702.196a, 702.196b.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from common import DB_PATH, ROOT, keep_all, load_assets, load_fixture_decks, make_rules_fixture_session, make_session
from quorune.carddb import CardDatabase
from quorune.compiled_morph import compiled_fixed_mana_face_down_method_spec, current_face_down_spell_is_trusted
from quorune.compiler.echo_nodes import parse_variable_echo_cost, reevaluate_variable_echo_instance
from quorune.compiler.gift_card_spells import (
    PERMANENT_GIFT_ETB_CONDITION,
    PERMANENT_GIFT_ETB_TEMPLATE,
    compile_permanent_gift_etb_trigger_node,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.cycling_abilities import CyclingActivation, compile_ordinary_cycling_ability
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.flashback import (
    FlashbackError,
    granted_flashback_cast_option,
    live_card_flashback_variable_spec,
    reevaluate_granted_flashback,
    validate_granted_flashback_quote,
)
from quorune.keyword_counters import keyword_counter_abilities
from quorune.model import CardInstance, GameState
from quorune.morph import (
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    TURN_UP_ANNOUNCED_X_FIELD,
    VariableXFaceDownMethodSpec,
    current_morph_turn_up_x,
    public_face_down_status,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.aura_swap import aura_swap_variable_cost, parse_aura_swap_line
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.additional_tap_costs import reject_unbound_cast_declarations
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_offer, build_cast_proposal
from quorune.rules.combat_keyword_share import shared_creature_keywords
from quorune.rules.keyword_meta import (
    KEYWORD_FIXED_ACTIVATION_COSTS,
    KeywordCostSpec,
    KeywordMetaError,
    cycling_variable_cost_from_activation,
    evaluate_granted_keyword_variable,
    extract_keyword_variable_cost,
    parse_keyword_variable_cost,
    parse_same_is_true_for_list,
    propagate_same_is_true_for_clause,
    propagate_same_is_true_for_keywords,
)
from quorune.rules.morph_actions import (
    build_turn_face_up_offer,
    build_turn_face_up_offers,
    commit_turn_face_up,
)
from quorune.rules.transfigure import parse_transfigure_line, transfigure_variable_cost
from quorune.rules.ward_experience import ward_price_on_resolution
from quorune.transmute import fixed_transmute_ability
from quorune.trigger_participation import WardSpec
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from test_rules_b14w9_morph_702_37 import (
    FIXTURE_PATH,
    WARBREAK_ORACLE_ID,
    _add_fixture_card,
    _clear_pending_decision,
    _inject_variable_x_morph_program,
    _prepare_main_phase_priority,
    _resolve_top_with_passes,
    _warbreak_descriptor,
)
from test_rules_b7w3_gift_refs import _record as _gift_fixture_record
from native_database_fixture import native_database_teardown


class RulesB11w7KeywordMetaTests(unittest.TestCase):
    """CR 702.1a, 702.1b, 702.1c — cross-keyword meta rules."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(DB_PATH)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_b11w7_702_1a_variable_cost_exclusion_across_fixed_activation_keywords(self) -> None:
        # Newly covered Outlast / Ninjutsu / Commander ninjutsu fixed costs.
        self.assertEqual(("{t}",), KEYWORD_FIXED_ACTIVATION_COSTS["outlast"])
        self.assertIn("reveal this card from your hand", KEYWORD_FIXED_ACTIVATION_COSTS["ninjutsu"])
        self.assertIn(
            "return an unblocked attacking creature you control to its owner's hand",
            KEYWORD_FIXED_ACTIVATION_COSTS["commander ninjutsu"],
        )

        # Positive variable-only extraction across keyword families.
        cases = (
            ("Outlast {W}", "outlast", "{W}", ("{t}",)),
            ("Ninjutsu {1}{U}", "ninjutsu", "{1}{U}", KEYWORD_FIXED_ACTIVATION_COSTS["ninjutsu"]),
            (
                "Commander ninjutsu {U}{B}",
                "commander ninjutsu",
                "{U}{B}",
                KEYWORD_FIXED_ACTIVATION_COSTS["commander ninjutsu"],
            ),
            ("Scavenge {2}{B}", "scavenge", "{2}{B}", ("exile this card from your graveyard",)),
            ("Embalm {3}{W}", "embalm", "{3}{W}", ("exile this card from your graveyard",)),
            ("Eternalize {4}{U}{U}", "eternalize", "{4}{U}{U}", ("exile this card from your graveyard",)),
            ("Encore {3}{R}", "encore", "{3}{R}", ("exile this card from your graveyard",)),
            ("Reinforce X\u2013{1}{W}", "reinforce", "{1}{W}", ("discard this card",)),
            ("Bloodrush\u2014{1}{R}", "bloodrush", "{1}{R}", ("discard this card",)),
            ("Channel\u2014{2}{G}", "channel", "{2}{G}", ("discard this card",)),
            ("Basic landcycling {2}", "basic landcycling", "{2}", ("discard this card",)),
            ("Transfigure {1}{B}{B}", "transfigure", "{1}{B}{B}", ("sacrifice this permanent",)),
            ("Aura swap {2}{U}", "aura swap", "{2}{U}", ()),
        )
        for line, expected_kw, expected_var, expected_fixed in cases:
            with self.subTest(line=line):
                spec = parse_keyword_variable_cost(line)
                self.assertIsInstance(spec, KeywordCostSpec)
                self.assertEqual(expected_kw, spec.keyword)
                self.assertEqual(expected_var, spec.variable_cost)
                self.assertEqual(expected_fixed, spec.fixed_costs)

        # Negative: embedded fixed activation costs (including curly/straight apostrophes) fail closed.
        bad_lines = (
            "Outlast {W}, {T}",
            "Outlast {T}",
            "Ninjutsu {1}{U}, Reveal this card from your hand",
            "Ninjutsu {1}{U}, Return an unblocked attacking creature you control to its owner's hand",
            "Commander ninjutsu {U}{B}, Return an unblocked attacking creature you control to its owner\u2019s hand",
            "Ninjutsu {1}{U}, Return an unblocked attacker you control to hand",
            "Scavenge {2}{B}, Exile this card from your graveyard",
            "Encore {3}{R}, Exile this card from your graveyard",
            "Transfigure {1}{B}{B}, Sacrifice this permanent",
            "Cycling {2}, Discard this card",
            "Basic landcycling {2}, Discard this card",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                with self.assertRaises(KeywordMetaError):
                    parse_keyword_variable_cost(bad)

        # Curly apostrophe in direct extract_keyword_variable_cost also fails closed.
        with self.assertRaises(KeywordMetaError):
            extract_keyword_variable_cost(
                "ninjutsu",
                variable_cost="{1}{U}, return an unblocked attacking creature you control to its owner\u2019s hand",
            )

        # Live owner parity across cycling, transmute, transfigure, and aura swap.
        cycling_spec = compile_ordinary_cycling_ability(
            material_line="Cycling {X}{1}{U}",
            oracle_line="Cycling {X}{1}{U}",
            line_index=0,
        )
        cyc_cost = cycling_variable_cost_from_activation(CyclingActivation(cycling_spec))
        self.assertEqual(("cycling", "{X}{1}{U}"), (cyc_cost.keyword, cyc_cost.variable_cost))
        transmute = fixed_transmute_ability(
            material_line="Transmute {1}{U}{B}",
            oracle_line="Transmute {1}{U}{B}",
            line_index=0,
        )
        assert transmute is not None
        self.assertEqual("{1}{U}{B}", parse_keyword_variable_cost(f"Transmute {transmute.cost_text}").variable_cost)
        tf_spec = parse_transfigure_line("Transfigure {1}{B}{B}")
        assert tf_spec is not None
        self.assertEqual(("{1}{B}{B}", ("sacrifice this permanent",)), (
            transfigure_variable_cost(tf_spec).variable_cost,
            transfigure_variable_cost(tf_spec).fixed_costs,
        ))
        as_spec = parse_aura_swap_line("Aura swap {2}{U}")
        assert as_spec is not None
        self.assertEqual(("{2}{U}", ()), (
            aura_swap_variable_cost(as_spec).variable_cost,
            aura_swap_variable_cost(as_spec).fixed_costs,
        ))

    def test_b11w7_702_1b_granted_keyword_variable_live_reevaluation_and_checkpoint(self) -> None:
        session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=110702, players=2
        )
        engine = session.engine
        record = self.db.lookup("Fire // Ice")
        card = CardInstance(
            object_id="fixture:b11w7-fire-ice",
            ref="b11w7-fire-ice",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="graveyard",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players["A"].zones["graveyard"].append(card.object_id)

        # Granted Flashback live spec on Fire // Ice.
        fb_spec = live_card_flashback_variable_spec(
            engine, "A", card, grant_id="b11w7:past-in-flames"
        )
        fire_opt = granted_flashback_cast_option(fb_spec, {"chosen_face": "Fire"})
        ice_opt = granted_flashback_cast_option(fb_spec, {"chosen_face": "Ice"})
        self.assertEqual("{1}{R}", fire_opt["cost_text"])
        self.assertEqual("{1}{U}", ice_opt["cost_text"])
        self.assertEqual(fire_opt, validate_granted_flashback_quote(fb_spec, {"chosen_face": "Fire"}, fire_opt))
        with self.assertRaisesRegex(FlashbackError, "changed before commit"):
            validate_granted_flashback_quote(fb_spec, {"chosen_face": "Ice"}, fire_opt)

        # Live variable Echo reading player life + experience-based Ward evaluated together.
        echo_cost = parse_variable_echo_cost("Echo {X}, where X is your life total.")
        assert echo_cost is not None
        live_ward = WardSpec(experience_cost=True)
        ward_trigger = SimpleNamespace(controller="A", context={"ward_spec": live_ward.to_dict()})

        engine.state.players["A"].life = 17
        engine.state.players["A"].counters["experience"] = 3
        self.assertEqual(
            "Echo {17}",
            reevaluate_variable_echo_instance(
                echo_cost, engine.state, grant_id="b11w7:echo", evaluator=lambda s: s.players["A"].life
            ),
        )
        self.assertEqual(
            WardSpec(generic_cost=3).to_dict(),
            ward_price_on_resolution(engine.state.players, ward_trigger),
        )

        # Checkpoint round-trip preserves exact state hash and reevaluates identically.
        expected_hash = authoritative_state_hash(engine.state)
        envelope = json.loads(json.dumps(checkpoint_envelope(engine.state)))
        restored = GameState.from_dict(envelope["state"])
        self.assertEqual(expected_hash, authoritative_state_hash(restored))
        self.assertEqual(
            "Echo {17}",
            reevaluate_variable_echo_instance(
                echo_cost, restored, grant_id="b11w7:echo", evaluator=lambda s: s.players["A"].life
            ),
        )
        self.assertEqual(
            WardSpec(generic_cost=3).to_dict(),
            ward_price_on_resolution(restored.players, ward_trigger),
        )

        # Mutating live state changes reevaluated values with no stale cache.
        engine.state.players["A"].life = 4
        engine.state.players["A"].counters["experience"] = 0
        self.assertEqual(
            "Echo {4}",
            reevaluate_variable_echo_instance(
                echo_cost, engine.state, grant_id="b11w7:echo", evaluator=lambda s: s.players["A"].life
            ),
        )
        self.assertEqual(
            WardSpec(generic_cost=0).to_dict(),
            ward_price_on_resolution(engine.state.players, ward_trigger),
        )

        # Moving card across zones breaks incarnation identity and fails closed (CR 400.7).
        engine.move_card(card.object_id, "exile", log=False)
        with self.assertRaises(FlashbackError):
            reevaluate_granted_flashback(fb_spec, {"chosen_face": "Fire"})
        engine.move_card(card.object_id, "graveyard", log=False)
        with self.assertRaises(FlashbackError):
            reevaluate_granted_flashback(fb_spec, {"chosen_face": "Fire"})

        # Invalid evaluator outputs fail closed.
        for bad in (None, -1, True):
            bad_spec = SimpleNamespace(
                keyword="Echo", grant_id="bad", evaluator=lambda _s, v=bad: v, require_nonnegative_int=True
            )
            with self.assertRaises(KeywordMetaError):
                evaluate_granted_keyword_variable(bad_spec, engine.state)  # type: ignore[arg-type]

    def test_b11w7_702_1c_same_is_true_for_counters_variants_and_combat_share(self) -> None:
        counters = keyword_counter_abilities(
            {"hexproof from black": 2, "hexproof from white": 1, "hexproof from red": 0, "flying": 1}
        )
        clause = "The same is true for hexproof, protection, landwalk, and ward."
        self.assertEqual(
            ("hexproof", "protection", "landwalk", "ward"),
            parse_same_is_true_for_list(clause),
        )
        propagated = propagate_same_is_true_for_clause(
            "flying",
            clause,
            [
                counters,
                ["Protection from artifacts", "Islandwalk", "Ward\u2013Pay 2 life", "Shroud"],
            ],
        )
        self.assertEqual(
            (
                "Flying",
                "Hexproof from black",
                "Hexproof from white",
                "Islandwalk",
                "Protection from artifacts",
                "Ward\u2013Pay 2 life",
            ),
            propagated,
        )
        # Never collapses qualified variants to bare family names.
        for bare in ("hexproof", "Hexproof", "protection", "Protection", "ward", "Ward", "Shroud"):
            self.assertNotIn(bare, propagated)

        # Live combat_keyword_share parity with counter-derived qualified hexproof.
        host = SimpleNamespace(_effective_card_data=lambda labels, **kw: {"keywords": labels})
        self.assertEqual(
            ("Flying", "Hexproof From Black", "Hexproof From White"),
            shared_creature_keywords(host, (counters, ("Shroud",))),
        )
        with self.assertRaises(ValueError):
            shared_creature_keywords(host, (("Hexproof from purple",),))
        with self.assertRaises(ValueError):
            shared_creature_keywords(host, (("Trample over planeswalkers",),))

        # Negative clause parsing errors.
        for bad_clause in (
            "",
            "The same is true for .",
            "The same is true for flying, first strike, trample.",
            "The same is true for flying, , and trample.",
            "The same is true for flying and flying.",
            "Creatures also gain flying.",
        ):
            with self.subTest(bad_clause=bad_clause):
                with self.assertRaises(KeywordMetaError):
                    parse_same_is_true_for_list(bad_clause)
        with self.assertRaises(KeywordMetaError):
            propagate_same_is_true_for_keywords("", (), [["Flying"]])


class RulesB11w7MorphAndGuardsTests(unittest.TestCase):
    """CR 702.37c / 702.37e live 4-player verification + honest guards for 702.174b/196a/196b."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()
        cls.temporary = tempfile.TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "b11w7-morph.sqlite3"
        build_fixture_database([FIXTURE_PATH], db_path)
        cls.fixture_db = CardDatabase(db_path)
        cls.warbreak_record = cls.fixture_db.by_oracle_id(WARBREAK_ORACLE_ID)
        cls.warbreak_descriptor = _warbreak_descriptor(cls.capabilities, cls.warbreak_record)
        cls.warbreak_spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fixture_db.close()
        cls.temporary.cleanup()

    def test_b11w7_702_37c_face_down_cast_characteristics_privacy_rollback_and_replay(self) -> None:
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=110737, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            _prepare_main_phase_priority(session, seat="A")

            card = _add_fixture_card(
                engine, self.fixture_db, seat="A", name="Warbreak Trumpeter", zone="hand", ref="b11w7-37c"
            )
            state.players["A"].mana_pool.update({"C": 3})

            # Untrusted card fails closed (no unauthorized face-down offer).
            with _inject_variable_x_morph_program(
                engine, self.warbreak_record, self.warbreak_descriptor, inject_program=False
            ):
                denied = build_cast_offer(engine, "A", card, cast_method=MORPH_CAST_METHOD)
                self.assertIsNone(denied.offer)
                self.assertEqual("morph_contract_unavailable", denied.reason)

            with _inject_variable_x_morph_program(engine, self.warbreak_record, self.warbreak_descriptor):
                proposal = build_cast_proposal(
                    engine,
                    CastProposalRequest(
                        actor="A",
                        card_ref=card.ref,
                        zones=("hand",),
                        cast_method=MORPH_CAST_METHOD,
                    ),
                )
                commit_cast(engine, proposal, {})
                self.assertEqual("stack", card.zone)
                self.assertTrue(card.face_down)
                self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
                self.assertTrue(current_face_down_spell_is_trusted(engine, state.stack[-1], card))

                # Face-down characteristics on the stack match CR 702.37c / 708.2.
                eff_stack = engine._effective_card_data(card)
                self.assertEqual("", eff_stack["name"])
                self.assertEqual("", eff_stack["mana_cost"])
                self.assertEqual(0, eff_stack["mana_value"])
                self.assertEqual("Creature", eff_stack["type_line"])
                self.assertEqual("2", eff_stack["power"])
                self.assertEqual("2", eff_stack["toughness"])
                self.assertEqual([], eff_stack["keywords"])

                # Hidden info on stack (CR 708.5).
                opp_stack = json.dumps(session.packet("pilot:B", full=True), sort_keys=True)
                self.assertNotIn("Warbreak Trumpeter", opp_stack)
                self.assertIn("Face-down spell", opp_stack)

                # Resolve face-down spell onto battlefield preserving identical 2/2 characteristics.
                _resolve_top_with_passes(session, card)
                _clear_pending_decision(engine)
                self.assertEqual("battlefield", card.zone)
                self.assertTrue(card.face_down)
                eff_bf = engine._effective_card_data(card)
                self.assertEqual(eff_stack["name"], eff_bf["name"])
                self.assertEqual(eff_stack["type_line"], eff_bf["type_line"])
                self.assertEqual(("2", "2"), (eff_bf["power"], eff_bf["toughness"]))
                self.assertEqual("morph", public_face_down_status(card)[0])

                # Checkpoint replay preserves exact state hash.
                expected_hash = authoritative_state_hash(state)
                restored = GameState.from_dict(json.loads(json.dumps(checkpoint_envelope(state)))["state"])
                self.assertEqual(expected_hash, authoritative_state_hash(restored))
                self.assertTrue(restored.cards[card.object_id].face_down)

                # CR 400.7 zone departure resets face-down morph annotations.
                ZoneTransitionOwner(engine).move_card(card.object_id, "graveyard", reason="b11w7_37c_exit")
                self.assertFalse(card.face_down)
                self.assertNotIn(MORPH_FACE_DOWN_ANNOTATION, card.annotations)
                self.assertNotIn(MORPH_METHOD_ANNOTATION, card.annotations)
        finally:
            db.close()

    def test_b11w7_702_37e_turn_face_up_special_action_no_stack_no_etb_and_replay(self) -> None:
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=110738, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            _prepare_main_phase_priority(session, seat="A")

            card = _add_fixture_card(
                engine, self.fixture_db, seat="A", name="Warbreak Trumpeter", zone="hand", ref="b11w7-37e"
            )
            state.players["A"].mana_pool.update({"C": 5, "R": 1})

            seen_events: list[str] = []
            turn_up_x_seen: list[int | None] = []
            orig_dispatch = engine._dispatch_semantic_event

            def spy_dispatch(event, context, **kwargs):
                seen_events.append(event)
                if event == TURN_FACE_UP_EVENT:
                    turn_up_x_seen.append(context.get(TURN_UP_ANNOUNCED_X_FIELD))
                return orig_dispatch(event, context, **kwargs)

            with _inject_variable_x_morph_program(engine, self.warbreak_record, self.warbreak_descriptor):
                proposal = build_cast_proposal(
                    engine,
                    CastProposalRequest(
                        actor="A",
                        card_ref=card.ref,
                        zones=("hand",),
                        cast_method=MORPH_CAST_METHOD,
                    ),
                )
                commit_cast(engine, proposal, {})
                _resolve_top_with_passes(session, card)
                _clear_pending_decision(engine)
                _prepare_main_phase_priority(session, seat="A")

                # Opponent cannot turn A's face-down permanent face up.
                self.assertIsNone(build_turn_face_up_offer(engine, "B", card, announced_x=1))
                # Phased-out permanent cannot be turned face up.
                card.phased_out = True
                self.assertIsNone(build_turn_face_up_offer(engine, "A", card, announced_x=1))
                card.phased_out = False
                # Copy override excludes printed Morph lookup.
                card.annotations["copy_overrides"] = {"oracle_id": "other-oid"}
                self.assertIsNone(
                    compiled_fixed_mana_face_down_method_spec(
                        engine, card, method=MORPH_CAST_METHOD, use_copiable_source=False
                    )
                )
                card.annotations.pop("copy_overrides", None)

                # With {2}{R} left, only X=0 ({R}) and X=1 ({2}{R}) are affordable (X=2 needs {4}{R}).
                offers = build_turn_face_up_offers(engine, "A", card, max_x=2)
                self.assertEqual([0, 1], [o.to_dict()["x"] for o in offers])
                offer_x1 = build_turn_face_up_offer(engine, "A", card, announced_x=1)
                self.assertIsNotNone(offer_x1)

                # Missing X and tampered X fail closed without spending mana.
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(engine, seat="A", response={"card": card.ref})
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(
                        engine,
                        seat="A",
                        response={
                            "card": card.ref,
                            "x": 0,
                            "expiry_revision": offer_x1.expiry_revision,
                            "proposal_fingerprint": offer_x1.fingerprint,
                        },
                    )
                self.assertTrue(card.face_down)
                self.assertEqual(2, state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(1, state.players["A"].mana_pool.get("R", 0))

                before_lid = card.logical_object_id
                before_ts = card.zone_timestamp
                seen_events.clear()
                with mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                    commit_turn_face_up(
                        engine,
                        seat="A",
                        response={
                            "card": card.ref,
                            "x": 1,
                            "expiry_revision": offer_x1.expiry_revision,
                            "proposal_fingerprint": offer_x1.fingerprint,
                        },
                    )

                # Special action: no stack object, priority retained, same incarnation, no ETB events.
                self.assertFalse(card.face_down)
                self.assertEqual([], list(state.stack))
                self.assertEqual("A", state.priority_player)
                self.assertEqual(before_lid, card.logical_object_id)
                self.assertGreater(card.zone_timestamp, before_ts)
                self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(0, state.players["A"].mana_pool.get("R", 0))
                self.assertEqual([1], turn_up_x_seen)
                self.assertIn(TURN_FACE_UP_EVENT, seen_events)
                self.assertNotIn("permanent.enter", seen_events)
                self.assertNotIn("permanent.enter.self", seen_events)
                self.assertEqual(1, current_morph_turn_up_x(card))
                self.assertIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)

                # Privacy lifted after turning face up.
                opp_after = json.dumps(session.packet("pilot:B", full=True)["state"], sort_keys=True)
                self.assertIn("Warbreak Trumpeter", opp_after)

                # Checkpoint replay preserves exact hash and bound X.
                expected_hash = authoritative_state_hash(state)
                restored = GameState.from_dict(json.loads(json.dumps(checkpoint_envelope(state)))["state"])
                self.assertEqual(expected_hash, authoritative_state_hash(restored))
                self.assertEqual(1, current_morph_turn_up_x(restored.cards[card.object_id]))
        finally:
            db.close()

    def test_b11w7_unpromoted_702_174b_and_702_196_guards_fail_closed(self) -> None:
        # CR 702.174b: compiler produces permanent Gift ETB node, awaiting zone_trigger_processing hook.
        node = compile_permanent_gift_etb_trigger_node(
            node_id="b11w7:gift",
            record=_gift_fixture_record("Gift Bear", "Gift a Food", "Creature — Bear"),
            keyword_line="Gift a Food",
            span=SourceSpan(0, 11, 1),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            residuals=[],
        )
        assert node is not None
        self.assertEqual(PERMANENT_GIFT_ETB_TEMPLATE, node.template_id)
        self.assertEqual(PERMANENT_GIFT_ETB_CONDITION, node.event_condition)
        self.assertTrue(node.exact)

        # CR 702.196a / 702.196b: Beam me up declarations remain strictly fail-closed.
        for payload in (
            {"id": "cast+beam_me_up"},
            {"payment": "beam_me_up_return"},
        ):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ValueError, "Beam me up"):
                    reject_unbound_cast_declarations(payload)


if __name__ == "__main__":
    unittest.main()
