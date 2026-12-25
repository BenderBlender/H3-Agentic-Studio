# Template: Skill #12 v2.1 Temporal Upscale (no ComfyUI)
#   -Mode default  -> (Draft) + (LMS Chrono) (`lms_chrono`, 1 pass, ~28.9 min / 15 s) [DEFAULT]
#   -Mode hq       -> Chrono Draft + (LMS Chrono) (`chrono_lms_chrono_hq`, 2 passes, ~56.5 min / 15 s) [HQ BACKUP]
#   -Mode raw      -> Raw Chrono Trigger v3 (`chrono_trigger`, no LMS, ~27.6 min / 15 s)
param(
    [Parameter(Mandatory=$true)][string]$InputVideo,
    [Parameter(Mandatory=$true)][string]$OutputVideo,
    [ValidateSet("default", "hq", "raw")]
    [string]$Mode = "default",
    [string]$LatentPath = "",
    [string]$PromptFile = "",
    [string[]]$Refs = @(),
    [ValidateSet("ours_taomate_ref", "author_lms", "author_lms_13")]
    [string]$LmsPreset = "ours_taomate_ref",
    [ValidateSet("author_photo", "cartoon_2d", "stylized_3d", "neutral_preserve", "preserve_dialogue")]
    [string]$LmsPromptPreset = "author_photo",
    [double]$Inject = 0.36,
    [double]$RetimeBoost = 0.40,
    [string]$RefImageSize = "h3_1_5mp",
    [int]$Seed = 24124
)

$ErrorActionPreference = "Stop"
$env:TEMP = "V:\Tela_Cache\tmp"
$env:TMP = "V:\Tela_Cache\tmp"
$env:TMPDIR = "V:\Tela_Cache\tmp"
$env:TELA_MODELS = "V:\Tela_Models"
$env:COMFYUI_MODELS = "off"
$env:TELA_VRAM_BUDGET = "18gb"
$env:TELA_GPU_LIMIT = "80"
$env:PYTHONWARNINGS = "ignore"

if (Get-Process tela* -ErrorAction SilentlyContinue) {
    throw "GPU busy: another tela*.exe process is already running."
}

$SystemId = switch ($Mode) {
    "hq"  { "chrono_lms_chrono_hq" }
    "raw" { "chrono_trigger" }
    default { "lms_chrono" }
}

$Runner = "M:\Neyrosety\Tela_MiniMax-H3\tools\temporal_desmear_runner.py"
$Py = "C:\Python310\python.exe"

$ArgsList = @(
    "-B", "-u", "-X", "utf8", $Runner, "run",
    "--system", $SystemId,
    "--input", $InputVideo,
    "--output", $OutputVideo,
    "--chrono-mode", "dilate",
    "--chrono-inject", "$Inject",
    "--chrono-retime-boost", "$RetimeBoost",
    "--lms-preset", $LmsPreset,
    "--post-lms-prompt-preset", $LmsPromptPreset,
    "--ref-image-size", $RefImageSize,
    "--seed", "$Seed",
    "--save-compare"
)
if ($LatentPath) { $ArgsList += @("--latent", $LatentPath) }
if ($PromptFile) { $ArgsList += @("--prompt-file", $PromptFile) }
foreach ($r in $Refs) { $ArgsList += @("--ref", $r) }

& $Py @ArgsList
if ($LASTEXITCODE -ne 0) {
    throw "Temporal Upscale ($SystemId) failed with exit code $LASTEXITCODE"
}
