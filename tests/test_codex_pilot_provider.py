from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from server import codex_pilot_provider as owner


_THREAD = "019b0000-0000-7000-8000-000000000001"
_TURN = "019b0000-0000-7000-8000-000000000002"
_FOREIGN = "019b0000-0000-7000-8000-000000000003"
_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["action_index", "choices_json"],
           "properties": {"action_index": {"type": "integer"}, "choices_json": {"type": "string"}}}


class Transcript:
    def __init__(self, work, *, fast=True, thread_change=None, text=None, extra_event=None):
        self.work = work
        self.fast = fast
        self.thread_change = thread_change or {}
        self.text = text or '{"action_index": 0, "choices_json": "{}"}'
        self.extra_event = extra_event
        self.calls = []

    def request(self, method, params, *, events=None):
        self.calls.append((method, params))
        if method == "model/list":
            return {"data": [{"model": "test-model", "displayName": "Test model", "hidden": False,
                              "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "high"}],
                              "defaultServiceTier": None, "serviceTiers": [
                                  {"id": "ultrafast", "name": "Ultrafast"},
                              ] if self.fast else []}], "nextCursor": None}
        if method in {"thread/start", "thread/resume"}:
            return {"thread": {"id": _THREAD, "ephemeral": False}, "model": "test-model", "modelProvider": "openai",
                    "reasoningEffort": params["config"]["model_reasoning_effort"], "serviceTier": params["serviceTier"],
                    "approvalPolicy": "never", "sandbox": {"type": "readOnly", "networkAccess": False},
                    "cwd": str(self.work), **self.thread_change}
        if method == "turn/start":
            if self.extra_event:
                events.append(self.extra_event)
            events.append({"method": "item/completed", "params": {"threadId": _THREAD, "turnId": _TURN,
                           "item": {"type": "agentMessage", "text": self.text, "phase": "final_answer"}}})
            return {"turn": {"id": _TURN, "status": "inProgress"}}
        raise AssertionError(method)

    def receive(self):
        return {"method": "turn/completed", "params": {"threadId": _THREAD,
                "turn": {"id": _TURN, "status": "completed", "error": None}}}


