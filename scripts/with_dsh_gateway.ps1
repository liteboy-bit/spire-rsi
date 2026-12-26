$ErrorActionPreference = "Stop"
$Command = @($args)

if (-not $Command -or $Command.Count -eq 0) {
    throw "Usage: with_dsh_gateway.ps1 <command> [args...]"
}

$CredentialFile = $env:DSH_CREDENTIAL_FILE
if ([string]::IsNullOrWhiteSpace($CredentialFile)) {
    if ($env:DSH_HOME) {
        $CredentialFile = Join-Path $env:DSH_HOME ".credentials.yaml"
    } else {
        $CredentialFile = Join-Path $env:USERPROFILE ".dsh-beta\.credentials.yaml"
    }
}

if (-not (Test-Path -LiteralPath $CredentialFile)) {
    throw "DSH credential file not found: $CredentialFile"
}

# Print only the requested value; capture it so it never appears in the process list.
$key = & python -c "import sys, yaml; d = yaml.safe_load(open(sys.argv[1], encoding='utf-8')); print((d.get('refs') or {}).get('VOLC_GATEWAY_API_KEY', ''))" $CredentialFile
if ($LASTEXITCODE -ne 0) {
    throw "Failed to read $CredentialFile"
}
$key = ($key | Select-Object -First 1).Trim()
if ([string]::IsNullOrWhiteSpace($key)) {
    throw "VOLC_GATEWAY_API_KEY is missing from $CredentialFile"
}

$env:SPIRE_LLM_API_KEY = $key
$env:VOLC_GATEWAY_API_KEY = $key
if (-not $env:SPIRE_LLM_BASE_URL) {
    $env:SPIRE_LLM_BASE_URL = "https://st8tp3ajl0df3n8b8l8qu.apigateway-cn-beijing.volceapi.com/v1"
}
if (-not $env:SPIRE_LLM_MODEL) {
    $env:SPIRE_LLM_MODEL = "deepseek-v4.1-flash"
}
if (-not $env:SPIRE_LLM_REASONING_EFFORT) {
    $env:SPIRE_LLM_REASONING_EFFORT = "xhigh"
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$srcPath = Join-Path $repoRoot "src"
if ($env:PYTHONPATH) {
    $env:PYTHONPATH = "$srcPath;$env:PYTHONPATH"
} else {
    $env:PYTHONPATH = $srcPath
}

$ErrorActionPreference = "Continue"
if ($Command.Count -eq 1) {
    & $Command[0]
} else {
    & $Command[0] @($Command[1..($Command.Count - 1)])
}
exit $LASTEXITCODE
