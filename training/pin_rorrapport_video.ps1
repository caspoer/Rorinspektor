# Setter "behold alltid paa denne enheten" (attrib +P) for videoer i SFT-listen.
# Verifiserer etterpå at PINNED-flagget (0x80000) er satt. Logger til pin_rorrapport_video.log.
param([string]$ListPath = "training/pin_rorrapport_video_list.txt")
$log = "training/pin_rorrapport_video.log"
$paths = Get-Content -LiteralPath $ListPath -Encoding UTF8
$ok = 0; $fail = 0; $i = 0
foreach ($p in $paths) {
    $i++
    if (-not (Test-Path -LiteralPath $p)) { $fail++; Add-Content $log "MISSING $p"; continue }
    & attrib.exe +P $p 2>&1 | Out-Null
    $a = (Get-Item -LiteralPath $p).Attributes
    if ($a -band 0x80000) { $ok++ } else { $fail++; Add-Content $log "NOT-PINNED $p" }
    if ($i % 25 -eq 0) { Add-Content $log ("progress {0}/{1} ok={2} fail={3}" -f $i, $paths.Count, $ok, $fail) }
}
Add-Content $log ("DONE total={0} ok={1} fail={2}" -f $paths.Count, $ok, $fail)
