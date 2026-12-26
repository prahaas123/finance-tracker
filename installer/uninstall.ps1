# Removes the installed app. Your data in %USERPROFILE%\FinanceApp stays.

$ErrorActionPreference = 'Stop'
$target = Join-Path (Join-Path $env:LOCALAPPDATA 'Programs') 'Finance'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Finance.lnk'

try {
    $open = @(Get-Process -Name 'Finance' -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($target) })
    if ($open.Count -gt 0) { throw 'Finance is open. Close it, then uninstall again.' }
    Set-Location ([IO.Path]::GetTempPath())
    foreach ($path in $target, $shortcut, 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Finance') {
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
    }
    Write-Host 'Finance was removed. Your data is still in the FinanceApp folder in your user folder.' -ForegroundColor Green
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
}
Start-Sleep -Seconds 4
