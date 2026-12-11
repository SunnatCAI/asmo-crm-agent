. (Join-Path $PSScriptRoot 'twenty-lib.ps1')

Write-Output "Mijozlar (person):"
$p = Get-TwentyObject 'person'
Add-TwentyField $p 'telegram' 'TEXT' 'Telegram' 'IconBrandTelegram'
Add-TwentyField $p 'instagram' 'TEXT' 'Instagram' 'IconBrandInstagram'
Add-TwentyField $p 'manba' 'SELECT' 'Manba' 'IconArrowsJoin' -Options (New-SelectOptions @(
    'Telegram=TELEGRAM', 'Instagram=INSTAGRAM', "Qo'ng'iroq=QONGIROQ", 'Tanishlar=TANISHLAR', "Do'konga kelgan=DOKON", 'Boshqa=BOSHQA'))
Add-TwentyField $p 'mijozTuri' 'SELECT' 'Mijoz turi' 'IconUserCircle' -Options (New-SelectOptions @(
    "Bog'cha=BOGCHA", 'Maktab=MAKTAB', 'Shaxsiy=SHAXSIY', 'Tashkilot=TASHKILOT'))
Add-TwentyField $p 'izoh' 'TEXT' 'Izoh' 'IconNotes'
Add-TwentyField $p 'manzil' 'TEXT' 'Manzil' 'IconMapPin'

Write-Output "Tashkilotlar (company):"
$c = Get-TwentyObject 'company'
Add-TwentyField $c 'tashkilotTuri' 'SELECT' 'Tashkilot turi' 'IconBuildingCommunity' -Options (New-SelectOptions @(
    "Davlat bog'cha=DAVLAT_BOGCHA", "Xususiy bog'cha=XUSUSIY_BOGCHA", 'Maktab=MAKTAB', 'Boshqa=BOSHQA'))
Add-TwentyField $c 'tuman' 'TEXT' 'Tuman' 'IconMapPin'
Add-TwentyField $c 'telefon' 'PHONES' 'Telefon' 'IconPhone'
