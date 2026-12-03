#requires -Version 7.2
<#
.SYNOPSIS
    在 Windows 上按当前用户临时安装，验证服务版本并卸载。
.PARAMETER InventoryPath
    可选。验证和卸载均成功后，保存安装目录中的 licenses/inventory.json 原件。
.EXAMPLE
    ./smoke-install.ps1 -InstallerPath ./ExamLoom-Setup-v1.2.0.exe -ExpectedVersion 1.2.0
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$InstallerPath,
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$ExpectedVersion,
    [string]$InventoryPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw '需要 Windows。' }

function Get-ProductRegistration {
    # ExamLoom 沿用旧版 AppId。HKCU 的两个视图有时指向同一条登记。
    $subkey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\PaperSplitter_is1'
    foreach ($hive in 'CurrentUser', 'LocalMachine') {
        foreach ($view in 'Registry32', 'Registry64') {
            $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($hive, $view)
            try {
                $key = $base.OpenSubKey($subkey)
                if ($null -ne $key) {
                    try {
                        [pscustomobject]@{
                            Hive = $hive
                            DisplayName = $key.GetValue('DisplayName')
                            Location = $key.GetValue('InstallLocation')
                            Uninstall = $key.GetValue('UninstallString')
                        }
                    } finally { $key.Dispose() }
                }
            } finally { $base.Dispose() }
        }
    }
}

function Assert-OwnRegistration($entries) {
    if (-not $entries) { throw '缺少本次安装的卸载登记。' }
    foreach ($entry in $entries) {
        if ($entry.Hive -ne 'CurrentUser' -or -not $entry.Location -or
            [IO.Path]::TrimEndingDirectorySeparator([string]$entry.Location) -ne $installDir -or
            $entry.Uninstall -notin $uninstaller, ('"{0}"' -f $uninstaller)) {
            throw '卸载登记没有指向本次临时安装目录及其卸载程序。'
        }
    }
}

function Assert-FreePort {
    $probe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $port)
    try {
        $probe.ExclusiveAddressUse = $true
        $probe.Start()
    } catch {
        throw "127.0.0.1:$port 已被占用或不可用。"
    } finally { $probe.Stop() }
}

function Start-SmokeProcess([string]$executable, [string[]]$arguments = @()) {
    $info = [Diagnostics.ProcessStartInfo]::new($executable)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WindowStyle = 'Hidden'
    $info.WorkingDirectory = $runDir
    $info.Environment.Clear()
    foreach ($item in $childEnv.GetEnumerator()) { $info.Environment[$item.Key] = $item.Value }
    foreach ($argument in $arguments) { $info.ArgumentList.Add($argument) }
    [Diagnostics.Process]::Start($info)
}

function Invoke-Inno([string]$executable, [string[]]$arguments) {
    $process = Start-SmokeProcess $executable $arguments
    try {
        if (-not $process.WaitForExit(600000)) {
            $process.Kill($true)
            [void]$process.WaitForExit(10000)
            throw "安装或卸载超时：$executable"
        }
        if ($process.ExitCode -ne 0) { throw "$executable 退出码 $($process.ExitCode)。" }
    } finally { $process.Dispose() }
}

function Test-AppListener($process) {
    if ($process.HasExited) { throw "应用提前退出，退出码 $($process.ExitCode)。" }
    $listeners = @(Get-CimInstance -Namespace root/StandardCimv2 -ClassName MSFT_NetTCPConnection -Filter "State = 2 AND LocalPort = $port")
    if (-not $listeners) { return $false }
    if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne '127.0.0.1' -or
        $listeners[0].OwningProcess -ne $process.Id -or $process.MainModule.FileName -ne $appExe) {
        throw "端口 $port 的监听者与本次启动的 $appExe 不符。"
    }
    return $true
}

