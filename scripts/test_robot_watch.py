"""python3 -m unittest scripts/test_robot_watch.py"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import robot_watch as w  # noqa: E402

NOW = datetime(2026, 12, 24, 15, tzinfo=timezone.utc)
NEWS = NOW - timedelta(hours=2)
CREDIT = "ERRO FATAL na API da Anthropic (autenticação, chave ou créditos): 400 Your credit balance is too low"


def runs(*conclusions, minutes=10):
    return [{"id": i, "conclusion": c, "html_url": "u", "created_at": (NOW - timedelta(minutes=minutes + 15 * i)).isoformat().replace("+00:00", "Z")}
            for i, c in enumerate(conclusions)]


class Diagnose(unittest.TestCase):
    def look(self, rs, log="", news=NEWS):
        return w.diagnose(rs, news, NOW, lambda r: log)

    def test_tudo_certo(self):
        self.assertEqual(self.look(runs("success", "success", "success"), "Uso da API"), {})

    def test_sem_credito_avisa_na_primeira(self):
        p = self.look(runs("success"), CREDIT)
        self.assertEqual(list(p), [w.STOPPED])
        self.assertIn("Acabou o crédito da Anthropic", p[w.STOPPED])

    def test_uma_falha_solta_nao_avisa(self):
        self.assertEqual(self.look(runs("failure", "failure", "success")), {})

    def test_tres_falhas(self):
        self.assertIn(w.STOPPED, self.look(runs("failure", "failure", "failure")))

    def test_robo_nao_chamado(self):
        self.assertIn("não roda há 5 horas", self.look(runs("success", minutes=310))[w.STOPPED])
        self.assertIn(w.STOPPED, self.look([]))

    def test_x_sem_credito(self):
        self.assertIn("Acabou o crédito do X", self.look(runs("success"), "  ERRO X: 402 Client Error")[w.X_OUT])

    def test_sem_noticia(self):
        self.assertIn(w.NO_NEWS, self.look(runs("success"), news=NOW - timedelta(hours=40)))


class Sync(unittest.TestCase):
    def test_nao_repete_e_so_fecha_com_prova(self):
        opened = [{"title": w.STOPPED, "number": 1}]
        self.assertEqual(w.sync({w.STOPPED: "x"}, opened, False), ([], []))
        self.assertEqual(w.sync({}, opened, False), ([], []))
        self.assertEqual(w.sync({}, opened, True), ([], opened))
        self.assertEqual(w.sync({w.X_OUT: "x"}, [], True), ([w.X_OUT], []))

    def test_prova(self):
        self.assertTrue(w.proven("Uso da API nesta execução (estimativa):"))
        self.assertFalse(w.proven("0 item(ns) novo(s)"))
        self.assertFalse(w.proven("Uso da API\n" + CREDIT))


class ListaVelha(unittest.TestCase):
    AGORA = w.parse_time("2026-12-30T14:16:00Z")
    VELHA = [{"status": "completed", "conclusion": "success", "created_at": "2026-12-29T16:00:00Z"}]
    NOVA = [{"status": "completed", "conclusion": "success", "created_at": "2026-12-30T14:15:00Z"}]

    def test_le_de_novo_quando_a_lista_vem_velha(self):
        respostas = [self.VELHA, self.NOVA]
        self.assertEqual(w.recent_runs(self.AGORA, True, lambda: respostas.pop(0), lambda s: None), self.NOVA)

    def test_chamado_pelo_robo_nunca_acusa_parada(self):
        self.assertIsNone(w.recent_runs(self.AGORA, True, lambda: self.VELHA, lambda s: None))

    def test_parada_de_verdade_continua_avisando(self):
        self.assertEqual(w.recent_runs(self.AGORA, False, lambda: self.VELHA, lambda s: None), self.VELHA)


if __name__ == "__main__":
    unittest.main()
