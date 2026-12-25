#Requires -Version 5.1
<#
.SYNOPSIS
    Installation des outils de sécurité DeepAudit (Windows)

.DESCRIPTION
    Installe le bac à sable et les outils d'analyse de sécurité externes :
    - Outils Python : semgrep, bandit, safety
    - Outils système : gitleaks, osv-scanner, trufflehog
    - Image du bac à sable Docker

    Fonctionnalités :
    - Plusieurs méthodes d'installation, essayées l'une après l'autre
    - Nouveaux essais automatiques en cas de problème réseau
    - Diagnostic détaillé des erreurs
    - Prise en charge d'un proxy
    - Compatible avec les environnements virtuels

.EXAMPLE
    .\setup_security_tools.ps1
    .\setup_security_tools.ps1 -InstallAll
    .\setup_security_tools.ps1 -VerifyOnly
#>

[CmdletBinding()]
param(
    [switch]$InstallAll,
    [switch]$PythonOnly,
    [switch]$SystemOnly,
    [switch]$DockerOnly,
    [switch]$VerifyOnly,
    [switch]$IncludeOptional,
    [switch]$Verbose,
    [switch]$Help
)

# ============================================================
# Configuration
# ============================================================

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"

# Versions
$GITLEAKS_VERSION = "8.18.4"
$OSV_SCANNER_VERSION = "1.8.3"
$TRUFFLEHOG_VERSION = "3.80.0"

# Nouveaux essais
$MAX_RETRIES = 3
$RETRY_DELAY = 2

# Dossier du script
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

# Dossier d'installation des outils
$ToolsDir = "$env:LOCALAPPDATA\DeepAudit\tools"

# ============================================================
# Fonctions utilitaires
# ============================================================

function Write-ColorOutput {
    param(
        [string]$Message,
        [string]$Type = "Info"
    )

    switch ($Type) {
        "Success" { Write-Host "✓ $Message" -ForegroundColor Green }
        "Error"   { Write-Host "✗ $Message" -ForegroundColor Red }
        "Warning" { Write-Host "! $Message" -ForegroundColor Yellow }
        "Info"    { Write-Host "→ $Message" -ForegroundColor Cyan }
        "Debug"   { if ($script:VerboseMode) { Write-Host "  $Message" -ForegroundColor DarkGray } }
        "Header"  {
            Write-Host ""
            Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Blue
            Write-Host "  $Message" -ForegroundColor Blue
            Write-Host "═══════════════════════════════════════════════════════════════" -ForegroundColor Blue
            Write-Host ""
        }
    }
}

function Test-Command {
    param([string]$Command)
    $result = Get-Command -Name $Command -ErrorAction SilentlyContinue
    return [bool]$result
}

function Test-AdminPrivilege {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-SystemArchitecture {
    if ([Environment]::Is64BitOperatingSystem) {
        return "x64"
    }
    return "x86"
}

# Téléchargement avec nouveaux essais
function Download-WithRetry {
    param(
        [string]$Url,
        [string]$OutFile,
        [string]$Description
    )

    for ($attempt = 1; $attempt -le $MAX_RETRIES; $attempt++) {
        Write-ColorOutput "Téléchargement de $Description (essai $attempt/$MAX_RETRIES)..." "Info"

        try {
            # Active TLS 1.2
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

            $webClient = New-Object System.Net.WebClient

            # Prend en charge le proxy
            if ($env:HTTP_PROXY) {
                $proxy = New-Object System.Net.WebProxy($env:HTTP_PROXY)
                $webClient.Proxy = $proxy
            }

            $webClient.DownloadFile($Url, $OutFile)
            Write-ColorOutput "$Description : téléchargement réussi" "Success"
            return $true
        }
        catch {
            Write-ColorOutput "Échec du téléchargement : $_" "Warning"

            if ($attempt -lt $MAX_RETRIES) {
                Write-ColorOutput "Nouvel essai dans ${RETRY_DELAY} s..." "Info"
                Start-Sleep -Seconds $RETRY_DELAY
            }
        }
    }

    Write-ColorOutput "$Description : échec du téléchargement après $MAX_RETRIES essais" "Error"
    return $false
}

# Installation pip avec nouveaux essais
function Install-PipPackageWithRetry {
    param([string]$Package)

    for ($attempt = 1; $attempt -le $MAX_RETRIES; $attempt++) {
        Write-ColorOutput "Installation de $Package (essai $attempt/$MAX_RETRIES)..." "Info"

        try {
            # Essaie l'installation normale
            $result = & $script:PipCmd install $Package --quiet 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-ColorOutput "$Package : installation réussie" "Success"
                return $true
            }

            # Essaie avec --user
            $result = & $script:PipCmd install $Package --user --quiet 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-ColorOutput "$Package : installation réussie (--user)" "Success"
                return $true
            }

            # Met pip à jour après le premier échec
            if ($attempt -eq 1) {
                Write-ColorOutput "Mise à jour de pip puis nouvel essai..." "Debug"
                & $script:PipCmd install --upgrade pip --quiet 2>&1 | Out-Null
            }
        }
        catch {
            Write-ColorOutput "Erreur d'installation : $_" "Debug"
        }

        Start-Sleep -Seconds $RETRY_DELAY
    }

    Write-ColorOutput "$Package : échec de l'installation" "Error"
    return $false
}

