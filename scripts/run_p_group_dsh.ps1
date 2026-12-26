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
$prompt = "Play this Slay the Spire 2 run through only the spire MCP tools. Call observe, then choose and submit legal actions with step until the returned STATUS is WIN or LOSS. Never stop while STATUS is IN_PROGRESS. Do not ask questions. At the end, report the final STATUS and FURTHEST_FLOOR."

& (Join-Path $PSScriptRoot "with_dsh_gateway.ps1") $Dsh --profile headless --patch $patch --json $prompt *> $events
$code = $LASTEXITCODE
"DSH_EXIT=$code"
"EVENTS=$events"
exit $code
