
import asyncio
import json
import time
import unicodedata
import re
from pathlib import Path

import pandas as pd
from tools.analyse import generer_distributions_dataset

from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from ollama import AsyncClient

from agent.agent import (
    BASE_DIR,
    SERVEUR_MCP,
    convertir_outils_mcp,
    planifier_outils_avec_ia,
    filtrer_arguments,
    appeler_outil,
    interpreter_resultats,
    executer_sql_avec_correction
)


# ============================================================
# 1. NORMALISATION DES QUESTIONS
# ============================================================

def normaliser_texte(texte):
    texte = str(texte).lower().strip()
    texte = unicodedata.normalize("NFD", texte)

    texte = "".join(
        caractere
        for caractere in texte
        if unicodedata.category(caractere) != "Mn"
    )

    return texte


def detecter_analyse_complete(question):
    question = normaliser_texte(question)

    expressions = [
        "analyse complete",
        "analyse globale",
        "rapport global",
        "rapport complet",
        "analyse generale",
        "analyse complete du dataset",
        "rapport complet du dataset"
    ]

    return any(
        expression in question
        for expression in expressions
    )


def detecter_demande_visualisation(question):
    """
    Détecte si l'utilisateur demande une visualisation
    et identifie le type de graphique souhaité.
    """

    question = normaliser_texte(question)

    expressions_graphique = [
        "graphique",
        "graphe",
        "diagramme",
        "visualise",
        "visualiser",
        "affiche un graphique",
        "represente graphiquement",
        "courbe",
        "histogramme"
    ]

    demande_graphique = any(
        expression in question
        for expression in expressions_graphique
    )

    if not demande_graphique:
        return None

    if any(
        mot in question
        for mot in ["camembert", "circulaire", "secteurs"]
    ):
        return "pie"

    elif any(
        mot in question
        for mot in ["courbe", "evolution", "ligne"]
    ):
        return "line"

    return "bar"


