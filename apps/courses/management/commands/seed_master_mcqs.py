import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils.text import slugify

from apps.courses.models import MasterMCQ, MCQCategory

DEFAULT_CATEGORIES = [
    ("Medical Admission (MBBS/BDS)", "medical-admission", "MBBS & BDS admission test preparation", 1),
    ("Engineering Admission (BUET/CKRUET)", "engineering-admission", "BUET, KUET, RUET, CUET & IUT admission prep", 2),
    ("Varsity 'A' Unit (Science)", "varsity-a-unit", "DU, JU, RU, CU & GST Science unit prep", 3),
    ("Varsity 'B' Unit (Humanities)", "varsity-b-unit", "Arts, Humanities & Law unit admission prep", 4),
    ("Varsity 'C' Unit (Business Studies)", "varsity-c-unit", "Business Studies & BBA admission prep", 5),
    ("Agriculture Cluster (Agri GST)", "agriculture-cluster", "Bangladesh Agricultural Universities cluster prep", 6),
    ("BSc in Nursing Admission", "bsc-nursing", "BSc in Nursing & Midwifery admission prep", 7),
    ("Diploma in Nursing & Midwifery", "diploma-nursing", "Diploma in Nursing Science & Midwifery prep", 8),
    ("BCS Preliminary", "bcs-preliminary", "BPSC BCS Preliminary exam preparation", 9),
    ("Primary Teacher Recruitment", "primary-teacher", "Govt Primary Assistant Teacher recruitment prep", 10),
    ("Bank Job Prep", "bank-job-prep", "Bangladesh Bank & Combined Govt/Private Bank prep", 11),
    ("SSC (Academic)", "ssc-academic", "Class 9-10 NCTB SSC academic board preparation", 12),
    ("HSC (Academic)", "hsc-academic", "Class 11-12 NCTB HSC academic board preparation", 13),
]

