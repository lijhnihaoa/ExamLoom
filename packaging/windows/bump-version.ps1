# PaperSplitter 一键改版本号
# 用法（仓库任意位置）： powershell -ExecutionPolicy Bypass -File packaging\windows\bump-version.ps1 1.1.4
# 同步源码、健康检查、前端和 Windows 安装器的版本号。
param(
  [Parameter(Mandatory = $true)]
  [string]$Version
)
$ErrorActionPreference = "Stop"

if ($Version -notmatch '^\d+\.\d+\.\d+$') {
  throw "版本号格式应为 x.y.z，例如 1.1.4（收到：$Version）"
}
$Repo = (Resolve-Path "$PSScriptRoot\..\..").Path

# 就地替换单个文件里的版本号；保留其原有编码（有无 UTF-8 BOM）与行尾。
# $count = 0 表示全局替换（用于精确到只会命中目标的模式）。
function Set-Version {
  param([string]$Rel, [string]$Pattern, [string]$Replacement, [int]$Count = 0)

  $path = Join-Path $Repo $Rel
  if (-not (Test-Path -LiteralPath $path)) { throw "找不到文件：$Rel" }

  $bytes = [System.IO.File]::ReadAllBytes($path)
  $hasBom = $bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF
  $text = [System.IO.File]::ReadAllText($path)

  $rx = [regex]$Pattern
  $new = $rx.Replace($text, $Replacement, $(if ($Count -le 0) { [int]::MaxValue } else { $Count }))
  if ($new -eq $text) {
    throw "未在 $Rel 命中版本号，模式可能失效：$Pattern"
  }

  $enc = New-Object System.Text.UTF8Encoding($hasBom)
  [System.IO.File]::WriteAllText($path, $new, $enc)
  Write-Host "  ✓ $Rel" -ForegroundColor DarkGray
}

Write-Host "== 同步版本号 -> $Version ==" -ForegroundColor Cyan

# 1) 后端 pyproject.toml：[project] 段行首的 version（依赖写的是 name>=x，不会被误伤）
Set-Version "backend\pyproject.toml" '(?m)^version = "[\d.]+"' ('version = "' + $Version + '"') 1

# /api/health 报告的版本（含冻结安装包）
Set-Version "backend\paper_splitter\__init__.py" '__version__ = "[\d.]+"' ('__version__ = "' + $Version + '"') 1

# 2) 前端 package.json：顶层 version
Set-Version "frontend\package.json" '"version": "[\d.]+"' ('"version": "' + $Version + '"') 1

# 3) 前端 package-lock.json：仅 name 为 frontend 的两处 version（不碰 function-bind 等依赖）
Set-Version "frontend\package-lock.json" '("name":\s*"frontend",\s*"version":\s*")[\d.]+(")' ('${1}' + $Version + '${2}') 0

# 4) Inno Setup 脚本：AppVersion 宏
Set-Version "packaging\windows\installer.iss" '#define AppVersion "[\d.]+"' ('#define AppVersion "' + $Version + '"') 1

Write-Host "== 完成。下一步：powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1 ==" -ForegroundColor Green
