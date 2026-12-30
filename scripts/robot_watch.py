"""Vigia do robô de notícias: um aviso claro quando ele para, e outro quando volta.

Entre 29/11 e 22/12/2026 o robô falhou umas 100 vezes por dia, por falta de crédito, e os e-mails de falha,
dezenas por dia, se perderam na aba Fóruns do Gmail. Por isso a falta de crédito não deixa mais a execução vermelha
(fetch-news.py escreve "ERRO FATAL" no registro e termina bem): quem avisa é este vigia, uma vez só.
Roda depois de cada execução do robô e também por horário (para o caso de o robô nem ser chamado):
  - API da Anthropic recusada (crédito ou chave), 3 execuções seguidas com erro ou nenhuma em 3 horas: abre o aviso "robô parado", com o motivo;
  - crédito ou acesso do X recusado: abre o aviso do X (o site continua com as outras fontes);
  - nenhuma matéria nova em 36 horas: abre o aviso "site sem notícia";
  - resolvido: comenta e fecha sozinho.
Nunca há dois avisos iguais abertos. Testes: python3 -m unittest scripts/test_robot_watch.py
"""

import os
import re
import sys
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

import gh_issues

WORKFLOW = "fetch-news.yml"
LABEL = "robo-parado"
FAILS_IN_A_ROW = 3
MAX_SILENCE = timedelta(hours=3)
MAX_NO_NEWS = timedelta(hours=36)

STOPPED = "O robô de notícias parou"
X_OUT = "O robô não está conseguindo ler o X"
NO_NEWS = "O site está sem notícia nova"

ANTHROPIC_BILLING = "https://platform.claude.com/settings/billing"
X_CONSOLE = "https://console.x.com"


def reason_of(log: str) -> str:
    """O motivo da falha, em português, a partir do log da execução."""
    low = log.lower()
    if "credit balance" in low:
        return f"Acabou o crédito da Anthropic, que escreve as matérias. Recarregue em {ANTHROPIC_BILLING} e o robô volta sozinho em até 15 minutos."
    if "erro fatal na api da anthropic" in low or "authentication_error" in low:
        return "A chave da Anthropic foi recusada. Gere uma chave nova e atualize o segredo ANTHROPIC_API_KEY no GitHub."
    if "x_auth_error" in low or "a api do x recusou o token" in low:
        return f"O X recusou o acesso. Gere um Bearer Token novo em {X_CONSOLE} e atualize o segredo X_BEARER_TOKEN no GitHub."
    if "não foi possível enviar depois" in low or "conflito que o robô não resolve" in low:
        return "As matérias foram escritas, mas não entraram no GitHub. Precisa de ajuste no projeto."
    return "Não consegui identificar o motivo da falha. O registro da execução mostra o erro."


