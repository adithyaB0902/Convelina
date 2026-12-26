"""Turns a spoken or typed question in Tamil, Hindi, Telugu, Kannada or Bengali into one plain English
question, by spotting the document and the topic. Word lists need review by native speakers."""
import re

SCRIPTS = re.compile(r"[\u0900-\u097F\u0980-\u09FF\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF]")
DOCS = {
    "aadhaar": ["ஆதார்", "आधार", "ఆధార్", "ಆಧಾರ್", "আধার"],
    "pan": ["பான்", "पैन", "పాన్", "ಪ್ಯಾನ್", "প্যান"],
    "passport": ["பாஸ்போர்ட்", "கடவுச்சீட்டு", "पासपोर्ट", "పాస్‌పోర్ట్", "ಪಾಸ್‌ಪೋರ್ಟ್", "পাসপোর্ট"],
    "voter id": ["வாக்காளர்", "मतदाता", "वोटर", "ఓటర్", "ఓటరు", "ಮತದಾರ", "ವೋಟರ್", "ভোটার"],
    "ration card": ["ரேஷன்", "குடும்ப அட்டை", "राशन", "రేషన్", "ಪಡಿತರ", "ರೇಷನ್", "রেশন"],
    "birth certificate": ["பிறப்புச் சான்றிதழ்", "பிறப்பு சான்றிதழ்", "जन्म प्रमाण", "జనన ధృవీకరణ", "ಜನನ ಪ್ರಮಾಣ", "জন্ম সনদ", "জন্ম শংসাপত্র"],
}
FIELDS = {
    "date of birth": ["பிறந்த தேதி", "जन्म तिथि", "जन्मतिथि", "పుట్టిన తేదీ", "ಹುಟ್ಟಿದ ದಿನಾಂಕ", "ಜನ್ಮ ದಿನಾಂಕ", "জন্ম তারিখ"],
    "name": ["பெயர்", "பெயரை", "नाम", "పేరు", "ಹೆಸರು", "ಹೆಸರ", "নাম"],
}
FIX = ["திருத்த", "மாற்ற", "தவறு", "पिழை", "सुधार", "बदल", "गलत", "సరిచేయ", "మార్చ", "తప్పు",
       "ತಿದ್ದ", "ಬದಲಾ", "ತಪ್ಪ", "সংশোধন", "পরিবর্তন", "ভুল"]

def to_english(question):
    """Returns the English question, the input unchanged if it has no Indian script, or None if not understood."""
    if not SCRIPTS.search(question): return question
    q = question
    # longest phrases first, so "birth certificate" is not also read as something else
    doc = next((d for d in ("birth certificate", "ration card", "voter id", "passport", "aadhaar", "pan")
                if any(w in q for w in DOCS[d])), None)
    if doc is None: return None
    for w in DOCS[doc]: q = q.replace(w, " ")
    field = next((f for f in FIELDS if any(w in q for w in FIELDS[f])), None)
    if not field and not any(w in q for w in FIX): return None
    return f"how do I correct my {field or 'name'} in {doc}"
