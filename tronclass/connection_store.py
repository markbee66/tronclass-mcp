"""Remember model connection fields with Windows per-user DPAPI encryption."""
import ctypes
import json
import os
from pathlib import Path
import sys
import tempfile


CONNECTION_PATH = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    / "TronClassAssistant" / "remote-connection.dpapi"
)
CLOUDFLARE_CONNECTION_PATH = CONNECTION_PATH.with_name("cloudflare-connection.dpapi")


class ConnectionStorageError(RuntimeError):
    """A safe storage error that contains no credential or private path."""


class _DataBlob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _crypt(data: bytes, *, decrypt=False) -> bytes:
    if sys.platform != "win32":
        raise OSError("Windows account encryption is unavailable")
    # Resolve native libraries from System32 and use current-user protection.
    crypt32 = ctypes.WinDLL("crypt32.dll", use_last_error=True, winmode=0x800)
    kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    function.argtypes = [ctypes.POINTER(_DataBlob), ctypes.c_void_p,
                         ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_uint32, ctypes.POINTER(_DataBlob)]
    function.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    output = _DataBlob()
    # CRYPTPROTECT_UI_FORBIDDEN. Do not use CRYPTPROTECT_LOCAL_MACHINE.
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise OSError("Windows account encryption failed")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        kernel32.LocalFree(output.data)


def _load_connection(path, fields) -> tuple[str, str] | None:
    try:
        encrypted = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise ConnectionStorageError("無法讀取已記住的連線設定，請清除連線後重新輸入。") from None
    try:
        record = json.loads(_crypt(encrypted, decrypt=True).decode("utf-8"))
        if (not isinstance(record, dict) or record.get("version") != 1
                or any(not isinstance(record.get(field), str) for field in fields)):
            raise ValueError("Invalid connection record")
        return tuple(record[field] for field in fields)
    except (OSError, ValueError, TypeError):
        raise ConnectionStorageError("無法讀取已記住的連線設定，請清除連線後重新輸入。") from None


def _save_connection(path, values) -> None:
    if any(not isinstance(value, str) for value in values.values()):
        raise ConnectionStorageError("無法記住連線設定，請重新輸入。")
    if not any(values.values()):
        _forget_connection(path)
        return
    temporary_path = None
    try:
        payload = json.dumps({"version": 1, **values},
                             ensure_ascii=False).encode("utf-8")
        encrypted = _crypt(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        # An interrupted or concurrent save leaves a complete old or new record.
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.stem + "-",
                                         suffix=".tmp", delete=False) as destination:
            temporary_path = Path(destination.name)
            destination.write(encrypted)
            destination.flush()
            os.fsync(destination.fileno())
        os.replace(temporary_path, path)
    except (OSError, ValueError):
        raise ConnectionStorageError("無法記住連線設定，請確認本機使用者資料夾可寫入。") from None
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass  # Any leftover temporary file contains encrypted bytes only.


def _forget_connection(path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise ConnectionStorageError("無法清除已記住的連線設定，請確認本機使用者資料夾可寫入。") from None


def load_connection() -> tuple[str, str] | None:
    return _load_connection(CONNECTION_PATH, ("base_url", "api_key"))


def save_connection(base_url: str, api_key: str) -> None:
    _save_connection(CONNECTION_PATH, {"base_url": base_url, "api_key": api_key})


def forget_connection() -> None:
    _forget_connection(CONNECTION_PATH)


def load_cloudflare_connection() -> tuple[str, str] | None:
    return _load_connection(CLOUDFLARE_CONNECTION_PATH, ("account_id", "api_token"))


def save_cloudflare_connection(account_id: str, api_token: str) -> None:
    _save_connection(CLOUDFLARE_CONNECTION_PATH, {"account_id": account_id, "api_token": api_token})


def forget_cloudflare_connection() -> None:
    _forget_connection(CLOUDFLARE_CONNECTION_PATH)
