"""
Bot do Discord: posta promoções no canal e responde em DM quando o cliente
chama primeiro. Usa o Claude (Haiku 5.5) só pra interpretar a pergunta livre
do cliente e formatar a resposta -- os dados reais vêm sempre de promocoes.py.

Histórico de conversa é mantido em memória, por usuário, e limitado às
últimas N trocas pra não deixar o contexto (e o custo) crescer sem limite.
"""

import os
import discord
from dotenv import load_dotenv

load_dotenv()

from claude_client import responder

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
CANAL_PROMOCOES_ID = int(os.environ.get("CANAL_PROMOCOES_ID", "0"))

MAX_MENSAGENS_HISTORICO = 8  # técnica de redução: corta o histórico

intents = discord.Intents.default()
intents.message_content = True
intents.dm_messages = True

client = discord.Client(intents=intents)

# histórico por usuário: {user_id: [mensagens no formato da API]}
historicos: dict[int, list[dict]] = {}


@client.event
async def on_ready():
    print(f"Bot conectado como {client.user}")


@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    # só responde em DM (mensagem direta) ou se foi mencionado num canal
    eh_dm = isinstance(message.channel, discord.DMChannel)
    foi_mencionado = client.user in message.mentions

    if not (eh_dm or foi_mencionado):
        return

    user_id = message.author.id
    historico = historicos.get(user_id, [])
    historico.append({"role": "user", "content": message.content})

    async with message.channel.typing():
        texto_resposta, historico_atualizado = responder(historico)

    # corta o histórico pras últimas N mensagens (redução de custo)
    historicos[user_id] = historico_atualizado[-MAX_MENSAGENS_HISTORICO:]

    await message.channel.send(texto_resposta)


async def postar_promocao_no_canal(produto: dict):
    """
    Chame essa função (de um agendador/cron, ou quando detectar uma promoção
    nova) pra postar automaticamente no canal configurado.
    """
    canal = client.get_channel(CANAL_PROMOCOES_ID)
    if canal is None:
        print("Canal de promoções não encontrado -- confira CANAL_PROMOCOES_ID no .env")
        return

    texto = (
        f"🔥 **{produto['nome']}** com {produto['desconto']} de desconto!\n"
        f"Por {produto['preco']} -- {produto['link']} (link de afiliado)"
    )
    await canal.send(texto)


if __name__ == "__main__":
    client.run(DISCORD_TOKEN)
