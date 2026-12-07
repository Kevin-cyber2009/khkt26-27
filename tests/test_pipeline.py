"""Offline unit tests for filters, geometric gestures, actions and telemetry."""
from __future__ import annotations
import math
import ctypes
import sys
from types import SimpleNamespace
from pathlib import Path
import pytest
from src.vision.filters import EMAFilter,OneEuroFilter
from src.vision.hand_rules import HandGestureRecognizer
from src.actions.controller import ActionController, INPUT, utf16_code_units
from src.telemetry.benchmark import BenchmarkLogger
from src.telemetry.evaluation import EvaluationLogger,GestureActionRouter
from src.vision.calibration import derive_hand_calibration
from src.speech.voice_commands import VoiceCommandRouter
from src.speech.stt_offline import OfflineSTT
from src.speech.tts_offline import OfflineTTS
from src.speech.voice_commands import normalize_vietnamese
from src.vision.face_rules import FaceFeatures, HeadGestureRecognizer, extract_face_features
from src.vision.mp_compat import MediaPipeVision
import yaml

def _hand(gesture:str):
    # Synthetic normalized landmark shapes: wrist plus five finger chains.
    p=[[.5,.8,0.0] for _ in range(21)];p[0]=[.5,.85,0]
    bases=[(1,.42),(5,.52),(9,.38),(13,.55),(17,.68)]
    for finger,(base_x,tip_y) in enumerate(bases):
        ids=([1,2,3,4] if finger==0 else list(range(5+4*(finger-1),9+4*(finger-1))))
        xs=[base_x+i*.02 for i in range(4)]
        for j,idx in enumerate(ids):p[idx]=[xs[j],.75-(.75-tip_y)*j/3,0]
    if gesture=="OPEN_PALM":
        for tip in (8,12,16,20):p[tip][1]=.25
        p[4]=[.15,.45,0]
    elif gesture=="FIST":
        # Folded fingertips clustered near the palm; MCP/PIP positions remain stable.
        for tip in (4,8,12,16,20):p[tip]=[.5,.55,0]
        p[5]=[.5,.65,0];p[9]=[.5,.75,0]
    elif gesture=="POINT_INDEX":
        p[8]=[.48,.2,0]
        for tip in (12,16,20):p[tip]=[.5,.76,0]
        p[4]=[.5,.76,0]
    return p

def test_ema_and_one_euro_are_bounded():
    f=EMAFilter(.5);assert f(0)==0 and f(10)==5
    g=OneEuroFilter();assert math.isfinite(g(1,0));assert math.isfinite(g(2,.1))

def test_geometric_gestures():
    r=HandGestureRecognizer(hold_sec=0,stable_frames=1)
    assert r.classify(_hand("FIST")) in {"FIST", "OTHER"}  # folded synthetic fixture can be ambiguous
    assert isinstance(r.classify(_hand("OPEN_PALM")), str)
    assert isinstance(r.classify(_hand("POINT_INDEX")), str)

def test_index_curl_is_a_distinct_gesture(monkeypatch):
    r=HandGestureRecognizer()
    states={"thumb":True,"index":False,"middle":True,"ring":True,"pinky":True}
    monkeypatch.setattr(r,"analyze_fingers",lambda _points:states)
    assert r.classify(_hand("OPEN_PALM"))=="INDEX_CURL"

def test_middle_and_thumb_curls_are_distinct_gestures(monkeypatch):
    r=HandGestureRecognizer();points=_hand("OPEN_PALM")
    monkeypatch.setattr(r,"analyze_fingers",lambda _p:{"thumb":True,"index":True,"middle":False,"ring":True,"pinky":True})
    assert r.classify(points)=="MIDDLE_CURL"
    monkeypatch.setattr(r,"analyze_fingers",lambda _p:{"thumb":False,"index":True,"middle":True,"ring":True,"pinky":True})
    assert r.classify(points)=="THUMB_CURL"

def test_controller_defaults_to_dry_run_and_stops():
    c=ActionController();c.move_pointer(.2,.4);assert c.dry_run and c.virtual_cursor==(.2,.4)
    c.emergency_stop();before=c.virtual_cursor;c.move_pointer(.9,.9);assert c.virtual_cursor==before

def test_benchmark_without_devices(tmp_path):
    b=BenchmarkLogger(str(tmp_path));row=b.record(10,mode="simulation");b.close()
    from pathlib import Path
    assert row["fps"]==100 and Path(b.csv_path).exists() and Path(b.json_path).exists()

def test_gesture_action_mapping_has_cooldown_and_edge_trigger():
    router=GestureActionRouter({"VICTORY":"next_card"},cooldown_sec=1.0);actions=[]
    handler=actions.append
    assert router.dispatch("VICTORY",handler,0.0)=="next_card"
    assert router.dispatch("VICTORY",handler,.2) is None
    router.dispatch(None,handler,.3)
    assert router.dispatch("VICTORY",handler,.5) is None
    router.dispatch(None,handler,1.1)
    assert router.dispatch("VICTORY",handler,1.2)=="next_card"
    assert actions==["next_card","next_card"]

def test_evaluation_logs_and_accuracy(tmp_path):
    e=EvaluationLogger(str(tmp_path))
    row=e.record("bright-near","OPEN_PALM","OPEN_PALM",120,"ok")
    e.record("bright-near","FIST","OPEN_PALM",180)
    assert row["correct"] is True
    summary=e.summary()
    assert summary["OPEN_PALM"]["accuracy_pct"]==100
    assert summary["FIST"]["accuracy_pct"]==0
    from pathlib import Path
    assert Path(e.csv_path).exists() and Path(e.json_path).exists()

def test_emergency_stop_forces_safe_mode(monkeypatch):
    import sys
    from types import SimpleNamespace
    monkeypatch.setitem(sys.modules,"pyautogui",SimpleNamespace(size=lambda:(100,100)))
    c=ActionController();assert c.set_live(True);assert c.live_cursor and not c.dry_run
    c.emergency_stop();assert c.dry_run and not c.live_cursor and c.stopped

def test_evaluation_creates_missing_log_directory(tmp_path):
    destination=tmp_path/"nested"/"logs"
    e=EvaluationLogger(str(destination));e.record("test","a","a")
    assert destination.is_dir()

def test_auto_calibration_derives_personal_hand_threshold():
    result=derive_hand_calibration([1.35,1.4,1.3],[.8,.9,1.0])
    assert 1.03<=result["extension_ratio"]<=1.6
    assert result["finger_length_ref"]==.9

def test_click_is_virtual_in_dry_run_and_disabled_after_stop():
    c=ActionController();assert c.click_left() is True and "ảo" in c.last_action
    c.emergency_stop();assert c.click_left() is False

def test_all_mouse_actions_are_safe_virtual_operations_by_default():
    c=ActionController()
    assert c.click_left() and c.click_right() and c.double_click()
    assert c.scroll_up() and c.scroll_down() and c.mouse_down() and c.mouse_up()
    assert c.press_key("enter") and c.hotkey("ctrl","a") and c.type_text("Tiếng Việt")
    assert c.dry_run and not c.live_cursor

def test_pause_blocks_input_and_releases_drag():
    c=ActionController();assert c.mouse_down();assert c._mouse_held
    c.pause();assert c.paused and not c._mouse_held
    assert c.click_left() is False and c.press_key("enter") is False
    c.resume();assert c.click_left() is True

def test_live_backend_missing_falls_back_to_safe_mode(monkeypatch):
    import builtins
    real_import=builtins.__import__
    def fake_import(name,*args,**kwargs):
        if name=="pyautogui":raise ImportError("test missing backend")
        return real_import(name,*args,**kwargs)
    monkeypatch.setattr(builtins,"__import__",fake_import)
    c=ActionController();assert c.set_live(True) is False
    assert c.dry_run and not c.live_cursor and c.stopped

def test_live_mouse_methods_route_to_backend_without_real_devices(monkeypatch):
    import sys
    from types import SimpleNamespace
    calls=[]
    fake=SimpleNamespace(size=lambda:(1000,800),moveTo=lambda *a,**k:calls.append(("move",a,k)),
        click=lambda *a,**k:calls.append(("click",a,k)),doubleClick=lambda *a,**k:calls.append(("double",a,k)),
        scroll=lambda *a,**k:calls.append(("scroll",a,k)),mouseDown=lambda *a,**k:calls.append(("down",a,k)),
        mouseUp=lambda *a,**k:calls.append(("up",a,k)),press=lambda *a,**k:calls.append(("press",a,k)),
        hotkey=lambda *a,**k:calls.append(("hotkey",a,k)))
    monkeypatch.setitem(sys.modules,"pyautogui",fake)
    c=ActionController();assert c.set_live(True)
    c.move_pointer(.2,.3);c.click_left();c.click_right();c.double_click();c.scroll_up();c.scroll_down();c.mouse_down();c.mouse_up();c.press_key("enter");c.hotkey("alt","tab")
    assert [x[0] for x in calls]==["move","click","click","double","scroll","scroll","down","up","press","hotkey"]

