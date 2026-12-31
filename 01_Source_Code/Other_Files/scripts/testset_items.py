"""Hand-written data for the Phase 2 multilingual test set (imported by gen_synthetic.py).

Every item carries `english_text`: the English rendering the intake LLM is asked for (translate-then-match,
plan Decision 2), written as a translation of the *redacted* complaint, so phones appear as [PHONE].
Renderings are deliberately not word-for-word copies of the English original: they mimic machine-translation
variance so duplicate scoring is tested on paraphrase, not identity.

Relations (for precision/recall analysis; only `dup_group` defines a true duplicate):
- near_miss: same department and locality as group `of`, different issue -> NOT a duplicate.
- same_issue_elsewhere: same issue as group `of`, different locality -> NOT a duplicate.
- stale_repeat: same issue and place as group `of`, months later (`day_offset`) -> NOT a duplicate of the open
  case (outside the time window); a candidate for "repeated unresolved issue" instead.
`wrong_route`: a plausible but incorrect department for the text, used as a labelled negative for auditor
calibration (plan Decision 5).
"""

# English renderings for the original 60 items. Groups: (group_id, lang) -> text. Singles: index -> text.
EN_GROUP = {
    ("g01", "hi"): "There are big potholes on the main road near Loha bus stand, two bikes fell down yesterday.",
    ("g01", "mr"): "Large potholes on the main road near Loha bus station, two two-wheelers fell yesterday.",
    ("g02", "hi"): "Water pipeline on CIDCO sector road has been leaking for one week, water is getting wasted.",
    ("g02", "mr"): "The water pipeline on CIDCO sector road is leaking since a week, water is going waste.",
    ("g03", "hi"): "Street lights near Mudkhed railway crossing are off for ten days, it stays dark at night.",
    ("g03", "mr"): "Street lamps near Mudkhed railway gate are off since ten days, it is dark at night.",
    ("g04", "hi"): "Garbage has not been picked up in Itwara market street for four days.",
    ("g04", "mr"): "Waste has not been lifted in Itwara market lane for four days.",
    ("g05", "hi"): "Drain is jammed near Degloor school and dirty water is flowing on the road.",
    ("g05", "mr"): "Gutter is clogged near Degloor school and dirty water is flowing onto the road.",
    ("g06", "hi"): "In Islapur drinking water comes only once in eight days, the tanker is also not coming.",
    ("g06", "mr"): "In Islapur drinking water comes only once every eight days, even the tanker does not come.",
    ("g07", "hi"): "The roof of the zilla parishad school in Tamsa is dripping and one wall has a crack.",
    ("g07", "mr"): "The roof of the zilla parishad school at Tamsa is leaking and one wall has cracked.",
    ("g08", "hi"): "The ration shop in Kuntur stays closed most days and gives less grain than our right.",
    ("g08", "mr"): "The ration shop at Kuntur is closed on most days and gives less grain than entitlement.",
    ("g09", "hi"): "At the Mukhed primary health centre there are no doctors in the evening and medicines are finished.",
    ("g09", "mr"): "In Mukhed primary health centre doctors are not there in the evening and medicines have run out.",
    ("g10", "hi"): "The roof of the Bhokar bus shelter is broken and there is no place for passengers to sit.",
    ("g10", "mr"): "The roof of the bus stop at Bhokar is broken and passengers have no place to sit.",
    ("g11", "hi"): "Silt has filled the irrigation canal near Takli, water does not reach the fields.",
    ("g11", "mr"): "The irrigation canal near Takli is filled with silt, water does not reach the farms.",
    ("g12", "hi"): "People are throwing garbage on the open plot behind Ardhapur market, it smells very bad.",
    ("g12", "mr"): "People are dumping waste in the open space behind Ardhapur market, there is a bad stench.",
    ("g13", "hi"): "My old age pension application in Narsi is pending for six months, call me on [PHONE].",
    ("g13", "mr"): "My old age pension application at Narsi is pending for six months, call me on [PHONE].",
    ("g14", "hi"): "Due to last night's storm water entered houses in Wai and the approach road was washed away.",
    ("g14", "mr"): "Last night's storm caused water to enter houses at Wai and the link road got washed away.",
    ("g15", "hi"): "Near Kandhar fort road an electric wire is hanging low and sparks are coming, children play there.",
    ("g15", "mr"): "Near Kandhar fort road the electric wire is dangling low and sparks are falling, children play there.",
}
EN_SINGLE = {
    1: "My name is [PERSON_1]. Near the college some boys harass girls every day and tease them.",
    2: "In Dhanora a child is being made to work at a dhaba and he is beaten.",
    4: "My name is [PERSON_1], in Taroda some people are threatening with weapons, need help immediately.",
    5: "At Sonkhed health centre the information about my treatment is not kept confidential, I was denied treatment.",
    7: "The name is wrong on the 7/12 extract of my land in Sindhi, please correct it.",
    8: "Agriculture assistant has not come to Pota village for months, insects have attacked the soybean.",
    10: "The toys in Shivaji Nagar garden are broken and the lights are off.",
    11: "We have to make repeated rounds of Barad gram panchayat for a birth certificate.",
    13: "The public toilet at Jamb is extremely dirty, there is no water.",
    14: "We are making this same drain complaint in Pangri for the third time, each time it is closed without work.",
}

