<#
.SYNOPSIS
    KGlass Hardware & Driver - One-Click Windows Update Driver Installer
    Author: K总
    Privacy: Downloads and installs ONLY from official Microsoft Windows Update Agent COM API.
#>

[CmdletBinding()]
param(
    [string[]]$UpdateIds = @(),
    [switch]$InstallAll,
    [string]$ProgressFile = ''
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Emit-Event {
    param([hashtable]$Data)
    $Data['timestamp'] = (Get-Date).ToString('o')
    $line = ($Data | ConvertTo-Json -Depth 5 -Compress)
    Write-Output $line
    if ($ProgressFile) {
        try {
            Add-Content -Path $ProgressFile -Value $line -Encoding UTF8
        } catch {}
    }
}

function Convert-WuaResultCode {
    param([int]$Code)
    switch ($Code) {
        0 { 'NotStarted' }
        1 { 'InProgress' }
        2 { 'Succeeded' }
        3 { 'SucceededWithErrors' }
        4 { 'Failed' }
        5 { 'Aborted' }
        default { "Unknown($Code)" }
    }
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Emit-Event @{
        type    = 'error'
        code    = 'ADMIN_REQUIRED'
        message = 'Administrator privileges are required to install Windows Update drivers.'
    }
    exit 2
}

try {
    Emit-Event @{
        type     = 'progress'
        stage    = 'searching'
        percent  = 10
        message  = 'Querying Windows Update catalog...'
    }

    $session = New-Object -ComObject 'Microsoft.Update.Session'
    $searcher = $session.CreateUpdateSearcher()
    try { $searcher.ServerSelection = 2 } catch {}
    $searcher.Online = $true

    $searchResult = $searcher.Search("IsInstalled=0 and Type='Driver' and IsHidden=0")

    $toInstall = New-Object -ComObject 'Microsoft.Update.UpdateColl'
    $matchedTitles = @()
    $idSet = @{}
    foreach ($id in $UpdateIds) {
        if ($id) { $idSet[$id.Trim().ToLowerInvariant()] = $true }
    }

    foreach ($u in $searchResult.Updates) {
        $uid = "$($u.Identity.UpdateID)".ToLowerInvariant()
        if ($InstallAll -or $idSet.ContainsKey($uid)) {
            if (-not $u.EulaAccepted) {
                try { $u.AcceptEula() } catch {}
            }
            [void]$toInstall.Add($u)
            $matchedTitles += "$($u.Title)"
        }
    }

    if ($toInstall.Count -eq 0) {
        Emit-Event @{
            type           = 'complete'
            ok             = $true
            installedCount = 0
            rebootRequired = $false
            resultCode     = 'NoMatchingUpdates'
            results        = @()
        }
        exit 0
    }

    # Download phase
    Emit-Event @{
        type    = 'progress'
        stage   = 'downloading'
        percent = 30
        count   = $toInstall.Count
        message = "Downloading $($toInstall.Count) driver package(s) from Windows Update..."
    }

    $downloader = $session.CreateUpdateDownloader()
    $downloader.Updates = $toInstall
    $dlResult = $downloader.Download()

    if ($dlResult.ResultCode -eq 4 -or $dlResult.ResultCode -eq 5) {
        Emit-Event @{
            type       = 'error'
            code       = 'DOWNLOAD_FAILED'
            resultCode = Convert-WuaResultCode ([int]$dlResult.ResultCode)
            message    = 'Failed to download driver package(s) from Windows Update.'
        }
        exit 1
    }

    # Install phase
    Emit-Event @{
        type    = 'progress'
        stage   = 'installing'
        percent = 70
        count   = $toInstall.Count
        message = "Installing $($toInstall.Count) driver package(s)..."
    }

    $installer = $session.CreateUpdateInstaller()
    $installer.Updates = $toInstall
    $installer.ForceQuiet = $true
    $instResult = $installer.Install()

    $itemResults = @()
    for ($i = 0; $i -lt $toInstall.Count; $i++) {
        $upd = $toInstall.Item($i)
        $res = $instResult.GetUpdateResult($i)
        $itemResults += @{
            updateId       = "$($upd.Identity.UpdateID)"
            title          = "$($upd.Title)"
            resultCode     = Convert-WuaResultCode ([int]$res.ResultCode)
            hresult        = ('0x{0:X8}' -f $res.HResult)
            rebootRequired = [bool]$res.RebootRequired
        }
    }

    Emit-Event @{
        type           = 'complete'
        ok             = ($instResult.ResultCode -eq 2 -or $instResult.ResultCode -eq 3)
        resultCode     = Convert-WuaResultCode ([int]$instResult.ResultCode)
        rebootRequired = [bool]$instResult.RebootRequired
        installedCount = ($itemResults | Where-Object { $_.resultCode -eq 'Succeeded' }).Count
        results        = $itemResults
    }
    exit 0
} catch {
    Emit-Event @{
        type    = 'error'
        code    = 'EXCEPTION'
        message = $_.Exception.Message
    }
    exit 1
}