function Wait-AppHealth($process) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $lastError = '等待监听'
    do {
        if (Test-AppListener $process) {
            try {
                $health = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -NoProxy -MaximumRedirection 0 -TimeoutSec 3 -StatusCodeVariable statusCode
            } catch {
                $lastError = $_.Exception.Message
                Start-Sleep -Milliseconds 500
                continue
            }
            if ($statusCode -ne 200 -or $health.status -cne 'ok' -or $health.version -cne $ExpectedVersion) {
                throw "健康检查返回 HTTP $statusCode，状态 $($health.status)，版本 $($health.version)，期望 $ExpectedVersion。"
            }
            if (-not (Test-AppListener $process)) { throw '响应后服务已停止监听。' }
            Write-Host "/api/health HTTP 200，版本 $ExpectedVersion，安装目录下的进程 PID $($process.Id)。"
            return
        }
        Start-Sleep -Milliseconds 500
    } while ($timer.Elapsed.TotalSeconds -lt 120)
    throw "等待健康检查超时：$lastError"
}

function Remove-SmokeDirectory {
    # 输入法、索引器等桌面组件可能短暂持有临时配置文件。等它们释放句柄。
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ([IO.Directory]::Exists($runDir)) {
        $ownedDir = Get-Item -LiteralPath $runDir -Force
        if ($ownedDir.Parent.FullName -ne $tempDir -or $ownedDir.Name -ne $runName -or
            ($ownedDir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "临时目录身份已改变：$runDir" }
        try {
            Remove-Item -LiteralPath $ownedDir.FullName -Recurse -Force
        } catch [IO.IOException], [UnauthorizedAccessException] {
            # Inno 的临时卸载程序和系统扫描服务有时尚未释放句柄。
            # 安装目录及注册信息已单独验证，仍占用的临时日志由系统清理。
            if ($timer.Elapsed.TotalSeconds -ge 60) {
                Write-Warning "Windows 仍占用测试临时目录：$runDir"
                return
            }
            Start-Sleep -Seconds 2
        }
    }
}

$setup = Get-Item -LiteralPath $InstallerPath
if ($setup -isnot [IO.FileInfo] -or $setup.Extension -ne '.exe') { throw 'InstallerPath 必须是安装程序 EXE。' }
if ($InventoryPath) {
    $inventoryOutput = $PSCmdlet.GetUnresolvedProviderPathFromPSPath($InventoryPath)
    if ($inventoryOutput -eq $setup.FullName) { throw 'InventoryPath 不能覆盖安装程序。' }
}

$port = 4100
$created = $false
$lock = [Threading.Mutex]::new($false, 'Global\PaperMakerInstallerSmoke', [ref]$created)
try {
    if (-not $created) { throw '已有另一次安装器冒烟正在进行。' }
    if (@(Get-ProductRegistration).Count -or [Diagnostics.Process]::GetProcessesByName('PaperSplitter').Length) {
        throw '发现已有织卷或旧版 PaperSplitter 安装或进程，已在安装前停止。'
    }
    Assert-FreePort

    $tempDir = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath([IO.Path]::GetTempPath()))
    $runName = 'papermaker-smoke-' + [guid]::NewGuid().ToString('N')
    $runDir = (New-Item -ItemType Directory -Path (Join-Path $tempDir $runName)).FullName
    $installDir = Join-Path $runDir 'installed'
    $uninstaller = Join-Path $installDir 'unins000.exe'
    $appExe = Join-Path $installDir 'PaperSplitter.exe'
    $dataDir = Join-Path $runDir 'data'
    $app = $null
    $setupStarted = $false
    $setupFinished = $false
    $errorsFound = [Collections.Generic.List[string]]::new()
    try {
        $childEnv = @{}
        foreach ($name in 'WINDIR','SystemRoot','SystemDrive','ComSpec','PATHEXT','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS',
                 'USERNAME','USERDOMAIN','PUBLIC','ALLUSERSPROFILE','ProgramData','ProgramFiles','ProgramFiles(x86)','ProgramW6432',
                 'CommonProgramFiles','CommonProgramFiles(x86)','CommonProgramW6432','SESSIONNAME') {
            $value = [Environment]::GetEnvironmentVariable($name)
            if ($value) { $childEnv[$name] = $value }
        }
        $childEnv.PATH = Join-Path $env:SystemRoot 'System32'
        foreach ($name in 'USERPROFILE','APPDATA','LOCALAPPDATA','TEMP') {
            $childEnv[$name] = [IO.Directory]::CreateDirectory((Join-Path $runDir $name)).FullName
        }
        $childEnv.TMP = $childEnv.TEMP
        $childEnv.PAPER_SPLITTER_HOME = [IO.Directory]::CreateDirectory($dataDir).FullName
        # Python 的 webbrowser 把回环 URL 传给此空操作，避免打开宿主的默认浏览器。
        $childEnv.BROWSER = 'cmd.exe /d /c rem %s'

        $silent = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART')
        $setupStarted = $true
        Invoke-Inno $setup.FullName ($silent + @('/SP-','/CURRENTUSER','/NOCLOSEAPPLICATIONS','/NORESTARTAPPLICATIONS',
            '/NOICONS','/MERGETASKS=!desktopicon',"/DIR=$installDir","/LOG=$runDir\setup.log"))
        $setupFinished = $true
        $registrations = @(Get-ProductRegistration)
        Assert-OwnRegistration $registrations
        foreach ($registration in $registrations) {
            if ($registration.DisplayName -cne '织卷 ExamLoom') { throw 'Windows 中显示的应用名称不正确。' }
        }
        Assert-FreePort
        $app = Start-SmokeProcess $appExe
        Wait-AppHealth $app
        $page = Invoke-WebRequest "http://127.0.0.1:$port/" -NoProxy -MaximumRedirection 0 -TimeoutSec 5
        if ($page.Content -cnotmatch '<title>[^<]*ExamLoom[^<]*</title>') { throw '安装包首页未显示 ExamLoom。' }
        if (-not [IO.File]::Exists((Join-Path $dataDir 'paper_splitter.db'))) { throw '临时数据目录缺少首启数据库。' }
        $inventoryBytes = [IO.File]::ReadAllBytes((Join-Path $installDir 'licenses/inventory.json'))
        $json = [Text.Encoding]::UTF8.GetString($inventoryBytes).TrimStart([char]0xfeff)
        $inventory = ConvertFrom-Json -InputObject $json -AsHashtable -NoEnumerate
        if ($inventory -isnot [Collections.IDictionary] -or $inventory.Count -eq 0) { throw '安装的清单必须是非空 JSON 对象。' }
    } catch {
        $errorsFound.Add($_.Exception.Message)
    } finally {
        try {
            if ($null -ne $app) {
                try {
                    if (-not $app.HasExited) { $app.Kill($true) }
                    if (-not $app.WaitForExit(10000)) { throw '本次启动的进程未退出。' }
                } finally { $app.Dispose() }
            }
            if ($setupStarted) {
                $entries = @(Get-ProductRegistration)
                if ($entries -or $setupFinished) {
                    Assert-OwnRegistration $entries
                    Invoke-Inno $uninstaller ($silent + "/LOG=$runDir\uninstall.log")
                    $timer = [Diagnostics.Stopwatch]::StartNew()
                    while (@(Get-ProductRegistration).Count -or [IO.Directory]::Exists($installDir)) {
                        if ($timer.Elapsed.TotalSeconds -gt 30) { throw '卸载后仍有卸载登记或安装目录。' }
                        Start-Sleep -Milliseconds 500
                    }
                    Write-Host '卸载完成，程序文件与卸载登记均已移除。'
                }
            }
            if ($errorsFound.Count) {
                foreach ($log in 'data/runtime.log','setup.log','uninstall.log') {
                    $path = Join-Path $runDir $log
                    if (Test-Path -LiteralPath $path -PathType Leaf) { Get-Content -LiteralPath $path -Tail 6 | Write-Host }
                }
            }
            Remove-SmokeDirectory
        } catch {
            $errorsFound.Add("清理失败，保留现场 $runDir。$($_.Exception.Message)")
        }
    }
    if ($errorsFound.Count) { throw ($errorsFound -join [Environment]::NewLine) }
    if ($InventoryPath) {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($inventoryOutput))
        [IO.File]::WriteAllBytes($inventoryOutput, $inventoryBytes)
    }
} finally { $lock.Dispose() }
