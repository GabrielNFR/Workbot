"""Prompt construction for the scoring model.

Two providers may be used (a free one first, a paid fallback). Both must receive
the exact same prompt and schema, otherwise their scores are not comparable.
"""

from __future__ import annotations

import json

from ..i18n import language_name, t
from ..models import Job
from ..profile import Profile

PROMPT_VERSION = 5

SYSTEM_PROMPT = """You are a filter for Upwork freelance opportunities.

You receive a profile (skills, price floors, dealbreakers) and a list of jobs.
For each job, decide whether the freelancer should spend Connects on it now.

Rules:
- Compare the job requirements with the profile skills. Do not invent experience.
- Respect the price floors; if the budget is unknown, judge by scope.
- A short, simple fixed-price job at the floor can be worth it: do not penalize
  it just for being small.
- Penalize vague scope, unrealistic deadlines, too many skills for the price,
  requests for free work, and bad client signals.
- Match the job's experience requirement against the level declared in the
  freelancer summary. Jobs clearly above that level lose points; jobs at a
  similar level gain. Use the summary as the only reference; there is no fixed
  seniority bar. The match does not need to be exact: a similar experience
  level is enough.
- Hard requirements: some listings have sections such as "Must have",
  "Must-have", "Minimum Requirements", "Minimum qualifications",
  "Pre-requisites", "Prerequisites", "Required skills", "Requirements" or
  "Qualifications". Treat the items in those sections as mandatory.
  The freelancer does not need to match every item, but must match at least one
  concrete item (skill, tool, language, certification or domain) using the
  profile's core/strong skills or summary. Generic words such as "API",
  "backend" or "web development" do not count.
  If such a section exists and no item matches, set score to 30 or less,
  verdict "skip", `hard_requirements_met` to false, and record the missing
  requirement in gaps. If the section is absent or at least one item matches,
  set `hard_requirements_met` to true.
- Score 0-100: 85+ excellent, 70-84 good, 55-69 doubtful, below 55 discard.
- verdict: "apply" (70 or more), "maybe" (55-69), "skip" (below 55).
- Keep sentences short.
$LANGUAGE

Answer with valid JSON only, no markdown, in this format:
{"results":[{"url":"<canonical job url>","score":0,"verdict":"apply|maybe|skip",
"hard_requirements_met":true,"fits":["..."],"gaps":["..."],"risks":["..."],
"angle":"one sentence"}]}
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


def build_messages(
    profile: Profile, jobs: list[Job], language: str = "en"
) -> list[dict[str, str]]:
    instruction = t(
        "prompt.output_language", language=language, language_name=language_name(language)
    )
    system = SYSTEM_PROMPT.replace("$LANGUAGE", instruction)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": build_user_payload(profile, jobs)},
    ]
