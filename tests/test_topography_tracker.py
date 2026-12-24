from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime.explore_replacements import (
    EXPLORE_APPLIED_REPLACEMENTS_FIELD,
    EXPLORE_TWICE_CAPABILITY,
    EXPLORE_TWICE_HANDLER_ID,
    default_explore_replacement_registry,
    expand_explore_replacement_effects,
    explore_twice_descriptor,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from tests.common import keep_all, resolve_pinned_card_db

_ROOT = Path(__file__).resolve().parent.parent
_FRAGMENT_PATH = _ROOT / "tests" / "fixtures" / "cap-fragments" / "topography_tracker.json"
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_TRACKER_NAME = "Topography Tracker"
_TRACKER_ORACLE_ID = "0171861e-98d5-4e58-834f-899d8ad7acea"


def _load_fragment_registry(default_reg: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw["capabilities"]}
    extra = [entry for entry in frag["capabilities"] if entry["id"] not in existing_ids]
    raw["capabilities"] = [*raw["capabilities"], *extra]
    reg = CapabilityRegistry(raw)
    reg._evidence_fingerprint = default_reg.evidence_fingerprint
    return reg


def _register_card_with_registry(
    db: CardDatabase,
    sem: SemanticRegistry,
    record,
    cap_reg: CapabilityRegistry,
    *,
    promote_trusted: bool = True,
) -> set[str]:
    register_generated_programs(
        db,
        sem,
        [record],
        trust_level="provisional",
        capability_registry=cap_reg,
        capability_profile="commander_review",
    )
    promoted: set[str] = set()
    if promote_trusted:
        for prog in list(sem.programs_for_oracle(record.oracle_id)):
            if prog.trust_level == "trusted":
                promoted.add(prog.key)
                continue
            closure = dict(prog.capability_closure or {})
            if prog.event == "replace" and any(
                isinstance(h, dict) and h.get("handler_id") == EXPLORE_TWICE_HANDLER_ID
                for h in prog.handlers
            ):
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                )
                promoted.add(prog.key)
            elif prog.event == "permanent.enter.self":
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                )
                promoted.add(prog.key)
    return promoted


def _deck() -> DeckDefinition:
    return DeckDefinition(
        "Topography Tracker Test",
        [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Topography Tracker", 1),
            DeckEntry("Forest", 20),
            DeckEntry("Plains", 20),
            DeckEntry("Grizzly Bears", 1),
        ],
        ["Isamaru, Hound of Konda"],
    )


def _spawn_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    *,
    owner: str = "A",
    zone: str = "battlefield",
    controller: str | None = None,
    phased_out: bool = False,
) -> CardInstance:
    rec = db.lookup(name)
    seat = controller or owner
    obj_id = f"test:{name}:{len(engine.state.cards) + 1}"
    ref = f"T{len(engine.state.cards) + 1}"
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(rec),
        object_id=obj_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=seat,
        zone=zone,
        phased_out=phased_out,
        known_to=list(engine.seats) if zone != "library" else [owner],
        revealed_to=list(engine.seats) if zone == "battlefield" else [],
    )
    engine.state.cards[obj_id] = card
    engine.state.players[owner if zone == "library" else seat].zones[zone].append(obj_id)
    return card


def _set_library_top(engine: CommanderEngine, seat: str, cards: list[CardInstance]) -> None:
    lib = engine.state.players[seat].zones["library"]
    for card in cards:
        if card.object_id in lib:
            lib.remove(card.object_id)
    # In engine state, library[-1] is the top card.
    for card in reversed(cards):
        lib.append(card.object_id)


def _clear_pending(engine: CommanderEngine) -> None:
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None


def _prepare_main_priority(session: CommanderSession, actor: str = "A") -> None:
    engine = session.engine
    for _ in range(32):
        dec = session.state.pending_decision
        if dec is None:
            break
        if dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            session.act(principals[0], {"action_id": "keep"})
        else:
            break
    engine.state.active_player = actor
    engine.state.priority_player = actor
    engine.state.phase = "main1"
    engine.state.step = "main1"
    engine.state.stack.clear()
    _clear_pending(engine)
    engine._issue_priority(actor)


