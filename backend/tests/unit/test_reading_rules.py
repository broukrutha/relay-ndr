"""How messages are read, one general rule at a time, in every language.

Each rule is a way people really answer a delivery message, said in as many of
the fourteen languages as it applies to. The sentences are synthetic. The clock
is Friday 8 Jan 2027, 10:30 IST.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation.intents import intent
from relay.conversation.nlu import parse
from relay.core.clock import IST

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)
TODAY, SAT, MON = "2027-01-08", "2027-01-09", "2027-01-11"
CASES = []


def rule(name: str, messages: dict[str, list[str]], **expected) -> None:
    for lang, texts in messages.items():
        CASES.extend(pytest.param(lang, text, expected, id=f"{name}-{lang}-{text}") for text in texts)


# "On the 11th", typed in English letters the way each language says it.
rule("typed_date", {
    "te": ["11 tariku", "11 tedi", "11va tedi", "11 va tareeku", "11 tarikhu", "11 tedina"],
    "ta": ["11 thethi", "11am thethi", "11 aam thedhi", "11 am thedi"],
    "kn": ["11 tarikhu", "11ne tareekhu", "11 taariku"],
    "ml": ["11 theeyathi", "11am thiyathi", "11 tharikh"],
    "mr": ["11 tarkhela", "11 tarikhla"], "gu": ["11 tarikhe"], "bn": ["11 tarikhe"], "as": ["11 tarikhe"], "or": ["11 tarikha"],
    "hinglish": ["11 taarikh", "11 tarikh ko"],
}, date=MON, slot=None)
rule("typed_date_and_part", {
    "te": ["11 tariku udayam pampandi"], "ta": ["11am thethi kaalai"], "kn": ["11ne tareekhu beligge"],
}, date=MON, slot="morning")
rule("an_hour_stays_an_hour", {"en": ["11 am"], "ta": ["11 am"], "te": ["11 am"]}, date=None, slot="morning")
# Told not to book or confirm: never a yes.
rule("told_not_to_book", {
    "en": ["don't book it yet", "please do not confirm now", "ok but don't book", "book? not yet"],
    "hinglish": ["abhi book mat karo", "confirm mat karna abhi", "book na karo abhi", "abhi confirm nahi karna"],
    "hi": ["अभी बुक मत करो", "कन्फर्म मत कीजिए", "अभी कन्फर्म न करें", "बुक नहीं करना"],
    "ta": ["இப்போ புக் பண்ணாதீங்க", "கன்ஃபார்ம் பண்ண வேண்டாம்", "ippo book pannathinga"],
    "bn": ["এখন বুক করবেন না", "কনফার্ম কোরো না", "বুক করো না এখন"],
    "as": ["এতিয়া বুক নকৰিব", "কনফাৰ্ম নকৰিব", "বুক কৰিব নালাগে"],
    "mr": ["आत्ता बुक करू नका", "कन्फर्म करू नका", "बुक नको करू"],
    "te": ["ఇప్పుడు బుక్ చేయకండి", "కన్ఫర్మ్ చేయొద్దు", "బుక్ చేయవద్దు"],
    "kn": ["ಈಗ ಬುಕ್ ಮಾಡಬೇಡಿ", "ಕನ್ಫರ್ಮ್ ಮಾಡ್ಬೇಡಿ", "ಬುಕ್ ಮಾಡೋದು ಬೇಡ"],
    "gu": ["હમણાં બુક ના કરો", "કન્ફર્મ ના કરતા હજી", "બુક કરવાનું નથી"],
    "ml": ["ഇപ്പോൾ ബുക്ക് ചെയ്യരുത്", "കൺഫേം ചെയ്യണ്ട", "ബുക്ക് ചെയ്യല്ലേ"],
    "pa": ["ਹੁਣੇ ਬੁੱਕ ਨਾ ਕਰੋ", "ਕਨਫਰਮ ਨਾ ਕਰਿਓ", "ਬੁੱਕ ਨਹੀਂ ਕਰਨਾ"],
    "or": ["ଏବେ ବୁକ କରନ୍ତୁ ନାହିଁ", "କନଫର୍ମ କରନ୍ତୁନି", "ବୁକ କରିବେ ନାହିଁ"],
    "ur": ["ابھی بک نہ کریں", "کنفرم مت کرنا", "بک نہیں کرنا"],
}, yes=False, no=True, stop=False)

# Ruling out one day or time is not a plain yes.
rule("all_but_one", {
    "en": ["any day except saturday is fine", "anytime is fine but not in the evening", "other than tomorrow anything is ok"],
    "hinglish": ["saturday chhod ke kabhi bhi chalega", "shaam ke alawa theek hai"],
    "hi": ["शनिवार छोड़कर कभी भी चलेगा"],
    "ta": ["சனிக்கிழமை தவிர எப்ப வேணும்னாலும் சரி"],
    "mr": ["शनिवार सोडून कधीही चालेल", "सकाळ सोडून चालेल"],
    "bn": ["শনিবার ছাড়া যেকোনো দিন ঠিক আছে"],
    "te": ["శనివారం తప్ప ఎప్పుడైనా సరే"],
    "kn": ["ಶನಿವಾರ ಬಿಟ್ಟು ಯಾವಾಗಲಾದರೂ ಸರಿ"],
    "gu": ["શનિવાર સિવાય ગમે ત્યારે ચાલશે"],
    "ml": ["ശനിയാഴ്ച ഒഴികെ എപ്പോൾ വേണമെങ്കിലും ശരി"],
    "pa": ["ਸ਼ਨੀਵਾਰ ਛੱਡ ਕੇ ਕਦੇ ਵੀ ਠੀਕ ਹੈ"],
    "or": ["ଶନିବାର ଛାଡ଼ି ଯେକୌଣସି ସମୟ ଠିକ ଅଛି"],
    "ur": ["ہفتے کے علاوہ کبھی بھی ٹھیک ہے"],
    "as": ["শনিবাৰৰ বাহিৰে যিকোনো দিন ঠিক আছে"],
}, plain_yes=False, stop=False)

# No other day is wanted: the open proposal stands, and nothing is refused.
rule("no_change_wanted", {
    "en": ["no need to change, this is fine", "don't change it, keep this one"],
    "hinglish": ["doosra din nahi chahiye, yahi rakho", "change mat karo, yahi theek hai"],
    "hi": ["दूसरा दिन नहीं चाहिए, यही रखो", "बदलना नहीं है, यही ठीक है"],
    "ta": ["வேற நாள் வேண்டாம், இதுவே சரி"],
    "bn": ["অন্য দিন লাগবে না, এটাই ঠিক আছে"],
    "mr": ["दुसरा दिवस नको, हाच ठीक आहे"],
    "te": ["వేరే రోజు వద్దు, ఇదే సరే"],
    "kn": ["ಬೇರೆ ದಿನ ಬೇಡ, ಇದೇ ಸರಿ"],
    "gu": ["બીજો દિવસ નથી જોઈતો, આ જ રાખો"],
    "ml": ["വേറെ ദിവസം വേണ്ട, ഇത് തന്നെ മതി"],
    "pa": ["ਹੋਰ ਦਿਨ ਨਹੀਂ ਚਾਹੀਦਾ, ਇਹੀ ਠੀਕ ਹੈ"],
    "or": ["ଅନ୍ୟ ଦିନ ଦରକାର ନାହିଁ, ଏଇଟା ଠିକ ଅଛି"],
    "ur": ["کوئی اور دن نہیں چاہیے، یہی ٹھیک ہے"],
    "as": ["বেলেগ দিন নালাগে, এইটোৱেই ঠিক আছে"],
}, plain_yes=True, intent_not='rto')

# A day with a wedding, an exam or guests on it is not a request for that day.
rule("day_with_an_event", {
    "en": ["come on monday, tomorrow i have a wedding", "tomorrow i have a wedding, come on monday", "come on monday, tomorrow there is a function at home", "tomorrow there is a function at home, come on monday", "come on monday, tomorrow i have an exam", "tomorrow i have an exam, come on monday"],
    "hinglish": ["monday ko aana, kal shaadi hai ghar pe", "kal shaadi hai ghar pe, monday ko aana", "monday ko aana, kal mera exam hai", "kal mera exam hai, monday ko aana", "somvar ko bhejo, kal shaadi mein jana hai", "kal shaadi mein jana hai, somvar ko bhejo"],
    "hi": ["सोमवार को आना, कल घर में शादी है", "कल घर में शादी है, सोमवार को आना", "सोमवार को आना, कल परीक्षा है", "कल परीक्षा है, सोमवार को आना"],
    "ta": ["திங்கட்கிழமை வாங்க, நாளைக்கு வீட்ல கல்யாணம் இருக்கு", "நாளைக்கு வீட்ல கல்யாணம் இருக்கு, திங்கட்கிழமை வாங்க"],
    "bn": ["সোমবার আসবেন, কাল বাড়িতে বিয়ে আছে", "কাল বাড়িতে বিয়ে আছে, সোমবার আসবেন"],
    "as": ["সোমবাৰে আহিব, কাইলৈ ঘৰত বিয়া আছে", "কাইলৈ ঘৰত বিয়া আছে, সোমবাৰে আহিব"],
    "mr": ["सोमवारी या, उद्या घरी लग्न आहे", "उद्या घरी लग्न आहे, सोमवारी या"],
    "te": ["సోమవారం రండి, రేపు ఇంట్లో పెళ్లి ఉంది", "రేపు ఇంట్లో పెళ్లి ఉంది, సోమవారం రండి"],
    "kn": ["ಸೋಮವಾರ ಬನ್ನಿ, ನಾಳೆ ಮನೆಯಲ್ಲಿ ಮದುವೆ ಇದೆ", "ನಾಳೆ ಮನೆಯಲ್ಲಿ ಮದುವೆ ಇದೆ, ಸೋಮವಾರ ಬನ್ನಿ"],
    "gu": ["સોમવારે આવજો, કાલે ઘરે લગ્ન છે", "કાલે ઘરે લગ્ન છે, સોમવારે આવજો"],
    "ml": ["തിങ്കളാഴ്ച വരൂ, നാളെ വീട്ടിൽ കല്യാണമാണ്", "നാളെ വീട്ടിൽ കല്യാണമാണ്, തിങ്കളാഴ്ച വരൂ"],
    "pa": ["ਸੋਮਵਾਰ ਨੂੰ ਆਇਓ, ਕੱਲ੍ਹ ਘਰ ਵਿਆਹ ਹੈ", "ਕੱਲ੍ਹ ਘਰ ਵਿਆਹ ਹੈ, ਸੋਮਵਾਰ ਨੂੰ ਆਇਓ"],
    "or": ["ସୋମବାର ଆସନ୍ତୁ, କାଲି ଘରେ ବାହାଘର ଅଛି", "କାଲି ଘରେ ବାହାଘର ଅଛି, ସୋମବାର ଆସନ୍ତୁ"],
    "ur": ["پیر کو آئیں, کل گھر میں شادی ہے", "کل گھر میں شادی ہے, پیر کو آئیں"],
}, date=MON)
rule("day_with_an_event", {
    "en": ["tomorrow i have a wedding", "tomorrow there is a function at home", "tomorrow i have an exam"],
    "hinglish": ["kal shaadi hai ghar pe", "kal mera exam hai", "kal shaadi mein jana hai"],
    "hi": ["कल घर में शादी है", "कल परीक्षा है"],
    "ta": ["நாளைக்கு வீட்ல கல்யாணம் இருக்கு"],
    "bn": ["কাল বাড়িতে বিয়ে আছে"],
    "as": ["কাইলৈ ঘৰত বিয়া আছে"],
    "mr": ["उद्या घरी लग्न आहे"],
    "te": ["రేపు ఇంట్లో పెళ్లి ఉంది"],
    "kn": ["ನಾಳೆ ಮನೆಯಲ್ಲಿ ಮದುವೆ ಇದೆ"],
    "gu": ["કાલે ઘરે લગ્ન છે"],
    "ml": ["നാളെ വീട്ടിൽ കല്യാണമാണ്"],
    "pa": ["ਕੱਲ੍ਹ ਘਰ ਵਿਆਹ ਹੈ"],
    "or": ["କାଲି ଘରେ ବାହାଘର ଅଛି"],
    "ur": ["کل گھر میں شادی ہے"],
}, date=None)

# "That day" points back to the day named before it.
rule("that_day", {
    "en": ["there's a wedding on saturday, that day won't work"],
    "hinglish": ["shaniwar ko function hai, us din nahi ho payega"],
    "hi": ["शनिवार को पूजा है, उस दिन नहीं हो पाएगा"],
    "ta": ["சனிக்கிழமை விசேஷம் இருக்கு, அன்னிக்கு முடியாது"],
    "bn": ["শনিবার পুজো আছে, সেদিন হবে না"],
    "mr": ["शनिवारी पूजा आहे, त्या दिवशी जमणार नाही"],
    "te": ["శనివారం పూజ ఉంది, ఆ రోజు కుదరదు"],
    "kn": ["ಶನಿವಾರ ಪೂಜೆ ಇದೆ, ಅವತ್ತು ಆಗಲ್ಲ"],
    "gu": ["શનિવારે પૂજા છે, તે દિવસે નહીં ફાવે"],
    "ml": ["ശനിയാഴ്ച ഒരു കല്യാണമുണ്ട്, അന്ന് നടക്കില്ല"],
    "pa": ["ਸ਼ਨੀਵਾਰ ਨੂੰ ਪੂਜਾ ਹੈ, ਉਸ ਦਿਨ ਨਹੀਂ ਹੋਣਾ"],
    "or": ["ଶନିବାର ପୂଜା ଅଛି, ସେଦିନ ହେବ ନାହିଁ"],
    "ur": ["ہفتے کو تقریب ہے، اس دن نہیں ہو پائے گا"],
    "as": ["শনিবাৰে পূজা আছে, সেইদিনা নহ'ব"],
}, date=None, date_negated=True)

# "Why not" agrees; "why didn't you come" does not.
rule("why_not", {
    "en": ["why not, go ahead"],
    "hinglish": ["kyun nahi, kar do"],
    "hi": ["क्यों नहीं, कर दीजिए"],
    "ur": ["کیوں نہیں، کر دیجیے"],
    "pa": ["ਕਿਉਂ ਨਹੀਂ, ਕਰ ਦਿਓ"],
    "bn": ["কেন নয়, করে দিন"],
    "gu": ["કેમ નહીં, કરી દો"],
    "mr": ["का नाही, करून टाका"],
    "ta": ["ஏன் வேண்டாம், பண்ணுங்க"],
    "te": ["ఎందుకు కాదు, చేసేయండి"],
    "kn": ["ಯಾಕಿಲ್ಲ, ಮಾಡಿ"],
    "ml": ["പിന്നെന്താ, ചെയ്തോളൂ"],
    "or": ["କାହିଁକି ନୁହେଁ, କରିଦିଅନ୍ତୁ"],
    "as": ["কিয় নহ'ব, কৰি দিয়ক"],
}, yes=True, no=False)
rule("why_not", {
    "hinglish": ["kyun nahi aaye kal"],
    "hi": ["कल क्यों नहीं आए"],
    "ur": ["کل کیوں نہیں آئے"],
    "en": ["why didn't you come yesterday"],
}, yes=False)

# 14/2 is a house number, unless it is written like a date.
rule("house_numbers", {
    "en": ["house no 14/2, MG road", "flat 12/4 not 14/2"],
    "hinglish": ["makan number 14/2 hai, 12/4 nahi"],
    "bn": ["house no 14/2 hobe, 12/4 noy", "বাড়ি নম্বর ১৪/২, ১২/৪ নয়"],
    "as": ["ফ্লেট নং 10/2 হ’ব, 12/1 নহয়"],
    "gu": ["ઘર નંબર 14/2, 12/4 નહીં"],
}, date=None)
rule("house_numbers", {
    "en": ["come on 11/1"],
    "hinglish": ["11/1 ko bhej do"],
    "bn": ["১১/১ তারিখে আসুন"],
}, date=MON)

# A clock time decides between two parts of the day.
rule("clock_and_part", {
    "hinglish": ["kal dopahar 5 baje", "raat 7 baje aana"],
    "as": ["abeli 5 bojat ahibo", "আবেলি ৫ বজাত আহিব"],
    "en": ["come at 7 at night"],
    "hi": ["रात 7 बजे"],
}, slot='evening')
rule("clock_and_part", {
    "hinglish": ["kal dopahar 3 baje"],
}, slot='afternoon')
rule("clock_and_part", {
    "hinglish": ["raat 9 baje"],
}, slot=None)

# Ranges and open-ended clock times.
rule("clock_ranges", {
    "kn": ["ನಾಳೆ 5 ಗಂಟೆಯಿಂದ 7 ಗಂಟೆ"],
    "gu": ["કાલે 5 વાગ્યાથી 7", "4 પછી ગમે ત્યારે"],
    "te": ["రేపు 5 గంటల నుంచి 7"],
    "ml": ["നാളെ 5 മണി മുതൽ 7 മണി വരെ"],
    "or": ["କାଲି 5ଟାରୁ 7ଟା"],
    "mr": ["उद्या 5 ते 7", "४ नंतर कधीही"],
    "bn": ["কাল ৫টা থেকে ৭টা"],
    "ta": ["நாளைக்கு 5 மணிலிருந்து 7 மணி வரை"],
    "en": ["after 4 anytime"],
    "hinglish": ["4 ke baad kabhi bhi"],
    "hi": ["4 के बाद कभी भी"],
}, slot='evening')
rule("clock_ranges", {
    "gu": ["કાલે 10 વાગ્યાથી 12 વાગ્યા સુધી"],
}, slot='morning')

# One word for a day and its part; this evening is today.
rule("joined_words", {
    "te": ["రేప్పొద్దున్న రండి", "రేపొద్దున రండి"],
    "ta": ["நாளைக்காலை வாங்க"],
    "ml": ["നാളെരാവിലെ വരൂ"],
    "kn": ["ನಾಳೆಬೆಳಗ್ಗೆ ಬನ್ನಿ"],
}, date=SAT, slot='morning')
rule("joined_words", {
    "en": ["come this evening", "this evening is fine"],
    "te": ["ఈ సాయంత్రం రండి"],
    "kn": ["ಈ ಸಂಜೆ ಬನ್ನಿ"],
    "ta": ["இன்னைக்கு சாயங்காலம் வாங்க"],
    "hinglish": ["aaj shaam ko"],
    "bn": ["আজ সন্ধ্যায় আসুন"],
}, date=TODAY, slot='evening')

# A part of the day inside a place name is not a slot.
rule("place_names", {
    "en": ["near morning star school", "opposite evening market"],
    "hinglish": ["evening star hotel ke paas"],
    "mr": ["सकाळ टी हाऊसच्या बाजूला"],
    "or": ["ସନ୍ଧ୍ୟା ମନ୍ଦିର ପାଖରେ"],
    "bn": ["সকাল সন্ধ্যা স্টোরের পাশে"],
}, slot=None)
rule("place_names", {
    "hinglish": ["shaam ko mandir ke paas milunga"],
    "en": ["evening near the temple please come"],
}, slot='evening')

# The weather is a reason, not a question, unless they ask about it.
rule("weather", {
    "en": ["it is raining, come tomorrow"],
    "hinglish": ["barish ho rahi hai, kal aana", "aaj barish hai, kal theek rahega"],
    "hi": ["आज बारिश है, कल आना"],
    "bn": ["আজ বৃষ্টি হচ্ছে, কাল আসবেন"],
    "mr": ["आज पाऊस आहे, उद्या या"],
    "te": ["ఈరోజు వర్షం, రేపు రండి"],
    "kn": ["ಇವತ್ತು ಮಳೆ, ನಾಳೆ ಬನ್ನಿ"],
    "gu": ["આજે વરસાદ છે, કાલે આવજો"],
    "ml": ["ഇന്ന് മഴയാണ്, നാളെ വരൂ"],
    "pa": ["ਅੱਜ ਮੀਂਹ ਪੈ ਰਿਹਾ, ਕੱਲ੍ਹ ਆਇਓ"],
    "or": ["ଆଜି ବର୍ଷା ହେଉଛି, କାଲି ଆସନ୍ତୁ"],
    "ur": ["آج بارش ہے، کل آئیں"],
    "as": ["আজি বৰষুণ, কাইলৈ আহিব"],
    "ta": ["இன்னைக்கு மழை, நாளைக்கு வாங்க"],
}, date=SAT, intent_not='redirect')
rule("weather", {
    "en": ["will it rain tomorrow?", "will it rain tomorrow"],
    "hinglish": ["kal barish hogi kya"],
    "hi": ["कल बारिश होगी?"],
    "bn": ["কাল কি বৃষ্টি হবে?"],
}, intent='redirect')

# "Leave it for now" is a no for now.
rule("leave_it", {
    "hinglish": ["rehne do abhi", "abhi rehne do"],
    "hi": ["अभी रहने दो"],
    "or": ["ଥାଉ ଏବେ"],
    "pa": ["ਰਹਿਣ ਦਿਓ ਹੁਣ"],
    "ur": ["ابھی رہنے دیں"],
    "mr": ["राहू दे सध्या"],
    "bn": ["এখন থাক"],
    "en": ["leave it for now", "not now"],
}, date=None, no=True)

# Folded hands say please, thanks or sorry; alone they confirm nothing.
rule("folded_hands", {
    "en": ["please don't message me like this 🙏"],
    "hinglish": ["🙏"],
    "te": ["🙏🙏"],
    "ml": ["എപ്പോഴും ഇങ്ങനെ മെസ്സേജ് ഇടല്ലേ പ്ലീസ് 🙏"],
}, yes=False)
rule("folded_hands", {
    "hinglish": ["haan ji 🙏"],
    "en": ["ok 🙏"],
}, yes=True)

# Asking about a visit that did not happen is neither an answer nor a day.
rule("missed_visit", {
    "en": ["why didn't you come yesterday"],
    "hinglish": ["kal kyun nahi aaye the"],
    "hi": ["कल क्यों नहीं आए"],
    "ta": ["நேத்து ஏன் வரல"],
    "bn": ["কাল কেন আসেননি"],
    "as": ["কালি কিয় অহা নাছিল"],
    "mr": ["काल का आला नाहीत"],
    "te": ["నిన్న ఎందుకు రాలేదు"],
    "kn": ["ನಿನ್ನೆ ಯಾಕೆ ಬರಲಿಲ್ಲ"],
    "gu": ["ગઈકાલે કેમ ના આવ્યા"],
    "ml": ["ഇന്നലെ എന്താ വരാഞ്ഞത്"],
    "pa": ["ਕੱਲ੍ਹ ਕਿਉਂ ਨਹੀਂ ਆਏ"],
    "or": ["କାଲି କାହିଁକି ଆସିଲେ ନାହିଁ"],
    "ur": ["کل کیوں نہیں آئے"],
}, yes=False, date=None, stop=False)

# Hours written as words.
rule("hour_in_words", {
    "en": ["tomorrow at eleven o'clock"],
    "hinglish": ["kal gyarah baje aana"],
    "hi": ["कल ग्यारह बजे आना"],
    "ta": ["நாளை பதினொரு மணிக்கு வாங்க"],
    "bn": ["কাল এগারোটায় আসবেন"],
    "as": ["কাইলৈ এঘাৰ বজাত আহিব"],
    "mr": ["उद्या अकरा वाजता या"],
    "te": ["రేపు పదకొండు గంటలకు రండి"],
    "kn": ["ನಾಳೆ ಹನ್ನೊಂದು ಗಂಟೆಗೆ ಬನ್ನಿ"],
    "gu": ["કાલે અગિયાર વાગ્યે આવજો"],
    "ml": ["നാളെ പതിനൊന്ന് മണിക്ക് വരൂ"],
    "pa": ["ਕੱਲ੍ਹ ਗਿਆਰਾਂ ਵਜੇ ਆਇਓ"],
    "or": ["କାଲି ଏଗାରଟାରେ ଆସନ୍ତୁ"],
    "ur": ["کل گیارہ بجے آئیں"],
}, date=SAT, slot="morning")

# "2 parcels" is a count, also where the same ending says "2 o'clock".
rule("counting_parcels", {
    "en": ["I have 2 parcels, send both tomorrow"],
    "hinglish": ["mere 2 parcel hain, dono kal bhejo"],
    "hi": ["मेरे 2 पार्सल हैं, दोनों कल भेजो"],
    "bn": ["আমার 2টা পার্সেল আছে, কাল পাঠান"],
    "as": ["মোৰ 2টা পাৰ্চেল আছে, কাইলৈ পঠিয়াব"],
    "or": ["ମୋର 2ଟା ପାର୍ସଲ ଅଛି, କାଲି ପଠାନ୍ତୁ"],
}, date=SAT, slot=None)

# The spoken ending on a day or a part of the day (Malayalam -aa, -aanu).
rule("spoken_ending", {
    "ml": ["എനിക്ക് വൈകിട്ടാ സൗകര്യം", "വൈകിട്ടാണ് നല്ലത്", "വൈകുന്നേരമാ സൗകര്യം"],
}, slot="evening")
rule("spoken_ending", {"ml": ["ഉച്ചയ്ക്കാ നല്ലത്", "ഉച്ചക്കാ സൗകര്യം"]}, slot="afternoon")
rule("spoken_ending", {"ml": ["ഇന്നാ സൗകര്യം", "ഇന്നാണ് നല്ലത്"]}, date=TODAY)
rule("spoken_ending", {"ta": ["காலை வேண்டாம்"]}, slot=None, stop=False)  # the morning, not a call


# "Yes" and then a question about something else confirms nothing: Relay asks again.
rule("yes_and_another_topic", {
    "en": ["yes, where can I get good biryani near me", "oh yes, who is the prime minister"],
    "hinglish": ["haan, yahan achhi biryani kahan milegi"],
    "hi": ["हाँ, यहाँ अच्छी बिरयानी कहाँ मिलेगी"],
    "ta": ["ஆமா, இங்க நல்ல பிரியாணி எங்க கிடைக்கும்"],
    "bn": ["হ্যাঁ, এখানে ভালো বিরিয়ানি কোথায় পাওয়া যায়"],
    "as": ["হয়, ইয়াত ভাল বিৰিয়ানী ক'ত পোৱা যায়"],
    "mr": ["अरे हो, माझ्या जवळपास चांगली बिर्याणी कुठे मिळेल"],
    "te": ["అవును, ఇక్కడ మంచి బిర్యానీ ఎక్కడ దొరుకుతుంది"],
    "kn": ["ಹೌದು, ಇಲ್ಲಿ ಒಳ್ಳೆ ಬಿರಿಯಾನಿ ಎಲ್ಲಿ ಸಿಗುತ್ತೆ"],
    "gu": ["હા, અહીં સારી બિરયાની ક્યાં મળે"],
    "ml": ["അതെ, ഇവിടെ നല്ല ബിരിയാണി എവിടെ കിട്ടും"],
    "pa": ["ਹਾਂ, ਇੱਥੇ ਵਧੀਆ ਬਿਰਿਆਨੀ ਕਿੱਥੇ ਮਿਲੂ"],
    "or": ["ହଁ, ଏଠି ଭଲ ବିରିୟାନି କେଉଁଠି ମିଳିବ"],
    "ur": ["ہاں، یہاں اچھی بریانی کہاں ملے گی"],
}, yes=False, stop=False)
rule("yes_and_a_delivery_question", {
    "en": ["yes, what time will he come", "yes, who will deliver it", "yes, how much do I have to pay", "yes please, can I pay cash"],
    "hinglish": ["haan, kitne baje aaoge", "haan theek hai, kitna paisa dena hai"],
    "hi": ["हाँ, कितने बजे आएंगे", "हाँ, कितना पैसा देना है"],
    "ta": ["ஆமா, எத்தனை மணிக்கு வருவீங்க", "ஆமா, எவ்வளவு பணம் கொடுக்கணும்"],
    "bn": ["হ্যাঁ, কটার সময় আসবেন", "হ্যাঁ, কত টাকা দিতে হবে"],
    "as": ["হয়, কেইটা বজাত আহিব"],
    "mr": ["हो, किती वाजता येणार", "हो, किती पैसे द्यायचे"],
    "te": ["అవును, ఎన్ని గంటలకు వస్తారు", "అవును, ఎంత డబ్బు ఇవ్వాలి"],
    "kn": ["ಹೌದು, ಎಷ್ಟು ಗಂಟೆಗೆ ಬರ್ತೀರಾ", "ಹೌದು, ಎಷ್ಟು ದುಡ್ಡು ಕೊಡಬೇಕು"],
    "gu": ["હા, કેટલા વાગ્યે આવશો", "હા, કેટલા પૈસા આપવાના"],
    "ml": ["അതെ, എത്ര മണിക്ക് വരും", "അതെ, എത്ര പൈസ കൊടുക്കണം"],
    "pa": ["ਹਾਂ, ਕਿੰਨੇ ਵਜੇ ਆਓਗੇ", "ਹਾਂ, ਕਿੰਨੇ ਪੈਸੇ ਦੇਣੇ ਨੇ"],
    "or": ["ହଁ, କେତେଟା ବେଳେ ଆସିବେ", "ହଁ, କେତେ ଟଙ୍କା ଦେବାକୁ ହେବ"],
    "ur": ["ہاں، کتنے بجے آئیں گے", "ہاں، کتنے پیسے دینے ہیں"],
}, yes=True, stop=False)
# Somebody else was in a hurry: the customer did not ask for a fast delivery.
rule("he_was_in_a_hurry", {
    "en": ["The delivery boy was in a hurry", "he was in a hurry and left"], "hinglish": ["delivery wala jaldi chala gaya", "woh jaldi mein tha"],
    "hi": ["डिलीवरी वाला जल्दी चला गया"],
}, soon=False)
rule("send_it_fast", {
    "en": ["please deliver soon", "I was waiting, please send it soon", "it was urgent send it fast", "please hurry"], "hinglish": ["jaldi bhejo", "mera parcel jaldi bhej do"],
    "hi": ["जल्दी भेजो"], "ta": ["சீக்கிரம் அனுப்புங்க"],
}, soon=True)
# The "day after" of "any day after 5" is not the day after tomorrow.
rule("any_day_after_an_hour", {"en": ["any day after 5 pm", "any day after 6 in the evening is fine", "every day after 5 pm I am home"]},
     date=None, slot="evening", excludes=[])
rule("the_day_after", {"en": ["day after", "the day after", "send it the day after", "day after tomorrow"]}, date="2027-01-10")
# "But" that takes one out of all, and "but" that chooses one.
rule("any_day_but_one", {"en": ["any day but Monday", "all days but Monday", "any day apart from Monday", "any day but not Monday"]}, date=None, excludes=[MON])
rule("any_time_but_tomorrow", {"en": ["anytime but tomorrow", "any day aside from tomorrow", "any day apart from tomorrow"]}, date=None, excludes=[SAT])
rule("any_time_but_the_morning", {
    "en": ["any slot but morning", "any time but the morning", "anything but the morning", "any time but in the morning", "any time excluding the morning"],
}, slot=None, excludes=["morning"])
rule("any_day_but_the_best_is", {
    "en": ["I can't do any day but Monday", "any day but Monday is best", "any day but Monday would be better"],
}, date=MON, excludes=[])
rule("any_day_but_in_the_evening", {"en": ["any day but in the evening", "any day but after 6 pm"]}, date=None, slot="evening", excludes=[])
# Assamese "হয়" is also the verb "is", so beside a question Relay asks again.
rule("yes_that_may_be_a_verb", {"as": ["হয়, কিমান টকা দিব লাগিব"]}, yes=False, stop=False)


@pytest.mark.parametrize("lang,text,expected", CASES)
def test_reading(lang, text, expected):
    p = parse(text, NOW, lang)
    named = None if p.stop else intent(p)
    read = {
        "yes": p.yes,
        "no": p.no,
        "stop": p.stop,
        "slot": p.slot,
        "date": p.date.isoformat() if p.date else None,
        "date_negated": p.date_negated,
        "plain_yes": p.yes and not (p.no or p.changes or p.excludes),
        "excludes": [e if isinstance(e, str) else e.isoformat() for e in p.excludes],
        "soon": p.soon,
        "intent": named,
    }
    unwanted = expected.get("intent_not")
    assert {k: read[k] for k in expected if k != "intent_not"} == {k: v for k, v in expected.items() if k != "intent_not"}
    assert unwanted is None or named != unwanted
