"""MediaPipe compatibility wrapper with an always-available simulated mode."""
from __future__ import annotations
from typing import Any
import time
from src.vision.face_rules import extract_face_features

class MediaPipeVision:
    """Opens webcam and supports legacy solutions and Tasks API where practical."""
    def __init__(self, camera_index: int = 0, width: int = 640, height: int = 480, enabled: bool = True) -> None:
        self.status = "Đang khởi tạo"; self.cap = None; self.cv2 = None
        self.hands = None; self.face_mesh = None; self.mode = "simulation"
        if not enabled:
            self.status = "Tắt theo cấu hình"; return
        try:
            import cv2
            self.cv2 = cv2
            self.cap = cv2.VideoCapture(camera_index)
            if not self.cap.isOpened():
                self.cap.release(); self.cap = None; self.status = "Không có webcam — chế độ mô phỏng"; return
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width); self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            try:
                import mediapipe as mp
                if hasattr(mp, "solutions"):
                    self.hands = mp.solutions.hands.Hands(max_num_hands=1, min_detection_confidence=.55, min_tracking_confidence=.5)
                    try:
                        self.face_mesh = mp.solutions.face_mesh.FaceMesh(
                            max_num_faces=1, refine_landmarks=True,
                            min_detection_confidence=.55, min_tracking_confidence=.5)
                    except Exception:
                        self.face_mesh = None
                    self.mode = "solutions"
                    face_state = "khuôn mặt và mắt sẵn sàng" if self.face_mesh is not None else "chỉ theo dõi bàn tay"
                    self.status = f"Webcam hoạt động · MediaPipe {getattr(mp, '__version__', 'có sẵn')} · bàn tay, {face_state}"
                else:
                    self.status = "Webcam hoạt động · API Tasks cần model task — mô phỏng landmarks"
            except Exception as exc:
                self.status = f"Webcam hoạt động · MediaPipe thiếu ({exc}) — mô phỏng landmarks"
        except Exception as exc:
            self.status = f"Camera không khả dụng ({exc}) — chế độ mô phỏng"

    def read(self, *, track_hand: bool = True, track_face: bool = True) -> tuple[Any, dict[str, Any]]:
        """Return display frame and normalized hand landmarks if available."""
        if self.cap is None:
            return None, {"simulated": True, "hand": None, "face": None, "face_features": None, "timestamp": time.monotonic()}
        ok, frame = self.cap.read()
        if not ok: return None, {"simulated": True, "hand": None, "face": None, "face_features": None, "timestamp": time.monotonic()}
        frame = self.cv2.flip(frame, 1); data: dict[str, Any] = {"simulated": False, "hand": None, "face": None, "face_features": None, "timestamp": time.monotonic()}
        if self.mode == "solutions":
            rgb = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
            if track_hand and self.hands is not None:
                try:
                    h = self.hands.process(rgb)
                    if h.multi_hand_landmarks: data["hand"] = [(p.x,p.y,p.z) for p in h.multi_hand_landmarks[0].landmark]
                except Exception as exc:
                    self.status = f"Lỗi theo dõi bàn tay: {exc}"
            if track_face and self.face_mesh is not None:
                try:
                    face_result = self.face_mesh.process(rgb)
                    if face_result.multi_face_landmarks:
                        face = [(p.x, p.y, p.z) for p in face_result.multi_face_landmarks[0].landmark]
                        data["face"] = face
                        data["face_features"] = extract_face_features(face)
                except Exception as exc:
                    self.status = f"Không đọc được khuôn mặt: {exc}"
            if data["hand"] or data["face"]: self._draw(frame, data)
        return frame, data

    def _draw(self, frame: Any, data: dict[str, Any]) -> None:
        # Minimal overlay; normalized coordinates are mapped to frame pixels.
        for key, color in (("hand", (50,180,255)),):
            points = data.get(key) or []
            for x,y,_ in points[::max(1,len(points)//80)]:
                self.cv2.circle(frame, (int(x*frame.shape[1]),int(y*frame.shape[0])), 2, color, -1)
        face = data.get("face") or []
        if face:
            for index in (33, 133, 160, 144, 158, 153, 362, 263, 385, 380, 387, 373, 468, 473, 13, 14, 78, 308):
                if index < len(face):
                    x, y, _ = face[index]
                    self.cv2.circle(frame, (int(x * frame.shape[1]), int(y * frame.shape[0])), 3, (80, 235, 180), -1)
            features = data.get("face_features")
            if features is not None:
                self.cv2.putText(frame, f"EAR {features.ear_left:.2f}/{features.ear_right:.2f} MAR {features.mar:.2f}",
                                 (12, 24), self.cv2.FONT_HERSHEY_SIMPLEX, .55, (80, 235, 180), 2)
                self.cv2.putText(frame, f"Y {features.yaw:+.2f} P {features.pitch:+.2f} R {features.roll:+.2f}",
                                 (12, 46), self.cv2.FONT_HERSHEY_SIMPLEX, .55, (80, 235, 180), 2)

    def close(self) -> None:
        for obj in (self.hands, self.face_mesh):
            if obj is not None:
                try: obj.close()
                except Exception: pass
        if self.cap is not None: self.cap.release()
