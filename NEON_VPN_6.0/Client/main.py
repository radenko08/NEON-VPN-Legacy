import customtkinter as ctk
import threading
import queue
import time
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from tkinter import messagebox, simpledialog

from proxy_engine import NetworkClient, ProxyManager

BG = ("#F2F5FC", "#050611")
SIDEBAR = ("#E1E8F6", "#0A0D1E")
CARD = ("#FFFFFF", "#10162A")
INNER = ("#EAF0FA", "#080E20")

CYAN = ("#126B9C", "#00F0FF")
PURPLE = ("#7545B8", "#B54CFF")
PINK = ("#B82A83", "#FF3DC8")
WHITE = ("#18243A", "#F5F4FF")
GRAY = ("#52637C", "#91A1C5")
GREEN = ("#087E61", "#42FFBD")
RED = ("#BA3159", "#FF527F")

ctk.set_appearance_mode("dark")

TEXT = {
    "English": {"login": "LOG IN", "signup": "SIGN UP", "back": "BACK TO LOG IN", "username": "USERNAME",
                "password": "PASSWORD", "confirm": "CONFIRM PASSWORD", "access": "ACCESS TERMINAL",
                "verify": "IDENTITY VERIFICATION // REQUIRED", "new": "NEW IDENTITY",
                "create": "CREATE A NEON NETWORK ACCOUNT", "ready": "● SYSTEM READY",
                "contact": "● CONTACTING SERVER...", "empty": "ENTER USERNAME AND PASSWORD",
                "user_error": "USERNAME MUST BE 1-50 CHARACTERS",
                "pass_error": "PASSWORD MUST HAVE AT LEAST 8 CHARACTERS", "match_error": "PASSWORDS DO NOT MATCH",
                "created": "ACCOUNT CREATED! PLEASE LOG IN.", "center": "◈ CONTROL CENTER", "offline": "● PROXY OFFLINE",
                "welcome": "WELCOME BACK", "inactive": "PROXY IS NOT ACTIVE", "disconnected": "DISCONNECTED",
                "connect": "CONNECT PROXY", "engine": "PROXY NOT CONFIGURED", "server": "SERVER",
                "not_selected": "NOT SELECTED", "protocol": "PROTOCOL", "planned": "NEON/1 TCP + TLS",
                "session": "SESSION", "logout": "LOG OUT", "settings": "SETTINGS", "theme": "APPEARANCE",
                "language": "LANGUAGE", "dark": "Dark", "light": "Light", "save_note": "Changes apply immediately",
                "system": "SYSTEM // 01"},
    "Русский": {"login": "ВОЙТИ", "signup": "РЕГИСТРАЦИЯ", "back": "НАЗАД КО ВХОДУ", "username": "ИМЯ ПОЛЬЗОВАТЕЛЯ",
                "password": "ПАРОЛЬ", "confirm": "ПОВТОРИТЕ ПАРОЛЬ", "access": "ВХОД В СИСТЕМУ",
                "verify": "ПРОВЕРКА УЧЁТНОЙ ЗАПИСИ", "new": "НОВЫЙ АККАУНТ", "create": "СОЗДАТЬ УЧЁТНУЮ ЗАПИСЬ",
                "ready": "● СИСТЕМА ГОТОВА", "contact": "● СВЯЗЬ С СЕРВЕРОМ...", "empty": "ВВЕДИТЕ ЛОГИН И ПАРОЛЬ",
                "user_error": "ЛОГИН: ОТ 1 ДО 50 СИМВОЛОВ", "pass_error": "ПАРОЛЬ: МИНИМУМ 8 СИМВОЛОВ",
                "match_error": "ПАРОЛИ НЕ СОВПАДАЮТ", "created": "АККАУНТ СОЗДАН! ВОЙДИТЕ.",
                "center": "◈ ЦЕНТР УПРАВЛЕНИЯ", "offline": "● ПРОКСИ ВЫКЛЮЧЕН", "welcome": "С ВОЗВРАЩЕНИЕМ",
                "inactive": "ПРОКСИ НЕ АКТИВЕН", "disconnected": "НЕ ПОДКЛЮЧЕНО", "connect": "ПОДКЛЮЧИТЬ ПРОКСИ",
                "engine": "ПРОКСИ ЕЩЁ НЕ НАСТРОЕН", "server": "СЕРВЕР", "not_selected": "НЕ ВЫБРАН",
                "protocol": "ПРОТОКОЛ", "planned": "NEON/1 TCP + TLS", "session": "СЕССИЯ", "logout": "ВЫЙТИ",
                "settings": "НАСТРОЙКИ", "theme": "ТЕМА", "language": "ЯЗЫК", "dark": "Тёмная", "light": "Светлая",
                "save_note": "Изменения применяются сразу", "system": "СИСТЕМА // 01"},
    "עברית": {"login": "כניסה", "signup": "הרשמה", "back": "חזרה לכניסה", "username": "שם משתמש", "password": "סיסמה",
              "confirm": "אימות סיסמה", "access": "כניסה למערכת", "verify": "אימות משתמש", "new": "חשבון חדש",
              "create": "יצירת חשבון חדש", "ready": "● המערכת מוכנה", "contact": "● מתחבר לשרת...",
              "empty": "יש להזין שם משתמש וסיסמה", "user_error": "שם משתמש: 1 עד 50 תווים",
              "pass_error": "סיסמה: לפחות 8 תווים", "match_error": "הסיסמאות אינן תואמות",
              "created": "החשבון נוצר! אפשר להתחבר.", "center": "◈ מרכז הבקרה", "offline": "● הפרוקסי מנותק",
              "welcome": "ברוך שובך", "inactive": "הפרוקסי אינו פעיל", "disconnected": "מנותק",
              "connect": "חיבור פרוקסי", "engine": "הפרוקסי טרם הוגדר", "server": "שרת", "not_selected": "לא נבחר",
              "protocol": "פרוטוקול", "planned": "NEON/1 TCP + TLS", "session": "משך חיבור", "logout": "יציאה",
              "settings": "הגדרות", "theme": "ערכת נושא", "language": "שפה", "dark": "כהה", "light": "בהירה",
              "save_note": "השינויים חלים מיד", "system": "מערכת // 01"}
}


