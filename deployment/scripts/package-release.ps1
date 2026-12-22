<#
.SYNOPSIS
    Crea un pacchetto release (.zip) del progetto Portale Novicrom.
    Da eseguire sul PC di sviluppo prima di ogni deploy.

.DESCRIPTION
    - Legge la versione dal file VERSION (single source of truth)
    - Fallback legacy: config/app_version.py, poi config/settings/base.py
    - PRE-FLIGHT: fallisce se il working tree e' sporco (quei file non sono in nessun
      commit) o se il branch corrente ha commit assenti dal branch di export (quei
      commit non entreranno nel pacchetto). Bypass esplicito con -Force.
    - Scrive BUILD_INFO.json alla radice del pacchetto: commit/branch esportati,
      data, autore, e la traccia di quanto lavoro e' rimasto fuori
    - Crea uno zip con timestamp: portale-novicrom-vX.Y.Z-YYYYMMDD_HHmmss.zip
    - Esclude file non necessari per la produzione
    - Salva lo zip in shared\packages\ (se esiste) o nella directory corrente

.PARAMETER SourcePath
    Root del progetto Django. Default: directory padre di questo script (repo root).

.PARAMETER OutputDir
    Directory dove salvare lo zip. Default: C:\PortaleNovicrom\shared\packages\ o .\releases\

.PARAMETER VersionOverride
    Forza una versione specifica invece di leggerla dal codice (es. "0.8.6")

.PARAMETER NoAutoVersion
    Salta la versione automatica. Di default, impacchettando release/prod, se dall'ultimo
    bump sono entrati commit, tools/versione_automatica.py alza la versione (minore con
    commit feat o migrazioni nuove, altrimenti patch) e pusha il bump su release/prod e main.

.PARAMETER Force
    Bypassa i controlli pre-flight ed e' obbligatorio con -FromWorkingTree.
    Il pacchetto risultante e' dichiarato non tracciabile in BUILD_INFO.json.

.EXAMPLE
    .\package-release.ps1
    .\package-release.ps1 -OutputDir "D:\Releases"
    .\package-release.ps1 -VersionOverride "0.8.6"
    .\package-release.ps1 -FromWorkingTree -Force   # emergenza, non scorciatoia
#>

