"""Rules B4-w7 live wiring tests for CR 702.1a/b/c meta helpers.

Covers wiring of ``quorune.rules.keyword_meta`` into:
- ``quorune.rules.transfigure`` (CR 702.1a variable cost vs fixed sacrifice)
- ``quorune.rules.aura_swap`` (CR 702.1a mana-only variable cost)
- ``quorune.rules.epic`` (CR 702.1b live copy variables + CR 702.1c variant preservation)
- ``quorune.rules.haunt`` (CR 702.1b live haunted-object variable reevaluation)
- ``quorune.rules.keyword_meta`` fixes (typecycling lookup, en-dash, Reinforce X,
  Aura swap / Transfigure variant families)
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import test_created_entry_aura_attachment as aura_fixture
from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash
from quorune.rules.aura_swap import (
    aura_swap_variable_cost,
    dispatch_aura_swap,
    parse_aura_swap_line,
)
from quorune.rules.epic import (
    build_upkeep_epic_copy,
    create_epic_snapshot,
    dispatch_epic_upkeep_copies,
    schedule_epic_delayed_trigger,
)
from quorune.rules.haunt import (
    dispatch_haunt_event,
    haunted_object_variable_spec,
    reevaluate_haunted_keyword_instance,
)
from quorune.rules.keyword_meta import (
    GrantedKeywordVariableSpec,
    KeywordMetaError,
    VARIANT_KEYWORD_FAMILIES,
    extract_keyword_variable_cost,
    parse_keyword_variable_cost,
    propagate_same_is_true_for_clause,
    propagate_same_is_true_for_keywords,
)
from quorune.rules.transfigure import (
    dispatch_transfigure,
    parse_transfigure_line,
    transfigure_variable_cost,
)
from quorune.transmute import fixed_transmute_ability
from quorune.util import normalize_mana_bundle
from native_database_fixture import native_database_teardown


class RulesB4w7Cr7021aMetaTests(unittest.TestCase):
    """CR 702.1a — '[keyword ability] cost' refers only to variable cost components."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        fixture = aura_fixture.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.aura_runtime = fixture()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.priority_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        return engine

    def test_keyword_meta_typecycling_endash_reinforce_x_and_transmute_parity(self):
        # Typecycling inherits fixed discard cost via extract_keyword_variable_cost.
        for label in ("islandcycling", "basic landcycling", "wizardcycling"):
            with self.subTest(label=label):
                cost = extract_keyword_variable_cost(label, variable_cost="{2}")
                self.assertEqual(label, cost.keyword)
                self.assertEqual("{2}", cost.variable_cost)
                self.assertEqual(("discard this card",), cost.fixed_costs)
                with self.assertRaises(KeywordMetaError):
                    extract_keyword_variable_cost(label, variable_cost="{2}, discard this card")

        # En-dash and Reinforce X are parsed cleanly while rejecting embedded fixed costs.
        reinforce_x = parse_keyword_variable_cost("Reinforce X\u2013{1}{W}")
        self.assertEqual("reinforce", reinforce_x.keyword)
        self.assertEqual("{1}{W}", reinforce_x.variable_cost)
        self.assertEqual(("discard this card",), reinforce_x.fixed_costs)
        with self.assertRaises(KeywordMetaError):
            parse_keyword_variable_cost("Reinforce X\u2013{1}{W}, Discard this card")

        # Transmute parity: variable cost_text excludes fixed self-discard.
        transmute = fixed_transmute_ability(
            material_line="Transmute {1}{U}{B}",
            oracle_line="Transmute {1}{U}{B}",
            line_index=0,
        )
        self.assertIsNotNone(transmute)
        self.assertTrue(transmute.discard_source)
        t_cost = parse_keyword_variable_cost(f"Transmute {transmute.cost_text}")
        self.assertEqual("{1}{U}{B}", t_cost.variable_cost)
        self.assertEqual(("discard this card",), t_cost.fixed_costs)

        # Transfigure and Aura swap parsers reject embedded fixed costs.
        self.assertIsNone(parse_transfigure_line("Transfigure {1}{B}{B}, Sacrifice this permanent"))
        with self.assertRaises(KeywordMetaError):
            parse_keyword_variable_cost("Transfigure {1}{B}{B}\u2013Sacrifice this permanent")

    def test_transfigure_live_variable_cost_separate_from_fixed_sacrifice(self):
        spec = parse_transfigure_line("Transfigure {1}{B}{B}")
        self.assertIsNotNone(spec)
        cost_spec = transfigure_variable_cost(spec)
        self.assertEqual(cost_spec, spec.variable_cost_spec)
        self.assertEqual("transfigure", cost_spec.keyword)
        self.assertEqual("{1}{B}{B}", cost_spec.variable_cost)
        self.assertEqual(("sacrifice this permanent",), cost_spec.fixed_costs)
        self.assertTrue(spec.to_descriptor()["cost"]["sacrifice_self"])

        engine = self._make_engine(7020101)
        creatures = [
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        ]
        by_mv: dict[int, list] = {}
        for c in creatures:
            mv = engine._effective_card_data(c).get("mana_value")
            if isinstance(mv, (int, float)) and float(mv).is_integer():
                by_mv.setdefault(int(mv), []).append(c)
        _, pair = next((k, v) for k, v in by_mv.items() if len(v) >= 2)
        source, match_card = pair[0], pair[1]
        engine.move_card(source.object_id, "battlefield", log=False, semantic_events=False)

        # Short on variable mana cost -> fails closed, fixed sacrifice does NOT occur.
        engine.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2})
        before = authoritative_state_hash(engine.state)
        self.assertEqual((False, None), dispatch_transfigure(engine, "A", source.object_id, match_card.object_id, spec=spec))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("battlefield", source.zone)

        # Variable mana cost paid + fixed sacrifice executed.
        engine.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2, "C": 1})
        committed, entered = dispatch_transfigure(engine, "A", source.object_id, match_card.object_id, spec=spec)
        self.assertTrue(committed)
        self.assertEqual(match_card.object_id, entered)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual("battlefield", match_card.zone)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))

    def test_aura_swap_live_variable_cost_is_mana_only(self):
        spec = parse_aura_swap_line("Aura swap {2}{U}")
        self.assertIsNotNone(spec)
        cost_spec = aura_swap_variable_cost(spec)
        self.assertEqual(cost_spec, spec.variable_cost_spec)
        self.assertEqual("aura swap", cost_spec.keyword)
        self.assertEqual("{2}{U}", cost_spec.variable_cost)
        self.assertEqual((), cost_spec.fixed_costs)

        game, old, target = self.aura_runtime.begin(7020102)
        old = game.state.cards[old.object_id]
        target = game.state.cards[target.object_id]
        new = self.aura_runtime.add(game.engine, "Pacifism", zone="hand", ref="b4w7-swap-in")

        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 1, "C": 2})
        self.assertTrue(dispatch_aura_swap(game.engine, "A", old.object_id, new.object_id, spec=spec))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("hand", game.state.cards[old.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual(target.object_id, game.state.cards[new.object_id].attached_to)


class RulesB4w7Cr7021bAnd1cLiveTests(unittest.TestCase):
    """CR 702.1b live reevaluation & CR 702.1c exact variant preservation."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session.engine

    def test_haunt_granted_keyword_variable_reevaluates_live_and_fails_closed(self):
        engine = self._make_engine(7020103)
        haunter = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        )
        target = next(
            c for c in engine.state.cards.values()
            if c.owner == "B" and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        )
        engine.move_card(haunter.object_id, "graveyard", log=False, semantic_events=False)
        engine.move_card(target.object_id, "battlefield", log=False, semantic_events=False)

        link = dispatch_haunt_event(
            engine,
            event_kind="permanent_dies",
            source_object_id=haunter.object_id,
            target_object_id=target.object_id,
        )
        self.assertIsNotNone(link)

        # Live variable reading controller's life total through the active haunt link.
        echo_spec = haunted_object_variable_spec(
            link,
            keyword="Echo",
            grant_id="b4w7:haunt-echo",
            evaluator=lambda obj, state: state.players[obj.controller].life,
            formatter=lambda n: f"{{{n}}}",
            require_nonnegative_int=True,
        )
        engine.state.players["B"].life = 14
        self.assertEqual("Echo {14}", reevaluate_haunted_keyword_instance(engine.state, echo_spec))
        engine.state.players["B"].life = 6
        self.assertEqual("Echo {6}", reevaluate_haunted_keyword_instance(engine.state, echo_spec))

        # CR 702.55b: target ceasing to be a creature still evaluates when require_still_creature=False.
        strict_spec = haunted_object_variable_spec(
            link,
            keyword="Ward",
            grant_id="b4w7:haunt-ward-strict",
            evaluator=lambda obj, state: state.players[obj.controller].life,
            formatter=lambda n: f"{{{n}}}",
            require_nonnegative_int=True,
            host=engine,
            require_still_creature=True,
        )
        with patch.object(engine, "_effective_card_data", return_value={"type_line": "Artifact"}):
            self.assertEqual("Echo {6}", reevaluate_haunted_keyword_instance(engine.state, echo_spec))
            with self.assertRaises(KeywordMetaError):
                reevaluate_haunted_keyword_instance(engine.state, strict_spec)

        # Moving the haunting card out of exile breaks the link and fails closed (no stale cache).
        engine.move_card(haunter.object_id, "graveyard", log=False, semantic_events=False)
        with self.assertRaises(KeywordMetaError):
            reevaluate_haunted_keyword_instance(engine.state, echo_spec)

        with self.assertRaises(ValueError):
            haunted_object_variable_spec(link, keyword="Echo", grant_id="bad", evaluator=None)  # type: ignore[arg-type]

    def test_epic_copy_preserves_variants_and_reevaluates_granted_variables_live(self):
        engine = self._make_engine(7020104)
        variants = (
            "Epic",
            "Protection from red",
            "Protection from black",
            "Hexproof from white",
            "Ward {2}",
            "Ward\u2014Pay 2 life",
            "Islandwalk",
        )
        snap = create_epic_snapshot(
            source_object_id="obj:epic-meta",
            source_logical_object_id="log:epic-meta",
            controller="A",
            name="Meta Dominion",
            type_line="Sorcery",
            mana_cost="{7}{U}{U}{U}",
            keywords=variants,
            oracle_text="Draw a card.\nEpic",
        )
        self.assertEqual(
            (
                "Protection from red",
                "Protection from black",
                "Hexproof from white",
                "Ward {2}",
                "Ward\u2014Pay 2 life",
                "Islandwalk",
            ),
            snap.keywords,
        )

        trigger = schedule_epic_delayed_trigger(engine, snap)
        life_echo = GrantedKeywordVariableSpec(
            keyword="Echo",
            grant_id="b4w7:epic-echo",
            evaluator=lambda s: s.players["A"].life,
            formatter=lambda n: f"{{{n}}}",
            require_nonnegative_int=True,
        )

        # Upkeep 1: life = 20 -> Echo {20}, all distinct variants preserved, no Epic.
        engine.state.players["A"].life = 20
        copies1 = dispatch_epic_upkeep_copies(
            engine,
            active_seat="A",
            granted_keyword_variables_by_trigger_id={trigger.trigger_id: (life_echo,)},
        )
        self.assertEqual(1, len(copies1))
        self.assertEqual(
            [
                "Protection from red",
                "Protection from black",
                "Hexproof from white",
                "Ward {2}",
                "Ward\u2014Pay 2 life",
                "Islandwalk",
                "Echo {20}",
            ],
            copies1[0].context["keywords"],
        )
        self.assertFalse(copies1[0].context["has_epic"])

        # Upkeep 2: life = 7 -> reevaluated live to Echo {7}.
        engine.state.stack.clear()
        engine.state.players["A"].life = 7
        copies2 = dispatch_epic_upkeep_copies(
            engine,
            active_seat="A",
            granted_keyword_variables_by_trigger_id={trigger.trigger_id: (life_echo,)},
        )
        self.assertEqual(1, len(copies2))
        self.assertIn("Echo {7}", copies2[0].context["keywords"])
        self.assertNotIn("Echo {20}", copies2[0].context["keywords"])

        # Negative: missing state rejects granted_keyword_variables.
        with self.assertRaises(ValueError):
            build_upkeep_epic_copy(snap, active_seat="A", granted_keyword_variables=(life_echo,))

        # Negative: cannot grant Epic back onto an upkeep copy; transaction rolls back.
        bad_epic = GrantedKeywordVariableSpec(
            keyword="Epic",
            grant_id="b4w7:bad-epic",
            evaluator=lambda _s: "again",
        )
        engine.state.stack.clear()
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ValueError):
            dispatch_epic_upkeep_copies(
                engine,
                active_seat="A",
                granted_keyword_variables_by_trigger_id={trigger.trigger_id: (bad_epic,)},
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_702_1c_propagation_preserves_aura_swap_transfigure_and_endash_variants(self):
        self.assertIn("aura swap", VARIANT_KEYWORD_FAMILIES)
        self.assertIn("transfigure", VARIANT_KEYWORD_FAMILIES)

        propagated = propagate_same_is_true_for_clause(
            "flying",
            "The same is true for aura swap, transfigure, ward, and protection.",
            [
                ["Flying", "Aura swap {2}{U}", "Transfigure {1}{B}{B}", "Ward\u2013Pay 2 life"],
                ["Aura swap {1}{W}", "Transfigure {2}{B}", "Protection from red", "Deathtouch"],
            ],
        )
        self.assertEqual(
            (
                "Aura swap {1}{W}",
                "Aura swap {2}{U}",
                "Flying",
                "Protection from red",
                "Transfigure {1}{B}{B}",
                "Transfigure {2}{B}",
                "Ward\u2013Pay 2 life",
            ),
            propagated,
        )
        for forbidden in ("Aura swap", "Transfigure", "Ward", "Protection", "Deathtouch"):
            self.assertNotIn(forbidden, propagated)

        # Duplicate/unlisted filtering still works cleanly.
        self.assertEqual(
            ("Aura swap {2}{U}",),
            propagate_same_is_true_for_keywords(
                "aura swap",
                (),
                [["Aura swap {2}{U}", "Haste"], ["Aura swap {2}{U}"]],
            ),
        )


if __name__ == "__main__":
    unittest.main()
