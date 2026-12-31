"""Static citizen-facing strings (spec 4.2): the LLM never composes a statement of fact to the citizen.
Slots are filled from the database only."""
from __future__ import annotations

INTAKE = {
    # Shown instead of an AI summary when the AI could not process the message (R7).
    "AI_UNAVAILABLE_SUMMARY": {
        "en": "Automatic processing is not available right now. An officer will read your complaint exactly as you "
              "wrote it. Please check the details below and confirm.",
        "hi": "अभी स्वचालित प्रक्रिया उपलब्ध नहीं है। एक अधिकारी आपकी शिकायत आपके ही शब्दों में पढ़ेंगे। "
              "कृपया नीचे दी गई जानकारी जाँचें और पुष्टि करें।",
        "mr": "सध्या स्वयंचलित प्रक्रिया उपलब्ध नाही. अधिकारी तुमची तक्रार तुमच्याच शब्दांत वाचतील. "
              "कृपया खालील माहिती तपासा आणि पुष्टी करा.",
    },
    # Used only if the AI reports missing details but gives no question.
    "CLARIFY_DEFAULT": {
        "en": "Please tell us a little more: what is the problem, and where is it?",
        "hi": "कृपया थोड़ा और बताएँ: समस्या क्या है, और कहाँ है?",
        "mr": "कृपया थोडी अधिक माहिती द्या: समस्या काय आहे आणि कुठे आहे?",
    },
}


def intake_text(key: str, language: str) -> str:
    return INTAKE[key].get(language) or INTAKE[key]["en"]


