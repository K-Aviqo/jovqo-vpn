"""100% 本地离线二维码扫描解码器（支持屏幕截屏扫码、图片文件扫码、摄像头扫码）。

安全与审计要点：
- 完全在本地内存解码，绝不向任何云端 OCR / 在线二维码 API 上传屏幕截图或图片。
- 优先调用开源 `cv2.QRCodeDetector`（opencv-python-headless），其次回退至 `pyzbar`。
"""

from __future__ import annotations

from pathlib import Path


class QrScanError(RuntimeError):
    """二维码扫描解码失败或未检测到二维码。"""


def decode_qr_from_image_file(image_path: Path) -> list[str]:
    """从本地 PNG/JPG/BMP 图片文件离线解码所有二维码文本。"""
    if not image_path.is_file():
        raise QrScanError(f"图片文件不存在：{image_path}")

    # 引擎 1：OpenCV QRCodeDetector（纯本地离线）
    try:
        import cv2  # type: ignore[import-not-found]

        img = cv2.imread(str(image_path))
        if img is None:
            raise QrScanError("无法读取图片内容，请确认图片格式正确（PNG/JPG/BMP）")
        detector = cv2.QRCodeDetector()
        ok, decoded_list, _pts, _straight = detector.detectAndDecodeMulti(img)
        if ok and decoded_list:
            results = [t.strip() for t in decoded_list if t and t.strip()]
            if results:
                return results
        single, _pts2, _s2 = detector.detectAndDecode(img)
        if single and single.strip():
            return [single.strip()]
        return []
    except ImportError:
        pass

    # 引擎 2：pyzbar + Pillow 回退
    try:
        from PIL import Image
        from pyzbar.pyzbar import decode as pyzbar_decode  # type: ignore[import-not-found]

        with Image.open(image_path) as im:
            items = pyzbar_decode(im)
            return [i.data.decode("utf-8", errors="replace").strip() for i in items if i.data]
    except ImportError as exc:
        raise QrScanError(
            "扫码是可选组件，当前未安装。请改用剪贴板或手动导入节点（纯离线扫码组件可后续按需添加）。"
        ) from exc


def decode_qr_from_camera(timeout_seconds: float = 12.0, camera_index: int = 0) -> list[str]:
    """调用本地摄像头实时扫描二维码（发现节点链接即自动关闭摄像头，绝不保存或上传画面）。"""
    try:
        import time
        import cv2  # type: ignore[import-not-found]
    except ImportError as exc:
        raise QrScanError(
            "摄像头扫一扫需要安装 `opencv-python-headless`（或 `opencv-python`）。"
        ) from exc

    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise QrScanError("无法打开本地摄像头（请检查摄像头权限或改用「扫描屏幕二维码」/「从图片扫码」）。")

    detector = cv2.QRCodeDetector()
    deadline = time.monotonic() + max(3.0, float(timeout_seconds))
    try:
        while time.monotonic() < deadline:
            ok_frame, frame = cap.read()
            if not ok_frame or frame is None:
                continue
            text, _pts, _s = detector.detectAndDecode(frame)
            if text and text.strip():
                return [text.strip()]
        return []
    finally:
        cap.release()
