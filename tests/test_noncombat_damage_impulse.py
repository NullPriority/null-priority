"""Original native damage-to-owned-temporary-play witness."""
from common import fixture_card_named

from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement.model import ReplacementClass, ReplacementEffect
from quorune.replacement.operations import SetField
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.noncombat_damage_impulse import CAPABILITY
from quorune.semantic_runtime import zone_replacements
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


SOURCE_TEXT = 'Whenever a source you control deals noncombat damage to an opponent, you may exile the top that many cards of your library. Until end of turn, you may play them.\n{T}: Add {C}.'
profile = "commander_review"
watcher = "Copper Tides Chronicle"
major = "Cinder Vane Broadcast"
minor = "Saltglass Pulse"
shield_one = "Cinder Buffer"
shield_three = "Cinder Reservoir"
paid_artifact = "Glasscap Survey Meter"
land_name = "Saltspire Landing"
expires_name = "Another Wall Marker"
unrelated = "Unlisted Storm Ledger"


def write_database(folder):
    definitions = (
        (watcher, "Artifact", "{0}", 0, SOURCE_TEXT),
        (major, "Instant", "{0}", 0, f"{major} deals 3 damage to any target."),
        (minor, "Instant", "{0}", 0, f"{minor} deals 1 damage to any target."),
        (shield_one, "Instant", "{0}", 0, "Prevent the next 1 damage that would be dealt to you this turn."),
        (shield_three, "Instant", "{0}", 0, "Prevent the next 3 damage that would be dealt to you this turn."),
        (paid_artifact, "Artifact", "{2}", 2, ""),
        (land_name, "Land", "", 0, ""),
        (expires_name, "Artifact", "{1}", 1, ""),
        (unrelated, "Artifact", "{1}", 1, ""),
    )
    cards = [
        {"oracle_id":f"017db271-ad68-46c9-a898-6fbdbf0d{index:04d}","name":name,"type_line":types,
         "oracle_text":text,"mana_cost":mana,"cmc":mv,"layout":"normal","legalities":{"commander":"legal"}}
        for index,(name,types,mana,mv,text) in enumerate(definitions,1)
    ]
    file = folder / "original.json"
    file.write_text(json.dumps({"schema_version":1,"cards":cards,"rulings":[]}),encoding="utf-8")
    database = folder / "original.sqlite3"
    build_fixture_database(file,database)
    return CardDatabase(database)


def initial(db, semantics, branch):
    seats = ["A", "B", "C"]
    state = GameState(game_id="copper-tides-"+branch,config=GameConfig(auto_draw=False,auto_pass_empty_priority=False),
        players={seat:PlayerState(seat,seat) for seat in seats},cards={},deck_names={},commander_oracle_ids={},
        turn_order=seats,turn_sequence=6,last_normal_turn_player="A",active_player="A",current_turn=TurnEntry("copper-six","A",False),
        started=True,phase="postcombat_main",step="main",phase_index=TURN_STEPS.index(("postcombat_main","main"))+1)
    engine = CommanderEngine(db,state,semantics)

    fixture_cards = {record.name: record for record in db.iter_cards()}

    def add(name, ref, zone, owner="A"):
        row = fixture_cards[name]
        public = zone in {"exile","battlefield"}
        card = CardInstance(object_id=ref+":object",ref=ref,oracle_id=row.oracle_id,printed_name=row.name,owner=owner,
            controller=owner,zone=zone,zone_timestamp=engine._next_zone_timestamp(),known_to=seats if public else [owner] if zone=="hand" else [],
            revealed_to=seats if public else [])
        state.cards[card.object_id] = card
        state.players[owner].zones[zone].append(card.object_id)
        return card

    cards = {
        "watcher": add(watcher,"witness-artifact","battlefield"),
        "major": add(major,"first-damage","hand",owner="B" if branch=="foreign" else "A"),
        "minor": add(minor,"later-damage","hand"),
        "deeper": add(unrelated,"beyond-granted-prefix","library"),
        "expires": add(expires_name,"second-occurrence-top","library"),
        "land": add(land_name,"ordinary-land-offer","library"),
        "paid": add(paid_artifact,"ordinary-paid-artifact","library"),
        "unrelated": add(unrelated,"previous-foreign-exile","exile",owner="B"),
    }
    if branch != "foreign":
        cards["shield"] = add(shield_three if branch=="prevented" else shield_one,"opposing-shield","hand",owner="B")
    state.players["A"].mana_pool["C"] = 5
    engine._grant_priority("A")
    engine.pump()
    session = CommanderSession(db,engine,StateProjector(db,state),initial_checkpoint=checkpoint_envelope(state))
    return session, cards


