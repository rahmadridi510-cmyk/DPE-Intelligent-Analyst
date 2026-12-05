
import sys
import json
import hashlib
from pathlib import Path

import streamlit as st
import pandas as pd
import plotly.express as px


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from agent.service import traiter_question_detaillee


st.set_page_config(
    page_title="Intelligent Data Analyst",
    page_icon="📊",
    layout="wide"
)


# ============================================================
# DATASETS DISPONIBLES
# ============================================================

DATASETS_DISPONIBLES = {
    "DPE Villeurbanne": (
        BASE_DIR / "data" / "dpe_villeurbanne.csv"
    )
}

DOSSIER_UPLOADS = BASE_DIR / "data" / "uploads"
DOSSIER_UPLOADS.mkdir(parents=True, exist_ok=True)


# ============================================================
# CHARGEMENT CSV ET EXCEL
# ============================================================

@st.cache_data
def charger_donnees(chemin):

    fichier = Path(chemin)
    extension = fichier.suffix.lower()

    if extension == ".csv":
        return pd.read_csv(fichier, low_memory=False)

    elif extension in [".xlsx", ".xls"]:
        return pd.read_excel(fichier)

    else:
        raise ValueError(
            "Format non supporté. Utilisez CSV, XLSX ou XLS."
        )


# ============================================================
# SAUVEGARDE DU FICHIER IMPORTE
# ============================================================

def sauvegarder_fichier_importe(fichier):

    nom_fichier = Path(fichier.name).name
    extension = Path(nom_fichier).suffix.lower()

    if extension not in [".csv", ".xlsx", ".xls"]:
        raise ValueError(
            "Veuillez importer un fichier CSV ou Excel."
        )

    contenu = fichier.getvalue()

    empreinte = hashlib.sha256(contenu).hexdigest()[:16]

    nom_sans_extension = Path(nom_fichier).stem

    nom_final = (
        f"{nom_sans_extension}_{empreinte}{extension}"
    )

    chemin = DOSSIER_UPLOADS / nom_final

    if not chemin.exists():
        chemin.write_bytes(contenu)

    return chemin.resolve(), empreinte


# ============================================================
# DETECTION DU TYPE DE DATASET
# ============================================================

def detecter_dataset_dpe(df):

    colonnes = [
        str(colonne).strip().lower()
        for colonne in df.columns
    ]

    return "etiquette_dpe" in colonnes


# ============================================================
# SIDEBAR : CHOIX DU DATASET
# ============================================================

st.sidebar.title("📂 Gestion des datasets")

st.sidebar.subheader("Dataset disponible")

nom_dataset = st.sidebar.selectbox(
    "Choisir un dataset",
    list(DATASETS_DISPONIBLES.keys())
)

st.sidebar.divider()

st.sidebar.subheader("Importer un dataset")

fichier_importe = st.sidebar.file_uploader(
    "Importer un fichier CSV ou Excel",
    type=["csv", "xlsx", "xls"],
    help="Formats acceptés : CSV, XLSX et XLS."
)


# ============================================================
# DETERMINER LE DATASET ACTIF
# ============================================================

try:

    if fichier_importe is not None:

        chemin_importe, empreinte = sauvegarder_fichier_importe(
            fichier_importe
        )

        nouvelle_cle = f"upload:{empreinte}"

        # Conserver le fichier nettoyé après un nettoyage
        # tant que le même fichier importé reste sélectionné.
        if (
            st.session_state.get("dataset_source_key")
            == nouvelle_cle
            and st.session_state.get("dataset_path")
            and Path(
                st.session_state.dataset_path
            ).exists()
        ):

            chemin_actif = Path(
                st.session_state.dataset_path
            )

        else:

            chemin_actif = chemin_importe

        nom_actif = Path(fichier_importe.name).name

    else:

        chemin_actif = DATASETS_DISPONIBLES[nom_dataset]

        nouvelle_cle = f"builtin:{nom_dataset}"

        nom_actif = nom_dataset

except Exception as erreur:

    st.sidebar.error(
        f"Erreur lors de l'importation : {erreur}"
    )

    st.stop()


# ============================================================
# REINITIALISATION SI LE DATASET CHANGE
# ============================================================

if (
    st.session_state.get("dataset_source_key")
    != nouvelle_cle
):

    st.session_state.dataset_source_key = nouvelle_cle

    st.session_state.dataset_path = str(
        chemin_actif.resolve()
    )

    st.session_state.dataset_actuel = nom_actif

    st.session_state.messages = []

