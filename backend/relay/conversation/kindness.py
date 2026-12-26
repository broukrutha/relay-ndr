"""The words a language model's kind sentence may be made of.

A list of forbidden promises is never complete ("Shipping is complimentary.",
"You get half off."), so it is the other way round. In English and Hinglish
every word must stand on a short list of kind words, and one must show that
the sentence is about the customer. In the other languages the model only
chooses the kind of sentence; the sentence itself is Relay's own.
"""

from __future__ import annotations

import re

_ENGLISH = """
i i'm am we we're you you're your yourself yourselves he she he's she's they they're his her him them their it it's its itself this that that's these those there
is are was were be been being isn't wasn't aren't weren't do does don't doesn't didn't have has had haven't hasn't having must should shouldn't could couldn't can can't cannot
may might would wouldn't need needn't not no never nobody anyone any none nothing something much more most many less than too very so such quite really truly deeply sincerely rather
completely totally absolutely certainly surely fully especially always often sometimes just only also even still yet again a an the and but or if as at in on of for from to with without about
after before during while when what how why which who because all both own other another each every one than like out up through over into around away back
feel feels feeling feelings felt hear hears hearing heard see seeing know knowing known understand understands understandable understood sound sounds seem seems mean means meant
hope hopes hoping wish wishes wishing wished think thinking thought thoughts sorry apologies apologise apologize apology regret regrets sad saddened sadness loss losing lost passed
condolences heartfelt sympathy grief mourning deepest tough hard difficult difficulty rough heavy tiring tired exhausting exhausted hectic busy packed long short full lot lots
frustrating frustrated frustration annoying annoyed annoyance upset upsetting disappointing disappointed disappointment irritating stressful stress stressed worry worried worries worrying
anxious concern concerned concerning trouble troubled troubling inconvenience inconvenient bother unpleasant unfair confusing confused confusion painful pain hurt hurts bad worse worst terrible awful
mother mother's father father's mom mum mummy dad daddy papa parents parent son daughter wife husband brother sister family family's grandmother grandfather grandma grandpa baby child children
kids friend friends aunt uncle cousin loved ones everyone everybody someone home hospital doctor health healthy recover recovers recovering recovery speedy quick smooth well soon better best good
great nice lovely wonderful amazing fantastic beautiful special happy happiness joy joyful glad pleased proud exciting excited congratulations congrats blessings bless
wedding marriage married engagement birthday birth newborn anniversary festival celebration celebrating celebrations function graduation promotion exam exams results interview job new
fever ill illness sick unwell surgery operation accident injury injured ache headache cold cough flu rest resting sleep care careful gentle safe safely strong strength courage peace
rain rains raining rainy flood floods storm weather heat hot power traffic travel travelling traveling trip journey vacation holiday
work working office meeting meetings shift shifts studies study class classes college school week weeks weekend month months days time times moment moments minute hours occasion situation matter matters
wait waiting waited repeat repeating repeated yourself patience patient hurry hurried hurrying rush rushed rushing urgent urgency pressure pressing
thank thanks thankful grateful appreciate appreciated telling sharing explaining letting honest honesty kind kindness polite right true fair reasonable normal natural natural important
first comes come going goes gone happen happens happened life things thing way take taking took deserve deserved deserves hello hi welcome please forgive excuse pardon ok okay alright mind part
expect expected say said saying ask asked asking put point reason reasons feelings lately these days mean
"""
_ENGLISH_HEART = """
sorry apologies apologise apologize apology understand understandable understood hope wish wishes condolences sympathy congratulations congrats blessings happy glad lovely wonderful great
frustrating frustrated annoying upset upsetting disappointing disappointed stressful worry worried worries tough hard difficult rough tiring tired hectic busy trouble inconvenience right true
care rest thank thanks appreciate patience unfair unpleasant painful bad fair reasonable hurry rush
exhausting exhausted confusing loss safe
"""
_HINGLISH = """
yeh ye yah yahi wo woh vo us is in un unka unke unki unhe unko aap aapka aapke aapki aapko apna apne apni mujhe mujhko main mai mein me hum hame hamein humein hume mere meri mera
sunkar sunke sun kar ke ki ka ko se par pe bhi hi to toh aur ya jo jab tab kab kitna kitni kitne bahut bohot bahot thoda thodi zyada itna itni itne sach sachmuch vaakai waqai bilkul sahi theek thik accha achha acha achchha
bura laga lagi lagta lagti lag raha rahi rahe dukh dukhi afsos khed hua hui hue huye hai hain ho hon hoon hun hu tha thi the hota hoti hote hona hone
khayal khyal khayaal dhyan dhyaan rakhiye rakhiyega rakhein rakhen rakhe rakhna rakhiyega maaf maf muaf kshama shama kijiye kijiyega kijie karein karen karna sorry
pareshani pareshan takleef taklif dikkat dikkatein mushkil mushkilein asuvidha chinta tension stress gussa naraz narazgi samajh samjh samajhta samajhti samajhte samjha samjhi samajhna sakta sakti sakte
gaya gayi gaye aata aati aate jaldi jaldbaazi busy vyast bhaagdaud bhagdaud vyastata thakaan thakan thaka thaki thake lamba lambi lambe din dino dinon hafta hafte samay waqt time
koi baat nahi nahin nhi na mat bas badhai badhaai mubarak mubaarak shubhkamnayein shubhkaamnayein khushi khush shaadi shadi janamdin janmdin tyohar tyohaar parivar pariwar ghar gharwale gharwalon
mummy mammi maa papa pitaji mataji mata pita beta beti bhai behen bahan behan dadi dada nani nana patni pati bachcha bacche bachche bachchon sab sabhi sabko logon log sehat sehatmand tabiyat tabiyet
jaldi thik swasth bimar beemar bukhar hospital aspataal doctor ilaaj operation accident chot dard aaram aaraam pehle pahle zaroori jaruri zaruri zindagi hausla himmat dhanyavaad dhanyawad shukriya
bataane batane batana bataya liye intezaar intzaar baar dobara kehna kahna kehne kahne pad pada padi padta padti padna chahiye tha umeed ummeed asha duniya achhi acchi achchi naya nayi naye naukri kaam office
mausam baarish barish garmi sardi traffic safar yatra exam pariksha college school padhai such saath
"""
_HINGLISH_HEART = """
bura dukh dukhi afsos khed khayal khyal khayaal dhyan dhyaan maaf maf muaf kshama shama sorry pareshani pareshan takleef taklif dikkat mushkil asuvidha samajh samjh samajhta samajhti samajhte samjha
badhai badhaai mubarak mubaarak shubhkamnayein shubhkaamnayein khushi khush dhanyavaad dhanyawad shukriya baat sahi umeed ummeed
"""
WORDS = {
    "en": (frozenset(_ENGLISH.split()), frozenset(_ENGLISH_HEART.split())),
    "hinglish": (frozenset(_HINGLISH.split()), frozenset(_HINGLISH_HEART.split())),
}

