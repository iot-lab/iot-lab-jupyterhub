"""Tests of the account setup done by the hub before a spawn

The docker tests need the docker socket and the user image (JUPYTERLAB_IMAGE,
default fitiotlab/iot-lab-jupyterlab); they are skipped without them.
"""

import asyncio
import io
import os
import tarfile
import uuid
from base64 import b64decode
from typing import Any

import pytest

from iotlabauthenticator import account

IMAGE = os.getenv("JUPYTERLAB_IMAGE", "fitiotlab/iot-lab-jupyterlab")
WORK_DIR = "/home/jovyan/work"


def test_iotlabrc_content() -> None:
    content = account.iotlabrc_content("alice", "s3cr:t é")
    login, enc = content.split(":", 1)
    assert login == "alice"
    assert b64decode(enc).decode("utf-8") == "s3cr:t é"
    assert "\n" not in content


def test_generate_ssh_key() -> None:
    private, public = account.generate_ssh_key()
    assert private.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----")
    assert public.startswith("ssh-rsa ")
    assert public.endswith(" " + account.KEY_COMMENT)


def test_make_tar_owner_and_modes() -> None:
    data = account.make_tar({".ssh/id_rsa": (b"key", 0o600)}, {".ssh": 0o700})
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        members = tar.getmembers()
        assert [m.name for m in members] == [".ssh", ".ssh/id_rsa"]
        assert members[0].isdir() and members[0].mode == 0o700
        assert members[1].mode == 0o600
        assert all((m.uid, m.gid) == (1000, 100) for m in members)
        extracted = tar.extractfile(members[1])
        assert extracted is not None and extracted.read() == b"key"


class FakeApi:
    def __init__(self, keys: list[str]) -> None:
        self.keys = {"sshkeys": list(keys)}
        self.sets = 0

    def get_ssh_keys(self) -> dict[str, list[str]]:
        return {"sshkeys": list(self.keys["sshkeys"])}

    def set_ssh_keys(self, keys_json: dict[str, list[str]]) -> None:
        self.keys = keys_json
        self.sets += 1


def test_register_ssh_key_adds_once() -> None:
    api = FakeApi(["ssh-ed25519 AAAA other"])
    assert account.register_ssh_key(api, "ssh-rsa BBBB mine")  # type: ignore[arg-type]
    assert not account.register_ssh_key(api, "ssh-rsa BBBB mine")  # type: ignore[arg-type]
    assert api.keys["sshkeys"] == ["ssh-ed25519 AAAA other", "ssh-rsa BBBB mine"]
    assert api.sets == 1


# Docker tests


def _docker_client() -> Any:
    docker = pytest.importorskip("docker")
    try:
        client = docker.APIClient()
        client.inspect_image(IMAGE)
    except Exception as err:  # noqa: BLE001
        pytest.skip(f"docker or {IMAGE} not available: {err}")
    return client


