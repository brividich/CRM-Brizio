<#
  CN HUB - Assistenza remota, PC di chi chiede aiuto. Windows PowerShell 5.1.
  Lo avvia il protocollo cnassist:<token>. Crea l'invito di Assistenza remota di Windows sulla share e lo
  comunica all'HUB. Il collegamento parte solo se la persona dice «Sì» alla finestra di Windows.

  Codice e token non si scrivono da nessuna parte. Si usano classi .NET invece dei cmdlet perché la
  registrazione dei moduli PowerShell (evento 4103) salverebbe i valori dei parametri.
#>
[CmdletBinding()]
param([Parameter(Position = 0)][string]$Uri = '')

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# Fissi: dall'indirizzo arriva solo il token. SHARE va scritta prima di distribuire (la stessa nei due script).
$HUB = 'https://hub.costruzioninovicrom.it'
$SHARE = '\\DA-CONFIGURARE\AssistenzaRemota$'
$ATTESA_FILE_SECONDI = 45

function Show-Avviso([string]$Testo) {
    [void][System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms')
    [void][System.Windows.Forms.MessageBox]::Show($Testo, 'CNHub Assistenza', 'OK', 'Warning', 'Button1', 'DefaultDesktopOnly')
}

function New-Codice {
    # 12 caratteri senza ambigui (0/O, 1/l/I). Si scartano i byte oltre il multiplo: nessun carattere favorito.
    $alfabeto = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    $limite = 256 - (256 % $alfabeto.Length)
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $uscita = New-Object System.Text.StringBuilder
        $b = New-Object byte[] 1
        while ($uscita.Length -lt 12) {
            $rng.GetBytes($b)
            if ($b[0] -lt $limite) { [void]$uscita.Append($alfabeto[$b[0] % $alfabeto.Length]) }
        }
        return $uscita.ToString()
    } finally { $rng.Dispose() }
}

function Send-Hub([string]$Percorso, [System.Collections.IDictionary]$Dati) {
    # Restituisce lo stato HTTP; 0 se l'HUB non si raggiunge.
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
    $parti = foreach ($k in $Dati.Keys) { $k + '=' + [System.Uri]::EscapeDataString([string]$Dati[$k]) }
    $corpo = [System.Text.Encoding]::UTF8.GetBytes([string]::Join('&', @($parti)))
    $r = [System.Net.HttpWebRequest][System.Net.WebRequest]::Create($HUB + $Percorso)
    $r.Method = 'POST'
    $r.ContentType = 'application/x-www-form-urlencoded'
    $r.Accept = 'application/json'
    $r.AllowAutoRedirect = $false
    $r.Timeout = 20000
    $r.ContentLength = $corpo.Length
    try {
        $s = $r.GetRequestStream(); $s.Write($corpo, 0, $corpo.Length); $s.Close()
        $risposta = $r.GetResponse()
        $stato = [int]$risposta.StatusCode
        $risposta.Close()
        return $stato
    } catch [System.Net.WebException] {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        return 0
    }
}

$processo = $null
$file = $null
$riuscito = $false
try {
    if ($Uri -cnotmatch '\Acnassist:([A-Za-z0-9_-]{43})\z') { throw 'Richiesta non valida. Riprova dal portale.' }
    $token = $Matches[1]
    if ($SHARE -like '*DA-CONFIGURARE*') { throw "Programma non configurato. Chiama l'ufficio IT." }

    $nome = 'cn-' + [guid]::NewGuid().ToString('N') + '.msrcincident'
    $file = $SHARE + '\' + $nome
    $codice = New-Codice

    $avvio = New-Object System.Diagnostics.ProcessStartInfo
    $avvio.FileName = [System.IO.Path]::Combine([System.Environment]::SystemDirectory, 'msra.exe')
    $avvio.Arguments = '/saveasfile "' + $file + '" ' + $codice
    # msra ha uiAccess nel manifesto: avviato senza la shell di Windows risponde «servono privilegi elevati».
    $avvio.UseShellExecute = $true
    $processo = [System.Diagnostics.Process]::Start($avvio)

    # L'HUB si contatta solo dopo che il file è sulla share: fuori da LAN e VPN il codice non parte.
    $fine = [DateTime]::UtcNow.AddSeconds($ATTESA_FILE_SECONDI)
    $pronto = $false
    while (-not $pronto -and [DateTime]::UtcNow -lt $fine) {
        [System.Threading.Thread]::Sleep(500)
        $info = New-Object System.IO.FileInfo $file
        $pronto = $info.Exists -and $info.Length -gt 0
    }
    if (-not $pronto) { throw "Windows non ha creato l'invito. Controlla di essere in azienda o in VPN e riprova." }

    $dati = @{}
    $dati.Add('token', $token)
    $dati.Add('codice', $codice)
    $dati.Add('nome_file', $nome)
    $dati.Add('nome_pc', [System.Environment]::MachineName)
    $dati.Add('utente', [System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
    $stato = Send-Hub '/assistenza-remota/client/pronta/' $dati
    switch ($stato) {
        200 { $riuscito = $true }
        409 { throw "Su questo PC c'è già una richiesta aperta." }
        403 { throw 'La richiesta è scaduta. Premi di nuovo «Richiedi assistenza» nel portale.' }
        default { throw "Il portale non ha accettato la richiesta. Riprova o chiama l'ufficio IT." }
    }
} catch {
    # Solo i testi scritti qui sopra: gli altri errori possono contenere il percorso o il codice.
    $testo = "Non riesco a preparare l'assistenza. Chiama l'ufficio IT."
    if ($_.Exception -is [System.Management.Automation.RuntimeException] -and $_.FullyQualifiedErrorId -eq $_.Exception.Message) {
        $testo = $_.Exception.Message
    }
    Show-Avviso $testo
} finally {
    $codice = $null; $token = $null; $dati = $null
    if (-not $riuscito) {
        if ($processo) { try { if (-not $processo.HasExited) { $processo.Kill() } } catch { } }
        if ($file) { try { [System.IO.File]::Delete($file) } catch { } }
    }
}
if ($riuscito) { exit 0 }
exit 1
