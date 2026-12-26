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


def buscar_promocoes(categoria: str | None = None, preco_max: float | None = None) -> list[dict]:
    """
    Busca produtos pelo NOME que o cliente pediu (ex: "RTX 4090", "iphone 15").

    O endpoint clássico de busca por site (/sites/MLB/search) está bloqueado
    pra chamadas via API no Brasil -- com ou sem token, com ou sem user-agent
    de navegador, testamos e dá 403 sempre. Então usamos o "Buscador de
    produtos" (/products/search), que é outro endpoint (feito originalmente
    pra vendedor escolher produto de catálogo antes de publicar) e aceita
    busca livre por texto normalmente.

    A limitação real dele: cada produto do catálogo só tem preço quando
    existe um "buy_box_winner" (um vendedor competindo ativamente por aquele
    produto). Produtos sem nenhum vendedor nessa disputa vêm sem preço --
    nesse caso simplesmente pulamos esse resultado em vez de mostrar um
    produto sem valor.
    """
    termo = (categoria or "").strip()
    if not termo:
        return []

    token = _obter_access_token()

    # Previsor de domínio: descobre qual é o domínio "de verdade" do termo
    # buscado (ex: "iphone 15" -> MLB-CELLPHONES). Sem isso, o /products/search
    # devolve muito ruído -- capinha, película e acessório que só MENCIONAM
    # o produto na descrição aparecem misturados com o produto em si.
    domain_id_esperado = None
    domain_resp = requests.get(
        "https://api.mercadolibre.com/sites/MLB/domain_discovery/search",
        headers={"Authorization": f"Bearer {token}"},
        params={"q": termo, "limit": 1},
        timeout=10,
    )
    if domain_resp.ok and domain_resp.json():
        domain_id_esperado = domain_resp.json()[0].get("domain_id")

    resp = requests.get(
        "https://api.mercadolibre.com/products/search",
        headers={"Authorization": f"Bearer {token}"},
        params={"status": "active", "site_id": "MLB", "q": termo, "limit": 20},
        timeout=10,
    )
    if not resp.ok:
        print(f"[mercadolivre] erro {resp.status_code} na busca de produtos: {resp.text}")
    resp.raise_for_status()
    candidatos = resp.json().get("results", [])

    promocoes = []
    for candidato in candidatos:
        product_id = candidato.get("id") or candidato.get("catalog_product_id")
        if not product_id:
            continue

        detalhe_resp = requests.get(
            f"https://api.mercadolibre.com/products/{product_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if not detalhe_resp.ok:
            print(f"[mercadolivre] erro {detalhe_resp.status_code} no detalhe do produto {product_id}: {detalhe_resp.text}")
            continue
        detalhe = detalhe_resp.json()

        # descarta acessórios/produtos de outro domínio (ex: capinha quando
        # o cliente queria o celular) -- só segue se bater com o domínio
        # previsto pro termo buscado
        if domain_id_esperado and detalhe.get("domain_id") != domain_id_esperado:
            continue

        vencedor = detalhe.get("buy_box_winner")
        if not vencedor:
            # produto existe no catálogo mas ninguém está vendendo ele
            # ativamente agora (sem oferta/preço pra mostrar) -- pula
            continue

        preco = vencedor.get("price")
        item_id = vencedor.get("item_id")
        if preco is None or not item_id:
            continue

        # o permalink do PRODUTO de catálogo quase sempre vem vazio -- o link
        # de verdade é o do ANÚNCIO vencedor (item_id), que buscamos à parte
        item_resp = requests.get(
            f"https://api.mercadolibre.com/items/{item_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if not item_resp.ok:
            print(f"[mercadolivre] erro {item_resp.status_code} no item vencedor {item_id}: {item_resp.text}")
            continue
        permalink = item_resp.json().get("permalink")
        if not permalink:
            continue

        if preco_max is not None and preco > preco_max:
            continue

        promocoes.append(
            {
                "nome": detalhe.get("name", candidato.get("name", termo)),
                "preco": f"R$ {preco:.2f}".replace(".", ","),
                "desconto": "",
                "link": _com_link_afiliado(permalink),
            }
        )

        if len(promocoes) >= 5:
            break

    return promocoes
