"""
Static FAQ answers (13 official FAQs, English + Bangla).

If a user's question is one of these FAQs, the answer below is returned as-is:
no retrieval and no LLM call. Anything that does not match returns None and
the normal pipeline runs.

To add or edit an FAQ: change an entry in FAQS (example questions, keyword
rules, answers). Nothing else needs to change.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from ngoab.utils.language_detector import detect_language, reply_style
from ngoab.utils.text_utils import bn_to_en_digits

FAQS: list[dict] = [
    {
        "id": 1,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'How is a registration application processed?',
            'নিবন্ধন আবেদন কীভাবে প্রক্রিয়াকৃত হয়?',
            'registration application kivabe process hoy',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('registration|register|নিবন্ধন|nibondhon|nibandhan', 'application|apply|আবেদন|abedon', 'process|processed|processing|handled|প্রক্রিয়া|prokriya|procedure|kivabe hoy|kibhabe hoy'),
        ],
        "answer_en": """The application must be submitted to the Director General on Form FD-1 along with the prescribed fee. It must include proof of the source and amount of the grant, and a plan for how the funds will be used. If the application appears to be in order, the Director General will send it to the Ministry of Home Affairs and the Financial Institutions Division for their opinions. If these agencies do not give their opinions within the prescribed time, the Director General may issue the certificate based on your application. This avoids the application being held up due to undue delay.""",
        "answer_bn": """নির্ধারিত পদ্ধতিতে ফি দিয়ে মহাপরিচালকের কাছে এফডি-১ ফরমে আবেদন করতে হবে। আবেদনে অনুদানের উৎস ও পরিমাণের প্রমাণ এবং তহবিল ব্যবহারের পরিকল্পনা থাকতে হবে। আবেদনটি সঠিক মনে হলে মহাপরিচালক তা স্বরাষ্ট্র মন্ত্রণালয় ও আর্থিক প্রতিষ্ঠান বিভাগের মতামতের জন্য পাঠাবেন। নির্ধারিত সময়ের মধ্যে সংশ্লিষ্ট সংস্থাগুলো মতামত না দিলে মহাপরিচালক আপনার আবেদনের ভিত্তিতে সনদ ইস্যু করতে পারেন। এতে অযথা বিলম্বের কারণে আবেদন আটকে থাকার বিষয়টি এড়ানো যায়।""",
    },
    {
        "id": 2,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'What is the validity period of registration now, and when should we renew?',
            'নিবন্ধনের মেয়াদ এখন কত এবং কখন নবায়ন করবো?',
            'registration er meyad koto ebong kokhon renew korbo',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('validity|valid|how long|মেয়াদ|meyad|meead|expire|expiry', 'registration|certificate|সনদ|নিবন্ধন|nibondhon|sonod'),
            ('renew|renewal|নবায়ন|nobayon|noboyon', 'when|কখন|kokhon|kobe|কবে|deadline|before|আগে|age|how early|period'),
        ],
        "answer_en": """The validity of the registration and renewal certificate is 10 (ten) years from the date stated on the certificate. An application for renewal, with the prescribed fee, must be submitted 6 (six) months before the certificate expires (use Form FD-8). If the application is submitted within the prescribed time, the organization may continue its activities even after the certificate expires, until the Director General disposes of the application. When deciding on renewal, the activities of the past 5 (five) years will be reviewed.""",
        "answer_bn": """নিবন্ধন ও নবায়ন সনদের মেয়াদ সনদে উল্লেখিত তারিখ থেকে ১০ (দশ) বছর। সনদের মেয়াদ শেষ হওয়ার ৬ (ছয়) মাস আগে নির্ধারিত ফি দিয়ে নবায়নের জন্য আবেদন করতে হবে (এফডি-৮ ব্যবহার করুন)। নির্ধারিত সময়ের মধ্যে আবেদন করলে সনদের মেয়াদ শেষ হয়ে গেলেও মহাপরিচালক আবেদনটি নিষ্পত্তি না করা পর্যন্ত কার্যক্রম চালিয়ে যেতে পারবেন। নবায়নের সিদ্ধান্ত নেওয়ার সময় বিগত ৫ (পাঁচ) বছরের কার্যক্রম পর্যালোচনা করা হবে।""",
    },
    {
        "id": 3,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'Is project approval always required before receiving a foreign grant?',
            'বৈদেশিক অনুদান গ্রহণের পূর্বে কি সবসময় প্রকল্প অনুমোদন লাগে?',
            'foreign grant nite ki shobshomoy project approval lage',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('project approval|approval|prokolpo onumodon|onumodon|প্রকল্প অনুমোদন|অনুমোদন', 'foreign grant|foreign donation|grant|donation|অনুদান|onudan'),
            ('50 lakh|50 lac|50 lakhs|৫০ লক্ষ|50 lokkho|50 lakkho', 'approval|grant|donation|অনুমোদন|অনুদান|onudan|onumodon'),
        ],
        "answer_en": """As a general rule, no NGO may receive a foreign grant without the Bureau's project approval. The project proposal form (FD-6) must be used for this. However, there are some exceptions. For grants of up to BDT 50 (fifty) lakh per year, project approval is not required. The condition is that the Bureau must be informed in advance about all activities and the areas of operation, and an audit report from an audit firm enlisted with the Bureau must be submitted within the prescribed time after the project ends. For subsequent phases of the same project in an unchanged area, or for projects covering the administrative expenses of a foreign NGO, there is no need to seek the ministry's opinion afresh.""",
        "answer_bn": """সাধারণ নিয়ম অনুযায়ী, ব্যুরোর প্রকল্প অনুমোদন ছাড়া কোনো এনজিও বৈদেশিক অনুদান গ্রহণ করতে পারবে না। এর জন্য প্রকল্প প্রস্তাব ফরম (এফডি-৬) ব্যবহার করতে হবে। তবে কিছু ব্যতিক্রম রয়েছে। বছরে ৫০ (পঞ্চাশ) লক্ষ টাকা পর্যন্ত অনুদানের ক্ষেত্রে প্রকল্প অনুমোদনের প্রয়োজন নেই। তবে শর্ত হলো, সব কার্যক্রম ও কার্যক্রমের এলাকা সম্পর্কে ব্যুরোকে আগে জানাতে হবে এবং প্রকল্প শেষ হওয়ার পর নির্ধারিত সময়ের মধ্যে ব্যুরোর তালিকাভুক্ত অডিট ফার্মের নিরীক্ষা প্রতিবেদন জমা দিতে হবে। একই প্রকল্পের অপরিবর্তিত এলাকায় পরবর্তী পর্যায়ের কার্যক্রমের জন্য বা বিদেশি এনজিওর প্রশাসনিক ব্যয়ের প্রকল্পের ক্ষেত্রে নতুন করে মন্ত্রণালয়ের মতামত নেওয়ার প্রয়োজন নেই।""",
    },
    {
        "id": 4,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'What is the new “Institutional Support Fund”?',
            'নতুন “প্রাতিষ্ঠানিক সহায়তা তহবিল” কী?',
            'notun institutional support fund ki',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('institutional support|institutional fund|core fund|core funding|overhead fund|প্রাতিষ্ঠানিক সহায়তা|প্রাতিষ্ঠানিক|prostishthanik|protisthanik|prathisthanik|clause 3a|৩ক', 'what|কী|কি|ki|ke|meaning|মানে|mane|explain|define|about|new|notun|নতুন|clause|3a|৩ক|bujhao|বুঝাও'),
        ],
        "answer_en": """Under the new clause 3A, this is a grant that a donor gives to an NGO separately from, or outside of, project support. With the Bureau's approval, this grant can be used as institutional support for carrying out voluntary activities. This gives core or overhead funding recognition as a separate and approvable fund. In other words, it is not mandatory to include all types of expenses within a project's budget. Detailed conditions in this regard will be set through rules.""",
        "answer_bn": """নতুন ৩ক দফা অনুযায়ী, এটি এমন একটি অনুদান, যা কোনো দাতা প্রকল্প সহায়তার বাইরে বা আলাদাভাবে কোনো এনজিওকে প্রদান করে। ব্যুরোর অনুমোদন নিয়ে এই অনুদান স্বেচ্ছাসেবামূলক কার্যক্রম পরিচালনার জন্য প্রাতিষ্ঠানিক সহায়তা হিসেবে ব্যবহার করা যাবে। এর মাধ্যমে কোর বা ওভারহেড তহবিলকে একটি পৃথক ও অনুমোদনযোগ্য তহবিল হিসেবে স্বীকৃতি দেওয়া হয়েছে। অর্থাৎ, সব ধরনের ব্যয় প্রকল্পের বাজেটের মধ্যে অন্তর্ভুক্ত করা বাধ্যতামূলক নয়। এ সংক্রান্ত বিস্তারিত শর্ত বিধিমালার মাধ্যমে নির্ধারণ করা হবে।""",
    },
    {
        "id": 5,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'Does an individual have to register?',
            'কোনো ব্যক্তিকে কি নিবন্ধন করতে হবে?',
            'ekjon bekti ke ki registration korte hobe',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('individual|individuals|an individual|ব্যক্তি|bekti|byakti|bektike', 'register|registration|registered|নিবন্ধন|nibondhon|nibandhan', 'have to|has to|need to|needs to|must|required|mandatory|obligatory|করতে হবে|korte hobe|বাধ্যতামূলক|আবশ্যক'),
        ],
        "answer_en": """No, an individual who receives a foreign grant for voluntary activities does not need to register. However, the Bureau's approval must be obtained for this. On the other hand, no organization or NGO may receive foreign grants or carry out voluntary activities without registration with the Bureau.""",
        "answer_bn": """না, স্বেচ্ছাসেবামূলক কার্যক্রমের জন্য বৈদেশিক অনুদান গ্রহণকারী ব্যক্তির নিবন্ধনের প্রয়োজন নেই। তবে এ জন্য ব্যুরোর অনুমোদন নিতে হবে। অন্যদিকে, কোনো সংস্থা বা এনজিও ব্যুরোর নিবন্ধন ছাড়া বৈদেশিক অনুদান গ্রহণ বা স্বেচ্ছাসেবামূলক কার্যক্রম পরিচালনা করতে পারবে না।""",
    },
    {
        "id": 6,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'Is there any limit on administrative expenses?',
            'প্রশাসনিক ব্যয়ের কি কোনো সীমা আছে?',
            'proshasonik khoroch er ki kono sima ache',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('administrative|admin cost|admin expense|admin expenses|overhead|প্রশাসনিক|proshasonik|prosasonik|admin khoroch|admin kharach', 'limit|cap|maximum|max|percent|percentage|%|শতাংশ|সীমা|sima|shotangsho|shatangsho|koto|how much|highest|beshi'),
        ],
        "answer_en": """Yes. No more than 20 (twenty) percent of a project's total approved cost may be spent on administration. Form FD-6 requires stating the ratio of administrative expenses to total project cost. Therefore, the budget must be prepared within this limit from the very beginning.""",
        "answer_bn": """হ্যাঁ। কোনো প্রকল্পের অনুমোদিত মোট ব্যয়ের ২০ (বিশ) শতাংশের বেশি প্রশাসনিক খাতে ব্যয় করা যাবে না। এফডি-৬ ফরমে মোট প্রকল্প ব্যয়ের সঙ্গে প্রশাসনিক ব্যয়ের অনুপাত উল্লেখ করতে হয়। তাই শুরু থেকেই এই সীমার মধ্যে রেখে বাজেট তৈরি করতে হবে।""",
    },
    {
        "id": 7,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'What should we do if the ministry holds up our project proposal?',
            'মন্ত্রণালয় আমাদের প্রকল্প প্রস্তাব আটকে রাখলে কী করতে হবে?',
            'montronaloy amader project proposal atke rakhle ki korbo',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('ministry|division|mantronaloy|montronaloy|montronalay|মন্ত্রণালয়|বিভাগ', 'hold|holds|held|delay|delays|delayed|stuck|pending|not respond|no response|not reply|not give|doesn t give|does not give|আটক|দেরি|deri|atke|atkiye|atkay', 'proposal|project|প্রস্তাব|prostab|prokolpo|প্রকল্প'),
        ],
        "answer_en": """If the relevant ministry or division does not give its opinion within the prescribed time, the Director General may approve the proposal. In this case, clearance from any other agency will not be required. The Director General may also advise amendments to the proposal within a specified time. However, these amendments cannot conflict with the main objectives of the project. If the Director General considers a ministry's opinion unnecessary or unacceptable, the matter will be sent to the office of the Prime Minister or the Chief Adviser for direction.""",
        "answer_bn": """সংশ্লিষ্ট মন্ত্রণালয় বা বিভাগ নির্ধারিত সময়ের মধ্যে মতামত না দিলে মহাপরিচালক প্রস্তাবটি অনুমোদন করতে পারেন। এ ক্ষেত্রে অন্য কোনো সংস্থার ছাড়পত্রের প্রয়োজন হবে না। মহাপরিচালক নির্দিষ্ট সময়ের মধ্যে প্রস্তাব সংশোধনের পরামর্শও দিতে পারেন। তবে এসব সংশোধন প্রকল্পের মূল উদ্দেশ্যের সঙ্গে সাংঘর্ষিক হতে পারবে না। মহাপরিচালক কোনো মন্ত্রণালয়ের মতামত অপ্রয়োজনীয় বা গ্রহণযোগ্য নয় বলে মনে করলে বিষয়টি নির্দেশনার জন্য প্রধানমন্ত্রীর বা প্রধান উপদেষ্টার কার্যালয়ে পাঠানো হবে।""",
    },
    {
        "id": 8,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'Which forms are used for fund flows and reporting?',
            'অর্থের প্রবাহ ও প্রতিবেদন কোন কোন ফরমে?',
            'fund flow o reporting er jonno kon kon form',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('which form|what form|which forms|what forms|kon form|kon kon form|কোন ফরম|কোন কোন ফরম|কোন ফর্ম|কোন কোন ফর্ম', 'fund|flow|report|reporting|grant|goods|donation|অর্থ|প্রবাহ|প্রতিবেদন|তহবিল|অনুদান|onudan|tohobil|protibedon|ortho'),
            ('unsc|security council|sanction|sanctions|নিরাপত্তা পরিষদ|নিষেধাজ্ঞা|nishedhagga|nirapotta porishod', 'donor|donors|দাতা|data|money laundering|terror|laundering|list|তালিকা|check|verify|screening|screened|যাচাই|jachai'),
        ],
        "answer_en": """Use Form FD-6 for the project proposal and budget, FD-2 for applying to use funds, FC-1 for one-time foreign grants, FD-3 for the statement of funds received in the previous year, and FD-5 when the grant comes in the form of goods instead of cash. In Forms FD-6, FC-1, and the fund-related forms, you must confirm whether the donor has been screened against the United Nations Security Council (UNSC) sanctions lists on money laundering and terrorist financing. This screening should not be treated as a mere formality; it must be carried out regularly.""",
        "answer_bn": """প্রকল্প প্রস্তাব ও বাজেটের জন্য এফডি-৬, তহবিল ব্যবহারের আবেদনের জন্য এফডি-২, এককালীন বৈদেশিক অনুদানের জন্য এফসি-১, বিগত বছরে প্রাপ্ত তহবিলের বিবরণের জন্য এফডি-৩ এবং অনুদান নগদ অর্থের পরিবর্তে পণ্য আকারে এলে এফডি-৫ ফরম ব্যবহার করতে হবে। এফডি-৬, এফসি-১ এবং তহবিল সংক্রান্ত ফরমে দাতাকে জাতিসংঘ নিরাপত্তা পরিষদের (ইউএনএসসি) মানি লন্ডারিং ও সন্ত্রাসে অর্থায়ন সংক্রান্ত নিষেধাজ্ঞার তালিকার সঙ্গে যাচাই করা হয়েছে কি না, তা নিশ্চিত করতে হবে। এই যাচাইকে শুধু আনুষ্ঠানিকতা হিসেবে না দেখে নিয়মিতভাবে পালন করতে হবে।""",
    },
    {
        "id": 9,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'How do we appoint foreign consultants, experts, or officials?',
            'বিদেশি পরামর্শক, বিশেষজ্ঞ বা কর্মকর্তা কীভাবে নিয়োগ করবো?',
            'bideshi poramorshok ba bisheshoggo kivabe niyog dibo',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('foreign|foreigner|foreigners|expatriate|bideshi|bidesi|বিদেশি|বিদেশী', 'consultant|consultants|expert|experts|official|officials|staff|employee|employees|national|nationals|nagorik|পরামর্শক|বিশেষজ্ঞ|কর্মকর্তা|নাগরিক|poramorshok|bisheshoggo|kormokorta', 'appoint|appointing|appointment|hire|hiring|recruit|employ|engage|নিয়োগ|niyog|niyogh'),
            ('work permit|ওয়ার্ক পারমিট|workpermit',),
        ],
        "answer_en": """To obtain security clearance for appointment or extension of term, an application must be submitted to the Director General on Form FD-9. The appointment must be within the person-month limit approved in the project proposal. After the preliminary review, the Director General will send the application to the Ministry of Home Affairs for its opinion. If the Ministry of Home Affairs does not give any opinion within the prescribed time, the Director General may approve the application, stating the reasons in writing. For the approved term, a work permit must be applied for separately on Form FD-9/1.""",
        "answer_bn": """নিয়োগ বা মেয়াদ বাড়ানোর জন্য নিরাপত্তা ছাড়পত্র পেতে মহাপরিচালকের কাছে এফডি-৯ ফরমে আবেদন করতে হবে। এ ক্ষেত্রে প্রকল্প প্রস্তাবে অনুমোদিত পার্সন-মান্থের সীমার মধ্যে থাকতে হবে। মহাপরিচালক প্রাথমিক যাচাই শেষে মতামতের জন্য আবেদনটি স্বরাষ্ট্র মন্ত্রণালয়ে পাঠাবেন। নির্ধারিত সময়ের মধ্যে স্বরাষ্ট্র মন্ত্রণালয় কোনো মতামত না দিলে মহাপরিচালক লিখিত কারণ উল্লেখ করে আবেদনটি অনুমোদন করতে পারেন। অনুমোদিত মেয়াদের জন্য আলাদাভাবে এফডি-৯/১ ফরমে ওয়ার্ক পারমিটের আবেদন করতে হবে।""",
    },
    {
        "id": 10,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'One of our staff members is traveling abroad using project funds. What should we do?',
            'আমাদের একজন কর্মী প্রকল্পের অর্থে বিদেশ ভ্রমণে যাচ্ছেন। কী করতে হবে?',
            'amader ekjon kormi project er taka diye bideshe jachchen ki korte hobe',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('travel|travelling|traveling|trip|visit|ভ্রমণ|bhromon|vromon|bhraman|সফর|jachchen|jachhen|jabe', 'abroad|overseas|foreign|বিদেশ|bidesh|bideshe|bideshey'),
            ('section 8a|8a|৮ক', 'travel|ভ্রমণ|bhromon|vromon|abroad|বিদেশ'),
        ],
        "answer_en": """Under the new section 8A, if a person engaged in a project travels abroad for project-related work using approved project funds, the NGO must include the details of that travel in its annual report. This is not a step requiring prior permission; rather, it is a reporting obligation. Therefore, travel information should be recorded immediately to keep the annual report accurate.""",
        "answer_bn": """নতুন ৮ক ধারা অনুযায়ী, প্রকল্পে নিয়োজিত কোনো ব্যক্তি অনুমোদিত প্রকল্পের তহবিল ব্যবহার করে প্রকল্প-সংশ্লিষ্ট কাজে বিদেশ ভ্রমণ করলে এনজিওকে সেই ভ্রমণের বিবরণ বার্ষিক প্রতিবেদনে উল্লেখ করতে হবে। এটি আগে থেকে অনুমতি নেওয়ার কোনো ধাপ নয়; বরং এটি একটি প্রতিবেদন দাখিলের দায়িত্ব। তাই বার্ষিক প্রতিবেদন সঠিক রাখতে ভ্রমণের তথ্য সঙ্গে সঙ্গে নথিভুক্ত করে রাখতে হবে।""",
    },
    {
        "id": 11,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'What are the audit requirements?',
            'নিরীক্ষা সংক্রান্ত বাধ্যবাধকতা কী?',
            'audit shomporkito badhyobadhokota ki',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('audit|audits|auditing|নিরীক্ষা|অডিট|nirikkha|nirikha|odit|chartered accountant|ca firm', 'requirement|requirements|obligation|obligations|mandatory|compulsory|required|need|needed|বাধ্যবাধকতা|বাধ্যতামূলক|প্রয়োজন|লাগবে|bodhyobadhokota|badhyotamulok|lagbe|dorkar'),
        ],
        "answer_en": """The project accounts must be certified by a certified Chartered Accountant (CA) on Form FD-4, and the CA firm's report must be submitted on Form FD-4/1, as applicable under Rule 15. For the procedure of receiving grants without approval up to BDT 50 lakh, an audit by a firm enlisted with the Bureau is mandatory. This audit is a condition for getting that benefit, not an optional matter. The information and accounts in Form FD-4 must be kept consistent with the approved budget stated in Form FD-8/8A.""",
        "answer_bn": """প্রকল্পের হিসাব সনদপ্রাপ্ত চার্টার্ড অ্যাকাউন্ট্যান্ট (সিএ) দ্বারা এফডি-৪ ফরমে প্রত্যয়িত হবে এবং সিএ ফার্মের প্রতিবেদন এফডি-৪/১ ফরমে জমা করতে হবে, যা বিধি ১৫ অনুযায়ী প্রযোজ্য। ৫০ লক্ষ টাকার অনুমোদন ছাড়া অনুদান গ্রহণের পদ্ধতির ক্ষেত্রে ব্যুরোর তালিকাভুক্ত ফার্মের মাধ্যমে নিরীক্ষা করানো বাধ্যতামূলক। এই নিরীক্ষা ওই সুবিধা পাওয়ার একটি শর্ত, ঐচ্ছিক বিষয় নয়। এফডি-৪ ফরমের তথ্য ও হিসাব এফডি-৮/৮ক ফরমে উল্লেখিত অনুমোদিত বাজেটের সঙ্গে মিলিয়ে রাখতে হবে।""",
    },
    {
        "id": 12,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'How quickly can disaster relief funds be released?',
            'দুর্যোগ ত্রাণের অর্থ কত দ্রুত ছাড় হতে পারে?',
            'durjog tran er taka koto druto chhar hoy',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('disaster|relief|দুর্যোগ|ত্রাণ|durjog|durjogh|tran', 'fast|quick|quickly|how long|hours|72|release|released|speed|কত দ্রুত|দ্রুত|druto|ছাড়|chhar|char|koto somoy|কত সময়|kototuku|koto druto|kotodin|কতদিন'),
        ],
        "answer_en": """If an NGO or an individual applies for conducting emergency relief activities during or after a disaster, and the application appears to be in order, the Director General may order the release of the foreign grant, along with project approval, within 72 (seventy-two) hours. The emergency relief project proposal form (FD-7) must be used for such emergency relief activities.""",
        "answer_bn": """দুর্যোগের সময় বা দুর্যোগের পর জরুরি ত্রাণ কার্যক্রম পরিচালনার জন্য কোনো এনজিও বা ব্যক্তি আবেদন করলে এবং আবেদনটি যথাযথ মনে হলে মহাপরিচালক ৭২ (বাহাত্তর) ঘণ্টার মধ্যে প্রকল্প অনুমোদনসহ বৈদেশিক অনুদান ছাড়ের আদেশ দিতে পারেন। এ ধরনের জরুরি ত্রাণ কার্যক্রমের জন্য জরুরি ত্রাণ প্রকল্প প্রস্তাব ফরম (এফডি-৭) ব্যবহার করতে হবে।""",
    },
    {
        "id": 13,
        # Example questions, used for the fuzzy "same question, slightly reworded" check.
        "questions": [
            'Have any decision timelines changed?',
            'কোনো সিদ্ধান্তের সময়সীমা কি পরিবর্তিত হয়েছে?',
            'kono sidhhanter shomoyshima ki poriborton hoyeche',
        ],
        # Keyword rules. A rule matches when EVERY group has at least one of its
        # "a|b|c" alternatives in the question. The FAQ matches when ANY rule matches.
        "rules": [
            ('timeline|timelines|time limit|time limits|deadline|deadlines|time period|সময়সীমা|সময় সীমা|somoyshima|shomoyshima|somoy sima|working days|working day|calendar days|কার্যদিবস|পঞ্জিকা|karjodibosh|karjodibos', 'change|changed|changes|amend|amended|amendment|updated|পরিবর্তন|poriborton|poribortito|hoyeche|হয়েছে|new|notun|নতুন|replaced|replace|instead'),
        ],
        "answer_en": """Yes. Several “30 working days” time limits mentioned in section 17 have been changed to “45 days”. In addition, one “15 working days” time limit has been changed to “15 days”, and in some other cases only “days” is stated instead of “working days”. Because calendar days are used instead of working days, there is an important change in how time limits are counted. Therefore, when planning timelines, every day on the calendar must be counted, not just office working days.""",
        "answer_bn": """হ্যাঁ। ১৭ ধারায় উল্লেখিত কয়েকটি “৩০ কার্যদিবস” সময়সীমা পরিবর্তন করে “৪৫ দিন” করা হয়েছে। এছাড়া একটি “১৫ কার্যদিবস” সময়সীমা পরিবর্তন করে “১৫ দিন” করা হয়েছে এবং অন্য কিছু ক্ষেত্রে “কার্যদিবস” এর পরিবর্তে শুধু “দিন” উল্লেখ করা হয়েছে। কার্যদিবসের পরিবর্তে পঞ্জিকা-দিবস ব্যবহারের কারণে সময়সীমা গণনার ক্ষেত্রে গূরুত্বপূর্ণ পরিবর্তন হয়েছে। তাই সময় পরিকল্পনা করার সময় শুধু অফিসের কার্যদিবস নয়, ক্যালেন্ডারের প্রতিটি দিন হিসাব করতে হবে।""",
    },
]

