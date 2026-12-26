param(
    [string]$Repo = "",
    [switch]$Merge
)

$ErrorActionPreference = "Continue"
if (-not $Repo) {
    $Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}
$Repo = (Resolve-Path $Repo).Path
$Proxy = "http://127.0.0.1:10808"

"repo=$Repo"

$dirty = @(& git -C $Repo status --porcelain)
$clean = [string]::IsNullOrWhiteSpace(($dirty -join " "))
"worktree_clean=$clean"

& git -C $Repo fetch origin --prune 2>$null
if ($LASTEXITCODE -ne 0) {
    "direct_fetch=failed; retrying_with_local_proxy"
    & git -C $Repo -c "http.proxy=$Proxy" -c "https.proxy=$Proxy" -c http.version=HTTP/1.1 fetch origin --prune 2>$null
}
if ($LASTEXITCODE -ne 0) {
    "FETCH=failed"
    exit 1
}
"FETCH=ok"

$incoming = @(& git -C $Repo log --format="%h %an | %ad | %s" --date=iso-strict "HEAD..origin/main")
"incoming_commits=$($incoming.Count)"
foreach ($line in $incoming) {
    "  $line"
}

if ($Merge) {
    if ($dirty.Count -gt 0) {
        "MERGE=skipped_dirty"
        exit 2
    }
    & git -C $Repo merge-base --is-ancestor HEAD origin/main
    if ($LASTEXITCODE -ne 0) {
        "MERGE=blocked_diverged"
        exit 3
    }
    if ($incoming.Count -eq 0) {
        "MERGE=already_up_to_date"
    } else {
        & git -C $Repo merge --ff-only origin/main
        if ($LASTEXITCODE -ne 0) {
            "MERGE=failed"
            exit 4
        }
        "MERGE=fast_forward"
    }
}

$head = (& git -C $Repo rev-parse --short HEAD)
"head=$head"
exit 0
