# Twenty metadata API uchun yordamchi funksiyalar (kalit agent\.env dan o'qiladi)
$ErrorActionPreference = 'Stop'
$script:EnvPath = Join-Path $PSScriptRoot '..\.env'
$script:Cfg = @{}
Get-Content $script:EnvPath | Where-Object { $_ -match '^\s*([A-Z_]+)=(.*)$' } | ForEach-Object {
    $null = $_ -match '^\s*([A-Z_]+)=(.*)$'; $script:Cfg[$Matches[1]] = $Matches[2].Trim()
}
$script:Base = if ($script:Cfg['TWENTY_URL']) { $script:Cfg['TWENTY_URL'] } else { 'http://localhost:3000' }
$script:Headers = @{ Authorization = "Bearer $($script:Cfg['TWENTY_API_KEY'])" }

function Invoke-Twenty {
    param([string]$Method, [string]$Path, $Body)
    $params = @{ Method = $Method; Uri = "$script:Base$Path"; Headers = $script:Headers; ContentType = 'application/json; charset=utf-8' }
    if ($null -ne $Body) { $params.Body = [System.Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Depth 20 -Compress)) }
    for ($try = 1; ; $try++) {
        try { return Invoke-RestMethod @params }
        catch {
            $msg = $_.ErrorDetails.Message; if (-not $msg) { $msg = $_.Exception.Message }
            if ($msg -match 'deferred schema operation' -and $try -lt 30) { Start-Sleep -Seconds 3; continue }
            throw "Twenty API $Method $Path xato: $msg"
        }
    }
}

function Get-TwentyObjects { (Invoke-Twenty GET '/rest/metadata/objects?limit=200').data }

function Get-TwentyObject([string]$Name) {
    $o = Get-TwentyObjects | Where-Object { $_.nameSingular -eq $Name }
    if (-not $o) { throw "Obyekt topilmadi: $Name" }; $o
}

function New-SelectOptions([string[]]$Labels, [string[]]$Colors) {
    $palette = 'blue','green','orange','purple','red','turquoise','yellow','pink','sky','gray'
    $i = 0
    foreach ($l in $Labels) {
        $parts = $l -split '=', 2
        $label = $parts[0]; $value = if ($parts.Count -gt 1) { $parts[1] } else { ($label.ToUpper() -replace "[^A-Z0-9]+", '_').Trim('_') }
        $color = if ($Colors -and $i -lt $Colors.Count) { $Colors[$i] } else { $palette[$i % $palette.Count] }
        [ordered]@{ label = $label; value = $value; color = $color; position = $i }
        $i++
    }
}

# Maydon yo'q bo'lsa yaratadi (idempotent)
function Add-TwentyField {
    param($Object, [string]$Name, [string]$Type, [string]$Label, [string]$Icon = 'IconTag', $Options, $DefaultValue, $Extra)
    if ($Object.fields | Where-Object { $_.name -eq $Name }) { Write-Output "  = $($Object.nameSingular).$Name allaqachon bor"; return }
    $body = [ordered]@{ objectMetadataId = $Object.id; type = $Type; name = $Name; label = $Label; icon = $Icon }
    if ($Options) { $body.options = @($Options) }
    if ($null -ne $DefaultValue) { $body.defaultValue = $DefaultValue }
    if ($Extra) { foreach ($k in $Extra.Keys) { $body[$k] = $Extra[$k] } }
    $null = Invoke-Twenty POST '/rest/metadata/fields' $body
    Write-Output "  + $($Object.nameSingular).$Name yaratildi"
}
