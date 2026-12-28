#!/usr/bin/env python3
"""Vascainamente News Fetcher — monitora RSS e publica notícias do Vasco."""

import feedparser
import json
import hashlib
import html
import urllib.request
import re
import os
import sys
import calendar
import unicodedata
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import anthropic

from x_source import fetch_x_items
import fact_guard
import gh_issues
import sensitive
import triage
import panorama

RSS_SOURCES = [
    {"name": "GE.Globo",           "url": "https://ge.globo.com/rss/ge/"},
    # Vasco-only ge feed (adds base and women's team news, tested 2026-10-09: 100 items)
    {"name": "GE.Globo",           "url": "https://ge.globo.com/rss/ge/futebol/times/vasco/"},
    {"name": "ESPN Brasil",        "url": "https://www.espn.com.br/rss/news"},
    {"name": "UOL Esporte",        "url": "https://rss.uol.com.br/feed/esporte.xml"},
    {"name": "Trivela",            "url": "https://trivela.com.br/feed/"},
    {"name": "Gazeta Esportiva",   "url": "https://www.gazetaesportiva.com/rss/"},
    # Ligadas em 27/12/2026. third_party: aproveitam apuração de outros, então a escrita é obrigada a dar o crédito
    # (THIRD_PARTY_NOTE). since: o que já estava no feed antes de ligar não vira notícia velha.
    # O feed geral do ENM mistura todos os clubes, por isso lê mais entradas.
    {"name": "Esporte News Mundo", "url": "https://esportenewsmundo.com.br/feed/",
     "limit": 30, "third_party": True, "since": "2026-12-27T15:00:00-03:00"},
    {"name": "Rádio Tupi",         "url": "https://tupi.fm/tag/vasco/feed/",
     "third_party": True, "no_development": True, "since": "2026-12-27T18:45:00-03:00"},
    # Lance! e Goal Brasil descontinuaram seus feeds RSS públicos (404/410
    # em todas as URLs conhecidas testadas em 2026-08-28). Reativar se/quando
    # publicarem um feed novamente.
    # vasco.com.br não tem RSS (site em app JS; /feed, /rss e wp-json dão 404 em 2026-10-09).
]

VASCO_KEYWORDS = [
    "vasco", "crvg", "cruz maltina", "são januário",
    "vasco da gama", "vascaíno", "vascaína",
]

# Categories the AI may choose, with the definitions it gets in the prompt (also used by reclassify.py).
CATEGORIES = ["transferencia", "resultado", "elenco", "base", "feminino", "clube", "urgente"]
CATEGORY_GUIDE = """Categorias (escolha UMA, pelo assunto principal da notícia):
- transferencia: chegada ou saída de jogador ou técnico, negociações, propostas, empréstimos, rescisões.
- resultado: jogo do time profissional masculino: prévia, onde assistir, placar, análise e repercussão da partida, e também o adversário do próximo jogo (lesões, escalação, técnico e arbitragem do rival).
- elenco: SOMENTE jogadores, técnico e comissão do Vasco: lesão, escalação, treino, renovação de contrato, situação no elenco. Jogador de outro clube nunca é elenco.
- base: categorias de base (sub-15 a sub-20) e seus torneios.
- feminino: qualquer time feminino do Vasco.
- clube: diretoria, política, SAF, finanças, estádio, torcida, institucional e o que não couber acima.
- urgente: SOMENTE quando o clube anunciou oficialmente, no dia, algo grande. Na dúvida, use outra categoria."""

# Keyword fallback, used only when the AI answer is missing or invalid.
# Order matters: the most specific teams first. No "urgente" here (that is the AI's call).
CATEGORY_RULES = [
    ("feminino", r"\bfeminin|\bmeninas da colina|\bgigantes da colina\b"),
    ("base", r"\bsub-?\d{2}\b|categorias de base|\bda base\b|\bjunior(es)?\b"),
    ("transferencia", r"contrat|\breforço|\bassin(a|ou)\b|\bacert(a|ou)\b|negocia|transferência|emprestad|empréstimo|rescind|\bsaída\b|\bproposta\b"),
    ("elenco", r"escalaç|desfalque|\blesão\b|lesionad|\btreino\b|\brenova|departamento médico|\bdm\b"),
    ("resultado", r"\bvenc(e|eu)\b|\bperd(e|eu)\b|\bempat(a|ou)\b|\bgole(ia|ou)\b|\bvitória\b|\bderrota\b|\d+\s*x\s*\d+|onde assistir|\bao vivo\b"),
]

def is_vasco(title: str, desc: str = "") -> bool:
    title_lower = title.lower()
    desc_lower = desc.lower()

    VASCO_TERMS = [
        "vasco", "crvg", "cruz maltina", "são januário",
        "vasco da gama", "vascaíno", "gigante da colina"
    ]

    # A palavra "vasco" TEM que estar no TÍTULO
    # Não basta estar só na descrição
    # Palavra inteira: "Vasconcelos" e "Vasconcellos" não são Vasco.
    def has_term(term: str, text: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text) is not None

    title_has_vasco = any(has_term(term, title_lower) for term in VASCO_TERMS)
    if not title_has_vasco:
        return False

    # Blacklist: se o título menciona rivais em destaque, rejeitar
    RIVALS = [
        "flamengo", "fluminense", "botafogo", "palmeiras",
        "corinthians", "são paulo", "santos", "atletico",
        "grêmio", "internacional", "cruzeiro", "bahia"
    ]

    # Se o título começa com rival ou rival aparece antes de "vasco", rejeitar
    for rival in RIVALS:
        if rival in title_lower:
            rival_pos = title_lower.find(rival)
            vasco_pos = min([title_lower.find(t) for t in VASCO_TERMS if has_term(t, title_lower)], default=999)
            if rival_pos < vasco_pos:
                return False

    return True