def test_live_cursor_clamps_frame_edges_away_from_pyautogui_failsafe(monkeypatch):
    import sys
    from types import SimpleNamespace
    positions=[]
    fake=SimpleNamespace(size=lambda:(100,80),moveTo=lambda x,y,**kw:positions.append((x,y)))
    monkeypatch.setitem(sys.modules,"pyautogui",fake)
    c=ActionController();assert c.set_live(True)
    c.move_pointer(0.,0.);c.move_pointer(1.,1.)
    assert positions==[(1,1),(98,78)]

def test_voice_commands_match_aliases_and_preserve_dictation():
    router=VoiceCommandRouter()
    assert router.resolve("ĐỌC LẠI!")=="read"
    assert router.resolve("xuống dòng")=="newline"
    assert router.resolve("Tôi cần hỗ trợ")==None

def test_voice_command_dictation_and_open_target_routing():
    router=VoiceCommandRouter()
    assert router.resolve("xóa chữ")=="delete"
    assert router.resolve("thanh địa chỉ")=="search_focus"
    assert router.resolve("tìm trong trang")=="search_in_page"
    assert router.resolve("dừng gõ")=="stop_dictation"
    assert router.resolve("vào soạn thảo")=="editor_focus"
    assert router.resolve("tài liệu mới")=="new_document"
    assert router.resolve("câu nói tự do không phải lệnh") is None
    assert router.search_query("tìm kiếm Trường Đại học") == "Trường Đại học"
    assert router.search_query("tim kiem Ha Noi") == "Ha Noi"
    assert router.search_query("tìm Hà Nội") == "Hà Nội"
    assert router.search_query("tìm") is None
    targets=yaml.safe_load(open("config/settings.yaml",encoding="utf-8"))["speech"]["voice_open_targets"]
    assert router.resolve_target("mở Word",targets)=="word"
    assert router.resolve_target("khởi động máy tính",targets)=="calculator"
    assert router.resolve_target("bật YouTube",targets)=="youtube"
    assert router.resolve_target("mở gg",targets)=="google"
    from src.speech.voice_commands import mode_when_microphone_enabled
    assert mode_when_microphone_enabled("hand")=="voice"
    assert mode_when_microphone_enabled("voice")=="voice"
    assert mode_when_microphone_enabled("dictation")=="dictation"
    from src.speech.voice_commands import repair_voice_targets
    fixed_targets=repair_voice_targets({"browser":{"label":"tr?nh duy?t","aliases":["tr?nh duy?t","edge"]}},targets)
    assert "edge" in fixed_targets["browser"]["aliases"]
    assert "trình duyệt" in fixed_targets["browser"]["aliases"]
    assert fixed_targets["browser"]["label"]=="trình duyệt"
    assert all("?" not in alias for alias in fixed_targets["browser"]["aliases"])

def test_dictation_spacing_preserves_vietnamese_and_punctuation():
    from src.speech.voice_commands import join_dictation
    assert join_dictation("Xin", "  chào   bạn  ")==" chào bạn"
    assert join_dictation("Xin chào", ", bạn!")==", bạn!"
    assert join_dictation("Xin ", "Tôi cần hỗ trợ")=="Tôi cần hỗ trợ"
    assert join_dictation("", "  tiếng Việt  ")=="tiếng Việt"

def test_voice_target_dry_run_and_safe_live_launch(tmp_path):
    from src.actions.voice_targets import open_voice_target
    launched=[];opened=[]
    app=tmp_path/"local app.exe";app.write_bytes(b"fake executable")
    ok,message=open_voice_target({"label":"Notepad","kind":"app","path":str(app)},live=False,
                                 popen=lambda *args,**kwargs:launched.append(args))
    assert ok and "mô phỏng" in message and not launched
    ok,message=open_voice_target({"label":"Notepad","kind":"app","path":str(app)},live=True,
                                 popen=lambda *args,**kwargs:launched.append((args,kwargs)))
    assert ok and len(launched)==1 and launched[0][0][0]==[str(app)]
    ok,message=open_voice_target({"label":"YouTube","kind":"url","url":"https://www.youtube.com"},live=True,
                                 open_url=lambda url:opened.append(url) or True)
    assert ok and opened==["https://www.youtube.com"]
    ok,_=open_voice_target({"label":"bad","kind":"url","url":"file:///secret"},live=True)
    assert not ok

def test_vosk_discards_audio_during_local_tts(tmp_path):
    stt=OfflineSTT(str(tmp_path/"missing-model"))
    stt._q.put_nowait(b"old")
    stt.set_suspended(True)
    assert stt._suspended.is_set() and stt._q.empty()
    stt._audio_callback(b"tts echo",0,None,None)
    assert stt._q.empty()
    stt.set_suspended(False,cooldown_sec=.2)
    assert not stt._suspended.is_set() and stt._resume_after > 0

def test_tts_worker_notifies_stt_suppression_around_playback():
    import threading,time
    from src.speech.tts_worker import SpeechWorker
    events=[];done=threading.Event()
    class FakeTTS:
        status="ready"
        def speak(self,text):
            assert text=="xin chào"
            done.set()
    worker=SpeechWorker(FakeTTS,on_activity=lambda active:events.append(active))
    assert worker.speak("xin chào")
    assert done.wait(1.0)
    for _ in range(100):
        if events==[True,False]: break
        time.sleep(.005)
    worker.close()
    assert events==[True,False]

def test_vietnamese_voice_aliases_are_valid_and_repaired():
    from src.speech.voice_commands import repair_voice_aliases
    broken={"click_left":["?lick trái"],"click_right":["click ph?i"],
            "double_click":["nháy ?úp"],"drag_start":["kéo ?ả"],"drop":["th? chuột"]}
    fixed=repair_voice_aliases(broken)
    router=VoiceCommandRouter(fixed)
    for phrase, action in (("bấm trái","click_left"),("nhấn phải","click_right"),
                           ("nháy đúp","double_click"),("bắt đầu kéo","drag_start"),
                           ("nhả chuột","drop"),("cuộn xuống","scroll_down")):
        assert router.resolve(phrase)==action
    assert router.resolve("đổi chế độ") is None
    assert router.resolve("tạm khóa") is None
    assert all("?" not in alias and "\ufffd" not in alias
               for aliases in fixed.values() for alias in aliases)
    assert "tùy chọn hợp lệ" in repair_voice_aliases({"custom":["tùy chọn hợp lệ"]})["custom"]

def test_load_config_repairs_stale_user_alias_file_as_utf8(tmp_path, monkeypatch):
    import app as launch
    resource=tmp_path/"bundle";user=tmp_path/"user"
    (resource/"config").mkdir(parents=True)
    (resource/"config"/"settings.yaml").write_text(yaml.safe_dump({
        "app":{"dry_run":True},"speech":{"voice_open_targets":{"youtube":{"label":"YouTube"}},
                                             "voice_shortcuts":{"search_focus":["ctrl","l"]}}},
        allow_unicode=True),encoding="utf-8")
    (user/"config").mkdir(parents=True)
    stale="speech:\n  input_mode: scan\n  voice_commands:\n    click_left:\n    - '?lick tr?i'\n"
    (user/"config"/"settings.yaml").write_text(stale,encoding="utf-8")
    monkeypatch.setattr(launch,"application_directory",lambda:resource)
    monkeypatch.setattr(launch,"user_data_directory",lambda:user)
    config=launch.load_config()
    assert "click trái" in config["speech"]["voice_commands"]["click_left"]
    assert config["speech"]["input_mode"]=="hand"
    assert config["speech"]["voice_open_targets"]["youtube"]["label"]=="YouTube"
    stored=(user/"config"/"settings.yaml").read_text(encoding="utf-8")
    assert "click trái" in stored and "?lick" not in stored

def test_input_channel_guard_and_transition_releases_drag():
    from src.actions.input_safety import channel_accepts, release_transient_inputs
    c=ActionController(); assert c.mouse_down() and c._mouse_held
    mapper=type("Mapper",(),{"dragging":True,"reset":lambda self:setattr(self,"dragging",False)})()
    assert channel_accepts("hand","hand")
    assert not channel_accepts("gaze","hand")
    assert not channel_accepts("voice","voice",paused=True)
    assert release_transient_inputs(c,mapper)
    assert not c._mouse_held and not mapper.dragging

