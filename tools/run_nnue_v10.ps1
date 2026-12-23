# NNUE v10 staged pipeline launcher (hidden). Safe to run repeatedly:
# the script refuses to start a second copy, and the pipeline itself
# skips finished stages and retries interrupted ones.
$root = "C:\Users\Komputer\Documents\Qoder\2026-12-03\1a9593c7\nimbus"
$py = "C:/Users/Komputer/AppData/Local/Python/pythoncore-3.15-64/python.exe"
$running = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'nnue_v10_pipeline\.py' }
if (-not $running) {
    Start-Process -FilePath $py -ArgumentList '-u', 'tools\nnue_v10_pipeline.py' -WorkingDirectory $root -WindowStyle Hidden
}
