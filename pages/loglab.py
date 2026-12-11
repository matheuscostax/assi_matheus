"""Página do LogLab: as 4 etapas do roteiro de análise."""
from datetime import timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

import graficos as g
from loglab_analise import (degradacao, incidentes, janelas_degradacao, janelas_incidente, latencia, ler,
                            p95_por_tempo, por_tempo, receita, seguranca)

st.set_page_config(page_title="LogLab", page_icon="🛒", layout="wide")
PADRAO = Path(__file__).resolve().parent.parent / "dados" / "loglab.jsonl.gz"


def brl(v: float) -> str:
    return "R$ " + f"{v:,.2f}".translate(str.maketrans(",.", ".,"))


def mostrar(fig):
    if fig is not None:
        st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})


# shortcut: as contas rodam a cada clique; com 5 milhões de eventos pode ficar lento, aí cachear por etapa.
@st.cache_data(show_spinner="Lendo os logs…")
def carregar_caminho(caminho: str, mtime: float) -> pd.DataFrame:
    return ler(caminho, caminho)


@st.cache_data(show_spinner="Lendo os logs…")
def carregar_envio(dados: bytes, nome: str) -> pd.DataFrame:
    return ler(dados, nome)


with st.sidebar:
    st.header("Arquivo")
    caminho = st.text_input("Caminho do arquivo do LogLab", str(PADRAO))
    envio = st.file_uploader("Ou envie o arquivo (.jsonl, .csv, com ou sem .gz)")

try:
    if envio:
        df = carregar_envio(envio.getvalue(), envio.name)
    else:
        df = carregar_caminho(caminho, Path(caminho).stat().st_mtime)
except FileNotFoundError:
    st.error(f"Arquivo não encontrado: {caminho}")
    st.stop()
except (ValueError, KeyError) as e:
    st.error(f"Não consegui ler esse arquivo como log do LogLab: {e}")
    st.stop()

total = len(df)
with st.sidebar:
    st.header("Filtros")
    todos = sorted(df["service"].unique())
    servicos = st.multiselect("Serviços", todos, default=todos)
    t_min = df["timestamp"].min().floor("min").to_pydatetime()
    t_max = df["timestamp"].max().ceil("min").to_pydatetime()
    horario = st.slider("Horário (UTC)", t_min, t_max, (t_min, t_max), step=timedelta(minutes=1), format="HH:mm")
    st.caption("Sem filtro de nível ou de status, de propósito: tirar as linhas INFO ou 2xx "
               "faria a taxa de erro parecer 100%.")
    st.header("Ajustes")
    freq = st.radio("Agrupar por", ["1min", "5min", "15min"], horizontal=True)
    fator = st.slider("Incidente = quantas vezes acima do normal", 2.0, 10.0, 4.0, 0.5)

df = df[df["service"].isin(servicos) & df["timestamp"].between(*horario)]
if df.empty:
    st.warning("Nenhum evento com esses filtros.")
    st.stop()

st.title("LogLab — análise de incidente")
filtrado = f" (filtrados de {total:,})".replace(",", ".") if len(df) < total else ""
st.caption(f"{len(df):,} eventos".replace(",", ".") + filtrado +
           f" · {df['timestamp'].min():%d/%m %H:%M} a {df['timestamp'].max():%d/%m %H:%M} UTC"
           f" · conjunto {df['dataset_id'].iat[0] if 'dataset_id' in df else '—'}")

# Seletor no lugar de st.tabs: tabela em aba escondida nasce com largura 0, e assim só a etapa aberta é calculada.
ETAPAS = ["1 · Tráfego e erros", "2 · Latência", "3 · Transações e segurança", "4 · Resultados"]
etapa = st.radio("Etapa", ETAPAS, horizontal=True, label_visibility="collapsed")
inc = janelas_incidente(df, freq, fator)