def detecter_outil_cible(question):
    """
    Identifie les questions DPE précises.
    Les comparaisons entre plusieurs classes utilisent SQL.
    """

    question = normaliser_texte(question)

    # Nettoyage du dataset
    expressions_nettoyage = [
        "nettoie le dataset",
        "nettoyer le dataset",
        "nettoyage du dataset",
        "nettoyer les donnees",
        "nettoyage des donnees",
        "traiter les valeurs manquantes",
        "traitement des valeurs manquantes",
        "remplacer les valeurs manquantes",
        "gerer les valeurs manquantes"
    ]

    if any(
        expression in question
        for expression in expressions_nettoyage
    ):
        return "nettoyer_dataset_mcp"

    # Comparaison de plusieurs classes DPE : priorité au SQL
    classes = re.findall(
        r"\bclasses?\s+([a-g])\b",
        question
    )

    classes += re.findall(
        r"\b(?:et|ou|,)\s*([a-g])\b",
        question
    )

    classes_uniques = set(classes)

    demande_comparaison = (
        len(classes_uniques) >= 2
        and any(
            mot in question
            for mot in [
                "consommation",
                "consomme",
                "performance energetique",
                "cout",
                "emission",
                "surface",
                "compare",
                "comparaison"
            ]
        )
    )

    if demande_comparaison:
        return "executer_requete_sql"


        # Comptage conditionnel des logements selon leur isolation
    if (
        any(
            expression in question
            for expression in [
                "combien de logements",
                "nombre de logements"
            ]
        )
        and "isolation insuffisante" in question
    ):
        return "executer_requete_sql"

        # Consommation énergétique de toutes les classes
    expressions_consommation = [
        "consommation par classe",
        "consommation energetique par classe",
        "consommation moyenne par classe",
        "consommation de chaque classe",
        "consommation energetique moyenne par classe",
        "consommation moyenne pour chaque classe",
        "consommation de toutes les classes",
        "consommation moyenne de toutes les classes"
    ]

    # Détecter les filtres personnalisés
    filtre_personnalise = any(
        expression in question
        for expression in [
            "construits avant",
            "construits apres",
            "construits entre",
            "construits en",
            "surface superieure",
            "surface inferieure",
            "plus de",
            "moins de"
        ]
    )

    if (
        not filtre_personnalise
        and any(
            expression in question
            for expression in expressions_consommation
        )
    ):
        return "obtenir_consommation_par_classe"

        # Consommation énergétique moyenne générale
    expressions_moyenne_generale = [
        "consommation energetique moyenne",
        "consommation moyenne",
        "moyenne de la consommation",
        "moyenne consommation"
    ]

    if (
        any(
            expression in question
            for expression in expressions_moyenne_generale
        )
        and not filtre_personnalise
        and "classe" not in question
    ):
        return "obtenir_statistiques"

    # Répartition des classes DPE
    expressions_repartition = [
        "repartition des classes",
        "repartition dpe",
        "repartition energetique",
        "classe la plus representee",
        "classe dpe la plus representee",
        "classe la plus frequente",
        "nombre de logements par classe",
        "distribution des classes"
    ]

    if any(
        expression in question
        for expression in expressions_repartition
    ):
        return "obtenir_repartition_dpe"

    # Diagnostic du dataset
    expressions_diagnostic = [
        "diagnostic du dataset",
        "diagnostic dataset",
        "valeurs manquantes",
        "valeurs negatives",
        "doublons",
        "nombre de colonnes",
        "combien de colonnes",
        "colonnes contient",
        "qualite du dataset"
    ]

    if any(
        expression in question
        for expression in expressions_diagnostic
    ):
        return "diagnostic_dataset"

    # Corrélations
    expressions_correlations = [
        "correlation",
        "correlations",
        "correlee",
        "correlees",
        "variables correlees",
        "variables les plus correlees",
        "variables les plus correlees a la consommation",
        "variables liees a la consommation",
        "variables sont liees a la consommation",
        "relation entre les variables",
        "relations entre les variables",
        "lien entre consommation et",
        "liens avec la consommation",
        "variables associees a la consommation"
    ]

    if any(
        expression in question
        for expression in expressions_correlations
    ):
        return "obtenir_correlations"

    # Périodes de construction
    expressions_periodes = [
        "periode de construction",
        "periodes de construction",
        "logements par periode",
        "annee de construction"
    ]

    if any(
        expression in question
        for expression in expressions_periodes
    ):
        return "obtenir_logements_par_periode"

    return None


# ============================================================
# 2. LECTURE DES RESULTATS JSON
# ============================================================

def lire_json(resultat):
    try:
        if isinstance(resultat, str):
            return json.loads(resultat)

        return resultat

    except (ValueError, TypeError):
        return resultat


# ============================================================
# 3. FORMATAGE DES PERIODES
# ============================================================

def formater_periodes(resultat_brut):

    try:
        donnees = lire_json(resultat_brut)

        if not donnees:
            return "Aucune période de construction trouvée."

        lignes = [
            "Analyse des périodes de construction :\n"
        ]

        for element in donnees:
            lignes.append(
                f"- {element['periode_construction']} : "
                f"{element['nombre_logements']} logements"
            )

        return "\n".join(lignes)

    except (ValueError, TypeError, KeyError):
        return None


# ============================================================
# 4. FORMATAGE DE LA REPARTITION DPE
# ============================================================

