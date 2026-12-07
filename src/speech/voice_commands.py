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
    "blind_read_on": ["bật đọc con trỏ", "bật đọc màn hình", "bật đọc vị trí", "bật chế độ khiếm thị", "mở đọc màn hình"],
    "blind_read_off": ["tắt đọc con trỏ", "tắt đọc màn hình", "tắt đọc vị trí", "tắt chế độ khiếm thị"],
    "read_pointer": ["đọc vị trí", "đọc ở đây", "trỏ ở đâu", "con trỏ ở đâu", "chuột ở đâu", "đây là gì", "đang ở đâu"],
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
    # PhoWhisper may split short Vietnamese product names into phonetic syllables.
    "mở ra lộ": "mở Zalo", "mở ra lô": "mở Zalo",
    "mở gia lô": "mở Zalo", "mở dạ lô": "mở Zalo",
    "mở da lộ": "mở Zalo", "mở xa lộ": "mở Zalo",
    "ra lộ": "Zalo", "ra lô": "Zalo", "gia lô": "Zalo",
    "dạ lô": "Zalo", "da lộ": "Zalo", "za lô": "Zalo",
    "du túp": "YouTube", "iu túp": "YouTube", "iu túp bê": "YouTube",
    "gô gồ": "Google", "mết xen gơ": "Messenger",
    "mở uốt": "mở Word", "mở quất": "mở Word",
    "mở ích xeo": "mở Excel", "mở ít xeo": "mở Excel",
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


def _strip_leading_stutter(normalized: str) -> str:
    """Drop one-letter ASR stutters only before a known command verb."""
    command = r"(?:mo|bat|khoi dong|vao|tim|cuon|bam|nhan|chon|tat|thu|dung|doc|xoa|chuyen|doi|huy|thoi)"
    return re.sub(rf"^(?:[a-z]\s+)+(?={command}\b)", "", normalized)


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


