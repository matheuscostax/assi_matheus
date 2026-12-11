"""Gráficos Plotly da página LogLab.

Cores: paleta de referência do guia dataviz, passos do modo escuro, validada contra o fundo
do Streamlit (#0e1117). Séries em ordem fixa azul → laranja → água; vermelho/laranja/amarelo/verde
só para estado (erro, lentidão, alerta, sucesso), sempre com rótulo escrito ao lado.
"""
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

AZUL, LARANJA, AQUA = "#338ced", "#e76624", "#00a888"
BOM, ALERTA, GRAVE, CRITICO = "#0aac23", "#fbb315", "#f18a59", "#dc3c3d"
FUNDO, TINTA2, GRADE, EIXO = "#0e1117", "#9c9c9c", "#303030", "#474747"
# Azul sequencial: pouco = escuro (some no fundo), muito = claro.
SEQ = ["#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"]
EVENTOS_SEG = {"request_blocked": ("bloqueio do WAF", AZUL),
               "authentication_failed": ("falha de login", LARANJA),
               "rate_limit_exceeded": ("excesso de tentativas", AQUA)}


def _base(fig, altura=340, legenda=True):
    fig.update_layout(
        template="plotly_dark", height=altura,
        margin=dict(l=8, r=8, t=40 if legenda or fig.layout.annotations else 16, b=8),  # espaço p/ INC-n
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        separators=",.",  # formato brasileiro: 9.912.191,45
        font=dict(color=TINTA2),
        hoverlabel=dict(bgcolor="#191919", bordercolor=EIXO, font_color="#efefef"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None, traceorder="normal"),
        showlegend=legenda)
    for eixo in (fig.update_xaxes, fig.update_yaxes):
        eixo(gridcolor=GRADE, linecolor=EIXO, zeroline=False)
    return fig


def _faixas(fig, janelas, cor=CRITICO, prefixo="INC"):
    """Sombreia as janelas de incidente em todos os painéis e numera no topo."""
    paineis = dict(row="all", col="all") if getattr(fig, "_grid_ref", None) else {}  # make_subplots ou não
    for i, (ini, fim) in enumerate(janelas, 1):
        fig.add_vrect(x0=ini, x1=fim, fillcolor=cor, opacity=0.16, line_width=0, layer="below", **paineis)
        fig.add_annotation(x=ini, y=1, xref="x", yref="paper", yanchor="bottom", xanchor="left",
                           text=f"{prefixo}-{i}", showarrow=False, font=dict(size=10, color=TINTA2))


def _area(fig, x, y, nome, cor, dica, row=None):
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    traco = go.Scatter(x=x, y=y, name=nome, mode="lines", line=dict(color=cor, width=2),
                       fill="tozeroy", fillcolor=f"rgba({r},{g},{b},0.15)", hovertemplate=dica)
    fig.add_trace(traco, row=row, col=1 if row else None)


