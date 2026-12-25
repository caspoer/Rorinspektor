# Laster ned OneDrive-plassholdere ved å lese filene (forkaster data). Logger til hydrate_rorrapport_video.log.
param([string]$ListPath = "training/pin_rorrapport_video_list.txt", [int]$Limit = 0)
$log = "training/hydrate_rorrapport_video.log"
$paths = Get-Content -LiteralPath $ListPath -Encoding UTF8
if ($Limit -gt 0) { $paths = $paths | Select-Object -First $Limit }
$buf = New-Object byte[] 1048576
$ok = 0; $fail = 0; $i = 0
foreach ($p in $paths) {
    $i++
    try {
        $a = (Get-Item -LiteralPath $p).Attributes
        if (-not ($a -band 0x1000) -and -not ($a -band 0x400000)) { $ok++; continue }
        $fs = [System.IO.File]::OpenRead($p)
        try { while ($fs.Read($buf, 0, $buf.Length) -gt 0) { } } finally { $fs.Close() }
        $ok++
    } catch {
        $fail++; Add-Content $log ("FAIL {0} {1}" -f $p, $_.Exception.Message)
    }
    if ($i % 10 -eq 0) { Add-Content $log ("progress {0}/{1} ok={2} fail={3}" -f $i, $paths.Count, $ok, $fail) }
}
Add-Content $log ("DONE total={0} ok={1} fail={2}" -f $paths.Count, $ok, $fail)
