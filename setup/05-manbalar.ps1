. (Join-Path $PSScriptRoot 'twenty-lib.ps1')
# Mijoz "Manba" ro'yxatiga Facebook va Threads qo'shadi (bor variantlar o'zgarmaydi)

$p = Get-TwentyObject 'person'
$f = $p.fields | Where-Object name -eq 'manba'
$opts = @($f.options | ForEach-Object { [ordered]@{ id = $_.id; label = $_.label; value = $_.value; color = $_.color; position = $_.position } })
$add = @(@{ label = 'Facebook'; value = 'FACEBOOK'; color = 'blue' }, @{ label = 'Threads'; value = 'THREADS'; color = 'gray' })
$changed = $false
foreach ($a in $add) {
    if ($opts.value -notcontains $a.value) {
        $opts += [ordered]@{ label = $a.label; value = $a.value; color = $a.color; position = $opts.Count }
        $changed = $true
        Write-Output "  + Manba: $($a.label)"
    }
}
if ($changed) { $null = Invoke-Twenty PATCH "/rest/metadata/fields/$($f.id)" ([ordered]@{ options = $opts }) }
else { Write-Output "  = Manba variantlari allaqachon bor" }
