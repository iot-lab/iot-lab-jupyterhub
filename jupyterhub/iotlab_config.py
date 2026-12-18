import asyncio
import os
import sys

from dockerspawner import DockerSpawner
from docker.types import LogConfig
from iotlabauthenticator import images
import time

from iotlabauthenticator.account import fetch_sites, setup_account

# Retrieve useful environment variables
DOCKER_NETWORK_NAME = os.getenv("DOCKER_NETWORK_NAME", "jupyterhub")
JUPYTERHUB_TRAINING_DIR = os.getenv("JUPYTERHUB_TRAINING_DIR", "/tmp/iot-lab-training")
JUPYTERHUB_HUB_IP = os.getenv("JUPYTERHUB_HUB_IP", "0.0.0.0")
JUPYTERLAB_USERNAME = os.getenv("JUPUTERLAB_USERNAME", "jovyan")
JUPYTERLAB_DOCKER_IMAGE = os.getenv("JUPYTERLAB_DOCKER_IMAGE", "fitiotlab/iot-lab-jupyterlab")
JUPYTERLAB_MINIMAL_IMAGE = os.getenv(
    "JUPYTERLAB_MINIMAL_IMAGE", "fitiotlab/iot-lab-jupyterlab-minimal"
)
# Empty: no Zephyr image in the list
JUPYTERLAB_ZEPHYR_IMAGE = os.getenv("JUPYTERLAB_ZEPHYR_IMAGE", "fitiotlab/iot-lab-jupyterlab-zephyr")
# Registries and namespaces of the images of the users, comma separated;
# empty: only the images of the list
JUPYTERHUB_CUSTOM_IMAGE_PREFIXES = [
    p.strip()
    for p in os.getenv("JUPYTERHUB_CUSTOM_IMAGE_PREFIXES", "docker.io/fitiotlab/,ghcr.io/iot-lab/").split(",")
    if p.strip()
]
# Largest image of a user, compressed, in GB
JUPYTERHUB_CUSTOM_IMAGE_MAX_GB = float(os.getenv("JUPYTERHUB_CUSTOM_IMAGE_MAX_GB") or 8)
# Seconds to wait for a server: the first start copies the notebooks to the
# volume before JupyterLab starts (several GB for the training notebooks)
JUPYTERHUB_SPAWN_TIMEOUT = int(os.getenv("JUPYTERHUB_SPAWN_TIMEOUT") or 300)
IOTLAB_USE_CUSTOM_API_URL = bool(os.getenv("IOTLAB_API_URL", 0))
IOTLAB_API_URL = os.getenv("IOTLAB_API_URL", "https://www.iot-lab.info/api/")
# Sites whose frontend gets .iotlabrc: empty, those of the API (GET sites)
IOTLAB_SITES = os.getenv("IOTLAB_SITES", "")
# Seconds the list of the sites read from the API is kept
IOTLAB_SITES_CACHE = 3600

# General configuration
c.JupyterHub.base_url = "/"

# hub listen ips
c.JupyterHub.hub_ip = "jupyterhub-iotlab"
# hub hostname/ip
c.JupyterHub.hub_connect_ip = "jupyterhub-iotlab"

# Add path for IoT-LAB custom template
c.JupyterHub.template_paths = ["iotlab_template/."]

# Use IoT-LAB authenticator
c.JupyterHub.authenticator_class = "iotlabauthenticator"
c.Authenticator.allow_all = True
c.Authenticator.admin_users = {"abadie"}

c.Authenticator.enable_auth_state = True

# Docker spawner configuration

# Set some limit
c.DockerSpawner.cpu_limit = 1
c.DockerSpawner.mem_limit = "2G"

