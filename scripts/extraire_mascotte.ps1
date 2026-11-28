# Avatar de Dalila (tête et épaules) tiré de la mascotte fournie par l'AFI, pour la bulle du site.
#
# Usage (racine du projet) : powershell -ExecutionPolicy Bypass -File scripts\extraire_mascotte.ps1
# Résultat : frontend/public/afi/dalila-avatar.png, hors Git (document de l'AFI, comme le logo) ; servi par l'API
# sur /afi/dalila-avatar.png une fois le front construit (npm run build) ou copié dans frontend/dist/afi/.
# Le fichier d'origine n'est jamais modifié : seulement recadré et réduit dans une copie (pas de retouche).
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$racine = Split-Path -Parent $PSScriptRoot
$source = Join-Path $racine 'Chatbot Dalila\Dalila use case 1\Dalila, mascotte AFI accueillante.png'
$cible = Join-Path $racine 'frontend\public\afi\dalila-avatar.png'
$cote = 192
# Cadre carré tête et épaules, en pixels de l'image d'origine (1086 x 1448)
$x = 290; $y = 45; $taille = 445

$img = [System.Drawing.Image]::FromFile($source)
try {
    if ($img.Width -ne 1086 -or $img.Height -ne 1448) { throw "Taille inattendue : $($img.Width)x$($img.Height) (cadre à revoir)" }
    $bmp = New-Object System.Drawing.Bitmap $cote, $cote, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $g.CompositingMode = [System.Drawing.Drawing2D.CompositingMode]::SourceCopy
    $g.DrawImage($img, (New-Object System.Drawing.Rectangle 0, 0, $cote, $cote), $x, $y, $taille, $taille, [System.Drawing.GraphicsUnit]::Pixel)
    $g.Dispose()
    New-Item -ItemType Directory -Force (Split-Path $cible) | Out-Null
    $bmp.Save($cible, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
} finally { $img.Dispose() }
"Avatar : $cible ($((Get-Item $cible).Length) octets)"
