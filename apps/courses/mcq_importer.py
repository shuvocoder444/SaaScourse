import re
import csv
import json
import io
import zipfile
import xml.etree.ElementTree as ET
from apps.courses.bijoy_converter import is_bijoy_text, convert_bijoy_to_unicode


def normalize_bengali_digits(text: str) -> str:
    """Converts Bengali numerals to English numerals."""
    bengali_digits = "০১২৩৪৫৬৭৮৯"
    english_digits = "0123456789"
    mapping = str.maketrans("".join(bengali_digits), "".join(english_digits))
    return text.translate(mapping)


def map_option_to_letter(opt_str: str) -> str:
    """
    Maps various Bengali and English option representations to standard 'A', 'B', 'C', 'D'.
    Supports: ক, খ, গ, ঘ | K, L, M, N (Bijoy/OCR) | A, B, C, D | a, b, c, d | 1, 2, 3, 4 | ১, ২, ৩, ৪ | Ⓐ, Ⓑ, Ⓒ, Ⓓ | ①, ②, ③, ④
    """
    if not opt_str:
        return "A"
    clean = opt_str.strip().strip("()[]{}.-:/ ")
    
    # Direct mappings
    bengali_map = {
        "ক": "A", "খ": "B", "গ": "C", "ঘ": "D",
        "K": "A", "L": "B", "M": "C", "N": "D",
        "A": "A", "B": "B", "C": "C", "D": "D",
        "a": "A", "b": "B", "c": "C", "d": "D",
        "১": "A", "২": "B", "৩": "C", "৪": "D",
        "1": "A", "2": "B", "3": "C", "4": "D",
        "I": "A", "II": "B", "III": "C", "IV": "D",
        "i": "A", "ii": "B", "iii": "C", "iv": "D",
        "Ⓐ": "A", "Ⓑ": "B", "Ⓒ": "C", "Ⓓ": "D",
        "ⓐ": "A", "ⓑ": "B", "ⓒ": "C", "ⓓ": "D",
        "🅐": "A", "🅑": "B", "🅒": "C", "🅓": "D",
        "①": "A", "②": "B", "③": "C", "④": "D",
        "❶": "A", "❷": "B", "❸": "C", "❹": "D",
    }
    
    for key, val in bengali_map.items():
        if clean == key or clean.upper() == key or clean.startswith(key):
            return val
            
    return "A"


