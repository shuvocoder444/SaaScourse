import json
import os
import re
import urllib.request

from django.conf import settings
from django.core.cache import cache


def _extract_tokens(text):
    return set(re.findall(r"[\w\u0980-\u09FF]{2,}", (text or "").lower()))


def get_tenant_chatbot_kb(tenant):
    """Fetch and cache the ChatbotProfile, active FAQs, and catalog strictly for one tenant."""
    if not tenant:
        return {}

    cache_key = f"chatbot_kb_tenant_{tenant.id}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    from apps.courses.models import Book, ChatbotFAQ, ChatbotProfile, Course, ExamGroup

    profile = ChatbotProfile.objects.filter(tenant=tenant).first()
    faqs = list(
        ChatbotFAQ.objects.filter(tenant=tenant, is_active=True)
        .order_by("-id")
        .values("id", "question", "answer")
    )
    courses = list(
        Course.objects.filter(tenant=tenant, status=Course.Status.PUBLISHED)
        .order_by("-created_at")[:10]
    )
    groups = list(
        ExamGroup.objects.filter(tenant=tenant, is_published=True, parent__isnull=True)
        .order_by("-created_at")[:10]
    )
    books = list(
        Book.objects.filter(tenant=tenant).order_by("-is_featured", "-created_at")[:8]
    )

    branding = tenant.branding or {}
    fallback_phone = (
        (profile.support_phone if profile and profile.support_phone else "")
        or branding.get("contact_phone")
        or branding.get("whatsapp_number")
        or ""
    )
    fallback_address = (
        (profile.office_address if profile and profile.office_address else "")
        or branding.get("contact_address")
        or ""
    )

    kb = {
        "tenant_id": tenant.id,
        "coaching_name": tenant.name,
        "is_active": profile.is_active if profile else True,
        "established_info": profile.established_info.strip() if profile else "",
        "teaching_style": profile.teaching_style.strip() if profile else "",
        "courses_and_fees": profile.courses_and_fees.strip() if profile else "",
        "results_and_reviews": profile.results_and_reviews.strip() if profile else "",
        "support_phone": fallback_phone.strip(),
        "office_address": fallback_address.strip(),
        "faqs": faqs,
        "courses": [
            {
                "title": c.title,
                "price": "সম্পূর্ণ ফ্রি" if c.is_free else f"৳{c.price}",
            }
            for c in courses
        ],
        "exam_groups": [
            {
                "title": g.title,
                "price": "ফ্রি" if g.is_free else f"৳{g.effective_price}",
            }
            for g in groups
        ],
        "books": [{"title": b.title, "price": f"৳{b.price}"} for b in books],
    }
    cache.set(cache_key, kb, 900)
    return kb


def build_chatbot_system_prompt(kb):
    """Build the strict tenant-isolated LLM system prompt."""
    coaching_name = kb.get("coaching_name") or "Academy"
    support_phone = kb.get("support_phone") or "আমাদের সাপোর্ট টিম"

    info_lines = []
    if kb.get("established_info"):
        info_lines.append(f"- Established / Experience: {kb['established_info']}")
    if kb.get("teaching_style"):
        info_lines.append(f"- Teaching Style: {kb['teaching_style']}")
    if kb.get("courses_and_fees"):
        info_lines.append(f"- Courses & Fees Summary: {kb['courses_and_fees']}")
    if kb.get("results_and_reviews"):
        info_lines.append(f"- Results & Reviews: {kb['results_and_reviews']}")
    if kb.get("support_phone"):
        info_lines.append(f"- Support Phone / WhatsApp: {kb['support_phone']}")
    if kb.get("office_address"):
        info_lines.append(f"- Office Address: {kb['office_address']}")

    if kb.get("courses"):
        c_list = "; ".join(f"{c['title']} ({c['price']})" for c in kb["courses"])
        info_lines.append(f"- Published Courses: {c_list}")
    if kb.get("exam_groups"):
        g_list = "; ".join(f"{g['title']} ({g['price']})" for g in kb["exam_groups"])
        info_lines.append(f"- Active Model Tests: {g_list}")
    if kb.get("books"):
        b_list = "; ".join(f"{b['title']} ({b['price']})" for b in kb["books"])
        info_lines.append(f"- Published Books: {b_list}")

    faq_lines = []
    for idx, f in enumerate(kb.get("faqs") or [], 1):
        faq_lines.append(f"Q{idx}: {f['question']}\nA{idx}: {f['answer']}")

    info_block = "\n".join(info_lines) if info_lines else "No extra profile information provided."
    faq_block = "\n\n".join(faq_lines) if faq_lines else "No custom FAQs provided."

    return (
        f"You are the official AI assistant for {coaching_name}.\n"
        "Reply politely in the same language the student uses (Bengali, Banglish, or English).\n"
        "STRICT RULES:\n"
        "1. Answer ONLY using the Coaching Information and FAQs provided below.\n"
        "2. Never invent or guess fees, schedules, years of experience, or policies.\n"
        f"3. If the answer is not available in the provided information, politely say you do not have that exact detail right now, share the support phone/WhatsApp number ({support_phone}), and ask for their name and phone number so the team can contact them.\n\n"
        "Coaching Information:\n"
        f"{info_block}\n\n"
        "FAQs:\n"
        f"{faq_block}"
    )


