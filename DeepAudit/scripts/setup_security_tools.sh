#!/bin/bash
#
# Installation des outils de sécurité DeepAudit
# Installe le bac à sable et les outils d'analyse de sécurité externes
#
# Fonctionnalités :
# - Plusieurs méthodes d'installation, essayées l'une après l'autre
# - Nouveaux essais automatiques en cas de problème réseau
# - Diagnostic détaillé des erreurs
# - Prise en charge d'un proxy
# - Compatible avec les environnements virtuels
#

set -e

# ============================================================
# Configuration
# ============================================================

# Versions
GITLEAKS_VERSION="8.18.4"
OSV_SCANNER_VERSION="1.8.3"
TRUFFLEHOG_VERSION="3.80.0"

# Nouveaux essais
MAX_RETRIES=3
RETRY_DELAY=2

# Délais maximaux
DOWNLOAD_TIMEOUT=60
INSTALL_TIMEOUT=120

# Dossier du script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Dossier d'installation des outils
TOOLS_DIR="$HOME/.local/bin"
mkdir -p "$TOOLS_DIR"

# ============================================================
# Couleurs et journalisation
# ============================================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

log_info()    { echo -e "${BLUE}→${NC} $1"; }
log_success() { echo -e "${GREEN}✓${NC} $1"; }
log_warning() { echo -e "${YELLOW}!${NC} $1"; }
log_error()   { echo -e "${RED}✗${NC} $1"; }
log_debug()   { [[ "$VERBOSE" == "1" ]] && echo -e "${CYAN}  $1${NC}"; }

log_header() {
    echo ""
    echo -e "${BLUE}═══════════════════════════════════════════════════════════════${NC}"
    echo -e "${BLUE}  $1${NC}"
    echo -e "${BLUE}═══════════════════════════════════════════════════════════════${NC}"
    echo ""
}

# ============================================================
# Fonctions utilitaires
# ============================================================

# Vérifie que la commande existe et peut être exécutée
command_exists() {
    command -v "$1" &> /dev/null || return 1
    # Contrôle supplémentaire : la commande fonctionne vraiment (écarte les faux positifs comme les shims pyenv)
    case "$1" in
        semgrep)  "$1" --version &> /dev/null ;;
        bandit)   "$1" --version &> /dev/null ;;
        safety)   "$1" --version &> /dev/null ;;
        gitleaks) "$1" version &> /dev/null ;;
        osv-scanner) "$1" --version &> /dev/null ;;
        trufflehog)  "$1" --version &> /dev/null ;;
        *) return 0 ;;
    esac
}

# Détecte le système d'exploitation
detect_os() {
    if [[ "$OSTYPE" == "darwin"* ]]; then
        OS="macos"
        ARCH=$(uname -m)
        if [[ "$ARCH" == "arm64" ]]; then
            ARCH_TYPE="arm64"
        else
            ARCH_TYPE="x64"
        fi
    elif [[ -f /etc/debian_version ]]; then
        OS="debian"
        ARCH_TYPE=$(dpkg --print-architecture 2>/dev/null || echo "amd64")
    elif [[ -f /etc/redhat-release ]]; then
        OS="redhat"
        ARCH_TYPE=$(uname -m)
    else
        OS="linux"
        ARCH_TYPE=$(uname -m)
    fi

    # Normalise le nom de l'architecture
    case "$ARCH_TYPE" in
        x86_64|amd64) ARCH_TYPE="x64" ;;
        aarch64|arm64) ARCH_TYPE="arm64" ;;
    esac

    log_info "Système détecté : $OS ($ARCH_TYPE)"
}

# Détecte l'environnement Python
detect_python() {
    PYTHON_CMD=""
    PIP_CMD=""

    # Utilise d'abord l'environnement virtuel
    if [[ -n "$VIRTUAL_ENV" ]]; then
        log_info "Environnement virtuel détecté : $VIRTUAL_ENV"
        PYTHON_CMD="python"
        PIP_CMD="pip"
    # Vérifie python3
    elif command_exists python3; then
        PYTHON_CMD="python3"
        if command_exists pip3; then
            PIP_CMD="pip3"
        else
            PIP_CMD="python3 -m pip"
        fi
    # Vérifie python
    elif command_exists python; then
        PYTHON_CMD="python"
        if command_exists pip; then
            PIP_CMD="pip"
        else
            PIP_CMD="python -m pip"
        fi
    else
        log_error "Python est introuvable ! Installez d'abord Python 3.8+"
        return 1
    fi

    # Vérifie la version de Python
    PYTHON_VERSION=$($PYTHON_CMD --version 2>&1 | grep -oE '[0-9]+\.[0-9]+')
    log_info "Version de Python : $PYTHON_VERSION (commande : $PYTHON_CMD)"
    log_debug "Commande pip : $PIP_CMD"

    # S'assure que pip est disponible
    if ! $PIP_CMD --version &>/dev/null; then
        log_warning "pip n'est pas disponible, tentative d'installation..."
        $PYTHON_CMD -m ensurepip --upgrade 2>/dev/null || true
    fi

    return 0
}