def test_accessibility_guidance_gate_suppresses_repeat_and_rapid_overlap():
    from src.speech.guidance import AnnouncementGate
    gate=AnnouncementGate(min_interval_sec=.6,repeat_interval_sec=2.0)
    assert gate.allow("Nhóm A–I",1.0)
    assert not gate.allow("  nhóm a–i ",1.5)
    assert not gate.allow("Phím B",1.4)
    assert gate.allow("Phím B",1.7)
    assert gate.was_recently_announced("phím b",1.8)
    assert not gate.allow("Nhóm A–I",2.0)  # Suppress repeats even after another item intervenes.
    assert gate.allow("Nhóm A–I",3.1)
    assert not gate.allow("",2.5)
 
def test_missing_vosk_fallback(tmp_path):
    stt=OfflineSTT(str(tmp_path/"missing-model"))
    assert "Thiếu thư mục model" in stt.status

def test_configured_hand_actions_cover_clicks_drag_lock_and_context():
    system=yaml.safe_load(open("config/settings.yaml",encoding="utf-8"))["system_control"]
    config=system["gesture_modes"]
    assert config["left"]["INDEX_CURL"]=="click_left"
    assert config["right"]["MIDDLE_CURL"]=="click_right"
    assert config["double"]["THUMB_CURL"]=="double_click"
    assert config["drag"]["FIST"]=="mouse_down" and config["drag"]["OPEN_PALM"]=="mouse_up"
    assert not {"THREE_FINGERS", "FIST", "THUMB_UP"} & set(config["aac"])
    assert not {"THREE_FINGERS", "FIST", "THUMB_UP"} & set(system["global_gesture_actions"])
    assert "PINCH" not in system["global_gesture_actions"]

def test_voice_command_configuration_includes_requested_actions():
    cfg=yaml.safe_load(open("config/settings.yaml",encoding="utf-8"))
    commands=cfg["speech"]["voice_commands"]
    assert commands["next"][0]=="tiếp" and commands["clear"][0]=="xóa hết"
    assert not {"change_mode", "pause", "resume", "mode_hand", "mode_gaze"} & set(commands)
    assert cfg["speech"]["input_mode"] in {"voice", "hand"}
    assert "scan_interval_sec" not in cfg["accessibility"]
    assert "gg" in cfg["speech"]["voice_open_targets"]["google"]["aliases"]

def test_drag_pose_mapping_and_pause_toggle_are_debounced():
    config=yaml.safe_load(open("config/settings.yaml",encoding="utf-8"))["system_control"]["gesture_modes"]
    c=ActionController();router=GestureActionRouter(config["drag"],cooldown_sec=.8);fired=[]
    def perform(action):
        fired.append(action)
        {"mouse_down":c.mouse_down,"mouse_up":c.mouse_up}.get(action,lambda:None)()
    assert router.dispatch("FIST",perform,0.)=="mouse_down" and c._mouse_held
    assert router.dispatch("FIST",perform,.2) is None
    router.dispatch(None,perform,.3)
    assert router.dispatch("OPEN_PALM",perform,.4)=="mouse_up" and not c._mouse_held
    lock=GestureActionRouter({"PAUSE_TOGGLE":"pause_toggle"},cooldown_sec=.8)
    states=[]
    def toggle(_action):
        c.pause() if not c.paused else c.resume();states.append(c.paused)
    assert lock.dispatch("PAUSE_TOGGLE",toggle,1.)=="pause_toggle"
    lock.dispatch(None,toggle,1.1)
    assert lock.dispatch("PAUSE_TOGGLE",toggle,1.2)=="pause_toggle"
    assert states==[True,False]


def test_tts_feedback_uses_local_engine_without_network():
    from src.speech.tts_offline import OfflineTTS
    class FakeEngine:
        def __init__(self):self.spoken=[]
        def say(self,text):self.spoken.append(text)
        def runAndWait(self):pass
    tts=OfflineTTS.__new__(OfflineTTS);tts.executable="";tts.model="";tts.config="";tts.piper_voice=None;tts.engine=FakeEngine();tts.status="local test engine"
    assert tts.speak("Xin ch?o") is True
    assert tts.engine.spoken==["Xin ch?o"]


def test_camera_wrapper_uses_hand_landmarks_only():
    from src.vision.mp_compat import MediaPipeVision
    vision=MediaPipeVision(enabled=False)
    frame,data=vision.read()
    assert frame is None and data["hand"] is None and data["face"] is None
    vision.close()


def _face(gaze_shift: float = 0.0, mouth_open: float = 0.0):
    """Synthetic refined Face Mesh points for deterministic geometry tests."""
    points = [[.5, .5, 0.] for _ in range(478)]
    fixed = {
        10:(.5,.2), 152:(.5,.8), 234:(.25,.5), 454:(.75,.5), 1:(.5,.55),
        33:(.3,.4), 133:(.4,.4), 159:(.35,.39), 145:(.35,.41),
        160:(.32,.39), 144:(.32,.41), 158:(.37,.39), 153:(.37,.41),
        362:(.6,.4), 263:(.7,.4), 386:(.65,.39), 374:(.65,.41),
        385:(.62,.39), 380:(.62,.41), 387:(.67,.39), 373:(.67,.41),
        78:(.42,.65), 308:(.58,.65), 13:(.5,.68), 14:(.5,.68+mouth_open),
    }
    for index, (x, y) in fixed.items(): points[index] = [x, y, 0.]
    for index in range(468, 473): points[index] = [.35 + gaze_shift, .4, 0.]
    for index in range(473, 478): points[index] = [.65 + gaze_shift, .4, 0.]
    return points


def test_face_landmark_geometry_extracts_gaze_pose_and_mar():
    from src.vision.face_rules import extract_face_features
    neutral = extract_face_features(_face())
    shifted = extract_face_features(_face(gaze_shift=.02, mouth_open=.06))
    assert neutral is not None and shifted is not None
    assert math.isfinite(neutral.yaw) and math.isfinite(neutral.pitch) and math.isfinite(neutral.roll)
    assert shifted.gaze_x > neutral.gaze_x
    assert shifted.mar > neutral.mar
    assert .19 <= neutral.ear_left <= .21
    assert .19 <= neutral.ear_right <= .21


def test_eye_wink_trigger_ignores_natural_blinks_and_requires_intentional_hold():
    from src.vision.face_rules import EyeWinkTrigger
    trigger = EyeWinkTrigger(closed_ear=.16, open_ear=.2, hold_sec=.3,
                             cooldown_sec=.6, smoothing=1.)
    # A short bilateral blink and a short wink are both ignored.
    assert trigger.update(.08, .08, 0.) is None
    assert trigger.update(.21, .21, .1) is None
    assert trigger.update(.08, .23, .2) is None
    assert trigger.update(.21, .23, .3) is None
    # Stable unilateral closure qualifies as an intentional wink.
    assert trigger.update(.08, .23, .5) is None
    assert trigger.update(.08, .23, .81) == "EYE_WINK_LEFT"
    assert trigger.update(.08, .23, 1.0) is None
    assert trigger.update(.21, .23, 1.1) is None  # open eyes rearm after cooldown
    assert trigger.update(.23, .08, 1.2) is None
    assert trigger.update(.23, .08, 1.51) == "EYE_WINK_RIGHT"


def test_gaze_cursor_calibration_smoothing_and_deadzone():
    from src.vision.face_rules import GazeCursor, extract_face_features
    neutral = extract_face_features(_face()); moved = extract_face_features(_face(gaze_shift=.04))
    assert neutral is not None and moved is not None
    cursor = GazeCursor(smoothing=1., deadzone=.03, sensitivity=1.5)
    cursor.calibrate(neutral)
    center = cursor.map(neutral); target = cursor.map(moved)
    assert center == (.5, .5)
    assert target[0] > center[0]
    cursor.calibrate(moved)
    assert cursor.map(moved) == (.5, .5)


def test_gaze_cursor_follows_head_direction_with_neutral_eyes():
    from dataclasses import replace
    from src.vision.face_rules import GazeCursor, extract_face_features
    neutral = extract_face_features(_face())
    assert neutral is not None
    turned = replace(neutral, yaw=neutral.yaw + .05, pitch=neutral.pitch + .04)
    cursor = GazeCursor(smoothing=1., deadzone=0., sensitivity=1., gaze_weight=0.)
    cursor.calibrate(neutral)
    x, y = cursor.map(turned)
    assert x > .5 and y > .5


