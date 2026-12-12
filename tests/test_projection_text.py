import asyncio
import json
import unittest

from server.projection_text import projection_with_display_text
from server.spectator_delay import SpectatorDelay, SpectatorDelayBuffer


class ProjectionTextTests(unittest.TestCase):
    def test_large_token_baseline_uses_one_frame_local_copy(self):
        text = "Sacrifice this token: Draw a card.\\n" * 20
        legacy = text[:520]
        battlefield = [{"id": f"T{index}", "o": legacy, "display_v1": {"text_mode": "override", "text": text}}
                       for index in range(500)]
        unique_card = {"id": "A7", "display_v1": {"text_mode": "override", "text": "Unique " + text}}
        hidden_card = {"id": "B2", "n": "?", "fd": 1}
        original = {"type": "projection", "packet": {"mode": "full", "principal": "pilot:A", "view": "witness",
                    "state": {"players": {"A": {"bf": battlefield + [unique_card]}, "B": {"bf": [hidden_card]}}}}}
        original_wire = json.dumps(original)
        self.assertIs(original, projection_with_display_text(original, False))
        encoded = projection_with_display_text(original, True)
        self.assertEqual([legacy, text], encoded["display_texts_v1"])
        self.assertEqual("witness", encoded["packet"]["view"])
        view = encoded["packet"]["state"]["players"]
        self.assertEqual([{"text_ref": 1}] * 500,
                         [card["display_v1"]["text"] for card in view["A"]["bf"][:-1]])
        self.assertEqual([{"text_ref": 0}] * 500, [card["o"] for card in view["A"]["bf"][:-1]])
        self.assertEqual(unique_card, view["A"]["bf"][-1])
        self.assertEqual([hidden_card], view["B"]["bf"])
        self.assertEqual(original_wire, json.dumps(original))
        self.assertLess(len(json.dumps(encoded)) * 6, len(original_wire))

    def test_delta_references_follow_scalar_and_nested_replacements(self):
        text = "Temporary effective text. " * 12
        packet = {"mode": "delta", "principal": "spectator", "base": "old", "view": "new",
                  "patch": [
                      {"op": "replace", "path": "/players/A/bf/0/display_v1/text", "value": text},
                      {"op": "replace", "path": "/players/A/bf/1/display_v1",
                       "value": {"text_mode": "override", "text": text}},
                      {"op": "add", "path": "/players/A/bf/2",
                       "value": {"display_v1": {"text_mode": "override", "text": text}}},
                      {"op": "remove", "path": "/players/A/bf/3/display_v1/text"},
                      {"op": "replace", "path": "/players/A/bf/4/display_v1/text", "value": ""},
                      {"op": "replace", "path": "/players/A/bf/0/o", "value": text},
                  ]}
        wire = {"type": "projection", "packet": packet}
        encoded = projection_with_display_text(wire, True)
        self.assertEqual([text], encoded["display_texts_v1"])
        changes = encoded["packet"]["patch"]
        self.assertEqual({"text_ref": 0}, changes[0]["value"])
        self.assertEqual({"text_ref": 0}, changes[1]["value"]["text"])
        self.assertEqual({"text_ref": 0}, changes[2]["value"]["display_v1"]["text"])
        self.assertEqual(packet["patch"][3:5], changes[3:5])
        self.assertEqual({"text_ref": 0}, changes[5]["value"])
        self.assertEqual(text, packet["patch"][0]["value"])

        other = {"type": "projection", "packet": {"mode": "delta", "patch": [packet["patch"][0]]}}
        self.assertIs(other, projection_with_display_text(other, True))


class DelayedProjectionTextTests(unittest.IsolatedAsyncioTestCase):
    async def test_compacts_the_authorized_released_frame_without_touching_the_buffer(self):
        released = "Public delayed rules text. " * 15
        pending = "Future changes are still delayed. " * 15

        def capture(text):
            cards = [{"id": ref, "display_v1": {"text_mode": "override", "text": text}} for ref in ("T1", "T2")]
            return {"packet": {"mode": "full", "principal": "spectator",
                               "state": {"players": {"A": {"bf": cards}}}}}

        buffer = SpectatorDelayBuffer(5)
        buffer.capture(observed_at=10, wire=capture(released), log_rows=[])
        buffer.capture(observed_at=12, wire=capture(pending), log_rows=[])
        delay = SpectatorDelay(None, None, now=lambda: 15)
        delay._buffers["fixture"] = buffer
        authorized = False
        sent = []
        published = asyncio.Event()

        class Socket:
            async def accept(self, *, subprotocol):
                pass

            async def receive(self):
                await published.wait()
                return {"type": "websocket.disconnect"}

            async def send_json(self, frame):
                if not authorized:
                    raise AssertionError("Sent before authorization")
                sent.append(frame)
                published.set()

        def authorize():
            nonlocal authorized
            authorized = True

        await delay.serve(Socket(), "fixture", None, authorize, display_text=True)
        self.assertEqual(1, len(sent))
        self.assertEqual([released], sent[0]["display_texts_v1"])
        self.assertNotIn(pending, json.dumps(sent))
        self.assertEqual(capture(released), buffer.release(15).wire)
        self.assertEqual(capture(pending), buffer.release(17).wire)