param(
    [string]$SourcePath = "",
    [string]$OutputDir  = "",
    [string]$VersionOverride = "",
    # Branch da impacchettare. Di DEFAULT si impacchetta la linea di release, NON
    # la cartella di lavoro: quest'ultima puo' essere su un branch qualsiasi e avere
    # modifiche non committate (e' gia' successo di spedire in prod la versione sbagliata).
    [string]$Branch = "release/prod",
    # Vecchio comportamento: impacchetta la cartella di lavoro cosi' com'e' (WIP incluso).
    # Richiede -Force: e' un'emergenza, non una scorciatoia.
    [switch]$FromWorkingTree,
    # Bypassa i controlli pre-flight (working tree sporco, commit non presenti nel
    # branch di export) e abilita -FromWorkingTree. Volontario e rumoroso.
    [switch]$Force,
    # -WithTests passa -WithTests al release_guard per eseguire la test suite.
    # Di default i test sono saltati. Specificare per release con validazione completa.
    [switch]$WithTests,
    # Non alzare la versione in automatico (tools/versione_automatica.py): impacchetta
    # la versione gia' scritta in VERSION. Da usare per reimpacchettare lo stesso commit.
    [switch]$NoAutoVersion,
    # Checkout da cui prendere .venv, artefatti non versionati (spec, doc) e cache del
    # DB di test. Default: la radice del repo che contiene questo script. Lo passa
    # pacchetto.ps1, che lancia una copia fresca dello script presa da origin/release/prod.
    [string]$RepoRoot = "",
    # Impacchetta solo il commit del branch: non confronta la cartella di lavoro
    # (file non committati, commit del branch corrente), che col pacchetto non
    # c'entra. Lo usa pacchetto.ps1; BUILD_INFO resta pulito e tracciabile.
    [switch]$SoloBranch
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_lib.ps1"

# ---------------------------------------------------------------------------
# Export temporaneo del branch: definito subito, cosi' la pulizia e' disponibile
# da ogni punto dello script (in PowerShell `trap` NON scatta su `exit`, quindi
# la chiamiamo esplicitamente prima di ogni uscita d'errore: niente cartelle in giro).
# ---------------------------------------------------------------------------
$script:RepoRoot = if ($RepoRoot) { (Resolve-Path $RepoRoot).Path } else { (Resolve-Path "$PSScriptRoot\..\.." -ErrorAction SilentlyContinue).Path }
$script:ExportWorktree = $null

function Remove-ExportWorktree {
    if ($script:ExportWorktree -and (Test-Path $script:ExportWorktree)) {
        & git -C $script:RepoRoot worktree remove --force "$script:ExportWorktree" 2>$null | Out-Null
        if (Test-Path $script:ExportWorktree) {
            Remove-Item -LiteralPath $script:ExportWorktree -Recurse -Force -ErrorAction SilentlyContinue
        }
        & git -C $script:RepoRoot worktree prune 2>$null | Out-Null
        Write-Log "Export temporaneo del branch rimosso." "INFO"
        $script:ExportWorktree = $null
    }
}
trap { Remove-ExportWorktree; break }

function Test-IsExcludedByWizardBundleRules {
    param(
        [string]$BaseDir,
        [System.IO.FileInfo]$File,
        [string[]]$ExcludeDirNames,
        [string[]]$ExcludeFilePatterns
    )

    $normalizedBaseDir = [System.IO.Path]::GetFullPath($BaseDir).TrimEnd('\', '/')
    $normalizedFilePath = [System.IO.Path]::GetFullPath($File.FullName)
    if ($normalizedFilePath.StartsWith($normalizedBaseDir, [System.StringComparison]::OrdinalIgnoreCase)) {
        $relativePath = $normalizedFilePath.Substring($normalizedBaseDir.Length).TrimStart('\', '/')
    } else {
        $relativePath = $File.Name
    }
    $pathSegments = $relativePath -split '[\\/]'

    if ($pathSegments.Count -gt 1) {
        $lastDirectoryIndex = $pathSegments.Count - 2
        foreach ($segment in $pathSegments[0..$lastDirectoryIndex]) {
            if ($ExcludeDirNames -contains $segment) {
                return $true
            }
        }
    }

    foreach ($pattern in $ExcludeFilePatterns) {
        if ($File.Name -like $pattern) {
            return $true
        }
    }

    return $false
}

function Resolve-SetupWizardBuildPython {
    param([string]$RootPath)

    foreach ($candidate in @(
        (Join-Path $RootPath ".venv\Scripts\python.exe"),
        (Join-Path $RootPath "venv\Scripts\python.exe")
    )) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }

    if (Get-Command python -ErrorAction SilentlyContinue) {
        return "python"
    }

    return $null
}

function Get-SetupWizardNewestTrigger {
    param([string]$RootPath)

    $bundleRulesPath = Join-Path $RootPath "deployment\setup_wizard_bundle_rules.json"
    if (-not (Test-Path -LiteralPath $bundleRulesPath)) {
        throw "setup_wizard_bundle_rules.json non trovato: $bundleRulesPath"
    }

    $triggerFiles = [System.Collections.Generic.List[System.IO.FileInfo]]::new()
    foreach ($path in @(
        (Join-Path $RootPath "VERSION"),
        (Join-Path $RootPath "deployment\setup_wizard.py"),
        (Join-Path $RootPath "deployment\SetupWizard.spec"),
        $bundleRulesPath
    )) {
        if (Test-Path -LiteralPath $path) {
            $triggerFiles.Add((Get-Item -LiteralPath $path))
        }
    }

    foreach ($directory in @(
        (Join-Path $RootPath "deployment\scripts"),
        (Join-Path $RootPath "deployment\config")
    )) {
        if (Test-Path -LiteralPath $directory) {
            foreach ($file in (Get-ChildItem -LiteralPath $directory -File -Recurse -ErrorAction SilentlyContinue)) {
                $triggerFiles.Add($file)
            }
        }
    }

    # django_app/ escluso intenzionalmente dai trigger del wizard:
    # gli aggiornamenti applicativi usano il pacchetto zip + deploy-release.ps1,
    # non richiedono la rebuild del wizard (riservato alle installazioni fresh).

    if ($triggerFiles.Count -eq 0) {
        throw "Nessun trigger valido trovato per SetupWizard.exe"
    }

    return $triggerFiles | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
}

# Cache del wizard: la build (~2,5 min) serve solo quando cambiano i suoi input.
# Chiave = hash git degli input (gli stessi trigger del release guard) nel commit esportato.
$script:WizardCacheDir = Join-Path $env:LOCALAPPDATA "PortaleNovicrom\wizard-cache"
$script:WizardExeFinale = $null

function Get-SetupWizardCacheKey {
    param([string]$RootPath)
    $parti = @()
    foreach ($rel in @("VERSION", "deployment/setup_wizard.py", "deployment/SetupWizard.spec",
                       "deployment/setup_wizard_bundle_rules.json", "deployment/scripts", "deployment/config")) {
        $h = (& git -C $RootPath rev-parse --verify -q "HEAD:$rel" 2>$null | Out-String).Trim()
        $parti += "$rel=$h"
    }
    $spec = Join-Path $RootPath "deployment\SetupWizard.spec"
    if (Test-Path -LiteralPath $spec) { $parti += "spec=" + (Get-FileHash -LiteralPath $spec -Algorithm SHA1).Hash }
    if (& git -C $RootPath status --porcelain -- deployment VERSION 2>$null) { return $null }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes(($parti -join "\n"))
    $sha = [System.Security.Cryptography.SHA1]::Create()
    return (($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString("x2") }) -join "").Substring(0, 16)
}

function Invoke-SetupWizardRebuildIfNeeded {
    param([string]$RootPath)

    $cacheKey = $null
    if ($script:ExportWorktree) { $cacheKey = Get-SetupWizardCacheKey -RootPath $RootPath }
    $cacheExe = if ($cacheKey) { Join-Path $script:WizardCacheDir "SetupWizard-$cacheKey.exe" } else { $null }
    $distExe = Join-Path $RootPath "deployment\dist\SetupWizard.exe"
    if ($cacheExe -and (Test-Path -LiteralPath $cacheExe)) {
        New-Item -ItemType Directory -Force -Path (Split-Path $distExe) | Out-Null
        Copy-Item -LiteralPath $cacheExe -Destination $distExe -Force
        (Get-Item -LiteralPath $distExe).LastWriteTimeUtc = [DateTime]::UtcNow
        $script:WizardExeFinale = $cacheExe
        Write-Log "SetupWizard.exe dalla cache (input del wizard invariati): niente build." "INFO"
        return
    }
    Invoke-SetupWizardBuild -RootPath $RootPath
    if ($cacheExe -and (Test-Path -LiteralPath $distExe)) {
        New-Item -ItemType Directory -Force -Path $script:WizardCacheDir | Out-Null
        Copy-Item -LiteralPath $distExe -Destination $cacheExe -Force
        $script:WizardExeFinale = $cacheExe
        Get-ChildItem -LiteralPath $script:WizardCacheDir -Filter "SetupWizard-*.exe" |
            Sort-Object LastWriteTimeUtc -Descending | Select-Object -Skip 3 |
            Remove-Item -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-SetupWizardBuild {
    param([string]$RootPath)

    $wizardExePath = Join-Path $RootPath "deployment\dist\SetupWizard.exe"
    $newestTrigger = Get-SetupWizardNewestTrigger -RootPath $RootPath
    $wizardFreshnessGrace = [TimeSpan]::FromMinutes(2)
    $shouldBuild = $false

    if (-not (Test-Path -LiteralPath $wizardExePath)) {
        Write-Log "SetupWizard.exe mancante: avvio build automatica." "WARN"
        $shouldBuild = $true
    } else {
        $wizardExeInfo = Get-Item -LiteralPath $wizardExePath
        $wizardStaleness = $newestTrigger.LastWriteTimeUtc - $wizardExeInfo.LastWriteTimeUtc
        if ($wizardStaleness -gt $wizardFreshnessGrace) {
            Write-Log (
                "SetupWizard.exe obsoleto rispetto a $($newestTrigger.FullName) " +
                "(exe=$($wizardExeInfo.LastWriteTimeUtc.ToString('u')), trigger=$($newestTrigger.LastWriteTimeUtc.ToString('u')))."
            ) "WARN"
            $shouldBuild = $true
        } else {
            Write-Log "SetupWizard.exe gia allineato ai trigger del bundle." "INFO"
        }
    }

    if (-not $shouldBuild) {
        return
    }

    $pythonExe = Resolve-SetupWizardBuildPython -RootPath $RootPath
    if (-not $pythonExe) {
        Write-Log "Python non trovato: impossibile rigenerare SetupWizard.exe." "ERROR"
        Remove-ExportWorktree
        exit 1
    }

    $deploymentDir = Join-Path $RootPath "deployment"
    Write-Log "Rigenerazione automatica di SetupWizard.exe..." "STEP"
    Push-Location $deploymentDir
    try {
        $pyInstallerBootstrapDir = Join-Path $RootPath "deployment\pyinstaller_bootstrap"
        if (-not (Test-Path -LiteralPath $pyInstallerBootstrapDir)) {
            Write-Log "Bootstrap PyInstaller non trovato: $pyInstallerBootstrapDir" "ERROR"
            Remove-ExportWorktree
            exit 1
        }

        # On some Windows 11 workstations, Python 3.13's platform.system()
        # stalls inside a Win32_Processor WMI lookup. PyInstaller imports
        # platform during startup. Inject a local sitecustomize so parent and
        # child interpreters all fall back to environment variables instead.
        $previousPythonPath = $env:PYTHONPATH
        try {
            if ([string]::IsNullOrWhiteSpace($previousPythonPath)) {
                $env:PYTHONPATH = $pyInstallerBootstrapDir
            } else {
                $env:PYTHONPATH = "$pyInstallerBootstrapDir;$previousPythonPath"
            }
            & $pythonExe -m PyInstaller SetupWizard.spec --noconfirm
        } finally {
            if ($null -eq $previousPythonPath) {
                Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
            } else {
                $env:PYTHONPATH = $previousPythonPath
            }
        }
        if ($LASTEXITCODE -ne 0) {
            Write-Log "Build di SetupWizard.exe fallita con exit code $LASTEXITCODE." "ERROR"
            Remove-ExportWorktree
            exit 1
        }
    } finally {
        Pop-Location
    }

    if (-not (Test-Path -LiteralPath $wizardExePath)) {
        Write-Log "Build completata ma SetupWizard.exe non e stato generato." "ERROR"
        Remove-ExportWorktree
        exit 1
    }

    $rebuiltWizard = Get-Item -LiteralPath $wizardExePath
    Write-Log "SetupWizard.exe rigenerato: $($rebuiltWizard.LastWriteTimeUtc.ToString('u'))" "SUCCESS"
}

# ---------------------------------------------------------------------------
# PRE-FLIGHT: il pacchetto deve corrispondere a un commit del branch di release.
#
# Il packager NON esporta la cartella di lavoro: esporta $Branch. Il rischio quindi
# non e' spedire in prod codice sporco — e' che il lavoro NON ci arrivi mai, e che
# la divergenza si scopra al deploy. Due controlli, entrambi bypassabili con -Force:
#
#   Check A — working tree sporco: quei file non sono in NESSUN commit.
#   Check B — commit sul branch corrente assenti da $Branch: esistono, ma non nel pacchetto.
#
# Ritorna un oggetto con la traccia forense che finisce in BUILD_INFO.json.
# ---------------------------------------------------------------------------
function Invoke-PackagingPreflight {
    param(
        [string]$RepoRoot,
        [string]$ExportBranch,
        [bool]$UseWorkingTree,
        [bool]$Bypass
    )

    $result = [ordered]@{
        CurrentBranch = $null
        Detached      = $false
        DirtyFiles    = @()
        DeltaCommits  = 0
        DeltaKnown    = $false
    }

    if (-not $RepoRoot -or -not (Test-Path -LiteralPath (Join-Path $RepoRoot ".git"))) {
        Write-Log "Repository git non rilevato: pre-flight saltato." "WARN"
        return $result
    }

    # Branch corrente (o HEAD detached).
    $currentBranch = (& git -C $RepoRoot rev-parse --abbrev-ref HEAD 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $currentBranch) {
        Write-Log "Impossibile determinare il branch corrente: pre-flight saltato." "WARN"
        return $result
    }
    $result.CurrentBranch = $currentBranch
    $result.Detached = ($currentBranch -eq "HEAD")

    # ── Check A — working tree pulito ──────────────────────────────────────
    $dirty = @(& git -C $RepoRoot status --porcelain 2>$null | Where-Object { $_ -and $_.Trim() })
    $result.DirtyFiles = $dirty
    if ($dirty.Count -gt 0) {
        Write-LogSeparator
        Write-Log "$($dirty.Count) file NON sono in nessun commit: NON finiranno nel pacchetto." "ERROR"
        foreach ($line in $dirty) { Write-Log "    $line" "INFO" }
        Write-Log "Il pacchetto nasce da un commit di '$ExportBranch': tutto cio' che non e' committato non esiste, per il deploy." "ERROR"
        Write-LogSeparator
        if (-not $Bypass) {
            Write-Log "Committa il lavoro (anche su un branch feature) e riprova. Per procedere comunque: -Force." "ERROR"
            Remove-ExportWorktree
            exit 1
        }
        Write-Log "-Force: procedo comunque, con $($dirty.Count) file non committati fuori dal pacchetto." "WARN"
    }

    # ── Check B — delta tra il branch corrente e il branch di export ───────
    # Con -FromWorkingTree il confronto non ha senso: si impacchetta la cartella, non un branch.
    if ($UseWorkingTree) {
        return $result
    }
    if ($result.Detached) {
        Write-Log "HEAD detached: delta rispetto a '$ExportBranch' non calcolabile. Verifica a mano cosa stai rilasciando." "WARN"
        return $result
    }

    & git -C $RepoRoot rev-parse --verify --quiet "$ExportBranch" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        # Il branch manca: il controllo di esistenza piu' sotto fallira' comunque con exit 1.
        Write-Log "Branch di export '$ExportBranch' non presente in locale: delta non calcolabile." "WARN"
        return $result
    }

    $deltaRaw = (& git -C $RepoRoot rev-list --count "$ExportBranch..HEAD" 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not ($deltaRaw -match '^\d+$')) {
        Write-Log "Delta rispetto a '$ExportBranch' non calcolabile." "WARN"
        return $result
    }

    $result.DeltaKnown = $true
    $result.DeltaCommits = [int]$deltaRaw
    if ($result.DeltaCommits -eq 0) {
        Write-Log "Branch '$currentBranch' allineato a '$ExportBranch': nessun commit fuori dal pacchetto." "SUCCESS"
        return $result
    }

    $deltaLog = @(& git -C $RepoRoot log --oneline "$ExportBranch..HEAD" 2>$null)
    $deltaStat = @(& git -C $RepoRoot diff --stat "$ExportBranch..HEAD" 2>$null)

    Write-LogSeparator
    Write-Log "Il tuo branch '$currentBranch' ha $($result.DeltaCommits) commit che NON sono in '$ExportBranch'. Il pacchetto NON li conterra'." "ERROR"
    foreach ($line in $deltaLog) { Write-Log "    $line" "INFO" }
    if ($deltaStat.Count -gt 0) {
        Write-Log "Differenze di file:" "INFO"
        foreach ($line in $deltaStat) { Write-Log "    $line" "INFO" }
    }
    Write-LogSeparator
    if (-not $Bypass) {
        Write-Log "Porta questi commit su '$ExportBranch' (merge) e riprova. Per procedere comunque: -Force." "ERROR"
        Remove-ExportWorktree
        exit 1
    }
    Write-Log "-Force: procedo comunque, lasciando $($result.DeltaCommits) commit fuori dal pacchetto." "WARN"
    return $result
}

if ($FromWorkingTree -and -not $Force) {
    Write-Log "-FromWorkingTree impacchetterebbe la CARTELLA DI LAVORO: file non committati, di sessioni non revisionate, che nessun commit potra' mai riprodurre." "ERROR"
    Write-Log "Un pacchetto cosi' non e' ricostruibile ne' tracciabile. Se e' davvero un'emergenza: -FromWorkingTree -Force." "ERROR"
    exit 1
}

if ($SoloBranch -and -not $FromWorkingTree -and -not $SourcePath) {
    Write-Log "-SoloBranch: impacchetto il commit di '$Branch'; la cartella di lavoro non conta (pre-flight saltato)." "INFO"
    $script:Preflight = [ordered]@{
        CurrentBranch = $null; Detached = $false; DirtyFiles = @(); DeltaCommits = 0; DeltaKnown = $false
    }
} elseif ($SourcePath) {
    # Cartella esplicita: non e' detto che sia il repo, il pre-flight non si applica.
    Write-Log "-SourcePath esplicito: pre-flight git saltato, il contenuto del pacchetto non e' verificabile contro un commit." "WARN"
    $script:Preflight = [ordered]@{
        CurrentBranch = $null; Detached = $false; DirtyFiles = @(); DeltaCommits = 0; DeltaKnown = $false
    }
} else {
    $script:Preflight = Invoke-PackagingPreflight `
        -RepoRoot $script:RepoRoot `
        -ExportBranch $Branch `
        -UseWorkingTree ([bool]$FromWorkingTree) `
        -Bypass ([bool]$Force)
}

# ---------------------------------------------------------------------------
# Risolvi SourcePath (root del repository)
# ---------------------------------------------------------------------------
if ($SourcePath) {
    # Cartella esplicita: l'utente sa cosa sta facendo.
    $resolvedSourcePath = Resolve-Path $SourcePath -ErrorAction SilentlyContinue
    if (-not $resolvedSourcePath) {
        Write-Log "SourcePath non valido: $SourcePath" "ERROR"
        Remove-ExportWorktree
        exit 1
    }
    $SourcePath = $resolvedSourcePath.Path
}
elseif ($FromWorkingTree) {
    if (-not $script:RepoRoot) {
        Write-Log "Impossibile determinare la root del progetto. Specifica -SourcePath." "ERROR"
        Remove-ExportWorktree
        exit 1
    }
    $SourcePath = $script:RepoRoot
    Write-Log "-FromWorkingTree: impacchetto la CARTELLA DI LAVORO, comprese eventuali modifiche non committate." "WARN"
}
else {
    # DEFAULT: impacchetta il branch di release, esportandolo in una cartella
    # temporanea. Cosi' non conta su quale branch e' il repo, ne' se ha WIP sporco.
    if (-not $script:RepoRoot) {
        Write-Log "Impossibile determinare la root del repository." "ERROR"
        Remove-ExportWorktree
        exit 1
    }

    # Tema scuro (22/12/2026): se una pagina di release/prod non ha la versione scura la si genera e
    # committa qui, prima della versione, cosi' il release guard non ha mai motivo di fermare il pacchetto.
    # Lo script si prende dal ramo: il checkout condiviso puo' essere indietro.
    if ($Branch -in @("release/prod", "origin/release/prod")) {
        $darkPython = Resolve-SetupWizardBuildPython -RootPath $script:RepoRoot
        $darkCode = (& git -C $script:RepoRoot show "origin/release/prod:tools/tema_scuro_automatico.py" 2>$null) -join "`n"
        if ($darkPython -and $darkCode) {
            Write-Log "Tema scuro delle pagine..." "STEP"
            $darkScript = Join-Path ([System.IO.Path]::GetTempPath()) ("pn-tema-scuro-" + [Guid]::NewGuid().ToString("N").Substring(0, 8) + ".py")
            [System.IO.File]::WriteAllText($darkScript, $darkCode, (New-Object System.Text.UTF8Encoding($false)))
            & $darkPython $darkScript --ramo release/prod --repo $script:RepoRoot
            if ($LASTEXITCODE -ne 0) {
                Write-Log "Tema scuro non aggiornato in automatico: decide il release guard." "WARN"
            }
            Remove-Item -LiteralPath $darkScript -ErrorAction SilentlyContinue
        }
    }

    # Versione automatica (30/11/2026): prima dell'export, se in release/prod sono
    # entrati commit dall'ultimo bump, tools/versione_automatica.py alza la versione
    # (minore con feat o migrazioni nuove, altrimenti patch), committa il bump su
    # release/prod e main, pusha e aggiorna i ref locali. -NoAutoVersion per saltarlo.
    if (-not $NoAutoVersion -and -not $VersionOverride -and ($Branch -in @("release/prod", "origin/release/prod"))) {
        $autoVersionScript = Join-Path $script:RepoRoot "tools\versione_automatica.py"
        $autoVersionPython = Resolve-SetupWizardBuildPython -RootPath $script:RepoRoot
        if (-not (Test-Path -LiteralPath $autoVersionScript)) {
            Write-Log "tools\versione_automatica.py non trovato: versione automatica saltata." "WARN"
        } elseif (-not $autoVersionPython) {
            Write-Log "Python non trovato: impossibile calcolare la versione automatica." "ERROR"
            Remove-ExportWorktree
            exit 1
        } else {
            Write-Log "Versione automatica del pacchetto..." "STEP"
            & $autoVersionPython $autoVersionScript
            if ($LASTEXITCODE -ne 0) {
                Write-Log "Versione automatica fallita: pacchetto non creato (usa -NoAutoVersion per impacchettare la versione attuale)." "ERROR"
                Remove-ExportWorktree
                exit 1
            }
        }
    }

    & git -C $script:RepoRoot rev-parse --verify --quiet "$Branch" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Log "Branch di release '$Branch' non trovato." "ERROR"
        Write-Log "Usa -Branch <nome> per un altro branch, oppure -FromWorkingTree per impacchettare la cartella corrente." "ERROR"
        Remove-ExportWorktree
        exit 1
    }
    $commit = (& git -C $script:RepoRoot rev-parse --short "$Branch").Trim()
    $script:ExportWorktree = Join-Path ([System.IO.Path]::GetTempPath()) ("pn-pkg-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
    Write-Log "Impacchetto il branch '$Branch' (commit $commit) — NON la cartella di lavoro." "INFO"
    & git -C $script:RepoRoot worktree add --detach --quiet "$script:ExportWorktree" "$Branch" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $script:ExportWorktree)) {
        Write-Log "Impossibile esportare il branch '$Branch'." "ERROR"
        Remove-ExportWorktree
        exit 1
    }
    $SourcePath = $script:ExportWorktree

    # File NON versionati ma necessari al packaging: l'export del branch contiene
    # solo i file committati, mentre questi sono gitignorati (`*.spec` e `doc/*`)
    # pur essendo richiesti — lo .spec per costruire il wizard, i doc dal release_guard.
    # Li prendiamo quindi dal repo locale.
    # NB: NON si copia SetupWizard.exe: l'exe viene rigenerato dallo script a partire
    # dal setup_wizard.py del branch, cosi' il wizard nel pacchetto corrisponde davvero
    # al codice che stai rilasciando (un exe vecchio sul disco non deve finire in prod).
    $artifactsDaCopiare = @(
        "deployment\SetupWizard.spec",
        "doc\START_HERE.md",
        "doc\TESTING.md",
        "doc\ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
    )
    foreach ($relPath in $artifactsDaCopiare) {
        $artifactSrc = Join-Path $script:RepoRoot $relPath
        if (Test-Path -LiteralPath $artifactSrc) {
            $artifactDst = Join-Path $SourcePath $relPath
            $artifactDstDir = Split-Path -Parent $artifactDst
            if (-not (Test-Path -LiteralPath $artifactDstDir)) {
                New-Item -ItemType Directory -Path $artifactDstDir -Force | Out-Null
            }
            Copy-Item -LiteralPath $artifactSrc -Destination $artifactDst -Force
            Write-Log "Artefatto non versionato copiato nell'export: $relPath" "INFO"
        }
    }

    # I doc ignorati da git riportano la versione: dalla versione automatica (anche
    # quella fatta dalla GitHub Action al merge) la copia nell'export si allinea al
    # VERSION del branch esportato, cosi' il release_guard non si ferma su di loro.
    $exportVersionFile = Join-Path $SourcePath "VERSION"
    if (Test-Path -LiteralPath $exportVersionFile) {
        $exportVersion = (Get-Content -LiteralPath $exportVersionFile -Encoding UTF8 | Select-Object -First 1).Trim().TrimStart([char]0xFEFF)
        foreach ($relPath in @("doc\START_HERE.md", "doc\TESTING.md", "doc\ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md")) {
            $docPath = Join-Path $SourcePath $relPath
            if (-not (Test-Path -LiteralPath $docPath)) { continue }
            $docText = [System.IO.File]::ReadAllText($docPath)
            $docNew = [regex]::Replace($docText, '(> Versione documentazione: \*\*)[^*]+(\*\*)', ('${1}' + $exportVersion + '${2}'))
            if ($docNew -ne $docText) {
                [System.IO.File]::WriteAllText($docPath, $docNew, (New-Object System.Text.UTF8Encoding($false)))
                Write-Log "  $relPath allineato alla versione $exportVersion nell'export." "INFO"
            }
        }
    }
}
Write-Log "Source path: $SourcePath" "INFO"

