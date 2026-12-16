param([string]$OutDir='V:\Tela_Output\FromTheDeep_Previs_01',[string]$Cache='V:\Tela_Cache\FromTheDeep_Previs_01')
$env:TEMP=$Cache
$env:TMP=$Cache
$ErrorActionPreference='Stop'
$ff=Join-Path $PSScriptRoot '..\bin\ffmpeg.exe'
$ns=Get-Content -LiteralPath "$Cache\segments.txt"
$script=@('ffconcat version 1.0')
$tot=0
$ids=@('S01','S02','S03','boots','S04','dock','S05') + @(6..20|ForEach-Object {'S{0:D2}' -f $_})
foreach($n in $ns){
  $id=$ids[$tot]
  $tot+=1
  $fn="screen$tot.png"
  if($id -eq 'boots' -or $id -eq 'dock'){$source="$Cache\$id.jpg"}else{$source="$OutDir\Frames\$id.png"}
  & $ff -v error -y -i $source -vf "scale=1280:720:flags=lanczos,setsar=1" -frames:v 1 "$Cache\$fn"
  if($LASTEXITCODE){throw $fn}
  $duration=([double]$n / 24).ToString('F9',[Globalization.CultureInfo]::InvariantCulture)
  $script+=@("file '$fn'",'option framerate 24',"duration $duration")
}
$script+=@("file '$fn'",'option framerate 24')
[IO.File]::WriteAllLines("$Cache\screen.ffconcat",$script,[System.Text.Encoding]::ASCII)
& $ff -v error -y -f concat -safe 0 -i "$Cache\screen.ffconcat" -i "$OutDir\FromTheDeep.mp3" -i "$OutDir\Text\FromTheDeep.srt" -map 0:v -map 1:a -map 2:s -map_metadata -1 -metadata "title=From the Deep | Storyboard 01" -vf "fps=24,format=yuv420p" -frames:v 1892 -c:v libx264 -preset veryfast -crf 14 -threads 6 -c:a aac -b:a 256k -c:s mov_text -metadata:s:s:0 language=rus -disposition:s:0 0 -movflags +faststart "$OutDir\SCREEN.mp4"
if($LASTEXITCODE){throw 'clean reel'}
ffprobe -v error -show_entries stream=codec_name,duration,nb_frames,avg_frame_rate -of csv=p=0 "$OutDir\SCREEN.mp4"