# Publica el proyecto en GitHub y lanza el primer build en la nube.
#
# Uso:
#   .\tools\publicar.ps1                      # repo público, nombre "vigia8"
#   .\tools\publicar.ps1 -Nombre mi-app -Visibilidad private
#
# Requiere autenticación previa con el gh incluido:
#   .\tools\gh\bin\gh.exe auth login

param(
    [string]$Nombre = 'vigia8',
    [ValidateSet('public', 'private')]
    [string]$Visibilidad = 'public'
)

$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot

$gh = Join-Path $PSScriptRoot 'gh\bin\gh.exe'
if (-not (Test-Path $gh)) { $gh = 'gh' }

& $gh auth status 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host ''
    Write-Host 'No estás autenticado en GitHub. Ejecuta:' -ForegroundColor Yellow
    Write-Host "    $gh auth login" -ForegroundColor Cyan
    Write-Host 'Elige GitHub.com, HTTPS, y autoriza en el navegador.' -ForegroundColor Yellow
    exit 1
}

Push-Location $raiz
try {
    $remotos = git remote
    if (-not $remotos) {
        Write-Host "Creando repositorio '$Nombre' ($Visibilidad)..." -ForegroundColor Cyan
        & $gh repo create $Nombre "--$Visibilidad" --source . --remote origin --push
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear el repositorio' }
    }
    else {
        Write-Host 'Ya existe un remoto; empujando cambios...' -ForegroundColor Cyan
        git push -u origin main
    }

    Write-Host ''
    Write-Host 'Build lanzado. Sigue el progreso con:' -ForegroundColor Green
    Write-Host "    $gh run watch" -ForegroundColor Cyan
    & $gh run list --limit 1
}
finally {
    Pop-Location
}