else:

    # Conserver le chemin éventuellement modifié par le nettoyage
    if not st.session_state.get("dataset_path"):
        st.session_state.dataset_path = str(
            chemin_actif.resolve()
        )


DATASET = Path(
    st.session_state.dataset_path
).resolve()


# ============================================================
# CHARGEMENT DU DATASET ACTIF
# ============================================================

try:

    df = charger_donnees(str(DATASET))

    if df.empty:
        st.error("Le dataset importé est vide.")
        st.stop()

except Exception as erreur:

    st.error(
        f"Erreur de chargement du dataset : {erreur}"
    )

    st.stop()


# Détection automatique du type de dataset
est_dataset_dpe = detecter_dataset_dpe(df)


# ============================================================
# FONCTIONS D'AFFICHAGE
# ============================================================

def afficher_resultat_brut(resultat):
    """Affiche un résultat JSON ou tabulaire."""

    if isinstance(resultat, (dict, list)):
        donnees = resultat

    else:

        try:
            donnees = json.loads(resultat)

        except (ValueError, TypeError):
            st.code(str(resultat), language="text")
            return

    if isinstance(donnees, list):

        if donnees and isinstance(donnees[0], dict):

            st.dataframe(
                pd.DataFrame(donnees),
                use_container_width=True
            )

        else:
            st.write(donnees)

    elif isinstance(donnees, dict):

        st.json(donnees)

    else:
        st.write(donnees)


# ============================================================
# RECUPERATION DU FICHIER NETTOYE
# ============================================================

def recuperer_fichier_nettoye(details):

    for element in details.get("resultats", []):

        if element.get("outil") == "nettoyer_dataset_mcp":

            resultat = element.get("resultat")

            if isinstance(resultat, str):

                try:
                    resultat = json.loads(resultat)

                except (ValueError, TypeError):
                    return None

            if isinstance(resultat, dict):

                chemin = resultat.get("fichier_nettoye")

                if chemin and Path(chemin).exists():

                    return str(
                        Path(chemin).resolve()
                    )

    return None


# ============================================================
# AFFICHAGE DES DETAILS DE L'AGENT
# ============================================================

def afficher_details_agent(details):

    if not isinstance(details, dict):

        st.info(
            "Les détails d'exécution ne sont pas disponibles."
        )

        return

    # PLAN
    st.markdown("#### 🧠 Plan d'exécution")

    plan = details.get("plan", [])

    if isinstance(plan, dict):

        plan = plan.get(
            "outils",
            plan.get("operations", [])
        )

    if isinstance(plan, str):
        plan = [plan]

    if plan:

        for numero, element in enumerate(plan, start=1):

            if isinstance(element, dict):

                nom = (
                    element.get("name")
                    or element.get("nom")
                    or element.get("outil")
                    or element.get("tool")
                    or "Outil non identifié"
                )

            else:
                nom = str(element)

            st.markdown(f"**{numero}.** `{nom}`")

    else:

        st.info(
            "Aucun outil n'a été enregistré dans le plan."
        )

    # OPERATIONS
    st.markdown("#### ⚙️ Opérations réalisées")

    operations = details.get("operations", [])

    if isinstance(operations, dict):
        operations = [operations]

    if operations:

        for numero, operation in enumerate(
            operations,
            start=1
        ):

            if not isinstance(operation, dict):
                st.write(f"{numero}. {operation}")
                continue

            nom = (
                operation.get("nom")
                or operation.get("outil")
                or operation.get("name")
                or operation.get("tool")
                or "Opération"
            )

            statut = operation.get(
                "statut",
                operation.get("status", "Terminé")
            )

            duree = operation.get(
                "duree",
                operation.get("duration")
            )

            statut_normalise = str(statut).lower()

            if statut_normalise in [
                "réussi",
                "reussi",
                "success",
                "ok"
            ]:

                icone = "✅"

            elif statut_normalise in [
                "échec",
                "echec",
                "failed",
                "error"
            ]:

                icone = "❌"

            else:
                icone = "⏳"

            try:

                temps = (
                    f" — {float(duree):.2f} seconde(s)"
                    if duree is not None
                    else ""
                )

            except (ValueError, TypeError):

                temps = ""

            st.write(
                f"{icone} **{nom}** — {statut}{temps}"
            )

    else:

        st.info(
            "Aucune opération détaillée enregistrée."
        )

    # SQL
    requete = details.get("requete_sql")

    if requete:

        with st.expander("🗄️ Voir la requête SQL"):

            st.code(
                str(requete),
                language="sql"
            )

    # RESULTATS
    resultats = details.get("resultats", [])

    if isinstance(resultats, dict):
        resultats = [resultats]

    if resultats:

        with st.expander("📊 Voir les résultats détaillés"):

            for element in resultats:

                if isinstance(element, dict):

                    outil = (
                        element.get("outil")
                        or element.get("nom")
                        or element.get("name")
                        or "Résultat"
                    )

                    resultat = element.get(
                        "resultat",
                        element.get("result")
                    )

                    st.markdown(
                        f"**Résultat : `{outil}`**"
                    )

                    if resultat is not None:
                        afficher_resultat_brut(resultat)

                    else:
                        st.write(element)

                else:
                    afficher_resultat_brut(element)

                st.divider()

    # ERREUR
    erreur = details.get("erreur")

    if erreur:
        st.error(f"Erreur : {erreur}")

    # DUREE
    duree = details.get("duree")

    if duree is not None:

        try:

            st.caption(
                "Temps total de traitement : "
                f"{float(duree):.2f} secondes"
            )

        except (ValueError, TypeError):
            pass


