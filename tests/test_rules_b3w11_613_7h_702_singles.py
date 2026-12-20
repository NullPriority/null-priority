"""B3-w11 tests: CR 613.7h planar clock wiring, CR 702.24b, CR 702.103d, and CR 702.195c."""
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from common import ROOT, keep_all, load_fixture_decks, make_session, register_current_fixture_programs
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.planar import PlanarSetup
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting import proposal as cast_proposal
from quorune.rules.planes import Ability, PlanarAbility, Position
from quorune.rules.turn_cast_grant_model import TurnCastGrantSpec
from quorune.semantic_runtime import static_cast_rules as static_cast
from quorune.trigger_processing import collect_trigger_items
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from scripts.build_test_database import build_fixture_database
from tests import test_repair274_planar as planar_fixtures
from tests.test_schemes import SchemeText, Function, table as scheme_table


def _planar_state(seed: int = 162, *, clock: int = 0) -> tuple[VariantSetup, GameState]:
    seats = tuple(
        Seat(name, tuple(Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True) for i in range(10)))
        for name in "ABCD"
    )
    die = ("chaos", "planeswalker") + ("blank",) * 4
    plan = VariantSetup.resolve(Profile.PLANECHASE, seats, seed, die=die)
    state = GameState(
        game_id="b3w11-planar",
        config=GameConfig(format_name="planechase", seed=seed),
        players={n: PlayerState(n, n, life=20) for n in plan.turn_order},
        cards={},
        deck_names={},
        commander_oracle_ids={},
        turn_order=list(plan.turn_order),
        current_turn=None,
        last_normal_turn_player=None,
        timestamp_sequence=clock,
    )
    for player in state.players.values():
        player.mulligan_status = "kept"
    return plan, state


