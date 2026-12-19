<#
.SYNOPSIS
    KGlass Hardware & Driver - Local Windows Hardware Detection Script
    Author: K总
    Privacy: 100% local CIM/WMI/Registry inspection. Zero network calls, zero telemetry.
#>

[CmdletBinding()]
param()

$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

function Safe-GetCim {
    param(
        [string]$ClassName,
        [string]$Namespace = 'root/cimv2'
    )
    try {
        return @(Get-CimInstance -Namespace $Namespace -ClassName $ClassName -ErrorAction Stop)
    } catch {
        return @()
    }
}

function Convert-MemoryType {
    param([int]$TypeCode)
    switch ($TypeCode) {
        20 { 'DDR' }
        21 { 'DDR2' }
        22 { 'DDR2 FB-DIMM' }
        24 { 'DDR3' }
        26 { 'DDR4' }
        27 { 'LPDDR' }
        28 { 'LPDDR2' }
        29 { 'LPDDR3' }
        30 { 'LPDDR4' }
        34 { 'DDR5' }
        35 { 'LPDDR5' }
        default { 'RAM' }
    }
}

function Convert-FormFactor {
    param([int]$Code)
    switch ($Code) {
        8  { 'DIMM' }
        12 { 'SO-DIMM' }
        13 { 'RIMM' }
        default { 'Module' }
    }
}

function Convert-Arch {
    param([int]$Code)
    switch ($Code) {
        0  { 'x86' }
        5  { 'ARM' }
        9  { 'x64 (AMD64)' }
        12 { 'ARM64' }
        default { 'Unknown' }
    }
}

function Get-GpuVramMap {
    $map = @{}
    try {
        $regBase = 'HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
        $subKeys = Get-ChildItem -Path $regBase -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^\d{4}$' }
        foreach ($key in $subKeys) {
            $props = Get-ItemProperty -Path $key.PSPath -ErrorAction SilentlyContinue
            if ($props -and $props.DriverDesc -and $props.'HardwareInformation.qwMemorySize') {
                $val = $props.'HardwareInformation.qwMemorySize'
                if ($val -is [byte[]]) {
                    if ($val.Length -ge 8) {
                        $val = [BitConverter]::ToUInt64($val, 0)
                    } elseif ($val.Length -ge 4) {
                        $val = [BitConverter]::ToUInt32($val, 0)
                    }
                }
                if ([double]$val -gt 0) {
                    $map[$props.DriverDesc.Trim()] = [int64]$val
                }
            }
        }
    } catch {}
    return $map
}

function Format-CimDate {
    param($DateObj)
    if ($null -eq $DateObj) { return '' }
    try {
        return ([datetime]$DateObj).ToString('yyyy-MM-dd')
    } catch {
        return "$DateObj"
    }
}

# 1. OS & System Summary
$os = (Safe-GetCim 'Win32_OperatingSystem') | Select-Object -First 1
$cs = (Safe-GetCim 'Win32_ComputerSystem') | Select-Object -First 1
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)

$secureBoot = 'Unknown'
try {
    $sb = Confirm-SecureBootUEFI -ErrorAction Stop
    $secureBoot = if ($sb) { 'Enabled' } else { 'Disabled' }
} catch {
    $secureBoot = 'Legacy / Unsupported'
}

$systemInfo = @{
    hostname       = $env:COMPUTERNAME
    osName         = if ($os) { "$($os.Caption)".Trim() } else { 'Windows' }
    osVersion      = if ($os) { "$($os.Version)" } else { '' }
    osBuild        = if ($os) { "$($os.BuildNumber)" } else { '' }
    osArchitecture = if ($os) { "$($os.OSArchitecture)" } else { '' }
    manufacturer   = if ($cs) { "$($cs.Manufacturer)".Trim() } else { '' }
    model          = if ($cs) { "$($cs.Model)".Trim() } else { '' }
    isAdmin        = $isAdmin
    secureBoot     = $secureBoot
    scannedAt      = (Get-Date).ToString('o')
}

# 2. CPU Detection
$cpus = @(Safe-GetCim 'Win32_Processor' | ForEach-Object {
    @{
        name             = "$($_.Name)".Trim()
        manufacturer     = "$($_.Manufacturer)".Trim()
        cores            = [int]$_.NumberOfCores
        threads          = [int]$_.NumberOfLogicalProcessors
        maxClockMHz      = [int]$_.MaxClockSpeed
        currentClockMHz  = [int]$_.CurrentClockSpeed
        l2CacheKB        = [int]$_.L2CacheSize
        l3CacheKB        = [int]$_.L3CacheSize
        socket           = "$($_.SocketDesignation)".Trim()
        architecture     = Convert-Arch ([int]$_.Architecture)
        loadPercent      = if ($null -ne $_.LoadPercentage) { [int]$_.LoadPercentage } else { 0 }
        virtualization   = [bool]$_.VirtualizationFirmwareEnabled
        description      = "$($_.Description)".Trim()
        status           = "$($_.Status)".Trim()
    }
})