# ============================================================
# VISUALISATION DPE
# ============================================================

def afficher_visualisation(details):

    if not isinstance(details, dict):
        return

    visualisation = details.get("visualisation")

    if not visualisation:
        return

    for element in details.get("resultats", []):

        if element.get("outil") != "obtenir_repartition_dpe":
            continue

        try:

            resultat = element.get("resultat")

            if isinstance(resultat, str):
                resultat = json.loads(resultat)

            df_graphique = pd.DataFrame(resultat)

            colonnes_requises = {
                "classe_dpe",
                "nombre_logements"
            }

            if not colonnes_requises.issubset(
                df_graphique.columns
            ):

                st.warning(
                    "Les données nécessaires au graphique sont absentes."
                )

                return

            df_graphique["nombre_logements"] = pd.to_numeric(
                df_graphique["nombre_logements"]
            )

            df_graphique = (
                df_graphique
                .set_index("classe_dpe")
                .reindex(list("ABCDEFG"), fill_value=0)
                .reset_index()
            )

            type_graphique = visualisation["type"]
            titre = visualisation["titre"]

            labels = {
                "classe_dpe": "Classe DPE",
                "nombre_logements": "Nombre de logements"
            }

            if type_graphique == "pie":

                fig = px.pie(
                    df_graphique,
                    names="classe_dpe",
                    values="nombre_logements",
                    title=titre,
                    labels=labels
                )

            elif type_graphique == "line":

                fig = px.line(
                    df_graphique,
                    x="classe_dpe",
                    y="nombre_logements",
                    title=titre,
                    markers=True,
                    labels=labels
                )

            else:

                fig = px.bar(
                    df_graphique,
                    x="classe_dpe",
                    y="nombre_logements",
                    title=titre,
                    text="nombre_logements",
                    labels=labels
                )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

        except (ValueError, TypeError, KeyError) as erreur:

            st.warning(
                f"Impossible de générer le graphique : {erreur}"
            )

        return


# ============================================================
# AFFICHAGE DU MESSAGE ASSISTANT
# ============================================================

def afficher_message_assistant(message):

    if isinstance(message, str):

        st.markdown(message)
        return

    if not isinstance(message, dict):

        st.write(message)
        return

    st.markdown(
        message.get(
            "reponse",
            "Aucune réponse disponible."
        )
    )

    details = message.get("details")

    if details:

        afficher_visualisation(details)

        with st.expander(
            "🔍 Voir le fonctionnement de l'agent"
        ):

            afficher_details_agent(details)


# ============================================================
# TITRE PRINCIPAL
# ============================================================

if est_dataset_dpe:

    st.title("🏠 DPE Intelligent Analyst")

    st.markdown(
        """
        ### Assistant intelligent d'analyse énergétique

        Analyse des performances énergétiques des logements
        à l'aide de l'intelligence artificielle.
        """
    )

else:

    st.title("📊 Intelligent Data Analyst")

    st.markdown(
        """
        ### Assistant intelligent d'analyse de données

        Exploration, diagnostic, statistiques et analyse
        de datasets CSV et Excel à l'aide de l'intelligence artificielle.
        """
    )