class B3w11Cr6137hPlanarWiringTests(unittest.TestCase):
    def test_b3w11_613_7h_open_table_require_start_and_tamper_rejection(self):
        plan, state = _planar_state(clock=4)
        table = PlanarSetup.open_table(plan, state)
        self.assertEqual(state.timestamp_sequence, 5)
        self.assertEqual(table.planes.timestamp_sequence, 5)
        ordered = table.planes.face_up_in_timestamp_order()
        self.assertEqual(len(ordered), 1)
        self.assertEqual(ordered[0].timestamp, 5)

        state.planar_table = table
        PlanarSetup.require_start(state)

        # Missing timestamp on starting face-up plane is rejected.
        stripped_cards = tuple(
            replace(card, timestamp=None) if card.position is Position.FACE_UP else card
            for card in table.planes.cards
        )
        state.planar_table = replace(
            table, planes=replace(table.planes, cards=stripped_cards)
        )
        with self.assertRaises(GameRuleError):
            PlanarSetup.require_start(state)

        # Future timestamp beyond state.timestamp_sequence is rejected.
        future_cards = tuple(
            replace(card, timestamp=99) if card.position is Position.FACE_UP else card
            for card in table.planes.cards
        )
        state.planar_table = replace(
            table, planes=replace(table.planes, cards=future_cards)
        )
        with self.assertRaises(GameRuleError):
            PlanarSetup.require_start(state)

        # Restoring valid table passes require_start again.
        state.planar_table = table
        PlanarSetup.require_start(state)

    def test_b3w11_613_7h_open_table_invalid_catalog_rolls_back_clock(self):
        plan, state = _planar_state(clock=7)
        with self.assertRaises(ValueError):
            PlanarSetup.open_table(plan, state, printed={"missing-uid": ()})
        self.assertEqual(state.timestamp_sequence, 7)

    def test_b3w11_613_7h_walks_allocate_monotonic_state_timestamps(self):
        f = planar_fixtures.PlanarRepair()
        f.setUp()
        plan = f.unopened()
        zone = next(z for z in plan.command if z.owner == f.a)
        plane1 = replace(zone.deck[0], kind=Kind.PLANE)
        phenom = replace(zone.deck[1], kind=Kind.PHENOMENON)
        plane2 = replace(zone.deck[2], kind=Kind.PLANE)
        plan = plan.with_zone(replace(zone, deck=(plane1, phenom, plane2) + zone.deck[3:]))

        f.state.timestamp_sequence = 10
        table = PlanarSetup.open_table(plan, f.state)
        self.assertEqual(f.state.timestamp_sequence, 11)
        start_stamp = table.planes.face_up_in_timestamp_order()[0].timestamp
        self.assertEqual(start_stamp, 11)

        f.turn(f.a)
        f.state.planar_table = table

        # 1. instruct_walk reveals phenomenon at timestamp 12.
        after_instruct = table.instruct_walk(f.host, f.a)
        self.assertEqual(f.state.timestamp_sequence, 12)
        phenom_stamp = after_instruct.planes.face_up_in_timestamp_order()[0].timestamp
        self.assertEqual(phenom_stamp, 12)
        self.assertEqual(after_instruct.planes.face_up_in_timestamp_order()[0].ref.uid, phenom.uid)

        # 2. before_priority phenomenon walk reveals plane2 at timestamp 13.
        after_phenom = after_instruct.before_priority(f.host, pending=())
        self.assertEqual(f.state.timestamp_sequence, 13)
        self.assertEqual(after_phenom.planes.face_up_in_timestamp_order()[0].timestamp, 13)
        self.assertEqual(after_phenom.planes.face_up_in_timestamp_order()[0].ref.uid, plane2.uid)

        # 3. commit_walk (planeswalker trigger) reveals next plane at timestamp 14.
        from quorune.planar import RollEvent
        from quorune.rules.die_roll_occurrence import PlanarRoll
        key = f"planar:{f.state.turn_sequence}:1"
        roll = PlanarRoll(f.a, "planeswalker")
        event = RollEvent(roll, None, (), key, False)
        walk_ready = replace(after_phenom, turn=f.state.turn_sequence, events=(event,))
        item = StackItem(
            stack_id=key, ref=key, kind="triggered_ability", controller=f.a,
            label="Planeswalk", semantic_key="planechase.planeswalk",
            visibility=list(walk_ready.planes.control.order),
        )
        f.state.stack.append(item)
        f.state.planar_table = walk_ready
        walk_ready.commit_walk(f.host, item)
        self.assertEqual(f.state.timestamp_sequence, 14)
        self.assertEqual(f.state.planar_table.planes.face_up_in_timestamp_order()[0].timestamp, 14)

        # 4. Rejected departure walk (invalid orders) does NOT consume a timestamp.
        before_dep = f.state.planar_table
        with self.assertRaises(ValueError):
            before_dep.depart(f.host, (f.a,), orders={"bad": ()})
        self.assertEqual(f.state.timestamp_sequence, 14)

        # 5. commit_departure reveals successor's top plane at timestamp 15.
        before_dep.commit_departure(f.host, (f.a,))
        self.assertEqual(f.state.timestamp_sequence, 15)
        self.assertEqual(f.state.planar_table.planes.face_up_in_timestamp_order()[0].timestamp, 15)

    def test_b3w11_613_7h_plane_and_scheme_share_monotonic_clock(self):
        ongoing = SchemeText(True, ((Function.STATIC, "limit"),), oracle_id="b3w11-sch", extra_maximum=1)
        host = scheme_table(ongoing, ongoing, ongoing, rumble=True)
        host.set_scheme_in_motion("A")
        scheme_stamp = host.schemes.exposed[0].timestamp
        plan, pstate = _planar_state(clock=host.state.timestamp_sequence)
        table = PlanarSetup.open_table(plan, pstate)
        plane_stamp = table.planes.face_up_in_timestamp_order()[0].timestamp
        self.assertGreater(plane_stamp, scheme_stamp)
        self.assertEqual(pstate.timestamp_sequence, plane_stamp)


