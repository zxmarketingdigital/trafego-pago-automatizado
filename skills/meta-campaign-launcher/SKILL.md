---
name: meta-campaign-launcher
description: "Cria sua campanha pronta no Facebook/Instagram sem você abrir o Gerenciador de Anúncios. Você só me diz: o que quer vender, quanto pode investir por dia, pra quem mostrar. Eu monto tudo e deixo PAUSADA — você revisa e ativa quando quiser. Triggers: criar campanha meta, nova campanha, lançar campanha, criar anúncio, criar campanha facebook, criar campanha instagram."
model: sonnet
effort: high
---

> **Pasta do projeto.** `~/.operacao-ia` neste arquivo e a pasta do projeto vigente. Instalacao com um cliente so: e exatamente `~/.operacao-ia`. Com um projeto por cliente: o nome do projeto ativo esta em `~/.operacao-ia/tpa-projetos/ativo` (ou na variavel `TPA_PROJECT`, que tem prioridade) e a pasta dele e `~/.operacao-ia/tpa-projetos/<nome>/`. Troque `~/.operacao-ia` por essa pasta em todos os caminhos abaixo e rode os scripts dessa pasta. Nunca misture arquivos de dois projetos.

# meta-campaign-launcher

Cria campanha Meta ADS em DRAFT (PAUSED). Aluno só conversa em linguagem comercial — skill descobre IDs (página FB, pixel, audiência) automaticamente. Funciona no Claude Code e no Codex, em Mac, Windows e Linux (no Windows use `python` no lugar de `python3`).

## 0. Qual caminho usar (decida ANTES de perguntar qualquer coisa)

- **Ferramentas `mcp__meta-official__*` disponíveis e autenticadas nesta sessão** (normal no Claude Code) → siga o fluxo abaixo pelo MCP.
- **Sem o MCP da Meta** → use a Graph API pelos scripts do projeto, sem parar o aluno. Isso acontece:
  - sempre no **Codex**: a Meta só libera o MCP oficial para alguns clientes, e o login do Codex volta `Dynamic registration is not available for this client`. Não é erro do aluno nem da instalação, e tentar de novo não resolve;
  - no Claude Code, quando a autenticação do MCP falha ou `ads_get_ad_accounts` volta vazio.

### Caminho Graph API (sem MCP)

Usa o token do System User (Via B da Etapa 1) que está em `<pasta do projeto>/config/meta.env`. Nunca mostre o token.

1. Confira que existe `<pasta do projeto>/scripts/meta/meta_publicar.py`. Se não, rode (da pasta do repositório) `python3 setup/setup_acoes_meta.py`: ele só copia scripts e confere a conexão, não altera nada na conta Meta.
2. Página do Facebook: se `META_PAGE_ID` estiver vazio no `meta.env`, liste as páginas que o token enxerga, só leitura: `GET https://graph.facebook.com/v21.0/me/accounts?fields=id,name` (mesma versão do `GRAPH_BASE` de `fetch_metrics.py`) com o mesmo `META_ACCESS_TOKEN`, lido do `meta.env` dentro do próprio comando, sem exibi-lo na tela nem no chat. Se vier vazio, peça ao aluno o ID da página. Se houver mais de uma, mostre a lista numerada, e grave a escolhida em `META_PAGE_ID`.
3. Conta e pixel: a conta de anúncios é `META_AD_ACCOUNT_ID` do `meta.env` (gravada na Etapa 1). Se estiver vazia, rode `python3 setup/setup_meta_oauth.py --set-account act_<id>` da pasta do repositório com o ID que o aluno passar. Para objetivo `leads` ou `vendas`, se `META_PIXEL_ID` estiver vazio, liste os pixels da conta, só leitura: `GET https://graph.facebook.com/v21.0/act_<META_AD_ACCOUNT_ID>/adspixels?fields=id,name` (mesmo cuidado com o token). Se houver mais de um, mostre a lista e grave o escolhido em `META_PIXEL_ID`; se não houver nenhum, avise que leads e vendas precisam de pixel e ofereça `trafego`.
4. Os comandos a seguir rodam em `<pasta do projeto>/scripts/meta`. Neste caminho, NÃO use as perguntas da seção 2 nem as seções 1, 3 e 5 (elas são do MCP). Pergunte assim:
   ```
   1) O QUE você quer?
      [1] Levar visitas para o seu site            → trafego
      [2] Captar leads no seu site (com pixel)      → leads
      [3] Vender direto no site/checkout (pixel)    → vendas
      (Formulário instantâneo da Meta e conversa no WhatsApp/Direct
       não estão disponíveis aqui; veja o passo 6.)
   2) QUANTO investir POR DIA?
   3) PRA QUEM mostrar? (países, idade, gênero, interesses)
   4) QUAL CRIATIVO? Caminho de uma imagem (.jpg/.png) ou vídeo (.mp4/.mov),
      com o texto, o título, o link de destino e o botão. É obrigatório aqui.
   ```
   Depois gere o modelo com `python3 meta_publicar.py --exemplo > campanha.json` e **preencha o arquivo com as respostas do aluno** (objetivo, orçamento diário, países, idade, gênero, interesses, caminho do criativo, texto, título, link e botão). Nada do exemplo pode sobrar: confira no resumo do passo 5 que cada valor é o que o aluno escolheu. Página e pixel não vão no arquivo: vêm do `meta.env`.
