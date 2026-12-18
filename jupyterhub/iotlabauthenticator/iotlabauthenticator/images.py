"""Choice of the JupyterLab image at spawn time

The spawn form lists the curated images and, when enabled, a field for an
image of the user. A user image must be public and under one of the allowed
prefixes (registry and namespace); its size is read from the registry before
the pull.
"""

import html
import re
from dataclasses import dataclass
from typing import Any

import requests

CUSTOM = "custom"
DEFAULT_REGISTRY = "docker.io"
REGISTRY_HOSTS = {"docker.io": "registry-1.docker.io"}

MANIFEST_TYPES = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
])
INDEX_TYPES = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)


@dataclass(frozen=True)
class LabImage:
    """An image of the spawn form"""

    key: str
    title: str
    image: str
    description: str
    # Mount the training notebooks (copied in the work volume at the start)
    training: bool = False
    # GDB and RIOT native: ptrace and no seccomp
    debug: bool = True
    # Directory of the work volume opened at start, the volume itself when empty
    notebook_dir: str = ""


@dataclass(frozen=True)
class Selection:
    """What the hub starts: image, its settings, and whether it is a user image"""

    image: str
    training: bool
    debug: bool
    custom: bool
    notebook_dir: str = ""


# Docker image reference: [registry[:port]/]path[:tag][@digest]
_COMPONENT = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
_REFERENCE = re.compile(
    r"^(?:(?P<registry>(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?\.)*"
    r"[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?(?::[0-9]+)?)/)?"
    rf"(?P<path>{_COMPONENT}(?:/{_COMPONENT})*)"
    r"(?::(?P<tag>[\w][\w.-]{0,127}))?"
    r"(?:@(?P<digest>sha256:[a-f0-9]{64}))?$"
)


@dataclass(frozen=True)
class Reference:
    """A parsed image reference, normalized: registry, repository, tag or digest"""

    registry: str
    repository: str
    tag: str | None
    digest: str | None

    @property
    def name(self) -> str:
        """Full name, with the default registry and library/ of Docker Hub"""
        ref = f"{self.registry}/{self.repository}"
        if self.tag:
            ref += f":{self.tag}"
        if self.digest:
            ref += f"@{self.digest}"
        return ref

    @property
    def manifest_ref(self) -> str:
        return self.digest or self.tag or "latest"


def parse_reference(value: str) -> Reference:
    """Parse an image reference, raise ValueError when it is not valid"""
    value = value.strip()
    match = _REFERENCE.match(value)
    if not match or len(value) > 255:
        raise ValueError(f"Not a valid image reference: {value!r}")
    registry = match["registry"]
    path = match["path"]
    # The first component is a registry only with a dot, a port or localhost
    if registry and not ("." in registry or ":" in registry or registry == "localhost"):
        if not re.fullmatch(_COMPONENT, registry):
            raise ValueError(f"Not a valid image reference: {value!r}")
        path = f"{registry}/{path}"
        registry = None
    registry = registry or DEFAULT_REGISTRY
    if registry == DEFAULT_REGISTRY and "/" not in path:
        path = f"library/{path}"
    tag = match["tag"]
    digest = match["digest"]
    if not tag and not digest:
        tag = "latest"
    return Reference(registry, path, tag, digest)


def check_prefix(ref: Reference, prefixes: list[str]) -> None:
    """Raise ValueError when the image is not under an allowed prefix

    A prefix is a registry and a namespace, as in 'docker.io/fitiotlab/' or
    'ghcr.io/'; a prefix without registry is on Docker Hub.
    """
    full = f"{ref.registry}/{ref.repository}/"
    for prefix in prefixes:
        norm = prefix.strip()
        if not norm:
            continue
        if not norm.endswith("/"):
            norm += "/"
        first = norm.split("/", 1)[0]
        if not ("." in first or ":" in first or first == "localhost"):
            norm = f"{DEFAULT_REGISTRY}/{norm}"
        if full.startswith(norm):
            return
    allowed = ", ".join(p for p in prefixes if p.strip()) or "none"
    raise ValueError(f"Images are allowed only under: {allowed}")


def _bearer_token(
    session: requests.Session, challenge: str, repository: str, timeout: float
) -> str:
    """Anonymous token for a 'Bearer realm=...,service=...,scope=...' challenge;
    some registries (quay.io) leave the scope out"""
    params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    params.setdefault("scope", f"repository:{repository}:pull")
    realm = params.pop("realm", None)
    if not realm:
        raise ValueError("The registry asks for an unknown authentication")
    resp = session.get(realm, params=params, timeout=timeout)
    if resp.status_code != 200:
        raise ValueError("The registry refuses anonymous access")
    data = resp.json()
    return data.get("token") or data.get("access_token") or ""


