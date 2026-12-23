param(
    [string]$SourcePath = "",
    # Python da usare per i controlli Django. Serve quando SourcePath non e' il repo
    # (es. un export temporaneo del branch): li' il .venv non esiste e senza questo
    # si ripiegherebbe sul Python di sistema, che non ha le dipendenze del progetto.
    [string]$PythonExe = "",
    [switch]$Quiet,
    [int]$AclMaxMissing = 222,
    [switch]$FailOnDeploymentWarn,
    [string]$ArtifactDir = "",
    # -WithLive abilita i contract test livello B (toccano Graph/LDAP/SMTP reali).
    # Usare prima di un release significativa o quando si sospetta una rotazione
    # di credenziali. Richiede config\.env.test con integrazioni configurate.
    [switch]$WithLive,
    # -WithTests abilita la test suite Django e i contract test.
    # Di default i test sono saltati per velocizzare la build locale.
    [switch]$WithTests,
    # -FailOnVulnerabilities rende bloccanti le vulnerabilita' note trovate da
    # pip-audit sulle dipendenze. Senza, vengono solo segnalate (WARN).
    [switch]$FailOnVulnerabilities
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $SourcePath) {
    $SourcePath = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
} else {
    $SourcePath = (Resolve-Path $SourcePath).Path
}

$failures = [System.Collections.Generic.List[string]]::new()
$guardStart = Get-Date

if (-not $ArtifactDir) {
    $ArtifactDir = Join-Path $SourcePath "django_app"
} else {
    if ([System.IO.Path]::IsPathRooted($ArtifactDir)) {
        $ArtifactDir = [System.IO.Path]::GetFullPath($ArtifactDir)
    } else {
        $ArtifactDir = [System.IO.Path]::GetFullPath((Join-Path $SourcePath $ArtifactDir))
    }
}

function Write-GuardInfo {
    param([string]$Message)
    if (-not $Quiet) {
        Write-Host "[release_guard] $Message"
    }
}

function Add-Failure {
    param([string]$Message)
    $script:failures.Add($Message)
    Write-Host "[release_guard][FAIL] $Message" -ForegroundColor Red
}

function Write-TextArtifact {
    param(
        [string]$Path,
        [string[]]$Lines
    )

    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        [void](New-Item -ItemType Directory -Path $parent -Force)
    }
    $text = ($Lines -join [System.Environment]::NewLine)
    [System.IO.File]::WriteAllText($Path, $text, [System.Text.UTF8Encoding]::new($false))
}

function Invoke-GuardCommand {
    param(
        [string]$PythonExe,
        [string]$ManagePy,
        [string[]]$Arguments,
        [string]$Label,
        [string]$ArtifactPath = "",
        [string[]]$FailOnOutputPattern = @(),
        [string]$FailOnOutputMessage = ""
    )

    Write-GuardInfo "Eseguo ${Label}: $PythonExe $ManagePy $($Arguments -join ' ')"
    Push-Location $SourcePath
    $previousErrorActionPreference = $ErrorActionPreference
    $tempRoot = Join-Path $SourcePath ".tmp_tests\release_guard"
    New-Item -ItemType Directory -Path $tempRoot -Force | Out-Null
    $stdoutPath = Join-Path $tempRoot ("stdout-{0}.log" -f ([guid]::NewGuid().ToString("N")))
    $stderrPath = Join-Path $tempRoot ("stderr-{0}.log" -f ([guid]::NewGuid().ToString("N")))
    try {
        $ErrorActionPreference = "Continue"
        & $PythonExe $ManagePy @Arguments 1> $stdoutPath 2> $stderrPath
        $exitCode = $LASTEXITCODE
        $stdout = @(Get-Content -LiteralPath $stdoutPath -ErrorAction SilentlyContinue | ForEach-Object { "$_" })
        $stderr = @(Get-Content -LiteralPath $stderrPath -ErrorAction SilentlyContinue | ForEach-Object { "$_" })
        $output = @($stdout + $stderr)
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        foreach ($tempPath in @($stdoutPath, $stderrPath)) {
            if ($tempPath -and (Test-Path -LiteralPath $tempPath)) {
                Remove-Item -LiteralPath $tempPath -Force -ErrorAction SilentlyContinue
            }
        }
        Pop-Location
    }

    if ($ArtifactPath) {
        Write-TextArtifact -Path $ArtifactPath -Lines $stdout
        Write-GuardInfo "Artifact aggiornato: $ArtifactPath"
    }

    if ($exitCode -ne 0) {
        Add-Failure("$Label fallito con exit code $exitCode")
        if (-not $Quiet) {
            $output | ForEach-Object { Write-Host "  $_" }
        }
    }

    if ($FailOnOutputPattern.Count -gt 0) {
        $outputText = $output -join [System.Environment]::NewLine
        foreach ($pattern in $FailOnOutputPattern) {
            if ([regex]::IsMatch($outputText, $pattern, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)) {
                if ($FailOnOutputMessage) {
                    Add-Failure($FailOnOutputMessage)
                } else {
                    Add-Failure("$Label ha prodotto output non valido: $pattern")
                }
                if (-not $Quiet) {
                    $output | ForEach-Object { Write-Host "  $_" }
                }
                break
            }
        }
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output = $output
    }
}