# Notification templates (spec 10.4). Slots: {ticket_id}, {department}, {sla_days}, {status}.
NOTIFICATIONS = {
    "TICKET_RECEIVED_UNDER_REVIEW": {
        "en": "Your complaint {ticket_id} has been received. A grievance officer will review it personally.",
        "hi": "आपकी शिकायत {ticket_id} मिल गई है। एक शिकायत अधिकारी स्वयं इसे देखेंगे।",
        "mr": "तुमची तक्रार {ticket_id} मिळाली आहे. तक्रार अधिकारी स्वतः ती पाहतील.",
    },
    "TICKET_ASSIGNED": {
        "en": "Your complaint {ticket_id} has been sent to {department}. Expected time: {sla_days} days. "
              "You can follow the status in the app.",
        "hi": "आपकी शिकायत {ticket_id} {department} को भेजी गई है। अपेक्षित समय: {sla_days} दिन। "
              "आप ऐप में स्थिति देख सकते हैं।",
        "mr": "तुमची तक्रार {ticket_id} {department} कडे पाठवली आहे. अपेक्षित कालावधी {sla_days} दिवस. "
              "स्थिती अ‍ॅपमध्ये पाहू शकता.",
    },
    "TICKET_IN_PROGRESS": {
        "en": "Work has started on your complaint {ticket_id}.",
        "hi": "आपकी शिकायत {ticket_id} पर काम शुरू हो गया है।",
        "mr": "तुमच्या तक्रारीवर ({ticket_id}) काम सुरू झाले आहे.",
    },
    "RESOLUTION_PROPOSED": {
        "en": "Your complaint {ticket_id} is reported as resolved. Please open the app and confirm whether it is fixed.",
        "hi": "आपकी शिकायत {ticket_id} हल होने की सूचना मिली है। कृपया ऐप खोलकर पुष्टि करें कि समस्या ठीक हुई है या नहीं।",
        "mr": "तुमची तक्रार {ticket_id} सोडवली असल्याचे कळवले आहे. कृपया अ‍ॅप उघडून समस्या सुटली आहे का याची पुष्टी करा.",
    },
    "TICKET_CLOSED": {
        "en": "Your complaint {ticket_id} is closed. Thank you for confirming.",
        "hi": "आपकी शिकायत {ticket_id} बंद कर दी गई है। पुष्टि के लिए धन्यवाद।",
        "mr": "तुमची तक्रार {ticket_id} बंद करण्यात आली आहे. पुष्टी केल्याबद्दल धन्यवाद.",
    },
    "CONFIRM_REMINDER": {
        "en": "Reminder: your complaint {ticket_id} was reported as resolved. Please open the app and tell us whether it is fixed.",
        "hi": "याद दिलाना: आपकी शिकायत {ticket_id} हल होने की सूचना मिली थी। कृपया ऐप खोलकर बताइए कि समस्या ठीक हुई या नहीं।",
        "mr": "आठवण: तुमची तक्रार {ticket_id} सोडवली असल्याचे कळवले होते. कृपया अ‍ॅप उघडून समस्या सुटली का ते सांगा.",
    },
    "TICKET_CLOSED_NO_REPLY": {
        "en": "Your complaint {ticket_id} was closed by an officer because we did not hear back from you. If the problem is not fixed, please file it again and mention this number.",
        "hi": "आपकी ओर से उत्तर न मिलने के कारण अधिकारी ने शिकायत {ticket_id} बंद कर दी है। यदि समस्या ठीक नहीं हुई है, तो कृपया इसे दोबारा दर्ज करें और यह क्रमांक बताएँ।",
        "mr": "तुमच्याकडून उत्तर न आल्यामुळे अधिकाऱ्यांनी तक्रार {ticket_id} बंद केली आहे. समस्या सुटली नसेल, तर कृपया ती पुन्हा नोंदवा आणि हा क्रमांक सांगा.",
    },
    "TICKET_CLOSED_AFTER_REVIEW": {
        "en": "Your complaint {ticket_id} was closed by an officer after reading your feedback. The officer's note is in the app.",
        "hi": "आपकी प्रतिक्रिया पढ़ने के बाद अधिकारी ने शिकायत {ticket_id} बंद कर दी है। अधिकारी की टिप्पणी ऐप में है।",
        "mr": "तुमचा अभिप्राय वाचल्यानंतर अधिकाऱ्यांनी तक्रार {ticket_id} बंद केली आहे. अधिकाऱ्यांची टीप अ‍ॅपमध्ये आहे.",
    },
    "TICKET_REOPENED": {
        "en": "Your complaint {ticket_id} has been reopened and sent to an officer.",
        "hi": "आपकी शिकायत {ticket_id} फिर से खोली गई है और अधिकारी को भेजी गई है।",
        "mr": "तुमची तक्रार {ticket_id} पुन्हा उघडली असून अधिकाऱ्यांकडे पाठवली आहे.",
    },
    "TICKET_ESCALATED": {
        "en": "Your complaint {ticket_id} has been escalated to prevent delay.",
        "hi": "देरी रोकने के लिए आपकी शिकायत {ticket_id} उच्च स्तर पर भेजी गई है।",
        "mr": "विलंब टाळण्यासाठी तुमची तक्रार {ticket_id} वरिष्ठ स्तरावर पाठवली आहे.",
    },
    # Live policy updates (docs/DECISIONS.md #179).
    "POLICY_UPDATED": {
        "en": "The rules for complaint {ticket_id} have changed. It is now with {department}. Time allowed: {sla_days} days, "
              "counted from the day you submitted it. Your complaint number and its history stay the same.",
        "hi": "शिकायत {ticket_id} के नियम बदले हैं। अब यह {department} के पास है। दिया गया समय: {sla_days} दिन, "
              "जिस दिन आपने शिकायत दर्ज की उसी दिन से। आपका शिकायत क्रमांक और उसका इतिहास वही रहेगा।",
        "mr": "तक्रार {ticket_id} चे नियम बदलले आहेत. आता ती {department} कडे आहे. दिलेला कालावधी: {sla_days} दिवस, "
              "तुम्ही तक्रार नोंदवली त्या दिवसापासून. तुमचा तक्रार क्रमांक आणि त्याचा इतिहास तोच राहील.",
    },
    "DETAILS_REMINDER": {
        "en": "Reminder: complaint {ticket_id} still has a question waiting for you. Please open it in the app and answer. "
              "It stays open and is being handled meanwhile; not answering never closes it.",
        "hi": "याद दिलाना: शिकायत {ticket_id} में एक प्रश्न अब भी आपके उत्तर की प्रतीक्षा में है। कृपया ऐप में उसे खोलकर उत्तर दें। "
              "शिकायत खुली है और उस पर काम जारी है; उत्तर न देने से वह कभी बंद नहीं होगी।",
        "mr": "आठवण: तक्रार {ticket_id} मधील एक प्रश्न अजून तुमच्या उत्तराची वाट पाहत आहे. कृपया अ‍ॅपमध्ये ती उघडून उत्तर द्या. "
              "तक्रार उघडी आहे आणि तिच्यावर काम सुरू आहे; उत्तर न दिल्याने ती कधीही बंद होणार नाही.",
    },
    "MORE_DETAILS_NEEDED": {
        "en": "We need a little more information for complaint {ticket_id}. Please open it in the app and answer the "
              "question shown there. Your complaint keeps its place and is being handled meanwhile.",
        "hi": "शिकायत {ticket_id} के लिए हमें थोड़ी और जानकारी चाहिए। कृपया ऐप में इसे खोलें और वहाँ दिखे प्रश्न का उत्तर दें। "
              "इस बीच आपकी शिकायत अपनी जगह पर है और उस पर काम जारी है।",
        "mr": "तक्रार {ticket_id} साठी आम्हाला थोडी अधिक माहिती हवी आहे. कृपया ॲपमध्ये ती उघडा आणि तिथे दिसणाऱ्या प्रश्नाचे उत्तर द्या. "
              "दरम्यान तुमची तक्रार तिच्या जागी आहे आणि तिच्यावर काम सुरू आहे.",
    },
    "DUPLICATE_LINKED": {
        "en": "Your complaint is linked to a larger issue in your area. It keeps its own number {ticket_id}.",
        "hi": "आपकी शिकायत आपके इलाके की एक बड़ी समस्या से जुड़ी है। इसका अपना क्रमांक {ticket_id} बना रहेगा।",
        "mr": "तुमची तक्रार तुमच्या परिसरातील मोठ्या समस्येशी जोडली आहे. तिचा स्वतःचा क्रमांक {ticket_id} कायम राहील.",
    },
}

