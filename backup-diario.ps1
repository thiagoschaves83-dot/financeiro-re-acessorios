<#
    BACKUP-DIARIO.PS1 - App Financeiro da Re Acessorios

    BAIXA o banco que esta rodando na nuvem (PythonAnywhere) e guarda na pasta
    backups com data/hora no nome. Nao apaga backup antigo nenhum.

    Por que baixar em vez de copiar o arquivo local: desde a migracao pra nuvem o
    dados.db daqui do PC esta parado - o sistema de verdade esta la. A versao antiga
    deste script copiava o arquivo local e gravava, todo dia, uma copia identica de
    um banco morto, sem dar erro nenhum. Uma semana inteira de backup inutil.

    Precisa da variavel de ambiente CATALOGO_SYNC_TOKEN (a mesma do deploy).
#>

$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$backupDir = Join-Path $root "backups"
if (-not (Test-Path $backupDir)) { New-Item -ItemType Directory -Path $backupDir | Out-Null }

$url = "https://reacessorios.pythonanywhere.com/backup-automatico"
$token = $env:CATALOGO_SYNC_TOKEN

if ([string]::IsNullOrWhiteSpace($token)) {
    Write-Error "FALHOU: a variavel CATALOGO_SYNC_TOKEN nao esta definida neste PC. Sem ela nao da pra baixar o banco da nuvem."
    exit 1
}

$carimbo = Get-Date -Format "yyyyMMdd_HHmm"
$destino = Join-Path $backupDir "nuvem_$carimbo.db"

try {
    Invoke-WebRequest -Uri $url -Headers @{ "X-Catalogo-Token" = $token } -OutFile $destino -TimeoutSec 120 -UseBasicParsing
} catch {
    Write-Error "FALHOU ao baixar o banco da nuvem: $($_.Exception.Message)"
    if (Test-Path $destino) { Remove-Item $destino -Force }
    exit 1
}

# Conferir de verdade: arquivo vazio, pagina de erro ou HTML da conta expirada
# tambem "baixam com sucesso". Um backup que nao e banco de dados nao e backup.
if (-not (Test-Path $destino)) {
    Write-Error "FALHOU: o arquivo nao foi criado."
    exit 1
}

$tamanho = (Get-Item $destino).Length
$assinatura = [System.Text.Encoding]::ASCII.GetString([byte[]](Get-Content $destino -Encoding Byte -TotalCount 15))

if ($tamanho -lt 10240 -or $assinatura -ne "SQLite format 3") {
    Remove-Item $destino -Force
    Write-Error "FALHOU: o que voltou da nuvem nao e um banco SQLite ($tamanho bytes). Pode ser a conta do PythonAnywhere expirada ou o token errado."
    exit 1
}

Write-Host "Backup da NUVEM criado: nuvem_$carimbo.db ($([math]::Round($tamanho/1KB,1)) KB)"
