import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from langchain_core.tools import tool

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "supermarket_sales.csv")
ASSETS_DIR = os.path.join(BASE_DIR, "assets")


@tool
def make_dashboard(ville: str = "ALL", nom_fichier: str = "dashboard.html") -> str:
    """Génère un dashboard Plotly à 2 graphiques (CA par catégorie de produits et CA par type de client / fidélité) pour Supermarket Sales, l'enregistre dans assets/ et retourne son chemin et un résumé."""
    if not os.path.exists(DATA_PATH):
        return f"Erreur : fichier introuvable à {DATA_PATH}"

    df = pd.read_csv(DATA_PATH).drop_duplicates()

    if ville and ville.strip().upper() != "ALL":
        ville_propre = ville.strip()
        df_filtre = df[df["city"].astype(str).str.lower() == ville_propre.lower()].copy()
        titre_suffixe = f" — Ville : {ville_propre}"
    else:
        df_filtre = df.copy()
        titre_suffixe = " — Toutes les villes"

    if df_filtre.empty:
        return f"Aucune donnée trouvée pour la ville '{ville}'."

    ca_categorie = (
        df_filtre.groupby("product_category", as_index=False)["total_price"]
        .sum()
        .sort_values("total_price", ascending=True)
    )

    ca_client = (
        df_filtre.groupby("customer_type", as_index=False)
        .agg(
            ca_total=("total_price", "sum"),
            points_moy=("reward_points", "mean"),
        )
        .sort_values("ca_total", ascending=False)
    )

    fig = make_subplots(
        rows=1,
        cols=2,
        subplot_titles=(
            "Chiffre d'affaires par catégorie de produits ($)",
            "Chiffre d'affaires par type de client ($)",
        ),
        horizontal_spacing=0.14,
    )

    fig.add_trace(
        go.Bar(
            x=ca_categorie["total_price"],
            y=ca_categorie["product_category"],
            orientation="h",
            name="CA ($)",
            marker_color="#2563EB",
            text=ca_categorie["total_price"].round(0),
            textposition="auto",
        ),
        row=1,
        col=1,
    )

    fig.add_trace(
        go.Bar(
            x=ca_client["customer_type"],
            y=ca_client["ca_total"],
            name="CA par client ($)",
            marker_color="#0D9488",
            text=ca_client["ca_total"].round(0),
            textposition="auto",
        ),
        row=1,
        col=2,
    )

    fig.update_layout(
        title_text=f"Dashboard Supermarket Sales{titre_suffixe}",
        height=500,
        showlegend=False,
        template="plotly_white",
    )

    os.makedirs(ASSETS_DIR, exist_ok=True)
    nom_propre = os.path.basename(nom_fichier) or "dashboard.html"
    output_path = os.path.join(ASSETS_DIR, nom_propre)
    fig.write_html(output_path)

    top_cat = ca_categorie.iloc[-1]
    return (
        f"Dashboard généré avec succès : {output_path}\n"
        f"Périmètre : {len(df_filtre)} transactions{titre_suffixe}.\n"
        f"Catégorie leader : {top_cat['product_category']} ({top_cat['total_price']:.2f} $)."
    )


DIMENSIONS_GRAPHIQUE = {
    "product_category": "Catégorie de produits",
    "product_name": "Produit",
    "city": "Ville",
    "branch": "Agence",
    "gender": "Genre",
    "customer_type": "Type de client",
}
MESURES_GRAPHIQUE = {
    "ca": ("Chiffre d'affaires ($)", "total_price", "sum"),
    "panier_moyen": ("Panier moyen ($)", "total_price", "mean"),
    "nb_ventes": ("Nombre de ventes", "sale_id", "count"),
    "quantite": ("Quantité vendue", "quantity", "sum"),
    "points": ("Points fidélité", "reward_points", "sum"),
}
TYPES_GRAPHIQUE = {"barres", "barres_horizontales", "camembert", "boite", "histogramme"}
DERNIER_GRAPHIQUE = {"chemin": None}


