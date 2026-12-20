from __future__ import annotations

"""Live end-to-end B6-w6 tests wiring CR 508.1j, 509.1f, and 508.5a into CommanderEngine."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
import test_bound_effect_programs as witnesses
from quorune import engine as engine_module
from quorune.rules import engine_attack_offers as attack_offers_module
from quorune.abilities import parse_activated_abilities
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.declaration_restrictions import AttackerDefendingPlayerBinding
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.fixed_mana_abilities import fixed_mana_modes_from_effect
from quorune.life_state import pay_life_cost
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules import protected_attack_payments as payment_owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.protected_attack_payments import (
    LockedDeclarationPayment,
    _declaration_payment_order,
    pay_locked_declaration,
)
from scripts.build_test_database import build_fixture_database


def _tap_colorless_ability() -> dict:
    ability = parse_activated_abilities(
        card_name="Fixture Colorless Source",
        oracle_text="{T}: Add {C}.",
    )[0]
    modes = fixed_mana_modes_from_effect(ability.effect_text)
    assert modes is not None
    return replace(ability, fixed_mana_outputs=modes).to_dict()


_TAP_C = _tap_colorless_ability()


class RulesB6W6AttackOrderingLiveTests(unittest.TestCase):
    """Live CR 508.1j ordering across enlist, exert, mana, life, and custom non-mana costs."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "b6w6_enlist_exert.sqlite3"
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
            "B6W6Optional",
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

    def _compile(self, engine, name: str):
        program = compile_best_available_card_program(
            self.db,
            self.db.lookup(name),
            semantic_registry=engine.semantics,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertTrue(
            bind_card_program_runtime(
                program, capability_registry=self.registry, profile="commander_review"
            )["strict_capability_ready"]
        )
        return program

    def _tax_permanent(self, engine, seat: str, name: str, oracle_text: str):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Enchantment",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(name, oracle_text),
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def _colorless_land(self, engine, seat: str, name: str = "Ghost Town"):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Land",
                "oracle_text": "{T}: Add {C}.",
                "activated_abilities": [_TAP_C],
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def _setup_full_attack(
        self,
        seed: int,
        *,
        with_mana_tax: bool = True,
        with_phyrexian_tax: bool = True,
        donor_is_mana_source: bool = False,
    ):
        session = self.session(seed)
        engine = session.engine
        enlist_src = self.add(engine, "Benalish Faithbonder")
        exert_src = self.add(engine, "Nef-Crop Entangler")
        if donor_is_mana_source:
            ref = engine.create_token(
                "A",
                name="Mana Donor",
                characteristics={
                    "type_line": "Token Creature — Elf Druid",
                    "oracle_text": "{T}: Add {C}.",
                    "power": "1",
                    "toughness": "1",
                    "activated_abilities": [_TAP_C],
                },
            )[0]
            donor = engine._resolve_object("A", ref, zones={"battlefield"})
        else:
            donor = self.add(engine, "Generic Bound Body")
        enlist_src.acquired_control_turn_count = -1
        exert_src.acquired_control_turn_count = -1
        donor.acquired_control_turn_count = -1
        self._compile(engine, "Benalish Faithbonder")
        self._compile(engine, "Nef-Crop Entangler")

        if with_mana_tax:
            self._tax_permanent(
                engine,
                "B",
                "Ghostly Prison",
                "Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.",
            )
        if with_phyrexian_tax:
            self._tax_permanent(
                engine,
                "B",
                "Norn Annex",
                "Creatures can't attack you or planeswalkers you control unless their controller pays {W/P} for each of those creatures.",
            )
        lands = []
        if with_mana_tax:
            # 2 attackers * {2} = {4} mana due.
            lands = [self._colorless_land(engine, "A", f"Source {i}") for i in range(4)]

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine._issue_attackers()
        self.assertEqual("combat.attackers", engine.state.pending_decision.kind)

        ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
        payload = engine.state.pending_decision.payload_by_actor["A"]
        exert_key = next(row for row in ctx["exert"] if row["value"] == exert_src.ref)["options"][0]["value"]
        selected_refs = {enlist_src.ref, exert_src.ref}
        phy_ids = [
            row["id"] for row in payload["declaration_costs"]
            if row["kind"] == "phyrexian" and row["variable"] in selected_refs
        ]
        if with_phyrexian_tax:
            self.assertEqual(2, len(phy_ids), payload["declaration_costs"])
        phy_payments = {cid: "life" for cid in phy_ids}
        self.checkpoint(session)

        command = {
            "action_id": "attack",
            "attackers": {enlist_src.ref: "B", exert_src.ref: "B"},
            "enlist": {enlist_src.ref: donor.ref},
            "exert": {exert_src.ref: [exert_key]},
            "pay": "auto",
            **({"phyrexian_payments": phy_payments} if phy_ids else {}),
        }
        return session, enlist_src, exert_src, donor, lands, phy_ids, command

    def test_b6w6_508_1j_attack_default_order_omits_receipt_field_and_replays(self):
        session, enlist_src, exert_src, donor, lands, phy_ids, command = self._setup_full_attack(50806001)
        engine = session.engine
        life_before = engine.state.players["A"].life
        trace: list[str] = []

        real_enlist = attack_offers_module.commit_enlist_costs
        real_exert = attack_offers_module.commit_exert_costs
        real_spend = engine._apply_mana_spend
        real_life = payment_owner.pay_life_cost

        def spy_enlist(*args, **kwargs):
            trace.append("enlist")
            return real_enlist(*args, **kwargs)

        def spy_exert(*args, **kwargs):
            trace.append("exert")
            return real_exert(*args, **kwargs)

        def spy_spend(*args, **kwargs):
            trace.append("mana")
            return real_spend(*args, **kwargs)

        def spy_life(*args, **kwargs):
            trace.append("life")
            return real_life(*args, **kwargs)

        with (
            patch.object(attack_offers_module, "commit_enlist_costs", spy_enlist),
            patch.object(attack_offers_module, "commit_exert_costs", spy_exert),
            patch.object(engine, "_apply_mana_spend", spy_spend),
            patch.object(payment_owner, "pay_life_cost", spy_life),
        ):
            res = session.act("pilot:A", command)

        self.assertTrue(res.ok, res.summary)
        self.assertEqual(["enlist", "exert", "mana", "life"], trace)
        self.assertTrue(engine.state.cards[donor.object_id].tapped)
        self.assertEqual(["A"], engine.state.cards[exert_src.object_id].annotations.get("exert_next_untap_players"))
        self.assertTrue(all(engine.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual(life_before - 2 * len(phy_ids), engine.state.players["A"].life)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertNotIn("declaration_payment_order", receipt)
        self.assertEqual({"C": 4}, receipt["payment"])
        self.assertEqual(2 * len(phy_ids), receipt["life_payment"])
        self.replay(session, load=True)

    def test_b6w6_508_1j_attack_explicit_adjacent_and_split_orders_execute_in_order_and_replay(self):
        orders = [
            ["exert", "enlist", "life", "mana"],
            ["life", "enlist", "mana", "exert"],
            ["enlist", "mana", "exert", "life"],
        ]
        for idx, order in enumerate(orders):
            with self.subTest(order=order):
                session, _enlist_src, exert_src, donor, lands, phy_ids, command = self._setup_full_attack(
                    50806010 + idx
                )
                engine = session.engine
                life_before = engine.state.players["A"].life
                trace: list[str] = []

                real_enlist = attack_offers_module.commit_enlist_costs
                real_exert = attack_offers_module.commit_exert_costs
                real_spend = engine._apply_mana_spend
                real_life = payment_owner.pay_life_cost

                def spy_enlist(*args, **kwargs):
                    trace.append("enlist")
                    return real_enlist(*args, **kwargs)

                def spy_exert(*args, **kwargs):
                    trace.append("exert")
                    return real_exert(*args, **kwargs)

                def spy_spend(*args, **kwargs):
                    trace.append("mana")
                    return real_spend(*args, **kwargs)

                def spy_life(*args, **kwargs):
                    trace.append("life")
                    return real_life(*args, **kwargs)

                with (
                    patch.object(attack_offers_module, "commit_enlist_costs", spy_enlist),
                    patch.object(attack_offers_module, "commit_exert_costs", spy_exert),
                    patch.object(engine, "_apply_mana_spend", spy_spend),
                    patch.object(payment_owner, "pay_life_cost", spy_life),
                ):
                    res = session.act("pilot:A", {**command, "declaration_payment_order": order})

                self.assertTrue(res.ok, res.summary)
                self.assertEqual(order, trace)
                self.assertTrue(engine.state.cards[donor.object_id].tapped)
                self.assertEqual(
                    ["A"], engine.state.cards[exert_src.object_id].annotations.get("exert_next_untap_players")
                )
                self.assertTrue(all(engine.state.cards[land.object_id].tapped for land in lands))
                self.assertEqual(life_before - 2 * len(phy_ids), engine.state.players["A"].life)
                receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
                self.assertEqual(order, receipt["declaration_payment_order"])
                self.assertEqual({"C": 4}, receipt["payment"])
                self.assertEqual(2 * len(phy_ids), receipt["life_payment"])
                self.replay(session, load=True)

    def test_b6w6_508_1j_attack_nonmana_only_order_and_rejections(self):
        session, _enlist_src, exert_src, donor, _lands, _phy_ids, command = self._setup_full_attack(
            50806020, with_mana_tax=False, with_phyrexian_tax=False
        )
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        for bad in (
            ["enlist"],
            ["enlist", "exert", "mana"],
            ["exert", "exert"],
            ["enlist", "custom:x"],
            "exert",
        ):
            with self.subTest(bad=bad):
                res = session.act("pilot:A", {**command, "declaration_payment_order": bad})
                self.assertFalse(res.ok, res.summary)
                self.assertEqual(before, authoritative_state_hash(engine.state))

        trace: list[str] = []
        real_enlist = attack_offers_module.commit_enlist_costs
        real_exert = attack_offers_module.commit_exert_costs

        with (
            patch.object(
                attack_offers_module, "commit_enlist_costs",
                lambda *a, **kw: (trace.append("enlist"), real_enlist(*a, **kw))[1],
            ),
            patch.object(
                attack_offers_module, "commit_exert_costs",
                lambda *a, **kw: (trace.append("exert"), real_exert(*a, **kw))[1],
            ),
        ):
            res = session.act("pilot:A", {**command, "declaration_payment_order": ["exert", "enlist"]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(["exert", "enlist"], trace)
        self.assertTrue(engine.state.cards[donor.object_id].tapped)
        self.assertEqual(["A"], engine.state.cards[exert_src.object_id].annotations.get("exert_next_untap_players"))
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.attack")
        self.assertEqual(["exert", "enlist"], receipt["declaration_payment_order"])
        self.replay(session, load=True)

    def test_b6w6_508_1j_attack_late_failures_roll_back_state_and_triggers_atomically(self):
        # Case 1: split order ["life", "enlist", "mana", "exert"] fails on final exert step.
        session, _enlist_src, exert_src, donor, lands, _phy_ids, command = self._setup_full_attack(50806031)
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        life_before = engine.state.players["A"].life
        with patch.object(attack_offers_module, "commit_exert_costs", side_effect=GameRuleError("exert failed late")):
            res = session.act(
                "pilot:A", {**command, "declaration_payment_order": ["life", "enlist", "mana", "exert"]}
            )
        self.assertFalse(res.ok, res.summary)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(life_before, engine.state.players["A"].life)
        self.assertFalse(engine.state.cards[donor.object_id].tapped)
        self.assertFalse(any(engine.state.cards[land.object_id].tapped for land in lands))
        self.assertFalse(engine.state.cards[exert_src.object_id].annotations.get("exert_next_untap_players"))
        self.assertEqual([], engine.state.stack)

        # Case 2: direct _execute_declaration_payment_steps rollback also preserves caller trigger_batch.
        costs, gaps = engine._attack_declaration_costs("A", command["attackers"])
        self.assertFalse(gaps)
        locked = LockedDeclarationPayment.capture("A", costs, command["attackers"], command)
        external_triggers: list = []
        with self.assertRaises(GameRuleError):
            engine._execute_declaration_payment_steps(
                locked=locked,
                response={**command, "declaration_payment_order": ["custom:first", "exert", "mana", "life", "custom:fail"]},
                exert=engine_module.prepare_exert_costs(
                    engine,
                    "A",
                    [(engine.state.cards[exert_src.object_id], {"defending_player": "B"})],
                    command["exert"],
                ),
                trigger_batch=external_triggers,
                nonmana_steps={
                    "custom:first": lambda: pay_life_cost(engine, "A", 1),
                    "custom:fail": lambda: (_ for _ in ()).throw(GameRuleError("custom failed")),
                },
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual([], external_triggers)
        self.assertEqual(life_before, engine.state.players["A"].life)

    def test_b6w6_508_1j_mana_first_tapping_enlist_donor_rolls_back(self):
        session, enlist_src, exert_src, donor, _lands, _phy_ids, command = self._setup_full_attack(
            50806041, with_phyrexian_tax=False, donor_is_mana_source=True
        )
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        # In manual mana-first order, tapping the donor for {C} makes it ineligible for enlist.
        bad = {
            **command,
            "pay": "manual",
            "mana": [{"source": donor.ref, "bundle": {"C": 1}}],
            "declaration_payment_order": ["mana", "enlist", "exert"],
        }
        res = session.act("pilot:A", bad)
        self.assertFalse(res.ok, res.summary)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.cards[donor.object_id].tapped)
        self.assertFalse(engine.state.cards[enlist_src.object_id].tapped)
        self.assertFalse(engine.state.cards[exert_src.object_id].tapped)

    def test_b6w6_protected_attack_payments_delegates_order_validation(self):
        self.assertEqual(("mana", "life"), _declaration_payment_order({}, mana=True, life=2))
        self.assertEqual(
            ("life", "mana"),
            _declaration_payment_order({"declaration_payment_order": ["life", "mana"]}, mana=True, life=2),
        )
        for bad in (
            ["mana"],
            ["life", "life"],
            ["mana", "enlist"],
            ["mana", ""],
            "life",
            None,
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(GameRuleError):
                    _declaration_payment_order({"declaration_payment_order": bad}, mana=True, life=2)


class RulesB6W6BlockAndDefenderLiveTests(unittest.TestCase):
    """Live CR 509.1f blocker payment ordering and CR 508.5a defending-player resolution."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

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
    def _permanent(engine, seat: str, name: str, *, type_line: str, extra: dict, token_kwargs: dict | None = None):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={"type_line": type_line, **extra},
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
            path = Path(directory) / "b6w6_replay"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_b6w6_509_1f_block_order_custom_nonmana_rollback_and_replay(self):
        session = self._combat_session(50906001, players=2, step="declare_blockers")
        engine = session.engine
        attacker = self._creature(engine, "A", "Striker", keywords=("Haste",))
        blocker = self._creature(
            engine, "B", "Taxed Guard", oracle_text="This creature can't block unless you pay {1}."
        )
        land = self._colorless_land(engine, "B")
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"]
        )
        attacker.attacking = "B"
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        before = authoritative_state_hash(engine.state)
        for bad in ([], ["mana", "life"], ["mana", "enlist"], ["mana", "mana"], "mana"):
            with self.subTest(bad=bad):
                res = session.act(
                    "pilot:B",
                    {"a": "block", "blocks": {blocker.ref: attacker.ref}, "declaration_payment_order": bad},
                )
                self.assertFalse(res.ok, res.summary)
                self.assertEqual(before, authoritative_state_hash(engine.state))

        # Custom non-mana + mana step ordering and atomic rollback via _execute_declaration_payment_steps.
        _problem, costs, unresolved, _ = engine._block_declaration_components("B")
        self.assertFalse(unresolved)
        locked = LockedDeclarationPayment.capture("B", costs, {blocker.ref: attacker.ref}, {})
        life_before = engine.state.players["B"].life
        trace: list[str] = []

        with self.assertRaises(GameRuleError):
            engine._execute_declaration_payment_steps(
                locked=locked,
                response={"pay": "auto", "declaration_payment_order": ["custom:discard", "mana"]},
                nonmana_steps={
                    "custom:discard": lambda: (trace.append("custom:discard"), pay_life_cost(engine, "B", 1))[1],
                    # Force failure on mana step after custom non-mana step ran.
                    "extra": lambda: None,
                },
            )
        self.assertEqual([], trace)
        self.assertEqual(before, authoritative_state_hash(engine.state))

        with patch.object(engine, "_apply_mana_spend", side_effect=GameRuleError("mana debit denied")):
            with self.assertRaises(GameRuleError):
                engine._execute_declaration_payment_steps(
                    locked=locked,
                    response={"pay": "auto", "declaration_payment_order": ["custom:discard", "mana"]},
                    nonmana_steps={
                        "custom:discard": lambda: (trace.append("custom:discard"), pay_life_cost(engine, "B", 1))[1],
                    },
                )
        self.assertEqual(["custom:discard"], trace)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(life_before, engine.state.players["B"].life)
        self.assertFalse(engine.state.cards[land.object_id].tapped)

        # Success path through live session action with explicit declaration_payment_order and full replay.
        ok = session.act(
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
        self.assertTrue(ok.ok, ok.summary)
        receipt = next(e.details for e in reversed(session.state.events) if e.code == "combat.block")
        self.assertEqual(["mana"], receipt["declaration_payment_order"])
        self._assert_replay(session)

    def test_b6w6_509_1f_pay_locked_declaration_rejects_duplicate_step_and_malformed_nonmana(self):
        session = self._combat_session(50906002, players=2, step="declare_blockers")
        engine = session.engine
        attacker = self._creature(engine, "A", "Striker", keywords=("Haste",))
        blocker = self._creature(
            engine, "B", "Taxed Guard", oracle_text="This creature can't block unless you pay {1}."
        )
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True, defending_players=["B"]
        )
        attacker.attacking = "B"
        _problem, costs, _unresolved, _ = engine._block_declaration_components("B")
        locked = LockedDeclarationPayment.capture("B", costs, {blocker.ref: attacker.ref}, {})
        with self.assertRaises(GameRuleError):
            engine._execute_declaration_payment_steps(
                locked=locked,
                response={},
                nonmana_steps={"mana": lambda: None},
            )
        with self.assertRaises(GameRuleError):
            engine._execute_declaration_payment_steps(
                locked=locked,
                response={},
                nonmana_steps={"custom:bad": "not-callable"},  # type: ignore[dict-item]
            )
        with self.assertRaises(GameRuleError):
            pay_locked_declaration(engine, locked, {"declaration_payment_order": ["mana", "mana"]})

    def test_b6w6_508_5a_engine_defending_player_binding_and_choice_multiplayer(self):
        session = self._combat_session(50805601, players=4)
        engine = session.engine
        atk_b = self._creature(engine, "A", "To B", keywords=("Haste",))
        atk_c = self._creature(engine, "A", "To C Walker", keywords=("Haste",))
        atk_d = self._creature(engine, "A", "To D Battle", keywords=("Haste",))
        walker = self._permanent(
            engine, "C", "C Walker", type_line="Token Planeswalker — Jace", extra={"loyalty": "4"}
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

        res = session.act(
            "pilot:A",
            {"a": "attack", "atk": {atk_b.ref: "B", atk_c.ref: walker.ref, atk_d.ref: battle.ref}},
        )
        self.assertTrue(res.ok, res.summary)

        # _attacked_defending_players routes through _resolve_attacker_defending_players in APNAP order.
        self.assertEqual(["B", "C", "D"], engine._attacked_defending_players())
        self.assertEqual(
            {
                AttackerDefendingPlayerBinding(atk_b.object_id, "B", "B"),
                AttackerDefendingPlayerBinding(atk_c.object_id, walker.ref, "C"),
                AttackerDefendingPlayerBinding(atk_d.object_id, battle.ref, "D"),
            },
            set(engine._resolve_attacker_defending_players()),
        )

        # Single-attacker subset resolves deterministically; illegal override fails closed.
        self.assertEqual(
            "C",
            engine._choose_defending_player_for_effect("A", attacker_ids=[atk_c.object_id]),
        )
        with self.assertRaises(GameRuleError):
            engine._choose_defending_player_for_effect(
                "A", attacker_ids=[atk_c.object_id], chosen_defender="D"
            )

        # Multi-defender subset demands explicit controller choice among legal candidates.
        with self.assertRaises(GameRuleError):
            engine._choose_defending_player_for_effect("A", attacker_ids=[atk_b.object_id, atk_d.object_id])
        with self.assertRaises(GameRuleError):
            engine._choose_defending_player_for_effect(
                "A", attacker_ids=[atk_b.object_id, atk_d.object_id], chosen_defender="C"
            )
        self.assertEqual(
            "D",
            engine._choose_defending_player_for_effect(
                "A", attacker_ids=[atk_b.object_id, atk_d.object_id], chosen_defender="D"
            ),
        )
        # Unknown controller fails closed.
        with self.assertRaises(GameRuleError):
            engine._choose_defending_player_for_effect("Z", attacker_ids=[atk_b.object_id])

        # Removed attacker preserves sealed defending player binding (CR 508.5 / 508.5a).
        del engine.state.combat.attackers[atk_d.object_id]
        self.assertEqual(["B", "C"], engine._attacked_defending_players())
        self.assertEqual(
            "D",
            engine._choose_defending_player_for_effect("A", attacker_ids=[atk_d.object_id]),
        )
        engine.state.combat.attackers[atk_d.object_id] = battle.ref
        self._assert_replay(session)
