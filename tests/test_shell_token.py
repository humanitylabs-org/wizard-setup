"""The setup page sends the shell token to the Agent Service when the browser boundary is on (wizard-os#133)."""
import asyncio
import importlib.util
import tempfile
from pathlib import Path


def load_server():
    spec = importlib.util.spec_from_file_location("wizard_setup_server_boundary_test",
                                                  Path(__file__).resolve().parents[1] / "server.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sent_headers(server, token_text):
    with tempfile.TemporaryDirectory() as d:
        server.SHELL_TOKEN_FILE = Path(d) / "browser-boundary" / "shell-token"
        if token_text is not None:
            server.SHELL_TOKEN_FILE.parent.mkdir()
            server.SHELL_TOKEN_FILE.write_text(token_text)
        seen = {}

        async def fake_request(method, url, body, headers, timeout):
            seen.update(url=url, headers=dict(headers))
            return 200, {}

        server._request = fake_request
        asyncio.run(server.shell("GET", server.PRIVATE_FIRST_STATE, headers={"Origin": "http://x"}))
        return seen


def test_setup_sends_the_shell_token():
    server = load_server()
    token = "ab" * 32
    got = sent_headers(server, token + "\n")
    assert got["headers"].get("X-Wizard-Shell-Token") == token, got
    assert got["headers"]["Origin"] == "http://x" and got["url"].startswith(server.SHELL_ORIGIN), got
    assert "X-Wizard-Shell-Token" not in sent_headers(server, None)["headers"]          # no token file: no header
    assert "X-Wizard-Shell-Token" not in sent_headers(server, "not-a-token")["headers"]  # junk is never sent


if __name__ == "__main__":
    test_setup_sends_the_shell_token()
    print("ok: the setup page sends the shell token")
