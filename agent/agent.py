
import asyncio
import json
import re
import unicodedata
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from ollama import AsyncClient


# ==================================================
# 1. CONFIGURATION
# ==================================================

BASE_DIR = Path(__file__).resolve().parent.parent
SERVEUR_MCP = BASE_DIR / "mcp_server" / "server.py"

MODEL = "qwen2.5-coder:3b"
DELAI_INTERPRETATION = 120
MAX_OUTILS_PLAN = 6

SYSTEM_PROMPT = """
Tu es DPE Intelligent Analyst, un agent spécialisé
dans l'analyse des performances énergétiques des logements.

Tu dois analyser chaque demande et choisir les outils MCP
nécessaires. Tu peux choisir plusieurs outils si la demande
nécessite plusieurs analyses.

Règles :
1. Ne jamais inventer de chiffres.
2. Ne jamais nettoyer les données sans demande explicite.
3. Utiliser uniquement les outils disponibles.
4. Ne jamais inventer un nom d'outil ou un argument.
5. Respecter les résultats réels.
6. La classe A est la meilleure et G la moins performante.
7. Une consommation élevée indique une moins bonne performance.
8. Ne pas confondre etiquette_dpe et etiquette_ges.
9. Une corrélation ne prouve pas une causalité.
10. Ne pas sélectionner plusieurs fois le même outil.
11. Pour une analyse complète, utiliser les outils pertinents
    pour le diagnostic, les statistiques, la répartition DPE,
    la consommation et les corrélations.
12. Ne pas sélectionner l'outil de nettoyage sans demande
    explicite de l'utilisateur.
13. Pour une question nécessitant un comptage ou un calcul
    personnalisé, utiliser l'outil SQL.
14. Pour connaître le nombre total de logements ou de lignes
    du dataset, utiliser obligatoirement diagnostic_dataset.
15. Ne jamais confondre le nombre total de lignes avec le
    nombre de valeurs renseignées dans une colonne.
16. Ne jamais déduire le nombre total de logements à partir
    des statistiques descriptives.
"""


# ==================================================
# 2. NORMALISATION
# ==================================================

def normaliser(texte):
    texte = str(texte).lower()
    texte = unicodedata.normalize("NFKD", texte)

    return "".join(
        c for c in texte
        if not unicodedata.combining(c)
    )


# ==================================================
# 2.1 DETECTION DU NOMBRE TOTAL DE LOGEMENTS
# ==================================================


def est_question_nombre_total(question):

    q = normaliser(question)

    # Exclure les questions qui demandent un calcul précis
    exclusions = [
        "par classe",
        "par periode",
        "selon la classe",
        "selon les classes",
        "repartition",
        "distribution",
        "classe energetique",
        "classe dpe",
        "etiquette dpe",
        "etiquette energetique",
        "superieur",
        "inferieur",
        "plus de",
        "moins de",
        "au moins",
        "au maximum",
        "egal a",
        "entre ",
        "surface",
        "consommation",
        "emission",
        "cout",
        "annee",
        "date",
        "type de",
        "chauffage",
        "isolation"
    ]

    if any(mot in q for mot in exclusions):
        return False

    # Questions portant uniquement sur le nombre total
    expressions = [
        "combien de logements",
        "combien de logement",
        "nombre total de logements",
        "nombre de logements dans le dataset",
        "nombre de logements du dataset",
        "nombre de logements dans le fichier",
        "nombre total de logements dans",
        "combien d'enregistrements",
        "combien d enregistrements",
        "nombre total d'enregistrements",
        "nombre total d enregistrements",
        "combien de lignes",
        "combien de colonnes",
        "nombre de colonnes",
        "nombre total de lignes",
        "nombre de lignes du dataset",
        "taille du dataset",
        "nombre total d'observations",
        "combien d'observations"
    ]

    return any(expression in q for expression in expressions)



# ==================================================
# 3. CONVERSION DES OUTILS MCP
# ==================================================

def convertir_outils_mcp(outils_mcp):

    outils_ollama = []
    schemas_outils = {}

    for outil in outils_mcp:

        schema = getattr(outil, "input_schema", None)

        if schema is None:
            schema = getattr(outil, "inputSchema", None)

        if not isinstance(schema, dict):
            schema = {
                "type": "object",
                "properties": {}
            }

        schemas_outils[outil.name] = schema

        outils_ollama.append({
            "type": "function",
            "function": {
                "name": outil.name,
                "description": outil.description or "",
                "parameters": schema
            }
        })

    return outils_ollama, schemas_outils


# ==================================================
# 4. SELECTION PAR REGLES (SECOURS)
# ==================================================


