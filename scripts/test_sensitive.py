"""python3 -m unittest scripts/test_sensitive.py (sem rede e sem chave)"""

import contextlib
import io
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from test_triage import FakeClient, fetch_news  # noqa: E402
import approve_news  # noqa: E402
import sensitive  # noqa: E402
import social_post  # noqa: E402


def item(title, desc="", **kw):
    return {"name": "GE.Globo", "title": title, "desc": desc, "link": "https://ge.globo.com/x", "image": "", "from_x": False, **kw}


def article(**kw):
    return {"title": "Título da matéria", "excerpt": "Resumo.", "body": "Texto.", "seoTitle": "T", "seoDescription": "D",
            "category": "elenco", "importance": 4, "matchEvent": None, "lineup": None, "videoId": None,
            "duplicateOf": None, "update": None, "development": False, "sensitive": False, **kw}


class FakeIssues:
    def __init__(self, titles=()):
        self.made, self.old = [], [{"title": sensitive.TITLE_PREFIX + t} for t in titles]

    def recent(self, label):
        return self.old

    def create(self, title, body, label):
        self.made.append((title, body, label))
        return {"html_url": "https://github.com/x/1"}


class Words(unittest.TestCase):
    def test_retem(self):
        for t in ("David é preso no CT do Vasco", "Polícia detalha acusações", "Vasco lamenta morte de Henrique",
                  "Jogador vira réu por tráfico", "Prisão preventiva é decretada", "Torcedor é baleado", "Gesto racista na Arena",
                  "Ex-dirigente é indiciado", "Morre ídolo do Vasco", "Atacante testa positivo no doping"):
            self.assertTrue(sensitive.flagged(item(t)), t)

    def test_futebol_passa(self):
        for t in ("Vasco vence o Vitória por 3 a 0", "Vasco no grupo da morte da Copa do Brasil", "Mata-mata começa em maio",
                  "Coutinho perde chance de matar o jogo", "Vasco negocia com lateral", "Goleiro bate tiro de meta",
                  "Proposta agressiva por atacante", "Venda da SAF depende de ajustes"):
            self.assertFalse(sensitive.flagged(item(t)), t)


class Confirm(unittest.TestCase):
    def ask(self, text, known=()):
        return sensitive.confirm(FakeClient(text), item("David é preso"), known)

    def test_respostas(self):
        self.assertEqual(self.ask("SIM"), "reter")
        self.assertEqual(self.ask("NÃO."), "livre")
        self.assertEqual(self.ask("nao"), "livre")
        self.assertEqual(self.ask("REPETIDA", ["David preso"]), "repetida")
        self.assertEqual(self.ask("REPETIDA"), "reter")  # não havia nada para repetir
        self.assertEqual(self.ask(""), "reter")
        self.assertEqual(self.ask("Talvez"), "reter")


class Request(unittest.TestCase):
    def test_ida_e_volta(self):
        it = item("Título com --> e \"aspas\" <!-- x", "Trecho", from_x=True, official=True, photos=["https://p/1.jpg"])
        self.assertEqual(sensitive.unpack(sensitive.request_body(it)), it)

    def test_corpo_estragado(self):
        self.assertIsNone(sensitive.unpack("oi"))
        self.assertIsNone(sensitive.unpack("<!-- item:abcd -->"))

    def test_resposta(self):
        for c in ("sim", "Sim.", "SIM\n\nEm qui., 24 de dez. de 2026, bot escreveu:\n> não: descarta", "pode publicar"):
            self.assertEqual(sensitive.answer(c), "sim", c)
        for c in ("não", "Nao", "não publica"):
            self.assertEqual(sensitive.answer(c), "nao", c)
        for c in ("", "será?", "simples assim", "acho que sim"):
            self.assertIsNone(sensitive.answer(c), c)


