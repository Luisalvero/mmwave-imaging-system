# Resets the radar through the DCA1000 (commands 6 then 2) and checks both acknowledgements.
# The radar loses its RAM firmware, so the firmware load in Start-RadarFirmware must follow.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
$udp = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new([Net.IPAddress]::Parse($RadarConfig.PcIp), 4096))
$udp.Client.ReceiveTimeout = 2000
try {
    foreach ($code in @(6, 2)) {
        [byte[]]$request = 0x5A, 0xA5, [byte]$code, 0, 0, 0, 0xAA, 0xEE
        $null = $udp.Send($request, $request.Length, $RadarConfig.DcaIp, 4096)
        $remote = [Net.IPEndPoint]::new([Net.IPAddress]::Any, 0)
        $reply = $udp.Receive([ref]$remote)
        if ($remote.Address.ToString() -ne $RadarConfig.DcaIp -or $reply.Length -ne 8 -or
            $reply[0] -ne 0x5A -or $reply[1] -ne 0xA5 -or $reply[2] -ne $code -or
            $reply[3] -ne 0 -or $reply[4] -ne 0 -or $reply[5] -ne 0 -or
            $reply[6] -ne 0xAA -or $reply[7] -ne 0xEE) {
            throw "Unexpected reply to command ${code}: $([BitConverter]::ToString($reply))"
        }
        Write-Output "DCA1000 command $code acknowledged."
    }
} finally { $udp.Dispose() }
Start-Sleep -Milliseconds 500