STARTER_MCQS = [
    # 1. Medical Admission
    {"category": "medical-admission", "subject": "Biology", "topic": "Cell & Genetics", "difficulty": "Easy",
     "question_text": "কোষের পাওয়ার হাউস (Powerhouse of Cell) বলা হয় কোন অঙ্গাণুকে?",
     "option_a": "রাইবোসোম", "option_b": "মাইটোকন্ড্রিয়া", "option_c": "লাইসোসোম", "option_d": "গলগি বডি",
     "correct_option": "B", "explanation": "মাইটোকন্ড্রিয়ায় ATP উৎপন্ন হয় বলে একে কোষের পাওয়ার হাউস বলে।"},
    {"category": "medical-admission", "subject": "Biology", "topic": "Human Physiology", "difficulty": "Medium",
     "question_text": "মানবদেহের সবচেয়ে বড় গ্রন্থি কোনটি?",
     "option_a": "অগ্ন্যাশয়", "option_b": "যকৃত", "option_c": "থাইরয়েড", "option_d": "পিটুইটারি",
     "correct_option": "B", "explanation": "যকৃত (Liver) মানবদেহের সর্ববৃহৎ গ্রন্থি।"},
    {"category": "medical-admission", "subject": "Chemistry", "topic": "Organic Chemistry", "difficulty": "Medium",
     "question_text": "রক্তের pH মান সাধারণত কত থাকে?",
     "option_a": "6.8 - 7.0", "option_b": "7.35 - 7.45", "option_c": "7.8 - 8.2", "option_d": "6.0 - 6.5",
     "correct_option": "B", "explanation": "স্বাভাবিক মানব রক্তের pH 7.35 থেকে 7.45 এর মধ্যে থাকে।"},
    {"category": "medical-admission", "subject": "Physics", "topic": "Optics", "difficulty": "Hard",
     "question_text": "স্বাভাবিক চোখের নিকট বিন্দু (Near Point) কত দূরত্বের হয়?",
     "option_a": "15 cm", "option_b": "25 cm", "option_c": "35 cm", "option_d": "50 cm",
     "correct_option": "B", "explanation": "স্বাভাবিক মানুষের চোখের স্পষ্ট দর্শনের ন্যূনতম দূরত্ব 25 cm।"},
    {"category": "medical-admission", "subject": "English", "topic": "Vocabulary", "difficulty": "Easy",
     "question_text": "What is the synonym of 'Benevolent'?",
     "option_a": "Cruel", "option_b": "Kind", "option_c": "Hostile", "option_d": "Selfish",
     "correct_option": "B", "explanation": "'Benevolent' means kind and generous."},

    # 2. Engineering Admission
    {"category": "engineering-admission", "subject": "Physics", "topic": "Mechanics", "difficulty": "Medium",
     "question_text": "একটি বস্তুকে v বেগে খাড়া উপরের দিকে নিক্ষেপ করলে সর্বোচ্চ উচ্চতায় উঠতে কত সময় লাগবে?",
     "option_a": "v/2g", "option_b": "v/g", "option_c": "2v/g", "option_d": "v²/2g",
     "correct_option": "B", "explanation": "v_final = v - gt => 0 = v - gt => t = v/g।"},
    {"category": "engineering-admission", "subject": "Higher Math", "topic": "Calculus", "difficulty": "Hard",
     "question_text": "d/dx (ln(sin x)) এর মান কত?",
     "option_a": "tan x", "option_b": "cot x", "option_c": "sec x", "option_d": "csc x",
     "correct_option": "B", "explanation": "d/dx(ln(sin x)) = (1/sin x) * cos x = cot x।"},
    {"category": "engineering-admission", "subject": "Chemistry", "topic": "Chemical Bonding", "difficulty": "Medium",
     "question_text": "CH4 অণুতে কার্বনের সংকরায়ণ (Hybridization) কী ধরনের?",
     "option_a": "sp", "option_b": "sp2", "option_c": "sp3", "option_d": "dsp2",
     "correct_option": "C", "explanation": "মিথেন (CH4) অণুতে কার্বনের চারটি সিগমা বন্ধন থাকায় এটি sp3 সংকরিত।"},
    {"category": "engineering-admission", "subject": "Physics", "topic": "Electricity", "difficulty": "Easy",
     "question_text": "রোধের SI একক কী?",
     "option_a": "Volt", "option_b": "Ampere", "option_c": "Ohm", "option_d": "Watt",
     "correct_option": "C", "explanation": "বৈদ্যুতিক রোধের SI একক হলো ওহম (Ohm)।"},
    {"category": "engineering-admission", "subject": "Higher Math", "topic": "Vectors", "difficulty": "Medium",
     "question_text": "দুটি ভেক্টর পরস্পর লম্ব হলে তাদের ডট গুণফল (Dot Product) কত?",
     "option_a": "1", "option_b": "0", "option_c": "-1", "option_d": "অসীম",
     "correct_option": "B", "explanation": "A·B = AB cos(90°) = 0।"},

    # 3. Varsity 'A' Unit
    {"category": "varsity-a-unit", "subject": "Physics", "topic": "Thermodynamics", "difficulty": "Easy",
     "question_text": "পরম শূন্য তাপমাত্রা (Absolute Zero) কত?",
     "option_a": "0°C", "option_b": "-273.15°C", "option_c": "-100°C", "option_d": "273 K",
     "correct_option": "B", "explanation": "0 K বা -273.15°C কে পরম শূন্য তাপমাত্রা বলে।"},
    {"category": "varsity-a-unit", "subject": "Chemistry", "topic": "Periodic Table", "difficulty": "Medium",
     "question_text": "সবচেয়ে তড়িৎ ঋণাত্মক (Electronegative) মৌল কোনটি?",
     "option_a": "অক্সিজেন", "option_b": "ফ্লোরিন", "option_c": "ক্লোরিন", "option_d": "নাইট্রোজেন",
     "correct_option": "B", "explanation": "ফ্লোরিন (F)-এর তড়িৎ ঋণাত্মকতা সর্বাধিক (4.0)।"},
    {"category": "varsity-a-unit", "subject": "Biology", "topic": "Botany", "difficulty": "Easy",
     "question_text": "সালোকসংশ্লেষণ প্রক্রিয়ায় কোন গ্যাস নির্গত হয়?",
     "option_a": "কার্বন ডাই অক্সাইড", "option_b": "অক্সিজেন", "option_c": "নাইট্রোজেন", "option_d": "হাইড্রোজেন",
     "correct_option": "B", "explanation": "সালোকসংশ্লেষণে উদ্ভিদ অক্সিজেন (O2) ত্যাগ করে।"},
    {"category": "varsity-a-unit", "subject": "Higher Math", "topic": "Matrices", "difficulty": "Medium",
     "question_text": "একটি অভেদক ম্যাট্রিক্সের (Identity Matrix) নির্ণায়ক মান কত?",
     "option_a": "0", "option_b": "1", "option_c": "-1", "option_d": "n",
     "correct_option": "B", "explanation": "যেকোনো ক্রমের অভেদক ম্যাট্রিক্সের নির্ণায়ক মান সর্বদা 1।"},
    {"category": "varsity-a-unit", "subject": "Bangla", "topic": "Grammar", "difficulty": "Easy",
     "question_text": "'সন্ধি' বাংলা ব্যাকরণের কোন অংশে আলোচিত হয়?",
     "option_a": "ধ্বনিতত্ত্ব", "option_b": "রূপতত্ত্ব", "option_c": "বাক্যতত্ত্ব", "option_d": "অর্থতত্ত্ব",
     "correct_option": "A", "explanation": "সন্ধি ধ্বনিতত্ত্বের আলোচ্য বিষয়।"},

    # 4. Varsity 'B' Unit
    {"category": "varsity-b-unit", "subject": "Bangla", "topic": "Literature", "difficulty": "Easy",
     "question_text": "'সোনার তরী' কবিতাটি কোন ছন্দে রচিত?",
     "option_a": "অক্ষরবৃত্ত", "option_b": "মাত্রাবৃত্ত", "option_c": "স্বরবৃত্ত", "option_d": "মুক্তক",
     "correct_option": "B", "explanation": "রবীন্দ্রনাথ ঠাকুরের 'সোনার তরী' কবিতাটি মাত্রাবৃত্ত ছন্দে রচিত।"},
    {"category": "varsity-b-unit", "subject": "English", "topic": "Grammar", "difficulty": "Medium",
     "question_text": "Choose the correct sentence:",
     "option_a": "He insisted me to go.", "option_b": "He insisted on my going.", "option_c": "He insisted for going.", "option_d": "He insisted that I going.",
     "correct_option": "B", "explanation": "'Insist' takes the preposition 'on' followed by a gerund."},
    {"category": "varsity-b-unit", "subject": "General Knowledge", "topic": "Bangladesh Affairs", "difficulty": "Easy",
     "question_text": "বাংলাদেশের সংবিধান কত তারিখে কার্যকর হয়?",
     "option_a": "৪ নভেম্বর ১৯৭২", "option_b": "১৬ ডিসেম্বর ১৯৭২", "option_c": "২৬ মার্চ ১৯৭২", "option_d": "১০ এপ্রিল ১৯৭১",
     "correct_option": "B", "explanation": "১৬ ডিসেম্বর ১৯৭২ থেকে বাংলাদেশের সংবিধান কার্যকর হয়।"},
    {"category": "varsity-b-unit", "subject": "General Knowledge", "topic": "International", "difficulty": "Medium",
     "question_text": "জাতিসংঘের বর্তমান সদর দপ্তর কোথায় অবস্থিত?",
     "option_a": "জেনেভা", "option_b": "নিউইয়র্ক", "option_c": "প্যারিস", "option_d": "ভিয়েনা",
     "correct_option": "B", "explanation": "জাতিসংঘের সদর দপ্তর যুক্তরাষ্ট্রের নিউইয়র্কে অবস্থিত।"},
    {"category": "varsity-b-unit", "subject": "Bangla", "topic": "Grammar", "difficulty": "Hard",
     "question_text": "'আকাশকুসুম' বাগধারাটির অর্থ কী?",
     "option_a": "বিরল বস্তু", "option_b": "অসম্ভব কল্পনা", "option_c": "সুন্দর দৃশ্য", "option_d": "ক্ষীণ আশা",
     "correct_option": "B", "explanation": "'আকাশকুসুম' অর্থ অলীক বা অসম্ভব কল্পনা।"},

    # 5. Varsity 'C' Unit
    {"category": "varsity-c-unit", "subject": "Accounting", "topic": "Fundamentals", "difficulty": "Easy",
     "question_text": "হিসাববিজ্ঞানের মূল সমীকরণ কোনটি?",
     "option_a": "A = L - OE", "option_b": "A = L + OE", "option_c": "L = A + OE", "option_d": "OE = A + L",
     "correct_option": "B", "explanation": "Assets = Liabilities + Owner's Equity (A = L + OE)।"},
    {"category": "varsity-c-unit", "subject": "Finance", "topic": "Time Value of Money", "difficulty": "Medium",
     "question_text": "Rule of 72 ব্যবহার করে কী নির্ণয় করা হয়?",
     "option_a": "মুদ্রাস্ফীতি", "option_b": "টাকা দ্বিগুণ হওয়ার সময়", "option_c": "সুদের হার", "option_d": "নিট মুনাফা",
     "correct_option": "B", "explanation": "Rule of 72 দিয়ে বিনিয়োগ দ্বিগুণ হতে কত বছর লাগবে তা বের করা হয়।"},
    {"category": "varsity-c-unit", "subject": "Management", "topic": "Principles", "difficulty": "Easy",
     "question_text": "আধুনিক ব্যবস্থাপনার জনক কে?",
     "option_a": "এফ. ডব্লিউ. টেইলর", "option_b": "হেনরি ফেয়ল", "option_c": "ম্যাক্স ওয়েবার", "option_d": "এল্টন মেয়ো",
     "correct_option": "B", "explanation": "হেনরি ফেয়ল (Henri Fayol) আধুনিক ব্যবস্থাপনার জনক।"},
    {"category": "varsity-c-unit", "subject": "Marketing", "topic": "Marketing Mix", "difficulty": "Medium",
     "question_text": "মার্কেটিং মিক্সের 4P-এর অন্তর্ভুক্ত নয় কোনটি?",
     "option_a": "Product", "option_b": "Price", "option_c": "People", "option_d": "Promotion",
     "correct_option": "C", "explanation": "4P হলো Product, Price, Place, Promotion।"},
    {"category": "varsity-c-unit", "subject": "English", "topic": "Prepositions", "difficulty": "Medium",
     "question_text": "The company deals ___ electronic goods.",
     "option_a": "with", "option_b": "in", "option_c": "at", "option_d": "on",
     "correct_option": "B", "explanation": "ব্যবসা করা অর্থে 'deal in' ব্যবহৃত হয়।"},

    # 6. Agriculture Cluster
    {"category": "agriculture-cluster", "subject": "Biology", "topic": "Plant Physiology", "difficulty": "Easy",
     "question_text": "ধানের বৈজ্ঞানিক নাম কী?",
     "option_a": "Triticum aestivum", "option_b": "Oryza sativa", "option_c": "Zea mays", "option_d": "Corchorus capsularis",
     "correct_option": "B", "explanation": "ধানের বৈজ্ঞানিক নাম Oryza sativa।"},
    {"category": "agriculture-cluster", "subject": "Chemistry", "topic": "Fertilizers", "difficulty": "Medium",
     "question_text": "ইউরিয়া সারে শতকরা কত ভাগ নাইট্রোজেন থাকে?",
     "option_a": "26%", "option_b": "46%", "option_c": "36%", "option_d": "56%",
     "correct_option": "B", "explanation": "ইউরিয়া সারে প্রায় ৪৬% নাইট্রোজেন থাকে।"},
    {"category": "agriculture-cluster", "subject": "Biology", "topic": "Genetics", "difficulty": "Medium",
     "question_text": "বংশগতির জনক বলা হয় কাকে?",
     "option_a": "চার্লস ডারউইন", "option_b": "গ্রেগর জোহান মেন্ডেল", "option_c": "ল্যামার্ক", "option_d": "হুগো দ্য ভ্রিস",
     "correct_option": "B", "explanation": "গ্রেগর মেন্ডেল বংশগতির সূত্রসমূহ আবিষ্কার করেন।"},
    {"category": "agriculture-cluster", "subject": "Physics", "topic": "Units", "difficulty": "Easy",
     "question_text": "কাজের SI একক কী?",
     "option_a": "নিউটন", "option_b": "জুল", "option_c": "ওয়াট", "option_d": "প্যাসকেল",
     "correct_option": "B", "explanation": "কাজ ও শক্তির SI একক হলো জুল (Joule)।"},
    {"category": "agriculture-cluster", "subject": "English", "topic": "Tense", "difficulty": "Easy",
     "question_text": "It has been raining ___ morning.",
     "option_a": "for", "option_b": "since", "option_c": "from", "option_d": "at",
     "correct_option": "B", "explanation": "Point of time বোঝাতে 'since' ব্যবহৃত হয়।"},

    # 7. BSc in Nursing
    {"category": "bsc-nursing", "subject": "Biology", "topic": "Human Anatomy", "difficulty": "Easy",
     "question_text": "মানবদেহে মোট কয়টি হাড় রয়েছে?",
     "option_a": "২০২টি", "option_b": "২০৬টি", "option_c": "২১০টি", "option_d": "২১২টি",
     "correct_option": "B", "explanation": "একজন প্রাপ্তবয়স্ক মানুষের দেহে ২০৬টি অস্থি থাকে।"},
    {"category": "bsc-nursing", "subject": "Biology", "topic": "Vitamins", "difficulty": "Easy",
     "question_text": "কোন ভিটামিনের অভাবে রাতকানা রোগ হয়?",
     "option_a": "ভিটামিন সি", "option_b": "ভিটামিন এ", "option_c": "ভিটামিন ডি", "option_d": "ভিটামিন কে",
     "correct_option": "B", "explanation": "ভিটামিন-এ (Retinol)-এর অভাবে রাতকানা রোগ হয়।"},
    {"category": "bsc-nursing", "subject": "General Knowledge", "topic": "Nursing History", "difficulty": "Easy",
     "question_text": "আধুনিক নার্সিংয়ের প্রবর্তক কে?",
     "option_a": "মাদার তেরেসা", "option_b": "ফ্লোরেন্স নাইটিঙ্গেল", "option_c": "মাদাম কুরি", "option_d": "হেলেন কেলার",
     "correct_option": "B", "explanation": "ফ্লোরেন্স নাইটিঙ্গেলকে 'Lady with the Lamp' ও আধুনিক নার্সিংয়ের জনক বলা হয়।"},
    {"category": "bsc-nursing", "subject": "Chemistry", "topic": "Water & Solutions", "difficulty": "Medium",
     "question_text": "বিশুদ্ধ পানির pH কত?",
     "option_a": "5", "option_b": "7", "option_c": "9", "option_d": "14",
     "correct_option": "B", "explanation": "বিশুদ্ধ পানি নিরপেক্ষ, এর pH মান 7।"},
    {"category": "bsc-nursing", "subject": "Bangla", "topic": "Spelling", "difficulty": "Medium",
     "question_text": "কোন বানানটি শুদ্ধ?",
     "option_a": "মুমুর্ষু", "option_b": "মুমূর্ষু", "option_c": "মূমুর্ষু", "option_d": "মুমুর্ষূ",
     "correct_option": "B", "explanation": "শুদ্ধ বানান হলো 'মুমূর্ষু'।"},

    # 8. Diploma in Nursing & Midwifery
    {"category": "diploma-nursing", "subject": "General Science", "topic": "Disease & Health", "difficulty": "Easy",
     "question_text": "স্বাভাবিক প্রাপ্তবয়স্ক মানুষের রক্তচাপ (Blood Pressure) কত?",
     "option_a": "100/60 mmHg", "option_b": "120/80 mmHg", "option_c": "140/90 mmHg", "option_d": "160/100 mmHg",
     "correct_option": "B", "explanation": "স্বাভাবিক রক্তচাপ 120/80 mmHg।"},
    {"category": "diploma-nursing", "subject": "General Science", "topic": "Blood", "difficulty": "Easy",
     "question_text": "কোন গ্রুপের রক্তকে সর্বজনীন দাতা (Universal Donor) বলা হয়?",
     "option_a": "AB+", "option_b": "O-", "option_c": "A+", "option_d": "B+",
     "correct_option": "B", "explanation": "O নেগেটিভ (O-) রক্তকে সর্বজনীন দাতা বলা হয়।"},
    {"category": "diploma-nursing", "subject": "General Math", "topic": "Percentage", "difficulty": "Easy",
     "question_text": "৫০০ টাকার ২০% কত টাকা?",
     "option_a": "৫০ টাকা", "option_b": "১০০ টাকা", "option_c": "১৫০ টাকা", "option_d": "২০০ টাকা",
     "correct_option": "B", "explanation": "৫০০ × (২০/১০০) = ১০০ টাকা।"},
    {"category": "diploma-nursing", "subject": "English", "topic": "Articles", "difficulty": "Easy",
     "question_text": "He is ___ honest man.",
     "option_a": "a", "option_b": "an", "option_c": "the", "option_d": "no article",
     "correct_option": "B", "explanation": "'honest'-এ 'h' অনুচ্চারিত থাকায় স্বরধ্বনির আগে 'an' বসে।"},
    {"category": "diploma-nursing", "subject": "Bangla", "topic": "Proverbs", "difficulty": "Easy",
     "question_text": "'অরণ্যে রোদন' বাগধারাটির অর্থ কী?",
     "option_a": "জঙ্গলে কান্না", "option_b": "নিষ্ফল আবেদন", "option_c": "ভয় পাওয়া", "option_d": "গোপন কথা",
     "correct_option": "B", "explanation": "বৃথা চেষ্টা বা নিষ্ফল আবেদন অর্থে 'অরণ্যে রোদন' ব্যবহৃত হয়।"},

    # 9. BCS Preliminary
    {"category": "bcs-preliminary", "subject": "Bangladesh Affairs", "difficulty": "Easy", "topic": "Liberation War",
     "question_text": "মুক্তিযুদ্ধের সময় বাংলাদেশকে কয়টি সেক্টরে ভাগ করা হয়েছিল?",
     "option_a": "৯টি", "option_b": "১১টি", "option_c": "১২টি", "option_d": "১৪টি",
     "correct_option": "B", "explanation": "১৯৭১ সালের মুক্তিযুদ্ধে বাংলাদেশকে ১১টি সেক্টরে বিভক্ত করা হয়।"},
    {"category": "bcs-preliminary", "subject": "Bangla Literature", "topic": "Medieval & Modern", "difficulty": "Medium",
     "question_text": "বাংলা সাহিত্যের প্রাচীনতম নিদর্শন কোনটি?",
     "option_a": "শ্রীকৃষ্ণকীর্তন", "option_b": "চর্যাপদ", "option_c": "মৈমনসিংহ গীতিকা", "option_d": "পদ্মাবতী",
     "correct_option": "B", "explanation": "চর্যাপদ বাংলা ভাষা ও সাহিত্যের প্রাচীনতম নিদর্শন।"},
    {"category": "bcs-preliminary", "subject": "International Affairs", "topic": "Organizations", "difficulty": "Medium",
     "question_text": "SAARC-এর সদর দপ্তর কোথায় অবস্থিত?",
     "option_a": "ঢাকা", "option_b": "কাঠমান্ডু", "option_c": "নয়াদিল্লি", "option_d": "কলম্বো",
     "correct_option": "B", "explanation": "সার্কের সদর দপ্তর নেপালের কাঠমান্ডুতে অবস্থিত।"},
    {"category": "bcs-preliminary", "subject": "Computer & ICT", "topic": "Networking", "difficulty": "Easy",
     "question_text": "HTTP এর পূর্ণরূপ কী?",
     "option_a": "Hyper Text Transfer Protocol", "option_b": "High Text Transfer Protocol", "option_c": "Hyperlink Text Test Protocol", "option_d": "Hyper Text Transmission Process",
     "correct_option": "A", "explanation": "HTTP = Hyper Text Transfer Protocol।"},
    {"category": "bcs-preliminary", "subject": "Mental Ability", "topic": "Series", "difficulty": "Medium",
     "question_text": "ধারাটির পরবর্তী সংখ্যা কত: 2, 6, 12, 20, 30, ...?",
     "option_a": "40", "option_b": "42", "option_c": "44", "option_d": "46",
     "correct_option": "B", "explanation": "পার্থক্যগুলো যথাক্রমে 4, 6, 8, 10, 12। সুতরাং 30 + 12 = 42।"},

    # 10. Primary Teacher Recruitment
    {"category": "primary-teacher", "subject": "Bangla", "topic": "Grammar", "difficulty": "Easy",
     "question_text": "'সূর্য' এর প্রতিশব্দ কোনটি?",
     "option_a": "শশী", "option_b": "সবিতা", "option_c": "অবনী", "option_d": "সিন্ধু",
     "correct_option": "B", "explanation": "সবিতা, রবি, দিবাকর সূর্যের প্রতিশব্দ।"},
    {"category": "primary-teacher", "subject": "Math", "topic": "Arithmetic", "difficulty": "Easy",
     "question_text": "১ থেকে ১০ পর্যন্ত মৌলিক সংখ্যা কয়টি?",
     "option_a": "৩টি", "option_b": "৪টি", "option_c": "৫টি", "option_d": "৬টি",
     "correct_option": "B", "explanation": "২, ৩, ৫, ৭ — মোট ৪টি মৌলিক সংখ্যা।"},
    {"category": "primary-teacher", "subject": "English", "topic": "Voice Change", "difficulty": "Medium",
     "question_text": "Passive form of 'Do the work' is:",
     "option_a": "The work is done.", "option_b": "Let the work be done.", "option_c": "Let work done.", "option_d": "You do the work.",
     "correct_option": "B", "explanation": "Imperative sentence-এর passive structure: Let + object + be + V3।"},
    {"category": "primary-teacher", "subject": "General Knowledge", "topic": "Geography", "difficulty": "Easy",
     "question_text": "বাংলাদেশের বৃহত্তম জেলা কোনটি (আয়তনে)?",
     "option_a": "চট্টগ্রাম", "option_b": "রাঙামাটি", "option_c": "ময়মনসিংহ", "option_d": "দিনাজপুর",
     "correct_option": "B", "explanation": "আয়তনে বাংলাদেশের বৃহত্তম জেলা রাঙামাটি।"},
    {"category": "primary-teacher", "subject": "Math", "topic": "Geometry", "difficulty": "Easy",
     "question_text": "ত্রিভুজের তিন কোণের সমষ্টি কত ডিগ্রি?",
     "option_a": "৯০°", "option_b": "১৮০°", "option_c": "২৭০°", "option_d": "৩৬০°",
     "correct_option": "B", "explanation": "যেকোনো ত্রিভুজের তিন কোণের সমষ্টি ১৮০°।"},

    # 11. Bank Job Prep
    {"category": "bank-job-prep", "subject": "Math", "topic": "Profit & Loss", "difficulty": "Medium",
     "question_text": "একটি পণ্য ৪০০ টাকায় কিনে ৪৮০ টাকায় বিক্রি করলে শতকরা কত লাভ হবে?",
     "option_a": "১৫%", "option_b": "২০%", "option_c": "২৫%", "option_d": "৩০%",
     "correct_option": "B", "explanation": "লাভ = ৮০ টাকা। শতকরা লাভ = (৮০/৪০০)×১০০ = ২০%।"},
    {"category": "bank-job-prep", "subject": "English", "topic": "Idioms", "difficulty": "Medium",
     "question_text": "'Once in a blue moon' means:",
     "option_a": "Very frequently", "option_b": "Very rarely", "option_c": "Every night", "option_d": "Always",
     "correct_option": "B", "explanation": "'Once in a blue moon' means something that happens very rarely."},
    {"category": "bank-job-prep", "subject": "Banking & Economy", "topic": "Central Bank", "difficulty": "Easy",
     "question_text": "বাংলাদেশের কেন্দ্রীয় ব্যাংকের নাম কী?",
     "option_a": "সোনালী ব্যাংক", "option_b": "বাংলাদেশ ব্যাংক", "option_c": "জনতা ব্যাংক", "option_d": "অগ্রণী ব্যাংক",
     "correct_option": "B", "explanation": "বাংলাদেশ ব্যাংক বাংলাদেশের কেন্দ্রীয় ব্যাংক।"},
    {"category": "bank-job-prep", "subject": "Computer & ICT", "topic": "Database", "difficulty": "Medium",
     "question_text": "Which key uniquely identifies a record in a database table?",
     "option_a": "Foreign Key", "option_b": "Primary Key", "option_c": "Candidate Key", "option_d": "Composite Key",
     "correct_option": "B", "explanation": "A Primary Key uniquely identifies each row in a relational table."},
    {"category": "bank-job-prep", "subject": "Analytical Ability", "topic": "Ratio", "difficulty": "Hard",
     "question_text": "If A:B = 2:3 and B:C = 4:5, what is A:B:C?",
     "option_a": "6:12:15", "option_b": "8:12:15", "option_c": "8:10:15", "option_d": "4:6:10",
     "correct_option": "B", "explanation": "Multiply first by 4 (8:12) and second by 3 (12:15) => 8:12:15."},

    # 12. SSC (Academic)
    {"category": "ssc-academic", "subject": "Physics", "topic": "Motion", "difficulty": "Easy",
     "question_text": "ত্বরণের মাত্রা সমীকরণ কোনটি?",
     "option_a": "LT^-1", "option_b": "LT^-2", "option_c": "MLT^-2", "option_d": "L^2T^-2",
     "correct_option": "B", "explanation": "ত্বরণ = বেগ/সময়, যার মাত্রা LT^-2।"},
    {"category": "ssc-academic", "subject": "Chemistry", "topic": "Matter", "difficulty": "Easy",
     "question_text": "পানির রাসায়নিক সংকেত কী?",
     "option_a": "HO2", "option_b": "H2O", "option_c": "H2O2", "option_d": "OH",
     "correct_option": "B", "explanation": "পানির রাসায়নিক সংকেত H2O।"},
    {"category": "ssc-academic", "subject": "General Math", "topic": "Algebra", "difficulty": "Easy",
     "question_text": "(a + b)^2 - (a - b)^2 সমান কত?",
     "option_a": "2ab", "option_b": "4ab", "option_c": "2(a^2+b^2)", "option_d": "a^2-b^2",
     "correct_option": "B", "explanation": "বীজগণিতের সূত্রানুযায়ী (a+b)^2 - (a-b)^2 = 4ab।"},
    {"category": "ssc-academic", "subject": "Biology", "topic": "Cell", "difficulty": "Easy",
     "question_text": "জীবদেহের গঠন ও কাজের একক কী?",
     "option_a": "টিস্যু", "option_b": "কোষ", "option_c": "অঙ্গ", "option_d": "নিউক্লিয়াস",
     "correct_option": "B", "explanation": "কোষ (Cell) হলো জীবদেহের গঠন ও কার্যের একক।"},
    {"category": "ssc-academic", "subject": "ICT", "topic": "Hardware", "difficulty": "Easy",
     "question_text": "CPU-এর পূর্ণরূপ কী?",
     "option_a": "Central Process Unit", "option_b": "Central Processing Unit", "option_c": "Computer Personal Unit", "option_d": "Control Processing Unit",
     "correct_option": "B", "explanation": "CPU = Central Processing Unit।"},

    # 13. HSC (Academic)
    {"category": "hsc-academic", "subject": "ICT", "topic": "Number System", "difficulty": "Easy",
     "question_text": "বাইনারি সংখ্যা পদ্ধতির ভিত্তি (Base) কত?",
     "option_a": "৮", "option_b": "২", "option_c": "১০", "option_d": "১৬",
     "correct_option": "B", "explanation": "বাইনারি সংখ্যা পদ্ধতিতে ০ এবং ১ — মোট ২টি অঙ্ক থাকে।"},
    {"category": "hsc-academic", "subject": "ICT", "topic": "Logic Gates", "difficulty": "Medium",
     "question_text": "কোন গেটগুলোকে সার্বজনীন গেট (Universal Gate) বলা হয়?",
     "option_a": "AND ও OR", "option_b": "NAND ও NOR", "option_c": "XOR ও XNOR", "option_d": "NOT ও AND",
     "correct_option": "B", "explanation": "NAND এবং NOR গেট দিয়ে সব মৌলিক গেট তৈরি করা যায়।"},
    {"category": "hsc-academic", "subject": "Physics", "topic": "Wave & Sound", "difficulty": "Medium",
     "question_text": "শূন্য মাধ্যমে আলোর বেগ কত?",
     "option_a": "3×10^6 m/s", "option_b": "3×10^8 m/s", "option_c": "3×10^10 m/s", "option_d": "3×10^5 m/s",
     "correct_option": "B", "explanation": "শূন্য মাধ্যমে আলোর বেগ c = 3×10^8 m/s।"},
    {"category": "hsc-academic", "subject": "Chemistry", "topic": "pH & Acids", "difficulty": "Medium",
     "question_text": "0.01 M HCl দ্রবণের pH মান কত?",
     "option_a": "1", "option_b": "2", "option_c": "3", "option_d": "12",
     "correct_option": "B", "explanation": "pH = -log(0.01) = -log(10^-2) = 2।"},
    {"category": "hsc-academic", "subject": "Bangla", "topic": "Prose", "difficulty": "Easy",
     "question_text": "'অপরিচিতা' গল্পের রচয়িতা কে?",
     "option_a": "কাজী নজরুল ইসলাম", "option_b": "রবীন্দ্রনাথ ঠাকুর", "option_c": "শরৎচন্দ্র চট্টোপাধ্যায়", "option_d": "বিভূতিভূষণ বন্দ্যোপাধ্যায়",
     "correct_option": "B", "explanation": "'অপরিচিতা' রবীন্দ্রনাথ ঠাকুরের একটি বিখ্যাত ছোটগল্প।"},
]


