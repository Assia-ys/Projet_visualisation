"""Agent ReAct (LangGraph) relié au serveur MCP, avec un mode hors-ligne de secours sans Ollama."""

import os
import re
import sys
import unicodedata
import urllib.request

from langchain_core.messages import AIMessage, HumanMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from viz import creer_graphique, make_dashboard
from langchain_mcp_adapters import sessions as _mcp_sessions

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Jupyter/Windows : sys.stderr n'a pas de fileno(), on force un vrai fichier pour le serveur MCP
_MCP_ERRLOG = open(os.path.join(BASE_DIR, "mcp_stderr.log"), "a", encoding="utf-8")
_stdio_client_original = _mcp_sessions.stdio_client


def _stdio_client_avec_fichier(server, errlog=None, *args, **kwargs):
    return _stdio_client_original(server, errlog=_MCP_ERRLOG)


_mcp_sessions.stdio_client = _stdio_client_avec_fichier

MCP_SERVER = os.path.join(BASE_DIR, "mcp_supermarket_server.py")

OLLAMA_BASE = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

MCP_CONFIG = {
    "supermarket": {
        "command": sys.executable,
        "args": [MCP_SERVER],
        "transport": "stdio",
    }
}

VILLES = {"new york": "New York", "los angeles": "Los Angeles", "chicago": "Chicago"}

SYSTEM_PROMPT = """Tu es un analyste de données pour Supermarket Sales (1 000 ventes ; villes : New York, Los Angeles, Chicago).
Réponds en français, brièvement, uniquement avec les chiffres retournés par les outils.

OUTILS ET PARAMÈTRES EXACTS :
- statistiques_par_categorie(dimension, ville)
  * dimension autorisée UNIQUEMENT parmi : "product_category", "product_name", "city", "branch", "gender", "customer_type" (JAMAIS "category").
  * ville : "ALL", "New York", "Los Angeles" ou "Chicago".
- resume_fidelite_par_ville(ville) : compare Member et Normal.
- top_transactions(critere, limite, product_category) : critere parmi "total_price", "quantity", "unit_price", "tax", "reward_points".
- decrire_jeu_donnees() : résumé général du fichier.
- make_dashboard(ville) : uniquement si on demande un dashboard.
- creer_graphique(type_graphique, dimension, mesure, ville) : uniquement si on demande un graphique.

RÈGLES STRICTES :
1. Appelle directement l'outil via le mécanisme d'appel d'outil : n'écris JAMAIS de JSON dans ta réponse texte.
2. N'invente aucun chiffre et aucun tableau : recopie les valeurs exactes retournées par l'outil.
3. Si une information n'existe pas (dates, mois, paiement, notes, marges), dis qu'elle est absente du jeu de données."""

MEMOIRE_LLM = MemorySaver()
MEMOIRE_HORS_LIGNE = {}  # thread_id -> dernière ville et dernière dimension demandées, pour les suivis

DIMENSIONS = [
    (r"categorie|rayon", "product_category"),
    (r"produit", "product_name"),
    (r"agence|branch|succursale", "branch"),
    (r"genre|sexe|\b(hommes?|femmes?|males?|females?)\b", "gender"),
    (r"statut|type de client", "customer_type"),
    (r"\bville", "city"),
]
SUIVI = re.compile(r"\bcelle|\bmeme\b|cette ville|\bidem\b|\bpareil\b|\bet pour\b|\bet a\b|\bet dans\b|\bet sur\b")
DESCRIPTION = re.compile(r"donnees|jeu de|colonne|contient|decri")
GRAPHIQUE = re.compile(r"graphique|graphe|plot|diagramme|camembert|histogramme|barres?|boite|secteur|visualis")


def ollama_disponible() -> bool:
    """Vérifie qu'Ollama répond sur localhost (timeout court)."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE}/api/tags", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def _normaliser(texte: str) -> str:
    """Passe en minuscules et retire les accents pour la détection par mots-clés."""
    decompose = unicodedata.normalize("NFKD", texte.lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _extraire_etapes(messages) -> list[str]:
    """Liste les appels de tools effectués depuis la dernière question de l'utilisateur."""
    debut = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    etapes = []
    for msg in messages[debut:]:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for appel in msg.tool_calls:
                etapes.append(f"{appel['name']}({appel['args']})")
    return etapes