# Détecte l'environnement Python
function Detect-PythonEnvironment {
    Write-ColorOutput "Détection de Python..." "Info"

    $script:PythonCmd = $null
    $script:PipCmd = $null

    # Vérifie l'environnement virtuel
    if ($env:VIRTUAL_ENV) {
        Write-ColorOutput "Environnement virtuel détecté : $env:VIRTUAL_ENV" "Info"
        $script:PythonCmd = "python"
        $script:PipCmd = "pip"
    }
    # Vérifie python
    elseif (Test-Command "python") {
        $script:PythonCmd = "python"

        # Vérifie qu'il s'agit de Python 3
        $version = & python --version 2>&1
        if ($version -notmatch "Python 3") {
            Write-ColorOutput "Python 3.x est nécessaire, version actuelle : $version" "Warning"
        }

        if (Test-Command "pip") {
            $script:PipCmd = "pip"
        }
        else {
            $script:PipCmd = "python -m pip"
        }
    }
    # Vérifie python3
    elseif (Test-Command "python3") {
        $script:PythonCmd = "python3"
        if (Test-Command "pip3") {
            $script:PipCmd = "pip3"
        }
        else {
            $script:PipCmd = "python3 -m pip"
        }
    }
    else {
        Write-ColorOutput "Python est introuvable ! Installez d'abord Python 3.8+" "Error"
        Write-ColorOutput "Téléchargement : https://www.python.org/downloads/" "Info"
        return $false
    }

    # Vérification
    try {
        $version = & $script:PythonCmd --version 2>&1
        Write-ColorOutput "Python: $version" "Success"

        # S'assure que pip est disponible
        $pipVersion = & $script:PipCmd --version 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-ColorOutput "pip n'est pas disponible, tentative d'installation..." "Warning"
            & $script:PythonCmd -m ensurepip --upgrade 2>&1 | Out-Null
        }

        return $true
    }
    catch {
        Write-ColorOutput "Échec de la vérification de Python : $_" "Error"
        return $false
    }
}

# Ajoute au PATH
function Add-ToPath {
    param([string]$Directory)

    # Session en cours
    if ($env:PATH -notlike "*$Directory*") {
        $env:PATH = "$Directory;$env:PATH"
    }

    # Enregistre dans le PATH de l'utilisateur
    $userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
    if ($userPath -notlike "*$Directory*") {
        [Environment]::SetEnvironmentVariable("PATH", "$Directory;$userPath", "User")
        Write-ColorOutput "$Directory ajouté au PATH de l'utilisateur" "Debug"
    }
}

# S'assure que le dossier des outils existe
function Ensure-ToolsDirectory {
    if (-not (Test-Path $ToolsDir)) {
        New-Item -ItemType Directory -Path $ToolsDir -Force | Out-Null
        Write-ColorOutput "Création du dossier des outils : $ToolsDir" "Info"
    }
    Add-ToPath $ToolsDir
}

# ============================================================
# Installation des outils Python
# ============================================================

