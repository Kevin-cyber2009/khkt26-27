"""Offline command matching for short Vietnamese voice commands."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from collections.abc import Mapping, Sequence


DEFAULT_VOICE_COMMANDS: dict[str, list[str]] = {
    "next": ["tiếp", "tiếp theo"], "previous": ["lùi", "quay lại"],
    "select": ["chọn", "ok", "ô kê"], "read": ["đọc", "đọc lại", "đọc lại giúp tôi"],
    "delete": ["xóa", "xóa chữ", "xóa một chữ"], "clear": ["xóa hết"], "space": ["cách", "dấu cách"],
    "newline": ["xuống dòng", "enter"], "scroll_down": ["cuộn xuống"],
    "scroll_up": ["cuộn lên"],
    "click_left": ["click trái", "nhấn trái", "bấm trái"],
    "click_right": ["click phải", "nhấn phải", "bấm phải"],
    "double_click": ["nháy đúp", "nhấp đúp"],
    "drag_start": ["bắt đầu kéo", "giữ chuột"],
    "drop": ["thả chuột", "nhả chuột"],
    "switch_window": ["chuyển cửa sổ", "đổi cửa sổ"],
    "precision_on": ["chậm lại", "chế độ chính xác", "bật chế độ chính xác", "chính xác"],
    "precision_off": ["tốc độ bình thường", "tắt chế độ chính xác", "tắt chậm lại"],
    "live_on": ["bật chuột thật", "bật điều khiển thật", "tiếp tục điều khiển thật"],
    "live_off": ["tắt chuột thật", "tắt điều khiển thật", "ngừng điều khiển thật"],
    "dwell_on": ["bật giữ nhìn", "bật tự click"],
    "dwell_off": ["tắt giữ nhìn", "tắt tự click", "khóa tự click"],
    "hud_minimize": ["thu gọn", "thu nhỏ cửa sổ", "bật thanh nổi"],
    "hud_expand": ["mở rộng", "hiện cửa sổ", "mở cửa sổ chính"],
    "start_dictation": ["bật chế độ nhập chữ", "bắt đầu nhập chữ", "bật nhập chữ",
                         "bắt đầu đọc chính tả", "đọc chính tả", "gõ chữ bằng giọng nói"],
    "stop_dictation": ["dừng gõ", "dừng nhập chữ", "chuyển sang lệnh", "chế độ lệnh thoại", "lệnh thoại"],
    "search_focus": ["thanh tìm kiếm", "tìm kiếm", "thanh địa chỉ"],
    "search_in_page": ["tìm trong trang", "tìm trên trang"],
    "search_submit": ["tìm", "tìm đi", "gửi tìm kiếm"],
    "editor_focus": ["vào soạn thảo", "soạn văn bản", "bắt đầu gõ"],
    "new_document": ["tài liệu mới", "văn bản mới"],
    "message_focus": ["vào ô gửi tin nhắn", "ô soạn tin nhắn", "soạn tin nhắn", "nhắn tin"],
    "contact_search": ["tìm bạn bè", "tìm người", "tìm cuộc trò chuyện", "tìm danh bạ"],
    "shutdown": ["tắt máy tính", "tắt máy"],
    "confirm_shutdown": ["xác nhận tắt máy"],
    "cancel_shutdown": ["hủy tắt máy", "huỷ tắt máy", "không tắt máy"],
    "cancel": ["hủy", "huỷ", "hủy lệnh", "thôi", "dừng lại"],
}

DEFAULT_ASR_CORRECTIONS: dict[str, str] = {
    "da lo": "Zalo", "za lo": "Zalo",
    "du tu be": "YouTube", "du túp bê": "YouTube", "diu túp": "YouTube",
    "phây búc": "Facebook", "phây book": "Facebook",
    "mết sen gơ": "Messenger", "mét sen gơ": "Messenger",
    "gờ gồ": "Google", "gu gồ": "Google", "gụ gồ": "Google",
    "cờ rôm": "Chrome", "chờ rôm": "Chrome",
    "nốt pát": "Notepad", "nốt bát": "Notepad",
}


def apply_asr_corrections(text: str, corrections: Mapping[str, str] | None = None) -> str:
    """Replace configured Vietnamese ASR slips as whole phrases, preserving context."""
    result = str(text)
    mapping = DEFAULT_ASR_CORRECTIONS if corrections is None else corrections
    if not isinstance(mapping, Mapping):
        return result
    # Long phrases first so a short alias cannot consume part of a longer one.
    for source, replacement in sorted(mapping.items(), key=lambda item: len(str(item[0])), reverse=True):
        source, replacement = str(source).strip(), str(replacement)
        if not source or not replacement:
            continue
        phrase_pattern = r"\s+".join(re.escape(part) for part in source.split())
        pattern = re.compile(rf"(?<!\w){phrase_pattern}(?!\w)", re.IGNORECASE)

        def replace(match: re.Match[str], canonical: str = replacement) -> str:
            observed = match.group(0)
            if observed.isupper():
                return canonical.upper()
            if observed.istitle():
                return canonical
            return canonical

        result = pattern.sub(replace, result)
    return result


def _strip_command_fillers(phrase: str) -> str:
    """Remove a small, explicit set of polite words only from command edges."""
    words = phrase.split()
    leading = (("hay",), ("giup", "toi"), ("giup", "minh"), ("lam", "on"))
    trailing = (("nhe",), ("nha",), ("voi",), ("di",),
                ("giup", "toi"), ("giup", "minh"))
    changed = True
    while words and changed:
        changed = False
        for filler in leading:
            if tuple(words[:len(filler)]) == filler:
                words = words[len(filler):]
                changed = True
                break
    changed = True
    while words and changed:
        changed = False
        for filler in trailing:
            if tuple(words[-len(filler):]) == filler:
                words = words[:-len(filler)]
                changed = True
                break
    return " ".join(words)


def repair_voice_aliases(commands: Mapping[str, Sequence[str]] | None) -> dict[str, list[str]]:
    """Merge user aliases with Vietnamese defaults and discard mojibake entries."""
    repaired = {action: list(aliases) for action, aliases in DEFAULT_VOICE_COMMANDS.items()}
    if not isinstance(commands, Mapping):
        return repaired
    for action, aliases in commands.items():
        if not isinstance(aliases, Sequence) or isinstance(aliases, (str, bytes)):
            continue
        valid = [str(alias).strip() for alias in aliases
                 if str(alias).strip() and "?" not in str(alias) and "\ufffd" not in str(alias)]
        if valid:
            merged = list(repaired.get(str(action), []))
            for alias in valid:
                if alias not in merged:
                    merged.append(alias)
            repaired[str(action)] = merged
    return repaired


def repair_voice_targets(targets: Mapping[str, Mapping[str, object]] | None,
                         defaults: Mapping[str, Mapping[str, object]] | None = None
                         ) -> dict[str, dict[str, object]]:
    """Restore missing configured targets and remove broken aliases from user config."""
    repaired = {str(key): dict(value) for key, value in (defaults or {}).items()}
    if not isinstance(targets, Mapping):
        return repaired
    for key, value in targets.items():
        if not isinstance(value, Mapping):
            continue
        target_id = str(key)
        merged = dict(repaired.get(target_id, {}))
        merged.update(value)
        default_target = repaired.get(target_id, {})
        label = merged.get("label")
        if isinstance(label, str) and ("?" in label or "\ufffd" in label):
            if "label" in default_target:
                merged["label"] = default_target["label"]
        raw_aliases = value.get("aliases", [])
        aliases = ([str(alias).strip() for alias in raw_aliases
                    if isinstance(alias, str) and alias.strip()
                    and "?" not in alias and "\ufffd" not in alias]
                   if isinstance(raw_aliases, Sequence) and not isinstance(raw_aliases, (str, bytes)) else [])
        default_aliases = default_target.get("aliases", [])
        merged["aliases"] = list(dict.fromkeys(
            [str(alias) for alias in default_aliases if isinstance(alias, str)] + aliases))
        repaired[target_id] = merged
    return repaired


def normalize_vietnamese(text: str) -> str:
    """Normalize accents and punctuation for reliable exact command matching."""
    text = text.lower().replace("đ", "d")
    text = "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def join_dictation(current: str, transcript: str) -> str:
    """Normalize one Vosk phrase and add a natural separator to existing text."""
    addition = " ".join(str(transcript).split())
    if not addition:
        return ""
    if current and not current[-1].isspace() and addition[0] not in ",.!?;:%)]}":
        addition = " " + addition
    return addition


def mode_when_microphone_enabled(current_mode: str) -> str:
    """Make the mic button enter a mode that consumes speech transcripts."""
    return current_mode if current_mode in {"voice", "dictation"} else "voice"


class VoiceCommandRouter:
    """Resolve configured aliases to actions without confusing free dictation."""
    def __init__(self, commands: Mapping[str, Sequence[str]] | None = None) -> None:
        self.commands = repair_voice_aliases(commands)
        self._lookup = {normalize_vietnamese(alias): action for action, aliases in self.commands.items() for alias in aliases}
        self._normalized_aliases = [(normalize_vietnamese(alias), action)
                                    for action, aliases in self.commands.items()
                                    for alias in aliases
                                    if len(normalize_vietnamese(alias)) >= 4]

    def resolve(self, transcript: str) -> str | None:
        """Resolve exact commands first, then conservative near-matches for ASR errors.

        Fuzzy matching is restricted to configured command phrases, ignores very short
        aliases, and requires a clear margin over the second-best command. Free dictation
        therefore cannot accidentally turn into an arbitrary system action.
        """
        phrase = normalize_vietnamese(transcript)
        if not phrase:
            return None
        exact = self._lookup.get(phrase)
        if exact:
            return exact
        cleaned = _strip_command_fillers(phrase)
        if cleaned and cleaned != phrase:
            exact = self._lookup.get(cleaned)
            if exact:
                return exact
            phrase = cleaned
        if len(phrase) < 4:
            return None
        ranked = sorted(
            ((SequenceMatcher(None, phrase, alias).ratio(), action)
             for alias, action in self._normalized_aliases),
            reverse=True,
        )
        if not ranked or ranked[0][0] < 0.88:
            return None
        best_score, best_action = ranked[0]
        second_score = next((score for score, action in ranked[1:] if action != best_action), 0.0)
        return best_action if best_score - second_score >= 0.06 else None

    @staticmethod
    def search_query(transcript: str) -> str | None:
        """Extract an explicit Vietnamese search request, preserving its accents."""
        words = str(transcript).strip().split()
        normalized = [normalize_vietnamese(word) for word in words]
        if len(words) >= 3 and normalized[:2] == ["tim", "kiem"]:
            return " ".join(words[2:])
        if len(words) >= 2 and normalized[0] == "tim" and normalized[1] != "kiem":
            return " ".join(words[1:])
        return None

    @staticmethod
    def resolve_target(transcript: str, targets: Mapping[str, Mapping[str, object]]) -> str | None:
        """Match only configured open targets, optionally preceded by a natural open verb."""
        normalized = normalize_vietnamese(transcript)
        # ASR often retains polite lead-ins such as "bạn hãy" before a clear command.
        normalized = re.sub(r"^(?:(?:ban hay|toi muon|giup toi|ban|toi|hay)\s+)+", "", normalized)
        normalized = re.sub(r"^(?:mo|bat|khoi dong)(?:\s+(?:cho toi|giup toi))?\s+", "", normalized)
        normalized = re.sub(r"\s+(?:di|nhe|voi|giup toi)$", "", normalized)
        for target_id, target in targets.items():
            aliases = [str(target_id), str(target.get("label", ""))]
            aliases.extend(str(alias) for alias in target.get("aliases", [])
                           if isinstance(alias, str))
            if normalized in {normalize_vietnamese(alias) for alias in aliases if alias.strip()}:
                return str(target_id)
        # Only tolerate a small transcription slip against a known target name.
        # Never use this to launch an unconfigured application or URL.
        candidates = [
            (SequenceMatcher(None, normalized, normalize_vietnamese(alias)).ratio(), str(target_id))
            for target_id, target in targets.items()
            for alias in [str(target_id), str(target.get("label", "")), *[
                str(item) for item in target.get("aliases", []) if isinstance(item, str)
            ]]
            if len(normalize_vietnamese(alias)) >= 5
        ]
        candidates.sort(reverse=True)
        if candidates and candidates[0][0] >= 0.90:
            second = next((score for score, target_id in candidates[1:]
                           if target_id != candidates[0][1]), 0.0)
            if candidates[0][0] - second >= 0.05:
                return candidates[0][1]
        return None
