# Makes HandBrakeCLI, FFmpeg and MKVToolNix available to the service. Run by the installer as administrator.
# The service has its own account, so it cannot see programs installed only for one user.
# For each program: use one installed for all users, else copy the current user's, else ask winget.
param([Parameter(Mandatory)][string]$ToolsDir)
$ErrorActionPreference = 'Stop'

function Find-ForAllUsers([string]$Name) {
    $folders = [Environment]::GetEnvironmentVariable('Path', 'Machine') -split ';' |
        Where-Object { $_ -and $_ -notlike "$env:SystemDrive\Users\*" }
    $folders += "$env:ProgramFiles\WinGet\Links", "$env:ProgramFiles\HandBrake", "$env:ProgramFiles\HandBrakeCLI",
        "$env:ProgramFiles\ffmpeg\bin", 'C:\ffmpeg\bin', "$env:ProgramFiles\MKVToolNix"
    foreach ($folder in $folders) {
        $file = Join-Path ([Environment]::ExpandEnvironmentVariables($folder)) "$Name.exe"
        if (Test-Path -LiteralPath $file) { return $file }
    }
}

$failed = $false
foreach ($engine in @(
        @{ Id = 'HandBrake.HandBrake.CLI'; Files = @('HandBrakeCLI') },
        @{ Id = 'Gyan.FFmpeg'; Files = @('ffmpeg', 'ffprobe') },
        # Only needed to keep Dolby Vision and HDR10+ with a graphics card, so the app works without it.
        @{ Id = 'MoritzBunkus.MKVToolNix'; Files = @('mkvmerge', 'mkvpropedit'); Optional = $true })) {
    $missing = @($engine.Files | Where-Object {
            -not (Test-Path -LiteralPath (Join-Path $ToolsDir "$_.exe")) -and -not (Find-ForAllUsers $_) })
    if (-not $missing) { Write-Output "$($engine.Id): found"; continue }

    $mine = @($missing | ForEach-Object { Get-Command "$_.exe" -CommandType Application -ErrorAction SilentlyContinue |
                Select-Object -First 1 -ExpandProperty Source })
    if ($mine.Count -eq $missing.Count) {
        New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null
        # Copy what a winget link points to, not the link.
        foreach ($file in $mine) {
            $target = (Get-Item -LiteralPath $file).Target | Select-Object -First 1
            Copy-Item -LiteralPath $(if ($target) { $target } else { $file }) -Destination (Join-Path $ToolsDir (Split-Path $file -Leaf))
        }
        Write-Output "$($engine.Id): copied from this user's installation"
        continue
    }
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id $engine.Id --exact --source winget --scope machine --silent --disable-interactivity --accept-source-agreements --accept-package-agreements
        if ($LASTEXITCODE -eq 0) { Write-Output "$($engine.Id): installed"; continue }
    }
    Write-Output "$($engine.Id): could not be installed"
    if (-not $engine.Optional) { $failed = $true }
}
if ($failed) { exit 1 }
