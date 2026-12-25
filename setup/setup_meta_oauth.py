#!/usr/bin/env python3
"""
Setup 6 — Etapa 2: Conectar conta Meta (Facebook ADS)

Fluxo de 2 vias:

  Via A (default): Claude tenta `mcp__meta-official__authenticate`.
  Via B (fallback): aluno gera um System User Token em
    business.facebook.com/settings/system-users (permissões:
    ads_management, ads_read, business_management) e cola numa página
    aberta neste computador. O token NUNCA passa pela conversa com a IA.

O token vai pra `<projeto>/config/meta.env` (chmod 600; projeto padrão = `~/.operacao-ia`). Esta é a
fonte de verdade pro fetcher autônomo (LaunchAgent).

Modos:

  python3 setup_meta_oauth.py
    — Imprime instruções pro Claude executar Via A.

  python3 setup_meta_oauth.py --renew
    — Pula direto pra Via B: abre a página local e espera o token (até
      9 min). Útil quando token expirou.

  python3 setup_meta_oauth.py --renew --terminal
    — Servidor sem navegador: o próprio aluno roda no terminal dele.

  python3 setup_meta_oauth.py --set-account act_123456789
    — Grava META_AD_ACCOUNT_ID em meta.env.

  python3 setup_meta_oauth.py --validate
    — Valida token chamando GET /me/businesses.
      Exit 0 = OK; 1 = sem token; 2 = sem ad_account; 3 = token inválido.
"""
import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import tpa_paths  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chave_segura  # noqa: E402

_P = tpa_paths.active_paths()
OPERACAO = _P.home
META_ENV = _P.meta_env
# meta.env é lido com `source` pelo run_fetch.sh: caminho fora do padrão vai entre aspas.
_BASE_STR = "~/.operacao-ia" if _P.base == Path.home() / ".operacao-ia" else shlex.quote(str(_P.base))
GRAPH_BASE = "https://graph.facebook.com/v21.0"

TEMPLATE = """# Setup 6 — Tráfego Pago Meta ADS
# Gerado por setup_meta_oauth.py

META_ACCESS_TOKEN={access_token}
META_AD_ACCOUNT_ID={ad_account_id}
META_BUSINESS_ID=
META_PAGE_ID=
META_PIXEL_ID=

SUPABASE_URL=
SUPABASE_SERVICE_KEY=

OPERACAO_IA_HOME={operacao_home}
"""


def read_env(key):
    if not META_ENV.exists():
        return ""
    for line in tpa_paths.read_text_compat(META_ENV).splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return ""


def read_token():
    """Lê access_token de meta.env (fonte de verdade) ou env var."""
    return read_env("META_ACCESS_TOKEN") or os.environ.get("META_ACCESS_TOKEN") or None


def _scan_mcp_block(block, source_prefix=""):
    """Procura entry MCP com nome contendo 'meta' e extrai token."""
    if not isinstance(block, dict):
        return None, None
    for name, cfg in block.items():
        if "meta" not in name.lower():
            continue
        if not isinstance(cfg, dict):
            continue
        token = (cfg.get("access_token")
                 or cfg.get("token")
                 or (cfg.get("env") or {}).get("META_ACCESS_TOKEN"))
        if token:
            label = f"{source_prefix}{name}" if source_prefix else name
            return token, label
    return None, None


def extract_token_from_claude_json():
    """Best-effort: extrai access_token do ~/.claude.json (MCP oficial Meta).

    Cobre 3 shapes:
      - top-level mcpServers/mcp_servers/mcp
      - project-scoped projects[<path>].mcpServers (Claude Code project-local MCP)
      - top-level projects (fallback raro)

    Retorna (token, source) ou (None, None).
    """
    cj = Path.home() / ".claude.json"
    if not cj.exists():
        return None, None
    try:
        data = json.loads(cj.read_text(encoding="utf-8"))
    except Exception:
        return None, None

    # Shape 1: top-level
    for key in ("mcpServers", "mcp_servers", "mcp"):
        token, src = _scan_mcp_block(data.get(key, {}))
        if token:
            return token, src

    # Shape 2: project-scoped
    projects = data.get("projects", {})
    if isinstance(projects, dict):
        for proj_path, proj_cfg in projects.items():
            if not isinstance(proj_cfg, dict):
                continue
            for key in ("mcpServers", "mcp_servers", "mcp"):
                token, src = _scan_mcp_block(
                    proj_cfg.get(key, {}),
                    source_prefix=f"projects[{proj_path}]/",
                )
                if token:
                    return token, src

    return None, None