# 3. GPU Detection (with 64-bit Registry qwMemorySize for >4GB GPUs)
$gpuVramMap = Get-GpuVramMap
$gpus = @(Safe-GetCim 'Win32_VideoController' | ForEach-Object {
    $gpuName = "$($_.Name)".Trim()
    $vramBytes = if ($gpuVramMap.ContainsKey($gpuName)) {
        [int64]$gpuVramMap[$gpuName]
    } elseif ($null -ne $_.AdapterRAM) {
        [int64]$_.AdapterRAM
    } else {
        0
    }
    @{
        name               = $gpuName
        vendor             = "$($_.AdapterCompatibility)".Trim()
        videoProcessor     = "$($_.VideoProcessor)".Trim()
        vramBytes          = $vramBytes
        driverVersion      = "$($_.DriverVersion)".Trim()
        driverDate         = Format-CimDate $_.DriverDate
        resolution         = if ($_.CurrentHorizontalResolution -and $_.CurrentVerticalResolution) {
            "$($_.CurrentHorizontalResolution) × $($_.CurrentVerticalResolution)"
        } else { '' }
        refreshRateHz      = if ($_.CurrentRefreshRate) { [int]$_.CurrentRefreshRate } else { 0 }
        pnpDeviceId        = "$($_.PNPDeviceID)".Trim()
        status             = "$($_.Status)".Trim()
        configErrorCode    = if ($null -ne $_.ConfigManagerErrorCode) { [int]$_.ConfigManagerErrorCode } else { 0 }
    }
})

# 4. Memory (RAM) Detection
$memArray = (Safe-GetCim 'Win32_PhysicalMemoryArray') | Select-Object -First 1
$memModules = @(Safe-GetCim 'Win32_PhysicalMemory' | ForEach-Object {
    $speed = if ($_.ConfiguredClockSpeed) { [int]$_.ConfiguredClockSpeed } else { [int]$_.Speed }
    @{
        slot           = "$($_.DeviceLocator)".Trim()
        bankLabel      = "$($_.BankLabel)".Trim()
        manufacturer   = "$($_.Manufacturer)".Trim()
        partNumber     = "$($_.PartNumber)".Trim()
        capacityBytes  = [int64]$_.Capacity
        speedMHz       = $speed
        type           = Convert-MemoryType ([int]$_.SMBIOSMemoryType)
        formFactor     = Convert-FormFactor ([int]$_.FormFactor)
        serialNumber   = "$($_.SerialNumber)".Trim()
    }
})
$totalVisibleBytes = if ($os -and $os.TotalVisibleMemorySize) { [int64]$os.TotalVisibleMemorySize * 1024 } else {
    ($memModules | Measure-Object -Property capacityBytes -Sum).Sum
}
$freePhysicalBytes = if ($os -and $os.FreePhysicalMemory) { [int64]$os.FreePhysicalMemory * 1024 } else { 0 }
$memoryInfo = @{
    totalBytes   = [int64]$totalVisibleBytes
    usedBytes    = [int64][Math]::Max(0, $totalVisibleBytes - $freePhysicalBytes)
    freeBytes    = [int64]$freePhysicalBytes
    totalSlots   = if ($memArray -and $memArray.MemoryDevices) { [int]$memArray.MemoryDevices } else { $memModules.Count }
    usedSlots    = $memModules.Count
    maxCapacityKB = if ($memArray -and $memArray.MaxCapacity) { [int64]$memArray.MaxCapacity } else { 0 }
    modules      = $memModules
}

