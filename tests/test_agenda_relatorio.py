"""Agendamento dos relatórios diários (Bônus 2 e 3) em macOS, Windows e Linux.

Roda os instaladores de verdade contra agendadores de MENTIRA (crontab, powershell.exe e
launchctl falsos, os únicos comandos no PATH), com HOME temporário e a rede travada também
nos processos filhos. Nada é agendado neste computador e nada é enviado.
"""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BONUS = {
    "email": ("setup_report_email.py", "send_email_report.py", "ZXLab Meta Report Email"),
    "whatsapp": ("setup_report_whatsapp.py", "send_whatsapp_report.py", "ZXLab Meta Report WhatsApp"),
}
META_ENV = """REPORT_EMAIL_TO=destino@example.com
REPORT_EMAIL_FROM=origem@example.com
SMTP_HOST=smtp.example.com
SMTP_USER=usuario
SMTP_PASSWORD=valor-de-teste
REPORT_WHATSAPP_PROVIDER=cloud_api
WHATSAPP_PHONE_NUMBER_ID=100
WHATSAPP_TOKEN=valor-de-teste
REPORT_WHATSAPP_TO=5500900000000
"""

# Carregado por todo Python do teste (PYTHONPATH): finge o sistema e trava a rede.
SITECUSTOMIZE = """
import os, platform, socket
platform.system = lambda: os.environ["FALSO_SO"]
def _travado(*a, **k):
    open(os.path.join(os.environ["FALSO_DIR"], "REDE"), "a").write("tentou\\n")
    raise OSError("rede travada no teste")
socket.socket.connect = socket.socket.connect_ex = _travado
socket.create_connection = socket.getaddrinfo = _travado
"""

FALSO_CRONTAB = """
import os, sys, time
d = os.environ["FALSO_DIR"]; arq = os.path.join(d, "crontab.txt"); modo = os.environ.get("FALSO_FALHA", "")
if sys.argv[1:] == ["-l"]:
    if modo == "ler":
        sys.exit("crontab: permission denied")
    if not os.path.exists(arq):
        sys.exit("no crontab for aluno")
    sys.stdout.buffer.write(open(arq, "rb").read())
    sys.stdout.flush()
    if modo == "lento":
        time.sleep(0.4)  # outro instalador teria tempo de gravar no meio
    if modo == "editar":  # a pessoa salva uma linha logo depois da primeira leitura
        open(arq, "ab").write(b"@daily nova\\n")
elif sys.argv[1:] == ["-"]:
    dados = sys.stdin.buffer.read()
    if modo == "gravar" or (dados and not dados.endswith(b"\\n")):
        sys.exit("errors in crontab file, can't install")
    open(arq, "wb").write(dados)
    open(os.path.join(d, "gravacoes"), "a").write("x")
else:
    sys.exit("uso inesperado: %r" % sys.argv)
"""

FALSO_POWERSHELL = """
import json, os, re, sys
d = os.environ["FALSO_DIR"]; arq = os.path.join(d, "tarefas.json"); modo = os.environ.get("FALSO_FALHA", "")
ps = sys.argv[-1]
tarefas = json.load(open(arq)) if os.path.exists(arq) else {}
texto = lambda s: s.replace("''", "'")
nomes = [texto(n) for n in re.findall(r"-TaskName '((?:[^']|'')*)'", ps)]
if "Register-ScheduledTask -TaskName" in ps and "Unregister" not in ps:
    open(os.path.join(d, "registro.ps1"), "a").write(ps)
    if modo == "gravar":
        sys.exit("Acesso negado")
    if modo != "sumir":
        for n, args in zip(nomes, re.findall(r"-Argument '((?:[^']|'')*)'", ps)):
            tarefas[n] = texto(args)
elif "Unregister-ScheduledTask" in ps:
    for n in nomes:
        tarefas.pop(n, None)  # o nome aparece no Stop e no Unregister
elif "'ACTION:'" in ps:
    print("ACTION:" + tarefas[nomes[0]] if nomes[0] in tarefas else "ABSENT")
elif "foreach ($n in @(" in ps:
    for n in re.findall(r"'((?:[^']|'')*)'", ps.split("@(", 1)[1].split("))", 1)[0]):
        if texto(n) in tarefas:
            print(texto(n) + "|Ready")
json.dump(tarefas, open(arq, "w"))
"""

