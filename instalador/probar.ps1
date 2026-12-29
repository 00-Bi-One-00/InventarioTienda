# Arranca el programa ya empaquetado y comprueba que responde y deja entrar.
param([Parameter(Mandatory)][string]$Programa)
$ErrorActionPreference = "Stop"
$env:TIENDA_DATOS = Join-Path $env:RUNNER_TEMP ([guid]::NewGuid())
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
    # Al activar la red se reinicia solo y atiende por la dirección de la computadora.
    Invoke-RestMethod http://127.0.0.1:8765/api/red -Method Put -Headers $cabecera `
        -ContentType "application/json" -Body '{"activa": true}' | Out-Null
    $ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1).IPAddress
    $enRed = $false
    foreach ($intento in 1..30) {
        Start-Sleep 1
        try { Invoke-RestMethod "http://${ip}:8765/api/equipo" -TimeoutSec 3 | Out-Null; $enRed = $true; break } catch { }
    }
    if (-not $enRed) { throw "No atendió por la red" }
    Write-Host "El programa arranca correctamente"
}
finally {
    Stop-Process -Id $proceso.Id -Force
    $proceso.WaitForExit()
}
