# Arranca el programa ya empaquetado y comprueba que responde y deja entrar.
param([Parameter(Mandatory)][string]$Programa)
$ErrorActionPreference = "Stop"
$env:TIENDA_DATOS = Join-Path $env:RUNNER_TEMP ([guid]::NewGuid())
$env:TIENDA_SIN_NAVEGADOR = "1"
$proceso = Start-Process $Programa -PassThru
try {
    $listo = $false
    foreach ($intento in 1..60) {
        try { Invoke-RestMethod http://127.0.0.1:8765/api/configurar | Out-Null; $listo = $true; break }
        catch { Start-Sleep 1 }
    }
    if (-not $listo) { throw "El programa no respondió" }
    Invoke-RestMethod http://127.0.0.1:8765/api/configurar -Method Post `
        -ContentType "application/json" -Body '{"nombre": "Prueba", "pin": "1111", "ejemplos": true}' | Out-Null
    $sesion = Invoke-RestMethod http://127.0.0.1:8765/api/sesion -Method Post `
        -ContentType "application/json" -Body '{"usuario_id": 1, "pin": "1111"}'
    $cabecera = @{ Authorization = "Bearer $($sesion.token)" }
    $resumen = Invoke-RestMethod http://127.0.0.1:8765/api/resumen -Headers $cabecera
    if (-not $resumen.mensaje) { throw "No se armó el resumen" }
    $pagina = Invoke-WebRequest http://127.0.0.1:8765/ -UseBasicParsing
    if ($pagina.Content -notmatch "Control de la tienda") { throw "No se ven las pantallas" }
    Write-Host "El programa arranca correctamente"
}
finally {
    Stop-Process -Id $proceso.Id -Force
    $proceso.WaitForExit()
}