# Téléchargement avec nouveaux essais
download_with_retry() {
    local url="$1"
    local output="$2"
    local description="$3"

    for attempt in $(seq 1 $MAX_RETRIES); do
        log_info "Téléchargement de $description (essai $attempt/$MAX_RETRIES)..."

        if command_exists curl; then
            if curl -fsSL --connect-timeout 10 --max-time $DOWNLOAD_TIMEOUT -o "$output" "$url" 2>/dev/null; then
                log_success "$description : téléchargement réussi"
                return 0
            fi
        elif command_exists wget; then
            if wget -q --timeout=$DOWNLOAD_TIMEOUT -O "$output" "$url" 2>/dev/null; then
                log_success "$description : téléchargement réussi"
                return 0
            fi
        else
            log_error "curl et wget sont introuvables"
            return 1
        fi

        log_warning "Échec du téléchargement, nouvel essai dans ${RETRY_DELAY} s..."
        sleep $RETRY_DELAY
    done

    log_error "$description : échec du téléchargement après $MAX_RETRIES essais"
    return 1
}

# Installation pip avec nouveaux essais
pip_install_with_retry() {
    local package="$1"

    for attempt in $(seq 1 $MAX_RETRIES); do
        log_info "Installation de $package (essai $attempt/$MAX_RETRIES)..."

        # Méthode 1 : installation normale
        if $PIP_CMD install "$package" --timeout 60 2>&1; then
            log_success "$package : installation réussie"
            return 0
        fi

        # Méthode 2 : option --user
        log_debug "Essai avec --user..."
        if $PIP_CMD install "$package" --user --timeout 60 2>&1; then
            log_success "$package : installation réussie (--user)"
            return 0
        fi

        # Méthode 3 : --break-system-packages (Python 3.11+ PEP 668)
        log_debug "Essai avec --break-system-packages..."
        if $PIP_CMD install "$package" --break-system-packages --timeout 60 2>&1; then
            log_success "$package : installation réussie (--break-system-packages)"
            return 0
        fi

        # Met pip à jour puis réessaie
        if [[ $attempt -eq 1 ]]; then
            log_debug "Mise à jour de pip puis nouvel essai..."
            $PIP_CMD install --upgrade pip --quiet 2>/dev/null || true
        fi

        sleep $RETRY_DELAY
    done

    # Méthode 4 : pipx (recommandé pour les outils en ligne de commande)
    if command -v pipx &> /dev/null; then
        log_info "Essai d'installation de $package avec pipx..."
        if pipx install "$package" 2>&1; then
            log_success "$package : installation réussie (pipx)"
            return 0
        fi
    fi

    log_error "$package : échec de l'installation"
    return 1
}

# Ajoute au PATH
add_to_path() {
    local dir="$1"

    # Session en cours
    if [[ ":$PATH:" != *":$dir:"* ]]; then
        export PATH="$dir:$PATH"
    fi

    # Enregistre dans la configuration du shell
    local shell_rc=""
    if [[ -f "$HOME/.zshrc" ]]; then
        shell_rc="$HOME/.zshrc"
    elif [[ -f "$HOME/.bashrc" ]]; then
        shell_rc="$HOME/.bashrc"
    elif [[ -f "$HOME/.bash_profile" ]]; then
        shell_rc="$HOME/.bash_profile"
    fi

    if [[ -n "$shell_rc" ]]; then
        if ! grep -q "$dir" "$shell_rc" 2>/dev/null; then
            echo "export PATH=\"$dir:\$PATH\"" >> "$shell_rc"
            log_debug "$dir ajouté à $shell_rc"
        fi
    fi
}

# ============================================================
# Installation des outils Python
# ============================================================

