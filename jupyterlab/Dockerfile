FROM fitiotlab/iot-lab-jupyterlab-base

WORKDIR ${HOME}/work

RUN echo "cd ~/work/training" >> ${HOME}/.bashrc

RUN chown -R ${NB_UID} ${HOME}

# The aggregators (serial_aggregator, sniffer_aggregator) reach the nodes
# through 'ssh -N -D' SOCKS proxies to the frontends, in batch mode: accept
# the host key of a frontend at the first connection instead of failing
RUN printf 'Host *.iot-lab.info\n    StrictHostKeyChecking accept-new\n' \
    > /etc/ssh/ssh_config.d/iotlab.conf

# Custom startup script
COPY entrypoint.sh /srv/entrypoint.sh
RUN chmod +x /srv/entrypoint.sh
ENTRYPOINT ["tini", "--", "/srv/entrypoint.sh"]
CMD ["start-singleuser.sh"]

# Run as jovyan (default user)
USER ${NB_USER}
