#!/bin/sh
# Run as PUID:PGID (Unraid: 99:100, nobody:users) so files written into the
# media shares get the owner and permissions the rest of the server expects.
set -e
umask "${UMASK:-002}"
if [ "$(id -u)" = "0" ]; then
  mkdir -p "$ASSETMANAGER_DATA"
  chown "$PUID:$PGID" "$ASSETMANAGER_DATA"
  exec su-exec "$PUID:$PGID" python /opt/assetmanager/web.py
fi
exec python /opt/assetmanager/web.py
