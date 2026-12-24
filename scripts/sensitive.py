"""Temas delicados: acusação criminal, prisão, violência e morte não saem no site sem aprovação humana.

O robô lê a notícia e, antes de escrever qualquer coisa, confere se o tema é delicado:
  1. palavras (`flagged`): barato e sem erro para o que é óbvio (preso, polícia, homicídio, morte...);
  2. modelo pequeno (`confirm`): só para o que as palavras pegaram, tira o falso alarme ("Polícia libera
     público maior em São Januário") e a mesma notícia contada por outro veículo. Na dúvida, fica retida.
A escrita também devolve "sensitive", para o que as palavras não pegam.

A notícia retida vira um pedido de aprovação (issue no GitHub, `gh_issues.py`), só com o título e o link da
fonte. O repositório é público: o texto da matéria não é escrito nem guardado antes do sim.

Testes: python3 -m unittest scripts/test_sensitive.py
"""

import base64
import json
import os
import re

import gh_issues

MODEL = os.environ.get("TRIAGE_MODEL", "claude-haiku-4-5")
LABEL = "aprovar"
TITLE_PREFIX = "Aprovar notícia? "

WORDS = re.compile(
    r"\b(?:pres[oa]s?|pris(?:ão|ões)|presídios?|penitenciári\w+|detid[oa]s?|detenção|polícias?|policia(?:l|is)|delega(?:do|da|cia)\w*|"
    r"investiga\w+|inquéritos?|indicia\w+|denunci\w+|denúncias?|acus\w+|réus?|culpad[oa]s?|mandado|habeas|"
    r"crim(?:e|es|inal|inais|inos\w+)|estupr\w+|assédi\w+|abus(?:o|ou|ador)\w*|agress\w+|agredi\w+|violência|tráfico|traficante\w*|"
    r"facç(?:ão|ões)|milícias?|homicídios?|assassin\w+|matar|matou|mort[oa]s?|mortes?|morr\w+|falec\w+|velório|suicíd\w+|"
    r"racis\w+|injúria|homofobi\w+|fraudes?|estelionato|lavagem|corrup\w+|propinas?|doping|baleado|tiros?|sequestr\w+|assalt\w+)\b",
    re.IGNORECASE,
)
# expressões de futebol que usam as mesmas palavras
FOOTBALL = re.compile(
    r"mata-mata|matar o jogo|matar a partida|matou no peito|matar no peito|matou o jogo|morte súbita|tiros? de meta|tiros? livres?|"
    r"grupo da morte|bola morta|tempo morto|presos? na marcação|agressiv\w+",
    re.IGNORECASE,
)


def flagged(item: dict) -> bool:
    text = FOOTBALL.sub(" ", f"{item.get('title', '')} {item.get('desc', '')}")
    return WORDS.search(text) is not None


def confirm_prompt(item: dict, known: list) -> str:
    rows = "\n".join(f"{n}. {title}" for n, title in enumerate(known, 1))
    repeated = (
        f"\nNotícias delicadas que já temos:\n{rows}\n\n"
        "Responda REPETIDA se a notícia nova conta o MESMO fato de uma dessas, sem novidade concreta. Uma etapa nova da "
        "mesma história (foi solto, virou réu, foi condenado) não é repetida.\n"
    ) if known else ""
    return (
        "Você decide se uma notícia de futebol precisa de aprovação humana antes de sair num portal.\n\n"
        f"Título: {item['title']}\nTrecho: {item['desc']}\n{repeated}\n"
        "Responda SIM se a notícia trata de: acusação, investigação, processo ou condenação criminal de uma pessoa; prisão; "
        "violência, agressão ou ameaça fora do lance de jogo; racismo ou outra discriminação atribuída a alguém; doping; "
        "morte, doença grave ou suicídio de alguém.\n"
        "Responda NAO se for assunto comum: jogo, contratação, disputa administrativa, tribunal esportivo por cartão ou "
        "expulsão, venda da SAF, segurança e público de estádio.\n"
        "Na dúvida, responda SIM. Responda só uma palavra."
    )


def confirm(client, item: dict, known: list = (), usage=None) -> str:
    """"livre", "reter" ou "repetida". Resposta estranha retém; falha da API sobe, e a notícia fica para a próxima rodada."""
    known = list(known)[:30]
    response = client.messages.create(
        model=MODEL, max_tokens=8, messages=[{"role": "user", "content": confirm_prompt(item, known)}],
    )
    if usage is not None:
        usage(MODEL, response)
    words = re.findall(r"[a-z]+", response.content[0].text.lower().replace("ã", "a"))
    word = words[0] if words else ""
    if word == "nao":
        return "livre"
    return "repetida" if word == "repetida" and known else "reter"


# ---------- o pedido de aprovação ----------

ITEM_FIELDS = ("name", "title", "desc", "link", "image", "from_x", "official", "photos")
MARK = re.compile(r"<!-- item:([A-Za-z0-9+/=]+) -->")


def pack(item: dict) -> str:
    data = {k: item[k] for k in ITEM_FIELDS if item.get(k) is not None}
    return base64.b64encode(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("ascii")


def unpack(body: str) -> dict | None:
    m = MARK.search(body or "")
    if not m:
        return None
    try:
        item = json.loads(base64.b64decode(m.group(1)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(item, dict) or not str(item.get("link", "")).startswith("https://") or not item.get("title"):
        return None
    return {"name": "", "desc": "", "image": "", "from_x": False, **item}


def request_title(item: dict) -> str:
    title = " ".join(item["title"].split())
    return TITLE_PREFIX + (title if len(title) <= 140 else title[:137].rstrip() + "...")


def request_body(item: dict) -> str:
    return (
        "O robô encontrou uma notícia sobre tema delicado e não publicou.\n\n"
        f"**Fonte:** [{item['name']}]({item['link']})\n\n"
        "**Comente aqui ou responda ao e-mail:**\n"
        "- `sim`: o robô escreve a matéria, confere os fatos e publica no site.\n"
        "- `não`: a notícia é descartada.\n\n"
        "Leia a fonte antes de responder. Sem resposta, nada sai.\n\n"
        f"<!-- item:{pack(item)} -->"
    )


def answer(comment: str) -> str | None:
    """'sim', 'nao' ou None (comentário comum). Vale a primeira palavra: resposta por e-mail traz texto embaixo."""
    words = re.findall(r"[a-zãç]+", (comment or "").lower())
    if not words:
        return None
    if words[0] in ("sim", "pode", "publicar", "publica", "aprovar", "aprovado", "liberar"):
        return "sim"
    if words[0] in ("não", "nao", "descartar", "descarta", "recusar"):
        return "nao"
    return None


# ---------- a fila ----------

class Queue:
    """Os pedidos dos últimos dias, lidos uma vez por execução e só quando aparece um tema delicado."""

    def __init__(self, issues=gh_issues):
        self.issues, self._titles = issues, None

    def titles(self) -> list:
        if self._titles is None:
            self._titles = [i["title"].removeprefix(TITLE_PREFIX) for i in self.issues.recent(LABEL)]
        return self._titles

    def ask(self, item: dict) -> None:
        issue = self.issues.create(request_title(item), request_body(item), LABEL)
        self.titles().append(" ".join(item["title"].split()))
        print(f"RETIDA (tema delicado, aguardando aprovação): {item['title'][:70]} {issue['html_url']}")
