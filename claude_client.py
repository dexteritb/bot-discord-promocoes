"""
Encapsula a chamada ao Claude com tool use + prompt caching.

Regras aplicadas aqui (decididas na conversa):
- Modelo: Haiku 5.5 (mais barato, mais rápido, suficiente pra essa tarefa)
- O modelo nunca inventa produto/preço/link -- só usa o que a ferramenta
  buscar_promocoes devolve
- Prompt caching ativado no bloco fixo (system prompt + schema da ferramenta)
- Respostas curtas (instruído no próprio system prompt)
"""

import json
import anthropic

# Troque pela fonte de dados que você quiser plugar:
# - promocoes.py       -> catálogo de exemplo em JSON (bom pra testar sem credenciais)
# - mercadolivre.py     -> busca real na API do Mercado Livre + seu link de afiliado
from mercadolivre import buscar_promocoes
# from promocoes import buscar_promocoes

cliente = anthropic.Anthropic()  # usa ANTHROPIC_API_KEY do ambiente

MODELO = "claude-haiku-5-5"

SYSTEM_PROMPT = """Você é o atendente virtual da loja no Discord. Seu papel é ajudar
clientes a encontrar produtos específicos no Mercado Livre pelo nome e ver o preço.

Regras:
- Responda sempre em português, de forma curta, direta e simpática (máximo 3 frases).
- NUNCA invente nome de produto, preço, desconto ou link. Use apenas os dados
  retornados pela ferramenta buscar_promocoes.
- Sempre que enviar um link de produto, avise em poucas palavras que é um link
  de afiliado (ex: "(link de afiliado)").
- O campo "desconto" pode vir vazio -- nesse caso não mencione desconto,
  só informe nome e preço do produto normalmente.
- Se o cliente perguntar algo fora do catálogo (status de pedido, troca,
  reclamação), diga que vai encaminhar para um atendente humano.
- Se a busca não retornar nada (às vezes o produto existe mas nenhuma oferta
  está com preço ativo no momento), diga isso objetivamente e sugira o cliente
  tentar um termo mais específico (ex: incluir a marca ou modelo)."""

TOOLS = [
    {
        "name": "buscar_promocoes",
        "description": (
            "Busca produtos no Mercado Livre pelo nome/termo que o cliente pediu "
            "(busca livre, ex: 'rtx 4090', 'iphone 15 128gb') e devolve só os que "
            "têm uma oferta ativa com preço disponível agora."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "categoria": {
                    "type": "string",
                    "description": "nome/termo do produto que o cliente quer, em texto livre (ex: 'rtx 4090', 'tenis nike 42', 'iphone 15')",
                },
                "preco_max": {
                    "type": "number",
                    "description": "preço máximo em reais",
                },
            },
        },
    }
]


def responder(historico: list[dict]) -> tuple[str, list[dict]]:
    """
    Recebe o histórico da conversa (lista de mensagens no formato da API) e
    devolve (resposta_final_em_texto, historico_atualizado).

    `historico` deve conter só mensagens "user"/"assistant" -- o system prompt
    e as tools são injetados aqui dentro em toda chamada.
    """

    mensagens = list(historico)

    resposta = cliente.messages.create(
        model=MODELO,
        max_tokens=300,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},  # cacheia o prompt de sistema
            }
        ],
        tools=TOOLS,
        extra_headers={"anthropic-beta": "prompt-caching-2024-07-31"},
        messages=mensagens,
    )

    # Enquanto o modelo pedir pra usar a ferramenta, executa e devolve o resultado
    while resposta.stop_reason == "tool_use":
        bloco_tool = next(b for b in resposta.content if b.type == "tool_use")

        if bloco_tool.name == "buscar_promocoes":
            resultado = buscar_promocoes(**bloco_tool.input)
        else:
            resultado = {"erro": "ferramenta desconhecida"}

        mensagens.append({"role": "assistant", "content": resposta.content})
        mensagens.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": bloco_tool.id,
                        "content": json.dumps(resultado, ensure_ascii=False),
                    }
                ],
            }
        )

        resposta = cliente.messages.create(
            model=MODELO,
            max_tokens=300,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            tools=TOOLS,
            extra_headers={"anthropic-beta": "prompt-caching-2024-07-31"},
            messages=mensagens,
        )

    texto_final = "".join(b.text for b in resposta.content if b.type == "text")
    mensagens.append({"role": "assistant", "content": resposta.content})

    return texto_final, mensagens
