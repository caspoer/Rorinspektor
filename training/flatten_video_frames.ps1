param(
    [Parameter(Mandatory = $true)]
    [string]$Source,
    [Parameter(Mandatory = $true)]
    [string]$Target
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
    throw "Kildemappen finnes ikke: $Source"
}
if (-not (Test-Path -LiteralPath $Target -PathType Container)) {
    throw "Målmappen finnes ikke: $Target"
}

$files = Get-ChildItem -LiteralPath $Source -Recurse -File -Filter '*.jpg'
$copied = 0
$skipped = 0

foreach ($file in $files) {
    # Preserve the originating video ID so generic frame names cannot collide.
    $flatName = '{0}__{1}' -f $file.Directory.Name, $file.Name
    $destination = Join-Path $Target $flatName
    if (Test-Path -LiteralPath $destination) {
        $skipped++
        continue
    }
    Copy-Item -LiteralPath $file.FullName -Destination $destination
    $copied++
}

"copied=$copied skipped=$skipped total=$($files.Count)"