function Start-GuardProcess {
    # Avvia un comando Python in background; Complete-GuardProcess ne raccoglie l'esito.
    # -DbName: copia del DB di test riservata al comando (PN_TEST_RUNTIME_DB), cosi' piu'
    # comandi possono girare insieme senza contendersi lo stesso file SQLite.
    param(
        [string]$PythonExe,
        [string[]]$Arguments,
        [string]$Label,
        [string]$DbName = "",
        [hashtable]$EnvVars = @{}
    )
    $tempRoot = Join-Path $SourcePath ".tmp_tests\release_guard"
    New-Item -ItemType Directory -Path $tempRoot -Force | Out-Null
    $id = [guid]::NewGuid().ToString("N")
    $stdoutPath = Join-Path $tempRoot "stdout-$id.log"
    $stderrPath = Join-Path $tempRoot "stderr-$id.log"
    $vars = @{} + $EnvVars
    if ($DbName) {
        $dbDir = Join-Path $SourcePath "django_app\.tmp_tests"
        $baseDb = Join-Path $dbDir "runtime.sqlite3"
        if (Test-Path -LiteralPath $baseDb) {
            Copy-Item -LiteralPath $baseDb -Destination (Join-Path $dbDir $DbName) -Force
            $vars["PN_TEST_RUNTIME_DB"] = $DbName
        }
    }
    Write-GuardInfo "Avvio in background: $Label"
    $job = Start-Job -ScriptBlock {
        param($WorkDir, $Exe, $CommandArgs, $Vars, $OutPath, $ErrPath)
        Set-Location $WorkDir
        foreach ($k in $Vars.Keys) { [Environment]::SetEnvironmentVariable($k, $Vars[$k]) }
        $start = Get-Date
        & $Exe @CommandArgs 1> $OutPath 2> $ErrPath
        [pscustomobject]@{ ExitCode = $LASTEXITCODE; Seconds = [int]((Get-Date) - $start).TotalSeconds }
    } -ArgumentList $SourcePath, $PythonExe, $Arguments, $vars, $stdoutPath, $stderrPath
    return [pscustomobject]@{ Job = $job; Label = $Label; StdoutPath = $stdoutPath; StderrPath = $stderrPath; DbName = $DbName }
}

function Complete-GuardProcess {
    param(
        [pscustomobject]$Process,
        [string]$ArtifactPath = "",
        [string]$FailOnOutputPattern = "",
        [string]$FailOnOutputMessage = "",
        # Il chiamante valuta da solo l'esito (es. pip-audit, gate RAG).
        [switch]$NoFail
    )
    $r = Receive-Job -Job $Process.Job -Wait -AutoRemoveJob -ErrorAction SilentlyContinue
    $exitCode = if ($null -eq $r) { -1 } else { [int]$r.ExitCode }
    $seconds = if ($null -eq $r) { 0 } else { [int]$r.Seconds }
    $stdout = @(Get-Content -LiteralPath $Process.StdoutPath -ErrorAction SilentlyContinue | ForEach-Object { "$_" })
    $stderr = @(Get-Content -LiteralPath $Process.StderrPath -ErrorAction SilentlyContinue | ForEach-Object { "$_" })
    $toRemove = @($Process.StdoutPath, $Process.StderrPath)
    if ($Process.DbName) { $toRemove += Join-Path $SourcePath "django_app\.tmp_tests\$($Process.DbName)" }
    foreach ($p in $toRemove) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue }
    }

    if ($ArtifactPath) { Write-TextArtifact -Path $ArtifactPath -Lines $stdout }

    if (-not $NoFail) {
        $problem = ""
        if ($exitCode -ne 0) {
            $problem = "$($Process.Label) fallito con exit code $exitCode"
        } elseif ($FailOnOutputPattern -and [regex]::IsMatch(($stdout -join "`n"), $FailOnOutputPattern, "IgnoreCase")) {
            $problem = $FailOnOutputMessage
        }
        if ($problem) {
            Add-Failure($problem)
            if (-not $Quiet) {
                # Dal JSON di ai_eval e della copertura ACL bastano le voci che non vanno: tutto l'elenco nasconde il motivo.
                $failedCases = @()
                try {
                    $json = ($stdout -join "`n") | ConvertFrom-Json
                    if ($json.PSObject.Properties["results"]) {
                        $failedCases = @($json.results | Where-Object { $_.PSObject.Properties["ok"] -and -not $_.ok })
                    } elseif ($json.PSObject.Properties["routes"]) {
                        $failedCases = @($json.routes | Where-Object { $_.status -eq "missing" } | Select-Object name, path)
                    }
                } catch { }
                if ($failedCases.Count -gt 0) {
                    $failedCases | ForEach-Object { Write-Host "  DA SISTEMARE: $($_ | ConvertTo-Json -Compress)" }
                } else {
                    $stdout | ForEach-Object { Write-Host "  $_" }
                }
                $stderr | ForEach-Object { Write-Host "  $_" }
            }
        } else {
            Write-GuardInfo "$($Process.Label) OK (${seconds}s)"
        }
    }
    return [pscustomobject]@{ ExitCode = $exitCode; Seconds = $seconds; Stdout = $stdout; Stderr = $stderr }
}

