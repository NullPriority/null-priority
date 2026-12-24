import unittest
from copy import deepcopy

import test_repair276_hidden as hidden
from quorune.library_search_control import CONTROL_FIELD, FIND_FIELD, completed_search_election_control
from quorune.permissions import CapabilityManager
from quorune.model import Event


class Private(hidden.ElectionTests):
    test_retained_election_integrity = None

    def test_retained_scope(self):
        game, found = self.open_search(competing=True)
        principal, = game.pending_principals()
        self.chooses(game, principal.removeprefix("pilot:"), [found["A"].ref])
        game = self.replay(game, load=True)
        state = game.state
        decision = state.pending_decision
        principal, = game.pending_principals()
        grants = CapabilityManager(state)
        self.assertIsNotNone(grants.capability_for(principal))
        for key in (CONTROL_FIELD, FIND_FIELD):
            state.pending_decision = deepcopy(decision)
            del state.pending_decision.continuation[key]
            self.assertEqual([], list(grants.pending_capabilities()))
        state.pending_decision = decision
        card = state.cards[found["A"].object_id]
        card.zone = "outside"
        self.assertIsNone(grants.capability_for(principal))
        card.zone = "library"
        self.assertIsNotNone(grants.capability_for(principal))
        state.pending_decision = None
        response = {"action": "choose", "choice": decision.payload_by_actor["A"]["options"][0]["id"]}
        decision.responses["A"] = response
        check = lambda: completed_search_election_control(state, decision, "A")
        self.assertIsNotNone(check())
        for key, value in (("choice", "unoffered"), ("payer", "B"), ("actor", "B")):
            decision.responses["A"] = {**response, key: value}
            self.assertIsNone(check())

    def test_zone_history(self):
        game, _ = self.open_search()
        game.state.players["A"].stats["turn_controlled_by"] = "B"
        event = Event(1, 1, 1, "A", "main", "", "A", "card.look", "Private", {}, ["A"])
        visible = game.projector._activity_event_visible
        self.assertTrue(visible(event, "pilot:B"))
        for key in ("origin", "destination", "previous_zone", "new_zone"):
            event.details = {key: "outside"}
            self.assertFalse(visible(event, "pilot:B"))
            self.assertTrue(visible(event, "pilot:A"))


class Team(unittest.IsolatedAsyncioTestCase):
    async def test_private_handlers(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from fastapi import FastAPI, HTTPException, Request, Response
        from quorune.runtime import GameActor
        from quorune.service import GameService
        from server import table_chat as chat
        from tests.test_repair275_integrated_opening import PrivateOpening

        fixture = PrivateOpening()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        game = fixture.start()
        actor = GameActor(GameService(game))
        self.addAsyncCleanup(actor.close)
        runtime = SimpleNamespace(store=Mock(), actor=AsyncMock(return_value=actor))
        app = FastAPI()
        chat.register_table_chat_routes(app)
        routes = {route.name: route.endpoint for route in app.routes}
        humans = {s: chat.HumanGameSeat("game", s, s) for s in "ABCD"}
        runtime.store.authenticate.side_effect = lambda token: {"guest_id": token}

        async def call(seat, target=None, token=None):
            request = Request({"type": "http", "headers": [
                (b"authorization", ("Bearer " + (token or seat)).encode())
            ]})
            response = Response()
            args = dict(game_id="game", guest={"guest_id": seat}, request=request,
                        response=response, runtime=runtime)
            if target:
                body = chat.ConsultationPost(teammate=target, message="@C Keep?")
                return await routes["send_consultation"](body=body, **args)
            result = await routes["take_consultations"](**args)
            self.assertEqual(response.headers["Cache-Control"], "private, no-store")
            return result["messages"]

        before = game.state.to_dict()
        with patch.object(chat, "_sender", side_effect=lambda _, __, seat: humans[seat]), patch.object(
            chat, "current_human_game_seats", return_value=set(humans.values())
        ):
            self.assertEqual(await call("B", "A"), {"sent": True})
            with self.assertRaises(HTTPException):
                await call("C", "A")
            with self.assertRaises(HTTPException):
                await call("A", token="C")
            self.assertEqual(await call("C"), [])
            self.assertEqual(await call("A"), [{"seat": "B", "message": "@C Keep?"}])
            self.assertEqual(await call("A"), [])
        self.assertEqual(before, game.state.to_dict())
        self.assertFalse(game.commands)