def _get_manifest(
    session: requests.Session, ref: Reference, target: str, timeout: float
) -> dict[str, Any]:
    host = REGISTRY_HOSTS.get(ref.registry, ref.registry)
    url = f"https://{host}/v2/{ref.repository}/manifests/{target}"
    headers = {"Accept": MANIFEST_TYPES}
    resp = session.get(url, headers=headers, timeout=timeout)
    if resp.status_code == 401 and "Authorization" not in session.headers:
        challenge = resp.headers.get("WWW-Authenticate", "")
        if not challenge.lower().startswith("bearer "):
            raise ValueError("The registry asks for credentials: only public images")
        session.headers["Authorization"] = f"Bearer {_bearer_token(session, challenge[7:], ref.repository, timeout)}"
        resp = session.get(url, headers=headers, timeout=timeout)
    if resp.status_code in (401, 403, 404):
        raise ValueError(f"Image not found or not public: {ref.name}")
    if resp.status_code != 200:
        raise ValueError(f"Registry error {resp.status_code} for {ref.name}")
    return resp.json()


def image_size(ref: Reference, timeout: float = 10.0, arch: str = "amd64") -> int:
    """Compressed size in bytes of the linux image, read from its registry"""
    with requests.Session() as session:
        manifest = _get_manifest(session, ref, ref.manifest_ref, timeout)
        if manifest.get("mediaType") in INDEX_TYPES or "manifests" in manifest:
            for entry in manifest.get("manifests", []):
                platform = entry.get("platform", {})
                if platform.get("os") == "linux" and platform.get("architecture") == arch:
                    manifest = _get_manifest(session, ref, entry["digest"], timeout)
                    break
            else:
                raise ValueError(f"No linux/{arch} image in {ref.name}")
    layers = manifest.get("layers", [])
    if not layers:
        raise ValueError(f"Not an image manifest: {ref.name}")
    return manifest.get("config", {}).get("size", 0) + sum(layer.get("size", 0) for layer in layers)


def check_custom_image(
    value: str, prefixes: list[str], max_bytes: int, timeout: float = 10.0
) -> Reference:
    """Check a user image: valid reference, allowed prefix, public, size"""
    if not value.strip():
        raise ValueError("Give the image to start, e.g. ghcr.io/<user>/<image>:<tag>")
    ref = parse_reference(value)
    check_prefix(ref, prefixes)
    try:
        size = image_size(ref, timeout)
    except requests.RequestException as err:
        raise ValueError(f"Cannot reach the registry of {ref.name}: {err}") from err
    if size > max_bytes:
        raise ValueError(
            f"Image too large: {size / 1e9:.1f} GB compressed, at most {max_bytes / 1e9:.1f} GB"
        )
    return ref


def options_form(
    images: list[LabImage],
    prefixes: list[str],
    selected: str | None = None,
    custom_image: str = "",
) -> str:
    """HTML of the spawn form: the curated images, then the user image"""
    selected = selected or images[0].key
    rows = []
    for img in images:
        checked = " checked" if img.key == selected else ""
        rows.append(
            '<div class="radio"><label>'
            f'<input type="radio" name="lab_image" value="{html.escape(img.key)}"{checked}> '
            f"<strong>{html.escape(img.title)}</strong>"
            f'<br><span class="text-muted">{html.escape(img.description)}</span>'
            "</label></div>"
        )
    if prefixes:
        checked = " checked" if selected == CUSTOM else ""
        allowed = ", ".join(html.escape(p) for p in prefixes)
        rows.append(
            '<div class="radio"><label>'
            f'<input type="radio" name="lab_image" value="{CUSTOM}"{checked}> '
            "<strong>My own image</strong></label>"
            '<input type="text" class="form-control" name="custom_image" '
            f'value="{html.escape(custom_image)}" '
            'placeholder="ghcr.io/user/image:tag" autocomplete="off">'
            '<span class="text-muted">A public image under '
            f"{allowed}, built FROM fitiotlab/iot-lab-jupyterlab-minimal, or with "
            "jupyterhub-singleuser 5, the user jovyan (uid 1000) and "
            "openssh-client. Pulled at each start.</span></div>"
        )
    return '<div class="form-group"><p>Choose the JupyterLab image:</p>' + "".join(rows) + "</div>"


def options_from_form(formdata: dict[str, list[str]]) -> dict[str, str]:
    """user_options from the spawn form, or from the query of /hub/spawn?image=..."""
    key = (formdata.get("lab_image") or formdata.get("image") or [""])[0].strip()
    options = {"lab_image": key}
    if key == CUSTOM:
        options["custom_image"] = (formdata.get("custom_image") or [""])[0].strip()
    return options


def select(
    user_options: dict[str, Any],
    images: list[LabImage],
    prefixes: list[str],
    max_bytes: int,
) -> Selection:
    """The image to start for these user_options, ValueError when refused

    'image' is accepted as a key or an image of the list, for the API and
    the /hub/spawn?image=... links.
    """
    by_key = {img.key: img for img in images}
    by_image = {img.image: img for img in images}
    key = user_options.get("lab_image") or user_options.get("image") or images[0].key
    img = by_key.get(key) or by_image.get(key)
    if img is not None:
        return Selection(
            img.image,
            training=img.training,
            debug=img.debug,
            custom=False,
            notebook_dir=img.notebook_dir,
        )
    if not prefixes:
        raise ValueError("Only the images of the list can be started")
    value = user_options.get("custom_image", "") if key == CUSTOM else key
    ref = check_custom_image(value, prefixes, max_bytes)
    return Selection(ref.name, training=False, debug=False, custom=True)
