from __future__ import annotations

from dataclasses import replace
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.abilities import parse_activated_abilities
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.aura import SimpleEnchantSpec
from quorune.combat_constraints import DeclarationProblem
from quorune.fixed_mana_abilities import fixed_mana_modes_from_effect
from quorune.model import CombatState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry


def _fixed_mana_fixture(card_name: str, oracle_text: str) -> dict:
    ability = parse_activated_abilities(
        card_name=card_name,
        oracle_text=oracle_text,
    )[0]
    modes = fixed_mana_modes_from_effect(ability.effect_text)
    assert modes is not None
    return replace(ability, fixed_mana_outputs=modes).to_dict()


_TAP_COLORLESS_ABILITY = _fixed_mana_fixture(
    "Fixture colorless source", "{T}: Add {C}."
)
_TAP_ANY_COLOR_ABILITY = _fixed_mana_fixture(
    "Fixture mana creature", "{T}: Add one mana of any type."
)
_TAP_SAC_ANY_COLOR_ABILITY = _fixed_mana_fixture(
    "Fixture sacrificial mana creature",
    "{T}, Sacrifice this creature: Add one mana of any type.",
)


class CombatDeclarationCostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def make_combat_session(self, seed: int, *, players: int = 3):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=getattr(self, "_prepared_rules_by_players", None),
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def creature(
        engine,
        seat: str,
        name: str,
        *,
        oracle_text: str = "",
        keywords: tuple[str, ...] = (),
        power: str = "2",
        activated_ability: dict | None = None,
    ):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(
                    name,
                    oracle_text,
                ),
                "power": power,
                "toughness": "2",
                **(
                    {"activated_abilities": [activated_ability]}
                    if activated_ability is not None
                    else {}
                ),
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def colorless_land(engine, seat: str, _label: str):
        ref = engine.create_token(
            seat,
            # Ghost Town is present in the compact CI fixture and has an
            # ordinary tap-for-colorless mode. Call-site labels keep multiple
            # sources readable even though token copies share a printed name.
            name="Ghost Town",
            characteristics={
                "type_line": "Token Land",
                "oracle_text": "{T}: Add {C}.",
                "activated_abilities": [_TAP_COLORLESS_ABILITY],
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def prison(engine, seat: str, name: str, cost: str = "{2}"):
        oracle_text = (
            "Creatures can't attack you unless their controller "
            f"pays {cost} for each creature they control that's "
            "attacking you."
        )
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Enchantment",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(
                    name,
                    oracle_text,
                ),
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def attach_tax(engine, seat: str, creature, *, cost: str = "{1}"):
        oracle_text = (
            "Enchant creature\n"
            "Enchanted creature can't attack or block unless its "
            f"controller pays {cost}."
        )
        ref = engine.create_token(
            seat,
            name="Attached Tax",
            characteristics={
                "type_line": "Token Enchantment — Aura",
                "oracle_text": oracle_text,
                "ability_fragments": [
                    ability_fragment_to_dict(SimpleEnchantSpec("creature")),
                    *compiled_declaration_fragments(
                        "Attached Tax",
                        oracle_text,
                    ),
                ],
            },
            aura_target_ref=creature.ref,
        )[0]
        aura = engine._resolve_object(
            seat, ref, zones={"battlefield"}
        )
        return aura

    def test_legacy_mixed_attack_preserves_receipt_and_life_last_rollback(self):
        from quorune.life_state import LifeStateError
        from quorune.rules import protected_attack_payments as owner

        session, land, command = self._mixed_declaration()
        before = authoritative_state_hash(session.state)
        life = session.state.players["A"].life
        observations = []

        def deny_life(host, payer, amount):
            observations.append((
                host.state.cards[land.object_id].tapped,
                sum(host._spendable_mana_pool(payer, "combat_declaration").values()),
                amount,
            ))
            raise LifeStateError("life payment denied after mana spend")

        with patch.object(owner, "pay_life_cost", deny_life):
            rejected = session.act("pilot:A", command)
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual([(True, 0, 2)], observations)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertNotIn("declaration_payment_order", receipt)
        self.assertEqual({"C": 1}, receipt["payment"])
        self.assertEqual(life - 2, session.state.players["A"].life)
        self._assert_declaration_replay(session)

    def _mixed_declaration(self, *, life_only=False):
        session = self.make_combat_session(508010991, players=4)
        engine = session.engine
        attacker = self.creature(engine, "A", "Tithe payer", keywords=("Haste",))
        self.creature(
            engine, "B", "Phyrexian tax",
            oracle_text=(
                "Creatures can't attack you or planeswalkers you control unless "
                "their controller pays {W/P} for each of those creatures."
            ),
        )
        if not life_only:
            self.prison(engine, "B", "Additional tax", "{1}")
        land = self.colorless_land(engine, "A", "Last source")
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        costs = session.state.pending_decision.payload_by_actor["A"]["declaration_costs"]
        symbol, = [cost["id"] for cost in costs if cost["kind"] == "phyrexian"]
        command = {
            "action_id": "attack", "attackers": {attacker.ref: "B"},
            "pay": "auto", "phyrexian_payments": {symbol: "life"},
        }
        return session, land, command

    def test_mixed_attack_order_funds_before_both_debits_and_replays(self):
        from quorune.rules import protected_attack_payments as owner

        for order in (["life", "mana"], ["mana", "life"]):
            with self.subTest(order=order):
                session, land, command = self._mixed_declaration()
                engine = session.engine
                life = session.state.players["A"].life
                observed = []
                spend = engine._apply_mana_spend
                pay = owner.pay_life_cost

                def observe_spend(*args, **kwargs):
                    self.assertTrue(engine.state.cards[land.object_id].tapped)
                    observed.append("mana")
                    return spend(*args, **kwargs)

                def observe_life(*args, **kwargs):
                    self.assertTrue(engine.state.cards[land.object_id].tapped)
                    observed.append("life")
                    return pay(*args, **kwargs)

                with patch.object(owner, "pay_life_cost", observe_life), patch.object(
                    engine, "_apply_mana_spend", observe_spend
                ):
                    result = session.act("pilot:A", {**command, "declaration_payment_order": order})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(order, observed)
                self.assertEqual(life - 2, session.state.players["A"].life)
                receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
                self.assertEqual(order, receipt["declaration_payment_order"])
                self.assertEqual({"C": 1}, receipt["payment"])
                self._assert_declaration_replay(session)

    def test_mixed_attack_rejects_bad_permutations_and_restores_late_failure(self):
        from quorune.errors import GameRuleError

        session, land, command = self._mixed_declaration()
        before = authoritative_state_hash(session.state)
        for invalid in (None, [], ["mana"], ["life", "life"], ["mana", "tap"], "life", [["life"], "mana"]):
            with self.subTest(invalid=invalid):
                result = session.act("pilot:A", {**command, "declaration_payment_order": invalid})
                self.assertFalse(result.ok, result.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
        life = session.state.players["A"].life
        observed = []

        def reject_late(*args, **kwargs):
            observed.append((session.state.players["A"].life, session.state.cards[land.object_id].tapped))
            raise GameRuleError("late spend failure")

        with patch.object(session.engine, "_apply_mana_spend", reject_late):
            result = session.act("pilot:A", {**command, "declaration_payment_order": ["life", "mana"]})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual([(life - 2, True)], observed)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_cost_disabling_between_tap_and_lock_removes_tax(self):
        from quorune import engine as runtime

        session = self.make_combat_session(508010992, players=2)
        engine = session.engine
        attacker = self.creature(engine, "A", "Chosen", keywords=("Haste",))
        angel = self.creature(
            engine, "B", "Conditional Tithe",
            oracle_text=(
                "As long as this creature is untapped, creatures can't attack you or "
                "planeswalkers you control unless their controller pays {1} for each of those creatures."
            ),
        )
        engine._issue_attackers()
        self.assertEqual(1, len(engine.state.pending_decision.payload_by_actor["A"]["declaration_costs"]))
        tap = runtime.tap_declared_attackers

        def disable(host, cards):
            tap(host, cards)
            self.assertTrue(attacker.tapped)
            angel.tapped = True

        with patch.object(runtime, "tap_declared_attackers", disable):
            result = session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "B"}})
        self.assertTrue(result.ok, result.summary)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertEqual([], receipt["costs"])
        self.assertEqual({}, receipt["requirements"])

    def test_life_only_attack_skips_mana_and_rejects_extra_payment(self):
        session, land, command = self._mixed_declaration(life_only=True)
        before = authoritative_state_hash(session.state)
        invalid = session.act("pilot:A", {**command, "declaration_payment_order": ["mana", "life"]})
        self.assertFalse(invalid.ok, invalid.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        life = session.state.players["A"].life
        with patch.object(session.engine, "_activate_mana_plan", side_effect=AssertionError("unexpected mana")):
            result = session.act("pilot:A", {**command, "declaration_payment_order": ["life"]})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(session.state.cards[land.object_id].tapped)
        self.assertEqual(life - 2, session.state.players["A"].life)
        self._assert_declaration_replay(session)

    def test_life_first_exact_pool_payment_charges_once_after_manual_activation(self):
        from quorune.rules.mana_pool_payment import PoolManaUnit

        session, land, command = self._mixed_declaration()
        life = session.state.players["A"].life
        command.update({
            "pay": "manual", "mana": [{"source": land.ref, "bundle": {"C": 1}}],
            "declaration_payment_order": ["life", "mana"],
        })
        before = authoritative_state_hash(session.state)
        failed = session.act("pilot:A", {**command, "mana_pool_payment": {PoolManaUnit("W").key: 1}})
        self.assertFalse(failed.ok, failed.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {**command, "mana_pool_payment": {PoolManaUnit("C").key: 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.cards[land.object_id].tapped)
        self.assertEqual(life - 2, session.state.players["A"].life)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertEqual({"C": 1}, receipt["payment"])
        self.assertEqual(command["mana"], receipt["mana_sources"])
        self._assert_declaration_replay(session)

    def _block_payment_fixture(self, *, taxed):
        session = self.make_combat_session(509010498, players=4)
        engine = session.engine
        attacker = self.creature(engine, "A", "Lead", keywords=("Haste",))
        blockers = [
            self.creature(
                engine, "B", "Disposable" if index == 0 else "Survivor",
                oracle_text=(
                    ("This creature can't block unless you pay {1}.\n" if taxed else "")
                    + ("{T}, Sacrifice this creature: Add one mana of any type." if index == 0 else "")
                ),
                activated_ability=_TAP_SAC_ANY_COLOR_ABILITY if index == 0 else None,
                keywords=("Haste",),
            )
            for index in range(2)
        ]
        land = self.colorless_land(engine, "B", "Reserve")
        engine.state.phase_index = 6
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        command = {"a": "block", "blocks": {card.ref: attacker.ref for card in blockers}}
        return session, attacker, blockers, land, command

    def test_locked_block_costs_survive_departure_and_replay_either_mana_order(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                session, attacker, blockers, land, command = self._block_payment_fixture(taxed=True)
                sacrifice, survivor = blockers
                mana = [
                    {"source": sacrifice.ref, "bundle": {"W": 1}},
                    {"source": land.ref, "bundle": {"C": 1}},
                ]
                if reverse:
                    mana.reverse()
                before = authoritative_state_hash(session.state)
                underpaid = session.act("pilot:B", {
                    **command, "pay": "manual", "mana": mana[:1], "payment": mana[0]["bundle"],
                })
                self.assertFalse(underpaid.ok, underpaid.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertFalse(session.state.combat.blockers)
                self.assertIsNone(session.packet("pilot:C", full=True)["decision"])
                result = session.act("pilot:B", {
                    **command, "pay": "manual", "mana": mana, "payment": {"W": 1, "C": 1},
                })
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(session.state.cards[land.object_id].tapped)
                self.assertNotIn(sacrifice.object_id, session.state.combat.blockers)
                self.assertEqual(attacker.object_id, session.state.cards[survivor.object_id].blocking)
                receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.block")
                self.assertEqual(2, len(set(receipt["costs"])))
                self.assertEqual({"GENERIC": 2}, receipt["requirements"])
                self.assertEqual({"W": 1, "C": 1}, receipt["payment"])
                self.assertEqual(mana, receipt["mana_sources"])
                self._assert_declaration_replay(session)

    def test_free_blocks_skip_mana_even_with_submitted_source(self):
        session, _, _, land, command = self._block_payment_fixture(taxed=False)
        with patch.object(session.engine, "_pay_for_cost", side_effect=AssertionError("unexpected payment")):
            result = session.act("pilot:B", {
                **command, "pay": "manual", "mana": [{"source": land.ref, "bundle": {"C": 1}}],
            })
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(session.state.cards[land.object_id].tapped)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.block")
        self.assertEqual([], receipt["mana_sources"])
        self.assertEqual({}, receipt["payment"])

    def _assert_declaration_replay(self, session):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "declaration"
            session.save(path)
            for _ in range(2):
                replay = replay_record(path, self.db, verify=True)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_prison_tax_is_projected_paid_atomically_and_replays(self):
        session = self.make_combat_session(508010801)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Taxed Attacker", keywords=("Haste",)
        )
        prison = self.prison(engine, "B", "Generic Prison")
        lands = [
            self.colorless_land(engine, "A", f"Wastes {index}")
            for index in range(2)
        ]
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        payload = engine.state.pending_decision.payload_by_actor["A"]
        costs = payload["declaration_costs"]
        self.assertEqual(1, len(costs))
        self.assertEqual(attacker.ref, costs[0]["variable"])
        self.assertEqual("B", costs[0]["option"])
        self.assertEqual({"GENERIC": 2}, costs[0]["mana"])
        self.assertEqual(prison.ref, costs[0]["source"])
        self.assertNotIn(
            {"variable": attacker.ref, "option": "C"},
            payload["declaration_constraints"]["costed_options"],
        )

        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(attacker.tapped)
        self.assertTrue(all(land.tapped for land in lands))
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "combat.attack"
        )
        self.assertEqual({"GENERIC": 2}, event.details["requirements"])
        self.assertEqual(2, sum(event.details["payment"].values()))

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "attack-cost-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_optional_attack_projects_empty_without_changing_pending_checkpoint(self):
        session = self.make_combat_session(508010821)
        engine = session.engine
        attacker = self.creature(engine, "A", "Optional Attacker", keywords=("Haste",))
        engine._issue_attackers()

        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)
        with patch.object(DeclarationProblem, "maximum_satisfied_requirements", side_effect=AssertionError(
            "projection must reuse the issued maximum",
        )):
            context = session.packet("pilot:A", full=True)["decision"]["ctx"]
            self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
            self.assertIsNone(session.packet("spectator", full=True)["decision"])
        self.assertIn(attacker.ref, [candidate["id"] for candidate in context["candidates"]])
        self.assertIs(context["allows_empty_attack"], True)
        self.assertNotIn("allows_empty_attack", session.state.pending_decision.payload_by_actor["A"])
        self.assertEqual(before, authoritative_state_hash(session.state))

        result = session.act("pilot:A", {"a": "attack", "atk": {}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(engine.state.combat.attackers)
        self.assertFalse(attacker.tapped)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "empty-attack-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_goad_does_not_force_payment_in_duel(self):
        session = self.make_combat_session(508010802, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Goaded Taxpayer", keywords=("Haste",)
        )
        self.prison(engine, "B", "Duel Prison")
        engine.apply_effect(
            {"op": "goad", "card": attacker.ref}, actor="B"
        )
        engine._issue_attackers()

        constraints = engine.state.pending_decision.payload_by_actor["A"][
            "declaration_constraints"
        ]
        self.assertEqual(0, constraints["maximum_requirements"])
        self.assertIs(session.packet("pilot:A", full=True)["decision"]["ctx"]["allows_empty_attack"], True)
        before = authoritative_state_hash(session.state)
        rejected = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

        passed = session.act(
            "pilot:A", {"a": "attack", "atk": {}}
        )
        self.assertTrue(passed.ok, passed.summary)
        restored = engine._resolve_object(
            "A", attacker.ref, zones={"battlefield"}
        )
        self.assertFalse(restored.tapped)

    def test_goad_does_not_force_an_affordable_attack_tax(self):
        for attack in (False, True):
            with self.subTest(attack=attack):
                session = self.make_combat_session(508010822, players=2)
                engine = session.engine
                attacker = self.creature(engine, "A", "Goaded Taxpayer", keywords=("Haste",))
                self.prison(engine, "B", "Duel Prison", cost="{1}")
                land = self.colorless_land(engine, "A", "Tax Payment")
                engine.apply_effect({"op": "goad", "card": attacker.ref}, actor="B")
                engine._issue_attackers()

                context = session.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertIs(context["allows_empty_attack"], True)
                self.assertEqual({"GENERIC": 1}, context["declaration_costs"][0]["mana"])
                result = session.act("pilot:A", {
                    "a": "attack", "atk": {attacker.ref: "B"} if attack else {}, "pay": "auto",
                })
                self.assertTrue(result.ok, result.summary)
                self.assertIs(land.tapped, attack)
                self.assertIs(attacker.tapped, attack)

    def test_goad_still_requires_a_free_other_player(self):
        session = self.make_combat_session(508010803)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Goaded Choice", keywords=("Haste",)
        )
        self.prison(engine, "B", "Selective Prison")
        engine.apply_effect(
            {"op": "goad", "card": attacker.ref}, actor="B"
        )
        engine._issue_attackers()

        constraints = engine.state.pending_decision.payload_by_actor["A"][
            "declaration_constraints"
        ]
        self.assertEqual(2, constraints["maximum_requirements"])
        self.assertIs(session.packet("pilot:A", full=True)["decision"]["ctx"]["allows_empty_attack"], False)
        before = authoritative_state_hash(session.state)
        empty = session.act(
            "pilot:A", {"a": "attack", "atk": {}}
        )
        self.assertFalse(empty.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        wrong_defender = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        self.assertFalse(wrong_defender.ok)

        free_attack = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "C"}},
        )
        self.assertTrue(free_attack.ok, free_attack.summary)

    def test_stacked_prisons_lock_one_aggregate_cost(self):
        session = self.make_combat_session(508010804)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Stacked Taxpayer", keywords=("Haste",)
        )
        self.prison(engine, "B", "First Prison", "{1}")
        self.prison(engine, "B", "Second Prison", "{2}")
        lands = [
            self.colorless_land(engine, "A", f"Source {index}")
            for index in range(3)
        ]
        engine._issue_attackers()

        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(all(land.tapped for land in lands))
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "combat.attack"
        )
        self.assertEqual({"GENERIC": 3}, event.details["requirements"])
        self.assertEqual(2, len(event.details["costs"]))

    def test_manual_attack_payment_uses_only_the_selected_mana_source(self):
        session = self.make_combat_session(508010405, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Manual Taxpayer", keywords=("Haste",)
        )
        self.prison(engine, "B", "Manual Prison", "{1}")
        first = self.colorless_land(engine, "A", "First Source")
        second = self.colorless_land(engine, "A", "Second Source")
        engine._issue_attackers()

        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "manual",
                "mana": [
                    {"source": second.ref, "bundle": {"C": 1}}
                ],
                "payment": {"C": 1},
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertFalse(first.tapped)
        self.assertTrue(second.tapped)
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "combat.attack"
        )
        self.assertEqual(
            [{"source": second.ref, "bundle": {"C": 1}}],
            event.details["mana_sources"],
        )

    def test_attack_player_tax_does_not_apply_to_a_battle(self):
        session = self.make_combat_session(508010406)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Battle Attacker", keywords=("Haste",)
        )
        self.prison(engine, "B", "Battle Bystander", "{2}")
        battle_ref = engine.create_token(
            "C",
            name="Protected Siege",
            battle_protector="B",
            characteristics={
                "type_line": "Token Battle — Siege",
                "defense": "3",
            },
        )[0]
        battle = engine._resolve_object(
            "C", battle_ref, zones={"battlefield"}
        )
        engine._issue_attackers()

        payload = engine.state.pending_decision.payload_by_actor["A"]
        self.assertIn(battle.ref, payload["defenders"])
        self.assertNotIn(
            {"variable": attacker.ref, "option": battle.ref},
            payload["declaration_constraints"]["costed_options"],
        )
        result = session.act(
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: battle.ref}},
        )
        self.assertTrue(result.ok, result.summary)

    def test_untapped_source_condition_controls_attack_tax(self):
        for tapped, expected_costs in ((False, 1), (True, 0)):
            with self.subTest(tapped=tapped):
                session = self.make_combat_session(
                    508010407 + int(tapped), players=2
                )
                engine = session.engine
                self.creature(
                    engine,
                    "A",
                    "Condition Attacker",
                    keywords=("Haste",),
                )
                angel = self.creature(
                    engine,
                    "B",
                    "Conditional Tithe",
                    oracle_text=(
                        "As long as this creature is untapped, creatures "
                        "can't attack you or planeswalkers you control "
                        "unless their controller pays {1} for each of "
                        "those creatures."
                    ),
                )
                angel.tapped = tapped
                engine._issue_attackers()

                payload = engine.state.pending_decision.payload_by_actor["A"]
                self.assertEqual(
                    expected_costs, len(payload["declaration_costs"])
                )

    def test_fixed_attached_attack_cost_uses_existing_attachment_identity(self):
        session = self.make_combat_session(508010409, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Enchanted Attacker", keywords=("Haste",)
        )
        aura = self.attach_tax(engine, "B", attacker)
        land = self.colorless_land(engine, "A", "Aura Payment")
        engine._issue_attackers()

        payload = engine.state.pending_decision.payload_by_actor["A"]
        self.assertEqual(aura.ref, payload["declaration_costs"][0]["source"])
        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(land.tapped)

    def test_broader_conditional_attack_tax_stops_fail_closed(self):
        base = self.db.lookup("Arcum Dagsson")
        ir = compile_oracle_card(
            replace(
                base,
                type_line="Enchantment",
                oracle_text=(
                    "Domain — Creatures can't attack you unless their "
                    "controller pays {X} for each creature they control "
                    "that's attacking you, where X is the number of basic "
                    "land types among lands you control."
                ),
            ),
            trusted_mechanics={"cr-508-declare-attackers-step"},
            capability_registry=self.capabilities,
        )
        self.assertEqual("declaration_cost", ir.material_residuals[0].kind)

    def test_planeswalker_only_tax_does_not_tax_a_player_attack(self):
        session = self.make_combat_session(508010411, players=2)
        engine = session.engine
        self.creature(
            engine, "A", "Player Attacker", keywords=("Haste",)
        )
        self.creature(
            engine,
            "B",
            "Planeswalker Oathkeeper",
            oracle_text=(
                "Creatures can't attack planeswalkers you control unless "
                "their controller pays {1} for each creature they control "
                "that's attacking a planeswalker you control."
            ),
        )

        engine._issue_attackers()

        payload = engine.state.pending_decision.payload_by_actor["A"]
        self.assertEqual([], payload["declaration_costs"])

    def test_planeswalker_only_tax_is_locked_for_planeswalker_attack(self):
        session = self.make_combat_session(508010412, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Walker Tax Attacker", keywords=("Haste",)
        )
        self.creature(
            engine,
            "B",
            "Planeswalker Oathkeeper",
            oracle_text=(
                "Creatures can't attack planeswalkers you control unless "
                "their controller pays {1} for each creature they control "
                "that's attacking a planeswalker you control."
            ),
        )
        walker_ref = engine.create_token(
            "B",
            name="Taxed Walker",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "4",
            },
        )[0]
        walker = engine._resolve_object(
            "A", walker_ref, zones={"battlefield"}
        )
        land = self.colorless_land(engine, "A", "Tax Payment")

        engine._issue_attackers()

        payload = engine.state.pending_decision.payload_by_actor["A"]
        self.assertEqual(1, len(payload["declaration_costs"]))
        self.assertEqual(walker.ref, payload["declaration_costs"][0]["option"])
        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: walker.ref},
                "pay": "auto",
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(land.tapped)

    def test_player_and_planeswalker_tax_covers_both_target_kinds(self):
        session = self.make_combat_session(508010413, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Combined Tax Attacker", keywords=("Haste",)
        )
        self.creature(
            engine,
            "B",
            "Combined Tithe",
            oracle_text=(
                "Creatures can't attack you or planeswalkers you control "
                "unless their controller pays {1} for each of those creatures."
            ),
        )
        walker_ref = engine.create_token(
            "B",
            name="Combined Tax Walker",
            characteristics={
                "type_line": "Token Planeswalker — Test",
                "loyalty": "4",
            },
        )[0]
        walker = engine._resolve_object(
            "A", walker_ref, zones={"battlefield"}
        )

        engine._issue_attackers()

        costs = engine.state.pending_decision.payload_by_actor["A"][
            "declaration_costs"
        ]
        self.assertEqual(
            {(attacker.ref, "B"), (attacker.ref, walker.ref)},
            {(cost["variable"], cost["option"]) for cost in costs},
        )

    def test_nonvigilant_attacker_cannot_fund_its_own_attack_cost(self):
        session = self.make_combat_session(508010805, players=2)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Mana Attacker",
            oracle_text=(
                "This creature can't attack unless you pay {1}.\n"
                "{T}: Add one mana of any type."
            ),
            keywords=("Haste",),
            activated_ability=_TAP_ANY_COLOR_ABILITY,
        )
        engine._issue_attackers()
        before = authoritative_state_hash(session.state)

        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )

        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_vigilant_attacker_may_activate_mana_while_cost_is_paid(self):
        session = self.make_combat_session(508010806, players=2)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Vigilant Mana Attacker",
            oracle_text=(
                "This creature can't attack unless you pay {1}.\n"
                "{T}: Add one mana of any type."
            ),
            keywords=("Haste", "Vigilance"),
            activated_ability=_TAP_ANY_COLOR_ABILITY,
        )
        engine._issue_attackers()

        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(attacker.tapped)
        self.assertEqual("B", attacker.attacking)

    def test_sacrificed_mana_source_does_not_become_an_attacker(self):
        session = self.make_combat_session(5080108061, players=2)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Sacrificed Attacker",
            oracle_text=(
                "This creature can't attack unless you pay {1}.\n"
                "{T}, Sacrifice this creature: Add one mana of any type."
            ),
            keywords=("Haste", "Vigilance"),
            activated_ability=_TAP_SAC_ANY_COLOR_ABILITY,
        )
        engine._issue_attackers()

        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B"},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertNotIn(
            attacker.object_id, engine.state.combat.attackers
        )
        self.assertFalse(engine.state.combat.had_attacking_creature)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertEqual({"GENERIC": 1}, receipt["requirements"])
        self.assertEqual(1, sum(receipt["payment"].values()))
        self.assertEqual(1, len(receipt["costs"]))

    def test_complex_attack_tax_pauses_fail_closed(self):
        base = self.db.lookup("Arcum Dagsson")
        ir = compile_oracle_card(
            replace(
                base,
                type_line="Enchantment",
                oracle_text=(
                    "Creatures can't attack you unless their controller pays "
                    "{W/P} for each creature they control that's attacking you."
                ),
            ),
            trusted_mechanics={"cr-508-declare-attackers-step"},
            capability_registry=self.capabilities,
        )
        self.assertEqual("declaration_cost", ir.material_residuals[0].kind)

    def test_attacking_archangel_taxes_each_declared_blocker(self):
        session = self.make_combat_session(509010401, players=2)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Attacking Tithe Angel",
            oracle_text=(
                "As long as this creature is attacking, creatures can't "
                "block unless their controller pays {1} for each of those "
                "creatures."
            ),
            keywords=("Haste",),
        )
        blocker = self.creature(engine, "B", "Taxed Blocker")
        land = self.colorless_land(engine, "B", "Block Payment")
        engine.state.phase_index = 6
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
            blocker_cursor=0,
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        payload = engine.state.pending_decision.payload_by_actor["B"]
        self.assertEqual(1, len(payload["declaration_costs"]))
        result = session.act(
            "pilot:B",
            {
                "a": "block",
                "blocks": {blocker.ref: attacker.ref},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(land.tapped)
        self.assertEqual(attacker.object_id, blocker.blocking)
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "combat.block"
        )
        self.assertEqual({"GENERIC": 1}, event.details["requirements"])

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "block-cost-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_intrinsic_attack_or_block_cost_is_paid_to_block(self):
        session = self.make_combat_session(509010402, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Ordinary Attacker", keywords=("Haste",)
        )
        blocker = self.creature(
            engine,
            "B",
            "Costed Blocker",
            oracle_text=(
                "This creature can't attack or block unless you pay {1}."
            ),
        )
        land = self.colorless_land(engine, "B", "Block Source")
        engine.state.phase_index = 6
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()

        payload = engine.state.pending_decision.payload_by_actor["B"]
        self.assertEqual([attacker.ref], payload["legal_blocks"][blocker.ref])
        self.assertEqual(1, len(payload["declaration_costs"]))
        result = session.act(
            "pilot:B",
            {
                "a": "block",
                "blocks": {blocker.ref: attacker.ref},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(land.tapped)
        self.assertEqual(attacker.object_id, blocker.blocking)

    def test_fixed_attached_block_cost_is_paid_to_block(self):
        session = self.make_combat_session(509010403, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Aura Attack", keywords=("Haste",)
        )
        blocker = self.creature(engine, "B", "Enchanted Blocker")
        aura = self.attach_tax(engine, "A", blocker)
        land = self.colorless_land(engine, "B", "Aura Block Source")
        engine.state.phase_index = 6
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()

        payload = engine.state.pending_decision.payload_by_actor["B"]
        self.assertEqual(aura.ref, payload["declaration_costs"][0]["source"])
        result = session.act(
            "pilot:B",
            {
                "a": "block",
                "blocks": {blocker.ref: attacker.ref},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(land.tapped)

    def test_broader_conditional_block_cost_stops_fail_closed(self):
        base = self.db.lookup("Arcum Dagsson")
        ir = compile_oracle_card(
            replace(
                base,
                type_line="Creature — Test",
                oracle_text=(
                    "This creature can't block creatures with power 3 or "
                    "greater unless you pay {1}."
                ),
            ),
            trusted_mechanics={"cr-509-declare-blockers-step"},
            capability_registry=self.capabilities,
        )
        self.assertEqual("declaration_cost", ir.material_residuals[0].kind)

    def test_sacrificed_mana_source_does_not_become_a_blocker(self):
        session = self.make_combat_session(509010405, players=2)
        engine = session.engine
        attacker = self.creature(
            engine, "A", "Sacrifice Attack", keywords=("Haste",)
        )
        blocker = self.creature(
            engine,
            "B",
            "Sacrificed Blocker",
            oracle_text=(
                "This creature can't block unless you pay {1}.\n"
                "{T}, Sacrifice this creature: Add one mana of any type."
            ),
            keywords=("Haste",),
            activated_ability=_TAP_SAC_ANY_COLOR_ABILITY,
        )
        engine.state.phase_index = 6
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()

        result = session.act(
            "pilot:B",
            {
                "a": "block",
                "blocks": {blocker.ref: attacker.ref},
                "pay": "auto",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertEqual({}, engine.state.combat.blockers)

    def test_oracle_ir_uses_the_runtime_declaration_cost_grammar(self):
        base = self.db.lookup("Arcum Dagsson")
        exact = replace(
            base,
            type_line="Enchantment",
            oracle_text=(
                "Creatures can't attack you unless their controller pays "
                "{2} for each creature they control that's attacking you."
            ),
        )
        trusted = {"cr-508-declare-attackers-step"}

        ir = compile_oracle_card(
            exact,
            trusted_mechanics=trusted,
            capability_registry=self.capabilities,
        )

        self.assertEqual("exact", ir.status)
        node = ir.faces[0].nodes[0]
        self.assertEqual(
            "source-controller-fixed-mana-attack-tax-player-v1",
            node.template_id,
        )
        self.assertEqual({"GENERIC": 2}, node.cost["mana"])

        attached = compile_oracle_card(
            replace(
                exact,
                oracle_text=(
                    "Enchanted creature can't attack or block unless its "
                    "controller pays {3}."
                ),
            ),
            trusted_mechanics={
                "cr-508-declare-attackers-step",
                "cr-509-declare-blockers-step",
            },
            capability_registry=self.capabilities,
        )
        self.assertEqual("exact", attached.status)
        self.assertEqual(
            "attached-fixed-mana-attack-block-cost-v1",
            attached.faces[0].nodes[0].template_id,
        )

        for suffix in (
            ", then draw a card.",
            "",  # The complex symbol alone must remain unresolved.
        ):
            with self.subTest(suffix=suffix):
                oracle = (
                    exact.oracle_text.rstrip(".") + suffix
                    if suffix
                    else exact.oracle_text.replace("{2}", "{W/P}")
                )
                unresolved = compile_oracle_card(
                    replace(exact, oracle_text=oracle),
                    trusted_mechanics=trusted,
                )
                self.assertTrue(unresolved.material_residuals)
                self.assertEqual(
                    "declaration_cost",
                    unresolved.material_residuals[0].kind,
                )


if __name__ == "__main__":
    unittest.main()
