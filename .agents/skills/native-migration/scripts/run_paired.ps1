param(
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [string]$ProfilesReceipt,
    [string]$V1Pack,
    [string]$V2Pack,
    [string]$DevelopmentV2Pack,
    [string]$V3Pack,
    [string]$V4Pack,
    [string]$V4PrimaryPack,
    [string]$V5Pack,
    [string]$V5PrimaryPack,
    [string]$V6Pack,
    [string]$V6PrimaryPack,
    [string]$ConstructedV5Pack,
    [string]$SnowV5Pack,
    [string]$CostPowerV5Pack,
    [string]$TraditionalV3Pack,
    [string]$CommanderDuelV3Pack,
    [string]$CommanderReviewV3Pack,
    [string]$LegacyFixture,
    [string]$LegacyStackFixture,
    [string]$LegacyResolutionFixture,
    [string]$LegacyScryForkFixture,
    [string]$ScryForkPack,
    [string]$CardDatabase,
    [Parameter(Mandatory)][string]$CargoTargetDirectory,
    [string]$Python = '.venv/Scripts/python.exe',
    [ValidateRange(1, 32)][int]$BuildJobs = 4,
    [ValidateSet('strict', 'record', 'both')][string]$Suite
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = (Resolve-Path -LiteralPath $Repository).ProviderPath
$pythonPath = [IO.Path]::GetFullPath($Python, $repo)
$helper = Join-Path $PSScriptRoot 'prepare_game_profiles.py'
$evidence = [IO.Path]::GetFullPath($EvidenceDirectory, $repo)
$target = [IO.Path]::GetFullPath($CargoTargetDirectory, $repo)
$inputs = [ordered]@{
    'pack-v1' = $V1Pack
    'pack-v2' = $V2Pack
    'development-v2' = $DevelopmentV2Pack
    'stateful-v3' = $V3Pack
    'stateful-v4' = $(if ($V4PrimaryPack) { $V4PrimaryPack } else { $V4Pack })
    'stateful-v4-witnesses' = $(if ($V4PrimaryPack) { $V4Pack })
    'stateful-v5' = $(if ($V5PrimaryPack) { $V5PrimaryPack } else { $V5Pack })
    'stateful-v5-witnesses' = $(if ($V5PrimaryPack) { $V5Pack })
    'stateful-v6' = $(if ($V6PrimaryPack) { $V6PrimaryPack } else { $V6Pack })
    'stateful-v6-witnesses' = $(if ($V6PrimaryPack) { $V6Pack })
    'constructed-v5' = $ConstructedV5Pack
    'snow-v5' = $SnowV5Pack
    'cost-power-v5' = $CostPowerV5Pack
    'traditional-v3' = $TraditionalV3Pack
    'commander_duel-v3' = $CommanderDuelV3Pack
    'commander_review-v3' = $CommanderReviewV3Pack
    'legacy' = $LegacyFixture
    'legacy-stack' = $LegacyStackFixture
    'legacy-resolution' = $LegacyResolutionFixture
    'legacy-scry-fork' = $LegacyScryForkFixture
    'scry-fork-v4' = $ScryForkPack
    'card-database' = $CardDatabase
}
$command = @('test', '--repo', $repo, '--evidence', $evidence, '--cargo-target-dir', $target,
             '--jobs', [string]$BuildJobs, '--offline')
if ($ProfilesReceipt) {
    if ($inputs.Values | Where-Object { $_ }) {
        throw 'Choose a prepared profiles receipt or explicit input files'
    }
    $command += @('--profiles', [IO.Path]::GetFullPath($ProfilesReceipt, $repo))
    if (!$Suite) { $Suite = 'both' }
} else {
    if (($LegacyStackFixture -or $LegacyResolutionFixture -or $LegacyScryForkFixture) -and !$LegacyFixture) {
        throw 'The native-record suite also requires the ordinary pass fixture'
    }
    foreach ($role in $inputs.Keys) {
        if ($value = $inputs[$role]) {
            $inputFile = [IO.Path]::GetFullPath($value, $repo)
            $command += @('--input', "$role=$inputFile")
        }
    }
    if (!$Suite) { $Suite = if ($LegacyFixture) { 'both' } else { 'strict' } }
}

& $pythonPath -B $helper @command --suite $Suite
$status = $LASTEXITCODE
foreach ($name in 'strict-suite.log', 'native-record.log') {
    $log = Join-Path $evidence $name
    if (Test-Path -LiteralPath $log) {
        Select-String -LiteralPath $log -Pattern '^error|Finished|^test result:|\.\.\. FAILED|panicked at' |
            ForEach-Object { $_.Line }
    }
}
if ($status) { exit $status }