def read_account_from_env():
    return read_env("META_AD_ACCOUNT_ID")


def write_kv(key, value):
    """Grava ou substitui um KEY=VALUE em meta.env preservando o resto."""
    META_ENV.parent.mkdir(parents=True, exist_ok=True)
    if META_ENV.exists():
        lines = tpa_paths.read_text_compat(META_ENV).splitlines()
        out = []
        replaced = False
        for line in lines:
            if line.startswith(f"{key}="):
                out.append(f"{key}={value}")
                replaced = True
            else:
                out.append(line)
        if not replaced:
            out.append(f"{key}={value}")
        META_ENV.write_text("\n".join(out) + "\n", encoding="utf-8")
    else:
        # Cria template novo, deixando outros campos vazios
        defaults = {"META_ACCESS_TOKEN": "", "META_AD_ACCOUNT_ID": ""}
        defaults[key] = value
        META_ENV.write_text(TEMPLATE.format(
            access_token=defaults["META_ACCESS_TOKEN"],
            ad_account_id=defaults["META_AD_ACCOUNT_ID"],
            operacao_home=_BASE_STR,
        ), encoding="utf-8")
    # chmod 600 — token é segredo
    try:
        os.chmod(META_ENV, 0o600)
    except OSError:
        pass


def write_token(token):
    if not token or len(token) < 50:
        print("❌ Token inválido (vazio ou muito curto).")
        return 1
    if not re.fullmatch(r"[A-Za-z0-9_.~+/=-]+", token):
        # meta.env é executado com `source` pelo run_fetch.sh: nada de $ ` ; | & aspas, espaço.
        print("❌ Token com caracteres fora do padrão (espaço, quebra de linha ou símbolo de shell).")
        return 1
    write_kv("META_ACCESS_TOKEN", token)
    masked = token[:8] + "…" + token[-4:]
    print(f"✅ META_ACCESS_TOKEN gravado em {META_ENV} ({masked})")
    print(f"   Permissões: chmod 600 (somente seu usuário lê)")
    return 0


def write_account(ad_account_id, substituir=False):
    if not re.fullmatch(r"act_\d+", ad_account_id):
        print(f"❌ ad_account_id inválido: {ad_account_id} (esperado: act_<dígitos>)")
        return 1
    atual = read_env("META_AD_ACCOUNT_ID")
    if atual and atual != ad_account_id and not substituir:
        print(f"❌ O projeto '{_P.name}' já usa a conta {atual}; nada foi alterado.")
        print("   Para atender OUTRO cliente sem perder este, crie um projeto separado:")
        print("     python3 setup/tpa_projeto.py criar <nome-do-cliente>")
        print(f"   e rode o --set-account {ad_account_id} de novo lá.")
        print(f"   Só se for para TROCAR a conta deste mesmo cliente (ex.: id digitado errado): "
              f"--set-account {ad_account_id} --substituir-conta")
        return 2
    write_kv("META_AD_ACCOUNT_ID", ad_account_id)
    print(f"✅ META_AD_ACCOUNT_ID={ad_account_id} gravado em {META_ENV} (projeto '{_P.name}')")
    return 0


def graph_get(path, token):
    url = f"{GRAPH_BASE}/{path.lstrip('/')}"
    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "zx-control-trafego-pago/setup",
    }
    req = Request(url, headers=headers)
    with urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def validate_token_via_graph(token):
    """Chama GET /me; retorna (ok, mensagem)."""
    try:
        data = graph_get("me?fields=id,name", token)
        return True, f"id={data.get('id')} name={data.get('name', '')}"
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")[:200]
        return False, f"HTTP {e.code}: {body}"
    except URLError as e:
        return False, f"Sem rede: {e.reason}"
    except Exception as e:
        return False, f"Erro: {e}"


