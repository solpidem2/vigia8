# Empaqueta el supervisor para llevarlo a la PC i5.
#
#   .\tools\empaquetar_supervisor.ps1
#
# Genera dist\vigia8-supervisor.zip con el código, las dependencias declaradas y
# la documentación mínima. NO incluye el venv, la evidencia ni los modelos: eso se
# genera o se descarga en el equipo de destino.

param(
    [string]$Salida = ''
)

$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($Salida)) { $Salida = Join-Path $raiz 'dist' }

$origen = Join-Path $raiz 'supervisor'
if (-not (Test-Path $origen)) { throw "No existe $origen" }

$etapa = Join-Path $env:TEMP ("vigia8-supervisor-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $etapa | Out-Null
$paquete = Join-Path $etapa 'vigia8-supervisor'
New-Item -ItemType Directory -Force -Path $paquete | Out-Null

try {
    Write-Host 'Copiando código del supervisor...' -ForegroundColor Cyan
    Copy-Item (Join-Path $origen 'app') (Join-Path $paquete 'app') -Recurse
    foreach ($archivo in 'requirements.txt', 'README.md', '.env.example') {
        $ruta = Join-Path $origen $archivo
        if (Test-Path $ruta) { Copy-Item $ruta (Join-Path $paquete $archivo) }
    }

    # Documentación que conviene tener a mano en el otro equipo.
    New-Item -ItemType Directory -Force -Path (Join-Path $paquete 'docs') | Out-Null
    foreach ($doc in 'protocolo.md', 'mediciones.md', 'operacion.md') {
        $ruta = Join-Path $raiz "docs\$doc"
        # Join-Path solo acepta dos rutas en PowerShell 5.1.
        if (Test-Path $ruta) { Copy-Item $ruta (Join-Path (Join-Path $paquete 'docs') $doc) }
    }

    # Basura de Python y datos locales.
    Get-ChildItem $paquete -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force
    Get-ChildItem $paquete -Recurse -File -Include '*.pyc', '*.log' -ErrorAction SilentlyContinue |
        Remove-Item -Force

    New-Item -ItemType Directory -Force -Path $Salida | Out-Null
    $zip = Join-Path $Salida 'vigia8-supervisor.zip'
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Compress-Archive -Path (Join-Path $etapa '*') -DestinationPath $zip -CompressionLevel Optimal

    $tamano = [math]::Round((Get-Item $zip).Length / 1KB, 0)
    $archivos = (Get-ChildItem $paquete -Recurse -File | Measure-Object).Count

    Write-Host ''
    Write-Host "  Paquete listo: $zip" -ForegroundColor Green
    Write-Host "  $archivos archivos, $tamano KB"
    Write-Host ''
    Write-Host '  En la PC i5:' -ForegroundColor Cyan
    Write-Host '    Expand-Archive vigia8-supervisor.zip -DestinationPath C:\vigia8'
    Write-Host '    cd C:\vigia8\vigia8-supervisor'
    Write-Host '    python -m venv .venv ; .\.venv\Scripts\Activate.ps1'
    Write-Host '    pip install -r requirements.txt'
    Write-Host '    uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1'
    Write-Host ''
    Write-Host '  El VLM se descarga aparte (ver README.md#2-levantar-el-vlm-proceso-aparte).' -ForegroundColor DarkGray
}
finally {
    Remove-Item $etapa -Recurse -Force -ErrorAction SilentlyContinue
}
