"""Local Codex match administration. Run with Windows Python -I -S -B."""

import argparse
from contextlib import ExitStack, contextmanager
import ctypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile


_TOKEN = re.compile(rb"[0-9a-f]{64}")
_MATCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{7,127}")
_ROOT = "/api/v1/operator/matches"
_ACTIONS = ("stop", "resume", "abandon")
_MAX_BLOB = 16384
_MAX_RESPONSE = 4 * 1024 * 1024
_UI_FORBIDDEN = 1


class _Rejected(Exception):
    """Only fixed client-authored diagnostics may be displayed."""


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _system(name):
    if sys.platform != "win32":
        raise _Rejected("Codex match administration requires Windows.")
    return ctypes.WinDLL(name, winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32


def _dpapi(value, *, protect):
    """No machine scope, entropy file, interactive prompt or exported plaintext."""
    crypt = _system("crypt32.dll")
    kernel = _system("kernel32.dll")
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    ptr = ctypes.POINTER(_Blob)
    fn.argtypes = [ptr, ctypes.c_void_p, ptr, ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_uint32, ptr]
    fn.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(value, len(value))
    source = _Blob(len(value), ctypes.addressof(buf))
    result = _Blob()
    try:
        ok = fn(ctypes.byref(source), None, None, None, None, _UI_FORBIDDEN,
                ctypes.byref(result))
        if not ok or not result.data or not 0 < result.size <= _MAX_BLOB:
            raise _Rejected("Windows could not access the Codex credential.")
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(source.data, 0, source.size)
        if result.data:
            ctypes.memset(result.data, 0, result.size)
            kernel.LocalFree(result.data)


def _local_app_data():
    # Current user's actual known folder, independent of inherited environment.
    get_folder = _system("shell32.dll").SHGetFolderPathW
    get_folder.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_uint32, ctypes.c_wchar_p]
    get_folder.restype = ctypes.c_long
    buf = ctypes.create_unicode_buffer(260)
    if get_folder(None, 0x1C, None, 0, buf) != 0:  # CSIDL_LOCAL_APPDATA
        raise _Rejected("Local application data is unavailable.")
    path = Path(buf.value)
    drive_type = _system("kernel32.dll").GetDriveTypeW
    drive_type.argtypes = [ctypes.c_wchar_p]
    drive_type.restype = ctypes.c_uint32
    if (not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:", path.drive)
            or ".." in path.parts or drive_type(path.anchor) != 3):
        raise _Rejected("A fixed local profile directory is required.")
    return path


def _check_directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise _Rejected("Unsafe credential directory.")
    try:
        (path / ".git").lstat()
    except FileNotFoundError:
        return
    raise _Rejected("The Codex credential cannot be stored inside Git.")


