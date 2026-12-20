param([string]$Destination=(Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference='Stop'
$fw=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319'
$cs=Join-Path $fw 'csc.exe'
if(!(Test-Path -LiteralPath $cs)){throw 'The Windows .NET Framework x64 C# compiler is required.'}
$refs=@('System','System.Core','System.Runtime','System.Threading.Tasks','System.Runtime.WindowsRuntime','System.Runtime.InteropServices.WindowsRuntime','System.Xaml','System.Drawing','System.Web.Extensions','System.Xml','WPF\WindowsBase','WPF\PresentationCore','WPF\PresentationFramework')|ForEach-Object { '/reference:'+(Join-Path $fw ($_.ToString()+'.dll')) }
$refs+=@('Foundation','Storage','Media','System','ApplicationModel','Devices')|ForEach-Object { '/reference:'+(Join-Path $env:SystemRoot ("System32\WinMetadata\Windows.$_.winmd")) }
$src=Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File | Select-Object -ExpandProperty FullName
$dest=Join-Path $Destination 'Fugavia.exe'
& $cs /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /utf8output "/out:$dest" "/win32icon:$PSScriptRoot\Fugavia.ico" "/win32manifest:$PSScriptRoot\app.manifest" "/resource:$PSScriptRoot\Skin.xaml,Skin.xaml" @refs @src
if($LASTEXITCODE -ne 0){throw 'Fugavia compilation failed'}
Get-Item -LiteralPath $dest | Select-Object FullName,Length