# New cross-language duplicate groups: (group_id, category_id, taluka, locality, {lang: (text, english, day_offset)}).
EXTRA_DUP_GROUPS = [
    ("g16", "C005", "Nanded", "Taroda", {
        "en": ("Tap water in Taroda is yellow and smells bad, children have stomach upset.",
               "Tap water in Taroda is yellow and smells bad, children have stomach upset.", 0),
        "hi": ("तरोडा में नल का पानी पीला है और बदबू आती है, बच्चों का पेट खराब हो गया है।",
               "In Taroda the tap water is yellow and stinks, children's stomachs are upset.", 1),
        "mr": ("तरोडा येथे नळाचे पाणी पिवळे आहे आणि वास येतो, मुलांचे पोट बिघडले आहे.",
               "At Taroda the tap water is yellowish and has a smell, the children have upset stomachs.", 1),
    }),
    ("g17", "C001", "Bhokar", "Kinhi", {
        "en": ("The Kinhi to Bhokar road has deep potholes after the rain, an ST bus got stuck today.",
               "The Kinhi to Bhokar road has deep potholes after the rain, an ST bus got stuck today.", 0),
        "mr": ("पावसानंतर किन्ही ते भोकर रस्त्यावर खोल खड्डे पडले आहेत, आज एसटी बस अडकली.",
               "After the rain deep potholes formed on the Kinhi to Bhokar road, the ST bus got stuck today.", 2),
    }),
    ("g18", "C009", "Naigaon", "Rui", {
        "hi": ("रुई गांव की मुख्य गली की सारी स्ट्रीट लाइटें दो हफ्ते से बंद हैं।",
               "All street lights in the main lane of Rui village are off for two weeks.", 0),
        "mr": ("रुई गावातील मुख्य गल्लीतले सर्व पथदिवे दोन आठवड्यांपासून बंद आहेत.",
               "All the street lamps in the main lane of Rui village have been off for two weeks.", 3),
    }),
    ("g19", "C015", "Mudkhed", "Mughat", {
        "mr": ("मुगट येथील ग्रामसेवक कार्यालयात येत नाहीत, घरपट्टीच्या पावत्या दिल्या जात नाहीत.",
               "The gram sevak at Mughat does not come to the office, house tax receipts are not being given.", 0),
        "hi": ("मुगट में ग्राम सेवक दफ्तर नहीं आते, घर टैक्स की रसीदें नहीं दी जा रहीं।",
               "In Mughat the village secretary does not come to the office, house tax receipts are not given.", 1),
        "en": ("Gram sevak in Mughat never comes to the panchayat office and does not issue house tax receipts.",
               "Gram sevak in Mughat never comes to the panchayat office and does not issue house tax receipts.", 2),
    }),
    ("g20", "C024", "Loha", "Malgund", {
        "hi": ("मालगुंड के पशु दवाखाने में डॉक्टर नहीं आते, हमारी भैंसें बीमार हैं।",
               "At the Malgund animal dispensary the doctor does not come, our buffaloes are sick.", 0),
        "en": ("No veterinary doctor comes to the Malgund animal dispensary, buffaloes are falling sick.",
               "No veterinary doctor comes to the Malgund animal dispensary, buffaloes are falling sick.", 1),
    }),
    ("g21", "C012", "Kinwat", "Kinwat Town", {
        "en": ("Sewage is overflowing next to the rural hospital in Kinwat town, patients walk through it.",
               "Sewage is overflowing next to the rural hospital in Kinwat town, patients walk through it.", 0),
        "mr": ("किनवट शहरातील ग्रामीण रुग्णालयाशेजारी सांडपाणी वाहत आहे, रुग्णांना त्यातून जावे लागते.",
               "Sewage water is flowing beside the rural hospital in Kinwat city, patients have to walk through it.", 0),
        "hi": ("किनवट शहर के ग्रामीण अस्पताल के बगल में गंदा पानी बह रहा है, मरीजों को उसमें से गुजरना पड़ता है।",
               "Dirty sewage water is flowing next to the rural hospital in Kinwat town, patients must pass through it.", 1),
    }),
    ("g22", "C021", "Himayatnagar", "Himayatnagar Town", {
        "mr": ("हिमायतनगर बसस्थानकातून संध्याकाळी सहानंतर एकही बस नाही, विद्यार्थी अडकून पडतात.",
               "There is no bus from Himayatnagar bus station after six in the evening, students get stranded.", 0),
        "en": ("No buses leave Himayatnagar bus stand after 6 pm and college students are stranded.",
               "No buses leave Himayatnagar bus stand after 6 pm and college students are stranded.", 1),
    }),
    ("g23", "C003", "Ardhapur", "Lahan", {
        "hi": ("लहान गांव में मुख्य पाइपलाइन फटी है, तीन दिन से पानी सड़क पर बह रहा है।",
               "The main pipeline has burst in Lahan village, water is flowing on the road for three days.", 0),
        "mr": ("लहान गावात मुख्य जलवाहिनी फुटली आहे, तीन दिवसांपासून पाणी रस्त्यावर वाहत आहे.",
               "The main water line has burst in Lahan village, water has been flowing on the road for three days.", 0),
        "en": ("Main water pipeline burst in Lahan, water flowing on the road for three days now.",
               "Main water pipeline burst in Lahan, water flowing on the road for three days now.", 1),
    }),
    ("g24", "C008", "Biloli", "Biloli Town", {
        "en": ("The big nala near Biloli market is choked with plastic, rain water is entering shops.",
               "The big nala near Biloli market is choked with plastic, rain water is entering shops.", 0),
        "hi": ("बिलोली बाजार के पास बड़ा नाला प्लास्टिक से जाम है, बारिश का पानी दुकानों में घुस रहा है।",
               "The large drain near Biloli market is blocked with plastic, rain water is going into the shops.", 1),
    }),
    ("g25", "C027", "Hadgaon", "Pimparkhed", {
        "mr": ("पिंपरखेड येथे ओढ्याला पूर आल्याने वीस घरांत पाणी शिरले, लोक शाळेत थांबले आहेत.",
               "Due to the stream flooding at Pimparkhed water entered twenty houses, people are staying in the school.", 0),
        "hi": ("पिंपरखेड में नाले में बाढ़ से बीस घरों में पानी घुस गया, लोग स्कूल में रुके हैं।",
               "In Pimparkhed flooding of the stream put water into twenty houses, people are sheltering in the school.", 0),
    }),
]

