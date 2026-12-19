<#
.SYNOPSIS
    KGlass Hardware & Driver - Windows Update Driver Library Scanner
    Author: K总
    Privacy: Queries ONLY the official Microsoft Windows Update Agent COM API locally.
#>

[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Map-DriverCategory {
    param([string]$DriverClass, [string]$Title)
    $hay = "$DriverClass $Title".ToLowerInvariant()
    if ($hay -match 'display|video|nvidia|radeon|geforce|rtx|gtx|arc graphics|iris|uhd graphics') { return 'gpu' }
    if ($hay -match 'net|wifi|wi-fi|wireless|ethernet|lan|realtek pcie|intel\(r\) wi-fi|killer|bluetooth') { return 'network' }
    if ($hay -match 'scsi|nvme|ahci|storage|disk|raid|sata|rapid storage') { return 'storage' }
    if ($hay -match 'processor|chipset|smbus|mei|management engine|pci|acpi|firmware|system|amd gpio|intel\(r\) serial') { return 'motherboard' }
    if ($hay -match 'media|audio|sound|realtek high definition|nahimic|dolby') { return 'audio' }
    return 'other'
}

$wuServiceStatus = 'Unknown'
try {
    $svc = Get-Service -Name 'wuauserv' -ErrorAction SilentlyContinue
    if ($svc) { $wuServiceStatus = "$($svc.Status)" }
} catch {}

try {
    $session = New-Object -ComObject 'Microsoft.Update.Session'
    $searcher = $session.CreateUpdateSearcher()
    # ServerSelection = 2 -> Windows Update (official Microsoft driver catalog)
    try { $searcher.ServerSelection = 2 } catch {}
    $searcher.Online = $true

    $searchResult = $searcher.Search("IsInstalled=0 and Type='Driver' and IsHidden=0")

    $drivers = @()
    foreach ($u in $searchResult.Updates) {
        $driverClass = ''
        $driverManufacturer = ''
        $driverModel = ''
        $driverProvider = ''
        $driverVerDate = ''
        $driverHardwareId = ''

        try { $driverClass = "$($u.DriverClass)" } catch {}
        try { $driverManufacturer = "$($u.DriverManufacturer)" } catch {}
        try { $driverModel = "$($u.DriverModel)" } catch {}
        try { $driverProvider = "$($u.DriverProvider)" } catch {}
        try {
            if ($u.DriverVerDate) {
                $driverVerDate = ([datetime]$u.DriverVerDate).ToString('yyyy-MM-dd')
            }
        } catch {}
        try { $driverHardwareId = "$($u.DriverHardwareID)" } catch {}

        $drivers += @{
            updateId           = "$($u.Identity.UpdateID)"
            revisionNumber     = [int]$u.Identity.RevisionNumber
            title              = "$($u.Title)"
            description        = "$($u.Description)"
            driverClass        = $driverClass
            driverManufacturer = $driverManufacturer
            driverModel        = $driverModel
            driverProvider     = $driverProvider
            driverVerDate      = $driverVerDate
            driverHardwareId   = $driverHardwareId
            maxDownloadSize    = [int64]$u.MaxDownloadSize
            isDownloaded       = [bool]$u.IsDownloaded
            rebootRequired     = [bool]$u.RebootRequired
            supportUrl         = "$($u.SupportUrl)"
            category           = Map-DriverCategory -DriverClass $driverClass -Title "$($u.Title)"
        }
    }

    $result = @{
        ok              = $true
        source          = 'windows-update'
        wuServiceStatus = $wuServiceStatus
        scannedAt       = (Get-Date).ToString('o')
        count           = $drivers.Count
        drivers         = $drivers
    }
    $result | ConvertTo-Json -Depth 6 -Compress
} catch {
    $errPayload = @{
        ok              = $false
        source          = 'windows-update'
        wuServiceStatus = $wuServiceStatus
        error           = $_.Exception.Message
        hresult         = if ($_.Exception.HResult) { ('0x{0:X8}' -f $_.Exception.HResult) } else { '' }
        drivers         = @()
    }
    $errPayload | ConvertTo-Json -Depth 4 -Compress
    exit 0
}
