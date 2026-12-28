from __future__ import annotations

import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
import json
import re
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from scripts.build_test_database import build_fixture_database
from quorune.carddb import CardDatabase, CardRecord
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.damage import (
    recipient_snapshot,
    resolve_damage_batch,
    source_snapshot,
)
from quorune.damage_values import DamageProposal
from quorune.life_state import pay_life_cost
from quorune.model import CardInstance
from quorune.compiler.fixed_public_alternative_costs import (
    compile_fixed_public_alternative_cost,
)
from quorune.model import PlayerState, TurnHistoryEvent
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.public_alternative_costs import (
    COMBAT_DAMAGE_HISTORY_MARKER,
    COMMANDER_DAMAGE_HISTORY_MARKER,
    FIXED_PUBLIC_ALTERNATIVE_COST_HANDLER_ID,
    FixedPublicAlternativeCondition,
    FixedPublicAlternativeConditionKind,
    FixedPublicAlternativeCostError,
    FixedPublicAlternativeCostSpec,
    fixed_public_alternative_condition_met,
)
from quorune.rules.capabilities import CapabilityRegistry
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from capability_registry_support import load_trusted_registry
from stack_item_support import prepare_session_main_priority
from engine_advance_support import reset_session_checkpoint_and_logs
from tests.engine_card_fixture_support import place_zone_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def trusted_registry() -> CapabilityRegistry:
    return load_trusted_registry(registry_path=REGISTRY_PATH, owns_document=True)


def card_record(
    text: str,
    *,
    name: str = "Alternative Cost Fixture",
    type_line: str = "Instant",
    keywords: tuple[str, ...] = (),
) -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000701001",
        name=name,
        mana_cost="{4}{U}",
        mana_value=5.0,
        type_line=type_line,
        oracle_text=text,
        power="3" if "Creature" in type_line else None,
        toughness="3" if "Creature" in type_line else None,
        colors=("U",),
        color_identity=("U",),
        keywords=keywords,
    )


class FixedPublicAlternativeCostCompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = trusted_registry()

    def compile(self, text: str, **kwargs):
        return compile_oracle_card(
            card_record(text, **kwargs),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_fixed_public_alternative_costs_compile_closed_plain_and_keyword_grammar(self):
        plain = (
            "You may exile two blue cards from your hand rather than pay "
            "this spell's mana cost.\nDraw a card."
        )
        result = self.compile(plain)
        self.assertEqual("exact", result.status, result.to_dict())
        descriptor = result.faces[0].nodes[0].handlers[0]
        self.assertEqual(
            FIXED_PUBLIC_ALTERNATIVE_COST_HANDLER_ID,
            descriptor["handler_id"],
        )
        cost = FixedPublicAlternativeCostSpec.from_dict(
            descriptor["alternative_cost"]
        )
        self.assertEqual(2, cost.additional_costs[0]["count"])
        self.assertEqual("exile_one_from_hand", cost.additional_costs[0]["operation"])

        mana_and_return = self.compile(
            "You may pay {1} and return a basic land you control to its "
            "owner's hand rather than pay this spell's mana cost.\n"
            "{T}: Add {U}."
        )
        self.assertEqual("exact", mana_and_return.status, mana_and_return.to_dict())
        spec = FixedPublicAlternativeCostSpec.from_dict(
            mana_and_return.faces[0].nodes[0].handlers[0]["alternative_cost"]
        )
        self.assertEqual(1, dict(spec.mana_requirements)["GENERIC"])
        self.assertEqual(
            "return_one_to_owner_hand",
            spec.additional_costs[0]["operation"],
        )
        for printed, canonical in (
            ("Forests", "forest"),
            ("Islands", "island"),
            ("Mountains", "mountain"),
            ("Plains", "plains"),
            ("Swamps", "swamp"),
        ):
            with self.subTest(land_type=printed):
                result = self.compile(
                    f"You may return two {printed} you control to their "
                    "owner's hand rather than pay this spell's mana cost."
                )
                self.assertEqual("exact", result.status, result.to_dict())
                spec = FixedPublicAlternativeCostSpec.from_dict(
                    result.faces[0].nodes[0].handlers[0]["alternative_cost"]
                )
                self.assertEqual(
                    (canonical,),
                    spec.additional_costs[0]["predicate"]["subtypes_all"],
                )

        cases = (
            (
                "Spectacle {1}{B} (You may cast this spell for its spectacle "
                "cost rather than its mana cost if an opponent lost life this turn.)",
                "Creature — Human Rogue",
                ("Spectacle",),
                FixedPublicAlternativeConditionKind.OPPONENT_LOST_LIFE,
            ),
            (
                "Surge {1}{U} (You may cast this spell for its surge cost if "
                "you or a teammate has cast another spell this turn.)",
                "Creature — Human Wizard",
                ("Surge",),
                FixedPublicAlternativeConditionKind.CONTROLLER_CAST_ANOTHER_SPELL,
            ),
            (
                "Prowl {1}{U} (You may cast this for its prowl cost if you "
                "dealt combat damage to a player this turn with a Rogue.)",
                "Creature — Faerie Rogue",
                ("Prowl",),
                FixedPublicAlternativeConditionKind.PROWL,
            ),
            (
                "Freerunning {1}{U} (You may cast this spell for its freerunning "
                "cost if you dealt combat damage to a player this turn with an "
                "Assassin or commander.)",
                "Creature — Human Assassin",
                ("Freerunning",),
                FixedPublicAlternativeConditionKind.FREERUNNING,
            ),
        )
        for text, type_line, keywords, condition in cases:
            with self.subTest(keyword=keywords[0]):
                result = self.compile(
                    text,
                    type_line=type_line,
                    keywords=keywords,
                )
                self.assertEqual("exact", result.status, result.to_dict())
                spec = FixedPublicAlternativeCostSpec.from_dict(
                    result.faces[0].nodes[0].handlers[0]["alternative_cost"]
                )
                self.assertEqual(condition, spec.condition.kind)

    def test_fixed_public_alternative_costs_reject_open_costs_conditions_and_composition(self):
        unsupported = (
            "You may tap two untapped creatures you control rather than pay this spell's mana cost.",
            "You may pay {X} rather than pay this spell's mana cost.",
            "You may pay {W/U} rather than pay this spell's mana cost.",
            "If an opponent searched their library this turn, you may pay {0} rather than pay this spell's mana cost.",
            "You may pay 2 life and exile a blue card from your hand rather than pay this spell's mana cost.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(
                    compile_fixed_public_alternative_cost(
                        material_line=text,
                        oracle_line=text,
                        line_index=0,
                    )
                )

        composed = self.compile(
            "You may pay {1}{U} rather than pay this spell's mana cost.\n"
            "Kicker {1}\nDraw a card.",
            keywords=("Kicker",),
        )
        self.assertNotEqual("exact", composed.status)
        self.assertTrue(composed.material_residuals)

        independent_activation = self.compile(
            "Spectacle {B}{R} (You may cast this spell for its spectacle cost "
            "rather than its mana cost if an opponent lost life this turn.)\n"
            "{B}: This creature gains deathtouch until end of turn.",
            type_line="Creature — Human Rogue",
            keywords=("Spectacle",),
        )
        self.assertEqual(
            "exact", independent_activation.status, independent_activation.to_dict()
        )

        valid = compile_fixed_public_alternative_cost(
            material_line=(
                "You may pay {1}{U} rather than pay this spell's mana cost."
            ),
            oracle_line="fixture",
            line_index=0,
        )
        self.assertIsNotNone(valid)
        descriptor = valid.to_dict()
        for mutation in (
            {**descriptor, "unknown": True},
            {**descriptor, "mana_requirements": {**descriptor["mana_requirements"], "U": 2}},
            {**descriptor, "condition": {**descriptor["condition"], "kind": "prowl"}},
            {**descriptor, "additional_costs": [{}, {}]},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(FixedPublicAlternativeCostError):
                    FixedPublicAlternativeCostSpec.from_dict(mutation)

    def test_fixed_public_alternative_cost_dependency_and_compiler_mutations_fail_closed(self):
        text = "Spectacle {1}{B}"
        result = self.compile(
            text,
            type_line="Creature — Human Rogue",
            keywords=("Spectacle",),
        )
        self.assertEqual("exact", result.status)
        with patch(
            "quorune.compiler.casting_keyword_nodes."
            "fixed_public_alternative_cost_keyword_node",
            return_value=None,
        ):
            mutated = self.compile(
                text,
                type_line="Creature — Human Rogue",
                keywords=("Spectacle",),
            )
        self.assertNotEqual("exact", mutated.status)

        registry = trusted_registry()
        registry._capabilities[
            "casting.alternative_cost.fixed_public"
        ]["status"] = "blocked"
        blocked = compile_oracle_card(
            card_record(
                text,
                type_line="Creature — Human Rogue",
                keywords=("Spectacle",),
            ),
            capability_registry=registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)


    def test_closed_life_and_blue_hand_exile_requires_both_binding_dependencies(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.public_alternative_costs import (
            LIFE_AND_BLUE_HAND_EXILE_PRICE_CAPABILITIES,
            LIFE_AND_BLUE_HAND_EXILE_PRICE_VERSION,
            is_life_and_blue_hand_exile_price_option,
        )
        from quorune.rules.graveyard_cast_costs import paid_graveyard_runtime_dependencies
        from quorune.semantics import SemanticProgram

        text = (
            "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost."
            "\nCounter target spell."
        )
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        price, result = ir.faces[0].nodes
        self.assertEqual(text.splitlines()[0], text[price.span.start:price.span.end])
        self.assertEqual(["spell"], result.target_schema["categories"])
        descriptor, = price.handlers
        self.assertEqual(1, descriptor["schema_version"])
        spec = FixedPublicAlternativeCostSpec.from_dict(descriptor["alternative_cost"])
        self.assertEqual(LIFE_AND_BLUE_HAND_EXILE_PRICE_VERSION, spec.schema_version)
        self.assertEqual((1, ("U",)), (spec.additional_costs[0]["amount"],
                                      spec.additional_costs[1]["predicate"]["colors_all"]))
        self.assertFalse(any(dict(spec.mana_requirements).values()))
        self.assertEqual("always", spec.condition.kind.value)
        self.assertTrue(set(LIFE_AND_BLUE_HAND_EXILE_PRICE_CAPABILITIES) <= set(price.capability_dependencies))

        profile = "commander_review"
        dependencies = list(price.capability_dependencies)
        values = dict(key="typed:combined-blue-price", label="Combined printed price", ability_id="static:front:n1",
                      active_zone="all", event="cast.cost", handlers=[descriptor], coverage=list(price.runtime_coverage))
        program = SemanticProgram(
            **values, capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile=profile).to_dict(),
        )
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)["strict"])
        for withheld in LIFE_AND_BLUE_HAND_EXILE_PRICE_CAPABILITIES:
            reduced = [cap for cap in dependencies if cap != withheld]
            incomplete = SemanticProgram(
                **values, capability_dependencies=reduced,
                capability_closure=self.registry.closure(reduced, profile=profile).to_dict(),
            )
            outcome = bind_semantic_program_runtime(incomplete, capability_registry=self.registry, profile=profile)
            self.assertFalse(outcome["strict"], outcome)
            self.assertIn("capability:undeclared_runtime_dependency:" + withheld, outcome["blockers"])
        with self.assertRaises(ValueError):
            paid_graveyard_runtime_dependencies(SimpleNamespace(
                effects=[], handlers=[], cost_schema={"additional_costs": spec.to_dict()["additional_costs"]},
            ))
        for changed in ({**descriptor, "event": "wrong"}, {**descriptor, "schema_version": True},
                        {**descriptor, "unknown": True}):
            self.assertRaises(ValueError, paid_graveyard_runtime_dependencies,
                              SimpleNamespace(effects=[], handlers=[changed], cost_schema=None))
        body = spec.to_dict()
        option = spec.cast_cost_option()
        self.assertTrue(is_life_and_blue_hand_exile_price_option(option, body["additional_costs"]))
        self.assertFalse(is_life_and_blue_hand_exile_price_option(
            {**option, "id": "normal"}, body["additional_costs"],
        ))
        self.assertFalse(is_life_and_blue_hand_exile_price_option(
            option, [{**body["additional_costs"][0], "amount": True}, body["additional_costs"][1]],
        ))
        for payments in (
            body["additional_costs"][:1],
            list(reversed(body["additional_costs"])),
            [{**body["additional_costs"][0], "amount": True}, body["additional_costs"][1]],
            [{**body["additional_costs"][0], "amount": 2}, body["additional_costs"][1]],
        ):
            with self.assertRaises(FixedPublicAlternativeCostError):
                FixedPublicAlternativeCostSpec.from_dict({**body, "additional_costs": payments})
        with patch("quorune.compiler.fixed_public_alternative_costs._LIFE_AND_BLUE_HAND_EXILE",
                   re.compile("omitted for the focused mutation")):
            self.assertNotEqual("exact", self.compile(text).status)