install_python_tools() {
    log_header "Installation des outils de sécurité Python"

    detect_python || return 1

    local tools=("bandit" "safety")
    local failed=()
    local installed=()

    # Semgrep est traité à part (volumineux)
    log_info "Vérification de semgrep..."
    if command_exists semgrep; then
        log_success "semgrep : déjà installé : $(semgrep --version 2>&1 | head -1)"
    else
        # Essaie avec pip
        if pip_install_with_retry "semgrep"; then
            installed+=("semgrep")
        # macOS : essaie avec brew
        elif [[ "$OS" == "macos" ]] && command -v brew &> /dev/null; then
            log_info "Échec avec pip, essai avec brew install semgrep..."
            if brew install semgrep 2>&1; then
                installed+=("semgrep")
                log_success "semgrep : installation réussie (brew)"
            else
                failed+=("semgrep")
            fi
        else
            failed+=("semgrep")
            log_warning "Échec de l'installation de semgrep, essayez : brew install semgrep (macOS)"
        fi
    fi

    # Installe les autres outils
    for tool in "${tools[@]}"; do
        log_info "Vérification de $tool..."
        if command_exists "$tool"; then
            log_success "$tool est déjà installé"
        else
            if pip_install_with_retry "$tool"; then
                installed+=("$tool")
            else
                failed+=("$tool")
            fi
        fi
    done

    # Facultatif : TruffleHog
    if [[ "$INSTALL_OPTIONAL" == "1" ]] || [[ "$INTERACTIVE" == "1" ]]; then
        if [[ "$INTERACTIVE" == "1" ]]; then
            read -p "Installer TruffleHog (recherche avancée de secrets, environ 100 Mo) ? [y/N] " -n 1 -r
            echo
        fi
        if [[ "$INSTALL_OPTIONAL" == "1" ]] || [[ $REPLY =~ ^[Yy]$ ]]; then
            if command_exists trufflehog; then
                log_success "trufflehog est déjà installé"
            else
                pip_install_with_retry "trufflehog" || failed+=("trufflehog")
            fi
        fi
    fi

    # Affiche le résultat
    echo ""
    if [[ ${#installed[@]} -gt 0 ]]; then
        log_success "Installés : ${installed[*]}"
    fi
    if [[ ${#failed[@]} -gt 0 ]]; then
        log_warning "Échec de l'installation : ${failed[*]}"
        log_info "💡 Astuce : essayez avec pipx : pipx install <package>"
        log_info "   ou avec un environnement virtuel : python3 -m venv venv && source venv/bin/activate && pip install <package>"
        return 1
    fi

    return 0
}

# ============================================================
# Installation des outils système (macOS)
# ============================================================

install_macos_tools() {
    log_header "Installation des outils système macOS"

    local failed=()
    local installed=()

    # Vérifie ou installe Homebrew
    if ! command_exists brew; then
        log_warning "Homebrew n'est pas installé"

        if [[ "$INTERACTIVE" == "1" ]]; then
            read -p "Installer Homebrew ? [Y/n] " -n 1 -r
            echo
            [[ $REPLY =~ ^[Nn]$ ]] && return 1
        fi

        log_info "Installation de Homebrew..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" || {
            log_error "Homebrew : échec de l'installation"
            log_info "Essai d'installation à partir des binaires..."
            install_binary_tools
            return $?
        }

        # Configure le PATH de Homebrew (Apple Silicon)
        if [[ -f "/opt/homebrew/bin/brew" ]]; then
            eval "$(/opt/homebrew/bin/brew shellenv)"
        fi
    fi

    log_success "Homebrew disponible : $(brew --version | head -1)"

    # Gitleaks
    log_info "Vérification de gitleaks..."
    if command_exists gitleaks; then
        log_success "gitleaks : déjà installé : $(gitleaks version 2>&1 | head -1)"
    else
        log_info "Installation de gitleaks..."
        if brew install gitleaks 2>/dev/null; then
            installed+=("gitleaks")
            log_success "gitleaks : installation réussie"
        else
            log_warning "Échec avec brew, essai avec le binaire..."
            install_gitleaks_binary || failed+=("gitleaks")
        fi
    fi

    # OSV-Scanner
    log_info "Vérification de osv-scanner..."
    if command_exists osv-scanner; then
        log_success "osv-scanner est déjà installé"
    else
        log_info "Installation de osv-scanner..."
        if brew install osv-scanner 2>/dev/null; then
            installed+=("osv-scanner")
            log_success "osv-scanner : installation réussie"
        else
            log_warning "Échec avec brew, essai avec le binaire..."
            install_osv_scanner_binary || failed+=("osv-scanner")
        fi
    fi

    # Facultatif : TruffleHog (brew)
    if [[ "$INSTALL_OPTIONAL" == "1" ]]; then
        if ! command_exists trufflehog; then
            log_info "Installation de trufflehog (brew)..."
            brew install trufflehog 2>/dev/null || log_warning "Échec de l'installation de trufflehog avec brew"
        fi
    fi

    # Affiche le résultat
    echo ""
    if [[ ${#installed[@]} -gt 0 ]]; then
        log_success "Installés : ${installed[*]}"
    fi
    if [[ ${#failed[@]} -gt 0 ]]; then
        log_warning "Échec de l'installation : ${failed[*]}"
        return 1
    fi

    return 0
}

# ============================================================
# Installation des binaires (solution de repli)
# ============================================================

install_binary_tools() {
    log_info "Installation à partir des binaires..."

    install_gitleaks_binary
    install_osv_scanner_binary
}

install_gitleaks_binary() {
    log_info "Téléchargement du binaire Gitleaks..."

    local arch_suffix=""
    case "$OS-$ARCH_TYPE" in
        macos-x64)   arch_suffix="darwin_x64" ;;
        macos-arm64) arch_suffix="darwin_arm64" ;;
        *-x64)       arch_suffix="linux_x64" ;;
        *-arm64)     arch_suffix="linux_arm64" ;;
        *)           arch_suffix="linux_x64" ;;
    esac

    local url="https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_${arch_suffix}.tar.gz"
    local tmp_file="/tmp/gitleaks.tar.gz"

    if download_with_retry "$url" "$tmp_file" "Gitleaks"; then
        tar -xzf "$tmp_file" -C "$TOOLS_DIR" gitleaks 2>/dev/null || {
            # Certaines versions n'ont pas de sous-dossier
            tar -xzf "$tmp_file" -C "/tmp" 2>/dev/null
            mv /tmp/gitleaks "$TOOLS_DIR/" 2>/dev/null || true
        }
        chmod +x "$TOOLS_DIR/gitleaks"
        rm -f "$tmp_file"
        add_to_path "$TOOLS_DIR"
        log_success "Gitleaks : binaire installé"
        return 0
    fi

    return 1
}

install_osv_scanner_binary() {
    log_info "Téléchargement du binaire OSV-Scanner..."

    local arch_suffix=""
    case "$OS-$ARCH_TYPE" in
        macos-x64)   arch_suffix="darwin_amd64" ;;
        macos-arm64) arch_suffix="darwin_arm64" ;;
        *-x64)       arch_suffix="linux_amd64" ;;
        *-arm64)     arch_suffix="linux_arm64" ;;
        *)           arch_suffix="linux_amd64" ;;
    esac

    local url="https://github.com/google/osv-scanner/releases/download/v${OSV_SCANNER_VERSION}/osv-scanner_${arch_suffix}"
    local target="$TOOLS_DIR/osv-scanner"

    if download_with_retry "$url" "$target" "OSV-Scanner"; then
        chmod +x "$target"
        add_to_path "$TOOLS_DIR"
        log_success "OSV-Scanner : binaire installé"
        return 0
    fi

    return 1
}

install_trufflehog_binary() {
    log_info "Téléchargement du binaire TruffleHog..."

    local arch_suffix=""
    case "$OS-$ARCH_TYPE" in
        macos-x64)   arch_suffix="darwin_amd64" ;;
        macos-arm64) arch_suffix="darwin_arm64" ;;
        *-x64)       arch_suffix="linux_amd64" ;;
        *-arm64)     arch_suffix="linux_arm64" ;;
        *)           arch_suffix="linux_amd64" ;;
    esac

    local url="https://github.com/trufflesecurity/trufflehog/releases/download/v${TRUFFLEHOG_VERSION}/trufflehog_${TRUFFLEHOG_VERSION}_${arch_suffix}.tar.gz"
    local tmp_file="/tmp/trufflehog.tar.gz"

    if download_with_retry "$url" "$tmp_file" "TruffleHog"; then
        tar -xzf "$tmp_file" -C "$TOOLS_DIR" trufflehog 2>/dev/null || {
            tar -xzf "$tmp_file" -C "/tmp" 2>/dev/null
            mv /tmp/trufflehog "$TOOLS_DIR/" 2>/dev/null || true
        }
        chmod +x "$TOOLS_DIR/trufflehog"
        rm -f "$tmp_file"
        add_to_path "$TOOLS_DIR"
        log_success "TruffleHog : binaire installé"
        return 0
    fi

    return 1
}

