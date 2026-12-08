# 启动安妮 ANNIE 桌面端（自动安装依赖并拉起后端）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location "$root\desktop"

# 清除会令 Electron 退化为 Node 的干扰变量（若存在）
if (Test-Path Env:ELECTRON_RUN_AS_NODE) { Remove-Item Env:ELECTRON_RUN_AS_NODE }

# 干净启动（如桌面快捷方式）时为用户解析可用 Python：环境变量 → config.json → 常见安装位 → PATH
if (-not $env:PERSONAL_AGENT_PYTHON) {
    $cfgPath = "$root\desktop\config.json"
    $candidates = @()
    if (Test-Path $cfgPath) {
        try {
            $cfg = Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($cfg.pythonPath) { $candidates += $cfg.pythonPath }
        } catch { }
    }
    $candidates += @("$env:USERPROFILE\anaconda3\python.exe", 'G:\anaconda3\python.exe', 'python')
    foreach ($c in $candidates) {
        try {
            & $c -c "import fastapi, uvicorn, openai, langgraph" 2>$null
            if ($LASTEXITCODE -eq 0) { $env:PERSONAL_AGENT_PYTHON = $c; break }
        } catch { }
    }
}

if (-not (Test-Path "$root\desktop\node_modules\electron")) {
    Write-Host '首次运行：安装 Electron 依赖（使用 npmmirror 镜像）...'
    $env:ELECTRON_MIRROR = 'https://npmmirror.com/mirrors/electron/'
    npm install --registry=https://registry.npmmirror.com
    if ($LASTEXITCODE -ne 0) { Write-Error 'npm install 失败'; exit 1 }
}
npm start