def classify(title: str, desc: str = "") -> str:
    """Keyword fallback (word boundaries, so "com base em" is not "base")."""
    text = (title + " " + desc).lower()
    for cat, pattern in CATEGORY_RULES:
        if re.search(pattern, text):
            return cat
    return "clube"

def valid_category(value) -> str | None:
    """Accepts "Feminino", " transferência " etc.; anything outside the list is None."""
    if not isinstance(value, str):
        return None
    norm = unicodedata.normalize("NFKD", value.strip().lower()).encode("ascii", "ignore").decode()
    return norm if norm in CATEGORIES else None

def extract_image(entry) -> str:
    media = entry.get("media_content")
    if media and isinstance(media, list) and media[0].get("url"):
        return media[0]["url"]

    enclosures = entry.get("enclosures")
    if enclosures and isinstance(enclosures, list) and enclosures[0].get("href"):
        return enclosures[0]["href"]

    for link in entry.get("links") or []:
        if str(link.get("type", "")).startswith("image") and link.get("href"):
            return link["href"]

    return ""

def full_text(entry, limit: int = 2500) -> str:
    """Texto limpo da matéria no feed: é nele que aparece quem apurou a informação."""
    content = entry.get("content")
    raw = content[0].get("value", "") if content else ""
    raw = raw or entry.get("summary", "")
    raw = re.sub(r"(?is)<(script|style|blockquote|figure)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()
    # rodapé padrão do WordPress ("O post ... apareceu primeiro em ...")
    text = re.split(r"\bO post .{0,200}? apareceu primeiro", text)[0].strip()
    return text[:limit]

def published_before(entry, since: str) -> bool:
    """Sem data também conta como antiga: melhor perder uma do que publicar notícia velha."""
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    return not t or calendar.timegm(t) < datetime.fromisoformat(since).timestamp()

def fetch_page(url: str) -> str:
    agent = "Mozilla/5.0 (compatible; VascainamenteBot/1.0; +https://www.vascainamente.com.br)"
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read(3_000_000).decode("utf-8", "ignore")

def club_photo(url: str) -> tuple:
    """(foto, crédito) da matéria, só quando o crédito é do próprio Vasco. Foto de agência (Getty, AFP),
    de outro clube ou captura de tela fica de fora, e o site usa a capa dele."""
    try:
        page = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw := fetch_page(url))
        image = (re.search(r'property=["\']og:image["\'][^>]*?content=["\'](https://[^"\']+)', raw)
                 or re.search(r'content=["\'](https://[^"\']+)["\'][^>]*?property=["\']og:image["\']', raw))
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))
        # só o primeiro "Foto:" da página, que é o da imagem principal
        first = re.search(r"Foto\s*:", text)
        credit = first and re.match(
            r"Foto\s*:\s*([^|/:]{2,40}/\s?(?:CR )?Vasco(?: da Gama)?)(?![\w])(?!\s?TV\b)", text[first.start():])
        if image and credit and "reprodu" not in credit.group(1).lower():
            return image.group(1), credit.group(1).strip()
    except Exception as e:  # sem foto a matéria sai do mesmo jeito
        print(f"  Foto: não consegui ler a página ({type(e).__name__})")
    return "", ""

def fingerprint(title: str) -> str:
    return hashlib.md5(title.lower().strip().encode()).hexdigest()[:12]

def load_cache(path: str) -> set:
    try:
        return set(json.loads(Path(path).read_text()))
    except Exception:
        return set()

def save_cache(path: str, data: set):
    # Sorted, and only written when it changes: a set has no stable order, so dumping it as-is
    # rewrote the file on every run, which made the workflow commit (and Vercel deploy) with no news.
    text = json.dumps(sorted(data))
    p = Path(path)
    if p.exists() and p.read_text() == text:
        return
    p.write_text(text)

def slugify(text: str) -> str:
    text = text.lower()
    for a, b in [("á","a"),("à","a"),("ã","a"),("â","a"),("é","e"),("ê","e"),
                 ("í","i"),("ó","o"),("õ","o"),("ô","o"),("ú","u"),("ç","c")]:
        text = text.replace(a, b)
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"\s+", "-", text.strip())
    return text[:70]

# Official Vasco TV channel (public feed). Its recent videos are offered to the AI so a news item
# can carry the matching video (press conference, goals, behind the scenes).
VASCO_TV_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id=UCZD5qcen7lbLPFTjfvdLFcw"
VIDEO_WINDOW_HOURS = 48
MATCH_BROADCAST = re.compile(r"^\s*ao vivo\b.*\S\s+x\s+\S", re.IGNORECASE)

def fetch_recent_videos() -> list:
    """Videos from the last 48h. Any failure returns [] so news keep being published without video."""
    try:
        feed = feedparser.parse(VASCO_TV_FEED)
        if getattr(feed, "bozo", False) and not feed.entries:
            raise ValueError(feed.get("bozo_exception"))
        cutoff = time.time() - VIDEO_WINDOW_HOURS * 3600
        videos = []
        for entry in feed.entries:
            vid = entry.get("yt_videoid", "")
            published = entry.get("published_parsed")
            if not vid or not published or calendar.timegm(published) < cutoff:
                continue
            # full match broadcasts ("AO VIVO - VASCO x OLARIA ...") last hours: not a news video.
            # Live press conferences ("AO VIVO | COLETIVA ...") stay.
            if MATCH_BROADCAST.search(entry.get("title", "")):
                continue
            videos.append({"id": vid, "title": entry.get("title", "").strip()})
        print(f"Vasco TV: {len(videos)} video(s) nas ultimas {VIDEO_WINDOW_HOURS}h")
        return videos
    except Exception as e:
        print(f"  AVISO: feed da Vasco TV indisponivel, seguindo sem video: {e}")
        return []

