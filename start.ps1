param([switch]$Stop)
$ErrorActionPreference='Stop'
$exe=Join-Path $PSScriptRoot 'Fugavia.exe'
if (!(Test-Path -LiteralPath $exe)){throw 'README の手順で Fugavia.exe をビルドしてください。'}
if ($Stop) { & $exe --close } else { Start-Process -FilePath $exe -WorkingDirectory $PSScriptRoot }
