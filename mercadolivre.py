"""
Integração com o Mercado Livre: busca produtos via API pública oficial e
"carimba" seu link de afiliado por cima, sem precisar gerar link manualmente
pra cada produto.

Como conseguir as credenciais (passo a passo também no README):

1) App ID / Client Secret:
   - Acesse https://developers.mercadolivre.com.br e crie uma aplicação
   - Anote o App ID (client_id) e o Client Secret

2) Refresh token (feito 1x só):
   - Monte a URL: https://auth.mercadolivre.com.br/authorization?response_type=code&client_id=SEU_APP_ID&redirect_uri=SUA_REDIRECT_URI
   - Abra logado com a conta do Mercado Livre, autorize, e pegue o parâmetro
     "code" da URL de retorno
   - Troque esse code por um access_token + refresh_token (ver função
     `trocar_code_por_tokens` abaixo, rode uma vez só)
   - Guarde o refresh_token no .env -- ele não expira (a menos que você
     revogue o acesso), e o código usa ele pra pegar um access_token novo
     a cada execução (o access_token expira em 6h)

3) matt_word / matt_tool (sua tag de afiliado):
   - Gere manualmente UM link de afiliado pra qualquer produto no painel
     https://afiliados.mercadolivre.com.br
   - Copie os valores de matt_word e matt_tool que aparecem na URL gerada
   - Cole no .env -- esses valores são fixos pra sua conta e reutilizáveis
     em qualquer link de produto
"""

import os
import time
import requests
from dotenv import find_dotenv, set_key

APP_ID = os.environ.get("ML_APP_ID")
CLIENT_SECRET = os.environ.get("ML_CLIENT_SECRET")
REFRESH_TOKEN = os.environ.get("ML_REFRESH_TOKEN")
MATT_WORD = os.environ.get("ML_MATT_WORD")
MATT_TOOL = os.environ.get("ML_MATT_TOOL")

_ENV_PATH = find_dotenv()

_access_token_cache = {"token": None, "expira_em": 0}


def trocar_code_por_tokens(code: str, redirect_uri: str) -> dict:
    """Rode isso MANUALMENTE uma vez só (ex: num console python), logo depois
    de pegar o `code` da URL de autorização. Guarde o refresh_token retornado
    no seu .env -- depois disso nunca mais precisa chamar essa função."""
    resp = requests.post(
        "https://api.mercadolibre.com/oauth/token",
        headers={"accept": "application/json", "content-type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "authorization_code",
            "client_id": APP_ID,
            "client_secret": CLIENT_SECRET,
            "code": code,
            "redirect_uri": redirect_uri,
        },
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()  # contém access_token e refresh_token


def _obter_access_token() -> str:
    global REFRESH_TOKEN

    agora = time.time()
    if _access_token_cache["token"] and agora < _access_token_cache["expira_em"]:
        return _access_token_cache["token"]

    resp = requests.post(
        "https://api.mercadolibre.com/oauth/token",
        headers={"accept": "application/json", "content-type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "refresh_token",
            "client_id": APP_ID,
            "client_secret": CLIENT_SECRET,
            "refresh_token": REFRESH_TOKEN,
        },
        timeout=10,
    )
    resp.raise_for_status()
    dados = resp.json()

    _access_token_cache["token"] = dados["access_token"]
    _access_token_cache["expira_em"] = agora + dados.get("expires_in", 21600) - 60

    # O Mercado Livre roda (rotaciona) o refresh_token a cada uso: o valor
    # antigo é invalidado e um novo é devolvido na resposta. Precisamos
    # salvar esse novo valor -- tanto em memória (pra essa mesma execução)
    # quanto no .env (pra sobreviver a um restart do bot).
    novo_refresh_token = dados.get("refresh_token")
    if novo_refresh_token and novo_refresh_token != REFRESH_TOKEN:
        REFRESH_TOKEN = novo_refresh_token
        os.environ["ML_REFRESH_TOKEN"] = novo_refresh_token
        if _ENV_PATH:
            set_key(_ENV_PATH, "ML_REFRESH_TOKEN", novo_refresh_token)

    return dados["access_token"]


def _com_link_afiliado(permalink: str) -> str:
    separador = "&" if "?" in permalink else "?"
    return f"{permalink}{separador}matt_word={MATT_WORD}&matt_tool={MATT_TOOL}"


def _prever_categoria(termo: str) -> str | None:
    """
    O endpoint /sites/MLB/search não aceita mais busca livre por texto (q=)
    -- só filtros como category, seller_id, nickname. Pra ainda assim deixar
    o cliente procurar por nome de produto, usamos o "previsor de categoria"
    (feito originalmente pra vendedores classificarem anúncios): ele aceita
    texto livre e devolve qual categoria aquele texto pertence. Depois
    buscamos os itens reais dentro dessa categoria (isso sim é permitido).
    """
    token = _obter_access_token()
    resp = requests.get(
        "https://api.mercadolibre.com/sites/MLB/domain_discovery/search",
        headers={"Authorization": f"Bearer {token}"},
        params={"q": termo, "limit": 1},
        timeout=10,
    )
    if not resp.ok:
        print(f"[mercadolivre] erro {resp.status_code} no previsor de categoria: {resp.text}")
        return None
    dados = resp.json()
    if not dados:
        return None
    return dados[0].get("category_id")


def buscar_promocoes(categoria: str | None = None, preco_max: float | None = None) -> list[dict]:
    """
    Busca produtos no Mercado Livre e devolve só os que estão com desconto
    real (original_price > price). `categoria` aqui é o termo que o cliente
    usou (ex: "RTX 4090", "tenis", "fone de ouvido") -- primeiro descobrimos
    a categoria certa pra esse termo, depois buscamos itens reais dentro dela
    e filtramos pelos que têm palavras do termo no título.
    """
    termo = categoria or "ofertas"
    token = _obter_access_token()

    category_id = _prever_categoria(termo)

    params = {"limit": 50}
    if category_id:
        params["category"] = category_id
    else:
        # não conseguiu prever categoria -- cai pro catálogo geral de ofertas
        params["category"] = "MLB1000"  # Eletrônicos, Áudio e Vídeo (categoria ampla)

    resp = requests.get(
        "https://api.mercadolibre.com/sites/MLB/search",
        headers={"Authorization": f"Bearer {token}"},
        params=params,
        timeout=10,
    )
    if not resp.ok:
        print(f"[mercadolivre] erro {resp.status_code} na busca: {resp.text}")
    resp.raise_for_status()
    resultados = resp.json().get("results", [])

    # filtra pelos itens cujo título bate com as palavras do termo buscado
    # (a categoria já veio bem específica do previsor, mas isso refina mais
    # ainda e evita mostrar produtos de outro modelo/marca da mesma categoria)
    palavras = [p.lower() for p in termo.split() if len(p) > 2]

    def bate_com_termo(titulo: str) -> bool:
        if not palavras:
            return True
        titulo_lower = titulo.lower()
        return any(palavra in titulo_lower for palavra in palavras)

    promocoes = []
    for item in resultados:
        if not bate_com_termo(item.get("title", "")):
            continue

        preco = item.get("price")
        preco_original = item.get("original_price")

        tem_desconto = preco_original is not None and preco_original > preco
        if not tem_desconto:
            continue
        if preco_max is not None and preco > preco_max:
            continue

        desconto_pct = round((1 - preco / preco_original) * 100)

        promocoes.append(
            {
                "nome": item["title"],
                "preco": f"R$ {preco:.2f}".replace(".", ","),
                "desconto": f"{desconto_pct}%",
                "link": _com_link_afiliado(item["permalink"]),
            }
        )

    return promocoes