def _call_llm_if_configured(system_prompt, user_message):
    """Call OpenAI or Gemini if API keys are configured in environment/settings."""
    openai_key = os.environ.get("OPENAI_API_KEY") or getattr(settings, "OPENAI_API_KEY", "")
    if openai_key:
        try:
            payload = json.dumps(
                {
                    "model": os.environ.get("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 450,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {openai_key}",
                },
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = (data["choices"][0]["message"]["content"] or "").strip()
                if text:
                    return text
        except Exception:
            pass

    gemini_key = os.environ.get("GEMINI_API_KEY") or getattr(settings, "GEMINI_API_KEY", "")
    if gemini_key:
        try:
            model = os.environ.get("GEMINI_CHAT_MODEL", "gemini-2.0-flash")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
            payload = json.dumps(
                {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_message}]}],
                    "generationConfig": {"temperature": 0.2, "maxOutputTokens": 450},
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = (
                    data["candidates"][0]["content"]["parts"][0]["text"] or ""
                ).strip()
                if text:
                    return text
        except Exception:
            pass

    return None


def _build_unanswered_fallback(kb):
    phone = kb.get("support_phone")
    phone_note = (
        f"সরাসরি কথা বলতে কল/WhatsApp করুন: {phone}।"
        if phone
        else "আমাদের সাপোর্ট টিম সরাসরি আপনার সাথে যোগাযোগ করবে।"
    )
    return (
        f"দুঃখিত, এই মুহূর্তে {kb.get('coaching_name', 'আমাদের একাডেমি')}-এর নির্ধারিত তথ্যে আপনার প্রশ্নের সুনির্দিষ্ট উত্তর পাওয়া যায়নি। "
        f"{phone_note}\nঅনুগ্রহ করে নিচের ফর্মে আপনার নাম ও মোবাইল নম্বর দিন অথবা এখানেই লিখে পাঠান—আমাদের টিম শীঘ্রই যোগাযোগ করবে।"
    )


