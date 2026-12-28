<#
Live acceptance of the six finance agents with the real Claude API.
Uses synthetic companies on the staging database (127.0.0.1:55434) only. Costs money, up to -BudgetUsd.

  .\scripts\run_live_ai_acceptance.ps1                      asks for the key, then runs
  .\scripts\run_live_ai_acceptance.ps1 -Agent ar_intelligence   checks reported for one agent (all six still run)
  .\scripts\run_live_ai_acceptance.ps1 -Rehearsal           no key, no cost, mocked answers (not acceptance)

The key is typed hidden, kept in this process only and never written to disk.
#>
param(
    [string]$Model = "claude-sonnet-4-6",
    [ValidateRange(1, 10)][double]$BudgetUsd = 4,
    [string]$Agent = "",
    [string]$Python = "python",
    [switch]$Rehearsal
)
$names = "RUN_LIVE_AI_TESTS", "DATABASE_URL", "ENVIRONMENT", "ANTHROPIC_MODEL", "LIVE_AI_BUDGET_USD", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"
$saved = @{}
foreach ($n in $names) { $saved[$n] = [Environment]::GetEnvironmentVariable($n, "Process") }
Push-Location (Join-Path $PSScriptRoot "..")
try {
    if ($Rehearsal) { $env:RUN_LIVE_AI_TESTS = "rehearsal" }
    else {
        $env:RUN_LIVE_AI_TESTS = "1"
        $env:ANTHROPIC_BASE_URL = $null
        if (-not $env:ANTHROPIC_API_KEY) {
            $secure = Read-Host "Claude API key for staging (hidden)" -AsSecureString
            $env:ANTHROPIC_API_KEY = (New-Object System.Net.NetworkCredential("", $secure)).Password
        }
    }
    # Password of the local, synthetic staging container only.
    $env:DATABASE_URL = "postgresql+psycopg2://baselinen:baselinen@127.0.0.1:55434/ap_slice1_baseline_n"
    $env:ENVIRONMENT = "staging"
    $env:ANTHROPIC_MODEL = $Model
    $env:LIVE_AI_BUDGET_USD = "$BudgetUsd"
    $pick = @()
    if ($Agent) { $pick = @("-k", $Agent) }
    & $Python -m pytest tests/test_live_ai_agents.py -v -s -p no:cacheprovider --tb=short @pick
    $code = $LASTEXITCODE
}
finally {
    foreach ($n in $names) { [Environment]::SetEnvironmentVariable($n, $saved[$n], "Process") }
    Pop-Location
}
exit $code
