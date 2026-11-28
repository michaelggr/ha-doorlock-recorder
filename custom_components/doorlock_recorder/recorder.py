"""大门锁云录像同步引擎.

封装小米云取流/解密/拼接/清理/页面生成的完整逻辑.
所有方法都是同步阻塞的 (网络 + ffmpeg), 由调用方 (coordinator/服务) 丢进线程池执行.
"""

from __future__ import annotations

import glob
import json
import logging
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urljoin

import requests

from .const import (
    AUTH_GLOB, API_EVENTLIST, API_M3U8, EVENT_TYPE_ZH, FFMPEG,
    OUTPUT_DIR, SMARTCAMERA_HOST,
)

_LOGGER = logging.getLogger(__name__)


class RecorderError(Exception):
    """同步过程中的可预期错误."""


class DoorlockRecorder:
    """门锁云录像同步器 (同步阻塞, 由调用方放线程池)."""

    def __init__(self, lock_did: str, lock_model: str, limit: int,
                 retain_days: int, output_dir: str = OUTPUT_DIR) -> None:
        self.lock_did = lock_did
        self.lock_model = lock_model
        self.limit = limit
        self.retain_days = retain_days
        self.out_dir = Path(output_dir)
        self.index_file = self.out_dir / "index.json"

    # ---------- 认证 ----------
    def _find_auth(self) -> dict:
        """从 xiaomi_miot 的 auth-*.json 读凭证 (复用已登录的 token)."""
        files = sorted(glob.glob(AUTH_GLOB))
        if not files:
            raise RecorderError("未找到 xiaomi_miot 凭证, 请先配置并登录小米账号")
        for path in files:
            try:
                cfg = json.loads(Path(path).read_text("utf-8"))
                if cfg.get("service_token") and cfg.get("ssecurity"):
                    return cfg
            except (OSError, ValueError) as err:
                _LOGGER.warning("读取凭证失败 %s: %s", path, err)
        raise RecorderError("凭证文件里没有有效的 service_token/ssecurity")

    def _build_cloud(self, cfg: dict):
        """构造 MiotCloud 实例, 复用 xiaomi_miot 的 RC4 签名能力."""
        from custom_components.xiaomi_miot.core.xiaomi_cloud import MiotCloud

        # MiotCloud 构造函数从 hass.data 取 http_timeout; 给最小假 hass, 不依赖运行实例
        class _FakeHass:
            data = {"xiaomi_miot": {"config": {"http_timeout": 30}}}

        cloud = MiotCloud(
            _FakeHass(), cfg.get("username") or "", cfg.get("password") or "",
            country=cfg.get("server_country") or "cn",
            sid=cfg.get("sid") or "xiaomiio",
        )
        cloud.service_token = cfg["service_token"]
        cloud.ssecurity = cfg["ssecurity"]
        cloud.user_id = str(cfg.get("user_id") or "")
        cloud.client_id = cfg.get("device_id") or cloud.client_id
        cloud.attrs = {}
        return cloud

    # ---------- 小米云 API ----------
    def _api_get(self, cloud, api: str, data: dict) -> dict:
        """调用小米云 API (RC4 加密). 必须用 api_session 带认证 cookie."""
        params = cloud.rc4_params("GET", api, {"data": cloud.json_encode(data)})
        headers = {"MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4", "Accept-Encoding": "identity"}
        session = cloud.api_session()
        rsp = session.get(api, params=params, headers=headers, timeout=30)
        text = rsp.text
        if rsp.status_code == 401 or "invalid" in text:
            raise RecorderError(f"API 认证失败: HTTP {rsp.status_code} {text[:120]}")
        if text and "message" not in text:
            try:
                text = cloud.decrypt_data(cloud.signed_nonce(params["_nonce"]), text)
            except Exception:  # noqa: BLE001 - 部分接口返回明文
                pass
        return json.loads(text) if text else {}

    def _get_eventlist(self, cloud) -> list:
        """拉取门锁事件列表."""
        api = cloud.get_api_by_host(SMARTCAMERA_HOST, API_EVENTLIST)
        now_ms = int(time.time() * 1000) + 999
        rqd = {
            "did": self.lock_did, "model": self.lock_model,
            "doorBell": True, "eventType": "Default", "needMerge": True,
            "sortType": "DESC", "region": str(cloud.default_server).upper(),
            "language": "zh_CN",
            "beginTime": now_ms - 86400 * 7 * 1000, "endTime": now_ms,
            "limit": self.limit,
        }
        rdt = self._api_get(cloud, api, rqd)
        return (rdt.get("data") or {}).get("thirdPartPlayUnits") or []

    def _get_m3u8_url(self, cloud, file_id: str, is_alarm: bool = True) -> str:
        """根据 fileId 拿加密 HLS 播放地址 (签名参数在 URL 里)."""
        pms = {"did": self.lock_did, "model": self.lock_model, "fileId": file_id,
               "isAlarm": bool(is_alarm), "videoCodec": "H265"}
        api = cloud.get_api_by_host(SMARTCAMERA_HOST, API_M3U8)
        pms = cloud.rc4_params("GET", api, {"data": cloud.json_encode(pms)})
        pms["yetAnotherServiceToken"] = cloud.service_token
        return f"{api}?{urlencode(pms)}"

    # ---------- 下载与拼接 ----------
    def _download_and_assemble(self, m3u8_url: str, out_path: Path) -> bool:
        """下载 m3u8 + AES 分片, 解密后 ffmpeg 无损拼接成 MP4."""
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives import padding

        # m3u8 URL 自带签名, 必须裸请求; 加 api_session cookie 反而 signature mismatch
        session = requests.Session()
        rsp = session.get(m3u8_url, timeout=30)
        rsp.raise_for_status()
        m3u8 = rsp.text
        if "#EXT-X-ENDLIST" not in m3u8:
            _LOGGER.debug("m3u8 未上传完成 (无 ENDLIST), 稍后重试")
            return False

        key_m = re.search(r'#EXT-X-KEY:.*?URI="([^"]+)".*?IV=0x([0-9a-fA-F]+)', m3u8)
        if not key_m:
            _LOGGER.warning("m3u8 里没找到 EXT-X-KEY")
            return False
        key_url, iv_hex = key_m.group(1), key_m.group(2)
        iv = bytes.fromhex(iv_hex)
        key = session.get(key_url, timeout=30).content
        if len(key) != 16:
            _LOGGER.error("密钥长度异常: %s", len(key))
            return False

        seg_urls = [ln.strip() for ln in m3u8.splitlines()
                    if ln.strip() and not ln.startswith("#")]
        if not seg_urls:
            return False

        tmp = out_path.parent / (".tmp_" + out_path.stem)
        tmp.mkdir(parents=True, exist_ok=True)
        seg_files = []
        try:
            for i, url in enumerate(seg_urls):
                data = session.get(urljoin(m3u8_url, url), timeout=30).content
                dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
                raw = dec.update(data) + dec.finalize()
                try:
                    unpad = padding.PKCS7(128).unpadder()
                    raw = unpad.update(raw) + unpad.finalize()
                except ValueError:
                    pass  # 分片已对齐, 无需去填充
                seg = tmp / f"seg_{i:03d}.mp4"
                seg.write_bytes(raw)
                seg_files.append(seg)

            list_file = tmp / "concat.txt"
            list_file.write_text("".join(f"file '{s}'\n" for s in seg_files), "utf-8")
            cmd = [FFMPEG, "-y", "-f", "concat", "-safe", "0",
                   "-i", str(list_file), "-c", "copy", "-movflags", "+faststart",
                   str(out_path)]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if proc.returncode != 0:
                _LOGGER.error("ffmpeg 拼接失败: %s", proc.stderr[-300:])
                return False
            return True
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---------- 清理 ----------
    def _cleanup_old(self) -> tuple[int, set[str]]:
        """删除超过保留天数的日期目录, 返回 (删除数, 被删日期集合)."""
        cutoff = datetime.now() - timedelta(days=self.retain_days)
        removed, removed_dates = 0, set()
        for directory in list(self.out_dir.iterdir()):
            if not directory.is_dir() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", directory.name):
                continue
            try:
                file_date = datetime.strptime(directory.name, "%Y-%m-%d")
            except ValueError:
                continue
            if file_date >= cutoff:
                continue
            shutil.rmtree(directory, ignore_errors=True)
            _LOGGER.info("已清理超期录像 %s", directory.name)
            removed += 1
            removed_dates.add(directory.name)
        return removed, removed_dates

    # ---------- 浏览页 ----------
    def _generate_index_html(self, total: int, last_sync: str) -> None:
        """生成按日期分组、可在线播放的录像浏览页."""
        groups: dict[str, list[Path]] = {}
        for mp4 in sorted(self.out_dir.rglob("*.mp4"), reverse=True):
            groups.setdefault(mp4.parent.name, []).append(mp4)

        def describe(path: Path) -> tuple[str, str, float]:
            parts = path.stem.split("_", 2)
            time_str = parts[1].replace("-", ":") if len(parts) > 1 else ""
            tag = parts[2] if len(parts) > 2 else "event"
            zh = "-".join(EVENT_TYPE_ZH.get(t, t) for t in tag.split("-"))
            return time_str, zh, path.stat().st_size / 1024 / 1024

        sections = []
        for date, paths in sorted(groups.items(), reverse=True):
            cards = []
            for mp4 in paths:
                time_str, zh, size = describe(mp4)
                rel = mp4.relative_to(self.out_dir).as_posix()
                cards.append(
                    f'<div class="card"><div class="meta"><b>{time_str}</b>'
                    f'<span class="tag">{zh}</span><span class="size">{size:.1f} MB</span></div>'
                    f'<video controls preload="metadata" src="{rel}"></video></div>'
                )
            sections.append(
                f'<section><h2>{date} <small>{len(paths)} 个</small></h2>'
                + "".join(cards) + "</section>"
            )

        html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>大门锁事件录像</title><style>
