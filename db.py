"""Banco de dados do app financeiro da Rê Acessórios — SQLite em arquivo único."""
import calendar
import re
import sqlite3
import unicodedata
from pathlib import Path
from datetime import date, timedelta

DB_PATH = Path(__file__).parent / "dados.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    telefone TEXT,
    criado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS compras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    descricao TEXT NOT NULL,
    valor_total REAL NOT NULL,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS itens_compra (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compra_id INTEGER NOT NULL REFERENCES compras(id),
    descricao TEXT NOT NULL,
    valor REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS parcelas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compra_id INTEGER NOT NULL REFERENCES compras(id),
    numero INTEGER NOT NULL,
    valor_previsto REAL NOT NULL,
    vencimento TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pagamentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compra_id INTEGER NOT NULL REFERENCES compras(id),
    parcela_id INTEGER REFERENCES parcelas(id),
    valor REAL NOT NULL,
    data TEXT NOT NULL,
    forma_pagamento TEXT
);

CREATE TABLE IF NOT EXISTS historico_edicoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compra_id INTEGER NOT NULL REFERENCES compras(id),
    campo TEXT NOT NULL,
    valor_antigo TEXT,
    valor_novo TEXT,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS produtos (
    codigo TEXT PRIMARY KEY,
    id_origem TEXT,
    nome TEXT NOT NULL,
    marca TEXT,
    tipo TEXT,
    genero TEXT,
    categoria TEXT,
    numeracao TEXT,
    preco_venda REAL,
    preco_custo REAL,
    linha TEXT,
    status_catalogo TEXT,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fornecedores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    telefone TEXT,
    criado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contas_pagar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fornecedor_id INTEGER REFERENCES fornecedores(id),
    categoria TEXT NOT NULL,
    descricao TEXT NOT NULL,
    valor_total REAL NOT NULL,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS despesas_recorrentes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    descricao TEXT NOT NULL,
    categoria TEXT NOT NULL,
    valor REAL NOT NULL,
    frequencia TEXT NOT NULL,
    data_inicio TEXT NOT NULL,
    data_fim TEXT,
    ativo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS caixa_config (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    saldo_inicial REAL NOT NULL,
    data_inicial TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pagamentos_saida (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conta_pagar_id INTEGER NOT NULL REFERENCES contas_pagar(id),
    valor REAL NOT NULL,
    data TEXT NOT NULL,
    forma_pagamento TEXT
);

CREATE TABLE IF NOT EXISTS outras_receitas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    descricao TEXT NOT NULL,
    valor REAL NOT NULL,
    data TEXT NOT NULL
);
"""


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_conn()
    conn.executescript(SCHEMA)
    _garantir_colunas_extra(conn)
    conn.commit()
    conn.close()


def _garantir_colunas_extra(conn):
    """`CREATE TABLE IF NOT EXISTS` não adiciona coluna em tabela que já existia antes
    dela existir — isso cobre esse caso, sempre checando antes pra poder rodar toda
    vez sem dar erro de coluna duplicada."""
    colunas = {c["name"] for c in conn.execute("PRAGMA table_info(contas_pagar)").fetchall()}
    if "vencimento" not in colunas:
        conn.execute("ALTER TABLE contas_pagar ADD COLUMN vencimento TEXT")
    if "despesa_recorrente_id" not in colunas:
        conn.execute("ALTER TABLE contas_pagar ADD COLUMN despesa_recorrente_id INTEGER REFERENCES despesas_recorrentes(id)")


def hoje():
    return date.today().isoformat()


# ---------- Clientes ----------

def listar_clientes(conn, busca=None):
    """Sem `busca`, lista todo mundo. Com `busca`, filtra por trecho do nome —
    ignorando acento e caixa (mesma normalização usada na checagem de duplicidade),
    porque digitar "Cecilia" tem que achar "Maria Cecília" mesmo sem acento e sem
    ser o nome inteiro."""
    linhas = conn.execute("SELECT * FROM clientes ORDER BY nome").fetchall()
    if not busca:
        return linhas
    termo = _normalizar_texto(busca)
    return [c for c in linhas if termo in _normalizar_texto(c["nome"])]


def buscar_cliente(conn, cliente_id):
    return conn.execute("SELECT * FROM clientes WHERE id = ?", (cliente_id,)).fetchone()


def buscar_cliente_por_nome(conn, nome):
    """Match exato (ignorando maiúsculas/espaço nas pontas) — usado pra decidir
    se a 'Nova venda' reaproveita um cliente já cadastrado ou cria um novo."""
    nome_normalizado = nome.strip().lower()
    for c in conn.execute("SELECT * FROM clientes").fetchall():
        if c["nome"].strip().lower() == nome_normalizado:
            return c
    return None


def criar_cliente(conn, nome, telefone):
    cur = conn.execute(
        "INSERT INTO clientes (nome, telefone, criado_em) VALUES (?, ?, ?)",
        (nome.strip(), telefone.strip(), hoje()),
    )
    conn.commit()
    return cur.lastrowid


def editar_cliente(conn, cliente_id, nome, telefone):
    """Corrige nome/telefone a qualquer momento (ex.: erro de digitação ou dado
    importado errado) — sem histórico, porque historico_edicoes é amarrado a
    compra_id, não a cliente_id."""
    conn.execute(
        "UPDATE clientes SET nome = ?, telefone = ? WHERE id = ?",
        (nome.strip(), (telefone or "").strip(), cliente_id),
    )
    conn.commit()


def _normalizar_texto(texto):
    """Minúsculo, sem acento, sem espaço duplicado — usada tanto pra nome de cliente
    quanto pra nome/código/marca de produto, pra comparar sem que 'É' vs 'e' ou
    espaço a mais atrapalhe o match (busca e checagem de duplicidade usam a mesma
    definição de 'parecido')."""
    texto = (texto or "").strip().lower()
    texto = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto)


def _distancia_edicao(a, b):
    """Levenshtein simples (sem biblioteca externa) — usado só pra pegar variação
    pequena de grafia (ex.: 'Vanda Baldutti' x 'Vanda Balduti')."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    anterior = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        atual = [i]
        for j, cb in enumerate(b, 1):
            custo = 0 if ca == cb else 1
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1, anterior[j - 1] + custo))
        anterior = atual
    return anterior[-1]


def _nomes_parecidos(nome_a_norm, nome_b_norm):
    """True se forem quase o mesmo nome (pequena variação de grafia) mas não
    idênticos depois de normalizado. Tolerância proporcional ao tamanho do nome —
    não precisa ser perfeito, só pegar os casos mais comuns de digitação."""
    if not nome_a_norm or not nome_b_norm or nome_a_norm == nome_b_norm:
        return False
    distancia = _distancia_edicao(nome_a_norm, nome_b_norm)
    tolerancia = max(1, round(max(len(nome_a_norm), len(nome_b_norm)) * 0.15))
    return distancia <= tolerancia


