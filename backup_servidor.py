"""Backup diario do banco DENTRO do servidor (PythonAnywhere).

Roda pela tarefa agendada do PythonAnywhere, uma vez por dia. Protege contra erro
de operacao - alguem apagar uma venda, um cliente, um carne sem querer - porque a
copia de ontem fica a um comando de distancia, sem depender do PC do Thiago estar
ligado. NAO substitui o backup que desce pro Q:, que e o que protege contra perder
a conta inteira. Os dois juntos cobrem os dois riscos; cada um sozinho cobre um.

Guarda os 30 ultimos dias e vai apagando os mais velhos, pra nao estourar os 512 MB
do plano gratuito.
"""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).parent
BACKUPS = RAIZ / "backups_servidor"
MANTER = 30


def main():
    BACKUPS.mkdir(exist_ok=True)
    destino = BACKUPS / f"dados_{datetime.now().strftime('%Y%m%d_%H%M')}.db"

    # backup() do proprio SQLite em vez de copiar o arquivo: cria uma copia
    # consistente mesmo se o app estiver gravando no mesmo instante.
    origem = sqlite3.connect(RAIZ / "dados.db")
    copia = sqlite3.connect(destino)
    with copia:
        origem.backup(copia)
    copia.close()
    origem.close()

    tamanho = destino.stat().st_size
    print(f"backup criado: {destino.name} ({tamanho/1024:.1f} KB)")

    antigos = sorted(BACKUPS.glob("dados_*.db"))
    for velho in antigos[:-MANTER]:
        velho.unlink()
        print(f"apagado (mais de {MANTER} dias): {velho.name}")


if __name__ == "__main__":
    main()
