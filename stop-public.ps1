param([string]$DataDir)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot 'smartrecruit-backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Не найдено .venv.' }
$stopArgs = @((Join-Path $PSScriptRoot 'smartrecruit-backend\public_launcher.py'), 'stop')
if ($DataDir) { $stopArgs += @('--data-dir', [IO.Path]::GetFullPath($DataDir)) }
& $python @stopArgs
if ($LASTEXITCODE -ne 0) { throw 'Остановка не завершена. Допуск следует проверить.' }
