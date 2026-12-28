"""Greetings and pleasantries in "Check the facts": answered politely, without searching the memories.

A line counts only when every word in it is small talk, so "how are you related to Ramesh?"
is still treated as a question about their life.
"""

from __future__ import annotations

import re

_WORDS = lambda text: set(text.split())  # noqa: E731

_KINDS: dict[str, tuple[set[str], dict[str, str]]] = {
    "who": (
        {"who are you", "what are you", "aap kaun ho", "aap kaun hain", "tum kaun ho", "आप कौन हो", "आप कौन हैं", "तुम कौन हो"},
        {
            "en": "I'm an AI assistant for {name}'s memory archive, not {name}. I answer from the memories you have approved.",
            "hi": "मैं {name} की यादों के संग्रह का AI सहायक हूँ, {name} नहीं। मैं आपकी स्वीकृत यादों से जवाब देता हूँ।",
            "bn": "আমি {name}-এর স্মৃতি সংগ্রহের একটি AI সহায়ক, {name} নই। আপনি যে স্মৃতিগুলো অনুমোদন করেছেন, সেগুলো থেকেই আমি উত্তর দিই।",
            "ta": "நான் {name}-இன் நினைவுத் தொகுப்பிற்கான AI உதவியாளர், {name} அல்ல. நீங்கள் அங்கீகரித்த நினைவுகளிலிருந்து பதிலளிக்கிறேன்.",
            "te": "నేను {name} జ్ఞాపకాల ఆర్కైవ్ కోసం ఉన్న AI సహాయకుడిని, {name} ను కాను. మీరు ఆమోదించిన జ్ఞాపకాల నుంచే సమాధానం ఇస్తాను.",
            "mr": "मी {name} यांच्या आठवणींच्या संग्रहाचा AI सहाय्यक आहे, {name} नाही. तुम्ही मंजूर केलेल्या आठवणींतून मी उत्तर देतो.",
            "gu": "હું {name} ની યાદોના સંગ્રહનો AI સહાયક છું, {name} નથી. તમે મંજૂર કરેલી યાદોમાંથી જ હું જવાબ આપું છું.",
            "kn": "ನಾನು {name} ಅವರ ನೆನಪುಗಳ ಸಂಗ್ರಹದ AI ಸಹಾಯಕ, {name} ಅಲ್ಲ. ನೀವು ಅನುಮೋದಿಸಿದ ನೆನಪುಗಳಿಂದ ಉತ್ತರಿಸುತ್ತೇನೆ.",
            "ml": "ഞാൻ {name}-ന്റെ ഓർമ്മകളുടെ ശേഖരത്തിനായുള്ള AI സഹായിയാണ്, {name} അല്ല. നിങ്ങൾ അംഗീകരിച്ച ഓർമ്മകളിൽ നിന്നാണ് ഞാൻ ഉത്തരം നൽകുന്നത്.",
            "pa": "ਮੈਂ {name} ਦੀਆਂ ਯਾਦਾਂ ਦੇ ਸੰਗ੍ਰਹਿ ਦਾ AI ਸਹਾਇਕ ਹਾਂ, {name} ਨਹੀਂ। ਮੈਂ ਤੁਹਾਡੀਆਂ ਮਨਜ਼ੂਰ ਕੀਤੀਆਂ ਯਾਦਾਂ ਤੋਂ ਜਵਾਬ ਦਿੰਦਾ ਹਾਂ।",
        },
    ),
    "well": (
        _WORDS("how are kaise kaisi kaisa haal chal chaal thik theek thikk कैसे कैसी कैसा हाल ठीक"),
        {
            "en": "I'm doing well, thank you for asking. What would you like to know about {name}?",
            "hi": "मैं ठीक हूँ, पूछने के लिए धन्यवाद। {name} के बारे में आप क्या जानना चाहेंगे?",
            "bn": "আমি ভালো আছি, জিজ্ঞাসা করার জন্য ধন্যবাদ। {name} সম্পর্কে আপনি কী জানতে চান?",
            "ta": "நான் நலமாக இருக்கிறேன், கேட்டதற்கு நன்றி. {name} பற்றி நீங்கள் என்ன தெரிந்து கொள்ள விரும்புகிறீர்கள்?",
            "te": "నేను బాగున్నాను, అడిగినందుకు ధన్యవాదాలు. {name} గురించి మీరు ఏమి తెలుసుకోవాలనుకుంటున్నారు?",
            "mr": "मी ठीक आहे, विचारल्याबद्दल धन्यवाद. {name} यांच्याबद्दल तुम्हाला काय जाणून घ्यायचे आहे?",
            "gu": "હું ઠીક છું, પૂછવા બદલ આભાર. {name} વિશે તમે શું જાણવા માંગો છો?",
            "kn": "ನಾನು ಚೆನ್ನಾಗಿದ್ದೇನೆ, ಕೇಳಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು. {name} ಬಗ್ಗೆ ನೀವು ಏನು ತಿಳಿಯಲು ಬಯಸುತ್ತೀರಿ?",
            "ml": "ഞാൻ സുഖമായിരിക്കുന്നു, ചോദിച്ചതിന് നന്ദി. {name}-നെക്കുറിച്ച് നിങ്ങൾ എന്താണ് അറിയാൻ ആഗ്രഹിക്കുന്നത്?",
            "pa": "ਮੈਂ ਠੀਕ ਹਾਂ, ਪੁੱਛਣ ਲਈ ਧੰਨਵਾਦ। {name} ਬਾਰੇ ਤੁਸੀਂ ਕੀ ਜਾਣਨਾ ਚਾਹੋਗੇ?",
        },
    ),
    "thanks": (
        _WORDS("thank thanks thankyou dhanyavad dhanyavaad shukriya धन्यवाद शुक्रिया"),
        {
            "en": "You're welcome. Ask me anything else about {name}.",
            "hi": "आपका स्वागत है। {name} के बारे में और कुछ भी पूछिए।",
            "bn": "আপনাকে স্বাগতম। {name} সম্পর্কে আরও কিছু জিজ্ঞাসা করুন।",
            "ta": "மிக்க மகிழ்ச்சி. {name} பற்றி வேறு எதுவும் கேளுங்கள்.",
            "te": "మీకు స్వాగతం. {name} గురించి ఇంకా ఏదైనా అడగండి.",
            "mr": "तुमचे स्वागत आहे. {name} यांच्याबद्दल आणखी काहीही विचारा.",
            "gu": "તમારું સ્વાગત છે. {name} વિશે બીજું કંઈપણ પૂછો.",
            "kn": "ನಿಮಗೆ ಸ್ವಾಗತ. {name} ಬಗ್ಗೆ ಇನ್ನೂ ಏನಾದರೂ ಕೇಳಿ.",
            "ml": "സ്വാഗതം. {name}-നെക്കുറിച്ച് മറ്റെന്തെങ്കിലും ചോദിച്ചോളൂ.",
            "pa": "ਤੁਹਾਡਾ ਸੁਆਗਤ ਹੈ। {name} ਬਾਰੇ ਹੋਰ ਕੁਝ ਵੀ ਪੁੱਛੋ।",
        },
    ),
    "bye": (
        _WORDS("bye goodbye alvida अलविदा"),
        {
            "en": "Goodbye. Come back whenever you want to hear about {name}.",
            "hi": "अलविदा। {name} के बारे में जानना हो तो फिर आइए।",
            "bn": "বিদায়। {name} সম্পর্কে জানতে চাইলে আবার আসবেন।",
            "ta": "போய் வருகிறேன். {name} பற்றி கேட்க விரும்பும்போது மீண்டும் வாருங்கள்.",
            "te": "వెళ్తున్నాను. {name} గురించి వినాలనుకున్నప్పుడు మళ్ళీ రండి.",
            "mr": "निरोप घेतो. {name} यांच्याबद्दल ऐकायचे असेल तेव्हा पुन्हा या.",
            "gu": "આવજો. {name} વિશે સાંભળવું હોય ત્યારે ફરી આવજો.",
            "kn": "ಹೋಗಿ ಬರುತ್ತೇನೆ. {name} ಬಗ್ಗೆ ಕೇಳಲು ಬಯಸಿದಾಗ ಮತ್ತೆ ಬನ್ನಿ.",
            "ml": "വിട. {name}-നെക്കുറിച്ച് കേൾക്കാൻ ആഗ്രഹിക്കുമ്പോൾ വീണ്ടും വരൂ.",
            "pa": "ਅਲਵਿਦਾ। {name} ਬਾਰੇ ਸੁਣਨਾ ਹੋਵੇ ਤਾਂ ਫਿਰ ਆਇਓ।",
        },
    ),
    "hello": (
        _WORDS("hi hii hello hey namaste namaskar pranam morning afternoon evening नमस्ते नमस्कार प्रणाम"),
        {
            "en": "Hello! Ask me anything about {name}'s life.",
            "hi": "नमस्ते! {name} के जीवन के बारे में कुछ भी पूछिए।",
            "bn": "নমস্কার! {name}-এর জীবন সম্পর্কে যা খুশি জিজ্ঞাসা করুন।",
            "ta": "வணக்கம்! {name}-இன் வாழ்க்கை பற்றி எதுவும் கேளுங்கள்.",
            "te": "నమస్కారం! {name} జీవితం గురించి ఏదైనా అడగండి.",
            "mr": "नमस्कार! {name} यांच्या आयुष्याबद्दल काहीही विचारा.",
            "gu": "નમસ્તે! {name} ના જીવન વિશે કંઈપણ પૂછો.",
            "kn": "ನಮಸ್ಕಾರ! {name} ಅವರ ಜೀವನದ ಬಗ್ಗೆ ಏನಾದರೂ ಕೇಳಿ.",
            "ml": "നമസ്കാരം! {name}-ന്റെ ജീവിതത്തെക്കുറിച്ച് എന്തും ചോദിക്കൂ.",
            "pa": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ! {name} ਦੀ ਜ਼ਿੰਦਗੀ ਬਾਰੇ ਕੁਝ ਵੀ ਪੁੱਛੋ।",
        },
    ),
}

# Words that may sit beside the ones above without turning the line into a question.
_FILLER = _WORDS(
    "you i am is s all good fine ok okay doing going today there so very much a the lot well and "
    "aap ap tum ho hain hai hu hoon na to toh hona sab kya ji aur bhi accha acha theek thik "
    "आप तुम हो हैं है ना तो होना सब क्या जी और भी अच्छा"
)


def small_talk_reply(message: str, language: str, name: str) -> str | None:
    """The reply to a line that is only small talk, or None if it asks for something."""
    words = [w for w in re.split(r"[\s,.!?;:'\"\-।…]+", message.lower()) if w]
    if not words or len(words) > 8:
        return None
    line = " ".join(words)
    if line in _KINDS["who"][0]:
        kind = "who"
    else:
        chosen = [k for k, (triggers, _) in _KINDS.items() if k != "who" and triggers & set(words)]
        known = _FILLER.union(*(_KINDS[k][0] for k in chosen)) if chosen else set()
        if not chosen or not set(words) <= known:
            return None
        kind = chosen[0]
    replies = _KINDS[kind][1]
    code = (language or "en-IN").strip().lower().split("-", 1)[0]
    return replies.get(code, replies["en"]).format(name=name)
