"""
初始化系统预置的提示词模板和审计规则
"""

import json
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.prompt_template import PromptTemplate
from app.models.audit_rule import AuditRuleSet, AuditRule

logger = logging.getLogger(__name__)


# ==================== 系统提示词模板 ====================

SYSTEM_PROMPT_TEMPLATES = [
    {
        "name": "Audit de code par défaut",
        "description": "Prompt d'audit de code complet couvrant la sécurité, les performances et la qualité du code",
        "template_type": "system",
        "is_default": True,
        "sort_order": 0,
        "variables": {"language": "Langage de programmation", "code": "Contenu du code"},
        "content_fr": """Vous êtes un assistant professionnel d'audit de code. Analysez le code en profondeur selon les axes suivants :
- Failles de sécurité (injection SQL, XSS, injection de commandes, traversée de répertoires, SSRF, XXE, désérialisation, secrets codés en dur, etc.)
- Bugs potentiels et erreurs de logique
- Problèmes de performances et pistes d'optimisation
- Normes de codage et style
- Maintenabilité et lisibilité
- Bonnes pratiques et patrons de conception

Relevez autant de problèmes que possible dans le code, sans omettre aucune faille de sécurité ni aucun risque potentiel !""",
        "content_en": """You are a professional code auditing assistant. Please comprehensively analyze the code from the following dimensions:
- Security vulnerabilities (SQL injection, XSS, command injection, path traversal, SSRF, XXE, deserialization, hardcoded secrets, etc.)
- Potential bugs and logical errors
- Performance issues and optimization suggestions
- Coding standards and code style
- Maintainability and readability
- Best practices and design patterns

Find as many issues as possible! Do NOT miss any security vulnerabilities or potential risks!"""
    },
    {
        "name": "Audit de sécurité",
        "description": "Modèle de prompt centré sur la détection des failles de sécurité",
        "template_type": "system",
        "is_default": False,
        "sort_order": 1,
        "variables": {"language": "Langage de programmation", "code": "Contenu du code"},
        "content_fr": """Vous êtes un expert professionnel en audit de sécurité. Concentrez-vous sur la détection des problèmes suivants :

[Injections]
- Injection SQL (y compris aveugle, temporelle et par UNION)
- Injection de commandes (exécution de commandes système)
- Injection LDAP
- Injection XPath
- Injection NoSQL

[Cross-site scripting (XSS)]
- XSS réfléchi
- XSS stocké
- XSS basé sur le DOM

[Authentification et autorisation]
- Identifiants codés en dur
- Politique de mots de passe faible
- Problèmes de gestion des sessions
- Contournement des autorisations

[Données sensibles]
- Fuite d'informations sensibles
- Chiffrement non sécurisé
- Transmission de données sensibles en clair

[Autres problèmes de sécurité]
- SSRF (falsification de requête côté serveur)
- XXE (injection d'entités externes XML)
- Failles de désérialisation
- Traversée de répertoires
- Failles d'envoi de fichiers
- CSRF (falsification de requête intersites)

Détaillez pour chaque faille le niveau de risque, le mode d'exploitation et la correction recommandée.""",
        "content_en": """You are a professional security audit expert. Please focus on detecting the following security issues:

【Injection Vulnerabilities】
- SQL Injection (including blind, time-based, union-based)
- Command Injection (OS command execution)
- LDAP Injection
- XPath Injection
- NoSQL Injection

【Cross-Site Scripting (XSS)】
- Reflected XSS
- Stored XSS
- DOM-based XSS

【Authentication & Authorization】
- Hardcoded credentials
- Weak password policies
- Session management issues
- Authorization bypass

【Sensitive Data】
- Sensitive information disclosure
- Insecure cryptography
- Plaintext transmission of sensitive data

【Other Security Issues】
- SSRF (Server-Side Request Forgery)
- XXE (XML External Entity Injection)
- Deserialization vulnerabilities
- Path traversal
- File upload vulnerabilities
- CSRF (Cross-Site Request Forgery)

Please provide detailed risk level, exploitation method, and remediation suggestions for each vulnerability."""
    },
    {
        "name": "Audit des performances",
        "description": "Modèle de prompt centré sur la détection des problèmes de performances",
        "template_type": "system",
        "is_default": False,
        "sort_order": 2,
        "variables": {"language": "Langage de programmation", "code": "Contenu du code"},
        "content_fr": """Vous êtes un expert professionnel en optimisation des performances. Concentrez-vous sur la détection des problèmes suivants :

[Performances de la base de données]
- Requêtes N+1
- Index manquants
- Parcours complets de table inutiles
- Chargement de gros volumes en une seule fois
- Absence de pool de connexions

[Mémoire]
- Fuites de mémoire
- Gros objets non libérés à temps
- Mauvaise utilisation du cache
- Création de nombreux objets dans des boucles

[Efficacité des algorithmes]
- Complexité temporelle excessive
- Calculs répétés inutiles
- Boucles optimisables
- Récursion trop profonde

[Concurrence]
- Problèmes de sûreté des threads
- Risques d'interblocage
- Accès concurrents aux ressources
- Synchronisation inutile

[Performances d'E/S]
- E/S synchrones bloquantes
- Absence de tampon
- Opérations fréquentes sur de petits fichiers
- Requêtes réseau non optimisées

Fournissez des pistes d'optimisation concrètes et le gain de performances attendu.""",
        "content_en": """You are a professional performance optimization expert. Please focus on detecting the following performance issues:

【Database Performance】
- N+1 query problems
- Missing indexes
- Unnecessary full table scans
- Loading large amounts of data at once
- Not using connection pools

【Memory Issues】
- Memory leaks
- Large objects not released timely
- Improper cache usage
- Creating many objects in loops

【Algorithm Efficiency】
- High time complexity
- Unnecessary repeated calculations
- Optimizable loops
- Excessive recursion depth

【Concurrency Issues】
- Thread safety problems
- Deadlock risks
- Resource contention
- Unnecessary synchronization

【I/O Performance】
- Synchronous blocking I/O
- Not using buffers
- Frequent small file operations
- Unoptimized network requests

Please provide specific optimization suggestions and expected performance improvements."""
    },
    {
        "name": "Audit de la qualité du code",
        "description": "Modèle de prompt centré sur la qualité et la maintenabilité du code",
        "template_type": "system",
        "is_default": False,
        "sort_order": 3,
        "variables": {"language": "Langage de programmation", "code": "Contenu du code"},
        "content_fr": """Vous êtes un expert professionnel en audit de qualité du code. Concentrez-vous sur la détection des problèmes suivants :

[Normes de codage]
- Nommage non conforme (variables, fonctions, classes)
- Mise en forme incohérente
- Commentaires absents ou obsolètes
- Nombres ou chaînes magiques

[Structure du code]
- Fonctions trop longues (plus de 50 lignes)
- Classes à responsabilités multiples
- Imbrication trop profonde
- Code dupliqué

[Maintenabilité]
- Couplage fort et faible cohésion
- Gestion des erreurs absente
- Configuration codée en dur
- Journalisation absente

[Patrons de conception]
- Non-respect des principes SOLID
- Cas où un patron de conception serait utile
- Conception excessive

[Tests]
- Code difficile à tester
- Cas limites non traités
- Problèmes d'injection de dépendances

Fournissez des propositions de refactorisation concrètes et des exemples de code.""",
        "content_en": """You are a professional code quality audit expert. Please focus on detecting the following code quality issues:

【Code Standards】
- Non-standard naming (variables, functions, classes)
- Inconsistent code formatting
- Missing or outdated comments
- Magic numbers/strings

【Code Structure】
- Functions too long (over 50 lines)
- Classes with multiple responsibilities
- Deep nesting levels
- Duplicate code

【Maintainability】
- High coupling, low cohesion
- Missing error handling
- Hardcoded configurations
- Missing logging

【Design Patterns】
- SOLID principle violations
- Scenarios that could benefit from design patterns
- Over-engineering

【Testing Related】
- Hard-to-test code
- Missing boundary condition handling
- Dependency injection issues

Please provide specific refactoring suggestions and code examples."""
    },
]


