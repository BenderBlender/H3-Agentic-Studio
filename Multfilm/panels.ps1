param([string]$OutDir='V:\Tela_Output\FromTheDeep_Previs_01',[string]$Cache='V:\Tela_Cache\FromTheDeep_Previs_01')
$ErrorActionPreference='Stop'
$env:TEMP=$Cache
$env:TMP=$Cache
$ff=Join-Path $PSScriptRoot '..\bin\ffmpeg.exe'
foreach ($i in 0..19) {
  $sheet='ABCDE'[[Math]::Floor($i/4)]
  $id='S{0:D2}' -f ($i+1)
  $x=4+836*($i%2)
  $y=3+470*([Math]::Floor($i/2)%2)
  $width=826
  $height=464
  if ($sheet -eq 'B') {
    $x=12+766*($i%2)
    $y=@(12,12,531,519)[$i-4]
    $width=748
    $height=420
  }
  $cut="crop=$($width):$($height):$($x):$($y)"
  & $ff -v error -y -i "$OutDir\Art\Board_$sheet.png" -vf $cut -frames:v 1 "$OutDir\Frames\$id.png"
  if($LASTEXITCODE){throw "$id $cut"}
  & $ff -v error -y -i "$OutDir\Frames\$id.png" -vf "scale=832:468:flags=lanczos" -q:v 2 -frames:v 1 "$Cache\$id.jpg"
}
& $ff -v error -y -i "$OutDir\Frames\S04.png" -vf "crop=448:252:125:0" -q:v 2 -frames:v 1 "$Cache\boots.jpg"
& $ff -v error -y -i "$OutDir\Frames\S03.png" -vf "crop=464:260:207:200" -q:v 2 -frames:v 1 "$Cache\dock.jpg"
& $ff -v error -y -i "$OutDir\Art\Godzilla.png" -q:v 2 -frames:v 1 "$Cache\Godzilla.jpg"
& $ff -v error -y -start_number 1 -i "$Cache\S%02d.jpg" -vf "scale=320:180,tile=4x5:padding=3:margin=5:color=0x182626" -frames:v 1 -q:v 2 "$Cache\contact.jpg"