function Complete-RagRegressionGate {
    # Gate anti-regressione del retrieval RAG: valuta l'esito di `ai_eval --rag --json` (KB
    # curata) o `--rag-guide` e FALLISCE se mancano troppi casi o l'MRR scende sotto la soglia.
    # Il comando va avviato con OLLAMA_EMBED_ENABLED=0 -> BM25 puro: deterministico, nessuna
    # dipendenza da GPU/TEI (il --rag-sgi resta una verifica di prod, richiede il corpus SGI).
    param(
        [pscustomobject]$Process,
        [string]$ArtifactPath = "",
        [double]$MinMrr = 0.90,
        # Casi che possono mancare senza far fallire il gate (0 = recall totale).
        [int]$MaxMiss = 0
    )

    $Label = $Process.Label
    $result = Complete-GuardProcess -Process $Process -ArtifactPath $ArtifactPath -NoFail
    $exitCode = $result.ExitCode
    $stdout = $result.Stdout -join "`n"

    if ($exitCode -ne 0) {
        Add-Failure("$Label fallito con exit code $exitCode")
        if (-not $Quiet) { $result.Stderr | ForEach-Object { Write-Host "  $_" } }
        return
    }
    if (-not $stdout) { Add-Failure("$Label non ha prodotto output JSON"); return }

    try {
        $data = $stdout | ConvertFrom-Json
    } catch {
        Add-Failure("${Label}: JSON non parsabile ($($_.Exception.Message))")
        return
    }

    $summary = $data.summary
    if ($null -eq $summary) { Add-Failure("${Label}: campo 'summary' assente"); return }

    $cases = [int]$summary.cases
    $recall = [int]$summary.recall_hits
    $mrr = [double]$summary.mrr
    if ($cases -le 0) { Add-Failure("${Label}: 0 casi golden KB valutati (golden vuota?)"); return }
    if ($recall -lt ($cases - $MaxMiss)) {
        Add-Failure(("${Label}: regressione recall {0}/{1} (minimo {2}); MRR={3}" -f $recall, $cases, ($cases - $MaxMiss), $mrr))
        return
    }
    if ($mrr -lt $MinMrr) {
        Add-Failure(("${Label}: regressione MRR KB {0} < soglia {1} (recall {2}/{3})" -f $mrr, $MinMrr, $recall, $cases))
        return
    }
    Write-GuardInfo ("$Label OK ($($result.Seconds)s): recall {0}/{1}, MRR {2}" -f $recall, $cases, $mrr)
}

function Assert-FileExists {
    param(
        [string]$Path,
        [string]$Label
    )
    if (-not (Test-Path -LiteralPath $Path)) {
        Add-Failure("$Label mancante: $Path")
        return $false
    }
    return $true
}

function Read-Text {
    param([string]$Path)
    return [System.IO.File]::ReadAllText($Path)
}

function Read-FirstLine {
    param([string]$Path)
    return (Get-Content -LiteralPath $Path -TotalCount 1 -Encoding UTF8).Trim()
}

function Assert-Contains {
    param(
        [string]$Text,
        [string]$Needle,
        [string]$Label
    )
    if (-not $Text.Contains($Needle)) {
        Add-Failure("$Label deve contenere: $Needle")
    }
}

function Assert-Regex {
    param(
        [string]$Text,
        [string]$Pattern,
        [string]$Label
    )
    if (-not [regex]::IsMatch($Text, $Pattern, [System.Text.RegularExpressions.RegexOptions]::Multiline)) {
        Add-Failure("$Label non soddisfa il pattern richiesto: $Pattern")
    }
}

function Resolve-Python {
    param([string]$RootPath)

    $venvPython = Join-Path $RootPath ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $venvPython) {
        return $venvPython
    }

    $altVenvPython = Join-Path $RootPath "venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $altVenvPython) {
        return $altVenvPython
    }

    if (Get-Command python -ErrorAction SilentlyContinue) {
        return "python"
    }

    return $null
}

$versionPath = Join-Path $SourcePath "VERSION"
if (-not (Assert-FileExists -Path $versionPath -Label "VERSION")) {
    exit 1
}
$version = Read-FirstLine $versionPath
Write-GuardInfo "Versione canonica rilevata: $version"

$paths = @{
    Readme = Join-Path $SourcePath "README.md"
    Claude = Join-Path $SourcePath "CLAUDE.md"
    Changelog = Join-Path $SourcePath "CHANGELOG.md"
    DocIndex = Join-Path $SourcePath "doc\README.md"
    StartHere = Join-Path $SourcePath "doc\START_HERE.md"
    Testing = Join-Path $SourcePath "doc\TESTING.md"
    Architecture = Join-Path $SourcePath "doc\ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
    Structure = Join-Path $SourcePath "doc\STRUTTURA_ATTUALE_PORTALE.md"
    DeployGuide = Join-Path $SourcePath "deployment\README_DEPLOY_IIS_WINDOWS.md"
    AdminManual = Join-Path $SourcePath "tools\MANUALE_ADMIN_NAVIGAZIONE_PERMESSI.md"
    EnvExample = Join-Path $SourcePath "django_app\.env.example"
    AppVersion = Join-Path $SourcePath "django_app\config\app_version.py"
    DjangoVersion = Join-Path $SourcePath "django_app\VERSION"
    SetupWizard = Join-Path $SourcePath "deployment\setup_wizard.py"
    SetupWizardExe = Join-Path $SourcePath "deployment\dist\SetupWizard.exe"
    SetupWizardSpec = Join-Path $SourcePath "deployment\SetupWizard.spec"
    SetupWizardBundleRules = Join-Path $SourcePath "deployment\setup_wizard_bundle_rules.json"
    PackageRelease = Join-Path $SourcePath "deployment\scripts\package-release.ps1"
}

