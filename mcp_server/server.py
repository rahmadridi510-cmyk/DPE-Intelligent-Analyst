
import sys
import json
from pathlib import Path

from tools.analyse import generer_distributions_dataset
import pandas as pd
from fastmcp import FastMCP


# ============================================================
# 1. CHEMIN DU PROJET
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE_DIR))


# ============================================================
# 2. IMPORTS
# ============================================================

from tools.analyse import (
    charger_donnees,
    obtenir_statistiques as fonction_statistiques,
    obtenir_diagnostic,
    obtenir_distributions as fonction_distributions,
    obtenir_correlations as fonction_correlations,
    obtenir_repartition_dpe as fonction_repartition_dpe,
    obtenir_consommation_par_classe as fonction_consommation,
    obtenir_logements_par_periode as fonction_periodes,
)

from tools.nettoyage import (
    nettoyer_donnees,
    sauvegarder_donnees,
)

from tools.requete_sql import executer_requete


# ============================================================
# 3. CONFIGURATION
# ============================================================

if len(sys.argv) > 1:

    FICHIER_DATASET = Path(sys.argv[1])

    if not FICHIER_DATASET.is_absolute():
        FICHIER_DATASET = BASE_DIR / FICHIER_DATASET

else:

    FICHIER_DATASET = (
        BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"
    )

FICHIER_DATASET = FICHIER_DATASET.resolve()

mcp = FastMCP("Intelligent Data Analyst")


# ============================================================
# 4. FONCTIONS UTILITAIRES
# ============================================================

def convertir_resultat(resultat):
    """Convertit les résultats en texte JSON."""

    if isinstance(resultat, pd.DataFrame):

        return resultat.to_json(
            orient="records",
            force_ascii=False,
            date_format="iso"
        )

    if isinstance(resultat, pd.Series):

        return resultat.to_json(
            force_ascii=False
        )

    if isinstance(resultat, (dict, list, tuple)):

        return json.dumps(
            resultat,
            ensure_ascii=False,
            default=str
        )

    return str(resultat)


def obtenir_colonnes_dataset():
    """Retourne les colonnes du dataset actuellement utilisé."""

    df = charger_donnees(FICHIER_DATASET)

    return df.columns.tolist()


def verifier_colonnes(colonnes_requises):
    """Vérifie la présence des colonnes nécessaires."""

    colonnes = obtenir_colonnes_dataset()

    manquantes = [
        colonne
        for colonne in colonnes_requises
        if colonne not in colonnes
    ]

    if manquantes:

        return (
            False,
            "Colonnes nécessaires absentes : "
            + ", ".join(manquantes)
        )

    return True, ""


def est_dataset_dpe():
    """Vérifie si le dataset contient les données DPE."""

    colonnes = obtenir_colonnes_dataset()

    return "etiquette_dpe" in colonnes


# ============================================================
# 5. DIAGNOSTIC
# ============================================================

@mcp.tool()
def diagnostic_dataset() -> str:
    """Analyse la structure et la qualité du dataset."""

    return convertir_resultat(
        obtenir_diagnostic(str(FICHIER_DATASET))
    )


# ============================================================
# 6. STATISTIQUES
# ============================================================

@mcp.tool()
def obtenir_statistiques() -> str:
    """Calcule les statistiques descriptives du dataset."""

    return convertir_resultat(
        fonction_statistiques(str(FICHIER_DATASET))
    )


# ============================================================
# 7. DISTRIBUTIONS
# ============================================================

@mcp.tool()
def obtenir_distributions(
    colonne: str,
    limite: int = 20
) -> str:
    """Calcule la distribution des valeurs d'une colonne."""

    try:

        return convertir_resultat(
            fonction_distributions(
                str(FICHIER_DATASET),
                colonne,
                limite
            )
        )

    except Exception as erreur:

        return f"Erreur lors du calcul de la distribution : {erreur}"


# ============================================================
# 8. REPARTITION DPE
# ============================================================

@mcp.tool()
def obtenir_repartition_dpe() -> str:
    """Calcule la répartition des logements par classe DPE."""

    valide, message = verifier_colonnes([
        "etiquette_dpe"
    ])

    if not valide:
        return message

    return convertir_resultat(
        fonction_repartition_dpe(str(FICHIER_DATASET))
    )


# ============================================================
# 9. CONSOMMATION PAR CLASSE
# ============================================================

