@echo off
chcp 65001 >nul 2>&1
title Installation des outils de sécurité DeepAudit

echo.
echo ╔═══════════════════════════════════════════════════════════════╗
echo ║     Installation des outils de sécurité DeepAudit (Windows)   ║
echo ╚═══════════════════════════════════════════════════════════════╝
echo.

:: Vérifie PowerShell
where powershell >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [Erreur] PowerShell est introuvable !
    echo Installez Windows PowerShell 5.1 ou une version plus récente
    pause
    exit /b 1
)

:: Dossier du script
set SCRIPT_DIR=%~dp0
set PS_SCRIPT=%SCRIPT_DIR%setup_security_tools.ps1

:: Vérifie que le script PowerShell existe
if not exist "%PS_SCRIPT%" (
    echo [Erreur] Script PowerShell introuvable : %PS_SCRIPT%
    pause
    exit /b 1
)

:: Lance le script PowerShell
echo Lancement du script d'installation PowerShell...
echo.

powershell -ExecutionPolicy Bypass -File "%PS_SCRIPT%" %*

echo.
echo Appuyez sur une touche pour quitter...
pause >nul