function Install-PythonTools {
    Write-ColorOutput "Installation des outils de sécurité Python" "Header"

    if (-not (Detect-PythonEnvironment)) {
        return $false
    }

    $tools = @("bandit", "safety")
    $failed = @()
    $installed = @()

    # Semgrep est traité à part
    Write-ColorOutput "Vérification de semgrep..." "Info"
    if (Test-Command "semgrep") {
        $version = semgrep --version 2>&1 | Select-Object -First 1
        Write-ColorOutput "semgrep : déjà installé : $version" "Success"
    }
    else {
        if (Install-PipPackageWithRetry "semgrep") {
            $installed += "semgrep"
        }
        else {
            $failed += "semgrep"
            Write-ColorOutput "Échec de l'installation de semgrep avec pip, essayez une autre méthode" "Warning"
        }
    }

    # Installe les autres outils
    foreach ($tool in $tools) {
        Write-ColorOutput "Vérification de $tool..." "Info"
        if (Test-Command $tool) {
            Write-ColorOutput "$tool est déjà installé" "Success"
        }
        else {
            if (Install-PipPackageWithRetry $tool) {
                $installed += $tool
            }
            else {
                $failed += $tool
            }
        }
    }

    # Facultatif : TruffleHog
    if ($script:InstallOptional) {
        if (-not (Test-Command "trufflehog")) {
            Write-ColorOutput "Installation de trufflehog..." "Info"
            if (Install-PipPackageWithRetry "trufflehog") {
                $installed += "trufflehog"
            }
            else {
                $failed += "trufflehog"
            }
        }
    }

    # Affiche le résultat
    Write-Host ""
    if ($installed.Count -gt 0) {
        Write-ColorOutput "Installés : $($installed -join ', ')" "Success"
    }
    if ($failed.Count -gt 0) {
        Write-ColorOutput "Échec de l'installation : $($failed -join ', ')" "Warning"
        return $false
    }

    return $true
}

# ============================================================
# Installation des outils système
# ============================================================

function Install-SystemTools {
    Write-ColorOutput "Installation des outils système Windows" "Header"

    Ensure-ToolsDirectory

    $arch = Get-SystemArchitecture
    $failed = @()
    $installed = @()

    # ---- Gitleaks ----
    Write-ColorOutput "Vérification de gitleaks..." "Info"
    if (Test-Command "gitleaks") {
        Write-ColorOutput "gitleaks est déjà installé" "Success"
    }
    else {
        if (Install-Gitleaks) {
            $installed += "gitleaks"
        }
        else {
            $failed += "gitleaks"
        }
    }

    # ---- OSV-Scanner ----
    Write-ColorOutput "Vérification de osv-scanner..." "Info"
    if (Test-Command "osv-scanner") {
        Write-ColorOutput "osv-scanner est déjà installé" "Success"
    }
    else {
        if (Install-OsvScanner) {
            $installed += "osv-scanner"
        }
        else {
            $failed += "osv-scanner"
        }
    }

    # ---- TruffleHog (facultatif) ----
    if ($script:InstallOptional) {
        if (-not (Test-Command "trufflehog")) {
            Write-ColorOutput "Installation de trufflehog (binaire)..." "Info"
            if (Install-TruffleHog) {
                $installed += "trufflehog"
            }
        }
    }

    # Affiche le résultat
    Write-Host ""
    if ($installed.Count -gt 0) {
        Write-ColorOutput "Installés : $($installed -join ', ')" "Success"
    }
    if ($failed.Count -gt 0) {
        Write-ColorOutput "Échec de l'installation : $($failed -join ', ')" "Warning"
        return $false
    }

    return $true
}

function Install-Gitleaks {
    $arch = if ((Get-SystemArchitecture) -eq "x64") { "x64" } else { "x32" }
    $url = "https://github.com/gitleaks/gitleaks/releases/download/v$GITLEAKS_VERSION/gitleaks_${GITLEAKS_VERSION}_windows_${arch}.zip"
    $zipFile = "$env:TEMP\gitleaks.zip"

    if (Download-WithRetry -Url $url -OutFile $zipFile -Description "Gitleaks") {
        try {
            Expand-Archive -Path $zipFile -DestinationPath $ToolsDir -Force
            Remove-Item $zipFile -Force -ErrorAction SilentlyContinue
            Write-ColorOutput "Gitleaks : installation réussie" "Success"
            return $true
        }
        catch {
            Write-ColorOutput "Échec de la décompression de Gitleaks : $_" "Error"
        }
    }
    return $false
}

