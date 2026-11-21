# Laboratorio local: gateway + supervisor + stream de prueba en una sola máquina.
#
#   .\tools\laboratorio.ps1
#   .\tools\laboratorio.ps1 -PuertoSupervisor 8081
#
# Deja tres procesos corriendo y muestra las URLs que hay que poner en la app.
# Ctrl+C para parar (los tres se cierran solos).

param(
    [int]$PuertoMock = 8099,
    [int]$PuertoGateway = 1985,
    [int]$PuertoSupervisor = 8080,
    [switch]$SinVlm
)

$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot
$py = Join-Path $raiz 'supervisor\.venv\Scripts\python.exe'
$go2rtc = Join-Path $raiz 'tools\go2rtc.exe'

function Comprobar([string]$ruta, [string]$queFalta) {
    if (-not (Test-Path $ruta)) {
        Write-Host "Falta $ruta" -ForegroundColor Red
        Write-Host "  $queFalta" -ForegroundColor Yellow
        exit 1
    }
}

Comprobar $py 'Crea el venv: cd supervisor; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt'
Comprobar $go2rtc 'Descarga go2rtc_win64.zip de github.com/AlexxIT/go2rtc/releases y descomprímelo en tools\'

$procesos = @()

function Esperar([string]$url) {
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        $codigo = curl.exe -s -o NUL -w "%{http_code}" --max-time 2 $url
        if ($codigo -eq '200') { return $true }
    }
    return $false
}

try {
    Write-Host '1/3  stream MJPEG sintético...' -ForegroundColor Cyan
    $procesos += Start-Process -FilePath $py `
        -ArgumentList 'tools\mock_mjpeg.py', '--puerto', $PuertoMock `
        -WorkingDirectory $raiz -PassThru -WindowStyle Hidden

    Write-Host '2/3  gateway go2rtc...' -ForegroundColor Cyan
    # Ruta relativa a propósito: Start-Process no entrecomilla los argumentos y
    # "C:\yolo iphone\..." se partiría en dos.
    $procesos += Start-Process -FilePath $go2rtc `
        -ArgumentList '-config', 'tools\go2rtc.test.yaml' `
        -WorkingDirectory $raiz -PassThru -WindowStyle Hidden

    Write-Host '3/3  supervisor...' -ForegroundColor Cyan
    if (-not $SinVlm) {
        $env:VIGIA_VLM_URL = 'http://127.0.0.1:9931'
    }
    $procesos += Start-Process -FilePath $py `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', $PuertoSupervisor, '--workers', '1' `
        -WorkingDirectory (Join-Path $raiz 'supervisor') -PassThru -WindowStyle Hidden

    if (-not (Esperar "http://127.0.0.1:$PuertoSupervisor/api/v1/health")) {
        Write-Host 'El supervisor no arrancó; revisa que el puerto esté libre.' -ForegroundColor Red
        exit 1
    }
    if (-not (Esperar "http://127.0.0.1:$PuertoGateway/api/streams")) {
        Write-Host 'go2rtc no arrancó.' -ForegroundColor Red
        exit 1
    }

    $ip = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
        Select-Object -First 1).IPAddress

    Write-Host ''
    Write-Host '  Laboratorio listo' -ForegroundColor Green
    Write-Host "  Stream para la app : http://$ip`:$PuertoGateway/api/stream.mjpeg?src=test"
    Write-Host "  Supervisor         : http://$ip`:$PuertoSupervisor"
    Write-Host "  Cámara             : test"
    Write-Host "  Panel go2rtc       : http://$ip`:$PuertoGateway"
    Write-Host ''
    if (-not $SinVlm) {
        Write-Host '  (sin VLM levantado: el supervisor responderá con reglas y aviso vlm_no_disponible)'
        Write-Host '  Para el VLM: tools\llama\llama-server.exe -m models\... --mmproj models\... --jinja --port 9931'
    }
    Write-Host ''
    Write-Host '  Ctrl+C para parar.' -ForegroundColor DarkGray

    while ($true) { Start-Sleep -Seconds 2 }
}
finally {
    Write-Host ''
    Write-Host 'Parando el laboratorio...' -ForegroundColor Yellow
    foreach ($proceso in $procesos) {
        if ($proceso -and -not $proceso.HasExited) {
            try { Stop-Process -Id $proceso.Id -Force -ErrorAction SilentlyContinue } catch { }
        }
    }
    Get-Process go2rtc -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host 'Parado.' -ForegroundColor Yellow
}
