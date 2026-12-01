import os
import duckdb
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SupermarketSalesServer")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "supermarket_sales.csv")


def _sql_escape(val: str) -> str:
    """Échappe les apostrophes simples pour une chaîne littérale SQL."""
    return str(val).replace("'", "''").strip()


_CONNEXION_BASE = None
 

def _get_connection():
    """Retourne un curseur sur la table `ventes`, chargée une seule fois depuis le CSV (cache)."""
    global _CONNEXION_BASE
    if _CONNEXION_BASE is None:
        if not os.path.exists(DATA_PATH):
            raise FileNotFoundError(f"Fichier introuvable : {DATA_PATH}")
        csv_path_sql = _sql_escape(DATA_PATH)
        base = duckdb.connect(database=":memory:")
        base.execute(
            f"""
            CREATE TABLE ventes AS
            SELECT DISTINCT
                CAST(sale_id AS INTEGER) AS sale_id,
                CAST(branch AS VARCHAR) AS branch,
                CAST(city AS VARCHAR) AS city,
                CAST(customer_type AS VARCHAR) AS customer_type,
                CAST(gender AS VARCHAR) AS gender,
                CAST(product_name AS VARCHAR) AS product_name,
                CAST(product_category AS VARCHAR) AS product_category,
                CAST(unit_price AS DOUBLE) AS unit_price,
                CAST(quantity AS INTEGER) AS quantity,
                CAST(tax AS DOUBLE) AS tax,
                CAST(total_price AS DOUBLE) AS total_price,
                CAST(reward_points AS INTEGER) AS reward_points,
                ROUND(CAST(unit_price AS DOUBLE) * CAST(quantity AS INTEGER), 2) AS sous_total_ht
            FROM read_csv_auto('{csv_path_sql}', header=True)
            """
        )
        _CONNEXION_BASE = base
    return _CONNEXION_BASE.cursor()


@mcp.tool()
def decrire_jeu_donnees() -> str:
    """Retourne un résumé général du jeu de données Supermarket Sales (lignes, colonnes, villes, catégories de produits, agences)."""
    try:
        con = _get_connection()
        nb_lignes = con.execute("SELECT COUNT(*) FROM ventes").fetchone()[0]
        ca_global = con.execute("SELECT ROUND(SUM(total_price), 2) FROM ventes").fetchone()[0]
        villes = [r[0] for r in con.execute("SELECT DISTINCT city FROM ventes ORDER BY city").fetchall()]
        agences = [r[0] for r in con.execute("SELECT DISTINCT branch FROM ventes ORDER BY branch").fetchall()]
        categories = [
            r[0]
            for r in con.execute("SELECT DISTINCT product_category FROM ventes ORDER BY product_category").fetchall()
        ]
        produits = [
            r[0]
            for r in con.execute("SELECT DISTINCT product_name FROM ventes ORDER BY product_name").fetchall()
        ]
        con.close()
        return (
            f"Jeu de données : Supermarket Sales ({nb_lignes} transactions, CA total = {ca_global:.2f} $)\n"
            f"Villes : {', '.join(villes)} | Agences (branch) : {', '.join(agences)}\n"
            f"Catégories de produits ({len(categories)}) : {', '.join(categories)}\n"
            f"Produits ({len(produits)}) : {', '.join(produits)}\n"
            f"Colonnes clés : sale_id, branch, city, customer_type, gender, product_name, product_category, "
            f"unit_price, quantity, tax, total_price, reward_points, sous_total_ht."
        )
    except Exception as exc:
        return f"Erreur lors de la description du jeu de données : {exc}"



