param([Parameter(Mandatory = $true)][string]$Label)
# Read-only: appends one JSON line of radar-adapter counters to logs\nic-counters.jsonl.
# Useful to tell "no packets reached the PC" apart from "packets arrived but were dropped".
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
$adapter = if ($RadarConfig.AdapterName) { $RadarConfig.AdapterName } else {
    (Get-NetIPAddress -IPAddress $RadarConfig.PcIp -ErrorAction Stop).InterfaceAlias
}
$s = Get-NetAdapterStatistics -Name $adapter
$row = [ordered]@{
    label = $Label; at = (Get-Date).ToString('o'); adapter = $adapter
    ReceivedBytes = $s.ReceivedBytes; ReceivedUnicastPackets = $s.ReceivedUnicastPackets
    ReceivedDiscardedPackets = $s.ReceivedDiscardedPackets; ReceivedPacketErrors = $s.ReceivedPacketErrors
    SentBytes = $s.SentBytes; SentUnicastPackets = $s.SentUnicastPackets
    OutboundDiscardedPackets = $s.OutboundDiscardedPackets; OutboundPacketErrors = $s.OutboundPacketErrors
}
$line = $row | ConvertTo-Json -Compress
Add-Content -LiteralPath (Join-Path $RadarLogDir 'nic-counters.jsonl') -Value $line -Encoding UTF8
$line
