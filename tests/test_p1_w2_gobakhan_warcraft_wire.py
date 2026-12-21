from __future__ import annotations

"""Wire tests for P1-14 Invasion of Gobakhan (#121) and Master Warcraft (#130) hooks."""

from types import SimpleNamespace
import unittest

from quorune.rules.casting.base_cost_options import (
    _ordinary_zone_price_allowed,
    _zone_cast_base_options,
)
from quorune.rules.invasion_of_gobakhan import (
    GENERIC_TAX,
    grant_gobakhan_exile_play,
)
from quorune.rules.owner_cast_exile import grant_soul_partition_play
from quorune.rules.zone_action_permissions import (
    compiled_land_play_permission,
    compiled_zone_cast_permission,
)


MASTER_WARCRAFT_ORACLE = (
    "Cast this spell only before attackers are declared.\n"
    "You choose which creatures attack this turn.\n"
    "You choose which creatures block this turn and how those creatures block."
)


class _StubCard:
    def __init__(
        self,
        *,
        owner: str = "p1",
        zone: str = "exile",
        logical_object_id: str = "obj-1",
        face_down: bool = False,
        is_card_object: bool = True,
        oracle_text: str = "",
    ) -> None:
        self.owner = owner
        self.zone = zone
        self.logical_object_id = logical_object_id
        self.object_id = logical_object_id
        self.zone_change_counter = 0
        self.face_down = face_down
        self.is_card_object = is_card_object
        self.is_card_copy = False
        self.object_kind = "card" if is_card_object else "token"
        self.oracle_text = oracle_text
        self.annotations: dict[str, object] = {}


