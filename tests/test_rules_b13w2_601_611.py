"""B13-w2 verification tests for remaining blocked rules in CR 601, 602, 604, 609, and 611."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.activation_cost_modifiers import (
    FixedActivationCostModifierSpec,
    activation_cost_prices,
)
from quorune.all_colors import AllColorsCharacteristicDefinitionSpec
from quorune.basic_land_types import AllNonbasicLandTypesDefinitionSpec
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.characteristic_fragments import (
    AllCreatureTypesCharacteristicDefinitionSpec,
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
    ColorlessCharacteristicDefinitionSpec,
    FixedCreatureSubtypeDefinitionSpec,
    PowerToughnessCalculation,
    QueryCharacteristicModifierSpec,
    QueryPowerToughnessDefinitionSpec,
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import ObjectDescription, ObjectQueryResult, object_matches_query
from quorune.public_characteristic_aggregates import (
    current_creature_power_control,
    greatest_power_creatures,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.activation.query import activation_actor_allowed
from quorune.rules.casting.blitz import GrantedBlitzPrice, grant_paid_battlefield_blitz
from quorune.rules.entry_enchantment_setting import (
    ENTRY_ENCHANTMENT_FIELD,
    EntryEnchantmentSetting,
    commit_resolution_entry_enchantment,
    resolution_entry_type_characteristics,
)
from quorune.rules.entry_subtype_grants import EntrySubtypeGrant, commit_entry_subtype_grants
from quorune.rules.planar_vote import SUFFIX as PLANAR_VOTE_SUFFIX
from quorune.rules.retained_die_roll import (
    BoundaryRequired,
    RetainedDieChoiceRequired,
    plan_replaced_game_die,
)
from quorune.semantic_choices.bolster import FixedBolsterChoiceHandler
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.rules.opponent_greatest_power_exile import greatest_power_exile_effect
from quorune.semantic_choices.opponent_greatest_power_exile import (
    complete_greatest_power_exile,
    prepare_greatest_power_exile,
)
from quorune.semantic_runtime.battlefield_blitz import (
    BattlefieldBlitzHandler,
    BattlefieldBlitzKind,
    GRANTED_BLITZ_FIELD,
)
from quorune.zone_transitions import ZoneTransitionOwner


ALL_IN_GAME_ZONES = (
    "library",
    "hand",
    "graveyard",
    "exile",
    "command",
    "stack",
    "battlefield",
)


class _StubChoiceQuery:
    def __init__(self, rows: tuple[ObjectQueryResult, ...], active_seats: tuple[str, ...] = ("A", "B", "C", "D")):
        self._rows = rows
        self.active_seats = active_seats

    def objects(self, *, zones=(), controller=None):
        return tuple(
            row
            for row in self._rows
            if (not zones or row.zone in zones)
            and (controller is None or row.controller == controller)
        )


def _creature_row(
    object_id: str,
    ref: str,
    *,
    controller: str,
    power: int,
    toughness: int,
    zone: str = "battlefield",
    known_to_actor: bool = True,
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=object_id,
        ref=ref,
        printed_name=f"Creature {ref}",
        owner=controller,
        controller=controller,
        zone=zone,
        types=("creature",),
        effective_power=power,
        effective_toughness=toughness,
        logical_object_id=f"logical:{object_id}",
        known_to_actor=known_to_actor,
    )


class RulesB13w2Cr601To611Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def _make_session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        return session

    def test_b13w2_601_2_ordered_cast_rollback_privacy_and_replay(self):
        session = self._make_session(601201, players=4)
        engine = session.engine
        island = find_fixture_card(engine, "A", "Island")
        ring = find_fixture_card(engine, "A", "Sol Ring")
        secret_c = engine.state.cards[engine.state.players["C"].zones["hand"][0]]
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        engine.move_card(ring.object_id, "hand", log=False)
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        # Negative 1: wrong active player rejects without mutation (CR 601.3 / 601.2).
        engine.state.active_player = "B"
        before_hash = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "active player"):
            engine._cast("A", {"card": ring.ref, "pay": "auto"})
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        engine.state.active_player = "A"

        # Negative 2: mid-cast failure rolls back every partial state change (CR 734).
        decision = engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        capability = engine.permissions.capability_for("pilot:A")
        self.assertEqual(decision.decision_id, capability.decision_id)
        before_hash = authoritative_state_hash(engine.state)
        staged_option = {
            "id": "normal",
            "requirements": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "selected_additional_costs": [{"kind": "discard", "cards": ["missing-ref"]}],
        }
        with patch.object(engine, "_cast_cost_options", return_value=[staged_option]):
            failed = engine.try_submit(
                token=capability.token,
                principal="pilot:A",
                action="cast",
                payload={"card": ring.ref, "pay": "auto"},
            )
        self.assertFalse(failed.ok)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.cards[island.object_id].tapped)
        self.assertEqual("hand", engine.state.cards[ring.object_id].zone)
        self.assertEqual([], engine.state.stack)
        self.assertFalse(engine.permissions.capability_for("pilot:A").consumed)

        # Positive: legal cast completes in order, puts spell on stack, returns priority, resolves.
        session.commands.clear()
        cast_res = session.act("pilot:A", {"action_id": f"cast:{ring.ref}", "pay": "auto"})
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertEqual("stack", engine.state.cards[ring.object_id].zone)
        self.assertEqual(1, len(engine.state.stack))
        self.assertTrue(engine.state.cards[island.object_id].tapped)
        self.assertEqual("A", engine.state.priority_player)

        # Hidden info: Seat C hand card ref must not leak to A/B/D packets.
        for viewer in ("A", "B", "D"):
            self.assertNotIn(secret_c.ref, json.dumps(session.packet(f"pilot:{viewer}", full=True)))

        # Resolve through priority passes and verify exact replay.
        for _ in range(8):
            if not engine.state.stack:
                break
            actor = session.pending_principals()[0]
            passed = session.act(actor, {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        self.assertEqual("battlefield", engine.state.cards[ring.object_id].zone)
        with tempfile.TemporaryDirectory() as tmp:
            rec_dir = Path(tmp) / "b13w2-601-2"
            session.save(rec_dir)
            replay = replay_record(rec_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_b13w2_602_2_activation_authority_owner_without_controller_and_rollback(self):
        session = self._make_session(602201, players=4)
        engine = session.engine
        ring = find_fixture_card(engine, "A", "Sol Ring")
        secret_c = engine.state.cards[engine.state.players["C"].zones["hand"][0]]
        engine.move_card(ring.object_id, "battlefield", controller="A", log=False)
        ability = engine._activated_abilities(ring)[0]
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        # Positive & Negative: controller may activate on battlefield; non-controller cannot.
        self.assertTrue(activation_actor_allowed(engine, "A", ring, ability))
        self.assertFalse(activation_actor_allowed(engine, "B", ring, ability))

        # Off-battlefield (no controller): owner may activate, non-owner may not.
        grave_ability = SimpleNamespace(
            zones=("graveyard",),
            mana_ability=False,
            activation_grantor=None,
            sorcery_speed=False,
        )
        grave_card = CardInstance(
            object_id="b13w2-gy-obj",
            ref="b13w2-gy-ref",
            oracle_id="b13w2-gy-oracle",
            printed_name="Grave Card",
            owner="A",
            controller=None,
            zone="graveyard",
        )
        self.assertTrue(activation_actor_allowed(engine, "A", grave_card, grave_ability))
        self.assertFalse(activation_actor_allowed(engine, "B", grave_card, grave_ability))

        # Negative: wrong principal attempting activation rolls back with identical state hash.
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        before_hash = authoritative_state_hash(engine.state)
        rejected = session.act("pilot:B", {"action_id": f"activate:{ring.ref}:{ability.ability_id}"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.cards[ring.object_id].tapped)

        # Positive: controller activates Sol Ring mana ability and generates {C}{C}.
        session.commands.clear()
        activated = session.act("pilot:A", {"action_id": f"activate:{ring.ref}:{ability.ability_id}"})
        self.assertTrue(activated.ok, activated.summary)
        self.assertTrue(engine.state.cards[ring.object_id].tapped)
        self.assertEqual(2, engine.state.players["A"].mana_pool.get("C", 0))

        # Hidden info + replay check.
        for viewer in ("A", "B", "D"):
            self.assertNotIn(secret_c.ref, json.dumps(session.packet(f"pilot:{viewer}", full=True)))
        with tempfile.TemporaryDirectory() as tmp:
            rec_dir = Path(tmp) / "b13w2-602-2"
            session.save(rec_dir)
            replay = replay_record(rec_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_b13w2_602_2b_activation_shares_price_pipeline_and_fails_closed(self):
        # Cost pipeline: increase (+2) then reduction (-4) with minimum (1) applied cleanly.
        base = {"GENERIC": 2, "R": 1}
        priced = activation_cost_prices(
            base,
            (
                FixedActivationCostModifierSpec(2, subject_relation="any"),
                FixedActivationCostModifierSpec(-4, subject_relation="any", minimum_mana=1),
            ),
        )
        self.assertEqual({"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 1, "U": 0, "W": 0}, dict(priced[0].requirements))

        # Uncompiled cost fails closed via activation_availability with no mutation.
        from quorune.abilities import ActivatedAbility
        from quorune.rules.activation.availability import activation_availability

        session = self._make_session(602202, players=2)
        engine = session.engine
        ring = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(ring.object_id, "battlefield", controller="A", log=False)
        before_hash = authoritative_state_hash(engine.state)
        uncompiled = ActivatedAbility(
            ability_id="b13w2-uncompiled",
            line_index=99,
            oracle_line="Do something weird: Draw a card.",
            cost_text="Do something weird",
            effect_text="Draw a card.",
            zones=("battlefield",),
            mana={},
            mana_ability=True,
            random_discard_payment=1,
        )
        self.assertFalse(uncompiled.compiled_cost)
        status, reason = activation_availability(engine, "A", ring, uncompiled)
        self.assertEqual(("unresolved", "unresolved_cost_semantics"), (status, reason))
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

    def test_b13w2_604_3_all_zone_and_outside_game_cdas_add_and_override(self):
        def _card(zone: str) -> CardInstance:
            return CardInstance(
                object_id=f"cda-{zone}",
                ref=f"CDA-{zone}",
                oracle_id=f"oracle-{zone}",
                printed_name="CDA Subject",
                owner="A",
                controller="A",
                zone=zone,
            )

        # All-colors override works in all 7 in-game zones + outside_game.
        all_colors_base = {
            "name": "All Colors",
            "mana_cost": "{4}",
            "mana_value": 4,
            "type_line": "Artifact Creature — Golem",
            "oracle_text": "",
            "colors": [],
            "keywords": [],
            "power": "3",
            "toughness": "3",
            "ability_fragments": [ability_fragment_to_dict(AllColorsCharacteristicDefinitionSpec())],
            "activated_abilities": [],
        }
        for zone in (*ALL_IN_GAME_ZONES, "outside_game"):
            self.assertEqual(set("WUBRG"), set(evaluate_card_characteristics(_card(zone), all_colors_base)["colors"]))

        # Devoid (colorless override) overrides printed blue color in all zones + outside_game.
        devoid_base = {
            **all_colors_base,
            "colors": ["U"],
            "ability_fragments": [ability_fragment_to_dict(ColorlessCharacteristicDefinitionSpec())],
        }
        for zone in (*ALL_IN_GAME_ZONES, "outside_game"):
            self.assertEqual([], evaluate_card_characteristics(_card(zone), devoid_base)["colors"])

        # Changeling + FixedCreatureSubtype + AllNonbasicLandTypes add subtypes in all zones + outside_game.
        changeling_base = {
            **all_colors_base,
            "type_line": "Creature — Shapeshifter",
            "ability_fragments": [ability_fragment_to_dict(AllCreatureTypesCharacteristicDefinitionSpec())],
        }
        for zone in (*ALL_IN_GAME_ZONES, "outside_game"):
            tl = evaluate_card_characteristics(_card(zone), changeling_base)["type_line"]
            self.assertIn("Elf", tl)
            self.assertIn("Dragon", tl)

        fixed_sub_base = {
            **all_colors_base,
            "type_line": "Creature",
            "ability_fragments": [ability_fragment_to_dict(FixedCreatureSubtypeDefinitionSpec(("bear", "spirit")))],
        }
        self.assertIn("Bear", evaluate_card_characteristics(_card("outside_game"), fixed_sub_base)["type_line"])

        land_sub_base = {
            **all_colors_base,
            "type_line": "Land",
            "power": None,
            "toughness": None,
            "ability_fragments": [ability_fragment_to_dict(AllNonbasicLandTypesDefinitionSpec())],
        }
        self.assertIn("Urza'S", evaluate_card_characteristics(_card("outside_game"), land_sub_base)["type_line"])

        # P/T CDA evaluates with resolver in all zones, and treats * as 0 preserving offset outside_game.
        pt_spec = QueryPowerToughnessDefinitionSpec(
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.ALL_ZONES,
                query=ObjectQuerySpec(zones=("graveyard",), types_all=("sorcery",)),
            ),
            define_power=True,
            define_toughness=True,
            power_adjustment=0,
            toughness_adjustment=1,
            schema_version=2,
        )
        pt_base = {
            **all_colors_base,
            "power": "*",
            "toughness": "*+1",
            "ability_fragments": [ability_fragment_to_dict(pt_spec)],
        }
        for zone in ALL_IN_GAME_ZONES:
            ev = evaluate_card_characteristics(_card(zone), pt_base, query_count_resolver=lambda _q: 4)
            self.assertEqual(("4", "5"), (ev["power"], ev["toughness"]))
        outside_ev = evaluate_card_characteristics(_card("outside_game"), pt_base)
        self.assertEqual(("0", "1"), (outside_ev["power"], outside_ev["toughness"]))

        # Layer-6 ability removal does not strip Layer-5 CDA; Morph hides CDA unless ignore_face_down=True.
        loss = ContinuousEffect(
            effect_id="loss",
            source_id="src",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=1,
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        bf_card = _card("battlefield")
        self.assertEqual(
            set("WUBRG"),
            set(evaluate_card_characteristics(bf_card, all_colors_base, runtime_effects=(loss,))["colors"]),
        )
        bf_card.face_down = True
        bf_card.annotations[MORPH_FACE_DOWN_ANNOTATION] = {
            "name": "",
            "mana_cost": "",
            "mana_value": 0,
            "text": "",
            "supertypes": [],
            "card_types": ["Creature"],
            "subtypes": [],
            "colors": [],
            "abilities": [],
            "power": 2,
            "toughness": 2,
        }
        self.assertEqual([], evaluate_card_characteristics(bf_card, all_colors_base)["colors"])
        self.assertEqual(
            set("WUBRG"),
            set(evaluate_card_characteristics(bf_card, all_colors_base, ignore_face_down=True)["colors"]),
        )

        # Negative: outside_game card carrying live runtime effects fails closed.
        with self.assertRaisesRegex(ValueError, "Outside-game card carries live effect state"):
            evaluate_card_characteristics(_card("outside_game"), all_colors_base, runtime_effects=(loss,))

    def test_b13w2_604_3a_five_cda_criteria_and_provenance(self):
        base = {
            "name": "Plain Bear",
            "mana_cost": "{1}{G}",
            "mana_value": 2,
            "type_line": "Creature — Bear",
            "oracle_text": "",
            "colors": ["G"],
            "keywords": [],
            "power": "2",
            "toughness": "2",
            "ability_fragments": [],
            "activated_abilities": [],
        }
        card = CardInstance(
            object_id="cda-3a",
            ref="CDA-3A",
            oracle_id="oracle-3a",
            printed_name="Plain Bear",
            owner="A",
            controller="A",
            zone="battlefield",
        )

        # Criterion (4): Layer-6 granted CDA fragments MUST NOT act as CDAs.
        for frag in (
            AllColorsCharacteristicDefinitionSpec(),
            ColorlessCharacteristicDefinitionSpec(),
            AllCreatureTypesCharacteristicDefinitionSpec(),
            QueryPowerToughnessDefinitionSpec(
                quantity=CharacteristicQuantitySpec(
                    scope=CharacteristicQuantityScope.ALL_ZONES,
                    query=ObjectQuerySpec(zones=("graveyard",), types_all=("sorcery",)),
                ),
                define_power=True,
                define_toughness=True,
            ),
        ):
            grant = ContinuousEffect(
                effect_id=f"grant:{type(frag).__name__}",
                source_id=card.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=5,
                operations=(ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(frag)),),
            )
            ev = evaluate_card_characteristics(
                card, base, runtime_effects=(grant,), query_count_resolver=lambda _q: 7
            )
            self.assertEqual(["G"], ev["colors"])
            self.assertEqual("Creature — Bear", ev["type_line"])
            self.assertEqual(("2", "2"), (ev["power"], ev["toughness"]))

        # Criterion (2): Copy provenance propagates CDA; copy clearing ability_fragments removes it.
        devoid_base = {
            **base,
            "colors": ["U"],
            "ability_fragments": [ability_fragment_to_dict(ColorlessCharacteristicDefinitionSpec())],
        }
        copied_away = CardInstance(
            object_id="cda-copy-clear",
            ref="CDA-CLEAR",
            oracle_id="oracle-copy-clear",
            printed_name="Devoid Drone",
            owner="A",
            controller="A",
            zone="battlefield",
            annotations={"copy_overrides": {"colors": ["U"], "ability_fragments": []}},
        )
        self.assertEqual(["U"], evaluate_card_characteristics(copied_away, devoid_base)["colors"])

        token_copy = CardInstance(
            object_id="cda-token-copy",
            ref="CDA-TOKEN",
            oracle_id="oracle-token-copy",
            printed_name="Token Copy",
            owner="A",
            controller="A",
            zone="graveyard",
            is_token=True,
            annotations={
                "token_copy_value_version": 1,
                "copy_overrides": {
                    "colors": ["U"],
                    "ability_fragments": [ability_fragment_to_dict(ColorlessCharacteristicDefinitionSpec())],
                },
            },
        )
        self.assertEqual([], evaluate_card_characteristics(token_copy, base)["colors"])

        # Criterion (5): Conditional QueryCharacteristicModifierSpec does NOT apply off battlefield.
        cond_mod = QueryCharacteristicModifierSpec(
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.ALL_ZONES,
                query=ObjectQuerySpec(zones=("graveyard",), types_all=("sorcery",)),
            ),
            power=3,
            toughness=3,
            minimum_count=2,
            calculation=PowerToughnessCalculation.FIXED_IF_THRESHOLD,
        )
        cond_base = {**base, "ability_fragments": [ability_fragment_to_dict(cond_mod)]}
        hand_card = CardInstance(
            object_id="cda-cond-hand",
            ref="CDA-COND-H",
            oracle_id="oracle-cond",
            printed_name="Cond Bear",
            owner="A",
            controller="A",
            zone="hand",
        )
        self.assertEqual(
            ("2", "2"),
            (
                evaluate_card_characteristics(hand_card, cond_base, query_count_resolver=lambda _q: 5)["power"],
                evaluate_card_characteristics(hand_card, cond_base, query_count_resolver=lambda _q: 5)["toughness"],
            ),
        )
        self.assertEqual(
            ("5", "5"),
            (
                evaluate_card_characteristics(card, cond_base, query_count_resolver=lambda _q: 5)["power"],
                evaluate_card_characteristics(card, cond_base, query_count_resolver=lambda _q: 5)["toughness"],
            ),
        )

    def test_b13w2_609_2_effect_zone_default_explicit_scope_and_privacy(self):
        bf_land = ObjectQueryResult(
            object_id="l-bf", ref="L-BF", printed_name="Forest", owner="A", controller="A",
            zone="battlefield", types=("land",), known_to_actor=True,
        )
        gy_land = ObjectQueryResult(
            object_id="l-gy", ref="L-GY", printed_name="Forest", owner="A", controller=None,
            zone="graveyard", types=("land",), known_to_actor=True,
        )
        hidden_land = ObjectQueryResult(
            object_id="l-hd", ref="L-HD", printed_name="Secret Forest", owner="B", controller=None,
            zone="hand", types=("land",), known_to_actor=False,
        )
        # Positive: unspecified zones default to battlefield only (CR 609.2).
        default_desc = ObjectDescription.for_effect(ObjectQuerySpec(types_all=("land",)))
        self.assertEqual(("battlefield",), default_desc.query.zones)
        self.assertTrue(object_matches_query(bf_land, default_desc))
        self.assertFalse(object_matches_query(gy_land, default_desc))
        self.assertFalse(object_matches_query(hidden_land, default_desc))

        # Explicit off-battlefield zone applies there and NOT to battlefield.
        gy_desc = ObjectDescription.for_effect(ObjectQuerySpec(zones=("graveyard",), types_all=("land",)))
        self.assertFalse(object_matches_query(bf_land, gy_desc))
        self.assertTrue(object_matches_query(gy_land, gy_desc))

        # Hidden information gate: even if query names "hand", unknown rows are rejected.
        hand_desc = ObjectDescription.for_effect(ObjectQuerySpec(zones=("hand",), types_all=("land",)))
        self.assertFalse(object_matches_query(hidden_land, hand_desc))

    def test_b13w2_609_5_no_default_tie_winner_across_effect_families(self):
        a1 = _creature_row("a1", "A1", controller="A", power=5, toughness=2)
        b1 = _creature_row("b1", "B1", controller="B", power=5, toughness=2)
        b2 = _creature_row("b2", "B2", controller="B", power=5, toughness=2)
        b3 = _creature_row("b3", "B3", controller="B", power=2, toughness=2)

        # Aggregates return ALL tied maxima with no default winner.
        tied = greatest_power_creatures((a1, b1, b2, b3))
        self.assertEqual(("a1", "b1", "b2"), tuple(r.object_id for r in tied))
        self.assertFalse(current_creature_power_control((a1, b1, b2, b3), "A", require_all=True))
        self.assertTrue(current_creature_power_control((a1, b1, b2, b3), "A", require_all=False))
        self.assertTrue(current_creature_power_control((a1, b1, b2, b3), "B", require_all=False))

        # Greatest-power exile prompts when two opponent creatures tie, and rejects non-tied picks.
        query = _StubChoiceQuery((a1, b1, b2, b3))
        effect = greatest_power_exile_effect(actor="A", opponent="B")
        ctx = SemanticChoiceContext(
            actor="A", stack_ref="stk:1", stack_controller="A", stack_label="Exile",
            source_ref="src:1", card_ref="src:1", semantic_program_id="prog:exile",
            semantic_program_version=1, query=query,
        )
        prep = prepare_greatest_power_exile(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(("B1", "B2"), prep.request.choice.legal_refs)
        frame = SemanticChoiceFrame(
            semantic_program_id="prog:exile",
            semantic_program_version=1,
            stack_object="stk:1",
            instruction_pointer=0,
            controller="A",
        )
        cont = SemanticChoiceContinuation(
            handler_id="opponent_greatest_power_exile",
            handler_version=1,
            stack_ref="stk:1",
            effect=prep.continuation_effect,
            remaining=(),
            destination=None,
            note="tie",
            semantic_frame=frame,
        )
        with self.assertRaises(SemanticChoiceError):
            complete_greatest_power_exile(cont, {"objects": ["B3"]}, query)

        # Bolster prompts when two controlled creatures tie for least toughness.
        bolster_query = _StubChoiceQuery((b1, b2))
        bolster_ctx = SemanticChoiceContext(
            actor="B", stack_ref="stk:2", stack_controller="B", stack_label="Bolster",
            source_ref="src:2", card_ref="src:2", semantic_program_id="prog:bolster",
            semantic_program_version=1, query=bolster_query,
        )
        bolster_prep = FixedBolsterChoiceHandler().prepare(
            {"op": "fixed_bolster", "player": "B", "amount": 2}, bolster_ctx
        )
        self.assertIsNotNone(bolster_prep.request)
        self.assertEqual(("B1", "B2"), bolster_prep.request.choice.legal_refs)

        # Retained die roll raises on tie instead of picking sampler index 0.
        host = SimpleNamespace(state=SimpleNamespace(config=SimpleNamespace(seed=42)))
        item = SimpleNamespace(ref="stk:die", controller="A")
        found_tie = False
        with patch("quorune.rules.retained_die_roll._active_dice_sources", return_value=(1, ())):
            for ordinal in range(1, 50):
                try:
                    plan_replaced_game_die(host, item, sides=6, count=1, instruction_pointer=0, ordinal=ordinal)
                except (RetainedDieChoiceRequired, BoundaryRequired):
                    found_tie = True
                    break
        self.assertTrue(found_tie, "Expected a die-roll tie to raise an explicit choice error")

        # Planar vote encodes explicit card-text tie rule.
        self.assertIn("or the vote is tied, chaos ensues.", PLANAR_VOTE_SUFFIX)

    def test_b13w2_611_2e_simultaneous_entry_vs_post_entry_timing(self):
        card = CardInstance(
            object_id="e-obj", ref="E", printed_name="Card", oracle_id="e-id",
            owner="A", controller="A", zone="battlefield", zone_timestamp=20,
        )
        state = SimpleNamespace(cards={"e-obj": card}, timestamp_sequence=20, continuous_effects=[])
        host = SimpleNamespace(state=state)
        host._next_zone_timestamp = ZoneTransitionOwner(host).next_timestamp

        # Simultaneous entry as enchantment only (before ETB observations).
        setting = EntryEnchantmentSetting("res-src")
        self.assertEqual(
            "Legendary Enchantment",
            resolution_entry_type_characteristics({"type_line": "Legendary Creature — Elf"}, setting)["type_line"],
        )
        event = SimpleNamespace(payload={ENTRY_ENCHANTMENT_FIELD: setting.to_dict()})
        commit_resolution_entry_enchantment(host, card, event)
        (ench_effect,) = state.continuous_effects
        self.assertEqual(21, ench_effect.timestamp)
        self.assertEqual(ContinuousEffectOrigin.RESOLUTION, ench_effect.origin)
        self.assertEqual((ContinuousObjectIdentity("e-obj", card.logical_object_id),), ench_effect.locked_objects)

        # Duplicate commit fails closed without advancing the clock.
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            commit_resolution_entry_enchantment(host, card, event)
        self.assertEqual(21, state.timestamp_sequence)

        # Simultaneous resolution subtype grant applies only to matching creature/kindred + incarnation.
        sub_grant = EntrySubtypeGrant("spell-src", "wizard", origin=ContinuousEffectOrigin.RESOLUTION)
        (sub_effect,) = commit_entry_subtype_grants(host, card, (sub_grant,))
        self.assertEqual(22, sub_effect.timestamp)
        self.assertEqual(("creature", "kindred"), sub_effect.applies.types_any)
        live_ctx = {"zone": "battlefield", "object_id": "e-obj", "logical_object_id": card.logical_object_id}
        res_live = evaluate_continuous_effects(
            CharacteristicState("Card", card_types={"creature"}), (ench_effect, sub_effect), context=live_ctx
        )
        # Stale logical identity loses both entry effects cleanly.
        res_stale = evaluate_continuous_effects(
            CharacteristicState("Card", card_types={"creature"}), (ench_effect, sub_effect),
            context={**live_ctx, "logical_object_id": "new-incarnation"},
        )
        self.assertEqual((), res_stale.applied_effects)
        self.assertEqual({"enchantment"}, {t.casefold() for t in res_live.characteristics["card_types"]})

        # Contrast: post-entry "becomes" effect has a strictly later timestamp than entry effects.
        post_entry = ContinuousEffect(
            effect_id="post-becomes",
            source_id="later-src",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=23,
            operations=(ContinuousOperation("add_types", ("Artifact",), field="card_types"),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity("e-obj", card.logical_object_id),),
        )
        res_both = evaluate_continuous_effects(
            CharacteristicState("Card", card_types={"creature"}), (post_entry, ench_effect), context=live_ctx
        )
        self.assertEqual((ench_effect.effect_id, "post-becomes"), res_both.applied_effects)
        self.assertEqual({"artifact", "enchantment"}, {t.casefold() for t in res_both.characteristics["card_types"]})

    def test_b13w2_611_3d_static_permission_battlefield_ability_duration(self):
        session = self._make_session(611301, players=2)
        engine = session.engine
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        handler = BattlefieldBlitzHandler(BattlefieldBlitzKind.PRINTED_COST_GRANT)
        descriptor = handler.descriptor(4)
        receipt = GrantedBlitzPrice(
            source="henzie-logical", program="henzie-prog", option="blitz", threshold=4, minimum_x=0, priced_x=0
        )
        program = SimpleNamespace(handlers=(descriptor,))
        item = SimpleNamespace(ref="stk:blitz", context={GRANTED_BLITZ_FIELD: {
            "source": receipt.source, "program": receipt.program, "option": receipt.option,
            "threshold": receipt.threshold, "minimum_x": receipt.minimum_x,
            "priced_x": receipt.priced_x, "schema_version": receipt.schema_version,
        }})

        # Positive: granted battlefield-only ability uses ZONE_OBJECT duration (survives source departure & EOT).
        real_get = engine.semantics.get
        with patch.object(engine.semantics, "get", side_effect=lambda k: program if k == receipt.program else real_get(k)):
            grant_paid_battlefield_blitz(engine, item, card)
        state = engine.state
        (eff,) = [e for e in state.continuous_effects if e.layer is Layer.ABILITY]
        self.assertEqual(ContinuousEffectDuration.ZONE_OBJECT, eff.duration)
        self.assertEqual(Layer.ABILITY, eff.layer)
        ops = [(op.op, op.value) for op in eff.operations]
        self.assertIn(("add_ability", "haste"), ops)
        self.assertEqual(0, expire_end_of_turn_continuous_effects(state))
        self.assertIn(eff, state.continuous_effects)

        # Negative: malformed receipt or missing program fails closed without committing any effect.
        for bad in (
            {"schema_version": 2, "source": "s", "program": "p", "option": "o", "threshold": 4, "minimum_x": 0, "priced_x": 0},
            {"schema_version": 1, "source": "s", "program": "p", "option": "o", "threshold": 0, "minimum_x": 0, "priced_x": 0},
            {"schema_version": 1, "source": "s", "program": "p", "option": "o", "threshold": 4, "minimum_x": 2, "priced_x": 1},
        ):
            with self.assertRaises(ValueError):
                GrantedBlitzPrice.from_dict(bad)

        bad_host = SimpleNamespace(state=SimpleNamespace(continuous_effects=[]), semantics=SimpleNamespace(get=lambda _k: None))
        with self.assertRaises(GameRuleError):
            grant_paid_battlefield_blitz(bad_host, item, card)
        self.assertEqual([], bad_host.state.continuous_effects)


if __name__ == "__main__":
    unittest.main()