class RobotRun(unittest.TestCase):
    """O laço inteiro do robô com uma notícia só."""

    def run_robot(self, news, written, verdict="SIM", issues=None, error=None):
        issues = issues or FakeIssues()
        queue = sensitive.Queue(issues)
        client = FakeClient(verdict)
        writer = mock.Mock(side_effect=error, return_value=written)
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            os.chdir(d)
            try:
                Path("content/noticias").mkdir(parents=True)
                feed = types.SimpleNamespace(entries=[{"title": news["title"], "summary": news["desc"], "link": news["link"]}])
                patches = [
                    mock.patch.object(fetch_news, "RSS_SOURCES", [{"name": "GE.Globo", "url": "u"}]),
                    mock.patch.object(fetch_news.feedparser, "parse", lambda u: feed, create=True),
                    mock.patch.object(fetch_news, "extract_image", lambda e: ""),
                    mock.patch.object(fetch_news, "fetch_x_items", lambda o: []),
                    mock.patch.object(fetch_news, "fetch_recent_videos", lambda: []),
                    mock.patch.object(fetch_news, "write_checked", writer),
                    mock.patch.object(fetch_news, "is_fatal_api_error", lambda e: "credit" in str(e)),
                    mock.patch.object(fetch_news.anthropic, "Anthropic", lambda: client),
                    mock.patch.object(fetch_news.panorama, "run", lambda *a, **k: None),
                    mock.patch.object(fetch_news.sensitive, "Queue", lambda: queue),
                    mock.patch.object(sys, "argv", ["fetch-news.py"]),
                    mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "a/b", "TRIAGE_MODE": "off"}),
                ]
                for p in patches:
                    p.start()
                try:
                    fetch_news.main()
                finally:
                    for p in patches:
                        p.stop()
                files = [p.read_text(encoding="utf-8") for p in Path("content/noticias").glob("*.md")]
                cache = Path(".news_cache.json").read_text()
            finally:
                os.chdir(old)
        return files, issues.made, writer.called, cache, out.getvalue()

    def test_delicada_fica_retida_sem_escrever(self):
        files, made, wrote, cache, _ = self.run_robot(item("David, do Vasco, é preso"), article())
        self.assertEqual((files, len(made), wrote), ([], 1, False))
        self.assertNotEqual(cache, "[]")  # não pede de novo a cada 15 minutos

    def test_repetida_nao_pede_de_novo(self):
        files, made, wrote, _, _ = self.run_robot(item("Vasco: David é preso no Rio"), article(), "REPETIDA", FakeIssues(["David é preso"]))
        self.assertEqual((files, made, wrote), ([], [], False))

    def test_falso_alarme_publica(self):
        files, made, _, _, _ = self.run_robot(item("Polícia libera mais público em Vasco x Palmeiras"), article(), "NAO")
        self.assertEqual((len(files), made), (1, []))
        self.assertNotIn("delicada", files[0])

    def test_escrita_reconhece_o_tema(self):
        files, made, _, _, _ = self.run_robot(item("Vasco: caso do atacante tem novidade"), article(sensitive=True))
        self.assertEqual((files, len(made)), ([], 1))

    def test_sem_credito_termina_bem_e_avisa_no_log(self):
        files, _, _, cache, out = self.run_robot(item("Vasco negocia com lateral"), None, error=Exception("credit balance too low"))
        self.assertIn("ERRO FATAL", out)
        self.assertEqual((files, cache), ([], "[]"))  # tenta a mesma notícia de novo quando o crédito voltar


class Approve(unittest.TestCase):
    def decide(self, comment, written=None):
        body = sensitive.request_body(item("David é preso"))
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            os.chdir(d)
            try:
                with mock.patch.object(fetch_news, "write_checked", lambda *a, **k: written), \
                        mock.patch.object(fetch_news, "fetch_recent_videos", lambda: []):
                    result = approve_news.decide(comment, body, fetch_news, object())
                files = {p.stem: p.read_text(encoding="utf-8") for p in Path("content/noticias").glob("*.md")}
                with mock.patch.object(social_post, "NEWS_DIR", Path(d) / "content/noticias"):
                    social = social_post.load_articles()
            finally:
                os.chdir(old)
        return result, files, social

    def test_sim_publica_e_fica_fora_das_redes(self):
        result, files, social = self.decide("sim", article())
        self.assertEqual(result["status"], "publicada")
        self.assertIn("delicada: true", files[result["slug"]])
        self.assertEqual(social, [])
        self.assertIn(result["slug"], approve_news.message(result)[0])

    def test_nao_e_comentario_comum(self):
        self.assertEqual(self.decide("não")[0], {"status": "descartada"})
        self.assertIsNone(self.decide("vou ver")[0])

    def test_barrada_deixa_aberto(self):
        result, files, _ = self.decide("sim", {"blocked": ["placar 2 a 1"]})
        self.assertEqual((files, approve_news.message(result)[1]), ({}, False))


if __name__ == "__main__":
    unittest.main()
