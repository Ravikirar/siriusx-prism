<#
  Builds SiriusX Prism for Windows: tests, PyInstaller app, offline self-test,
  installer (Inno Setup 6), portable ZIP, SHA256SUMS and latest.json.
  Makes no provider calls. Run from the repository root:
      powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1
#>
param([switch]$SkipInstaller)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

Step 'Python 3.12 build environment'
$py = if ($env:PYTHON) { $env:PYTHON } else { 'py' }
$pyArgs = @()
if (-not $env:PYTHON) {
  # Prefer 3.12 (the CI version); 3.13 is also tested and uses the same lock file.
  $pyArgs = if ((& py -3.12 -c "print(1)" 2>$null) -eq '1') { @('-3.12') }
            elseif ((& py -3.13 -c "print(1)" 2>$null) -eq '1') { @('-3.13') }
            else { throw 'Python 3.12 or 3.13 is required (py launcher not found or no matching version).' }
}
Remove-Item -Recurse -Force .venv-build -ErrorAction SilentlyContinue
& $py @pyArgs -m venv .venv-build
$venv = Join-Path (Get-Location) '.venv-build\Scripts\python.exe'
& $venv -m pip install --upgrade --quiet pip
& $venv -m pip install --quiet --require-hashes -r requirements\windows.lock
if ($LASTEXITCODE) { throw 'Dependency install failed' }

Step 'Tests (mock providers only)'
& $venv -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }

Step 'Application bundle'
$version = (& $venv packaging\write_version_info.py).Trim()
Remove-Item -Recurse -Force dist\SiriusXPrism -ErrorAction SilentlyContinue
& $venv -m PyInstaller --noconfirm --clean packaging\SiriusXPrism.spec
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
$exe = 'dist\SiriusXPrism\SiriusXPrism.exe'

Step 'Packaged offline self-test'
$test = Start-Process -FilePath $exe -ArgumentList '--self-test' -Wait -PassThru -WindowStyle Hidden
if ($test.ExitCode -ne 0) { throw "Self-test failed with exit code $($test.ExitCode)" }
Write-Host 'Self-test passed.'

Step 'Portable ZIP'
New-Item -ItemType Directory -Force dist\release | Out-Null
$zip = "dist\release\SiriusX-Prism-$version-Windows-x64-Portable.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path dist\SiriusXPrism -DestinationPath $zip

if (-not $SkipInstaller) {
  Step 'Installer'
  $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $iscc) { throw 'Inno Setup 6 not found. Install it with: winget install JRSoftware.InnoSetup' }
  Invoke-WebRequest 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile build\MicrosoftEdgeWebview2Setup.exe
  $sig = Get-AuthenticodeSignature build\MicrosoftEdgeWebview2Setup.exe
  if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft Corporation') { throw 'WebView2 bootstrapper signature check failed' }
  & $iscc "/DAppVersion=$version" packaging\installer.iss
  if ($LASTEXITCODE) { throw 'Inno Setup failed' }
  Copy-Item "dist\installer\SiriusX-Prism-$version-Windows-x64-Setup.exe" dist\release\
}

if ($env:SIGN_PFX_BASE64) {
  Step 'Code signing'
  $pfx = Join-Path $env:RUNNER_TEMP 'sign.pfx'
  [IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:SIGN_PFX_BASE64))
  $signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" | Sort-Object FullName -Descending | Select-Object -First 1
  Get-ChildItem dist\release\*.exe | ForEach-Object {
    & $signtool.FullName sign /f $pfx /p $env:SIGN_PFX_PASSWORD /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $_.FullName
  }
  Remove-Item $pfx
}

Step 'Checksums and update manifest'
Push-Location dist\release
Get-ChildItem -File -Exclude SHA256SUMS.txt, latest.json | ForEach-Object {
  "{0}  {1}" -f (Get-FileHash $_.Name -Algorithm SHA256).Hash.ToLower(), $_.Name
} | Set-Content SHA256SUMS.txt -Encoding ascii
@{ version = $version; download = 'https://siriusxai.com/downloads/siriusx-prism/windows';
   notes = 'https://siriusxai.com/prism' } | ConvertTo-Json | Set-Content latest.json -Encoding utf8
Get-Content SHA256SUMS.txt
Pop-Location
Write-Host "`nDone: dist\release" -ForegroundColor Green
