#requires -Version 5.1
<#
Refresh the GitHub issue view for spire-rsi.

- Reads GitHub issues (including closed ones) through the REST API.
- Writes a committed Markdown snapshot to docs/GITHUB-ISSUES.md.
- Writes a raw, ignored snapshot to artifacts/github/issues.json.
- With -UpdateIssues, keeps one managed status block in each M0-M4 issue
  coordinated with docs/TASKS.md and closes a milestone issue once every
  checked task in that milestone is complete.

Credentials are read from GITHUB_TOKEN/GH_TOKEN, or from git's credential
helper. They are never printed or written to disk.
#>
[CmdletBinding()]
param(
    [string]$Repo = 'liteboy-bit/spire-rsi',
    [string]$RepoRoot = '',
    [switch]$UpdateIssues,
    [string]$Proxy = 'http://127.0.0.1:10808'
)

$ErrorActionPreference = 'Stop'
if (-not $RepoRoot) {
    $RepoRoot = Split-Path -Parent $PSScriptRoot
}

function Get-GitHubToken {
    if ($env:GITHUB_TOKEN) { return $env:GITHUB_TOKEN }
    if ($env:GH_TOKEN) { return $env:GH_TOKEN }

    $credentialInput = "protocol=https`nhost=github.com`n`n"
    $lines = $credentialInput | & git credential fill 2>$null
    foreach ($line in $lines) {
        if ($line -match '^password=(.*)$') {
            return $Matches[1]
        }
    }
    throw 'No GitHub credential found (set GITHUB_TOKEN/GH_TOKEN or configure git credential helper).'
}

function Invoke-GitHubApi {
    param(
        [Parameter(Mandatory = $true)][string]$Method,
        [Parameter(Mandatory = $true)][string]$Uri,
        [object]$Body = $null,
        [Parameter(Mandatory = $true)][hashtable]$Headers
    )

    $params = @{
        Method      = $Method
        Uri         = $Uri
        Headers     = $Headers
        TimeoutSec  = 60
        ErrorAction = 'Stop'
    }
    if ($null -ne $Body) {
        $params.ContentType = 'application/json; charset=utf-8'
        $params.Body = [System.Text.Encoding]::UTF8.GetBytes(
            ($Body | ConvertTo-Json -Depth 20 -Compress)
        )
    }

    try {
        return Invoke-RestMethod @params
    } catch {
        $firstError = $_.Exception.Message
        if ($Proxy) {
            try {
                $params.Proxy = $Proxy
                return Invoke-RestMethod @params
            } catch {
                throw "GitHub API failed directly ($firstError) and via proxy ($($_.Exception.Message))"
            }
        }
        throw
    }
}

function Get-MilestoneProgress {
    param([string]$TasksPath)

    $total = @{ M0 = 0; M1 = 0; M2 = 0; M3 = 0; M4 = 0 }
    $done = @{ M0 = 0; M1 = 0; M2 = 0; M3 = 0; M4 = 0 }
    foreach ($line in (Get-Content -LiteralPath $TasksPath -Encoding UTF8)) {
        if ($line -match '^\s*-\s*\[([ xX])\]\s*\*\*(M[0-4])-') {
            $milestone = $Matches[2]
            $total[$milestone] = [int]$total[$milestone] + 1
            if ($Matches[1] -ne ' ') {
                $done[$milestone] = [int]$done[$milestone] + 1
            }
        }
    }

    $progress = @{}
    foreach ($milestone in @('M0', 'M1', 'M2', 'M3', 'M4')) {
        $t = [int]$total[$milestone]
        $d = [int]$done[$milestone]
        if ($t -eq 0) {
            $status = '未知'
        } elseif ($d -eq $t) {
            $status = '已完成'
        } elseif ($d -gt 0) {
            $status = '进行中'
        } else {
            $status = '待办'
        }
        $progress[$milestone] = [pscustomobject]@{
            Done   = $d
            Total  = $t
            Status = $status
        }
    }
    return $progress
}

function Set-ManagedStatusBlock {
    param(
        [string]$Body,
        [string]$Status,
        [int]$Done,
        [int]$Total
    )

    $block = @"
<!-- SPIRE-RSI-STATUS:START -->
> 自动状态刷新：**$Status**（$Done/$Total 项）。来源：[docs/TASKS.md](docs/TASKS.md) · [docs/PROGRESS.md](docs/PROGRESS.md)
<!-- SPIRE-RSI-STATUS:END -->
"@
    $pattern = '(?s)<!-- SPIRE-RSI-STATUS:START -->.*?<!-- SPIRE-RSI-STATUS:END -->'
    if ($Body -and [regex]::IsMatch($Body, $pattern)) {
        return [regex]::Replace($Body, $pattern, { param($match) $block })
    }
    if ($Body) {
        return $Body.TrimEnd() + "`n`n" + $block
    }
    return $block
}

$token = Get-GitHubToken
$headers = @{
    Authorization          = "Bearer $token"
    Accept                 = 'application/vnd.github+json'
    'X-GitHub-Api-Version' = '2022-11-28'
    'User-Agent'           = 'spire-rsi-issue-tracker'
}

