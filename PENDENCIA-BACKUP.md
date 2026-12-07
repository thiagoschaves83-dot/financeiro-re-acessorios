# RESOLVIDO em 07/12/2026 — backup do banco da nuvem

> Aberta em 28/11/2026, fechada em 07/12/2026. Primeiro backup real:
> `backups/nuvem_20261207_0953.db` (224 KB) e `backups_servidor/dados_20261207.db` no servidor.

## O que estava errado

A rotina das 9h copiava o `dados.db` do PC, que está parado desde a migração pra
nuvem, e gravava todo dia uma cópia do mesmo arquivo **sem dar erro nenhum**. O
arquivo tinha data de 21/11, mas o conteúdo tinha parado em **10/10**:

| | Nuvem (real) | Local (o que era copiado) |
|---|---|---|
| Clientes | 119 | 43 |
| Compras | 178 | 48 |
| Pagamentos | 345 | 66 |
| Último pagamento | 07/12/2026 | 10/10/2026 |

279 pagamentos e 76 clientes não existiam em backup nenhum.

## Como ficou

**1. Backup que desce pro Q: — protege contra perder a conta**
Tarefa das 9h roda o `backup-diario.ps1`, que **baixa** o banco pela rota
`/backup-automatico` (entra por token, porque tarefa agendada não faz login) e
**confere se o que chegou é SQLite de verdade** — tamanho e assinatura. Se vier
página de erro ou conta expirada, apaga e falha com exit code 1 em vez de gravar
arquivo falso. Arquivos saem como `backups/nuvem_AAAAMMDD_HHMM.db`.

**2. Cópia dentro do servidor — protege contra erro de operação**
O plano gratuito do PythonAnywhere **não tem mais tarefa agendada** (só conta paga),
então o próprio app faz a cópia no primeiro acesso de cada dia. A conferência é um
`stat` num arquivo marcador, não pesa. Guarda 30 dias. Falha quieto: nunca derruba
uma página. Fica em `backups_servidor/dados_AAAAMMDD.db`.

Os dois usam o `backup()` do próprio SQLite, não cópia de arquivo cru: se alguém
estiver lançando uma venda no mesmo instante, a cópia sai íntegra do mesmo jeito.

Um não substitui o outro. O do servidor não ajuda se a conta for perdida; o do PC
não roda com o PC desligado.

## Sobrou uma limpeza

Os arquivos `backups/dados_20261122*` a `dados_20261127*` são as cópias falsas do
banco velho. **Não foram apagados** — aguardam o OK do Thiago. Vale apagar pra
ninguém confiar neles numa emergência achando que são de novembro.
