param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8501
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pelPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pelPython)) {
    throw '未找到项目 Python 环境，请先按 README.md 创建 .venv 并安装 requirements.txt。'
}

Write-Host "PEL 数据平台：http://127.0.0.1:$Port"
Write-Host '停止服务请按 Ctrl+C。'
& $pelPython -m streamlit run (Join-Path $PSScriptRoot 'app.py') --server.address 127.0.0.1 --server.port $Port --server.headless true
exit $LASTEXITCODE
