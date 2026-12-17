# Training image of the hub: the tools of the training notebooks; the hub
# mounts the notebooks, copied in the work volume at the first start
ARG BASE_IMAGE=fitiotlab/iot-lab-jupyterlab-base
FROM ${BASE_IMAGE}

RUN echo "cd ~/work/training" >> /home/${NB_USER}/.bashrc

USER ${NB_USER}