def x_problem(log: str) -> str | None:
    if re.search(r"ERRO X: 402", log):
        return f"Acabou o crédito do X. Recarregue em {X_CONSOLE}. Enquanto isso, o site continua com as outras fontes, sem os setoristas."
    if re.search(r"ERRO X: 40[13]", log):
        return f"O X recusou o acesso. Gere um Bearer Token novo em {X_CONSOLE} e atualize o segredo X_BEARER_TOKEN no GitHub."
    return None


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def diagnose(runs: list, last_news: datetime | None, now: datetime, log_of) -> dict:
    """{título do aviso: texto}. `runs`: execuções concluídas, da mais nova para a mais antiga; `log_of(run)` devolve o log."""
    problems = {}
    if not runs or now - parse_time(runs[0]["created_at"]) > MAX_SILENCE:
        when = "nunca rodou" if not runs else f"não roda há {int((now - parse_time(runs[0]['created_at'])).total_seconds() // 3600)} horas"
        problems[STOPPED] = f"O robô {when}. Confira se o disparo a cada 15 minutos está ligado em https://cron-job.org (o token do GitHub usado lá pode ter vencido)."
        return problems
    log = log_of(runs[0])
    if "erro fatal" in log.lower():
        problems[STOPPED] = f"{reason_of(log)}\n\nRegistro: {runs[0]['html_url']}"
        return problems
    latest = runs[:FAILS_IN_A_ROW]
    if len(latest) == FAILS_IN_A_ROW and all(r["conclusion"] in ("failure", "timed_out", "startup_failure") for r in latest):
        problems[STOPPED] = f"{reason_of(log)}\n\nRegistro: {runs[0]['html_url']}"
        return problems  # sem robô, os outros avisos seriam repetição
    if runs[0]["conclusion"] == "success":
        x = x_problem(log)
        if x:
            problems[X_OUT] = f"{x}\n\nRegistro: {runs[0]['html_url']}"
    if last_news and now - last_news > MAX_NO_NEWS:
        hours = int((now - last_news).total_seconds() // 3600)
        problems[NO_NEWS] = f"A última matéria saiu há {hours} horas, mas o robô está rodando. Pode ser falta de notícia ou uma fonte fora do ar.\n\nRegistro: {runs[0]['html_url']}"
    return problems


def proven(log: str) -> bool:
    """A Anthropic respondeu nesta execução. Sem notícia nova o robô nem chama a API, e isso não prova que voltou."""
    return "erro fatal" not in log.lower() and "Uso da API" in log


def sync(problems: dict, opened: list, back: bool) -> tuple:
    """(avisos a abrir, avisos a fechar). `back`: a última execução provou que o robô voltou a escrever."""
    titles = {i["title"] for i in opened}
    done = [i for i in opened if i["title"] not in problems and (i["title"] != STOPPED or back)]
    return [t for t in problems if t not in titles], done


def log_of(run: dict) -> str:
    try:
        jobs = gh_issues.call("GET", f"/actions/runs/{run['id']}/jobs")["jobs"]
        return gh_issues.call("GET", f"/actions/jobs/{jobs[0]['id']}/logs", raw=True) if jobs else ""
    except (urllib.error.URLError, KeyError, IndexError) as e:
        print(f"AVISO: log indisponível ({type(e).__name__})")
        return ""


def last_news(folder: Path = Path("content/noticias")) -> datetime | None:
    """A data da matéria mais nova."""
    dates = []
    for path in sorted(folder.glob("*.md"))[-30:]:  # o nome começa com a data
        m = re.search(r'^date:\s*"([^"]+)"', path.read_text(encoding="utf-8"), re.M)
        if m and "T" in m.group(1):
            dates.append(parse_time(m.group(1)))
    return max(dates, default=None)


def recent_runs(now: datetime, robot_just_ran: bool, fetch=None, wait=time.sleep) -> list | None:
    """Execuções concluídas, da mais nova para a mais antiga. A API do GitHub às vezes devolve uma lista velha
    (em 30/12/2026 ela escondeu 22 horas de execuções e o vigia acusou parada que não houve): lista velha é
    lida de novo, e se o vigia foi chamado pelo fim do próprio robô, ela não vale como prova de parada."""
    fetch = fetch or (lambda: gh_issues.call("GET", f"/actions/workflows/{WORKFLOW}/runs?per_page=30")["workflow_runs"])
    for attempt in range(3):
        runs = [r for r in fetch() if r.get("status") == "completed" and r["conclusion"] not in ("cancelled", "skipped")]
        if runs and now - parse_time(runs[0]["created_at"]) <= MAX_SILENCE:
            return runs
        if attempt < 2:
            wait(20)
    return None if robot_just_ran else runs


def main() -> int:
    if not gh_issues.available():
        print("Sem GITHUB_TOKEN: nada a fazer")
        return 1
    runs = recent_runs(datetime.now(timezone.utc), os.environ.get("GITHUB_EVENT_NAME") == "workflow_run")
    if runs is None:
        print("Lista de execuções desatualizada: nada a concluir nesta rodada")
        return 0
    log = log_of(runs[0]) if runs else ""  # só o registro da mais nova é usado
    problems = diagnose(runs, last_news(), datetime.now(timezone.utc), lambda run: log)
    back = bool(runs) and runs[0]["conclusion"] == "success" and proven(log)
    to_open, to_close = sync(problems, gh_issues.open_issues(LABEL), back)
    for title in to_open:
        issue = gh_issues.create(title, problems[title] + "\n\nEste aviso fecha sozinho quando o problema acabar.", LABEL)
        print(f"AVISO ABERTO: {title} {issue['html_url']}")
    for issue in to_close:
        gh_issues.comment(issue["number"], "Resolvido: voltou ao normal.")
        gh_issues.close(issue["number"])
        print(f"RESOLVIDO: {issue['title']}")
    if not to_open and not to_close:
        print("Tudo certo." if not problems else "Avisos já abertos: " + "; ".join(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
