"""Focused unit tests for neutral graveyard upkeep die-roll self-return."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.admission import (
    CARD_PROGRAM_ADMISSION_FIELD,
    CompleteCardProgramAdmission,
    REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
)
from quorune.compiler.graveyard_upkeep_die_roll_templates import (
    graveyard_upkeep_die_roll_node,
    graveyard_upkeep_die_roll_template,
    parse_die_sides_phrase,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FixedPublicStateConditionKind,
)
from quorune.record import authoritative_state_hash
from quorune.rules import graveyard_upkeep_die_roll as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.die_roll_occurrence import FixedDieRollOccurrence
from quorune.rules.graveyard_self_return import (
    GRAVEYARD_SELF_ENTRY_VERSION,
    GRAVEYARD_SELF_RETURN_VERSION,
)


def _sample_text(name: str, *, die: str = "four-sided die", result: str = "1",
                 dest: str = "the battlefield", tapped: str = "") -> str:
    return (
        f"At the beginning of your upkeep, if {name} is in your graveyard, "
        f"roll a {die}. If the result is {result}, "
        f"return {name} from your graveyard to {dest}{tapped}."
    )


def _fake_program(*, effect: dict, destination: str = "battlefield", complete: bool = True):
    prov = {"template_id": owner.TEMPLATE}
    if complete and destination == "battlefield":
        prov[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] = True
        prov[CARD_PROGRAM_ADMISSION_FIELD] = CompleteCardProgramAdmission("exact", 0).to_dict()
    return SimpleNamespace(
        ability_id="trigger:0",
        event=owner.EVENT,
        active_zone=owner.ACTIVE_ZONE,
        event_condition=owner.graveyard_upkeep_die_roll_condition(),
        target_schema=None,
        cost_schema=None,
        trigger_limit=None,
        handlers=(),
        effects=(effect,),
        coverage=owner.UPKEEP_COVERAGE,
        capability_dependencies=owner.BATTLEFIELD_DEPENDENCIES if destination == "battlefield" else owner.HAND_DEPENDENCIES,
        provenance=prov,
    )


def _fake_host_and_item(*, effect: dict, card_zone: str = "graveyard", card_owner: str = "A",
                        controller: str = "A", logical_id: str = "loid-1",
                        ctx_logical_id: str = "loid-1", phased_out: bool = False,
                        object_kind: str = "card", trusted: bool = True):
    card = SimpleNamespace(
        object_id="obj-1",
        ref="card-1",
        logical_object_id=logical_id,
        zone=card_zone,
        owner=card_owner,
        phased_out=phased_out,
        object_kind=object_kind,
    )
    destination = effect["destination"]
    program = _fake_program(effect=effect, destination=destination)
    host = SimpleNamespace(
        active_seats=("A", "B"),
        state=SimpleNamespace(cards={"obj-1": card}),
        semantics={"sem-1": program},
        semantic_program_is_current_trusted=lambda p: trusted and p is program,
    )
    item = SimpleNamespace(
        kind="triggered_ability",
        ref="stack-1",
        controller=controller,
        source_object_id="obj-1",
        semantic_key="sem-1",
        targets=(),
        context={
            "currently_resolving": True,
            "event": owner.EVENT,
            "step": "upkeep",
            "source_logical_object_id": ctx_logical_id,
        },
    )
    return host, item, card


class GraveyardUpkeepDieRollCompilerTests(unittest.TestCase):
    def test_exact_template_matches_and_parses_die_sizes_gy_upkeep_die_roll(self) -> None:
        text = _sample_text("Sample Flyer")
        compiled = graveyard_upkeep_die_roll_template(text, card_name="Sample Flyer")
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertEqual(effects, (owner.graveyard_upkeep_die_roll_effect(),))
        self.assertIn(owner.MECHANIC, mechanics)

        for phrase, expected in (
            ("four-sided die", 4),
            ("six-sided die", 6),
            ("eight-sided die", 8),
            ("ten-sided die", 10),
            ("twelve-sided die", 12),
            ("twenty-sided die", 20),
            ("d4", 4),
            ("d20", 20),
        ):
            self.assertEqual(parse_die_sides_phrase(phrase), expected)

        for bad in ("three-sided die", "d3", "d100", "", "die"):
            self.assertIsNone(parse_die_sides_phrase(bad))

    def test_template_supports_self_labels_hand_and_tapped_variants_gy_upkeep_die_roll(self) -> None:
        for self_label in ("this card", "this creature"):
            res = graveyard_upkeep_die_roll_template(_sample_text(self_label))
            self.assertIsNotNone(res)
            self.assertEqual(res[1][0]["destination"], "battlefield")

        tapped = graveyard_upkeep_die_roll_template(
            _sample_text("this card", die="six-sided die", result="6", tapped=" tapped")
        )
        self.assertIsNotNone(tapped)
        self.assertEqual(tapped[1][0]["sides"], 6)
        self.assertEqual(tapped[1][0]["target_results"], [6])
        self.assertTrue(tapped[1][0]["tapped"])

        hand = graveyard_upkeep_die_roll_template(
            _sample_text("this card", die="d6", result="2", dest="your hand")
        )
        self.assertIsNotNone(hand)
        self.assertEqual(hand[1][0]["destination"], "hand")
        self.assertFalse(hand[1][0]["tapped"])

    def test_template_rejects_malformed_or_unsupported_wordings_gy_upkeep_die_roll(self) -> None:
        bad_cases = (
            _sample_text("this card", result="5"),  # out of range for d4
            _sample_text("this card", result="0"),  # zero invalid
            _sample_text("this card", dest="your hand", tapped=" tapped"),
            _sample_text("Other Card", die="four-sided die"),  # name mismatch
            _sample_text("this card", die="three-sided die"),  # unsupported die
            "At the beginning of your upkeep, roll a four-sided die. "
            "If the result is 1, return this card from your graveyard to the battlefield.",
            "At the beginning of your upkeep, if this card is in your graveyard, "
            "you may roll a four-sided die. If the result is 1, return this card from your graveyard to the battlefield.",
            "At the beginning of your end step, if this card is in your graveyard, "
            "roll a four-sided die. If the result is 1, return this card from your graveyard to the battlefield.",
            "At the beginning of your upkeep, if this card is in exile, "
            "roll a four-sided die. If the result is 1, return this card from exile to the battlefield.",
            _sample_text("this card") + " Draw a card.",
        )
        for text in bad_cases:
            with self.subTest(text=text):
                self.assertIsNone(graveyard_upkeep_die_roll_template(text, card_name="Sample Flyer"))

    def test_node_builder_emits_owner_upkeep_intervening_if_node_gy_upkeep_die_roll(self) -> None:
        residuals: list = []
        line = _sample_text("Sample Flyer")
        node = graveyard_upkeep_die_roll_node(
            node_id="n0",
            line=line,
            material_line=line,
            span=SourceSpan(0, len(line), 1),
            card_name="Sample Flyer",
            capability_registry=None,
            capability_profile=None,
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertEqual(node.kind, "triggered_ability")
        self.assertEqual(node.active_zone, "graveyard")
        self.assertEqual(node.event, "step.begin")
        self.assertEqual(node.template_id, owner.TEMPLATE)
        self.assertEqual(node.event_condition, owner.graveyard_upkeep_die_roll_condition())
        self.assertEqual(node.runtime_coverage, owner.UPKEEP_COVERAGE)


class GraveyardUpkeepDieRollOwnerTests(unittest.TestCase):
    def test_spec_codec_and_dependency_closure_gy_upkeep_die_roll(self) -> None:
        spec = owner.GraveyardUpkeepDieRollSpec()
        self.assertEqual(spec.sides, 4)
        self.assertEqual(spec.target_results, (1,))
        self.assertEqual(spec.destination, "battlefield")
        self.assertFalse(spec.tapped)
        with self.assertRaises(FrozenInstanceError):
            spec.sides = 6  # type: ignore[misc]

        round_tripped = owner.GraveyardUpkeepDieRollSpec.from_effect_dict(spec.to_effect_dict())
        self.assertEqual(round_tripped, spec)

        condition = owner.graveyard_upkeep_die_roll_condition()
        outer_all = condition["all"]
        self.assertEqual(
            outer_all[0]["all"],
            [
                {"field": "player", "op": "eq", "value": "$source.owner"},
                {"field": "step", "op": "eq", "value": "upkeep"},
            ],
        )
        self.assertEqual(outer_all[1]["field"], FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD)
        self.assertEqual(
            outer_all[1]["condition"]["kind"],
            FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY.value,
        )
        self.assertEqual(outer_all[1]["condition"]["predicate"]["zones"], ["graveyard"])

        registry = load_default_capability_registry()
        for cap_id in owner.BATTLEFIELD_DEPENDENCIES + owner.HAND_DEPENDENCIES:
            if cap_id == owner.CAPABILITY:
                continue
            for profile in ("traditional", "commander_duel", "commander_review"):
                closure = registry.closure((cap_id,), profile=profile)
                self.assertTrue(closure.trusted, f"{cap_id} ({profile}): {closure.blockers}")

    def test_spec_validation_fails_closed_on_tampered_fields_gy_upkeep_die_roll(self) -> None:
        base = owner.graveyard_upkeep_die_roll_effect()
        bad_effects = (
            {**base, "extra": 1},
            {**base, owner.FIELD: True},
            {**base, owner.FIELD: 2},
            {**base, "op": "other_op"},
            {**base, "sides": True},
            {**base, "sides": 3},
            {**base, "target_results": []},
            {**base, "target_results": [2, 1]},
            {**base, "target_results": [1, 1]},
            {**base, "target_results": [1, 2, 3, 4]},
            {**base, "target_results": [True]},
            {**base, "destination": "exile"},
            {**base, "destination": "hand", "tapped": True},
            {**base, "tapped": 0},
        )
        for bad in bad_effects:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    owner.GraveyardUpkeepDieRollSpec.from_effect_dict(bad)

    def test_runtime_dependencies_require_exact_envelope_and_admission_gy_upkeep_die_roll(self) -> None:
        effect = owner.graveyard_upkeep_die_roll_effect()
        program = _fake_program(effect=effect, destination="battlefield", complete=True)
        self.assertEqual(
            owner.graveyard_upkeep_die_roll_runtime_dependencies(program),
            owner.BATTLEFIELD_DEPENDENCIES,
        )

        unadmitted = _fake_program(effect=effect, destination="battlefield", complete=False)
        with self.assertRaises(ValueError):
            owner.graveyard_upkeep_die_roll_runtime_dependencies(unadmitted)

        hand_effect = owner.graveyard_upkeep_die_roll_effect(destination="hand")
        hand_program = _fake_program(effect=hand_effect, destination="hand", complete=False)
        self.assertEqual(
            owner.graveyard_upkeep_die_roll_runtime_dependencies(hand_program),
            owner.HAND_DEPENDENCIES,
        )

        wrong_zone = _fake_program(effect=effect)
        wrong_zone.active_zone = "battlefield"
        with self.assertRaises(ValueError):
            owner.graveyard_upkeep_die_roll_runtime_dependencies(wrong_zone)

    def test_bind_returns_self_move_on_hit_and_none_on_miss_gy_upkeep_die_roll(self) -> None:
        bf_effect = owner.graveyard_upkeep_die_roll_effect(sides=4, target_results=(1,))
        host, item, _card = _fake_host_and_item(effect=bf_effect)

        hit = FixedDieRollOccurrence("A", "stack-1|0", 4, (1,), (), (1,))
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=hit):
            result = owner.bind_graveyard_upkeep_die_roll(host, item, bf_effect, instruction_pointer=0)
        self.assertEqual(
            result,
            {
                "op": "self_zone_move",
                "origin": "graveyard",
                "destination": "battlefield",
                "tapped": False,
                "source_form": "card",
                GRAVEYARD_SELF_ENTRY_VERSION: 1,
            },
        )

        miss = FixedDieRollOccurrence("A", "stack-1|0", 4, (3,), (), (3,))
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=miss):
            self.assertIsNone(
                owner.bind_graveyard_upkeep_die_roll(host, item, bf_effect, instruction_pointer=0)
            )

        hand_effect = owner.graveyard_upkeep_die_roll_effect(sides=6, target_results=(2,), destination="hand")
        hand_host, hand_item, _hand_card = _fake_host_and_item(effect=hand_effect)
        hand_hit = FixedDieRollOccurrence("A", "stack-1|0", 6, (2,), (), (2,))
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=hand_hit):
            hand_result = owner.bind_graveyard_upkeep_die_roll(
                hand_host, hand_item, hand_effect, instruction_pointer=0
            )
        self.assertEqual(hand_result[GRAVEYARD_SELF_RETURN_VERSION], 1)
        self.assertEqual(hand_result["destination"], "hand")

    def test_bind_skips_die_roll_when_intervening_if_fails_gy_upkeep_die_roll(self) -> None:
        effect = owner.graveyard_upkeep_die_roll_effect()
        cases = (
            {"card_zone": "exile"},
            {"card_zone": "battlefield"},
            {"logical_id": "loid-2", "ctx_logical_id": "loid-1"},
            {"card_owner": "B", "controller": "A"},
            {"phased_out": True},
            {"object_kind": "token"},
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                host, item, _card = _fake_host_and_item(effect=effect, **kwargs)
                with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die") as mock_roll:
                    self.assertIsNone(
                        owner.bind_graveyard_upkeep_die_roll(host, item, effect, instruction_pointer=0)
                    )
                    mock_roll.assert_not_called()

    def test_bind_propagates_die_pause_and_rejects_untrusted_program_gy_upkeep_die_roll(self) -> None:
        class _SyntheticPause(RuntimeError):
            pass

        effect = owner.graveyard_upkeep_die_roll_effect()
        host, item, _card = _fake_host_and_item(effect=effect)
        with patch(
            "quorune.rules.night_shift_dice.roll_adjusted_game_die",
            side_effect=_SyntheticPause("pause"),
        ):
            with self.assertRaises(_SyntheticPause):
                owner.bind_graveyard_upkeep_die_roll(host, item, effect, instruction_pointer=0)

        untrusted_host, untrusted_item, _ = _fake_host_and_item(effect=effect, trusted=False)
        with self.assertRaises(ValueError):
            owner.bind_graveyard_upkeep_die_roll(
                untrusted_host, untrusted_item, effect, instruction_pointer=0
            )


class GraveyardUpkeepDieRollReplayTests(InheritedNativeFixture, unittest.TestCase):
    def test_replay_roundtrip_graveyard_upkeep_die_roll(self) -> None:
        game = self.session(80503001)
        card = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="graveyard", ref="gy-die-card")
        self.checkpoint(game)

        effect = owner.graveyard_upkeep_die_roll_effect(sides=4, target_results=(1,))
        program = _fake_program(effect=effect, destination="battlefield", complete=True)
        self.assertEqual(
            owner.graveyard_upkeep_die_roll_runtime_dependencies(program),
            owner.BATTLEFIELD_DEPENDENCIES,
        )
        host = SimpleNamespace(
            active_seats=tuple(game.engine.seats),
            state=game.state,
            semantics={"sem-gy-die": program},
            semantic_program_is_current_trusted=lambda p: p is program,
        )
        item = SimpleNamespace(
            kind="triggered_ability",
            ref="stack-gy-die-1",
            controller="A",
            source_object_id=card.object_id,
            semantic_key="sem-gy-die",
            targets=(),
            context={
                "currently_resolving": True,
                "event": owner.EVENT,
                "step": "upkeep",
                "source_logical_object_id": card.logical_object_id,
            },
        )
        hit = FixedDieRollOccurrence("A", "stack-gy-die-1|0", 4, (1,), (), (1,))
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=hit):
            bound = owner.bind_graveyard_upkeep_die_roll(host, item, effect, instruction_pointer=0)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["destination"], "battlefield")

        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