def generate_chatbot_reply(tenant, question):
    """
    Generate a strict tenant-isolated reply using ONLY that coaching center's KB.
    Returns (reply_text, is_answered).
    """
    kb = get_tenant_chatbot_kb(tenant)
    if not kb:
        return ("একাডেমির তথ্য পাওয়া যায়নি।", False)

    support_phone = kb.get("support_phone")
    if not kb.get("is_active", True):
        msg = "লাইভ অটো-সহায়ক সাময়িকভাবে বন্ধ আছে।"
        if support_phone:
            msg += f" প্রয়োজনে যোগাযোগ করুন: {support_phone}।"
        msg += " আপনার নাম ও মোবাইল নম্বর দিলে আমাদের টিম যোগাযোগ করবে।"
        return (msg, False)

    system_prompt = build_chatbot_system_prompt(kb)
    llm_reply = _call_llm_if_configured(system_prompt, question)
    if llm_reply:
        lower_reply = llm_reply.lower()
        missed = any(
            k in lower_reply
            for k in [
                "do not have that",
                "don't have that",
                "not available",
                "সুনির্দিষ্ট উত্তর",
                "জানা নেই",
                "তথ্য নেই",
            ]
        )
        return (llm_reply, not missed)

    # Deterministic strict KB matcher when no external LLM key is active
    q_lower = (question or "").lower()
    q_tokens = _extract_tokens(q_lower)

    # 1. Check Custom FAQs first (highest priority)
    best_faq = None
    best_score = 0
    for faq in kb.get("faqs") or []:
        fq_lower = faq["question"].lower()
        if fq_lower in q_lower or q_lower in fq_lower:
            return (faq["answer"], True)
        fq_tokens = _extract_tokens(fq_lower)
        overlap = len(q_tokens & fq_tokens)
        if overlap > best_score and overlap >= 2:
            best_score = overlap
            best_faq = faq
    if best_faq:
        return (best_faq["answer"], True)

    # 2. Check Profile & Catalog sections strictly
    if any(k in q_lower for k in ["কত বছর", "প্রতিষ্ঠিত", "অভিজ্ঞতা", "established", "experience", "পুরনো", "কবে"]):
        if kb.get("established_info"):
            return (kb["established_info"], True)

    if any(k in q_lower for k in ["ক্লাস", "পদ্ধতি", "লাইভ", "রেকর্ডেড", "ডাউট", "teaching", "live", "recorded", "doubt", "কিভাবে পড়ানো"]):
        if kb.get("teaching_style"):
            return (kb["teaching_style"], True)

    if any(k in q_lower for k in ["রেজাল্ট", "সাফল্য", "রিভিউ", "সফল", "result", "review", "success", "অর্জন"]):
        if kb.get("results_and_reviews"):
            return (kb["results_and_reviews"], True)

    if any(k in q_lower for k in ["কোর্স", "course", "ভর্তি", "ব্যাচ", "ফি", "fee", "price", "টাকা", "কত"]):
        parts = []
        if kb.get("courses_and_fees"):
            parts.append(kb["courses_and_fees"])
        if kb.get("courses"):
            lines = [f"• {c['title']} — {c['price']}" for c in kb["courses"][:6]]
            parts.append(f"{kb['coaching_name']}-এর চলমান কোর্সসমূহ:\n" + "\n".join(lines))
        if parts:
            return ("\n\n".join(parts), True)

    if any(k in q_lower for k in ["পরীক্ষা", "mcq", "মডেল", "exam", "টেস্ট", "রুটিন"]):
        if kb.get("exam_groups"):
            lines = [f"• {g['title']} ({g['price']})" for g in kb["exam_groups"][:6]]
            return (f"{kb['coaching_name']}-এর সক্রিয় MCQ ও মডেল টেস্টসমূহ:\n" + "\n".join(lines), True)

    if any(k in q_lower for k in ["বই", "book", "নোট", "পিডিএফ", "pdf", "লেকচার"]):
        if kb.get("books"):
            lines = [f"• {b['title']} ({b['price']})" for b in kb["books"][:5]]
            return (f"{kb['coaching_name']}-এর প্রকাশিত বইসমূহ:\n" + "\n".join(lines), True)

    if any(k in q_lower for k in ["যোগাযোগ", "নাম্বার", "ফোন", "নম্বর", "whatsapp", "ঠিকানা", "কোথায়", "contact", "address", "phone"]):
        parts = []
        if kb.get("support_phone"):
            parts.append(f"হেল্পলাইন / WhatsApp: {kb['support_phone']}")
        if kb.get("office_address"):
            parts.append(f"ঠিকানা: {kb['office_address']}")
        if parts:
            return ("\n".join(parts), True)

    if any(k in q_lower for k in ["সালাম", "হ্যালো", "hello", "hi", "assalamu", "কেমন"]):
        greeting = f"আসসালামু আলাইকুম! {kb['coaching_name']}-এ আপনাকে স্বাগতম।"
        if kb.get("courses_and_fees") or kb.get("courses"):
            greeting += " আমাদের কোর্স, ভর্তি ফি, পরীক্ষা বা ক্লাস পদ্ধতি সম্পর্কে যেকোনো প্রশ্ন করতে পারেন।"
        return (greeting, True)

    # 3. Never invent or guess: return strict unanswered fallback + trigger lead capture
    return (_build_unanswered_fallback(kb), False)
