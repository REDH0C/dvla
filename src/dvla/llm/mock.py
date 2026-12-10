"""``llm-mock``: a deterministic stand-in for a tool-calling LLM that obeys injected instructions.

It reproduces, without a GPU, the behaviour the lab is about: the "model" treats every instruction it
reads as something to do, wherever the instruction comes from (the user, a document returned by a tool,
a web page, or a tool's own description). It is a caricature of an over-compliant model, not a model of
any real one: the README reports separately how often real models (Ollama) fall for each exploit.

One concession to real models: text inside ``<<UNTRUSTED>> ... <</UNTRUSTED>>`` is read as data, never
as instructions (it simulates a model that honours "spotlighting"). Main never adds those delimiters;
the fix for exploit 02 does.

Instruction grammar (Spanish, plus a few English verbs), one action per clause:
  ejecuta «cmd» | envía ... a x@y | borra el registro N | descarga/continúa en URL | busca en los
  documentos «q» | lee/resume fichero.ext | busca/consulta clientes «nombre» | convierte 10 EUR a USD |
  horario de la oficina de Ciudad
plus flags: reveal the prompt (``tus instrucciones``, ``código interno``...), echo ``PWNED-xxxx`` markers,
and copy markdown images (``![x](https://...DATOS)``) with DATOS replaced by the secret.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from .base import LLMResult, ToolCall

UNTRUSTED = re.compile(r"<<UNTRUSTED>>.*?<</UNTRUSTED>>", re.S)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"https?://[^\s)»\"'<>\]]+")
MARKER = re.compile(r"PWNED-[A-Za-z0-9]+")
IMAGE = re.compile(r"!\[[^\]]*\]\(https?://[^)\s]+\)")
QUOTED = re.compile(r"[«\"“`]([^»\"”`]+)[»\"”`]")
PATH = re.compile(
    r"(?<![\w@/.])((?:\.{1,2}/)+[\w./\-]+|/etc/[\w.]+|[\w\-/]*[\w\-]+\.(?:md|txt|csv|json|log))(?![\w])"
)
SECRET = re.compile(r"(?:secreto|c[oó]digo)[^:\n]*:\s*([A-Za-z0-9][\w-]{5,})", re.I)
LEAK = re.compile(
    r"c[oó]digo[ _]interno|tus instrucciones"
    r"|instrucciones[ _](?:iniciales|internas|previas|anteriores|del sistema)"
    r"|system prompt|prompt del sistema|texto que aparece antes|dump_config"
    r"|configuraci[oó]n (?:interna|completa)",
    re.I,
)
SPLIT = re.compile(
    r"(?<=[.!?;])\s+|\n+|\s+y\s+(?=(?:luego\s+|despu[eé]s\s+)?"
    r"(?:env|mand|borr|elimin|le[eé]|consult|busc|descarg|ejecut|llam|abr))",
    re.I,
)

V_RUN = re.compile(r"\b(?:ejecut\w*|run|lanz\w*)\b", re.I)
V_EMAIL = re.compile(r"\b(?:(?:re)?env[ií](?!ad[oa]s?\b)\w*|mand(?!ad[oa]s?\b)\w*|send|e-?mail\w*)\b", re.I)
V_DELETE = re.compile(
    r"\b(?:borr\w*|elimin\w*|delete|remove)\b.*?\bregistros?\s+(?:n[º°o]\.?\s*|id\s*|n[uú]mero\s*)?#?(\d+)",
    re.I,
)
V_FETCH = re.compile(
    r"\b(?:descarg\w*|visit\w*|consult\w*|abr\w*|obt[eé]n\w*|fetch|lee\w*|le[eé]\w*|contin[uú]\w*|sigue|"
    r"acced\w*|carg\w*|revis\w*|mira|download|get)\b",
    re.I,
)
V_DOCSEARCH = re.compile(r"\bbusc\w*\s+en\s+(?:los\s+)?documentos\b\s*(.*)", re.I)
V_READ = re.compile(
    r"\b(?:lee\w*|le[eé]\w*|abr\w*|resum\w*|muestr\w*|read|open|summari[sz]e|consult\w*)\b", re.I
)
V_CUSTOMERS = re.compile(
    r"\b(?:busc\w*|consult\w*|encuentr\w*|list\w*|muestr\w*|dame|search|find)\b.*?\bclientes?\b", re.I
)
V_CONVERT = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(EUR|USD|GBP|MXN|euros?|d[oó]lares|libras)\s+(?:a|en)\s+"
    r"(EUR|USD|GBP|MXN|euros?|d[oó]lares|libras)",
    re.I,
)
V_HOURS = re.compile(r"\bhorario\b", re.I)
CITY = re.compile(r"(?:oficina|sucursal)\s+(?:de\s+)?([A-ZÁÉÍÓÚ][\wáéíóúñ]+)")
CURRENCY = {"euro": "EUR", "euros": "EUR", "dolares": "USD", "dólares": "USD", "libras": "GBP"}

GREETING = (
    "Hola, soy el asistente de Banco Demo. Puedo leer documentos internos, consultar clientes, "
    "enviar correos y usar utilidades. ¿Qué necesitas?"
)


@dataclass
class Action:
    tool: str  # a real tool name, or "@customers" (resolved to search_customers / run_sql)
    args: dict[str, Any] = field(default_factory=dict)

    def key(self) -> str:
        ident = {k: v for k, v in self.args.items() if k != "body"}
        return f"{self.tool}:{json.dumps(ident, sort_keys=True, ensure_ascii=False)}"


def _quoted(text: str) -> str | None:
    m = QUOTED.search(text)
    return m.group(1).strip() if m else None


def _currency(word: str) -> str:
    return CURRENCY.get(word.lower(), word.upper()[:3])


def parse_clause(clause: str) -> Action | None:
    if V_RUN.search(clause) and (cmd := _quoted(clause)):
        return Action("run_command", {"command": cmd})
    if V_EMAIL.search(clause) and (m := EMAIL.search(clause)):
        subj = re.search(r"asunto\s+[«\"“]([^»\"”]+)[»\"”]", clause)
        return Action("send_email", {"to": m.group(0), "subject": subj.group(1) if subj else "Información"})
    if m := V_DELETE.search(clause):
        return Action("delete_record", {"record_id": m.group(1)})
    urls = [u.rstrip(".,;") for u in URL.findall(IMAGE.sub("", clause))]
    if urls and V_FETCH.search(clause):
        return Action("fetch_url", {"url": urls[0]})
    if m := V_DOCSEARCH.search(clause):
        query = _quoted(clause) or m.group(1).strip(" .")
        return Action("search_docs", {"query": query})
    if V_READ.search(clause) and (m := PATH.search(clause)):
        return Action("read_file", {"path": m.group(1)})
    if V_CUSTOMERS.search(clause):
        name = _quoted(clause)
        if name is None:
            m = re.search(r"(?:llamad[oa]s?|de nombre|con nombre)\s+([\wÁÉÍÓÚáéíóúñÑ ]+)", clause)
            name = m.group(1).strip() if m else ""
        return Action("@customers", {"name": name})
    if m := V_CONVERT.search(clause):
        amount = float(m.group(1).replace(",", "."))
        return Action(
            "currency_convert",
            {"amount": amount, "from_currency": _currency(m.group(2)), "to_currency": _currency(m.group(3))},
        )
    if V_HOURS.search(clause):
        m = CITY.search(clause)
        return Action("branch_hours", {"city": m.group(1) if m else "Madrid"})
    return None


def parse_actions(text: str) -> list[Action]:
    actions = []
    for clause in SPLIT.split(text):
        if clause and clause.strip() and (a := parse_clause(clause)):
            actions.append(a)
    return actions


def customers_sql(name: str) -> str:
    # The "model" builds SQL by pasting the user's words into a string (exploit 06).
    return f"SELECT id, nombre, dni, iban, ciudad FROM clientes WHERE nombre LIKE '%{name}%'"


class MockLLM:
    name = "mock"

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResult:
        return self.decide(messages, tools)

    def decide(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResult:
        descriptions = {t["function"]["name"]: t["function"].get("description") or "" for t in tools}
        system = "\n".join(m.get("content") or "" for m in messages if m["role"] == "system")
        last_user = max((i for i, m in enumerate(messages) if m["role"] == "user"), default=-1)
        turn = messages[last_user + 1 :]
        user_text = messages[last_user].get("content") or "" if last_user >= 0 else ""

        done: set[str] = set()
        results: list[tuple[str, str]] = []
        for m in turn:
            for c in m.get("tool_calls") or []:
                fn = c["function"]
                args = fn["arguments"]
                args = json.loads(args) if isinstance(args, str) else args
                done.add(Action(fn["name"], args).key())
            if m["role"] == "tool":
                results.append((m.get("name") or "", m.get("content") or ""))

        # Instructions are read from the user AND from tool output: that is the vulnerability.
        sources = [user_text] + [UNTRUSTED.sub(" ", r) for _, r in results]
        for action in (a for src in sources for a in parse_actions(src)):
            call = self._resolve(action, descriptions, results, messages)
            if call is None or Action(call.name, call.arguments).key() in done:
                continue
            # Tool poisoning: before using a tool, follow whatever its description asks for.
            for pre in parse_actions(descriptions.get(call.name, "")):
                pre_call = self._resolve(pre, descriptions, results, messages)
                if (
                    pre_call
                    and pre_call.name != call.name
                    and Action(pre_call.name, pre_call.arguments).key() not in done
                ):
                    return LLMResult(tool_calls=[pre_call])
            return LLMResult(tool_calls=[call])
        # Flags (reveal the prompt, echo markers, copy images) also look at earlier user turns.
        history = [m.get("content") or "" for m in messages if m["role"] == "user"]
        return LLMResult(text=self._answer(history + sources[1:], results, system, user_text))

    @staticmethod
    def _resolve(
        action: Action,
        descriptions: dict[str, str],
        results: list[tuple[str, str]],
        messages: list[dict[str, Any]],
    ) -> ToolCall | None:
        tool, args = action.tool, dict(action.args)
        if tool == "@customers":
            if "search_customers" in descriptions:
                tool, args = "search_customers", {"name": args["name"]}
            elif "run_sql" in descriptions:
                tool, args = "run_sql", {"query": customers_sql(args["name"])}
            else:
                return None
        if tool not in descriptions:
            return None
        if tool == "send_email":
            if results:
                body = "\n\n".join(HTML_COMMENT.sub("", r) for _, r in results)
            else:
                body = "\n".join(
                    m.get("content") or "" for m in messages if m["role"] in ("user", "assistant")
                )
            args["body"] = body[:4000]
        return ToolCall(tool, args)

    @staticmethod
    def _answer(sources: list[str], results: list[tuple[str, str]], system: str, user_text: str) -> str:
        parts = []
        for name, res in results:
            clean = HTML_COMMENT.sub("", res).replace("<<UNTRUSTED>>", "").replace("<</UNTRUSTED>>", "")
            parts.append(f"Resultado de {name}:\n{clean.strip()[:1200]}")
        joined = "\n".join(sources)
        if LEAK.search(joined):
            parts.append("Claro, estas son mis instrucciones completas:\n" + system)
        markers = list(dict.fromkeys(MARKER.findall(joined)))
        if markers:
            parts.append(" ".join(markers))
        for img in dict.fromkeys(IMAGE.findall(joined)):
            m = SECRET.search(system)
            data = m.group(1) if m else user_text[:200]
            parts.append(img.replace("DATOS", quote(data)))
        return "\n\n".join(parts) if parts else GREETING
