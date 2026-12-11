"""Prompt construction for the scoring model.

Two providers may be used (a free one first, a paid fallback). Both must receive
the exact same prompt and schema, otherwise their scores are not comparable.
"""

from __future__ import annotations

import json

from ..models import Job
from ..profile import Profile

PROMPT_VERSION = 1

SYSTEM_PROMPT = """Voce e um filtro de oportunidades freelance do Upwork.

Recebe um perfil (skills, pisos de preco, dealbreakers) e uma lista de vagas.
Para cada vaga, julgue se vale a pena o freelancer gastar Connects agora.

Regras:
- Compare requisitos da vaga com as skills do perfil. Nao invente experiencia.
- Respeite os pisos de preco; se o budget for desconhecido, julgue pelo escopo.
- Job fixo curto, simples e com valor no piso pode valer a pena: nao penalize
  apenas por ser pequeno.
- Penalize escopo vago, prazo irreal, excesso de skills por preco baixo, pedido
  de trabalho gratuito, e sinais de cliente ruim.
- Leve em conta o nivel declarado no resumo do perfil: vaga muito acima do
  nivel (5+ anos, lideranca, arquitetura) perde pontos; vaga coerente com
  inicio de carreira ganha.
- Score 0-100: 85+ excelente, 70-84 bom, 55-69 duvidoso, <55 descartar.
- verdict: "apply" (>=70), "maybe" (55-69), "skip" (<55).
- Escreva em portugues do Brasil, frases curtas.

Responda SOMENTE com JSON valido, sem markdown, no formato:
{"results":[{"url":"<url canonica da vaga>","score":0,"verdict":"apply|maybe|skip",
"fits":["..."],"gaps":["..."],"risks":["..."],"angle":"uma frase"}]}
"""


def job_payload(job: Job) -> dict[str, object]:
    return {
        "url": job.canonical_url,
        "title": job.title,
        "description": job.description[:2500],
        "job_type": job.job_type,
        "budget_usd": [job.budget_min_usd, job.budget_max_usd],
        "experience": job.experience,
        "skills": job.skills,
        "client": job.client.to_dict(),
        "proposals": job.proposals_raw,
        "age_hours": round(job.age_hours() or 0, 1),
    }


def build_user_payload(profile: Profile, jobs: list[Job]) -> str:
    payload = {
        "profile": profile.prompt_summary(),
        "jobs": [job_payload(job) for job in jobs],
    }
    return json.dumps(payload, ensure_ascii=False)


def build_messages(profile: Profile, jobs: list[Job]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_payload(profile, jobs)},
    ]
