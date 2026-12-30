<#
  CN HUB - Assistenza remota, PC del tecnico. Windows PowerShell 5.1.
  Lo avvia il protocollo cnassist-tech:<token>. Ritira dall'HUB nome del file e codice (una volta sola) e apre
  l'invito con l'Assistenza remota di Windows. Vedi le note di cnassist.ps1 su codice, token e registri.
#>
[CmdletBinding()]
param([Parameter(Position = 0)][string]$Uri = '')

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$HUB = 'https://hub.costruzioninovicrom.it'
$SHARE = '\\DA-CONFIGURARE\AssistenzaRemota$'

function Show-Avviso([string]$Testo) {
    [void][System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms')
    [void][System.Windows.Forms.MessageBox]::Show($Testo, 'CNHub Assistenza', 'OK', 'Warning', 'Button1', 'DefaultDesktopOnly')
}

function Get-Invito([string]$Token) {
    # Dizionario con nome_file e codice, oppure $null.
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
    [void][System.Reflection.Assembly]::LoadWithPartialName('System.Web.Extensions')
    $corpo = [System.Text.Encoding]::UTF8.GetBytes('token=' + $Token)
    $r = [System.Net.HttpWebRequest][System.Net.WebRequest]::Create($HUB + '/assistenza-remota/client/tecnico/')
    $r.Method = 'POST'
    $r.ContentType = 'application/x-www-form-urlencoded'
    $r.Accept = 'application/json'
    $r.AllowAutoRedirect = $false
    $r.Timeout = 20000
    $r.ContentLength = $corpo.Length
    try {
        $s = $r.GetRequestStream(); $s.Write($corpo, 0, $corpo.Length); $s.Close()
        $risposta = $r.GetResponse()
        if ([int]$risposta.StatusCode -ne 200) { $risposta.Close(); return $null }
        $lettore = New-Object System.IO.StreamReader($risposta.GetResponseStream(), [System.Text.Encoding]::UTF8)
        $testo = $lettore.ReadToEnd(); $lettore.Close()
        $json = New-Object System.Web.Script.Serialization.JavaScriptSerializer
        return $json.DeserializeObject($testo)
    } catch { return $null }
}

$riuscito = $false
try {
    if ($Uri -cnotmatch '\Acnassist-tech:([A-Za-z0-9_-]{43})\z') { throw 'Richiesta non valida. Riprova dal portale.' }
    $token = $Matches[1]
    if ($SHARE -like '*DA-CONFIGURARE*') { throw 'Programma non configurato: manca la share in cnassist-tech.ps1.' }

    $invito = Get-Invito $token
    if ($null -eq $invito) { throw 'Il portale non ha dato il codice: il link è scaduto o già usato. Premi di nuovo «Riprova a collegarti».' }
    $nome = [string]$invito['nome_file']
    $codice = [string]$invito['codice']
    # Il nome arriva dalla rete: solo i nostri file, nessun separatore di percorso.
    if ($nome -cnotmatch '\Acn-[0-9a-f]{32}\.msrcincident\z' -or $codice -cnotmatch '\A[A-Za-z0-9]{12}\z') {
        throw 'Il portale ha dato una risposta non valida.'
    }
    $file = $SHARE + '\' + $nome
    if (-not [System.IO.File]::Exists($file)) { throw "L'invito non c'è più sulla share. Serve una nuova richiesta dal PC." }

    $avvio = New-Object System.Diagnostics.ProcessStartInfo
    $avvio.FileName = [System.IO.Path]::Combine([System.Environment]::SystemDirectory, 'msra.exe')
    $avvio.Arguments = '/openfile "' + $file + '" ' + $codice
    # msra ha uiAccess nel manifesto: avviato senza la shell di Windows risponde «servono privilegi elevati».
    $avvio.UseShellExecute = $true
    [void][System.Diagnostics.Process]::Start($avvio)
    $riuscito = $true
} catch {
    $testo = 'Collegamento non riuscito. Serve una nuova richiesta dal PC.'
    if ($_.Exception -is [System.Management.Automation.RuntimeException] -and $_.FullyQualifiedErrorId -eq $_.Exception.Message) {
        $testo = $_.Exception.Message
    }
    Show-Avviso $testo
} finally { $codice = $null; $token = $null; $invito = $null }
if ($riuscito) { exit 0 }
exit 1
