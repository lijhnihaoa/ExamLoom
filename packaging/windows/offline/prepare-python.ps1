# Prepare the Python portion of an offline Windows x64 kit on a connected Windows machine.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$DepsDir,
    [string]$PythonArchive
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$archiveName = 'cpython-3.11.18+20261124-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
$archiveUrl = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261124/' + $archiveName.Replace('+', '%2B')
$archiveHash = 'ae1f5a86e700982f23eefec97fd71622a5719b5b7b952c0a43bad94c63a47825'
$lockName = 'requirements-win-x64.lock'
$lockFile = Join-Path $PSScriptRoot $lockName
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
if (-not [Environment]::Is64BitOperatingSystem -or -not (Test-Path -LiteralPath $tar)) {
    throw 'The preparation script needs 64-bit Windows 10/11 with tar.exe.'
}

$deps = (New-Item -Force -ItemType Directory -Path $DepsDir).FullName
$stage = (New-Item -ItemType Directory -Path (Join-Path $deps ('.python-' + [guid]::NewGuid().ToString('N')))).FullName
$expected = @{}
foreach ($line in (Get-Content -LiteralPath $lockFile)) {
    if ($line -match '^\s*(?:#|$)') { continue }
    if ($line -notmatch '^[\w.-]+==\S+ --hash=sha256:([a-f0-9]{64})\s+# ([\w.+-]+\.whl)$') {
        throw "Invalid lock entry: $line"
    }
    $expected[$Matches[2]] = $Matches[1]
}
try {
    # Publish only the three Python-owned entries into deps. Other tools can stage alongside them.
    foreach ($name in @('python', 'wheels', $lockName)) {
        if (Test-Path -LiteralPath (Join-Path $deps $name)) {
            throw "Output already exists: $deps\$name. Choose a fresh dependency directory."
        }
    }
    if (-not $PythonArchive) {
        $PythonArchive = Join-Path $stage $archiveName
        Invoke-WebRequest -UseBasicParsing -Uri $archiveUrl -OutFile $PythonArchive
    }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $PythonArchive).Hash -ne $archiveHash) {
        throw 'The portable CPython archive does not match its release SHA-256.'
    }
    & $tar -xzf $PythonArchive -C $stage
    if ($LASTEXITCODE -ne 0) { throw 'Could not extract the portable CPython archive.' }
    $python = Join-Path $stage 'python\python.exe'
    $wheels = (New-Item -ItemType Directory -Path (Join-Path $stage 'wheels')).FullName
    & $python -I -B -m pip --isolated --disable-pip-version-check --no-cache-dir download --index-url 'https://pypi.org/simple' --dest $wheels --only-binary=:all: --require-hashes --no-deps -r $lockFile
    if ($LASTEXITCODE -ne 0) { throw 'Unable to obtain every locked Python wheel.' }
    $artifacts = @(Get-ChildItem -LiteralPath $wheels -File)
    if ($artifacts.Count -ne $expected.Count) { throw 'Wheel count differs from the requirements lock.' }
    foreach ($file in $artifacts) {
        if (-not $expected.ContainsKey($file.Name) -or (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ne $expected[$file.Name]) {
            throw "Unexpected wheel or SHA-256: $($file.Name)"
        }
    }
    Copy-Item -LiteralPath $lockFile -Destination (Join-Path $stage $lockName)
    foreach ($name in @('python', 'wheels', $lockName)) {
        $source = Join-Path $stage $name
        $target = Join-Path $deps $name
        # These fixed names resolve inside the known staging and dependency directories.
        if ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($source)) -ne $stage -or
            [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($target)) -ne $deps) { throw 'Unexpected output path.' }
        Move-Item -LiteralPath $source -Destination $target
    }
    Write-Host "Prepared CPython 3.11.18 and $($artifacts.Count) verified wheels under $deps."
} finally {
    $stagePath = [IO.Path]::GetFullPath($stage)
    if ([IO.Path]::GetDirectoryName($stagePath) -ne $deps -or
        [IO.Path]::GetFileName($stagePath) -notmatch '^\.python-[0-9a-f]{32}$') { throw 'Unexpected staging path.' }
    if (Test-Path -LiteralPath $stagePath) { Remove-Item -LiteralPath $stagePath -Recurse -Force }
}
