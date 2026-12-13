"""Terminal interface for HAMED AI personal agent."""
from personal_agent.core import PersonalAgent


def main():
    agent = PersonalAgent()
    print("HAMED AI | دستیار شخصی مستقل")
    print("برای خروج exit را وارد کن. حافظه محلی در personal_agent/data ذخیره می‌شود.")
    while True:
        try:
            text = input("\\nحامد > ").strip()
            if text.lower() in {"exit", "quit"}:
                break
            if text:
                print("\\nHAMED AI > " + agent.chat(text))
        except (KeyboardInterrupt, EOFError):
            break
    print("HAMED AI بسته شد.")


if __name__ == "__main__":
    main()