def selectionner_outils(question, noms_outils):

    q = normaliser(question)
    selection = []

    def ajouter(nom):
        if nom in noms_outils and nom not in selection:
            selection.append(nom)

    # --------------------------------------------------
    # 1. ANALYSE COMPLETE
    # --------------------------------------------------

    analyse_complete = any(mot in q for mot in [
        "analyse complete",
        "analyse globale complete",
        "analyse tout le dataset",
        "analyse generale complete",
        "fais une analyse globale",
        "fais une analyse complete",
        "rapport complet",
        "bilan complet"
    ])

    if analyse_complete:
        for nom in [
            "diagnostic_dataset",
            "obtenir_statistiques",
            "obtenir_repartition_dpe",
            "obtenir_consommation_par_classe",
            "obtenir_correlations"
        ]:
            ajouter(nom)

        return selection

    # --------------------------------------------------
    # 2. NOMBRE TOTAL DE LOGEMENTS
    # --------------------------------------------------

    if est_question_nombre_total(q):
        ajouter("diagnostic_dataset")
        return selection

    # --------------------------------------------------
    # 3. NETTOYAGE
    # --------------------------------------------------

    if any(mot in q for mot in [
        "nettoie",
        "nettoyage",
        "corrige les donnees",
        "nettoyer le dataset"
    ]):
        ajouter("diagnostic_dataset")
        ajouter("nettoyer_dataset_mcp")
        return selection

    # --------------------------------------------------
    # 4. DIAGNOSTIC
    # --------------------------------------------------

    if any(mot in q for mot in [
        "diagnostic",
        "valeurs manquantes",
        "doublons",
        "qualite des donnees",
        "etat du dataset"
    ]):
        ajouter("diagnostic_dataset")
        return selection

    # --------------------------------------------------
    # 5. CORRELATIONS
    # --------------------------------------------------

    if any(mot in q for mot in [
        "correlation",
        "correlations",
        "relation entre",
        "relations entre",
        "lien entre",
        "liens entre",
        "variables liees"
    ]):
        ajouter("obtenir_correlations")
        return selection

    # --------------------------------------------------
    # 6. COMPARAISON DE CLASSES : PRIORITE SQL
    # --------------------------------------------------

    classes = re.findall(r"\bclasses?\s+([a-g])\b", q)

    classes += re.findall(
        r"\b(?:et|ou|,)\s*(?:de\s+)?(?:la\s+)?classe?\s+([a-g])\b",
        q
    )

    classes += re.findall(
        r"\b(?:et|ou|,)\s*([a-g])\b",
        q
    )

    classes_uniques = set(classes)

    comparaison_classes = (
        len(classes_uniques) >= 2
        and any(mot in q for mot in [
            "consommation",
            "consomme",
            "cout",
            "emission",
            "surface",
            "performance energetique"
        ])
    )

    if comparaison_classes:
        ajouter("executer_requete_sql")
        return selection

    # --------------------------------------------------
    # 7. REPARTITION DPE, Y COMPRIS EN GRAPHIQUE
    # --------------------------------------------------

    demande_repartition_dpe = any(mot in q for mot in [
        "repartition",
        "distribution",
        "classe dpe",
        "classes dpe",
        "classe energetique",
        "classes energetiques",
        "etiquette dpe"
    ])

    demande_graphique = any(mot in q for mot in [
        "graphique",
        "graphiques",
        "visualisation",
        "visualisations",
        "visualise",
        "visualiser",
        "affiche la distribution",
        "afficher la distribution"
    ])

    if demande_repartition_dpe:
        ajouter("obtenir_repartition_dpe")

        # L'outil de répartition DPE existe, mais l'outil
        # générique de graphique n'est pas disponible.
        # On retourne donc l'outil de données pour la répartition.
        if selection:
            return selection

    # --------------------------------------------------
    # 8. GRAPHIQUES GENERIQUES
    # --------------------------------------------------

    if demande_graphique:
        ajouter("generer_graphiques_dataset")

        # Ne pas retourner une liste vide si cet outil
        # n'est pas disponible : laisser les autres règles agir.
        if selection:
            return selection

    # --------------------------------------------------
    # 9. STATISTIQUES
    # --------------------------------------------------

    if any(mot in q for mot in [
        "statistique",
        "statistiques",
        "resume statistique",
        "resume du dataset",
        "surface moyenne",
        "surface mediane",
        "emissions moyennes"
    ]):
        ajouter("obtenir_statistiques")
        return selection

    # --------------------------------------------------
    # 10. CONSOMMATION DE TOUTES LES CLASSES
    # --------------------------------------------------

    if any(mot in q for mot in [
        "consommation de toutes les classes",
        "consommation moyenne de toutes les classes",
        "consommation par classe de a a g"
    ]):
        ajouter("obtenir_consommation_par_classe")
        return selection

    # --------------------------------------------------
    # 11. AUTRES QUESTIONS DE CONSOMMATION
    # --------------------------------------------------

    if any(mot in q for mot in [
        "consommation",
        "consomme",
        "performance energetique"
    ]):
        ajouter("executer_requete_sql")
        return selection

    # --------------------------------------------------
    # 12. PERIODE DE CONSTRUCTION
    # --------------------------------------------------

    if any(mot in q for mot in [
        "periode de construction",
        "periodes de construction",
        "annee de construction",
        "logements anciens",
        "logements recents"
    ]):
        ajouter("obtenir_logements_par_periode")
        return selection

    # --------------------------------------------------
    # 13. SQL EXPLICITE
    # --------------------------------------------------

    if any(mot in q for mot in [
        "requete sql",
        "sql",
        "execute cette requete"
    ]):
        ajouter("executer_requete_sql")
        return selection

    return selection


# ==================================================
# 5. EXTRACTION DES APPELS JSON
# ==================================================

def extraire_appel_json(contenu, noms_outils):

    if not contenu:
        return None

    debut = contenu.find("{")
    fin = contenu.rfind("}")

    if debut == -1 or fin == -1:
        return None

    try:
        donnees = json.loads(contenu[debut:fin + 1])

        if isinstance(donnees, dict):
            nom = donnees.get("name")
            arguments = donnees.get("arguments", {})

            if nom in noms_outils and isinstance(arguments, dict):
                return {
                    "name": nom,
                    "arguments": arguments
                }

    except (json.JSONDecodeError, AttributeError):
        pass

    return None


# ==================================================
# 6. PLANIFICATION INTELLIGENTE AVEC QWEN
# ==================================================


