"""Dashboard de logs. Rode com: python -m streamlit run dashboard_logs\\app.py"""
import os
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from leitura import NIVEIS, assinatura, ler_texto, listar_logs

CORES = {"ERRO": "#d64545", "AVISO": "#e0a100", "INFO": "#3b7dd8", "SEM NÍVEL": "#9aa0a6"}

st.set_page_config(page_title="Dashboard de logs", page_icon="📊", layout="wide")


@st.cache_data(show_spinner=False)
def carregar(caminho: str, nome: str, mtime: float, tamanho: int) -> pd.DataFrame:
    # mtime e tamanho só entram na chave do cache: arquivo mudou, relê.
    texto = Path(caminho).read_text(encoding="utf-8", errors="replace")
    return ler_texto(texto, nome, mtime)


def grafico_por_nivel(tabela: pd.DataFrame, indice: str, niveis: list[str], deitado=False):
    """Barras empilhadas com a cor fixa de cada nível."""
    piv = (tabela[tabela["nivel"].isin(niveis)]
           .pivot_table(index=indice, columns="nivel", values="linha_n", aggfunc="count", fill_value=0))
    cols = [n for n in niveis if n in piv.columns]
    if piv.empty or not cols:
        st.caption("Nada para mostrar com os filtros atuais.")
        return
    piv.index = piv.index.astype(str)  # dia vira rótulo, senão o eixo mostra horas
    st.bar_chart(piv[cols], color=[CORES[c] for c in cols], horizontal=deitado)


# ---------- carregar ----------
with st.sidebar:
    st.header("Fonte")
    raiz = st.text_input("Pasta dos logs", str(Path(__file__).resolve().parent))
    enviados = st.file_uploader("Ou envie arquivos de log", accept_multiple_files=True)

partes = []
if os.path.isdir(raiz):
    for p in listar_logs(raiz):
        info = p.stat()
        partes.append(carregar(str(p), os.path.relpath(p, raiz), info.st_mtime, info.st_size))
elif raiz:
    st.sidebar.error("Pasta não encontrada.")
for f in enviados or []:
    partes.append(ler_texto(f.getvalue().decode("utf-8", errors="replace"), f"(enviado) {f.name}", time.time()))

partes = [p for p in partes if not p.empty]
if not partes:
    st.title("Dashboard de logs")
    st.info("Nenhum arquivo .log encontrado. Escolha outra pasta ou envie um arquivo.")
    st.page_link("pages/loglab.py", label="Abrir a análise do LogLab", icon="🛒")
    st.stop()
dados = pd.concat(partes, ignore_index=True)

# ---------- filtros ----------
with st.sidebar:
    st.header("Filtros")
    niveis = st.multiselect("Nível", NIVEIS, default=NIVEIS)
    tipos_todos = sorted(dados["tipo"].unique())
    tipos = st.multiselect("Tipo de log", tipos_todos, default=tipos_todos)
    dia_min, dia_max = dados["dia"].min(), dados["dia"].max()
    periodo = st.date_input("Período", (dia_min, dia_max), min_value=dia_min, max_value=dia_max)
    busca = st.text_input("Buscar no texto")

f = dados[dados["nivel"].isin(niveis) & dados["tipo"].isin(tipos)]
if len(periodo) == 2:
    f = f[(f["dia"] >= periodo[0]) & (f["dia"] <= periodo[1])]
if busca:
    f = f[f["texto"].str.contains(busca, case=False, regex=False)]

# ---------- números gerais ----------
st.title("Dashboard de logs")
st.caption(f"Pasta: `{raiz}` · {dados['arquivo'].nunique()} arquivos lidos · "
           "nível detectado pelas palavras da linha (ERROR, WARN, INFO, Exception:, falhou, pulei…)")

total = len(f)
erros = int((f["nivel"] == "ERRO").sum())
avisos = int((f["nivel"] == "AVISO").sum())
c = st.columns(5)
c[0].metric("Arquivos", f["arquivo"].nunique())
c[1].metric("Linhas", f"{total:,}".replace(",", "."))
c[2].metric("Erros", erros)
c[3].metric("Avisos", avisos)
c[4].metric("Taxa de erro", f"{erros / total:.1%}" if total else "—")

if f.empty:
    st.warning("Nenhuma linha com esses filtros.")
    st.stop()

# ---------- gráficos ----------
esq, dir_ = st.columns(2)
with esq:
    st.subheader("Linhas por nível")
    grafico_por_nivel(f.assign(total="linhas"), "total", niveis)
with dir_:
    st.subheader("Linhas por dia")
    grafico_por_nivel(f, "dia", niveis)

st.subheader("Erros e avisos por arquivo")
top = (f[f["nivel"].isin(["ERRO", "AVISO"])]["arquivo"].value_counts().head(15).index)
grafico_por_nivel(f[f["arquivo"].isin(top)], "arquivo", [n for n in ["ERRO", "AVISO"] if n in niveis], deitado=True)

st.subheader("Resumo por tipo de log")
resumo = f.groupby("tipo").agg(
    arquivos=("arquivo", "nunique"),
    linhas=("linha_n", "count"),
    erros=("nivel", lambda s: (s == "ERRO").sum()),
    avisos=("nivel", lambda s: (s == "AVISO").sum()),
    ultimo_dia=("dia", "max"),
)
resumo["% erro"] = (resumo["erros"] / resumo["linhas"] * 100).round(1)
st.dataframe(resumo.sort_values("erros", ascending=False), width="stretch")

st.subheader("Erros mais frequentes")
so_erros = f[f["nivel"] == "ERRO"]
if so_erros.empty:
    st.success("Nenhum erro com os filtros atuais.")
else:
    freq = (so_erros.assign(mensagem=so_erros["texto"].map(assinatura))
            .groupby("mensagem")
            .agg(vezes=("linha_n", "count"), arquivos=("arquivo", "nunique"), exemplo=("texto", "first"))
            .sort_values("vezes", ascending=False).head(20))
    st.dataframe(freq, width="stretch")

st.subheader("Linhas")
st.dataframe(f[["arquivo", "linha_n", "nivel", "dia", "texto"]], width="stretch", hide_index=True)
st.download_button("Baixar CSV filtrado", f.to_csv(index=False).encode("utf-8-sig"),
                   "logs_filtrados.csv", "text/csv")