class _StubHost:
    def __init__(self, *, step: str = "main1") -> None:
        p1 = SimpleNamespace(in_game=True, stats={}, zones={"battlefield": (), "command": (), "graveyard": (), "hand": (), "exile": (), "library": ()})
        p2 = SimpleNamespace(in_game=True, stats={}, zones={"battlefield": (), "command": (), "graveyard": (), "hand": (), "exile": (), "library": ()})
        self.state = SimpleNamespace(
            step=step,
            active_player="p1",
            turn_sequence=1,
            players={"p1": p1, "p2": p2},
            cards={},
            objects={},
            zones={"battlefield": (), "exile": (), "graveyard": (), "hand": (), "library": ()},
        )
        self.rules = self
        self.active_seats = ("p1", "p2")
        self.semantics = SimpleNamespace(runtime_handler_programs_for_oracle=lambda *args, **kwargs: ())

    def _semantic_event_sources(self, *, zones=None):
        del zones
        return ()

    def _temporary_play_permission(self, seat: str, card: _StubCard):
        return None

    def card_record(self, card: _StubCard):
        if card.oracle_text:
            return SimpleNamespace(oracle_text=card.oracle_text, oracle_id=card.logical_object_id)
        return None

    def _mana_vector(self, requirements):
        base = {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
        if requirements:
            for k, v in requirements.items():
                base[k] = int(v)
        return base

    def _compiled_card_face(self, card: _StubCard):
        return None

    def _active_linked_exile_sources(self, *args, **kwargs):
        return ()


def _printed_option(generic: int = 1, white: int = 1) -> list[dict]:
    return [
        {
            "id": "mana",
            "kind": "printed",
            "requirements": {"GENERIC": generic, "W": white, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
        }
    ]


class TestP1W2GobakhanWarcraftWire(unittest.TestCase):
    def test_p1_14_wire_gobakhan_zone_permissions_positive_and_negative(self) -> None:
        host = _StubHost()
        card = _StubCard(owner="p1", zone="exile", logical_object_id="gob-obj-1")
        grant_gobakhan_exile_play(card, exiled_by="p2")

        self.assertTrue(compiled_land_play_permission(host, "p1", card))
        self.assertTrue(compiled_zone_cast_permission(host, "p1", card))
        self.assertTrue(_ordinary_zone_price_allowed(host, "p1", card))

        # Non-owner denied
        self.assertFalse(compiled_land_play_permission(host, "p2", card))
        self.assertFalse(compiled_zone_cast_permission(host, "p2", card))
        self.assertFalse(_ordinary_zone_price_allowed(host, "p2", card))

        # Face-down denied
        face_down_card = _StubCard(owner="p1", zone="exile", logical_object_id="gob-obj-2")
        grant_gobakhan_exile_play(face_down_card, exiled_by="p2")
        face_down_card.face_down = True
        self.assertFalse(compiled_land_play_permission(host, "p1", face_down_card))
        self.assertFalse(compiled_zone_cast_permission(host, "p1", face_down_card))
        self.assertFalse(_ordinary_zone_price_allowed(host, "p1", face_down_card))

        # Left exile denied
        card.zone = "graveyard"
        self.assertFalse(compiled_land_play_permission(host, "p1", card))
        self.assertFalse(compiled_zone_cast_permission(host, "p1", card))
        self.assertFalse(_ordinary_zone_price_allowed(host, "p1", card))

        # No annotation denied
        plain = _StubCard(owner="p1", zone="exile", logical_object_id="gob-obj-3")
        self.assertFalse(compiled_land_play_permission(host, "p1", plain))
        self.assertFalse(compiled_zone_cast_permission(host, "p1", plain))
        self.assertFalse(_ordinary_zone_price_allowed(host, "p1", plain))

    def test_p1_14_wire_gobakhan_base_cost_options_applies_two_generic_tax(self) -> None:
        host = _StubHost()
        card = _StubCard(owner="p1", zone="exile", logical_object_id="gob-tax-1")
        grant_gobakhan_exile_play(card, exiled_by="p2")

        options = _zone_cast_base_options(
            host,
            "p1",
            card,
            _printed_option(generic=1, white=1),
            cast_without_mana=False,
            force_without_mana_cost=False,
            alternative_base=None,
            suppress_source_costs=False,
        )
        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]["requirements"]["GENERIC"], 1 + GENERIC_TAX)
        self.assertEqual(options[0]["requirements"]["W"], 1)

        # Non-owner gets no base options from exile
        other_options = _zone_cast_base_options(
            host,
            "p2",
            card,
            _printed_option(generic=1, white=1),
            cast_without_mana=False,
            force_without_mana_cost=False,
            alternative_base=None,
            suppress_source_costs=False,
        )
        self.assertEqual(other_options, [])

    def test_p1_14_wire_gobakhan_tax_stacks_with_soul_partition_opponent_tax(self) -> None:
        host = _StubHost()
        card = _StubCard(owner="p1", zone="exile", logical_object_id="gob-sp-stack")
        grant_gobakhan_exile_play(card, exiled_by="p2")
        grant_soul_partition_play(card, caster="p2")

        options = _zone_cast_base_options(
            host,
            "p1",
            card,
            _printed_option(generic=0, white=2),
            cast_without_mana=False,
            force_without_mana_cost=False,
            alternative_base=None,
            suppress_source_costs=False,
        )
        self.assertEqual(len(options), 1)
        # +2 from Gobakhan + 2 from Soul Partition opponent exile
        self.assertEqual(options[0]["requirements"]["GENERIC"], 4)
        self.assertEqual(options[0]["requirements"]["W"], 2)

    def test_p1_14_wire_master_warcraft_cast_gate_steps(self) -> None:
        card = _StubCard(
            owner="p1",
            zone="hand",
            logical_object_id="mw-1",
            oracle_text=MASTER_WARCRAFT_ORACLE,
        )
        for allowed_step in ("upkeep", "draw", "main1", "beginning_of_combat"):
            host = _StubHost(step=allowed_step)
            options = _zone_cast_base_options(
                host,
                "p1",
                card,
                _printed_option(generic=2, white=2),
                cast_without_mana=False,
                force_without_mana_cost=False,
                alternative_base=None,
                suppress_source_costs=False,
            )
            self.assertEqual(len(options), 1, f"expected cast allowed in {allowed_step}")

        for blocked_step in (
            "declare_attackers",
            "declare_blockers",
            "combat_damage",
            "end_of_combat",
            "main2",
            "end",
            "cleanup",
            "",
        ):
            host = _StubHost(step=blocked_step)
            options = _zone_cast_base_options(
                host,
                "p1",
                card,
                _printed_option(generic=2, white=2),
                cast_without_mana=False,
                force_without_mana_cost=False,
                alternative_base=None,
                suppress_source_costs=False,
            )
            self.assertEqual(options, [], f"expected cast blocked in {blocked_step!r}")

    def test_p1_14_wire_unrestricted_instant_unaffected_by_warcraft_gate(self) -> None:
        plain = _StubCard(
            owner="p1",
            zone="hand",
            logical_object_id="plain-instant",
            oracle_text="Target creature gets +1/+1 until end of turn.",
        )
        for step in ("declare_attackers", "main2"):
            host = _StubHost(step=step)
            options = _zone_cast_base_options(
                host,
                "p1",
                plain,
                _printed_option(generic=0, white=1),
                cast_without_mana=False,
                force_without_mana_cost=False,
                alternative_base=None,
                suppress_source_costs=False,
            )
            self.assertEqual(len(options), 1, f"ordinary spell should remain castable in {step}")

    def test_p1_14_wire_gobakhan_and_master_warcraft_interaction(self) -> None:
        card = _StubCard(
            owner="p1",
            zone="exile",
            logical_object_id="mw-exiled-1",
            oracle_text=MASTER_WARCRAFT_ORACLE,
        )
        grant_gobakhan_exile_play(card, exiled_by="p2")

        # Before attackers: castable from exile with +2 tax
        early_host = _StubHost(step="beginning_of_combat")
        early_options = _zone_cast_base_options(
            early_host,
            "p1",
            card,
            _printed_option(generic=2, white=2),
            cast_without_mana=False,
            force_without_mana_cost=False,
            alternative_base=None,
            suppress_source_costs=False,
        )
        self.assertEqual(len(early_options), 1)
        self.assertEqual(early_options[0]["requirements"]["GENERIC"], 2 + GENERIC_TAX)

        # After attackers declared: blocked even with Gobakhan exile permission
        late_host = _StubHost(step="declare_attackers")
        late_options = _zone_cast_base_options(
            late_host,
            "p1",
            card,
            _printed_option(generic=2, white=2),
            cast_without_mana=False,
            force_without_mana_cost=False,
            alternative_base=None,
            suppress_source_costs=False,
        )
        self.assertEqual(late_options, [])


if __name__ == "__main__":
    unittest.main()
