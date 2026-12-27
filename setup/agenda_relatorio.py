"""Agendamento dos relatórios diários (Bônus 2 e 3) no Windows e no Linux.

macOS continua no LaunchAgent, dentro de setup_report_email.py e setup_report_whatsapp.py.
Windows: Agendador de Tarefas, com as mesmas peças da Etapa 9 (setup_launchagents.py).
Linux/WSL2: uma linha no crontab do usuário, sem tocar nas outras.

Um agendamento por projeto: a tarefa leva o nome do projeto e a linha do cron é
reconhecida pelo marcador E pela pasta do projeto. Rodar de novo atualiza, não duplica.
"""
import contextlib
import datetime
import os
import platform
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import tpa_paths  # noqa: E402

HORA, MINUTO = 8, 20  # depois da coleta das 8h05
WIN_RUNNER = "run_report_win.py"
# label do LaunchAgent -> (nome curto no cron, tarefa do Windows, script que envia)
RELATORIOS = {
    "com.zxlab.meta-report-email": ("email", "ZXLab Meta Report Email", "send_email_report.py"),
    "com.zxlab.meta-report-whatsapp": ("whatsapp", "ZXLab Meta Report WhatsApp", "send_whatsapp_report.py"),
}


def scripts_extras():
    """Scripts que só este sistema precisa ter na pasta do projeto."""
    return (WIN_RUNNER,) if platform.system() == "Windows" else ()


def agendar(p, base_label):
    """Agenda o relatório do projeto `p`. True só com o agendamento conferido."""
    try:
        if platform.system() == "Windows":
            return _agendar_windows(p, base_label)
        return _agendar_cron(p, base_label)
    except (OSError, subprocess.SubprocessError, tpa_paths.TpaError) as exc:
        print(f"❌ Não foi possível agendar o relatório: {exc}")
        return False


# ---------------------------------------------------------------- Windows
def win_task_names(p):
    """Tarefas dos dois relatórios do projeto `p` no Agendador."""
    return tuple(tpa_paths.win_task_name(tarefa, p.name) for _c, tarefa, _s in RELATORIOS.values())


def _agendar_windows(p, base_label):
    import setup_launchagents as etapa9

    _curto, tarefa, envio = RELATORIOS[base_label]
    nome = tpa_paths.win_task_name(tarefa, p.name)
    q = tpa_paths.ps_quote
    etapa9.avisar_tarefa_de_outra_pasta(nome, p.scripts_meta)
    acao = etapa9._win_action(etapa9.pythonw_path(), p.scripts_meta / WIN_RUNNER, envio)
    # Primeira execução sempre no próximo 8h20: com StartWhenAvailable, um início que já
    # passou hoje poderia contar como atrasado e enviar o relatório logo após instalar.
    script = f"""
$ErrorActionPreference = 'Stop'
{etapa9.WIN_COMMON}
$quando = [DateTime]'{HORA:02d}:{MINUTO:02d}'
if ($quando -le (Get-Date)) {{ $quando = $quando.AddDays(1) }}
$a = {acao}
$t = New-ScheduledTaskTrigger -Daily -At $quando
$s = New-ScheduledTaskSettingsSet @common -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName {q(nome)} -Action $a -Trigger $t -Settings $s -Force -Description {q(f"Tráfego Pago: relatório diário ({p.home})")} | Out-Null
"""
    res = tpa_paths.run_powershell(script)
    if res.returncode != 0:
        print(f"❌ Não consegui registrar a tarefa '{nome}':\n{(res.stderr or res.stdout).strip()}")
        return False
    if nome not in tpa_paths.win_task_states([nome]):
        print(f"❌ A tarefa '{nome}' não apareceu no Agendador de Tarefas depois do registro.")
        return False
    print(f"✅ Tarefa instalada/atualizada no Agendador de Tarefas: {nome}")
    return True


# ---------------------------------------------------------------- Linux (cron)
def _cron_quote(texto):
    # cron trata "%" como quebra de linha, mesmo entre aspas
    return shlex.quote(str(texto)).replace("%", "\\%")


def _marcador(p, base_label):
    return f"# tpa-relatorio:{RELATORIOS[base_label][0]}:{p.name}"


def linha_cron(p, base_label):
    """Linha do crontab: mesmos horário, script e arquivos de log do LaunchAgent."""
    log = str(p.logs / base_label[len("com.zxlab."):])
    return (
        f"{MINUTO} {HORA} * * * {_cron_quote(sys.executable)} "
        f"{_cron_quote(p.scripts_meta / RELATORIOS[base_label][2])} "
        f">> {_cron_quote(log + '.stdout.log')} 2>> {_cron_quote(log + '.stderr.log')} "
        f"{_marcador(p, base_label)}"
    )


def _e_nossa(linha, p, base_label):
    """Linha criada por este instalador para ESTE projeto (marcador e pasta conferem)."""
    linha = linha.strip()
    script = _cron_quote(p.scripts_meta / RELATORIOS[base_label][2])
    return not linha.startswith("#") and linha.endswith(" " + _marcador(p, base_label)) and f" {script} " in linha