@mcp.tool()  # Permet d'exposer cette fonction comme un Tool utilisable par le LLM via MCP
def statistiques_par_categorie(
    dimension: str = "product_category",  # Dimension selon laquelle on veut regrouper les ventes (fruits, ...)
    ville: str = "ALL"                    # Ville à analyser (ALL signifie toutes les villes) (new york , chicago, ... )
) -> str:  

    """Calcule les statistiques des ventes selon une dimension,
    avec un filtre optionnel sur la ville."""

    # Liste des dimensions autorisées pour éviter de recevoir
    dimensions_autorisees = {
        "product_category",
        "product_name",
        "city",
        "customer_type",
        "gender",
        "branch"
    }

    # Vérifie si la dimension demandée est autorisée.
    if dimension not in dimensions_autorisees:
        return (
            f"Dimension invalide '{dimension}'. "
            f"Valeurs autorisées : {', '.join(sorted(dimensions_autorisees))}."
        )

    try:
        # Récupère une connexion à DuckDB.
        con = _get_connection()

        # Prépare la première partie de la requête SQL.
        # On sélectionne la dimension demandée et on calcule plusieurs statistiques.
        base_select = f"""
            SELECT
                {dimension} AS categorie,             -- Dimension choisie (ex : catégorie de produit)
                COUNT(*) AS nb_ventes,                 -- Nombre de ventes
                ROUND(SUM(total_price), 2) AS ca_total, -- Chiffre d'affaires total, arrondi à 2 décimales
                ROUND(AVG(total_price), 2) AS panier_moyen, -- Moyenne du montant des ventes
                SUM(quantity) AS quantite_totale,      -- Quantité totale de produits vendus
                SUM(reward_points) AS points_totaux    -- Total des points de fidélité
            FROM ventes
        """

        # Liste qui contiendra les valeurs des paramètres SQL.
        params = []

        # Vérifie si l'utilisateur a demandé une ville précise.
        if ville and ville.strip().upper() != "ALL":

            # Ajoute un filtre SQL pour ne conserver que les ventes de la ville demandée.
            query = f"""
                {base_select}
                WHERE LOWER(city) = LOWER(?)
                GROUP BY {dimension}
                ORDER BY ca_total DESC
            """

            # Le paramètre est transmis séparément pour éviter une concaténation SQL dangereuse.
            params = [ville.strip()]

            # Prépare un texte qui indiquera le filtre appliqué dans le résultat final.
            filtre_txt = f" (filtre ville = {ville.strip()})"

        else:
            # Si ville = ALL, aucune condition WHERE n'est ajoutée.
            # On analyse donc toutes les villes.
            query = f"""
                {base_select}
                GROUP BY {dimension}
                ORDER BY ca_total DESC
            """

            # Texte indiquant que toutes les villes sont prises en compte.
            filtre_txt = " (toutes villes)"

        # Exécute la requête SQL avec les paramètres.
        # fetchall() récupère toutes les lignes du résultat.
        rows = con.execute(query, params).fetchall()

        # Ferme la connexion après avoir récupéré les résultats.
        con.close()

        # Vérifie si la requête a retourné des résultats.
        if not rows:
            return f"Aucune donnée trouvée pour la dimension '{dimension}' avec ville='{ville}'."

        # Crée une liste qui contiendra le résultat final sous forme de texte.
        lignes = [f"Statistiques par {dimension}{filtre_txt} :"]

        # Parcourt chaque ligne retournée par la requête SQL.
        # Chaque ligne contient 6 valeurs dans l'ordre du SELECT.
        for cat, nb, ca, panier, qte, pts in rows:

            # Formate les statistiques pour les rendre lisibles par le LLM et l'utilisateur.
            lignes.append(
                f"- {cat} : {nb} ventes | CA total = {ca:.2f} $ | Panier moyen = {panier:.2f} $ "
                f"| Quantité = {qte} | Points fidélité = {pts}"
            )

        # Transforme la liste de lignes en une seule chaîne de caractères.
        # Chaque élément sera séparé par un retour à la ligne.
        return "\n".join(lignes)

    except Exception as exc:
        # on retourne un message contenant la description de l'erreur.
        return f"Erreur SQL dans statistiques_par_categorie : {exc}"



