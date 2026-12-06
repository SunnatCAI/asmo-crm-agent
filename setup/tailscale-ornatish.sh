#!/usr/bin/env bash
# Tailscale o'rnatish: CRM'ga faqat sizning qurilmalaringizdan, shifrlangan ulanish orqali kirish uchun.
# Ishga tushirish:  sudo bash ~/asmo/agent/setup/tailscale-ornatish.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "sudo bilan ishga tushiring"; exit 1; }

echo "== 1. Tailscale o'rnatilmoqda (rasmiy tailscale.com o'rnatuvchisi)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh -o /tmp/tailscale-install.sh
  sh /tmp/tailscale-install.sh
  rm -f /tmp/tailscale-install.sh
fi
systemctl enable --now tailscaled

echo "== 2. Firewall: Tailscale ichidan keladigan ulanishlarga ruxsat"
ufw allow in on tailscale0 comment "Tailscale" >/dev/null
ufw status | grep -i tailscale || true

echo "== 3. Tailscale'ga kirish"
echo "Pastda https://login.tailscale.com/... havolasi chiqadi."
echo "Uni telefon yoki kompyuterda oching va Tailscale hisobingiz bilan tasdiqlang. Skript shuni kutib turadi."
tailscale up --hostname=asmo --operator=asmo

echo
echo "== Natija"
tailscale ip -4
tailscale status | head -5
echo
echo "TAYYOR. Shu oynani rasmga olib Claude'ga yuboring."