def formater_repartition_dpe(resultat_brut):

    try:
        donnees = lire_json(resultat_brut)

        if not donnees:
            return "Aucune classe DPE trouvée."

        donnees_par_classe = {
            element["classe_dpe"]: int(element["nombre_logements"])
            for element in donnees
        }

        total = sum(donnees_par_classe.values())

        lignes = [
            "Répartition des logements par classe DPE :\n"
        ]

        for classe in "ABCDEFG":

            nombre = donnees_par_classe.get(classe, 0)

            pourcentage = (
                nombre / total * 100 if total else 0
            )

            lignes.append(
                f"- Classe {classe} : {nombre} logements "
                f"({pourcentage:.1f} %)"
            )

        if total:

            maximum = max(
                donnees_par_classe,
                key=donnees_par_classe.get
            )

            minimum = min(
                donnees_par_classe,
                key=donnees_par_classe.get
            )

            lignes.append(
                f"\nTotal : {total} logements"
            )

            lignes.append(
                f"Classe la plus représentée : {maximum}"
            )

            lignes.append(
                f"Classe la moins représentée : {minimum}"
            )

        return "\n".join(lignes)

    except (ValueError, TypeError, KeyError):
        return None


# ============================================================
# 5. FORMATAGE DE LA CONSOMMATION PAR CLASSE
# ============================================================

def formater_consommation_dpe(resultat_brut, question=""):

    try:
        donnees = lire_json(resultat_brut)

        if not donnees:
            return "Aucune donnée de consommation disponible."

        donnees_par_classe = {
            element["etiquette_dpe"]: element
            for element in donnees
        }

        # Détecter une classe précise dans la question
        question_normalisee = normaliser_texte(question)

        classes_demandees = re.findall(
            r"\b(?:classe\s+(?:dpe\s+)?|dpe\s+)([a-g])\b",
            question_normalisee
        )

        classes_uniques = set(classes_demandees)

        # Une seule classe demandée : afficher uniquement cette classe
        if len(classes_uniques) == 1:

            classe = classes_uniques.pop()
            element = donnees_par_classe.get(classe.upper())

            if not element:
                return f"Aucune donnée disponible pour la classe DPE {classe.upper()}."

            return (
                f"Consommation énergétique moyenne des logements "
                f"de classe DPE {classe.upper()} : "
                f"{float(element['mean']):.2f} kWh/m²/an "
                f"({int(element['count'])} logements)."
            )

        # Aucune classe précise ou plusieurs classes : afficher les résultats complets
        lignes = [
            "Consommation énergétique moyenne par classe :\n"
        ]

        for classe in "ABCDEFG":

            element = donnees_par_classe.get(classe)

            if element:

                lignes.append(
                    f"- Classe {classe} : "
                    f"{float(element['mean']):.2f} kWh/m²/an "
                    f"({int(element['count'])} logements)"
                )

        return "\n".join(lignes)

    except (ValueError, TypeError, KeyError) as erreur:
        return f"Erreur lors du formatage de la consommation : {erreur}"

# ============================================================
# 6. FORMATAGE DES STATISTIQUES
# ============================================================


def formater_statistiques(resultat_brut):

    try:
        donnees = lire_json(resultat_brut)

        if isinstance(donnees, pd.DataFrame):
            donnees = donnees.to_dict(orient="records")

        if not isinstance(donnees, list) or not donnees:
            return "Aucune statistique numérique disponible."

        statistiques = {
            element["index"]: element
            for element in donnees
            if isinstance(element, dict) and "index" in element
        }

        if "mean" not in statistiques:
            return "Les statistiques ne sont pas disponibles."

        lignes = ["ANALYSE STATISTIQUE DU DATASET"]

        indicateurs = [
            ("count", "Nombre de valeurs"),
            ("mean", "Moyenne"),
            ("std", "Écart-type"),
            ("min", "Minimum"),
            ("25%", "Premier quartile"),
            ("50%", "Médiane"),
            ("75%", "Troisième quartile"),
            ("max", "Maximum")
        ]

        colonnes = [
            colonne
            for colonne in statistiques["mean"]
            if colonne != "index"
        ]

        for colonne in colonnes:

            lignes.append(f"\n{colonne} :")

            for cle, libelle in indicateurs:

                if cle not in statistiques:
                    continue

                valeur = statistiques[cle].get(colonne)

                if valeur is None:
                    continue

                try:
                    valeur = float(valeur)

                    if cle == "count":
                        valeur_formatee = str(int(valeur))
                    else:
                        valeur_formatee = f"{valeur:.2f}"

                    lignes.append(
                        f"- {libelle} : {valeur_formatee}"
                    )

                except (ValueError, TypeError):
                    continue

        return "\n".join(lignes)

    except (ValueError, TypeError, KeyError, AttributeError) as erreur:

        print("[Erreur formatage statistiques]", erreur)

        return None



