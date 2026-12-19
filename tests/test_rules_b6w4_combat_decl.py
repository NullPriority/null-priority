from __future__ import annotations

"""Focused live CR 508.1c/d/g/h/i/j, 508.5a, and 509.1b/c/d/e/f tests (Rules B6-w4)."""

from dataclasses import replace
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.abilities import parse_activated_abilities
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.aura import SimpleEnchantSpec
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.fixed_mana_abilities import fixed_mana_modes_from_effect
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.protected_attack_payments import LockedDeclarationPayment
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as witnesses


def _fixed_mana_ability(card_name: str, oracle_text: str) -> dict:
    ability = parse_activated_abilities(
        card_name=card_name,
        oracle_text=oracle_text,
    )[0]
    modes = fixed_mana_modes_from_effect(ability.effect_text)
    assert modes is not None
    return replace(ability, fixed_mana_outputs=modes).to_dict()


_TAP_C = _fixed_mana_ability("Fixture Colorless Source", "{T}: Add {C}.")
_TAP_SAC_ANY = _fixed_mana_ability(
    "Fixture Sacrificial Source",
    "{T}, Sacrifice this creature: Add one mana of any type.",
)


class RulesB6W4CombatDeclarationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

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
    def _creature(
        engine,
        seat: str,
        name: str,
        *,
        oracle_text: str = "",
        keywords: tuple[str, ...] = (),
        power: str = "2",
        toughness: str = "2",
        activated_ability: dict | None = None,
    ):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(name, oracle_text),
                "power": power,
                "toughness": toughness,
                **({"activated_abilities": [activated_ability]} if activated_ability is not None else {}),
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def _permanent(
        engine,
        seat: str,
        name: str,
        oracle_text: str,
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

    @staticmethod
    def _attach_block_tax(engine, seat: str, creature, cost: str = "{1}"):
        oracle_text = (
            "Enchant creature\n"
            f"Enchanted creature can't attack or block unless its controller pays {cost}."
        )
        ref = engine.create_token(
            seat,
            name="Attached Tax",
            characteristics={
                "type_line": "Token Enchantment — Aura",
                "oracle_text": oracle_text,
                "ability_fragments": [
                    ability_fragment_to_dict(SimpleEnchantSpec("creature")),
                    *compiled_declaration_fragments("Attached Tax", oracle_text),
                ],
            },
            aura_target_ref=creature.ref,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def _assert_replay(self, session):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "b6w4"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    # ------------------------------------------------------------------
    # CR 508.1c — Attack restrictions
    # ------------------------------------------------------------------

    def test_b6w4_508_1c_mutual_not_alone_and_extra_restriction_rollback(self):
        session = self._combat_session(50801301, players=2)
        engine = session.engine
        first = self._creature(
            engine, "A", "Timid One", oracle_text="This creature can't attack alone.", keywords=("Haste",),
        )
        second = self._creature(
            engine, "A", "Timid Two", oracle_text="This creature can't attack alone.", keywords=("Haste",),
        )
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        for solo in (first, second):
            with self.subTest(solo=solo.ref):
                rejected = session.act("pilot:A", {"a": "attack", "atk": {solo.ref: "B"}})
                self.assertFalse(rejected.ok, rejected.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))

        both = session.act("pilot:A", {"a": "attack", "atk": {first.ref: "B", second.ref: "B"}})
        self.assertTrue(both.ok, both.summary)
        self.assertEqual({first.object_id, second.object_id}, set(session.state.combat.attackers))
        self._assert_replay(session)

        # Interaction: if one of the pair also can't attack, neither may attack.
        locked_session = self._combat_session(50801302, players=2)
        locked_engine = locked_session.engine
        a1 = self._creature(
            locked_engine, "A", "Pair One", oracle_text="This creature can't attack alone.", keywords=("Haste",),
        )
        a2 = self._creature(
            locked_engine, "A", "Pair Two",
            oracle_text="This creature can't attack alone.\nThis creature can't attack.",
            keywords=("Haste",),
        )
        locked_engine._issue_attackers()
        before_locked = authoritative_state_hash(locked_session.state)
        for attempt in ({a1.ref: "B"}, {a2.ref: "B"}, {a1.ref: "B", a2.ref: "B"}):
            res = locked_session.act("pilot:A", {"a": "attack", "atk": attempt})
            self.assertFalse(res.ok, res.summary)
            self.assertEqual(before_locked, authoritative_state_hash(locked_session.state))
        empty = locked_session.act("pilot:A", {"a": "attack", "atk": {}})
        self.assertTrue(empty.ok, empty.summary)

    def test_b6w4_508_1c_parser_fails_closed_on_unresolved_static_restriction(self):
        unresolved = parse_declaration_restriction_line(
            "This creature can't attack unless you sacrificed a permanent last turn."
        )
        self.assertTrue(unresolved.recognized)
        self.assertFalse(unresolved.exact)
        self.assertIsNotNone(unresolved.reason)

        unrelated = parse_declaration_restriction_line("When this creature attacks, draw a card.")
        self.assertFalse(unrelated.recognized)

    # ------------------------------------------------------------------
    # CR 508.1d — Attack requirements
    # ------------------------------------------------------------------

    def test_b6w4_508_1d_cr_example_max_one_attacker_with_required_creature(self):
        session = self._combat_session(50801401, players=2)
        engine = session.engine
        eager = self._creature(
            engine, "A", "Must Attack",
            oracle_text="This creature attacks each combat if able.", keywords=("Haste",),
        )
        vanilla = self._creature(engine, "A", "Vanilla", keywords=("Haste",))
        self._permanent(engine, "B", "Duel Cap", "No more than one creature can attack each combat.")
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        for illegal in ({}, {vanilla.ref: "B"}, {eager.ref: "B", vanilla.ref: "B"}):
            with self.subTest(illegal=illegal):
                res = session.act("pilot:A", {"a": "attack", "atk": illegal})
                self.assertFalse(res.ok, res.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))

        legal = session.act("pilot:A", {"a": "attack", "atk": {eager.ref: "B"}})
        self.assertTrue(legal.ok, legal.summary)
        self.assertEqual({eager.object_id: "B"}, session.state.combat.attackers)
        self._assert_replay(session)

    def test_b6w4_508_1d_requirement_does_not_compel_tax_and_repeats_in_second_combat(self):
        # Costed required attacker is NOT forced to pay tax even when mana is available.
        taxed = self._combat_session(50801402, players=2)
        engine = taxed.engine
        self._creature(
            engine, "A", "Taxed Eager",
            oracle_text="This creature attacks each combat if able.", keywords=("Haste",),
        )
        self._permanent(
            engine, "B", "Propaganda Fixture",
            "Creatures can't attack you unless their controller pays {1} for each creature they control that's attacking you.",
        )
        land = self._colorless_land(engine, "A")
        engine._issue_attackers()
        session_res = taxed.act("pilot:A", {"a": "attack", "atk": {}})
        self.assertTrue(session_res.ok, session_res.summary)
        self.assertFalse(engine.state.cards[land.object_id].tapped)

        # Repeated combat in the same turn enforces the requirement again.
        multi = self._combat_session(50801403, players=2)
        me = multi.engine
        runner = self._creature(
            me, "A", "Double Combat",
            oracle_text="This creature attacks each combat if able.",
            keywords=("Haste", "Vigilance"),
        )
        me._issue_attackers()
        self.assertFalse(multi.act("pilot:A", {"a": "attack", "atk": {}}).ok)
        self.assertTrue(multi.act("pilot:A", {"a": "attack", "atk": {runner.ref: "B"}}).ok)

        # Start a second declare_attackers step in the same turn.
        me.permissions.invalidate_current()
        me.state.pending_decision = None
        me.state.priority_player = None
        me.state.phase = "combat"
        me.state.step = "declare_attackers"
        me.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        me.state.combat = CombatState()
        runner.attacking = None
        me._issue_attackers()
        before_second = authoritative_state_hash(me.state)
        self.assertFalse(multi.act("pilot:A", {"a": "attack", "atk": {}}).ok)
        self.assertEqual(before_second, authoritative_state_hash(me.state))
        self.assertTrue(multi.act("pilot:A", {"a": "attack", "atk": {runner.ref: "B"}}).ok)

    # ------------------------------------------------------------------
    # CR 508.1h — Determine & lock total attack cost; ignore post-lock changes
    # ------------------------------------------------------------------

    def test_b6w4_508_1h_locked_attack_cost_ignores_post_lock_source_change(self):
        session = self._combat_session(50801801, players=2)
        engine = session.engine
        attacker = self._creature(engine, "A", "Taxed Attacker", keywords=("Haste",))
        tax_source = self._creature(
            engine, "B", "Untapped Tithe",
            oracle_text=(
                "As long as this creature is untapped, creatures can't attack you or "
                "planeswalkers you control unless their controller pays {1} for each of those creatures."
            ),
        )
        land = self._colorless_land(engine, "A")
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        from quorune.rules import protected_attack_payments as owner
        real_pay = owner.pay_locked_declaration

        def mutate_after_lock(host, plan, response):
            # CR 508.1h: once locked, changing the tax source has no effect.
            tax_source.tapped = True
            self.assertEqual((("GENERIC", 1),), tuple((k, v) for k, v in plan.mana if v))
            return real_pay(host, plan, response)

        with patch.object(owner, "pay_locked_declaration", mutate_after_lock):
            result = session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "B"}, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(engine.state.cards[land.object_id].tapped)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertEqual({"GENERIC": 1}, receipt["requirements"])
        self.assertEqual({"C": 1}, receipt["payment"])

    # ------------------------------------------------------------------
    # CR 508.1i — Activate mana abilities before paying locked attack cost
    # ------------------------------------------------------------------

    def test_b6w4_508_1i_attack_mana_ability_timing_decline_and_sacrifice(self):
        # Nonvigilant attacker with {T}: Add {C}. taps at 508.1f and cannot self-fund.
        nonvig = self._combat_session(50801901, players=2)
        ne = nonvig.engine
        self_dork = self._creature(
            ne, "A", "Nonvig Dork", oracle_text="{T}: Add {C}.",
            keywords=("Haste",), activated_ability=_TAP_C,
        )
        self._permanent(
            ne, "B", "Tax Wall",
            "Creatures can't attack you unless their controller pays {1} for each creature they control that's attacking you.",
        )
        ne._issue_attackers()
        before = authoritative_state_hash(nonvig.state)
        self.assertFalse(nonvig.act("pilot:A", {"a": "attack", "atk": {self_dork.ref: "B"}, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(nonvig.state))

        # Vigilant attacker stays untapped at 508.1f and MAY fund its own tax at 508.1i.
        vig = self._combat_session(50801902, players=2)
        ve = vig.engine
        vig_dork = self._creature(
            ve, "A", "Vig Dork", oracle_text="{T}: Add {C}.",
            keywords=("Haste", "Vigilance"), activated_ability=_TAP_C,
        )
        self._permanent(
            ve, "B", "Tax Wall",
            "Creatures can't attack you unless their controller pays {1} for each creature they control that's attacking you.",
        )
        ve._issue_attackers()
        vig.initial_checkpoint = checkpoint_envelope(vig.state)

        # Declining mana abilities fails closed without spending or attacking.
        before_decline = authoritative_state_hash(vig.state)
        self.assertFalse(
            vig.act(
                "pilot:A",
                {"a": "attack", "atk": {vig_dork.ref: "B"}, "pay": "auto", "allow_mana_abilities": False},
            ).ok
        )
        self.assertEqual(before_decline, authoritative_state_hash(vig.state))

        paid = vig.act(
            "pilot:A",
            {
                "a": "attack", "atk": {vig_dork.ref: "B"}, "pay": "manual",
                "mana": [{"source": vig_dork.ref, "bundle": {"C": 1}}], "payment": {"C": 1},
            },
        )
        self.assertTrue(paid.ok, paid.summary)
        self.assertTrue(ve.state.cards[vig_dork.object_id].tapped)
        self.assertEqual({vig_dork.object_id: "B"}, ve.state.combat.attackers)
        self._assert_replay(vig)

    # ------------------------------------------------------------------
    # CR 508.1j — Pay all attack costs in any order; no partial payments
    # ------------------------------------------------------------------

    def test_b6w4_508_1j_attack_mana_life_order_and_no_partial_payment(self):
        for order in (["mana", "life"], ["life", "mana"]):
            with self.subTest(order=order):
                session = self._combat_session(50802001, players=4)
                engine = session.engine
                attacker = self._creature(engine, "A", "Order Payer", keywords=("Haste",))
                self._creature(
                    engine, "B", "Phyrexian Annex",
                    oracle_text=(
                        "Creatures can't attack you or planeswalkers you control unless "
                        "their controller pays {W/P} for each of those creatures."
                    ),
                )
                self._permanent(
                    engine, "B", "Prison",
                    "Creatures can't attack you unless their controller pays {1} for each creature they control that's attacking you.",
                )
                land = self._colorless_land(engine, "A")
                engine._issue_attackers()
                session.initial_checkpoint = checkpoint_envelope(session.state)
                costs = session.state.pending_decision.payload_by_actor["A"]["declaration_costs"]
                symbol, = [c["id"] for c in costs if c["kind"] == "phyrexian"]
                life_before = session.state.players["A"].life
                before = authoritative_state_hash(session.state)

                # Partial payment (omitting Phyrexian life/mana method) rolls back atomically.
                partial = session.act(
                    "pilot:A",
                    {"a": "attack", "atk": {attacker.ref: "B"}, "pay": "auto", "declaration_payment_order": order},
                )
                self.assertFalse(partial.ok, partial.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertFalse(engine.state.cards[land.object_id].tapped)
                self.assertEqual(life_before, session.state.players["A"].life)

                # Full payment succeeds in the requested order and replays.
                full = session.act(
                    "pilot:A",
                    {
                        "a": "attack", "atk": {attacker.ref: "B"}, "pay": "auto",
                        "phyrexian_payments": {symbol: "life"},
                        "declaration_payment_order": order,
                    },
                )
                self.assertTrue(full.ok, full.summary)
                self.assertEqual(life_before - 2, session.state.players["A"].life)
                self.assertTrue(engine.state.cards[land.object_id].tapped)
                receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
                self.assertEqual(order, receipt["declaration_payment_order"])
                self._assert_replay(session)

    # ------------------------------------------------------------------
    # CR 508.5a — Multiplayer per-attacker defending player determination
    # ------------------------------------------------------------------

    def test_b6w4_508_5a_multiplayer_per_attacker_defending_player_lookup(self):
        session = self._combat_session(50805101, players=4)
        engine = session.engine
        atk_b = self._creature(engine, "A", "To B", keywords=("Haste",))
        atk_c = self._creature(engine, "A", "To C Walker", keywords=("Haste",))
        atk_d = self._creature(engine, "A", "To D Battle", keywords=("Haste",))
        walker = self._permanent(
            engine, "C", "C Walker", "", type_line="Token Planeswalker — Jace", extra={"loyalty": "4"},
        )
        battle = self._permanent(
            engine,
            "A",
            "D Siege",
            "",
            type_line="Token Battle — Siege",
            extra={"defense": "4"},
            token_kwargs={"battle_protector": "D"},
        )

        engine._issue_attackers()
        res = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {atk_b.ref: "B", atk_c.ref: walker.ref, atk_d.ref: battle.ref},
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("B", engine._defending_player_for_attacker(atk_b.object_id, "B"))
        self.assertEqual("C", engine._defending_player_for_attacker(atk_c.object_id, walker.ref))
        self.assertEqual("D", engine._defending_player_for_attacker(atk_d.object_id, battle.ref))
        self.assertIsNone(engine._defending_player_for_attacker(atk_b.object_id, "C"))
        self.assertIsNone(engine._defending_player_for_attacker(atk_c.object_id, "B"))

    # ------------------------------------------------------------------
    # CR 509.1b — Blocking restrictions & cumulative evasion
    # ------------------------------------------------------------------

    def test_b6w4_509_1b_cr_example_flying_and_shadow_cumulative_evasion(self):
        session = self._combat_session(50901201, players=2, step="declare_blockers")
        engine = session.engine
        attacker = self._creature(engine, "A", "Sky Ghost", keywords=("Flying", "Shadow", "Haste"))
        flyer_only = self._creature(engine, "B", "Flyer Only", keywords=("Flying",))
        shadow_only = self._creature(engine, "B", "Shadow Only", keywords=("Shadow",))
        reach_only = self._creature(engine, "B", "Reach Only", keywords=("Reach",))
        both = self._creature(engine, "B", "Sky Ghost Blocker", keywords=("Flying", "Shadow"))

        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        for illegal in (flyer_only, shadow_only, reach_only):
            with self.subTest(blocker=illegal.ref):
                res = session.act("pilot:B", {"a": "block", "blocks": {illegal.ref: attacker.ref}})
                self.assertFalse(res.ok, res.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))

        legal = session.act("pilot:B", {"a": "block", "blocks": {both.ref: attacker.ref}})
        self.assertTrue(legal.ok, legal.summary)
        self.assertEqual({attacker.object_id: [both.object_id]}, session.state.combat.blockers)
        self._assert_replay(session)

    # ------------------------------------------------------------------
    # CR 509.1c — Blocking requirements + menace + optional cost
    # ------------------------------------------------------------------

    def test_b6w4_509_1c_cr_example_menace_plus_blocks_each_combat_and_costed_optional(self):
        session = self._combat_session(50901301, players=2, step="declare_blockers")
        engine = session.engine
        menacer = self._creature(engine, "A", "Menace Attacker", keywords=("Menace", "Haste"))
        req_blocker = self._creature(
            engine, "B", "Duty Guard", oracle_text="This creature blocks each combat if able.",
        )
        vanilla = self._creature(engine, "B", "Partner")
        engine.state.combat = CombatState(
            attackers={menacer.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        menacer.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        for illegal in ({}, {req_blocker.ref: menacer.ref}, {vanilla.ref: menacer.ref}):
            with self.subTest(illegal=illegal):
                res = session.act("pilot:B", {"a": "block", "blocks": illegal})
                self.assertFalse(res.ok, res.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))

        legal = session.act(
            "pilot:B", {"a": "block", "blocks": {req_blocker.ref: menacer.ref, vanilla.ref: menacer.ref}},
        )
        self.assertTrue(legal.ok, legal.summary)
        self.assertEqual(
            {req_blocker.object_id, vanilla.object_id},
            set(session.state.combat.blockers[menacer.object_id]),
        )
        self._assert_replay(session)

        # Costed blocker is NOT compelled to pay {1} to fulfill its requirement.
        costed = self._combat_session(50901302, players=2, step="declare_blockers")
        ce = costed.engine
        atk = self._creature(ce, "A", "Runner", keywords=("Haste",))
        self._creature(
            ce, "B", "Taxed Guard",
            oracle_text=(
                "This creature blocks each combat if able.\n"
                "This creature can't block unless you pay {1}."
            ),
        )
        land = self._colorless_land(ce, "B")
        ce.state.combat = CombatState(
            attackers={atk.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        atk.attacking = "B"
        ce._issue_next_blocker()
        pass_res = costed.act("pilot:B", {"a": "block", "blocks": {}})
        self.assertTrue(pass_res.ok, pass_res.summary)
        self.assertFalse(ce.state.cards[land.object_id].tapped)

    # ------------------------------------------------------------------
    # CR 509.1d — Determine & lock total block cost; ignore post-lock changes
    # ------------------------------------------------------------------

    def test_b6w4_509_1d_locked_block_cost_ignores_post_lock_attacker_change(self):
        session = self._combat_session(50901401, players=2, step="declare_blockers")
        engine = session.engine
        archangel = self._creature(
            engine, "A", "Attacking Taxer",
            oracle_text=(
                "As long as this creature is attacking, creatures can't block unless "
                "their controller pays {1} for each of those creatures."
            ),
            keywords=("Haste",),
        )
        blocker = self._creature(engine, "B", "Aura Taxed Blocker")
        self._attach_block_tax(engine, "A", blocker, cost="{1}")
        land_one = self._colorless_land(engine, "B")
        land_two = self._colorless_land(engine, "B")
        engine.state.combat = CombatState(
            attackers={archangel.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        archangel.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        from quorune.rules import protected_attack_payments as owner
        real_pay = owner.pay_locked_declaration

        def mutate_after_lock(host, plan, response):
            # CR 509.1d: post-lock change to the taxing attacker does not lower the locked total.
            archangel.attacking = None
            self.assertEqual(2, dict(plan.mana).get("GENERIC", 0))
            return real_pay(host, plan, response)

        with patch.object(owner, "pay_locked_declaration", mutate_after_lock):
            result = session.act("pilot:B", {"a": "block", "blocks": {blocker.ref: archangel.ref}, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(engine.state.cards[land_one.object_id].tapped)
        self.assertTrue(engine.state.cards[land_two.object_id].tapped)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.block")
        self.assertEqual({"GENERIC": 2}, receipt["requirements"])
        self.assertEqual({"C": 2}, receipt["payment"])

    # ------------------------------------------------------------------
    # CR 509.1e — Activate mana abilities before paying locked block cost
    # ------------------------------------------------------------------

    def test_b6w4_509_1e_block_mana_ability_decline_sacrifice_and_triggered_bonus(self):
        session = self._combat_session(50901501, players=2, step="declare_blockers")
        engine = session.engine
        attacker = self._creature(engine, "A", "Striker", keywords=("Haste",))
        sac_blocker = self._creature(
            engine, "B", "Sacrifice Blocker",
            oracle_text=(
                "This creature can't block unless you pay {1}.\n"
                "{T}, Sacrifice this creature: Add one mana of any type."
            ),
            keywords=("Haste",),
            activated_ability=_TAP_SAC_ANY,
        )
        survivor = self._creature(engine, "B", "Survivor")
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        before_decline = authoritative_state_hash(session.state)
        self.assertFalse(
            session.act(
                "pilot:B",
                {
                    "a": "block",
                    "blocks": {sac_blocker.ref: attacker.ref, survivor.ref: attacker.ref},
                    "pay": "auto",
                    "allow_mana_abilities": False,
                },
            ).ok
        )
        self.assertEqual(before_decline, authoritative_state_hash(session.state))

        paid = session.act(
            "pilot:B",
            {
                "a": "block",
                "blocks": {sac_blocker.ref: attacker.ref, survivor.ref: attacker.ref},
                "pay": "manual",
                "mana": [{"source": sac_blocker.ref, "bundle": {"W": 1}}],
                "payment": {"W": 1},
            },
        )
        self.assertTrue(paid.ok, paid.summary)
        self.assertNotIn(sac_blocker.object_id, engine.state.combat.blockers)
        self.assertEqual(attacker.object_id, engine.state.cards[survivor.object_id].blocking)
        self._assert_replay(session)

    # ------------------------------------------------------------------
    # CR 509.1f — Pay all block costs in any order; no partial payments
    # ------------------------------------------------------------------

    def test_b6w4_509_1f_block_mana_order_and_no_partial_payment(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                session = self._combat_session(50901601, players=2, step="declare_blockers")
                engine = session.engine
                attacker = self._creature(engine, "A", "Lead", keywords=("Haste",))
                b1 = self._creature(engine, "B", "Taxed One", oracle_text="This creature can't block unless you pay {1}.")
                b2 = self._creature(engine, "B", "Taxed Two", oracle_text="This creature can't block unless you pay {1}.")
                l1 = self._colorless_land(engine, "B")
                l2 = self._colorless_land(engine, "B")
                mana = [
                    {"source": l1.ref, "bundle": {"C": 1}},
                    {"source": l2.ref, "bundle": {"C": 1}},
                ]
                if reverse:
                    mana.reverse()
                engine.state.combat = CombatState(
                    attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"],
                )
                attacker.attacking = "B"
                engine._issue_next_blocker()
                session.initial_checkpoint = checkpoint_envelope(session.state)
                before = authoritative_state_hash(session.state)

                partial = session.act(
                    "pilot:B",
                    {
                        "a": "block", "blocks": {b1.ref: attacker.ref, b2.ref: attacker.ref},
                        "pay": "manual", "mana": mana[:1], "payment": {"C": 1},
                    },
                )
                self.assertFalse(partial.ok, partial.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertFalse(engine.state.combat.blockers)

                full = session.act(
                    "pilot:B",
                    {
                        "a": "block", "blocks": {b1.ref: attacker.ref, b2.ref: attacker.ref},
                        "pay": "manual", "mana": mana, "payment": {"C": 2},
                    },
                )
                self.assertTrue(full.ok, full.summary)
                self.assertEqual(mana, next(e.details for e in reversed(session.state.events) if e.code == "combat.block")["mana_sources"])
                self._assert_replay(session)


class RulesB6W4OptionalAttackCostTests(unittest.TestCase):
    """CR 508.1g/i and 509.1e — Optional as-attacks costs (Exert/Enlist) and triggered mana."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "b6w4_exert_enlist.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/exert-cards.json",
                ROOT / "tests/fixtures/enlist-cards.json",
                ROOT / "tests/fixtures/fixed-triggered-mana-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B6W4Optional",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    session = witnesses.BoundEffectProgramRuntimeTests.session
    add = witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = witnesses.BoundEffectProgramRuntimeTests.checkpoint
    replay = witnesses.BoundEffectProgramRuntimeTests.replay

    def _attacks(self, s):
        e = s.engine
        e.permissions.invalidate_current()
        e.state.pending_decision = None
        e.state.priority_player = None
        e.state.priority_passes = []
        e.state.started = True
        e.state.active_player = "A"
        e.state.phase = "combat"
        e.state.step = "declare_attackers"
        e.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        e._issue_attackers()
        self.assertEqual("combat.attackers", e.state.pending_decision.kind)

    def test_b6w4_508_1g_optional_exert_choose_decline_and_invalid_rollback(self):
        s = self.session(50801701)
        e = s.engine
        source = self.add(e, "Nef-Crop Entangler")
        source.acquired_control_turn_count = -1
        program = compile_best_available_card_program(
            self.db, self.db.lookup("Nef-Crop Entangler"),
            semantic_registry=e.semantics, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertTrue(
            bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")[
                "strict_capability_ready"
            ]
        )
        self._attacks(s)
        rows = s.packet("pilot:A", full=True)["decision"]["ctx"]["exert"]
        key = next(row for row in rows if row["value"] == source.ref)["options"][0]["value"]
        self.checkpoint(s)

        # Invalid exert option rolls back atomically.
        before = authoritative_state_hash(e.state)
        self.assertFalse(s.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}, "exert": {source.ref: ["bogus"]}}).ok)
        self.assertEqual(before, authoritative_state_hash(e.state))

        # Choosing exert taps, exerts, and queues the linked result.
        accepted = s.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}, "exert": {source.ref: [key]}})
        self.assertTrue(accepted.ok, accepted.summary)
        committed_source = e.state.cards[source.object_id]
        self.assertTrue(committed_source.tapped)
        self.assertEqual(["A"], committed_source.annotations.get("exert_next_untap_players"))
        self.assertEqual(1, len(e.state.stack))
        self.replay(s, load=True)

        # Declining exert is legal and leaves no exert annotation or trigger.
        declined = self.session(50801702)
        de = declined.engine
        d_src = self.add(de, "Nef-Crop Entangler")
        d_src.acquired_control_turn_count = -1
        self._attacks(declined)
        self.checkpoint(declined)
        ok = declined.act("pilot:A", {"action_id": "attack", "attackers": {d_src.ref: "B"}})
        self.assertTrue(ok.ok, ok.summary)
        self.assertTrue(d_src.tapped)
        self.assertFalse(d_src.annotations.get("exert_next_untap_players"))
        self.assertFalse(de.state.stack)

    def test_b6w4_508_1g_optional_enlist_choose_decline_and_invalid_rollback(self):
        s = self.session(50801703)
        e = s.engine
        source = self.add(e, "Benalish Faithbonder")
        body = self.add(e, "Generic Bound Body")
        source.acquired_control_turn_count = body.acquired_control_turn_count = -1
        program = compile_best_available_card_program(
            self.db, self.db.lookup("Benalish Faithbonder"),
            semantic_registry=e.semantics, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertTrue(
            bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")[
                "strict_capability_ready"
            ]
        )
        self._attacks(s)
        self.checkpoint(s)

        # Cannot enlist an attacking creature (itself or another attacker).
        before = authoritative_state_hash(e.state)
        self.assertFalse(
            s.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B", body.ref: "B"}, "enlist": {source.ref: body.ref}}).ok
        )
        self.assertEqual(before, authoritative_state_hash(e.state))

        # Paying optional enlist taps donor and queues reflexive growth.
        paid = s.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}, "enlist": {source.ref: body.ref}})
        self.assertTrue(paid.ok, paid.summary)
        self.assertTrue(e.state.cards[body.object_id].tapped)
        self.assertEqual(1, len(e.state.stack))
        self.replay(s, load=True)

        # Declining enlist leaves donor untapped with no trigger.
        declined = self.session(50801704)
        de = declined.engine
        ds = self.add(de, "Benalish Faithbonder")
        db = self.add(de, "Generic Bound Body")
        ds.acquired_control_turn_count = db.acquired_control_turn_count = -1
        self._attacks(declined)
        self.checkpoint(declined)
        ok = declined.act("pilot:A", {"action_id": "attack", "attackers": {ds.ref: "B"}})
        self.assertTrue(ok.ok, ok.summary)
        self.assertFalse(db.tapped)
        self.assertFalse(de.state.stack)

    @staticmethod
    def _attach(session, aura, host_card):
        from quorune.attachments import attach_objects

        attach_objects(
            session.state.cards,
            aura,
            host_card,
            source_timestamp=aura.zone_timestamp,
            players=session.state.players,
        )

    @staticmethod
    def _tax_token(engine, seat: str, name: str, oracle_text: str, *, type_line: str = "Token Enchantment", keywords: tuple[str, ...] = ()):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": type_line,
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(name, oracle_text),
                **({"power": "2", "toughness": "2"} if "Creature" in type_line else {}),
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_b6w4_508_1i_triggered_mana_funds_locked_attack_tax_without_stack(self):
        s = self.session(50801903)
        e = s.engine
        raider = self._tax_token(e, "A", "Raider", "", type_line="Token Creature — Test", keywords=("Haste",))
        self._tax_token(
            e, "B", "Tax Two",
            "Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.",
        )
        island = self.add(e, "Island", seat="A")
        aura = self.add(e, "Wild Growth", seat="B")
        self._attach(s, aura, island)
        program = compile_best_available_card_program(
            self.db, self.db.lookup("Wild Growth"),
            semantic_registry=e.semantics, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertTrue(
            bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")[
                "strict_capability_ready"
            ]
        )
        self._attacks(s)
        self.checkpoint(s)
        res = s.act("pilot:A", {"action_id": "attack", "attackers": {raider.ref: "B"}, "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual([], e.state.stack)
        self.assertTrue(e.state.cards[island.object_id].tapped)
        self.assertTrue(any(ev.code == "mana.triggered" for ev in e.state.events))
        self.replay(s, load=True)

    def test_b6w4_509_1e_triggered_mana_funds_locked_block_tax_without_stack(self):
        s = self.session(50901502)
        e = s.engine
        e.permissions.invalidate_current()
        e.state.pending_decision = None
        e.state.priority_player = None
        e.state.priority_passes = []
        e.state.started = True
        e.state.active_player = "A"
        e.state.phase = "combat"
        e.state.step = "declare_blockers"
        e.state.phase_index = TURN_STEPS.index(("combat", "declare_blockers"))
        atk = self._tax_token(
            e, "A", "Tax Attacker",
            "As long as this creature is attacking, creatures can't block unless their controller pays {2} for each of those creatures.",
            type_line="Token Creature — Test",
            keywords=("Haste",),
        )
        blk = self._tax_token(e, "B", "Blocker", "", type_line="Token Creature — Test")
        island = self.add(e, "Island", seat="B")
        aura = self.add(e, "Wild Growth", seat="A")
        self._attach(s, aura, island)
        program = compile_best_available_card_program(
            self.db, self.db.lookup("Wild Growth"),
            semantic_registry=e.semantics, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertTrue(
            bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")[
                "strict_capability_ready"
            ]
        )
        e.state.combat = CombatState(
            attackers={atk.object_id: "B"}, attackers_declared=True, defending_players=["B"],
        )
        atk.attacking = "B"
        e._issue_next_blocker()
        self.checkpoint(s)
        res = s.act("pilot:B", {"action_id": "block", "blocks": {blk.ref: atk.ref}, "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual([], e.state.stack)
        self.assertTrue(e.state.cards[island.object_id].tapped)
        self.assertTrue(any(ev.code == "mana.triggered" for ev in e.state.events))
        self.replay(s, load=True)