@mcp.tool()
def obtenir_consommation_par_classe() -> str:
    """Calcule la consommation énergétique moyenne par classe DPE."""

    valide, message = verifier_colonnes([
        "etiquette_dpe",
        "conso_5_usages_par_m2_ep"
    ])

    if not valide:
        return message

    return convertir_resultat(
        fonction_consommation(str(FICHIER_DATASET))
    )


# ============================================================
# 10. CORRELATIONS
# ============================================================

@mcp.tool()
def obtenir_correlations() -> str:
    """Calcule les corrélations entre les variables numériques."""

    return convertir_resultat(
        fonction_correlations(str(FICHIER_DATASET))
    )


# ============================================================
# 11. LOGEMENTS PAR PERIODE
# ============================================================

@mcp.tool()
def obtenir_logements_par_periode() -> str:
    """Calcule le nombre de logements par période de construction."""

    valide, message = verifier_colonnes([
        "annee_construction"
    ])

    if not valide:
        return message

    return convertir_resultat(
        fonction_periodes(str(FICHIER_DATASET))
    )


# ============================================================
# 12. NETTOYAGE GENERIQUE
# ============================================================

@mcp.tool()
def nettoyer_dataset_mcp() -> str:
    """
    Nettoie le dataset actuellement utilisé,
    puis sauvegarde une nouvelle copie.
    """

    global FICHIER_DATASET

    try:

         # Conserver le chemin du fichier original
        fichier_source = FICHIER_DATASET

        # Charger le dataset
        df = charger_donnees(str(fichier_source))

        # Diagnostic avant nettoyage
        lignes_avant = len(df)
        doublons_avant = int(df.duplicated().sum())
        manquantes_avant = int(df.isna().sum().sum())

        # Nettoyer les données
        df_nettoye = nettoyer_donnees(df)

        # Définir le format de sortie
        extension = FICHIER_DATASET.suffix.lower()

        if extension == ".xls":
            extension = ".xlsx"

        # Créer un nouveau fichier sans écraser la source
        fichier_nettoye = (
            FICHIER_DATASET.parent
            / f"{FICHIER_DATASET.stem}_nettoye_agent{extension}"
        )

        # Sauvegarder le dataset nettoyé
        fichier_nettoye = sauvegarder_donnees(
            df_nettoye,
            fichier_nettoye
        )

        # Mettre à jour le dataset utilisé par les outils MCP
        FICHIER_DATASET = fichier_nettoye.resolve()

        resultat = {

            "message": "Nettoyage terminé avec succès.",

            "fichier_source": str(fichier_source),

            "fichier_nettoye": str(FICHIER_DATASET),

            "lignes_avant": lignes_avant,

            "lignes_apres": len(df_nettoye),

            "colonnes": len(df_nettoye.columns),

            "doublons_avant": doublons_avant,

            "doublons_apres": int(
                df_nettoye.duplicated().sum()
            ),

            "valeurs_manquantes_avant": manquantes_avant,

            "valeurs_manquantes_apres": int(
                df_nettoye.isna().sum().sum()
            )
        }

        return convertir_resultat(resultat)

    except Exception as erreur:

        return f"Erreur pendant le nettoyage : {erreur}"


# ============================================================
# 13. REQUETES SQL
# ============================================================

@mcp.tool()
def executer_requete_sql(requete: str) -> str:
    """Exécute une requête SQL SELECT ou WITH sur le dataset."""

    try:

        resultat = executer_requete(
            requete,
            fichier=str(FICHIER_DATASET)
        )

        return convertir_resultat(resultat)

    except Exception as erreur:

        return f"Erreur SQL : {erreur}"


# ============================================================
# 14. DEMARRAGE DU SERVEUR MCP
# ============================================================

if __name__ == "__main__":

    mcp.run()

@mcp.tool()
def generer_graphiques_dataset() -> str:
    """
    Génère les graphiques de distribution de toutes les variables.
    """

    try:
        graphiques = generer_distributions_dataset(
            str(FICHIER_DATASET)
        )

        # Retourner uniquement les informations descriptives.
        # Les figures Plotly seront affichées par Streamlit.
        resultat = [
            {
                "colonne": graphique["colonne"],
                "type": graphique["type"]
            }
            for graphique in graphiques
        ]

        return convertir_resultat(resultat)

    except Exception as erreur:
        return f"Erreur lors de la génération des graphiques : {erreur}"