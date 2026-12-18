"""IoT-LAB account setup of a user server, done by the hub before the spawn

The hub writes the SSH key and the .iotlabrc file in the work volume of the
user, registers the public key in the IoT-LAB account and copies .iotlabrc
to the frontends. The user image only has to link ~/.ssh and ~/.iotlabrc to
the work volume, and never sees the password in its environment.

The work volume is reached through a helper container that is created and
never started: the docker archive API reads and writes its volumes.
"""

import asyncio
import io
import logging
import os
import subprocess
import tarfile
import json
import tempfile
import time
import urllib.request
from base64 import b64encode
from collections.abc import Awaitable, Callable
from typing import Any

from docker.errors import NotFound
from iotlabcli.rest import Api

LOGGER = logging.getLogger(__name__)

# Owner of the files in the work volume: jovyan:users of the user images
NB_UID = 1000
NB_GID = 100

SSH_DIR = ".ssh"
PRIVATE_KEY = f"{SSH_DIR}/id_rsa"
PUBLIC_KEY = f"{PRIVATE_KEY}.pub"
IOTLABRC = ".iotlabrc"
KEY_COMMENT = "jupyterhub@iotlab"

# spawner.docker of DockerSpawner: runs a docker.APIClient method in a thread
DockerCall = Callable[..., Awaitable[Any]]


def iotlabrc_content(login: str, password: str) -> str:
    """Content of .iotlabrc, in the format of iotlabcli: login:base64(password)"""
    enc_password = b64encode(password.encode("utf-8")).decode("utf-8")
    return f"{login}:{enc_password}"


def generate_ssh_key(comment: str = KEY_COMMENT) -> tuple[bytes, str]:
    """Generate an RSA key pair with ssh-keygen, return (private, public)"""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "id_rsa")
        subprocess.run(
            ["ssh-keygen", "-t", "rsa", "-q", "-N", "", "-C", comment, "-f", path],
            check=True,
            capture_output=True,
        )
        with open(path, "rb") as private_fh:
            private = private_fh.read()
        with open(f"{path}.pub") as public_fh:
            public = public_fh.read().strip()
    return private, public


def make_tar(files: dict[str, tuple[bytes, int]], dirs: dict[str, int]) -> bytes:
    """Tar archive of directories and files owned by NB_UID:NB_GID

    files maps a relative path to (content, mode), dirs a relative path to
    its mode; directories come first in the archive.
    """
    buf = io.BytesIO()
    now = time.time()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for path, mode in dirs.items():
            info = tarfile.TarInfo(path)
            info.type = tarfile.DIRTYPE
            info.mode = mode
            info.uid, info.gid = NB_UID, NB_GID
            info.mtime = now
            tar.addfile(info)
        for path, (content, mode) in files.items():
            info = tarfile.TarInfo(path)
            info.size = len(content)
            info.mode = mode
            info.uid, info.gid = NB_UID, NB_GID
            info.mtime = now
            tar.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def read_tar_file(chunks: bytes) -> bytes:
    """Content of the single file of an archive returned by get_archive"""
    with tarfile.open(fileobj=io.BytesIO(chunks)) as tar:
        member = tar.next()
        if member is None or not member.isfile():
            raise ValueError("No regular file in the archive")
        extracted = tar.extractfile(member)
        assert extracted is not None
        return extracted.read()


async def read_volume_file(docker: DockerCall, container: str, path: str) -> bytes | None:
    """Content of a file of the helper container, None when it does not exist"""
    try:
        stream, _stat = await docker("get_archive", container, path)
    except NotFound:
        return None
    return read_tar_file(b"".join(stream))