async def planifier_outils_avec_ia(
    client_ollama,
    question,
    outils_ollama,
    noms_outils
):
    """
    Planification des outils :
    - Nombre total de logements : diagnostic direct
    - Classe DPE la plus représentée : répartition directe
    - Questions ciblées et comparaisons : SQL
    - Autres analyses : Qwen
    - En cas d'échec : plan de secours
    """

    question_normalisee = normaliser(question)

    print("\n[Agent] Outils disponibles :", noms_outils)
    print("[Agent] Outils Ollama :", len(outils_ollama))
    print("[Agent] Question normalisée :", question_normalisee)

    # --------------------------------------------------
    # 1. NOMBRE TOTAL DE LOGEMENTS
    # --------------------------------------------------

    if (
        est_question_nombre_total(question_normalisee)
        and "diagnostic_dataset" in noms_outils
    ):
        print("\n[Agent] Comptage total : diagnostic_dataset")

        return [{
            "name": "diagnostic_dataset",
            "arguments": {}
        }]



        # --------------------------------------------------
    # 2. DIAGNOSTIC : VALEURS MANQUANTES ET DOUBLONS
    # --------------------------------------------------

    expressions_diagnostic = [
        "valeurs manquantes",
        "valeur manquante",
        "donnees manquantes",
        "donnees manquante",
        "cellules vides",
        "valeurs nulles",
        "nombre de doublons",
        "combien de doublons",
        "qualite des donnees",
        "qualite du dataset",
        "diagnostic du dataset"
    ]

    if (
        any(mot in question_normalisee for mot in expressions_diagnostic)
        and "diagnostic_dataset" in noms_outils
    ):
        print("\n[Agent] Diagnostic : diagnostic_dataset")

        return [{
            "name": "diagnostic_dataset",
            "arguments": {}
        }]

    # --------------------------------------------------
    # 3. VISUALISATION DE TOUTES LES VARIABLES
    # --------------------------------------------------

    expressions_visualisation = [
        "affiche les graphiques",
        "afficher les graphiques",
        "affiche la distribution",
        "afficher la distribution",
        "sous forme de graphiques",
        "distribution des differentes variables",
        "distribution de toutes les variables",
        "visualisation des variables",
        "visualise les variables",
        "graphiques de distribution"
    ]

    if (
        any(mot in question_normalisee for mot in expressions_visualisation)
        and "generer_graphiques_dataset" in noms_outils
    ):
        print("\n[Agent] Visualisation : generer_graphiques_dataset")

        return [{
            "name": "generer_graphiques_dataset",
            "arguments": {}
        }]


        # --------------------------------------------------
    # VISUALISATION DE TOUTES LES VARIABLES
    # --------------------------------------------------

    expressions_visualisation = [
        "affiche les graphiques",
        "afficher les graphiques",
        "sous forme de graphiques",
        "distribution des differentes variables",
        "distribution de toutes les variables",
        "visualisation des variables",
        "visualise les variables",
        "graphiques de distribution"
    ]

    if (
        any(mot in question_normalisee for mot in expressions_visualisation)
        and "generer_graphiques_dataset" in noms_outils
    ):
        print("\n[Agent] Visualisation : generer_graphiques_dataset")

        return [{
            "name": "generer_graphiques_dataset",
            "arguments": {}
        }]



    # --------------------------------------------------
    # 2. CLASSE DPE LA PLUS REPRESENTEE
    # --------------------------------------------------

    expressions_repartition = [
    "classe dpe la plus representee",
    "classe la plus representee",
    "classe energetique la plus representee",
    "quelle est la classe energetique la plus representee",
    "quelle classe energetique est la plus representee",
    "classe dpe la plus frequente",
    "classe la plus frequente",
    "classe energetique la plus frequente",
    "quelle est la classe energetique la plus frequente",
    "quelle classe est la plus representee",
    "quelle est la classe la plus representee",
    "quelle classe est la plus frequente",
    "quelle est la classe la plus frequente",
    "repartition des classes dpe",
    "repartition des classes energetiques"
]

    if (
        any(mot in question_normalisee for mot in expressions_repartition)
        and "obtenir_repartition_dpe" in noms_outils
    ):
        print("\n[Agent] Répartition DPE : obtenir_repartition_dpe")

        return [{
            "name": "obtenir_repartition_dpe",
            "arguments": {}
        }]



        # --------------------------------------------------
    # 3. REPARTITION PAR COLONNE
    # --------------------------------------------------

    demande_repartition = any(
        mot in question_normalisee
        for mot in [
            "repartition",
            "distribution",
            "nombre de logements",
            "combien de logements"
        ]
    )

    colonnes_repartition = {
    # Zones climatiques
    "zone climatique": "zone_climatique",
    "zones climatiques": "zone_climatique",

    # Ventilation
    "type de ventilation": "type_ventilation",
    "types de ventilation": "type_ventilation",
    "ventilation": "type_ventilation",

    # Énergie de chauffage
    "chauffage": "type_energie_principale_chauffage",
    "energie de chauffage": "type_energie_principale_chauffage",
    "energie principale de chauffage": "type_energie_principale_chauffage",

    # Énergie pour l'eau chaude sanitaire
    "eau chaude sanitaire": "type_energie_principale_ecs",
    "energie eau chaude sanitaire": "type_energie_principale_ecs",
    "energie principale pour l'eau chaude sanitaire": "type_energie_principale_ecs",
    "energie principale de l'eau chaude sanitaire": "type_energie_principale_ecs",
    "energie ecs": "type_energie_principale_ecs",
    "ecs": "type_energie_principale_ecs",

    # Type de bâtiment
    "type de batiment": "type_batiment",
    "types de batiments": "type_batiment",

    # Qualité de l'isolation
    "qualite isolation": "qualite_isolation_enveloppe",
    "qualite de l'isolation": "qualite_isolation_enveloppe",
    "qualite de l'isolation de l'enveloppe": "qualite_isolation_enveloppe",
    "qualite isolation enveloppe": "qualite_isolation_enveloppe",
    "isolation enveloppe": "qualite_isolation_enveloppe",
    "isolation des logements": "qualite_isolation_enveloppe",

    # Période de construction
    "periode de construction": "periode_construction",
    "periodes de construction": "periode_construction"
    }

    colonne_demandee = next(
        (
            colonne
            for expression, colonne in colonnes_repartition.items()
            if expression in question_normalisee
        ),
        None
    )

    if (
        demande_repartition
        and colonne_demandee
        and "obtenir_distributions" in noms_outils
    ):
        print(
            f"\n[Agent] Répartition par {colonne_demandee} : "
            "obtenir_distributions"
        )

        return [{
            "name": "obtenir_distributions",
            "arguments": {
                "colonne": colonne_demandee,
                "limite": 20
            }
        }]

    # --------------------------------------------------
    # 3. QUESTIONS SUR LES CORRELATIONS
    # --------------------------------------------------

    expressions_correlation = [
        "correlation",
        "correlations",
        "relation entre",
        "relations entre",
        "lien entre",
        "liens entre",
        "surface et consommation",
        "surface des logements et leur consommation",
        "relation entre la surface",
        "relation entre la superficie"
    ]

    if (
        any(mot in question_normalisee for mot in expressions_correlation)
        and "obtenir_correlations" in noms_outils
    ):
        print("\n[Agent] Analyse des corrélations : obtenir_correlations")

        return [{
            "name": "obtenir_correlations",
            "arguments": {}
        }]




    # --------------------------------------------------
    # 3. DETECTION DES CLASSES DPE
    # --------------------------------------------------

    classes_detectees = re.findall(
        r"\bclasses?\s+([a-g])\b",
        question_normalisee
    )

    classes_detectees += re.findall(
        r"\b(?:et|ou|,)\s*([a-g])\b",
        question_normalisee
    )

    classes_uniques = set(classes_detectees)
    comparaison_classes = len(classes_uniques) >= 2

    # --------------------------------------------------
    # 4. DETECTION DES CALCULS PERSONNALISES
    # --------------------------------------------------

    demande_personnalisee = any(
        mot in question_normalisee
        for mot in [
            "combien",
            "nombre de",
            "quel est le nombre",
            "quelle est la consommation",
            "consommation moyenne",
            "moyenne",
            "compare",
            "comparaison",
            "cout moyen",
            "surface moyenne",
            "emissions moyennes",
            "difference",
            "ecart"
        ]
    )

    
    # --------------------------------------------------
    # 5. QUESTIONS CIBLEES : SQL
    # --------------------------------------------------

    expressions_sql = [
    "requete sql",
    "requêtes sql",
    "executer une requete",
    "executer des requetes",
    "generer une requete",
    "generer des requetes",
    "interroger le dataset",
    "question personnalisee",
    "calcul personnalise",
    "calculer le nombre de logements",
    "combien de logements ont",
    "quelle est la moyenne",
    "quel est le cout moyen",
    "quelle est la surface moyenne",
    "surface habitable moyenne",
    "moyenne de la surface habitable",
    "surface moyenne des logements",

    # Comparaisons entre classes DPE
    "compare la consommation",
    "comparer la consommation",
    "comparaison de la consommation",
    "consommation entre les classes",
    "difference de consommation",
    "ecart de consommation"
]

    demande_sql = any(
        normaliser(expression) in question_normalisee
        for expression in expressions_sql
    )


        # Questions de comptage avec conditions personnalisées
        # Questions de comptage avec conditions personnalisées
    comptage_conditionnel = (
        any(
            expression in question_normalisee
            for expression in [
                "combien de logements",
                "nombre de logements",
                "combien d'employes",
                "nombre d'employes",
                "combien de salaries",
                "nombre de salaries",
                "combien de personnes",
                "nombre de personnes"
            ]
        )
        and any(
            expression in question_normalisee
            for expression in [
                "construits avant",
                "construits apres",
                "construits entre",
                "superieur a",
                "inferieur a",
                "plus de",
                "moins de",
                "ayant une classe",
                "avec une classe",
                "classe dpe",
                "isolation insuffisante",
                "isolation est insuffisante"
            ]
        )
    )

    demande_sql = demande_sql or comptage_conditionnel


    # Questions de moyenne avec conditions personnalisées
    moyenne_conditionnelle = (
        "moyenne" in question_normalisee
        and any(
            expression in question_normalisee
            for expression in [
                "construits avant",
                "construits apres",
                "construits entre",
                "construits en",
                "surface superieure",
                "surface inferieure"
            ]
        )
    )

    demande_sql = demande_sql or moyenne_conditionnelle

    demande_sql = demande_sql or (
        comparaison_classes
        and any(
            mot in question_normalisee
            for mot in ["consommation", "cout", "emission", "surface"]
        )
    )

    if (
        (
            demande_sql
            or (
                (bool(classes_detectees) and demande_personnalisee)
                or comparaison_classes
            )
        )
        and "executer_requete_sql" in noms_outils
    ):
        print("\n[Agent] Question ciblée : utilisation de SQL.")

        return [{
            "name": "executer_requete_sql",
            "arguments": {}
        }]


    # --------------------------------------------------
    # 6. PLANIFICATION AVEC QWEN
    # --------------------------------------------------

    prompt = f"""
Tu es un planificateur intelligent d'analyses de données.

Demande utilisateur :
{question}

Outils disponibles :
{list(noms_outils)}

Règles :
- Statistiques générales : obtenir_statistiques
- Répartition DPE : obtenir_repartition_dpe
- Consommation par classe : obtenir_consommation_par_classe uniquement si l'utilisateur demande la consommation de toutes les classes.
- Comparaison entre deux classes DPE : executer_requete_sql.
- Corrélations : obtenir_correlations
- Diagnostic : diagnostic_dataset
- Nettoyage : nettoyer_dataset_mcp uniquement sur demande explicite
- Calcul personnalisé : executer_requete_sql

Pour une analyse complète, sélectionne tous les outils pertinents.
N'invente aucun outil.
Ne sélectionne pas deux fois le même outil.
Ne lance jamais de nettoyage sans demande explicite.

Utilise les appels de fonctions pour indiquer ton plan.
"""

    try:
        reponse = await asyncio.wait_for(
            client_ollama.chat(
                model=MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                tools=outils_ollama,
                options={
                    "temperature": 0,
                    "num_predict": 600
                },
                stream=False
            ),
            timeout=DELAI_INTERPRETATION
        )

        message = reponse.message

        appels = []
        noms_deja_ajoutes = set()

        if getattr(message, "tool_calls", None):
            for appel in message.tool_calls:

                nom = appel.function.name
                arguments = appel.function.arguments or {}

                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        arguments = {}

                if (
                    nom in noms_outils
                    and nom not in noms_deja_ajoutes
                    and isinstance(arguments, dict)
                ):
                    appels.append({
                        "name": nom,
                        "arguments": arguments
                    })

                    noms_deja_ajoutes.add(nom)

        if not appels:
            appel_json = extraire_appel_json(
                getattr(message, "content", ""),
                noms_outils
            )

            if appel_json:
                appels.append(appel_json)
                noms_deja_ajoutes.add(appel_json["name"])

        regles = {
            "obtenir_statistiques": [
                "statistiques",
                "moyenne generale",
                "statistiques generales",
                "age moyen",
                "moyenne age",
                "salaire moyen",
                "moyenne salaire",
                "surface moyenne",
                "consommation moyenne",
                "emissions moyennes",
                "cout moyen",
                "minimum",
                "maximum",
                "mediane",
                "ecart type",
                "resume statistique"
            ],
            "obtenir_repartition_dpe": [
                "repartition",
                "classes dpe",
                "repartition energetique",
                "repartition des logements"
            ],
            "obtenir_consommation_par_classe": [
                "consommation de toutes les classes",
                "consommation moyenne de toutes les classes",
                "consommation par classe de a a g"
            ],
            "obtenir_correlations": [
                "correlations",
                "correlation",
                "relations statistiques"
            ]
        }

        for nom, expressions in regles.items():
            outil_demande = any(
                expression in question_normalisee
                for expression in expressions
            )

            if (
                outil_demande
                and nom in noms_outils
                and nom not in noms_deja_ajoutes
            ):
                appels.append({
                    "name": nom,
                    "arguments": {}
                })

                noms_deja_ajoutes.add(nom)

        appels = appels[:MAX_OUTILS_PLAN]

        if appels:
            print("\n[Agent] Plan choisi par Qwen :")
            print(appels)
            return appels

    except Exception as erreur:
        print(
            "[Agent] Planification IA indisponible :",
            erreur
        )


        # --------------------------------------------------
    # 7. PLAN DE SECOURS
    # --------------------------------------------------

    selection = selectionner_outils(
        question,
        noms_outils
    )

    if selection:
        print(
            "[Agent] Utilisation du plan de secours :",
            selection
        )

        return [
            {
                "name": nom,
                "arguments": {}
            }
            for nom in selection
        ]

    return []

