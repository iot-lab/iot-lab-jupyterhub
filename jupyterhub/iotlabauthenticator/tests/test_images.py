"""Tests of the choice of the image at spawn time"""

from typing import Any

import pytest
import requests

from iotlabauthenticator import images

DIGEST = "sha256:" + "a" * 64

IMAGES = [
    images.LabImage("training", "IoT-LAB training", "fitiotlab/iot-lab-jupyterlab", "t", training=True,
                     notebook_dir="training"),
    images.LabImage("minimal", "IoT-LAB basic", "fitiotlab/iot-lab-jupyterlab-minimal", "m"),
]
PREFIXES = ["fitiotlab/", "ghcr.io/iot-lab/"]


@pytest.mark.parametrize(
    "value, expected",
    [
        ("ubuntu", "docker.io/library/ubuntu:latest"),
        ("fitiotlab/iot-lab-jupyterlab", "docker.io/fitiotlab/iot-lab-jupyterlab:latest"),
        ("fitiotlab/lab:1.2", "docker.io/fitiotlab/lab:1.2"),
        ("ghcr.io/iot-lab/lab:v2", "ghcr.io/iot-lab/lab:v2"),
        ("registry.gitlab.inria.fr/team/sub/lab:x", "registry.gitlab.inria.fr/team/sub/lab:x"),
        ("localhost:5000/lab", "localhost:5000/lab:latest"),
        (f"ghcr.io/iot-lab/lab@{DIGEST}", f"ghcr.io/iot-lab/lab@{DIGEST}"),
        (f"ghcr.io/iot-lab/lab:1.0@{DIGEST}", f"ghcr.io/iot-lab/lab:1.0@{DIGEST}"),
        ("  fitiotlab/lab  ", "docker.io/fitiotlab/lab:latest"),
    ],
)
def test_parse_reference(value: str, expected: str) -> None:
    assert images.parse_reference(value).name == expected


@pytest.mark.parametrize(
    "value",
    ["", "UPPER/case", "a b", "lab:", "lab@sha256:short", "-lab", "lab:" + "x" * 200, "a//b", "https://ghcr.io/x"],
)
def test_parse_reference_invalid(value: str) -> None:
    with pytest.raises(ValueError):
        images.parse_reference(value)


@pytest.mark.parametrize(
    "value, allowed",
    [
        ("fitiotlab/lab", True),
        ("docker.io/fitiotlab/lab", True),
        ("fitiotlab-evil/lab", False),
        ("ghcr.io/iot-lab/lab", True),
        ("ghcr.io/iot-lab-evil/lab", False),
        ("ghcr.io/other/lab", False),
        ("evil.io/fitiotlab/lab", False),
        ("ubuntu", False),
    ],
)
def test_check_prefix(value: str, allowed: bool) -> None:
    ref = images.parse_reference(value)
    if allowed:
        images.check_prefix(ref, PREFIXES)
    else:
        with pytest.raises(ValueError, match="allowed only under"):
            images.check_prefix(ref, PREFIXES)


class FakeResponse:
    def __init__(self, status: int, body: Any = None, headers: dict[str, str] | None = None) -> None:
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def json(self) -> Any:
        return self._body


class FakeRegistry:
    """Docker Hub like registry: anonymous bearer token, an index, a manifest"""

    def __init__(self, layers: list[int], private: bool = False, index: bool = True) -> None:
        self.layers = layers
        self.private = private
        self.index = index
        self.calls: list[str] = []

    def session(self) -> "FakeSession":
        return FakeSession(self)


class FakeSession:
    def __init__(self, registry: FakeRegistry) -> None:
        self.registry = registry
        self.headers: dict[str, str] = {}

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def get(self, url: str, params: Any = None, headers: Any = None, timeout: float = 0) -> FakeResponse:
        reg = self.registry
        reg.calls.append(url)
        if url == "https://auth.example/token":
            assert params["scope"] == "repository:fitiotlab/lab:pull"
            return FakeResponse(200, {"token": "anon"})
        assert url.startswith("https://registry-1.docker.io/v2/fitiotlab/lab/manifests/")
        if self.headers.get("Authorization") != "Bearer anon":
            challenge = 'Bearer realm="https://auth.example/token",service="registry.docker.io",scope="repository:fitiotlab/lab:pull"'
            return FakeResponse(401, headers={"WWW-Authenticate": challenge})
        if reg.private:
            return FakeResponse(401)
        target = url.rsplit("/", 1)[1]
        if reg.index and target == "1.0":
            return FakeResponse(200, {
                "mediaType": "application/vnd.oci.image.index.v1+json",
                "manifests": [
                    {"digest": "sha256:arm", "platform": {"os": "linux", "architecture": "arm64"}},
                    {"digest": "sha256:amd", "platform": {"os": "linux", "architecture": "amd64"}},
                ],
            })
        assert target in ("sha256:amd", "1.0")
        return FakeResponse(200, {
            "mediaType": "application/vnd.oci.image.manifest.v1+json",
            "config": {"size": 1000},
            "layers": [{"size": s} for s in reg.layers],
        })


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> FakeRegistry:
    reg = FakeRegistry([2_000_000_000, 500_000_000])
    monkeypatch.setattr(images.requests, "Session", reg.session)
    return reg


