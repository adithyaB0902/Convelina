"use strict";
// [English, Tamil, Hindi]. Tamil and Hindi need review by a native speaker before public use.
const STRINGS = {
hero:["Do your documents say the same things about you?","உங்கள் ஆவணங்கள் உங்களைப் பற்றி ஒரே விவரங்களைச் சொல்கின்றனவா?","क्या आपके दस्तावेज़ आपके बारे में एक जैसी बातें बताते हैं?"],
intro:["Name, date of birth, parents, address and more: compare them here without signing in, or sign in and let the AI read your files.","பெயர், பிறந்த தேதி, பெற்றோர், முகவரி மற்றும் பல: உள்நுழையாமல் இங்கே ஒப்பிடுங்கள், அல்லது உள்நுழைந்து AI உங்கள் கோப்புகளைப் படிக்கட்டும்.","नाम, जन्म तिथि, माता-पिता, पता और बहुत कुछ: बिना साइन इन किए यहाँ मिलाएँ, या साइन इन करके AI को आपकी फ़ाइलें पढ़ने दें।"],
nameA:["Name on the first document","முதல் ஆவணத்தில் உள்ள பெயர்","पहले दस्तावेज़ पर नाम"],
nameB:["Name on the second document","இரண்டாவது ஆவணத்தில் உள்ள பெயர்","दूसरे दस्तावेज़ पर नाम"],
dobA:["Date of birth on the first","முதல் ஆவணத்தில் பிறந்த தேதி","पहले पर जन्म तिथि"],
dobB:["Date of birth on the second","இரண்டாவதில் பிறந்த தேதி","दूसरे पर जन्म तिथि"],
check:["Check for mismatch","பொருத்தமின்மையைச் சரிபார்","अंतर जाँचें"],
first:["First document","முதல் ஆவணம்","पहला दस्तावेज़"], second:["Second document","இரண்டாவது ஆவணம்","दूसरा दस्तावेज़"],
SAME:["These match.","இவை பொருந்துகின்றன.","ये मेल खाते हैं।"],
LOW:["Small difference in layout or order. It may still be questioned.","அமைப்பு அல்லது வரிசையில் சிறிய வேறுபாடு. ஆனாலும் கேள்வி எழலாம்.","लिखावट या क्रम में छोटा अंतर। फिर भी सवाल उठ सकता है।"],
MEDIUM:["A real difference. Get it corrected before an important application.","உண்மையான வேறுபாடு. முக்கியமான விண்ணப்பத்திற்கு முன் திருத்துங்கள்.","वास्तविक अंतर। ज़रूरी आवेदन से पहले ठीक करवाएँ।"],
HIGH:["A serious mismatch. It is likely to need formal proof to correct.","தீவிரமான பொருத்தமின்மை. திருத்த முறையான சான்று தேவைப்படலாம்.","गंभीर अंतर। सुधार के लिए औपचारिक प्रमाण लग सकता है।"],
signin:["Sign in to scan documents and get your plan","ஆவணங்களை ஸ்கேன் செய்து திட்டம் பெற உள்நுழையுங்கள்","दस्तावेज़ स्कैन करने और योजना पाने के लिए साइन इन करें"],
email:["Email","மின்னஞ்சல்","ईमेल"], yourName:["Your name (first visit)","உங்கள் பெயர் (முதல் முறை)","आपका नाम (पहली बार)"],
sendCode:["Send code","குறியீட்டை அனுப்பு","कोड भेजें"], code:["6-digit code","6 இலக்கக் குறியீடு","6 अंकों का कोड"], doSignin:["Sign in","உள்நுழை","साइन इन"],
signout:["Sign out","வெளியேறு","साइन आउट"], large:["Larger text","பெரிய எழுத்து","बड़ा अक्षर"], listen:["Read aloud","சத்தமாக வாசி","पढ़कर सुनाएँ"],
tabDocs:["My documents","என் ஆவணங்கள்","मेरे दस्तावेज़"], tabDiff:["Mismatches","பொருத்தமின்மைகள்","अंतर"], tabPlan:["What to fix","என்ன திருத்த வேண்டும்","क्या ठीक करें"],
tabAsk:["Ask a question","கேள்வி கேளுங்கள்","सवाल पूछें"], tabAI:["The AI","AI பகுதி","AI के हिस्से"], tabReview:["Officer review","அலுவலர் சரிபார்ப்பு","अधिकारी जाँच"], tabData:["My data","என் தரவு","मेरा डेटा"],
docType:["Document type","ஆவண வகை","दस्तावेज़ का प्रकार"], auto:["Detect automatically","தானாகக் கண்டறி","अपने आप पहचानें"],
scan:["Photo or scan (PDF, JPG, PNG, up to 10 MB)","படம் அல்லது ஸ்கேன் (PDF, JPG, PNG, 10 MB வரை)","फ़ोटो या स्कैन (PDF, JPG, PNG, 10 MB तक)"],
upload:["Read document","ஆவணத்தைப் படி","दस्तावेज़ पढ़ें"], notKept:["The scan is read and then discarded.","ஸ்கேன் படிக்கப்பட்டபின் நீக்கப்படும்.","स्कैन पढ़ने के बाद हटा दिया जाता है।"],
compare:["Compare my documents","என் ஆவணங்களை ஒப்பிடு","मेरे दस्तावेज़ मिलाएँ"],
planHelp:["Choose what is really correct. You get the corrections in order.","உண்மையில் சரியானதைத் தேர்ந்தெடுங்கள். செய்ய வேண்டிய திருத்தங்கள் வரிசையாகக் கிடைக்கும்.","जो वास्तव में सही है उसे चुनें। सुधार क्रम से मिलेंगे।"],
makePlan:["Make my plan","என் திட்டத்தை உருவாக்கு","मेरी योजना बनाएँ"], print:["Print","அச்சிடு","प्रिंट करें"],
nothing:["Nothing to change for these choices.","இந்தத் தேர்வுகளுக்கு மாற்றம் எதுவும் தேவையில்லை.","इन विकल्पों के लिए कुछ बदलना नहीं है।"],
full_name:["Name","பெயர்","नाम"], father_name:["Father's name","தந்தை பெயர்","पिता का नाम"], dob:["Date of birth","பிறந்த தேதி","जन्म तिथि"],
ask:["Ask","கேளுங்கள்","पूछें"], question:["Your question (answers are in English)","உங்கள் கேள்வி (பதில்கள் ஆங்கிலத்தில்)","आपका सवाल (जवाब अंग्रेज़ी में)"],
submit:["Send my documents to an officer","என் ஆவணங்களை அலுவலருக்கு அனுப்பு","मेरे दस्तावेज़ अधिकारी को भेजें"],
activity:["Recent activity on your account","உங்கள் கணக்கில் சமீபத்திய செயல்பாடு","आपके खाते की हाल की गतिविधि"],
download:["Download my data","என் தரவைப் பதிவிறக்கு","मेरा डेटा डाउनलोड करें"],
erase:["Delete my account and data","என் கணக்கையும் தரவையும் நீக்கு","मेरा खाता और डेटा हटाएँ"],
eraseHelp:["This cannot be undone. Type your email to confirm.","இதைத் திரும்பப் பெற முடியாது. உறுதிசெய்ய உங்கள் மின்னஞ்சலைத் தட்டச்சு செய்யுங்கள்.","इसे वापस नहीं लिया जा सकता। पुष्टि के लिए अपना ईमेल लिखें।"],
foot:["Free advisory tool. Not a government service. Never share your one-time code with anyone.","இலவச ஆலோசனைக் கருவி. அரசு சேவை அல்ல. உங்கள் OTP குறியீட்டை யாரிடமும் பகிர வேண்டாம்.","मुफ़्त सलाह उपकरण। सरकारी सेवा नहीं। अपना OTP किसी को न बताएँ।"],
};
Object.assign(STRINGS, {
pubCheck:["Compare details","விவரங்களை ஒப்பிடு","विवरण मिलाएँ"], pubGuide:["Document guide","ஆவண வழிகாட்டி","दस्तावेज़ गाइड"],
pubSign:["Sign in","உள்நுழை","साइन इन"], pubSeal:["Check a seal","முத்திரையைச் சரிபார்","मुहर जाँचें"], tabGuide:["Document guide","ஆவண வழிகாட்டி","दस्तावेज़ गाइड"],
search:["Search, for example voter, ration, patta","ஆங்கிலத்தில் தேடுக: voter, ration, patta","अंग्रेज़ी में खोजें: voter, ration, patta"],
law:["Law","சட்டம்","कानून"], steps:["How to do it","எப்படிச் செய்வது","कैसे करें"], carry:["What to carry (tick as you collect)","எடுத்துச் செல்ல வேண்டியவை","साथ क्या ले जाएँ"],
do:["Do","செய்யுங்கள்","करें"], dont:["Do not","செய்யாதீர்கள்","न करें"], links:["Where to check","எங்கே சரிபார்ப்பது","कहाँ जाँचें"],
english:["Guide text is in English. Fees and time limits change, so confirm them on the official site.","வழிகாட்டி ஆங்கிலத்தில் உள்ளது. கட்டணம், கால அளவை அதிகாரப்பூர்வ தளத்தில் உறுதிசெய்யுங்கள்.","गाइड अंग्रेज़ी में है। फ़ीस और समय-सीमा आधिकारिक साइट पर जाँचें।"],
});
Object.assign(STRINGS, {
sourced:["Main points compared with a source. Some tips are ours.","முக்கியக் குறிப்புகள் ஒரு மூலத்துடன் ஒப்பிடப்பட்டன. சில குறிப்புகள் எங்களுடையவை.","मुख्य बातें एक स्रोत से मिलाई गईं। कुछ सुझाव हमारे हैं।"],
general:["General guidance, not yet checked against an official text. Confirm before you act.","பொது வழிகாட்டுதல்; அதிகாரப்பூர்வ ஆவணத்துடன் இன்னும் சரிபார்க்கவில்லை. செயல்படும் முன் உறுதிசெய்யுங்கள்.","सामान्य मार्गदर्शन, आधिकारिक पाठ से अभी नहीं मिलाया। कदम उठाने से पहले पुष्टि करें।"],
});
Object.assign(STRINGS, {
speak:["Speak your question","கேள்வியைப் பேசுங்கள்","अपना सवाल बोलें"],
micNote:["Your browser may send the audio to its maker to turn it into text. Do not say ID numbers.","உங்கள் உலாவி ஒலியை உரையாக்க அதன் நிறுவனத்துக்கு அனுப்பக்கூடும். அடையாள எண்களைச் சொல்ல வேண்டாம்.","आपका ब्राउज़र आवाज़ को लिखने के लिए अपनी कंपनी को भेज सकता है। पहचान संख्या न बोलें।"],
dlImport:["Import from DigiLocker","DigiLocker-இலிருந்து பெறுக","DigiLocker से लाएँ"],
dlFile:["You can also upload the XML file downloaded from DigiLocker or UIDAI.","DigiLocker அல்லது UIDAI-இலிருந்து பதிவிறக்கிய XML கோப்பையும் பதிவேற்றலாம்.","DigiLocker या UIDAI से डाउनलोड की गई XML फ़ाइल भी अपलोड कर सकते हैं।"],
fill:["Values to type into the form","படிவத்தில் தட்டச்சு செய்ய வேண்டியவை","फ़ॉर्म में भरने के लिए"],
copy:["Copy","நகலெடு","कॉपी"], fillNote:["Open the official site yourself and check each value. This app never signs in or submits for you.","அதிகாரப்பூர்வ தளத்தை நீங்களே திறந்து ஒவ்வொன்றையும் சரிபார்க்கவும். இந்தச் செயலி உங்களுக்காக உள்நுழையவோ சமர்ப்பிக்கவோ செய்யாது.","आधिकारिक साइट खुद खोलें और हर मान जाँचें। यह ऐप आपकी जगह साइन इन या जमा नहीं करता।"],
gender:["Gender","பாலினம்","लिंग"], field:["Officer field check (works offline)","அலுவலர் களச் சரிபார்ப்பு (இணையமின்றி)","अधिकारी जाँच (बिना इंटरनेट)"],
});
let LANG = 0;
try { LANG = Number(localStorage.getItem("lang")) || 0; } catch { /* storage blocked */ }
const t = k => (STRINGS[k] || [k])[LANG] || STRINGS[k][0];
