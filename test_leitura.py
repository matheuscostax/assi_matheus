"""Rode com: python dashboard_logs\\test_leitura.py"""
from leitura import assinatura, ler_texto, nivel_da_linha, tipo_do_arquivo

assert nivel_da_linha("2026-11-24T09:54:20 ERROR 3012 --- falhou") == "ERRO"
assert nivel_da_linha("TypeError: x is undefined") == "ERRO"
assert nivel_da_linha("java.lang.NullPointerException: boom") == "ERRO"
assert nivel_da_linha("  WARN 3012 --- java.io.IOException: retry") == "AVISO"
assert nivel_da_linha("INFO 3012 --- Started, no Error: found") == "INFO"
assert nivel_da_linha("  pulei 1 de Openverse: pequena demais") == "AVISO"
assert nivel_da_linha("  OK  midia\\cena_02.jpg") == "INFO"
assert nivel_da_linha("Lint: 0 error(s), 1 warning(s)") == "SEM NÍVEL"

assert tipo_do_arquivo("console-2026-11-17T10-52-56-878Z.log") == "console"
assert tipo_do_arquivo("render.log") == "render"

assert assinatura("2026-01-01T10:00:00 erro em C:\\a\\b.txt linha 42") == "erro em <caminho> linha N"

df = ler_texto("2026-11-24T09:54:20 ERROR x\n\nsem data\n", "motor.log", 0)
assert len(df) == 2
assert list(df["nivel"]) == ["ERRO", "SEM NÍVEL"]
assert str(df["dia"][0]) == "2026-11-24"
print("ok")