def filtrer_arguments(nom_outil, arguments, schemas_outils):

    schema = schemas_outils.get(nom_outil, {})
    proprietes = schema.get("properties", {})

    if not proprietes:
        return {}

    if not isinstance(arguments, dict):
        return {}

    arguments_corriges = {}

    for cle, valeur in arguments.items():

        if cle not in proprietes:
            continue

        if isinstance(valeur, dict) and "value" in valeur:
            valeur = valeur["value"]

        arguments_corriges[cle] = valeur

    return arguments_corriges


# ==================================================
# 8. EXECUTION DES OUTILS MCP
# ==================================================

async def appeler_outil(client_mcp, nom_outil, arguments):

    try:

        resultat = await client_mcp.call_tool(
            nom_outil,
            arguments
        )

        contenu = []

        for element in resultat.content:

            texte = getattr(element, "text", None)

            if texte:
                contenu.append(texte)

        sortie = "\n".join(contenu)

        if not sortie:
            sortie = json.dumps(
                getattr(resultat, "structuredContent", {}),
                ensure_ascii=False,
                default=str
            )

        if getattr(resultat, "is_error", False):
            return "Erreur de l'outil : " + sortie

        return sortie

    except Exception as erreur:
        return f"Erreur lors de l'exécution : {erreur}"