def act(session, seat, payload):
    response = session.act("pilot:"+seat,payload)
    assert response.ok,(seat,payload,response.summary)


def pass_until(session, ready):
    for _ in range(40):
        if ready():
            return
        pending = session.engine.state.pending_decision
        assert pending is not None and pending.kind=="priority",pending.kind if pending else None
        act(session,session.pending_principals()[0].removeprefix("pilot:"),{"action_id":"pass"})
    raise AssertionError("Expected priority boundary did not arrive")


def offers(session, pilot):
    return session.packet("pilot:"+pilot,full=True)["decision"]["ctx"]["legal"]["actions"]


def cast(session, pilot, source, target=None):
    rows = offers(session,pilot)
    offer = next(row["id"] for row in rows if row.get("card")==source.ref)
    payload = {"action_id":offer,"pay":"auto"}
    if target is not None:
        payload["targets"] = [target]
    act(session,pilot,payload)


def is_optional(session):
    decision = session.engine.state.pending_decision
    return decision is not None and decision.kind == "semantic.choice"


def pass_to_optional_or_idle(session):
    pass_until(session, lambda: not session.engine.state.stack or is_optional(session))


def watcher_item(session, observer):
    return next((item for item in session.engine.state.stack
                 if item.source_object_id == observer.object_id and item.kind == "triggered_ability"), None)


def detached_receipt_checks(session, trigger):
    from quorune.errors import GameRuleError
    from quorune.rules.noncombat_damage_impulse import RECEIPT, require_original_impulse_choice

    engine = session.engine
    program = engine.semantics.get(trigger.semantic_key)
    raw, = program.effects
    effect = engine._semantic_value(raw, trigger)
    child, = effect["effects"]
    assert type(child["count"]) is int
    before = authoritative_state_hash(engine.state)
    require_original_impulse_choice(engine, trigger, "A", effect)
    logical, _, zone = trigger.context["source_identity_key"].rpartition("|")
    physical, _, counter = logical.rpartition("@")
    shifted_key = f"{physical}@{int(counter)+1}|{zone}"
    altered = (
        ("substituted_dealer_incarnation", replace(trigger, context={**trigger.context, "source_identity_key":shifted_key}), "A", effect),
        ("substituted_observer_incarnation", replace(trigger, context={**trigger.context, "source_logical_object_id":trigger.context["source_logical_object_id"]+":stale"}), "A", effect),
        ("wrong_actor", trigger, "B", effect),
        ("copied_trigger_ref", replace(trigger, ref="S-grafted-original"), "A", effect),
        ("flat_amount", replace(trigger, context={**trigger.context, "amount":child["count"]+1}), "A", effect),
        ("missing_receipt", replace(trigger, context={key:value for key,value in trigger.context.items() if key!=RECEIPT}), "A", effect),
        ("flat_child_count", trigger, "A", {**effect, "effects":[{**child,"count":child["count"]+1}]}),
    )
    denied = {}
    for name, item, actor, command in altered:
        try:
            require_original_impulse_choice(engine,item,actor,command)
        except (ValueError, GameRuleError) as exc:
            denied[name] = str(exc)
        else:
            raise AssertionError(f"Forged original damage receipt accepted: {name}")
    assert authoritative_state_hash(engine.state)==before
    return denied


def finish_optional(session, cards, amount, apply, *, detached=None, interactive=False):
    pass_to_optional_or_idle(session)
    engine = session.engine
    assert is_optional(session) and engine.state.pending_decision.actors == ["A"]
    trigger = watcher_item(session,cards["watcher"])
    assert trigger is not None and trigger.context["event"] == "damage.dealt"
    assert trigger.context["amount"] == amount, trigger.context
    if detached is not None:
        detached.update(detached_receipt_checks(session, trigger))
    expected_ids = tuple(engine.state.players["A"].zones["library"])
    for principal in ("A","B","C"):
        packet = session.packet("pilot:"+principal,full=True)
        if principal != "A":
            assert packet["decision"] is None
        decision_text = json.dumps(packet["decision"])
        for object_id in expected_ids:
            assert engine.state.cards[object_id].ref not in decision_text
    held = authoritative_state_hash(engine.state)
    selection = {"action_id":"choose","choice":"apply" if apply else "decline"}
    assert not session.act("pilot:B",selection).ok and authoritative_state_hash(engine.state) == held
    assert not session.act("pilot:A",{"action_id":"choose","choice":"unoffered"}).ok
    assert authoritative_state_hash(engine.state) == held
    act(session,"A",selection)
    if interactive:
        pending = engine.state.pending_decision
        assert pending is not None and pending.kind == "replacement.order" and pending.actors == ["A"]
        assert tuple(engine.state.players["A"].zones["library"]) == expected_ids
        assert paid_access(session, cards["paid"]) is None and paid_access(session, cards["land"]) is None
        assert all(session.packet("pilot:" + principal, full=True)["decision"] is None for principal in ("B", "C"))
        choices = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        assert len(choices) == 2
        selected = next(row["id"] for row in choices if "graveyard" in row.get("label", "").casefold())
        command = {"action_id": "choose", "replacement": selected}
        before = authoritative_state_hash(engine.state)
        assert not session.act("pilot:B", command).ok and authoritative_state_hash(engine.state) == before
        act(session, "A", command)
    pass_to_optional_or_idle(session)
    assert not engine.state.stack
    return amount