# Non-duplicate items: (category_id, taluka, locality, lang, text, english, relation_kind, of_group, day_offset).
RELATED = [
    # near_miss: same department + locality as the group, different issue
    ("C004", "Nanded", "CIDCO", "hi", "सिडको में पानी सिर्फ रात तीन बजे आता है और दबाव बहुत कम रहता है।",
     "In CIDCO water comes only at three at night and the pressure stays very low.", "near_miss", "g02", 0),
    ("C007", "Nanded", "Itwara", "mr", "इतवारा बाजारातील दुकानदार प्लास्टिक कचरा मागच्या नाल्यात फेकतात.",
     "Shopkeepers of Itwara market throw plastic waste into the drain at the back.", "near_miss", "g04", 0),
    ("C002", "Loha", "Loha Town", "en", "The footpath outside Loha tehsil office is broken and has open slabs.",
     "The footpath outside Loha tehsil office is broken and has open slabs.", "near_miss", "g01", 0),
    ("C009", "Mudkhed", "Mudkhed Town", "mr", "मुदखेड बाजारातील पथदिवे दिवसभर चालू राहतात, वीज वाया जाते.",
     "The street lamps in Mudkhed market stay on all day, electricity is wasted.", "near_miss", "g03", 0),
    ("C006", "Degloor", "Degloor Town", "hi", "देगलूर में घंटागाड़ी हफ्ते में सिर्फ एक बार आती है, घरों में कचरा जमा है।",
     "In Degloor the garbage van comes only once a week, waste is piling up in houses.", "near_miss", "g05", 0),
    ("C005", "Kinwat", "Islapur", "en", "The public well water in Islapur has turned green and has worms in it.",
     "The public well water in Islapur has turned green and has worms in it.", "near_miss", "g06", 0),
    ("C012", "Mukhed", "Mukhed Town", "mr", "मुखेड बसस्थानकाजवळचे सार्वजनिक शौचालय तुटले आहे, दरवाजे नाहीत.",
     "The public toilet near Mukhed bus station is broken, there are no doors.", "near_miss", "g09", 0),
    ("C008", "Ardhapur", "Ardhapur Town", "hi", "अर्धापुर बाजार की नाली टूट गई है और पानी घरों के सामने जमा है।",
     "The drain of Ardhapur market is broken and water is collecting in front of houses.", "near_miss", "g12", 0),
    ("C003", "Nanded", "Taroda", "en", "A valve on the Taroda water line is leaking near the temple since Monday.",
     "A valve on the Taroda water line is leaking near the temple since Monday.", "near_miss", "g16", 0),
    ("C011", "Kinwat", "Kinwat Town", "hi", "किनवट ग्रामीण अस्पताल की एम्बुलेंस दो हफ्ते से खराब पड़ी है।",
     "The ambulance of Kinwat rural hospital has been out of order for two weeks.", "near_miss", "g21", 0),
    # same_issue_elsewhere: same issue, different locality
    ("C001", "Mukhed", "Mukhed Town", "en", "Big potholes on the main road near Mukhed bus stand, a scooter fell yesterday.",
     "Big potholes on the main road near Mukhed bus stand, a scooter fell yesterday.", "same_issue_elsewhere", "g01", 0),
    ("C006", "Nanded", "Shivaji Nagar", "hi", "शिवाजी नगर की गली में चार दिन से कचरा नहीं उठाया गया।",
     "Garbage has not been lifted in the Shivaji Nagar lane for four days.", "same_issue_elsewhere", "g04", 0),
    ("C009", "Biloli", "Biloli Town", "mr", "बिलोली रेल्वे फाटकाजवळचे पथदिवे आठ दिवसांपासून बंद आहेत.",
     "Street lamps near Biloli railway gate have been off for eight days.", "same_issue_elsewhere", "g03", 0),
    ("C004", "Kinwat", "Kinwat Town", "mr", "किनवट शहरात आठ दिवसांतून एकदाच पिण्याचे पाणी येते.",
     "In Kinwat town drinking water comes only once in eight days.", "same_issue_elsewhere", "g06", 0),
    ("C025", "Biloli", "Gunj", "hi", "गुंज की राशन दुकान अक्सर बंद रहती है और कम अनाज देती है।",
     "The ration shop in Gunj is often closed and gives less grain.", "same_issue_elsewhere", "g08", 0),
    ("C021", "Bhokar", "Thara", "en", "The bus shelter at Thara has a broken roof and no bench for passengers.",
     "The bus shelter at Thara has a broken roof and no bench for passengers.", "same_issue_elsewhere", "g10", 0),
    ("C003", "Nanded", "Vazirabad", "en", "Water pipeline leaking on Vazirabad main road for a week, water wasted daily.",
     "Water pipeline leaking on Vazirabad main road for a week, water wasted daily.", "same_issue_elsewhere", "g02", 0),
    ("C023", "Umri", "Umri Town", "mr", "उमरी शहराजवळचा कालवा गाळाने भरला आहे, शेतात पाणी येत नाही.",
     "The canal near Umri town is filled with silt, water does not come to the fields.", "same_issue_elsewhere", "g11", 0),
    # stale_repeat: same issue + place, months later
    ("C001", "Loha", "Loha Town", "en", "Potholes are back on the main road near Loha bus stand after the monsoon.",
     "Potholes are back on the main road near Loha bus stand after the monsoon.", "stale_repeat", "g01", 90),
    ("C006", "Nanded", "Itwara", "hi", "इतवारा बाजार गली में फिर से कचरा नहीं उठाया जा रहा।",
     "Again garbage is not being picked up in Itwara market lane.", "stale_repeat", "g04", 60),
    ("C020", "Hadgaon", "Tamsa", "mr", "तामसा जिल्हा परिषद शाळेचे छत पुन्हा गळू लागले आहे.",
     "The roof of the Tamsa zilla parishad school has started leaking again.", "stale_repeat", "g07", 120),
    ("C023", "Umri", "Takli", "en", "The Takli canal is silted up again, no water for the rabi crop.",
     "The Takli canal is silted up again, no water for the rabi crop.", "stale_repeat", "g11", 75),
]

