# assi_matheus
# identificador: Matheus

Análise do roteiro do **LogLab** (logs sintéticos de e-commerce, conjunto `ds_9342be1ee81c`, 100.000 eventos) com pandas e um dashboard em Streamlit.

## O que tem aqui

| arquivo | o que é |
|---|---|
| `RELATORIO_LOGLAB.md` | relatório com as 4 etapas do roteiro: tráfego e erros, latência, transações e segurança, incidentes e receita |
| `analise_loglab.py` | script pandas que faz as 4 etapas e imprime os resultados |
| `saida_analise_loglab.txt` | saída do script |
| `app.py` + `pages/loglab.py` | dashboard (a página **loglab** é a da atividade) |
| `loglab_analise.py` | as contas usadas pelo dashboard |
| `graficos.py` | os gráficos (Plotly) |
| `dados/loglab.jsonl.gz` | o arquivo baixado do LogLab |
| `test_*.py` | testes |

## Como rodar

```
pip install -r requirements.txt
python analise_loglab.py
streamlit run app.py
```

No dashboard, abra a página **loglab** no menu lateral.