def video_prompt(videos: list) -> str:
    if not videos:
        return ""
    lines = "\n".join(f"- {v['id']}: {v['title']}" for v in videos)
    return f"\nVídeos publicados nos últimos 3 dias no canal oficial Vasco TV (ID: título):\n{lines}\n"

VIDEO_FIELD = (
    "\n- \"videoId\": o ID de UM vídeo da lista acima SOMENTE se o vídeo mostrar o fato principal desta notícia: "
    "a partida, quando a notícia é o próprio jogo (resultado, gols, análise da partida); "
    "a coletiva, quando a notícia é sobre o que o técnico disse na coletiva; "
    "a zona mista, quando a notícia traz falas de jogadores logo após o jogo; "
    "o treino, quando a notícia é sobre aquele treino. "
    "Não basta ser do mesmo jogo ou citar a mesma pessoa. Para episódio pontual (lesão, desmaio, mensagem em rede social, "
    "polêmica, política, estádio, ingressos) ou se não estiver claro de onde veio a informação, responda null. "
    "Na dúvida, null: é melhor sem vídeo do que com vídeo errado."
)

# Matches a dash used as punctuation. Dashes between digits (placar 2–1, 2023–2024)
# become a hyphen so the meaning survives; everything else becomes a comma.
DIGIT_DASH = re.compile(r"(?<=\d)\s*[—–]\s*(?=\d)")
LINE_START_DASH = re.compile(r"^[ \t]*[—–][ \t]*", re.MULTILINE)
DASH = re.compile(r"[ \t]*[—–][ \t]*")
COMMA_BEFORE_PUNCT = re.compile(r",\s*([,.;:!?])")

def strip_dashes(text: str) -> str:
    """Remove travessão (—) e meia-risca (–) de texto visível no site."""
    text = DIGIT_DASH.sub("-", text)
    text = LINE_START_DASH.sub("", text)
    text = DASH.sub(", ", text)
    text = COMMA_BEFORE_PUNCT.sub(r"\1", text)
    return re.sub(r",[ \t]*$", "", text, flags=re.MULTILINE)

# Errors that will fail every call (bad key, no permission, no credits): stop the run
# with a non-zero exit so the GitHub Actions job goes red and sends the e-mail.
def is_fatal_api_error(e: Exception) -> bool:
    if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return True
    if isinstance(e, anthropic.APIStatusError):
        msg = str(e).lower()
        return "credit balance" in msg or "billing" in msg
    return False

# The servers run in UTC: every date written by the robot uses Sao Paulo time explicitly.
SP_TZ = ZoneInfo("America/Sao_Paulo")

# Same-fact detection: news published in the last 48h are sent to the AI (title + summary) in the
# same call that rewrites the article, so a story already covered by another source is skipped,
# or appended to the existing article when it brings important new information.
RECENT_WINDOW_HOURS = 72
RECENT_MAX = 60
FRONT_FIELD = re.compile(r'^(title|slug|date|excerpt|matchEvent):\s*"(.*)"\s*$', re.MULTILINE)

def load_recent_posts() -> list:
    cutoff = time.time() - RECENT_WINDOW_HOURS * 3600
    posts = []
    for path in Path("content/noticias").glob("*.md"):
        try:
            text = path.read_text(encoding="utf-8")
            end = text.find("\n---", 4)
            fields = dict(FRONT_FIELD.findall(text[:end]))
            ts = datetime.fromisoformat(fields["date"]).timestamp()
        except Exception:
            continue
        if ts >= cutoff:
            posts.append({
                "slug": fields.get("slug") or path.stem,
                "title": fields.get("title", ""),
                "excerpt": fields.get("excerpt", ""),
                "matchEvent": fields.get("matchEvent"),
                "path": path,
                "ts": ts,
            })
    posts.sort(key=lambda p: -p["ts"])
    return posts[:RECENT_MAX]

def recent_prompt(recent: list) -> str:
    if not recent:
        return ""
    lines = "\n".join(
        f"- {p['slug']}: {p['title']} | {p['excerpt'][:200]}" + (f" [{p['matchEvent']}]" if p.get("matchEvent") else "")
        for p in recent
    )
    return f"\nMatérias já publicadas no site nos últimos 3 dias (slug: título | resumo):\n{lines}\n"

DUPLICATE_FIELD = (
    "\n- \"duplicateOf\": o slug de UMA matéria publicada acima que noticia o MESMO fato desta notícia "
    "(o mesmo anúncio, a mesma decisão, o mesmo resultado, a mesma declaração), ou null. "
    "O site tem UMA matéria por fato. Regras para jogos: cada jogo tem no máximo UMA prévia (horário, onde assistir, "
    "provável escalação, 'tudo sobre', 'acompanhe ao vivo' e 'o que se sabe' são todos a mesma prévia) e UM resultado "
    "(placar, como foi, 'vence', 'bate', 'vira', 'atropela', 'empata' são o mesmo resultado). Se já existe a prévia "
    "ou o resultado daquele jogo, esta notícia é o mesmo fato. Também é o mesmo fato: a mesma entrevista ou coletiva da "
    "mesma pessoa, a mesma decisão da Justiça, o mesmo anúncio oficial, a mesma contratação, a mesma morte, contados "
    "com outras palavras ou por outro veículo. São fatos diferentes, e podem ser publicados: a prévia e o resultado "
    "do mesmo jogo, a fala de outra pessoa, uma análise ou bastidor com informação que a matéria publicada não tem. "
    "Os gols seguintes de um jogo são o mesmo fato da matéria do primeiro gol (marcada [gol]): use update com o novo "
    "placar e quem marcou. "
    "Na dúvida entre mesmo fato e fato novo sobre o mesmo jogo ou anúncio, é o mesmo fato."
    "\n- \"update\": somente se duplicateOf não for null. Use APENAS para um fato concreto e novo que muda o que o "
    "torcedor sabe e que NÃO está no título nem no resumo da matéria publicada: horário ou data definidos, ingressos "
    "à venda ou preço, local confirmado, lesão ou desfalque confirmado, valores de negócio, placar. Escreva 1 ou 2 "
    "frases como notícia, direto ao fato (nunca \"a notícia informa\" ou \"a fonte detalha\"). Nomes, cargos, "
    "grafias, detalhes do processo ou outra forma de contar o mesmo fato NÃO são novidade: nesses casos, null."
    "\n- \"development\": true somente se duplicateOf não for null e esta notícia for um DESDOBRAMENTO que merece "
    "manchete própria: decisão nova ou revertida (Justiça, Conmebol, CBF, clube), recurso apresentado, lesão ou "
    "desfalque confirmado por exame, marca de ingressos vendidos ou esgotados, negociação que avançou ou fechou, ou "
    "qualquer fato que deixa o título da matéria publicada errado ou desatualizado. Nesse caso escreva title, excerpt e "
    "body sobre o desdobramento e preencha update com 1 frase sobre ele. false se for o mesmo fato contado de novo, "
    "por outro veículo, ou só um detalhe a mais. Também false se o que esta notícia conta aconteceu ANTES do que a "
    "matéria publicada já relata (fonte atrasada contando uma etapa anterior da mesma história)."
)

