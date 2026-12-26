# Makes the key the phone app is signed with. Once: a phone takes a new version of the app only when it is signed with the same key.
# It writes one line to triple-phone-key.txt on the desktop and copies it. Put it into GitHub: the repository > Settings > Secrets and
# variables > Actions > New repository secret, named PHONE_KEY. Keep the file somewhere safe and show it to nobody.
param([string]$Out = (Join-Path ([Environment]::GetFolderPath("Desktop")) "triple-phone-key.txt"))
$ErrorActionPreference = "Stop"
if (Test-Path $Out) { throw "There is a key already: $Out. A phone with the app would refuse versions signed with another one." }

$bytes = New-Object byte[] 24
$random = [Security.Cryptography.RandomNumberGenerator]::Create(); $random.GetBytes($bytes); $random.Dispose()
$password = -join ($bytes | ForEach-Object { $_.ToString("x2") })
$pfx = [IO.Path]::GetTempFileName()
$cert = New-SelfSignedCertificate -Subject "CN=Triple phone app" -CertStoreLocation Cert:\CurrentUser\My -KeyAlgorithm RSA -KeyLength 3072 `
    -KeyExportPolicy Exportable -KeyUsage DigitalSignature -NotAfter (Get-Date).AddYears(40)
try {
    Export-PfxCertificate -Cert $cert -FilePath $pfx -Password (ConvertTo-SecureString $password -AsPlainText -Force) | Out-Null
    $line = "$password " + [Convert]::ToBase64String([IO.File]::ReadAllBytes($pfx))
} finally {
    Remove-Item -Path "Cert:\CurrentUser\My\$($cert.Thumbprint)" -DeleteKey
    Remove-Item $pfx
}
[IO.File]::WriteAllText($Out, $line)
try { Set-Clipboard $line } catch { Write-Host "(not copied: open the file and copy its line)" }
Write-Host "Made: $Out"
Write-Host "Its line is copied. Paste it as the secret PHONE_KEY at https://github.com/heojaewon1211-spec/triple/settings/secrets/actions/new"