# 5. Storage (Disks & Volumes) Detection
$physicalDisks = @()
try {
    $msftDisks = @(Get-PhysicalDisk -ErrorAction Stop)
    foreach ($d in $msftDisks) {
        $rel = $null
        try {
            $rel = $d | Get-StorageReliabilityCounter -ErrorAction Stop
        } catch {}
        $physicalDisks += @{
            model           = "$($d.FriendlyName)".Trim()
            manufacturer    = "$($d.Manufacturer)".Trim()
            mediaType       = "$($d.MediaType)"
            busType         = "$($d.BusType)"
            sizeBytes       = [int64]$d.Size
            healthStatus    = "$($d.HealthStatus)"
            operationalStatus = "$($d.OperationalStatus)"
            serialNumber    = "$($d.SerialNumber)".Trim()
            firmwareVersion = "$($d.FirmwareVersion)".Trim()
            temperatureC    = if ($rel -and $null -ne $rel.Temperature -and $rel.Temperature -gt 0) { [int]$rel.Temperature } else { $null }
            wearPercent     = if ($rel -and $null -ne $rel.Wear) { [int]$rel.Wear } else { $null }
            powerOnHours    = if ($rel -and $null -ne $rel.PowerOnHours) { [int64]$rel.PowerOnHours } else { $null }
        }
    }
} catch {
    $physicalDisks = @(Safe-GetCim 'Win32_DiskDrive' | ForEach-Object {
        @{
            model             = "$($_.Model)".Trim()
            manufacturer      = "$($_.Manufacturer)".Trim()
            mediaType         = "$($_.MediaType)".Trim()
            busType           = "$($_.InterfaceType)".Trim()
            sizeBytes         = [int64]$_.Size
            healthStatus      = "$($_.Status)".Trim()
            operationalStatus = "$($_.Status)".Trim()
            serialNumber      = "$($_.SerialNumber)".Trim()
            firmwareVersion   = "$($_.FirmwareRevision)".Trim()
            temperatureC      = $null
            wearPercent       = $null
            powerOnHours      = $null
        }
    })
}

$volumes = @(Safe-GetCim 'Win32_LogicalDisk' | Where-Object { $_.DriveType -in @(2, 3) } | ForEach-Object {
    @{
        letter     = "$($_.DeviceID)"
        label      = "$($_.VolumeName)".Trim()
        fileSystem = "$($_.FileSystem)".Trim()
        sizeBytes  = [int64]$_.Size
        freeBytes  = [int64]$_.FreeSpace
        usedBytes  = [int64][Math]::Max(0, [int64]$_.Size - [int64]$_.FreeSpace)
    }
})

$storageInfo = @{
    disks   = $physicalDisks
    volumes = $volumes
}

# 6. Motherboard & BIOS Detection
$board = (Safe-GetCim 'Win32_BaseBoard') | Select-Object -First 1
$bios = (Safe-GetCim 'Win32_BIOS') | Select-Object -First 1
$motherboardInfo = @{
    manufacturer    = if ($board) { "$($board.Manufacturer)".Trim() } else { '' }
    product         = if ($board) { "$($board.Product)".Trim() } else { '' }
    version         = if ($board) { "$($board.Version)".Trim() } else { '' }
    serialNumber    = if ($board) { "$($board.SerialNumber)".Trim() } else { '' }
    biosVendor      = if ($bios) { "$($bios.Manufacturer)".Trim() } else { '' }
    biosVersion     = if ($bios) { "$($bios.SMBIOSBIOSVersion)".Trim() } else { '' }
    biosReleaseDate = if ($bios) { Format-CimDate $bios.ReleaseDate } else { '' }
    secureBoot      = $secureBoot
}

# 7. Network Adapters Detection
$netConfigs = @{}
foreach ($cfg in (Safe-GetCim 'Win32_NetworkAdapterConfiguration')) {
    if ($cfg.InterfaceIndex) {
        $netConfigs[[int]$cfg.InterfaceIndex] = $cfg
    }
}

$pnpDriverById = @{}
$allSignedDrivers = Safe-GetCim 'Win32_PnPSignedDriver'
foreach ($drv in $allSignedDrivers) {
    if ($drv.DeviceID) {
        $pnpDriverById[$drv.DeviceID] = $drv
    }
}