X_NOTE = (
    "\nATENÇÃO: o texto da notícia é um post de um setorista no X, não uma matéria pronta. "
    "Se ele não trouxer uma informação concreta e nova sobre o Vasco (contratação, saída, lesão, escalação, "
    "bastidor apurado, data ou local de jogo), responda SOMENTE {\"skip\": true}. "
    "Opinião, piada, enquete, palpite, divulgação de live ou de outro conteúdo também são skip. "
    "Se for notícia, trate como apuração do setorista: diga no título ou no primeiro parágrafo que a informação é dele "
    "(por exemplo \"segundo o setorista ...\"), não afirme como fato confirmado pelo clube e não invente detalhes "
    "que não estão no post.\n"
)

THIRD_PARTY_NOTE = (
    "\nATENÇÃO: este veículo aproveita apuração de outros. Se o trecho disser quem apurou ou revelou a informação "
    "(um jornalista, o ge, a ESPN etc.), diga no primeiro parágrafo que a informação é dele (\"segundo ...\"). "
    "Se não disser, atribua ao veículo da linha Fonte. Em negociação (contratação, saída, empréstimo, venda, "
    "proposta), só afirme como fechado se o trecho disser que o Vasco anunciou oficialmente. Caso contrário, "
    "o título e o texto tratam como negociação, sem \"acerta\", \"fecha\" ou \"confirma\" como fato do clube.\n"
)

LINEUP_FIELD = (
    "\n- \"lineup\": SOMENTE quando matchEvent for \"escalacao\" e o texto ou a imagem do post trouxerem os 11 titulares "
    "do Vasco com nomes legíveis: {\"formation\": a formação como \"4-2-3-1\" ou null, \"starters\": os 11 titulares, "
    "goleiro primeiro, \"bench\": os reservas (lista vazia se não aparecerem), \"coach\": o técnico ou null}. "
    "Copie os nomes exatamente como aparecem. Se não tiver certeza dos 11 nomes, lineup deve ser null. "
    "Nunca invente nem complete nomes."
)

OFFICIAL_NOTE = (
    "\nATENÇÃO: o texto da notícia é um post do perfil oficial do Vasco no X. O que ele informa é oficial e pode ser "
    "afirmado como fato (\"o Vasco divulgou\", \"o clube confirmou\"). É notícia: escalação confirmada, gol, resultado "
    "final, contratação, saída, renovação, lesão, comunicado oficial, ingressos, data ou local de jogo. Se houver imagem, "
    "leia nela os nomes da escalação, o placar ou o comunicado. Marketing, produto, sócio-torcedor, meme, contagem "
    "regressiva, aniversário, convite para live, bastidor sem informação e lances do jogo que não são gol (cartão, "
    "substituição, intervalo, chance perdida) são skip: responda SOMENTE {\"skip\": true}. Nunca invente nome, "
    "número ou placar que não esteja no texto ou na imagem.\n"
)

WEEKDAY_NAMES = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


def fidelity_rules(context: dict) -> str:
    """Regras contra detalhe inventado: o modelo só tem título e trecho, então só pode usar o que está neles."""
    now = datetime.now(SP_TZ)
    fixed = []
    if context.get("tecnico"):
        fixed.append(f"o técnico do Vasco é {context['tecnico']}")
    if context.get("temporada"):
        fixed.append(f"a temporada é {context['temporada']}")
    fixed.append(f"o site se chama {context.get('site', 'Vascainamente')}")
    return (
        "\nREGRA DE FIDELIDADE (a mais importante): use SOMENTE os fatos do título e do trecho da notícia. "
        "Não acrescente placar, número, ano, data, dia da semana, horário, local, estádio, competição, rodada, "
        "valor, idade, nome de pessoa nem citação que não estejam lá. Se o trecho for curto, a matéria é curta: "
        "é melhor um parágrafo certo do que três com detalhe inventado. Se a fonte for coluna ou opinião, "
        "atribua ao autor e não trate a opinião como fato. "
        f"Fatos fixos que você pode usar: {'; '.join(fixed)}. "
        f"Hoje é {WEEKDAY_NAMES[now.weekday()]}, {now.strftime('%d/%m/%Y')}.\n"
    )


USAGE = {}  # tokens por modelo nesta execução, para estimar o custo no fim
PRICES = {  # US$ por milhão de tokens: entrada, saída, escrita de cache, leitura de cache (tabela pública de 2026)
    "claude-sonnet-4-6": (3.00, 15.00, 3.75, 0.30),
    "claude-haiku-4-5": (1.00, 5.00, 1.25, 0.10),
}