def buscar_clientes_duplicados(conn, nome, telefone):
    """Usado só pro aviso (não bloqueante) de possível duplicidade no cadastro.
    Telefone igual (comparando só os dígitos) é sinal forte de ser a mesma pessoa —
    marca gravidade 'forte'. Nome igual ou parecido (variação de grafia) é sinal
    mais fraco — marca 'branda'. Cada resultado já vem com saldo em aberto e última
    compra, pra ajudar o Thiago a decidir se é a mesma pessoa ou coincidência."""
    nome_norm = _normalizar_texto(nome)
    tel_digitos = re.sub(r"\D", "", telefone or "")
    resultado = []
    for c in conn.execute("SELECT * FROM clientes").fetchall():
        c_nome_norm = _normalizar_texto(c["nome"])
        c_tel_digitos = re.sub(r"\D", "", c["telefone"] or "")

        bate_telefone = bool(tel_digitos) and tel_digitos == c_tel_digitos
        nome_identico = bool(nome_norm) and nome_norm == c_nome_norm
        nome_parecido = bool(nome_norm) and not nome_identico and _nomes_parecidos(nome_norm, c_nome_norm)

        if not (bate_telefone or nome_identico or nome_parecido):
            continue

        if bate_telefone:
            motivo = "telefone"
        elif nome_identico:
            motivo = "nome_identico"
        else:
            motivo = "nome_parecido"

        compras = listar_compras_cliente(conn, c["id"])
        saldo_total = round(sum(x["saldo"] for x in compras if x["saldo"] > 0), 2)
        ultima_compra = max((x["data"] for x in compras), default=None)

        resultado.append({
            "id": c["id"],
            "nome": c["nome"],
            "telefone": c["telefone"],
            "saldo_total": saldo_total,
            "ultima_compra": ultima_compra,
            "motivo": motivo,
            "gravidade": "forte" if bate_telefone else "branda",
        })
    resultado.sort(key=lambda r: 0 if r["gravidade"] == "forte" else 1)
    return resultado


# ---------- Compras ----------

def saldo_compra(conn, compra):
    pago = conn.execute(
        "SELECT COALESCE(SUM(valor), 0) AS total FROM pagamentos WHERE compra_id = ?",
        (compra["id"],),
    ).fetchone()["total"]
    return round(compra["valor_total"] - pago, 2), round(pago, 2)


def listar_compras_cliente(conn, cliente_id):
    compras = conn.execute(
        "SELECT * FROM compras WHERE cliente_id = ? ORDER BY data DESC, id DESC",
        (cliente_id,),
    ).fetchall()
    resultado = []
    for c in compras:
        saldo, pago = saldo_compra(conn, c)
        resultado.append({**dict(c), "saldo": saldo, "pago": pago})
    return resultado


def buscar_compra(conn, compra_id):
    return conn.execute("SELECT * FROM compras WHERE id = ?", (compra_id,)).fetchone()


def criar_compra(conn, cliente_id, descricao, valor_total, datas_parcelas, entrada=0, valores_parcelas=None, itens=None):
    """datas_parcelas: uma data (AAAA-MM-DD) por parcela, na ordem — cada uma já vem
    editada da tela se o Thiago mudou o padrão de 30 em 30 dias. Lista vazia = à vista,
    sem parcela fixa. `entrada`: valor já pago na hora da venda — vira um pagamento
    imediato, e as parcelas dividem só o que sobra (valor_total - entrada), não o
    valor_total inteiro. `valores_parcelas`: valor de cada parcela na mesma ordem das
    datas, editado na tela pra fechar número redondo (evita dízima tipo 33,33) — quem
    não vier preenchido usa a divisão igual do que sobrar. `itens`: lista de
    {"descricao", "valor"}, um por produto da venda — guardado à parte só pra mostrar
    o carnê/detalhe com o preço de cada item numa lista, sem mexer no formato de
    `descricao` (que continua sendo o texto juntado, usado em toda listagem/busca)."""
    cur = conn.execute(
        "INSERT INTO compras (cliente_id, descricao, valor_total, data) VALUES (?, ?, ?, ?)",
        (cliente_id, descricao.strip(), valor_total, hoje()),
    )
    compra_id = cur.lastrowid
    if itens:
        for item in itens:
            conn.execute(
                "INSERT INTO itens_compra (compra_id, descricao, valor) VALUES (?, ?, ?)",
                (compra_id, item["descricao"], item["valor"]),
            )
    entrada = entrada or 0
    if entrada > 0:
        conn.execute(
            "INSERT INTO pagamentos (compra_id, parcela_id, valor, data, forma_pagamento) VALUES (?, ?, ?, ?, ?)",
            (compra_id, None, entrada, hoje(), "Entrada"),
        )
    valores_parcelas = valores_parcelas or []
    pares = []
    for i, venc in enumerate(datas_parcelas):
        if not venc:
            continue
        valor = valores_parcelas[i] if i < len(valores_parcelas) else None
        pares.append((venc, valor))
    if pares:
        restante = round(valor_total - entrada, 2)
        valor_padrao = round(restante / len(pares), 2)
        for i, (venc, valor) in enumerate(pares):
            valor_final = valor if valor is not None else valor_padrao
            conn.execute(
                "INSERT INTO parcelas (compra_id, numero, valor_previsto, vencimento) VALUES (?, ?, ?, ?)",
                (compra_id, i + 1, valor_final, venc),
            )
    conn.commit()
    return compra_id


def editar_compra(conn, compra_id, novo_valor, nova_descricao):
    """Edita valor e/ou descrição (produto) da compra a qualquer momento, mesmo com
    pagamento já registrado. Nunca bloqueia — só registra cada mudança no histórico."""
    compra = buscar_compra(conn, compra_id)
    nova_descricao = (nova_descricao or "").strip()
    mudancas = []
    if str(compra["valor_total"]) != str(novo_valor):
        mudancas.append(("valor_total", compra["valor_total"], novo_valor))
    if (compra["descricao"] or "") != nova_descricao:
        mudancas.append(("descricao", compra["descricao"], nova_descricao))

    conn.execute(
        "UPDATE compras SET valor_total = ?, descricao = ? WHERE id = ?",
        (novo_valor, nova_descricao, compra_id),
    )
    for campo, antigo, novo in mudancas:
        conn.execute(
            "INSERT INTO historico_edicoes (compra_id, campo, valor_antigo, valor_novo, data) VALUES (?, ?, ?, ?, ?)",
            (compra_id, campo, str(antigo), str(novo), hoje()),
        )
    conn.commit()


def editar_parcela(conn, parcela_id, novo_vencimento, novo_valor_previsto):
    """Corrige a data de vencimento e/ou valor previsto de uma parcela ainda não paga
    (ex.: Thiago combinou um novo prazo com o cliente). Registra no histórico da compra,
    igual às outras edições — nunca bloqueia."""
    parcela = conn.execute("SELECT * FROM parcelas WHERE id = ?", (parcela_id,)).fetchone()
    if not parcela:
        return
    mudancas = []
    if parcela["vencimento"] != novo_vencimento:
        mudancas.append(("parcela_vencimento", parcela["vencimento"], novo_vencimento))
    if str(parcela["valor_previsto"]) != str(novo_valor_previsto):
        mudancas.append(("parcela_valor_previsto", parcela["valor_previsto"], novo_valor_previsto))
    if not mudancas:
        return
    conn.execute(
        "UPDATE parcelas SET vencimento = ?, valor_previsto = ? WHERE id = ?",
        (novo_vencimento, novo_valor_previsto, parcela_id),
    )
    for campo, antigo, novo in mudancas:
        conn.execute(
            "INSERT INTO historico_edicoes (compra_id, campo, valor_antigo, valor_novo, data) VALUES (?, ?, ?, ?, ?)",
            (parcela["compra_id"], campo, str(antigo), str(novo), hoje()),
        )
    conn.commit()


