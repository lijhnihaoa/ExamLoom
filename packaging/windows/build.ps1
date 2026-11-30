# PaperSplitter Windows 一键构建
# 构建环境见 CONTRIBUTING.md 的「构建 Windows 安装包」。从仓库根目录运行此脚本。
param([string]$OutputDir = (Join-Path $PSScriptRoot "Output"))
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path "$PSScriptRoot\..\..").Path
$Backend = Join-Path $Repo "backend"
$Frontend = Join-Path $Repo "frontend"
$LibreOfficeDir = Join-Path $PSScriptRoot "vendor\libreoffice"
$OutputDir = [System.IO.Path]::GetFullPath($OutputDir)
$AppVersion = (Get-Content -Raw (Join-Path $Frontend "package.json") | ConvertFrom-Json).version
$Artifact = Join-Path $OutputDir "PaperSplitter-Setup-v$AppVersion.exe"
$Stage = Join-Path $Backend ("build\windows-" + [guid]::NewGuid().ToString("N"))
$AppDist = Join-Path $Stage "dist\PaperSplitter"
$Notices = Join-Path $Stage "notices"

Write-Host "== 0/4 前置检查 ==" -ForegroundColor Cyan
if (Test-Path -LiteralPath $Artifact) {
  throw "已有同名安装包：$Artifact。请用 -OutputDir 指定新的输出目录。"
}
if (-not (Test-Path -LiteralPath (Join-Path $LibreOfficeDir "program\soffice.exe"))) {
  throw "缺少捆绑 LibreOffice：请把完整发行目录放到 packaging\windows\vendor\libreoffice\（需含 program\soffice.exe）。详见 CONTRIBUTING.md。"
}

Write-Host "== 1/4 构建前端 ==" -ForegroundColor Cyan
Push-Location -LiteralPath $Frontend
try {
  npm ci
  if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
  npm run build
  if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
} finally { Pop-Location }

Write-Host "== 2/4 PyInstaller 冻结后端 ==" -ForegroundColor Cyan
Push-Location -LiteralPath $Backend
try {
  python -m pip install -e .
  if ($LASTEXITCODE -ne 0) { throw "Backend install failed" }
  python -m PyInstaller --workpath "$Stage\work" --distpath "$Stage\dist" "$PSScriptRoot\PaperSplitter.spec"
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
  python "$PSScriptRoot\collect_notices.py" --analysis "$Stage\work\PaperSplitter\Analysis-00.toc" --output "$Notices" --libreoffice "$LibreOfficeDir"
  if ($LASTEXITCODE -ne 0) { throw "License collection failed" }
} finally { Pop-Location }

Write-Host "== 3/4 Inno Setup 打安装包 ==" -ForegroundColor Cyan
function Find-Iscc {
  # 1) 已在 PATH 中
  $cmd = Get-Command iscc -ErrorAction SilentlyContinue
  if ($cmd) { return [string]$cmd.Source }

  # 2) 收集候选路径（按优先级），逐个判断是否存在，返回首个命中
  $candidates = New-Object System.Collections.Generic.List[string]

  # 2a) 卸载注册表里的 InstallLocation（兼容 per-user / per-machine）
  $unKeys = @(
    "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*"
  )
  Get-ItemProperty $unKeys -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -like "Inno Setup*" -and $_.InstallLocation } |
    ForEach-Object { $candidates.Add((Join-Path $_.InstallLocation "ISCC.exe")) }

  # 2b) 常见安装目录（per-machine 与各用户 per-user）
  $roots = @(
    $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA,
    (Join-Path $env:USERPROFILE "AppData\Local")
  ) | Where-Object { $_ }
  foreach ($r in $roots) {
    foreach ($ver in @("Inno Setup 6", "Inno Setup 5")) {
      foreach ($sub in @("$ver", "Programs\$ver")) {
        $candidates.Add((Join-Path $r (Join-Path $sub "ISCC.exe")))
      }
    }
  }

  foreach ($p in $candidates) {
    if (Test-Path -LiteralPath $p) { return [string]$p }
  }

  # 3) 兜底：扫描所有用户的 LocalAppData\Programs
  $hit = Get-ChildItem "C:\Users\*\AppData\Local\Programs\Inno Setup *\ISCC.exe" -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty FullName
  if ($hit) { return [string]$hit }
  return $null
}
$Iscc = Find-Iscc
if (-not $Iscc) {
  throw "未找到 Inno Setup 的 ISCC.exe。请安装 Inno Setup 6（winget install JRSoftware.InnoSetup），或将其目录加入 PATH。"
}
Write-Host "   使用 ISCC: $Iscc" -ForegroundColor DarkGray
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
& $Iscc "/O$OutputDir" "/DAppDist=$AppDist" "/DNoticesDir=$Notices" "/DLibreOfficeDir=$LibreOfficeDir" "$PSScriptRoot\installer.iss"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Artifact)) { throw "Inno Setup failed" }

Write-Host "== 4/4 完成 ==" -ForegroundColor Green
Write-Host $Artifact -ForegroundColor Green
Write-Host "发布前按 THIRD_PARTY_NOTICES.md 核对 $Notices\inventory.json 和对应源码。"
