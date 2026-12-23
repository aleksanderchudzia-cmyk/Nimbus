param(
  [string]$Json = "fishtest_40_trae_v2/game1.json",
  [string]$Out = "fishtest_40_trae_v2/mecz_3.1_vs_3.0_partia1.png",
  [string]$TitleA = "Nimbus 3.1",
  [string]$TitleB = "Nimbus 3.0",
  [string]$Sub = "A/B match: 204 games  +67 -20 =117   61.5%   Elo +82 (95% CI +34..+133)"
)

Add-Type -AssemblyName System.Drawing

$g = Get-Content -Raw $Json | ConvertFrom-Json
$moves = @($g.moves)
$fen = [string]$g.fen
$result = [string]$g.result

$W = 1180; $H = 800
$bmp = New-Object System.Drawing.Bitmap($W, $H)
$gr = [System.Drawing.Graphics]::FromImage($bmp)
$gr.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$gr.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit

$bg = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::White)
$gr.FillRectangle($bg, 0, 0, $W, $H)

$fontT = New-Object System.Drawing.Font("Segoe UI", 15, [System.Drawing.FontStyle]::Bold)
$fontS = New-Object System.Drawing.Font("Segoe UI", 9)
$fontM = New-Object System.Drawing.Font("Consolas", 11.5)
$fontC = New-Object System.Drawing.Font("Segoe UI", 9)
$fontP = New-Object System.Drawing.Font("Segoe UI", 17, [System.Drawing.FontStyle]::Bold)
$black = [System.Drawing.Brushes]::Black
$gray = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(110,110,110))
$hdr = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(40,40,40))

$whiteName = ($g.white -replace '\(trae base\)', '').Trim()
$blackName = ($g.black -replace '\(trae base\)', '').Trim()
$sideNote = "@ movetime 100ms, paired A/B match, EvalParams candidate, OwnBook off"
$gr.DrawString("$TitleA (White)  vs  $TitleB (Black)   -   $result, $($g.plies) plies", $fontT, $hdr, 24, 14)
$gr.DrawString($Sub, $fontS, $gray, 24, 42)

# ---- board ----
$sq = 58; $bx = 40; $by = 84
$light = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(240,217,181))
$dark  = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(181,136,99))
$borderPen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(60,45,30), 2)
$discW = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(250,250,250))
$discB = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(35,35,35))
$penW = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(35,35,35), 1.5)
$penB = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(235,235,235), 1.5)

for ($r = 0; $r -lt 8; $r++) {
  for ($c = 0; $c -lt 8; $c++) {
    $br = if ((($r + $c) % 2) -eq 0) { $light } else { $dark }
    $gr.FillRectangle($br, $bx + $c * $sq, $by + $r * $sq, $sq, $sq)
  }
}
$gr.DrawRectangle($borderPen, $bx, $by, 8 * $sq, 8 * $sq)
for ($i = 0; $i -lt 8; $i++) {
  $fx = $bx + $i * $sq + $sq / 2
  $fy = $by + 8 * $sq + 6
  $gr.DrawString([string][char](97 + $i), $fontC, $gray, $fx - 4, $fy)
  $ry = $by + $i * $sq + $sq / 2 - 7
  $gr.DrawString([string](8 - $i), $fontC, $gray, $bx - 14, $ry)
}

function CenterStr($gr, [string]$s, $font, $brush, [double]$cx, [double]$cy) {
  $sz = $gr.MeasureString($s, $font)
  $gr.DrawString($s, $font, $brush, [float]($cx - $sz.Width / 2), [float]($cy - $sz.Height / 2))
}

$rows = $fen.Split(' ')[0].Split('/')
for ($r = 0; $r -lt 8; $r++) {
  $c = 0
  foreach ($ch in $rows[$r].ToCharArray()) {
    if ([char]::IsDigit($ch)) { $c += [int][string]$ch; continue }
    $letter = ([string]$ch).ToUpper()
    $isWhite = [char]::IsUpper($ch)
    $cx = $bx + $c * $sq + $sq / 2
    $cy = $by + $r * $sq + $sq / 2
    $disc = if ($isWhite) { $discW } else { $discB }
    $pen  = if ($isWhite) { $penW } else { $penB }
    $gr.FillEllipse($disc, $cx - 25, $cy - 25, 50, 50)
    $gr.DrawEllipse($pen, $cx - 25, $cy - 25, 50, 50)
    $letterBrush = if ($isWhite) { $discB } else { $discW }
    CenterStr $gr $letter $fontP $letterBrush $cx $cy
    $c++
  }
}

# ---- move list (two columns when long) ----
$mx = $bx + 8 * $sq + 40; $my = 88
$gr.DrawString("Moves", $fontT, $hdr, $mx, $my - 26)
$rowH = 14.6
$lines = New-Object 'System.Collections.Generic.List[string]'
for ($i = 0; $i -lt $moves.Count; $i += 2) {
  $num = ($i / 2) + 1
  $w = $moves[$i]
  $b = if ($i + 1 -lt $moves.Count) { $moves[$i + 1] } else { "" }
  $lines.Add(("{0,3}. {1,-7} {2}" -f $num, $w, $b))
}
$rowsPer = [int][math]::Ceiling($lines.Count / 2.0)
if ($lines.Count -le 42) { $rowsPer = $lines.Count }
$colX = @($mx, $mx + 285)
for ($i = 0; $i -lt $lines.Count; $i++) {
  $col = [int][math]::Floor($i / $rowsPer)
  $row = $i % $rowsPer
  $gr.DrawString($lines[$i], $fontM, $black, $colX[$col], $my + $row * $rowH)
}

$gr.DrawString($sideNote, $fontS, $gray, 24, $H - 22)

$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$gr.Dispose(); $bmp.Dispose()
Write-Output "saved $Out ($($moves.Count) plies)"