$issues = @()
for ($page = 1; $page -le 20; $page++) {
    $uri = "https://api.github.com/repos/$Repo/issues?state=all&per_page=100&page=$page"
    $batch = @(Invoke-GitHubApi -Method Get -Uri $uri -Headers $headers)
    if ($batch.Count -eq 1 -and $batch[0] -is [System.Array]) {
        $batch = @($batch[0])
    }
    if ($batch.Count -eq 0) { break }
    $issues += $batch
    if ($batch.Count -lt 100) { break }
}

$realIssues = @($issues | Where-Object { -not $_.pull_request })
$openCount = @($realIssues | Where-Object { $_.state -eq 'open' }).Count
$closedCount = @($realIssues | Where-Object { $_.state -eq 'closed' }).Count
$tasksPath = Join-Path $RepoRoot 'docs\TASKS.md'
$progress = Get-MilestoneProgress -TasksPath $tasksPath
$now = (Get-Date).ToString('yyyy-MM-dd HH:mm zzz')

$rows = @()
foreach ($issue in ($realIssues | Sort-Object number)) {
    $milestone = $null
    if ($issue.title -match '^(M[0-4])\s*[:：]') {
        $milestone = $Matches[1]
    }
    $localStatus = '-'
    $localProgress = '-'
    if ($milestone) {
        $p = $progress[$milestone]
        $localStatus = $p.Status
        $localProgress = "$($p.Done)/$($p.Total)"
    }
    $labels = @($issue.labels | ForEach-Object { $_.name }) -join ', '
    $assignees = @($issue.assignees | ForEach-Object { $_.login }) -join ', '
    $tagParts = @()
    if ($labels) { $tagParts += $labels }
    if ($assignees) { $tagParts += $assignees }
    $tagText = ($tagParts -join ' / ')
    if (-not $tagText) { $tagText = '-' }

    $rows += ('| [#{0}]({1}) | {2} | {3} | {4} | {5} | {6} | {7} |' -f `
        $issue.number, $issue.html_url, $issue.state, $localStatus, $localProgress,
        ($issue.title -replace '\|', '\|'), $tagText, $issue.updated_at)

    if ($UpdateIssues -and $milestone) {
        $p = $progress[$milestone]
        $newBody = Set-ManagedStatusBlock -Body ([string]$issue.body) -Status $p.Status -Done $p.Done -Total $p.Total
        $patchBody = @{}
        if ($newBody -ne [string]$issue.body) {
            $patchBody.body = $newBody
        }
        $closeNow = ($issue.state -eq 'open' -and $p.Status -eq '已完成')
        if ($closeNow) {
            $patchBody.state = 'closed'
            $patchBody.state_reason = 'completed'
        }
        if ($patchBody.Count -gt 0) {
            $uri = "https://api.github.com/repos/$Repo/issues/$($issue.number)"
            Invoke-GitHubApi -Method Patch -Uri $uri -Body $patchBody -Headers $headers | Out-Null
            Write-Output ("ISSUE_UPDATED #{0} local={1} {2}/{3} close={4}" -f $issue.number, $p.Status, $p.Done, $p.Total, $closeNow)
        }
    }
}

$markdown = @"
# GitHub Issue 状态

最后刷新：$now

仓库：[liteboy-bit/spire-rsi](https://github.com/$Repo)

- Open：$openCount
- Closed：$closedCount
- 本地里程碑状态来自 [TASKS.md](TASKS.md)；GitHub 状态来自 REST API。
- 自动刷新命令：`scripts/sync_github_issues.ps1 -UpdateIssues`

| Issue | GitHub 状态 | 本地里程碑 | 本地进度 | 标题 | 标签 / 负责人 | GitHub 最近更新 |
| --- | --- | --- | --- | --- | --- | --- |
$($rows -join "`n")
"@

$docsPath = Join-Path $RepoRoot 'docs\GITHUB-ISSUES.md'
$docsPath | Split-Path -Parent | ForEach-Object { New-Item -ItemType Directory -Force -Path $_ | Out-Null }
[System.IO.File]::WriteAllText($docsPath, $markdown, (New-Object System.Text.UTF8Encoding($false)))

$snapshotPath = Join-Path $RepoRoot 'artifacts\github\issues.json'
New-Item -ItemType Directory -Force -Path ($snapshotPath | Split-Path -Parent) | Out-Null
$snapshot = [ordered]@{
    fetched_at = (Get-Date).ToString('o')
    repo = $Repo
    open = $openCount
    closed = $closedCount
    issues = @($realIssues | ForEach-Object {
        [ordered]@{
            number = $_.number
            title = $_.title
            state = $_.state
            updated_at = $_.updated_at
            closed_at = $_.closed_at
            html_url = $_.html_url
            labels = @($_.labels | ForEach-Object { $_.name })
            assignees = @($_.assignees | ForEach-Object { $_.login })
        }
    })
}
[System.IO.File]::WriteAllText(
    $snapshotPath,
    ($snapshot | ConvertTo-Json -Depth 10),
    (New-Object System.Text.UTF8Encoding($false))
)

Write-Output "REPO=$Repo OPEN=$openCount CLOSED=$closedCount ISSUES=$($realIssues.Count) DOC=$docsPath"
foreach ($issue in ($realIssues | Sort-Object number)) {
    Write-Output ("ISSUE #{0} [{1}] {2}" -f $issue.number, $issue.state, $issue.title)
}
