#requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Http', 'Browser')][string]$Suite,
    [Parameter(Mandatory)][string]$Adapter,
    [Parameter(Mandatory)][string]$AdapterSha256,
    [Parameter(Mandatory)][string]$Pack,
    [Parameter(Mandatory)][string]$PackSha256,
    [Parameter(Mandatory)][string]$CardDatabase,
    [Parameter(Mandatory)][string]$CardDatabaseSha256,
    [Parameter(Mandatory)][string]$SourceCommit,
    [Parameter(Mandatory)][string]$Output,
    [string]$Repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path,
    [string]$Python,
    [string]$SourceMap,
    [ValidatePattern('^tests\.test_native_(game_(app|history)|catalog_(archive|reopen)|rewind_tape|three_player)(\.[A-Za-z_][A-Za-z_0-9]*)+$')][string[]]$HttpCase,
    [switch]$PrivateOpt,
    [switch]$Motion,
    [switch]$MotionOnly,
    [switch]$Constructed,
    [string]$NextPack,
    [string]$NextPackSha256
)

$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path -LiteralPath $Repo).Path
if (!$Python) { $Python = Join-Path $Repo '.venv/Scripts/python.exe' }
$Python = (Resolve-Path -LiteralPath $Python).Path
$Adapter = (Resolve-Path -LiteralPath $Adapter).Path
$Pack = (Resolve-Path -LiteralPath $Pack).Path
$CardDatabase = (Resolve-Path -LiteralPath $CardDatabase).Path
if ([bool]$NextPack -ne [bool]$NextPackSha256) { throw 'Supply NextPack and its exact SHA-256 together.' }
if ($NextPack) { $NextPack = (Resolve-Path -LiteralPath $NextPack).Path }
$runMotion = $Motion -or $MotionOnly
if ($runMotion -and $Suite -ne 'Browser' -or $Constructed -and $Suite -ne 'Http' -or $MotionOnly -and $PrivateOpt) { throw 'Select the corresponding native verification suite.' }