# ---------------------------------------------------------------------------
# Matching logic (no LLM, no vector search)
# ---------------------------------------------------------------------------
_PREFIX = re.compile(r"^\s*(question|প্রশ্ন)\s*[0-9০-৯]+\s*[.।:)-]*\s*", re.IGNORECASE)
# Drops punctuation but KEEPS the whole Bangla block (\u0980-\u09FF): Python's \w does not
# cover Bangla vowel signs / hasanta, and removing them breaks every Bangla word.
_NOISE = re.compile(r"[^\w\s%\u0980-\u09FF]", re.UNICODE)
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d]")
_FUZZY_THRESHOLD = 0.80
_MAX_QUERY_CHARS = 250  # long messages are real, specific questions -> normal RAG
# "How do I do X in the portal / step by step" belongs to the user manual (RAG),
# so keyword rules are skipped for these. Exact FAQ wording still matches.
_PORTAL_HOW_TO = re.compile(r"(?<![a-z0-9])(portal|login|log in|steps?|screen|button|click)(?![a-z0-9])|পোর্টাল|ধাপ|লগইন|বাটন|ক্লিক")


def _norm(text: str) -> str:
    text = _ZERO_WIDTH.sub("", unicodedata.normalize("NFC", text or "")).lower()
    text = bn_to_en_digits(text)
    text = _PREFIX.sub("", text)
    text = _NOISE.sub(" ", text.replace("_", " "))
    return re.sub(r"\s+", " ", text).strip()