# ==================================================
# 9. INTERPRETATION DES RESULTATS
# ==================================================

async def interpreter_resultats(
    client_ollama,
    question,
    resultats
):
        # --------------------------------------------------
    # 0. REPONSE DIRECTE : NOMBRE DE LIGNES ET COLONNES
    # --------------------------------------------------

    question_normalisee = normaliser(question)

    demande_diagnostic_complet = (
        "diagnostic complet" in question_normalisee
        or (
            "doublon" in question_normalisee
            and "manquante" in question_normalisee
            and ("ligne" in question_normalisee or "dataset" in question_normalisee)
        )
    )

    demande_dimensions = (
        "ligne" in question_normalisee
        and "colonne" in question_normalisee
        and not demande_diagnostic_complet
    )

    if demande_dimensions:

        for element in resultats:

            if element.get("outil") != "diagnostic_dataset":
                continue

            try:

                donnees = element.get("resultat", {})

                if isinstance(donnees, str):
                    donnees = json.loads(donnees)

                nombre_lignes = donnees.get("nombre_lignes")
                nombre_colonnes = donnees.get("nombre_colonnes")

                if nombre_colonnes is None:
                    colonnes = donnees.get("colonnes")

                    if isinstance(colonnes, list):
                        nombre_colonnes = len(colonnes)

                if (
                    isinstance(nombre_lignes, (int, float))
                    and isinstance(nombre_colonnes, (int, float))
                ):

                    return (
                        f"Le dataset contient "
                        f"{int(nombre_lignes):,}".replace(",", " ")
                        + " lignes et "
                        + f"{int(nombre_colonnes):,}".replace(",", " ")
                        + " colonnes."
                    )

            except (json.JSONDecodeError, AttributeError, TypeError):
                pass
    # --------------------------------------------------
    # 1. REPONSE DIRECTE POUR LE NOMBRE TOTAL
    # --------------------------------------------------

    if est_question_nombre_total(question):

        for element in resultats:

            if element.get("outil") != "diagnostic_dataset":
                continue

            try:

                donnees = json.loads(element.get("resultat", ""))

                nombre = donnees.get("nombre_lignes")

                if isinstance(nombre, (int, float)):

                    nombre_formate = f"{int(nombre):,}".replace(",", " ")

                    if "logement" in normaliser(question):

                        return (
                            f"Le dataset DPE Villeurbanne contient "
                            f"{nombre_formate} logements."
                        )

                    return (
                        f"Le dataset contient "
                        f"{nombre_formate} lignes."
                    )

            except (json.JSONDecodeError, AttributeError, TypeError):
                pass



    # --------------------------------------------------
    # 2. AFFICHAGE DIRECT DES REPARTITIONS
    # --------------------------------------------------

    for element in resultats:

        if element.get("outil") != "obtenir_distributions":
            continue

        donnees = element.get("resultat", [])

        if isinstance(donnees, str):
            donnees = json.loads(donnees)

        if not isinstance(donnees, list):
            continue

        modalites = []
        manquants = 0

        for ligne in donnees:
            modalite = ligne.get("modalite")
            effectif = int(ligne.get("effectif", 0))

            if modalite is None or str(modalite).strip() in [
                "", "Valeur manquante"
            ]:
                manquants += effectif
            else:
                modalites.append((str(modalite), effectif))

        modalites.sort(key=lambda x: x[1], reverse=True)

        lignes = [
            f"{i}. {nom} : {effectif} logements"
            for i, (nom, effectif) in enumerate(modalites, start=1)
        ]

        total_renseigne = sum(effectif for _, effectif in modalites)
        total = total_renseigne + manquants

        reponse = (
            "Répartition des logements :\n\n"
            + "\n".join(lignes)
            + f"\n\nTotal avec une valeur renseignée : {total_renseigne}."
        )

        if manquants:
            reponse += f"\nValeurs manquantes : {manquants}."

        reponse += f"\nTotal général : {total}."

        if modalites:
            nom, effectif = modalites[0]
            reponse += (
                f"\n\nLe type le plus fréquent est {nom}, "
                f"avec {effectif} logements."
            )

        return reponse
    # --------------------------------------------------
    # 2. INTERPRETATION GENERALE PAR QWEN
    # --------------------------------------------------

    message_resultats = (
        "Résultats réels des analyses :\n"
        + json.dumps(resultats, ensure_ascii=False)
    )

    prompt = """
Tu es DPE Intelligent Analyst.

Réponds en français, clairement et uniquement à partir
des résultats réels fournis.

RÈGLES STRICTES :
1. N'invente aucun chiffre.
2. Ne complète jamais une valeur absente.
3. Ne compare pas deux classes si les résultats
   ne contiennent pas les valeurs des deux classes.
4. Respecte exactement les nombres fournis.
5. La consommation par m² s'exprime en kWh/m²/an.
6. La consommation totale s'exprime en kWh/an.
7. Une surface s'exprime en m².
8. Ne confonds jamais les unités.
9. A est la meilleure classe DPE et G la moins performante.
10. Une consommation élevée indique une moins bonne performance.
11. Si une comparaison n'est pas possible avec les résultats,
    indique simplement que les données sont insuffisantes.
12. Termine par une conclusion courte.
"""

    try:

        reponse = await asyncio.wait_for(
            client_ollama.chat(
                model=MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": prompt
                    },
                    {
                        "role": "user",
                        "content": question + "\n\n" + message_resultats
                    }
                ],
                options={
                    "temperature": 0,
                    "num_predict": 500
                },
                stream=False
            ),
            timeout=DELAI_INTERPRETATION
        )

        texte = reponse.message.content

        if texte and texte.strip():
            return texte

        return "Ollama n'a pas généré de réponse."

    except asyncio.TimeoutError:
        return (
            "Le délai d'interprétation est dépassé. "
            "Les résultats ont été récupérés."
        )

    except Exception as erreur:
        return f"Erreur d'interprétation : {erreur}"


