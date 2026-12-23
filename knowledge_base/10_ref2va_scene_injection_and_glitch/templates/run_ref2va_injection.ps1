param(
  [Parameter(Mandatory=$true)][string]$VideoRef576pMute,
  [Parameter(Mandatory=$true)][string]$RefFull,
  [Parameter(Mandatory=$true)][string]$RefCloseup,
  [Parameter(Mandatory=$true)][string]$PromptFile,
  [Parameter(Mandatory=$true)][string]$OutRawMp4,
  [int]$Seed = 20262201,
  [float]$Cfg = 2.5,
  [int]$Frames = 121,
  [string]$Size = "1024x576"
)

$env:TEMP = 'V:\Tela_Cache\tmp'
$env:TMP = 'V:\Tela_Cache\tmp'
$env:TMPDIR = 'V:\Tela_Cache\tmp'
$env:TELA_VRAM_BUDGET = '18gb'
$env:TELA_GPU_LIMIT = '80'

$neg = "cartoon, 3D render, CGI figurine, vinyl toy, plastic skin, diorama, metal pedestal, display stand, studio lighting, clean bright saturated orange shirt, neon glow, sharp cutout sticker, floating subject, dry spotless clothes, calm expression, daytime, sunlight, subtitles, watermark, text overlay, logo"

& 'M:\Neyrosety\Tela_MiniMax-H3\bin\tela.exe' render `
  --models M:\Models `
  --checkpoint M:\Models\diffusion_models\H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors `
  --text-encoder M:\Models\text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors `
  --video-vae M:\Models\vae\H3\minimax_h3_video_vae_fp16.safetensors `
  --video-vae-decode V:\Tela_Models\vae\minimax_h3_video_vae_mt_fp16.safetensors `
  --audio-vae M:\Models\vae\H3\minimax_h3_audio_vae_fp32.safetensors `
  --device 0 `
  --quant dit=int8 --quant text=int8 --quant vae-video-dec=fp16 --quant vae-video-enc=fp16 `
  --vram-budget 18gb --gpu-limit 80 `
  --spark off --ref-tokens full --lora none `
  --size $Size --frames $Frames --window-frames 0 `
  --sampler euler --steps 25 --shift 6/6 --cfg $Cfg `
  --audio generate `
  --seed $Seed `
  --ref "${RefFull}:max" `
  --ref "${RefCloseup}:max" `
  --ref $VideoRef576pMute `
  --prompt "@$PromptFile" `
  --prompt-neg $neg `
  -o $OutRawMp4