st.caption(
    f"Dataset sélectionné : **{nom_actif}**"
)

st.caption(
    f"Format : **{DATASET.suffix.upper()}**"
)

st.divider()


# ============================================================
# INDICATEURS PRINCIPAUX
# ============================================================

col1, col2, col3 = st.columns(3)

with col1:

    st.metric(
        "Nombre de lignes",
        f"{len(df):,}".replace(",", " ")
    )

with col2:

    st.metric(
        "Nombre de variables",
        len(df.columns)
    )

with col3:

    colonnes_numeriques = df.select_dtypes(
        include="number"
    ).columns

    if len(colonnes_numeriques) > 0:

        moyenne = df[colonnes_numeriques].mean().mean()

        st.metric(
            "Moyenne numérique générale",
            f"{moyenne:.2f}"
        )

    else:

        st.metric(
            "Variables numériques",
            0
        )

st.divider()


# ============================================================
# MENU DE NAVIGATION
# ============================================================

menus = [
    "Accueil",
    "Exploration des données",
    "Données du dataset"
]

if est_dataset_dpe:

    menus.extend([
        "Répartition DPE",
        "Consommation énergétique"
    ])

menu = st.sidebar.radio(
    "Navigation",
    menus
)


# ============================================================
# ACCUEIL
# ============================================================

if menu == "Accueil":

    st.subheader(
        "Bienvenue dans votre espace d'analyse"
    )

    if est_dataset_dpe:

        st.write(
            """
            Cette application permet d'explorer les données DPE,
            de comprendre la consommation énergétique des logements
            et de visualiser les principales informations du dataset.
            """
        )

        st.info(
            f"Le dataset contient {len(df)} logements."
        )

    else:

        st.write(
            """
            Cette application permet d'analyser automatiquement
            différents types de datasets, sans dépendre d'un domaine
            particulier.
            """
        )

        st.info(
            f"Le dataset contient {len(df)} observations "
            f"et {len(df.columns)} variables."
        )


# ============================================================
# EXPLORATION DES DONNEES
# ============================================================

elif menu == "Exploration des données":

    st.subheader(
        "Exploration du dataset"
    )

    st.write(
        "Aperçu des premières lignes :"
    )

    st.dataframe(
        df.head(20),
        use_container_width=True
    )

    st.write(
        "Informations générales :"
    )

    informations = pd.DataFrame({
        "Variable": df.columns,
        "Valeurs manquantes": df.isna().sum().values,
        "Type": df.dtypes.astype(str).values
    })

    st.dataframe(
        informations,
        use_container_width=True
    )

    st.write(
        "Statistiques descriptives :"
    )

    st.dataframe(
        df.describe(include="all").transpose(),
        use_container_width=True
    )


# ============================================================
# REPARTITION DPE
# ============================================================