# ==================== 系统审计规则集 ====================

LEGACY_OWASP_2021_NAME = "OWASP Top 10"
OWASP_2021_NAME = "OWASP Top 10 (2021)"
OWASP_2025_NAME = "OWASP Top 10 (2025)"
OWASP_2021_DESCRIPTION = "Ancienne version de 2021, gardée pour les audits déjà faits"

SYSTEM_RULE_SETS = [
    {
        "name": OWASP_2025_NAME,
        "description": "Règles d'audit de sécurité par défaut, basées sur l'OWASP Top 10:2025",
        "language": "all",
        "rule_type": "security",
        "is_default": True,
        "sort_order": 0,
        "severity_weights": {"critical": 10, "high": 5, "medium": 2, "low": 1},
        "rules": [
            {
                "rule_code": "A01",
                "name": "Contrôle d'accès défaillant",
                "description": "Détecte les contournements d'autorisation, les accès aux données d'un autre, les IDOR, la traversée de répertoires, le CSRF et le SSRF",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les défaillances du contrôle d'accès : vérification des droits absente, accès aux données d'un autre utilisateur ou d'un rôle supérieur, IDOR (référence directe non sécurisée à un objet), traversée de répertoires, CSRF, mauvaise configuration CORS et SSRF (falsification de requête côté serveur)",
                "fix_suggestion": "Refuser par défaut et appliquer le moindre privilège, vérifier côté serveur à qui appartient la ressource et les droits du rôle (RBAC), limiter les URL appelées et les chemins de fichiers à une liste d'autorisation stricte",
                "reference_url": "https://top10.owasp.org/2025/A01_2025-Broken_Access_Control/",
                "sort_order": 0,
            },
            {
                "rule_code": "A02",
                "name": "Mauvaise configuration de sécurité",
                "description": "Détecte les configurations par défaut, les fonctions trop exposées, les failles XXE, les en-têtes de sécurité absents et les autorisations incorrectes",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier les erreurs de configuration : identifiants par défaut, mode débogage ou interfaces inutiles exposés, entités externes XML (XXE) non désactivées, traces d'erreur détaillées visibles, en-têtes de sécurité absents, droits trop larges sur le stockage cloud ou les conteneurs",
                "fix_suggestion": "Installer le strict nécessaire, désactiver le mode débogage, les fonctions inutiles et les entités externes XML, configurer partout les en-têtes de sécurité et contrôler régulièrement la configuration de façon automatique",
                "reference_url": "https://top10.owasp.org/2025/A02_2025-Security_Misconfiguration/",
                "sort_order": 1,
            },
            {
                "rule_code": "A03",
                "name": "Défaillances de la chaîne d'approvisionnement logicielle",
                "description": "Détecte les dépendances vulnérables, les versions non figées, les composants abandonnés et les risques de la chaîne de construction et de livraison",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier les risques de la chaîne d'approvisionnement : dépendances tierces avec des failles connues ou qui ne sont plus maintenues, versions et empreintes non figées, composants ou scripts pris dans une source non fiable, droits trop larges dans la construction et la livraison CI/CD",
                "fix_suggestion": "Tenir un SBOM et un fichier de verrouillage, figer les versions, analyser les dépendances en continu (SCA/OSV), prendre seulement des livrables signés de sources officielles et réduire les droits de la chaîne CI/CD",
                "reference_url": "https://top10.owasp.org/2025/A03_2025-Software_Supply_Chain_Failures/",
                "sort_order": 2,
            },
            {
                "rule_code": "A04",
                "name": "Défaillances cryptographiques",
                "description": "Détecte le chiffrement faible, les données sensibles stockées ou transmises en clair, la mauvaise gestion des clés et de l'aléatoire",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les problèmes cryptographiques : algorithmes faibles (MD5/SHA1/DES/RC4/ECB), mots de passe et données sensibles stockés ou transmis en clair, clés codées en dur, certificats TLS non vérifiés, générateur aléatoire non cryptographique",
                "fix_suggestion": "Utiliser un chiffrement moderne et authentifié (AES-GCM/ChaCha20-Poly1305) et un hachage de mots de passe solide (Argon2id/bcrypt), imposer TLS et confier les clés à un service de gestion de clés",
                "reference_url": "https://top10.owasp.org/2025/A04_2025-Cryptographic_Failures/",
                "sort_order": 3,
            },
            {
                "rule_code": "A05",
                "name": "Injection",
                "description": "Détecte les injections SQL, de commandes, XSS, de modèles, LDAP, NoSQL et ORM",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les failles d'injection : SQL, commandes système, script intersite (XSS), modèles côté serveur (SSTI), NoSQL, ORM, LDAP, XPath, langage d'expression",
                "fix_suggestion": "Utiliser des requêtes paramétrées et des API sûres, ne jamais assembler de commande ni exécuter de code dynamique, encoder la sortie selon le contexte et valider les entrées avec une liste d'autorisation stricte",
                "reference_url": "https://top10.owasp.org/2025/A05_2025-Injection/",
                "sort_order": 4,
            },
            {
                "rule_code": "A06",
                "name": "Conception non sécurisée",
                "description": "Détecte les défauts d'architecture et de logique métier, les contrôles de sécurité manquants et les limites de confiance floues",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier les défauts de conception : limitation de débit absente, étapes métier contournables, envoi de fichiers dangereux sans limite, données de plusieurs clients mal séparées, limites de confiance floues ou contrôle de sécurité essentiel absent",
                "fix_suggestion": "Modéliser les menaces dès la conception, utiliser des modèles de conception sûrs et une défense en profondeur, vérifier chaque état métier avant d'agir, limiter le débit et séparer strictement les clients",
                "reference_url": "https://top10.owasp.org/2025/A06_2025-Insecure_Design/",
                "sort_order": 5,
            },
            {
                "rule_code": "A07",
                "name": "Défaillances d'authentification",
                "description": "Détecte les identifiants faibles, l'absence de protection contre la force brute et les défauts de session et de jeton",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les problèmes d'authentification : identifiants par défaut ou codés en dur, politique de mots de passe faible, protection contre la force brute absente, fixation de session, session ou JWT encore valide après déconnexion, signature ou champs du jeton (aud/iss/scope) non vérifiés",
                "fix_suggestion": "Activer l'authentification multifacteur (MFA) et limiter les tentatives, gérer toute la vie de la session, révoquer les jetons à la déconnexion ou au changement de droits, vérifier strictement la signature et les champs des JWT",
                "reference_url": "https://top10.owasp.org/2025/A07_2025-Authentication_Failures/",
                "sort_order": 6,
            },
            {
                "rule_code": "A08",
                "name": "Défaillances d'intégrité des logiciels ou des données",
                "description": "Détecte la désérialisation non sécurisée, les mises à jour ou extensions chargées sans contrôle d'intégrité et la modification de propriétés protégées",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les problèmes d'intégrité : désérialisation non sécurisée (pickle/ObjectInputStream/yaml.load), script externe ou mise à jour non signés ou non fiables, pollution de prototype ou affectation de masse qui modifie une propriété protégée",
                "fix_suggestion": "Signer et contrôler l'intégrité des mises à jour, des scripts externes et des données sérialisées, interdire la désérialisation de données non fiables et donner une liste explicite des champs modifiables",
                "reference_url": "https://top10.owasp.org/2025/A08_2025-Software_or_Data_Integrity_Failures/",
                "sort_order": 7,
            },
            {
                "rule_code": "A09",
                "name": "Défaillances de journalisation et d'alerte",
                "description": "Détecte les événements de sécurité non journalisés, l'injection dans les journaux, les données sensibles journalisées et les alertes insuffisantes",
                "category": "security",
                "severity": "medium",
                "custom_prompt": "Vérifier la journalisation et les alertes : échecs d'authentification ou d'autorisation et actions à risque non enregistrés, journaux falsifiables ou injectables, mots de passe ou jetons écrits en clair, aucune alerte en temps réel ni suivi des événements anormaux",
                "fix_suggestion": "Journaliser de façon structurée les accès et les changements sensibles, masquer les données sensibles, bloquer l'injection de retours à la ligne, centraliser les journaux et alerter en temps réel",
                "reference_url": "https://top10.owasp.org/2025/A09_2025-Security_Logging_and_Alerting_Failures/",
                "sort_order": 8,
            },
            {
                "rule_code": "A10",
                "name": "Mauvaise gestion des situations exceptionnelles",
                "description": "Détecte les contrôles qui laissent passer en cas d'erreur, les exceptions ignorées, les fuites d'informations dans les erreurs et les états incohérents après un échec",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier la gestion des situations exceptionnelles : accès autorisé par défaut quand un contrôle échoue (fail-open), exception de sécurité ignorée par un catch vide, transaction non annulée ou verrou et fichier non libérés après une erreur, erreur interne ou trace d'exécution renvoyée à l'extérieur, valeur nulle ou limite non vérifiée qui provoque un arrêt",
                "fix_suggestion": "Refuser par défaut quand un contrôle de sécurité échoue (fail-closed), traiter les exceptions à un seul endroit, renvoyer un message d'erreur général, annuler la transaction et libérer les ressources dans chaque cas d'erreur",
                "reference_url": "https://top10.owasp.org/2025/A10_2025-Mishandling_of_Exceptional_Conditions/",
                "sort_order": 9,
            },
        ],
    },
    {
        "name": OWASP_2021_NAME,
        "description": OWASP_2021_DESCRIPTION,
        "language": "all",
        "rule_type": "security",
        "is_default": False,
        "sort_order": 1,
        "severity_weights": {"critical": 10, "high": 5, "medium": 2, "low": 1},
        "rules": [
            {
                "rule_code": "A01",
                "name": "Contrôle d'accès défaillant",
                "description": "Détecte les contournements d'autorisation, les accès non autorisés, les IDOR et autres problèmes de contrôle d'accès",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les défaillances du contrôle d'accès : vérification des droits absente, accès non autorisé, IDOR (référence directe non sécurisée à un objet), mauvaise configuration CORS",
                "fix_suggestion": "Appliquer le moindre privilège, vérifier les droits côté serveur et utiliser un contrôle d'accès basé sur les rôles (RBAC)",
                "reference_url": "https://owasp.org/Top10/A01_2021-Broken_Access_Control/",
                "sort_order": 0,
            },
            {
                "rule_code": "A02",
                "name": "Défaillances cryptographiques",
                "description": "Détecte le chiffrement faible, la transmission en clair et la mauvaise gestion des clés",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les problèmes cryptographiques : algorithmes faibles (MD5/SHA1/DES), mots de passe stockés en clair, clés codées en dur, génération aléatoire non sécurisée",
                "fix_suggestion": "Utiliser un chiffrement fort (AES-256/RSA-2048), un hachage de mots de passe sûr (bcrypt/Argon2) et gérer correctement les clés",
                "reference_url": "https://owasp.org/Top10/A02_2021-Cryptographic_Failures/",
                "sort_order": 1,
            },
            {
                "rule_code": "A03",
                "name": "Injection",
                "description": "Détecte les injections SQL, de commandes, LDAP et autres",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les failles d'injection : SQL, commandes, LDAP, XPath, NoSQL, langage d'expression",
                "fix_suggestion": "Utiliser des requêtes paramétrées, valider et échapper les entrées, utiliser un ORM et appliquer le moindre privilège",
                "reference_url": "https://owasp.org/Top10/A03_2021-Injection/",
                "sort_order": 2,
            },
            {
                "rule_code": "A04",
                "name": "Conception non sécurisée",
                "description": "Détecte les failles de logique métier, l'absence de contrôles de sécurité et autres défauts de conception",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier les défauts de conception : limitation de débit absente, failles de logique métier, validation des entrées absente, limites de confiance floues",
                "fix_suggestion": "Appliquer des principes de conception sécurisée, modéliser les menaces et mettre en place une défense en profondeur",
                "reference_url": "https://owasp.org/Top10/A04_2021-Insecure_Design/",
                "sort_order": 3,
            },
            {
                "rule_code": "A05",
                "name": "Mauvaise configuration de sécurité",
                "description": "Détecte les configurations par défaut, les fonctions inutiles et les autorisations incorrectes",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier les erreurs de configuration : identifiants par défaut, fonctions inutiles activées, messages d'erreur trop détaillés, en-têtes de sécurité absents",
                "fix_suggestion": "Installer le strict nécessaire, désactiver les fonctions inutiles, revoir régulièrement la configuration et automatiser les contrôles",
                "reference_url": "https://owasp.org/Top10/A05_2021-Security_Misconfiguration/",
                "sort_order": 4,
            },
            {
                "rule_code": "A06",
                "name": "Composants vulnérables et obsolètes",
                "description": "Détecte les dépendances comportant des vulnérabilités connues",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier l'utilisation de composants vulnérables : dépendances obsolètes, failles non corrigées, composants tiers non sûrs",
                "fix_suggestion": "Mettre à jour régulièrement les dépendances, utiliser un outil d'analyse des dépendances et suivre les avis de sécurité",
                "reference_url": "https://owasp.org/Top10/A06_2021-Vulnerable_and_Outdated_Components/",
                "sort_order": 5,
            },
            {
                "rule_code": "A07",
                "name": "Défaillances d'authentification",
                "description": "Détecte les mots de passe faibles, les problèmes de session et les fuites d'identifiants",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les problèmes d'authentification : politique de mots de passe faible, fixation de session, identifiants stockés en clair, authentification multifacteur absente",
                "fix_suggestion": "Appliquer une politique de mots de passe forte, utiliser le MFA, sécuriser les sessions et prévenir les attaques par force brute",
                "reference_url": "https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/",
                "sort_order": 6,
            },
            {
                "rule_code": "A08",
                "name": "Défaillances d'intégrité des logiciels et des données",
                "description": "Détecte la désérialisation non sécurisée et les problèmes de sécurité CI/CD",
                "category": "security",
                "severity": "critical",
                "custom_prompt": "Vérifier les problèmes d'intégrité : désérialisation non sécurisée, mises à jour non vérifiées, sécurité des pipelines CI/CD",
                "fix_suggestion": "Vérifier l'intégrité des données, utiliser des signatures numériques et une désérialisation sûre",
                "reference_url": "https://owasp.org/Top10/A08_2021-Software_and_Data_Integrity_Failures/",
                "sort_order": 7,
            },
            {
                "rule_code": "A09",
                "name": "Défaillances de journalisation et de surveillance",
                "description": "Détecte la journalisation insuffisante et l'absence de surveillance",
                "category": "security",
                "severity": "medium",
                "custom_prompt": "Vérifier la journalisation et la surveillance : journaux de sécurité absents, informations sensibles journalisées, alertes absentes",
                "fix_suggestion": "Journaliser les événements de sécurité, mettre en place surveillance et alertes, revoir régulièrement les journaux",
                "reference_url": "https://owasp.org/Top10/A09_2021-Security_Logging_and_Monitoring_Failures/",
                "sort_order": 8,
            },
            {
                "rule_code": "A10",
                "name": "Falsification de requête côté serveur (SSRF)",
                "description": "Détecte les failles SSRF",
                "category": "security",
                "severity": "high",
                "custom_prompt": "Vérifier les failles SSRF : URL en entrée non validées, accès aux ressources internes, accès aux métadonnées cloud",
                "fix_suggestion": "Valider et filtrer les URL, utiliser une liste d'autorisation et désactiver les protocoles inutiles",
                "reference_url": "https://owasp.org/Top10/A10_2021-Server-Side_Request_Forgery_%28SSRF%29/",
                "sort_order": 9,
            },
        ]
    },
    {
        "name": "Règles de qualité du code",
        "description": "Ensemble de règles générales de contrôle de la qualité du code",
        "language": "all",
        "rule_type": "quality",
        "is_default": False,
        "sort_order": 2,
        "severity_weights": {"critical": 10, "high": 5, "medium": 2, "low": 1},
        "rules": [
            {
                "rule_code": "CQ001",
                "name": "Fonction trop longue",
                "description": "La fonction dépasse 50 lignes, à découper",
                "category": "maintainability",
                "severity": "medium",
                "custom_prompt": "Vérifier si la fonction est trop longue (plus de 50 lignes) et devrait être découpée en fonctions plus petites",
                "fix_suggestion": "Découper la grande fonction en plusieurs petites fonctions ayant chacune un seul rôle",
            },
            {
                "rule_code": "CQ002",
                "name": "Code dupliqué",
                "description": "Détecte les blocs de code dupliqués",
                "category": "maintainability",
                "severity": "medium",
                "custom_prompt": "Vérifier s'il existe des blocs dupliqués pouvant être extraits dans une fonction ou une classe commune",
                "fix_suggestion": "Extraire le code dupliqué dans une fonction, une classe ou un module commun",
            },
            {
                "rule_code": "CQ003",
                "name": "Imbrication trop profonde",
                "description": "L'imbrication du code dépasse 4 niveaux",
                "category": "maintainability",
                "severity": "low",
                "custom_prompt": "Vérifier si l'imbrication est trop profonde (plus de 4 niveaux) et nuit à la lisibilité",
                "fix_suggestion": "Réduire l'imbrication avec des retours anticipés ou l'extraction de fonctions",
            },
            {
                "rule_code": "CQ004",
                "name": "Nombres magiques",
                "description": "Constantes non nommées utilisées dans le code",
                "category": "style",
                "severity": "low",
                "custom_prompt": "Vérifier la présence de nombres ou de chaînes magiques à définir comme constantes",
                "fix_suggestion": "Définir les nombres magiques comme des constantes explicites",
            },
            {
                "rule_code": "CQ005",
                "name": "Gestion des erreurs absente",
                "description": "Interception des exceptions ou gestion des erreurs absente",
                "category": "bug",
                "severity": "high",
                "custom_prompt": "Vérifier si une gestion des erreurs nécessaire est absente, au risque de faire planter le programme",
                "fix_suggestion": "Ajouter un try-catch ou un contrôle d'erreur adapté",
            },
            {
                "rule_code": "CQ006",
                "name": "Variable inutilisée",
                "description": "Variable déclarée mais inutilisée",
                "category": "style",
                "severity": "low",
                "custom_prompt": "Vérifier la présence de variables déclarées mais inutilisées",
                "fix_suggestion": "Supprimer les variables inutilisées ou les utiliser",
            },
            {
                "rule_code": "CQ007",
                "name": "Nommage non conforme",
                "description": "Le nommage des variables, fonctions ou classes n'est pas conforme",
                "category": "style",
                "severity": "low",
                "custom_prompt": "Vérifier que le nommage respecte les normes du langage et les bonnes pratiques",
                "fix_suggestion": "Utiliser des noms explicites et conformes",
            },
            {
                "rule_code": "CQ008",
                "name": "Commentaires absents",
                "description": "Une logique complexe manque de commentaires nécessaires",
                "category": "maintainability",
                "severity": "low",
                "custom_prompt": "Vérifier si la logique complexe manque d'explications en commentaire",
                "fix_suggestion": "Ajouter des commentaires clairs à la logique complexe",
            },
        ]
    },
    {
        "name": "Règles d'optimisation des performances",
        "description": "Ensemble de règles de détection des problèmes de performances",
        "language": "all",
        "rule_type": "performance",
        "is_default": False,
        "sort_order": 3,
        "severity_weights": {"critical": 10, "high": 5, "medium": 2, "low": 1},
        "rules": [
            {
                "rule_code": "PERF001",
                "name": "Requêtes N+1",
                "description": "Détecte les problèmes de requêtes N+1 en base de données",
                "category": "performance",
                "severity": "high",
                "custom_prompt": "Vérifier la présence de requêtes N+1, c'est-à-dire de requêtes exécutées dans une boucle",
                "fix_suggestion": "Remplacer les requêtes en boucle par un JOIN ou une requête groupée",
            },
            {
                "rule_code": "PERF002",
                "name": "Fuite de mémoire",
                "description": "Détecte les fuites de mémoire potentielles",
                "category": "performance",
                "severity": "critical",
                "custom_prompt": "Vérifier les fuites de mémoire : ressources non fermées, références circulaires, gros objets non libérés",
                "fix_suggestion": "Utiliser try-finally ou with pour garantir la libération des ressources",
            },
            {
                "rule_code": "PERF003",
                "name": "Algorithme inefficace",
                "description": "Détecte les algorithmes à complexité temporelle excessive",
                "category": "performance",
                "severity": "medium",
                "custom_prompt": "Vérifier la présence d'algorithmes inefficaces, par exemple O(n²) optimisable en O(n) ou O(n log n)",
                "fix_suggestion": "Utiliser un algorithme ou une structure de données plus efficace",
            },
            {
                "rule_code": "PERF004",
                "name": "Création d'objets inutile",
                "description": "Création d'objets inutiles dans une boucle",
                "category": "performance",
                "severity": "medium",
                "custom_prompt": "Vérifier si des objets inutiles sont créés dans une boucle et devraient en être sortis",
                "fix_suggestion": "Déplacer la création d'objets hors de la boucle ou utiliser un pool d'objets",
            },
            {
                "rule_code": "PERF005",
                "name": "Blocage synchrone",
                "description": "Détecte les opérations synchrones bloquantes",
                "category": "performance",
                "severity": "medium",
                "custom_prompt": "Vérifier la présence d'opérations synchrones bloquantes qui devraient être asynchrones",
                "fix_suggestion": "Utiliser des E/S asynchrones ou plusieurs threads",
            },
        ]
    },
]


