#!/bin/bash

set -e

WORK=/home/${NB_USER}/work

# If the run command is the default, do some initialization first
if [ "$(which "$1")" = "/usr/local/bin/start-singleuser.sh" ]
then
    # The hub writes the SSH key and .iotlabrc in the work volume, adds the
    # key to the IoT-LAB account and copies .iotlabrc to the frontends before
    # the start: link them in the home. The packages installed with
    # 'cargo install' go to the volume too.
    mkdir -p ${WORK}/.cargo
    ln -sfn ${WORK}/.ssh /home/${NB_USER}/.ssh
    ln -sf ${WORK}/.iotlabrc /home/${NB_USER}/.iotlabrc
    ln -sfn ${WORK}/.cargo /home/${NB_USER}/.cargo

    # Notebooks of the image (/opt/notebooks/<name>, the training notebooks
    # mounted by the hub included): copied in the volume at the first start,
    # the user's copy is never overwritten. They must exist before JupyterLab
    # starts, the training directory being its root directory.
    for dir in /opt/notebooks/*/
    do
        [ -d "${dir}" ] || continue
        name=$(basename "${dir}")
        if [ ! -d "${WORK}/${name}" ]
        then
            echo "Copying the ${name} notebooks"
            cp -R "${dir}" "${WORK}/${name}"
        fi
    done
fi

echo "All done, starting jupyterlab..."
# Run the command provided
exec "$@"
