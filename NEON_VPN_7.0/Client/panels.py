"""Auxiliary windows; network operations run outside Tk's main thread."""
import customtkinter as ctk
import queue
import threading
from tkinter import messagebox

BG = ("#F2F5FC", "#050611")
CARD = ("#FFFFFF", "#10162A")
CYAN = ("#126B9C", "#00F0FF")
PURPLE = ("#7545B8", "#B54CFF")
WHITE = ("#18243A", "#F5F4FF")
GRAY = ("#52637C", "#91A1C5")

LABELS = {
    "English": ["Send", "Diagnose", "Type a question", "Refresh", "Revoke other sessions", "Revoke user's sessions", "Username", "Working...", "Do not enter passwords or keys.", "Confirm session revocation?", "Remembered connection history (UTC)", "Server statistics", "Registered accounts", "Active account sessions", "Active TCP streams", "Uploaded / downloaded", "Failed logins / blocked attempts", "Recent events (UTC)", "Sessions revoked", "No completed streams."],
    "Русский": ["Отправить", "Диагностика", "Напиши вопрос", "Обновить", "Завершить другие сессии", "Завершить сессии пользователя", "Имя пользователя", "Выполняю...", "Не вводи пароли или ключи.", "Завершить сессии?", "История завершённых соединений (UTC)", "Статистика сервера", "Зарегистрированные аккаунты", "Активные сессии аккаунтов", "Активные TCP-соединения", "Отправлено / получено", "Неудачные входы / блокировки", "Последние события (UTC)", "Завершено сессий", "Нет завершённых соединений."],
    "עברית": ["שליחה", "אבחון", "כתבו שאלה", "רענון", "סיום חיבורים אחרים", "סיום חיבורי משתמש", "שם משתמש", "מבצע...", "אין להזין סיסמאות או מפתחות.", "לסיים את החיבורים?", "היסטוריית חיבורים שהסתיימו (UTC)", "סטטיסטיקת שרת", "חשבונות רשומים", "חיבורי חשבון פעילים", "חיבורי TCP פעילים", "נשלח / התקבל", "כניסות שנכשלו / חסימות", "אירועים אחרונים (UTC)", "חיבורים הסתיימו", "אין חיבורים שהסתיימו."],
}