def _critere_top(q: str) -> str:
    """Choisit le critère de classement des transactions à partir de la question."""
    if re.search(r"quantite", q):
        return "quantity"
    if re.search(r"points", q):
        return "reward_points"
    if re.search(r"taxe|\btax\b", q):
        return "tax"
    if re.search(r"prix unitaire", q):
        return "unit_price"
    return "total_price"


def _type_graphique(q: str) -> str:
    """Choisit le type de graphique à partir de la question."""
    if re.search(r"camembert|secteur|circulaire|tarte", q):
        return "camembert"
    if re.search(r"histogramme|distribution", q):
        return "histogramme"
    if re.search(r"boite|boxplot|dispersion", q):
        return "boite"
    if re.search(r"horizontal", q):
        return "barres_horizontales"
    return "barres"


def _mesure(q: str) -> str:
    """Choisit la mesure affichée dans le graphique à partir de la question."""
    if re.search(r"panier", q):
        return "panier_moyen"
    if re.search(r"nombre de|combien de vente|nb de vente", q):
        return "nb_ventes"
    if re.search(r"quantite", q):
        return "quantite"
    if re.search(r"points|fidelite", q):
        return "points"
    return "ca"


def planifier_hors_ligne(question: str, thread_id: str) -> list[tuple[str, dict]]:
    """Choisit les tools à appeler à partir de mots-clés, sans LLM."""
    q = _normaliser(question)
    memoire = MEMOIRE_HORS_LIGNE.setdefault(thread_id, {"ville": "ALL", "dimension": None})
    suivi = bool(SUIVI.search(q))

    ville = next((nom for cle, nom in VILLES.items() if cle in q), None)
    if ville is None and suivi:
        ville = memoire["ville"]
    ville = ville or "ALL"
    memoire["ville"] = ville

    if re.search(r"dashboard|tableau de bord", q):
        return [("make_dashboard", {"ville": ville, "nom_fichier": "dashboard.html"})]

    plan = []
    dimension = next((dim for motif, dim in DIMENSIONS if re.search(motif, q)), None)
    if dimension is None and suivi:
        dimension = memoire["dimension"]
    if dimension is None and re.search(r"chiffre|\bca\b|vente|panier|quantite|montant|total", q):
        dimension = "product_category"
    if GRAPHIQUE.search(q):
        return [("creer_graphique", {"type_graphique": _type_graphique(q), "dimension": dimension or "product_category", "mesure": _mesure(q), "ville": ville, "nom_fichier": "graphique.html"})]
    if dimension:
        memoire["dimension"] = dimension
        plan.append(("statistiques_par_categorie", {"dimension": dimension, "ville": ville}))

    if re.search(r"fidelite|points|member|normal", q):
        plan.append(("resume_fidelite_par_ville", {"ville": ville}))

    if re.search(r"\btop\b|plus gros|plus chere", q) or (dimension is None and re.search(r"transactions?|plus eleve", q)):
        nombre = re.search(r"\b(\d{1,2})\b", q)
        plan.append(("top_transactions", {"critere": _critere_top(q), "limite": int(nombre.group(1)) if nombre else 5}))

    if not plan and DESCRIPTION.search(q):
        plan.append(("decrire_jeu_donnees", {}))
    return plan


# Informations demandées par l'utilisateur mais absentes du CSV (regex sur texte normalisé)
INFORMATIONS_ABSENTES = [
    (r"\bmois\b|\bdate|\bjours?\b|saison|trimestre|\bannee|\bheure|evolution", "les dates ou périodes (aucune colonne de date ou d'heure)"),
    (r"paiement|payer|\bcarte|\bcash\b|espece|ewallet|portefeuille", "les moyens de paiement (colonne absente)"),
    (r"\bnotes?\b|satisfaction|\bavis\b|rating", "les notes de satisfaction client (colonne absente)"),
    (r"marge|benefice|\bcogs\b", "les marges et coûts (colonnes absentes)"),
]

