import logging
import os
import re
import sqlite3
import datetime
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# Configura o log
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)


TOKEN = os.environ.get("") # Substitua a linha do TOKEN por esta

# Dicionário de Meses
MESES_MAPA = {
    'janeiro': '01', 'jan': '01', '1': '01', 'fevereiro': '02', 'fev': '02', '2': '02',
    'marco': '03', 'mar': '03', '3': '03', 'abril': '04', 'abr': '04', '4': '04',
    'maio': '05', 'mai': '05', '5': '05', 'junho': '06', 'jun': '06', '6': '06',
    'julho': '07', 'jul': '07', '7': '07', 'agosto': '08', 'ago': '08', '8': '08',
    'setembro': '09', 'set': '09', '9': '09', 'outubro': '10', 'out': '10', '10': '10',
    'novembro': '11', 'nov': '11', '11': '11', 'dezembro': '12', 'dez': '12', '12': '12',
}

# Função do Banco de Dados
def setup_database():
    """Cria as tabelas de gastos e limites no banco de dados SQLite."""
    with sqlite3.connect("gastos.db") as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS gastos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                categoria TEXT NOT NULL,
                valor REAL NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS limites (
                user_id INTEGER PRIMARY KEY,
                valor_limite REAL NOT NULL
            )
        """)
        conn.commit()

# Função auxiliar para pegar o total do mês
def get_total_mes_atual(user_id, conn):
    """Calcula o total de gastos do usuário no mês atual."""
    cursor = conn.cursor()
    query = """
        SELECT SUM(valor) 
        FROM gastos 
        WHERE user_id = ? 
          AND strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')
    """
    cursor.execute(query, (user_id,))
    resultado = cursor.fetchone()
    return resultado[0] if resultado and resultado[0] is not None else 0

# Função auxiliar para checar o limite
async def check_limite(user_id, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Verifica se o usuário atingiu o limite e envia um aviso."""
    try:
        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT valor_limite FROM limites WHERE user_id = ?", (user_id,))
            resultado_limite = cursor.fetchone()
            
            if not resultado_limite:
                return 

            limite = resultado_limite[0]
            total_gasto = get_total_mes_atual(user_id, conn)

            aviso = None
            if total_gasto > limite:
                aviso = f"🚨 ATENÇÃO! Você ultrapassou seu limite de R$ {limite:.2f}! Gasto atual: R$ {total_gasto:.2f}"
            elif total_gasto >= limite * 0.9: 
                aviso = f"⚠️ Cuidado! Você atingiu {int((total_gasto/limite)*100)}% do seu limite de R$ {limite:.2f}. Gasto atual: R$ {total_gasto:.2f}"
            
            if aviso:
                await context.bot.send_message(chat_id=user_id, text=aviso)

    except Exception as e:
        logging.error(f"Erro ao verificar limite para user_id {user_id}: {e}")

# Função /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    nome_usuario = update.effective_user.first_name
    await update.message.reply_text(f"Olá, {nome_usuario}! Estou pronto.\nUse /ajuda para ver todos os comandos.")

# Função para anotar gastos
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Lê a mensagem do usuário, extrai o gasto, salva e VERIFICA O LIMITE."""
    texto_mensagem = update.message.text
    user_id = update.effective_user.id
    
    match = re.match(r'([a-zA-Z\u00C0-\u017F\s]+)\s+([\d\.,]+)', texto_mensagem)
    
    if match:
        try:
            categoria = match.group(1).strip()
            valor_str = match.group(2).replace(',', '.') 
            valor = float(valor_str)
            data = datetime.datetime.now().isoformat()
            
            with sqlite3.connect("gastos.db") as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO gastos (user_id, data, categoria, valor) VALUES (?, ?, ?, ?)",
                    (user_id, data, categoria, valor)
                )
                conn.commit()
            
            await update.message.reply_text(f"✅ Anotado: R$ {valor:.2f} em '{categoria}'")
            await check_limite(user_id, context) # Verifica o limite
            
        except Exception as e:
            await update.message.reply_text(f"Não entendi o valor. Tente algo como 'uber 23.40'. Erro: {e}")
            logging.error(f"Erro ao processar: {texto_mensagem}. Erro: {e}")
    else:
        # Se não for um comando de gasto, e não for um comando (que é tratado por outro handler), avisa.
        if not texto_mensagem.startswith('/'):
            await update.message.reply_text("Não entendi. Envie no formato: `categoria valor` ou use /ajuda para ver os comandos.")


# --- ESTA É A NOVA FUNÇÃO ---
async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Envia uma mensagem com a lista de todos os comandos."""
    
    # Esta é a string (texto) que o bot vai enviar.
    # Usamos ` (crase) para formatar os comandos e _ (underline) para itálico.
    texto_ajuda = """
*Aqui está o que eu sei fazer:*

*Registrando Gastos:*
`categoria valor` - _Registra um novo gasto (ex: `ifood 20.50`)_

*Consultas:*
`/total` - _Mostra o total gasto no mês atual._
`/categorias` - _Mostra o resumo por categoria do mês atual._
`/mes [mês]` - _Lista todos os gastos de um mês (ex: `/mes novembro` ou `/mes 10`)._

*Gerenciando Limites:*
`/limite [valor]` - _Define seu limite de gastos (ex: `/limite 2000`)._
`/removelimite` - _Remove o limite de gastos._

*Corrigindo Lançamentos:*
`/undo` - _Apaga o *último* gasto que você registrou._
`/apagar [ID]` - _Apaga um gasto antigo (use `/mes` para ver o ID)._
`/resetar_mes` - _Apaga *todos* os gastos do mês atual._

*Ajuda:*
`/ajuda` - _Mostra esta mensagem de ajuda._
"""
    
    # Envia a mensagem. parse_mode='Markdown' permite a formatação.
    await update.message.reply_text(texto_ajuda, parse_mode='Markdown')
