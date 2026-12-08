# 启动 Continuum 本地后端（读取 .env，自动选择可用 Python）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (Test-Path "$root\.env") {
    Get-Content "$root\.env" -Encoding utf8 | ForEach-Object {
        if ($_ -match '^\s*#') { return }
        if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
            [Environment]::SetEnvironmentVariable($matches[1], $matches[2].Trim(), 'Process')
        }
    }
}

$candidates = @()
if ($env:PERSONAL_AGENT_PYTHON) { $candidates += $env:PERSONAL_AGENT_PYTHON }
$candidates += @("$env:USERPROFILE\anaconda3\python.exe", 'G:\anaconda3\python.exe', 'python')

$python = $null
foreach ($c in $candidates) {
    try {
        & $c -c "import fastapi, uvicorn, openai, langgraph" 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $c; break }
    } catch { }
}
if (-not $python) {
    Write-Error "未找到安装了依赖的 Python。请安装 requirements.txt 或设置 PERSONAL_AGENT_PYTHON。"
    exit 1
}
Write-Host "使用 Python：$python"
& $python -m backend