def redefinir_parcelas(conn, compra_id, datas_parcelas, valores_parcelas=None):
    """Troca a grade de parcelas inteira (usado na edição da compra, quando o Thiago
    muda a quantidade de parcelas — ex.: de 3 pra 4). Como pagamento não é amarrado a
    uma parcela específica (parcelas_com_status recalcula tudo por cima a partir do
    total pago), apagar e recriar as parcelas não perde nada do que já foi pago."""
    compra = buscar_compra(conn, compra_id)
    entrada = sum(
        p["valor"] for p in pagamentos_compra(conn, compra_id)
        if (p["forma_pagamento"] or "") == "Entrada"
    )
    numero_antigo = conn.execute(
        "SELECT COUNT(*) AS n FROM parcelas WHERE compra_id = ?", (compra_id,)
    ).fetchone()["n"]
    # alguns pagamentos antigos (importados) ficaram amarrados a uma parcela
    # específica — desamarra antes de apagar, senão a exclusão trava (e o status
    # de pago/aberto nunca usou esse vínculo mesmo, é recalculado à parte)
    conn.execute("UPDATE pagamentos SET parcela_id = NULL WHERE compra_id = ?", (compra_id,))
    conn.execute("DELETE FROM parcelas WHERE compra_id = ?", (compra_id,))
    valores_parcelas = valores_parcelas or []
    pares = []
    for i, venc in enumerate(datas_parcelas):
        if not venc:
            continue
        valor = valores_parcelas[i] if i < len(valores_parcelas) else None
        pares.append((venc, valor))
    if pares:
        restante = round(compra["valor_total"] - entrada, 2)
        valor_padrao = round(restante / len(pares), 2)
        for i, (venc, valor) in enumerate(pares):
            valor_final = valor if valor is not None else valor_padrao
            conn.execute(
                "INSERT INTO parcelas (compra_id, numero, valor_previsto, vencimento) VALUES (?, ?, ?, ?)",
                (compra_id, i + 1, valor_final, venc),
            )
    if numero_antigo != len(pares):
        conn.execute(
            "INSERT INTO historico_edicoes (compra_id, campo, valor_antigo, valor_novo, data) VALUES (?, ?, ?, ?, ?)",
            (compra_id, "numero_parcelas", str(numero_antigo), str(len(pares)), hoje()),
        )
    conn.commit()


def excluir_compra(conn, compra_id):
    """Exclui a compra inteira e tudo que pertence só a ela (parcelas, histórico de
    edição, e qualquer pagamento remanescente). Quem chama já garantiu que não tem
    pagamento de verdade registrado — a exclusão de pagamentos aqui é só rede de
    segurança pra não sobrar nada órfão."""
    conn.execute("DELETE FROM pagamentos WHERE compra_id = ?", (compra_id,))
    conn.execute("DELETE FROM parcelas WHERE compra_id = ?", (compra_id,))
    conn.execute("DELETE FROM historico_edicoes WHERE compra_id = ?", (compra_id,))
    conn.execute("DELETE FROM itens_compra WHERE compra_id = ?", (compra_id,))
    conn.execute("DELETE FROM compras WHERE id = ?", (compra_id,))
    conn.commit()


def historico_compra(conn, compra_id):
    return conn.execute(
        "SELECT * FROM historico_edicoes WHERE compra_id = ? ORDER BY id DESC", (compra_id,)
    ).fetchall()


def parcelas_compra(conn, compra_id):
    return conn.execute(
        "SELECT * FROM parcelas WHERE compra_id = ? ORDER BY numero", (compra_id,)
    ).fetchall()


def itens_compra_para_exibir(conn, compra):
    """Lista de produtos com o valor de cada um, pro carnê/detalhe mostrar em coluna
    em vez de um textão horizontal. Só devolve a lista se ela ainda bater com a
    descrição atual da compra — se o Thiago editou o texto na mão depois de criar a
    venda, os itens guardados ficariam desatualizados, então melhor cair pro texto
    simples do que mostrar preço errado."""
    itens = conn.execute(
        "SELECT * FROM itens_compra WHERE compra_id = ? ORDER BY id", (compra["id"],)
    ).fetchall()
    if not itens:
        return []
    juncao = "; ".join(i["descricao"] for i in itens)
    if juncao != (compra["descricao"] or ""):
        return []
    return itens


def acrescentar_produto(conn, compra_id, descricao_item, valor_item, datas_parcelas, valores_parcelas=None):
    """Cliente voltou e levou mais uma peça antes de quitar o carnê: em vez de abrir
    uma segunda venda (e mandar dois carnês pra mesma pessoa), o produto entra na
    compra que já está rolando e o que falta é redividido num carnê só.

    O que já foi pago continua valendo — as parcelas novas dividem só
    (valor_total + item) - pago. Fica registrado no histórico da compra."""
    compra = buscar_compra(conn, compra_id)
    descricao_item = (descricao_item or "").strip()
    valor_item = round(float(valor_item or 0), 2)
    novo_total = round(compra["valor_total"] + valor_item, 2)

    # Só mantém a lista de itens se ela ainda estava íntegra; se a descrição foi
    # editada na mão, a lista já não vale (mesma regra do itens_compra_para_exibir)
    # e insistir nela mostraria preço errado no carnê.
    itens = itens_compra_para_exibir(conn, compra)
    if itens:
        conn.execute(
            "INSERT INTO itens_compra (compra_id, descricao, valor) VALUES (?, ?, ?)",
            (compra_id, descricao_item, valor_item),
        )
        nova_descricao = "; ".join([i["descricao"] for i in itens] + [descricao_item])
    else:
        conn.execute("DELETE FROM itens_compra WHERE compra_id = ?", (compra_id,))
        nova_descricao = f"{compra['descricao']}; {descricao_item}".strip("; ")

    conn.execute(
        "UPDATE compras SET valor_total = ?, descricao = ? WHERE id = ?",
        (novo_total, nova_descricao, compra_id),
    )
    conn.execute(
        "INSERT INTO historico_edicoes (compra_id, campo, valor_antigo, valor_novo, data) VALUES (?, ?, ?, ?, ?)",
        (compra_id, "produto_acrescentado",
         f"R$ {compra['valor_total']:.2f}",
         f"+ {descricao_item} (R$ {valor_item:.2f}) = R$ {novo_total:.2f}", hoje()),
    )
    conn.commit()

    # `datas_parcelas` são as parcelas NOVAS — as que o cliente ainda vai pagar.
    # As que ele já quitou precisam continuar na grade, senão o pagamento antigo
    # ocuparia uma das novas e o Thiago veria 3 parcelas onde pediu 4.
    pagas = [p for p in parcelas_com_status(conn, compra_id) if p["paga"]]
    datas_final = [p["vencimento"] for p in pagas] + list(datas_parcelas)
    valores_final = [p["valor_previsto"] for p in pagas] + list(valores_parcelas or [None] * len(datas_parcelas))
    redefinir_parcelas(conn, compra_id, datas_final, valores_final)
    return {"novo_total": novo_total, "descricao": nova_descricao, "parcelas_mantidas": len(pagas)}