def track_usage(model: str, response) -> None:
    u = getattr(response, "usage", None)
    if u is None:
        return
    row = USAGE.setdefault(model, {"calls": 0, "in": 0, "out": 0, "write": 0, "read": 0})
    row["calls"] += 1
    row["in"] += getattr(u, "input_tokens", 0) or 0
    row["out"] += getattr(u, "output_tokens", 0) or 0
    row["write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
    row["read"] += getattr(u, "cache_read_input_tokens", 0) or 0


def usage_summary() -> str:
    """Uma linha por modelo com chamadas, tokens e custo estimado. Estimativa: a fatura da Anthropic é a que vale."""
    lines, total = [], 0.0
    for model, r in USAGE.items():
        pin, pout, pwrite, pread = PRICES.get(model, PRICES["claude-sonnet-4-6"])
        cost = (r["in"] * pin + r["out"] * pout + r["write"] * pwrite + r["read"] * pread) / 1_000_000
        total += cost
        lines.append(f"  {model}: {r['calls']} chamada(s), entrada {r['in']}, saída {r['out']}, "
                     f"cache gravado {r['write']}, cache lido {r['read']}, ~US$ {cost:.4f}")
    if not lines:
        return ""
    return "Uso da API nesta execução (estimativa):\n" + "\n".join(lines) + f"\n  total ~US$ {total:.4f}"


def process_with_ai(client: anthropic.Anthropic, title: str, desc: str, source: str, videos: list, recent: list | None = None, from_x: bool = False, official: bool = False, photos: list | None = None, feedback: list | None = None, context: dict | None = None, cache: bool = False, third_party: bool = False) -> dict:
    recent = recent or []
    context = context or {}
    fix_note = (
        "\nA versão anterior desta matéria foi barrada na checagem de fatos por trazer itens que não estão na fonte: "
        + "; ".join(feedback) + ". Escreva de novo sem esses itens.\n"
    ) if feedback else ""
    video_field = VIDEO_FIELD if videos else ""
    lineup_field = LINEUP_FIELD if (official and from_x) else ""
    duplicate_field = DUPLICATE_FIELD if recent else ""
    # Parte que quase não muda entre um item e outro: vai no system para o cache de prompt poder reaproveitar
    # (só liga com cache=True, quando a execução tem mais de um item; com um só, gravar o cache custaria mais).
    fixed = f"""Você é o editor do Vascainamente, portal de notícias do Vasco da Gama.
Escreva de forma direta, profissional e apaixonada pelo clube. NUNCA use linguagem de IA.
Regra de pontuação: nunca use travessão (—) nem meia-risca (–), use vírgula, ponto ou dois-pontos.
{fidelity_rules(context)}
{CATEGORY_GUIDE}

Ao receber a notícia, retorne SOMENTE um JSON (sem markdown) com:
- "title": título reescrito: direto, preciso, sem sensacionalismo
- "excerpt": 2-3 frases naturais de resumo
- "body": de 1 a 3 parágrafos curtos, só com o que está no título e no trecho
- "seoTitle": título SEO (máx 60 chars)
- "seoDescription": meta description (máx 155 chars)
- "category": uma das categorias acima, exatamente como escrita
- "importance": número de 1 a 5, o peso da notícia para o torcedor do Vasco hoje. 5: anúncio oficial grande (contratação ou saída de peso, título, troca de técnico, decisão que muda a temporada). 4: resultado de jogo do time principal, lesão séria de titular, negociação avançada de peso. 3: prévia de jogo importante, notícia relevante do elenco ou do clube. 2: bastidores, declarações, base, feminino. 1: curiosidade, adversário, notícia lateral
- "matchEvent": "escalacao" se for o time titular do Vasco CONFIRMADO para o jogo de hoje (escalado, time confirmado; provável escalação não conta), "gol" se for um gol do jogo em andamento, "resultado" se for o placar final de um jogo do time principal, ou null
- "sensitive": true se a notícia trata de acusação, investigação, processo ou condenação criminal de uma pessoa, prisão, violência fora do lance de jogo, racismo ou outra discriminação atribuída a alguém, doping, morte, doença grave ou suicídio de alguém. false em qualquer outro caso{duplicate_field}"""
    # muda a cada execução (vídeos do canal e matérias recentes) e a cada matéria publicada (lista recente)
    changing = f"{video_prompt(videos)}{recent_prompt(recent)}".strip()
    system = [{"type": "text", "text": fixed}]
    if changing:
        system.append({"type": "text", "text": changing})
    if cache:
        for block in system:
            block["cache_control"] = {"type": "ephemeral"}
    extra_fields = f"{lineup_field}{video_field}"
    extras = f"\nCampos extras do JSON, além dos acima:{extra_fields}\n" if extra_fields else ""
    prompt = f"""Notícia a escrever:
Título: {title}
Trecho: {desc}
Fonte: {source}
{(OFFICIAL_NOTE if official else X_NOTE) if from_x else ""}{THIRD_PARTY_NOTE if third_party else ""}{fix_note}{extras}"""
    # photos from the official account carry the lineup or the score: the model reads them
    content = [{"type": "image", "source": {"type": "url", "url": u}} for u in (photos or [])]
    content.append({"type": "text", "text": prompt})
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1200,
        system=system,
        messages=[{"role": "user", "content": content}],
    )
    track_usage("claude-sonnet-4-6", response)
    text = response.content[0].text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    article = json.loads(text)
    if article.get("skip") is True:
        return {"skip": True}
    # safety net in case the model ignores the punctuation rule
    for key in ("title", "excerpt", "body", "seoTitle", "seoDescription"):
        if isinstance(article.get(key), str):
            article[key] = strip_dashes(article[key])
    article["category"] = valid_category(article.get("category"))
    imp = article.get("importance")
    article["importance"] = int(imp) if isinstance(imp, (int, float)) and 1 <= int(imp) <= 5 else None
    article["sensitive"] = article.get("sensitive") is True
    event = article.get("matchEvent")
    article["matchEvent"] = event if event in MATCH_EVENTS else None
    article["lineup"] = clean_lineup(article.get("lineup")) if article["matchEvent"] == "escalacao" and official else None
    # only accept an ID that was actually offered: never trust a made-up one
    valid_ids = {v["id"] for v in videos}
    vid = article.get("videoId")
    article["videoId"] = vid if isinstance(vid, str) and vid in valid_ids else None
    # same-fact check: only a slug that was actually offered counts
    by_slug = {p["slug"]: p for p in recent}
    dup = article.get("duplicateOf")
    article["duplicateOf"] = by_slug.get(dup) if isinstance(dup, str) else None
    # official lineup and goals are news of their own: never folded into the preview of the match
    same = article["duplicateOf"]
    if same and article["matchEvent"] in EVENT_SAME_AS and same.get("matchEvent") not in EVENT_SAME_AS[article["matchEvent"]]:
        article["duplicateOf"] = None
    upd = article.get("update")
    article["update"] = strip_dashes(upd.strip()) if article["duplicateOf"] and isinstance(upd, str) and upd.strip() else None
    article["development"] = bool(article["duplicateOf"]) and article.get("development") is True
    return article

