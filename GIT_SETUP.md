# Guía Git — CineReel y MyCinema

Ejecuta esto en PowerShell. Solo la primera vez: configura tu identidad.

```powershell
git config --global user.name "Tu Nombre"
git config --global user.email "tu@email.com"
git config --global init.defaultBranch main
```

## Paso 0 — Respaldar el proyecto original ANTES de tocarlo

```powershell
cd C:\Proyectos\ig
git init
git add -A
git commit -m "Snapshot: proyecto ig original funcionando (pipeline reel mensual + chroma injector)"
```

⚠️ Si `git add -A` intenta agregar `Reel_Peliculas_Mayo.mp4` (150 MB) o la
carpeta `movies/`, primero crea un `.gitignore` mínimo:

```powershell
@"
*.mp4
*.mkv
*.whl
movies/
output/
ig.zip
__pycache__/
"@ | Out-File -Encoding utf8 .gitignore
git add -A
git commit -m "Snapshot: proyecto ig original funcionando"
```

## Paso 1 — Inicializar CineReel

```powershell
# Descomprime CineReel_scaffold.zip en C:\Proyectos\CineReel y luego:
cd C:\Proyectos\CineReel
git init
git add -A
git commit -m "Fase 1: scaffold CineReel (paquete, CLI, geometría feed-safe, temas, contrato de datos)"
```

El `.gitignore` incluido ya excluye videos, `output/`, fuentes y el venv.

## Paso 2 — Inicializar MyCinema

```powershell
cd C:\Proyectos\MyCinema
# Copia el archivo gitignore_MyCinema.txt del scaffold como .gitignore:
Copy-Item C:\Proyectos\CineReel\gitignore_MyCinema.txt .gitignore
git init
git add -A
git commit -m "Snapshot: MyCinema WPF (reproductor + biblioteca + TMDB + login)"
```

⚠️ **Antes del commit revisa que tu API key de TMDB no esté hardcodeada** en el
código. Si lo está: muévela a un archivo `appsettings.local.json` (ya ignorado
por el gitignore) o a una variable de entorno, y recién entonces haz el commit.
Una key commiteada queda en el historial para siempre.

## Paso 3 — Repos remotos privados (recomendado)

Con GitHub CLI (`winget install GitHub.cli`, luego `gh auth login`):

```powershell
cd C:\Proyectos\CineReel
gh repo create CineReel --private --source . --push

cd C:\Proyectos\MyCinema
gh repo create MyCinema --private --source . --push
```

**Privados**, siempre: MyCinema maneja tu key de TMDB y CineReel referencia tu
biblioteca personal de películas.

## Flujo diario sugerido

```powershell
git add -A
git commit -m "descripción corta de qué cambió"
git push
```

Commits chicos y frecuentes. Antes de cada refactor grande: commit. Es tu
máquina del tiempo.