def parcelas_com_status(conn, compra_id):
    """Marca cada parcela como paga e mostra o valor certo pra cada uma — como os
    pagamentos não são amarrados a uma parcela específica (o Thiago só registra "paguei
    R$X"), cada baixa (menos a entrada, que já não faz parte da divisão) preenche a
    próxima parcela em aberto com o valor que realmente foi pago, não com o valor
    previsto lá do cadastro da venda. O que ainda falta divide igual entre as parcelas
    que sobraram, recalculando a cada baixa nova — assim o carnê nunca mostra um número
    que não bate com o que o cliente ainda deve."""
    parcelas = parcelas_compra(conn, compra_id)
    if not parcelas:
        return []
    compra = buscar_compra(conn, compra_id)
    entrada = 0.0
    pagamentos_parcela = []
    for p in pagamentos_compra(conn, compra_id):
        if (p["forma_pagamento"] or "") == "Entrada":
            entrada += p["valor"]
        else:
            pagamentos_parcela.append(p)
    pagamentos_parcela.sort(key=lambda p: (p["data"], p["id"]))

    n = len(parcelas)
    valores = [p["valor_previsto"] for p in parcelas]
    pagas = [False] * n
    saldo_pendente = round(compra["valor_total"] - entrada, 2)
    pendentes = n

    for pagamento in pagamentos_parcela:
        if pendentes == 0:
            break  # pagou mais do que o previsto pras parcelas — sem slot pra encaixar
        idx = pagas.index(False)
        if pendentes == 1:
            # última parcela em aberto: só marca como paga se esse pagamento realmente
            # fechar o que falta — senão fica em aberto mostrando o saldo verdadeiro,
            # pra nunca dar a entender que já quitou sem ter quitado
            if pagamento["valor"] + 0.01 >= saldo_pendente:
                valores[idx] = saldo_pendente
                pagas[idx] = True
                saldo_pendente = 0.0
                pendentes = 0
            else:
                saldo_pendente = round(saldo_pendente - pagamento["valor"], 2)
                valores[idx] = saldo_pendente
            continue
        valores[idx] = pagamento["valor"]
        pagas[idx] = True
        saldo_pendente = round(saldo_pendente - pagamento["valor"], 2)
        pendentes -= 1
        cada = round(saldo_pendente / pendentes, 2)
        restantes_vistos = 0
        for k in range(n):
            if not pagas[k]:
                restantes_vistos += 1
                if restantes_vistos == pendentes:
                    valores[k] = round(saldo_pendente - cada * (pendentes - 1), 2)
                else:
                    valores[k] = cada

    resultado = []
    for i, p in enumerate(parcelas):
        resultado.append({**dict(p), "paga": pagas[i], "valor_previsto": valores[i]})
    return resultado


# ---------- Pagamentos ----------

def registrar_pagamento(conn, compra_id, valor, forma_pagamento, parcela_id=None):
    cur = conn.execute(
        "INSERT INTO pagamentos (compra_id, parcela_id, valor, data, forma_pagamento) VALUES (?, ?, ?, ?, ?)",
        (compra_id, parcela_id, valor, hoje(), forma_pagamento),
    )
    conn.commit()
    return cur.lastrowid


def buscar_pagamento(conn, pagamento_id):
    return conn.execute("SELECT * FROM pagamentos WHERE id = ?", (pagamento_id,)).fetchone()


def pagamentos_compra(conn, compra_id):
    return conn.execute(
        "SELECT * FROM pagamentos WHERE compra_id = ? ORDER BY id DESC", (compra_id,)
    ).fetchall()


def editar_pagamento(conn, pagamento_id, novo_valor, nova_data, nova_forma_pagamento):
    """Edita um pagamento já registrado — inclusive a data (ex.: baixa lançada dia 13,
    mas o Pix caiu dia 10; corrige aqui pra não gerar atraso indevido). Nunca bloqueia,
    só registra a mudança no histórico da compra."""
    pag = buscar_pagamento(conn, pagamento_id)
    mudancas = []
    if str(pag["valor"]) != str(novo_valor):
        mudancas.append(("pagamento_valor", pag["valor"], novo_valor))
    if pag["data"] != nova_data:
        mudancas.append(("pagamento_data", pag["data"], nova_data))
    if (pag["forma_pagamento"] or "") != (nova_forma_pagamento or ""):
        mudancas.append(("pagamento_forma", pag["forma_pagamento"], nova_forma_pagamento))

    conn.execute(
        "UPDATE pagamentos SET valor = ?, data = ?, forma_pagamento = ? WHERE id = ?",
        (novo_valor, nova_data, nova_forma_pagamento, pagamento_id),
    )
    for campo, antigo, novo in mudancas:
        conn.execute(
            "INSERT INTO historico_edicoes (compra_id, campo, valor_antigo, valor_novo, data) VALUES (?, ?, ?, ?, ?)",
            (pag["compra_id"], campo, str(antigo), str(novo), hoje()),
        )
    conn.commit()


def excluir_pagamento(conn, pagamento_id):
    """Estorna um pagamento lançado errado. Fica registrado no histórico da compra."""
    pag = buscar_pagamento(conn, pagamento_id)
    conn.execute(
        "INSERT INTO historico_edicoes (compra_id, campo, valor_antigo, valor_novo, data) VALUES (?, ?, ?, ?, ?)",
        (pag["compra_id"], "pagamento_estornado", f"R$ {pag['valor']:.2f} em {pag['data']}", "estornado", hoje()),
    )
    conn.execute("DELETE FROM pagamentos WHERE id = ?", (pagamento_id,))
    conn.commit()


# ---------- Produtos (sincronizado do CATALOGO.csv do Cláudio) ----------

def listar_produtos(conn, busca=None):
    """Sem `busca`, lista tudo. Com `busca`, filtra em Python (não dá pra fazer
    o SQL LIKE ignorar acento) comparando nome/código/marca já normalizados —
    mesmo critério do resto do app: sem acento, por trecho, não precisa ser
    a palavra inteira nem bater a caixa."""
    linhas = conn.execute("SELECT * FROM produtos ORDER BY marca, nome").fetchall()
    if not busca:
        return linhas
    termo = _normalizar_texto(busca)
    resultado = []
    for p in linhas:
        campos = (p["nome"], p["codigo"], p["marca"])
        if any(termo in _normalizar_texto(campo) for campo in campos if campo):
            resultado.append(p)
    return resultado


def buscar_produto(conn, codigo):
    return conn.execute("SELECT * FROM produtos WHERE codigo = ?", (codigo,)).fetchone()


