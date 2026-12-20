"""TempoPilot desktop window (Tkinter, standard library only).

Author: Aryanmouli Cherupalli. This is the file PyInstaller packages
into TempoPilot.exe for Windows. Voice buttons use the platform speech
tools when present and fall back to typing, saying so plainly.
"""

import os
import sys
import tkinter as tk
from tkinter import scrolledtext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import handle, load_state, save_state  # noqa: E402

STATE_PATH = os.environ.get(
    "TEMPOPILOT_STATE",
    os.path.join(os.path.expanduser("~"), "tempopilot-state.json"),
)


class TempoPilotApp:
    def __init__(self, root):
        self.root = root
        root.title("TempoPilot Agent")
        root.geometry("760x620")
        root.configure(bg="#10131F")
        self.state = load_state(STATE_PATH)

        tk.Label(root, text="TempoPilot", font=("Segoe UI", 26, "bold"),
                 bg="#10131F", fg="#F5F1E6").pack(anchor="w", padx=20, pady=(16, 0))
        tk.Label(root, text="Your calendar and reminders assistant. "
                            "Plain words in, verified plans out.",
                 font=("Segoe UI", 11), bg="#10131F", fg="#A8B0C4").pack(anchor="w", padx=20)
        mode = "Gemini live" if os.environ.get("GEMINI_API_KEY") else "Offline demo mode (no Gemini key)"
        tk.Label(root, text=mode, font=("Segoe UI", 10, "bold"),
                 bg="#10131F", fg="#E8B34B").pack(anchor="w", padx=20, pady=(4, 10))

        self.output = scrolledtext.ScrolledText(
            root, wrap=tk.WORD, font=("Segoe UI", 11),
            bg="#181D30", fg="#F5F1E6", insertbackground="#F5F1E6", relief="flat")
        self.output.pack(fill="both", expand=True, padx=20, pady=6)
        self.say("TempoPilot", "Say help for commands, or briefing for your day.")

        row = tk.Frame(root, bg="#10131F")
        row.pack(fill="x", padx=20, pady=(6, 18))
        self.entry = tk.Entry(row, font=("Segoe UI", 12), bg="#181D30",
                              fg="#F5F1E6", insertbackground="#F5F1E6", relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=8)
        self.entry.bind("<Return>", lambda _event: self.send())
        tk.Button(row, text="Send", command=self.send, bg="#E8B34B", fg="#10131F",
                  font=("Segoe UI", 11, "bold"), relief="flat", padx=18).pack(side="left", padx=(8, 0))
        tk.Button(row, text="Voice", command=self.voice, bg="#232A45", fg="#F5F1E6",
                  font=("Segoe UI", 11), relief="flat", padx=14).pack(side="left", padx=(8, 0))
        self.entry.focus_set()

    def say(self, who, text):
        self.output.insert(tk.END, f"{who}: {text}\n\n")
        self.output.see(tk.END)

    def send(self):
        command = self.entry.get().strip()
        if not command:
            return
        self.entry.delete(0, tk.END)
        self.say("You", command)
        result = handle(self.state, command)
        self.state = result["state"]
        save_state(STATE_PATH, self.state)
        self.say("TempoPilot", result["reply"])
        self.speak(result["reply"])

    def voice(self):
        try:
            import speech_recognition  # optional, not bundled
            recognizer = speech_recognition.Recognizer()
            with speech_recognition.Microphone() as source:
                audio = recognizer.listen(source, timeout=5)
            self.entry.insert(0, recognizer.recognize_google(audio))
            self.send()
        except Exception:
            self.say("TempoPilot", "Voice input is not available on this "
                                   "machine, so typed input stays on. Type your command below.")

    def speak(self, text):
        try:
            import pyttsx3  # optional, not bundled
            engine = pyttsx3.init()
            engine.say(text[:300])
            engine.runAndWait()
        except Exception:
            pass  # text reply already shown; voice out is best effort


def main():
    root = tk.Tk()
    TempoPilotApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