FALSO_LAUNCHCTL = """
import os, sys
open(os.path.join(os.environ["FALSO_DIR"], "launchctl.log"), "a").write(" ".join(sys.argv[1:]) + "\\n")
"""


@unittest.skipIf(os.name == "nt", "os agendadores de mentira são scripts com shebang")
class Base(unittest.TestCase):
    so = ""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "Usuário d'Água 100%"  # espaço, acento, aspa simples e %
        self.falso = self.tmp / "falso"
        self.bin = self.tmp / "bin"
        for pasta in (self.home, self.falso, self.bin, self.tmp / "py"):
            pasta.mkdir()
        (self.tmp / "py" / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
        for nome, corpo in (("crontab", FALSO_CRONTAB), ("powershell.exe", FALSO_POWERSHELL),
                            ("launchctl", FALSO_LAUNCHCTL), ("lsof", ""), ("netstat", "")):
            exe = self.bin / nome
            exe.write_text("#!%s\n%s" % (sys.executable, corpo), encoding="utf-8")
            exe.chmod(0o755)
        self.base = self.home / ".operacao-ia"

    def tearDown(self):
        self.assertFalse((self.falso / "REDE").exists(), "algum processo tentou usar a rede")

    def env(self, projeto="", falha=""):
        env = {
            "HOME": str(self.home), "PATH": str(self.bin), "PYTHONPATH": str(self.tmp / "py"),
            "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1",
            "FALSO_SO": self.so, "FALSO_DIR": str(self.falso), "FALSO_FALHA": falha,
        }
        if projeto:
            env["TPA_PROJECT"] = projeto
        return env

    def rodar(self, script, *args, resposta="s\n", **kw):
        return subprocess.run([sys.executable, str(REPO / "setup" / script), *args], input=resposta,
                              capture_output=True, text=True, env=self.env(**kw), timeout=60)

    def pasta(self, projeto=""):
        return self.base / "tpa-projetos" / projeto if projeto else self.base

    def preparar(self, projeto=""):
        if projeto:
            pasta = self.pasta(projeto)
            pasta.mkdir(parents=True)
            porta = 8889 + len(list(pasta.parent.iterdir()))
            (pasta / "projeto.json").write_text(json.dumps({"nome": projeto, "porta": porta}), encoding="utf-8")
        config = self.pasta(projeto) / "config"
        config.mkdir(parents=True)
        (config / "meta.env").write_text(META_ENV, encoding="utf-8")

    def instalar(self, bonus, **kw):
        return self.rodar(BONUS[bonus][0], **kw)

    def instalar_ok(self, bonus, **kw):
        res = self.instalar(bonus, **kw)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("DRY RUN", res.stdout)  # a prévia continua aparecendo antes
        self.assertIn("agendado diariamente às 8h20", res.stdout)
        return res

    def chamadas(self, nome):
        arq = self.falso / nome
        return arq.read_text(encoding="utf-8") if arq.exists() else ""


class TestLinux(Base):
    so = "Linux"
    OUTRAS = ("# minhas tarefas\n0 3 * * * /usr/bin/backup --tudo\n".encode("utf-8")
              + b"@daily echo caf\xe9\n")  # byte fora do UTF-8 tem de sobreviver

    def crontab(self):
        arq = self.falso / "crontab.txt"
        return arq.read_bytes() if arq.exists() else None

    def linhas(self):
        return self.crontab().decode("utf-8", "surrogateescape").splitlines()

    def test_agenda_os_dois_sem_mexer_no_resto_e_sem_duplicar(self):
        self.preparar()
        (self.falso / "crontab.txt").write_bytes(self.OUTRAS)
        for bonus in BONUS:
            self.instalar_ok(bonus)
        depois = self.crontab()
        self.assertTrue(depois.startswith(self.OUTRAS))
        novas = self.linhas()[3:]
        self.assertEqual(len(novas), 2)
        for linha, bonus in zip(novas, BONUS):
            self.assertTrue(linha.startswith("20 8 * * * "), linha)
            self.assertTrue(linha.endswith(" # tpa-relatorio:%s:default" % bonus), linha)
            self.assertIn(BONUS[bonus][1], linha)
        for bonus in BONUS:
            self.instalar_ok(bonus)
        self.assertEqual(self.crontab(), depois)

    def test_primeiro_crontab_da_pessoa(self):
        self.preparar()
        self.instalar_ok("email")
        self.assertEqual(len(self.linhas()), 1)

    def test_reinstalar_troca_a_linha_no_lugar_e_junta_repetidas(self):
        self.preparar()
        self.instalar_ok("email")
        certa = self.crontab()
        velha = certa.replace(b"20 8 ", b"45 7 ")
        (self.falso / "crontab.txt").write_bytes(velha + self.OUTRAS + velha)
        self.instalar_ok("email")
        self.assertEqual(self.crontab(), certa + self.OUTRAS)

    def test_a_linha_gerada_roda_no_shell_e_grava_os_logs(self):
        self.preparar()
        self.instalar_ok("email")
        envio = self.base / "scripts" / "meta" / "send_email_report.py"
        envio.write_text("import sys\nprint('saiu')\nprint('erro', file=sys.stderr)\n", encoding="utf-8")
        comando = self.linhas()[0].split(" ", 5)[5].replace("\\%", "%")  # o que o cron entrega ao sh
        subprocess.run(["/bin/sh", "-c", comando], env=self.env(), check=True, timeout=60)
        logs = self.base / "logs"
        self.assertEqual((logs / "meta-report-email.stdout.log").read_text(encoding="utf-8"), "saiu\n")
        self.assertEqual((logs / "meta-report-email.stderr.log").read_text(encoding="utf-8"), "erro\n")

    def test_dois_projetos_e_desinstalar_so_um(self):
        (self.falso / "crontab.txt").write_bytes(self.OUTRAS)
        for projeto in ("", "cliente-a", "cliente-ab"):
            self.preparar(projeto)
            for bonus in BONUS:
                self.instalar_ok(bonus, projeto=projeto)
        antes = self.linhas()
        self.assertEqual(len(antes), 9)
        res = self.rodar("setup_uninstall.py", resposta="A\n", projeto="cliente-a")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.linhas(), [linha for linha in antes if not linha.endswith(":cliente-a")])
        self.assertEqual(len(self.linhas()), 7)

    def test_outra_instalacao_com_o_mesmo_nome_nao_e_tocada(self):
        self.preparar()
        alheia = b"20 8 * * * /usr/bin/python3 /outra/scripts/meta/send_email_report.py # tpa-relatorio:email:default\n"
        (self.falso / "crontab.txt").write_bytes(alheia)
        self.instalar_ok("email")
        self.assertEqual(len(self.linhas()), 2)
        self.rodar("setup_uninstall.py", resposta="A\n")
        self.assertEqual(self.crontab(), alheia)

    def test_resposta_nao_ou_sem_resposta_nao_agenda(self):
        self.preparar()
        for resposta in ("n\n", ""):
            res = self.instalar("email", resposta=resposta)
            self.assertEqual(res.returncode, 0)
            self.assertIn("Nada foi agendado", res.stdout)
        self.assertIsNone(self.crontab())

    def test_falhas_do_cron_aparecem_como_erro_e_preservam_o_crontab(self):
        self.preparar()
        (self.falso / "crontab.txt").write_bytes(self.OUTRAS)
        for falha in ("ler", "gravar"):
            res = self.instalar("whatsapp", falha=falha)
            self.assertEqual(res.returncode, 1, falha)
            self.assertIn("❌ Não foi possível agendar no cron", res.stdout)
            self.assertIn("20 8 * * * ", res.stdout)  # linha pronta para colar à mão
            self.assertNotIn("agendado diariamente", res.stdout)
            self.assertEqual(self.crontab(), self.OUTRAS)

    def test_dois_instaladores_ao_mesmo_tempo_nao_se_apagam(self):
        self.preparar()
        (self.falso / "crontab.txt").write_bytes(self.OUTRAS)
        procs = [subprocess.Popen([sys.executable, str(REPO / "setup" / BONUS[b][0])], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=self.env(falha="lento"))
                 for b in BONUS]
        for proc in procs:
            proc.stdin.write(b"s\n")
            proc.stdin.flush()
        for proc in procs:
            saida, _ = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, saida.decode("utf-8"))
        self.assertTrue(self.crontab().startswith(self.OUTRAS))
        self.assertEqual(len(self.linhas()), 5)

    def test_crontab_editado_no_meio_nao_e_sobrescrito(self):
        self.preparar()
        (self.falso / "crontab.txt").write_bytes(self.OUTRAS)
        res = self.instalar("email", falha="editar")
        self.assertEqual(res.returncode, 1)
        self.assertIn("mudou durante a instalação", res.stdout)
        self.assertTrue(self.crontab().startswith(self.OUTRAS + b"@daily nova\n"))
        self.assertNotIn(b"tpa-relatorio", self.crontab())

    def test_sem_crontab_instalado(self):
        self.preparar()
        (self.bin / "crontab").unlink()
        res = self.instalar("email")
        self.assertEqual(res.returncode, 1)
        self.assertIn("apt install cron", res.stdout)

    def test_linha_escrita_a_mao_nao_vira_envio_em_dobro(self):
        self.preparar()
        for caminho in ('"$HOME/.operacao-ia/scripts/meta/send_email_report.py"',
                        "~/.operacao-ia/scripts/meta/send_email_report.py"):
            manual = ("0 9 * * * python3 %s\n" % caminho).encode("utf-8")
            (self.falso / "crontab.txt").write_bytes(manual)
            res = self.instalar("email")
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn("não enviar duas vezes", res.stdout)
            self.assertEqual(self.crontab(), manual)
        (self.falso / "crontab.txt").write_bytes(b"#" + manual)  # comentada não envia nada
        self.instalar_ok("email")

    def test_desinstalar_com_crontab_ilegivel_nao_diz_completo(self):
        self.preparar()
        self.instalar_ok("email")
        antes = self.crontab()
        res = self.rodar("setup_uninstall.py", resposta="A\n", falha="ler")
        self.assertEqual(res.returncode, 1)
        self.assertIn("tpa-relatorio", res.stdout)
        self.assertEqual(self.crontab(), antes)


