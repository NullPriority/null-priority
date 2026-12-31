"""No live DPAPI, credentials, match state, socket or filesystem writes."""

from contextlib import nullcontext, redirect_stderr, redirect_stdout
import ctypes
from hashlib import sha256
import io
import json
from pathlib import Path, PureWindowsPath
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from scripts import match_operator as client


_FAKE = "ab" * 32
_CIPHER = b"synthetic protected bytes"
_ID = "Demo_match-01"
_GAME = {"game_id": _ID, "status": "active"}
_BASE = "/api/v1/operator/matches"


def _invoke(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = client.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, stdout.getvalue(), stderr.getvalue()


def _board():
    return {
        "game": dict(_GAME), "snapshot_id": "1" * 64,
        "packet": {
            "principal": "spectator", "mode": "full", "decision": None, "view_revision": 4,
            "state": {
                "players": {"A": {"life": 20, "bf": [{"fd": 1, "n": "?"}], "cmd": [], "hand_n": 3}},
                "turn": {"active": "A", "step": "upkeep"}, "stack": [], "stack_n": 0,
            },
        },
    }


class MatchOperatorStorageTests(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch.object(client.http.client, "HTTPConnection"))
        self.entropy = self.enterContext(patch.object(client.secrets, "token_hex", return_value=_FAKE))
        self.system = self.enterContext(patch.object(client, "_system"))

    def tearDown(self):
        self.http.assert_not_called()

    def test_match_operator_uses_current_user_and_forbids_dpapi_ui(self):
        crypt, kernel = Mock(), Mock()
        self.system.side_effect = {"crypt32.dll": crypt, "kernel32.dll": kernel}.__getitem__
        for protect in (True, False):
            source, output = (_FAKE.encode(), _CIPHER) if protect else (_CIPHER, _FAKE.encode())
            storage = ctypes.create_string_buffer(output, len(output))

            def transform(raw, description, entropy, reserved, prompt, flags, result):
                self.assertEqual(ctypes.string_at(raw._obj.data, raw._obj.size), source)
                self.assertEqual((description, entropy, reserved, prompt, flags), (None, None, None, None, 1))
                result._obj.data = ctypes.addressof(storage)
                result._obj.size = len(output)
                return 1

            operation = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
            operation.side_effect = transform
            self.assertEqual(client._dpapi(source, protect=protect), output)
            operation.assert_called_once()
            self.assertEqual(storage.raw, bytes(len(output)))
            kernel.LocalFree.assert_called_with(ctypes.addressof(storage))
        self.assertEqual(kernel.LocalFree.call_count, 2)

    def test_match_operator_known_folder_ignores_environment_and_requires_fixed_drive(self):
        shell, kernel = Mock(), Mock()
        self.system.side_effect = {"shell32.dll": shell, "kernel32.dll": kernel}.__getitem__
        selected = r"C:\Users\Example\AppData\Local"

        def locate(window, folder, token, flags, output):
            self.assertEqual((window, folder, token, flags), (None, 0x1C, None, 0))
            output.value = selected
            return 0

        self.enterContext(patch.dict(client.os.environ, {"LOCALAPPDATA": "unsafe-relative"}))
        self.enterContext(patch.object(client, "Path", PureWindowsPath))
        shell.SHGetFolderPathW.side_effect = locate
        kernel.GetDriveTypeW.return_value = 3
        self.assertEqual(client._local_app_data(), PureWindowsPath(selected))
        kernel.GetDriveTypeW.return_value = 4
        with self.assertRaises(client._Rejected):
            client._local_app_data()
        kernel.GetDriveTypeW.return_value = 3
        for selected in ("relative", r"\\server\profile", r"C:\directory\..\escape"):
            with self.assertRaises(client._Rejected):
                client._local_app_data()

    def test_match_operator_init_stores_only_protected_bytes_once(self):
        path = Mock()
        path.lstat.side_effect = [FileNotFoundError(), Mock()]
        self.enterContext(patch.object(client, "_storage", side_effect=lambda **kw: nullcontext(path)))
        protect = self.enterContext(patch.object(client, "_dpapi", return_value=_CIPHER))
        publish = self.enterContext(patch.object(client, "_publish"))
        first = _invoke("init")
        second = _invoke("init")
        self.assertEqual((first[0], second[0]), (0, 1))
        self.entropy.assert_called_once_with(32)
        protect.assert_called_once_with(_FAKE.encode(), protect=True)
        publish.assert_called_once_with(path, _CIPHER)
        for value in (_FAKE, sha256(_FAKE.encode()).hexdigest(), _CIPHER.decode()):
            self.assertNotIn(value, str((first, second)))

    def test_match_operator_publish_flushes_then_refuses_a_concurrent_creator(self):
        temporary = MagicMock()
        temporary.name = "temporary.bin"
        temporary.write.return_value = len(_CIPHER)
        target = Path("codex.dpapi")
        self.enterContext(patch.object(client.sys, "platform", "win32"))
        create = self.enterContext(patch.object(client.tempfile, "NamedTemporaryFile", return_value=temporary))
        sync = self.enterContext(patch.object(client.os, "fsync"))
        rename = self.enterContext(patch.object(client.os, "rename", side_effect=FileExistsError()))
        unlink = self.enterContext(patch.object(Path, "unlink", autospec=True))
        with self.assertRaises(FileExistsError):
            client._publish(target, _CIPHER)
        create.assert_called_once_with(dir=target.parent, delete=False)
        temporary.write.assert_called_once_with(_CIPHER)
        temporary.flush.assert_called_once()
        sync.assert_called_once_with(temporary.fileno.return_value)
        rename.assert_called_once_with(temporary.name, target)
        unlink.assert_called_once_with(Path(temporary.name), missing_ok=True)


    def test_match_operator_fingerprint_is_only_sha256_of_ascii_bearer(self):
        info = SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=1, st_size=len(_CIPHER),
                               st_dev=1, st_ino=5, st_file_attributes=0)
        path = MagicMock()
        path.lstat.return_value = info
        stream = path.open.return_value.__enter__.return_value
        stream.read.return_value = _CIPHER
        self.enterContext(patch.object(client, "_storage", side_effect=lambda **kw: nullcontext(path)))
        self.enterContext(patch.object(client.os, "fstat", return_value=info))
        decrypt = self.enterContext(patch.object(client, "_dpapi", return_value=_FAKE.encode()))
        self.assertEqual(_invoke("fingerprint"), (0, sha256(_FAKE.encode()).hexdigest() + "\n", ""))
        decrypt.assert_called_once_with(_CIPHER, protect=False)
        for bad in (b"", b"0" * 63, b"A" * 64, b"z" * 64, _FAKE.encode() + b"\n"):
            decrypt.return_value = bad
            code, out, err = _invoke("fingerprint")
            self.assertEqual((code, out), (1, ""))
            self.assertNotIn(_FAKE, err)
        self.entropy.assert_not_called()

    def test_match_operator_rejects_links_reparse_points_and_git(self):
        directory = MagicMock()
        directory.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0)
        with self.assertRaises(client._Rejected):
            client._check_directory(directory)  # .git exists
        marker = directory.__truediv__.return_value
        marker.lstat.side_effect = FileNotFoundError()
        client._check_directory(directory)
        directory.lstat.return_value.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
        with self.assertRaises(client._Rejected):
            client._check_directory(directory)
        path = MagicMock()
        self.enterContext(patch.object(client, "_storage", side_effect=lambda **kw: nullcontext(path)))
        for mode, links, attr, size in (
            (stat.S_IFLNK, 1, 0, 10), (stat.S_IFREG, 2, 0, 10),
            (stat.S_IFREG, 1, stat.FILE_ATTRIBUTE_REPARSE_POINT, 10),
            (stat.S_IFREG, 1, 0, 0), (stat.S_IFREG, 1, 0, client._MAX_BLOB + 1),
        ):
            path.lstat.return_value = SimpleNamespace(st_mode=mode, st_nlink=links,
                                                     st_file_attributes=attr, st_size=size)
            self.assertEqual(_invoke("fingerprint")[0], 1)
        path.open.assert_not_called()
        self.system.assert_not_called()


