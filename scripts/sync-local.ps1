param(
    [string]$HermesHome = "$env:LOCALAPPDATA\hermes",
    [switch]$SkipValidate,
    [switch]$SkipProfileSync
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($HermesHome) -or -not [IO.Path]::IsPathRooted($HermesHome)) {
    throw "HermesHome must be a non-empty rooted path: '$HermesHome'"
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$TargetDir = Join-Path $HermesHome "shared\plugins\antigravity-bridge"

New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null

# Clean runtime-only mirror (excludes .git, tests, scripts, caches)
$RuntimeFiles = @("plugin.yaml", "__init__.py", "schemas.py", "tools.py", "README.md", "LICENSE")
foreach ($file in $RuntimeFiles) {
    $src = Join-Path $RepoRoot $file
    if (Test-Path $src) {
        Copy-Item -Path $src -Destination (Join-Path $TargetDir $file) -Force
    }
}

$SkillsSrc = Join-Path $RepoRoot "skills"
$SkillsDst = Join-Path $TargetDir "skills"
if (Test-Path $SkillsDst) {
    $item = Get-Item -Path $SkillsDst -Force
    if ($item.LinkType) {
        throw "Refusing to recursively delete reparse point at '$SkillsDst' (LinkType=$($item.LinkType))"
    }
    Remove-Item -Path $SkillsDst -Recurse -Force
}
if (Test-Path $SkillsSrc) {
    Copy-Item -Path $SkillsSrc -Destination $SkillsDst -Recurse -Force
}

Write-Host "Synced runtime plugin files to $TargetDir"

if (-not $SkipValidate) {
    $HermesCmd = (Get-Command hermes -ErrorAction Stop).Source
    & $HermesCmd plugins validate $TargetDir
    if ($LASTEXITCODE -ne 0) {
        throw "hermes plugins validate failed with exit code $LASTEXITCODE"
    }
}

if (-not $SkipProfileSync) {
    $SyncScript = Join-Path $HermesHome "scripts\sync-profiles.py"
    if (Test-Path $SyncScript) {
        # Python com PyYAML explicito: Get-Command python resolve para o Python/venv do Hermes, sem yaml.
        $PythonCmd = "C:\Users\raphael\AppData\Local\Python\bin\python.exe"
        if (-not (Test-Path $PythonCmd)) {
            throw "Python com PyYAML nao encontrado: $PythonCmd"
        }
        & $PythonCmd -c "import yaml" 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "PyYAML ausente em $PythonCmd"
        }
        & $PythonCmd $SyncScript
        if ($LASTEXITCODE -ne 0) {
            throw "sync-profiles.py failed with exit code $LASTEXITCODE"
        }
    }
}
