#!/bin/bash
# Installs WeAreBoss on a cPanel/WHM server. Run as root from this folder.
set -e
T=/usr/local/cpanel/whostmgr/docroot/cgi/weareboss
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Run this as root."; exit 1; }
[ -x /usr/local/cpanel/bin/register_appconfig ] || { echo "cPanel/WHM was not found."; exit 1; }
systemctl is-active -q firewalld || { echo "firewalld has to be running."; exit 1; }
install -d -m 755 "$T"; cp -r plugin/. "$T/"; chown -R root:root "$T"; chmod 600 "$T"/*; chmod 700 "$T"/*.py "$T"/*.cgi
install -m 644 plugin/icon.svg /usr/local/cpanel/whostmgr/docroot/addon_plugins/weareboss.svg
/usr/local/cpanel/bin/register_appconfig "$PWD/weareboss.conf"
echo "Done. Open WHM > Plugins > WeAreBoss. Nothing is blocked until you press Save."
