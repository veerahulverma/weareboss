#!/bin/bash
# Opens every port the plugin closed, then removes it. Run as root.
set -e
T=/usr/local/cpanel/whostmgr/docroot/cgi/weareboss
"$T/engine.py" off >/dev/null
/usr/local/cpanel/bin/unregister_appconfig weareboss
rm -f /usr/local/cpanel/whostmgr/docroot/addon_plugins/weareboss.svg
rm -rf "$T" /var/cpanel/weareboss
echo "WeAreBoss was removed."
