# Builds Finance.exe from this folder and installs it for your account.
# Run it again after changing the code to update the installed app.
# Your data in %USERPROFILE%\FinanceApp is never touched.

param([string]$Python = 'python')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$source = Split-Path -Parent $PSScriptRoot
$build = Join-Path $source 'build'
$programs = Join-Path $env:LOCALAPPDATA 'Programs'
$target = Join-Path $programs 'Finance'
$incoming = Join-Path $programs 'Finance.new'
$previous = Join-Path $programs 'Finance.old'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Finance.lnk'

function Step([string]$text) { Write-Host "`n$text" -ForegroundColor Cyan }
function Check([string]$what) { if ($LASTEXITCODE -ne 0) { throw "$what failed. The messages above say why." } }
function Remove-Folder([string]$path) { if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force } }
function Test-Running {
    @(Get-Process -Name 'Finance' -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($target) }).Count -gt 0
}

try {
    Step '1 of 5  Checking Python'
    if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) { throw 'Python was not found. Install Python 3.11 or newer, then run this again.' }
    & $Python -c 'import sys; sys.exit(sys.version_info < (3, 11))'
    if ($LASTEXITCODE -ne 0) { throw 'Finance needs Python 3.11 or newer.' }

    Step '2 of 5  Getting the build tools (a minute or two)'
    Remove-Folder $build
    $venv = Join-Path $build 'venv'
    & $Python -m venv $venv
    Check 'Creating the build environment'
    $tool = Join-Path (Join-Path $venv 'Scripts') 'python.exe'
    if (-not (Test-Path -LiteralPath $tool)) { $tool = Join-Path (Join-Path $venv 'bin') 'python' }
    & $tool -m pip install --quiet --disable-pip-version-check -r (Join-Path $source 'requirements.txt') 'pyinstaller>=6.20,<7'
    Check 'Downloading the build tools'

    Step '3 of 5  Running the tests'
    Push-Location $source
    try { & $tool -B -m unittest } finally { Pop-Location }
    Check 'A test'

    Step '4 of 5  Building Finance.exe'
    & $tool -m PyInstaller --noconfirm --log-level WARN --distpath (Join-Path $build 'dist') --workpath (Join-Path $build 'work') (Join-Path $PSScriptRoot 'finance.spec')
    Check 'The build'
    $built = Join-Path (Join-Path $build 'dist') 'Finance'
    $exe = Join-Path $built 'Finance.exe'
    if (-not (Test-Path -LiteralPath $exe)) { $exe = Join-Path $built 'Finance' }

    # The new app has to load its window library, screens and database code before it replaces the old one.
    $report = Join-Path $build 'check.txt'
    $run = Start-Process -FilePath $exe -ArgumentList '--check', "`"$report`"" -Wait -PassThru
    $said = if (Test-Path -LiteralPath $report) { (Get-Content -LiteralPath $report -Raw).Trim() } else { "It stopped with code $($run.ExitCode) and said nothing." }
    if ($said -ne 'ok') { throw "The new app didn't pass its own check, so nothing was installed.`n$said" }

    Step '5 of 5  Installing'
    if (Test-Running) {
        Write-Host 'Finance is open. Close it to continue...' -ForegroundColor Yellow
        while (Test-Running) { Start-Sleep -Milliseconds 500 }
        Start-Sleep -Seconds 1
    }
    New-Item -ItemType Directory -Force -Path $programs | Out-Null
    Remove-Folder $incoming
    Remove-Folder $previous
    Copy-Item -LiteralPath $built -Destination $incoming -Recurse
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'uninstall.ps1') -Destination $incoming
    if (Test-Path -LiteralPath $target) { Move-Item -LiteralPath $target -Destination $previous }
    try {
        Move-Item -LiteralPath $incoming -Destination $target
    } catch {
        if (Test-Path -LiteralPath $previous) { Move-Item -LiteralPath $previous -Destination $target }
        throw
    }
    Remove-Folder $previous
    $installed = Join-Path $target (Split-Path -Leaf $exe)

    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    $link.TargetPath = $installed
    $link.WorkingDirectory = $target
    $link.IconLocation = "$installed,0"
    $link.Description = 'Finance'
    $link.Save()

    $version = [regex]::Match((Get-Content -LiteralPath (Join-Path (Join-Path $source 'finance') '__init__.py') -Raw), '__version__ = "([^"]+)"').Groups[1].Value
    $entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Finance'
    New-Item -Path $entry -Force | Out-Null
    $values = @{
        DisplayName = 'Finance'; DisplayVersion = $version; DisplayIcon = $installed; InstallLocation = $target
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $target 'uninstall.ps1')`""
    }
    foreach ($name in $values.Keys) { New-ItemProperty -Path $entry -Name $name -Value $values[$name] -PropertyType String -Force | Out-Null }
    foreach ($name in 'NoModify', 'NoRepair') { New-ItemProperty -Path $entry -Name $name -Value 1 -PropertyType DWord -Force | Out-Null }

    Remove-Folder $build
    Write-Host "`nDone. Finance is in your Start menu." -ForegroundColor Green
    Start-Process -FilePath $installed
} catch {
    Write-Host "`nNot installed. $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
