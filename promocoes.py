"""
Camada de dados das promoções.

Por enquanto lê de um arquivo JSON local (promocoes.json) só pra ter algo
funcionando de ponta a ponta. Troque `carregar_promocoes()` pelo que fizer
sentido pro seu caso: consulta num banco de dados, chamada a uma API de
afiliados, planilha, etc. O resto do bot não precisa mudar.
"""

import json
from pathlib import Path

CAMINHO_DADOS = Path(__file__).parent / "promocoes.json"


def carregar_promocoes() -> list[dict]:
    with open(CAMINHO_DADOS, "r", encoding="utf-8") as f:
        return json.load(f)


def buscar_promocoes(categoria: str | None = None, preco_max: float | None = None) -> list[dict]:
    """
    Essa é a função que o Claude vai "chamar" via tool use.
    Retorna só os campos essenciais (nome, preço, desconto, link) -- nada de
    descrição longa, SKU interno etc., pra manter o custo de tokens baixo.
    """
    produtos = carregar_promocoes()

    if categoria:
        produtos = [p for p in produtos if p["categoria"].lower() == categoria.lower()]

    if preco_max is not None:
        produtos = [p for p in produtos if p["preco"] <= preco_max]

    # formato enxuto que vai ser injetado na conversa com o modelo
    return [
        {
            "nome": p["nome"],
            "preco": f"R$ {p['preco']:.2f}".replace(".", ","),
            "desconto": p["desconto"],
            "link": p["link_afiliado"],
        }
        for p in produtos
    ]