*{{box-sizing:border-box}}html{{-webkit-text-size-adjust:100%}}
body{{margin:0;background:linear-gradient(135deg,#dbeafe,#e0e7ff);
font-family:system-ui,-apple-system,'Microsoft YaHei',sans-serif;color:#1e293b;padding:12px}}
.wrap{{max-width:1600px;margin:0 auto}}h1{{font-size:20px;margin:0 0 4px}}
.sub{{color:#64748b;font-size:12px;margin-bottom:14px}}
section{{background:rgba(255,255,255,.55);backdrop-filter:blur(12px);border:1px solid rgba(255,255,255,.7);
border-radius:14px;padding:12px 14px;margin-bottom:12px;box-shadow:0 4px 20px rgba(30,58,138,.08)}}
h2{{font-size:15px;margin:0 0 10px;color:#1e40af}}h2 small{{font-size:11px;color:#64748b;font-weight:400}}
.card{{padding:10px 0;border-top:1px solid rgba(148,163,184,.3)}}.card:first-of-type{{border-top:0}}
.meta{{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:7px;font-size:13px}}
.tag{{background:#3b82f6;color:#fff;padding:2px 8px;border-radius:10px;font-size:11px}}
.size{{color:#64748b;font-size:11px;margin-left:auto}}
video{{display:block;width:100%;max-height:55vh;border-radius:8px;background:#000}}
@media(min-width:768px){{
 body{{padding:24px}}
 h1{{font-size:24px}}
 .sub{{font-size:13px;margin-bottom:24px}}
 section{{border-radius:16px;padding:18px 20px;margin-bottom:18px}}
 h2{{font-size:17px;margin:0 0 14px}}h2 small{{font-size:12px}}
 .card{{padding:12px 0}}
 .meta{{gap:12px;font-size:14px}}
 .tag{{padding:2px 9px;font-size:12px}}
 .size{{font-size:12px}}
 video{{max-height:68vh;border-radius:10px}}
}}
</style></head><body><div class="wrap">
<h1>大门锁事件录像</h1>
<div class="sub">共 {total} 个录像 · 最后同步 {last_sync} · 自动同步</div>
{''.join(sections) or '<section>暂无录像</section>'}
</div></body></html>"""
        (self.out_dir / "index.html").write_text(html, "utf-8")

    # ---------- 主流程 ----------
    def sync(self, dry_run: bool = False) -> dict:
        """执行一次完整同步, 返回结果统计 dict."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        index = json.loads(self.index_file.read_text("utf-8")) if self.index_file.exists() else {}
        done_ids = set(index.get("downloaded", []))
        file_dates = index.get("file_dates", {})

        cloud = self._build_cloud(self._find_auth())
        events = self._get_eventlist(cloud)
        _LOGGER.debug("拿到 %s 个云事件", len(events))

        new_count = 0
        for ev in events:
            fid = ev.get("fileId") or ev.get("storeId")
            if not fid or fid in done_ids:
                continue
            ts = ev.get("createTime", 0) / 1000
            dt = datetime.fromtimestamp(ts)
            etype = ev.get("eventType") or ",".join(ev.get("tags") or []) or "event"
            if dry_run:
                _LOGGER.info("[DRY-RUN] %s %s fileId=%s", dt, etype, fid)
                continue

            date_dir = self.out_dir / dt.strftime("%Y-%m-%d")
            date_dir.mkdir(parents=True, exist_ok=True)
            safe_type = re.sub(r"[^\w-]", "-", etype)
            out = date_dir / f"{dt.strftime('%Y-%m-%d_%H-%M-%S')}_{safe_type}.mp4"
            try:
                url = self._get_m3u8_url(cloud, fid, ev.get("isAlarm", True))
                if self._download_and_assemble(url, out) and out.exists() and out.stat().st_size > 0:
                    done_ids.add(fid)
                    file_dates[fid] = dt.strftime("%Y-%m-%d")
                    new_count += 1
                    _LOGGER.info("已保存 %s (%.1f KB)", out, out.stat().st_size / 1024)
            except Exception as err:  # noqa: BLE001 - 单个事件失败不影响其他
                _LOGGER.warning("处理事件 %s 异常: %s", fid, err)

        removed, removed_dates = (0, set()) if dry_run else self._cleanup_old()
        if removed_dates:
            for fid in [f for f, d in file_dates.items() if d in removed_dates]:
                done_ids.discard(fid)
                file_dates.pop(fid, None)

        now = datetime.now().isoformat(timespec="seconds")
        index.update({"downloaded": sorted(done_ids), "file_dates": file_dates,
                      "last_sync": now})
        self.index_file.write_text(json.dumps(index, ensure_ascii=False, indent=2), "utf-8")
        self._generate_index_html(len(done_ids), now)

        return {
            "event_count": len(events),
            "new_videos": new_count,
            "cleaned": removed,
            "total_videos": len(done_ids),
            "last_sync": now,
            "retain_days": self.retain_days,
            "dry_run": dry_run,
        }
