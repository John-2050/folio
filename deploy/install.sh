#!/bin/sh
set -eu
cd /srv/folio
install -d -m 0700 -o 10001 -g 10001 control
install -m 0644 deploy/folio-update.service deploy/folio-update.path /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now folio-update.path
