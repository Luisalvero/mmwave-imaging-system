# Read-only check: asks the DCA1000 for its FPGA version over Ethernet. No capture or reset.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
if (-not (Get-NetIPAddress -IPAddress $RadarConfig.PcIp -ErrorAction SilentlyContinue)) {
    throw "No adapter has $($RadarConfig.PcIp). Run Setup.cmd (network step) first."
}
$udp = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new([Net.IPAddress]::Parse($RadarConfig.PcIp), 4096))
try {
    $udp.Client.ReceiveTimeout = 2500
    # TI SPRUIJ4A: READ_FPGA_VERSION (0x0E)
    [byte[]]$request = 0x5A, 0xA5, 0x0E, 0x00, 0x00, 0x00, 0xAA, 0xEE
    $null = $udp.Send($request, $request.Length, $RadarConfig.DcaIp, 4096)
    $remote = [Net.IPEndPoint]::new([Net.IPAddress]::Any, 0)
    $reply = $udp.Receive([ref]$remote)
    $hex = [BitConverter]::ToString($reply)
    if ($remote.Address.ToString() -ne $RadarConfig.DcaIp -or $reply.Length -ne 8 -or
        $reply[0] -ne 0x5A -or $reply[1] -ne 0xA5 -or $reply[2] -ne 0x0E -or
        $reply[6] -ne 0xAA -or $reply[7] -ne 0xEE) {
        throw "Unexpected DCA1000 response from ${remote}: $hex"
    }
    # Status word: bits 0-6 major, bits 7-13 minor (2.8 replies 02-04).
    $word = [int]$reply[4] -bor ([int]$reply[5] -shl 8)
    $major = $word -band 0x7F; $minor = ($word -shr 7) -band 0x7F
    Write-Output "DCA1000 responded at $remote. FPGA version $major.$minor (raw $hex)"
} catch {
    throw "DCA1000 Ethernet check failed: $($_.Exception.Message)"
} finally { $udp.Dispose() }
