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

## Zephyr on the IoT-LAB M3

Zephyr has no IoT-LAB M3 board: the boards `iotlab_m3` and `iotlab_a8_m3`
come from the [iot-lab-zephyr](https://github.com/iot-lab/iot-lab-zephyr)
module, installed in `/opt/iot-lab-zephyr` (read only, `IOTLAB_ZEPHYR`).
`west build` finds them through `ZEPHYR_EXTRA_MODULES`.

```python
!echo $ZEPHYR_EXTRA_MODULES && ls $IOTLAB_ZEPHYR/boards/iotlab $IOTLAB_ZEPHYR/samples
```

The M3 has an STM32F103 (64 KB of RAM), an AT86RF231 IEEE 802.15.4 radio,
an accelerometer and magnetometer (LSM303DLHC) and an external flash. Its
console is on the serial port of the node, at 500000 baud.

### Build the hello sample

The sample prints a message every second and toggles a LED:

```python
!west build -p auto -b iotlab_m3 -d build-hello $IOTLAB_ZEPHYR/samples/hello
```

To write your own application, start from a copy of the sample:
`cp -r $IOTLAB_ZEPHYR/samples/hello ~/work/zephyr/my-app`.

### Radio: UDP echo over IEEE 802.15.4

Two nodes exchange UDP packets over 6LoWPAN with the Zephyr echo samples
(server `2001:db8::1`, client `2001:db8::2`, channel 26). The
`net-small.conf` file of the module reduces the network buffers to fit in
the RAM of the M3:

```python
!west build -p auto -b iotlab_m3 -d build-server $ZEPHYR_BASE/samples/net/sockets/echo_server -- \
    "-DEXTRA_CONF_FILE=overlay-802154.conf;$IOTLAB_ZEPHYR/conf/net-small.conf"
```

```python
!west build -p auto -b iotlab_m3 -d build-client $ZEPHYR_BASE/samples/net/sockets/echo_client -- \
    "-DEXTRA_CONF_FILE=overlay-802154.conf;$IOTLAB_ZEPHYR/conf/net-small.conf"
```

### Submit an experiment on IoT-LAB

Submit an experiment with two M3 nodes next to each other at Grenoble:

```python
!iotlab-experiment submit -n "zephyr-m3" -d 30 -l grenoble,m3,40-41
```

Wait for the experiment to be in the Running state:

```python
!iotlab-experiment wait --timeout 60 --cancel-on-timeout
```

Get the nodes:

```python
!iotlab-experiment --jmespath="items[*].network_address | sort(@)" get --nodes
```

If the nodes are not available, choose other ids next to each other (the
nodes must hear each other) and use them in the commands below.

### Open the serial ports, then flash

1. Open two Jupyter terminals (`File > New > Terminal`) and open the serial
   port of each node through the Grenoble frontend:

<!-- #raw -->
ssh $IOTLAB_LOGIN@grenoble.iot-lab.info nc m3-40 20000
<!-- #endraw -->

<!-- #raw -->
ssh $IOTLAB_LOGIN@grenoble.iot-lab.info nc m3-41 20000
<!-- #endraw -->

2. Flash the server on the first node and the client on the second one:

```python
!iotlab-node --flash build-server/zephyr/zephyr.elf -l grenoble,m3,40
```

```python
!iotlab-node --flash build-client/zephyr/zephyr.elf -l grenoble,m3,41
```

The client sends UDP packets to the server, which sends them back: the
terminals print the packets received. The first packets may be lost while
the nodes discover each other.

The hello sample works the same way:
`iotlab-node --flash build-hello/zephyr/zephyr.elf -l grenoble,m3,40`.

### Free up the resources

Stop your experiment to free up the nodes:

```python
!iotlab-experiment stop
```