def cmd_validate():
    token = read_token()
    if not token:
        print("❌ Sem META_ACCESS_TOKEN. Rode `setup_meta_oauth.py --renew`.")
        return 1
    masked = token[:8] + "…" + token[-4:] if len(token) > 16 else "***"
    print(f"🔑 Token presente em meta.env ({masked}, len={len(token)})")
    ok, msg = validate_token_via_graph(token)
    if not ok:
        print(f"❌ Token inválido no Graph API: {msg}")
        print("   Rode: python3 setup/setup_meta_oauth.py --renew")
        return 3
    print(f"✅ Token válido — {msg}")
    acct = read_account_from_env()
    if not acct or "XXXXX" in acct:
        print("⚠️  META_AD_ACCOUNT_ID não preenchido em meta.env")
        return 2
    print(f"✅ META_AD_ACCOUNT_ID={acct}")
    return 0


def cmd_renew(terminal=False):
    """Fluxo Via B — aluno cola o System User Token na página local, fora da conversa."""
    print("🔄 Renovação de token (Via B — System User Token)")
    print("=" * 60)
    print()
    print("PASSO A PASSO:")
    print()
    print("1. Abra: https://business.facebook.com/settings/system-users")
    print("2. Selecione (ou crie) um System User com role 'Admin'")
    print("3. Clique em 'Gerar novo token'")
    print("4. Selecione o app e marque as permissões:")
    print("     ✓ ads_management")
    print("     ✓ ads_read")
    print("     ✓ business_management")
    print()
    print("   ⚠️  NAO TEM NENHUM APP PRA SELECIONAR?")
    print("   Isso e normal se voce nunca criou um. A Meta exige um app")
    print("   vinculado ao Business pra emitir System User Token. Faca uma vez:")
    print("     a) developers.facebook.com > criar app do tipo 'Negocios/Business'")
    print("     b) associe esse app a sua conta de Business Manager")
    print("     c) no Business Manager, de ao System User acesso ao app E")
    print("        a conta de anuncios (atribuir ativos)")
    print("   Depois volte ao passo 3 — o app ja vai aparecer na lista.")
    print()
    print("5. Validade do token: escolha 'Nunca' se a Meta oferecer essa opcao.")
    print("   A validade depende do que voce escolher ao gerar; se expirar,")
    print("   rode de novo: setup_meta_oauth.py --renew")
    print("6. Copie o token e cole na página que abriu no navegador (nunca na conversa com a IA)")
    print()
    print("=" * 60)
    print()
    token = chave_segura.pedir_chave(
        "Token da Meta", "Cole aqui o token que você gerou no Gerenciador de Negócios da Meta:",
        terminal=terminal)
    if not token:
        return 1
    rc = write_token(token)
    if rc != 0:
        return rc
    print()
    print("Validando token no Graph API…")
    ok, msg = validate_token_via_graph(token)
    if not ok:
        print(f"❌ Token rejeitado: {msg}")
        print("   Token foi gravado mas Graph API não aceita.")
        print("   Verifique permissões no Business Manager.")
        print("   Se o erro for Graph API 403 (Forbidden): o token existe mas nao tem")
        print("   autorizacao pra conta de anuncios. Confira (1) se ads_management e")
        print("   ads_read foram marcadas ao gerar o token e (2) se a CONTA DE ANUNCIOS")
        print("   esta atribuida ao System User como ativo no Business Manager.")
        return 3
    print(f"✅ Token validado — {msg}")
    print()
    print("Próximo passo:")
    print("  python3 setup/setup_meta_oauth.py --set-account act_<seu_id>")
    return 0


def cmd_sync_from_mcp():
    """Extrai access_token de ~/.claude.json (MCP oficial Meta) e grava em meta.env.

    Necessário após Via A — fetch_metrics.py (LaunchAgent) lê só de meta.env.
    """
    token, source = extract_token_from_claude_json()
    if not token:
        print("❌ Token não encontrado em ~/.claude.json (MCP oficial Meta).")
        print("   Confirme que rodou `mcp__meta-official__authenticate` + `complete_authentication`.")
        print("   Se Via A falhou, use Via B: python3 setup/setup_meta_oauth.py --renew")
        return 1
    if not _P.is_default:
        print(f"ℹ️  O token do MCP é o do login Meta deste Claude (um só, vale para todos os projetos). "
              f"Se o cliente '{_P.name}' tem token próprio (System User), use --renew neste projeto.")
    rc = write_token(token)
    if rc != 0:
        return rc
    print(f"   Origem: ~/.claude.json (MCP={source})")
    print()
    print("Validando token no Graph API…")
    ok, msg = validate_token_via_graph(token)
    if not ok:
        print(f"⚠️  Token gravado mas Graph rejeitou: {msg}")
        print("   Token pode estar expirado ou sem permissões. Tente Via B (--renew).")
        return 3
    print(f"✅ Token validado — {msg}")
    return 0