def phonetic_vietnamese(text: str) -> str:
    """Normalize common Vietnamese initial-consonant ASR substitutions."""
    normalized = normalize_vietnamese(text)
    rewritten: list[str] = []
    for word in normalized.split():
        # Match longer initials first; these are pronunciation variants, not
        # semantic substitutions (so opposing commands such as bật/tắt remain distinct).
        for source, replacement in (("ngh", "ng"), ("gh", "g"), ("ph", "f"),
                                    ("tr", "ch"), ("gi", "d"), ("r", "d"),
                                    ("z", "d"), ("s", "x"), ("k", "c"),
                                    ("q", "c")):
            if word.startswith(source):
                word = replacement + word[len(source):]
                break
        rewritten.append(word)
    return " ".join(rewritten)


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
        phonetic_owners: dict[str, set[str]] = {}
        for action, aliases in self.commands.items():
            for alias in aliases:
                key = phonetic_vietnamese(alias)
                if key:
                    phonetic_owners.setdefault(key, set()).add(action)
        self._phonetic_lookup = {
            key: next(iter(actions)) for key, actions in phonetic_owners.items()
            if len(actions) == 1
        }
        self._phonetic_aliases = [
            (phonetic_vietnamese(alias), action)
            for action, aliases in self.commands.items()
            for alias in aliases
            if len(normalize_vietnamese(alias)) >= 4
        ]

    def resolve(self, transcript: str) -> str | None:
        """Resolve exact commands first, then conservative near-matches for ASR errors.

        Fuzzy matching is restricted to configured command phrases, ignores very short
        aliases, and requires a clear margin over the second-best command. Free dictation
        therefore cannot accidentally turn into an arbitrary system action.
        """
        raw_phrase = normalize_vietnamese(transcript)
        if not raw_phrase:
            return None
        stutter_stripped = _strip_leading_stutter(raw_phrase)
        candidates = (raw_phrase, stutter_stripped,
                      _strip_command_fillers(raw_phrase),
                      _strip_command_fillers(stutter_stripped))
        phrase = stutter_stripped
        for candidate in candidates:
            if candidate:
                exact = self._lookup.get(candidate)
                if exact:
                    return exact
        phrase = _strip_command_fillers(stutter_stripped)
        if len(phrase) < 4:
            return None
        phonetic_phrase = phonetic_vietnamese(phrase)
        exact = self._phonetic_lookup.get(phonetic_phrase)
        if exact:
            return exact

        # Retain each action's strongest alias score so duplicate aliases do not
        # distort the best-versus-second-best margin.
        scores: dict[str, float] = {}
        for (raw_alias, action), (phonetic_alias, _phonetic_action) in zip(
                self._normalized_aliases, self._phonetic_aliases):
            score = max(
                SequenceMatcher(None, phrase, raw_alias).ratio(),
                SequenceMatcher(None, phonetic_phrase, phonetic_alias).ratio(),
            )
            scores[action] = max(scores.get(action, 0.0), score)
        ranked = sorted(((score, action) for action, score in scores.items()), reverse=True)
        threshold = 0.84 if len(phrase) >= 7 else 0.86
        if not ranked or ranked[0][0] < threshold:
            return None
        best_score, best_action = ranked[0]
        second_score = ranked[1][0] if len(ranked) > 1 else 0.0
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
        normalized = _strip_leading_stutter(normalize_vietnamese(transcript))
        # ASR often retains polite lead-ins such as "bạn hãy" before a clear command.
        normalized = re.sub(r"^(?:(?:ban hay|toi muon|giup toi|ban|toi|hay)\s+)+", "", normalized)
        normalized = re.sub(r"^(?:mo|bat|khoi dong|vao)(?:\s+(?:cho toi|giup toi))?\s+", "", normalized)
        normalized = re.sub(r"\s+(?:di|nhe|voi|giup toi)$", "", normalized)
        target_aliases: dict[str, set[str]] = {}
        for target_id, target in targets.items():
            aliases = [str(target_id), str(target.get("label", ""))]
            aliases.extend(str(alias) for alias in target.get("aliases", [])
                           if isinstance(alias, str))
            for alias in aliases:
                if alias.strip():
                    target_aliases.setdefault(normalize_vietnamese(alias), set()).add(str(target_id))
        owners = target_aliases.get(normalized, set())
        if len(owners) == 1:
            return next(iter(owners))

        phonetic_phrase = phonetic_vietnamese(normalized)
        phonetic_targets: dict[str, set[str]] = {}
        spaceless_targets: dict[str, set[str]] = {}
        for alias, target_ids in target_aliases.items():
            phonetic_alias = phonetic_vietnamese(alias)
            phonetic_targets.setdefault(phonetic_alias, set()).update(target_ids)
            compact_alias = phonetic_alias.replace(" ", "")
            if len(compact_alias) >= 4:
                spaceless_targets.setdefault(compact_alias, set()).update(target_ids)
        owners = phonetic_targets.get(phonetic_phrase, set())
        if len(owners) == 1:
            return next(iter(owners))
        owners = spaceless_targets.get(phonetic_phrase.replace(" ", ""), set())
        if len(owners) == 1:
            return next(iter(owners))

        # Only tolerate a small transcription slip against configured target names.
        # Never use this to launch an unconfigured application or URL.
        scores: dict[str, float] = {}
        for alias, target_ids in target_aliases.items():
            if len(alias) < 5:
                continue
            score = max(SequenceMatcher(None, normalized, alias).ratio(),
                        SequenceMatcher(None, phonetic_phrase,
                                        phonetic_vietnamese(alias)).ratio())
            for target_id in target_ids:
                scores[target_id] = max(scores.get(target_id, 0.0), score)
        candidates = sorted(((score, target_id) for target_id, score in scores.items()),
                            reverse=True)
        if candidates and candidates[0][0] >= 0.85:
            second = candidates[1][0] if len(candidates) > 1 else 0.0
            if candidates[0][0] - second >= 0.05:
                return candidates[0][1]
        return None
