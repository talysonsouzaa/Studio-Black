# =============================================
#  STUDIO BLACK – app.py
#  Backend Flask com MySQL + serve frontend
# =============================================

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from db import get_connection
import logging
import os

app = Flask(__name__, static_folder='', static_url_path='')
CORS(app)

logging.basicConfig(level=logging.INFO)

# ── Serviços padrão por barbeiro ──
BARBEIROS = ['Borel Barber', 'Junior Barber']
SERVICOS_PADRAO = [
    ('Corte', 40),
    ('Cabelo e Barba (COMBO)', 80),
    ('Luzes + Corte', 150),
    ('Sobrancelhas', 15),
    ('Feminino', 65),
    ('Corte + Barba + Sobrancelha (COMBO)', 95),
    ('Corte + Sobrancelha (PROMO)', 50),
    ('Pai e Filho', 80),
    ('Corte + Lavagem + Escova', 50),
    ('Acabamento Pezinho', 15),
    ('Barboterapia', 40),
]

def garantir_tabela_servicos():
    """Cria a tabela servicos_barbeiro (preços independentes por barbeiro) e migra dados antigos."""
    conn = get_connection()
    if conn is None:
        return
    try:
        cursor = conn.cursor()
        # Nova tabela com coluna barbeiro
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS servicos_barbeiro (
                id        INT AUTO_INCREMENT PRIMARY KEY,
                barbeiro  VARCHAR(100) NOT NULL,
                nome      VARCHAR(200) NOT NULL,
                preco     DECIMAL(10,2) NOT NULL,
                UNIQUE KEY uq_barb_nome (barbeiro, nome)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        conn.commit()

        # Manter tabela antiga para compatibilidade (caso exista)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS servicos (
                id    INT AUTO_INCREMENT PRIMARY KEY,
                nome  VARCHAR(200) NOT NULL UNIQUE,
                preco DECIMAL(10,2) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        conn.commit()

        # Popular servicos_barbeiro se vazia
        cursor.execute("SELECT COUNT(*) FROM servicos_barbeiro")
        total = cursor.fetchone()[0]
        if total == 0:
            # Tentar migrar da tabela antiga
            cursor.execute("SELECT nome, preco FROM servicos")
            antigos = cursor.fetchall()
            base = antigos if antigos else SERVICOS_PADRAO
            registros = []
            for barb in BARBEIROS:
                for nome, preco in base:
                    registros.append((barb, nome, float(preco)))
            cursor.executemany(
                "INSERT IGNORE INTO servicos_barbeiro (barbeiro, nome, preco) VALUES (%s, %s, %s)",
                registros
            )
            conn.commit()
            logging.info('Tabela servicos_barbeiro populada com dados padrão.')
    except Exception as e:
        logging.error(f'Erro ao criar tabela servicos_barbeiro: {e}')
    finally:
        conn.close()

garantir_tabela_servicos()


# ── Expediente padrão (07:00–21:00, Seg a Sáb) ──
DIAS_SEMANA = ['domingo', 'segunda', 'terca', 'quarta', 'quinta', 'sexta', 'sabado']

def garantir_tabela_expediente():
    """Cria tabela de expediente e popula com padrão 07:00-21:00 se vazia."""
    conn = get_connection()
    if conn is None:
        return
    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS expediente (
                id          INT AUTO_INCREMENT PRIMARY KEY,
                barbeiro    VARCHAR(100) NOT NULL,
                dia_semana  VARCHAR(20)  NOT NULL,
                hora_inicio TIME         NOT NULL DEFAULT '07:00:00',
                hora_fim    TIME         NOT NULL DEFAULT '21:00:00',
                fechado     TINYINT(1)   NOT NULL DEFAULT 0,
                UNIQUE KEY uq_exp (barbeiro, dia_semana)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        conn.commit()
        cursor.execute("SELECT COUNT(*) FROM expediente")
        total = cursor.fetchone()[0]
        if total == 0:
            barbeiros = ['Borel Barber', 'Junior Barber']
            registros = []
            for barb in barbeiros:
                for dia in DIAS_SEMANA:
                    fechado = 1 if dia == 'domingo' else 0
                    registros.append((barb, dia, '07:00:00', '21:00:00', fechado))
            cursor.executemany(
                "INSERT IGNORE INTO expediente (barbeiro, dia_semana, hora_inicio, hora_fim, fechado) VALUES (%s,%s,%s,%s,%s)",
                registros
            )
            conn.commit()
            logging.info('Tabela expediente populada com padrão.')
    except Exception as e:
        logging.error(f'Erro ao criar tabela expediente: {e}')
    finally:
        conn.close()

garantir_tabela_expediente()


def garantir_tabela_almoco():
    """Cria tabela de intervalo de almoço por barbeiro."""
    conn = get_connection()
    if conn is None:
        return
    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS intervalo_almoco (
                id          INT AUTO_INCREMENT PRIMARY KEY,
                barbeiro    VARCHAR(100) NOT NULL UNIQUE,
                ativo       TINYINT(1)   NOT NULL DEFAULT 1,
                hora_inicio TIME         NOT NULL DEFAULT '12:00:00',
                hora_fim    TIME         NOT NULL DEFAULT '13:30:00'
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        conn.commit()
        cursor.execute("SELECT COUNT(*) FROM intervalo_almoco")
        if cursor.fetchone()[0] == 0:
            for barb in BARBEIROS:
                cursor.execute(
                    "INSERT IGNORE INTO intervalo_almoco (barbeiro, ativo, hora_inicio, hora_fim) VALUES (%s,1,'12:00:00','13:30:00')",
                    (barb,)
                )
            conn.commit()
            logging.info('Tabela intervalo_almoco populada com padrão.')
    except Exception as e:
        logging.error(f'Erro ao criar tabela intervalo_almoco: {e}')
    finally:
        conn.close()

garantir_tabela_almoco()


# ──────────────────────────────────────────
#  FRONTEND – Servir arquivos estáticos
# ──────────────────────────────────────────
@app.route('/')
def index():
    return send_from_directory('', 'index.html')

@app.route('/admin')
def admin():
    return send_from_directory('', 'admin.html')

@app.route('/cancelar')
def cancelar_page():
    return send_from_directory('', 'cancelar.html')


# ──────────────────────────────────────────
#  GET /horarios
#  Retorna horários JÁ ocupados para
#  um barbeiro em uma data específica.
#  Query params: barbeiro, data (YYYY-MM-DD)
# ──────────────────────────────────────────
@app.route('/horarios', methods=['GET'])
def get_horarios():
    barbeiro = request.args.get('barbeiro', '').strip()
    data     = request.args.get('data', '').strip()

    if not barbeiro or not data:
        return jsonify({'erro': 'Parâmetros "barbeiro" e "data" são obrigatórios.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco de dados.'}), 500

    try:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT horario FROM agendamentos WHERE barbeiro = %s AND data = %s',
            (barbeiro, data)
        )
        rows = cursor.fetchall()
        ocupados = []
        for row in rows:
            h = row[0]
            if hasattr(h, 'seconds'):
                total = h.seconds
                hh = total // 3600
                mm = (total % 3600) // 60
                ocupados.append(f'{hh:02d}:{mm:02d}:00')
            else:
                ocupados.append(str(h))
        return jsonify({'ocupados': ocupados}), 200
    except Exception as e:
        logging.error(f'Erro ao buscar horários: {e}')
        return jsonify({'erro': 'Erro interno ao buscar horários.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  POST /agendar
#  Salva um agendamento se não houver conflito.
#  Body JSON: barbeiro, servico, data, horario
# ──────────────────────────────────────────
# Serviços que duram 60 minutos (ocupam 2 slots de 30min)
SERVICOS_60MIN = {'Cabelo e Barba (COMBO)', 'Pai e Filho', 'Corte + Barba + Sobrancelha (COMBO)'}

def proximo_slot(horario_str):
    """Retorna o slot seguinte (+30min). Ex: '10:00:00' -> '10:30:00'"""
    from datetime import datetime, timedelta
    fmt = '%H:%M:%S' if len(horario_str) == 8 else '%H:%M'
    t = datetime.strptime(horario_str, fmt)
    prox = t + timedelta(minutes=30)
    return prox.strftime('%H:%M:%S')

def _horario_str(h):
    """Converte TIME do MySQL (timedelta ou str) em 'HH:MM:SS'."""
    if hasattr(h, 'seconds'):
        t = h.seconds
        return f'{t // 3600:02d}:{(t % 3600) // 60:02d}:00'
    h = str(h)
    return h if len(h) == 8 else h + ':00'

def excluir_agendamento_completo(cursor, ag):
    """Exclui o agendamento e o slot vinculado (continuação de 60min), seja qual dos dois for informado."""
    from datetime import datetime, timedelta
    PREFIXO = '[continuação] '
    horario = _horario_str(ag['horario'])
    servico = ag['servico']
    cursor.execute('DELETE FROM agendamentos WHERE id = %s', (ag['id'],))
    if servico.startswith(PREFIXO):
        # Veio a continuação: apagar o principal (slot anterior)
        anterior = (datetime.strptime(horario, '%H:%M:%S') - timedelta(minutes=30)).strftime('%H:%M:%S')
        cursor.execute(
            'DELETE FROM agendamentos WHERE barbeiro = %s AND data = %s AND horario = %s AND servico = %s AND nome <=> %s AND telefone <=> %s',
            (ag['barbeiro'], ag['data'], anterior, servico[len(PREFIXO):], ag['nome'], ag['telefone'])
        )
    elif servico in SERVICOS_60MIN:
        # Veio o principal: apagar a continuação (slot seguinte)
        cursor.execute(
            'DELETE FROM agendamentos WHERE barbeiro = %s AND data = %s AND horario = %s AND servico = %s AND nome <=> %s AND telefone <=> %s',
            (ag['barbeiro'], ag['data'], proximo_slot(horario), PREFIXO + servico, ag['nome'], ag['telefone'])
        )

@app.route('/agendar', methods=['POST'])
def agendar():
    dados = request.get_json()
    if not dados:
        return jsonify({'erro': 'Corpo da requisição inválido.'}), 400

    barbeiro = dados.get('barbeiro', '').strip()
    servico  = dados.get('servico', '').strip()
    data     = dados.get('data', '').strip()
    horario  = dados.get('horario', '').strip()
    nome     = dados.get('nome', '').strip()
    telefone = dados.get('telefone', '').strip()

    if not all([barbeiro, servico, data, horario]):
        return jsonify({'erro': 'Todos os campos são obrigatórios: barbeiro, servico, data, horario.'}), 400

    eh_60min = servico in SERVICOS_60MIN
    horario_fmt = horario if ':' in horario else horario + ':00'
    if len(horario_fmt) == 5:
        horario_fmt += ':00'
    horario_extra = proximo_slot(horario_fmt) if eh_60min else None

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco de dados.'}), 500

    try:
        cursor = conn.cursor()

        # Verificar slot principal
        cursor.execute(
            'SELECT id FROM agendamentos WHERE barbeiro = %s AND data = %s AND horario = %s',
            (barbeiro, data, horario_fmt)
        )
        if cursor.fetchone():
            return jsonify({'erro': 'Este horário já está reservado. Escolha outro horário.'}), 409

        # Verificar slot extra (60min)
        if horario_extra:
            cursor.execute(
                'SELECT id FROM agendamentos WHERE barbeiro = %s AND data = %s AND horario = %s',
                (barbeiro, data, horario_extra)
            )
            if cursor.fetchone():
                return jsonify({'erro': 'Este serviço dura 60 minutos e o próximo horário já está ocupado. Escolha outro horário.'}), 409

        # Inserir agendamento principal
        cursor.execute(
            'INSERT INTO agendamentos (barbeiro, servico, data, horario, nome, telefone) VALUES (%s, %s, %s, %s, %s, %s)',
            (barbeiro, servico, data, horario_fmt, nome, telefone)
        )
        agendamento_id = cursor.lastrowid

        # Inserir slot extra como bloqueio vinculado
        if horario_extra:
            cursor.execute(
                'INSERT INTO agendamentos (barbeiro, servico, data, horario, nome, telefone) VALUES (%s, %s, %s, %s, %s, %s)',
                (barbeiro, f'[continuação] {servico}', data, horario_extra, nome, telefone)
            )

        conn.commit()
        logging.info(f'Agendamento salvo: {barbeiro} | {servico} | {data} | {horario_fmt} | {nome}{"| +60min" if eh_60min else ""}')
        return jsonify({'mensagem': 'Agendamento realizado com sucesso!', 'id': agendamento_id}), 201

    except Exception as e:
        conn.rollback()
        logging.error(f'Erro ao agendar: {e}')
        return jsonify({'erro': 'Erro interno ao salvar o agendamento.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  Rota de saúde (health check)
# ──────────────────────────────────────────
@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'app': 'Studio Black API'}), 200


# ──────────────────────────────────────────
#  GET /admin/agendamentos
# ──────────────────────────────────────────
@app.route('/admin/agendamentos', methods=['GET'])
def admin_agendamentos():
    barbeiro = request.args.get('barbeiro', '').strip()
    data     = request.args.get('data', '').strip()

    if not barbeiro or not data:
        return jsonify({'erro': 'Parâmetros obrigatórios: barbeiro, data.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor(dictionary=True)
        sql = (
            "SELECT id, barbeiro, servico, data, "
            "CAST(horario AS CHAR) as horario, nome, telefone "
            "FROM agendamentos "
            "WHERE barbeiro = %s AND data = %s "
            "ORDER BY horario ASC"
        )
        cursor.execute(sql, (barbeiro, data))
        rows = cursor.fetchall()
        for r in rows:
            if hasattr(r['data'], 'isoformat'):
                r['data'] = r['data'].isoformat()
        return jsonify(rows), 200
    except Exception as e:
        logging.error(f'Erro admin/agendamentos: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /admin/historico
# ──────────────────────────────────────────
@app.route('/admin/historico', methods=['GET'])
def admin_historico():
    barbeiro    = request.args.get('barbeiro', '').strip()
    data_filtro = request.args.get('data', '').strip()

    if not barbeiro:
        return jsonify({'erro': 'Parâmetro obrigatório: barbeiro.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor(dictionary=True)
        if data_filtro:
            sql = (
                "SELECT id, barbeiro, servico, data, "
                "CAST(horario AS CHAR) as horario, nome, telefone "
                "FROM agendamentos "
                "WHERE barbeiro = %s AND data = %s "
                "ORDER BY data DESC, horario ASC"
            )
            cursor.execute(sql, (barbeiro, data_filtro))
        else:
            sql = (
                "SELECT id, barbeiro, servico, data, "
                "CAST(horario AS CHAR) as horario, nome, telefone "
                "FROM agendamentos "
                "WHERE barbeiro = %s "
                "ORDER BY data DESC, horario ASC "
                "LIMIT 200"
            )
            cursor.execute(sql, (barbeiro,))
        rows = cursor.fetchall()
        for r in rows:
            if hasattr(r['data'], 'isoformat'):
                r['data'] = r['data'].isoformat()
        return jsonify(rows), 200
    except Exception as e:
        logging.error(f'Erro admin/historico: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  DELETE /admin/cancelar/<id>
# ──────────────────────────────────────────
@app.route('/admin/cancelar/<int:agendamento_id>', methods=['DELETE'])
def admin_cancelar(agendamento_id):
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute('SELECT * FROM agendamentos WHERE id = %s', (agendamento_id,))
        ag = cursor.fetchone()
        if not ag:
            return jsonify({'erro': 'Agendamento não encontrado.'}), 404

        excluir_agendamento_completo(cursor, ag)
        conn.commit()

        if hasattr(ag['data'], 'isoformat'):
            ag['data'] = ag['data'].isoformat()
        horario = ag['horario']
        if hasattr(horario, 'seconds'):
            total = horario.seconds
            hh = total // 3600
            mm = (total % 3600) // 60
            ag['horario'] = f'{hh:02d}:{mm:02d}:00'
        else:
            ag['horario'] = str(horario)

        logging.info(f'Agendamento {agendamento_id} cancelado pelo admin.')
        return jsonify({'mensagem': 'Cancelado com sucesso.', 'agendamento': ag}), 200
    except Exception as e:
        conn.rollback()
        logging.error(f'Erro ao cancelar: {e}')
        return jsonify({'erro': 'Erro interno ao cancelar.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /cancelar/<id>  – cliente ver agendamento
# ──────────────────────────────────────────
@app.route('/cancelar/<int:agendamento_id>', methods=['GET'])
def cliente_ver_cancelamento(agendamento_id):
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute('SELECT * FROM agendamentos WHERE id = %s', (agendamento_id,))
        ag = cursor.fetchone()
        if not ag:
            return jsonify({'erro': 'Agendamento não encontrado ou já cancelado.'}), 404
        if hasattr(ag['data'], 'isoformat'):
            ag['data'] = ag['data'].isoformat()
        horario = ag['horario']
        if hasattr(horario, 'seconds'):
            total = horario.seconds
            hh = total // 3600
            mm = (total % 3600) // 60
            ag['horario'] = f'{hh:02d}:{mm:02d}:00'
        else:
            ag['horario'] = str(horario)
        return jsonify(ag), 200
    except Exception as e:
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  DELETE /cancelar/<id>  – cliente confirmar
# ──────────────────────────────────────────
@app.route('/cancelar/<int:agendamento_id>', methods=['DELETE'])
def cliente_cancelar(agendamento_id):
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute('SELECT * FROM agendamentos WHERE id = %s', (agendamento_id,))
        ag = cursor.fetchone()
        if not ag:
            return jsonify({'erro': 'Agendamento não encontrado ou já cancelado.'}), 404
        excluir_agendamento_completo(cursor, ag)
        conn.commit()
        logging.info(f'Agendamento {agendamento_id} cancelado pelo cliente.')
        return jsonify({'mensagem': 'Agendamento cancelado com sucesso!'}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /bloqueios
# ──────────────────────────────────────────
@app.route('/bloqueios', methods=['GET'])
def get_bloqueios():
    barbeiro = request.args.get('barbeiro', '').strip()
    data     = request.args.get('data', '').strip()

    if not barbeiro or not data:
        return jsonify({'erro': 'Parâmetros obrigatórios: barbeiro, data.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT horario FROM horarios_bloqueados WHERE barbeiro = %s AND data = %s',
            (barbeiro, data)
        )
        rows = cursor.fetchall()
        bloqueados = []
        for row in rows:
            h = row[0]
            if hasattr(h, 'seconds'):
                total = h.seconds
                hh = total // 3600
                mm = (total % 3600) // 60
                bloqueados.append(f'{hh:02d}:{mm:02d}:00')
            else:
                bloqueados.append(str(h))
        return jsonify({'bloqueados': bloqueados}), 200
    except Exception as e:
        logging.error(f'Erro ao buscar bloqueios: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  POST /admin/bloquear
# ──────────────────────────────────────────
@app.route('/admin/bloquear', methods=['POST'])
def admin_bloquear():
    dados = request.get_json()
    if not dados:
        return jsonify({'erro': 'Corpo inválido.'}), 400

    barbeiro = dados.get('barbeiro', '').strip()
    data     = dados.get('data', '').strip()
    horario  = dados.get('horario', '').strip()

    if not all([barbeiro, data, horario]):
        return jsonify({'erro': 'Campos obrigatórios: barbeiro, data, horario.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id FROM agendamentos WHERE barbeiro = %s AND data = %s AND horario = %s',
            (barbeiro, data, horario)
        )
        if cursor.fetchone():
            return jsonify({'erro': 'Já existe um agendamento neste horário.'}), 409

        cursor.execute(
            'SELECT id FROM horarios_bloqueados WHERE barbeiro = %s AND data = %s AND horario = %s',
            (barbeiro, data, horario)
        )
        if cursor.fetchone():
            return jsonify({'erro': 'Horário já está bloqueado.'}), 409

        cursor.execute(
            'INSERT INTO horarios_bloqueados (barbeiro, data, horario) VALUES (%s, %s, %s)',
            (barbeiro, data, horario)
        )
        conn.commit()
        logging.info(f'Horário bloqueado: {barbeiro} | {data} | {horario}')
        return jsonify({'mensagem': 'Horário bloqueado com sucesso.'}), 201
    except Exception as e:
        conn.rollback()
        logging.error(f'Erro ao bloquear: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  DELETE /admin/bloquear
# ──────────────────────────────────────────
@app.route('/admin/bloquear', methods=['DELETE'])
def admin_desbloquear():
    dados = request.get_json()
    if not dados:
        return jsonify({'erro': 'Corpo inválido.'}), 400

    barbeiro = dados.get('barbeiro', '').strip()
    data     = dados.get('data', '').strip()
    horario  = dados.get('horario', '').strip()

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor()
        cursor.execute(
            'DELETE FROM horarios_bloqueados WHERE barbeiro = %s AND data = %s AND horario = %s',
            (barbeiro, data, horario)
        )
        conn.commit()
        return jsonify({'mensagem': 'Bloqueio removido com sucesso.'}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /admin/bloqueios
# ──────────────────────────────────────────
@app.route('/admin/bloqueios', methods=['GET'])
def admin_listar_bloqueios():
    barbeiro = request.args.get('barbeiro', '').strip()
    data     = request.args.get('data', '').strip()

    if not barbeiro or not data:
        return jsonify({'erro': 'Parâmetros obrigatórios: barbeiro, data.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT horario FROM horarios_bloqueados WHERE barbeiro = %s AND data = %s ORDER BY horario ASC',
            (barbeiro, data)
        )
        rows = cursor.fetchall()
        bloqueados = []
        for row in rows:
            h = row[0]
            if hasattr(h, 'seconds'):
                total = h.seconds
                hh = total // 3600
                mm = (total % 3600) // 60
                bloqueados.append(f'{hh:02d}:{mm:02d}:00')
            else:
                bloqueados.append(str(h))
        return jsonify({'bloqueados': bloqueados}), 200
    except Exception as e:
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()



# ──────────────────────────────────────────
#  GET /admin/servicos  – listar serviços do barbeiro
# ──────────────────────────────────────────
@app.route('/admin/servicos', methods=['GET'])
def admin_listar_servicos():
    barbeiro = request.args.get('barbeiro', '').strip()
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        if barbeiro:
            cursor.execute("SELECT id, nome, preco FROM servicos_barbeiro WHERE barbeiro=%s ORDER BY id ASC", (barbeiro,))
        else:
            # fallback: retorna Borel
            cursor.execute("SELECT id, nome, preco FROM servicos_barbeiro WHERE barbeiro='Borel Barber' ORDER BY id ASC")
        rows = cursor.fetchall()
        for r in rows:
            r['preco'] = float(r['preco'])
        return jsonify(rows), 200
    except Exception as e:
        logging.error(f'Erro ao listar servicos: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  PUT /admin/servicos/<id>  – editar preço (por barbeiro)
# ──────────────────────────────────────────
@app.route('/admin/servicos/<int:servico_id>', methods=['PUT'])
def admin_editar_servico(servico_id):
    dados = request.get_json()
    if not dados:
        return jsonify({'erro': 'Corpo da requisição inválido.'}), 400

    nome     = dados.get('nome', '').strip()
    preco    = dados.get('preco')
    barbeiro = dados.get('barbeiro', '').strip()

    if not nome or preco is None or not barbeiro:
        return jsonify({'erro': 'Campos obrigatórios: nome, preco, barbeiro.'}), 400

    try:
        preco = float(preco)
        if preco < 0:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({'erro': 'Preço inválido.'}), 400

    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM servicos_barbeiro WHERE id = %s AND barbeiro = %s", (servico_id, barbeiro))
        if not cursor.fetchone():
            return jsonify({'erro': 'Serviço não encontrado.'}), 404

        cursor.execute(
            "UPDATE servicos_barbeiro SET nome = %s, preco = %s WHERE id = %s AND barbeiro = %s",
            (nome, preco, servico_id, barbeiro)
        )
        conn.commit()
        logging.info(f'Serviço {servico_id} ({barbeiro}) atualizado: {nome} | R$ {preco}')
        return jsonify({'mensagem': 'Serviço atualizado com sucesso!', 'id': servico_id, 'nome': nome, 'preco': preco}), 200
    except Exception as e:
        conn.rollback()
        logging.error(f'Erro ao editar servico: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /servicos  – rota pública (filtra por barbeiro)
# ──────────────────────────────────────────
@app.route('/servicos', methods=['GET'])
def listar_servicos_publico():
    barbeiro = request.args.get('barbeiro', '').strip()
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        if barbeiro:
            cursor.execute("SELECT nome, preco FROM servicos_barbeiro WHERE barbeiro=%s ORDER BY id ASC", (barbeiro,))
        else:
            cursor.execute("SELECT nome, preco FROM servicos ORDER BY id ASC")
        rows = cursor.fetchall()
        for r in rows:
            r['preco'] = float(r['preco'])
        return jsonify(rows), 200
    except Exception as e:
        logging.error(f'Erro ao listar servicos publico: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()



# ──────────────────────────────────────────
#  GET /admin/expediente  – buscar expediente do barbeiro
# ──────────────────────────────────────────
@app.route('/admin/expediente', methods=['GET'])
def admin_get_expediente():
    barbeiro = request.args.get('barbeiro', '').strip()
    if not barbeiro:
        return jsonify({'erro': 'Parâmetro obrigatório: barbeiro.'}), 400
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT dia_semana, CAST(hora_inicio AS CHAR) as hora_inicio, "
            "CAST(hora_fim AS CHAR) as hora_fim, fechado "
            "FROM expediente WHERE barbeiro = %s ORDER BY FIELD(dia_semana,"
            "'domingo','segunda','terca','quarta','quinta','sexta','sabado')",
            (barbeiro,)
        )
        rows = cursor.fetchall()
        return jsonify(rows), 200
    except Exception as e:
        logging.error(f'Erro ao buscar expediente: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  PUT /admin/expediente  – salvar expediente do barbeiro
# ──────────────────────────────────────────
@app.route('/admin/expediente', methods=['PUT'])
def admin_salvar_expediente():
    dados = request.get_json()
    barbeiro = (dados or {}).get('barbeiro', '').strip()
    dias     = (dados or {}).get('dias', [])
    if not barbeiro or not dias:
        return jsonify({'erro': 'Campos obrigatórios: barbeiro, dias.'}), 400
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor()
        for d in dias:
            cursor.execute(
                "INSERT INTO expediente (barbeiro, dia_semana, hora_inicio, hora_fim, fechado) "
                "VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
                "hora_inicio=VALUES(hora_inicio), hora_fim=VALUES(hora_fim), fechado=VALUES(fechado)",
                (barbeiro, d['dia_semana'], d['hora_inicio'], d['hora_fim'], 1 if d.get('fechado') else 0)
            )
        conn.commit()
        logging.info(f'Expediente salvo para {barbeiro}')
        return jsonify({'mensagem': 'Expediente salvo com sucesso!'}), 200
    except Exception as e:
        conn.rollback()
        logging.error(f'Erro ao salvar expediente: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /expediente  – rota pública (para o site do cliente)
# ──────────────────────────────────────────
@app.route('/expediente', methods=['GET'])
def get_expediente_publico():
    barbeiro = request.args.get('barbeiro', '').strip()
    if not barbeiro:
        return jsonify({'erro': 'Parâmetro obrigatório: barbeiro.'}), 400
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT dia_semana, CAST(hora_inicio AS CHAR) as hora_inicio, "
            "CAST(hora_fim AS CHAR) as hora_fim, fechado "
            "FROM expediente WHERE barbeiro = %s",
            (barbeiro,)
        )
        rows = cursor.fetchall()
        return jsonify(rows), 200
    except Exception as e:
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /admin/almoco  – buscar intervalo de almoço do barbeiro
# ──────────────────────────────────────────
@app.route('/admin/almoco', methods=['GET'])
def admin_get_almoco():
    barbeiro = request.args.get('barbeiro', '').strip()
    if not barbeiro:
        return jsonify({'erro': 'Parâmetro obrigatório: barbeiro.'}), 400
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT ativo, CAST(hora_inicio AS CHAR) as hora_inicio, CAST(hora_fim AS CHAR) as hora_fim "
            "FROM intervalo_almoco WHERE barbeiro = %s",
            (barbeiro,)
        )
        row = cursor.fetchone()
        if not row:
            row = {'ativo': 1, 'hora_inicio': '12:00:00', 'hora_fim': '13:30:00'}
        return jsonify(row), 200
    except Exception as e:
        logging.error(f'Erro ao buscar almoco: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  PUT /admin/almoco  – salvar intervalo de almoço
# ──────────────────────────────────────────
@app.route('/admin/almoco', methods=['PUT'])
def admin_salvar_almoco():
    dados = request.get_json()
    barbeiro    = (dados or {}).get('barbeiro', '').strip()
    ativo       = (dados or {}).get('ativo', 1)
    hora_inicio = (dados or {}).get('hora_inicio', '12:00:00')
    hora_fim    = (dados or {}).get('hora_fim', '13:30:00')
    if not barbeiro:
        return jsonify({'erro': 'Campo obrigatório: barbeiro.'}), 400
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO intervalo_almoco (barbeiro, ativo, hora_inicio, hora_fim) VALUES (%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE ativo=VALUES(ativo), hora_inicio=VALUES(hora_inicio), hora_fim=VALUES(hora_fim)",
            (barbeiro, 1 if ativo else 0, hora_inicio, hora_fim)
        )
        conn.commit()
        logging.info(f'Almoço salvo para {barbeiro}: ativo={ativo} {hora_inicio}-{hora_fim}')
        return jsonify({'mensagem': 'Intervalo de almoço salvo!'}), 200
    except Exception as e:
        conn.rollback()
        logging.error(f'Erro ao salvar almoco: {e}')
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


# ──────────────────────────────────────────
#  GET /almoco  – rota pública (para bloquear horários no site)
# ──────────────────────────────────────────
@app.route('/almoco', methods=['GET'])
def get_almoco_publico():
    barbeiro = request.args.get('barbeiro', '').strip()
    if not barbeiro:
        return jsonify({'erro': 'Parâmetro obrigatório: barbeiro.'}), 400
    conn = get_connection()
    if conn is None:
        return jsonify({'erro': 'Falha ao conectar ao banco.'}), 500
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT ativo, CAST(hora_inicio AS CHAR) as hora_inicio, CAST(hora_fim AS CHAR) as hora_fim "
            "FROM intervalo_almoco WHERE barbeiro = %s",
            (barbeiro,)
        )
        row = cursor.fetchone()
        if not row:
            row = {'ativo': 1, 'hora_inicio': '12:00:00', 'hora_fim': '13:30:00'}
        return jsonify(row), 200
    except Exception as e:
        return jsonify({'erro': 'Erro interno.'}), 500
    finally:
        conn.close()


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)
