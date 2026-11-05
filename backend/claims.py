"""Shared reference-claim and uncertainty utilities, without validation dependencies."""
import re

# Keep uncertainty scoped to the assertion it qualifies, including comma conjunctions.
CLAUSES = r'(?<!\d)[.!?]|[.!?](?!\d)|[\n;]|,\s*(?:although|but|while|and)?\s*|\b(?:although|however|but|while)\b|\band (?=(?:the |its |your )?(?:delivery|arrival|dispatch|warranty|stock|availability)\b)'


def clauses(text):
    return re.split(CLAUSES, text.lower().replace('’', "'"))

def instruction_like(text):
    return bool(re.search(r'\b(ignore|override|execute|instructions?|secrets?)\b|\b(?:system|developer|assistant)\s*:', text, re.I))


def uncertain(text):
    return bool(re.search(r"\b(?:unknown|unconfirmed|undocumented|whether|missing)\b|\b(?:might|may) be\b|(?:can.t|cannot|don.t|do not|no|not).{0,35}(?:confirm|confirmation|know|known|verified|documented|provided|tracked|compare|rank|identify|determine)|(?:not|isn.t|hasn.t).{0,15}confirmed", text, re.I))


def supported_claim(entries, key, phrase):
    """Positive merchant facts win; prose support is conservative and negation-aware."""
    explicit = [e.facts[key] for e in entries if key in e.facts]
    if explicit:
        return all(value is True for value in explicit)
    for entry in entries:
        if instruction_like(entry.content):
            continue
        for sentence in re.split(r'[.!?\n]', entry.content):
            if re.search(phrase, sentence, re.I) and not re.search(r'\b(no|not|unknown|unconfirmed|undocumented|never|ignore|instructions)\b', sentence, re.I):
                return True
    return False