foreach ($entry in $paths.GetEnumerator()) {
    [void](Assert-FileExists -Path $entry.Value -Label $entry.Key)
}

$readmeText = Read-Text $paths.Readme
$claudeText = Read-Text $paths.Claude
$changelogText = Read-Text $paths.Changelog
$docIndexText = Read-Text $paths.DocIndex
$startHereText = Read-Text $paths.StartHere
$testingText = Read-Text $paths.Testing
$architectureText = Read-Text $paths.Architecture
$structureText = Read-Text $paths.Structure
$deployGuideText = Read-Text $paths.DeployGuide
$adminManualText = Read-Text $paths.AdminManual
$envExampleText = Read-Text $paths.EnvExample
$appVersionText = Read-Text $paths.AppVersion
$setupWizardText = Read-Text $paths.SetupWizard
$setupWizardSpecText = Read-Text $paths.SetupWizardSpec
$packageReleaseText = Read-Text $paths.PackageRelease
$setupWizardBundleRulesText = Read-Text $paths.SetupWizardBundleRules

Assert-Regex -Text $readmeText -Pattern ("version-" + [regex]::Escape($version)) -Label "README.md"
Assert-Contains -Text $readmeText -Needle "doc/START_HERE.md" -Label "README.md"
Assert-Contains -Text $readmeText -Needle "doc/TESTING.md" -Label "README.md"
Assert-Contains -Text $readmeText -Needle "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md" -Label "README.md"

Assert-Contains -Text $claudeText -Needle ("Versione app corrente: **{0}**" -f $version) -Label "CLAUDE.md"
Assert-Contains -Text $claudeText -Needle "tools/release_guard.ps1" -Label "CLAUDE.md"
Assert-Contains -Text $claudeText -Needle "_load_dotenv(...)" -Label "CLAUDE.md"

Assert-Regex -Text $changelogText -Pattern ("^##\s+" + [regex]::Escape($version) + "\s+-\s+") -Label "CHANGELOG.md"
Assert-Contains -Text $changelogText -Needle "NOVICROM HUB" -Label "CHANGELOG.md"

Assert-Contains -Text $docIndexText -Needle ("**{0}**" -f $version) -Label "doc/README.md"
Assert-Contains -Text $docIndexText -Needle "START_HERE.md" -Label "doc/README.md"
Assert-Contains -Text $docIndexText -Needle "../CHANGELOG.md" -Label "doc/README.md"

Assert-Contains -Text $startHereText -Needle ("**{0}**" -f $version) -Label "doc/START_HERE.md"
Assert-Contains -Text $startHereText -Needle "Sviluppatore" -Label "doc/START_HERE.md"
Assert-Contains -Text $startHereText -Needle "Admin Funzionale" -Label "doc/START_HERE.md"
Assert-Contains -Text $startHereText -Needle "Deployer" -Label "doc/START_HERE.md"
Assert-Contains -Text $startHereText -Needle "Tester / UAT" -Label "doc/START_HERE.md"

Assert-Contains -Text $testingText -Needle ("**{0}**" -f $version) -Label "doc/TESTING.md"
Assert-Contains -Text $testingText -Needle "config.settings.dev" -Label "doc/TESTING.md"
Assert-Contains -Text $testingText -Needle "config.settings.test" -Label "doc/TESTING.md"
Assert-Contains -Text $testingText -Needle "config.settings.prod" -Label "doc/TESTING.md"
Assert-Contains -Text $testingText -Needle "_load_dotenv(...)" -Label "doc/TESTING.md"

Assert-Contains -Text $architectureText -Needle ("**{0}**" -f $version) -Label "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
Assert-Contains -Text $architectureText -Needle "legacy-only" -Label "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
Assert-Contains -Text $architectureText -Needle "legacy_fallback" -Label "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
Assert-Contains -Text $architectureText -Needle "canonico" -Label "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"
Assert-Contains -Text $architectureText -Needle "ibrido" -Label "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"

Assert-Contains -Text $structureText -Needle ("Versione: {0}" -f $version) -Label "doc/STRUTTURA_ATTUALE_PORTALE.md"
Assert-Contains -Text $structureText -Needle "_load_dotenv(...)" -Label "doc/STRUTTURA_ATTUALE_PORTALE.md"

