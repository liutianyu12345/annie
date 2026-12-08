# 构建自包含后端 exe（PyInstaller onedir，供安装包内置）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = $env:PERSONAL_AGENT_PYTHON
if (-not $python) {
    foreach ($c in @("$env:USERPROFILE\anaconda3\python.exe", 'G:\anaconda3\python.exe', 'python')) {
        try {
            & $c -c "import fastapi, uvicorn, openai, langgraph, PyInstaller" 2>$null
            if ($LASTEXITCODE -eq 0) { $python = $c; break }
        } catch { }
    }
}
if (-not $python) { Write-Error '未找到含依赖与 PyInstaller 的 Python'; exit 1 }

# 排除 Anaconda 中被误收集的无关重型包（本项目仅需 fastapi/uvicorn/openai/langgraph/pydantic）
$excludes = @(
    'torch', 'torchvision', 'torchaudio', 'tensorflow', 'keras', 'scipy', 'sklearn',
    'pandas', 'numpy', 'matplotlib', 'seaborn', 'cv2', 'PIL', 'pygame',
    'PyQt5', 'PyQt6', 'panel', 'bokeh', 'botocore', 'nltk', 'notebook', 'IPython',
    'ipykernel', 'jupyter', 'imageio', 'imageio_ffmpeg', 'onnxruntime', 'llvmlite',
    'numba', 'sympy', 'h5py', 'tables', 'pytest', 'sphinx', 'dask', 'distributed',
    'langchain_community', 'langchain_chroma', 'langchain_ollama', 'langchain_openai'
)
$excludeArgs = @()
foreach ($m in $excludes) { $excludeArgs += @('--exclude-module', $m) }

$ErrorActionPreference = 'Continue'
& $python -m PyInstaller --noconfirm --name continuum-backend --onedir --noconsole `
    --distpath dist-backend --workpath build-pyinstaller --specpath build-pyinstaller `
    backend_exe.py --add-data "$root\skills;skills" `
    --hidden-import uvicorn.logging --hidden-import uvicorn.loops --hidden-import uvicorn.loops.auto `
    --hidden-import uvicorn.protocols --hidden-import uvicorn.protocols.http `
    --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.http.h11_impl `
    --hidden-import uvicorn.protocols.websockets --hidden-import uvicorn.protocols.websockets.auto `
    --hidden-import uvicorn.lifespan --hidden-import uvicorn.lifespan.on --hidden-import uvicorn.lifespan.auto `
    @excludeArgs
$ErrorActionPreference = 'Stop'
if ($LASTEXITCODE -ne 0) { Write-Error 'PyInstaller 构建失败'; exit 1 }
$exe = "$root\dist-backend\continuum-backend\continuum-backend.exe"
Write-Host "后端 exe：$exe"
Write-Host ("大小：" + [math]::Round((Get-ChildItem (Split-Path $exe) -Recurse -File | Measure-Object Length -Sum).Sum/1MB,1) + " MB")
