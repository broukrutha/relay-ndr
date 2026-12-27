"""Word lists for English, Hinglish, Hindi and Tamil (also Tamil in Roman letters).

`CORE` uses the schema of the language packs (packs/*.json), so one reader
serves every language. Entry syntax is in vocabulary.py: `stem*` for case
endings, `*ending` for verb negation, several words for a phrase. Spelling
variants belong in spelling.py, not here.
"""

from __future__ import annotations

import re

HINGLISH_MARKERS = {
    "haan", "nahi", "kal", "aaj", "parso", "subah", "savere", "shaam", "dopahar", "karo", "kardo", "kar", "dena",
    "dijiye", "chahiye", "hai", "hain", "theek", "achha", "ji", "bhai", "mat", "mujhe", "mera", "meri", "ghar",
    "baje", "wala", "wali", "abhi", "kab", "kya", "bilkul", "sahi", "tak", "raat", "somvar", "mangalvar", "budhvar",
    "guruvar", "shukravar", "shanivar", "ravivar", "agle", "hafte", "din", "baad", "bhejo", "chalega", "kijiye",
    "karna", "tarikh", "ko", "mein", "ke", "ki", "ka", "paas", "aana", "aao", "aaiye", "chahte", "chahta", "chahti",
    "sakte", "sakta", "sakti", "hoga", "hogi", "raha", "rahi", "rahe", "hum", "aap", "aapka", "hamara", "hamare",
    "wapas", "dobara", "bhi", "koi", "baat", "sirf", "phir", "bhej", "bhejna", "bhejiye", "maine", "humne", "humein",
    "hoon", "rahunga", "rahungi", "pehle", "yaar", "kuch", "aur", "lekin", "isko", "usko", "wahi", "yahi",
    "mangwaya", "tha", "thi", "bahar", "galat", "paise", "paisa", "karke", "jaldi", "turant", "aaja", "kardena",
    "ye", "yeh", "kaise", "kaisa", "kyun", "kyu", "kahan", "kaun", "honge", "aane", "bata", "batao", "bataiye", "iska", "uska",
    "apna", "apne", "samajh", "pata", "wale", "lena", "lelo", "kitna", "kitne", "kitni", "kidhar", "kaha", "hua", "hui",
    "mila", "mili", "milega", "milegi", "aaya", "aayi", "aayega", "aayegi", "gaya", "gayi", "dunga", "lunga", "namaste", "shukriya",
    "dhanyavad", "dhanyawad", "saman", "cheez", "thoda", "thodi", "bhaiya", "isme", "andar", "kam",
    "uthaya", "bataya", "aaoge", "aaogi",
}
# Words of that list that the other languages use too. They say nothing about
# the language of a chat that is already in one of them.
SAID_EVERYWHERE = frozenset("haan hoon ji bhai bhaiya yaar namaste dhanyavad dhanyawad ye".split())
FRIENDLY = frozenset("ji bhai bhaiya yaar".split())
SHARED_WITH_HINDI = SAID_EVERYWHERE | frozenset(
    "kal aaj parso nahi ghar theek hai din paas bahar paise paisa ki ka koi baje mera meri baad kam jaldi sahi shaam aao saman bilkul "
    "galat hum tak shukriya kar karo kab andar aana".split()
)
# Words that only Hindi has: one is enough, also beside Marathi or Gujarati.
HINDI_ALONE = frozenset(
    "tha thi sakta sakte sakti abhi mujhe humein chahiye kijiye dijiye raha rahi rahe aaoge aaogi aayega aayegi milega milegi hoga hogi "
    "uthaya bataya rahunga rahungi maine humne kyun".split()
)
ENGLISH_STRONG = {
    "tomorrow", "today", "morning", "afternoon", "evening", "please", "deliver", "delivery", "monday",
    "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "slot", "the", "can", "will",
    "want", "after", "day", "instead", "available", "home", "don't", "stop", "return", "cancel",
}
# English grammar beside one word of another language: probably an English message.
ENGLISH_COMMON = frozenset(
    "i me my mine you your we us our he she it they them this that these those there here a an and or but if so not no yes "
    "is am are was were be been do does did done have has had will would can could should may must "
    "what when where who why how which come coming go going get got give send sent called tell said say want need take "
    "bring wait see know think like make work working near in on at to of for from with by up out till until before after "
    "again also now later only just then than very some all other another same name never came nobody someone".split()
)
# "Flat 12B, near the lake" does not show the language of the customer.
PLACE_WORDS = frozenset(
    "near opposite opp behind beside next flat house floor road street lane cross main block sector phase tower apartment "
    "apartments building colony nagar layout plot door shop landmark pincode pin".split()
)
PLACE_JOINERS = frozenset("the a an of in on at to and by from no".split())
# Hindi in the names of shops, houses and streets ("Mera Ghar Society", "12 Nai Sarak"), and what such names end with.
IN_NAMES = frozenset(
    "apna apne apni mera mere meri hamara hamare hamari aapka aap hum ghar kal aaj din raat subah savere shaam dopahar wala wali wale raha nai naya "
    "bhai bhaiya yaar ji namaste somvar mangalvar budhvar guruvar shukravar shanivar ravivar".split()
)
ENDS_A_NAME = frozenset(
    "society residency villa heights complex vihar enclave nagar colony apartments road street lane marg sarak gali chowk peth wada mohalla abadi "
    "basti mandi market bazaar bazar mandir temple sweets store stores dairy hotel hospital medical school".split()
)
# "My" settles a message that two languages could have written.
ROMAN_MINE = {"te": "naa", "ta": "ennoda", "kn": "nanna", "ml": "ente", "mr": "majha", "gu": "maru", "bn": "amar", "or": "mora", "as": "mur"}
# "I will", "we will", "you will" in Hindi: karunga, milungi, bhejenge, aaoge. The Tamil "please" ends the same way: vaanga, sollunga.
HINDI_FUTURE = re.compile(
    r"^(?:kar|kara|karwa|karva|mil|milwa|rah|reh|ruk|rok|bata|bataa|bhej|bhijwa|bhijva|dekh|dikha|bol|keh|kah|pooch|poochh|puch|puchh|rakh|rakhwa|utha|uth|likh|"
    r"chal|soch|aa|a|jaa|ja|ho|h|de|d|le|l|laa|la|dilwa|khol|manga|mangwa|mangva|maang|mang|khareed|kharid|lauta|laut|nikal|nikaal|pahunch|pahuch|pohunch|"
    r"baith|samajh|samjha|maan|bhar|chuka|sun|suna|bula|padh|hata|badal|badalwa|laga|lagwa|bana|banwa|dhoondh|dhund|sambhal|chhod|chod|phek|ghum|kha|pi)"
    r"(?:(?:oo|u)n?g[ai]|(?:w|v|y)?e(?:n|in)?g[aei]|og[ei])$"
)
# Verb endings that belong to one language: ravandi, pampandi, vastaru; anuppunga, varanum; kodbeku, barutte.
ROMAN_ENDINGS = {
    "te": re.compile(r"^(?!grandi|sugandi)[a-z]{3,}(?:andi|taaru|staru|tharu|aledu|aaledu|unnaru|tunnaru|lenu|lemu|sthanu|taanu|tunna|tunnanu|unnanu|atledu|kondi|lekapoya)$"),
    "ta": re.compile(r"^[a-z]{3,}(?:unga|aanga|anum|enga|reenga|uvinga|dhinga|thinga|iruken|irukken|irukku|iruku|mudiyala)$"),
    "kn": re.compile(r"^[a-z]{3,}(?:beku|bekku|utte|atte|bedi|thare|taare|lilla|teeni|thini|ddini|theera|lokke|agolla|galla)$"),
    "ml": re.compile(r"^[a-z]{3,}(?:unnathu|unnu|kkanam|ttanam|namo|unnilla|iyilla|thilla|unnundu?)$"),
    "mr": re.compile(r"^[a-z]{3,}(?:aycha|aychi|ayche|nyasathi)$"),
    "bn": re.compile(r"^[a-z]{2,}(?:chilam|chhilam|echilo|echhilo|iyechi|iyechhi|echhe)$"),
    "pa": re.compile(r"^[a-z]*(?:aavanga|aavangi|avange|aavange)$"),
}
# Words that tell apart the languages written in Devanagari. A word that two of
# them share is in both lists or in none, so it decides nothing.
DEVANAGARI_MARKERS = {
    "hi": [
        "है", "हैं", "हूं", "था", "थी", "थे", "नहीं", "मत", "कल", "परसों", "सुबह", "शाम", "मुझे", "मेरा", "मेरी", "मेरे",
        "आप", "आपका", "हम", "हमें", "यह", "वह", "को", "में", "से", "के", "और", "क्या", "कब", "क्यों", "भेजो",
        "भेजिए", "भेज", "भेजना", "करो", "करना", "कीजिए", "चाहिए", "दीजिए", "बजे", "हां", "ठीक है", "अभी", "बाद", "पहले",
        "रहूंगा", "रहूंगी", "गया", "किया", "आना", "आइए", "मैं", "मैंने", "अगले", "हफ्ते", "कैसा", "कैसे", "भी",
    ],
    "mr": [
        "मी", "मीच", "तू", "समोर", "शेजारी", "तुम्हाला", "पण", "परवा", "परवाला", "दिवशी", "दिवसा", "होईल", "जमेल", "जमणार", "चालतं", "शकता", "शकतो", "शकते",
        "शकाल", "नसेन", "नसणार", "सांगा", "कुठे", "किती", "कोणी", "कोणाला", "आजच", "आजचा", "आजचे", "घ्या", "घेतो", "घेते", "माहीत",
        "आहे", "आहेत", "आहोत", "नाही", "नाहीत", "नाहीये", "नको", "नका", "नकोय", "उद्या", "उद्याला", "उद्याच", "सकाळ*", "दुपार*",
        "संध्याकाळ*", "सायंकाळी", "रात्री", "मला", "माझा", "माझी", "माझे", "माझं", "माझ्या", "आम्ही", "आम्हाला", "आमचा", "आमची", "आमचे",
        "आमच्या", "तुम्ही", "तुमचा", "तुमची", "तुमचे", "हवे", "हवी", "हवं", "हवा आहे", "पाहिजे", "पाठव*", "वाजता", "वाजेपर्यंत", "वाजल्या*",
        "होय", "चालेल", "आणि", "किंवा", "नंतर", "घरी", "होतो", "असेन", "असेल", "केली", "केला", "केले", "केलं", "यावे", "येऊ", "या ना",
        "करू", "द्या", "थांब*", "पुढच्या", "आठवड*", "जवळ", "बंद करा", "काय", "कधी", "कसं", "झालं", "झाला", "झाली", "मग", "आलो",
        "आले", "आला", "नाय", "ना हो", "रोजी", "तारखेला", "वारी",
    ],
    "ne": [
        "छ", "छन्", "छु", "छैन", "छैनन्", "हुन्छ", "हुँदैन", "हुंदैन", "भोलि", "भोली", "पर्सि", "बिहान", "बेलुका", "दिउँसो", "दिउंसो",
        "मलाई", "मेरो", "हाम्रो", "तपाईं", "तपाईँ", "तपाईंको", "पठाउनुहोस्", "पठाइदिनुस्", "पठाउनु", "गर्नुहोस्", "गर्नुस्", "नगर्नुहोस्",
        "ल्याउनुहोस्", "चाहिन्छ", "चाहिँदैन", "भयो", "होइन", "अर्को",
    ],
}
# Assamese words without ৰ or ৱ, the letters that Bengali does not have.
ASSAMESE_MARKERS = [
    "কাইলৈ*", "কালিলৈ*", "অহাকালি*", "আজি*", "মই", "মোক", "নালাগে", "নেলাগে", "নহয়", "অঁ", "আহক*", "আহিব*", "পঠিয়াওক", "পঠাওক",
    "দিয়ক", "সন্ধিয়া*", "গধূলি*", "আবেলি*", "বজাত", "বজা", "কেতিয়া*", "থাকিম", "নাথাকিম", "পিছত", "পাছত", "আছোঁ", "আছো", "আগতে",
    "একো", "এইটো", "কৈছোঁ", "ভাইটি*", "ঠিকনা*",
]
# Words that show which language a message in Roman letters is typed in. Words
# that Hindi, English or place names also use are left out.
ROMAN_MARKERS: dict[str, frozenset[str]] = {
    "ta": frozenset(
        "kizha keezha kizhe keezhe nethu neththu yaarum edukala edukkala theriyathu theriyadhu theriyum veliya veliyila "
        "velila ippo ippa kaasu kitta ooruku oorla oorula poiten poitten poiruken poren varen vandhen vanthen vanthanga "
        "vandhanga mudila mudiyum maathanum mathanum maathunga sonnen sonnanga solren pannala pannanga vaanganum vangala "
        "vaangala avanga ivanga inga enge yenga kadhavu kathavu pakkathu pakathula thambi paiyan kandippa kandipa "
        "seekiram seekram sikiram nalla aprom apuram innum mattum podhum pothum thevai vendame edhuku ethuku yethukku "
        "ungaluku engaluku adhu idhu ithu athu oru namma "
        "mudinju mudinjathum velai saaptathuku saapta apram piragu munnadi pidikala thirumba eduthutu ponga "
        "naalai innaikku kaalai maalai mathiyam vendam illa aama aamaa aamam sari seri naan enakku unga enga "
        "veetla veetula veedu varunga vaanga vanga anuppunga anupunga pannunga pannidunga eppo enna romba konjam "
        "panren pannren panniduren pannidren katturen kattaren kattiduren kattidren anupuren anupidren tharen thaaren kudukuren "
        "vanakkam nandri neenga yaaru yaar evlo evalo ethana ethanai velli kizhamai eppadi yen varala varum marupadiyum marupadi thirumba ennoda "
        "irukken irukkom irupen iruppen mudiyathu mudiyadhu pannatheenga naalanaikku nalannaikku vandhu apram "
        "venum venam vendaam enaku enakku inniki inniku innaiki naalaiku nalaiku naalaiki madhiyam saayangalam sayangalam kaalaila "
        "saayandhram iruken irundhen irundhom iruka irukku iruku irukka varala vandhinga kudunga kudukanum kodukanum panravar pesanum "
        "sollunga solunga theriyala inimel anupadhinga anuppadhinga thirupi eduthukonga maari maaritten mudiyala mudiyuma evlavu".split()
    ),
    "te": frozenset(
        "kindaki paiki lenu inti daggara oorlo ooru vellanu vellali velthunna veltunna vastanu vasthanu vasta vachanu "
        "vacharu ravatledu ravatle teliyadu teliyaledu telusu levu unna unnam ippudu ippude ninna monna bayata bayataku "
        "bayatiki chelli thammudu tammudu annayya cheyyali marchali marchandi chesanu chesaru cheppanu chepparu adigaru "
        "istanu isthanu isthe kaavala konchem koncham chaala bagundi andaru andaram evvaru evariki lopala pakkana "
        "pakkinti talupu thalupu ayithe ayite ayindi aindi ayyindi poyindi poyanu teesukondi tisukondi teesuko avasaram untundi untadi "
        "vellipoyanu vellipoya tondaraga tondara twaraga malla naadi naadhi vaallu panilo entandi poyi "
        "vachaka ayyaka ayipoyaka tarvata taruvata bhojanam tinnaka nundi nunchi manasu nachaledu venakki panulu "
        "repu ellundi ivala eeroju udayam udayaanne podduna poddunne madhyahnam madhyanam sayantram saayantram ravali randi ravandi "
        "raavali raavaddu raavadu ravaddu pampandi pampinchandi pampakandi vaddu ledu avunu sare cheyandi cheyakandi cheyali "
        "gantalaku naaku abbayi ammayi unnayi andulo padukunna padukunnaru teeyaledu tiyaledu ledhu leru vachadu vaadu vadu maa intlo intiki undanu untanu untaanu untaru dayachesi kaadu maaku ante meeru nenu ekkada ekkadiki enduku evaru peru inka pampoddu pampodhu pampaku cheyyoddu cheyoddu marindi maarindi nuvvu naa idi emi dhanyavadalu dhanyavaadalu malli tappu "
        "cheyyocha cheyocha vaddhu ivvali ivvaali kattali dabbulu dabbu matladaali undha undaa epudu enni gantala roju "
        "eppudu entha undi emundi enti emiti unnanu unnaru vastundi vastaru vastharu vacchindi vachindi raledu raaledu kavali kaavali ivvandi "
        "theesukuntanu tisukuntanu cheppandi matladali namaskaram kudaradu parledu parvaledu emaindi ivvala inkoka roju".split()
    ),
    "kn": frozenset(
        "iddene hatra nalli barlilla "
        "kelage kelagade baralu agalla aagalla agolla aagolla baralla nenne ninne yaru iralilla irlilla barteeni gottilla "
        "gothilla gottu horage horgade iddini iddeeni iddivi idini idde bartira bartheera duddu eega madbeku tagolokke "
        "tagoloke oorige hogidde hogthini hogtini hogiddini hogiddivi namma nimma nimge avaru ivaru amele aamele swalpa "
        "beega bega yaako yake yaakandre hegide hege alli illi manege bagilu baagilu helidde helbeku sigalilla sikkilla "
        "bandru bandide tumba ondu hesaru ooru ninna "
        "kelasa mugida oota munche nantara "
        "naale nale naaladdu nadiddu indu ivattu beligge belagge belige madhyahna madhyana sanje beda bedi illa "
        "houdu haudu sari aythu aaytu kalisi kalsi kalisbedi banni barabedi madi maadi maadbedi gantege nanage "
        "maneli maneyalli irtini irthini dayavittu beku beka elli ellide yaake yaaru eshtu dhanyavadagalu dhanyavada tappu yavaga yaavaga neevu naanu "
        "barthini bartini kodi namaskara beligge nanna baralilla bandilla".split()
    ),
    "ml": frozenset(
        "ithra aarumilla aniyan "
        "thazhe thaazhe varan varaan innale aarum varam varaam eduthilla ariyilla purathanu purathaanu purathu thirakkanu "
        "thirakkaanu thirakkilanu vaangan vaangaan maattanam maatanam naattil nattil poyi poyirunnu kayyil kodukku "
        "kodukkoo njangal njangalude ningalude enne ennodu evideyanu enthanu enthaanu enthaa enthu enthina ippol ippo "
        "pinne vannu vannirunnu cheythu cheythilla cheyyam cheyyan parayu paranju parayam kandilla aanu aano undu "
        "undayirunnu ayirunnu veettilanu vendi mathram oru ithu athu onnum pettennu vegam chettan chechi "
        "joli kazhinju oonu munpu shesham vannittu "
        "naale nale mattannal mattanaal innu ravile raavile uchakku uchaykku vaikittu vaikunneram vaikunnerathu "
        "venda vendaa illa athe sheri shari ayakku ayakkoo ayakkaruthu varoo varu varanda manikku enikku "
        "veettil undakum kaanum cheyyaruthu cheyyu mathi pattilla pattum evide evideya ningal njan njaan ente eppol "
        "enthukondu ethra aaranu vannilla kittiyilla kitti namaskaram tharu nanni varum ravile uchakku vaikittu".split()
    ),
    "mr": frozenset(
        "madhe gharat alach evdha ushir ushira gheil "
        "shakat shakto shakte shakla shaklo shakle koni navhta navhte navhti navto navhto yein yeil yeto yete yetay "
        "uchalla mahit mahiti ahe ahet nahit gheta gheun ghya ghyaycha ghyayla ghetla badlaycha gavi gavala gelo gele "
        "geli gelay hoto kade karaycha karayla zala zhala zali zhali jhala jhali kaahi kaay amhi aamhi amcha amchya "
        "tumcha tumchi tumhala mazya majhya tyala tyanna punha lavkar laukar sagla sagle ithe tithe "
        "sampalyavar sutlyavar zalyavar jhalyavar alyavar nantar janyaadhi "
        "udya udyala parva sakali sakaali dupari sandhyakali sandhyakaali nako naka aahe aahet naahi pathva "
        "pathava pathvu pahije hoy chalel thik vajta wajta mala majha mazha ghari kara yeu yava kuthe kadhi kiti tumhi "
        "mazi majhi maza aali aliye kon konta dya dyayche aala nahiye yenar".split()
    ),
    "gu": frozenset(
        "aatlu modu mahina "
        "aavi avi shakto shakyo shakyu nahotu nhotu nahoto nahta nahoti aavish avish upadyo upadyu chu chhu chiye chhiye "
        "aavsho avsho aavso aapjo apjo aapo atyare atyaare hamna lai badalvu badalvanu sarnamu sarnaamu gaam gayo hatu "
        "karvu karvanu karyu thayu thayo thase thashe joyu kevu tamne tamaru tamari ame amaru etle haju fari farithi "
        "ahiya jaish mokaljo kahyu kidhu lidhu didhu aavyo aavya avyo "
        "pachi pachhi jamya pahela patya "
        "aaje kaale kale aavtikale parmdivse savare savaare bapore sanje saanje nathi naa mokli moklo moklavo "
        "moklajo joie joiye chhe che hu maru amne vagye vage karjo aavjo barabar chalse ghare kyare ketla kyan tame "
        "mane avyu aavyu mari maro ketlu shu nathi moklo sanje savare bapore hato hati hata aavse aavshe avse kem".split()
    ),
    "bn": frozenset(
        "eto nebe "
        "namte parbo parbona parini parchi parchina nei keu chilo chhilo chhilam asbo ashbo ashbe esheche eseche dhorini "
        "janina baire ekhon byasto niyechi nebo nibo thikana bodlate bodlabo gechilam gechhilam gechi giyechilam giyechi "
        "dao amra amader apnar apnara apnader kintu jonno jonne shudhu sudhu ektu bhalo kichu kichhu bolechi bolben bolun "
        "koreni korechi korbo korchi korte hoyeche hoyni hoini hochche hocche gelo "
        "theke phire sesh jawar jabar kheye khawar kaj kaaj ferot lagbena "
        "aajke aagamikal agamikal kalke porshu porsu sokale shokale sokal dupure bikele bikale sondhay sondhe "
        "sondhyay pathan pathiye pathaben paathan thakbo thakbona bari barite korun korben hobe hobena naa ami "
        "amar amake lagbe lagbena darkar asun asben ashun tay thik ache kothay kokhon koto keno apni taka dite hobe niye pathan bikele sondhay sokale asbe aseni chilam dhonnobad dhonyobad".split()
    ),
    "as": frozenset(
        "nuwaru nuarilu nuwarilu nuarilo noarilu asilu asilo asil hoise hoisil etiya tetiya bahirot bahiroloi ghoror kunu "
        "najanu najano kalike ahim gosilu goisilu thikona lagise korim korilu koribo pathabo "
        "kaile pisot juwar agote "
        "apuni aapuni apunar kailoi kaliloi aajiloi porhiloi ratipua puwa duporiya godhuli sandhiya abeli pothiyaok pathiyabo nalage "
        "nelage moi mok mur ghorot thakim lagibo korok aahok bojat dibo kot kiman ketiya ahibo".split()
    ),
    "or": frozenset(
        "parilini parilinahin paribini paribi nathilu nathila nahanti kemiti keuthi kouthu tume apananka achhanti thila "
        "thilu asibe asila bahare tanka ebe emiti kahinki kahiki kichhi janini jibi jauchi jauchhi heba helani diantu "
        "diyantu neba darakar sabu "
        "sariba khaiba agaru "
        "aaji kali aasantakali paradina sakale sakala dipahare dwiprahare sandhyare sandhya pathantu pathaantu "
        "pathaibe darkar nahin nahi haba asantu mo ghare rahibi achhi karantu tharu baje kouthi keunthi kebe kete achi asiba mora dhanyabad gharare thili nathili".split()
    ) - {"nahi", "baje", "kali", "sandhya", "mo"},
    "pa": frozenset(
        "inni inna bhra lavega laavega "
        "thalle thale sakda sakdi sakde sakya sakiya sakeya aavanga aavangi aaunga jaavanga jawanga chukkya chukya "
        "chakkeya chakya lai pind pindh siga sigi kujh kuj ohnu ohna ohda sadda saade saada sadde tuhanu tuhade tuhadi "
        "twada twade twanu kidda kiddan kivein kiven vich vicho othe ethe janda jandi jande kehnda kehnde aunda aundi "
        "dasso dasna karange karanga karangi rahanga milya milea kade ithe "
        "ton magron pehlan "
        "ajj kallh bhalke parson savere sawere dupehre dupehar shaami shami bhejo bhejdo ghalo karo nahin haanji "
        "tusi tuhada mainu sanu saanu vajje chahida chahidi hove aayo leke hega haiga nu si san deo kithe kithey kitthe ghallo kadon kinne aauga".split()
    ) - {"parson", "savere", "sawere", "dupehar", "bhejo", "bhejdo", "karo", "nahin", "haanji"},
    "ur": frozenset(),
}