function Get-ByteSeal([string]$Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Assert-Inputs {
    $head = (& git -C $Repo rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $head -ne $SourceCommit) { throw 'The repository HEAD differs from SourceCommit.' }
    if ((Get-ByteSeal $Adapter) -ne $AdapterSha256) { throw 'Unexpected native adapter bytes.' }
    if ((Get-ByteSeal $Pack) -ne $PackSha256) { throw 'Unexpected native pack bytes.' }
    if ($NextPack -and (Get-ByteSeal $NextPack) -ne $NextPackSha256) { throw 'Unexpected successor native pack bytes.' }
    if ((Get-ByteSeal $CardDatabase) -ne $CardDatabaseSha256) { throw 'Unexpected card database bytes.' }
    if ($SourceMap) {
        $expected = Get-Content -LiteralPath $SourceMap -Raw | ConvertFrom-Json -AsHashtable
        foreach ($file in $expected.Keys) {
            $source = (Resolve-Path -LiteralPath (Join-Path $Repo $file)).Path
            if (![IO.Path]::GetRelativePath($Repo, $source).Equals($file.Replace('/', [IO.Path]::DirectorySeparatorChar)) -or
                (Get-ByteSeal $source) -ne $expected[$file]) { throw "Unexpected source bytes for $file." }
        }
    }
}

function New-LoopbackListener {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    return $listener
}

function Test-LoopbackListener([int]$Port) {
    $client = [Net.Sockets.TcpClient]::new()
    try { $client.Connect([Net.IPAddress]::Loopback, $Port); return $true }
    catch [Net.Sockets.SocketException] { return $false }
    finally { $client.Dispose() }
}

Assert-Inputs
if (Test-Path -LiteralPath $Output) { throw 'Choose a fresh output directory.' }
$outputDir = (New-Item -Path $Output -ItemType Directory).FullName
$scratch = (New-Item -Path (Join-Path $outputDir 'runtime') -ItemType Directory).FullName
$browserState = Join-Path $Repo ('local/native-app-proof-' + [guid]::NewGuid().ToString('N'))
$envValues = @{
    NP_VERIFIED_NATIVE_APP_ADAPTER = $Adapter
    NP_NATIVE_PRIVATE_OPT_SEED = $null
    NP_NATIVE_MOTION_SEEDS = $null
    NP_NATIVE_CONSTRUCTED_PACK_V5 = $(if ($Constructed) { $Pack })
    NP_NATIVE_NEXT_CERT_PACK = $NextPack
    NP_NATIVE_CERT_PACK = $Pack
    MTG_NATIVE_GAME_PACK = $Pack
    MTG_CARD_DB = $CardDatabase
    MTG_PYTHON_EXECUTABLE = $Python
    MTG_E2E_RUNTIME_DIR = $browserState
    MTG_PLAYWRIGHT_JSON = (Join-Path $outputDir 'playwright.json')
    MTG_E2E_PRODUCTION_ROOT = '0'
    QUORUNE_PLAYTEST_FIREFOX = '0'
    QUORUNE_ARTWORK_PROVIDER = 'off'
    PYTHONPATH = ((@($scratch, (Split-Path -Parent $Adapter), $Repo)) -join [IO.Path]::PathSeparator)
}
$ports = @()
if ($Suite -eq 'Browser') {
    $server = New-LoopbackListener
    try {
        $web = New-LoopbackListener
        try { $ports = @($server.LocalEndpoint.Port, $web.LocalEndpoint.Port) }
        finally { $web.Stop() }
    } finally { $server.Stop() }
    $envValues.MTG_E2E_SERVER_PORT = "$($ports[0])"
    $envValues.MTG_E2E_WEB_PORT = "$($ports[1])"
}

$previous = @{}
$log = Join-Path $outputDir 'suite.log'
$clock = [Diagnostics.Stopwatch]::StartNew()
$code = 1
$leftover = @()
$optSeed = $null
$motionSeeds = $null
try {
    foreach ($name in $envValues.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $envValues[$name], 'Process')
    }
    @'
import os
from pathlib import Path
import sys

expected = Path(os.environ["NP_VERIFIED_NATIVE_APP_ADAPTER"]).resolve(strict=True)
sys.path.insert(0, str(expected.parent))
import _quorune_rules_native as native

if Path(native.__file__).resolve() != expected or not hasattr(native, "NativeGameCatalog"):
    raise SystemExit("Unexpected native app verification adapter")
'@ | Set-Content -LiteralPath (Join-Path $scratch 'sitecustomize.py') -Encoding utf8

    Push-Location $Repo
    try {
        & $Python -B -P -c 'import _quorune_rules_native as n; print(n.__file__)' | Tee-Object -FilePath $log
        if ($LASTEXITCODE -ne 0) { throw 'The isolated native extension did not load.' }
        if ($Suite -eq 'Http') {
            if ($HttpCase) {
                & $Python -B -P -m unittest -v @HttpCase 2>&1 | Tee-Object -FilePath $log -Append
            } else {
                & $Python -B -P -m unittest discover -s tests -p 'test_native_game_app.py' -v 2>&1 | Tee-Object -FilePath $log -Append
            }
        } else {
            if ($PrivateOpt) {
                $optSeed = & $Python -B -P -c @'
from pathlib import Path
import json, os
from _quorune_rules_native import NativeGameCatalog
from tests.test_native_game_history import library_setup_seed

data = Path(os.environ["MTG_NATIVE_GAME_PACK"]).read_bytes()
pack = json.loads(data)
if pack["schema_version"] < 4:
    raise SystemExit("The browser Scry control requires a sealed V4 pack")
print(library_setup_seed(NativeGameCatalog(data), pack, "Opt", "Island", 1))
'@
                if ($LASTEXITCODE -ne 0 -or "$optSeed" -notmatch '^[1-9][0-9]*$') { throw 'No verified opening seed was available.' }
                [Environment]::SetEnvironmentVariable('NP_NATIVE_PRIVATE_OPT_SEED', "$optSeed", 'Process')
            }
            $browserFiles = @()
            if (!$MotionOnly) { $browserFiles += 'tests/native-game.spec.ts' }
            if ($runMotion) {
                $motionSeeds = & $Python -B -P -c @'
from pathlib import Path
import json, os
from _quorune_rules_native import NativeGameCatalog
from tests.test_native_game_history import motion_setup_seeds

data = Path(os.environ["MTG_NATIVE_GAME_PACK"]).read_bytes()
pack = json.loads(data)
if pack["schema_version"] < 5:
    raise SystemExit("The motion controls require the verified V5 causal-receipt pack")
print(json.dumps(motion_setup_seeds(NativeGameCatalog(data), pack)))
'@
                if ($LASTEXITCODE -ne 0 -or !$motionSeeds) { throw 'No verified opening seeds were available for motion.' }
                [Environment]::SetEnvironmentVariable('NP_NATIVE_MOTION_SEEDS', "$motionSeeds", 'Process')
                $browserFiles += 'tests/native-motion.spec.ts'
            }
            Set-Location (Join-Path $Repo 'web')
            npm run e2e -- @browserFiles --project=chromium --workers=1 --output (Join-Path $outputDir 'playwright-artifacts') 2>&1 | Tee-Object -FilePath $log -Append
        }
        $code = $LASTEXITCODE
        Assert-Inputs
        if ($code -eq 0 -and $Suite -eq 'Http' -and (Select-String -LiteralPath $log -SimpleMatch '... skipped ')) { $code = 1 }
        if ($code -eq 0 -and $Suite -eq 'Browser') {
            $stats = (Get-Content -LiteralPath $envValues.MTG_PLAYWRIGHT_JSON -Raw | ConvertFrom-Json).stats
            if (!$stats.expected -or $stats.skipped -or $stats.unexpected -or $stats.flaky) { $code = 1 }
        }
    } finally { Pop-Location }
} finally {
    foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
    $leftover = @($ports | Where-Object { Test-LoopbackListener $_ })
    $resolvedScratch = (Resolve-Path -LiteralPath $scratch).Path
    if ([IO.Path]::GetRelativePath($outputDir, $resolvedScratch) -ne 'runtime') { throw 'Unexpected test runtime location.' }
    if (!$leftover.Count) {
        Remove-Item -LiteralPath $resolvedScratch -Recurse -Force
        if (Test-Path -LiteralPath $browserState) {
            $resolvedBrowserState = (Resolve-Path -LiteralPath $browserState).Path
            $relative = [IO.Path]::GetRelativePath((Join-Path $Repo 'local'), $resolvedBrowserState)
            if ($relative -notmatch '^native-app-proof-[a-f0-9]{32}$') { throw 'Unexpected browser state location.' }
            Remove-Item -LiteralPath $resolvedBrowserState -Recurse -Force
        }
    }
    [ordered]@{
        suite = $Suite; http_cases = $HttpCase; private_opt_seed = $optSeed
        motion_seeds = $motionSeeds; motion_only = $MotionOnly.IsPresent
        next_pack_sha256 = $NextPackSha256; registered_constructed = $Constructed.IsPresent
        source_commit = $SourceCommit; source_map_sha256 = $(if ($SourceMap) { Get-ByteSeal $SourceMap })
        adapter_sha256 = $AdapterSha256; pack_sha256 = $PackSha256; database_sha256 = $CardDatabaseSha256
        elapsed_seconds = $clock.Elapsed.TotalSeconds; test_exit = $code; remaining_ports = $leftover
        log_sha256 = $(if (Test-Path -LiteralPath $log) { Get-ByteSeal $log })
        playwright_sha256 = $(if (Test-Path -LiteralPath $envValues.MTG_PLAYWRIGHT_JSON) { Get-ByteSeal $envValues.MTG_PLAYWRIGHT_JSON })
    } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $outputDir 'receipt.json') -Encoding utf8
}
if ($leftover.Count) { throw 'A test server remains on an isolated loopback port.' }
exit $code