def upsert_produto(conn, produto: dict):
    conn.execute(
        """
        INSERT INTO produtos (codigo, id_origem, nome, marca, tipo, genero, categoria,
                               numeracao, preco_venda, preco_custo, linha, status_catalogo, atualizado_em)
        VALUES (:codigo, :id_origem, :nome, :marca, :tipo, :genero, :categoria,
                :numeracao, :preco_venda, :preco_custo, :linha, :status_catalogo, :atualizado_em)
        ON CONFLICT(codigo) DO UPDATE SET
            id_origem = excluded.id_origem,
            nome = excluded.nome,
            marca = excluded.marca,
            tipo = excluded.tipo,
            genero = excluded.genero,
            categoria = excluded.categoria,
            numeracao = excluded.numeracao,
            preco_venda = excluded.preco_venda,
            linha = excluded.linha,
            status_catalogo = excluded.status_catalogo,
            atualizado_em = excluded.atualizado_em
        """,
        produto,
    )
    # preco_custo nunca é sobrescrito pelo import — é preenchido à mão dentro do app
    # (o CATALOGO.csv do Cláudio só tem preço de venda, não tem custo).


def definir_custo_produto(conn, codigo, preco_custo):
    conn.execute("UPDATE produtos SET preco_custo = ? WHERE codigo = ?", (preco_custo, codigo))
    conn.commit()


PREFIXO_PRODUTO_MANUAL = "MANUAL"


def gerar_codigo_produto_manual(conn):
    """Gera um código MANUALxxx sequencial, pro cadastro rápido de produto direto
    na tela de venda/compra. Prefixo distinto do padrão do Cláudio (ex.: AD001) pra
    nunca colidir com um código real que venha depois pelo CATALOGO.csv."""
    maior = 0
    linhas = conn.execute(
        "SELECT codigo FROM produtos WHERE codigo LIKE ?", (f"{PREFIXO_PRODUTO_MANUAL}%",)
    ).fetchall()
    for linha in linhas:
        resto = linha["codigo"][len(PREFIXO_PRODUTO_MANUAL):]
        if resto.isdigit():
            maior = max(maior, int(resto))
    return f"{PREFIXO_PRODUTO_MANUAL}{maior + 1:03d}"


def criar_produto_rapido(conn, nome, marca, preco_venda, codigo=None):
    """Cadastro rápido de produto, feito direto da tela de Nova venda/Nova compra
    quando o item não está no catálogo importado. Entra na mesma tabela `produtos`
    usada pelo import do CATALOGO.csv — o upsert por código nunca sobrescreve um
    produto existente aqui porque quem chama já checou que o código está livre."""
    if not codigo:
        codigo = gerar_codigo_produto_manual(conn)
    produto = {
        "codigo": codigo,
        "id_origem": None,
        "nome": nome.strip(),
        "marca": (marca or "").strip() or None,
        "tipo": None,
        "genero": None,
        "categoria": None,
        "numeracao": None,
        "preco_venda": preco_venda,
        "preco_custo": None,
        "linha": None,
        "status_catalogo": "CADASTRO MANUAL (APP)",
        "atualizado_em": hoje(),
    }
    upsert_produto(conn, produto)
    conn.commit()
    return buscar_produto(conn, codigo)


# ---------- Vendas (todas as compras, de todos os clientes, numa lista só) ----------

def listar_vendas(conn):
    linhas = conn.execute(
        """
        SELECT compras.*, clientes.nome AS cliente_nome
        FROM compras
        JOIN clientes ON clientes.id = compras.cliente_id
        ORDER BY compras.data DESC, compras.id DESC
        """
    ).fetchall()
    resultado = []
    for c in linhas:
        saldo, pago = saldo_compra(conn, c)
        resultado.append({**dict(c), "saldo": saldo, "pago": pago})
    return resultado


# ---------- Relatórios ----------

def _atraso_compra(conn, compra):
    """Mesma lógica usada no resumo do painel, isolada aqui pra reaproveitar por cliente."""
    saldo, pago = saldo_compra(conn, compra)
    if saldo <= 0:
        return 0.0, saldo
    parcelas = parcelas_compra(conn, compra["id"])
    if not parcelas:
        return 0.0, saldo
    hoje_str = hoje()
    vencido_previsto = sum(p["valor_previsto"] for p in parcelas if p["vencimento"] <= hoje_str)
    atraso = max(0.0, min(saldo, vencido_previsto - pago))
    return round(atraso, 2), saldo


def vendas_mensais(conn):
    """Total vendido (valor das compras registradas) por mês — não é caixa, é venda."""
    linhas = conn.execute(
        """
        SELECT substr(data, 1, 7) AS mes, COUNT(*) AS qtd, SUM(valor_total) AS total
        FROM compras
        GROUP BY mes
        ORDER BY mes DESC
        """
    ).fetchall()
    return [{"mes": l["mes"], "qtd_compras": l["qtd"], "total_vendido": round(l["total"], 2)} for l in linhas]


def clientes_atrasados(conn):
    """Clientes com pelo menos uma parcela vencida ainda não coberta pelo total pago."""
    resultado = {}
    for c in conn.execute("SELECT * FROM compras").fetchall():
        atraso, saldo = _atraso_compra(conn, c)
        if atraso <= 0:
            continue
        cliente_id = c["cliente_id"]
        resultado.setdefault(cliente_id, {"atraso": 0.0, "num_compras": 0})
        resultado[cliente_id]["atraso"] += atraso
        resultado[cliente_id]["num_compras"] += 1
    lista = []
    for cliente_id, dados in resultado.items():
        cliente = buscar_cliente(conn, cliente_id)
        lista.append({**dict(cliente), "atraso": round(dados["atraso"], 2), "num_compras": dados["num_compras"]})
    lista.sort(key=lambda x: -x["atraso"])
    return lista


def clientes_em_aberto(conn):
    """Clientes com saldo pendente, atrasado ou não — visão ampla de fiado em aberto."""
    resultado = {}
    for c in conn.execute("SELECT * FROM compras").fetchall():
        saldo, _ = saldo_compra(conn, c)
        if saldo <= 0:
            continue
        cliente_id = c["cliente_id"]
        resultado.setdefault(cliente_id, {"saldo": 0.0, "num_compras": 0})
        resultado[cliente_id]["saldo"] += saldo
        resultado[cliente_id]["num_compras"] += 1
    lista = []
    for cliente_id, dados in resultado.items():
        cliente = buscar_cliente(conn, cliente_id)
        lista.append({**dict(cliente), "saldo_total": round(dados["saldo"], 2), "num_compras": dados["num_compras"]})
    lista.sort(key=lambda x: -x["saldo_total"])
    return lista


def clientes_sem_compra(conn, dias):
    """Clientes que não compram há X dias — inclui quem nunca comprou nada."""
    from datetime import timedelta

    corte = (date.today() - timedelta(days=dias)).isoformat()
    lista = []
    for cliente in listar_clientes(conn):
        ultima = conn.execute(
            "SELECT MAX(data) AS ultima FROM compras WHERE cliente_id = ?", (cliente["id"],)
        ).fetchone()["ultima"]
        if ultima is None or ultima < corte:
            lista.append({**dict(cliente), "ultima_compra": ultima})
    lista.sort(key=lambda x: x["ultima_compra"] or "")
    return lista