function Install-OsvScanner {
    $arch = if ((Get-SystemArchitecture) -eq "x64") { "amd64" } else { "386" }
    $url = "https://github.com/google/osv-scanner/releases/download/v$OSV_SCANNER_VERSION/osv-scanner_windows_${arch}.exe"
    $exeFile = "$ToolsDir\osv-scanner.exe"

    if (Download-WithRetry -Url $url -OutFile $exeFile -Description "OSV-Scanner") {
        Write-ColorOutput "OSV-Scanner : installation réussie" "Success"
        return $true
    }
    return $false
}

function Install-TruffleHog {
    $arch = if ((Get-SystemArchitecture) -eq "x64") { "amd64" } else { "386" }
    $url = "https://github.com/trufflesecurity/trufflehog/releases/download/v$TRUFFLEHOG_VERSION/trufflehog_${TRUFFLEHOG_VERSION}_windows_${arch}.tar.gz"
    $tarFile = "$env:TEMP\trufflehog.tar.gz"

    if (Download-WithRetry -Url $url -OutFile $tarFile -Description "TruffleHog") {
        try {
            # Utilise tar (Windows 10 1803+)
            tar -xzf $tarFile -C $ToolsDir 2>$null
            Remove-Item $tarFile -Force -ErrorAction SilentlyContinue
            Write-ColorOutput "TruffleHog : installation réussie" "Success"
            return $true
        }
        catch {
            Write-ColorOutput "Échec de la décompression de TruffleHog (Windows 10 1803+ nécessaire)" "Warning"
        }
    }
    return $false
}

# ============================================================
# Installation par gestionnaire de paquets (autre solution)
# ============================================================

function Install-WithPackageManager {
    Write-ColorOutput "Installation par gestionnaire de paquets" "Header"

    $hasScoop = Test-Command "scoop"
    $hasWinget = Test-Command "winget"
    $hasChoco = Test-Command "choco"

    if (-not ($hasScoop -or $hasWinget -or $hasChoco)) {
        Write-ColorOutput "Aucun gestionnaire de paquets détecté (scoop/winget/chocolatey)" "Warning"

        $response = Read-Host "Installer Scoop automatiquement (recommandé) ? [Y/n]"
        if ($response -ne 'n' -and $response -ne 'N') {
            try {
                Write-ColorOutput "Installation de Scoop..." "Info"
                Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force
                Invoke-RestMethod get.scoop.sh | Invoke-Expression
                $hasScoop = $true
                Write-ColorOutput "Scoop : installation réussie" "Success"
            }
            catch {
                Write-ColorOutput "Échec de l'installation de Scoop : $_" "Error"
                return $false
            }
        }
        else {
            return $false
        }
    }

    # Utilise Scoop
    if ($hasScoop) {
        Write-ColorOutput "Installation des outils avec Scoop..." "Info"

        # Ajoute le bucket
        scoop bucket add extras 2>$null
        scoop bucket add main 2>$null

        $scoopTools = @("gitleaks", "python")
        foreach ($tool in $scoopTools) {
            Write-ColorOutput "scoop install $tool..." "Info"
            scoop install $tool 2>&1 | Out-Null
            if (Test-Command $tool) {
                Write-ColorOutput "$tool : installation réussie" "Success"
            }
        }
    }
    # Utilise Winget
    elseif ($hasWinget) {
        Write-ColorOutput "Installation des outils avec Winget..." "Info"
        winget install --id=Gitleaks.Gitleaks -e --silent 2>&1 | Out-Null
    }
    # Utilise Chocolatey
    elseif ($hasChoco) {
        Write-ColorOutput "Installation des outils avec Chocolatey..." "Info"
        choco install gitleaks -y 2>&1 | Out-Null
    }

    return $true
}

# ============================================================
# Installation du bac à sable Docker
# ============================================================

