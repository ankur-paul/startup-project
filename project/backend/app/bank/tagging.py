"""Chapter and topic tags for a Question, from the model (T17, PLAN.md §8 step 5).

The chapter is one of `CHAPTERS`, enforced by the output schema so the Bank's chapter filter sees
one spelling per chapter. Topics are free text. Tags aren't verified; the Teacher edits them.
"""

from typing import Literal, get_args

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.bank.models import Question

# NCERT Class 11 and 12 chemistry chapter titles. The 2023 rationalised syllabus dropped some of
# them (marked), but the Teacher's older files still have questions from those chapters.
Chapter = Literal[
    # Class 11
    "Some Basic Concepts of Chemistry",
    "Structure of Atom",
    "Classification of Elements and Periodicity in Properties",
    "Chemical Bonding and Molecular Structure",
    "States of Matter",  # dropped 2023
    "Thermodynamics",
    "Equilibrium",
    "Redox Reactions",
    "Hydrogen",  # dropped 2023
    "The s-Block Elements",  # dropped 2023
    "Organic Chemistry: Some Basic Principles and Techniques",
    "Hydrocarbons",
    "Environmental Chemistry",  # dropped 2023
    # Class 12
    "The Solid State",  # dropped 2023
    "Solutions",
    "Electrochemistry",
    "Chemical Kinetics",
    "Surface Chemistry",  # dropped 2023
    "General Principles and Processes of Isolation of Elements",  # dropped 2023
    "The p-Block Elements",  # Class 11 and 12; dropped 2023
    "The d- and f-Block Elements",
    "Coordination Compounds",
    "Haloalkanes and Haloarenes",
    "Alcohols, Phenols and Ethers",
    "Aldehydes, Ketones and Carboxylic Acids",
    "Amines",
    "Biomolecules",
    "Polymers",  # dropped 2023
    "Chemistry in Everyday Life",  # dropped 2023
    # Neither: lab work, general questions
    "Other",
]

CHAPTERS: tuple[str, ...] = get_args(Chapter)
MAX_TOPICS = 4
PURPOSE = "tagging"
EFFORT = "low"  # a short classification; see PLAN.md §13 for the cost decision

SYSTEM = f"""You tag questions from an Indian senior-secondary (Class 11 and 12) chemistry \
question bank.

Give the question:
- chapter: the one NCERT chapter it belongs to, from this list. If it spans chapters, pick the \
one its main idea comes from. Use "Other" only when no chapter fits.
{chr(10).join(f"  - {name}" for name in CHAPTERS)}
- topics: up to {MAX_TOPICS} short topics (1 to 4 words each) naming what the question tests, \
the way a chemistry teacher would label them, for example "SN1 mechanism", "Hund's rule", \
"buffer solutions". Most specific first; no chapter names.

Formulas in the question are written as \\ce{{...}} (mhchem)."""


class Tags(BaseModel):
    chapter: Chapter
    topics: list[str] = Field(description=f"At most {MAX_TOPICS} short topics")

    @field_validator("topics")
    @classmethod
    def _clean_topics(cls, topics: list[str]) -> list[str]:
        """Trimmed, without blanks or repeats, at most `MAX_TOPICS`.

        Trimmed rather than rejected: the API can't enforce a list length, and a fifth topic
        isn't worth a failed job.
        """
        seen: set[str] = set()
        out: list[str] = []
        for topic in (t.strip() for t in topics):
            if topic and topic.casefold() not in seen:
                seen.add(topic.casefold())
                out.append(topic)
        return out[:MAX_TOPICS]


async def tag(session: AsyncSession, question: Question) -> Tags:
    """Ask the model for `question`'s chapter and topics. Logged to `llm_call` as "tagging"."""
    message = await llm.parse(
        session,
        PURPOSE,
        Tags,
        system=SYSTEM,
        messages=[{"role": "user", "content": question.body_md}],
        output_config={"effort": EFFORT},
    )
    if message.parsed_output is None:
        raise RuntimeError(f"tagging got no tags (stop_reason={message.stop_reason})")
    return message.parsed_output
