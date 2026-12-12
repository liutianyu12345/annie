# 构建 Windows NSIS 安装包（内置后端 exe）
param([switch]$ReuseBackend, [ValidateSet("NSIS","MSI")][string]$Format = "NSIS")
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location "$root\desktop"
$version = (Get-Content -LiteralPath "$root\desktop\package.json" -Raw | ConvertFrom-Json).version

if (-not $ReuseBackend -or -not (Test-Path "$root\dist-backend\continuum-backend\continuum-backend.exe")) {
    Write-Host '先构建后端 exe...'
    & "$root\build-backend.ps1"
    if ($LASTEXITCODE -ne 0) { exit 1 }
    Set-Location "$root\desktop"
}

$env:ELECTRON_MIRROR = 'https://npmmirror.com/mirrors/electron/'
$env:ELECTRON_BUILDER_BINARIES_MIRROR = 'https://npmmirror.com/mirrors/electron-builder-binaries/'
if (-not (Test-Path "$root\desktop\node_modules\electron-builder")) {
    npm install --registry=https://registry.npmmirror.com
}

# Windows 无符号链接权限时 electron-builder 的 winCodeSign 解压会失败；
# 故 build 配置 signAndEditExecutable=false，改在此处用缓存中的 rcedit 预写入图标/版本。
$cache = if ($env:ELECTRON_BUILDER_CACHE) { $env:ELECTRON_BUILDER_CACHE } else { "$env:LOCALAPPDATA\electron-builder\Cache" }
$rcedit = Get-ChildItem "$cache\winCodeSign" -Recurse -Filter 'rcedit-x64.exe' -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if ($rcedit) {
    & $rcedit "$root\desktop\node_modules\electron\dist\electron.exe" `
        --set-icon "$root\desktop\build\icon.ico" `
        --set-version-string ProductName '安妮 ANNIE' `
        --set-version-string FileDescription '安妮 ANNIE 本地个人 Agent 助手' `
        --set-version-string CompanyName 'liutianyu12345' `
        --set-file-version "$version.0" --set-product-version "$version.0"
    if ($LASTEXITCODE -ne 0) { throw "rcedit 失败（退出码 $LASTEXITCODE）" }
    Write-Host "rcedit 预写入完成: $rcedit"
} else {
    Write-Warning '未找到缓存 rcedit；安装包图标仍由 NSIS 编译期写入，应用 exe 图标将为默认'
}
# 使用当前已安装的 Electron 分发目录，保留上面预写入的图标与版本。
if ($Format -eq 'MSI') {
    & "$root\desktop\node_modules\.bin\electron-builder.cmd" --win --x64 --dir --config.electronDist=node_modules/electron/dist --publish never
    if ($LASTEXITCODE -ne 0) { throw 'Electron 目录构建失败' }
    $msiPython = $env:ANNIE_MSI_PYTHON
    if (-not $msiPython) {
        foreach ($candidate in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
                                  "$env:USERPROFILE\AppData\Local\Programs\Python\Python312\python.exe",
                                  'python')) {
            try {
                & $candidate -c "import msilib; assert msilib.AMD64" 2>$null
                if ($LASTEXITCODE -eq 0) { $msiPython = $candidate; break }
            } catch { }
        }
    }
    if (-not $msiPython) { throw 'MSI 构建需要 Windows x64 Python 3.12（含 msilib），可设置 ANNIE_MSI_PYTHON。' }
    & $msiPython "$root\build-msi.py"
    if ($LASTEXITCODE -ne 0) { throw 'MSI 构建失败' }
    Write-Host "安装包：$root\desktop\release\ANNIE-Setup-$version.msi"
    return
}
npm run dist -- --config.electronDist=node_modules/electron/dist --publish never
if ($LASTEXITCODE -ne 0) { Write-Error 'electron-builder 失败'; exit 1 }
Write-Host "安装包：$root\desktop\release\ANNIE-Setup-$version.exe"