class CodexPilotProviderTests(unittest.TestCase):
    def setUp(self):
        base = TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.work = Path(base.name).resolve()
        self.provider = owner.CodexPilotProvider(self.work / "codex.exe")

    def use(self, **kwargs):
        app = Transcript(self.work, **kwargs)

        @contextmanager
        def session():
            yield app, self.work

        self.provider._session = session
        return app

    def choose(self, **kwargs):
        return self.provider.choose(**{"prompt": "fixture", "schema": _SCHEMA, "model": "test-model",
                                       "reasoning_effort": "high", "ultrafast": False, "thread_id": None, **kwargs})

    def test_native_catalog_exact_tier_and_standard_and_ultrafast_calls(self):
        app = self.use()
        self.assertEqual([{"id": "test-model", "label": "Test model", "reasoning_efforts": ["low", "high"],
                           "ultrafast": True}], self.provider.catalog())
        self.assertEqual(({"action_index": 0, "choices_json": "{}"}, _THREAD), self.choose())
        self.assertEqual("thread/start", app.calls[-2][0])
        self.assertFalse(app.calls[-2][1]["ephemeral"])
        self.assertEqual("default", app.calls[-2][1]["serviceTier"])
        self.assertEqual("default", app.calls[-1][1]["serviceTier"])
        self.assertEqual(("high", "test-model", _SCHEMA), tuple(app.calls[-1][1][key] for key in
                         ("effort", "model", "outputSchema")))
        self.choose(ultrafast=True, thread_id=_THREAD, reasoning_effort="low")
        self.assertEqual("thread/resume", app.calls[-2][0])
        self.assertEqual(_THREAD, app.calls[-2][1]["threadId"])
        self.assertEqual("ultrafast", app.calls[-2][1]["serviceTier"])
        self.assertEqual("ultrafast", app.calls[-1][1]["serviceTier"])
        self.assertEqual("low", app.calls[-1][1]["effort"])
        self.choose(thread_id=_THREAD)
        self.assertEqual("default", app.calls[-2][1]["serviceTier"])
        self.assertEqual("default", app.calls[-1][1]["serviceTier"])

    def test_invalid_availability_never_starts_a_turn(self):
        for settings in ({"ultrafast": True}, {"reasoning_effort": "maximum"}, {"model": "other-model"}):
            with self.subTest(settings=settings):
                app = self.use(fast=False)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose(**settings)
                self.assertEqual(["model/list"], [method for method, _ in app.calls])

    def test_wrong_thread_effort_model_or_tier_never_starts_a_turn(self):
        for change in ({"thread": {"id": _FOREIGN, "ephemeral": False}}, {"model": "different-model"},
                       {"serviceTier": "ultrafast"}, {"reasoningEffort": "low"},
                       {"sandbox": {"type": "readOnly", "networkAccess": True}},
                       {"instructionSources": ["unexpected"]}):
            with self.subTest(change=change):
                app = self.use(thread_change=change)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose(thread_id=_THREAD)
                self.assertEqual(["model/list", "thread/resume"], [method for method, _ in app.calls])

    def test_tools_crossed_instances_reroutes_and_structured_extensions_fail_closed(self):
        for event in (
            {"method": "item/started", "params": {"threadId": _THREAD, "turnId": _TURN,
                                                  "item": {"type": "mcpToolCall"}}},
            {"method": "item/agentMessage/delta", "params": {"threadId": _THREAD, "turnId": _FOREIGN}},
            {"method": "item/agentMessage/delta", "params": {"threadId": _FOREIGN, "turnId": _TURN}},
            {"method": "model/rerouted", "params": {}},
            {"method": "item/commandExecution/outputDelta", "params": {}},
            {"method": "turn/plan/updated", "params": {}},
            {"method": "item/completed", "params": {"threadId": _THREAD, "turnId": _TURN,
                                                    "item": {"type": "plan"}}},
        ):
            with self.subTest(event=event):
                self.use(extra_event=event)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose()
        for text in ('{"action_index": true, "choices_json":"{}"}', '{"action_index":0, "choices_json":"{}", "x":1}',
                     '{"action_index":0, "action_index":1, "choices_json":"{}"}',
                     '{"action_index":NaN, "choices_json":"{}"}', '```json\n{}\n```'):
            with self.subTest(text=text):
                self.use(text=text)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose()

    def test_closed_schema_and_prompt_bound_are_validated_before_opening_transport(self):
        app = self.use()
        for settings in ({"schema": {**_SCHEMA, "additionalProperties": True}},
                         {"schema": {**_SCHEMA, "required": ["action_index"]}},
                         {"prompt": "\u2603" * 10_000}, {"thread_id": "not-an-id"}):
            with self.subTest(settings=list(settings)):
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose(**settings)
        self.assertEqual([], app.calls)

    def test_child_arguments_managed_configuration_and_environment(self):
        (self.work / "config.toml").write_text("[mcp_servers.fixture]\ncommand='unused'\n", encoding="utf-8")
        args = owner._text_arguments(self.work / "codex.exe", self.work)
        self.assertNotIn("--enable", args)
        self.assertIn("mcp_servers.fixture.enabled=false", args)
        disabled = {args[index + 1] for index, value in enumerate(args) if value == "--disable"}
        self.assertTrue(set((*owner._DISABLED_FEATURES, *owner._TOOL_FEATURES)) <= disabled)
        config = {"model_provider": "openai", "web_search": "disabled", "features": dict.fromkeys(disabled, False),
                  "mcp_servers": {"fixture": {"enabled": False}}}
        owner._check_settings(config)
        for change in ({"openai_base_url": "https://external.invalid/v1"},
                       {"mcp_servers": {"fixture": {"enabled": True}}},
                       {"features": {**config["features"], "image_generation": True}}):
            with self.subTest(change=list(change)):
                with self.assertRaises(owner.CodexPilotProviderError):
                    owner._check_settings({**config, **change})
        with patch.dict(owner.os.environ, {"OPENAI_API_KEY": "unused-fixture", "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE": "unused"}):
            environment = owner._child_environment(self.work)
        self.assertEqual(str(self.work), environment["CODEX_HOME"])
        self.assertNotIn("OPENAI_API_KEY", environment)
        self.assertNotIn("QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE", environment)

    def test_non_chatgpt_session_stops_before_catalog_or_turn(self):
        self.provider.binary.touch()
        app = Mock()
        app.request.side_effect = [{}, {"account": {"type": "apiKey", "private": "synthetic-detail"}}]
        with (patch.object(owner.subprocess, "Popen") as launch, patch.object(owner, "_AppServer", return_value=app),
              patch.dict(owner.os.environ, {"CODEX_HOME": str(self.work), "OPENAI_API_KEY": "unused"})):
            with self.assertRaisesRegex(owner.CodexPilotProviderError, "managed ChatGPT sign-in") as rejected:
                self.provider.catalog()
        self.assertNotIn("synthetic-detail", str(rejected.exception))
        self.assertEqual(["initialize", "account/read"], [call.args[0] for call in app.request.call_args_list])
        self.assertNotIn("OPENAI_API_KEY", launch.call_args.kwargs["env"])
        app.close.assert_called_once()
