<#
.SYNOPSIS
    Crea il pacchetto di produzione. Un comando, sempre gli stessi passi.

.DESCRIPTION
    Da lanciare cosi', da qualunque cartella:

        & "C:\Dev\Portale Novicrom\pacchetto.ps1"

    Fa sempre, nell'ordine:
      1. trova il checkout principale (dove stanno .venv, spec del wizard, doc);
      2. git fetch: impacchetta SEMPRE origin/release/prod aggiornato, mai un ramo locale stantio;
      3. controlla i prerequisiti (venv, PyInstaller, spec, doc, DB di test gia' migrato)
         e dice cosa manca invece di fallire a meta';
      4. toglie gli export temporanei rimasti dai tentativi falliti;
      5. lancia package-release.ps1 preso da origin/release/prod (non la copia locale,
         che puo' essere vecchia), in modalita' "solo commit": la cartella di lavoro
         con file di altre sessioni non conta e non serve -Force;
      6. verifica BUILD_INFO.json dentro lo zip (commit = origin/release/prod);
      7. stampa cosa fare al deploy: migrazioni nuove, collectstatic, wizard, tag.

.PARAMETER WithTests
    Esegue anche la test suite nel release guard (lento).

.PARAMETER NoAutoVersion
    Non alza la versione in automatico (per reimpacchettare lo stesso commit).
#>
param(
    [switch]$WithTests,
    [switch]$NoAutoVersion
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$Branch = "origin/release/prod"
$ProdBuildInfo = "\\NOVISQL\PortaleNovicrom\prod\current\BUILD_INFO.json"
$inizio = Get-Date

function Write-Passo([string]$n, [string]$testo) {
    Write-Host ""
    Write-Host "[$n/7] $testo" -ForegroundColor Cyan
}
function Write-Ok([string]$testo) { Write-Host "      OK  $testo" -ForegroundColor Green }
function Write-Nota([string]$testo) { Write-Host "      $testo" }
function Write-Avviso([string]$testo) { Write-Host "      !!  $testo" -ForegroundColor Yellow }
function Stop-Pacchetto([string]$testo) {
    Write-Host ""
    Write-Host "PACCHETTO NON CREATO: $testo" -ForegroundColor Red
    exit 1
}
function Invoke-Git {
    # Continue: in Windows PowerShell 5.1 lo stderr di git con "Stop" diventa un'eccezione.
    $ErrorActionPreference = "Continue"
    $out = & git -C $script:Repo @args 2>&1
    if ($LASTEXITCODE -ne 0) { Stop-Pacchetto "git $($args -join ' ') fallito: $out" }
    return $out
}

# ---------------------------------------------------------------------------
Write-Passo 1 "Checkout principale"
# Finestra con PATH vecchio o ridotto: git c'e' ma non si trova. Lo aggiungo al PATH
# di questo processo, cosi' vale anche per package-release.ps1 e gli script figli.
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    $cartelleGit = @(
        @($env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { $_ } | ForEach-Object { Join-Path $_ "Git\cmd" }
        if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "Programs\Git\cmd" }
    ) | Where-Object { Test-Path (Join-Path $_ "git.exe") }
    if (-not $cartelleGit) {
        Stop-Pacchetto "git non trovato: non e' nel PATH di questa finestra ne' in Program Files. Installa Git for Windows o apri una nuova finestra."
    }
    $env:Path = "$(@($cartelleGit)[0]);$env:Path"
    Write-Avviso "git non era nel PATH di questa finestra: uso $(@($cartelleGit)[0])\git.exe (apri una nuova finestra per sistemare)."
}
$primo = (& git -C $PSScriptRoot worktree list --porcelain 2>$null | Select-Object -First 1)
if (-not $primo -or -not $primo.StartsWith("worktree ")) { Stop-Pacchetto "non trovo il repository git a partire da $PSScriptRoot." }
$script:Repo = (Resolve-Path ($primo.Substring(9).Trim())).Path
Write-Ok $script:Repo

# ---------------------------------------------------------------------------
Write-Passo 2 "Aggiorno da GitHub (git fetch)"
Invoke-Git fetch origin --prune --quiet | Out-Null
$commitRamo = (Invoke-Git rev-parse $Branch | Out-String).Trim()
$versioneRamo = ((Invoke-Git show "${Branch}:VERSION" | Out-String).Trim()).TrimStart([char]0xFEFF)
Write-Ok "$Branch = $($commitRamo.Substring(0, 9)) (VERSION $versioneRamo)"
Write-Nota ((Invoke-Git log -1 --format="%s" $Branch | Out-String).Trim())

# Questo script e' aggiornato? (la copia nel checkout condiviso puo' essere vecchia)
$hashQui = (& git -C $script:Repo hash-object --path pacchetto.ps1 $PSCommandPath 2>$null | Out-String).Trim()
$hashRamo = (& git -C $script:Repo rev-parse --verify -q "${Branch}:pacchetto.ps1" 2>$null | Out-String).Trim()
if ($hashRamo -and $hashQui -and $hashQui -ne $hashRamo) {
    Write-Avviso "esiste una versione piu' nuova di pacchetto.ps1 in $Branch."
    Write-Avviso "Aggiorna il checkout: git -C `"$script:Repo`" merge --ff-only $Branch"
}

$prod = $null
try {
    if (Test-Path -LiteralPath $ProdBuildInfo) {
        $prod = Get-Content -LiteralPath $ProdBuildInfo -Raw | ConvertFrom-Json
        Write-Nota "In produzione ora: $($prod.version) @ $($prod.commit_short) (pacchetto del $(([datetime]$prod.built_at).ToString("dd/MM/yyyy HH:mm")))"
        if ($prod.commit -eq $commitRamo) {
            Write-Avviso "$Branch e' gia' quello in produzione: il pacchetto sarebbe identico."
        }
    } else {
        Write-Nota "BUILD_INFO di produzione non raggiungibile: salto il confronto."
    }
} catch {
    Write-Nota "BUILD_INFO di produzione non leggibile: salto il confronto."
}

# ---------------------------------------------------------------------------
Write-Passo 3 "Prerequisiti"
$mancano = @()
$venvPython = Join-Path $script:Repo ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) { $mancano += ".venv del progetto ($venvPython)" }

# Il wizard si ricostruisce solo se cambiano i suoi input (altrimenti cache): serve
# PyInstaller nel Python di sistema.
$pythonSistema = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonSistema) {
    $mancano += "python nel PATH (serve a ricostruire SetupWizard.exe)"
} else {
    & python -c "import PyInstaller" 2>$null
    if ($LASTEXITCODE -ne 0) { $mancano += "PyInstaller nel python di sistema (pip install pyinstaller)" }
}

foreach ($rel in @(
    "deployment\SetupWizard.spec",
    "doc\START_HERE.md",
    "doc\TESTING.md",
    "doc\ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $script:Repo $rel))) {
        $mancano += "$rel nel checkout principale (file non versionato, va rimesso a mano)"
    }
}
if ($mancano.Count -gt 0) {
    foreach ($m in $mancano) { Write-Host "      MANCA  $m" -ForegroundColor Red }
    Stop-Pacchetto "prerequisiti mancanti (vedi sopra)."
}
Write-Ok "venv, PyInstaller, spec e doc presenti"

# DB di test gia' migrato: senza, il release guard rifa' ~1100 migrazioni (40 min).
$cacheDb = Join-Path $script:Repo "django_app\.tmp_tests\package_export_runtime.sqlite3"
$mockupDb = "C:\Dev\pn-mockup-db\db_base.sqlite3"
if (Test-Path -LiteralPath $cacheDb) {
    Write-Ok "DB di test gia' migrato presente"
} elseif (Test-Path -LiteralPath $mockupDb) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $cacheDb) | Out-Null
    Copy-Item -LiteralPath $mockupDb -Destination $cacheDb -Force
    Write-Ok "DB di test preparato da $mockupDb"
} else {
    Write-Avviso "nessun DB di test gia' migrato: il primo giro del release guard sara' lungo (fino a 40 min)."
}

# ---------------------------------------------------------------------------
Write-Passo 4 "Pulizia dei tentativi precedenti"
& git -C $script:Repo worktree prune 2>$null | Out-Null
$temp = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd('\')
$limite = (Get-Date).AddHours(-2)
$tolti = 0
$righe = @(& git -C $script:Repo worktree list --porcelain 2>$null | Where-Object { $_ -like "worktree *" })
foreach ($riga in $righe) {
    $percorso = $riga.Substring(9).Trim() -replace '/', '\'
    if ((Split-Path -Leaf $percorso) -notlike "pn-pkg-*") { continue }
    if (-not $percorso.StartsWith($temp, [System.StringComparison]::OrdinalIgnoreCase)) { continue }
    # Solo quelli vecchi: uno recente puo' essere un pacchetto in corso in un'altra finestra.
    if ((Test-Path -LiteralPath $percorso) -and (Get-Item -LiteralPath $percorso).LastWriteTime -gt $limite) { continue }
    & git -C $script:Repo worktree remove --force $percorso 2>$null | Out-Null
    if (Test-Path -LiteralPath $percorso) {
        Remove-Item -LiteralPath $percorso -Recurse -Force -ErrorAction SilentlyContinue
    }
    $tolti++
}
& git -C $script:Repo worktree prune 2>$null | Out-Null
Write-Ok "export temporanei rimossi: $tolti"

# ---------------------------------------------------------------------------
Write-Passo 5 "Creazione del pacchetto"
# Script di packaging preso dal ramo che si impacchetta, non dalla copia locale.
$cartellaScript = Join-Path $temp ("pn-pkgscript-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $cartellaScript | Out-Null
$zipScript = Join-Path $cartellaScript "scripts.zip"
Invoke-Git archive --format=zip -o $zipScript $Branch deployment/scripts | Out-Null
Expand-Archive -LiteralPath $zipScript -DestinationPath $cartellaScript -Force
$packager = Join-Path $cartellaScript "deployment\scripts\package-release.ps1"
if (-not (Select-String -LiteralPath $packager -Pattern "SoloBranch" -Quiet)) {
    Remove-Item -LiteralPath $cartellaScript -Recurse -Force -ErrorAction SilentlyContinue
    Stop-Pacchetto "package-release.ps1 in $Branch e' troppo vecchio per questo comando (manca -SoloBranch)."
}

$argomenti = @{ Branch = $Branch; RepoRoot = $script:Repo; SoloBranch = $true }
if ($WithTests) { $argomenti["WithTests"] = $true }
if ($NoAutoVersion) { $argomenti["NoAutoVersion"] = $true }

$uscita = @()
$codice = 0
try {
    & $packager @argomenti | Tee-Object -Variable uscita | Out-Host
    $codice = $LASTEXITCODE
} catch {
    Write-Host $_ -ForegroundColor Red
    $codice = 1
} finally {
    Remove-Item -LiteralPath $cartellaScript -Recurse -Force -ErrorAction SilentlyContinue
}

$zip = @($uscita | ForEach-Object { "$_".Trim() } | Where-Object { $_ -like "*.zip" -and (Test-Path -LiteralPath $_) }) | Select-Object -Last 1
if (-not $zip) {
    Stop-Pacchetto "package-release.ps1 si e' fermato (codice $codice): il motivo e' nelle righe ERROR qui sopra."
}

# ---------------------------------------------------------------------------
Write-Passo 6 "Verifica del pacchetto"
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archivio = [System.IO.Compression.ZipFile]::OpenRead($zip)
try {
    $voce = $archivio.GetEntry("BUILD_INFO.json")
    if (-not $voce) { Stop-Pacchetto "BUILD_INFO.json non c'e' nello zip $zip." }
    $lettore = New-Object System.IO.StreamReader($voce.Open())
    $info = $lettore.ReadToEnd() | ConvertFrom-Json
    $lettore.Close()
} finally {
    $archivio.Dispose()
}
# La versione automatica puo' aver aggiunto il commit di bump: confronto col ramo di adesso.
$commitFinale = (Invoke-Git rev-parse $Branch | Out-String).Trim()
if (-not $info.commit) { Stop-Pacchetto "BUILD_INFO.json senza commit: pacchetto non tracciabile. Non deployarlo." }
if ($info.commit -ne $commitFinale) {
    & git -C $script:Repo merge-base --is-ancestor $info.commit $commitFinale 2>$null
    if ($LASTEXITCODE -ne 0) {
        Stop-Pacchetto "lo zip contiene $($info.commit_short), che non fa parte di $Branch ($($commitFinale.Substring(0, 9))). Non deployarlo."
    }
    $nuovi = (Invoke-Git rev-list --count "$($info.commit)..$commitFinale" | Out-String).Trim()
    Write-Avviso "$Branch e' avanzato mentre creavo il pacchetto: $nuovi commit nuovi NON sono nello zip."
    Write-Avviso "Il pacchetto e' valido ($($info.commit_short)); rilancia pacchetto.ps1 se vuoi includerli."
}
$commitPacchetto = $info.commit
if ($info.dirty) { Stop-Pacchetto "BUILD_INFO dice dirty=true: pacchetto non tracciabile. Non deployarlo." }
Write-Ok "BUILD_INFO: versione $($info.version), commit $($info.commit_short), pulito"

# ---------------------------------------------------------------------------
Write-Passo 7 "Cosa fare al deploy"
$base = $null
if ($prod -and $prod.commit) {
    & git -C $script:Repo cat-file -e "$($prod.commit)^{commit}" 2>$null
    if ($LASTEXITCODE -eq 0) { $base = $prod.commit }
}
if ($base) {
    $cambiati = @(Invoke-Git diff --name-only "$base" "$commitPacchetto")
    $migrazioni = @(Invoke-Git diff --name-only --diff-filter=A "$base" "$commitPacchetto" -- "django_app/*/migrations/0*.py")
    $statici = @($cambiati | Where-Object { $_ -match '(^|/)static/' })
    $wizard = @($cambiati | Where-Object { $_ -eq "deployment/setup_wizard.py" })
    $nCommit = (Invoke-Git rev-list --count "$base..$commitPacchetto" | Out-String).Trim()
    Write-Nota "Rispetto alla produzione ($($prod.commit_short)): $nCommit commit, $($cambiati.Count) file."
    if ($migrazioni.Count -gt 0) {
        $perApp = $migrazioni | ForEach-Object { ($_ -split '/')[1] } | Group-Object | ForEach-Object { "$($_.Name) ($($_.Count))" }
        Write-Avviso "MIGRAZIONI nuove: $($migrazioni.Count) -> $($perApp -join ', ')"
    } else {
        Write-Nota "Migrazioni nuove: nessuna"
    }
    if ($statici.Count -gt 0) { Write-Avviso "STATIC cambiati ($($statici.Count) file): collectstatic" } else { Write-Nota "Static: invariati" }
    if ($wizard.Count -gt 0) {
        $rigaWizard = @($uscita | ForEach-Object { "$_" } | Where-Object { $_ -match 'Wizard:\s+(\S.*\.exe)\s*$' }) | Select-Object -Last 1
        $wizardExe = if ($rigaWizard -match 'Wizard:\s+(\S.*\.exe)\s*$') { $Matches[1] } else { "(non trovato)" }
        Write-Avviso "setup_wizard.py cambiato: usa $wizardExe"
    }
} else {
    Write-Nota "Commit di produzione non noto: controlla a mano migrazioni e static."
}

$durata = [int]((Get-Date) - $inizio).TotalMinutes
Write-Host ""
Write-Host "PACCHETTO PRONTO ($durata min)" -ForegroundColor Green
Write-Host "  $zip"
Write-Host ""
Write-Host "Dopo il deploy:"
Write-Host "  1. controlla $ProdBuildInfo -> commit $($info.commit_short)"
Write-Host "  2. git -C `"$script:Repo`" tag prod-v$($info.version) $($info.commit_short); git -C `"$script:Repo`" push origin prod-v$($info.version)"
