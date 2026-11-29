# Make test speech WAVs with the offline Windows SAPI voice (no network, $0).
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$out = Join-Path $PSScriptRoot 'audio'
New-Item -ItemType Directory -Force $out | Out-Null
$lines = @{
  'short'     = 'Please send the new brochure to the parents by Friday.'
  'handsfree' = 'This is a longer hands free dictation. I am away from the keyboard, so the recording keeps going after I let go of the key. Then I finish it with right alt and enter.'
  'filler'    = 'Um, so the exam results are, uh, ready for review.'
  'list'      = 'I need five things done tomorrow. First, call Meera about the exam results. Second, send the brochure to Ravi. Third, book the venue for the parent hour. Fourth, check the payment links. And fifth, update the website banner.'
  'correction'= 'Lets meet on Tuesday at four, no wait, sorry, Wednesday at five PM in the office.'
  'messy'     = 'So um I was thinking that we should, we should probably move the the product launch to next week, you know, because the the brochure is not ready yet.'
}
foreach ($k in $lines.Keys) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.Rate = 0
  $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
  $s.SetOutputToWaveFile((Join-Path $out "$k.wav"), $fmt)
  $s.Speak($lines[$k])
  $s.Dispose()
  Write-Output "$k.wav: $($lines[$k])"
}