@mcp.tool()
def top_transactions(critere: str = "total_price", limite: int = 5, product_category: str = "ALL") -> str:
    """Retourne les meilleures transactions triées par critère ('total_price', 'quantity', 'unit_price', 'tax', 'reward_points'), avec un filtre optionnel sur une catégorie ('Personal Care', 'Fruits', 'Beverages', 'Household', 'Stationery' ou 'ALL')."""
    criteres_autorises = {"total_price", "quantity", "unit_price", "tax", "reward_points"}
    if critere not in criteres_autorises:
        return (
            f"Critère invalide '{critere}'. "
            f"Valeurs autorisées : {', '.join(sorted(criteres_autorises))}."
        )
    limite = max(1, min(int(limite), 20))
    try:
        con = _get_connection()
        base_select = """
            SELECT
                sale_id,
                city,
                branch,
                product_category,
                product_name,
                customer_type,
                quantity,
                ROUND(total_price, 2) AS total_price,
                reward_points
            FROM ventes
        """
        params = []
        if product_category and product_category.strip().upper() != "ALL":
            query = f"{base_select} WHERE LOWER(product_category) = LOWER(?) ORDER BY {critere} DESC LIMIT {limite}"
            params = [product_category.strip()]
            filtre_txt = f" dans '{product_category.strip()}'"
        else:
            query = f"{base_select} ORDER BY {critere} DESC LIMIT {limite}"
            filtre_txt = ""

        rows = con.execute(query, params).fetchall()
        con.close()

        if not rows:
            return f"Aucune transaction trouvée{filtre_txt}."

        lignes = [f"Top {len(rows)} transactions par {critere}{filtre_txt} :"]
        for sid, city, br, cat, prod, ctype, qty, tot, pts in rows:
            lignes.append(
                f"- Vente #{sid} | {city} (Agence {br}) | {cat} ({prod}) | {ctype} "
                f"| Qté={qty} | Total={tot:.2f} $ | Points={pts}"
            )
        return "\n".join(lignes)
    except Exception as exc:
        return f"Erreur dans top_transactions : {exc}"


@mcp.tool()
def resume_fidelite_par_ville(ville: str = "ALL") -> str:
    """Compare le chiffre d'affaires, le panier moyen et les points de fidélité selon le statut client ('Member' vs 'Normal'), filtrable par ville ('New York', 'Los Angeles', 'Chicago' ou 'ALL')."""
    try:
        con = _get_connection()
        base_select = """
            SELECT
                city,
                customer_type,
                COUNT(*) AS nb_transactions,
                ROUND(SUM(total_price), 2) AS ca_total,
                ROUND(AVG(total_price), 2) AS panier_moyen,
                SUM(reward_points) AS points_totaux
            FROM ventes
        """
        params = []
        if ville and ville.strip().upper() != "ALL":
            query = f"{base_select} WHERE LOWER(city) = LOWER(?) GROUP BY city, customer_type ORDER BY city, ca_total DESC"
            params = [ville.strip()]
            filtre_txt = f" pour {ville.strip()}"
        else:
            query = f"{base_select} GROUP BY city, customer_type ORDER BY city, ca_total DESC"
            filtre_txt = " (toutes villes)"

        rows = con.execute(query, params).fetchall()
        con.close()

        if not rows:
            return f"Aucune donnée trouvée{filtre_txt}."

        lignes = [f"Synthèse fidélité et ventes{filtre_txt} :"]
        for city, ctype, nb, ca, panier, pts in rows:
            lignes.append(
                f"- {city} | {ctype} : {nb} transactions | CA = {ca:.2f} $ "
                f"| Panier moyen = {panier:.2f} $ | Points = {pts}"
            )
        return "\n".join(lignes)
    except Exception as exc:
        return f"Erreur dans resume_fidelite_par_ville : {exc}"


if __name__ == "__main__":
    mcp.run()