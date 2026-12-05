"""Exercise native startup dependencies in a fresh process under Windows policy."""
import subprocess
import sys


def test_mcp_and_native_dependencies_work_in_a_fresh_process():
    script = """
import _cffi_backend
import pandas as pd
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from mcp import Client
from mcp.server import MCPServer

cipher = AESGCM(bytes(range(32)))
nonce = bytes(range(12))
message = b"fake-runtime-check"
encrypted = cipher.encrypt(nonce, message, b"fixture")
assert cipher.decrypt(nonce, encrypted, b"fixture") == message
assert pd.DataFrame({"minutes": [45, 75]})["minutes"].sum() == 120
assert Client and MCPServer
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", script], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stdout + result.stderr
