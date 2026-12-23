"""离线二维码矩阵生成模块（绝不向在线二维码 API 发送节点密钥）。"""

from __future__ import annotations


class QrCodeError(RuntimeError):
    """二维码生成异常。"""


def build_qr_matrix(payload: str) -> list[list[bool]]:
    text = payload.strip()
    if not text:
        raise QrCodeError("二维码内容不能为空")

    try:
        import segno
    except ImportError as exc:
        raise QrCodeError("缺少离线二维码库 segno，请运行 `pip install -r requirements.txt` 安装。") from exc

    qr = segno.make(text, error="m")
    return [[bool(cell) for cell in row] for row in qr.matrix]