def _alt_pattern(alt: str) -> str:
    alt = re.escape(_norm(alt))
    # Latin words must start on a word boundary ("valid" must not match "invalid");
    # suffixes are fine ("registration" matches "registrations"). Bangla: plain substring.
    return rf"(?<![a-z0-9]){alt}" if alt[:1].isascii() else alt


def _compile(group: str) -> re.Pattern:
    return re.compile("|".join(_alt_pattern(a) for a in group.split("|") if a.strip()))


_COMPILED = [
    {
        "id": f["id"],
        "questions": [_norm(x) for x in f["questions"]],
        "rules": [[_compile(g) for g in rule] for rule in f["rules"]],
        "answer_en": f["answer_en"],
        "answer_bn": f["answer_bn"],
    }
    for f in FAQS
]


def match_faq(query: str) -> int | None:
    """Return the FAQ id (1-13) the query is asking, or None."""
    q = _norm(query)
    if not q or len(query) > _MAX_QUERY_CHARS:
        return None

    # 1. keyword rules (handles "many ways of asking")
    if not _PORTAL_HOW_TO.search(q):
        for f in _COMPILED:
            if any(all(g.search(q) for g in rule) for rule in f["rules"]):
                return f["id"]

    # 2. near-identical wording (typos, small differences)
    best_id, best = None, 0.0
    for f in _COMPILED:
        for sample in f["questions"]:
            score = SequenceMatcher(None, q, sample).ratio()
            if score > best:
                best_id, best = f["id"], score
    return best_id if best >= _FUZZY_THRESHOLD else None


def faq_reply(query: str, lang: str | None = None) -> str | None:
    """Static FAQ answer, or None when the query is not one of the 13 FAQs.

    English question -> English answer. Bangla / Banglish -> Bangla answer.
    """
    faq_id = match_faq(query)
    if faq_id is None:
        return None
    faq = _COMPILED[faq_id - 1]
    lang = lang or detect_language(query)
    return faq["answer_bn"] if reply_style(lang) == "bangla" else faq["answer_en"]