# ============================================================
# 7. FORMATAGE DU DIAGNOSTIC
# ============================================================

def formater_diagnostic(resultat_brut):

    try:
        donnees = lire_json(resultat_brut)

        nombre_doublons = donnees.get(
            "nombre_doublons",
            donnees.get("doublons", "Non disponible")
        )

        lignes = [
            "DIAGNOSTIC DU DATASET\n",
            f"- Nombre de lignes : {donnees['nombre_lignes']}",
            f"- Nombre de colonnes : {donnees['nombre_colonnes']}",
            f"- Nombre de doublons : {nombre_doublons}"
        ]

        manquantes = donnees.get("valeurs_manquantes", {})

        lignes.append("\nValeurs manquantes :")

        if manquantes:

            for colonne, nombre in manquantes.items():
                lignes.append(
                    f"- {colonne} : {nombre}"
                )

        else:
            lignes.append("- Aucune")

        negatives = donnees.get("valeurs_negatives", {})

        lignes.append("\nValeurs négatives :")

        if negatives:

            for colonne, nombre in negatives.items():
                lignes.append(
                    f"- {colonne} : {nombre}"
                )

        else:
            lignes.append("- Aucune")

        return "\n".join(lignes)

    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError
    ):
        return None


# ============================================================
# 8. FORMATAGE DES CORRELATIONS
# ============================================================

def formater_correlations(resultat_brut):

    try:
        donnees = lire_json(resultat_brut)

        if not donnees:
            return (
                "ANALYSE DES CORRÉLATIONS\n\n"
                "Aucune corrélation disponible."
            )

        lignes = [
            "ANALYSE DES CORRÉLATIONS\n"
        ]

        nombre_correlations = 0

        for element in donnees:

            valeur = element.get("correlation")

            # Ignorer les valeurs manquantes
            if valeur is None:
                continue

            correlation = float(valeur)

            if pd.isna(correlation):
                continue

            if abs(correlation) >= 0.7:
                force = "forte"
            elif abs(correlation) >= 0.4:
                force = "modérée"
            else:
                force = "faible"

            sens = (
                "positive" if correlation > 0
                else "négative" if correlation < 0
                else "nulle"
            )

            lignes.append(
                f"- {element['variable_1']} / "
                f"{element['variable_2']} : "
                f"{correlation:+.2f} ({force} {sens})"
            )

            nombre_correlations += 1

        if nombre_correlations == 0:
            lignes.append(
                "Aucune corrélation numérique exploitable."
            )
        else:
            lignes.append(
                "\nAttention : une corrélation ne démontre "
                "pas une relation de causalité."
            )

        return "\n".join(lignes)

    except (ValueError, TypeError, KeyError) as erreur:

        return (
            "Erreur lors du formatage des corrélations : "
            f"{erreur}"
        )


# ============================================================
# 9. RAPPORT GLOBAL DPE
# ============================================================