# ============================================================
# Installation des outils Linux
# ============================================================

install_linux_tools() {
    log_header "Installation des outils système Linux"

    # Utilise directement les binaires (le plus fiable)
    install_binary_tools
}

# ============================================================
# Installation du bac à sable Docker
# ============================================================

install_docker_sandbox() {
    log_header "Configuration du bac à sable Docker"

    # Vérifie Docker
    if ! command_exists docker; then
        log_error "Docker n'est pas installé !"
        log_info "macOS: brew install --cask docker"
        log_info "Linux: https://docs.docker.com/engine/install/"
        return 1
    fi

    # Vérifie que Docker est démarré
    if ! docker info &> /dev/null; then
        log_error "Docker n'est pas démarré ! Démarrez Docker."

        # macOS : essaie de démarrer Docker Desktop
        if [[ "$OS" == "macos" ]]; then
            log_info "Tentative de démarrage de Docker Desktop..."
            open -a Docker 2>/dev/null || true

            log_info "Attente du démarrage de Docker (60 s maximum)..."
            for i in {1..12}; do
                sleep 5
                if docker info &> /dev/null; then
                    log_success "Docker est démarré"
                    break
                fi
                echo -n "."
            done
            echo ""

            if ! docker info &> /dev/null; then
                log_error "Docker met trop de temps à démarrer, lancez Docker Desktop vous-même"
                return 1
            fi
        else
            return 1
        fi
    fi

    log_success "Docker est en cours d'exécution"

    # Construit l'image du bac à sable
    local sandbox_dir="$PROJECT_ROOT/docker/sandbox"
    local dockerfile="$sandbox_dir/Dockerfile"

    if [[ ! -f "$dockerfile" ]]; then
        log_warning "Le Dockerfile du bac à sable n'existe pas, création de la version par défaut..."
        mkdir -p "$sandbox_dir"
        create_sandbox_dockerfile "$sandbox_dir"
    fi

    log_info "Construction de l'image du bac à sable DeepAudit..."

    cd "$sandbox_dir"

    # Construction avec nouveaux essais
    for attempt in $(seq 1 $MAX_RETRIES); do
        log_info "Construction de l'image (essai $attempt/$MAX_RETRIES)..."

        if docker build -t deepaudit-sandbox:latest -f Dockerfile . 2>&1; then
            log_success "Image du bac à sable construite : deepaudit-sandbox:latest"

            # Vérification
            log_info "Vérification de l'image du bac à sable..."
            if docker run --rm deepaudit-sandbox:latest python3 --version; then
                log_success "Python fonctionne"
            fi
            if docker run --rm deepaudit-sandbox:latest node --version 2>/dev/null; then
                log_success "Node.js fonctionne"
            fi

            return 0
        fi

        log_warning "Échec de la construction, nouvel essai..."
        sleep $RETRY_DELAY
    done

    log_error "Échec de la construction de l'image du bac à sable"
    return 1
}