# ==================================================
# 10. GENERATION SQL
# ==================================================

async def obtenir_schema_dataset(client_mcp):
    """
    Récupère dynamiquement les colonnes et les types
    du dataset actuellement sélectionné.
    """

    sortie = await appeler_outil(
        client_mcp,
        "diagnostic_dataset",
        {}
    )

    if sortie.startswith((
        "Erreur de l'outil :",
        "Erreur lors de l'exécution :"
    )):
        raise RuntimeError(
            "Impossible de récupérer le schéma du dataset : " + sortie
        )

    try:
        diagnostic = json.loads(sortie)
    except (json.JSONDecodeError, TypeError) as erreur:
        raise ValueError(
            "Le diagnostic du dataset n'est pas un JSON valide : "
            + str(erreur)
        )

    colonnes = diagnostic.get("colonnes")
    types_variables = diagnostic.get("types_variables", {})

    if not isinstance(colonnes, list) or not colonnes:
        raise ValueError(
            "Le diagnostic ne contient aucune colonne exploitable."
        )

    lignes_schema = ["Table : logements", "", "Colonnes du dataset :"]

    for colonne in colonnes:
        type_colonne = types_variables.get(
            colonne,
            "type inconnu"
        )

        lignes_schema.append(
            f"- {colonne} : {type_colonne}"
        )

    est_dpe = (
        "etiquette_dpe" in colonnes
        and (
            "conso_5_usages_par_m2_ep" in colonnes
            or "conso_5_usages_ep" in colonnes
        )
    )

    regles_dpe = []

    if est_dpe:
        regles_dpe.append(
            "Le dataset contient des données de diagnostic énergétique DPE."
        )

        if "etiquette_dpe" in colonnes:
            regles_dpe.append(
                "- Pour filtrer une classe DPE, utilise etiquette_dpe."
            )
            regles_dpe.append(
                "- Pour comparer plusieurs classes DPE, utilise "
                "WHERE etiquette_dpe IN (...) et GROUP BY etiquette_dpe."
            )
            regles_dpe.append(
                "- Chaque classe demandée doit apparaître dans une ligne distincte."
            )

        if "conso_5_usages_par_m2_ep" in colonnes:
            regles_dpe.append(
                "- Pour la consommation énergétique moyenne par m², "
                "utilise AVG(conso_5_usages_par_m2_ep)."
            )

        if "conso_5_usages_ep" in colonnes:
            regles_dpe.append(
                "- conso_5_usages_ep représente la consommation totale "
                "du logement en kWh/an."
            )

        if "surface_habitable_logement" in colonnes:
            regles_dpe.append(
                "- surface_habitable_logement représente la surface en m²."
            )

    schema = "\n".join(lignes_schema)

    if regles_dpe:
        schema += "\n\nRègles spécifiques DPE :\n"
        schema += "\n".join(regles_dpe)

    print("[Agent] Schéma SQL récupéré :")
    print(schema)

    return schema, est_dpe