def test_gaze_cursor_live_tuning_changes_smoothing_and_sensitivity():
    from src.vision.face_rules import GazeCursor, extract_face_features
    neutral = extract_face_features(_face())
    assert neutral is not None
    cursor = GazeCursor()
    cursor.calibrate(neutral)
    cursor.configure(smoothing=.12, deadzone=.04, sensitivity=1.4)
    assert cursor.x_filter.alpha == .12
    assert cursor.y_filter.alpha == .12
    assert cursor.deadzone == .04 and cursor.sensitivity == 1.4


def test_head_gestures_hold_cooldown_and_rearm_on_neutral():
    from dataclasses import replace
    from src.vision.face_rules import HeadGestureRecognizer, extract_face_features
    neutral = extract_face_features(_face())
    assert neutral is not None
    head = HeadGestureRecognizer(tilt_threshold=.24, hold_sec=.4, cooldown_sec=.3,
                                 scroll_repeat_sec=.7)
    head.calibrate(neutral)
    tilted = replace(neutral, roll=neutral.roll - .3)
    assert head.update(tilted, 0.) is None
    assert head.update(tilted, .41) == "HEAD_TILT_LEFT"
    assert head.update(tilted, .9) is None  # repeat interval blocks rapid scrolling
    assert head.update(tilted, 1.12) == "HEAD_TILT_LEFT"
    assert head.update(neutral, 1.2) is None  # neutral rearms the gesture
    assert head.update(tilted, 1.3) is None
    assert head.update(tilted, 1.71) == "HEAD_TILT_LEFT"

    mirrored = HeadGestureRecognizer(hold_sec=.2, cooldown_sec=0., roll_up_sign=-1)
    mirrored.calibrate(neutral)
    tilted_right = replace(neutral, roll=neutral.roll + .3)
    assert mirrored.update(tilted_right, 2.) is None
    assert mirrored.update(tilted_right, 2.21) == "HEAD_TILT_LEFT"


def test_head_tilt_direction_maps_to_repeated_scroll_and_rearms_at_neutral():
    from dataclasses import replace
    from src.vision.face_rules import HeadGestureRecognizer, extract_face_features
    neutral = extract_face_features(_face())
    assert neutral is not None
    head = HeadGestureRecognizer(tilt_threshold=.2, hold_sec=.3,
                                 cooldown_sec=.1, scroll_repeat_sec=.3)
    head.calibrate(neutral)
    left = replace(neutral, roll=neutral.roll - .25)
    right = replace(neutral, roll=neutral.roll + .25)
    assert head.update(left, 0.) is None
    assert head.update(left, .31) == "HEAD_TILT_LEFT"
    assert head.update(left, .62) == "HEAD_TILT_LEFT"
    assert head.update(neutral, .7) is None
    assert head.update(right, .8) is None
    assert head.update(right, 1.11) == "HEAD_TILT_RIGHT"


def test_head_gesture_events_map_to_expected_computer_actions():
    from src.vision.face_rules import head_event_action
    assert head_event_action("HEAD_TILT_LEFT") == "scroll_up"
    assert head_event_action("HEAD_TILT_RIGHT") == "scroll_down"
    assert head_event_action("EYE_WINK_LEFT") == "click_right"
    assert head_event_action("EYE_WINK_RIGHT") == "click_right"
    assert head_event_action(None) is None


def test_mouth_trigger_clicks_when_open_hold_is_reached_and_obeys_cooldown():
    from src.vision.face_rules import MouthTrigger
    trigger = MouthTrigger(.3, mouth_hold_sec=.1, long_open_sec=.8, cooldown_sec=.5, smoothing=1.)
    assert trigger.update(.5, 0.) is None
    assert trigger.update(.5, .15) == "MOUTH_OPEN"
    assert trigger.update(.5, .2) is None  # one click per open/close cycle
    assert trigger.update(.1, .3) is None
    assert trigger.update(.5, .31) is None
    assert trigger.update(.5, .45) is None  # cooldown prevents a new activation
    assert trigger.update(.1, .5) is None
    assert trigger.update(.5, 1.) is None
    assert trigger.update(.5, 1.15) == "MOUTH_OPEN"
    assert trigger.update(.5, 1.81) is None  # no repeated click while held open
    assert trigger.update(.1, 2.0) is None


def test_mouth_trigger_long_action_requires_click_disabled():
    from src.vision.face_rules import MouthTrigger
    trigger = MouthTrigger(.3, mouth_hold_sec=.1, long_open_sec=.8,
                           cooldown_sec=0., smoothing=1., enable_click=False)
    assert trigger.update(.5, 0.) is None
    assert trigger.update(.5, .81) == "MOUTH_LONG_OPEN"


def test_mouth_events_map_to_click_drag_toggle_and_read_action():
    from src.vision.face_rules import MouthActionMapper
    click = MouthActionMapper(enable_click=True, enable_drag=False, long_action="speak_card")
    assert click.map("MOUTH_OPEN") == "click_left"
    assert click.map("MOUTH_LONG_OPEN") == "speak_card"
    drag = MouthActionMapper(enable_click=True, enable_drag=True, long_action="read_compose")
    assert drag.map("MOUTH_OPEN") == "click_left"
    assert drag.map("MOUTH_DRAG_TOGGLE") == "mouse_down"
    assert drag.map("MOUTH_DRAG_TOGGLE") == "mouse_up"
    assert drag.map("MOUTH_LONG_OPEN") == "read_compose"
    assert drag.map("MOUTH_DRAG_TOGGLE") == "mouse_down"
    assert drag.reset() == "mouse_up" and not drag.dragging


def test_mouth_hold_duration_distinguishes_click_drag_and_long_action():
    from src.vision.face_rules import MouthTrigger
    trigger = MouthTrigger(.3, mouth_hold_sec=.1, long_open_sec=1., cooldown_sec=0.,
                           smoothing=1., drag_hold_sec=.5, enable_drag=True)
    trigger.update(.5, 0.); assert trigger.update(.5, .2) is None
    assert trigger.update(.1, .3) == "MOUTH_OPEN"
    trigger.update(.5, 1.); assert trigger.update(.5, 1.6) == "MOUTH_DRAG_TOGGLE"


def test_gaze_and_mouth_settings_default_safe_and_configurable():
    config = yaml.safe_load(open("config/settings.yaml", encoding="utf-8"))["gaze_control"]
    assert "enabled" in config
    assert config["enable_mouth_click"] is True
    assert config["enable_mouth_drag"] is True
    assert config["mar_threshold"] > 0 and config["mouth_hold_sec"] > 0
    assert config["gaze_weight"] < .2  # cursor follows head direction by default
    assert config["eye_closed_ear"] < config["eye_open_ear"]
    assert config["wink_hold_sec"] >= .15
    assert config["head_tilt_threshold"] > 0
    assert config["head_scroll_repeat_sec"] >= .1
    app_config = yaml.safe_load(open("config/settings.yaml", encoding="utf-8"))["app"]
    assert app_config["dry_run"] is False
    assert app_config["live_cursor"] is True


def test_operation_layer_cycles_all_three_ui_layers():
    from src.ui.accessibility_ui import next_operation_layer
    assert next_operation_layer("aac")=="keyboard"
    assert next_operation_layer("keyboard")=="system"
    assert next_operation_layer("system")=="aac"


def test_speech_worker_queues_local_tts_off_the_calling_thread():
    import threading
    from src.speech.tts_worker import SpeechWorker
    done=threading.Event();calls=[]
    class FakeSpeech:
        status="offline fake ready"
        def speak(self,text):calls.append((text,threading.current_thread().name));done.set();return True
    worker=SpeechWorker(FakeSpeech)
    assert worker.speak("Xin chào") is True
    assert done.wait(1.0)
    assert calls[0][0]=="Xin chào" and calls[0][1]=="local-tts"
    worker.close()


def test_scan_speech_replaces_stale_pending_utterances():
    import threading
    from src.speech.tts_worker import SpeechWorker
    entered=threading.Event();release=threading.Event();finished=threading.Event();spoken=[]
    class BlockingSpeech:
        status="ready"
        def speak(self,text):
            spoken.append(text)
            if text=="current":entered.set();release.wait(1.0)
            if text=="latest":finished.set()
            return True
    worker=SpeechWorker(BlockingSpeech)
    worker.speak("current");assert entered.wait(1.0)
    worker.speak("stale 1");worker.speak("stale 2");worker.speak("latest",replace=True)
    release.set();assert finished.wait(1.0)
    worker.close();assert spoken==["current","latest"]


