#!/bin/bash

set -e

# If the run command is the default, do some initialization first
if [ "$(which "$1")" = "/usr/local/bin/start-singleuser.sh" ]
then
    : ${NOTEBOOK_DIR:=/home/${NB_USER}/work}

    # The hub writes the SSH key and .iotlabrc in the work volume, adds the
    # key to the IoT-LAB account and copies .iotlabrc to the frontends before
    # the start: link them in the home
    ln -sfn /home/${NB_USER}/work/.ssh /home/${NB_USER}/.ssh
    ln -sf /home/${NB_USER}/work/.iotlabrc /home/${NB_USER}/.iotlabrc

    # The training directory must exist before JupyterLab starts because it is
    # used as the server root_dir, so bootstrap it synchronously here.
    if [ ! -d /home/${NB_USER}/work/training ]
    then
        echo "Bootstraping training directory for user '${IOTLAB_LOGIN}'"
        cp -R /opt/training /home/${NB_USER}/work/training
    else
        echo "Training directory already exists"
    fi
fi

# Only configure labextensions once; the config is written to the persistent
# user volume so there is no need to repeat this on every container start.
_LABEXT_FLAG=/home/${NB_USER}/work/.labext_configured
if [ ! -f "${_LABEXT_FLAG}" ]
then
    jupyter labextension enable jupyterlab_jupytext
    jupyter labextension disable "@jupyterlab/apputils-extension:announcements"
    touch "${_LABEXT_FLAG}"
fi

echo "All done, starting jupyterlab..."
# Run the command provided
exec "$@"
