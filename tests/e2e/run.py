#!/usr/bin/env python3
"""End to end test of the hub: login, spawn form, each image, checks in the
user containers. Needs docker, the images to test, and requests.

    JUPYTERHUB_TRAINING_DIR=/path/to/iot-lab-training \\
    JUPYTERLAB_DOCKER_IMAGE=... JUPYTERLAB_MINIMAL_IMAGE=... JUPYTERLAB_ZEPHYR_IMAGE=... \\
    python3 tests/e2e/run.py

The hub runs in the compose project iot-lab-jupyterhub-e2e on 127.0.0.1:18000;
the project, its containers and the volumes of the test users are removed at
the end.
"""

import os
import re
import secrets
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
PROJECT = "iot-lab-jupyterhub-e2e"
PORT = int(os.getenv("E2E_PORT", "18000"))
HUB = f"http://127.0.0.1:{PORT}"
TOKEN = secrets.token_hex(16)
USERS = ["etoealice", "etoebob", "etoecarol"]
FOREIGN_IMAGE = "quay.io/jupyterhub/singleuser:5"

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""))
    return ok


def compose(*args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(["docker", "compose", "-p", PROJECT, "-f", str(HERE / "compose.yml"), *args],
                   check=True, env=env)


def sh(container: str, script: str, user: str | None = None) -> tuple[int, str]:
    cmd = ["docker", "exec"] + (["-u", user] if user else []) + [container, "bash", "-lc", script]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def api(method: str, path: str, **kwargs) -> requests.Response:
    return requests.request(method, f"{HUB}/hub/api{path}",
                            headers={"Authorization": f"token {TOKEN}"}, timeout=30, **kwargs)


class Browser:
    """A user in a browser: login, spawn form"""

    def __init__(self, login: str) -> None:
        self.login = login
        self.session = requests.Session()

    def xsrf(self) -> str:
        return self.session.cookies.get("_xsrf", "")

    def log_in(self) -> None:
        self.session.get(f"{HUB}/hub/login", timeout=30)
        resp = self.session.post(f"{HUB}/hub/login", timeout=30, data={
            "username": self.login, "password": f"pw-{self.login}", "_xsrf": self.xsrf()})
        resp.raise_for_status()

    def form(self) -> str:
        return self.session.get(f"{HUB}/hub/spawn", timeout=30).text

    def spawn(self, **fields: str) -> requests.Response:
        return self.session.post(f"{HUB}/hub/spawn", timeout=600, data={**fields, "_xsrf": self.xsrf()})

    def spawn_link(self, query: str) -> requests.Response:
        return self.session.get(f"{HUB}/hub/spawn?{query}", timeout=600)


def wait_ready(login: str, timeout: float = 900) -> dict:
    """The server once ready, {} when the spawn failed or timed out"""
    deadline = time.time() + timeout
    time.sleep(2)
    while time.time() < deadline:
        user = api("GET", f"/users/{login}").json()
        server = user.get("servers", {}).get("", {})
        if server.get("ready"):
            return server
        if not server and not user.get("pending"):
            return {}
        time.sleep(2)
    return {}


def stop(login: str) -> None:
    api("DELETE", f"/users/{login}/server")
    deadline = time.time() + 120
    while time.time() < deadline:
        if not api("GET", f"/users/{login}").json().get("servers"):
            return
        time.sleep(2)


def container_of(login: str) -> str:
    return f"jupyter-{login}"


def inspect(container: str, fmt: str) -> str:
    return subprocess.run(["docker", "inspect", "-f", fmt, container],
                          capture_output=True, text=True).stdout.strip()


def account_checks(prefix: str, ctr: str, login: str) -> str:
    """Checks of the account setup, returns the public key"""
    code, out = sh(ctr, "readlink ~/.ssh ~/.iotlabrc ~/.cargo")
    check(f"{prefix}: ~/.ssh, ~/.iotlabrc, ~/.cargo link to the volume",
          out.split() == ["/home/jovyan/work/.ssh", "/home/jovyan/work/.iotlabrc", "/home/jovyan/work/.cargo"], out)
    code, out = sh(ctr, "stat -c '%n %u:%g %a' ~/work/.ssh ~/work/.ssh/id_rsa ~/work/.iotlabrc")
    check(f"{prefix}: key and rc owned by jovyan, private", out.splitlines() == [
        "/home/jovyan/work/.ssh 1000:100 700", "/home/jovyan/work/.ssh/id_rsa 1000:100 600",
        "/home/jovyan/work/.iotlabrc 1000:100 600"], out)
    code, out = sh(ctr, "python3 -c 'from iotlabcli.auth import get_user_credentials as g; print(*g())' 2>/dev/null")
    check(f"{prefix}: iotlabcli reads the credentials", out == f"{login} pw-{login}", out)
    env = inspect(ctr, "{{json .Config.Env}}")
    check(f"{prefix}: no password in the container environment", "IOTLAB_PASSWORD" not in env and f"pw-{login}" not in env)
    return sh(ctr, "cat ~/.ssh/id_rsa.pub")[1]


def scenario(name: str, func: Callable[[], None]) -> None:
    print(f"\n== {name}")
    try:
        func()
    except Exception as err:  # noqa: BLE001 the next scenarios still run
        check(f"{name}: no exception", False, repr(err))


def main() -> int:
    for var in ("JUPYTERHUB_TRAINING_DIR", "JUPYTERLAB_DOCKER_IMAGE", "JUPYTERLAB_MINIMAL_IMAGE", "JUPYTERLAB_ZEPHYR_IMAGE"):
        if not os.getenv(var):
            sys.exit(f"{var} is not set")
    env = dict(os.environ)
    env.update({
        "COMPOSE_PROJECT_NAME": PROJECT,
        "JUPYTERHUB_CRYPT_KEY": secrets.token_hex(32),
        "E2E_API_TOKEN": TOKEN,
        "JUPYTERHUB_CUSTOM_IMAGE_PREFIXES": env.get("JUPYTERHUB_CUSTOM_IMAGE_PREFIXES", "quay.io/jupyterhub/"),
    })
    compose("up", "-d", "--build", "--wait", env=env)
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                if requests.get(f"{HUB}/hub/health", timeout=5).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(1)
        run_scenarios()
    finally:
        for login in USERS:
            try:
                stop(login)
            except Exception:  # noqa: BLE001
                pass
        if os.getenv("E2E_KEEP"):
            print(f"Hub kept running on {HUB} (E2E_KEEP)")
        else:
            subprocess.run(["docker", "logs", "jupyterhub-iotlab-e2e"], capture_output=True)
            compose("down", "-v", env=env)
            for login in USERS:
                subprocess.run(["docker", "volume", "rm", "-f", f"jupyterhub-user-{login}"], capture_output=True)
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


def run_scenarios() -> None:
    alice, bob, carol = (Browser(u) for u in USERS)
    keys: dict[str, str] = {}

    def form() -> None:
        alice.log_in()
        page = alice.form()
        check("form: the curated images", all(f'value="{k}"' in page for k in ("training", "minimal", "zephyr")))
        check("form: the user image field", 'name="custom_image"' in page)
        check("form: training preselected", 'value="training" checked' in page)

    def training() -> None:
        alice.spawn(lab_image="training")
        server = wait_ready(alice.login)
        if not check("training: server ready", bool(server)):
            return
        ctr = container_of(alice.login)
        check("training: image", inspect(ctr, "{{.Config.Image}}") == os.environ["JUPYTERLAB_DOCKER_IMAGE"])
        keys["alice"] = account_checks("training", ctr, alice.login)
        code, out = sh(ctr, "ls ~/work/training | head -50")
        check("training: notebooks copied", "riot" in out.split(), out)
        check("training: opens the training notebooks", "/home/jovyan/work/training" in
              inspect(ctr, "{{json .Config.Cmd}}") + inspect(ctr, "{{json .Config.Env}}"))
        check("training: notebooks mounted on /opt/training (path of update.md)",
              '"Destination":"/opt/training"' in inspect(ctr, "{{json .Mounts}}"))
        code, out = sh(ctr, "cd ~/work/training && git -c safe.directory=/opt/training fetch --tags /opt/training HEAD "
                            "2>&1 && echo fetch-ok")
        check("training: update.md fetches the deployed notebooks", out.endswith("fetch-ok"), out)
        check("training: ptrace for GDB", "SYS_PTRACE" in inspect(ctr, "{{json .HostConfig.CapAdd}}"))
        code, out = sh(ctr, "arm-none-eabi-gcc --version | head -1 && rustc --version && laze --version")
        check("training: toolchains", code == 0, out)
        code, out = sh(ctr, "cd /tmp && rm -rf hello && cargo new -q hello && cd hello && "
                            "cargo install -q --offline --path . && which hello && hello")
        check("training: cargo install into the volume",
              code == 0 and "/home/jovyan/.cargo/bin/hello" in out and "Hello, world!" in out, out)
        code, out = sh(ctr, "cd ~/work/training/riot/basics/hello-world && make BOARD=nrf52840dk -j2 2>&1 | tail -3")
        check("training: RIOT build", code == 0 and "nrf52840dk" in out, out)
        stop(alice.login)

    def minimal_keeps_key() -> None:
        page = alice.form()
        check("form: previous choice preselected", 'value="training" checked' in page)
        alice.spawn(lab_image="minimal")
        if not check("minimal: server ready", bool(wait_ready(alice.login))):
            return
        ctr = container_of(alice.login)
        check("minimal: image", inspect(ctr, "{{.Config.Image}}") == os.environ["JUPYTERLAB_MINIMAL_IMAGE"])
        key = account_checks("minimal", ctr, alice.login)
        check("minimal: same SSH key as the previous start", key == keys.get("alice") and key.startswith("ssh-rsa "))
        code, out = sh(ctr, "{ iotlab-experiment --help && iotlab-ssh --help && "
                            "serial_aggregator --help; } >/dev/null 2>&1 && echo tools-ok")
        check("minimal: IoT-LAB tools", out.endswith("tools-ok"), out)
        code, out = sh(ctr, "ls ~/work/.cargo/bin; which arm-none-eabi-gcc rustc || echo no-toolchain")
        check("minimal: cargo packages kept in the volume, no toolchain", "hello" in out and "no-toolchain" in out, out)
        check("minimal: no training mount", "/opt/training" not in inspect(ctr, "{{json .Mounts}}"))
        stop(alice.login)

    def link_spawn() -> None:
        resp = alice.spawn_link("image=zephyr")
        check("link: /hub/spawn?image=zephyr", resp.ok and bool(wait_ready(alice.login)), str(resp.status_code))
        check("link: zephyr image", inspect(container_of(alice.login), "{{.Config.Image}}") == os.environ["JUPYTERLAB_ZEPHYR_IMAGE"])
        stop(alice.login)

    def zephyr() -> None:
        bob.log_in()
        bob.spawn(lab_image="zephyr")
        if not check("zephyr: server ready", bool(wait_ready(bob.login))):
            return
        ctr = container_of(bob.login)
        account_checks("zephyr", ctr, bob.login)
        code, out = sh(ctr, "ls ~/work/zephyr")
        check("zephyr: notebooks copied", "getting-started.md" in out and "iotlab-m3.md" in out, out)
        check("zephyr: opens the zephyr notebooks", "/home/jovyan/work/zephyr" in
              inspect(ctr, "{{json .Config.Cmd}}") + inspect(ctr, "{{json .Config.Env}}"))
        code, out = sh(ctr, "ls ~/work")
        check("zephyr: first start, no training notebooks", "training" not in out.split(), out)
        for board, app, extra in (
            ("iotlab_m3", "$IOTLAB_ZEPHYR/samples/hello", ""),
            ("iotlab_a8_m3", "$IOTLAB_ZEPHYR/samples/hello", ""),
            ("iotlab_m3", "$ZEPHYR_BASE/samples/net/sockets/echo_server",
             ' -- "-DEXTRA_CONF_FILE=overlay-802154.conf;$IOTLAB_ZEPHYR/conf/net-small.conf"'),
        ):
            name = f"{board}-{app.rsplit('/', 1)[1]}"
            code, out = sh(ctr, f"cd /tmp && west build -p always -b {board} -d b-{name} {app}{extra} "
                                f">/tmp/{name}.log 2>&1; echo rc=$?; tail -2 /tmp/{name}.log")
            check(f"zephyr: {app.rsplit('/', 1)[1]} for {board} (iot-lab-zephyr module)", "rc=0" in out, out)
        code, out = sh(ctr, "cd ~/work/zephyr && west build -p auto -b nrf52840dk/nrf52840 -d build "
                            "$ZEPHYR_BASE/samples/hello_world 2>&1 | tail -4 && ls build/zephyr/zephyr.elf")
        check("zephyr: west build hello_world for nrf52840dk", code == 0 and "zephyr.elf" in out, out)
        for board in ("decawave_dwm1001_dev", "b_l072z_lrwan1", "disco_l475_iot1", "samr21_xpro",
                      "samr34_xpro", "arduino_zero", "rpi_pico", "nucleo_wl55jc"):
            code, out = sh(ctr, f"cd /tmp && west build -p always -b {board} -d b-{board} "
                                f"$ZEPHYR_BASE/samples/hello_world >/tmp/{board}.log 2>&1; echo rc=$?; tail -2 /tmp/{board}.log")
            check(f"zephyr: hello_world for {board}", "rc=0" in out, out)
        stop(bob.login)
        # The training notebooks are copied at the first training start, even
        # when the volume was created by another image
        bob.spawn(lab_image="training")
        if not check("zephyr then training: server ready", bool(wait_ready(bob.login))):
            return
        code, out = sh(container_of(bob.login), "ls ~/work; ls ~/work/training | head -50")
        check("zephyr then training: training notebooks copied, zephyr kept",
              "riot" in out.split() and "zephyr" in out.split(), out)
        stop(bob.login)

    def custom_refused() -> None:
        carol.log_in()
        page = carol.spawn(lab_image="custom", custom_image="ubuntu").text
        check("custom: refused outside the prefixes, on the form", "allowed only under" in page and 'name="custom_image"' in page,
              re.sub(r"\s+", " ", page)[:300])
        page = carol.spawn(lab_image="custom", custom_image="quay.io/jupyterhub/does-not-exist:0").text
        check("custom: missing image refused, on the form", "not found or not public" in page, re.sub(r"\s+", " ", page)[:300])
        check("custom: nothing started", not api("GET", f"/users/{carol.login}").json().get("servers"))

    def custom_foreign() -> None:
        carol.spawn(lab_image="custom", custom_image=FOREIGN_IMAGE)
        if not check("custom: foreign image ready", bool(wait_ready(carol.login))):
            return
        ctr = container_of(carol.login)
        check("custom: image", inspect(ctr, "{{.Config.Image}}") == FOREIGN_IMAGE)
        check("custom: no ptrace, seccomp on", inspect(ctr, "{{json .HostConfig.CapAdd}}") in ("null", "[]")
              and "seccomp=unconfined" not in inspect(ctr, "{{json .HostConfig.SecurityOpt}}"))
        env = inspect(ctr, "{{json .Config.Env}}")
        check("custom: no password in the environment", f"pw-{carol.login}" not in env)
        code, out = sh(ctr, "ls -A ~/work; cat ~/work/.ssh/id_rsa.pub")
        check("custom: key and rc written in the volume", ".iotlabrc" in out and "ssh-rsa " in out, out)
        stop(carol.login)
        page = carol.form()
        check("form: previous user image prefilled",
              'value="custom" checked' in page and f'value="{FOREIGN_IMAGE}"' in page)

    def api_spawn() -> None:
        resp = api("POST", f"/users/{alice.login}/server", json={"image": "minimal"})
        check("api: spawn with image=minimal", resp.status_code in (201, 202) and bool(wait_ready(alice.login)), resp.text)
        check("api: minimal image", inspect(container_of(alice.login), "{{.Config.Image}}") == os.environ["JUPYTERLAB_MINIMAL_IMAGE"])
        stop(alice.login)

    for name, func in [("form", form), ("training", training), ("minimal", minimal_keeps_key),
                       ("link", link_spawn), ("api", api_spawn), ("zephyr", zephyr),
                       ("custom refused", custom_refused), ("custom foreign", custom_foreign)]:
        only = [n.strip() for n in os.getenv("E2E_ONLY", "").split(",") if n.strip()]
        if only and name not in only:
            continue
        scenario(name, func)


if __name__ == "__main__":
    sys.exit(main())