$networkAdapters = @()
try {
    $netList = @(Get-NetAdapter -Physical -ErrorAction Stop)
    if ($netList.Count -eq 0) {
        $netList = @(Get-NetAdapter -ErrorAction Stop | Where-Object { $_.HardwareInterface -eq $true })
    }
    foreach ($nic in $netList) {
        $cfg = $netConfigs[[int]$nic.ifIndex]
        $drv = if ($nic.PnPDeviceID -and $pnpDriverById.ContainsKey($nic.PnPDeviceID)) { $pnpDriverById[$nic.PnPDeviceID] } else { $null }
        $ipv4 = @()
        $ipv6 = @()
        if ($cfg -and $cfg.IPAddress) {
            foreach ($ip in $cfg.IPAddress) {
                if ($ip -match '^\d+\.\d+\.\d+\.\d+$') { $ipv4 += $ip }
                elseif ($ip -match ':') { $ipv6 += $ip }
            }
        }
        $networkAdapters += @{
            name           = "$($nic.Name)".Trim()
            description    = "$($nic.InterfaceDescription)".Trim()
            macAddress     = "$($nic.MacAddress)".Trim()
            status         = "$($nic.Status)".Trim()
            linkSpeed      = "$($nic.LinkSpeed)".Trim()
            mediaType      = "$($nic.MediaType)".Trim()
            pnpDeviceId    = "$($nic.PnPDeviceID)".Trim()
            ipv4           = ($ipv4 -join ', ')
            ipv6           = ($ipv6 | Select-Object -First 1)
            dhcpEnabled    = if ($cfg) { [bool]$cfg.DHCPEnabled } else { $false }
            driverProvider = if ($drv) { "$($drv.DriverProviderName)".Trim() } else { '' }
            driverVersion  = if ($drv) { "$($drv.DriverVersion)".Trim() } else { "$($nic.DriverVersion)".Trim() }
            driverDate     = if ($drv) { Format-CimDate $drv.DriverDate } else { "$($nic.DriverDate)".Trim() }
        }
    }
} catch {
    $networkAdapters = @(Safe-GetCim 'Win32_NetworkAdapter' | Where-Object { $_.PhysicalAdapter -eq $true } | ForEach-Object {
        $cfg = $netConfigs[[int]$_.InterfaceIndex]
        $drv = if ($_.PNPDeviceID -and $pnpDriverById.ContainsKey($_.PNPDeviceID)) { $pnpDriverById[$_.PNPDeviceID] } else { $null }
        @{
            name           = "$($_.NetConnectionID)".Trim()
            description    = "$($_.Name)".Trim()
            macAddress     = "$($_.MACAddress)".Trim()
            status         = if ($_.NetEnabled) { 'Up' } else { 'Disconnected' }
            linkSpeed      = if ($_.Speed) { "$([Math]::Round([double]$_.Speed / 1e6)) Mbps" } else { '' }
            mediaType      = "$($_.AdapterType)".Trim()
            pnpDeviceId    = "$($_.PNPDeviceID)".Trim()
            ipv4           = if ($cfg -and $cfg.IPAddress) { ($cfg.IPAddress | Where-Object { $_ -match '^\d+\.' }) -join ', ' } else { '' }
            ipv6           = ''
            dhcpEnabled    = if ($cfg) { [bool]$cfg.DHCPEnabled } else { $false }
            driverProvider = if ($drv) { "$($drv.DriverProviderName)".Trim() } else { "$($_.Manufacturer)".Trim() }
            driverVersion  = if ($drv) { "$($drv.DriverVersion)".Trim() } else { '' }
            driverDate     = if ($drv) { Format-CimDate $drv.DriverDate } else { '' }
        }
    })
}

# 8. Installed Key Drivers & Devices Needing Attention (Problem Devices)
$keyClasses = @('Display', 'Net', 'MEDIA', 'Bluetooth', 'SCSIAdapter', 'HDC', 'NVMe', 'System', 'Processor', 'USB')
$installedDrivers = @($allSignedDrivers | Where-Object {
    $_.DeviceName -and $_.DriverVersion -and ($_.DeviceClass -in $keyClasses) -and ($_.Manufacturer -notmatch '^\(Standard')
} | Select-Object -First 80 | ForEach-Object {
    @{
        deviceName     = "$($_.DeviceName)".Trim()
        deviceClass    = "$($_.DeviceClass)".Trim()
        manufacturer   = "$($_.Manufacturer)".Trim()
        driverProvider = "$($_.DriverProviderName)".Trim()
        driverVersion  = "$($_.DriverVersion)".Trim()
        driverDate     = Format-CimDate $_.DriverDate
        deviceId       = "$($_.DeviceID)".Trim()
        isSigned       = [bool]$_.IsSigned
    }
})

$problemDevices = @(Safe-GetCim 'Win32_PnPEntity' | Where-Object {
    $null -ne $_.ConfigManagerErrorCode -and [int]$_.ConfigManagerErrorCode -ne 0
} | Select-Object -First 30 | ForEach-Object {
    @{
        name        = "$($_.Name)".Trim()
        deviceId    = "$($_.PNPDeviceID)".Trim()
        pnpClass    = "$($_.PNPClass)".Trim()
        errorCode   = [int]$_.ConfigManagerErrorCode
        manufacturer = "$($_.Manufacturer)".Trim()
    }
})

$payload = @{
    ok               = $true
    platform         = 'win32'
    system           = $systemInfo
    cpu              = $cpus
    gpu              = $gpus
    memory           = $memoryInfo
    storage          = $storageInfo
    motherboard      = $motherboardInfo
    network          = $networkAdapters
    installedDrivers = $installedDrivers
    problemDevices   = $problemDevices
}

$payload | ConvertTo-Json -Depth 7 -Compress
