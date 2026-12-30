<#
  Installa gli script in C:\Program Files\CNHub e registra i protocolli in HKLM\SOFTWARE\Classes.
    .\registra-protocolli.ps1             tutti i PC: cnassist
    .\registra-protocolli.ps1 -Tecnico    PC dei tecnici: cnassist e cnassist-tech
    .\registra-protocolli.ps1 -Rimuovi    toglie protocolli e script
  Da eseguire come amministratore o SYSTEM (script di avvio del computer). Si può ripetere. -WhatIf mostra e basta.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param([switch]$Tecnico, [switch]$Rimuovi)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$io = New-Object System.Security.Principal.WindowsPrincipal([System.Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $WhatIfPreference -and -not $io.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Servono i diritti di amministratore.'
}

$cartella = Join-Path $env:ProgramFiles 'CNHub'
$classi = 'HKLM:\SOFTWARE\Classes'
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$conhost = Join-Path $env:SystemRoot 'System32\conhost.exe'
$protocolli = [ordered]@{ 'cnassist' = 'cnassist.ps1'; 'cnassist-tech' = 'cnassist-tech.ps1' }

function Remove-Protocollo([string]$Nome) {
    $chiave = Join-Path $classi $Nome
    if ((Test-Path $chiave) -and $PSCmdlet.ShouldProcess($chiave, 'Elimina protocollo')) {
        Remove-Item -LiteralPath $chiave -Recurse
    }
    $script = Join-Path $cartella $protocolli[$Nome]
    if ((Test-Path $script) -and $PSCmdlet.ShouldProcess($script, 'Elimina script')) { Remove-Item -LiteralPath $script }
}

if ($Rimuovi) {
    foreach ($p in $protocolli.Keys) { Remove-Protocollo $p }
    return
}

$daInstallare = @('cnassist')
if ($Tecnico) { $daInstallare += 'cnassist-tech' } else { Remove-Protocollo 'cnassist-tech' }

foreach ($p in $daInstallare) {
    $sorgente = Join-Path $PSScriptRoot $protocolli[$p]
    if ((Get-Content -LiteralPath $sorgente -Raw) -match "SHARE = '\\\\DA-CONFIGURARE") {
        throw "In $($protocolli[$p]) manca il percorso della share: scrivilo in `$SHARE prima di distribuire."
    }
}

if ($PSCmdlet.ShouldProcess($cartella, 'Crea cartella: scrive solo chi amministra')) {
    [void](New-Item -ItemType Directory -Path $cartella -Force)
    # SID, così vale in ogni lingua: SYSTEM e Administrators controllo completo, Users lettura ed esecuzione.
    & "$env:SystemRoot\System32\icacls.exe" $cartella /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Permessi della cartella non impostati.' }
}

foreach ($p in $daInstallare) {
    $destinazione = Join-Path $cartella $protocolli[$p]
    if ($PSCmdlet.ShouldProcess($destinazione, 'Copia script')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $protocolli[$p]) -Destination $destinazione -Force
        & "$env:SystemRoot\System32\icacls.exe" $destinazione /reset /Q | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Permessi dello script non impostati.' }
    }
    $chiave = Join-Path $classi $p
    if ($PSCmdlet.ShouldProcess($chiave, 'Registra protocollo')) {
        [void](New-Item -Path "$chiave\shell\open\command" -Force)
        Set-ItemProperty -LiteralPath $chiave -Name '(default)' -Value 'URL:CNHub Assistenza'
        Set-ItemProperty -LiteralPath $chiave -Name 'URL Protocol' -Value ''
        # -File: tutto ciò che segue è un argomento dello script, mai un comando.
        # conhost --headless: nessuna finestra nera, nemmeno per un attimo (-WindowStyle Hidden da solo lampeggia).
        $comando = '"{2}" --headless "{0}" -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -WindowStyle Hidden -File "{1}" "%1"' -f $powershell, $destinazione, $conhost
        Set-ItemProperty -LiteralPath "$chiave\shell\open\command" -Name '(default)' -Value $comando
    }
}