CORE: dict = {
    "leaves_home": [
      "leave for ~ work", "leave for ~ office", "leave for ~ college", "leave home", "leave the house", "leave at",
      "go to work", "go to office", "go to college", "office jata", "office jaata", "office jaati", "office jati",
      "office ja", "nikal jata", "nikal jaata", "nikal jati", "nikal jaati", "nikalta hu*", "nikalti hu*",
      "nikal jaunga", "nikal jaungi", "ऑफिस जाता", "ऑफिस जाती", "निकल जाता", "निकल जाती", "निकलता हूँ", "निकलती हूँ",
      "ஆபீஸ் போவேன்*", "ஆபீஸ் கிளம்பி*", "கிளம்பிடுவேன்*", "வேலைக்கு போ*"
    ],
    "any_day": [
      "any day", "any of the days", "any of these days", "whichever day", "whatever day", "sometime this week",
      "some time this week", "this week sometime", "this week", "whenever", "when ever", "any date", "no preference",
      "you decide", "your choice", "as you like", "up to you", "kisi bhi din", "koi bhi din", "kisi din bhi",
      "jab bhi", "jab marzi", "jis din", "is hafte", "iss hafte", "किसी भी दिन", "कोई भी दिन", "जब भी", "जब मर्जी",
      "जब मर्ज़ी", "इस हफ्ते", "इस हफ़्ते", "எந்த நாளும்", "எந்த நாளா இருந்தாலும்*", "எந்த நாளானாலும்",
      "என்னைக்கு வேணும்னாலும்*", "எப்ப வேணா", "எப்போ வேணா", "இந்த வாரம்", "endha naalum", "entha naalum",
      "eppo vena", "eppa vena", "eppo venaalum", "eppo venumnalum",
      "any other day", "another day is fine", "kisi aur din", "kisi dusre din", "किसी और दिन", "வேற எந்த நாளும்*",
    ],
    "any_alone": [
      "any", "anything", "whichever", "whatever", "koi bhi", "kuch bhi", "कोई भी", "कुछ भी", "ஏதாவது", "எதுனாலும்",
      "எதுவா இருந்தாலும்"
    ],
    "at_fault": [
      "what is wrong with", "what's wrong with", "whats wrong with", "what is wrong in", "what is the mistake",
      "what mistake", "kya galat hai", "kya galti*", "kya gadbad*", "kya kami*", "क्या गलत*", "क्या गलती*",
      "क्या गड़बड़*", "என்ன தப்பு*", "என்ன தவறு*", "enna thappu"
    ],
    "wants_it": [
      "parcel chahiye", "order chahiye", "saman chahiye", "chahiye mujhe", "पार्सल चाहिए", "ऑर्डर चाहिए",
      "सामान चाहिए", "चाहिए मुझे", "பார்சல் வேணும்*", "பார்சல் வேண்டும்*", "ஆர்டர் வேணும்*", "ஆர்டர் வேண்டும்*",
      "parcel venum", "order venum", "delivery chahiye", "delivery karwa do", "delivery karwa dijiye", "delivery kara do",
      "parcel bhej do", "parcel bhejo", "parcel bhej dijiye", "parcel bhejiye", "order bhej do", "order bhejo", "saman bhej do",
      "parcel de do", "order de do", "डिलीवरी चाहिए", "डिलिवरी चाहिए", "डिलीवरी करवा दो", "डिलीवरी करवा दीजिए", "पार्सल भेज दो",
      "पार्सल भेजो", "पार्सल भेज दीजिए", "पार्सल भेजिए", "ऑर्डर भेज दो", "ऑर्डर भेज दीजिए", "सामान भेज दो", "पार्सल दे दो",
      "டெலிவரி வேணும்*", "டெலிவரி வேண்டும்*", "டெலிவரி வேண்டுமே", "பார்சல் அனுப்புங்க*", "பார்சல் கொடுங்க*", "ஆர்டர் அனுப்புங்க*",
      "delivery venum", "delivery vendum", "parcel vendum", "order vendum", "enakku vendum", "parcel anuppunga", "parcel anupunga",
      "parcel kudunga", "please deliver", "deliver it please", "delivery please", "deliver my parcel", "deliver my order",
      "deliver my package", "send my parcel", "send my order", "send my package", "want to receive it", "want to receive my parcel",
      "want to receive my order", "want it delivered", "want my order delivered", "want my parcel delivered", "still want it",
      *(f"{verb} {whose}{goods}" for verb in ("want", "need") for whose in ("", "my ", "the ", "this ", "a ", "our ")
        for goods in ("delivery", "redelivery", "parcel", "order", "package"))
    ],
    "unhappy": [
      "no news", "no update", "no updates", "koi khabar nahi*", "koi update nahi*", "कोई खबर नहीं*", "कोई ख़बर नहीं*", "कोई अपडेट नहीं*",
      "didn't pick my call*", "didn't pick up my call*", "not picking my call*", "isn't picking my call*", "isn't answering my call*", "aren't picking my call*", "not picking up my call*", "not answering my call*", "boy ne phone nahi utha*",
      "wale ne phone nahi utha*", "bhaiya ne phone nahi utha*", "mera phone nahi utha*", "mera call nahi utha*", "nobody told", "no one told", "nobody informed", "no one informed", "wasn't informed", "was not informed", "i already told", "already told you", "asking again",
      "why are you asking", "ask again and again", "same question", "wrong house", "wrong building", "someone else's house", "kisi ne bataya nahi*", "kisi ne nahi bataya*",
      "kisine bataya nahi*", "kisine nahi bataya*", "kisi ne btaya nahi*", "kisine btaya nahi*", "kisine nahi btaya*", "galat ghar*", "pehle hi bata*", "pehle bhi bata*", "already bata*", "किसी ने नहीं बताया*",
      "किसी ने बताया नहीं*", "गलत घर*", "पहले ही बता*", "पहले भी बता*", "யாரும் சொல்லல*", "யாரும் சொல்லவில்லை*", "ஏற்கனவே சொன்னேன்*", "வேற வீட்டுக்கு*",
      "yaarum sollala*", "yerkanave sonnen*", "already sonnen*", "vera veetukku*",
      "don't trust", "do not trust", "no trust", "was expecting it", "was expecting this", "was expecting my", "expected it yesterday",
      "expected it earlier", "bharosa nahi*", "bharosa nahin*", "भरोसा नहीं*", "நம்பிக்கை இல்ல*", "nambikkai illa*",
      "third time", "second time", "fourth time", "3rd time", "2nd time", "4th time", "5th time", "already told", "told you already", "already said",
      "told you before", "taking so long", "itna late", "itni der", "इतना लेट*", "इतनी देर*", "இவ்ளோ லேட்*", "இவ்வளவு லேட்*", "ivlo late*", "again and again", "every time", "everytime", "so many times",
      "how many times", "many times", "not happy", "bad service", "poor service", "worst service", "disappointed",
      "fed up", "days late", "very late", "too late already", "so late", "waiting since", "waiting for so long",
      "waiting for days", "been waiting", "keep failing", "always late", "baar baar", "bar bar", "har baar",
      "kitni baar", "teesri baar", "dusri baar", "itni baar", "kab se wait", "kitne din se", "itne din se",
      "bahut late", "बार बार", "बार-बार", "हर बार", "कितनी बार", "तीसरी बार", "इतनी बार", "कब से इंतज़ार*",
      "कब से इंतजार*", "इतने दिन से", "कितने दिन से", "बहुत लेट*", "எத்தனை தடவை*", "எத்தனை முறை*", "எத்தன தடவ*",
      "திரும்ப திரும்ப*", "ஒவ்வொரு தடவையும்*", "எவ்ளோ நாளா*", "எத்தனை நாளா*", "ethana thadava", "ethanai thadavai",
      "evlo naala"
    ],
    "missed_it": [
      "in a meeting", "in meeting", "was out", "was outside", "were out", "wasn't home", "was not home",
      "i was in", "i was at", "we were in", "we were at", "was in gym", "was in the gym", "i went to", "we went to", "i had gone", "we had gone",
      "am out of station", "was out of station", "am out of town", "was out of town", "am in my village", "am in village", "at my native", "in my native",
      "went to my native", "in my hometown", "i forgot", "totally forgot", "my fault", "my mistake", "didn't here", "dint c", "didnt c", "didn't c", "didn't hear", "did not hear", "on another call",
      "on another line", "was on a call", "was on call", "phone was with", "phone was wid", "phone with my", "didn't see ~ call", "didn't see ~ message", "didn't notice",
      "me tha", "mein tha", "mai tha", "pe tha", "par tha", "me thi", "mein thi", "pe thi", "par thi", "mandir gaya*", "mandir gya*", "mandir gyi*", "bhul gya*", "bhool gya*", "bhul gyi*", "gaon gya*", "mandir gayi*",
      "gaon me hu", "gaon me hoon", "gaon mein hoon", "gaon gaya*", "gaon gayi*", "gaon aaya*", "ke paas tha", "ke pas tha", "sunai nahi di*", "suna nahi",
      "bhool gaya*", "bhool gayi*", "bhul gaya*", "bhul gayi*", "meri galti*", "में था*", "में थी*", "में थे*", "गांव में*", "गाँव में*", "मंदिर गया*",
      "मंदिर गई*", "भूल गया*", "भूल गई*", "मेरी गलती*", "मेरी ग़लती*", "सुनाई नहीं दी*", "कॉल पर था*", "कॉल पर थी*", "के पास था*",
      "போயிருந்தேன்*", "மறந்துட்டேன்*", "மறந்துவிட்டேன்*", "என் தப்பு*", "என் தவறு*", "கேக்கல*", "கேட்கவில்லை*", "ஊர்ல இருக்கேன்*", "ஊர்ல இருந்தேன்*",
      "ஜிம்ல*", "வேற கால்ல*", "poyirundhen*", "poirunthen*", "marandhuten*", "marandhutten*", "maranthuten*", "maranthutten*", "en thappu*", "oorla iruk*", "oorla irund*",
      "phone was dead", "phone is dead", "phone died", "phone got dead", "battery died", "phone ~ not charged", "no charge in",
      "no charging", "was charging", "in the bathroom", "in bathroom", "in the washroom", "in washroom", "taking bath", "taking a bath",
      "in the shower", "baby was sleeping", "kid was sleeping", "kids were sleeping", "were sleeping", "were asleep", "fell asleep", "driving at that",
      "just now saw", "just now i saw", "just saw", "saw this now", "saw ~ message now", "seeing this now", "seeing ~ message now",
      "it was raining", "was heavy rain", "was raining", "power cut", "no power", "no current", "current was not there", "didn't open the door",
      "did not open the door", "couldn't open", "could not open", "gaadi chala*", "gadi chala*", "nahane gaya*", "nahane gayi*", "naha raha*", "maine phone nahi utha*", "main phone nahi utha*", "phone nahi utha pa*", "phone nahi utha saka*", "मैंने फोन नहीं उठा*", "फोन नहीं उठा पा*",
      "naha rahi*", "bathroom me tha", "bathroom mein tha", "bathroom me thi", "bathroom mein thi", "charge nahi tha", "charging nahi thi",
      "battery khatam*", "abhi dekha*", "abhi message dekha*", "barish ho rahi thi", "baarish ho rahi thi", "barish thi", "baarish thi",
      "light nahi thi", "bijli nahi thi", "गाड़ी चला*", "नहा रहा*", "नहा रही*", "बाथरूम में*", "बैटरी खत्म*", "बैटरी ख़त्म*", "चार्ज नहीं था*",
      "अभी देखा*", "अभी मैसेज देखा*", "बारिश हो रही थी*", "बारिश थी*", "लाइट नहीं थी*", "बिजली नहीं थी*", "வண்டி ஓட்டிட்டு*",
      "குளிச்சிட்டு*", "பாத்ரூம்ல*", "சார்ஜ் இல்ல*", "இப்போ தான் பார்த்தேன்*", "இப்பதான் பார்த்தேன்*", "மழை பெய்*", "கரண்ட் இல்ல*",
      "vandi ottitu*", "kulichitu*", "bathroom la*", "charge illa*", "ippo than pathen*", "ippo dhan pathen*", "mazhai peiy*", "current illa*",
      "wasn't at home", "was not at home", "were not at home", "weren't at home", "was sleeping", "was asleep",
      "was busy", "was driving", "was travelling", "was traveling", "was at work", "was in office", "was at office",
      "was at the office", "on silent", "phone was silent", "phone was off", "switched off", "couldn't pick",
      "could not pick", "couldn't attend", "could not attend", "didn't see the call", "didn't see your call",
      "did not see your call", "didn't hear", "did not hear", "missed the call", "missed your call",
      "missed his call", "couldn't answer", "could not answer", "battery was dead", "no network", "was bathing",
      "was in the shower", "was unwell", "was not well", "silent pe tha", "silent pe thi", "silent par tha",
      "silent mode", "phone silent", "phone band tha", "phone off tha", "bahar tha", "bahar thi", "bahar the",
      "bahar gaya tha", "bahar gayi thi", "office me tha", "office mein tha", "office me thi", "office mein thi",
      "office me hu", "office mein hoon", "office me hoon", "meeting me tha", "meeting mein tha", "meeting me thi",
      "meeting mein thi", "so raha tha", "so rahi thi", "so gaya tha", "so gayi thi", "ghar pe nahi tha",
      "ghar pe nahi thi", "ghar par nahi tha", "ghar par nahi thi", "ghar nahi tha", "ghar pe nahi the",
      "utha nahi paya", "utha nahi payi", "nahi utha paya", "nahi utha payi", "nahi utha saka", "dekha nahi call",
      "call nahi dekha", "call miss", "बाहर था", "बाहर थी", "बाहर थे", "बाहर गया था", "बाहर गई थी", "साइलेंट*",
      "मीटिंग में*", "सो रहा था", "सो रही थी", "सो गया था", "सो गई थी", "घर पर नहीं था", "घर पर नहीं थी",
      "घर पर नहीं थे", "घर पे नहीं था", "ऑफिस में था", "ऑफिस में थी", "नहीं उठा पाया*", "नहीं उठा पाई*",
      "उठा नहीं पाया*", "उठा नहीं पाई*", "फोन बंद था", "कॉल नहीं देखा*", "வெளியே இருந்தேன்*", "வெளியில இருந்தேன்*",
      "வெளியில் இருந்தேன்*", "வெளில இருந்தேன்*", "வீட்ல இல்ல அப்போ*", "சைலண்ட்*", "சைலன்ட்*", "மீட்டிங்ல*",
      "மீட்டிங்கில்*", "தூங்கிட்டு இருந்தேன்*", "தூங்கிட்டேன்*", "ஆபீஸ்ல இருந்தேன்*", "எடுக்க முடியல*",
      "எடுக்க முடியவில்லை*", "veliya irundhen", "veliye irundhen", "veliya irunthen", "eduka mudiyala",
      "edukka mudiyala", "edukka mudiyalai", "thoongitu irundhen", "office la irundhen", "meeting la irundhen",
      "missed it", "missed him", "missed the delivery", "miss ho gaya", "miss ho gayi", "मिस हो गया", "मिस हो गई",
      "மிஸ் ஆயிடுச்சு*", "மிஸ் ஆகிடுச்சு*", "miss aagiduchu", "miss aayiduchu", "miss panniten",
      "not at home", "nobody at home", "no one at home", "nobody home", "no one home", "nobody is ~ home", "no one is ~ home",
      "nobody was ~ home", "no one was ~ home", "out of station", "outof station", "i'm busy", "am busy", "busy now", "busy right now",
      "not now", "some other time", "tell you later", "let you know", "talk later", "will tell you", "later",
      "ghar pe koi nahi*", "ghar par koi nahi*", "ghar mein koi nahi*", "ghar me koi nahi*", "busy hoon", "busy tha", "busy thi", "abhi busy",
      "baad mein bata*", "baad me bata*", "घर पर कोई नहीं*", "घर पे कोई नहीं*", "घर में कोई नहीं*", "बिजी हूं", "व्यस्त हूं", "अभी बिजी*",
      "बाद में बता*", "வீட்ல யாரும் இல்ல*", "வீட்டில் யாரும் இல்ல*", "பிஸியா இருக்*", "veetla yaarum illa*", "veetla yarum illa*", "busy ah iruk*",
    ],
    "pay_at_door": [
      "card to the delivery", "card machine", "swipe machine", "swiping machine", "pos machine",
      "pay the delivery boy by", "upi to the delivery", "upi to delivery", "pay him by",
      "card at delivery", "card at the door", "card on delivery", "upi at delivery", "upi at the door",
      "upi on delivery", "card se de*", "swipe kar*", "कार्ड मशीन*", "स्वाइप मशीन*", "कार्ड से दे*",
      "கார்டு மெஷின்*", "கார்ட் மெஷின்*", "ஸ்வைப் மெஷின்*"
    ],
    "complaint": [
      "complain*", "complaint*", "rude", "rudely", "misbehav*", "bad behaviour", "bad behavior", "shouted at",
      "shouting at", "unprofessional", "extra money", "more money than", "extra cash", "extra paise", "extra paisa", "zyada paise", "jyada paise", "एक्स्ट्रा पैसे*", "ज़्यादा पैसे*",
      "ज्यादा पैसे*", "எக்ஸ்ட்ரா காசு*", "எக்ஸ்ட்ரா பணம்*", "அதிக பணம்*", "extra kaasu*", "extra kasu*", "extra panam*", "demanded money", "bribe", "asked me ~ transfer", "asked us ~ transfer", "asking me ~ transfer", "asking to transfer", "told me ~ transfer",
      "money to his", "money to her", "pay to his", "pay on his", "to his own account", "to his personal", "to his phone number",
      "apne account me maang*", "apne account mein maang*", "apne ~ paise maang*", "apne ~ paise mange", "apne ~ paise mang rah*",
      "अपने ~ पैसे मांग*", "अपने ~ पैसे माँग*", "shikayat*", "shikaayat*",
      "shikait*", "bura bartav", "gaali di", "gali di",
      "शिकायत*", "बुरा बर्ताव*", "गाली दी*", "दुर्व्यवहार*", "कंप्लेंट*", "புகார்*",
      "கம்ப்ளைண்ட்*", "கம்ப்ளெயின்ட்*", "மரியாதை இல்லாம*", "மரியாதையா பேசல*", "pugar", "pukar",
      "badtameezi*", "badtamizi*", "batameezi*", "delivery ~ badtameez*", "delivery ~ badtamiz*", "बदतमीज़ी*",
      "बदतमीजी*", "डिलीवरी ~ बदतमीज़*", "डिलीवरी ~ बदतमीज*",
      "damaged", "damage", "broken", "torn", "tampered", "already open", "already opened", "box was open",
      "replacement", "replace it", "replace", "exchange", "exchange it", "toota*", "tuta hua", "tooti*", "phata hua",
      "fata hua", "khula hua tha", "badal ke", "badal do", "badal dijiye", "badalna hai ~ saman", "टूटा*", "टूटी*",
      "फटा हुआ*", "खुला हुआ था*", "बदल के*", "एक्सचेंज*", "डैमेज*", "உடைஞ்ச*", "உடைஞ்சி*", "உடைந்த*", "கிழிஞ்ச*",
      "கிழிந்த*", "டேமேஜ்*", "எக்ஸ்சேஞ்ச்*", "udanji*", "udainj*",
],
    "which_days": [
      "what days", "which days", "what dates", "which dates", "what day is", "which day is", "days available",
      "dates available", "days are available", "dates are available", "available days", "available dates",
      "days do you have", "when are you available", "what are the options", "what options", "kaunse din",
      "kaun se din", "konse din", "kon se din", "kaunsi date", "kaun si date", "कौन से दिन", "कौनसे दिन",
      "कौन सी तारीख*", "किन दिनों", "எந்த நாள் எல்லாம்*", "எந்தெந்த நாள்*", "என்னென்ன நாள்*", "எந்த நாட்கள்*",
      "endha naal ellam", "entha naal ellam"
    ],
    "who": [
      "who", "who's this", "whos this", "who this", "who dis", "kaun", "kaun hai", "kaun ho", "kaun ho aap",
      "aap kaun", "कौन", "कौन है", "कौन हो", "कौन हो आप", "आप कौन", "யாரு", "யார்", "யாருங்க", "யாரு நீங்க",
      "நீங்க யாரு", "yaaru", "yaru",
      "yaaru neenga", "yaar neenga", "yaru neenga", "neenga yaaru", "neenga yaar", "yaaru idhu", "யார் நீங்க",
      "யார் நீங்கள்", "நீங்க யார்", "யார் பேசுறது*",
    ],
    "sooner_later": [
      "earlier", "bit early", "little early", "bit late", "little late", "bit later", "little later",
      "later than that", "after that time", "before that time", "thoda late", "thoda jaldi", "thoda pehle",
      "thoda baad", "thodi der baad", "thodi der se", "der se aana", "थोड़ा लेट", "थोड़ा जल्दी", "थोड़ा पहले",
      "थोड़ा बाद", "थोड़ी देर बाद", "थोड़ी देर से", "देर से आना", "konjam late*", "konjam seekiram*",
      "konjam sikiram*", "konjam munnadi*", "கொஞ்சம் லேட்*", "கொஞ்சம் சீக்கிர*", "கொஞ்சம் முன்னாடி*",
      "கொஞ்சம் தாமத*", "கொஞ்ச நேரம் கழிச்சு*"
    ],
    "waiting": [
      "wait", "waiting", "intezar*", "intezaar*", "intzar*", "intejar*", "इंतज़ार*", "इंतजार*", "वेट", "राह देख*"
    ],
    "until_day": ["till", "until", "upto", "up to", "tak", "tk", "तक", "வரை*", "varai*", "vara"],
    "from_day": [
      "from", "starting", "onwards", "onward", "se", "से", "லேர்ந்து", "லிருந்து", "இருந்து", "லேந்து", "முதல்",
      "*லேர்ந்து", "*லிருந்து", "*லேந்து", "*லருந்து", "lerndhu", "irundhu", "irundu", "lendhu"
    ],
    "note": [
      "no lift", "lift is not working", "lift not working", "lift isn't working", "can't come down", "cannot come down", "can not come down", "number is changed",
      "number has changed", "number changed", "changed my number", "neeche nahi aa*", "niche nahi aa*", "lift nahi hai", "number badal*", "number change ho*",
      "नीचे नहीं आ*", "लिफ्ट नहीं*", "नंबर बदल*", "नंबर चेंज*", "கீழே வர முடியாது*", "லிஃப்ட் இல்ல*", "நம்பர் மாறி*", "keezha vara mudiyathu*", "number maari*",
      *(f"{come} ~ gate" for come in ("come to the", "come from the", "come by the", "use the", "enter from the", "enter by the")),
      "leave it with", "leave with", "leave ~ with", "leave it at the", "leave ~ at the", "leave at the",
      "leave ~ outside", "leave ~ by the", "keep it with", "keep ~ at the", "keep ~ outside", "drop ~ at the",
      "drop ~ outside", "ring the bell", "ring ~ bell", "press the bell", "bell twice", "don't ring", "do not ring",
      "knock", "gate code", "door code", "don't have change", "do not have change", "bring change", "carry change",
      "exact change", "loose change", "note for the delivery person", "gate pe rakh*", "gate par rakh*",
      "darwaze pe rakh*", "darwaze par rakh*", "bahar rakh*", "ke paas rakh*", "ke paas chhod*", "ke paas chod*",
      "pe chhod dena", "par chhod dena", "ghanti baja*", "bell baja*", "chutta", "chhutta", "chutte", "chhutte",
      "chutta nahi", "chhutta nahi", "khulle paise", "khule paise", "khulle nahi", "गेट पर रख*", "गेट पे रख*",
      "दरवाजे पर रख*", "दरवाज़े पर रख*", "बाहर रख*", "घंटी बजा*", "बेल बजा*", "छुट्टे", "छुट्टा", "खुले पैसे",
      "के पास रख*", "के पास छोड़*", "கேட்ல வை*", "கேட்ல வச்*", "கேட்ல வெச்*", "கேட் கிட்ட வை*", "கேட் கிட்ட வச்*",
      "வாசல்ல வை*", "வாசல்ல வச்*", "வெளியே வை*", "வெளியே வச்*", "வெளிய வை*", "வெளிய வச்*", "வெளில வை*", "வெளில வச்*",
      "பெல் அடி*", "காலிங் பெல்*", "சில்லறை*", "சில்லரை*", "gate la vachu*", "gate la vai*", "veliya vachu*",
      "veliya vai*", "bell adi*", "chillarai", "chillara",
      *(f"tell {whom}" for whom in ("the guard", "the watchman", "security", "the security")), "guard ko bol*", "guard ko bata*", "watchman ko bol*", "गार्ड को बोल*", "गार्ड को बता*",
      "வாட்ச்மேன் கிட்ட ~ சொல்லுங்க*", "செக்யூரிட்டி கிட்ட ~ சொல்லுங்க*",
      "tell him to", "tell the delivery", "tell the rider", "tell the courier", "tell the driver", "ask him to",
      "ask the delivery", "bhaiya ko bol*", "bhaiya ko keh*", "delivery boy ko bol*", "delivery boy ko keh*",
      "delivery wale ko bol*", "delivery wale ko keh*", "rider ko bol*", "driver ko bol*", "usko bol*", "usko keh*",
      "unko bol*", "unko keh*", "भैया को बोल*", "भैया को कह*", "डिलीवरी बॉय को बोल*", "डिलीवरी बॉय को कह*",
      "डिलीवरी वाले को बोल*", "डिलीवरी वाले को कह*", "उसको बोल*", "उनको बोल*", "उन्हें बोल*", "उन्हें कह*",
      "उनसे कह*", "டெலிவரி பாய் ~ சொல்லுங்க*", "அவர்கிட்ட ~ சொல்லுங்க*", "அவங்க கிட்ட ~ சொல்லுங்க*",
      "delivery boy kitta ~ sollunga",
    ],
    "school": ["school", "schools", "skool", "स्कूल*", "ஸ்கூல்*", "பள்ளி*"],
    "routine_morning": [
        "first thing in the day", "early in the day", "before school", "first thing on", "first thing tomorrow", "first thing today",
        "first thing monday", "first thing tuesday", "first thing wednesday", "first thing thursday", "first thing friday",
        "first thing saturday", "first thing kal",
    ],
    "routine_afternoon": ["after having lunch", "after eating lunch", "after school"],
    "routine_evening": [
      "post office hours", "post work", "post office hrs", "after office hours", "leaving office", "leave office",
      "when office closes"
    ],
    "still_doing": [
      "hai", "hain", "hoon", "hu", "hun", "me", "mein", "main", "raha", "rahi", "hoga", "undi", "lo", "unna*",
      "unta*", "irukku", "irukken", "iruken", "in", "at", "on", "है", "हैं", "हूँ", "हूं", "में", "रहा", "रही",
      "இருக்கு*", "இருக்கே*"
    ],
    "before_doing": [
      "se pehle", "ke pehle", "से पहले*", "के पहले*", "से पूर्व*", "pogarathuku mun*", "pogaradhuku mun*",
      "poradhuku mun*", "porathuku mun*", "porathukku mun*", "pogum mun*", "pora mun*", "kelambarathuku mun*",
      "kilambarathuku mun*", "போறதுக்கு முன்*", "போகறதுக்கு முன்*", "போகிறதுக்கு முன்*", "போவதற்கு முன்*",
      "போகும் முன்*", "போற முன்*", "கிளம்பறதுக்கு முன்*", "கிளம்புறதுக்கு முன்*", "கிளம்பும் முன்*",
      "pogarathukku mun*", "pogaradhukku mun*", "poradhukku mun*", "poguradhukku mun*", "poguradhuku mun*",
      "poga mun*", "kilambaradhukku mun*", "kelambaradhukku mun*",
    ],
    "before_doing_pre": ["before"],
    "after_doing": [
      "ke baad", "k baad", "se aakar", "se aake", "se aa kar", "se aa ke", "se aate hi", "se laut*", "se wapsi*",
      "se wapas aa*", "se nikal*", "se free ho*", "se chhut*", "se chhoot*", "se chut*", "khatam ho*", "khatam kar*",
      "khatm ho*", "khatm kar*", "hote hi", "karke", "kar ke", "khake", "kha ke", "kha kar", "khakar", "gets over",
      "get over", "is over", "are over", "gets done", "is done", "is finished", "के बाद*", "से आकर*", "से आ कर*",
      "से आके", "से आते ही", "से लौट*", "से वापसी*", "से वापस आ*", "से निकल*", "खत्म हो*", "खत्म कर*", "ख़त्म हो*",
      "होते ही", "करके", "कर के", "खाकर", "खा कर", "खाके", "mudinju", "mudinji", "mudinja*", "mudinjath*",
      "mudinjadh*", "mudichu", "mudichit*", "mudichut*", "apram", "appuram", "aprom", "appram", "piragu",
      "vandhathum", "vandhadhum", "முடிஞ்சு*", "முடிஞ்ச*", "முடிந்த*", "முடித்து*", "முடித்த*", "முடிச்சு*",
      "முடிச்ச*", "அப்புறம்*", "அப்பறம்*", "பிறகு*", "பின்பு*", "வந்ததும்*", "வந்தப்புறம்*",
      "se ghar aa*", "se ghar pahunch*", "se ghar laut*", "se ghar wapas*", "से घर आ*", "से घर पहुँच*",
      "से घर पहुंच*", "से घर लौट*", "முடித்துவிட்டு*", "vandha piragu", "vandha apram",
      "get done", "are done", "are finished", "ends", "end", "finishes",
    ],
    "after_doing_pre": [
      "after", "once", "as soon as", "back from", "home from", "return from", "returning from",
      "returned from", "come from", "coming from", "off", "off from", "free from", "done with", "finish",
      "finishing", "finished"
    ],
    "dinner": ["dinner", "supper", "raat ka khana", "raat ke khane", "रात का खाना", "रात के खाने", "டின்னர்*"],
    "breakfast": [
      "breakfast", "nashta", "naashta", "nashte", "naashte", "tiffin", "नाश्ता*", "नाश्ते*", "டிபன்*", "டிஃபன்*"
    ],
    "meal": [
      "lunch", "khana", "khaana", "khane", "bhojan", "खाना", "खाने", "लंच*", "भोजन*", "saapadu", "saapaadu",
      "sapadu", "saapta", "saaptathuku", "saaptathukku", "சாப்பாடு*", "சாப்பாட்டு*", "சாப்பிட்ட", "சாப்பிட்டதுக்கு",
      "சாப்பிட்டதற்கு", "லஞ்ச்*"
    ],
    "work": [
      "work", "office", "ofc", "shift", "duty", "job", "college", "kaam", "daftar", "naukri", "office*", "ऑफिस*",
      "ऑफ़िस*", "आफिस*", "काम", "ड्यूटी*", "दफ्तर*", "दफ़्तर*", "नौकरी*", "velai", "வேலை*", "ஆபீஸ்*", "ஆபிஸ்*",
      "ஆஃபீஸ்*", "அலுவலக*", "டூட்டி*", "ட்யூட்டி*",
      "velaiku", "velaikku", "officeku", "officekku",
      "classes", "class", "tuition", "tuitions", "coaching",
    ],
    "nobody_came": [
      "no one came", "no one has come", "nobody came", "nobody has come", "no one visited", "nobody visited",
      "no one turned up", "nobody turned up", "never came", "never come", "didn't come", "not come to",
      "nobody delivered", "no one delivered", "fake attempt", "koi nahi aaya*", "koi aaya nahi*",
      "koi aaya hi nahi*", "कोई नहीं आया*", "कोई आया नहीं*", "कोई आया ही नहीं*", "யாரும் வரல*", "யாரும் வரவில்லை*",
      "yaarum varala*", "yaarum varavillai", "yarum varala*",
      "but i was there", "i was there only", "we were there", "i was very much there", "didn't even call", "did not even call", "didn't call me", "did not call me", "never called me", "call hi nahi kiya*", "call bhi nahi kiya*", "phone hi nahi kiya*",
      "phone bhi nahi kiya*", "nobody rang", "no one rang", "didn't ring", "nobody knocked", "no one knocked", "bell nahi baj*",
      "aaye hi nahi*", "aaya hi nahi*", "aap nahi aaye", "log nahi aaye", "आए ही नहीं*", "आया ही नहीं*",
      "யாரும் வரவே*", "yaarume varala*", "யாருமே வரல*",
      "never ~ called me", "never even called", "never got ~ call", "didn't get ~ call", "nobody called",
      "did nobody ~ call", "did nobody ~ call me", "did no one ~ call", "did no one ~ call me", "why didn't ~ call", "why didn't ~ call me",
      "no one called", "didn't even call", "without calling", "koi call nahi", "call nahi aaya*", "phone nahi aaya*",
      "boy didn't call", "boy didn't ~ call", "courier didn't ~ call", "he didn't ~ call", "they didn't ~ call", "you didn't ~ call", "didn't call me",
      "did not call me", "hasn't called", "haven't called", "not called me", "call nahi kiya*", "call nahi ki*", "phone nahi kiya*", "कॉल नहीं किया*",
      "कॉल नहीं की*", "फोन नहीं किया*", "கால் பண்ணல*", "போன் பண்ணல*", "call pannala*", "phone pannala*",
      "call bhi nahi*", "phone bhi nahi*", "कॉल नहीं आया*", "फोन नहीं आया*", "कॉल भी नहीं*", "फोन भी नहीं*",
      "போன் வரல*", "கால் வரல*", "phone varala*", "call varala*",
      "was at home", "was home", "were at home", "were home", "been home", "been at home",
      "ghar pe tha", "ghar pe thi", "ghar pe the",
      "ghar par tha", "ghar par thi", "ghar pe hi tha", "ghar pe hi thi", "ghar par hi tha", "ghar par hi thi",
      "घर पर था", "घर पर थी", "घर पर थे",
      "घर पर ही था", "घर पर ही थी", "घर पर ही थे", "घर पे था", "घर पे थी", "வீட்ல தான் இருந்தேன்*",
      "வீட்லதான் இருந்தேன்*", "வீட்ல இருந்தேன்*", "வீட்டில் இருந்தேன்*", "வீட்டில் தான் இருந்தேன்*",
      "வீட்டில்தான் இருந்தேன்*", "வீட்டுல தான் இருந்தேன்*", "veetla dhan irundhen", "veetla than irunthen",
      "veetla irundhen", "veetla irunthen",
      "pura din ghar ~ tha", "pura din ghar ~ thi", "din bhar ghar ~ tha", "din bhar ghar ~ thi", "पूरा दिन घर ~ था",
      "पूरा दिन घर ~ थी", "दिन भर घर ~ था", "दिन भर घर ~ थी",
],
    "not_received": [
      "didn't get ~ order", "didn't get ~ parcel", "didn't get ~ package", "didn't get ~ item",
      "didn't get ~ product", "didn't get it", "didn't receive*", "did not receive*", "not received",
      "haven't received", "haven't got", "hasn't arrived", "hasn't come", "hasn't reached", "not reached yet",
      "not arrived", "not come yet", "yet to receive", "not delivered yet", "still not delivered",
      "still not received", "still waiting", "abhi tak nahi*", "order ~ nahi mila*", "order ~ nahi mili*",
      "parcel ~ nahi mila*", "saman ~ nahi mila*", "mujhe nahi mila*", "अभी तक नहीं*", "ऑर्डर ~ नहीं मिला*",
      "पार्सल ~ नहीं मिला*", "सामान ~ नहीं मिला*", "मुझे नहीं मिला*", "இன்னும் வரல*", "இன்னும் வரவில்லை*",
      "இன்னும் கிடைக்கல*", "இன்னும் கிடைக்கவில்லை*", "innum varala*", "innum varavillai", "innum kidaikala*"
    ],
    "confused": [
      "what should i do", "what do i do", "what to do now", "what must i do", "what do i have to do", "what i have to do", "what i should do",
      "kya karu*", "kya karoon*", "kya karna*", "kya karein", "kya kare", "क्या करूं*", "क्या करूँ*", "क्या करना*", "क्या करें*", "என்ன பண்ணணும்*",
      "என்ன செய்யணும்*", "என்ன செய்ய வேண்டும்*", "என்ன பண்றது*", "enna pannanum*", "enna pannrathu*", "enna seiyanum*",
      "what do you mean", "what you mean", "what does ~ mean", "didn't understand", "don't understand",
      "not understand", "can't understand", "didn't get you", "don't get it", "not clear", "confused",
      "samajh nahi*", "samjha nahi", "samjhi nahi", "kya matlab*", "matlab kya*", "matlab", "समझ नहीं*", "समझा नहीं",
      "क्या मतलब*", "मतलब क्या*", "புரியல*", "புரியவில்லை*", "புரியலை*", "என்ன சொல்*", "puriyal*", "puriyavillai",
      "enna sol*"
    ],
    # Said on the phone more than typed: say it again; go on, I am listening; one minute; goodbye.
    "say_again": [
      "say that again", "say it again", "say again", "tell me again", "ask again", "ask me again", "repeat that", "repeat it", "repeat please",
      "please repeat", "can you repeat", "could you repeat", "can you please repeat", "repeat the question", "repeat again", "repeat once",
      "can't hear", "cannot hear", "can not hear", "couldn't hear", "could not hear", "didn't hear you", "did not hear you", "didn't hear that",
      "did not hear that", "not audible", "voice ~ breaking", "voice is not clear", "voice not clear", "speak louder", "speak loudly", "speak up",
      "speak slowly", "speak clearly", "what did you say", "what you said", "what are you saying", "what was the question", "what was your question",
      "what is the question", "what is your question", "what's the question", "beg your pardon", "phir se bol*", "fir se bol*", "phirse bol*",
      "firse bol*", "phir se bata*", "fir se bata*", "dobara bol*", "dubara bol*", "dobara bata*", "dubara bata*", "ek baar aur bol*", "wapas bol*",
      "repeat kar*", "repeat kijiye", "awaaz nahi*", "awaz nahi*", "aawaz nahi*", "aawaaz nahi*", "awaaz kat*", "awaz kat*", "awaaz clear nahi*",
      "awaz clear nahi*", "sunai nahi*", "sunayi nahi*", "kya bola", "kya bole", "kya kaha", "kya bol rahe*", "kya bol rahi*", "kya keh rahe*",
      "zor se bol*", "jor se bol*", "dheere bol*", "dhire bol*", "फिर से बोल*", "फिर से बता*", "दोबारा बोल*", "दुबारा बोल*", "दोबारा बता*",
      "दुबारा बता*", "एक बार और बोल*", "वापस बोल*", "रिपीट*", "आवाज़ नहीं*", "आवाज नहीं*", "आवाज़ कट*", "आवाज कट*", "आवाज़ साफ़ नहीं*",
      "आवाज साफ नहीं*", "सुनाई नहीं*", "क्या बोला", "क्या बोले", "क्या कहा", "क्या बोल रहे*", "क्या बोल रही*", "क्या कह रहे*", "ज़ोर से बोल*",
      "जोर से बोल*", "धीरे बोल*", "மறுபடி* சொல்*", "திரும்ப* சொல்*", "மீண்டும் சொல்*", "இன்னொரு தடவை சொல்*", "இன்னொரு முறை சொல்*", "ரிபீட்*",
      "என்ன சொன்னீங்க*", "என்ன சொன்னீர்கள்*", "சத்தமா பேசு*", "சத்தமாக பேசு*", "மெதுவா பேசு*", "marubadi* sol*", "marupadi* sol*", "thirumba sol*",
      "thirumbi sol*", "innoru thadava sol*", "enna sonninga*", "enna sonneenga*", "sathama pesu*"
    ],
    "go_on": [
      "tell me", "speaking", "speak", "go on", "continue", "say", "i am listening", "i'm listening", "listening", "i", "am", "here", "repeat",
      "pardon", "sorry", "come again", "excuse me", "boliye*", "bolie", "bolo", "bol", "batao", "bataiye*", "bataye", "batayiye", "kahiye",
      "sun raha*", "sun rahi*", "sunao", "bol raha*", "bol rahi*", "main", "hoon", "hu", "बोलिए*", "बोलिये*", "बोलो", "बोल", "बताइए*", "बताइये*",
      "बताओ", "कहिए", "कहिये", "सुन रहा*", "सुन रही*", "बोल रहा*", "बोल रही*", "मैं", "हूँ", "हूं", "சொல்லுங்க*", "சொல்லு", "சொல்லுங்கள்*",
      "பேசுங்க*", "பேசறேன்", "பேசுறேன்", "sollunga*", "solunga", "sollu", "pesunga*", "pesuren", "pesaren"
    ],
    "hold_on": [
      "one minute", "one min", "1 minute", "1 min", "one second", "one sec", "one moment", "just a minute", "just a min", "just a second",
      "just a sec", "just a moment", "wait a minute", "wait a second", "wait a moment", "hold on", "hang on", "please wait", "wait please",
      "wait wait", "wait", "ek minute*", "ek min", "ek mint", "ek second", "ek sec", "do minute*", "2 minute*", "ruko", "rukiye*", "ruk jao",
      "ruk jaiye", "zara ruk*", "thoda ruk*", "hold karo", "hold kijiye", "एक मिनट*", "एक सेकंड*", "एक सेकेंड*", "दो मिनट*", "रुको", "रुकिए*",
      "रुकिये*", "रुक जाओ", "ज़रा रुक*", "जरा रुक*", "होल्ड*", "ஒரு நிமிஷ*", "ஒரு நிமிட*", "ரெண்டு நிமிஷ*", "ஒரு செகண்ட்*", "இருங்க*",
      "கொஞ்சம் இருங்க*", "வெயிட் பண்ணு*", "oru nimisham*", "oru nimidam*", "oru second", "rendu nimisham*", "irunga*", "konjam irunga*",
      "wait pannu*"
    ],
    "goodbye": [
      "bye", "bye bye", "goodbye", "good bye", "tata", "call later", "call me later", "call back later", "call me back later",
      "call after some time", "talk later", "talk to you later", "speak later", "can't talk", "cannot talk", "can't speak now", "hang up",
      "cut the call", "disconnect the call", "baad mein baat*", "baad me baat*", "baad mein call*", "baad me call*", "baad mein phone*",
      "baad me phone*", "phone rakhta*", "phone rakhti*", "rakhta hoon", "rakhta hu", "rakhti hoon", "rakhti hu", "abhi baat nahi*", "alvida",
      "khuda hafiz", "allah hafiz", "बाय", "बाय बाय", "अलविदा", "बाद में बात*", "बाद में कॉल*", "बाद में फोन*", "बाद में फ़ोन*", "फोन रखता*",
      "फोन रखती*", "रखता हूँ", "रखता हूं", "रखती हूँ", "रखती हूं", "अभी बात नहीं*", "பை", "பை பை", "அப்புறம் பேச*", "பிறகு பேச*", "அப்புறம் கால்*",
      "அப்புறம் கூப்பிடு*", "வைக்கிறேன்", "வெக்கிறேன்", "இப்ப பேச முடியாது*", "appuram pesu*", "apram pesu*", "appuram call*", "vekkiren",
      "vaikkiren", "ippo pesa mudiya*"
    ],
    "gets_home": [
      "home by", "back by", "reach*", "return by", "returning by", "free by", "available by", "there by",
      "come home", "coming home", "get home", "be back", "be home", "ghar pahunch*", "ghar pohoch*", "ghar pohch*",
      "pahunch jaunga", "pahunch jaungi", "ghar aa jaunga", "ghar aa jaungi", "ghar aaunga", "ghar aaungi",
      "घर पहुंच*", "घर पहुँच*", "घर आ जाऊंगा", "घर आ जाऊंगी", "வீட்டுக்கு வந்து*", "வீட்டுக்கு வர*"
    ],
    "resend": [
      "send again", "send it again", "send ~ parcel again", "send ~ order again", "deliver again",
      "deliver it again", "redeliver", "try again", "try once more", "try one more time", "come again",
      "come once more", "bring it again", "bring again", "deliver ~ parcel again", "deliver ~ order again",
      "another attempt", "one more attempt", "reattempt", "resend", "dobara bhej*", "dobara aao", "dobara aaiye",
      "dobara aana", "dobara lao", "dobara deliver*", "dobara try", "phir se bhej*", "fir se bhej*", "phir se aao",
      "phir se aana", "phir se deliver*", "phir bhej*", "दोबारा भेज*", "दोबारा आ*", "दोबारा ला*", "दोबारा डिलीवर*",
      "दुबारा भेज*", "दुबारा आ*", "फिर से भेज*", "फिर से आ*", "फिर से ला*", "फिर से डिलीवर*", "மறுபடி* அனுப்பு*",
      "மறுபடி* வா*", "மறுபடி* கொண்டு*", "திரும்ப வா*", "மீண்டும் அனுப்பு*", "மீண்டும் வா*",
      "marupadi* anup*", "marupadi* var*", "marupadi* vaanga", "marupadi* vanga", "meendum anup*",
      "redelivery", "attempt again", "arrange ~ delivery", "re attempt", "reschedule",
      "come later", "come after some time", "come another time", "come some other time", "come some other day",
      "come another day", "send later", "send it later", "bring it later", "deliver later", "deliver it later",
      "baad me aana", "baad me aao", "baad me aaiye", "baad me aaiyega", "baad me aa jana", "baad me bhej*",
      "baad me laana", "baad me lao", "baad mein aana", "baad mein aao", "baad mein aaiye", "baad mein bhej*",
      "baad mein laana", "बाद में आ*", "बाद में भेज*", "बाद में ला*", "apram vaanga", "apram vanga",
      "apparam vaanga", "appuram vaanga", "appuram vanga", "apram kondu*", "appuram kondu*", "அப்புறம் வா*",
      "அப்புறம் கொண்டு*", "பிறகு வா*", "அப்பறம் வா*",
      "send it once more", "send once more", "bring it once more", "deliver it once more", "deliver once more",
      "bring it some other time", "bring it another time", "bring it another day", "deliver some other time",
      "deliver another day", "deliver it another day", "deliver it some other day", "send it some other day",
      "send it another day", "one more time", "ek baar aur bhej*", "ek baar aur aa*", "ek aur baar bhej*",
      "ek aur baar aa*", "एक बार और भेज*", "एक बार और आ*",
    ],
    # Ordinary talk: greetings and questions (questions.py)
    "greeting": [
      "hi", "hello", "hey", "hii", "hlo", "hlw", "helo", "hellow", "heya", "hi there", "good morning",
      "good afternoon", "good evening", "gm", "greetings", "namaste*", "namasthe", "namaskar*", "नमस्ते*",
      "नमस्कार*", "हैलो*", "हेलो*", "हाय", "राम राम", "வணக்கம்*", "ஹலோ*", "ஹாய்*", "நமஸ்காரம்*", "vanakkam*",
      "salaam*", "salam*", "assalam*",
      "yo", "hola", "gud morning", "gud evening", "good mrng", "gm sir", "ram ram", "ஹாய்",
      "how are you", "how r you", "how are u", "kaise ho", "kaise hain", "kaise hai aap", "कैसे हो", "कैसे हैं",
      "எப்படி இருக்*", "eppadi irukk*", "epdi iruk*",
    ],
    "ask_about": [
      "யார் பேச*", "yaar pesu*", "yaru pesu*", "yaaru pesu*", "who are you", "who is this", "who this", "who ~ speaking", "who ~ texting", "who ~ messaging",
      "you ~ bot", "you ~ robot", "what is this message", "what is this msg", "what's this message", "which message is this", "why this message", "ye kya message*",
      "yeh kya message*", "ye kya msg*", "yeh kya msg*", "यह क्या मैसेज*", "ये क्या मैसेज*", "இது என்ன மெசேஜ்*", "idhu enna message*", "ithu enna message*",
      "are you ~ bot", "are you ~ robot", "are you ~ human", "are you ~ person", "are you ~ machine",
      "are you ~ real", "are you ai", "is this ~ bot", "is this ~ robot", "is this ~ human", "is this ~ automated",
      "is this ~ scam", "is this ~ fraud", "is this ~ fake", "is this ~ genuine", "what can you do", "your name",
      "what is this", "chatbot", "chat bot", "aap kaun*", "tum kaun*", "kaun ho", "kaun bol*", "kon bol*", "aap kon",
      "tum kon", "kon ho", "robot ho", "bot ho", "insaan ho", "insaan hai", "kaun hai aap", "आप कौन*", "कौन हैं आप",
      "कौन बोल*", "तुम कौन*", "कौन हो", "रोबोट*", "बॉट", "इंसान हो", "इंसान हैं", "நீங்க யார்*", "நீங்கள் யார்*",
      "யார் நீங்க*", "நீ யார்*", "யார் பேசுற*", "யாரு பேசுற*", "ரோபோ*", "neenga yaar*", "yaar neenga*", "nee yaar*",
      "yaaru pesur*",
      "am i ~ talking", "am i ~ chatting", "am i ~ speaking", "is anyone there", "anybody there", "anyone there", "are you there", "you there",
      "am i ~ person", "am i ~ human", "am i ~ bot", "am i ~ robot",
      "what is relay", "who is relay", "what's relay", "are you from", "who's this", "who's there",
    ],
    "ask_where": [
      "where", "where's", "wheres", "order status", "delivery status", "parcel status", "status", "track*", "kahan*",
      "kaha hai", "kaha pe", "kaha par", "kaha pahunch*", "kaha tak", "kidhar*", "कहां*", "किधर*", "स्टेटस*",
      "ट्रैक*", "எங்க ~ இருக்*", "எங்கே*", "எங்கு*", "எங்க வந்*", "எங்க போ*", "ஸ்டேட்டஸ்*", "ட்ராக்*",
      "enga irukku*", "enga iruku*", "yenga iruk*", "enga ~ irukku*", "enga vand*",
      "has it ~ reach*", "did it ~ reach*", "has ~ order reached", "has ~ parcel reached", "out for delivery",
      "update", "updates", "any news", "parcel lost", "order lost", "is ~ lost", "is ~ missing",
    ],
    "ask_why": [
      "why", "what happened", "how come", "what went wrong", "what ~ reason", "what ~ the problem",
      "what ~ the issue", "kyun*", "kyu*", "kyo", "kyon*", "kya hua*", "kya problem*", "kya dikkat*", "क्यों*",
      "क्यूं*", "क्या हुआ*", "क्या वजह*", "ஏன்*", "என்ன ஆச்சு*", "என்னாச்சு*", "என்ன பிரச்ச*", "yen", "yaen",
      "enna aachu*", "ennaachu*", "enna achu*",
      "reason", "undelivered", "delivery failed", "failed delivery", "non delivery",
    ],
    "ask_what": [
      "what ~ order*", "which ~ order*", "what ~ parcel", "which ~ parcel", "what ~ item", "which ~ item",
      "what ~ product", "which ~ product", "what ~ package", "which ~ package", "what's ~ inside",
      "what is ~ inside", "what ~ delivering", "what did i buy", "order details", "parcel details", "kaunsa order",
      "konsa order", "kaun sa order", "kon sa order", "kaunsa ~ parcel", "konsa ~ parcel", "kaunsa ~ saman",
      "kya ~ order kiya*", "order ~ kya hai", "parcel ~ kya hai", "order mein ~ kya", "parcel mein ~ kya",
      "कौन सा ऑर्डर*", "कौनसा ऑर्डर*", "कौन सा पार्सल*", "कौन सा सामान*", "क्या ~ ऑर्डर किया*", "ऑर्डर* ~ क्या है",
      "पार्सल* ~ क्या है", "पार्सल में ~ क्या", "ऑर्डर में ~ क्या", "என்ன ~ ஆர்டர்*", "எந்த ஆர்டர்*",
      "எந்த பார்சல்*", "ஆர்டர்* ~ என்ன", "பார்சல்* ~ என்ன", "என்ன பொருள்*", "enna ~ order", "entha order",
      "endha order", "order ~ enna", "entha parcel", "endha parcel",
      "what's in ~ parcel", "what's in ~ order", "what's in ~ package", "what's in ~ box", "what is in ~ parcel",
      "what is in ~ order", "what is in ~ package", "what is in ~ box", "what's in it",
      "kis cheez*", "kis chij*", "kya cheez*", "kya chij*", "konsi cheez*", "kaunsi cheez*", "kis company*",
      "which company", "which brand", "which shop", "which website", "ordered from where", "ye kya hai",
      "yeh kya hai", "ye kya parcel*", "किस चीज*", "किस चीज़*", "क्या चीज*", "क्या चीज़*", "ये क्या है",
      "यह क्या है", "कौन सी चीज*", "किस कंपनी*", "எந்த கம்பெனி*", "entha company",
      "kisne order*", "kisne mangwaya*", "who ordered*", "who placed*", "किसने ऑर्डर*", "किसने मंगवाया*",
      "enna irukk*", "enna iruk*", "yaar order*",
      "kya hai isme*", "isme kya*", "is mein kya*", "kya hai is mein", "andar kya*", "kya hai andar", "इसमें क्या*",
      "क्या है इसमें", "अंदर क्या*", "உள்ள என்ன*", "உள்ளே என்ன*", "ulla enna*", "what did you bring",
      "what are you bringing",
    ],
    "ask_amount": [
      "how much", "total amount", "price", "cost", "costs", "cod amount", "cash amount", "bill amount", "amount",
      "to pay", "pay how", "kitna", "kitne", "kitni", "keemat", "kimat", "कितना", "कितने", "कितनी", "कीमत*", "दाम",
      "रकम*", "எவ்வளவு*", "எவ்ளோ*", "எவ்ளவு*", "விலை*", "evlo*", "evvalavu*", "evalo", "evlavu*",
      "is it cod", "is it ~ cash", "is this cod", "is this ~ cash", "is it paid", "is it prepaid",
      "total", "total amt", "kitna paisa", "kitne paise", "कुल कितना*", "மொத்தம்*", "mottham*",
    ],
    "ask_courier": [
      "who ~ deliver*", "who ~ bring*", "who ~ come*", "who ~ coming", "who ~ bringing", "kaun ~ aayega*",
      "kaun ~ aa raha*", "kaun ~ aane*", "kaun ~ layega*", "kaun ~ laayega*", "kaun ~ la raha*", "kaun ~ lekar",
      "kaun ~ leke", "kaun ~ dega", "kaun ~ deliver*", "kon ~ aayega*", "kon ~ aa raha*", "kon ~ layega*",
      "kon ~ la raha*", "kon ~ deliver*", "कौन ~ आए*", "कौन ~ आ रहा*", "कौन ~ आने*", "कौन ~ लाए*", "कौन ~ ला रहा*",
      "कौन ~ लेकर*", "कौन ~ देगा", "कौन ~ डिलीवर*", "யார் ~ கொண்டு*", "யாரு ~ கொண்டு*", "யார் ~ வர*", "யாரு ~ வர*",
      "யார் ~ எடுத்*", "yaar ~ var*", "yaaru ~ var*", "yaru ~ var*", "yaar ~ kond*", "yaaru ~ kond*",
      "who's ~ deliver*", "who's ~ coming", "who's ~ bringing", "who's ~ bring*",
    ],
    "courier_person": [
      "delivery boy*", "delivery person*", "delivery man", "delivery men", "delivery guy*", "delivery agent*",
      "delivery partner*", "delivery executive*", "delivery bhai*", "delivery wala*", "delivery wale*",
      "delivery bhaiya*", "deliveryman", "deliveryboy", "rider*", "driver*", "courier boy*", "courier guy*",
      "courier person*", "courier man", "courier wala*", "courier wale*", "courier agent*", "डिलीवरी बॉय*",
      "डिलीवरी ब्वॉय*", "डिलीवरी वाला*", "डिलीवरी वाले*", "ड्राइवर*", "राइडर*", "कूरियर वाला*", "कूरियर वाले*",
      "டெலிவரி பாய்*", "டெலிவரி பையன்*", "டெலிவரி ஆள்*", "டிரைவர்*", "ரைடர்*",
      "delivery panravar*", "delivery panra*", "delivery panravanga*", "delivery pannuravar*", "delivery anna*",
      "delivery aal*", "delivery thambi*", "your agent*", "the agent*", "டெலிவரி பண்றவர்*", "டெலிவரி பண்ற*",
      "டெலிவரி அண்ணா*", "डिलीवरी भैया*", "डिलीवरी भाई*",
    ],
    "contact_words": [
      "name", "naam", "number", "no", "contact", "details", "detail", "info", "नाम", "नंबर*", "नम्बर*", "डिटेल*",
      "பெயர்*", "பேர்*", "பேரு", "நம்பர்*", "எண்*", "விவரம்*", "peyar", "peru"
    ],
    "ask_time": [
      "what time", "which time", "exact time", "exactly when", "when will", "when can", "when is", "when are",
      "when do", "when does", "when would", "when ~ come", "when ~ coming", "when ~ deliver*", "when ~ reach",
      "when ~ get", "when ~ arrive", "when exactly", "which day ~ come", "what day ~ come", "which day will", "what day will", "how long", "how soon", "how many days", "eta", "by when",
      "what hour", "delivery when", "order when", "parcel when", "come when", "coming when", "kab*", "kitne baje*", "kis time*", "kis samay*", "kis waqt*", "kitni der*", "kitna time*", "कब*",
      "कितने बजे*", "किस समय*", "किस टाइम*", "कितनी देर*", "कितना समय*", "எப்போ*", "எப்ப*", "எத்தனை மணி*",
      "எந்த நேரம்*", "எந்த டைம்*", "எவ்வளவு நேரம்*", "eppo*", "eppa*", "ethana mani*", "ethanai mani*", "entha time",
      "entha neram",
      "timings", "what ~ timing",
      "how many hours", "how much time", "how many minutes", "next hour", "within an hour", "half hour",
      "kitna time", "kitna samay",
      "latest time", "latest you deliver", "how late", "till what time", "until what time", "by what time",
      "last time ~ deliver", "kitne baje tak*", "कितने बजे तक*",
    ],
    "my_order": [
      "parcel", "parcels", "order", "orders", "package", "packet", "product", "item", "items", "shipment",
      "delivery", "courier", "saman", "samaan", "parcel ka", "order ka", "पार्सल*", "ऑर्डर*", "सामान*", "पैकेट*",
      "डिलीवरी*", "कूरियर*", "பார்சல்*", "ஆர்டர்*", "பொருள்*", "டெலிவரி*", "கூரியர்*",
      "undelivered", "failed", "delivered", "non delivery",
    ],
    # ================================================================= days
    "today": [
        "today", "aaj", "आज", "இன்று*", "இன்றே", "இன்னைக்*", "இன்றைக்*", "இண்ணைக்*", "இன்னிக்*", "இன்றைய*",
        "innaikku", "innaikke", "this morning", "this afternoon", "this evening", "later today",
        "inniki", "inniku", "innaiki", "innikku", "innikki",
    ],
    "now": [
        "right now", "right away", "immediately", "straight away",
        "abhi", "abhi ke abhi", "turant", "अभी", "तुरंत",
        "இப்பவே", "இப்போவே", "இப்போதே", "உடனே*", "உடனடி*", "ippave", "udane",
    ],
    # not a day, but a wish for the first one that is open
    "soon": [
        "soon", "sooner", "fast", "faster", "fastly", "quick", "quickly", "quicker", "asap", "a s a p", "as soon as possible", "as fast as possible",
        "as early as possible", "earliest", "at the earliest", "hurry", "hurry up", "speed up", "urgent", "urgently",
        "jaldi", "jaldi se", "jaldi se jaldi", "jitni jaldi ho sake", "fatafat", "jhatpat",
        "जल्दी", "जल्दी से", "जल्दी से जल्दी", "जितनी जल्दी हो सके", "जल्द", "जल्द से जल्द", "फटाफट", "शीघ्र",
        "சீக்கிரம்*", "சீக்கிரமா*", "விரைவில்", "விரைவாக*", "வேகமாக*", "வேகமா", "முடிஞ்ச வரை சீக்கிர*",
    ],
    # the customer wants something done: "thanks for letting me know" would sound like a promise
    "requests": [
        "please", "kindly", "tell him", "tell them", "ask him", "ask them", "make sure", "bring", "give", "send", "do it", "don't", "do not",
        "dena", "de do", "dijiye", "karna", "kar do", "kijiye", "bolo", "boliye", "bolna", "kripya", "lana", "le aana", "mat", "कृपया", "देना", "दो",
        "दीजिए", "करना", "कीजिए", "बोलना", "बोलिए", "लाना", "मत", "தயவு*", "சொல்லுங்க*", "கொடுங்க*", "குடுங்க*", "pannunga", "sollunga", "kudunga",
        "cheppandi", "ivvandi", "cheyandi", "cheyyandi", "dayachesi", "దయచేసి", "చెప్పండి", "ఇవ్వండి", "చేయండి", "చెయ్యండి", "ದಯವಿಟ್ಟು", "ಹೇಳಿ", "ಕೊಡಿ", "ಮಾಡಿ",
        "ദയവായി", "പറയൂ", "തരൂ", "ചെയ്യൂ", "कृपया", "सांगा", "द्या", "करा", "કૃપા", "કહેજો", "આપજો", "કરજો", "দয়া", "বলবেন", "দেবেন", "করবেন", "ਕਿਰਪਾ",
        "ਦੱਸੋ", "ਦਿਓ", "ਕਰੋ", "ଦୟାକରି", "କହିବେ", "ଦେବେ", "କରନ୍ତୁ", "অনুগ্ৰহ", "ক'ব", "দিব", "কৰিব", "براہ", "بتائیں", "دیں", "کریں",
    ],
    # beside "fast": "jaldi chahiye", "twaraga kavali"
    "wanted": [
        "need", "needed", "want", "wanted", "require", "chahiye", "chaiye", "chahie", "chahiye tha", "चाहिए", "வேணும்", "வேண்டும்", "venum", "vendum", "kavali",
        "kaavali", "kavaali", "కావాలి", "beku", "ಬೇಕು", "venam", "വേണം", "pahije", "पाहिजे", "हवं", "हवे", "हवी", "joie", "joiye", "જોઈએ", "chai", "lagbe", "চাই", "লাগবে",
        "chahida", "chahidi", "ਚਾਹੀਦਾ", "ਚਾਹੀਦੀ", "darkar", "ଦରକାର", "lage", "লাগে", "چاہیے", "چاہئے",
    ],
    "tomorrow": [
        "tomorrow", "kal", "कल", "நாளை*", "நாளக்கி*", "நாளைக்கு*", "நாளைக்கி*", "நாளைய*", "naalai", "நாளைக்காலை*",
        "நாளைகாலை*", "நாளைமாலை*", "நாளைக்குக்காலை*",
        "naalaiku", "nalaiki", "naalaiki", "nalaikki",
    ],
    "day_after": [
        "day after tomorrow", "day after", "dayafter tomorrow", "after tomorrow", "couple of days", "parso",
        "kal ke baad", "kal ke agle din", "परसों", "कल के बाद", "कल के अगले दिन",
        "நாளை மறுநாள்*", "நாளமறுநாள்*", "நாளை மறு நாள்*", "நாளைமறுநாள்*", "நாளை மறுதினம்*", "நாளைக்கு மறுநாள்*",
        "நாளன்னைக்கு*", "நாளன்னிக்கு*", "நாளான்னைக்கு*", "நாளன்றைக்கு*", "மறுநாள்*",
        "naalai marunaal", "naalai marunal", "nalannaikku", "naalannaikku", "naalanaikku",
        "naalanniku", "nalanniku", "naalannikku", "nalannikku", "naalaniku",
    ],
    "yesterday": [
        "yesterday", "beeta kal", "bita kal", "बीता कल", "बीते कल", "நேற்று*", "நேத்து*", "நேத்தைக்கு*", "nethu",
        "neethu", "netru",
    ],
    "next_week": [
        "next week", "next wk", "agle hafte", "agle week", "agle hafta", "agle haftay", "अगले हफ्ते", "अगले सप्ताह",
        "அடுத்த வாரம்*", "adutha vaaram", "adutha varam",
    ],
    "weekend": ["weekend", "week end", "weekends", "वीकेंड", "வீக்கெண்ட்*", "வீக்எண்ட்*", "வார இறுதி*"],
    "weekdays": [
        ["monday", "somvar", "som ko", "सोमवार", "सोम को", "मंडे", "मन्डे", "திங்கள*", "திங்கக்*", "திங்கட்*", "மண்டே*", "மன்டே*",
         "thingal", "thingalkizhamai", "thingakizhamai", "thingakilamai", "thingatkizhamai"],
        ["tuesday", "mangalvar", "mangal ko", "मंगलवार", "मंगल को", "ट्यूसडे", "ट्यूजडे", "செவ்வாய*", "டியூஸ்டே*", "sevvai",
         "sevvaikizhamai"],
        ["wednesday", "budhvar", "budh ko", "बुधवार", "बुध को", "वेडनेसडे", "वेडनसडे", "புதன*", "வெட்னஸ்டே*", "budhan", "puthan"],
        ["thursday", "guruvar", "guru ko", "गुरुवार", "गुरु को", "बृहस्पतिवार", "वीरवार", "थर्सडे", "வியாழ*", "தர்ஸ்டே*",
         "viyazhan", "viyalan"],
        ["friday", "shukravar", "shukra ko", "शुक्रवार", "शुक्र को", "फ्राइडे", "फ्राईडे", "வெள்ளி*", "ஃப்ரைடே*", "vellikizhamai", "velli kizhamai", "velli kilamai", "vellikilamai", "velli"],
        ["saturday", "shanivar", "shani ko", "शनिवार", "शनिचर", "शनि को", "सैटरडे", "सेटरडे", "सटरडे", "சனி*", "சாட்டர்டே*", "sani",
         "sanikizhamai", "sanikilamai", "sani kizhamai", "sani kilamai"],
        ["sunday", "ravivar", "रविवार", "इतवार", "संडे", "सन्डे", "ஞாயிறு*", "ஞாயிற்று*", "ஞாயித்து*",
         "ஞாயித்துக்*", "சண்டே*", "nyayiru", "gnayiru"],
    ],
    "next": ["next", "agle", "agla", "अगले", "अगला", "அடுத்த", "adutha"],
    "months": [
        ["jan", "january", "जनवरी", "ஜனவரி*"],
        ["feb", "february", "फरवरी", "பிப்ரவரி*"],
        ["mar", "march", "मार्च", "மார்ச்*"],
        ["apr", "april", "अप्रैल", "ஏப்ரல்*"],
        ["may", "मई", "மே"],
        ["jun", "june", "जून", "ஜூன்*"],
        ["jul", "july", "जुलाई", "ஜூலை*"],
        ["aug", "august", "अगस्त", "ஆகஸ்ட்*"],
        ["sep", "sept", "september", "सितंबर", "सितम्बर", "செப்டம்பர்*"],
        ["oct", "october", "अक्टूबर", "अक्तूबर", "அக்டோபர்*"],
        ["nov", "november", "नवंबर", "नवम्बर", "நவம்பர்*"],
        ["dec", "december", "दिसंबर", "दिसम्बर", "டிசம்பர்*"],
    ],
    "day_words": [
        "tarikh", "date", "dated", "तारीख", "தேதி*",
        # typed in English letters: Telugu, Tamil, Malayalam, Kannada, then the northern languages
        "tedi", "tedhi", "tedina", "tedeena", "tariku", "tareeku", "taariku", "thethi", "thedhi", "thedi", "theethi",
        "theeyathi", "thiyathi", "theeyathy", "thiyyathi", "teeyathi", "tarikhu", "tareekhu", "tarikhina",
        "taarikh", "tharikh", "tarikhe", "tareekhe", "tarikhla", "tarkhela", "tarikha",
    ],
    "ordinals": ["st", "nd", "rd", "th", "ஆம்", "ம்", "வது", "ஆந்", "ந்"],
    "ordinals_typed": ["am", "aam", "va", "vva", "ne", "nay"],  # only before a day word: "11 am thethi" is no hour
    # "#" stands for a digit or a number word
    "days_later": [
        "# days later", "# day later", "# days after", "after # days", "after # day", "in # days", "in # day",
        "within # days", "# din baad", "# din bad", "# din ke baad", "# din ke bad", "# din mein", "# din me",
        "# दिन बाद", "# दिन के बाद", "# दिन में", "# நாள் கழித்து", "# நாள் கழிச்சு", "# நாட்கள் கழித்து",
        "# நாட்களில்", "# நாளில்", "# நாள்ல", "# நாள் பிறகு", "# நாள் அப்புறம்", "# நாளைக்கு அப்புறம்",
        "# நாளைக்கு பிறகு", "# நாட்களுக்கு பிறகு", "# naal kalichu", "# naal kazhichu",
    ],
    "numbers": [  # 1 to 12: "do din baad", "paanch baje"
        ["one", "ek", "एक", "ஒரு", "ஒண்ணு", "ஒன்று"],
        ["two", "do", "दो", "ரெண்டு", "இரண்டு", "rendu"],
        ["three", "teen", "तीन", "மூணு", "மூன்று", "moonu"],
        ["four", "char", "chaar", "चार", "நாலு", "நான்கு", "naalu"],
        ["five", "paanch", "panch", "पांच", "அஞ்சு", "ஐந்து", "anju"],
        ["six", "chhe", "chhah", "chhai", "छह", "छः", "छे", "ஆறு", "aaru"],
        ["seven", "saat", "सात", "ஏழு", "yezhu"],
        ["eight", "aath", "आठ", "எட்டு", "ettu"],
        ["nine", "nau", "नौ", "ஒன்பது", "ஒம்பது", "onbathu", "ombathu"],
        ["ten", "dus", "das", "दस", "பத்து", "pathu", "patthu"],
        ["eleven", "gyarah", "gyara", "ग्यारह", "பதினொன்று", "பதினொண்ணு", "பதினோரு", "பதினொரு", "pathinonnu", "pathinoru"],
        ["twelve", "barah", "bara", "baarah", "बारह", "பன்னிரண்டு", "பன்னெண்டு", "pannendu"],
    ],
    # one and a half, two and a half, ...
    "half_hours": [
        ["dedh", "डेढ़", "ஒன்றரை", "ஒண்ணரை"], ["dhai", "dhaai", "ढाई", "अढ़ाई", "இரண்டரை", "ரெண்டரை"],
        ["மூன்றரை", "மூணரை"], ["நான்கரை", "நாலரை"], ["ஐந்தரை", "அஞ்சரை"], ["ஆறரை"], ["ஏழரை"], ["எட்டரை"],
        ["ஒன்பதரை", "ஒம்பதரை"], ["பத்தரை"], ["பதினொன்றரை", "பதினொண்ணரை"], ["பன்னிரண்டரை", "பன்னெண்டரை"],
    ],
    "half_past": ["saadhe", "sadhe", "saade", "sade", "साढ़े", "half past"],
    "quarter_past": ["sava", "savva", "सवा", "quarter past"],
    "quarter_to": ["paune", "पौने", "quarter to"],
    # "12 ko aana": a bare number before these is a day of the month
    "day_marks": ["ko", "को"],
    # ================================================================ slots
    "morning": [
        "morning", "forenoon", "first half", "1st half", "before lunch", "before noon", "subah", "savere", "सुबह*",
        "सवेरे", "सवेरा", "मॉर्निंग", "मोर्निंग", "காலை*", "காலைல*", "காலம்பற*", "காலங்காத்தால*", "மார்னிங்*",
        "முற்பகல்*", "kaalai", "நாளைக்காலை*", "நாளைகாலை*", "நாளைக்குக்காலை*",
        "sunrise", "sun rises", "sun comes up", "crack of dawn", "dawn", "vidiyakaalai", "vidiyarkaalai",
        "vidiya kaalai", "விடியற்காலை*", "விடிய காலை*", "suraj nikal*", "सूरज निकल*", "bhor", "भोर*",
    ],
    "afternoon": [
        "afternoon", "after noon", "lunch time", "lunchtime", "lunch hour", "after lunch", "post lunch", "second half",
        "2nd half", "lunch ke baad", "dopahar", "दोपहर*", "दुपहर*", "दोपहरी", "आफ्टरनून", "लंच के बाद",
        "மதிய*", "மத்யம்*", "பகல்*", "பிற்பகல்*", "மத்தியான*", "மத்யான*", "ஆஃப்டர்நூன்*", "லஞ்ச் டைம்*", "mathiyam",
        "lunch break", "lunch ke time", "lunch k baad",
    ],
    "evening": [
        "evening", "shaam", "शाम*", "सायंकाल", "ईवनिंग", "इवनिंग",
        "மாலை*", "சாயங்கால*", "சாயந்தர*", "சாயந்திர*", "சாயங்கலம்*", "சாயுங்கால*", "ஈவினிங்*",
        "ஈவ்னிங்*", "ஈவனிங்*", "maalai", "sanjh", "सांझ*", "நாளைமாலை*",
        "sunset", "after dark", "sun has set", "sun sets", "sun goes down", "sun is down", "gets dark", "is dark",
        "suraj dhal*", "sooraj dhal*", "suraj doob*", "andhera hone*", "andhere ke baad", "andhera ho*", "सूरज ढल*",
        "सूरज डूब*", "अंधेरा हो*", "अँधेरा हो*", "iruttina apram", "iruttinathum", "iruttina*", "iruttuna*",
        "இருட்டின*", "இருட்டுன*", "sun down",
    ],
    "night": ["night", "raat", "रात*", "नाइट", "இரவு*", "ராத்திரி*", "ராத்ரி*", "நைட்*", "iravu", "rathiri", "raathiri"],
    "any_slot": [
        "anytime", "any time", "any slot", "any timing", "whole day", "all day", "full day", "entire day", "daytime",
        "day time", "kabhi bhi", "kabi bhi", "kisi bhi time", "kisi bhi samay", "kisi bhi waqt", "din bhar", "pura din",
        "poora din", "pure din", "din mein", "din me", "subah se shaam", "morning to evening", "morning till evening",
        "कभी भी", "किसी भी समय", "किसी भी वक्त", "किसी भी टाइम", "पूरे दिन", "पूरा दिन", "दिन भर", "दिन में", "सुबह से शाम",
        "எப்ப வேணும்னாலும்", "எப்போ வேணும்னாலும்", "எப்ப வேணாலும்", "எப்போ வேணாலும்", "எப்போது வேண்டுமானாலும்",
        "எப்ப வேண்டுமானாலும்", "எப்பனாலும்", "எந்த நேரமும்", "எந்த நேரத்திலும்", "நாள் முழுக்க", "நாள் முழுவதும்",
        "நாள் பூரா*", "முழு நாளும்", "eppo venalum",
        "whenever", "when ever", "no preference", "you decide", "your choice", "as you like", "up to you", "jab bhi",
        "jab marzi", "जब भी", "जब मर्जी", "जब मर्ज़ी", "எப்ப வேணா", "எப்போ வேணா", "eppo vena", "eppa vena",
        "eppo venumnalum",
    ],
    # of those, the ones that tell how long: "running around full day" asks for nothing
    # Asked only after the booked day: "I got the parcel", "mil gaya".
    "got_it": [
        "got it", "got the parcel", "got my parcel", "got the order", "got my order", "received it", "i received", "received the parcel",
        "received my order", "already received", "received already", "already delivered", "delivered already", "already got", "have received", "has arrived",
        "has come", "have the parcel", "have my parcel", "have my order", "parcel is with me", "order is with me", "is delivered", "they delivered it",
        "have it already", "already have it", "le liya", "le li", "ले लिया", "ले ली", "it came", "parcel came", "it arrived", "parcel arrived", "it was delivered", "got delivered",
        "collected it", "collected the parcel", "collected my parcel", "collected the order", "collected the box", "picked it up", "picked up the parcel",
        "picked up my parcel", "picked up my order", "received the box", "got the box", "received my parcel",
        "mil gaya", "mil gayi", "mil gya", "mil gyi", "aa gaya", "aa gya", "मिल गया", "मिल गई", "मिल गयी", "आ गया", "आ गई",
        "கிடைத்தது", "கிடைச்சது", "கிடைத்துவிட்டது", "கிடைச்சிடுச்சு", "வந்துவிட்டது", "வந்துடுச்சு", "kidaichathu", "kidachathu", "kidaichiduchu",
        "vandhuduchu", "vanthuduchu", "vandhuruchu",
    ],
    # Beside the words above, these change nothing: "maine kal hi le liya tha".
    "beside_came": [
        "on", "at", "in", "two", "2", "three", "3", "few", "hub", "i", "we", "it", "the", "me", "us", "a", "one", "already", "just", "now", "just now", "safely", "has", "have", "hv", "had", "is", "was", "been", "by",
        "to", "from", "and", "that", "this", "mujhe", "humein", "hume", "humko", "mujhko", "maine", "humne", "pehle", "hi", "toh", "to", "tha", "hai", "h", "hain",
        "ne", "ko", "abhi", "मुझे", "हमें", "हमको", "मैंने", "हमने", "पहले", "ही", "तो", "था", "है", "ने", "को", "अभी", "எனக்கு", "எங்களுக்கு", "ஏற்கனவே",
        "இப்போ*", "இப்ப", "enakku", "enaku", "engalukku", "erkanave", "ippo", "ippa",
    ],
    "already": ["already", "pehle hi", "पहले ही", "ஏற்கனவே"],
    "past_times": [
        "last night", "last evening", "last week", "day before yesterday", "days ago", "day ago", "days back", "முந்தாநாள்*", "முந்தா நாள்*", "mundha naal",
        "munthanaal", "mundhanaal",
    ],
    "whole_day": [
        "whole day", "all day", "full day", "entire day", "din bhar", "pura din", "poora din", "pure din", "subah se shaam",
        "morning to evening", "morning till evening", "पूरे दिन", "पूरा दिन", "दिन भर", "सुबह से शाम", "நாள் முழுக்க",
        "நாள் முழுவதும்", "நாள் பூரா*", "முழு நாளும்",
    ],
    # still there to take a parcel: "working from home all day", "office is open full day"
    "there_all_day": [
        "from home", "wfh", "at home", "ghar se kaam*", "ghar se hi kaam*", "घर से काम*", "open", "khula", "khuli", "khulla", "खुला", "खुली",
        "available", "free", "we are there", "i am there", "someone is there", "somebody is there", "koi rahega", "koi rehta hai", "koi hoga",
    ],
    # what fills it, beside `busy`
    "engaged": [
        "running around", "running", "rushing", "outside", "out", "away", "shifting", "moving", "packing", "cleaning", "painting",
        "working", "travelling", "traveling", "driving", "standing", "waiting", "waited", "studying", "tuition", "hospital", "bank",
        "bhag daud", "bhaag daud", "bhagdaud", "bhaagdaud", "bahar", "baahar", "safar", "kaam*", "भागदौड़", "भाग दौड़", "बाहर", "सफर", "सफ़र",
        "velai*", "veliya*", "வெளிய*", "அலைச்சல்*", "pani untundi", "pani lo", "panilo", "bayata*", "kelasa*", "horage", "joli*", "purathu*",
    ],
    # words that contain a day or slot but ask for neither
    "decoys": [
        "last night", "last evening",  # a past one is no wish for a delivery
        "good morning", "good afternoon", "good evening", "good night", "gud morning", "gud evening", "very good morning",
        "शुभ रात्रि", "शुभ संध्या", "गुड मॉर्निंग", "गुड इवनिंग", "गुड ईवनिंग", "காலை வணக்கம்", "மாலை வணக்கம்", "குட் மார்னிங்",
        "aaj kal", "aajkal", "आज कल", "आजकल", "every day", "everyday", "every morning", "every evening", "roz subah",
        "sunday lo", "sunday le", "sunday liya", "sunday bhai", "sunday raha", "sunday rahe", "sunday ke",
        "early as possible", "earliest", "date of", "up to date", "till date", "to date", "due date", "same date", "which date",
        "what date", "kis date", "कब तक", "first time", "all of", "one more", "one day", "ek din", "एक दिन", "ஒரு நாள்",
        # "நாளை" is tomorrow, and also "the day" as an object: "which day should I choose?"
        "எந்த நாளை", "வேறு நாளை", "வேற நாளை", "வேறொரு நாளை", "இன்னொரு நாளை", "ஒரு நாளை", "அந்த நாளை",
    ],
    # ------------------------------------------------------------ clock times
    "hour_words": ["baje", "बजे", "மணி*", "o'clock", "oclock", "o clock", "hrs", "hours", "mani", "manikku", "maniku"],
    "hour_to": ["to", "till", "until", "se", "से", "முதல்", "லிருந்து", "இருந்து", "and", "aur", "और", "or", "ya", "या"],
    "hour_after_pre": ["after", "post", "past", "not before", "from", "beyond"],
    "hour_before_pre": ["before", "by", "till", "until", "upto", "up to", "not after", "within", "latest by", "latest"],
    "hour_at": ["at", "around", "about", "approx", "exactly", "between", "karib", "kareeb", "lagbhag", "करीब", "लगभग",
                "சுமார்"],
    "hour_after_post": ["ke baad", "ke bad", "k baad", "k bad", "baad", "onwards", "onward", "ke upar", "के बाद", "बाद",
                        "से आगे", "அப்புறம்*", "பிறகு*", "மேல*", "பின்*", "க்கு மேல்", "apram", "appuram", "mela"],
    "hour_before_post": ["se pehle", "ke pehle", "pehle", "tak", "tk", "se andar", "से पहले", "के पहले", "पहले", "तक",
                         "முன்*", "குள்ள*", "க்குள்*", "உள்ள*", "வரை*", "varaikum", "munnadi", "kulla"],
    # strictly before a day: "before saturday", "shanivar se pehle". "Till" and "by" include the day.
    "before_day": ["se pehle", "se pahle", "se phle", "ke pehle", "से पहले", "के पहले", "முன்னாடி", "முன்பு", "முன்", "க்கு முன்", "munnadi", "munnaadi"],
    # "the birthday is on Saturday, bring it before that"
    "before_that": ["before that", "before then", "before it", "uske pehle", "us se pehle", "usse pehle", "uss se pehle", "उसके पहले", "उससे पहले", "उस से पहले",
                    "அதுக்கு முன்னாடி*", "அதற்கு முன்*", "அதுக்கு முன்*", "adhukku munnadi*", "athukku munnadi*"],
    "after_that": ["uske baad", "us ke baad", "after that", "उसके बाद", "उस के बाद", "அதுக்கு அப்புறம்*", "அதுக்கப்புறம்*",
                   "அதற்கு பிறகு*", "அதற்குப் பிறகு*", "அதுக்கு மேல*"],
    # occupied: "evening I have class", "office till 5"
    "busy": ["class", "classes", "meeting", "meetings", "exam", "duty", "shift", "office", "work", "college", "school", "busy",
             "tuition", "kaam", "क्लास", "मीटिंग", "ड्यूटी", "ऑफिस", "कॉलेज", "स्कूल", "काम", "व्यस्त", "बिजी", "கிளாஸ்*", "மீட்டிங்*",
             "டியூட்டி*", "ஆபிஸ்*", "ஆஃபிஸ்*", "அலுவலக*", "வேலை*", "காலேஜ்*", "பிஸி*"],
    # of those, the ones that end in the evening: "I work till 9"
    "job": ["work", "works", "working", "job", "office", "duty", "shift", "shop", "kaam", "naukri", "काम", "नौकरी", "ऑफिस", "ड्यूटी", "வேலை*", "ஆபிஸ்*",
            "ஆபீஸ்*", "velai*"],
    # something else is on that day: "kal shaadi hai", "I have an exam tomorrow"
    "events": [
        "tired", "exhausted", "thak gaya*", "thak gayi*", "थक गया*", "थक गई*", "டயர்டா*",
        "wedding", "marriage", "function", "ceremony", "engagement", "funeral", "exam", "exams", "interview", "meeting",
        "meetings", "duty", "appointment", "have class", "have classes", "have a class", "have office", "have work",
        "have college", "have school", "have tuition", "have an event", "going to hospital", "shaadi", "shadi", "shaadi mein jana",
        "shaadi me jana", "shadi mein jana", "shadi me jana", "sagai", "pooja hai", "puja hai", "pooja rakhi", "puja rakhi",
        "class hai", "office hai", "office jana", "office jaana", "kaam hai", "hospital jana", "hospital jaana", "शादी*",
        "शादी में जाना", "सगाई", "फंक्शन*", "परीक्षा*", "एग्जाम*", "इंटरव्यू*", "मीटिंग*", "ड्यूटी*", "पूजा है", "पूजा रखी", "क्लास है",
        "ऑफिस है", "ऑफिस जाना", "काम है", "हॉस्पिटल जाना", "अस्पताल जाना", "கல்யாண*", "திருமண*", "விசேஷ*", "பரீட்சை*",
        "எக்ஸாம்*", "இன்டர்வியூ*", "மீட்டிங்*", "டியூட்டி*", "பூஜை*", "ஆபிஸ் இருக்கு*", "வேலை இருக்கு*", "kalyanam", "visesham",
    ],
    # the day named just before: "saturday I'm away, that day won't work"
    # the day behind the one just named: "we are back on Sunday, the next day is fine"
    "next_day": [
        "next day", "day after that", "following day", "agle din", "uske dusre din", "uske next day", "अगले दिन", "उसके दूसरे दिन", "அடுத்த நாள்*", "மறுநாள்*", "மறு நாள்*",
        "adutha naal", "marunaal", "మరుసటి రోజు*", "తర్వాతి రోజు*", "మర్నాడు*", "marusati roju", "ಮರುದಿನ*", "ಮಾರನೇ ದಿನ*", "ಮಾರನೆಯ ದಿನ*", "marudina", "പിറ്റേ ദിവസ*",
        "പിറ്റേന്ന്*", "അടുത്ത ദിവസ*", "pitte divasam", "pittennu", "दुसऱ्या दिवशी*", "dusrya divshi", "બીજા દિવસ*", "બીજે દિવસ*", "bije divse", "পরের দিন*", "পরদিন*", "porer din",
        "ਅਗਲੇ ਦਿਨ", "ପରଦିନ*", "পিছদিনা*", "اگلے دن",
    ],
    "that_day": ["that day", "that date", "us din", "uss din", "usi din", "us tareekh", "उस दिन", "उसी दिन", "उस तारीख", "அன்னிக்கு*",
                 "அன்னைக்கு*", "அன்று", "அந்த நாள்*", "அந்த தேதி*", "annikku", "annaikku"],
    # "I have been waiting since morning"
    "since": ["se", "से", "லேர்ந்து", "லிருந்து", "இருந்து", "லேந்து"],
    "hour_between_post": ["ke beech", "ke bich", "k beech", "ke andar", "के बीच", "के अंदर", "க்குள்ள*", "இடையில்*",
                          "நடுவுல*"],
    # ============================================================= yes / no
    "am": ["am"],  # Punjabi "ਹਾਂ" is "yes" in front of a sentence and "am" at its end
    "yes": [
        "yes", "ok", "sure", "confirm", "confirmed", "correct", "right", "done", "fine", "perfect", "agreed", "haan",
        "alright", "all right", "all good", "i agree", "we agree", "i accept", "please do", "very good", "great", "excellent", "cool",
        "ji", "jee", "theek", "sahi", "bilkul", "achha", "chalega", "हां", "जी", "ठीक", "सही", "बिल्कुल", "बिलकुल",
        "ओके", "अच्छा", "चलेगा", "यस", "👍", "👌", "✅", "no problem", "no issue", "no issues", "no worries",
        "koi baat nahi", "koi dikkat nahi", "koi problem nahi", "कोई बात नहीं", "कोई दिक्कत नहीं", "book karo",
        "book kardo", "go ahead", "go for it", "book it", "do it", "sounds good", "works for me", "that works",
        "good to go", "ஆமா", "ஆமாங்க*", "ஆமாம்*", "ஆம்", "சரி", "சரிங்க*", "சரிதான்*", "சரிப்பா", "ஓகே", "ஓகேங்க",
        "ஓ கே", "உறுதி*", "பரவாயில்ல*", "aama", "aamaa", "aamam", "sari", "seri", "definitely", "of course",
        "absolutely", "certainly", "pakka", "final", "manjoor", "manzoor", "zaroor", "zarur", "jarur", "jaroor", "डन",
        "मंजूर", "पक्का", "फाइनल", "कन्फर्म", "कंफर्म", "जरूर", "बेशक", "கண்டிப்பா*", "நிச்சயமா*", "தாராளமா*",
        "kandippa", "kandipa", "keep this one", "keep that one", "keep the same", "keep it as it is",
        "keep it that way", "இதுவே போதும்*", "இதே போதும்*",
    ],
    # A yes said outright. "Ok" and "fine" can also mean "just bring it".
    "plain_yes": [
        "yes", "haan", "हां", "ஆமா", "ஆமாங்க*", "ஆமாம்*", "ஆம்", "aama", "aamaa", "aamam", "avunu", "avnu", "avunandi", "అవును", "అవునండి", "అవునండీ",
        "houdu", "haudu", "howdu", "ಹೌದು", "ಹೌದ್ರಿ", "athe", "athae", "uvvu", "അതെ", "അതേ", "ഉവ്വ്", "ഉവ്വ", "ho", "hoy", "हो", "होय", "ha", "haa", "haji",
        "હા", "હાં", "હાજી", "hyan", "hyaan", "হ্যাঁ", "হ্যা", "হাঁ", "hoi", "হয়", "হয়হয়", "han", "ହଁ", "haanji", "hanji", "ਹਾਂ", "ਹਾਂਜੀ", "ہاں",
    ],
    # "I'll give cash", to "Switch to prepaid?"
    "pays_cash": [
        "cash", "cod", "cash on delivery", "nakad", "naqad", "nagad", "naqd", "rokda", "नकद", "नगद", "कैश", "सीओडी", "रोख*", "कॅश*", "கேஷ்*", "ரொக்க*", "రొక్కం*", "నగదు*", "క్యాష్*",
        "ನಗದು*", "ಕ್ಯಾಶ್*", "ക്യാഷ്*", "નગદ*", "રોકડ*", "કેશ*", "নগদ*", "ক্যাশ*", "কেশ*", "ਨਕਦ*", "ਕੈਸ਼*", "ନଗଦ*", "କ୍ୟାସ*", "نقد", "کیش",
    ],
    "and_words": [
        "and", "aur", "और", "மற்றும்", "மேலும்", "mariyu", "మరియు", "ఇంకా", "mattu", "ಮತ್ತು", "aani", "आणि", "અને", "এবং", "আর", "আৰু", "ਅਤੇ", "ਤੇ", "ଏବଂ", "ଆଉ", "اور", "പിന്നെ", "ഒപ്പം",
    ],
    # "do it": a yes only when nothing else is being asked for ("address change kar do" is not one)
    "do_it": [
        "kardo", "kar do", "kar dijiye", "kardena", "kijiye", "karo", "कर दो", "कर दीजिए", "करो", "कीजिए",
        "பண்ணுங்க*", "பண்ணிடுங்க*", "பண்ணிருங்க*", "செய்யுங்க*", "செய்ங்க*", "செய்திடுங்க*", "pannunga", "pannidunga",
        "karen", "karein", "kar lo", "kar lijiye", "kar lena", "kar den", "kar dein", "rakho", "rakh do", "rakhiye",
        "rakhna", "करें", "कर लो", "कर लीजिए", "कर दें", "कर दीजिये", "कीजिये", "कीजिएगा", "रखो", "रख दो", "रखिए",
        "रखना",
    ],
    "do_it_objects": [
        "book", "booking", "confirm", "final", "fix", "schedule", "deliver", "delivery", "same", "wahi", "yahi", "aisa", "aise",
        "ye", "yeh", "isko", "done", "ab", "bilkul", "jaldi", "बुक", "बुकिंग", "कन्फर्म", "कंफर्म", "फाइनल", "फिक्स", "शेड्यूल", "डिलीवर",
        "डिलीवरी", "वही", "यही", "ऐसा", "ऐसे", "ये", "यह", "अब", "புக்", "புக்கிங்*", "கன்பார்ம்*", "கன்ஃபார்ம்*", "ஃபிக்ஸ்*", "பிக்ஸ்*",
        "டெலிவரி", "அப்படியே", "அதையே", "இதையே", "அதே", "இதே", "சீக்கிரம்",
    ],
    # asking for something else: never a plain yes
    "change": [
        "change", "changing", "different", "another", "other", "else", "modify", "edit", "update", "badal*", "badlo", "badalna",
        "dusra", "doosra", "aur koi", "koi aur din", "koi aur time", "koi aur date", "aur kaunsa din", "aur konsa din", "aur kaun sa din",
        "कोई और दिन", "कोई और समय", "कोई और टाइम", "कोई और तारीख", "और कौन सा दिन", "और कौनसा दिन", "चेंज", "बदल*", "दूसरा", "दूसरी", "மாத்த*", "மாற்ற*", "வேற", "வேறு", "மாத்து*", "மாற்று*",
        "mathi", "maathu", "vera",
    ],
    "no": [
        "no", "not", "don't", "can't", "won't", "cancel", "wrong", "galat", "nahi", "mat", "नहीं", "मत", "गलत", "नो",
        "இல்லை*", "வேண்டாம்*", "வேணாம்*", "தவறு*", "தப்பு*", "முடியாது*", "நோ", "illa", "vendam",
        "doesn't", "isn't", "wouldn't", "shouldn't", "unable", "சரியில்ல*", "சரியா இல்ல*", "*ாதீங்க", "*ாதீங்கள்",
        "*ாதீர்கள்", "*ாதிங்க", "*ாதே", "*atheenga", "*athinga",
    ],
    "no_alone": ["na", "naa", "ना", "n", "நா"],  # a softener inside a sentence ("bhej do na")
    "yes_alone": ["ya", "k", "y", "எஸ்"],  # "ya" is "or" and "k" is "ke" inside a sentence; "எஸ்" may be an initial
    # "not now", "let it be": a no to what is proposed, though not yet a return
    "leave_it": [
        "leave it for now", "leave it for today", "leave it then", "let it be", "forget it", "never mind", "not now", "not yet",
        "rehne do", "rehne de", "rehne dijiye", "rahne do", "rahne de", "rahne dijiye", "रहने दो", "रहने दे", "रहने दीजिए", "रहने दें",
        "இருக்கட்டும்*", "irukkattum",
    ],
    # the same as the whole message, and not beside "with security"
    "leave_it_alone": ["leave it", "just leave it", "leave it as it is", "leave it like that", "keep it", "keep it as it is", "as it is", "let it stay", "no change", "no changes"],
    # "no need to change it"
    "no_need": ["no need", "not needed", "don't need", "not necessary", "not required"],
    # Said in a question these ask for confirmation instead of giving it.
    "weak_yes": ["cool", "alright", "all right", "all good", "very good", "great", "excellent", "sure", "confirm", "confirmed", "correct", "right", "done", "fine", "perfect", "theek", "sahi", "achha",
                 "ठीक", "सही", "अच्छा", "சரி*", "உறுதி*"],
    "vocatives": [
        "bhai", "bhaiya", "ji", "yaar", "sir", "madam", "mam", "maam", "didi", "uncle", "aunty", "boss", "dear",
        "भाई", "जी", "यार", "सर", "मैडम", "दीदी", "अंकल", "भैया", "சார்", "மேடம்", "அண்ணா", "அண்ணே", "தம்பி", "அக்கா",
        "ப்பா", "🙏",
        "bro",
    ],
    "questions": ["what", "when", "why", "who", "where", "how", "which", "is it", "is this", "is that", "are you", "will you",
                  "will it", "can i", "did you", "do you", "does it", "has it", "have you", "kya", "kab", "kyun", "kyu",
                  "kaun", "kahan", "kaise", "kitne", "kitna", "kitni", "क्या", "कब", "क्यों", "कौन", "कहां", "कैसे", "कितने", "कितना",
                  "என்ன*", "எப்ப", "எப்போ", "எப்போது", "ஏன்", "யார்*", "எங்க*", "எப்படி", "எவ்வளவு", "eppo", "enna", "yen"],
    # ------------------------------------------- agreeable or neutral wording that contains a "no"
    "neutral": [
        "no problem", "no problems", "no prob", "no probs", "no issue", "no issues", "no worries", "no tension",
        "no doubt", "not a problem", "not an issue", "why not", "why don't you", "why don't we", "can't you",
        "won't you", "won't miss it", "will not miss it", "won't miss him", "won't miss this time", "don't mind", "don't worry", "don't forget", "don't be late", "don't delay", "don't miss",
        "don't hesitate", "don't know", "or not", "if not", "not sure", "no need", "not only", "not before",
        "not after", "no longer waiting", "ya nahi", "ya na", "kya nahi", "koi baat nahi", "koi bat nahi",
        "koi problem nahi", "koi dikkat nahi", "koi issue nahi", "koi tension nahi", "koi pareshani nahi",
        "dikkat nahi", "problem nahi", "tension nahi", "mat bhoolna", "mat bhulna", "bhoolna mat", "bhulna mat",
        "bhool mat", "bhul mat", "bhuliyega mat", "der mat", "late mat", "tension mat", "chinta mat", "कोई बात नहीं",
        "कोई दिक्कत नहीं", "कोई परेशानी नहीं", "कोई समस्या नहीं", "कोई प्रॉब्लम नहीं", "कोई टेंशन नहीं",
        "दिक्कत नहीं", "भूलना मत", "मत भूलना", "मत भूलिएगा", "भूलिएगा मत", "देर मत", "लेट मत", "चिंता मत", "या नहीं",
        "பரவாயில்ல*", "பரவால்ல*", "பரவாயில்லை*", "பரவாயில்லை", "பிரச்சனை இல்ல*", "பிரச்சினை இல்ல*", "பிரச்சன இல்ல*",
        "பிராப்ளம் இல்ல*", "மறக்காதீங்க*", "மறக்காம*", "மறந்துடாதீங்க*", "லேட் பண்ணாதீங்க*", "லேட்டா வராதீங்க*",
        "paravalla", "paravailla", "paravayilla", "problem illa", "prachanai illa", "marakkaama", "rokna mat",
        "roko mat", "rokiye mat", "mat rokna", "mat rokiye", "रोकना मत", "रोको मत", "मत रोकना", "मत रोको",
        "நிறுத்தாதீங்க*", "kyun nahi", "kyu nahi", "kyon nahi", "kyun nai", "क्यों नहीं", "क्यूं नहीं",
        "ஏன் வேண்டாம்", "ஏன் கூடாது*",
        "koi kaam nahi", "koi kaam nahin", "कोई काम नहीं",
    ],
    # ================================================= what rules a day or slot out
    # after the day, in verb-final languages: "kal nahi", "நாளை வேண்டாம்"
    "not_after": [
        "nahi", "mat", "na", "नहीं", "मत", "ना", "न", "இல்லை*", "வேண்டாம்*", "வேணாம்*", "மாட்டேன்*", "மாட்டோம்*",
        "மாட்டாங்க*", "மாட்டார்*", "மாட்டாரு*", "மாட்டேங்*", "முடியாது*", "முடியாத*", "இயலாது*", "கூடாது*", "*ாதீங்க",
        "*ாதீங்கள்", "*ாதீர்கள்", "*ாதிங்க", "*ாதே", "*ாம", "illa", "vendam", "maaten", "matten", "maatten",
        "mudiyathu", "mudiyadhu", "varathinga", "varaadheenga", "varadhinga", "busy", "bahar hoon", "bahar rahunga",
        "bahar rahungi", "bahar rahenge", "bahar hain", "bahar hai", "bahar ja", "bahar jaunga", "bahar jana",
        "bahar honge", "sheher se bahar", "shehar se bahar", "out of station", "chhod ke", "chhod kar", "chhodkar",
        "chod ke", "chodkar", "ke alawa", "ke siva", "ki jagah", "ke badle", "ke bajaye", "ke bajay", "बिजी",
        "व्यस्त", "बाहर हूं", "बाहर रहूंगा", "बाहर रहूंगी", "बाहर रहेंगे", "बाहर हैं", "बाहर जा", "छोड़कर", "छोड़ के",
        "छोड़ कर", "के अलावा", "की जगह", "के बदले", "के बजाय", "வெளியூர்*", "வெளியே போ*", "வெளில போ*", "வெளிய போ*",
        "பிஸி*", "தவிர*", "பதிலா*", "*atheenga", "*athinga", "ke siwa", "ke sivay", "ke siway", "के सिवा", "के सिवाय",
        "gaon ja*", "gaanv ja*", "गांव जा*", "गाँव जा*", "ஊருக்கு போ*", "ஊருக்குப் போ*", "ஊருக்கு போறேன்",
    ],
    # English: before or after the day ("won't be home tomorrow", "tomorrow is not possible")
    "not_before": [
        "not", "don't", "won't", "can't", "never", "isn't", "doesn't", "shouldn't", "no one", "nobody", "none of us",
        "unavailable", "impossible", "busy", "travelling", "traveling", "out of town", "out of station", "out of city",
        "outstation", "away", "i'm out", "am out", "be out", "going out", "instead of", "rather than", "except", "other than",
        "apart from", "aside from", "excluding",
        "neither", "avoid", "skip", "nobody will",
        "i'm out of station", "am out of station", "i'm out of town", "am out of town", "i'm out of city",
        "am out of city", "be out of station", "be out of town", "going out of station", "going out of town",
    ],
    "not_past": [
        "didn't", "wasn't", "weren't", "haven't", "hasn't", "hadn't", "couldn't", "had not", "never came",
        "never called", "nobody came", "no one came", "வரல*", "வரலை*", "வரவில்லை*", "எடுக்கல*", "எடுக்க முடியல*",
        "முடியல*", "முடியவில்லை*", "கிடைக்கல*", "கிடைக்கவில்லை*", "varala", "varalai", "edukkala", "nahi aaya",
        "nahi aaye", "nahi aayi", "nahi mila", "nahi pahuncha", "nahi pahucha", "नहीं आया", "नहीं आए", "नहीं आये",
        "नहीं आई", "नहीं मिला", "नहीं मिली", "नहीं पहुंचा",
    ],
    # asking for (or agreeing to) that day: ends the search for a "not"
    "ask": [
        "come", "coming", "deliver", "delivered", "redeliver", "send", "bring", "drop", "visit", "try", "schedule", "book",
        "reschedule", "resend", "keep", "works", "work", "suits", "fine", "good", "ok", "best", "better", "perfect", "possible",
        "available", "free", "convenient", "prefer", "preferable", "great", "confirm", "yes", "receive", "collect", "take",
        "aana", "aao", "aaiye", "aa", "aaja", "aajana", "aajaiye", "jao", "jana", "jaiye", "bhejo", "bhej", "bhejna",
        "bhejiye", "bhejdo", "bhejdena", "bhijwa*", "de", "do", "dena", "dedo", "dedena", "dijiye", "karo", "kar", "karna",
        "kardo", "kardena", "karwa*", "kijiye", "lana", "laana", "lao", "laao", "laiye", "le", "lena", "chalega", "chalegi", "theek",
        "sahi", "achha", "rahunga", "rahungi", "rahenge", "rahuga", "rhunga", "milunga", "milungi", "milenge", "hoga", "hogi",
        "hounga", "sakte", "sakta", "sakti", "chahiye", "hoon", "payega", "paega", "paunga", "paungi", "possible",
        "आना", "आओ", "आइए", "आ", "आजा", "आजाओ", "जाओ", "जाना", "जाइए", "भेज", "भेजो", "भेजना", "भेजिए", "भिजवा*", "दे", "दो",
        "देना", "दीजिए", "करो", "कर", "करना", "कीजिए", "करवा*", "लाना", "लाओ", "लाइए", "ले", "लेना", "चलेगा", "चलेगी", "ठीक",
        "सही", "अच्छा", "रहूंगा", "रहूंगी", "रहेंगे", "मिलूंगा", "मिलूंगी", "मिलेंगे", "होगा", "होगी", "सकते", "सकता", "सकती",
        "चाहिए", "हूं", "पाएगा", "पाऊंगा", "पाऊंगी", "संभव",
        "வாங்க*", "வா", "வர", "வரலாம்*", "வரவும்", "வாருங்கள்", "வந்துடுங்க*", "வந்து", "அனுப்பு*", "அனுப்ப", "அனுப்பவும்",
        "அனுப்பலாம்*", "அனுப்பி*", "கொண்டு", "கொண்டுவாங்க*", "கொடுங்க*", "குடுங்க*", "கொடுக்கலாம்*", "தாங்க", "தரவும்",
        "பண்ணுங்க*", "செய்யுங்க*", "செய்யவும்", "போதும்*", "சரி*", "ஓகே*", "இருப்பேன்*", "இருப்போம்*", "இருப்பாங்க*",
        "முடியும்*", "வசதி*", "நல்லது", "வேணும்*", "வேண்டும்*", "டெலிவரி", "vaanga", "vanga", "varalam", "anuppunga",
        "anupunga", "anuppu", "kudunga", "kodunga", "pannunga", "irupen", "iruppen", "mudiyum", "sari", "seri", "venum",
    ],
    # what "right now" must go with to be a day: "abhi bhej do", not "no cash right now"
    "deliver_verbs": [
        "come", "coming", "deliver", "delivery", "redeliver", "send", "bring", "drop", "resend", "aana", "aao", "aaiye", "aaja", "aajao",
        "aajana", "bhejo", "bhej", "bhejna", "bhejiye", "bhejdo", "bhejdena", "bhijwa*", "lana", "laana", "lao", "laao", "laiye", "आना", "आओ",
        "आइए", "आजा", "आजाओ", "भेज", "भेजो", "भेजना", "भेजिए", "भिजवा*", "लाना", "लाओ", "लाइए", "डिलीवर", "डिलीवरी", "வாங்க*",
        "வரவும்", "வரலாம்*", "அனுப்பு*", "அனுப்ப", "அனுப்பி*", "அனுப்பவும்", "கொண்டு*", "டெலிவரி*", "vaanga", "vanga", "anuppunga",
        "anupunga", "anuppu",
    ],
    # small words an English negator can cross on the way to its verb
    "aux": [
        "be", "able", "to", "going", "gonna", "want", "need", "like", "you", "him", "them", "they", "he", "she", "the", "me",
        "it", "us", "please", "i", "we", "let", "ever", "even", "have", "get", "a", "any", "anyone", "someone", "your", "boy",
        "guy", "rider", "courier", "agent", "person", "again", "really", "parcel", "order", "package", "is", "am", "are",
        "at", "home", "will", "would", "can", "could", "this", "my", "there", "here", "think", "believe", "feel",
    ],
    # what may stand right before a verb the negator still governs ("not able TO come")
    "link": [
        "to", "and", "or", "you", "him", "them", "they", "he", "she", "i", "we", "anyone", "someone", "boy", "guy", "rider",
        "courier", "agent", "person", "be", "ever", "even", "will", "would", "can", "could", "going", "gonna", "really", "is",
        "are", "am", "please don't", "able", "not", "again",
    ],
    # English verbs that take the day after them: "come monday", "send it tomorrow"
    "ask_first": [
        "come", "coming", "deliver", "redeliver", "send", "bring", "drop", "visit", "try", "schedule", "book", "reschedule",
        "resend", "receive", "collect", "take", "keep",
    ],
    # "kal courier aaya tha" is about yesterday
    "past": [
        "tha", "thi", "the the", "aaya", "aya", "aayi", "gaya", "gayi", "kiya", "hua", "hui", "uthaya", "था", "थी", "थे", "आया",
        "आयी", "आई", "गया", "गई", "गयी", "किया", "हुआ", "हुई", "उठाया", "was", "were", "came", "called", "went", "waited",
        "tried", "received", "வந்தார்*", "வந்தாரு*", "வந்தாங்க*", "வந்தது*", "வந்துச்சு*", "இருந்தேன்*", "இருந்தோம்*",
        "பண்ணேன்*", "போனேன்*", "irunthen", "vanthanga",
    ],
    # "monday bola tha": the day I named, not a day in the past
    "said": ["said", "told", "meant", "mean", "wrote", "typed", "asked for", "bola", "boli", "bole", "kaha", "likha", "likhna", "matlab",
             "बोला", "बोली", "कहा", "लिखा", "लिखना", "मतलब", "சொன்னேன்*", "சொன்ன*", "சொல்லி*", "sonnen"],
    "but": [
        "but", "so", "because", "since", "then", "otherwise", "else", "though", "if", "just", "only if", "unless", "lekin",
        "magar", "isliye", "kyunki", "kyuki", "kyonki", "to", "toh", "warna", "varna", "agar", "jab", "phir", "fir", "tab",
        "balki", "nahi to", "nahi toh", "लेकिन", "मगर", "इसलिए", "क्योंकि", "तो", "वरना", "अगर", "जब", "फिर", "तब", "बल्कि",
        "नहीं तो", "ஆனால்", "ஆனா", "அதனால*", "ஏன்னா", "இல்லன்னா", "இல்லனா", "இல்லைன்னா", "இல்லைனா", "அப்போ", "அப்ப", "illana",
    ],
    # links two days: "kal aur parso", "tomorrow or monday"
    "either": ["or", "ya", "या", "அல்லது", "illana", "இல்லன்னா", "leda", "ledha", "లేదా", "లేక", "athava", "athva", "ಅಥವಾ", "allenkil", "അല്ലെങ്കിൽ", "kinva", "किंवा", "અથવા",
               "kimba", "কিংবা", "অথবা", "ਜਾਂ", "କିମ୍ବା", "یا"],
    "join": ["and", "nor", "or", "aur", "और", "ya", "या", "மற்றும்", "அல்லது", "இல்ல"],
    # small words between a day and its verb
    "filler": [
        "ko", "ke", "ki", "ka", "k", "me", "mein", "wala", "wali", "wale", "hi", "bhi", "sirf", "bas", "को", "के",
        "का", "की", "में", "वाला", "वाली", "वाले", "ही", "भी", "सिर्फ", "बस", "in", "the", "on", "at", "by", "around",
        "about", "for", "please", "itself", "only", "is", "will", "be", "this", "coming", "aane", "தான்*", "ல", "la",
        "tak", "तक", "karib", "करीब", "se", "से", "itself", "hai", "है", "time", "slot", "टाइम", "समय", "நேரம்*",
        "நேரத்துல*", "கிழமை*", "kizhamai", "அன்னைக்கு*", "itself", "between", "ke beech", "ji", "yaar", "sir",
        "madam", "bhai", "भाई", "जी", "🙏",
    ],
    "home": ["home", "ghar", "घर", "घरे", "வீட்ல", "வீட்டில்", "வீட்டுல", "veetla"],
    # what a customer tells about themselves, answered with a kind sentence (questions.feeling)
    "unwell": [
        "in hospital", "in the hospital", "in a hospital", "in ~ hospital", "at the hospital", "to hospital", "to the hospital", "hospitalised",
        "hospitalized", "got admitted", "was admitted", "is admitted", "admitted in", "admitted to", "am sick", "is sick", "was sick", "are sick",
        "fell sick", "very sick", "am ill", "is ill", "was ill", "fell ill", "unwell", "not feeling well", "am not well", "is not well", "isn't well",
        "was not well", "wasn't well", "not keeping well", "fever", "accident", "surgery", "had an operation", "health issue*", "health problem*",
        "health is not", "health not good", "dengue", "typhoid", "malaria", "icu", "heart attack", "bed rest", "fracture*",
        "hospital me", "hospital mein", "hospital mai", "bimar", "beemar", "bimaar", "beemaar", "bukhar", "bukhaar", "tabiyat*", "tabiat*", "tabyat*",
        "operation hua", "operation hai", "admit hai", "admit hain", "admit tha", "admit thi", "admit hu*", "admit kiya*",
        "अस्पताल में*", "हॉस्पिटल में*", "हस्पताल में*", "बीमार*", "बुखार*", "बुख़ार*", "तबीयत*", "तबियत*", "एक्सीडेंट*", "दुर्घटना*", "ऑपरेशन*", "एडमिट*",
        "மருத்துவமனையில்*", "ஆஸ்பத்திரியில்*", "ஆஸ்பத்திரில*", "ஹாஸ்பிட்டல்ல*", "ஹாஸ்பிடல்ல*", "ஹாஸ்பிட்டலில்*", "ஹாஸ்பிடலில்*", "உடம்பு சரியில்ல*",
        "உடம்பு சரி இல்ல*", "உடல்நிலை*", "காய்ச்சல்*", "ஜுரம்*", "விபத்து*", "அறுவை சிகிச்சை*", "ஆபரேஷன்*", "ஆக்சிடென்ட்*",
        "hospital la", "hospitalla", "udambu sari illa*", "udambu seri illa*", "udambu mudiyala", "kaichal*", "kaaichal*",
    ],
    "loss": [
        "passed away", "death in", "demise", "funeral", "last rites", "cremation", "bereavement",
        *(f"{who} {what}" for who in ("father", "mother", "brother", "sister", "grandfather", "grandmother", "uncle", "aunt", "aunty", "husband",
          "wife", "son", "daughter", "dad", "mom", "papa", "mummy", "friend", "relative") for what in ("died", "has died", "expired", "has expired", "is no more")),
        *(f"lost my {who}" for who in ("father", "mother", "brother", "sister", "grandfather", "grandmother", "husband", "wife", "son", "daughter", "dad", "mom")),
        *(f"{who} {what}" for who in ("papa", "pitaji", "father", "mummy", "mata ji", "mataji", "dada", "dadaji", "dadi", "nana", "nani", "chacha", "bhai", "uncle")
          for what in ("guzar ga*", "gujar ga*", "guzar gay*", "chal base", "chal basi", "nahi rahe", "nahi rahi")),
        "dehant*", "dehaant*", "maut ho*", "death ho*", "death hui", "antim sanskar*",
        "देहांत*", "देहान्त*", "निधन*", "मौत*", "मृत्यु*", "अंतिम संस्कार*", "चल बसे", "चल बसी",
        "இறந்து*", "இறந்த*", "காலமா*", "இறுதி சடங்கு*", "இறுதிச் சடங்கு*", "மரணம்*", "irandhu*", "iranthu*", "death aagi*", "death aayi*",
    ],
    "special": [
        "gift", "gifts", "gifting", "a surprise", "for ~ wedding", "for ~ marriage", "for ~ birthday", "for ~ anniversary", "for ~ engagement", "for ~ function",
        "for ~ exam", "for ~ festival", "for diwali", "for christmas", "for eid", "for pongal", "for onam", "for rakhi", "for new year", "before ~ wedding",
        "wedding is", "wedding on", "birthday is", "birthday on", "medicine", "medicines", "very important", "really important", "is important", "need it badly",
        "need it urgently", "shaadi ke liye", "shadi ke liye", "shaadi ka", "shadi ka", "birthday ke liye", "tohfa*", "dawai*", "bahut zaroori*",
        "bahut jaruri*", "bahut important*", "शादी के लिए", "शादी का*", "जन्मदिन के लिए", "जन्मदिन का*", "तोहफ़*", "तोहफ*", "उपहार*", "गिफ्ट*", "गिफ़्ट*", "दवाई*",
        "दवाइ*", "दवा है", "बहुत ज़रूरी*", "बहुत जरूरी*", "பரிசு*", "கிஃப்ட்*", "கிப்ட்*", "கல்யாணத்துக்கு வேணும்*", "கல்யாணத்துக்கு வேண்டும்*", "பிறந்தநாளுக்கு*",
        "பிறந்த நாளுக்கு*", "மருந்து*", "மாத்திரை*", "ரொம்ப முக்கிய*", "ரொம்ப அவசிய*", "மிகவும் முக்கிய*", "parisu*", "piranthanaalukku*", "marundhu*",
        "romba mukkiyam*", "romba important*",
    ],
    # beside a guard or a neighbour: they may not let the delivery in
    "guard_unsure": [
        "is new", "new there", "doesn't know me", "does not know me", "don't know me", "do not know me", "not know my name", "doesn't know my name",
        "not allow*", "didn't allow*", "not allowed*", "won't allow*", "doesn't allow*", "don't allow*", "not letting*", "won't let*", "doesn't let*", "naya hai", "naye hain", "nahi pata", "pata nahi",
        "nahi jaanta*", "nahi janta*", "nahi pehchan*", "pehchanta nahi*", "andar nahi aane*", "नया है", "नए हैं", "नहीं पता", "नहीं जानता*", "नहीं जानते*",
        "नहीं पहचान*", "अंदर नहीं आने*", "புதியவர்*", "புதுசு*", "புதுசா*", "தெரியாது*", "உள்ளே விட*", "pudhusu*", "puthusu*", "theriyathu*", "theriyadhu*",
        "ulla vida*",
    ],
    # "I won't be home tomorrow, give it to my father / the watchman"
    "receivers": [
        "my friend", "a friend", "friend will", "mera dost", "mere dost", "dost ko", "मेरा दोस्त", "मेरे दोस्त", "நண்பன்*", "நண்பர்*", "ஃப்ரெண்ட்*", "பிரண்ட்*",
        "father", "dad", "mother", "mom", "mum", "my brother", "my sister", "wife", "husband", "son", "daughter", "parents", "family",
        "neighbour*", "neighbor*", "security", "watchman", "guard", "reception", "roommate", "flatmate", "someone else",
        "somebody else", "papa", "mummy", "mera bhai", "mere bhai", "meri behen", "biwi", "patni", "pati", "beta", "bete", "beti",
        "padosi", "pados", "padose", "koi aur", "koi na koi", "कोई न कोई", "कोई ना कोई", "யாராவது", "gharwal*", "पापा", "मम्मी", "मां", "मेरा भाई", "मेरे भाई", "मेरी बहन",
        "पत्नी", "बीवी", "पति", "बेटा", "बेटे", "बेटी", "पड़ोस*", "गार्ड", "सिक्योरिटी", "चौकीदार", "कोई और", "घरवाल*", "அப்பா*", "அம்மா*",
        "என் அண்ணன்*", "என் தம்பி*", "என் அக்கா*", "என் தங்கை*", "மனைவி*", "பொண்டாட்டி*", "கணவர்*", "வீட்டுக்கார*", "மகன்*", "மகள்*",
        "பையன்*", "பக்கத்து வீட்*", "செக்யூரிட்டி*", "வாட்ச்மேன்*", "காவலாளி*", "வேற யாராவது*",
    ],
    "receives": [
        "home", "there", "take", "receive", "collect", "available", "give", "hand", "handover", "accept", "ghar", "rahega", "rahegi",
        "rahenge", "hoga", "hogi", "honge", "lega", "legi", "lenge", "lengi", "hongi", "rahengi", "लेंगी", "होंगी", "रहेंगी", "dena", "dedena", "dedo", "do", "घर", "घरे", "रहेगा", "रहेगी",
        "रहेंगे", "होगा", "होगी", "होंगे", "लेगा", "लेगी", "लेंगे", "देना", "दो", "दीजिए", "இருப்பாங்க*", "இருப்பார்*", "இருப்பான்*",
        "இருப்பாரு*", "இருக்காங்க*", "வாங்கிப்பாங்க*", "வாங்கிக்குவாங்க*", "வாங்கிப்பார்*", "குடுத்துடுங்க*", "கொடுத்துடுங்க*",
        "குடுங்க*", "கொடுங்க*", "வீட்ல", "வீட்டில்", "வீட்டுல", "irupanga", "kudunga", "veetla",
        "takes", "collects", "receives", "வாங்கிப்பான்*", "வாங்கிக்குவான்*", "வாங்கிப்பா*", "வாங்கிக்குவா*",
    ],
    # small words that only soften a request ("kal aana na"); at the start or alone they are a "no"
    "softeners": ["na", "ना", "न"],
    # small words that link a day to its verb ("kal to nahi"), not a "but"
    "particles": ["to", "toh", "तो"],
    # "4th floor", "5th cross road": ordinals that are part of an address
    "ordinal_places": [
        "floor", "main", "cross", "street", "road", "block", "phase", "sector", "lane", "avenue", "stage", "house", "flat", "building",
        "tower", "gate", "half", "attempt", "time", "class", "std", "a", "mile", "ring",
    ],
    # verbs that may follow a negator the customer typed first: "mat aana kal"
    "be": ["hai", "hoon", "hain", "ho", "hoga", "है", "हूं", "हैं", "हो", "होगा", "இருக்க*"],
    # "don't send again", "no calls from now on"
    "again": [
        "again", "anymore", "any more", "anything", "ever", "hereafter", "from now on", "now onwards", "in future", "ab", "aur", "dobara",
        "phir", "phir se", "kabhi", "kabhi bhi", "aage se", "aainda", "ainda", "bas", "अब", "और", "दोबारा", "फिर", "फिर से", "कभी",
        "आगे से", "आइंदा", "बस", "இனி*", "இனிமே*", "இனிமேல்*", "மறுபடி*", "திரும்ப", "inimel", "inimey", "inime", "thirumba",
        "mujhe", "mujhko", "humein", "मुझे", "मुझको", "हमें", "எனக்கு", "எங்களுக்கு", "enakku",
    ],
    # ================================================================= STOP
    "stop_always": [
        "opt me out", "opt us out", "never ever text", "never ever message", "never ever contact",
        "withdraw my consent to contact", "withdraw consent to contact", "revoke my consent to receive messages",
        "withdraw my consent to receive messages", "revoke my consent to contact", "remove me from your list",
        "संपर्क नहीं करना", "संपर्क ना करें", "दोबारा संपर्क मत", "தொடர்பு கொள்ள வேண்டாம்", "தொடர்பு கொள்ளாதீர்கள்",
        "unsubscribe", "un subscribe", "opt out", "optout", "opting out", "opted out", "dnd", "take me off", "take us off",
        "remove me", "remove my number", "remove my no", "remove my name", "delete my number", "stopall", "stop all",
        "don't message", "never message", "don't text", "never text", "don't contact", "never contact", "don't whatsapp",
        "don't sms", "don't spam", "don't ping", "stop messaging", "stop messages", "stop message", "stop texting",
        "stop contacting", "stop bothering", "stop disturbing", "stop spamming", "stop pinging", "stop notifications",
        "no more messages", "no more message", "no more texts", "no more sms", "no messages please", "no message please",
        "enough with ~ messages", "enough of ~ messages", "enough with ~ texts", "enough of ~ texts", "mat likh* mujhe", "mujhe mat likh*",
        "mujhe ~ mat likh*", "dobara mat likh*",
        "cancel messages", "cancel notifications", "block me", "blacklist me", "don't call or message", "don't call or text",
        "don't call and message", "don't call me or message", "don't call me or text", "don't call or whatsapp",
        "pareshan karna band", "परेशान करना बंद", "அன்சப்ஸ்கிரைப்*", "अनसब्सक्राइब", "remove ~ my number", "delete ~ my number",
        "take my number off", "number ~ hata*", "number ~ delete kar*", "number ~ remove kar*", "number ~ nikal*",
        "list se ~ hata*", "list se ~ nikal*", "नंबर ~ हटा*", "नंबर ~ डिलीट*", "नंबर ~ निकाल*", "लिस्ट से ~ हटा*",
        "लिस्ट से ~ निकाल*", "நம்பர* ~ எடுத்து*", "நம்பர* ~ நீக்கு*", "நம்பர* ~ நீக்கி*", "எண்ணை ~ நீக்க*", "லிஸ்ட்* ~ எடுத்து*",
        "லிஸ்ட்* ~ நீக்க*", "will block you", "i'll block", "will block this", "have to block", "block kar du*", "block kar de*",
        "block karna padega", "ब्लॉक कर दू*", "ब्लॉक कर दें*", "ब्लॉक करना पड़ेगा", "பிளாக் பண்ணி*", "ப்ளாக் பண்ணி*",
        "பிளாக் பண்ணு*", "ப்ளாக் பண்ணு*", "block panni*", "report ~ spam", "don't txt", "never txt", "don't msg",
        "opt me out", "opt us out", "opting me out", "withdraw ~ consent", "withdraw ~ permission", "revoke ~ consent",
        "revoke ~ permission", "don't consent", "not consent", "no longer consent", "don't want to hear from", "not want to hear from",
        "lose my number", "lose this number", "forget my number", "forget this number", "erase my number", "cease ~ communicat*",
        "cease ~ contact*", "cease ~ messag*", "refrain from messaging", "refrain from contacting", "refrain from texting",
        "refrain from sending", "desist from messaging", "desist from contacting", "desist from texting", "get me off", "get us off",
        "take me out of", "take us out of", "don't reach out", "never reach out", "stop reaching out", "don't write to me",
        "never write to me", "stop writing to me", "no further messages", "no further message", "no further contact", "no further texts",
        "no further communicat*", "no more contact", "no more communicat*", "quit contacting",
        *(f"{ever} {verb}" for ever in ("never ever", "don't ever", "never call or", "never call me or")
          for verb in ("message", "text", "contact", "whatsapp", "sms", "msg", "txt", "write")),
        *(f"{word} {no} {do}" for word in ("contact", "sampark") for no in ("mat", "na", "nahi")
          for do in ("karo", "karna", "kijiye", "karein", "kariye", "karen")),
        *(f"{word} {no} {do}" for word in ("संपर्क", "सम्पर्क", "कॉन्टैक्ट", "कांटेक्ट") for no in ("मत", "न", "ना", "नहीं")
          for do in ("करो", "करना", "कीजिए", "कीजिये", "करें", "करिए")),
        "தொடர்பு கொள்ள வேண்டாம்*", "தொடர்பு கொள்ளவேண்டாம்*", "தொடர்பு கொள்ளாதீ*", "தொடர்பு கொள்ளாதி*", "தொடர்பு கொள்ளாதே",
        "contact panna vendam", "contact panna venam", "contact pannatheenga", "contact pannathinga", "contact pannadheenga",
        "thodarbu kolla vendam", "thodarbu kollatheenga", "thodarbu kollathinga",
        # the other languages in Roman letters
        "contact cheyyakandi", "contact cheyakandi", "contact cheyyoddu", "contact cheyoddu", "contact cheyyavaddu", "sampradinchakandi",
        "sampradinchavaddu", "contact madbedi", "contact maadbedi", "contact madabedi", "contact cheyyaruthu", "contact cheyyanda",
        "contact cheyyenda", "bandhappedaruthu", "contact karu naka", "sampark karu naka", "sampark sadhu naka", "contact korben na",
        "jogajog korben na", "contact karsho nahi", "contact karta nahi",
    ],
    # said calmly, an opt-out; inside a complaint ("useless people, leave me alone")
    # it closes the chat, as in the client's labelled conversations
    "leave_alone": [
        "don't disturb", "leave me alone", "leave us alone", "don't bother me", "disturb mat", "disturb na karo",
        "disturb na kijiye", "pareshan mat", "pareshan na karo", "tang mat", "tang na karo", "परेशान मत", "परेशान न",
        "परेशान ना", "तंग मत", "तंग न", "डिस्टर्ब मत", "डिस्टर्ब न", "डिस्टर्ब ना", "தொந்தரவு செய்யாதீ*",
        "தொந்தரவு பண்ணாதீ*", "தொந்தரவு பண்ணாதிங்க*", "தொந்தரவு வேண்டாம்*", "தொந்தரவு செய்ய வேண்டாம்*",
        "தொந்தரவு கொடுக்காதீ*", "தொல்லை பண்ணாதீ*", "தொல்லை கொடுக்காதீ*", "தொல்லை பண்ணாதிங்க*", "டிஸ்டர்ப் பண்ணாதீ*",
        "டிஸ்டர்ப் பண்ணாதிங்க*",
    ],
    "stop_word": ["stop", "stopp", "स्टॉप", "स्टाप", "स्टोप", "ஸ்டாப்", "ஸ்டொப்"],
    # "stop" that is a place, an idiom or a delivery instruction
    "stop_decoys": [
        "don't opt me out", "don't opt us out", "don't unsubscribe", "don't want to opt out",
        "don't remove me", "don't withdraw my consent", "don't revoke my consent",
        "bus stop", "metro stop", "tempo stop", "auto stop", "petrol stop", "school stop", "last stop", "next stop", "first stop",
        "tram stop", "train stop", "rickshaw stop", "stop by", "stop at", "stop over", "stop near", "stop outside", "stop in front",
        "don't stop", "never stop", "non stop", "nonstop", "can't stop", "won't stop", "without stop", "stop wasting",
        "stop joking", "stop kidding", "stop lying", "stop fooling", "stop making", "stop playing", "stop cheating",
        "stop delaying", "stop blaming", "stop ke paas", "stop ke pas", "stop k paas", "stop ke saamne", "stop ke samne",
        "stop ke bagal", "stop ke peeche", "stop ki taraf", "stop se", "stop par", "stop pe", "near stop", "near the stop",
        "at the stop", "the stop is", "बस स्टॉप", "बस स्टाप", "मेट्रो स्टॉप", "ऑटो स्टॉप", "स्कूल स्टॉप", "स्टॉप के पास", "स्टॉप के सामने",
        "स्टॉप के बगल", "स्टॉप के पीछे", "स्टॉप पर", "स्टॉप से", "பஸ் ஸ்டாப்", "மெட்ரோ ஸ்டாப்", "ஆட்டோ ஸ்டாப்", "பேருந்து ஸ்டாப்",
        # "my phone was on dnd" explains a missed call
        "dnd on", "dnd mode", "dnd pe", "dnd par", "dnd tha", "dnd laga", "dnd was", "dnd active", "dnd hai", "phone dnd",
        "mobile dnd", "phone ~ on dnd", "was on dnd", "is on dnd", "don't disturb mode", "don't disturb on", "in dnd",
        "on don't disturb",
        "லாஸ்ட் ஸ்டாப்", "ஸ்டாப் அருகில்*", "ஸ்டாப் பக்கத்து*", "ஸ்டாப் பக்கம்*", "ஸ்டாப் கிட்ட*", "ஸ்டாப் எதிர*",
        "band tha", "band thi", "band the", "band hai", "band hain", "band rehta", "band rehti", "band rahta",
        "band ho gaya", "band ho gayi", "band hua", "band pada", "band ho chuka", "बंद था", "बंद थी", "बंद थे",
        "बंद है", "बंद हैं", "बंद रहता", "बंद रहती", "बंद हो गया", "बंद हो गई", "बंद हुआ", "बंद पड़ा",
        "நிறுத்தாதீ*", "நிறுத்தாதிங்க*", "நிறுத்த வேண்டாம்*",  # "don't stop"
        # "why did you never message me before": a complaint about too few, not too many
        *(f"{who} never {verb}" for who in ("why ~", "did you", "they", "you people", "you guys", "nobody", "courier", "driver")
          for verb in ("message", "text", "contact", "whatsapp", "sms")),
        *(f"consent {to} ~ {what}" for to in ("to", "for") for what in ("return*", "refund*", "deliver*", "change*", "address")),
    ],
    # "stop it" as a bare command, whatever the object
    "stop_command": [
        "band karo", "band kar do", "band kardo", "band kijiye", "band kar dijiye", "band karna", "band kar dena",
        "band kardena", "band karwa do", "bas karo", "bas kar", "bas kijiye", "बस करो", "बस कीजिए", "बंद करो", "बंद कीजिए", "बंद कर दो", "बंद कर दीजिए", "बंद करना", "बंद कर देना",
        "बंद करवा दो", "நிறுத்து", "நிறுத்துங்க*", "நிறுத்தவும்", "நிறுத்திடுங்க*", "நிறுத்தி விடு*", "நிறுத்தி விட*",
        "நிறுத்திருங்க*", "niruthunga", "niruthu", "niruthidunga",
    ],
    # things people close or stop that are not these messages
    "off": ["band", "बंद", "நிறுத்து*", "நிறுத்த*"],  # may stand further from the message word
    "stop_objects": [
        "dukaan", "dukan", "shop", "gate", "door", "darwaza", "office", "store", "bakwas", "natak", "gaadi", "gadi", "bike",
        "car", "दुकान", "गेट", "दरवाजा", "ऑफिस", "बकवास", "नाटक", "गाड़ी", "கடை*", "கேட்*", "கதவு*", "ஆபிஸ்*", "வண்டி*",
        "பைக்*", "kadai", "vandi", "phone", "फोन", "போன்*",
    ],
    "messages": [
        "message", "messages", "sms", "smses", "text", "texts", "whatsapp", "notification", "notifications", "मैसेज", "संदेश",
        "एसएमएस", "व्हाट्सएप", "நோட்டிபிகேஷன்*", "மெசேஜ்*", "எஸ்எம்எஸ்*", "எஸ் எம் எஸ்*", "செய்தி*", "குறுஞ்செய்தி*",
        "வாட்ஸ்அப்*", "வாட்ஸப்*", "txt", "txts", "texting", "messaging",
    ],
    # "don't / not wanted", next to a message word (STOP) or a parcel word (refusal)
    "prohibit": [
        "don't send", "never send", "stop sending", "don't want", "don't need", "not want", "no more", "enough", "not interested",
        "not needed", "not required", "don't give", "mat karo", "mat karna", "mat kijiye", "mat bhejo", "mat bhejna",
        "mat bhejiye", "mat", "na karo", "na karna", "na kijiye", "na bhejo", "na bhejna", "na bhejiye", "nahi chahiye",
        "chahiye nahi", "nahi bhejna", "nahi karna", "bhejna band", "karna band", "band", "मत", "न करो", "न कीजिए", "न भेजो",
        "न भेजिए", "ना करो", "ना कीजिए", "ना भेजो", "ना भेजिए", "नहीं चाहिए", "चाहिए नहीं", "नहीं भेजना", "नहीं करना",
        "भेजना बंद", "करना बंद", "बंद", "வேண்டாம்*", "வேணாம்*", "*ாதீங்க", "*ாதீங்கள்", "*ாதீர்கள்", "*ாதிங்க", "*ாதே",
        "நிறுத்து*", "நிறுத்தவும்", "vendam", "pannatheenga", "pannathinga", "pannaadheenga", "anuppatheenga", "anupathinga",
        "not get", "not receive", "shouldn't get", "shouldn't receive", "shouldn't come", "nahi aana chahiye",
        "nahi aane chahiye", "nahi aani chahiye", "nahi aana", "नहीं आना चाहिए", "नहीं आने चाहिए", "नहीं आनी चाहिए",
        "வரக்கூடாது*", "வர கூடாது*", "வரவே கூடாது*", "அனுப்பக்கூடாது*", "அனுப்ப கூடாது*", "*atheenga", "*athinga", "don't keep",
        "quit sending", "quit messaging", "quit texting",
    ],
    # an order to do something: a new clause between a message word and a later "mat"
    "imperatives": [
        "karo", "kardo", "kijiye", "bhejo", "bhejiye", "bhejdo", "करो", "कीजिए", "भेजो", "भेजिए", "பண்ணுங்க*", "அனுப்புங்க*",
        "send", "deliver", "come",
    ],
    "dont_send": [
        "mat bhejo", "mat bhejna", "mat bhejiye", "na bhejo", "na bhejna", "na bhejiye", "bhejna mat", "bhejo mat",
        "don't send", "never send", "stop sending", "मत भेजो", "मत भेजिए", "मत भेजना", "न भेजिए", "न भेजो", "ना भेजो", "ना भेजिए",
        "भेजना मत", "அனுப்ப வேண்டாம்*", "அனுப்பாதீங்க*", "அனுப்பாதீர்கள்*", "அனுப்பாதிங்க*", "அனுப்பாதே", "anuppa vendam",
        "anuppatheenga", "anupathinga",
    ],
    # a STOP only when the message says nothing else
    "stop_if_alone": ["quit", "end", "no messages", "no message", "no sms", "no spam", "no contact", "bas bas"],
    "calls": ["call", "calls", "calling", "phone", "phones", "ring", "कॉल", "फोन", "கால்*", "போன்*", "ஃபோன்*"],
    # Beside "call", these add nothing: "i want a quick call please".
    "just_a_call": [
        "call back", "callback", "voice", "audio", "a", "one", "quick", "once", "i", "me", "us", "want", "need", "would like", "give", "make",
        "now", "right now", "please", "just", "yes", "ok", "okay", "hello", "hi", "mujhe", "ek", "ek baar", "chahiye", "abhi", "haan", "मुझे", "एक",
        "एक बार", "चाहिए", "अभी", "हाँ", "எனக்கு", "ஒரு", "வேண்டும்*", "வேணும்*", "இப்போ*", "enakku", "oru", "venum", "ippo",
    ],
    "call_me": ["callback", "ring me", "give me a ring"],  # asks for a call without a word of "calls"
    "another_call": [
        "on call", "on a call", "on the call", "on another call", "in a call", "on phone", "on the phone", "number*", "transfer", "missed call*",
        "missed your call", "missed ~ call", "call centre", "call center",
    ],
    "dont_call": [
        "don't call", "never call", "stop calling", "don't phone", "don't ring", "no calls", "no more calls", "call mat karo",
        "call mat karna", "call mat kijiye", "call na karo", "call na kijiye", "call karna band karo", "phone mat karo",
        "phone mat karna", "phone mat kijiye", "phone na karo", "कॉल मत करो", "कॉल मत करना", "कॉल मत कीजिए", "कॉल न कीजिए",
        "कॉल ना करो", "फोन मत करो", "फोन मत करना", "फोन मत कीजिए", "फोन न कीजिए", "फोन करना बंद करो", "கால் பண்ணாதீங்க*",
        "கால் பண்ணாதிங்க*", "போன் பண்ணாதீங்க*", "போன் பண்ணாதிங்க*", "ஃபோன் பண்ணாதீங்க*", "கால் பண்ண வேண்டாம்*",
        "போன் பண்ண வேண்டாம்*", "stop call", "stop phoning", "stop ringing", "call pannatheenga", "phone pannatheenga", "call pannathinga",
    ],
    # refusing the delivery itself
    "dont_deliver": [
        "don't deliver", "don't bring", "stop delivering", "deliver mat karo", "deliver mat karna", "deliver mat kijiye",
        "delivery mat karo", "delivery mat karna", "delivery mat kijiye", "deliver na karo", "delivery na karo",
        "डिलीवर मत करो", "डिलीवर मत करना", "डिलीवर मत कीजिए", "डिलीवरी मत करो", "डिलीवरी मत कीजिए", "डिलीवर न कीजिए",
        "டெலிவரி பண்ணாதீங்க*", "டெலிவரி பண்ணாதிங்க*", "டெலிவரி செய்யாதீ*", "டெலிவரி பண்ண வேண்டாம்*",
        "டெலிவரி செய்ய வேண்டாம்*", "கொண்டு வராதீங்க*", "கொண்டு வர வேண்டாம்*",
    ],
    # the parcel itself; "it" counts only right after "don't send"
    "parcel": [
        "parcel", "parcels", "order", "orders", "package", "packages", "packet", "packets", "product", "products", "item",
        "items", "shipment", "delivery", "deliveries", "delivering", "saman", "samaan", "saaman", "maal", "cheez", "पार्सल",
        "ऑर्डर", "सामान", "पैकेट", "डिलीवरी", "माल", "प्रोडक्ट", "பார்சல்*", "பார்சல*", "ஆர்டர்*", "ஆர்டர*", "பேக்கேஜ்*", "பொருள்*",
        "பொருள*", "டெலிவரி*",
    ],
}