def formater_analyse_complete(resultats):

    resultats_par_outil = {
        element["outil"]: element["resultat"]
        for element in resultats
    }

    formateurs = {
    "obtenir_statistiques": formater_statistiques,
    "obtenir_repartition_dpe": formater_repartition_dpe,
    "obtenir_consommation_par_classe": formater_consommation_dpe,
    "obtenir_logements_par_periode": formater_periodes,
    "diagnostic_dataset": formater_diagnostic,
    "obtenir_correlations": formater_correlations
}

    sections = []

    for nom_outil, formateur in formateurs.items():

        if nom_outil not in resultats_par_outil:
            sections.append(
                f"{nom_outil} : résultat indisponible."
            )
            continue

        try:
            contenu = formateur(
                resultats_par_outil[nom_outil]
            )

            if contenu:
                sections.append(contenu)
            else:
                sections.append(
                    f"{nom_outil} : aucun résultat exploitable."
                )

        except Exception as erreur:

            sections.append(
                f"Erreur lors du formatage de {nom_outil} : {erreur}"
            )

    if not sections:
        return None

    conclusion = """
CONCLUSION

L'analyse permet d'identifier les caractéristiques générales
des logements, leur répartition énergétique et les différences
de consommation entre les classes DPE.
"""

    return (
        "RAPPORT GLOBAL DU DATASET DPE\n\n"
        + "\n\n".join(sections)
        + "\n\n"
        + conclusion
    )


# ============================================================
# 10. VERIFICATION DU TYPE DE DATASET
# ============================================================

def verifier_dataset_dpe(fichier):
    """
    Détecte si un dataset est un dataset DPE.
    Accepte les fichiers CSV et Excel.
    """

    try:
        fichier = Path(fichier)
        extension = fichier.suffix.lower()

        if extension == ".csv":
            df = pd.read_csv(fichier, nrows=0)

        elif extension in [".xlsx", ".xls"]:
            df = pd.read_excel(fichier, nrows=0)

        else:
            return False

        colonnes = [
            str(colonne).strip().lower()
            for colonne in df.columns
        ]

        return "etiquette_dpe" in colonnes

    except Exception as erreur:
        print(
            "[Agent] Erreur de détection du dataset DPE :",
            erreur
        )
        return False


# ============================================================
# 11. TRAITEMENT PRINCIPAL
# ============================================================

