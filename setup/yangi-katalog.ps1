# Raqamli rasmlar papkasini serverdagi katalogga yuklaydi (KATALOG_YUKLASH.md).
#   .\yangi-katalog.ps1 -Papka "C:\...\rasmlar" [-Almashtir] [-Narxlar "C:\...\narxlar.txt"]
# 1) yangi kodni serverga ko'chiradi va agentni qayta build qiladi
# 2) bazaning zaxira nusxasini oladi
# 3) papkani konteynerga ko'chiradi va importni FONDA boshlaydi (log: /data/import.log)
param(
    [Parameter(Mandatory = $true)][string]$Papka,
    [switch]$Almashtir,
    [string]$Narxlar = "",
    [string]$Server = "asmo@192.168.100.12"
)
# "Stop" emas: docker compose jarayonni stderr'ga yozadi va PowerShell 5.1 uni xato deb to'xtab qoladi.
# Har bir qadam $LASTEXITCODE bilan tekshiriladi.
$ErrorActionPreference = "Continue"
$root = Split-Path (Split-Path $PSScriptRoot)   # D:\CRM AI Agent

Write-Host "1/4 Kod serverga ko'chirilmoqda..."
Push-Location $root
# PowerShell 5.1 pipe ikkilik ma'lumotni buzadi: pipe cmd ichida
cmd /c "tar --exclude=__pycache__ -cf - agent/bot agent/web agent/bilim/katalog.md agent/KATALOG_YUKLASH.md | ssh $Server `"cd ~/asmo && tar -xf - && cd agent && docker compose up -d --build agent`""
if ($LASTEXITCODE) { throw "Kodni ko'chirib bo'lmadi" }
Pop-Location

Write-Host "2/4 Baza zaxirasi..."
ssh $Server "cd ~/asmo/agent && docker compose exec -T agent sh -c 'cp /data/agent.db /data/agent.db.oldin-yangi-katalog-`$(date +%Y%m%d-%H%M)'"
if ($LASTEXITCODE) { throw "Zaxira olinmadi" }

Write-Host "3/4 Rasmlar yuklanmoqda (bir necha daqiqa)..."
ssh $Server "rm -rf ~/asmo/import && mkdir -p ~/asmo/import"
scp -q -r "$Papka" "${Server}:~/asmo/import/"
if ($LASTEXITCODE) { throw "Rasmlar serverga yuklanmadi" }
ssh $Server "cd ~/asmo/import && mv ./* yangi"
$args2 = "--yangi /import/yangi"
if ($Almashtir) { $args2 += " --almashtir" }
if ($Narxlar) {
    Get-Content $Narxlar -Raw | ssh $Server "cat > ~/asmo/import/narxlar.txt"
    $args2 += " --narxlar /import/narxlar.txt"
}
ssh $Server "cd ~/asmo/agent && docker compose exec -T agent rm -rf /import && docker compose cp ../import agent:/import"
if ($LASTEXITCODE) { throw "Rasmlar konteynerga ko'chirilmadi" }

Write-Host "4/4 Import fonda boshlandi."
ssh $Server "cd ~/asmo/agent && docker compose exec -d agent sh -c 'python -u -m bot.katalog_qosh $args2 > /data/import.log 2>&1'"
Write-Host "Kuzatish: ssh $Server `"cd ~/asmo/agent && docker compose exec -T agent tail -n 5 /data/import.log`""
