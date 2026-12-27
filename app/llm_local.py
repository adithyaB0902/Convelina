"""Optional: words an answer with a language model running on this computer (Ollama). Nothing is sent elsewhere.

Set OLLAMA_MODEL (for example qwen2.5:3b) to switch it on. An answer that cites no retrieved section, or that
contains a number the sections do not, is thrown away and only the sections are shown."""
import json, os, re, urllib.request

MODEL = os.getenv("OLLAMA_MODEL", "")
URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"

SYSTEM = ("You explain Indian law to an ordinary person. Use only the numbered sections given. "
          "Answer in at most five short sentences of plain English. After each sentence put the id of the section "
          "it comes from in square brackets, such as [ID]. If the sections do not answer the question, reply exactly: NOT FOUND.")

def grounded(answer, sections):
    ids = {s["id"] for s in sections}
    cited = set(re.findall(r"\[([A-Za-z0-9_-]+)\]", answer))
    if not cited or not cited <= ids: return False
    known = " ".join(f"{s['act']} {s['title']} {s['section']} {s['text']}" for s in sections)
    plain = re.sub(r"\[[^\]]*\]", " ", answer)
    return set(re.findall(r"\d+", plain)) <= set(re.findall(r"\d+", known))

def answer(question, sections):
    """The model's wording, or None when it is off, unreachable or not supported by the sections."""
    if not MODEL: return None
    context = "\n\n".join(f"[{s['id']}] {s['act']}, section {s['section']}: {s['title']}\n{s['text'][:2500]}" for s in sections)
    data = {"model": MODEL, "stream": False, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": f"Sections:\n{context}\n\nQuestion: {question}"}]}
    try:
        req = urllib.request.Request(URL, json.dumps(data).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            text = json.load(r)["message"]["content"].strip()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return text if grounded(text, sections) else None
