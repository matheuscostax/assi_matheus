# LogLab 01 — Relatório de análise de incidente

- **Conjunto:** `ds_9342be1ee81c` · 100.000 eventos · JSON Lines + Gzip
- **Período:** 07/12/2026, 00:00:00 a 03:25:25 (UTC)
- **Ferramentas:**
  - Python com pandas: script `analise_loglab.py`, que segue as 4 etapas; a saída está em `saida_analise_loglab.txt`;
  - dashboard em Streamlit (`dashboard_logs`, página **loglab**).
- **Critérios usados:**
  - erro = `level=ERROR`;
  - incidente = minutos com taxa de erro acima de 4× a taxa normal (mediana de 1,1% por minuto);
  - degradação = p95 do serviço acima de 4× o seu p95 normal;
  - latência medida sem `checkout_received` e `checkout_started`, que sempre têm 0 ms.

---

## 1. Tráfego e erros

| serviço | eventos | ERROR | WARN | taxa de erro |
|---|---:|---:|---:|---:|
| catalog-api | 6.326 | 232 | 227 | 3,67% |
| payment-gateway | 17.651 | 608 | 221 | 3,44% |
| checkout-service | 29.015 | 617 | 331 | 2,13% |
| auth-service | 6.424 | 65 | 283 | 1,01% |
| api-gateway | 17.586 | 42 | 204 | 0,24% |
| inventory-worker | 18.354 | 38 | 379 | 0,21% |
| waf-edge | 4.644 | 0 | 4.644 | 0,00% |
| **total** | **100.000** | **1.602** | **6.289** | **1,60%** |

- **Por status:**
  - **2xx:** 92.109
  - **4xx:** 6.289 (6,29%): 403 = 2.375 · 401 = 1.692 · 429 = 1.340 · 404 = 612 · 409 = 270
  - **5xx:** 1.602 (1,60%): 502 = 544 · 504 = 400 · 500 = 338 · 503 = 320
  - Os 5xx coincidem exatamente com os eventos `ERROR`, e os 4xx com os `WARN`.
- **Tráfego normal:** cerca de 538 eventos por minuto. O maior volume foi 627 por minuto, às 01:07, sem picos anormais.
- **Quedas de tráfego:** o volume cai para 103–274 eventos por minuto (contra ~538 no normal), sempre dentro das janelas de incidente de pagamento (seção 4). O menor valor foi 103 por minuto, às 02:00.

## 2. Latência por serviço

| serviço | p50 | p95 | p99 |
|---|---:|---:|---:|
| checkout-service | 417 ms | 649 ms | 3.860 ms |
| payment-gateway | 244 ms | 448 ms | 3.631 ms |
| catalog-api | 67 ms | 1.406 ms | 2.331 ms |
| inventory-worker | 77 ms | 131 ms | 138 ms |
| auth-service | 84 ms | 122 ms | 125 ms |
| api-gateway | 36 ms | 52 ms | 53 ms |
| waf-edge | 15 ms | 25 ms | 26 ms |

Os três primeiros serviços têm p99 (ou p95) muito acima do p50. Isso indica lentidão concentrada em janelas curtas, e não lentidão constante:

- **payment-gateway e checkout-service:** o p95 sai de ~436 ms e ~627 ms (normal) para **4,3–5,1 s**, nas mesmas 6 janelas dos incidentes de pagamento.
- **catalog-api:** o p95 sai de 91 ms para **2,4–2,6 s** em 4 janelas (INC-07 a INC-10).

## 3. Transações e segurança

**Transação seguida pelo `trace_id`** (`260be389847a845f0d82794b1d8574b4`, dentro do INC-01, às 00:10:18):

1. `api-gateway` · `checkout_received` (202)
2. `checkout-service` · `checkout_started` (202)
3. `inventory-worker` · `stock_reserved` (200), 138 ms
4. `payment-gateway` · `circuit_breaker_open` (**503**), 4.385 ms
5. `inventory-worker` · `stock_released` (200), 73 ms
6. `checkout-service` · `checkout_payment_failed` (**502**), 4.672 ms no total

O pagamento demora mais de 4 s e não responde, o estoque reservado é devolvido e o pedido falha. Nas 544 falhas de checkout, o passo 4 é `payment_gateway_timeout` (504, 400 vezes) ou `circuit_breaker_open` (503, 144 vezes).

**IPs suspeitos** (país e IP são sintéticos):

| IP | o que fez | volume | período (UTC) | cliente |
|---|---|---:|---|---|
| 203.0.113.203 | SQL injection em `/api/v1/search?q=' OR 1=1--` | 1.229 bloqueios (403) | 00:00–03:20 | `sqlmap/1.8.11` |
| 203.0.113.204 | tentativa de ler o arquivo de senhas do servidor: `/assets/../../etc/passwd` | 1.146 bloqueios (403) | 00:00–03:20 | `python-requests` |
| 203.0.113.202 | adivinhação de senha em `/auth/login` | 795 falhas (401) + 378 bloqueios por excesso (429) | 00:00–03:20 | `python-requests` |
| 203.0.113.201 | adivinhação de senha em `/auth/login` | 765 falhas (401) + 331 bloqueios por excesso (429) | 00:01–03:20 | `python-requests` |

