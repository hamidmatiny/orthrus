"""Untrusted-string handling shared by the HTML and Markdown reports (ADR-0024 O1, O3).

Every string from a scanned repository passes through ``defang`` before a report shows it, so
no report contains a followable ``scheme://`` URL. Markdown additionally escapes HTML and
CommonMark punctuation and folds line breaks and control characters into one space.
"""

from __future__ import annotations

import re

_SCHEME_SEP = re.compile(r"://")
# C0, DEL and C1 controls (ESC and CSI start terminal escape sequences), and line separators.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")
# Characters that can open markup or a link here: emphasis, code, links and images (via "["),
# table cells, strikethrough and heading closers. "&", "<" and ">" become entities.
_MD_PUNCT = re.compile(r"([\\`*_\[\]|~#])")
# GFM extended autolinks need no scheme: "www." and e-mail addresses. They are defanged like
# "://", because a backslash escape is resolved before the autolink step sees the text.
_WWW = re.compile(r"(?i)\b(www)\.")
_EMAIL_AT = re.compile(r"(?<=[\w.+-])@(?=[\w-]+\.)")


def defang(text: str) -> str:
    """``https://x`` becomes ``https[:]//x``; applies to every scheme, in any case."""
    return _SCHEME_SEP.sub("[:]//", text)


def one_line(text: str) -> str:
    return _CONTROL.sub(" ", text)


def md_escape(text: str) -> str:
    """Safe inside a Markdown paragraph, heading or table cell, whatever the input."""
    t = one_line(defang(text))
    t = _EMAIL_AT.sub("[@]", _WWW.sub(r"\1[.]", t))
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MD_PUNCT.sub(r"\\\1", t)
