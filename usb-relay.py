#!/usr/bin/env python3
"""床ピアノ：USB でつないだ iPhone と、ピアノのページをつなぐ中継（Mac 用）

  ピアノのページ → 127.0.0.1:8765 → この中継 → USB → iPhone のアプリ「ふみふみLiDAR」

Mac に最初から入っている usbmuxd（iPhone と USB で話す窓口）を使うので、追加のソフトはいらない。
  python3 usb-relay.py               中継だけ動かす（Ctrl+C で終わる）
  python3 usb-relay.py --run 命令…   中継を動かしながら命令を実行し、命令が終わったら中継も終わる
"""
import json
import plistlib
import socket
import struct
import subprocess
import sys
import threading
import urllib.request

PORT = 8765                          # ページ側も iPhone 側も同じ番号
USBMUXD = "/var/run/usbmuxd"


class UsbError(Exception):
    """reason: nousb = iPhone が USB にない / noapp = アプリが開いていない"""
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def recv_exact(s, n):
    buf = b""
    while len(buf) < n:
        part = s.recv(n - len(buf))
        if not part:
            raise OSError("usbmuxd が切れました")
        buf += part
    return buf


def ask(s, message):
    """usbmuxd に 1 つ頼んで、返事をもらう"""
    body = plistlib.dumps({"ClientVersionString": "floor-piano", "ProgName": "floor-piano",
                           "kLibUSBMuxVersion": 3, **message})
    s.sendall(struct.pack("<IIII", 16 + len(body), 1, 8, 1) + body)
    size = struct.unpack("<IIII", recv_exact(s, 16))[0]
    return plistlib.loads(recv_exact(s, size - 16))


def mux():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(3)
    try:
        s.connect(USBMUXD)
    except OSError:
        s.close()
        raise
    return s


def usb_devices():
    with mux() as s:
        found = ask(s, {"MessageType": "ListDevices"}).get("DeviceList", [])
    return [d["DeviceID"] for d in found if d.get("Properties", {}).get("ConnectionType") == "USB"]


def connect_iphone():
    """USB の iPhone のうち、アプリが待っているものにつなぐ"""
    try:
        devices = usb_devices()
    except OSError:
        devices = []
    if not devices:
        raise UsbError("nousb")
    for dev in devices:
        s = None
        try:
            s = mux()
            # ポート番号は上下のバイトを入れかえて渡すきまり
            if ask(s, {"MessageType": "Connect", "DeviceID": dev,
                       "PortNumber": socket.htons(PORT)}).get("Number") == 0:
                s.settimeout(None)
                return s
        except OSError:
            pass
        if s:
            s.close()
    raise UsbError("noapp")


def pipe(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    # どちらかが切れたら両方とも切る（ページ側が気づいてつなぎなおす）
    for s in (src, dst):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def status():
    try:
        connect_iphone().close()
        return "ok"
    except UsbError as e:
        return e.reason


def handle(page):
    phone = None
    try:
        page.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        page.settimeout(5)
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 16384:
            part = page.recv(4096)
            if not part:
                return
            head += part
        if head.startswith(b"GET /status"):
            body = json.dumps({"relay": "floor-piano", "state": status()}).encode()
            page.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                         b"Access-Control-Allow-Origin: *\r\nCache-Control: no-store\r\n"
                         b"Connection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
            return
        phone = connect_iphone()
        page.settimeout(None)
        phone.sendall(head)
        print("iPhone と USB でつながりました", flush=True)
        back = threading.Thread(target=pipe, args=(phone, page), daemon=True)
        back.start()
        pipe(page, phone)
        back.join()
        print("iPhone との接続が切れました", flush=True)
    except (UsbError, OSError):
        pass                          # ページ側が理由を /status で聞いて、つなぎなおす
    finally:
        page.close()
        if phone:
            phone.close()


def already_running():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/status", timeout=8) as r:
            return json.load(r).get("relay") == "floor-piano"
    except Exception:
        return False


def serve(server):
    while True:
        try:
            page, _ = server.accept()
        except OSError:
            return
        threading.Thread(target=handle, args=(page,), daemon=True).start()


def main():
    command = sys.argv[2:] if sys.argv[1:2] == ["--run"] else None
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind(("127.0.0.1", PORT))      # この Mac の中からだけ使える
        server.listen(16)
        threading.Thread(target=serve, args=(server,), daemon=True).start()
        print("USB の中継を始めました", flush=True)
    except OSError:
        if already_running():
            print("USB の中継はもう動いています", flush=True)
        else:
            print(f"ほかのソフトが {PORT} 番を使っているので、USB の中継を始められませんでした", flush=True)
            if command is None:
                return 1
    try:
        if command:
            return subprocess.call(command)
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
