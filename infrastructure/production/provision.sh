#!/bin/bash
# Fresh Ubuntu 24.04 LTS only. Run from an existing administrative session.
set -euo pipefail
umask 077
source /etc/os-release
[[ $EUID == 0 && $ID == ubuntu && $VERSION_ID == 24.04 ]]
case "${1:-}" in
prepare)
  key=${2:?path to verified administrator public key}
  ssh-keygen -lf "$key" >/dev/null
  [[ $(wc -l < "$key") -eq 1 ]] && grep -Eq '^ssh-ed25519 ' "$key" || exit 1
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 ufw chrony unattended-upgrades openssl sudo git curl
  systemctl enable --now chrony docker unattended-upgrades
  printf '%s\n' 'APT::Periodic::Update-Package-Lists "1";' 'APT::Periodic::Unattended-Upgrade "1";' > /etc/apt/apt.conf.d/52sirius
  id sirius-admin &>/dev/null || useradd -m -s /bin/bash sirius-admin
  id sirius-app &>/dev/null || useradd -u 10001 -U -M -s /usr/sbin/nologin sirius-app
  [[ $(id -u sirius-app) == 10001 && $(id -g sirius-app) == 10001 ]]
  install -d -m700 -o sirius-admin -g sirius-admin /home/sirius-admin/.ssh
  auth=/home/sirius-admin/.ssh/authorized_keys
  if [[ -e $auth ]]; then cmp "$key" "$auth"; else install -m600 -o sirius-admin -g sirius-admin "$key" "$auth"; fi
  echo 'sirius-admin ALL=(ALL) NOPASSWD: ALL' >/etc/sudoers.d/91-sirius-admin
  chmod 440 /etc/sudoers.d/91-sirius-admin
  visudo -cf /etc/sudoers
  install -d -m700 /srv/sirius /etc/sirius
  echo 'Verify a second SSH login and sudo access before lockdown.'
  ;;
lockdown)
  [[ ${SUDO_USER:-} == sirius-admin && $3 == VERIFIED && -n ${SSH_CONNECTION:-} ]]
  read -r remote _ _ port <<<"$SSH_CONNECTION"
  [[ $port == 22 ]]
  python3 - "$remote" "$2" <<'PY'
import ipaddress,sys
net=ipaddress.ip_network(sys.argv[2])
if net.prefixlen < (24 if net.version==4 else 64) or ipaddress.ip_address(sys.argv[1]) not in net:
    sys.exit("Use the verified administrator network")
PY
  ufw allow from "$2" to any port 22 proto tcp
  ufw allow 80/tcp
  ufw allow 443/tcp
  ufw allow 443/udp
  ufw default deny incoming
  ufw --force enable
  printf '%s\n' 'PermitRootLogin no' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' \
    'AuthenticationMethods publickey' 'AllowUsers sirius-admin' >/etc/ssh/sshd_config.d/00-sirius.conf
  sshd -t
  sshd -T | grep -E '^(permitrootlogin|passwordauthentication|authenticationmethods|allowusers) '
  systemctl reload ssh
  ufw status verbose
  ;;
*) echo 'prepare PUBLIC_KEY or lockdown ADMIN_CIDR VERIFIED'; exit 2;;
esac
