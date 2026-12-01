import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
import urllib.request
import streamlit as st
import streamlit.components.v1 as components

from agent import run_agent
from viz import DERNIER_GRAPHIQUE, make_dashboard

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DASHBOARD_PATH = os.path.join(BASE_DIR, "assets", "dashboard.html")

st.set_page_config(page_title="Assistant Supermarket Sales", page_icon="📊", layout="wide")
st.title("📊 Assistant conversationnel — Analyse Supermarket Sales")
st.caption("Serveur MCP (FastMCP + DuckDB) • Agent ReAct (LangGraph + Ollama llama3.2, ou mode hors-ligne) • Visualisations Plotly")


def verifier_ollama() -> bool:
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def executer_agent_sync(question: str, thread_id: str):
    """Exécute run_agent dans un thread dédié pour éviter les conflits de boucle asyncio sous Windows."""
    def _runner():
        return asyncio.run(run_agent(question, thread_id=thread_id))

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_runner).result()


with st.sidebar:
    st.header("Configuration & État")
    ville_filtre = st.selectbox(
        "Périmètre du dashboard",
        ["ALL", "New York", "Los Angeles", "Chicago"],
    )
    if st.button("Actualiser le dashboard"):
        msg_dash = make_dashboard.invoke({"ville": ville_filtre, "nom_fichier": "dashboard.html"})
        st.success(msg_dash)

    if verifier_ollama():
        st.success("Mode IA : Ollama détecté (llama3.2)")
    else:
        st.warning("Mode hors-ligne : Ollama absent. Les réponses viennent directement des tools MCP.")

    if st.button("Réinitialiser la conversation"):
        st.session_state.messages = []
        st.session_state.graphique = None
        st.session_state.thread_id = f"session_{os.urandom(4).hex()}"
        st.rerun()

if "messages" not in st.session_state:
    st.session_state.messages = []
if "thread_id" not in st.session_state:
    st.session_state.thread_id = "streamlit_session_1"

#col_chat, col_viz = st.columns([1, 2.5])
col_chat  = st.columns([1])[0]
col_viz   = st.columns([3])[0]
with col_chat:
    st.subheader("💬 Discussion avec l'agent")
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("etapes"):
                with st.expander("Tools appelés"):
                    st.write(message["etapes"])

    prompt = st.chat_input("Pose une question sur les ventes (ex: Quelle catégorie génère le plus de CA ?)")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            try:
                with st.spinner("L'agent interroge le serveur MCP..."):
                    reponse, etapes = executer_agent_sync(
                        prompt, thread_id=st.session_state.thread_id
                    )
                st.markdown(reponse)
                if etapes:
                    with st.expander("Tools appelés"):
                        st.write(etapes)
                if any(e.startswith("creer_graphique") for e in etapes):
                    st.session_state.graphique = DERNIER_GRAPHIQUE["chemin"]
                st.session_state.messages.append(
                    {"role": "assistant", "content": reponse, "etapes": etapes}
                )
            except Exception as exc:
                err_mcp = f"Erreur lors de l'exécution de l'agent ou du serveur MCP : {exc}"
                st.error(err_mcp)
                st.session_state.messages.append({"role": "assistant", "content": err_mcp})

with col_viz:
    graphique = st.session_state.get("graphique")
    if graphique and os.path.exists(graphique):
        st.subheader("🖼️ Dernier graphique demandé à l'agent")
        with open(graphique, "r", encoding="utf-8") as f:
            components.html(f.read(), height=540, scrolling=True)
    st.subheader("📈 Dashboard Plotly (2 graphiques)")
    if not os.path.exists(DASHBOARD_PATH):
        make_dashboard.invoke({"ville": ville_filtre, "nom_fichier": "dashboard.html"})
    if os.path.exists(DASHBOARD_PATH):
        with open(DASHBOARD_PATH, "r", encoding="utf-8") as f:
            html_content = f.read()
        components.html(html_content, height=540, scrolling=True)