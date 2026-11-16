<#
.SYNOPSIS
    Packages the Incentive Automation codebase for deployment to Server 10.0.0.94.
.DESCRIPTION
    Creates a clean zip archive containing all required application files, configurations,
    and assets, excluding virtual environments, local caches, scratch files, and credentials.
#>

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = (Resolve-Path "$ScriptDir\..").Path
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$OutputDir = Join-Path $ProjectRoot "deploy_packages"

if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir | Out-Null
}

$ZipFile = Join-Path $OutputDir "incentive_automation_deploy_$Timestamp.zip"
$TempDir = Join-Path $OutputDir "temp_package_$Timestamp"

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "Packaging Incentive Automation for Server 10.0.0.94" -ForegroundColor Cyan
Write-Host "Project Root: $ProjectRoot" -ForegroundColor Gray
Write-Host "Target Zip:   $ZipFile" -ForegroundColor Yellow
Write-Host "========================================================" -ForegroundColor Cyan

# Clean temp directory if exists
if (Test-Path $TempDir) { Remove-Item -Path $TempDir -Recurse -Force }
New-Item -ItemType Directory -Path $TempDir | Out-Null

# List of files and folders to include
$Includes = @(
    "*.py",
    "*.png",
    "*.txt",
    "*.sql",
    "*.pdf",
    "*.bat",
    "*.md",
    "cloudflared.exe",
    "requirements.txt",
    ".env.example",
    ".streamlit",
    "scripts"
)

# List of folder names to exclude
$Excludes = @(
    ".venv",
    ".git",
    "__pycache__",
    "deploy_packages",
    "backups",
    "scratch",
    "input",
    "uploaded_runs",
    "incentive_output",
    ".env"
)

Write-Host "Copying project files..." -ForegroundColor Green

# Copy root files matching includes
foreach ($pattern in $Includes) {
    if ($pattern -eq ".streamlit" -or $pattern -eq "scripts") {
        $sourcePath = Join-Path $ProjectRoot $pattern
        if (Test-Path $sourcePath) {
            $destPath = Join-Path $TempDir $pattern
            Copy-Item -Path $sourcePath -Destination $destPath -Recurse -Force
        }
    } else {
        Get-ChildItem -Path $ProjectRoot -Filter $pattern -File | ForEach-Object {
            # Skip if it is a sensitive local file
            if ($_.Name -ne ".env") {
                Copy-Item -Path $_.FullName -Destination $TempDir -Force
            }
        }
    }
}

# Clean any __pycache__ inside copied folders
Get-ChildItem -Path $TempDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Write-Host "Compressing archive to $ZipFile..." -ForegroundColor Green
Compress-Archive -Path "$TempDir\*" -DestinationPath $ZipFile -CompressionLevel Optimal

# Remove temp folder
Remove-Item -Path $TempDir -Recurse -Force

$zipSizeMb = [math]::Round((Get-Item $ZipFile).Length / 1MB, 2)
Write-Host "Deployment package created successfully!" -ForegroundColor Green
Write-Host "Size: $zipSizeMb MB" -ForegroundColor Yellow
Write-Host "Location: $ZipFile" -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

