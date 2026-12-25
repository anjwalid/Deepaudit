"""Report language is selected per download, independently of the scan language."""


class ReportLocale:
    def __init__(self, locale: str):
        self.lang = "en" if locale.lower().split("-")[0] == "en" else "fr-FR"

    def __call__(self, fr: str, en: str) -> str:
        return en if self.lang == "en" else fr