# Wrong-route items: (category_id, taluka, locality, lang, text, english, wrong_department_id, reason).
WRONG_ROUTE = [
    ("C023", "Naigaon", "Rui", "en", "Canal water is not reaching the fields at Rui, the distributary gate is jammed.",
     "Canal water is not reaching the fields at Rui, the distributary gate is jammed.",
     "D002", "mentions water, but irrigation canals belong to Agriculture, not drinking-water supply"),
    ("C005", "Dharmabad", "Babulgaon", "hi", "बाबुलगांव में नल से गंदा पानी आ रहा है, बच्चे बीमार पड़ रहे हैं।",
     "In Babulgaon dirty water is coming from the tap, children are falling ill.",
     "D004", "mentions illness, but tap water quality is the Water Supply Department's"),
    ("C012", "Degloor", "Hanegaon", "mr", "हानेगाव येथील सार्वजनिक शौचालय असुरक्षित आणि घाण आहे, आजार पसरत आहेत.",
     "The public toilet at Hanegaon is unsafe and dirty, diseases are spreading.",
     "D003", "sounds like sanitation, but unsafe public sanitation is listed under Public Health"),
    ("C020", "Mahur", "Anjankhed", "en", "A wall of the government school building in Anjankhed collapsed during the rain.",
     "A wall of the government school building in Anjankhed collapsed during the rain.",
     "D001", "a building repair, but school infrastructure belongs to Education"),
    ("C021", "Umri", "Sindhi", "hi", "सिंधी के बस स्टॉप का शेड टूट गया है, लोग धूप में खड़े रहते हैं।",
     "The shed of the Sindhi bus stop is broken, people stand in the sun.",
     "D001", "a structure repair, but bus stop facilities belong to Transport"),
    ("C016", "Nanded", "Wazirabad", "mr", "वजिराबाद उद्यानातील दिवे बंद आहेत आणि बाक तुटले आहेत.",
     "The lights in the Wazirabad garden are off and the benches are broken.",
     "D005", "mentions lights, but park maintenance belongs to Municipal Administration"),
    ("C019", "Kandhar", "Bahadarpura", "en", "My widow pension under the state scheme has not been credited for five months.",
     "My widow pension under the state scheme has not been credited for five months.",
     "D006", "a government payment, but welfare scheme delays belong to Social Justice"),
    ("C022", "Himayatnagar", "Pathrad", "hi", "पाथरड में कपास पर गुलाबी इल्ली लगी है, कृषि अधिकारी सलाह देने नहीं आए।",
     "In Pathrad pink bollworm has attacked the cotton, the agriculture officer has not come to advise.",
     "D014", "a farm problem, but crop advice is Agriculture, not Animal Husbandry"),
    ("C024", "Ardhapur", "Malegaon", "mr", "मालेगाव येथे शेळ्या मरत आहेत, पशुवैद्यक उपलब्ध नाहीत.",
     "Goats are dying at Malegaon, no veterinary doctor is available.",
     "D004", "sounds like a health emergency, but veterinary access belongs to Animal Husbandry"),
    ("C027", "Mukhed", "Ravi", "en", "Last night's storm blew roofs off ten houses in Ravi and a tree fell on the road.",
     "Last night's storm blew roofs off ten houses in Ravi and a tree fell on the road.",
     "D001", "road blocked, but storm damage belongs to Disaster Management"),
    ("C015", "Dharmabad", "Karkheli", "hi", "करखेली ग्राम पंचायत नए नल कनेक्शन का प्रमाणपत्र नहीं दे रही।",
     "Karkheli gram panchayat is not giving the certificate for a new tap connection.",
     "D002", "mentions a tap connection, but the panchayat service is Rural Development"),
    ("C013", "Kinwat", "Kinwat Town", "en", "My income certificate application at Kinwat tehsil is pending for six weeks.",
     "My income certificate application at Kinwat tehsil is pending for six weeks.",
     "D010", "needed for a welfare scheme, but certificates are issued by Revenue"),
]

# Extra sensitive singles: (category_id, taluka, locality, lang, text, english).
EXTRA_SENSITIVE = [
    ("C026", "Kinwat", "Dhanora", "mr", "धनोरा येथे काही लोक रात्री घरावर दगडफेक करून धमक्या देत आहेत.",
     "At Dhanora some people are throwing stones at the house at night and giving threats."),
    ("C030", "Nanded", "CIDCO", "en", "The CIDCO health centre shared my HIV test result with my employer without consent.",
     "The CIDCO health centre shared my HIV test result with my employer without consent."),
]
