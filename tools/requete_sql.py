
import duckdb
import pandas as pd

from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

FICHIER_PAR_DEFAUT = (
    BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"
)


# ============================================================
# 1. CHARGEMENT DU DATASET
# ============================================================

def charger_dataset(fichier):
    """Charge un dataset CSV ou Excel."""

    extension = fichier.suffix.lower()

    if extension == ".csv":
        return pd.read_csv(fichier, low_memory=False)

    elif extension in [".xlsx", ".xls"]:
        return pd.read_excel(fichier)

    else:
        raise ValueError(
            "Format non pris en charge. "
            "Utilisez un fichier CSV, XLSX ou XLS."
        )


# ============================================================
# 2. EXECUTION SECURISEE DES REQUETES SQL
# ============================================================

def executer_requete(requete, fichier=None):
    """
    Exécute une seule requête SELECT en lecture seule
    sur le dataset sélectionné.

    Tables disponibles :
    - donnees_dataset : table générique.
    - logements : alias conservé pour les analyses DPE.
    """

    fichier = Path(fichier) if fichier else FICHIER_PAR_DEFAUT

    if not fichier.is_absolute():
        fichier = BASE_DIR / fichier

    if not fichier.exists():
        raise FileNotFoundError(
            f"Le fichier dataset est introuvable : {fichier}"
        )

    if not isinstance(requete, str) or not requete.strip():
        raise ValueError("La requête SQL est vide ou invalide.")

    connexion = None

    try:

        # ----------------------------------------------------
        # Vérification de la requête SQL
        # ----------------------------------------------------

        instructions = duckdb.extract_statements(requete)

        if len(instructions) != 1:
            raise ValueError(
                "Une seule requête SQL est autorisée."
            )

        if instructions[0].type != duckdb.StatementType.SELECT:
            raise PermissionError(
                "Sécurité SQL : seules les requêtes SELECT sont autorisées."
            )

        # ----------------------------------------------------
        # Chargement dynamique du dataset
        # ----------------------------------------------------

        df = charger_dataset(fichier)

        if df.empty:
            raise ValueError(
                "Le dataset est vide. Impossible d'effectuer une analyse."
            )

        # ----------------------------------------------------
        # Connexion DuckDB en mémoire
        # ----------------------------------------------------

        connexion = duckdb.connect(
            database=":memory:",
            config={
                "enable_external_access": "false"
            }
        )

        # ----------------------------------------------------
        # Enregistrement du dataset
        # ----------------------------------------------------

        connexion.register(
            "donnees_dataset",
            df
        )

        # ----------------------------------------------------
        # Création de l'alias pour les anciennes requêtes DPE
        # ----------------------------------------------------

        connexion.execute("""
            CREATE VIEW logements AS
            SELECT * FROM donnees_dataset
        """)

        # ----------------------------------------------------
        # Exécution de la requête
        # ----------------------------------------------------

        resultat = connexion.execute(requete).df()

        return resultat

    finally:

        if connexion is not None:
            connexion.close()


# ============================================================
# 3. TESTS DU MODULE SQL
# ============================================================

def tester_duckdb():

    print("\n===== TEST SQL SUR DATASET DPE =====")

    # Test de l'ancienne table DPE
    requete_dpe = """
        SELECT COUNT(*) AS total_logements
        FROM logements
    """

    resultat_dpe = executer_requete(requete_dpe)

    print("\nNombre total de logements :")
    print(resultat_dpe.to_string(index=False))

    # Test de la nouvelle table générique
    requete_generique = """
        SELECT COUNT(*) AS nombre_lignes
        FROM donnees_dataset
    """

    resultat_generique = executer_requete(requete_generique)

    print("\nNombre total de lignes :")
    print(resultat_generique.to_string(index=False))

    # Test d'une requête avec GROUP BY
    requete_repartition = """
        SELECT etiquette_dpe, COUNT(*) AS effectif
        FROM donnees_dataset
        GROUP BY etiquette_dpe
        ORDER BY etiquette_dpe
    """

    resultat_repartition = executer_requete(requete_repartition)

    print("\nRépartition des classes DPE :")
    print(resultat_repartition.to_string(index=False))

    print("\nTous les tests SQL sont terminés.")


# ============================================================
# 4. EXECUTION
# ============================================================

if __name__ == "__main__":
    tester_duckdb()