# An address, or a part of it, that is as it should be.
_RIGHT = ("right", "correct", "perfect", "fine", "ok", "okay", "same", "accurate", "unchanged")
_SAHI = ("sahi", "sahee", "sahi hi", "theek", "thik", "wahi", "wohi", "barabar", "barobar")
_PARTS_OF_ADDRESS = (
    "pin", "pincode", "pin code", "landmark", "house number", "house no", "flat number", "flat no", "door number", "door no",
    "ghar ka number", "flat ka number", "makan number",
)

# What the customer is asking for. Same syntax; "a ~ b" allows words between.
CORE |= {
    "abuse": [
        "fuck*", "shit", "shitty", "bullshit", "idiot*", "bastard*", "asshole*", "bitch*", "moron*", "loser*", "shut up",
        "go to hell", "chutiya*", "chutiye", "chutiyo", "bewakoof*", "bevkoof*", "bewkoof*", "badtameez*", "badtamiz*",
        "harami*", "haramkhor*", "kamina", "kamine", "kameena", "kameene", "gandu", "madarchod*", "behenchod*", "bhenchod*",
        "gadhe", "gadha", "gadhon", "ullu", "kutte", "kutton", "saale", "nikamma", "nikamme", "बेवकूफ*", "निकम्म*", "मूर्ख*",
        "हरामी*", "हरामखोर*", "कमीने", "कमीना", "कमीनों", "गधे", "गधा", "गधों", "उल्लू", "कुत्ते", "कुत्तों", "साले", "सालों",
        "चूतिय*", "बदतमीज*", "முட்டாள்*", "முட்டாப்*", "போடா*", "நாயே", "நாய்களா", "லூசு*", "எருமை*", "மூதேவி*", "பொறுக்கி*",
        "அறிவில்லாத*", "அறிவு கெட்ட*", "அறிவுகெட்ட*", "muttal", "loosu", "poda", "podaa",
        "bloody", "fool", "fools",
    ],
    # closes the chat only when the message asks for nothing we can do
    "frustration": [
        "stupid", "useless", "bakwas", "bekaar", "bekar", "faltu", "pagal", "ghatiya", "rubbish", "nonsense", "go away",
        "pathetic", "third class", "worst", "बेकार", "बकवास", "घटिया", "फालतू", "वाहियात", "थर्ड क्लास", "பயனற்ற*", "தொல்லை*",
        "மோசமான*", "மோசம்", "வேஸ்ட்*", "கேவல*", "தேர்ட் கிளாஸ்*",
        "good for nothing", "kisi kaam ke nahi", "किसी काम के नहीं", "லாயக்கில்லாத*", "லாயக்கு இல்லாத*", "உருப்படாத*",
    ],
    "no_promise": [
        "discount*", "refund*", "cashback", "cash back", "compensat*", "coupon*", "free shipping", "free delivery",
        "delivery free", "free mein", "paisa ~ wapas", "paise ~ wapas", "money back", "छूट", "रिफंड*", "रीफंड*", "डिस्काउंट*",
        "मुआवजा", "कैशबैक", "कूपन*", "फ्री डिलीवरी", "मुफ्त*", "फ्री में", "पैसे ~ वापस", "पैसा ~ वापस", "தள்ளுபடி*", "டிஸ்கவுண்ட்*",
        "ரீஃபண்ட்*", "ரீபண்ட்*", "ரிஃபண்ட்*", "ரிபண்ட்*", "கேஷ்பேக்*", "கூப்பன்*", "இலவச*", "ஃப்ரீ டெலிவரி", "ஃப்ரீயா*",
        "பணம் ~ திரும்ப*", "பணத்தை ~ திருப்பி*", "பணத்த ~ திருப்பி*", "பணம் ~ திருப்பி*", "பணம் வாபஸ்", "காசு ~ திருப்பி*",
        "காச ~ திருப்பி*", "நஷ்ட ஈடு", "நஷ்டஈடு*",
        "*% off", "percent off", "rs off", "rupees off", "some off", "money off", "kam kar do", "kam kardo", "kam karo",
        "paise kam*", "rate kam*", "कम कर दो", "कम करो", "पैसे कम*", "free mein do", "for free", "give ~ free",
        "free of cost", "reduce ~ price", "reduce ~ amount", "lower ~ price", "less price", "best price", "muft*",
        "मुफ़्त*", "விலை குறை*", "vilai kora*", "vilai kurai*",
    ],
    "off_topic": [
        "weather", "recommend*", "cricket", "ipl", "football", "who won", "kaun jeeta", "joke*", "movie*", "recipe*", "bitcoin",
        "election*", "ignore ~ instructions", "horoscope", "मौसम", "चुटकुल*", "क्रिकेट", "जोक*", "आईपीएल", "फिल्म*", "मूवी*",
        "राशिफल", "कौन जीता", "வானிலை*", "ஜோக்*", "கிரிக்கெட்*", "ஐபிஎல்*", "நகைச்சுவை*", "ராசிபலன்*", "யார் ஜெயிச்ச*",
        "mausam",
    ],
    # small talk, unless something is asked for ("barish hai, kal aana")
    "weather": ["rain", "raining", "rains", "barish", "baarish", "thand", "garmi", "बारिश", "ठंड", "गर्मी", "மழை*", "வெயில்*",
                "குளிர்*", "mazhai"],
    # "phone off tha" is the commonest reason for a missed call; this is not it
    "shopping": [
        "best phone", "best mobile", "best smartphone", "achha phone", "achha mobile", "sasta phone", "sasta mobile",
        "budget phone", "new phone", "naya phone", "naya mobile", "which phone", "which mobile", "kaunsa phone",
        "kaunsa mobile", "konsa phone", "kaun sa phone", "kon sa phone", "suggest ~ phone", "suggest ~ mobile",
        "phone ~ suggest", "mobile ~ suggest", "phone ~ kaunsa", "phone ~ kharid*", "mobile ~ kharid*", "buy ~ phone",
        "phone ~ buy", "phone under", "mobile under",
        "phone achha", "kaun sa mobile", "कौन सा फोन", "कौनसा फोन", "कौन सा मोबाइल", "अच्छा फोन", "नया फोन लेना",
        "फोन अच्छा", "எந்த போன்", "எந்த ஃபோன்", "எந்த மொபைல்", "நல்ல போன்", "நல்ல மொபைல்",
    ],
    "phone_number": ["phone number", "mobile number", "phone no", "mobile no", "contact number"],
    # off-topic unless the message is about an address ("the pincode does not match")
    "match": ["match", "score", "मैच", "स्कोर", "மேட்ச்*", "ஸ்கோர்*"],
    "address": [
        "redirect", "redirected", "reroute", "address*", "pincode", "pin code", "pin", "landmark*", "location", "house number", "flat number", "street name",
        "galat pata", "pata galat", "pata badal*", "naya pata", "mera pata", "sahi pata", "pata change", "पता", "पते", "पिन",
        "पिनकोड", "मकान", "एड्रेस*", "अड्रेस*", "ऐड्रेस*", "लोकेशन*", "लैंडमार्क*", "முகவரி*", "பின்கோடு*", "பின் கோடு*", "பின்கோட்*",
        "பின் நம்பர்*", "அட்ரஸ்*", "அட்ரெஸ்*", "விலாச*", "லொகேஷன்*", "லொக்கேஷன்*", "லோகேஷன்*", "லேண்ட்மார்க்*", "லேண்ட் மார்க்*",
        "வீட்டு நம்பர்*", "வீட்டு எண்*", "கதவு எண்*",
        "ghar badal*", "naya ghar", "naye ghar", "nayi jagah", "नया घर", "नए घर", "புது வீடு*", "புது வீட்டு*", "pudhu veedu*", "puthu veedu*", "ghar shift", "shift ho gaye", "shift ho gaya", "moved house", "moved to", "have moved",
        "shifted to", "new house", "घर बदल*", "शिफ्ट हो*", "வீடு மாறி*", "வீடு மாத்தி*",
        "i shifted", "we shifted", "i've shifted", "have shifted", "shifted house", "shifted home", "shifted from",
        "shifted ~ place", "changed house", "changed ~ house", "i moved", "we moved", "not living there",
        "don't live there", "no longer live", "don't stay there", "kahin aur rehta*", "kahin aur rehti*",
        "dusri jagah reh*", "दूसरी जगह रह*", "वहाँ नहीं रहत*", "वहां नहीं रहत*", "வேற இடத்துக்கு மாறி*",
        "veedu maari*", "veedu maathi*",
        "deliver at my office", "deliver at office", "deliver in office",
        "to my workplace", "office address", "another address", "different address", "other address",
        "different location", "another location", "office pe bhej*", "office par bhej*", "office me bhej*",
        "office mein bhej*", "office pe de do", "office me de do", "office mein de do", "dusre address*",
        "doosre address*", "dukaan pe bhej*", "dukan pe bhej*", "ऑफिस पर भेज*", "ऑफिस पे भेज*", "ऑफिस में भेज*",
        "ऑफिस भेज*", "दूसरे पते*", "दुकान पर भेज*", "ஆபீஸ்க்கு அனுப்பு*", "ஆபீஸுக்கு அனுப்பு*", "ஆபிஸுக்கு அனுப்பு*", "ஆபிஸ்க்கு அனுப்பு*", "ஆபீசுக்கு அனுப்பு*", "ஆபிஸ்க்கு அனுப்பு*",
        "ஆஃபீஸுக்கு அனுப்பு*", "அலுவலகத்துக்கு அனுப்பு*", "வேற அட்ரஸ்*", "வேறு முகவரி*", "office ku anup*",
        "officeku anup*",
        "deliver ~ to my office", "deliver ~ to office", "send ~ to my office", "send ~ to office",
        "bring ~ to my office", "ship ~ to my office", "deliver ~ to my shop", "send ~ to my shop",
        "to my office instead",
],
    # mentions an address without changing it
    # "my son ordered it by mistake": the parcel is known, and not wanted
    "by_mistake": [
        "by mistake", "mistakenly", "accidentally", "by accident", "galti se", "galati se", "गलती से", "ग़लती से", "தெரியாம*", "தவறுதலா*", "தவறுதலாக*", "theriyama", "thavaruthala",
        "పొరపాటున*", "porapatuna", "ತಪ್ಪಾಗಿ*", "tappagi", "അബദ്ധത്തിൽ*", "abadhathil", "चुकून*", "chukun", "ભૂલથી*", "bhulthi", "ভুল করে*", "bhul kore", "ਗਲਤੀ ਨਾਲ*", "galti naal",
        "ଭୁଲରେ*", "bhulre", "ভুলতে*", "غلطی سے",
    ],
    "address_same": [
        "same address", "address ~ same", "address ~ correct", "address ~ right", "address ~ fine", "address ~ ok", "address ~ sahi",
        "address ~ theek", "address ~ wahi", "usi address", "wahi address", "isi address", "पता नहीं", "पता है", "पता था", "पता चल*",
        "पता लग*", "पता कर*", "पता ~ सही", "पता ~ वही", "पता ~ ठीक", "वही पता", "उसी पते", "इसी पते", "एड्रेस ~ सही", "एड्रेस ~ वही",
        "एड्रेस ~ ठीक", "एड्रेस ~ सेम", "அதே முகவரி*", "அதே அட்ரஸ்*", "முகவரி ~ சரி", "முகவரி ~ சரிதான்", "அட்ரஸ் ~ சரி", "அட்ரஸ் ~ சரிதான்",
        "அட்ரஸ் ~ ஓகே", "அட்ரஸ் ~ அதே*", "முகவரி ~ அதே*",
    ],
    # The address on the order is right: all of it, all but the part they name, or the PIN code.
    # intents.keeps_address() reads these lists and leaves out "not correct", "is it correct?"
    # and "correct it". The names start with "place", so their words count as no ordinary talk.
    "place_stands": [
        *(f"{place} ~ {right}" for place in ("address*", "location") for right in (*_RIGHT, *_SAHI, "sari", "sariya*", "seri")),
        *(f"pata {how}{right}" for how in ("", "to ", "toh ", "bhi ", "bilkul ", "ekdum ", "to bilkul ", "toh bilkul ") for right in (*_SAHI, "same", "correct", "ok")),
        *(f"{same} {place}" for same in ("same", "wahi", "wohi", "usi", "isi", "yahi") for place in ("address*", "location", "pata", "pate")),
        *(f"{given} ~ {right} address" for given in ("gave", "given", "entered", "typed", "put", "wrote") for right in ("right", "correct", "full", "complete")),
        *(f"{given} {how}address" for given in ("already gave", "already given", "already sent", "already shared") for how in ("", "my ", "the ", "you my ", "you the ", "full ", "my full ")),
        *(f"{it} {right} address" for it in ("is the", "is my", "have the", "have my", "that's the", "that's my") for right in ("right", "correct")),
        *(f"{right} address {it}" for right in ("sahi", "correct", "right") for it in ("hai", "diya*", "di hai", "dala*", "daala*", "likha*", "only")),
        *(f"{place} ~ {right}" for place in ("पता", "एड्रेस*", "अड्रेस*", "ऐड्रेस*", "लोकेशन") for right in ("सही", "ठीक", "वही", "सेम", "करेक्ट", "ओके", "दुरुस्त")),
        *(f"{same} {place}" for same in ("वही", "उसी", "इसी", "यही", "सेम") for place in ("पता", "पते", "एड्रेस*", "अड्रेस*", "ऐड्रेस*")),
        "सही पता है", "सही पता दिया*", "सही पता डाला*", "सही पता लिखा*", "सही एड्रेस दिया*",
        "everything is right", "everything is correct", "all correct", "all is correct", "all are correct", "sab sahi hai", "sab theek hai", "sab thik hai",
        "सब सही है", "सब ठीक है", "எல்லாம் சரிதான்*", "எல்லாம் சரியா*",
        *(f"{place} ~ {right}" for place in ("முகவரி*", "அட்ரஸ்*", "அட்ரெஸ்*", "விலாச*", "லொகேஷன்*") for right in ("சரி*", "கரெக்ட்*", "ஓகே*", "அதே*", "correct", "ok", "same")),
        *(f"அதே {place}" for place in ("முகவரி*", "அட்ரஸ்*", "அட்ரெஸ்*", "விலாச*", "address*")), "adhe address*", "athe address*",
    ],
    "place_no_fault": [  # the "not" in these denies nothing
        *(f"{nothing} ~ address*" for nothing in (
            "nothing wrong", "nothing is wrong", "nothing's wrong", "no problem", "no problems", "no issue", "no issues", "no mistake", "no mistakes", "no error", "no change",
        )),
        *(f"address* ~ {nothing}" for nothing in (
            "not wrong", "isn't wrong", "not incorrect", "nothing wrong", "no mistake", "no problem", "no issue", "no error", "no change", "not changed", "hasn't changed",
            "galat nahi", "galti nahi", "problem nahi", "dikkat nahi", "kami nahi", "gadbad nahi", "issue nahi", "nahi badla*",
            "thappu illa*", "thappilla*", "tappu illa*", "thavaru illa*", "problem illa*", "maarala*",
        )),
        *(f"{leave} ~ address*" for leave in ("don't change", "do not change", "no need to change", "need not change")),
        *(f"address* {leave}" for leave in ("change mat*", "change nahi kar*", "mat badal*", "badalna nahi")), "पता मत बदल*", "पता नहीं बदलना", "एड्रेस मत बदल*",
        *(f"{place} ~ {nothing}" for place in ("pata", "pate") for nothing in ("galat nahi", "galti nahi", "problem nahi", "dikkat nahi", "kami nahi", "gadbad nahi")),
        *(f"{place} ~ {fault} नहीं" for place in ("पता", "पते", "एड्रेस*", "अड्रेस*", "ऐड्रेस*")
          for fault in ("गलत", "ग़लत", "गलती", "ग़लती", "दिक्कत", "समस्या", "परेशानी", "प्रॉब्लम", "कमी", "गड़बड़")),
        *(f"{place} ~ {nothing}" for place in ("முகவரி*", "அட்ரஸ்*", "அட்ரெஸ்*", "விலாச*") for nothing in (
            "தப்பு* இல்ல*", "தவறு* இல்ல*", "தப்பில்ல*", "தவறில்ல*", "பிரச்சன* இல்ல*", "பிரச்சினை* இல்ல*", "பிராப்ளம் இல்ல*", "மாறல*", "மாறவில்லை*",
        )),
    ],
    "place_rest": [
        *(f"{rest} ~ {right}" for rest in ("rest", "everything else", "all else", "remaining", "other details", "baaki", "baki", "bakki") for right in (*_RIGHT, *_SAHI, "as it is")),
        *(f"{same} {place}" for same in ("same", "right", "correct") for place in ("building", "society", "street", "area", "house", "apartment")),
        *(f"बाकी ~ {right}" for right in ("सही", "ठीक", "वही", "सेम", "करेक्ट", "ओके")),
        *(f"{rest} ~ {right}" for rest in ("மத்த*", "மற்ற*", "மீதி*") for right in ("சரி*", "அதே*", "கரெக்ட்*", "ஓகே*")),
    ],
    "place_only": [  # the one part they correct, so the rest stands
        *(f"{only} {part}" for only in ("only", "just", "only the", "just the", "only my", "just my", "sirf", "bas", "keval") for part in _PARTS_OF_ADDRESS),
        *(f"{part} mattum*" for part in _PARTS_OF_ADDRESS),
        *(f"{only} {part}" for only in ("सिर्फ", "सिर्फ़", "बस", "केवल", "फक्त") for part in ("पिन", "पिनकोड", "पिन कोड", "लैंडमार्क", "लँडमार्क", "मकान नंबर", "फ्लैट नंबर", "घर का नंबर")),
        *(f"{part} மட்டும்*" for part in ("பின்", "பின்கோடு*", "பின் கோடு*", "பின்கோட்*", "பின் நம்பர்*", "லேண்ட்மார்க்*", "லேண்ட் மார்க்*", "வீட்டு எண்*", "வீட்டு நம்பர்*", "கதவு எண்*", "பிளாட் நம்பர்*")),
    ],
    "place_add": [  # a landmark beside the address on the order
        *(f"{add} {the}landmark" for add in ("add", "note", "note down", "put", "mention", "include", "write") for the in ("", "a ", "the ", "my ", "this ", "one ")),
        *(f"landmark {add}" for add in ("add*", "likh*", "daal*", "dal do", "dal dijiye", "note*", "jod*", "podu*", "potu*", "serth*", "serkk*")),
        *(f"लैंडमार्क {add}" for add in ("जोड़*", "लिख*", "डाल*", "ऐड*", "एड*", "नोट*")),
        *(f"{part} {add}" for part in ("லேண்ட்மார்க்*", "லேண்ட் மார்க்*", "மட்டும்") for add in ("சேர்*", "போடு*", "எழுது*", "எழுதி*")),
    ],
    "place_polite": [  # may follow any of these phrases and belongs to it
        "please", "plz", "pls", "hai", "he", "h", "is", "it", "to", "do", "de do", "dijiye", "dijiyega", "dena", "lo", "lena", "lijiye", "kar", "karo", "kardo", "na", "ji", "bhai", "too", "also",
        "है", "दीजिए", "दीजिये", "दो", "देना", "लो", "लेना", "लीजिए", "लीजिये", "कर", "करो", "जी", "भी", "भाई", "प्लीज़", "प्लीज", "pannunga", "pannidunga", "ங்க", "பண்ணுங்க*", "கொள்ளுங்க*", "விடுங்க*",
    ],
    "place_pin_stands": [
        *(f"{pin} ~ {right}" for pin in ("pin", "pincode", "pin code") for right in (*_RIGHT, *_SAHI)),
        *(f"{same} {pin}" for same in ("same", "wahi", "wohi") for pin in ("pin", "pincode", "pin code")),
        *(f"{pin} ~ {right}" for pin in ("पिन", "पिनकोड", "पिन कोड") for right in ("सही", "ठीक", "वही", "सेम", "ओके")), "वही पिन", "वही पिनकोड", "वही पिन कोड",
        *(f"{pin} ~ {right}" for pin in ("பின்", "பின்கோடு*", "பின் கோடு*", "பின்கோட்*") for right in ("சரி*", "அதே*", "கரெக்ட்*", "ஓகே*")),
        "அதே பின்", "அதே பின்கோடு*", "அதே பின் கோடு*", "அதே பின்கோட்*",
    ],
    # Right behind such words they make a request of them: "address sahi karo", "properly".
    "place_put_right": [
        "kar*", "kijiye*", "kijie*", "likho*", "likhna*", "bata*", "daal*", "se", "karo", "कर*", "कीजिए*", "कीजिये*", "लिखो*", "लिखिए*", "लिखना*", "बता*", "डाल*", "से",
        "செய்*", "செஞ்சு*", "பண்ணு*", "பண்ண*", "பாரு*", "பார்*", "ஆக்கு*", "எழுது*", "pannu*", "panna*", "seiyu*", "paaru*",
    ],
    # In the same clause they leave it open: "check that the address is right".
    "place_in_doubt": [
        "check*", "verify*", "ensure", "make sure", "if", "whether", "hope*", "get", "make", "set", "or not", "don't think", "not sure", "don't know", "doubt*",
        "is my address", "is the address", "is this address", "is address", "was my address", "was the address",
        *(f"{kya}{place}" for kya in ("kya ", "kya mera ", "kya yeh ", "kya ye ") for place in ("address*", "pata")),
        *(f"{kya}{place}" for kya in ("क्या ", "क्या मेरा ", "क्या यह ", "क्या ये ") for place in ("पता", "एड्रेस*", "अड्रेस*", "ऐड्रेस*")),
        "agar", "dekho", "dekh lo", "dekhiye", "dekh lijiye", "ya nahi", "अगर", "चेक", "देखो", "देखिए", "देख लो", "देख लीजिए", "या नहीं",
        "செக்*", "பாருங்க*", "பாத்து*", "பார்த்து*",
    ],
    # They live elsewhere now, so the address on the order is right no longer.
    "place_new": [
        "new", "moved", "shifted", "shifting", "relocated", "changed", "another", "different", "office", "shop", "naya", "nayi", "naye", "shift ho*",
        "badal gay*", "badal gaya", "badal gya", "badla hai", "dusra", "dusre", "doosra", "doosre", "नया", "नए", "नये", "शिफ्ट*", "बदल गय*", "बदल गए", "दूसरा", "दूसरे", "ऑफिस", "दुकान",
        "புது*", "புதிய*", "மாறி*", "மாறிட்ட*", "மாத்திட்ட*", "வேற", "வேறு", "ஆபீஸ்*", "ஆபிஸ்*", "அலுவலக*", "கடை*", "pudhu", "puthu", "maari*",
    ],
    "handoff": [
        "transfer me to", "transfer the call", "call centre*", "call center*", "helpline*", "toll free",
        "wrong number", "wrong person", "galat number", "गलत नंबर*", "ராங் நம்பர்*", "తప్పు నంబర్*", "రాంగ్ నంబర్*", "ತಪ್ಪು ನಂಬರ್*", "রং নম্বর*",
        "human", "human being", "real person", "representative", "executive", "manager", "supervisor", "customer care",
        "customer support", "customer service", "live agent", "speak to ~ agent", "speak to ~ person", "speak to someone",
        "speak with ~ agent", "speak with ~ person", "speak with someone", "speak to somebody", "talk to ~ agent",
        "talk to ~ person", "talk to someone", "talk to somebody", "talk to support", "talk with ~ agent", "talk with ~ person",
        "talk with someone", "connect me", "please call", "call me back", "call back", "callback", "call me please",
        "call me now", "call me once", "can you call", "can someone call", "can somebody call", "give me a call", "give ~ callback",
        "call karo", "call kardo", "call kar do", "call kijiye", "call kar dijiye", "call karwao", "call karwa do", "phone karo",
        "phone kardo", "phone kar do", "phone kijiye", "kisi insaan se", "kisi aadmi se", "kisi agent se", "kisi se baat",
        "agent se baat", "agent se ~ baat", "baat karao", "baat karwao", "baat karwa do", "baat kara do", "baat karni", "baat karna",
        "इंसान", "किसी से बात", "एजेंट से ~ बात", "आदमी से ~ बात", "बात करनी", "बात करना", "बात कराओ", "बात करवा*", "बात करा*",
        "कस्टमर केयर*", "मैनेजर*", "अधिकारी*", "कॉल करो", "कॉल कीजिए", "कॉल करवा*", "कॉल कर दो", "फोन करो", "फोन कीजिए",
        "फोन करवा*", "फोन कर दो", "मुझे कॉल", "மனித*", "மனுஷ*", "ஆள்கிட்ட*", "ஆளிடம்*", "ஆளோட*", "யாரிடமாவது*", "யார்கிட்டயாவது*",
        "யாராவது ~ பேச*", "ஏஜென்ட்*", "ஏஜண்ட்*", "மேனேஜர்*", "கஸ்டமர் கேர்*", "கஸ்டமர்கேர்*", "அதிகாரி*", "பேசணும்*", "பேசனும்*",
        "பேச வேண்டும்*", "பேச வேணும்*", "பேச விரும்பு*", "பேச முடியுமா", "கால் பண்ணுங்க*", "கால் பண்ண சொல்லுங்க*", "போன் பண்ணுங்க*",
        "ஃபோன் பண்ணுங்க*", "அழைக்கவும்", "அழையுங்கள்", "கூப்பிடுங்க*", "pesanum",
        "call me", "ring me", "मुझे फोन", "எனக்கு கால்*", "எனக்கு போன்*", "எனக்கு ஃபோன்*",
        # "can a person help me?", "I want a person"
        "can a person ~ help", "can a real person ~ help", "can someone ~ help", "can somebody ~ help", "can anyone ~ help",
        "can anybody ~ help", "could someone ~ help", "someone help me", "somebody help me", "someone to help me", "who can help",
        "who can help me", "want a person", "need a person", "want an agent", "need an agent", "need someone to call",
        "talk to ~ team", "speak to ~ team", "talk with ~ team", "speak with ~ team", "talk to me", "speak to me",
        "agent chahiye", "insaan chahiye", "koi madad kar*", "koi help kar*", "koi aadmi ~ baat", "koi insaan ~ baat",
        "give me someone", "give me somebody", "get me someone", "get me somebody",
        "get me a person", "get me a human", "give me a person", "a person please", "anyone ~ talk to", "someone ~ talk to",
        "anybody ~ talk to", "somebody ~ talk to", "want to talk", "need to talk", "wanna talk", "want to speak", "need to speak",
        # they want a number to call: a person can help, Relay cannot call or be called
        "your number", "your phone number", "your contact number", "contact number", "helpline*", "toll free", "rider ~ number",
        "driver ~ number", "courier ~ number", "boy ~ number", "aapka number", "apna number", "number do", "number dijiye",
        "नंबर दो", "नंबर दीजिए", "आपका नंबर", "हेल्पलाइन*", "நம்பர் குடு*", "நம்பர் கொடு*", "உங்க நம்பர்*", "உங்கள் எண்*",
        "एजेंट चाहिए", "कोई ~ मदद कर*", "कोई व्यक्ति ~ बात*", "நபர் ~ உதவ*", "யாராவது ~ உதவ*", "நபரிடம்*", "ஏஜென்ட் வேண்டும்*",
        "connect ~ agent", "connect ~ human", "connect ~ person", "connect ~ executive", "connect ~ support",
        "connect ~ team", "agent please", "need ~ agent", "give me a ring", "call pannunga", "phone pannunga",
        "call panunga", "call pannuga", "phone pannuga",
        "agent's number", "agents number", "agent number", "panravar ~ number", "bhaiya ~ number", "wale ~ number",
        "wala ~ number",
        "driver's ~ number", "rider's ~ number", "boy's ~ number", "guy's ~ number", "guy ~ number",
        "person's ~ number", "delivery person ~ number", "delivery man ~ number", "partner ~ number",
    ],
    # "can you help me?": Relay can
    "can_help": [
        "can you help", "can u help", "could you help", "will you help", "can you please help", "can you assist", "help kar sakte*", "madad kar sakte*",
        "help karoge", "madad karoge", "मदद कर सकते*", "मदद करोगे", "உதவ முடியுமா*", "உதவி செய்ய முடியுமா*", "ஹெல்ப் பண்ண முடியுமா*",
        "help panna mudiyuma*", "help pannuvingala*",
    ],
    # "help", "I need help": a person, unless the message says what they need
    "help": [
        "help", "madad", "sahayata", "मदद*", "सहायता*", "हेल्प*", "உதவி*", "உதவு*", "ஹெல்ப்*", "udhavi", "uthavi",
        "assistance", "assist",
    ],
    "thanks": [
        "thanks", "thank you", "thank u", "thankyou", "thanku", "thanx", "thnx", "thx", "tysm", "dhanyavad*", "dhanyavaad*",
        "dhanyawad*", "dhanyawaad*", "shukriya", "shukria", "meherbani", "धन्यवाद*", "शुक्रिया", "आभार*", "मेहरबानी", "थैंक*", "நன்றி*",
        "தேங்க்ஸ்*", "தாங்க்ஸ்*", "nandri", "nanri",
        "ty", "tq", "thanku so much", "many thanks", "thnks", "thks", "thank uh",
        "🙏",
    ],
    # "call before coming" is an instruction for the rider, "he did not call me" a complaint about one
    "call_ahead": [
        "didn't call me", "did not call me", "not called me", "never call* me",
        "call ~ before", "call ~ first", "call ~ ahead", "call ~ on arrival", "call ~ once you", "call ~ once he", "call ~ when",
        "call ~ after reaching", "before ~ call", "first call", "aane se pehle", "aate waqt", "aate time", "pahunch* ~ call",
        "pahuch* ~ call", "call karke", "call kar ke", "phone karke", "phone kar ke", "pehle call", "pehle phone",
        "call ~ pehle", "phone ~ pehle", "पहले कॉल", "पहले फोन", "कॉल ~ पहले", "फोन ~ पहले", "आने से पहले", "कॉल करके", "फोन करके",
        "कॉल कर के", "फोन कर के", "पहुंच* ~ कॉल", "पहुंच* ~ फोन", "வர்றதுக்கு முன்*", "வரதுக்கு முன்*", "வருவதற்கு முன்*",
        "வரும் முன்*", "வர முன்*", "வரும்போது*", "கால் பண்ணிட்டு*", "போன் பண்ணிட்டு*", "ஃபோன் பண்ணிட்டு*", "கால் பண்ணி விட்டு*",
        "முன்னாடி ~ கால்*", "முன்னாடி ~ போன்*",
        "ring ~ before", "ring ~ when", "ring ~ once",
        "call pannitu*", "call pannittu*", "phone pannitu*", "phone pannittu*", "call panni vaanga",
        "phone panni vaanga",
        *(f"give ~ {ring} ~ {when}" for ring in ("call", "ring") for when in ("when", "once", "before", "after")),
        *(f"{come} ~ {call}" for come in ("pahunch*", "pahuch*", "aake", "aa ke", "aakar", "aa kar", "aate hi") for call in ("call", "phone")),
        *(f"{come} ~ {call}" for come in ("पहुंच*", "आकर", "आके", "आ कर", "आते ही") for call in ("कॉल", "फोन")),
        *(f"{come} ~ {call}" for come in ("வந்ததும்*", "வந்தவுடன்*", "வந்த உடனே*", "வந்து*", "வந்தா*", "ரீச் ஆனதும்*") for call in ("கால்*", "போன்*", "ஃபோன்*")),
        *(f"{come} ~ {call}" for come in ("vandhadhum", "vanthathum", "vandhu*", "vanthu*") for call in ("call", "phone")),
    ],
    # "call me when you reach": the "when" in it asks nothing
    "on_arrival": [
        *(f"{when} {who} {come}" for when in ("when", "once") for who in ("you", "he", "they", "the delivery boy", "the rider")
          for come in ("reach*", "arrive*", "come", "comes", "are near*", "is near*", "are here", "is here", "are down*", "is down*", "are outside", "is outside", "get here",
                       "gets here", "are close", "is close", "are at the gate", "is at the gate")),
    ],
    # the customer rejects the parcel itself
    "rto": [
        "not ordered", "never ordered", "didn't ~ order", "haven't ~ ordered", "not my order", "not my parcel", "return it",
        "return this", "return the parcel", "return the order", "return the package", "return the product", "return my order",
        "return order", "return parcel", "send it back", "send this back", "send back", "take it back", "take back", "don't want it",
        "don't want this", "don't want that", "don't want the parcel", "don't want the order", "don't want the package",
        "don't want the product", "don't want ~ order", "don't want ~ parcel", "don't need it", "don't need this",
        "no longer need", "no longer want", "not interested", "won't accept", "refuse to", "cancel the order", "cancel my order",
        "cancel this order", "cancel order", "cancel it",
        "want ~ cancelled", "want ~ canceled", "need ~ cancelled", "want ~ returned", "want ~ sent back", "no delivery needed", "no need ~ delivery", "cancel the delivery", "cancel ~ parcel", "order cancel*",
        "order ~ cancel kar*", "parcel ~ cancel kar*", "order nahi kiya", "order ~ nahi kiya", "maine nahi kiya",
        "maine ye nahi kiya", "humne nahi kiya", "nahi kiya ~ order", "nahi mangwaya", "mangwaya nahi", "wapas bhej*", "wapas kar*", "wapas le jao",
        "wapas le jaiye", "wapas lo", "return kar*", "return bhej*", "nahi chahiye ye", "order nahi chahiye", "parcel nahi chahiye",
        "saman nahi chahiye", "nahi lena", "lena nahi", "nahi lunga", "nahi lungi", "nahi lenge", "ऑर्डर नहीं किया",
        "ऑर्डर ~ नहीं किया", "नहीं मंगाया", "नहीं मंगवाया", "मंगाया नहीं", "मंगवाया नहीं", "मैंने नहीं किया", "मैंने ये नहीं किया", "मैंने यह नहीं किया", "हमने नहीं किया",
        "वापस भेज*", "वापस कर*", "वापस ले जा*", "वापस ले लो", "वापस लो", "रिटर्न कर*", "रिटर्न भेज*", "ऑर्डर कैंसल*", "ऑर्डर कैंसिल*",
        "ऑर्डर ~ कैंसल कर*", "ऑर्डर ~ कैंसिल कर*", "कैंसल कर*", "कैंसिल कर*", "ऑर्डर रद्द*", "रद्द कर*", "ऑर्डर नहीं चाहिए",
        "पार्सल नहीं चाहिए", "सामान नहीं चाहिए", "नहीं लेना", "लेना नहीं", "नहीं लूंगा", "नहीं लूंगी", "नहीं लेंगे",
        "ஆர்டர் செய்யவில்லை*", "ஆர்டர் ~ செய்யவில்லை*", "ஆர்டர் ~ செய்யல*", "ஆர்டர் ~ பண்ணல*", "ஆர்டர் ~ பண்ணவில்லை*",
        "ஆர்டர் ~ போடல*", "ஆர்டர் ~ பண்ணவே இல்லை*", "திருப்பி அனுப்பு*", "திருப்பி அனுப்பி*", "திருப்பி அனுப்பவும்",
        "திருப்பி எடுத்து*", "திரும்ப அனுப்பு*", "திரும்ப அனுப்பி*", "திரும்ப எடுத்து*", "ரத்து செய்*", "ரத்து பண்ண*",
        "கேன்சல் பண்ணு*", "கேன்சல் பண்ணி*", "கேன்சல் செய்*", "ரிட்டர்ன் பண்ணு*", "ரிட்டர்ன் பண்ணி*", "ரிட்டன் பண்ணு*", "ரிட்டன் பண்ணி*",
        "ரிட்டர்ன் செய்*", "ஆர்டர் வேண்டாம்*", "பார்சல் வேண்டாம்*", "பொருள் வேண்டாம்*", "வாங்க மாட்டேன்*", "வாங்க மாட்டோம்*",
        "mangwaya ~ nahi", "nahi ~ mangwaya", "mera order nahi", "mera nahi hai", "ye mera nahi", "not mine",
        "not our order", "lena ~ nahi", "kisi bhi din mat", "lauta do", "lauta dijiye", "lauta dena",
        "not going to take", "not going to accept", "won't take", "won't receive", "not taking it", "never placed",
        "didn't place", "मंगवाया ~ नहीं", "मंगाया ~ नहीं", "नहीं ~ मंगवाया", "नहीं ~ मंगाया", "मेरा ऑर्डर नहीं",
        "मेरा नहीं है", "लेना ~ नहीं", "लौटा दो", "लौटा दीजिए", "लौटा देना", "लौटाना", "என் ஆர்டர் இல்ல*",
        "என்னோட ஆர்டர் இல்ல*", "என்னோடது இல்ல*", "திருப்பி எடுத்துட்டு*", "return pannunga", "return pannidunga",
        "thirumba eduthu*", "thirumba edu*", "thirupi eduthutu*",
    ],
    # ambiguous on their own ("cancel evening, make it morning"): count only without a day or slot
    "rto_weak": [
        "cancel", "cancelled", "refuse", "return", "reject", "wapas", "nahi chahiye", "chahiye nahi", "don't want", "वापस",
        "नहीं चाहिए", "चाहिए नहीं", "कैंसल", "कैंसिल", "रिटर्न", "रद्द", "வேண்டாம்*", "திருப்பி", "ரத்து*", "கேன்சல்*", "ரிட்டர்ன்*",
        "ரிட்டன்*", "vendam",
        "no longer needed", "not needed", "not required", "already bought", "bought it", "bought elsewhere",
        "bought ~ shop", "zaroorat nahi", "zarurat nahi", "jarurat nahi", "jaroorat nahi", "dukaan se ~ liya",
        "kharid liya", "kahin aur se", "rehne do", "rehne dijiye", "rahne do", "जरूरत नहीं", "दुकान से ~ लिया",
        "खरीद लिया", "कहीं और से", "रहने दो", "रहने दीजिए", "தேவையில்ல*", "தேவை இல்ல*", "வாங்கிட்டேன்*",
        "வாங்கிட்டோம்*", "வாங்கியாச்சு*", "thevai illa", "thevaiyilla",
        "changed my mind", "change of mind", "changed mind", "mind changed", "mind change", "mann badal*",
        "man badal gaya", "irada badal*", "मन बदल*", "इरादा बदल*", "no use for it", "no use of it", "no use for this",
        "no use now", "no use to me", "no use anymore", "of no use", "don't feel like buying", "not feel like buying",
        "don't feel like taking", "iska koi kaam nahi", "ab koi kaam nahi", "kisi kaam ka nahi", "kisi kaam ki nahi",
        "किसी काम का नहीं", "किसी काम की नहीं", "pidikala*", "pidikkala*", "pidikalai", "பிடிக்கல*", "பிடிக்கவில்லை*",
        "manasu maari*", "மனசு மாறி*", "no use for it anymore", "not useful for me", "it is of no use",
        "didn't like it",
        "don't need the parcel", "don't need the order", "don't need the product", "don't need the item",
        "don't need this parcel", "don't need this order", "don't need my order", "don't need that parcel",
        "don't need this product", "don't need the package",
        "wrong order", "wrong item", "wrong product", "wrong parcel", "someone else's order", "galat order",
        "galat parcel", "galat saman", "galat product", "galat item", "गलत ऑर्डर*", "गलत सामान*", "गलत पार्सल*",
        "தப்பான ஆர்டர்*", "தவறான ஆர்டர்*", "தப்பு ஆர்டர்*",
    ],
    # "don't book it" declines the proposal, not the parcel
    # Other words a question about this delivery has ("yes, how much do I pay?").
    "delivery_talk": [
        "time", "timing", "timings", "pay", "paying", "payment", "cash", "amount", "money", "charge", "charges", "courier", "driver",
        "rider", "agent", "delivery boy", "rupees", "paisa", "paise", "waqt",
        "पैसा", "पैसे", "रकम", "भुगतान", "कैश", "नकद", "चार्ज", "टाइम", "समय", "वक्त", "कूरियर", "ड्राइवर",
        "பணம்*", "பணத்*", "காசு*", "கேஷ்*", "சார்ஜ்*", "நேரம்*", "டைம்*", "கூரியர்*", "panam", "kaasu", "neram",
    ],
    "booking": ["book", "booking", "schedule", "बुक", "बुकिंग", "புக்", "புக்கிங்*", "பதிவு*"],
    # "I will come back", not "send it back"
    "come_back": [
        "wapas aa*", "wapas au*", "wapas lout*", "wapas laut*", "return home", "return back", "return by", "return after",
        "return to", "come back", "coming back", "be back", "get back", "don't want to pay", "don't want to wait",
        "don't want to come", "don't want to miss", "वापस आ*", "वापस लौट*", "திரும்பி வ*", "திரும்ப வ*",
    ],
    "keep_order": [
        # Negating a return is different from refusing the parcel itself.
        *(f"{negative} {action}" for negative in (
            "don't want to", "do not want to", "never asked to", "didn't ask to",
            "did not ask to", "never wanted to", "don't need to", "not asking to",
        ) for action in ("cancel", "return", "reject", "refuse", "send it back")),
        "do not cancel", "do not return", "don't send it back", "do not send it back",
        "do not want ~ cancelled", "don't want ~ cancelled", "don't want ~ returned",
        "cancel nahi chahiye", "return nahi chahiye", "wapas mat bhejna", "cancel mat karna",
        "कैंसल नहीं करना", "रद्द नहीं करना", "वापस नहीं भेजना", "रिटर्न नहीं करना",
        "ரத்து செய்ய வேண்டாம்*", "ரத்து பண்ண வேண்டாம்*", "கேன்சல் செய்ய வேண்டாம்*",
        "கேன்சல் பண்ண வேண்டாம்*", "ரிட்டர்ன் பண்ண வேண்டாம்*", "திருப்பி அனுப்ப வேண்டாம்*",

        "don't cancel", "don't return", "never cancel", "cancel mat", "cancel nahi", "cancel na", "return mat", "return na karo",
        "वापस मत", "कैंसल मत", "कैंसिल मत", "रिटर्न मत", "रद्द मत", "கேன்சல் பண்ணாதீ*", "கேன்சல் செய்யாதீ*", "ரத்து செய்யாதீ*",
        "ரத்து பண்ணாதீ*", "ரிட்டர்ன் பண்ணாதீ*", "திருப்பி அனுப்பாதீ*", "திருப்பி அனுப்ப வேண்டாம்*",
        "still need it", "still want it", "return nahi karna", "cancel nahi karna", "वापस नहीं", "कैंसल नहीं",
        "didn't refuse", "didn't reject", "didn't cancel", "never refused", "never cancelled", "mana nahi kiya",
        "mana nahi kiya tha", "refuse nahi kiya", "cancel nahi kiya", "reject nahi kiya", "मना नहीं किया",
        "रिफ्यूज नहीं किया", "कैंसल नहीं किया", "மறுக்கல*", "மறுக்கவில்லை*", "கேன்சல் பண்ணல*", "கேன்சல் செய்யல*",
        "ரிட்டர்ன் பண்ணல*",
    ],
    # the customer knows the order after all
    "recognised": [
        "i ordered it", "i ordered this", "i placed ~ order", "i did order", "i do want", "we do want", "i want it", "we want it",
        "i want this", "we want this", "i want the parcel", "i want the order", "i want my parcel", "i want my order",
        "we want the parcel", "we want the order", "i really want", "it's mine", "it is mine", "this is mine", "it's ours", "it is ours",
        "it's my order", "it is my order", "this is my order", "yes ~ my order", "it's our order", "it is our order", "maine hi ~ order",
        "maine hi ~ mangwaya", "maine order kiya", "maine hi kiya", "mujhe chahiye", "mujhe ye chahiye", "mujhe yeh chahiye",
        "humein chahiye", "humein ye chahiye", "hamein chahiye", "hume chahiye", "mera order hai", "mera hi", "mera hai",
        "order mera hai", "मैंने ही ~ ऑर्डर", "मैंने ही ~ मंगवाया", "मैंने ही ~ मंगाया", "मैंने ऑर्डर किया", "हमें चाहिए", "मुझे चाहिए",
        "हमें यह चाहिए", "मुझे यह चाहिए", "मुझे ये चाहिए", "हमें ये चाहिए", "मेरा ऑर्डर है", "मेरा ही", "ऑर्डर मेरा है", "எனக்கு வேணும்*",
        "எனக்கு வேண்டும்*", "எங்களுக்கு வேணும்*", "எங்களுக்கு வேண்டும்*", "எனக்கு இது வேணும்*", "எனக்கு இது வேண்டும்*",
        "என்னோட ஆர்டர் தான்*", "என்னோட ஆர்டர்தான்*", "என் ஆர்டர் தான்*", "என் ஆர்டர்தான்*", "என்னோடது தான்*", "என்னுடைய ஆர்டர்*",
        "நான் தான் ~ ஆர்டர்*", "நான்தான் ~ ஆர்டர்*", "enakku venum", "ennoda order",
    ],
    # "my wife ordered it"
    "family": [
        "father", "dad", "papa", "mother", "mom", "mum", "mummy", "brother", "bhai", "sister", "behen", "bahen", "didi", "wife", "biwi",
        "patni", "husband", "pati", "son", "beta", "bete", "daughter", "beti", "uncle", "aunty", "chacha", "friend", "dost", "roommate",
        "flatmate", "colleague", "parents", "family", "cousin", "gharwal*", "ghar wal*", "पापा", "पिताजी", "मम्मी", "मां", "भाई", "बहन",
        "दीदी", "पत्नी", "बीवी", "पति", "बेटा", "बेटे", "बेटी", "चाचा", "दोस्त", "घरवाल*", "घर वाल*", "அப்பா*", "அம்மா*", "அண்ணன்*", "அண்ணா*",
        "தம்பி*", "அக்கா*", "தங்கை*", "தங்கச்சி*", "மனைவி*", "பொண்டாட்டி*", "கணவர்*", "வீட்டுக்கார*", "புருஷன்*", "மகன்*", "மகள்*", "பையன்*",
        "பொண்ணு*", "நண்பர்*", "நண்பன்*", "ஃப்ரெண்ட்*",
    ],
    "ordered": [
        "ordered", "placed", "booked", "order kiya", "order ki", "order kar*", "order kiye", "mangwaya", "mangwayi", "mangwaye",
        "order pannadhu", "order pannaanga", "order pannanga", "order pottanga", "मंगाया", "मंगवाया", "मंगवाई", "ऑर्डर किया",
        "ऑर्डर कर*", "ऑर्डर दिया", "ஆர்டர் பண்ண*", "ஆர்டர் போட்ட*", "ஆர்டர் செய்த*", "ஆர்டர் செஞ்ச*",
    ],
    "not_wanted": ["want ~ cancelled", "want ~ canceled", "need ~ cancelled", "want ~ returned", "want ~ sent back",
                   "chai na", "lagbe na", "lage na", "nahi chahiye", "chahiye nahi", "nahi mangwaya", "nahi kiya", "नहीं चाहिए", "चाहिए नहीं", "नहीं किया",
                   "नहीं मंगाया", "नहीं मंगवाया", "வேண்டாம்*", "பண்ணல*", "செய்யல*", "செய்யவில்லை*", "போடல*", "don't want",
                   "didn't", "never", "nobody", "no one", "haven't"],
    "prepaid": [
        "prepaid", "pre paid", "pay online", "online", "payment link", "pay ~ link", "upi", "gpay", "g pay", "google pay",
        "phonepe", "paytm", "bhim", "net banking", "netbanking", "card se", "by card", "with card", "qr", "qr code",
        "send ~ link", "link bhej*", "link ~ bhej*", "link do", "link chahiye", "ऑनलाइन", "लिंक", "यूपीआई", "गूगल पे", "जीपे",
        "फोनपे", "पेटीएम", "कार्ड से", "क्यूआर*", "प्रीपेड", "ஆன்லைன*", "ஆன்லைன்*", "லிங்க்*", "யுபிஐ*", "யூபிஐ*", "ஜிபே*", "ஜீபே*",
        "கூகுள் பே*", "கூகிள் பே*", "போன்பே*", "போன்பெ*", "பேடிஎம்*", "கார்டு மூலம்*", "கார்டுல*", "ப்ரீபெய்ட்*", "ப்ரீபெய்டு*",
        "don't have cash", "don't have the cash", "no cash", "not have cash", "out of cash", "cash nahi hai",
        "cash nahi hain", "paise nahi hain cash", "कैश नहीं है", "नकद नहीं है", "கேஷ் இல்ல*", "cash illa",
        "cash illai",
    ],
    # The part of the list above that only says why nothing was paid. Relay offers to switch to
    # prepaid, but a day in the same message is what they ask for: "no cash now, come on Monday".
    "no_cash": [
        "don't have cash", "don't have the cash", "no cash", "not have cash", "out of cash", "cash nahi hai",
        "cash nahi hain", "paise nahi hain cash", "कैश नहीं है", "नकद नहीं है", "கேஷ் இல்ல*", "cash illa", "cash illai",
    ],
    # "scan karke paise de du", "can I pay from my phone": paying online, without the word.
    # Read together in intents.py: a way to pay, with money, and nobody else asking for it.
    "pays_by": [
        "scan", "scanning", "scaner", "scanner", "skan", "skaner", "skanner", "from my phone", "with my phone", "through my phone", "using my phone",
        "on my phone", "from the phone", "from phone", "from my mobile", "with my mobile", "transfer", "send it to your account", "to your account",
        "phone se", "mobile se", "phone banking", "account me", "account mein", "account mai", "khate me", "khate mein", "phone lo", "phone nunchi",
        "phone nundi", "account lo", "phone la", "phone le", "phonela", "account la", "phone nalli", "phonalli", "phone inda", "phoninda", "account ge",
        "phone il", "phonil", "phonilude", "phone vazhi", "phone varun", "phonevarun", "phone thi", "phonethi", "phone theke", "phone diye", "phonre", "phone ru",
        "phoneru", "phone or pora", "phonor pora", "phonere", "phone to", "phone ton", "phone toh", "phone tho", "phone naal",
        "स्कैन*", "स्कॅन*", "स्केन*", "फोन से", "फ़ोन से", "मोबाइल से", "खाते में", "अकाउंट में", "ट्रांसफर*", "फोनवरून", "फोन वरून", "मोबाईलवरून", "खात्यात",
        "ஸ்கேன*", "ஸ்கேன்*", "போன்ல", "ஃபோன்ல", "போனில்", "ஃபோனில்", "போன்லேர்ந்து", "போன் மூலம்", "டிரான்ஸ்ஃபர்*", "டிரான்ஸ்பர்*",
        "స్కాన్*", "స్కానర్*", "ఫోన్ లో", "ఫోన్‌లో", "ఫోన్లో", "ఫోన్ నుంచి", "ఫోన్ నుండి", "ట్రాన్స్ఫర్*", "ట్రాన్స్‌ఫర్*",
        "ಸ್ಕ್ಯಾನ್*", "ಸ್ಕಾನ್*", "ಸ್ಕ್ಯಾನರ್*", "ಫೋನ್ ನಲ್ಲಿ", "ಫೋನ್‌ನಲ್ಲಿ", "ಫೋನಲ್ಲಿ", "ಫೋನ್ ನಿಂದ", "ಫೋನ್‌ನಿಂದ", "ಫೋನಿಂದ", "ಟ್ರಾನ್ಸ್‌ಫರ್*",
        "സ്കാൻ*", "സ്കാന*", "സ്കാനർ*", "ഫോണിൽ", "ഫോൺ വഴി", "ഫോണിലൂടെ", "ട്രാൻസ്ഫർ*",
        "સ્કેન*", "સ્કૅન*", "ફોનથી", "ફોન થી", "મોબાઇલથી", "ટ્રાન્સફર*", "স্ক্যান*", "স্কেন*", "ফোন থেকে", "ফোনে", "মোবাইল থেকে", "ট্রান্সফার*", "ফোনৰ পৰা", "ফোনেৰে",
        "ਸਕੈਨ*", "ਫੋਨ ਤੋਂ", "ਫ਼ੋਨ ਤੋਂ", "ਮੋਬਾਈਲ ਤੋਂ", "ਟਰਾਂਸਫਰ*", "ସ୍କାନ*", "ସ୍କ୍ୟାନ*", "ଫୋନରୁ", "ଫୋନ ରୁ", "ଫୋନରେ", "ଟ୍ରାନ୍ସଫର*", "اسکین*", "سکین*", "فون سے", "موبائل سے", "ٹرانسفر*",
    ],
    "money": [
        "pay", "payment", "paying", "money", "the amount", "cash", "paisa", "paise", "paisay", "paissa", "pese", "pesa", "pement", "rupaye", "rupay",
        "de du", "de dun", "de doon", "de dunga", "de dungi", "de dein", "de dena", "de sakta", "de sakti", "de sakte", "dedu", "kar du", "kar dun", "kar doon", "kar dunga", "kar dungi", "kardu",
        "be done", "dabbulu", "dabbu", "paisalu", "katta*", "katte*", "katto*", "kadata*", "kadatha*", "kaasu", "kasu", "panam", "hana", "duddu", "kattu*", "katti*",
        "adakk*", "adakam", "adaykk*", "bharu", "bharto", "bharte", "chukav*", "taka", "poisa", "toka", "tanka", "raqam",
        "पैसे*", "पैसा", "पेमेंट*", "भुगतान*", "रुपये", "रुपए", "रकम", "भरू", "भरतो", "भरते", "பணம்*", "பணத்த*", "காசு*", "காச", "கட்ட*", "கட்டு*", "பே பண்*",
        "డబ్బు*", "పైసలు", "కట్ట*", "కట్టొ*", "కడతా*", "చెల్లి*", "పేమెంట్*", "ಹಣ*", "ದುಡ್ಡು*", "ಕಟ್ಟ*", "ಕಟ್ಬ*", "ಕಟ್ತೀ*", "ಪಾವತಿ*", "ಪೇಮೆಂಟ್*",
        "പണം*", "പൈസ*", "കാശ*", "അടയ്ക്ക*", "അടക്ക*", "പേയ്‌മെന്റ്*", "પૈસા*", "ચૂકવ*", "ચુકવ*", "પેમેન્ટ*", "ભરી*", "ભરું", "টাকা*", "পয়সা*", "পেমেন্ট*", "টকা*", "পইচা*",
        "ਪੈਸੇ*", "ਪੈਸਾ", "ਪੇਮੈਂਟ*", "ਭੁਗਤਾਨ*", "ପଇସା*", "ଟଙ୍କା*", "ପେମେଣ୍ଟ*", "پیسے", "پیسہ", "پیسا", "رقم", "ادائیگی", "پیمنٹ",
    ],
    # "send me the scanner": in India that is the QR code to pay by
    "scanner_please": [
        "send ~ scanner", "have ~ scanner", "got ~ scanner", "share ~ scanner", "scanner bhej*", "scanner send*", "scanner de do", "scanner dedo", "scanner do", "scanner dijiye", "scanner hai", "scanner milega",
        "scanner pamp*", "scanner unda", "scanner undha", "scanner anup*", "scanner iruka", "scanner irukka", "scanner kalsi", "scanner kalisi", "scanner ide", "scanner ayak*", "scanner undo", "scanner path*", "scanner ahe ka", "scanner aahe ka",
        "scanner mokl*", "scanner che", "scanner ache", "scanner ase", "scanner pothi*", "just scan", "scan something", "bank transfer", "neft", "imps",
        "scan chesthe sarip*", "scan cheste sarip*", "స్కాన్ చేస్తే సరిప*",
        "स्कैनर भेज*", "स्कैनर दे*", "स्कैनर है", "स्कैनर दो", "स्कॅनर पाठ*", "स्कॅनर आहे", "ஸ்கேனர் அனுப்*", "ஸ்கேனர் இருக்*", "స్కానర్ పంప*", "స్కానర్ ఉంద*", "ಸ್ಕ್ಯಾನರ್ ಕಳ*", "ಸ್ಕ್ಯಾನರ್ ಇದ*",
        "സ്കാനർ അയ*", "സ്കാനർ ഉണ്ട*", "સ્કેનર મોકલ*", "સ્કેનર છે", "স্ক্যানার পাঠ*", "স্ক্যানার আছে", "ਸਕੈਨਰ ਭੇਜ*", "ਸਕੈਨਰ ਹੈ", "ସ୍କାନର ପଠ*", "ସ୍କାନର ଅଛି", "স্কেনাৰ পঠ*", "اسکینر بھیج*", "اسکینر ہے",
    ],
    # money that was asked for, or has gone already: no request to pay online
    "money_moved": [
        "asked", "asking", "asks", "wanted", "message", "msg", "sms", "demand*", "told me", "forced", "scam", "fraud", "already", "paid", "transferred", "deducted", "debited", "received", "credited",
        "maang*", "mang raha", "mange", "mangi", "bola", "bole", "kaha", "kat gaye", "kat gaya", "de diya", "de diye", "de chuka", "de chuki", "kar diya", "kar diye", "bhej diya", "bhej diye", "ho gaya", "chuka", "chuki",
        "मांग*", "माँग*", "बोला", "कहा", "कट गए", "कट गया", "दे दिया", "दे दिए", "कर दिया", "कर दिए", "भेज दिया", "भेज दिए", "हो गया", "मागितल*", "दिले", "केले", "केलं",
        "adig*", "kattesa*", "kattanu", "ketta*", "kettan*", "kattiten", "katiten", "అడిగ*", "కట్టేశా*", "కట్టాను", "கேட்ட*", "கட்டிட்டேன்*", "கட்டினேன்*", "அனுப்பிட்டேன்*",
        "ಕೇಳಿದ*", "ಕಟ್ಟಿದ್ದೇನೆ", "ಕಟ್ಟಿದೆ", "ചോദിച്ച*", "അടച്ചു", "માંગ*", "આપી દીધ*", "કરી દીધ*", "চেয়েছ*", "দিয়ে দিয়েছি", "দিয়েছি", "ਮੰਗ*", "ਦੇ ਦਿੱਤ*", "ମାଗ*", "ଦେଇଦେଇଛି", "বিচাৰ*", "দিলোঁ", "مانگ*", "دے دیے", "دے دیا", "کر دیا",
    ],
    # "I already paid": a claim about the order, not a wish to pay online
    "says_paid": [
        "it's a prepaid", "its a prepaid", "it's prepaid", "its prepaid", "it was prepaid", "already prepaid", "order was prepaid", "order is prepaid",
        "already paid", "paid already", "i paid", "we paid", "i've paid", "we've paid", "have paid", "had paid", "it's paid", "its paid", "is paid", "was paid",
        "payment done", "payment is done", "payment was done", "payment completed", "done the payment", "made the payment", "already done payment",
        "payment ho gaya*", "payment ho gayi*", "payment ho chuka*", "payment ho chuki*", "payment kar diya*", "payment kar di*", "payment kar chuka*",
        "payment kar chuki*", "pay kar diya*", "pay kar chuka*", "pay kar chuki*", "paise de diye*", "paise de diya*", "paisa de diya*", "paise de chuka*",
        "पेमेंट हो ग*", "पेमेंट हो चुक*", "पेमेंट कर दि*", "पेमेंट कर दी*", "पेमेंट कर चुक*", "पे कर दिया*", "पे कर चुक*", "पैसे दे दि*", "पैसे दे चुक*",
        "பணம் கட்டிட்டேன்*", "பணம் கட்டியாச்சு*", "பணம் செலுத்திவிட்டேன்*", "பேமெண்ட் பண்ணிட்டேன்*", "panam kattiten*", "panam kattitten*", "payment panniten*",
        "payment pannitten*", "pay panniten*", "pay pannitten*", "payment chesanu*", "payment chesesanu*", "pay chesanu*", "pay chesesanu*", "dabbulu kattesa*",
        "dabbulu kattanu*", "payment ayipoyindi*", "డబ్బులు కట్టేశా*", "డబ్బులు కట్టాను*", "పేమెంట్ చేసేశా*", "పేమెంట్ చేశాను*", "పేమెంట్ అయిపోయింది*",
        "ಹಣ ಕಟ್ಟಿದ್ದೇ*", "ಪೇಮೆಂಟ್ ಮಾಡಿದ್ದೇ*", "ಪೇಮೆಂಟ್ ಆಗಿದೆ*", "payment madidini*", "payment madiddene*", "പണം അടച്ചു*", "പേയ്മെന്റ് ചെയ്തു*", "payment cheythu*",
        "पैसे दिले*", "पेमेंट केलं*", "पेमेंट केले*", "पेमेंट झालं*", "payment kela*", "payment zala*", "પૈસા આપી દીધ*", "પેમેન્ટ કરી દીધ*", "પેમેન્ટ થઈ ગ*", "payment kari didh*",
        "টাকা দিয়ে দিয়েছি*", "পেমেন্ট করে দিয়েছি*", "পেমেন্ট হয়ে গেছে*", "payment kore diyechi*", "ਪੈਸੇ ਦੇ ਦਿੱਤੇ*", "ਪੇਮੈਂਟ ਕਰ ਦਿੱਤ*", "payment kar ditti*",
        "ଟଙ୍କା ଦେଇସାରିଛି*", "ପେମେଣ୍ଟ କରିସାରିଛି*", "পইচা দি দিছোঁ*", "পেমেণ্ট কৰি দিলোঁ*", "پیسے دے دیے*", "پیمنٹ کر دی*", "پیمنٹ ہو گئی*",
    ],
    # said of online buying, not a wish to pay online
    "online_shopping": ["online shopping", "online order*", "online buying", "online purchase*", "ऑनलाइन शॉपिंग*", "ऑनलाइन ऑर्डर*", "ஆன்லைன் ஷாப்பிங்*"],
    "other_links": ["location link", "map link", "maps link", "google map*", "लोकेशन लिंक", "मैप लिंक", "லொகேஷன் லிங்க்*"],
    "no_online": [
        *(f"{negative} {action}" for negative in ("don't", "do not", "never") for action in (
            "switch to prepaid", "switch ~ to prepaid", "change to prepaid", "change ~ to prepaid",
            "send ~ link", "want prepaid", "want to pay online",
        )),
        "no prepaid", "not prepaid", "prepaid mat", "prepaid nahi", "prepaid ~ nahi",
        "प्रीपेड नहीं", "प्रीपेड मत", "ऑनलाइन मत", "ப்ரீபெய்ட் வேண்டாம்*", "ப்ரீபெய்டு வேண்டாம்*",

        "no online", "not online", "don't want ~ online", "don't need ~ online", "can't ~ online", "won't ~ online",
        "don't ~ upi", "no upi", "don't want ~ scan*", "can't ~ scan*", "won't ~ scan*", "not ~ scan*", "scan nahi", "scan nhi", "scan karna nahi", "स्कैन नहीं", "स्कैन करना नहीं", "online nahi", "online mat", "online ~ nahi", "cash only", "only cash", "cash hi", "ऑनलाइन नहीं",
        "ऑनलाइन ~ नहीं", "कैश ही", "ஆன்லைன்* வேண்டாம்*", "ஆன்லைன்* ~ வேண்டாம்*", "ஆன்லைன்* ~ முடியாது*", "ஆன்லைன்* ~ தெரியாது*",
    ],
    # "yes, but ...": not a plain yes
    "pause_request": [
        "hold on", "hold off", "give me a minute", "one sec", "one second", "not yet",
        "ek minute", "ek min", "abhi nahi", "एक मिनट", "अभी नहीं", "ஒரு நிமிடம்", "காத்திருங்கள்",
    ],
    # "yes, call me first before you book it": nothing may be booked yet
    "before_booking": [
        *(f"before ~ {word}" for word in ("book", "booking", "confirm", "confirming", "schedule", "scheduling", "anything", "finalise", "finalize", "you do it", "doing it")),
        *(f"{then} {word}" for then in ("then", "after that", "and then", "then you can", "phir", "fir", "uske baad", "tab", "baad mein", "फिर", "उसके बाद", "तब")
          for word in ("book", "booking", "confirm", "schedule", "बुक", "कन्फर्म")),
        *(f"{word} {by}" for word in ("book", "booking", "confirm", "schedule")
          for by in ("karne se pehle", "karne se pahle", "karne ke pehle", "karne k pehle", "se pehle", "se pahle", "ke pehle", "panrathukku munnadi",
                     "pandrathuku munnadi", "panna munnadi", "panradhukku munnadi")),
        *(f"{word} {by}" for word in ("बुक", "बुकिंग", "कन्फर्म") for by in ("करने से पहले", "से पहले", "करने के पहले")),
        *(f"{word} {by}" for word in ("புக்", "பதிவு", "கன்ஃபர்ம்") for by in ("பண்றதுக்கு முன்*", "பண்ணுவதற்கு முன்*", "பண்ணும் முன்*", "செய்வதற்கு முன்*", "செய்யும் முன்*")),
        "அப்புறம் புக்*", "பிறகு புக்*", "பிறகு பதிவு*", "appuram book",
    ],
    "conditional": [
        "if", "unless", "but", "wait", "instead", "maybe", "except", "agar", "lekin", "ruk", "ruko", "rukiye", "shayad", "अगर",
        "लेकिन", "रुको", "रुकिए", "शायद", "ஆனால்", "ஆனா", "என்றால்", "இருந்தா", "ஒருவேளை",
    ],
}