# Used instead of the department name when the citizen's identity is protected: the name itself can reveal the topic.
NEUTRAL_DEPARTMENT = {"en": "the responsible department", "hi": "संबंधित विभाग", "mr": "संबंधित विभाग"}

DEFAULT_RESOLUTION = {
    "en": "Work reported as complete by: {department}.",
    "hi": "काम पूरा होने की सूचना देने वाला विभाग: {department}।",
    "mr": "काम पूर्ण झाल्याचे कळवणारा विभाग: {department}.",
}


# The subject line of the email for each notification, and the line that leads to the tracker (docs/DECISIONS.md
# #203). Fixed words only: nothing about the complaint itself is put in a subject.
EMAIL_SUBJECTS = {
    "TICKET_RECEIVED_UNDER_REVIEW": {"en": "Complaint received", "hi": "शिकायत प्राप्त हुई", "mr": "तक्रार मिळाली"},
    "TICKET_ASSIGNED": {"en": "Sent to the department", "hi": "विभाग को भेजी गई", "mr": "विभागाकडे पाठवली"},
    "TICKET_IN_PROGRESS": {"en": "Work has started", "hi": "काम शुरू हो गया है", "mr": "काम सुरू झाले आहे"},
    "RESOLUTION_PROPOSED": {"en": "Resolved, please confirm", "hi": "समाधान हुआ, कृपया पुष्टि करें", "mr": "निराकरण झाले, कृपया पुष्टी करा"},
    "TICKET_CLOSED": {"en": "Complaint closed", "hi": "शिकायत बंद की गई", "mr": "तक्रार बंद केली"},
    "CONFIRM_REMINDER": {"en": "Reminder: is the problem solved?", "hi": "स्मरण: क्या समस्या हल हुई?", "mr": "स्मरण: समस्या सुटली का?"},
    "TICKET_CLOSED_NO_REPLY": {"en": "Complaint closed", "hi": "शिकायत बंद की गई", "mr": "तक्रार बंद केली"},
    "TICKET_CLOSED_AFTER_REVIEW": {"en": "Complaint closed after review", "hi": "समीक्षा के बाद शिकायत बंद", "mr": "पुनरावलोकनानंतर तक्रार बंद"},
    "TICKET_REOPENED": {"en": "Complaint reopened", "hi": "शिकायत फिर से खोली गई", "mr": "तक्रार पुन्हा उघडली"},
    "TICKET_ESCALATED": {"en": "Sent to a senior officer", "hi": "वरिष्ठ अधिकारी को भेजी गई", "mr": "वरिष्ठ अधिकाऱ्याकडे पाठवली"},
    "MORE_DETAILS_NEEDED": {"en": "More details needed", "hi": "अधिक जानकारी चाहिए", "mr": "अधिक माहिती हवी आहे"},
    "DETAILS_REMINDER": {"en": "Reminder: more details needed", "hi": "स्मरण: अधिक जानकारी चाहिए", "mr": "स्मरण: अधिक माहिती हवी आहे"},
}
EMAIL_SUBJECT_DEFAULT = {"en": "Update on your complaint", "hi": "आपकी शिकायत की जानकारी", "mr": "तुमच्या तक्रारीची माहिती"}
EMAIL_TRACK_LINE = {"en": "See your complaint here: {url}", "hi": "अपनी शिकायत यहाँ देखें: {url}", "mr": "तुमची तक्रार येथे पहा: {url}"}


def localized(table: dict[str, str], language: str, **slots: object) -> str:
    return (table.get(language) or table["en"]).format(**slots)


# Offered to the officer as a starting text when the AI may not or cannot draft the resolution note.
DRAFT_REPLY = {
    "en": "Your complaint {ticket_id} has been attended to by the department. Please confirm whether the problem is solved.",
    "hi": "आपकी शिकायत {ticket_id} पर विभाग ने कार्रवाई की है। कृपया बताएँ कि समस्या हल हुई या नहीं।",
    "mr": "तुमच्या तक्रारीवर {ticket_id} विभागाने कार्यवाही केली आहे. समस्या सुटली का ते कृपया कळवा.",
}