- **Bloqueio:** todos os ataques foram barrados no `waf-edge`.
- **Nenhum login bem-sucedido** (`user_login_success`) veio desses 4 IPs.
- As demais falhas de login (132) vêm de 118 IPs comuns, com no máximo 3 tentativas cada. É comportamento normal de usuário.

## 4. Resultados

### Incidentes

| # | início–fim (UTC) | serviços afetados | evidências |
|---|---|---|---|
| INC-01 | 00:10–00:15 | payment-gateway → checkout-service | 91 erros (11,4%); 43 `checkout_payment_failed`, 30 `payment_gateway_timeout`, 13 `circuit_breaker_open`; p95 do checkout 4.997 ms |
| INC-02 | 00:46–00:51 | payment-gateway → checkout-service | 100 erros (12,4%); 48 / 37 / 11; p95 4.635 ms |
| INC-03 | 01:22–01:27 | payment-gateway → checkout-service | 114 erros (15,1%); 56 / 42 / 14; p95 4.922 ms |
| INC-04 | 01:58–02:03 | payment-gateway → checkout-service | 88 erros (14,3%); 44 / 34 / 10; p95 5.056 ms |
| INC-05 | 02:34–02:39 | payment-gateway → checkout-service | 99 erros (10,5%); 49 / 33 / 16; p95 4.921 ms |
| INC-06 | 03:10–03:15 | payment-gateway → checkout-service | 95 erros (13,7%); 47 / 34 / 13; p95 4.954 ms |
| INC-07 | 00:20–00:24 | catalog-api (banco de dados) | p95 2.425 ms (normal 91 ms); 35 `database_connection_timeout` |
| INC-08 | 01:07–01:11 | catalog-api (banco de dados) | p95 2.515 ms; 30 `database_connection_timeout` |
| INC-09 | 01:53–01:58 | catalog-api (banco de dados) | p95 2.563 ms; 54 `database_connection_timeout` |
| INC-10 | 02:41–02:45 | catalog-api (banco de dados) | p95 2.512 ms; 57 `database_connection_timeout` |
| SEG-01 | 00:00–03:20 (contínuo) | waf-edge, auth | ataques da seção 3; todos bloqueados, nenhum acesso obtido |

Os horários de fim são exclusivos: 00:10–00:15 vai de 00:10:00 até 00:14:59.

**Em INC-01 a INC-06:**
- Nos 6 incidentes de pagamento os números de erro aparecem nesta ordem: `checkout_payment_failed` / `payment_gateway_timeout` / `circuit_breaker_open`.
- Os 6 incidentes de pagamento concentram **587 dos 1.602 erros (36,6%)**, em 30 dos ~205 minutos.
- Eles se repetem a cada **36 minutos** e duram 5 minutos cada.
- Durante cada um, o tráfego total cai para ~100–270 eventos por minuto.
- Fora dessas janelas ainda há 257 falhas de checkout espalhadas, das 544 do período: o pagamento também falha de vez em quando no funcionamento normal.

**Em INC-07 a INC-10:**
- Todos os 176 `database_connection_timeout` do período estão dentro dessas 4 janelas.
- Elas se repetem a cada ~47 minutos.
- A taxa de erro geral sobe pouco nelas, por isso aparecem principalmente pela latência.

**Observação sobre a detecção automática por taxa de erro** (tabela de incidentes do dashboard): INC-09 termina exatamente quando INC-04 começa, então a detecção junta os dois numa janela só, de 01:56 a 02:03. Ela também marca 1 minuto do INC-10 (02:43). Por isso a tabela do dashboard mostra 7 janelas, e não 6 de pagamento + 4 de catálogo.

**Hipótese, não confirmada pelos logs:** a repetição em intervalos fixos sugere uma causa agendada. Por exemplo, uma tarefa periódica no provedor de pagamento ou no banco do catálogo. Os logs mostram o efeito, não a causa.

### Receita

Filtro `event=purchase_completed`, um registro por `order_id`, soma de `order_value`:

- **Registros:** 10.703 → **pedidos únicos: 10.703** (nenhum repetido, nenhum sem `order_id`)
- **Receita: R$ 10.037.044,39**
- **Ticket médio:** R$ 937,78

### Recomendações

1. **Investigar o `payment-gateway` nos horários dos incidentes:** procurar tarefas agendadas a cada ~36 min e ver se o limite de tempo e o `circuit_breaker` estão bem ajustados.
2. **Investigar o banco do `catalog-api`:** ver o pool de conexões e as tarefas a cada ~47 min.
3. **Manter o bloqueio dos IPs da seção 3** e alertar quando um mesmo IP tiver muitas falhas de login em sequência.
