# Assistant d'analyse des ventes de supermarché

Assistant conversationnel qui répond en français à des questions sur les ventes d'un supermarché, en s'appuyant sur un serveur MCP (FastMCP + DuckDB), un agent ReAct (LangGraph) et des graphiques Plotly affichés dans Streamlit.

## 1. Jeu de données

- **Fichier** : `data/supermarket_sales.csv` (1 000 lignes, 12 colonnes)
- **Source, date de récupération et licence** : voir `data/SOURCE.md` (Kaggle, CC0, récupéré le 2026-11-24). Le fichier local diffère de la description Kaggle : à confirmer
- **Périmètre** : 3 villes (New York, Los Angeles, Chicago), agences A et B, 5 catégories de produits, statut client Member / Normal, genre Male / Female
- **Colonnes principales** : `city`, `branch`, `product_category`, `product_name`, `customer_type`, `gender`, `unit_price`, `quantity`, `tax`, `total_price`, `reward_points`
- **Absent** : dates, moyen de paiement, note client, marge. Les questions sur ces sujets reçoivent une réponse « donnée absente ».
- **Données personnelles** : aucune donnée nominative ou identifiante.

## 2. Questions auxquelles le projet répond

- Quel est le chiffre d'affaires (total TTC) par ville, par catégorie, par agence, par genre ou par statut client ?
- Quel est le panier moyen par ville ou par catégorie ?
- Comment se comparent les clients Member et Normal (volume, points de fidélité) ?
- Quelles sont les transactions les plus élevées (globalement ou dans une catégorie) ?
- Quel graphique résume les ventes ? (génère `assets/dashboard.html`)

## 3. Architecture

```mermaid
flowchart LR
    U[Utilisateur] --> ST[app.py<br/>Streamlit]
    ST --> AG[agent.py<br/>agent ReAct LangGraph]
    AG -->|LLM llama3.2| OL[(Ollama<br/>localhost:11434)]
    AG -->|stdio, MCP| MCP[mcp_supermarket_server.py<br/>FastMCP + DuckDB]
    AG -->|tool local| VZ[viz.py<br/>make_dashboard]
    MCP --> CSV[(data/supermarket_sales.csv)]
    VZ --> HTML[assets/dashboard.html]
```

- Le serveur MCP expose 3 tools à requêtes paramétrées (`decrire_jeu_donnees`, `statistiques_par_categorie`, `top_transactions`, `resume_fidelite_par_ville`) : chaque tool retourne une `str`.
- `viz.py` fournit `make_dashboard`, un tool `@tool` local qui produit deux graphiques Plotly.
- `agent.py` lance le serveur MCP avec `sys.executable`. Si Ollama est absent, il bascule automatiquement en **mode hors-ligne** : les mots-clés de la question déclenchent directement les tools, sans LLM.
- Un schéma détaillé est présenté dans `assets/explication_projet.html`.

## 4. Installation

```bash
pip install -r requirements.txt
ollama pull llama3.2        
```

Variables d'environnement facultatives : `OLLAMA_BASE_URL` (défaut `http://localhost:11434`) et `OLLAMA_MODEL` (défaut `llama3.2`).

## 5. Lancement

```bash
python -m streamlit run app.py
```

Le sidebar indique le mode actif : « Mode IA » (Ollama détecté) ou « Mode hors-ligne ».

## 6. Exemples de questions

| Question | Tools appelés (mode hors-ligne) |
|---|---|
| « Décris le jeu de données. » | `decrire_jeu_donnees` |
| « Quel est le chiffre d'affaires par ville ? » | `statistiques_par_categorie` (dimension `city`) |
| « Quel est le panier moyen par catégorie ? » | `statistiques_par_categorie` (dimension `product_category`) |
| « Compare les clients Member et Normal à New York. » | `resume_fidelite_par_ville` (ville `New York`) |
| « Quelles sont les 5 plus grosses transactions ? » | `top_transactions` (limite 5) |
| « Fais-moi un dashboard. » | `make_dashboard` |
| Question de suivi : « Et pour Chicago ? » | Reprend la dernière dimension demandée (ex. par genre) et applique la ville Chicago |

Les réponses exactes ne sont pas reproduites ici : elles doivent être vérifiées en lançant l'application (voir `notebooks/01_exploration.ipynb`).

Voici quelques questions poser à ollama : 

Question 1 : et pour Chicago ?

La réponse : [alt text](image.png)

Question 2 : Quelle est la météo ?

Réponse : Pas de météo ! Je ne peux que répondre aux questions sur les ventes de ce supermarché. Un exemple de question valide serait : "Quel est le chiffre d'affaires total pour la catégorie 'Personal Care' à Los Angeles ?"


## 7. Limites connues

- Pas de date dans le jeu : aucune analyse temporelle n'est possible.
- Mode hors-ligne : il reconnaît seulement des mots-clés. Les questions complexes ou formulées autrement demandent Ollama.
- Le LLM `llama3.2` peut se tromper ou inventer ; le system prompt impose de recopier les chiffres des tools, mais la vérification reste nécessaire.
