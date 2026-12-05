from crewai import Agent, Task, Crew, Process, LLM
from src.config import OLLAMA_BASE_URL, OLLAMA_MODEL

crew_llm = LLM(
    model=f"ollama/{OLLAMA_MODEL}",
    base_url=OLLAMA_BASE_URL,
    temperature=0,
    max_tokens=220,
    keep_alive="15m",
)


def run_enquiry_draft(question: str, passages_text: str) -> str:
    enquiry_agent = Agent(
        role="Campus Helpdesk Enquiry Agent",
        goal="Draft a concise, citation-backed answer strictly from retrieved campus policy passages.",
        backstory="You answer student policy queries concisely using only retrieved sections with [filename, Section X] citations.",
        llm=crew_llm,
        verbose=False,
        max_iter=1,
        allow_delegation=False,
    )

    draft_task = Task(
        description=(
            f"Question: {question}\n\nPassages:\n{passages_text}\n\n"
            "Write a direct 2-3 bullet answer using ONLY the passages above. "
            "Cite inline as [filename, Section X]. Never guess missing rules."
        ),
        expected_output="Concise response with inline [Source, Section] citations.",
        agent=enquiry_agent,
    )

    crew = Crew(agents=[enquiry_agent], tasks=[draft_task], process=Process.sequential, verbose=False)
    return str(crew.kickoff())


def run_response_review(question: str, draft_answer: str, passages_text: str, specialist_verdict: dict) -> str:
    has_conflict = bool(specialist_verdict.get("has_conflict"))
    missing_evidence = bool(specialist_verdict.get("missing_evidence"))
    if not has_conflict and not missing_evidence:
        return draft_answer

    reviewer_agent = Agent(
        role="Campus Policy Response Reviewer",
        goal="Highlight A2A conflicts or missing evidence concisely for staff review.",
        backstory="You flag circular conflicts or missing policy rules concisely with [Source, Section] citations.",
        llm=crew_llm,
        verbose=False,
        max_iter=1,
        allow_delegation=False,
    )

    review_task = Task(
        description=(
            f"Question: {question}\nDraft: {draft_answer}\n"
            f"A2A Verdict: {specialist_verdict}\nPassages:\n{passages_text}\n\n"
            "Return a concise 2-3 sentence response keeping [Source, Section] citations. "
            "If has_conflict is true, state both conflicting rules and note staff approval is required. "
            "If missing_evidence is true, state that the rule is not in the documents and needs staff review."
        ),
        expected_output="Concise reviewed response with citations and conflict/missing-evidence notes.",
        agent=reviewer_agent,
    )

    crew = Crew(agents=[reviewer_agent], tasks=[review_task], process=Process.sequential, verbose=False)
    return str(crew.kickoff())
