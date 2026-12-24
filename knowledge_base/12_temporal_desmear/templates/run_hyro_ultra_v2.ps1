# Template: HyRo34 V3 (author_ultra_v2: DopeRef + FlashGen r13 + native 1x mask) — NO ComfyUI
# WARNING: Base weights George0667 are CC BY-NC 4.0 (STRICTLY NON-COMMERCIAL USE ONLY)!
param(
  [Parameter(Mandatory=$true)][string]$Latent,
  [Parameter(Mandatory=$true)][string]$Video,
  [Parameter(Mandatory=$true)][string]$Prompt,
  [Parameter(Mandatory=$true)][string[]]$Refs,
  [Parameter(Mandatory=$true)][int]$Width,
  [Parameter(Mandatory=$true)][int]$Height,
  [Parameter(Mandatory=$true)][string]$OutDir,
  [string]$RefImageSize = "comfy_max",
  [int]$Seed = 24124,
  [switch]$ConfirmNonCommercial
)

if (-not $ConfirmNonCommercial) {
  throw "HyRo34 V3 base weights (George0667) are CC BY-NC 4.0 (non-commercial only). Re-run with -ConfirmNonCommercial after owner confirmation."
}

$ErrorActionPreference = "Stop"
$env:PYTHONWARNINGS = "ignore"
$env:TEMP = "V:\Tela_Cache\tmp"; $env:TMP = "V:\Tela_Cache\tmp"; $env:TMPDIR = "V:\Tela_Cache\tmp"
$env:TELA_MODELS = "V:\Tela_Models"; $env:COMFYUI_MODELS = "off"
$env:TELA_VRAM_BUDGET = "18gb"; $env:TELA_GPU_LIMIT = "80"

if (Get-Process tela* -ErrorAction SilentlyContinue) {
  throw "Another tela process is already running; aborting to avoid GPU contention."
}

$PY = "M:\Neyrosety\Tela_MiniMax-H3\work\regenerate\python\python.exe"
$PORT = "M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear\hyro_port.py"
$refArgs = @(); foreach ($r in $Refs) { $refArgs += @("--ref", $r) }

& $PY -B -u $PORT `
  --latent $Latent --video $Video --prompt $Prompt @refArgs `
  --width $Width --height $Height --out-dir $OutDir `
  --preset author_ultra_v2 --mode auto_adaptive_4x --pass2 distilled_2step `
  --ref-image-size $RefImageSize --seed $Seed
if ($LASTEXITCODE -ne 0) { throw "hyro_port failed ($LASTEXITCODE)" }
Write-Host "DONE -> $OutDir\final.mp4"