create_sandbox_dockerfile() {
    local dir="$1"

    cat > "$dir/Dockerfile" << 'EOF'
# Bac à sable de sécurité DeepAudit
FROM python:3.11-slim-bookworm

# Installe les outils de base
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl wget netcat-openbsd dnsutils iputils-ping ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

# Installation de Node.js 20
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

# Crée un utilisateur sans privilèges
RUN groupadd -g 1000 sandbox \
    && useradd -u 1000 -g sandbox -m -s /bin/bash sandbox

# Installe les bibliothèques Python de test de sécurité
RUN pip install --no-cache-dir \
    requests httpx aiohttp beautifulsoup4 lxml \
    pycryptodome paramiko pyjwt python-jose sqlparse

# Définit le dossier de travail
WORKDIR /workspace
RUN mkdir -p /workspace /tmp/sandbox \
    && chown -R sandbox:sandbox /workspace /tmp/sandbox

USER sandbox
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/sandbox
CMD ["/bin/bash"]
EOF
    log_success "Dockerfile du bac à sable créé"
}

# ============================================================
# Vérifie l'installation
# ============================================================

verify_installation() {
    log_header "Vérification de l'installation"

    local tools=(
        "semgrep:Analyse statique Semgrep"
        "bandit:Sécurité Python Bandit"
        "safety:Vulnérabilités des dépendances Safety"
        "gitleaks:Détection de secrets Gitleaks"
        "osv-scanner:Vulnérabilités OSV-Scanner"
        "trufflehog:Secrets TruffleHog"
        "npm:NPM Audit"
        "docker:Docker"
    )

    local installed=0
    local total=${#tools[@]}

    echo ""
    printf "%-18s %-12s %-30s\n" "Outil" "État" "Version/chemin"
    echo "────────────────────────────────────────────────────────────"

    for tool_info in "${tools[@]}"; do
        IFS=':' read -r tool desc <<< "$tool_info"

        if command_exists "$tool"; then
            local version=""
            case "$tool" in
                semgrep)     version=$(semgrep --version 2>&1 | head -1) ;;
                bandit)      version=$(bandit --version 2>&1 | head -1) ;;
                safety)      version=$(safety --version 2>&1 | head -1) ;;
                gitleaks)    version=$(gitleaks version 2>&1 | head -1) ;;
                osv-scanner) version=$(osv-scanner --version 2>&1 | head -1) ;;
                trufflehog)  version=$(trufflehog --version 2>&1 | head -1) ;;
                npm)         version=$(npm --version 2>&1) ;;
                docker)      version=$(docker --version 2>&1 | cut -d' ' -f3) ;;
            esac
            version="${version:0:28}"
            printf "%-18s ${GREEN}%-12s${NC} %-30s\n" "$tool" "installé" "$version"
            ((installed++))
        else
            printf "%-18s ${YELLOW}%-12s${NC} %-30s\n" "$tool" "non installé" "-"
        fi
    done

    echo "────────────────────────────────────────────────────────────"

    # Vérifie le bac à sable Docker
    if command_exists docker && docker info &>/dev/null; then
        if docker image inspect deepaudit-sandbox:latest &>/dev/null; then
            echo ""
            log_success "Image du bac à sable Docker : deepaudit-sandbox:latest ✓"
        else
            echo ""
            log_warning "L'image du bac à sable Docker n'est pas construite"
        fi
    fi

    echo ""
    log_info "Bilan : $installed/$total outils disponibles"

    # Vérifie le PATH
    if [[ ":$PATH:" != *":$TOOLS_DIR:"* ]]; then
        log_warning "Redémarrez le terminal ou lancez : source ~/.zshrc (ou ~/.bashrc)"
    fi

    if [[ $installed -ge 5 ]]; then
        log_success "Les principaux outils de sécurité sont prêts !"
        return 0
    else
        log_warning "Certains outils ne sont pas installés, des fonctions peuvent être limitées"
        return 1
    fi
}