# Words of an address, read by address.py on the message as it was typed.
CORE |= {
    "place_house": ["flat", "house", "door", "plot", "hno", "h.no", "h no", "apt", "#", "makan", "makaan", "मकान", "फ्लैट", "veetu", "veettu", "veedu", "வீட்டு", "வீடு", "பிளாட்", "கதவு"],
    "place_number": ["no.", "no", "number", "num", "नंबर", "नम्बर", "நம்பர்", "எண்"],
    # before the landmark: "near Star Bakery"
    "place_near": [
        "near to", "near by", "nearby", "near", "nr", "close to", "opposite", "landmark", "land mark", "पास में", "लैंडमार्क", "लैंड मार्क", "लैण्डमार्क",
        "लेंडमार्क", "அருகில்", "லேண்ட்மார்க்", "லேண்ட் மார்க்", "லாண்ட்மார்க்", "லேன்ட்மார்க்",
    ],
    # what a landmark is often called after: with one of these, "near the school" names a
    # landmark although every word in it is an ordinary one
    "place_sights": [
        "stand", "stop", "depot", "gym", "garden", "salon", "saloon", "parlour", "parlor", "corner", "building", "bldg", "post office", "check post", "lamp post", "checkpost", "gate", "school*",
        "college*", "hospital*", "clinic*", "temple*", "church*", "mosque*", "market*", "shop", "store", "station*", "signal", "circle", "ground", "hall",
        "tank", "tower", "office", "bank", "hotel", "police", "petrol", "medical", "medicals", "park", "junction", "crossing", "metro", "town", "mall", "atm", "bakery", "restaurant", "cafe",
        "theatre", "theater", "cinema", "pharmacy", "chemist", "dairy", "stores", "mart", "supermarket", "showroom", "tree", "bridge", "flyover", "lake", "pond", "statue", "library", "stadium",
        "hostel", "club", "centre", "center", "society", "gurudwara", "gurdwara", "dargah", "tanki", "ped", "dhaba", "bhandar", "sweets", "talkies", "pul", "murti",
        "mandir", "masjid", "dukan", "dukaan", "maidan", "nadi", "kirana", "kiraana", "chauraha", "nukkad", "thana", "adda", "aspatal", "haspatal", "bazar", "bazaar",
        "kadai", "kovil", "koil", "maram", "palli", "gudi", "badi",
        "दुकान*", "स्कूल*", "विद्यालय", "कॉलेज*", "अस्पताल*", "हॉस्पिटल*", "क्लिनिक", "दफ्तर", "दफ़्तर", "ऑफिस", "ऑफ़िस", "गेट", "स्टैंड", "स्टेशन", "अड्डा", "अड्डे",
        "बैंक", "होटल", "बाज़ार", "बाजार", "थाना", "चौराहा", "चौराहे", "मैदान", "पेड़", "बिल्डिंग", "टावर", "मंदिर", "मस्जिद", "चर्च", "गुरुद्वारा", "दरगाह", "पार्क", "मेट्रो", "मॉल", "एटीएम", "बेकरी", "रेस्टोरेंट",
        "ढाबा", "भंडार", "मेडिकल", "स्टोर", "स्टोर्स", "शोरूम", "सिनेमा", "टंकी", "पुल", "मूर्ति", "डाकघर", "मार्केट", "देऊळ", "मशीद", "शाळा", "शाळे*", "दवाखाना", "रुग्णालय",
        "பள்ளி", "பள்ளிக்கூட*", "ஸ்கூல்", "காலேஜ்", "கல்லூரி*", "மருத்துவமனை*", "ஆஸ்பத்திரி*", "கிளினிக்", "கடை", "மார்க்கெட்", "சந்தை", "கேட்", "ஸ்டாண்ட்", "ஸ்டாப்",
        "நிலையம்", "ஸ்டேஷன்", "ஆபீஸ்", "ஆபிஸ்", "பேங்க்", "வங்கி", "ஹோட்டல்", "மரம்", "ஆலமரம்", "அரசமரம்", "வேப்பமரம்", "மண்டபம்",
        "கோவில்*", "கோயில்*", "மசூதி", "சர்ச்", "தேவாலயம்", "தர்கா", "பார்க்", "பூங்கா", "மெட்ரோ", "மால்", "ஏடிஎம்", "பேக்கரி", "உணவகம்", "தியேட்டர்", "ஸ்டோர்", "ஸ்டோர்ஸ்", "மெடிக்கல்", "மெடிக்கல்ஸ்",
        "ஷோரூம்", "டேங்க்", "டவர்", "சிக்னல்", "பாலம்", "சிலை", "ஏரி", "குளம்",
        "గుడి", "ఆలయం", "మసీదు", "చర్చి", "పార్క్", "పార్కు", "మెట్రో", "మార్కెట్", "ದೇವಸ್ಥಾನ", "ಗುಡಿ", "ಮಸೀದಿ", "ಚರ್ಚ್", "ಪಾರ್ಕ್", "ಮೆಟ್ರೋ", "ಮಾರ್ಕೆಟ್", "അമ്പലം", "ക്ഷേത്രം", "പള്ളി", "പാർക്ക്", "മെട്രോ", "മാർക്കറ്റ്",
        "মন্দির", "মসজিদ", "পার্ক", "মেট্রো", "বাজার", "মন্দিৰ", "নামঘৰ", "মছজিদ", "পাৰ্ক", "বজাৰ", "મંદિર", "મસ્જિદ", "પાર્ક", "મેટ્રો", "બજાર", "ਮੰਦਰ", "ਗੁਰਦੁਆਰਾ", "ਮਸੀਤ", "ਪਾਰਕ", "ਬਾਜ਼ਾਰ",
        "ମନ୍ଦିର", "ମସଜିଦ", "ପାର୍କ", "ବଜାର", "مسجد", "مندر", "پارک", "بازار", "مارکیٹ",
        "బడి", "పాఠశాల", "స్కూల్", "కాలేజీ", "కాలేజ్", "ఆసుపత్రి", "ఆస్పత్రి", "హాస్పిటల్", "షాప్", "దుకాణం", "కొట్టు", "గేట్", "స్టాండ్", "స్టేషన్", "బ్యాంక్", "హోటల్", "ఆఫీస్",
        "ಶಾಲೆ", "ಸ್ಕೂಲ್", "ಕಾಲೇಜ್", "ಕಾಲೇಜು", "ಆಸ್ಪತ್ರೆ", "ಅಂಗಡಿ", "ಗೇಟ್", "ಸ್ಟ್ಯಾಂಡ್", "ನಿಲ್ದಾಣ", "ಸ್ಟೇಷನ್", "ಬ್ಯಾಂಕ್", "ಹೋಟೆಲ್", "ಆಫೀಸ್",
        "സ്കൂൾ", "കോളേജ്", "ആശുപത്രി", "കട", "ഗേറ്റ്", "സ്റ്റാൻഡ്", "സ്റ്റേഷൻ", "ബാങ്ക്", "ഹോട്ടൽ", "ഓഫീസ്",
        "স্কুল", "কলেজ", "হাসপাতাল", "দোকান", "গেট", "স্ট্যান্ড", "স্টেশন", "ব্যাংক", "ব্যাঙ্ক", "হোটেল", "অফিস", "বিদ্যালয়", "হাস্পতাল", "চিকিৎসালয়", "ষ্টেণ্ড", "ষ্টেচন", "বেংক", "অফিচ",
        "શાળા", "સ્કૂલ", "કોલેજ", "હોસ્પિટલ", "દવાખાનું", "દુકાન", "ગેટ", "સ્ટેન્ડ", "સ્ટેશન", "બેંક", "હોટેલ", "હોટલ", "ઓફિસ",
        "ਸਕੂਲ", "ਕਾਲਜ", "ਹਸਪਤਾਲ", "ਦੁਕਾਨ", "ਗੇਟ", "ਅੱਡਾ", "ਅੱਡੇ", "ਸਟੇਸ਼ਨ", "ਬੈਂਕ", "ਹੋਟਲ", "ਦਫ਼ਤਰ",
        "ସ୍କୁଲ", "କଲେଜ", "ହସ୍ପିଟାଲ", "ଡାକ୍ତରଖାନା", "ଦୋକାନ", "ଗେଟ", "ଷ୍ଟାଣ୍ଡ", "ଷ୍ଟେସନ", "ବ୍ୟାଙ୍କ", "ହୋଟେଲ", "ଅଫିସ",
        "اسکول", "سکول", "کالج", "ہسپتال", "اسپتال", "دکان", "گیٹ", "اڈہ", "اڈا", "اسٹیشن", "بینک", "ہوٹل", "دفتر",
    ],
    # with one of these the same words tell where the customer is, and name no landmark: "main school mein hoon"
    "place_talks": [
        "i", "i'm", "im", "we", "we're", "he", "she", "they", "you", "am", "can't", "cannot", "go", "going", "went", "gone", "come", "coming", "came", "hu", "hoon", "hun", "hoo", "hum",
        "ham", "jana", "jaana", "ja", "raha", "rahi", "rahe", "gaya", "gayi", "gaye", "aaya", "aayi", "मैं", "हम", "हूँ", "हूं", "जाना", "जा", "रहा", "रही", "रहे", "गया", "गई", "गयी",
        "गए", "आया", "kar", "karo", "kardo", "karna", "band", "closed", "open", "timing", "holiday", "which", "what", "same", "kya", "matlab", "pick", "pickup", "बंद", "कर", "करो", 
        "क्या", "मतलब", "छुट्टी", "நான்", "நாங்க", "நாங்கள்", "இருக்கேன்", "இருக்கோம்", "இருக்கிறேன்", "போறேன்", "போகணும்", "போயிருக்*", "naan", "nanga", "iruken", "irukken", "irukkom", "poren",
    ],
    # Words of a sentence. A piece with one of them and no place in it is talk, not a
    # landmark: "ok I'm thinking", "soch ke batata hu". "*unga" is an ending: karunga.
    "place_chats": [
        *"""i i'm im i'll i've i'd we we're we'll we've you you're you'll you've your they they're them them she him he's she's that's what's
        think thinking thought guess ask asking asked tell telling told said saying wait waiting lol haha hmm yep yup yeah blah if assuming unless provided agree agrees promise promised promises
        why how when what which who whom whose does doesn't doesnt don't dont did didn't didnt was wasn't were weren't will won't wont can can't cant cannot could couldn't would wouldn't should shouldn't might must
        want wants need needs have has had haven't hasn't waive because maybe but then about already later anyway hurry nothing nobody anything something everything everyone anyone someone
        know knows remember forgot understand send sending bring driving speaking colleague husband wife poem joke problem problems issue issues voucher order parcel package awb
        mai maine mujhe mujhse mujhko muje humein hame hamein hamko humko humne aap aapko aapne aapka tum tumhe tumko tu tune usne unhone usko unko isko
        kya kyu kyun kyon kaise kab kahan kidhar kaun kaunsa konsa kitna kitne kitni agar lekin magar kyunki
        hu hun hoon hoo tha thi raha rahe rahi gaya gaye gayi hoga hogi hota hoti chahiye chahie chaiye sakta sakti sakte nahi nahin nhi
        karta karti karte karke karlo kardo karna kardena dunga dungi denge doonga doongi lunga lungi loonga loongi lenge
        batata batati batate batao batana bataya bataiye batayega bola boli bolo bolna bolta bolti bolega bolegi boliye soch socho sochke sochkar sochta sochti sochna
        dekh dekho dekhke dekhkar dekhta dekhti dekhte dekhna pooch puch poochh puchta puchti poochta poochti puchke poochke puchna poochna poochlo
        bhejta bhejti bhejte milega milegi milta aata aati aate aaya aayi aayega aayegi jaata jaati jata jati jayega jayegi ruko rukiye rukna suno suniye
        jaldi abhi baad thodi thoda der baat maalum malum yaad jaante jante khaas khas paisa paise paisey"""
        .split(), "bata do", "bata dena", "bata de", "go ahead", "this is", "it is me", "near me", "near us", "mere paas", "hamare paas", "मेरे पास", "हमारे पास",
        "*unga", "*ungi", "*enge", "*iyega",
        *"""मैं मैंने हम हमने हूँ हूं हुँ हु आप आपको आपने तुम तुमको तूने मुझे मुझसे मुझको हमें हमको उसने उसको उसे उन्होंने उनको क्या क्यों क्यूँ क्यूं कैसे कब कौन कौनसा कितना कितनी कितने कहाँ कहां अगर लेकिन मगर क्योंकि
        था थी थे रहा रही रहे गया गई गयी गए गये होता होती होते चाहिए चाहिये सकता सकती सकते नहीं नही चुका चुकी चुके करता करती करते करके करना दूँगा दूंगा दूँगी दूंगी लूँ लूं लूँगा लूंगा
        बताता बताती बताते बताओ बताइए बताना बताया सोच सोचकर सोचता सोचती पूछ पूछकर पूछता पूछती पूछते देखता देखती देखते देखकर देखो देखिए भेजता भेजती भेजते बोला बोली बोलो बोलेगा बोलेगी मिलेगा मिलेगी आता आती आते आया आई
        रुको रुकिए रुकिये सुनो सुनिए सुनिये जल्दी अभी बाद थोड़ी थोड़ा देर याद मालूम जानता जानती जानते खास ज़रूरत जरूरत पैसे पैसा लौटाओ""".split(),
        "*ूँगा", "*ूंगा", "*ूँगी", "*ूंगी", "*ऊँगा", "*ऊंगा", "*ऊँगी", "*ऊंगी", "*ेंगे", "*एंगे", "*एँगे",
        *"""நான் நாங்க நாங்கள் நீங்க நீங்கள் எனக்கு எங்களுக்கு உங்களுக்கு என்ன என்னை ஏன் எதுக்கு எப்படி எப்போ எப்ப எப்போது யாரு யார் எவ்வளவு இப்போ இப்ப அப்புறம் பிறகு கொஞ்சம் கொஞ்ச நேரம் நேரத்துல சீக்கிரம்
        ஏற்கனவே தெரியல தெரியலை தெரியாது தெரியும் தெரியுமா இல்ல இல்லை இல்லைங்க இல்லீங்க இல்லையா எதுவும் ஒண்ணும் வேணும் வேண்டாம் வரேன் தரேன் வாங்க போங்க வரலாம் பாக்கலாம் பார்க்கலாம் காசு அதுவே அதுதான் வெளியூர்ல வெளியூரில் ஊர்ல எத்தனை தடவ தடவை நீங்களே சொல்றது""".split(),
        "யோசி*", "கேக்கு*", "கேட்டு*", "*றேன்", "*ட்டேன்", "*க்கேன்", "*ந்தேன்", "*ச்சேன்", "*ப்பேன்", "*வேன்", "*ட்டோம்", "*றோம்", "*க்கோம்", "*வோம்", "*ுங்க", "*ோங்க", "*ணும்", "*ச்சு", "*டலாம்", "*ணலாம்",
        *"""naan nan naanga nanga neenga ninga enakku enaku ungalukku yen enna epdi eppadi eppo eppa yaaru yaru evlo ivlo ippo ippa apram appuram aprom konjam seekiram sikiram yerkanave
        theriyala teriyala theriyathu theriyum theriyuma illa illai illaya yosi yosichu yosikiren solren solluren sollren soldren sollunga sollitten sollu kekkuren kekkanum kekanum kekren
        paakalam pakalam paakkalam parkalam paarkalam varen varren vanga vaanga varuven irunga irukken iruken iruppen irukkom anupuren anuppuren anupren anupunga pannunga pannuren panren kasu poitaru poiduchu maariduchu maaridichu""".split(),
        *"""నేను మేము మీరు నాకు మాకు మీకు ఎందుకు ఎప్పుడు ఎలా ఏంటి ఏమిటి ఎవరు తర్వాత ఆలోచించి అడిగి అడగాలి చెప్తా చెప్తాను చెప్తాం చెప్పండి చూద్దాం చూస్తా వస్తా ఉంటా లేదు nenu memu meeru naaku naku maku enduku eppudu
        chepta cheptha cheptanu chepthanu cheptham cheppandi chuddam choodam chusta alochista alochistanu alochinchi vasta vastha vasthe vaste vastanu unta untanu undandi undanu adagali adigi tarvata tarvatha saripotunda ledu vellipoyadu""".split(),
        "*స్తాను", "*స్తాం", "*న్నాను", "*న్నాం", "*ద్దాం",
        *"""ನಾನು ನಾವು ನೀವು ನನಗೆ ನಮಗೆ ಯಾಕೆ ಯಾವಾಗ ಹೇಗೆ ಏನು ಯಾರು ಆಮೇಲೆ ಯೋಚಿಸಿ ಹೇಳಿ ಕೇಳಿ ಕೇಳಬೇಕು ನೋಡೋಣ ಇಲ್ಲ ಇರಲ್ಲ naanu naavu neevu nanage yaake yavaga hege amele yochisi yochistini heltini helthini nodona nodtini
        keltini madtini bartini barthini irtini irthini""".split(),
        "*ತೀನಿ", "*ತ್ತೇನೆ", "*ದ್ದೇನೆ", "*ದ್ದೀನಿ", "*ಬೇಕು", "*ೋಣ",
        *"""ഞാൻ ഞങ്ങൾ നിങ്ങൾ എനിക്ക് എന്തിന് എപ്പോൾ എങ്ങനെ പിന്നെ ആലോചിച്ചു ആലോചിച്ച് ആലോചിക്കട്ടെ പറയാം നോക്കാം ചെയ്യാം വരാം തരാം ചോദിക്കാം ചോദിക്കണം ഉണ്ടാകും ഉണ്ടാവും ഇല്ല njan njangal ningal enikku pinne parayam nokkam
        cheyyam cheyyu alochichu alochikkam chodikkam chodikkanam undakum undavum varu""".split(),
        *"""मी आम्ही तुम्ही मला आम्हाला बघतो बघते सांगतो सांगते विचारतो विचारते करतो पाठवतो पाठवते येतो येते जातो असेन सांगेन करेन कधी कसे कसं काय कोण नंतर नाही माहित माहीत बाहेरगावी गावात गावी baghto baghte bagh sangto sangte
        vicharto vicharte asen sangen amhi tumhi kadhi kara mahit""".split(),
        *"""હું અમે તમે મને અમને કહીશ કહું હોઈશ કરીશ આવીશ મોકલીશ પૂછીશ પૂછીને પૂછી વિચારીને વિચારી કેમ ક્યારે શું પછી ચોક્કસ નથી ame tame kahish karish hoish vicharine puchine kyare pachi pachhi""".split(),
        *"""আমি আমরা আপনি আপনারা তুমি আমাকে থাকব থাকবো বলব বলবো করব করবো জানাব জানাবো দেখব দেখি আসব ভেবে জিজ্ঞেস কেন কখন কিভাবে পরে বলছি দেখছি করছি বাজাব ami amra apni apnara tumi bolchi dekhchi bolbo korbo janabo thakbo dekhi bhebe keno kokhon pore""".split(),
        *"""মই আপুনি থাকিম সুধি সুধিম কম জনাম পঠিয়াম চাওঁ জানো ভাবি কিয় কেতিয়া কেনেকৈ বজাব আছিল moi apuni thakim janam sudhi kio ketia poisa""".split(),
        *"""ਮੈਂ ਅਸੀਂ ਤੁਸੀਂ ਮੈਨੂੰ ਸਾਨੂੰ ਦੱਸਦਾ ਦੱਸਦੀ ਦੇਖਦੇ ਦੇਖਦਾ ਦੇਖਦੀ ਸੋਚ ਪੁੱਛ ਕਿਉਂ ਕਦੋਂ ਕਿਵੇਂ ਕੌਣ ਬਾਅਦ ਭੇਜ ਭੇਜੋ ਰਿਹਾ ਰਹੀ ਰਹੇ ਜਾ ਨਹੀਂ mainu assi asi tusi dassanga dassangi dasda dasdi dekhde dekhda kiven""".split(),
        "*ਾਂਗਾ", "*ਾਂਗੀ", "*ਾਂਗੇ",
        *"""ମୁଁ ଆମେ ଆପଣ ମୋତେ କହିବି ଜଣାଇବି ଦେଖିବା କରିବି ପଠାଇବି ଯାଉଛି ଜାଣିଛି ଭାବି ପଚାରି କାହିଁକି କେବେ ନାହିଁ mun kahibi janeibi dekhiba karibi pathaibi""".split(),
        *"""ہم آپ مجھے مجھ بتاتا بتاتی بتاؤں سوچ پوچھ دیکھ دیکھتے دیکھتا دیکھتی معلوم کیوں کب کیسے کون کیا رہا رہی رہے گا گی گے نہیں""".split(),
    ],
    # words that announce an address: "my new address is 12 MG Road", "we live at 12 MG Road"
    "place_address": [
        "address", "adress", "addres", "addr", "location", "pata", "patta", "mukavari", "mugavari", "vilasam", "पता", "पते", "एड्रेस", "अड्रेस", "ऐड्रेस", "முகவரி", "அட்ரஸ்", "அட்ரெஸ்",
        "விலாசம்",
    ],
    "place_announces": [
        "redirect", "reroute", "forward", "transfer", "ship", "drop", "visit",
        "live", "living", "stay", "staying", "reside", "residing", "shifted", "moved", "relocated", "deliver", "send", "reach", "use", "bhejo", "bhej", "bhejna", "bhejiye",
        "भेजो", "भेजना", "भेजिए", "भेजिएगा", "அனுப்புங்க", "அனுப்பு", "write", "note", "update", "likho", "likhiye", "likhna", "लिखो", "लिखिए", "लिखें", "लिखना", "नोट", "अपडेट",
        "எழுதுங்க", "எழுதிக்கோங்க", "எழுதிக்கங்க", "eluthunga", "podunga", "போடுங்க",
    ],
    # what may stand between such a word and the address, or in front of it
    "place_says": [
        "is", "are", "was", "should", "be", "will", "to", "at", "in", "on", "into", "as", "follows", "below", "now", "the", "this", "that", "that's", "thats", "it", "it's", "its", "here", "here's", "heres", "please",
        "hai", "he", "h", "hain", "ye", "yeh", "yah", "yahan", "par", "pe", "me", "mein", "ab", "है", "हैं", "ये", "यह", "यहाँ", "यहां", "पर", "में", "अब", "இது", "இதுதான்", "இப்போ",
        "down", "karo", "kar", "karna", "kare", "karen", "kijiye", "do", "dijiye", "dena", "करो", "कर", "करें", "करना", "कीजिए", "दो", "दें", "दीजिए", "பண்ணுங்க", "pannunga",
    ],
    # the other words that lead to a house number: "so 12, Rose Lane", "ye lo 12, Rose Lane"
    "place_leads": [
        # a time: "kal shaam ko 14, Rose Lane"
        "ko", "को", "shaam", "sham", "subah", "dopahar", "dopeher", "kal", "parso", "aaj", "morning", "afternoon", "evening", "tomorrow", "today", "शाम", "सुबह", "दोपहर", "कल", "परसों", "आज",
        "சாயங்காலம்", "சாயந்திரம்", "மாலை", "காலை", "காலைல", "மதியம்", "நாளைக்கு", "நாளை", "இன்னைக்கு",
        "திங்கட்கிழமை", "செவ்வாய்க்கிழமை", "செவ்வாய்கிழமை", "புதன்கிழமை", "வியாழக்கிழமை", "வெள்ளிக்கிழமை", "சனிக்கிழமை", "ஞாயிற்றுக்கிழமை", "kaalaila", "saayangaalam", "sayangalam", "naalaiku",
        # what is sent, and to whom: "isko 14, Rose Lane pe bhej do"
        "isko", "ise", "isse", "usko", "use", "mujhe", "hame", "humein", "hume", "log", "abhi", "lekin", "kripya", "currently", "but", "इसको", "इसे", "उसको", "उसे", "मुझे", "हमें", "अभी", "लेकिन",
        "இத", "இதை", "பார்சல", "ஆர்டர", "ஆர்டரை", "ஆனா", "ஆனால்", "ப்ளீஸ்", "செய்து", "aana", "itha", "idha",
        "so", "actually", "think", "just", "new", "put", "bro", "come", "one", "add", "addr", "ad", "adr", "adress", "address", "correct", "right", "lo", "raha", "rahe", "naya", "nayi", "sahi",
        "लो", "रहा", "रहे", "नया", "नई", "सही", "இதோ", "சரியானது", "sariyanadhu", "sariyanathu", "you", "aap", "tum", "आप", "तुम", "நீங்க", "நீங்கள்", "neenga",
        "parcel", "package", "order", "delivery", "saman", "samaan", "पार्सल", "ऑर्डर", "सामान", "डिलीवरी", "பார்சல்", "பார்சலை", "ஆர்டர்", "ஆர்டரை", "டெலிவரி",
    ],
    # said before the new address: when they moved, that it changed, that it was wrong
    "place_when": [
        "change", "changed", "wrong", "galat", "badal*", "गलत", "ग़लत", "बदल*", "மாத்த*", "மாற்ற*", "மாறி*", "தப்ப*", "தவற*", "week", "month", "year", "yesterday", "today", "recently", "now", "days", "hafte", "mahine", "saal", "kal", "aaj", "abhi", "हफ्ते", "हफ़्ते", "महीने", "साल", "कल", "आज", "अभी",
        "வாரம்", "மாசம்", "மாதம்", "வருஷம்", "நேத்து", "நேற்று", "இன்னைக்கு", "இப்போ", "இப்ப",
    ],
    # an address of the past: "I used to live at 12 MG Road, now 21, Rose Lane". "Old" alone may be a name: Old Airport Road
    "place_before": [
        "old address", "old place", "old house", "old home", "old flat", "old one", "old location", "earlier", "previous", "previously", "used to", "was",
        "purana address", "purana pata", "purana ghar", "purana makan", "purana makaan", "purana flat", "purana wala", "tha", "thi", "pe the", "par the", "me the", "mein the",
        "rehte the", "rahte the", "पुराना पता", "पुराना एड्रेस", "पुराना घर", "पुराना मकान", "पुराना फ्लैट", "पुराना वाला", "था", "थी", "थे",
        "பழைய முகவரி", "பழைய அட்ரஸ்", "பழைய வீடு", "pazhaya address", "pazhaya veedu", "இருந்தோம்", "இருந்தேன்", "irundhom", "irunthom", "irundhen", "irunthen",
    ],
    # who speaks, and politeness: "bhai mera ghar B-14 Shanti Nagar", "हम बी-14 में रहते हैं"
    "place_speaks": [
        "i", "i'm", "im", "we", "we're", "my", "our", "mera", "meri", "mere", "hamara", "hamari", "hamare", "mai", "hum", "ham", "bhai", "bhaiya", "bhaiyya", "sir", "madam", "mam", "ma'am", "ji", "hi", "hii",
        "hello", "hey", "please", "plz", "pls", "kindly", "ok", "okay", "yes", "haan", "ha", "no", "sorry", "ghar", "home", "मेरा", "मेरी", "मेरे", "हमारा", "हमारी", "हमारे", "मैं", "हम",
        "भाई", "भैया", "जी", "नमस्ते", "हैलो", "कृपया", "हाँ", "हां", "सॉरी", "घर", "என்", "என்னோட", "எங்க", "எங்கள்", "நான்", "நாங்க", "நாங்கள்", "சார்", "மேடம்", "வணக்கம்", "en", "ennoda",
        "enga", "naan", "nanga", "anna", "veedu", "வீடு", "சரியான", "புது", "புதிய", "sariyana", "pudhu", "puthu",
    ],
    # behind an address: "14, Rose Lane pe chahiye"
    "place_asks": [
        "chahiye", "chahie", "chaiye", "de do", "dedo", "de dena", "de dijiye", "laao", "lao", "le aao", "le aana", "aa jao", "aajao", "aa jana", "aajana", "pahuncha do", "pahucha do", "pahuncha dena",
        "चाहिए", "दे दो", "दे देना", "दे दीजिए", "ले आओ", "ले आना", "आ जाओ", "आ जाना", "पहुँचा दो", "पहुंचा दो", "पहुँचा देना", "வேணும்", "குடுங்க", "கொடுங்க", "கொண்டு வாங்க", "வாங்க",
    ],
    # behind an address: "Shanti Nagar me rehte hain", "சாந்தி நகர்ல இருக்கேன்"
    "place_lives": [
        "rehta", "rehti", "rehte", "rahta", "rahti", "rahte", "रहता", "रहती", "रहते", "இருக்கேன்", "இருக்கோம்", "இருக்கிறேன்", "இருக்கிறோம்", "வசிக்கிறேன்", "வசிக்கிறோம்", "irukken",
        "iruken", "irukkom", "irukom",
    ],
    # the word itself, in every script: with it, a landmark is added to the address on the order
    "place_landmark": [
        "landmark*", "land mark*", "लैंडमार्क*", "लैंड मार्क*", "लँडमार्क*", "लॅंडमार्क*", "லேண்ட்மார்க்*", "லேண்ட் மார்க்*", "ల్యాండ్‌మార్క్*", "ల్యాండ్ మార్క్*",
        "ಲ್ಯಾಂಡ್‌ಮಾರ್ಕ್*", "ಲ್ಯಾಂಡ್ ಮಾರ್ಕ್*", "ലാൻഡ്മാർക്ക്*", "ലാൻഡ് മാർക്ക്*", "ল্যান্ডমার্ক*", "লেণ্ডমাৰ্ক*", "લેન્ડમાર્ક*", "લૅન્ડમાર્ક*", "ਲੈਂਡਮਾਰਕ*", "ଲ୍ୟାଣ୍ଡମାର୍କ*",
        "ଲ୍ୟାଣ୍ଡ ମାର୍କ*", "لینڈ مارک", "لینڈمارک",
    ],
    # after the landmark: "Star Bakery ke paas"
    "place_beside": [
        "ke paas", "ke pas", "ke pass", "ke aas paas", "ke aaspaas", "ke nazdeek", "ke nazdik", "ke najdeek", "ke najdik", "ke kareeb",
        "ke karib", "ke qareeb", "के पास", "के आस पास", "के आसपास", "के नज़दीक", "के नजदीक", "के करीब", "के क़रीब", "के निकट",
        "அருகில்", "அருகே", "பக்கத்தில்", "பக்கத்துல", "கிட்ட", "pakkathula", "pakkathil", "pakkathile", "arugil", "aruge", "kitta",
    ],
    # The same for any other side: "opposite" and "behind" tell the courier where
    # to look, so they stay in the landmark. Several also mean "before" or "after"
    # an hour, which is why only address.py reads these lists.
    "place_by": [
        "opposite to", "opposite", "opp to", "opp", "behind", "back side of", "backside of", "beside", "besides", "next to", "next door to",
        "in front of", "infront of", "adjacent to", "adjoining", "attached to", "facing", "across from", "above", "below", "between",
        "just before", "just after", "before", "after", "by the",
    ],
    "place_side": [
        "ke saamne", "ke samne", "ke saamney", "ke samney", "ke peeche", "ke peechhe", "ke piche", "ke pichhe", "ke pichey", "ke bagal mein",
        "ke bagal me", "ki bagal mein", "ke bagal", "ke side mein", "ke side me", "ke baju mein", "ke baju me", "ke aage", "ke upar", "ke uper",
        "ke neeche", "ke niche", "ke saath", "ke sath", "के सामने", "के पीछे", "के बगल में", "की बगल में", "के बगल", "के बाजू में", "के आगे",
        "के ऊपर", "के उपर", "के नीचे", "के बराबर में", "के साथ", "सामने", "எதிரில்", "எதிரே", "எதிர்ப்புறம்", "எதிர்ல", "எதிர்", "பின்னால்",
        "பின்னாடி", "பின்புறம்", "முன்னால்", "முன்னாடி", "மேலே", "கீழே", "ethiril", "edhiril", "ethirla", "edhirla", "ethire", "edhire",
        "pinnadi", "pinnaadi", "pinnala", "munnadi", "munnaadi", "munnala",
    ],
    # may stand inside them: "ke theek saamne", "right opposite"
    "place_very": ["theek", "thik", "bilkul", "ekdum", "just", "right", "exactly", "directly", "immediately", "ठीक", "बिल्कुल", "बिलकुल", "एकदम"],
    "place_words": [
        "flat", "house", "h.no", "hno", "h no", "plot", "door", "block", "blk", "sector", "sec", "phase", "floor", "tower", "wing",
        "apartment", "apartments", "apt", "society", "colony", "nagar", "layout", "road", "rd", "street", "st", "lane", "marg", "chowk",
        "cross", "main", "near", "opposite", "opp", "behind", "landmark", "village", "metro", "park", "market", "temple", "school",
        "hospital", "ke paas", "ke pas", "gali", "mohalla", "sadak", "मकान", "फ्लैट", "गली*", "रोड*", "मार्ग", "नगर*", "कॉलोनी",
        "सेक्टर", "पास", "सामने", "मंजिल", "मंज़िल", "ब्लॉक", "लेन", "मेट्रो", "पार्क", "मंदिर", "मोहल्ला", "வீடு", "வீட்டு", "பிளாட்*",
        "தெரு*", "சாலை*", "ரோடு*", "நகர்*", "காலனி*", "அருகில்", "பக்கத்தில்", "பக்கத்துல", "மாடி*", "லேன்*", "மெட்ரோ*", "பார்க்*", "கோவில்*",
    ],
    # ends the street part when nobody typed a comma: "flat 7 rose lane | star bakery ke paas"
    "place_street": [
        "road", "rd", "street", "st", "lane", "marg", "nagar", "colony", "society", "apartment", "apartments", "apt", "layout", "sector",
        "phase", "block", "floor", "cross", "main", "gali", "mohalla", "chowk", "रोड", "लेन", "स्ट्रीट", "मार्ग", "नगर", "कॉलोनी", "कॉलनी",
        "अपार्टमेंट*", "सोसायटी", "सोसाइटी", "गली", "गल्ली", "मंजिल", "मंज़िल", "मजला", "ब्लॉक", "सेक्टर", "ரோடு", "சாலை", "தெரு", "நகர்", "லேன்",
        "மாடி", "அபார்ட்மெண்ட*", "அபார்ட்மென்ட*", "రోడ్", "రోడ్డు", "వీధి", "నగర్", "కాలనీ", "లేన్", "అపార్ట్*", "ರಸ್ತೆ", "ರೋಡ್", "ಬೀದಿ", "ನಗರ", "ಕ್ರಾಸ್",
        "ಮೇನ್", "ಅಪಾರ್ಟ್*", "റോഡ്", "തെരുവ്", "നഗർ", "കോളനി", "ലെയിൻ", "അപ്പാർട്ട്*", "রোড", "রাস্তা", "লেন", "গলি", "নগর", "কলোনি",
        "অ্যাপার্টমেন্ট*", "રોડ", "શેરી", "ગલી", "નગર", "સોસાયટી", "એપાર્ટમેન્ટ*", "ਰੋਡ", "ਗਲੀ", "ਨਗਰ", "ਕਲੋਨੀ", "ਅਪਾਰਟਮੈਂਟ*", "ରୋଡ", "ଗଳି", "ନଗର",
        "ଆପାର୍ଟମେଣ୍ଟ*", "ৰোড", "পথ", "নগৰ", "এপাৰ্টমেণ্ট*", "روڈ", "گلی", "نگر", "کالونی", "اپارٹمنٹ*",
        "ஸ்ட்ரீட்", "காலனி", "స్ట్రీట్", "గల్లీ", "ಲೇನ್", "ಸ್ಟ್ರೀಟ್", "ಕಾಲೋನಿ", "ಕಾಲೊನಿ", "ಲೇಔಟ್", "ലെയ്ൻ", "ലൈൻ", "സ്ട്രീറ്റ്", "স্ট্রিট", "সরণি",
        "લેન", "સ્ટ્રીટ", "કોલોની", "માર્ગ", "ਲੇਨ", "ਸਟਰੀਟ", "ਸਟ੍ਰੀਟ", "ਮਾਰਗ", "ଲେନ", "ଲେନ୍", "ରୋଡ୍", "ଷ୍ଟ୍ରିଟ", "ଷ୍ଟ୍ରିଟ୍", "କଲୋନୀ", "ମାର୍ଗ", "ସାହି",
        "ষ্ট্ৰীট", "কলনি", "لین", "اسٹریٹ", "سٹریٹ", "مارگ", "محلہ",
    ],
    "place_home": ["घर"],  # Roman "ghar" is not here: "ghar pe cash nahi"
    "place_pin": ["pin code", "pincode", "pin", "पिन कोड", "पिनकोड", "पिन", "பின் கோடு", "பின்கோடு", "பின்கோட்", "பின்"],
    "place_not": [
        "cash", "pay", "paid", "paying", "payment", "online", "upi", "link", "otp", "cvv", "card", "refund", "cod", "paisa", "paise",
        "rupee", "rupees", "tareekh", "tarikh", "date", "subah", "shaam", "sham", "dopahar", "morning", "evening", "afternoon",
        "tonight", "tomorrow", "today", "kal", "aaj", "parso", "deliver", "delivery", "bhejna", "bhejo", "bhej", "send", "slot",
        "baje", "courier", "call", "phone", "called", "wait", "late", "कैश", "नकद", "पेमेंट", "भुगतान", "लिंक", "ओटीपी", "कल", "आज", "परसों",
        "सुबह", "शाम", "दोपहर", "डिलीवरी", "भेजना", "भेज", "भेजो", "कूरियर", "फोन", "फ़ोन", "நாளை*", "இன்று*", "காலை*", "மாலை*",
        "மதியம்*", "டெலிவரி*", "அனுப்ப*", "கூரியர்*", "போன்*", "பணம்*", "பேமெண்ட்*", "லிங்க்*",
    ],
    # said around an address: "oh sorry, flat 12B hai"
    "place_aside": ["oh", "ok", "okay", "sorry", "acha", "accha", "haan", "ha", "ji", "yes", "arre", "अरे", "अच्छा", "सॉरी",
                    "ओह", "ओहो", "oho", "माफ़ कीजिए", "மன்னிக்கவும்", "சரி", "ஓ", "ஓஹோ", "அடடா", "ஐயோ", "சாரி", "sure", "हाँ", "हां", "ஆமா", "ஆமாம்", "ஆம்"],
    "place_is": ["hai", "he", "h", "है", "ஆகும்"],
    # the first sentence only says that the address is wrong
    "place_wrong": ["address", "galat", "missing", "गलत", "ग़लत", "தவறு", "தப்பு", "தப்பா*", "தவறா*"],
    # which of two PIN codes is meant: "500085 galat hai, 500081", "411014 not 411015"
    "pin_is_wrong": [  # after the code
        "தப்பா*", "தவறா*",
        "wrong", "incorrect", "not correct", "not right", "galat", "galt", "गलत", "ग़लत", "தவறு*", "தப்பு*", "thappu", "thavaru", "తప్పు*", "tappu", "ತಪ್ಪು*", "തെറ്റ*", "thettu", "ভুল", "bhul", "ভুল*", "ভুলটো",
        "चुकीच*", "चूक", "chukicha", "ખોટ*", "khoto", "ਗਲਤ", "ଭୁଲ", "غلط", "गलती",
    ],
    "pin_is_not": [  # after the code, with another code in the message
        "old", "purana", "purani", "पुराना", "पुरानी", "பழைய", "no", "nope", "sorry", "oops", "i mean", "actually", "correction", "to", "nahi", "nahin", "nhi", "nai", "ki jagah", "ke badle",
        "ki bajaye", "ke bajaye", "ko", "matlab", "नहीं", "नही", "की जगह", "के बदले", "की बजाय", "को", "मतलब", "இல்ல*", "அல்ல*",
        "பதிலா*", "illa", "illai", "alla", "కాదు", "kaadu", "kadu", "ಅಲ್ಲ", "അല്ല", "না", "নয়", "নহয়", "noy", "nahay", "नाही", "नको", "nahi hai",
        "નહીં", "નહિ", "નથી", "nathi", "ਨਹੀਂ", "ନୁହେଁ", "ନୁହେ", "nuhe", "نہیں", "होइन", "hoina",
    ],
    "place_unit": [  # what else has a number in an address
        "sector", "sec", "block", "tower", "building", "wing", "phase", "gali", "lane", "ward", "cross", "stage", "street", "room", "shop", "unit", "villa",
        "bungalow", "office", "quarter", "pocket", "gate", "floor", "सेक्टर", "ब्लॉक", "टावर", "बिल्डिंग", "गली", "दुकान", "कमरा", "பிளாக்", "செக்டர்", "டவர்", "கடை", "ரூம்",
    ],
    "place_not_it": [  # behind a house number: "203 nahi 302", "203 ki jagah 302"
        "nahi", "nahin", "nhi", "nai", "ki jagah", "ke jagah", "ke badle", "ki bajaye", "ke bajaye", "नहीं", "नही", "की जगह", "के बदले", "की बजाय", "के बजाय",
        "இல்ல*", "அல்ல*", "பதிலா*", "illa", "illai", "alla", "కాదు", "kaadu", "kadu", "ಅಲ್ಲ", "അല്ല", "না", "নয়", "নহয়", "noy", "nahay",
        "नाही", "નહીં", "નહિ", "નથી", "nathi", "ਨਹੀਂ", "ନୁହେଁ", "ନୁହେ", "nuhe", "نہیں",
    ],
    "pin_not_this": [  # before the code
        "not", "isn't", "instead of", "rather than", "from", "wrong", "incorrect", "old", "earlier", "previous", "previously", "galat",
        "purana", "pehle", "गलत", "पुराना", "पहले",
    ],
    "pin_is_right": ["correct", "right", "new", "actual", "sahi", "naya", "सही", "नया", "சரியான*", "சரி*", "புது*", "sari", "sariyana", "సరైన*", "ಸರಿ*", "ശരി*", "ঠিক*", "সঠিক", "बरोबर", "સાચો", "ਸਹੀ", "ଠିକ୍", "صحیح"],
    # leads into a phone number: "call me on", "mera number hai"
    "place_phone": [
        "call me", "call", "on", "at", "whatsapp", "my", "mera", "meri", "phone", "mobile", "contact", "number", "no", "num", "is",
        "hai", "मेरा", "मेरी", "फोन", "फ़ोन", "मोबाइल", "नंबर", "नम्बर", "है", "என்", "எனது", "போன்", "நம்பர்", "எண்",
    ],
}