class FixedPublicAlternativeCostConditionTests(unittest.TestCase):
    @staticmethod
    def host(events=(), *, active_player="A", card_type="Creature — Faerie Rogue"):
        card = SimpleNamespace(
            object_id="spell",
            ref="spell@1",
            controller="A",
            phased_out=False,
        )
        land = SimpleNamespace(
            object_id="land",
            ref="land@1",
            controller="A",
            phased_out=False,
        )
        state = SimpleNamespace(
            active_player=active_player,
            players={
                "A": PlayerState("A", "A"),
                "B": PlayerState("B", "B"),
                "C": PlayerState("C", "C"),
                "D": PlayerState("D", "D"),
            },
            cards={"spell": card, "land": land},
        )
        state.players["A"].zones["battlefield"] = ["land"]
        by_kind = {}
        for event in events:
            by_kind.setdefault(event.kind, []).append(event)
        return SimpleNamespace(
            state=state,
            active_seats=("A", "B", "C", "D"),
            _current_turn_history=lambda kind: tuple(by_kind.get(kind, ())),
            _effective_card_data=lambda current: {
                "type_line": (
                    "Land — Island" if current is land else card_type
                )
            },
            _type_parts=lambda value: (
                ({"land"}, {"island"}, set())
                if value.startswith("Land")
                else ({"creature"}, {"faerie", "rogue"}, set())
            ),
        ), card

    def assert_condition(self, kind, events=(), *, expected=True):
        host, card = self.host(events)
        condition = FixedPublicAlternativeCondition(kind=kind)
        self.assertEqual(
            expected,
            fixed_public_alternative_condition_met(
                host, "A", card, condition.to_dict()
            ),
        )

    def test_surge_uses_validated_team_cast_history_without_resolution(self):
        from quorune.engine import CommanderEngine
        from quorune.turn_history_model import TurnHistory

        condition = FixedPublicAlternativeCondition(
            kind=FixedPublicAlternativeConditionKind.CONTROLLER_CAST_ANOTHER_SPELL
        ).to_dict()
        teams = {"A": "blue", "B": "red", "C": "blue", "D": "red"}
        for actor, sequence, roster, expected in (
            ("A", 7, teams, True),
            ("C", 7, teams, True),
            ("B", 7, teams, False),
            ("C", 6, teams, False),
            ("C", 7, None, False),
            ("C", 7, {**teams, "B": "blue"}, False),
            ("A", 7, {"A": "blue"}, False),
        ):
            with self.subTest(actor=actor, sequence=sequence, roster=roster):
                host, spell = self.host()
                host.state.config = SimpleNamespace(
                    format_name="two_headed_giant", giant_teams=roster,
                )
                host.state.turn_sequence = 7
                # A countered primer leaves a cast fact but no live stack object.
                host.state.stack = []
                host.state.turn_history = TurnHistory(turn_sequence=sequence, events=[
                    TurnHistoryEvent("spell_cast", actor=actor, object_incarnation="primer@1"),
                ])
                host._current_turn_history = CommanderEngine._current_turn_history.__get__(host)
                self.assertEqual(expected, fixed_public_alternative_condition_met(
                    host, "A", spell, condition
                ))

    def test_prowl_and_freerunning_use_damage_time_identity_and_player_roster(self):
        kinds = FixedPublicAlternativeConditionKind
        combat = COMBAT_DAMAGE_HISTORY_MARKER
        commander = COMMANDER_DAMAGE_HISTORY_MARKER
        for target, actor, markers, prowl, freerunning in (
            ("A", "A", (combat, "rogue", "creature"), True, False),
            ("A", "A", (combat, "assassin", "creature"), False, True),
            ("C", "A", (combat, "faerie", commander, "creature"), True, True),
            ("C", "A", (combat, "rogue", "kindred"), True, False),
            ("C", "A", (combat, "assassin", commander), False, False),
            ("C", "A", ("rogue", "assassin", "creature"), False, False),
            ("C", "B", (combat, "rogue", "assassin", "creature"), False, False),
            ("unknown", "A", (combat, "rogue", "assassin", "creature"), False, False),
        ):
            with self.subTest(target=target, actor=actor, markers=markers):
                hit = TurnHistoryEvent(
                    "player_damaged", actor=actor, target=target, target_kind="player",
                    object_incarnation="gone@1", types=markers, amount=1,
                )
                host, spell = self.host((hit,))
                host.active_seats = ("A", "B", "D")
                host.state.players["C"].in_game = False
                for kind, expected in ((kinds.PROWL, prowl), (kinds.FREERUNNING, freerunning)):
                    condition = FixedPublicAlternativeCondition(kind=kind)
                    self.assertEqual(expected, fixed_public_alternative_condition_met(
                        host, "A", spell, condition.to_dict()
                    ))

    def test_player_damage_history_rejects_wrong_target_or_zero_damage(self):
        hit = TurnHistoryEvent(
            "player_damaged", actor="A", target="A", target_kind="player", amount=1,
            types=(COMBAT_DAMAGE_HISTORY_MARKER, "assassin", "rogue", "creature"),
        )
        for invalid in (
            replace(hit, target_kind="permanent"),
            replace(hit, target_object_incarnation="other@1"),
            replace(hit, amount=0),
        ):
            with self.subTest(event=invalid):
                self.assert_condition(FixedPublicAlternativeConditionKind.PROWL, (invalid,), expected=False)
                self.assert_condition(FixedPublicAlternativeConditionKind.FREERUNNING, (invalid,), expected=False)

    def test_prowl_requires_a_creature_subtype_even_on_mixed_type_spells(self):
        hit = TurnHistoryEvent(
            "player_damaged", actor="A", target="B", target_kind="player",
            amount=1, types=(COMBAT_DAMAGE_HISTORY_MARKER, "creature", "vehicle"),
        )
        host, spell = self.host((hit,), card_type="Artifact Creature — Vehicle Rogue")
        host._type_parts = lambda _: ({"artifact", "creature"}, {"vehicle", "rogue"}, set())
        condition = FixedPublicAlternativeCondition(kind=FixedPublicAlternativeConditionKind.PROWL)
        self.assertFalse(fixed_public_alternative_condition_met(
            host, "A", spell, condition.to_dict()
        ))


    def test_spectacle_surge_prowl_and_freerunning_use_authoritative_history(self):
        self.assert_condition(
            FixedPublicAlternativeConditionKind.OPPONENT_LOST_LIFE,
            (TurnHistoryEvent("player_lost_life", target="B", amount=1),),
        )
        self.assert_condition(
            FixedPublicAlternativeConditionKind.CONTROLLER_CAST_ANOTHER_SPELL,
            (TurnHistoryEvent("spell_cast", actor="A"),),
        )
        self.assert_condition(
            FixedPublicAlternativeConditionKind.PROWL,
            (
                TurnHistoryEvent(
                    "player_damaged",
                    actor="A",
                    target="B",
                    amount=1,
                    types=(COMBAT_DAMAGE_HISTORY_MARKER, "rogue", "creature"),
                ),
            ),
        )
        self.assert_condition(
            FixedPublicAlternativeConditionKind.FREERUNNING,
            (
                TurnHistoryEvent(
                    "player_damaged",
                    actor="A",
                    target="B",
                    amount=1,
                    types=(
                        COMBAT_DAMAGE_HISTORY_MARKER,
                        COMMANDER_DAMAGE_HISTORY_MARKER,
                        "creature",
                    ),
                ),
            ),
        )
        self.assert_condition(
            FixedPublicAlternativeConditionKind.PROWL,
            (TurnHistoryEvent("player_damaged", actor="A", target="B", amount=1, types=("rogue", "creature")),),
            expected=False,
        )


class FixedPublicAlternativeCostRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "public-alternative-cost.sqlite3"
        build_fixture_database(
            (
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "fixed-public-alternative-costs.json",
            ),
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = trusted_registry()

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        seat: str = "A",
        zone: str = "hand",
        is_commander: bool = False,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name, fuzzy=False)
        card = CardInstance(
            object_id=f"public-alternative:{ref}",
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
            known_to=[seat] if zone == "hand" else list(engine.seats),
            revealed_to=[] if zone == "hand" else list(engine.seats),
        )
        place_zone_card(engine.state, card, seat=seat, strict=True)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        return card

    @staticmethod
    def prepare_main(session, seat: str = "A") -> None:
        prepare_session_main_priority(session, seat)

    @staticmethod
    def cast_action(engine, card: CardInstance, seat: str = "A"):
        return next(
            action
            for action in engine._priority_action_hints(seat)["actions"]
            if action.get("action") == "cast" and action.get("card") == card.ref
        )

    @staticmethod
    def options(action):
        return {option["id"]: option for option in action["cost_options"]}

    @staticmethod
    def remove_all_abilities(engine, card: CardInstance) -> None:
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=f"test:remove:{card.ref}",
                source_id="test:public-alternative-removal",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=card.object_id,
                        logical_object_id=card.logical_object_id,
                    ),
                ),
            ),
        )

    def test_fixed_alternative_costs_offer_commit_tax_and_total_costs(self):
        session = self.session(701_001)
        engine = session.engine
        commander = self.add_card(
            session,
            name="Alternative Avatar",
            ref="ALT-COMMANDER",
            zone="command",
            is_commander=True,
        )
        engine.state.players["A"].commander_casts[commander.oracle_id] = 1
        engine.state.players["A"].mana_pool.update(
            {"C": 2, "W": 1, "U": 1, "B": 1, "R": 1, "G": 1}
        )
        self.prepare_main(session)
        action = self.cast_action(engine, commander)
        option = self.options(action)["plain-alternative-ab1"]
        self.assertEqual(2, option["requirements"]["GENERIC"])
        self.assertEqual(
            {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1},
            {key: option["requirements"][key] for key in "WUBRG"},
        )
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "cost_option": "plain-alternative-ab1",
                "pay": "manual",
                "payment": {
                    "C": 2,
                    "W": 1,
                    "U": 1,
                    "B": 1,
                    "R": 1,
                    "G": 1,
                },
            },
        )
        self.assertEqual("stack", commander.zone)
        self.assertEqual(
            2,
            engine.state.players["A"].commander_casts[commander.oracle_id],
        )

    def test_nonmana_alternative_costs_are_atomic_and_revalidated(self):
        session = self.session(701_002)
        engine = session.engine
        spell = self.add_card(
            session, name="Alternative Exile Insight", ref="ALT-EXILE"
        )
        first = self.add_card(
            session, name="Alternative Exile Insight", ref="BLUE-ONE"
        )
        second = self.add_card(
            session, name="Alternative Exile Insight", ref="BLUE-TWO"
        )
        self.prepare_main(session)
        action = self.cast_action(engine, spell)
        option = self.options(action)["plain-alternative-ab1"]
        legal = option["choice_schema"]["exile_cards"]["legal_refs"]
        self.assertNotIn(spell.ref, legal)
        self.assertLessEqual({first.ref, second.ref}, set(legal))
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "cost_option": "plain-alternative-ab1",
                "exile_cards": [first.ref, second.ref],
                "pay": "auto",
            },
        )
        self.assertEqual("stack", spell.zone)
        self.assertEqual("exile", first.zone)
        self.assertEqual("exile", second.zone)

        stale_session = self.session(701_003)
        stale_engine = stale_session.engine
        stale_spell = self.add_card(
            stale_session, name="Alternative Exile Insight", ref="STALE-SPELL"
        )
        stale_first = self.add_card(
            stale_session, name="Alternative Exile Insight", ref="STALE-ONE"
        )
        stale_second = self.add_card(
            stale_session, name="Alternative Exile Insight", ref="STALE-TWO"
        )
        self.prepare_main(stale_session)
        stale = deepcopy(self.cast_action(stale_engine, stale_spell))
        stale_engine.move_card(stale_second.object_id, "graveyard", log=False)
        before = authoritative_state_hash(stale_engine.state)
        rejected = scenario.rejected_action_without_message(self, stale_session.act,
            "pilot:A",
            {
                "action_id": stale["id"],
                "cost_option": "plain-alternative-ab1",
                "exile_cards": [stale_first.ref, stale_second.ref],
                "pay": "auto",
            },
        )
        self.assertEqual(before, authoritative_state_hash(stale_engine.state))
        self.assertEqual("hand", stale_spell.zone)

    def test_surge_quote_revalidates_team_and_turn_before_payment(self):
        from quorune.compiled_public_alternative_costs import compiled_fixed_public_alternative_cost_specs
        from quorune.rules.casting.alternative_costs import validate_public_alternative

        session = self.session(701_018, players=4)
        engine = session.engine
        spell = self.add_card(session, name="Surge Wizard", ref="SURGE-CHECK")
        engine.state.players["A"].mana_pool["U"] = 5
        self.prepare_main(session)
        engine._record_turn_history("spell_cast", actor="C", types=("instant",))
        price, = compiled_fixed_public_alternative_cost_specs(engine, spell)
        option = price.cast_cost_option()
        with self.assertRaisesRegex(ValueError, "condition no longer holds"):
            validate_public_alternative(engine, "A", spell, option)

        # Exercise the candidate team interface without changing deck admission.
        config = engine.state.config
        teams = {"A": "one", "B": "two", "C": "one", "D": "two"}
        engine.state.config = replace(config, format_name="two_headed_giant", giant_teams=teams)
        validate_public_alternative(engine, "A", spell, option)
        for invalid in (None, {"A": "one"}, {**teams, "C": "two"}):
            engine.state.config = replace(engine.state.config, giant_teams=invalid)
            with self.assertRaisesRegex(ValueError, "condition no longer holds"):
                validate_public_alternative(engine, "A", spell, option)
        engine.state.config = replace(config, format_name="two_headed_giant", giant_teams=teams)
        engine.state.turn_sequence += 1
        with self.assertRaisesRegex(ValueError, "condition no longer holds"):
            validate_public_alternative(engine, "A", spell, option)
        self.assertEqual(5, engine.state.players["A"].mana_pool["U"])
        self.assertEqual("hand", spell.zone)
        self.assertFalse(engine.state.stack)

    def test_self_damage_and_departed_player_prices_commit_and_replay(self):
        for name, target, option, color in (
            ("Prowl Rogue", "A", "prowl-alternative-ab1", "U"),
            ("Freerunning Assassin", "C", "freerunning-alternative-ab1", "B"),
        ):
            with self.subTest(option=option):
                session = self.session(701_016, players=4)
                engine = session.engine
                spell = self.add_card(session, name=name, ref="HIDDEN-DISCOUNT")
                source = self.add_card(session, name=name, ref="PUBLIC-HIT", zone="battlefield")
                engine.state.players["A"].mana_pool[color] = 5
                self.prepare_main(session)
                self.assertNotIn(option, self.options(self.cast_action(engine, spell)))
                resolve_damage_batch(engine, (
                    DamageProposal(
                        proposal_id="test:discount-history",
                        source=source_snapshot(engine, source.ref, controller="A"),
                        recipient=recipient_snapshot(engine, target, actor="A"),
                        amount=1, combat=True, reason="alternative cost recipient",
                    ),
                ))
                engine.move_card(source.object_id, "graveyard", log=False)
                self.assertEqual("graveyard", engine.state.cards[source.object_id].zone)
                if target == "C":
                    engine._eliminate_players(["C"], reason="test departure after combat damage")
                    self.assertNotIn("C", engine.active_seats)
                self.prepare_main(session)
                action = self.cast_action(engine, spell)
                self.assertIn(option, self.options(action))
                for opponent in set(engine.active_seats) - {"A"}:
                    packet = json.dumps(session.packet(f"pilot:{opponent}", full=True))
                    self.assertNotIn(spell.ref, packet)
                    self.assertNotIn(option, packet)
                reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
                accepted = scenario.accepted_action(self, session.act, "pilot:A", {
                    "action_id": action["id"], "cost_option": option,
                    "pay": "manual", "payment": {color: 1},
                })
                self.assertEqual(4, engine.state.players["A"].mana_pool[color])
                replay = assert_saved_fixture_replay(self, session, "combat-discount")
                self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_stale_combat_history_rejects_discount_without_payment(self):
        session = self.session(701_017, players=4)
        engine = session.engine
        spell = self.add_card(session, name="Freerunning Assassin", ref="STALE-PRICE")
        engine.state.players["A"].mana_pool["B"] = 5
        self.prepare_main(session)
        before_hit = deepcopy(engine.state.turn_history)
        engine._record_turn_history(
            "player_damaged", actor="A", target="A", target_kind="player", amount=1,
            types=("creature", "assassin", COMBAT_DAMAGE_HISTORY_MARKER),
        )
        action = self.cast_action(engine, spell)
        option = "freerunning-alternative-ab1"
        self.assertIn(option, self.options(action))
        engine.state.turn_history = before_hit
        before = authoritative_state_hash(engine.state)
        for _ in range(2):
            rejected = scenario.rejected_action_without_message(self, session.act, "pilot:A", {
                "action_id": action["id"], "cost_option": option, "pay": "auto",
            })
            self.assertEqual(before, authoritative_state_hash(engine.state))


    def test_history_conditions_follow_life_damage_and_cast_commits(self):
        session = self.session(701_006)
        engine = session.engine
        spectacle = self.add_card(
            session, name="Spectacle Rogue", ref="SPECTACLE"
        )
        surge = self.add_card(session, name="Surge Wizard", ref="SURGE")
        prowl = self.add_card(session, name="Prowl Rogue", ref="PROWL")
        freerunning = self.add_card(
            session, name="Freerunning Assassin", ref="FREERUNNING"
        )
        for color in "UB":
            engine.state.players["A"].mana_pool[color] = 4
        self.prepare_main(session)
        self.assertEqual(
            {"normal"}, set(self.options(self.cast_action(engine, spectacle)))
        )
        pay_life_cost(engine, "B", 1)
        self.assertIn(
            "spectacle-alternative-ab1",
            self.options(self.cast_action(engine, spectacle)),
        )

        self.assertEqual({"normal"}, set(self.options(self.cast_action(engine, surge))))
        engine._record_turn_history("spell_cast", actor="A", types=("instant",))
        self.assertIn(
            "surge-alternative-ab1",
            self.options(self.cast_action(engine, surge)),
        )

        rogue = self.add_card(
            session,
            name="Prowl Rogue",
            ref="ROGUE-SOURCE",
            zone="battlefield",
        )
        resolve_damage_batch(
            engine,
            (
                DamageProposal(
                    proposal_id="test:prowl-history",
                    source=source_snapshot(
                        engine, rogue.ref, controller="A"
                    ),
                    recipient=recipient_snapshot(engine, "B", actor="A"),
                    amount=1,
                    combat=True,
                    reason="fixed alternative-cost history test",
                ),
            ),
        )
        self.assertIn(
            "prowl-alternative-ab1",
            self.options(self.cast_action(engine, prowl)),
        )
        self.assertEqual(
            {"normal"},
            set(self.options(self.cast_action(engine, freerunning))),
        )
        assassin = self.add_card(
            session,
            name="Freerunning Assassin",
            ref="ASSASSIN-SOURCE",
            zone="battlefield",
        )
        resolve_damage_batch(
            engine,
            (
                DamageProposal(
                    proposal_id="test:freerunning-history",
                    source=source_snapshot(
                        engine, assassin.ref, controller="A"
                    ),
                    recipient=recipient_snapshot(engine, "B", actor="A"),
                    amount=1,
                    combat=True,
                    reason="fixed alternative-cost history test",
                ),
            ),
        )
        self.assertIn(
            "freerunning-alternative-ab1",
            self.options(self.cast_action(engine, freerunning)),
        )

    def test_partial_removed_and_stale_alternative_costs_fail_closed(self):
        session = self.session(701_004)
        engine = session.engine
        partial = self.add_card(
            session,
            name="Partial Alternative Creature",
            ref="PARTIAL-ALT",
        )
        engine.state.players["A"].mana_pool["C"] = 20
        self.prepare_main(session)
        self.assertFalse(
            any(
                action.get("action") == "cast"
                and action.get("card") == partial.ref
                for action in engine._priority_action_hints("A")["actions"]
            )
        )
        card = self.add_card(
            session,
            name="Alternative Avatar",
            ref="REMOVED-ALT",
            zone="command",
            is_commander=True,
        )
        engine.state.players["A"].mana_pool["C"] = 9
        self.prepare_main(session)
        stale = deepcopy(self.cast_action(engine, card))
        self.remove_all_abilities(engine, card)
        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": stale["id"],
                "cost_option": "plain-alternative-ab1",
                "pay": "auto",
            },
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.prepare_main(session)
        self.assertNotIn(
            "plain-alternative-ab1",
            self.options(self.cast_action(engine, card)),
        )

    def test_four_player_alternative_cost_projection_save_load_and_replay(self):
        session = self.session(701_005, players=4)
        engine = session.engine
        spell = self.add_card(
            session, name="Alternative Exile Insight", ref="REPLAY-SPELL"
        )
        first = self.add_card(
            session, name="Alternative Exile Insight", ref="REPLAY-ONE"
        )
        second = self.add_card(
            session, name="Alternative Exile Insight", ref="REPLAY-TWO"
        )
        self.prepare_main(session)
        action = self.cast_action(engine, spell)
        acting = json.dumps(session.packet("pilot:A", full=True), sort_keys=True)
        opponent = json.dumps(session.packet("pilot:B", full=True), sort_keys=True)
        self.assertIn(first.ref, acting)
        self.assertIn(second.ref, acting)
        self.assertNotIn(first.ref, opponent)
        self.assertNotIn(second.ref, opponent)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "cost_option": "plain-alternative-ab1",
                "exile_cards": [first.ref, second.ref],
                "pay": "auto",
            },
        )
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            packet = json.dumps(
                session.packet(principal, full=True), sort_keys=True
            )
            self.assertNotIn(spell.object_id, packet)
            self.assertNotIn(first.object_id, packet)
            self.assertNotIn(second.object_id, packet)
        expected = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "public-alternative-replay")
        self.assertEqual(expected, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()


class ForceOfWillNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os

        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        pinned = os.environ.get("FORCE_OF_WILL_PINNED_DB")
        database = Path(cls.temporary.name) / "force-of-will.sqlite3"
        if not pinned:
            build_fixture_database(
                tuple(ROOT / "tests/fixtures" / name for name in (
                    "fixed-public-alternative-costs.json", "gonti-native-cards.json",
                    "life-total-prohibition-cards.json", "nonmodal-face-mana-value-cards.json",
                )),
                database,
            )
        cls.db = CardDatabase(pinned or database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Printed counterspell price witness",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    def _window(self, seed, *, active="B", normal_mana=False, barred_life=False, uncounterable=False):
        game = self.session(seed)
        engine = game.engine
        force = self.add(engine, "Force of Will", zone="hand")
        blue = self.add(engine, "Opt", zone="hand", ref="blue-owned-payment")
        other = self.add(engine, "Sol Ring", zone="hand", ref="colorless-owned-card")
        foreign = self.add(engine, "Opt", seat="B", zone="hand", ref="blue-foreign-card")
        target = self.add(engine, "Abrupt Decay" if uncounterable else "Lightning Bolt", seat="B", zone="hand")
        for spell in (force, target):
            self.assert_closed(game, spell)
        if uncounterable:
            permanent = self.add(engine, "Sol Ring", seat="C", ref="decay-target")
            targets = [permanent.ref]
            game.state.players["B"].mana_pool.update({"B": 1, "G": 1})
        else:
            targets = ["C"]
            game.state.players["B"].mana_pool["R"] = 1
        if barred_life:
            source = self.add(engine, "Platinum Emperion", ref="source-of-life-prohibition")
            self.assert_closed(game, source)
        if normal_mana:
            game.state.players["A"].mana_pool.update({"C": 3, "U": 2})
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, active=active, actor=active)
        self.cast_for(game, "B", target, targets)
        self.priority(game, "A")
        return game, force, blue, other, foreign, target

    @staticmethod
    def _spell(game, card):
        item, = [value for value in game.state.stack if value.card_object_id == card.object_id]
        return item

    @staticmethod
    def _current(game, card):
        return game.state.cards[card.object_id]

    def _quote(self, game, force, blue, target, *, alternate):
        action = self.action(game, "A", self._current(game, force))
        if alternate:
            option, = [row for row in action["cost_options"] if row["id"] != "normal"]
            self.assertEqual([self._current(game, blue).ref], option["choice_schema"]["exile_cards"]["legal_refs"])
        else:
            option, = [row for row in action["cost_options"] if row["id"] == "normal"]
        return {"action_id": action["id"], "cost_option": option["id"], "pay": "auto",
                "targets": [self._spell(game, target).ref],
                **({"exile_cards": [self._current(game, blue).ref]} if alternate else {})}

    def _reject(self, game, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def _submit(self, game, force, command, *, expected_mana):
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        item = self._spell(game, force)
        self.assertEqual(("A", "hand", expected_mana),
                         (item.controller, item.context["cast_origin"], item.context["mana_spent_total"]))
        self.assertEqual(5, game.engine.card_record(self._current(game, force)).mana_value)
        return item

    def test_countered_primer_remains_a_teammate_cast_for_surge(self):
        game, force, blue, _, _, primer = self._window(6013048)
        command = self._quote(game, force, blue, primer, alternate=True)
        self._submit(game, force, command, expected_mana=0)
        self.resolve_top(game)
        self.assertEqual("graveyard", self._current(game, primer).zone)
        self.assertEqual("graveyard", self._current(game, force).zone)
        self.replay(game, load=True)

        # Evaluate the real replayable cast journal under a paired roster.
        # No variant is admitted or retroactively added to the saved game.
        host, spell = FixedPublicAlternativeCostConditionTests.host()
        host.state.config = SimpleNamespace(
            format_name="two_headed_giant",
            giant_teams={"A": "red", "B": "blue", "C": "red", "D": "blue"},
        )
        host._current_turn_history = game.engine._current_turn_history
        self.assertEqual(["B", "A"], [
            event.actor for event in host._current_turn_history("spell_cast")
        ])
        condition = FixedPublicAlternativeCondition(
            kind=FixedPublicAlternativeConditionKind.CONTROLLER_CAST_ANOTHER_SPELL
        ).to_dict()
        spell.controller = "D"
        self.assertTrue(fixed_public_alternative_condition_met(host, "D", spell, condition))
        host.state.config.giant_teams = {"A": "red", "B": "red", "C": "blue", "D": "blue"}
        self.assertFalse(fixed_public_alternative_condition_met(host, "D", spell, condition))


    def test_force_of_will_casts_for_three_blue_blue_or_its_full_price_on_either_turn(self):
        for i, (ordinary, active) in enumerate(((True, "A"), (False, "A"), (False, "B"))):
            with self.subTest(ordinary=ordinary, active=active):
                game, force, blue, other, foreign, target = self._window(
                    6013030 + i, active=active, normal_mana=ordinary,
                )
                life = game.state.players["A"].life
                command = self._quote(game, force, blue, target, alternate=not ordinary)
                self.assertNotIn(blue.ref, json.dumps(game.packet("pilot:C", full=True)))
                if not ordinary:
                    for invalid in (force.ref, other.ref, foreign.ref):
                        self._reject(game, {**command, "exile_cards": [invalid]})
                self._reject(game, {**command, "targets": ["C"]})
                self._submit(game, force, command, expected_mana=5 if ordinary else 0)
                self.assertEqual(life if ordinary else life - 1, game.state.players["A"].life)
                self.assertEqual("hand" if ordinary else "exile", self._current(game, blue).zone)
                if not ordinary:
                    self.assertFalse(self._current(game, blue).face_down)
                self.resolve_top(game)
                self.assertEqual("graveyard", self._current(game, target).zone)
                self.assertEqual("graveyard", self._current(game, force).zone)
                self.replay(game, load=True)

    def test_force_of_will_stale_pitch_and_prohibited_life_keep_the_price_atomic(self):
        from quorune.rules.casting import commit

        game, force, blue, other, foreign, target = self._window(6013035)
        life = game.state.players["A"].life
        command = self._quote(game, force, blue, target, alternate=True)
        validated = commit._fixed_zone_change_commit_entries
        after_life = []

        def stale_pitch(host, proposal, response, selected_option, selected):
            after_life.append(host.state.players["A"].life)
            host.move_card(blue.object_id, "graveyard", reason="stale payment fixture", log=False)
            return validated(host, proposal, response, selected_option, selected)

        with patch.object(commit, "_fixed_zone_change_commit_entries", side_effect=stale_pitch):
            self._reject(game, command)
        self.assertEqual([life - 1], after_life)
        self.assertEqual(life, game.state.players["A"].life)
        self.assertEqual("hand", self._current(game, blue).zone)
        self._submit(game, force, command, expected_mana=0)
        self.resolve_top(game)
        self.replay(game, load=True)

        game, force, blue, other, foreign, target = self._window(6013036, barred_life=True)
        life = game.state.players["A"].life
        self._reject(game, {"action_id": "cast:" + force.ref, "cost_option": "plain-alternative-ab1",
                            "pay": "auto", "targets": [self._spell(game, target).ref],
                            "exile_cards": [blue.ref]})
        self.assertEqual(life, game.state.players["A"].life)
        self.assertEqual("hand", self._current(game, blue).zone)
        self.replay(game, load=True)

    def test_force_of_will_can_target_an_uncounterable_spell_and_still_pays_both_costs(self):
        game, force, blue, other, foreign, target = self._window(6013037, uncounterable=True)
        life = game.state.players["A"].life
        command = self._quote(game, force, blue, target, alternate=True)
        self._submit(game, force, command, expected_mana=0)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertEqual("exile", self._current(game, blue).zone)
        self.resolve_top(game)
        self.assertEqual("graveyard", self._current(game, force).zone)
        self.assertEqual("stack", self._current(game, target).zone)
        self.resolve_top(game)
        self.assertEqual("graveyard", self._current(game, target).zone)
        self.replay(game, load=True)

class LandConditionedTapPriceTests(SelectedCatalogFixture, unittest.TestCase):
    oracle_id = "2731c237-eda1-4b74-a294-502d574f4435"

    def setUp(self):
        self.use_selected_catalog()
        self.record = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual("Ramosian Rally", self.record.name)

    def test_rally_requires_the_exact_price_and_tap_capability(self):
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.card_programs.trust import FORMAT_INVENTORY_PINS, FORMAT_PROFILE_CAPABILITIES
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.rules.tap_additional_cost import TAP_ADDITIONAL_COST_CAPABILITY
        from quorune.semantics import SemanticRegistry

        registry = SemanticRegistry()
        deck = DeckDefinition("Land-conditioned tap price", [DeckEntry(self.record.name)], [])
        report = semantic_preflight(self.db, deck, registry=registry, collect_source_diagnostics=True)
        row, = report["cards"]
        self.assertEqual(("fully_playable", [], True), (row["status"], row["unresolved"], row["source_hash_match"]))
        self.assertEqual((self.oracle_id, "trusted", "exact"), (row["oracle_id"], row["trust_level"], row["oracle_ir"]["status"]))
        self.assertEqual([], report["data_integrity_blockers"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])
        self.assertTrue(report["card_rules_ready"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        program = registry.card_program_for_oracle(self.oracle_id)
        self.assertEqual(row["card_program_fingerprint"], program.fingerprint)
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
        profile = "commander_review"
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])
        self.assertEqual(binding, row["card_program_runtime_binding"])

        # The shipped format has neither declared roots nor a reviewed inventory pin.
        self.assertEqual((), FORMAT_PROFILE_CAPABILITIES[profile])
        self.assertNotIn(profile, FORMAT_INVENTORY_PINS)
        match = report["match_trust_closure"]
        self.assertEqual(profile, match["profile"])
        self.assertEqual([program.fingerprint], match["program_fingerprints"])
        expected = ["format_profile:capability_inventory_incomplete:commander_review"]
        self.assertEqual(expected, match["blockers"])
        self.assertEqual(expected, report["strict_binding_blockers"])
        self.assertFalse(match["strict_capability_ready"])
        self.assertFalse(report["trusted_only_ready"])

        ir = self.assert_requires_capability(self.oracle_id, TAP_ADDITIONAL_COST_CAPABILITY)
        node, = (n for n in ir.faces[0].nodes if TAP_ADDITIONAL_COST_CAPABILITY in n.capability_dependencies)
        price = node.handlers[0]["alternative_cost"]
        self.assertEqual("plains", price["condition"]["basic_land_type"])
        self.assertEqual(price, FixedPublicAlternativeCostSpec.from_dict(price).to_dict())
        tap, = price["additional_costs"]
        for altered in (
            {**price, "condition": FixedPublicAlternativeCondition(FixedPublicAlternativeConditionKind.ALWAYS).to_dict()},
            {**price, "additional_costs": []},
            {**price, "additional_costs": [{**tap, "count": True}]},
            {**price, "additional_costs": [{**tap, "permanent_types": ["artifact"]}]},
        ):
            with self.assertRaises(FixedPublicAlternativeCostError):
                FixedPublicAlternativeCostSpec.from_dict(altered)
        for payment in ("tap a tapped creature you control", "tap an untapped creature an opponent controls"):
            text = self.record.oracle_text.replace("tap an untapped creature you control", payment)
            self.assertTrue(compile_oracle_card(card_record(text), capability_registry=self.registry,
                                                capability_profile="commander_review").material_residuals)

    def _position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.record.name, zone="hand", ref="private-rally")
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(self.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        donor = self.add(game.engine, "Grizzly Bears", ref="new-bears")
        donor.acquired_control_turn_count = game.state.players["A"].turns_begun
        return game, source, donor

    def test_rally_taps_before_responses_and_buffs_only_the_resolution_cohort_until_cleanup(self):
        game, source, donor = self._position(112619991)
        land = self.add(game.engine, "Tundra")
        land.tapped = True
        tapped = self.add(game.engine, "Grizzly Bears", ref="tapped-bears")
        tapped.tapped = True
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="enemy-bears")
        returning = self.add(game.engine, "Memnite")
        reply = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="private-reply")
        game.state.players["B"].mana_pool.update({"U": 1})
        scenario.prepare_checkpoint(self, game, reply, mana={})
        self.assertNotIn(source.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(reply.ref, json.dumps(game.packet("pilot:A", full=True)))
        action = self.action(game, "A", source)
        option, = (row for row in action["cost_options"] if row["id"] != "normal")
        choice = option["choice_schema"]["tap_cost_cards"]
        self.assertEqual((1, 1), (choice["minimum"], choice["maximum"]))
        self.assertEqual({donor.ref, returning.ref}, set(choice["legal_refs"]))
        command = {"action_id": action["id"], "cost_option": option["id"], "pay": "auto",
                   "tap_cost_cards": [donor.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        for invalid in ([], [enemy.ref], [tapped.ref], [land.ref], [donor.ref, returning.ref]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "tap_cost_cards": invalid})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[donor.object_id].tapped)
        self.assertFalse(game.state.cards[returning.object_id].tapped)
        self.assertEqual(0, game.state.stack[-1].context["mana_spent_total"])
        self.assertEqual(4, game.engine.card_record(game.state.cards[source.object_id]).mana_value)

        def stats(card):
            return tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))

        self.assertEqual((2, 2), stats(donor))
        self.cast_for(game, "B", reply, [returning.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[returning.object_id].zone)
        self.assertEqual((2, 2), stats(donor))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual((3, 3), stats(donor))
        self.assertEqual((3, 3), stats(tapped))
        self.assertEqual((2, 2), stats(enemy))
        self.cast_for(game, "A", returning)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[returning.object_id].zone)
        self.assertEqual((1, 1), stats(returning))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
        self.assertEqual((2, 2), stats(donor))
        self.assertEqual((2, 2), stats(tapped))
        self.replay(game, load=True)

    def test_rally_opponents_plains_does_not_discount_ordinary_cast(self):
        game, source, donor = self._position(112619992)
        self.add(game.engine, "Plains", seat="B", ref="opposing-plains")
        self.add(game.engine, "Forest").tapped = True
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "W": 1})
        action = self.action(game, "A", source)
        self.assertEqual(["normal"], [row["id"] for row in action["cost_options"]])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": action["id"], "cost_option": "plain-alternative-ab1",
            "tap_cost_cards": [donor.ref], "pay": "auto",
        })
        self.cast_for(game, "A", source)
        self.assertEqual(4, game.state.stack[-1].context["mana_spent_total"])
        self.assertFalse(game.state.cards[donor.object_id].tapped)
        self.resolve_top(game)
        self.assertEqual(3, game.engine._numeric_stat(donor.object_id, "power"))
        self.replay(game, load=True)


class WhiteAndFourFlyingTapsTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "white-and-four-flying-taps.sqlite3"
        fixture = ROOT / "tests/fixtures/white-and-four-flying-taps-cards.json"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.commander_name = "Sephara, Sky's Blade"
        cls.deck = DeckDefinition("Sephara command price", [
            DeckEntry(cls.commander_name, 1, "commander"), DeckEntry("Plains", 30),
        ], [cls.commander_name])
        cls.ordinary_deck = DeckDefinition("Sephara ordinary spell", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def position(self, seed, *, commander=False):
        if not commander:
            self.deck = self.ordinary_deck
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        if commander:
            commander_id, = game.state.players["A"].zones["command"]
            source = game.state.cards[commander_id]
            self.assertTrue(source.is_commander)
        else:
            source = self.add(game.engine, self.commander_name, zone="hand")
        self.assert_closed(game, source)
        return game, source

    def donors(self, game):
        cards = [self.add(game.engine, name, ref=f"sephara-donor-{i}")
                 for i, name in enumerate(("Ornithopter", "Wind Drake", "Healer's Hawk"))]
        for card in cards:
            card.acquired_control_turn_count = game.state.players["A"].turns_begun
        return cards

    def _command(self, game, source, *, alternate=True, donors=()):
        action = self.action(game, "A", game.state.cards[source.object_id])
        option, = (row for row in action["cost_options"] if (row["id"] != "normal") == alternate)
        response = {"action_id": action["id"], "cost_option": option["id"], "pay": "auto"}
        if alternate:
            response["tap_cost_cards"] = [card.ref for card in donors]
        return response, option

    def _reject(self, game, response):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", response)

    def _cast_result(self, game, source, response, *, origin, mana, taps):
        result = scenario.accepted_action(self, game.act, "pilot:A", response)
        item, = (row for row in game.state.stack if row.card_object_id == source.object_id)
        self.assertEqual((origin, mana), (item.context["cast_origin"], item.context["mana_spent_total"]))
        history, = (event for event in game.state.events if event.code == "stack.cast"
                    and event.details["object"] == source.ref)
        self.assertEqual([card.ref for card in taps], history.details["tap_cost_objects"])
        self.assertEqual(7, game.engine.card_record(game.state.cards[source.object_id]).mana_value)
        return item

    def test_sephara_uses_four_live_flyers_with_commander_tax_and_an_ordinary_cost_increase(self):
        game, source = self.position(100906601, commander=True)
        flyers = self.donors(game)
        gained_flying = self.add(game.engine, "Grizzly Bears", ref="sephara-granted-flying")
        grounded = self.add(game.engine, "Grizzly Bears", ref="sephara-grounded")
        tapped = self.add(game.engine, "Wind Drake", ref="sephara-already-tapped")
        tapped.tapped = True
        opposing = self.add(game.engine, "Wind Drake", seat="B", ref="sephara-opposing-flyer")
        hidden = self.add(game.engine, "Leap", seat="D", zone="hand", ref="sephara-hidden")
        leap = self.add(game.engine, "Leap", seat="B", zone="hand")
        tax = self.add(game.engine, "Sphere of Resistance", seat="C")
        for item in (leap, tax):
            self.assert_closed(game, item)
        game.state.players["A"].commander_casts[source.oracle_id] = 1
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        gained_flying.acquired_control_turn_count = game.state.players["A"].turns_begun
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "W": 1})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + source.ref, {row["id"] for row in actions})
        self.cast_for(game, "B", leap, [gained_flying.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[gained_flying.object_id]))
        self.priority(game, "A")
        flyers.append(gained_flying)
        response, option = self._command(game, source, donors=flyers)
        self.assertEqual((3, 1), (option["requirements"]["GENERIC"], option["requirements"]["W"]))
        choice = option["choice_schema"]["tap_cost_cards"]
        self.assertEqual((4, 4, True), (choice["minimum"], choice["maximum"], choice["distinct"]))
        self.assertEqual({card.ref for card in flyers}, set(choice["legal_refs"]))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        for invalid in ([flyers[0]] * 4, [*flyers[:3], grounded], [*flyers[:3], opposing], [*flyers[:3], tapped]):
            self._reject(game, {**response, "tap_cost_cards": [card.ref for card in invalid]})
        self._cast_result(game, source, response, origin="command", mana=4, taps=flyers)
        self.assertEqual(2, game.state.players["A"].commander_casts[source.oracle_id])
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in flyers))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_sephara_revalidates_the_original_tap_incarnation_after_mana_and_rolls_back(self):
        from quorune.rules.casting import post_mana_checks

        game, source = self.position(100906602)
        donors = [*self.donors(game), self.add(game.engine, "Wind Drake", ref="sephara-original-donor")]
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        response, _ = self._command(game, source, donors=donors)
        returning = donors[-1]
        original = returning.logical_object_id
        revalidate = post_mana_checks.revalidate_resources_after_mana
        seen = []

        def replace_donor(host, proposal, card, option, details):
            host.move_card(returning.object_id, "hand", log=False)
            host.move_card(returning.object_id, "battlefield", controller="A", log=False)
            seen.append(host.state.cards[returning.object_id].logical_object_id)
            return revalidate(host, proposal, card, option, details)

        with patch.object(post_mana_checks, "revalidate_resources_after_mana", side_effect=replace_donor):
            self._reject(game, response)
        replacement, = seen
        self.assertNotEqual(original, replacement)
        self.assertEqual(original, game.state.cards[returning.object_id].logical_object_id)
        self.assertTrue(all(not game.state.cards[card.object_id].tapped for card in donors))
        self._cast_result(game, source, response, origin="hand", mana=1, taps=donors)
        self.replay(game, load=True)

    def test_sephara_retains_normal_mana_flying_lifelink_and_other_flyer_protection(self):
        game, source = self.position(100906603)
        flyers = self.donors(game)
        victim = flyers[1]
        self.add(game.engine, "Wind Drake", ref="sephara-extra-untapped-flyer")
        damage = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for card in (damage, removal):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool.update({"R": 1, "U": 1})
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "W": 3})
        response, option = self._command(game, source, alternate=False)
        self.assertEqual((4, 3), (option["requirements"]["GENERIC"], option["requirements"]["W"]))
        self._cast_result(game, source, response, origin="hand", mana=7, taps=())
        self.assertTrue(all(not game.state.cards[card.object_id].tapped for card in flyers))
        self.assertIsNone(self.resolve(game))
        source_words = game.engine._combat_keywords(game.state.cards[source.object_id])
        self.assertTrue({"flying", "lifelink"}.issubset(source_words))
        self.assertNotIn("indestructible", source_words)
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[victim.object_id]))
        self.cast_for(game, "B", damage, [victim.ref])
        self.resolve_top(game)
        self.assertEqual(("battlefield", 3), (game.state.cards[victim.object_id].zone,
                                            game.state.cards[victim.object_id].marked_damage))
        game = self.replay(game, load=True)
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.replay(game, load=True)

    def test_sephara_requires_both_price_components_and_the_exact_flying_qualifier(self):
        from quorune.public_alternative_costs import (
            FixedPublicAlternativeCostSpec, FixedPublicAlternativeCostError,
            WHITE_AND_FOUR_FLYING_TAPS_PRICE_VERSION,
        )
        from quorune.rules.tap_additional_cost import WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY

        game, source = self.position(100906604)
        original = self.db.lookup(self.commander_name)
        ir = compile_oracle_card(original, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY in node.capability_dependencies)
        price = node.handlers[0]["alternative_cost"]
        self.assertEqual(WHITE_AND_FOUR_FLYING_TAPS_PRICE_VERSION, price["schema_version"])
        self.assertEqual(price, FixedPublicAlternativeCostSpec.from_dict(price).to_dict())
        for altered in (
            {**price, "schema_version": 1}, {**price, "additional_costs": []},
            {**price, "additional_costs": [{**price["additional_costs"][0], "count": 3}]},
            {**price, "additional_costs": [{**price["additional_costs"][0], "keywords_all": []}]},
        ):
            with self.assertRaises(FixedPublicAlternativeCostError):
                FixedPublicAlternativeCostSpec.from_dict(altered)
        mutation = replace(original, oracle_text=original.oracle_text.replace("with flying rather", "rather"))
        self.assertTrue(compile_oracle_card(mutation, capability_registry=self.registry).material_residuals)
