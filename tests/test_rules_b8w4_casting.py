"""Rules B8-w4 live verification tests: CR 601.4, 601.5, 611.2f, 112.1b, 112.2a, 112.3, 112.4."""
from __future__ import annotations

import copy
import unittest

from common import keep_all, load_assets
from quorune import CommanderSession, GameConfig
from quorune.continuous_effect_state import (
    PENDING_NEXT_SPELL_EFFECTS_WINDOW,
    ContinuousEffectStateError,
    PendingNextSpellEffect,
    ResolutionContinuousComponent,
    ResolutionEffectSource,
    active_resolution_effects,
    attach_pending_next_spell_effects,
    create_resolution_continuous_effect,
    expire_end_of_turn_continuous_effects,
    expire_next_turn_continuous_effects,
    pending_next_spell_effects,
    register_pending_next_spell_effect,
    reserve_pending_next_spell_effects,
    stack_resolution_effects,
)
from quorune.continuous_effects import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from quorune.errors import GameRuleError
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import (
    _validate_choice_dependencies_601_4,
    _validate_proposal_object_dependencies_601_5,
    build_cast_proposal,
    extract_proposal_cost_object_refs,
    offer_choice_dependency_feasible,
    solve_cast_choice_dependencies,
)


def _pay_mana_cost(engine, seat: str, mana_cost: str) -> None:
    pool = engine.state.players[seat].mana_pool
    tokens = []
    current = ""
    inside = False
    for ch in mana_cost:
        if ch == "{":
            inside = True
            current = ""
        elif ch == "}":
            inside = False
            tokens.append(current)
        elif inside:
            current += ch
    for tok in tokens:
        up = tok.upper()
        if up.isdigit():
            pool["C"] = pool.get("C", 0) + int(up)
        elif "/" in up:
            part = up.split("/")[0]
            if part in "WUBRGC":
                pool[part] = pool.get(part, 0) + 1
            else:
                pool["C"] = pool.get("C", 0) + 1
        elif up in "WUBRGC":
            pool[up] = pool.get(up, 0) + 1


