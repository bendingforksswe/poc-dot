#!/bin/sh
set -eu

until [ -s /var/lib/zitadel/admin.pat ]; do sleep 2; done
