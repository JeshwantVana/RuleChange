import html
import re
from typing import List, Optional, Tuple
from html.parser import HTMLParser


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def remove_html(html_text: str) -> str:
    without_scripts = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html_text)
    parser = _TextExtractor()
    parser.feed(without_scripts)
    parser.close()
    text = html.unescape("".join(parser.parts))
    text = text.replace("&nbsp;", " ")
    text = re.sub(r"<[^>]+>", "", text)
    return text


def clean_regulation_text(raw_text: str) -> str:
    text = remove_html(raw_text)

    text = re.sub(r"\[\[Page\s+[0-9]+\]\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^[ \t]*[-_=]{5,}[ \t]*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"(?i)[A-Z0-9._%+-]+(?:@|\s*\[?at\]?\s*)[A-Z0-9.-]+(?:\.|\[?dot\]?)[A-Z]{2,}", "", text)
    text = re.sub(r"(?i)(?:\[email[^\]]*\]|\be-?mail protection required\b)", "", text)

    text = text.replace("``", '"').replace("''", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")

    raw_lines = [line.strip() for line in text.splitlines()]
    cleaned = []

    heading_pattern = r"^(?:SUMMARY|DATES|SUPPLEMENTARY INFORMATION|AMENDMENTS?|COSTS?(?: AND SAVINGS)?|FOR THE REASONS STATED IN THE PREAMBLE|PART [0-9]|TABLE OF CONTENTS|CONTACT(?:S)?|SIGNATURE)$|^[A-Z][A-Z0-9 ,&()/.-]{3,}:?$"
    numbered_pattern = r"^(?:\(?[ivxlcdm]+\)?|\(?[0-9]+\)?|[A-Z]\.)\s"

    for line in raw_lines:
        if not line:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
            continue

        is_heading = bool(re.match(heading_pattern, line)) or bool(re.match(r"^Sec(?:tion)?\.?(?:\s|$)", line, re.I))
        is_numbered = bool(re.match(numbered_pattern, line, re.I))

        if not cleaned:
            cleaned.append(line)
        elif cleaned[-1] == "":
            cleaned.append(line)
        elif is_heading or is_numbered:
            cleaned.append(line)
        else:
            previous = cleaned[-1]
            previous_is_heading = bool(re.match(heading_pattern, previous)) or bool(re.match(r"^Sec(?:tion)?\.?(?:\s|$)", previous, re.I))
            if re.search(r"[.!?;:]$", previous) or previous_is_heading:
                cleaned.append(line)
            else:
                cleaned[-1] = previous + " " + line

    text = "\n".join(cleaned)

    footnote_start = re.search(r"(?im)^\s*(footnotes?|list of subjects|paperwork reduction act)\s*$", text)
    footnotes = []
    if footnote_start:
        footnote_text = text[footnote_start.start():].strip()
        text = text[:footnote_start.start()].strip()
        if footnote_text:
            footnotes = [footnote_text]

    if footnotes:
        text += "\n\nFOOTNOTES\n" + "\n".join(footnotes)

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(?m)(^SUMMARY|^DATES|^AMENDMENTS?|^COSTS?(?: AND SAVINGS)?|^For the reasons stated in the preamble)\n\n", r"\1\n", text)
    return text.strip()


def split_rule_sections(text: str) -> list[tuple[str, str]]:
    headings = re.finditer(
        r"(?im)^([A-Z][A-Z0-9 /&(),.'-]{2,}|SUPPLEMENTARY INFORMATION|SUMMARY|DATES|AMENDMENTS?|COSTS?(?: AND SAVINGS)?|List of Subjects|For the reasons stated in the preamble)[.:]?\s*$",
        text,
    )
    matches = list(headings)

    if not matches:
        paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\n+", text) if paragraph.strip()]
        return [(f"Section {index}", paragraph) for index, paragraph in enumerate(paragraphs, 1)]

    sections = []
    for index, match in enumerate(matches):
        heading = re.sub(r"[.:]$", "", match.group(1).strip())
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = text[start:end].strip()
        if content:
            sections.append((heading, content))

    return sections


def top_level_sections(text: str) -> list[tuple[str, str]]:
    matches = []

    preamble_matches = list(re.finditer(r"(?im)^\s*(SUMMARY|DATES)(?::\s*.*)?$", text))
    preamble_boundaries = re.compile(
        r"(?im)^\s*(?:SUMMARY:|DATES:|FOR FURTHER INFORMATION CONTACT:|SUPPLEMENTARY INFORMATION:|I\. Background).*?$"
    )
    for preamble_match in preamble_matches:
        heading = preamble_match.group(1).upper()
        end_match = preamble_boundaries.search(text, preamble_match.end())
        section_end = end_match.start() if end_match else len(text)
        matches.append((preamble_match.start(), preamble_match.end(), heading, "", section_end))

    roman_pattern = re.compile(r"(?m)^\s*((?:I|II|III|IV|V|VI|VII|VIII|IX|X)(?:\.[A-Z]+)*\.)\s+(.+)$")
    for match in roman_pattern.finditer(text):
        matches.append((match.start(), match.end(), match.group(1).strip(), match.group(2).strip(), None))

    matches.sort(key=lambda item: item[0])
    if not matches:
        return []

    excluded = re.compile(r"(?i)^(?:contact|table of contents|footnotes?|signatures?|list of subjects)")
    sections = []
    for index, match in enumerate(matches):
        start, end, heading, title, explicit_end = match
        label = f"{heading} {title}".strip()
        if excluded.search(title):
            continue
        section_end = explicit_end or (matches[index + 1][0] if index + 1 < len(matches) else len(text))
        content = text[start:section_end].strip()
        if content:
            sections.append((label, content))
    return sections


def selection_report(text: str, mode: str, own_names: Optional[List[str]] = None) -> dict:
    chosen, selected_text = choose_sections(text, mode, own_names)
    all_sections = top_level_sections(text)
    chosen_names = {name for name, _ in chosen}

    included = []
    omitted = []
    for heading, _ in all_sections:
        if any(heading == chosen_name or chosen_name.startswith(heading) for chosen_name in chosen_names):
            included.append(heading)
        else:
            omitted.append(heading)

    return {
        "chosen": chosen,
        "selected_text": selected_text,
        "character_count": len(selected_text),
        "included": included,
        "omitted": omitted,
        "estimated_tokens": estimate_tokens(selected_text),
    }


SECTION_IN_SENTENCE = re.compile(r"(?i)\b(?:section|sec\.?)\s+([0-9]+(?:\.[0-9]+)*(?:\([a-z0-9]+\))*)")


def find_inline_section(text: str) -> str:
    match = SECTION_IN_SENTENCE.search(text)
    return match.group(0).strip() if match else ""


def estimate_tokens(text: str) -> int:
    return max(0, (len(text) + 3) // 4)


def extract_subsection(content: str, heading_pattern: str) -> Optional[Tuple[str, str]]:
    match = re.search(heading_pattern, content, re.IGNORECASE | re.MULTILINE)
    if not match:
        return None

    next_heading = re.search(
        r"(?m)^\s*(?:[A-Z]\.\s+|(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\.\s+)",
        content[match.end():],
    )
    end = match.end() + next_heading.start() if next_heading else len(content)
    heading = re.sub(r"\s+", " ", match.group(0)).strip()
    return heading, content[match.start():end].strip()


def split_into_fitting_pieces(content: str) -> List[str]:
    subsection_matches = list(re.finditer(r"(?m)^\s*[A-Z]\.\s+[^\n]+", content))
    if len(subsection_matches) > 1:
        pieces = []
        for index, match in enumerate(subsection_matches):
            end = subsection_matches[index + 1].start() if index + 1 < len(subsection_matches) else len(content)
            pieces.append(content[match.start():end].strip())
        return [piece for piece in pieces if piece]

    return [paragraph.strip() for paragraph in re.split(r"\n\s*\n", content) if paragraph.strip()]


def choose_sections(text: str, mode: str, own_names: Optional[List[str]] = None) -> Tuple[List[Tuple[str, str]], str]:
    sections = top_level_sections(text)
    if not sections:
        return [], text

    excluded = re.compile(r"(?i)\b(contact|table of contents|footnotes?|signatures?|list of subjects)\b")
    sections = [(heading, content) for heading, content in sections if not excluded.search(heading)]

    if mode == "Choose my own":
        names = set(own_names or [])
        chosen = [(heading, content) for heading, content in sections if heading in names]
        included = "your selected main sections"
    elif mode == "Key sections + regulatory text":
        chosen = []
        budget = 150_000
        remaining = budget

        def add_budgeted(heading: str, content: str) -> None:
            nonlocal remaining
            content = content.strip()
            if content and len(content) <= remaining:
                chosen.append((heading, content))
                remaining -= len(content)

        mandatory = []
        final_action = []
        regulatory = []
        for heading, content in sections:
            heading_upper = heading.upper()
            combined = f"{heading_upper}\n{content}".lower()
            if "SUMMARY" in heading_upper or "DATES" in heading_upper:
                mandatory.append((heading, content))
            if "amendment" in combined or "final action" in combined:
                final_action.append((heading, content))
            if "for the reasons stated in the preamble" in combined:
                marker = re.search(r"(?is)for the reasons stated in the preamble.*", content)
                if marker:
                    regulatory.append((heading, marker.group(0).strip()))

        for heading, content in mandatory:
            add_budgeted(heading, content)
        for heading, content in final_action:
            add_budgeted(heading, content)
        for heading, content in regulatory:
            add_budgeted(heading, content)

        included = "summary, dates, final action/amendments, and the official regulatory text"
    else:
        budget = 150_000
        chosen = []
        chosen_names = set()
        remaining = budget
        piece_reports = []

        def add_item(heading: str, content: str, split_long: bool = True) -> bool:
            nonlocal remaining
            content = content.strip()
            if not content:
                return True

            piece_reports.append({"name": heading, "characters": len(content), "included": False})
            separator_chars = 2 if chosen else 0
            if len(content) + separator_chars <= remaining:
                chosen.append((heading, content))
                chosen_names.add(heading)
                remaining -= len(content) + separator_chars
                piece_reports[-1]["included"] = True
                return True

            if split_long:
                parts = split_into_fitting_pieces(content)
                if len(parts) > 1 or (len(parts) == 1 and len(parts[0]) < len(content)):
                    included_chars = 0
                    for part_index, part in enumerate(parts):
                        separator_chars = 2 if chosen else 0
                        if len(part) + separator_chars > remaining:
                            break
                        label = f"{heading} - first subsection" if part_index == 0 else f"{heading} - subsection {part_index + 1}"
                        chosen.append((label, part))
                        chosen_names.add(heading)
                        remaining -= len(part) + separator_chars
                        included_chars += len(part)
                    piece_reports[-1]["included"] = included_chars > 0
                    piece_reports[-1]["characters"] = included_chars
                    return included_chars > 0

            return False

        summary_dates = []
        for heading, content in sections:
            heading_upper = heading.upper()
            if "SUMMARY" in heading_upper or "DATES" in heading_upper:
                summary_dates.append((heading, content))

        for heading, content in summary_dates:
            add_item(heading, content)

        for heading, content in sections:
            if "GRACE PERIOD" in heading.upper():
                add_item(heading, content)

        closest_summary = []
        for heading, content in sections:
            subsection = extract_subsection(content, r"^[A-Z]\.\s+Summary of the Final Rule\s*$")
            if subsection:
                closest_summary.append((f"{heading} - {subsection[0]}", subsection[1]))
            elif "SUMMARY OF THE FINAL RULE" in heading.upper():
                closest_summary.append((heading, content))
        for heading, content in closest_summary:
            if heading not in chosen_names:
                add_item(heading, content)

        final_action = []
        for heading, content in sections:
            combined = f"{heading}\n{content}".lower()
            if "amendment" in heading.lower() or "amend" in heading.lower() or "final action" in heading.lower():
                final_action.append((heading, content))
        for heading, content in final_action:
            if heading not in chosen_names:
                add_item(heading, content)

        cost_candidates = []
        for heading, content in sections:
            paragraphs = re.split(r"\n\n+", content)
            for paragraph in paragraphs:
                paragraph = paragraph.strip()
                if not paragraph:
                    continue
                lower = paragraph.lower()
                if not re.search(r"\$\s*[0-9]|\b(?:total|annual|estimated|cost|costs|saving|savings|avoided)\b", lower):
                    continue
                score = 0
                if re.search(r"\$\s*[0-9]", paragraph):
                    score += 4
                if re.search(r"\btotal\b", lower):
                    score += 3
                if re.search(r"\bannual\b", lower):
                    score += 2
                if re.search(r"\bestimated\b", lower):
                    score += 2
                if re.search(r"\b(?:cost|costs|saving|savings|avoided)\b", lower):
                    score += 1
                if len(paragraph) <= 1500:
                    score += 2
                cost_candidates.append((score, heading, paragraph))

        cost_candidates.sort(key=lambda item: item[0], reverse=True)
        cost_count = 0
        for _, heading, paragraph in cost_candidates:
            if cost_count >= 10:
                break
            if add_item(f"{heading} - cost/savings", paragraph):
                cost_count += 1

        included = "summary, dates, final action/amendments, and up to 10 ranked cost/savings paragraphs"

    selected_text = "\n\n".join(content for _, content in chosen)
    return chosen, selected_text


def default_selected_sections(sections: list[tuple[str, str]]) -> set[str]:
    selected = set()
    final_action_seen = False

    for heading, content in sections:
        heading_upper = heading.upper()
        combined = f"{heading_upper}\n{content}".lower()

        if heading_upper in {"SUMMARY", "DATES"}:
            selected.add(heading)
        if re.search(r"\b(amend|amendment|amendments|amends|final action|final rule|regulatory text)\b", combined):
            selected.add(heading)
        if re.search(r"\b(cost|costs|savings|burden|economic impact|benefit)\b", combined):
            selected.add(heading)
        if "for the reasons stated in the preamble" in combined:
            final_action_seen = True
            selected.add(heading)

    if final_action_seen:
        for heading, content in sections:
            if "for the reasons stated in the preamble" in f"{heading}\n{content}".lower():
                selected.add(heading)

    return selected
