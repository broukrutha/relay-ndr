"""Every sentence Relay can say to a customer.

English, Hinglish, Hindi and Tamil are here; every other language brings the
same keys in its pack (packs/*.json). None of the texts promise refunds,
discounts or free delivery, ask for payment details, or claim a booking
before the TMS has accepted it. Nothing is machine-translated at runtime.
Native-speaker review is still pending (tracked in docs/status.md).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime

from relay.conversation.languages import pack, supported
from relay.conversation.policy import SLOTS, eligible_dates, last_allowed

_DAY = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
_MONTH = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hinglish": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}
_RELATIVE = {
    "en": ("today", "tomorrow"),
    "hinglish": ("aaj", "kal"),
    "hi": ("आज", "कल"),
    "ta": ("இன்று", "நாளை"),
}
_SLOT = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}

_T: dict[str, dict[str, str]] = {
    "opener_not_reachable": {
        "en": "Hello from {brand} delivery support. Our courier could not reach you, so your order (AWB ending {tail}) was not delivered. When should we try again? You can pick a day from {first} to {last} (no Sundays) and a slot: morning, afternoon or evening.",
        "hinglish": "Namaste! {brand} delivery support se message hai. Hamare courier aapse contact nahi kar paaye, isliye aapka order (AWB ending {tail}) deliver nahi ho paaya. Dobara delivery kab karein? {first} se {last} tak koi bhi din chun sakte hain (Sunday nahi), aur slot: subah, dopahar ya shaam.",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। हमारे कूरियर आपसे संपर्क नहीं कर पाए, इसलिए आपका ऑर्डर (AWB के आख़िरी अंक {tail}) डिलीवर नहीं हो सका। दोबारा डिलीवरी कब करें? आप {first} से {last} तक कोई भी दिन चुन सकते हैं (रविवार नहीं), और समय: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. எங்கள் கூரியர் உங்களைத் தொடர்பு கொள்ள முடியாததால், உங்கள் ஆர்டர் (AWB கடைசி இலக்கங்கள் {tail}) டெலிவரி செய்யப்படவில்லை. மீண்டும் எப்போது டெலிவரி செய்யலாம்? {first} முதல் {last} வரை ஒரு நாளைத் தேர்ந்தெடுக்கலாம் (ஞாயிறு இல்லை), நேரம்: காலை, மதியம் அல்லது மாலை.",
    },
    "opener_future": {
        "en": "Hello from {brand} delivery support. Our courier noted that you asked for delivery later (AWB ending {tail}). Which day and slot suit you? You can pick a day from {first} to {last} (no Sundays): morning, afternoon or evening.",
        "hinglish": "Namaste! {brand} delivery support se message hai. Courier ne bataya ki aap delivery baad mein chahte hain (AWB ending {tail}). Kaunsa din aur slot theek rahega? {first} se {last} tak koi bhi din (Sunday nahi): subah, dopahar ya shaam.",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। कूरियर ने बताया कि आप डिलीवरी बाद में चाहते हैं (AWB के आख़िरी अंक {tail})। कौन-सा दिन और समय ठीक रहेगा? {first} से {last} तक कोई भी दिन (रविवार नहीं): सुबह, दोपहर या शाम।",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. நீங்கள் டெலிவரியைப் பின்னர் கேட்டதாக கூரியர் குறிப்பிட்டுள்ளார் (AWB கடைசி இலக்கங்கள் {tail}). எந்த நாள், எந்த நேரம் உங்களுக்கு வசதி? {first} முதல் {last} வரை (ஞாயிறு இல்லை): காலை, மதியம் அல்லது மாலை.",
    },
    "opener_other": {
        "en": "Hello from {brand} delivery support. Your order (AWB ending {tail}) could not be delivered. Our delivery team will help you with this here shortly.",
        "hinglish": "Namaste! {brand} delivery support se message hai. Aapka order (AWB ending {tail}) deliver nahi ho paaya. Hamari delivery team jald hi yahin aapki madad karegi.",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। आपका ऑर्डर (AWB के आख़िरी अंक {tail}) डिलीवर नहीं हो सका। हमारी डिलीवरी टीम जल्द ही यहीं आपकी मदद करेगी।",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. உங்கள் ஆர்டர் (AWB கடைசி இலக்கங்கள் {tail}) டெலிவரி செய்யப்படவில்லை. எங்கள் டெலிவரி குழு விரைவில் இங்கே உங்களுக்கு உதவும்.",
    },
    "ask_slot": {
        "en": "Got it, {date}. Which slot works: {open}?",
        "hinglish": "Theek hai, {date}. Kaunsa slot: {open}?",
        "hi": "ठीक है, {date}। कौन-सा समय: {open}?",
        "ta": "சரி, {date}. எந்த நேரம்: {open}?",
    },
    "ask_date": {
        "en": "Sure, {slot}. Which day? You can choose {options}.",
        "hinglish": "Theek hai, {slot}. Kaunsa din? Aap {options} mein se chun sakte hain.",
        "hi": "ठीक है, {slot}। कौन-सा दिन? आप {options} में से चुन सकते हैं।",
        "ta": "சரி, {slot}. எந்த நாள்? {options} இவற்றில் ஒன்றைத் தேர்ந்தெடுக்கலாம்.",
    },
    "ask_both": {
        "en": "Please tell me a day ({options}) and a slot: morning, afternoon or evening.",
        "hinglish": "Please din ({options}) aur slot (subah, dopahar ya shaam) bataiye.",
        "hi": "कृपया दिन ({options}) और समय (सुबह, दोपहर या शाम) बताइए।",
        "ta": "தயவுசெய்து நாள் ({options}) மற்றும் நேரம் (காலை, மதியம் அல்லது மாலை) சொல்லுங்கள்.",
    },
    "sunday": {
        "en": "Sorry, we don't deliver on Sundays. You can choose {options}.",
        "hinglish": "Maaf kijiye, Sunday ko delivery nahi hoti. Aap {options} mein se chun sakte hain.",
        "hi": "माफ़ कीजिए, रविवार को डिलीवरी नहीं होती। आप {options} में से चुन सकते हैं।",
        "ta": "மன்னிக்கவும், ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. {options} இவற்றில் ஒன்றைத் தேர்ந்தெடுக்கலாம்.",
    },
    "too_far": {
        "en": "Sorry, we can only re-deliver up to {last}. You can choose {options}.",
        "hinglish": "Maaf kijiye, dobara delivery sirf {last} tak ho sakti hai. Aap {options} mein se chun sakte hain.",
        "hi": "माफ़ कीजिए, दोबारा डिलीवरी सिर्फ़ {last} तक हो सकती है। आप {options} में से चुन सकते हैं।",
        "ta": "மன்னிக்கவும், மீண்டும் டெலிவரி {last} வரை மட்டுமே செய்ய முடியும். {options} இவற்றில் ஒன்றைத் தேர்ந்தெடுக்கலாம்.",
    },
    "past": {
        "en": "That date has already passed. You can choose {options}.",
        "hinglish": "Yeh date nikal chuki hai. Aap {options} mein se chun sakte hain.",
        "hi": "यह तारीख़ निकल चुकी है। आप {options} में से चुन सकते हैं।",
        "ta": "அந்தத் தேதி கடந்துவிட்டது. {options} இவற்றில் ஒன்றைத் தேர்ந்தெடுக்கலாம்.",
    },
    "clarify_kal": {
        "en": "Just to be sure: do you mean {today} or {tomorrow}?",
        "hinglish": "Confirm kar dijiye: aapka matlab {today} hai ya {tomorrow}?",
        "hi": "पक्का करने के लिए: आपका मतलब {today} है या {tomorrow}?",
        "ta": "உறுதி செய்ய: {today} அல்லது {tomorrow}?",
    },
    "today_closed": {
        "en": "Today's delivery slots are over. You can choose {options}.",
        "hinglish": "Aaj ke delivery slot khatam ho gaye hain. Aap {options} mein se koi din chun sakte hain.",
        "hi": "आज के डिलीवरी स्लॉट खत्म हो गए हैं। आप {options} में से कोई दिन चुन सकते हैं।",
        "ta": "இன்றைய டெலிவரி நேரங்கள் முடிந்துவிட்டன. {options} இவற்றில் ஒரு நாளைத் தேர்ந்தெடுக்கலாம்.",
    },
    "slot_passed": {
        "en": "Today's {slot} slot is no longer available. Today you can still choose: {slots}. Or pick another day.",
        "hinglish": "Aaj ka {slot} slot ab available nahi hai. Aaj ke liye abhi {slots} chun sakte hain, ya koi aur din bataiye.",
        "hi": "आज का {slot} स्लॉट अब उपलब्ध नहीं है। आज के लिए अभी {slots} चुन सकते हैं, या कोई और दिन बताइए।",
        "ta": "இன்றைய {slot} நேரம் இனி கிடைக்காது. இன்று இன்னும் {slots} தேர்ந்தெடுக்கலாம், அல்லது வேறு நாள் சொல்லுங்கள்.",
    },
    "slot_unavailable": {
        "en": "Sorry, deliveries happen only in the morning, afternoon or evening. Which of these suits you?",
        "hinglish": "Maaf kijiye, delivery sirf subah, dopahar ya shaam mein hoti hai. Inmein se kaunsa theek rahega?",
        "hi": "माफ़ कीजिए, डिलीवरी सिर्फ़ सुबह, दोपहर या शाम को होती है। इनमें से कौन-सा समय ठीक रहेगा?",
        "ta": "மன்னிக்கவும், டெலிவரி காலை, மதியம் அல்லது மாலை நேரங்களில் மட்டுமே. இவற்றில் எது வசதி?",
    },
    "propose": {
        "en": "Please confirm: re-delivery on {date}, {slot}. Reply YES to confirm, or tell me a different day or slot.",
        "hinglish": "Confirm kijiye: dobara delivery {date}, {slot}. Theek hai to HAAN likhiye, ya koi aur din ya slot bataiye.",
        "hi": "कृपया पुष्टि करें: दोबारा डिलीवरी {date}, {slot}। ठीक है तो 'हाँ' लिखें, या कोई और दिन या समय बताएँ।",
        "ta": "உறுதி செய்யுங்கள்: மீண்டும் டெலிவரி {date}, {slot}. சரி என்றால் 'ஆம்' என்று பதில் அனுப்புங்கள், அல்லது வேறு நாள் அல்லது நேரம் சொல்லுங்கள்.",
    },
    "booked": {
        "en": "Done. Your re-delivery is booked for {date}, {slot}.",
        "hinglish": "Ho gaya! Aapki dobara delivery {date}, {slot} ke liye book ho gayi hai.",
        "hi": "हो गया! आपकी दोबारा डिलीवरी {date}, {slot} के लिए बुक हो गई है।",
        "ta": "முடிந்தது! உங்கள் மீண்டும் டெலிவரி {date}, {slot} நேரத்துக்கு பதிவு செய்யப்பட்டுள்ளது.",
    },
    "pending": {
        "en": "Thanks. We're confirming this booking with our courier system and will update you here as soon as it's confirmed.",
        "hinglish": "Dhanyavaad. Booking courier system se confirm ki ja rahi hai. Confirm hote hi yahin bataenge.",
        "hi": "धन्यवाद। बुकिंग की पुष्टि कूरियर सिस्टम से की जा रही है। पुष्टि होते ही यहीं बताएँगे।",
        "ta": "நன்றி. இந்த முன்பதிவை கூரியர் அமைப்புடன் உறுதி செய்து வருகிறோம். உறுதியானதும் இங்கே தெரிவிப்போம்.",
    },
    "no_payment_details": {
        "en": "For your safety, please don't share card numbers, CVV, OTP or PINs here. We never ask for them, and we have not kept them.",
        "hinglish": "Aapki suraksha ke liye card number, CVV, OTP ya PIN yahan share na karein. Hum yeh kabhi nahi maangte, aur humne inhe save nahi kiya.",
        "hi": "आपकी सुरक्षा के लिए कार्ड नंबर, CVV, OTP या PIN यहाँ साझा न करें। हम ये कभी नहीं माँगते, और हमने इन्हें सहेजा नहीं है।",
        "ta": "உங்கள் பாதுகாப்புக்காக கார்டு எண், CVV, OTP அல்லது PIN ஐ இங்கே பகிர வேண்டாம். நாங்கள் இவற்றை ஒருபோதும் கேட்பதில்லை, சேமிக்கவும் இல்லை.",
    },
    "failed": {
        "en": "Sorry, I couldn't book this automatically. Our delivery team will contact you here to sort it out.",
        "hinglish": "Maaf kijiye, yeh booking automatic nahi ho paayi. Hamari delivery team aapse yahin contact karegi.",
        "hi": "माफ़ कीजिए, यह बुकिंग अपने-आप नहीं हो सकी। हमारी डिलीवरी टीम यहीं आपसे संपर्क करेगी।",
        "ta": "மன்னிக்கவும், இதைத் தானாகப் பதிவு செய்ய முடியவில்லை. எங்கள் டெலிவரி குழு இங்கே உங்களைத் தொடர்பு கொள்ளும்.",
    },
    "declined": {
        "en": "No problem, nothing has been booked. Which day and slot would suit you instead?",
        "hinglish": "Koi baat nahi, abhi kuch book nahi kiya gaya. Aapke liye kaunsa din aur slot theek rahega?",
        "hi": "कोई बात नहीं, अभी कुछ बुक नहीं किया गया है। आपके लिए कौन-सा दिन और समय ठीक रहेगा?",
        "ta": "பரவாயில்லை, எதுவும் பதிவு செய்யப்படவில்லை. எந்த நாள், எந்த நேரம் உங்களுக்கு வசதி?",
    },
    "already_booked": {
        "en": "Your re-delivery is booked for {date}, {slot}.",
        "hinglish": "Aapki dobara delivery {date}, {slot} ke liye book hai.",
        "hi": "आपकी दोबारा डिलीवरी {date}, {slot} के लिए बुक है।",
        "ta": "உங்கள் மீண்டும் டெலிவரி {date}, {slot} நேரத்துக்கு பதிவு செய்யப்பட்டுள்ளது.",
    },
    "was_booked": {
        "en": "Your re-delivery was booked for {date}, {slot}, and that time has passed.",
        "hinglish": "Aapki dobara delivery {date}, {slot} ke liye book thi, aur woh samay nikal chuka hai.",
        "hi": "आपकी दोबारा डिलीवरी {date}, {slot} के लिए बुक थी, और वह समय निकल चुका है।",
        "ta": "உங்கள் மீண்டும் டெலிவரி {date}, {slot} நேரத்துக்கு பதிவு செய்யப்பட்டிருந்தது. அந்த நேரம் கடந்துவிட்டது.",
    },
    "change_after_booking": {
        "en": "Your re-delivery is booked for {date}, {slot}. I've asked our delivery team to help with the change; they will reply here.",
        "hinglish": "Aapki delivery {date}, {slot} ke liye book hai. Badlav ke liye hamari team ko bata diya hai, woh yahin jawab denge.",
        "hi": "आपकी डिलीवरी {date}, {slot} के लिए बुक है। बदलाव के लिए हमारी टीम को बता दिया गया है, वे यहीं जवाब देंगे।",
        "ta": "உங்கள் டெலிவரி {date}, {slot} நேரத்துக்கு பதிவாகியுள்ளது. மாற்றத்துக்கு எங்கள் குழுவிடம் தெரிவித்துள்ளோம்; அவர்கள் இங்கே பதில் அளிப்பார்கள்.",
    },
    "reconfirm": {
        "en": "Should I book re-delivery on {date}, {slot}? Please reply YES or NO.",
        "hinglish": "Kya {date}, {slot} ke liye delivery book kar dein? HAAN ya NAHI likhiye.",
        "hi": "क्या {date}, {slot} के लिए डिलीवरी बुक कर दें? 'हाँ' या 'नहीं' लिखें।",
        "ta": "{date}, {slot} நேரத்துக்கு டெலிவரியைப் பதிவு செய்யலாமா? 'ஆம்' அல்லது 'இல்லை' என்று பதில் அனுப்புங்கள்.",
    },
    "handoff": {
        "en": "I've passed this to our delivery team. They will reply to you here.",
        "hinglish": "Hamari delivery team ko bata diya hai. Woh aapko yahin jawab denge.",
        "hi": "हमारी डिलीवरी टीम को बता दिया गया है। वे आपको यहीं जवाब देंगे।",
        "ta": "எங்கள் டெலிவரி குழுவிடம் தெரிவித்துள்ளோம். அவர்கள் இங்கே உங்களுக்குப் பதில் அளிப்பார்கள்.",
    },
    # They wrote "call me", and the chat rings now.
    "calling": {
        "en": "I'm calling you now, here in the app. If you want to talk to a person, just tell me.",
        "hinglish": "Aapko abhi isi app mein call aa rahi hai. Kisi vyakti se baat karni ho toh bata dein.",
        "hi": "आपको अभी इसी ऐप में कॉल आ रही है। किसी व्यक्ति से बात करनी हो तो बता दें।",
        "ta": "இந்த ஆப்பிலேயே உங்களுக்கு இப்போது அழைப்பு வருகிறது. எங்கள் குழுவில் ஒருவரிடம் பேச வேண்டுமென்றால் சொல்லுங்கள்.",
    },
    "with_team": {
        "en": "Our delivery team has your message and will reply here.",
        "hinglish": "Aapka message hamari delivery team ko mil gaya hai. Woh yahin jawab denge.",
        "hi": "आपका संदेश हमारी डिलीवरी टीम को मिल गया है। वे यहीं जवाब देंगे।",
        "ta": "உங்கள் செய்தி எங்கள் டெலிவரி குழுவுக்குக் கிடைத்துவிட்டது. அவர்கள் இங்கேயே பதில் அளிப்பார்கள்.",
    },
    "with_team_day": {
        "en": "No new delivery is booked yet. Tell me a day and I can book it now, or our team will reply here.",
        "hinglish": "Abhi koi nayi delivery book nahi hai. Din bata dein toh abhi book ho sakti hai, warna hamari team yahin jawab degi.",
        "hi": "अभी कोई नई डिलीवरी बुक नहीं है। दिन बता दें तो अभी बुक हो सकती है, नहीं तो हमारी टीम यहीं जवाब देगी।",
        "ta": "புதிய டெலிவரி இன்னும் பதிவாகவில்லை. எந்த நாள் என்று சொன்னால் இப்போதே பதிவு செய்யலாம்; இல்லையென்றால் எங்கள் குழு இங்கேயே பதில் அளிக்கும்.",
    },
    "with_team_again": {
        "en": "I've added this for our delivery team too. Their reply will come here.",
        "hinglish": "Yeh baat bhi team tak pahuncha di hai. Jawab yahin milega.",
        "hi": "यह बात भी हमारी टीम तक पहुँचा दी है। जवाब यहीं मिलेगा।",
        "ta": "இதையும் எங்கள் குழுவிடம் சேர்த்துவிட்டோம். பதில் இங்கேயே வரும்.",
    },
    "anything_else": {
        "en": "If you need anything else for this delivery, just write here.",
        "hinglish": "Is delivery ke liye kuch aur chahiye toh yahin likh dein.",
        "hi": "इस डिलीवरी के लिए कुछ और चाहिए तो यहीं लिखें।",
        "ta": "இந்த டெலிவரி பற்றி வேறு ஏதாவது வேண்டுமென்றால் இங்கேயே எழுதுங்கள்.",
    },
    "still_confirming": {
        "en": "We're still confirming your booking for {date}, {slot} with our courier system. We'll update you here.",
        "hinglish": "Aapki {date}, {slot} wali booking abhi courier system se confirm ho rahi hai. Confirm hote hi yahin bataenge.",
        "hi": "आपकी {date}, {slot} वाली बुकिंग की पुष्टि अभी कूरियर सिस्टम से हो रही है। पुष्टि होते ही यहीं बताएँगे।",
        "ta": "உங்கள் {date}, {slot} முன்பதிவு இன்னும் கூரியர் அமைப்புடன் உறுதி செய்யப்படுகிறது. உறுதியானதும் இங்கே தெரிவிப்போம்.",
    },
    "opener_address": {
        "en": "Hello from {brand} delivery support. Your order (AWB ending {tail}) could not be delivered because {reason}. Please share your house number, street, a nearby landmark and the six-digit PIN code, and we'll update the address.",
        "hinglish": "Namaste! {brand} delivery support se message hai. Aapka order (AWB ending {tail}) deliver nahi ho paaya kyunki {reason}. Please house number, gali, paas ka landmark aur 6-digit PIN code bhejiye, hum address update kar denge.",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। आपका ऑर्डर (AWB के आख़िरी अंक {tail}) डिलीवर नहीं हो सका क्योंकि {reason}। कृपया मकान नंबर, गली, पास की कोई निशानी और 6 अंकों का पिन कोड भेजें, हम पता अपडेट कर देंगे।",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. {reason}, உங்கள் ஆர்டர் (AWB கடைசி இலக்கங்கள் {tail}) டெலிவரி செய்யப்படவில்லை. வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க PIN குறியீட்டை அனுப்புங்கள்; முகவரியைப் புதுப்பிக்கிறோம்.",
    },
    "opener_prepaid": {
        "en": "Hello from {brand} delivery support. Your cash-on-delivery order (AWB ending {tail}) could not be handed over because {reason}. Would you like to pay online instead (the delivery service will send an official payment link), or choose another delivery time?",
        "hinglish": "Namaste! {brand} delivery support se message hai. Aapka cash-on-delivery order (AWB ending {tail}) deliver nahi ho paaya kyunki {reason}. Kya aap online pay karna chahenge (delivery service official payment link bhejegi), ya delivery ka koi aur time chunenge?",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। आपका कैश-ऑन-डिलीवरी ऑर्डर (AWB के आख़िरी अंक {tail}) डिलीवर नहीं हो सका क्योंकि {reason}। क्या आप ऑनलाइन भुगतान करना चाहेंगे (डिलीवरी सेवा आधिकारिक भुगतान लिंक भेजेगी), या डिलीवरी का कोई और समय चुनेंगे?",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. {reason}, உங்கள் கேஷ்-ஆன்-டெலிவரி ஆர்டர் (AWB கடைசி இலக்கங்கள் {tail}) டெலிவரி செய்யப்படவில்லை. ஆன்லைனில் பணம் செலுத்த விரும்புகிறீர்களா (டெலிவரி சேவை அதிகாரப்பூர்வ கட்டண இணைப்பை அனுப்பும்), அல்லது வேறு டெலிவரி நேரம் வேண்டுமா?",
    },
    "opener_cash": {  # for a brand that does not take payment online
        "en": "Hello from {brand} delivery support. Your cash-on-delivery order (AWB ending {tail}) could not be handed over because {reason}. When should we try again? You can pick a day from {first} to {last} (no Sundays) and a slot: morning, afternoon or evening.",
        "hinglish": "Namaste! {brand} delivery support se message hai. Aapka cash-on-delivery order (AWB ending {tail}) deliver nahi ho paaya kyunki {reason}. Dobara delivery kab karein? {first} se {last} tak koi bhi din chun sakte hain (Sunday nahi), aur slot: subah, dopahar ya shaam.",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। आपका कैश-ऑन-डिलीवरी ऑर्डर (AWB के आख़िरी अंक {tail}) डिलीवर नहीं हो सका क्योंकि {reason}। दोबारा डिलीवरी कब करें? आप {first} से {last} तक कोई भी दिन चुन सकते हैं (रविवार नहीं), और समय: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. {reason}, உங்கள் கேஷ்-ஆன்-டெலிவரி ஆர்டர் (AWB கடைசி இலக்கங்கள் {tail}) டெலிவரி செய்யப்படவில்லை. மீண்டும் எப்போது டெலிவரி செய்யலாம்? {first} முதல் {last} வரை ஒரு நாளைத் தேர்ந்தெடுக்கலாம் (ஞாயிறு இல்லை), நேரம்: காலை, மதியம் அல்லது மாலை.",
    },
    "opener_refusal": {
        "en": "Hello from {brand} delivery support. Our courier noted that your order (AWB ending {tail}) {reason}. Do you recognise this order? Would you like another delivery attempt, or should we return it to the sender?",
        "hinglish": "Namaste! {brand} delivery support se message hai. Courier ke hisaab se aapka order (AWB ending {tail}) {reason}. Kya ye order aapka hai? Dobara delivery chahiye ya ise sender ko return kar dein?",
        "hi": "नमस्ते! {brand} डिलीवरी सहायता की ओर से संदेश। कूरियर के अनुसार आपका ऑर्डर (AWB के आख़िरी अंक {tail}) {reason}। क्या यह आपका ऑर्डर है? दोबारा डिलीवरी चाहिए या इसे भेजने वाले को लौटा दें?",
        "ta": "வணக்கம்! {brand} டெலிவரி உதவி மையத்திலிருந்து. கூரியர் குறிப்பின்படி உங்கள் ஆர்டர் (AWB கடைசி இலக்கங்கள் {tail}) {reason}. இந்த ஆர்டரை அறிவீர்களா? மீண்டும் டெலிவரி வேண்டுமா அல்லது அனுப்பியவருக்குத் திருப்பி அனுப்பவா?",
    },
    "reminder_proposal": {
        "en": "Just checking: should we re-deliver on {date}, {slot}? Reply YES to confirm, or tell me another day or slot.",
        "hinglish": "Bas confirm karna tha: kya {date}, {slot} ko dobara delivery kar dein? Theek hai to HAAN likhiye, ya koi aur din ya slot bataiye.",
        "hi": "बस पुष्टि करनी थी: क्या {date}, {slot} को दोबारा डिलीवरी कर दें? ठीक है तो 'हाँ' लिखें, या कोई और दिन या समय बताएँ।",
        "ta": "ஒரு நினைவூட்டல்: {date}, {slot} நேரத்தில் மீண்டும் டெலிவரி செய்யலாமா? சரி என்றால் 'ஆம்' என்று பதில் அனுப்புங்கள், அல்லது வேறு நாள் அல்லது நேரம் சொல்லுங்கள்.",
    },
    "opt_out_ack": {
        "en": "Okay, you won't receive any more messages from us about this delivery.",
        "hinglish": "Theek hai, is delivery ke baare mein aapko ab koi message nahi bheja jayega.",
        "hi": "ठीक है, इस डिलीवरी के बारे में अब आपको कोई संदेश नहीं भेजा जाएगा।",
        "ta": "சரி, இந்த டெலிவரி குறித்து இனி உங்களுக்கு எந்தச் செய்தியும் அனுப்பப்படாது.",
    },
    # address, payment and return steps
    "address": {
        "en": "Please share your house number, street, landmark, city and six-digit PIN.",
        "hinglish": "House number, street, landmark, city aur 6-digit PIN bhejiye.",
        "hi": "मकान नंबर, गली, पास की निशानी, शहर और 6 अंकों का पिन भेजें।",
        "ta": "வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், நகரம் மற்றும் 6 இலக்க PIN அனுப்பவும்.",
    },
    "prepaid": {
        "en": "Would you prefer to pay online or choose another delivery time?",
        "hinglish": "Online pay karna hai ya delivery ka time badalna hai?",
        "hi": "ऑनलाइन भुगतान करेंगे या डिलीवरी का समय बदलना चाहेंगे?",
        "ta": "ஆன்லைனில் பணம் செலுத்த வேண்டுமா அல்லது வேறு நேரம் வேண்டுமா?",
    },
    "refusal": {
        "en": "Do you recognise this order? Would you like another delivery attempt or a return?",
        "hinglish": "Kya ye order aapka hai? Dobara delivery chahiye ya return?",
        "hi": "क्या यह आपका ऑर्डर है? दोबारा डिलीवरी चाहिए या वापसी?",
        "ta": "இந்த ஆர்டரை அறிவீர்களா? மீண்டும் டெலிவரி வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
    },
    "confirm_prepaid": {
        "en": "Switch to prepaid? The delivery service will send a payment link. Reply YES to confirm.",
        "hinglish": "Prepaid mein badlein? Payment link aayega. Theek hai to HAAN likhiye.",
        "hi": "प्रीपेड में बदलें? भुगतान का लिंक आएगा। ठीक है तो 'हाँ' लिखें।",
        "ta": "முன்பணம் செலுத்தும் முறைக்கு மாற்றவா? கட்டண இணைப்பு வரும். சரி என்றால் 'ஆம்' என்று பதில் அனுப்புங்கள்.",
    },
    "confirm_rto": {
        "en": "Return this parcel to the sender? Reply YES to confirm.",
        "hinglish": "Parcel wapas bhej dein? Theek hai to HAAN likhiye.",
        "hi": "पार्सल वापस भेज दें? ठीक है तो 'हाँ' लिखें।",
        "ta": "பார்சலை அனுப்பியவருக்குத் திருப்பி அனுப்பவா? சரி என்றால் 'ஆம்' என்று பதில் அனுப்புங்கள்.",
    },
    "confirm_rto_booked": {
        "en": "Your re-delivery is booked for {date}, {slot}. Cancel it and return the parcel to the sender? Reply YES to confirm.",
        "hinglish": "Aapki delivery {date}, {slot} ke liye book hai. Ise cancel karke parcel wapas bhej dein? Theek hai to HAAN likhiye.",
        "hi": "आपकी डिलीवरी {date}, {slot} के लिए बुक है। इसे रद्द करके पार्सल वापस भेज दें? ठीक है तो 'हाँ' लिखें।",
        "ta": "உங்கள் டெலிவரி {date}, {slot} நேரத்துக்கு பதிவாகியுள்ளது. அதை ரத்து செய்து பார்சலை அனுப்பியவருக்குத் திருப்பி அனுப்பவா? சரி என்றால் 'ஆம்' என்று பதில் அனுப்புங்கள்.",
    },
    "confirm_address": {
        "en": "Use this corrected address? {summary}",
        "hinglish": "Is address par bhejein? {summary}",
        "hi": "यह पता सही है? {summary}",
        "ta": "இந்த முகவரி சரியா? {summary}",
    },
    "pin": {
        "en": "That PIN is invalid or outside our delivery area. Please send another six-digit PIN.",
        "hinglish": "Ye PIN valid ya serviceable nahi hai. Dusra 6-digit PIN bhejiye.",
        "hi": "इस पिन पर डिलीवरी उपलब्ध नहीं है। दूसरा 6 अंकों का पिन भेजें।",
        "ta": "இந்த PIN செல்லாது அல்லது சேவை இல்லை. வேறு 6 இலக்க PIN அனுப்பவும்.",
    },
    "house": {
        "en": "Thanks. What is the house or flat number?",
        "hinglish": "Shukriya. House ya flat number kya hai?",
        "hi": "धन्यवाद। मकान या फ्लैट नंबर क्या है?",
        "ta": "நன்றி. வீட்டு எண் அல்லது பிளாட் எண் என்ன?",
    },
    "pin_missing": {
        "en": "Thanks. What is the six-digit PIN code?",
        "hinglish": "Shukriya. 6-digit PIN code kya hai?",
        "hi": "धन्यवाद। 6 अंकों का पिन कोड क्या है?",
        "ta": "நன்றி. 6 இலக்க PIN குறியீடு என்ன?",
    },
    "city": {
        "en": "Which city is this address in?",
        "hinglish": "Ye address kis shehar mein hai?",
        "hi": "यह पता किस शहर में है?",
        "ta": "இந்த முகவரி எந்த நகரத்தில் உள்ளது?",
    },
    "landmark": {
        "en": "What landmark is nearby?",
        "hinglish": "Paas ka landmark batayein.",
        "hi": "पास की कोई निशानी बताएं।",
        "ta": "அருகிலுள்ள அடையாளம் என்ன?",
    },
    "pin_wait": {
        "en": "I couldn't check this PIN yet. Please send it again later.",
        "hinglish": "PIN abhi check nahi hua. Thodi der baad phir bhejein.",
        "hi": "पिन की जाँच अभी नहीं हो सकी। थोड़ी देर बाद फिर भेजें।",
        "ta": "PIN சரிபார்க்க முடியவில்லை. சிறிது நேரம் கழித்து மீண்டும் அனுப்பவும்.",
    },
    "done_prepaid": {
        "en": "Your order is now set to prepaid. The payment is still due: pay only through the official link from the delivery service.",
        "hinglish": "Order ab prepaid mode par set hai. Payment abhi baaki hai: sirf delivery service ke official link se pay karein.",
        "hi": "ऑर्डर अब प्रीपेड मोड पर है। भुगतान अभी बाकी है: केवल डिलीवरी सेवा के आधिकारिक लिंक से भुगतान करें।",
        "ta": "உங்கள் ஆர்டர் இப்போது முன்பணம் முறையில் உள்ளது. பணம் இன்னும் செலுத்தப்படவில்லை: டெலிவரி சேவையின் அதிகாரப்பூர்வ இணைப்பில் மட்டும் செலுத்தவும்.",
    },
    "done_address": {
        "en": "Your delivery address has been updated.",
        "hinglish": "Address update ho gaya.",
        "hi": "डिलीवरी का पता बदल दिया गया है।",
        "ta": "டெலிவரி முகவரி மாற்றப்பட்டது.",
    },
    "done_rto": {
        "en": "Your return request is confirmed. Thank you.",
        "hinglish": "Return confirm ho gaya. Dhanyavaad.",
        "hi": "वापसी की पुष्टि हो गई है। धन्यवाद।",
        "ta": "திருப்பி அனுப்பும் கோரிக்கை உறுதியானது. நன்றி.",
    },
    "reminder": {
        "en": "Still need help with this delivery? Reply here and we'll help.",
        "hinglish": "Delivery mein madad chahiye? Yahin reply karein.",
        "hi": "डिलीवरी में मदद चाहिए? यहीं जवाब दें।",
        "ta": "டெலிவரிக்கு உதவி வேண்டுமா? இங்கே பதிலளிக்கவும்.",
    },
    "close_politely": {
        "en": "I'm sorry for the trouble. I'll end this chat here. If you still want the parcel, write here any time.",
        "hinglish": "Pareshani ke liye maaf kijiye. Yeh chat yahin band karte hain. Parcel chahiye ho to kabhi bhi yahin likhiye.",
        "hi": "परेशानी के लिए माफ़ कीजिए। यह चैट यहीं बंद करते हैं। पार्सल चाहिए हो तो कभी भी यहीं लिखिए।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இத்துடன் உரையாடலை முடிக்கிறேன். பார்சல் வேண்டுமென்றால் எப்போது வேண்டுமானாலும் இங்கே எழுதுங்கள்.",
    },
    "no_promise": {
        "en": "I can't offer refunds, discounts or free delivery. Would you prefer another attempt or a return?",
        "hinglish": "Refund, discount ya free delivery offer nahi kar sakte. Dobara delivery ya return?",
        "hi": "रिफंड, छूट या मुफ्त डिलीवरी नहीं दे सकते। दोबारा डिलीवरी या वापसी?",
        "ta": "பணத்திருப்பம், தள்ளுபடி அல்லது இலவச டெலிவரி வழங்க முடியாது. மீண்டும் டெலிவரியா அல்லது திருப்பி அனுப்பவா?",
    },
    "redirect": {
        "en": "I can help with this delivery. What would you like to change?",
        "hinglish": "Delivery mein kya badalna chahte hain?",
        "hi": "डिलीवरी में क्या बदलाव चाहिए?",
        "ta": "டெலிவரியில் என்ன மாற்றம் வேண்டும்?",
    },
    "unsent": {
        "en": "No change made. How can I help with this delivery?",
        "hinglish": "Kuch badla nahi. Kya madad chahiye?",
        "hi": "कोई बदलाव नहीं किया। क्या मदद चाहिए?",
        "ta": "மாற்றம் செய்யவில்லை. என்ன உதவி வேண்டும்?",
    },
    "kept": {
        "en": "Okay, nothing has changed.",
        "hinglish": "Theek hai, kuch nahi badla.",
        "hi": "ठीक है, कुछ नहीं बदला।",
        "ta": "சரி, எதுவும் மாறவில்லை.",
    },
    "processing": {
        "en": "Thanks. We're confirming this change with our courier system and will update you here as soon as it's confirmed.",
        "hinglish": "Dhanyavaad. Yeh badlav courier system se confirm kiya ja raha hai. Confirm hote hi yahin bataenge.",
        "hi": "धन्यवाद। इस बदलाव की पुष्टि कूरियर सिस्टम से की जा रही है। पुष्टि होते ही यहीं बताएँगे।",
        "ta": "நன்றி. இந்த மாற்றத்தை கூரியர் அமைப்புடன் உறுதி செய்து வருகிறோம். உறுதியானதும் இங்கே தெரிவிப்போம்.",
    },
    # Answers to ordinary questions, and the shorter questions that follow them.
    "either": {
        "en": "{some} or {last}",
        "hinglish": "{some} ya {last}",
        "hi": "{some} या {last}",
        "ta": "{some} அல்லது {last}",
    },
    "only_slot": {
        "en": "On {date} only {slot} is still open. Shall we deliver then?",
        "hinglish": "{date} ko ab sirf {slot} ka slot khula hai. Kya tab deliver kar dein?",
        "hi": "{date} को अब सिर्फ़ {slot} का समय खाली है। क्या तब डिलीवरी कर दें?",
        "ta": "{date} அன்று இப்போது {slot} மட்டுமே உள்ளது. அப்போது டெலிவரி செய்யலாமா?",
    },
    "instead": {
        "en": "Today's {gone} delivery is closed. Shall we deliver on {date}, {slot}?",
        "hinglish": "Aaj {gone} ki delivery ab nahi ho sakti. Kya {date}, {slot} ko deliver kar dein?",
        "hi": "आज {gone} की डिलीवरी अब नहीं हो सकती। क्या {date}, {slot} को डिलीवरी कर दें?",
        "ta": "இன்று {gone} டெலிவரி இனி முடியாது. {date}, {slot} டெலிவரி செய்யலாமா?",
    },
    "hello": {
        "en": "Hello! I'm Relay, the automatic assistant for your delivery.",
        "hinglish": "Namaste! Main Relay hoon, aapki delivery ka automatic assistant.",
        "hi": "नमस्ते! मैं Relay हूँ, आपकी डिलीवरी का ऑटोमैटिक असिस्टेंट।",
        "ta": "வணக்கம்! நான் Relay, உங்கள் டெலிவரிக்கான தானியங்கி உதவியாளர்.",
    },
    "about": {
        "en": "I'm Relay, an automatic assistant, not a person. I can book a new delivery, correct the address or bring in our team.",
        "hinglish": "Main Relay hoon, ek automatic assistant, insaan nahi. Main nayi delivery book kar sakta hoon, address theek kar sakta hoon ya hamari team ko bula sakta hoon.",
        "hi": "मैं Relay हूँ, एक ऑटोमैटिक असिस्टेंट, इंसान नहीं। मैं नई डिलीवरी बुक कर सकता हूँ, पता ठीक कर सकता हूँ या हमारी टीम को बुला सकता हूँ।",
        "ta": "நான் Relay, ஒரு தானியங்கி உதவியாளர், மனிதர் அல்ல. புதிய டெலிவரியைப் பதிவு செய்யவோ, முகவரியைத் திருத்தவோ, எங்கள் குழுவை அழைக்கவோ என்னால் முடியும்.",
    },
    "welcome": {
        "en": "You're welcome.",
        "hinglish": "Aapka swagat hai.",
        "hi": "आपका स्वागत है।",
        "ta": "மகிழ்ச்சி.",
    },
    "where": {
        "en": "Your parcel is with the courier. The last delivery attempt did not succeed.",
        "hinglish": "Aapka parcel courier ke paas hai. Pichhli baar delivery nahi ho paayi.",
        "hi": "आपका पार्सल कूरियर के पास है। पिछली बार डिलीवरी नहीं हो पाई।",
        "ta": "உங்கள் பார்சல் கூரியரிடம் உள்ளது. கடந்த முறை டெலிவரி செய்ய முடியவில்லை.",
    },
    "what": {
        "en": "This is your order: {item}.",
        "hinglish": "Yeh aapka order hai: {item}.",
        "hi": "यह आपका ऑर्डर है: {item}।",
        "ta": "இது உங்கள் ஆர்டர்: {item}.",
    },
    "pay_cod": {
        "en": "Amount to pay at delivery: {amount}.",
        "hinglish": "Delivery par itna dena hai: {amount}.",
        "hi": "डिलीवरी पर इतना देना है: {amount}।",
        "ta": "டெலிவரியின்போது செலுத்த வேண்டிய தொகை: {amount}.",
    },
    "pay_prepaid": {
        "en": "This order is already paid. There is nothing to pay at delivery.",
        "hinglish": "Is order ka payment ho chuka hai. Delivery par kuch nahi dena hai.",
        "hi": "इस ऑर्डर का भुगतान हो चुका है। डिलीवरी पर कुछ नहीं देना है।",
        "ta": "இந்த ஆர்டருக்குப் பணம் ஏற்கனவே செலுத்தப்பட்டது. டெலிவரியின்போது எதுவும் செலுத்த வேண்டாம்.",
    },
    "courier_known": {
        "en": "Your delivery person is {name}.",
        "hinglish": "Aapke delivery person hain {name}.",
        "hi": "आपके डिलीवरी पर्सन हैं {name}।",
        "ta": "உங்கள் டெலிவரி நபர் {name}.",
    },
    "courier_call": {
        "en": "You can call them from the top of this chat.",
        "hinglish": "Is chat mein upar se aap unhe call kar sakte hain.",
        "hi": "इस चैट में ऊपर से आप उन्हें कॉल कर सकते हैं।",
        "ta": "இந்த உரையாடலின் மேலே இருந்து அவரை அழைக்கலாம்.",
    },
    "courier_unknown": {
        "en": "No delivery person has been named yet. When our team names one, you will see the name and phone number here.",
        "hinglish": "Abhi koi delivery person tay nahi hua hai. Hamari team ke tay karte hi naam aur phone number yahan dikhega.",
        "hi": "अभी कोई डिलीवरी पर्सन तय नहीं हुआ है। हमारी टीम के तय करते ही नाम और फ़ोन नंबर यहाँ दिखेगा।",
        "ta": "டெலிவரி நபர் இன்னும் முடிவாகவில்லை. எங்கள் குழு முடிவு செய்ததும் பெயரும் தொலைபேசி எண்ணும் இங்கே தெரியும்.",
    },
    "what_time": {
        "en": "You choose the day and the part of the day. I can't promise an exact hour.",
        "hinglish": "Din aur slot aap chun sakte hain. Pakka ghanta main nahi bata sakta.",
        "hi": "दिन और समय का हिस्सा आप चुन सकते हैं। पक्का घंटा मैं नहीं बता सकता।",
        "ta": "நாளையும் நேரப் பகுதியையும் நீங்கள் தேர்ந்தெடுக்கலாம். சரியான மணி நேரத்தை என்னால் உறுதியாகச் சொல்ல முடியாது.",
    },
    "cant_answer": {
        "en": "I can't answer that here, but our delivery team can.",
        "hinglish": "Iska jawab main yahan nahi de sakta, lekin hamari delivery team de sakti hai.",
        "hi": "इसका जवाब मैं यहाँ नहीं दे सकता, लेकिन हमारी डिलीवरी टीम दे सकती है।",
        "ta": "இதற்கு என்னால் இங்கே பதில் சொல்ல முடியாது, ஆனால் எங்கள் டெலிவரி குழு சொல்லும்.",
    },
    "noted": {
        "en": "Noted. Our delivery team can see this with your order.",
        "hinglish": "Note kar liya. Hamari delivery team yeh aapke order ke saath dekh sakti hai.",
        "hi": "नोट कर लिया। हमारी डिलीवरी टीम इसे आपके ऑर्डर के साथ देख सकती है।",
        "ta": "குறித்துக்கொண்டேன். எங்கள் டெலிவரி குழு இதை உங்கள் ஆர்டருடன் பார்க்க முடியும்.",
    },
    "sorry": {
        "en": "I'm sorry about that.",
        "hinglish": "Iske liye maafi chahte hain.",
        "hi": "इसके लिए हम माफ़ी चाहते हैं।",
        "ta": "இதற்காக வருந்துகிறோம்.",
    },
    "no_problem": {
        "en": "No problem.",
        "hinglish": "Koi baat nahi.",
        "hi": "कोई बात नहीं।",
        "ta": "பரவாயில்லை.",
    },
    "same_address": {
        "en": "We'll keep the same address.",
        "hinglish": "Address wahi rahega.",
        "hi": "पता वही रहेगा।",
        "ta": "அதே முகவரியை வைத்துக்கொள்கிறோம்.",
    },
    "heard": {
        "en": "Thanks for letting me know.",
        "hinglish": "Batane ke liye shukriya.",
        "hi": "बताने के लिए धन्यवाद।",
        "ta": "சொன்னதற்கு நன்றி.",
    },
    "kind_unwell": {
        "en": "I'm sorry to hear that. I hope things get better soon.",
        "hinglish": "Yeh sunkar dukh hua. Umeed hai jaldi sab theek ho jayega.",
        "hi": "यह सुनकर दुख हुआ। उम्मीद है जल्दी सब ठीक हो जाएगा।",
        "ta": "இதைக் கேட்டு வருந்துகிறோம். விரைவில் எல்லாம் சரியாகட்டும்.",
    },
    "kind_loss": {
        "en": "I'm very sorry for your loss.",
        "hinglish": "Yeh sunkar bahut dukh hua. Hamari samvedna aapke saath hai.",
        "hi": "यह सुनकर बहुत दुख हुआ। हमारी संवेदनाएँ आपके साथ हैं।",
        "ta": "உங்கள் இழப்புக்கு ஆழ்ந்த வருத்தங்கள்.",
    },
    "kind_special": {
        "en": "I understand, this is important to you.",
        "hinglish": "Samajh gaye, yeh aapke liye zaroori hai.",
        "hi": "समझ गए, यह आपके लिए ज़रूरी है।",
        "ta": "புரிகிறது, இது உங்களுக்கு முக்கியமானது.",
    },
    "why_unreachable": {
        "en": "The courier noted that you could not be reached.",
        "hinglish": "Courier ne likha hai ki aapse sampark nahi ho paaya.",
        "hi": "कूरियर ने लिखा है कि आपसे संपर्क नहीं हो पाया।",
        "ta": "உங்களைத் தொடர்புகொள்ள முடியவில்லை என்று கூரியர் குறிப்பிட்டுள்ளார்.",
    },
    "why_address": {
        "en": "There was a problem with the address.",
        "hinglish": "Address mein kuch dikkat thi.",
        "hi": "पते में कुछ दिक्कत थी।",
        "ta": "முகவரியில் ஒரு சிக்கல் இருந்தது.",
    },
    "why_payment": {
        "en": "The cash payment could not be collected.",
        "hinglish": "Cash payment nahi ho paaya.",
        "hi": "नकद भुगतान नहीं हो पाया।",
        "ta": "பணத்தைப் பெற முடியவில்லை.",
    },
    "why_refused": {
        "en": "The courier noted that the parcel was not accepted.",
        "hinglish": "Courier ne likha hai ki parcel nahi liya gaya.",
        "hi": "कूरियर ने लिखा है कि पार्सल नहीं लिया गया।",
        "ta": "பார்சல் ஏற்கப்படவில்லை என்று கூரியர் குறிப்பிட்டுள்ளார்.",
    },
    "why_later": {
        "en": "The courier noted that you asked for another day.",
        "hinglish": "Courier ne likha hai ki aapne kisi aur din ke liye kaha tha.",
        "hi": "कूरियर ने लिखा है कि आपने किसी और दिन के लिए कहा था।",
        "ta": "நீங்கள் வேறு நாள் கேட்டதாக கூரியர் குறிப்பிட்டுள்ளார்.",
    },
    "team": {
        "en": "Talk to the team",
        "hinglish": "Team se baat karni hai",
        "hi": "टीम से बात करनी है",
        "ta": "உங்கள் குழுவுடன் பேச வேண்டும்",
    },
    "when": {
        "en": "Which day and slot would suit you?",
        "hinglish": "Aapke liye kaunsa din aur slot theek rahega?",
        "hi": "आपके लिए कौन-सा दिन और समय ठीक रहेगा?",
        "ta": "எந்த நாள், எந்த நேரம் உங்களுக்கு வசதி?",
    },
    "unclear": {
        "en": "Sorry, I didn't catch that.",
        "hinglish": "Maaf kijiye, samajh nahi paaye.",
        "hi": "माफ़ कीजिए, समझ नहीं पाए।",
        "ta": "மன்னிக்கவும், புரியவில்லை.",
    },
    "soon": {
        "en": "I understand you want it soon.",
        "hinglish": "Samajh gaye, aapko yeh jaldi chahiye.",
        "hi": "समझ गए, आपको यह जल्दी चाहिए।",
        "ta": "புரிகிறது, உங்களுக்கு இது சீக்கிரம் வேண்டும்.",
    },
    "got_place": {
        "en": "Got your exact location.",
        "hinglish": "Aapki exact location mil gayi.",
        "hi": "आपकी सटीक लोकेशन मिल गई।",
        "ta": "உங்கள் சரியான இருப்பிடம் கிடைத்தது.",
    },
    "no_links": {
        "en": "I can't open map links.",
        "hinglish": "Main map link nahi khol sakta.",
        "hi": "मैप लिंक यहाँ नहीं खुलते।",
        "ta": "மேப் லிங்குகளை இங்கே திறக்க முடியாது.",
    },
}

# Courier remarks are free text from the TMS. They are mapped to fixed,
# translated wording by keyword and are never echoed to customers verbatim.
_REASON_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("ADDRESS_ISSUE", "address_house", ("house number", "house no", "flat number", "incomplete")),
    ("ADDRESS_ISSUE", "address_landmark", ("landmark", "locate", "could not find", "not found")),
    ("ADDRESS_ISSUE", "address_pin", ("pincode", "pin code", "pin mismatch")),
    ("COD_NOT_READY", "cod_cash", ("cash", "money", "amount")),
    ("CUSTOMER_REFUSED", "refused_not_ordered", ("not ordered", "never ordered", "did not order", "didn't order")),
    ("CUSTOMER_REFUSED", "refused_door", ("door", "refused", "rejected")),
)
_REASON_DEFAULT = {"ADDRESS_ISSUE": "address_other", "COD_NOT_READY": "cod_other", "CUSTOMER_REFUSED": "refused_other"}
_REASONS: dict[str, dict[str, str]] = {
    "address_house": {
        "en": "the house number was missing from the address",
        "hinglish": "address mein house number nahi tha",
        "hi": "पते में मकान नंबर नहीं था",
        "ta": "முகவரியில் வீட்டு எண் இல்லாததால்",
    },
    "address_landmark": {
        "en": "our courier could not locate the address",
        "hinglish": "courier address dhoondh nahi paaye",
        "hi": "कूरियर पता नहीं ढूँढ पाए",
        "ta": "கூரியரால் முகவரியைக் கண்டுபிடிக்க முடியாததால்",
    },
    "address_pin": {
        "en": "the PIN code did not match the address",
        "hinglish": "PIN code address se match nahi hua",
        "hi": "पिन कोड पते से मेल नहीं खाया",
        "ta": "PIN குறியீடு முகவரியுடன் பொருந்தாததால்",
    },
    "address_other": {
        "en": "there was a problem with the address",
        "hinglish": "address mein kuch dikkat thi",
        "hi": "पते में कुछ समस्या थी",
        "ta": "முகவரியில் சிக்கல் இருந்ததால்",
    },
    "cod_cash": {
        "en": "the cash payment could not be collected",
        "hinglish": "cash payment nahi ho paaya",
        "hi": "नकद भुगतान नहीं हो सका",
        "ta": "பணம் வசூலிக்க முடியாததால்",
    },
    "cod_other": {
        "en": "the payment could not be completed",
        "hinglish": "payment complete nahi ho paaya",
        "hi": "भुगतान पूरा नहीं हो सका",
        "ta": "கட்டணம் செலுத்த முடியாததால்",
    },
    "refused_not_ordered": {
        "en": "was not recognised at delivery",
        "hinglish": "delivery ke waqt pehchana nahi gaya",
        "hi": "डिलीवरी के समय पहचाना नहीं गया",
        "ta": "டெலிவரியின்போது அடையாளம் காணப்படவில்லை",
    },
    "refused_door": {
        "en": "was declined at the door",
        "hinglish": "door par lene se mana kar diya gaya",
        "hi": "दरवाज़े पर लेने से मना कर दिया गया",
        "ta": "வாசலில் மறுக்கப்பட்டது",
    },
    "refused_other": {
        "en": "was declined at delivery",
        "hinglish": "delivery ke waqt lene se mana kar diya gaya",
        "hi": "डिलीवरी के समय लेने से मना कर दिया गया",
        "ta": "டெலிவரியின்போது மறுக்கப்பட்டது",
    },
}


def remark_reason(reason_code: str | None, courier_remark: str | None) -> str:
    """The reason for an opener, chosen from the courier remark by keyword. `render` words it."""
    remark = (courier_remark or "").casefold()
    return next(
        (k for code, k, words in _REASON_RULES if code == reason_code and any(w in remark for w in words)),
        _REASON_DEFAULT.get(reason_code or "", "address_other"),
    )


def _lang(language: str | None) -> str:
    return language if language in supported() else "en"


def _comma(language: str | None) -> str:
    return "، " if supported()[_lang(language)].rtl else ", "


def calendar(language: str | None) -> tuple[Sequence[str], Sequence[str], Mapping[str, str], str]:
    """Days from Monday, months, parts of the day and the comma between them."""
    lang, added = _lang(language), pack(language)
    if added:
        return added.days, added.months, added.slots, _comma(lang)
    return _DAY[lang], _MONTH[lang], _SLOT[lang], _comma(lang)


def format_date(value: date, language: str | None, today: date) -> str:
    days, months, _, comma = calendar(language)
    added = pack(language)
    relative = added.relative if added else _RELATIVE[_lang(language)]
    text = f"{days[value.weekday()]}{comma}{value.day} {months[value.month - 1]}"
    delta = (value - today).days
    if delta in (0, 1):
        text += f" ({relative[delta]})"
    return text


def slot_label(slot: str, language: str | None) -> str:
    return calendar(language)[2][slot]


def options_text(
    today: date, language: str | None, now_ist: datetime | None = None, slot: str | None = None, not_on: Collection[str] = ()
) -> str:
    return _comma(language).join(format_date(d, language, today) for d in eligible_dates(today, now_ist, slot, not_on))


def either(slots: Sequence[str], language: str | None) -> str:
    """The slots as a choice: "morning, afternoon or evening"."""
    words = [slot_label(slot, language) for slot in slots]
    if len(words) < 2:
        return "".join(words)
    return texts(_lang(language))["either"].format(some=_comma(language).join(words[:-1]), last=words[-1])


# Sent once when a customer writes in a language Relay does not converse in;
# the conversation then goes to a person (escalation reason names the
# language). Languages without a text of their own get the English one.
_UNSUPPORTED = {
    "en": "Sorry, we can't reply in your language automatically yet. A member of our team will contact you here soon.",
    "ne": "माफ गर्नुहोस्, हामी अझै तपाईंको भाषामा आफैं जवाफ दिन सक्दैनौं। हाम्रो टोलीका एक जनाले चाँडै यहाँ तपाईंलाई सम्पर्क गर्नेछन्।",
    "sd": "معاف ڪجو، اسان اڃا توهان جي ٻوليءَ ۾ پاڻمرادو جواب نٿا ڏئي سگهون. اسان جي ٽيم جو ڪو رڪن جلد هتي توهان سان رابطو ڪندو.",
}


def unsupported_notice(code: str) -> str:
    return _UNSUPPORTED.get(code, _UNSUPPORTED["en"])


def render(key: str, language: str | None, as_of: date | datetime, wording: str | None = None, **kwargs: object) -> str:
    """Render template `key`, or another `wording` of it. `as_of` is the IST date or, better, the IST
    datetime: with a time, today is only offered while a slot is still open.
    Date-valued kwargs are formatted in the language; `slots` and `open` are lists of slot names.
    `not_on` are days the customer ruled out: they are not offered again."""
    lang = _lang(language)
    now_ist = as_of if isinstance(as_of, datetime) else None
    today = as_of.date() if isinstance(as_of, datetime) else as_of
    eligible = eligible_dates(today, now_ist)
    wanted = kwargs.get("slot")
    values: dict[str, object] = {
        "options": options_text(today, lang, now_ist, wanted if wanted in SLOTS else None, kwargs.pop("not_on", ())),
        "open": either(SLOTS, lang),
        "first": format_date(eligible[0], lang, today),
        "last": format_date(last_allowed(today), lang, today),
    }
    for name, value in kwargs.items():
        if name in ("slot", "gone") and isinstance(value, str):
            values[name] = slot_label(value, lang)
        elif name == "slots" and isinstance(value, list | tuple):
            values[name] = _comma(lang).join(slot_label(v, lang) for v in value)
        elif name == "open" and isinstance(value, list | tuple):
            values[name] = either(value, lang)
        elif name == "reason" and isinstance(value, str):
            values[name] = reasons(lang)[value]
        elif isinstance(value, date):
            values[name] = format_date(value, lang, today)
        else:
            values[name] = value
    added = pack(lang)
    template = wording or (added.templates[key] if added else _T[key][lang])
    if key.startswith("opener_") and kwargs.get("tone") == "concise" and not added:
        greeting = {"en": "Hello from ", "hi": "नमस्ते! ", "hinglish": "Namaste! ", "ta": "வணக்கம்! "}
        template = template.removeprefix(greeting.get(lang, ""))
    return template.format(**values)


def texts(language: str) -> dict[str, str]:
    """Every reply in one language, by key, placeholders unfilled."""
    added = pack(language)
    return dict(added.templates) if added else {key: by_language[language] for key, by_language in _T.items()}


def reasons(language: str) -> dict[str, str]:
    """Every reason a first message can give, by key."""
    added = pack(language)
    return dict(added.reasons) if added else {key: by_language[language] for key, by_language in _REASONS.items()}
