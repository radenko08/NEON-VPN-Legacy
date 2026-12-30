"""Local text classifier and real NEON diagnostics, no external AI API."""
import ssl
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from proxy_engine import SessionExpired

TRAINING = {
    "diagnostic": ["check connection", "server down", "connection refused", "tcp error", "diagnostics", "database unavailable", "mysql error",
                   "проверь соединение", "сервер недоступен", "сервер не работает", "диагностика", "ошибка базы данных", "ошибка подключения",
                   "בדיקת חיבור", "שרת לא עובד", "מסד נתונים", "שגיאת חיבור"],
    "tls": ["certificate error", "tls certificate", "encryption trust", "ssl verification", "missing certificate",
            "сертификат", "ошибка сертификата", "шифрование tls", "проверка tls", "неверный сертификат",
            "תעודת אבטחה", "הצפנה", "שגיאת תעודה"],
    "login": ["login failed", "wrong password", "forgot password", "too many attempts", "session expired",
              "ошибка входа", "неверный пароль", "забыл пароль", "много попыток", "сессия истекла",
              "כניסה נכשלה", "סיסמה שגויה", "פג תוקף"],
    "proxy": ["how to use proxy", "browser socks5", "real vpn", "change ip", "proxy settings",
              "как настроить прокси", "настоящий впн", "socks5 браузер", "сменить ip", "как подключить прокси",
              "הגדרת פרוקסי", "דפדפן", "כתובת ip"],
    "traffic": ["traffic statistics", "download speed", "upload speed", "connection history",
                "скорость загрузки", "статистика трафика", "история подключений", "передано данных",
                "מהירות הורדה", "סטטיסטיקה", "היסטוריית חיבורים"],
    "reconnect": ["automatic reconnect", "connection lost", "reconnect after failure",
                  "автоподключение", "восстановить соединение", "пропало соединение",
                  "חיבור מחדש", "חיבור אוטומטי"],
    "greeting": ["hello", "hi", "good morning", "привет", "здравствуй", "добрый день", "שלום", "היי"],
}

