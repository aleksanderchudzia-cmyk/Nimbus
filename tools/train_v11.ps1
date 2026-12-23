# NNUE v11: identical hyperparameters for kp768 and halfkp (12 epochs),
# data v1_h+v2+v3+v4. Refuses to start while datagen or another training
# run is active; writes one log per net.
$root = "C:\Users\Komputer\Documents\Qoder\2026-12-03\1a9593c7\nimbus"
$py = "C:/Users/Komputer/AppData/Local/Python/pythoncore-3.15-64/python.exe"
$busy = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq 'python.exe' -and $_.CommandLine -match 'gen_nnue_data|train_nnue'
}
if ($busy) {
    Write-Host "busy: datagen/training still running, refusing to start"
    exit 1
}
Set-Location $root
try { (Get-Process -Id $PID).PriorityClass = 'BelowNormal' } catch {}
$env:OMP_NUM_THREADS = "8"
$env:OPENBLAS_NUM_THREADS = "8"
$data = "data/nnue_self_v1_h.txt,data/nnue_self_v2.txt,data/nnue_self_v3.txt,data/nnue_self_v4.txt"
foreach ($net in @("kp768", "halfkp")) {
    & $py -u tools/train_nnue.py --features $net --h2 64 --buckets 4 `
        --lambda-result 0 --epochs 12 --data $data `
        --out "nets/nimbus_v11_$net.nnue" 2>&1 |
        Tee-Object -FilePath "data/train_v11_$net.log"
    if ($LASTEXITCODE -ne 0) { Write-Host "train $net failed ($LASTEXITCODE)"; exit 1 }
}
Write-Host "v11 training done"
