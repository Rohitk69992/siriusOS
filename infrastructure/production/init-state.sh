#!/bin/bash
set -euo pipefail
umask 077
[[ $EUID == 0 && $1 == /* && ! -L $1 && ! -e $1 ]] || exit 1
mkdir -m700 "$1"
cd "$1"
install -d -m700 -o10001 -g10001 vault points incoming secondary keys
for role in admin app backup migrator csrf; do
  openssl rand -hex 32 > "keys/$role"
  chown 10001:10001 "keys/$role"
done
install -o999 -g999 -m600 keys/admin pg-admin