def cmd_instructions():
    tpa_paths.announce(_P)
    if not OPERACAO.exists():
        print("❌ Rode setup_base_s6.py (E0) primeiro.")
        return 1

    print("📡 Etapa 1 — Conectar conta Meta")
    print("=" * 60)
    print()
    print("INSTRUÇÕES PARA O CLAUDE (executar via tool calls):")
    print()
    print("VIA A — MCP oficial Meta (preferida no Claude Code; no Codex pule direto para a VIA B):")
    print("  1. mcp__meta-official__authenticate")
    print("     → recebe callback_url; mostre ao aluno e peça pra autorizar")
    print("  2. Aguarde o aluno colar a URL final do browser")
    print("  3. mcp__meta-official__complete_authentication(callback_url=<url>)")
    print("  4. mcp__meta-official__ads_get_ad_accounts")
    print("     → liste contas com is_ads_mcp_enabled=true (se >1, aluno escolhe)")
    print()
    print("  5. python3 setup/setup_meta_oauth.py --sync-from-mcp")
    print("     → ⚠️  OBRIGATÓRIO após Via A: copia token do ~/.claude.json")
    print("       pra meta.env. Sem isso, fetcher autônomo (LaunchAgent) falha.")
    print()
    print("⚠️  Use a Via B se: estiver no Codex (a Meta nao libera o MCP oficial para ele:")
    print("   'Dynamic registration is not available for this client'), se a Via A falhar")
    print("   com 'redirect_uris not registered', ou se a lista de contas vier vazia:")
    print()
    print("VIA B — System User Token (fallback):")
    print("  python3 setup/setup_meta_oauth.py --renew")
    print("  → guia o aluno a gerar token manual no Business Manager")
    print("  → abre uma página neste computador: o aluno cola o token LÁ, nunca na conversa")
    print("  → rode com limite de 10 minutos (o comando espera o aluno)")
    print("  → grava direto em meta.env (não precisa --sync-from-mcp)")
    print()
    print("APÓS QUALQUER VIA:")
    print("  python3 setup/setup_meta_oauth.py --set-account act_XXXXXXXX")
    print("  python3 setup/setup_meta_oauth.py --validate")
    print("    → exit 0 = tudo OK")
    print()
    print("=" * 60)
    print()
    print("⚠️  NUNCA exiba o access_token completo. Mostre só prefix+sufix.")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--set-account", metavar="ACT_ID",
                        help="Grava META_AD_ACCOUNT_ID em meta.env")
    parser.add_argument("--substituir-conta", action="store_true",
                        help="Com --set-account: troca a conta JÁ gravada neste projeto (sem isso, recusa)")
    parser.add_argument("--renew", action="store_true",
                        help="Fluxo Via B — abre página local pro aluno colar o token (fora da conversa)")
    parser.add_argument("--terminal", action="store_true",
                        help="Com --renew, em servidor sem navegador: o próprio aluno roda no terminal dele")
    parser.add_argument("--sync-from-mcp", action="store_true",
                        help="Copia token do ~/.claude.json (MCP oficial) pra meta.env")
    parser.add_argument("--validate", action="store_true",
                        help="Valida token + meta.env (Graph API GET /me)")
    args = parser.parse_args()

    if args.set_account or args.renew or args.sync_from_mcp:
        # quem grava credencial diz antes EM QUAL projeto está gravando
        tpa_paths.announce(_P, sys.stderr)
    if args.set_account:
        return write_account(args.set_account, args.substituir_conta)
    if args.renew:
        return cmd_renew(args.terminal)
    if args.sync_from_mcp:
        return cmd_sync_from_mcp()
    if args.validate:
        return cmd_validate()
    return cmd_instructions()


if __name__ == "__main__":
    sys.exit(main())
