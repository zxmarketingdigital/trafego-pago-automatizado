"""Via B: o token vem da página local e nunca da conversa. HOME falso, sem rede."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "setup"))
import setup_meta_oauth as oauth  # noqa: E402

TOKEN = "EAAG" + "a1B2" * 20


class TokenForaDaConversaTest(unittest.TestCase):
    def rodar(self, token, *extra, valido=(True, "id=1")):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = Path(tmp.name) / "config" / "meta.env"
        saida = io.StringIO()
        with mock.patch.object(oauth, "META_ENV", env), \
                mock.patch.object(sys, "argv", ["setup_meta_oauth.py", "--renew", *extra]), \
                mock.patch.object(oauth.chave_segura, "pedir_chave", return_value=token) as pedir, \
                mock.patch.object(oauth, "validate_token_via_graph", return_value=valido), \
                contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            rc = oauth.main()
        return rc, env, saida.getvalue(), pedir

    def test_grava_sem_mostrar(self):
        rc, env, saida, pedir = self.rodar(TOKEN)
        self.assertEqual(rc, 0)
        self.assertIn(f"META_ACCESS_TOKEN={TOKEN}", env.read_text(encoding="utf-8"))
        self.assertNotIn(TOKEN, saida)
        self.assertFalse(pedir.call_args.kwargs["terminal"])
        if os.name == "posix":
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)

    def test_cancelar_nao_grava(self):
        rc, env, _, _ = self.rodar(None)
        self.assertEqual((rc, env.exists()), (1, False))

    def test_recusado_pela_meta(self):
        self.assertEqual(self.rodar(TOKEN, valido=(False, "HTTP 401"))[0], 3)

    def test_terminal_repassado(self):
        self.assertTrue(self.rodar(TOKEN, "--terminal")[3].call_args.kwargs["terminal"])

    def test_guias_nao_mandam_colar_na_conversa(self):
        for nome in ("CLAUDE.md", "AGENTS.md"):
            texto = (REPO / nome).read_text(encoding="utf-8")
            self.assertIn("O token nunca passa pela conversa", texto)
            self.assertNotIn("Aluno cola token gerado", texto)
        for arq in ("CLAUDE.md", "AGENTS.md", "docs/vps.md", "setup/setup_meta_oauth.py"):
            self.assertNotIn("--set-token", (REPO / arq).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
