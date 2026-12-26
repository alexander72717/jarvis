# Los modelos con que JARVIS sabe cuándo terminas de hablar y atiende a «Hey Jarvis» (5 MB). Todo corre en este PC.
# Son de openWakeWord (github.com/dscripka/openWakeWord); el de «Hey Jarvis» es solo para uso no comercial (CC BY-NC-SA 4.0).
#   powershell -ExecutionPolicy Bypass -File scripts\descargar_oido.ps1
$ErrorActionPreference = "Stop"
$destino = Join-Path (Split-Path $PSScriptRoot -Parent) "data\oido"
New-Item -ItemType Directory -Force $destino | Out-Null
foreach ($f in "silero_vad.onnx", "melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx") {
    $ruta = Join-Path $destino $f
    if (Test-Path $ruta) { continue }
    Invoke-WebRequest "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/$f" -OutFile "$ruta.tmp" -UseBasicParsing
    Move-Item "$ruta.tmp" $ruta
    Write-Output "Listo: $f"
}
Write-Output "Ahora: clic derecho en la isla -> Atender a Oye Jarvis."