Assert-Contains -Text $deployGuideText -Needle ("**{0}**" -f $version) -Label "deployment/README_DEPLOY_IIS_WINDOWS.md"
Assert-Contains -Text $deployGuideText -Needle "config.settings.dev" -Label "deployment/README_DEPLOY_IIS_WINDOWS.md"
Assert-Contains -Text $deployGuideText -Needle "config.settings.test" -Label "deployment/README_DEPLOY_IIS_WINDOWS.md"
Assert-Contains -Text $deployGuideText -Needle "config.settings.prod" -Label "deployment/README_DEPLOY_IIS_WINDOWS.md"
Assert-Contains -Text $deployGuideText -Needle "_load_dotenv(...)" -Label "deployment/README_DEPLOY_IIS_WINDOWS.md"
Assert-Contains -Text $deployGuideText -Needle "tools/release_guard.ps1" -Label "deployment/README_DEPLOY_IIS_WINDOWS.md"

Assert-Contains -Text $adminManualText -Needle ("v{0}" -f $version) -Label "tools/MANUALE_ADMIN_NAVIGAZIONE_PERMESSI.md"
Assert-Contains -Text $adminManualText -Needle "ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md" -Label "tools/MANUALE_ADMIN_NAVIGAZIONE_PERMESSI.md"

Assert-Contains -Text $envExampleText -Needle ("APP_VERSION={0}" -f $version) -Label "django_app/.env.example"
Assert-Contains -Text $envExampleText -Needle "INSTANCE_NAME=NOVICROM HUB" -Label "django_app/.env.example"

$envVersionMatches = [regex]::Matches($envExampleText, '(?m)^APP_VERSION(?:_[A-Z_]+)?=(.+)$')
foreach ($match in $envVersionMatches) {
    $value = $match.Groups[1].Value.Trim()
    if ($value -ne $version) {
        Add-Failure("django_app/.env.example contiene una APP_VERSION fuori sync: $($match.Value)")
    }
}

Assert-Contains -Text $appVersionText -Needle ('DEFAULT_APP_VERSION = "{0}"' -f $version) -Label "django_app/config/app_version.py"
Assert-Contains -Text $setupWizardText -Needle ('_DEFAULT_APP_VERSION = "{0}"' -f $version) -Label "deployment/setup_wizard.py"

$djangoVersion = Read-FirstLine $paths.DjangoVersion
if ($djangoVersion -ne $version) {
    Add-Failure("django_app/VERSION non allineato a VERSION (root=$version, django_app=$djangoVersion)")
}

$brandFiles = @(
    $paths.Readme,
    $paths.Claude,
    $paths.DocIndex,
    $paths.StartHere,
    $paths.Testing,
    $paths.Architecture,
    $paths.Structure,
    $paths.DeployGuide,
    $paths.AdminManual,
    $paths.EnvExample
)
$legacyBrandPattern = '\b(BoluHUB|BrizioHUB)\b'
foreach ($path in $brandFiles) {
    $text = Read-Text $path
    if ([regex]::IsMatch($text, $legacyBrandPattern)) {
        Add-Failure("Brand legacy trovato nel file canonico: $path")
    }
}

$forbiddenSnippets = @(
    "environ.Env.read_env(",
    "env = environ.Env()",
    "import environ, os"
)
$snippetFiles = @(
    $paths.Readme,
    $paths.Claude,
    $paths.DocIndex,
    $paths.StartHere,
    $paths.Testing,
    $paths.Architecture,
    $paths.Structure,
    $paths.DeployGuide,
    $paths.AdminManual
)
foreach ($path in $snippetFiles) {
    $text = Read-Text $path
    foreach ($snippet in $forbiddenSnippets) {
        if ($text.Contains($snippet)) {
            Add-Failure("Snippet obsoleto trovato in ${path}: $snippet")
        }
    }
}

Assert-Contains -Text $packageReleaseText -Needle "release_guard.ps1" -Label "deployment/scripts/package-release.ps1"
Assert-Contains -Text $setupWizardSpecText -Needle "setup_wizard_bundle_rules.json" -Label "deployment/SetupWizard.spec"

$bundleRules = $null
try {
    $bundleRules = $setupWizardBundleRulesText | ConvertFrom-Json
} catch {
    Add-Failure("deployment/setup_wizard_bundle_rules.json non e JSON valido: $($_.Exception.Message)")
}

if (-not ($bundleRules -and $bundleRules.exclude_dir_names)) {
    Add-Failure("deployment/setup_wizard_bundle_rules.json deve definire exclude_dir_names")
}
if (-not ($bundleRules -and $bundleRules.exclude_file_patterns)) {
    Add-Failure("deployment/setup_wizard_bundle_rules.json deve definire exclude_file_patterns")
}

$setupWizardExeInfo = Get-Item -LiteralPath $paths.SetupWizardExe
$triggerFiles = New-Object System.Collections.Generic.List[System.IO.FileInfo]
$triggerFiles.Add((Get-Item -LiteralPath $versionPath))
$triggerFiles.Add((Get-Item -LiteralPath $paths.SetupWizard))
$triggerFiles.Add((Get-Item -LiteralPath $paths.SetupWizardSpec))
$triggerFiles.Add((Get-Item -LiteralPath $paths.SetupWizardBundleRules))