elif menu == "Répartition DPE":

    st.subheader(
        "Répartition des classes énergétiques"
    )

    if "etiquette_dpe" in df.columns:

        repartition = (
            df["etiquette_dpe"]
            .value_counts()
            .reindex(list("ABCDEFG"), fill_value=0)
            .reset_index()
        )

        repartition.columns = [
            "Classe DPE",
            "Nombre de logements"
        ]

        fig = px.bar(
            repartition,
            x="Classe DPE",
            y="Nombre de logements",
            title="Nombre de logements par classe DPE",
            text="Nombre de logements"
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        st.dataframe(
            repartition,
            use_container_width=True
        )

    else:

        st.warning(
            "La colonne etiquette_dpe est introuvable."
        )


# ============================================================
# CONSOMMATION ENERGETIQUE
# ============================================================

elif menu == "Consommation énergétique":

    st.subheader(
        "Consommation énergétique par classe"
    )

    if (
        "etiquette_dpe" in df.columns
        and "conso_5_usages_par_m2_ep" in df.columns
    ):

        consommation = (
            df.groupby("etiquette_dpe")[
                "conso_5_usages_par_m2_ep"
            ]
            .mean()
            .reindex(list("ABCDEFG"))
            .dropna()
            .reset_index()
        )

        consommation.columns = [
            "Classe DPE",
            "Consommation moyenne"
        ]

        fig = px.bar(
            consommation,
            x="Classe DPE",
            y="Consommation moyenne",
            title="Consommation moyenne par classe DPE",
            text_auto=".2f"
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        st.dataframe(
            consommation,
            use_container_width=True
        )

    else:

        st.warning(
            "Les colonnes nécessaires sont introuvables."
        )


# ============================================================
# DONNEES DU DATASET
# ============================================================

elif menu == "Données du dataset":

    st.subheader(
        "Données du dataset"
    )

    st.write(
        f"Nombre de lignes : {len(df)}"
    )

    st.write(
        f"Nombre de colonnes : {len(df.columns)}"
    )

    st.dataframe(
        df,
        use_container_width=True
    )

    csv = df.to_csv(
        index=False
    ).encode("utf-8")

    st.download_button(
        label="Télécharger le dataset CSV",
        data=csv,
        file_name=f"{DATASET.stem}.csv",
        mime="text/csv"
    )


# ============================================================
# CHATBOT INTELLIGENT
# ============================================================

st.divider()

st.subheader(
    "🤖 Assistant IA"
)

if est_dataset_dpe:

    st.write(
        """
        Posez vos questions sur les performances énergétiques
        des logements. L'agent peut sélectionner des outils,
        exécuter des analyses et générer des requêtes SQL.
        """
    )

else:

    st.write(
        """
        Posez vos questions sur le dataset sélectionné.
        L'agent peut réaliser des diagnostics, calculer des statistiques,
        étudier les corrélations et exécuter des requêtes SQL.
        """
    )


# ============================================================
# INITIALISATION DE L'HISTORIQUE
# ============================================================

if "messages" not in st.session_state:
    st.session_state.messages = []


# ============================================================
# AFFICHAGE DE L'HISTORIQUE
# ============================================================

for message in st.session_state.messages:

    with st.chat_message(message["role"]):

        if message["role"] == "assistant":

            afficher_message_assistant(
                message["content"]
            )

            # Réafficher les graphiques dans l'historique
            contenu = message["content"]

            if isinstance(contenu, dict):

                details_message = contenu.get("details")

                if isinstance(details_message, dict):

                    graphiques = details_message.get(
                        "graphiques",
                        []
                    )

                    for graphique in graphiques:

                        st.markdown(
                            f"**{graphique['colonne']}**"
                        )

                        st.plotly_chart(
                            graphique["figure"],
                            use_container_width=True
                        )

        else:

            st.markdown(
                message["content"]
            )


# ============================================================
# ZONE DE SAISIE
# ============================================================

question = st.chat_input(
    "Posez votre question sur le dataset sélectionné..."
)

if question:

    st.session_state.messages.append({
        "role": "user",
        "content": question
    })

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):

        with st.spinner(
            f"L'agent analyse le dataset {nom_actif}..."
        ):

            try:

                # Transmettre le chemin du dataset à l'agent
                details = traiter_question_detaillee(
                    question,
                    str(DATASET)
                )

                # Vérifier si un nettoyage a été effectué
                nouveau_fichier = None

                if isinstance(details, dict):

                    nouveau_fichier = recuperer_fichier_nettoye(
                        details
                    )

                if nouveau_fichier:

                    st.session_state.dataset_path = (
                        nouveau_fichier
                    )

                    charger_donnees.clear()

                    st.success(
                        "Le dataset nettoyé est maintenant utilisé "
                        "pour les prochaines analyses."
                    )

                # Récupérer la réponse textuelle
                if isinstance(details, dict):

                    reponse = details.get(
                        "reponse",
                        "Aucune réponse n'a été générée."
                    )

                else:

                    reponse = str(details)

                contenu_assistant = {
                    "reponse": reponse,
                    "details": (
                        details
                        if isinstance(details, dict)
                        else None
                    )
                }

                # Afficher la réponse
                afficher_message_assistant(
                    contenu_assistant
                )

                # Afficher les graphiques
                if isinstance(details, dict):

                    graphiques = details.get(
                        "graphiques",
                        []
                    )

                    if graphiques:

                        st.subheader(
                            "Visualisation des variables"
                        )

                        for graphique in graphiques:

                            st.markdown(
                                f"**{graphique['colonne']}**"
                            )

                            st.plotly_chart(
                                graphique["figure"],
                                use_container_width=True
                            )

                # Sauvegarder dans l'historique
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": contenu_assistant
                })

                # Actualiser après nettoyage
                if nouveau_fichier:
                    st.rerun()

            except Exception as erreur:

                message_erreur = (
                    "Une erreur est survenue pendant l'analyse : "
                    f"{erreur}"
                )

                st.error(message_erreur)

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": message_erreur
                })