def paid_access(session, card, *, owner="A"):
    engine = session.engine
    current = engine.state.cards[card.object_id]
    raw = engine._temporary_play_permission(owner,current)
    if raw is not None:
        assert raw["allow_land"] is True and raw["allow_spell"] is True and raw["without_mana_cost"] is False
    return raw


def redirect_context(session, cards, branch):
    if branch != "redirected":
        return nullcontext()
    engine = session.engine
    chosen = engine.state.cards[cards["paid"].object_id]
    redirect = ReplacementEffect(effect_id="fixture:ledger-redirection",source_id="fixture:ledger-redirection",
        label="Original move to graveyard instead of exile",
        event_kind="zone.change",replacement_class=ReplacementClass.OTHER,
        conditions={"origin":{"eq":"library"},"destination":{"eq":"exile"},"logical_object_id":{"eq":chosen.logical_object_id}},
        operations=(SetField("destination","graveyard"),))
    other = ReplacementEffect(effect_id="fixture:ledger-return-to-hand",source_id="fixture:ledger-return-to-hand",
        label="Original return to hand instead of exile",
        event_kind="zone.change",replacement_class=ReplacementClass.OTHER,
        conditions={"origin":{"eq":"library"},"destination":{"eq":"exile"},"logical_object_id":{"eq":chosen.logical_object_id}},
        operations=(SetField("destination","hand"),))
    canonical = zone_replacements.collect_zone_change_replacement_effects

    def add_original(host, **kwargs):
        return (*canonical(host, **kwargs), redirect, other)

    return patch.object(zone_replacements,"collect_zone_change_replacement_effects",add_original)