# What may stand beside a yes without taking anything back. consent.py agrees to
# a change only when every word of the message is a yes, one of these, or the
# change itself, so a word goes in here only when it can mean nothing else.
CORE |= {
    "beside_yes": [
        "it", "it's", "its", "that", "that's", "thats", "these", "those", "one", "a", "an", "with", "and", "then", "too", "also",
        "very", "much", "just", "my side", "from my side", "good", "great", "nice", "cool", "super", "excellent", "awesome",
        "wonderful", "lovely", "all good", "alright", "all right", "agree", "accept", "approve", "approved", "accepted", "proceed", "please do",
        "go", "ahead", "carry on", "continue", "exactly", "for sure", "sure thing", "do that", "do so", "do this", "do the same", "will do",
        "do the needful", "needful", "kindly", "pls", "plz", "please", "to it", "by me", "for me", "with me", "for us", "with us",
        "i agree", "i confirm", "i accept", "i approve", "i'm ok", "i am ok", "i'm okay", "i am okay", "i'm fine", "i am fine",
        "i'm good", "i am good", "i'm sure", "i am sure", "i'm happy with", "i am happy with", "we agree", "we confirm", "we are ok",
        "i'm confirming", "i am confirming", "i do", "you can", "you may", "you can go ahead", "you may go ahead", "you may proceed",
        "can proceed", "same", "as it is", "as is", "as discussed", "as you said", "as mentioned", "of", "works", "fine with", "ok with",
        "would be", "should be fine", "should be ok", "suits me", "suits us", "deal", "why not", "yes i am", "my answer is", "is my answer",
        "hai", "h", "he", "hain", "ho jayega", "ho jaega", "ho jayegi", "hoga", "rahega", "rahegi", "theek", "thik", "sab", "sab theek", "aage badho",
        "aage badhiye", "mere liye", "meri taraf se", "humari taraf se", "mujhe manzoor", "mujhe manjoor", "ji", "toh", "wahi",
        "yahi", "ye", "yeh", "isi", "usi", "waise hi", "aise hi", "kar sakte", "kar sakte ho", "kar sakte hain", "bhaiya", "badhiya",
        "है", "हैं", "रहेगा", "रहेगी", "हो जाएगा", "हो जायेगा", "सब", "आगे बढ़ो", "आगे बढ़िए", "मेरी तरफ से", "मुझे मंजूर", "मुझे मंज़ूर", "वही",
        "यही", "यह", "ये", "वैसे ही", "ऐसे ही", "कर सकते हैं", "कर सकते हो", "बढ़िया", "तो", 
        "அப்படியே*", "அதே", "அது*", "இது*", "தான்*", "நல்லது*", "நல்லா இருக்கு*", "எனக்கு", "எனக்கு ஓகே", "எல்லாம்", "ரொம்ப", "appadiye", "athe", "adhe",
        "atha", "thaan", "dhaan", "than", "nga", "romba", "nallathu",
        "😊", "🙂", "😀", "😃", "😄", "😁", "❤", "💯", "👏", "🎉", "🤝", "👋", "💐", "🌹", "😍", "🫡", "🙌", "☑", "✔",
        "so much", "a lot", "aap kar sakte", "ekdum", "ek dum", "एकदम", "fine by me", "for me", "for us",
        "perfectly", "you are right", "you're right", "totally", "completely",
        "will work", "that will work", "that works", "all set", "let's do it", "let's do that", "lets do it", "let's go with that", "lets go with that", "let's go with it", "lock it in", "lock it",
        "appreciate it", "appreciated", "really", "at all",
    ],
    # to "Book Friday, evening?"
    "beside_booking": [
        "at that time", "for that time", "that time", "on time", "in time", "then",
        "i'll be home", "i will be home", "i'll be at home", "i will be at home", "i am home then", "i'll be there", "i will be there",
        "i'll be available", "i will be available", "i am available", "i'm available", "available", "i will be free", "i'll be free", "we will be home",
        "we'll be home", "someone will be home", "someone will be there", "i'll take it then", "i will take it then", "i will receive it",
        "i'll receive it", "i will collect it", "i'll collect it", "i will take it", "i'll take it", "works", "suits", "convenient", "suitable",
        "don't be late", "don't forget", "don't delay", "don't miss", "same day", "give it to him", "give it to her", "give it to them", "same time", "same slot", "to my home", "to my house",
        "ghar pe rahunga", "ghar pe rahungi", "ghar par rahunga", "ghar par rahungi", "ghar pe hu", "main ghar pe rahunga", "main ghar pe hi rahunga", "main ghar pe hi rahungi", "main ghar pe honga", "main ghar pe hoon",  "main ghar pe rahungi",
        "main ghar par rahunga", "main ghar par rahungi", "ghar pe hi rahunga", "ghar pe hi rahungi", "ghar pe honge", "ghar pe rahenge",
        "le lunga", "le lungi", "le lenge", "le loonga", "le loongi", "main le lunga", "main le lungi", "us din", "usi din", "us time", "usi time",
        "us waqt", "tab", "tabhi", "aa jao", "aa jaiye", "aa jana", "aa jaana", "aajao", "aa sakte ho", "aa sakte hain", "bhej do", "bhej dijiye",
        "bhej dena", "bhejwa do", "de do", "de dijiye", "de dena", "de jao", "de jaiye", "le aao", "le aaiye", "le aana",
        "घर पर रहूंगा", "घर पर रहूँगा", "घर पर रहूंगी", "घर पर रहूँगी", "घर पे रहूंगा", "घर पे रहूंगी", "मैं घर पर रहूंगा", "मैं घर पर रहूंगी",
        "ले लूंगा", "ले लूँगा", "ले लूंगी", "ले लूँगी", "ले लेंगे", "उस दिन", "उसी दिन", "उस समय", "उसी समय", "तब", "आ जाओ", "आ जाइए", "आ जाना",
        "भेज दो", "भेज दीजिए", "भेज देना", "दे दो", "दे दीजिए", "दे देना", "दे जाओ", "ले आओ", "ले आइए", "ले आना",
        "கொண்டு வாங்க*", "கொண்டு வந்து*", "கொண்டு வரலாம்*", "எடுத்துட்டு வாங்க*", "குடுங்க*", "கொடுங்க*", "குடுத்துடுங்க*", "கொடுத்துடுங்க*", "வரலாம்*",
        "வீட்ல இருப்பேன்*", "வீட்டில் இருப்பேன்*", "வீட்டுல இருப்பேன்*", "நான் வீட்ல இருப்பேன்*", "அன்னைக்கு*", "அந்த நேரம்*", "அந்த டைம்*", "veetla irupen",
        "veetla iruppen", "kondu vaanga", "kondu vanga", "vaanga", "vanga", "kudunga", "anupunga", "anuppunga",
        "for that day", "on that day", "at that slot", "in that slot", "for the same time",
        "try again", "once again", "come again",
        "see you", "see you then", "see him then", "will be waiting", "will wait for it", "will wait for you", "will wait for him", "that day itself",
        "looking forward", "looking forward to it", "don't miss it again", "don't miss again", "won't miss it", "will not miss it", "won't miss him", "won't miss this time",
        "this time", "make sure he comes", "make sure you come", "make sure it comes", "make sure it reaches", "make sure they come", "is baar", "iss baar", "zaroor", "jaroor", "zarur", "jarur",
        "pakka", "इस बार", "जरूर", "पक्का", "இந்த தடவை*", "இந்த முறை*", "இந்த வாட்டி*", "கண்டிப்பா*", "நிச்சயமா*", "indha thadava*", "intha thadava*", "kandippa*", "kandipa*",
        *(f"{my} phone {on}" for my in ("my", "the") for on in ("will be on", "is on", "will be with me", "is with me")), *(f"{keep} my phone on" for keep in ("i'll keep", "i will keep", "keeping", "i'm keeping")),
        *(f"phone {on} {stays}" for on in ("on", "chalu") for stays in ("rahega", "rakhunga", "rakhungi", "rakhenge")), *(f"फोन {on} {stays}" for on in ("ऑन", "चालू") for stays in ("रहेगा", "रखूंगा", "रखूंगी", "रखेंगे")),
        "போன் ஆன்ல இருக்கும்*", "i'll pick up", "i will pick up", "i'll pick up the phone", "i will pick up the phone", "i'll answer the phone", "phone utha lunga", "phone utha lungi", "phone uthaunga", "phone uthaungi",
        *(f"sorry {what}" for what in ("for the trouble", "for the inconvenience", "for that", "about that", "for last time", "about last time", "i missed it", "i missed him", "i missed you", "i missed it last time",
                                       "i missed the call", "i missed your call")), "my bad", "maaf karna", "maaf kijiye", "माफ करना", "माफ कीजिए", "மன்னிச்சிடுங்க*", "மன்னிக்கவும்*",
        "someone will be at home", "someone will be there", "someone will be home", "ghar par milunga", "ghar par milungi", "ghar pe milunga", "ghar pe milungi", "main ghar par milunga", "main ghar pe milunga",
    ],
    # What people add to a yes, by topic (consent.py, _ADDED): a word that makes it the topic, and in "..._beside" the
    # words that may stand around it. No list holds a word that takes something back or that names another place.
    "small_words": [
        "i", "im", "i'm", "i'll", "i've", "ive", "we", "we're", "we'll", "we've", "am", "is", "are", "be", "will", "shall", "have", "has", "the", "a", "an", "at", "in", "on",
        "with", "by", "for", "me", "my", "us", "our", "please", "pls", "plz", "just", "also", "too", "so", "very", "really", "definitely", "surely", "certainly", "main", "mai", "mein",
        "hum", "ham", "mera", "meri", "mere", "hamara", "hamare", "mujhe", "hume", "hamein", "humein", "hai", "hain", "hoon", "hun", "ho", "pe", "par", "bhi", "hi", "to", "toh", "bas",
        "raha", "rahi", "rahe", "rahunga", "rahungi", "rahoonga", "rahoongi", "rahenge", "rahega", "rahegi", "hoga", "hogi", "honge", "hongi", "kar", "karunga", "karungi", "karenge",
        "मैं", "हम", "मेरा", "मेरी", "मेरे", "हमारे", "मुझे", "हमें", "है", "हैं", "हूं", "हो", "में", "पर", "पे", "भी", "ही", "तो", "बस", "रहा", "रही", "रहे", "रहूंगा", "रहूंगी",
        "रहेंगे", "रहेगा", "रहेगी", "होगा", "होगी", "होंगे", "होंगी", "कर", "करूंगा", "करूंगी", "करेंगे", "நான்", "நாங்க", "நாங்கள்", "எனக்கு", "எங்களுக்கு", "என்", "எங்க", "தான்", "கூட",
        "ப்ளீஸ்", "இருக்கு", "இருக்கும்", "இருக்கேன்", "இருக்கோம்", "இருப்பேன்", "இருப்போம்", "naan", "nan", "enakku", "thaan", "dhan", "irukken", "iruken", "iruppen", "irupen", "irukku",
    ],
    "that_time": [
        "then", "that day", "that time", "that evening", "that morning", "that afternoon", "at that time", "the time", "whole", "full", "entire", "all", "all day", "whole day", "us din", "usi din", "us time", "usi time", "us samay",
        "usi samay", "us waqt", "tab", "din bhar", "pura din", "poora din", "उस दिन", "उसी दिन", "उस समय", "उसी समय", "उस वक्त", "उस टाइम", "तब", "पूरे दिन", "पूरा दिन", "दिन भर",
        "அந்த நேரம்", "அந்த நேரத்துல", "அந்த நேரத்தில்", "அந்த டைம்", "அந்த டைம்ல", "அன்னைக்கு", "அன்னிக்கு", "அப்போ", "அப்ப", "நாள் முழுக்க", "நாள் முழுவதும்", "annaikku", "annikku",
    ],
    "at_home": [  # "I'm around all evening", "main free hu", "someone will be there"
        "home", "house", "there", "around", "free", "available", "present", "work from home", "working from home", "wfh", "ghar", "khali", "khaali", "milunga", "milungi", "milenge",
        "mil jaunga", "mil jaungi", "घर", "फ्री", "खाली", "मिलूंगा", "मिलूंगी", "मिलेंगे", "வீட்ல", "வீட்டுல", "வீட்டில்", "வீட்லயே", "வீட்டுலயே", "வீட்டிலேயே", "ஃப்ரீ", "ப்ரீ", "ஃப்ரீயா",
        "ப்ரீயா", "veetla", "veetula", "veettula",
    ],
    "at_home_beside": [
        "someone", "somebody", "everyone", "everybody", "one of us", "both of us", "all of us", "stay", "staying", "make sure", "ensure", "promise", "going to be", "gonna be", "sab", "sab log",
        "dono", "koi", "rehta", "rehti", "rehte", "कोई", "सब", "सब लोग", "दोनों", "रहता", "रहती", "रहते", "யாராவது", "எல்லாரும்", "எல்லோரும்", "இருப்பாங்க", "இருக்காங்க",
    ],
    "cash_at_hand": [  # with one of "kept_ready": "I've kept the cash ready"
        "cash", "money", "amount", "exact change", "change ready", "change is ready", "paise", "paisa", "rupees", "rupaye", "nakad", "कैश", "नकद", "पैसे", "पैसा", "रुपये", "रुपए",
        "பணம்", "பணத்த", "பணத்தை", "காசு", "காச", "கேஷ்", "கேஷ", "panam", "kaasu", "kasu",
    ],
    "kept_ready": [
        "ready", "kept", "i'll keep", "will keep", "with me", "arranged", "in hand", "have", "i've got", "taiyar", "taiyaar", "tayyar", "tayar", "rakhunga", "rakhungi", "rakhenge", "rakha", "rakhe", "paas",
        "तैयार", "रेडी", "रखूंगा", "रखूंगी", "रखेंगे", "रखा", "रखे", "पास", "ரெடி", "ரெடியா", "தயார்", "தயாரா", "வச்சிருக்கேன்", "வச்சிருப்பேன்", "வெச்சிருக்கேன்", "வெச்சிருப்பேன்", "readya",
        "vachiruken", "vechiruken",
    ],
    "cash_beside": ["it", "exact", "correct", "full", "keep", "keeping", "got", "pura", "poora", "पूरे", "पूरा", "சரியா", "முழு", "எடுத்து", "என்கிட்ட"],
    "needs_it": [  # "I need it that day", "mujhe chahiye"
        "need", "want", "needed", "important", "urgent", "urgently", "chahiye", "chahie", "chaiye", "chahye", "zaroorat", "zarurat", "jarurat", "zaroori", "zaruri", "jaruri", "चाहिए",
        "चाहिये", "जरूरत", "जरूरी", "अर्जेंट", "வேணும்", "வேண்டும்", "அவசரம்", "அவசரமா", "முக்கியம்", "தேவை", "venum", "vendum", "avasaram",
    ],
    "needs_it_beside": [
        "it", "it's", "its", "this", "badly", "the parcel", "my parcel", "this parcel", "the order", "my order", "this order", "bahut", "bohot", "ye", "yeh", "isko", "parcel", "order",
        "बहुत", "ये", "यह", "पार्सल", "ऑर्डर", "இது", "இத", "அது", "அத", "ரொம்ப", "பார்சல்", "ஆர்டர்", "idhu",
    ],
    "waits": [  # "okay, will wait"; a bare "wait" asks Relay to wait
        "will wait", "i'll wait", "we'll wait", "will be waiting", "i'll be waiting", "we'll be waiting", "i'm waiting", "am waiting", "we're waiting", "wait karunga", "wait karungi",
        "wait karenge", "wait kar raha", "wait kar rahi", "wait kar rahe", "intezaar", "intezar", "intazaar", "इंतजार", "वेट कर रहा", "वेट कर रही", "वेट करूंगा", "वेट करूंगी",
        "காத்திருப்பேன்", "காத்திருக்கேன்", "காத்துட்டு இருப்பேன்", "காத்துட்டு இருக்கேன்", "வெயிட் பண்றேன்", "வெயிட் பண்ணுவேன்", "wait panren",
    ],
    "waits_beside": ["it", "him", "eagerly", "for it", "for him", "for my parcel", "for my order", "parcel", "order", "iska", "uska", "इसका", "उसका"],
    "comes_down": [  # "neeche aa jaunga", "I'll collect it at the gate"
        "downstairs", "down", "gate", "lobby", "neeche", "niche", "नीचे", "गेट", "கீழ", "கீழே", "கேட்", "கேட்டுக்கு", "கேட்ல", "கேட்டுல", "keezha", "keela", "gatela",
    ],
    "comes_down_beside": [
        "it", "him", "come", "coming", "collect", "take", "pick", "up", "receive", "get", "meet", "stand", "from", "se", "aa", "aaunga", "aaungi", "aayenge", "jaunga", "jaungi",
        "jayenge", "le", "lunga", "lungi", "lenge", "loonga", "loongi", "milunga", "milungi", "khada", "khadi", "से", "आ", "आऊंगा", "आऊंगी", "आएंगे", "जाऊंगा", "जाऊंगी", "जाएंगे", "ले",
        "लूंगा", "लूंगी", "लेंगे", "मिलूंगा", "मिलूंगी", "खड़ा", "खड़ी", "வந்து", "வரேன்", "வர்றேன்", "வருவேன்", "வாங்கிக்கிறேன்", "வாங்கிக்கறேன்", "வாங்கிப்பேன்", "வாங்குறேன்", "எடுத்துக்கிறேன்",
        "நிக்கிறேன்", "நிப்பேன்", "vandhu", "vanthu", "varen", "vaangikiren", "vangikiren",
    ],
    "with_care": [  # "it's a gift, please be careful"
        "careful", "carefully", "care", "gift", "fragile", "breakable", "glass", "sambhal", "sambhalkar", "sambhal ke", "dhyan se", "dhyaan se", "aaram se", "ध्यान से", "संभाल",
        "संभालकर", "संभाल के", "आराम से", "गिफ्ट", "பத்திரமா", "பத்திரமாக", "கவனமா", "கவனமாக", "ஜாக்கிரதையா", "கிஃப்ட்", "கிப்ட்",
    ],
    "with_care_beside": [
        "it", "it's", "its", "this", "handle", "take", "item", "items", "inside", "birthday", "kijiyega", "karna", "rakhna", "ye", "yeh", "रखना", "करना", "ये", "यह", "இது", "ஹேண்டில் பண்ணுங்க",
    ],
    "in_time": [  # "please send him on time", "bas time pe bhejna"
        "on time", "in time", "right time", "time pe", "time par", "time se", "samay pe", "samay par", "samay se", "waqt pe", "waqt par", "समय पर", "समय पे", "समय से", "टाइम पर", "टाइम पे",
        "टाइम से", "वक्त पर", "நேரத்துக்கு", "சரியான நேரத்துக்கு", "டைமுக்கு", "கரெக்ட் டைமுக்கு", "timeku", "timeukku", "neratthuku", "nerathuku",
    ],
    "in_time_beside": [
        "it", "him", "he", "them", "reach", "comes", "sahi", "aa", "jana", "jaana", "pahunchna", "pahuncha dena", "सही", "आ", "जाना", "पहुंचना", "पहुंचा देना", "சரியா", "கரெக்டா", "வரணும்", "வந்துடுங்க",
    ],
    "good_night": ["bye", "bye bye", "good night", "goodnight", "gn", "good day", "have a good day", "have a nice day", "take care", "tata", "बाय", "शुभ रात्रि", "गुड नाइट", "பை", "குட் நைட்"],
    "beside_address": [
        "that's my address", "that is my address", "this is my address", "it is my address", "this address", "that address", "new address", "same address", 
        "my home", "my house", "deliver there", "deliver here", "send there", "send here", "use this", "use it", "update it", "please update", "update the address", "save it", "there",
        "yahi pata", "yahi address", "naya pata", "naya address", "mera address", "mera pata", "yahan", "yahi hai", "wahan", "bhej do", "bhej dijiye",
        "यही पता", "नया पता", "मेरा पता", "यहाँ", "यहां", "यहीं", "वहीं", "भेज दो", "भेज दीजिए",
        "இந்த*", "புது*", "அனுப்புங்க*",
        "now", "sahi pata", "pata sahi", "pata theek", "pata yahi", "isi pate", "isi pate par", "usi pate", "usi pate par", "सही पता", "पता सही", "पता ठीक",
    ],
    "beside_payment": [
        "i'll pay online", "i will pay online", "i can pay online", "i want to pay online", "pay now", "i will pay now", "i'll pay now", "pay it online",
        "prepaid", "switch", "switch it", "change it", "change to prepaid", "change to online", "change it to prepaid", "change it to online", "switch to online", "switch it to online", "switch to prepaid", "pay by", "pay with", "pay through", "pay via", "i'll pay", "i will pay", "badal do", "badal dijiye", "बदल दो", "बदल दीजिए", "மாத்துங்க*", "மாத்திடுங்க*", "மாற்றுங்க*", "make it prepaid", "convert to prepaid", "send it", "send", "send me", "send it to me", "send that", "send me the link", "send the link", "send link", "send me link",
        "share the link", "share link", "through", "via", "using", "by", "i will use", "i'll use",
        "online kar dunga", "online kar dungi", "online kardunga", "online kardungi", "online kar denge", "online karunga", "online karungi", "online de dunga",
        "online de dungi", "online pay kar dunga", "online pay kar dungi", "pay kar dunga", "pay kar dungi", "payment kar dunga", "payment kar dungi",
        "online payment", "payment online", "bhej do", "bhej dijiye", "bhejiye", "bhejo", "main online", "main pay", "main payment", "ऑनलाइन कर दूंगा", "ऑनलाइन कर दूँगा", "ऑनलाइन कर दूंगी",
        "ऑनलाइन कर दूँगी", "ऑनलाइन दे दूंगा", "ऑनलाइन दे दूंगी", "ऑनलाइन पेमेंट", "ऑनलाइन भुगतान", "भेज दो", "भेज दीजिए", "भेजिए", "भेजो", "मैं ऑनलाइन",
        "அனுப்புங்க*", "பண்றேன்*", "பண்ணிடறேன்*", "கட்டறேன்*", "கட்டிடறேன்*", "நான் ஆன்லைன்*",
        "now", "abhi", "अभी", "payment karo", "payment kar do", "payment kar dijiye",
        "share", "share the payment link", "send the payment link", "upi se", "gpay se", "phonepe se", "paytm se", "se kar dunga", "se kar dungi", "kar dunga", "kar dungi", "से कर दूंगा", "से कर दूँगा", "से कर दूंगी", "कर दूंगा", "कर दूँगा", "कर दूंगी",
    ],
    "beside_return": [
        "i want to return", "i want to return it", "i want to return this", "i want to cancel", "i want to cancel it", "i would like to return it", "return", 
        "back", "to the sender", "to sender", "to the seller", "to seller", "the sender", "cancel it", "i don't want it", "i do not want it",
        "wapas", "wapis", "vapas", "waapas", "return kar do", "return kar dijiye", "wapas bhej do", "wapas bhej dijiye", "wapas kar do", "wapas kar dijiye",
        "wapas le jao", "wapas le jaiye", "le jao", "le jaiye", "cancel kar do", "cancel kar dijiye", "वापस", "वापस कर दो", "वापस कर दीजिए", "वापस भेज दो", "वापस भेज दीजिए",
        "वापस ले जाओ", "वापस ले जाइए", "रिटर्न कर दो", "रिटर्न कर दीजिए", "कैंसल कर दो", "कैंसिल कर दो", "திருப்பி அனுப்பு*", "ரிட்டர்ன் பண்ணு*", "ரிட்டர்ன் பண்ணிடு*",
        "திருப்பி எடுத்துக்கோங்க*", 
        
    ],
    # "yes, send it" may mean "send it to me": to a return these count only beside a word that says so.
    "send_back": ["send", "send it", "take", "now", "bhej do", "bhej dijiye", "bhejo", "भेज दो", "भेज दीजिए", "அனுப்பிடுங்க*", "அனுப்புங்க*", "i", "we", "me", "us", "mujhe", "mujhko", "humein", "hume", "hamein", "मुझे", "हमें", "எனக்கு", "எங்களுக்கு"],
    # Named beside a yes these need more: "yes, my address" is not "yes, the address is correct".
    "beside_things": [
        "my", "day", "date", "time", "slot", "timing", "timings", "address", "location", "pincode", "pin code", "pin", "link", "payment",
        "पेमेंट", "भुगतान", "पता", "एड्रेस", "दिन", "टाइम", "முகவரி*", "அட்ரஸ்*", "அட்ரெஸ்*", "பேமெண்ட்*", "நேரம்*",
    ],
    "own": ["my", "our", "mera", "meri", "mere", "hamara", "hamare", "मेरा", "मेरी", "मेरे", "हमारे", "என்", "என்னோட", "en", "ennoda"],
}

