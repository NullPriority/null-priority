"""Stage B tests for P2 Batch ``p2-b3-33`` (``p2-sb-93``):
- Cryptek (``27a4b633-5a62-4d8c-8cc6-44959c311de9``)
- Epistolary Librarian (``cb4f65b0-2841-42bf-8e18-d04a3b9f1a76``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, StackItem
from quorune.semantic_choices.defaults import _selection_and_replacement_handlers
from quorune.semantic_choices.mana_casting_05_choices import (
    CryptekTargetChoiceHandler,
    EpistolaryLibrarianCastChoiceHandler,
)
from quorune.semantic_runtime.mana_casting_cryptek_epistolary_runtime import (
    CRYPTEK_ACTIVATE_OP,
    CRYPTEK_DELAYED_EVENT_KIND,
    CRYPTEK_NAME,
    CRYPTEK_ORACLE_ID,
    EPISTOLARY_LIBRARIAN_ATTACK_OP,
    EPISTOLARY_LIBRARIAN_NAME,
    EPISTOLARY_LIBRARIAN_ORACLE_ID,
    CryptekDelayedReturnIntent,
    CryptekRegisterDelayedReturnIntent,
    EpistolaryLibrarianFreeCastIntent,
    bind_p2_b3_33_effect,
    collect_cryptek_delayed_triggers,
    count_attacking_creatures,
    eligible_cryptek_targets,
    eligible_epistolary_librarian_spells,
    execute_p2_b3_33_intent,
)
from tests.common import resolve_pinned_card_db

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_fake_host(
    *,
    players: dict[str, dict[str, list[str]]] | None = None,
    cards: dict[str, CardInstance] | None = None,
    turn_sequence: int = 1,
    attackers: list[str] | None = None,
    card_db: CardDatabase | None = None,
) -> SimpleNamespace:
    player_objs = {}
    for seat, zones in (
        players
        or {
            "P1": {"battlefield": [], "hand": [], "graveyard": []},
            "P2": {"battlefield": [], "hand": [], "graveyard": []},
        }
    ).items():
        player_objs[seat] = SimpleNamespace(
            zones={
                "battlefield": list(zones.get("battlefield", [])),
                "hand": list(zones.get("hand", [])),
                "graveyard": list(zones.get("graveyard", [])),
            }
        )
    state = SimpleNamespace(
        turn_order=list(player_objs.keys()),
        players=player_objs,
        cards=dict(cards or {}),
        delayed_triggers=[],
        events=[],
        annotations=[],
        event_sequence=0,
        revision=1,
        turn_sequence=turn_sequence,
        timestamp_sequence=1,
        active_player="P1",
        phase="main",
        step="precombat_main",
        combat=SimpleNamespace(attackers=list(attackers or [])),
        stack=[],
        priority_player="P1",
    )
    ref_counter = {"n": 0}

    def _next_ref(prefix: str) -> str:
        ref_counter["n"] += 1
        return f"{prefix}{ref_counter['n']}"

    def _stable_runtime_id(kind: str, ref: str) -> str:
        return f"{kind}:{ref}"

    def _log(actor: str, code: str, summary: str, details: dict, *, importance: int = 0) -> None:
        state.event_sequence += 1
        state.events.append(
            SimpleNamespace(
                event_id=state.event_sequence,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
                importance=importance,
            )
        )

    return SimpleNamespace(
        state=state,
        card_db=card_db,
        active_seats=tuple(player_objs.keys()),
        query=SimpleNamespace(active_seats=tuple(player_objs.keys())),
        _next_ref=_next_ref,
        _stable_runtime_id=_stable_runtime_id,
        _log=_log,
    )


def _card(
    object_id: str,
    name: str,
    *,
    owner: str = "P1",
    controller: str = "P1",
    zone: str = "battlefield",
    type_line: str = "Creature",
    mana_cost: str = "{2}",
    mana_value: int | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    tapped: bool = False,
) -> CardInstance:
    ann: dict[str, object] = {"type_line": type_line, "mana_cost": mana_cost}
    if mana_value is not None:
        ann["mana_value"] = mana_value
    return CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller,
        zone=zone,
        tapped=tapped,
        annotations=ann,
    )


def _choice_ctx(host: SimpleNamespace, actor: str = "P1", stack_ref: str = "S1") -> SimpleNamespace:
    return SimpleNamespace(
        actor=actor,
        stack_controller=actor,
        stack_ref=stack_ref,
        query=host.query,
    )


class TestP2SB93(unittest.TestCase):
    def test_wire_spec_loads_and_matches_real_db_oracle_ids(self) -> None:
        spec_path = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_33.json"
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        names = {fn for h in handlers for fn in h.face_names}
        self.assertIn(CRYPTEK_NAME, names)
        self.assertIn(EPISTOLARY_LIBRARIAN_NAME, names)

        db = CardDatabase(resolve_pinned_card_db())
        self.assertEqual(db.lookup(CRYPTEK_NAME).oracle_id, CRYPTEK_ORACLE_ID)
        self.assertEqual(db.lookup(EPISTOLARY_LIBRARIAN_NAME).oracle_id, EPISTOLARY_LIBRARIAN_ORACLE_ID)

        registered_ids = {h.handler_id for h in _selection_and_replacement_handlers()}
        self.assertIn(CryptekTargetChoiceHandler().handler_id, registered_ids)
        self.assertIn(EpistolaryLibrarianCastChoiceHandler().handler_id, registered_ids)

    def test_cryptek_eligible_targets_filters_strictly(self) -> None:
        cryptek = _card("C1", CRYPTEK_NAME, type_line="Artifact Creature — Necron Wizard", oracle_id=CRYPTEK_ORACLE_ID)
        other_art_cr = _card("C2", "Ornithopter", type_line="Artifact Creature — Thopter")
        plain_cr = _card("C3", "Grizzly Bears", type_line="Creature — Bear")
        plain_art = _card("C4", "Sol Ring", type_line="Artifact")
        opp_art_cr = _card("C5", "Myr", owner="P2", controller="P2", type_line="Artifact Creature — Myr")
        host = _make_fake_host(
            players={
                "P1": {"battlefield": ["C1", "C2", "C3", "C4"]},
                "P2": {"battlefield": ["C5"]},
            },
            cards={c.object_id: c for c in (cryptek, other_art_cr, plain_cr, plain_art, opp_art_cr)},
        )
        eligible = eligible_cryptek_targets(host, "P1", source_object_id="C1", source_ref="C1")
        self.assertEqual([c.object_id for c in eligible], ["C2"])

    def test_cryptek_choice_handler_and_delayed_return_lifecycle(self) -> None:
        cryptek = _card("C1", CRYPTEK_NAME, type_line="Artifact Creature — Necron Wizard", oracle_id=CRYPTEK_ORACLE_ID)
        target = _card("C2", "Steel Overseer", type_line="Artifact Creature — Construct")
        host = _make_fake_host(
            players={"P1": {"battlefield": ["C1", "C2"], "graveyard": []}},
            cards={"C1": cryptek, "C2": target},
            turn_sequence=3,
        )
        item = StackItem(
            ref="S1",
            stack_id="S1",
            label=CRYPTEK_NAME,
            kind="activated_ability",
            controller="P1",
            context={"source_object_id": "C1", "source_ref": "C1"},
        )
        bound = bind_p2_b3_33_effect(host, item, {"op": CRYPTEK_ACTIVATE_OP, "player": "$controller"})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["eligible_refs"], ("C2",))

        handler = CryptekTargetChoiceHandler()
        ctx = _choice_ctx(host)
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "public")
        self.assertEqual(prep.request.choice.legal_refs, ("C2",))

        comp = handler.complete(prep.continuation_effect, {"target_ref": "C2"}, ctx)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], CryptekRegisterDelayedReturnIntent)

        _actor, reg = execute_p2_b3_33_intent(host, comp.intents[0])
        self.assertTrue(reg["registered"])
        self.assertEqual(len(host.state.delayed_triggers), 1)
        dt = host.state.delayed_triggers[0]
        self.assertEqual(dt.event_kind, CRYPTEK_DELAYED_EVENT_KIND)
        self.assertEqual(dt.expires_turn_sequence, 3)
        self.assertTrue(dt.once)

        # Target dies this turn -> delayed trigger matches and is consumed
        host.state.players["P1"].zones["battlefield"].remove("C2")
        host.state.players["P1"].zones["graveyard"].append("C2")
        target.zone = "graveyard"
        matched = collect_cryptek_delayed_triggers(host, target)
        self.assertEqual(len(matched), 1)
        self.assertEqual(collect_cryptek_delayed_triggers(host, target), [])

        # Resolving delayed trigger returns target to battlefield tapped under P1's control
        ret_intent = CryptekDelayedReturnIntent(
            actor="P1",
            stack_ref="S2",
            target_object_id="C2",
            target_ref="C2",
            target_logical_object_id=target.logical_object_id,
            source_object_id="C1",
            source_ref="C1",
            trigger_id=matched[0].trigger_id,
        )
        _actor, ret = execute_p2_b3_33_intent(host, ret_intent)
        self.assertTrue(ret["returned"])
        self.assertTrue(ret["tapped"])
        self.assertEqual(target.zone, "battlefield")
        self.assertTrue(target.tapped)
        self.assertEqual(target.controller, "P1")
        self.assertIn("C2", host.state.players["P1"].zones["battlefield"])

    def test_cryptek_delayed_trigger_expires_next_turn(self) -> None:
        cryptek = _card("C1", CRYPTEK_NAME, type_line="Artifact Creature — Necron Wizard", oracle_id=CRYPTEK_ORACLE_ID)
        target = _card("C2", "Myr Battlesphere", type_line="Artifact Creature — Myr Construct")
        host = _make_fake_host(
            players={"P1": {"battlefield": ["C1", "C2"], "graveyard": []}},
            cards={"C1": cryptek, "C2": target},
            turn_sequence=2,
        )
        execute_p2_b3_33_intent(
            host,
            CryptekRegisterDelayedReturnIntent(
                actor="P1",
                stack_ref="S1",
                target_object_id="C2",
                target_ref="C2",
                target_logical_object_id=target.logical_object_id,
                source_object_id="C1",
                source_ref="C1",
            ),
        )
        host.state.turn_sequence = 3
        self.assertEqual(collect_cryptek_delayed_triggers(host, target), [])

    def test_cryptek_delayed_return_fizzles_if_target_left_graveyard(self) -> None:
        target = _card("C2", "Myr", zone="exile", type_line="Artifact Creature — Myr")
        host = _make_fake_host(
            players={"P1": {"battlefield": [], "graveyard": []}},
            cards={"C2": target},
        )
        _actor, res = execute_p2_b3_33_intent(
            host,
            CryptekDelayedReturnIntent(
                actor="P1",
                stack_ref="S2",
                target_object_id="C2",
                target_ref="C2",
            ),
        )
        self.assertFalse(res["returned"])
        self.assertEqual(res["reason"], "target_not_in_graveyard")

    def test_epistolary_librarian_filters_and_private_optional_choice(self) -> None:
        lib = _card(
            "E1",
            EPISTOLARY_LIBRARIAN_NAME,
            type_line="Creature — Astartes Wizard",
            oracle_id=EPISTOLARY_LIBRARIAN_ORACLE_ID,
        )
        ally = _card("E2", "Bear", type_line="Creature — Bear")
        h_land = _card("H1", "Plains", zone="hand", type_line="Basic Land — Plains", mana_cost="", mana_value=0)
        h_mv2 = _card("H2", "Counterspell", zone="hand", type_line="Instant", mana_cost="{U}{U}", mana_value=2)
        h_mv3 = _card("H3", "Divination", zone="hand", type_line="Sorcery", mana_cost="{2}{U}", mana_value=3)
        host = _make_fake_host(
            players={"P1": {"battlefield": ["E1", "E2"], "hand": ["H1", "H2", "H3"]}},
            cards={c.object_id: c for c in (lib, ally, h_land, h_mv2, h_mv3)},
            attackers=["E1", "E2"],
        )
        self.assertEqual(count_attacking_creatures(host), 2)
        eligible = eligible_epistolary_librarian_spells(host, "P1", 2)
        self.assertEqual([c.object_id for c in eligible], ["H2"])

        item = StackItem(
            ref="S1",
            stack_id="S1",
            label=EPISTOLARY_LIBRARIAN_NAME,
            kind="triggered_ability",
            controller="P1",
            context={"source_object_id": "E1", "source_ref": "E1"},
        )
        bound = bind_p2_b3_33_effect(host, item, {"op": EPISTOLARY_LIBRARIAN_ATTACK_OP, "player": "$controller"})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["attacking_count"], 2)
        self.assertEqual(bound["eligible_refs"], ("H2",))

        handler = EpistolaryLibrarianCastChoiceHandler()
        ctx = _choice_ctx(host)
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.choice.legal_refs, ("H2",))

        # Declining the optional cast emits cleanly
        decline_comp = handler.complete(prep.continuation_effect, {"card_ref": None}, ctx)
        self.assertEqual(len(decline_comp.intents), 1)
        self.assertIsInstance(decline_comp.intents[0], EpistolaryLibrarianFreeCastIntent)
        self.assertIsNone(decline_comp.intents[0].card_ref)
        _actor, res = execute_p2_b3_33_intent(host, decline_comp.intents[0])
        self.assertFalse(res["cast"])
        self.assertEqual(res["reason"], "declined")
        self.assertIn("H2", host.state.players["P1"].zones["hand"])


if __name__ == "__main__":
    unittest.main()