# language: (what the model's sentence is about, Relay's own sentence), the most personal first:
# good news, bad news, trouble, a hurry, and thanks for telling.
OWN = {
    "hi": (("बधाई|मुबारक|शुभकाम|ख़ुशी|खुशी", "आपको बहुत बधाई!"), ("सुनकर|दुख|दुःख|ध्यान रख|याल रख|संवेदना|स्वस्थ", "यह सुनकर दुख हुआ, अपना ध्यान रखिए।"),
           ("माफ|क्षमा|खेद|परेशानी|असुविधा|तकलीफ", "माफ़ कीजिए, आपको परेशानी हुई।"), ("जल्दी|भागदौड़|व्यस्त", "आपकी जल्दी समझ में आती है।"),
           ("समझ|धन्यवाद|शुक्रिया|कोई बात नहीं", "बताने के लिए धन्यवाद।")),
    "ta": (("வாழ்த்து|மகிழ்ச்சி", "உங்களுக்கு மனமார்ந்த வாழ்த்துகள்!"), ("வருத்தமாக|கவனமாக|குணமடைய|இரங்கல்", "கேட்க வருத்தமாக இருக்கிறது, கவனமாக இருங்கள்."),
           ("மன்னிக்க|மன்னிப்பு|சிரமம்|சிரமத்த", "மன்னிக்கவும், உங்களுக்கு சிரமம் ஏற்பட்டது."), ("அவசர", "உங்கள் அவசரம் புரிகிறது."),
           ("புரிகிற|புரிந்த|நன்றி|பரவாயில்லை", "சொன்னதற்கு நன்றி.")),
    "te": (("అభినందన|శుభాకాంక్ష|సంతోష", "మీకు అభినందనలు!"), ("బాధగా|జాగ్రత్త|కోలుకో|సానుభూతి", "వినడానికి బాధగా ఉంది, జాగ్రత్తగా ఉండండి."),
           ("క్షమించ|ఇబ్బంది", "క్షమించండి, మీకు ఇబ్బంది కలిగింది."), ("తొందర|బిజీ|హడావుడి", "మీ తొందర నాకు అర్థమైంది."),
           ("అర్థమ|అర్థం|ధన్యవాద|పర్వాలేదు|ఫర్వాలేదు", "అర్థమైంది, చెప్పినందుకు ధన్యవాదాలు.")),
    "kn": (("ಅಭಿನಂದನೆ|ಶುಭಾಶಯ|ಸಂತೋಷ", "ನಿಮಗೆ ಅಭಿನಂದನೆಗಳು!"), ("ಬೇಸರ|ದುಃಖ|ಹುಷಾರ|ಜಾಗ್ರತೆ|ಚೇತರಿಸ", "ಕೇಳಿ ಬೇಸರವಾಯಿತು, ಹುಷಾರಾಗಿರಿ."),
           ("ಕ್ಷಮಿಸ|ತೊಂದರೆ", "ಕ್ಷಮಿಸಿ, ನಿಮಗೆ ತೊಂದರೆಯಾಗಿದೆ."), ("ಆತುರ|ಅವಸರ", "ನಿಮ್ಮ ಆತುರ ಅರ್ಥವಾಗುತ್ತದೆ."), ("ಅರ್ಥ|ಧನ್ಯವಾದ|ಪರವಾಗಿಲ್ಲ", "ತಿಳಿಸಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು.")),
    "ml": (("അഭിനന്ദന|ആശംസ|സന്തോഷ", "നിങ്ങൾക്ക് അഭിനന്ദനങ്ങൾ!"), ("വിഷമ|സങ്കട|ശ്രദ്ധിക്ക", "കേട്ടതിൽ വിഷമമുണ്ട്, ശ്രദ്ധിക്കണേ."),
           ("ക്ഷമിക്ക|ബുദ്ധിമുട്ട", "ക്ഷമിക്കണം, നിങ്ങൾക്ക് ബുദ്ധിമുട്ടുണ്ടായി."), ("തിരക്ക|ധൃതി", "നിങ്ങളുടെ തിരക്ക് എനിക്ക് മനസ്സിലാകുന്നു."),
           ("മനസ്സിലാ|നന്ദി|സാരമില്ല", "പറഞ്ഞതിന് നന്ദി.")),
    "mr": (("अभिनंदन|शुभेच्छा|आनंद", "तुमचे मनापासून अभिनंदन!"), ("ऐकून|वाईट वाट|काळजी घ|दुःख", "ऐकून वाईट वाटले, काळजी घ्या."),
           ("माफ|क्षम|त्रास", "माफ करा, तुम्हाला त्रास झाला."), ("घाई|गडबड", "तुमची घाई मला समजते."), ("समज|धन्यवाद|हरकत नाही", "सांगितल्याबद्दल धन्यवाद.")),
    "gu": (("અભિનંદન|શુભેચ્છા|આનંદ", "તમને ખૂબ અભિનંદન!"), ("સાંભળીને|દુઃખ|દુખ|ધ્યાન રાખ|કાળજી", "સાંભળીને દુઃખ થયું, તમારું ધ્યાન રાખજો."),
           ("માફ|ક્ષમા|તકલીફ", "માફ કરશો, તમને તકલીફ થઈ."), ("ઉતાવળ", "તમારી ઉતાવળ હું સમજું છું."), ("સમજ|આભાર|વાંધો નહીં", "જણાવવા બદલ આભાર.")),
    "bn": (("অভিনন্দন|শুভেচ্ছা|আনন্দ", "আপনাকে অনেক অভিনন্দন!"), ("শুনে|খারাপ লাগ|যত্ন|সাবধানে|সমবেদনা", "শুনে খারাপ লাগল, নিজের যত্ন নিন।"),
           ("দুঃখিত|কষ্ট|ক্ষমা|অসুবিধা", "দুঃখিত, আপনার কষ্ট হয়েছে।"), ("তাড়া", "আপনার তাড়া আছে, বুঝতে পারছি।"), ("বুঝ|ধন্যবাদ", "জানানোর জন্য ধন্যবাদ।")),
    "as": (("অভিনন্দন|শুভেচ্ছা", "আপোনাক বহুত অভিনন্দন!"), ("শুনি|বেয়া লাগ|যত্ন", "শুনি বেয়া লাগিল, নিজৰ যত্ন ল'ব।"),
           ("দুঃখিত|অসুবিধা|ক্ষমা", "দুঃখিত, আপোনাৰ অসুবিধা হ'ল।"), ("খৰখেদা", "আপোনাৰ খৰখেদা মই বুজি পাইছোঁ।"), ("বুজি|ধন্যবাদ", "জনোৱাৰ বাবে ধন্যবাদ।")),
    "pa": (("ਵਧਾਈ|ਮੁਬਾਰਕ|ਖੁਸ਼ੀ", "ਤੁਹਾਨੂੰ ਬਹੁਤ ਵਧਾਈਆਂ!"), ("ਸੁਣ ਕੇ|ਦੁੱਖ|ਖਿਆਲ|ਧਿਆਨ ਰੱਖ", "ਸੁਣ ਕੇ ਦੁੱਖ ਹੋਇਆ, ਆਪਣਾ ਖਿਆਲ ਰੱਖੋ।"),
           ("ਮਾਫ|ਮੁਆਫ|ਤਕਲੀਫ", "ਮਾਫ਼ ਕਰਨਾ, ਤੁਹਾਨੂੰ ਤਕਲੀਫ਼ ਹੋਈ।"), ("ਕਾਹਲੀ|ਜਲਦੀ", "ਮੈਂ ਸਮਝਦਾ ਹਾਂ, ਤੁਸੀਂ ਕਾਹਲੀ ਵਿੱਚ ਹੋ।"), ("ਸਮਝ|ਧੰਨਵਾਦ|ਕੋਈ ਗੱਲ ਨਹੀਂ", "ਦੱਸਣ ਲਈ ਧੰਨਵਾਦ।")),
    "or": (("ଅଭିନନ୍ଦନ|ଶୁଭେଚ୍ଛା", "ଆପଣଙ୍କୁ ବହୁତ ଅଭିନନ୍ଦନ!"), ("ଶୁଣି|ଦୁଃଖ|ଯତ୍ନ", "ଶୁଣି ଦୁଃଖ ଲାଗିଲା, ନିଜର ଯତ୍ନ ନିଅନ୍ତୁ।"),
           ("କ୍ଷମା|ଅସୁବିଧା", "କ୍ଷମା କରିବେ, ଆପଣଙ୍କୁ ଅସୁବିଧା ହେଲା।"), ("ତରତର", "ଆପଣଙ୍କ ତରତର ମୁଁ ବୁଝୁଛି।"), ("ବୁଝ|ଧନ୍ୟବାଦ", "ଜଣାଇଥିବାରୁ ଧନ୍ୟବାଦ।")),
    "ur": (("مبارک|خوشی", "آپ کو بہت مبارک ہو!"), ("افسوس|دکھ|خیال رکھ", "یہ سن کر افسوس ہوا، اپنا خیال رکھیے۔"),
           ("معاف|معذرت|پریشانی|تکلیف", "معاف کیجیے، آپ کو پریشانی ہوئی۔"), ("جلدی", "آپ کی جلدی سمجھ میں آتی ہے۔"), ("سمجھ|شکریہ|کوئی بات نہیں", "بتانے کا شکریہ۔")),
}


def kind(text: str, language: str) -> str | None:
    """What may be shown for the model's sentence: itself, Relay's own, or nothing."""
    if language in WORDS:
        allowed, heart = WORDS[language]
        said = re.findall(r"[a-z']+", text.casefold().replace("\u2019", "'"))
        said = [word.strip("'") for word in said]
        said = [word for i, word in enumerate(said) if word != "get" or said[i + 1 : i + 2] not in (["well"], ["better"])]
        return text if all(word in allowed for word in said if word) and not heart.isdisjoint(said) else None
    plain = text.replace("\u093c", "").replace("\u0a3c", "")  # with or without the dot below
    return next((own for about, own in OWN.get(language, ()) if re.search(about.replace("\u093c", "").replace("\u0a3c", ""), plain)), None)
