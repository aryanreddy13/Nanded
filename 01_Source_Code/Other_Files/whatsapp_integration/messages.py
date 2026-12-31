"""Every sentence and every word the menu understands, in English, Hindi, Marathi and Hinglish."""
import re
import unicodedata

_LANGS = ("en", "hi", "mr", "hinglish")
_T: dict[str, tuple[str, str, str, str]] = {
    "menu": (
        "*Nyaya Setu*, Nanded district complaints\n\n1. Register a complaint\n2. Track a complaint\n3. Ask Sevak (AI helper)\n4. Language / भाषा\n0. Back to this menu\n\nReply with a number. In danger, call 112 or 108.",
        "*न्याय सेतु*, नांदेड ज़िला शिकायत सेवा\n\n1. शिकायत दर्ज करें\n2. शिकायत की स्थिति देखें\n3. सेवक से पूछें (AI सहायक)\n4. भाषा / Language\n0. इस मेन्यू पर वापस\n\nनंबर लिखकर भेजें। ख़तरे में 112 या 108 पर कॉल करें।",
        "*न्याय सेतू*, नांदेड जिल्हा तक्रार सेवा\n\n1. तक्रार नोंदवा\n2. तक्रारीची स्थिती पहा\n3. सेवकला विचारा (AI सहाय्यक)\n4. भाषा / Language\n0. या मेनूवर परत\n\nक्रमांक लिहून पाठवा. धोका असल्यास 112 किंवा 108 वर कॉल करा.",
        "*Nyaya Setu*, Nanded zilla shikayat seva\n\n1. Shikayat darj karein\n2. Shikayat ka status dekhein\n3. Sevak se poochhein (AI helper)\n4. Bhasha / Language\n0. Is menu par wapas\n\nNumber likhkar bhejein. Khatre mein 112 ya 108 par call karein."),
    "not_understood": (
        "I did not understand that. Please choose from the menu.", "मैं समझ नहीं पाया। कृपया मेन्यू से चुनें।", "मला समजले नाही. कृपया मेनूमधून निवडा.", "Samajh nahi aaya. Kripya menu se chunein."),
    "cancelled": (
        "Stopped. Nothing was filed.", "रोक दिया गया। कुछ भी दर्ज नहीं हुआ।", "थांबवले. काहीही नोंदवले नाही.", "Rok diya. Kuch bhi darj nahi hua."),
    "register": (
        "Describe the problem and where it is (taluka and village or area). You can type, send a voice note, a photo or your location 📍.\n\nNothing is filed until you reply YES. Send 0 to stop.",
        "समस्या बताएं और वह कहाँ है (तालुका और गांव या इलाका)। आप लिख सकते हैं, वॉइस नोट, फ़ोटो या अपनी लोकेशन 📍 भेज सकते हैं।\n\nआपके \"हाँ\" लिखने तक कुछ भी दर्ज नहीं होगा। रोकने के लिए 0 भेजें।",
        "समस्या काय आहे आणि कुठे आहे ते सांगा (तालुका आणि गाव किंवा भाग). तुम्ही लिहू शकता, व्हॉइस नोट, फोटो किंवा तुमचे लोकेशन 📍 पाठवू शकता.\n\nतुम्ही \"हो\" लिहीपर्यंत काहीही नोंदवले जाणार नाही. थांबवण्यासाठी 0 पाठवा.",
        "Problem kya hai aur kahan hai batayein (taluka aur gaon ya area). Aap likh sakte hain, voice note, photo ya apni location 📍 bhej sakte hain.\n\nJab tak aap HAAN nahi likhte, kuch darj nahi hoga. Rokne ke liye 0 bhejein."),
    "ask_taluka": ("", "", "", "Yeh kis taluka aur gaon ya area mein hai? Location 📍 bhi bhej sakte hain."),
    "ask_description": ("", "", "", "Problem kya hai? Thoda detail mein batayein."),
    "ask_category": ("", "", "", "Yeh kis tarah ki problem hai? Jaise sadak, paani, bijli ya kachra."),
    "choose": ("Reply with a number:", "नंबर लिखकर भेजें:", "क्रमांक लिहून पाठवा:", "Number likhkar bhejein:"),
    "send_words": (
        "Please send the problem in words or as a voice note. Send 0 for the menu.", "कृपया समस्या शब्दों में या वॉइस नोट में भेजें। मेन्यू के लिए 0 भेजें।",
        "कृपया समस्या शब्दांत किंवा व्हॉइस नोटमध्ये पाठवा. मेनूसाठी 0 पाठवा.", "Kripya problem shabdon mein ya voice note mein bhejein. Menu ke liye 0 bhejein."),
    "heard": ("I heard: “{x}”", "मैंने सुना: “{x}”", "मी ऐकले: “{x}”", "Maine suna: “{x}”"),
    "summary": ("*Please check your complaint*", "*कृपया अपनी शिकायत जाँच लें*", "*कृपया तुमची तक्रार तपासा*", "*Kripya apni shikayat check karein*"),
    "f_category": ("Category (AI suggestion)", "श्रेणी (AI का सुझाव)", "वर्ग (AI ची सूचना)", "Category (AI ka suggestion)"),
    "f_place": ("Place", "जगह", "ठिकाण", "Jagah"),
    "f_words": ("Your words", "आपके शब्द", "तुमचे शब्द", "Aapke shabd"),
    "private": (
        "🔒 This is a confidential matter. Your identity is not stored with it.", "🔒 यह गोपनीय मामला है। आपकी पहचान इसके साथ नहीं रखी जाएगी।",
        "🔒 हे गोपनीय प्रकरण आहे. तुमची ओळख यासोबत ठेवली जाणार नाही.", "🔒 Yeh confidential mamla hai. Aapki pehchaan iske saath nahi rakhi jayegi."),
    "place_unsure": (
        "I could not find this place. A supervisor will check it.", "यह जगह नहीं मिली। सुपरवाइज़र इसे जाँचेंगे।", "हे ठिकाण सापडले नाही. पर्यवेक्षक ते तपासतील.", "Yeh jagah nahi mili. Supervisor ise check karenge."),
    "confirm": (
        "Reply *YES* to file it.\nTo add something, just send it. If the category is wrong, reply WRONG. Send 0 to stop.",
        "दर्ज करने के लिए *हाँ* लिखें।\nकुछ जोड़ना हो तो भेज दें। श्रेणी ग़लत हो तो \"गलत\" लिखें। रोकने के लिए 0 भेजें।",
        "नोंदवण्यासाठी *हो* लिहा.\nकाही जोडायचे असल्यास पाठवा. वर्ग चुकीचा असल्यास \"चूक\" लिहा. थांबवण्यासाठी 0 पाठवा.",
        "Darj karne ke liye *HAAN* likhein.\nKuch jodna ho to bhej dein. Category galat ho to GALAT likhein. Rokne ke liye 0 bhejein."),
    "not_filed": (
        "Not filed yet. Send what should change, or 0 to stop.", "अभी दर्ज नहीं की गई। क्या बदलना है वह भेजें, या रोकने के लिए 0।",
        "अजून नोंदवलेली नाही. काय बदलायचे ते पाठवा, किंवा थांबवण्यासाठी 0.", "Abhi darj nahi ki. Kya badalna hai woh bhejein, ya rokne ke liye 0."),
    "waiting": (
        "All right, take your time. Nothing is filed yet.", "ठीक है, आराम से। अभी कुछ दर्ज नहीं हुआ है।", "ठीक आहे, वेळ घ्या. अजून काही नोंदवलेले नाही.", "Theek hai, aaram se. Abhi kuch darj nahi hua hai."),
    "filed": ("✅ Your complaint is filed.\nNumber: *{x}*", "✅ आपकी शिकायत दर्ज हो गई है।\nनंबर: *{x}*", "✅ तुमची तक्रार नोंदवली आहे.\nक्रमांक: *{x}*", "✅ Aapki shikayat darj ho gayi hai.\nNumber: *{x}*"),
    "filed_next": (
        "Send this number here at any time to see its status.", "इसकी स्थिति देखने के लिए यह नंबर कभी भी यहाँ भेजें।", "स्थिती पाहण्यासाठी हा क्रमांक कधीही इथे पाठवा.", "Status dekhne ke liye yeh number kabhi bhi yahan bhejein."),
    "already": (
        "You have reported this already. What you sent was added to *{x}*.", "आप इसकी शिकायत पहले कर चुके हैं। आपकी बात *{x}* में जोड़ दी गई है।",
        "तुम्ही याची तक्रार आधीच केली आहे. तुम्ही पाठवलेले *{x}* मध्ये जोडले आहे.", "Aap iski shikayat pehle kar chuke hain. Aapki baat *{x}* mein jod di gayi hai."),
    "code": (
        "🔒 Your private code, shown only once:\n*{x}*\n\nWrite it down and then delete this message. Only with it can you see this complaint.",
        "🔒 आपका निजी कोड, सिर्फ़ एक बार दिखाया जाता है:\n*{x}*\n\nइसे लिख लें और फिर यह संदेश हटा दें। इसके बिना आप यह शिकायत नहीं देख सकेंगे।",
        "🔒 तुमचा खासगी कोड, फक्त एकदाच दाखवला जातो:\n*{x}*\n\nतो लिहून ठेवा आणि मग हा संदेश हटवा. त्याशिवाय ही तक्रार पाहता येणार नाही.",
        "🔒 Aapka private code, sirf ek baar dikhaya jata hai:\n*{x}*\n\nIse likh lein aur phir yeh message delete kar dein. Iske bina aap yeh shikayat nahi dekh sakenge."),
    "again_yes": (
        "I could not tell whether it was filed. Please reply YES once more in a minute; it is never filed twice.",
        "पता नहीं चला कि शिकायत दर्ज हुई या नहीं। कृपया एक मिनट बाद फिर से \"हाँ\" लिखें; यह दो बार दर्ज नहीं होगी।",
        "तक्रार नोंदवली गेली की नाही ते कळले नाही. कृपया एका मिनिटाने पुन्हा \"हो\" लिहा; ती दोनदा नोंदवली जाणार नाही.",
        "Pata nahi chala ki shikayat darj hui ya nahi. Kripya ek minute baad phir se HAAN likhein; yeh do baar darj nahi hogi."),
    "start_again": (
        "This draft can no longer be used. Please describe the problem again.", "यह ड्राफ़्ट अब इस्तेमाल नहीं हो सकता। कृपया समस्या फिर से बताएं।",
        "हा मसुदा आता वापरता येणार नाही. कृपया समस्या पुन्हा सांगा.", "Yeh draft ab use nahi ho sakta. Kripya problem phir se batayein."),
    "place_held": (
        "📍 Location received. Now describe the problem.", "📍 लोकेशन मिल गई। अब समस्या बताएं।", "📍 लोकेशन मिळाले. आता समस्या सांगा.", "📍 Location mil gayi. Ab problem batayein."),
    "place_menu": (
        "📍 Location received. I keep it for 10 minutes. Send 1 to register a complaint.", "📍 लोकेशन मिल गई। इसे 10 मिनट तक रखा जाएगा। शिकायत दर्ज करने के लिए 1 भेजें।",
        "📍 लोकेशन मिळाले. ते 10 मिनिटे ठेवले जाईल. तक्रार नोंदवण्यासाठी 1 पाठवा.", "📍 Location mil gayi. Ise 10 minute tak rakha jayega. Shikayat darj karne ke liye 1 bhejein."),
    "place_bad": (
        "I could not read this location. Please type the taluka and village.", "यह लोकेशन पढ़ी नहीं जा सकी। कृपया तालुका और गांव लिखें।", "हे लोकेशन वाचता आले नाही. कृपया तालुका आणि गाव लिहा.", "Yeh location padhi nahi ja saki. Kripya taluka aur gaon likhein."),
    "voice_bad": (
        "I could not understand the voice note. Please send it again or type.", "वॉइस नोट समझ नहीं आया। कृपया फिर से भेजें या लिखें।", "व्हॉइस नोट समजली नाही. कृपया पुन्हा पाठवा किंवा लिहा.", "Voice note samajh nahi aaya. Kripya phir se bhejein ya likhein."),
    "photo_ok": (
        "📷 Photo received. It is added when you file the complaint.", "📷 फ़ोटो मिल गई। शिकायत दर्ज करने पर यह जोड़ दी जाएगी।", "📷 फोटो मिळाला. तक्रार नोंदवल्यावर तो जोडला जाईल.", "📷 Photo mil gayi. Shikayat darj karne par yeh jod di jayegi."),
    "photo_bad": (
        "I could not use this photo. Please send another one.", "यह फ़ोटो काम नहीं आई। कृपया दूसरी भेजें।", "हा फोटो वापरता आला नाही. कृपया दुसरा पाठवा.", "Yeh photo kaam nahi aayi. Kripya doosri bhejein."),
    "kind_bad": (
        "I can read text, voice notes, photos and locations.", "मैं टेक्स्ट, वॉइस नोट, फ़ोटो और लोकेशन समझ सकता हूँ।", "मी मजकूर, व्हॉइस नोट, फोटो आणि लोकेशन समजू शकतो.", "Main text, voice note, photo aur location samajh sakta hoon."),
    "track": (
        "Send your complaint number, for example NS-000123.", "अपना शिकायत नंबर भेजें, जैसे NS-000123।", "तुमचा तक्रार क्रमांक पाठवा, उदा. NS-000123.", "Apna shikayat number bhejein, jaise NS-000123."),
    "not_found": ("I found no complaint {x}. Please check the number.", "{x} नंबर की कोई शिकायत नहीं मिली। कृपया नंबर जाँचें।", "{x} क्रमांकाची तक्रार सापडली नाही. कृपया क्रमांक तपासा.", "{x} number ki koi shikayat nahi mili. Kripya number check karein."),
    "ask_code": (
        "🔒 {x} is confidential. Send its private code to see the status. Send 0 for the menu.", "🔒 {x} गोपनीय है। स्थिति देखने के लिए इसका निजी कोड भेजें। मेन्यू के लिए 0।",
        "🔒 {x} गोपनीय आहे. स्थिती पाहण्यासाठी त्याचा खासगी कोड पाठवा. मेनूसाठी 0.", "🔒 {x} confidential hai. Status dekhne ke liye iska private code bhejein. Menu ke liye 0."),
    "finish_first": (
        "{x} is confidential. Please finish or stop (0) the complaint you are writing first.", "{x} गोपनीय है। कृपया पहले वह शिकायत पूरी करें या रोकें (0) जो आप लिख रहे हैं।",
        "{x} गोपनीय आहे. कृपया आधी तुम्ही लिहीत असलेली तक्रार पूर्ण करा किंवा थांबवा (0).", "{x} confidential hai. Kripya pehle jo shikayat likh rahe hain use poora karein ya rokein (0)."),
    "code_wrong": ("This code is not right. Please try again, or send 0.", "यह कोड सही नहीं है। फिर से कोशिश करें, या 0 भेजें।", "हा कोड बरोबर नाही. पुन्हा प्रयत्न करा, किंवा 0 पाठवा.", "Yeh code sahi nahi hai. Phir se try karein, ya 0 bhejein."),
    "code_stop": ("Too many wrong codes. Please try again later.", "बहुत बार ग़लत कोड आया। कृपया बाद में कोशिश करें।", "खूप वेळा चुकीचा कोड आला. कृपया नंतर प्रयत्न करा.", "Bahut baar galat code aaya. Kripya baad mein try karein."),
    "f_status": ("Status", "स्थिति", "स्थिती", "Status"),
    "f_department": ("Department", "विभाग", "विभाग", "Department"),
    "f_due": ("Target date", "लक्ष्य तारीख", "लक्ष्य तारीख", "Target date"),
    "closing": (
        "The department says the work is done. Open the website to approve or refuse it.", "विभाग के अनुसार काम हो गया है। स्वीकार या अस्वीकार करने के लिए वेबसाइट खोलें।",
        "विभागाच्या मते काम झाले आहे. मान्य किंवा अमान्य करण्यासाठी वेबसाइट उघडा.", "Department ke hisaab se kaam ho gaya hai. Approve ya refuse karne ke liye website kholein."),
    "sevak": (
        "I am Sevak, an AI helper. Ask how to complain, which department helps, or how long it takes. Send 0 for the menu.",
        "मैं सेवक हूँ, एक AI सहायक। पूछें कि शिकायत कैसे करें, कौन सा विभाग मदद करेगा, या कितना समय लगेगा। मेन्यू के लिए 0।",
        "मी सेवक, एक AI सहाय्यक. तक्रार कशी करावी, कोणता विभाग मदत करेल किंवा किती वेळ लागेल ते विचारा. मेनूसाठी 0.",
        "Main Sevak hoon, ek AI helper. Poochhein ki shikayat kaise karein, kaun sa department madad karega, ya kitna time lagega. Menu ke liye 0."),
    "to_register": ("Send 0 and then 1 to register this as a complaint.", "इसे शिकायत के रूप में दर्ज करने के लिए 0 और फिर 1 भेजें।", "हे तक्रार म्हणून नोंदवण्यासाठी 0 आणि मग 1 पाठवा.", "Ise shikayat ke roop mein darj karne ke liye 0 aur phir 1 bhejein."),
    "language": ("Choose a language:",) * 4,
    "language_set": ("Language: English", "भाषा: हिंदी", "भाषा: मराठी", "Bhasha: Hinglish"),
    "emergency": (
        "🚨 In danger? Call *112* (police, all emergencies) or *108* (ambulance) now.", "🚨 ख़तरा है? अभी *112* (पुलिस, सभी आपात सेवाएं) या *108* (एंबुलेंस) पर कॉल करें।",
        "🚨 धोका आहे? आत्ताच *112* (पोलीस, सर्व आपत्कालीन सेवा) किंवा *108* (रुग्णवाहिका) वर कॉल करा.", "🚨 Khatra hai? Abhi *112* (police, sabhi emergency) ya *108* (ambulance) par call karein."),
    "alerted": (
        "The emergency services were also alerted. Please still call.", "आपात सेवाओं को भी सूचना भेज दी गई है। फिर भी कॉल ज़रूर करें।", "आपत्कालीन सेवांनाही कळवले आहे. तरीही कॉल नक्की करा.", "Emergency services ko bhi alert bhej diya hai. Phir bhi call zaroor karein."),
    "down": (
        "The service cannot be reached right now. Please try again in a few minutes. In danger, call 112 or 108.", "सेवा अभी उपलब्ध नहीं है। कृपया कुछ मिनट बाद कोशिश करें। ख़तरे में 112 या 108 पर कॉल करें।",
        "सेवा सध्या उपलब्ध नाही. कृपया काही मिनिटांनी प्रयत्न करा. धोका असल्यास 112 किंवा 108 वर कॉल करा.", "Service abhi available nahi hai. Kripya kuch minute baad try karein. Khatre mein 112 ya 108 par call karein."),
    "slow": (
        "That was a lot of messages. Please wait a few minutes.", "बहुत सारे संदेश आए। कृपया कुछ मिनट रुकें।", "खूप संदेश आले. कृपया काही मिनिटे थांबा.", "Bahut saare messages aaye. Kripya kuch minute rukein."),
    "too_long": ("That is too long. Please send it shorter.", "यह बहुत लंबा है। कृपया छोटा करके भेजें।", "हे खूप मोठे आहे. कृपया थोडक्यात पाठवा.", "Yeh bahut lamba hai. Kripya chhota karke bhejein."),
}
LANGUAGE_MENU = "1. English\n2. मराठी\n3. हिंदी\n4. Hinglish"
_STATUS = {
    "SUBMITTED": ("Received", "प्राप्त हुई", "प्राप्त झाली", "Mil gayi"),
    "ASSIGNED": ("Sent to the department", "विभाग को भेजी गई", "विभागाकडे पाठवली", "Department ko bheji gayi"),
    "IN_PROGRESS": ("Work in progress", "काम चल रहा है", "काम सुरू आहे", "Kaam chal raha hai"),
    "PROVISIONALLY_CLOSED": ("Work reported as done, waiting for your answer", "काम पूरा बताया गया, आपके जवाब का इंतज़ार", "काम पूर्ण झाल्याचे कळवले, तुमच्या उत्तराची प्रतीक्षा", "Kaam poora bataya gaya, aapke jawab ka intezaar"),
    "CLOSED": ("Closed", "बंद", "बंद", "Band"),
    "REOPENED": ("Reopened", "फिर से खोली गई", "पुन्हा उघडली", "Phir se kholi gayi"),
    "HUMAN_REVIEW": ("Being checked by a person", "एक व्यक्ति जाँच रहा है", "एक व्यक्ती तपासत आहे", "Ek vyakti check kar raha hai"),
}