@contextmanager
def _hold_directory(path):
    """Deny rename/deletion while using the validated path. Never follow junctions."""
    kernel = _system("kernel32.dll")
    create = kernel.CreateFileW
    create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                       ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    create.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    # Read attributes, share reads and writes only, OPEN_EXISTING,
    # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT.
    handle = create(str(path), 0x80, 3, None, 3, 0x02200000, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise _Rejected("Could not secure the credential directory.")
    try:
        _check_directory(path)
        yield
    finally:
        kernel.CloseHandle(handle)


@contextmanager
def _storage(*, create):
    folder = _local_app_data()
    with ExitStack() as stack:
        _check_directory(Path(folder.anchor))
        for parent in (*reversed(folder.parents[:-1]), folder):
            stack.enter_context(_hold_directory(parent))
        for name in ("NullPriority", "MatchOperator"):
            folder = folder / name
            if create:
                try:
                    folder.mkdir(mode=0o700)
                except FileExistsError:
                    pass  # Validate the existing directory without following reparse points.
            stack.enter_context(_hold_directory(folder))
        if folder.resolve(strict=True) != folder or folder.is_relative_to(Path(__file__).resolve().parents[1]):
            raise _Rejected("Unsafe credential location.")
        yield folder / "codex.dpapi"


def _publish(path, encrypted):
    # Windows rename fails if the destination exists, including concurrent init.
    if sys.platform != "win32":
        raise _Rejected("Windows credential storage is required.")
    temporary = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temporary:
            if temporary.write(encrypted) != len(encrypted):
                raise _Rejected("Could not save the Codex credential.")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.rename(temporary.name, path)
    except BaseException:
        Path(temporary.name).unlink(missing_ok=True)
        raise


def _initialize():
    with _storage(create=True) as path:
        try:
            path.lstat()
        except FileNotFoundError:
            pass
        else:
            raise _Rejected("Codex credential already exists. Nothing changed.")
        value = secrets.token_hex(32).encode("ascii")
        encrypted = _dpapi(value, protect=True)
        if not _TOKEN.fullmatch(value) or value in encrypted:
            raise _Rejected("Windows credential protection failed.")
        _publish(path, encrypted)


def _credential():
    with _storage(create=False) as path:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not 0 < info.st_size <= _MAX_BLOB):
            raise _Rejected("Invalid Codex credential file.")
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if not os.path.samestat(info, opened) or opened.st_nlink != 1:
                raise _Rejected("Codex credential changed while opening.")
            encrypted = stream.read(_MAX_BLOB + 1)
        if len(encrypted) != info.st_size:
            raise _Rejected("Incomplete Codex credential.")
    value = _dpapi(encrypted, protect=False)
    if not _TOKEN.fullmatch(value):
        raise _Rejected("Invalid Codex credential.")
    return value


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # The default diagnostic includes untrusted argument text.
        self.exit(2, "Invalid operator arguments. See --help.\n")


def _arguments(argv):
    parser = _Parser(prog="match_operator", allow_abbrev=False,
                     description="Codex local match administration")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "fingerprint", "list"):
        commands.add_parser(name, allow_abbrev=False)
    for name in ("show", "spectate", *_ACTIONS):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("game_id")
        if name == "abandon":
            sub.add_argument("--confirm", required=True, metavar="GAME_ID", action="append",
                             help="Repeat the complete match ID to permanently end the match.")
    return parser.parse_args(argv)


def _route(args):
    if args.command == "list":
        return "GET", _ROOT
    if args.command not in ("show", "spectate", *_ACTIONS) or not _MATCH.fullmatch(args.game_id):
        raise _Rejected("Invalid match ID or operation.")
    if args.command == "abandon" and args.confirm != [args.game_id]:
        raise _Rejected("Abandon requires --confirm with the identical full match ID.")
    path = _ROOT + "/" + args.game_id
    if args.command != "show":
        path += "/" + args.command
    return ("POST" if args.command in _ACTIONS else "GET"), path


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise _Rejected("Ambiguous operator response.")
    return obj


def _request(args, token):
    method, path = _route(args)
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token.decode("ascii")}
    body = None
    if method == "POST":
        headers["Content-Type"] = "application/json"
        body = b"{}"
    # Direct connection only. No proxies, redirects, cookie state or retries.
    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=10)
    try:
        conn.set_debuglevel(0)
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            message = {
                401: "Codex authentication failed.",
                403: "Operator access denied.",
                404: "Operator service or match not found.",
                409: "Match unavailable for this operation.",
                429: "Operator service busy.",
                503: "Operator service unavailable.",
            }.get(response.status, "Operator request refused.")
            raise _Rejected(message)
        if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise _Rejected("Invalid operator response type.")
        payload = response.read(_MAX_RESPONSE + 1)
        if len(payload) > _MAX_RESPONSE:
            raise _Rejected("Operator response too large.")
        return json.loads(payload.decode("utf-8"), object_pairs_hook=_object)
    finally:
        conn.close()


def _fields(obj, fields, *, nested=()):
    if (not isinstance(obj, dict) or not obj.keys() <= set(fields.split())
            or any(isinstance(v, (dict, list)) for k, v in obj.items() if k not in nested)):
        raise _Rejected("Unexpected fields in the operator response.")


