"""Isolated unit & compiler tests for P1-17: Bilbo, Thief in the Night and Kellan, the Kid."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.bilbo_thief_in_the_night import (
    BILBO_CAST_TYPES,
    BILBO_EXILE_TYPES,
    CAPABILITY as BILBO_CAP,
    COMMIT_HOOK_SPEC as BILBO_COMMIT_HOOK,
    DEPENDENCIES as BILBO_DEPS,
    NONHAND_COST_TEMPLATE,
    SOURCE_NAME as BILBO_NAME,
    BilboGraveyardCastPermission,
    bilbo_graveyard_exile_replacement,
    bilbo_runtime_dependencies,
    build_bilbo_cast_option_marker,
    effect_spec as bilbo_effect_spec,
    eligible_bilbo_graveyard_cards,
    event_condition as bilbo_event_condition,
    is_bilbo_castable_type,
    is_bilbo_exile_type,
    mark_bilbo_graveyard_cast,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_grant_riders import CAST_GRANT_RIDER_FIELD
from quorune.rules.kellan_the_kid import (
    CAPABILITY as KELLAN_CAP,
    COMMIT_HOOK_SPEC as KELLAN_COMMIT_HOOK,
    DEPENDENCIES as KELLAN_DEPS,
    SOURCE_NAME as KELLAN_NAME,
    KellanChoiceDecision,
    KellanTriggerBinding,
    collect_kellan_nonhand_cast_triggers,
    effect_spec as kellan_effect_spec,
    eligible_kellan_land_cards,
    eligible_kellan_permanent_cards,
    event_condition as kellan_event_condition,
    is_castable_permanent_type,
    is_nonhand_origin,
    kellan_runtime_dependencies,
    project_kellan_choice_options,
    resolve_kellan_choice,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


def _make_card(
    object_id: str,
    ref: str,
    *,
    name: str,
    type_line: str,
    zone: str,
    owner: str = "A",
    controller: str = "A",
    mana_value: int = 0,
    logical_object_id: str | None = None,
    zone_timestamp: int = 1,
    phased_out: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        ref=ref,
        name=name,
        type_line=type_line,
        zone=zone,
        owner=owner,
        controller=controller,
        mana_value=mana_value,
        logical_object_id=logical_object_id or f"log:{object_id}",
        zone_timestamp=zone_timestamp,
        phased_out=phased_out,
        annotations={},
    )


class _FakeHost:
    def __init__(self, cards: list[SimpleNamespace]) -> None:
        self.state = SimpleNamespace(cards={card.object_id: card for card in cards})
        self.zone_removals: list[str] = []
        self.zone_resets: list[tuple[str, str]] = []

    def _effective_card_data(self, card: SimpleNamespace) -> dict[str, object]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_value": card.mana_value,
        }

    def _remove_from_zone(self, card: SimpleNamespace) -> None:
        self.zone_removals.append(card.ref)

    def _reset_zone_change(self, card: SimpleNamespace, destination: str) -> None:
        self.zone_resets.append((card.ref, destination))


class NonhandPermanentCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Nonhand casts", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_kellan_production_preflight(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        deck = DeckDefinition("Nonhand casts", [DeckEntry(KELLAN_NAME)], [])
        row, = semantic_preflight(self.db, deck)["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])

    def test_kellan_nonhand_command_spell_offers_private_permanent_or_land(self):
        from quorune.record import authoritative_state_hash

        for index, branch in enumerate(("cast", "land", "no_permanent")):
            with self.subTest(branch=branch):
                game = self.session(70629100 + index)
                source = self.add(game.engine, KELLAN_NAME)
                self.assert_closed(game, source)
                commander = game.state.cards[game.state.players["A"].zones["command"][0]]
                land = self.add(game.engine, "Island", zone="hand", ref="private-fallback")
                large = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-over-limit")
                if branch != "no_permanent":
                    artifact = self.add(game.engine, "Sol Ring", zone="hand", ref="private-permanent")
                game.state.players["A"].land_plays_remaining = 0
                scenario.prepare_checkpoint(self, game, mana={"W": 1})
                self.cast(game, "A", commander)
                self.assertEqual(2, len(game.state.stack))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(viewer, full=True))
                    for ref in (land.ref, large.ref, "private-permanent"):
                        self.assertNotIn(ref, packet)
                game = self.replay(game, load=True)
                if branch != "no_permanent":
                    option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
                    self.assertEqual(artifact.ref, option["card"])
                    invalid = {"action_id": "choose", "choice": "cast",
                               "cast": {"card": large.ref, "cost_option": option["id"]}}
                    before = authoritative_state_hash(game.state)
                    for seat in "AB":
                        self.assertFalse(game.act("pilot:" + seat, invalid).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    command = {"action_id": "choose", "choice": "decline"}
                    if branch == "cast":
                        command.update(choice="cast", cast={"card": artifact.ref, "cost_option": option["id"]})
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                if branch != "cast":
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    result = game.act("pilot:A", {"action_id": "choose", "card": land.ref})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[commander.object_id].zone)
                self.assertEqual("hand", game.state.cards[large.object_id].zone)
                self.assertEqual("hand" if branch == "cast" else "battlefield", game.state.cards[land.object_id].zone)
                if branch != "no_permanent":
                    self.assertEqual("battlefield" if branch == "cast" else "hand", game.state.cards[artifact.object_id].zone)
                self.assertEqual(0, game.state.players["A"].land_plays_remaining)
                self.replay(game, load=True)


class P1W2BilboKellanTests(unittest.TestCase):
    def test_p1_17_capability_fragment_matches_module_constants(self) -> None:
        reg = load_default_capability_registry()
        self.assertIsNotNone(reg.capability(BILBO_CAP))
        self.assertIsNotNone(reg.capability(KELLAN_CAP))
        self.assertEqual(reg.capability(BILBO_CAP)["status"], "trusted")
        self.assertEqual(reg.capability(KELLAN_CAP)["status"], "trusted")

    def test_p1_17_bilbo_and_kellan_oracle_ir_baseline_exact_clauses(self) -> None:
        reg = load_default_capability_registry()
        db = CardDatabase(PINNED_DB)
        try:
            bilbo_ir = compile_oracle_card(
                db.lookup(BILBO_NAME, fuzzy=False),
                capability_registry=reg,
                capability_profile="commander_review",
            )
            self.assertEqual(bilbo_ir.status, "exact")
            self.assertEqual(len(bilbo_ir.material_residuals), 0)
            self.assertTrue(bilbo_ir.faces[0].nodes[0].exact)
            self.assertEqual(bilbo_ir.faces[0].nodes[0].template_id, NONHAND_COST_TEMPLATE)
            self.assertEqual(bilbo_ir.faces[0].nodes[1].event, "creature.attacks")

            kellan_ir = compile_oracle_card(
                db.lookup(KELLAN_NAME, fuzzy=False),
                capability_registry=reg,
                capability_profile="commander_review",
            )
            self.assertEqual(kellan_ir.status, "exact")
            self.assertEqual(len(kellan_ir.material_residuals), 0)
            self.assertTrue(kellan_ir.faces[0].nodes[0].exact)
            self.assertEqual(kellan_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
            self.assertEqual(kellan_ir.faces[0].nodes[1].event, "spell.cast")
        finally:
            db.close()

    def test_p1_17_bilbo_eligible_graveyard_cards_filtering(self) -> None:
        cards = [
            _make_card("1", "C1", name="Opt", type_line="Instant", zone="graveyard", zone_timestamp=1),
            _make_card("2", "C2", name="Preordain", type_line="Sorcery", zone="graveyard", zone_timestamp=2),
            _make_card("3", "C3", name="Sol Ring", type_line="Artifact", zone="graveyard", zone_timestamp=3),
            _make_card("4", "C4", name="Bear", type_line="Creature — Bear", zone="graveyard", zone_timestamp=4),
            _make_card("5", "C5", name="Island", type_line="Basic Land — Island", zone="graveyard", zone_timestamp=5),
            _make_card("6", "C6", name="Seat of the Synod", type_line="Artifact Land", zone="graveyard", zone_timestamp=6),
            _make_card("7", "C7", name="Enemy Bolt", type_line="Instant", zone="graveyard", owner="B", zone_timestamp=7),
            _make_card("8", "C8", name="Hand Spell", type_line="Instant", zone="hand", zone_timestamp=8),
        ]
        host = _FakeHost(cards)
        eligible = eligible_bilbo_graveyard_cards(host, "A")
        self.assertEqual([c.ref for c in eligible], ["C1", "C2", "C3"])
        self.assertEqual(BILBO_CAST_TYPES, frozenset({"artifact", "instant", "sorcery"}))
        self.assertEqual(BILBO_EXILE_TYPES, frozenset({"instant", "sorcery"}))
        self.assertTrue(is_bilbo_castable_type(("artifact", "instant")))
        self.assertTrue(is_bilbo_exile_type(("artifact", "instant")))
        self.assertFalse(is_bilbo_castable_type(("artifact", "land")))

    def test_p1_17_bilbo_permission_roundtrip_and_closed_schema(self) -> None:
        perm = BilboGraveyardCastPermission(
            controller="A",
            source_ref="B1",
            logical_object_id="log:opt",
            card_ref="C1",
            card_types=("Instant",),
        )
        self.assertTrue(perm.requires_exile_replacement)
        raw = perm.to_dict()
        self.assertEqual(BilboGraveyardCastPermission.from_dict(raw), perm)

        with self.assertRaises(ValueError):
            BilboGraveyardCastPermission.from_dict({**raw, "extra": True})
        with self.assertRaises(ValueError):
            BilboGraveyardCastPermission.from_dict({**raw, "schema_version": 2})
        with self.assertRaises(ValueError):
            BilboGraveyardCastPermission(
                controller="A",
                source_ref="B1",
                logical_object_id="log:land",
                card_ref="C9",
                card_types=("Artifact", "Land"),
            )

    def test_p1_17_bilbo_commit_hook_exiles_instant_sorcery_only(self) -> None:
        self.assertEqual(BILBO_COMMIT_HOOK["file"], "quorune/rules/casting/commit.py")
        self.assertEqual(BILBO_COMMIT_HOOK["after_line"], 1064)

        instant = _make_card("i1", "I1", name="Opt", type_line="Instant", zone="stack", logical_object_id="log:i1")
        sorcery = _make_card("s1", "S1", name="Ponder", type_line="Sorcery", zone="stack", logical_object_id="log:s1")
        artifact_instant = _make_card(
            "ai1", "AI1", name="Weird Burst", type_line="Artifact Instant", zone="stack", logical_object_id="log:ai1"
        )
        artifact = _make_card("a1", "A1", name="Sol Ring", type_line="Artifact", zone="stack", logical_object_id="log:a1")

        # No-op without marker
        self.assertIsNone(
            mark_bilbo_graveyard_cast(instant, SimpleNamespace(seat="A", type_line="Instant"), {})
        )
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, instant.annotations)

        # Instant, sorcery, and artifact instant receive graveyard_exile rider
        for spell, types in (
            (instant, ("instant",)),
            (sorcery, ("sorcery",)),
            (artifact_instant, ("artifact", "instant")),
        ):
            option = build_bilbo_cast_option_marker(
                controller="A",
                source_ref="BILBO1",
                logical_object_id=spell.logical_object_id,
                card_ref=spell.ref,
                card_types=types,
            )
            binding = mark_bilbo_graveyard_cast(
                spell,
                SimpleNamespace(seat="A", type_line=spell.type_line),
                option,
            )
            self.assertIsNotNone(binding)
            assert binding is not None
            self.assertEqual(binding.rider, "graveyard_exile")
            self.assertEqual(binding.owner, "A")
            self.assertIn(CAST_GRANT_RIDER_FIELD, spell.annotations)

            subject = SimpleNamespace(
                object_id=spell.object_id,
                object_ref=spell.ref,
                logical_object_id=spell.logical_object_id,
                origin="stack",
                destination="graveyard",
                owner="A",
            )
            effects = bilbo_graveyard_exile_replacement({spell.object_id: spell}, (subject,))
            self.assertEqual(len(effects), 1)
            self.assertEqual(effects[0].operations[0].value, "exile")

            wrong_origin = SimpleNamespace(**{**subject.__dict__, "origin": "battlefield"})
            self.assertEqual(bilbo_graveyard_exile_replacement({spell.object_id: spell}, (wrong_origin,)), ())

            wrong_logical = SimpleNamespace(**{**subject.__dict__, "logical_object_id": "log:stale"})
            self.assertEqual(bilbo_graveyard_exile_replacement({spell.object_id: spell}, (wrong_logical,)), ())

        # Pure artifact receives NO exile rider
        art_option = build_bilbo_cast_option_marker(
            controller="A",
            source_ref="BILBO1",
            logical_object_id=artifact.logical_object_id,
            card_ref=artifact.ref,
            card_types=("artifact",),
        )
        self.assertIsNone(
            mark_bilbo_graveyard_cast(
                artifact,
                SimpleNamespace(seat="A", type_line="Artifact"),
                art_option,
            )
        )
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, artifact.annotations)

        # Mismatched controller fails closed
        with self.assertRaises(ValueError):
            mark_bilbo_graveyard_cast(
                artifact,
                SimpleNamespace(seat="B", type_line="Artifact"),
                art_option,
            )

    def test_p1_17_bilbo_runtime_dependencies_exact_shape(self) -> None:
        good = SimpleNamespace(
            event="creature.attacks",
            active_zone="battlefield",
            target_schema=None,
            cost_schema=None,
            handlers={},
            event_condition=bilbo_event_condition(),
            effects=(bilbo_effect_spec(),),
        )
        self.assertEqual(bilbo_runtime_dependencies(good), BILBO_DEPS)

        bad = SimpleNamespace(**{**good.__dict__, "active_zone": "graveyard"})
        with self.assertRaises(ValueError):
            bilbo_runtime_dependencies(bad)

    def test_p1_17_kellan_trigger_collection_nonhand_only(self) -> None:
        self.assertEqual(KELLAN_COMMIT_HOOK["file"], "quorune/rules/casting/commit.py")
        self.assertEqual(KELLAN_COMMIT_HOOK["after_line"], 1406)

        kellan_a = _make_card("k1", "K1", name=KELLAN_NAME, type_line="Legendary Creature", zone="battlefield", owner="A", controller="A")
        kellan_phased = _make_card(
            "k2", "K2", name=KELLAN_NAME, type_line="Legendary Creature", zone="battlefield", owner="A", controller="A", phased_out=True
        )
        kellan_b = _make_card("k3", "K3", name=KELLAN_NAME, type_line="Legendary Creature", zone="battlefield", owner="B", controller="B")
        host = _FakeHost([kellan_a, kellan_phased, kellan_b])

        for origin in ("exile", "graveyard", "library", "command"):
            ev = SimpleNamespace(controller="A", origin=origin, stack_ref=f"S-{origin}", mana_value=3)
            triggers = collect_kellan_nonhand_cast_triggers(host, ev)
            self.assertEqual(len(triggers), 1)
            self.assertEqual(triggers[0]["source_ref"], "K1")
            binding = KellanTriggerBinding.from_dict(triggers[0]["binding"])
            self.assertEqual(binding.triggering_origin, origin)
            self.assertEqual(binding.triggering_mana_value, 3)

        # Casting from hand does NOT trigger Kellan
        hand_ev = SimpleNamespace(controller="A", origin="hand", stack_ref="S-hand", mana_value=3)
        self.assertEqual(collect_kellan_nonhand_cast_triggers(host, hand_ev), ())
        self.assertFalse(is_nonhand_origin("hand"))
        self.assertTrue(is_nonhand_origin("exile"))

    def test_p1_17_kellan_candidates_privacy_and_resolution(self) -> None:
        cards = [
            _make_card("p1", "P1", name="Bear", type_line="Creature — Bear", zone="hand", mana_value=2, zone_timestamp=1),
            _make_card("p2", "P2", name="Signet", type_line="Artifact", zone="hand", mana_value=2, zone_timestamp=2),
            _make_card("p3", "P3", name="Big Wurm", type_line="Creature — Wurm", zone="hand", mana_value=5, zone_timestamp=3),
            _make_card("p4", "P4", name="Cancel", type_line="Instant", zone="hand", mana_value=3, zone_timestamp=4),
            _make_card("l1", "L1", name="Plains", type_line="Basic Land — Plains", zone="hand", mana_value=0, zone_timestamp=5),
            _make_card("l2", "L2", name="Ancient Den", type_line="Artifact Land", zone="hand", mana_value=0, zone_timestamp=6),
            _make_card("e1", "E1", name="Enemy Bear", type_line="Creature — Bear", zone="hand", owner="B", controller="B", mana_value=2, zone_timestamp=7),
        ]
        host = _FakeHost(cards)
        binding = KellanTriggerBinding(
            controller="A",
            source_ref="K1",
            triggering_stack_ref="S1",
            triggering_origin="exile",
            triggering_mana_value=3,
        )

        self.assertFalse(is_castable_permanent_type(("artifact", "land")))
        self.assertEqual([c.ref for c in eligible_kellan_permanent_cards(host, "A", 3)], ["P1", "P2"])
        self.assertEqual([c.ref for c in eligible_kellan_land_cards(host, "A")], ["L1", "L2"])

        # Privacy check: opponent sees redacted view with no hand refs
        owner_view = project_kellan_choice_options(host, binding, viewer_seat="A")
        opp_view = project_kellan_choice_options(host, binding, viewer_seat="B")
        self.assertFalse(owner_view["redacted"])
        self.assertEqual(owner_view["cast_permanent_refs"], ("P1", "P2"))
        self.assertEqual(owner_view["put_land_refs"], ("L1", "L2"))
        self.assertTrue(owner_view["allow_decline"])
        self.assertTrue(opp_view["redacted"])
        self.assertEqual(opp_view["cast_permanent_refs"], ())
        self.assertEqual(opp_view["put_land_refs"], ())
        self.assertFalse(opp_view["allow_decline"])

        # Option A: free permanent cast from hand (does not put land, does not retrigger Kellan)
        cast_res = resolve_kellan_choice(host, binding, KellanChoiceDecision("cast_permanent", "P1"))
        self.assertTrue(cast_res["cast_performed"])
        self.assertFalse(cast_res["land_put"])
        self.assertTrue(cast_res["without_paying_mana_cost"])
        self.assertEqual(cast_res["origin"], "hand")
        self.assertFalse(is_nonhand_origin(cast_res["origin"]))

        # Illegal free casts rejected
        for bad_ref in ("P3", "P4", "L1", "L2", "E1"):
            with self.assertRaises(ValueError):
                resolve_kellan_choice(host, binding, KellanChoiceDecision("cast_permanent", bad_ref))

        # Option B: fallback land entry onto battlefield (not a land play)
        land_res = resolve_kellan_choice(host, binding, KellanChoiceDecision("put_land", "L1"))
        self.assertFalse(land_res["cast_performed"])
        self.assertTrue(land_res["land_put"])
        self.assertFalse(land_res["counts_as_land_play"])
        self.assertEqual(host.state.cards["l1"].zone, "battlefield")
        self.assertEqual(host.state.cards["l1"].controller, "A")
        self.assertEqual(host.zone_removals, ["L1"])
        self.assertEqual(host.zone_resets, [("L1", "battlefield")])

        # Nonland rejected for put_land
        with self.assertRaises(ValueError):
            resolve_kellan_choice(host, binding, KellanChoiceDecision("put_land", "P1"))

        # Option C: decline
        dec_res = resolve_kellan_choice(host, binding, KellanChoiceDecision("decline"))
        self.assertEqual(dec_res, {"action": "decline", "cast_performed": False, "land_put": False})

    def test_p1_17_kellan_binding_and_runtime_dependencies_closed(self) -> None:
        binding = KellanTriggerBinding(
            controller="A",
            source_ref="K1",
            triggering_stack_ref="S1",
            triggering_origin="exile",
            triggering_mana_value=0,
        )
        raw = binding.to_dict()
        self.assertEqual(KellanTriggerBinding.from_dict(raw), binding)

        with self.assertRaises(ValueError):
            KellanTriggerBinding.from_dict({**raw, "triggering_origin": "hand"})
        with self.assertRaises(ValueError):
            KellanTriggerBinding.from_dict({**raw, "triggering_mana_value": -1})
        with self.assertRaises(ValueError):
            KellanChoiceDecision("decline", "P1")
        with self.assertRaises(ValueError):
            KellanChoiceDecision("put_land", None)

        good = SimpleNamespace(
            event="spell.cast",
            active_zone="battlefield",
            target_schema=None,
            cost_schema=None,
            handlers={},
            event_condition=kellan_event_condition(),
            effects=(kellan_effect_spec(),),
        )
        self.assertEqual(kellan_runtime_dependencies(good), KELLAN_DEPS)

        bad = SimpleNamespace(**{**good.__dict__, "event": "creature.attacks"})
        with self.assertRaises(ValueError):
            kellan_runtime_dependencies(bad)


if __name__ == "__main__":
    unittest.main()