def produtos_mais_vendidos(conn):
    """Ranking por descrição de produto (texto da própria compra) — quantas vezes
    foi vendido e quanto rendeu no total. Compras com vários itens juntos na mesma
    descrição (ex.: "Tênis A; Tênis B") contam como uma linha só, já que a compra
    não guarda item por item, só a descrição livre digitada na hora da venda."""
    linhas = conn.execute("SELECT descricao, valor_total FROM compras").fetchall()
    agregados = {}
    for l in linhas:
        chave = _normalizar_texto(l["descricao"])
        if chave not in agregados:
            agregados[chave] = {"descricao": l["descricao"], "qtd": 0, "total_vendido": 0.0}
        agregados[chave]["qtd"] += 1
        agregados[chave]["total_vendido"] += l["valor_total"]
    resultado = list(agregados.values())
    for r in resultado:
        r["total_vendido"] = round(r["total_vendido"], 2)
    resultado.sort(key=lambda r: (-r["qtd"], -r["total_vendido"]))
    return resultado


# ---------- Fornecedores ----------

def criar_fornecedor(conn, nome, telefone=""):
    cur = conn.execute(
        "INSERT INTO fornecedores (nome, telefone, criado_em) VALUES (?, ?, ?)",
        (nome.strip(), (telefone or "").strip(), hoje()),
    )
    conn.commit()
    return cur.lastrowid


def listar_fornecedores(conn):
    return conn.execute("SELECT * FROM fornecedores ORDER BY nome").fetchall()


def buscar_fornecedor(conn, fornecedor_id):
    return conn.execute("SELECT * FROM fornecedores WHERE id = ?", (fornecedor_id,)).fetchone()


# ---------- Contas a pagar (saídas: compra, despesa, outra_despesa, retirada) ----------
# "Fornecedores" nas saídas não é uma categoria própria — é um cadastro que
# qualquer conta (compra ou despesa) pode vincular opcionalmente. A categoria
# de verdade é sempre compra/despesa/outra_despesa/retirada.

def criar_conta_pagar(conn, categoria, descricao, valor_total, data_conta, fornecedor_id=None, vencimento=None):
    """`vencimento` é opcional (quando vem de uma despesa recorrente, ou quando o
    Thiago já sabe a data futura de um boleto/parcela de fornecedor) — permite essa
    conta aparecer projetada no "contas a pagar mensal" antes mesmo de ser paga."""
    cur = conn.execute(
        "INSERT INTO contas_pagar (fornecedor_id, categoria, descricao, valor_total, data, vencimento) VALUES (?, ?, ?, ?, ?, ?)",
        (fornecedor_id, categoria, descricao.strip(), valor_total, data_conta, vencimento or None),
    )
    conn.commit()
    return cur.lastrowid


def buscar_conta_pagar(conn, conta_id):
    return conn.execute("SELECT * FROM contas_pagar WHERE id = ?", (conta_id,)).fetchone()


def saldo_conta_pagar(conn, conta):
    pago = conn.execute(
        "SELECT COALESCE(SUM(valor), 0) AS total FROM pagamentos_saida WHERE conta_pagar_id = ?",
        (conta["id"],),
    ).fetchone()["total"]
    return round(conta["valor_total"] - pago, 2), round(pago, 2)


def listar_contas_pagar(conn):
    contas = conn.execute("SELECT * FROM contas_pagar ORDER BY data DESC, id DESC").fetchall()
    resultado = []
    for c in contas:
        saldo, pago = saldo_conta_pagar(conn, c)
        fornecedor = buscar_fornecedor(conn, c["fornecedor_id"]) if c["fornecedor_id"] else None
        resultado.append({**dict(c), "saldo": saldo, "pago": pago, "fornecedor_nome": fornecedor["nome"] if fornecedor else None})
    return resultado


def pagamentos_saida_conta(conn, conta_id):
    return conn.execute(
        "SELECT * FROM pagamentos_saida WHERE conta_pagar_id = ? ORDER BY id DESC", (conta_id,)
    ).fetchall()


def registrar_pagamento_saida(conn, conta_id, valor, forma_pagamento, data_pagamento=None):
    cur = conn.execute(
        "INSERT INTO pagamentos_saida (conta_pagar_id, valor, data, forma_pagamento) VALUES (?, ?, ?, ?)",
        (conta_id, valor, data_pagamento or hoje(), forma_pagamento),
    )
    conn.commit()
    return cur.lastrowid


def buscar_pagamento_saida(conn, pagamento_id):
    return conn.execute("SELECT * FROM pagamentos_saida WHERE id = ?", (pagamento_id,)).fetchone()


def excluir_pagamento_saida(conn, pagamento_id):
    """Estorna uma baixa lançada errado na conta a pagar (ex.: baixa na conta errada).
    O saldo da conta e o fluxo de caixa voltam sozinhos, porque os dois são sempre
    calculados a partir dos pagamentos, nunca guardados fixos."""
    conn.execute("DELETE FROM pagamentos_saida WHERE id = ?", (pagamento_id,))
    conn.commit()


def contas_a_pagar_mensais(conn):
    """Visão mensal do que tem pra pagar, pelo VENCIMENTO de cada conta (não de quando
    foi de fato paga) — mesma lógica do recebimentos_mensais, só que pro lado das
    saídas. Só entra conta com vencimento marcado (as antigas sem essa informação
    ficam de fora dessa visão, mas continuam normais em Contas a Pagar)."""
    contas = conn.execute(
        "SELECT * FROM contas_pagar WHERE vencimento IS NOT NULL AND vencimento != ''"
    ).fetchall()
    resultado = {}
    for c in contas:
        saldo, pago = saldo_conta_pagar(conn, c)
        mes = c["vencimento"][:7]
        resultado.setdefault(mes, {"previsto": 0.0, "pago": 0.0})
        resultado[mes]["previsto"] += c["valor_total"]
        resultado[mes]["pago"] += pago
    lista = []
    for mes, d in resultado.items():
        previsto = round(d["previsto"], 2)
        pago = round(d["pago"], 2)
        lista.append({"mes": mes, "previsto": previsto, "pago": pago, "pendente": round(previsto - pago, 2)})
    lista.sort(key=lambda x: x["mes"], reverse=True)
    return lista


# ---------- Despesas recorrentes (retirada do dono, mensalidade fixa, etc.) ----------
# Servem de "molde": a cada acesso ao fluxo de caixa ou contas a pagar, o sistema
# garante que as próximas ocorrências já estejam lançadas como conta a pagar (sem
# duplicar) — não precisa de tarefa agendada, que o plano grátis do PythonAnywhere
# não tem.

def criar_despesa_recorrente(conn, descricao, categoria, valor, frequencia, data_inicio, data_fim=None):
    cur = conn.execute(
        """INSERT INTO despesas_recorrentes
           (descricao, categoria, valor, frequencia, data_inicio, data_fim, ativo)
           VALUES (?, ?, ?, ?, ?, ?, 1)""",
        (descricao.strip(), categoria, valor, frequencia, data_inicio, data_fim or None),
    )
    conn.commit()
    return cur.lastrowid


def listar_despesas_recorrentes(conn):
    return conn.execute(
        "SELECT * FROM despesas_recorrentes ORDER BY ativo DESC, id DESC"
    ).fetchall()


