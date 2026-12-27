<#
.SYNOPSIS
  Safely deploy a custom UniXNU.efi (and optional unixnu.toml) to macos_esp via rooted Android ADB,
  always preserving the previous working UniXNU.efi as UniXNU.prev.efi for automatic UEFI fallback.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$EfiPath,
    [string]$TomlPath = '',
    [string]$Serial = '',
    [string]$AdbPath = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not $AdbPath) {
    $cmd = Get-Command adb -ErrorAction SilentlyContinue
    if ($cmd) {
        $AdbPath = $cmd.Source
    } elseif (Test-Path -LiteralPath 'D:\codex\tools\android-sdk\platform-tools\adb.exe') {
        $AdbPath = 'D:\codex\tools\android-sdk\platform-tools\adb.exe'
    } else {
        throw 'adb.exe not found in PATH; pass -AdbPath <path-to-adb.exe>'
    }
}

$ResolvedEfi = (Resolve-Path -LiteralPath $EfiPath).Path
$ExpEfiSha = (Get-FileHash -LiteralPath $ResolvedEfi -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Target EFI SHA-256: $ExpEfiSha"

$ExpTomlSha = ''
$ResolvedToml = ''
if ($TomlPath) {
    $ResolvedToml = (Resolve-Path -LiteralPath $TomlPath).Path
    $ExpTomlSha = (Get-FileHash -LiteralPath $ResolvedToml -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host "Target TOML SHA-256: $ExpTomlSha"
}

$AdbArgs = @()
if ($Serial) { $AdbArgs += @('-s', $Serial) }

$idOut = (& $AdbPath @AdbArgs shell 'su -c id') -join "`n"
if ($idOut -notmatch 'uid=0') {
    throw "ADB Root unavailable (enable KernelSU Shell temporarily). Output: $idOut"
}
Write-Host "ADB Root confirmed: $idOut"

$shLines = @(
    '#!/system/bin/sh',
    'set -eu',
    'MNT=/data/local/tmp/erhai_esp_mnt',
    'DEV=/dev/block/by-name/macos_esp',
    "EXP_EFI=$ExpEfiSha",
    "EXP_TOML=$ExpTomlSha",
    'mkdir -p "$MNT"',
    'if mount | grep -q "$MNT"; then umount "$MNT"; fi',
    'mount -t vfat -o rw "$DEV" "$MNT"',
    'DST_DIR="$MNT/EFI/UniXNU"',
    'if [ ! -f "$DST_DIR/UniXNU.efi" ]; then umount "$MNT"; echo "ERROR: UniXNU.efi missing"; exit 1; fi',
    'CUR_SHA=$(sha256sum "$DST_DIR/UniXNU.efi" | cut -d" " -f1)',
    'if [ "$CUR_SHA" != "$EXP_EFI" ]; then',
    '  cp "$DST_DIR/UniXNU.efi" "$DST_DIR/UniXNU.prev.efi"',
    '  echo "Backed up previous UniXNU.efi -> UniXNU.prev.efi ($CUR_SHA)"',
    'fi',
    'cp /data/local/tmp/UniXNU_custom.efi "$DST_DIR/UniXNU.efi"',
    'if [ -n "$EXP_TOML" ]; then cp /data/local/tmp/unixnu_custom.toml "$DST_DIR/unixnu.toml"; fi',
    'sync',
    'GOT_EFI=$(sha256sum "$DST_DIR/UniXNU.efi" | cut -d" " -f1)',
    'if [ "$GOT_EFI" != "$EXP_EFI" ]; then umount "$MNT"; echo "ERROR: EFI SHA mismatch"; exit 2; fi',
    'if [ -n "$EXP_TOML" ]; then',
    '  GOT_TOML=$(sha256sum "$DST_DIR/unixnu.toml" | cut -d" " -f1)',
    '  if [ "$GOT_TOML" != "$EXP_TOML" ]; then umount "$MNT"; echo "ERROR: TOML SHA mismatch"; exit 3; fi',
    'fi',
    'ls -la "$DST_DIR"',
    'umount "$MNT"',
    'rmdir "$MNT"',
    'echo "VERIFY_OK"'
)
$TempSh = Join-Path ([System.IO.Path]::GetTempPath()) "apply_erhai_theme_$PID.sh"
[System.IO.File]::WriteAllText($TempSh, ($shLines -join "`n") + "`n", (New-Object System.Text.UTF8Encoding($false)))

& $AdbPath @AdbArgs push $ResolvedEfi /data/local/tmp/UniXNU_custom.efi
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($ResolvedToml) {
    & $AdbPath @AdbArgs push $ResolvedToml /data/local/tmp/unixnu_custom.toml
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $AdbPath @AdbArgs push $TempSh /data/local/tmp/apply_erhai_theme.sh
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $AdbPath @AdbArgs shell 'su -c "sh /data/local/tmp/apply_erhai_theme.sh"'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $AdbPath @AdbArgs shell 'su -c "rm -f /data/local/tmp/UniXNU_custom.efi /data/local/tmp/unixnu_custom.toml /data/local/tmp/apply_erhai_theme.sh"'
Write-Host "Deployment verified! Remember to disable KernelSU Shell root access now." -ForegroundColor Green
