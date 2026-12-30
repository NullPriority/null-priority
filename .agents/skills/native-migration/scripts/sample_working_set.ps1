param(
    [Parameter(Mandatory)][string]$Binary,
    [Parameter(Mandatory)][string]$BinarySha256,
    [Parameter(Mandatory)][string]$Artifact,
    [Parameter(Mandatory)][string]$ArtifactSha256,
    [Parameter(Mandatory)][ValidateSet('legacy-pod','development-tail-pod')][string]$Workload,
    [Parameter(Mandatory)][string]$Output
)

$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Output) { throw "Receipt already exists: $Output" }
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $Binary).Hash -ne $BinarySha256) {
    throw 'Strict binary digest mismatch'
}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $Artifact).Hash -ne $ArtifactSha256) {
    throw 'Prepared artifact digest mismatch'
}

$info = [System.Diagnostics.ProcessStartInfo]::new()
$info.FileName = (Resolve-Path -LiteralPath $Binary).Path
$info.UseShellExecute = $false
$info.CreateNoWindow = $true
$info.RedirectStandardOutput = $true
$info.RedirectStandardError = $true
$arguments = @(
    'play', '--artifact', (Resolve-Path -LiteralPath $Artifact).Path, '--format', 'pod',
    '--first', '0', '--life', '40', '--games', '1', '--jobs', '1', '--max-ms', '30000'
)
if ($Workload -eq 'legacy-pod') {
    $arguments += @('--seed', '6173002', '--policy', 'bounded-aggro-v1.1', '--max-decisions', '8000',
        '--deck', 'Cliff runners', '--deck', 'Wing patrol', '--deck', 'Cliff runners', '--deck', 'Wing patrol')
} else {
    $arguments += @('--seed', '6241002', '--policy', 'bounded-tactics-v2', '--max-decisions', '12000',
        '--deck', 'Cinder line', '--deck', 'Spring tide', '--deck', 'Wing guard', '--deck', 'Armory')
}
foreach ($argument in $arguments) { $info.ArgumentList.Add($argument) }

$clock = [Diagnostics.Stopwatch]::StartNew()
$process = [Diagnostics.Process]::Start($info)
$stdout = $process.StandardOutput.ReadToEndAsync()
$stderr = $process.StandardError.ReadToEndAsync()
$peak = 0L
$timedOut = $false
try {
    do {
        try {
            $process.Refresh()
            $peak = [math]::Max($peak, $process.PeakWorkingSet64)
        } catch [System.InvalidOperationException] {
            # A fast exit can make the last sample unavailable.
        } catch [System.ComponentModel.Win32Exception] {
            # Preserve a missing or partial observation instead of sampling other processes.
        }
        if ($clock.Elapsed.TotalSeconds -ge 60 -and !$process.HasExited) {
            $timedOut = $true
            $process.Kill()
            break
        }
    } while (!$process.WaitForExit(10))
    $process.WaitForExit()
    $elapsed = $clock.Elapsed.TotalMilliseconds
    $outcome = $null
    $raw = $stdout.GetAwaiter().GetResult()
    if ($raw) {
        try { $outcome = $raw | ConvertFrom-Json } catch [System.ArgumentException] {}
    }
    $receipt = [ordered]@{
        workload = $Workload
        binary_sha256 = $BinarySha256
        artifact_sha256 = $ArtifactSha256
        observed_peak_working_set_bytes = $(if ($peak -gt 0) { $peak } else { $null })
        exit_code = $process.ExitCode
        timed_out = $timedOut
        external_elapsed_ms = $elapsed
        native_report = $outcome
        stderr = $stderr.GetAwaiter().GetResult()
    }
    $receipt | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $Output
} finally {
    $process.Dispose()
}