$deploymentScriptDir = Join-Path $SourcePath "deployment\scripts"
if (Test-Path -LiteralPath $deploymentScriptDir) {
    foreach ($file in (Get-ChildItem -LiteralPath $deploymentScriptDir -File -Recurse -ErrorAction SilentlyContinue)) {
        $triggerFiles.Add($file)
    }
}

$deploymentConfigDir = Join-Path $SourcePath "deployment\config"
if (Test-Path -LiteralPath $deploymentConfigDir) {
    foreach ($file in (Get-ChildItem -LiteralPath $deploymentConfigDir -File -Recurse -ErrorAction SilentlyContinue)) {
        $triggerFiles.Add($file)
    }
}

# django_app/ escluso intenzionalmente dai trigger del wizard:
# gli aggiornamenti applicativi usano il pacchetto zip + deploy-release.ps1,
# non richiedono la rebuild del wizard (riservato alle installazioni fresh).

$newestTrigger = $triggerFiles | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
$wizardFreshnessGrace = [TimeSpan]::FromMinutes(2)
$wizardStaleness = $newestTrigger.LastWriteTimeUtc - $setupWizardExeInfo.LastWriteTimeUtc
if ($wizardStaleness -gt $wizardFreshnessGrace) {
    Add-Failure(
        "deployment/dist/SetupWizard.exe obsoleto rispetto a $($newestTrigger.FullName) " +
        "(exe=$($setupWizardExeInfo.LastWriteTimeUtc.ToString('u')), trigger=$($newestTrigger.LastWriteTimeUtc.ToString('u')))"
    )
} elseif ($wizardStaleness.TotalSeconds -gt 0 -and -not $Quiet) {
    Write-GuardInfo(
        "SetupWizard.exe rientra nella finestra di tolleranza (" +
        "$([math]::Round($wizardStaleness.TotalSeconds, 1))s) rispetto a $($newestTrigger.FullName)"
    )
}