def tell(lang: str, key: str, x: str = "") -> str:
    return _T[key][_LANGS.index(lang)].replace("{x}", x)


def status(lang: str, code: str) -> str:
    return _STATUS[code][_LANGS.index(lang)] if code in _STATUS else code.replace("_", " ").capitalize()


def plain(text: str) -> str:
    """Small letters, without marks at the ends and with "hiiii" as "hii"."""
    text = unicodedata.normalize("NFC", text).lower().strip(" \t\r\n.,!?*\"'“”।|👍🙏")
    return re.sub(r"([a-z])\1{2,}", r"\1\1", re.sub(r"\s+", " ", text))


def _set(words: str) -> frozenset[str]:
    return frozenset(unicodedata.normalize("NFC", w.strip()) for w in words.split(","))


HINGLISH_HELLO = _set("namaskar, namaste, namaskaar, pranam, ram ram, shikayat, shikayat darj, shikayat karni hai, shikayat darj karni hai, darj, darj karo, madad, sahayata")
HELLO = _set("hi, hii, hey, heyy, hello, helo, hellow, helloo, menu, start, namaskar, namaste, namaskaar, pranam, ram ram, good morning, नमस्ते, नमस्कार, मेनू, मेन्यू, राम राम")
YES = _set("yes, y, yess, yes please, confirm, ok yes, haan, haa, han, haan ji, ji haan, ji, theek, theek hai, thik, thik hai, sahi, sahi hai, haan darj karo, ho, hoy, होय, हो, हाँ, हां, हा, जी हाँ, जी हां, हाँ जी, हां जी, जी, ठीक है, सही है, बरोबर, ठीक आहे")
NO = _set("no, n, nope, nahi, nahin, nahi ji, na, naa, mat karo, नहीं, नही, नाही, नको, ना, जी नहीं")
WRONG = _set("wrong, wrong category, not this category, galat, galat hai, galat category, गलत, ग़लत, गलत है, चूक, चुकीचे, चुकीचा")
WAIT = _set("ruko, ruk jao, rukiye, ek minute, wait, रुको, रुकिए, थांबा")
CANCEL = _set("cancel, stop, radd, radd karo, rad karo, cancel karo, band karo, रद्द, रद्द करें, रद्द करो, रद्द करा, बंद करो, बंद करा")
REGISTER = _set("1, १, register, register complaint, complaint, new complaint, shikayat, shikayat darj, shikayat karni hai, shikayat darj karni hai, shikayat darj karo, darj, darj karo, takrar, takrar nondva, शिकायत, शिकायत दर्ज करें, तक्रार, तक्रार नोंदवा")
TRACK = _set("2, २, track, status, track complaint, check status, sthiti, status dekho, shikayat ka status, स्थिति, स्थिती, ट्रैक")
SEVAK = _set("3, ३, sevak, help, madad, sahayata, question, सेवक, मदद, मदत")
LANGUAGE = _set("4, ४, language, bhasha, bhasha badlo, change language, भाषा")
LANGUAGES = {**dict.fromkeys(_set("english, inglish, angrezi, अंग्रेज़ी, अंग्रेजी, इंग्रजी"), "en"), **dict.fromkeys(_set("hindi, हिंदी, हिन्दी"), "hi"),
             **dict.fromkeys(_set("marathi, मराठी"), "mr"), "hinglish": "hinglish"}