def buscar_despesa_recorrente(conn, rec_id):
    return conn.execute("SELECT * FROM despesas_recorrentes WHERE id = ?", (rec_id,)).fetchone()


def editar_despesa_recorrente(conn, rec_id, novo_valor):
    """Muda o valor da recorrência dali pra frente — as ocorrências futuras ainda não
    pagas já atualizam sozinhas; o que já foi pago no passado continua registrado com
    o valor de quando foi pago, sem reescrever histórico."""
    conn.execute("UPDATE despesas_recorrentes SET valor = ? WHERE id = ?", (novo_valor, rec_id))
    conn.execute(
        """UPDATE contas_pagar SET valor_total = ?
           WHERE despesa_recorrente_id = ? AND vencimento >= ?
             AND id NOT IN (SELECT conta_pagar_id FROM pagamentos_saida)""",
        (novo_valor, rec_id, hoje()),
    )
    conn.commit()


def encerrar_despesa_recorrente(conn, rec_id):
    """Para de gerar ocorrências novas dessa recorrência — e apaga as ocorrências
    futuras que já tinham sido projetadas e ainda não foram pagas (não faz sentido
    cobrar um mês que o Thiago já avisou que vai parar de pagar)."""
    conn.execute("UPDATE despesas_recorrentes SET ativo = 0 WHERE id = ?", (rec_id,))
    conn.execute(
        """DELETE FROM contas_pagar WHERE despesa_recorrente_id = ? AND vencimento > ?
             AND id NOT IN (SELECT conta_pagar_id FROM pagamentos_saida)""",
        (rec_id, hoje()),
    )
    conn.commit()


