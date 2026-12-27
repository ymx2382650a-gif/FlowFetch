$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$d=Join-Path $root '.work\voice'
New-Item -ItemType Directory -Path $d -Force |Out-Null
Add-Type -AssemblyName System.Speech
$phrases=@('欢迎使用拾流，今天我们介绍如何在电脑上处理视频。','First, open the file and select the video format.','请在下方选择保存位置，然后点击开始转换。','The new file is ready. Thank you for listening.')
$voices=@('Microsoft Huihui Desktop','Microsoft Zira Desktop')
for ($i=0;$i -lt $phrases.Length;$i++){
 $voice=[System.Speech.Synthesis.SpeechSynthesizer]::new()
 try {
  $voice.SelectVoice($voices[$i%2])
  $voice.SetOutputToWaveFile((Join-Path $d "$i.wav"))
  $voice.Speak($phrases[$i])
 }finally{$voice.Dispose()}
}
$ff=Join-Path $root 'vendor\bin\ffmpeg.exe'
& $ff -hide_banner -loglevel error -y -i "$d\0.wav" -i "$d\1.wav" -i "$d\2.wav" -i "$d\3.wav" -filter_complex '[0:a]apad=pad_dur=0.9[a];[1:a]apad=pad_dur=0.9[b];[2:a]apad=pad_dur=0.9[c];[3:a]apad=pad_dur=0.9[d];[a][b][c][d]concat=n=4:v=0:a=1[all]' -map '[all]' -ar 16000 -ac 1 "$d\双人测试.wav"
if ($LASTEXITCODE -ne 0){throw 'Audio fixture failed'}