class B3w11Cr70224bMultipleCumulativeUpkeepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.test_cumulative_upkeep_counter_placement import CumulativeUpkeepRuntimeTests
        cls._cu_cls = CumulativeUpkeepRuntimeTests
        cls._cu_cls.setUpClass()
        cls.db = cls._cu_cls.db
        cls.mishra = cls._cu_cls.mishra
        cls.zimone = cls._cu_cls.zimone

    @classmethod
    def tearDownClass(cls):
        cls._cu_cls.tearDownClass()

    def _register_and_trigger(self, seed: int, oracle_text: str, key_suffix: str):
        from runtime_card_fixture import RuntimeCardFixture
        fixture = self._cu_cls()
        fixture.db = RuntimeCardFixture.fork(fixture, self.db)
        fixture.mishra = self.mishra
        fixture.zimone = self.zimone
        session = fixture.session(seed, players=4)
        engine = session.engine
        source = fixture.add_permanent(engine, name="Fixed-Life Upkeep Fixture", ref="cu-multi")
        record = fixture.db.add_record(replace(
            fixture.db.by_oracle_id(source.oracle_id),
            oracle_id=str(uuid5(NAMESPACE_URL, f"b3w11-cu-{key_suffix}")),
            name=f"B3w11 CU {key_suffix}",
            oracle_text=oracle_text,
            keywords=("Cumulative upkeep",),
        ))
        source.oracle_id = record.oracle_id
        source.printed_name = record.name
        register_current_fixture_programs(
            fixture.db, engine.semantics, (record,), profile=engine.state.config.review_profile,
        )
        items = [
            item for item in collect_trigger_items(
                engine, "step.begin", {"phase": "beginning", "step": "upkeep", "player": "A"},
            )
            if item.source_object_id == source.object_id
        ]
        return fixture, session, source.object_id, items

    def test_b3w11_702_24b_two_identical_life_instances_pay_1_then_2(self):
        fixture, session, source_id, items = self._register_and_trigger(
            70224901,
            "Cumulative upkeep—Pay 1 life.\nCumulative upkeep—Pay 1 life.",
            "identical-life",
        )
        self.assertEqual(len(items), 2)
        self.assertEqual(len({item.ref for item in items}), 2)
        self.assertEqual(len({item.semantic_key for item in items}), 2)
        session.engine.state.stack.extend(items)
        fixture._pay_life_trigger(session, source_id, age=1, cost=1)
        fixture._between_upkeep_triggers(session)
        fixture._pay_life_trigger(session, source_id, age=2, cost=2)
        self.assertEqual(session.engine.state.cards[source_id].counters["age"], 2)
        self.assertEqual(session.engine.state.cards[source_id].zone, "battlefield")

    def test_b3w11_702_24b_mixed_mana_and_life_order_and_decline(self):
        fixture, session, source_id, items = self._register_and_trigger(
            70224902,
            "Cumulative upkeep {1}.\nCumulative upkeep—Pay 1 life.",
            "mixed-order",
        )
        self.assertEqual(len(items), 2)
        by_op = {
            session.engine.semantics.get(item.semantic_key).effects[0]["op"]: item
            for item in items
        }
        self.assertEqual(set(by_op), {"cumulative_upkeep", "cumulative_upkeep_life"})
        # Resolve life first (age 1 -> pay 1 life), then mana (age 2 -> pay {2} or decline).
        session.engine.state.stack.extend([by_op["cumulative_upkeep"], by_op["cumulative_upkeep_life"]])
        fixture._pay_life_trigger(session, source_id, age=1, cost=1)
        fixture._between_upkeep_triggers(session)
        session.engine.state.players["A"].mana_pool["C"] = 1
        session.engine._prepare_stack_resolution()
        payload = session.engine.state.pending_decision.payload_by_actor["A"]
        self.assertEqual(payload["age_counters"], 2)
        self.assertEqual(payload["cost"]["GENERIC"], 2)
        self.assertFalse(payload["payable"])
        result = session.act("pilot:A", {"action_id": "choose", "pay": False, "reason": "Decline second upkeep."})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(session.engine.state.cards[source_id].zone, "graveyard")
        self.assertEqual(session.engine.state.players["A"].mana_pool["C"], 1)

    def test_b3w11_702_24b_unsupported_cost_still_fails_closed(self):
        registry = load_default_capability_registry()
        record = replace(
            self.db.lookup("Mystic Remora"),
            oracle_id="b3w11-cu-unsupported",
            name="Unsupported Multi CU",
            oracle_text="Cumulative upkeep {1}\nCumulative upkeep {S}",
            keywords=("Cumulative upkeep",),
        )
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        self.assertNotEqual(ir.status, "exact")
        self.assertTrue(ir.material_residuals)