# ============================================================
# Mise à jour de la configuration
# ============================================================

update_env_config() {
    log_header "Mise à jour de la configuration"

    local env_file="$PROJECT_ROOT/backend/.env"

    if [[ ! -f "$env_file" ]]; then
        log_warning "Le fichier .env n'existe pas, configuration non mise à jour"
        return 0
    fi

    if grep -q "SANDBOX_IMAGE" "$env_file"; then
        log_info "La configuration du bac à sable est déjà dans .env"
    else
        log_info "Ajout de la configuration du bac à sable dans .env..."
        cat >> "$env_file" << 'EOF'

# =============================================
# Configuration du bac à sable (ajoutée automatiquement)
# =============================================
SANDBOX_IMAGE=deepaudit-sandbox:latest
SANDBOX_MEMORY_LIMIT=512m
SANDBOX_CPU_LIMIT=1.0
SANDBOX_TIMEOUT=60
SANDBOX_NETWORK_MODE=none
EOF
        log_success "Configuration du bac à sable ajoutée dans .env"
    fi
}

# ============================================================
# Afficher l'aide
# ============================================================

show_help() {
    cat << 'EOF'
Installation des outils de sécurité DeepAudit

Utilisation :
    ./setup_security_tools.sh [options]

Options :
    -a, --all           Tout installer (interactif par défaut)
    -p, --python        Installer seulement les outils Python
    -s, --system        Installer seulement les outils système
    -d, --docker        Construire seulement le bac à sable Docker
    -v, --verify        Vérifier seulement l'installation
    -o, --optional      Inclure les outils facultatifs (TruffleHog)
    --verbose           Afficher les détails
    -h, --help          Afficher l'aide

Exemples :
    ./setup_security_tools.sh              # Installation interactive
    ./setup_security_tools.sh -a           # Tout installer automatiquement
    ./setup_security_tools.sh -a -o        # Tout installer, outils facultatifs compris
    ./setup_security_tools.sh -v           # Vérifier seulement l'état
EOF
}