# Static parts of the "why was it sent here?" card, used when the AI may not or cannot write it. Every sentence is true
# on its own; the code picks those that apply.
WHY = {
    "MATCHED": {
        "en": "Your complaint was matched to the official category \"{category}\".",
        "hi": "आपकी शिकायत को आधिकारिक श्रेणी \"{category}\" में रखा गया है।",
        "mr": "तुमची तक्रार \"{category}\" या अधिकृत प्रकारात नोंदवली आहे.",
    },
    "SENT": {
        "en": "That category is handled by {department}, so it was sent there.",
        "hi": "यह श्रेणी {department} देखता है, इसलिए इसे वहाँ भेजा गया है।",
        "mr": "हा प्रकार {department} पाहतो, म्हणून ती तिथे पाठवली आहे.",
    },
    "OFFICER": {
        "en": "A grievance officer checks it personally. Reason: {reason}",
        "hi": "एक शिकायत अधिकारी स्वयं इसे देखते हैं। कारण: {reason}",
        "mr": "तक्रार अधिकारी स्वतः ती पाहतात. कारण: {reason}",
    },
    "SLA": {
        "en": "The time set for this kind of complaint is {sla_days} days.",
        "hi": "इस तरह की शिकायत के लिए तय समय {sla_days} दिन है।",
        "mr": "अशा तक्रारीसाठी ठरलेला कालावधी {sla_days} दिवस आहे.",
    },
    "SIMILAR": {
        "en": "{count} similar past cases were found to help the officer.",
        "hi": "अधिकारी की मदद के लिए ऐसे {count} पुराने मामले मिले।",
        "mr": "अधिकाऱ्यांच्या मदतीसाठी अशी {count} जुनी प्रकरणे सापडली.",
    },
}

# Plain words for the main policy rule. R1 to R3 stay general on purpose: the card may be read by someone else at home.
WHY_REASON = {
    "R0_NO_CATEGORY": {
        "en": "no official category could be chosen automatically.",
        "hi": "कोई आधिकारिक श्रेणी अपने आप तय नहीं हो सकी।",
        "mr": "अधिकृत प्रकार आपोआप ठरवता आला नाही.",
    },
    "R1_SENSITIVE": {
        "en": "complaints of this kind are always handled by a person.",
        "hi": "इस तरह की शिकायतें हमेशा कोई व्यक्ति ही देखता है।",
        "mr": "अशा तक्रारी नेहमी व्यक्तीच हाताळते.",
    },
    "R4_LOW_CONFIDENCE": {
        "en": "the system was not sure enough about the category.",
        "hi": "सिस्टम को श्रेणी के बारे में पूरा भरोसा नहीं था।",
        "mr": "प्रणालीला प्रकाराबद्दल पुरेशी खात्री नव्हती.",
    },
    "R5_RISK_SIGNAL": {
        "en": "the complaint mentions a possible risk to a person.",
        "hi": "शिकायत में किसी व्यक्ति को संभावित खतरे का उल्लेख है।",
        "mr": "तक्रारीत एखाद्या व्यक्तीला संभाव्य धोक्याचा उल्लेख आहे.",
    },
    "R6_DISPUTE_REOPENED": {
        "en": "you told us that the problem is not fixed.",
        "hi": "आपने बताया कि समस्या ठीक नहीं हुई है।",
        "mr": "समस्या सुटलेली नाही असे तुम्ही कळवले.",
    },
    "R7_LLM_UNAVAILABLE": {
        "en": "automatic processing was not available.",
        "hi": "स्वचालित प्रक्रिया उपलब्ध नहीं थी।",
        "mr": "स्वयंचलित प्रक्रिया उपलब्ध नव्हती.",
    },
    "R8_PROMPT_INJECTION": {
        "en": "part of the text needs to be read by a person.",
        "hi": "लिखे हुए कुछ हिस्से को किसी व्यक्ति द्वारा पढ़ना ज़रूरी है।",
        "mr": "मजकुराचा काही भाग व्यक्तीने वाचणे आवश्यक आहे.",
    },
}
WHY_REASON["R2_IDENTITY_HIDING"] = WHY_REASON["R3_AUTO_NOT_ALLOWED"] = WHY_REASON["R9_LOCAL_REVIEW"] = WHY_REASON["R1_SENSITIVE"]
WHY_REASON["R_AUTO_OK"] = {
    "en": "one step needed a person's attention.",
    "hi": "एक चरण पर किसी व्यक्ति का ध्यान ज़रूरी था।",
    "mr": "एका टप्प्यावर व्यक्तीचे लक्ष आवश्यक होते.",
}
