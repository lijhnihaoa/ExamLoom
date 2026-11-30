#requires -version 5.1
[CmdletBinding()]
param (
    [Parameter(Mandatory)][string]$DepsDir,
    [string]$DownloadCache = (Join-Path ([IO.Path]::GetTempPath()) 'papermaker-tool-downloads')
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$source = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../frontend')).Path
$deps = (New-Item -ItemType Directory -Force $DepsDir).FullName
$downloads = (New-Item -ItemType Directory -Force $DownloadCache).FullName
$nodeDir = (New-Item -ItemType Directory -Force (Join-Path $deps 'node')).FullName
$innoDir = Join-Path $deps 'inno'
$cache = (New-Item -ItemType Directory -Force (Join-Path $deps 'npm-cache')).FullName
$work = (New-Item -ItemType Directory (Join-Path ([IO.Path]::GetTempPath()) ('pm-js-' + [guid]::NewGuid().ToString('N')))).FullName
$repo = Split-Path -Parent $source

function Get-VerifiedFile([string]$Name, [string]$Uri, [string]$Sha256) {
    $file = Join-Path $downloads $Name
    if ((Test-Path -LiteralPath $file) -and (Get-FileHash -LiteralPath $file).Hash -eq $Sha256) {
        return $file
    }
    $temp = Join-Path $work $Name
    Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $temp
    if ((Get-FileHash -LiteralPath $temp).Hash -ne $Sha256) { throw "Checksum mismatch: $Uri" }
    Copy-Item -LiteralPath $temp -Destination $file -Force
    return $file
}

function Invoke-BundledNpm {
    & (Join-Path $nodeDir 'npm.cmd') @args
    if ($LASTEXITCODE -ne 0) { throw "npm failed ($LASTEXITCODE): $args" }
}

$envKeys = @('PATH','npm_config_cache','npm_config_userconfig','npm_config_globalconfig',
    'npm_config_registry','npm_config_update_notifier','npm_config_logs_max','npm_config_offline',
    'npm_config_os','npm_config_cpu')
$savedEnv = @{}
foreach ($key in $envKeys) { $savedEnv[$key] = [Environment]::GetEnvironmentVariable($key, 'Process') }

try {
    if ($deps -eq $repo -or $deps.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose a dependency directory outside the source checkout.'
    }
    $nodeZip = Get-VerifiedFile 'node-v22.18.0-win-x64.zip' 'https://nodejs.org/dist/v22.18.0/node-v22.18.0-win-x64.zip' 'c95d8a7e1c99e669cc08c9f1176e068c1f50847c37908fcb8c35b62482366511'
    $installer = Get-VerifiedFile 'innosetup-6.4.3.exe' 'https://github.com/jrsoftware/issrc/releases/download/is-6_4_3/innosetup-6.4.3.exe' 'f3c42116542c4cc57263c5ba6c4feabfc49fe771f2f98a79d2f7628b8762723b'
    $translation = Get-VerifiedFile 'ChineseSimplified-6.4.3.isl' 'https://raw.githubusercontent.com/jrsoftware/issrc/is-6_4_3/Files/Languages/Unofficial/ChineseSimplified.isl' 'dceca9fea16ea057a64012ac8744a1eca7dc6ce3187d0c8991accbb539f2d4a0'
    $translationLicense = Get-VerifiedFile 'ChineseSimplified-LICENSE.txt' 'https://raw.githubusercontent.com/kira-96/Inno-Setup-Chinese-Simplified-Translation/cc1fb6b2f11ae430876ea07845679aefe9516093/LICENSE' '02f0dd3b98833040147d01daf91243c24392a33ddced674152220b5216782c6a'
    $cssSource = Get-VerifiedFile 'lightningcss-1.32.0.tar.gz' 'https://codeload.github.com/parcel-bundler/lightningcss/tar.gz/7f8a861bdee476fe90c89a8badeb3fd33a99c51a' 'b9451f8a7bb1a9cf0cd905af3a23db2e963a6c3171a9272633e5fd03f2842198'

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($nodeZip, $work)
    & robocopy (Join-Path $work 'node-v22.18.0-win-x64') $nodeDir /E /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Could not copy Node.js ($LASTEXITCODE)" }
    $installArgs = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/CURRENTUSER',
        '/NOICONS','/PORTABLE=1',('/DIR="{0}"' -f $innoDir))
    $setup = Start-Process -FilePath $installer -ArgumentList $installArgs -Wait -PassThru -WindowStyle Hidden
    if ($setup.ExitCode -ne 0) { throw "Inno portable extraction failed ($($setup.ExitCode))" }
    Copy-Item -LiteralPath $translation -Destination (Join-Path $innoDir 'Languages/ChineseSimplified.isl') -Force
    Copy-Item -LiteralPath $translationLicense -Destination (Join-Path $innoDir 'Languages/ChineseSimplified-LICENSE.txt') -Force

    $env:PATH = "$nodeDir;$env:PATH"
    $env:npm_config_cpu = 'x64'
    $env:npm_config_os = 'win32'
    $env:npm_config_cache = $cache
    $env:npm_config_userconfig = Join-Path $work 'user.npmrc'
    $env:npm_config_globalconfig = Join-Path $work 'global.npmrc'
    $env:npm_config_registry = 'https://registry.npmjs.org/'
    $env:npm_config_update_notifier = 'false'
    $env:npm_config_logs_max = '0'
    $env:npm_config_offline = 'false'
    $installFlags = @('--ignore-scripts','--include=dev','--include=optional','--no-audit','--no-fund')
    $warm = (New-Item -ItemType Directory (Join-Path $work 'warm')).FullName
    Copy-Item -LiteralPath (Join-Path $source 'package-lock.json'),(Join-Path $source 'package.json') -Destination $warm
    Push-Location -LiteralPath $warm
    try { Invoke-BundledNpm ci --prefer-offline @installFlags } finally { Pop-Location }

    # Copy frontend inputs only. A second, clean install proves the kit supplies the native binaries.
    $clean = (New-Item -ItemType Directory (Join-Path $work 'frontend')).FullName
    foreach ($name in @('package.json','package-lock.json','index.html','vite.config.ts',
        'tsconfig.json','tsconfig.app.json','tsconfig.node.json','public','src')) {
        Copy-Item -LiteralPath (Join-Path $source $name) -Destination $clean -Recurse
    }
    $env:npm_config_offline = 'true'
    Push-Location -LiteralPath $clean
    try {
        Invoke-BundledNpm ci --offline @installFlags
        & (Join-Path $nodeDir 'node.exe') -e "require('@rolldown/binding-win32-x64-msvc'); require('lightningcss-win32-x64-msvc');"
        if ($LASTEXITCODE -ne 0) { throw 'The Windows x64 native bindings are not available.' }
        Invoke-BundledNpm run build
        if (-not (Test-Path -LiteralPath 'dist/index.html')) { throw 'Missing frontend output.' }
        & (Join-Path $nodeDir 'node.exe') (Join-Path $PSScriptRoot 'npm-inventory.cjs') $clean $cache
        if ($LASTEXITCODE -ne 0) { throw 'Could not write the npm inventory.' }
    } finally { Pop-Location }

    $cssDir = (New-Item -ItemType Directory -Force (Join-Path $cache 'sources')).FullName
    Copy-Item -LiteralPath $cssSource -Destination $cssDir -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'node-inno.md') -Destination (Join-Path $deps 'NODE-INNO.md') -Force

    $smoke = Join-Path $work 'smoke.iss'
    @'
[Setup]
AppName=PaperMaker Compiler Check
AppVersion=1
DefaultDirName={tmp}\PaperMakerCompilerCheck
PrivilegesRequired=lowest
Uninstallable=no
OutputDir=.
OutputBaseFilename=smoke
[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
'@ | Set-Content -LiteralPath $smoke -Encoding ASCII
    & (Join-Path $innoDir 'ISCC.exe') /Q $smoke
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $work 'smoke.exe'))) {
        throw 'The portable compiler could not produce a Chinese installer.'
    }
    Write-Host "Verified Node 22.18.0 / npm 10.9.3, offline frontend build and Inno Setup 6.4.3: $deps"
} finally {
    foreach ($key in $envKeys) { [Environment]::SetEnvironmentVariable($key, $savedEnv[$key], 'Process') }
    $resolved = [IO.Path]::GetFullPath($work)
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
    if ((Split-Path -Parent $resolved) -eq $tempRoot -and (Split-Path -Leaf $resolved) -match '^pm-js-[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