TEXT["English"].update({"connecting": "CONNECTING...", "connected": "PROXY VERIFIED", "disconnect": "DISCONNECT PROXY", "tunnel_label": "ENCRYPTED TCP PROXY", "tunnel_protocol": "NEON/1 TCP + TLS", "tunnel_status": "● PROXY VERIFIED", "tunnel_wait": "● CONNECTING...", "unverified": "PROXY NOT VERIFIED", "disconnecting": "DISCONNECTING...", "test": "TEST TCP TRANSFER"})
TEXT["Русский"].update({"connecting": "ПОДКЛЮЧЕНИЕ...", "connected": "ПРОКСИ ПРОВЕРЕН", "disconnect": "ОТКЛЮЧИТЬ ПРОКСИ", "tunnel_label": "ЗАШИФРОВАННЫЙ TCP-ПРОКСИ", "tunnel_protocol": "NEON/1 TCP + TLS", "tunnel_status": "● ПРОКСИ ПРОВЕРЕН", "tunnel_wait": "● ПОДКЛЮЧЕНИЕ...", "unverified": "ПРОКСИ НЕ ПРОВЕРЕН", "disconnecting": "ОТКЛЮЧЕНИЕ...", "test": "ПРОВЕРИТЬ TCP-ПЕРЕДАЧУ"})
TEXT["עברית"].update({"connecting": "מתחבר...", "connected": "הפרוקסי אומת", "disconnect": "ניתוק פרוקסי", "tunnel_label": "פרוקסי TCP מוצפן", "tunnel_protocol": "NEON/1 TCP + TLS", "tunnel_status": "● הפרוקסי אומת", "tunnel_wait": "● מתחבר...", "unverified": "הפרוקסי לא אומת", "disconnecting": "מתנתק...", "test": "בדיקת העברת TCP"})