async def generer_requete_sql(
    client_ollama,
    question,
    erreur=None,
    ancienne_requete=None,
    schema_dataset=None
):

    if not schema_dataset:
        raise ValueError(
            "Le schéma du dataset est obligatoire pour générer le SQL."
        )

    if erreur:
        instruction = f"""
Corrige la requête SQL suivante.

Question de l'utilisateur : {question}

Ancienne requête :
{ancienne_requete}

Erreur rencontrée :
{erreur}

Analyse l'erreur et génère une requête corrigée en utilisant
uniquement les colonnes du schéma fourni.
"""
    else:
        instruction = f"""
Transforme cette question en requête SQL DuckDB :

{question}
"""

    prompt = f"""
Tu es un expert SQL DuckDB chargé d'analyser des datasets
de différents domaines.

SCHÉMA DU DATASET ACTUEL :

{schema_dataset}

Règles obligatoires :

1. Utilise uniquement SELECT ou WITH.
2. Utilise uniquement la table logements.
3. Utilise uniquement les colonnes présentes dans le schéma.
4. N'invente jamais de nom de table ou de colonne.
5. Respecte exactement les noms des colonnes.
6. N'utilise jamais INSERT, UPDATE, DELETE, DROP, ALTER,
   CREATE ou une commande de modification.
7. N'ajoute aucun commentaire SQL.
8. N'ajoute aucun point-virgule à la fin de la requête.
9. Utilise COUNT(*) pour compter les lignes ou les personnes,
   logements, employés, etc.
10. Pour une moyenne, utilise AVG(colonne).
11. Pour une somme, utilise SUM(colonne).
12. Pour un maximum, utilise MAX(colonne).
13. Pour un minimum, utilise MIN(colonne).
14. Respecte tous les filtres, conditions et critères de la question.
15. Ne remplace jamais une colonne demandée par une autre colonne.
16. Si la question concerne plusieurs catégories, groupes ou classes,
    présente les résultats séparément avec GROUP BY lorsque nécessaire.
17. N'utilise pas de colonne qui n'existe pas dans le dataset.
18. Retourne uniquement la requête SQL, sans explication.

{instruction}

Retourne uniquement une requête SQL valide.
"""

    reponse = await asyncio.wait_for(
        client_ollama.chat(
            model=MODEL,
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            options={
                "temperature": 0,
                "num_predict": 300
            },
            stream=False
        ),
        timeout=DELAI_INTERPRETATION
    )

    sql = reponse.message.content.strip()
    sql = sql.replace("```sql", "").replace("```", "").strip()

    debut = sql.upper().find("SELECT")
    debut_with = sql.upper().find("WITH")

    positions = [
        position
        for position in [debut, debut_with]
        if position >= 0
    ]

    if not positions:
        raise ValueError(
            "Ollama n'a pas généré de requête SELECT ou WITH."
        )

    sql = sql[min(positions):].strip()
    sql = sql.rstrip(";").strip()

    return sql