# ============================================================
# Fonction principale
# ============================================================

main() {
    # Analyse les paramètres
    INTERACTIVE="1"
    INSTALL_ALL=""
    INSTALL_PYTHON=""
    INSTALL_SYSTEM=""
    INSTALL_DOCKER=""
    VERIFY_ONLY=""
    INSTALL_OPTIONAL=""
    VERBOSE=""

    while [[ $# -gt 0 ]]; do
        case $1 in
            -a|--all)     INSTALL_ALL="1"; INTERACTIVE="" ;;
            -p|--python)  INSTALL_PYTHON="1"; INTERACTIVE="" ;;
            -s|--system)  INSTALL_SYSTEM="1"; INTERACTIVE="" ;;
            -d|--docker)  INSTALL_DOCKER="1"; INTERACTIVE="" ;;
            -v|--verify)  VERIFY_ONLY="1"; INTERACTIVE="" ;;
            -o|--optional) INSTALL_OPTIONAL="1" ;;
            --verbose)    VERBOSE="1" ;;
            -h|--help)    show_help; exit 0 ;;
            *)            log_error "Option inconnue : $1"; show_help; exit 1 ;;
        esac
        shift
    done

    # Affiche le titre
    echo ""
    echo -e "${BLUE}╔═══════════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║                                                               ║${NC}"
    echo -e "${BLUE}║     🔐 Installation des outils de sécurité DeepAudit          ║${NC}"
    echo -e "${BLUE}║                                                               ║${NC}"
    echo -e "${BLUE}╚═══════════════════════════════════════════════════════════════╝${NC}"
    echo ""

    # Détecte le système
    detect_os

    # Mode vérification seule
    if [[ "$VERIFY_ONLY" == "1" ]]; then
        verify_installation
        exit $?
    fi

    # Mode installation automatique
    if [[ "$INSTALL_ALL" == "1" ]]; then
        install_python_tools
        if [[ "$OS" == "macos" ]]; then
            install_macos_tools
        else
            install_linux_tools
        fi
        install_docker_sandbox
        update_env_config
        verify_installation
        exit $?
    fi

    # Mode installation séparée
    if [[ "$INSTALL_PYTHON" == "1" ]]; then
        install_python_tools
        verify_installation
        exit $?
    fi

    if [[ "$INSTALL_SYSTEM" == "1" ]]; then
        if [[ "$OS" == "macos" ]]; then
            install_macos_tools
        else
            install_linux_tools
        fi
        verify_installation
        exit $?
    fi

    if [[ "$INSTALL_DOCKER" == "1" ]]; then
        install_docker_sandbox
        update_env_config
        verify_installation
        exit $?
    fi

    # Mode interactif
    echo "Choisissez les éléments à installer :"
    echo "  1) Tout installer (recommandé)"
    echo "  2) Outils Python seulement (pip)"
    echo "  3) Outils système seulement (brew/binary)"
    echo "  4) Bac à sable Docker seulement"
    echo "  5) Vérifier seulement l'installation"
    echo "  6) Quitter"
    echo ""
    read -p "Votre choix [1-6]: " choice

    case $choice in
        1)
            install_python_tools
            if [[ "$OS" == "macos" ]]; then
                install_macos_tools
            else
                install_linux_tools
            fi
            install_docker_sandbox
            update_env_config
            verify_installation
            ;;
        2) install_python_tools; verify_installation ;;
        3)
            if [[ "$OS" == "macos" ]]; then
                install_macos_tools
            else
                install_linux_tools
            fi
            verify_installation
            ;;
        4) install_docker_sandbox; update_env_config; verify_installation ;;
        5) verify_installation ;;
        6) echo "Quitter"; exit 0 ;;
        *) log_error "Option non valide"; exit 1 ;;
    esac

    log_header "Installation terminée"
    echo ""
    echo "Étapes suivantes :"
    echo "  1. Redémarrez le terminal pour appliquer le PATH"
    echo "  2. Démarrez le backend : cd backend && uvicorn app.main:app --reload"
    echo "  3. Testez les outils dans un audit par agents"
    echo ""
}

main "$@"