def _somar_meses(d, n):
    mes = d.month - 1 + n
    ano = d.year + mes // 12
    mes = mes % 12 + 1
    dia = min(d.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def gerar_ocorrencias_recorrentes(conn, horizonte_meses=3):
    """Garante que toda despesa recorrente ativa já tenha as próximas ocorrências
    lançadas como conta a pagar, até `horizonte_meses` à frente — sem duplicar (cada
    ocorrência fica ligada ao id da recorrência + na mesma data de vencimento).
    Chamado sempre que abre o fluxo de caixa ou contas a pagar."""
    hoje_d = date.fromisoformat(hoje())
    limite = _somar_meses(hoje_d, horizonte_meses)
    for r in conn.execute("SELECT * FROM despesas_recorrentes WHERE ativo = 1").fetchall():
        data_fim = date.fromisoformat(r["data_fim"]) if r["data_fim"] else None
        d = date.fromisoformat(r["data_inicio"])
        while d <= limite:
            if data_fim and d > data_fim:
                break
            existe = conn.execute(
                "SELECT 1 FROM contas_pagar WHERE despesa_recorrente_id = ? AND vencimento = ?",
                (r["id"], d.isoformat()),
            ).fetchone()
            if not existe:
                conn.execute(
                    """INSERT INTO contas_pagar
                       (fornecedor_id, categoria, descricao, valor_total, data, vencimento, despesa_recorrente_id)
                       VALUES (NULL, ?, ?, ?, ?, ?, ?)""",
                    (r["categoria"], r["descricao"], r["valor"], hoje(), d.isoformat(), r["id"]),
                )
            if r["frequencia"] == "semanal":
                d = d + timedelta(days=7)
            elif r["frequencia"] == "quinzenal":
                d = d + timedelta(days=14)
            elif r["frequencia"] == "semestral":
                d = _somar_meses(d, 6)
            else:  # mensal
                d = _somar_meses(d, 1)
    conn.commit()


# ---------- Outras receitas (dinheiro que entrou fora do fluxo normal de venda) ----------

def criar_outra_receita(conn, descricao, valor, data_receita=None):
    cur = conn.execute(
        "INSERT INTO outras_receitas (descricao, valor, data) VALUES (?, ?, ?)",
        (descricao.strip(), valor, data_receita or hoje()),
    )
    conn.commit()
    return cur.lastrowid


def listar_outras_receitas(conn):
    return conn.execute("SELECT * FROM outras_receitas ORDER BY data DESC, id DESC").fetchall()


# ---------- Fluxo de caixa ----------

def recebimentos_mensais(conn):
    """Visão mensal de recebimentos baseada no VENCIMENTO da parcela (não em quando
    o pagamento foi de fato registrado): quanto estava previsto pra cada mês, quanto
    já foi pago (parcela inteira, na ordem — mesma lógica greedy do carnê) e quanto
    ainda está pendente. Cobre o "quanto deveria receber / recebeu / pendente" por mês."""
    compras = conn.execute("SELECT * FROM compras").fetchall()
    resultado = {}
    for c in compras:
        for p in parcelas_com_status(conn, c["id"]):
            mes = p["vencimento"][:7]
            resultado.setdefault(mes, {"previsto": 0.0, "recebido": 0.0})
            resultado[mes]["previsto"] += p["valor_previsto"]
            if p["paga"]:
                resultado[mes]["recebido"] += p["valor_previsto"]
    lista = []
    for mes, d in resultado.items():
        previsto = round(d["previsto"], 2)
        recebido = round(d["recebido"], 2)
        lista.append({"mes": mes, "previsto": previsto, "recebido": recebido, "pendente": round(previsto - recebido, 2)})
    lista.sort(key=lambda x: x["mes"], reverse=True)
    return lista


def entradas_mensais(conn):
    """Dinheiro que realmente entrou no caixa, por mês — recebimentos de clientes
    (tabela `pagamentos`, já alimentada sozinha por toda baixa registrada) e outras
    receitas manuais. Nenhum lançamento duplicado: é a mesma tabela de sempre."""
    resultado = {}
    for l in conn.execute("SELECT substr(data,1,7) AS mes, SUM(valor) AS total FROM pagamentos GROUP BY mes").fetchall():
        resultado.setdefault(l["mes"], {"recebimentos": 0.0, "outras_receitas": 0.0})
        resultado[l["mes"]]["recebimentos"] = round(l["total"], 2)
    for l in conn.execute("SELECT substr(data,1,7) AS mes, SUM(valor) AS total FROM outras_receitas GROUP BY mes").fetchall():
        resultado.setdefault(l["mes"], {"recebimentos": 0.0, "outras_receitas": 0.0})
        resultado[l["mes"]]["outras_receitas"] = round(l["total"], 2)
    return resultado


def saidas_mensais(conn):
    """Dinheiro que realmente saiu do caixa, por mês e por categoria (compra/despesa/
    outra_despesa/retirada) — soma dos pagamentos feitos em contas a pagar. Retirada
    do dono fica separada das outras categorias — é lucro tirado, não custo de operar
    a loja, então não deve se misturar na conta de "quanto a empresa gastou"."""
    linhas = conn.execute(
        """
        SELECT substr(ps.data, 1, 7) AS mes, cp.categoria AS categoria, SUM(ps.valor) AS total
        FROM pagamentos_saida ps
        JOIN contas_pagar cp ON cp.id = ps.conta_pagar_id
        GROUP BY mes, categoria
        """
    ).fetchall()
    resultado = {}
    for l in linhas:
        resultado.setdefault(l["mes"], {"compra": 0.0, "despesa": 0.0, "outra_despesa": 0.0, "retirada": 0.0})
        resultado[l["mes"]][l["categoria"]] = round(l["total"], 2)
    return resultado


def fluxo_caixa_mensal(conn):
    """Visão mensal consolidada — item central do fluxo de caixa. 'Vendas' aqui é só
    uma métrica informativa ao lado (quanto foi vendido no mês, mesmo que ainda não
    recebido); o dinheiro de caixa de verdade é recebimentos + outras receitas menos
    as saídas. Cada baixa de venda ou pagamento de conta já alimenta isso sozinho,
    sem precisar lançar nada duas vezes."""
    entradas = entradas_mensais(conn)
    saidas = saidas_mensais(conn)
    vendas = {v["mes"]: v["total_vendido"] for v in vendas_mensais(conn)}
    meses = set(entradas) | set(saidas) | set(vendas)
    lista = []
    for mes in meses:
        e = entradas.get(mes, {"recebimentos": 0.0, "outras_receitas": 0.0})
        s = saidas.get(mes, {"compra": 0.0, "despesa": 0.0, "outra_despesa": 0.0, "retirada": 0.0})
        total_entradas = round(e["recebimentos"] + e["outras_receitas"], 2)
        total_saidas = round(s["compra"] + s["despesa"] + s["outra_despesa"] + s["retirada"], 2)
        lista.append({
            "mes": mes,
            "vendas": round(vendas.get(mes, 0.0), 2),
            "recebimentos": e["recebimentos"],
            "outras_receitas": e["outras_receitas"],
            "total_entradas": total_entradas,
            "compras": s["compra"],
            "despesas": s["despesa"],
            "outras_despesas": s["outra_despesa"],
            "retiradas": s["retirada"],
            "total_saidas": total_saidas,
            "resultado": round(total_entradas - total_saidas, 2),
        })
    lista.sort(key=lambda x: x["mes"], reverse=True)
    return lista


# ---------- Caixa (saldo do dia a dia) ----------
# Calibra uma vez ("hoje tinha R$X em caixa") e o sistema soma/subtrai sozinho a partir
# daí, usando as mesmas tabelas de sempre (pagamentos, pagamentos_saida, outras
# receitas) — sem lançar nada duas vezes.

def definir_caixa_inicial(conn, saldo, data):
    conn.execute(
        """INSERT INTO caixa_config (id, saldo_inicial, data_inicial) VALUES (1, ?, ?)
           ON CONFLICT(id) DO UPDATE SET saldo_inicial = excluded.saldo_inicial, data_inicial = excluded.data_inicial""",
        (saldo, data),
    )
    conn.commit()


def obter_caixa_config(conn):
    return conn.execute("SELECT * FROM caixa_config WHERE id = 1").fetchone()


def movimentos_do_dia(conn, data_str):
    """Entradas e saídas (baixas) de uma data específica, cada uma com descrição.
    Usado tanto pelo caixa (hoje) quanto pela tela de baixas por dia (qualquer data)."""
    entradas = []
    for p in conn.execute(
        """SELECT p.id, p.valor, p.forma_pagamento, c.descricao, cl.nome AS cliente_nome
           FROM pagamentos p JOIN compras c ON c.id = p.compra_id JOIN clientes cl ON cl.id = c.cliente_id
           WHERE p.data = ? ORDER BY p.id""",
        (data_str,),
    ).fetchall():
        rotulo = "Entrada" if (p["forma_pagamento"] or "") == "Entrada" else "Recebimento"
        entradas.append({
            "descricao": f"{rotulo} de {p['cliente_nome']} — {p['descricao']}",
            "valor": p["valor"],
            "forma_pagamento": p["forma_pagamento"],
        })
    for r in conn.execute(
        "SELECT id, descricao, valor FROM outras_receitas WHERE data = ? ORDER BY id", (data_str,)
    ).fetchall():
        entradas.append({"descricao": r["descricao"], "valor": r["valor"], "forma_pagamento": None})

    saidas = []
    for s in conn.execute(
        """SELECT ps.id, ps.valor, cp.descricao
           FROM pagamentos_saida ps JOIN contas_pagar cp ON cp.id = ps.conta_pagar_id
           WHERE ps.data = ? ORDER BY ps.id""",
        (data_str,),
    ).fetchall():
        saidas.append({"descricao": s["descricao"], "valor": s["valor"]})

    return entradas, saidas


def caixa_status(conn):
    """Saldo de abertura de hoje, os movimentos de hoje (entradas e saídas, cada um
    com descrição) e o saldo atual — calculado a partir do saldo calibrado em
    definir_caixa_inicial. Retorna None se ainda não foi calibrado."""
    config = obter_caixa_config(conn)
    if not config:
        return None
    data_inicial = config["data_inicial"]
    hoje_str = hoje()

    def soma(tabela, coluna_data=None):
        col = coluna_data or "data"
        return conn.execute(
            f"SELECT COALESCE(SUM(valor), 0) AS t FROM {tabela} WHERE {col} > ? AND {col} < ?",
            (data_inicial, hoje_str),
        ).fetchone()["t"]

    entradas_antes = soma("pagamentos") + soma("outras_receitas")
    saidas_antes = soma("pagamentos_saida")
    saldo_abertura = round(config["saldo_inicial"] + entradas_antes - saidas_antes, 2)

    entradas_hoje, saidas_hoje = movimentos_do_dia(conn, hoje_str)

    total_entradas_hoje = round(sum(m["valor"] for m in entradas_hoje), 2)
    total_saidas_hoje = round(sum(m["valor"] for m in saidas_hoje), 2)
    saldo_atual = round(saldo_abertura + total_entradas_hoje - total_saidas_hoje, 2)

    return {
        "data_calibragem": data_inicial,
        "saldo_calibrado": config["saldo_inicial"],
        "saldo_abertura": saldo_abertura,
        "entradas_hoje": entradas_hoje,
        "saidas_hoje": saidas_hoje,
        "total_entradas_hoje": total_entradas_hoje,
        "total_saidas_hoje": total_saidas_hoje,
        "saldo_atual": saldo_atual,
    }


# ---------- Dashboard ----------

def resumo_geral(conn):
    """Total a receber, em atraso (parcela vencida ainda não coberta pelo total pago) e a vencer."""
    compras = conn.execute("SELECT * FROM compras").fetchall()
    total_receber = 0.0
    total_atraso = 0.0
    total_a_vencer = 0.0
    hoje_str = hoje()
    for c in compras:
        saldo, pago = saldo_compra(conn, c)
        if saldo <= 0:
            continue
        total_receber += saldo
        parcelas = parcelas_compra(conn, c["id"])
        if not parcelas:
            total_a_vencer += saldo
            continue
        vencido_previsto = sum(p["valor_previsto"] for p in parcelas if p["vencimento"] <= hoje_str)
        atraso = max(0.0, min(saldo, vencido_previsto - pago))
        total_atraso += atraso
        total_a_vencer += max(0.0, saldo - atraso)
    return {
        "total_receber": round(total_receber, 2),
        "total_atraso": round(total_atraso, 2),
        "total_a_vencer": round(total_a_vencer, 2),
    }
