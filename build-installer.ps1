# 构建 Windows NSIS 安装包（内置后端 exe）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location "$root\desktop"

if (-not (Test-Path "$root\dist-backend\continuum-backend\continuum-backend.exe")) {
    Write-Host '先构建后端 exe...'
    & "$root\build-backend.ps1"
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

$env:ELECTRON_MIRROR = 'https://npmmirror.com/mirrors/electron/'
$env:ELECTRON_BUILDER_BINARIES_MIRROR = 'https://npmmirror.com/mirrors/electron-builder-binaries/'
if (-not (Test-Path "$root\desktop\node_modules\electron-builder")) {
    npm install --registry=https://registry.npmmirror.com
}

# Windows 无符号链接权限时 electron-builder 的 winCodeSign 解压会失败；
# 故 build 配置 signAndEditExecutable=false，改在此处用缓存中的 rcedit 预写入图标/版本。
$rcedit = Get-ChildItem "$env:LOCALAPPDATA\electron-builder\Cache\winCodeSign" -Recurse -Filter 'rcedit-x64.exe' -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if ($rcedit) {
    & $rcedit "$root\desktop\node_modules\electron\dist\electron.exe" `
        --set-icon "$root\desktop\build\icon.ico" `
        --set-version-string ProductName '安妮 ANNIE' `
        --set-version-string FileDescription '安妮 ANNIE 本地个人 Agent 助手' `
        --set-version-string CompanyName 'liutianyu12345' `
        --set-file-version 0.2.6.0 --set-product-version 0.2.6.0
    Write-Host "rcedit 预写入完成: $rcedit"
} else {
    Write-Warning '未找到缓存 rcedit；安装包图标仍由 NSIS 编译期写入，应用 exe 图标将为默认'
}
npm run dist
if ($LASTEXITCODE -ne 0) { Write-Error 'electron-builder 失败'; exit 1 }
Write-Host "安装包：$root\desktop\release\ANNIE-Setup-0.2.6.exe"
