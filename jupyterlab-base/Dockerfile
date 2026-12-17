# Tools of the training notebooks on top of the minimal image: toolchains
# (ARM GCC, Rust), build tools, scientific and AI Python packages. Base of the
# training image of the hub and of the local image of iot-lab-training.
ARG MINIMAL_IMAGE=fitiotlab/iot-lab-jupyterlab-minimal
FROM ${MINIMAL_IMAGE}

LABEL maintainer="alexandre.abadie@inria.fr"

USER root

RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        bsdmainutils \
        build-essential \
        clang \
        cmake \
        g++-multilib \
        iproute2 \
        mosquitto-clients \
        net-tools \
        ninja-build \
        pkg-config \
        texlive-fonts-recommended \
        texlive-latex-recommended \
        texlive-plain-generic \
        texlive-xetex \
        tshark \
        wget \
        && \
    apt-get clean && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# ARM Toolchain
ARG ARM_URLBASE=https://developer.arm.com/-/media/Files/downloads/gnu
ARG ARM_URL=${ARM_URLBASE}/14.2.rel1/binrel/arm-gnu-toolchain-14.2.rel1-x86_64-arm-none-eabi.tar.xz
ARG ARM_SHA256=62a63b981fe391a9cbad7ef51b17e49aeaa3e7b0d029b36ca1e9c3b2a9b78823
ARG ARM_FOLDER=arm-gnu-toolchain-14.2.rel1-x86_64-arm-none-eabi
RUN mkdir -p /opt && \
    curl -L -o /opt/gcc-arm-none-eabi.tar.xz ${ARM_URL} && \
    echo "${ARM_SHA256}  /opt/gcc-arm-none-eabi.tar.xz" | sha256sum -c && \
    tar -C /opt -xf /opt/gcc-arm-none-eabi.tar.xz && \
    rm -f /opt/gcc-arm-none-eabi.tar.xz && \
    rm -rf /opt/${ARM_FOLDER}/share/doc

ENV PATH=${PATH}:/opt/${ARM_FOLDER}/bin

# Arm GCC 5 for contiki-ng
ARG ARM_GCC_ARCHIVE='/opt/gcc-arm-none-eabi-5.tar.bz2'
ARG ARM_GCC_URL='https://launchpad.net/gcc-arm-embedded/5.0/5-2015-q4-major/+download/gcc-arm-none-eabi-5_2-2015q4-20151219-linux.tar.bz2'
RUN mkdir -p /opt && \
    curl -L -o ${ARM_GCC_ARCHIVE} ${ARM_GCC_URL} && \
    echo "f88caac80b4444a17344f57ccb760b90 *${ARM_GCC_ARCHIVE}" | md5sum -c && \
    tar -C /opt -jxf ${ARM_GCC_ARCHIVE} && \
    rm -f ${ARM_GCC_ARCHIVE} && \
    rm -rf /opt/gcc-arm-none-eabi-*/share/doc

# Rust toolchain with ARM embedded targets, out of the home: a volume mounted
# on the home or on ~/.cargo does not hide it. The toolchain is group writable
# (rustup target add) for the users group, kept when the local image changes
# the uid of jovyan. 'cargo install' writes to ~/.cargo (CARGO_HOME default),
# whose bin directory comes first in the PATH.
ENV RUSTUP_HOME=/opt/rust/rustup
ENV PATH=/home/${NB_USER}/.cargo/bin:/opt/rust/cargo/bin:${PATH}
RUN install -d -o ${NB_UID} -g ${NB_GID} -m 2775 /opt/rust
USER ${NB_USER}
RUN export CARGO_HOME=/opt/rust/cargo && \
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | \
    sh -s -- -y --no-modify-path --profile minimal --default-toolchain stable && \
    rustup target add \
        thumbv6m-none-eabi \
        thumbv7m-none-eabi \
        thumbv7em-none-eabi \
        thumbv7em-none-eabihf \
        thumbv8m.base-none-eabi \
        thumbv8m.main-none-eabi \
        thumbv8m.main-none-eabihf && \
    cargo install git-cache laze && \
    rm -rf /opt/rust/cargo/registry /opt/rust/cargo/git && \
    chmod -R g+w /opt/rust
USER root

# Python packages
RUN python3 -m pip install --no-cache \
    aiocoap==0.4.17 \
    asynchttp==0.0.4 \
    asyncssh==2.23.0 \
    cbor==1.0.0 \
    cbor2==6.1.1 \
    cryptography==48.0.0 \
    emlearn==0.21.1 \
    ipympl==0.10.0 \
    ipywidgets==8.1.8 \
    matplotlib==3.10.9 \
    numpy==2.4.6 \
    paho-mqtt==2.1.0 \
    pandas==3.0.3 \
    pycayennelpp==2.4.0 \
    python-cayennelpp==0.1.0 \
    scapy==2.7.0 \
    seaborn==0.13.2 \
    scikit-learn==1.8.0 \
    scipy==1.17.1