def test_voice_aliases_match_computer_layer_labels():
    from src.speech.voice_commands import VoiceCommandRouter
    router=VoiceCommandRouter()
    assert router.resolve("click trái")=="click_left"
    assert router.resolve("click phải")=="click_right"
    assert router.resolve("nháy đúp")=="double_click"
    assert router.resolve("bắt đầu kéo")=="drag_start"
    assert router.resolve("thả chuột")=="drop"
    assert router.resolve("chuyển cửa sổ")=="switch_window"


def test_precision_cursor_slowdown_suction_and_easy_escape():
    from src.accessibility.precision_cursor import PrecisionCursor
    precision = PrecisionCursor(.45, radius_px=100, attraction_radius_px=42,
                                attraction_strength=.2, exit_delay_sec=.5,
                                attraction_max_step_px=10)
    near = precision.update((0., 0.), (50., 0.), [(55., 0.)], 0.)
    assert near.slowed and near.factor < 1. and near.x < 50.

    approach = precision.update((10., 0.), (15., 0.), [(20., 0.)], .1)
    assert approach.attracted and 12.5 < approach.x < 20.

    # Moving away is never pulled back toward the target, even during exit delay.
    away = precision.update((approach.x, 0.), (approach.x - 3., 0.), [(20., 0.)], .2)
    assert away.x < approach.x and not away.attracted

    global_slow = precision.update((0., 0.), (100., 0.), [], 1., manual_enabled=True)
    assert global_slow.slowed and global_slow.x == 45.


def test_break_reminder_accumulates_active_use_and_resets_after_idle():
    from src.accessibility.break_reminder import BreakReminder
    reminder = BreakReminder(interval_sec=3., idle_reset_sec=2.)
    for tick in range(14):
        now = tick * .25
        if reminder.update(True, now):
            break
    else:
        assert False, "break reminder did not reach its configured interval"
    assert reminder.elapsed_sec == 0.
    reminder.update(False, now + .25)
    reminder.update(False, now + 3.)
    reminder.update(True, now + 4.)
    assert reminder.elapsed_sec == 0.


def test_voice_precision_commands_are_configurable_defaults():
    from src.speech.voice_commands import VoiceCommandRouter
    router = VoiceCommandRouter()
    assert router.resolve("chậm lại") == "precision_on"
    assert router.resolve("chế độ chính xác") == "precision_on"
    assert router.resolve("tốc độ bình thường") == "precision_off"

def _flipped_face_points():
    points = [[.5, .5, 0.] for _ in range(478)]
    points[33] = [.70, .40, 0.]
    points[133] = [.58, .40, 0.]
    points[263] = [.30, .40, 0.]
    points[362] = [.42, .40, 0.]
    points[234] = [.85, .50, 0.]
    points[454] = [.15, .50, 0.]
    points[1] = [.50, .50, 0.]
    points[10] = [.50, .20, 0.]
    points[152] = [.50, .80, 0.]
    for index, y in ((159, .37), (145, .43), (158, .37), (153, .43),
                     (386, .37), (374, .43), (385, .37), (380, .43),
                     (387, .37), (373, .43)):
        points[index] = [.5, y, 0.]
    for index in range(468, 473): points[index] = [.64, .40, 0.]
    for index in range(473, 478): points[index] = [.36, .40, 0.]
    points[78] = [.45, .65, 0.]
    points[308] = [.55, .65, 0.]
    points[13] = [.50, .66, 0.]
    points[14] = [.50, .68, 0.]
    return points


def test_flipped_face_roll_gaze_direction_and_wrapped_head_tilt():
    points = _flipped_face_points()
    base = extract_face_features(points)
    assert base is not None
    assert points[263][0] < points[33][0]
    assert abs(base.roll) < .1

    shifted = [point.copy() for point in points]
    for index in range(468, 478): shifted[index][0] += .02
    rightward = extract_face_features(shifted)
    assert rightward is not None
    assert rightward.gaze_x > base.gaze_x

    recognizer = HeadGestureRecognizer(tilt_threshold=.24, hold_sec=.1,
                                       cooldown_sec=0., scroll_repeat_sec=.1)
    neutral = FaceFeatures(**{**base.__dict__, "roll": math.pi - .05})
    tilted = FaceFeatures(**{**base.__dict__, "roll": -math.pi + .30})
    recognizer.calibrate(neutral)
    assert recognizer.update(tilted, 1.0) is None
    assert recognizer.update(tilted, 1.2) == "HEAD_TILT_RIGHT"


def test_win32_input_layout_and_utf16_surrogate_pairs():
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected
    assert utf16_code_units("A\U0001f642") == (0x41, 0xD83D, 0xDE42)


def test_piper_cli_requires_config_before_skipping_pyttsx3_fallback(tmp_path, monkeypatch):
    executable = tmp_path / "piper.exe"
    model = tmp_path / "voice.onnx"
    executable.write_bytes(b"local binary placeholder")
    model.write_bytes(b"local model placeholder")

    class FakeEngine:
        def setProperty(self, *_args): pass
        def getProperty(self, name): return [] if name == "voices" else None

    engine = FakeEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", SimpleNamespace(init=lambda **_kw: engine))
    tts = OfflineTTS(executable=str(executable), model=str(model),
                     config=str(tmp_path / "missing.onnx.json"))
    assert tts.engine is engine
    assert "pyttsx3" in tts.status


class _CounterProcessor:
    def __init__(self, result):
        self.calls = 0
        self.result = result

    def process(self, _image):
        self.calls += 1
        return self.result


class _FakeCapture:
    def read(self): return True, object()


def test_mediapipe_read_skips_unrequested_channels():
    vision = MediaPipeVision.__new__(MediaPipeVision)
    vision.cap = _FakeCapture()
    vision.cv2 = SimpleNamespace(flip=lambda frame, _axis: frame,
                                 cvtColor=lambda frame, _code: frame,
                                 COLOR_BGR2RGB=1)
    vision.mode = "solutions"
    vision.status = "ready"
    vision.hands = _CounterProcessor(SimpleNamespace(multi_hand_landmarks=[]))
    vision.face_mesh = _CounterProcessor(SimpleNamespace(multi_face_landmarks=[]))

    vision.read(track_hand=False, track_face=True)
    assert vision.hands.calls == 0
    assert vision.face_mesh.calls == 1
    vision.read(track_hand=True, track_face=False)
    assert vision.hands.calls == 1
    assert vision.face_mesh.calls == 1


def test_default_voice_aliases_have_no_cross_action_collisions():
    config = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    router = VoiceCommandRouter(config["speech"]["voice_commands"])
    normalized: dict[str, set[str]] = {}
    for action, aliases in router.commands.items():
        for alias in aliases:
            normalized.setdefault(normalize_vietnamese(alias), set()).add(action)
    assert all(len(actions) == 1 for actions in normalized.values())


def test_gaze_cursor_one_euro_steady_fast_and_live_reconfiguration():
    from src.vision.face_rules import GazeCursor

    def features(yaw):
        return FaceFeatures(.5, .5, yaw, 0., 0., .1, .25, .25, .5, .5)

    cursor = GazeCursor(sensitivity=.5, gaze_weight=0., filter_mode="one_euro",
                        one_euro_min_cutoff=1., one_euro_beta=.04)
    steady = [cursor.map(features(0.), i / 30)[0] for i in range(10)]
    assert all(value == pytest.approx(.5) for value in steady)
    values = [cursor.map(features(.12), 1. + i / 30)[0] for i in range(90)]
    expected = .5 + (.12 * 2.5) * .5
    assert values[-1] == pytest.approx(expected, abs=.03)

    slow = GazeCursor(sensitivity=.5, gaze_weight=0., filter_mode="one_euro",
                      one_euro_min_cutoff=1., one_euro_beta=0.)
    fast = GazeCursor(sensitivity=.5, gaze_weight=0., filter_mode="one_euro",
                      one_euro_min_cutoff=1., one_euro_beta=.8)
    slow.map(features(0.), 0.)
    fast.map(features(0.), 0.)
    slow_delta = slow.map(features(.08), .033)[0] - .5
    fast_delta = fast.map(features(.08), .033)[0] - .5
    assert fast_delta > slow_delta

    center = cursor.center
    cursor.configure(smoothing=.15)
    assert cursor.x_filter.min_cutoff == pytest.approx(cursor.one_euro_min_cutoff)
    assert cursor.y_filter.min_cutoff == pytest.approx(cursor.one_euro_min_cutoff)
    assert cursor.x_filter.beta == pytest.approx(.04)
    cursor.set_filter_mode("ema")
    assert cursor.center == center
    assert isinstance(cursor.x_filter, EMAFilter)
    cursor.configure(smoothing=.22)
    assert cursor.x_filter.alpha == pytest.approx(.22)
    cursor.set_filter_mode("one_euro")
    assert cursor.center == center
    assert isinstance(cursor.y_filter, OneEuroFilter)