REPLIES = {
    "English": {
        "greeting": "Hello! Ask me about NEON, TLS, login, traffic or connection errors.",
        "login": "Check the username and password. After repeated attempts, wait for the limit to expire. An expired session requires a new login.",
        "proxy": "Connect PROXY, then configure your application to use SOCKS5 at 127.0.0.1:1080 (or the port shown on the dashboard). NEON is not a system-wide VPN.",
        "traffic": "The graph measures actual bytes per second through the SOCKS5 proxy. History contains closed streams, not visited websites.",
        "reconnect": "Automatic reconnect retries a failed health check while enabled. Expired tokens require a new login; passwords are not saved.",
        "unknown": "I do not recognize that topic. Ask about NEON or press Diagnose.",
        "missing": "Trusted CA file is missing. Run Server/make_certificates.py or copy the trusted CA from your server.",
        "tls_bad": "TLS certificate verification failed. Check the trusted CA and server certificate; do not disable verification.",
        "offline": "The NEON server did not respond correctly. Check Server/main.py and its host/port.",
        "online": "NEON server responds via verified TLS.",
        "db_ok": "MySQL: required tables are accessible.", "db_bad": "MySQL: unavailable or schema migration missing.",
        "session_ok": "Your session is valid.", "session_bad": "Session expired or invalid. Log in again.", "session_unknown": "Session could not be checked.",
        "proxy_on": "Local SOCKS5 listener is running.", "proxy_off": "Local SOCKS5 listener is stopped.",
        "web_ok": "Web test returned HTTP {status} with {size} response bytes.", "web_bad": "Web test through SOCKS5 failed.",
        "latency": "TLS + NEON response: {ms:.1f} ms.",
    },
    "Русский": {
        "greeting": "Привет! Спроси меня о NEON, TLS, входе, трафике или проблемах подключения.",
        "login": "Проверь логин и пароль. После нескольких попыток дождись окончания ограничения. Если сессия истекла, войди заново.",
        "proxy": "Нажми «Подключить прокси», затем настрой приложение на SOCKS5 127.0.0.1:1080 (или порт из интерфейса). NEON не системный VPN.",
        "traffic": "График измеряет фактическую скорость передачи через SOCKS5. История содержит завершённые соединения, а не посещённые сайты.",
        "reconnect": "Автовосстановление повторяет проверку связи, если включено. После истечения токена нужен новый вход. Пароли не сохраняются.",
        "unknown": "Не распознал тему. Спроси о NEON или нажми «Диагностика».",
        "missing": "Нет доверенного сертификата CA. Запусти Server/make_certificates.py или скопируй доверенный CA своего сервера.",
        "tls_bad": "Проверка сертификата TLS не прошла. Проверь CA и сертификат сервера; не отключай проверку.",
        "offline": "Сервер NEON не ответил корректно. Проверь Server/main.py, адрес и порт.",
        "online": "Сервер NEON ответил через проверенное TLS-соединение.",
        "db_ok": "MySQL: необходимые таблицы доступны.", "db_bad": "MySQL: нет доступа или не выполнена миграция схемы.",
        "session_ok": "Твоя сессия действительна.", "session_bad": "Сессия истекла или недействительна. Войди снова.", "session_unknown": "Не удалось проверить сессию.",
        "proxy_on": "Локальный SOCKS5-прокси запущен.", "proxy_off": "Локальный SOCKS5-прокси остановлен.",
        "web_ok": "Веб-тест: HTTP {status}, получено {size} байт ответа.", "web_bad": "Веб-тест через SOCKS5 не прошёл.",
        "latency": "Ответ TLS + NEON: {ms:.1f} мс.",
    },
    "עברית": {
        "greeting": "שלום! אפשר לשאול אותי על NEON, הצפנה, כניסה, תעבורה או בעיות חיבור.",
        "login": "בדקו שם משתמש וסיסמה. לאחר ניסיונות חוזרים המתינו לסיום ההגבלה. אם פג תוקף החיבור, היכנסו מחדש.",
        "proxy": "הפעילו את הפרוקסי והגדירו SOCKS5 בכתובת 127.0.0.1:1080 או ביציאה שמופיעה בממשק. זה אינו VPN כלל מערכתי.",
        "traffic": "הגרף מציג תעבורה אמיתית. ההיסטוריה כוללת חיבורים שהסתיימו, ולא אתרים שביקרתם בהם.",
        "reconnect": "חיבור מחדש פועל אם הוא מופעל. כשהאסימון פג יש להיכנס מחדש. סיסמאות אינן נשמרות.",
        "unknown": "לא זיהיתי את הנושא. שאלו על NEON או הפעילו אבחון.",
        "missing": "תעודת CA חסרה. הפעילו את Server/make_certificates.py או העתיקו CA מהשרת המוכר.",
        "tls_bad": "אימות TLS נכשל. בדקו את התעודה ואת ה-CA; אל תבטלו את האימות.",
        "offline": "שרת NEON לא ענה כראוי. בדקו את Server/main.py, הכתובת והיציאה.",
        "online": "שרת NEON ענה באמצעות TLS מאומת.",
        "db_ok": "MySQL: הטבלאות הנדרשות נגישות.", "db_bad": "MySQL: אין גישה או שחסרה הגדרת מסד הנתונים.",
        "session_ok": "החיבור לחשבון תקף.", "session_bad": "פג תוקף החיבור. יש להיכנס מחדש.", "session_unknown": "לא ניתן לאמת את החיבור לחשבון.",
        "proxy_on": "שרת SOCKS5 מקומי פועל.", "proxy_off": "שרת SOCKS5 מקומי אינו פועל.",
        "web_ok": "בדיקת אינטרנט: HTTP {status}, התקבלו {size} בתים.", "web_bad": "בדיקת אינטרנט דרך SOCKS5 נכשלה.",
        "latency": "זמן תגובה TLS + NEON: {ms:.1f} ms.",
    },
}


class AIAssistant:
    def __init__(self, network, proxy):
        self.network, self.proxy = network, proxy
        examples = [phrase for phrases in TRAINING.values() for phrase in phrases]
        labels = [key for key, phrases in TRAINING.items() for _ in phrases]
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2))
        self.model = MultinomialNB(alpha=.2, fit_prior=False)
        self.model.fit(self.vectorizer.fit_transform(examples), labels)

    def classify(self, question):
        features = self.vectorizer.transform([question])
        if not features.nnz or max(self.model.predict_proba(features)[0]) < .28:
            return "unknown"
        return self.model.predict(features)[0]

    def answer(self, question, language="English", diagnostic=False):
        category = self.classify(question)
        if diagnostic or category in ("diagnostic", "tls"):
            return self.diagnose(language)
        return REPLIES[language][category]

    def diagnose(self, language):
        words = REPLIES[language]
        if not self.network.ca.is_file():
            return words["missing"]
        try:
            response, ms = self.network.health()
        except ssl.SSLError:
            return words["tls_bad"]
        except (OSError, EOFError, ValueError, RuntimeError):
            return words["offline"]
        lines = [words["online"], words["latency"].format(ms=ms),
                 words["db_ok"] if response.get("database") is True else words["db_bad"]]
        if self.network.token:
            try:
                self.network.ping()
                lines.append(words["session_ok"])
            except SessionExpired:
                lines.append(words["session_bad"])
            except (OSError, RuntimeError, ValueError, EOFError):
                lines.append(words["session_unknown"])
        if self.proxy.owned:
            lines.append(words["proxy_on"])
            try:
                status, size = self.proxy.web_test()
                lines.append(words["web_ok"].format(status=status, size=size))
            except (OSError, RuntimeError, ValueError, EOFError):
                lines.append(words["web_bad"])
        else:
            lines.append(words["proxy_off"])
        return "\n\n".join(lines)
