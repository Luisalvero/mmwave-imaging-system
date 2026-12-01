param(
    [string]$Ref = 'HEAD',      # Git commit or tag to package
    [switch]$AsInvoker          # test build that does not ask for administrator rights
)
# Builds dist\MmwaveRadarSetup.exe: the C# launcher with the repository (git archive of $Ref)
# embedded as repo.zip. Uses the C# compiler included with Windows, so nothing has to be installed.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $repo 'dist'
$work = Join-Path $dist 'build'
New-Item -ItemType Directory -Force $work | Out-Null
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "C# compiler not found at $csc" }

$zip = Join-Path $work 'repo.zip'
git -C $repo archive --format=zip -o $zip $Ref
if ($LASTEXITCODE -ne 0) { throw "git archive $Ref failed" }

$manifest = Join-Path $PSScriptRoot 'app.manifest'
$name = 'MmwaveRadarSetup.exe'
if ($AsInvoker) {
    $manifest = Join-Path $work 'app.asinvoker.manifest'
    (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'app.manifest') -Raw) -replace 'requireAdministrator', 'asInvoker' |
        Set-Content -LiteralPath $manifest -Encoding UTF8
    $name = 'MmwaveRadarSetup-test.exe'
}
$out = Join-Path $dist $name
$fw = Split-Path -Parent $csc
& $csc /nologo /target:exe /platform:anycpu /optimize+ "/out:$out" "/win32manifest:$manifest" `
    "/resource:$zip,repo.zip" "/reference:$fw\System.IO.Compression.dll" "/reference:$fw\System.IO.Compression.FileSystem.dll" `
    (Join-Path $PSScriptRoot 'MmwaveRadarSetup.cs')
if ($LASTEXITCODE -ne 0) { throw 'Compile failed' }
$hash = (Get-FileHash -LiteralPath $out -Algorithm SHA256).Hash.ToLower()
"$hash  $name" | Set-Content -LiteralPath "$out.sha256" -Encoding ASCII
Remove-Item -Recurse -Force $work
Write-Output "Built $out ($([math]::Round((Get-Item $out).Length / 1MB, 1)) MB)"
Write-Output "SHA-256 $hash"