def extract_text_from_docx(file_bytes: bytes) -> str:
    """
    Extracts text paragraphs and table contents from a .docx file.
    Critically preserves tabs (<w:tab/>), line breaks (<w:br/>, <w:cr/>),
    Word auto-numbering (<w:numPr>), text boxes (<w:txbxContent>),
    content controls (<w:sdt>), and table cell boundaries.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
            xml_content = zf.read("word/document.xml")
            tree = ET.fromstring(xml_content)
            w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            namespaces = {"w": w_ns}

            # Parse word/numbering.xml if present to resolve <w:numPr> auto-numbering
            num_map = {}  # numId -> {ilvl: (numFmt, lvlText, start)}
            if "word/numbering.xml" in zf.namelist():
                try:
                    num_tree = ET.fromstring(zf.read("word/numbering.xml"))
                    abstract_map = {}  # abstractNumId -> {ilvl: (numFmt, lvlText, start)}
                    for abs_el in num_tree.findall(f".//{{{w_ns}}}abstractNum"):
                        abs_id = abs_el.attrib.get(f"{{{w_ns}}}abstractNumId", "")
                        lvls = {}
                        for lvl_el in abs_el.findall(f"{{{w_ns}}}lvl"):
                            ilvl = lvl_el.attrib.get(f"{{{w_ns}}}ilvl", "0")
                            fmt_el = lvl_el.find(f"{{{w_ns}}}numFmt")
                            txt_el = lvl_el.find(f"{{{w_ns}}}lvlText")
                            start_el = lvl_el.find(f"{{{w_ns}}}start")
                            num_fmt = fmt_el.attrib.get(f"{{{w_ns}}}val", "decimal") if fmt_el is not None else "decimal"
                            lvl_text = txt_el.attrib.get(f"{{{w_ns}}}val", f"%{int(ilvl)+1}.") if txt_el is not None else f"%{int(ilvl)+1}."
                            try:
                                start_val = int(start_el.attrib.get(f"{{{w_ns}}}val", "1")) if start_el is not None else 1
                            except ValueError:
                                start_val = 1
                            lvls[ilvl] = (num_fmt, lvl_text, start_val)
                        abstract_map[abs_id] = lvls
                    for num_el in num_tree.findall(f".//{{{w_ns}}}num"):
                        nid = num_el.attrib.get(f"{{{w_ns}}}numId", "")
                        abs_ref = num_el.find(f"{{{w_ns}}}abstractNumId")
                        if abs_ref is not None:
                            abs_id = abs_ref.attrib.get(f"{{{w_ns}}}val", "")
                            if abs_id in abstract_map:
                                num_map[nid] = abstract_map[abs_id]
                except Exception:
                    pass

            num_counters = {}  # (numId, ilvl) -> int

            def format_num_prefix(num_id: str, ilvl: str) -> str:
                if not num_id or num_id == "0":
                    return ""
                lvls = num_map.get(num_id, {})
                num_fmt, lvl_text, start_val = lvls.get(ilvl, ("decimal", f"%{int(ilvl)+1}.", 1))
                if num_fmt in ("bullet", "none"):
                    return ""
                key = (num_id, ilvl)
                val = num_counters.get(key, start_val - 1) + 1
                num_counters[key] = val
                # Reset deeper levels for the same numId
                for k in list(num_counters.keys()):
                    if k[0] == num_id and int(k[1]) > int(ilvl):
                        del num_counters[k]

                if num_fmt == "lowerLetter":
                    val_str = chr(ord("a") + (val - 1) % 26)
                elif num_fmt == "upperLetter":
                    val_str = chr(ord("A") + (val - 1) % 26)
                elif num_fmt == "bengali":
                    val_str = str(val).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))
                else:
                    val_str = str(val)

                placeholder = f"%{int(ilvl) + 1}"
                if placeholder in lvl_text:
                    return lvl_text.replace(placeholder, val_str)
                return f"{val_str}."

            def parse_docx_container(container):
                chunks = []
                for child in container:
                    tag = child.tag.split("}")[-1]
                    if tag == "r":
                        rPr = child.find(f"{{{w_ns}}}rPr")
                        is_u = False
                        is_sup = False
                        is_sub = False
                        if rPr is not None:
                            for p_child in rPr:
                                ptag = p_child.tag.split("}")[-1]
                                if ptag == "u":
                                    u_val = p_child.attrib.get(f"{{{w_ns}}}val", "single")
                                    if u_val != "none":
                                        is_u = True
                                elif ptag == "vertAlign":
                                    val = p_child.attrib.get(f"{{{w_ns}}}val", "")
                                    if val == "superscript":
                                        is_sup = True
                                    elif val == "subscript":
                                        is_sub = True

                        r_text = []
                        for r_elem in child:
                            rtag = r_elem.tag.split("}")[-1]
                            if rtag == "t" and r_elem.text:
                                r_text.append(r_elem.text)
                            elif rtag == "tab":
                                r_text.append("    ")
                            elif rtag in ("br", "cr"):
                                r_text.append("\n")
                            elif rtag == "sym":
                                char_hex = r_elem.attrib.get(f"{{{w_ns}}}char", "")
                                font_name = r_elem.attrib.get(f"{{{w_ns}}}font", "")
                                if char_hex:
                                    try:
                                        code = int(char_hex, 16)
                                        if font_name and font_name.lower().startswith("wingding"):
                                            wingdings_map = {0xF0FC: "✓", 0xF0FB: "✗", 0xF0E0: "✉", 0xF0A7: "■", 0xF0D8: "➢", 0xF071: "➔", 0xF070: "➔"}
                                            r_text.append(wingdings_map.get(code, chr(code & 0xFF)))
                                        else:
                                            r_text.append(chr(code))
                                    except Exception:
                                        pass
                        txt = "".join(r_text)
                        if txt:
                            if is_u:
                                txt = f"<u>{txt}</u>"
                            if is_sup:
                                txt = f"<sup>{txt}</sup>"
                            if is_sub:
                                txt = f"<sub>{txt}</sub>"
                            chunks.append(txt)
                    elif tag == "hyperlink":
                        chunks.append(parse_docx_container(child))
                    elif tag in ("oMath", "oMathPara"):
                        math_text = []
                        for melem in child.iter():
                            mtag = melem.tag.split("}")[-1]
                            if mtag == "t" and melem.text:
                                math_text.append(melem.text)
                        if math_text:
                            chunks.append("".join(math_text))
                    elif tag == "t" and child.text:
                        chunks.append(child.text)
                    elif tag == "tab":
                        chunks.append("    ")
                    elif tag in ("br", "cr"):
                        chunks.append("\n")

                result = "".join(chunks)
                # Merge adjacent formatting tags across split runs
                result = result.replace("</u><u>", "").replace("</sup><sup>", "").replace("</sub><sub>", "")
                return result

            def extract_paragraph(p_elem) -> list[str]:
                lines_out = []
                p_text = parse_docx_container(p_elem).strip()
                if p_text:
                    # Check for Word auto-numbering (<w:pPr><w:numPr>)
                    pPr = p_elem.find(f"{{{w_ns}}}pPr")
                    if pPr is not None:
                        numPr = pPr.find(f"{{{w_ns}}}numPr")
                        if numPr is not None:
                            nid_el = numPr.find(f"{{{w_ns}}}numId")
                            ilvl_el = numPr.find(f"{{{w_ns}}}ilvl")
                            num_id = nid_el.attrib.get(f"{{{w_ns}}}val", "") if nid_el is not None else ""
                            ilvl = ilvl_el.attrib.get(f"{{{w_ns}}}val", "0") if ilvl_el is not None else "0"
                            prefix = format_num_prefix(num_id, ilvl)
                            if prefix:
                                plain_start = re.sub(r"<[^>]+>", "", p_text).lstrip()
                                if not re.match(r"^(?:[০-৯0-9]{1,4}|[কখগঘa-dA-D])[.):।\-\/]", plain_start):
                                    p_text = f"{prefix} {p_text}"
                    lines_out.append(p_text)

                # Also extract any embedded textboxes (<w:txbxContent>) inside this paragraph
                for txbx in p_elem.findall(f".//{{{w_ns}}}txbxContent"):
                    lines_out.extend(extract_block_container(txbx))
                return lines_out

            def extract_block_container(container) -> list[str]:
                lines_out = []
                for child in container:
                    tag = child.tag.split("}")[-1]
                    if tag == "p":
                        lines_out.extend(extract_paragraph(child))
                    elif tag == "tbl":
                        for row in child.findall(f"./{{{w_ns}}}tr"):
                            cell_texts = []
                            for cell in row.findall(f"./{{{w_ns}}}tc"):
                                cell_lines = extract_block_container(cell)
                                c_text = "\n".join(cell_lines).strip()
                                if c_text:
                                    cell_texts.append(c_text)
                            if cell_texts:
                                lines_out.append("    ".join(cell_texts))
                    elif tag == "sdt":
                        sdt_content = child.find(f"{{{w_ns}}}sdtContent")
                        if sdt_content is not None:
                            lines_out.extend(extract_block_container(sdt_content))
                return lines_out

            body = tree.find(".//w:body", namespaces)
            if body is None:
                body = tree

            output_lines = extract_block_container(body)
            return "\n".join(output_lines)
    except Exception:
        # Fallback to plain decoding
        return file_bytes.decode("utf-8", errors="ignore")


def parse_mcq_text(raw_text: str, encoding_mode: str = "auto") -> list[dict]:
    """
    High-accuracy parser for raw Bengali (Avro & Bijoy) & English MCQ text.
    - If encoding_mode is 'bijoy' or auto-detected as Bijoy/SutonnyMJ, automatically converts to Avro/Unicode Bengali!
    - Handles inline & multi-line options (ক, খ, গ, ঘ or K, L, M, N or A, B, C, D or (1), (2), (3), (4))
    - Auto-extracts correct answers and explanations
    """
    if not raw_text or not raw_text.strip():
        return []

    # If encoding_mode is 'english' or 'unicode', skip Bijoy conversion completely
    if encoding_mode not in ("english", "unicode"):
        # Auto-convert Bijoy (SutonnyMJ) to Unicode (Avro standard) if detected or requested
        if encoding_mode == "bijoy" or (encoding_mode == "auto" and is_bijoy_text(raw_text)):
            raw_text = convert_bijoy_to_unicode(raw_text)

    # Convert markdown underline __text__ to <u>text</u> (ignoring 3+ underscores like ____ which are fill-in blanks)
    raw_text = re.sub(r'(?<!_)__([^_\n\t]+(?: [^_\n\t]+)*)__(?!_)', r'<u>\1</u>', raw_text)

    # Normalize circled option letters & numbers (e.g. Ⓐ, Ⓑ, Ⓒ, Ⓓ or ①, ②, ③, ④) into standard spaced markers
    for src, tgt in [
        ("Ⓐ", " (A) "), ("Ⓑ", " (B) "), ("Ⓒ", " (C) "), ("Ⓓ", " (D) "),
        ("ⓐ", " (A) "), ("ⓑ", " (B) "), ("ⓒ", " (C) "), ("ⓓ", " (D) "),
        ("🅐", " (A) "), ("🅑", " (B) "), ("🅒", " (C) "), ("🅓", " (D) "),
        ("①", " (1) "), ("②", " (2) "), ("③", " (3) "), ("④", " (4) "),
        ("❶", " (1) "), ("❷", " (2) "), ("❸", " (3) "), ("❹", " (4) "),
    ]:
        raw_text = raw_text.replace(src, tgt)

    # Clean invisible Unicode noise (BOM, zero-width space, directional marks, non-breaking spaces)
    raw_text = raw_text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "").replace("\u200e", "").replace("\u200f", "")

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if not lines:
        return []

    # Regex patterns for Question start: e.g. "১।", "1.", "1|", "1)", "(1)", "[1]", "(১)", "প্রশ্ন ১:", "Q1.", "Q1:"
    # Allows optional leading HTML formatting tags like <u>12.</u> or <u>12. Text</u>, and optional space before punctuation like "২ ."
    q_start_regex = re.compile(
        r"^((?:\s*<(?:u|b|i|sup|sub)>\s*)*)(?:(?:প্রশ্ন|Q(?:uestion)?)\s*[-:]?\s*)?(?:\(|\[)?([০-৯0-9]{1,4})\s*(?:\)|\]|[।|.:\-\/])\s*(?:</(?:u|b|i|sup|sub)>\s*)*(.*)",
        re.IGNORECASE | re.UNICODE
    )

    # Regex for options splitters (matches ক. / (ক) / [ক] / ক) / ক: / ক- / K. / (K) / A. / (A) / 1. / (1))
    inline_options_regex = re.compile(
        r"(?:[\s\t]+|^)(?:(?:\(|\[)?([কখগঘKLMNabcdABCD১-৪1-4])(?:\)|\]|[.:।\-\/]))\s*",
        re.UNICODE
    )

    # Single option on a line regex
    single_opt_regex = re.compile(
        r"^(?:\(|\[)?([কখগঘKLMNabcdABCD১-৪1-4])(?:\)|\]|[.:।\-\/])\s*(.*)",
        re.UNICODE
    )

    # Regex for Answer lines
    ans_line_regex = re.compile(
        r"^(?:সঠিক\s*উত্তর|উত্তর|Ans(?:wer)?|Correct\s*Option|Correct\s*Ans)\s*[:।\-]?\s*([কখগঘKLMNabcdABCD১-৪1-4A-Da-d])",
        re.IGNORECASE
    )

    # Standalone single-letter answer on its own line (e.g. "b", "B", "a)", "ক")
    standalone_ans_regex = re.compile(
        r"^(?:<(?:u|b|i|sup|sub)>\s*)*(?:\(|\[)?([কখগঘKLMNabcdABCD১-৪1-4])(?:\)|\]|[.:।\-\/])?(?:\s*</(?:u|b|i|sup|sub)>)*\s*$",
        re.UNICODE
    )

    # Regex for Explanation lines
    exp_line_regex = re.compile(
        r"^(?:ব্যাখ্যা|সমাধান|Explanation|Solution|Notes?)\s*[:।\-]?\s*(.*)",
        re.IGNORECASE
    )

    def new_question_dict(q_lines=None):
        return {
            "question_lines": list(q_lines) if q_lines else [],
            "options": {},
            "correct_option": "A",
            "explanation": "",
            "trailing_lines": [],
            "marks": 1.0,
            "order": len(parsed_questions) + 1,
            "has_explicit_ans": False,
        }

    parsed_questions = []
    current_q = None

    def finalize_question(q_data):
        if not q_data:
            return None
        
        q_text = " ".join(q_data.get("question_lines", [])).strip()
        options = q_data.get("options", {})
        correct_opt = q_data.get("correct_option", "A")
        explanation = q_data.get("explanation", "").strip()
        trailing = q_data.get("trailing_lines", [])
        if trailing:
            trailing_str = " ".join(trailing).strip()
            explanation = f"{explanation} {trailing_str}".strip() if explanation else trailing_str
        
        # If options weren't parsed as multi-line, check for inline options in question text
        if len(options) < 2 and q_text:
            parts = inline_options_regex.split(q_text)
            if len(parts) >= 5: # text, opt1_lbl, opt1_val, opt2_lbl, opt2_val...
                base_text = parts[0].strip()
                labels_and_vals = []
                for i in range(1, len(parts), 2):
                    lbl = parts[i]
                    val = parts[i+1].strip() if i+1 < len(parts) else ""
                    labels_and_vals.append((lbl, val))
                
                if len(labels_and_vals) >= 2:
                    q_text = base_text
                    for lbl, val in labels_and_vals:
                        letter = map_option_to_letter(lbl)
                        options[letter] = val

        # Clean trailing answers from option D or the last option
        if "D" in options and not q_data.get("has_explicit_ans"):
            last_val = options["D"]
            trailing_ans_match = re.search(r"[\s\t]+(?:Ans(?:wer)?[:।\-]?\s*)?([কখগঘKLMNabcdABCD১-৪1-4A-Da-dⒶⒷⒸⒹⓐⓑⓒⓓ①-④❶-❹])\s*$", last_val, re.IGNORECASE)
            if trailing_ans_match:
                correct_opt = map_option_to_letter(trailing_ans_match.group(1))
                options["D"] = last_val[:trailing_ans_match.start()].strip()

        # If question text exists and at least option A & B exist
        if q_text:
            opt_a = options.get("A", "").strip()
            opt_b = options.get("B", "").strip()
            opt_c = options.get("C", "").strip() or opt_a
            opt_d = options.get("D", "").strip() or opt_b

            # If still missing options but question has text, fill fallbacks so no question is dropped
            if not opt_a and not opt_b:
                is_eng = not bool(re.search(r'[\u0980-\u09FF]', q_text))
                opt_a = "Option A" if is_eng else "অপশন ক"
                opt_b = "Option B" if is_eng else "অপশন খ"
                opt_c = "Option C" if is_eng else "অপশন গ"
                opt_d = "Option D" if is_eng else "অপশন ঘ"

            return {
                "question_text": q_text,
                "option_a": opt_a,
                "option_b": opt_b,
                "option_c": opt_c,
                "option_d": opt_d,
                "correct_option": correct_opt,
                "explanation": explanation,
                "marks": q_data.get("marks", 1.0),
                "order": len(parsed_questions) + 1,
            }
        return None

    i = 0
    while i < len(lines):
        line = lines[i]

        # 1. Check if line starts a new numbered question
        q_match = q_start_regex.match(line)
        if q_match:
            finalized = finalize_question(current_q)
            if finalized:
                parsed_questions.append(finalized)

            lead_tags = q_match.group(1) or ""
            q_rest = q_match.group(3).strip()
            if lead_tags and "</u>" in q_rest and "<u>" not in q_rest:
                q_first_line = f"{lead_tags}{q_rest}"
            else:
                q_first_line = q_rest
            current_q = new_question_dict([q_first_line] if q_first_line else [])
            i += 1
            continue

        if current_q is None:
            current_q = new_question_dict([line])
            i += 1
            continue

        # 2. Check for explicit Answer line
        ans_match = ans_line_regex.match(line)
        if ans_match:
            current_q["correct_option"] = map_option_to_letter(ans_match.group(1))
            current_q["has_explicit_ans"] = True
            i += 1
            continue

        # 2b. Check for standalone single-letter answer on its own line (e.g. "b", "B", "a)", "ক")
        if len(current_q["options"]) >= 2 and not current_q["has_explicit_ans"] and not current_q["trailing_lines"]:
            st_ans_match = standalone_ans_regex.match(line)
            if st_ans_match:
                current_q["correct_option"] = map_option_to_letter(st_ans_match.group(1))
                current_q["has_explicit_ans"] = True
                i += 1
                continue

        # 3. Check for Explanation line
        exp_match = exp_line_regex.match(line)
        if exp_match:
            current_q["explanation"] = exp_match.group(1).strip()
            i += 1
            continue

        # 4. Check for inline options on the current line (e.g., "ক. অপশন ১  খ. অপশন ২  গ. অপশন ৩  ঘ. অপশন ৪  খ")
        parts = inline_options_regex.split(" " + line)
        if len(parts) >= 5: # text, opt1_lbl, opt1_val, opt2_lbl, opt2_val...
            labels_and_vals = []
            for k in range(1, len(parts), 2):
                lbl = parts[k]
                val = parts[k+1].strip() if k+1 < len(parts) else ""
                labels_and_vals.append((lbl, val))

            if len(labels_and_vals) >= 2:
                # If last item has empty value (e.g. "c) A heavy rain   d) A blue sky   a)"), it's the trailing answer, not an option!
                trailing_empty_ans = None
                if len(labels_and_vals) >= 3 and labels_and_vals[-1][1] == "":
                    trailing_empty_ans = map_option_to_letter(labels_and_vals.pop()[0])

                # If current_q already has A & B options AND trailing_lines (unnumbered next question), split here!
                incoming_letters = {map_option_to_letter(lbl) for lbl, _ in labels_and_vals}
                if (
                    "A" in current_q["options"]
                    and "B" in current_q["options"]
                    and ("A" in incoming_letters or len(current_q["options"]) >= 4)
                    and current_q["trailing_lines"]
                ):
                    new_q_lines = current_q["trailing_lines"]
                    current_q["trailing_lines"] = []
                    finalized = finalize_question(current_q)
                    if finalized:
                        parsed_questions.append(finalized)
                    current_q = new_question_dict(new_q_lines)

                for lbl, val in labels_and_vals:
                    letter = map_option_to_letter(lbl)
                    current_q["options"][letter] = val

                if trailing_empty_ans:
                    current_q["correct_option"] = trailing_empty_ans
                    current_q["has_explicit_ans"] = True
                else:
                    # Check trailing answer at the end of the line (requires 2+ spaces/tab or explicit Ans: prefix so "অপশন ৪" isn't stripped)
                    last_val = labels_and_vals[-1][1]
                    trailing_ans_match = re.search(r"(?:[\t]| {2,}|[\s]+Ans(?:wer)?[:।\-]?\s*)(?:Ans(?:wer)?[:।\-]?\s*)?([কখগঘKLMNabcdABCD১-৪1-4A-Da-dⒶⒷⒸⒹⓐⓑⓒⓓ①-④❶-❹])\s*$", last_val, re.IGNORECASE)
                    if trailing_ans_match:
                        last_letter = map_option_to_letter(labels_and_vals[-1][0])
                        current_q["correct_option"] = map_option_to_letter(trailing_ans_match.group(1))
                        current_q["options"][last_letter] = last_val[:trailing_ans_match.start()].strip()
                        current_q["has_explicit_ans"] = True
                
                i += 1
                continue

        # 5. Check for single option on a line (e.g. "ক. অপশন ক" or "(A) Option A")
        single_opt_match = single_opt_regex.match(line)
        if single_opt_match:
            opt_letter = map_option_to_letter(single_opt_match.group(1))
            opt_val = single_opt_match.group(2).strip()

            # If current_q already has A & B options and trailing_lines (unnumbered next question) and this is option A, split!
            if (
                opt_letter == "A"
                and "A" in current_q["options"]
                and "B" in current_q["options"]
                and current_q["trailing_lines"]
            ):
                new_q_lines = current_q["trailing_lines"]
                current_q["trailing_lines"] = []
                finalized = finalize_question(current_q)
                if finalized:
                    parsed_questions.append(finalized)
                current_q = new_question_dict(new_q_lines)

            if len(current_q["options"]) < 4 or opt_letter not in current_q["options"]:
                trailing_ans_match = re.search(r"[\s\t]+(?:Ans(?:wer)?[:।\-]?\s*)?([কখগঘKLMNabcdABCD১-৪1-4A-Da-dⒶⒷⒸⒹⓐⓑⓒⓓ①-④❶-❹])\s*$", opt_val, re.IGNORECASE)
                if trailing_ans_match and (opt_letter == "D" or len(current_q["options"]) == 3):
                    current_q["correct_option"] = map_option_to_letter(trailing_ans_match.group(1))
                    opt_val = opt_val[:trailing_ans_match.start()].strip()
                    current_q["has_explicit_ans"] = True

                current_q["options"][opt_letter] = opt_val
                i += 1
                continue

        # 6. Otherwise, append to question_lines or trailing_lines / option continuation
        if len(current_q["options"]) == 0:
            current_q["question_lines"].append(line)
        elif "D" in current_q["options"] or ("A" in current_q["options"] and "B" in current_q["options"] and len(current_q["options"]) >= 2 and line.endswith(("?", "।", "---", ":-", "-"))):
            current_q["trailing_lines"].append(line)
        else:
            last_key = list(current_q["options"].keys())[-1]
            current_q["options"][last_key] += " " + line

        i += 1

    # Finalize last question
    finalized = finalize_question(current_q)
    if finalized:
        parsed_questions.append(finalized)

    return parsed_questions


def parse_csv_file(file_content: str) -> list[dict]:
    """
    Parses CSV format: Question, Option A, Option B, Option C, Option D, Correct Option, Explanation, Marks
    """
    questions = []
    reader = csv.reader(io.StringIO(file_content))
    rows = list(reader)
    if not rows:
        return []

    header = [c.strip().lower() for c in rows[0]]
    start_idx = 1 if any("question" in h or "প্রশ্ন" in h for h in header) else 0

    for idx, row in enumerate(rows[start_idx:], start=1):
        if not row or len(row) < 3:
            continue
        q_text = row[0].strip()
        opt_a = row[1].strip() if len(row) > 1 else ""
        opt_b = row[2].strip() if len(row) > 2 else ""
        opt_c = row[3].strip() if len(row) > 3 else ""
        opt_d = row[4].strip() if len(row) > 4 else ""
        correct = map_option_to_letter(row[5]) if len(row) > 5 else "A"
        exp = row[6].strip() if len(row) > 6 else ""
        try:
            marks = float(row[7]) if len(row) > 7 and row[7].strip() else 1.0
        except ValueError:
            marks = 1.0

        if q_text and opt_a and opt_b:
            questions.append({
                "question_text": q_text,
                "option_a": opt_a,
                "option_b": opt_b,
                "option_c": opt_c or opt_a,
                "option_d": opt_d or opt_b,
                "correct_option": correct,
                "explanation": exp,
                "marks": marks,
                "order": len(questions) + 1,
            })

    return questions


def parse_json_file(file_content: str) -> list[dict]:
    """
    Parses JSON array of MCQ questions.
    """
    try:
        data = json.loads(file_content)
        if isinstance(data, dict) and "questions" in data:
            data = data["questions"]
        if not isinstance(data, list):
            return []

        questions = []
        for item in data:
            if not isinstance(item, dict):
                continue
            q_text = item.get("question_text") or item.get("question") or item.get("title") or ""
            opt_a = item.get("option_a") or item.get("a") or item.get("opt_a") or ""
            opt_b = item.get("option_b") or item.get("b") or item.get("opt_b") or ""
            opt_c = item.get("option_c") or item.get("c") or item.get("opt_c") or ""
            opt_d = item.get("option_d") or item.get("d") or item.get("opt_d") or ""
            correct = map_option_to_letter(item.get("correct_option") or item.get("answer") or item.get("ans") or "A")
            exp = item.get("explanation") or item.get("solution") or ""
            try:
                marks = float(item.get("marks", 1.0))
            except (ValueError, TypeError):
                marks = 1.0

            if q_text and opt_a and opt_b:
                questions.append({
                    "question_text": q_text.strip(),
                    "option_a": opt_a.strip(),
                    "option_b": opt_b.strip(),
                    "option_c": opt_c.strip() or opt_a.strip(),
                    "option_d": opt_d.strip() or opt_b.strip(),
                    "correct_option": correct,
                    "explanation": exp.strip(),
                    "marks": marks,
                    "order": len(questions) + 1,
                })
        return questions
    except Exception:
        return []


def parse_uploaded_file_or_text(file_obj=None, raw_text: str = "", encoding_mode: str = "auto") -> list[dict]:
    """
    Universal dispatcher that handles file upload (txt, docx, csv, json) or direct text.
    Supports 'auto', 'unicode' (Avro), and 'bijoy' (SutonnyMJ) encoding modes.
    """
    if file_obj:
        filename = getattr(file_obj, "name", "").lower()
        file_bytes = file_obj.read()
        if hasattr(file_obj, "seek"):
            file_obj.seek(0)

        if filename.endswith(".docx"):
            text = extract_text_from_docx(file_bytes)
            return parse_mcq_text(text, encoding_mode=encoding_mode)
        elif filename.endswith(".csv"):
            text = file_bytes.decode("utf-8-sig", errors="ignore")
            return parse_csv_file(text)
        elif filename.endswith(".json"):
            text = file_bytes.decode("utf-8-sig", errors="ignore")
            return parse_json_file(text)
        else:
            # .txt, .doc, or plain text
            text = file_bytes.decode("utf-8-sig", errors="ignore")
            return parse_mcq_text(text, encoding_mode=encoding_mode)

    if raw_text:
        return parse_mcq_text(raw_text, encoding_mode=encoding_mode)

    return []


def to_bengali_numeral(n) -> str:
    eng_to_bn = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
    return str(n).translate(eng_to_bn)


def map_letter_to_bengali_option(letter: str) -> str:
    mapping = {"A": "ক", "B": "খ", "C": "গ", "D": "ঘ"}
    return mapping.get(str(letter).upper(), "ক")


def generate_exam_txt(exam) -> str:
    """
    Generates a cleanly formatted Bengali/English text question paper
    matching the standard exam format.
    """
    lines = []
    lines.append(f"পরীক্ষা: {exam.title}")
    if exam.course:
        lines.append(f"কোর্স: {exam.course.title}")
    lines.append(f"সময়: {to_bengali_numeral(exam.duration_minutes)} মিনিট | পূর্ণমান: {to_bengali_numeral(int(exam.calculated_total_marks))} | পাস মার্ক: {to_bengali_numeral(int(exam.pass_mark))}% | নেগেটিভ মার্কিং: {to_bengali_numeral(exam.negative_mark_per_question)}")
    if exam.description:
        lines.append(f"নির্দেশনা: {exam.description}")
    lines.append("=" * 70)
    lines.append("")

    questions = exam.questions.all().order_by("order", "id")
    for idx, q in enumerate(questions, 1):
        bn_num = to_bengali_numeral(idx)
        lines.append(f"{bn_num}। {q.question_text}")
        
        correct_bn = map_letter_to_bengali_option(q.correct_option)
        opt_line = f"ক. {q.option_a}    খ. {q.option_b}    গ. {q.option_c}    ঘ. {q.option_d}    {correct_bn}"
        lines.append(opt_line)
        if q.explanation:
            lines.append(f"ব্যাখ্যা: {q.explanation}")
        lines.append("")

    return "\n".join(lines)


def generate_exam_csv(exam) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Question", "Option A", "Option B", "Option C", "Option D", "Correct Option", "Explanation", "Marks"])
    
    for q in exam.questions.all().order_by("order", "id"):
        writer.writerow([
            q.question_text,
            q.option_a,
            q.option_b,
            q.option_c,
            q.option_d,
            map_letter_to_bengali_option(q.correct_option),
            q.explanation or "",
            q.marks
        ])
        
    return output.getvalue()


def generate_exam_json(exam) -> str:
    items = []
    for q in exam.questions.all().order_by("order", "id"):
        items.append({
            "order": q.order,
            "question_text": q.question_text,
            "option_a": q.option_a,
            "option_b": q.option_b,
            "option_c": q.option_c,
            "option_d": q.option_d,
            "correct_option": q.correct_option,
            "correct_option_bn": map_letter_to_bengali_option(q.correct_option),
            "explanation": q.explanation or "",
            "marks": q.marks
        })
    return json.dumps({
        "exam_title": exam.title,
        "total_questions": len(items),
        "duration_minutes": exam.duration_minutes,
        "pass_mark": exam.pass_mark,
        "questions": items
    }, ensure_ascii=False, indent=2)
