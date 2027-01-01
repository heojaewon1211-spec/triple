# The key for the "install now" button (triple/updates.py). It stays on this PC and never goes to GitHub: somebody who has taken over the GitHub account could
# sign with whatever is there. Run it with Windows PowerShell:  powershell -ExecutionPolicy Bypass -File scripts\update-key.ps1 -Make
#   -Make            once: makes the key and shows its public line, which belongs into UPDATE_KEY in triple/updates.py
#   -Backup E:\      a copy on a USB stick. Without the key no later version can be put in with the "install now" button. It is not protected: lock it away
#   -Sign 2.9.1      after each release: downloads its installer and writes the .sig file, which is then added to that release
#   -Restore E:\triple-update-key.xml    on a new PC
param([switch]$Make, [string]$Backup, [string]$Restore, [string]$Sign, [string]$File,
      [string]$Folder = (Join-Path $env:LOCALAPPDATA "triple-update-key"), [string]$Out = (Join-Path ([Environment]::GetFolderPath("UserProfile")) "Downloads"))
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Security
$repo = "https://github.com/heojaewon1211-spec/triple/releases"
$place = Join-Path $Folder "key.bin"   # only this Windows user can open it

function Save-Key([string]$xml) {
    if (Test-Path $place) { throw "There is a key already: $place. Versions signed with another one would be refused." }
    New-Item -ItemType Directory -Force $Folder | Out-Null
    [IO.File]::WriteAllBytes($place, [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($xml), $null, "CurrentUser"))
}
function Read-Key {
    if (-not (Test-Path $place)) { throw "There is no key on this PC yet: -Make makes one, -Restore brings one back." }
    [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($place), $null, "CurrentUser"))
}
function New-Rsa([string]$xml) {
    $rsa = New-Object Security.Cryptography.RSACryptoServiceProvider(3072)
    $rsa.PersistKeyInCsp = $false
    if ($xml) { $rsa.FromXmlString($xml) }
    $rsa
}
function Show-Public($rsa) {
    $line = [Convert]::ToBase64String($rsa.ExportParameters($false).Modulus)
    Write-Output "PUBLIC $line"
    try { Set-Clipboard $line } catch { }
    Write-Host "This line is public (it is copied): it belongs into UPDATE_KEY in triple/updates.py."
}

if ($Make) {
    $rsa = New-Rsa; Save-Key $rsa.ToXmlString($true); Show-Public $rsa
    Write-Host "Now a copy on a USB stick, for the day this PC breaks:  -Backup E:\"
} elseif ($Restore) {
    $xml = [IO.File]::ReadAllText($Restore); $rsa = New-Rsa $xml; Save-Key $xml; Show-Public $rsa
} elseif ($Backup) {
    $to = Join-Path $Backup "triple-update-key.xml"
    if (Test-Path $to) { throw "There is a copy already: $to" }
    [IO.File]::WriteAllText($to, (Read-Key)); Write-Host "Copied to $to. Keep the stick somewhere safe and show the file to nobody."
} elseif ($Sign) {
    $rsa = New-Rsa (Read-Key)
    if ($Sign -notmatch '^\d+(\.\d+)*$') { throw "Not a version: $Sign" }
    $name = "Triple-$Sign-x64.msi"
    New-Item -ItemType Directory -Force $Out | Out-Null
    if (-not $File) {
        $File = Join-Path $Out $name; Write-Host "Downloading $name ..."
        [Net.ServicePointManager]::SecurityProtocol = "Tls12"
        (New-Object Net.WebClient).DownloadFile("$repo/download/v$Sign/$name", $File)
    }
    $stream = [IO.File]::OpenRead((Resolve-Path $File))
    try { $sha = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream)).Replace("-", "").ToLower() } finally { $stream.Close() }
    Write-Host "Version $Sign, SHA-256 $sha"
    $sig = Join-Path $Out "$name.sig"
    [IO.File]::WriteAllText($sig, [Convert]::ToBase64String($rsa.SignData([Text.Encoding]::UTF8.GetBytes("Triple $Sign $sha"), "SHA256")))
    Write-Host "Made: $sig"
    Write-Host "Add this file to the release: $repo/edit/v$Sign"
} else { Write-Host "One of -Make, -Backup, -Restore, -Sign" }
