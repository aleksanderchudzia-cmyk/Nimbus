param(
  [string]$Dir = "fishtest_40_trae_v2",
  [string]$Out = "fishtest_40_trae_v2/progress.png",
  [int]$Total = 300,
  [string]$Title = "Nimbus 4.0 NPS vs deployed 3.0"
)

Add-Type -AssemblyName System.Drawing

$rows = Import-Csv (Join-Path $Dir "points.csv")
$llrs = Import-Csv (Join-Path $Dir "llr.csv")
$n = $rows.Count
if ($n -lt 1) { throw "no games" }

$W = 1000; $H = 660
$bmp = New-Object System.Drawing.Bitmap($W, $H)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit

$bg = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::White)
$g.FillRectangle($bg, 0, 0, $W, $H)

$fontT = New-Object System.Drawing.Font("Segoe UI", 14, [System.Drawing.FontStyle]::Bold)
$font = New-Object System.Drawing.Font("Segoe UI", 9)
$fontB = New-Object System.Drawing.Font("Segoe UI", 10, [System.Drawing.FontStyle]::Bold)
$black = [System.Drawing.Brushes]::Black
$gray = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(120,120,120))
$lightgray = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(225,225,225))
$axis = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(60,60,60))
$blue = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(30,90,200), 2)
$red = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(200,40,40), 2)
$dash = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(140,140,140), 1)
$dash.DashStyle = [System.Drawing.Drawing2D.DashStyle]::Dash
$green = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(20,140,60), 1)
$green.DashStyle = [System.Drawing.Drawing2D.DashStyle]::Dash
$blueBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(30,90,200))
$redBrush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(200,40,40))

$g.DrawString($Title, $fontT, $black, 20, 12)

# ----- panel geometry -----
$left = 70; $width = 890
$scoreTop = 60;  $scoreH = 210
$llrTop = 360;   $llrH = 210

function MapX([double]$games, [double]$left, [double]$width, [double]$total) {
  return $left + ($games / $total) * $width
}

# ----- score panel -----
$g.DrawString("score % (candidate side), 50% = equal", $fontB, $black, $left, $scoreTop - 22)
$y0 = $scoreTop; $y1 = $scoreTop + $scoreH
for ($s = 0; $s -le 100; $s += 20) {
  $yy = $y1 - ($s / 100.0) * $scoreH
  $g.DrawLine($lightgray, $left, $yy, $left + $width, $yy)
  $g.DrawString("$s%", $font, $gray, 30, $yy - 7)
}
$xm = MapX 50.0 $left $width $Total
$g.DrawLine($dash, [float]$left, [float]($y1 - 0.5 * $scoreH), [float]($left + $width), [float]($y1 - 0.5 * $scoreH))
$g.DrawLine($axis, $left, $y1, $left + $width, $y1)
$g.DrawLine($axis, $left, $y0, $left, $y1)

$pts = New-Object 'System.Collections.Generic.List[System.Drawing.PointF]'
$lastW = 0; $lastL = 0; $lastD = 0
foreach ($r in $rows) {
  $nn = [double]$r.n - 0.5
  $p = ([double]$r.w + 0.5 * [double]$r.d) / [double]$r.n
  $x = MapX $nn $left $width $Total
  $y = $y1 - $p * $scoreH
  $pts.Add([System.Drawing.PointF]::new([float]$x, [float]$y))
  $lastW = [int]$r.w; $lastL = [int]$r.l; $lastD = [int]$r.d
}
if ($pts.Count -gt 1) { $g.DrawLines($blue, $pts.ToArray()) }
$lp = $pts[$pts.Count - 1]
$g.FillEllipse($blueBrush, $lp.X - 3, $lp.Y - 3, 6, 6)

$p = ($lastW + 0.5 * $lastD) / $n
$se = [math]::Sqrt($p * (1 - $p) / $n)
$elo = -400 * [math]::Log10((1 / $p) - 1)
$eloLo = -400 * [math]::Log10((1 / [math]::Max(0.001, $p - 1.96 * $se)) - 1)
$eloHi = -400 * [math]::Log10((1 / [math]::Min(0.999, $p + 1.96 * $se)) - 1)
$summary = ("{0} games: +{1} -{2} ={3}   score {4:N1}%   Elo {5:+0;-0} (95% CI {6:+0;-0}..{7:+0;-0})" -f `
  $n, $lastW, $lastL, $lastD, ($p * 100), $elo, $eloLo, $eloHi)
$g.DrawString($summary, $fontB, $black, $left, $y1 + 8)

# ----- x axis ticks (games) -----
for ($t = 0; $t -le $Total; $t += 50) {
  $xx = MapX ([double]$t) $left $width $Total
  $g.DrawLine($lightgray, $xx, $y0, $xx, $y1)
  $g.DrawLine($lightgray, $xx, $llrTop, $xx, $llrTop + $llrH)
  $g.DrawString("$t", $font, $gray, $xx - 10, $llrTop + $llrH + 6)
}

# ----- LLR panel -----
$g.DrawString("SPRT LLR (stop at +/-2.944; + leans candidate)", $fontB, $black, $left, $llrTop - 22)
$y0 = $llrTop; $y1 = $llrTop + $llrH
$ymax = 4.0
for ($v = -4; $v -le 4; $v += 2) {
  $yy = $y1 - (($v + $ymax) / (2 * $ymax)) * $llrH
  $g.DrawLine($lightgray, $left, $yy, $left + $width, $yy)
  $g.DrawString(("{0:+0;-0;0}" -f $v), $font, $gray, 38, $yy - 7)
}
$g.DrawLine($axis, $left, $y1, $left + $width, $y1)
$g.DrawLine($axis, $left, $y0, $left, $y1)

$umb = $y1 - ((0.0 + $ymax) / (2 * $ymax)) * $llrH
$thr = $y1 - ((2.944 + $ymax) / (2 * $ymax)) * $llrH
$thrn = $y1 - ((-2.944 + $ymax) / (2 * $ymax)) * $llrH
$g.DrawLine($dash, $left, $umb, $left + $width, $umb)
$g.DrawLine($green, $left, $thr, $left + $width, $thr)
$g.DrawLine($green, $left, $thrn, $left + $width, $thrn)

$lpts = New-Object 'System.Collections.Generic.List[System.Drawing.PointF]'
$lastLlr = 0.0
foreach ($r in $llrs) {
  $x = MapX ([double]$r.n) $left $width $Total
  $y = $y1 - (([double]$r.llr + $ymax) / (2 * $ymax)) * $llrH
  $lpts.Add([System.Drawing.PointF]::new([float]$x, [float]$y))
  $lastLlr = [double]$r.llr
}
if ($lpts.Count -gt 1) { $g.DrawLines($red, $lpts.ToArray()) }
$lp = $lpts[$lpts.Count - 1]
$g.FillEllipse($redBrush, $lp.X - 3, $lp.Y - 3, 6, 6)
$g.DrawString(("LLR {0:+0.00;-0.00}" -f $lastLlr), $fontB, $black, $left, $y1 + 8)

$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output "saved $Out ($n games, LLR $lastLlr, score $([math]::Round($p*100,1))%)"