# ---------------------------------------------------------------- 1 · tráfego e erros
def trafego(t: pd.DataFrame, inc: list) -> go.Figure:
    """Dois painéis com o mesmo eixo de tempo (nunca dois eixos y no mesmo gráfico)."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.55, 0.45])
    _area(fig, t.index, t["eventos"], "eventos", AZUL, "%{y:,.0f} eventos<extra></extra>", row=1)
    fig.add_trace(go.Scatter(x=t.index, y=t["taxa_erro_%"], name="taxa de erro", mode="lines",
                             line=dict(color=CRITICO, width=2), hovertemplate="%{y:.1f}% de erro<extra></extra>"),
                  row=2, col=1)
    _faixas(fig, inc)
    fig.update_yaxes(title_text="eventos", row=1, col=1)
    fig.update_yaxes(title_text="erro (%)", row=2, col=1)
    fig.update_xaxes(hoverformat="%H:%M UTC", tickformat="%H:%M")
    fig.update_layout(hovermode="x unified")
    return _base(fig, 470, legenda=False)


def erro_por_servico(serv: pd.DataFrame) -> go.Figure:
    s = serv.sort_values("taxa_erro_%")
    fig = go.Figure(go.Bar(
        x=s["taxa_erro_%"], y=s.index, orientation="h", marker=dict(color=CRITICO, cornerradius=4),
        text=[f"{v:.2f}%".replace(".", ",") for v in s["taxa_erro_%"]], textposition="outside",
        textfont_color=TINTA2, cliponaxis=False, customdata=s[["eventos", "erros"]],
        hovertemplate="<b>%{y}</b><br>%{customdata[1]:,} erros em %{customdata[0]:,} eventos<extra></extra>"))
    fig.update_xaxes(showgrid=False, showticklabels=False, range=[0, s["taxa_erro_%"].max() * 1.3])
    return _base(fig, 300, legenda=False)


def status_http(df: pd.DataFrame) -> go.Figure:
    c = df["status"].value_counts().sort_index()
    fig = go.Figure()
    for classe, nome, cor in [(2, "2xx sucesso", BOM), (4, "4xx erro do cliente", ALERTA),
                              (5, "5xx erro do servidor", CRITICO)]:
        parte = c[c.index // 100 == classe]
        if len(parte):
            fig.add_trace(go.Bar(x=parte.index.astype(str), y=parte.values, name=nome,
                                 marker=dict(color=cor, cornerradius=4), texttemplate="%{y:,.0f}",
                                 textposition="outside", textfont_color=TINTA2, cliponaxis=False,
                                 hovertemplate="status %{x}: %{y:,.0f}<extra></extra>"))
    fig.update_xaxes(type="category", showgrid=False)
    return _base(fig, 300)


# ---------------------------------------------------------------- 2 · latência
def percentis(lat: pd.DataFrame) -> go.Figure:
    """Halteres: a linha vai do p50 ao p99; quanto mais longa, mais irregular o serviço."""
    s = lat.sort_values("p99_ms")
    fig = go.Figure()
    for serv, r in s.iterrows():
        fig.add_trace(go.Scatter(x=[r["p50_ms"], r["p99_ms"]], y=[serv, serv], mode="lines",
                                 line=dict(color=EIXO, width=3), showlegend=False, hoverinfo="skip"))
    for col, nome, cor in [("p50_ms", "p50", AZUL), ("p95_ms", "p95", LARANJA), ("p99_ms", "p99", AQUA)]:
        fig.add_trace(go.Scatter(x=s[col], y=s.index, mode="markers", name=nome,
                                 marker=dict(color=cor, size=13, line=dict(color=FUNDO, width=2)),
                                 hovertemplate=f"<b>%{{y}}</b><br>{nome}: %{{x:,.0f}} ms<extra></extra>"))
    fig.update_xaxes(type="log", title_text="milissegundos (escala log)")
    return _base(fig, 330)


def mapa_p95(p: pd.DataFrame) -> go.Figure:
    """Mapa de calor serviço × tempo; cor em escala log para 25 ms e 5 s caberem juntos."""
    p = p[p.max().sort_values().index]
    zmax = np.log10(max(p.max().max(), 10))
    fig = go.Figure(go.Heatmap(
        x=p.index, y=p.columns, z=np.log10(p.T.clip(lower=1)), customdata=p.T.round(0),
        colorscale=[[i / (len(SEQ) - 1), c] for i, c in enumerate(SEQ)], zmin=1, zmax=zmax,
        xgap=0, ygap=3, hoverongaps=False,
        colorbar=dict(title="p95", thickness=10, tickvals=[1, 2, 3, np.log10(5000)],
                      ticktext=["10 ms", "100 ms", "1 s", "5 s"]),
        hovertemplate="<b>%{y}</b> · %{x|%H:%M} UTC<br>p95: %{customdata:,.0f} ms<extra></extra>"))
    fig.update_xaxes(showgrid=False, tickformat="%H:%M")
    fig.update_yaxes(showgrid=False)
    return _base(fig, 320, legenda=False)


# ---------------------------------------------------------------- 3 · transações e segurança
def transacao(tr: pd.DataFrame) -> go.Figure:
    """Cascata da transação: cada barra é um passo, do início ao fim dele, em ms."""
    dur = pd.to_timedelta(tr["duration_ms"], unit="ms")
    t0 = (tr["timestamp"] - dur).min()
    inicio = (tr["timestamp"] - dur - t0).dt.total_seconds() * 1000
    rotulos = [f"{i}. {s} · {e}" for i, (s, e) in enumerate(zip(tr["service"], tr["event"]), 1)]
    cores = [CRITICO if s >= 500 else ALERTA if s >= 400 else BOM for s in tr["status"]]
    fig = go.Figure(go.Bar(
        y=rotulos, x=tr["duration_ms"].clip(lower=4), base=inicio, orientation="h",
        marker=dict(color=cores, cornerradius=4),
        text=[f"{d:,} ms · {s}".replace(",", ".") for d, s in zip(tr["duration_ms"], tr["status"])],
        textposition="outside", textfont_color=TINTA2, cliponaxis=False,
        hovertemplate="<b>%{y}</b><br>começa em %{base:,.0f} ms · dura %{x:,.0f} ms<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fim = (inicio + tr["duration_ms"].clip(lower=4)).max()
    fig.update_xaxes(title_text="ms desde o início da transação", range=[0, fim * 1.3])  # espaço p/ rótulos
    return _base(fig, 60 + 42 * len(tr), legenda=False)


def seguranca_tempo(df: pd.DataFrame, freq: str) -> go.Figure:
    s = df[df["event"].isin(EVENTOS_SEG)]
    piv = s.groupby([s["timestamp"].dt.floor(freq), "event"]).size().unstack(fill_value=0)
    fig = go.Figure()
    for ev, (nome, cor) in EVENTOS_SEG.items():
        if ev in piv:
            fig.add_trace(go.Bar(x=piv.index, y=piv[ev], name=nome, marker=dict(color=cor, line=dict(color=FUNDO, width=1)),
                                 hovertemplate=f"{nome}: %{{y:,.0f}}<extra></extra>"))
    fig.update_layout(barmode="stack", hovermode="x unified", bargap=0.08)
    fig.update_xaxes(hoverformat="%H:%M UTC", tickformat="%H:%M")
    return _base(fig, 320)


def top_ips(seg: pd.DataFrame, n: int = 6) -> go.Figure:
    total = seg.groupby("client_ip")["ocorrencias"].sum().nlargest(n)
    ordem = total.index[::-1]
    fig = go.Figure()
    for ev, (nome, cor) in EVENTOS_SEG.items():
        parte = seg[seg["event"] == ev].set_index("client_ip")["ocorrencias"].reindex(ordem).fillna(0)
        fig.add_trace(go.Bar(y=ordem, x=parte.values, name=nome, orientation="h",
                             marker=dict(color=cor, line=dict(color=FUNDO, width=2)),
                             hovertemplate=f"<b>%{{y}}</b> · {nome}: %{{x:,.0f}}<extra></extra>"))
    fig.update_layout(barmode="stack")
    fig.update_yaxes(type="category", showgrid=False)
    return _base(fig, 300)


# ---------------------------------------------------------------- 4 · resultados
def linha_do_tempo(inc: list, deg: list, ataque: tuple | None) -> go.Figure:
    """Tudo o que deu errado numa linha do tempo só."""
    linhas = [{"faixa": "taxa de erro alta", "ini": a, "fim": b, "tipo": "incidente de erro", "detalhe": f"INC-{i}"}
              for i, (a, b) in enumerate(inc, 1)]
    linhas += [{"faixa": f"{d['servico']} lento", "ini": d["inicio"], "fim": d["fim"], "tipo": "lentidão",
                "detalhe": f"p95 {d['p95_pico_ms']:,} ms (normal {d['p95_normal_ms']:,} ms)".replace(",", ".")}
               for d in deg]
    if ataque:
        linhas.append({"faixa": "ataques bloqueados", "ini": ataque[0], "fim": ataque[1],
                       "tipo": "ataque (bloqueado)", "detalhe": "SQLi, path traversal, força bruta"})
    if not linhas:
        return None
    d = pd.DataFrame(linhas)
    fig = px.timeline(d, x_start="ini", x_end="fim", y="faixa", color="tipo", custom_data=["detalhe"],
                      color_discrete_map={"incidente de erro": CRITICO, "lentidão": GRAVE,
                                          "ataque (bloqueado)": ALERTA})
    fig.update_traces(marker=dict(cornerradius=4),
                      hovertemplate="<b>%{y}</b><br>%{base|%H:%M} → %{x|%H:%M} UTC<br>%{customdata[0]}<extra></extra>")
    fig.update_yaxes(title_text=None, showgrid=False, categoryorder="array",
                     categoryarray=sorted(d["faixa"].unique(), key=lambda f: (f != "ataques bloqueados", f)))
    fig.update_xaxes(title_text=None, tickformat="%H:%M")
    return _base(fig, 90 + 40 * d["faixa"].nunique())


def receita_tempo(ped: pd.DataFrame, freq: str, inc: list) -> go.Figure:
    r = ped.groupby(ped["timestamp"].dt.floor(freq))["order_value"].sum()
    fig = go.Figure()
    _area(fig, r.index, r.values, "receita", AZUL, "%{x|%H:%M} UTC<br>R$ %{y:,.2f}<extra></extra>")
    _faixas(fig, inc)
    fig.update_yaxes(tickprefix="R$ ")
    fig.update_xaxes(tickformat="%H:%M")
    fig.update_layout(hovermode="x")
    return _base(fig, 300, legenda=False)