# ==================================================
# 11. EXECUTION SQL AVEC CORRECTION AUTOMATIQUE
# ==================================================

async def executer_sql_avec_correction(
    client_ollama,
    client_mcp,
    question,
    nombre_tentatives=3,
    requete_initiale=None
):

    try:
        schema_dataset, est_dpe = await obtenir_schema_dataset(
            client_mcp
        )

    except Exception as erreur:
        return {
            "statut": "échec",
            "requete": None,
            "resultat": (
                "Impossible de préparer la génération SQL : "
                + str(erreur)
            ),
            "tentatives": 0
        }

    if requete_initiale:
        requete = requete_initiale
    else:
        requete = await generer_requete_sql(
            client_ollama,
            question,
            schema_dataset=schema_dataset
        )

    for tentative in range(1, nombre_tentatives + 1):

        print(f"\n[Tentative {tentative}/{nombre_tentatives}]")
        print("Requête SQL :", requete)

        sortie = await appeler_outil(
            client_mcp,
            "executer_requete_sql",
            {"requete": requete}
        )

        if sortie.startswith((
            "Erreur SQL :",
            "Erreur de l'outil :",
            "Erreur lors de l'exécution :"
        )):

            print("[Agent] Erreur SQL détectée :", sortie)

            if tentative == nombre_tentatives:
                return {
                    "statut": "échec",
                    "requete": requete,
                    "resultat": sortie,
                    "tentatives": tentative
                }

            requete = await generer_requete_sql(
                client_ollama,
                question,
                erreur=sortie,
                ancienne_requete=requete,
                schema_dataset=schema_dataset
            )

            continue

        return {
            "statut": "succès",
            "requete": requete,
            "resultat": sortie,
            "tentatives": tentative
        }

    return {
        "statut": "échec",
        "requete": requete,
        "resultat": "Nombre maximal de tentatives atteint.",
        "tentatives": nombre_tentatives
    }


# ==================================================
# 12. AGENT PRINCIPAL EN MODE CONVERSATION
# ==================================================

async def executer_agent():

    if not SERVEUR_MCP.exists():
        print("Erreur : serveur MCP introuvable.")
        return

    transport = StdioTransport(
        command="python",
        args=[str(SERVEUR_MCP)],
        cwd=str(BASE_DIR)
    )

    client_ollama = AsyncClient()

    print("\n===== DPE INTELLIGENT ANALYST =====")

    try:

        async with Client(transport) as client_mcp:

            outils_mcp = await client_mcp.list_tools()

            outils_ollama, schemas_outils = convertir_outils_mcp(
                outils_mcp
            )

            noms_outils = {
                outil.name for outil in outils_mcp
            }

            print("\n[Agent] Outils MCP disponibles :")
            for nom in sorted(noms_outils):
                print("-", nom)

            print("Connexion MCP réussie.")
            print("Nombre d'outils :", len(outils_mcp))
            print("Modèle :", MODEL)
            print("L'agent est prêt !")

            while True:

                question = input("\nVous : ").strip()

                if question.lower() in ["quitter", "exit", "stop"]:
                    break

                if not question:
                    continue

                appels = await planifier_outils_avec_ia(
                    client_ollama,
                    question,
                    outils_ollama,
                    noms_outils
                )

                if not appels:
                    print(
                        "\nAssistant : Je n'ai pas identifié "
                        "d'opération adaptée à cette demande."
                    )
                    continue

                print("\n[Agent] Plan d'exécution :")

                for appel in appels:
                    print("-", appel["name"])

                resultats = []

                for appel in appels:

                    nom = appel["name"]

                    if nom == "executer_requete_sql":

                        arguments = filtrer_arguments(
                            nom,
                            appel["arguments"],
                            schemas_outils
                        )

                        resultat_sql = await executer_sql_avec_correction(
                            client_ollama,
                            client_mcp,
                            question,
                            nombre_tentatives=3,
                            requete_initiale=arguments.get("requete")
                        )

                        sortie = resultat_sql["resultat"]

                        if resultat_sql["statut"] == "succès":
                            print("[Agent] Requête SQL réussie.")
                        else:
                            print("[Agent] Échec SQL :", sortie)

                    else:

                        arguments = filtrer_arguments(
                            nom,
                            appel["arguments"],
                            schemas_outils
                        )

                        print(f"\n[Agent] Exécution : {nom}")

                        sortie = await appeler_outil(
                            client_mcp,
                            nom,
                            arguments
                        )

                    print("[Agent] Résultat :", sortie)

                    resultats.append({
                        "outil": nom,
                        "resultat": sortie
                    })

                texte_final = await interpreter_resultats(
                    client_ollama,
                    question,
                    resultats
                )

                print("\nAssistant :", texte_final)

    except Exception as erreur:
        print("\nErreur de l'agent :", erreur)


# ==================================================
# 13. DEMARRAGE
# ==================================================

if __name__ == "__main__":

    try:
        asyncio.run(executer_agent())

    except KeyboardInterrupt:
        print("\nAgent arrêté.")
