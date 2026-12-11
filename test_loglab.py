"""Rode com: python dashboard_logs\\test_loglab.py"""
import pandas as pd

from loglab_analise import degradacao, incidentes, janelas, latencia, receita, seguranca

linhas = []
for minuto in range(10):
    ruim = minuto in (5, 6)
    for i in range(20):
        linhas.append({
            "timestamp": pd.Timestamp("2026-12-07T00:00:00Z") + pd.Timedelta(minutes=minuto, seconds=i),
            "level": "ERROR" if (ruim and i < 10) or i == 0 else "INFO",
            "service": "payment-gateway", "event": "request_processed",
            "duration_ms": 5000 if ruim else 100, "client_ip": "10.0.0.1", "route": "/pay",
            "user_agent": "x", "country": "BR", "order_id": None, "order_value": 0.0,
        })
df = pd.DataFrame(linhas)
extra = pd.DataFrame([
    {**linhas[0], "event": "checkout_received", "duration_ms": 0, "level": "INFO"},
    {**linhas[0], "event": "purchase_completed", "order_id": "o1", "order_value": 100.0, "level": "INFO"},
    {**linhas[0], "event": "purchase_completed", "order_id": "o1", "order_value": 100.0, "level": "INFO"},
    {**linhas[0], "event": "purchase_completed", "order_id": "o2", "order_value": 50.0, "level": "INFO"},
    {**linhas[0], "event": "authentication_failed", "client_ip": "6.6.6.6", "level": "WARN"},
    {**linhas[0], "event": "user_login_success", "client_ip": "6.6.6.6", "level": "INFO"},
])
df = pd.concat([df, extra], ignore_index=True)

inc = incidentes(df)
assert len(inc) == 1 and inc.iloc[0]["inicio_utc"] == "07/12 00:05" and inc.iloc[0]["minutos"] == 2, inc

deg = degradacao(df)
assert list(deg["servico"]) == ["payment-gateway"] and deg.iloc[0]["p95_pico_ms"] == 5000, deg

assert latencia(df).loc["payment-gateway", "p50_ms"] == 100  # o checkout_received com 0 ms ficou fora

r = receita(df)
assert (r["pedidos_unicos"], r["descartados"], r["receita"]) == (2, 1, 150.0), r

s = seguranca(df)
assert s.iloc[0]["client_ip"] == "6.6.6.6" and s.iloc[0]["logins_ok_do_ip"] == 1

# 1 minuto sem marca no meio não quebra a janela
idx = pd.date_range("2026-12-07", periods=5, freq="1min")
assert len(janelas(pd.Series([True, False, True, False, False], index=idx), "1min")) == 1
print("ok")
