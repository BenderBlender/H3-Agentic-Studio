param([string]$OutDir='V:\Tela_Output\FromTheDeep_Previs_01',[string]$Cache='V:\Tela_Cache\FromTheDeep_Previs_01')
$env:TEMP=$Cache
$env:TMP=$Cache
$ErrorActionPreference='Stop'
$ff=Join-Path $PSScriptRoot '..\bin\ffmpeg.exe'
$proof="$Cache\tmp\pdfs"
pdftoppm -scale-to 860 -jpeg -jpegopt quality=92 "$OutDir\Storyboard.pdf" "$proof\check"
if ($LASTEXITCODE){throw 'book'}
& $ff -loglevel error -y -start_number 1 -i "$proof\check-%02d.jpg" -vf "scale=342:214,tile=4x6:padding=4:margin=4:color=0x143237" -frames:v 1 -q:v 2 "$Cache\pages.jpg"
pdftoppm -r 72 -jpeg -jpegopt quality=97 "$proof\reel.pdf" "$proof\still"
if ($LASTEXITCODE){throw 'reel'}
$ns=Get-Content -LiteralPath "$Cache\segments.txt"
$script=@('ffconcat version 1.0')
$tot=0
foreach($n in $ns){
  $tot+=1
  $fn='still-{0:00}.jpg' -f $tot
  $duration=([double]$n / 24).ToString('F9',[Globalization.CultureInfo]::InvariantCulture)
  $script+=@("file '$fn'",'option framerate 24',"duration $duration")
}
$script+=@("file '$fn'",'option framerate 24')
[IO.File]::WriteAllLines("$proof\reel.ffconcat",$script,[System.Text.Encoding]::ASCII)
& $ff -v error -y -f concat -safe 0 -i "$proof\reel.ffconcat" -i "$OutDir\FromTheDeep.mp3" -map 0:v:0 -map 1:a:0 -vf "fps=24,format=yuv420p" -frames:v 1892 -c:v libx264 -preset veryfast -crf 15 -threads 6 -c:a aac -b:a 256k -movflags +faststart "$OutDir\PREVIS.mp4"
if($LASTEXITCODE){throw 'static mp4'}
ffprobe -v error -show_entries stream=codec_name,duration,nb_frames,avg_frame_rate -of csv=p=0 "$OutDir\PREVIS.mp4"