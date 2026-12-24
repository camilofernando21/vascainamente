"""Lê a resposta do dono num pedido de aprovação (approve-news.yml) e, se for "sim", escreve e publica a matéria.

  approve_news.py            lê o comentário, escreve a matéria e guarda o resultado
  approve_news.py --report   depois do envio ao GitHub: conta o resultado no pedido e fecha
  approve_news.py --failed   algo quebrou: avisa e deixa o pedido aberto

Testes: python3 -m unittest scripts/test_sensitive.py
"""

import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

import gh_issues
import sensitive

SITE = "https://www.vascainamente.com.br"
RESULT = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "aprovacao.json"


def robot():
    spec = importlib.util.spec_from_file_location("fetch_news", Path(__file__).resolve().parent / "fetch-news.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decide(comment: str, body: str, news=None, client=None) -> dict | None:
    """O resultado a contar no pedido, ou None quando o comentário não é uma resposta."""
    said = sensitive.answer(comment)
    if said is None:
        return None
    if said == "nao":
        return {"status": "descartada"}
    item = sensitive.unpack(body)
    if not item:
        return {"status": "ilegivel"}
    news = news or robot()
    article = news.write_checked(
        client or news.anthropic.Anthropic(), item, news.fetch_recent_videos(), news.load_recent_posts(),
        news.fact_guard.load_context(), {},
    )
    if article.get("blocked"):
        return {"status": "barrada", "motivo": "; ".join(article["blocked"])}
    if article.get("skip"):
        return {"status": "sem_noticia"}
    article["sensitive"] = True
    status, slug = news.place(article, item)
    return {"status": status, "slug": slug}


def message(result: dict) -> tuple:
    """(comentário, fecha o pedido?)"""
    link = f"{SITE}/{result.get('slug')}"
    return {
        "publicada": (f"Aprovada. Entra no ar em cerca de 2 minutos: {link}\n\nA matéria não é postada automaticamente no Instagram nem no X.", True),
        "atualizada": (f"O site já tinha uma matéria sobre isso. Acrescentei a novidade nela: {link}", True),
        "repetida": (f"O site já tem essa notícia: {link}", True),
        "descartada": ("Descartada. Nada foi publicado.", True),
        "sem_noticia": ("A fonte não traz informação suficiente para uma matéria. Nada foi publicado.", True),
        "barrada": (f"A checagem de fatos barrou o texto: {result.get('motivo')}\n\nComente `sim` para tentar de novo, ou `não` para descartar.", False),
        "ilegivel": ("Não consegui ler os dados deste pedido. Nada foi publicado.", False),
    }[result["status"]]


def main() -> int:
    number = int(os.environ["ISSUE_NUMBER"])
    if "--failed" in sys.argv:
        gh_issues.comment(number, "Não consegui publicar agora. Comente `sim` de novo daqui a alguns minutos.")
        return 0
    if "--report" in sys.argv:
        if not RESULT.exists():
            return 0
        text, done = message(json.loads(RESULT.read_text(encoding="utf-8")))
        gh_issues.comment(number, text)
        if done:
            gh_issues.close(number)
        return 0
    RESULT.unlink(missing_ok=True)
    result = decide(os.environ.get("COMMENT_BODY", ""), os.environ.get("ISSUE_BODY", ""))
    if result is None:
        print("Comentário comum, nada a fazer")
        return 0
    print(f"Resultado: {result}")
    RESULT.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