# ---------- 1 ----------
if etapa == ETAPAS[0]:
    t = por_tempo(df, freq)
    c = st.columns(5)
    c[0].metric("Eventos", f"{len(df):,}".replace(",", "."))
    c[1].metric("Taxa de erro", f"{(df['level'] == 'ERROR').mean():.2%}".replace(".", ","),
                help="level=ERROR sobre todos os eventos")
    c[2].metric("Respostas 5xx", f"{(df['status'] >= 500).mean():.2%}".replace(".", ","))
    c[3].metric("Respostas 4xx", f"{df['status'].between(400, 499).mean():.2%}".replace(".", ","))
    c[4].metric("Incidentes", len(inc), help=f"trechos com taxa de erro acima de {fator:g}× a normal")

    st.markdown("**Volume e taxa de erro** · faixas vermelhas = incidentes (INC-n)")
    mostrar(g.trafego(t, inc))

    serv = (df.assign(erro=df["level"].eq("ERROR"), aviso=df["level"].eq("WARN"))
              .groupby("service").agg(eventos=("erro", "size"), erros=("erro", "sum"), avisos=("aviso", "sum")))
    serv["taxa_erro_%"] = (100 * serv["erros"] / serv["eventos"]).round(2)
    esq, dir_ = st.columns(2)
    with esq:
        st.markdown("**Taxa de erro por serviço**")
        mostrar(g.erro_por_servico(serv))
    with dir_:
        st.markdown("**Respostas por status HTTP**")
        mostrar(g.status_http(df))
    with st.expander("Ver tabela por serviço"):
        st.dataframe(serv.sort_values("taxa_erro_%", ascending=False), width="stretch")

# ---------- 2 ----------
elif etapa == ETAPAS[1]:
    st.caption("checkout_received e checkout_started ficam fora: sempre têm 0 ms.")
    lat = latencia(df)
    st.markdown("**p50, p95 e p99 por serviço** · linha longa = serviço irregular")
    mostrar(g.percentis(lat))
    st.markdown("**p95 minuto a minuto** · quanto mais claro, mais lento")
    mostrar(g.mapa_p95(p95_por_tempo(df, freq)))
    st.markdown(f"**Janelas de degradação** (p95 acima de {fator:g}× o normal do serviço)")
    deg = degradacao(df, freq, fator)
    if deg.empty:
        st.success("Nenhuma.")
    else:
        st.dataframe(deg, width="stretch", hide_index=True)
    with st.expander("Ver tabela de percentis"):
        st.dataframe(lat, width="stretch")

# ---------- 3 ----------
elif etapa == ETAPAS[2]:
    st.markdown("**Seguir uma transação pelo trace_id**")
    falhas = df.loc[df["event"] == "checkout_payment_failed", "trace_id"]
    tid = st.text_input("trace_id", falhas.iat[0] if len(falhas) else "",
                        help="Já vem preenchido com um checkout que falhou.")
    if tid:
        tr = df[df["trace_id"] == tid].sort_values("timestamp")
        if tr.empty:
            st.warning("trace_id não encontrado.")
        else:
            mostrar(g.transacao(tr))
            cols = [c for c in ["timestamp", "service", "event", "level", "status", "duration_ms", "route",
                                "span_id", "parent_span_id", "order_id", "order_value"] if c in tr]
            with st.expander("Ver passos em tabela"):
                st.dataframe(tr[cols], width="stretch", hide_index=True)

    seg = seguranca(df)
    esq, dir_ = st.columns(2)
    with esq:
        st.markdown("**IPs com mais eventos de segurança**")
        mostrar(g.top_ips(seg))
    with dir_:
        st.markdown("**Eventos de segurança ao longo do tempo**")
        mostrar(g.seguranca_tempo(df, freq))
    st.caption("logins_ok_do_ip > 0 num IP que só ataca = o ataque pode ter funcionado. País é sintético.")
    st.dataframe(seg.head(30), width="stretch", hide_index=True)

# ---------- 4 ----------
else:
    bloqueios = df.loc[df["event"] == "request_blocked", "timestamp"]
    ataque = (bloqueios.min(), bloqueios.max()) if len(bloqueios) else None
    st.markdown("**Linha do tempo dos problemas**")
    mostrar(g.linha_do_tempo(inc, janelas_degradacao(df, freq, fator), ataque))

    st.markdown(f"**Incidentes** (taxa de erro acima de {fator:g}× a normal)")
    tabela = incidentes(df, freq, fator)
    if tabela.empty:
        st.success("Nenhum incidente com esse ajuste.")
    else:
        st.dataframe(tabela, width="stretch", hide_index=True)
        st.download_button("Baixar incidentes (CSV)", tabela.to_csv(index=False).encode("utf-8-sig"),
                           "incidentes.csv", "text/csv")

    st.markdown("**Receita** · purchase_completed, 1 registro por order_id")
    r = receita(df)
    c = st.columns(4)
    c[0].metric("Receita", brl(r["receita"]))
    c[1].metric("Pedidos únicos", f"{r['pedidos_unicos']:,}".replace(",", "."))
    c[2].metric("Registros descartados", r["descartados"], help="repetidos ou sem order_id")
    c[3].metric("Ticket médio", brl(r["ticket_medio"]))
    if len(r["pedidos"]):
        st.markdown("**Receita por período** · faixas vermelhas = incidentes")
        mostrar(g.receita_tempo(r["pedidos"], freq, inc))
