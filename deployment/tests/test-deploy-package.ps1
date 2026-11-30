#Requires -Version 5.1
# Test delle funzioni di deploy-release.ps1 e register-backup-tasks.ps1 sul pacchetto di release
# (_lib.ps1: Copy-ReleasePackageToShared, Remove-OldReleasePackages, Get-ReleaseInfoValue,
# Get-LogTaskRecoveryWarning). Solo cartelle temporanee e file sintetici: nessun deploy, nessun task.
#   .\test-deploy-package.ps1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$scripts = Join-Path (Split-Path $PSScriptRoot -Parent) 'scripts'
. (Join-Path $scripts '_lib.ps1')
$failures = 0
function Check([string]$Name, [scriptblock]$Body) {
    try { & $Body; Write-Host "OK   $Name" -ForegroundColor Green }
    catch { $script:failures++; Write-Host "FAIL $Name - $_" -ForegroundColor Red }
}
function New-TempDir {
    $d = Join-Path ([System.IO.Path]::GetTempPath()) ("pn-pkg-test-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $d -Force | Out-Null
    return $d
}
function New-FakeZip([string]$Dir, [string]$Name, [string]$Content = "contenuto sintetico") {
    New-Item -ItemType Directory -Path $Dir -Force | Out-Null
    $p = Join-Path $Dir $Name
    [System.IO.File]::WriteAllText($p, $Content)
    return $p
}

Check "parsing degli script" {
    foreach ($f in '_lib.ps1', 'deploy-release.ps1', 'register-backup-tasks.ps1') {
        $tokens = $null; $errs = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $scripts $f), [ref]$tokens, [ref]$errs)
        if (@($errs).Count) { throw "${f}: $($errs[0].Message)" }
    }
}

Check "deploy-release copia il pacchetto e scrive PACKAGE_SHA256" {
    $text = Get-Content -LiteralPath (Join-Path $scripts 'deploy-release.ps1') -Raw
    foreach ($needle in 'Copy-ReleasePackageToShared', 'PACKAGE_SHA256=', 'Remove-OldReleasePackages', 'shared\packages') {
        if ($text -notlike "*$needle*") { throw "manca $needle" }
    }
}