function Install-DockerSandbox {
    Write-ColorOutput "Configuration du bac à sable Docker" "Header"

    # Vérifie Docker
    if (-not (Test-Command "docker")) {
        Write-ColorOutput "Docker n'est pas installé !" "Error"
        Write-ColorOutput "Installez Docker Desktop : https://www.docker.com/products/docker-desktop/" "Info"
        return $false
    }

    # Vérifie que Docker est démarré
    $dockerInfo = docker info 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-ColorOutput "Docker n'est pas démarré ! Démarrez Docker Desktop" "Error"

        # Essaie de démarrer Docker Desktop
        Write-ColorOutput "Tentative de démarrage de Docker Desktop..." "Info"
        Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe" -ErrorAction SilentlyContinue

        Write-ColorOutput "Attente du démarrage de Docker (60 s maximum)..." "Info"
        for ($i = 1; $i -le 12; $i++) {
            Start-Sleep -Seconds 5
            $dockerInfo = docker info 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-ColorOutput "Docker est démarré" "Success"
                break
            }
            Write-Host "." -NoNewline
        }
        Write-Host ""

        if ($LASTEXITCODE -ne 0) {
            Write-ColorOutput "Docker met trop de temps à démarrer, lancez Docker Desktop vous-même" "Error"
            return $false
        }
    }

    Write-ColorOutput "Docker est en cours d'exécution" "Success"

    # Construit l'image du bac à sable
    $sandboxDir = Join-Path $ProjectRoot "docker\sandbox"
    $dockerfile = Join-Path $sandboxDir "Dockerfile"

    if (-not (Test-Path $dockerfile)) {
        Write-ColorOutput "Création du Dockerfile du bac à sable..." "Info"
        New-SandboxDockerfile -Path $sandboxDir
    }

    Write-ColorOutput "Construction de l'image du bac à sable DeepAudit..." "Info"

    Push-Location $sandboxDir
    try {
        for ($attempt = 1; $attempt -le $MAX_RETRIES; $attempt++) {
            Write-ColorOutput "Construction de l'image (essai $attempt/$MAX_RETRIES)..." "Info"

            docker build -t deepaudit-sandbox:latest -f Dockerfile . 2>&1

            if ($LASTEXITCODE -eq 0) {
                Write-ColorOutput "Image du bac à sable construite : deepaudit-sandbox:latest" "Success"

                # Vérification
                Write-ColorOutput "Vérification de l'image du bac à sable..." "Info"
                docker run --rm deepaudit-sandbox:latest python3 --version
                Write-ColorOutput "Python fonctionne" "Success"

                return $true
            }

            Write-ColorOutput "Échec de la construction, nouvel essai..." "Warning"
            Start-Sleep -Seconds $RETRY_DELAY
        }

        Write-ColorOutput "Échec de la construction de l'image du bac à sable" "Error"
        return $false
    }
    finally {
        Pop-Location
    }
}