# --- FIM DA NOVA FUNÇÃO ---


# Função /total
async def total(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Soma todos os gastos do usuário DO MÊS ATUAL e envia o total."""
    user_id = update.effective_user.id
    try:
        with sqlite3.connect("gastos.db") as conn:
            total_gasto = get_total_mes_atual(user_id, conn)
            
            if total_gasto == 0:
                await update.message.reply_text("Você ainda não registrou nenhum gasto *neste mês*.")
            else:
                await update.message.reply_text(f"Seu gasto total *deste mês* até agora é: R$ {total_gasto:.2f}")

    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao calcular o total: {e}")
        logging.error(f"Erro ao calcular total para user_id {user_id}: {e}")

# Função /mes (listar gastos)
async def listar_mes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Lista todos os gastos de um mês específico, INCLUINDO O ID."""
    user_id = update.effective_user.id
    
    if not context.args:
        await update.message.reply_text("Por favor, me diga qual mês você quer ver. Ex: /mes novembro ou /mes 11")
        return
    
    mes_input = context.args[0].lower()
    mes_num = MESES_MAPA.get(mes_input)
    
    if not mes_num:
        await update.message.reply_text(f"Não reconheci o mês '{mes_input}'. Tente 'outubro', 'nov' ou '10'.")
        return

    ano_atual = datetime.datetime.now().strftime('%Y')
    ano_mes_busca = f"{ano_atual}-{mes_num}" 
    
    try:
        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            query = """
                SELECT id, data, categoria, valor 
                FROM gastos 
                WHERE user_id = ? 
                  AND strftime('%Y-%m', data) = ?
                ORDER BY data ASC
            """
            cursor.execute(query, (user_id, ano_mes_busca))
            
            gastos = cursor.fetchall() 
            
            if not gastos:
                await update.message.reply_text(f"Nenhum gasto encontrado para {mes_input.capitalize()} de {ano_atual}.")
                return
            
            mensagem_resposta = f"Gastos de *{mes_input.capitalize()} de {ano_atual}*:\n(Use /apagar [ID] para remover)\n\n"
            total_mes = 0
            
            for gasto in gastos:
                gasto_id, data_iso, categoria, valor = gasto
                data_formatada = datetime.datetime.fromisoformat(data_iso).strftime('%d/%m')
                mensagem_resposta += f"`ID {gasto_id}`: Dia {data_formatada}: {categoria} - R$ {valor:.2f}\n"
                total_mes += valor
            
            mensagem_resposta += f"\n*Total do mês:* R$ {total_mes:.2f}"
            await update.message.reply_text(mensagem_resposta, parse_mode='Markdown')

    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao listar os gastos: {e}")
        logging.error(f"Erro ao listar gastos para user_id {user_id}: {e}")

# Função /undo
async def undo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Apaga o último gasto registrado pelo usuário."""
    user_id = update.effective_user.id
    try:
        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, categoria, valor FROM gastos WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,)
            )
            ultimo_gasto = cursor.fetchone()
            
            if not ultimo_gasto:
                await update.message.reply_text("Nenhum gasto para apagar.")
                return
            
            gasto_id, categoria, valor = ultimo_gasto
            cursor.execute("DELETE FROM gastos WHERE id = ?", (gasto_id,))
            conn.commit()
            
            await update.message.reply_text(f"✅ Último lançamento apagado: R$ {valor:.2f} - '{categoria}'")

    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao apagar o lançamento: {e}")
        logging.error(f"Erro ao dar undo para user_id {user_id}: {e}")

# Função /limite
async def definir_limite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Define ou atualiza o limite de gastos mensal do usuário."""
    user_id = update.effective_user.id
    
    if not context.args:
        await update.message.reply_text("Por favor, informe um valor. Ex: /limite 2000")
        return
    
    try:
        valor_limite_str = context.args[0].replace(',', '.')
        valor_limite = float(valor_limite_str)
        
        if valor_limite <= 0:
            await update.message.reply_text("O limite deve ser um valor positivo.")
            return

        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO limites (user_id, valor_limite) VALUES (?, ?)",
                (user_id, valor_limite)
            )
            conn.commit()
        
        await update.message.reply_text(f"✅ Limite de gastos mensal definido para R$ {valor_limite:.2f}.")
        await check_limite(user_id, context) 
    
    except ValueError:
        await update.message.reply_text("Valor inválido. Use apenas números. Ex: /limite 2000.50")
    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao definir o limite: {e}")
        logging.error(f"Erro ao definir limite para user_id {user_id}: {e}")

