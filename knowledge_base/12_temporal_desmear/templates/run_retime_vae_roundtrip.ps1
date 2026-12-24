# Template: Alex240z ReTime (author_pika + ostris fp16 + vae_roundtrip) — NO ComfyUI
# Commercial-friendly (MIT code + HF/MiniMax LoRAs). Warn owner if sum(ref MP) > 5 MP (~26-29 min vs ~12-13 min on 2.2 MP).
param(
  [Parameter(Mandatory=$true)][string]$Video,
  [Parameter(Mandatory=$true)][string]$Prompt,
  [Parameter(Mandatory=$true)][string[]]$Refs,
  [Parameter(Mandatory=$true)][int]$Width,
  [Parameter(Mandatory=$true)][int]$Height,
  [Parameter(Mandatory=$true)][string]$OutDir,
  [string]$RefImageSize = "comfy_max", # Or h3_1_5mp with owner approval for heavy multi-ref shots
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
$PORT = "M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear\retime_port.py"
$refArgs = @(); foreach ($r in $Refs) { $refArgs += @("--ref", $r) }

& $PY -B -u $PORT `
  --video $Video --prompt $Prompt @refArgs `
  --width $Width --height $Height --out-dir $OutDir `
  --preset author_pika --post-mode vae_roundtrip `
  --ref-image-size $RefImageSize --seed $Seed
if ($LASTEXITCODE -ne 0) { throw "retime_port failed ($LASTEXITCODE)" }
Write-Host "DONE -> $OutDir\final.mp4 (also saved: final_raw_perframe.mp4, final_flow_bilateral.mp4, final_vae_roundtrip.mp4)"
