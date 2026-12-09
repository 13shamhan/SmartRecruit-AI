param([string]$DataDir, [string]$Cloudflared)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot 'smartrecruit-backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Не найдено .venv. Проверьте README.md.' }
$launchArgs = @((Join-Path $PSScriptRoot 'smartrecruit-backend\public_launcher.py'), 'start')
if ($DataDir) { $launchArgs += @('--data-dir', [IO.Path]::GetFullPath($DataDir)) }
if ($Cloudflared) { $launchArgs += @('--cloudflared', [IO.Path]::GetFullPath($Cloudflared)) }
& $python @launchArgs
if ($LASTEXITCODE -ne 0) { throw 'Публичный запуск не выполнен. Причина указана выше.' }