class MatchOperatorRequestTests(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch.object(client.http.client, "HTTPConnection"))
        self.conn = self.http.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = "application/json; charset=utf-8"
        self.key = self.enterContext(patch.object(client, "_credential", return_value=_FAKE.encode()))
        self.enterContext(patch.object(client, "_system", side_effect=AssertionError("unexpected DPAPI")))
        self.enterContext(patch.dict(client.os.environ, {
            "HTTP_PROXY": "http://invalid.example", "MATCH_OPERATOR_PORT": "9999",
            "MATCH_OPERATOR_HOST": "other.invalid", "LOCALAPPDATA": "relative",
        }))

    def test_match_operator_exact_loopback_routes_headers_and_action_bodies(self):
        for command, suffix, response in (
            ("list", "", {"games": [_GAME]}),
            ("show", "/" + _ID, {"game": _GAME, "permissions": ["match.pause"]}),
            ("spectate", "/" + _ID + "/spectate", _board()),
            ("stop", "/" + _ID + "/stop", {"game": dict(_GAME, status="paused")}),
            ("resume", "/" + _ID + "/resume", {"game": _GAME}),
            ("abandon", "/" + _ID + "/abandon", {"game": dict(_GAME, status="aborted")}),
        ):
            with self.subTest(command=command):
                self.http.reset_mock()
                self.response.read.return_value = json.dumps(response).encode()
                args = [command] if not suffix else [command, _ID]
                if command == "abandon":
                    args.extend(["--confirm", _ID])
                code, out, err = _invoke(*args)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(json.loads(out), response)
                self.http.assert_called_once_with("127.0.0.1", 8000, timeout=10)
                self.conn.set_debuglevel.assert_called_once_with(0)
                headers = {"Authorization": "Bearer " + _FAKE, "Accept": "application/json"}
                post = command in ("stop", "resume", "abandon")
                if post:
                    headers["Content-Type"] = "application/json"
                self.conn.request.assert_called_once_with(
                    "POST" if post else "GET", _BASE + suffix, body=b"{}" if post else None, headers=headers,
                )
                self.conn.close.assert_called_once()


    def test_match_operator_rejects_ambiguous_commands_before_reading_secrets(self):
        for args in (
            ("show", "../games"), ("stop", "game1234/stop"), ("show", "game1234?x=1"),
            ("show", "game1234%2f"), ("stop", "game1234\n"), ("resume", "game1234#id"),
            ("spectate", "ABC1234"), ("stop", "A" * 129), ("list", "--token", _FAKE),
            ("list", "--host", "remote"), ("list", "--port", "9000"), ("delete", _ID),
            ("abandon", _ID), ("abandon", _ID, "--confirm", _ID.lower()),
            ("abandon", _ID, "--confirm", _ID, "--confirm", _ID),
            ("abandon", _ID, "--conf", _ID),
        ):
            code, out, err = _invoke(*args)
            self.assertNotEqual(code, 0)
            self.assertEqual(out, "")
            self.assertNotIn(_FAKE, err)
        self.http.assert_not_called()
        self.key.assert_not_called()

    def test_match_operator_never_redirects_retries_or_displays_server_errors(self):
        self.response.reason = _FAKE
        self.response.read.return_value = _FAKE.encode()
        for status in (301, 302, 307, 308, 401, 403, 404, 409, 422, 429, 500, 503):
            self.http.reset_mock()
            self.response.status = status
            code, out, err = _invoke("stop", _ID)
            self.assertEqual((code, out), (1, ""))
            self.assertNotIn(_FAKE, err)
            self.response.read.assert_not_called()
            self.response.getheader.assert_not_called()
            self.http.assert_called_once()
            self.conn.request.assert_called_once()
            self.conn.close.assert_called_once()
        self.http.reset_mock()
        self.conn.getresponse.side_effect = OSError("Authorization: Bearer " + _FAKE)
        code, out, err = _invoke("resume", _ID)
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn(_FAKE, err)
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()


    def test_match_operator_omits_online_account_metadata_and_rejects_nested_values(self):
        player = {"name": "Ann", "seat": "A", "kind": "guest", "online": True}
        data = {"games": [dict(_GAME, participants=[player], online_window_seconds=15)]}
        self.response.read.return_value = json.dumps(data).encode()
        code, out, _ = _invoke("list")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"games": [dict(_GAME, participants=[{"name": "Ann", "seat": "A"}])]})
        player["name"] = {"secret": _FAKE}
        self.response.read.return_value = json.dumps(data).encode()
        self.assertEqual(_invoke("list")[:2], (1, ""))
        board = _board()
        zone = board["packet"]["state"]["players"]["A"]["bf"]
        zone.append({"n": "Bear", "ctr": {"+1/+1": 1}})
        self.response.read.return_value = json.dumps(board).encode()
        self.assertEqual(_invoke("spectate", _ID)[0], 0)
        zone[-1]["ctr"]["+1/+1"] = {"private": "hidden"}
        self.response.read.return_value = json.dumps(board).encode()
        self.assertEqual(_invoke("spectate", _ID)[:2], (1, ""))

    def test_match_operator_withholds_untrusted_boards_and_echoed_credentials(self):
        for key, value in (
            ("principal", "A"), ("mode", "delta"), ("decision", {"id": _FAKE}),
            ("private", "hidden"), ("defs", []),
        ):
            board = _board()
            board["packet"][key] = value
            self.response.read.return_value = json.dumps(board).encode()
            self.assertEqual(_invoke("spectate", _ID)[:2], (1, ""))
        for field in ("hand", "lib", "gy", "ex"):
            board = _board()
            board["packet"]["state"]["players"]["A"][field] = ["hidden"]
            self.response.read.return_value = json.dumps(board).encode()
            self.assertEqual(_invoke("spectate", _ID)[:2], (1, ""))
        board = _board()
        board["packet"]["state"]["players"]["A"]["bf"][0]["n"] = "hidden"
        self.response.read.return_value = json.dumps(board).encode()
        self.assertEqual(_invoke("spectate", _ID)[:2], (1, ""))
        for value in (_FAKE, sha256(_FAKE.encode()).hexdigest()):
            self.response.read.return_value = json.dumps({"games": [dict(_GAME, topic=value)]}).encode()
            code, out, err = _invoke("list")
            self.assertEqual((code, out), (1, ""))
            self.assertNotIn(value, err)
        for value in (b'{"games":[],"games":[]}', b"not json", b" " * (client._MAX_RESPONSE + 1)):
            self.response.read.return_value = value
            self.assertEqual(_invoke("list")[:2], (1, ""))
        self.response.read.return_value = json.dumps({"game": dict(_GAME, game_id="other_id")}).encode()
        self.assertEqual(_invoke("stop", _ID)[:2], (1, ""))


if __name__ == "__main__":
    unittest.main()
