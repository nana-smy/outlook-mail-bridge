#Requires -Version 5.1
<#
.SYNOPSIS
    卸载 Outlook Mail Bridge。
.DESCRIPTION
    停止后台服务、移除开机自启与快捷方式、删除程序与数据目录，
    并清理安装到受信任根存储里的自签证书。
    兼容两种形态：Inno Setup 安装包（存在 unins000.exe 时走官方卸载器）与便携 / 覆盖部署。
.PARAMETER KeepCredentials
    保留 emailproxy.cache（OAuth 令牌缓存），重装后不必重新授权。
.PARAMETER PurgeSystemCertificates
    同时清理 LocalMachine\Root 里的证书，需要管理员权限。
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\uninstall.ps1 -KeepCredentials
#>
[CmdletBinding()]
param(
    [switch]$KeepCredentials,
    [switch]$PurgeSystemCertificates
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$AppExeName   = 'OutlookMailBridge.exe'
$RegistryName = 'OutlookMailBridge'
$CertSubject  = 'Local OAuth2 Mail Proxy'
$DefaultAppDir = Join-Path $env:LOCALAPPDATA 'Programs\Outlook Mail Bridge'
$DataDir       = Join-Path $env:APPDATA 'OutlookMailBridge'

function Write-Step($Text)    { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Ok($Text)      { Write-Host "    [ok] $Text" -ForegroundColor Green }
function Write-Note($Text)    { Write-Host "    $Text" -ForegroundColor DarkGray }
function Write-Caution($Text) { Write-Host "    [!] $Text" -ForegroundColor Yellow }

$ScriptPath = $PSCommandPath
if (-not $ScriptPath) { $ScriptPath = $MyInvocation.MyCommand.Path }
if ($ScriptPath) { $ScriptDir = Split-Path -Parent $ScriptPath } else { $ScriptDir = (Get-Location).Path }

# ---- 定位程序目录 -------------------------------------------------------
$candidates = New-Object System.Collections.Generic.List[string]
$candidates.Add($ScriptDir)
$candidates.Add($DefaultAppDir)

try {
    $runValue = (Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name $RegistryName -ErrorAction Stop).$RegistryName
    if ($runValue -match '^\s*"([^"]+)"') {
        $candidates.Add((Split-Path -Parent $matches[1]))
    } elseif ($runValue -match '^\s*([^\s]+\.exe)') {
        $candidates.Add((Split-Path -Parent $matches[1]))
    }
} catch { }

foreach ($key in @(
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
)) {
    try {
        Get-ItemProperty -Path $key -ErrorAction Stop |
            Where-Object { $_.DisplayName -like 'Outlook Mail Bridge*' -and $_.InstallLocation } |
            ForEach-Object { $candidates.Add($_.InstallLocation.TrimEnd('\')) }
    } catch { }
}

$AppDir = $null
foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (-not $candidate) { continue }
    if (-not (Test-Path -LiteralPath $candidate)) { continue }
    if (Test-Path -LiteralPath (Join-Path $candidate $AppExeName)) { $AppDir = $candidate; break }
}

# ---- 脚本就在程序目录里时，转交临时副本 ---------------------------------
if ($AppDir -and $ScriptDir -and ($ScriptDir.TrimEnd('\') -ieq $AppDir.TrimEnd('\'))) {
    Write-Step '脚本位于程序目录内，改用临时副本完成删除'
    $tempRoot = $env:TEMP
    if (-not $tempRoot) { $tempRoot = [System.IO.Path]::GetTempPath() }
    $tempScript = Join-Path $tempRoot ('omb-uninstall-{0}.ps1' -f [guid]::NewGuid().ToString('N'))
    Copy-Item -LiteralPath $ScriptPath -Destination $tempScript -Force

    if ($PSVersionTable.PSEdition -eq 'Core') {
        $psExe = Join-Path $PSHOME 'pwsh.exe'
        if (-not (Test-Path -LiteralPath $psExe)) { $psExe = Join-Path $PSHOME 'pwsh' }
    } else {
        $psExe = 'powershell.exe'
    }
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f $tempScript))
    if ($KeepCredentials) { $argList += '-KeepCredentials' }
    if ($PurgeSystemCertificates) { $argList += '-PurgeSystemCertificates' }

    $child = Start-Process -FilePath $psExe -ArgumentList $argList -Wait -PassThru
    Remove-Item -LiteralPath $tempScript -Force -ErrorAction SilentlyContinue
    exit $child.ExitCode
}

if ($AppDir) { Write-Note "程序目录：$AppDir" } else { Write-Note '未找到程序目录，跳过文件删除（仍会清理自启与证书）' }

# ---- 1. 停止进程 -------------------------------------------------------
Write-Step '停止后台服务'
$procs = @(Get-Process -Name 'OutlookMailBridge' -ErrorAction SilentlyContinue)
if ($procs.Count -gt 0) {
    $procs | ForEach-Object { try { $_.Kill() } catch { } }
    Start-Sleep -Milliseconds 1000
    $left = @(Get-Process -Name 'OutlookMailBridge' -ErrorAction SilentlyContinue)
    if ($left.Count -gt 0) {
        Write-Caution ("仍有 {0} 个进程未退出，请手动结束后重跑本脚本" -f $left.Count)
        exit 1
    }
    Write-Ok ("已结束 {0} 个进程" -f $procs.Count)
} else {
    Write-Note '未在运行'
}

# ---- 2. 开机自启 -------------------------------------------------------
Write-Step '移除开机自启'
$removedAny = $false
try {
    $null = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name $RegistryName -ErrorAction Stop
    Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name $RegistryName -Force
    Write-Ok 'HKCU Run 项已删除'
    $removedAny = $true
} catch { }

try {
    $startupDir = [Environment]::GetFolderPath('Startup')
    if ($startupDir) {
        Get-ChildItem -LiteralPath $startupDir -Filter '*.lnk' -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like '*Outlook*Mail*Bridge*' } |
            ForEach-Object {
                Remove-Item -LiteralPath $_.FullName -Force
                Write-Ok ("启动文件夹快捷方式已删除：{0}" -f $_.Name)
                $removedAny = $true
            }
    }
} catch { }

if (-not $removedAny) { Write-Note '没有找到自启项' }

# ---- 3. 快捷方式 -------------------------------------------------------
Write-Step '移除快捷方式'
$shortcutTargets = @()
$desktop = [Environment]::GetFolderPath('Desktop')
if ($desktop) { $shortcutTargets += (Join-Path $desktop 'Outlook Mail Bridge.lnk') }
$shortcutTargets += (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Outlook Mail Bridge.lnk')
foreach ($lnk in $shortcutTargets) {
    if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Write-Ok $lnk }
}
$startMenuFolder = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Outlook Mail Bridge'
if (Test-Path -LiteralPath $startMenuFolder) { Remove-Item -LiteralPath $startMenuFolder -Recurse -Force; Write-Ok $startMenuFolder }

# ---- 4. 程序文件 -------------------------------------------------------
if ($AppDir) {
    $officialUninstaller = Join-Path $AppDir 'unins000.exe'
    if (Test-Path -LiteralPath $officialUninstaller) {
        Write-Step '检测到安装包卸载器，先走官方卸载流程'
        try {
            Start-Process -FilePath $officialUninstaller -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
            Write-Ok '官方卸载器已执行'
        } catch {
            Write-Caution ('官方卸载器执行失败：{0}' -f $_.Exception.Message)
        }
    }

    if (Test-Path -LiteralPath $AppDir) {
        try { Set-Location -LiteralPath ([System.IO.Path]::GetTempPath()) } catch { }
        Write-Step "删除程序目录"
        try {
            Remove-Item -LiteralPath $AppDir -Recurse -Force -ErrorAction Stop
            Write-Ok $AppDir
        } catch {
            Write-Caution ('直接删除失败，改用延迟删除：' + $_.Exception.Message)
            $cmd = '/c timeout /t 2 /nobreak >nul & rd /s /q "' + $AppDir + '"'
            $comspec = $env:ComSpec
            if (-not $comspec) { $comspec = 'cmd.exe' }
            try {
                Start-Process -FilePath $comspec -ArgumentList $cmd -WindowStyle Hidden
                Write-Note '已安排后台删除，2 秒后生效'
            } catch {
                Write-Caution ('延迟删除也失败：' + $_.Exception.Message)
            }
        }
    } else {
        Write-Note '程序目录已被官方卸载器移除'
    }
}

# ---- 5. 数据目录 -------------------------------------------------------
Write-Step '清理数据目录'
if (Test-Path -LiteralPath $DataDir) {
    if ($KeepCredentials) {
        Get-ChildItem -LiteralPath $DataDir -Force |
            Where-Object { $_.Name -ne 'emailproxy.cache' } |
            ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue }
        Write-Ok '已删除日志、配置与私钥，保留 emailproxy.cache（OAuth 令牌）'
    } else {
        Remove-Item -LiteralPath $DataDir -Recurse -Force -ErrorAction SilentlyContinue
        Write-Ok '已删除（含令牌缓存与私钥）'
    }
} else {
    Write-Note '数据目录不存在'
}

# ---- 6. 自签证书 -------------------------------------------------------
Write-Step '清理自签根证书'
$stores = @('Cert:\CurrentUser\Root')
if ($PurgeSystemCertificates) { $stores += 'Cert:\LocalMachine\Root' }

foreach ($store in $stores) {
    $found = @(Get-ChildItem -Path $store -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -like ('*' + $CertSubject + '*') })
    if ($found.Count -eq 0) { Write-Note "$store 无匹配证书"; continue }
    foreach ($cert in $found) {
        try {
            Remove-Item -LiteralPath $cert.PSPath -Force -ErrorAction Stop
            Write-Ok ("{0} 已删除 {1}" -f $store, $cert.Thumbprint)
        } catch {
            Write-Caution ("{0} 删除失败（需要管理员）：{1}" -f $store, $cert.Thumbprint)
        }
    }
}

if (-not $PurgeSystemCertificates) {
    $lmFound = @(Get-ChildItem -Path 'Cert:\LocalMachine\Root' -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -like ('*' + $CertSubject + '*') })
    if ($lmFound.Count -gt 0) {
        Write-Caution 'LocalMachine\Root 里仍有一张证书；以管理员身份运行并加 -PurgeSystemCertificates 可一并清除'
    }
}

# ---- 收尾 --------------------------------------------------------------
Write-Host ''
Write-Step '卸载完成'
Write-Note '别忘了去邮件客户端里删掉指向 127.0.0.1 的账户，否则它会一直重试连接 1143 端口'
exit 0
