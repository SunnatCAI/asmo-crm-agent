. (Join-Path $PSScriptRoot 'twenty-lib.ps1')

$o = Get-TwentyObject 'opportunity'
Write-Output "Buyurtmalar (opportunity):"

# Obyekt nomi
try {
    $null = Invoke-Twenty PATCH "/rest/metadata/objects/$($o.id)" ([ordered]@{
        labelSingular = 'Buyurtma'; labelPlural = 'Buyurtmalar'; icon = 'IconShoppingCart' })
    Write-Output "  ~ nomi: Buyurtmalar"
} catch { Write-Output "  ! nomini o'zgartirib bo'lmadi: $_" }

# Bosqichlar
$stage = $o.fields | Where-Object name -eq 'stage'
# Standart variantlar (NEW, SCREENING, MEETING, PROPOSAL, CUSTOMER) o'chirilmaydi, ular qayta nomlanadi
$want = [ordered]@{
    NEW = "Yangi so'rov"; SCREENING = "Bog'lanildi"; MEETING = 'Kelishildi'; PROPOSAL = 'Zaklat olindi'
    TAYYORLANMOQDA = 'Tayyorlanmoqda'; TAYYOR = 'Tayyor'; CUSTOMER = 'Topshirildi'; BEKOR = 'Bekor qilindi'
}
$colors = @('sky','blue','purple','orange','yellow','turquoise','green','red')
$pos = 0
$stageOptions = foreach ($v in $want.Keys) {
    $opt = [ordered]@{}
    $existing = $stage.options | Where-Object value -eq $v
    if ($existing) { $opt.id = $existing.id }
    $opt.label = $want[$v]; $opt.value = $v; $opt.color = $colors[$pos]; $opt.position = $pos
    $opt; $pos++
}
$null = Invoke-Twenty PATCH "/rest/metadata/fields/$($stage.id)" ([ordered]@{ options = @($stageOptions) })
Write-Output "  ~ bosqichlar yangilandi (8 ta)"

# Mavjud maydonlarni qayta nomlash
$rename = [ordered]@{ amount = 'Umumiy summa'; closeDate = 'Topshirish sanasi'; owner = "Mas'ul xodim"; pointOfContact = 'Mijoz'; company = 'Tashkilot'; name = 'Buyurtma nomi' }
foreach ($n in $rename.Keys) {
    $f = $o.fields | Where-Object name -eq $n
    if (-not $f) { continue }
    try { $null = Invoke-Twenty PATCH "/rest/metadata/fields/$($f.id)" ([ordered]@{ label = $rename[$n] }); Write-Output "  ~ $n -> $($rename[$n])" }
    catch { Write-Output "  ! $n nomini o'zgartirib bo'lmadi: $_" }
}

$uzs = [ordered]@{ amountMicros = $null; currencyCode = "'UZS'" }

Add-TwentyField $o 'xizmatTuri' 'MULTI_SELECT' 'Xizmat turi' 'IconPrinter' -Options (New-SelectOptions @(
    'Kanselyariya=KANSELYARIYA', 'Yillik ish reja=YILLIK_ISH_REJA', 'Pechat=PECHAT', 'Bayram bezagi=BAYRAM_BEZAGI',
    'Laminatsiya=LAMINATSIYA', "O'yinchoqlar=OYINCHOQLAR", 'Boshqa=BOSHQA'))
Add-TwentyField $o 'bayram' 'SELECT' 'Bayram' 'IconConfetti' -Options (New-SelectOptions @(
    'Yangi yil=YANGI_YIL', '8-mart=MART_8', "Navro'z=NAVROZ", '1-iyun=IYUN_1', '9-may=MAY_9', 'Bitiruv=BITIRUV',
    '1-sentabr=SENTABR_1', 'Mustaqillik=MUSTAQILLIK', "O'qituvchilar kuni=OQITUVCHILAR", 'Boshqa=BOSHQA'))
Add-TwentyField $o 'zaklat' 'CURRENCY' 'Zaklat summasi' 'IconCoin' -DefaultValue $uzs
Add-TwentyField $o 'tolangan' 'CURRENCY' "To'langan jami" 'IconCash' -DefaultValue $uzs
Add-TwentyField $o 'qoldiq' 'CURRENCY' 'Qoldiq' 'IconReceipt' -DefaultValue $uzs
Add-TwentyField $o 'tolovUsuli' 'SELECT' "To'lov usuli" 'IconCreditCard' -Options (New-SelectOptions @(
    'Naqd=NAQD', 'Click=CLICK', 'Payme=PAYME', "Karta o'tkazma=KARTA", "Bank o'tkazma=BANK"))
Add-TwentyField $o 'bekorSababi' 'TEXT' 'Bekor qilish sababi' 'IconBan'
Add-TwentyField $o 'izoh' 'TEXT' 'Izoh' 'IconNotes'