MATCH_EVENTS = {"escalacao", "gol", "resultado"}

CHECKED_FIELDS = ("title", "excerpt", "body", "seoTitle", "seoDescription")


def write_checked(client, item: dict, videos: list, recent: list, context: dict, results_cache: dict, cache: bool = False) -> dict:
    """Escreve a matéria e passa pela checagem de fatos. Uma nova tentativa com a lista de problemas;
    se ainda falhar, devolve {"blocked": [...]} e nada é publicado."""
    source = f"{item['title']}\n{item['desc']}"
    # numbers may come from the image only on the club's official posts (score or lineup art)
    has_image = bool(item.get("official") and item.get("photos"))
    feedback = None
    for attempt in (1, 2):
        article = process_with_ai(
            client, item["title"], item["desc"], item["name"], videos, recent,
            from_x=item["from_x"], official=item.get("official", False), photos=item.get("photos"),
            feedback=feedback, context=context, cache=cache, third_party=item.get("third_party", False),
        )
        if article.get("skip"):
            return article
        # veículo que reconta o ge: fato já publicado nunca vira segunda matéria, no máximo uma atualização
        if item.get("no_development"):
            article["development"] = False
        # a repeated fact publishes nothing new: only the appended update needs checking
        if article["duplicateOf"] and not article["development"]:
            texts = [article.get("update")]
        else:
            texts = [article.get(k) for k in CHECKED_FIELDS] + [article.get("update")]
        now = datetime.now(SP_TZ)
        problems = fact_guard.check(
            texts, source, context, has_image=has_image,
            today=WEEKDAY_NAMES[now.weekday()], today_numbers=(now.day, now.month),
        )
        espn = []
        if article.get("matchEvent") == "resultado":
            if "results" not in results_cache:
                results_cache["results"] = fact_guard.recent_results()
            espn = fact_guard.check_result(texts, results_cache["results"])
        if not problems and not espn:
            return article
        print(f"  CHECAGEM ({attempt}/2): {'; '.join(problems + espn)}")
        feedback = problems + espn
    # blocked only by the ESPN comparison while ESPN still shows the game live: the schedule is catching up
    # with the final whistle, so the item stays out of the cache and is tried again next run
    live = bool(results_cache.get("results")) and results_cache["results"][-1].get("estado") == "in"
    return {"blocked": problems + espn, "retry": not problems and live}

FORMATION = re.compile(r"^\d(?:-\d){2,4}$")


def ask_panorama(client, prompt: str) -> dict:
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": prompt}],
    )
    track_usage("claude-sonnet-4-6", response)
    text = response.content[0].text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def panorama_facts(texts: list, reference: str) -> list:
    """A mesma checagem de fatos das matérias, com as matérias já publicadas como fonte."""
    now = datetime.now(SP_TZ)
    return fact_guard.check(
        texts, reference, fact_guard.load_context(),
        today=WEEKDAY_NAMES[now.weekday()], today_numbers=(now.day, now.month),
    )


def clean_lineup(raw):
    """The official lineup as the site's match page reads it: exactly 11 starters, or nothing at all."""
    if not isinstance(raw, dict):
        return None

    def names(value, limit):
        if not isinstance(value, list):
            return []
        out = []
        for v in value:
            if isinstance(v, str) and v.strip() and len(v.strip()) <= 40:
                out.append(strip_dashes(v.strip()))
        return out[:limit]

    starters = names(raw.get("starters"), 12)
    if len(starters) != 11 or len(set(starters)) != 11:
        return None
    formation = raw.get("formation")
    coach = raw.get("coach")
    return {
        "formation": formation if isinstance(formation, str) and FORMATION.match(formation) else None,
        "starters": starters,
        "bench": names(raw.get("bench"), 26),
        "coach": strip_dashes(coach.strip()) if isinstance(coach, str) and 0 < len(coach.strip()) <= 40 else None,
    }
# an official lineup or a goal only repeats an article of these events (the result keeps the AI's call)
EVENT_SAME_AS = {"escalacao": {"escalacao"}, "gol": {"gol", "resultado"}}

UPDATED_LINE = re.compile(r'^updated:\s*"[^"]*"\s*\n', re.MULTILINE)

