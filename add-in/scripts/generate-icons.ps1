param(
  [string]$OutputDirectory = (Join-Path $PSScriptRoot "..\public\assets")
)

Add-Type -AssemblyName System.Drawing
$outputFull = [System.IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Force -Path $outputFull | Out-Null

function New-RoundedRectanglePath {
  param([float]$X, [float]$Y, [float]$Width, [float]$Height, [float]$Radius)
  $path = New-Object System.Drawing.Drawing2D.GraphicsPath
  $diameter = $Radius * 2
  $path.AddArc($X, $Y, $diameter, $diameter, 180, 90)
  $path.AddArc($X + $Width - $diameter, $Y, $diameter, $diameter, 270, 90)
  $path.AddArc($X + $Width - $diameter, $Y + $Height - $diameter, $diameter, $diameter, 0, 90)
  $path.AddArc($X, $Y + $Height - $diameter, $diameter, $diameter, 90, 90)
  $path.CloseFigure()
  return $path
}

foreach ($size in 16, 32, 64, 80) {
  $bitmap = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
  $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
  $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
  $graphics.Clear([System.Drawing.Color]::Transparent)

  $inset = [Math]::Max(1.0, $size * 0.03)
  $side = $size - 2 * $inset
  $radius = [Math]::Max(2.5, $size * 0.23)
  $backgroundPath = New-RoundedRectanglePath -X $inset -Y $inset -Width $side -Height $side -Radius $radius
  $backgroundBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 201, 100, 66))
  $graphics.FillPath($backgroundBrush, $backgroundPath)

  $cx = $size / 2.0
  $cy = $size / 2.0
  $outer = $size * 0.29
  $inner = $outer * 0.30
  $star = [System.Drawing.PointF[]]@(
    [System.Drawing.PointF]::new([float]$cx, [float]($cy - $outer)),
    [System.Drawing.PointF]::new([float]($cx + $inner), [float]($cy - $inner)),
    [System.Drawing.PointF]::new([float]($cx + $outer), [float]$cy),
    [System.Drawing.PointF]::new([float]($cx + $inner), [float]($cy + $inner)),
    [System.Drawing.PointF]::new([float]$cx, [float]($cy + $outer)),
    [System.Drawing.PointF]::new([float]($cx - $inner), [float]($cy + $inner)),
    [System.Drawing.PointF]::new([float]($cx - $outer), [float]$cy),
    [System.Drawing.PointF]::new([float]($cx - $inner), [float]($cy - $inner))
  )
  $sparkBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 253, 249, 243))
  $graphics.FillPolygon($sparkBrush, [System.Drawing.PointF[]]$star)

  $dotRadius = [Math]::Max(1.1, $size * 0.07)
  $dotX = $size * 0.735 - $dotRadius
  $dotY = $size * 0.275 - $dotRadius
  $graphics.FillEllipse($sparkBrush, [float]$dotX, [float]$dotY, [float]($dotRadius * 2), [float]($dotRadius * 2))

  $target = Join-Path $outputFull ("icon-{0}.png" -f $size)
  $bitmap.Save($target, [System.Drawing.Imaging.ImageFormat]::Png)

  $sparkBrush.Dispose()
  $backgroundBrush.Dispose()
  $backgroundPath.Dispose()
  $graphics.Dispose()
  $bitmap.Dispose()
}