LANGUAGE_NUMBERS = {"1": "en", "2": "mr", "3": "hi", "4": "hinglish", "१": "en", "२": "mr", "३": "hi", "४": "hinglish"}

# Shows the numbers and stops nothing. Whether anyone is alerted is decided by the backend from the citizen's own words.
_URGENT = re.compile(
    r"\b(fire|accident|unconscious|bleeding|heart attack|attacked|attack|drowning|electrocuted|electric shock|snake ?bite|suicide|ambulance|can'?t breathe"
    r"|aag|khoon|khun|behosh|hamla|haadsa|hadsa|durghatna|apghat|saap ne kaata|doob raha|doob rahi|jaan ka khatra|dil ka daura"
    r"|current(?! (?:status|address|location|situation|time|case|complaint|department)))\b"
    r"|आग|खून|ख़ून|रक्तस्त्राव|बेहोश|बेशुद्ध|हमला|हल्ला|अपघात|दुर्घटना|हादसा|करंट|साप चावला|सांप ने काट|दिल का दौरा|हृदयविकार|आत्महत्या|बुडत|डूब रह", re.IGNORECASE)
_NOT_URGENT = re.compile(r"\b(fire (?:station|brigade|engine|safety|extinguisher|department)|accident[- ]prone)\b|आगे|आगामी|आगमन|जागा|भाग", re.IGNORECASE)


def is_urgent(text: str) -> bool:
    return bool(_URGENT.search(_NOT_URGENT.sub(" ", unicodedata.normalize("NFC", text))))


def guess_language(text: str) -> str | None:
    """From the first words, until the citizen chooses."""
    if not re.search(r"[\u0900-\u097f]", text):
        return "hinglish" if plain(text) in HINGLISH_HELLO else None
    if re.search(r"नमस्कार|आहे|नाही|तक्रार|होय|मदत|झाल|माझ", text):
        return "mr"
    return "hi" if re.search(r"नमस्ते|है|नहीं|शिकायत|हाँ|हां|मदद|मेर", text) else "mr"
