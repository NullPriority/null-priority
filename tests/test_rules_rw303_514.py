"""Focused tests for RW 303/514 (CR 303.4, 303.4d, 303.4i, 514.2, 514.3a)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    ability_fragment_to_dict,
)
from quorune.attachments import (
    AttachmentRelationError,
    attach_objects,
    attach_to_player,
    attachment_source_allowed,
)
from quorune.aura.grammar import parse_enchant_line, parse_enchant_lines
from quorune.aura.model import (
    AuraEntryOutcome,
    SimpleEnchantSpec,
    TypedEnchantSpec,
)
from quorune.aura.runtime import (
    effect_aura_target_ref,
    legal_aura_target_refs,
    legal_aura_target_refs_for_specs,
    prepare_aura_entry,
    simple_aura_attachment_is_legal,
)
from quorune.engine import TURN_STEPS
from quorune.model import CardInstance, PlayerState
from quorune.state_based_execution import (
    commit_state_based_zone_and_attachment_changes,
    prepare_state_based_pass,
)
from quorune.targets import TargetGroup
import quorune.token_creation as token_creation


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"oracle:{object_id}",
        printed_name=object_id,
        owner=owner,
        controller=owner if controller is None else controller,
        zone=zone,
    )


class _MiniAuraHost:
    def __init__(self, cards, players, specs_by_id, data_by_id):
        self.state = SimpleNamespace(
            cards=cards,
            players=players,
            permanent_entry_identity_version=1,
            delayed_triggers=[],
            annotations=[],
        )
        self.active_seats = tuple(players)
        self._specs_by_id = specs_by_id
        self._data_by_id = data_by_id
        self._ts = 10

    def _effective_card_data(self, card):
        return self._data_by_id.get(card.object_id, {})

    def _compiled_enchant_spec(self, card, *, face_name=None):
        specs = self._specs_by_id.get(card.object_id, ())
        return specs[0] if specs else None

    def _compiled_enchant_specs(self, card, *, face_name=None):
        return self._specs_by_id.get(card.object_id, ())

    def _next_zone_timestamp(self) -> int:
        self._ts += 1
        return self._ts

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None:
        if seat not in self.state.players:
            raise ValueError(f"Unknown seat {seat}")

    def card_record(self, card):
        return None

    def _type_parts(self, type_line: str):
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)

    def _log(self, *args, **kwargs):
        return None

    def _target_candidate_rows(self, controller: str, group: TargetGroup):
        rows = []
        if "player" in group.categories:
            for seat, player in self.state.players.items():
                if player.in_game:
                    rows.append({"ref": seat, "category": "player", "seat": seat})
        if set(group.categories).intersection({"permanent", "card"}):
            for card in self.state.cards.values():
                if card.zone in group.zones:
                    rows.append({"ref": card.ref, "category": "card", "card": card})
        return rows

    def _target_row_matches(
        self,
        controller: str,
        group: TargetGroup,
        row,
        *,
        source_ref: str | None,
        as_target: bool = True,
    ) -> bool:
        from quorune.characteristic_evaluation import type_parts

        if row.get("category") == "player":
            if group.player_relation == "opponent":
                return row.get("seat") != controller
            return True
        card = row.get("card")
        if card is None:
            return False
        if group.source_exclusion and source_ref is not None and card.ref == source_ref:
            return False
        if group.controller_relation == "you" and card.controller != controller:
            return False
        if group.controller_relation == "opponent" and card.controller == controller:
            return False
        data = self._effective_card_data(card)
        types, subtypes, supertypes = type_parts(str(data.get("type_line") or ""))
        if not group.matches_type_characteristics(
            types=types,
            subtypes=subtypes,
            supertypes=supertypes,
        ):
            return False
        colors = set(data.get("colors") or ())
        if group.colors_any and not colors.intersection(group.colors_any):
            return False
        if group.colors_none and colors.intersection(group.colors_none):
            return False
        return True


class RulesRw303514Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_session(self, seed: int):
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
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def test_rw303_514_303_4_interaction_protection_and_compound_enchant(self):
        # Unusual-zone Enchant restrictions remain cleanly fail-closed.
        for unusual in (
            "Enchant card in exile",
            "Enchant spell on the stack",
            "Enchant creature card in your graveyard",
        ):
            with self.subTest(unusual=unusual):
                self.assertIsNone(parse_enchant_line(unusual))

        # Compound Enchant intersects multiple Enchant abilities and honors protection.
        spec_art = SimpleEnchantSpec("artifact")
        spec_cre = SimpleEnchantSpec("creature")
        compound = parse_enchant_lines(["Enchant artifact", "Enchant creature"])
        self.assertIsInstance(compound, TypedEnchantSpec)
        self.assertEqual(("artifact", "creature"), compound.types_all)

        aura = _make_card("aura", "AU1", owner="A")
        art_cre = _make_card("ac", "AC1", owner="B")
        prot_ac = _make_card("pac", "PAC1", owner="B")
        plain_cre = _make_card("pc", "PC1", owner="B")
        cards = {c.object_id: c for c in (aura, art_cre, prot_ac, plain_cre)}
        players = {"A": PlayerState("A", "A"), "B": PlayerState("B", "B")}
        data = {
            aura.object_id: {"type_line": "Enchantment — Aura", "colors": ["W"]},
            art_cre.object_id: {"type_line": "Artifact Creature — Construct", "colors": []},
            prot_ac.object_id: {
                "type_line": "Artifact Creature — Golem",
                "colors": [],
                "ability_fragments": [
                    ability_fragment_to_dict(
                        ProtectionSpec(ProtectionQualityKind.COLOR, "W")
                    )
                ],
            },
            plain_cre.object_id: {"type_line": "Creature — Bear", "colors": ["G"]},
        }
        host = _MiniAuraHost(cards, players, {aura.object_id: (spec_art, spec_cre)}, data)

        # Only the unprotected artifact creature satisfies both Enchant abilities + protection.
        self.assertEqual(
            ("AC1",),
            legal_aura_target_refs_for_specs(
                host, aura, (spec_art, spec_cre), controller="A", as_target=False
            ),
        )
        attach_objects(cards, aura, art_cre, source_timestamp=1, players=players)
        self.assertTrue(simple_aura_attachment_is_legal(host, aura))

        # Losing the artifact type invalidates the compound attachment.
        data[art_cre.object_id] = {"type_line": "Creature — Construct", "colors": []}
        self.assertFalse(simple_aura_attachment_is_legal(host, aura))

    def test_rw303_514_303_4d_aura_creature_sba_and_self_enchant_live_commit(self):
        session = self.make_session(303401)
        engine = session.engine
        state = engine.state

        bear_ref = engine.create_token(
            "A",
            name="Host Bear",
            characteristics={
                "type_line": "Token Creature — Bear",
                "power": "2",
                "toughness": "2",
            },
        )[0]
        bear = next(c for c in state.cards.values() if c.ref == bear_ref)

        aura_card = CardInstance(
            object_id="aura_cre",
            ref="AUCRE1",
            oracle_id="custom-token:aura_cre",
            printed_name="Animated Aura",
            owner="B",
            controller="A",
            zone="battlefield",
            is_token=True,
            zone_timestamp=engine._next_zone_timestamp(),
            annotations={
                "token_characteristics": {
                    "type_line": "Token Enchantment Creature — Aura",
                    "power": "2",
                    "toughness": "2",
                    "colors": [],
                    "ability_fragments": [
                        ability_fragment_to_dict(SimpleEnchantSpec("creature"))
                    ],
                }
            },
        )
        state.cards[aura_card.object_id] = aura_card
        state.players["A"].zones["battlefield"].append(aura_card.object_id)

        # Creature-Auras cannot enchant anything (CR 303.4d).
        self.assertFalse(
            attachment_source_allowed({"enchantment", "creature"}, {"aura"}, enchanting=True)
        )
        attach_objects(
            state.cards,
            aura_card,
            bear,
            source_timestamp=engine._next_zone_timestamp(),
            players=state.players,
        )
        batch, plan = prepare_state_based_pass(engine)
        self.assertIsNotNone(plan)
        self.assertIn(aura_card.object_id, batch.put_in_graveyard)
        self.assertNotIn(aura_card.object_id, batch.detach)

        commit_state_based_zone_and_attachment_changes(engine, plan, batch.detach)
        self.assertEqual("graveyard", aura_card.zone)
        self.assertIn(aura_card.object_id, state.players["B"].zones["graveyard"])
        self.assertIsNone(aura_card.attached_to)
        self.assertNotIn(aura_card.object_id, bear.attachments)

        # Self-attachment is rejected atomically.
        with self.assertRaises(AttachmentRelationError):
            attach_objects(
                state.cards,
                bear,
                bear,
                source_timestamp=engine._next_zone_timestamp(),
                players=state.players,
            )
        self.assertIsNone(bear.attached_to)

        # Player attachment uses single-host integrity.
        second_aura = _make_card("aura_player", "AUPL1", owner="A", controller="A")
        state.cards[second_aura.object_id] = second_aura
        attach_to_player(
            state.cards,
            state.players,
            second_aura,
            "B",
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual("player:B", second_aura.attached_to)
        self.assertEqual(1, state.players["B"].attachments.count(second_aura.object_id))
        attach_to_player(
            state.cards,
            state.players,
            second_aura,
            "A",
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual("player:A", second_aura.attached_to)
        self.assertNotIn(second_aura.object_id, state.players["B"].attachments)
        self.assertEqual(1, state.players["A"].attachments.count(second_aura.object_id))

    def test_rw303_514_303_4i_undefined_and_illegal_typed_aura_entry_and_tokens(self):
        self.assertEqual("", effect_aura_target_ref({"_aura_target_ref": None}))
        opp_spec = parse_enchant_line("Enchant opponent")
        compound_spec = parse_enchant_line("Enchant creature or Vehicle")
        self.assertIsInstance(opp_spec, TypedEnchantSpec)
        self.assertIsInstance(compound_spec, TypedEnchantSpec)

        food = _make_card("food", "F1", owner="B", zone="battlefield")
        players = {"A": PlayerState("A", "A"), "B": PlayerState("B", "B")}
        for origin, expected_outcome in (
            ("stack", AuraEntryOutcome.MOVE_TO_GRAVEYARD),
            ("hand", AuraEntryOutcome.REMAIN_IN_ZONE),
            ("graveyard", AuraEntryOutcome.REMAIN_IN_ZONE),
            ("exile", AuraEntryOutcome.REMAIN_IN_ZONE),
        ):
            aura = _make_card(f"aura_{origin}", f"AU_{origin}", owner="A", zone=origin)
            host = _MiniAuraHost(
                {aura.object_id: aura, food.object_id: food},
                players,
                {aura.object_id: (compound_spec,)},
                {
                    aura.object_id: {"type_line": "Enchantment — Aura", "colors": []},
                    food.object_id: {"type_line": "Artifact — Food", "colors": []},
                },
            )
            for target_ref in ("", "F1", None):
                with self.subTest(origin=origin, target_ref=target_ref):
                    plan = prepare_aura_entry(
                        host,
                        aura,
                        spec=compound_spec,
                        controller="A",
                        target_ref=target_ref,
                        resolving_as_spell=False,
                    )
                    self.assertIs(plan.outcome, expected_outcome)

            # Opponent Aura rejects undefined ("") and self ("A") targets.
            host_opp = _MiniAuraHost(
                {aura.object_id: aura},
                players,
                {aura.object_id: (opp_spec,)},
                {aura.object_id: {"type_line": "Enchantment — Aura", "colors": []}},
            )
            for target_ref in ("", "A"):
                with self.subTest(origin=origin, opp_target=target_ref):
                    plan = prepare_aura_entry(
                        host_opp,
                        aura,
                        spec=opp_spec,
                        controller="A",
                        target_ref=target_ref,
                        resolving_as_spell=False,
                    )
                    self.assertIs(plan.outcome, expected_outcome)

        # Token Aura with compound TypedEnchantSpec is not created when target is undefined/illegal.
        preview = _make_card("tok", "TOK1", owner="A", zone="battlefield")
        token_host = _MiniAuraHost(
            {food.object_id: food},
            players,
            {preview.object_id: (compound_spec,)},
            {
                preview.object_id: {"type_line": "Enchantment — Aura", "colors": []},
                food.object_id: {"type_line": "Artifact — Food", "colors": []},
            },
        )
        with patch.object(
            token_creation,
            "_preview_token_for_preflight",
            return_value=(preview, "tok-oracle"),
        ):
            created = token_creation._preflight_aura_token_specs(
                token_host,
                "A",
                [
                    {"quantity": 1, "name": "Aura", "type_line": "Enchantment — Aura"},
                    {
                        "quantity": 1,
                        "name": "Aura",
                        "type_line": "Enchantment — Aura",
                        "aura_target_ref": "F1",
                    },
                    {
                        "quantity": 1,
                        "name": "Aura",
                        "type_line": "Enchantment — Aura",
                        "aura_target_ref": "",
                    },
                ],
            )
        self.assertEqual((), created)

    def test_rw303_514_514_2_cleanup_clears_damage_including_phased_out_and_eot_flags(self):
        session = self.make_session(514201)
        engine = session.engine
        ref = engine.create_token(
            "A",
            name="Cleanup Subject",
            characteristics={
                "type_line": "Token Creature — Construct",
                "power": "3",
                "toughness": "4",
            },
        )[0]
        perm = next(c for c in engine.state.cards.values() if c.ref == ref)
        perm.phased_out = True
        perm.marked_damage = 2
        perm.deathtouch_damage = True
        perm.regeneration_shields = 1
        perm.temporary_keywords.append("Flying")
        perm.annotations["until_end_of_turn"] = {"power": 2, "toughness": 2}
        engine.state.players["A"].stats["spells_cant_be_countered_until_end"] = True
        engine.state.players["A"].stats["hexproof_from_colors_until_end"] = ["R"]

        engine.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()

        self.assertEqual(0, perm.marked_damage)
        self.assertFalse(perm.deathtouch_damage)
        self.assertEqual(0, perm.regeneration_shields)
        self.assertEqual([], perm.temporary_keywords)
        self.assertNotIn("until_end_of_turn", perm.annotations)
        self.assertNotIn("spells_cant_be_countered_until_end", engine.state.players["A"].stats)
        self.assertNotIn("hexproof_from_colors_until_end", engine.state.players["A"].stats)

    def test_rw303_514_514_3a_cleanup_sba_and_delayed_trigger_grants_priority_and_repeats(self):
        session = self.make_session(514301)
        engine = session.engine
        ref = engine.create_token(
            "A",
            name="Doomed Token",
            characteristics={
                "type_line": "Token Creature — Construct",
                "power": "1",
                "toughness": "0",
            },
        )[0]
        doomed = next(c for c in engine.state.cards.values() if c.ref == ref)
        doomed.annotations["until_end_of_turn"] = {"toughness": 1}
        engine.schedule_delayed_trigger(
            controller="A",
            label="Next cleanup delayed trigger",
            event_kind="step.begin",
            condition={"phase": "ending", "step": "cleanup", "player": "A"},
            stack_template={
                "label": "Next cleanup delayed trigger",
                "context": {"test": "CR 514.3a"},
            },
        )
        turn = engine.state.turn_sequence

        engine.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()

        self.assertEqual("outside", doomed.zone)
        self.assertEqual("A", engine.state.active_player)
        self.assertEqual("cleanup", engine.state.step)
        self.assertEqual("A", engine.state.priority_player)
        self.assertEqual(
            "Next cleanup delayed trigger",
            engine.state.stack[-1].label,
        )
        exc_event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "cleanup.priority_required"
        )
        self.assertIn("state_based_action", exc_event.details["reasons"])
        self.assertIn("trigger_waiting", exc_event.details["reasons"])
        self.assertEqual(turn, engine.state.turn_sequence)


if __name__ == "__main__":
    unittest.main()