@tool
def creer_graphique(
    type_graphique: str = "barres",
    dimension: str = "product_category",
    mesure: str = "ca",
    ville: str = "ALL",
    nom_fichier: str = "graphique.html",
) -> str:
    """Crée un graphique Plotly sur Supermarket Sales et l'enregistre dans assets/. type_graphique : 'barres', 'barres_horizontales', 'camembert', 'boite' (distribution du montant par dimension) ou 'histogramme' (distribution du montant des transactions). dimension : 'product_category', 'product_name', 'city', 'branch', 'gender' ou 'customer_type'. mesure : 'ca' (chiffre d'affaires), 'panier_moyen', 'nb_ventes', 'quantite' ou 'points'. ville : 'New York', 'Los Angeles', 'Chicago' ou 'ALL'."""
    type_graphique = (type_graphique or "barres").strip().lower()
    dimension = (dimension or "product_category").strip()
    mesure = (mesure or "ca").strip().lower()

    if type_graphique not in TYPES_GRAPHIQUE:
        return f"Type de graphique invalide '{type_graphique}'. Valeurs autorisées : {', '.join(sorted(TYPES_GRAPHIQUE))}."
    if dimension not in DIMENSIONS_GRAPHIQUE:
        return f"Dimension invalide '{dimension}'. Valeurs autorisées : {', '.join(DIMENSIONS_GRAPHIQUE)}."
    if mesure not in MESURES_GRAPHIQUE:
        return f"Mesure invalide '{mesure}'. Valeurs autorisées : {', '.join(MESURES_GRAPHIQUE)}."
    if not os.path.exists(DATA_PATH):
        return f"Erreur : fichier introuvable à {DATA_PATH}"

    df = pd.read_csv(DATA_PATH).drop_duplicates()
    if ville and ville.strip().upper() != "ALL":
        ville_propre = ville.strip()
        df = df[df["city"].astype(str).str.lower() == ville_propre.lower()]
        titre_suffixe = f" — {ville_propre}"
    else:
        titre_suffixe = " — toutes les villes"
    if df.empty:
        return f"Aucune donnée trouvée pour la ville '{ville}'."

    libelle_mesure, colonne, fonction = MESURES_GRAPHIQUE[mesure]
    libelle_dim = DIMENSIONS_GRAPHIQUE[dimension]

    if type_graphique == "histogramme":
        titre = "Distribution du montant des transactions ($)"
        fig = px.histogram(df, x="total_price", nbins=30, labels={"total_price": "Montant par transaction ($)"})
    elif type_graphique == "boite":
        titre = f"Distribution du montant par {libelle_dim.lower()}"
        fig = px.box(df, x=dimension, y="total_price", labels={dimension: libelle_dim, "total_price": "Montant par transaction ($)"})
    else:
        tableau = df.groupby(dimension, as_index=False).agg(valeur=(colonne, fonction))
        tableau["valeur"] = tableau["valeur"].round(2)
        tableau = tableau.sort_values("valeur", ascending=(type_graphique == "barres_horizontales"))
        titre = f"{libelle_mesure} par {libelle_dim.lower()}"
        if type_graphique == "barres":
            fig = px.bar(tableau, x=dimension, y="valeur", text="valeur", labels={dimension: libelle_dim, "valeur": libelle_mesure})
            fig.update_traces(texttemplate="%{text:,.2f}", textposition="outside", cliponaxis=False)
        elif type_graphique == "barres_horizontales":
            fig = px.bar(tableau, x="valeur", y=dimension, orientation="h", text="valeur", labels={dimension: libelle_dim, "valeur": libelle_mesure})
            fig.update_traces(texttemplate="%{text:,.2f}", textposition="outside", cliponaxis=False)
        else:
            fig = px.pie(tableau, names=dimension, values="valeur")

    fig.update_layout(title_text=titre + titre_suffixe, template="plotly_white", height=520)

    os.makedirs(ASSETS_DIR, exist_ok=True)
    nom_propre = os.path.basename(nom_fichier or "") or "graphique.html"
    if not nom_propre.lower().endswith(".html"):
        nom_propre += ".html"
    output_path = os.path.join(ASSETS_DIR, nom_propre)
    fig.write_html(output_path)
    DERNIER_GRAPHIQUE["chemin"] = output_path

    return (
        f"Graphique généré : {output_path}\n"
        f"Type : {type_graphique} | Dimension : {libelle_dim} | Mesure : {libelle_mesure}\n"
        f"Périmètre : {len(df)} transactions{titre_suffixe}."
    )