# Images of the spawn form, the first one is the default
LAB_IMAGES = [
    images.LabImage(
        key="training",
        title="IoT-LAB training",
        image=JUPYTERLAB_DOCKER_IMAGE,
        description="The training notebooks with RIOT, Contiki-NG, Ariel OS (Rust), "
        "the ARM toolchains, the scientific and AI Python packages.",
        training=True,
        notebook_dir="training",
    ),
    images.LabImage(
        key="minimal",
        title="IoT-LAB basic",
        image=JUPYTERLAB_MINIMAL_IMAGE,
        description="The IoT-LAB command line tools only: experiments, firmwares built "
        "elsewhere, Linux nodes over SSH, measures.",
    ),
]
if JUPYTERLAB_ZEPHYR_IMAGE:
    LAB_IMAGES.append(
        images.LabImage(
            key="zephyr",
            title="Zephyr",
            image=JUPYTERLAB_ZEPHYR_IMAGE,
            description="Zephyr RTOS with west and its ARM toolchain, for the IoT-LAB "
            "boards it supports (IoT-LAB M3 and A8-M3, nRF52, DWM1001, ST, SAM R, RP2040...).",
            notebook_dir="zephyr",
        )
    )
CUSTOM_MAX_BYTES = int(JUPYTERHUB_CUSTOM_IMAGE_MAX_GB * 1e9)

# Default image, and the one of the API without user options
c.DockerSpawner.image = JUPYTERLAB_DOCKER_IMAGE
# Images of the list are pulled by the deployment (docker compose pull)
c.DockerSpawner.pull_policy = "ifnotpresent"


_SITES_CACHE: dict[str, object] = {"sites": [], "time": 0.0}


async def iotlab_sites(log) -> list[str]:
    """Sites of IOTLAB_SITES, or else of the API, the last list kept when it fails"""
    if IOTLAB_SITES:
        return [site for site in IOTLAB_SITES.split(",") if site]
    if time.monotonic() - _SITES_CACHE["time"] > IOTLAB_SITES_CACHE:
        try:
            _SITES_CACHE["sites"] = await asyncio.to_thread(fetch_sites, IOTLAB_API_URL)
            _SITES_CACHE["time"] = time.monotonic()
        except Exception as err:  # noqa: BLE001 the spawn goes on without the copies
            log.warning("Cannot read the sites of %s: %s", IOTLAB_API_URL, err)
    return list(_SITES_CACHE["sites"])


def options_form(spawner):
    """Spawn form, preselecting the previous choice of the user"""
    if len(LAB_IMAGES) == 1 and not JUPYTERHUB_CUSTOM_IMAGE_PREFIXES:
        return ""
    previous = spawner.user_options or {}
    return images.options_form(
        LAB_IMAGES,
        JUPYTERHUB_CUSTOM_IMAGE_PREFIXES,
        previous.get("lab_image"),
        previous.get("custom_image", ""),
    )


class IoTLABSpawner(DockerSpawner):
    """DockerSpawner with the images of the spawn form"""

    async def options_from_form(self, formdata):
        """user_options of the form, or of /hub/spawn?image=...: an error
        shows the form again with its message"""
        options = images.options_from_form(formdata)
        selection = await asyncio.to_thread(
            images.select, options, LAB_IMAGES, JUPYTERHUB_CUSTOM_IMAGE_PREFIXES, CUSTOM_MAX_BYTES
        )
        if selection.custom:
            return {"lab_image": images.CUSTOM, "custom_image": selection.image}
        return {"lab_image": next(i.key for i in LAB_IMAGES if i.image == selection.image)}


# Docker spawner with the image of the form
c.JupyterHub.spawner_class = IoTLABSpawner
c.DockerSpawner.options_form = options_form

# tell the user containers to connect to our docker network
c.DockerSpawner.network_name = DOCKER_NETWORK_NAME

# delete containers when they are stopped
c.DockerSpawner.remove = True

# Use jupyterlab by default
c.Spawner.default_url = "/lab"

# Container start, then JupyterLab answering after the copy of the notebooks
c.Spawner.start_timeout = JUPYTERHUB_SPAWN_TIMEOUT
c.Spawner.http_timeout = JUPYTERHUB_SPAWN_TIMEOUT

c.DockerSpawner.debug = True

