"""Lê logs de texto de qualquer formato e transforma cada linha em uma linha de tabela."""
import os
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

NIVEIS = ["ERRO", "AVISO", "INFO", "SEM NÍVEL"]
PASTAS_IGNORADAS = {".git", "node_modules", "sadtalker", ".venv", "venv", "__pycache__"}

# Palavras de nível só em maiúsculas, para "Lint: 0 error(s)" não contar como erro.
_REGRAS = [
    ("ERRO", re.compile(r"\b(ERROR|ERRO|FATAL|CRITICAL|SEVERE|FAILED|FALHOU|FALHA)\b"
                        r"|\b\w*(Error|Exception)\b:|^Traceback|(?i:\bfalh(ou|a)\b)")),
    ("AVISO", re.compile(r"\b(WARN|WARNING|AVISO)\b|\bWarning:|(?i:\bpulei\b)")),
    ("INFO", re.compile(r"\b(INFO|DEBUG|VERBOSE|TRACE|OK)\b")),
]
_DATA_HORA = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})")


def nivel_da_linha(linha: str) -> str:
    """A palavra de nível que aparece primeiro vence (ex.: 'INFO ... Error:' é INFO)."""
    achados = [(m.start(), nome) for nome, rx in _REGRAS if (m := rx.search(linha))]
    return min(achados)[1] if achados else "SEM NÍVEL"


def tipo_do_arquivo(nome: str) -> str:
    """'console-2026-11-17T10.log' -> 'console'; 'render.log' -> 'render'."""
    base = Path(nome).stem
    return re.split(r"[-_.]?\d", base, maxsplit=1)[0] or base


def assinatura(texto: str) -> str:
    """Tira data, caminhos e números para agrupar mensagens iguais."""
    t = _DATA_HORA.sub("", texto)
    t = re.sub(r"\S*[\\/]\S*[\\/]\S*", "<caminho>", t)
    t = re.sub(r"\d+", "N", t)
    return re.sub(r"\s+", " ", t).strip()[:160]


def ler_texto(texto: str, nome: str, mtime: float) -> pd.DataFrame:
    """Uma linha da tabela por linha não vazia do log.
    'dia' vem da data escrita na linha; se a linha não tem data, usa a data do arquivo."""
    dia_do_arquivo = datetime.fromtimestamp(mtime).date()
    linhas = []
    for n, linha in enumerate(texto.splitlines(), start=1):
        if not linha.strip():
            continue
        m = _DATA_HORA.search(linha)
        linhas.append({
            "arquivo": nome,
            "tipo": tipo_do_arquivo(nome),
            "linha_n": n,
            "nivel": nivel_da_linha(linha),
            "dia": datetime.fromisoformat(m[1]).date() if m else dia_do_arquivo,
            "texto": linha.strip()[:500],
        })
    colunas = ["arquivo", "tipo", "linha_n", "nivel", "dia", "texto"]
    return pd.DataFrame(linhas, columns=colunas)


def listar_logs(raiz: str) -> list[Path]:
    achados = []
    for pasta, subpastas, arquivos in os.walk(raiz):
        subpastas[:] = [s for s in subpastas if s not in PASTAS_IGNORADAS]
        achados += [Path(pasta, a) for a in arquivos if a.lower().endswith(".log")]
    return sorted(achados)
