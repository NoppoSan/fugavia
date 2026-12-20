param([string]$Zig='zig.exe')
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
# Tested with Zig 0.14.1, Windows x64. Run with the studio stopped.
if(Test-Path -LiteralPath $Zig){$Zig=(Resolve-Path -LiteralPath $Zig).ProviderPath}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    New-Item -ItemType Directory -Force -Path devices/CLAP,devices/VST3,devices/IR,devices/Instruments | Out-Null
    & $Zig c++ -std=c++17 -O2 -s -shared native/dsp.cpp -o native/fugavia.dll
    & $Zig c++ -std=c++17 -O2 -s -Inative/include -municode native/host.cpp -o native/fugavia-host.exe
    & $Zig c++ -std=c++17 -O2 -s native/output.cpp -lole32 -o native/fugavia-output.exe
    & $Zig c++ -std=c++17 -O2 -s -shared -Inative/include native/example.cpp -o devices/CLAP/Trim.clap
    & $Zig c++ -std=c++17 -O2 -s -shared -DSYNTH -Inative/include native/example.cpp -o devices/CLAP/Arc.clap
    & $Zig c++ -std=c++17 -O2 -s -shared -Inative/include native/example_vst.cpp -o devices/VST3/Half.vst3
} finally {Pop-Location}