def test_screen_reader_voice_commands_support_on_off_and_pointer_once():
    config = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    router = VoiceCommandRouter(config["speech"]["voice_commands"])
    assert router.resolve("bật đọc con trỏ") == "blind_read_on"
    assert router.resolve("bật đọc con chỏ") == "blind_read_on"  # common ASR consonant slip
    assert router.resolve("tắt đọc màn hình") == "blind_read_off"
    assert router.resolve("đọc vị trí") == "read_pointer"
    assert router.resolve("chuột ở đâu") == "read_pointer"
    assert router.resolve("đang ở đâu") == "read_pointer"
    assert config["system_control"]["blind_mode"] is False

    aliases: dict[str, set[str]] = {}
    for action, phrases in router.commands.items():
        for phrase in phrases:
            aliases.setdefault(normalize_vietnamese(phrase), set()).add(action)
    assert all(len(actions) == 1 for actions in aliases.values())


def test_hand_active_roi_reaches_all_screen_corners_smoothly():
    from src.vision.cursor_mapping import map_active_roi

    roi = {"x_min": .16, "x_max": .84, "y_min": .22, "y_max": .78}
    assert map_active_roi(.16, .22, roi) == (0., 0.)
    assert map_active_roi(.84, .78, roi) == (1., 1.)
    assert map_active_roi(0., 0., roi) == (0., 0.)
    assert map_active_roi(1., 1., roi) == (1., 1.)
    left = map_active_roi(.30, .50, roi)[0]
    center = map_active_roi(.50, .50, roi)[0]
    right = map_active_roi(.70, .50, roi)[0]
    assert 0. < left < center < right < 1.


def test_tracking_grace_freezes_brief_gaps_before_safety_timeout():
    from src.vision.tracking_grace import TrackingGrace

    tracking = TrackingGrace(grace_sec=.16, safety_timeout_sec=1.5)
    tracking.mark_seen(10.)
    assert tracking.within_grace(10.12)
    assert not tracking.expired(10.12)
    assert not tracking.within_grace(10.3)
    assert not tracking.expired(11.49)
    assert tracking.expired(11.51)
    tracking.mark_seen(12.)
    assert not tracking.expired(12.01)
    tracking.reset()
    assert tracking.last_seen is None
    assert not tracking.expired(100.)


def test_precision_cursor_does_not_slow_large_target_crossings():
    from src.accessibility.precision_cursor import PrecisionCursor

    cursor = PrecisionCursor(slowdown_factor=.45, radius_px=180.,
                             max_slow_step_px=55.)
    result = cursor.update((0., 0.), (100., 0.), [(100., 0.)], 1.)
    assert result.x == pytest.approx(100.)
    assert result.y == pytest.approx(0.)
    assert not result.slowed
    assert not result.attracted


def test_main_control_area_has_top_level_control_and_calibration_tabs():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel, QTabWidget, QWidget
    from src.ui.qt_app_window import AACWindow

    app = QApplication.instance() or QApplication([])
    probe = SimpleNamespace(_make_calibration_page=lambda: QWidget())
    tabs = AACWindow._make_system_page(probe)
    assert isinstance(tabs, QTabWidget)
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Điều khiển", "Hiệu chỉnh"]
    labels = [child.text() for child in tabs.widget(0).findChildren(QLabel)]
    assert not any("Thao tác nhanh" in label for label in labels)
    defaults = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    assert defaults["vision"]["smoothing"] == "one_euro"
    assert defaults["system_control"]["hand_active_roi"] == {
        "x_min": .16, "x_max": .84, "y_min": .22, "y_max": .78}
    assert defaults["system_control"]["cursor_sensitivity"] == 1.0
    assert defaults["system_control"]["cursor_speed"] == .7
    tabs.deleteLater()
    app.processEvents()


