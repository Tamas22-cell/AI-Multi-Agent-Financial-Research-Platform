param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'The project .venv is missing. Create it from the project directory with: py -3 -m venv .venv'
}

$previousToken = $env:RESEARCH_API_TOKEN
Push-Location -LiteralPath $root
try {
    & $python -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        throw 'Dependency installation failed.'
    }

    if ([string]::IsNullOrWhiteSpace($env:RESEARCH_API_TOKEN)) {
        $env:RESEARCH_API_TOKEN = & $python -c "import secrets; print(secrets.token_urlsafe(32))"
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($env:RESEARCH_API_TOKEN)) {
            throw 'Could not generate the local access token.'
        }
    }

    Write-Host "Dashboard: http://127.0.0.1:$Port"
    Write-Host "Access token: $env:RESEARCH_API_TOKEN"
    & $python -m uvicorn research_server:app --host 127.0.0.1 --port $Port --workers 1
    if ($LASTEXITCODE -ne 0) {
        throw "The local server exited with code $LASTEXITCODE."
    }
} finally {
    $env:RESEARCH_API_TOKEN = $previousToken
    Pop-Location
}
