FROM busybox:1.37.0
COPY --chown=10001:10001 . /bundle/
USER 10001:10001
