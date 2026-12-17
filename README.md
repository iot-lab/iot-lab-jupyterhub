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

You can login with an iot-lab account. Before each spawn, the hub writes
`.iotlabrc` and, at the first spawn, an SSH key in the work volume of the
user, adds the key to the IoT-LAB account and copies `.iotlabrc` to the
frontends (`IOTLAB_SITES`). The password is not passed to the user
container: the image only links `~/.ssh` and `~/.iotlabrc` to the volume.

### Tests

The tests of the account setup run in the hub image, with the docker socket
and the user image `fitiotlab/iot-lab-jupyterlab` (or `JUPYTERLAB_IMAGE`):
```
docker compose build jupyterhub-iotlab
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
    -v $PWD/jupyterhub/iotlabauthenticator:/src -w /src --entrypoint sh \
    fitiotlab/iot-lab-jupyterhub -c \
    'pip install -q pytest . && cd tests && python3 -m pytest -q -p no:cacheprovider'
```
