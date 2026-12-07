"""Launch the fully local AAC and hands-free controller."""
from __future__ import annotations
import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
from pathlib import Path
import shutil
from src.app_paths import resource_directory, user_data_directory

def application_directory()->Path:
    """Return the folder beside the source project or packaged executable."""
    return resource_directory()

def load_config()->dict:
    default_path=application_directory()/"config"/"settings.yaml"
    path=user_data_directory()/"config"/"settings.yaml"
    try:
        import yaml
        if path!=default_path and not path.exists():
            path.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(default_path,path)
        elif path==default_path:
            path.parent.mkdir(parents=True,exist_ok=True)
        with open(path,encoding="utf-8") as f:config=yaml.safe_load(f) or {}
        defaults={}
        if default_path.exists():
            with open(default_path,encoding="utf-8") as f:defaults=yaml.safe_load(f) or {}
        # Repair stale per-user settings copied by older portable releases.
        # Keep valid custom settings and restore newly added local voice options.
        from src.speech.voice_commands import (
            DEFAULT_ASR_CORRECTIONS, repair_voice_aliases, repair_voice_targets,
        )
        speech=config.setdefault("speech",{})
        default_speech=defaults.get("speech",{})
        changed=False
        if speech.get("tts_enabled") is not True:
            speech["tts_enabled"]=True
            changed=True
        # This build intentionally starts with real Windows input enabled.
        # Migrate older per-user settings so their former dry-run default cannot
        # silently put the app back into simulation after an upgrade.
        app_settings=config.setdefault("app",{})
        if app_settings.get("dry_run") is not False or app_settings.get("live_cursor") is not True:
            app_settings["dry_run"]=False
            app_settings["live_cursor"]=True
            changed=True
        for key in ("voice_mode","voice_shortcuts","voice_open_targets",
                    "tts_echo_tail_sec","confirmation_max_chars","stt_engine",
                    "whisper_model_dir","whisper","asr_corrections"):
            if key not in speech and key in default_speech:
                speech[key]=default_speech[key]
                changed=True
        default_corrections=default_speech.get("asr_corrections",DEFAULT_ASR_CORRECTIONS)
        user_corrections=speech.get("asr_corrections",{})
        if isinstance(default_corrections,dict) and isinstance(user_corrections,dict):
            # Keep built-in phonetic fixes available even when a packaged or
            # test settings file contains only a partial correction mapping.
            merged_corrections=dict(DEFAULT_ASR_CORRECTIONS)
            merged_corrections.update(default_corrections)
            merged_corrections.update(user_corrections)
            if merged_corrections != user_corrections:
                speech["asr_corrections"]=merged_corrections
                changed=True
        # Keep an explicit per-user model choice; the bundled default is only
        # copied above when the user has not selected a model yet.
        selected_whisper_model=speech.get("whisper_model_dir")
        if isinstance(selected_whisper_model,str) and selected_whisper_model != selected_whisper_model.strip():
            speech["whisper_model_dir"]=selected_whisper_model.strip()
            changed=True
        if speech.get("input_mode") == "scan":
            speech["input_mode"]="hand"
            changed=True
        # Retire removed hand shortcuts from migrated user configurations.
        system=config.setdefault("system_control",{})
        # Older releases enabled continuous hover speech by default; turn that
        # default off once while preserving a preference set in this release.
        if not system.get("blind_readout_default_migrated", False):
            system["blind_mode"] = False
            system["blind_readout_default_migrated"] = True
            changed = True
        vision_config=config.setdefault("vision",{})
        vision_actions=vision_config.setdefault("gesture_actions",{})
        if (vision_actions.get("OPEN_PALM") == "click_left"
                and "INDEX_CURL" in vision_actions):
            vision_actions.pop("OPEN_PALM",None)
            changed=True
        gesture_modes=system.setdefault("gesture_modes",{})
        aac_actions=gesture_modes.get("aac",{})
        if (isinstance(aac_actions,dict)
                and aac_actions.get("OPEN_PALM") == "click_left"
                and "INDEX_CURL" in aac_actions):
            aac_actions.pop("OPEN_PALM",None)
            changed=True
        if path != default_path and system.get("cursor_move_duration_sec") == 0.025:
            system["cursor_move_duration_sec"] = 0.0
            changed=True
        removed_gestures={"THREE_FINGERS":"toggle_context", "FIST":"pause_toggle",
                          "THUMB_UP":"speak_status"}
        action_maps=[system.setdefault("global_gesture_actions",{}),
                     vision_actions]
        action_maps.extend(gesture_modes.values())
        for action_map in action_maps:
            if not isinstance(action_map,dict):
                continue
            for gesture, removed_action in removed_gestures.items():
                if action_map.get(gesture)==removed_action:
                    action_map.pop(gesture)
                    changed=True
        aliases=speech.get("voice_commands")
        removed_voice_actions=("pause","resume","change_mode","mode_hand","mode_voice",
                               "mode_dictation","mode_gaze")
        if isinstance(aliases,dict):
            for action in removed_voice_actions:
                if action in aliases:
                    aliases.pop(action,None)
                    changed=True
        fixed=repair_voice_aliases(aliases)
        if aliases != fixed:
            speech["voice_commands"]=fixed
            changed=True
        target_aliases=speech.get("voice_open_targets")
        fixed_targets=repair_voice_targets(target_aliases,default_speech.get("voice_open_targets",{}))
        if target_aliases != fixed_targets:
            speech["voice_open_targets"]=fixed_targets
            changed=True
        gaze=config.setdefault("gaze_control",{})
        if gaze.get("mouth_long_action")=="speak_status":
            gaze["mouth_long_action"]="none"
            changed=True
        if changed:
            path.parent.mkdir(parents=True,exist_ok=True)
            with open(path,"w",encoding="utf-8",newline="\n") as f:
                yaml.safe_dump(config,f,allow_unicode=True,sort_keys=False)
        return config
    except Exception as e:
        print(f"Không đọc được settings.yaml ({e}); dùng cấu hình tối thiểu.")
        return {"phrases":["Tôi cần hỗ trợ","Xin chờ một chút","Đồng ý / Có","Không / Chưa cần"],"app":{"dry_run":False,"live_cursor":True}}

def main()->None:
    base=user_data_directory()
    for folder in ("logs","data","models"):
        os.makedirs(base/folder,exist_ok=True)
    os.chdir(base)
    from PySide6.QtWidgets import QApplication
    from src.ui.app_window import AACWindow
    application=QApplication([])
    application.setApplicationName("Project")
    application.setOrganizationName("Project")
    window=AACWindow(load_config())
    window.show()
    raise SystemExit(application.exec())

if __name__=="__main__":main()
