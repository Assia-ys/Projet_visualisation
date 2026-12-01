# Source des données : Supermarket Sales

- **Nom du jeu de données :** Supermarket Sales (fichier fourni dans le projet)
- **URL d'origine :** https://www.kaggle.com/datasets/aungpyaeap/supermarket-sales
- **Date de récupération :** 2026-11-24
- **Licence :** CC0: Public Domain (données ouvertes Kaggle)

- **Fichier local :** `data/supermarket_sales.csv` (1 000 lignes, 12 colonnes, encodage UTF-8, séparateur `,`)
- **Volume et périmètre :** 1 000 transactions de vente dans 3 villes (`New York`, `Los Angeles`, `Chicago`) et 2 agences (`A`, `B`). Aucune colonne de date : la période n'est pas connue.
- **Données personnelles :** Aucune donnée nominative ou identifiante (pas de nom de client, d'adresse ni d'identifiant client).

## Description des colonnes principales

| Colonne | Type | Description |
|---|---|---|
| `sale_id` | Entier | Identifiant unique de la vente (1 à 1 000) |
| `branch` | Catégorielle | Agence (`A` ou `B`) |
| `city` | Catégorielle | Ville (`New York`, `Los Angeles`, `Chicago`) |
| `customer_type` | Catégorielle | Statut du client (`Member` ou `Normal`) |
| `gender` | Catégorielle | Genre déclaré (`Male` ou `Female`) |
| `product_name` | Catégorielle | Nom du produit (`Shampoo`, `Notebook`, `Apple`, `Detergent`, `Orange Juice`) |
| `product_category` | Catégorielle | Catégorie (`Personal Care`, `Fruits`, `Beverages`, `Household`, `Stationery`) |
| `unit_price` | Numérique | Prix unitaire ($) |
| `quantity` | Entier | Quantité achetée |
| `tax` | Numérique | Taxe ($), environ 7 % du sous-total (vérifié sur les premières lignes) |
| `total_price` | Numérique | Montant payé, taxe comprise ($) |
| `reward_points` | Entier | Points de fidélité attribués à la vente |

Le sous-total HT d'une ligne est `unit_price` × `quantity`, et `total_price` = sous-total + `tax`.

## Limites identifiées
- Aucune colonne de date ni d'heure : impossible d'analyser une évolution dans le temps ou une saisonnalité.
- Pas de colonnes de moyen de paiement, de note client ni de marge : les questions sur ces sujets n'ont pas de réponse dans ce jeu.
- Incohérences produit / catégorie : un même produit (ex. `Apple`) apparaît dans plusieurs catégories. Les données semblent générées ou synthétiques (à confirmer avec la source).
- Structure agence / ville : l'agence `A` apparaît à New York et Chicago, l'agence `B` uniquement à Los Angeles.