# Mots du périmètre (ventes, données absentes incluses) : sans correspondance, le mode hors-ligne refuse
DOMAINE = re.compile("|".join([
    r"vente|chiffre|\bca\b|categorie|rayon|produit|ville|agence|branch|succursale|genre|sexe|client|fidelite|point"
    r"|panier|transaction|taxe|\btax\b|quantite|supermarche|dashboard|graphique|visualis|tableau de bord|donnees"
    r"|graphe|plot|diagramme|camembert|histogramme|barres?|boite|secteur"
    r"|jeu de|colonne|statut|member|normal|plus (gros|eleve|chere)|\btop\b|montant|facture|achat|prix"
    r"|new york|los angeles|chicago|\b(hommes?|femmes?|males?|females?)\b",
    *(motif for motif, _ in INFORMATIONS_ABSENTES),
]))
REFUS_HORS_PERIMETRE = (
    "Je ne peux répondre qu'aux questions sur les ventes de ce supermarché "
    "(villes, catégories, produits, genre, statut client, fidélité, transactions). "
    "Exemple : « Quelle catégorie génère le plus de CA ? »."
)


async def _executer_hors_ligne(question: str, thread_id: str, tools) -> tuple[str, list[str]]:
    """Exécute le plan par mots-clés : la réponse vient uniquement des sorties des tools."""
    par_nom = {t.name: t for t in tools}
    q = _normaliser(question)
    entete = "Mode hors-ligne (Ollama absent) : réponse construite directement à partir des tools, sans LLM.\n"
    if not DOMAINE.search(q) and not SUIVI.search(q):
        return entete + REFUS_HORS_PERIMETRE, []
    absences = [sujet for motif, sujet in INFORMATIONS_ABSENTES if re.search(motif, q)]

    plan = planifier_hors_ligne(question, thread_id)
    if absences and plan == [("decrire_jeu_donnees", {})]:
        plan = []  # évite une description générale quand la question porte sur une information absente
    if absences and any(nom == "creer_graphique" for nom, _ in plan):
        plan = []  # pas de graphique sur une information absente
    if not plan and not absences:
        plan = [("decrire_jeu_donnees", {})]

    sorties, etapes = [], []
    for sujet in absences:
        sorties.append(f"Information non disponible : la question porte sur {sujet}, qui n'existe pas dans le jeu de données.")
    for nom, args in plan:
        etapes.append(f"{nom}({args})")
        sorties.append(str(await par_nom[nom].ainvoke(args)))

    return entete + "\n\n".join(sorties), etapes


async def _executer_llm(question: str, thread_id: str, tools) -> tuple[str, list[str]]:
    """Exécute l'agent ReAct avec le modèle local Ollama (avec garde-fou anti-JSON brut)."""
    modele = ChatOpenAI(
        model=OLLAMA_MODEL,
        base_url=f"{OLLAMA_BASE}/v1",
        api_key="ollama",
        temperature=0,
        timeout=120,
    )
    agent = create_react_agent(modele, tools, prompt=SYSTEM_PROMPT, checkpointer=MEMOIRE_LLM)
    resultat = await agent.ainvoke(
        {"messages": [HumanMessage(content=question)]},
        config={"configurable": {"thread_id": thread_id}, "recursion_limit": 12},
    )
    messages = resultat["messages"]
    contenu = str(messages[-1].content).strip()
    etapes = _extraire_etapes(messages)

    # Si llama3.2 écrit le JSON de l'outil en texte brut au lieu de l'exécuter, on prend le relais déterministe
    if '"name":' in contenu and '"parameters":' in contenu:
        return await _executer_hors_ligne(question, thread_id, tools)

    return contenu, etapes


async def run_agent(question: str, thread_id: str = "session_1") -> tuple[str, list[str]]:
    """Répond à une question avec l'agent LLM si Ollama tourne, sinon en mode hors-ligne."""
    client = MultiServerMCPClient(MCP_CONFIG)
    # Une seule session (un seul processus serveur) par question, au lieu d'un processus par appel de tool
    async with client.session("supermarket") as session:
        tools = await load_mcp_tools(session) + [make_dashboard, creer_graphique]
        if not ollama_disponible():
            return await _executer_hors_ligne(question, thread_id, tools)
        try:
            return await _executer_llm(question, thread_id, tools)
        except Exception as exc:
            reponse, etapes = await _executer_hors_ligne(question, thread_id, tools)
            return f"(Repli hors-ligne après une erreur du LLM : {exc})\n\n{reponse}", etapes