class RulesB8W4CastingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def make_session(self, seed: int) -> CommanderSession:
        decks = {"A": self.zimone, "B": self.mishra}
        config = GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        )
        if 2 not in self._prepared_rules_by_players:
            self._prepared_rules_by_players[2] = CommanderSession.prepare_rules(
                self.db,
                decks,
                review_profile=config.review_profile,
            )
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=config,
            prepared_rules=self._prepared_rules_by_players[2],
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        return session

    @staticmethod
    def card(engine, name: str, owner: str | None = None):
        return next(
            card
            for card in engine.state.cards.values()
            if card.printed_name == name and (owner is None or card.owner == owner)
        )

    @staticmethod
    def find_card_matching(engine, owner: str, predicate):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and not card.is_commander and predicate(engine.card_record(card))
        )

    @staticmethod
    def set_main_window(engine, seat: str) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine.state.stack.clear()

    @staticmethod
    def resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def _make_pending_effect(
        self,
        engine,
        *,
        effect_id: str,
        controller: str = "A",
        spell_query: ObjectQuerySpec | None = None,
        components: tuple[ResolutionContinuousComponent, ...] | None = None,
        duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN,
        consume_on_match: bool = True,
        carry_to_permanent: bool = True,
        expires_on_next_turn_of: str | None = None,
    ) -> PendingNextSpellEffect:
        if spell_query is None:
            spell_query = ObjectQuerySpec(types_any=("creature",))
        if components is None:
            components = (
                ResolutionContinuousComponent(
                    Layer.COLOR, "5", (ContinuousOperation("set_colors", ("R",)),)
                ),
            )
        return PendingNextSpellEffect(
            effect_id=effect_id,
            source_id="S-source",
            timestamp=engine._next_zone_timestamp(),
            controller=controller,
            spell_query=spell_query,
            components=components,
            duration=duration,
            created_turn_sequence=engine.state.turn_sequence,
            consume_on_match=consume_on_match,
            carry_to_permanent=carry_to_permanent,
            expires_on_next_turn_of=expires_on_next_turn_of,
        )

    # --- CR 601.4 ---

    def test_b8w4_cr601_4_forward_enabling_cost_option_unlocks_mode_and_proposal(self):
        opt_a = {
            "id": "kicked",
            "requires_modes": ["m1"],
            "enables_modes": ["m2"],
            "enables_cost_options": ["bonus_opt"],
            "selected_additional_costs": [{"kind": "sacrifice", "cards": ["O1"]}],
        }
        opt_b = {
            "id": "bonus_opt",
            "requires_cost_options": ["kicked"],
            "requires_additional_cost_kinds": ["sacrifice"],
        }
        active_opts, enabled_modes = solve_cast_choice_dependencies(
            opt_a, ["m1", "m2"], peer_options=(opt_a, opt_b)
        )
        self.assertEqual(frozenset({"kicked", "bonus_opt"}), active_opts)
        self.assertEqual(frozenset({"m2"}), enabled_modes)

        schema = {
            "modes": [
                {"id": "m1"},
                {"id": "m2", "requires_cost_options": ["kicked"]},
            ]
        }
        _validate_choice_dependencies_601_4(
            opt_a, ["m1", "m2"], peer_options=(opt_a, opt_b), target_schema=schema
        )

        # Mutual enabling between two step-601.2b options closes cleanly.
        m_a = {"id": "a", "enables_cost_options": ["b"], "requires_cost_options": ["b"]}
        m_b = {"id": "b", "enables_cost_options": ["a"], "requires_cost_options": ["a"]}
        active_mutual, _ = solve_cast_choice_dependencies(m_a, (), peer_options=(m_a, m_b))
        self.assertEqual(frozenset({"a", "b"}), active_mutual)

    def test_b8w4_cr601_4_unsatisfied_dependency_fails_closed_without_mutation(self):
        session = self.make_session(601401)
        engine = session.engine
        before = authoritative_state_hash(engine.state)

        opt_missing_mode = {"id": "kicked", "requires_modes": ["m1"]}
        with self.assertRaises(CastProposalError) as ctx:
            solve_cast_choice_dependencies(opt_missing_mode, ["m2"])
        self.assertEqual("unsatisfied_choice_dependency", ctx.exception.reason)

        opt_missing_any = {"id": "alt", "requires_any_mode": ["m1", "m3"]}
        with self.assertRaises(CastProposalError) as ctx:
            solve_cast_choice_dependencies(opt_missing_any, ["m2"])
        self.assertEqual("unsatisfied_choice_dependency", ctx.exception.reason)

        opt_missing_opt = {"id": "alt", "requires_cost_options": ["kicked"]}
        with self.assertRaises(CastProposalError) as ctx:
            solve_cast_choice_dependencies(opt_missing_opt, ["m1"])
        self.assertEqual("unsatisfied_choice_dependency", ctx.exception.reason)

        opt_missing_kind = {"id": "alt", "requires_additional_cost_kinds": ["discard"]}
        with self.assertRaises(CastProposalError) as ctx:
            solve_cast_choice_dependencies(opt_missing_kind, [])
        self.assertEqual("unsatisfied_choice_dependency", ctx.exception.reason)

        schema = {"modes": [{"id": "m2", "requires_cost_options": ["kicked"]}]}
        with self.assertRaises(CastProposalError) as ctx:
            _validate_choice_dependencies_601_4({"id": "normal"}, ["m2"], target_schema=schema)
        self.assertEqual("unsatisfied_choice_dependency", ctx.exception.reason)

        with self.assertRaises(CastProposalError) as ctx:
            solve_cast_choice_dependencies({"id": "bad", "enables_modes": "m1"}, [])
        self.assertEqual("unsatisfied_choice_dependency", ctx.exception.reason)

        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_b8w4_cr601_4_offer_filters_unfeasible_dependent_options(self):
        enableable = {"id": "alt_ok", "requires_modes": ["m1"]}
        impossible = {"id": "alt_bad", "requires_modes": ["nonexistent"]}
        plain = {"id": "normal"}
        all_opts = (plain, enableable, impossible)
        mode_ids = frozenset({"m1", "m2"})
        self.assertTrue(offer_choice_dependency_feasible(plain, all_opts, mode_ids))
        self.assertTrue(offer_choice_dependency_feasible(enableable, all_opts, mode_ids))
        self.assertFalse(offer_choice_dependency_feasible(impossible, all_opts, mode_ids))

        # Determinism check (replay-safe pure solver).
        r1 = solve_cast_choice_dependencies(enableable, ["m1"], peer_options=all_opts)
        r2 = solve_cast_choice_dependencies(enableable, ["m1"], peer_options=all_opts)
        self.assertEqual(r1, r2)

    # --- CR 601.5 ---

    def test_b8w4_cr601_5_cost_object_dependencies_enable_valid_targets_and_divisions(self):
        session = self.make_session(601501)
        engine = session.engine
        creature = self.find_card_matching(
            engine, "A", lambda r: r and "Creature" in r.type_line and r.power and str(r.power).isdigit() and int(r.power) >= 1
        )
        engine.move_card(creature.object_id, "battlefield", controller="A", log=False)
        power = int(engine.card_record(creature).power)

        selected_extract = {
            "id": "normal",
            "selected_additional_costs": [{"kind": "sacrifice", "cards": [creature.ref]}],
            "selected_exile_card": "O_EX",
            "selected_tap_cost_cards": ["O_TAP"],
            "convoke_payment": {"selected_refs": ["O_CONV"]},
            "delve_cards": ["O_DLV"],
            "waterbend_payment": {"tap_refs": ["O_WB"]},
        }
        refs = extract_proposal_cost_object_refs(selected_extract)
        self.assertEqual(("O_EX", "O_TAP", "O_DLV", "O_CONV", "O_WB", creature.ref), refs)

        # Positive: target includes chosen sacrificed creature, division <= power.
        selected = {
            "id": "normal",
            "selected_additional_costs": [{"kind": "sacrifice", "cards": [creature.ref]}],
            "object_dependencies": {
                "require_cost_object_target": True,
                "requires_cost_object_types": ["creature"],
                "target_count_bounded_by_cost_objects": True,
                "division_requires_cost_object_power": True,
            },
        }
        resolved = _validate_proposal_object_dependencies_601_5(
            engine,
            "A",
            selected,
            [creature.ref],
            None,
            {"damage_allocation": {creature.ref: power}},
        )
        self.assertIn(creature.ref, resolved)

        # Positive: all_targets_in_cost_objects
        subset_opt = {
            "id": "normal",
            "selected_additional_costs": [{"kind": "sacrifice", "cards": [creature.ref]}],
            "object_dependencies": {"all_targets_in_cost_objects": True},
        }
        _validate_proposal_object_dependencies_601_5(engine, "A", subset_opt, [creature.ref], None, {})

    def test_b8w4_cr601_5_object_dependency_violations_fail_closed(self):
        session = self.make_session(601502)
        engine = session.engine
        creature = self.find_card_matching(
            engine, "A", lambda r: r and "Creature" in r.type_line and r.power and str(r.power).isdigit() and int(r.power) >= 1
        )
        land = self.find_card_matching(engine, "A", lambda r: r and "Land" in r.type_line)
        engine.move_card(creature.object_id, "battlefield", controller="A", log=False)
        engine.move_card(land.object_id, "battlefield", controller="A", log=False)
        power = int(engine.card_record(creature).power)
        before = authoritative_state_hash(engine.state)

        # Disjoint collision rejected.
        with self.assertRaises(CastProposalError) as ctx:
            _validate_proposal_object_dependencies_601_5(
                engine, "A",
                {
                    "selected_additional_costs": [{"kind": "sacrifice", "cards": [creature.ref]}],
                    "object_dependencies": {"require_disjoint_from_cost_objects": True},
                },
                [creature.ref], None, {},
            )
        self.assertEqual("unsatisfied_object_dependency", ctx.exception.reason)

        # Missing required cost-object type rejected.
        with self.assertRaises(CastProposalError) as ctx:
            _validate_proposal_object_dependencies_601_5(
                engine, "A",
                {
                    "selected_additional_costs": [{"kind": "sacrifice", "cards": [land.ref]}],
                    "object_dependencies": {"requires_cost_object_types": ["creature"]},
                },
                [creature.ref], None, {},
            )
        self.assertEqual("unsatisfied_object_dependency", ctx.exception.reason)

        # Division exceeding chosen cost-object power rejected.
        with self.assertRaises(CastProposalError) as ctx:
            _validate_proposal_object_dependencies_601_5(
                engine, "A",
                {
                    "selected_additional_costs": [{"kind": "sacrifice", "cards": [creature.ref]}],
                    "object_dependencies": {"division_requires_cost_object_power": True},
                },
                [creature.ref], None, {"damage_allocation": {creature.ref: power + 1}},
            )
        self.assertEqual("unsatisfied_object_dependency", ctx.exception.reason)

        # Target count exceeding cost object count rejected.
        with self.assertRaises(CastProposalError) as ctx:
            _validate_proposal_object_dependencies_601_5(
                engine, "A",
                {
                    "selected_additional_costs": [{"kind": "sacrifice", "cards": [creature.ref]}],
                    "object_dependencies": {"target_count_bounded_by_cost_objects": True},
                },
                [creature.ref, land.ref], None, {},
            )
        self.assertEqual("unsatisfied_object_dependency", ctx.exception.reason)

        # Malformed dependency spec rejected.
        with self.assertRaises(CastProposalError) as ctx:
            _validate_proposal_object_dependencies_601_5(
                engine, "A",
                {"object_dependencies": {"unknown_key": True}},
                [], None, {},
            )
        self.assertEqual("unsatisfied_object_dependency", ctx.exception.reason)

        # Unknown cost object ref rejected.
        with self.assertRaises(CastProposalError) as ctx:
            _validate_proposal_object_dependencies_601_5(
                engine, "A",
                {
                    "selected_additional_costs": [{"kind": "sacrifice", "cards": ["O_MISSING"]}],
                    "object_dependencies": {"requires_cost_object_types": ["creature"]},
                },
                [], None, {},
            )
        self.assertEqual("unsatisfied_object_dependency", ctx.exception.reason)

        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_b8w4_cr601_5_proposal_validation_via_build_cast_proposal_and_replay(self):
        session = self.make_session(601503)
        engine = session.engine
        tear = self.card(engine, "Tear Asunder", "A")
        creature = self.find_card_matching(engine, "B", lambda r: r and "Creature" in r.type_line)
        engine.move_card(tear.object_id, "hand", log=False)
        engine.move_card(creature.object_id, "battlefield", controller="B", log=False)
        engine.state.players["A"].mana_pool.update({"C": 2, "G": 1, "B": 1})
        self.set_main_window(engine, "A")

        # Without kicked cost option, creature is NOT a legal target.
        with self.assertRaises(GameRuleError):
            build_cast_proposal(
                engine,
                CastProposalRequest(
                    actor="A", card_ref=tear.ref, zones=("hand",),
                    cost_option_id="normal", targets=[creature.ref],
                    submission={"cost_option": "normal", "targets": [creature.ref]},
                ),
            )

        # With kicked optional additional cost (CR 601.4/601.5), creature becomes legal.
        req = CastProposalRequest(
            actor="A", card_ref=tear.ref, zones=("hand",),
            cost_option_id="kicked", targets=[creature.ref],
            submission={"cost_option": "kicked", "targets": [creature.ref]},
        )
        p1 = build_cast_proposal(engine, req)
        p2 = build_cast_proposal(engine, req)
        self.assertEqual(p1.fingerprint, p2.fingerprint)
        self.assertEqual((creature.ref,), p1.targets)

    # --- CR 611.2f ---

    def test_b8w4_cr611_2f_pending_effect_attaches_at_601_2a_and_skips_nonmatching_spells(self):
        session = self.make_session(611201)
        engine = session.engine
        instant = self.find_card_matching(
            engine, "A", lambda r: r and r.type_line == "Instant" and not r.faces and not r.mana_cost.upper().count("{X}")
            and "Target" not in (r.oracle_text or "") and "target" not in (r.oracle_text or "")
        )
        creatures = [
            card for card in engine.state.cards.values()
            if card.owner == "A" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
        ]
        c1, c2 = creatures[0], creatures[1]
        for card in (instant, c1, c2):
            engine.move_card(card.object_id, "hand", log=False)
        self.set_main_window(engine, "A")

        pending = self._make_pending_effect(
            engine,
            effect_id="P-6112f-1",
            spell_query=ObjectQuerySpec(types_any=("creature",)),
            components=(
                ResolutionContinuousComponent(
                    Layer.COLOR, "5", (ContinuousOperation("set_colors", ("R",)),)
                ),
                ResolutionContinuousComponent(
                    Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Haste"),)
                ),
            ),
            carry_to_permanent=True,
        )
        register_pending_next_spell_effect(engine, pending)
        self.assertEqual((pending,), pending_next_spell_effects(engine.state, "A"))

        # Cast non-matching instant: pending effect stays untouched.
        _pay_mana_cost(engine, "A", engine.card_record(instant).mana_cost)
        engine._cast("A", {"card": instant.ref})
        self.assertEqual((pending,), pending_next_spell_effects(engine.state, "A"))
        self.resolve_top(engine)
        self.set_main_window(engine, "A")

        # Cast first matching creature: attached at CR 601.2a, visible on stack, consumed after payment.
        _pay_mana_cost(engine, "A", engine.card_record(c1).mana_cost)
        engine._cast("A", {"card": c1.ref})
        self.assertEqual((), pending_next_spell_effects(engine.state, "A"))
        eff_stack = engine._effective_card_data(c1)
        self.assertEqual(["R"], list(eff_stack.get("colors", [])))
        self.assertIn("Haste", list(eff_stack.get("keywords", [])))
        self.assertTrue(stack_resolution_effects(engine.state, c1))

        # Resolve first creature: CR 112.4 carries both modifications onto battlefield!
        self.resolve_top(engine)
        self.assertEqual("battlefield", c1.zone)
        eff_bf = engine._effective_card_data(c1)
        self.assertEqual(["R"], list(eff_bf.get("colors", [])))
        self.assertIn("Haste", list(eff_bf.get("keywords", [])))

        # Cast second creature: NOT modified (pending effect was already consumed).
        self.set_main_window(engine, "A")
        _pay_mana_cost(engine, "A", engine.card_record(c2).mana_cost)
        engine._cast("A", {"card": c2.ref})
        self.assertEqual((), stack_resolution_effects(engine.state, c2))

    def test_b8w4_cr611_2f_failed_cast_does_not_consume_pending_effect_and_cleanup_expires(self):
        session = self.make_session(611202)
        engine = session.engine
        creature = self.find_card_matching(
            engine, "A", lambda r: r and "Creature" in r.type_line and not r.faces
            and r.mana_cost and "X" not in r.mana_cost.upper()
        )
        engine.move_card(creature.object_id, "hand", log=False)
        self.set_main_window(engine, "A")
        engine.state.players["A"].mana_pool.clear()

        p_eot = self._make_pending_effect(engine, effect_id="P-eot", duration=ContinuousEffectDuration.UNTIL_END_OF_TURN)
        p_next = self._make_pending_effect(
            engine, effect_id="P-next",
            duration=ContinuousEffectDuration.UNTIL_NEXT_TURN,
            expires_on_next_turn_of="A",
        )
        register_pending_next_spell_effect(engine, p_eot)
        register_pending_next_spell_effect(engine, p_next)

        # Duplicate ID rejected.
        with self.assertRaises(ContinuousEffectStateError):
            register_pending_next_spell_effect(engine, p_eot)

        # Failed unpayable cast does NOT consume pending effects.
        with self.assertRaises(GameRuleError):
            engine._cast("A", {"card": creature.ref})
        self.assertEqual(2, len(pending_next_spell_effects(engine.state, "A")))

        # Cleanup expires UNTIL_END_OF_TURN, preserves UNTIL_NEXT_TURN.
        expired_count = expire_end_of_turn_continuous_effects(engine.state)
        self.assertGreaterEqual(expired_count, 1)
        remaining = pending_next_spell_effects(engine.state, "A")
        self.assertEqual(("P-next",), tuple(e.effect_id for e in remaining))

        # Next-turn expiry clears UNTIL_NEXT_TURN.
        expire_next_turn_continuous_effects(engine.state, "A")
        self.assertEqual((), pending_next_spell_effects(engine.state, "A"))
        self.assertNotIn(PENDING_NEXT_SPELL_EFFECTS_WINDOW, engine.state.players["A"].stats)

        # Malformed model / stored payload fails closed.
        with self.assertRaises(ContinuousEffectStateError):
            PendingNextSpellEffect.from_dict({"effect_kind": "wrong"})
        with self.assertRaises(ContinuousEffectStateError):
            PendingNextSpellEffect(
                effect_id="bad", source_id="S", timestamp=0, controller="A",
                spell_query=ObjectQuerySpec(), components=(),
            )
        with self.assertRaises(ContinuousEffectStateError):
            PendingNextSpellEffect(
                effect_id="bad2", source_id="S", timestamp=0, controller="A",
                spell_query=ObjectQuerySpec(),
                components=(ResolutionContinuousComponent(Layer.COLOR, "5", (ContinuousOperation("set_colors", ("R",)),)),),
                duration=ContinuousEffectDuration.UNTIL_NEXT_TURN,
                expires_on_next_turn_of=None,
            )

    def test_b8w4_cr611_2f_pending_effect_round_trips_for_replay(self):
        session = self.make_session(611203)
        engine = session.engine
        creatures = [
            card for card in engine.state.cards.values()
            if card.owner == "A" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
        ]
        c1, c2 = creatures[0], creatures[1]
        engine.move_card(c1.object_id, "hand", log=False)
        engine.move_card(c2.object_id, "hand", log=False)
        self.set_main_window(engine, "A")

        p = self._make_pending_effect(
            engine,
            effect_id="P-persist",
            components=(
                ResolutionContinuousComponent(
                    Layer.COLOR, "5", (ContinuousOperation("set_colors", ("U",)),)
                ),
                ResolutionContinuousComponent(
                    Layer.POWER_TOUGHNESS, "7c", (ContinuousOperation("modify_power_toughness", (2, 1)),)
                ),
            ),
            consume_on_match=False,
        )
        encoded = copy.deepcopy(p.to_dict())
        decoded = PendingNextSpellEffect.from_dict(encoded)
        self.assertEqual(p, decoded)

        register_pending_next_spell_effect(engine, decoded)
        _pay_mana_cost(engine, "A", engine.card_record(c1).mana_cost)
        engine._cast("A", {"card": c1.ref})
        self.assertEqual(["U"], list(engine._effective_card_data(c1).get("colors", [])))
        self.resolve_top(engine)

        # Still active because consume_on_match=False.
        self.assertEqual(1, len(pending_next_spell_effects(engine.state, "A")))
        _pay_mana_cost(engine, "A", engine.card_record(c2).mana_cost)
        engine._cast("A", {"card": c2.ref})
        self.assertEqual(["U"], list(engine._effective_card_data(c2).get("colors", [])))

    def test_b8w4_cr611_2f_pending_effect_modifies_live_cast_event_characteristics(self):
        session = self.make_session(611204)
        engine = session.engine
        creature = next(
            card for card in engine.state.cards.values()
            if card.owner == "A" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
        )
        engine.move_card(creature.object_id, "hand", log=False)
        self.set_main_window(engine, "A")
        p = self._make_pending_effect(
            engine,
            effect_id="P-event",
            components=(
                ResolutionContinuousComponent(
                    Layer.COLOR, "5", (ContinuousOperation("set_colors", ("B",)),)
                ),
            ),
        )
        register_pending_next_spell_effect(engine, p)
        _pay_mana_cost(engine, "A", engine.card_record(creature).mana_cost)
        engine._cast("A", {"card": creature.ref})
        cast_evt = next(e for e in reversed(engine.state.events) if e.code == "stack.cast")
        self.assertEqual(["B"], cast_evt.details.get("colors"))

    # --- CR 112.1b, 112.2a, 112.3, 112.4 ---

    def test_b8w4_cr112_1b_copy_of_card_cast_is_spell_on_stack(self):
        session = self.make_session(112101)
        engine = session.engine
        original = next(
            card for card in engine.state.cards.values()
            if card.owner == "A" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
        )
        engine.move_card(original.object_id, "graveyard", log=False)
        self.set_main_window(engine, "A")

        # Negative: create_card_copy cannot place directly on the stack (must be cast).
        with self.assertRaises(GameRuleError):
            engine.create_card_copy("A", original.ref, zone="stack")

        card_copy = engine.create_card_copy("A", original.ref, zone="hand")
        self.assertTrue(card_copy.is_card_copy)
        self.assertEqual("card_copy", card_copy.object_kind)
        self.assertEqual("hand", card_copy.zone)

        _pay_mana_cost(engine, "A", engine.card_record(card_copy).mana_cost)
        engine._cast("A", {"card": card_copy.ref})
        self.assertEqual("stack", card_copy.zone)
        item = engine.state.stack[-1]
        self.assertEqual("spell", item.kind)
        self.assertEqual(card_copy.object_id, item.card_object_id)

        self.resolve_top(engine)
        self.assertEqual("battlefield", card_copy.zone)

    def test_b8w4_cr112_2a_copy_of_opponent_card_is_owned_by_copy_creator(self):
        session = self.make_session(112201)
        engine = session.engine
        opp_card = next(
            card for card in engine.state.cards.values()
            if card.owner == "B" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
        )
        engine.move_card(opp_card.object_id, "graveyard", log=False)
        self.set_main_window(engine, "A")

        card_copy = engine.create_card_copy("A", opp_card.ref, zone="hand")
        self.assertEqual("A", card_copy.owner)
        self.assertEqual("A", card_copy.controller)
        self.assertNotEqual(opp_card.owner, card_copy.owner)

        _pay_mana_cost(engine, "A", engine.card_record(card_copy).mana_cost)
        engine._cast("A", {"card": card_copy.ref})
        item = engine.state.stack[-1]
        self.assertEqual("A", item.controller)
        self.assertEqual("A", card_copy.owner)
        self.assertEqual("A", card_copy.controller)
        # Original remains untouched in B's graveyard.
        self.assertEqual("graveyard", opp_card.zone)
        self.assertEqual("B", opp_card.owner)

    def test_b8w4_cr112_3_noncopy_spell_characteristics_follow_layers_on_stack(self):
        session = self.make_session(112301)
        engine = session.engine
        creatures = [
            card for card in engine.state.cards.values()
            if card.owner == "A" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
        ]
        target_card = creatures[0]
        other_card = self.find_card_matching(
            engine, "A", lambda r: r and r.type_line == "Instant" and not r.faces
            and "X" not in (r.mana_cost or "").upper()
            and "target" not in (r.oracle_text or "").lower()
        )
        engine.move_card(target_card.object_id, "hand", log=False)
        engine.move_card(other_card.object_id, "hand", log=False)
        self.set_main_window(engine, "A")

        _pay_mana_cost(engine, "A", engine.card_record(target_card).mana_cost)
        engine._cast("A", {"card": target_card.ref})
        _pay_mana_cost(engine, "A", engine.card_record(other_card).mana_cost)
        engine._cast("A", {"card": other_card.ref})
        self.assertFalse(target_card.is_card_copy)
        self.assertFalse(target_card.is_spell_copy)

        source = ResolutionEffectSource("S-mod")
        create_resolution_continuous_effect(
            engine, source=source, targets=(target_card,),
            layer=Layer.COLOR, sublayer="5",
            operations=(ContinuousOperation("set_colors", ("W",)),),
            zones=("battlefield", "stack"),
        )
        create_resolution_continuous_effect(
            engine, source=source, targets=(target_card,),
            layer=Layer.TYPE, sublayer="4",
            operations=(ContinuousOperation("add_types", ("Artifact",)),),
            zones=("battlefield", "stack"),
        )
        create_resolution_continuous_effect(
            engine, source=source, targets=(target_card,),
            layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("add_ability", "Flying"),),
            zones=("battlefield", "stack"),
        )
        eff = engine._effective_card_data(target_card)
        self.assertEqual(["W"], list(eff.get("colors", [])))
        self.assertIn("Artifact", eff.get("type_line", ""))
        self.assertIn("Flying", list(eff.get("keywords", [])))

        # Unrelated spell on stack is unaffected.
        other_eff = engine._effective_card_data(other_card)
        self.assertNotEqual(["W"], list(other_eff.get("colors", [])))
        self.assertEqual((), stack_resolution_effects(engine.state, other_card))

    def test_b8w4_cr112_4_permanent_spell_characteristics_carry_over_across_resolution(self):
        session = self.make_session(112401)
        engine = session.engine
        creatures = [
            card for card in engine.state.cards.values()
            if card.owner == "A" and not card.is_commander and engine.card_record(card)
            and "Creature" in engine.card_record(card).type_line
            and not engine.card_record(card).faces
            and "X" not in (engine.card_record(card).mana_cost or "").upper()
            and "target" not in (engine.card_record(card).oracle_text or "").lower()
            and "Aura" not in engine.card_record(card).type_line
            and engine.card_record(card).power and str(engine.card_record(card).power).isdigit()
        ]
        c_carry, c_stack_only, c_countered = creatures[0], creatures[1], creatures[2]
        base_power = int(engine.card_record(c_carry).power)
        for card in (c_carry, c_stack_only, c_countered):
            engine.move_card(card.object_id, "hand", log=False)
        self.set_main_window(engine, "A")

        # 1. Permanent spell with carry_to_permanent=True (zones=("battlefield", "stack")).
        _pay_mana_cost(engine, "A", engine.card_record(c_carry).mana_cost)
        engine._cast("A", {"card": c_carry.ref})
        source = ResolutionEffectSource("S-1124")
        create_resolution_continuous_effect(
            engine, source=source, targets=(c_carry,),
            layer=Layer.COLOR, sublayer="5",
            operations=(ContinuousOperation("set_colors", ("G",)),),
            zones=("battlefield", "stack"),
        )
        create_resolution_continuous_effect(
            engine, source=source, targets=(c_carry,),
            layer=Layer.POWER_TOUGHNESS, sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (2, 2)),),
            zones=("battlefield", "stack"),
        )
        self.resolve_top(engine)
        self.assertEqual("battlefield", c_carry.zone)
        bf_eff = engine._effective_card_data(c_carry)
        self.assertEqual(["G"], list(bf_eff.get("colors", [])))
        self.assertEqual(str(base_power + 2), str(bf_eff.get("power")))
        self.assertEqual(2, len(active_resolution_effects(engine.state, c_carry)))

        # Departing the battlefield cleans up carried-over effects (CR 400.7).
        engine.move_card(c_carry.object_id, "graveyard", log=False)
        self.assertEqual((), active_resolution_effects(engine.state, c_carry))

        # 2. Stack-only effect (carry_to_permanent=False) does NOT carry over onto battlefield.
        pending_stack_only = self._make_pending_effect(
            engine, effect_id="P-stack-only", carry_to_permanent=False,
            components=(ResolutionContinuousComponent(
                Layer.COLOR, "5", (ContinuousOperation("set_colors", ("U",)),)
            ),),
        )
        register_pending_next_spell_effect(engine, pending_stack_only)
        _pay_mana_cost(engine, "A", engine.card_record(c_stack_only).mana_cost)
        engine._cast("A", {"card": c_stack_only.ref})
        self.assertEqual(["U"], list(engine._effective_card_data(c_stack_only).get("colors", [])))
        self.resolve_top(engine)
        self.assertEqual("battlefield", c_stack_only.zone)
        self.assertEqual((), active_resolution_effects(engine.state, c_stack_only))

        # 3. Leaving stack without entering battlefield (e.g. countered) cleans up effect.
        _pay_mana_cost(engine, "A", engine.card_record(c_countered).mana_cost)
        engine._cast("A", {"card": c_countered.ref})
        create_resolution_continuous_effect(
            engine, source=source, targets=(c_countered,),
            layer=Layer.COLOR, sublayer="5",
            operations=(ContinuousOperation("set_colors", ("R",)),),
            zones=("battlefield", "stack"),
        )
        engine.state.stack.pop()
        engine.move_card(c_countered.object_id, "graveyard", log=False)
        self.assertEqual((), active_resolution_effects(engine.state, c_countered))


if __name__ == "__main__":
    unittest.main()