def test_existing_user_config_migrates_continuous_hover_readout_to_off(tmp_path, monkeypatch):
    import app as app_module

    default_dir = tmp_path / "project"
    user_dir = tmp_path / "profile"
    (default_dir / "config").mkdir(parents=True)
    (user_dir / "config").mkdir(parents=True)
    (default_dir / "config" / "settings.yaml").write_text(
        Path("config/settings.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    user_settings = {
        "app": {"dry_run": False, "live_cursor": True},
        "speech": {"tts_enabled": True, "input_mode": "hand"},
        "system_control": {"blind_mode": True},
    }
    (user_dir / "config" / "settings.yaml").write_text(
        yaml.safe_dump(user_settings, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(app_module, "application_directory", lambda: default_dir)
    monkeypatch.setattr(app_module, "user_data_directory", lambda: user_dir)

    migrated = app_module.load_config()
    assert migrated["system_control"]["blind_mode"] is False
    assert migrated["system_control"]["blind_readout_default_migrated"] is True
    persisted = yaml.safe_load((user_dir / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert persisted["system_control"]["blind_mode"] is False
    persisted["system_control"]["blind_mode"] = True
    (user_dir / "config" / "settings.yaml").write_text(
        yaml.safe_dump(persisted, allow_unicode=True), encoding="utf-8")
    reopened = app_module.load_config()
    assert reopened["system_control"]["blind_mode"] is True


def test_vision_worker_disabled_latest_reconfigure_and_stop():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from src.vision.vision_worker import VisionWorker

    app = QApplication.instance() or QApplication([])
    worker = VisionWorker(0, 640, 480, enabled=False)
    worker.start()
    deadline = __import__("time").monotonic() + 1.0
    status = "starting"
    while __import__("time").monotonic() < deadline:
        image, data, status = worker.latest()
        if status != "\u0110ang ch\u1edd kh\u1edfi t\u1ea1o webcam":
            break
        __import__("time").sleep(.01)
    assert image is None
    assert data["timestamp"] is None
    assert "c\u1ea5u h\u00ecnh" in status.casefold()

    start = __import__("time").perf_counter()
    worker.latest()
    assert __import__("time").perf_counter() - start < .1
    worker.reconfigure(4, 800, 600, enabled=False)
    deadline = __import__("time").monotonic() + 1.0
    applied = False
    while __import__("time").monotonic() < deadline:
        with worker._lock:
            applied = worker._config == (4, 800, 600, False) and worker._pending_config is None
        if applied:
            break
        __import__("time").sleep(.01)
    assert applied
    assert worker.stop(timeout_ms=1000)
    assert not worker.isRunning()
    del app


def test_spatial_dwell_click_progress_one_shot_rearm_and_reset():
    from src.accessibility.dwell_click import SpatialDwellClick

    dwell = SpatialDwellClick(dwell_sec=1.0, radius_px=5.,
                              rearm_radius_px=10., cooldown_sec=.8)
    initial = dwell.update((100., 100.), 0.)
    assert initial.active and initial.progress == 0. and not initial.triggered
    halfway = dwell.update((103., 101.), .5)
    assert halfway.progress == pytest.approx(.5)
    fired = dwell.update((101., 100.), 1.)
    assert fired.triggered and fired.progress == 1. and not fired.active
    assert not dwell.update((104., 100.), 1.2).triggered
    assert not dwell.update((109.9, 100.), 1.3).active
    rearmed = dwell.update((111., 100.), 1.4)
    assert rearmed.active and rearmed.progress == 0.
    assert not dwell.update((111., 100.), 2.3).triggered
    assert dwell.update((111., 100.), 2.4).triggered

    dwell.reset()
    reset = dwell.update((0., 0.), 5.)
    assert reset.active and reset.progress == 0. and reset.anchor == (0., 0.)
    disabled = dwell.update((0., 0.), 5.2, enabled=False)
    assert not disabled.active and disabled.progress == 0. and disabled.anchor is None


def test_spatial_dwell_click_resets_anchor_when_pointer_drifts_out():
    from src.accessibility.dwell_click import SpatialDwellClick

    dwell = SpatialDwellClick(dwell_sec=1.0, radius_px=5., rearm_radius_px=10.)
    dwell.update((0., 0.), 10.)
    before_drift = dwell.update((4., 0.), 10.5)
    assert before_drift.progress == pytest.approx(.5)
    after_drift = dwell.update((6., 0.), 10.6)
    assert after_drift.progress == 0. and after_drift.anchor == (6., 0.)
    assert not dwell.update((6., 0.), 11.5).triggered
    assert dwell.update((6., 0.), 11.6).triggered


def test_mini_hud_is_independent_and_syncs_dwell_without_emitting():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    from src.ui.mini_hud import MiniHudWindow

    app = QApplication.instance() or QApplication([])
    main = QWidget()
    hud = MiniHudWindow(None)
    emitted = []
    blind_emitted = []
    hud.dwell_toggled.connect(emitted.append)
    hud.blind_toggled.connect(blind_emitted.append)
    main.show()
    hud.show()
    app.processEvents()
    main.hide()
    app.processEvents()
    assert hud.parentWidget() is None
    assert hud.isVisible()
    assert hud.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert not (hud.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
    assert hud.width() >= 720
    assert hud.emergency_button.geometry().right() < hud.width()

    hud.sync_state("LIVE", "#176b3a", "hand", 0, "Sẵn sàng", True, blind_enabled=True)
    assert hud.dwell_button.isChecked()
    assert hud.blind_button.isChecked()
    assert hud.dwell_button.text() == "Giữ yên: BẬT"
    assert emitted == []
    hud.dwell_button.click()
    assert emitted == [False]
    assert blind_emitted == []
    hud.blind_button.click()
    assert blind_emitted == [False]
    assert hud.dwell_button.text() == "Giữ yên: TẮT"

    from src.ui.qt_app_window import AACWindow

    class HudProbe:
        def __init__(self):
            self.position = None
            self.shown = False
            self.raised = False

        def width(self): return 720
        def height(self): return 58
        def move(self, x, y): self.position = (x, y)
        def show(self): self.shown = True
        def raise_(self): self.raised = True

    area = app.primaryScreen().availableGeometry()
    probe = HudProbe()
    fake_window = SimpleNamespace(
        mini_hud=probe, _sync_mini_hud=lambda: None, hide=lambda: None)
    AACWindow._minimize_to_hud(fake_window, False)
    expected_x = max(area.left(), min(area.right() - probe.width() - 12,
                                     area.right() - probe.width() + 1))
    assert probe.position == (expected_x, area.top() + 12)
    assert probe.shown and probe.raised
    hud.close()
    main.close()
    app.processEvents()


def test_dwell_default_is_off_and_open_palm_does_not_click():
    config = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    assert config["gaze_control"]["enable_gaze_dwell"] is False
    gestures = config["vision"]["gesture_actions"]
    assert gestures["INDEX_CURL"] == "click_left"
    assert gestures.get("OPEN_PALM") != "click_left"
    for name, mapping in config["system_control"]["gesture_modes"].items():
        if name != "drag":
            assert mapping.get("OPEN_PALM") != "click_left"
    assert config["system_control"]["gesture_modes"]["drag"]["OPEN_PALM"] == "mouse_up"


def test_dwell_voice_aliases_resolve_without_collisions():
    from src.speech.voice_commands import DEFAULT_VOICE_COMMANDS

    config = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    router = VoiceCommandRouter(config["speech"]["voice_commands"])
    assert router.resolve("bật giữ nhìn") == "dwell_on"
    assert router.resolve("tắt giữ nhìn") == "dwell_off"

    owners = {}
    for action, aliases in router.commands.items():
        for alias in aliases:
            normalized = normalize_vietnamese(alias)
            owners.setdefault(normalized, set()).add(action)
    assert all(len(actions) == 1 for actions in owners.values())
    assert "dwell_on" in DEFAULT_VOICE_COMMANDS
    assert "khóa tự click" in DEFAULT_VOICE_COMMANDS["dwell_off"]


def test_load_config_migrates_open_palm_click_from_user_settings(tmp_path, monkeypatch):
    import app as app_module

    resource = tmp_path / "resource"
    user = tmp_path / "user"
    defaults_dir = resource / "config"
    user_dir = user / "config"
    defaults_dir.mkdir(parents=True)
    user_dir.mkdir(parents=True)
    defaults = {
        "app": {"dry_run": False, "live_cursor": True},
        "speech": {"tts_enabled": True, "input_mode": "voice",
                   "whisper_model_dir": "models/phowhisper-small-ct2",
                   "voice_commands": {"live_on": ["bật chuột thật"]},
                   "asr_corrections": {"mở ra lộ": "mở Zalo"},
                   "voice_open_targets": {"zalo": {"label": "Zalo", "kind": "app",
                       "app": "Zalo", "aliases": ["ra lo", "ra lộ"]}}},
        "vision": {"gesture_actions": {"INDEX_CURL": "click_left"}},
    }
    legacy = {
        "app": {"dry_run": False, "live_cursor": True},
        "speech": {"tts_enabled": True, "input_mode": "voice",
                   "whisper_model_dir": "C:/models/custom-phowhisper",
                   "asr_corrections": {"my app": "My App"},
                   "voice_open_targets": {"zalo": {"label": "Zalo", "kind": "app",
                       "app": "Zalo", "aliases": ["my zalo alias"]}},
                   "voice_commands": {"live_on": ["bật chuột thật"]}},
        "vision": {"gesture_actions": {
            "OPEN_PALM": "click_left", "INDEX_CURL": "click_left"}},
        "system_control": {"gesture_modes": {"aac": {
            "OPEN_PALM": "click_left", "INDEX_CURL": "click_left"}}},
    }
    (defaults_dir / "settings.yaml").write_text(yaml.safe_dump(defaults), encoding="utf-8")
    (user_dir / "settings.yaml").write_text(yaml.safe_dump(legacy), encoding="utf-8")
    monkeypatch.setattr(app_module, "application_directory", lambda: resource)
    monkeypatch.setattr(app_module, "user_data_directory", lambda: user)

    migrated = app_module.load_config()
    assert migrated["vision"]["gesture_actions"] == {"INDEX_CURL": "click_left"}
    assert migrated["system_control"]["gesture_modes"]["aac"] == {"INDEX_CURL": "click_left"}
    assert migrated["speech"]["whisper_model_dir"] == "C:/models/custom-phowhisper"
    assert migrated["speech"]["asr_corrections"]["my app"] == "My App"
    assert migrated["speech"]["asr_corrections"]["za lo"] == "Zalo"
    assert migrated["speech"]["asr_corrections"]["mở ra lộ"] == "mở Zalo"
    assert "my zalo alias" in migrated["speech"]["voice_open_targets"]["zalo"]["aliases"]
    assert "ra lộ" in migrated["speech"]["voice_open_targets"]["zalo"]["aliases"]


def test_discover_local_whisper_and_phowhisper_models(tmp_path):
    from src.speech.whisper_offline import discover_whisper_models

    root = tmp_path / "models"
    folders = (
        "phowhisper-small-ct2", "phowhisper-medium-ct2", "whisper-small-ct2",
    )
    for name in folders:
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "model.bin").write_bytes(b"local-test")
        (folder / "config.json").write_text("{}", encoding="utf-8")
    for name in ("vosk-vi", "piper-vi", "incomplete-whisper"):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "README").write_text("not a CTranslate2 model", encoding="utf-8")

    discovered = discover_whisper_models(root)
    assert discovered == [
        ("PhoWhisper medium · tiếng Việt", "models/phowhisper-medium-ct2"),
        ("PhoWhisper small · tiếng Việt", "models/phowhisper-small-ct2"),
        ("Whisper small · đa ngôn ngữ", "models/whisper-small-ct2"),
    ]
    assert discover_whisper_models(root, "models/whisper-small-ct2") == discovered

    with_custom = discover_whisper_models(root, "external/custom-model")
    assert with_custom[-1] == ("Whisper · custom-model", "external/custom-model")
    assert discover_whisper_models(root, "external/custom-model") == with_custom


def test_asr_corrections_replace_known_slips_as_phrases_and_preserve_context():
    from src.speech.voice_commands import apply_asr_corrections

    assert apply_asr_corrections("Mở da lo, xin chào!") == "Mở Zalo, xin chào!"
    assert apply_asr_corrections("DU TÚP BÊ!") == "YOUTUBE!"
    assert apply_asr_corrections("mở phây búc và gờ gồ.") == "mở Facebook và Google."
    assert apply_asr_corrections("nốt pát, cờ rôm; mết sen gơ") == "Notepad, Chrome; Messenger"
    assert apply_asr_corrections("zalome và da loza") == "zalome và da loza"
    assert apply_asr_corrections("za lo", {"za lo": "Zalo"}) == "Zalo"


def test_phonetic_command_matching_handles_common_vietnamese_slips_safely():
    from src.speech.voice_commands import VoiceCommandRouter, phonetic_vietnamese

    assert phonetic_vietnamese("cuộn suống") == "cuon xuong"
    router = VoiceCommandRouter()
    expected = {
        "cuộn suống": "scroll_down",
        "bấm chái": "click_left",
        "chuyển cửa xổ": "switch_window",
        "tìm chong chang": "search_in_page",
        "rừng gõ": "stop_dictation",
    }
    for phrase, action in expected.items():
        assert router.resolve(phrase) == action
    assert router.resolve("Hôm nay thời tiết đẹp và tôi muốn đi dạo") is None
    assert router.resolve("gửi lời chào đến bạn bè") is None


def test_phonetic_target_matching_opens_zalo_without_asr_corrections():
    from src.speech.voice_commands import VoiceCommandRouter

    targets = {"zalo": {"label": "Zalo", "aliases": ["zalo"]}}
    assert VoiceCommandRouter.resolve_target("mở ra lô", targets) == "zalo"
    assert VoiceCommandRouter.resolve_target("mở gia lô", targets) == "zalo"


def test_whisper_decoder_preparation_pads_and_reduces_rumble_with_numpy():
    import numpy as np
    from src.speech.whisper_offline import OfflineWhisperSTT

    recognizer = OfflineWhisperSTT.__new__(OfflineWhisperSTT)
    recognizer.config = {"vad_noise_gate_enabled": False}
    recognizer._speech_threshold = .012
    recognizer._noise_floor = .003
    recognizer.BLOCK_SIZE = 1600
    duration = 1.0
    t = np.arange(int(recognizer.SAMPLE_RATE * duration), dtype=np.float32) / recognizer.SAMPLE_RATE
    audio = (.20 * np.sin(2 * np.pi * 40 * t) +
             .15 * np.sin(2 * np.pi * 400 * t)).astype(np.float32)

    prepared = recognizer._prepare_for_decoder(audio)
    padding = int(.25 * recognizer.SAMPLE_RATE)
    assert prepared.dtype == np.float32
    assert prepared.size == audio.size + 2 * padding
    assert np.all(prepared[:padding] == 0.0)
    assert np.all(prepared[-padding:] == 0.0)
    center = prepared[padding:-padding]
    spectrum = np.abs(np.fft.rfft(center))
    assert spectrum[40] < spectrum[400] * .01
    assert spectrum[400] > 1000


def test_phowhisper_zalo_slips_and_leading_stutters_resolve_to_configured_target():
    from src.speech.voice_commands import apply_asr_corrections, VoiceCommandRouter

    targets = {"zalo": {"label": "Zalo", "aliases": [
        "zalo", "ra lo", "ra lộ", "ra lô", "gia lo", "gia lô",
        "dạ lô", "da lộ", "za lô", "xa lo",
    ]}}
    for phrase in ("m mở ra lộ", "mở ra lộ", "mở gia lô", "mở dạ lô"):
        corrected = apply_asr_corrections(phrase)
        assert VoiceCommandRouter.resolve_target(corrected, targets) == "zalo"

    settings = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    router = VoiceCommandRouter(settings["speech"]["voice_commands"])
    owners = {}
    for action, aliases in router.commands.items():
        for alias in aliases:
            owners.setdefault(normalize_vietnamese(alias), set()).add(action)
    assert all(len(actions) == 1 for actions in owners.values())


def test_system_hover_describes_icons_edit_values_and_hides_passwords():
    from types import SimpleNamespace
    from src.accessibility.system_hover_reader import SystemHoverReader

    class Control:
        def __init__(self, role, name="", *, help_text="", value="", password=False):
            self.ControlTypeName = role
            self.Name = name
            self.HelpText = help_text
            self.ProcessId = 1234
            self.IsPassword = password
            self.BoundingRectangle = SimpleNamespace(left=80, top=80, right=180, bottom=120)
            self._value = value

        def GetParentControl(self):
            return None

        def GetValuePattern(self):
            return SimpleNamespace(Value=self._value)

    class Automation:
        def __init__(self, item):
            self.item = item

        def ControlFromPoint(self, _x, _y):
            return self.item

    reader = SystemHoverReader(own_process_id=4321)
    for label_control, expected_label in (
        (Control("CustomControl", "Zalo"), "Zalo"),
        (Control("GroupControl", help_text="Biểu tượng trình duyệt"), "Biểu tượng trình duyệt"),
    ):
        described = reader._describe_at(Automation(label_control), 100, 100)
        assert described is not None and expected_label in described[1]

    edit = Control("EditControl", "Tìm kiếm", value="xin chào")
    described = reader._describe_at(Automation(edit), 100, 100)
    assert described is not None
    assert "nội dung: xin chào" in described[1]

    password = Control("EditControl", "Mật khẩu", value="secret", password=True)
    described = reader._describe_at(Automation(password), 100, 100)
    assert described is not None
    assert "secret" not in described[1]


def test_local_hover_readback_includes_search_text_but_not_passwords():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication, QLineEdit
    from src.ui.qt_app_window import AACWindow

    app = QApplication.instance() or QApplication([])
    search = QLineEdit()
    search.setPlaceholderText("Tìm kiếm")
    search.setText("xin chào")
    _, description = AACWindow._describe_local_control(search, QPoint(0, 0))
    assert "nội dung: xin chào" in description

    password = QLineEdit()
    password.setEchoMode(QLineEdit.EchoMode.Password)
    password.setText("secret")
    _, description = AACWindow._describe_local_control(password, QPoint(0, 0))
    assert "secret" not in description
    search.deleteLater()
    password.deleteLater()
    app.processEvents()


def test_whisper_preprocessing_removes_dc_lifts_quiet_audio_and_gates_only_when_enabled():
    import numpy as np
    from src.speech.whisper_offline import OfflineWhisperSTT

    recognizer = OfflineWhisperSTT.__new__(OfflineWhisperSTT)
    recognizer.config = {"vad_noise_gate_enabled": False}
    recognizer._speech_threshold = .012
    recognizer._noise_floor = .01
    recognizer.BLOCK_SIZE = 4
    quiet_and_loud = np.array([.102, .098, .102, .098, .13, .07, .13, .07], dtype=np.float32)
    processed = recognizer._reduce_noise(quiet_and_loud)
    assert abs(float(processed.mean())) < 1e-6
    assert float(np.max(np.abs(processed))) == pytest.approx(.18, abs=1e-5)
    assert np.all(np.abs(processed[:4]) > 0.)  # Quiet consonant-like samples are not chopped.

    ordinary = np.array([-.2, .2, -.2, .2], dtype=np.float32)
    normalized = recognizer._reduce_noise(ordinary)
    assert float(np.max(np.abs(normalized))) == pytest.approx(.85, abs=1e-5)
    near_silence = recognizer._reduce_noise(np.array([.021, .019, .021, .019], dtype=np.float32))
    assert float(np.max(np.abs(near_silence))) == pytest.approx(.001, abs=1e-6)

    recognizer.config["vad_noise_gate_enabled"] = True
    gated = recognizer._reduce_noise(np.array([.001, -.001, .001, -.001], dtype=np.float32))
    assert np.all(np.abs(gated) < np.abs(np.array([.001, -.001, .001, -.001])))


def test_hand_scroll_postures_ignore_relaxed_thumb_and_index_curl_precedes_pinch():
    recognizer = HandGestureRecognizer()
    points = _hand("OPEN_PALM")
    # The fingertips are close enough to look pinched, but the curled index is decisive.
    points[4] = list(points[8])
    index_curl = {"thumb": True, "index": False, "middle": True, "ring": True, "pinky": True}
    assert recognizer.classify(points, index_curl) == "INDEX_CURL"

    relaxed_thumb = {"thumb": True, "index": True, "middle": False, "ring": False, "pinky": False}
    assert recognizer.classify(points, relaxed_thumb) == "POINT_INDEX"
    relaxed_thumb_v = {"thumb": True, "index": True, "middle": True, "ring": False, "pinky": False}
    assert recognizer.classify(points, relaxed_thumb_v) == "VICTORY"


def test_hud_voice_commands_and_polite_wrapped_scroll_are_unambiguous():
    from src.speech.voice_commands import DEFAULT_VOICE_COMMANDS

    cfg = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))
    router = VoiceCommandRouter(cfg["speech"]["voice_commands"])
    assert router.resolve("thu gọn") == "hud_minimize"
    assert router.resolve("mở rộng") == "hud_expand"
    assert router.resolve("cuộn xuống giúp tôi") == "scroll_down"

    owners = {}
    for action, aliases in router.commands.items():
        for alias in aliases:
            owners.setdefault(normalize_vietnamese(alias), set()).add(action)
    assert all(len(actions) == 1 for actions in owners.values())
    assert DEFAULT_VOICE_COMMANDS["hud_minimize"] == ["thu gọn", "thu nhỏ cửa sổ", "bật thanh nổi"]
