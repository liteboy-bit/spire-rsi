param(
    [int]$Seed = 2000,
    [string]$Character = "IRONCLAD",
    [int]$Ascension = 10,
    [int]$MaxDecisions = 2000,
    [string]$OutputDir = "artifacts\p-group\dsh-smoke",
    [string]$Dsh = "C:\Users\zouwei\bin\dsh.cmd"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ResolvedOutput = if ([System.IO.Path]::IsPathRooted($OutputDir)) { $OutputDir } else { Join-Path $RepoRoot $OutputDir }
New-Item -ItemType Directory -Force -Path $ResolvedOutput | Out-Null
if (Test-Path -LiteralPath (Join-Path $ResolvedOutput "summary.json")) {
    throw "Refusing to overwrite an existing P-group run in $ResolvedOutput"
}

$env:SPIRE_P_ROOT = $RepoRoot
$env:SPIRE_P_PYTHON = "C:\Users\zouwei\AppData\Local\Programs\Python\Python312\python.exe"
$env:SPIRE_P_SEED = "$Seed"
$env:SPIRE_P_CHARACTER = $Character
$env:SPIRE_P_ASCENSION = "$Ascension"
$env:SPIRE_P_MAX_DECISIONS = "$MaxDecisions"
$env:SPIRE_P_OUTPUT_DIR = $ResolvedOutput

$patch = Join-Path $RepoRoot "configs\dsh-spire-p.patch.yml"
$events = Join-Path $ResolvedOutput "dsh-events.jsonl"
$stderr = Join-Path $ResolvedOutput "dsh-stderr.log"
$meta = Join-Path $ResolvedOutput "process.json"
$prompt = "Play this Slay the Spire 2 run through only the spire MCP tools. Call observe, then choose and submit legal actions with step until the returned STATUS is WIN or LOSS. Never stop while STATUS is IN_PROGRESS. Do not ask questions. At the end, report the final STATUS and FURTHEST_FLOOR."

$version = (& $Dsh --version 2>$null | Select-Object -First 1).Trim()
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = $utf8NoBom
$OutputEncoding = $utf8NoBom
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'
$ErrorActionPreference = "Continue"
$watch = [System.Diagnostics.Stopwatch]::StartNew()
& (Join-Path $PSScriptRoot "with_dsh_gateway.ps1") $Dsh --profile headless --patch $patch --json $prompt 1> $events 2> $stderr
$code = $LASTEXITCODE
$watch.Stop()
$ErrorActionPreference = "Stop"
@{ dsh_exit = $code; process_wall_seconds = [math]::Round($watch.Elapsed.TotalSeconds, 3); dsh_version = $version } | ConvertTo-Json | Set-Content -LiteralPath $meta -Encoding utf8
"DSH_EXIT=$code"
"EVENTS=$events"
"STDERR=$stderr"
"META=$meta"
exit $code
