# 从源码或离线构建包运行。工具和依赖统一从 DepsDir 读取。
param(
  [string]$DepsDir = (Join-Path $PSScriptRoot '..\..\..\deps'),
  [string]$OutputDir = (Join-Path $PSScriptRoot 'Output')
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $DepsDir 'python\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
  throw "缺少离线 Python。请解压完整构建包，或用 -DepsDir 指定准备好的依赖目录。"
}
& $python -I -B (Join-Path $PSScriptRoot 'offline\build.py') --deps $DepsDir --output $OutputDir
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