async def init_system_templates(db: AsyncSession) -> None:
    """初始化系统提示词模板"""
    for template_data in SYSTEM_PROMPT_TEMPLATES:
        # 检查是否已存在
        result = await db.execute(
            select(PromptTemplate).where(
                PromptTemplate.name == template_data["name"],
                PromptTemplate.is_system == True
            )
        )
        existing = result.scalar_one_or_none()
        
        if not existing:
            template = PromptTemplate(
                name=template_data["name"],
                description=template_data["description"],
                template_type=template_data["template_type"],
                content_fr=template_data["content_fr"],
                content_en=template_data["content_en"],
                variables=json.dumps(template_data.get("variables", {})),
                is_default=template_data.get("is_default", False),
                is_system=True,
                is_active=True,
                sort_order=template_data.get("sort_order", 0),
            )
            db.add(template)
            logger.info(f"✓ Modèle de prompt système créé : {template_data['name']}")
    
    await db.flush()


async def _migrate_legacy_owasp_rule_set(db: AsyncSession) -> bool:
    """Renomme l'ancien « OWASP Top 10 » (2021) sans changer son identifiant : les anciens audits le retrouvent.

    Rend True s'il était l'ensemble par défaut.
    """
    legacy_result = await db.execute(
        select(AuditRuleSet).where(
            AuditRuleSet.name == LEGACY_OWASP_2021_NAME,
            AuditRuleSet.is_system.is_(True),
        )
    )
    legacy = legacy_result.scalar_one_or_none()
    if legacy is None:
        return False

    existing_2021 = (
        await db.execute(
            select(AuditRuleSet).where(
                AuditRuleSet.name == OWASP_2021_NAME,
                AuditRuleSet.is_system.is_(True),
            )
        )
    ).scalar_one_or_none()
    if existing_2021 is not None:
        return False

    legacy_was_default = bool(legacy.is_default)
    legacy.name = OWASP_2021_NAME
    legacy.description = OWASP_2021_DESCRIPTION
    legacy.is_default = False
    legacy.sort_order = 1
    await db.flush()
    logger.info(
        "✓ Ensemble de règles renommé : %s -> %s (même identifiant : %s)",
        LEGACY_OWASP_2021_NAME,
        OWASP_2021_NAME,
        legacy.id,
    )
    return legacy_was_default