@pytest.fixture
def docker_call() -> Any:
    client = _docker_client()

    async def call(method: str, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(getattr(client, method), *args, **kwargs)

    return call


@pytest.fixture
def volume() -> Any:
    client = _docker_client()
    name = f"jupyterhub-test-{uuid.uuid4().hex[:12]}"
    yield name
    client.remove_volume(name, force=True)


def _in_volume(volume: str, script: str) -> str:
    """Run a shell script in the user image with the volume, as jovyan"""
    client = _docker_client()
    container = client.create_container(
        IMAGE, command=["-c", script], entrypoint="sh", user="1000:100",
        host_config=client.create_host_config(binds={volume: {"bind": WORK_DIR, "mode": "rw"}}),
    )
    try:
        client.start(container)
        status = client.wait(container)["StatusCode"]
        out = client.logs(container, stderr=False).decode("utf-8")
        assert status == 0, client.logs(container).decode("utf-8")
        return out
    finally:
        client.remove_container(container, force=True)


def test_write_account_files_new_volume(docker_call: Any, volume: str) -> None:
    public, private = asyncio.run(account.write_account_files(
        docker_call, IMAGE, volume, WORK_DIR, "alice", "pass1"))
    assert public.startswith("ssh-rsa ")
    assert private.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----")

    out = _in_volume(volume, f"cd {WORK_DIR} && stat -c '%n %u:%g %a' "
                     ".ssh .ssh/id_rsa .ssh/id_rsa.pub .iotlabrc && cat .ssh/id_rsa.pub "
                     "&& ssh-keygen -y -f .ssh/id_rsa")
    lines = out.splitlines()
    assert lines[:4] == [
        ".ssh 1000:100 700",
        ".ssh/id_rsa 1000:100 600",
        ".ssh/id_rsa.pub 1000:100 644",
        ".iotlabrc 1000:100 600",
    ]
    assert lines[4] == public
    # the private key matches the public one
    assert public.startswith(lines[5])
    # the user can read the files of its volume, and the volume root stays its own
    assert _in_volume(volume, f"stat -c '%u' {WORK_DIR}").strip() == "1000"


def test_write_account_files_keeps_key_updates_rc(docker_call: Any, volume: str) -> None:
    first, _ = asyncio.run(account.write_account_files(
        docker_call, IMAGE, volume, WORK_DIR, "alice", "pass1"))
    second, _ = asyncio.run(account.write_account_files(
        docker_call, IMAGE, volume, WORK_DIR, "alice", "pass2"))
    assert first == second
    rc = _in_volume(volume, f"cat {WORK_DIR}/.iotlabrc").strip()
    assert rc == account.iotlabrc_content("alice", "pass2")


def test_write_account_files_removes_helper(docker_call: Any, volume: str) -> None:
    client = _docker_client()
    label = "org.iot-lab.jupyterhub.role=account-setup"
    before = {c["Id"] for c in client.containers(all=True, filters={"label": label})}
    asyncio.run(account.write_account_files(
        docker_call, IMAGE, volume, WORK_DIR, "alice", "pass1"))
    after = {c["Id"] for c in client.containers(all=True, filters={"label": label})}
    assert after <= before


def test_setup_account_registers_key(
    docker_call: Any, volume: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeApi([])
    monkeypatch.setattr(account, "Api", lambda login, password: api)

    async def run() -> None:
        await account.setup_account(
            docker_call, IMAGE, volume, WORK_DIR, "alice", "pass1", sites=[])
        await asyncio.gather(*account._BACKGROUND)

    asyncio.run(run())
    public = _in_volume(volume, f"cat {WORK_DIR}/.ssh/id_rsa.pub").strip()
    assert api.keys["sshkeys"] == [public]


def test_setup_account_survives_api_error(
    docker_call: Any, volume: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenApi:
        def get_ssh_keys(self) -> None:
            raise RuntimeError("API down")

    monkeypatch.setattr(account, "Api", lambda login, password: BrokenApi())
    asyncio.run(account.setup_account(
        docker_call, IMAGE, volume, WORK_DIR, "alice", "pass1", sites=[]))
    assert _in_volume(volume, f"test -f {WORK_DIR}/.iotlabrc && echo ok").strip() == "ok"


def test_copy_iotlabrc_bounded_and_parallel(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A stalled frontend is killed at the timeout, the others are copied meanwhile"""
    fake = tmp_path / "scp"
    fake.write_text(
        "#!/bin/sh\n"
        'for a; do last="$a"; done\n'
        'case "$last" in *@stalled.*) exec sleep 60;; esac\n'
        f'echo "$last" >> {tmp_path}/copied\n'
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setattr(account, "FRONTEND_COPY_TIMEOUT", 1)

    async def run() -> float:
        loop = asyncio.get_running_loop()
        start = loop.time()
        await account.copy_iotlabrc_to_frontends(
            "alice", "pass1", b"key", ["stalled", "grenoble", "saclay"])
        return loop.time() - start

    elapsed = asyncio.run(run())
    assert elapsed < 5
    assert sorted((tmp_path / "copied").read_text().split()) == [
        "alice@grenoble.iot-lab.info:.iotlabrc", "alice@saclay.iot-lab.info:.iotlabrc"]
    assert "Cannot copy .iotlabrc of alice to stalled: no answer in 1 s" in caplog.text


def test_fetch_sites() -> None:
    """The site names of GET <api>sites, sorted, the trailing slash optional"""
    import http.server
    import threading

    body = b'{"items":[{"site":"saclay"},{"site":"grenoble"}]}'

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200 if self.path == "/api/sites" else 404)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/"
        assert account.fetch_sites(url) == ["grenoble", "saclay"]
        assert account.fetch_sites(url.rstrip("/")) == ["grenoble", "saclay"]
    finally:
        server.shutdown()
