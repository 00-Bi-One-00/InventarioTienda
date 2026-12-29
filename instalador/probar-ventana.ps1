# Abre la ventana instalada, comprueba que arranca el servidor y que este sigue
# vivo al cerrarla.
param([Parameter(Mandatory)][string]$Carpeta)
$ErrorActionPreference = "Stop"
$env:TIENDA_DATOS = Join-Path $env:RUNNER_TEMP ([guid]::NewGuid())
function Responde {
    try { Invoke-RestMethod http://127.0.0.1:8765/api/configurar -TimeoutSec 3 | Out-Null; return $true }
    catch { return $false }
}
if (Responde) { throw "Ya había un servidor encendido" }
$ventana = Start-Process (Join-Path $Carpeta "PuntoDeVenta.exe") -PassThru
try {
    $listo = $false
    foreach ($intento in 1..60) { if (Responde) { $listo = $true; break }; Start-Sleep 1 }
    if (-not $listo) { throw "La ventana no arrancó el servidor" }
    Stop-Process -Id $ventana.Id -Force
    $ventana.WaitForExit()
    Start-Sleep 3
    if (-not (Responde)) { throw "El servidor se apagó al cerrar la ventana" }
    Write-Host "La ventana arranca el servidor y este sigue al cerrarla"
}
finally {
    Get-Process ControlTienda, PuntoDeVenta -ErrorAction SilentlyContinue | Stop-Process -Force
}
