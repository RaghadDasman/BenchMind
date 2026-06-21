"""
حفظ جلسة الدخول في متصفّح المستخدم (localStorage) كي تبقى بعد تحديث الصفحة.

يخزّن التوكِنين (access + refresh) ضمن مفتاح واحد. كل العمليات دفاعية: لو فشل
المكوّن لأي سبب، يتصرّف التطبيق كأن لا حفظ — دون أن ينهار.

مهم: لا تستدعِ أكثر من عملية localStorage واحدة في نفس التشغيل (run) — كل عملية
تُنشئ مكوّنًا، واستدعاء عمليتين بنفس المفتاح يسبّب تعارض مفاتيح في Streamlit.
"""
from __future__ import annotations

import json

import streamlit as st

try:
    from streamlit_local_storage import LocalStorage
    _AVAILABLE = True
except Exception:  # pragma: no cover - المكتبة غير متوفرة
    _AVAILABLE = False

_KEY = "bm_session"


def _store() -> "LocalStorage":
    return LocalStorage()


def restore() -> None:
    """يستعيد التوكِنات من المتصفّح إلى session_state (إن وُجدت)."""
    if not _AVAILABLE or st.session_state.get("access_token"):
        return
    try:
        raw = _store().getItem(_KEY)
    except Exception:
        return
    if not raw:
        return
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return
    if data.get("at"):
        st.session_state["access_token"] = data["at"]
        st.session_state["refresh_token"] = data.get("rt", "")


def save() -> None:
    """يحفظ التوكِنات الحالية في المتصفّح."""
    if not _AVAILABLE:
        return
    try:
        _store().setItem(_KEY, json.dumps({
            "at": st.session_state.get("access_token", ""),
            "rt": st.session_state.get("refresh_token", ""),
        }), key="bm_persist_set")
    except Exception:
        pass


def clear() -> None:
    """يمسح الجلسة المحفوظة من المتصفّح (عند تسجيل الخروج)."""
    if not _AVAILABLE:
        return
    try:
        _store().deleteItem(_KEY, key="bm_persist_clear")
    except Exception:
        pass
