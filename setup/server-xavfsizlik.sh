#!/usr/bin/env bash
# ASMO server xavfsizligini kuchaytirish. Ishga tushirish:  sudo bash ~/asmo/agent/setup/server-xavfsizlik.sh
# Qayta ishga tushirsa ham zarari yo'q (idempotent). Docker qayta yonadi: bot va CRM 2-3 daqiqa ishlamaydi.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "sudo bilan ishga tushiring"; exit 1; }

echo "== 1. SSH: qo'shimcha cheklovlar"
cat > /etc/ssh/sshd_config.d/01-asmo.conf <<'EOF'
# ASMO: faqat asmo foydalanuvchisi, kalit bilan; ortiqcha imkoniyatlar o'chiq
AllowUsers asmo
X11Forwarding no
AllowAgentForwarding no
MaxAuthTries 3
LoginGraceTime 30
ClientAliveInterval 300
ClientAliveCountMax 2
EOF
sshd -t && systemctl reload ssh
sshd -T | grep -Ei "^(passwordauthentication|permitrootlogin|x11forwarding|maxauthtries|allowusers|pubkeyauthentication) "

echo "== 2. Tarmoq yadrosi (sysctl)"
cat > /etc/sysctl.d/90-asmo.conf <<'EOF'
net.ipv4.conf.all.send_redirects = 0
net.ipv4.conf.default.send_redirects = 0
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.default.accept_redirects = 0
net.ipv6.conf.all.accept_redirects = 0
net.ipv4.conf.all.accept_source_route = 0
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.all.log_martians = 1
net.ipv4.icmp_echo_ignore_broadcasts = 1
net.ipv4.tcp_syncookies = 1
kernel.dmesg_restrict = 1
kernel.kptr_restrict = 2
fs.protected_symlinks = 1
fs.protected_hardlinks = 1
EOF
sysctl --system >/dev/null && echo "sysctl qo'llandi"

echo "== 3. Docker: log hajmi cheklovi, konteynerlarda imtiyoz oshirish taqiqi, svet o'chsa ham konteynerlar saqlanadi"
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": {"max-size": "10m", "max-file": "3"},
  "no-new-privileges": true,
  "live-restore": true
}
EOF
systemctl restart docker
echo "Docker qayta yondi"

echo "== 4. Avtomatik xavfsizlik yangilanishlari (kerak bo'lsa tunda 04:00 da o'zi qayta yuklanadi)"
cat > /etc/apt/apt.conf.d/52asmo-unattended <<'EOF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:00";
Unattended-Upgrade::Remove-Unused-Kernel-Packages "true";
EOF
systemctl enable --now unattended-upgrades >/dev/null 2>&1 || true

echo "== 5. Firewall holati"
ufw status verbose
echo
echo "TAYYOR. Natijani (shu oynadagi matnni) Claude'ga yuboring."