def _e_manual(linha, p, base_label):
    """Linha ativa escrita à mão que já roda o mesmo envio deste projeto."""
    if linha.strip().startswith("#") or _e_nossa(linha, p, base_label):
        return False

    def simples(texto):
        return re.sub(r"[\\'\"]", "", texto)

    casa = simples(str(Path.home()))
    texto = re.sub(r"\$HOME\b|\$\{HOME\}|(?<!\S)~(?=/)", lambda _m: casa, simples(linha))
    alvo = simples(str(p.scripts_meta / RELATORIOS[base_label][2]))
    return re.search(r"(?<!\S)" + re.escape(alvo) + r"(?!\S)", texto) is not None


def _ler_crontab():
    """Texto do crontab do usuário ("" se ainda não há). Qualquer outra falha vira erro:
    gravar por cima do que não deu para ler apagaria as linhas da pessoa."""
    res = subprocess.run(["crontab", "-l"], capture_output=True, timeout=30, env=dict(os.environ, LC_ALL="C"))
    if res.returncode == 0:
        return res.stdout.decode("utf-8", "surrogateescape")
    erro = res.stderr.decode("utf-8", "replace").strip()
    if "no crontab for" in erro.lower():
        return ""
    raise tpa_paths.TpaError(f"não consegui ler o crontab ({erro[:200] or 'sem mensagem'}); nada foi alterado")


@contextlib.contextmanager
def _crontab_reservado(p):
    """Um instalador por vez entre ler e gravar o crontab: dois ao mesmo tempo (e-mail e
    WhatsApp) apagariam a linha um do outro. A trava é na própria pasta base."""
    import fcntl  # só existe fora do Windows

    pasta = os.open(str(p.base), os.O_RDONLY)
    try:
        fcntl.flock(pasta, fcntl.LOCK_EX)
        yield
    finally:
        os.close(pasta)


def _gravar_crontab(texto, lido):
    if _ler_crontab() != lido:  # a pessoa salvou um 'crontab -e' no meio do caminho
        raise tpa_paths.TpaError("o crontab mudou durante a instalação; nada foi alterado, rode de novo")
    res = subprocess.run(["crontab", "-"], input=texto.encode("utf-8", "surrogateescape"),
                         capture_output=True, timeout=30)
    if res.returncode != 0:
        erro = res.stderr.decode("utf-8", "replace").strip()
        raise tpa_paths.TpaError(f"o crontab recusou a gravação ({erro[:200] or 'sem mensagem'})")
    if _ler_crontab() != texto:
        raise tpa_paths.TpaError("o crontab não ficou como gravado; confira com 'crontab -l'")


def _agendar_cron(p, base_label):
    with _crontab_reservado(p):
        return _agendar_cron_reservado(p, base_label)


def _agendar_cron_reservado(p, base_label):
    nova = linha_cron(p, base_label)
    try:
        atual = _ler_crontab()
        linhas = atual.split("\n")
        if linhas[-1] == "":
            linhas.pop()
        manuais = [linha for linha in linhas if _e_manual(linha, p, base_label)]
        if manuais:
            print("❌ Já existe uma linha no seu crontab que roda este relatório. Nada foi alterado, "
                  "para não enviar duas vezes:")
            for linha in manuais:
                print(f"   {linha}")
            print("   Remova essa linha com 'crontab -e' e rode este instalador de novo.")
            return False
        saida, posta = [], False
        for linha in linhas:
            if not _e_nossa(linha, p, base_label):
                saida.append(linha)
            elif not posta:
                saida.append(nova)
                posta = True
        if not posta:
            saida.append(nova)
        texto = "\n".join(saida) + "\n"
        if texto != atual:
            _gravar_crontab(texto, atual)
    except (OSError, subprocess.SubprocessError, tpa_paths.TpaError) as exc:
        if isinstance(exc, FileNotFoundError):
            exc = "o comando 'crontab' não existe aqui (Ubuntu/Debian: sudo apt install cron)"
        print(f"❌ Não foi possível agendar no cron: {exc}")
        print("   Para agendar à mão, rode 'crontab -e' e cole esta linha:")
        print(f"   {nova}")
        return False
    agora = datetime.datetime.now().astimezone()
    print("✅ Linha instalada/atualizada no crontab. Confira com: crontab -l")
    print(f"   Vale o relógio deste computador: agora são {agora:%H:%M} ({agora:%Z}).")
    print("   O envio depende do serviço cron ligado (Ubuntu: systemctl status cron; "
          "WSL2: sudo service cron start).")
    return True


def remover_cron(p):
    """Tira do crontab só as linhas dos relatórios DESTE projeto.
    Devolve (linhas removidas, linhas escritas à mão que ainda rodam os envios dele)."""
    if not p.base.is_dir():
        return [], []  # nunca instalado aqui
    with _crontab_reservado(p):
        return _remover_cron_reservado(p)


def _remover_cron_reservado(p):
    try:
        atual = _ler_crontab()
    except FileNotFoundError:
        return [], []  # sem crontab instalado não há o que remover
    linhas = atual.split("\n")
    nossas = [linha for linha in linhas if any(_e_nossa(linha, p, b) for b in RELATORIOS)]
    manuais = [linha for linha in linhas if any(_e_manual(linha, p, b) for b in RELATORIOS)]
    if nossas:
        _gravar_crontab("\n".join(linha for linha in linhas if linha not in nossas), atual)
    return nossas, manuais