class B3w11Cr702103dBestowCharacteristicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "bestow.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "bestow-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _setup(self, seed: int):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=seed, auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        dryad_rec = self.db.lookup("Leafcrown Dryad")
        register_generated_programs(
            self.db, engine.semantics, (dryad_rec,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        from tests.test_bestow_rules import FixedManaBestowRuntimeTests
        dryad = FixedManaBestowRuntimeTests.add_card(engine, "Leafcrown Dryad", zone="hand")
        target = FixedManaBestowRuntimeTests.add_target(engine)
        FixedManaBestowRuntimeTests.prepare_main(engine)
        engine.state.players["B"].mana_pool.update({"C": 4, "G": 2})
        return session, engine, dryad, target

    @staticmethod
    def _prohibition(query: ObjectQuerySpec) -> static_cast.StaticCastRule:
        return static_cast.StaticCastRule(
            kind=static_cast.StaticCastRuleKind.CAST_PROHIBITION,
            player_scope=static_cast.StaticCastPlayerScope.ALL_PLAYERS,
            spell_queries=(query,),
            condition=static_cast.StaticCastCondition.ALWAYS,
            origin_zones=(),
            maximum_per_turn=None,
            chosen_name=False,
            affects_abilities=False,
            required_enchant_spec=None,
            source_ref="RULE",
            source_logical_object_id="rule:b3w11",
            source_controller="A",
            source_tapped=False,
            source_chosen_name="",
            source_attached_player=None,
        )

    def test_b3w11_702_103d_creature_prohibition_allows_bestow_only(self):
        # CR 702.103d Example 1 (Aether Storm): "Creature spells can't be cast."
        _session, engine, dryad, target = self._setup(702103901)
        rule = self._prohibition(ObjectQuerySpec(types_all=("creature",)))
        with patch.object(static_cast, "active_static_cast_rules", return_value=(rule,)):
            with self.assertRaises(cast_proposal.CastProposalError):
                cast_proposal.build_cast_proposal(
                    engine,
                    cast_proposal.CastProposalRequest.from_submission(
                        "B", {"card": dryad.ref, "cost_option": "normal", "targets": []}
                    ),
                )
            # Only the bestowed option should be offered in priority action hints!
            action = next(
                row for row in engine._priority_action_hints("B")["actions"]
                if row["id"] == f"cast:{dryad.ref}"
            )
            self.assertEqual([opt["id"] for opt in action["cost_options"]], ["bestow"])
            bestow_prop = cast_proposal.build_cast_proposal(
                engine,
                cast_proposal.CastProposalRequest.from_submission(
                    "B",
                    {
                        "card": dryad.ref,
                        "cost_option": "bestow",
                        "targets": [target.ref],
                        "pay": "manual",
                        "payment": {"C": 3, "G": 1},
                    },
                ),
            )
            self.assertEqual(bestow_prop.type_line, "Enchantment — Aura")

    def test_b3w11_702_103d_aura_prohibition_allows_normal_only(self):
        _session, engine, dryad, target = self._setup(702103902)
        rule = self._prohibition(ObjectQuerySpec(subtypes_all=("aura",)))
        with patch.object(static_cast, "active_static_cast_rules", return_value=(rule,)):
            normal_prop = cast_proposal.build_cast_proposal(
                engine,
                cast_proposal.CastProposalRequest.from_submission(
                    "B",
                    {"card": dryad.ref, "targets": [], "pay": "manual", "payment": {"C": 1, "G": 1}},
                ),
            )
            self.assertIn("Creature", normal_prop.type_line)
            with self.assertRaises(cast_proposal.CastProposalError):
                cast_proposal.build_cast_proposal(
                    engine,
                    cast_proposal.CastProposalRequest.from_submission(
                        "B",
                        {
                            "card": dryad.ref,
                            "cost_option": "bestow",
                            "targets": [target.ref],
                            "pay": "manual",
                            "payment": {"C": 3, "G": 1},
                        },
                    ),
                )

    def test_b3w11_702_103d_bestow_type_excludes_creature_grant_match(self):
        # CR 702.103d Example 2 (Garruk's Horde shape): creature-only grant matches normal
        # creature characteristics but NOT bestowed Enchantment — Aura characteristics.
        from quorune.object_query import object_matches_query, object_query_result

        _session, engine, dryad, _target = self._setup(702103903)
        grant = TurnCastGrantSpec(
            origins=("library_top",),
            predicates_any=(ObjectQuerySpec(types_all=("creature",)),),
        )
        base = dict(engine._effective_card_data(dryad))
        normal_row = object_query_result(
            dryad, base, type_parts=engine._type_parts(str(base.get("type_line") or "")),
            known_to_actor=True, attached_to_ref=None,
        )
        from quorune.rules.casting.turn_cast_grants import _bestow_type
        bestow_line = _bestow_type(engine, "B", dryad, "Enchantment — Aura")
        bestow_data = {**base, "type_line": bestow_line}
        bestow_row = object_query_result(
            dryad, bestow_data, type_parts=engine._type_parts(bestow_line),
            known_to_actor=True, attached_to_ref=None,
        )
        self.assertTrue(object_matches_query(normal_row, grant.predicates_any[0]))
        self.assertFalse(object_matches_query(bestow_row, grant.predicates_any[0]))


class B3w11Cr702195cEnduringStoryOrderingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        received = json.loads((ROOT / "tests/fixtures/received-damage-cards.json").read_bytes())
        cards = [
            row for row in base["cards"]
            if row["name"] in {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}
        ]
        cards.extend(
            row for row in received["cards"]
            if row.get("name") in {"Fíli the Pathfinder", "Óin the Brave"}
        )

        def make_card(i, name, type_line, cost, cmc, text=""):
            return {
                **base["cards"][0],
                "oracle_id": f"00000000-0000-4000-8000-{921500 + i:012d}",
                "name": name,
                "type_line": type_line,
                "mana_cost": cost,
                "cmc": cmc,
                "oracle_text": text,
                "power": None,
                "toughness": None,
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }

        cards.extend([
            make_card(1, "B3w11 Relic One", "Artifact", "{1}", 1),
            make_card(2, "B3w11 Relic Two", "Artifact", "{1}", 1),
        ])
        fixture = folder / "b3w11-story.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf8")
        database = folder / "b3w11-story.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B3w11 story",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b3w11_702_195c_continuous_effects_reapplied_before_trigger_discovery(self):
        from quorune.rules.enduring_story import has_story
        import quorune.zone_transitions as zt

        game = self.session(921501)
        engine = game.engine
        self.add(engine, "B3w11 Relic One", ref="relic-1")
        self.add(engine, "B3w11 Relic Two", ref="relic-2")
        body = self.add(engine, "Generic Bound Body", ref="ally-body")
        fili = self.add(engine, "Fíli the Pathfinder", zone="hand")
        self.assert_closed(game, fili)
        self.prepare(game, mana={"C": 3, "W": 1})
        self.checkpoint(game)
        self.assertFalse(has_story(game.state.players["A"]))
        base_power = engine._numeric_stat(body.object_id, "power")

        observed = []
        original_dispatch = zt.dispatch_zone_change_occurrence

        def spy_dispatch(host, occurrence, card, **kwargs):
            if card.object_id == fili.object_id and occurrence.destination == "battlefield":
                observed.append((
                    has_story(host.state.players["A"]),
                    host._numeric_stat(fili.object_id, "power"),
                    host._numeric_stat(body.object_id, "power"),
                ))
            return original_dispatch(host, occurrence, card, **kwargs)

        with patch.object(zt, "dispatch_zone_change_occurrence", side_effect=spy_dispatch):
            self.cast(game, "A", fili)
            self.assertIsNone(self.resolve(game))

        # At the exact moment trigger discovery ran for Fíli's entry, enduring story was already
        # acquired AND continuous effects were already reapplied (Fíli 2->3, ally +1).
        self.assertEqual(observed, [(True, 3, base_power + 1)])
        self.assertTrue(has_story(game.state.players["A"]))
        self.replay(game, load=True)

    def test_b3w11_702_195c_below_threshold_does_not_apply_before_trigger_discovery(self):
        from quorune.rules.enduring_story import has_story
        import quorune.zone_transitions as zt

        game = self.session(921502)
        engine = game.engine
        self.add(engine, "B3w11 Relic One", ref="relic-1")
        body = self.add(engine, "Generic Bound Body", ref="ally-body")
        fili = self.add(engine, "Fíli the Pathfinder", zone="hand")
        self.assert_closed(game, fili)
        self.prepare(game, mana={"C": 3, "W": 1})
        self.checkpoint(game)
        base_power = engine._numeric_stat(body.object_id, "power")

        observed = []
        original_dispatch = zt.dispatch_zone_change_occurrence

        def spy_dispatch(host, occurrence, card, **kwargs):
            if card.object_id == fili.object_id and occurrence.destination == "battlefield":
                observed.append((
                    has_story(host.state.players["A"]),
                    host._numeric_stat(fili.object_id, "power"),
                    host._numeric_stat(body.object_id, "power"),
                ))
            return original_dispatch(host, occurrence, card, **kwargs)

        with patch.object(zt, "dispatch_zone_change_occurrence", side_effect=spy_dispatch):
            self.cast(game, "A", fili)
            self.assertIsNone(self.resolve(game))

        self.assertEqual(observed, [(False, 2, base_power)])
        self.assertFalse(has_story(game.state.players["A"]))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