# ---------------------------------------------------------------------------
# Risolvi OutputDir
# ---------------------------------------------------------------------------
if (-not $OutputDir) {
    $sharedPackages = "C:\PortaleNovicrom\shared\packages"
    if (Test-Path $sharedPackages) {
        $OutputDir = $sharedPackages
    } else {
        $OutputDir = "$SourcePath\releases"
        New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
    }
}
Write-Log "Output dir: $OutputDir" "INFO"

# ---------------------------------------------------------------------------
# Legge versione (single source of truth: VERSION)
# ---------------------------------------------------------------------------
$version = $VersionOverride
if (-not $version) {
    $versionFile = "$SourcePath\VERSION"
    if (Test-Path $versionFile) {
        try {
            $firstLine = (Get-Content -Path $versionFile -Encoding UTF8 | Select-Object -First 1)
            if ($firstLine) {
                $version = $firstLine.Trim()
            }
        } catch {
            Write-Log "Impossibile leggere VERSION ($($_.Exception.Message))." "WARN"
        }
    }
}
if (-not $version) {
    $appVersionFile = "$SourcePath\django_app\config\app_version.py"
    if (Test-Path $appVersionFile) {
        $match = Select-String -Path $appVersionFile -Pattern 'DEFAULT_APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
        if ($match) {
            $version = $match.Matches[0].Groups[1].Value
        }
    }
}
if (-not $version) {
    $settingsFile = "$SourcePath\django_app\config\settings\base.py"
    if (Test-Path $settingsFile) {
        $match = Select-String -Path $settingsFile -Pattern 'APP_VERSION\s*=\s*env\([^,]+,\s*"([^"]+)"' | Select-Object -First 1
        if ($match) {
            $version = $match.Matches[0].Groups[1].Value
        }
    }
}
if (-not $version) {
    $version = "unknown"
    Write-Log "Versione non rilevata automaticamente: uso fallback 'unknown'." "WARN"
}
Write-Log "Versione: $version" "INFO"

