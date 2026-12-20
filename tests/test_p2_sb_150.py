"""Tests for P2 Stage B batch ``p2-sb-150`` (``p2-b4-30``):
Tayam, Luminous Enigma & Zenith Flare.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.p2_tokens_counters_06_choices import (
    TayamEtbVigilanceCounterChoiceHandler,
    TayamMillReturnChoiceHandler,
    ZenithFlareChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_03_runtime import (
    P2_B4_30_INTENT_TYPES,
    P2_B4_30_OPS,
    TAYAM_ACTIVATE_OP,
    TAYAM_ETB_OP,
    TAYAM_ORACLE_ID,
    ZENITH_FLARE_OP,
    ZENITH_FLARE_ORACLE_ID,
    TayamEtbVigilanceCounterIntent,
    TayamMillReturnIntent,
    TayamPayAndMillIntent,
    TayamReturnPermanentIntent,
    ZenithFlareIntent,
    bind_p2_b4_30_effect,
    card_has_cycling,
    count_cycling_cards_in_graveyard,
    eligible_tayam_graveyard_cards,
    execute_p2_b4_30_intent,
    legal_zenith_flare_targets,
    tayam_should_add_vigilance_counter,
)


def _make_card(
    obj_id: str,
    ref: str,
    name: str,
    *,
    owner: str = "p1",
    controller: str | None = None,
    zone: str = "battlefield",
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    type_line: str = "Creature — Beast",
    mana_cost: str = "{1}{G}",
    oracle_text: str = "",
    keywords: tuple[str, ...] = (),
    counters: dict[str, int] | None = None,
    marked_damage: int = 0,
    extra_ann: dict | None = None,
) -> CardInstance:
    ann: dict = {
        "type_line": type_line,
        "mana_cost": mana_cost,
        "oracle_text": oracle_text,
        "keywords": list(keywords),
    }
    if extra_ann:
        ann.update(extra_ann)
    c = CardInstance(
        object_id=obj_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )
    if counters is not None:
        c.counters = dict(counters)
    return c


def _make_state(
    cards: list[CardInstance],
    *,
    p1_life: int = 40,
    p2_life: int = 40,
    p2_in_game: bool = True,
) -> SimpleNamespace:
    p1 = PlayerState(seat="p1", name="P1", life=p1_life, in_game=True)
    p2 = PlayerState(seat="p2", name="P2", life=p2_life, in_game=p2_in_game)
    for zone_name in ("library", "hand", "battlefield", "graveyard", "exile"):
        p1.zones.setdefault(zone_name, [])
        p2.zones.setdefault(zone_name, [])
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        owner_state = p1 if card.owner == "p1" else p2
        owner_state.zones.setdefault(card.zone, []).append(card.object_id)
    state = SimpleNamespace(
        players={"p1": p1, "p2": p2},
        cards=card_map,
        events=[],
        annotations=[],
        turn_order=["p1", "p2"],
        turn_sequence=1,
    )
    return state


def _make_host(state: SimpleNamespace) -> SimpleNamespace:
    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        state.events.append({"actor": actor, "code": code, "summary": summary, "details": details})

    return SimpleNamespace(state=state, _log=_log, actor="p1")


class TestP2Sb150(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_150(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_30.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                for eff in node["effects"]:
                    self.assertIn(eff["op"], P2_B4_30_OPS)

        registry = default_semantic_choice_registry()
        for op in P2_B4_30_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))
        for itype in P2_B4_30_INTENT_TYPES:
            self.assertIn(itype, CREATION_INTENT_TYPES)

        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Zenith Flare",
            kind="spell",
            controller="p1",
            source_object_id="zf_1",
            context={"effects": [], "target_ref": "p2"},
        )
        bound = bind_p2_b4_30_effect(
            SimpleNamespace(),
            item,
            {"op": ZENITH_FLARE_OP, "p2_b4_30_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["target_ref"], "p2")

    def test_tayam_etb_vigilance_counter_p2_sb_150(self) -> None:
        tayam = _make_card(
            "1", "tayam_ref", "Tayam, Luminous Enigma",
            oracle_id=TAYAM_ORACLE_ID,
            type_line="Legendary Creature — Nightmare Beast",
            mana_cost="{1}{W}{B}{G}",
        )
        ally = _make_card(
            "2", "ally_ref", "Grizzly Bears",
            counters={"+1/+1": 1},
        )
        foe = _make_card("3", "foe_ref", "Goblin Piker", owner="p2")
        art = _make_card("4", "art_ref", "Sol Ring", type_line="Artifact", mana_cost="{1}")
        state = _make_state([tayam, ally, foe, art])
        host = _make_host(state)

        self.assertTrue(tayam_should_add_vigilance_counter(host, "tayam_ref", "ally_ref"))
        self.assertFalse(tayam_should_add_vigilance_counter(host, "tayam_ref", "tayam_ref"))
        self.assertFalse(tayam_should_add_vigilance_counter(host, "tayam_ref", "foe_ref"))
        self.assertFalse(tayam_should_add_vigilance_counter(host, "tayam_ref", "art_ref"))

        handler = TayamEtbVigilanceCounterChoiceHandler()
        prep = handler.prepare(
            {"op": TAYAM_ETB_OP, "p2_b4_30_version": 1, "_actor": "p1", "_source_ref": "tayam_ref", "entering_ref": "ally_ref"},
            host,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _actor, details = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertTrue(details["applied"])
        self.assertEqual(ally.counters["vigilance"], 1)
        self.assertEqual(ally.counters["+1/+1"], 1)

        # Self-ETB does not add a counter.
        _actor, self_details = execute_p2_b4_30_intent(
            host, TayamEtbVigilanceCounterIntent("p1", "tayam_ref", "tayam_ref")
        )
        self.assertFalse(self_details["applied"])

    def test_tayam_activated_two_phase_mill_and_return_p2_sb_150(self) -> None:
        tayam = _make_card(
            "1", "tayam_ref", "Tayam, Luminous Enigma",
            oracle_id=TAYAM_ORACLE_ID,
            type_line="Legendary Creature — Nightmare Beast",
            counters={"vigilance": 2},
        )
        ally = _make_card("2", "ally_ref", "Elf", counters={"+1/+1": 1})
        lib_mvx = _make_card(
            "3", "hyd_ref", "Walking Ballista",
            zone="library", type_line="Artifact Creature — Construct", mana_cost="{X}{X}",
        )
        lib_mv4 = _make_card(
            "4", "big_ref", "Hill Giant",
            zone="library", type_line="Creature — Giant", mana_cost="{3}{R}",
        )
        lib_sorc = _make_card(
            "5", "sorc_ref", "Rampant Growth",
            zone="library", type_line="Sorcery", mana_cost="{1}{G}",
        )
        gy_land = _make_card(
            "6", "land_ref", "Plains",
            zone="graveyard", type_line="Basic Land — Plains", mana_cost="",
        )
        state = _make_state([tayam, ally, lib_mvx, lib_mv4, lib_sorc, gy_land])
        host = _make_host(state)

        handler = TayamMillReturnChoiceHandler()
        # Phase 1: mill 3 and remove 3 mixed counters (vigilance + +1/+1)
        prep1 = handler.prepare(
            {
                "op": TAYAM_ACTIVATE_OP,
                "p2_b4_30_version": 1,
                "_actor": "p1",
                "_source_ref": "tayam_ref",
                "counter_removals": [("tayam_ref", "vigilance", 2), ("ally_ref", "+1/+1", 1)],
            },
            host,
        )
        self.assertIsNone(prep1.request)
        self.assertIsNotNone(prep1.auto_continue)
        self.assertEqual(len(prep1.auto_continue.prepend_effects), 1)
        _actor, mill_details = execute_p2_b4_30_intent(host, prep1.preparation_intents[0])
        self.assertTrue(mill_details["paid"])
        self.assertEqual(len(mill_details["milled_refs"]), 3)
        self.assertEqual(tayam.counters, {})
        self.assertEqual(ally.counters, {})

        # Eligible graveyard cards: newly milled {X}{X} creature (MV=0) and Plains (MV=0)
        elig_refs = {c.ref for c in eligible_tayam_graveyard_cards(host, "p1")}
        self.assertEqual(elig_refs, {"hyd_ref", "land_ref"})

        # Phase 2: prompt player to pick return target
        prep2 = handler.prepare(dict(prep1.auto_continue.prepend_effects[0]), host)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(set(prep2.request.choice.legal_refs), {"hyd_ref", "land_ref"})
        comp = handler.complete(dict(prep2.continuation_effect), {"return_ref": "hyd_ref"}, host)
        _actor, ret_details = execute_p2_b4_30_intent(host, comp.intents[0])
        self.assertEqual(ret_details["returned_ref"], "hyd_ref")
        self.assertEqual(lib_mvx.zone, "battlefield")

    def test_tayam_activated_insufficient_counters_p2_sb_150(self) -> None:
        tayam = _make_card(
            "1", "tayam_ref", "Tayam, Luminous Enigma",
            oracle_id=TAYAM_ORACLE_ID,
            counters={"vigilance": 2},
        )
        lib_card = _make_card("2", "lib_ref", "Plains", zone="library", type_line="Basic Land — Plains", mana_cost="")
        state = _make_state([tayam, lib_card])
        host = _make_host(state)

        _actor, details = execute_p2_b4_30_intent(
            host,
            TayamMillReturnIntent(actor="p1", source_ref="tayam_ref", return_ref="lib_ref"),
        )
        self.assertFalse(details["paid"])
        self.assertEqual(lib_card.zone, "library")
        self.assertEqual(tayam.counters["vigilance"], 2)

    def test_zenith_flare_counts_cycling_and_targets_p2_sb_150(self) -> None:
        zf = _make_card(
            "1", "zf_ref", "Zenith Flare",
            oracle_id=ZENITH_FLARE_ORACLE_ID,
            type_line="Instant",
            mana_cost="{2}{R}{W}",
            zone="stack",
        )
        cyc_gy = _make_card(
            "2", "cyc1_ref", "Drannith Stinger",
            zone="graveyard",
            oracle_text="Cycling {1}",
            keywords=("Cycling",),
        )
        typecyc_gy = _make_card(
            "3", "cyc2_ref", "Eternal Dragon",
            zone="graveyard",
            oracle_text="Plainscycling {2}",
            keywords=("Plainscycling",),
        )
        non_cyc_gy = _make_card(
            "4", "nocyc_ref", "Shock",
            zone="graveyard",
            type_line="Instant",
            oracle_text="Shock deals 2 damage to any target.",
        )
        opp_cyc_gy = _make_card(
            "5", "oppcyc_ref", "Flourishing Fox",
            owner="p2",
            zone="graveyard",
            keywords=("Cycling",),
        )
        creature = _make_card("6", "cr_ref", "Hill Giant", owner="p2", type_line="Creature — Giant")
        pw = _make_card("7", "pw_ref", "Jace", owner="p2", type_line="Legendary Planeswalker — Jace", counters={"loyalty": 4})
        battle = _make_card("8", "bt_ref", "Invasion", owner="p2", type_line="Battle — Siege", counters={"defense": 5})
        state = _make_state([zf, cyc_gy, typecyc_gy, non_cyc_gy, opp_cyc_gy, creature, pw, battle], p1_life=20, p2_life=20)
        host = _make_host(state)

        self.assertTrue(card_has_cycling(host, cyc_gy))
        self.assertTrue(card_has_cycling(host, typecyc_gy))
        self.assertFalse(card_has_cycling(host, non_cyc_gy))
        self.assertEqual(count_cycling_cards_in_graveyard(host, "p1"), 2)

        targets = legal_zenith_flare_targets(host)
        self.assertEqual(set(targets), {"p1", "p2", "cr_ref", "pw_ref", "bt_ref"})

        # Hit player via ChoiceHandler interactive flow
        handler = ZenithFlareChoiceHandler()
        prep = handler.prepare(
            {"op": ZENITH_FLARE_OP, "p2_b4_30_version": 1, "_actor": "p1", "_source_ref": "zf_ref"},
            host,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(dict(prep.continuation_effect), {"target_ref": "p2"}, host)
        _actor, res_p = execute_p2_b4_30_intent(host, comp.intents[0])
        self.assertFalse(res_p["fizzled"])
        self.assertEqual(res_p["damage"], 2)
        self.assertEqual(state.players["p2"].life, 18)
        self.assertEqual(state.players["p1"].life, 22)

        # Hit creature, planeswalker, battle
        execute_p2_b4_30_intent(host, ZenithFlareIntent("p1", "zf_ref", "cr_ref"))
        self.assertEqual(creature.marked_damage, 2)
        execute_p2_b4_30_intent(host, ZenithFlareIntent("p1", "zf_ref", "pw_ref"))
        self.assertEqual(pw.counters["loyalty"], 2)
        execute_p2_b4_30_intent(host, ZenithFlareIntent("p1", "zf_ref", "bt_ref"))
        self.assertEqual(battle.counters["defense"], 3)

        # Fizzle if target leaves battlefield before resolution (no life gained)
        creature.zone = "graveyard"
        life_before = state.players["p1"].life
        _actor, fizz = execute_p2_b4_30_intent(host, ZenithFlareIntent("p1", "zf_ref", "cr_ref"))
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["life_gained"], 0)
        self.assertEqual(state.players["p1"].life, life_before)

    def test_zenith_flare_zero_cycling_resolves_p2_sb_150(self) -> None:
        zf = _make_card("1", "zf_ref", "Zenith Flare", oracle_id=ZENITH_FLARE_ORACLE_ID, type_line="Instant", zone="stack")
        state = _make_state([zf], p1_life=20, p2_life=20)
        host = _make_host(state)

        _actor, res = execute_p2_b4_30_intent(host, ZenithFlareIntent("p1", "zf_ref", "p2"))
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["damage"], 0)
        self.assertEqual(res["life_gained"], 0)
        self.assertEqual(state.players["p1"].life, 20)
        self.assertEqual(state.players["p2"].life, 20)


if __name__ == "__main__":
    unittest.main()
