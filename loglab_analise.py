"""Contas do roteiro do LogLab: tráfego, latência, segurança e receita."""
import io

import pandas as pd

# O dicionário do LogLab avisa: essas entradas sempre têm duration_ms = 0.
SEM_DURACAO = {"checkout_received", "checkout_started"}
EVENTOS_SEGURANCA = ["authentication_failed", "request_blocked", "rate_limit_exceeded"]


def ler(origem, nome: str) -> pd.DataFrame:
    """origem: caminho ou bytes. Aceita .jsonl e .csv, com ou sem .gz."""
    comp = "gzip" if nome.endswith(".gz") else None
    buf = io.BytesIO(origem) if isinstance(origem, bytes) else origem
    if ".csv" in nome:
        df = pd.read_csv(buf, compression=comp)
    else:
        df = pd.read_json(buf, lines=True, compression=comp)
    # UTC sem fuso: com fuso, os gráficos do navegador convertem para a hora local.
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, format="ISO8601").dt.tz_convert(None)
    return df


def por_tempo(df: pd.DataFrame, freq: str = "1min") -> pd.DataFrame:
    t = (df.assign(erro=df["level"].eq("ERROR"), aviso=df["level"].eq("WARN"))
           .groupby(df["timestamp"].dt.floor(freq))
           .agg(eventos=("erro", "size"), erros=("erro", "sum"), avisos=("aviso", "sum")))
    t["taxa_erro_%"] = (100 * t["erros"] / t["eventos"]).round(2)
    return t


def com_duracao(df: pd.DataFrame) -> pd.DataFrame:
    return df[~df["event"].isin(SEM_DURACAO)]


def latencia(df: pd.DataFrame) -> pd.DataFrame:
    q = com_duracao(df).groupby("service")["duration_ms"].quantile([.5, .95, .99]).unstack()
    q.columns = ["p50_ms", "p95_ms", "p99_ms"]
    return q.round(0).sort_values("p99_ms", ascending=False)


def p95_por_tempo(df: pd.DataFrame, freq: str = "1min") -> pd.DataFrame:
    d = com_duracao(df)
    return d.groupby([d["timestamp"].dt.floor(freq), "service"])["duration_ms"].quantile(.95).unstack()


def janelas(marcado: pd.Series, freq: str) -> list[tuple]:
    """Junta horários marcados em sequência em (início, fim). Tolera 1 intervalo sem marca no meio."""
    ts = marcado[marcado].index.to_series()
    if ts.empty:
        return []
    passo = pd.Timedelta(freq)
    grupo = (ts.diff() > 2 * passo).cumsum()
    return [(g.min(), g.max() + passo) for _, g in ts.groupby(grupo.values)]


def _base(s: pd.Series) -> float:
    return s.median() or s.mean()  # mediana 0 (quase sem erro) faria tudo virar incidente


def janelas_incidente(df: pd.DataFrame, freq: str = "1min", fator: float = 4.0) -> list[tuple]:
    """(início, fim) dos trechos em que a taxa de erro passa de `fator` vezes a taxa normal."""
    t = por_tempo(df, freq)
    return janelas(t["taxa_erro_%"] > fator * _base(t["taxa_erro_%"]), freq)


def incidentes(df: pd.DataFrame, freq: str = "1min", fator: float = 4.0) -> pd.DataFrame:
    """Uma linha por janela de incidente, com as evidências."""
    linhas = []
    for ini, fim in janelas_incidente(df, freq, fator):
        w = df[(df["timestamp"] >= ini) & (df["timestamp"] < fim)]
        e = w[w["level"] == "ERROR"]
        p95 = com_duracao(w).groupby("service")["duration_ms"].quantile(.95)
        linhas.append({
            "inicio_utc": ini.strftime("%d/%m %H:%M"),
            "fim_utc": fim.strftime("%d/%m %H:%M"),
            "minutos": int((fim - ini).total_seconds() // 60),
            "eventos": len(w),
            "erros": len(e),
            "taxa_erro_%": round(100 * len(e) / len(w), 1),
            "servicos_com_erro": ", ".join(e["service"].value_counts().head(3).index),
            "principais_erros": ", ".join(f"{k} ({v})" for k, v in e["event"].value_counts().head(3).items()),
            "p95_mais_alto": f"{p95.idxmax()} {p95.max():.0f} ms" if len(p95) else "—",
        })
    return pd.DataFrame(linhas)


def janelas_degradacao(df: pd.DataFrame, freq: str = "1min", fator: float = 4.0) -> list[dict]:
    """Por serviço: trechos em que o p95 passa de `fator` vezes o p95 normal do serviço."""
    p = p95_por_tempo(df, freq)
    linhas = []
    for serv in p.columns:
        s = p[serv].dropna()
        normal = s.median()
        for ini, fim in janelas(s > fator * normal, freq):
            pico = s[(s.index >= ini) & (s.index < fim)].max()
            linhas.append({"servico": serv, "inicio": ini, "fim": fim,
                           "p95_normal_ms": round(normal), "p95_pico_ms": round(pico)})
    return linhas


def degradacao(df: pd.DataFrame, freq: str = "1min", fator: float = 4.0) -> pd.DataFrame:
    linhas = [{"servico": j["servico"], "inicio_utc": j["inicio"].strftime("%d/%m %H:%M"),
               "fim_utc": j["fim"].strftime("%d/%m %H:%M"),
               "p95_normal_ms": j["p95_normal_ms"], "p95_pico_ms": j["p95_pico_ms"]}
              for j in janelas_degradacao(df, freq, fator)]
    return pd.DataFrame(linhas)


def seguranca(df: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por IP e tipo de evento de segurança, com o login bem-sucedido do mesmo IP."""
    s = df[df["event"].isin(EVENTOS_SEGURANCA)]
    moda = lambda r: r.mode().iat[0] if r.notna().any() else ""
    t = s.groupby(["client_ip", "event"]).agg(
        ocorrencias=("event", "size"), primeiro=("timestamp", "min"), ultimo=("timestamp", "max"),
        rota=("route", moda), servico=("service", moda), user_agent=("user_agent", moda),
        pais=("country", moda)).reset_index()
    ok = df.loc[df["event"] == "user_login_success", "client_ip"].value_counts()
    t["logins_ok_do_ip"] = t["client_ip"].map(ok).fillna(0).astype(int)
    return t.sort_values("ocorrencias", ascending=False)


def receita(df: pd.DataFrame) -> dict:
    """event=purchase_completed, 1 registro por order_id, soma de order_value."""
    p = df[df["event"] == "purchase_completed"]
    u = p.dropna(subset=["order_id"]).drop_duplicates("order_id")
    return {"registros": len(p), "pedidos_unicos": len(u), "descartados": len(p) - len(u),
            "receita": float(u["order_value"].sum()),
            "ticket_medio": float(u["order_value"].mean()) if len(u) else 0.0,
            "pedidos": u}