def test_image_size_index_and_token(registry: FakeRegistry) -> None:
    size = images.image_size(images.parse_reference("fitiotlab/lab:1.0"))
    assert size == 2_500_001_000
    # manifest refused, token, index, then the amd64 manifest
    assert registry.calls[-1].endswith("/manifests/sha256:amd")


def test_image_size_single_manifest(registry: FakeRegistry) -> None:
    registry.index = False
    assert images.image_size(images.parse_reference("fitiotlab/lab:1.0")) == 2_500_001_000


def test_check_custom_image_too_large(registry: FakeRegistry) -> None:
    with pytest.raises(ValueError, match="too large: 2.5 GB"):
        images.check_custom_image("fitiotlab/lab:1.0", PREFIXES, max_bytes=2_000_000_000)
    ref = images.check_custom_image("fitiotlab/lab:1.0", PREFIXES, max_bytes=3_000_000_000)
    assert ref.name == "docker.io/fitiotlab/lab:1.0"


def test_check_custom_image_private(registry: FakeRegistry) -> None:
    registry.private = True
    with pytest.raises(ValueError, match="not found or not public"):
        images.check_custom_image("fitiotlab/lab:1.0", PREFIXES, max_bytes=10**10)


def test_check_custom_image_checks_prefix_before_network(registry: FakeRegistry) -> None:
    with pytest.raises(ValueError, match="allowed only under"):
        images.check_custom_image("ghcr.io/other/lab", PREFIXES, max_bytes=10**10)
    assert registry.calls == []


def test_check_custom_image_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    class Down(FakeSession):
        def get(self, *args: Any, **kwargs: Any) -> FakeResponse:
            raise requests.ConnectionError("down")

    monkeypatch.setattr(images.requests, "Session", lambda: Down(FakeRegistry([])))
    with pytest.raises(ValueError, match="Cannot reach the registry"):
        images.check_custom_image("fitiotlab/lab", PREFIXES, max_bytes=10**10)


def test_options_form() -> None:
    form = images.options_form(IMAGES, PREFIXES, selected="minimal")
    assert form.count('type="radio"') == 3
    assert 'value="minimal" checked' in form
    assert 'value="training" checked' not in form
    assert 'name="custom_image"' in form
    assert images.options_form(IMAGES, []).count('type="radio"') == 2
    assert 'value="training" checked' in images.options_form(IMAGES, [])


def test_options_form_escapes() -> None:
    evil = [images.LabImage("k", "<b>", "i", "<script>")]
    form = images.options_form(evil, ["<x>"])
    assert "<script>" not in form and "<b>" not in form and "<x>" not in form


def test_options_from_form() -> None:
    assert images.options_from_form({"lab_image": ["minimal"]}) == {"lab_image": "minimal"}
    assert images.options_from_form({"lab_image": ["custom"], "custom_image": [" fitiotlab/x "]}) == {
        "lab_image": "custom", "custom_image": "fitiotlab/x"}
    assert images.options_from_form({}) == {"lab_image": ""}
    # /hub/spawn?image=...
    assert images.options_from_form({"image": ["minimal"]}) == {"lab_image": "minimal"}
    assert images.options_from_form({"image": ["fitiotlab/x:1"]}) == {"lab_image": "fitiotlab/x:1"}


def test_options_form_prefills_custom_image() -> None:
    form = images.options_form(IMAGES, PREFIXES, selected="custom", custom_image="fitiotlab/x:1")
    assert 'value="custom" checked' in form
    assert 'value="fitiotlab/x:1"' in form


def test_select_curated() -> None:
    sel = images.select({"lab_image": "training"}, IMAGES, PREFIXES, 10**10)
    assert sel == images.Selection("fitiotlab/iot-lab-jupyterlab", training=True, debug=True, custom=False,
                                   notebook_dir="training")
    # an image without notebook_dir opens the work volume itself
    assert images.select({"lab_image": "minimal"}, IMAGES, PREFIXES, 0).notebook_dir == ""
    # by image name, as in /hub/spawn?image=..., and the default
    assert images.select({"image": "fitiotlab/iot-lab-jupyterlab-minimal"}, IMAGES, PREFIXES, 0).image == (
        "fitiotlab/iot-lab-jupyterlab-minimal")
    assert images.select({}, IMAGES, [], 0).image == "fitiotlab/iot-lab-jupyterlab"
    assert images.select({"lab_image": ""}, IMAGES, [], 0).image == "fitiotlab/iot-lab-jupyterlab"


def test_select_custom(registry: FakeRegistry) -> None:
    sel = images.select({"lab_image": "custom", "custom_image": "fitiotlab/lab:1.0"}, IMAGES, PREFIXES, 10**10)
    assert sel == images.Selection("docker.io/fitiotlab/lab:1.0", training=False, debug=False, custom=True)
    assert sel.notebook_dir == ""
    # a reference given as image, as in /hub/spawn?image=...
    assert images.select({"image": "fitiotlab/lab:1.0"}, IMAGES, PREFIXES, 10**10).custom


def test_select_refused() -> None:
    with pytest.raises(ValueError, match="Only the images of the list"):
        images.select({"lab_image": "custom", "custom_image": "fitiotlab/lab"}, IMAGES, [], 10**10)
    with pytest.raises(ValueError, match="Give the image"):
        images.select({"lab_image": "custom", "custom_image": ""}, IMAGES, PREFIXES, 10**10)
    with pytest.raises(ValueError, match="allowed only under"):
        images.select({"image": "ubuntu"}, IMAGES, PREFIXES, 10**10)
