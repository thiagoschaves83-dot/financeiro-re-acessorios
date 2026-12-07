# PENDÊNCIA: o banco da nuvem ainda não tem backup

> Aberta em 28/11/2026. Fecha quando aparecer o primeiro arquivo `backups/nuvem_*.db`.

## O risco, em uma frase

O sistema que está rodando é o da nuvem, e **nunca foi copiado**. Se a conta do
PythonAnywhere for perdida ou o arquivo corromper, o que dá pra recuperar é a foto
de **21/11/2026** — tudo lançado depois disso se perde.

## O que já está pronto (commit 3a2d499, no GitHub)

- Rota `/backup-automatico` no `app.py` — entra por token, porque tarefa agendada
  não faz login. Usa o `backup()` do SQLite pra cópia consistente.
- `backup-diario.ps1` reescrito: **baixa da nuvem** e confere se o que chegou é
  banco SQLite de verdade (tamanho + assinatura). A versão antiga copiava o
  `dados.db` local, que está parado desde a migração, e gravava todo dia uma cópia
  idêntica de um banco morto sem dar erro nenhum.
- `backup_servidor.py` — cópia diária dentro do servidor, guarda 30 dias.
- A tarefa das 9h do Windows já aponta pro script novo e o token do deploy já está
  guardado no usuário do Thiago. **Nada a fazer no PC.**

## Os 3 passos que faltam — todos dependem do login do Thiago no PythonAnywhere

1. `git pull` no console + **Reload** do app
2. Agendar o `backup_servidor.py` 1x ao dia (o plano grátis dá direito a 1 tarefa)
3. Baixar o backup de hoje

## Como saber se ainda está pendente

A tarefa das 9h falha todos os dias com **exit code 1** enquanto a rota não estiver
no servidor. **Isso é o comportamento certo**, não um bug novo: ela prefere falhar
alto a gravar um arquivo falso. Quando passar a funcionar, começam a aparecer
arquivos `nuvem_AAAAMMDD_HHMM.db` na pasta `backups`.

## Observação

Os 6 arquivos `dados_20261122` a `dados_20261127` são as cópias falsas do banco
morto. Não foram apagados. Depois do primeiro backup de verdade, vale limpar — pra
ninguém confiar neles numa emergência achando que são de novembro.
