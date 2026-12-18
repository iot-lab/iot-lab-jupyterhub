---
jupyter:
  jupytext:
    text_representation:
      extension: .md
      format_name: markdown
      format_version: '1.3'
      jupytext_version: 1.19.3
  kernelspec:
    display_name: Python 3 (ipykernel)
    language: python
    name: python3
---

## Zephyr on IoT-LAB

This image has [Zephyr](https://zephyrproject.org) with `west` and the ARM
toolchain of the Zephyr SDK. The Zephyr workspace is in `/opt/zephyrproject`
(read only, `ZEPHYR_BASE`): your applications and their builds live in your
`work` directory, which is kept between sessions.

The workspace has the modules of the IoT-LAB boards supported by Zephyr:

| IoT-LAB board | Zephyr board | Sites |
|---------------|--------------|-------|
| nrf52840dk | `nrf52840dk/nrf52840` | saclay |
| nrf52dk | `nrf52dk/nrf52832` | saclay |
| dwm1001 | `decawave_dwm1001_dev` | lille, strasbourg |
| st-lrwan1 | `b_l072z_lrwan1` | saclay |
| st-iotnode | `disco_l475_iot1` | saclay |
| samr21 | `samr21_xpro` | saclay |
| samr34 | `samr34_xpro` | grenoble |
| arduino-zero | `arduino_zero` | saclay |
| rpi-pico | `rpi_pico` | saclay |
| nucleo-wl55jc | `nucleo_wl55jc` | grenoble |
| m3 | `iotlab_m3` | grenoble, lille, saclay, strasbourg |
| a8 (M3 of the node) | `iotlab_a8_m3` | grenoble, saclay, strasbourg |

The M3 boards come from the iot-lab-zephyr module: see the
[IoT-LAB M3 notebook](iotlab-m3.md).

Check the versions:

```python
!west --version && echo "Zephyr $(cat $ZEPHYR_BASE/VERSION | tr '\n' ' ')"
```

### Build the hello_world sample

`west build` works from any directory, thanks to `ZEPHYR_BASE`. Build the
`hello_world` sample for the nRF52840 DK, in the `build` directory next to
this notebook:

```python
!west build -p auto -b nrf52840dk/nrf52840 -d build $ZEPHYR_BASE/samples/hello_world
```

The firmware is `build/zephyr/zephyr.elf` (also `.hex` and `.bin`).

Your own application is a directory with a `CMakeLists.txt`, a `prj.conf` and
the sources: copy a sample to start, for example
`cp -r $ZEPHYR_BASE/samples/basic/blinky ~/work/zephyr/blinky`.

### Submit an experiment on IoT-LAB

Submit an experiment with one nRF52840 DK at Saclay:

```python
!iotlab-experiment submit -n "zephyr-hello" -d 20 -l 1,archi=nrf52840dk:multi+site=saclay
```

Wait for the experiment to be in the Running state:

```python
!iotlab-experiment wait --timeout 60 --cancel-on-timeout
```

Get the node:

```python
!iotlab-experiment --jmespath="items[*].network_address | sort(@)" get --nodes
```

### Open the serial port, then flash

1. Open a Jupyter terminal (`File > New > Terminal`) and open the serial port
   of the node through the Saclay frontend, with the node name printed above
   (`nrf52840dk-<id>`):

<!-- #raw -->
ssh $IOTLAB_LOGIN@saclay.iot-lab.info nc nrf52840dk-<id> 20000
<!-- #endraw -->

2. Flash the firmware: the terminal prints `Hello World! nrf52840dk/nrf52840`.

```python
!iotlab-node --flash build/zephyr/zephyr.elf
```

### Free up the resources

Stop your experiment to free up the node:

```python
!iotlab-experiment stop
```
