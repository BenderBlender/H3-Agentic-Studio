# Template: MAINodes Motion Lab / De-RoPE (author_pika: FL2VA + Pika FL2VA 1.0, lcm, shift 12/3) — NO ComfyUI
# Note: high raw sharpness (+64% avg lap_motion), but shifts color (dE 10-12) and may alter signs/poses.
param(
  [Parameter(Mandatory=$true)][string]$Latent,
  [Parameter(Mandatory=$true)][string]$Video,
  [Parameter(Mandatory=$true)][string]$Prompt,
  [Parameter(Mandatory=$true)][string[]]$Refs,
  [Parameter(Mandatory=$true)][int]$Width,
  [Parameter(Mandatory=$true)][int]$Height,
  [Parameter(Mandatory=$true)][string]$OutDir,
  [string]$RefImageSize = "comfy_max",
  [int]$Seed = 24124
)

$ErrorActionPreference = "Stop"
$env:PYTHONWARNINGS = "ignore"
$env:TEMP = "V:\Tela_Cache\tmp"; $env:TMP = "V:\Tela_Cache\tmp"; $env:TMPDIR = "V:\Tela_Cache\tmp"
$env:TELA_MODELS = "V:\Tela_Models"; $env:COMFYUI_MODELS = "off"
$env:TELA_VRAM_BUDGET = "18gb"; $env:TELA_GPU_LIMIT = "80"

if (Get-Process tela* -ErrorAction SilentlyContinue) {
  throw "Another tela process is already running; aborting to avoid GPU contention."
}

$PY = "M:\Neyrosety\Tela_MiniMax-H3\work\regenerate\python\python.exe"
$PORT = "M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear\derope_port.py"
$refArgs = @(); foreach ($r in $Refs) { $refArgs += @("--ref", $r) }

& $PY -B -u $PORT `
  --latent $Latent --video $Video --prompt $Prompt @refArgs `
  --width $Width --height $Height --out-dir $OutDir `
  --profile author_pika --ref-image-size $RefImageSize --seed $Seed
if ($LASTEXITCODE -ne 0) { throw "derope_port failed ($LASTEXITCODE)" }
Write-Host "DONE -> $OutDir\final.mp4 (and final_seededfoley.mp4)"