# ---------------------------------------------------------------------------
# SetupWizard.exe - rebuild automatico se mancante/obsoleto
# ---------------------------------------------------------------------------
Invoke-SetupWizardRebuildIfNeeded -RootPath $SourcePath

# ---------------------------------------------------------------------------
# Release guard (documentazione, versioni, wizard, smoke ACL)
# ---------------------------------------------------------------------------
$releaseGuard = Join-Path $SourcePath "tools\release_guard.ps1"
if (-not (Test-Path -LiteralPath $releaseGuard)) {
    Write-Log "release_guard.ps1 non trovato in tools\\." "ERROR"
    Remove-ExportWorktree
    exit 1
}

Write-Log "Esecuzione release guard..." "STEP"
$guardArgs = @{ SourcePath = $SourcePath }
# Se stiamo impacchettando un export del branch, li' non c'e' il .venv: passiamo al
# guard il Python del venv del repo, altrimenti ripiegherebbe su quello di sistema
# (che non ha le dipendenze del progetto: django_fsm, mssql-django, ...).
if ($script:ExportWorktree -and $script:RepoRoot) {
    $repoVenvPython = Join-Path $script:RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $repoVenvPython) {
        $guardArgs['PythonExe'] = $repoVenvPython

        # L'export non ha il DB di test (runtime.sqlite3 e' gitignorato), mentre i
        # check ACL del guard (bootstrap_acl_v2, acl_coverage_report) hanno bisogno
        # dello schema. Lo creiamo qui: migrate e' idempotente e resta nella temp.
        # Da zero sono ~1100 migrazioni (15-20 minuti su macchina carica). Si parte
        # dalla copia gia' migrata del pacchetto precedente, cosi' migrate applica
        # solo le nuove; se la copia non e' compatibile (storia diversa) si rifa'
        # da zero. Il DB serve solo ai check ACL del guard: e' usa e getta.
        Write-Log "Inizializzo il DB di test dell'export (migrate)..." "STEP"
        $exportManage = Join-Path $SourcePath "django_app\manage.py"
        $exportDbDir  = Join-Path $SourcePath "django_app\.tmp_tests"
        $exportDb     = Join-Path $exportDbDir "runtime.sqlite3"
        $cacheDbDir   = Join-Path $script:RepoRoot "django_app\.tmp_tests"
        $cacheDb      = Join-Path $cacheDbDir "package_export_runtime.sqlite3"
        New-Item -ItemType Directory -Force -Path $exportDbDir | Out-Null
        $usaCache = Test-Path -LiteralPath $cacheDb
        if ($usaCache) {
            Copy-Item -LiteralPath $cacheDb -Destination $exportDb -Force
            Write-Log "  DB di partenza: copia gia' migrata del pacchetto precedente." "INFO"
        }
        $inizioMigrate = Get-Date
        & $repoVenvPython $exportManage migrate --settings=config.settings.test --noinput 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0 -and $usaCache) {
            Write-Log "  Copia non compatibile con questo branch: rifaccio il DB da zero." "WARN"
            Remove-Item -LiteralPath $exportDb -Force -ErrorAction SilentlyContinue
            & $repoVenvPython $exportManage migrate --settings=config.settings.test --noinput 2>&1 | Out-Null
        }
        if ($LASTEXITCODE -ne 0) {
            Write-Log "migrate sul DB di test dell'export fallito." "ERROR"
            Remove-ExportWorktree
            exit 1
        }
        $durata = [int]((Get-Date) - $inizioMigrate).TotalSeconds
        Write-Log "  migrate completato in $durata s." "INFO"
        try {
            New-Item -ItemType Directory -Force -Path $cacheDbDir | Out-Null
            Copy-Item -LiteralPath $exportDb -Destination $cacheDb -Force
        } catch {
            Write-Log "  Copia del DB per il prossimo pacchetto non salvata: $_" "WARN"
        }
        Write-Log "Release guard: uso il Python del venv del repo ($repoVenvPython)." "INFO"
    }
}
if ($WithTests) { $guardArgs['WithTests'] = $true }
& $releaseGuard @guardArgs
if ($LASTEXITCODE -ne 0) {
    Write-Log "release_guard fallito: correggi i mismatch prima di creare il pacchetto." "ERROR"
    Remove-ExportWorktree
    exit 1
}
Write-Log "release guard completato." "SUCCESS"