function New-SandboxDockerfile {
    param([string]$Path)

    if (-not (Test-Path $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }

    $dockerfileContent = @'
# Bac à sable de sécurité DeepAudit
FROM python:3.11-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl wget netcat-openbsd dnsutils iputils-ping ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -g 1000 sandbox \
    && useradd -u 1000 -g sandbox -m -s /bin/bash sandbox

RUN pip install --no-cache-dir \
    requests httpx aiohttp beautifulsoup4 lxml \
    pycryptodome paramiko pyjwt python-jose sqlparse

WORKDIR /workspace
RUN mkdir -p /workspace /tmp/sandbox \
    && chown -R sandbox:sandbox /workspace /tmp/sandbox

USER sandbox
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/sandbox
CMD ["/bin/bash"]
'@

    $dockerfilePath = Join-Path $Path "Dockerfile"
    Set-Content -Path $dockerfilePath -Value $dockerfileContent -Encoding UTF8
    Write-ColorOutput "Dockerfile du bac à sable créé" "Success"
}

# ============================================================
# Vérifie l'installation
# ============================================================

function Test-Installation {
    Write-ColorOutput "Vérification de l'installation" "Header"

    $tools = @(
        @{ Name = "semgrep";     Desc = "Analyse statique Semgrep" },
        @{ Name = "bandit";      Desc = "Sécurité Python Bandit" },
        @{ Name = "safety";      Desc = "Vulnérabilités des dépendances Safety" },
        @{ Name = "gitleaks";    Desc = "Détection de secrets Gitleaks" },
        @{ Name = "osv-scanner"; Desc = "Vulnérabilités OSV-Scanner" },
        @{ Name = "trufflehog";  Desc = "Secrets TruffleHog" },
        @{ Name = "npm";         Desc = "NPM Audit" },
        @{ Name = "docker";      Desc = "Docker" }
    )

    $installed = 0
    $total = $tools.Count

    Write-Host ""
    Write-Host ("{0,-18} {1,-12} {2,-30}" -f "Outil", "État", "Version")
    Write-Host ("─" * 60)

    foreach ($tool in $tools) {
        $name = $tool.Name

        if (Test-Command $name) {
            $version = ""
            try {
                switch ($name) {
                    "semgrep"     { $version = (semgrep --version 2>&1 | Select-Object -First 1) }
                    "bandit"      { $version = (bandit --version 2>&1 | Select-Object -First 1) }
                    "safety"      { $version = (safety --version 2>&1 | Select-Object -First 1) }
                    "gitleaks"    { $version = (gitleaks version 2>&1 | Select-Object -First 1) }
                    "osv-scanner" { $version = (osv-scanner --version 2>&1 | Select-Object -First 1) }
                    "trufflehog"  { $version = (trufflehog --version 2>&1 | Select-Object -First 1) }
                    "npm"         { $version = (npm --version 2>&1) }
                    "docker"      { $version = ((docker --version 2>&1) -split ' ')[2] }
                }
                $version = $version.ToString().Substring(0, [Math]::Min(28, $version.Length))
            }
            catch {
                $version = "installé"
            }

            Write-Host ("{0,-18} " -f $name) -NoNewline
            Write-Host ("{0,-12} " -f "installé") -ForegroundColor Green -NoNewline
            Write-Host $version
            $installed++
        }
        else {
            Write-Host ("{0,-18} " -f $name) -NoNewline
            Write-Host ("{0,-12} " -f "non installé") -ForegroundColor Yellow -NoNewline
            Write-Host "-"
        }
    }

    Write-Host ("─" * 60)
    Write-Host ""

    # Vérifie le bac à sable Docker
    if (Test-Command "docker") {
        $imageExists = docker image inspect deepaudit-sandbox:latest 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-ColorOutput "Image du bac à sable Docker : deepaudit-sandbox:latest ✓" "Success"
        }
        else {
            Write-ColorOutput "L'image du bac à sable Docker n'est pas construite" "Warning"
        }
    }

    Write-Host ""
    Write-ColorOutput "Bilan : $installed/$total outils disponibles" "Info"

    # Rappel sur le PATH
    if ($env:PATH -notlike "*$ToolsDir*") {
        Write-ColorOutput "Redémarrez le terminal pour appliquer le PATH" "Warning"
    }

    if ($installed -ge 5) {
        Write-ColorOutput "Les principaux outils de sécurité sont prêts !" "Success"
        return $true
    }
    else {
        Write-ColorOutput "Certains outils ne sont pas installés, des fonctions peuvent être limitées" "Warning"
        return $false
    }
}

# ============================================================
# Mise à jour de la configuration
# ============================================================

function Update-EnvConfig {
    Write-ColorOutput "Mise à jour de la configuration" "Header"

    $envFile = Join-Path $ProjectRoot "backend\.env"

    if (-not (Test-Path $envFile)) {
        Write-ColorOutput "Le fichier .env n'existe pas, configuration non mise à jour" "Warning"
        return
    }

    $envContent = Get-Content $envFile -Raw -ErrorAction SilentlyContinue

    if ($envContent -match "SANDBOX_IMAGE") {
        Write-ColorOutput "La configuration du bac à sable est déjà dans .env" "Info"
    }
    else {
        Write-ColorOutput "Ajout de la configuration du bac à sable dans .env..." "Info"

        $sandboxConfig = @"

# =============================================
# Configuration du bac à sable (ajoutée automatiquement)
# =============================================
SANDBOX_IMAGE=deepaudit-sandbox:latest
SANDBOX_MEMORY_LIMIT=512m
SANDBOX_CPU_LIMIT=1.0
SANDBOX_TIMEOUT=60
SANDBOX_NETWORK_MODE=none
"@

        Add-Content -Path $envFile -Value $sandboxConfig
        Write-ColorOutput "Configuration du bac à sable ajoutée dans .env" "Success"
    }
}

# ============================================================
# Afficher l'aide
# ============================================================

