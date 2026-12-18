# IoT-LAB basic: JupyterLab with the IoT-LAB command line tools only, and the
# base of the other images (training, Zephyr) and of the images of the users
ARG JUPYTERHUB_VERSION=5
FROM quay.io/jupyterhub/singleuser:${JUPYTERHUB_VERSION}

LABEL maintainer="alexandre.abadie@inria.fr"

USER root

RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        iputils-ping \
        less \
        make \
        openssh-client \
        socat \
        unzip \
        vim \
        xxd \
        && \
    apt-get clean && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# IoT-LAB tools, jupytext for the notebooks in markdown
RUN python3 -m pip install --no-cache \
    iotlabaggregator==2.3.1 \
    iotlabcli==3.5.0 \
    iotlabsshcli==1.2.3 \
    iotlabwscli==0.4.0 \
    git+https://github.com/iot-lab/oml-plot-tools.git@master \
    jupyterlab-widgets \
    jupytext \
    pyserial==3.5

# Markdown files open as Jupytext notebooks; jupytext enabled and no "get
# notified about official Jupyter news" popup, for all the users
RUN mkdir -p /opt/conda/share/jupyter/lab/settings && \
    echo '{"@jupyterlab/docmanager-extension:plugin": {"defaultViewers": {"markdown": "Jupytext Notebook"}}}' \
    > /opt/conda/share/jupyter/lab/settings/overrides.json && \
    jupyter labextension enable jupyterlab_jupytext && \
    jupyter labextension disable "@jupyterlab/apputils-extension:announcements"

# Don't show the conda env in the prompt (system config: nothing in the home)
RUN conda config --system --set changeps1 False

# The aggregators (serial_aggregator, sniffer_aggregator) reach the nodes
# through 'ssh -N -D' SOCKS proxies to the frontends, in batch mode: accept
# the host key of a frontend at the first connection instead of failing
RUN printf 'Host *.iot-lab.info\n    StrictHostKeyChecking accept-new\n' \
    > /etc/ssh/ssh_config.d/iotlab.conf

# Links to the work volume, notebooks of the image; the hub writes the SSH key
# and .iotlabrc in the volume
COPY entrypoint.sh notebooks.sh /srv/
RUN chmod +x /srv/entrypoint.sh /srv/notebooks.sh
ENTRYPOINT ["tini", "--", "/srv/entrypoint.sh"]
CMD ["start-singleuser.sh"]

WORKDIR ${HOME}/work
USER ${NB_USER}
