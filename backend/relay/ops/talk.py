"""Ordinary words around a delivery: how somebody behaved, family, feelings, occasions, and what an operator writes.

Only the translations on the desk (interpreter.py) use them, beside the words
Relay's rules know. A language model may see a word only when it stands on one
of these lists, because no rule can tell every Indian name from a word.

"word" also stands for the word with one of the ENDINGS of its script.
"stem*" stands for a verb or adverb with any ending of up to eight letters. A
stem must not begin a name.
"""

from __future__ import annotations

from functools import lru_cache

WORDS = {
    "te": """
        వాడు వాళ్ళు వాళ్లు అతను అతని ఆమె ఆయన మనిషి కోపం అరిచ* అరుస్తు* తిట్టా* తిట్టి* మాట్లాడ* మాట్లాడు* ఎక్కువ తక్కువ దురుసు మర్యాద అబద్ధం అబద్ధాలు నిజం తప్పు బాధ
        సంతోషం విసుగు చిరాకు అలసిపో* కష్టం సులభం తొందర తొందరగా నెమ్మదిగా ఆలస్యం అత్యవసరం అవసరం ముఖ్యం పెళ్ళి పెళ్లి పుట్టినరోజు పుట్టిన పండుగ పండగ బహుమతి గిఫ్ట్ పరీక్ష
        ఆసుపత్రి ఆస్పత్రి జ్వరం ఆరోగ్యం ప్రయాణం ఊరు ఊరి ఊళ్ళో ఊర్లో బయట బయటకు లోపల దుకాణం తలుపు గేటు పొరుగు పొరుగింటి పక్కింటి అన్నయ్య తమ్ముడు తమ్ముడి అక్క చెల్లి చెల్లెలు నాన్న భార్య
        భర్త కూతురు కూతురి కొడుకు పిల్లలు పిల్లల స్నేహితుడు స్నేహితురాలు బంధువులు తాతయ్య అమ్మమ్మ నానమ్మ వెళ్ళా* వెళ్ళి* వెళ్లా* వెళ్లి* వెళ్తు* వస్తా* వచ్చా* వచ్చి* వచ్చే* ఇచ్చా* ఇచ్చి* ఇస్తా* ఇవ్వం* ఇవ్వలే*
        తీసుకు* తీసుకో* తీసుకె* పెట్టా* పెట్టి* పెట్టం* చూసా* చూశా* చూస్తు* అడిగా* అడిగి* చెప్పా* చెప్పి* చెప్పలే* చేసా* చేశా* చేస్తు* చేయలే* చేయం* ఉన్నా* ఉంటా* ఉండం* ఉండ* లేదు లేను లేరు లేడు లేకపో* అందలే* అందిం* దొరక*
        పంపిం* పంపలే* పంపం* రాలే* రాకపో* కావాలి కావాలని అనుకు* తెలియ* తెలుసు మర్చిపో* మళ్ళీ మళ్లీ ఎప్పుడూ ఇంకా అప్పటికే రెండుసార్లు మూడుసార్లు రోజులు రోజుల వారం డబ్బు డబ్బులు కారణం సమస్య ఫిర్యాదు కొత్త పాత విరిగి* పాడై* పాడయ్యి*
        ఎందుకు ఎవరూ ఎవరో ఏమీ ఏదో అందుకే అయితే కానీ మరియు లేదా ఇలా అలా ఎలా ఒకసారి దయచేసి అర్థం వర్షం ఎండ దూరం దగ్గర వేరే కోసం వరకు తర్వాత ముందు తెలుగులో ఇంగ్లీష్ ఆపండి రాకూడదు మాటిమాటికి""",
    "ta": """
        அவன் அவர் அவர்கள் அவள் மனிதர் ஆள் கோபம் கோபமாக கத்தி* கத்து* திட்டி* திட்டு* பேசி* பேசு* பேசின* மிகவும் ரொம்ப அதிகம் குறைவு மரியாதை பொய் உண்மை தவறு தப்பு வருத்தம் சந்தோஷம் மகிழ்ச்சி எரிச்சல் சோர்வு கஷ்டம் சிரமம்
        எளிது அவசரம் அவசரமாக சீக்கிரம் சீக்கிரமாக மெதுவாக தாமதம் முக்கியம் தேவை கல்யாணம் திருமணம் பிறந்தநாள் பிறந்த பண்டிகை விழா பரிசு தேர்வு மருத்துவமனை காய்ச்சல் உடம்பு உடல்நிலை பயணம் ஊர் ஊருக்கு ஊரில் ஊரிலிருந்து வெளியூர் வெளியே உள்ளே கடை கதவு
        பக்கத்து பக்கம் அண்ணன் தம்பி அக்கா தங்கை அப்பா அம்மா மனைவி கணவர் மகள் மகன் குழந்தை குழந்தைகள் நண்பர் தோழி உறவினர் தாத்தா பாட்டி போயிருக்* போயிட்* போயிரு* போகிற* போறே* போனே* போய் வந்து* வந்தா* வருவீ* வருகிற* வரல* வராத* கொடுக்* கொடுத்* குடுக்* குடுத்*
        தருகிற* தருவீ* எடுத்* எடுக்க* வைத்* வைக்* வச்சி* பார்த்* பார்க்* கேட்டே* கேட்டு* சொன்ன* சொல்ல* சொல்லு* செய்ய* செய்த* பண்ண* பண்ணி* இருக்* இருந்* இல்லாம* கிடைக்* அனுப்ப* அனுப்பு* வேண்டு* நினைக்* நினைத்* தெரிய* தெரியு* மறந்* மீண்டும் மறுபடியும் எப்போதும் இன்னும் ஏற்கனவே
        இரண்டுமுறை இரண்டு மூன்று முறை நாட்கள் நாளாக வாரம் பணம் காரணம் பிரச்சனை புகார் புதிய பழைய உடைந்* கெட்டு* ஏன் யாரும் யாரோ எதுவும் ஏதோ அதனால் ஆனால் மற்றும் அல்லது இப்படி அப்படி எப்படி ஒருமுறை தயவுசெய்து புரிய* மழை வெயில் தூரம் அருகில் வேறு வேற வரை பிறகு முன்
        அப்புறம் முழுசா கையில டெஸ்ட் சர்வீஸ் எழுதியது முடியுமா முடியாது முடியல""",
    "hi": """
        वह वो उसने उन्होंने उनको आदमी गुस्सा गुस्से गुस्से में चिल्ला* बदतमीज़ी बदतमीजी बदतमीज़ बदतमीज गाली गालियां बोल* ज्यादा ज़्यादा कम तमीज़ इज्जत झूठ झूठा सच गलत ग़लत दुख खुश खुशी परेशान परेशानी थक* मुश्किल आसान जल्दी जल्द धीरे देर देरी ज़रूरी जरूरी ज़रूरत जरूरत शादी
        जन्मदिन त्योहार त्यौहार तोहफा तोहफ़ा उपहार गिफ्ट परीक्षा अस्पताल हॉस्पिटल बुखार तबीयत बीमार सफर सफ़र यात्रा गांव गाँव शहर बाहर अंदर दुकान दरवाज़ा दरवाजा दरवाज़े पड़ोसी पड़ोस भाई भैया बहन दीदी पिता पापा पिताजी माँ मां मम्मी पत्नी पति बेटी बेटा बेटे बच्चा बच्चे बच्चों दोस्त
        रिश्तेदार दादा दादी नाना नानी चाचा चाची गया गई गए गयी जाऊं* जाएग* आएग* आऊं* आया आई आए आयी आकर जाकर दिया दी दिए देकर दूंगा दूंगी देंगे लिया ली लेकर लूंगा रखा रखी रखकर रख* देखा देखी देखकर पूछा पूछकर कहा कहकर बताया बताओ किया करके करेंगे करूंगा
        करूंगी रहूं* रहेंगे रहता रहती मिला मिली मिलेगा मिलेगी भेजा भेज* मांगा माँगा मांग* समझ* भूल* पता मालूम सोचा दोबारा फिर हमेशा कभी अभी तक पहले बार दिन दिनों हफ्ता हफ्ते पैसा पैसे कारण वजह समस्या दिक्कत शिकायत नया नई पुराना पुरानी टूटा टूटी खराब ख़राब क्यों कोई किसी कुछ इसलिए
        लेकिन मगर और या ऐसे वैसे कैसे एक कृपया बारिश धूप दूर पास दूसरा दूसरी दूसरे सकता सकती सकते क्या बहुत काफी टेस्ट सर्विस अधूरा सफल""",
    "mr": """
        तो ती तिने त्याने त्यांनी माणूस राग रागाने ओरड* शिवी बोलल* खूप जास्त उद्धट खोटं खोटे खरं चूक चुकीचे चुकीचं दुःख आनंद त्रास थकल* कठीण सोपं लवकर हळू उशीर महत्त्वाचं गरज लग्न वाढदिवस सण भेटवस्तू परीक्षा रुग्णालय दवाखाना ताप तब्येत आजारी प्रवास गाव गावी बाहेर आत दुकान दरवाजा
        शेजारी भाऊ दादा बहीण ताई वडील बाबा आई बायको नवरा मुलगी मुलीचा मुलगा मुलं मित्र मैत्रीण नातेवाईक आजोबा आजी गेलो गेले गेली आलो आले आली आला दिला दिली दिले देऊ देईन घेतला घेतली घेतले घेऊ घेईन ठेवा ठेवला ठेवले पाहिला पाहिले विचारला विचारले सांगितले सांगितलं केला केली केले करेन असेन
        असतो असते मिळाला मिळाली मिळाले मिळेल मिळतील पाठवला पाठवले पाठवा मागितले समज* विसरल* माहीत परत नेहमी कधीच अजून आधीच वेळा दिवस आठवडा पैसे कारण समस्या अडचण तक्रार नवीन जुना तुटलेला तुटला खराब का कोणी काही म्हणून पण आणि किंवा असं कसं एकदा कृपया पाऊस ऊन लांब जवळ जवळपास दुसरा दुसरी शकतो
        शकते शकता चांगली चांगला चांगले भेट अरे यशस्वी""",
    "kn": """
        ಅವನು ಅವರು ಅವಳು ಮನುಷ್ಯ ಕೋಪ ಕೋಪದಿಂದ ಕೂಗಾ* ಬೈದ* ಮಾತನಾಡ* ಮಾತಾಡ* ತುಂಬಾ ಹೆಚ್ಚು ಕಡಿಮೆ ಮರ್ಯಾದೆ ಒರಟು ಸುಳ್ಳು ನಿಜ ತಪ್ಪು ಬೇಸರ ಸಂತೋಷ ಖುಷಿ ಕಿರಿಕಿರಿ ಸುಸ್ತ* ಕಷ್ಟ ಸುಲಭ ಬೇಗ ನಿಧಾನ ತಡ ತುರ್ತು ಆತುರ ಅಗತ್ಯ ಮುಖ್ಯ ಮದುವೆ ಹುಟ್ಟುಹಬ್ಬ ಹಬ್ಬ ಉಡುಗೊರೆ ಪರೀಕ್ಷೆ ಆಸ್ಪತ್ರೆ ಜ್ವರ ಆರೋಗ್ಯ ಪ್ರಯಾಣ ಊರು ಊರಿಗೆ
        ಊರಲ್ಲಿ ಹೊರಗೆ ಒಳಗೆ ಅಂಗಡಿ ಬಾಗಿಲು ಪಕ್ಕದ ಅಣ್ಣ ತಮ್ಮ ಅಕ್ಕ ತಂಗಿ ಅಪ್ಪ ಅಮ್ಮ ಹೆಂಡತಿ ಗಂಡ ಮಗಳು ಮಗಳ ಮಗ ಮಕ್ಕಳು ಸ್ನೇಹಿತ ಸಂಬಂಧಿ ಅಜ್ಜ ಅಜ್ಜಿ ಹೋಗಿದ್ದೆ* ಹೋಗಿದ್ದೇ* ಹೋಗುತ್* ಹೋಗಿ ಹೋಗಿದ್ದಾ* ಬಂದಿ* ಬಂದರು ಬಂದೆ ಬರುತ್* ಬರಲಿಲ್ಲ ಬರ್ತ* ಕೊಟ್ಟ* ಕೊಡು* ಕೊಡಿ ಕೊಡಬ* ತೆಗೆದು* ತಗೊ* ಇಟ್ಟ* ಇಡಿ ನೋಡಿ* ನೋಡಲ* ಕೇಳಿ* ಕೇಳು*
        ಹೇಳಿ* ಹೇಳು* ಮಾಡಿ* ಮಾಡಲ* ಮಾಡುತ್* ಮಾಡ್ತ* ಇದ್ದೆ ಇದ್ದೇನೆ ಇದ್ದರು ಇರುತ್* ಇರಲಿಲ್ಲ ಸಿಕ್ಕಿ* ಸಿಗು* ಸಿಗಲ* ಕಳಿಸ* ಕಳುಹಿಸ* ಬೇಕು ಬೇಕಾಗಿ* ಅನ್ಕೊ* ಗೊತ್ತಿ* ಮರೆತ* ಮತ್ತೆ ಯಾವಾಗಲೂ ಇನ್ನೂ ಆಗಲೇ ಸಲ ಬಾರಿ ದಿನ ದಿನಗಳು ವಾರ ದುಡ್ಡು ಹಣ ಕಾರಣ ಸಮಸ್ಯೆ ದೂರು ಹೊಸ ಹಳೆಯ ಮುರಿದ* ಹಾಳಾ* ಯಾಕೆ ಯಾರೂ ಯಾರೋ ಏನೂ ಏನೋ ಆದ್ದರಿಂದ ಆದರೆ ಮತ್ತು ಅಥವಾ ಹೀಗೆ
        ಹಾಗೆ ಹೇಗೆ ಒಮ್ಮೆ ದಯವಿಟ್ಟು ಅರ್ಥ* ಮಳೆ ಬಿಸಿಲು ದೂರ ಹತ್ತಿರ ಬೇರೆ ನಂತರ ಮೊದಲು ನಿಲ್ಲಿಸಿ ಬರಬಾರದು ಬರದಿ* ಯಶಸ್ವಿ ಪೂರ್ಣ""",
    "ml": """
        അവൻ അവർ അവൾ അയാൾ ആൾ ആളാണ് ദേഷ്യം ദേഷ്യത്തിൽ ദേഷ്യത്തോടെ ഒച്ച ചീത്ത സംസാരി* വളരെ കൂടുതൽ കുറവ് മര്യാദ കള്ളം നുണ സത്യം തെറ്റ് വിഷമം സന്തോഷം ശല്യം ക്ഷീണം ബുദ്ധിമുട്ട് എളുപ്പം വേഗം പതുക്കെ താമസം വൈകി* അത്യാവശ്യം ആവശ്യം പ്രധാനം കല്യാണം വിവാഹം പിറന്നാൾ ജന്മദിനം ഉത്സവം സമ്മാനം പരീക്ഷ ആശുപത്രി പനി അസുഖം യാത്ര നാട്
        നാട്ടിൽ പുറത്ത് അകത്ത് കട വാതിൽ അയൽവാസി അയൽക്കാരൻ അടുത്ത ചേട്ടൻ അനിയൻ ചേച്ചി അനിയത്തി അച്ഛൻ അമ്മ ഭാര്യ ഭർത്താവ് മകൾ മകളുടെ മകൻ കുട്ടി കുട്ടികൾ സുഹൃത്ത് ബന്ധു മുത്തച്ഛൻ മുത്തശ്ശി പോയി* പോകു* പോയിരി* വന്നു* വന്നി* വന്നാ* വരു* വരാഞ്ഞ* തന്നു* തരു* തരി* കൊടുക്ക* കൊടുത്ത* എടുത്ത* എടുക്ക* വെച്ച* വയ്ക്ക* കണ്ടു* കാണു* നോക്കി* ചോദിച്ച* പറഞ്ഞ*
        പറയു* ചെയ്ത* ചെയ്യു* ഉണ്ടായി* ഉണ്ടായിരു* ഇരിക്ക* കിട്ടി* കിട്ടു* അയച്ച* അയക്കു* അയയ്ക്കാ* വേണം വേണ്ട വിചാരിച്ച* അറിയാം അറിയില്ല മറന്നു* വീണ്ടും എപ്പോഴും ഇനിയും നേരത്തെ തവണ ദിവസം ദിവസങ്ങൾ ആഴ്ച പൈസ പണം കാരണം പ്രശ്നം പരാതി പുതിയ പഴയ പൊട്ടി* കേടായ* എന്തുകൊണ്ട് ആരും ആരോ ഒന്നും എന്തോ അതുകൊണ്ട് പക്ഷേ അല്ലെങ്കിൽ ഇങ്ങനെ അങ്ങനെ എങ്ങനെ
        ഒരിക്കൽ ദയവായി മനസ്സിലാ* മഴ വെയിൽ ദൂരം അടുത്ത് വേറെ ശേഷം മുമ്പ് നിർത്തൂ തിരിച്ച പൂർത്തി""",
    "bn": """
        সে উনি তিনি তারা ওরা লোক লোকটা রাগ রেগে চিৎকার চেঁচা* গালি গালাগালি কথা খুব অনেক বেশি কম অভদ্র ভদ্র মিথ্যা মিথ্যে সত্যি ভুল দুঃখ খুশি বিরক্ত ক্লান্ত কঠিন কষ্ট সহজ তাড়া তাড়াতাড়ি আস্তে দেরি জরুরি দরকার বিয়ে জন্মদিন উৎসব উপহার গিফট পরীক্ষা হাসপাতাল জ্বর শরীর অসুস্থ যাত্রা গ্রাম গ্রামের দেশের বাইরে ভিতরে
        ভেতরে দোকান দরজা প্রতিবেশী পাশের দাদা ভাই দিদি বোন বোনের বাবা মা মায়ের স্ত্রী বউ স্বামী মেয়ে মেয়ের ছেলে ছেলের বাচ্চা বন্ধু আত্মীয় দাদু ঠাকুমা দিদা গিয়েছি* গেছি* গেছে* গিয়ে যাব যাচ্ছি এসেছে* এসেছি* এসে আসবে আসেনি আসুন দিয়েছে* দিয়ে দেবে দিন নিয়েছি* নিয়ে নেব নিতে রেখে* রাখুন দেখেছি* দেখে দেখুন জিজ্ঞেস জিজ্ঞাসা বলেছে* বলেছি* বলে
        বলুন করেছি* করেছে* করেনি করছি* করছেন করব ছিলাম ছিল ছিলেন ছিলো থাকব থাকবে থাকি পেয়েছি* পাইনি পাব পাঠিয়েছে* পাঠান চাই চাইছে* ভেবেছি* জানি জানা ভুলে আবার সবসময় কখনো এখনো আগেই বার দিনের সপ্তাহ টাকা কারণ সমস্যা অভিযোগ নতুন পুরনো ভাঙা ভেঙে খারাপ কেন কেউ কিছু তাই কিন্তু আর অথবা এমন তেমন কেমন একবার দয়া বৃষ্টি রোদ দূরে
        কাছে অন্য পরে আগে যেন মাথা সফল সম্পূর্ণ দুপুর ফোন""",
    "as": """
        তেওঁ তেওঁলোক সি তাই মানুহ মানুহজন খং খঙেৰে চিঞৰি* গালি বহুত বেছি কম মিছা সঁচা ভুল দুখ সুখী আমনি ভাগৰ* কষ্ট সহজ সোনকালে লাহে দেৰি জৰুৰী প্ৰয়োজন বিয়া জন্মদিন উৎসৱ উপহাৰ পৰীক্ষা হাস্পতাল জ্বৰ অসুস্থ যাত্ৰা গাঁও গাঁৱলৈ বাহিৰত ভিতৰত দোকান দুৱাৰ ওচৰৰ ওচৰত ককাইদেউ ভাইটি বাইদেউ ভনী ভনীৰ দেউতা মা মাৰ পত্নী স্বামী ছোৱালী
        ল'ৰা বন্ধু আত্মীয় ককা আইতা গৈছিলোঁ গৈছোঁ আহিছিল আহিব অহা নাই দিছিল দিছে দিব লৈছিল লওক ৰাখক ৰাখিব দেখিছোঁ সুধিছিল কৈছিল কৈছে কৰিছিল কৰিছোঁ আছিলোঁ আছিল থাকিম পাইছোঁ পোৱা পঠাইছে পঠাওক লাগে নাজানো পাহৰি* আকৌ সদায় এতিয়াও দিন সপ্তাহ টকা কাৰণ সমস্যা অভিযোগ নতুন পুৰণি ভাঙি* বেয়া কিয় কোনো কিবা সেয়ে কিন্তু আৰু
        নাইবা এনেকৈ কেনেকৈ এবাৰ অনুগ্ৰহ বৰষুণ দূৰ বেলেগ পিছত আগতে খৰখেদা মেছেজ দিও সম্পূৰ্ণ""",
    "gu": """
        તે તેણે તેઓ માણસ ગુસ્સો ગુસ્સામાં ગુસ્સે બૂમ ગાળ ગાળો બોલ્યો બોલ્યા ખૂબ બહુ વધારે ઓછું અસભ્ય જૂઠું જુઠ્ઠું સાચું ખોટું ભૂલ દુઃખ ખુશ ખુશી હેરાન થાકી* મુશ્કેલ સહેલું જલ્દી ધીમે મોડું જરૂરી જરૂર લગ્ન જન્મદિવસ તહેવાર ભેટ પરીક્ષા હોસ્પિટલ દવાખાનું તાવ તબિયત બીમાર પ્રવાસ ગામ ગામડે બહાર અંદર દુકાન દરવાજો પાડોશી પડોશી ભાઈ બહેન પિતા પપ્પા
        મમ્મી પત્ની પતિ દીકરી દીકરીનો દીકરો બાળક બાળકો મિત્ર સગા દાદા દાદી ગયો ગઈ ગયા આવ્યો આવ્યા આવી આવશે આપ્યું આપ્યો આપો આપીશ લીધું લીધો લઈ રાખો રાખ્યું જોયું જોયો જોઉં પૂછ્યું કહ્યું કહો કર્યું કર્યો કરીશ હતો હતી હતા હતું હોઈશ રહીશ મળ્યું મળ્યો મળશે મોકલ્યું મોકલો જોઈએ સમજું સમજ* ભૂલી ખબર ફરીથી ફરી હંમેશા ક્યારેય હજુ પહેલેથી વખત
        વાર દિવસ દિવસો અઠવાડિયું પૈસા કારણ સમસ્યા તકલીફ ફરિયાદ નવું જૂનું તૂટેલું તૂટી ખરાબ કેમ કોઈ કંઈ એટલે પણ અને અથવા આવું એવું કેવી એકવાર કૃપા વરસાદ તડકો દૂર નજીક બીજું બીજો બીજી પછી પહેલા શકો શકે શકાય સારી સારું જશે સફળ પૂર્ણ""",
    "pa": """
        ਉਹ ਉਸਨੇ ਉਹਨਾਂ ਬੰਦਾ ਬੰਦੇ ਗੁੱਸਾ ਗੁੱਸੇ ਚੀਕ* ਗਾਲ੍ਹਾਂ ਬੋਲਿਆ ਬੋਲਿਆ ਬਹੁਤ ਜ਼ਿਆਦਾ ਘੱਟ ਬਦਤਮੀਜ਼ੀ ਝੂਠ ਸੱਚ ਗਲਤ ਗਲਤੀ ਦੁੱਖ ਖੁਸ਼ ਖੁਸ਼ੀ ਪਰੇਸ਼ਾਨ ਥੱਕ* ਮੁਸ਼ਕਲ ਸੌਖਾ ਜਲਦੀ ਛੇਤੀ ਹੌਲੀ ਦੇਰ ਜ਼ਰੂਰੀ ਲੋੜ ਵਿਆਹ ਜਨਮਦਿਨ ਤਿਉਹਾਰ ਤੋਹਫ਼ਾ ਤੋਹਫਾ ਪ੍ਰੀਖਿਆ ਹਸਪਤਾਲ ਬੁਖਾਰ ਤਬੀਅਤ ਬਿਮਾਰ ਸਫ਼ਰ ਸਫਰ ਪਿੰਡ ਬਾਹਰ ਅੰਦਰ ਦੁਕਾਨ ਦਰਵਾਜ਼ਾ ਗੁਆਂਢੀ ਭਰਾ ਭੈਣ ਪਿਤਾ ਡੈਡੀ
        ਮਾਂ ਮੰਮੀ ਪਤਨੀ ਪਤੀ ਧੀ ਪੁੱਤਰ ਬੱਚਾ ਬੱਚੇ ਦੋਸਤ ਰਿਸ਼ਤੇਦਾਰ ਦਾਦਾ ਦਾਦੀ ਗਿਆ ਗਈ ਗਏ ਆਇਆ ਆਈ ਆਏ ਆਵੇਗਾ ਆਓਗੇ ਦਿੱਤਾ ਦਿੱਤੀ ਦੇਵਾਂਗਾ ਲਿਆ ਲਈ ਲਵਾਂਗਾ ਰੱਖੋ ਰੱਖਿਆ ਦੇਖਿਆ ਪੁੱਛਿਆ ਕਿਹਾ ਦੱਸਿਆ ਦੱਸੋ ਕੀਤਾ ਕੀਤੀ ਕਰਾਂਗਾ ਸੀ ਸਨ ਹੋਵਾਂਗਾ ਰਹਾਂਗਾ ਮਿਲਿਆ ਮਿਲੀ ਮਿਲੇਗਾ ਮਿਲੇਗੀ ਭੇਜਿਆ ਭੇਜੋ ਚਾਹੀਦਾ ਸਮਝ* ਭੁੱਲ ਪਤਾ ਫਿਰ ਦੁਬਾਰਾ
        ਹਮੇਸ਼ਾ ਕਦੇ ਅਜੇ ਪਹਿਲਾਂ ਵਾਰ ਦਿਨ ਹਫ਼ਤਾ ਹਫਤਾ ਪੈਸੇ ਕਾਰਨ ਸਮੱਸਿਆ ਸ਼ਿਕਾਇਤ ਨਵਾਂ ਪੁਰਾਣਾ ਟੁੱਟਿਆ ਖਰਾਬ ਕਿਉਂ ਕੋਈ ਕਿਸੇ ਕੁਝ ਇਸਲਈ ਪਰ ਅਤੇ ਜਾਂ ਇਸ ਕਿਵੇਂ ਇੱਕ ਕਿਰਪਾ ਮੀਂਹ ਧੁੱਪ ਦੂਰ ਨੇੜੇ ਦੂਜਾ ਦੂਜੀ ਬਾਅਦ ਸਕਦਾ ਸਕਦੀ ਸਕਦੇ ਕਾਹਲੀ ਸਫਲ""",
    "or": """
        ସେ ସେମାନେ ଲୋକ ରାଗ ରାଗି* ଚିତ୍କାର ଗାଳି ବହୁତ ଅଧିକ କମ ମିଛ ସତ ଭୁଲ ଦୁଃଖ ଖୁସି ବିରକ୍ତ ଥକି* କଷ୍ଟ ସହଜ ଶୀଘ୍ର ଧୀରେ ଡେରି ଜରୁରୀ ଦରକାର ବାହାଘର ବିବାହ ଜନ୍ମଦିନ ପର୍ବ ଉପହାର ପରୀକ୍ଷା ଡାକ୍ତରଖାନା ଜ୍ୱର ଦେହ ଅସୁସ୍ଥ ଯାତ୍ରା ଗାଁ ଗାଁକୁ ବାହାରେ ଭିତରେ ଦୋକାନ କବାଟ ପଡ଼ୋଶୀ ଭାଇ ଭଉଣୀ ବାପା ମାଆ ମାଆଙ୍କ ସ୍ତ୍ରୀ ସ୍ୱାମୀ ଝିଅ ଝିଅର ପୁଅ ପିଲା ପିଲାମାନେ ସାଙ୍ଗ
        ଜେଜେ ଯାଇଥିଲି ଯାଇଛି ଆସିଥିଲେ ଆସିବ ଆସିନାହିଁ ଦେଇଥିଲେ ଦେଇଛି ଦିଅନ୍ତୁ ନେଇଥିଲି ନେବି ରଖନ୍ତୁ ଦେଖିଛି ପଚାରିଲି କହିଲେ କହନ୍ତୁ କରିଥିଲେ କରିଛି କରୁଛନ୍ତି ଥିଲି ଥିଲା ଥିଲେ ରହିବି ପାଇଛି ପାଇନାହିଁ ମିଳିଲା ମିଳିବ ପଠାଇଛନ୍ତି ପଠାନ୍ତୁ ଦରକାର ବୁଝୁଛି ଭୁଲି* ପୁଣି ସବୁବେଳେ ଏପର୍ଯ୍ୟନ୍ତ ଥର ଦିନ ସପ୍ତାହ ଟଙ୍କା କାରଣ ସମସ୍ୟା ଅଭିଯୋଗ ନୂଆ ପୁରୁଣା ଭାଙ୍ଗି*
        ଖରାପ କାହିଁକି କେହି କିଛି ତେଣୁ କିନ୍ତୁ ଏବଂ କିମ୍ବା ଏମିତି କେମିତି ଥରେ ଦୟାକରି ବର୍ଷା ଖରା ଦୂର ପାଖ ଅନ୍ୟ ପରେ ଆଗରୁ ସେଥିପାଇଁ ତରତର ହେଉଛି ସଫଳ""",
    "ur": """
        وہ اس نے انہوں آدمی غصہ غصے چلایا گالی بولا بولے بہت زیادہ کم بدتمیزی جھوٹ سچ غلط غلطی دکھ خوش خوشی پریشان تھک مشکل آسان جلدی آہستہ دیر ضروری ضرورت شادی سالگرہ تہوار تحفہ امتحان ہسپتال بخار طبیعت بیمار سفر گاؤں شہر باہر اندر دکان دروازہ دروازے پڑوسی بھائی بہن والد ابو ماں امی بیوی شوہر بیٹی بیٹا بیٹے بچہ بچے دوست رشتہ دار دادا دادی گیا گئی گئے آیا آئی آئے
        آکر جا کر دیا دی دیے دے دوں لیا لی لے لوں رکھا رکھیں دیکھا پوچھا کہا بتایا بتائیں کیا کی کریں کروں رہوں تھا تھی تھے ملا ملی ملے بھیجا بھیجیں چاہیے سمجھ بھول پتہ دوبارہ پھر ہمیشہ کبھی ابھی تک پہلے بار دن دنوں ہفتہ پیسے وجہ مسئلہ شکایت نیا پرانا ٹوٹا خراب کیوں کوئی کسی کچھ اس لیے لیکن اور یا ایسے کیسے ایک براہ کرم بارش دھوپ دور پاس دوسرا دوسری بعد سکتا سکتی سکتے""",
    "en": """
        he she him her his hers himself herself they them their theirs themselves we our ours ourselves it its itself you your yours yourself somebody someone anybody anyone everybody everyone nobody something anything everything nothing
        who whom whose which what when where why how that this these those there here then than while until till since because although though unless whether however therefore meanwhile otherwise instead
        am is are was were be been being have has had having do does did done doing can could may might must shall should will would won't can't couldn't shouldn't wouldn't didn't doesn't don't isn't aren't wasn't weren't haven't hasn't hadn't
        i'm i've i'll i'd we're we've we'll we'd you're you've you'll you'd he's he'll she's she'll they're they've they'll it's it'll that's there's what's let's
        answer answers answered answering ask asks asked asking arrive arrives arrived arriving attempt attempts attempted bring brings bringing brought call calls called calling care carry carries carried change changes changed changing charge charged
        check checks checked checking choose chose chosen come comes coming came complain complained complaint complaints confirm confirms confirmed confirming contact contacted contacting continue correct corrected correcting damage damaged decide decides decided
        delay delays delayed deliver delivers delivered delivering delivery deliveries drop dropped expect expected expecting explain explained find finds finding found finish finished fix fixed fixing follow followed forget forgot forgotten
        get gets getting got give gives given giving gave go goes going gone went happen happens happened happening help helps helped helping hear heard hold holding held hope hoping inform informed keep keeps keeping kept know knows knew known
        leave leaves leaving left let lets listen look looks looked looking lose lost make makes making made manage meet meeting mean means meant miss missed missing move moved moving need needs needed note noted offer offered open opened
        pack packed pass passed pay pays paid paying pick picks picked picking plan planned prefer prepare problem promise provide put raise raised reach reaches reached reaching read reading receive received refuse refused remind reminded remove removed
        repeat replace replaced replacing replacement reply replied report reported request requested reschedule rescheduled resolve resolved respond responded return returns returned returning ring rang rude run running say says said saying see sees seen seeing saw
        send sends sending sent set share shared sharing ship shipped shipping show shows showed shown sign signed solve solved solving speak speaking spoke spoken start started stay staying stop stopped stuck suggest suit suits support
        take takes taken taking took talk talked talking tell tells telling told think thinks thought train travel travelling travelled tried tries try trying turn turned type typed understand understands understood update updated updates updating use used using
        verify verified visit visited visiting wait waits waited waiting want wants wanted watch watching wish work works worked working worry write writes writing written wrote
        able about above absent accept accepted across actual actually again ago ahead all allow allowed almost alone along already also always amount and another apart apologise apologies apology area around as at attention available aware away
        back bad bag balance be before behaviour bell below best better between big bike bit both box boxes break broke broken bus busy but by car card careful carefully case cash centre certain city clear clearly close closed closing colleague company complete completed
        condition copy courier customer customers cut daily day days dear details different difficult digit digits directly door doubt down driver during each early earlier easy either electricity email emergency empty end ended enough entrance entry evening ever every exact exactly
        example extra family far fast fault few final finally fine first five floor following for form forty four fragile free friend from front full further gate general gift good goods great group guard guest half hand hands happy hard hear heavy hello hi high hold holiday holidays home hour hours hub
        identity if immediately important in inconvenience incorrect information inside into issue issues item items job just kindly large last late later least less letter lift like likely line link little local locality lock locked long longer lot low lunch
        main manager many matter maybe me message messages minute minutes mistake mistakes mobile moment money month more morning most much my myself near nearby nearest necessary neighbour neighbours never new next night nine no none noon nor normal not now number numbers
        of off office okay old on once one online only opposite option options or order ordered orders original other others out outside over own package packet page parcel parcels part partner patience payment people per perhaps permission person personally phone photo picture place places please
        point polite possible present price probably process product proof proper properly quality question questions quick quickly quite rain raining rains rather ready really reason reasons reception refund refunds regarding right road route safe safely same second security seller sellers seven shift shop short shortly
        side sincerely sir madam situation six size small so some soon sorry special still street strike such sure system team ten thank thanks third three through time times today together tomorrow tonight too total towards traffic transfer trouble twelve twenty twice two
        unable unavailable under unfortunately up urgent us usual usually van vehicle very via warehouse watchman way week weekend weeks welcome well weather whole with within without wrong year years yes yesterday yet zero proceed regards forward locked unlocked ringing knocked knock""",
    "latin": """
        vaadu vadu vallu valla athanu aayana aame manishi kopam kopanga arich* arus* tittad* matlad* maatlad* chala chaala ekkuva takkuva tappu abaddham nijam badha santosham kashtam tondara tondaraga aalasyam alasyam
        avasaram pelli puttinaroju pandaga bahumathi pariksha hospital jwaram prayanam ooru oorlo bayata lopala talupu pakkinti annayya thammudu tammudu akka chelli nanna bharya bhartha kuthuru koduku pillalu snehithudu
        vella* vellipo* vacch* vachadu vachaadu vasta* icch* ichadu istadu ivvale* theesuk* teesuk* pett* chusa* choosa* adig* cheppa* cheppin* chesa* chestu* unna* unda* ledu lenu leru dorak* pampin* raledu rale* kavali telusu teliyadu malli
        gussa gusse chilla* badtameez* badtamiz* gaali zyada jyada kam jhoot jhooth sach galat dukh khush pareshan pareshani mushkil aasan jaldi dheere der zaroori zaruri zaroorat shaadi janamdin tyohar tohfa pariksha aspatal bukhar
        tabiyat bimaar safar gaon bahar andar dukaan darwaza padosi padosan bhai bhaiya behen papa pitaji mummy patni pati beti beta bachche dost rishtedar gaya gayi gaye aaya aayi aaye diya diye liya liye rakha rakh* dekha poocha
        pucha kaha bola boli bole bataya kiya karke raha rahi rahe mila mili milega bheja mangta maanga samajh* bhool* pata dobara hamesha kabhi abhi pehle paise wajah samasya shikayat naya purana toota kharab kyun kyu koi kisi kuch
        isliye lekin magar aise kaise baarish door doosra dusra sakta sakti sakte bahut bohot kaafi
        avan avar avanga kovam kovama kathi* thitt* pesi* pesu* romba rombo jaasthi kammi poi unmai thappu varutham kashtam avasaram avasarama seekiram mella thaamadham kalyanam piranthanaal pandigai parisu kaichal udambu payanam
        oorukku oorla veliyoor veliya ulla kadai kadhavu pakkathu annan thambi akka thangachi appa amma manaivi kanavar magal magan kuzhandhai nanbar thatha paatti poiruk* poitt* ponen varuv* varala kudu* kodu* eduth* paarth* kett* sonn*
        solli* panna* panni* iruk* irund* kidaik* anupp* venum vendam theriy* marandh* marubadiyum eppavum innum rendu moonu naal vaaram panam kaaranam prachanai pudhu pazhaya odanj* yaarum yaaro edhuvum adhanala aana mudiyuma mudiyadhu mudiyala
    """,
}
ENDINGS = """
    గా కి కు ని ను లో తో లోకి లోనే నుంచి నుండి కోసం లు ల లకు లను లతో వల్ల మీద ది వి కే నే తోనే గానే లా
    க்கு க்காக இல் ில் ின் ிடம் ுக்கு ுக்காக ோடு ுடன் ை ால் ாக ான ம் லிருந்து கள் களை களுக்கு யில் யின் யிடம் தான் தானே
    में को का की के से ने पर ला चा ची चे च्या ने नी त ात ाला ाचा ाची ाचे ाने ना ही ओं ों ें
    ನಿಗೆ ಗೆ ಕ್ಕೆ ಲ್ಲಿ ದಲ್ಲಿ ಯಲ್ಲಿ ನ್ನು ವನ್ನು ಯನ್ನು ನ ದ ಯ ದಿಂದ ಯಿಂದ ಿಂದ ವಾಗಿ ಆಗಿ ಗಳು ಗಳನ್ನು ಗಳಿಗೆ ಿಗೆ ಿನ ೂ ೇ
    ൽ ിൽ ത്തിൽ ത്തിന് ന് ിന് ിന്റെ ുടെ യുടെ ന്റെ നെ യെ ോട് യോട് ായി മായി ആണ് മാണ് യാണ് ിനു ത്തോടെ ും
    র ের কে তে এ টা টি রা দের ই ও ৰ ক লৈ ত
    માં ને નો ની નું ના થી એ ઓ જ
    ਨੂੰ ਦਾ ਦੀ ਦੇ ਨੇ ਤੋਂ ਵਿੱਚ ਾਂ
    କୁ ର ରେ ରୁ ଙ୍କ ଙ୍କୁ ଟି ଟା
""".split()
LONGEST_ENDING = 8


@lru_cache(maxsize=1)
def _lists() -> tuple[frozenset[str], tuple[str, ...], frozenset[str]]:
    said = [word for text in WORDS.values() for word in text.split()]
    return frozenset(w for w in said if not w.endswith("*")), tuple(w[:-1] for w in said if w.endswith("*")), frozenset(ENDINGS)


def everyday(word: str) -> bool:
    whole, stems, endings = _lists()
    if word in whole or any(word.startswith(stem) and len(word) - len(stem) <= LONGEST_ENDING for stem in stems):
        return True
    return any(word[:n] in whole and word[n:] in endings for n in range(max(3, len(word) - LONGEST_ENDING), len(word)))