5. Mostre o resumo sem criar nada (`python3 meta_publicar.py campanha.json`) e só crie com o sim do aluno (`--confirmar`). Tudo nasce PAUSADO, como no fluxo pelo MCP. Os detalhes estão na skill `meta-publicar-criativo`, que é o mesmo script.
6. **O que só existe pelo MCP:** formulário instantâneo (lead form da Meta), `[2] Levar pra conversa` (WhatsApp/Direct) e criar sem criativo (`pular`). Sem MCP, diga isso ao aluno com clareza e ofereça: (a) a mesma campanha com destino para o site (`trafego`/`leads`), ou (b) criar essa parte no Gerenciador de Anúncios, ou (c) rodar esta skill no Claude Code, onde o MCP funciona. Nunca diga que criou o que não criou.

## Fluxo pelo MCP (Claude Code com `mcp__meta-official__*` autenticado)

### 1. Lookup automático de contexto (caminho MCP)

ANTES de pedir input ao aluno, descobre:

1. **Conta de anúncios**: lê `META_AD_ACCOUNT_ID` de `~/.operacao-ia/config/meta.env`. Se vazio, pede pro aluno rodar `setup_meta_oauth.py --set-account`.

2. **Páginas FB do Business**: chama `mcp__meta-official__ads_get_pages_for_business(business_id)`. `business_id` vem de `mcp__...__ads_get_ad_accounts → business.id`. Se >1, mostra lista numerada.

3. **Pixel**: lê `META_PIXEL_ID` de `meta.env`. Se vazio, chama `GET /act_<id>/adspixels?fields=id,name` (via `mcp__meta-official` ou curl direto). Se >1, lista pra aluno escolher e grava no `meta.env`.

4. **Audiência**: pergunta tipo:
   - **Interesse** (segmentação fria): aluno digita interesses (ex: "marketing digital, agências")
   - **Lookalike** (parecido com compradores): chama `GET /act_<id>/customaudiences?fields=id,name,subtype` filtra `LOOKALIKE`
   - **Custom** (lista do seu CRM): lista `customaudiences` filtra `CUSTOM`

### 2. Perguntas ao aluno (linguagem comercial, caminho MCP)

```
Vamos criar sua campanha. Te pergunto 4 coisas e monto tudo.

1) O QUE você quer? (escolha o objetivo)
   [1] Captar leads — pessoa preenche form pra ser contatada
       Indicador-chave: CPL (custo por lead)

   [2] Levar pra conversa — abre WhatsApp/DM ao clicar
       Indicador-chave: custo por conversa iniciada

   [3] Vender direto — clica e compra (Hotmart/checkout)
       Indicador-chave: ROAS ou CPA

2) QUANTO investir POR DIA? (mín. R$10)

3) PRA QUEM mostrar?
   [1] Por interesse (você define)
   [2] Lookalike (parecido com seus compradores)
   [3] Custom (sua lista do CRM)

4) QUAL CRIATIVO?
   - Cole URL pública (ex: https://...)
   - OU caminho de arquivo local (ex: ~/Desktop/criativo.mp4)
   - OU diga "pular" pra criar com placeholder
```

### 3. Suporte a criativo local (imagem ou vídeo, caminho MCP)

Detecta extensão:

- **`.png`/`.jpg`/`.jpeg`**: upload via `curl POST /act_<id>/adimages -F filename=@path -F access_token=$TOKEN` (token de `meta.env`). Pega `image_hash` do response.

- **`.mp4`/`.mov`**: `curl POST /act_<id>/advideos -F source=@path -F access_token=$TOKEN`. Pega `video_id`. Auto-extrai thumbnail:
  ```bash
  ffmpeg -i <video> -ss 00:00:02 -vframes 1 -y /tmp/thumb.jpg
  ```
  Upload thumb como image (passo anterior). Monta `creative.object_story_spec.video_data = {video_id, image_hash}`.

- **URL pública** (http/https): passa direto em `image_url` ou `link` do creative spec.

- **"pular"**: usa placeholder image_hash do BM (ou cria sem creative — campanha em DRAFT exige só estrutura).

### 4. Image-from-chat (limitação clara)

Se aluno disser "essa imagem aqui no chat" / "use a foto que mandei":
> "Salve a imagem no chat (clique direito → Salvar imagem) em `~/Desktop/criativo.png` e me diga o caminho. Ou cole URL pública."

NÃO tente automatizar — instrua aluno a fornecer caminho/URL.

### 5. Criação no Meta (caminho MCP; sem MCP a criação é só pelo `meta_publicar.py` da seção 0)

Sequência de tool calls:

1. `mcp__meta-official__ads_create_campaign(name, objective, status="PAUSED")`
2. `mcp__meta-official__ads_create_ad_set(campaign_id, daily_budget, audience_spec, page_id, optimization_goal, billing_event, status="PAUSED")`
3. `mcp__meta-official__ads_create_ad(adset_id, creative={...}, status="PAUSED")`

### 6. Output ao aluno

```
✅ Campanha criada em PAUSED!

Nome: {name}
Campaign ID: {campaign_id}
Ad Set ID: {adset_id}
Ad ID: {ad_id}

Tudo PAUSADO — não vai gastar até você ativar.

Revise no Ads Manager: https://business.facebook.com/adsmanager/
```

Salva IDs em `~/.operacao-ia/config/setup6_progress.json` campo `demo_campaign_ids`.

## Glossário (linka aqui ao mencionar termo técnico)

`docs/glossario.md` — termos como CPL/CPA/ROAS/Pixel/CBO/ABO/Lookalike traduzidos.
