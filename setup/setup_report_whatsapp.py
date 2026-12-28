#!/usr/bin/env python3
"""Instalador opt-in do Bônus 3 — relatório diário no WhatsApp."""

import filecmp
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Tuple


REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import tpa_paths  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agenda_relatorio  # noqa: E402

_P = tpa_paths.active_paths()
OPERACAO = _P.home
SCRIPT_DST_DIR = _P.scripts_meta
META_ENV = _P.meta_env
LOG_DIR = _P.logs
BASE_LABEL = "com.zxlab.meta-report-whatsapp"
# Projeto padrão mantém o nome histórico; projeto nomeado leva o nome no label.
PLIST_NAME = tpa_paths.label_for(BASE_LABEL, _P.name) + ".plist"
PLIST_SRC = REPO_ROOT / "launchagents" / (BASE_LABEL + ".plist")
PLIST_DST = Path.home() / "Library" / "LaunchAgents" / PLIST_NAME
SCRIPT_NAMES = ("report_formatter.py", "send_whatsapp_report.py")


def _copy_script(name: str) -> Tuple[bool, Path]:
    src = REPO_ROOT / "scripts" / name
    dst = SCRIPT_DST_DIR / name
    if not src.is_file():
        raise FileNotFoundError(f"Arquivo do bônus ausente no repositório: {src}")
    if dst.is_file() and filecmp.cmp(src, dst, shallow=False):
        dst.chmod(0o700)
        return False, dst
    shutil.copy2(src, dst)
    dst.chmod(0o700)
    return True, dst


def _install_plist() -> bool:
    if not PLIST_SRC.is_file():
        print(f"❌ Plist ausente no repositório: {PLIST_SRC}")
        return False
    try:
        PLIST_DST.parent.mkdir(parents=True, exist_ok=True)
        content = tpa_paths.render_plist(
            PLIST_SRC.read_text(encoding="utf-8"), _P, BASE_LABEL, sys.executable
        )
        PLIST_DST.write_text(content, encoding="utf-8")
        # unload antes do load torna a reinstalação segura e atualiza o job existente.
        subprocess.run(["launchctl", "unload", str(PLIST_DST)], capture_output=True)
        result = subprocess.run(
            ["launchctl", "load", str(PLIST_DST)],
            capture_output=True,
            text=True,
        )
    except (OSError, FileNotFoundError) as exc:
        print(f"❌ Não foi possível instalar o LaunchAgent: {exc}")
        return False
    if result.returncode != 0:
        print(f"❌ launchctl não carregou {PLIST_NAME}: {result.stderr.strip()}")
        return False
    print(f"✅ LaunchAgent instalado/atualizado: {PLIST_DST}")
    return True


def main() -> int:
    if platform.system() not in ("Darwin", "Windows", "Linux"):
        print(f"❌ Este agendamento funciona em macOS, Windows e Linux; sistema: {platform.system()}.")
        return 1
    mac = platform.system() == "Darwin"

    tpa_paths.announce(_P)
    SCRIPT_DST_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    tpa_paths.sync_helper(SCRIPT_DST_DIR)  # scripts instalados acham o próprio projeto
    try:
        for name in SCRIPT_NAMES + agenda_relatorio.scripts_extras():
            changed, dst = _copy_script(name)
            prefix = "✅ Instalado/atualizado" if changed else "⏭️  Já estava idêntico"
            print(f"{prefix}: {dst}")
    except (OSError, FileNotFoundError) as exc:
        print(f"❌ Não foi possível copiar os scripts: {exc}")
        return 1

    if META_ENV.exists():
        try:
            os.chmod(META_ENV, 0o600)
        except OSError as exc:
            print(f"❌ Não foi possível aplicar permissão 600 em {META_ENV}: {exc}")
            return 1
        print(f"✅ Permissão 600 confirmada em {META_ENV}")

    print("\n🔎 Validando configuração e mostrando a mensagem sem enviar…")
    dry_run = subprocess.run(
        [sys.executable, str(SCRIPT_DST_DIR / "send_whatsapp_report.py"), "--dry-run"],
        check=False,
    )
    if dry_run.returncode != 0:
        print(
            f"\n❌ Corrija as chaves indicadas em {META_ENV} e rode este instalador novamente."
        )
        return dry_run.returncode

    try:
        answer = input(
            "\nA mensagem acima está correta? Instalar envio diário às 8h20? [s/N]: "
        ).strip().lower()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer not in ("s", "sim", "y", "yes"):
        print("Agendamento cancelado. " + ("Nenhum LaunchAgent foi instalado." if mac else "Nada foi agendado."))
        return 0

    if not (_install_plist() if mac else agenda_relatorio.agendar(_P, BASE_LABEL)):
        return 1
    print("✅ Relatório no WhatsApp agendado diariamente às 8h20.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
