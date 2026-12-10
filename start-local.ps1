$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'smartrecruit-backend\.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'smartrecruit-backend\run.py')
