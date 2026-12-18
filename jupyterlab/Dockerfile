# Training image of the hub: the tools of the training notebooks; the hub
# mounts the notebooks, copied in the work volume at the first start
ARG BASE_IMAGE=fitiotlab/iot-lab-jupyterlab-base
FROM ${BASE_IMAGE}

USER root
# The hub mounts the training notebooks on /opt/training, the path of
# update.md; the entrypoint copies the notebooks of /opt/notebooks
RUN mkdir -p /opt/notebooks && ln -s /opt/training /opt/notebooks/training

RUN echo "cd ~/work/training" >> /home/${NB_USER}/.bashrc

USER ${NB_USER}