class Command(BaseCommand):
    help = "Seed global MCQCategory and MasterMCQ bank (supports optional --file JSON)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            type=str,
            default="",
            help="Optional path to a JSON file containing a list of MCQs.",
        )
        parser.add_argument(
            "--per-category",
            type=int,
            default=500,
            help="Number of MCQs to seed per category when no --file is given (default: 500).",
        )

    def handle(self, *args, **options):
        cat_map = {}
        for name, slug, desc, order in DEFAULT_CATEGORIES:
            cat, _ = MCQCategory.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "description": desc, "order": order, "is_active": True},
            )
            cat_map[slug] = cat
            cat_map[name.lower()] = cat

        json_path = options.get("file", "").strip()
        if json_path:
            p = Path(json_path)
            if not p.exists():
                self.stderr.write(self.style.ERROR(f"File not found: {json_path}"))
                return
            items = json.loads(p.read_text(encoding="utf-8"))
        else:
            from apps.courses.master_bank_generator import generate_500_per_category

            per_cat = max(5, int(options.get("per_category") or 500))
            items = list(STARTER_MCQS)
            for _, slug, _, _ in DEFAULT_CATEGORIES:
                existing_in_cat = sum(1 for x in items if x.get("category") == slug)
                need = max(0, per_cat - existing_in_cat)
                if need > 0:
                    gen_items = generate_500_per_category(slug, per_category=per_cat)
                    for g in gen_items:
                        g["category"] = slug
                        items.append(g)

        existing_pairs = set(
            MasterMCQ.objects.values_list("category_id", "question_text")
        )
        to_create = []
        skipped = 0

        for item in items:
            cat_key = (item.get("category") or item.get("category_slug") or "").strip()
            cat = cat_map.get(cat_key) or cat_map.get(cat_key.lower())
            if not cat and cat_key:
                cat, _ = MCQCategory.objects.get_or_create(
                    slug=slugify(cat_key) or "general",
                    defaults={"name": cat_key, "is_active": True},
                )
                cat_map[cat_key] = cat
                cat_map[cat_key.lower()] = cat
            if not cat:
                skipped += 1
                continue

            q_text = (item.get("question_text") or "").strip()
            if not q_text or (cat.id, q_text) in existing_pairs:
                skipped += 1
                continue

            existing_pairs.add((cat.id, q_text))
            diff = (item.get("difficulty") or "Medium").strip().title()
            if diff not in ("Easy", "Medium", "Hard"):
                diff = "Medium"
            corr = (item.get("correct_option") or "A").strip().upper()[:1]
            if corr not in ("A", "B", "C", "D"):
                corr = "A"

            to_create.append(
                MasterMCQ(
                    category=cat,
                    subject=(item.get("subject") or "General").strip()[:120],
                    topic=(item.get("topic") or "").strip()[:160],
                    question_text=q_text,
                    option_a=(item.get("option_a") or "").strip()[:500],
                    option_b=(item.get("option_b") or "").strip()[:500],
                    option_c=(item.get("option_c") or "").strip()[:500],
                    option_d=(item.get("option_d") or "").strip()[:500],
                    correct_option=corr,
                    explanation=(item.get("explanation") or "").strip(),
                    difficulty=diff,
                )
            )

        if to_create:
            MasterMCQ.objects.bulk_create(to_create, batch_size=500)
            MasterMCQ.bump_cache_version()

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(to_create)} MasterMCQs across {len(DEFAULT_CATEGORIES)} categories (skipped {skipped} duplicates/invalid)."
            )
        )
