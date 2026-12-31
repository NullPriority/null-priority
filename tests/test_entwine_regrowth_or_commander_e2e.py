"""Contract, ruling, and E2E catalog-action tests for modal Entwine regrowth/commander return.

Covers ``Road of Return`` (``0007c283-5b7a-4c00-9ca1-b455c8dff8c3``) through the
neutral ``entwine_regrowth_or_commander`` owner (zero new capabilities):
- Reuses ``casting.additional_cost.entwine_fixed_modes``,
  ``choice.modal.fixed_nonrepeating``,
  ``card.return.own_graveyard_to_owner_hand``, and
  ``zone.return.own_commander_choice``.
- Mode 1 returns a targeted permanent card from controller's graveyard to hand
  (rejects non-permanent cards and opponents' graveyards).
- Mode 2 puts one commander from the command zone into hand without increasing
  commander tax (CR 903.8), requires an explicit choice when two commanders are
  in the command zone (WotC ruling 2019-08-23), and is a noop when no commander
  is in the command zone.
- Entwine {2} allows both modes; choosing both without Entwine fails closed.
- When entwined, mode 2 still resolves even if mode 1's graveyard target became
  illegal (CR 608.2b).
- Includes live InheritedNativeFixture game.act(...) offer, privacy sentinel,
  rollback authoritative_state_hash, and replay(load=True) hash parity.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)

from quorune.carddb import CardDatabase
from quorune.compiler.entwine_regrowth_or_commander_templates import (
    entwine_regrowth_or_commander_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.entwine_regrowth_or_commander import (
    CORE_MECHANICS,
    DEPENDENCIES,
    MODE_BOTH,
    MODE_COMMANDER,
    MODE_GRAVEYARD,
    TEMPLATE_ID,
    eligible_command_zone_commanders,
    eligible_graveyard_permanents,
    entwine_regrowth_or_commander_node_capabilities,
    modal_cost_schema,
    modal_target_schema,
    normalize_selected_modes,
    resolve_entwine_regrowth_or_commander,
)


_CARD_NAME = "Road of Return"
_ORACLE_ID = "0007c283-5b7a-4c00-9ca1-b455c8dff8c3"
_PROFILE = "commander_review"
_LINES = (
    "Choose one —",
    "• Return target permanent card from your graveyard to your hand.",
    "• Put your commander into your hand from the command zone.",
    "Entwine {2} (Choose both if you pay the entwine cost.)",
)


def _fake_card(
    object_id: str,
    ref: str,
    owner: str,
    zone: str,
    type_line: str,
    *,
    is_commander: bool = False,
    token: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        ref=ref,
        logical_object_id=f"log:{object_id}",
        owner=owner,
        controller=owner,
        zone=zone,
        type_line=type_line,
        token=token,
        is_commander=is_commander,
        annotations={"type_line": type_line, "is_commander": is_commander},
    )


def _fake_host(cards: list[SimpleNamespace], commanders: dict[str, list[str]] | None = None) -> SimpleNamespace:
    commanders = commanders or {}
    players: dict[str, SimpleNamespace] = {}
    for seat in ("A", "B"):
        zones: dict[str, list[str]] = {"graveyard": [], "command": [], "hand": [], "battlefield": []}
        for c in cards:
            if c.owner == seat:
                zones.setdefault(c.zone, []).append(c.object_id)
        players[seat] = SimpleNamespace(
            in_game=True,
            zones=zones,
            commanders=list(commanders.get(seat, ())),
        )
    state = SimpleNamespace(
        cards={c.object_id: c for c in cards},
        players=players,
    )
    return SimpleNamespace(
        state=state,
        _effective_card_data=lambda card: {"type_line": card.type_line},
    )


class EntwineRegrowthOrCommanderTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.catalog_db = cls.db
        cls.catalog_registry = cls.registry
        cls.deck = DeckDefinition(
            "Entwine Regrowth Or Commander E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 15),
                DeckEntry("Plains", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_erc_catalog_record_and_trusted_dependencies(self) -> None:
        card = require_catalog_card(self, self.catalog_db, _CARD_NAME)
        self.assertEqual(card.oracle_id, _ORACLE_ID)
        for cap_id in DEPENDENCIES:
            row = self.catalog_registry.capability(cap_id)
            self.assertIsNotNone(row, f"Missing capability {cap_id}")
            self.assertEqual(row.get("status"), "trusted", f"Capability {cap_id} not trusted")

    def test_erc_template_exact_match_and_fail_closed_mutations(self) -> None:
        result = entwine_regrowth_or_commander_template(_LINES, source_is_spell=True)
        self.assertIsNotNone(result)
        compiled, cost_schema = result
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE_ID)
        self.assertEqual(effects, ())
        self.assertEqual(target_schema, modal_target_schema())
        self.assertEqual(mechanics, CORE_MECHANICS)
        self.assertEqual(cost_schema, modal_cost_schema("{2}"))
        self.assertEqual(
            entwine_regrowth_or_commander_node_capabilities(
                effects=effects,
                target_schema=target_schema,
                mechanics=mechanics,
                cost_schema=cost_schema,
            ),
            DEPENDENCIES,
        )

        # Fail-closed mutations
        self.assertIsNone(entwine_regrowth_or_commander_template(_LINES, source_is_spell=False))
        self.assertIsNone(entwine_regrowth_or_commander_template(_LINES[:3]))
        bad_cost = (*_LINES[:3], "Entwine {X}")
        self.assertIsNone(entwine_regrowth_or_commander_template(bad_cost))
        bad_header = ("Choose two —", *_LINES[1:])
        self.assertIsNone(entwine_regrowth_or_commander_template(bad_header))
        bad_mode1 = (_LINES[0], "• Return target creature card from your graveyard to your hand.", _LINES[2], _LINES[3])
        self.assertIsNone(entwine_regrowth_or_commander_template(bad_mode1))

    def test_erc_mode_selection_and_entwine_invariants(self) -> None:
        self.assertEqual(normalize_selected_modes(MODE_GRAVEYARD), (MODE_GRAVEYARD,))
        self.assertEqual(normalize_selected_modes(MODE_COMMANDER), (MODE_COMMANDER,))
        self.assertEqual(normalize_selected_modes(MODE_BOTH, entwined=True), (MODE_GRAVEYARD, MODE_COMMANDER))
        self.assertEqual(
            normalize_selected_modes((MODE_COMMANDER, MODE_GRAVEYARD), entwined=True),
            (MODE_GRAVEYARD, MODE_COMMANDER),
        )
        with self.assertRaises(GameRuleError):
            normalize_selected_modes((MODE_GRAVEYARD, MODE_COMMANDER), entwined=False)
        with self.assertRaises(GameRuleError):
            normalize_selected_modes((MODE_GRAVEYARD, MODE_GRAVEYARD), entwined=True)
        with self.assertRaises(GameRuleError):
            normalize_selected_modes("invalid_mode")

    def test_erc_graveyard_filter_and_partner_commander_choice(self) -> None:
        perm = _fake_card("o:perm", "gy-perm", "A", "graveyard", "Artifact")
        sorc = _fake_card("o:sorc", "gy-sorc", "A", "graveyard", "Sorcery")
        opp_perm = _fake_card("o:opp", "opp-gy-perm", "B", "graveyard", "Creature — Elf")
        cmd1 = _fake_card("o:cmd1", "cmd-alpha", "A", "command", "Legendary Creature — Human", is_commander=True)
        cmd2 = _fake_card("o:cmd2", "cmd-beta", "A", "command", "Legendary Creature — Elf", is_commander=True)
        host = _fake_host([perm, sorc, opp_perm, cmd1, cmd2], commanders={"A": ["o:cmd1", "o:cmd2"]})

        self.assertEqual([c.ref for c in eligible_graveyard_permanents(host, "A")], ["gy-perm"])
        self.assertEqual([c.ref for c in eligible_command_zone_commanders(host, "A")], ["cmd-alpha", "cmd-beta"])

        # Two commanders in command zone require an explicit choice (WotC ruling 2019-08-23).
        with self.assertRaises(GameRuleError):
            resolve_entwine_regrowth_or_commander(host, actor="A", modes=MODE_COMMANDER)

        res = resolve_entwine_regrowth_or_commander(
            host,
            actor="A",
            modes=MODE_BOTH,
            entwined=True,
            target_ref="gy-perm",
            commander_ref="cmd-beta",
        )
        self.assertEqual(res.returned_graveyard_ref, "gy-perm")
        self.assertEqual(res.returned_commander_ref, "cmd-beta")
        self.assertEqual(perm.zone, "hand")
        self.assertEqual(cmd2.zone, "hand")
        self.assertEqual(cmd1.zone, "command")

    def test_erc_entwined_commander_resolves_when_gy_target_missing(self) -> None:
        cmd = _fake_card("o:cmd", "cmd-solo", "A", "command", "Legendary Creature — Human", is_commander=True)
        host = _fake_host([cmd], commanders={"A": ["o:cmd"]})

        res = resolve_entwine_regrowth_or_commander(
            host,
            actor="A",
            modes=MODE_BOTH,
            entwined=True,
            target_ref="missing-gy-card",
        )
        self.assertTrue(res.graveyard_fizzled)
        self.assertFalse(res.commander_noop)
        self.assertEqual(res.returned_commander_ref, "cmd-solo")
        self.assertEqual(cmd.zone, "hand")

        # Second call with empty command zone is a clean noop.
        res2 = resolve_entwine_regrowth_or_commander(host, actor="A", modes=MODE_COMMANDER)
        self.assertTrue(res2.commander_noop)
        self.assertEqual(res2.returned_commander_ref, "")

    def test_erc_e2e_catalog_action_session_privacy_rollback_replay(self) -> None:
        card = require_catalog_card(self, self.catalog_db, _CARD_NAME)
        self.assertEqual(card.oracle_id, _ORACLE_ID)
        for profile in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(
                card, capability_registry=self.catalog_registry, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"{_CARD_NAME} on {profile}: {ir.material_residuals}")

        game = self.session(70242011)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("erc-road", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        # Stage Road of Return in hand, permanent in graveyard, and commander in command zone.
        road = self.add(game.engine, card.name, seat=p1, zone="hand", ref="erc-road")
        gy_perm = self.add(game.engine, "Sol Ring", seat=p1, zone="graveyard", ref="erc-gy-ring")
        gy_perm_id = gy_perm.object_id
        cmd_ids = list(game.state.players[p1].zones.get("command", ()))
        if cmd_ids:
            cmd_card = game.state.cards[cmd_ids[0]]
        else:
            cmd_card = self.add(game.engine, "Isamaru, Hound of Konda", seat=p1, zone="command", ref="erc-cmd")
            cmd_oids = game.state.commander_oracle_ids.setdefault(p1, [])
            if cmd_card.oracle_id not in cmd_oids:
                cmd_oids.append(cmd_card.oracle_id)
        cmd_card_id = cmd_card.object_id

        # Provide {G}{G} + {2} Entwine cost = {2}{G}{G}.
        self.prepare(game, actor=p1, active=p1, mana={"G": 4})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        pkt = game.packet(f"pilot:{p1}", full=True)
        cast_act = next(
            (
                a for a in pkt["decision"]["ctx"]["legal"]["actions"]
                if (a.get("card") == road.ref or a.get("source") == road.ref)
                and str(a.get("id", "")).startswith("cast:")
            ),
            None,
        )
        self.assertIsNotNone(cast_act, f"Expected live cast offer for {_CARD_NAME}")

        # Wrong-seat submission rolls back cleanly with authoritative_state_hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p2}",
                {"action_id": cast_act["id"], "modes": ["mode_1", "mode_2"], "targets": [gy_perm.ref], "pay": "auto"},
            ),
        )

        # Cast Road of Return entwined via live game.act offer (both modes).
        res = game.act(
            f"pilot:{p1}",
            {
                "action_id": cast_act["id"],
                "modes": ["mode_1", "mode_2"],
                "entwine": True,
                "targets": [gy_perm.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)

        for _ in range(30):
            ps = list(game.pending_principals())
            if not ps or not game.state.stack:
                break
            pkt_step = game.packet(ps[0], full=True)
            dec = pkt_step.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                r = game.act(ps[0], {"a": "pass"})
                self.assertTrue(r.ok, r.summary)
            elif kind == "semantic.choice":
                la = dec["legal_actions"][0]
                fld = la["form"]["fields"][0]["name"]
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(ps[0], {"action_id": "choose", fld: ["nonexistent"]}),
                )
                r = game.act(ps[0], {"action_id": "choose", fld: [cmd_card.ref]})
                self.assertTrue(r.ok, r.summary)
            elif kind == "replacement.order":
                opts = dec["ctx"]["options"]
                decline_opt = next(o["id"] for o in opts if o.get("decline"))
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(ps[0], {"action_id": "choose", "replacement": "bogus"}),
                )
                r = game.act(ps[0], {"action_id": "choose", "replacement": decline_opt})
                self.assertTrue(r.ok, r.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self.assertEqual(game.state.cards[gy_perm_id].zone, "hand")
        self.assertEqual(game.state.cards[cmd_card_id].zone, "hand")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