# Função /removelimite
async def remover_limite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Remove o limite de gastos mensal do usuário."""
    user_id = update.effective_user.id
    try:
        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM limites WHERE user_id = ?", (user_id,))
            conn.commit()
        await update.message.reply_text("✅ Seu limite de gastos foi removido.")
    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao remover o limite: {e}")
        logging.error(f"Erro ao remover limite para user_id {user_id}: {e}")

# Função /resetar_mes
async def resetar_mes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Apaga TODOS os gastos do usuário do MÊS ATUAL."""
    user_id = update.effective_user.id
    try:
        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            query = """
                DELETE FROM gastos 
                WHERE user_id = ? 
                  AND strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')
            """
            cursor.execute(query, (user_id,))
            conn.commit()
            num_apagados = cursor.rowcount
            
        await update.message.reply_text(f"✅ Sucesso! {num_apagados} lançamento(s) deste mês foram apagados.")

    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao resetar os gastos: {e}")
        logging.error(f"Erro ao resetar mês para user_id {user_id}: {e}")

# Função /apagar [ID]
async def apagar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Apaga um gasto específico pelo seu ID."""
    user_id = update.effective_user.id
    
    if not context.args:
        await update.message.reply_text("Por favor, informe o ID do gasto que quer apagar. Ex: /apagar 201")
        return
    
    try:
        gasto_id_para_apagar = int(context.args[0])
        
        with sqlite3.connect("gastos.db") as conn:
            cursor = conn.cursor()
            query = "DELETE FROM gastos WHERE id = ? AND user_id = ?"
            cursor.execute(query, (gasto_id_para_apagar, user_id))
            conn.commit()
            
            if cursor.rowcount == 0:
                await update.message.reply_text("ID não encontrado. Verifique o ID com o comando /mes.")
            else:
                await update.message.reply_text(f"✅ Gasto com ID {gasto_id_para_apagar} foi apagado.")

    except ValueError:
        await update.message.reply_text("ID inválido. Use apenas o número do ID. Ex: /apagar 201")
    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao apagar o gasto: {e}")
        logging.error(f"Erro ao apagar ID {context.args[0]} para user_id {user_id}: {e}")

# Função /categorias
async def resumir_categorias(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Mostra um resumo de gastos por categoria do mês atual."""
    user_id = update.effective_user.id
    
    try:
        with sqlite3.connect("gastos.db") as conn:
            total_geral_mes = get_total_mes_atual(user_id, conn)
            
            if total_geral_mes == 0:
                await update.message.reply_text("Nenhum gasto para resumir neste mês.")
                return
            
            cursor = conn.cursor()
            query = """
                SELECT LOWER(categoria), SUM(valor) as total_categoria
                FROM gastos 
                WHERE user_id = ? 
                  AND strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')
                GROUP BY LOWER(categoria)
                ORDER BY total_categoria DESC
            """
            cursor.execute(query, (user_id,))
            
            categorias = cursor.fetchall()
            
            mes_nome = datetime.datetime.now().strftime('%B')
            mensagem_resposta = f"Resumo de gastos de *{mes_nome.capitalize()}*:\n\n"
            
            for categoria, total_categoria in categorias:
                percentual = (total_categoria / total_geral_mes) * 100
                mensagem_resposta += f"*{categoria.capitalize()}*: R$ {total_categoria:.2f} ({percentual:.0f}%)\n"
            
            mensagem_resposta += f"\n*Total do mês:* R$ {total_geral_mes:.2f}"
            await update.message.reply_text(mensagem_resposta, parse_mode='Markdown')

    except Exception as e:
        await update.message.reply_text(f"Ocorreu um erro ao resumir as categorias: {e}")
        logging.error(f"Erro ao resumir categorias para user_id {user_id}: {e}")


def main() -> None:
    """Inicia o bot."""
    setup_database()
    
    application = Application.builder().token(TOKEN).build()

    # Adiciona os manipuladores de comando
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("ajuda", ajuda)) # <-- LINHA NOVA
    application.add_handler(CommandHandler("total", total))
    application.add_handler(CommandHandler("mes", listar_mes))
    application.add_handler(CommandHandler("undo", undo))
    application.add_handler(CommandHandler("limite", definir_limite)) 
    application.add_handler(CommandHandler("removelimite", remover_limite))
    application.add_handler(CommandHandler("resetar_mes", resetar_mes))
    application.add_handler(CommandHandler("apagar", apagar))
    application.add_handler(CommandHandler("categorias", resumir_categorias)) 

    # Adiciona o manipulador para mensagens de texto
    # (Este deve ser um dos últimos a ser adicionado)
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Inicia o bot
    print("Bot iniciado! Pressione Ctrl+C para parar.")
    application.run_polling()

if __name__ == "__main__":
    main()