# Ensure the user containers are removed after 1h of inactivity
c.JupyterHub.services = [
    {
        "name": "idle-culler",
        "command": [sys.executable, "-m", "jupyterhub_idle_culler", "--timeout=3600"],
    },
]

c.JupyterHub.load_roles = [
    {
        "name": "idle-culler",
        "services": [
            "idle-culler",
        ],
        "scopes": [
            "list:users",
            "read:users:activity",
            "admin:servers",
        ],
    },
]

WORK_DIR = "/home/{}/work".format(JUPYTERLAB_USERNAME)

WORK_VOLUME = "jupyterhub-user-{username}"
# Notebooks copied in the work volume at the first start, by the entrypoint
TRAINING_MOUNT = "/opt/training"

c.DockerSpawner.volumes = {WORK_VOLUME: WORK_DIR}


def userdata_hook(spawner, auth_state):
    spawner.userdata = auth_state["userdata"]


c.Spawner.auth_state_hook = userdata_hook


def work_volume(spawner):
    """Name of the docker volume mounted on WORK_DIR for this user"""
    for volume, bind in spawner.volume_binds.items():
        if bind["bind"] == WORK_DIR:
            return volume
    raise RuntimeError("No volume mounted on {}".format(WORK_DIR))


# Customize the user container just before it starts
async def spawner_hook(spawner):
    """Image of the user options, account setup, settings of the container"""

    # The form gave lab_image (and custom_image); the API and the links may
    # give image: DockerSpawner would check that one against allowed_images
    options = dict(spawner.user_options or {})
    raw_image = options.pop("image", None)
    if raw_image and "lab_image" not in options:
        options["lab_image"] = raw_image
    selection = await asyncio.to_thread(
        images.select, options, LAB_IMAGES, JUPYTERHUB_CUSTOM_IMAGE_PREFIXES, CUSTOM_MAX_BYTES
    )
    spawner.user_options = options
    spawner.image = selection.image
    if selection.custom:
        # Pulled at each start, here: DockerSpawner does not pull digests
        spawner.log.info("Pulling %s for %s", selection.image, spawner.user.name)
        await spawner.docker("pull", selection.image)
        spawner.pull_policy = "never"
    else:
        spawner.pull_policy = "ifnotpresent"

    volumes = {WORK_VOLUME: WORK_DIR}
    if selection.training:
        volumes[JUPYTERHUB_TRAINING_DIR] = {"bind": TRAINING_MOUNT, "mode": "ro"}
    spawner.volumes = volumes

    # SSH key and .iotlabrc in the work volume, key added to the IoT-LAB
    # account, .iotlabrc copied to the frontends: the password stays in the
    # hub. The helper container uses the minimal image, always present.
    sites = await iotlab_sites(spawner.log)
    await setup_account(
        spawner.docker,
        JUPYTERLAB_MINIMAL_IMAGE,
        work_volume(spawner),
        WORK_DIR,
        spawner.userdata["username"],
        spawner.userdata["password"],
        sites,
    )

    spawner.environment = {
        "IOTLAB_LOGIN": spawner.userdata["username"],
        "IOTLAB_SITES": ",".join(sites),
    }
    if IOTLAB_USE_CUSTOM_API_URL is True:
        spawner.environment.update({"IOTLAB_API_URL": IOTLAB_API_URL})

    # Each image opens its own directory of the work volume: the notebooks
    # of the image are copied there by the entrypoint before JupyterLab starts
    spawner.notebook_dir = (
        "{}/{}".format(WORK_DIR, selection.notebook_dir) if selection.notebook_dir else WORK_DIR
    )

    host_config = {
        "log_config": LogConfig(
            type=LogConfig.types.SYSLOG,
            config={"tag": "jupyterhub-user-{}".format(spawner.userdata["username"])},
        )
    }
    if selection.debug:
        # GDB and RIOT native; not for the images of the users
        host_config.update({"cap_add": ["SYS_PTRACE"], "security_opt": ["seccomp=unconfined"]})
    spawner.extra_host_config = host_config


c.DockerSpawner.pre_spawn_hook = spawner_hook