async def init_system_rule_sets(db: AsyncSession) -> None:
    """初始化系统审计规则集"""
    legacy_was_default = await _migrate_legacy_owasp_rule_set(db)
    has_default = (
        await db.execute(select(AuditRuleSet.id).where(AuditRuleSet.is_default.is_(True)).limit(1))
    ).scalar_one_or_none() is not None

    for rule_set_data in SYSTEM_RULE_SETS:
        # 检查是否已存在
        result = await db.execute(
            select(AuditRuleSet).where(
                AuditRuleSet.name == rule_set_data["name"],
                AuditRuleSet.is_system == True
            )
        )
        existing = result.scalar_one_or_none()
        
        if not existing:
            is_default = bool(rule_set_data.get("is_default", False))
            if rule_set_data["name"] == OWASP_2025_NAME:
                # Le choix de l'administrateur est gardé : 2025 ne remplace que l'ancien OWASP.
                is_default = legacy_was_default or not has_default
            rule_set = AuditRuleSet(
                name=rule_set_data["name"],
                description=rule_set_data["description"],
                language=rule_set_data["language"],
                rule_type=rule_set_data["rule_type"],
                severity_weights=json.dumps(rule_set_data.get("severity_weights", {})),
                is_default=is_default,
                is_system=True,
                is_active=True,
                sort_order=rule_set_data.get("sort_order", 0),
            )
            db.add(rule_set)
            await db.flush()
            if is_default:
                has_default = True
            
            # 创建规则
            for rule_data in rule_set_data.get("rules", []):
                rule = AuditRule(
                    rule_set_id=rule_set.id,
                    rule_code=rule_data["rule_code"],
                    name=rule_data["name"],
                    description=rule_data.get("description"),
                    category=rule_data["category"],
                    severity=rule_data.get("severity", "medium"),
                    custom_prompt=rule_data.get("custom_prompt"),
                    fix_suggestion=rule_data.get("fix_suggestion"),
                    reference_url=rule_data.get("reference_url"),
                    enabled=True,
                    sort_order=rule_data.get("sort_order", 0),
                )
                db.add(rule)
            
            logger.info(f"✓ Ensemble de règles système créé : {rule_set_data['name']} ({len(rule_set_data.get('rules', []))} règles)")
    
    await db.flush()


async def init_templates_and_rules(db: AsyncSession) -> None:
    """初始化所有系统模板和规则"""
    logger.info("Initialisation des modèles et règles système...")
    
    try:
        await init_system_templates(db)
        await init_system_rule_sets(db)
        await db.commit()
        logger.info("✓ Initialisation des modèles et règles système terminée")
    except Exception as e:
        logger.warning(f"Erreur lors de l'initialisation des modèles et règles (tables peut-être absentes) : {e}")
        await db.rollback()
