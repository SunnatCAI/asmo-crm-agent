. (Join-Path $PSScriptRoot 'twenty-lib.ps1')

Write-Output "Kirim-Chiqim (yangi obyekt):"
$objs = Get-TwentyObjects
$k = $objs | Where-Object nameSingular -eq 'kirimChiqim'
if (-not $k) {
    $null = Invoke-Twenty POST '/rest/metadata/objects' ([ordered]@{
        nameSingular = 'kirimChiqim'; namePlural = 'kirimChiqimlar'
        labelSingular = 'Kirim-Chiqim'; labelPlural = 'Kirim-Chiqim'
        description = "Kassaga kirgan va chiqqan pullar"; icon = 'IconReportMoney' })
    Write-Output "  + obyekt yaratildi"
    $k = Get-TwentyObject 'kirimChiqim'
} else { Write-Output "  = obyekt allaqachon bor" }

$nameField = $k.fields | Where-Object name -eq 'name'
if ($nameField -and $nameField.label -ne 'Nomi') {
    $null = Invoke-Twenty PATCH "/rest/metadata/fields/$($nameField.id)" ([ordered]@{ label = 'Nomi' }); Write-Output "  ~ name -> Nomi"
}

$uzs = [ordered]@{ amountMicros = $null; currencyCode = "'UZS'" }
Add-TwentyField $k 'turi' 'SELECT' 'Turi' 'IconArrowsDiff' -Options (New-SelectOptions @('Kirim=KIRIM', 'Chiqim=CHIQIM') -Colors @('green', 'red'))
Add-TwentyField $k 'summa' 'CURRENCY' 'Summa' 'IconCash' -DefaultValue $uzs
Add-TwentyField $k 'kategoriya' 'SELECT' 'Kategoriya' 'IconCategory' -Options (New-SelectOptions @(
    'Sotuv=SOTUV', 'Zaklat=ZAKLAT', "Qoldiq to'lov=QOLDIQ_TOLOV",
    'Fotobumaga=FOTOBUMAGA', 'Laminatsiya plyonka=LAMINATSIYA', 'Kraska / toner=KRASKA',
    'Kanselyariya tovar=KANSELYARIYA_TOVAR', "O'yinchoq tovar=OYINCHOQ_TOVAR",
    'Ijara=IJARA', 'Ish haqi=ISH_HAQI', 'Kommunal=KOMMUNAL', 'Boshqa=BOSHQA'))
Add-TwentyField $k 'sana' 'DATE' 'Sana' 'IconCalendar'
Add-TwentyField $k 'tolovUsuli' 'SELECT' "To'lov usuli" 'IconCreditCard' -Options (New-SelectOptions @(
    'Naqd=NAQD', 'Click=CLICK', 'Payme=PAYME', "Karta o'tkazma=KARTA", "Bank o'tkazma=BANK"))
Add-TwentyField $k 'izoh' 'TEXT' 'Izoh' 'IconNotes'

$opp = Get-TwentyObject 'opportunity'
Add-TwentyField $k 'buyurtma' 'RELATION' 'Buyurtma' 'IconShoppingCart' -Extra @{
    relationCreationPayload = [ordered]@{ type = 'MANY_TO_ONE'; targetObjectMetadataId = $opp.id; targetFieldLabel = "To'lovlar"; targetFieldIcon = 'IconReportMoney' } }

# Buyurtma summasining standart valyutasi: UZS
$amount = $opp.fields | Where-Object name -eq 'amount'
try { $null = Invoke-Twenty PATCH "/rest/metadata/fields/$($amount.id)" ([ordered]@{ defaultValue = $uzs }); Write-Output "  ~ Umumiy summa valyutasi: UZS" }
catch { Write-Output "  ! Umumiy summa valyutasini o'zgartirib bo'lmadi: $_" }