def apply_update(post: dict, update: str, source: str, url: str):
    """Appends the new information to the existing article and marks it as updated (no new page)."""
    now = datetime.now(SP_TZ)
    path = post["path"]
    text = path.read_text(encoding="utf-8")
    end = text.find("\n---", 4)
    front, body = text[:end], text[end:]
    front = UPDATED_LINE.sub("", front + "\n").rstrip("\n")
    front += f'\nupdated: "{now.isoformat(timespec="seconds")}"'
    credit = f" ([{source}]({url}))" if url else f" ({source})"
    note = f"\n\n**Atualização em {now.strftime('%d/%m')} às {now.strftime('%H:%M')}:** {update}{credit}\n"
    path.write_text(front + body.rstrip("\n") + note, encoding="utf-8")
    print(f"ATUALIZADA {post['slug']}: {update}")

def publish(article: dict, category: str, source: str, url: str, image_url: str = "", image_credit: str = ""):
    now = datetime.now(SP_TZ)
    video_frontmatter = (
        f'videoId: "{article["videoId"]}"\nvideoSource: "Vasco TV"\n' if article.get("videoId") else ""
    )
    importance_frontmatter = f'importance: {article["importance"]}\n' if article.get("importance") else ""
    if article.get("matchEvent"):
        importance_frontmatter += f'matchEvent: "{article["matchEvent"]}"\n'
    if article.get("lineup"):
        importance_frontmatter += f'lineup: {json.dumps(article["lineup"], ensure_ascii=False, separators=(",", ":"))}\n'
    if article.get("sensitive"):
        importance_frontmatter += "delicada: true\n"  # fora das redes automáticas (scripts/social_post.py)
    slug = f"{now.strftime('%Y-%m-%d')}-{slugify(article['title'])}"
    safe_credit = image_credit.replace('"', "'").replace("\\", "")
    credit_frontmatter = f'imageCredit: "{safe_credit}"\n' if image_url and image_credit else ""
    date = now.isoformat(timespec="seconds")  # e.g. 2026-10-10T00:36:12-03:00

    content = f"""---
title: "{article['title'].replace('"', "'")}"
slug: "{slug}"
date: "{date}"
category: "{category}"
{importance_frontmatter}source: "{source}"
sourceUrl: "{url}"
imageUrl: "{image_url}"
{credit_frontmatter}excerpt: "{article['excerpt'].replace('"', "'")}"
seoTitle: "{article.get('seoTitle', article['title']).replace('"', "'")}"
seoDescription: "{article.get('seoDescription', '').replace('"', "'")}"
{video_frontmatter}---

{article['body']}
"""
    path = Path("content/noticias") / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print(f"OK {article['title']}")
    return slug

def photo_for(item: dict) -> tuple:
    """(foto, crédito) que pode ir ao site. De outros sites, só foto creditada ao Vasco; do X, só a do perfil oficial."""
    if item.get("from_x"):
        return (item["image"], "") if item.get("official") else ("", "")
    return club_photo(item["link"])

def place(article: dict, item: dict) -> tuple:
    """Põe no site a matéria já escrita e conferida: (o que aconteceu, slug)."""
    dup = article["duplicateOf"]
    if dup and not article["development"]:
        if not article["update"]:
            return "repetida", dup["slug"]
        apply_update(dup, article["update"], item["name"], item["link"])
        return "atualizada", dup["slug"]
    # AI category first; keyword rules only as a fallback
    image, credit = photo_for(item)
    slug = publish(article, article["category"] or classify(item["title"], item["desc"]), item["name"], item["link"], image, credit)
    if dup:
        # a development of a published story: its own headline, and the older article points to it
        apply_update(dup, article["update"] or article["title"], "leia a matéria", f"/{slug}")
    return "publicada", slug