function Show-Help {
    Write-Host @"

╔═══════════════════════════════════════════════════════════════╗
║     Installation des outils de sécurité DeepAudit (Windows)   ║
╚═══════════════════════════════════════════════════════════════╝

Utilisation :
    .\setup_security_tools.ps1 [options]

Options :
    -InstallAll         Tout installer (recommandé)
    -PythonOnly         Installer seulement les outils Python (pip)
    -SystemOnly         Installer seulement les outils système (binaires)
    -DockerOnly         Construire seulement le bac à sable Docker
    -VerifyOnly         Vérifier seulement l'installation
    -IncludeOptional    Inclure les outils facultatifs (TruffleHog)
    -Verbose            Afficher les détails
    -Help               Afficher l'aide

Exemples :
    .\setup_security_tools.ps1                    # Installation interactive
    .\setup_security_tools.ps1 -InstallAll        # Tout installer automatiquement
    .\setup_security_tools.ps1 -InstallAll -IncludeOptional  # Tout, outils facultatifs compris
    .\setup_security_tools.ps1 -VerifyOnly        # Vérifier seulement l'état

"@
}

# ============================================================
# Affiche le menu
# ============================================================

function Show-Menu {
    Write-Host ""
    Write-Host "╔═══════════════════════════════════════════════════════════════╗" -ForegroundColor Blue
    Write-Host "║                                                               ║" -ForegroundColor Blue
    Write-Host "║     🔐 Installation des outils de sécurité DeepAudit (Windows)║" -ForegroundColor Blue
    Write-Host "║                                                               ║" -ForegroundColor Blue
    Write-Host "╚═══════════════════════════════════════════════════════════════╝" -ForegroundColor Blue
    Write-Host ""

    Write-Host "Choisissez les éléments à installer :"
    Write-Host "  1) Tout installer (recommandé)"
    Write-Host "  2) Outils Python seulement (pip)"
    Write-Host "  3) Outils système seulement (binaires)"
    Write-Host "  4) Utiliser un gestionnaire de paquets (Scoop/Winget)"
    Write-Host "  5) Bac à sable Docker seulement"
    Write-Host "  6) Vérifier seulement l'installation"
    Write-Host "  7) Quitter"
    Write-Host ""

    $choice = Read-Host "Votre choix [1-7]"
    return $choice
}

# ============================================================
# Fonction principale
# ============================================================

function Main {
    # Définit les variables globales
    $script:VerboseMode = $Verbose
    $script:InstallOptional = $IncludeOptional

    # Traite les paramètres de la ligne de commande
    if ($Help) {
        Show-Help
        return
    }

    if ($VerifyOnly) {
        Test-Installation
        return
    }

    if ($InstallAll) {
        Install-PythonTools
        Install-SystemTools
        Install-DockerSandbox
        Update-EnvConfig
        Test-Installation
        return
    }

    if ($PythonOnly) {
        Install-PythonTools
        Test-Installation
        return
    }

    if ($SystemOnly) {
        Install-SystemTools
        Test-Installation
        return
    }

    if ($DockerOnly) {
        Install-DockerSandbox
        Update-EnvConfig
        Test-Installation
        return
    }

    # Mode interactif
    $choice = Show-Menu

    switch ($choice) {
        "1" {
            Install-PythonTools
            Install-SystemTools
            Install-DockerSandbox
            Update-EnvConfig
            Test-Installation
        }
        "2" {
            Install-PythonTools
            Test-Installation
        }
        "3" {
            Install-SystemTools
            Test-Installation
        }
        "4" {
            Install-WithPackageManager
            Test-Installation
        }
        "5" {
            Install-DockerSandbox
            Update-EnvConfig
            Test-Installation
        }
        "6" {
            Test-Installation
        }
        "7" {
            Write-Host "Quitter"
            return
        }
        default {
            Write-ColorOutput "Option non valide" "Error"
            return
        }
    }

    Write-ColorOutput "Installation terminée" "Header"
    Write-Host ""
    Write-Host "Étapes suivantes :"
    Write-Host "  1. Redémarrez le terminal pour appliquer le PATH"
    Write-Host "  2. Démarrez le backend : cd backend && uvicorn app.main:app --reload"
    Write-Host "  3. Testez les outils dans un audit par agents"
    Write-Host ""
}

# Lance la fonction principale
Main