class AIAssistant:
    def __init__(self):
        examples = ["server offline", "cannot connect server", "connection refused", "сервер недоступен", "не работает сервер", "password incorrect", "invalid login password", "forgot password", "неверный пароль", "ошибка входа", "vpn setup", "real tunnel", "change vpn server", "демо впн", "настоящий впн"]
        labels = ["server"] * 5 + ["login"] * 5 + ["demo"] * 5
        self.vectorizer = TfidfVectorizer()
        self.model = MultinomialNB()
        self.model.fit(self.vectorizer.fit_transform(examples), labels)

    def answer(self, question):
        features = self.vectorizer.transform([question])
        if features.nnz == 0:
            return "Please ask about server, login or proxy setup."
        category = self.model.predict(features)[0]
        return {"server": "Start Server/main.py and check the NEON TCP server port (5443).", "login": "Check your username and password. Register if needed.", "demo": "Connect PROXY after logging in, then configure SOCKS5 127.0.0.1:1080 in your browser."}[category]


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.network = NetworkClient()
        self.ai = AIAssistant()
        self.vpn = ProxyManager(self.network)

        self.title("NEON // TCP PROXY - NIGHT CITY")
        self.geometry("1060x680")
        self.minsize(960, 630)
        self.configure(fg_color=BG)

        self.language = "English"
        self.theme = "Dark"
        self.current_username = None
        self.tunnel_state = "offline"
        self.tunnel_server = f"{self.network.host}:{self.network.port}"
        self.tunnel_started = None
        self.tunnel_status_label = None
        self.tunnel_detail_label = None
        self.tunnel_button = None
        self.tunnel_timer_label = None
        self.tunnel_header_label = None
        self.vpn_results = queue.Queue()
        self.vpn_busy = False
        self.vpn_info = ""
        self.last_check = 0
        self.vpn_test_button = None
        self.traffic_label = None
        self.web_test_button = None
        self.busy = False
        self.page = ""
        self.results = queue.Queue()

        self.username_entry = None
        self.password_entry = None
        self.confirm_entry = None
        self.status = None
        self.action_button = None

        self.sidebar = ctk.CTkFrame(
            self,
            width=230,
            fg_color=SIDEBAR,
            corner_radius=0
        )
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        ctk.CTkLabel(
            self.sidebar,
            text="◈ NEON",
            font=("Consolas", 34, "bold"),
            text_color=CYAN
        ).pack(pady=(40, 0))

        ctk.CTkLabel(
            self.sidebar,
            text="// TCP PROXY",
            font=("Consolas", 11),
            text_color=PINK
        ).pack(pady=(0, 35))

        ctk.CTkFrame(
            self.sidebar,
            height=3,
            fg_color=PURPLE
        ).pack(fill="x", padx=22)

        self.nav = ctk.CTkLabel(
            self.sidebar,
            text="> LOG IN",
            font=("Consolas", 15, "bold"),
            text_color=CYAN
        )
        self.nav.pack(
            anchor="w",
            padx=25,
            pady=(35, 20)
        )

        self.settings_button = ctk.CTkButton(
            self.sidebar,
            text=self.t("settings"),
            command=self.show_settings,
            fg_color=("#E4D9F4", "#281541"),
            hover_color=PURPLE,
            text_color=WHITE,
            font=("Consolas", 13, "bold")
        )
        self.settings_button.pack(fill="x", padx=22, pady=(0, 12))
        ctk.CTkButton(self.sidebar, text="AI HELP", command=self.show_ai).pack(fill="x", padx=22)

        ctk.CTkLabel(
            self.sidebar,
            text="SYSTEM // 01",
            font=("Consolas", 12, "bold"),
            text_color=PINK
        ).pack(
            anchor="w",
            padx=25,
            pady=(55, 10)
        )

        ctk.CTkLabel(
            self.sidebar,
            text=(
                "● CLIENT ONLINE\n\n"
                "◇ NEON/1 TCP + TLS"
            ),
            font=("Consolas", 11),
            text_color=GRAY,
            justify="left"
        ).pack(anchor="w", padx=25)

        ctk.CTkLabel(
            self.sidebar,
            text="N E O N   / /   6 . 0",
            font=("Consolas", 10),
            text_color=PURPLE
        ).pack(side="bottom", pady=28)

        self.content = ctk.CTkFrame(
            self,
            fg_color=BG,
            corner_radius=0
        )
        self.content.pack(
            side="left",
            fill="both",
            expand=True
        )

        self.show_login()
        self.after(50, self.process_results)
        self.after(1000, self.update_tunnel_timer)
        self.after(100, self.process_vpn_results)
        self.protocol("WM_DELETE_WINDOW", self.close_client)

    def show_ai(self):
        question = simpledialog.askstring("AI HELP", "Ask about server, login or proxy setup:", parent=self)
        if question:
            messagebox.showinfo("AI HELP", self.ai.answer(question), parent=self)

    def t(self, key):
        return TEXT[self.language][key]

    def change_theme(self, value):
        self.theme = value
        ctk.set_appearance_mode("light" if value == "Light" else "dark")
        self.refresh_page()

    def change_language(self, value):
        self.language = value
        self.settings_button.configure(text=self.t("settings"))
        self.refresh_page()

    def begin_vpn_operation(self, operation, after=None):
        if self.vpn_busy:
            return
        self.vpn_busy = True
        if operation in ("connect", "disconnect", "end_session"):
            self.tunnel_state = "connecting" if operation == "connect" else "disconnecting"
        self.update_tunnel_display()

        def worker():
            try:
                result = getattr(self.vpn, operation)()
                self.vpn_results.put((operation, result, None, after))
            except Exception as exc:
                self.vpn_results.put((operation, None, str(exc), after))

        threading.Thread(target=worker, daemon=True).start()

    def tunnel_connect(self):
        if self.tunnel_state in ("connected", "unverified"):
            self.begin_vpn_operation("disconnect")
        elif self.tunnel_state == "offline":
            self.begin_vpn_operation("connect")

    def process_vpn_results(self):
        try:
            while True:
                op, result, error, after = self.vpn_results.get_nowait()
                self.vpn_busy = False
                self.last_check = time.monotonic()
                if op == "web_test":
                    if error:
                        self.vpn_info = "WEB TEST: " + error
                        messagebox.showerror("NEON PROXY", error, parent=self)
                    else:
                        status, size = result
                        self.vpn_info = f"WEB PROXY: HTTP {status} | {size:,} response bytes"
                    self.update_tunnel_display()
                    continue
                if error:
                    self.tunnel_state = "unverified" if self.vpn.owned else "offline"
                    self.tunnel_started = None
                    self.vpn_info = error
                    if op != "verify" or after:
                        messagebox.showerror("NEON VPN", error, parent=self)
                elif op in ("disconnect", "end_session"):
                    self.tunnel_state = "offline"
                    self.tunnel_started = None
                    self.vpn_info = ""
                else:
                    self.tunnel_state = "connected"
                    if self.tunnel_started is None:
                        self.tunnel_started = time.monotonic()
                    size, seconds = result
                    self.vpn_info = f"TCP: {size // 1024} KiB | SHA-256 OK | {seconds:.2f} s"
                self.update_tunnel_display()
                if after and (not error or (op == "end_session" and not self.vpn.owned and self.network.token is None)):
                    after()
                    if after == self.destroy:
                        return
        except queue.Empty:
            pass
        self.after(100, self.process_vpn_results)

    def close_client(self):
        if self.vpn_busy or self.busy:
            messagebox.showinfo("NEON VPN", "Wait for the current operation.", parent=self)
        elif self.vpn.owned or self.network.token:
            self.begin_vpn_operation("end_session", after=self.destroy)
        else:
            self.destroy()

    def tunnel_time(self):
        return self.vpn.elapsed(self.tunnel_started)

    def update_tunnel_timer(self):
        if self.tunnel_state == "connected" and not self.vpn_busy and time.monotonic() - self.last_check >= 30:
            self.begin_vpn_operation("verify")
        if self.tunnel_timer_label is not None and self.tunnel_timer_label.winfo_exists():
            self.tunnel_timer_label.configure(text=self.tunnel_time())
        if self.traffic_label is not None and self.traffic_label.winfo_exists():
            self.update_traffic()
        self.after(1000, self.update_tunnel_timer)

    def update_traffic(self):
        up, down = self.vpn.stats()
        state = self.tunnel_state
        address = f"SOCKS5 127.0.0.1:{self.vpn.port}" if self.vpn.owned else "SOCKS5 OFFLINE"
        self.traffic_label.configure(text=f"{address}   |   ↑ {up:,} B   ↓ {down:,} B")

    def update_tunnel_display(self):
        if self.page != "dashboard" or self.tunnel_status_label is None or not self.tunnel_status_label.winfo_exists():
            return
        state = self.tunnel_state
        if state == "connected":
            text, header, color, button = "connected", "tunnel_status", GREEN, "disconnect"
        elif state == "unverified":
            text, header, color, button = "unverified", "unverified", RED, "disconnect"
        elif state in ("connecting", "disconnecting"):
            text, header, color, button = state, state, PURPLE, state
        else:
            text, header, color, button = "disconnected", "offline", RED, "connect"
        self.tunnel_status_label.configure(text=self.t(text), text_color=color)
        self.tunnel_header_label.configure(text=self.t(header), text_color=color)
        self.tunnel_button.configure(text=self.t(button), state="disabled" if self.vpn_busy else "normal")
        self.tunnel_timer_label.configure(text=self.tunnel_time())
        self.tunnel_detail_label.configure(text=self.vpn_info or self.t("tunnel_label"))
        self.vpn_test_button.configure(state="normal" if state in ("connected", "unverified") and not self.vpn_busy else "disabled")
        self.web_test_button.configure(state="normal" if state == "connected" and not self.vpn_busy else "disabled")
        self.update_traffic()

    def refresh_page(self):
        if self.page == "dashboard":
            self.show_dashboard(self.current_username)
        elif self.page == "register":
            self.show_register()
        elif self.page == "settings":
            self.show_settings()
        else:
            self.show_login()

    def show_settings(self):
        if self.busy:
            return
        self.clear()
        self.page = "settings"
        self.nav.configure(text="> " + self.t("settings"))
        panel = ctk.CTkFrame(self.content, fg_color=CARD, corner_radius=20)
        panel.pack(fill="both", expand=True, padx=35, pady=35)
        ctk.CTkLabel(panel, text=self.t("settings"), text_color=CYAN,
                     font=("Consolas", 28, "bold")).pack(pady=(45, 25))
        ctk.CTkLabel(panel, text=self.t("theme"), text_color=WHITE,
                     font=("Consolas", 16)).pack(pady=(5, 8))
        ctk.CTkSegmentedButton(panel, values=["Dark", "Light"],
                               command=self.change_theme).pack(pady=(0, 25))

        theme_control = panel.winfo_children()[-1]
        theme_control.set(self.theme)
        ctk.CTkLabel(panel, text=self.t("language"), text_color=WHITE,
                     font=("Consolas", 16)).pack(pady=(0, 8))
        ctk.CTkOptionMenu(panel, values=["English", "Русский", "עברית"],
                          command=self.change_language, width=230).pack(pady=(0, 12))
        language_control = panel.winfo_children()[-1]
        language_control.set(self.language)
        ctk.CTkLabel(panel, text=self.t("save_note"), text_color=GRAY,
                     font=("Consolas", 12)).pack(pady=(5, 18))
        if self.current_username:
            self.button(panel, self.t("center"),
                        lambda: self.show_dashboard(self.current_username), False)
        else:
            self.button(panel, self.t("back"), self.show_login, False)

    def clear(self):
        self.vpn_test_button = None
        self.traffic_label = None
        self.web_test_button = None
        self.tunnel_status_label = None
        self.tunnel_detail_label = None
        self.tunnel_button = None
        self.tunnel_timer_label = None
        self.tunnel_header_label = None
        for widget in self.content.winfo_children():
            widget.destroy()

        self.username_entry = None
        self.password_entry = None
        self.confirm_entry = None
        self.status = None
        self.action_button = None

    def glow_card(self, parent, color=CYAN):
        outer = ctk.CTkFrame(
            parent,
            fg_color=("#CEDCF0", "#122B4A"),
            corner_radius=23
        )
        outer.pack(
            fill="both",
            expand=True,
            padx=32,
            pady=24
        )

        middle = ctk.CTkFrame(
            outer,
            fg_color=color,
            corner_radius=20
        )
        middle.pack(
            fill="both",
            expand=True,
            padx=3,
            pady=3
        )

        card = ctk.CTkFrame(
            middle,
            fg_color=CARD,
            corner_radius=18
        )
        card.pack(
            fill="both",
            expand=True,
            padx=2,
            pady=2
        )

        return card

    def title_block(self, parent, title, subtitle):
        ctk.CTkLabel(
            parent,
            text="◆ " + title,
            font=("Consolas", 28, "bold"),
            text_color=CYAN
        ).pack(pady=(32, 7))

        ctk.CTkLabel(
            parent,
            text=subtitle,
            font=("Consolas", 12),
            text_color=PINK
        ).pack(pady=(0, 15))

        ctk.CTkFrame(
            parent,
            height=3,
            fg_color=PURPLE
        ).pack(
            fill="x",
            padx=95,
            pady=(0, 22)
        )

    def entry(self, parent, placeholder, secret=False):
        item = ctk.CTkEntry(
            parent,
            width=380,
            height=47,
            corner_radius=8,
            fg_color=INNER,
            border_color=PURPLE,
            border_width=2,
            text_color=WHITE,
            placeholder_text=placeholder,
            font=("Consolas", 13),
            show="*" if secret else ""
        )
        item.pack(pady=9)
        return item

    def button(self, parent, text, command, primary=True):
        item = ctk.CTkButton(
            parent,
            text=text,
            command=command,
            width=380,
            height=48,
            corner_radius=8,
            font=("Consolas", 14, "bold"),
            fg_color=CYAN if primary else ("#E4D9F4", "#281541"),
            hover_color=PINK if primary else PURPLE,
            text_color=BG if primary else WHITE,
            border_width=0 if primary else 2,
            border_color=PURPLE
        )
        item.pack(pady=8)
        return item

    def set_status(self, message, success=False):
        if self.status is not None:
            self.status.configure(
                text=message,
                text_color=GREEN if success else RED
            )

    def status_label(self, parent):
        self.status = ctk.CTkLabel(
            parent,
            text=self.t("ready"),
            text_color=GREEN,
            font=("Consolas", 11),
            wraplength=400
        )
        self.status.pack(pady=15)

    def show_login(self):
        if self.vpn_busy or self.busy:
            messagebox.showinfo("NEON VPN", "Wait for the current operation.", parent=self)
            return
        if self.vpn.owned or self.network.token:
            self.begin_vpn_operation("end_session", after=self.show_login)
            return
        self.tunnel_state = "offline"
        self.tunnel_started = None
        self.vpn_info = ""
        self.clear()
        self.page = "login"
        self.current_username = None
        self.nav.configure(text="> " + self.t("login"))

        card = self.glow_card(self.content, CYAN)

        self.title_block(
            card,
            self.t("access"),
            self.t("verify")
        )

        self.username_entry = self.entry(
            card,
            self.t("username")
        )

        self.password_entry = self.entry(
            card,
            self.t("password"),
            True
        )

        self.action_button = self.button(
            card,
            self.t("login") + "  →",
            self.login
        )

        self.button(
            card,
            self.t("signup"),
            self.show_register,
            False
        )

        self.status_label(card)
        self.username_entry.focus_set()

        self.password_entry.bind(
            "<Return>",
            lambda event: self.login()
        )

    def show_register(self):
        if self.busy:
            return
        self.clear()
        self.page = "register"
        self.nav.configure(text="> " + self.t("signup"))

        card = self.glow_card(self.content, PURPLE)

        self.title_block(
            card,
            self.t("new"),
            self.t("create")
        )

        self.username_entry = self.entry(
            card,
            self.t("username")
        )

        self.password_entry = self.entry(
            card,
            self.t("password"),
            True
        )

        self.confirm_entry = self.entry(
            card,
            self.t("confirm"),
            True
        )

        self.action_button = self.button(
            card,
            self.t("signup") + "  →",
            self.register_user
        )

        self.button(
            card,
            self.t("back"),
            self.show_login,
            False
        )

        self.status_label(card)
        self.username_entry.focus_set()

        self.confirm_entry.bind(
            "<Return>",
            lambda event: self.register_user()
        )

    def send_request(self, route, username, password, callback):
        if self.busy:
            return

        self.busy = True
        page = self.page

        self.set_status(self.t("contact"), True)

        if self.action_button is not None:
            self.action_button.configure(state="disabled")

        def worker():
            try:
                result = self.network.authenticate(route.lstrip("/"), username, password)
            except (OSError, RuntimeError, ValueError, EOFError) as exc:
                result = (0, str(exc) or "Cannot connect to TCP server")

            self.results.put(
                (page, callback, result)
            )

        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    def process_results(self):
        try:
            while True:
                page, callback, result = (
                    self.results.get_nowait()
                )

                self.busy = False

                if self.page == page:
                    if self.action_button is not None:
                        self.action_button.configure(
                            state="normal"
                        )

                    callback(*result)

        except queue.Empty:
            pass

        self.after(50, self.process_results)

    def login(self):
        if self.busy:
            return

        username = self.username_entry.get().strip()
        password = self.password_entry.get()

        if not username or not password:
            self.set_status(
                self.t("empty")
            )
            return

        def finished(code, message):
            if code == 200:
                self.show_dashboard(username)
            else:
                self.set_status(message)

        self.send_request(
            "/login",
            username,
            password,
            finished
        )

    def register_user(self):
        if self.busy:
            return

        username = self.username_entry.get().strip()
        password = self.password_entry.get()
        confirm = self.confirm_entry.get()

        if not username or len(username) > 50:
            self.set_status(
                self.t("user_error")
            )
            return

        if len(password) < 8:
            self.set_status(
                self.t("pass_error")
            )
            return

        if password != confirm:
            self.set_status(
                self.t("match_error")
            )
            return

        def finished(code, message):
            if code == 201:
                self.show_login()
                self.set_status(
                    self.t("created"),
                    True
                )
            else:
                self.set_status(message)

        self.send_request(
            "/register",
            username,
            password,
            finished
        )

    def dashboard_card(self, parent, title, value, color=CYAN):
        card = ctk.CTkFrame(
            parent,
            fg_color=CARD,
            corner_radius=14,
            border_width=1,
            border_color=("#C6D1E4", "#25314D")
        )
        card.pack(side="left", fill="both", expand=True, padx=5)

        ctk.CTkLabel(
            card,
            text=title,
            text_color=GRAY,
            font=("Consolas", 11)
        ).pack(pady=(15, 5))

        ctk.CTkLabel(
            card,
            text=value,
            text_color=color,
            font=("Consolas", 14, "bold")
        ).pack(pady=(0, 16))

        return card

    def show_dashboard(self, username):
        self.clear()
        self.page = "dashboard"
        self.nav.configure(text="> " + self.t("center"))
        self.current_username = username

        main = ctk.CTkScrollableFrame(
            self.content,
            fg_color=BG,
            corner_radius=0
        )
        main.pack(fill="both", expand=True, padx=14, pady=10)

        header = ctk.CTkFrame(main, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(12, 16))

        ctk.CTkLabel(
            header,
            text=self.t("center"),
            text_color=CYAN,
            font=("Consolas", 25, "bold")
        ).pack(side="left")

        self.tunnel_header_label = ctk.CTkLabel(
            header,
            text=self.t("offline"),
            text_color=RED,
            font=("Consolas", 12, "bold")
        )
        self.tunnel_header_label.pack(side="right")

        panel = ctk.CTkFrame(
            main,
            fg_color=CARD,
            corner_radius=20,
            border_width=1,
            border_color=("#C6D1E4", "#25314D")
        )
        panel.pack(fill="x", padx=18, pady=6)

        ctk.CTkLabel(
            panel,
            text=self.t("welcome") + ", " + username.upper(),
            text_color=WHITE,
            font=("Consolas", 21, "bold")
        ).pack(pady=(24, 6))

        ctk.CTkLabel(
            panel,
            text=self.t("tunnel_label"),
            text_color=GRAY,
            font=("Consolas", 12)
        ).pack(pady=(0, 18))

        connection = ctk.CTkFrame(
            panel,
            fg_color=INNER,
            corner_radius=18
        )
        connection.pack(fill="x", padx=24, pady=(0, 16))

        ctk.CTkLabel(
            connection,
            text="◉",
            text_color=PURPLE,
            font=("Consolas", 60, "bold")
        ).pack(pady=(12, 0))

        self.tunnel_status_label = ctk.CTkLabel(
            connection,
            text=self.t("disconnected"),
            text_color=RED,
            font=("Consolas", 20, "bold")
        )
        self.tunnel_status_label.pack(pady=(0, 10))

        self.tunnel_button = ctk.CTkButton(
            connection,
            text=self.t("connect"),
            command=self.tunnel_connect,
            width=260,
            height=44,
            corner_radius=10,
            fg_color=CYAN,
            hover_color=PURPLE,
            text_color=BG,
            font=("Consolas", 14, "bold")
        )
        self.tunnel_button.pack(pady=(0, 8))

        self.tunnel_detail_label = ctk.CTkLabel(
            connection, text=self.t("tunnel_label"), text_color=GRAY,
            font=("Consolas", 12), wraplength=500)
        self.tunnel_detail_label.pack(pady=(0, 12))

        self.vpn_test_button = ctk.CTkButton(
            connection, text=self.t("test"), command=lambda: self.begin_vpn_operation("verify"),
            width=260, fg_color=PURPLE, state="disabled")
        self.vpn_test_button.pack(pady=(0, 8))
        web_label = {"English": "TEST WEB PROXY", "Русский": "ТЕСТ ВЕБ-ПРОКСИ", "עברית": "בדיקת פרוקסי"}[self.language]
        self.web_test_button = ctk.CTkButton(connection, text=web_label,
                                            command=lambda: self.begin_vpn_operation("web_test"),
                                            width=260, fg_color=PURPLE, state="disabled")
        self.web_test_button.pack(pady=(0, 8))
        self.traffic_label = ctk.CTkLabel(connection, text="SOCKS5 OFFLINE",
                                         font=("Consolas", 12), text_color=CYAN)
        self.traffic_label.pack(pady=(0, 15))

        info = ctk.CTkFrame(panel, fg_color="transparent")
        info.pack(fill="x", padx=18, pady=(0, 18))

        self.dashboard_card(info, self.t("server"), self.tunnel_server, CYAN)
        self.dashboard_card(info, self.t("protocol"), self.t("tunnel_protocol"), PURPLE)
        timer_card = self.dashboard_card(info, self.t("session"), self.tunnel_time(), GREEN)
        self.tunnel_timer_label = timer_card.winfo_children()[-1]
        self.update_tunnel_display()

        ctk.CTkButton(
            main,
            text=self.t("logout"),
            command=self.show_login,
            width=260,
            height=44,
            corner_radius=10,
            fg_color=("#E4D9F4", "#281541"),
            hover_color=PURPLE,
            text_color=WHITE,
            font=("Consolas", 13, "bold")
        ).pack(pady=(14, 20))


if __name__ == "__main__":
    app = App()
    app.mainloop()