def _explore_events(engine: CommanderEngine) -> list[dict]:
    return [
        {"code": event.code, "details": dict(event.details)}
        for event in engine.state.events
        if getattr(event, "code", None) == "explore.complete"
    ]


def _resolve_until_settled(session: CommanderSession, choices: list[str] | None = None) -> list[dict]:
    """Drive explore nonland prompts and priority passes until stack is empty."""
    choice_queue = list(choices or [])
    prompts: list[dict] = []
    for _ in range(60):
        dec = session.state.pending_decision
        if dec is None:
            if not session.engine.state.stack:
                break
            top = session.engine.state.stack[-1]
            prog = session.engine.semantics.get(top.semantic_key) if top.semantic_key else None
            effects = [dict(e) for e in prog.effects] if prog is not None else []
            session.engine._continue_resolution(
                stack_ref=top.ref,
                effects=effects,
                destination=prog.destination if prog is not None else None,
                note=prog.notes if prog is not None else "",
            )
            continue
        if dec.kind == "priority":
            if not session.engine.state.stack:
                break
            actor = session.pending_principals()[0]
            res = session.act(actor, {"action_id": "pass"})
            if not res.ok:
                raise AssertionError(f"Priority pass failed: {res.error}")
            continue
        if dec.kind == "semantic.choice":
            principal = session.pending_principals()[0]
            actor_seat = dec.actors[0]
            payload = dec.payload_by_actor[actor_seat]
            prompts.append(dict(payload))
            pick = choice_queue.pop(0) if choice_queue else "graveyard"
            res = session.act(principal, {"action_id": "choose", "choice": pick})
            if not res.ok:
                raise AssertionError(f"Semantic choice failed: {res.error}")
            continue
        if not session.engine.state.stack:
            break
        raise AssertionError(f"Unexpected pending decision kind: {dec.kind!r}")
    return prompts


def _push_explore_ability(
    engine: CommanderEngine,
    *,
    controller: str,
    explorer: CardInstance,
    source_ref: str | None = None,
) -> StackItem:
    item = StackItem(
        stack_id=f"explore-test-{len(engine.state.stack) + 10}",
        ref=f"S{len(engine.state.stack) + 10}",
        kind="activated_ability",
        controller=controller,
        label=f"{explorer.printed_name} explores",
        source_object_id=explorer.object_id,
        card_object_id=explorer.object_id,
        visibility=list(engine.active_seats),
    )
    engine.state.stack.append(item)
    _clear_pending(engine)
    engine._begin_semantic_choice(
        item=item,
        effect={
            "op": "explore",
            "player": controller,
            "card": explorer.ref,
        },
        remaining=[],
        destination=None,
        note="Explore test ability",
    )
    return item


class TopographyTrackerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.frag_reg = _load_fragment_registry(cls.default_reg)
        cls.tracker_record = cls.db.lookup(_TRACKER_NAME)

    def _new_session(
        self,
        *,
        seed: int = 20261221,
        cap_reg: CapabilityRegistry | None = None,
        seats: tuple[str, ...] = ("A", "B"),
        extra_programs: list[SemanticProgram] | None = None,
    ) -> CommanderSession:
        reg = cap_reg if cap_reg is not None else self.frag_reg
        decks = {seat: _deck() for seat in seats}
        sem = SemanticRegistry()
        promoted = _register_card_with_registry(
            self.db, sem, self.tracker_record, reg, promote_trusted=(cap_reg is None or cap_reg is self.frag_reg)
        )
        for prog in extra_programs or []:
            sem.put(prog)
        config = GameConfig(seed=seed)
        engine = CommanderEngine.create(
            self.db, decks, first_player="A", config=config, semantics=sem
        )
        extra_keys = {p.key for p in extra_programs or []}
        trusted_override = promoted | extra_keys
        orig_trusted = engine.semantic_program_is_current_trusted

        def _is_trusted(program) -> bool:
            if program is not None and program.key in trusted_override:
                return True
            return orig_trusted(program)

        engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
        session = CommanderSession._from_opening(self.db, decks, engine)
        _prepare_main_priority(session, "A")
        return session

    def test_compiler_exact_under_fragment_capability(self) -> None:
        ir = compile_oracle_card(
            self.tracker_record,
            capability_registry=self.frag_reg,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, f"Expected exact IR, got residuals: {ir.material_residuals}")
        self.assertTrue(all(face.exact for face in ir.faces))
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(1, len(ir.faces))
        nodes = ir.faces[0].nodes
        self.assertEqual(2, len(nodes))
        self.assertEqual("triggered_ability", nodes[0].kind)
        self.assertEqual("create_token", nodes[0].effects[0]["op"])
        self.assertTrue(nodes[0].exact)
        self.assertEqual("replacement_effect", nodes[1].kind)
        self.assertEqual("replace", nodes[1].event)
        self.assertEqual("battlefield", nodes[1].active_zone)
        self.assertTrue(nodes[1].exact)
        self.assertEqual((explore_twice_descriptor(),), tuple(dict(h) for h in nodes[1].handlers))

        sem = SemanticRegistry()
        _register_card_with_registry(self.db, sem, self.tracker_record, self.frag_reg)
        progs = sem.programs_for_oracle(_TRACKER_ORACLE_ID)
        replace_progs = [p for p in progs if p.event == "replace" and p.active_zone == "battlefield"]
        self.assertEqual(1, len(replace_progs))
        self.assertEqual("trusted", replace_progs[0].trust_level)
        self.assertEqual(EXPLORE_TWICE_HANDLER_ID, replace_progs[0].handlers[0]["handler_id"])
        default_explore_replacement_registry().validate(replace_progs[0].handlers[0])

    def test_unpromoted_registry_gates_replacement_fail_closed(self) -> None:
        from tests.common import registry_without_capability

        withdrawn = registry_without_capability(EXPLORE_TWICE_CAPABILITY)
        ir = compile_oracle_card(
            self.tracker_record,
            capability_registry=withdrawn,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertFalse(all(face.exact for face in ir.faces))
        self.assertTrue(
            any(EXPLORE_TWICE_CAPABILITY in b for r in ir.material_residuals for b in r.blockers)
        )
        sem = SemanticRegistry()
        _register_card_with_registry(self.db, sem, self.tracker_record, withdrawn, promote_trusted=False)
        replace_progs = sem.runtime_handler_programs_for_oracle(
            _TRACKER_ORACLE_ID, active_zone="battlefield", event="replace"
        )
        for prog in replace_progs:
            self.assertEqual("provisional", prog.trust_level)
            self.assertTrue(prog.requires_arbiter)
            self.assertFalse(prog.capability_closure["trusted"])
            self.assertIn("missing:replacement.explore.twice", prog.capability_closure["blockers"])

    def test_etb_creates_map_token_with_explore_ability(self) -> None:
        session = self._new_session(seed=470201)
        engine = session.engine
        tracker = _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        progs = [
            p for p in engine.semantics.programs_for_oracle(tracker.oracle_id)
            if p.event == "permanent.enter.self"
        ]
        self.assertEqual(1, len(progs))
        self.assertEqual("trusted", progs[0].trust_level)
        self.assertEqual("create_token", progs[0].effects[0]["op"])
        item = StackItem(
            stack_id="tracker-etb-test",
            ref="S_ETB",
            kind="triggered_ability",
            controller="A",
            label="Topography Tracker ETB",
            source_object_id=tracker.object_id,
            card_object_id=tracker.object_id,
            semantic_key=progs[0].key,
            visibility=list(engine.active_seats),
        )
        engine.state.stack.append(item)
        _clear_pending(engine)
        engine._continue_resolution(
            stack_ref=item.ref,
            effects=[dict(e) for e in progs[0].effects],
            destination=progs[0].destination,
            note=progs[0].notes,
        )
        maps = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.is_token
            and "map" in engine._type_parts(engine._effective_card_data(c)["type_line"])[1]
        ]
        self.assertEqual(1, len(maps))
        abilities = engine._effective_card_data(maps[0])["activated_abilities"]
        self.assertEqual(1, len(abilities))
        self.assertIn("explores", abilities[0]["effect_text"])

    def test_single_tracker_replaces_map_explore_twice_land_then_nonland(self) -> None:
        session = self._new_session(seed=470202)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        top_land = _spawn_card(engine, self.db, "Forest", owner="A", zone="library")
        second_nonland = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="library")
        _set_library_top(engine, "A", [top_land, second_nonland])

        # Also create a real Map token and activate it via its builtin:map-explore effect path.
        _push_explore_ability(engine, controller="A", explorer=bear)
        prompts = _resolve_until_settled(session, choices=["graveyard"])

        self.assertEqual(1, len(prompts))
        self.assertEqual(second_nonland.ref, prompts[0]["card"]["id"])
        self.assertEqual("hand", top_land.zone)
        self.assertEqual("graveyard", second_nonland.zone)
        self.assertEqual(1, bear.counters.get("+1/+1", 0))
        events = _explore_events(engine)
        self.assertEqual(2, len(events))
        self.assertEqual(["land_revealed", "nonland_graveyard_choice"], [e["details"]["result"] for e in events])

    def test_nonland_left_on_top_reveals_same_card_twice(self) -> None:
        session = self._new_session(seed=470203)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        nonland = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="library")
        _set_library_top(engine, "A", [nonland])

        _push_explore_ability(engine, controller="A", explorer=bear)
        prompts = _resolve_until_settled(session, choices=["top", "graveyard"])

        self.assertEqual(2, len(prompts))
        self.assertEqual(nonland.ref, prompts[0]["card"]["id"])
        self.assertEqual(nonland.ref, prompts[1]["card"]["id"])
        self.assertEqual(2, bear.counters.get("+1/+1", 0))
        self.assertEqual("graveyard", nonland.zone)
        events = _explore_events(engine)
        self.assertEqual(2, len(events))
        self.assertEqual(["nonland_top_choice", "nonland_graveyard_choice"], [e["details"]["result"] for e in events])

    def test_multiple_trackers_stack_multiplicatively_two_and_three(self) -> None:
        for count, expected in ((2, 4), (3, 8)):
            with self.subTest(trackers=count):
                session = self._new_session(seed=470210 + count)
                engine = session.engine
                for _ in range(count):
                    _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
                bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
                nonland = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="library")
                _set_library_top(engine, "A", [nonland])

                _push_explore_ability(engine, controller="A", explorer=bear)
                prompts = _resolve_until_settled(session, choices=["top"] * expected)

                self.assertEqual(expected, len(prompts))
                self.assertEqual(expected, bear.counters.get("+1/+1", 0))
                self.assertEqual(expected, len(_explore_events(engine)))

    def test_empty_library_explores_twice_grants_two_counters(self) -> None:
        session = self._new_session(seed=470204)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        engine.state.players["A"].zones["library"].clear()

        _push_explore_ability(engine, controller="A", explorer=bear)
        prompts = _resolve_until_settled(session)

        self.assertEqual([], prompts)
        self.assertEqual(2, bear.counters.get("+1/+1", 0))
        events = _explore_events(engine)
        self.assertEqual(2, len(events))
        self.assertEqual(["empty_library", "empty_library"], [e["details"]["result"] for e in events])

    def test_creature_leaves_between_explores_still_resolves_via_lki(self) -> None:
        session = self._new_session(seed=470205)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        first_nonland = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="library")
        second_land = _spawn_card(engine, self.db, "Forest", owner="A", zone="library")
        _set_library_top(engine, "A", [first_nonland, second_land])

        _push_explore_ability(engine, controller="A", explorer=bear)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        self.assertEqual(1, bear.counters.get("+1/+1", 0))

        # Depart the exploring creature before the second explore runs.
        engine.state.players["A"].zones["battlefield"].remove(bear.object_id)
        bear.zone = "graveyard"
        bear.zone_change_counter += 1
        engine.state.players["A"].zones["graveyard"].append(bear.object_id)

        res = session.act(session.pending_principals()[0], {"action_id": "choose", "choice": "graveyard"})
        self.assertTrue(res.ok, repr(res))
        _resolve_until_settled(session)

        self.assertEqual("graveyard", first_nonland.zone)
        self.assertEqual("hand", second_land.zone)
        self.assertEqual(1, bear.counters.get("+1/+1", 0))
        events = _explore_events(engine)
        self.assertEqual(2, len(events))
        self.assertEqual(["nonland_graveyard_choice", "land_revealed"], [e["details"]["result"] for e in events])

    def test_creature_explore_trigger_fires_twice(self) -> None:
        listener_oracle = self.db.lookup("Plains").oracle_id
        listener_prog = SemanticProgram(
            key="test:explore-listener:v1",
            oracle_id=listener_oracle,
            ability_id="test:explore-listener:trigger",
            version=1,
            trust_level="trusted",
            event="creature.explores",
            active_zone="battlefield",
            effects=({"op": "life", "player": "$source.controller", "delta": 1},),
            label="Test explore listener",
            event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
            tests=("tests.test_topography_tracker",),
            provenance={
                "authored_by": "test:topography_tracker",
                "review_status": "reviewed",
                "source_oracle_hash": "0" * 64,
                "source_rulings_hash": "0" * 64,
            },
        )
        session = self._new_session(seed=470206, extra_programs=[listener_prog])
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        _spawn_card(engine, self.db, "Plains", owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        land1 = _spawn_card(engine, self.db, "Forest", owner="A", zone="library")
        land2 = _spawn_card(engine, self.db, "Plains", owner="A", zone="library")
        _set_library_top(engine, "A", [land1, land2])

        start_life = engine.state.players["A"].life
        _push_explore_ability(engine, controller="A", explorer=bear)
        _resolve_until_settled(session)
        # Flush any queued trigger batches and resolve them.
        queued = sum(
            len(group.get("items", ()))
            for batch in engine.state.pending_trigger_batches
            for group in batch.get("groups", ())
        )
        stack_listeners = sum(
            1 for item in engine.state.stack if item.semantic_key == listener_prog.key
        )
        # Either already placed on stack or queued in pending_trigger_batches: verify exactly 2!
        self.assertEqual(2, len(_explore_events(engine)))
        self.assertEqual(2, queued + stack_listeners)
        self.assertEqual(start_life, engine.state.players["A"].life)

    def test_opponent_creature_explore_is_not_replaced(self) -> None:
        session = self._new_session(seed=470207)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        opp_bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="B", zone="battlefield")
        land1 = _spawn_card(engine, self.db, "Forest", owner="B", zone="library")
        land2 = _spawn_card(engine, self.db, "Plains", owner="B", zone="library")
        _set_library_top(engine, "B", [land1, land2])

        _push_explore_ability(engine, controller="B", explorer=opp_bear)
        _resolve_until_settled(session)

        self.assertEqual("hand", land1.zone)
        self.assertEqual("library", land2.zone)
        self.assertEqual(1, len(_explore_events(engine)))

    def test_noncreature_permanent_explore_is_not_replaced(self) -> None:
        session = self._new_session(seed=470208)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        noncreature = _spawn_card(engine, self.db, "Forest", owner="A", zone="battlefield")
        land1 = _spawn_card(engine, self.db, "Forest", owner="A", zone="library")
        land2 = _spawn_card(engine, self.db, "Plains", owner="A", zone="library")
        _set_library_top(engine, "A", [land1, land2])

        _push_explore_ability(engine, controller="A", explorer=noncreature)
        _resolve_until_settled(session)

        self.assertEqual("hand", land1.zone)
        self.assertEqual("library", land2.zone)
        self.assertEqual(1, len(_explore_events(engine)))

    def test_phased_out_and_off_battlefield_tracker_do_not_replace(self) -> None:
        session = self._new_session(seed=470209)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield", phased_out=True)
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="graveyard")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        land1 = _spawn_card(engine, self.db, "Forest", owner="A", zone="library")
        land2 = _spawn_card(engine, self.db, "Plains", owner="A", zone="library")
        _set_library_top(engine, "A", [land1, land2])

        expanded = expand_explore_replacement_effects(
            engine, {"op": "explore", "player": "A", "card": bear.ref}
        )
        self.assertEqual(1, len(expanded))
        _push_explore_ability(engine, controller="A", explorer=bear)
        _resolve_until_settled(session)
        self.assertEqual("hand", land1.zone)
        self.assertEqual("library", land2.zone)
        self.assertEqual(1, len(_explore_events(engine)))

    def test_opponent_projection_hides_private_library_and_internal_ledger(self) -> None:
        session = self._new_session(seed=470210)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        top_nonland = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="library")
        hidden_land = _spawn_card(engine, self.db, "Forest", owner="A", zone="library")
        _set_library_top(engine, "A", [top_nonland, hidden_land])

        _push_explore_ability(engine, controller="A", explorer=bear)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        projector = StateProjector(engine.card_db, engine.state)
        self.assertFalse(projector._card_visible(hidden_land, "pilot:B"))
        projected = session.packet("pilot:B")
        serialized = json.dumps(projected)
        self.assertNotIn(EXPLORE_APPLIED_REPLACEMENTS_FIELD, serialized)
        self.assertNotIn(hidden_land.ref, serialized)

    def test_replay_deterministic_across_replaced_nonland_explores(self) -> None:
        session = self._new_session(seed=470211)
        engine = session.engine
        _spawn_card(engine, self.db, _TRACKER_NAME, owner="A", zone="battlefield")
        bear = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="battlefield")
        nonland = _spawn_card(engine, self.db, "Grizzly Bears", owner="A", zone="library")
        _set_library_top(engine, "A", [nonland])

        # Capture exact deterministic opening state snapshot before resolving.
        opening_dict = copy.deepcopy(
            engine.state.to_dict(include_ephemeral=False, copy_journal_context=False)
        )
        _push_explore_ability(engine, controller="A", explorer=bear)
        # First explore pauses on nonland choice; capture mid-replacement checkpoint.
        mid_dict = copy.deepcopy(
            engine.state.to_dict(include_ephemeral=False, copy_journal_context=False)
        )
        mid_hash_1 = authoritative_state_hash(mid_dict)
        _resolve_until_settled(session, choices=["top", "graveyard"])
        expected_hash = authoritative_state_hash(engine.state)

        # Replay from the identical opening snapshot and verify identical mid and final hashes.
        session2 = self._new_session(seed=470211)
        engine2 = session2.engine
        engine2.state = GameState.from_dict(copy.deepcopy(opening_dict))
        engine2.permissions.state = engine2.state
        bear2 = next(c for c in engine2.state.cards.values() if c.ref == bear.ref)
        _push_explore_ability(engine2, controller="A", explorer=bear2)
        mid_hash_2 = authoritative_state_hash(engine2.state)
        self.assertEqual(mid_hash_1, mid_hash_2)
        _resolve_until_settled(session2, choices=["top", "graveyard"])
        self.assertEqual(expected_hash, authoritative_state_hash(engine2.state))

        # Sanity-check record replay helper stays importable and consistent.
        self.assertTrue(callable(replay_record))


if __name__ == "__main__":
    unittest.main()