# ---------------------------------------------------------------------------
# Timestamp e nome file
# ---------------------------------------------------------------------------
$timestamp  = Get-Date -Format "yyyyMMdd_HHmmss"
$zipName    = "portale-novicrom-v$version-$timestamp.zip"
$zipPath    = "$OutputDir\$zipName"

Write-LogSeparator
Write-Log "CREAZIONE PACCHETTO RELEASE" "STEP"
Write-Log "File: $zipPath" "INFO"
Write-LogSeparator

# ---------------------------------------------------------------------------
# Directory temporanea per raccogliere i file
# ---------------------------------------------------------------------------
$tempRoot = if ($env:LOCALAPPDATA) {
    Join-Path $env:LOCALAPPDATA "Temp"
} else {
    [System.IO.Path]::GetTempPath().TrimEnd('\')
}
$tempDir = Join-Path $tempRoot "portale-novicrom-pkg-$timestamp"
if (Test-Path $tempDir) { Remove-Item $tempDir -Recurse -Force }
New-Item -ItemType Directory -Path $tempDir -Force | Out-Null

# ---------------------------------------------------------------------------
# Pattern di esclusione - separati per tipo (directory vs file)
# ---------------------------------------------------------------------------
# IMPORTANTE: il pacchetto è costruito con una ALLOWLIST (vedi $includeTopLevel
# più sotto): si copiano SOLO i path noti necessari al deploy, non "tutto tranne".
# Questo evita che cartelle spurie/sensibili del working dir (ssl/, database/,
# backup*/, hotfix/, temp/, media_private/, dump DB, ecc.) finiscano nello zip.
# Gli $excludeDirs/$excludeFiles qui sotto servono a PULIRE all'interno dei path
# inclusi (es. media/media_private/logs/__pycache__ dentro django_app/).
#
# DIRECTORY da escludere (passate a robocopy con /XD)
$excludeDirs = @(
    ".git",           # repository git
    ".claude",        # worktree degli agent + cache (pesante, contiene copie di file)
    ".tmp_py",        # workspace temporaneo locale
    ".tmp_tests",     # test temporanei con permessi variabili
    ".venv",          # virtual environment Python
    "venv",           # virtual environment alternativo
    "node_modules",   # dipendenze JS
    "powerautomate-to-django-automations",  # repo annidato (gitlink) con .venv e Flask debug=True: mai in prod
    "__pycache__",    # cache Python
    "logs",           # log applicazione
    "media",          # media locale (upload runtime, dati personali)
    "media_private",  # documenti personali fuori webroot (referti, ecc.) - GDPR
    "doc",            # documentazione interna: contiene xlsx/csv con dati personali
    "docs",           # idem: import/export con dati personali, non serve in prod
    "dist",           # build output
    "build",          # build output
    "htmlcov",        # coverage HTML
    "releases",       # pacchetti release
    ".mypy_cache",    # cache mypy
    ".pytest_cache",  # cache pytest
    "*.egg-info"      # metadata pacchetti Python (directory)
)

# FILE da escludere (passati a robocopy con /XF)
$excludeFiles = @(
    ".env",           # NON includere .env - va gestito separatamente sul server
    "config.ini",     # eventuale residuo legacy locale
    "db.sqlite3",
    "*.sqlite3",
    "*.pyc",
    "*.pyo",
    "DIPENDENTI.csv", # file sensibile
    "medical-examinations-people.xlsx",  # dato sanitario fuori posto (difesa in profondità)
    "*.bak",          # backup locali di sorgenti (es. *.html.bak): cruft, non vanno in prod
    "*.exe",
    "*.db"
)
# NB sui pattern Excel/CSV:
# - NON usare "*.xls": in robocopy il wildcard cattura anche "*.xlsx" e rimuoverebbe
#   django_app/tasks/vrf_template/MOD_073_VRF.xlsx, template runtime di vrf_generator.py.
# - NON escludere "*.xlsx"/"*.csv" globalmente per lo stesso motivo (template runtime).
# I file Excel/CSV con dati personali vivono in doc/, docs/, media/ e .claude/,
# tutti già esclusi via $excludeDirs. L'unico dato personale fuori da quelle dir
# (medical-examinations-people.xlsx) è escluso per nome qui sopra.

# ---------------------------------------------------------------------------
# ALLOWLIST: solo i path top-level necessari al deploy finiscono nel pacchetto.
# deploy-release.ps1 richiede django_app/ (obbligatorio), e usa deployment/scripts,
# sql/ (trigger), tools/. VERSION e i .md di root sono documentazione/versione.
# Tutto il resto del working dir (ssl, database, backup*, hotfix, temp, config,
# media_private, ecc.) NON viene mai copiato.
# ---------------------------------------------------------------------------
$includeDirs = @(
    "django_app",     # applicazione (obbligatoria per il deploy)
    "deployment",     # script di deploy/attivazione + dist/SetupWizard.exe
    "tools",          # release_guard e helper
    "sql"             # trigger/DDL SQL Server applicati in deploy
)
$includeRootFiles = @(
    "VERSION",
    "README.md",
    "CHANGELOG.md"
    # CLAUDE.md escluso: istruzioni per gli agenti di sviluppo, inutili in prod.
)

Write-Log "Copia file sorgenti in temp dir (allowlist)..." "STEP"

# Copia ciascuna directory inclusa con robocopy, applicando le esclusioni di
# pulizia interna (media/media_private/logs/__pycache__/.env/sqlite, ecc.).
foreach ($dir in $includeDirs) {
    $src = Join-Path $SourcePath $dir
    if (-not (Test-Path -LiteralPath $src)) {
        Write-Log "Path incluso assente, salto: $dir" "WARN"
        continue
    }
    $dst = Join-Path $tempDir $dir
    $robocopyArgs = @(
        $src,
        $dst,
        "/E",           # subdirectory incluse
        "/NFL", "/NDL", "/NJH", "/NJS",
        "/R:0", "/W:0"
    )
    foreach ($ex in $excludeDirs)  { $robocopyArgs += "/XD"; $robocopyArgs += $ex }
    foreach ($ef in $excludeFiles) { $robocopyArgs += "/XF"; $robocopyArgs += $ef }

    & robocopy @robocopyArgs | Out-Null
    # Robocopy exit code ≤ 7 = success (bit mask)
    if ($LASTEXITCODE -gt 7) {
        Write-Log "Robocopy fallito (dir=$dir) con exit code $LASTEXITCODE" "ERROR"
        Remove-ExportWorktree
        exit 1
    }
}

# File di root inclusi singolarmente.
foreach ($file in $includeRootFiles) {
    $src = Join-Path $SourcePath $file
    if (Test-Path -LiteralPath $src) {
        Copy-Item -LiteralPath $src -Destination (Join-Path $tempDir $file) -Force
    } else {
        Write-Log "File di root incluso assente, salto: $file" "WARN"
    }
}

# Rimozione manuale di __pycache__ rimasti
Get-ChildItem $tempDir -Filter "__pycache__" -Recurse -Directory | Remove-Item -Recurse -Force
Get-ChildItem $tempDir -Filter "*.pyc"        -Recurse            | Remove-Item -Force
Get-ChildItem $tempDir -Filter "*.pyo"        -Recurse            | Remove-Item -Force

# Rimozione directory logs dentro django_app (se presenti)
$logsInApp = "$tempDir\django_app\logs"
if (Test-Path $logsInApp) { Remove-Item $logsInApp -Recurse -Force }

Write-Log "File copiati nella temp dir." "SUCCESS"

# ---------------------------------------------------------------------------
# BUILD_INFO.json — manifest di provenienza, alla radice del pacchetto.
#
# Descrive la SORGENTE del pacchetto, non l'invocazione dello script: commit/branch
# sono quelli effettivamente esportati (risolti dal worktree temporaneo), non HEAD
# del checkout da cui lanci il comando. Con -FromWorkingTree non esiste alcun commit
# che riproduca questo pacchetto: commit e branch sono null, e il file lo dichiara.
# Django lo legge a runtime (core/build_info.py) e lo mostra nella Centrale di comando.
# ---------------------------------------------------------------------------
$buildCommit = $null
$buildCommitShort = $null
$buildBranch = $null
$buildSource = "branch"
$buildDirty = $false
$buildDirtyFiles = @()

if ($FromWorkingTree) {
    $buildSource = "working-tree"
    $buildDirty = $true
    $buildDirtyFiles = @($script:Preflight.DirtyFiles)
} elseif ($script:ExportWorktree) {
    $buildBranch = $Branch
    $exportHead = (& git -C $script:ExportWorktree rev-parse HEAD 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $exportHead) {
        $buildCommit = $exportHead
        $buildCommitShort = $exportHead.Substring(0, [Math]::Min(7, $exportHead.Length))
    } else {
        Write-Log "Commit del branch esportato non risolvibile: BUILD_INFO.json lo lascera' vuoto." "WARN"
    }
}

$buildInfo = [ordered]@{
    source                  = $buildSource
    commit                  = $buildCommit
    commit_short            = $buildCommitShort
    branch                  = $buildBranch
    version                 = $version
    built_at                = (Get-Date).ToString("o")
    built_by                = $env:USERNAME
    dirty                   = $buildDirty
    dirty_files             = [string[]]$buildDirtyFiles
    delta_vs_export_branch  = [int]$script:Preflight.DeltaCommits
}

$buildInfoPath = Join-Path $tempDir "BUILD_INFO.json"
# UTF-8 SENZA BOM: un BOM in testa rende il JSON illeggibile a chi non se lo aspetta.
[System.IO.File]::WriteAllText(
    $buildInfoPath,
    ($buildInfo | ConvertTo-Json -Depth 3),
    (New-Object System.Text.UTF8Encoding($false))
)
$buildCommitLabel = if ($buildCommitShort) { $buildCommitShort } else { "nessuno" }
Write-Log "BUILD_INFO.json scritto (source=$buildSource, commit=$buildCommitLabel, delta=$($script:Preflight.DeltaCommits))." "INFO"

# ---------------------------------------------------------------------------
# Crea zip
# ---------------------------------------------------------------------------
Write-Log "Compressione in $zipPath..." "STEP"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
# .NET ZipFile::CreateFromDirectory è ~10x più veloce di Compress-Archive
# su progetti con molti file piccoli (nessun overhead PowerShell per file).
# Fastest evita compressione pesante su file già piccoli/binari senza beneficio reale.
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $tempDir,
    $zipPath,
    [System.IO.Compression.CompressionLevel]::Fastest,
    $false
)
Write-Log "Zip creato." "SUCCESS"

