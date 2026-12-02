param(
    [ValidateSet('Install', 'Remove', 'Verify')]
    [string] $Action,
    [string] $GamePath
)

$ErrorActionPreference = 'Stop'
$patch = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Archive patch.json') -Raw | ConvertFrom-Json
$version = $patch.version

function Get-Hash([string] $Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
}

function Assert-GameClosed {
    if (Get-Process -Name Nioh3 -ErrorAction SilentlyContinue) {
        throw 'Close Nioh 3 completely and run this again.'
    }
}

if (!$Action) {
    Write-Host "No Samurai Arts Proficiency Glow or Trail v$version"
    $choice = Read-Host 'Enter I to install or R to remove'
    switch ($choice.Trim()) {
        'I' { $Action = 'Install' }
        'R' { $Action = 'Remove' }
        default { return }
    }
}

if (!$GamePath) {
    $steam = (Get-ItemProperty -LiteralPath 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath
    if ($steam) {
        $libraries = @($steam)
        $libraryFile = Join-Path $steam 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $libraryFile -PathType Leaf) {
            $vdf = Get-Content -LiteralPath $libraryFile -Raw
            $libraries += [regex]::Matches($vdf, '(?m)^\s*"path"\s+"([^"]+)"') |
                ForEach-Object { $_.Groups[1].Value.Replace('\\', '\') }
        }
        $found = @($libraries | ForEach-Object {
            $candidate = Join-Path $_ 'steamapps\common\Nioh3'
            if (Test-Path -LiteralPath (Join-Path $candidate 'Nioh3.exe') -PathType Leaf) {
                (Resolve-Path -LiteralPath $candidate).ProviderPath
            }
        } | Select-Object -Unique)
        if ($found.Count -eq 1) { $GamePath = $found[0] }
    }
    if (!$GamePath) {
        $GamePath = (Read-Host 'Enter the game folder containing Nioh3.exe').Trim().Trim('"')
    }
}

$GamePath = (Resolve-Path -LiteralPath $GamePath).ProviderPath
if (!(Test-Path -LiteralPath (Join-Path $GamePath 'Nioh3.exe') -PathType Leaf)) {
    throw 'Nioh3.exe is missing from the selected folder.'
}
$archive = Join-Path $GamePath 'archive\archive_03.bin'
$backup = "$archive.no-arts-v1.5.original"
$build = $patch.build
if ($Action -ne 'Verify') { Assert-GameClosed }

$currentHash = Get-Hash $archive
$upgrading = $Action -eq 'Install' -and $patch.upgrade -contains $currentHash
if ($currentHash -notin @($patch.original, $patch.patched) -and !$upgrading) {
    throw "Unsupported or modified archive_03.bin. This ZIP supports Steam build $build (2.02). The archive was left intact."
}
if ($Action -eq 'Verify') {
    if ($currentHash -ne $patch.patched) { throw "The v$version patch is absent." }
    Write-Host "Verified installed archive SHA-256 $currentHash"
    return
}
if ($Action -eq 'Install' -and $currentHash -eq $patch.patched) {
    Write-Host "v$version is already installed."
    return
}
if ($Action -eq 'Remove' -and $currentHash -eq $patch.original) {
    Write-Host 'The original archive is already active.'
    return
}

$hasBackup = Test-Path -LiteralPath $backup -PathType Leaf
if ($hasBackup -and (Get-Hash $backup) -ne $patch.original) {
    throw "The existing backup could not be verified. The archive was left intact. Backup path is $backup"
}
if ($Action -eq 'Install') {
    if ($upgrading -and !$hasBackup) {
        throw 'The original archive backup is required for this upgrade. Restore the original archive with Steam Verify Integrity, then retry.'
    }
    $folder = Split-Path -LiteralPath $archive
    if ((Get-Hash (Join-Path $folder 'lfm_order_03.bin')) -ne $patch.order -or
        (Get-Hash (Join-Path $folder 'load_inf_03.bin')) -ne $patch.loadInfo) {
        throw 'The archive indexes differ from the supported build. The archive was left intact.'
    }
} elseif (!$hasBackup) {
    throw 'The original archive backup is missing. Steam Verify Integrity can restore the game archive.'
}

$stage = "$archive.no-arts-$([Guid]::NewGuid().ToString('N')).tmp"
$swap = "$stage.previous"
try {
    if ($Action -eq 'Install') {
        $source = $archive
        if ($upgrading) { $source = $backup }
        $data = [IO.File]::ReadAllBytes($source)
        foreach ($range in $patch.ranges) {
            $hex = [string] $range.payload
            $bytes = [byte[]]::new($hex.Length / 2)
            for ($i = 0; $i -lt $bytes.Length; $i++) {
                $bytes[$i] = [Convert]::ToByte($hex.Substring($i * 2, 2), 16)
            }
            [Array]::Copy($bytes, 0, $data, [int] $range.offset, $bytes.Length)
        }
        [IO.File]::WriteAllBytes($stage, $data)
        $expected = $patch.patched
    } else {
        [IO.File]::Copy($backup, $stage)
        $expected = $patch.original
    }
    if ((Get-Hash $stage) -ne $expected) { throw 'The staged archive failed verification.' }
    Assert-GameClosed
    if ((Get-Hash $archive) -ne $currentHash) { throw 'The archive changed during setup.' }

    $previous = $swap
    if ($Action -eq 'Install' -and !$hasBackup) { $previous = $backup }
    [IO.File]::Replace($stage, $archive, $previous)
    if ((Get-Hash $archive) -ne $expected) {
        [IO.File]::Replace($previous, $archive, $stage)
        throw 'Verification after replacement failed. The previous archive was restored.'
    }
    if (Test-Path -LiteralPath $swap) { Remove-Item -LiteralPath $swap }
    if ($Action -eq 'Remove') {
        Write-Host 'Original archive restored and verified.'
    } else {
        Write-Host "v$version installed and verified. Original archive backup is $backup"
    }
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage }
}
