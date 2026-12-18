## IoT-LAB JupyterHub


### Testing locally

- Ensure docker-compose is installed. Read
  [the documentation](https://docs.docker.com/compose/install/) for help

- Clone iot-lab-training in `/tmp`:
  ```
  git clone --recurse-submodules https://github.com/iot-lab/iot-lab-training /tmp/iot-lab-training
  ```

- Launch Jupyterhub:
  ```
  docker-compose up jupyterhub-iotlab
  ```

- Open http://localhost:8000 in a web browser

You can login with an iot-lab account.

### Images

After the login, the spawn form lists the JupyterLab images:

| Image | Directory | Content |
|-------|-----------|---------|
| IoT-LAB training (default) | `jupyterlab` (on `jupyterlab-base`) | the training notebooks, ARM GCC, Rust, the scientific and AI Python packages |
| IoT-LAB basic | `jupyterlab-minimal` | the IoT-LAB command line tools only; base of the other images |
| Zephyr | `jupyterlab-zephyr` | Zephyr, west and the ARM toolchain of the Zephyr SDK, for the IoT-LAB boards Zephyr supports, and the M3 and A8-M3 boards of the iot-lab-zephyr module |
| My own image | | a public image under `JUPYTERHUB_CUSTOM_IMAGE_PREFIXES` |

The form preselects the previous choice. A link or the REST API can choose
the image too: `/hub/spawn?image=minimal`, or
`POST /hub/api/users/<name>/server` with `{"image": "zephyr"}` (a key of the
list or an image reference).

Before each spawn, the hub writes `.iotlabrc` and, at the first spawn, an SSH
key in the work volume of the user, adds the key to the IoT-LAB account and
copies `.iotlabrc` to the frontends (`IOTLAB_SITES`, or else the sites of
the API, `GET sites`, read again every hour; 15 s at most per frontend). The password is not
passed to the user container: the entrypoint of the images only links
`~/.ssh`, `~/.iotlabrc` and `~/.cargo` to the volume, and copies the
notebooks of `/opt/notebooks/<name>` (`jupyterlab-minimal/notebooks.sh`) to
the volume when they are not there yet. The training notebooks are mounted by
the hub on `/opt/training` for the training image (the path `update.md`
fetches from), linked from `/opt/notebooks/training`.

All the images share the work volume of the user, each one opens its own
directory: `training` for the training image, `zephyr` for the Zephyr image,
the volume itself for the basic image and the images of the users. A
directory of notebooks is copied at the first start of its image, whichever
image created the volume; the copy of the user is never updated.

New versions of the notebooks are tags: when a directory of notebooks is a
git clone (the training notebooks), its last tag is its version. A copy of
the user with an older tag, or none, gets a `NEW-VERSION.md` file at the start
of the server, pointing to `update.md`; the file goes away at the next start
once the copy has the tag. Commits without a new tag change nothing.

#### Images of the users

A user image must be public, under one of the allowed prefixes, and at most
`JUPYTERHUB_CUSTOM_IMAGE_MAX_GB` compressed (read from the registry before the
pull). It is pulled at each start, and runs without the ptrace capability and
with the default seccomp profile. To work on IoT-LAB, it is built
`FROM fitiotlab/iot-lab-jupyterlab-minimal`, or has:

- `jupyterhub-singleuser` of JupyterHub 5 (the `quay.io/jupyterhub/singleuser`
  and Jupyter docker stacks images);
- the user `jovyan`, uid 1000, home `/home/jovyan`: the work volume is mounted
  on `/home/jovyan/work`, with `.ssh/id_rsa` and `.iotlabrc`, to link in the
  home;
- `openssh-client`, and the IoT-LAB tools it uses (`iotlabcli`, ...).

Note: the user containers share the docker network of the hub; keep the
prefixes to registries and namespaces you trust.

#### Settings

| Variable | Default | |
|----------|---------|-|
| `JUPYTERLAB_DOCKER_IMAGE` | `fitiotlab/iot-lab-jupyterlab` | training image, the default |
| `JUPYTERLAB_MINIMAL_IMAGE` | `fitiotlab/iot-lab-jupyterlab-minimal` | basic image, also used to write in the volumes |
| `JUPYTERLAB_ZEPHYR_IMAGE` | `fitiotlab/iot-lab-jupyterlab-zephyr` | Zephyr image, empty: not in the list |
| `JUPYTERHUB_CUSTOM_IMAGE_PREFIXES` | `docker.io/fitiotlab/,ghcr.io/iot-lab/` | allowed registries and namespaces, comma separated; empty: no user image |
| `JUPYTERHUB_CUSTOM_IMAGE_MAX_GB` | `8` | largest user image, compressed |
| `JUPYTERHUB_SPAWN_TIMEOUT` | `300` | seconds to wait for a server to start; the first start of a user copies the notebooks to the volume |
| `IOTLAB_IMAGES_TAG` | `latest` | tag of the images in `docker-compose.yml` (pull, up); set the `JUPYTERLAB_*_IMAGE` variables with the same tag |

#### Build

The images depend on each other, build them in this order:
```
docker compose build jupyterlab-minimal
docker compose build jupyterlab-base jupyterlab-zephyr
docker compose build jupyterlab jupyterhub-iotlab
```

The images are built with the `latest` tag, which the `FROM` of the next
images use. To publish them under another tag (a test deployment), tag them
after the build:
```
for i in jupyterhub jupyterlab-minimal jupyterlab-base jupyterlab jupyterlab-zephyr; do
    docker tag fitiotlab/iot-lab-$i fitiotlab/iot-lab-$i:devlabs
    docker push fitiotlab/iot-lab-$i:devlabs
done
```

The Zephyr image clones the
[iot-lab-zephyr](https://github.com/iot-lab/iot-lab-zephyr) module
(`IOTLAB_ZEPHYR_REPO`, `IOTLAB_ZEPHYR_REF` build arguments) in
`/opt/iot-lab-zephyr`. To build it with a local checkout instead (committed
files only, through `git archive`):
```
mkdir /tmp/iot-lab-zephyr
git -C /path/to/iot-lab-zephyr archive HEAD | tar -x -C /tmp/iot-lab-zephyr
docker build --build-context iot-lab-zephyr=/tmp/iot-lab-zephyr \
    -t fitiotlab/iot-lab-jupyterlab-zephyr jupyterlab-zephyr
```

### Tests

Unit tests (account setup, image choice), in the hub image, with the docker
socket and the user image `fitiotlab/iot-lab-jupyterlab` (or
`JUPYTERLAB_IMAGE`):
```
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
    -v $PWD/jupyterhub/iotlabauthenticator:/src -w /src --entrypoint sh \
    fitiotlab/iot-lab-jupyterhub -c \
    'pip install -q pytest . && cd tests && python3 -m pytest -q -p no:cacheprovider'
```

End to end test: a hub from this directory on 127.0.0.1:18000 with a test
login (no IoT-LAB account used), the spawn form, each image, the user image
`quay.io/jupyterhub/singleuser:5`, and checks in the user containers (account
files, tools, RIOT and Zephyr builds, cargo install kept in the volume). It
removes its containers and volumes at the end (`E2E_KEEP=1` keeps the hub):
```
JUPYTERHUB_TRAINING_DIR=/path/to/iot-lab-training \
JUPYTERLAB_DOCKER_IMAGE=fitiotlab/iot-lab-jupyterlab \
JUPYTERLAB_MINIMAL_IMAGE=fitiotlab/iot-lab-jupyterlab-minimal \
JUPYTERLAB_ZEPHYR_IMAGE=fitiotlab/iot-lab-jupyterlab-zephyr \
python3 tests/e2e/run.py
```

Copy of the notebooks and notice of a new version, in the minimal image:
```
tests/notebooks/run.sh fitiotlab/iot-lab-jupyterlab-minimal
```

GitHub Actions (`.github/workflows/tests.yml`) runs the unit tests and the
notebooks test on every push and pull request. The end to end test runs on demand (`Run workflow`,
with the branch of iot-lab-training to mount): it builds every image, about
12 GB.