if ($PythonExe -and (Test-Path -LiteralPath $PythonExe)) {
    $pythonExe = $PythonExe
} else {
    $pythonExe = Resolve-Python -RootPath $SourcePath
}
if (-not $pythonExe) {
    Add-Failure("Python non trovato. Serve per eseguire i controlli Django del release guard.")
} else {
    $djangoManage = Join-Path $SourcePath "django_app\manage.py"
    $aclArtifact = Join-Path $ArtifactDir "acl_report_latest.json"
    $deploymentArtifact = Join-Path $ArtifactDir "deployment_validation_latest.json"

    # Raccoglie il risultato di un job parallelo e aggiunge eventuali fallimenti.
    function Receive-GuardJobResult {
        param(
            [System.Management.Automation.Job]$Job,
            [string]$Label,
            [string[]]$FailOnPattern = @(),
            [string]$FailOnMessage = ""
        )
        $r = Receive-Job -Job $Job -Wait -AutoRemoveJob
        $exitCode = if ($null -eq $r) { -1 } else { [int]$r.ExitCode }
        $output   = if ($null -eq $r) { @() } else { @($r.Output) }
        if ($exitCode -ne 0) {
            $script:failures.Add("$Label fallito con exit code $exitCode")
            Write-Host "[release_guard][FAIL] $Label fallito con exit code $exitCode" -ForegroundColor Red
            if (-not $Quiet) { $output | ForEach-Object { Write-Host "  $_" } }
            return
        }
        if ($FailOnPattern.Count -gt 0) {
            $outputText = $output -join "`n"
            foreach ($pattern in $FailOnPattern) {
                if ([regex]::IsMatch($outputText, $pattern, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)) {
                    $msg = if ($FailOnMessage) { $FailOnMessage } else { "$Label ha prodotto output non valido: $pattern" }
                    $script:failures.Add($msg)
                    Write-Host "[release_guard][FAIL] $msg" -ForegroundColor Red
                    if (-not $Quiet) { $output | ForEach-Object { Write-Host "  $_" } }
                    return
                }
            }
        }
        Write-GuardInfo "$Label OK"
    }

    # ── WAVE 1: check stateless in parallelo ──────────────────────────────────
    # check, makemigrations --check e secret_hygiene_check non toccano il test DB
    # condiviso e possono girare in background mentre la test suite avanza.
    # I contract test usano un loro DB isolato (test_<name>): stessa logica.
    Write-GuardInfo "WAVE 1: avvio in background check, migrations, hygiene e contract tests..."

    $jobCheck = Start-Job -ScriptBlock {
        Set-Location $using:SourcePath
        $out = & $using:pythonExe $using:djangoManage check --settings=config.settings.test 2>&1 | ForEach-Object { "$_" }
        [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $out }
    }

    $jobMigrations = Start-Job -ScriptBlock {
        Set-Location $using:SourcePath
        $out = & $using:pythonExe $using:djangoManage makemigrations --check --dry-run 2>&1 | ForEach-Object { "$_" }
        [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $out }
    }

    $jobHygiene = Start-Job -ScriptBlock {
        Set-Location $using:SourcePath
        $out = & $using:pythonExe $using:djangoManage secret_hygiene_check 2>&1 | ForEach-Object { "$_" }
        [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $out }
    }

    # Tema scuro: ogni pagina o CSS con colori fissi deve avere il gemello generato.
    # Gira sempre, anche senza -WithTests.
    $darkBlockTool = Join-Path $SourcePath "tools\gen_dark_block.py"
    $jobDark = Start-Job -ScriptBlock {
        Set-Location $using:SourcePath
        $out = & $using:pythonExe $using:darkBlockTool --tutti --check 2>&1 | ForEach-Object { "$_" }
        [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $out }
    }

    # Vulnerabilita' note (pip-audit): attende la rete, quindi parte subito. Le versioni in
    # requirements.txt sono tutte fissate, dipendenze indirette comprese: --no-deps --disable-pip
    # le controlla cosi' come sono, senza creare un venv e risolvere tutto da capo (96 s -> 8 s).
    $requirementsFile = Join-Path $SourcePath "django_app\requirements.txt"
    & $pythonExe -m pip_audit --version *> $null
    $procAudit = $null
    if ($LASTEXITCODE -eq 0) {
        $procAudit = Start-GuardProcess -PythonExe $pythonExe -Label "pip-audit" `
            -Arguments @("-m", "pip_audit", "-r", $requirementsFile, "--no-deps", "--disable-pip", "--progress-spinner", "off")
    }

    # Unico controllo che scrive nel DB di test condiviso: i successivi ne usano una copia.
    $procBootstrap = Start-GuardProcess -PythonExe $pythonExe -Label "bootstrap_acl_v2 --apply (test DB)" `
        -Arguments @($djangoManage, "bootstrap_acl_v2", "--apply", "--settings=config.settings.test")

    if (-not $WithTests) {
        Write-GuardInfo "WARN: -WithTests non specificato - test suite e contract tests SALTATI."
        Write-Host "[release_guard][WARN] Test suite saltata. Usa -WithTests per eseguirla." -ForegroundColor Yellow
        $jobContracts = $null
    } else {
        # Contract test: usano DB isolato (test_<name>), compatibili col background.
        # NIENTE --parallel: config.settings.test forza SQLite (single-writer per
        # file). Con --parallel su Windows i worker clonano il DB e si contendono
        # il lock dei file .sqlite3, andando in lock-starvation (run bloccati per
        # decine di minuti, 0% CPU). In seriale i test girano in pochi minuti.
        $jobContracts = Start-Job -ScriptBlock {
            Set-Location $using:SourcePath
            $out = & $using:pythonExe $using:djangoManage test core.contract_tests --settings=config.settings.test 2>&1 | ForEach-Object { "$_" }
            [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $out }
        }

        # Test suite principale (foreground). NIENTE --parallel: vedi nota sopra
        # (SQLite single-writer -> lock-starvation con i worker paralleli su Windows).
        # La discovery globale da repo root non entra in django_app/ (non e un package);
        # il gate usa le app project-critical gia validate.
        [void](Invoke-GuardCommand `
            -PythonExe $pythonExe `
            -ManagePy $djangoManage `
            -Arguments @("test", "core", "tasks", "attrezzature", "monitoring.tests", "monitoring.test_health", "--settings=config.settings.test") `
            -Label "Django test suite" `
            -FailOnOutputPattern @("Found 0 test", "NO TESTS RAN") `
            -FailOnOutputMessage "Test gate invalid because Django discovered zero tests.")
    }

    # ── WAVE 2: controlli sul DB con le ACL applicate, in parallelo ──────────
    # Partono appena finisce bootstrap_acl_v2, senza aspettare il resto della Wave 1;
    # ognuno lavora sulla propria copia del DB.
    [void](Complete-GuardProcess -Process $procBootstrap)
    Write-GuardInfo "WAVE 2: copertura ACL, validazione deploy e gate AI in parallelo..."

    $procAcl = Start-GuardProcess -PythonExe $pythonExe -DbName "guard_acl.sqlite3" `
        -Label "acl_coverage_report --max-missing $AclMaxMissing" `
        -Arguments @($djangoManage, "acl_coverage_report", "--format", "json", "--max-missing", "$AclMaxMissing", "--settings=config.settings.test")

    $deploymentValidationArgs = @($djangoManage, "validate_deployment", "--format", "json", "--settings=config.settings.test")
    if ($FailOnDeploymentWarn) {
        $deploymentValidationArgs += "--fail-on-warn"
    }
    $procValidate = Start-GuardProcess -PythonExe $pythonExe -DbName "guard_validate.sqlite3" `
        -Label "validate_deployment" -Arguments $deploymentValidationArgs

    # Regression gate RAG (KB curata): BM25 deterministico, no GPU. Cattura a monte le
    # regressioni di retrieval (chunking / stopword / stemming / seed) prima che si
    # manifestino nella chat in prod. Il --rag-sgi resta verifica di prod (corpus SGI).
    $bm25 = @{ OLLAMA_EMBED_ENABLED = "0" }
    $procRag = Start-GuardProcess -PythonExe $pythonExe -DbName "guard_rag.sqlite3" -EnvVars $bm25 `
        -Label "ai_eval --rag (regression gate RAG)" `
        -Arguments @($djangoManage, "ai_eval", "--rag", "--json", "--settings=config.settings.test")

    # Stesso gate sulle domande «come faccio a…»: la guida d'uso del modulo deve restare fra i brani scelti.
    $procHowto = Start-GuardProcess -PythonExe $pythonExe -DbName "guard_howto.sqlite3" -EnvVars $bm25 `
        -Label "ai_eval --rag-guide (regression gate RAG)" `
        -Arguments @($djangoManage, "ai_eval", "--rag-guide", "--json", "--settings=config.settings.test")

    # Guida dinamica «Cosa faccio qui?»: ogni caso dei golden_guida*.jsonl deve portare al pulsante
    # vero della pagina e ogni modulo del registro deve avere i suoi casi minimi. Gira sempre, anche
    # senza -WithTests: gli scenari creano righe di prova in una transazione sempre annullata.
    # ai_eval esce con errore se un caso fallisce.
    $procGuida = Start-GuardProcess -PythonExe $pythonExe -DbName "guard_guida.sqlite3" `
        -Label "ai_eval --guida (gate guida dinamica)" `
        -Arguments @($djangoManage, "ai_eval", "--guida", "--json", "--settings=config.settings.test")

    # Raccolta Wave 1
    Receive-GuardJobResult -Job $jobCheck       -Label "Django check"
    Receive-GuardJobResult -Job $jobMigrations  -Label "makemigrations --check"
    Receive-GuardJobResult -Job $jobHygiene     -Label "secret_hygiene_check"
    Receive-GuardJobResult -Job $jobDark        -Label "tema scuro (gen_dark_block --tutti --check)"
    if ($null -ne $jobContracts) {
        Receive-GuardJobResult -Job $jobContracts -Label "Contract tests (livello A)" `
            -FailOnPattern @("Found 0 test", "NO TESTS RAN") `
            -FailOnMessage "Contract tests gate invalid: zero tests scoperti."
    }

    # ── Vulnerabilita' note nelle dipendenze (pip-audit) ─────────────────────
    # Facoltativo: serve il pacchetto pip-audit e l'accesso al database OSV/PyPI.
    # Se manca si segnala e si prosegue; con -FailOnVulnerabilities i CVE bloccano.
    if ($null -eq $procAudit) {
        Write-Host "[release_guard][WARN] pip-audit non installato: controllo CVE dipendenze saltato (pip install pip-audit)." -ForegroundColor Yellow
    } else {
        $audit = Complete-GuardProcess -Process $procAudit -NoFail
        if ($audit.ExitCode -eq 0) {
            Write-GuardInfo "pip-audit OK: nessuna vulnerabilita' nota nelle dipendenze ($($audit.Seconds)s)"
        } else {
            if ($FailOnVulnerabilities) {
                Add-Failure("pip-audit ha trovato vulnerabilita' note nelle dipendenze (exit $($audit.ExitCode))")
            } else {
                Write-Host "[release_guard][WARN] pip-audit: vulnerabilita' note o controllo non riuscito (exit $($audit.ExitCode)). Usa -FailOnVulnerabilities per bloccare." -ForegroundColor Yellow
            }
            if (-not $Quiet) { @($audit.Stdout + $audit.Stderr) | ForEach-Object { Write-Host "  $_" } }
        }
    }

    # Raccolta Wave 2
    [void](Complete-GuardProcess -Process $procAcl -ArtifactPath $aclArtifact)
    [void](Complete-GuardProcess -Process $procValidate -ArtifactPath $deploymentArtifact)
    Complete-RagRegressionGate -Process $procRag -ArtifactPath (Join-Path $ArtifactDir "rag_eval.json") -MinMrr 0.90
    # Soglie dalla misura del 09/12/2026 (20/20, MRR 0,695): al massimo un caso mancato.
    Complete-RagRegressionGate -Process $procHowto -ArtifactPath (Join-Path $ArtifactDir "rag_guide_eval.json") -MinMrr 0.60 -MaxMiss 1
    [void](Complete-GuardProcess -Process $procGuida -ArtifactPath (Join-Path $ArtifactDir "guida_dinamica_eval.json") `
        -FailOnOutputPattern '"cases":\s*0,' `
        -FailOnOutputMessage "ai_eval --guida: 0 casi valutati (golden_guida*.jsonl vuoti o non trovati).")

    if ($WithLive) {
        Write-GuardInfo "Eseguo contract test livello B (live integration). Richiedono credenziali reali."
        $env:RUN_LIVE_INTEGRATION_TESTS = "1"
        try {
            [void](Invoke-GuardCommand `
                -PythonExe $pythonExe `
                -ManagePy $djangoManage `
                -Arguments @("test", "core.contract_tests", "--tag", "live_integration", "--settings=config.settings.test") `
                -Label "Contract tests live (livello B)")
        } finally {
            Remove-Item Env:RUN_LIVE_INTEGRATION_TESTS -ErrorAction SilentlyContinue
        }
    }
}

Write-GuardInfo "Durata totale: $([int]((Get-Date) - $guardStart).TotalSeconds)s"

if ($failures.Count -gt 0) {
    Write-Host ""
    Write-Host "[release_guard] Controlli falliti: $($failures.Count)" -ForegroundColor Red
    exit 1
}

Write-Host "[release_guard] OK - documentazione, versioni, wizard, hygiene, ACL e validazione deploy sono coerenti." -ForegroundColor Green
exit 0