class TestWindows(Base):
    so = "Windows"

    def tarefas(self):
        arq = self.falso / "tarefas.json"
        return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}

    def test_agenda_os_dois_sem_duplicar(self):
        self.preparar()
        for bonus in ("email", "whatsapp", "email", "whatsapp"):
            self.instalar_ok(bonus)
        runner = self.base / "scripts" / "meta" / "run_report_win.py"
        self.assertEqual(self.tarefas(), {
            tarefa: '-X utf8 "%s" %s' % (runner, envio) for _s, envio, tarefa in BONUS.values()
        })
        self.assertTrue(runner.is_file())
        ps = self.chamadas("registro.ps1")
        self.assertIn("[DateTime]'08:20'", ps)
        self.assertIn("$quando = $quando.AddDays(1)", ps)  # instalar depois das 8h20 não envia na hora
        self.assertIn("StartWhenAvailable = $true", ps)
        self.assertNotIn("RunLevel", ps)  # sem pedir admin

    def test_dois_projetos_e_desinstalar_so_um(self):
        for projeto in ("", "cliente-a"):
            self.preparar(projeto)
            for bonus in BONUS:
                self.instalar_ok(bonus, projeto=projeto)
        self.assertEqual(len(self.tarefas()), 4)
        res = self.rodar("setup_uninstall.py", resposta="A\n", projeto="cliente-a")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(set(self.tarefas()), {tarefa for _s, _e, tarefa in BONUS.values()})

    def test_resposta_nao_nao_agenda(self):
        self.preparar()
        res = self.instalar("whatsapp", resposta="n\n")
        self.assertEqual(res.returncode, 0)
        self.assertIn("Nada foi agendado", res.stdout)
        self.assertEqual(self.tarefas(), {})

    def test_falha_do_agendador_aparece_como_erro(self):
        self.preparar()
        for falha in ("gravar", "sumir"):
            res = self.instalar("email", falha=falha)
            self.assertEqual(res.returncode, 1, falha)
            self.assertIn("❌", res.stdout)
            self.assertNotIn("agendado diariamente", res.stdout)
        (self.bin / "powershell.exe").unlink()
        res = self.instalar("email")
        self.assertEqual(res.returncode, 1)
        self.assertIn("❌ Não foi possível agendar", res.stdout)
        self.assertNotIn("Traceback", res.stderr)

    def test_etapa_9_continua_registrando_as_duas_tarefas(self):
        self.preparar()
        meta = self.base / "scripts" / "meta"
        meta.mkdir(parents=True)
        for nome in ("run_fetch_win.py", "serve_dashboard_win.py"):
            (meta / nome).write_text("", encoding="utf-8")
        res = self.rodar("setup_launchagents.py")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.tarefas(), {
            "ZXLab Meta Fetch": '-X utf8 "%s"' % (meta / "run_fetch_win.py"),
            "ZXLab Meta Dashboard": '-X utf8 "%s"' % (meta / "serve_dashboard_win.py"),
        })

    def _runner(self, corpo, *args):
        meta = self.base / "scripts" / "meta"
        meta.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "scripts" / "run_report_win.py", meta)
        (meta / "send_email_report.py").write_text(corpo, encoding="utf-8")
        res = subprocess.run([sys.executable, "-X", "utf8", str(meta / "run_report_win.py"), *args],
                             capture_output=True, text=True, env=self.env(), timeout=60)
        return res.returncode, [
            (self.base / "logs" / ("meta-report-email.%s.log" % f)).read_text(encoding="utf-8")
            if (self.base / "logs").exists() else "" for f in ("stdout", "stderr")]

    def test_runner_grava_logs_e_devolve_o_codigo(self):
        rc, (saida, erro) = self._runner(
            "import sys\nprint('✅ foi', sys.argv[1:])\nprint('aviso', file=sys.stderr)\nsys.exit(4)\n",
            "send_email_report.py")
        self.assertEqual(rc, 4)
        self.assertIn("✅ foi []", saida)
        self.assertEqual(erro, "aviso\n")

    def test_runner_grava_o_erro_inesperado(self):
        rc, (_saida, erro) = self._runner("raise RuntimeError('quebrou')\n", "send_email_report.py")
        self.assertEqual(rc, 1)
        self.assertIn("RuntimeError: quebrou", erro)

    def test_runner_so_aceita_os_dois_envios(self):
        rc, logs = self._runner("print('nunca')\n", "../outro.py")
        self.assertEqual((rc, logs), (1, ["", ""]))