Check "copia verificata in shared\packages" {
    $tmp = New-TempDir
    try {
        $src = New-FakeZip (Join-Path $tmp 'pc-sviluppo') 'portale-novicrom-v9.9.9-20260101_010101.zip' 'zip di prova'
        $packages = Join-Path $tmp 'shared\packages'
        $r = Copy-ReleasePackageToShared -PackagePath $src -PackagesDir $packages
        if (-not $r.Copied) { throw 'doveva copiare' }
        if ($r.Path -ne (Join-Path $packages 'portale-novicrom-v9.9.9-20260101_010101.zip')) { throw "percorso $($r.Path)" }
        if ($r.Sha256 -ne (Get-FileHash -LiteralPath $r.Path -Algorithm SHA256).Hash.ToLowerInvariant()) { throw 'hash diverso' }
        if ($r.Sha256 -notmatch '^[0-9a-f]{64}$') { throw 'hash non in minuscolo' }
        if (Test-Path -LiteralPath "$($r.Path).part") { throw 'file .part rimasto' }
        if (-not (Test-Path -LiteralPath $src)) { throw 'la sorgente non va toccata' }
        # secondo giro: stesso contenuto, nessuna copia
        $again = Copy-ReleasePackageToShared -PackagePath $src -PackagesDir $packages
        if ($again.Copied -or $again.Path -ne $r.Path) { throw 'secondo giro: non doveva ricopiare' }
        # pacchetto gia' in shared\packages: resta dov'e'
        $same = Copy-ReleasePackageToShared -PackagePath $r.Path -PackagesDir $packages
        if ($same.Copied -or $same.Path -ne $r.Path) { throw 'pacchetto gia sul posto: non doveva copiare' }
        # stesso nome, contenuto diverso: la copia viene sostituita
        [System.IO.File]::WriteAllText($src, 'zip di prova, seconda versione')
        $new = Copy-ReleasePackageToShared -PackagePath $src -PackagesDir $packages
        if (-not $new.Copied -or $new.Sha256 -eq $r.Sha256) { throw 'contenuto nuovo non copiato' }
    } finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

Check "retention: ultimi 5 piu' attivo e nuovo, hotfix intoccati" {
    $tmp = New-TempDir
    try {
        $names = 1..8 | ForEach-Object { "portale-novicrom-v1.$_.0-2026010${_}_010101.zip" }
        foreach ($n in $names) { [void](New-FakeZip $tmp $n) }
        # 1.10.0 e' piu' recente di 1.9.x anche se in ordine alfabetico viene prima
        [void](New-FakeZip $tmp 'portale-novicrom-v1.10.0-20260201_010101.zip')
        [void](New-FakeZip $tmp 'hotfix-v1.1.0-abcdef12-20260101_020202.zip')
        [void](New-FakeZip $tmp 'appunti.txt')
        $active = Join-Path 'D:\altrove' $names[0]      # la release attiva usa il pacchetto piu' vecchio
        $removed = @(Remove-OldReleasePackages -PackagesDir $tmp -Keep 5 -AlwaysKeep @($active, ''))
        $left = @(Get-ChildItem -LiteralPath $tmp -File | ForEach-Object { $_.Name })
        if ($removed.Count -ne 3) { throw "eliminati $($removed.Count): $($removed -join ', ')" }
        foreach ($keep in $names[0], $names[4], $names[7], 'portale-novicrom-v1.10.0-20260201_010101.zip',
                 'hotfix-v1.1.0-abcdef12-20260101_020202.zip', 'appunti.txt') {
            if ($left -notcontains $keep) { throw "eliminato per errore: $keep" }
        }
        foreach ($gone in $names[1], $names[2], $names[3]) {
            if ($left -contains $gone) { throw "non eliminato: $gone" }
        }
        if (@(Remove-OldReleasePackages -PackagesDir (Join-Path $tmp 'non-esiste')).Count -ne 0) { throw 'cartella assente' }
    } finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

Check "lettura di .release_info" {
    $tmp = New-TempDir
    try {
        Set-Content -LiteralPath (Join-Path $tmp '.release_info') -Encoding UTF8 -Value @(
            'RELEASE_TAG=20260101_010101', 'PACKAGE=C:\x\shared\packages\portale-novicrom-v9.9.9-20260101_010101.zip',
            ('PACKAGE_SHA256=' + ('a' * 64)))
        if ((Get-ReleaseInfoValue -ReleaseDir $tmp -Key 'PACKAGE') -notlike '*portale-novicrom-v9.9.9*') { throw 'PACKAGE' }
        if ((Get-ReleaseInfoValue -ReleaseDir $tmp -Key 'PACKAGE_SHA256') -ne ('a' * 64)) { throw 'PACKAGE_SHA256' }
        if ((Get-ReleaseInfoValue -ReleaseDir $tmp -Key 'ASSENTE') -ne '') { throw 'chiave assente' }
        if ((Get-ReleaseInfoValue -ReleaseDir '' -Key 'PACKAGE') -ne '') { throw 'release assente' }
    } finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

Check "avviso task LOG con recovery SIMPLE" {
    $all = Get-LogTaskRecoveryWarning -RecoveryModels @{ 'HUB_PROVA' = 'SIMPLE'; 'HUB_PROVA_LOG' = 'simple' }
    if ($all -notlike '*Recovery SIMPLE su HUB_PROVA, HUB_PROVA_LOG*' -or $all -notlike '*hub_backup_set_recovery*') { throw "tutti SIMPLE: $all" }
    $some = Get-LogTaskRecoveryWarning -RecoveryModels @{ 'HUB_PROVA' = 'FULL'; 'HUB_PROVA_LOG' = 'SIMPLE' }
    if ($some -notlike '*HUB_PROVA_LOG*' -or $some -like '*HUB_PROVA,*') { throw "misto: $some" }
    if ((Get-LogTaskRecoveryWarning -RecoveryModels @{ 'HUB_PROVA' = 'FULL' }) -ne '') { throw 'FULL non deve avvisare' }
    if ((Get-LogTaskRecoveryWarning -RecoveryModels @{}) -ne '') { throw 'nessun dato non deve avvisare' }
}

Check "avviso task OFFSITE senza copia fuori sede configurata" {
    $none = Get-OffsiteTaskWarning -Backend ''
    if ($none -notlike '*BACKUP_OFFSITE_BACKEND non impostato*') { throw "vuoto: $none" }
    $unc = Get-OffsiteTaskWarning -Backend ' UNC '
    if ($unc -notlike '*non e'' immutabile*') { throw "unc: $unc" }
    if ((Get-OffsiteTaskWarning -Backend 'azure') -ne '') { throw 'azure non deve avvisare' }
    if ((Get-OffsiteTaskWarning -Backend '"Azure"') -ne '') { throw 'azure fra virgolette non deve avvisare' }
    if ((Get-OffsiteTaskWarning -Backend 'altro') -notlike '*non e'' un backend previsto*') { throw 'backend sconosciuto' }
}

Check "task OFFSITE e DRILL-OFFSITE in register-backup-tasks.ps1" {
    $src = Get-Content -LiteralPath (Join-Path $scripts 'register-backup-tasks.ps1') -Raw
    if ($src -notmatch '\[switch\]\$IncludeOffsite') { throw 'manca -IncludeOffsite' }
    if ($src -notmatch 'Kind = "OFFSITE"; Args = "hub_backup --type offsite --env \$Environment"; At = "06:30"; Schedule = "Weekly"') { throw 'task OFFSITE domenica 06:30' }
    if ($src -notmatch 'Kind = "DRILL-OFFSITE"; Args = "hub_restore_drill --from-offsite --first-sunday') { throw 'task DRILL-OFFSITE' }
}

if ($failures) { Write-Host "$failures test falliti" -ForegroundColor Red; exit 1 }
Write-Host "Tutti i test superati" -ForegroundColor Green
exit 0
