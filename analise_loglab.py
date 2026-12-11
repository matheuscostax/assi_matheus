"""LogLab 01 — roteiro de análise feito com pandas.

Rode com:  python analise_loglab.py  [caminho do arquivo .jsonl.gz]
"""
import sys
import warnings
from pathlib import Path

import pandas as pd

# Aviso interno do NumPy ao somar datas no pandas; não muda nenhum resultado.
warnings.filterwarnings("ignore", category=DeprecationWarning)

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)
pd.set_option("display.max_colwidth", 60)

ARQUIVO = sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "dados" / "loglab.jsonl.gz"


def titulo(texto):
    print(f"\n{'=' * 70}\n{texto}\n{'=' * 70}")


# ---------------------------------------------------------------- leitura
df = pd.read_json(ARQUIVO, lines=True, compression="infer")
df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
df["minuto"] = df["timestamp"].dt.floor("1min")
df["erro"] = df["level"].eq("ERROR")

titulo("Visão geral")
print(f"eventos: {len(df):,}  |  de {df['timestamp'].min()} a {df['timestamp'].max()} (UTC)")
print(f"conjunto: {df['dataset_id'].iat[0]}")
print(df.head(3).T)

# ---------------------------------------------------------------- 01 tráfego e erros
titulo("01 · Tráfego e erros")

por_servico = (df.groupby("service")
                 .agg(eventos=("erro", "size"), erros=("erro", "sum"),
                      avisos=("level", lambda s: s.eq("WARN").sum())))
por_servico["taxa_erro_%"] = (100 * por_servico["erros"] / por_servico["eventos"]).round(2)
print(por_servico.sort_values("taxa_erro_%", ascending=False))

print("\nEventos por status HTTP:")
print(df["status"].value_counts().sort_index().to_string())

print(f"\nTaxa de erro (level=ERROR): {df['erro'].mean():.2%}")
print(f"Respostas 5xx:              {(df['status'] >= 500).mean():.2%}")
print(f"Respostas 4xx:              {df['status'].between(400, 499).mean():.2%}")

por_minuto = df.groupby("minuto").agg(eventos=("erro", "size"), erros=("erro", "sum"))
por_minuto["taxa_erro_%"] = 100 * por_minuto["erros"] / por_minuto["eventos"]
print(f"\nEventos por minuto: mediana {por_minuto['eventos'].median():.0f}, "
      f"máximo {por_minuto['eventos'].max()} às {por_minuto['eventos'].idxmax():%H:%M}")
print("Minutos com MENOS tráfego (quedas):")
print(por_minuto.nsmallest(6, "eventos").round(1))

# ---------------------------------------------------------------- 02 latência
titulo("02 · Latência por serviço")

# checkout_received e checkout_started sempre têm 0 ms (dicionário do LogLab): ficam fora.
lat = df[~df["event"].isin(["checkout_received", "checkout_started"])]
percentis = lat.groupby("service")["duration_ms"].quantile([0.50, 0.95, 0.99]).unstack()
percentis.columns = ["p50_ms", "p95_ms", "p99_ms"]
print(percentis.round(0).sort_values("p99_ms", ascending=False))

p95_minuto = lat.groupby(["minuto", "service"])["duration_ms"].quantile(0.95).unstack()
normal = p95_minuto.median()
lento = p95_minuto > 4 * normal  # janela de degradação: p95 acima de 4x o normal do serviço
print("\nMinutos com p95 acima de 4x o normal, por serviço:")
for servico in lento.columns:
    minutos = lento.index[lento[servico]]
    if len(minutos):
        horarios = ", ".join(m.strftime("%H:%M") for m in minutos)
        print(f"  {servico} (normal {normal[servico]:.0f} ms): {horarios}")

# ---------------------------------------------------------------- 03 transações e segurança
titulo("03 · Transações e segurança")

falhas = df[df["event"] == "checkout_payment_failed"]
exemplo = falhas["trace_id"].iat[0]
print(f"Transação que falhou, seguida pelo trace_id {exemplo}:")
print(df[df["trace_id"] == exemplo]
      .sort_values("timestamp")[["timestamp", "service", "event", "status", "duration_ms"]]
      .to_string(index=False))

print("\nPasso do pagamento nas falhas de checkout:")
print(df[df["trace_id"].isin(falhas["trace_id"]) & df["service"].eq("payment-gateway")]["event"]
      .value_counts().to_string())

seguranca = df[df["event"].isin(["authentication_failed", "request_blocked", "rate_limit_exceeded"])]
por_ip = (seguranca.groupby(["client_ip", "event"])
                   .agg(ocorrencias=("event", "size"),
                        primeiro=("timestamp", "min"), ultimo=("timestamp", "max"),
                        rota=("route", lambda r: r.mode().iat[0]),
                        user_agent=("user_agent", lambda r: r.mode().iat[0]))
                   .reset_index()
                   .sort_values("ocorrencias", ascending=False))
print("\nIPs com mais eventos de segurança:")
print(por_ip.head(8).to_string(index=False))

atacantes = por_ip.loc[por_ip["ocorrencias"] >= 100, "client_ip"].unique()
logins_ok = df[df["event"].eq("user_login_success") & df["client_ip"].isin(atacantes)]
print(f"\nLogins bem-sucedidos vindos dos IPs atacantes {list(atacantes)}: {len(logins_ok)}")

# ---------------------------------------------------------------- 04 resultados
titulo("04 · Resultados: incidentes e receita")

limite = 4 * por_minuto["taxa_erro_%"].median()
ruins = por_minuto[por_minuto["taxa_erro_%"] > limite].index.to_series()
# minutos ruins separados por mais de 2 min = incidentes diferentes
grupo = (ruins.diff() > pd.Timedelta("2min")).cumsum()
incidentes = []
for _, minutos in ruins.groupby(grupo.values):
    inicio, fim = minutos.min(), minutos.max() + pd.Timedelta("1min")
    janela = df[(df["timestamp"] >= inicio) & (df["timestamp"] < fim)]
    erros = janela[janela["erro"]]
    incidentes.append({
        "inicio_utc": f"{inicio:%H:%M}", "fim_utc": f"{fim:%H:%M}",
        "eventos": len(janela), "erros": len(erros),
        "taxa_erro_%": round(100 * len(erros) / len(janela), 1),
        "servicos": ", ".join(erros["service"].value_counts().head(2).index),
        "principais_erros": ", ".join(f"{k} ({v})" for k, v in erros["event"].value_counts().head(3).items()),
    })
incidentes = pd.DataFrame(incidentes)
print(f"Incidentes de erro (taxa acima de {limite:.1f}% por minuto = 4x a mediana):")
print(incidentes.to_string(index=False))
print(f"\nErros dentro dos incidentes: {incidentes['erros'].sum()} de {df['erro'].sum()}")

banco = df[df["event"] == "database_connection_timeout"]
print(f"\nTimeouts de banco do catálogo ({len(banco)}) por minuto:")
print(banco.groupby("minuto").size().to_string())

compras = df[df["event"] == "purchase_completed"]
pedidos = compras.dropna(subset=["order_id"]).drop_duplicates("order_id")
brl = lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
print("\nReceita (purchase_completed, 1 por order_id):")
print(f"  registros: {len(compras)}  |  pedidos únicos: {len(pedidos)}  |  descartados: {len(compras) - len(pedidos)}")
print(f"  receita: {brl(pedidos['order_value'].sum())}  |  ticket médio: {brl(pedidos['order_value'].mean())}")