class TestMac(Base):
    so = "Darwin"

    def test_mac_continua_no_launchagent(self):
        self.preparar()
        self.preparar("cliente-a")
        for projeto, sufixo in (("", ""), ("cliente-a", ".cliente-a")):
            for bonus, (_setup, envio, _t) in BONUS.items():
                res = self.instalar_ok(bonus, projeto=projeto)
                self.assertIn("LaunchAgent instalado/atualizado", res.stdout)
                label = "com.zxlab.meta-report-%s%s" % (bonus, sufixo)
                plist = self.home / "Library" / "LaunchAgents" / (label + ".plist")
                dados = plistlib.loads(plist.read_bytes())
                self.assertEqual(dados["Label"], label)
                self.assertEqual(dados["ProgramArguments"],
                                 [sys.executable, str(self.pasta(projeto) / "scripts" / "meta" / envio)])
                self.assertEqual(dados["StartCalendarInterval"], [{"Hour": 8, "Minute": 20}])
                self.assertTrue(self.chamadas("launchctl.log").endswith("unload %s\nload %s\n" % (plist, plist)))
        self.assertFalse((self.falso / "crontab.txt").exists())
        self.assertFalse((self.falso / "tarefas.json").exists())
        self.assertFalse((self.base / "scripts" / "meta" / "run_report_win.py").exists())

    def test_resposta_nao_nao_agenda(self):
        self.preparar()
        res = self.instalar("email", resposta="n\n")
        self.assertEqual(res.returncode, 0)
        self.assertIn("Nenhum LaunchAgent foi instalado.", res.stdout)
        self.assertEqual(self.chamadas("launchctl.log"), "")


if __name__ == "__main__":
    unittest.main()
