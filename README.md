# Bot Discord de Promoções

Esqueleto funcional: posta promoções no canal e responde em DM/menção
usando Claude Haiku 5.5 (tool use + prompt caching) pra interpretar a
pergunta do cliente, sempre puxando os dados reais de `promocoes.py`
(nunca inventando produto, preço ou link).

## Estrutura

- `promocoes.json` — catálogo de exemplo (troque pela sua fonte real: banco,
  planilha, API de afiliado)
- `promocoes.py` — função `buscar_promocoes()`, a "ferramenta" que o Claude chama
- `claude_client.py` — chamada à API da Anthropic (system prompt, tool use, caching)
- `bot.py` — o bot do Discord em si (DM, menção, postagem no canal)

## Como colocar pra rodar

1. **Criar o bot no Discord:**
   - Acesse https://discord.com/developers/applications → "New Application"
   - Vá em "Bot" → "Add Bot" → copie o **Token**
   - Em "Privileged Gateway Intents", ative **Message Content Intent**
   - Em "OAuth2 > URL Generator", marque `bot`, permissões de enviar
     mensagens/ler histórico, e use o link gerado pra convidar o bot pro
     seu servidor

2. **Criar a chave da API da Anthropic:**
   - console.anthropic.com → Chaves → "Obter chave de API"
   - Adicione saldo (Adicionar saldo, mínimo US$5)

3. **Configurar variáveis de ambiente:**
   ```bash
   cp .env.example .env
   # edite o .env com o token do Discord, a chave da Anthropic e o ID do canal
   ```
   Pra pegar o ID do canal: ative o "Modo desenvolvedor" no Discord
   (Configurações > Avançado), clique com botão direito no canal > "Copiar ID".

4. **Instalar dependências e rodar:**
   ```bash
   pip install -r requirements.txt
   python bot.py
   ```

5. **Testar:** manda uma DM pro bot perguntando algo tipo
   "tem promoção de tênis?" — ele vai chamar `buscar_promocoes`, pegar os
   dados do `promocoes.json` de exemplo, e responder com o link de afiliado.

## Próximos passos (não incluídos ainda)

- Agendar `postar_promocao_no_canal()` (ex: com `asyncio` + loop, ou um cron)
  pra postar automaticamente quando detectar promoção nova
- Persistir o histórico de conversa em disco/banco se quiser sobreviver a
  reinícios do bot (hoje fica só em memória)

## Conectando com o Mercado Livre (afiliados)

O `claude_client.py` já está configurado pra usar `mercadolivre.py` em vez do
JSON de exemplo. Mercado Livre não tem API de afiliados pra gerar link
automaticamente, mas tem API pública de produtos/preços -- a estratégia é
buscar produto+preço pela API oficial e "carimbar" por cima a sua tag de
afiliado (que você só precisa pegar uma vez).

**1) Criar uma aplicação (App ID + Client Secret):**
   - Acesse https://developers.mercadolivre.com.br, faça login e crie uma
     aplicação nova
   - Defina uma Redirect URI (pode ser algo simples tipo `https://localhost`,
     só precisa bater com o que você usar no passo 2)
   - Copie o **App ID** e o **Client Secret** pro `.env`

**2) Gerar o refresh token (feito uma única vez):**
   - Monte esta URL trocando `SEU_APP_ID` e `SUA_REDIRECT_URI`:
     ```
     https://auth.mercadolivre.com.br/authorization?response_type=code&client_id=SEU_APP_ID&redirect_uri=SUA_REDIRECT_URI
     ```
   - Abra no navegador **logado com a conta do Mercado Livre que tem o
     programa de afiliados**, autorize o app
   - Você vai cair numa URL de erro/redirect -- não tem problema, olhe o
     parâmetro `code` na barra de endereço e copie o valor
   - Rode isso uma vez (ex: num `python3` interativo, dentro da pasta do projeto):
     ```python
     from dotenv import load_dotenv; load_dotenv()
     from mercadolivre import trocar_code_por_tokens
     print(trocar_code_por_tokens("COLE_O_CODE_AQUI", "SUA_REDIRECT_URI"))
     ```
   - Isso devolve um JSON com `access_token` e `refresh_token` -- copie o
     **refresh_token** pro `.env` (`ML_REFRESH_TOKEN`). O código já cuida de
     renovar o access_token sozinho a partir daí.

**3) Pegar sua tag de afiliado (matt_word / matt_tool):**
   - Acesse https://afiliados.mercadolivre.com.br, gere um link de afiliado
     manualmente pra qualquer produto (Ferramentas > Gerador de link)
   - Abra o link gerado e olhe os parâmetros da URL final: `matt_word=...` e
     `matt_tool=...`
   - Copie os dois valores pro `.env` -- eles são fixos pra sua conta, dá pra
     reaproveitar em qualquer produto dali em diante

**4) Testar:**
   ```bash
   python3 -c "
   from dotenv import load_dotenv; load_dotenv()
   from mercadolivre import buscar_promocoes
   print(buscar_promocoes(categoria='tenis'))
   "
   ```
   Se vier uma lista de produtos com desconto real e link já com sua tag,
   está pronto -- o bot já usa essa função automaticamente.

> Não consegui testar essa parte por aqui porque o ambiente onde eu rodo não
> tem acesso à internet geral (só a alguns domínios liberados) -- então
> revisei o código com cuidado mas vale você rodar o teste acima antes de
> colocar em produção.