# ---------------------------------------------------------------------------
# Pulizia temp
# ---------------------------------------------------------------------------
if (Test-Path -LiteralPath $tempDir) {
    try {
        Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction Stop
    } catch {
        Write-Log "Pulizia temp non completata: $($_.Exception.Message)" "WARN"
    }
}

# ---------------------------------------------------------------------------
# Pulizia: rimuove l'export temporaneo del branch (nessuna cartella lasciata in giro)
# ---------------------------------------------------------------------------
Remove-ExportWorktree

# ---------------------------------------------------------------------------
# Riepilogo
# ---------------------------------------------------------------------------
$zipInfo = Get-Item $zipPath
$sizeMB  = [math]::Round($zipInfo.Length / 1MB, 2)

Write-LogSeparator
Write-Log "Pacchetto creato con successo!" "SUCCESS"
Write-Log "  File:      $zipPath" "INFO"
Write-Log "  Versione:  $version" "INFO"
Write-Log "  Sorgente:  $buildSource$(if ($buildCommitShort) { " ($buildBranch @ $buildCommitShort)" })" "INFO"
Write-Log "  Dimensione: ${sizeMB} MB" "INFO"
if ($script:WizardExeFinale) { Write-Log "  Wizard:    $script:WizardExeFinale" "INFO" }
if ($buildDirty -or $script:Preflight.DeltaCommits -gt 0) {
    Write-Log "  ATTENZIONE: pacchetto NON tracciabile a un commit pulito di '$Branch' (vedi BUILD_INFO.json)." "WARN"
}
Write-Log "" "INFO"
Write-Log "PROSSIMO: copia il file sul server e lancia:" "STEP"
Write-Log "  .\deploy-release.ps1 -Environment test -PackagePath '$zipPath'" "INFO"
Write-LogSeparator

# Restituisce il percorso per uso da altri script
Write-Output $zipPath
