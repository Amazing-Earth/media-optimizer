# Builds build\installer\MediaOptimizer-<version>-setup.exe.
# Needs Python 3.12, Node.js and Inno Setup 6 (winget install --id JRSoftware.InnoSetup).
#   -AppOnly   stop after the program folder; does not need Inno Setup
#   -SkipUi    use the committed web pages instead of building them
#   -Test      build only a setup for trying things out beside an installed app (see installer.iss)
param([switch]$AppOnly, [switch]$SkipUi, [switch]$Test)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$build = Join-Path $root 'build'
$venv = Join-Path $build 'venv'
$python = Join-Path $venv 'Scripts\python.exe'

function Invoke-Checked([string]$What, [scriptblock]$Command) {
    Write-Host "== $What"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed ($LASTEXITCODE)" }
}

if (-not $AppOnly) {
    $iscc = @((Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $iscc) { throw 'Inno Setup 6 was not found. Install it with: winget install --id JRSoftware.InnoSetup' }
}

New-Item -ItemType Directory -Force $build | Out-Null
if (-not $SkipUi) {
    Push-Location (Join-Path $root 'frontend')
    try {
        Invoke-Checked 'Install web packages' { npm ci }
        Invoke-Checked 'Build web pages' { npm run build }
    } finally { Pop-Location }
}

# A separate environment, so nothing from development ends up in the program.
if (-not (Test-Path $python)) { Invoke-Checked 'Create build environment' { python -m venv $venv } }
# pip leaves a copy of the source here, which could put deleted files into a later build.
$leftover = Join-Path $root 'backend\build'
if (Test-Path $leftover) { Remove-Item -Recurse -Force $leftover }
Invoke-Checked 'Install Python packages' {
    & $python -m pip install --quiet --disable-pip-version-check (Join-Path $root 'backend') 'pyinstaller>=6.22,<7'
}

if (Test-Path $leftover) { Remove-Item -Recurse -Force $leftover }

# Small programs that go into the setup, each checked against the checksum published with its release.
$tools = Join-Path $build 'tools'
New-Item -ItemType Directory -Force $tools | Out-Null
foreach ($t in @(
        @{ Name = 'dovi_tool'; Version = '2.3.4'; Hash = '0d9733d311dfe49f9dca0c350f7e6d978182673d333c6f07f7365daf9e6c81eb' },
        @{ Name = 'hdr10plus_tool'; Version = '1.7.2'; Hash = '82b2d560073941b14c6511a431f429e33e134e5caefb60d7e8f6f6e6da8e16ba' })) {
    $name = "$($t.Name)-$($t.Version)-x86_64-pc-windows-msvc.zip"
    $zip = Join-Path $tools $name
    if (-not (Test-Path $zip)) {
        Write-Host "== Download $name"
        [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
        Invoke-WebRequest -UseBasicParsing "https://github.com/quietvoid/$($t.Name)/releases/download/$($t.Version)/$name" -OutFile $zip
    }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $t.Hash) { throw "$name is not the published file. Delete $zip and try again" }
    Expand-Archive $zip $tools -Force
}

$version = & $python -c 'import mediaopt; print(mediaopt.__version__)'
$parts = @([regex]::Matches($version, '\d+') | Select-Object -First 4 -ExpandProperty Value)
$numbers = ($parts + @('0', '0', '0', '0'))[0..3] -join ', '
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($numbers), prodvers=($numbers)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('FileDescription', 'Media Optimizer'), StringStruct('ProductName', 'Media Optimizer'),
    StringStruct('FileVersion', '$version'), StringStruct('ProductVersion', '$version'),
    StringStruct('LegalCopyright', 'Copyright (C) 2026 Amazing-Earth, GPL-3.0-or-later')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@ | Out-File (Join-Path $build 'version_info.txt') -Encoding utf8

$key = Test-Path (Join-Path $root 'packaging\opensubtitles.key')
Write-Host "OpenSubtitles app key: $(if ($key) { 'included' } else { 'none (see docs\OPENSUBTITLES.md)' })"
Invoke-Checked 'Build the program folder' {
    & $python -m PyInstaller --noconfirm --clean --distpath (Join-Path $build 'dist') --workpath (Join-Path $build 'work') (Join-Path $root 'packaging\mediaopt.spec')
}
$exe = Join-Path $build 'dist\MediaOptimizer\MediaOptimizer.exe'
$reported = & $exe --version
if ($reported -ne $version) { throw "the built program reports version '$reported' instead of '$version'" }
Write-Host "Program folder: $(Split-Path $exe)"
if ($AppOnly) { return }

if ($Test) { Invoke-Checked 'Build the test setup' { & $iscc /Qp '/DTest' "/DAppVersion=$version" (Join-Path $root 'packaging\installer.iss') }; return }

Invoke-Checked 'Build the installer' { & $iscc /Qp "/DAppVersion=$version" (Join-Path $root 'packaging\installer.iss') }
$setup = Get-Item (Join-Path $build "installer\MediaOptimizer-$version-setup.exe")
Write-Host ("Installer: {0} ({1:N0} MB)" -f $setup.FullName, ($setup.Length / 1MB))
