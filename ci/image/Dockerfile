# Seafile 13.0.32 with this Seahub fork and the matching seafevents fork, for CI
# (ci/make-overlay.sh writes ./overlay next to this file).
#
# The overlay holds only the files our fork commits change (make-overlay.sh), copied over the
# same upstream version the image ships (13.0.32: seahub and seafevents at v13.0.32-server are
# byte-identical to the image apart from the SEAFILE_VERSION line in seahub/settings.py).
# The build fails if the overlay does not match OVERLAY_SHA256 or the image is another version.
ARG BASE=seafileltd/seafile-mc@sha256:8d9c9a2c74baefff86ca77a48f639130c14ebd07a4f3ef2f278caf0650084672
FROM ${BASE}
ARG SEAFILE_VERSION=13.0.32
ARG OVERLAY_SHA256
COPY overlay /tmp/fork-overlay
RUN set -e; v=/opt/seafile/seafile-server-${SEAFILE_VERSION}; cd /tmp/fork-overlay; \
    test -d "$v/seahub/seahub" -a -d "$v/pro/python/seafevents" \
      || { echo "base image is not Seafile ${SEAFILE_VERSION}" >&2; exit 1; }; \
    test -n "${OVERLAY_SHA256}" || { echo "OVERLAY_SHA256 not set" >&2; exit 1; }; \
    echo "${OVERLAY_SHA256}  MANIFEST" | sha256sum -c -; sha256sum -c --quiet MANIFEST; \
    cp -r seahub/. "$v/seahub/"; cp -r seafevents/. "$v/pro/python/seafevents/"; \
    install -D -m 0644 SOURCE /opt/seafile/fork-overlay.SOURCE; \
    python3 -m compileall -q "$v/seahub/seahub" "$v/pro/python/seafevents" >/dev/null; \
    rm -rf /tmp/fork-overlay