async def traiter_question_detaillee_async(question, fichier=None):

    debut_total = time.perf_counter()

    details = {
        "plan": [],
        "operations": [],
        "requete_sql": None,
        "resultats": [],
        "reponse": "",
        "duree": 0,
        "erreur": None,
        "visualisation": None,
        "graphiques": []
    }

    if not SERVEUR_MCP.exists():

        details["erreur"] = "Serveur MCP introuvable."
        details["reponse"] = details["erreur"]

        return details

    if fichier is None:

        fichier = (
            BASE_DIR
            / "data"
            / "dpe_villeurbanne_nettoye.csv"
        )

    else:

        fichier = Path(fichier)

        if not fichier.is_absolute():
            fichier = BASE_DIR / fichier

    fichier = fichier.resolve()

    if not fichier.exists():

        details["erreur"] = f"Dataset introuvable : {fichier}"
        details["reponse"] = details["erreur"]

        return details

    dataset_dpe = verifier_dataset_dpe(fichier)

    transport = StdioTransport(
    command="python",
    args=[
        "-m",
        "mcp_server.server",
        str(fichier)
    ],
    cwd=str(BASE_DIR)
  )

    client_ollama = AsyncClient()

    try:

        async with Client(transport) as client_mcp:

            outils_mcp = await client_mcp.list_tools()

            outils_ollama, schemas_outils = convertir_outils_mcp(
                outils_mcp
            )

            noms_outils = {
                outil.name for outil in outils_mcp
            }

            # --------------------------------------------
            # PLANIFICATION
            # --------------------------------------------

            appels = await planifier_outils_avec_ia(
                client_ollama,
                question,
                outils_ollama,
                noms_outils
            )

            # --------------------------------------------
            # CORRECTION DU PLAN
            # --------------------------------------------

            analyse_complete = detecter_analyse_complete(question)

            outil_cible = detecter_outil_cible(question)

            type_graphique = detecter_demande_visualisation(question)

            print(
                "[Agent] Type de graphique détecté :",
                type_graphique
            )

            # --------------------------------------------
            # ANALYSE COMPLETE
            # --------------------------------------------

            if analyse_complete:

                if dataset_dpe:

                    # Analyse complète spécialisée DPE
                    outils_analyse_complete = [
                        "diagnostic_dataset",
                        "obtenir_statistiques",
                        "obtenir_repartition_dpe",
                        "obtenir_consommation_par_classe",
                        "obtenir_correlations"
                    ]

                else:

                    # Analyse complète générique
                    outils_analyse_complete = [
                        "diagnostic_dataset",
                        "obtenir_statistiques",
                        "obtenir_correlations"
                    ]

                appels = [
                    {
                        "name": nom,
                        "arguments": {}
                    }
                    for nom in outils_analyse_complete
                    if nom in noms_outils
                ]

                print(
                    "\n[Agent] Analyse complète :",
                    "DPE" if dataset_dpe else "Dataset générique"
                )

            # --------------------------------------------
            # QUESTION CIBLEE DPE
            # --------------------------------------------

            elif (
                dataset_dpe
                and outil_cible
                and outil_cible in noms_outils
            ):

                appels = [
                    {
                        "name": outil_cible,
                        "arguments": {}
                    }
                ]

                print(
                    "\n[Agent] Question ciblée :",
                    outil_cible
                )

            # --------------------------------------------
            # DETECTION DE LA VISUALISATION DPE
            # --------------------------------------------

            if (
                dataset_dpe
                and type_graphique
                and any(
                    appel["name"] == "obtenir_repartition_dpe"
                    for appel in appels
                )
            ):

                details["visualisation"] = {
                    "type": type_graphique,
                    "titre": "Nombre de logements par classe énergétique"
                }

            print(
                "[Agent] Métadonnées visualisation :",
                details["visualisation"]
            )

            # --------------------------------------------
            # PLAN D'EXECUTION
            # --------------------------------------------

            details["plan"] = [
                appel["name"] for appel in appels
            ]

            print("\n[Agent] Dataset :", fichier.name)

            print(
                "[Agent] Plan d'exécution :",
                details["plan"]
            )

            if not appels:

                details["reponse"] = (
                    "Je n'ai pas identifié d'opération adaptée "
                    "à cette demande. Reformule ta question en "
                    "précisant la variable ou l'analyse souhaitée."
                )

                return details

            # --------------------------------------------
            # EXECUTION DES OUTILS
            # --------------------------------------------

            for appel in appels:

                nom_outil = appel["name"]

                operation = {
                    "nom": nom_outil,
                    "statut": "En cours",
                    "duree": None
                }

                details["operations"].append(operation)

                print(
                    f"\n[Agent] Exécution de {nom_outil}"
                )

                arguments = filtrer_arguments(
                    nom_outil,
                    appel.get("arguments", {}),
                    schemas_outils
                )

                debut = time.perf_counter()

                if nom_outil == "executer_requete_sql":

                    resultat_sql = await executer_sql_avec_correction(
                        client_ollama,
                        client_mcp,
                        question,
                        nombre_tentatives=3,
                        requete_initiale=arguments.get("requete")
                    )

                    sortie = resultat_sql["resultat"]

                    details["requete_sql"] = resultat_sql.get(
                        "requete"
                    )

                    if resultat_sql["statut"] == "échec":

                        operation["statut"] = "Échec"

                        details["erreur"] = str(sortie)

                        details["reponse"] = (
                            "La requête SQL a échoué après "
                            f"{resultat_sql['tentatives']} tentatives.\n"
                            f"{sortie}"
                        )

                        operation["duree"] = round(
                            time.perf_counter() - debut,
                            2
                        )

                        return details

                else:

                    sortie = await appeler_outil(
                        client_mcp,
                        nom_outil,
                        arguments
                    )

                    if isinstance(sortie, str) and sortie.startswith((
                        "Erreur de l'outil :",
                        "Erreur lors de l'exécution :"
                    )):

                        operation["statut"] = "Échec"

                        details["erreur"] = sortie

                        details["reponse"] = (
                            f"L'opération {nom_outil} a échoué.\n"
                            f"{sortie}"
                        )

                        operation["duree"] = round(
                            time.perf_counter() - debut,
                            2
                        )

                        return details

                operation["duree"] = round(
                    time.perf_counter() - debut,
                    2
                )

                operation["statut"] = "Réussi"

                print("[Agent] Résultat :", sortie)

                print(
                    f"[Agent] Durée : {operation['duree']} secondes"
                )

                details["resultats"].append({
                    "outil": nom_outil,
                    "resultat": sortie
                })

                       
            
            # --------------------------------------------
            # FORMATAGE DE LA REPONSE
            # --------------------------------------------

            resultats = details.get("resultats", [])

            if resultats:

                # Rapport complet réservé au dataset DPE
                if dataset_dpe and analyse_complete:

                    resultat_direct = formater_analyse_complete(
                        resultats
                    )

                    if resultat_direct:
                        details["reponse"] = resultat_direct

                else:

                    # Formateurs communs à tous les datasets
                    formateurs = {
                        "obtenir_statistiques": formater_statistiques,
                        "diagnostic_dataset": formater_diagnostic,
                        "obtenir_correlations": formater_correlations
                    }

                    # Formateurs spécifiques au dataset DPE
                    if dataset_dpe:

                        formateurs.update({
                            "obtenir_repartition_dpe": formater_repartition_dpe,
                            "obtenir_consommation_par_classe": formater_consommation_dpe,
                            "obtenir_logements_par_periode": formater_periodes
                        })

                    sections = []

                    for element in resultats:

                        nom = element["outil"]
                        brut = element["resultat"]

                        if nom not in formateurs:
                            continue

                        if nom == "obtenir_consommation_par_classe":

                            resultat_direct = formater_consommation_dpe(
                                brut,
                                question
                            )

                        else:

                            resultat_direct = formateurs[nom](brut)

                        if resultat_direct:
                            sections.append(resultat_direct)

                    if sections:

                        details["reponse"] = "\n\n".join(sections)



            # --------------------------------------------
            # VISUALISATION GENERIQUE
            # --------------------------------------------

            if "generer_graphiques_dataset" in details["plan"]:

                print(
                    "\n[Agent] Génération des graphiques du dataset..."
                )

                try:

                    details["graphiques"] = generer_distributions_dataset(
                        str(fichier)
                    )

                    details["visualisation"] = {
                        "type": "distributions",
                        "titre": "Distribution des variables du dataset"
                    }

                    details["reponse"] = (
                        f"J'ai généré {len(details['graphiques'])} "
                        "graphiques pour les différentes variables "
                        "du dataset."
                    )

                except Exception as erreur_graphique:

                    details["erreur"] = str(erreur_graphique)

                    details["reponse"] = (
                        "Une erreur est survenue pendant la génération "
                        f"des graphiques : {erreur_graphique}"
                    )



            # --------------------------------------------
            # POUR IRIS ET LES AUTRES DATASETS
            # --------------------------------------------

            if not details["reponse"]:

                details["reponse"] = await interpreter_resultats(
                    client_ollama,
                    question,
                    details["resultats"]
                )

    except Exception as erreur:

        print("[Erreur Agent]", erreur)

        details["erreur"] = str(erreur)

        details["reponse"] = (
            f"Erreur de traitement : {erreur}"
        )

    finally:

        details["duree"] = round(
            time.perf_counter() - debut_total,
            2
        )

        print(
            f"\n[TEMPS TOTAL] {details['duree']} secondes"
        )

    return details


# ============================================================
# 12. FONCTIONS COMPATIBLES AVEC L'ANCIEN CODE
# ============================================================

async def traiter_question_async(question, fichier=None):

    details = await traiter_question_detaillee_async(
        question,
        fichier
    )

    return details["reponse"]


def traiter_question_detaillee(question, fichier=None):

    return asyncio.run(
        traiter_question_detaillee_async(
            question,
            fichier
        )
    )


def traiter_question(question, fichier=None):

    return asyncio.run(
        traiter_question_async(
            question,
            fichier
        )
    )
