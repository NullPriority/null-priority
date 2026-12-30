param(
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [Parameter(Mandatory)][string]$V1Pack,
    [string]$V2Pack,
    [string]$DevelopmentV2Pack,
    [string]$V3Pack,
    [string]$TraditionalV3Pack,
    [string]$CommanderDuelV3Pack,
    [string]$CommanderReviewV3Pack,
    [string]$LegacyFixture,
    [string]$LegacyStackFixture,
    [Parameter(Mandatory)][string]$CardDatabase,
    [Parameter(Mandatory)][string]$CargoTargetDirectory,
    [string]$Python = '.venv/Scripts/python.exe',
    [ValidateRange(1, 32)][int]$BuildJobs = 4
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$repo = (Resolve-Path -LiteralPath $Repository).ProviderPath

function Resolve-InputFile([string]$Path) {
    $resolved = [IO.Path]::GetFullPath($Path, $repo)
    if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) {
        throw "Required input file does not exist: $resolved"
    }
    return $resolved
}

function Write-TestSummary([string]$Log, [int]$ExitCode) {
    "$(Split-Path $Log -Leaf) exit $ExitCode"
    Select-String -LiteralPath $Log -Pattern 'error(\[|:)|Finished|Running |test result:|test .*\.\.\. FAILED|panicked at' |
        ForEach-Object { $_.Line }
}

$evidence = [IO.Path]::GetFullPath($EvidenceDirectory, $repo)
if (Test-Path -LiteralPath $evidence) {
    throw "Choose a new evidence directory: $evidence"
}
$firstPack = Resolve-InputFile $V1Pack
$secondPack = if ($V2Pack) { Resolve-InputFile $V2Pack }
$developmentPack = if ($DevelopmentV2Pack) { Resolve-InputFile $DevelopmentV2Pack }
$thirdPack = if ($V3Pack) { Resolve-InputFile $V3Pack }
$traditional = if ($TraditionalV3Pack) { Resolve-InputFile $TraditionalV3Pack }
$commanderDuel = if ($CommanderDuelV3Pack) { Resolve-InputFile $CommanderDuelV3Pack }
$commanderReview = if ($CommanderReviewV3Pack) { Resolve-InputFile $CommanderReviewV3Pack }
$legacy = if ($LegacyFixture) { Resolve-InputFile $LegacyFixture }
$legacyStack = if ($LegacyStackFixture) { Resolve-InputFile $LegacyStackFixture }
if ($legacyStack -and -not $legacy) {
    throw 'The native-record suite also requires the ordinary pass fixture'
}
$database = Resolve-InputFile $CardDatabase
$pythonPath = Resolve-InputFile $Python
$target = [IO.Path]::GetFullPath($CargoTargetDirectory, $repo)

New-Item -ItemType Directory -Path $evidence | Out-Null
$v1Transcripts = Join-Path $evidence 'v1-transcripts'
$v2Transcripts = if ($secondPack) { Join-Path $evidence 'v2-transcripts' }
$v3Transcripts = if ($thirdPack -or $traditional -or $commanderDuel -or $commanderReview) {
    Join-Path $evidence 'v3-transcripts'
}
New-Item -ItemType Directory -Path $v1Transcripts | Out-Null
if ($v2Transcripts) {
    New-Item -ItemType Directory -Path $v2Transcripts | Out-Null
}
if ($v3Transcripts) {
    New-Item -ItemType Directory -Path $v3Transcripts | Out-Null
}

$variables = [ordered]@{
    CARGO_TARGET_DIR = $target
    CARGO_BUILD_JOBS = [string]$BuildJobs
    PYO3_PYTHON = $pythonPath
    MTG_CARD_DB = $database
    NP_NATIVE_GAME_PACK = $firstPack
    NP_NATIVE_CERT_PACK = $firstPack
    NP_NATIVE_GAME_PACK_V2 = $secondPack
    NP_NATIVE_DEVELOPMENT_PACK_V2 = $developmentPack
    NP_NATIVE_GAME_PACK_V3 = $thirdPack
    NP_NATIVE_TRADITIONAL_PACK_V3 = $traditional
    NP_NATIVE_COMMANDER_DUEL_PACK_V3 = $commanderDuel
    NP_NATIVE_COMMANDER_REVIEW_PACK_V3 = $commanderReview
    NP_NATIVE_LEGACY_RECORD_FIXTURE = $legacy
    NP_NATIVE_LEGACY_STACK_FIXTURE = $legacyStack
    NP_NATIVE_CERT_RECEIPT_DIR = $v1Transcripts
    NP_NATIVE_M2_CERT_RECEIPT_DIR = $v2Transcripts
    NP_NATIVE_M2_1_CERT_RECEIPT_DIR = $v3Transcripts
}
$previous = @{}
$strictStatus = 1
$recordStatus = 0
Push-Location -LiteralPath $repo
try {
    foreach ($name in $variables.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $variables[$name])
    }

    $strictLog = Join-Path $evidence 'strict-suite.log'
    cargo test --locked --offline --manifest-path rust/rules-runtime/Cargo.toml --no-default-features --features native-game --no-fail-fast -- --include-ignored 2>&1 |
        ForEach-Object { $_.ToString() } > $strictLog
    $strictStatus = $LASTEXITCODE
    Write-TestSummary $strictLog $strictStatus

    if ($legacy) {
        $recordLog = Join-Path $evidence 'native-record.log'
        cargo test --locked --offline --manifest-path rust/game-api/Cargo.toml --no-default-features --features native-game --test native_record -- --include-ignored 2>&1 |
            ForEach-Object { $_.ToString() } > $recordLog
        $recordStatus = $LASTEXITCODE
        Write-TestSummary $recordLog $recordStatus
    }
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name])
    }
    Pop-Location
}

if ($strictStatus -ne 0 -or $recordStatus -ne 0) {
    exit 1
}
