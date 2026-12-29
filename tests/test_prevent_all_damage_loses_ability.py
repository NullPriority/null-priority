"""Focused tests for neutral static self-prevention removable until EOT."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
import unittest

from quorune.ability_fragments import ability_fragment_from_dict
from quorune.compiler.prevent_all_damage_loses_ability_templates import (
    prevent_all_damage_loses_ability_binding,
    prevent_all_damage_loses_ability_effect_template,
    prevent_all_damage_loses_ability_pair_binding,
    prevent_all_damage_loses_ability_static_line,
    prevent_all_damage_loses_ability_template,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, PlayerState
from quorune.rules import prevent_all_damage_loses_ability as owner


STATIC_LINE = "Prevent all damage that would be dealt to this creature."
ACTIVATED_BODY = (
    'Until end of turn, this creature loses "Prevent all damage that would be dealt to this creature." '
    "Any player may activate this ability."
)
ACTIVATED_BODY_SMART = (
    "Until end of turn, this creature loses \u201cPrevent all damage that would be dealt to this creature.\u201d "
    "Any player may activate this ability."
)
ACTIVATED_LINE_2 = "{2}: " + ACTIVATED_BODY
ACTIVATED_LINE_3 = "{3}: " + ACTIVATED_BODY
PAIR_TEXT_2 = f"{STATIC_LINE}\n{ACTIVATED_LINE_2}"
PAIR_TEXT_3 = f"{STATIC_LINE}\n{ACTIVATED_LINE_3}"
PRIVACY_SENTINEL = "UNRELATED_HIDDEN_SENTINEL_7D4A"


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner_seat: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature",
    phased_out: bool = False,
    with_static_prevention: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"fixture:{object_id}",
        printed_name=f"Constructed {object_id}",
        owner=owner_seat,
        controller=controller or owner_seat,
        zone=zone,
        phased_out=phased_out,
    )
    card.annotations["fixture_type_line"] = type_line
    card.annotations["fixture_fragments"] = (
        [owner.static_self_prevention_component_spec()]
        if with_static_prevention
        else []
    )
    return card


class _FixtureHost:
    def __init__(
        self,
        cards: dict[str, CardInstance],
        active_seats: tuple[str, ...] = ("A", "B", "C", "D"),
    ) -> None:
        self.active_seats = active_seats
        players = {
            seat: PlayerState(seat=seat, name=f"Player {seat}")
            for seat in active_seats
        }
        self.state = SimpleNamespace(
            players=players,
            cards=cards,
            continuous_effects=[],
            timestamp_sequence=0,
            turn_count=1,
            phase_index=3,
        )
        self.logs: list[dict[str, object]] = []
        self._ref_seq = 0

    def _next_ref(self, prefix: str = "OBJ") -> str:
        self._ref_seq += 1
        return f"{prefix}{self._ref_seq}"

    def _next_zone_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str] | None = None,
    ) -> CardInstance:
        for card in self.state.cards.values():
            if card.ref == ref:
                if zones is not None and card.zone not in zones:
                    raise GameRuleError(
                        f"{ref} is not in allowed zones {sorted(zones)}"
                    )
                return card
        raise GameRuleError(f"Unknown object {ref}")

    def _effective_card_data(
        self,
        card: CardInstance,
        *,
        ignore_face_down: bool = False,
    ) -> dict[str, object]:
        fragments = list(card.annotations.get("fixture_fragments") or [])
        if self.state.continuous_effects is not None:
            for eff in self.state.continuous_effects:
                locked = getattr(eff, "locked_objects", ())
                if locked:
                    matches = any(
                        getattr(item, "object_id", None) == card.object_id
                        for item in locked
                    )
                else:
                    matches = card.object_id in getattr(eff, "target_ids", ())
                if not matches:
                    continue
                for op in eff.operations:
                    if op.op == "remove_ability_fragment":
                        removed = ability_fragment_from_dict(op.value)
                        fragments = [f for f in fragments if f != removed]
        return {
            "name": card.printed_name,
            "type_line": str(
                card.annotations.get("fixture_type_line") or "Creature"
            ),
            "ability_fragments": tuple(fragments),
        }

    def _log(
        self,
        actor,
        code,
        summary,
        details=None,
        *,
        importance=1,
        changed_objects=(),
        changed_players=(),
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
                "importance": importance,
                "changed_objects": list(changed_objects),
                "changed_players": list(changed_players),
            }
        )

    def advance_to_next_turn(self) -> None:
        self.state.continuous_effects.clear()
        self.state.turn_count += 1

    def snapshot_hash(self) -> str:
        payload = {
            "turn_count": self.state.turn_count,
            "timestamp_sequence": self.state.timestamp_sequence,
            "cards": {
                oid: {
                    "zone": c.zone,
                    "controller": c.controller,
                    "phased_out": c.phased_out,
                    "fragments": [
                        f.semantic_key
                        for f in (c.annotations.get("fixture_fragments") or [])
                    ],
                }
                for oid, c in sorted(self.state.cards.items())
            },
            "effects": [
                {
                    "targets": sorted(
                        getattr(item, "object_id", "")
                        for item in getattr(eff, "locked_objects", ())
                    ),
                    "ops": [
                        (op.op, op.value) for op in eff.operations
                    ],
                }
                for eff in self.state.continuous_effects
            ],
        }
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            default=lambda value: dict(value) if hasattr(value, "items") else str(value),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class PreventAllDamageLosesAbilityCompilerTests(unittest.TestCase):
    def test_positive_variants_and_generic_cost_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        expected_effect = owner.remove_self_prevention_effect()
        for text in (ACTIVATED_BODY, ACTIVATED_BODY_SMART):
            compiled = prevent_all_damage_loses_ability_effect_template(
                text, source_is_permanent=True
            )
            self.assertIsNotNone(compiled)
            template_id, effects, schema, mechanics = compiled
            self.assertEqual(template_id, owner.TEMPLATE)
            self.assertEqual(effects, (expected_effect,))
            self.assertIsNone(schema)
            self.assertEqual(mechanics, owner.CORE_MECHANICS)
            self.assertEqual(
                prevent_all_damage_loses_ability_template(text), compiled
            )

        static_parsed = prevent_all_damage_loses_ability_static_line(STATIC_LINE)
        self.assertIsNotNone(static_parsed)
        self.assertEqual(static_parsed["capabilities"], (owner.PREVENTION_CAPABILITY,))

        for line, expected_cost in (
            (ACTIVATED_LINE_2, 2),
            (ACTIVATED_LINE_3, 3),
            ("{0}: " + ACTIVATED_BODY, 0),
            ("{10}: " + ACTIVATED_BODY_SMART, 10),
        ):
            binding = prevent_all_damage_loses_ability_binding(line)
            self.assertIsNotNone(binding)
            self.assertEqual(binding["generic_mana_cost"], expected_cost)
            self.assertEqual(binding["cost_text"], f"{{{expected_cost}}}")
            self.assertTrue(binding["any_player_may_activate"])
            self.assertEqual(binding["duration"], "until_end_of_turn")
            self.assertEqual(binding["capabilities"], owner.DEPENDENCIES)

        for pair_text, expected_cost in ((PAIR_TEXT_2, 2), (PAIR_TEXT_3, 3)):
            pair = prevent_all_damage_loses_ability_pair_binding(pair_text)
            self.assertIsNotNone(pair)
            self.assertEqual(pair["generic_mana_cost"], expected_cost)
            self.assertTrue(pair["any_player_may_activate"])
            self.assertEqual(pair["capabilities"], owner.DEPENDENCIES)

    def test_negative_wordings_fail_closed_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        bad_bodies = (
            "",
            'This creature loses "Prevent all damage that would be dealt to this creature." Any player may activate this ability.',
            'Until your next turn, this creature loses "Prevent all damage that would be dealt to this creature." Any player may activate this ability.',
            'Until end of turn, this creature loses "Prevent all combat damage that would be dealt to this creature." Any player may activate this ability.',
            'Until end of turn, target creature loses "Prevent all damage that would be dealt to this creature." Any player may activate this ability.',
            'Until end of turn, this creature loses "Prevent all damage that would be dealt to this creature."',
            'Until end of turn, this creature loses "Prevent all damage that would be dealt to this creature." Any player may activate this ability. Draw a card.',
        )
        for text in bad_bodies:
            self.assertIsNone(
                prevent_all_damage_loses_ability_effect_template(text)
            )
        self.assertIsNone(
            prevent_all_damage_loses_ability_effect_template(
                ACTIVATED_BODY, source_is_permanent=False
            )
        )
        self.assertIsNone(
            prevent_all_damage_loses_ability_effect_template(None)  # type: ignore[arg-type]
        )
        self.assertIsNone(
            prevent_all_damage_loses_ability_binding("{W}: " + ACTIVATED_BODY)
        )
        self.assertIsNone(
            prevent_all_damage_loses_ability_binding("{T}: " + ACTIVATED_BODY)
        )
        self.assertIsNone(
            prevent_all_damage_loses_ability_binding("{2}{W}: " + ACTIVATED_BODY)
        )
        self.assertIsNone(
            prevent_all_damage_loses_ability_pair_binding(STATIC_LINE)
        )


class PreventAllDamageLosesAbilityRuntimeTests(unittest.TestCase):
    def _make_program(self, **overrides) -> SimpleNamespace:
        defaults = {
            "active_zone": "battlefield",
            "effects": (owner.remove_self_prevention_effect(),),
            "target_schema": None,
            "any_player_may_activate": True,
            "capability_dependencies": owner.DEPENDENCIES,
        }
        defaults.update(overrides)
        return SimpleNamespace(**defaults)

    def test_owner_shape_and_dependencies_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        effect = owner.remove_self_prevention_effect()
        self.assertTrue(owner.is_remove_self_prevention_effect(effect))
        self.assertEqual(
            owner.prevent_all_damage_loses_ability_dependencies((effect,)),
            owner.DEPENDENCIES,
        )
        self.assertTrue(
            owner.is_prevent_all_damage_loses_ability_program(
                self._make_program()
            )
        )
        self.assertFalse(
            owner.is_prevent_all_damage_loses_ability_program(
                self._make_program(any_player_may_activate=False)
            )
        )
        self.assertFalse(
            owner.is_prevent_all_damage_loses_ability_program(
                self._make_program(active_zone="graveyard")
            )
        )
        with self.assertRaises(ValueError):
            owner.prevent_all_damage_loses_ability_dependencies(
                (effect,), activated_by_any_player=False
            )

    def test_any_player_activation_and_restored_next_turn_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        for activator in ("A", "B", "C", "D"):
            card = _make_card(
                "c1",
                "c1-ref",
                owner_seat="A",
                controller="A",
                with_static_prevention=True,
            )
            host = _FixtureHost({"c1": card})
            self.assertTrue(owner.has_active_self_prevention(host, card))
            self.assertEqual(
                owner.prevent_damage_amount_to_self(host, card, 5), 0
            )

            effect = owner.remove_self_prevention_effect("c1-ref")
            result = owner.apply_remove_self_prevention_until_end_of_turn(
                host, effect, actor=activator
            )
            self.assertEqual(result, "c1-ref")
            self.assertFalse(owner.has_active_self_prevention(host, card))
            self.assertEqual(
                owner.prevent_damage_amount_to_self(host, card, 5), 5
            )

            host.advance_to_next_turn()
            self.assertTrue(owner.has_active_self_prevention(host, card))
            self.assertEqual(
                owner.prevent_damage_amount_to_self(host, card, 5), 0
            )

    def test_illegal_activation_fails_closed_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        phased = _make_card(
            "p1", "p1-ref", phased_out=True, with_static_prevention=True
        )
        gy = _make_card(
            "g1", "g1-ref", zone="graveyard", with_static_prevention=True
        )
        live = _make_card("l1", "l1-ref", with_static_prevention=True)
        host = _FixtureHost({"p1": phased, "g1": gy, "l1": live})

        for ref in ("p1-ref", "g1-ref", "missing-ref"):
            with self.assertRaises(GameRuleError):
                owner.apply_remove_self_prevention_until_end_of_turn(
                    host,
                    owner.remove_self_prevention_effect(ref),
                    actor="B",
                )
        with self.assertRaises(GameRuleError):
            owner.apply_remove_self_prevention_until_end_of_turn(
                host,
                owner.remove_self_prevention_effect("l1-ref"),
                actor="Z",
            )

    def test_privacy_sentinel_excluded_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        hidden = _make_card("priv", "priv-ref", owner_seat="B", zone="hand")
        hidden.printed_name = PRIVACY_SENTINEL
        live = _make_card(
            "c1", "c1-ref", owner_seat="A", with_static_prevention=True
        )
        host = _FixtureHost({"priv": hidden, "c1": live})
        owner.apply_remove_self_prevention_until_end_of_turn(
            host, owner.remove_self_prevention_effect("c1-ref"), actor="C"
        )
        serialized = json.dumps(host.logs, sort_keys=True)
        self.assertNotIn(PRIVACY_SENTINEL, serialized)
        self.assertIn("c1-ref", serialized)

    def test_rollback_hash_and_replay_prevent_all_damage_loses_ability(
        self,
    ) -> None:
        card = _make_card("c1", "c1-ref", with_static_prevention=True)
        host = _FixtureHost({"c1": card})
        initial_hash = host.snapshot_hash()

        effect = owner.remove_self_prevention_effect("c1-ref")
        owner.apply_remove_self_prevention_until_end_of_turn(
            host, effect, actor="B"
        )
        applied_hash = host.snapshot_hash()
        self.assertNotEqual(initial_hash, applied_hash)

        # Rollback restores exact initial state hash.
        host.state.continuous_effects.clear()
        host.state.timestamp_sequence = 0
        self.assertEqual(host.snapshot_hash(), initial_hash)

        # replay(load=True): replaying on a fresh host yields identical hash.
        replay_card = _make_card("c1", "c1-ref", with_static_prevention=True)
        replay_host = _FixtureHost({"c1": replay_card})
        owner.apply_remove_self_prevention_until_end_of_turn(
            replay_host, effect, actor="B"
        )
        self.assertEqual(replay_host.snapshot_hash(), applied_hash)

    def test_pinned_oracle_texts_compile_prevent_all_damage_loses_ability(self) -> None:
        import os
        from pathlib import Path
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase

        db_path = Path(os.environ["MTG_CARD_DB"]) if os.environ.get("MTG_CARD_DB") else resolve_pinned_card_db()
        db = CardDatabase(db_path)
        self.addCleanup(db.close)
        expected = (
            ("Glittering Lion", "549e6de7-56e9-4f5c-8c88-30e446bc53bb", 3, "{3}"),
            ("Glittering Lynx", "890ffe31-642f-46e3-9f09-c744351653b5", 2, "{2}"),
        )
        for card_name, oracle_id, mana_cost, cost_text in expected:
            with self.subTest(card=card_name, oracle_id=oracle_id):
                try:
                    record = db.by_oracle_id(oracle_id)
                except KeyError:
                    self.skipTest(f"{card_name} ({oracle_id}) not present in {db_path.name}")
                parsed = prevent_all_damage_loses_ability_pair_binding(
                    str(record.oracle_text or "")
                )
                self.assertIsNotNone(parsed)
                assert parsed is not None
                self.assertEqual(mana_cost, parsed["generic_mana_cost"])
                self.assertEqual(cost_text, parsed["cost_text"])
                self.assertEqual(owner.DEPENDENCIES, parsed["capabilities"])


class PreventAllDamageLosesAbilityCatalogActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import os
        from pathlib import Path
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db_path = Path(os.environ["MTG_CARD_DB"]) if os.environ.get("MTG_CARD_DB") else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Prevent all damage loses ability",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )
        cls.addClassCleanup(cls.db.close)

    def _make_game(self, seed: int):
        from inherited_composition_fixture import InheritedNativeFixture

        class _Live(InheritedNativeFixture):
            pass

        fixture = _Live()
        fixture.db_path = self.db_path
        fixture.registry = self.registry
        fixture.db = self.db
        fixture.deck = self.deck
        return fixture, fixture.session(seed)

    def _add_or_skip(self, fixture, game, name: str, **kwargs):
        try:
            return fixture.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _pass_until_empty(self, game, *, max_steps: int = 12) -> None:
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals or not game.state.stack:
                return
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not settle within max_steps")

    def test_e2e_catalog_action_any_player_removes_prevention_and_restores_next_turn_prevent_all_damage_loses_ability(self) -> None:
        from common import packet_without_decision_capability
        from quorune.record import authoritative_state_hash

        cases = (
            ("Glittering Lion", ("Plains", "Plains", "Plains"), ("Plains", "Plains", "Plains"), 3, 8101101, "sentinel-lion-hand-8c3a"),
            ("Glittering Lynx", ("Plains",), ("Plains", "Plains"), 2, 8101102, "sentinel-lynx-hand-8c3b"),
        )
        for card_name, a_lands, b_lands, expected_cost, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                fixture, game = self._make_game(seed)
                for idx, land in enumerate(a_lands):
                    fixture.add(game.engine, land, seat="A", ref=f"e2e-pd-a-{seed}-{idx}")
                for idx, land in enumerate(b_lands):
                    fixture.add(game.engine, land, seat="B", ref=f"e2e-pd-b-{seed}-{idx}")
                b_mtn = fixture.add(game.engine, "Mountain", seat="B", ref=f"e2e-pd-mtn-{seed}")
                b_bolt1 = self._add_or_skip(fixture, game, "Lightning Bolt", seat="B", zone="hand", ref=f"e2e-pd-b1-{seed}")
                b_shock = self._add_or_skip(fixture, game, "Shock", seat="B", zone="hand", ref=f"e2e-pd-b2-{seed}")
                secret_hand = fixture.add(game.engine, "Plains", seat="C", zone="hand", ref=sentinel_ref)
                creature = self._add_or_skip(fixture, game, card_name, seat="A", zone="hand", ref=f"e2e-pd-cre-{seed}")
                fixture.prepare(game)

                progs = {
                    prog.ability_id: prog
                    for prog in game.engine.semantics.programs_for_oracle(creature.oracle_id)
                }
                for key in ("static:front:n1", "ability:ab2"):
                    self.assertIn(key, progs)
                    self.assertEqual(progs[key].trust_level, "trusted")
                    self.assertFalse(progs[key].requires_arbiter)
                    self.assertTrue(game.engine.semantic_program_is_current_trusted(progs[key]))

                # Cast the actual catalog card via legal["actions"] -> game.act(...).
                pkt_a = game.packet("pilot:A", full=True)
                actions_a = ((pkt_a.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                cast_action = next(
                    (a for a in actions_a if a.get("action") == "cast" and a.get("card") == creature.ref),
                    None,
                )
                self.assertIsNotNone(cast_action)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)
                self._pass_until_empty(game)

                # 1. Static prevention prevents Lightning Bolt before activation.
                self.assertTrue(game.act("pilot:A", {"a": "pass"}).ok)
                b_pkt = game.packet("pilot:B", full=True)
                b_actions = ((b_pkt.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                act_item = next(
                    (a for a in b_actions if a.get("action") == "activate" and a.get("source") == creature.ref),
                    None,
                )
                self.assertIsNotNone(act_item)
                self.assertEqual(act_item["cost_summary"]["m"]["GENERIC"], expected_cost)

                bolt1_res = game.act(
                    "pilot:B",
                    {"a": "cast", "card": b_bolt1.ref, "targets": [creature.ref], "auto_pay": True},
                )
                self.assertTrue(bolt1_res.ok, bolt1_res.summary)
                self._pass_until_empty(game)
                self.assertEqual(game.state.cards[creature.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[creature.object_id].marked_damage, 0)

                # 2. Negative rollback: unpaid activation (wrong seat C with 0 lands) fails closed.
                self.assertTrue(game.act("pilot:A", {"a": "pass"}).ok)
                before_hash = authoritative_state_hash(game.state)
                bad_act = game.act(
                    "pilot:C",
                    {"a": "activate", "source": creature.ref, "zone": "battlefield", "ability": act_item["ability"], "auto_pay": True},
                )
                self.assertFalse(bad_act.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

                # 3. Opponent B activates {3}/{2} from legal["actions"] -> removes self-prevention EOT.
                act_res = game.act(
                    "pilot:B",
                    {"a": "activate", "source": creature.ref, "zone": "battlefield", "ability": act_item["ability"], "auto_pay": True},
                )
                self.assertTrue(act_res.ok, act_res.summary)
                self._pass_until_empty(game)
                self.assertEqual(len(game.state.continuous_effects), 1)
                self.assertEqual(game.state.continuous_effects[0].duration.value, "until_end_of_turn")

                # 4. Shock now deals full damage and destroys Lion (2/2) / Lynx (1/1).
                game.state.cards[b_mtn.object_id].tapped = False
                self.assertTrue(game.act("pilot:A", {"a": "pass"}).ok)
                shock_res = game.act(
                    "pilot:B",
                    {"a": "cast", "card": b_shock.ref, "targets": [creature.ref], "auto_pay": True},
                )
                self.assertTrue(shock_res.ok, shock_res.summary)
                self._pass_until_empty(game)
                self.assertEqual(game.state.cards[creature.object_id].zone, "graveyard")

                # Privacy sentinel in C's hand never leaks to non-owner seats.
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                for non_c in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_c, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                fixture.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self._replay_checked(fixture, game)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def _replay_checked(self, fixture, game):
        # InheritedNativeFixture.replay expects self.assertTrue on the fixture object.
        fixture.assertTrue = self.assertTrue
        fixture.assertEqual = self.assertEqual
        return fixture.replay(game, load=True)

    def test_e2e_catalog_action_prevention_restores_after_cleanup_prevent_all_damage_loses_ability(self) -> None:
        from quorune.record import authoritative_state_hash

        cases = (
            ("Glittering Lion", ("Plains", "Plains", "Plains"), ("Plains", "Plains", "Plains"), 8101103),
            ("Glittering Lynx", ("Plains",), ("Plains", "Plains"), 8101104),
        )
        for card_name, a_lands, b_lands, seed in cases:
            with self.subTest(card=card_name):
                fixture, game = self._make_game(seed)
                for idx, land in enumerate(a_lands):
                    fixture.add(game.engine, land, seat="A", ref=f"e2e-pr-a-{seed}-{idx}")
                for idx, land in enumerate(b_lands):
                    fixture.add(game.engine, land, seat="B", ref=f"e2e-pr-b-{seed}-{idx}")
                b_mtn = fixture.add(game.engine, "Mountain", seat="B", ref=f"e2e-pr-mtn-{seed}")
                b_bolt = self._add_or_skip(fixture, game, "Lightning Bolt", seat="B", zone="hand", ref=f"e2e-pr-bolt-{seed}")
                creature = self._add_or_skip(fixture, game, card_name, seat="A", zone="hand", ref=f"e2e-pr-cre-{seed}")
                fixture.prepare(game)

                pkt_a = game.packet("pilot:A", full=True)
                actions_a = ((pkt_a.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                cast_action = next(a for a in actions_a if a.get("action") == "cast" and a.get("card") == creature.ref)
                self.assertTrue(
                    game.act("pilot:A", {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True}).ok
                )
                self._pass_until_empty(game)

                # B activates ab2 -> removes prevention until end of turn.
                self.assertTrue(game.act("pilot:A", {"a": "pass"}).ok)
                self.assertTrue(
                    game.act("pilot:B", {"a": "activate", "source": creature.ref, "zone": "battlefield", "ability": "ab2", "auto_pay": True}).ok
                )
                self._pass_until_empty(game)
                self.assertEqual(len(game.state.continuous_effects), 1)

                # Enter cleanup -> expires EOT removal and advances to B's turn.
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.priority_player = None
                game.state.phase = "ending"
                game.state.step = "cleanup"
                game.state.phase_index = 11
                game.engine._enter_step()
                game.engine.pump()
                self.assertEqual(game.state.continuous_effects, [])
                self.assertEqual(game.state.active_player, "B")

                # On B's turn, cast Lightning Bolt -> prevention is RESTORED (0 damage).
                for _ in range(5):
                    if list(game.pending_principals()) == ["pilot:B"]:
                        break
                    self.assertTrue(game.act(list(game.pending_principals())[0], {"a": "pass"}).ok)
                game.state.cards[b_mtn.object_id].tapped = False
                bolt_res = game.act(
                    "pilot:B",
                    {"a": "cast", "card": b_bolt.ref, "targets": [creature.ref], "auto_pay": True},
                )
                self.assertTrue(bolt_res.ok, bolt_res.summary)
                self._pass_until_empty(game)
                self.assertEqual(game.state.cards[creature.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[creature.object_id].marked_damage, 0)

                fixture.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self._replay_checked(fixture, game)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
