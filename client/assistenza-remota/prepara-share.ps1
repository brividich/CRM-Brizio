<#
  Crea la cartella condivisa degli inviti con i permessi minimi. Da eseguire sul file server, come amministratore.
  Provare prima con -WhatIf.

    .\prepara-share.ps1 -Percorso D:\Condivise\AssistenzaRemota -Dipendenti 'ESEMPIO\Domain Users' `
        -Tecnici 'ESEMPIO\GG-Assistenza-Tecnici' -AccountHub 'ESEMPIO\SERVERHUB$' -WhatIf

  Dipendenti: creano file, non vedono l'elenco e non leggono quelli altrui; sul proprio possono tutto il necessario.
  Tecnici: leggono ed eliminano. Account HUB: elenca ed elimina, non legge il contenuto.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)][string]$Percorso,
    [Parameter(Mandatory = $true)][string]$Dipendenti,
    [Parameter(Mandatory = $true)][string]$Tecnici,
    [Parameter(Mandatory = $true)][string]$AccountHub,
    [string]$Nome = 'AssistenzaRemota$'
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function New-Regola($Chi, [string]$Diritti, [string]$Eredita, [string]$Propaga) {
    New-Object System.Security.AccessControl.FileSystemAccessRule($Chi, $Diritti, $Eredita, $Propaga, 'Allow')
}
function Get-Sid([string]$Valore) { New-Object System.Security.Principal.SecurityIdentifier($Valore) }

if ($PSCmdlet.ShouldProcess($Percorso, 'Crea cartella e imposta i permessi NTFS')) {
    [void](New-Item -ItemType Directory -Path $Percorso -Force)
    $acl = New-Object System.Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    $tutto = 'ContainerInherit, ObjectInherit'
    $acl.AddAccessRule((New-Regola (Get-Sid 'S-1-5-18') 'FullControl' $tutto 'None'))
    $acl.AddAccessRule((New-Regola (Get-Sid 'S-1-5-32-544') 'FullControl' $tutto 'None'))
    # Solo questa cartella: attraversare e creare file, senza elencarli.
    $acl.AddAccessRule((New-Regola $Dipendenti 'Traverse, CreateFiles, ReadAttributes, ReadPermissions, Synchronize' 'None' 'None'))
    # CREATOR OWNER, solo sui file: chi crea l'invito gestisce il suo.
    $acl.AddAccessRule((New-Regola (Get-Sid 'S-1-3-0') 'Modify, Synchronize' 'ObjectInherit' 'InheritOnly'))
    $acl.AddAccessRule((New-Regola $Tecnici 'ReadAndExecute, Delete, Synchronize' $tutto 'None'))
    $acl.AddAccessRule((New-Regola $AccountHub 'ListDirectory, Traverse, ReadAttributes, Synchronize' 'None' 'None'))
    $acl.AddAccessRule((New-Regola $AccountHub 'ReadAttributes, Delete, Synchronize' 'ObjectInherit' 'InheritOnly'))
    Set-Acl -LiteralPath $Percorso -AclObject $acl
}
if ($PSCmdlet.ShouldProcess($Nome, 'Crea condivisione SMB cifrata')) {
    New-SmbShare -Name $Nome -Path $Percorso -ChangeAccess $Dipendenti, $Tecnici, $AccountHub `
        -FolderEnumerationMode AccessBased -EncryptData $true -CachingMode None | Out-Null
}
