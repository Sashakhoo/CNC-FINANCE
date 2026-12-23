"""
"Course details" printed on invoices and receipts (main company only).

Each entry: words that must all appear in the course line, the intro
sentence, and the numbered topics. A course with no entry here simply
prints without the section. Never borrow another course's topics.
"""
import re

ONE_TO_ONE = r"1\s*-?\s*(?:to|on)\s*-?\s*1"

PRIVATE = rf"{ONE_TO_ONE}|\bprivate\b"


def _course(name: str, match: tuple, intro: str, *topics: str, exclude: str = None) -> dict:
    """Topics without a description, worded as in the Codencode Academy brochure.
    Lesson counts, hours and prices are left out: they differ between classes."""
    return {"name": name, "match": match, "exclude": exclude, "intro": intro, "topics": [(t, "") for t in topics]}


# For the same name, the first match wins, so private versions come first.
OUTLINES = [
    {
        "name": "AIGC",
        "match": (r"\bAIGC\b", ONE_TO_ONE),
        "intro": "1-to-1 teaching tailored to your needs, guiding you from zero through the full AI "
                 "video production process:",
        "topics": [
            ("AI Ideas & Content Planning",
             "Learn to use AI to find ideas and plan short-video themes, hooks and content direction"),
            ("AI Script & Storyboard",
             "Quickly turn one idea into a full script, storyboard and shot visuals"),
            ("AI Character Creation",
             "Create your own AI character, brand persona or virtual character, and learn to keep it consistent"),
            ("AI Video Generation",
             "Learn text-to-video, image-to-video, and generating character motion, scenes and camera shots"),
            ("AI Video Editing",
             "Add AI voiceover, subtitles, music, sound effects and transitions to finish a complete short video"),
        ],
    },
    _course("Python", (r"\bpython\b",), "Beginner-friendly programming from the ground up:",
            "Variables, data types and operators", "Conditions and loops", "Lists, dictionaries and functions",
            "Debugging", "A practical Python project",
            exclude=r"advanced|intermediate|projects|(?:with|using|in) python"),
    _course("Machine Learning", (r"machine learning", PRIVATE), "Learn through practical Python exercises:",
            "Machine Learning fundamentals", "Data preparation", "Prediction and classification",
            "A hands-on Machine Learning project"),
    _course("Machine Learning", (r"machine learning",), "An introduction to how machines learn:",
            "Introduction to AI", "Simple datasets", "Basic prediction and classification"),
    _course("Cybersecurity", (r"cyber\s*security", PRIVATE), "Private training covering:",
            "Cybersecurity fundamentals", "Digital safety", "Online threats", "Defensive security concepts"),
    _course("Cybersecurity", (r"cyber\s*security",), "Staying safe online and understanding how attacks work:",
            "Online threats", "Safe practices", "Password security"),
    _course("Vibe Coding", (r"vibe coding",), "Turn ideas into a working application prototype with AI:",
            "Transform ideas into requirements", "Build websites with AI-assisted development",
            "Create interactive applications, forms and dashboards", "Understand API integrations", "Debug and test"),
    _course("Generative AI", (r"generative ai",), "Create marketing and content assets with AI:",
            "Write effective AI prompts", "Generate marketing posters", "Develop social media content",
            "Create video scripts", "Plan digital marketing content"),
    _course("Workplace", (r"\bai\b.*\bworkplace\b",), "Practical AI for everyday work:",
            "Productivity", "Documentation", "Communication", "Daily workflows"),
    _course("Marketing", (r"\bai for marketing\b",), "Practical AI for marketing work:",
            "Content creation", "Campaign planning", "Marketing productivity"),
    _course("Video", (r"\bai for video\b",), "Practical AI for making videos:",
            "Scripting", "Storyboarding", "Video production"),
    _course("HR", (r"\bai for (?:human resources?|hr)\b",), "Practical AI for HR teams:",
            "Recruitment support", "Onboarding", "HR administration"),
    _course("C-Suites", (r"\bai for c-?\s?suites?\b",), "Practical AI for business leaders:",
            "Strategy", "Leadership", "Governance", "Business transformation"),
    _course("Automation", (r"\bai for automation\b",), "Practical AI for business processes:",
            "Workflow mapping", "Automation design", "Process improvement"),
]


def find(lines: list) -> list:
    """The outlines for an invoice's course lines, each course once."""
    out = {}
    for text in lines:
        for o in OUTLINES:
            if all(re.search(p, text or "", re.I) for p in o["match"]) \
                    and not (o.get("exclude") and re.search(o["exclude"], text, re.I)):
                out.setdefault(o["name"], o)
    return list(out.values())


def split_format(text: str) -> tuple:
    """"AIGC 1-to-1 private class" -> ("AIGC", "1-to-1 private class").
    Also drops the "— course fee" / "— course registration" tail."""
    name = re.sub(r"\s*[—–-]\s*course (?:fee|registration)\b.*$", "", (text or "").strip(), flags=re.I)
    m = re.search(rf"\s*[—–(,-]*\s*({ONE_TO_ONE}\b[^)]*)\)?\s*$", name, re.I)
    if m and m.start() > 0:
        return name[:m.start()].strip(), m.group(1).strip()
    return name, ""
