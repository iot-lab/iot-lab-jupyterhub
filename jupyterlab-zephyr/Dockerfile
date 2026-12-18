# Zephyr: the minimal image with Zephyr, west and the ARM toolchain of the
# Zephyr SDK, for the IoT-LAB boards supported by Zephyr. The workspace has
# only the modules of these boards (manifest.project-filter).
ARG MINIMAL_IMAGE=fitiotlab/iot-lab-jupyterlab-minimal

# iot-lab-zephyr: Zephyr module with the IoT-LAB M3 and A8-M3 boards. Cloned
# from IOTLAB_ZEPHYR_REPO by default; a local checkout replaces this stage with
# 'docker build --build-context iot-lab-zephyr=<path>'.
FROM ${MINIMAL_IMAGE} AS iot-lab-zephyr-clone
ARG IOTLAB_ZEPHYR_REPO=https://github.com/iot-lab/iot-lab-zephyr
ARG IOTLAB_ZEPHYR_REF=main
RUN git clone --depth 1 --branch ${IOTLAB_ZEPHYR_REF} ${IOTLAB_ZEPHYR_REPO} /tmp/iot-lab-zephyr && \
    rm -rf /tmp/iot-lab-zephyr/.git

FROM scratch AS iot-lab-zephyr
COPY --from=iot-lab-zephyr-clone /tmp/iot-lab-zephyr /

FROM ${MINIMAL_IMAGE}

LABEL maintainer="alexandre.abadie@inria.fr"

USER root

RUN apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        cmake \
        device-tree-compiler \
        file \
        gperf \
        ninja-build \
        xz-utils \
        && \
    apt-get clean && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Zephyr SDK: the minimal bundle and the arm-zephyr-eabi toolchain only, checked
# against the sha256.sum of the release
ARG ZEPHYR_SDK_VERSION=1.0.1
ARG ZEPHYR_SDK_SHA256=ca9bc0ff66fafca1dac9d592a36d953cf16d096a9d09b1c0357f021cf9f6a7eb
ARG ZEPHYR_ARM_TOOLCHAIN_SHA256=21b85981cb5a1818d9bc53d82af80f208946ec038b982ff1907287572ed3a634
ARG ZEPHYR_SDK_URL=https://github.com/zephyrproject-rtos/sdk-ng/releases/download/v${ZEPHYR_SDK_VERSION}
ENV ZEPHYR_SDK_INSTALL_DIR=/opt/zephyr-sdk-${ZEPHYR_SDK_VERSION}
ENV ZEPHYR_TOOLCHAIN_VARIANT=zephyr
RUN cd /opt && \
    curl -fsSL -o sdk.tar.xz ${ZEPHYR_SDK_URL}/zephyr-sdk-${ZEPHYR_SDK_VERSION}_linux-x86_64_minimal.tar.xz && \
    echo "${ZEPHYR_SDK_SHA256}  sdk.tar.xz" | sha256sum -c && \
    tar xf sdk.tar.xz && rm sdk.tar.xz && \
    rm -rf ${ZEPHYR_SDK_INSTALL_DIR}/hosttools && \
    mkdir -p ${ZEPHYR_SDK_INSTALL_DIR}/gnu && cd ${ZEPHYR_SDK_INSTALL_DIR}/gnu && \
    curl -fsSL -o arm.tar.xz ${ZEPHYR_SDK_URL}/toolchain_gnu_linux-x86_64_arm-zephyr-eabi.tar.xz && \
    echo "${ZEPHYR_ARM_TOOLCHAIN_SHA256}  arm.tar.xz" | sha256sum -c && \
    tar xf arm.tar.xz && rm arm.tar.xz && \
    rm -rf arm-zephyr-eabi/share/doc arm-zephyr-eabi/share/info arm-zephyr-eabi/share/man

# Zephyr workspace, read only for the users: 'west build' works from any
# directory through ZEPHYR_BASE, the builds go to the work volume
ARG ZEPHYR_VERSION=v4.5.1
ARG ZEPHYR_MODULES="cmsis cmsis_6 hal_atmel hal_nordic hal_rpi_pico hal_st hal_stm32 littlefs loramac-node mbedtls openthread picolibc segger tf-psa-crypto zcbor"
# STM32 series of the IoT-LAB boards (m3 and a8-m3, st-lrwan1, st-iotnode,
# nucleo-wl55jc): the other series of hal_stm32 (1.2 GB) are removed
ARG ZEPHYR_STM32_SERIES="f1 l0 l4 wl"
ENV ZEPHYR_WORKSPACE=/opt/zephyrproject
ENV ZEPHYR_BASE=${ZEPHYR_WORKSPACE}/zephyr
RUN python3 -m pip install --no-cache west && \
    west init --mr ${ZEPHYR_VERSION} --clone-opt=--depth=1 \
        -m https://github.com/zephyrproject-rtos/zephyr ${ZEPHYR_WORKSPACE} && \
    cd ${ZEPHYR_WORKSPACE} && \
    west config manifest.project-filter -- \
        "-.*,$(echo ${ZEPHYR_MODULES} | sed -e 's/\([^ ]\+\)/+\1/g' -e 's/ /,/g')" && \
    west update --narrow --fetch-opt=--depth=1 && \
    cd modules/hal/stm32 && \
    for dir in stm32cube/stm32* dts/st/*; do \
        [ -d "${dir}" ] || continue; \
        series=$(basename "${dir}" | sed -e 's/^stm32//' -e 's/xx$//'); \
        case " ${ZEPHYR_STM32_SERIES} " in *" ${series} "*) ;; *) rm -rf "${dir}" ;; esac; \
    done && \
    cd ${ZEPHYR_WORKSPACE} && \
    python3 -m pip install --no-cache -r zephyr/scripts/requirements-base.txt && \
    west list -f "{name}"

# west writes zephyr.base in the workspace config at the first command when
# it is not there: set it now, the workspace is read only for the users
RUN cd ${ZEPHYR_WORKSPACE} && west config zephyr.base zephyr

# Boards of the IoT-LAB M3 and A8-M3, read only: 'west build -b iotlab_m3'
# finds them through ZEPHYR_EXTRA_MODULES
ENV IOTLAB_ZEPHYR=/opt/iot-lab-zephyr
ENV ZEPHYR_EXTRA_MODULES=${IOTLAB_ZEPHYR}
COPY --from=iot-lab-zephyr / ${IOTLAB_ZEPHYR}

# Notebooks copied in the work volume at the first start
COPY notebooks /opt/notebooks

USER ${NB_USER}
