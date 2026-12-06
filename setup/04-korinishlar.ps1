. (Join-Path $PSScriptRoot 'twenty-lib.ps1')

function Get-Views {
    $all = @(); $cur = $null
    do {
        $p = "/rest/metadata/views?limit=100"; if ($cur) { $p += "&starting_after=$cur" }
        $r = Invoke-Twenty GET $p; $all += $r.data; $cur = $r.pageInfo.endCursor
    } while ($r.pageInfo.hasNextPage)
    $all
}
function Get-View($id) { $v = Invoke-Twenty GET "/rest/metadata/views/$id"; if ($v.data) { $v.data } else { $v } }
function FieldId($obj, $name) { ($obj.fields | Where-Object name -eq $name).id }

function Set-ViewFields($view, $obj, [string[]]$names) {
    # names tartibida ko'rinadigan qiladi, qolganlarini yashiradi
    $v = Get-View $view.id
    $pos = 0
    foreach ($n in $names) {
        $fid = FieldId $obj $n
        $vf = $v.viewFields | Where-Object fieldMetadataId -eq $fid
        if ($vf) { $null = Invoke-Twenty PATCH "/rest/metadata/viewFields/$($vf.id)" ([ordered]@{ isVisible = $true; position = $pos }) }
        else { $null = Invoke-Twenty POST '/rest/metadata/viewFields' ([ordered]@{ viewId = $v.id; fieldMetadataId = $fid; isVisible = $true; position = $pos; size = 150 }) }
        $pos++
    }
    $keepIds = $names | ForEach-Object { FieldId $obj $_ }
    foreach ($vf in $v.viewFields) {
        if ($keepIds -notcontains $vf.fieldMetadataId -and $vf.isVisible) {
            try { $null = Invoke-Twenty PATCH "/rest/metadata/viewFields/$($vf.id)" ([ordered]@{ isVisible = $false; position = $pos++ }) } catch { }
        }
    }
}

function New-ViewIfMissing($obj, [string]$name, [string]$type, [string]$icon, $extra) {
    $existing = Get-Views | Where-Object { $_.objectMetadataId -eq $obj.id -and $_.name -eq $name }
    if ($existing) { Write-Output "  = '$name' bor"; return $existing }
    $body = [ordered]@{ objectMetadataId = $obj.id; name = $name; type = $type; icon = $icon; position = 10 }
    if ($extra) { foreach ($k in $extra.Keys) { $body[$k] = $extra[$k] } }
    $r = Invoke-Twenty POST '/rest/metadata/views' $body
    Write-Output "  + '$name' yaratildi"
    if ($r.data) { $r.data } else { $r }
}

$opp = Get-TwentyObject 'opportunity'
$kc = Get-TwentyObject 'kirimChiqim'
$person = Get-TwentyObject 'person'
$views = Get-Views

Write-Output "Buyurtmalar:"
$kanban = $views | Where-Object { $_.objectMetadataId -eq $opp.id -and $_.type -eq 'KANBAN' } | Select-Object -First 1
$table = $views | Where-Object { $_.objectMetadataId -eq $opp.id -and $_.key -eq 'INDEX' } | Select-Object -First 1
$null = Invoke-Twenty PATCH "/rest/metadata/views/$($kanban.id)" ([ordered]@{ name = 'Voronka'; icon = 'IconLayoutKanban' })
$null = Invoke-Twenty PATCH "/rest/metadata/views/$($table.id)" ([ordered]@{ name = 'Barcha buyurtmalar' })
$order = 'NEW','SCREENING','MEETING','PROPOSAL','TAYYORLANMOQDA','TAYYOR','CUSTOMER','BEKOR'
$kv = Get-View $kanban.id
foreach ($g in $kv.viewGroups) {
    $i = [array]::IndexOf($order, $g.fieldValue)
    if ($i -ge 0) { $null = Invoke-Twenty PATCH "/rest/metadata/viewGroups/$($g.id)" ([ordered]@{ position = $i; isVisible = $true }) }
}
Write-Output "  ~ Voronka: ustunlar tartibi to'g'rilandi"
Set-ViewFields $kanban $opp @('name','pointOfContact','company','bayram','amount','qoldiq','closeDate','owner')
Write-Output "  ~ Voronka kartochkasi: mijoz, tashkilot, bayram, summa, qoldiq, sana, mas'ul"
Set-ViewFields $table $opp @('name','stage','pointOfContact','company','xizmatTuri','bayram','amount','zaklat','tolangan','qoldiq','tolovUsuli','closeDate','owner','izoh','toLovlar','createdBy')
Write-Output "  ~ Jadval ustunlari tartiblandi"

Write-Output "Kirim-Chiqim:"
$kcTable = $views | Where-Object { $_.objectMetadataId -eq $kc.id -and $_.key -eq 'INDEX' } | Select-Object -First 1
$null = Invoke-Twenty PATCH "/rest/metadata/views/$($kcTable.id)" ([ordered]@{ name = 'Barchasi' })
Set-ViewFields $kcTable $kc @('name','turi','summa','kategoriya','sana','tolovUsuli','buyurtma','izoh','createdBy')
$turi = FieldId $kc 'turi'
foreach ($spec in @(@{ n = 'Kirimlar'; v = 'KIRIM'; i = 'IconArrowDownLeft' }, @{ n = 'Chiqimlar'; v = 'CHIQIM'; i = 'IconArrowUpRight' })) {
    $nv = New-ViewIfMissing $kc $spec.n 'TABLE' $spec.i $null
    $nvFull = Get-View $nv.id
    if (-not $nvFull.viewFilters -or $nvFull.viewFilters.Count -eq 0) {
        $null = Invoke-Twenty POST '/rest/metadata/viewFilters' ([ordered]@{ viewId = $nv.id; fieldMetadataId = $turi; operand = 'IS'; value = ('["' + $spec.v + '"]') })
        Write-Output "  + '$($spec.n)' filtri: Turi = $($spec.v)"
    }
    Set-ViewFields $nv $kc @('name','summa','kategoriya','sana','tolovUsuli','buyurtma','izoh','createdBy')
}

Write-Output "Mijozlar:"
$pTable = $views | Where-Object { $_.objectMetadataId -eq $person.id -and $_.key -eq 'INDEX' } | Select-Object -First 1
Set-ViewFields $pTable $person @('name','phones','company','mijozTuri','manba','telegram','instagram','izoh','pointOfContactForOpportunities','createdAt')
Write-Output "  ~ Jadval ustunlari: telefon, tashkilot, turi, manba, Telegram, Instagram"