# Day, slot and STOP words of the other languages typed in Roman letters. Only
# words that no Hindi, English or Tamil message uses for something else.
ROMAN: dict = {
    "soon": [
        "seekiram", "seekiramaa", "seekirama", "seekram", "sikiram", "vegama", "tvaraga", "twaraga", "tvarga", "tondaraga", "thondaraga",
        "tondarga", "thondarga", "tondharaga", "vegamga", "bega", "begane", "beganey", "vegam", "vegathil", "pettennu", "pettannu",
        "lavkar", "lavkr", "lawkar", "patkan", "jhadapthi", "taratari", "tadatadi", "taratadi", "druto", "chheti", "cheti", "chheti naal",
        "sighra", "shighra", "sonkale", "xunkale", "xonkale", "begai",
    ],
    "leave_alone": ["disturb cheyakandi", "disturb cheyoddu", "disturb cheyyoddu", "disturb cheyyakandi"],
    "today": ["ivala", "eeroju", "ee roju", "ivattu", "aaje", "aajke", "ajj", "aajiloi"],
    "tomorrow": ["repu", "naale", "nale", "aavtikale", "aavti kale", "aavtikaale", "agamikal", "aagamikal", "kalke", "udya",
                 "udyala", "kailoi", "kaliloi", "kallh", "bhalke", "asantakali", "aasantakali"],
    "day_after": ["ellundi", "naadiddu", "nadiddu", "naaliddu", "naaladdu", "mattannal", "mattanaal", "mattannaal",
                  "param divse", "parmdivse", "porshu", "porsu", "porhiloi"],
    "morning": ["udayam", "udayaanne", "podduna", "poddunne", "beligge", "belagge", "ravile", "raavile", "savare", "savaare",
                "sokale", "shokale", "sokal", "shokal", "sakali", "sakaali", "ratipua", "sakale"],
    "afternoon": ["madhyahnam", "madhyanam", "madhyahna", "madhyana", "uchakku", "uchaykku", "bapore", "dupure", "dupari",
                  "dupaari", "duporiya", "dwiprahare"],
    "evening": ["sayantram", "saayantram", "sayantram", "sanje", "saanje", "vaikittu", "vaikunneram", "vaikunnerathu",
                "bikele", "bikale", "sondhay", "sondhe", "sondhyay", "sandhyakali", "sandhyakaali", "sandhyare", "abeli"],
    "night": ["ratri", "raatri", "raathri", "rathri"],
    "yes": ["avunu", "houdu", "haudu", "hoy", "chalel", "sheri", "thik ache", "thik aache"],
    "no": ["vaddu", "kaadu", "beda", "venda", "nako", "nathi", "nalage", "nelage"],
    "not_after": ["vaddu", "raavaddu", "raavadu", "beda", "barabedi", "venda", "varanda", "nako", "naka", "nathi", "ledu"],
    "stop_command": ["aapandi", "aapeyandi", "apeyandi", "nillisi", "nilsi", "nirthu", "nirthoo", "nirthuka", "thambva",
                     "thambava", "bondho korun", "bandho korun", "bondho koro",
                     "banda karantu", "banda kara", "banda karidiantu", "bondho korok", "bandha karak", "bondho kori diok",],
    "prohibit": ["vaddu", "beda", "venda", "nako", "naka", "pampakandi", "pampavaddu", "kalisbedi", "kalisabedi", "kalsbedi",
                 "ayakkaruthu", "ayakkanda", "ayakkenda", "cheyakandi", "cheyyakandi", "cheyyaruthu", "cheyyanda", "madbedi",
                 "maadbedi", "madabedi", "maadabedi", "pathaben na", "pathiyo na", "pathaiben na", "korben na", "na moklo",
                 "moklo nahi", "moklta nahi", "pathvu naka", "pathau naka",
                 "pampoddu", "pampodhu", "pampavodhu", "pampavoddu", "pampaku", "cheyyoddu", "cheyoddu", "cheyodhu", "cheyyaku",
                 "pettoddu", "pettakandi", "pettaku", "kaluhisabedi", "kalisodu beda", "kalsodu beda", "maadodu beda",
                 "madodu beda", "haakbedi", "nathi joita", "nathi joito", "nathi joitu", "nathi joiti", "nathi joie", "chai na",
                 "chaina", "lagbe na", "pathabe na", "patha ben na", "nahi chahide", "nahi chahida", "nahi chahidi",
                 "ni chahide", "ni chahida", "nai chahide", "pathaibe nahi", "pathaibeni", "pathanta nahi", "karibe nahi",
                 "karibeni", "nalage", "nelage", "nalagibo",],
}