async def write_account_files(
    docker: DockerCall, image: str, volume: str, work_dir: str, login: str, password: str
) -> tuple[str, bytes]:
    """Write .iotlabrc and, when missing, the SSH key in the work volume

    Return the public key and the private key, the key of the volume when
    there is one.
    """
    host_config = await docker(
        "create_host_config", binds={volume: {"bind": work_dir, "mode": "rw"}}
    )
    created = await docker(
        "create_container",
        image=image,
        command="true",
        entrypoint="",
        host_config=host_config,
        labels={"org.iot-lab.jupyterhub.role": "account-setup"},
    )
    container = created["Id"]
    try:
        files: dict[str, tuple[bytes, int]] = {
            IOTLABRC: (iotlabrc_content(login, password).encode("utf-8"), 0o600),
        }
        dirs: dict[str, int] = {}
        public = await read_volume_file(docker, container, f"{work_dir}/{PUBLIC_KEY}")
        private = await read_volume_file(docker, container, f"{work_dir}/{PRIVATE_KEY}")
        if public is None or private is None:
            LOGGER.info("Creating the SSH key of %s", login)
            private, public_str = await asyncio.to_thread(generate_ssh_key)
            dirs[SSH_DIR] = 0o700
            files[PRIVATE_KEY] = (private, 0o600)
            files[PUBLIC_KEY] = (f"{public_str}\n".encode("utf-8"), 0o644)
        else:
            public_str = public.decode("utf-8").strip()
        await docker("put_archive", container, work_dir, make_tar(files, dirs))
    finally:
        await docker("remove_container", container, force=True)
    return public_str, private


def register_ssh_key(api: Api, public: str) -> bool:
    """Add the public key to the IoT-LAB account, False when already there"""
    keys_json = api.get_ssh_keys()
    if public in keys_json["sshkeys"]:
        return False
    keys_json["sshkeys"].append(public)
    api.set_ssh_keys(keys_json)
    return True


def fetch_sites(api_url: str, timeout: float = 5) -> list[str]:
    """Names of the sites of the testbed, GET <api_url>sites (no login needed)"""
    with urllib.request.urlopen(api_url.rstrip("/") + "/sites", timeout=timeout) as resp:
        items = json.load(resp)["items"]
    return sorted(item["site"] for item in items)


# Seconds for the copy to one frontend, connection included: an unreachable
# or stalled frontend doesn't hold the copies to the others
FRONTEND_COPY_TIMEOUT = 15


async def copy_to_frontend(key: str, rc_file: str, login: str, site: str) -> None:
    """Copy .iotlabrc to the home of the user on one frontend, best effort"""
    proc = await asyncio.create_subprocess_exec(
        "scp", "-q", "-i", key,
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=3",
        "-o", "ServerAliveInterval=3",
        "-o", "ServerAliveCountMax=2",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        rc_file, f"{login}@{site}.iot-lab.info:.iotlabrc",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), FRONTEND_COPY_TIMEOUT)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        LOGGER.warning(
            "Cannot copy .iotlabrc of %s to %s: no answer in %d s",
            login, site, FRONTEND_COPY_TIMEOUT,
        )
        return
    if proc.returncode:
        LOGGER.warning("Cannot copy .iotlabrc of %s to %s: %s", login, site, err.decode().strip())


async def copy_iotlabrc_to_frontends(
    login: str, password: str, private: bytes, sites: list[str]
) -> None:
    """Copy .iotlabrc to the home of the user on the frontends, all at once"""
    with tempfile.TemporaryDirectory() as tmp:
        key = os.path.join(tmp, "id_rsa")
        rc_file = os.path.join(tmp, "iotlabrc")
        for path, content in ((key, private), (rc_file, iotlabrc_content(login, password).encode())):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(content)
        await asyncio.gather(*(copy_to_frontend(key, rc_file, login, site) for site in sites))


# Background copies to the frontends, kept referenced until they end
_BACKGROUND: set[asyncio.Task[None]] = set()


async def setup_account(
    docker: DockerCall,
    image: str,
    volume: str,
    work_dir: str,
    login: str,
    password: str,
    sites: list[str],
) -> None:
    """Prepare the IoT-LAB account of a user server before its spawn

    The files of the work volume are required; the key registration and the
    copies to the frontends are best effort, logged when they fail. The API
    URL is the one of the hub, IOTLAB_API_URL as read by iotlabcli.
    """
    public, private = await write_account_files(docker, image, volume, work_dir, login, password)
    api = Api(login, password)
    try:
        if await asyncio.to_thread(register_ssh_key, api, public):
            LOGGER.info("SSH key of %s added to the IoT-LAB account", login)
    except Exception as err:  # noqa: BLE001 the spawn goes on without the key
        LOGGER.warning("Cannot add the SSH key of %s to the IoT-LAB account: %s", login, err)
    task = asyncio.create_task(copy_iotlabrc_to_frontends(login, password, private, sites))
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