def _game(game):
    _fields(game, "game_id status created_at updated_at format_profile visibility seat_count "
                  "state_revision kind topic practice participants online_window_seconds "
                  "can_spectate turn_sequence active_player phase step", nested=("participants",))
    if not _MATCH.fullmatch(game["game_id"]) or not isinstance(game["status"], str):
        raise _Rejected("Invalid match summary.")
    if not isinstance(game.get("participants", []), list):
        raise _Rejected("Invalid participant list.")
    game.pop("online_window_seconds", None)
    for person in game.get("participants", []):
        _fields(person, "seat name kind host departed online")
        person.pop("online", None)
        person.pop("kind", None)


def _spectator(packet):
    _fields(packet, "principal mode decision view_revision state", nested=("state",))
    if packet["principal"] != "spectator" or packet["mode"] != "full" or packet["decision"] is not None:
        raise _Rejected("The server did not return a public board.")
    state = packet["state"]
    _fields(state, "players turn stack stack_n", nested=("players", "turn", "stack"))
    _fields(state["turn"], "seq active phase step priority number")
    if not isinstance(state["stack"], list):
        raise _Rejected("Invalid public stack.")
    for item in state["stack"]:
        _fields(item, "kind ctl label")
    for player in state["players"].values():
        _fields(player, "life poison energy in hand_n lib_n bf_n gy_n ex_n cmd_n bf cmd", nested=("bf", "cmd"))
        for zone in ("bf", "cmd"):
            if not isinstance(player[zone], list):
                raise _Rejected("Invalid public zone.")
            for card in player[zone]:
                if card.get("fd") or card.get("n") == "?":
                    _fields(card, "fd n tap")
                    if card["n"] != "?":
                        raise _Rejected("Invalid face-down card.")
                else:
                    _fields(card, "n cid face tok tap dmg cmd t p q ctr", nested=("ctr",))
                    counters = card.get("ctr", {})
                    if not isinstance(counters, dict) or any(type(n) is not int for n in counters.values()):
                        raise _Rejected("Invalid public counters.")


def _validate(args, data):
    if args.command == "list":
        _fields(data, "games", nested=("games",))
        if not isinstance(data["games"], list):
            raise _Rejected("Invalid match list.")
        for game in data["games"]:
            _game(game)
        return
    game = data["game"]
    _game(game)
    if game["game_id"] != args.game_id:
        raise _Rejected("The server returned a different match.")
    if args.command == "spectate":
        _fields(data, "game snapshot_id packet", nested=("game", "packet"))
        if not re.fullmatch(r"[0-9a-f]{64}", data["snapshot_id"]):
            raise _Rejected("Invalid board snapshot.")
        _spectator(data["packet"])
    elif args.command == "show":
        _fields(data, "game permissions", nested=("game", "permissions"))
        if not isinstance(data["permissions"], list) or not set(data["permissions"]) <= {
            "match.abandon", "match.pause", "match.resume",
        }:
            raise _Rejected("Unexpected operator permissions.")
    else:
        _fields(data, "game", nested=("game",))
        _fields(game, "game_id status")


def main(argv=None):
    args = _arguments(argv)
    try:
        if args.command == "init":
            _initialize()
            print("Codex credential initialized for this Windows user.")
        elif args.command == "fingerprint":
            print(hashlib.sha256(_credential()).hexdigest())
        else:
            _route(args)  # Reject invalid identifiers and missing confirmation before DPAPI.
            token = _credential()
            data = _request(args, token)
            _validate(args, data)
            output = json.dumps(data, ensure_ascii=True, allow_nan=False, sort_keys=True)
            if token.decode("ascii") in output.lower() or hashlib.sha256(token).hexdigest() in output.lower():
                raise _Rejected("Unsafe operator response.")
            print(output)
        return 0
    except _Rejected as exc:
        print(str(exc), file=sys.stderr)
    except Exception:
        # OS and HTTP exceptions can carry private paths, request headers or server bytes.
        print("Codex operation failed. Check the local credential and service. "
              "Verify match status before retrying an action.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
