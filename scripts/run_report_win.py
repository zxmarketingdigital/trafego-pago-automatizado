"""run_report_win.py — roda um relatório diário pelo Agendador de Tarefas do Windows.

Uso: pythonw.exe -X utf8 run_report_win.py send_email_report.py | send_whatsapp_report.py

O Agendador não guarda a saída do programa. Este script manda a saída e os erros para os
mesmos arquivos de log que o LaunchAgent usa no macOS e devolve o código de saída do envio.
"""
import datetime
import runpy
import sys
from pathlib import Path

LOGS = {
    "send_email_report.py": "meta-report-email",
    "send_whatsapp_report.py": "meta-report-whatsapp",
}

HERE = Path(__file__).resolve().parent  # <projeto>/scripts/meta
sys.path.insert(0, str(HERE))


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in LOGS:
        sys.exit("uso: run_report_win.py " + " | ".join(LOGS))
    envio = sys.argv[1]
    log_dir = HERE.parent.parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    base = str(log_dir / LOGS[envio])
    # pythonw não tem saída nenhuma (stdout e stderr são None): abre os arquivos antes do envio
    sys.stdout = open(base + ".stdout.log", "a", encoding="utf-8", buffering=1)
    sys.stderr = open(base + ".stderr.log", "a", encoding="utf-8", buffering=1)
    print(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {envio}")
    sys.argv = [str(HERE / envio)]
    # SystemExit e exceção sobem: o Python grava o erro no stderr acima e sai com o código certo
    runpy.run_path(str(HERE / envio), run_name="__main__")


if __name__ == "__main__":
    main()