class AsyncPanel(ctk.CTkToplevel):
    def __init__(self, parent, title, language):
        super().__init__(parent)
        self.language = language
        self.labels = LABELS[language]
        self.title(title)
        self.geometry("680x570")
        self.minsize(470, 400)
        self.configure(fg_color=BG)
        self.results = queue.Queue()
        self.busy = False
        self.buttons = []
        ctk.CTkLabel(self, text=title, font=("Consolas", 24, "bold"),
                     text_color=CYAN).pack(pady=(18, 10))
        self.output = ctk.CTkTextbox(self, wrap="word", font=("Arial", 14),
                                     fg_color=CARD, text_color=WHITE, border_width=1,
                                     border_color=PURPLE)
        self.output.pack(fill="both", expand=True, padx=20, pady=6)
        self.output.configure(state="disabled")
        self.controls = ctk.CTkFrame(self, fg_color="transparent")
        self.controls.pack(fill="x", padx=20, pady=6)
        self.status = ctk.CTkLabel(self, text="", text_color=GRAY, wraplength=420)
        self.status.pack(pady=(0, 10))
        self.job = self.after(100, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def add_button(self, title, command, parent=None):
        btn = ctk.CTkButton(parent or self.controls, text=title, command=command,
                            fg_color=PURPLE, height=36)
        btn.pack(fill="x", pady=3)
        self.buttons.append(btn)
        return btn

    def write(self, value, append=False):
        self.output.configure(state="normal")
        if not append:
            self.output.delete("1.0", "end")
        self.output.insert("end", str(value))
        if append:
            self.output.see("end")
        else:
            self.output.see("1.0")
        self.output.configure(state="disabled")

    def run(self, task, finished):
        if self.busy:
            return
        self.busy = True
        for button in self.buttons:
            button.configure(state="disabled")
        self.status.configure(text=self.labels[7])

        def worker():
            try:
                self.results.put((finished, task(), None))
            except Exception as exc:
                self.results.put((finished, None, str(exc) or type(exc).__name__))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            callback, result, error = self.results.get_nowait()
            self.busy = False
            for button in self.buttons:
                button.configure(state="normal")
            self.status.configure(text=error or "")
            if not error:
                callback(result)
        except queue.Empty:
            pass
        self.job = self.after(100, self.poll)

    def close(self):
        self.after_cancel(self.job)
        self.destroy()


class AIWindow(AsyncPanel):
    def __init__(self, parent, assistant, language):
        super().__init__(parent, "NEON AI", language)
        self.assistant = assistant
        self.entry = ctk.CTkEntry(self.controls, placeholder_text=self.labels[2], height=36)
        self.entry.pack(fill="x", pady=3)
        self.entry.bind("<Return>", lambda event: self.ask())
        self.add_button(self.labels[0], self.ask)
        self.add_button(self.labels[1], lambda: self.ask(True))
        self.status.configure(text=self.labels[8])
        hello = self.assistant.answer("hello", self.language)
        self.write("NEON AI: " + hello + "\n\n")

    def ask(self, diagnostic=False):
        if self.busy:
            return
        question = self.labels[1] if diagnostic else self.entry.get().strip()
        if not question:
            return
        self.entry.delete(0, "end")
        self.write("› " + question + "\n\n", append=True)
        def done(answer):
            self.write("NEON AI: " + answer + "\n\n", append=True)
            self.status.configure(text=self.labels[8])
        self.run(lambda: self.assistant.answer(question, self.language, diagnostic), done)


class HistoryWindow(AsyncPanel):
    def __init__(self, parent, network, language):
        super().__init__(parent, self_title(language, 10), language)
        self.network = network
        self.add_button(self.labels[3], self.refresh)
        self.add_button(self.labels[4], self.revoke)
        self.refresh()

    def refresh(self):
        def fetch():
            return self.network.authenticated("history"), self.network.authenticated("sessions"), self.network.authenticated("profile")
        def done(result):
            data, sessions, profile = result
            lines = [f"{self.labels[13]}: {sessions['active_sessions']}",
                     f"Last login (UTC): {profile['profile'].get('last_login')}",
                     f"Streams: {data['streams']}",
                     f"{self.labels[15]}: {data['bytes_up']:,} B / {data['bytes_down']:,} B", ""]
            for row in data["history"]:
                lines.append(f"{row['started_at']} | {row['duration_seconds']} s | {row['outcome']}\n"
                             f"↑ {row['bytes_up']:,} B   ↓ {row['bytes_down']:,} B")
            if not data["history"]:
                lines.append(self.labels[19])
            self.write("\n\n".join(lines))
        self.run(fetch, done)

    def revoke(self):
        if messagebox.askyesno("NEON", self.labels[9], parent=self):
            self.run(lambda: self.network.authenticated("revoke_others"), lambda result: self.refresh())


class AdminWindow(AsyncPanel):
    def __init__(self, parent, network, language):
        super().__init__(parent, self_title(language, 11), language)
        self.network = network
        self.add_button(self.labels[3], self.refresh)
        self.username = ctk.CTkEntry(self.controls, placeholder_text=self.labels[6])
        self.username.pack(fill="x", pady=3)
        self.add_button(self.labels[5], self.revoke)
        self.refresh()

    def refresh(self):
        def done(data):
            lines = [
                f"{self.labels[12]}: {data['registered_users']}",
                f"{self.labels[13]}: {data['active_sessions']}",
                f"{self.labels[14]}: {data['active_streams']}",
                f"{self.labels[15]}: {data['bytes_up']:,} B / {data['bytes_down']:,} B",
                f"{self.labels[16]}: {data['failed_logins']} / {data['blocked_attempts']}",
                f"Uptime: {data['uptime_seconds']} s", "",
            ]
            lines.extend(f"{row['username']} — {row['sessions']} session(s)" for row in data["users"])
            lines += ["", self.labels[17]]
            lines.extend(f"{row['time']}  {row['event']}" for row in data["events"])
            self.write("\n".join(lines))
        self.run(lambda: self.network.authenticated("admin_stats"), done)

    def revoke(self):
        target = self.username.get().strip()
        if target and messagebox.askyesno("NEON", self.labels[9] + "\n" + target, parent=self):
            self.run(lambda: self.network.authenticated("admin_revoke", username=target), lambda result: self.refresh())


def self_title(language, index):
    return LABELS[language][index]