def main():
    cache_file = ".news_cache.json"
    cache = load_cache(cache_file)
    published = 0
    skipped = 0
    updated = 0
    blocked = 0
    videos = None  # fetched once, only when there is news to process
    context = fact_guard.load_context()
    results_cache = {}  # ESPN results, fetched once and only for result articles
    queue = sensitive.Queue()  # temas delicados esperam aprovação (scripts/sensitive.py)
    held = 0
    fatal = False

    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("ERRO FATAL: ANTHROPIC_API_KEY ausente ou vazia.")
        sys.exit(1)
    try:
        client = anthropic.Anthropic()
    except anthropic.AnthropicError as e:
        print(f"ERRO FATAL: cliente da Anthropic não inicializou: {e}")
        sys.exit(1)

    # matchday mode (lineup-watch.yml): `--only-x vascodagama` reads only that profile on X, no RSS at all
    only_x = None
    if "--only-x" in sys.argv:
        at = sys.argv.index("--only-x") + 1
        if at >= len(sys.argv):
            print("ERRO: --only-x precisa do nome do perfil, por exemplo --only-x vascodagama")
            sys.exit(2)
        only_x = [sys.argv[at].lower().lstrip("@")]
        print(f"Modo dia de jogo: lendo só @{only_x[0]} no X")

    # every source becomes the same kind of item: RSS news and the beat reporters' posts on X
    items = []
    feeds_seen = []  # (fonte, entradas, entradas do Vasco) de cada feed, para o log de saúde das fontes
    for src in ([] if only_x else RSS_SOURCES):
        try:
            feed = feedparser.parse(src["url"])
            entries = feed.entries[:src.get("limit", 15)]
            matched = 0
            for entry in entries:
                title = entry.get("title", "").strip()
                desc = entry.get("summary", "").strip()
                if not title or not is_vasco(title, desc):
                    continue
                matched += 1
                if src.get("since") and published_before(entry, src["since"]):
                    continue
                # página de vídeo é acervo: volta ao feed com data nova (gol de outubro publicado em dezembro)
                if "/videos/" in entry.get("link", ""):
                    continue
                items.append({
                    "name": src["name"],
                    "title": title,
                    "desc": full_text(entry) if src.get("third_party") else desc,
                    "third_party": src.get("third_party", False),
                    "no_development": src.get("no_development", False),
                    "link": entry.get("link", ""),
                    # a foto só entra depois, em place(), se o crédito na matéria for do Vasco
                    "image": "",
                    "from_x": False,
                })
            feeds_seen.append((src["name"], len(entries), matched))
        except Exception as e:
            feeds_seen.append((src["name"], 0, 0))
            print(f"  ERRO RSS {src['name']}: {e}")
    if not only_x:
        # o robô tem de dizer, no log, quando uma fonte para de trazer notícia: antes isso passava em silêncio
        print("Fontes RSS: " + "; ".join(f"{name} {total} entrada(s), {hits} do Vasco" for name, total, hits in feeds_seen))
        if feeds_seen and all(total == 0 for _, total, _ in feeds_seen):
            print("ALERTA FONTES: nenhum feed RSS devolveu entradas nesta execução")
    # beat reporters cover only Vasco, so their posts skip the title filter: the AI decides what is news
    items.extend(fetch_x_items(only_x))

    # o cache de prompt só compensa quando há mais de um item na execução (gravar custa 25% a mais que ler normal)
    pending = sum(1 for it in items if fingerprint(it["link"] if it["from_x"] else it["title"]) not in cache)
    use_cache = pending >= 2
    triage_mode = triage.mode()
    triaged = {"itens": 0, "pularia": 0, "perigosas": 0, "puladas": 0}
    print(f"{pending} item(ns) novo(s); cache de prompt {'ligado' if use_cache else 'desligado'}; triagem: {triage_mode}")

    for item in items:
        title, desc, link = item["title"], item["desc"], item["link"]
        fp = fingerprint(item["link"] if item["from_x"] else title)
        if fp in cache:
            continue

        try:
            if videos is None:
                videos = fetch_recent_videos()
            # re-read on every item: includes what this same run has just published
            recent = load_recent_posts()
            if sensitive.flagged(item):
                verdict = sensitive.confirm(client, item, queue.titles(), track_usage)
                if verdict != "livre":
                    if verdict == "reter":
                        queue.ask(item)
                        held += 1
                    else:
                        print(f"PULADA (tema delicado que já está nos pedidos): {title[:70]}")
                        skipped += 1
                    cache.add(fp)
                    continue
            decision = None
            if triage_mode != "off" and triage.applies_to(item):
                decision = triage.decide(client, item, recent, track_usage)
                triaged["itens"] += 1
                if decision in triage.SKIP_DECISIONS:
                    triaged["pularia"] += 1
                    if triage_mode == "on":
                        print(f"PULADA (triagem, {decision}): {title[:70]}")
                        triaged["puladas"] += 1
                        skipped += 1
                        cache.add(fp)
                        continue
            article = write_checked(client, item, videos, recent, context, results_cache, cache=use_cache)
            if decision in triage.SKIP_DECISIONS and triage_mode == "shadow":
                # a triagem teria pulado: se a escrita publicou ou atualizou, foi uma notícia perdida
                result = triage.outcome_of_writing(article)
                if result == "escrever":
                    triaged["perigosas"] += 1
                    print(f"TRIAGEM DIVERGIU (perderia notícia): {title[:70]} | triagem={decision}, escrita=publica ou atualiza")
                else:
                    print(f"TRIAGEM CONFERE: {title[:70]} | triagem={decision}, escrita={result}")
            if article.get("blocked"):
                # cached on purpose (retrying every 15 minutes would fail the same way), except while ESPN lags
                print(f"BARRADA (checagem de fatos): {title[:60]}: {'; '.join(article['blocked'])}")
                blocked += 1
                if not article.get("retry"):
                    cache.add(fp)
                continue
            if article.get("skip"):
                print(f"PULADA (post sem notícia): {title[:60]}")
                skipped += 1
                cache.add(fp)
                continue
            repeated = article["duplicateOf"] and not article["development"] and not article["update"]
            if article.get("sensitive") and not repeated:
                # as palavras não pegaram, mas a escrita reconheceu o tema
                queue.ask(item)
                held += 1
                cache.add(fp)
                continue
            status, slug = place(article, item)
            cache.add(fp)
            if status == "publicada":
                published += 1
            elif status == "atualizada":
                updated += 1
            else:
                print(f"PULADA (mesmo fato de {slug}): {title}")
                skipped += 1
        except Exception as e:
            if is_fatal_api_error(e):
                print(f"ERRO FATAL na API da Anthropic (autenticação, chave ou créditos): {e}")
                fatal = True
                break
            print(f"  ERRO: {title[:60]}: {e}")

    if not only_x and not fatal:
        # o site nunca amanhece parado: sem matéria nova do dia, o robô escreve o panorama do dia
        try:
            slug = panorama.run(
                client, datetime.now(SP_TZ), context, ask_panorama, panorama_facts, strip_dashes,
                publish, usage=track_usage, state_file=panorama.STATE_FILE,
            )
            if slug:
                print(f"PANORAMA publicado: {slug}")
                published += 1
        except Exception as e:  # nunca derruba o robô
            print(f"Panorama: ERRO inesperado: {type(e).__name__}: {str(e)[:120]}")

    save_cache(cache_file, cache)
    if triaged["itens"]:
        print(f"\nTriagem ({triage_mode}): {triaged['itens']} item(ns) avaliado(s), {triaged['pularia']} que ela pularia, "
              f"{triaged['perigosas']} divergência(s) perigosa(s) (a escrita publicou ou atualizou), {triaged['puladas']} pulada(s) de fato.")
    summary = usage_summary()
    if summary:
        print("\n" + summary)
    print(f"\n{published} noticia(s) publicada(s), {updated} atualizada(s), {skipped} pulada(s) (mesmo fato ou post sem notícia), {blocked} barrada(s) na checagem de fatos, {held} aguardando aprovação.")
    if fatal and not gh_issues.available():
        sys.exit(1)  # com o vigia ligado (scripts/robot_watch.py) quem avisa é ele: uma vez, não cem e-mails por dia

if __name__ == "__main__":
    main()
