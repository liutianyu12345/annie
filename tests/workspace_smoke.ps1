# Run with pwsh -File tests/workspace_smoke.ps1. No real projects or model required.
param([string]$Browser = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root ".pytest_cache\workspace-renderer"
$dir = Join-Path $out "renderer"
New-Item -Path $dir -ItemType Directory -Force | Out-Null
Copy-Item -Path "$root\desktop\renderer\*" -Destination $dir -Recurse -Force
Copy-Item -LiteralPath "$PSScriptRoot\workspace_fixture.js" -Destination $dir -Force
$index = Join-Path $dir "index.html"
$html = Get-Content -LiteralPath $index -Raw -Encoding utf8
$html.Replace('<script src="app.js">','<script src="workspace_fixture.js"></script><script src="app.js">') |
    Set-Content -LiteralPath $index -Encoding utf8
$url = ([System.Uri]::new($index)).AbsoluteUri
$views = [ordered]@{ start="1280,840"; dark="760,680"; search="1000,680"; onboard="900,690"; welcome="1280,840"; fresh="1000,680"; flow="1280,840"; tasks="760,680"; reports="1280,860"; settings="1000,680"; graph="1440,900"; "graph-compact"="760,680"; connection="1000,680"; attachments="1000,680" }
$views += [ordered]@{desk="1280,840";reading="1280,840";drawer="1000,680";palette="1280,840";rail="1180,810";phone="760,680";zoom="1180,780";classic="1000,680"}
$views += [ordered]@{ "long-chat"="1440,900"; draft="1000,680";"chat-review"="1280,860";meter="1000,680";edge859="859,680";edge860="860,680";edge1179="1179,780";edge1180="1180,780";small="760,680";large="760,680" }
$views += [ordered]@{ 'proof-chat'='1515,876'; 'proof-reading'='1280,771'; 'proof-panel'='1280,740'; 'config-empty'='1000,680'; 'config-vendors'='1050,720'; 'config-edit'='1320,890'; 'config-behavior'='1000,680'; 'config-narrow'='760,680'; 'proof-config'='1280,840'; 'proof-form'='1280,840' }
foreach ($color in @('violet','teal','blue')) {
    $views[$color]="1280,860"
    $views["$color-dark"]="1280,860"
}
$cases = if ($env:ANNIE_SMOKE_CASES) { $env:ANNIE_SMOKE_CASES.Split(',') } else { $views.Keys }
foreach ($view in $cases) {
    if (-not $views.Contains($view)) { throw "unknown scenario: $view" }
    $options = @('--headless=new','--disable-gpu','--no-first-run','--disable-background-networking',
        ('"--user-data-dir=' + $out + '\profile"'), "--window-size=$($views[$view])",
        '--virtual-time-budget=6500', '--dump-dom', ('"--screenshot=' + $out + '\' + $view + '.png"'), "$url#$view")
    $proc = Start-Process -FilePath $Browser -ArgumentList $options -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$out\dom.log" -RedirectStandardError "$out\browser.log"
    if (-not $proc.WaitForExit(25000)) { $proc.Kill(); throw "$view timed out" }
    $dom = Get-Content -LiteralPath "$out\dom.log" -Raw -Encoding utf8
    if ($proc.ExitCode -ne 0 -or $dom -notmatch 'data-check="passed"') {
        if ($dom -match 'data-check="([^"]+)"') { Write-Output $Matches[1] }
        throw "$view failed. See $out\browser.log and dom.log"
    }
    Write-Output "$view $($views[$view]) OK"
}
