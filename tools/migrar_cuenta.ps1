# Migra el proyecto a otra cuenta de GitHub.
#
# Requisito: la cuenta nueva debe estar ya autenticada en gh, además de la vieja:
#   .\tools\gh\bin\gh.exe auth login
# (puedes tener varias cuentas; este script cambia la activa a la nueva).
#
# Uso:
#   .\tools\migrar_cuenta.ps1 -Usuario NUEVO_USUARIO
#   .\tools\migrar_cuenta.ps1 -Usuario NUEVO_USUARIO -Nombre vigia8 -Visibilidad public
#
# Hace: cambia la cuenta activa de gh, crea el repo si no existe, apunta el remoto
# origin al repo nuevo y sube main. El repo anterior queda como «origen-anterior».

param(
    [Parameter(Mandatory = $true)]
    [string]$Usuario,

    [string]$Nombre = 'vigia8',

    [ValidateSet('public', 'private')]
    [string]$Visibilidad = 'public'
)

# En PowerShell 5.1 los programas nativos escriben su salida normal en stderr y
# con 'Stop' se convierte en excepción; controlamos los fallos con $LASTEXITCODE.
$ErrorActionPreference = 'Continue'
$raiz = Split-Path -Parent $PSScriptRoot
$gh = Join-Path $raiz 'tools\gh\bin\gh.exe'
if (-not (Test-Path $gh)) { $gh = 'gh' }

Push-Location $raiz
try {
    $estado = (& $gh auth status 2>&1 | Out-String)
    if ($estado -notmatch ("account\s+" + [regex]::Escape($Usuario) + "\b")) {
        Write-Host "La cuenta '$Usuario' no está autenticada en gh." -ForegroundColor Red
        Write-Host 'Ejecuta primero: .\tools\gh\bin\gh.exe auth login' -ForegroundColor Yellow
        Write-Host 'y autoriza con la cuenta NUEVA en el navegador.' -ForegroundColor Yellow
        exit 1
    }

    Write-Host "Cambiando a la cuenta $Usuario..." -ForegroundColor Cyan
    & $gh auth switch --hostname github.com --user $Usuario
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo cambiar de cuenta en gh' }

    $rutaRepo = "$Usuario/$Nombre"
    & $gh repo view $rutaRepo --json name 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Creando repositorio $rutaRepo ($Visibilidad)..." -ForegroundColor Cyan
        & $gh repo create $Nombre "--$Visibilidad" --source . --remote origin --push
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear el repositorio' }
    }
    else {
        Write-Host "El repositorio $rutaRepo ya existe; actualizando remoto y subiendo..." -ForegroundColor Cyan
        if (-not (git remote)) {
            git remote add origin "https://github.com/$rutaRepo.git"
        }
        else {
            $actual = (git remote get-url origin)
            if ($actual -notmatch [regex]::Escape($rutaRepo)) {
                git remote rename origin origen-anterior 2>$null
                git remote add origin "https://github.com/$rutaRepo.git"
            }
        }
        git push -u origin main
        if ($LASTEXITCODE -ne 0) { throw 'El push falló' }
    }

    Write-Host ''
    Write-Host "Repositorio: https://github.com/$rutaRepo" -ForegroundColor Green
    Write-Host 'Seguir el build con:' -ForegroundColor Cyan
    Write-Host "  $gh run watch" -ForegroundColor Cyan
}
finally {
    Pop-Location
}