def play(db, semantics, branch, folder):
    session,cards = initial(db,semantics,branch)
    engine = session.engine
    starting = {seat:engine.state.players[seat].life for seat in ("A","B","C")}
    initial_library = tuple(engine.state.players["A"].zones["library"])
    occurrence_amounts = []
    detached = {}
    response = cards.get("shield")
    redirected = branch == "redirected"
    with redirect_context(session,cards,branch):
        if branch == "foreign":
            pass_until(session,lambda:session.pending_principals()==["pilot:B"])
            cast(session,"B",cards["major"],"C")
            pass_to_optional_or_idle(session)
            assert not engine.state.stack and not is_optional(session)
            assert engine.state.players["C"].life == starting["C"]-3
        else:
            cast(session,"A",cards["major"],"B")
            pass_until(session,lambda:session.pending_principals()==["pilot:B"])
            cast(session,"B",response)
            pass_to_optional_or_idle(session)
            if branch=="prevented":
                assert not engine.state.stack and not is_optional(session)
                assert engine.state.players["B"].life == starting["B"]
            else:
                assert engine.state.players["B"].life == starting["B"]-2
                occurrence_amounts.append(finish_optional(session,cards,2,branch!="decline",
                    detached=detached if branch=="positive" else None, interactive=redirected))
                if branch != "decline":
                    assert engine.state.players["A"].zones["library"] == list(initial_library[:-2])
                    assert engine.state.cards[cards["paid"].object_id].zone == ("graveyard" if redirected else "exile")
                    assert engine.state.cards[cards["land"].object_id].zone == "exile"
                    assert paid_access(session,cards["land"]) is not None
                    assert (paid_access(session,cards["paid"]) is None) == redirected
                    assert all(paid_access(session,card,owner="B") is None for card in (cards["land"],cards["paid"]))
                    assert paid_access(session,cards["unrelated"]) is None
                    assert paid_access(session,cards["expires"]) is None
                    if not redirected:
                        cast(session,"A",cards["paid"])
                        assert engine.state.players["A"].mana_pool["C"] == 3
                        pass_to_optional_or_idle(session)
                        assert engine.state.cards[cards["paid"].object_id].zone == "battlefield"
                        land_offer = next(row["id"] for row in offers(session,"A") if row["id"] == "play-land:"+cards["land"].ref)
                        act(session,"A",{"action_id":land_offer})
                        assert engine.state.cards[cards["land"].object_id].zone == "battlefield"
                        cast(session,"A",cards["minor"],"B")
                        occurrence_amounts.append(finish_optional(session,cards,1,True))
                        assert engine.state.players["B"].life == starting["B"]-3
                        assert engine.state.players["A"].zones["library"] == [cards["deeper"].object_id]
                        assert paid_access(session,cards["expires"]) is not None
                        old_turn = engine.state.turn_sequence
                        pass_until(session,lambda:engine.state.turn_sequence>old_turn)
                        assert paid_access(session,cards["expires"]) is None
                        assert engine.state.cards[cards["expires"].object_id].zone == "exile"
        if branch in {"decline","prevented","foreign"}:
            assert tuple(engine.state.players["A"].zones["library"]) == initial_library
            assert all(paid_access(session,cards[key]) is None for key in ("paid","land","expires"))
        record = folder / f"record-{branch}"
        session.save(record, include_review=False)
        replay = replay_record(record, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"]==authoritative_state_hash(engine.state)
    return {"branch":branch,"native_occurrence_amounts":occurrence_amounts,"detached_denials":detached,"actual_committed_zones":{
        key:engine.state.cards[cards[key].object_id].zone for key in ("paid","land","expires")
    },"paid_normal_cost_and_expiry":branch=="positive","real_replacement_reinstalled_during_replay":redirected,"replay":replay}



class NoncombatDamageImpulseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory(prefix="original-noncombat-impulse-")
        cls.addClassCleanup(directory.cleanup)
        cls.folder = Path(directory.name)
        cls.db = write_database(cls.folder)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        row = fixture_card_named(cls.db, watcher)
        ir = compile_oracle_card(row, capability_registry=cls.registry, capability_profile=profile)
        assert ir.status == "exact", [(r.kind, r.blockers) for r in ir.material_residuals]
        program = compile_card_program(cls.db, row, capability_registry=cls.registry,
                                       capability_profile=profile, trust_level="trusted")
        result = bind_card_program_runtime(program, capability_registry=cls.registry, profile=profile)
        assert result["strict_capability_ready"], result["blockers"]
        cls.ability, = (entry for entry in program.abilities if entry.event == "damage.dealt")
        wrapper, = cls.ability.effects
        child, = wrapper["effects"]
        assert wrapper["op"] == "offer_optional_effect" and child["op"] == "fixed_impulse_access"
        assert child["schema_version"] == 17 and child["duration"] == "until_end_of_turn"
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            cls.db, cls.semantics, tuple(cls.db.iter_cards()), trust_level="provisional",
            capability_registry=cls.registry, capability_profile=profile, promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def test_noncombat_impulse_uses_committed_amount_ordinary_cost_privacy_and_expiry(self):
        result = play(self.db, self.semantics, "positive", self.folder)
        self.assertEqual([2, 1], result["native_occurrence_amounts"])
        self.assertTrue(result["paid_normal_cost_and_expiry"])
        self.assertIn("flat_child_count", result["detached_denials"])
        self.assertIn("copied_trigger_ref", result["detached_denials"])

    def test_noncombat_impulse_decline_preserves_original_library(self):
        result = play(self.db, self.semantics, "decline", self.folder)
        self.assertEqual([2], result["native_occurrence_amounts"])
        self.assertEqual("library", result["actual_committed_zones"]["paid"])

    def test_noncombat_impulse_fully_prevented_damage_issues_no_offer(self):
        self.assertEqual([], play(self.db, self.semantics, "prevented", self.folder)["native_occurrence_amounts"])

    def test_noncombat_impulse_foreign_controller_cannot_supply_the_hit(self):
        self.assertEqual([], play(self.db, self.semantics, "foreign", self.folder)["native_occurrence_amounts"])

    def test_noncombat_impulse_resumes_two_replacements_and_grants_only_actual_exiles(self):
        result = play(self.db, self.semantics, "redirected", self.folder)
        self.assertEqual("graveyard", result["actual_committed_zones"]["paid"])
        self.assertEqual("exile", result["actual_committed_zones"]["land"])

    def test_noncombat_impulse_strict_binding_requires_exact_declared_owner(self):
        remaining = [key for key in self.ability.capability_dependencies if key != CAPABILITY]
        for forged in (
            replace(self.ability, event="damage.dealt.self"),
            replace(self.ability, event_condition={"field": "combat", "op": "falsy", "value": True}),
            replace(self.ability, capability_dependencies=remaining,
                    capability_closure=self.registry.closure(remaining, profile=profile).to_dict()),
        ):
            verdict = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile=profile)
            self.assertFalse(verdict["strict"])
