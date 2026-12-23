from __future__ import annotations

import scenario_protocol_fixture as scenario
"""Focused B6-w5 tests for CR 508.1g/h/j, 508.5a, and 509.1d/f typed helpers."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.abilities import parse_activated_abilities
from quorune.declaration_costs import (
    DeclarationCost,
    DeclarationPaymentStep,
    declaration_payment_order,
    execute_declaration_payments,
    lock_declaration_total,
    select_optional_attack_costs,
)
from quorune.declaration_restrictions import (
    AttackerDefendingPlayerBinding,
    attacker_defending_player_map,
    choose_defending_player_for_effect,
    resolve_attacker_defending_players,
)
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.fixed_mana_abilities import fixed_mana_modes_from_effect
from quorune.life_state import pay_life_cost
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.protected_attack_payments import (
    LockedDeclarationPayment,
    pay_locked_declaration,
)
from native_database_fixture import native_database_teardown


def _tap_colorless_ability() -> dict:
    from dataclasses import replace

    ability = parse_activated_abilities(
        card_name="Fixture Colorless Source",
        oracle_text="{T}: Add {C}.",
    )[0]
    modes = fixed_mana_modes_from_effect(ability.effect_text)
    assert modes is not None
    return replace(ability, fixed_mana_outputs=modes).to_dict()


_TAP_C = _tap_colorless_ability()


class RulesB6W5DeclarationOrderUnitTests(unittest.TestCase):
    """Unit invariants for generalized declaration payment ordering and lock/choice helpers."""

    def test_508_1j_509_1f_generalized_payment_order_defaults_and_permutations(self):
        self.assertEqual(
            ("mana", "life", "enlist", "exert", "custom:sac"),
            declaration_payment_order(
                None, mana=True, life=2, enlist=True, exert=True, nonmana=("custom:sac",),
            ),
        )
        # Backward compatible mana/life contract.
        self.assertEqual(("mana", "life"), declaration_payment_order({}, mana=True, life=2))
        self.assertEqual(("mana",), declaration_payment_order({}, mana=True, life=0))
        self.assertEqual((), declaration_payment_order({}, mana=False, life=0))

        # Arbitrary deterministic permutation across mana, life, enlist, exert, and custom costs.
        requested = ["exert", "custom:discard", "life", "enlist", "mana", "custom:sac"]
        self.assertEqual(
            tuple(requested),
            declaration_payment_order(
                {"declaration_payment_order": requested},
                mana=True,
                life=2,
                enlist=True,
                exert=True,
                nonmana=("custom:sac", "custom:discard"),
            ),
        )

    def test_508_1j_509_1f_payment_order_rejects_missing_duplicate_extra_and_malformed(self):
        bad_orders = [
            ["mana", "enlist"],  # missing exert
            ["mana", "enlist", "exert", "exert"],  # duplicate
            ["mana", "enlist", "exert", "life"],  # unexpected extra
            "mana,enlist,exert",  # wrong type
            ["mana", "", "exert"],  # blank id
            [1, "enlist", "exert"],  # non-str
        ]
        for bad in bad_orders:
            with self.subTest(bad=bad):
                with self.assertRaises(GameRuleError):
                    declaration_payment_order(
                        {"declaration_payment_order": bad},
                        mana=True,
                        enlist=True,
                        exert=True,
                    )

        with self.assertRaises(GameRuleError):
            declaration_payment_order({}, required=("mana", "mana"))
        with self.assertRaises(GameRuleError):
            declaration_payment_order({}, required="mana")
        with self.assertRaises(GameRuleError):
            declaration_payment_order({}, nonmana=("",))
        with self.assertRaises(GameRuleError):
            declaration_payment_order("not-a-mapping", mana=True)

    def test_508_1j_execute_declaration_payments_non_tx_rollback_callback(self):
        trace: list[str] = []
        rolled_back: list[bool] = []

        def fail_step():
            trace.append("fail")
            raise GameRuleError("Insufficient custom resource")

        with self.assertRaises(GameRuleError):
            execute_declaration_payments(
                None,
                {
                    "enlist": lambda: trace.append("enlist"),
                    "exert": fail_step,
                },
                order=("enlist", "exert"),
                rollback=lambda: rolled_back.append(True),
            )
        self.assertEqual(["enlist", "fail"], trace)
        self.assertEqual([True], rolled_back)

        with self.assertRaises(GameRuleError):
            execute_declaration_payments(None, {"enlist": "not-callable"})  # type: ignore[dict-item]

    def test_508_1g_select_optional_attack_costs(self):
        s1 = DeclarationPaymentStep("enlist:c1", "enlist", "A", optional=True, source="c1")
        s2 = DeclarationPaymentStep("exert:c2", "exert", "A", optional=True, source="c2")
        s3 = DeclarationPaymentStep("custom:c3", "custom", "A", optional=True, source="c3")
        mandatory = DeclarationPaymentStep("tax:c4", "mana", "A", optional=False, source="c4")

        self.assertEqual((), select_optional_attack_costs((s1, s2, s3), None, payer="A"))
        self.assertEqual(
            (s1, s3),
            select_optional_attack_costs((s1, s2, s3), ["custom:c3", "enlist:c1"], payer="A"),
        )

        # Negative / fail-closed validations.
        with self.assertRaises(GameRuleError):
            select_optional_attack_costs((mandatory,), ["tax:c4"], payer="A")
        with self.assertRaises(GameRuleError):
            select_optional_attack_costs((s1,), ["enlist:c1"], payer="B")
        with self.assertRaises(GameRuleError):
            select_optional_attack_costs((s1, s1), ["enlist:c1"], payer="A")
        with self.assertRaises(GameRuleError):
            select_optional_attack_costs((s1,), ["unknown"], payer="A")
        with self.assertRaises(GameRuleError):
            select_optional_attack_costs((s1,), ["enlist:c1", "enlist:c1"], payer="A")
        with self.assertRaises(GameRuleError):
            select_optional_attack_costs((s1,), "enlist:c1", payer="A")  # type: ignore[arg-type]

    def test_508_1h_509_1d_lock_declaration_total_is_immutable_and_strict(self):
        tax = DeclarationCost(
            cost_id="attack-cost:1",
            variable="c1",
            option="B",
            payer="A",
            mana=(("GENERIC", 1),),
            source="p1",
        )
        phyrexian = DeclarationCost(
            cost_id="attack-cost:phy",
            variable="c1",
            option="B",
            payer="A",
            mana=(("W", 1),),
            source="p2",
            phyrexian_life=2,
        )
        opt_enlist = DeclarationPaymentStep("enlist", "enlist", "A", optional=True, source="c1")
        custom_sac = DeclarationPaymentStep("custom:sac", "sacrifice", "A", optional=False, source="c1")

        locked = lock_declaration_total(
            declaration="attack",
            payer="A",
            costs=(tax, phyrexian),
            assignments={"c1": "B"},
            response={"phyrexian_payments": {"attack-cost:phy": "life"}},
            optional_steps=(opt_enlist,),
            nonmana_steps=(custom_sac,),
        )
        self.assertEqual(("mana", "life", "enlist", "custom:sac"), locked.payment_ids)
        self.assertEqual(2, locked.life)
        self.assertTrue(locked.has_mana)

        # Mutating returned dict does not mutate locked snapshot.
        reqs = locked.mana_requirements()
        reqs["GENERIC"] = 999
        self.assertEqual(1, locked.mana_requirements()["GENERIC"])
        self.assertEqual("attack", locked.to_dict()["declaration"])

        # Block declarations cannot include optional 'as attacks' steps.
        with self.assertRaises(GameRuleError):
            lock_declaration_total(
                declaration="block",
                payer="A",
                costs=(tax,),
                assignments={"c1": "B"},
                optional_steps=(opt_enlist,),
            )
        # Non-mana payment id collision with reserved 'mana' fails closed.
        with self.assertRaises(GameRuleError):
            lock_declaration_total(
                declaration="attack",
                payer="A",
                costs=(tax,),
                assignments={"c1": "B"},
                nonmana_steps=(DeclarationPaymentStep("mana", "custom", "A"),),
            )
        # Wrong payer on non-mana step fails closed.
        with self.assertRaises(GameRuleError):
            lock_declaration_total(
                declaration="attack",
                payer="A",
                costs=(tax,),
                assignments={"c1": "B"},
                nonmana_steps=(DeclarationPaymentStep("custom:x", "custom", "B"),),
            )

    def test_508_5a_empty_attackers_and_invalid_inputs_fail_closed(self):
        empty_host = SimpleNamespace(
            state=SimpleNamespace(
                players={"A": object(), "B": object(), "C": object()},
                combat=CombatState(defending_players=["B", "C"]),
            ),
            seats=("A", "B", "C"),
            _defending_player_for_attacker=lambda _a, _t: None,
        )
        self.assertEqual((), resolve_attacker_defending_players(empty_host))
        # When attacker_ids is None, falls back to combat.defending_players and still demands choice.
        with self.assertRaises(GameRuleError):
            choose_defending_player_for_effect(empty_host, controller="A")
        self.assertEqual("C", choose_defending_player_for_effect(empty_host, controller="A", chosen_defender="C"))
        # Explicit empty attacker_ids does NOT fall back to defending_players.
        with self.assertRaises(GameRuleError):
            choose_defending_player_for_effect(empty_host, controller="A", attacker_ids=[])
        with self.assertRaises(GameRuleError):
            choose_defending_player_for_effect(empty_host, controller="Z", chosen_defender="B")
        with self.assertRaises(ValueError):
            resolve_attacker_defending_players(empty_host, attacker_ids="c1")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            resolve_attacker_defending_players(empty_host, attacker_ids=[""])


class RulesB6W5LiveEngineTests(unittest.TestCase):
    """Live CommanderEngine tests for atomic payment ordering, locking, rollback, and CR 508.5a."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _combat_session(self, seed: int, *, players: int = 2, step: str = "declare_attackers"):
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
        engine.state.phase = "combat"
        engine.state.step = step
        engine.state.phase_index = TURN_STEPS.index(("combat", step))
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def _creature(engine, seat: str, name: str, *, oracle_text: str = "", keywords: tuple[str, ...] = ()):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(name, oracle_text),
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def _permanent(
        engine,
        seat: str,
        name: str,
        oracle_text: str = "",
        *,
        type_line: str = "Token Enchantment",
        extra: dict | None = None,
        token_kwargs: dict | None = None,
    ):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": type_line,
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(name, oracle_text),
                **(extra or {}),
            },
            **(token_kwargs or {}),
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def _colorless_land(engine, seat: str):
        ref = engine.create_token(
            seat,
            name="Ghost Town",
            characteristics={
                "type_line": "Token Land",
                "oracle_text": "{T}: Add {C}.",
                "activated_abilities": [_TAP_C],
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def _assert_replay(self, session):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "b6w5"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_508_1j_live_execute_declaration_payments_orders_and_rolls_back_atomically(self):
        session = self._combat_session(50802051, players=2)
        engine = session.engine
        attacker = self._creature(engine, "A", "Order Runner", keywords=("Haste",))
        donor = self._creature(engine, "A", "Enlist Donor")
        self._permanent(
            engine,
            "B",
            "Tax Wall",
            "Creatures can't attack you unless their controller pays {1} for each creature they control that's attacking you.",
        )
        land = self._colorless_land(engine, "A")
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        costs, gaps = engine._attack_declaration_costs("A", {attacker.ref: ("B",)})
        self.assertFalse(gaps)
        locked = lock_declaration_total(
            declaration="attack",
            payer="A",
            costs=costs,
            assignments={attacker.ref: "B"},
            optional_steps=(
                DeclarationPaymentStep("enlist", "enlist", "A", optional=True, source=attacker.ref),
                DeclarationPaymentStep("exert", "exert", "A", optional=True, source=attacker.ref),
            ),
            nonmana_steps=(
                DeclarationPaymentStep("custom:sacrifice", "sacrifice", "A", source=attacker.ref),
            ),
        )
        self.assertEqual(("mana", "enlist", "exert", "custom:sacrifice"), locked.payment_ids)
        plan = LockedDeclarationPayment.capture("A", costs, {attacker.ref: "B"}, {})

        life_before = engine.state.players["A"].life
        before_hash = authoritative_state_hash(engine.state)
        trace: list[str] = []

        def pay_enlist():
            trace.append("enlist")
            engine.state.cards[donor.object_id].tapped = True
            return {"tapped": donor.ref}

        def pay_exert():
            trace.append("exert")
            engine.state.cards[attacker.object_id].annotations["exert_next_untap_players"] = ["A"]
            return {"exerted": attacker.ref}

        def pay_mana():
            trace.append("mana")
            return pay_locked_declaration(engine, plan, {"pay": "auto"})

        def fail_custom():
            trace.append("custom:sacrifice")
            raise GameRuleError("Custom non-mana cost failed")

        # Failure on final step rolls back enlist tap, exert annotation, and mana spend atomically.
        with self.assertRaises(GameRuleError):
            execute_declaration_payments(
                engine,
                {
                    "enlist": pay_enlist,
                    "exert": pay_exert,
                    "mana": pay_mana,
                    "custom:sacrifice": fail_custom,
                },
                order=("enlist", "mana", "exert", "custom:sacrifice"),
            )
        self.assertEqual(["enlist", "mana", "exert", "custom:sacrifice"], trace)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.cards[donor.object_id].tapped)
        self.assertFalse(engine.state.cards[land.object_id].tapped)
        self.assertFalse(engine.state.cards[attacker.object_id].annotations.get("exert_next_untap_players"))
        self.assertEqual(life_before, engine.state.players["A"].life)

        # Succeeding in player-chosen order commits every step in exact order.
        trace.clear()
        execution = execute_declaration_payments(
            engine,
            {
                "enlist": pay_enlist,
                "exert": pay_exert,
                "mana": pay_mana,
                "custom:sacrifice": lambda: (trace.append("custom:sacrifice"), pay_life_cost(engine, "A", 1))[1],
            },
            response={"declaration_payment_order": ["custom:sacrifice", "exert", "enlist", "mana"]},
        )
        self.assertEqual(("custom:sacrifice", "exert", "enlist", "mana"), execution.order)
        self.assertEqual(["custom:sacrifice", "exert", "enlist", "mana"], trace)
        self.assertTrue(engine.state.cards[donor.object_id].tapped)
        self.assertTrue(engine.state.cards[land.object_id].tapped)
        self.assertEqual(["A"], engine.state.cards[attacker.object_id].annotations.get("exert_next_untap_players"))
        self.assertEqual(life_before - 1, engine.state.players["A"].life)

    def test_509_1f_live_block_declaration_payment_order_rollback_and_replay(self):
        session = self._combat_session(50901651, players=2, step="declare_blockers")
        engine = session.engine
        attacker = self._creature(engine, "A", "Striker", keywords=("Haste",))
        blocker = self._creature(
            engine,
            "B",
            "Taxed Guard",
            oracle_text="This creature can't block unless you pay {1}.",
        )
        land = self._colorless_land(engine, "B")
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        before = authoritative_state_hash(session.state)
        # Missing mana payment rolls back block cleanly.
        bad = scenario.rejected_action(self, session.act,
            "pilot:B",
            {"a": "block", "blocks": {blocker.ref: attacker.ref}, "pay": "manual", "mana": [], "payment": {}},
        )
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(engine.state.cards[land.object_id].tapped)

        # Valid payment commits with explicit declaration_payment_order and replays identically.
        good = scenario.accepted_action(self, session.act,
            "pilot:B",
            {
                "a": "block",
                "blocks": {blocker.ref: attacker.ref},
                "pay": "manual",
                "mana": [{"source": land.ref, "bundle": {"C": 1}}],
                "payment": {"C": 1},
                "declaration_payment_order": ["mana"],
            },
        )
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.block")
        self.assertEqual(["mana"], receipt["declaration_payment_order"])
        self._assert_replay(session)

    def test_508_5a_live_multiplayer_per_attacker_binding_and_controller_choice(self):
        session = self._combat_session(50805151, players=4)
        engine = session.engine
        atk_b = self._creature(engine, "A", "To B", keywords=("Haste",))
        atk_c = self._creature(engine, "A", "To C Walker", keywords=("Haste",))
        atk_d = self._creature(engine, "A", "To D Battle", keywords=("Haste",))
        walker = self._permanent(
            engine, "C", "C Walker", type_line="Token Planeswalker — Jace", extra={"loyalty": "4"},
        )
        battle = self._permanent(
            engine,
            "A",
            "D Siege",
            type_line="Token Battle — Siege",
            extra={"defense": "4"},
            token_kwargs={"battle_protector": "D"},
        )

        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        res = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {atk_b.ref: "B", atk_c.ref: walker.ref, atk_d.ref: battle.ref}},
        )

        # Individual per-attacker binding matches _defending_player_for_attacker.
        bindings = resolve_attacker_defending_players(engine)
        self.assertEqual(
            {
                AttackerDefendingPlayerBinding(atk_b.object_id, "B", "B"),
                AttackerDefendingPlayerBinding(atk_c.object_id, walker.ref, "C"),
                AttackerDefendingPlayerBinding(atk_d.object_id, battle.ref, "D"),
            },
            set(bindings),
        )
        self.assertEqual(
            {atk_b.object_id: "B", atk_c.object_id: "C", atk_d.object_id: "D"},
            attacker_defending_player_map(engine),
        )

        # Single-attacker subset resolves automatically; wrong choice fails closed.
        self.assertEqual(
            "C",
            choose_defending_player_for_effect(engine, controller="A", attacker_ids=[atk_c.object_id]),
        )
        with self.assertRaises(GameRuleError):
            choose_defending_player_for_effect(
                engine, controller="A", attacker_ids=[atk_c.object_id], chosen_defender="B",
            )

        # Multi-defender subset requires explicit controller choice among legal candidates.
        with self.assertRaises(GameRuleError):
            choose_defending_player_for_effect(
                engine, controller="A", attacker_ids=[atk_b.object_id, atk_d.object_id],
            )
        with self.assertRaises(GameRuleError):
            choose_defending_player_for_effect(
                engine, controller="A", attacker_ids=[atk_b.object_id, atk_d.object_id], chosen_defender="C",
            )
        self.assertEqual(
            "D",
            choose_defending_player_for_effect(
                engine, controller="A", attacker_ids=[atk_b.object_id, atk_d.object_id], chosen_defender="D",
            ),
        )

        # Attacker removed from combat still retains its sealed defending player context (CR 508.5 / 508.5a).
        del engine.state.combat.attackers[atk_d.object_id]
        self.assertEqual(
            "D",
            choose_defending_player_for_effect(engine, controller="A", attacker_ids=[atk_d.object_id]),
        )

        # Restore and verify full replay.
        engine.state.combat.attackers[atk_d.object_id] = battle.ref
        self._assert_replay(session)
